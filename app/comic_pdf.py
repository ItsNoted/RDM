"""Curated, fixed PDF comic editions. Keep originals intact and separate from magazine storage."""
import re
import json
import secrets
import time
import subprocess
import zipfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import fitz
from bs4 import BeautifulSoup
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response

import storage_layout
import comic_catalog
import comic_cbr

MANIFEST = 'comic-pdf-sources.json'
MAX_BYTES = 320 * 1024 * 1024
MAX_PAGES = 300
KNOWN = {
    'amoeba-adventures': (10, ('nikdirga.com','www.nikdirga.com','protoplasmpress.com','www.protoplasmpress.com','archive.org','www.archive.org','drive.google.com','drive.usercontent.google.com')),
    'prometheus-the-protoplasm': (11, ('nikdirga.com','www.nikdirga.com','protoplasmpress.com','www.protoplasmpress.com','archive.org','www.archive.org','drive.google.com','drive.usercontent.google.com')),
    'nier': (12, ('ricardo-sanchez.com','www.ricardo-sanchez.com')),
    'premier-pulp-comics': (13, ('www.mediafire.com','mediafire.com','drive.google.com','drive.usercontent.google.com')),
    'astrobiology-graphic-histories': (14, ('assets.science.nasa.gov','science.nasa.gov','astrobiology.nasa.gov','www.nasa.gov')),
    'fodongo': (15, ('fodongo.ca',)),
    'wolfs-head': (16, ('wolfs-head.vonallan.com','archive.org','www.archive.org')),
    'gotb-infrastructure-comics': (17, ('gotbconsulting.com','www.gotbconsulting.com')),
    'wintermoot': (18, ('wintermoot.com','www.wintermoot.com','img1.wsimg.com')),
    'veefriends': (19, ('veefriends.com','www.veefriends.com','cdn.shopify.com','media.veefriends.com')),
    'space-ranger-fred': (20, ('spacerangerfred.com','www.spacerangerfred.com')),
}

def allowed(url, slug, *, mediafire=False, hosts=None):
    u=urlsplit(url)
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443):
        return False
    host=u.hostname or ''
    if mediafire:
        return bool(re.fullmatch(r'download[0-9]+\.mediafire\.com',host))
    if host in (hosts if hosts is not None else KNOWN[slug][1]):
        return True
    if slug=='wolfs-head':
        return bool(re.fullmatch(r'(?:ia|dn)[0-9]{3,}\.(?:us|ca)\.archive\.org',host))
    return slug in {'amoeba-adventures','prometheus-the-protoplasm'} and bool(
        re.fullmatch(r'(?:ia|dn)[0-9]{3,}\.us\.archive\.org',host))

def rows(data):
    for file in (data/MANIFEST,Path(__file__).with_name(MANIFEST)):
        if not file.exists():
            continue
        with file.open('rb') as stream:
            raw=stream.read(512*1024+1)
        if len(raw)>512*1024:
            raise ValueError('Unexpected PDF comics index size')
        collection=json.loads(raw)
        if not isinstance(collection,list) or len(collection)>len(KNOWN):
            raise ValueError('Unexpected PDF comics index')
        seen_series=set()
        for series in collection:
            slug=series['slug']
            if slug not in KNOWN or slug in seen_series or not re.fullmatch(r'[\w &’\x27.:()-]{1,95}',series['title']) or not 1900<=series['run_year']<=2100:
                raise ValueError('Invalid comics series')
            if not allowed(series['source'],slug) and not (slug=='premier-pulp-comics' and urlsplit(series['source']).hostname=='premierpulp.wordpress.com'):
                raise ValueError('Invalid comic publisher page')
            seen_series.add(slug)
            used=set()
            if not 3<=len(series['issues'])<=100:
                raise ValueError('Comic archive needs at least three full issues')
            for issue in series['issues']:
                n=issue['issue_number']; p=issue['pages']
                if type(n) is not int or not 1<=n<1000 or n in used or type(p) is not int or not 2<=p<=MAX_PAGES or not allowed(issue['url'],slug):
                    raise ValueError('Invalid or duplicate PDF comic issue')
                used.add(n)
        return collection
    return []

