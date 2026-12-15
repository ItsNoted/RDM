"""Offline end-to-end checks for title-scoped, single-worker comic batches."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import comics
from comic_transfers import Transfers
from test_mdm import m

BASE = '/api/comics/series/'


class ComicDownloadAllTests(unittest.TestCase):
    def test_title_scope_newest_first_skip_saved_and_waiting(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            data.mkdir()
            root = Path(d) / 'comics'
            app = FastAPI()
            with patch.object(Transfers, '_worker', return_value=None), patch.dict(os.environ, {'RDM_COMICS_ROOT': str(root)}):
                saved_count = comics.register(app, data, lambda *a, **k: self.fail('Unexpected fetch'),
                                              paused=lambda: True, auto_clear=lambda: False)
            tracker = saved_count.retry_tracker
            try:
                with TestClient(app) as c:
                    entries = c.get('/api/comics').json()
                    title = next(s for s in entries['series_list'] if s['slug']=='amoeba-adventures')
                    self.assertEqual(title['count'], 38)
                    self.assertTrue(title['added'])
                    s = max(title['issues'], key=lambda i:i['issue_number'])
                    local = root / ('Amoeba Adventures ('+str(title['run_year'])+')') / s['filename']
                    local.parent.mkdir(parents=True,exist_ok=True)
                    local.write_bytes(b'untouched fixture PDF')
                    t = next(i for i in title['issues'] if i['issue_number']==37)
                    c.post(f"/api/comics/issues/{t['number']}/save").raise_for_status()
                    result = c.post(BASE+title['slug']+'/download-all').json()
                    expected = [i['number'] for i in sorted(title['issues'], key=lambda i:i['issue_number'],reverse=True)
                                if i['number'] not in (s['number'],t['number'])]
                    self.assertEqual(result, {'queued':36,'skipped':2,'numbers':expected})
                    with tracker.db() as db:
                        numbers = [row[0] for row in db.execute("SELECT number FROM jobs WHERE status='queued' ORDER BY id")]
                    self.assertEqual(numbers, [t['number'],*expected])
                    self.assertEqual(c.post(BASE+title['slug']+'/download-all').json(),
                                     {'queued':0,'skipped':38,'numbers':[]})
                    optional = next(s for s in entries['series_list'] if not s['added'])
                    self.assertEqual(c.post(BASE+optional['slug']+'/download-all').status_code,404)
                    self.assertEqual(c.post(BASE+'not-a-comic/download-all').status_code,404)
                    self.assertEqual(local.read_bytes(), b'untouched fixture PDF')
                    # The chapter-based CBZ source uses its issue/workflow, not the PDF route.
                    starter = entries
                    result = c.post(BASE+starter['slug']+'/download-all').json()
                    self.assertEqual(result['numbers'],sorted((i['number'] for i in starter['issues']),reverse=True))
            finally:
                tracker.stop_and_clear()

    def test_one_worker_full_title_capacity_and_atomic_refusal(self):
        with tempfile.TemporaryDirectory() as d:
            # Admission is under test; no worker is needed while the queue is paused.
            # Suppress that thread before deleting its temporary database.
            with patch.object(Transfers, '_worker', return_value=None):
                tracker = Transfers(Path(d)/'transfers.sqlite3', lambda: True, lambda: False)
            def items(begin,count):
                for n in range(begin,begin+count):
                    yield n, 'Fixture', 20, lambda progress: self.fail('Paused worker ran'), lambda: False
            try:
                self.assertEqual(tracker.enqueue_batch(items(1,100))['queued'],100)
                self.assertEqual(tracker.enqueue_batch(items(101,100))['queued'],100)
                with self.assertRaises(HTTPException) as err:
                    tracker.enqueue_batch(items(201,2))
                self.assertEqual(err.exception.status_code,429)
                with tracker.db() as db:
                    self.assertEqual(db.execute('select count(*) from jobs').fetchone()[0],200)
                self.assertEqual(tracker.enqueue_batch(items(1,25))['skipped'],25)
            finally:
                tracker.stop_and_clear()

    def test_bulk_jobs_start_sequentially_in_admitted_order(self):
        with tempfile.TemporaryDirectory() as d:
            tracker = Transfers(Path(d)/'live-fixture.sqlite3',lambda:False,lambda:False)
            first = threading.Event()
            finish_first = threading.Event()
            second = threading.Event()
            def a(progress):
                first.set()
                finish_first.wait(5)
            def b(progress):
                second.set()
            try:
                result=tracker.enqueue_batch([(38,'Newer',2,a,lambda:False),(37,'Older',2,b,lambda:False)])
                self.assertEqual(result['numbers'],[38,37])
                self.assertTrue(first.wait(4))
                self.assertFalse(second.is_set())
                with tracker.db() as db:
                    self.assertEqual([tuple(row) for row in db.execute(
                        'SELECT number,status FROM jobs ORDER BY id')],[(38,'downloading'),(37,'queued')])
                finish_first.set()
                self.assertTrue(second.wait(4))
            finally:
                finish_first.set()
                # Wait for the worker to finish before removing the disposable database.
                import time
                for _ in range(200):
                    if not tracker.has_active():
                        break
                    time.sleep(.01)

    def test_application_rejects_unauthenticated_or_cross_site_request(self):
        with patch.object(m.initial_scanner,'start'),patch.object(m.daily_scanner,'start'),TestClient(m.app,base_url='http://localhost') as c:
            url = BASE + 'amoeba-adventures/download-all'
            self.assertEqual(c.post(url,headers={'Origin':'http://localhost'}).status_code,401)
            response=c.post('/login',headers={'Origin':'http://localhost'},
                            data={'username':'admin','password':'fixture log in password'},follow_redirects=False)
            self.assertEqual(response.status_code,303)
            self.assertEqual(c.post(url,headers={'Origin':'https://outside.invalid'}).status_code,403)

