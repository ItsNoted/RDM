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

ORIGIN = 'https://www.peppercarrot.com'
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

def register(app, data, fetch, *, paused, auto_clear):
    root = Path(os.environ.get('RDM_COMICS_ROOT', data/'comics')).resolve()
    root.mkdir(parents=True,exist_ok=True)
    manifest = data/'comics-index.json'
    work = threading.Lock()
    tracker = comic_transfers.register(app,data,paused=paused,auto_clear=auto_clear)
    def bytes_from(url, limit):
        out = bytearray()
        with fetch(url, no_redirects=True, timeout=(5,10)) as response:
            for chunk in response.iter_content(65536):
                out.extend(chunk)
                if len(out)>limit: raise ValueError('Publisher file exceeded its size limit')
        return bytes(out)

    def page_file(row, page):
        try:
            image=bytes_from(page_url(row,page),MAX_PAGE)
        except HTTPError as err:
            if err.response is None or err.response.status_code != 404:
                raise
            image=bytes_from(page_url(row,page,'gif'),MAX_PAGE)
            if image.startswith((b'GIF87a',b'GIF89a')) and image.endswith(b';'):
                return image,'gif'
            raise ValueError('Publisher did not return an intact GIF')
        if not image.startswith(b'\xff\xd8\xff') or not image.endswith(b'\xff\xd9'):
            raise ValueError('Publisher did not return an intact JPEG')
        return image,'jpg'

    def index():
        return parse_feed(manifest.read_bytes()) if manifest.is_file() else []

    def path_for(number):
        return storage_layout.ensure_within(root/SERIES/filename(number), root)

    def series(with_issues=False):
        rows = index()
        result = dict(slug=SLUG,title=TITLE,run_year=RUN_YEAR,description=DESC,license=LICENSE,source=SOURCE,
                      count=len(rows),added=manifest.is_file(),cover=page_url(rows[0]) if rows else
                      page_url(dict(name='ep01_Potion-of-Flight',number=1)),
                      saved=sum(path_for(row['number']).is_file() for row in rows))
        if with_issues:
            result['issues']=[dict(number=row['number'], title=row['title'], pages=row['pages']+2,cover=page_url(row),
                                   filename=filename(row['number']),saved=path_for(row['number']).is_file()) for row in rows]
        return result

    def saved_count():
        try:
            return sum(path_for(row['number']).is_file() for row in index())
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
        result['issues']=files
        result['count']=len(files)
        result['saved']=len(files)
        result['saved_bytes']=sum(row['size_bytes'] for row in files)
        return result

    @app.get('/api/comics')
    def comic_catalog():
        return series(True)

    @app.post('/api/comics/scan')
    def scan_comics():
        if not work.acquire(blocking=False):
            raise HTTPException(409,'Another comic operation is still running')
        tmp = manifest.with_name('.comics-index-'+secrets.token_hex(8))
        try:
            raw=bytes_from(FEED,512*1024)
            parse_feed(raw)
            tmp.write_bytes(raw)
            os.replace(tmp,manifest)
            return series()
        except (OSError,ValueError) as err:
            raise HTTPException(502,'Could not load the publisher’s episode index. The last scan is unchanged.') from err
        finally:
            tmp.unlink(missing_ok=True)
            work.release()

    @app.post('/api/comics/issues/{number:int}/save')
    def save_comic(number: int):
        row=next((row for row in index() if row['number']==number),None)
        if not row: raise HTTPException(404,'Comic issue not found')
        if path_for(number).is_file(): return {'filename':filename(number),'saved':True}
        return tracker.enqueue(number,row['title'],row['pages']+2,lambda progress: save_impl(number,row,progress))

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
                    if time.monotonic()>deadline: raise ValueError('Publisher download took too long')
                    image,extension=page_file(row,page)
                    total+=len(image)
                    if total>MAX_ISSUE: raise ValueError('Issue exceeded its size limit')
                    archive.writestr(f'{order:03d}.{extension}',image)
                    progress(order+1)
            os.link(tmp,dest,follow_symlinks=False)
            return {'filename':dest.name}
        except (OSError,ValueError) as err:
            raise ValueError('A complete comic could not be saved. No partial issue was added.') from err
        finally:
            if tmp: tmp.unlink(missing_ok=True)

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
        row,path=open_saved(number)
        try:
            with zipfile.ZipFile(path) as archive:
                total=len(reader_pages(archive))
        except (OSError,ValueError,zipfile.BadZipFile) as err:
            raise HTTPException(422,'This saved comic could not be opened') from err
        return dict(number=number,title=row['title'],series=TITLE,pages=total)

    @app.get('/api/comics/issues/{number:int}/pages/{page:int}')
    def comic_page(number:int,page:int):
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
        if not any(row['number']==number for row in index()):
            raise HTTPException(404,'Comic issue not found')
        path=path_for(number)
        if not path.is_file(): raise HTTPException(404,'Save this issue first')
        return FileResponse(path, filename=path.name, media_type='application/vnd.comicbook+zip')

    return saved_count
