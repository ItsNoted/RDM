import asyncio, tempfile, json, os, sqlite3, re, time, uuid, socket, ipaddress, threading, unicodedata
from pathlib import Path
from functools import lru_cache
import stat
from hashlib import sha256
from urllib.parse import urlparse, urljoin, unquote, parse_qs
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import requests, fitz
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware, DEFAULT_EXCLUDED_CONTENT_TYPES
from pydantic import BaseModel, Field
from sources import PRESETS
import archives
import archive_catalog
import la84_soccer
import archive_source_review
import zip_import
import magazine_search
import catalog_previews
import cover_thumbnails
import catalog_feed
import catalog_push
import aviation_safety_letter
import moss_motoring
import catalog_counts
import catalog_art
import library_freshness
import catalog_issue_expansions
import catalog_publisher_extras
import nintendo_power
import verified_publishers
import publisher_profiles
import farm_publishers
import auto_downloads
import storage_layout
import daily_scan
import initial_scan
import workspace_activity

workspace_imports=workspace_activity.Imports()
from auth import Auth, clean_origin
import source_categories
from contextlib import asynccontextmanager, contextmanager

@contextmanager
def connect(path, timeout=30):
    c=sqlite3.connect(path,timeout=timeout)
    try:
        with c: yield c
    finally: c.close()

import mimetypes
mimetypes.add_type('image/webp', '.webp')

BASE=Path(__file__).resolve().parent
WORKSPACE_TEMPLATE = (BASE / "static/index.html").read_text(encoding="utf-8")
FIELD_STREAM_SOURCE = catalog_feed.load_field_stream(
    BASE / 'source_catalog_field_stream.json', source_categories.LABELS, time.time())
SOURCE_PACK = tuple(json.loads((BASE / 'source_catalog.json').read_text(encoding='utf-8')))
MAGAZINE_COVER_ART = json.loads((BASE / 'magazine_cover_art.json').read_text(encoding='utf-8'))
SOURCE_PACK_URLS = frozenset(source['url'] for source in SOURCE_PACK)
SOURCE_PACK_BY_KEY = {sha256(x['url'].encode()).hexdigest()[:24]: x for x in SOURCE_PACK}
PUBLICATION_DESCRIPTIONS={unicodedata.normalize('NFKC', ' '.join(name.split())).casefold(): desc for name, desc in json.loads((BASE/'publication_descriptions.json').read_text(encoding='utf-8')).items()}
DATA=Path(os.environ.get('MDM_DATA', BASE/'data')).resolve(); DATA.mkdir(parents=True,exist_ok=True)
COVERS=DATA/'covers'; COVERS.mkdir(exist_ok=True)
cover_variants=cover_thumbnails.CoverThumbnails(DATA/'cover-thumbnails')
ROOT=Path(os.environ.get('MDM_STORAGE_ROOT', BASE/'magazines')).resolve(); ROOT.mkdir(parents=True,exist_ok=True)
DB = DATA / 'mdm.sqlite3'
MAX_PARALLEL_DOWNLOADS = 3
pool = ThreadPoolExecutor(max_workers=MAX_PARALLEL_DOWNLOADS, thread_name_prefix="rdm-download")
pdf_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rdm-pdf")
lock = threading.RLock()
cancels = {}
pending_downloads = {}
running_downloads = set()
running_download_hosts = {}
# Byte telemetry is ephemeral. The job DB records only state changes and final sizes.
download_progress = {}
download_progress_lock = threading.Lock()


def sample_download(jid, received, total, speed=0):
    with download_progress_lock:
        download_progress[jid] = (received, total, speed, time.monotonic())


def download_progress_snapshot():
    now = time.monotonic()
    with download_progress_lock:
        return {jid: dict(received=received, total=total, speed=speed if now-at < 2 else 0)
                for jid, (received, total, speed, at) in download_progress.items()}


def discard_download_sample(jid):
    with download_progress_lock:
        download_progress.pop(jid, None)


DEFAULT_MAX_DOWNLOAD_MIB = 2048
MAX_DOWNLOAD_MIB = 16384

def sql(q,p=(),one=False):
    with connect(DB,timeout=30) as c:
        c.row_factory=sqlite3.Row
        r=c.execute(q,p)
        if r.description:
            return (dict(x) if (x:=r.fetchone()) else None) if one else [dict(x) for x in r.fetchall()]
        return r.lastrowid

def download_limit_mib():
    stored = sql("SELECT value FROM settings WHERE key='max_download_mib'", one=True)
    try:
        value = int(stored['value']) if stored else DEFAULT_MAX_DOWNLOAD_MIB
    except (TypeError, ValueError):
        return DEFAULT_MAX_DOWNLOAD_MIB
    return value if 1 <= value <= MAX_DOWNLOAD_MIB else DEFAULT_MAX_DOWNLOAD_MIB


def clean(s):
    return re.sub(r'\s+',' ',re.sub(r'[^\w .()-]',' ',s,flags=re.UNICODE)).strip(' .')[:100] or 'Untitled'

def source(name,url,kind,category=None,queue_initial=False):
    return sql('INSERT INTO sources(name,url,kind,category,status,initial_scan_pending) VALUES(?,?,?,?,?,?)',
               (name,url,kind,source_categories.for_source(name,category),'Queued' if queue_initial else 'Ready',int(queue_initial)))

def publication_id(name, conn):
    name=' '.join(name.split()) or 'Untitled'
    key=unicodedata.normalize('NFKC',name).casefold()
    conn.execute('INSERT OR IGNORE INTO publications(name,name_key) VALUES(?,?)',(name,key))
    return conn.execute('SELECT id FROM publications WHERE name_key=?',(key,)).fetchone()[0]

FREE_URLS=set(farm_publishers.SOURCES)|set(publisher_profiles.SOURCES)|set(verified_publishers.KEYS)|{u for _,u,_ in PRESETS}|{'https://kywoodlandsmagazine.mgcafe.uky.edu/past-issues','https://www.fws.gov/library/collections/fish-wildlife-news','https://magazine.raspberrypi.com/issues','https://spinoff.nasa.gov/spinoff/archives'}

NASA_SPINOFF_2025_PDF='https://ntts-prod.s3.amazonaws.com/t2p/prod/spinoff/NASA.Spinoff_2025_508.pdf'
NASA_SPINOFF_2025_COVER='/static/starter-magazine-covers/nasa-spinoff-2025.webp'
from starter_shelf import STARTER_MAGAZINES, STARTER_MAGAZINE_ART

ONBOARDING_STARTER_URLS=tuple(x['url'] for x in SOURCE_PACK if x['starter'])

