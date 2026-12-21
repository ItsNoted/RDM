"""Reuse the public RDM directory's cover assets without running its JavaScript."""
import json
import re
import threading
import time
import unicodedata

ORIGIN = 'https://itsnoted.github.io/RDM/'
URL = ORIGIN + 'cover-examples.js'
PREFIX = 'window.RDM_COVER_EXAMPLES='
MAX_BYTES = 128 * 1024
TTL = 300
RETRY = 30


def slug(title):
    plain = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', plain).strip('-')


def validate(body):
    if len(body) > MAX_BYTES:
        raise ValueError('Public catalog artwork index is too large')
    script = body.decode('utf-8').strip()
    if not script.startswith(PREFIX) or not script.endswith(';'):
        raise ValueError('Not a public catalog artwork index')
    records = json.loads(script[len(PREFIX):-1])
    if not isinstance(records, dict) or len(records) > 2500:
        raise ValueError('Invalid public catalog artwork index')
    covers = {}
    for key, row in records.items():
        if (not re.fullmatch(r'[a-z0-9-]{1,160}', key)
                or not isinstance(row, list) or len(row) != 2
                or not all(isinstance(v, str) for v in row)
                or not re.fullmatch(r'covers/' + re.escape(key) + r'\.webp\?v=[a-f0-9]{12}', row[0])
                or not row[1].strip() or len(row[1]) > 180
                or any(unicodedata.category(ch).startswith('C') or ch in '<>' for ch in row[1])):
            raise ValueError('Invalid public catalog artwork entry')
        covers[key] = (ORIGIN + row[0], row[1], ORIGIN + '?source=' + key)
    return covers


def for_title(covers, title):
    key = slug(title)
    if key in covers:
        return covers[key]
    # Directory identifiers use an ASCII apostrophe in some legacy entries.
    return covers.get(slug(title.replace('\u2019', "'")), ('', '', ''))


class Cache:
    def __init__(self, fetch, clock=time.monotonic):
        self.fetch, self.clock = fetch, clock
        self._lock = threading.Lock()
        self._state = (float('-inf'), {})

    def get(self):
        expires, cached = self._state
        if self.clock() < expires or not self._lock.acquire(blocking=False):
            return cached
        try:
            now = self.clock()
            expires, cached = self._state
            if now < expires:
                return cached
            try:
                with self.fetch(URL, timeout=(2, 2), no_redirects=True) as response:
                    if response.status_code != 200 or response.url != URL:
                        raise ValueError('Unexpected public catalog artwork response')
                    if int(response.headers.get('Content-Length', 0)) > MAX_BYTES:
                        raise ValueError('Public catalog artwork index is too large')
                    body = bytearray()
                    for chunk in response.iter_content(4096):
                        body.extend(chunk)
                        if len(body) > MAX_BYTES or self.clock() - now > 5:
                            raise ValueError('Public catalog artwork transfer exceeded limits')
                found = validate(body)
                if not found:
                    raise ValueError('Public catalog artwork index is empty')
            except (OSError, ValueError, TypeError, RecursionError):
                self._state = (self.clock() + RETRY, cached)
                return cached
            self._state = (self.clock() + TTL, found)
            return found
        finally:
            self._lock.release()
