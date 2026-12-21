"""Durable, sequential first scan for sources explicitly added by the owner."""
import logging
import threading
import time
import re
from urllib.parse import urlsplit

LOG = logging.getLogger(__name__)
PAUSE_BETWEEN_SCANS = 1.0
SKIP_KINDS = frozenset({'direct', 'pdfmagaz', 'freemagazinespdf', 'archive_metadata_only'})


class InitialScan:
    def __init__(self, sql, lock, scan, scheduled_scan_running):
        self.sql = sql
        self.lock = lock
        self.scan = scan
        self.scheduled_scan_running = scheduled_scan_running
        self.stop = threading.Event()
        self.changed = threading.Event()
        self.thread = None
        self.workers = []
        self.active = {}
        self.host_backoff = {}

    def start(self):
        if any(thread.is_alive() for thread in self.workers):
            return
        self.stop.clear()
        self.workers = [threading.Thread(target=self._loop, name=f'rdm-source-scan-{n}', daemon=True)
                        for n in (1, 2)]
        self.thread = self.workers[0]
        for thread in self.workers:
            thread.start()

    def notify(self):
        self.changed.set()

    def close(self):
        self.stop.set()
        self.changed.set()

    def run_next(self):
        with self.lock:
            if self.stop.is_set() or self.scheduled_scan_running():
                return False
            if any(not r['manual_scan_batch'] for r in self.active.values()):
                return False
            if any(r['id'] not in self.active for r in self.sql("SELECT id FROM sources WHERE status='Scanning' OR (status='Queued' AND initial_scan_pending=0)")):
                return False
            hosts = {r['host'] for r in self.active.values()}
            row = None
            for candidate in self.sql(
                "SELECT id,url,manual_scan_batch,scan_retry_count FROM sources WHERE initial_scan_pending=1 "
                "AND enabled=1 AND status='Queued' AND scan_retry_at<=? ORDER BY manual_scan_batch, id",
                (int(time.time()),),
            ):
                host = (urlsplit(candidate['url']).hostname or '').lower().removeprefix('www.')
                if self.host_backoff.get(host,0)>time.time() or (self.active and (not candidate['manual_scan_batch'] or host in hosts)):
                    continue
                row = candidate
                row['host'] = host
                break
            if not row:
                return False
            sid = row['id']
            self.sql("UPDATE sources SET status='Scanning' WHERE id=?", (sid,))
            self.active[sid] = row
        try:
            self.scan(sid)
        except Exception:
            LOG.exception('Source scan failed for %s', sid)
            self.sql("UPDATE sources SET status='Error: source scan failed; retry from Sources' WHERE id=?", (sid,))
        finally:
            with self.lock:
                try:
                    result = self.sql('SELECT status,enabled FROM sources WHERE id=?', (sid,), True)
                    if result and result['status'].startswith('Error:') and re.search(r'\b(?:429|too many requests)\b',result['status'],re.I):
                        self.host_backoff[row['host']] = time.time()+120
                    if (result and result['enabled'] and row['manual_scan_batch'] and not row['scan_retry_count']
                        and result['status'].startswith('Error:') and re.search(
                            r'\b(?:429|502|503|504|timed? out|timeout|too many requests)\b',result['status'],re.I)):
                        self.sql("UPDATE sources SET status='Queued',scan_retry_at=?,scan_retry_count=1 WHERE id=?",
                                 (int(time.time())+120,sid))
                    else:
                        self.sql('UPDATE sources SET initial_scan_pending=0,scan_retry_at=0 WHERE id=?', (sid,))
                finally:
                    self.active.pop(sid,None)
        return True

    def _loop(self):
        while not self.stop.is_set():
            try:
                if self.run_next():
                    if self.stop.wait(PAUSE_BETWEEN_SCANS):
                        return
                    continue
            except Exception:
                LOG.exception('Could not process initial scan queue')
            self.changed.wait(2)
            self.changed.clear()
