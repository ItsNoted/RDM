"""Render first-page catalog previews without importing or saving issue PDFs."""
from hashlib import sha256
from pathlib import Path
import math
import os
import tempfile
import threading
import time

import fitz

MAX_PDF = 40 * 1024 * 1024
SIDE = 256


def render_first_page(data):
    with fitz.open(stream=data, filetype='pdf') as doc:
        if doc.needs_pass or not len(doc):
            raise ValueError('No readable first page')
        page = doc[0]
        length = max(page.rect.width, page.rect.height)
        if not math.isfinite(length) or length <= 0:
            raise ValueError('Invalid PDF page size')
        scale = SIDE / length
        return page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes('png')


class CatalogPreviews:
    def __init__(self, cache, fetch, render):
        self.cache = Path(cache)
        self.fetch = fetch
        self.render = render
        self.slots = threading.BoundedSemaphore(2)
        self.lock = threading.Lock()
        self.active = {}
        self.failures = {}

    def _read(self, url):
        end = time.monotonic() + 18
        with self.fetch(url, timeout=(4, 6)) as response:
            length = response.headers.get('Content-Length', '')
            if length.isdigit() and int(length) > MAX_PDF:
                raise ValueError('Preview PDF exceeds size limit')
            data = bytearray()
            for chunk in response.iter_content(65536):
                if time.monotonic() > end or len(data) + len(chunk) > MAX_PDF:
                    raise ValueError('Preview PDF exceeded transfer limit')
                data.extend(chunk)
            if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-8192:]:
                raise ValueError('Not a complete PDF')
        return bytes(data)

    def get(self, key, urls):
        if not urls:
            return None
        token = sha256('\n'.join((key,*urls)).encode()).hexdigest()[:24]
        result = self.cache / (token + '.png')
        if result.is_file():
            return result
        with self.lock:
            if self.failures.get(token,0) > time.monotonic():
                return None
            current = self.active.get(token)
            owner = current is None
            if owner:
                current = self.active[token] = threading.Event()
        if not owner:
            current.wait(22)
            return result if result.is_file() else None
        try:
            if not self.slots.acquire(timeout=12):
                return None
            try:
                for url in urls[:2]:
                    tmp = None
                    try:
                        png = self.render(self._read(url))
                        self.cache.mkdir(parents=True,exist_ok=True)
                        with tempfile.NamedTemporaryFile(dir=self.cache,delete=False) as f:
                            tmp = Path(f.name)
                            f.write(png)
                        os.replace(tmp,result)
                        return result
                    except Exception:
                        if tmp is not None:
                            tmp.unlink(missing_ok=True)
                with self.lock:
                    self.failures = {k:v for k,v in self.failures.items() if v>time.monotonic()}
                    self.failures[token] = time.monotonic() + 600
            finally:
                self.slots.release()
            return None
        finally:
            with self.lock:
                self.active.pop(token,None)
                current.set()
