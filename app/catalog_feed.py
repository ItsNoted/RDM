"""Optional, data-only source updates from RDM's own public catalog branch."""
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import unicodedata
from urllib.parse import quote, unquote, urljoin, urlsplit

URL = 'https://raw.githubusercontent.com/ItsNoted/Reader-Discovery-Manager/catalog-feed/app/source_catalog_feed.json'
SCHEMA_VERSION = 1
KIND = 'catalog_publisher'
SCANNER = 'direct-publisher-pdf-v1'
MAX_BYTES = 384 * 1024
MAX_ITEMS = 600
URL_V2 = 'https://raw.githubusercontent.com/ItsNoted/Reader-Discovery-Manager/catalog-feed/app/source_catalog_feed_v2.json'
KIND_V2 = 'catalog_issue_index'
SCANNER_V2 = 'publisher-issue-index-v1'
KINDS = frozenset({KIND, KIND_V2})
MAX_BYTES_V2 = 2 * 1024 * 1024
URL_V3 = 'https://raw.githubusercontent.com/ItsNoted/Reader-Discovery-Manager/main/app/shared_archive_feed.json'
MAX_BYTES_V3 = 1024 * 1024
MAX_BYTES_V6 = 2 * 1024 * 1024
MAX_TOTAL_V6 = 12000
URL_V4 = 'https://raw.githubusercontent.com/ItsNoted/RDM/main/app/extended_archive_feed.json'
URL_V5 = 'https://raw.githubusercontent.com/ItsNoted/RDM/main/app/additional_archive_feed.json'
URL_V6 = 'https://raw.githubusercontent.com/ItsNoted/RDM/main/app/source_catalog_modern_archive.json'
MAX_PDF_URL = 960
MAX_INDEX_ISSUES = 500
MAX_INDEX_TOTAL = 10000
MAX_PDF_HOSTS = 8
CQ_ARCHIVE = 'https://archive.org/details/cq-amateur-radio'
SEVENTY_THREE_ARCHIVE = 'https://archive.org/details/73-magazine'
MONITORING_TIMES_ARCHIVE = 'https://archive.org/details/monitoringtimes'

