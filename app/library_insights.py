"""Read-only snapshots for the Insights page."""
import os
from pathlib import Path

import comics
import storage_layout

_MAGAZINES = """
SELECT COUNT(DISTINCT publication_id) titles, COUNT(*) issues,
       COUNT(DISTINCT CASE WHEN COALESCE(local_path,'')<>'' THEN publication_id END) saved_titles,
       COUNT(CASE WHEN COALESCE(local_path,'')<>'' THEN 1 END) saved,
       COALESCE(SUM(CASE WHEN COALESCE(local_path,'')<>'' THEN size ELSE 0 END),0) bytes,
       COUNT(CASE WHEN COALESCE(rights,'')<>'' THEN 1 END) public_domain
FROM issues
"""


def comic_totals(data):
    root = Path(os.environ.get('RDM_COMICS_ROOT', data/'comics')).resolve()
    manifest = data/'comics-index.json'
    try:
        with manifest.open('rb') as stream:
            rows = comics.parse_feed(stream.read(512 * 1024 + 1))
    except FileNotFoundError:
        rows = []
    saved = size = 0
    for row in rows:
        try:
            path = storage_layout.ensure_within(root / comics.SERIES / comics.filename(row['number']), root)
            if not path.is_file():
                continue
            size += path.stat().st_size
        except (OSError, ValueError):
            continue
        saved += 1
    return dict(titles=int(bool(rows)), issues=len(rows), saved_titles=int(bool(saved)), saved=saved, bytes=size)


def register(app, data, sql):
    @app.get('/api/insights')
    def insights():
        return {
            'magazines': sql(_MAGAZINES, one=True),
            'comics': comic_totals(data),
            'source_issues': sql("""SELECT COUNT(*) issues,
                COUNT(CASE WHEN COALESCE(i.local_path,'')<>'' THEN 1 END) saved
                FROM issues i JOIN sources s ON s.id=i.source_id""", one=True),
            'sources': sql("SELECT COUNT(*) total, COALESCE(SUM(CASE WHEN enabled=1 THEN 1 ELSE 0 END),0) enabled FROM sources", one=True)
        }
