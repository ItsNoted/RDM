"""Opt-in auto-downloads for newly indexed publisher PDFs."""
import calendar
from collections import defaultdict
from datetime import date
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

DATE=re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")
VOLUME=re.compile(r"\b(?:vol(?:ume)?\.?|v)\s*(\d+)\b",re.I)
NUMBER=re.compile(r"\b(?:issue|no\.?|number)\s+#?(\d+)\b|#\s*(\d+)\b",re.I)

def migrate(conn):
    cols={r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    if 'origin' not in cols:
        # Existing versions never automatically downloaded issues.
        conn.execute("ALTER TABLE jobs ADD COLUMN origin TEXT NOT NULL DEFAULT 'manual'")
    if 'completed_at' not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN completed_at TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS auto_download_titles (
         publication_id INTEGER PRIMARY KEY REFERENCES publications(id),
         baseline_id INTEGER NOT NULL,
         enabled_on TEXT NOT NULL
    )""")

    # A blank singleton means OFF. Legacy per-title preferences are intentionally ignored.
    conn.execute("""CREATE TABLE IF NOT EXISTS auto_download_global (
         id INTEGER PRIMARY KEY CHECK(id=1),
         baseline_id INTEGER NOT NULL,
         enabled_on TEXT NOT NULL
    )""")

def bounds(text):
    m=DATE.fullmatch(text or '')
    if not m: return None
    try:
        y,mo,d=(int(n) if n else None for n in m.groups())
        if d:
            day=date(y,mo,d)
            return day,day
        if mo:
            return date(y,mo,1),date(y,mo,calendar.monthrange(y,mo)[1])
        return date(y,1,1),date(y,12,31)
    except (ValueError,TypeError):
        return None

def sequence(title):
    n=NUMBER.search(title or '')
    if not n:return None
    v=VOLUME.search(title or '')
    return (int(v[1]) if v else None,int(n[1] or n[2]))

def verified_pdf(row):
    u=urlsplit(row['url'])
    try: port=u.port
    except ValueError: return False
    return (row['free']==1 and not row['rights'] and not row['catalog_only'] and
            u.scheme=='https' and bool(u.hostname) and not u.username and
            not u.password and port in (None,443) and u.path.lower().endswith('.pdf'))

def compare(candidate, established):
    a,b=bounds(candidate['date']),bounds(established['date'])
    an,bn=sequence(candidate['title']),sequence(established['title'])
    if a and b:
        if a[0]>b[1]:return 1
        if a[1]<b[0]:return -1
    if an and bn and (an[0] is None)==(bn[0] is None):
        return (an>bn)-(an<bn)
    if a and b:return 0
    return None

def eligible_release(row, baseline, enabled_on):
    if not baseline:return False
    window=bounds(row['date'])
    # A month or year alone is not proof of order; compare() errs on the side of
    # leaving ambiguous matches for manual download. Clearly old dates never qualify.
    if window and window[1] < enabled_on:return False
    comparisons=[compare(row,r) for r in baseline]
    return any(x==1 for x in comparisons) and all(x in (None,1) for x in comparisons)

class AutoDownloads:
    def __init__(self, connect, db, lock, eligible_source_ids, reserve, launch, today=date.today):
        self.connect=connect
        self.db=db
        self.lock=lock
        self.eligible_source_ids=eligible_source_ids
        self.reserve=reserve
        self.launch=launch
        self.today=today

    def _eligible(self, conn):
        ids=set(self.eligible_source_ids())
        if not ids:return set()
        saved,published=set(),set()
        # Read saved files and publisher candidates together from one snapshot.
        rows=conn.execute("""SELECT publication_id,source_id,url,free,rights,catalog_only,local_path
                             FROM issues WHERE publication_id IS NOT NULL
                             AND (local_path<>'' OR (free=1 AND rights='' AND catalog_only=0))""")
        for row in rows:
            pid=row['publication_id']
            if row['local_path'] and pid not in saved and Path(row['local_path']).is_file():
                saved.add(pid)
            if row['source_id'] in ids and pid not in published and verified_pdf(row):
                published.add(pid)
        return saved & published

    def _configured(self,conn):
        enabled=conn.execute('SELECT 1 FROM auto_download_global WHERE id=1').fetchone() is not None
        eligible=sorted(self._eligible(conn))
        return {'enabled':enabled,'eligible_ids':eligible,'enabled_ids':eligible if enabled else []}

    def configuration(self):
        with self.connect(self.db) as conn:
            conn.row_factory=sqlite3.Row
            conn.execute('BEGIN')
            return self._configured(conn)

    def toggle_all(self,enabled):
        with self.lock, self.connect(self.db) as conn:
            conn.row_factory=sqlite3.Row
            conn.execute('BEGIN IMMEDIATE')
            if enabled:
                latest=conn.execute('SELECT coalesce(max(id),0) FROM issues').fetchone()[0]
                conn.execute('INSERT OR IGNORE INTO auto_download_global VALUES(1,?,?)',
                             (latest,self.today().isoformat()))
            else:
                conn.execute('DELETE FROM auto_download_global WHERE id=1')
            return self._configured(conn)

    def after_scan(self,sid,issue_ids):
        if not issue_ids:return 0
        with self.lock:
            with self.connect(self.db) as conn:
                jobs=self._reserve_batch(conn,sid,set(issue_ids))
            for job in jobs:
                self.launch(*job)
        return len(jobs)

    def _reserve_batch(self,conn,sid,wanted):
        conn.row_factory=sqlite3.Row
        conn.execute('BEGIN IMMEDIATE')
        if sid not in self.eligible_source_ids():return []
        setting=conn.execute('SELECT * FROM auto_download_global WHERE id=1').fetchone()
        if not setting:return []
        live_ids=self._eligible(conn)
        if not live_ids:return []
        eligible=defaultdict(list)
        for r in conn.execute('SELECT * FROM issues WHERE source_id=? AND id>?',(sid,setting['baseline_id'])):
            if r['publication_id'] in live_ids and r['id'] in wanted and not r['local_path'] and verified_pdf(r):
                eligible[r['publication_id']].append(r)
        jobs=[]
        for pid,rows in eligible.items():
            enabled_on=date.fromisoformat(setting['enabled_on'])
            first_new=min(row['id'] for row in rows)
            # Scope to exact title, including comparable rows indexed by another publisher source.
            # Compare against content known before this batch, not between simultaneous new releases.
            baseline=[r for r in conn.execute('SELECT * FROM issues WHERE publication_id=? AND id<? AND rights=\'\' AND catalog_only=0',(pid,first_new)) if verified_pdf(r)]
            seen=set()
            for row in sorted(rows,key=lambda r:(bounds(r['date']) or (date.min,date.min),(lambda s: (s[0] or 0,s[1]))(sequence(r['title']) or (None,0)),r['id']),reverse=True):
                key=(re.sub(r"\s+"," ",row["title"].strip()).casefold(),row["date"])
                if key in seen or not eligible_release(row,baseline,enabled_on):continue
                seen.add(key)
                if job:=self.reserve(conn,row):
                    jobs.append(job)
        return jobs
