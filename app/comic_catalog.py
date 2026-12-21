"""Optional, data-only comic sources from the project's published catalog."""
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

BUNDLE = Path(__file__).with_name('comic-catalog.json')
CBR_BUNDLE = Path(__file__).with_name('comic-cbr-catalog.json')
URL = 'https://raw.githubusercontent.com/ItsNoted/RDM/main/app/comic-catalog.json'
ART = URL.rsplit('/', 1)[0]
NOTICE_NAME = 'comic-download-notices.json'
NOTICE_URL = ART + '/' + NOTICE_NAME
NOTICE_LIMIT = 64 * 1024
LIMIT = 1024 * 1024
INTERVAL = 2 * 60 * 60
RESERVED = {'pepper-and-carrot','amoeba-adventures','prometheus-the-protoplasm','nier',
            'premier-pulp-comics','astrobiology-graphic-histories','fodongo','wolfs-head',
            'gotb-infrastructure-comics','wintermoot','veefriends','space-ranger-fred'}
# Retired IDs must not be reused: older installations may still have
# these releases in their additive cache or have saved files under them.
WITHHELD_IDS = frozenset({50, 51, 52, 53, 54, 55})
# Use the shared initials treatment in current clients; old clients use the canonical WebP assets.
INITIALS_ONLY_SLUGS = frozenset({
    'tales-from-stanford-solar',
    'elfquest-two-spear',
    'elfquest-siege-at-blue-mountain',
    'elfquest-kings-of-the-broken-wheel',
    'elfquest-jink',
    'elfquest-the-rebels',
    'elfquest-shards',
})
SLUG = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}')

def host_for(url, *, document=False, cbr=False):
    if not isinstance(url,str) or len(url)>750 or '\\' in url or any(c.isspace() for c in url):
        raise ValueError('Invalid comic URL')
    p=urlsplit(url)
    if p.scheme!='https' or not p.hostname or p.netloc!=p.hostname or not HOST.fullmatch(p.hostname):
        raise ValueError('Only public HTTPS publisher URLs are allowed')
    if document and (not p.path.lower().endswith('.cbr' if cbr else '.pdf') or p.fragment):
        raise ValueError('Invalid direct comic download')
    return p.hostname

def parse(raw, *, cbr=False):
    obj=json.loads(raw)
    if not isinstance(obj,dict) or set(obj)!={'version','series'} or obj['version']!=1:
        raise ValueError('Unsupported comic catalog version')
    series=obj['series']
    if not isinstance(series,list) or len(series)>300:
        raise ValueError('Invalid comic catalog')
    seen_slugs=set()
    seen_ids=set()
    for s in series:
        if not isinstance(s,dict) or set(s)!={'slug','catalog_id','title','run_year','source','description','license','free','verified','optional','cover','hosts','issues'}:
            raise ValueError('Invalid comic catalog entry')
        slug=s['slug']; sid=s['catalog_id']
        if not isinstance(slug,str) or len(slug)>80 or not SLUG.fullmatch(slug) or slug in seen_slugs or slug in RESERVED:
            raise ValueError('Invalid comic catalog slug')
        if type(sid) is not int or not 21<=sid<=999 or sid in seen_ids or (not cbr and sid in {901,902}):
            raise ValueError('Invalid comic catalog ID')
        seen_slugs.add(slug);seen_ids.add(sid)
        if not isinstance(s['title'],str) or not re.fullmatch(r"[\w &’'.:()-]{1,95}",s['title']):
            raise ValueError('Invalid comic catalog title')
        if type(s['run_year']) is not int or not 1900<=s['run_year']<=2100:
            raise ValueError('Invalid comic catalog year')
        if any(not isinstance(s[k],str) or not 1<=len(s[k])<=500 for k in ('description','license')):
            raise ValueError('Missing comic catalog description or license')
        if not all(s[k] is True for k in ('free','verified','optional')):
            raise ValueError('Not a verified optional source')
        host_for(s['source'])
        if s['cover'] not in ('','/static/comic-catalog-covers/'+slug+'.webp'):
            raise ValueError('Invalid comic thumbnail path')
        hosts=s['hosts'];issues=s['issues']
        if not isinstance(hosts,list) or not 1<=len(hosts)<=8 or any(not isinstance(h,str) or not HOST.fullmatch(h) for h in hosts):
            raise ValueError('Invalid comic document hosts')
        if not isinstance(issues,list) or not 3<=len(issues)<=100:
            raise ValueError('A comic source must include at least three complete issues')
        nums=set();urls=set()
        for i in issues:
            if not isinstance(i,dict) or not {'issue_number','pages','url','title'}<=set(i)<= {'issue_number','pages','url','title','edition'}:
                raise ValueError('Invalid comic issue metadata')
            n=i['issue_number'];p=i['pages']
            if type(n) is not int or not 1<=n<1000 or n in nums or type(p) is not int or not 2<=p<=(400 if cbr and urlsplit(i['url']).path.lower().endswith('.cbr') else 300):
                raise ValueError('Invalid comic issue numbering')
            if host_for(i['url'],document=True,cbr=cbr and urlsplit(i['url']).path.lower().endswith('.cbr')) not in hosts or i['url'] in urls:
                raise ValueError('Duplicate or unexpected comic PDF')
            if not isinstance(i['title'],str) or not 1<=len(i['title'])<=160:
                raise ValueError('Invalid comic issue title')
            if 'edition' in i and (not isinstance(i['edition'],str) or not re.fullmatch(r'[\w #.-]{1,32}',i['edition'])):
                raise ValueError('Invalid comic issue edition')
            nums.add(n);urls.add(i['url'])
    return series

