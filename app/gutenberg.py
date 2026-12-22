import os, re, sqlite3, threading, tempfile, time
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import unquote
import requests
from bs4 import BeautifulSoup
from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
import contextlib
def register_gutenberg(app, data, clean, connect):
    import csv, io, logging, zipfile, xml.etree.ElementTree as ET
    from open_library import OpenLibrary, ID_START, ID_END
    from urllib.parse import urlsplit, parse_qs
    from hashlib import sha256
    catalog_url="https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv"
    mirror="https://mirror.cs.odu.edu/gutenberg-epub/"
    dbpath=data/"gutenberg.sqlite3"
    books=Path(os.environ.get("RDM_BOOKS_ROOT",str(data/"books"))).resolve()
    books.mkdir(parents=True,exist_ok=True)
    load_lock=threading.Lock()
    download_lock=threading.Lock()
    progress_guard=threading.Lock()
    progress_jobs={}
    def progress_set(number,stage,received=None,total=None):
        with progress_guard:
            prior=progress_jobs.get(number,{})
            if stage=='checking':prior={}
            row=dict(stage=stage,received=prior.get('received',0),total=prior.get('total',0),at=time.monotonic())
            if received is not None:row['received']=max(0,int(received))
            if total is not None:row['total']=max(0,int(total))
            progress_jobs[number]=row
            for key,value in list(progress_jobs.items()):
                if key!=number and (value['stage'] in {'complete','error'} and (time.monotonic()-value['at']>600 or len(progress_jobs)>64)):
                    progress_jobs.pop(key,None)
    @app.get('/api/gutenberg/books/{number}/progress')
    def book_progress(number:int):
        with progress_guard:
            row=progress_jobs.get(number)
            return {k:v for k,v in row.items() if k!='at'} if row else {'stage':'idle','received':0,'total':0}
    state={"running":False,"error":"","last_attempt":0}
    wiki_state={"running":False,"error":"","last_attempt":0}
    wiki_lock=threading.Lock()
    ol=OpenLibrary()
    wiki_feed="https://ws-export.wmcloud.org/opds/en/Ready_for_export.xml"
    atom="{http://www.w3.org/2005/Atom}"
    def db():
        c=sqlite3.connect(dbpath,timeout=10)
        c.row_factory=sqlite3.Row
        return c
    with connect(dbpath) as c:
        c.executescript("""PRAGMA journal_mode=WAL;
         CREATE TABLE IF NOT EXISTS book(id INTEGER PRIMARY KEY,title TEXT NOT NULL,authors TEXT NOT NULL,language TEXT NOT NULL,subjects TEXT NOT NULL,issued TEXT NOT NULL);
         CREATE VIRTUAL TABLE IF NOT EXISTS book_search USING fts5(title,authors,subjects,content='book',content_rowid='id');
         CREATE TABLE IF NOT EXISTS downloaded(id INTEGER PRIMARY KEY,relative TEXT NOT NULL UNIQUE,size INTEGER NOT NULL,at TEXT NOT NULL);
         CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
         CREATE TABLE IF NOT EXISTS book_unavailable(id INTEGER PRIMARY KEY,status INTEGER NOT NULL,reason TEXT NOT NULL,checked REAL NOT NULL);""")
        columns={row[1] for row in c.execute("PRAGMA table_info(book)")}
        for col,default in (("source","gutenberg"),("remote",""),("origin",""),("rights","")):
            if col not in columns:
                c.execute("ALTER TABLE book ADD COLUMN "+col+" TEXT NOT NULL DEFAULT '"+default+"'")
        c.execute("CREATE INDEX IF NOT EXISTS book_source ON book(source,id)")
    def fetch_limited(url,cap,progress=None):
        # Only fixed official catalog or public generated-file mirror destinations are used.
        with requests.get(url,stream=True,timeout=(8,18),allow_redirects=False,headers={"User-Agent":"RDM book catalog/1.0 (https://github.com/ItsNoted/RDM)"}) as r:
            if r.status_code!=200:raise HTTPException(502,"The book source did not return a file.")
            out=bytearray()
            length=r.headers.get("Content-Length","")
            total=int(length) if length.isdigit() and r.headers.get("Content-Encoding","identity").lower()=="identity" else 0
            if progress:progress(0,total)
            for chunk in r.iter_content(65536):
                out.extend(chunk)
                if len(out)>cap:raise HTTPException(413,"This ebook is too large.")
                if progress:progress(len(out),total)
            return bytes(out)
    def sync_catalog():
        try:
            raw=fetch_limited(catalog_url,96*1024*1024)
            records=[]
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
                if row["Type"]!="Text" or not row["Text#"].isdigit() or not row["Title"].strip():continue
                langs=";".join(x.strip().lower() for x in row["Language"].split(";") if x.strip())
                records.append((int(row["Text#"]),row["Title"],row["Authors"],langs,(row["Subjects"]+"; "+row["Bookshelves"]).strip("; "),row["Issued"]))
            if len(records)<60000 or len({r[0] for r in records})!=len(records):
                raise ValueError("Catalog incomplete")
            with connect(dbpath) as c:
                c.execute("BEGIN IMMEDIATE")
                c.execute("DELETE FROM book WHERE source='gutenberg' AND id NOT IN (SELECT id FROM downloaded)")
                c.executemany("""INSERT INTO book(id,title,authors,language,subjects,issued) VALUES(?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET title=excluded.title, authors=excluded.authors,
                   language=excluded.language, subjects=excluded.subjects, issued=excluded.issued""",records)
                c.execute("INSERT INTO book_search(book_search) VALUES('rebuild')")
                c.execute("INSERT OR REPLACE INTO meta VALUES('updated',?)",(str(time.time()),))
            state["error"]=""
        except Exception:
            state["error"]="Could not refresh Gutenberg. Existing search results are retained."
            logging.getLogger(__name__).exception("Gutenberg catalog refresh failed")
        finally:
            state["running"]=False
            load_lock.release()
    def refresh_if_needed():
        if time.monotonic()-state["last_attempt"]<900 and state["last_attempt"]:return
        with contextlib.closing(db()) as c:
            row=c.execute("SELECT value FROM meta WHERE key='updated'").fetchone()
        if row and float(row["value"])>time.time()-7*86400:return
        if load_lock.acquire(blocking=False):
            state.update(running=True,last_attempt=time.monotonic(),error="")
            threading.Thread(target=sync_catalog,name="rdm-gutenberg-catalog",daemon=True).start()

    def wiki_url(url):
        try:
            u=urlsplit(url)
            q=parse_qs(u.query,strict_parsing=True)
            return (u.scheme=="https" and u.netloc=="ws-export.wmcloud.org" and u.path in ("","/")
                    and not u.fragment and set(q)=={"lang","format","page"} and q["lang"]==["en"]
                    and q["format"]==["epub"] and len(q["page"])==1 and 0<len(q["page"][0])<=500)
        except (ValueError,TypeError):
            return False
    def sync_wiki():
        try:
            raw=fetch_limited(wiki_feed,8*1024*1024)
            if b"<!DOCTYPE" in raw.upper():raise ValueError("Unexpected XML DTD")
            el=ET.fromstring(raw)
            records=[]
            for entry in el.findall(atom+"entry"):
                title=(entry.findtext(atom+"title") or "").strip()
                origin=(entry.findtext(atom+"id") or "").strip()
                rights=(entry.findtext(atom+"rights") or "").strip()
                authors="; ".join(x.text.strip() for x in entry.findall(atom+"author/"+atom+"name") if x.text and x.text.strip())
                try:u=urlsplit(origin)
                except ValueError:continue
                if not title or not rights or u.scheme!="https" or u.netloc!="en.wikisource.org" or not u.path.startswith("/wiki/"):continue
                remote=next((link.get("href","") for link in entry.findall(atom+"link") if link.get("type")=="application/epub+zip" and (link.get("rel") or "").startswith("http://opds-spec.org/acquisition") and wiki_url(link.get("href",""))), "")
                if not remote:continue
                # Namespace outside Gutenberg's numeric IDs; stable across feed refreshes.
                n=1000001+int(sha256(origin.encode()).hexdigest()[:12],16)
                date=(entry.findtext("{http://purl.org/dc/terms/}issued") or "").strip()
                records.append((n,title,authors,"en","",date,"wikisource",remote,origin,rights))
            if not 500<=len(records)<=50000 or len({r[0] for r in records})!=len(records):
                raise ValueError("Wikisource feed incomplete or ambiguous")
            with connect(dbpath) as c:
                c.execute("BEGIN IMMEDIATE")
                c.execute("DELETE FROM book WHERE source='wikisource' AND id NOT IN (SELECT id FROM downloaded)")
                c.executemany("""INSERT INTO book(id,title,authors,language,subjects,issued,source,remote,origin,rights)
                    VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,
                    authors=excluded.authors, issued=excluded.issued, remote=excluded.remote,
                    origin=excluded.origin, rights=excluded.rights""", records)
                c.execute("INSERT INTO book_search(book_search) VALUES('rebuild')")
                c.execute("INSERT OR REPLACE INTO meta VALUES('wiki_updated',?)",(str(time.time()),))
            wiki_state["error"]=""
        except Exception:
            wiki_state["error"]="Could not refresh Wikisource. Existing titles are retained."
            logging.getLogger(__name__).exception("Wikisource catalog refresh failed")
        finally:
            wiki_state["running"]=False
            wiki_lock.release()
    def refresh_wiki():
        if wiki_state["last_attempt"] and time.monotonic()-wiki_state["last_attempt"]<900:return
        with contextlib.closing(db()) as c:
            row=c.execute("SELECT value FROM meta WHERE key='wiki_updated'").fetchone()
        if row and float(row["value"])>time.time()-86400:return
        if wiki_lock.acquire(blocking=False):
            wiki_state.update(running=True,error="",last_attempt=time.monotonic())
            threading.Thread(target=sync_wiki,name="rdm-wikisource-catalog",daemon=True).start()

    genres={"fiction":"fiction","history":"history","science":"science","biography":"biography","poetry":"poetry","mystery":"detective","adventure":"adventure","philosophy":"philosophy","travel":"travel"}
    @app.get("/api/gutenberg/books")
    def titles(q:str=Query("",max_length=180), language:str=Query("en",max_length=8),genre:str="",page:int=Query(1,ge=1,le=10000),owned:bool=False,source:str="all"):
        if source not in {"gutenberg","wikisource","openlibrary","all"}:raise HTTPException(400,"Unknown book source")
        if language and not re.fullmatch(r"[a-z]{2,3}",language):raise HTTPException(400,"Invalid language")
        if genre and genre not in genres:raise HTTPException(400,"Invalid genre")
        if not owned:
            if source in {"gutenberg","all"}:refresh_if_needed()
            if source in {"wikisource","all"}:refresh_wiki()
        selected=(state,) if source=="gutenberg" else (wiki_state,) if source=="wikisource" else () if source=="openlibrary" else (state,wiki_state)
        remote_on=not owned and source in {"openlibrary","all"}
        remote_only=remote_on and source=="openlibrary"
        words=re.findall(r"[^\W_]+",q,flags=re.UNICODE)[:12]
        tables="book LEFT JOIN downloaded ON downloaded.id=book.id"
        predicates=[];params=[]
        if source!="all":
            predicates+=["book.source=?"];params+=[source]
        elif not owned:predicates+=["book.source<>'openlibrary'"]
        if words:
            tables+=" JOIN book_search ON book_search.rowid=book.id"
            predicates+=["book_search MATCH ?"]
            params+=[" AND ".join('{title authors}: "'+w+'"*' for w in words)]
        if language:
            predicates+=["instr(';'||book.language||';',? )>0"];params+=[";"+language+";"]
        if genre:
            predicates+=["lower(book.subjects) LIKE ?"];params+=["%"+genres[genre]+"%"]
        if owned:predicates+=["downloaded.id IS NOT NULL"]
        where=" WHERE "+" AND ".join(predicates) if predicates else ""
        with contextlib.closing(db()) as c:
            if remote_only:
                total=n=0; rows=[]
            else:
                if source=="all" and not owned:
                    total=c.execute("SELECT count(*) FROM book WHERE source<>'openlibrary'").fetchone()[0]
                elif source!="all":
                    total=c.execute("SELECT count(*) FROM book WHERE source=?",(source,)).fetchone()[0]
                else:total=c.execute("SELECT count(*) FROM book").fetchone()[0]
                n=c.execute("SELECT count(*) FROM "+tables+where,params).fetchone()[0]
                query="SELECT book.*,downloaded.relative,downloaded.size FROM "+tables+where
                rows=[dict(x) for x in c.execute(query+(" ORDER BY bm25(book_search),book.id" if words else " ORDER BY book.title COLLATE NOCASE,book.id")+" LIMIT 30 OFFSET ?",(*params,(page-1)*30))]
        remote_total=0
        remote_count=0
        remote_rows=[]
        partial=False
        error=" ".join(s["error"] for s in selected if s["error"])
        # Open Library is queried on demand; it is not a bulk data source.
        if remote_on and not genre:
            try:
                result=ol.search(q,language,page)
                remote_count=result["count"]
                remote_rows=[dict(x) for x in result["items"]]
                try:remote_total=ol.search("","",1)["total"]
                except HTTPException:
                    remote_total=remote_count;partial=True
                if remote_rows:
                    with contextlib.closing(db()) as c:
                        ids=[x["id"] for x in remote_rows]
                        saved={r["id"]:dict(r) for r in c.execute("SELECT id,relative,size FROM downloaded WHERE id IN ("+",".join("?" for _ in ids)+")",ids)}
                        failed={r["id"]:r["reason"] for r in c.execute("SELECT id,reason FROM book_unavailable WHERE checked>? AND id IN ("+",".join("?" for _ in ids)+")",[time.time()-86400,*ids])}
                    for x in remote_rows:
                        x.update(relative=saved.get(x["id"],{}).get("relative"),size=saved.get(x["id"],{}).get("size"))
                        if x["id"] in failed and not x["relative"]:x["unavailable"]=failed[x["id"]]
            except HTTPException as exc:
                if remote_only:raise
                partial=True;error=(error+" Open Library: "+str(exc.detail)).strip()
        elif remote_on and genre:
            # Genre tags are local only, so preserve the combined catalog total separately.
            try:remote_total=ol.search("","",1)["total"]
            except HTTPException:partial=True
        merged=[]
        for i in range(max(len(rows),len(remote_rows))):
            if i<len(rows):merged.append(rows[i])
            if i<len(remote_rows):merged.append(remote_rows[i])
        pages=min(10000,max(1,(n+29)//30,(remote_count+29)//30))
        return dict(items=merged,total=total+remote_total,count=n+remote_count,page=page,page_count=pages,
                    partial=partial,refreshing=any(s["running"] for s in selected),error=error)
    def owned_file(row):
        target=books/row["relative"]
        return target if target.is_file() and not target.is_symlink() and target.resolve().is_relative_to(books) else None
    @app.post("/api/gutenberg/books/{number}/download")
    def download(number:int,req:Request):
        if req.headers.get("sec-fetch-site") in {"cross-site","same-site"}:raise HTTPException(403,"Use RDM to save books.")
        if number<=0 or number>=ID_END:raise HTTPException(404)
        with contextlib.closing(db()) as c:
            row=c.execute("SELECT book.*,downloaded.relative FROM book LEFT JOIN downloaded USING(id) WHERE book.id=?",(number,)).fetchone()
        if row is None and ID_START<=number<ID_END:
            row=ol.candidate(number)
            if row:row["relative"]=None
        if not row:raise HTTPException(404,"Book not found. Search for it again first.")
        if row["relative"] and owned_file(row):return {"saved":True,"id":number}
        if row["source"]=="openlibrary":
            with contextlib.closing(db()) as c:
                failed=c.execute("SELECT status,reason FROM book_unavailable WHERE id=? AND checked>?",(number,time.time()-86400)).fetchone()
            if failed:raise HTTPException(failed["status"],failed["reason"])
        if not download_lock.acquire(blocking=False):raise HTTPException(409,"Another book is currently downloading.")
        progress_set(number,"checking")
        def report(received,total):
            progress_set(number,"downloading",received,total)
        try:
            if row["source"]=="openlibrary":
                try:raw=ol.fetch_epub(row,progress=report)
                except HTTPException as exc:
                    if exc.status_code in (403,404,413):
                        with connect(dbpath) as c:
                            c.execute("INSERT OR REPLACE INTO book_unavailable VALUES(?,?,?,?)",(number,exc.status_code,str(exc.detail),time.time()))
                            c.execute("DELETE FROM book_unavailable WHERE checked<?",(time.time()-7*86400,))
                    raise
                tag="OL "+row["origin"].rsplit("/",1)[-1]
            elif row["source"]=="wikisource":
                if not row["rights"] or not wiki_url(row["remote"]):
                    raise HTTPException(403,"An export-ready Wikisource ebook could not be verified.")
                raw=fetch_limited(row["remote"],80*1024*1024,progress=report)
                tag="WS "+str(number)
            else:
                metadata=ET.fromstring(fetch_limited(f"{mirror}{number}/pg{number}.rdf",1024*1024))
                rights=[(x.text or "").strip().lower() for x in metadata.findall(".//{http://purl.org/dc/terms/}rights")]
                if not any("public domain" in x and "usa" in x for x in rights):
                    raise HTTPException(403,"A U.S. public-domain ebook could not be verified.")
                raw=fetch_limited(f"{mirror}{number}/pg{number}-images-3.epub",80*1024*1024,progress=report)
                tag="PG "+str(number)
            progress_set(number,"saving",len(raw),len(raw))
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    m=z.getinfo("mimetype")
                    if m.file_size>32 or z.read(m)!=b"application/epub+zip" or "META-INF/container.xml" not in z.namelist():raise ValueError
            except (ValueError,KeyError,zipfile.BadZipFile):
                raise HTTPException(502,"The source did not supply a valid EPUB file.")
            author=clean(row["authors"].split(";")[0]) or "Unknown author"
            directory=books/author
            directory.mkdir(exist_ok=True)
            if directory.is_symlink() or not directory.resolve().is_relative_to(books):raise HTTPException(409,"Unsafe books folder")
            target=directory/(clean(row["title"])+" ["+tag+"].epub")
            if target.exists() or target.is_symlink():raise HTTPException(409,"A file already exists at this destination.")
            with tempfile.NamedTemporaryFile(dir=directory,delete=False) as f:
                temp=Path(f.name);f.write(raw);f.flush();os.fsync(f.fileno())
            published=False
            try:
                os.link(temp,target);published=True
                with connect(dbpath) as c:
                    if row["source"]=="openlibrary":
                        existing=c.execute("SELECT origin,remote FROM book WHERE id=?",(number,)).fetchone()
                        if existing and tuple(existing)!=(row["origin"],row["remote"]):raise ValueError("Book identifier collision")
                        if not existing:
                            c.execute("""INSERT INTO book(id,title,authors,language,subjects,issued,source,remote,origin,rights)
                                VALUES(?,?,?,?,?,?,?,?,?,?)""", tuple(row[k] for k in ("id","title","authors","language","subjects","issued","source","remote","origin","rights")))
                            c.execute("INSERT INTO book_search(rowid,title,authors,subjects) VALUES(?,?,?,?)",(number,row["title"],row["authors"],row["subjects"]))
                    c.execute("INSERT OR REPLACE INTO downloaded VALUES(?,?,?,?)",(number,str(target.relative_to(books)),len(raw),datetime.now(timezone.utc).isoformat()))
                    c.execute("DELETE FROM book_unavailable WHERE id=?",(number,))
            except BaseException:
                if published:target.unlink(missing_ok=True)
                raise
            finally:temp.unlink(missing_ok=True)
            progress_set(number,"complete",len(raw),len(raw))
            return {"saved":True,"id":number}
        except requests.RequestException:
            raise HTTPException(502,"The book source is currently unavailable.")
        finally:
            with progress_guard:
                complete=progress_jobs.get(number,{}).get("stage")=="complete"
            if not complete:progress_set(number,"error")
            download_lock.release()
    @app.get("/api/gutenberg/books/{number}/file")
    def file(number:int):
        with contextlib.closing(db()) as c:
            row=c.execute("SELECT * FROM downloaded WHERE id=?",(number,)).fetchone()
        target=owned_file(row) if row else None
        if not target:raise HTTPException(404,"EPUB is not saved")
        return FileResponse(target,media_type="application/epub+zip",filename=target.name,headers={"X-Content-Type-Options":"nosniff","Cache-Control":"no-store"})

    import base64, posixpath, html
    OPS="http://www.idpf.org/2007/opf"
    READER_HEADERS={"Content-Security-Policy":"default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox; frame-ancestors 'self'; base-uri 'none'; form-action 'none'","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","Cache-Control":"no-store"}
    def zip_path(base, href):
        u=urlsplit(href)
        if u.scheme or u.netloc or not u.path:return None
        raw=unquote(u.path)
        if raw.startswith("/") or "\\" in raw or "\0" in raw:return None
        key=posixpath.normpath(posixpath.join(posixpath.dirname(base),raw))
        if key in (".","..") or key.startswith("../"):return None
        return key
    def zip_read(z,key,limit):
        i=z.getinfo(key)
        if i.file_size>limit:raise ValueError("EPUB entry too large")
        with z.open(i) as f:
            raw=f.read(limit+1)
        if len(raw)>limit:raise ValueError("EPUB entry too large")
        return raw
    def get_book(number):
        with contextlib.closing(db()) as c:
            row=c.execute("SELECT book.title,book.authors,downloaded.relative FROM downloaded JOIN book USING(id) WHERE id=?",(number,)).fetchone()
        if row is None or not owned_file(row):raise HTTPException(404,"EPUB is not saved")
        return row,owned_file(row)
    def spine(z):
        container=ET.fromstring(zip_read(z,"META-INF/container.xml",256*1024))
        rootfile=container.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
        if rootfile is None:raise ValueError
        key=zip_path("",rootfile.attrib["full-path"])
        if not key:raise ValueError
        package=ET.fromstring(zip_read(z,key,2*1024*1024))
        manifest={i.get("id"):zip_path(key,i.get("href","")) for i in package.findall(".//{"+OPS+"}manifest/{"+OPS+"}item") if i.get("media-type") in ("application/xhtml+xml","text/html")}
        chapters=[manifest.get(i.get("idref")) for i in package.findall(".//{"+OPS+"}spine/{"+OPS+"}itemref")]
        chapters=[x for x in chapters if x]
        if not chapters or len(chapters)>5000:raise ValueError
        return chapters
    @app.get("/api/gutenberg/books/{number}/reader")
    def reader(number:int):
        row,target=get_book(number)
        try:
            with zipfile.ZipFile(target) as z:chapters=spine(z)
        except (OSError,ValueError,ET.ParseError,KeyError,zipfile.BadZipFile):
            raise HTTPException(422,"This EPUB has no readable chapter structure.")
        return {"title":row["title"],"authors":row["authors"] or "Unknown author","chapters":len(chapters)}
    @app.get("/api/gutenberg/books/{number}/reader/{chapter}")
    def read_chapter(number:int,chapter:int):
        row,target=get_book(number)
        try:
            with zipfile.ZipFile(target) as z:
                chapters=spine(z)
                if not 1<=chapter<=len(chapters):raise HTTPException(404,"Chapter not found")
                key=chapters[chapter-1]
                doc=BeautifulSoup(zip_read(z,key,3*1024*1024),"html.parser")
                body=doc.body
                if body is None:body=doc
                for t in body.select("script,style,link,meta,base,iframe,frame,frameset,object,embed,form,button,input,textarea,select,noscript,template,video,audio,svg,math"):
                    if t.parent is not None:t.decompose()
                allowed={"p","h1","h2","h3","h4","h5","h6","div","section","article","span","strong","em","b","i","u","s","small","sup","sub","br","hr","blockquote","pre","code","ul","ol","li","dl","dt","dd","figure","figcaption","img","table","thead","tbody","tr","th","td","a"}
                embedded=0
                for t in list(body.find_all(True)):
                    if t.parent is None:continue
                    if t.name not in allowed:
                        t.unwrap();continue
                    src=t.get("src","") if t.name=="img" else ""
                    alt=t.get("alt","") if t.name=="img" else ""
                    t.attrs={}
                    if t.name=="img":
                        try:
                            image_path=zip_path(key,src)
                            suffix=Path(image_path).suffix.lower() if image_path else ""
                            kind={".jpg":"jpeg",".jpeg":"jpeg",".png":"png",".gif":"gif",".webp":"webp"}.get(suffix)
                            if not image_path or not kind or embedded>12*1024*1024:raise ValueError
                            blob=zip_read(z,image_path,4*1024*1024)
                            if not (blob.startswith(b"\xff\xd8\xff") if kind=="jpeg" else blob.startswith({ "png":b"\x89PNG\r\n\x1a\n","gif":b"GIF","webp":b"RIFF"}[kind])):raise ValueError
                            embedded+=len(blob);t["src"]="data:image/"+kind+";base64,"+base64.b64encode(blob).decode("ascii");t["alt"]=str(alt)[:500]
                        except (OSError,KeyError,ValueError,zipfile.BadZipFile):
                            t.replace_with(str(alt)[:500] or "[Illustration unavailable]")
                    if t.name=="a":t.unwrap()
                # Build an isolated reading document rather than executing EPUB content.
                content=body.decode_contents()
        except HTTPException:raise
        except (OSError,ValueError,ET.ParseError,KeyError,zipfile.BadZipFile):
            raise HTTPException(422,"This EPUB chapter could not be displayed.")
        css="""html{color-scheme:light dark;background:#fbf8f0;color:#29251f}body{max-width:45rem;margin:0 auto;padding:clamp(20px,4.8vw,48px);font:19px/1.75 Georgia,serif;overflow-wrap:break-word}h1,h2,h3,h4{line-height:1.3;margin:1.25em 0 .65em}p{margin:.7em 0}img{max-width:100%;height:auto;display:block;margin:1rem auto}figure,blockquote{margin:1.1em 1rem}pre,table{max-width:100%;overflow:auto;display:block}table{font-size:.86em;border-collapse:collapse}td,th{padding:.3em;border:1px solid #aaa}hr{border:0;border-top:1px solid #aaa;margin:2em 0}@media(prefers-color-scheme:dark){html{background:#161b1f;color:#e9e5db}}"""
        return HTMLResponse('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+html.escape(row["title"])+'</title><style>'+css+'</style></head><body>'+content+'</body></html>',headers=READER_HEADERS)