LIBERATOR_ARCHIVE = 'https://www.marxists.org/history/usa/culture/pubs/liberator/'
NEW_MASSES_ARCHIVE = 'https://www.marxists.org/history/usa/pubs/new-masses/index.htm'
LIBERATOR_PATH = re.compile(r'/history/usa/culture/pubs/liberator/(?P<year>19(?:18|19|2[0-4]))/(?:[0-9]{2}|11-12)/v(?:[1-7]|04)n[0-9]{2}(?:-12)?(?:-w[0-9]{2})?-(?P<month>[a-z]{3}(?:-dec)?)-(?P=year)-liberator\.pdf')
NEW_MASSES_PATH = re.compile(r'/history/usa/pubs/new-masses/(?P<year>192[6-9]|1930)/(?:v0[1-6](?:n|-)[0-9]{2}-(?P<month>[a-z]{3})-(?P=year)-New(?:-|%20)Masses(?:-(?:2nd|5th)-rev)?|NM-(?P=year)-(?P<num>0[1-9]|1[0-2])-(?P<short>[a-z]{3}))\.pdf')
MIA_ISSUES = {
    LIBERATOR_ARCHIVE: ('1918-03','1924-10',78,LIBERATOR_PATH),
    NEW_MASSES_ARCHIVE: ('1926-05','1930-12',55,NEW_MASSES_PATH),
}
MIA_MONTH = dict(zip(('jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'), range(1,13)), **{'nov-dec':11})
MASSES_ARCHIVE = 'https://dlib.nyu.edu/themasses/frontpage'
MASSES_PDF_HOST = 'mc.dlib.nyu.edu'
MASSES_ISSUE_PATH = re.compile(r'/files/books/(masses(?:00[1-9]|0[1-7][0-9]|121))/\1_lo\.pdf')
DLARC_RANGES = {
    CQ_ARCHIVE: (1945, 1963, 230),
    SEVENTY_THREE_ARCHIVE: (1960, 2003, 514),
    MONITORING_TIMES_ARCHIVE: (1986, 2013, 317),
}
DLARC_ITEM = {
    MONITORING_TIMES_ARCHIVE: re.compile(r'Monitoring_Times_(?:19[89][0-9]|20[01][0-9])-(?:0[1-9]|1[0-2])'),
    SEVENTY_THREE_ARCHIVE: re.compile(r'(?:73-magazine-(?:19[6-9][0-9]|200[0-3])-(?:0[1-9]|1[0-2])|73Magazineholiday1976)'),
    CQ_ARCHIVE: re.compile(r'(?:cq-[1-9][0-9]?-(?:[1-9]|1[0-2])|cq-12-2_1956-02|cqjanuary196200unse)'),
}
DLARC_MIRROR = re.compile(r'(?:ia|dn)[0-9]{5,8}(?:\.[a-z]{2})?\.archive\.org')
DLARC_FILENAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,150}\.pdf', re.I)
FIELD_STREAM_ARCHIVE = 'https://fieldandstream.com/digital-downloads'
FIELD_STREAM_HISTORY = 'https://archive.org/details/pub_field-stream'
FIELD_STREAM_ITEM = re.compile(r'sim_field-stream_(?P<stamp>(?:189[5-9]|19[0-9]{2}|20[0-9]{2})-(?:0[1-9]|1[0-2]))_[0-9]{1,2}_[0-9]{1,2}\Z')
FIELD_STREAM_SPECIAL_DATES = {
    'sim_field-stream_1895-12-01_1_1': '1895-12',
    'sim_field-stream_july-august-1896_1_4': '1896-07',
    'sim_field-stream_march-april-1902_7_1': '1902-03',
    'sim_field-stream_october-november-1902_7_7': '1902-10',
}
FIELD_STREAM_PUBLISHER_PATH = re.compile(r'/wp-content/uploads/20[0-9]{2}/(?:0[1-9]|1[0-2])/[A-Za-z0-9][A-Za-z0-9_.-]{1,150}\.pdf\Z',re.I)
COMPUTER_ENTERTAINER_ARCHIVE = 'https://archive.gamehistory.org/folder/519c0dbd-0f5d-45fe-83c2-355a756391a9'
RMA_ARCHIVE = 'https://sites.google.com/view/rmahome/rma01'
RMA_PDF_HOST = 'drive.usercontent.google.com'
RMA_PDF_URL = re.compile(r'https://drive\.usercontent\.google\.com/download\?id=[A-Za-z0-9_-]{20,80}&export=download')
DAILY = 24 * 60 * 60
CURATED_FRESHNESS = 5 * 60
RETRY = 60 * 60
MANUAL_COOLDOWN = 30
MAX_SCAN = 500

STAMP = re.compile(r'20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z')
TEXT_CONTROL = re.compile(r'[<>\x00-\x1f\x7f]')
HOST_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
PRIVATE_SUFFIXES = {'local', 'localhost', 'internal', 'intranet', 'test', 'invalid', 'example', 'onion', 'lan', 'home', 'corp', 'arpa'}
EMPTY = {'schema_version': SCHEMA_VERSION, 'revision': 0, 'entries': []}
ENTRY_KEYS = {'name', 'url', 'category', 'description', 'scanner', 'issue_count', 'checked_on',
              'latest_issue_year', 'catalog_batch'}

# The shipped scanner accepts direct, explicitly labeled full issues only. No
# remote selectors, regexes, behaviors, redirects to other origins or readers.
ISSUE_LABEL = re.compile(
    r'(?:download(?: the)?(?: full| complete)? (?:issue|pdf)(?:\s*[#:]?\s*\d+)?|'
    r'(?:full|complete) (?:issue|pdf)|'
    r'issue\s*[#:]?\s*\d+[\w./ –—-]*(?:\(pdf\))?|'
    r'(?:vol(?:ume)?\.?\s*\d+.*(?:issue|no\.)\s*\d+)|'
    r'(?:spring|summer|fall|autumn|winter|january|february|march|april|may|june|july|'
    r'august|september|october|november|december)(?:/[a-z]+)?\s+\d{4}(?:\s*\(pdf\))?)',
    re.I)
NOT_ISSUE = re.compile(r'\b(?:sample|excerpt|preview|media kit|advertising|supplement|contents|draft|article)\b', re.I)


def _utc(sec):
    return datetime.fromtimestamp(sec, timezone.utc)


def _stamp(sec):
    return _utc(sec).strftime('%Y-%m-%dT%H:%M:%SZ') if sec is not None else None