def read(path, *, cbr=False):
    with path.open('rb') as f:
        raw=f.read(LIMIT+1)
    if len(raw)>LIMIT:
        raise ValueError('Comic catalog is too large')
    return parse(raw,cbr=cbr)

def merge(base, incoming):
    base=[s for s in base if s['catalog_id'] not in WITHHELD_IDS]
    by_slug={s['slug']:s for s in base}
    by_id={s['catalog_id']:s['slug'] for s in base}
    for s in incoming:
        slug=s['slug'];num=s['catalog_id']
        if num in WITHHELD_IDS:
            continue
        if (slug in by_slug and by_slug[slug]['catalog_id']!=num) or (num in by_id and by_id[num]!=slug):
            raise ValueError('Comic catalog cannot reassign existing IDs')
        # Keep older issues selectable if a feed is temporarily incomplete.
        if slug in by_slug:
            earlier={i['issue_number']:i for i in by_slug[slug]['issues']}
            for issue in s['issues']:
                n=issue['issue_number']
                if n in earlier and issue.get('edition')!=earlier[n].get('edition'):
                    raise ValueError('Comic catalog cannot rename an existing issue file')
                earlier[n]=issue
            prior=by_slug[slug]
            if (s['title'],s['run_year'])!=(prior['title'],prior['run_year']):
                raise ValueError('Comic catalog cannot rename an existing series folder')
            s={**s,'issues':list(earlier.values()),'hosts':sorted(set(prior['hosts'])|set(s['hosts']))}
        by_slug[slug]=s;by_id[num]=slug
    return list(by_slug.values())

def rows(data):
    combined=merge(list(reversed(feed_rows(data))), read(CBR_BUNDLE,cbr=True))

    def added_order(series):
        sid=series['catalog_id']
        # TF2 used reserved file IDs, but entered after PDF catalog #38
        # and before #39. New sources use the next chronological ID.
        return (38 if sid in {901,902} else sid, sid)

    return sorted(combined,key=added_order,reverse=True)

def feed_rows(data):
    base=merge(read(BUNDLE), ())
    try:
        return list(reversed(merge(base, read(data/'comic-catalog-cache.json'))))
    except (OSError,ValueError,TypeError,KeyError):
        return list(reversed(base))

def parse_notices(raw):
    obj=json.loads(raw)
    if not isinstance(obj,dict) or set(obj)!={'version','sources'} or type(obj['version']) is not int or obj['version']!=1:
        raise ValueError('Invalid comic download notices')
    sources=obj['sources']
    if not isinstance(sources,dict) or len(sources)>300:
        raise ValueError('Invalid comic download notice sources')
    for slug, notice in sources.items():
        if len(slug)>80 or not SLUG.fullmatch(slug) or not isinstance(notice,dict) or not notice or not set(notice)<={'source','issues'}:
            raise ValueError('Invalid comic download notice')
        issues=notice.get('issues',[])
        if ('source' in notice and notice['source'] is not True) or not isinstance(issues,list) or len(issues)>100 or any(type(n) is not int or not 1<=n<1000 for n in issues) or len(set(issues))!=len(issues) or not (notice.get('source') or issues):
            raise ValueError('Invalid comic download notice scope')
    return sources

def download_notices(data):
    for path in (data/NOTICE_NAME, BUNDLE.with_name(NOTICE_NAME)):
        try:
            with path.open('rb') as f:
                raw=f.read(NOTICE_LIMIT+1)
            if len(raw)<=NOTICE_LIMIT:
                return parse_notices(raw)
        except (OSError,ValueError,TypeError):
            continue
    return {}

def apply_download_notice(series, notices):
    notice=notices.get(series['slug'],{})
    if notice.get('source'):
        series['download_issue']=True
    numbers=set(notice.get('issues',[]))
    for issue in series.get('issues',[]):
        if issue.get('issue_number',issue.get('number')) in numbers:
            issue['download_issue']=True
    return series

