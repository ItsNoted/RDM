"""On-demand review of public Archive magazine metadata; no issue files are fetched."""
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
import secrets
import threading
import time
from urllib.parse import quote

import requests

from magazine_search import ArchiveUnavailable, ENDPOINT, IDENTIFIER, item_key

KIND = 'archive_metadata_only'  # Stable storage identifier for older installations.
MIN_ISSUES = 5
MAX_PDF = 500 * 1024 * 1024
PACK_KEY = re.compile(r'#rdm-issue-(\d{1,4})-(\d{1,5})(?:-([0-9a-f]{16}))?\Z')
MAX_ISSUES = 650
MAX_BYTES = 4 * 1024 * 1024
TTL = 600
MONTHS = {name: i for i, name in enumerate(
    'january february march april may june july august september october november december'.split(), 1)}
SKIP = re.compile(r'\b(?:supplements?|specials?|samplers?|previews?|covers?|index|annuals?|bookazines?)\b', re.I)
EXPLICIT = re.compile(r'\b(?:issue|number|no)\.?\s*#?\s*(\d{1,5})(?!\d)|#\s*(\d{1,5})(?!\d)', re.I)
VOLUME = re.compile(r'\b(?:vol(?:ume)?)\.?\s*(\d{1,4})\b', re.I)
TIMEBOUND = threading.BoundedSemaphore(2)


def item_url(item):
    if not isinstance(item, str) or not IDENTIFIER.fullmatch(item):
        raise ValueError('Invalid Internet Archive listing.')
    return 'https://archive.org/details/' + item


def read_json(url, *, get, params=None):
    deadline = time.monotonic() + 20
    try:
        with get(url, params=params, timeout=(3, 16), stream=True, allow_redirects=False) as r:
            if r.status_code != 200:
                raise ArchiveUnavailable
            buffer = bytearray()
            for chunk in r.iter_content(16384):
                buffer.extend(chunk)
                if len(buffer) > MAX_BYTES or time.monotonic() > deadline:
                    raise ArchiveUnavailable
        result = json.loads(buffer)
        if not isinstance(result, dict):
            raise ArchiveUnavailable
        return result
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise ArchiveUnavailable from exc


def scalar(value):
    if isinstance(value, list):
        value = next((part for part in value if isinstance(part, str) and part), '')
    return value if isinstance(value, str) else ''


def words(text):
    return ' '.join(re.findall(r'[^\W_]+', text.casefold()))


def series_label(title):
    extras = {'uk', 'us', 'usa', 'australian', 'australia', 'magazine', 'collection', 'archive', 'pack'}
    normalized = ' '.join(word for word in words(title).split() if word not in extras)
    # Archive uploaders sometimes add a label that is not on the magazine.
    # Only trim known trailing pack labels; don't guess a shared publication.
    return re.sub(r' (?:treasure trove|complete run|full run)$', '', normalized)


def issue_number(title, series):
    if not title or SKIP.search(title):
        return None
    norm = words(title)
    if series and (norm == series or norm.startswith(series + ' ')):
        rest = norm[len(series):].strip()
    elif re.match(r'^(issue|number|no)\b', norm):
        rest = norm
    else:
        return None
    match = EXPLICIT.search(title)
    if match:
        number = int(match[1] or match[2])
    else:
        match = re.match(r'^(?:magazine\s+)?n?(\d{1,5})(?:\s|$)', rest)
        if not match:
            return None
        number = int(match[1])
        if 1700 <= number <= 2200:
            return None
    vol = VOLUME.search(title)
    return (int(vol[1]) if vol else 0, number) if number else None


# A filename must begin with a title and immediately identify the issue.
# Digits in subtitles, dates alone and generic filenames are not evidence.
FILE_LABEL = re.compile(
    r'^(.{2,100}?)[\s._–—-]+(?:(?:vol(?:ume)?\.?[\s._-]*\d{1,4})[\s,._-]+)?'
    r'(?:(?:issue|number|no)\.?[\s._-]*|n(?=\d)|#\s*)?([0-9]{1,5})(?![^\W_])', re.I)
GENERIC_SERIES = {'issue', 'issues', 'magazines', 'scan', 'scans', 'periodical',
                  'periodicals','unknown','file','files','various','misc','various titles'}


