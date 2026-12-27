"""Small read-only snapshot of work already tracked by the workspace."""
from collections import deque
import threading
import time

LIMIT = 12
FAILURES = 5
ALERT_LIMIT = 24
CLEARED_ERRORS = 'workspace_errors_cleared_at'
RECENT_SECONDS = 24 * 3600
DOWNLOADS = '/downloads'
SOURCES = '/admin/sources'
CATALOG = '/admin/sources/catalog'
IMPORT = '/library/import'


class TransferRates:
    """Rate from recent file-body chunks only, measured on a monotonic clock."""
    WINDOW = 3.0
    BUCKET = 0.25

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.streams = {}

    def measure(self, chunks, active=lambda: True):
        token = object()
        started = self.clock()
        with self.lock:
            samples = deque()
            self.streams[token] = (started, active, samples)
        try:
            for chunk in chunks:
                if chunk:
                    with self.lock:
                        now = self.clock()
                        self.prune(samples, now)
                        if samples and now - samples[-1][0] < self.BUCKET:
                            start, _, size = samples.pop()
                            samples.append((start, now, size + len(chunk)))
                        else:
                            samples.append((now, now, len(chunk)))
                yield chunk
        finally:
            with self.lock:
                self.streams.pop(token, None)

    def prune(self, samples, now):
        while samples and now - samples[0][1] >= self.WINDOW:
            samples.popleft()

    def total(self):
        with self.lock:
            now = self.clock()
            total = 0.0
            for started, active, samples in self.streams.values():
                self.prune(samples, now)
                if samples and active():
                    elapsed = max(self.BUCKET, min(self.WINDOW, now - started))
                    total += sum(entry[2] for entry in samples) / elapsed
            return int(total)


transfer_rates = TransferRates()


def row(kind, title, detail, href, *, done=0, total=0, unit='', retry=False):
    return dict(kind=kind, title=str(title or '')[:160], detail=detail, href=href,
                done=max(0, min(int(done), int(total))), total=max(0, int(total)),
                unit=unit, retry=bool(retry))


class Imports:
    """Snapshot active operations only, independent of the optional preview poll key."""
    def __init__(self):
        self.lock = threading.Lock()
        self.items = {}
        self.failures = []

    def begin(self):
        token = object()
        self.update(token, stage='opening')
        return token

    def update(self, token, **fields):
        with self.lock:
            self.items[token] = {**self.items.get(token, {}), **fields}

    def end(self, token, *, failed=False):
        with self.lock:
            state = self.items.pop(token, {})
            if failed:
                self.failures = [(time.time(), row('Import', state.get('title') or 'Library import',
                                   'Could not finish the import.', IMPORT)), *self.failures[:FAILURES - 1]]

    def read(self):
        with self.lock:
            items = list(self.items.values())
            failures = list(self.failures)
        result = []
        for x in items:
            stage = x.get('stage')
            detail = {'upload':'Receiving file', 'opening':'Opening file', 'checking':'Checking PDFs',
                      'reviewing':'Preparing review', 'saving':'Saving issues'}.get(stage, 'Importing')
            if stage == 'upload':
                done, total, unit = x.get('bytes_done', 0), x.get('bytes_total', 0), 'bytes'
            else:
                done, total, unit = x.get('completed', 0), x.get('total', 0), 'issues'
            result.append(row('Import', x.get('title') or 'Library import', detail, IMPORT,
                              done=done, total=total, unit=unit))
        return result, failures