def issue(sid,publication,title,date,url,cover='',page='',description='',catalog_only=False,rights=''):
    with connect(DB,timeout=30) as c:
        pid=publication_id(publication,c)
        name=c.execute('SELECT name FROM publications WHERE id=?',(pid,)).fetchone()[0]
        if catalog_only:
            existing=c.execute('SELECT id FROM issues WHERE page=?',(page,)).fetchone()
            if existing: return existing[0]
        src=c.execute('SELECT url,kind FROM sources WHERE id=?',(sid,)).fetchone()
        free=int(not catalog_only and bool(rights or (src and (src[0] in FREE_URLS or src[1]==catalog_feed.KIND))))
        r=c.execute('INSERT OR IGNORE INTO issues(source_id,publication,title,date,url,cover,page,description,publication_id,catalog_only,rights,free) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(sid,name,title,date,url,cover,page,description,pid,int(catalog_only),rights,free))
        if free and cover and urlparse(cover).scheme=='https':
            c.execute("UPDATE issues SET cover=? WHERE url=? AND source_id=? AND coalesce(cover,'')='' AND catalog_only=0",(cover,url,sid))
        if rights: c.execute('UPDATE issues SET rights=?,free=1 WHERE url=?',(rights,url))
        return c.execute('SELECT id FROM issues WHERE url=?',(url,)).fetchone()[0]

def add_pack_entries(c, starter_only=False, queue_initial=False, entries=None, bulk_catalog=False):
    added = queued = 0
    entries = SOURCE_PACK if entries is None else tuple(entries)
    seen = ({catalog_feed.url_key(u) for (u,) in c.execute('SELECT url FROM sources')}
            if bulk_catalog or any(x['kind'] in catalog_feed.KINDS for x in entries) else None)
    for x in entries:
        if starter_only and not x['starter']:
            continue
        if seen is not None:
            normalized=catalog_feed.url_key(x['url'])
            if normalized in seen:
                continue
            seen.add(normalized)
        pending = queue_initial and x['enabled'] and x['kind'] not in initial_scan.SKIP_KINDS
        row = c.execute(
            '''INSERT INTO sources(name,url,kind,category,enabled,status,initial_scan_pending,bulk_catalog_added) VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(url) DO NOTHING''',
            (x['name'],x['url'],x['kind'],source_categories.for_catalog(x['name'],x['category']),int(x['enabled']),'Queued' if pending else 'Ready',int(pending),int(bulk_catalog)),
        )
        added += row.rowcount
        queued += row.rowcount * int(pending)
    return added, queued

def recover_bulk_initial_scans(c):
    # Bulk catalog entries used to bypass their initial scan. Queue only
    # enabled, never-attempted, empty sources that have a supported scanner.
    skipped=tuple(sorted(initial_scan.SKIP_KINDS))
    return c.execute(
        "UPDATE sources SET status='Queued',initial_scan_pending=1,scan_retry_at=0,scan_retry_count=0 "
        "WHERE enabled=1 AND bulk_catalog_added=1 AND coalesce(last_scan,'')='' "
        "AND status='Ready' AND initial_scan_pending=0 "
        "AND kind NOT IN (" + ','.join('?' for _ in skipped) + ") "
        "AND NOT EXISTS(SELECT 1 FROM issues WHERE source_id=sources.id)",
        skipped).rowcount


def init():
    with connect(DB) as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY,name TEXT,url TEXT UNIQUE,kind TEXT,last_scan TEXT DEFAULT '',status TEXT DEFAULT 'Ready'); CREATE TABLE IF NOT EXISTS issues(id INTEGER PRIMARY KEY,source_id INTEGER,publication TEXT,title TEXT,date TEXT,url TEXT UNIQUE,cover TEXT,page TEXT,description TEXT,local_path TEXT DEFAULT '',size INTEGER DEFAULT 0,pages INTEGER DEFAULT 0,body TEXT DEFAULT ''); CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,issue_id INTEGER,status TEXT,received INTEGER DEFAULT 0,total INTEGER DEFAULT 0,speed REAL DEFAULT 0,error TEXT DEFAULT '',destination TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);''')
        source_categories.migrate(c)
        if "enabled" not in {col[1] for col in c.execute("PRAGMA table_info(sources)")}:
            c.execute("ALTER TABLE sources ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1))")
        if 'initial_scan_pending' not in {col[1] for col in c.execute('PRAGMA table_info(sources)')}:
            c.execute('ALTER TABLE sources ADD COLUMN initial_scan_pending INTEGER NOT NULL DEFAULT 0')
        for column in ('bulk_catalog_added','manual_scan_batch','scan_retry_at','scan_retry_count'):
            if column not in {col[1] for col in c.execute('PRAGMA table_info(sources)')}:
                c.execute(f'ALTER TABLE sources ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0')
        auto_downloads.migrate(c)
        if 'rate_limit_attempts' not in {col[1] for col in c.execute('PRAGMA table_info(jobs)')}:
            c.execute('ALTER TABLE jobs ADD COLUMN rate_limit_attempts INTEGER NOT NULL DEFAULT 0')
        if 'retry_state' not in {col[1] for col in c.execute('PRAGMA table_info(jobs)')}:
            c.execute('ALTER TABLE jobs ADD COLUMN retry_state INTEGER NOT NULL DEFAULT 0')
        if 'history_hidden' not in {col[1] for col in c.execute('PRAGMA table_info(jobs)')}:
            c.execute('ALTER TABLE jobs ADD COLUMN history_hidden INTEGER NOT NULL DEFAULT 0')
        if 'failed_at' not in {col[1] for col in c.execute('PRAGMA table_info(jobs)')}:
            c.execute('ALTER TABLE jobs ADD COLUMN failed_at REAL')
        if not c.execute('SELECT 1 FROM sources WHERE url=?',(verified_publishers.CERN,)).fetchone():
            c.execute("UPDATE sources SET url=?,status='Ready',last_scan='' WHERE name='CERN Courier' AND url='https://cern-courier.web.cern.ch/p/magazine/'",(verified_publishers.CERN,))
        if not c.execute('SELECT 1 FROM sources WHERE url=?',(verified_publishers.WIREFRAME,)).fetchone():
            c.execute("UPDATE sources SET url=?,status='Ready',last_scan='' WHERE name='Wireframe' AND url='https://wireframe.raspberrypi.org/issues'",(verified_publishers.WIREFRAME,))
        c.execute('CREATE TABLE IF NOT EXISTS publications(id INTEGER PRIMARY KEY,name TEXT NOT NULL,name_key TEXT UNIQUE NOT NULL)')
        if 'import_category' not in {row[1] for row in c.execute('PRAGMA table_info(publications)')}:
            c.execute("ALTER TABLE publications ADD COLUMN import_category TEXT NOT NULL DEFAULT ''")
        c.execute('CREATE TABLE IF NOT EXISTS imported_pdfs(digest TEXT PRIMARY KEY,issue_id INTEGER NOT NULL)')
        if 'import_description' not in {row[1] for row in c.execute("PRAGMA table_info(publications)")}:
            c.execute("ALTER TABLE publications ADD COLUMN import_description TEXT NOT NULL DEFAULT ''")
        cols={row[1] for row in c.execute('PRAGMA table_info(issues)')}
        if 'publication_id' not in cols: c.execute('ALTER TABLE issues ADD COLUMN publication_id INTEGER REFERENCES publications(id)')
        if 'rights' not in cols: c.execute("ALTER TABLE issues ADD COLUMN rights TEXT NOT NULL DEFAULT ''")
        if 'free' not in cols: c.execute('ALTER TABLE issues ADD COLUMN free INTEGER NOT NULL DEFAULT 0')
        if 'catalog_index_source' not in cols: c.execute("ALTER TABLE issues ADD COLUMN catalog_index_source TEXT NOT NULL DEFAULT ''")
        if 'catalog_only' not in cols: c.execute('ALTER TABLE issues ADD COLUMN catalog_only INTEGER NOT NULL DEFAULT 0')
        for iid,name in c.execute('SELECT id,publication FROM issues WHERE publication_id IS NULL').fetchall():
            pid=publication_id(name,c)
            c.execute('UPDATE issues SET publication_id=? WHERE id=?',(pid,iid))
        c.execute("UPDATE issues SET free=1 WHERE catalog_only=0 AND (rights<>'' OR source_id IN (SELECT id FROM sources WHERE url IN ("+','.join('?' for _ in FREE_URLS)+'))) ',tuple(sorted(FREE_URLS)))
        c.execute('CREATE INDEX IF NOT EXISTS idx_issues_publication ON issues(publication_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_issues_source ON issues(source_id)')
        # These small rank indexes let a page stop when it has enough text matches.
        c.execute('CREATE INDEX IF NOT EXISTS idx_issues_indexer_date ON issues(date,id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_issues_indexer_az ON issues(publication COLLATE NOCASE,title COLLATE NOCASE,id)')
        c.execute("CREATE INDEX IF NOT EXISTS idx_issues_saved ON issues(publication_id) WHERE local_path<>''")
        # Keep collection summaries away from large extracted issue bodies. These
        # additive metadata indexes are safe on both new and existing databases.
        c.execute("CREATE INDEX IF NOT EXISTS idx_issues_insights ON issues(publication_id,local_path,size,rights,source_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_issues_insights_job ON issues(id,source_id,publication_id,publication)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_issues_overview ON issues(publication_id,date DESC,id DESC,publication,title,cover,local_path,size,free,catalog_only,rights,source_id,url)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_jobs_active ON jobs(id) WHERE history_hidden=0 AND status IN ('queued','downloading','processing')")
        c.execute("CREATE INDEX IF NOT EXISTS idx_jobs_recent_failed ON jobs(created DESC,id DESC) WHERE history_hidden=0 AND status='failed'")
        c.execute("CREATE INDEX IF NOT EXISTS idx_sources_work ON sources(status,id) WHERE status IN ('Scanning','Queued')")
        c.execute('CREATE TABLE IF NOT EXISTS view_revisions(name TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0)')
        for table in ('issues', 'sources', 'publications', 'jobs'):
            c.execute('INSERT OR IGNORE INTO view_revisions(name) VALUES(?)', (table,))
            for action in ('INSERT', 'UPDATE', 'DELETE'):
                # Byte progress and speed must not invalidate download history.
                event = 'UPDATE OF status,history_hidden,error' if table == 'jobs' and action == 'UPDATE' else action
                c.execute(f"""CREATE TRIGGER IF NOT EXISTS view_revision_{table}_{action}
                    AFTER {event} ON {table} BEGIN
                    UPDATE view_revisions SET revision=revision+1 WHERE name='{table}'; END""")
        # Preserve the persistent queue on process/container restart. Transfers
        # that were in flight restart from byte zero; completed and canceled jobs
        # are deliberately not revived. The download worker owns its partial.
        c.execute("""UPDATE jobs SET status='queued',received=0,total=0,speed=0,error=''
                     WHERE status IN ('downloading','processing')""")
        c.execute("UPDATE sources SET status='Scan interrupted; scan again' WHERE initial_scan_pending=0 AND status IN ('Scanning','Queued')")
        c.execute("UPDATE sources SET status='Queued' WHERE initial_scan_pending=1 AND enabled=1 AND status IN ('Scanning','Queued')")
        c.execute("UPDATE sources SET initial_scan_pending=0 WHERE initial_scan_pending=1 AND (enabled=0 OR status<>'Queued')")
        recover_bulk_initial_scans(c)
        c.execute('INSERT OR IGNORE INTO settings VALUES("folder",?)',(str(ROOT),))
    fresh_install = False
    with connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
            fresh_install = not c.execute('SELECT 1 FROM sources LIMIT 1').fetchone() and not c.execute('SELECT 1 FROM issues LIMIT 1').fetchone()
            if fresh_install:
                c.execute("INSERT OR IGNORE INTO settings VALUES('discover_start_pending','1')")
            add_pack_entries(c, starter_only=True)
            c.executemany('INSERT OR IGNORE INTO settings VALUES (?,?)',
                          [(key, 'yes') for key in ('seeded', 'presets_v2', 'presets_v3', 'presets_v3_catalog')])
    if fresh_install:
        for source, name, label, date, url, artwork, page, description in STARTER_MAGAZINES:
            sid=sql('SELECT id FROM sources WHERE url=?',(source,),True)['id']
            issue(sid,name,label,date,url,cover=artwork,page=page,description=description)
    with connect(DB) as c:
        c.execute("UPDATE issues SET cover=? WHERE url=? AND publication='NASA Spinoff' AND coalesce(cover,'')=''",(NASA_SPINOFF_2025_COVER,NASA_SPINOFF_2025_PDF))
        if not c.execute('SELECT 1 FROM settings WHERE key="presets_v2"').fetchone():
            c.executemany('INSERT OR IGNORE INTO sources(name,url,kind,category) VALUES(?,?,?,?)',source_categories.with_categories(PRESETS))
            c.execute('INSERT INTO settings VALUES("presets_v2","yes")')
    with connect(DB) as c:
        if not c.execute('SELECT 1 FROM settings WHERE key="presets_v3"').fetchone():
            c.executemany('INSERT OR IGNORE INTO sources(name,url,kind,category) VALUES(?,?,?,?)',source_categories.with_categories(archives.PRESETS))
            c.execute('INSERT INTO settings VALUES("presets_v3","yes")')
    with connect(DB) as c:
        if not c.execute('SELECT 1 FROM settings WHERE key="presets_v3_catalog"').fetchone():
            c.execute('INSERT OR IGNORE INTO sources(name,url,kind,category) VALUES(?,?,?,?)',('Free Magazines PDF','https://freemagazinespdf.com/','freemagazinespdf',source_categories.for_source('Free Magazines PDF')))
            c.execute('INSERT INTO settings VALUES("presets_v3_catalog","yes")')
init()

queue_gate=threading.Condition(lock)
queue_paused=bool(sql("SELECT value FROM settings WHERE key='download_paused' AND value='1'",one=True))
stored_limit = sql("SELECT value FROM settings WHERE key='download_parallelism'", one=True)
download_parallelism = int(stored_limit['value']) if stored_limit and stored_limit['value'] in {'1','2','3'} else 1

def download_host(url):
    try:
        return (urlparse(url or '').hostname or '').lower().removeprefix('www.')
    except ValueError:
        return ''


def rate_limit_delay(retry_after, attempts, now):
    # Retry-After can be a number of seconds or an HTTP date.
    # Never shorten the upstream requested wait; back off on repeat failures.
    fallback = min(3600, 300 * (2 ** min(4, max(0, attempts - 1))))
    try:
        header = str(retry_after or '').strip()
        delay = float(header) if header.isdigit() else parsedate_to_datetime(header).timestamp() - now
        if delay >= 0:
            return max(fallback, delay)
    except (ValueError, TypeError, OverflowError):
        pass
    return fallback


def load_download_host_cooldowns():
    row = sql("SELECT value FROM settings WHERE key='download_host_cooldowns'",one=True)
    try:
        saved=json.loads(row['value']) if row else {}
        now=time.time()
        return {str(host):float(until) for host,until in saved.items() if float(until)>now}
    except (ValueError,TypeError,AttributeError):
        return {}


download_host_cooldowns=load_download_host_cooldowns()


def next_download_job(pending, busy_hosts, cooldowns, now):
    # Honor the configured global parallelism; only a real rate limit gates a host.
    # Hosts in cooldown never block work for other hosts.
    return next((jid for jid,(_,_,host) in pending.items()
                 if cooldowns.get(host,0)<=now),None)


def dispatch_downloads():
    """Admit eligible oldest jobs while holding queue_gate's shared lock."""
    while not queue_paused and pending_downloads and len(running_downloads) < download_parallelism:
        jid=next_download_job(pending_downloads,set(running_download_hosts.values()),download_host_cooldowns,time.time())
        if jid is None:
            return
        iid,dest,host=pending_downloads.pop(jid)
        running_downloads.add(jid)
        running_download_hosts[jid]=host
        pool.submit(run_download,jid,iid,dest,cancels[jid])


def run_download(jid, iid, dest, event):
    try:
        download(jid, iid, dest, event)
    finally:
        with queue_gate:
            running_downloads.discard(jid)
            running_download_hosts.pop(jid,None)
            if jid in pending_downloads and event.is_set():
                pending_downloads.pop(jid,None)
                update_job(jid,status='cancelled',retry_state=0,error='',speed=0)
            if jid not in pending_downloads:
                cancels.pop(jid, None)
            dispatch_downloads()


def schedule_download(jid, iid, dest):
    with queue_gate:
        item=sql('SELECT url FROM issues WHERE id=?',(iid,),True)
        cancels[jid]=threading.Event()
        pending_downloads[jid]=(iid,dest,download_host(item['url'] if item else ''))
        dispatch_downloads()


def defer_rate_limited_download(jid,iid,dest,err):
    # Called under queue_gate, after any incomplete file was cleaned up.
    response=getattr(err,'response',None)
    if response is None or response.status_code!=429:
        return False
    host=running_download_hosts.get(jid,'')
    actual=download_host(getattr(response,'url',''))
    row=sql('SELECT rate_limit_attempts FROM jobs WHERE id=?',(jid,),True)
    attempts=int(row['rate_limit_attempts'] or 0)+1
    now=time.time()
    until=now+rate_limit_delay(response.headers.get('Retry-After'),attempts,now)
    for h in {host,actual}-{''}:
        download_host_cooldowns[h]=max(download_host_cooldowns.get(h,0),until)
    # Persist across service restarts. Do not revive already-failed jobs.
    live={h:t for h,t in download_host_cooldowns.items() if t>now}
    sql("INSERT OR REPLACE INTO settings(key,value) VALUES('download_host_cooldowns',?)",(json.dumps(live),))
    if attempts<=3:
        update_job(jid,status='queued',rate_limit_attempts=attempts,received=0,total=0,speed=0,error='')
        pending_downloads[jid]=(iid,dest,host)
    else:
        update_job(jid,status='failed',rate_limit_attempts=attempts,retry_state=2,received=0,total=0,speed=0,
                   error='Source rate limit persisted after three delayed retries. Retry later.')
    return True


def restore_paused_downloads():
    # Reconstitute all pending work in original admission order. Pausing is
    # persisted independently and dispatch_downloads respects that setting.
    with queue_gate:
        for job in sql("""SELECT j.id,j.issue_id,j.destination,i.local_path,i.catalog_only,i.url
                         FROM jobs j LEFT JOIN issues i ON i.id=j.issue_id
                         WHERE j.status='queued' ORDER BY j.id"""):
            jid=job['id']
            if jid in cancels:
                continue
            if job['catalog_only'] is None or job['catalog_only']:
                update_job(jid,status='interrupted',speed=0,error='Issue no longer available to download.')
                continue
            if job['local_path'] and Path(job['local_path']).is_file():
                size=Path(job['local_path']).stat().st_size
                update_job(jid,status='complete',received=size,total=size,speed=0,error='')
                continue
            cancels[jid]=threading.Event()
            pending_downloads[jid]=(job['issue_id'],job['destination'],download_host(job['url']))
        dispatch_downloads()


def reserve_failed_magazines(*, manual=False):
    with connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        rows=c.execute("""SELECT j.id,j.issue_id,j.destination,i.local_path FROM jobs j JOIN issues i ON i.id=j.issue_id
            WHERE (? OR j.retry_state=1) AND j.status='failed' AND j.history_hidden=0
            AND i.catalog_only=0
            AND NOT EXISTS (SELECT 1 FROM jobs n WHERE n.issue_id=j.issue_id
                            AND (n.id>j.id OR n.status IN ('queued','downloading','processing')))
            ORDER BY j.id""",(int(manual),)).fetchall()
        rows=[(jid,iid,dest) for jid,iid,dest,path in rows if not path or not Path(path).is_file()]
        c.executemany("""UPDATE jobs SET retry_state=2,status='queued',rate_limit_attempts=0,received=0,total=0,speed=0,error=''
                         WHERE id=?""",((r[0],) for r in rows))
    return rows

def retry_drained_downloads():
    # States: 0 = legacy/ineligible, 1 = first attempt, 2 = retry reserved or used.
    # Ordinary work always runs before retry reservations.
    with queue_gate:
        dispatch_downloads()
        if queue_paused or pending_downloads or running_downloads:
            return
        if sql("SELECT 1 FROM jobs WHERE status IN ('queued','downloading','processing') LIMIT 1",one=True):
            return
        reserve_retries()

def reserve_retries(*,manual=False):
    jobs=reserve_failed_magazines(manual=manual)
    for jid,iid,dest in jobs:
        schedule_download(jid,iid,dest)
    return len(jobs)

async def retry_download_loop():
    while True:
        try:
            await asyncio.to_thread(retry_drained_downloads)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('Could not check the drained download queue')
        await asyncio.sleep(2)

def wait_for_queue(event):
    with queue_gate:
        queue_gate.wait_for(lambda: not queue_paused or event.is_set())
        if event.is_set():
            raise InterruptedError()

def validate_url(url):
    u=urlparse(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.port not in (None,80,443): raise ValueError('Use a public HTTP(S) URL on port 80 or 443.')
    for a in socket.getaddrinfo(u.hostname,u.port or (443 if u.scheme=='https' else 80),type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(a[4][0]).is_global: raise ValueError('Private or reserved addresses are blocked.')

def fetch(url, *, timeout=(12,25), same_origin=False, no_redirects=False, allowed_url=None, archive_download=False):
    s=requests.Session(); s.trust_env=False
    origin=(urlparse(url).scheme,urlparse(url).netloc)
    try:
        for _ in range(7):
            if allowed_url is not None and not allowed_url(url):
                raise ValueError('Unexpected archive redirect')
            validate_url(url)
            request_timeout=(timeout[0],60) if archive_download and nintendo_power.archive_file_stream(url) else timeout
            r=s.get(url,stream=True,timeout=request_timeout,allow_redirects=False,headers={'User-Agent':'MDM/0.1 personal magazine manager','Accept-Encoding':'identity'})
            if r.is_redirect:
                url=urljoin(url,r.headers['Location']); r.close()
                if no_redirects or (same_origin and (urlparse(url).scheme,urlparse(url).netloc)!=origin):
                    raise ValueError('Unexpected external redirect')
                continue
            r.raise_for_status(); return r
        raise ValueError('Too many redirects')
    except: s.close(); raise

def fetch_download(url, **options):
    if nintendo_power.archive_file_stream(url):
        options['archive_download']=True
    return fetch(url,**options)


def html(r):
    data=bytearray()
    for chunk in r.iter_content(65536):
        data.extend(chunk)
        if len(data)>5*1024*1024: raise ValueError('Source page exceeds 5 MB')
    return BeautifulSoup(bytes(data),'html.parser')

def update_job(id,**kw):
    if kw.get('status')=='complete':
        kw.setdefault('completed_at',datetime.now(timezone.utc).isoformat(timespec='seconds'))
    if kw.get('status')=='failed':
        kw.setdefault('failed_at',time.time())
    sql('UPDATE jobs SET '+','.join(k+'=?' for k in kw)+' WHERE id=?',(*kw.values(),id))

def swu_drive_id(item):
    """Limit hosted downloads to file previews listed on the official magazine archive."""
    if item['page'] != 'https://swuhealth.gov/magazine/' or item['rights']:
        return None
    u=urlparse(item['url'])
    if u.scheme!='https' or u.netloc!='drive.google.com':
        return None
    m=re.fullmatch(r'/file/d/([A-Za-z0-9_-]{10,100})/view/?',u.path)
    return m[1] if m else None

def swu_public_download(soup,preview_url,file_id):
    p=urlparse(preview_url)
    if p.scheme!='https' or p.netloc!='drive.google.com' or not re.fullmatch(r'/file/d/'+re.escape(file_id)+r'/view/?',p.path):
        raise ValueError('Google Drive did not return the public file preview')
    # Use the Download URL advertised by Drive. Never invent confirmation, session, or sharing values.
    markup=str(soup).replace(r'\u003d','=').replace(r'\u0026','&').replace('&amp;','&')
    for raw in re.findall(r'https://drive\.usercontent\.google\.com/uc\?[^\s"<>\\]+',markup):
        target=urlparse(raw)
        fields=parse_qs(target.query)
        if target.netloc=='drive.usercontent.google.com' and fields=={'id':[file_id],'export':['download']}:
            return raw
    raise ValueError('Google Drive did not advertise an unrestricted public download')

def process_pdf(tmp, iid, rights, event, *, expected_pages=None):
    """Run all PyMuPDF work on the same dedicated worker thread."""
    if event.is_set():
        raise InterruptedError()
    with fitz.open(tmp) as doc:
        if not doc.is_pdf or doc.needs_pass or not len(doc): raise ValueError('File is not a readable PDF')
        if expected_pages is not None and len(doc)!=expected_pages:
            raise ValueError('LA84 did not return the complete indexed issue.')
        page=doc[0]; pix=page.get_pixmap(matrix=fitz.Matrix(420/page.rect.width,420/page.rect.width),alpha=False); pix.save(COVERS/f'{iid}.png')
        pages=len(doc); chunks=[]
        ocr_limit=max(0,min(100,int(os.environ.get('MDM_OCR_PAGES','20')))) if rights else 0
        for n,p in enumerate(doc):
            if event.is_set(): raise InterruptedError()
            txt=p.get_text()
            if n<ocr_limit and len(txt.strip())<30:
                try: txt=p.get_text(textpage=p.get_textpage_ocr(language='eng',dpi=150,full=True))
                except Exception: pass # Missing language data must not prevent saving the PDF.
            chunks.append(txt)
        text='\n'.join(chunks)[:2_000_000]
    return pages, text

def download(jid, iid, dest, event):
    tmp=None
    received=total=0
    pdf_options={}
    try:
        wait_for_queue(event)
        limit_mib=download_limit_mib()
        max_bytes=limit_mib*1024*1024
        item=sql('SELECT * FROM issues WHERE id=?',(iid,),True)
        automatic=sql('SELECT origin FROM jobs WHERE id=?',(jid,),True)['origin']=='automatic'
        if automatic and storage_layout.is_optional_extra(item):
            raise ValueError('Optional extras are only available as individual downloads')
        update_job(jid,status='downloading')
        src=sql('SELECT url,kind FROM sources WHERE id=?',(item['source_id'],),True)
        indexed=item['catalog_index_source']
        archive_reviewed=bool(src and src['kind']==archive_source_review.KIND and indexed==src['url'])
        strict=not archive_reviewed and bool(indexed or (src and src['kind'] in catalog_feed.KINDS))
        dlarc=bool(indexed in catalog_feed.DLARC_RANGES and src and src['kind']==catalog_feed.KIND_V2 and src['url']==indexed)
        field_stream_archive=bool(indexed==catalog_feed.FIELD_STREAM_ARCHIVE and src and
                                  src['kind']==catalog_feed.KIND_V2 and src['url']==indexed and
                                  catalog_feed.field_stream_download_matches(item['url'],item['url']))
        if not archive_reviewed and (indexed or (src and src['kind']==catalog_feed.KIND_V2)):
            entry=curated_source(indexed) if indexed else None
            if (automatic or not src or src['kind']!=catalog_feed.KIND_V2 or src['url']!=indexed
                    or not entry or not any(record.url==item['url'] for record in entry['issues'])):
                raise ValueError('This issue is no longer available for direct download in the curated catalog')
        elif strict and catalog_feed.document_url(src['url'],item['url'])!=item['url']:
            raise ValueError('This catalog file is no longer an eligible publisher PDF')
        if archive_reviewed:
            if automatic or item['catalog_only']:
                raise ValueError('This unverified source only supports manual downloads of public PDFs')
            target=archive_source_review.download_target(src['url'],item['url'])
            r=fetch(target,archive_download=True,allowed_url=nintendo_power.archive_host)
            if 'html' in r.headers.get('Content-Type','').lower():
                r.close()
                raise ValueError('Archive did not return a public PDF')
        elif aviation_safety_letter.matched(src,item['url']):
            if automatic or item['catalog_only'] or item['page']!=aviation_safety_letter.CATALOGUE:
                raise ValueError('Aviation Safety Letter mirror supports manually selected verified issues only.')
            pdf_options['expected_pages']=aviation_safety_letter.records()[item['url']]['pages']
            r=aviation_safety_letter.open_pdf(validate_url,item['url'])
        elif src and src['kind']==la84_soccer.KIND:
            if automatic or item['catalog_only']:
                raise ValueError('The Soccer America archive supports manually selected full issues only.')
            target=item['url']
            pdf_options['expected_pages']=la84_soccer.expected_pages(src['url'],target)
            r=fetch(target,no_redirects=True,allowed_url=lambda candidate:candidate==target)
            media=r.headers.get('Content-Type','').split(';',1)[0].strip().lower()
            if r.status_code!=200 or r.url!=target or media not in ('application/pdf','application/octet-stream'):
                r.close()
                raise ValueError('LA84 did not return the exact public PDF.')
        elif src and src['kind']==archive_catalog.KIND:
            source=indexed_archives().get(src['url'])
            if automatic or not source or item['url'] not in source['paths']:
                raise ValueError('This unverified archive PDF is not available for this download')
            identifier=source['paths'][item['url']]
            if item['url'] in source.get('mirror_urls', ()):
                r=fetch(item['url'],timeout=(12,60),no_redirects=True)
            else:
                target=nintendo_power.public_pdf(fetch,(identifier,),max_bytes) if identifier else item['url']
                r=fetch(target,archive_download=True,allowed_url=nintendo_power.archive_host)
            if 'html' in r.headers.get('Content-Type','').lower():
                r.close()
                raise ValueError('Archive did not return a direct PDF')
        elif src and src['url']==nintendo_power.URL and src['kind']==nintendo_power.KIND:
            if automatic or item['url']!=item['page']:
                raise ValueError('Nintendo Power only supports manually requested archive downloads')
            target=nintendo_power.download_url(fetch,item['page'],max_bytes)
            r=fetch(target,archive_download=True,allowed_url=nintendo_power.archive_host)
            if 'html' in r.headers.get('Content-Type','').lower():
                r.close()
                raise ValueError('Archive did not return a direct PDF')
        elif dlarc:
            r=fetch(item['url'],archive_download=True,allowed_url=lambda candidate:catalog_feed.dlarc_download_matches(indexed,item['url'],candidate))
        elif field_stream_archive:
            r=fetch(item['url'],archive_download=True,allowed_url=lambda candidate:catalog_feed.field_stream_download_matches(item['url'],candidate))
        elif src and src['kind']=='publisher' and src['url']==moss_motoring.ARCHIVE and moss_motoring.is_document(item['url']):
            r=fetch_download(item['url'],no_redirects=True)
            if r.url!=item['url'] or not moss_motoring.is_pdf(r):
                r.close(); raise ValueError('Moss Motoring did not return the expected publisher PDF')
        else:
            r=fetch_download(item['url'],no_redirects=True) if strict else fetch_download(item['url'])
        archive_same_file=((dlarc and catalog_feed.dlarc_download_matches(indexed,item['url'],r.url)) or
                           (field_stream_archive and catalog_feed.field_stream_download_matches(item['url'],r.url)))
        if strict and r.url!=item['url'] and not archive_same_file:
            r.close(); raise ValueError('Unexpected publisher redirect')
        if 'html' in r.headers.get('Content-Type','').lower():
            if strict:
                r.close(); raise ValueError('Publisher did not return a direct PDF')
            if automatic:
                r.close(); raise ValueError('Publisher did not return a direct PDF')
            if item['rights']:
                r.close(); raise ValueError('Archive did not return a direct PDF')
            hosted_id=swu_drive_id(item)
            with r:
                soup=html(r)
                if hosted_id:
                    target=swu_public_download(soup,r.url,hosted_id)
                else:
                    link=next((a for a in soup.select('a[href]') if 'get your free pdf' in a.get_text(' ',strip=True).lower() or urlparse(a['href']).path.lower().endswith('.pdf')),None)
                    if not link: raise ValueError('No public PDF link found on download page')
                    target=urljoin(r.url,link['href'])
            r=fetch_download(target)
            if hosted_id and ('html' in r.headers.get('Content-Type','').lower() or urlparse(r.url).netloc!='drive.usercontent.google.com'):
                r.close()
                raise ValueError('Google Drive requires a browser for this file or did not return a PDF')
        with r:
            if event.is_set(): raise InterruptedError()
            total=int(r.headers.get('Content-Length','0') or 0)
            if total>max_bytes: raise ValueError(f'PDF exceeds {limit_mib} MiB limit')
            sample_download(jid, received, total)
            desired=storage_layout.desired_path(ROOT,dest,item)
            folder=desired.parent
            folder.mkdir(parents=True,exist_ok=True)
            storage_layout.ensure_within(desired,ROOT)
            tmp=folder/f'.mdm-{jid}.part'; last=time.monotonic(); last_received=0
            with tmp.open('wb') as f:
                for chunk in workspace_activity.transfer_rates.measure(r.iter_content(128*1024), lambda: not event.is_set()):
                    if event.is_set(): raise InterruptedError()
                    if not chunk: continue
                    received+=len(chunk)
                    if received>max_bytes: raise ValueError(f'PDF exceeds {limit_mib} MiB limit')
                    f.write(chunk)
                    now=time.monotonic()
                    if now-last>=.2:
                        sample_download(jid, received, total, (received-last_received)/(now-last))
                        last, last_received=now, received
            if total and received!=total: raise ValueError('Incomplete transfer')
        if event.is_set(): raise InterruptedError()
        update_job(jid,status='processing',received=received,total=total or received,speed=0)
        sample_download(jid, received, total or received)
        pages,text=pdf_pool.submit(process_pdf,tmp,iid,item['rights'],event,**pdf_options).result()
        # Different issues can resolve to the same display filename.
        # Allocate the final path at publication time, not before transferring.
        with lock:
            if event.is_set(): raise InterruptedError()
            path=storage_layout.allocate_path(desired,iid)
            storage_layout.ensure_within(path,ROOT)
            os.link(tmp,path,follow_symlinks=False)  # Never overwrite an existing PDF.
            try:
                with connect(DB) as c:
                    c.execute('UPDATE issues SET local_path=?,size=?,pages=?,body=? WHERE id=?',
                              (str(path),received,pages,text,iid))
                    c.execute("""UPDATE jobs SET status='complete',received=?,total=?,speed=0,completed_at=?,
                                 history_hidden=EXISTS(SELECT 1 FROM settings
                                     WHERE key='auto_clear_completed_downloads' AND value='1')
                                 WHERE id=?""",
                              (received,received,datetime.now(timezone.utc).isoformat(timespec='seconds'),jid))
            except Exception:
                path.unlink(missing_ok=True)
                raise
    except Exception as err:
        # Only this worker may remove its partial. Write the terminal status
        # after cleanup, and serialize error/cancel with queue admission.
        cleanup_error=''
        if tmp:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                cleanup_error='Could not remove the incomplete download.'
            tmp=None
        with queue_gate:
            if event.is_set() or isinstance(err,InterruptedError):
                update_job(jid,status='cancelled',retry_state=0,error=cleanup_error,received=received,total=total,speed=0)
            elif not cleanup_error and defer_rate_limited_download(jid,iid,dest,err):
                pass
            else:
                update_job(jid,status='failed',error=cleanup_error or str(err)[:400],received=received,total=total,speed=0)
    finally:
        discard_download_sample(jid)
        if tmp: tmp.unlink(missing_ok=True)

def split_title(label):
    parts=re.split(r'\s+[–—-]\s+',label,maxsplit=1)
    return (parts[0].strip(),parts[1].strip()) if len(parts)==2 else (label,'Issue')

def issue_date(label):
    label=re.sub(r'\b(?:issue|no\.?|number|vol(?:ume)?\.?)\s*#?\s*\d+\b','',label,flags=re.I)
    m=re.search(r'\b(\d{1,2}\s+)?([A-Za-z]+)\s+((?:19|20)\d{2})\b',label)
    if m:
        try: return datetime.strptime((m[1] or '')+m[2]+' '+m[3],'%d %B %Y' if m[1] else '%B %Y').strftime('%Y-%m-%d' if m[1] else '%Y-%m')
        except ValueError: pass
    m=re.search(r'\b(?:19|20)\d{2}(?:-\d{2}(?:-\d{2})?)?\b',label)
    return m[0] if m else ''

def page_links(soup,base,pattern=None):
    host=urlparse(base).hostname; seen=set()
    for a in soup.select('a[href]'):
        url=urljoin(base,a['href']).split('#')[0]; u=urlparse(url)
        if u.scheme not in ('http','https') or u.hostname!=host or url==base or url in seen: continue
        if pattern and not re.fullmatch(pattern,u.path): continue
        label=a.get_text(' ',strip=True) or a.get('title','') or (a.img.get('alt','') if a.img else '')
        if not label: continue
        seen.add(url); yield url,label

def discover_pdfmagaz(s,soup,base):
    count=0
    for page,label in list(page_links(soup,base,r'/\d+-[^/]+/?'))[:50]:
        if sql('SELECT id FROM issues WHERE page=?',(page,),True): continue
        # Metadata only: external file host links are not imported or resolved.
        try:
            with fetch(page) as r: doc=html(r)
            h=doc.find('h1'); label=h.get_text(' ',strip=True) if h else label
            pub,title=split_title(label)
            img=doc.select_one('meta[property="og:image"]')
            cover=urljoin(page,img.get('content','')) if img and img.get('content') else ''
            if not cover:
                img=next((im for im in doc.select('img[src]') if im.get('alt','').strip()==label),None)
                if img: cover=urljoin(page,img['src'])
            if urlparse(cover).scheme not in ('http','https'): cover=''
            text=doc.get_text(' ',strip=True)
            desc='Catalog listing. Attach a publisher-authorized PDF to download.'
            issue(s['id'],pub,title,issue_date(title),page,cover,page,desc,True)
            # Store no outbound link to the unverified listing; use URL only as internal discovery key.
            count+=1
        except Exception: continue
        time.sleep(.25)
    return count

def discover_nested(s,soup,base):
    count=0
    for page,label in list(page_links(soup,base))[:40]:
        if urlparse(page).path.lower().endswith('.pdf'):
            issue(s['id'],s['name'],label,issue_date(label),page); count+=1; continue
        try:
            with fetch(page) as r: doc=html(r)
            heading=doc.find('h1'); label=heading.get_text(' ',strip=True) if heading else label
            pub,title=split_title(label)
            pub,title=s['name'],label
            og=doc.select_one('meta[property="og:image"]'); cover=urljoin(page,og.get('content','')) if og and og.get('content') else ''
            if urlparse(cover).scheme not in ('http','https'): cover=''
            for a in doc.select('a[href]'):
                target=urljoin(page,a['href'])
                if urlparse(target).scheme in ('http','https') and urlparse(target).path.lower().endswith('.pdf'):
                    issue(s['id'],pub,title,issue_date(title),target,cover,page); count+=1
        except Exception: continue
        time.sleep(.25)
    return count

def pdf_links(doc,base,strict=False):
    for a in doc.select('a[href], enclosure[url]'):
        target=urljoin(base,a.get('href') or a.get('url') or '') .split('#')[0]
        if urlparse(target).scheme not in ('http','https'): continue
        label=a.get_text(' ',strip=True)
        path=unquote(urlparse(target).path)
        if not (path.lower().endswith('.pdf') or re.search(r'\b(?:download|get)\b.*\b(?:free|pdf)\b|\bfull pdf\b',label,re.I)): continue
        if re.search(r'contents|sample|preview|excerpt|article only',label,re.I): continue
        if strict and not re.search(r'full (?:issue|pdf)|download.*(?:free|pdf)|free.*pdf',label,re.I): continue
        yield a,target,label

def pdf_metadata(a,target,label,base,fallback=''):
    filename=Path(unquote(urlparse(target).path)).stem
    title=label
    cover=''
    for parent in [a,*list(a.parents)[:5]]:
        if parent.name in ('body','html','main'): break
        links=list(pdf_links_shallow(parent))
        if len(links)>1: break
        img=parent.find('img',src=True)
        if img and not cover: cover=urljoin(base,img['src'])
        h=parent.find(['h2','h3','h4','h5'])
        if h:
            title=h.get_text(' ',strip=True); break
        if img and img.get('alt') and re.search(r'issue|20\d\d|19\d\d|volume',img['alt'],re.I): title=img['alt']; break
    if not title or re.fullmatch(r'(?:download|read|view|free|magazine|pdf|here|online|\s|[()])+',title,re.I): title=fallback or filename
    if not title or title.lower() in ('pdf','download'): title=filename
    if urlparse(cover).scheme not in ('http','https'): cover=''
    return title[:150],issue_date(title) or issue_date(filename),cover

def pdf_links_shallow(parent):
    for a in parent.select('a[href]'):
        if urlparse(a['href']).path.lower().endswith('.pdf') or re.search(r'download.*pdf',a.get_text(' ',strip=True),re.I): yield a

def publisher_scan(s,doc,base,nested=False):
    count=0; seen=set()
    def collect(doc,page,fallback='',strict=False):
        nonlocal count
        for a,target,label in pdf_links(doc,page,strict):
            if target in seen: continue
            if s['name']=='Full Circle Magazine' and not re.search(r'issue\d+_en\.pdf',target,re.I): continue
            title,date,cover=pdf_metadata(a,target,label,page,fallback)
            if s['name']=='Full Circle Magazine':
                n=re.search(r'issue(\d+)_en',target,re.I); title=f'Issue {int(n[1]):03}' if n else title
            if s['name']=='Custom PC':
                n=re.search(r'/issues/(\d+)/pdf',target); 
                if not n: continue
                title=f'Issue {int(n[1]):03}'
            issue(s['id'],s['name'],title,date,target,cover,page); count+=1; seen.add(target)
    collect(doc,base)
    if nested:
        candidates=[]
        for page,label in page_links(doc,base):
            path=urlparse(page).path
            if s['name']=='Full Circle Magazine' and not re.search(r'full.circle.magazine.\d+|/magazine/|/magazines/\d+',path,re.I) and not re.search(r'Full Circle Magazine \d+',label,re.I): continue
            if s['name']=='FreeBSD Journal' and not path.startswith('/our-work/journal/browser-based-edition/'): continue
            if s['name']=='Custom PC' and not re.search(r'custom.pc|cpc',label+' '+path,re.I): continue
            if not re.search(r'issue|magazine|journal|\b20\d{2}\b|\b19\d{2}\b|full.circle|/news/',label+' '+path,re.I) and s['name']!='FreeBSD Journal': continue
            if path.lower().endswith('.pdf'): continue
            candidates.append((page,label))
        for page,label in candidates[:60]:
            try:
                with fetch(page) as r: sub=html(r)
                collect(sub,page,label,strict=s['name'] in ('FreeBSD Journal','Custom PC'))
            except Exception: continue
            time.sleep(.2)
    return count


KENTUCKY_ARCHIVE='https://kywoodlandsmagazine.mgcafe.uky.edu/past-issues'
FWS_ARCHIVE='https://www.fws.gov/library/collections/fish-wildlife-news'
FWS_ISSUE=r'/media/(?:winter|spring|summer|fall)(?:-(?:winter|spring|summer|fall))?-(?:19|20)\d{2}-fish-wildlife-news/?'
FWS_SEEDS=(
    'summer-2026','winter-2026','summer-2025','winter-spring-2025',
    'spring-2024','winter-2024','summer-2023','summer-2006','summer-2004',
)
def official_magazine_scan(s,doc,base):
    host=urlparse(base).hostname
    if s['url']==KENTUCKY_ARCHIVE:
        if host!='kywoodlandsmagazine.mgcafe.uky.edu': raise ValueError('Unexpected Kentucky archive host')
        seen=set()
        for a in doc.select('main a[href]'):
            target=urljoin(base,a['href']).split('#')[0]
            u=urlparse(target)
            if u.scheme!='https' or u.hostname!=host or not u.path.startswith('/sites/kywoodlandsmagazine.ca.uky.edu/files/') or not u.path.lower().endswith('.pdf') or not a.img or u.path.lower().endswith('/cover.pdf') or target in seen: continue
            context=a.parent.get_text(' ',strip=True)
            m=re.search(r'\bVol(?:ume)?\.?\s*(\d+),?\s*Issue\s*(\d+)\b',context,re.I)
            if not m: continue
            title=f'Volume {m[1]}, Issue {m[2]}'
            printed=context[:m.start()].strip()
            issue(s['id'],s['name'],title,issue_date(printed),target,urljoin(base,a.img.get('src','')) if a.img.get('src') else '',base)
            seen.add(target)
        return len(seen)
    if host!='www.fws.gov' or s['url']!=FWS_ARCHIVE: raise ValueError('Unexpected wildlife archive host')
    pages=list(dict.fromkeys([p for p,_ in page_links(doc,base,FWS_ISSUE)]+['https://www.fws.gov/media/'+p+'-fish-wildlife-news' for p in FWS_SEEDS]))
    seen=set()
    for page in pages[:60]:
        try:
            with fetch(page) as r:
                if urlparse(r.url).hostname!=host: continue
                sub=html(r)
            h=sub.select_one('main h1') or sub.find('h1')
            if not h: continue
            label=h.get_text(' ',strip=True)
            m=re.fullmatch(r'((?:winter|spring|summer|fall)(?:\s*[-–/]\s*(?:winter|spring|summer|fall))?\s+((?:19|20)\d{2}))\s+Fish\s*(?:&|and)\s*Wildlife News',label,re.I)
            if not m: continue
            for a in sub.select('a[href]'):
                target=urljoin(page,a['href']).split('#')[0]
                u=urlparse(target)
                if u.scheme!='https' or u.hostname!=host or not u.path.startswith('/sites/default/files/documents/') or not u.path.lower().endswith('.pdf'): continue
                if target not in seen:
                    issue(s['id'],s['name'],m[1],issue_date(m[1]),target,'',page)
                    seen.add(target)
                break
        except (OSError,ValueError):
            continue
        finally:
            time.sleep(.2)
    return len(seen)


def discover_freemagazinespdf(s,soup,base):
    # Catalog metadata only. Never follow download buttons or file-host links.
    hosts={'freemagazinespdf.com','www.freemagazinespdf.com'}
    if urlparse(base).hostname not in hosts: raise ValueError('Unexpected catalog host')
    seen=set(); count=0
    for a in soup.select('article h2 a[href], article h3 a[href], h2 a[href], h3 a[href], a[rel="bookmark"][href]'):
        page=urljoin(base,a['href']).split('#')[0].split('?')[0].rstrip('/')+'/'
        u=urlparse(page); label=a.get_text(' ',strip=True) or a.get('title','')
        if u.hostname not in hosts or u.scheme not in ('http','https') or not re.fullmatch(r'/[a-z0-9-]+/',u.path,re.I) or not label or not re.search(r'\b(?:19|20)\d{2}\b|\b(?:issue|vol|no)\.?\s*\d',label,re.I) or page in seen: continue
        seen.add(page)
        if len(seen)>60: break
        if sql('SELECT id FROM issues WHERE page=?',(page,),True): continue
        card=a.find_parent('article') or a.parent.parent
        img=card.select_one('img') if card else None
        cover=urljoin(base,img.get('data-src') or img.get('src') or '') if img else ''
        if urlparse(cover).scheme not in ('http','https') or urlparse(cover).hostname not in hosts: cover=''
        pub,title=split_title(label)
        if title=='Issue':
            m=re.search(r'\s+(?=(?:issue|vol|no)\.?\s*\d|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4})',label,re.I)
            if m: pub,title=label[:m.start()].strip(),label[m.end():].strip()
            else: title=label
        issue(s['id'],pub[:150],title[:250],issue_date(title),page,cover,page,'Third-party catalog listing; PDF distribution rights not verified. Attach a publisher-authorized PDF to download.',True)
        count+=1
    return count

ADAPTERS={'freemagazinespdf':discover_freemagazinespdf,'pdfmagaz':discover_pdfmagaz,'nested':discover_nested,'publisher':publisher_scan,'publisher_nested':lambda s,d,b:publisher_scan(s,d,b,True)}

def sync_curated_index(s):
    """Reconcile opted-in issue metadata from validated local data; no network."""
    entry=curated_source(s['url'])
    if entry is None:
        raise ValueError('No saved curated index is available for this source; check catalog updates')
    archive=s['url']
    with connect(DB,timeout=30) as c:
        c.execute('BEGIN IMMEDIATE')
        pid=publication_id(s['name'],c)
        name=c.execute('SELECT name FROM publications WHERE id=?',(pid,)).fetchone()[0]
        existing={url for (url,) in c.execute('SELECT url FROM issues WHERE catalog_index_source=?',(archive,))}
        current={x.url for x in entry['issues']}
        # Preserve downloaded files, issue IDs and history. Withdrawn unsaved
        # entries remain records but are no longer offered as direct downloads.
        c.executemany("UPDATE issues SET free=0,catalog_only=1 WHERE url=? AND catalog_index_source=? AND local_path=''",
                      ((url,archive) for url in existing-current))
        def provenance(x):
            if archive!=catalog_feed.FIELD_STREAM_ARCHIVE:
                return archive,''
            if catalog_feed.field_stream_download_matches(x.url,x.url):
                identifier,_,_date=catalog_feed.field_stream_history_parts(x.url)
                return 'https://archive.org/details/'+identifier,'Historical issue from Internet Archive.'
            return archive,'Modern journal from the publisher. Not public domain.'
        c.executemany(
            """INSERT INTO issues(source_id,publication,publication_id,title,date,url,cover,page,description,free,catalog_index_source)
               VALUES(?,?,?,?,?,?,'',?,?,1,?)
               ON CONFLICT(url) DO UPDATE SET source_id=excluded.source_id,title=excluded.title,date=excluded.date,
                   page=excluded.page,free=1,catalog_only=0 WHERE issues.catalog_index_source=excluded.catalog_index_source""",
            ((s['id'],name,pid,x.title,x.date,x.url,*provenance(x),archive) for x in entry['issues']))
        count=sum(1 for (url,) in c.execute('SELECT url FROM issues WHERE catalog_index_source=?',(archive,)) if url in current)
        c.execute('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',
                  (f'{count} curated PDF links found',s['id']))


def store_archive_review(c, sid, name, review):
    """Refresh only rows owned by this archive; preserve IDs and library files."""
    pid=publication_id(name,c)
    name=c.execute('SELECT name FROM publications WHERE id=?',(pid,)).fetchone()[0]
    for row in review.records:
        description = ('Internet Archive issue. Download access and rights are unverified. '
                       'RDM checks for a public PDF when you request a download.')
        old=c.execute("""SELECT id,source_id,catalog_index_source FROM issues WHERE url=?""",(row.url,)).fetchone()
        if old:
            iid,old_sid,indexed=old
            if indexed==review.url and (old_sid==sid or not c.execute(
                    'SELECT 1 FROM sources WHERE id=?',(old_sid,)).fetchone()):
                c.execute("""UPDATE issues SET source_id=?,publication=?,publication_id=?,title=?,date=?,
                             page=?,description=?,free=0,rights='',catalog_only=? WHERE id=?""",
                          (sid,name,pid,row.title,row.date,row.page,description,int(not row.downloadable),iid))
        elif not c.execute('SELECT 1 FROM issues WHERE source_id=? AND publication_id=? AND title=? AND page IN (?,?)',
                          (sid,pid,row.title,row.page,row.url)).fetchone():
            c.execute("""INSERT INTO issues(source_id,publication,publication_id,title,date,url,page,
                          description,free,rights,catalog_only,catalog_index_source)
                          VALUES(?,?,?,?,?,?,?,?,0,'',?,?)""",
                      (sid,name,pid,row.title,row.date,row.url,row.page,description,int(not row.downloadable),review.url))
    indexed=c.execute('SELECT count(*) FROM issues WHERE source_id=? AND catalog_index_source=?',(sid,review.url)).fetchone()[0]
    c.execute('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',
              (f'{indexed} archive issue listings · Unverified',sid))
    return indexed


def scan(sid):
    s=sql('SELECT * FROM sources WHERE id=?',(sid,),True)
    try:
        publisher_extras = catalog_publisher_extras.INDEX.get(s['url'])
        if s['kind'] == 'publisher' and publisher_extras and s['name'] == publisher_extras['name']:
            for pdf, title, stamp in publisher_extras['issues']:
                issue(sid, s['name'], title, stamp, pdf, page=s['url'])
                sql("UPDATE issues SET title=? WHERE url=? AND source_id=? AND title NOT LIKE 'Optional extra:%'",
                    (title,pdf,sid))
        expansion = catalog_issue_expansions.INDEX.get(s['url'])
        if expansion and s['kind'] == expansion['kind']:
            for title, stamp, pdf, page in expansion['rows']:
                issue(sid, expansion['name'], title, stamp, pdf, page=page)
            sql('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',
                (f"{len(expansion['rows'])} archived PDF links found", sid))
            return
        if s['kind']==archive_source_review.KIND:
            try:
                review=archive_source_review.inspect(magazine_search.item_key(s['url']))
            except magazine_search.ArchiveUnavailable as exc:
                raise ValueError('Internet Archive did not finish the check; the previous catalog was kept') from exc
            if len(review.records)<archive_source_review.MIN_ISSUES:
                raise ValueError('No qualifying magazine run found; the previous catalog was kept')
            with connect(DB) as c:
                c.execute('BEGIN IMMEDIATE')
                store_archive_review(c,sid,s['name'],review)
            return
        if s['kind']==la84_soccer.KIND:
            if s['url']!=la84_soccer.ARCHIVE:
                raise ValueError('This LA84 title archive is not supported.')
            with connect(DB) as db:
                pid=publication_id(s['name'],db)
                desc=la84_soccer.listing()['description']
                db.executemany(
                    '''INSERT OR IGNORE INTO issues(source_id,publication,publication_id,title,date,url,page,description,free)
                       VALUES(?,?,?,?,?,?,?,?,1)''',
                    ((sid,s['name'],pid,title,stamp,pdf,page,desc)
                     for title,stamp,pdf,page in la84_soccer.rows()))
                db.execute('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',
                           (f"{len(la84_soccer.ISSUES)} publisher-hosted PDF links found",sid))
            return
        if s['kind']==archive_catalog.KIND:
            entry=indexed_archives().get(s['url'])
            if not entry:
                raise ValueError('This archive index is not available')
            with connect(DB) as db:
                pid=publication_id(entry['name'],db)
                db.executemany(
                    '''INSERT OR IGNORE INTO issues(source_id,publication,publication_id,title,date,url,page,description,free)
                       VALUES(?,?,?,?,?,?,?,?,0)''',
                    ((sid,entry['name'],pid,title,stamp,pdf,page,entry['description'])
                     for title,stamp,pdf,page in (*entry['rows'], *entry['special_rows'])))
                db.execute('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',
                           (f"{entry['issue_count']} unverified archive listings",sid))
            return
        if s['kind']==nintendo_power.KIND and s['url']==nintendo_power.URL:
            with connect(DB) as db:
                pid=publication_id(nintendo_power.NAME,db)
                db.executemany(
                    '''INSERT OR IGNORE INTO issues(source_id,publication,publication_id,title,date,url,page,description,free)
                       VALUES(?,?,?,?,?,?,?,?,0)''',
                    ((sid,nintendo_power.NAME,pid,f'Issue #{number}',stamp,
                      'https://archive.org/details/'+identifiers[0],'https://archive.org/details/'+identifiers[0],
                      nintendo_power.DESCRIPTION) for number,stamp,identifiers in nintendo_power.ROWS))
                db.execute('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',
                           (f'{len(nintendo_power.ROWS)} unverified archive listings',sid))
            return
        if s['kind']==catalog_feed.KIND_V2:
            sync_curated_index(s)
            return
        if s['kind'] in ('public_archive','modernist'):
            count=0
            if s['kind']=='public_archive':
                for item in archives.search(fetch,s)['items']:
                    try:
                        import_archive(s,item['key']); count+=1
                    except ValueError: continue
                    time.sleep(.2)
            else:
                for item in archives.modernist(fetch,html,s):
                    issue(sid,**item); count+=1
            sql('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',(f'{count} public-domain PDFs found (bounded scan)',sid)); return
        if s['kind']==catalog_feed.KIND:
            catalog_feed.publisher_url(s['url'])
            with fetch(s['url'],no_redirects=True) as r:
                if r.url!=s['url']:
                    raise ValueError('Unexpected publisher redirect')
                count=catalog_feed.scan(html(r),s,issue,issue_date)
            status=f'{count} PDF links found' if count else 'No matching issues found; check archive or adapter'
            sql('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',(status,sid))
            return
        try:
            with fetch(s['url']) as r: soup=html(r); base=r.url
        except requests.HTTPError as exc:
            if s['kind']!='publisher' or exc.response is None or exc.response.status_code!=403:
                raise
            if s['url']==aviation_safety_letter.ARCHIVE:
                count=aviation_safety_letter.scan(validate_url,issue,sid,s['name'])
                provider='Government of Canada'
            elif s['url']==moss_motoring.ARCHIVE:
                count=moss_motoring.scan(fetch,issue,sid,s['name'])
                provider='publisher'
            else:
                raise
            if not count:
                raise ValueError(f'Publisher archive returned 403 and no verified {provider} PDF responded') from exc
            status=f'{count} verified {provider} PDF links · publisher archive returned 403'
            sql('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',(status,sid))
            return
        count=0
        if s['kind']=='raspberrypi' and s['url'] not in verified_publishers.KEYS:
            prefix=urlparse(base).path.rstrip('/')
            links=list(dict.fromkeys(urljoin(base,a['href']).rstrip('/') for a in soup.select('a[href]') if re.fullmatch(re.escape(prefix)+r'/\d+/?',urlparse(urljoin(base,a['href'])).path)))[:180]
            for page in links:
                try:
                    with fetch(page) as r: p=html(r)
                    a=next((a for a in p.select('a[href]') if re.fullmatch(r'(?:download (?:free )?pdf|pdf download|get (?:your )?free pdf)',a.get_text(' ',strip=True),re.I)),None)
                    if not a: continue
                    n=int(page.rsplit('/',1)[-1]); date=issue_date(p.get_text(' ',strip=True))
                    img=next((i for i in p.select('img[src]') if 'issue' in i.get('alt','').lower()),None)
                    cover=urljoin(page,img['src']) if img else ''
                    issue(sid,s['name'],f'Issue {n:03}',date,urljoin(page,a['href']),cover,page); count+=1
                except Exception: continue
                time.sleep(.2)
        elif s['url'] in farm_publishers.SOURCES: count=farm_publishers.scan(s['url'],soup,base,fetch,html,issue,issue_date,sid,s['name'])
        elif s['url'] in publisher_profiles.SOURCES: count=publisher_profiles.scan(s['url'],soup,base,fetch,html,issue,issue_date,sid,s['name'])
        elif s['url'] in verified_publishers.KEYS:
            known=set()
            if s['url']==verified_publishers.MAGPI:
                known={int(m[1]) for row in sql('SELECT page FROM issues WHERE source_id=?',(sid,)) if (m:=re.fullmatch(r'https://magazine\.raspberrypi\.com/issues/(\d+)/?',row['page'] or ''))}
            count=verified_publishers.scan(s['url'],soup,base,fetch,html,issue,issue_date,sid,s['name'],known)
        elif s['url'] in (KENTUCKY_ARCHIVE,FWS_ARCHIVE): count=official_magazine_scan(s,soup,base)
        elif s['kind'] in ADAPTERS: count=ADAPTERS[s['kind']](s,soup,base)
        else: count=publisher_scan(s,soup,base)
        sql('UPDATE sources SET last_scan=CURRENT_TIMESTAMP,status=? WHERE id=?',(((f'{count} catalog issues found' if s['kind'] in ('pdfmagaz','freemagazinespdf') else f'{count} PDF links found') if count else 'No matching issues found; check archive or adapter'),sid))
    except Exception as e: sql('UPDATE sources SET status=?,last_scan=CURRENT_TIMESTAMP WHERE id=?',('Error: '+str(e)[:180],sid))

catalog_updates=catalog_feed.CatalogFeed(DATA/'source-catalog-feed.json',source_categories.LABELS,fetch)
curated_updates=catalog_feed.CatalogFeed(DATA/'source-catalog-feed-v2.json',source_categories.LABELS,fetch,version=2)
archive_updates=catalog_feed.CatalogFeed(DATA/'shared-archive-feed.json',source_categories.LABELS,fetch,version=3)
extended_archive_updates=catalog_feed.CatalogFeed(DATA/'extended-archive-feed.json',source_categories.LABELS,fetch,version=4)
additional_archive_updates=catalog_feed.CatalogFeed(DATA/'additional-archive-feed.json',source_categories.LABELS,fetch,version=5)
modern_archive_updates=catalog_feed.CatalogFeed(DATA/'modern-archive-feed.json',source_categories.LABELS,fetch,version=6)

def archive_catalog_feeds():
    return archive_updates, extended_archive_updates, additional_archive_updates, modern_archive_updates
BUNDLED_HISTORICAL = catalog_feed.load_bundled_historical(
    BASE/'bundled_historical_magazines.json',source_categories.LABELS,datetime.now(timezone.utc).timestamp())
BUNDLED_NAMES={catalog_feed.name_key(x['name']) for x in (*SOURCE_PACK,FIELD_STREAM_SOURCE,*BUNDLED_HISTORICAL.values(),la84_soccer.listing())}
BUNDLED_URL_KEYS={catalog_feed.url_key(x['url']) for x in (*SOURCE_PACK,FIELD_STREAM_SOURCE,*BUNDLED_HISTORICAL.values(),la84_soccer.listing())}

def curated_source(url):
    if url==catalog_feed.FIELD_STREAM_ARCHIVE:
        return FIELD_STREAM_SOURCE
    return BUNDLED_HISTORICAL.get(url) or curated_updates.source(url)

def feed_catalog_items():
    # The legacy feed is independently cached and wins any duplicate identity
    # so an already configured legacy source never silently switches scanners.
    names,urls=set(BUNDLED_NAMES),set(BUNDLED_URL_KEYS)
    for entry in (*catalog_updates.items(),*curated_updates.items()):
        name,url=catalog_feed.name_key(entry['name']),catalog_feed.url_key(entry['url'])
        if name not in names and url not in urls:
            names.add(name)
            urls.add(url)
            yield entry

def indexed_archives():
    # A reviewed local archive keeps priority unless the remote entry is a
    # strict continuation of the same issue set. Never replace local PD proof.
    entries = dict(archive_catalog.ENTRIES)
    names = {catalog_feed.name_key(e['name']): url for url, e in entries.items()}
    other = (*catalog_updates.items(), *curated_updates.items())
    reserved_names = BUNDLED_NAMES | {catalog_feed.name_key(nintendo_power.NAME), *(catalog_feed.name_key(e['name']) for e in other)}
    reserved_urls = BUNDLED_URL_KEYS | {catalog_feed.url_key(nintendo_power.URL), *(catalog_feed.url_key(e['url']) for e in other)}
    for e in (entry for feed in archive_catalog_feeds() for entry in feed.items()):
        url = e['url']
        name = catalog_feed.name_key(e['name'])
        if names.get(name, url) != url or name in reserved_names or catalog_feed.url_key(url) in reserved_urls:
            continue
        old = entries.get(url)
        if old and (old['public_domain_verified'] or catalog_feed.name_key(old['name']) != name
                    or not set(old['rows']).issubset(e['rows'])
                    or not set(old['special_rows']).issubset(e['special_rows'])
                    or len(old['paths']) >= len(e['paths'])):
            continue
        entries[url] = e
        names[name] = url
    return entries


def catalog_entries():
    entries=dict(SOURCE_PACK_BY_KEY)
    for key, source in entries.items():
        expanded = catalog_issue_expansions.INDEX.get(source['url'])
        if expanded and source['name'] == expanded['name'] and source['kind'] == expanded['kind']:
            entries[key] = dict(source, issue_count=len(expanded['rows']),
                                latest_issue_year=catalog_issue_expansions.latest_year(expanded),
                                description=expanded['description'])
    if FIELD_STREAM_SOURCE:
        entries[sha256(FIELD_STREAM_SOURCE['url'].encode()).hexdigest()[:24]]=FIELD_STREAM_SOURCE
    entries[sha256(nintendo_power.URL.encode()).hexdigest()[:24]]=dict(
        name=nintendo_power.NAME,url=nintendo_power.URL,category='Computing & Gaming',kind=nintendo_power.KIND,
        description=nintendo_power.DESCRIPTION,issue_count=len(nintendo_power.ROWS),
        latest_issue_year=2012,added_on='2026-12-14',checked_on='2026-12-14',
        catalog_batch='2026-12-14T02:35:00Z',starter=False,enabled=True)
    archives = indexed_archives()
    entries.update((sha256(x['url'].encode()).hexdigest()[:24],x) for x in archives.values())
    entries[sha256(la84_soccer.ARCHIVE.encode()).hexdigest()[:24]]=la84_soccer.listing()
    entries.update((sha256(x['url'].encode()).hexdigest()[:24],x) for x in BUNDLED_HISTORICAL.values())
    entries.update((sha256(x['url'].encode()).hexdigest()[:24],x) for x in feed_catalog_items())
    # Keep the exact bundled issue list when a feed also lists a verified run.
    entries.update((sha256(x['url'].encode()).hexdigest()[:24],x)
                   for x in archives.values() if x['public_domain_verified'])
    return entries

def catalog_status():
    legacy,curated=catalog_updates.status(),curated_updates.status()
    newest=max((x['checked_at'] for x in (legacy,curated) if x['checked_at']),default=None)
    attempted=max((x['attempted_at'] for x in (legacy,curated) if x['attempted_at']),default=None)
    return dict(available=legacy['available'] or curated['available'],stale=legacy['stale'] or curated['stale'],
                checked_at=newest,attempted_at=attempted,revision=max(legacy['revision'],curated['revision']),
                items=sum(1 for _ in feed_catalog_items()),feeds={'legacy':legacy,'curated':curated})

def configured_catalog_id(entry, configured, normalized):
    if entry['kind'] in catalog_feed.KINDS:
        return normalized.get(catalog_feed.url_key(entry['url']))
    return configured.get(entry['url']) or normalized.get(catalog_feed.url_key(entry['url']))

push_notices = catalog_push.CatalogPush(DATA / 'catalog-push.sqlite3')


def catalog_notice_snapshot():
    if not (catalog_updates.status()['available'] and curated_updates.status()['available']):
        return None
    revision = curated_updates.status()['revision']
    ids = tuple(sorted({
        sha256(catalog_feed.url_key(entry['url']).encode()).hexdigest()[:24]
        for entry in feed_catalog_items()
    }))
    return revision, ids


def observe_catalog_push():
    try:
        push_notices.observe(catalog_notice_snapshot())
    except Exception:
        # Do not interrupt the catalog worker or log endpoint/private-key data.
        pass


auth = Auth(DATA / "auth.sqlite3")
daily_scanner=daily_scan.DailyScan(sql,lock,scan, ready=lambda: scheduled_discovery_ready(),
    blocked_ids=lambda: (r['id'] for r in sql("SELECT id FROM sources WHERE bulk_catalog_added=1 AND coalesce(last_scan,'')=''")))
initial_scanner=initial_scan.InitialScan(sql,lock,lambda sid: scan(sid),lambda: daily_scanner.running)
@asynccontextmanager
async def mdm_lifespan(_app):
    auth.initialize()
    restore_paused_downloads()
    retries=asyncio.create_task(retry_download_loop())
    initial_scanner.start()
    daily_scanner.start()
    if os.environ.get('RDM_CATALOG_AUTO_CHECK','1')!='0':
        catalog_updates.start()
        curated_updates.start(observe_catalog_push)
        for feed in archive_catalog_feeds():
            feed.start()
    try:
        yield
    finally:
        retries.cancel()
        await asyncio.gather(retries,return_exceptions=True)
        initial_scanner.close()
        daily_scanner.close()
        catalog_updates.close()
        curated_updates.close()
        for feed in archive_catalog_feeds():
            feed.close()

app=FastAPI(title='Reading Discovery Manager',lifespan=mdm_lifespan)
app.middleware('http')(auth.middleware)
# Compress text/JSON assets on the wire without buffering PDF transfers or real-time SSE.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=3,
                   exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES,'application/pdf','application/octet-stream'))
import web_snapshots
WEB_SNAPSHOT_SOCKET = os.environ.get('RDM_WEB_SNAPSHOT_SOCKET', '')
web_snapshots.register(app, DATA, WEB_SNAPSHOT_SOCKET)
app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')

@app.get('/api/sources/daily')
def daily_scan_status():
    return daily_scanner.status()

if trusted_hosts := os.environ.get('MDM_TRUSTED_HOSTS'):
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=trusted_hosts.split(','),www_redirect=False)

@app.get('/title/{legacy_id}', include_in_schema=False)
def old_publication_link(legacy_id: str):
    if not re.fullmatch(r"[a-z0-9-]{1,62}-[0-9a-f]{16}", legacy_id):
        raise HTTPException(404, "Magazine title not found")
    for row in sql("SELECT DISTINCT publication,publication_id FROM issues WHERE publication_id IS NOT NULL"):
        key = " ".join(row['publication'].lower().split())
        slug = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", key).encode("ascii", "ignore").decode()).strip("-")[:62].rstrip("-") or "magazine"
        if legacy_id == slug + "-" + sha256(key.encode()).hexdigest()[:16]:
            return RedirectResponse("/discover/" + str(row['publication_id']), status_code=301)
    raise HTTPException(404, "Magazine title not found")
def workspace_shell(path):
    # Set the active destination in the first HTML response, before JavaScript
    # and the page's API requests finish loading.
    root, *parts = path.strip('/').split('/')
    view = root or 'discover'
    if root == 'admin':
        section = parts[0] if parts else 'sources'
        view = 'source-catalog' if parts[:2] == ['sources', 'catalog'] else section
    template = WORKSPACE_TEMPLATE.replace("<body>", '<body data-web-snapshots="enabled">') if WEB_SNAPSHOT_SOCKET else WORKSPACE_TEMPLATE
    if view in {'discover', 'source-catalog', 'indexer', 'public-domain', 'library',
                'whats-new', 'files', 'insights', 'downloads', 'about', 'sources', 'settings'}:
        marker = f'data-view="{view}"'
        if view == 'downloads':
            target = marker + ' class="workspace-downloads"'
            template = template.replace(target, marker + ' class="workspace-downloads selected" aria-current="page"', 1)
        else:
            template = template.replace(marker, marker + ' class="selected" aria-current="page"', 1)
    return HTMLResponse(template, headers={'Cache-Control': 'no-store'})


@app.get('/')
@app.get('/insights')
@app.get('/whats-new')
@app.get('/about')
@app.get('/indexer')
@app.get('/indexer/remote')
@app.get('/indexer/find')
@app.get('/discover/books')
@app.get('/discover')
@app.get('/discover/{pid:int}')
@app.get('/public-domain')
@app.get('/public-domain/search')
@app.get('/public-domain/{pid:int}')
@app.get('/files/snapshots')
@app.get('/files/books')
@app.get('/files')
@app.get('/library/{pid:int}/organize')
@app.get('/library/import')
@app.get('/library/missing')
@app.get('/library/books')
@app.get('/library/{pid:int}')
@app.get('/downloads')
@app.get('/downloads/{jid:int}')
@app.get('/admin')
@app.get('/admin/sources')
@app.get('/admin/sources/new')
@app.get('/admin/sources/catalog')
@app.get('/admin/sources/{sid:int}')
@app.get('/admin/settings')
@app.get('/issues/new')
@app.get('/issues/{iid:int}')
@app.get('/issues/{iid:int}/read')
@app.get('/issues/{iid:int}/pdf')
def home(request: Request): return workspace_shell(request.url.path)

@app.get('/library')
def library_home(tab:str=''):
    return workspace_shell('/library')

import library_insights
library_insights.register(app, DATA, sql)

ACTIVE_JOBS_SQL = "jobs.history_hidden=0 AND jobs.status IN ('queued','downloading','processing')"
JOB_ROWS = "SELECT jobs.*,issues.title,issues.publication FROM jobs JOIN issues ON issues.id=jobs.issue_id"
COMPACT_JOB_ROWS = "SELECT jobs.id,jobs.issue_id,jobs.status,jobs.received,jobs.total,jobs.speed FROM jobs JOIN issues ON issues.id=jobs.issue_id"
ISSUE_COLUMNS = "id,source_id,publication,publication_id,title,date,url,cover,page,description,local_path,size,pages,catalog_only,rights,free"
LIST_COLUMNS = "id,source_id,publication,publication_id,title,date,cover,description,local_path,size,catalog_only,rights,free"
SCOPES = {'full','meta','index','sources','source','discover','public','publication','library','files','issue','downloads','updates','library-titles'}


def issue_scope(scope, item):
    if scope == 'issue':
        return 'id=?', (item,)
    if scope == 'publication' or (scope == 'library' and item):
        return 'publication_id=?', (item,)
    if scope == 'discover':
        # Saved public-domain issues also contribute to the global library insight.
        return "(rights='' OR local_path<>'')", ()
    if scope == 'public':
        return "rights<>''", ()
    if scope in ('library', 'updates'):
        return "publication_id IN (SELECT DISTINCT publication_id FROM issues WHERE local_path<>'')", ()
    if scope == 'files':
        return "local_path<>''", ()
    if scope == 'full':
        return '1=1', ()
    return '0', ()


def apply_cover(row, files=None):
    def exists(name):
        return name in files if files is not None else (COVERS/name).is_file()

    iid=row['id']
    local=f'/api/cover/{iid}' if exists(f'{iid}.png') else ''
    publisher=row['cover'] or (local if local and exists(f'{iid}.publisher') else '')
    row['image']=publisher or local
    row['cover_kind']='publisher' if publisher else 'page' if local else ''
    row['cover_backup']=local if local and publisher and local!=publisher else ''


def cover_files():
    with os.scandir(COVERS) as entries:
        return {entry.name for entry in entries if entry.is_file()}


def magazine_job_status(rows):
    samples = download_progress_snapshot()
    for job in rows:
        if job['status']=='downloading' and job['id'] in samples:
            job.update(samples[job['id']])
        pending=pending_downloads.get(job['id'])
        if job['status']=='queued' and pending:
            until=download_host_cooldowns.get(pending[2],0)
            if until>time.time():job['rate_limit_until']=until
        event=cancels.get(job['id'])
        if event is not None and event.is_set() and job['status'] in ('queued','downloading','processing'):
            job['stopping']=True
            job['speed']=0
    return rows


def view_activity(scan=False, compact_jobs=False):
    revisions={row['name']: row['revision'] for row in sql('SELECT name,revision FROM view_revisions')}
    # Cover generation writes files independently of the issue metadata.
    revisions['covers']=str(cover_view_epoch())
    return dict(revisions=revisions,daily_scan=daily_scanner.status() if scan else {},download_paused=queue_paused,
                folder=str(ROOT),
                library_count=sql("SELECT count(*) AS n FROM issues WHERE local_path<>''",one=True)['n'],
                active_jobs=magazine_job_status(sql((COMPACT_JOB_ROWS if compact_jobs else JOB_ROWS)+' WHERE '+ACTIVE_JOBS_SQL+' ORDER BY jobs.id DESC')))


@app.get('/api/jobs/progress')
async def stream_download_progress(request: Request):
    async def events():
        last = None
        deadline = time.monotonic() + 40  # EventSource reconnects through session middleware.
        heartbeat = 0
        while time.monotonic() < deadline and not await request.is_disconnected():
            now = time.monotonic()
            samples = download_progress_snapshot()
            if samples != last:
                yield 'data: '+json.dumps(samples,separators=(',',':'))+'\n\n'
                last, heartbeat=samples,now
            elif now-heartbeat>=12:
                yield ': keepalive\n\n'
                heartbeat=now
            await asyncio.sleep(.25)
    return StreamingResponse(events(),media_type='text/event-stream',
                             headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})


@app.get('/api/activity')
def activity(scan:bool=False, compact_jobs:bool=False):
    return view_activity(scan,compact_jobs)


def catalog_bell_snapshot():
    import catalog_notices
    magazine = [(catalog_feed.url_key(e['url']), e.get('catalog_batch'))
                for e in catalog_entries().values()]
    return catalog_notices.payload(magazine)


@app.get('/api/workspace-activity')
def workspace_activity_status(details:bool=False, alerts:bool=False, alert_details:bool=False):
    tracker=None
    feeds=(catalog_updates,curated_updates)
    result=workspace_activity.snapshot(sql, tracker, paused=queue_paused,
        daily_running=daily_scanner.running, imports=workspace_imports, feeds=feeds,
        comic_signals=lambda: (False,False,None), details=details, legacy_failures=not alerts)
    if alerts:
        result['alerts']=workspace_activity.alerts(sql, tracker, workspace_imports,
            feeds, lambda: (False,False,None), details=alert_details)
        result.update(catalog_bell_snapshot())
    return result


@app.get('/manifest.webmanifest', include_in_schema=False)
def app_manifest():
    return FileResponse(BASE / 'static' / 'manifest.webmanifest', media_type='application/manifest+json')


@app.get('/rdm-push-sw.js', include_in_schema=False)
def push_service_worker():
    return FileResponse(BASE / 'static' / 'rdm-push-sw.js', media_type='text/javascript')


def require_push_https(request):
    if request.url.scheme != 'https':
        raise HTTPException(403, 'Catalog push requires HTTPS.')


@app.get('/api/catalog-push')
def catalog_push_key(request: Request):
    require_push_https(request)
    try:
        return {'public_key': push_notices.public_key()}
    except Exception:
        raise HTTPException(503, 'Catalog push is unavailable.') from None


@app.post('/api/catalog-push/{action}')
async def catalog_push_device(action: str, request: Request):
    require_push_https(request)
    origin = request.headers.get('origin') or request.headers.get('referer')
    if not clean_origin(request, required=True) or (origin and urlparse(origin).scheme != 'https'):
        raise HTTPException(403, 'Cross-origin write denied.')
    if action not in ('status', 'enable', 'disable'):
        raise HTTPException(404, 'Unknown push operation.')
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'Expected JSON.')
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise HTTPException(413, 'Push registration is too large.')
        body.extend(chunk)

    def update():
        payload = json.loads(body)
        if type(payload) is not dict:
            raise ValueError('Invalid push configuration.')
        if action == 'enable':
            return {'id': push_notices.enable(payload, catalog_notice_snapshot())}
        key = payload.get('id')
        if action == 'status':
            return {'enabled': push_notices.enabled(key)}
        push_notices.disable(key)
        return {'enabled': False}

    try:
        return await run_in_threadpool(update)
    except (ValueError, RecursionError):
        raise HTTPException(422, 'Invalid or unsupported browser push configuration.') from None
    except Exception:
        raise HTTPException(503, 'Catalog push is unavailable.') from None


@app.post('/api/workspace-activity/errors/clear')
def clear_workspace_errors():
    cleared=time.time()
    sql("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (workspace_activity.CLEARED_ERRORS,str(cleared)))
    return {'cleared': True}


def publication_descriptions(entries):
    descriptions={catalog_feed.name_key(entry['name']):entry['description']
                  for entry in entries if entry.get('description')}
    if entries:
        descriptions[catalog_feed.name_key(nintendo_power.NAME)]=nintendo_power.DESCRIPTION
        descriptions.update((catalog_feed.name_key(x['name']),x['description'])
                            for x in archive_catalog.ENTRIES.values())
        descriptions.update(PUBLICATION_DESCRIPTIONS)
    return descriptions


class PublicationDescriptionIn(BaseModel):
    description: str = Field(max_length=1200)


@app.patch('/api/publications/{pid}/description')
def edit_publication_description(pid: int, update: PublicationDescriptionIn):
    description=update.description.strip()
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]',description):
        raise HTTPException(422,'Description contains unsupported characters.')
    with connect(DB) as c:
        row=c.execute('SELECT name_key FROM publications WHERE id=?',(pid,)).fetchone()
        if not row:
            raise HTTPException(404,'Magazine title not found.')
        c.execute('UPDATE publications SET import_description=? WHERE id=?',(description,pid))
    if not description:
        description=publication_descriptions(tuple(catalog_entries().values())).get(row[0],'')
    return {'description':description}


def discover_catalog_gap(publication, entries):
    """Count exact catalog rows that a configured source can still add."""
    normal = lambda name: unicodedata.normalize('NFKC', ' '.join(name.split())).casefold()
    key = publication['name_key']
    matches = {entry['url']:entry for entry in entries if normal(entry['name']) == key}
    if not matches:
        return None
    best = None
    for src in sql('SELECT id,name,url,kind FROM sources WHERE enabled=1 ORDER BY id'):
        entry = matches.get(src['url'])
        if not entry or entry['kind'] != src['kind'] or normal(src['name']) != key:
            continue
        # Use only issue lists that the source's scan actually consumes. An
        # estimated total, coverage claim, or search result is not evidence.
        if src['kind'] == archive_catalog.KIND:
            urls = {row[2] for row in (*entry['rows'], *entry['special_rows'])}
        elif src['kind'] == catalog_feed.KIND_V2:
            curated = curated_source(src['url'])
            if not curated:
                continue
            urls = {issue.url for issue in curated['issues']}
        elif src['kind'] == nintendo_power.KIND and src['url'] == nintendo_power.URL:
            urls = {'https://archive.org/details/'+identifiers[0] for _, _, identifiers in nintendo_power.ROWS}
        else:
            continue
        if not urls:
            continue
        # issue.url is unique across the library. Those rows cannot be added
        # by a rescan even if one was previously saved under another source.
        listed = sql('SELECT COUNT(*) AS n FROM issues WHERE url IN (SELECT value FROM json_each(?))',
                     (json.dumps(sorted(urls)),), True)['n']
        missing = len(urls) - listed
        if missing > 0 and (best is None or missing > best['missing']):
            best = {'source_id':src['id'],'missing':missing}
    return best



def overview_revision():
    rows=sql("SELECT name,revision FROM view_revisions WHERE name IN ('issues','sources','publications') ORDER BY name")
    return (str(DB),str(COVERS),cover_view_epoch(),tuple((r['name'],r['revision']) for r in rows))


@lru_cache(maxsize=4)
def cached_library_overview(_revision):
    return library_title_summaries()


def library_title_summaries(query='', include_covers=True):
    # Overview reports indexed saves. Detail/read routes still check actual files.
    files = cover_files() if include_covers else set()
    needle = query.strip()
    match = ("instr(lower(i.publication || ' ' || i.title || ' ' || i.date || ' ' || "
             "i.description || ' ' || i.body),lower(?))>0") if needle else '1'
    # Text search deliberately includes extracted body text. Only the default
    # metadata-only overview can use a covering index.
    access = ' INDEXED BY idx_issues_overview' if not needle else ''
    rows = sql(f"""SELECT i.id,i.publication_id,i.publication,i.title,i.date,i.size,
                              i.cover,{match} AS matched
                       FROM issues i{access} WHERE i.local_path<>'' ORDER BY i.date DESC,i.id DESC""",
               (needle,) if needle else ())
    groups, saved_rows = {}, {}
    saved_bytes = 0
    for row in rows:
        pid = row['publication_id']
        size = row['size'] or 0
        saved_bytes += size
        saved_rows.setdefault(pid, []).append(row)
        if not row['matched']:
            continue
        title = groups.setdefault(pid, dict(id=pid, name=row['publication'], count=0, size=0,
                                            newest=row['date'], oldest=row['date'], newest_id=row['id'],
                                            oldest_id=row['id'], image=title_cover_url(pid, files) if include_covers else '', newer=0))
        title['count'] += 1
        title['size'] += size
        if row['date'] < title['oldest']:
            title['oldest'], title['oldest_id'] = row['date'], row['id']
        if include_covers and not title['image'] and (row['cover'] or f"{row['id']}.png" in files):
            apply_cover(row, files)
            if re.match(r'(?i)^(https?://|/api/cover/\d+$)', row['image']):
                title['image'] = row['image']
    seen = set()
    parsed = {}
    for row in sql("""SELECT i.publication_id,i.title,i.date FROM issues i
                      WHERE i.local_path='' AND i.rights=''
                      AND i.publication_id IN
                      (SELECT DISTINCT publication_id FROM issues WHERE local_path<>'')
                      ORDER BY i.date DESC,i.id DESC"""):
        pid = row['publication_id']
        if pid not in groups:
            continue
        if pid not in parsed:
            parsed[pid] = [library_freshness.parts(r) for r in saved_rows[pid]]
        key = (pid, row['date'], row['title'].strip().lower())
        if key not in seen and library_freshness.is_newer(library_freshness.parts(row), parsed[pid]):
            seen.add(key)
            groups[pid]['newer'] += 1
    return dict(titles=list(groups.values()), saved=len(rows), saved_bytes=saved_bytes)


@app.get('/api/library-titles')
def library_titles(q: str = Query(default='', max_length=300)):
    return library_title_summaries(q)


def missing_issue_key(row):
    label=unicodedata.normalize('NFKC',' '.join((row['title'] or '').split())).casefold()
    date,serial=library_freshness.parts(row)
    return label,date,serial,storage_layout.is_optional_extra(row)


def missing_issue_seen(key, labels, numbers):
    label,date,serial,extra=key
    for other_date in labels.get((extra,label),()):
        if date==other_date:
            return True
    if serial:
        for other_date in numbers.get((extra,serial),()):
            if date and other_date:
                if max(date[0],other_date[0])<=min(date[1],other_date[1]):
                    return True
            elif serial[0] is not None:
                return True
    return False


@lru_cache(maxsize=2)
def missing_catalog_snapshot(_revision, catalog_keys):
    wanted=set(catalog_keys)
    source_ids=[r['id'] for r in sql('SELECT id,url FROM sources') if catalog_feed.url_key(r['url']) in wanted]
    if not source_ids:
        return {}
    # Compare catalog issue metadata to indexed file rows. No disk walk, issue text, or external requests.
    with connect(DB) as c:
        c.row_factory=sqlite3.Row
        c.execute('BEGIN')
        rows=c.execute("""WITH selected AS (SELECT value AS id FROM json_each(?)),
            known AS (SELECT DISTINCT publication_id FROM issues INDEXED BY idx_issues_insights WHERE source_id IN selected AND publication_id IS NOT NULL)
            SELECT i.id,i.publication_id,i.publication,i.title,i.date,i.catalog_only,
                   i.source_id IN selected AS listed, coalesce(i.local_path,'')<>'' AS saved
            FROM issues i INDEXED BY idx_issues_overview WHERE i.publication_id IN known
              AND (i.source_id IN selected OR coalesce(i.local_path,'')<>'')
            ORDER BY saved DESC,i.catalog_only ASC,i.date DESC,i.id DESC""",(json.dumps(source_ids),)).fetchall()
    groups={}
    for row in rows:
        pid=row['publication_id']
        if pid not in groups:
            groups[pid]=dict(id=pid,name=row['publication'],saved=0,known=0,missing=[],extras=[],labels={},numbers={})
        g=groups[pid]
        key=missing_issue_key(row)
        label,date,serial,extra=key
        duplicate=missing_issue_seen(key,g['labels'],g['numbers'])
        if not duplicate:
            g['labels'].setdefault((extra,label),set()).add(date)
            if serial:g['numbers'].setdefault((extra,serial),set()).add(date)
        if row['saved']:
            if not duplicate and not extra:g['saved']+=1
            if row['listed'] and not extra:g['known']+=1
        elif row['listed']:
            if not extra:g['known']+=1
            if not duplicate:
                g['extras' if extra else 'missing'].append(dict(id=row['id'],title=row['title'],date=row['date'],
                                                               catalog_only=bool(row['catalog_only'])))
    for g in groups.values():
        del g['labels'],g['numbers']
        for k in ('missing','extras'):
            g[k].sort(key=lambda item:(item['date'] or '',item['id']),reverse=True)
    return groups


@app.get('/api/library/missing-counts')
def library_missing_counts():
    keys=tuple(sorted({catalog_feed.url_key(entry['url']) for entry in catalog_entries().values()}))
    groups=missing_catalog_snapshot(overview_revision(),keys)
    return {'counts':[[pid,len(group['missing'])] for pid,group in groups.items()]}


def missing_title_rows(pid, issues):
    if issues not in ('regular','extras'):
        raise HTTPException(400,'Invalid issue type')
    keys=tuple(sorted({catalog_feed.url_key(entry['url']) for entry in catalog_entries().values()}))
    g=missing_catalog_snapshot(overview_revision(),keys).get(pid)
    if not g:
        raise HTTPException(404,'This title has no indexed catalog source.')
    return g,g['extras' if issues=='extras' else 'missing']


@app.post('/api/library/missing/{pid:int}/download-all')
def queue_missing_title(pid:int, issues:str=Query('regular'), expected:int=Query(...,ge=1)):
    with lock:
        _, rows=missing_title_rows(pid,issues)
        candidates=json.dumps([r['id'] for r in rows if not r['catalog_only']])
        with connect(DB,timeout=30) as db:
            db.execute('BEGIN IMMEDIATE')
            available=db.execute("""SELECT i.id FROM json_each(?) AS wanted
                JOIN issues i ON i.id=wanted.value
                WHERE i.publication_id=? AND NOT i.catalog_only AND coalesce(i.local_path,'')=''
                  AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.issue_id=i.id
                    AND j.status IN ('queued','downloading','processing','paused'))
                ORDER BY CAST(wanted.key AS INTEGER)""",(candidates,pid)).fetchall()
            if len(available)>expected:
                raise HTTPException(409,'More issues are now available. Review the new count and try again.')
            dest=str(ROOT)
            queued=[(db.execute("INSERT INTO jobs(issue_id,status,destination,retry_state) VALUES(?,?,?,1)",
                     (iid,'queued',dest)).lastrowid,iid) for (iid,) in available]
        for jid,iid in queued:
            schedule_download(jid,iid,dest)
    return {'queued':len(queued)}


@app.get('/api/library/missing')
def library_missing(pid:int=Query(0,ge=0),page:int=Query(1,ge=1,le=100000),
                    q:str=Query('',max_length=100),show:str='missing',issues:str='regular'):
    if show not in ('missing','all') or issues not in ('regular','extras'):
        raise HTTPException(400,'Invalid Missing filters')
    keys=tuple(sorted({catalog_feed.url_key(entry['url']) for entry in catalog_entries().values()}))
    snapshot=missing_catalog_snapshot(overview_revision(),keys)
    def summary(g):
        return {k:g[k] for k in ('id','name','saved','known')}|{'missing':len(g['missing']),'extras':len(g['extras'])}
    if pid:
        g=snapshot.get(pid)
        if not g:
            raise HTTPException(404,'This title has no indexed catalog source.')
        rows=g['extras' if issues=='extras' else 'missing']
        limit=40
        pages=max(1,(len(rows)+limit-1)//limit)
        page=min(pages,page)
        window=rows[(page-1)*limit:page*limit]
        ids=[r['id'] for r in rows]
        active={r['issue_id'] for r in sql("""SELECT DISTINCT issue_id FROM jobs WHERE
            status IN ('queued','downloading','processing','paused') AND issue_id IN (SELECT value FROM json_each(?))""",
            (json.dumps(ids),))} if ids else set()
        return dict(title=summary(g),items=[dict(r,queued=r['id'] in active) for r in window],page=page,pages=pages,
                    downloadable=sum(not r['catalog_only'] and r['id'] not in active for r in rows))
    needle=unicodedata.normalize('NFKC',' '.join(q.split())).casefold()
    results=[summary(g) for g in snapshot.values() if (show=='all' or g['missing'] or g['extras'])
             and needle in unicodedata.normalize('NFKC',g['name']).casefold()]
    results.sort(key=lambda g:(-g['missing'],g['name'].casefold(),g['id']))
    limit=36
    pages=max(1,(len(results)+limit-1)//limit);page=min(pages,page)
    return dict(titles=results[(page-1)*limit:page*limit],total=len(results),page=page,pages=pages)


def indexed_natural_key(value):
    return tuple((1, int(part)) if index % 2 else (0, part.casefold())
                 for index, part in enumerate(re.split(r'([0-9]+)', value)))


@lru_cache(maxsize=4)
def cached_newer_title_counts(_key):
    return tuple(dict(pid=t['id'],name=t['name'],n=t['newer'])
                 for t in library_title_summaries(include_covers=False)['titles'] if t['id'] and t['newer'])


@lru_cache(maxsize=2)
def indexed_search_folders(origin, _issues_revision):
    directories={}
    rows=sql("""SELECT substr(local_path,?) relative FROM issues
                WHERE local_path<>'' AND local_path>=? AND local_path<?""",
             (len(origin)+1,origin,origin[:-1]+'0'))
    for row in rows:
        names=row['relative'].split('/')[:-1]
        if any(not part or part in ('.','..') for part in names):
            continue
        for n in range(1,len(names)+1):
            path='/'.join(names[:n])
            directories[path]=directories.get(path,0)+1
    return tuple((path,path.rsplit('/',1)[-1],count) for path,count in directories.items())


@app.get('/api/files/search')
def search_saved_files(q:str=Query('',max_length=160),folder:str=Query('',max_length=4096),
                       page:int=Query(1,ge=1,le=10000)):
    if '\x00' in folder or (folder and any(not part or part in ('.','..') for part in folder.split('/'))):
        raise HTTPException(400,'Invalid folder')
    tokens=q.split()
    if not tokens:
        return dict(items=[],folders=[],page=1,has_more=False)
    origin=str(ROOT).rstrip('/')+'/'
    prefix=origin+(folder+'/' if folder else '')
    # This range selects the folder and its descendants on SQLite's default binary collation.
    end=prefix[:-1]+'0'
    limit=60
    items=sql("""WITH terms AS (SELECT value FROM json_each(?))
       SELECT id,size,substr(local_path,?) relative FROM issues
       WHERE local_path<>'' AND local_path>=? AND local_path<?
         AND NOT EXISTS(SELECT 1 FROM terms WHERE
           instr(lower(substr(local_path,?)||' '||coalesce(publication,'')||' '||coalesce(title,'')),lower(terms.value))=0)
       ORDER BY relative COLLATE NOCASE,id LIMIT ? OFFSET ?""",
       (json.dumps(tokens),len(origin)+1,prefix,end,len(origin)+1,limit+1,(page-1)*limit))
    revision=sql("SELECT revision FROM view_revisions WHERE name='issues'",one=True)
    folder_tokens=[token.casefold() for token in tokens]
    within=folder+'/' if folder else ''
    matches=[]
    for path,name,count in indexed_search_folders(origin,revision['revision'] if revision else 0):
        if not path.startswith(within):
            continue
        relative=path[len(within):].casefold()
        if relative and all(token in relative for token in folder_tokens):
            matches.append(dict(path=path,name=name,count=count))
    matches.sort(key=lambda row:(row['name'].casefold()!=' '.join(folder_tokens),
                                 row['path'].count('/'),row['path'].casefold(),row['path']))
    start=(page-1)*limit
    return dict(items=items[:limit],folders=matches[start:start+limit],page=page,
                has_more=len(items)>limit or len(matches)>start+limit)


def indexed_files_page(folder, page):
    if len(folder)>4096 or '\x00' in folder or (folder and any(x in ('','.','..') for x in folder.split('/'))):
        raise HTTPException(400,'Invalid folder')
    prefix=str(ROOT).rstrip('/')+'/'+(folder+'/' if folder else '')
    dirs, direct, count = {}, [], 0
    for row in sql("""SELECT id,size,substr(local_path,length(?)+1) AS relative FROM issues
                      WHERE local_path<>'' AND substr(local_path,1,length(?))=?""", (prefix,prefix,prefix)):
        name, sep, rest = (row['relative'] or '').partition('/')
        if not name:
            continue
        count += 1
        if sep:
            dirs[name] = dirs.get(name,0)+1
        else:
            direct.append(dict(name=name,id=row['id'],size=row['size']))
    total=len(dirs)+len(direct)
    per=96
    pages=max(1,(total+per-1)//per)
    page=min(max(1,page),pages)
    start=(page-1)*per
    folders=sorted(dirs,key=indexed_natural_key)
    direct.sort(key=lambda row: (indexed_natural_key(row['name']),row['id']))
    return dict(count=count,page=page,pages=pages,
                folders=[[name,dirs[name]] for name in folders[start:start+per]],
                files=direct[max(0,start-len(folders)):max(0,start+per-len(folders))])


@app.get('/api/state')
def state(compact:bool=False, about:int=0, scope:str='full', item:int=0,
          fast_overviews:bool=False, folder:str='', file_page:int=1, compact_jobs:bool=False):
    if scope not in SCOPES:
        raise HTTPException(400,'Unknown state scope')
    legacy=scope=='full'
    header=view_activity(legacy or scope=='meta',compact_jobs and not legacy)
    where,args=issue_scope(scope,item)
    fast=fast_overviews and scope in ('files','updates')
    issues=[]
    if not compact and not fast and where!='0':
        columns=ISSUE_COLUMNS if scope in ('full','issue') else LIST_COLUMNS
        issues=sql('SELECT '+columns+' FROM issues WHERE '+where+' ORDER BY date DESC,id DESC',args)
        files=cover_files() if len(issues)>100 else None
        for i in issues:
            i['downloaded']=bool(i['local_path'] and Path(i['local_path']).is_file())
            if scope != 'files':
                apply_cover(i,files)
            if scope not in ('full','files','issue'):
                i.pop('local_path')
                i.pop('cover')
                i.pop('cover_kind')
    publication_id=about or (item if scope in ('library','publication') else 0)
    publications=sql('SELECT id,name,name_key,import_category,import_description FROM publications ORDER BY name COLLATE NOCASE') if legacy else (
        sql('SELECT id,name,name_key,import_category,import_description FROM publications WHERE id=?',(publication_id,)) if publication_id else [])
    entries=tuple(catalog_entries().values()) if publication_id or scope=='source' else ()
    descriptions=publication_descriptions(entries)
    catalog_gap = discover_catalog_gap(publications[0], entries) if scope=='publication' and publications else None
    public_art = public_catalog_art.get() if scope == 'publication' and publications else None
    for publication in publications:
        if public_art is not None:
            publication['public_cover'] = catalog_art.for_title(public_art, publication['name'])[0] or title_cover_url(publication['id'], cover_files())
        elif scope=='library':
            publication['public_cover'] = title_cover_url(publication['id'], cover_files())
        key=publication.pop('name_key')
        description=publication.pop('import_description',None) or descriptions.get(key)
        if publication['id']==publication_id and description:
            publication['description']=description
    sources=(sql('SELECT * FROM sources WHERE id=?',(item,)) if scope=='source' else
             sql('SELECT id,category FROM sources') if scope=='discover' else
             sql('SELECT * FROM sources ORDER BY id') if scope in ('full','sources','index') else [])
    counts=sql('SELECT source_id,count(*) AS n FROM issues WHERE source_id IS NOT NULL GROUP BY source_id') if scope=='sources' else []
    source_titles=sql("""SELECT p.id,p.name,count(*) AS n,EXISTS(
                        SELECT 1 FROM issues other WHERE other.publication_id=p.id AND other.rights<>'') AS public
                        FROM issues i JOIN publications p ON p.id=i.publication_id
                        WHERE i.source_id=? GROUP BY p.id ORDER BY p.name COLLATE NOCASE""",(item,)) if scope=='source' else []
    source_description=''
    if scope=='source' and sources:
        source=sources[0]
        name=catalog_feed.name_key(source['name'])
        for title in source_titles:
            if description:=descriptions.get(catalog_feed.name_key(title['name'])):
                title['description']=description
        if len(source_titles)==1 and catalog_feed.name_key(source_titles[0]['name'])==name:
            source_description=source_titles[0].get('description','')
        elif not source_titles and not source.get('last_scan'):
            # Without scans, only exact known single-title catalog entries qualify.
            source_url=catalog_feed.url_key(source['url'])
            for entry in entries:
                titles=entry.get('titles',())
                if (catalog_feed.name_key(entry['name'])==name and catalog_feed.url_key(entry['url'])==source_url
                    and (entry.get('kind') in (archive_catalog.KIND,nintendo_power.KIND)
                         or (len(titles)==1 and catalog_feed.name_key(titles[0]['name'])==name))):
                    source_description=descriptions.get(name,'')
                    break
    missing_pack_sources=len(SOURCE_PACK_URLS - {source['url'] for source in sources}) if legacy else 0
    if legacy or scope=='downloads':
        job_filter,job_args=(' AND jobs.id=?',(item,)) if scope=='downloads' and item else ('',())
        jobs=magazine_job_status(sql(JOB_ROWS+' WHERE jobs.history_hidden=0'+job_filter+' ORDER BY jobs.id DESC',job_args))
    elif scope=='updates':
        jobs=sql(JOB_ROWS+" WHERE jobs.history_hidden=0 AND jobs.status='complete'"
                 " ORDER BY coalesce(nullif(jobs.completed_at,''),jobs.created) DESC,jobs.id DESC LIMIT 30")
    else:
        jobs=[] if compact_jobs and not legacy else header['active_jobs']
    library_overview = {'library_titles':cached_library_overview(overview_revision())} if scope=='library-titles' else {}
    quick = {}
    if fast and scope=='files':
        quick['file_page'] = indexed_files_page(folder,file_page)
    if fast and scope=='updates':
        revisions=header['revisions']
        quick['newer_titles']=cached_newer_title_counts((str(DB),revisions.get('issues'),revisions.get('publications')))
    return dict(**header,**library_overview,**quick,source_pack_missing=missing_pack_sources,source_pack_total=len(SOURCE_PACK),
                download_parallelism=download_parallelism,max_download_mib=download_limit_mib(),auto_clear_completed_downloads=auto_clear_completed_enabled(),
                issues=issues,publications=publications,sources=sources,source_counts=counts,source_titles=source_titles,source_description=source_description,
                catalog_gap=catalog_gap,source_scan_batch=scan_all_status() if scope=='sources' else None,
                source_categories=source_categories.LABELS,jobs=jobs,root=str(ROOT),public_domain_cutoff=archives.cutoff())


def onboarding_starter_ids(c):
    if c.execute("SELECT 1 FROM settings WHERE key='discover_start_done'").fetchone():
        return ()
    if c.execute("SELECT 1 FROM sources WHERE coalesce(last_scan,'')<>'' OR status IN ('Queued','Scanning') LIMIT 1").fetchone():
        return ()
    if c.execute("SELECT 1 FROM issues WHERE local_path<>'' LIMIT 1").fetchone():
        return ()
    return tuple(row[0] for row in c.execute("SELECT id,url,kind FROM sources WHERE enabled=1 ORDER BY id")
                 if row[1] in ONBOARDING_STARTER_URLS and row[2] not in initial_scan.SKIP_KINDS)


def scheduled_discovery_ready():
    with connect(DB) as c:
        pending=c.execute("SELECT 1 FROM settings WHERE key='discover_start_pending'").fetchone()
        return not pending or not onboarding_starter_ids(c)


@app.post('/api/discover/start')
def start_discovery():
    with lock:
        if daily_scanner.running:
            raise HTTPException(409,'A source scan is already running.')
        with connect(DB) as c:
            c.execute('BEGIN IMMEDIATE')
            ids=onboarding_starter_ids(c)
            if not ids:
                return {'count':0}
            c.executemany("UPDATE sources SET status='Queued',initial_scan_pending=1 WHERE id=?", ((i,) for i in ids))
            c.execute("INSERT OR IGNORE INTO settings VALUES('discover_start_done','1')")
            c.execute("INSERT OR IGNORE INTO settings VALUES('discover_start_pending','1')")
    initial_scanner.notify()
    return {'count':len(ids)}


@app.post('/api/discover/dismiss-start')
def dismiss_discovery_start():
    with connect(DB) as c:
        c.executemany('INSERT OR IGNORE INTO settings VALUES (?,?)',(
            ('discover_start_done','1'),('discover_start_guide_dismissed','1')))
    return {'ok':True}


@app.get('/discover/source/{sid:int}', include_in_schema=False)
def discover_catalog_source(sid: int):
    # Keep the link usable while initial indexing runs; resolve from real issues.
    if not sql('SELECT 1 FROM sources WHERE id=?',(sid,),one=True):
        raise HTTPException(404,'Source not found')
    publications=sql("""SELECT publication_id,
        max(CASE WHEN coalesce(rights,'')='' THEN 1 ELSE 0 END) AS discoverable
        FROM issues WHERE source_id=? AND publication_id IS NOT NULL
        GROUP BY publication_id ORDER BY discoverable DESC,publication_id LIMIT 2""",(sid,))
    if len(publications)==1:
        item=publications[0]
        base='/discover/' if item['discoverable'] else '/public-domain/'
        return RedirectResponse(base+str(item['publication_id']),status_code=303)
    if len(publications)>1 and any(item['discoverable'] for item in publications):
        return RedirectResponse(f'/discover?source_id={sid}',status_code=303)
    return RedirectResponse(f'/admin/sources/{sid}',status_code=303)


@app.get('/api/discover-titles')
def discover_titles(q: str = Query(default='', max_length=300), titles_only: bool = False,
                    source_id: int | None = None, page: int = Query(default=0,ge=0,le=100000),
                    order: str = Query(default='added',max_length=12)):
    if page:
        if not q.strip() and source_id is None:
            result = cached_discover_fast_overview(overview_revision())
        else:
            result = build_discover_titles(q,titles_only,source_id,include_remote_art=False)
        rows = ordered_discover_headers(result['titles'],order)
        start=(page-1)*48
        return dict(result,titles=rows[start:start+48],matches=len(rows),page=page)
    if not q.strip() and source_id is None:
        # Legacy clients keep their existing payload and artwork behavior.
        return cached_discover_overview(overview_revision(),discover_overview_window())
    return build_discover_titles(q,titles_only,source_id)


@lru_cache(maxsize=4)
def cached_discover_fast_overview(_revision):
    return build_discover_titles('',False,None,include_remote_art=False)


def ordered_discover_headers(rows,order):
    rows=sorted(rows,key=lambda row: -(row['id'] or 0))
    if order in ('az','issues','year-new','year-old'):
        rows.sort(key=lambda row: row['name'].casefold())
    if order=='issues':
        rows.sort(key=lambda row: -row['count'])
    elif order in ('year-new','year-old'):
        rows.sort(key=lambda row: (not row['year'],row['year']*(1 if order=='year-old' else -1)))
    elif order in ('new','old'):
        field='newest' if order=='new' else 'oldest'
        present=[row for row in rows if row[field]]
        missing=[row for row in rows if not row[field]]
        rows=sorted(present,key=lambda row:row[field],reverse=order=='new')+missing
    return rows


@app.get('/api/discover-title-art')
def discover_title_art(ids: str = Query(default='',max_length=700)):
    if not re.fullmatch(r'[0-9]{1,12}(?:,[0-9]{1,12}){0,47}',ids):
        return {}
    ids=list(dict.fromkeys(int(x) for x in ids.split(',')))
    rows=sql('SELECT id,name FROM publications WHERE id IN ('+','.join('?' for _ in ids)+')',ids)
    art=public_catalog_art.get() if rows else {}
    return {row['id']:url for row in rows if (url:=catalog_art.for_title(art,row['name'])[0])}


@lru_cache(maxsize=4)
def cached_discover_overview(_revision,_time_window):
    return build_discover_titles('',False,None)


def build_discover_titles(q,titles_only,source_id,include_remote_art=True):
    if source_id is not None and source_id < 1:
        raise HTTPException(422,'Invalid source ID.')
    # Fetch searchable issue IDs only for a search, and never export issue rows.
    query = q.strip()
    title_query = query.casefold() if titles_only else ''
    match = set(search(q, 'discover')) if query and not titles_only else None
    sql_query = """SELECT i.id,i.publication_id,i.publication,i.date,i.cover,i.local_path,i.size,
                   i.free,i.catalog_only,i.rights,i.source_id,i.url,s.category,s.url AS source_url,s.kind AS source_kind
                   FROM issues i INDEXED BY idx_issues_overview LEFT JOIN sources s ON s.id=i.source_id
                   WHERE (i.rights='' OR i.local_path<>'')"""
    if source_id is not None:
        sql_query += ' AND i.source_id=?'
    sql_query += ' ORDER BY i.date DESC,i.id DESC'
    files=cover_files()
    titles, category_ranks = {}, {}
    title_ids=set()
    public_domain_sources={url:entry['paths'] for url,entry in archive_catalog.ENTRIES.items()
                           if entry.get('public_domain_verified') is True}
    has_other_issues=set()
    saved, saved_bytes = 0, 0
    for row in sql(sql_query,(source_id,) if source_id is not None else ()):
        # Overview counts indexed saves; opening the title verifies its files.
        downloaded=bool(row['local_path'])
        if downloaded:
            saved+=1
            saved_bytes+=row['size'] or 0
        if row['rights']:
            continue
        pid=row['publication_id']
        title_ids.add(pid)
        # Evaluate before filtering so a search cannot make a mixed publication look verified.
        if (row['source_kind'] != archive_catalog.KIND
                or row['url'] not in public_domain_sources.get(row['source_url'], ())):
            has_other_issues.add(pid)
        if row['category']:
            rank=(row['category']=='General Collections',row['source_id'],row['category'])
            if pid not in category_ranks or rank<category_ranks[pid]:
                category_ranks[pid]=rank
        if title_query and title_query not in row['publication'].casefold():
            continue
        if match is not None and row['id'] not in match:
            continue
        date=row['date'] or ''
        t=titles.setdefault(pid,dict(id=pid,name=row['publication'],count=0,saved=0,
            oldest=date,newest=date,year=0,free=False,catalog_only=True,covers=[]))
        t['count']+=1
        t['saved']+=downloaded
        if date:
            t['oldest']=date
        year=re.match(r'^(\d{4})(?:$|-)',date)
        if year:
            t['year']=max(t['year'],int(year[1]))
        t['free'] |= bool(row['free'])
        t['catalog_only'] &= bool(row['catalog_only'])
        if len(t['covers'])<6 and (row['cover'] or f"{row['id']}.png" in files):
            apply_cover(row,files)
            for url in (row['image'],row['cover_backup']):
                if (url in STARTER_MAGAZINE_ART or re.match(r'(?i)^(https?://|/api/cover/\d+$)', url)) and url not in t['covers'] and len(t['covers'])<6:
                    t['covers'].append(url)
    public_art = public_catalog_art.get() if titles and include_remote_art else {}
    for pid,t in titles.items():
        t['public_cover'] = catalog_art.for_title(public_art, t['name'])[0] or title_cover_url(pid, files)
        t['category']=category_ranks.get(pid,(0,0,'General Collections'))[2]
        t['public_domain_verified']=pid not in has_other_issues
    with connect(DB) as c:
        onboarding=bool(onboarding_starter_ids(c))
        flags={key for (key,) in c.execute("SELECT key FROM settings WHERE key IN ('discover_start_pending','discover_start_guide_dismissed')")}
        show_starter_guide=(onboarding or 'discover_start_pending' in flags) and 'discover_start_guide_dismissed' not in flags
    return dict(titles=list(titles.values()),total=len(title_ids),saved=saved,saved_bytes=saved_bytes,
                onboarding=onboarding,show_starter_guide=show_starter_guide)


@app.get('/api/indexer/find')
def find_magazines(q: str = Query(min_length=1,max_length=120),
                   page: int = Query(default=1,ge=1,le=magazine_search.MAX_PAGE)):
    try:
        results=magazine_search.search(q,page)
    except ValueError as err:
        raise HTTPException(400,str(err)) from err
    except magazine_search.ArchiveUnavailable as err:
        raise HTTPException(503,'Internet Archive search is unavailable right now. Try again or search directly on Internet Archive.') from err
    if results['items']:
        configured={}
        for source in sql('SELECT id,url FROM sources ORDER BY id'):
            key=magazine_search.item_key(source['url'])
            if key:
                configured.setdefault(key,source['id'])
        for item in results['items']:
            item['source_id']=configured.get(magazine_search.item_key(item['url']))
    return results


def configured_archive_source(c, key):
    return next((sid for sid,url in c.execute('SELECT id,url FROM sources ORDER BY id')
                 if key==magazine_search.item_key(url)),None)


@app.get('/api/indexer/find/{item}/check')
def check_magazine_source(item:str):
    if not magazine_search.IDENTIFIER.fullmatch(item):
        raise HTTPException(400,'Invalid Internet Archive listing.')
    with connect(DB) as c:
        sid=configured_archive_source(c,item)
    if sid:
        return {'source_id':sid}
    try:
        review=archive_source_review.inspect(item)
    except ValueError as err:
        raise HTTPException(400,str(err)) from err
    except magazine_search.ArchiveUnavailable as err:
        raise HTTPException(503,'Internet Archive did not finish this check. Try again.') from err
    count=len(review.records)
    return dict(title=review.title,url=review.url,count=count,minimum=archive_source_review.MIN_ISSUES,
                downloadable=sum(row.downloadable for row in review.records),
                token=archive_source_review.checks.remember(review) if count>=archive_source_review.MIN_ISSUES and any(row.downloadable for row in review.records) else None,
                sample=[dict(title=row.title,date=row.date) for row in review.records[:3]])


class ReviewedArchiveIn(BaseModel):
    token:str=Field(min_length=20,max_length=60)
    name:str=Field(min_length=1,max_length=100)
    category:str=Field(min_length=1,max_length=50)


@app.post('/api/sources/archive-review')
def save_reviewed_archive(x:ReviewedArchiveIn):
    review=archive_source_review.checks.get(x.token)
    if not review or len(review.records)<archive_source_review.MIN_ISSUES or not any(row.downloadable for row in review.records):
        raise HTTPException(409,'Check the archive again before saving it as a source.')
    name=' '.join(x.name.split())
    if not name:
        raise HTTPException(422,'Enter a source title.')
    try:
        category=source_categories.for_source(name,x.category)
    except ValueError as err:
        raise HTTPException(422,str(err)) from err
    with connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        sid=configured_archive_source(c,magazine_search.item_key(review.url))
        if sid:
            return {'id':sid,'added':False}
        sid=c.execute('INSERT INTO sources(name,url,kind,category) VALUES(?,?,?,?)',
                      (name,review.url,archive_source_review.KIND,category)).lastrowid
        count=store_archive_review(c,sid,name,review)
        if count<archive_source_review.MIN_ISSUES:
            raise HTTPException(409,'Not enough distinct issues can be added. Matching issues are already indexed.')
    return dict(id=sid,added=True,issues=count)




INDEXER_COLUMNS = ('SELECT i.id,i.publication,i.publication_id,i.title,i.date,i.source_id,i.free,'
                   'i.rights,i.catalog_only,i.local_path,i.size,coalesce(s.name,"Manual / removed source") AS source_name')
INDEXER_JOIN = ' LEFT JOIN sources s ON s.id=i.source_id'
INDEXER_MATCH = ("instr(lower(coalesce(i.publication,'')||' '||coalesce(i.title,'')||' '||"
                 "coalesce(i.date,'')||' '||coalesce(i.description,'')||' '||"
                 "coalesce(i.body,'')||' '||coalesce(s.name,'')),lower(?))>0")
INDEXER_ORDERS = {'new':'i.date DESC,i.id DESC','old':'i.date ASC,i.id ASC',
                  'az':'i.publication COLLATE NOCASE,i.title COLLATE NOCASE,i.id'}


def indexer_rows(c, order, predicate, filters, needle, source_id, wanted, offset):
    suffix=' ORDER BY '+order+' LIMIT ? OFFSET ?'
    if not needle:
        return c.execute(INDEXER_COLUMNS+' FROM issues i'+INDEXER_JOIN+predicate+suffix,(*filters,wanted,offset)).fetchall()
    if not source_id and offset+wanted<=512:
        # Read text only for a bounded slice in display order. A full requested
        # page here is final; later records cannot outrank any of these rows.
        # Materialize IDs first so miss-heavy queries cannot cause unbounded
        # random reads of large issue bodies through the rank indexes.
        probe=(INDEXER_COLUMNS+' FROM (SELECT i.id FROM issues i'+predicate+' ORDER BY '+order+
               ' LIMIT 2048) r CROSS JOIN issues i ON i.id=r.id'+INDEXER_JOIN+
               ' WHERE '+INDEXER_MATCH+suffix)
        rows=c.execute(probe,(*filters,needle,wanted,offset)).fetchall()
        if len(rows)==wanted:
            return rows
    # Rare matches, empty queries for this term and deep pages use a sequential
    # text scan (or just the selected source), followed by the original sort.
    # Letting SQLite walk a rank index here can otherwise reread a large DB out of order.
    access=' INDEXED BY idx_issues_source' if source_id else ' NOT INDEXED'
    return c.execute(INDEXER_COLUMNS+' FROM issues i'+access+INDEXER_JOIN+predicate+
                     ' AND '+INDEXER_MATCH+suffix,(*filters,needle,wanted,offset)).fetchall()


@app.get('/api/indexer')
def indexer(q:str='',source_id:int=0,tag:str='all',sort:str='new',page:int=1,limit:int=50,lo:int=0,hi:int=9999,count:str='exact'):
    if count not in ('exact','deferred','only') or tag not in ('all','free','public-domain','unknown') or sort not in INDEXER_ORDERS or not 1<=limit<=100 or not 1<=page<=100000 or not 0<=lo<=hi<=9999 or len(q)>300: raise HTTPException(400,'Invalid search filters')
    clauses=['1=1']; args=[]
    if source_id: clauses.append('i.source_id=?'); args.append(source_id)
    if tag=='free': clauses.append('i.free=1 AND i.catalog_only=0')
    if tag=='public-domain': clauses.append("i.rights<>'' AND i.catalog_only=0")
    if tag=='unknown': clauses.append("i.free=0 AND i.rights='' ")
    if lo or hi!=9999: clauses.append('CAST(substr(i.date,1,4) AS INTEGER) BETWEEN ? AND ?'); args.extend([lo,hi])
    predicate=' WHERE '+' AND '.join(clauses)
    needle=q.strip()
    with connect(DB) as c:
        c.row_factory=sqlite3.Row
        total=None
        if count!='deferred':
            # A source join is only needed when text search includes its name.
            count_where=' FROM issues i'+(INDEXER_JOIN if needle else '')+predicate
            if needle: count_where+=' AND '+INDEXER_MATCH
            total=c.execute('SELECT count(*)'+count_where,(*args,needle) if needle else args).fetchone()[0]
            if count=='only':
                return dict(total=total)
        rows=[dict(r) for r in indexer_rows(c,INDEXER_ORDERS[sort],predicate,args,needle,source_id,
                                          limit+(count=='deferred'),(page-1)*limit)]
    has_more=len(rows)>limit
    rows=rows[:limit]
    for i in rows:
        path=i.pop('local_path'); i['downloaded']=bool(path and Path(path).is_file())
    result=dict(items=rows,total=total,page=page,limit=limit)
    if count=='deferred': result['has_more']=has_more
    return result

@app.get('/api/search')
def search(q:str='',scope:str='full',item:int=0):
    if scope not in SCOPES:
        raise HTTPException(400,'Unknown search scope')
    where,args=issue_scope(scope,item)
    return [x['id'] for x in sql('SELECT id FROM issues WHERE '+where+
             ' AND instr(lower(publication||" "||title||" "||date||" "||description||" "||body),lower(?))>0',(*args,q))]
class SourceIn(BaseModel):
    name:str=Field(min_length=1,max_length=100); url:str=Field(min_length=8,max_length=2048); kind:str='web'; category:str|None=Field(default=None,max_length=50)
@app.post('/api/sources')
def add_source(x:SourceIn):
    if x.kind not in ('web','rss','direct','raspberrypi','nested','pdfmagaz','publisher','publisher_nested','public_archive','modernist','freemagazinespdf'): raise HTTPException(400,'Unknown source type')
    try:
        category=source_categories.for_source(x.name,x.category)
    except ValueError as e:
        raise HTTPException(422,str(e))
    try:
        validate_url(x.url)
        kind='pdfmagaz' if urlparse(x.url).hostname in ('pdfmagaz.in','www.pdfmagaz.in') else x.kind
        if urlparse(x.url).hostname in ('freemagazinespdf.com','www.freemagazinespdf.com'): kind='freemagazinespdf'
        if kind=='freemagazinespdf' and urlparse(x.url).hostname not in ('freemagazinespdf.com','www.freemagazinespdf.com'): raise ValueError('Use a Free Magazines PDF URL for this adapter')
        if kind=='pdfmagaz' and urlparse(x.url).hostname not in ('pdfmagaz.in','www.pdfmagaz.in'): raise ValueError('Use a PDFMagaz URL for this adapter')
        if kind=='public_archive': archives.collection(x.url)
        if kind=='modernist' and (urlparse(x.url).hostname!='modjourn.org' or not re.fullmatch(r'/journal/(?:[^/]+/?)?',urlparse(x.url).path)): raise ValueError('Use a Modernist Journals journal archive URL')
        queued=kind not in initial_scan.SKIP_KINDS
        sid=source(x.name.strip(),x.url,kind,category,queue_initial=queued)
    except Exception as e: raise HTTPException(400,str(e))
    if kind=='direct': issue(sid,x.name,x.name,'',x.url)
    if queued: initial_scanner.notify()
    return {'id':sid,'queued':queued}
def catalog_preview_urls(entry):
    if not entry:
        return ()
    source=entry['url']
    profile=publisher_profiles.SOURCES.get(source,{})
    hosts={urlparse(source).hostname,*profile.get('pdf_hosts',())}
    accepted=[]
    for url in entry.get('preview_pdfs',()):
        parsed=urlparse(url)
        if (parsed.scheme=='https' and parsed.netloc in hosts and
                parsed.path.lower().endswith('.pdf') and url not in accepted):
            accepted.append(url)
    return tuple(accepted[:2])

catalog_preview_store=catalog_previews.CatalogPreviews(
    DATA/'catalog-previews',fetch,lambda data:pdf_pool.submit(catalog_previews.render_first_page,data).result(timeout=12))

@app.get('/api/sources/catalog/{key}/cover')
def catalog_source_cover(key:str):
    urls=catalog_preview_urls(SOURCE_PACK_BY_KEY.get(key))
    cached=catalog_preview_store.get(key,urls) if urls else None
    if cached is None:
        raise HTTPException(404,'Catalog preview unavailable')
    return FileResponse(cached,media_type='image/png',headers={'Cache-Control':'private, max-age=86400'})

def source_cover_choices():
    pictures=cover_files()
    covers={}
    query="""SELECT id,source_id,cover FROM issues WHERE source_id IS NOT NULL
             ORDER BY source_id,date DESC,id DESC"""
    for row in sql(query):
        sid=row['source_id']
        if sid in covers and len(covers[sid])>=6:
            continue
        if not row['cover'] and f"{row['id']}.png" not in pictures:
            continue
        apply_cover(row,pictures)
        urls=covers.setdefault(sid,[])
        for url in (row['image'],row['cover_backup']):
            if url and re.match(r'(?i)^(https?://|/api/cover/\d+$)',url) and url not in urls and len(urls)<6:
                urls.append(url)
    return covers


@lru_cache(maxsize=2)
def cached_source_cover_choices(_revision):
    return source_cover_choices()


@lru_cache(maxsize=2)
def cached_source_years(_revision, current_year):
    return {row['source_id']:row['year'] for row in sql(
        "SELECT source_id, max(CAST(substr(date,1,4) AS INTEGER)) AS year FROM issues "
        "WHERE source_id IS NOT NULL AND (date GLOB '[0-9][0-9][0-9][0-9]' OR date GLOB '[0-9][0-9][0-9][0-9]-*') "
        "AND CAST(substr(date,1,4) AS INTEGER) BETWEEN 1000 AND ? GROUP BY source_id", (current_year+1,))}


public_catalog_counts = catalog_counts.Cache(fetch)
public_catalog_art = catalog_art.Cache(fetch)


@app.get('/api/sources/catalog/enrichment')
async def source_catalog_enrichment():
    art, counts = await asyncio.gather(
        asyncio.to_thread(public_catalog_art.get),
        asyncio.to_thread(public_catalog_counts.get),
    )
    covers={}
    if art:
        for key,row in catalog_entries().items():
            url,credit,link=catalog_art.for_title(art,row['name'])
            if url:
                covers[key]=dict(public_cover=url,public_cover_credit=credit,public_cover_link=link)
    return dict(covers=covers,listed_counts=counts)


@app.get('/api/sources/catalog')
def source_catalog(defer_remote:bool=False):
    configured = {row['url']:row['id'] for row in sql('SELECT id,url FROM sources')}
    current_year=datetime.now(timezone.utc).year
    revision=overview_revision()
    known_years=cached_source_years(revision,current_year)
    items = []
    entries=catalog_entries()
    covers=cached_source_cover_choices(revision)
    public_art = {} if defer_remote else public_catalog_art.get()
    normalized={catalog_feed.url_key(u):sid for u,sid in configured.items()}
    for key,x in entries.items():
        titles = [dict(**t, description=PUBLICATION_DESCRIPTIONS.get(unicodedata.normalize('NFKC',' '.join(t['name'].split())).casefold(),''))
                  for t in x.get('titles', ())]
        description = x.get('description') or (titles[0]['description'] if len(titles)==1 else '')
        cover_url=x.get('cover_url') or ''
        cover_parts=urlparse(cover_url)
        cover_host=urlparse(x['url']).hostname
        if cover_parts.scheme!='https' or cover_parts.netloc!=cover_host:
            cover_url=''
        cover_link=x.get('cover_link') or ''
        if urlparse(cover_link).scheme!='https':
            cover_link=''
        curated_cover = ''
        if x.get('starter') and (BASE/'static'/'starter-magazine-covers'/f'{key}.webp').is_file():
            curated_cover = f'/static/starter-magazine-covers/{key}.webp'
        if x['kind']==catalog_feed.KIND_V2 and x['url']==catalog_feed.COMPUTER_ENTERTAINER_ARCHIVE:
            curated_cover = '/static/licensed-catalog-covers/computer-entertainer.webp'
            cover_link = ''  # Required attribution travels with the asset in the repository.
        if x['url']==catalog_feed.FIELD_STREAM_ARCHIVE:
            curated_cover = '/static/licensed-catalog-covers/field-stream.webp'
            cover_link = ''
        source_id=configured_catalog_id(x,configured,normalized)
        issue_covers = covers.get(source_id, [])
        preview = catalog_preview_urls(x)
        artist_file = MAGAZINE_COVER_ART.get(x['url'], '')
        if (not curated_cover and not issue_covers and not cover_url and not preview
                and re.fullmatch(r'[a-z0-9-]+\.webp', artist_file)
                and (BASE / 'static' / 'licensed-catalog-covers' / artist_file).is_file()):
            curated_cover = f'/static/licensed-catalog-covers/{artist_file}'
        snapshot_year=x.get('latest_issue_year')
        snapshot_year=snapshot_year if type(snapshot_year) is int and 1000<=snapshot_year<=current_year+1 else 0
        latest_issue_year=max(known_years.get(source_id,0),snapshot_year) or None
        public_cover, public_cover_credit, public_cover_link = catalog_art.for_title(public_art, x['name'])
        items.append(dict(key=key,name=x['name'],url=x['url'],category=x['category'],kind=x['kind'],
                          configured_id=source_id,issue_count=x.get('issue_count'),checked_on=x.get('checked_on'),
                          public_domain_verified=(archive_catalog.ENTRIES.get(x['url']) is x and
                                                  x.get('public_domain_verified') is True),
                          latest_issue_year=latest_issue_year,
                          added_on=x.get('added_on'),catalog_batch=x.get('catalog_batch'),description=description,titles=titles,
                          issue_covers=issue_covers,curated_cover=curated_cover,cover_url=cover_url,
                          public_cover=public_cover,public_cover_credit=public_cover_credit,public_cover_link=public_cover_link,
                          cover_credit=x.get('cover_credit') if cover_url and cover_link else None,cover_link=cover_link,
                          preview_url=f'/api/sources/catalog/{key}/cover' if preview else ''))
    listed_counts = None if defer_remote else public_catalog_counts.get()
    return {'items':items,'feed':catalog_status(),'listed_counts':listed_counts,'deferred_remote':defer_remote,
            'latest_batch':max((catalog_recency(x) for x in entries.values()),default='')}

@app.post('/api/sources/catalog/check')
def check_source_catalog():
    # Distinct caches must remain independent when one feed fails validation.
    from concurrent.futures import ThreadPoolExecutor
    results=(curated_updates.refresh(force=True),catalog_updates.refresh(force=True))
    archives=archive_catalog_feeds()
    if archives:
        with ThreadPoolExecutor(max_workers=len(archives)) as workers:
            results += tuple(workers.map(lambda feed: feed.refresh(force=True), archives))
    result=next((x for x in ('updated','offline','busy') if x in results),'unchanged')
    return {'result':result,'feed':catalog_status()}

class CatalogBatchIn(BaseModel):
    batch:str=Field(min_length=1,max_length=80)

def catalog_recency(entry):
    return entry.get('catalog_batch') or entry.get('added_on') or ''

@app.post('/api/sources/catalog/add-all-new')
def add_all_new_catalog_sources(x:CatalogBatchIn):
    entries=catalog_entries()
    latest = max((catalog_recency(entry) for entry in entries.values()),default='')
    if not latest or x.batch != latest:
        raise HTTPException(409,'The latest catalog batch changed. Refresh the Source Catalog and try again.')
    batch = {key:entry for key,entry in entries.items() if catalog_recency(entry)==latest}
    with connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        added,queued = add_pack_entries(c,queue_initial=True,entries=batch.values())
        configured = {row[0]:row[1] for row in c.execute('SELECT url,id FROM sources')}
        normalized={catalog_feed.url_key(u):sid for u,sid in configured.items()}
        source_ids = {key:configured_catalog_id(entry,configured,normalized) for key,entry in batch.items()}
    if queued: initial_scanner.notify()
    return {'added':added,'queued':queued,'source_ids':source_ids}

class CatalogAddAllIn(BaseModel):
    keys:list[str]=Field(min_length=1,max_length=5000)

@app.post('/api/sources/catalog/add-all')
def add_all_catalog_sources(x:CatalogAddAllIn):
    entries=catalog_entries()
    keys=tuple(dict.fromkeys(x.keys))
    if any(key not in entries for key in keys):
        raise HTTPException(409,'The catalog changed. Refresh it before adding sources.')
    with connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        added,queued=add_pack_entries(c,queue_initial=True,entries=(entries[key] for key in keys),bulk_catalog=True)
        configured=dict(c.execute('SELECT url,id FROM sources'))
        normalized={catalog_feed.url_key(u):sid for u,sid in configured.items()}
        source_ids={key:configured_catalog_id(entries[key],configured,normalized) for key in keys}
    if queued: initial_scanner.notify()
    return {'added':added,'queued':queued,'source_ids':source_ids}

@app.post('/api/sources/catalog/{key}')
def add_catalog_source(key:str):
    entry = catalog_entries().get(key)
    if entry is None:
        raise HTTPException(404,'Source not available in the Source Catalog')
    with connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        added,queued = add_pack_entries(c,queue_initial=True,entries=(entry,))
        if entry['kind'] in catalog_feed.KINDS:
            key=catalog_feed.url_key(entry['url'])
            sid=next(i for u,i in c.execute('SELECT url,id FROM sources') if catalog_feed.url_key(u)==key)
        else:
            existing=c.execute('SELECT id FROM sources WHERE url=?',(entry['url'],)).fetchone()
            sid=existing[0] if existing else next(i for u,i in c.execute('SELECT url,id FROM sources') if catalog_feed.url_key(u)==catalog_feed.url_key(entry['url']))
        ready=not queued and bool(c.execute(
            """SELECT 1 FROM sources s WHERE s.id=? AND s.enabled=1 AND s.initial_scan_pending=0
                  AND s.status NOT IN ('Queued','Scanning') AND s.status NOT LIKE 'Error:%'
                  AND s.status NOT LIKE 'Scan interrupted%' AND s.status NOT LIKE 'No matching%'
                  AND EXISTS(SELECT 1 FROM issues WHERE source_id=s.id)""",(sid,)).fetchone())
    if queued: initial_scanner.notify()
    return {'id':sid,'added':bool(added),'queued':bool(queued),**({'ready':True} if ready else {})}

@app.post('/api/sources/pack')
def add_source_pack():
    with connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        added, queued = add_pack_entries(c, queue_initial=True)
    if queued: initial_scanner.notify()
    return {'added': added, 'queued': queued, 'total': len(SOURCE_PACK)}

@app.get('/api/sources/scan-all/status')
def scan_all_status():
    row=sql("""SELECT count(*) AS total,
        coalesce(sum(enabled=1 AND status IN ('Queued','Scanning')),0) AS pending,
        coalesce(sum(enabled=1 AND status LIKE 'Error:%'),0) AS failed,
        coalesce(sum(enabled=0),0) AS disabled
        FROM sources WHERE manual_scan_batch=1""",one=True)
    return dict(row,finished=row['total']-row['pending'])


@app.post('/api/sources/scan-all')
def scan_all():
    with lock, connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        if daily_scanner.running:
            raise HTTPException(409,'The scheduled scan is running. Try again when it finishes.')
        if c.execute("SELECT 1 FROM sources WHERE enabled=1 AND manual_scan_batch=1 AND status IN ('Queued','Scanning') LIMIT 1").fetchone():
            return {'count':0,'running':True}
        c.execute('UPDATE sources SET manual_scan_batch=0 WHERE manual_scan_batch=1')
        row=c.execute("""UPDATE sources SET status='Queued',initial_scan_pending=1,manual_scan_batch=1,
               scan_retry_at=0,scan_retry_count=0 WHERE enabled=1
               AND kind NOT IN ('direct','pdfmagaz','freemagazinespdf','archive_metadata_only')
               AND status NOT IN ('Scanning','Queued')""")
        count=row.rowcount
    if count: initial_scanner.notify()
    return {'count':count}

@app.post('/api/sources/{sid}/scan')
def scan_source(sid:int):
    with lock:
        if daily_scanner.running: raise HTTPException(409,'The daily source scan is running. Try again when it finishes.')
        s=sql('SELECT * FROM sources WHERE id=?',(sid,),True)
        if not s: raise HTTPException(404)
        if not s['enabled']: raise HTTPException(409,'This source is disabled')
        if s['kind']=='direct': raise HTTPException(400,'Direct PDF sources need no scan')
        if s['status'] in ('Scanning','Queued'): raise HTTPException(409,'Already scanning')
        if sql("SELECT 1 FROM sources WHERE initial_scan_pending=1 AND status='Scanning' LIMIT 1",one=True):
            raise HTTPException(409,'An initial source scan is running. Try again after it finishes.')
        sql('UPDATE sources SET status="Scanning" WHERE id=?',(sid,)); threading.Thread(target=scan,args=(sid,),daemon=True).start()
    return {'ok':True}
class SourceEnabled(BaseModel):
    enabled: bool = Field(strict=True)

@app.put('/api/sources/{sid}/enabled')
def set_source_enabled(sid:int,x:SourceEnabled):
    with lock:
        s=sql('SELECT enabled,status FROM sources WHERE id=?',(sid,),True)
        if not s: raise HTTPException(404,'Source not found')
        # Drop scans queued but not yet started. Leave a running scan and all jobs alone.
        status='Ready' if not x.enabled and s['status']=='Queued' else s['status']
        sql("UPDATE sources SET enabled=?,status=?,initial_scan_pending=CASE WHEN ?=0 AND ?='Ready' THEN 0 ELSE initial_scan_pending END WHERE id=?",
            (int(x.enabled),status,int(x.enabled),status,sid))
    return {'id':sid,'enabled':x.enabled}

@app.delete('/api/sources/{sid}')
def remove_source(sid:int):
    with lock:
        if sql('SELECT id FROM sources WHERE id=? AND status IN ("Scanning","Queued")',(sid,),True): raise HTTPException(409,'Wait for scan to finish')
        sql('DELETE FROM sources WHERE id=?',(sid,))
    return {'ok':True}
class IssueIn(BaseModel):
    publication:str=Field(min_length=1,max_length=100); title:str=Field(min_length=1,max_length=150); date:str=Field(default='',max_length=20); url:str=Field(max_length=2048)
@app.post('/api/issues')
def add_issue(x:IssueIn):
    try: validate_url(x.url)
    except Exception as e: raise HTTPException(400,str(e))
    iid=issue(None,x.publication,x.title,x.date,x.url); return {'ok':True,'id':iid}
class PdfIn(BaseModel):
    url:str=Field(min_length=8,max_length=2048)
@app.post('/api/issues/{iid}/pdf')
def attach_pdf(iid:int,x:PdfIn):
    i=sql('SELECT * FROM issues WHERE id=?',(iid,),True)
    if not i: raise HTTPException(404)
    if not i['catalog_only']: raise HTTPException(409,'Issue already has a PDF source')
    try:
        validate_url(x.url)
        if not urlparse(x.url).path.lower().endswith('.pdf'): raise ValueError('Enter an authorized direct PDF URL ending in .pdf')
        sql('UPDATE issues SET url=?,catalog_only=0 WHERE id=?',(x.url,iid))
    except Exception as e: raise HTTPException(400,str(e))
    return {'ok':True}
def archive_source(sid):
    s=sql('SELECT * FROM sources WHERE id=? AND kind="public_archive"',(sid,),True)
    if not s: raise HTTPException(404,'Archive source not found')
    if not s['enabled']: raise HTTPException(409,'This source is disabled')
    return s

def import_archive(s,key,publication=''):
    item=archives.metadata(fetch,s,key,publication)
    return issue(s['id'],**item)

@app.get('/api/archives/{sid}/search')
def archive_search(sid:int,q:str='',page:int=1,lo:int=1700,hi:int=9999):
    s=archive_source(sid)
    if not 1<=page<=1000: raise HTTPException(400,'Page out of range')
    def search_fetch(url):
        return fetch(url,timeout=(3,5))
    try: return archives.cached_search(search_fetch,s,q,page,lo,hi)
    except archives.SearchBusy as e: raise HTTPException(503,str(e),headers={'Retry-After':'3'})
    except requests.Timeout: raise HTTPException(504,'This archive took too long. Try again.')
    except archives.InvalidSearch as e: raise HTTPException(400,str(e))
    except Exception: raise HTTPException(502,'This archive is currently unavailable.')

class ArchiveImport(BaseModel):
    key:str=Field(max_length=200); publication:str=Field(default='',max_length=150)
@app.post('/api/archives/{sid}/import')
def archive_import(sid:int,x:ArchiveImport):
    s=archive_source(sid)
    try: return {'id':import_archive(s,x.key,x.publication)}
    except ValueError as e: raise HTTPException(400,str(e))
    except Exception as e: raise HTTPException(502,str(e)[:250])

def download_order(row):
    date = str(row['date'] or '').strip()
    match = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?",date)
    date_key = tuple(int(v or 0) for v in match.groups()) if match else (0,0,0)
    number = re.search(r"\b(?:issue|number|no\.?)\s*#?\s*(\d{1,9})\b|#\s*(\d{1,9})\b",row['title'],re.I)
    issue_number = int(next(v for v in number.groups() if v)) if number else 0
    return (*date_key, issue_number,row['id'])

def queue_publication(pid, public_domain):
    with lock:
        with connect(DB,timeout=30) as db:
            db.row_factory=sqlite3.Row
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM publications WHERE id=?',(pid,)).fetchone():
                raise HTTPException(404,'Magazine title not found')
            rights_clause="rights<>''" if public_domain else "rights=''"
            rows=db.execute(f'SELECT id,title,date,catalog_only,local_path FROM issues WHERE publication_id=? AND {rights_clause}',(pid,)).fetchall()
            active_ids={r['issue_id'] for r in db.execute('SELECT issue_id FROM jobs WHERE status IN ("queued","downloading","processing")')}
            dest=str(ROOT)
            queued=[]; skipped=0; unavailable=0
            for row in sorted(rows,key=download_order,reverse=True):
                if storage_layout.is_optional_extra(row):
                    continue
                iid=row['id']
                if row['catalog_only']:
                    unavailable+=1
                    continue
                if iid in active_ids or (row['local_path'] and Path(row['local_path']).is_file()):
                    skipped+=1
                    continue
                jid=db.execute('INSERT INTO jobs(issue_id,status,destination,retry_state) VALUES(?,?,?,1)',(iid,'queued',dest)).lastrowid
                queued.append((jid,iid))
        # Commit the batch first, then preserve newest-first admission to the queue.
        for jid,iid in queued:
            schedule_download(jid,iid,dest)
    return {'queued':len(queued),'skipped':skipped,'unavailable':unavailable}

@app.post('/api/public-domain/{pid}/download-all')
def download_all(pid:int):
    return queue_publication(pid,True)

@app.post('/api/discover/{pid}/download-all')
def download_discover_title(pid:int):
    return queue_publication(pid,False)

@app.post('/api/download/{iid}')
def enqueue(iid:int):
    with lock:
        i=sql('SELECT * FROM issues WHERE id=?',(iid,),True)
        if not i: raise HTTPException(404)
        if i['catalog_only']: raise HTTPException(400,'Attach an authorized direct PDF URL first')
        if i['local_path'] and Path(i['local_path']).exists(): raise HTTPException(409,'Already downloaded')
        if sql('SELECT id FROM jobs WHERE issue_id=? AND status IN ("queued","downloading","processing")',(iid,),True): raise HTTPException(409,'Already queued')
        dest=str(ROOT); jid=sql('INSERT INTO jobs(issue_id,status,destination,retry_state) VALUES(?,?,?,1)',(iid,'queued',dest)); schedule_download(jid,iid,dest)
    return {'id':jid}
def _auto_source_ids():
    scanner=globals().get('daily_scanner')
    return scanner.eligible_source_ids(include_local=False)-frozenset(r['id'] for r in sql('SELECT id FROM sources WHERE bulk_catalog_added=1')) if scanner else frozenset()

def _reserve_auto_job(conn,row):
    if storage_layout.is_optional_extra(row):
        return None
    iid=row['id']
    if conn.execute('SELECT id FROM jobs WHERE issue_id=? AND (origin=? OR status IN (?,?,?))',
                    (iid,'automatic','queued','downloading','processing')).fetchone():
        return None
    dest=str(ROOT)
    jid=conn.execute('INSERT INTO jobs(issue_id,status,destination,origin,retry_state) VALUES(?,?,?,?,1)',
                     (iid,'queued',dest,'automatic')).lastrowid
    return (jid,iid,dest)

def _launch_auto_job(jid,iid,dest):
    schedule_download(jid,iid,dest)

auto_download_service=auto_downloads.AutoDownloads(connect,DB,lock,_auto_source_ids,
                        _reserve_auto_job,_launch_auto_job,
                        today=lambda:datetime.now(daily_scan.EASTERN).date())

daily_scanner.after_scan = auto_download_service.after_scan

class AutoDownloadIn(BaseModel):
    enabled: bool = Field(strict=True)

@app.get('/api/auto-downloads')
def auto_download_configuration():
    return auto_download_service.configuration()

@app.put('/api/auto-downloads')
def set_all_auto_downloads(x:AutoDownloadIn):
    return auto_download_service.toggle_all(x.enabled)

@app.put('/api/auto-downloads/{pid}')
def retired_title_auto_download(pid:int):
    raise HTTPException(410,'Use the global Automatic downloads switch')

def dismiss_history(*statuses):
    # Dismiss history entries without deleting jobs, downloaded files or issue records.
    with connect(DB,timeout=30) as c:
        slots=','.join('?' for _ in statuses)
        cleared=c.execute(f'UPDATE jobs SET history_hidden=1 WHERE status IN ({slots}) AND history_hidden=0',statuses).rowcount
    return {'cleared':cleared}

@app.post('/api/jobs/clear-history')
def clear_download_history():
    magazines=dismiss_history('complete','cancelled','canceled')
    return magazines

@app.post('/api/jobs/clear-completed')
def clear_completed():
    return dismiss_history('complete')

@app.post('/api/jobs/retry-failed')
def retry_failed_jobs():
    with queue_gate:
        return {'queued':reserve_retries(manual=True)}

@app.post('/api/jobs/retry-interrupted')
def retry_interrupted_jobs():
    # Only the latest interrupted entry for an unsaved, available issue.
    # Preserve its original position, origin, destination and retry state.
    with queue_gate:
        with connect(DB) as c:
            c.execute('BEGIN IMMEDIATE')
            rows=c.execute("""SELECT j.id,j.issue_id,j.destination,i.local_path
                FROM jobs j JOIN issues i ON i.id=j.issue_id
                WHERE j.status='interrupted' AND j.history_hidden=0 AND i.catalog_only=0
                AND NOT EXISTS (SELECT 1 FROM jobs n WHERE n.issue_id=j.issue_id
                     AND (n.id>j.id OR n.status IN ('queued','downloading','processing')))
                ORDER BY j.id""").fetchall()
            rows=[(jid,iid,dest) for jid,iid,dest,path in rows if not path or not Path(path).is_file()]
            c.executemany("""UPDATE jobs SET status='queued',received=0,total=0,speed=0,error=''
                             WHERE id=? AND status='interrupted'""",((r[0],) for r in rows))
        for jid,iid,dest in rows:
            schedule_download(jid,iid,dest)
    return {'queued':len(rows)}


@app.post('/api/jobs/clear-failed')
def clear_failed():
    magazines=dismiss_history('failed')
    return magazines

def auto_clear_completed_enabled():
    return bool(sql("SELECT 1 FROM settings WHERE key='auto_clear_completed_downloads' AND value='1'",one=True))


class AutoClearCompletedIn(BaseModel):
    enabled: bool = Field(strict=True)

@app.put('/api/jobs/auto-clear-completed')
def set_auto_clear_completed(x:AutoClearCompletedIn):
    with connect(DB,timeout=30) as c:
        c.execute("""INSERT INTO settings(key,value) VALUES('auto_clear_completed_downloads',?)
                     ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                  ('1' if x.enabled else '0',))
        if x.enabled:
            c.execute("UPDATE jobs SET history_hidden=1 WHERE status='complete' AND history_hidden=0")
    return {'enabled':x.enabled}

class QueuePauseIn(BaseModel):
    paused: bool

@app.post('/api/jobs/queue-pause')
def set_queue_paused(x:QueuePauseIn):
    global queue_paused
    with queue_gate:
        sql("INSERT INTO settings(key,value) VALUES('download_paused',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",('1' if x.paused else '0',))
        queue_paused=x.paused
        queue_gate.notify_all()
        dispatch_downloads()
    return {'paused':queue_paused}

def stop_magazine_job(job):
    """Caller holds the shared queue lock. Only a worker removes its open file."""
    jid=job['job_id']
    if jid in running_downloads:
        cancels[jid].set()
        return True,False
    pending_downloads.pop(jid,None)
    cancels.pop(jid,None)
    error=''
    try:
        if job['id'] is not None:
            desired=storage_layout.desired_path(ROOT,job['destination'],job)
            storage_layout.ensure_within(desired.parent/f'.mdm-{jid}.part',ROOT).unlink(missing_ok=True)
    except (OSError,ValueError):
        error='Could not remove the incomplete download.'
    update_job(jid,status='cancelled',retry_state=0,error=error,speed=0)
    return False,bool(error)


@app.post('/api/jobs/stop-and-clear')
def stop_and_clear_queue():
    # The same lock linearizes admission, retry reservations and final publication.
    with queue_gate:
        jobs=sql('''SELECT j.id AS job_id,j.destination,i.*
                    FROM jobs j LEFT JOIN issues i ON i.id=j.issue_id
                    WHERE j.status IN ('queued','downloading','processing','paused')''')
        sql("UPDATE jobs SET retry_state=0 WHERE status='failed' AND retry_state=1")
        cleanup_failed=0
        active_stopping=0
        for job in jobs:
            stopping,failed=stop_magazine_job(job)
            active_stopping+=stopping
            cleanup_failed+=failed
        queue_gate.notify_all()
    return {'stopped':len(jobs),'active_stopping':active_stopping,
            'cleanup_failed':cleanup_failed}


@app.post('/api/jobs/{jid}/cancel')
def cancel(jid:int):
    with queue_gate:
        job=sql('''SELECT j.id AS job_id,j.destination,i.*
                   FROM jobs j LEFT JOIN issues i ON i.id=j.issue_id
                   WHERE j.id=? AND j.status IN ('queued','downloading','processing','paused')''',(jid,),True)
        if not job:
            raise HTTPException(409,'This download is no longer in the queue.')
        stopping,failed=stop_magazine_job(job)
        queue_gate.notify_all()
    return {'ok':True,'active_stopping':stopping,'cleanup_failed':failed}




class DownloadParallelismIn(BaseModel):
    limit: int = Field(ge=1,le=MAX_PARALLEL_DOWNLOADS,strict=True)

@app.put('/api/jobs/parallelism')
def set_download_parallelism(x:DownloadParallelismIn):
    global download_parallelism
    with queue_gate:
        sql("INSERT INTO settings(key,value) VALUES('download_parallelism',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(x.limit),))
        download_parallelism=x.limit
        dispatch_downloads()
    return {'limit':download_parallelism}

class DownloadSizeIn(BaseModel):
    mib: int = Field(ge=1, le=MAX_DOWNLOAD_MIB, strict=True)


@app.put('/api/jobs/max-download-size')
def set_download_size(x:DownloadSizeIn):
    sql("INSERT INTO settings(key,value) VALUES('max_download_mib',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(x.mib),))
    return {'mib':x.mib}


cover_scan_guard = threading.Lock()
# A bulk cover scan can write hundreds of files per minute. Keep a stable
# overview revision until it finishes; issue/import revisions remain live.
cover_scan_view_epoch = None


def cover_view_epoch():
    with cover_scan_guard:
        epoch = cover_scan_view_epoch
    return epoch[0] if epoch is not None else COVERS.stat().st_mtime_ns


def discover_overview_window():
    with cover_scan_guard:
        epoch = cover_scan_view_epoch
    return epoch[1] if epoch is not None else int(time.monotonic()//30)


cover_scan_state = dict(state='idle', total=0, checked=0, added=0, existing=0, unavailable=0)


def title_cover_url(pid, files):
    return f'/api/title-cover/{pid}' if f'title-{pid}.png' in files else ''


def render_local_title_cover(path, pid):
    candidate = storage_layout.ensure_within(Path(path), ROOT)
    if candidate.suffix.lower() != '.pdf':
        return False
    fd = os.open(candidate, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    temp = None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return False
        fd_path = f'/proc/self/fd/{fd}'
        if Path(os.readlink(fd_path)) != candidate:
            return False
        with fitz.open(fd_path, filetype='pdf') as doc:
            if not doc.is_pdf or doc.needs_pass or not len(doc):
                return False
            page = doc[0]
            span = max(page.rect.width, page.rect.height)
            if not 0 < span < float('inf'):
                return False
            ratio = 520 / span
            pix = page.get_pixmap(matrix=fitz.Matrix(ratio, ratio), alpha=False, annots=False)
            with tempfile.NamedTemporaryFile(dir=COVERS, prefix='.rdm-title-', delete=False) as output:
                temp = Path(output.name)
                output.write(pix.tobytes('png'))
        try:
            os.link(temp, COVERS / f'title-{pid}.png', follow_symlinks=False)
        except FileExistsError:
            return False
        return True
    finally:
        os.close(fd)
        if temp is not None:
            temp.unlink(missing_ok=True)


def scan_local_title_covers():
    global cover_scan_view_epoch
    try:
        rows = sql("""SELECT i.id, i.publication_id, i.local_path, i.cover,
                      (i.source_id IS NULL OR EXISTS(
                         SELECT 1 FROM imported_pdfs p WHERE p.issue_id=i.id
                      )) AS imported
                      FROM issues i WHERE i.local_path<>'' AND i.publication_id IS NOT NULL
                      ORDER BY i.publication_id,i.id""")
        files = cover_files()
        titles, existing = {}, set()
        for row in rows:
            pid = row['publication_id']
            if row['imported']:
                titles.setdefault(pid, []).append(row['local_path'])
            if row['cover'] or f"{row['id']}.png" in files or title_cover_url(pid, files):
                existing.add(pid)
        with cover_scan_guard:
            cover_scan_state['total'] = len(titles)
        for pid,paths in titles.items():
            outcome='existing' if pid in existing else 'unavailable'
            if pid not in existing:
                for path in paths:
                    try:
                        if pdf_pool.submit(render_local_title_cover, path, pid).result():
                            outcome='added'
                            break
                        if (COVERS / f'title-{pid}.png').is_file():
                            outcome='existing'
                            break
                    except (OSError, ValueError, RuntimeError, OverflowError):
                        continue
            with cover_scan_guard:
                cover_scan_state['checked'] += 1
                cover_scan_state[outcome] += 1
            if pid not in existing:
                time.sleep(.14)
        with cover_scan_guard:
            cover_scan_state['state'] = 'done'
            cover_scan_view_epoch = None
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Local magazine title cover scan failed')
        with cover_scan_guard:
            cover_scan_state['state']='failed'
            cover_scan_view_epoch = None


@app.get('/api/library/cover-scan')
def library_cover_scan_status():
    with cover_scan_guard:
        return dict(cover_scan_state)


@app.post('/api/library/cover-scan')
def start_library_cover_scan():
    global cover_scan_view_epoch
    with cover_scan_guard:
        if cover_scan_state['state']=='running':
            return dict(cover_scan_state)
        cover_scan_view_epoch = (COVERS.stat().st_mtime_ns,int(time.monotonic()//30))
        cover_scan_state.update(state='running',total=0,checked=0,added=0,existing=0,unavailable=0)
        try:
            threading.Thread(target=scan_local_title_covers, name='rdm-title-cover-scan', daemon=True).start()
        except RuntimeError:
            cover_scan_state['state']='failed'
            cover_scan_view_epoch = None
        return dict(cover_scan_state)


@app.get('/api/title-cover/{pid:int}')
def read_title_cover(pid: int):
    p=COVERS/f'title-{pid}.png'
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p,media_type='image/png',headers={'Cache-Control':'private, max-age=3600'})


@app.get('/api/cover/{iid}')
def cover(iid:int, request:Request, thumb:int=0):
    p=COVERS/f'{iid}.png'
    if not p.is_file(): raise HTTPException(404)
    if thumb and (variant:=cover_variants.variant(p,iid,thumb)):
        body,version=variant
        etag=f'"cover-webp-v1-{version}"'
        headers={'ETag':etag,'Cache-Control':'private, no-cache','X-Content-Type-Options':'nosniff'}
        if etag in (tag.strip() for tag in request.headers.get('if-none-match','').split(',')):
            return Response(status_code=304,headers=headers)
        return Response(body,media_type='image/webp',headers=headers)
    return FileResponse(p,media_type='image/png')
@app.get('/api/read/{iid}')
def read(iid:int):
    i=sql('SELECT * FROM issues WHERE id=?',(iid,),True)
    if not i or not i['local_path'] or not Path(i['local_path']).is_file(): raise HTTPException(404,'Download the issue first')
    return FileResponse(i['local_path'],media_type='application/pdf',headers={'Content-Disposition':'inline'})


def import_title_key(label):
    return unicodedata.normalize('NFKC',zip_import.clean(label)).casefold()


def imported_matches(c,pid,title,stamp):
    for iid,old,seen,path,active in c.execute("""
        SELECT id,title,date,local_path,
            EXISTS(SELECT 1 FROM jobs j WHERE j.issue_id=i.id AND status IN ('queued','downloading','processing'))
        FROM issues i WHERE publication_id=?""",(pid,)):
        canonical,_=zip_import.filename_fields(old)
        if (import_title_key(canonical)==import_title_key(title) or import_title_key(old)==import_title_key(title)) and (
                not seen or not stamp or seen.startswith(stamp) or stamp.startswith(seen)):
            yield iid,path,active


@app.get('/api/library/import/titles')
def zip_import_titles():
    return {'titles':sql('SELECT id,name FROM publications ORDER BY name COLLATE NOCASE'),
            'categories':sorted(source_categories.LABELS),'max_bytes':zip_import.MAX_UPLOAD}


@app.get('/api/library/import/progress/{key}')
def zip_import_progress(key:str):
    if not re.fullmatch(r'[0-9a-f]{32}',key):
        raise HTTPException(404,'Import progress not found.')
    return zip_import.progress.read(key)


@app.post('/api/library/import/preview')
async def zip_preview(request:Request):
    if request.headers.get('content-type','').split(';')[0]!='application/zip':
        raise HTTPException(415,'Choose a ZIP file.')
    progress_key=request.headers.get('x-import-progress','')
    if progress_key and not re.fullmatch(r'[0-9a-f]{32}',progress_key):
        raise HTTPException(422,'Invalid progress identifier.')
    def update(**fields):
        workspace_imports.update(activity_token,**fields)
        if progress_key:
            zip_import.progress.write(progress_key,fields)
    if not zip_import.upload_gate.acquire(blocking=False):
        raise HTTPException(409,'Another ZIP is being checked. Try again in a moment.')
    activity_token=workspace_imports.begin()
    preview=None
    kept=False
    try:
        def value(name,limit):
            raw=request.headers.get('x-import-'+name,'')
            out=zip_import.clean(unquote(raw))
            if len(raw)>1500 or len(out)>limit or any(ord(c)<32 for c in out):
                raise HTTPException(422,'Check the title, edition and category.')
            return out
        name,edition,category=value('title',100),value('edition',24),value('category',50)
        pid=value('publication',15)
        if category and category not in source_categories.LABELS:
            raise HTTPException(422,'Choose a valid category.')
        if pid:
            saved=sql('SELECT name FROM publications WHERE id=?',(pid,),True) if pid.isascii() and pid.isdigit() else None
            if not saved:
                raise HTTPException(422,'Choose an existing title.')
            name=saved['name']
        elif edition:
            name=f'{name} ({edition})' if name else ''
        if not name:
            raise HTTPException(422,'Enter a magazine title or select one.')
        count=0
        preview=zip_import.Preview(name,category)
        declared=request.headers.get('content-length','')
        declared=int(declared) if re.fullmatch(r'[0-9]{1,13}',declared) else 0
        if declared>zip_import.MAX_UPLOAD:
            raise HTTPException(413,'ZIP file exceeds the configured upload limit.')
        try:
            zip_import.require_space(preview.path,declared)
        except ValueError as exc:
            raise HTTPException(507,str(exc)) from exc
        update(stage='upload',title=name,bytes_done=0,bytes_total=declared)
        next_disk_check=64*1024**2
        next_activity_update=0.0
        with (preview.path/'upload.zip').open('xb') as f:
            async for chunk in request.stream():
                count+=len(chunk)
                if count>zip_import.MAX_UPLOAD:
                    raise HTTPException(413,'ZIP file exceeds the configured upload limit.')
                if count>=next_disk_check:
                    try:
                        zip_import.require_space(preview.path,len(chunk))
                    except ValueError as exc:
                        raise HTTPException(507,str(exc)) from exc
                    next_disk_check=count+64*1024**2
                f.write(chunk)
                now=time.monotonic()
                if now>=next_activity_update:
                    workspace_imports.update(activity_token,bytes_done=count)
                    next_activity_update=now+.2
        update(stage='opening')
        try:
            await asyncio.wrap_future(pdf_pool.submit(preview.collect,update))
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        rows=[]
        seen=set()
        with connect(DB) as c:
            record=c.execute('SELECT id,import_description FROM publications WHERE name_key=?',(import_title_key(name),)).fetchone()
            for idx,row in enumerate(preview.rows):
                exact=c.execute("""SELECT i.local_path FROM imported_pdfs p JOIN issues i ON i.id=p.issue_id
                                  WHERE p.digest=?""",(row.digest,)).fetchone()
                duplicate='Same PDF elsewhere in this ZIP' if row.digest in seen else ''
                if not duplicate and exact and exact[0] and Path(exact[0]).is_file():
                    duplicate='PDF already in your library'
                if not duplicate and record:
                    for _,path,active in imported_matches(c,record[0],row.title,row.date):
                        if path and Path(path).is_file():
                            duplicate='Issue already in your library'
                            break
                        if active:
                            duplicate='Issue already in the download queue'
                seen.add(row.digest)
                rows.append(dict(key=idx,name=row.name,title=row.title,date=row.date,duplicate=duplicate))
        token=zip_import.cache.remember(preview)
        kept=True
        update(stage="ready")
        return dict(token=token,publication=name,description=record[1] if record else "",rows=rows,ignored=preview.ignored,invalid=preview.invalid)
    finally:
        try:
            if preview and not kept:
                update(stage="failed")
                preview.tmp.cleanup()
        finally:
            workspace_imports.end(activity_token,failed=preview is not None and not kept)
            zip_import.upload_gate.release()


class ZipIssueIn(BaseModel):
    key:int=Field(ge=0,lt=zip_import.MAX_PDFS,strict=True)
    title:str=Field(min_length=1,max_length=150)
    date:str=Field(default='',max_length=10)


class ZipCommitIn(BaseModel):
    token:str=Field(min_length=32,max_length=32)
    issues:list[ZipIssueIn]=Field(min_length=1,max_length=zip_import.MAX_PDFS)
    description:str|None=Field(default=None,max_length=1200)
    progress_key:str=Field(default='',pattern=r'^(?:[a-f0-9]{32})?$')


@app.post('/api/library/import/save')
def zip_import_save(x:ZipCommitIn):
    if len({row.key for row in x.issues})!=len(x.issues) or any(
            not zip_import.clean(row.title) or not zip_import.valid_date(row.date) for row in x.issues):
        raise HTTPException(422,'Use distinct issues with a title and a valid date, or leave the date blank.')
    preview=zip_import.cache.claim(x.token)
    if not preview:
        raise HTTPException(409,'This review expired or was already used. Review the ZIP again.')
    inserted=skipped=0
    created=[]
    issue_ids=[]
    total=len(x.issues)
    clock=time.monotonic
    started=clock()
    activity_token=workspace_imports.begin()
    succeeded=False
    workspace_imports.update(activity_token,title=preview.publication)
    def notify(**fields):
        workspace_imports.update(activity_token,**fields)
        if x.progress_key:
            zip_import.progress.write(x.progress_key,{**fields,'elapsed':int(clock()-started)})
    notify(stage='saving',completed=0,total=total,current='',bytes_done=0,bytes_total=0)
    try:
        if any(row.key>=len(preview.rows) for row in x.issues):
            raise HTTPException(422,'That PDF is not part of this preview.')
        with lock,connect(DB) as c:
            c.execute('BEGIN IMMEDIATE')
            pid=publication_id(preview.publication,c)
            name=c.execute('SELECT name FROM publications WHERE id=?',(pid,)).fetchone()[0]
            if preview.category:
                c.execute("UPDATE publications SET import_category=? WHERE id=? AND import_category=''",(preview.category,pid))
            dest=str(ROOT)
            zip_import.require_space(Path(dest),0)
            for idx,inp in enumerate(x.issues):
                row=preview.rows[inp.key]
                title,stamp=zip_import.clean(inp.title),inp.date
                notify(stage='saving',completed=idx,total=total,current=title,filename=row.name,bytes_done=0,bytes_total=row.size)
                hits=list(imported_matches(c,pid,title,stamp))
                prior=c.execute("""SELECT i.local_path FROM imported_pdfs p JOIN issues i ON i.id=p.issue_id
                                   WHERE p.digest=?""",(row.digest,)).fetchone()
                if ((prior and prior[0] and Path(prior[0]).is_file())
                        or any((p and Path(p).is_file()) or queued for _,p,queued in hits) or len(hits)>1):
                    skipped+=1
                    continue
                if hits:
                    iid=hits[0][0]
                    c.execute('UPDATE issues SET title=?,date=? WHERE id=?',(title,stamp,iid))
                else:
                    iid=c.execute("""INSERT INTO issues(publication_id,publication,title,date,url,page,description)
                                VALUES(?,?,?,?,?,'',?)""",
                                  (pid,name,title,stamp,'local-zip:'+row.digest,getattr(preview,'description','Imported from a local ZIP.'))).lastrowid
                want=storage_layout.desired_path(ROOT,dest,dict(publication=name,date=stamp,title=title))
                want.parent.mkdir(parents=True,exist_ok=True)
                destfile=storage_layout.allocate_path(want,iid)
                storage_layout.ensure_within(destfile,ROOT)
                zip_import.require_space(destfile.parent,row.size)
                with tempfile.NamedTemporaryFile(dir=destfile.parent,prefix='.rdm-zip-') as f,row.path.open('rb') as src:
                    count=0
                    last_update=clock()
                    while chunk:=src.read(1024**2):
                        f.write(chunk)
                        count+=len(chunk)
                        now=clock()
                        if now-last_update>=.15:
                            notify(bytes_done=count)
                            last_update=now
                    f.flush()
                    os.link(f.name,destfile,follow_symlinks=False)
                created.append(destfile)
                c.execute("UPDATE issues SET local_path=?,size=?,pages=?,catalog_only=CASE WHEN url LIKE 'local-zip:%' THEN 0 ELSE catalog_only END WHERE id=?",(str(destfile),row.size,row.pages,iid))
                c.execute('INSERT OR REPLACE INTO imported_pdfs VALUES(?,?)',(row.digest,iid))
                inserted+=1
                issue_ids.append(iid)
            if inserted and x.description is not None:
                c.execute("UPDATE publications SET import_description=? WHERE id=?",
                          (x.description.strip(),pid))
        notify(stage='saved',completed=total,total=total,current='',filename='',bytes_done=0,bytes_total=0)
        succeeded=True
    except (OSError,sqlite3.Error,ValueError) as exc:
        notify(stage='failed',current='',filename='')
        for path in created:
            path.unlink(missing_ok=True)
        raise HTTPException(409,'The library could not save these files. No issues were imported.') from exc
    finally:
        workspace_imports.end(activity_token,failed=not succeeded)
        preview.tmp.cleanup()
    return dict(imported=inserted,skipped=skipped,publication_id=pid,issue_ids=issue_ids,elapsed=int(clock()-started))


@app.post('/api/library/issues/upload')
async def upload_missing_pdf(request:Request):
    if request.headers.get('content-type','').split(';')[0]!='application/pdf':
        raise HTTPException(415,'Choose a PDF file.')
    raw_id=request.headers.get('x-import-publication','')
    if not re.fullmatch(r'[1-9][0-9]{0,8}',raw_id):
        raise HTTPException(422,'Choose a magazine from My Library first.')
    publication=sql('SELECT name FROM publications WHERE id=?',(int(raw_id),),True)
    if not publication:
        raise HTTPException(404,'Magazine title not found.')
    title=zip_import.clean(unquote(request.headers.get('x-import-title','')))
    stamp=request.headers.get('x-import-date','')
    if not title or len(title)>150 or not zip_import.valid_date(stamp):
        raise HTTPException(422,'Enter an issue title and a valid date, or leave the date blank.')
    if not zip_import.upload_gate.acquire(blocking=False):
        raise HTTPException(409,'Another upload is being checked. Try again in a moment.')
    activity_token=workspace_imports.begin()
    workspace_imports.update(activity_token,stage='upload',title=publication['name'])
    preview=None
    checking=True
    try:
        preview=zip_import.Preview(publication['name'],'')
        preview.description='Uploaded from a local PDF.'
        path=preview.path/'issue.pdf'
        digest=sha256()
        size=0
        with path.open('xb') as f:
            async for chunk in request.stream():
                size+=len(chunk)
                if size>zip_import.MAX_PDF:
                    raise HTTPException(413,'Single PDF uploads may not exceed 256 MiB.')
                digest.update(chunk)
                f.write(chunk)
        workspace_imports.update(activity_token,stage='checking')
        def pdf_pages():
            with path.open('rb') as f:
                if not f.read(5).startswith(b'%PDF-'):
                    raise ValueError
            with fitz.open(path) as doc:
                if not doc.is_pdf or doc.needs_pass or len(doc)<1:
                    raise ValueError
                return len(doc)
        try:
            pages=await asyncio.wrap_future(pdf_pool.submit(pdf_pages))
        except (RuntimeError, ValueError) as ex:
            raise HTTPException(422,'Choose a readable, unlocked PDF.') from ex
        preview.rows=[zip_import.Row(path,'issue.pdf',digest.hexdigest(),title,stamp,size,pages)]
        token=zip_import.cache.remember(preview)
        args=ZipCommitIn(token=token,issues=[ZipIssueIn(key=0,title=title,date=stamp)])
        workspace_imports.end(activity_token)
        checking=False
        result=await asyncio.to_thread(zip_import_save,args)
        if not result['imported']:
            raise HTTPException(409,'This PDF or issue is already in your library or queue, or matches more than one record.')
        return dict(id=result['issue_ids'][0], publication_id=result['publication_id'])
    finally:
        if checking:
            workspace_imports.end(activity_token,failed=True)
        if preview:
            preview.tmp.cleanup()
        zip_import.upload_gate.release()


def organize_stat(path):
    s=path.stat()
    return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)


def linux_format_footer_issue(doc,publication,filename):
    if zip_import.name_key(publication) not in ('linuxformat','linuxformatuk','linuxformatunitedkingdom'):
        return '', ''
    if re.search(r'\b(?:annual|bookazine|special edition|supplement)\b',filename,re.I):
        return '', ''
    months='|'.join(zip_import.MONTH_LOOKUP)
    stamp=r'(?:(?:'+months+r'|summer|autumn|winter|spring|fall)\s+)?(?:19|20)\d{2}'
    marker=r'LXF\s*#?\s*([1-9]\d{1,3})(?!\d)'
    matches=set()
    for n in range(min(4,len(doc))):
        page=doc[n]
        text=' '.join(page.get_text(sort=True).split())
        for d,num in re.findall(r'\b('+stamp+r')\s+'+marker,text,re.I):
            matches.add((int(num),zip_import.explicit_cover_date(d)))
        for num,d in re.findall(r'\b'+marker+r'\s+('+stamp+r')\b',text,re.I):
            matches.add((int(num),zip_import.explicit_cover_date(d)))
    numbers={num for num,_ in matches}
    if len(numbers)!=1:
        return '', ''
    dates={d for _,d in matches if d}
    precise={d for d in dates if len(d)>4}
    date=next(iter(precise)) if len(precise)==1 and len({d[:4] for d in dates})==1 else next(iter(dates)) if len(dates)==1 else ''
    return f'Issue #{next(iter(numbers))}',date


def read_organize_suggestion(path,publication,title,stamp):
    guess,date=zip_import.metadata_suggestion(path.name,publication,title,stamp)
    if not zip_import.CLEAN_ISSUE.fullmatch(guess) or not date:
        try:
            with fitz.open(path) as doc:
                if doc.is_pdf and not doc.needs_pass and len(doc):
                    guess,date=zip_import.metadata_suggestion(path.name,publication,title,stamp,doc=doc)
                    if not zip_import.CLEAN_ISSUE.fullmatch(guess):
                        printed,printed_date=linux_format_footer_issue(doc,publication,path.name)
                        if printed:
                            guess=printed
                            if not date or (not stamp and printed_date.startswith(date+'-')):
                                date=printed_date or date
        except (OSError, ValueError, RuntimeError):
            pass
    return guess,date


def organize_preview_inputs(pid):
    publication=sql('SELECT name FROM publications WHERE id=?',(pid,),True)
    if not publication:
        raise HTTPException(404,'Magazine not found.')
    name=publication['name']
    rows=sql("SELECT id,title,date,local_path FROM issues WHERE publication_id=? AND local_path<>'' ORDER BY date DESC,id DESC LIMIT 501",(pid,))
    if len(rows)>500:
        raise HTTPException(422,'This preview can review up to 500 files per magazine.')
    folder=str(ROOT)
    return name,rows,folder


def organize_date_only_label(filename,publication,stamp):
    if not re.fullmatch(r'(?:19|20)\d{2}-(?:0[1-9]|1[0-2])',stamp or ''):
        return ''
    # Require the basename to identify this publication and nothing but its month.
    stem=Path(filename).stem.casefold().strip()
    match=re.match(r'^'+re.escape(publication.casefold().strip())+r'[\s._–—-]+(.+)$',stem)
    if not match:
        return ''
    suffix=match[1].strip()
    year,month=stamp.split('-')
    if re.fullmatch(re.escape(year)+r'[\s._-]*'+re.escape(month),suffix):
        return stamp
    if re.fullmatch(re.escape(month)+r'[\s._-]+'+re.escape(year),suffix):
        return stamp
    month_names=[m for m,n in zip_import.MONTH_LOOKUP.items() if n==int(month)]
    for name in month_names:
        if re.fullmatch('(?:'+re.escape(name)+'|'+re.escape(name[:3])+r'\.?)[\s._-]+'+re.escape(year),suffix):
            return stamp
    return ''


async def organize_preview_events(pid,name,rows,folder):
    options={}
    output=[]
    paths={}
    months={}
    total=len(rows)
    yield dict(type='checking',publication=name,total=total,checked=0,current='')
    for index,row in enumerate(rows):
        yield dict(type='checking',total=total,checked=index,current=Path(row['local_path']).name)
        try:
            old=storage_layout.ensure_within(Path(row['local_path']),ROOT)
            if not old.is_file():
                raise ValueError
            fingerprint=organize_stat(old)
            label,stamp=await asyncio.wrap_future(pdf_pool.submit(read_organize_suggestion,old,name,row['title'],row['date']))
        except (OSError,ValueError):
            output.append(dict(id=row['id'],old=Path(row['local_path']).name,status='Unavailable',selectable=False))
            continue
        date_only=False
        if not zip_import.CLEAN_ISSUE.fullmatch(label):
            label=organize_date_only_label(old.name,name,stamp)
            if not label:
                output.append(dict(id=row['id'],old=old.name,status='No reliable issue number or date found',selectable=False))
                continue
            date_only=True
        if re.fullmatch(r'(?:19|20)\d{2}-(?:0[1-9]|1[0-2])(?:-\d{2})?',stamp or ''):
            months.setdefault(stamp[:7],[]).append((row['id'],date_only))
        new=storage_layout.desired_path(ROOT,folder,dict(publication=name,title=label,date=stamp))
        if not date_only and new.name.endswith('#'+label.rsplit('#',1)[-1]+'.pdf'):
            new=new.with_name(new.name.replace('Issue #','Issue '))
        logical=(str(new.parent).casefold(),label.casefold())
        paths.setdefault(logical,[]).append(row['id'])
        occupied=new!=old and os.path.lexists(new)
        unchanged=(new==old and (label,stamp)==(row['title'],row['date']))
        info=dict(id=row['id'],old=old.name,new=str(new.relative_to(ROOT)),title=label,date=stamp,
                  status='Destination already exists' if occupied else 'Already organized' if unchanged else 'Ready · dated issue' if date_only else 'Ready',
                  selectable=not (occupied or unchanged),checked=not (occupied or unchanged))
        output.append(info)
        if info['selectable']:
            options[row['id']]=(old,new,fingerprint,row['title'],row['date'],label,stamp,logical)
    yield dict(type='reviewing',total=total,checked=total,current='')
    warnings={k for ids in paths.values() if len(ids)>1 for k in ids}
    month_warnings={key:month for month,entries in months.items()
                    if len(entries)>1 and any(is_date for _,is_date in entries)
                    for key,_ in entries}
    for info in output:
        iid=info['id']
        if not info.get('selectable'):
            continue
        if iid in month_warnings:
            info['status']='Possible duplicate month'
            info['checked']=False
            v=options[iid]
            options[iid]=(*v[:7],(str(v[1].parent).casefold(),'month:'+month_warnings[iid]))
        elif iid in warnings:
            info['status']='Possible duplicate issue'
            info['checked']=False
    token=zip_import.organize_cache.put(pid,options) if options else None
    yield dict(type='complete',plan=dict(publication=name,files=output,token=token))


@app.get('/api/library/{pid}/organize')
async def organize_preview(pid:int):
    async for event in organize_preview_events(pid,*organize_preview_inputs(pid)):
        if event['type']=='complete':
            return event['plan']


@app.get('/api/library/{pid}/organize/progress')
async def organize_progress(pid:int):
    inputs=organize_preview_inputs(pid)
    async def stream():
        async for event in organize_preview_events(pid,*inputs):
            yield json.dumps(event,ensure_ascii=False)+'\n'
    return StreamingResponse(stream(),media_type='application/x-ndjson',
                             headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})


class OrganizeIn(BaseModel):
    token:str=Field(min_length=32,max_length=32)
    issues:list[int]=Field(min_length=1,max_length=500)


@app.post('/api/library/{pid}/organize')
def organize_save(pid:int,x:OrganizeIn):
    options=zip_import.organize_cache.take(x.token,pid)
    if options is None:
        raise HTTPException(409,'This preview expired. Check the files again.')
    if len(set(x.issues))!=len(x.issues) or any(i not in options for i in x.issues):
        raise HTTPException(422,'Choose only the files in this preview.')
    chosen=[(i,options[i]) for i in x.issues]
    if len({str(v[1]).casefold() for _,v in chosen})!=len(chosen) or len({v[7] for _,v in chosen})!=len(chosen):
        raise HTTPException(409,'More than one selected file looks like the same issue. No files changed.')
    created=[]
    old_links=[]
    try:
        with lock,connect(DB) as c:
            c.execute('BEGIN IMMEDIATE')
            for iid,(old,new,original,cur_title,cur_date,label,stamp,_) in chosen:
                row=c.execute('SELECT local_path,title,date FROM issues WHERE id=? AND publication_id=?',(iid,pid)).fetchone()
                if row!=(str(old),cur_title,cur_date) or organize_stat(old)!=original:
                    raise ValueError('A file changed after the preview.')
                storage_layout.ensure_within(old,ROOT)
                storage_layout.ensure_within(new,ROOT)
                if old!=new:
                    new.parent.mkdir(parents=True,exist_ok=True)
                    storage_layout.ensure_within(new,ROOT)
                    os.link(old,new,follow_symlinks=False)
                    created.append(new)
                    old_links.append((old,original))
                c.execute('UPDATE issues SET local_path=?,title=?,date=? WHERE id=?',
                          (str(new),label,stamp,iid))
    except (ValueError,OSError,sqlite3.Error) as exc:
        for path in created:
            path.unlink(missing_ok=True)
        raise HTTPException(409,'Files changed or a destination is unavailable. No selected files were renamed.') from exc
    kept=0
    for old,fingerprint in old_links:
        try:
            with lock:
                if organize_stat(old)==fingerprint and not sql('SELECT id FROM issues WHERE local_path=?',(str(old),),True):
                    storage_layout.ensure_within(old,ROOT)
                    old.unlink()
                else:
                    kept+=1
        except (OSError,ValueError):
            kept+=1
    return dict(updated=len(chosen),renamed=len(created),kept=kept)


class SavedFileDeleteIn(BaseModel):
    expected_path:str=Field(min_length=1,max_length=4096)
    acknowledged:bool=Field(strict=True)


@app.post('/api/files/{iid}/delete')
def delete_saved_pdf(iid:int,x:SavedFileDeleteIn):
    if not x.acknowledged:
        raise HTTPException(422,'Acknowledge permanent deletion to continue.')
    original=saved_copy=None
    try:
        with lock, connect(DB) as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT local_path,url FROM issues WHERE id=?',(iid,)).fetchone()
            if not row or not row[0]:
                raise HTTPException(404,'No saved PDF for this issue.')
            if row[0]!=x.expected_path:
                raise HTTPException(409,'The file changed. Refresh Files and try again.')
            if c.execute('SELECT 1 FROM issues WHERE local_path=? AND id<>?',(row[0],iid)).fetchone():
                raise HTTPException(409,'This file is shared by multiple issue records.')
            if c.execute("SELECT 1 FROM jobs WHERE issue_id=? AND status IN ('queued','downloading','processing')",(iid,)).fetchone():
                raise HTTPException(409,'Wait for this download to finish before deleting.')
            original=storage_layout.ensure_within(Path(row[0]),ROOT)
            if not original.is_file() or original.suffix.lower()!='.pdf':
                raise HTTPException(404,'The saved PDF is unavailable.')
            # Keep a temporary hard link until the catalog commit succeeds.
            # It needs no additional space and makes a failed database write reversible.
            saved_copy=original.with_name('.rdm-delete-'+uuid.uuid4().hex)
            os.link(original,saved_copy,follow_symlinks=False)
            original.unlink()
            c.execute("""UPDATE issues SET local_path='',size=0,pages=0,body='',
                         catalog_only=CASE WHEN url LIKE 'local-zip:%' THEN 1 ELSE catalog_only END
                         WHERE id=?""",(iid,))
    except (OSError,sqlite3.Error,ValueError) as exc:
        if saved_copy and saved_copy.exists():
            try:
                if original and not os.path.lexists(original):
                    os.link(saved_copy,original,follow_symlinks=False)
                if original and original.is_file() and os.path.samefile(saved_copy,original):
                    saved_copy.unlink()
            except OSError:
                pass    # Keep the recoverable copy rather than losing an issue.
        raise HTTPException(409,'The file could not be deleted safely.') from exc
    try:
        saved_copy.unlink()
    except OSError:
        return {'deleted':False,'retained':True}
    try:
        (COVERS/f'{iid}.png').unlink(missing_ok=True)
    except OSError:
        pass
    return {'deleted':True}

import gutenberg
gutenberg.register_gutenberg(app,DATA,clean,connect)

import opds
opds.register(app, DATA, ROOT, sql, connect, DB, None)