def pack_series(title, files):
    """Prefer the named series, or infer one consistent series from filenames."""
    declared = series_label(title)
    groups = {}
    for filename, *_ in files:
        stem = PurePosixPath(filename).stem
        match = FILE_LABEL.match(stem)
        if not match:
            continue
        label = ' '.join(match[1].replace('_',' ').strip(' ._-–—').split())
        key = series_label(label)
        if len(key)<3 or key in GENERIC_SERIES or not any(c.isalpha() for c in key):
            continue
        if not (number := issue_number(stem,key)):
            continue
        _, numbers = groups.setdefault(key,(label,set()))
        numbers.add(number)
    viable = [(key,label) for key,(label,numbers) in groups.items() if len(numbers)>=MIN_ISSUES]
    # Even a small second recurring title makes this a mixed archive.
    if viable and (len(viable)>1 or any(len(numbers)>=2 and key!=viable[0][0]
                                      for key,(_,numbers) in groups.items())):
        raise ValueError('This pack contains more than one magazine. Choose a single-title archive.')
    if not viable or declared==viable[0][0]:
        return declared,title,None
    matched={n for name,*_ in files if (n:=issue_number(PurePosixPath(name).stem,declared))}
    if len(matched)>=MIN_ISSUES:
        return declared,title,None
    key,label=viable[0]
    return key,label,sha256(key.encode()).hexdigest()[:16]


def pack_issue_key(stem, series, inferred):
    if inferred and not words(stem).startswith(series+' '):
        return None
    return issue_number(stem,series)


def issue_date(date, title):
    stamp = re.match(r'^((?:18|19|20)\d{2})(?:-(0[1-9]|1[0-2]))?(?:-|T|$)', scalar(date))
    if stamp:
        return stamp[1]+('-'+stamp[2] if stamp[2] else '')
    for name, month in MONTHS.items():
        if match := re.search(r'\b'+name+r'\s+((?:18|19|20)\d{2})\b', title, re.I):
            return f'{match[1]}-{month:02d}'
    return ''


@dataclass(frozen=True)
class Issue:
    title: str
    date: str
    url: str
    page: str
    downloadable: bool = False


@dataclass(frozen=True)
class Review:
    title: str
    url: str
    records: tuple[Issue, ...]


def pdf_files(payload, *, originals=False):
    files = payload.get('files')
    if not isinstance(files, list) or len(files)>8000:
        return
    for row in files:
        if not isinstance(row, dict) or row.get('private') or (originals and row.get('source')!='original'):
            continue
        name, size = scalar(row.get('name')), str(row.get('size',''))
        if (not name.lower().endswith('.pdf') or len(name)>420
                or any(not part or part in ('.','..') for part in name.split('/'))
                or re.search(r'[\\%<>?#\x00-\x1f\x7f]',name)
                or not re.fullmatch(r'[0-9]{1,10}',size)
                or not 1 <= int(size) <= MAX_PDF):
            continue
        yield name, int(size), row.get('source')=='original'


def public_metadata(item,get):
    payload = read_json('https://archive.org/metadata/'+item, get=get)
    md = payload.get('metadata')
    if (not isinstance(md,dict) or scalar(md.get('identifier'))!=item
            or md.get('access-restricted-item') or md.get('is_dark') or payload.get('is_dark')
            or payload.get('access-restricted-item')):
        raise ValueError('This Archive item is unavailable or restricted.')
    return payload,md


def download_target(source_url, ref, get=requests.get):
    """Resolve just the queued issue using fresh public Archive metadata."""
    source = item_key(source_url)
    if not source or source_url != item_url(source):
        raise ValueError('Invalid Archive source.')
    pack = PACK_KEY.fullmatch(ref[len(source_url):]) if ref.startswith(source_url) else None
    item = source if pack else item_key(ref)
    if not item or (not pack and (item==source or ref!=item_url(item))):
        raise ValueError('Invalid Archive issue reference.')
    try:
        payload, md = public_metadata(item,get)
    except ArchiveUnavailable as exc:
        raise ValueError('Internet Archive is unavailable. Try this download again later.') from exc
    if md.get('mediatype')!='texts':
        raise ValueError('This Archive item does not contain an issue PDF.')
    candidates = list(pdf_files(payload,originals=bool(pack)))
    if pack:
        key = int(pack[1]),int(pack[2])
        series, _, signature = pack_series(scalar(md.get('title')) or item,candidates)
        if pack[3]!=signature:
            raise ValueError('The magazine files in this pack changed. Check the archive again.')
        candidates = [f for f in candidates if pack_issue_key(PurePosixPath(f[0]).stem,series,signature)==key]
    else:
        collections = md.get('collection')
        if source not in (collections if isinstance(collections,list) else [collections]):
            raise ValueError('This issue is no longer in the selected Archive collection.')
    if not candidates:
        raise ValueError('Archive does not list a public PDF for this issue.')
    name = min(candidates, key=lambda f:(not f[2],f[1],f[0]))[0]
    return f'https://archive.org/download/{item}/{quote(name,safe="/")}'

