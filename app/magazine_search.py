"""Read-only magazine discovery through the public Internet Archive search index."""
import json
import re
import time
import unicodedata

import requests

ENDPOINT = 'https://archive.org/advancedsearch.php'
LIMIT = 20
MAX_PAGE = 50
MAX_RESPONSE = 256 * 1024
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')


class ArchiveUnavailable(Exception):
    pass


def archive_query(value):
    # Only words inside a fixed phrase; input cannot add Solr fields or operators.
    words = re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', value))
    phrase = ' '.join(words)
    if not phrase or len(phrase) > 120:
        raise ValueError('Enter a magazine title of up to 120 characters.')
    return (f'title:"{phrase}" AND (mediatype:texts OR mediatype:collection) AND '
            '(collection:magazine_rack OR collection:videogamemagazines OR collection:magazine_packs OR subject:magazine OR title:magazine '
            'OR description:magazine OR subject:periodical)')


def search(value, page, get=requests.get):
    query = archive_query(value)
    params = {'q': query, 'fl[]': ['identifier','title','date','year'],
              'rows': LIMIT, 'page': page, 'sort[]': ['downloads desc', 'identifier asc'], 'output': 'json'}
    end = time.monotonic() + 18
    try:
        with get(ENDPOINT, params=params, timeout=(3, 15), stream=True,
                 allow_redirects=False) as response:
            if response.status_code != 200:
                raise ArchiveUnavailable
            body = bytearray()
            for chunk in response.iter_content(8192):
                body.extend(chunk)
                if len(body) > MAX_RESPONSE or time.monotonic() > end:
                    raise ArchiveUnavailable
        envelope = json.loads(body)['response']
        total, docs = envelope['numFound'], envelope['docs']
        if type(total) is not int or total < 0 or not isinstance(docs,list):
            raise ArchiveUnavailable
    except (ValueError, KeyError, TypeError, requests.RequestException) as err:
        raise ArchiveUnavailable from err
    items, seen = [], set()
    for item in docs[:LIMIT]:
        if not isinstance(item,dict):
            continue
        key = item.get('identifier')
        if not isinstance(key,str) or not IDENTIFIER.fullmatch(key) or key in seen:
            continue
        seen.add(key)
        title = item.get('title')
        date = item.get('date') or item.get('year')
        items.append(dict(title=title[:240] if isinstance(title,str) and title.strip() else key,
                          date=str(date)[:10] if isinstance(date,(str,int)) else '',
                          url='https://archive.org/details/'+key))
    return dict(items=items, page=page, more=page<MAX_PAGE and page*LIMIT<total)
