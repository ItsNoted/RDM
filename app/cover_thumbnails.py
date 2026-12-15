"""Bounded display derivatives of existing local covers; never fetch remote URLs."""
import tempfile
from pathlib import Path
from threading import BoundedSemaphore, Lock

from PIL import Image, ImageOps

WIDTHS = (192, 384)
MAX_SOURCE_PIXELS = 24_000_000
MAX_CACHE_BYTES = 96 * 1024 * 1024
MAX_ENTRIES = 1500


class CoverThumbnails:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.work = BoundedSemaphore(3)
        self.stripes = tuple(Lock() for _ in range(24))
        self.cache = Lock()
        self.inventory = None
        self.bytes = 0

    def _save(self, thumb, key):
        with self.cache:
            if self.inventory is None:
                self.directory.mkdir(exist_ok=True)
                self.inventory = {}
                for p in self.directory.glob('*.webp'):
                    info = p.stat()
                    self.inventory[p] = (info.st_mtime_ns, info.st_size)
                self.bytes = sum(v[1] for v in self.inventory.values())
            info = thumb.stat()
            old = self.inventory.get(key, (0, 0))
            if self.bytes - old[1] + info.st_size > MAX_CACHE_BYTES or len(self.inventory) >= MAX_ENTRIES:
                for victim in sorted(self.inventory, key=lambda p: self.inventory[p][0]):
                    if victim == key:
                        continue
                    size = self.inventory.pop(victim)[1]
                    victim.unlink(missing_ok=True)
                    self.bytes -= size
                    if (self.bytes - old[1] + info.st_size <= MAX_CACHE_BYTES
                            and len(self.inventory) < MAX_ENTRIES):
                        break
            # Return uncached bytes instead of ever exceeding the bound.
            if info.st_size > MAX_CACHE_BYTES:
                return
            thumb.replace(key)
            self.inventory[key] = (info.st_mtime_ns, info.st_size)
            self.bytes += info.st_size - old[1]

    def variant(self, source, iid, width):
        """Return (bytes, ETag), or None when the original should be served."""
        if width not in WIDTHS:
            return None
        try:
            stamp = source.stat()
            version = f'{iid}-{width}-{stamp.st_mtime_ns}-{stamp.st_size}'
            key = self.directory / (version + '.webp')
            with self.stripes[iid % len(self.stripes)]:
                try:
                    return key.read_bytes(), version
                except FileNotFoundError:
                    pass
                with self.work, Image.open(source) as opened:
                    if opened.width * opened.height > MAX_SOURCE_PIXELS:
                        return None
                    image = ImageOps.exif_transpose(opened)
                    if image.mode not in ('RGB', 'RGBA'):
                        image = image.convert('RGBA' if 'transparency' in image.info else 'RGB')
                    image.thumbnail((width, width * 2), Image.Resampling.LANCZOS)
                    with tempfile.NamedTemporaryFile(suffix='.tmp', dir=self.directory.parent, delete=False) as pending:
                        candidate = Path(pending.name)
                        try:
                            image.save(pending, 'WEBP', quality=82, method=3)
                            pending.flush()
                            contents = candidate.read_bytes()
                            # A running response holds bytes, not a path eviction may remove.
                            self._save(candidate, key)
                        finally:
                            candidate.unlink(missing_ok=True)
                    return contents, version
        except (ValueError, OSError, Image.DecompressionBombError):
            return None
