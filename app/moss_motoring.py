"""Small exact publisher-issued fallback for the Moss Motoring archive."""
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import requests

ARCHIVE = 'https://mossmotoring.com/archives/'
DOCUMENT = re.compile(r'/wp-content/uploads/\d{4}/\d{2}/[A-Za-z0-9_-]+\.pdf\Z', re.I)
SEED = Path(__file__).with_name('moss_motoring_issues.json')


def _allowed(url):
    parts = urlsplit(url)
    return (parts.scheme == 'https' and parts.netloc == 'www.mossmotoring.com'
            and not parts.query and not parts.fragment and bool(DOCUMENT.fullmatch(parts.path)))


@lru_cache(maxsize=1)
def _documents():
    rows = json.loads(SEED.read_text(encoding='utf-8'))
    return {row['url']: (row['title'], row['date']) for row in rows if _allowed(row['url'])}


def is_document(url):
    return url in _documents()


def is_pdf(response):
    return response.headers.get('Content-Type', '').split(';', 1)[0].strip().lower() == 'application/pdf'


def scan(fetch, issue, sid, name):
    count = 0
    for url, (title, date) in _documents().items():
        try:
            with fetch(url, timeout=(4, 8), no_redirects=True) as response:
                if (response.url != url
                        or not is_pdf(response)
                        or response.raw.read(5) != b'%PDF-'):
                    continue
        except (requests.RequestException, OSError, ValueError):
            continue
        issue(sid, name, title, date, url, page=url)
        count += 1
    return count
