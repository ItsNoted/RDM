from pathlib import Path
from threading import Barrier, Event, Lock
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

import fitz

from test_mdm import m, signed_in


def eventually(check, timeout=6):
    deadline = monotonic() + timeout
    while not check():
        if monotonic() >= deadline:
            raise AssertionError("Download state did not settle")
        sleep(.01)


class ParallelDownloads(TestCase):
    def setUp(self):
        self.context = signed_in()
        self.client = self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.addCleanup(self.client.post, "/api/jobs/queue-pause", json={"paused": False})
        self.addCleanup(self.client.put, "/api/jobs/parallelism", json={"limit": 1})

    @staticmethod
    def status(jid):
        return m.sql("SELECT status FROM jobs WHERE id=?", (jid,), True)["status"]

    def test_three_slots_pause_limit_reduction_and_pending_cancel(self):
        self.assertEqual(self.client.get("/api/state").json()["download_parallelism"], 1)
        for bad in (0, 4, 3.0, "3", True):
            self.assertEqual(self.client.put("/api/jobs/parallelism", json={"limit": bad}).status_code, 422)
        self.assertEqual(self.client.put("/api/jobs/parallelism", json={"limit": 3}).json(), {"limit": 3})
        self.assertEqual(self.client.post("/api/jobs/queue-pause", json={"paused": True}).json(), {"paused": True})
        issues = [m.issue(None, "Parallel limit fixture", f"Issue {n}", "2026",
                          f"https://example.com/parallel-limit-{n}.pdf") for n in range(5)]
        gates = {iid: Event() for iid in issues}
        started = set()
        gate = Lock()

        def fake(jid, iid, dest, event):
            m.update_job(jid, status="downloading")
            with gate:
                started.add(iid)
            if not gates[iid].wait(10):
                raise AssertionError("synthetic download did not receive release")
            m.update_job(jid, status="cancelled" if event.is_set() else "complete")

        with patch.object(m, "download", fake):
            jobs = [self.client.post(f"/api/download/{iid}").json()["id"] for iid in issues]
            try:
                self.assertTrue(all(self.status(jid) == "queued" for jid in jobs))
                self.assertFalse(started)
                self.assertEqual(self.client.post(f"/api/jobs/{jobs[4]}/cancel").status_code, 200)
                self.assertEqual(self.status(jobs[4]), "cancelled")
                self.assertEqual(self.client.post(f"/api/download/{issues[0]}").status_code, 409)
                self.client.post("/api/jobs/queue-pause", json={"paused": False})
                eventually(lambda: all(self.status(jid) == "downloading" for jid in jobs[:3]))
                self.assertEqual(self.status(jobs[3]), "queued")
                self.assertEqual(self.client.put("/api/jobs/parallelism", json={"limit": 1}).json(), {"limit": 1})
                self.assertEqual(m.sql("SELECT value FROM settings WHERE key='download_parallelism'", one=True)["value"], "1")
                for n in range(2):
                    gates[issues[n]].set()
                    eventually(lambda: self.status(jobs[n]) == "complete")
                    self.assertEqual(self.status(jobs[3]), "queued")
                self.assertEqual(self.status(jobs[2]), "downloading")
                gates[issues[2]].set()
                eventually(lambda: self.status(jobs[3]) == "downloading")
                with gate:
                    self.assertEqual(started, set(issues[:4]))
            finally:
                for e in gates.values():
                    e.set()
                self.client.post("/api/jobs/queue-pause", json={"paused": False})
                eventually(lambda: all(jid not in m.cancels for jid in jobs))

    def test_paused_queue_survives_restart_and_resumes_in_order(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as d, patch.object(m, "DB", Path(d)/"paused.db"), \
                patch.object(m, "cancels", {}), patch.object(m, "pending_downloads", {}), \
                patch.object(m, "running_downloads", set()), patch.object(m, "queue_paused", True), \
                patch.object(m, "download_parallelism", 1), patch.object(m.pool, "submit") as submit:
            m.init()
            m.sql("INSERT INTO settings(key,value) VALUES('download_paused','1')")
            ids=[m.issue(None,"Restart fixture",f"Issue {n}","2026",
                         f"https://example.com/restart-{n}.pdf") for n in range(3)]
            queued=[m.sql("INSERT INTO jobs(issue_id,status,destination) VALUES(?,?,?)",
                          (iid,"queued",d)) for iid in ids[:2]]
            running=m.sql("INSERT INTO jobs(issue_id,status,destination) VALUES(?,?,?)",
                          (ids[2],"downloading",d))
            m.init()
            self.assertEqual([self.status(x) for x in queued],["queued","queued"])
            self.assertEqual(self.status(running),"interrupted")
            m.restore_paused_downloads()
            m.restore_paused_downloads()
            self.assertEqual(list(m.pending_downloads),queued)
            submit.assert_not_called()
            m.set_queue_paused(m.QueuePauseIn(paused=False))
            self.assertEqual(submit.call_args.args[1],queued[0])
            self.assertEqual(list(m.pending_downloads),queued[1:])

    def test_parallel_transfers_keep_distinct_files_with_same_display_name(self):
        self.client.put("/api/jobs/parallelism", json={"limit": 2})
        barrier = Barrier(2, timeout=5)
        uri = [f"https://example.com/parallel-copy-{n}.pdf" for n in range(2)]
        blobs = {}
        for n, url in enumerate(uri):
            with fitz.open() as doc:
                doc.new_page().insert_text((60, 60), f"Synthetic PDF copy {n}")
                blobs[url] = doc.tobytes()
        issues = [m.issue(None, "Parallel path fixture", "Issue 1", "2026", url) for url in uri]

        class Response:
            def __init__(self, blob):
                self.blob = blob
                self.headers = {"Content-Type": "application/pdf", "Content-Length": str(len(blob))}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def iter_content(self, *args):
                barrier.wait()  # Neither stream can proceed until both started.
                yield self.blob

        with patch.object(m, "fetch", side_effect=lambda url: Response(blobs[url])):
            jobs = [self.client.post(f"/api/download/{iid}").json()["id"] for iid in issues]
            eventually(lambda: all(jid not in m.cancels for jid in jobs))
        for jid in jobs:
            self.assertEqual(self.status(jid), "complete")
        paths = [Path(m.sql("SELECT local_path FROM issues WHERE id=?", (iid,), True)["local_path"]) for iid in issues]
        self.assertNotEqual(paths[0], paths[1])
        self.assertEqual([p.read_bytes() for p in paths], [blobs[url] for url in uri])
        self.assertFalse(list(paths[0].parent.glob("*.part")))