def catalog_series(data):
    return [*comic_catalog.rows(data), *rows(data)]


def collection(root, data):
    def public(series):
        series=dict(series)
        folder=re.sub(r'[^\w &’\x27.()-]', '',series['title'])+' ('+str(series['run_year'])+')'
        def issue_row(issue):
            n=issue['issue_number']; uid=(series['catalog_id'] if series.get('optional') else KNOWN[series['slug']][0])*1000+n
            edition=issue.get('edition') or f'#{n:03d}'
            if not re.fullmatch(r'[\w #.-]{1,32}',edition): raise ValueError('Invalid comic edition')
            cbr=urlsplit(issue['url']).path.lower().endswith('.cbr')
            filename=f'{folder} {edition}.'+('cbz' if cbr else 'pdf')
            dest=storage_layout.ensure_within(root/folder/filename,root)
            try: size=dest.stat().st_size if dest.is_file() else 0
            except OSError: size=0
            return {**issue,'hosts':series.get('hosts'),'number':uid,'series':series['title'],'slug':series['slug'],'format':('CBZ' if cbr else 'PDF'),'filename':filename,
                    'cover':f'/api/comics/issues/{uid}/pages/1' if size else '', 'saved':bool(size),'size_bytes':size,'dest':dest}
        series['issues']=[issue_row(issue) for issue in series['issues']]
        series.update(count=len(series['issues']),added=comic_catalog.enabled(data,series),format=('Mixed' if any(i['format']=='CBZ' for i in series['issues']) else 'PDF'),saved=sum(i['saved'] for i in series['issues']),
                    cover=comic_catalog.cover_for(series) if series.get('optional') else comic_catalog.starter_cover(series['slug']))
        return series
    return [public(series) for series in catalog_series(data)]

def downloadable(issue, fetch):
    url=issue['url']; slug=issue['slug']; p=urlsplit(url)
    if slug=='premier-pulp-comics' and p.hostname in {'www.mediafire.com','mediafire.com'}:
        with fetch(url,allowed_url=lambda u:allowed(u,slug),timeout=(6,12)) as response:
            markup=bytearray()
            for chunk in response.iter_content(65536):
                markup.extend(chunk)
                if len(markup)>512*1024:
                    raise ValueError('Comic download page exceeded its limit')
        target=BeautifulSoup(bytes(markup),'html.parser').select_one('a#downloadButton')
        href=target.get('href','') if target else ''
        file_id=re.search(r'/(?:file|download)/([a-z0-9]+)/',p.path)
        if not file_id and p.path=='/':
            file_id=re.fullmatch(r'([a-z0-9]{12,20})=?',p.query)
        if not file_id or not allowed(href,slug,mediafire=True) or '/'+file_id[1]+'/' not in urlsplit(href).path:
            raise ValueError('The publisher link no longer offers a PDF download')
        return fetch(href,allowed_url=lambda u:allowed(u,slug,mediafire=True),timeout=(7,18))
    from nintendo_power import archive_file_stream
    archive_options={'archive_download':True} if archive_file_stream(url) else {}
    return fetch(url,allowed_url=lambda u:allowed(u,slug,hosts=issue.get('hosts')),timeout=(7,18),**archive_options)

@contextmanager
def verified_document(path, expected=None):
    with fitz.open(path,filetype='pdf') as doc:
        if not doc.is_pdf or doc.is_encrypted or not 2<=doc.page_count<=MAX_PAGES or (expected is not None and doc.page_count!=expected):
            raise ValueError('This file is not the complete indexed issue')
        yield doc