def _plain(value, lo, hi):
    if (type(value) is not str or not lo <= len(value) <= hi or value != value.strip()
            or TEXT_CONTROL.search(value) or any(unicodedata.category(c) in {'Cc', 'Cf', 'Cs'} for c in value)):
        raise ValueError('Invalid feed text')
    return value


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('Duplicate JSON key')
        out[key] = value
    return out


def _json(blob, limit=MAX_BYTES):
    if len(blob) > limit:
        raise ValueError('Catalog feed is too large')
    return json.loads(blob.decode('utf-8'), object_pairs_hook=_pairs)


def public_origin(url, limit=480):
    """Validate a canonical public-looking HTTPS origin without DNS or fetching."""
    if type(url) is not str or len(url) > limit or not url.startswith('https://'):
        raise ValueError('Invalid publisher URL')
    p = urlsplit(url)
    host = p.hostname or ''
    labels = host.split('.')
    if (not host or not host.isascii() or p.netloc != host or len(host) > 253 or len(labels) < 2
            or not all(HOST_LABEL.fullmatch(x) for x in labels)
            or labels[-1] in PRIVATE_SUFFIXES or not re.fullmatch(r'[a-z][a-z0-9-]{1,62}', labels[-1])
            or p.query or p.fragment or '?' in url or '#' in url or '\\' in url
            or p.scheme != 'https' or url != 'https://' + host + p.path):
        raise ValueError('Use a public publisher HTTPS URL without ports, credentials, queries or fragments')
    return p


def publisher_url(url):
    p = public_origin(url)
    if (p.path and not re.fullmatch(r'/[A-Za-z0-9._~/-]*', p.path)
            or '//' in p.path or any(x in {'.','..'} for x in p.path.split('/'))
            or p.path.lower().endswith('.pdf')):
        raise ValueError('Use a stable publisher archive page')
    return url


def document_url(archive, href):
    """Same-origin PDF links from an explicitly added compiled-adapter source."""
    try:
        base = public_origin(archive)
        url = urljoin(archive, href).split('#', 1)[0]
        p = public_origin(url)
        path = unquote(p.path)
        if (p.hostname != base.hostname or not path.lower().endswith('.pdf') or len(path) > 425
                or not re.fullmatch(r'/[A-Za-z0-9._~()/ -]+', path) or '//' in path
                or any(x in {'.','..'} for x in path.split('/'))):
            return ''
        return 'https://' + p.hostname + quote(path, safe='/~()')
    except (ValueError, TypeError):
        return ''


def name_key(value):
    return unicodedata.normalize('NFKC',' '.join(value.split())).casefold()


def url_key(value):
    p = urlsplit(value)
    host = p.hostname or ''
    return host.removeprefix('www.') + unquote(p.path).rstrip('/') + ('?' + p.query if p.query else '')


class IndexedIssue(NamedTuple):
    title: str
    date: str
    url: str


def _index_date(value, max_year, *, min_year=1):
    if type(value) is not str or not re.fullmatch(r'[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?',value):
        raise ValueError('Use a year, ISO month, or ISO day for each index issue')
    year = int(value[:4])
    date.fromisoformat(value + ('-01-01' if len(value)==4 else '-01' if len(value)==7 else ''))
    if not min_year <= year <= max_year:
        raise ValueError('Curated issue year is outside the supported range')
    return value


def _index_path(url, pdf=False):
    p = public_origin(url,MAX_PDF_URL if pdf else 480)
    path = unquote(p.path,errors='strict')
    safe = "/~!$&'()+,;=@"
    if (quote(path,safe=safe) != p.path or '//' in path or any(x in {'.','..'} for x in path.split('/'))
            or any(c in path for c in ('?', '#', '\\', '%'))
            or any(unicodedata.category(c) in {'Cc','Cf','Cs'} for c in path)
            or path.lower().endswith('.pdf') != pdf):
        raise ValueError('Use stable direct catalog URLs with a canonical path')
    return p


def dlarc_parts(archive, url):
    if archive not in DLARC_ITEM or type(url) is not str:
        raise ValueError('Not a recognized DLARC index')
    p = _index_path(url, pdf=True)
    parts = p.path.split('/')
    if (p.netloc != 'archive.org' or len(parts)!=4 or parts[1]!='download'
            or not DLARC_ITEM[archive].fullmatch(parts[2]) or not DLARC_FILENAME.fullmatch(parts[3])):
        raise ValueError('Use canonical DLARC issue files')
    return parts[2], parts[3]


