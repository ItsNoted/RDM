"""Persist and run the preview's comic transfers without mixing their files with PDF jobs."""
from queue import Empty, SimpleQueue
from contextlib import contextmanager
import sqlite3
import threading
import time
from fastapi import HTTPException


def transfer_chunks(progress, chunks):
    from workspace_activity import transfer_rates
    return transfer_rates.measure(chunks,getattr(progress,'transferring',lambda: False))


def checkpoint(progress):
    if hasattr(progress, 'checkpoint'):
        progress.checkpoint()


def publish(progress, temporary, destination):
    if hasattr(progress, 'publish'):
        progress.publish(temporary, destination)
    else:
        import os
        os.link(temporary, destination, follow_symlinks=False)


class PartialCleanupError(OSError):
    pass


def cleanup_partials(*paths):
    failure = None
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError as err:
            failure = err
    if failure:
        raise PartialCleanupError('Could not remove the incomplete download.') from failure


class Transfers:
    def __init__(self, path, paused, auto_clear, admission_lock=None):
        self.path = path
        self.paused = paused
        self.auto_clear = auto_clear
        self.lock = admission_lock or threading.RLock()
        self.resolve_run = None
        self.can_retry = lambda _number: True
        self.restored = False
        self.pending = SimpleQueue()
        self.gate = threading.Condition(self.lock)
        self.running = {}
        self.labels = lambda: {}
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                       id INTEGER PRIMARY KEY, number INTEGER NOT NULL, title TEXT NOT NULL,
                       status TEXT NOT NULL, pages INTEGER NOT NULL, total INTEGER NOT NULL,
                       error TEXT NOT NULL DEFAULT '', created REAL, hidden INTEGER NOT NULL DEFAULT 0)""")
            if 'retry_state' not in {r[1] for r in db.execute('PRAGMA table_info(jobs)')}:
                db.execute('ALTER TABLE jobs ADD COLUMN retry_state INTEGER NOT NULL DEFAULT 0')
            if 'failed_at' not in {r[1] for r in db.execute('PRAGMA table_info(jobs)')}:
                db.execute('ALTER TABLE jobs ADD COLUMN failed_at REAL')
            db.execute("CREATE INDEX IF NOT EXISTS idx_comic_jobs_work ON jobs(status,id) WHERE hidden=0 AND status IN ('queued','downloading','paused')")
            db.execute("CREATE INDEX IF NOT EXISTS idx_comic_jobs_recent_failed ON jobs(created DESC,id DESC) WHERE hidden=0 AND status='failed'")
            # The persisted pending queue survives a process restart.
            db.execute("""UPDATE jobs SET status='queued',pages=0,error=''
                          WHERE status IN ('downloading','paused')""")

        threading.Thread(target=self._worker,daemon=True,name="rdm-comic").start()

    def _worker(self):
        while True:
            job=self.pending.get()
            self._run(*job)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, number, title, total, run):
        if not 1 <= total <= 300:
            raise ValueError("Invalid page count")
        with self.lock, self.db() as db:
            old = db.execute("SELECT id FROM jobs WHERE number=? AND status IN ('queued','downloading')", (number,)).fetchone()
            if old:
                return {"id": old["id"]}
            if db.execute("SELECT count(*) FROM jobs WHERE status='queued'").fetchone()[0] >= 40:
                raise HTTPException(429, "The comic queue is full.")
            jid = db.execute("INSERT INTO jobs(number,title,status,pages,total,created,retry_state) VALUES(?,?,'queued',0,?,?,1)",
                             (number,title,total,time.time())).lastrowid
            self.pending.put((jid,total,run))
        return {"id": jid}

    def enqueue_batch(self, entries):
        """Queue a complete bounded title in one transaction and preserve worker order."""
        entries = list(entries)
        if any(not 1 <= total <= 300 for _, _, total, _, _ in entries):
            raise ValueError("Invalid page count")
        with self.lock:
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                active = {r[0] for r in db.execute(
                    "SELECT number FROM jobs WHERE status IN ('queued','downloading','paused')")}
                missing = []
                for number, title, total, run, saved in entries:
                    if number not in active and not saved():
                        missing.append((number, title, total, run))
                        active.add(number)
                # A verified title can contain up to 100 issues. Submit it atomically
                # or ask the user to wait for capacity instead of silently cutting it off.
                pending = db.execute("SELECT count(*) FROM jobs WHERE status='queued'").fetchone()[0]
                if missing and pending + len(missing) > 200:
                    raise HTTPException(429, "The comic queue is too full for this title. Try again when some downloads finish.")
                jobs = []
                for number, title, total, run in missing:
                    jid = db.execute(
                        "INSERT INTO jobs(number,title,status,pages,total,created,retry_state) VALUES(?,?,'queued',0,?,?,1)",
                        (number, title, total, time.time())).lastrowid
                    jobs.append((jid, total, run))
            for job in jobs:
                self.pending.put(job)
        return {"queued": len(jobs), "skipped": len(entries)-len(jobs),
                "numbers": [number for number, _, _, _ in missing]}

    def has_active(self):
        with self.db() as db:
            return db.execute("SELECT 1 FROM jobs WHERE status IN ('queued','downloading') LIMIT 1").fetchone() is not None

    def _put_retries(self, rows):
        for jid,number,total in rows:
            self.pending.put((jid,total,lambda progress,n=number:self.resolve_run(n,progress)))

    def restore_retries(self):
        with self.lock:
            if self.restored:
                return
            with self.db() as db:
                rows=db.execute("SELECT id,number,total FROM jobs WHERE status='queued' ORDER BY id").fetchall()
            self._put_retries(rows)
            self.restored=True

    def retry_failed(self,*,manual=False):
        with self.lock, self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute("""SELECT j.id,j.number,j.total FROM jobs j
                  WHERE j.status='failed' AND j.hidden=0 AND (? OR j.retry_state=1)
                  AND NOT EXISTS (SELECT 1 FROM jobs n WHERE n.number=j.number
                                  AND (n.id>j.id OR n.status IN ('queued','downloading')))
                  ORDER BY j.id""",(int(manual),)).fetchall()
            rows=[r for r in rows if not manual or self.can_retry(r[1])]
            db.executemany("UPDATE jobs SET status='queued',pages=0,error='',retry_state=2 WHERE id=?",
                           ((r[0],) for r in rows))
            self._put_retries(rows)
        return len(rows)

    def retry_interrupted(self):
        with self.lock, self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute("""SELECT j.id,j.number,j.total FROM jobs j
                  WHERE j.status='interrupted' AND j.hidden=0
                  AND NOT EXISTS (SELECT 1 FROM jobs n WHERE n.number=j.number
                                  AND (n.id>j.id OR n.status IN ('queued','downloading','paused')))
                  ORDER BY j.id""").fetchall()
            rows=[r for r in rows if self.can_retry(r[1])]
            db.executemany("UPDATE jobs SET status='queued',pages=0,error='' WHERE id=? AND status='interrupted'",
                           ((r[0],) for r in rows))
        self._put_retries(rows)
        return len(rows)

    def _cancel(self, db, jid):
        if jid in self.running:
            self.running[jid].set()
            return True
        db.execute("UPDATE jobs SET status='cancelled',error='',retry_state=0 WHERE id=?", (jid,))
        return False

    def cancel(self, jid):
        with self.gate, self.db() as db:
            active=db.execute("SELECT 1 FROM jobs WHERE id=? AND status IN ('queued','downloading','paused')", (jid,)).fetchone()
            if not active:
                raise HTTPException(409,'This download is no longer in the queue.')
            stopping=self._cancel(db,jid)
            self.gate.notify_all()
        return {'ok':True,'active_stopping':stopping,'cleanup_failed':False}

    def stop_and_clear(self):
        """Called under the shared admission lock; workers own their partial files."""
        with self.gate, self.db() as db:
            affected=[r[0] for r in db.execute(
                "SELECT id FROM jobs WHERE status IN ('queued','downloading','paused')")]
            db.execute("UPDATE jobs SET retry_state=0 WHERE status='failed' AND retry_state=1")
            active_stopping=0
            for jid in affected:
                active_stopping+=self._cancel(db,jid)
            while True:
                try:
                    self.pending.get_nowait()
                except Empty:
                    break
            self.gate.notify_all()
        return len(affected),active_stopping

    def _run(self, jid, total, run):
        event=threading.Event()
        with self.gate:
            while True:
                with self.db() as db:
                    state=db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
                    if not state or state['status']!='queued':
                        return
                    if not self.paused():
                        db.execute("UPDATE jobs SET status='downloading' WHERE id=?", (jid,))
                        self.running[jid]=event
                        break
                self.gate.wait(.6)

        def check():
            if event.is_set():
                raise InterruptedError()

        def progress(pages):
            check()
            with self.db() as db:
                db.execute("UPDATE jobs SET pages=max(pages,?) WHERE id=?", (max(0,min(total,int(pages))),jid))

        def complete():
            with self.db() as db:
                db.execute("UPDATE jobs SET status='complete',pages=total,hidden=? WHERE id=?", (int(self.auto_clear()),jid))

        def commit(temporary, destination):
            import os
            with self.gate:
                check()
                os.link(temporary,destination,follow_symlinks=False)
                try:
                    complete()
                except Exception:
                    destination.unlink(missing_ok=True)
                    raise
        progress.transferring=lambda: not event.is_set()
        progress.checkpoint=check
        progress.publish=commit
        error=''
        cleanup_error=''
        try:
            check()
            run(progress)
        except PartialCleanupError as err:
            cleanup_error=error=str(err)
        except Exception as err:
            error = err.detail if isinstance(err,HTTPException) and isinstance(err.detail,str) else "Could not download the complete comic."
        finally:
            with self.gate, self.db() as db:
                if event.is_set():
                    db.execute("UPDATE jobs SET status='cancelled',error=?,retry_state=0 WHERE id=? AND status!='complete'", (cleanup_error,jid))
                elif error:
                    db.execute("UPDATE jobs SET status='failed',error=?,failed_at=? WHERE id=? AND status!='complete'", (error[:300],time.time(),jid))
                else:
                    db.execute("UPDATE jobs SET status='complete',pages=total,hidden=? WHERE id=? AND status!='complete'", (int(self.auto_clear()),jid))
                self.running.pop(jid,None)

    def record_existing(self, number, title, total, mtime):
        with self.lock, self.db() as db:
            if not db.execute("SELECT 1 FROM jobs WHERE number=?", (number,)).fetchone():
                db.execute("INSERT INTO jobs(number,title,status,pages,total,created,hidden) VALUES(?,?,'complete',?,?,?,?)",
                           (number,title,total,total,mtime,int(self.auto_clear())))

    def listing(self):
        with self.db() as db:
            jobs=[dict(row) for row in db.execute("SELECT id,number,title,status,pages,total,error,created FROM jobs WHERE hidden=0 ORDER BY id DESC")]
        for job in jobs:
            event=self.running.get(job['id'])
            if job['status']=='downloading' and event is not None and event.is_set():
                job['stopping']=True
        labels=self.labels() if any(job['number']>=10000 for job in jobs) else {}
        return [dict(job,**labels.get(job['number'],{})) for job in jobs]

    def clear(self, kind):
        statuses = {"completed": ("complete","complete"), "failed": ("failed",),
                    "history": ("complete","cancelled","canceled")}
        if kind not in statuses:
            raise HTTPException(404)
        with self.db() as db:
            slots=','.join('?' for _ in statuses[kind])
            return {"cleared": db.execute(f"UPDATE jobs SET hidden=1 WHERE hidden=0 AND status IN ({slots})", statuses[kind]).rowcount}


def register(app, data, paused=lambda:False, auto_clear=lambda:False, admission_lock=None):
    tracker=Transfers(data/"comic-transfers.sqlite3",paused,auto_clear,admission_lock)
    app.get("/api/comics/transfers")(tracker.listing)
    app.post("/api/comics/transfers/clear/{kind}")(tracker.clear)
    return tracker
