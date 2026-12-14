"""Read-only magazine discovery through the public Internet Archive search index."""
import json
import re
import time
import unicodedata
from urllib.parse import urlsplit

import requests

ENDPOINT = 'https://archive.org/advancedsearch.php'
LIMIT = 20
MAX_PAGE = 50
MAX_RESPONSE = 256 * 1024
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')

ITEM_PATH = re.compile(r'/details/([A-Za-z0-9][A-Za-z0-9_.-]{0,127})/?\Z')
PUBLICATION_YEAR = re.compile(r'([1-9][0-9]{3})(?:[-/].*)?\Z')
LANGUAGES = {
    'en': 'English', 'eng': 'English', 'es': 'Spanish', 'spa': 'Spanish',
    'fr': 'French', 'fra': 'French', 'fre': 'French',
    'de': 'German', 'deu': 'German', 'ger': 'German',
    'it': 'Italian', 'ita': 'Italian', 'pt': 'Portuguese', 'por': 'Portuguese',
    'ja': 'Japanese', 'jpn': 'Japanese', 'ko': 'Korean', 'kor': 'Korean',
    'zh': 'Chinese', 'zho': 'Chinese', 'chi': 'Chinese',
    'nl': 'Dutch', 'nld': 'Dutch', 'dut': 'Dutch',
    'ru': 'Russian', 'rus': 'Russian', 'pl': 'Polish', 'pol': 'Polish',
    'sv': 'Swedish', 'swe': 'Swedish', 'da': 'Danish', 'dan': 'Danish',
    'fi': 'Finnish', 'fin': 'Finnish', 'no': 'Norwegian', 'nor': 'Norwegian',
    'tr': 'Turkish', 'tur': 'Turkish', 'ar': 'Arabic', 'ara': 'Arabic',
    'hi': 'Hindi', 'hin': 'Hindi', 'el': 'Greek', 'ell': 'Greek', 'gre': 'Greek',
    'cs': 'Czech', 'ces': 'Czech', 'cze': 'Czech',
}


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


def item_key(url):
    """Match the same Archive item, not a subpage, query, or lookalike host."""
    if not isinstance(url, str):
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if (parsed.scheme not in ('http', 'https') or
            parsed.netloc.lower() not in ('archive.org', 'www.archive.org') or parsed.query):
        return None
    match = ITEM_PATH.fullmatch(parsed.path)
    return match[1] if match else None


def language_names(value):
    values = value if isinstance(value,list) else [value]
    names = []
    for entry in values[:12]:
        if not isinstance(entry,str):
            continue
        label = ' '.join(entry.split())
        code = label.casefold()
        if code in ('und','unknown','mul','multiple languages','zxx','none','n/a'):
            continue
        name = LANGUAGES.get(code)
        if name is None and 4 <= len(label) <= 36 and re.fullmatch(r'[^\W\d_]+(?:[ -][^\W\d_]+)*', label):
            name = label.capitalize() if label.islower() else label
        if name and all(name.casefold() != old.casefold() for old in names):
            names.append(name)
        if len(names) == 3:
            break
    return names


def known_year(item):
    for value in (item.get('year'),item.get('date')):
        candidates=value if isinstance(value,list) else [value]
        for candidate in candidates[:8]:
            match=PUBLICATION_YEAR.fullmatch(str(candidate)[:60])
            if match:
                return match[1]
    return ''


def search(value, page, get=requests.get):
    query = archive_query(value)
    params = {'q': query, 'fl[]': ['identifier','title','date','year','language','mediatype'],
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
        items.append(dict(title=title[:240] if isinstance(title,str) and title.strip() else key,
                          year=known_year(item),
                          languages=language_names(item.get('language')),
                          kind='Collection' if item.get('mediatype')=='collection' else 'Archive listing',
                          url='https://archive.org/details/'+key))
    return dict(items=items, total=total, page=page, more=page<MAX_PAGE and page*LIMIT<total)
