"""Read the public Catalog title totals without sending local catalog data."""
import json
import threading
import time

URL = 'https://itsnoted.github.io/RDM/catalog-counts.json'
MAX_BYTES = 1024
TTL = 300
RETRY = 30


def validate(body):
    result = json.loads(body)
    fields = {'schema_version', 'magazines', 'comics', 'total'}
    if (not isinstance(result, dict) or set(result) != fields
            or any(type(result[k]) is not int or not 0 <= result[k] <= 1_000_000 for k in fields)
            or result['schema_version'] != 1
            or result['magazines'] + result['comics'] != result['total']):
        raise ValueError('Invalid public catalog counts')
    return result


class Cache:
    def __init__(self, fetch, clock=time.monotonic):
        self.fetch = fetch
        self.clock = clock
        self._lock = threading.Lock()
        self._state = (float('-inf'), None)

    def get(self):
        expires, cached = self._state
        if self.clock() < expires:
            return cached
        if not self._lock.acquire(blocking=False):
            return None  # Do not block another catalog request while it refreshes.
        try:
            now = self.clock()
            expires, cached = self._state
            if now < expires:
                return cached
            try:
                with self.fetch(URL, timeout=(2, 2), no_redirects=True) as response:
                    if response.status_code != 200 or response.url != URL:
                        raise ValueError('Unexpected public catalog counts response')
                    if int(response.headers.get('Content-Length', 0)) > MAX_BYTES:
                        raise ValueError('Public catalog counts response too large')
                    body = bytearray()
                    for chunk in response.iter_content(256):
                        body.extend(chunk)
                        if len(body) > MAX_BYTES or self.clock() - now > 5:
                            raise ValueError('Public catalog counts transfer exceeded limits')
                result = validate(body)
            except (OSError, ValueError, TypeError, RecursionError):
                self._state = (self.clock() + RETRY, None)
                return None
            self._state = (self.clock() + TTL, result)
            return result
        finally:
            self._lock.release()