def atomic(path,raw):
    fd,f=tempfile.mkstemp(dir=path.parent,prefix='.comic-catalog-')
    try:
        with os.fdopen(fd,'wb') as out:out.write(raw)
        os.replace(f,path)
    finally:
        Path(f).unlink(missing_ok=True)

# Pepper & Carrot has its own built-in index, outside the PDF source list.
FRESH_STARTER_COMICS = frozenset({'astrobiology-graphic-histories', 'moose-kid-comics',
                                 'overwatch-london-calling', 'spiral-accord-book-one'})

def start_fresh(data):
    atomic(data/'comic-starter-shelf-v1.txt', b'1')

_bulk_lock = threading.Lock()

def bulk_enabled(data):
    try:
        raw=(data/'comic-catalog-enabled-bulk.json').read_bytes()
        if len(raw)>65536:
            return frozenset()
        items=json.loads(raw)
        if isinstance(items,list):
            return frozenset(x for x in items if isinstance(x,str) and len(x)<=80 and SLUG.fullmatch(x))
    except (OSError,ValueError,TypeError):
        pass
    return frozenset()

def enable_bulk(data,slugs):
    with _bulk_lock:
        before=bulk_enabled(data)
        added=set(slugs)-before
        if added:
            atomic(data/'comic-catalog-enabled-bulk.json',json.dumps(sorted(before|added)).encode())
        return len(added)

def enabled(data, series):
    fresh=(data/'comic-starter-shelf-v1.txt').is_file()
    if fresh and series['slug'] in FRESH_STARTER_COMICS:
        return True
    if not fresh and not series.get('optional'):
        return True
    if series['slug'] in bulk_enabled(data):
        return True
    path=data/f"comic-catalog-enabled-{series.get('catalog_id', series['slug'])}.txt"
    try:return path.read_text()==series['slug']
    except OSError:return False

def enable(data,slug,builtins=()):
    s=next((s for s in (*rows(data),*builtins) if s['slug']==slug),None)
    if s is None:return None
    atomic(data/f"comic-catalog-enabled-{s.get('catalog_id', slug)}.txt",slug.encode())
    return s

def starter_cover(slug):
    return '/static/comic-catalog-covers/'+slug+'.webp' if slug in RESERVED else ''

def cover_for(series):
    cover=series['cover']
    if not cover or series['slug'] in INITIALS_ONLY_SLUGS:
        return ''
    path=BUNDLE.parent/cover.lstrip('/')
    return cover if path.is_file() else ART+cover

class Updates:
    def __init__(self,data,fetch):
        self.data=data
        self.fetch=fetch
        self.lock=threading.Lock()
        self.next=0
        cache=data/'comic-catalog-cache.json'
        if cache.exists():
            try:self.next=time.monotonic()+max(0,INTERVAL-(time.time()-cache.stat().st_mtime))
            except OSError:pass

    def kick(self):
        if os.getenv('RDM_CATALOG_AUTO_CHECK','1')=='0':return False
        if not self.lock.acquire(blocking=False):return True
        if time.monotonic()<self.next:
            self.lock.release()
            return False
        self.next=time.monotonic()+INTERVAL
        threading.Thread(target=self.refresh,daemon=True,name='comic-catalog-refresh').start()
        return True

    def _download(self,url,limit):
        out=bytearray()
        with self.fetch(url,timeout=(4,5),no_redirects=True,same_origin=True) as resp:
            if resp.url!=url or resp.status_code!=200:
                raise ValueError('Unexpected comic catalog response')
            for block in resp.iter_content(65536):
                out.extend(block)
                if len(out)>limit:
                    raise ValueError('Comic catalog response exceeded size limit')
        return out

    def refresh(self):
        try:
            try:
                out=self._download(URL,LIMIT)
                combined=merge(list(reversed(feed_rows(self.data))),parse(out))
                encoded=json.dumps(dict(version=1,series=combined),ensure_ascii=False).encode()
                if len(encoded)>LIMIT:
                    raise ValueError('Comic catalog is too large')
                parse(encoded)
                atomic(self.data/'comic-catalog-cache.json',encoded)
            except (OSError,ValueError,TypeError,KeyError):
                # Leave the bundled and last good catalog available offline.
                pass
            try:
                notices=self._download(NOTICE_URL,NOTICE_LIMIT)
                parse_notices(notices)
                # Replace, do not merge: a reviewed repair must clear its badge.
                atomic(self.data/NOTICE_NAME,notices)
            except (OSError,ValueError,TypeError,KeyError):
                pass
        finally:
            self.lock.release()
