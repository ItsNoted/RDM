"""Opt-in local archive. The isolated browser worker is reached only through Unix IPC."""
import contextlib, datetime, http.client, logging, os, re, socket, sqlite3, tempfile, threading, time, uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from bs4 import BeautifulSoup
from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

MAX = 16 * 1024 * 1024
CAP = 1024 * 1024 * 1024
CSP = "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline' data:; base-uri 'none'; form-action 'none'; object-src 'none'; frame-src 'none'; connect-src 'none'"
HEADERS = {"Content-Security-Policy":CSP+"; sandbox; frame-ancestors 'self'", "Referrer-Policy":"no-referrer", "X-Content-Type-Options":"nosniff", "Cache-Control":"no-store"}
ID = re.compile(r"[0-9a-f]{32}\Z")
GATE = threading.Lock()

class Capture(BaseModel):
    url: str = Field(min_length=10,max_length=3000)

class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=48)
        self.path=path
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)

def normalize(text):
    try:
        raw=text.strip()
        if any(ord(c)<32 or c=="\\" for c in raw):
            raise ValueError
        u=urlsplit(raw)
        host=(u.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        if u.scheme!="https" or u.username is not None or u.password is not None or u.port not in (443,None) or not re.fullmatch(r"[a-z0-9.-]{3,253}",host) or "." not in host:
            raise ValueError
        if host.endswith((".localhost",".local",".home.arpa",".internal",".test")) or all(c.isdigit() or c=="." for c in host):
            raise ValueError
        return urlunsplit(("https",host,u.path or "/",u.query,""))
    except (ValueError, UnicodeError):
        raise HTTPException(400,"Enter a public HTTPS page URL.")

def output_html(raw, host):
    if b"<!--" not in raw[:10000] or b"singlefile" not in raw[:10000].lower():
        raise HTTPException(502,"The capture worker did not return a SingleFile snapshot.")
    doc=BeautifulSoup(raw,"html.parser")
    if doc.body is None or doc.head is None:
        raise HTTPException(502,"No readable HTML was returned.")
    for t in doc.select("script, noscript, iframe, frame, frameset, object, embed, form, input, button, select, textarea, link, base, meta[http-equiv], template, audio, video, source, svg foreignObject, animate, set"):
        if t.parent is not None: t.decompose()
    for t in doc.find_all(True):
        for key in list(t.attrs):
            if key.startswith("on") or key in {"href","xlink:href","srcset","srcdoc","action","formaction","ping","autofocus","contenteditable","target","download","background","manifest","usemap","poster"} or (key=="src" and not re.match(r"data:image/(?:png|jpeg|gif|webp|avif|bmp|x-icon)[;,]",str(t[key]),re.I)):
                del t.attrs[key]
    for old in doc.head.find_all("meta",charset=True):
        old.decompose()
    charset=doc.new_tag("meta",charset="utf-8")
    policy=doc.new_tag("meta",attrs={"http-equiv":"Content-Security-Policy","content":CSP})
    doc.head.insert(0, policy)
    doc.head.insert(0, charset)
    title=" ".join(doc.title.get_text(" ",strip=True).split())[:240] if doc.title else ""
    plain=" ".join(doc.body.stripped_strings)[:1250000]
    if "to discuss automated access to amazon" in plain.casefold() or "robot check" in title.casefold():
        raise HTTPException(502,"The website returned an automated-access notice, not the requested page.")

    if not plain and not doc.body.find("img"):
        raise HTTPException(502,"That page did not return readable content.")
    rendered=str(doc).encode("utf-8")
    if len(rendered)>MAX:
        raise HTTPException(413,"The saved page exceeds 16 MiB.")
    return rendered,title or host,plain

def register(app,data,socket_path):
    if not socket_path:
        return
    root=data/"web-snapshots"
    root.mkdir(mode=0o700, exist_ok=True)
    @contextlib.contextmanager
    def db():
        c=sqlite3.connect(root/"index.sqlite3",timeout=4)
        try:
            c.row_factory=sqlite3.Row
            with c:
                c.execute("CREATE TABLE IF NOT EXISTS pages(id TEXT PRIMARY KEY,url TEXT NOT NULL UNIQUE,title TEXT NOT NULL,saved TEXT NOT NULL,size INTEGER NOT NULL)")
                c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(id UNINDEXED,title,url,body)")
                yield c
        finally:
            c.close()

    @app.get("/api/web-snapshots")
    def listing(q: str=Query("",max_length=180), page:int=Query(1,ge=1,le=1000)):
        tokens=re.findall(r"[^\W_]+",q,flags=re.UNICODE)[:12]
        with db() as c:
            params=()
            query="SELECT pages.* FROM pages"
            if tokens:
                query+=" JOIN search ON search.id=pages.id WHERE search MATCH ?"
                params=(" AND ".join('"'+t+'"*' for t in tokens),)
            rows=[dict(r) for r in c.execute(query+" ORDER BY saved DESC LIMIT 31 OFFSET ?",(*params,(page-1)*30))]
        return {"items":rows[:30],"has_more":len(rows)>30}

    jobs={}
    jobs_lock=threading.Lock()

    def validated_url(req, item):
        if req.headers.get("sec-fetch-site") in {"cross-site","same-site"}:
            raise HTTPException(403,"Use the RDM page to save a snapshot.")
        return normalize(item.url)

    @app.post("/api/web-snapshots",status_code=201)
    def capture(req: Request, item: Capture):
        return do_capture(validated_url(req,item), lambda *args, **kwargs: None)

    @app.post("/api/web-snapshots/jobs",status_code=202)
    def start_job(req: Request, item: Capture):
        url=validated_url(req,item)
        host=urlsplit(url).hostname
        with jobs_lock:
            cutoff=time.monotonic()-900
            for key,job in list(jobs.items()):
                if job["stage"] in ("ready","error") and job["updated"]<cutoff:
                    del jobs[key]
            if GATE.locked() or any(j["stage"] not in ("ready","error") for j in jobs.values()):
                raise HTTPException(409,"Another page is being saved. Try again when it finishes.")
            if len(jobs)>=100:
                del jobs[next(iter(jobs))]
            key=uuid.uuid4().hex
            jobs[key]=dict(id=key,stage="capture",host=host,updated=time.monotonic())
        def update(stage,**detail):
            with jobs_lock:
                jobs[key].update(stage=stage,updated=time.monotonic(),**detail)
        def work():
            try:
                item=do_capture(url,update)
                update("ready",item=item,title=item["title"],size=item["size"])
            except HTTPException as e:
                update("error",detail=e.detail)
            except Exception:
                logging.getLogger(__name__).exception("Snapshot archive operation failed")
                update("error",detail="The snapshot could not be saved. Try again.")
        threading.Thread(target=work,name="rdm-web-snapshot",daemon=True).start()
        return {"id":key,"stage":"capture","host":host}

    @app.get("/api/web-snapshots/jobs/{key}")
    def job_status(key:str):
        with jobs_lock:
            j=jobs.get(key)
            if j is None:
                raise HTTPException(404,"This capture status is no longer available.")
            return {k:v for k,v in j.items() if k!="updated"}

    def do_capture(url,progress):
        if not GATE.acquire(blocking=False):
            raise HTTPException(409,"Another page is being saved. Try again when it finishes.")
        try:
            with db() as c:
                prior=c.execute("SELECT * FROM pages WHERE url=?",(url,)).fetchone()
                if prior and (root/(prior["id"]+".html")).is_file():
                    return dict(prior)
                if c.execute("SELECT coalesce(sum(size),0) FROM pages").fetchone()[0]+MAX>CAP:
                    raise HTTPException(507,"The snapshot storage limit is reached.")
            with contextlib.closing(UnixConnection(socket_path)) as conn:
                try:
                    conn.request("POST","/capture",body=url.encode("utf-8"))
                    result=conn.getresponse()
                    if result.status==413:
                        raise HTTPException(413,"The page is too large to save.")
                    if result.status==429:
                        raise HTTPException(409,"Another page is being saved.")
                    if result.status!=200:
                        raise HTTPException(502,"Could not capture that public page.")
                    raw=result.read(MAX+1)
                except (OSError,http.client.HTTPException):
                    raise HTTPException(502,"The capture worker did not respond.")
            if len(raw)>MAX:
                raise HTTPException(413,"The page is too large to save.")
            progress("pack",size=len(raw))
            rendered,title,body=output_html(raw,urlsplit(url).hostname)
            progress("index",title=title,size=len(rendered))
            uid=prior["id"] if prior else uuid.uuid4().hex
            name=root/(uid+".html")
            saved=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
            with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
                temp=Path(f.name)
                f.write(rendered);f.flush();os.fsync(f.fileno())
            try:
                with db() as c:
                    c.execute("INSERT OR REPLACE INTO pages VALUES (?,?,?,?,?)",(uid,url,title,saved,len(rendered)))
                    c.execute("DELETE FROM search WHERE id=?",(uid,))
                    c.execute("INSERT INTO search VALUES (?,?,?,?)",(uid,title,url,body))
                    os.replace(temp,name)
                return dict(id=uid,url=url,title=title,saved=saved,size=len(rendered))
            except BaseException:
                temp.unlink(missing_ok=True)
                name.unlink(missing_ok=True)
                raise
        finally:
            GATE.release()

    @app.delete("/api/web-snapshots/{uid}")
    def delete(uid:str,req:Request):
        if not ID.fullmatch(uid):
            raise HTTPException(404,"Snapshot not found.")
        if req.headers.get("sec-fetch-site") in {"cross-site","same-site"}:
            raise HTTPException(403,"Use the RDM page to delete a snapshot.")
        if not GATE.acquire(blocking=False):
            raise HTTPException(409,"Wait for the current capture to finish before deleting.")
        path=root/(uid+".html")
        held=root/(".deleting-"+uid)
        moved=False
        try:
            try:
                with db() as c:
                    if not c.execute("SELECT 1 FROM pages WHERE id=?",(uid,)).fetchone():
                        raise HTTPException(404,"Snapshot not found.")
                    if path.is_symlink() or (path.exists() and not path.is_file()) or held.exists() or held.is_symlink():
                        raise HTTPException(409,"Could not safely remove this snapshot file.")
                    if path.is_file():
                        os.replace(path,held)
                        moved=True
                    c.execute("DELETE FROM search WHERE id=?",(uid,))
                    c.execute("DELETE FROM pages WHERE id=?",(uid,))
            except BaseException:
                if moved:
                    os.replace(held,path)
                raise
            if moved:
                try:
                    held.unlink()
                except OSError:
                    logging.getLogger(__name__).exception("Deleted snapshot file needs cleanup")
                    raise HTTPException(500,"Removed from the list, but the file needs cleanup.")
            return {"deleted":True}
        finally:
            GATE.release()

    @app.get("/api/web-snapshots/{uid}/file")
    def file(uid:str, reader:bool=False):
        if not ID.fullmatch(uid):
            raise HTTPException(404)
        path=root/(uid+".html")
        with db() as c:
            row=c.execute("SELECT url FROM pages WHERE id=?",(uid,)).fetchone()
        if not row or not path.is_file() or path.is_symlink():
            raise HTTPException(404,"Snapshot not found.")
        source=urlsplit(row["url"])
        if reader and source.hostname in {"archive.org","www.archive.org"} and source.path.startswith("/details/"):
            # The file is unchanged; cut the static copy of the empty interactive widget only in the viewer.
            doc=BeautifulSoup(path.read_bytes(),"html.parser")
            for part in doc.select("#topnav, #theatre-ia-wrap, #BookReader, #IABookReaderMessageWrapper"):
                if part.parent is not None:
                    part.decompose()
            return HTMLResponse(str(doc),headers=HEADERS)
        return FileResponse(path,media_type="text/html; charset=utf-8",headers=HEADERS)
