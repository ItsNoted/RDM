"""Stable in-app bell snapshots for real Source Catalog listings."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256


def payload(magazine, comics=(), *, now=None):
    now = now if now is not None else datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)
    ids, recent = set(), set()
    for rows, prefix in ((magazine, ''), (comics, 'comic:')):
        for key, stamp in rows:
            if not isinstance(key, str) or not key or len(key) > 4096:
                continue
            ident = sha256((prefix + key).encode()).hexdigest()[:24]
            ids.add(ident)
            if not isinstance(stamp, str) or len(stamp) != 20 or not stamp.endswith('Z'):
                continue
            try:
                added = datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if cutoff <= added <= now:
                recent.add(ident)
    return {'catalog_source_ids': sorted(ids), 'catalog_recent_ids': sorted(recent)}
