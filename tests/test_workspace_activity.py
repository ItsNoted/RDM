import json
import threading
import time
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zipfile

import workspace_activity
import zip_import
from comic_transfers import Transfers
from test_local_pdf_workflows import pdf
from test_mdm import m, signed_in


class ActivityTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(m, 'DB', folder/'mdm.sqlite3'))
        self.enterContext(patch.object(m, 'workspace_imports', workspace_activity.Imports()))
        self.enterContext(patch.object(zip_import, 'DISK_RESERVE', 0))
        self.enterContext(patch.object(m, 'queue_paused', True))
        self.enterContext(patch.object(m.daily_scanner, 'start'))
        self.enterContext(patch.object(m.initial_scanner, 'start'))
        for feed in (m.catalog_updates,m.curated_updates):
            self.enterContext(patch.object(feed,'start'))
            self.enterContext(patch.object(feed,"_failed",False))
            self.enterContext(patch.object(feed,"_refreshing",threading.Event()))
        self.tracker = Transfers(folder/'comics.sqlite3',lambda: True,lambda: False)
        self.enterContext(patch.object(m.saved_comic_count,'retry_tracker',self.tracker))
        m.init()
        self.client = self.enterContext(signed_in())

    def get(self, details=True):
        response = self.client.get('/api/workspace-activity',params={'details':details})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.headers['cache-control'],'no-store')
        return response.json()

    def seed(self):
        sid = m.source('Fixture Magazine','https://magazine.example/','generic',category="Science & Technology")
        for number in (1,2):
            m.issue(sid,'Fixture Magazine',f'Issue {number}','2025-01',f'https://magazine.example/{number}.pdf')
        issues = m.sql("SELECT id FROM issues WHERE source_id=? ORDER BY id",(sid,))
        m.sql("""INSERT INTO jobs(issue_id,status,received,total,destination)
                 VALUES(?,'downloading',68,100,'/secret/private.pdf')""",(issues[0]['id'],))
        m.sql("""INSERT INTO jobs(issue_id,status,retry_state,destination)
                 VALUES(?,'queued',2,'/secret/private.pdf')""",(issues[1]['id'],))
        m.sql("""INSERT INTO jobs(issue_id,status,error,destination)
                 VALUES(?,'failed','internal.private.example','/secret/private.pdf')""",(issues[0]['id'],))
        m.sql("""INSERT INTO jobs(issue_id,status,created)
                 VALUES(?,'failed',datetime('now','-9 days'))""",(issues[0]['id'],))
        m.sql("UPDATE sources SET status='Scanning' WHERE id=?",(sid,))
        m.source("Another fixture","https://second.example/","generic",category="Science & Technology",queue_initial=True)
        return sid

    def test_mixed_queue_exact_counts_bounded_lists_and_private_details(self):
        self.seed()
        for i in range(16):
            m.source(f'Queued source {i}',f'https://source{i}.example/','generic',category="Science & Technology",queue_initial=True)
        with self.tracker.db() as sql:
            sql.execute("""INSERT INTO jobs(number,title,status,pages,total,created)
                           VALUES(2,'Fixture Comic','downloading',3,12,?)""",(time.time(),))
            sql.execute("""INSERT INTO jobs(number,title,status,pages,total,created)
                           VALUES(3,'Paused Comic','queued',0,12,?)""",(time.time(),))
        self.assertEqual(self.get(False),{'counts':{'running':3,'waiting':19}})
        status = self.get()
        self.assertEqual(status['counts'],{'running':3,'waiting':19})
        self.assertEqual(len(status['waiting']),workspace_activity.LIMIT)
        self.assertTrue(any(r['retry'] and r['detail']=='Queue paused' for r in status['waiting']))
        self.assertTrue(any(r['title']=='Paused Comic' for r in status['waiting']))
        self.assertTrue(any(r['done']==68 and r['total']==100 and r['unit']=='bytes' for r in status['running']))
        self.assertTrue(any(r['done']==3 and r['total']==12 and r['unit']=='pages' for r in status['running']))
        self.assertEqual(len(status['failures']),1)
        self.assertNotIn('private',json.dumps(status))

    def test_live_speed_combines_downloads_and_excludes_scan_waiting_and_processing(self):
        self.seed()
        m.sql("UPDATE jobs SET speed=123000 WHERE status='queued'")
        m.sql("UPDATE jobs SET status='processing',speed=654321 WHERE status='downloading'")
        now = [100.0]
        rate = workspace_activity.TransferRates(lambda: now[0])
        with patch.object(workspace_activity,'transfer_rates',rate):
            self.assertEqual(self.get()['download_bytes_per_second'],0)
            magazine = rate.measure(iter((b'M'*1024,b'm')),lambda: True)
            comic = rate.measure(iter((b'C'*2048,b'c')),lambda: True)
            next(magazine)
            next(comic)
            now[0] += 1
            self.assertEqual(self.get()['download_bytes_per_second'],3072)
            self.assertNotIn('download_bytes_per_second',self.get(False))
            magazine.close()
            self.assertEqual(self.get()['download_bytes_per_second'],2048)
            now[0] += rate.WINDOW
            self.assertEqual(self.get()['download_bytes_per_second'],0)
            comic.close()

    def test_ending_cancelled_or_failed_stream_clears_measurement(self):
        now = [20.0]
        rate = workspace_activity.TransferRates(lambda: now[0])
        event=threading.Event()
        def failing():
            yield b'initial bytes'
            raise OSError('fixture network stall')
        chunks=rate.measure(failing(),lambda: not event.is_set())
        next(chunks)
        self.assertGreater(rate.total(),0)
        event.set()
        self.assertEqual(rate.total(),0)
        with self.assertRaises(OSError):
            next(chunks)
        self.assertFalse(rate.streams)

    def test_regular_and_comic_routes_and_signed_out_response(self):
        for path in ('/discover','/discover/comics'):
            page = self.client.get(path)
            self.assertIn('id="workspaceActivity"',page.text)
            self.assertIn('/static/workspace-activity.js',page.text)
        self.client.cookies.clear()
        self.assertEqual(self.client.get('/api/workspace-activity').status_code,401)

    def test_scheduled_scan_between_sources_and_catalog_failure(self):
        feed=m.curated_updates
        with patch.object(m.daily_scanner,'running',True), patch.object(feed,'_attempt',int(time.time())),              patch.object(feed,'_failed',True), patch.object(feed,'_refreshing',threading.Event()),              patch.object(feed,'refresh',side_effect=AssertionError('read-only endpoint refreshed a feed')):
            self.assertEqual(self.get()['running'][0]['title'],'Scheduled source scan')
            self.assertEqual(self.get()['failures'][0]['kind'],'Catalog refresh')
            feed._refreshing.set()
            self.assertEqual(self.get(False)['counts']['running'],2)

    def test_real_zip_preview_is_visible_with_no_local_progress_key_then_clears(self):
        stream = BytesIO()
        with zipfile.ZipFile(stream,'w') as items:
            items.writestr('Fixture.pdf',pdf('Fixture Magazine','Issue #2'))
        entered, release = threading.Event(), threading.Event()
        original = zip_import.Preview.collect
        response = []
        def blocked(preview, update):
            update(stage='checking',completed=1,total=2,current='/private/name.pdf')
            entered.set()
            release.wait(5)
            return original(preview, update)
        def upload():
            response.append(self.client.post('/api/library/import/preview',content=stream.getvalue(),
               headers={'Content-Type':'application/zip','X-Import-Title':'Activity fixture'}))
        with patch.object(zip_import.Preview,'collect',blocked):
            thread = threading.Thread(target=upload)
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                active = self.get()['running']
                self.assertEqual(len(active),1)
                self.assertEqual((active[0]['title'],active[0]['detail'],active[0]['done'],active[0]['total']),
                                 ('Activity fixture','Checking PDFs',1,2))
                self.assertNotIn('private',json.dumps(active))
            finally:
                release.set()
                thread.join(5)
        self.assertEqual(response[0].status_code,200,response[0].text)
        self.assertEqual(self.get()['counts']['running'],0)
