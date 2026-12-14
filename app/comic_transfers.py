"""Persist and run the preview's comic transfers without mixing their files with PDF jobs."""
from queue import SimpleQueue
from contextlib import contextmanager
import sqlite3
import threading
import time
from fastapi import HTTPException


class Transfers:
    def __init__(self, path, paused, auto_clear):
        self.path = path
        self.paused = paused
        self.auto_clear = auto_clear
        self.lock = threading.Lock()
        self.pending = SimpleQueue()
        self.labels = lambda: {}
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                       id INTEGER PRIMARY KEY, number INTEGER NOT NULL, title TEXT NOT NULL,
                       status TEXT NOT NULL, pages INTEGER NOT NULL, total INTEGER NOT NULL,
                       error TEXT NOT NULL DEFAULT '', created REAL, hidden INTEGER NOT NULL DEFAULT 0)""")
            db.execute("UPDATE jobs SET status='interrupted',error='The server restarted.' WHERE status IN ('queued','downloading')")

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
            jid = db.execute("INSERT INTO jobs(number,title,status,pages,total,created) VALUES(?,?,'queued',0,?,?)",
                             (number,title,total,time.time())).lastrowid
        self.pending.put((jid,total,run))
        return {"id": jid}

    def _run(self, jid, total, run):
        while self.paused():
            time.sleep(.6)
        with self.db() as db:
            db.execute("UPDATE jobs SET status='downloading' WHERE id=?", (jid,))
        def progress(pages):
            with self.db() as db:
                db.execute("UPDATE jobs SET pages=max(pages,?) WHERE id=?", (max(0,min(total,int(pages))),jid))
        try:
            run(progress)
        except Exception as err:
            error = err.detail if isinstance(err,HTTPException) and isinstance(err.detail,str) else "Could not download the complete comic."
            with self.db() as db:
                db.execute("UPDATE jobs SET status='failed',error=? WHERE id=?", (error[:300],jid))
        else:
            with self.db() as db:
                db.execute("UPDATE jobs SET status='complete',pages=total,hidden=? WHERE id=?", (int(self.auto_clear()),jid))

    def record_existing(self, number, title, total, mtime):
        with self.lock, self.db() as db:
            if not db.execute("SELECT 1 FROM jobs WHERE number=?", (number,)).fetchone():
                db.execute("INSERT INTO jobs(number,title,status,pages,total,created,hidden) VALUES(?,?,'complete',?,?,?,?)",
                           (number,title,total,total,mtime,int(self.auto_clear())))

    def listing(self):
        with self.db() as db:
            jobs=[dict(row) for row in db.execute("SELECT id,number,title,status,pages,total,error,created FROM jobs WHERE hidden=0 ORDER BY id DESC")]
        labels=self.labels() if any(job['number']>=10000 for job in jobs) else {}
        return [dict(job,**labels.get(job['number'],{})) for job in jobs]

    def clear(self, kind):
        statuses = {"completed": ("complete","complete"), "failed": ("failed","interrupted")}
        if kind not in statuses:
            raise HTTPException(404)
        with self.db() as db:
            return {"cleared": db.execute("UPDATE jobs SET hidden=1 WHERE hidden=0 AND status IN (?,?)", statuses[kind]).rowcount}


def register(app, data, paused=lambda:False, auto_clear=lambda:False):
    tracker=Transfers(data/"comic-transfers.sqlite3",paused,auto_clear)
    app.get("/api/comics/transfers")(tracker.listing)
    app.post("/api/comics/transfers/clear/{kind}")(tracker.clear)
    return tracker