def field_stream_history_parts(url):
    p = _index_path(url, pdf=True)
    parts = p.path.split('/')
    identifier = parts[2] if len(parts)==4 else ''
    match = FIELD_STREAM_ITEM.fullmatch(identifier)
    stamp = match['stamp'] if match else FIELD_STREAM_SPECIAL_DATES.get(identifier)
    if (p.netloc!='archive.org' or not stamp or parts[1]!='download' or parts[3]!=identifier+'.pdf'):
        raise ValueError('Use an exact Field & Stream Internet Archive issue PDF')
    return identifier, parts[3], stamp


def _ia_same_file(original, candidate, identifier, filename):
    if candidate == original:
        return True
    p = urlsplit(candidate)
    return bool(p.scheme=='https' and p.hostname and p.netloc==p.hostname
                and not p.query and not p.fragment
                and DLARC_MIRROR.fullmatch(p.hostname)
                and re.fullmatch(r'/(?:[0-9]{1,3}/)?items/'+re.escape(identifier+'/'+filename),p.path))


def dlarc_download_matches(archive, original, candidate):
    try:
        identifier, filename = dlarc_parts(archive, original)
        return _ia_same_file(original, candidate, identifier, filename)
    except (TypeError, ValueError):
        return False


def field_stream_download_matches(original, candidate):
    try:
        identifier, filename, _stamp = field_stream_history_parts(original)
        return _ia_same_file(original, candidate, identifier, filename)
    except (TypeError, ValueError):
        return False


