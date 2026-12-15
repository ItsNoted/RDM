"""Opt-in, curated manifests for Internet Archive magazine PDFs."""
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

KIND = 'unverified_archive_index'
BATCH = '2026-12-14T02:43:30Z'
ROOT = 'https://archive.org'
ID = re.compile(r'[A-Za-z0-9_.-]{1,120}')
STAMP = re.compile(r'(?:19|20)\d{2}(?:-(?:0[1-9]|1[0-2]))?')
BATCH_STAMP = re.compile(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')


def index(manifest):
    items = {}
    for source in manifest:
        batch = source.get('catalog_batch', BATCH)
        if not isinstance(batch, str) or not BATCH_STAMP.fullmatch(batch):
            raise ValueError('Invalid archive catalog batch')
        datetime.strptime(batch, '%Y-%m-%dT%H:%M:%SZ')
        item = source['item']
        if not ID.fullmatch(item) or item in ('.', '..'):
            raise ValueError('Invalid archive item')
        url = ROOT + '/details/' + item
        if url in items:
            raise ValueError('Duplicate archive item')
        rows = []
        paths = {}
        for title, stamp, identifier, file in source['issues']:
            segments = file.split('/')
            if (not ID.fullmatch(identifier) or identifier in ('.','..') or (file and (not file.lower().endswith('.pdf')
                    or len(file) > 420 or len(segments) > 6 or any(s in ('','.','..') for s in segments)))
                    or re.search(r'[\\%?\x00-\x1f\x7f]',file) or not title or len(title)>150
                    or (stamp and not STAMP.fullmatch(stamp))):
                raise ValueError('Invalid archive issue')
            page = ROOT + '/details/' + identifier
            pdf = ROOT + '/download/' + identifier + '/' + quote(file,safe='/') if file else page
            if pdf in paths:
                raise ValueError('Duplicate archive PDF')
            paths[pdf] = None if file else identifier
            rows.append((title,stamp,pdf,page))
        if not 5 <= len(rows) <= 700:
            raise ValueError('Invalid archive issue count')
        items[url] = dict(name=source['name'],url=url,category=source['category'],kind=KIND,
                          description=source['description'],issue_count=len(rows),
                          latest_issue_year=source['latest_issue_year'],added_on=batch[:10],
                          checked_on=batch[:10],catalog_batch=batch,starter=False,enabled=True,
                          rows=tuple(rows),paths=paths)
    return items


ENTRIES = index(json.loads(Path(__file__).with_name('archive_catalog.json').read_text(encoding='utf-8')))