def snapshot(sql, tracker, *, paused, daily_running, imports, feeds, comic_signals, details=False, legacy_failures=True):
    counts = dict(running=0, waiting=0)
    running, waiting, failures = [], [], []
    cutoff = time.time() - RECENT_SECONDS

    def add(state, count, rows=()):
        counts[state] += count
        (running if state == 'running' else waiting).extend(rows)

    def source_rows(state):
        return sql('SELECT name FROM sources WHERE status=? ORDER BY id DESC LIMIT ?', (state, LIMIT)) if details else []

    source_counts = {r['status']: r['n'] for r in sql(
        """SELECT status,count(*) AS n FROM sources WHERE status IN ('Scanning','Queued') GROUP BY status""")}
    active_scan = source_counts.get('Scanning', 0)
    add('running', active_scan or int(daily_running), [
        row('Scan', r['name'], 'Scanning source', SOURCES)
        for r in source_rows('Scanning')] or ([row('Scan', 'Scheduled source scan',
        'Checking eligible sources', SOURCES)] if daily_running and details else []))
    add('waiting', source_counts.get('Queued', 0), [
        row('Scan', r['name'], 'Waiting to scan', SOURCES) for r in source_rows('Queued')])

    if details and legacy_failures:
        failures.extend((r['stamp'], row('Scan', r['name'], 'Could not complete the source scan.', SOURCES))
                        for r in sql("""SELECT name,unixepoch(last_scan) AS stamp FROM sources
                            WHERE status LIKE 'Error:%' AND last_scan >= datetime(?,'unixepoch')
                            ORDER BY last_scan DESC,id DESC LIMIT ?""", (cutoff, FAILURES)))

    for kind, select, active, recent, unit in (
        ('Magazine download', sql,
         "history_hidden=0 AND j.status IN ('queued','downloading','processing')",
         "history_hidden=0 AND j.status='failed' AND j.created >= datetime(?,'unixepoch')", 'bytes'),
        ('Comic download', None,
         "hidden=0 AND j.status IN ('queued','downloading','paused')",
         "hidden=0 AND j.status='failed' AND j.created >= ?", 'pages'),
    ):
        magazine = select is not None
        if not magazine and tracker is None:
            continue
        if not magazine:
            def select(query, params=()):
                with tracker.db() as db:
                    return db.execute(query, params).fetchall()
        by_status = {r['status']:r['n'] for r in select(
            f'SELECT status,count(*) AS n FROM jobs j WHERE {active} GROUP BY status')}
        for state, values in (('running', ("j.status IN ('downloading','processing')", ('downloading','processing'))),
                              ('waiting', ("j.status IN ('queued','paused')", ('queued','paused')))):
            condition, statuses = values
            n = sum(by_status.get(s, 0) for s in statuses)
            rows = []
            if details and n:
                columns = 'i.publication,i.title,j.received AS done' if magazine else 'j.title,j.pages AS done'
                join = ' JOIN issues i ON i.id=j.issue_id' if magazine else ''
                for r in select(f"""SELECT {columns},j.status,j.total,j.retry_state FROM jobs j{join}
                                    WHERE {active} AND {condition} ORDER BY j.id LIMIT ?""", (LIMIT,)):
                    title = ' · '.join(filter(None,(r['publication'],r['title']))) if magazine else r['title']
                    detail = ('Queue paused' if paused or r['status']=='paused' else 'Waiting to download') if state=='waiting' else (
                              'Processing downloaded PDF' if r['status']=='processing' else 'Downloading')
                    rows.append(row(kind,title,detail,DOWNLOADS,done=r['done'],total=r['total'],
                                    unit=unit,retry=r['retry_state']==2))
            add(state,n,rows)
        if details and legacy_failures:
            columns = 'i.publication,i.title,unixepoch(j.created) AS stamp' if magazine else 'j.title,j.created AS stamp'
            join = ' JOIN issues i ON i.id=j.issue_id' if magazine else ''
            for r in select(f"""SELECT {columns} FROM jobs j{join} WHERE {recent}
                                ORDER BY j.created DESC,j.id DESC LIMIT ?""",(cutoff,FAILURES)):
                title = ' · '.join(filter(None,(r['publication'],r['title']))) if magazine else r['title']
                failures.append((r['stamp'],row(kind,title,'Download failed.',DOWNLOADS)))

    import_rows, import_failures = imports.read()
    add('running', len(import_rows), import_rows)
    if legacy_failures:
        failures.extend(import_failures)
    active_feeds = False
    for feed in feeds:
        is_refreshing, failed_at = feed.activity()
        active_feeds |= is_refreshing
        if details and legacy_failures and failed_at and failed_at >= cutoff:
            failures.append((failed_at,row('Catalog refresh','Magazine source catalog',
                                           'Could not check for updates. The last good catalog was kept.',CATALOG)))
    comic_scan, comic_refresh, comic_failed_at = comic_signals()
    if comic_scan:
        add('running',1,[row('Scan','Pepper & Carrot','Checking the publisher’s issue index','/admin/sources/comics')])
    if comic_failed_at and details and legacy_failures:
        failures.append((comic_failed_at,row('Scan','Pepper & Carrot','Could not complete the comic scan.','/admin/sources/comics')))
    if active_feeds:
        add('running',1,[row('Catalog refresh','Magazine source catalog','Checking for updates',CATALOG)])
    if comic_refresh:
        add('running',1,[row('Catalog refresh','Comic source catalog','Checking for updates',CATALOG+'/comics')])
    result = dict(counts=counts)
    if details:
        # Round-robin source kinds so a batch of scans or magazines cannot hide every other kind.
        def bounded(rows):
            groups = {}
            for item in rows:
                groups.setdefault(item['kind'], []).append(item)
            buckets = list(groups.values())
            return [entries[i] for i in range(LIMIT) for entries in buckets if i < len(entries)][:LIMIT]
        dedup = {}
        for stamp,item in sorted(failures,key=lambda x:x[0],reverse=True):
            if stamp >= cutoff:
                dedup.setdefault((item['kind'],item['title']),item)
        result.update(running=bounded(running),waiting=bounded(waiting),
                      download_bytes_per_second=transfer_rates.total())
        if legacy_failures:
            result['failures']=list(dedup.values())[:FAILURES]
    return result