def render_page(doc,page):
    p=doc[page-1]
    width,height=p.rect.width,p.rect.height
    if not width or not height:
        raise ValueError('Blank comic page')
    scale=min(2,1600/max(width,height))
    return p.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).tobytes('jpeg')

def save(issue,fetch,progress):
    from comic_transfers import checkpoint, cleanup_partials, publish, transfer_chunks
    checkpoint(progress)
    dest=issue['dest']
    if dest.is_file():
        return
    dest.parent.mkdir(parents=True,exist_ok=True)
    temp=dest.parent/('.comic-pdf-'+secrets.token_hex(12))
    cbr=issue.get('format')=='CBZ'
    converted=dest.parent/('.comic-cbz-'+secrets.token_hex(12))
    try:
        limit=comic_cbr.MAX_ARCHIVE if cbr else (380*1024*1024 if issue['slug']=='spiral-accord-book-one' else MAX_BYTES)
        deadline=time.monotonic()+(600 if cbr else 240)
        with downloadable(issue,fetch) as response,temp.open('xb') as out:
            total=response.headers.get('Content-Length') or ''
            total=int(total) if total.isdigit() else 0
            if total>limit:
                raise ValueError('Comic file exceeds the size limit')
            n=0; last=0
            for chunk in transfer_chunks(progress,response.iter_content(128*1024)):
                checkpoint(progress)
                n+=len(chunk)
                if n>limit or time.monotonic()>deadline:
                    raise ValueError('Comic file exceeded its limits')
                if n==len(chunk) and not chunk.startswith(comic_cbr.MAGIC if cbr else b'%PDF-'):
                    raise ValueError('Comic source did not return the expected file type')
                out.write(chunk)
                step=min(85 if cbr else 99,int((85 if cbr else 100)*n/total)) if total else 0
                if step>last:
                    progress(step);last=step
            if total and total!=n:
                raise ValueError('Truncated comic download')
        if cbr:
            progress(85)
            try:
                options={'check':progress.checkpoint} if hasattr(progress,'checkpoint') else {}
                comic_cbr.convert(temp,converted,issue['pages'],**options)
            except subprocess.TimeoutExpired as err:
                raise ValueError('Comic conversion took too long') from err
            with zipfile.ZipFile(converted) as zip_file:
                comic_cbr.pages(zip_file,issue['pages'])
            progress(99)
            publish(progress,converted,dest)
        else:
            with verified_document(temp,issue['pages']) as doc:
                render_page(doc,1);render_page(doc,doc.page_count)
            publish(progress,temp,dest)
    finally:
        cleanup_partials(temp,converted)

def reader(issue):
    if issue.get('format')=='CBZ':
        with zipfile.ZipFile(issue['dest']) as archive:
            total=len(comic_cbr.pages(archive,issue['pages']))
        return dict(number=issue['issue_number'],title=issue['title'],series=issue['series'],pages=total,edition=issue.get('edition'))
    with verified_document(issue['dest'],issue['pages']) as doc:
        return dict(number=issue['issue_number'],title=issue['title'],series=issue['series'],pages=doc.page_count,edition=issue.get('edition'))

def page(issue, number):
    if issue.get('format')=='CBZ':
        with zipfile.ZipFile(issue['dest']) as archive:
            entry=comic_cbr.pages(archive,issue['pages']).get(number)
            if entry is None:raise HTTPException(404,'Comic page not found')
            b,mime=archive.read(entry[0]),entry[1]
        return Response(b,media_type=mime,headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
    with verified_document(issue['dest'],issue['pages']) as doc:
        if not 1<=number<=doc.page_count:
            raise HTTPException(404,'Comic page not found')
        b=render_page(doc,number)
    return Response(b,media_type='image/jpeg',headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})

def file(issue):
    return FileResponse(issue['dest'],filename=issue['filename'],media_type='application/vnd.comicbook+zip' if issue.get('format')=='CBZ' else 'application/pdf')