def _index_issues(entry, archive, max_year, *, bundled_historical=False):
    raw = entry['issues']
    hosts = entry.get('pdf_hosts',[])
    dlarc = DLARC_RANGES.get(archive)
    mia = MIA_ISSUES.get(archive) if bundled_historical else None
    limit = mia[2] if mia else dlarc[2] if dlarc else 79 if archive == MASSES_ARCHIVE else MAX_INDEX_ISSUES
    if (type(raw) is not list or not 5 <= len(raw) <= limit
            or len(raw)!=entry['issue_count'] or type(hosts) is not list or len(hosts)>MAX_PDF_HOSTS):
        raise ValueError('Curated issue count or PDF host list is not valid')
    allowed = {_index_path(archive).hostname}
    if mia and hosts:
        raise ValueError('MIA PDF downloads must use the exact archive host')
    if dlarc and hosts:
        raise ValueError('A DLARC index uses only archive.org')
    if archive == FIELD_STREAM_ARCHIVE and hosts != ['archive.org']:
        raise ValueError('The combined Field & Stream index uses only publisher PDFs and Internet Archive')
    if archive == MASSES_ARCHIVE and hosts != [MASSES_PDF_HOST]:
        raise ValueError('Use the NYU issue PDF host')
    for host in hosts:
        if (type(host) is not str or len(host)>253 or
                public_origin('https://'+host).hostname!=host or host in allowed):
            raise ValueError('Use unique exact publisher PDF hostnames')
        allowed.add(host)
    links, names = set(), set()
    items = []
    for x in raw:
        if type(x) is not dict or set(x) != {'title','date','url'}:
            raise ValueError('Unknown curated issue fields')
        title = _plain(x['title'],1,180)
        stamp = (_index_date(x['date'],1990,min_year=1982) if archive==COMPUTER_ENTERTAINER_ARCHIVE
                 else _index_date(x['date'],dlarc[1],min_year=dlarc[0]) if dlarc
                 else _index_date(x['date'],1917,min_year=1911) if archive==MASSES_ARCHIVE
                 else _index_date(x['date'],int(mia[1][:4]),min_year=int(mia[0][:4])) if mia
                 else _index_date(x['date'], max_year, min_year=1895 if archive == FIELD_STREAM_ARCHIVE else 1))
        url = x['url']
        if dlarc:
            identifier, filename = dlarc_parts(archive,url)
            if archive == SEVENTY_THREE_ARCHIVE:
                if identifier == '73Magazineholiday1976':
                    if stamp != '1976' or filename != '73Magazine197613.pdf':
                        raise ValueError('Use the exact 1976 holiday issue')
                elif (stamp != identifier.removeprefix('73-magazine-')
                      or not '1960-10' <= stamp <= '2003-09'):
                    raise ValueError('73 Magazine issue does not match its catalog date')
            if archive == MONITORING_TIMES_ARCHIVE and (
                    identifier != 'Monitoring_Times_' + stamp or filename != identifier + '.pdf'
                    or not '1986-07' <= stamp <= '2013-12'):
                raise ValueError('Monitoring Times issue does not match its catalog date and file')
            host = 'archive.org'
        elif mia:
            p = _index_path(url,pdf=True)
            match = mia[3].fullmatch(p.path) if p.hostname == 'www.marxists.org' else None
            if not match or not mia[0] <= stamp <= mia[1] or len(stamp) != 7:
                raise ValueError('Use the exact MIA full-issue PDF')
            groups = match.groupdict()
            month = MIA_MONTH.get(groups.get('month') or groups.get('short'),0)
            if (stamp != f'{groups["year"]}-{month:02}'
                    or (groups.get('num') is not None and groups['num'] != stamp[-2:])):
                raise ValueError('MIA issue does not match its date')
            host = p.hostname
        elif archive == MASSES_ARCHIVE:
            p = _index_path(url,pdf=True)
            if (p.hostname != MASSES_PDF_HOST or not MASSES_ISSUE_PATH.fullmatch(p.path)
                    or len(stamp) != 7):
                raise ValueError('Use the exact NYU issue PDF')
            host = p.hostname
        elif archive == FIELD_STREAM_ARCHIVE:
            p = _index_path(url,pdf=True)
            host = p.hostname
            if host == 'archive.org':
                _identifier,_filename,archive_date = field_stream_history_parts(url)
                if stamp != archive_date:
                    raise ValueError('Field & Stream archived issue date does not match its file')
            elif (host != 'fieldandstream.com' or not FIELD_STREAM_PUBLISHER_PATH.fullmatch(p.path)
                  or int(stamp[:4]) < 2024):
                raise ValueError('Use an exact contemporary Field & Stream publisher PDF')
        elif archive==RMA_ARCHIVE and RMA_PDF_HOST in hosts and type(url) is str and RMA_PDF_URL.fullmatch(url):
            host = RMA_PDF_HOST
        else:
            host = _index_path(url,pdf=True).hostname
        key = url_key(url)
        title_date = (name_key(title),stamp)
        if host not in allowed or key in links or title_date in names:
            raise ValueError('Unexpected publisher PDF host or duplicate issue')
        links.add(key)
        names.add(title_date)
        items.append(IndexedIssue(title,stamp,x['url']))
    if max(int(x.date[:4]) for x in items)!=entry['latest_issue_year']:
        raise ValueError('Curated source latest issue year must match its index')
    return tuple(items),links