def inspect(item, get=requests.get):
    page = item_url(item)
    if not TIMEBOUND.acquire(blocking=False):
        raise ArchiveUnavailable
    try:
        return _inspect(item, page, get)
    finally:
        TIMEBOUND.release()


def _inspect(item, page, get):
    payload,md = public_metadata(item,get)
    title = ' '.join(scalar(md.get('title')).split())[:100] or item
    kind = scalar(md.get('mediatype'))
    series = series_label(title)
    if kind not in ('texts', 'collection'):
        raise ValueError('Only public magazine listings and collections can be checked.')
    records = {}

    def remember(key, date, url, archive_page, downloadable=False):
        vol, number = key
        label = f'Volume {vol}, Issue #{number}' if vol else f'Issue #{number}'
        old = records.get(key)
        if not old or (downloadable, bool(date)) > (old.downloadable, bool(old.date)):
            records[key] = Issue(label, date, url, archive_page, downloadable)

    if kind == 'collection':
        envelope = read_json(ENDPOINT, get=get, params={
            'q': f'collection:"{item}" AND mediatype:texts', 'rows':MAX_ISSUES, 'page':1,
            'output':'json', 'fl[]':['identifier','title','date','access-restricted-item'], 'sort[]':['identifier asc'],
        }).get('response', {})
        if not isinstance(envelope, dict):
            raise ArchiveUnavailable
        total, docs = envelope.get('numFound'), envelope.get('docs')
        if type(total) is not int or total < 0 or not isinstance(docs, list):
            raise ArchiveUnavailable
        if total > MAX_ISSUES or len(docs) < total:
            raise ValueError('This collection is too broad to check at once. Try a smaller magazine collection.')
        for row in docs[:MAX_ISSUES]:
            if not isinstance(row, dict):
                continue
            child, label = scalar(row.get('identifier')), scalar(row.get('title'))
            if not IDENTIFIER.fullmatch(child) or not (key := issue_number(label, series)):
                continue
            dest = item_url(child)
            remember(key, issue_date(row.get('date'), label), dest, dest, not row.get('access-restricted-item'))
    else:
        files = payload.get('files', [])
        if not isinstance(files, list):
            raise ArchiveUnavailable
        if len(files) > 8000:
            raise ValueError('This pack is too large to check at once.')
        candidates = list(pdf_files(payload, originals=True))
        series, title, signature = pack_series(title,candidates)
        ending = '-'+signature if signature else ''
        for filename, _, _ in candidates:
            basename = PurePosixPath(filename).stem
            if not (key := pack_issue_key(basename,series,signature)):
                continue
            remember(key, issue_date('',basename), f'{page}#rdm-issue-{key[0]}-{key[1]}{ending}', page, True)
        if not records and (key := EXPLICIT.search(title)):
            number = int(key[1] or key[2])
            if number:
                remember((0,number),issue_date(md.get('date'),title),page,page)
        if not records and re.search(r'\b0\d{1,4}\b', title):
            # One expressly numbered standalone listing is not a series.
            number = int(re.search(r'\b0\d{1,4}\b', title)[0])
            if number:
                remember((0,number),issue_date(md.get('date'),title),page,page)
    if len(records)>MAX_ISSUES:
        raise ValueError('This pack contains too many issues to check at once.')
    return Review(title, page, tuple(records[key] for key in sorted(records)))


class CheckCache:
    """Short-lived, server-owned review snapshots; Save never trusts client rows."""
    def __init__(self):
        self.items = OrderedDict()
        self.lock = threading.Lock()

    def remember(self, review):
        token=secrets.token_urlsafe(24)
        with self.lock:
            self.items[token]=(time.monotonic()+TTL,review)
            while len(self.items)>24:
                self.items.popitem(last=False)
        return token

    def get(self, token):
        with self.lock:
            expires, review=self.items.get(token,(0,None))
            if expires>time.monotonic():
                return review
            self.items.pop(token,None)
        return None


checks=CheckCache()
