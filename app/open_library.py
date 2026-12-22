"""On-demand public Open Library editions, never borrow-only or bulk harvesting."""
import datetime
import json
import re
import threading
import time
from collections import OrderedDict
from hashlib import sha256
from urllib.parse import quote, urljoin, urlsplit

import requests
from fastapi import HTTPException

SEARCH = "https://openlibrary.org/search.json"
UA = "Reading Discovery Manager (https://github.com/ItsNoted/RDM)"
LANG = {"en":"eng","fr":"fre","de":"ger","es":"spa","it":"ita","pt":"por"}
ID_START = 300_000_000_000_000
ID_END = ID_START + 2**48
FIELDS = "key,title,author_name,ebook_access,public_scan_b,editions,editions.key,editions.title,editions.ia,editions.language,editions.ebook_access"
MAX_FILE = 80*1024*1024

def safe_ia_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", value)) and ".." not in value

def checked_fetch(url, cap, params=None, archive=False, progress=None, expected=0):
    for hop in range(5):
        info=urlsplit(url); host=info.hostname or ""
        allowed=(host=="archive.org" or host.endswith(".archive.org")) if archive else host=="openlibrary.org"
        if info.scheme!="https" or not allowed or info.username or info.password or info.port not in (None,443):
            raise HTTPException(502,"The book source redirected away from its public archive.")
        with requests.get(url,params=params,stream=True,timeout=(10,45),allow_redirects=False,headers={"User-Agent":UA}) as r:
            params=None
            if r.is_redirect and archive and r.headers.get("Location"):
                url=urljoin(url,r.headers["Location"])
                continue
            if r.status_code==429:
                raise HTTPException(429,"Open Library is rate limited. Try again later.")
            if archive and r.status_code in (404,410):
                raise HTTPException(404,"The public archive file is no longer available.")
            if archive and r.status_code==403:
                raise HTTPException(403,"The archive did not permit this public download.")
            if r.status_code!=200:
                raise HTTPException(502,"The public book source is not available.")
            data=bytearray()
            length=r.headers.get("Content-Length","")
            total=expected or (int(length) if length.isdigit() and r.headers.get("Content-Encoding","identity").lower()=="identity" else 0)
            if progress:progress(0,total)
            for block in r.iter_content(65536):
                data.extend(block)
                if len(data)>cap:raise HTTPException(413,"The book file exceeds RDM's size limit.")
                if progress:progress(len(data),total)
            return bytes(data)
    raise HTTPException(502,"Too many redirects from the public archive.")

def marked(value):
    return str(value or "").strip().lower() not in {"","false","0","no","none"}

def permitted(metadata):
    # A public download still must not be marked restricted or borrow-only.
    if metadata.get("mediatype")!="texts" or any(marked(metadata.get(k)) for k in ("access-restricted-item","is_dark","noindex","lending___status","lending___is_lendable")):
        return False
    rights=str(metadata.get("possible-copyright-status") or "").strip().lower()
    license_url=str(metadata.get("licenseurl") or "").strip().lower()
    if rights in {"not_in_copyright","public_domain"}:return True
    if license_url.startswith(("https://creativecommons.org/licenses/","http://creativecommons.org/licenses/","https://creativecommons.org/publicdomain/","http://creativecommons.org/publicdomain/")):return True
    # Explicitly conflicting copyright information overrides the publication date.
    if rights and rights not in {"unknown","not_checked","not checked"}:return False
    date=str(metadata.get("date") or "")
    year=re.match(r"^(\d{4})(?:\D|$)",date)
    return bool(year and 1000<=int(year.group(1))<=datetime.datetime.now(datetime.timezone.utc).year-96)