def _validate_shared_archive(blob, categories, now, version):
    """Remote archive data is manual-download only; it cannot grant rights or add external hosts."""
    import archive_catalog
    raw = _json(blob, MAX_BYTES_V6 if version == 6 else MAX_BYTES_V3)
    if (type(raw) is not dict or set(raw) != {'schema_version', 'revision', 'entries'}
            or type(raw['schema_version']) is not int or raw['schema_version'] != version
            or type(raw['revision']) is not int or not 0 <= raw['revision'] <= 2_147_483_647
            or type(raw['entries']) is not list or len(raw['entries']) > 200
            or (not raw['revision'] and raw['entries'])):
        raise ValueError('Invalid shared archive feed')
    utc = _utc(now)
    total = 0
    names = set()
    paths = set()
    mandatory = {'name', 'item', 'category', 'description', 'latest_issue_year', 'catalog_batch', 'issues'}
    for entry in raw['entries']:
        if (type(entry) is not dict or set(entry) - {'specials'} != mandatory
                or type(entry['item']) is not str or not archive_catalog.ID.fullmatch(entry['item'])
                or entry['item'] in archive_catalog.EXTERNAL_SOURCE_URLS
                or type(entry['category']) is not str or entry['category'] not in categories
                or type(entry['latest_issue_year']) is not int
                or type(entry['catalog_batch']) is not str or not STAMP.fullmatch(entry['catalog_batch'])):
            raise ValueError('Invalid shared archive entry')
        name = name_key(_plain(entry['name'], 1, 100))
        _plain(entry['description'], 1, 360)
        batch = datetime.fromisoformat(entry['catalog_batch'].replace('Z', '+00:00'))
        if name in names or batch > utc + timedelta(days=1):
            raise ValueError('Duplicate archive name or invalid listing date')
        names.add(name)
        regs, extras = entry['issues'], entry.get('specials', [])
        if (type(regs) is not list or not 5 <= len(regs) <= archive_catalog.MAX_ARCHIVE_ISSUES
                or type(extras) is not list or len(extras) > 100):
            raise ValueError('Shared archive issue limit exceeded')
        total += len(regs) + len(extras)
        if total > (MAX_TOTAL_V6 if version == 6 else 6000):
            raise ValueError('Shared archive feed issue budget exceeded')
        issues = set()
        years = set()
        for issue in (*regs, *extras):
            if type(issue) is not list or len(issue) != 4 or not all(type(v) is str for v in issue):
                raise ValueError('Invalid archive issue row')
            title, stamp, item, filename = issue
            _plain(title, 1, 150)
            if stamp:
                _index_date(stamp, utc.year + 1)
            if len(stamp) == 10 or not filename or not filename.lower().endswith('.pdf') or any(
                    ch in '#\\%?' or unicodedata.category(ch) in {'Cc', 'Cf', 'Cs'} for ch in filename):
                raise ValueError('Use a direct public Internet Archive PDF and year or month')
            path, identity = (item.casefold(), filename), (name_key(title), stamp)
            if path in paths or identity in issues:
                raise ValueError('Duplicate shared archive issue or file')
            paths.add(path)
            issues.add(identity)
            if stamp:
                years.add(int(stamp[:4]))
        if not years or entry['latest_issue_year'] != max(years):
            raise ValueError('Shared archive latest issue year does not match its dates')
    indexed = archive_catalog.index(raw['entries'])
    if any(e['public_domain_verified'] or e['mirror_urls'] for e in indexed.values()):
        raise ValueError('Remote archive entries cannot set rights or external URLs')
    return raw, tuple(indexed.values())


def validate(blob, categories, now, version=SCHEMA_VERSION, *, _bundled_historical=False):
    if version in (3, 4, 5, 6) and not _bundled_historical:
        return _validate_shared_archive(blob, categories, now, version)
    raw = _json(blob,MAX_BYTES_V2 if version==2 else MAX_BYTES)
    if (type(raw) is not dict or set(raw) != {'schema_version','revision','entries'}
            or type(raw['schema_version']) is not int or raw['schema_version'] != version
            or type(raw['revision']) is not int or not 0 <= raw['revision'] <= 2_147_483_647
            or type(raw['entries']) is not list or len(raw['entries']) > MAX_ITEMS):
        raise ValueError('Unsupported catalog feed schema')
    if not raw['revision'] and raw['entries']:
        raise ValueError('The empty seed is the only revision zero')
    seen, names, issue_links = set(), set(), set()
    items = []
    utc = _utc(now)
    for x in raw['entries']:
        curated = type(x) is dict and version==2 and x.get('scanner')==SCANNER_V2
        keys = ENTRY_KEYS | {'issues'} if curated else ENTRY_KEYS
        if type(x) is not dict or set(x)-({'pdf_hosts'} if curated else set()) != keys:
            raise ValueError('Unknown catalog entry fields')
        url = x['url'] if curated and _index_path(x['url']) else publisher_url(x['url'])
        key = url_key(url)
        historical = url in MIA_ISSUES
        if (_bundled_historical and (not historical or not curated or x['issue_count'] != MIA_ISSUES[url][2])) or (historical and not _bundled_historical):
            raise ValueError('Historical MIA manifests are bundled only')
        name = _plain(x['name'],1,100)
        description = _plain(x['description'],1,360)
        if (key in seen or name_key(name) in names
                or type(x['category']) is not str or x['category'] not in categories
                or type(x['scanner']) is not str or (not curated and x['scanner'] != SCANNER)
                or type(x['issue_count']) is not int or not 1 <= x['issue_count'] <= 100_000
                or type(x['latest_issue_year']) is not int or not (1 if curated else 1700) <= x['latest_issue_year'] <= utc.year+1
                or type(x['checked_on']) is not str or not re.fullmatch(r'20\d{2}-\d{2}-\d{2}',x['checked_on'])
                or type(x['catalog_batch']) is not str or not STAMP.fullmatch(x['catalog_batch'])):
            raise ValueError('Invalid or duplicate catalog entry')
        checked = date.fromisoformat(x['checked_on'])
        batch = datetime.fromisoformat(x['catalog_batch'].replace('Z','+00:00'))
        if checked > (utc+timedelta(days=1)).date() or batch > utc+timedelta(days=1):
            raise ValueError('Invalid catalog date')
        seen.add(key)
        names.add(name_key(name))
        # No external covers or previews: simply opening the catalog must never
        # cause a network request to a previously unconfigured publisher.
        items.append(dict(name=name,url=url,category=x['category'],description=description,
                          issue_count=x['issue_count'],checked_on=x['checked_on'],
                          latest_issue_year=x['latest_issue_year'],catalog_batch=x['catalog_batch'],
                          added_on=batch.date().isoformat(),kind=KIND_V2 if curated else KIND,starter=False,enabled=True))
        if curated:
            indexed,links = _index_issues(x,url,utc.year+1,bundled_historical=_bundled_historical)
            if len(issue_links)+len(links)>MAX_INDEX_TOTAL or issue_links.intersection(links):
                raise ValueError('Curated feed issue budget exceeded or duplicate PDF across sources')
            issue_links.update(links)
            items[-1]['issues'] = indexed
    return raw,tuple(items)


