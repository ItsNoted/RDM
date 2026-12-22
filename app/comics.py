"""Local Comics preview. The only adapter is the creator's public episode API."""
import json
import os
import re
import secrets
import threading
import time
import zipfile
from requests import HTTPError
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
import storage_layout
import comic_transfers
import comic_pdf
import comic_catalog

ORIGIN = 'https://www.peppercarrot.com'
# Display-only thumbnails published by the official Pepper & Carrot episode gallery.
EPISODE_THUMBS = json.loads(Path(__file__).with_name('pepper-carrot-thumbnails.json').read_text(encoding='utf-8'))
FEED = ORIGIN + '/0_sources/episodes.json'
TITLE = 'Pepper & Carrot'
RUN_YEAR = 2014
LICENSE = 'CC BY 4.0'
SOURCE = ORIGIN + '/en/about/index.html'
SLUG = 'pepper-and-carrot'
SERIES = f'{TITLE} ({RUN_YEAR})'
DESC = 'David Revoy’s illustrated fantasy comic about a young witch and her cat. Each listing is a complete English episode.'
NAME = re.compile(r'ep(\d{2})_[A-Za-z0-9][A-Za-z0-9-]{0,119}')
MAX_PAGE = 8 * 1024 * 1024
MAX_ISSUE = 128 * 1024 * 1024

def parse_feed(raw):
    values = json.loads(raw)
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError('Unexpected publisher catalog')
    issues = {}
    for obj in values:
        if not isinstance(obj, dict): continue
        name, pages = obj.get('name'), obj.get('total_pages')
        match = NAME.fullmatch(name) if isinstance(name, str) else None
        languages = obj.get('translated_languages')
        if not match or type(pages) is not int or not 2 <= pages <= 60 or not isinstance(languages,list) or 'en' not in languages: continue
        number = int(match[1])
        if not number or number in issues: raise ValueError('Duplicate or invalid comic issue number')
        issues[number] = dict(number=number, name=name, pages=pages, title=name.split('_',1)[1].replace('-',' '))
    if len(issues) < 5: raise ValueError('The publisher index returned fewer than five complete episodes')
    return sorted(issues.values(), key=lambda row: row['number'])

def read_index(data):
    live = data/'comics-index.json'
    source = live if live.is_file() else Path(__file__).with_name('pepper-carrot-episodes.json')
    try:
        with source.open('rb') as stream:
            return parse_feed(stream.read(512*1024+1))
    except FileNotFoundError:
        return []


def page_url(row, page=None, extension='jpg'):
    suffix = '' if page is None else f'P{page:02d}'
    return f'{ORIGIN}/0_sources/{row["name"]}/low-res/en_Pepper-and-Carrot_by-David-Revoy_E{row["number"]:02d}{suffix}.{extension}'

def filename(number):
    return f'{SERIES} #{number:03d}.cbz'

def metadata(row):
    tree = Element('ComicInfo')
    for tag, val in [
        ('Title',row['title']),('Series',TITLE),('Number',row['number']),
        ('Volume',RUN_YEAR),('Writer','David Revoy'),('Penciller','David Revoy'),
        ('LanguageISO','en'),('Web',SOURCE),('PageCount',row['pages']+2),
        ('Notes',f'Pepper & Carrot by David Revoy. Source: {SOURCE}. Licensed CC BY 4.0: https://creativecommons.org/licenses/by/4.0/. Repackaged as CBZ; images unchanged.')
    ]:
        SubElement(tree,tag).text = str(val)
    return tostring(tree,encoding='utf-8',xml_declaration=True)

def catalog_title_count(data):
    """Count catalog series once per stable slug, including the publisher starter."""
    return len({SLUG, *(series["slug"] for series in comic_pdf.catalog_series(data))})


