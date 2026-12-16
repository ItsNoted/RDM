"""Durable, sequential first scan for sources explicitly added by the owner."""
import logging
import threading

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

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._loop, name='rdm-initial-source-scan', daemon=True)
        self.thread.start()

    def notify(self):
        self.changed.set()

    def close(self):
        self.stop.set()
        self.changed.set()

    def run_next(self):
        with self.lock:
            if self.stop.is_set() or self.scheduled_scan_running():
                return False
            if self.sql("SELECT 1 FROM sources WHERE status='Scanning' OR (status='Queued' AND initial_scan_pending=0) LIMIT 1", one=True):
                return False
            row = self.sql(
                "SELECT id FROM sources WHERE initial_scan_pending=1 AND enabled=1 AND status='Queued' ORDER BY id DESC LIMIT 1",
                one=True,
            )
            if not row:
                return False
            sid = row['id']
            self.sql("UPDATE sources SET status='Scanning' WHERE id=?", (sid,))
        try:
            self.scan(sid)
        except Exception:
            LOG.exception('Initial scan failed for source %s', sid)
            self.sql("UPDATE sources SET status='Error: initial scan failed; retry from Sources' WHERE id=?", (sid,))
        finally:
            with self.lock:
                self.sql('UPDATE sources SET initial_scan_pending=0 WHERE id=?', (sid,))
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