class OpenLibrary:
    def __init__(self):
        self.lock=threading.Lock()
        self.cache=OrderedDict()
        self.entries=OrderedDict()
        self.last_request=0.0
        self.retry_after=0.0

    def candidate(self,num):
        with self.lock:
            row=self.entries.get(num)
            return dict(row) if row else None

    def search(self,q,lang,page):
        # Human-initiated only, no bulk prefetch, no Solr query interpolation.
        if lang and lang not in LANG:raise HTTPException(400,"Unsupported Open Library language")
        key=(q.casefold().strip(),lang,page)
        with self.lock:
            now=time.monotonic()
            cached=self.cache.get(key)
            if cached and now-cached[0]<300:
                self.cache.move_to_end(key)
                return cached[1]
            if now<self.retry_after:raise HTTPException(429,"Open Library is rate limited. Try again later.")
            tokens=re.findall(r"[^\W_]+",q,flags=re.UNICODE)[:20]
            terms=["ebook_access:public"]
            if tokens:
                phrase=" ".join(tokens)
                terms+=['(title:"'+phrase+'" OR author:"'+phrase+'")']
            if lang:terms+=["language:"+LANG[lang]]
            if self.last_request:time.sleep(max(0,1.05-(time.monotonic()-self.last_request)))
            try:
                self.last_request=time.monotonic()
                args={"q":" AND ".join(terms),"fields":FIELDS,"page":page,"limit":30}
                if lang:args["lang"]=lang
                obj=json.loads(checked_fetch(SEARCH,8*1024*1024,params=args))
            except requests.RequestException:
                raise HTTPException(502,"Open Library is temporarily unavailable.")
            except HTTPException as exc:
                if exc.status_code==429:self.retry_after=time.monotonic()+60
                raise
            except (ValueError,TypeError):
                raise HTTPException(502,"Open Library returned an invalid search result.")
            rows=[]
            for doc in obj.get("docs",[]):
                if doc.get("ebook_access")!="public" or doc.get("public_scan_b") is not True:continue
                for edition in (doc.get("editions") or {}).get("docs",[]):
                    origin=edition.get("key") or ""
                    if edition.get("ebook_access")!="public" or not re.fullmatch(r"/books/OL\d+M",origin):continue
                    if lang and LANG[lang] not in (edition.get("language") or []):continue
                    ident=next((x for x in (edition.get("ia") or []) if safe_ia_id(x)),None)
                    title=edition.get("title") or doc.get("title")
                    if not ident or not isinstance(title,str) or not title.strip():continue
                    # Do not return a broad subject/full-text match unrelated to the shown title or author.
                    authors="; ".join(x for x in (doc.get("author_name") or []) if isinstance(x,str))
                    if tokens:
                        def has_words(text):
                            normalized=" ".join(re.findall(r"[^\W_]+",text.casefold(),flags=re.UNICODE))
                            return " ".join(t.casefold() for t in tokens) in normalized
                        if not (has_words(title) or has_words(authors)):continue
                    row=dict(id=ID_START+int(sha256((origin+"|"+ident).encode()).hexdigest()[:12],16),
                             title=title,authors=authors,
                             language=lang or ";".join(k for k,v in LANG.items() if v in (edition.get("language") or [])),subjects="",issued="",source="openlibrary",remote=ident,
                             origin="https://openlibrary.org"+origin,rights="Open Library public-access edition")
                    self.entries[row["id"]]=row;self.entries.move_to_end(row["id"])
                    rows.append(row)
                    break
            while len(self.entries)>2200:self.entries.popitem(last=False)
            total=max(0,int(obj.get("numFound",obj.get("num_found",0))))
            result={"items":rows,"total":total,"count":total,"page":page,"refreshing":False,"error":""}
            self.cache[key]=(time.monotonic(),result)
            while len(self.cache)>60:self.cache.popitem(last=False)
            return result

    def fetch_epub(self,row,progress=None):
        ident=row["remote"]
        if not safe_ia_id(ident):raise HTTPException(404,"Open Library edition not recognized.")
        try:
            data=json.loads(checked_fetch("https://archive.org/metadata/"+quote(ident,safe=""),16*1024*1024,archive=True))
            m=data.get("metadata") or {}
            if data.get("is_dark") or m.get("identifier")!=ident or not permitted(m):
                raise HTTPException(403,"A freely downloadable, unrestricted edition could not be verified.")
            files=[]
            for f in data.get("files",[]):
                name=f.get("name") or ""
                try:size=int(f.get("size") or 0)
                except (TypeError,ValueError):continue
                if f.get("format")!="EPUB" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,220}\.epub",name,re.I) or ".." in name or marked(f.get("private")) or not 0<size<=MAX_FILE:continue
                files.append((name,size))
            if not files:raise HTTPException(404,"This public edition has no downloadable EPUB within the size limit.")
            name,expected=files[0]
            raw=checked_fetch("https://archive.org/download/"+quote(ident,safe="")+"/"+quote(name,safe=""),MAX_FILE,archive=True,progress=progress,expected=expected)
            if len(raw)!=expected:raise HTTPException(502,"Incomplete EPUB download.")
            return raw
        except requests.RequestException:
            raise HTTPException(502,"The Internet Archive download is temporarily unavailable.")
        except (ValueError,TypeError):
            raise HTTPException(502,"Invalid public archive metadata.")
