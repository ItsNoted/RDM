"""Bounded, two-step local ZIP imports; archive member paths are never extracted."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path, PurePosixPath
import os
import re
import secrets
import stat
import shutil
from tempfile import TemporaryDirectory
import threading
import time
import zipfile

import fitz

MAX_UPLOAD = int(os.environ.get('RDM_ZIP_MAX_BYTES','10000000000'))
MAX_TOTAL = 2 * MAX_UPLOAD
DISK_RESERVE = 4 * 1024**3
if not 1024**2 <= MAX_UPLOAD <= 1000 * 1000**3:
    raise ValueError('RDM_ZIP_MAX_BYTES must be between 1 MiB and 1 TB.')
MAX_PDF = 256 * 1024**2
MAX_ENTRIES = 3000
MAX_PDFS = 1500
TTL = 1800
LIMITS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)


def clean(value):
    return ' '.join(value.split())


def valid_date(value):
    if not value:
        return True
    if not re.fullmatch(r'(?:1[5-9]\d{2}|20\d{2}|21\d{2})(?:-\d{2}(?:-\d{2})?)?', value):
        return False
    try:
        date.fromisoformat(value+{4:'-01-01',7:'-01',10:''}[len(value)])
        return True
    except ValueError:
        return False


def filename_fields(filename):
    label=clean(PurePosixPath(filename).stem.replace('_',' '))
    found=re.search(r'(?<!\d)((?:19|20)\d{2})(?:-(\d{2})(?:-(\d{2}))?)?(?!\d)', label)
    stamp=found[0] if found and valid_date(found[0]) else ''
    issue=re.search(r'\b(?:issue|no|number)\.?\s*#?\s*(\d{1,6})\b|#\s*(\d{1,6})\b',label,re.I)
    volume=re.search(r'\bvol(?:ume)?\.?\s*(\d{1,4})\b',label,re.I)
    if not issue and found:
        issue=re.search(r'(?:^|\s)(\d{1,3})[\s–—-]+$',label[:found.start()])
    if issue:
        n=int(issue[1] or (issue[2] if issue.lastindex==2 else '0'))
        if n:
            label=(f'Volume {int(volume[1])}, ' if volume else '')+f'Issue #{n}'
    return label[:150] or 'Untitled issue',stamp


@dataclass(frozen=True)
class Row:
    path: Path
    name: str
    digest: str
    title: str
    date: str
    size: int
    pages: int


class Preview:
    def __init__(self, publication, category):
        self.tmp=TemporaryDirectory(prefix='rdm-zip-')
        self.path=Path(self.tmp.name)
        self.publication=publication
        self.category=category
        self.rows=[]
        self.ignored=0
        self.invalid=0

    def collect(self, update=lambda **kwargs:None):
        deadline=time.monotonic()+1800
        try:
            with zipfile.ZipFile(self.path/'upload.zip') as z:
                members=z.infolist()
                if len(members)>MAX_ENTRIES:
                    raise ValueError('This ZIP contains too many files.')
                pdfs=[]
                for x in members:
                    if x.is_dir():
                        continue
                    name=PurePosixPath(x.filename)
                    if (name.anchor or '..' in name.parts or '\\' in x.filename
                            or re.match(r'^[A-Za-z]:',x.filename) or stat.S_ISLNK(x.external_attr>>16)
                            or any(ord(c)<32 for c in x.filename)):
                        raise ValueError('This ZIP contains unsupported paths or links.')
                    if name.suffix.lower()!='.pdf' or name.name.startswith('.') or '__MACOSX' in name.parts:
                        self.ignored+=1
                        continue
                    if x.flag_bits&1 or x.compress_type not in LIMITS:
                        raise ValueError('Use an unencrypted ZIP with standard compression.')
                    pdfs.append(x)
                if (len(pdfs)>MAX_PDFS or sum(x.file_size for x in pdfs)>MAX_TOTAL
                        or any(x.file_size>MAX_PDF for x in pdfs)):
                    raise ValueError('This ZIP exceeds the file count or unpacked size limit.')
                require_space(self.path,sum(x.file_size for x in pdfs))
                for idx,x in enumerate(pdfs):
                    filename=PurePosixPath(x.filename).name[:255]
                    update(stage='checking',completed=idx,total=len(pdfs),current=filename,bytes_done=0,bytes_total=x.file_size)
                    last_update=time.monotonic()
                    tmp=self.path/f'{idx}.pdf'
                    digest=sha256()
                    size=0
                    with z.open(x) as src,tmp.open('xb') as dst:
                        while chunk:=src.read(1024**2):
                            size+=len(chunk)
                            if size>x.file_size or time.monotonic()>deadline:
                                raise ValueError('The ZIP exceeds its expected size or review time limit.')
                            digest.update(chunk)
                            dst.write(chunk)
                            now=time.monotonic()
                            if now-last_update>=.15:
                                update(bytes_done=size)
                                last_update=now
                            if now>=deadline:
                                raise ValueError('ZIP review timed out.')
                    update(bytes_done=size)
                    try:
                        with tmp.open('rb') as f:
                            if not f.read(1024).startswith(b'%PDF-'):
                                raise ValueError
                        with fitz.open(tmp) as doc:
                            if not doc.is_pdf or doc.needs_pass or len(doc)<1:
                                raise ValueError
                            pages=len(doc)
                            title,stamp=metadata_suggestion(PurePosixPath(x.filename).name,self.publication,doc=doc)
                    except (RuntimeError, ValueError):
                        tmp.unlink(missing_ok=True)
                        self.invalid+=1
                        continue
                    filename=PurePosixPath(x.filename).name
                    self.rows.append(Row(tmp,filename[:255],digest.hexdigest(),title,stamp,size,pages))
                update(stage="reviewing",completed=len(pdfs),total=len(pdfs),current="",bytes_done=0,bytes_total=0)
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
            raise ValueError('This file is not a readable ZIP.') from exc
        finally:
            (self.path/'upload.zip').unlink(missing_ok=True)
        if not self.rows:
            raise ValueError('This ZIP does not contain any readable PDFs.')


class Cache:
    def __init__(self):
        self.items={}
        self.lock=threading.Lock()

    def expire(self,token):
        with self.lock:
            self.items.pop(token,None)

    def remember(self,preview):
        token=secrets.token_urlsafe(24)
        with self.lock:
            if len(self.items)>=2:
                self.items.pop(next(iter(self.items)))
            self.items[token]=preview
        timer=threading.Timer(TTL,self.expire,args=(token,))
        timer.daemon=True
        timer.start()
        return token

    def claim(self, token):
        with self.lock:
            return self.items.pop(token,None)

cache=Cache()
upload_gate=threading.BoundedSemaphore(1)


def require_space(path,size):
    if shutil.disk_usage(path).free < size + DISK_RESERVE:
        raise ValueError('Not enough free space to import this pack safely.')


class Progress:
    def __init__(self):
        self.lock=threading.Lock()
        self.items={}

    def write(self,key,fields):
        with self.lock:
            stamp=time.monotonic()
            for old,(seen,_) in list(self.items.items()):
                if stamp-seen>1800:
                    self.items.pop(old,None)
            previous=self.items.get(key,(0,{}))[1]
            self.items[key]=(stamp,{**previous,**fields})
            while len(self.items)>16:
                self.items.pop(next(iter(self.items)),None)

    def read(self,key):
        with self.lock:
            seen,state=self.items.get(key,(0,{}))
            return dict(state) if time.monotonic()-seen<=1800 else {}


progress=Progress()


ISSUE_MARK = re.compile(r'(?:Issue|Number|(?<![A-Za-z])No\.?|#)\s*#?\s*(\d{1,5})(?!\d)',re.I)
VOLUME_MARK = re.compile(r'(?:Volume|(?<![A-Za-z])Vol\.?)\s*(\d{1,4})(?!\d)',re.I)
CLEAN_ISSUE = re.compile(r'(?:Volume \d{1,4}, )?Issue #\d{1,5}',re.I)
COVER_YEAR = re.compile(r'(?<!\d)(?:18|19|20)\d{2}(?!\d)')
MONTH_RE = re.compile(r'(?i)(january|february|march|april|may|june|july|august|september|october|november|december)')
MONTH_PAIR = re.compile(r'(?i)(?:january|february|march|april|may|june|july|august|september|october|november|december)[\s/&–—-]*(?:january|february|march|april|may|june|july|august|september|october|november|december)')
MONTH_LOOKUP={m:i for i,m in enumerate('january february march april may june july august september october november december'.split(),1)}


def marked_issue(text):
    values={int(m[1]) for m in ISSUE_MARK.finditer(text)}-{0}
    if len(values)!=1:
        return ''
    n=next(iter(values))
    volumes={int(m[1]) for m in VOLUME_MARK.finditer(text)}-{0}
    if len(volumes)>1:
        return ''
    return (f'Volume {next(iter(volumes))}, ' if volumes else '')+f'Issue #{n}'


def explicit_cover_date(text):
    years=set(COVER_YEAR.findall(text))
    if len(years)!=1:
        return ''
    year=next(iter(years))
    if MONTH_PAIR.search(text):
        return year
    month=MONTH_RE.search(text)
    if month:
        return f'{year}-{MONTH_LOOKUP[month[1].lower()]:02d}'
    return year


def name_key(text):
    return ''.join(c for c in text.casefold() if c.isalnum())


def metadata_suggestion(filename,publication,existing_title='',existing_date='',doc=None):
    """Keep verified fields; only use clear issue markers and unambiguous cover dates."""
    file_title,file_date=filename_fields(filename)
    stem=PurePosixPath(filename).stem
    known=existing_title if CLEAN_ISSUE.fullmatch(existing_title) else ''
    named=marked_issue(stem) or (file_title if CLEAN_ISSUE.fullmatch(file_title) else '')
    inferred_date=existing_date if valid_date(existing_date) else ''
    inferred_date=inferred_date or explicit_cover_date(stem) or file_date
    # A full explicit existing date takes priority over any guessed precision.
    if not existing_date and file_date and not MONTH_PAIR.search(stem):
        if len(file_date)>len(inferred_date):
            inferred_date=file_date
    detected=known or named
    if doc and (not detected or not inferred_date):
        try:
            text=doc[0].get_text(sort=True)[:900]
            masthead=name_key(publication.rsplit(' (',1)[0])
            if len(masthead)>=3 and masthead in name_key(text):
                detected=detected or marked_issue(text)
                inferred_date=inferred_date or explicit_cover_date(text)
        except (ValueError,RuntimeError,IndexError):
            pass
    return (detected or existing_title or file_title,inferred_date)


class OrganizeCache:
    def __init__(self):
        self.lock=threading.Lock()
        self.items={}

    def put(self,pid,rows):
        token=secrets.token_urlsafe(24)
        with self.lock:
            if len(self.items)>=12:
                self.items.pop(next(iter(self.items)))
            self.items[token]=(time.monotonic()+900,pid,rows)
        return token

    def take(self,token,pid):
        with self.lock:
            expires,owner,rows=self.items.pop(token,(0,0,{}))
        return rows if owner==pid and time.monotonic()<expires else None


organize_cache=OrganizeCache()