def register(app, data, fetch, *, paused, auto_clear, admission_lock=None):
    root = Path(os.environ.get('RDM_COMICS_ROOT', data/'comics')).resolve()
    root.mkdir(parents=True,exist_ok=True)
    manifest = data/'comics-index.json'
    work = threading.Lock()
    failed_scan_at = None
    catalog_updates = comic_catalog.Updates(data,fetch)
    tracker = comic_transfers.register(app,data,paused=paused,auto_clear=auto_clear,admission_lock=admission_lock)
    def bytes_from(url, limit, progress=None):
        out = bytearray()
        with fetch(url, no_redirects=True, timeout=(5,10)) as response:
            chunks=response.iter_content(65536)
            if progress is not None:
                chunks=comic_transfers.transfer_chunks(progress,chunks)
            for chunk in chunks:
                out.extend(chunk)
                if len(out)>limit: raise ValueError('Publisher file exceeded its size limit')
        return bytes(out)

    def page_file(row, page, progress=None):
        try:
            image=bytes_from(page_url(row,page),MAX_PAGE,progress)
        except HTTPError as err:
            if err.response is None or err.response.status_code != 404:
                raise
            image=bytes_from(page_url(row,page,'gif'),MAX_PAGE,progress)
            if image.startswith((b'GIF87a',b'GIF89a')) and image.endswith(b';'):
                return image,'gif'
            raise ValueError('Publisher did not return an intact GIF')
        if not image.startswith(b'\xff\xd8\xff') or not image.endswith(b'\xff\xd9'):
            raise ValueError('Publisher did not return an intact JPEG')
        return image,'jpg'

    def index():
        return read_index(data)

    def path_for(number):
        return storage_layout.ensure_within(root/SERIES/filename(number), root)

    def series(with_issues=False):
        rows = index()
        result = dict(slug=SLUG,free=True,verified=True,title=TITLE,run_year=RUN_YEAR,description=DESC,license=LICENSE,source=SOURCE,
                      count=len(rows),added=bool(rows) or SLUG in comic_catalog.bulk_enabled(data),cover=comic_catalog.starter_cover(SLUG),
                      saved=sum(path_for(row['number']).is_file() for row in rows))
        if with_issues:
            result['issues']=[]
            for row in rows:
                number=row['number']
                try: size=path_for(number).stat().st_size
                except OSError: size=0
                result['issues'].append(dict(number=number,title=row['title'],pages=row['pages']+2,cover=page_url(row),
                                             filename=filename(number),saved=bool(size),size_bytes=size,
                                             thumbnail=ORIGIN+EPISODE_THUMBS[str(number)] if str(number) in EPISODE_THUMBS else ''))
        return result

    def pdf_series():
        return comic_pdf.collection(root,data)

    def pdf_issue(number, *, require_saved=False):
        issue=next((i for s in pdf_series() if s['added'] for i in s['issues'] if i['number']==number),None)
        if issue is None or (require_saved and not issue['saved']):
            raise HTTPException(404,'Comic issue not found or not saved')
        return issue

    def public_pdf(issue):
        return {k:v for k,v in issue.items() if k not in ('dest','url','hosts')}

    def saved_count():
        try:
            return sum(path_for(row['number']).is_file() for row in index())+sum(s['saved'] for s in pdf_series())
        except (OSError,ValueError):
            return 0

    @app.get('/api/comics/library')
    def saved_comics():
        result=series(True)
        result['issues']=[row for row in result['issues'] if row['saved']]
        files=[]
        for row in result['issues']:
            try:
                size=path_for(row['number']).stat().st_size
            except FileNotFoundError:
                continue
            files.append(dict(row,size_bytes=size))
        files=[dict(row,series=TITLE,slug=SLUG,issue_number=row['number'],format='CBZ') for row in files]
        pdfs=pdf_series()
        files.extend(public_pdf(i) for s in pdfs for i in s['issues'] if i['saved'])
        saved_slugs={i['slug'] for i in files}
        result['series_list']=[{k:s[k] for k in ('slug','title','run_year','cover')}
                               for s in [result,*pdfs] if s['slug'] in saved_slugs]
        result['issues']=files
        result['count']=len(files)
        result['saved']=len(files)
        result['saved_bytes']=sum(row['size_bytes'] for row in files)
        return result

    @app.get('/api/comics')
    def comics_catalog(catalog: bool=False):
        refreshing=catalog_updates.kick() if catalog else False
        notices=comic_catalog.download_notices(data)
        result=comic_catalog.apply_download_notice(series(True),notices)
        result['catalog_refreshing']=refreshing
        result['series_list']=[
            comic_catalog.apply_download_notice(dict(s,issues=[public_pdf(i) for i in s['issues']]),notices)
            for s in pdf_series()
        ]
        return result

    @app.post('/api/comics/catalog/add-all')
    def add_all_comic_sources(x:dict):
        keys=x.get('keys')
        if not isinstance(keys,list) or not 1<=len(keys)<=350 or any(not isinstance(k,str) for k in keys):
            raise HTTPException(422,'Choose the comic catalog sources to add.')
        available={s['slug'] for s in (*comic_catalog.rows(data),*comic_pdf.rows(data))
                   if not comic_catalog.enabled(data,s)}
        if not index():
            available.add(SLUG)
        known={s['slug'] for s in (*comic_catalog.rows(data),*comic_pdf.rows(data))}|{SLUG}
        if not set(keys)<=known:
            raise HTTPException(409,'The comic catalog changed. Refresh it before adding sources.')
        return {'added':comic_catalog.enable_bulk(data,available.intersection(keys))}

    @app.post('/api/comics/catalog/{slug}/add')
    def add_comic_source(slug: str):
        entry=comic_catalog.enable(data,slug,comic_pdf.rows(data))
        if entry is None:raise HTTPException(404,'Comic source not found')
        return {'count':len(entry['issues']),'slug':slug}

    @app.post('/api/comics/scan')
    def scan_comics():
        nonlocal failed_scan_at
        if not work.acquire(blocking=False):
            raise HTTPException(409,'Another comic operation is still running')
        tmp = manifest.with_name('.comics-index-'+secrets.token_hex(8))
        try:
            raw=bytes_from(FEED,512*1024)
            parse_feed(raw)
            tmp.write_bytes(raw)
            os.replace(tmp,manifest)
            result = series()
            failed_scan_at = None
            return result
        except (OSError,ValueError) as err:
            failed_scan_at = time.time()
            raise HTTPException(502,'Could not load the publisher’s episode index. The last scan is unchanged.') from err
        finally:
            tmp.unlink(missing_ok=True)
            work.release()

    def retry_comic(number,progress):
        if number>=10000:
            issue=pdf_issue(number)
            if not issue['saved']:
                comic_pdf.save(issue,fetch,progress)
            return
        row=next((row for row in index() if row['number']==number),None)
        if not row:
            raise HTTPException(404,'Comic issue not found')
        save_impl(number,row,progress)

    def can_retry_comic(number):
        if number>=10000:
            try:
                return not pdf_issue(number)['saved']
            except HTTPException:
                return False
        return not path_for(number).is_file() and any(row['number']==number for row in index())

    tracker.resolve_run=retry_comic
    tracker.can_retry=can_retry_comic

    @app.post('/api/comics/issues/{number:int}/save')
    def save_comic(number: int):
        if number>=10000:
            issue=pdf_issue(number)
            if issue['saved']: return {'filename':issue['filename'],'saved':True}
            return tracker.enqueue(number,issue['title'],100,lambda progress: comic_pdf.save(issue,fetch,progress))
        row=next((row for row in index() if row['number']==number),None)
        if not row: raise HTTPException(404,'Comic issue not found')
        if path_for(number).is_file(): return {'filename':filename(number),'saved':True}
        return tracker.enqueue(number,row['title'],row['pages']+2,lambda progress: save_impl(number,row,progress))

    @app.post('/api/comics/series/{slug}/download-all')
    def download_all_comics(slug: str):
        if slug == SLUG:
            rows = index()
            if not rows:
                raise HTTPException(404, 'Comic series not found')
            entries = [
                (row['number'], row['title'], row['pages']+2,
                 lambda progress, r=row: save_impl(r['number'], r, progress),
                 lambda n=row['number']: path_for(n).is_file())
                for row in reversed(rows)
            ]
        else:
            chosen = next((s for s in pdf_series() if s['slug']==slug and s['added']), None)
            if chosen is None:
                raise HTTPException(404, 'Comic series not found')
            rows = sorted(chosen['issues'], key=lambda i: (i['issue_number'], i['number']), reverse=True)
            entries = [
                (i['number'], i['title'], 100,
                 lambda progress, issue=i: comic_pdf.save(issue, fetch, progress),
                 lambda issue=i: issue['dest'].is_file())
                for i in rows
            ]
        return tracker.enqueue_batch(entries)

    def save_impl(number,row,progress):
        tmp=None
        try:
            dest=path_for(number)
            if dest.is_file(): return {'filename':dest.name}
            dest.parent.mkdir(exist_ok=True)
            tmp=dest.parent/('.comic-'+secrets.token_hex(10))
            total=0
            deadline=time.monotonic()+100
            with tmp.open('xb') as f, zipfile.ZipFile(f,'w') as archive:
                archive.writestr('ComicInfo.xml',metadata(row))
                for order,page in enumerate((None,*range(row['pages']+1))):
                    comic_transfers.checkpoint(progress)
                    if time.monotonic()>deadline: raise ValueError('Publisher download took too long')
                    image,extension=page_file(row,page,progress)
                    total+=len(image)
                    if total>MAX_ISSUE: raise ValueError('Issue exceeded its size limit')
                    archive.writestr(f'{order:03d}.{extension}',image)
                    progress(order+1)
            comic_transfers.publish(progress,tmp,dest)
            return {'filename':dest.name}
        except (OSError,ValueError) as err:
            raise ValueError('A complete comic could not be saved. No partial issue was added.') from err
        finally:
            if tmp: comic_transfers.cleanup_partials(tmp)

    for row in index():
        path=path_for(row['number'])
        if path.is_file():
            tracker.record_existing(row['number'],row['title'],row['pages']+2,path.stat().st_mtime)

    def open_saved(number):
        row=next((item for item in index() if item['number']==number),None)
        if row is None:
            raise HTTPException(404,'Comic issue not found')
        path=path_for(number)
        if not path.is_file():
            raise HTTPException(404,'Download this issue to your library first')
        if path.stat().st_size>MAX_ISSUE+1024*1024:
            raise HTTPException(422,'This archive is too large for the viewer')
        return row,path

    def reader_pages(archive):
        entries=[]
        seen=set()
        for entry in archive.infolist():
            if not re.fullmatch(r'[0-9]{3}\.(?:jpg|gif)',entry.filename):
                continue
            number=int(entry.filename[:3])
            if number in seen or entry.flag_bits & 1 or entry.file_size>MAX_PAGE:
                raise ValueError('Invalid comic page')
            seen.add(number)
            entries.append(entry)
        entries.sort(key=lambda entry:entry.filename)
        if not 1<=len(entries)<=62 or seen!=set(range(len(entries))):
            raise ValueError('Incomplete comic archive')
        return entries

    @app.get('/api/comics/issues/{number:int}/reader')
    def comic_reader(number:int):
        if number>=10000:
            issue=pdf_issue(number,require_saved=True)
            try: return dict(comic_pdf.reader(issue),slug=issue['slug'])
            except (ValueError,RuntimeError,OSError,zipfile.BadZipFile) as err: raise HTTPException(422,'This saved comic could not be opened') from err
        row,path=open_saved(number)
        try:
            with zipfile.ZipFile(path) as archive:
                total=len(reader_pages(archive))
        except (OSError,ValueError,zipfile.BadZipFile) as err:
            raise HTTPException(422,'This saved comic could not be opened') from err
        return dict(number=number,title=row['title'],series=TITLE,slug=SLUG,pages=total)

    @app.get('/api/comics/issues/{number:int}/pages/{page:int}')
    def comic_page(number:int,page:int):
        if number>=10000:
            issue=pdf_issue(number,require_saved=True)
            try: return comic_pdf.page(issue,page)
            except (ValueError,RuntimeError,OSError,zipfile.BadZipFile) as err: raise HTTPException(422,'This comic page could not be opened') from err
        _,path=open_saved(number)
        try:
            with zipfile.ZipFile(path) as archive:
                entries=reader_pages(archive)
                if not 1<=page<=len(entries):
                    raise HTTPException(404,'Comic page not found')
                entry=entries[page-1]
                with archive.open(entry) as file:
                    contents=file.read(MAX_PAGE+1)
            gif=entry.filename.endswith('.gif')
            valid=(contents.startswith((b'GIF87a',b'GIF89a')) and contents.endswith(b';')) if gif else (
                contents.startswith(b'\xff\xd8\xff') and contents.endswith(b'\xff\xd9'))
            if not valid or len(contents)>MAX_PAGE:
                raise ValueError('Invalid comic image')
        except (OSError,ValueError,zipfile.BadZipFile,RuntimeError,NotImplementedError) as err:
            raise HTTPException(422,'This comic page could not be opened') from err
        return Response(contents, media_type='image/gif' if gif else 'image/jpeg',
                        headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})

    @app.get('/api/comics/issues/{number:int}/file')
    def comic_file(number: int):
        if number>=10000: return comic_pdf.file(pdf_issue(number,require_saved=True))
        if not any(row['number']==number for row in index()):
            raise HTTPException(404,'Comic issue not found')
        path=path_for(number)
        if not path.is_file(): raise HTTPException(404,'Save this issue first')
        return FileResponse(path, filename=path.name, media_type='application/vnd.comicbook+zip')

    def transfer_labels():
        return {i['number']:dict(series=s['title'],slug=s['slug'],issue_number=i['issue_number'],format=i['format'])
                for s in pdf_series() if s['added'] for i in s['issues']}

    tracker.labels=transfer_labels
    saved_count.activity_signals=lambda: (work.locked(),catalog_updates.lock.locked(),failed_scan_at)
    saved_count.retry_tracker=tracker
    saved_count.opds_library=saved_comics
    saved_count.opds_file=comic_file
    return saved_count