def load_bundled_historical(path, categories, now):
    """Only the app-shipped asset can opt into the two historical source shapes."""
    with path.open('rb') as file:
        blob = file.read(MAX_BYTES_V2+1)
    _, items = validate(blob,categories,now,version=2,_bundled_historical=True)
    if {x['url'] for x in items} != set(MIA_ISSUES):
        raise ValueError('The bundled historical catalog does not match its configured titles')
    return {x['url']: x for x in items}


def load_field_stream(path, categories, now):
    with path.open('rb') as file:
        blob = file.read(MAX_BYTES_V2+1)
    _, items = validate(blob,categories,now,version=2)
    if len(items)!=1 or items[0]['url']!=FIELD_STREAM_ARCHIVE or items[0]['name']!='Field & Stream':
        raise ValueError('Expected a single combined Field & Stream source')
    return items[0]


def scan(doc, source, issue, issue_date):
    seen = set()
    for a in doc.select('a[href]'):
        label = ' '.join(a.get_text(' ',strip=True).split()) or (a.get('aria-label') or a.get('title') or '').strip()
        if not 1 <= len(label) <= 150 or not ISSUE_LABEL.fullmatch(label) or NOT_ISSUE.search(label):
            continue
        url = document_url(source['url'],a['href'])
        if not url or url in seen or NOT_ISSUE.search(unquote(urlsplit(url).path).replace('_',' ')):
            continue
        title = label
        if label.lower().startswith(('download','full','complete')):
            title = Path(unquote(urlsplit(url).path)).stem.replace('_',' ').replace('-',' ')
        issue(source['id'],source['name'],title,issue_date(title),url,page=source['url'])
        seen.add(url)
        if len(seen) >= MAX_SCAN:
            break
    return len(seen)