def alerts(sql, tracker, imports, feeds, comic_signals, *, details=False):
    """Recent error notices, independently dismissible without changing history."""
    setting=sql('SELECT value FROM settings WHERE key=?',(CLEARED_ERRORS,),True)
    now=time.time()
    cleared=float(setting['value']) if setting else 0
    since=max(now-RECENT_SECONDS, min(cleared, now))
    items=[]
    count=0

    def comic_sql(query, params=(), one=False):
        with tracker.db() as db:
            values=db.execute(query,params)
            return values.fetchone() if one else values.fetchall()

    def collect(select, source, predicate, stamp, columns, make_row):
        nonlocal count
        where=f'{predicate} AND {stamp}>?'
        count+=select(f'SELECT count(*) AS n FROM {source} WHERE {where}',(since,),True)['n']
        if details:
            for r in select(f"""SELECT {columns},{stamp} AS stamp FROM {source} WHERE {where}
                                ORDER BY stamp DESC LIMIT ?""",(since,ALERT_LIMIT)):
                items.append((r['stamp'],make_row(r)))

    collect(sql,'sources',"status LIKE 'Error:%'",
            '(julianday(last_scan)-2440587.5)*86400.0','name',
            lambda r: row('Scan',r['name'],'Could not complete the source scan.',SOURCES))
    collect(sql,'jobs j JOIN issues i ON i.id=j.issue_id',"j.history_hidden=0 AND j.status='failed'",
            'coalesce(j.failed_at,unixepoch(j.created))','i.publication,i.title',
            lambda r: row('Magazine download',' · '.join(filter(None,(r['publication'],r['title']))),
                          'Download failed.',DOWNLOADS))
    if tracker is not None:
        collect(comic_sql,'jobs',"hidden=0 AND status='failed'",'coalesce(failed_at,created)','title',
            lambda r: row('Comic download',r['title'],'Download failed.',DOWNLOADS))
    _, failures=imports.read()
    for feed in feeds:
        _, stamp=feed.activity()
        if stamp:
            failures.append((stamp,row('Catalog refresh','Magazine source catalog',
                                 'Could not check for updates. The last good catalog was kept.',CATALOG)))
    _, _, comic_failed=comic_signals()
    if comic_failed:
        failures.append((comic_failed,row('Scan','Pepper & Carrot','Could not complete the comic scan.',
                                         '/admin/sources/comics')))
    for stamp,msg in failures:
        if stamp > since:
            count+=1
            if details:
                items.append((stamp,msg))
    result=dict(count=count)
    if details:
        result['rows']=[{**item,'at':stamp} for stamp,item in sorted(items,key=lambda x:x[0],reverse=True)[:ALERT_LIMIT]]
    return result