class CatalogFeed:
    def __init__(self, path, categories, fetch, clock=time.time, *, version=SCHEMA_VERSION):
        if version not in (SCHEMA_VERSION, 2, 3, 4, 5, 6):
            raise ValueError('Unsupported catalog feed schema')
        self.version = version
        self.url = {1: URL, 2: URL_V2, 3: URL_V3, 4: URL_V4, 5: URL_V5, 6: URL_V6}[version]
        self.max_bytes = {1: MAX_BYTES, 2: MAX_BYTES_V2, 3: MAX_BYTES_V3, 4: MAX_BYTES_V3, 5: MAX_BYTES_V3, 6: MAX_BYTES_V6}[version]
        self.path = path
        self.categories = frozenset(categories)
        self.fetch = fetch
        self.clock = clock
        self._state = threading.Lock()
        self._run = threading.Lock()
        self._refreshing = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._feed = dict(EMPTY,schema_version=version)
        self._items = ()
        self._attempt = self._success = None
        self._failed = False
        self._load()

    def _load(self):
        try:
            with self.path.open('rb') as f:
                data = _json(f.read(self.max_bytes+4097),self.max_bytes+4096)
            if type(data) is not dict or set(data) != {'feed','attempt','success','failed'}:
                raise ValueError('Invalid feed cache')
            now = self.clock()
            for field in ('attempt','success'):
                sec = data[field]
                if sec is not None and (type(sec) is not int or not 0 <= sec <= now+DAILY):
                    raise ValueError('Invalid cache timestamp')
            if type(data['failed']) is not bool:
                raise ValueError('Invalid feed cache')
            self._feed,self._items = validate(json.dumps(data['feed'],ensure_ascii=False,separators=(',',':')).encode(),
                                             self.categories,now,self.version)
            self._attempt,self._success,self._failed = data['attempt'],data['success'],data['failed']
        except (OSError,ValueError,TypeError,RecursionError):
            # Corruption or no cache: the bundled catalog stays available.
            pass

    def _save(self, feed, attempt, success, failed):
        directory = self.path.parent
        filename = None
        try:
            with tempfile.NamedTemporaryFile(mode='wb',dir=directory,prefix='.catalog-feed-',delete=False) as f:
                filename = f.name
                f.write(json.dumps(dict(feed=feed,attempt=attempt,success=success,failed=failed),
                                   ensure_ascii=False,separators=(',',':')).encode())
                f.flush()
                os.fsync(f.fileno())
            os.replace(filename,self.path)
        finally:
            if filename:
                Path(filename).unlink(missing_ok=True)

    def items(self):
        with self._state:
            # Interface exposes a snapshot; callers cannot modify the cache.
            return tuple(dict(x) for x in self._items)

    def source(self,url):
        with self._state:
            return next((dict(x) for x in self._items if x['url']==url and x['kind']==KIND_V2),None)

    def status(self):
        with self._state:
            return dict(available=self._success is not None,stale=self._failed,checked_at=_stamp(self._success),
                        attempted_at=_stamp(self._attempt),revision=self._feed['revision'],items=len(self._items))

    def activity(self):
        with self._state:
            return self._refreshing.is_set(), self._attempt if self._failed else None

    def _request(self):
        started=time.monotonic()
        with self.fetch(self.url,timeout=(4,5),same_origin=True,no_redirects=True) as r:
            if r.url != self.url or r.status_code != 200:
                raise ValueError('Unexpected catalog feed response')
            if int(r.headers.get('Content-Length','0')) > self.max_bytes:
                raise ValueError('Catalog feed is too large')
            body = bytearray()
            for part in r.iter_content(4096):
                body.extend(part)
                if len(body)>self.max_bytes or time.monotonic()-started>12:
                    raise ValueError('Catalog feed transfer exceeded limits')
        return validate(bytes(body),self.categories,self.clock(),self.version)

    def refresh(self, force=False):
        if not self._run.acquire(blocking=False):
            return 'busy'
        try:
            now = int(self.clock())
            with self._state:
                attempt,success,failed = self._attempt,self._success,self._failed
                old = self._feed
            # The shared curated worker keeps the bell current without extra client requests.
            freshness = CURATED_FRESHNESS if self.version in (2, 3, 4, 5, 6) else DAILY
            interval = MANUAL_COOLDOWN if force else RETRY if failed else freshness
            if attempt is not None and now-attempt < interval:
                return 'unchanged'
            try:
                self._refreshing.set()
                new,items = self._request()
                if new['revision'] < old['revision'] or (new['revision']==old['revision'] and new!=old):
                    raise ValueError('Catalog feed revision rolled back or changed in place')
                self._save(new,now,now,False)
            except (OSError,ValueError,TypeError,RecursionError):
                # Keep previously verified entries and persist the status only.
                try:
                    self._save(old,now,success,True)
                except OSError:
                    pass
                with self._state:
                    self._attempt,self._failed = now,True
                return 'offline'
            with self._state:
                self._feed,self._items,self._attempt,self._success,self._failed = new,items,now,now,False
            return 'updated' if new!=old else 'unchanged'
        finally:
            self._refreshing.clear()
            self._run.release()

    def start(self, after_refresh=None):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread=threading.Thread(target=self._loop,args=(after_refresh,),
                                      name=f'rdm-catalog-feed-v{self.version}',daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()

    def _loop(self, after_refresh=None):
        # Don't let feed latency block sign-in or catalog access on startup.
        while not self._stop.is_set():
            self.refresh()
            if after_refresh is not None:
                after_refresh()
            self._stop.wait(60)
