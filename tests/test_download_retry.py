import tempfile
import unittest
import time
import threading
from pathlib import Path
from unittest.mock import patch
from test_mdm import m, signed_in
from comic_transfers import Transfers

class RetryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)
        self.tracker=Transfers(self.path/'comics.sqlite3',lambda:True,lambda:False)
        self.addCleanup(patch.stopall)
        patch.object(m,'DB',self.path/'main.sqlite3').start()
        patch.object(m.saved_comic_count,'retry_tracker',self.tracker).start()
        patch.object(m,'pending_downloads',{}).start()
        patch.object(m,'running_downloads',set()).start()
        patch.object(m,'queue_paused',False).start()
        m.init()

    def magazine(self,status='failed',state=1,hidden=0,already=False):
        f=self.path/'saved.pdf'
        if already: f.touch()
        iid=m.sql("INSERT INTO issues(publication,title,url,local_path) VALUES('Tests','Issue',?,?)",
            ('https://example.com/'+str(time.monotonic_ns()),str(f) if already else ''))
        return m.sql('INSERT INTO jobs(issue_id,status,destination,retry_state,history_hidden) VALUES(?,?,?,?,?)',
            (iid,status,str(self.path),state,hidden))

    def comic(self,status='failed',state=1):
        with self.tracker.db() as c:
            return c.execute('INSERT INTO jobs(number,title,status,pages,total,retry_state) VALUES(?,?,?,0,3,?)',
                (time.monotonic_ns(),'Comic',status,state)).lastrowid

    def status(self,jid):
        return m.sql('SELECT status,retry_state FROM jobs WHERE id=?',(jid,),one=True)

    def test_first_attempt_waits_for_both_queues_and_is_consumed(self):
        live=self.comic('downloading')
        pdf=self.magazine(); legacy=self.magazine(state=0); cancelled=self.magazine('cancelled')
        comic=self.comic()
        with patch.object(m,'schedule_download') as launch,patch.object(self.tracker,'_put_retries') as comics:
            m.retry_drained_downloads(); launch.assert_not_called()
            with self.tracker.db() as c: c.execute("UPDATE jobs SET status='complete' WHERE id=?",(live,))
            with patch.object(m,'queue_paused',True): m.retry_drained_downloads()
            launch.assert_not_called()
            m.retry_drained_downloads(); launch.assert_called_once(); comics.assert_called_once()
            self.assertEqual(self.status(pdf),dict(status='queued',retry_state=2))
            with self.tracker.db() as c:
                self.assertEqual(tuple(c.execute('SELECT status,retry_state FROM jobs WHERE id=?',(comic,)).fetchone()),('queued',2))
                c.execute("UPDATE jobs SET status='failed' WHERE id=?",(comic,))
            m.update_job(pdf,status='failed')
            m.retry_drained_downloads(); launch.assert_called_once()
            self.assertEqual(self.status(legacy),dict(status='failed',retry_state=0))
            self.assertEqual(self.status(cancelled)['status'],'cancelled')

    def test_post_retry_failed_is_idempotent_and_skips_ineligible(self):
        pdf=self.magazine(state=0); hidden=self.magazine(hidden=1); downloaded=self.magazine(already=True)
        comic=self.comic(state=0)
        hidden_comic=self.comic()
        with self.tracker.db() as db: db.execute("UPDATE jobs SET hidden=1 WHERE id=?",(hidden_comic,))
        with patch.object(m,'schedule_download') as launch,patch.object(self.tracker,'_put_retries'),patch.object(m,'queue_paused',True),signed_in() as client:
            headers={'Origin':'http://localhost'}
            r=client.post('/api/jobs/retry-failed',headers=headers)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json(),{'queued':2})
            self.assertEqual(client.post('/api/jobs/retry-failed',headers=headers).json(),{'queued':0})
            launch.assert_called_once()
        self.assertEqual(self.status(pdf)['status'],'queued')
        self.assertEqual(self.status(hidden)['status'],'failed')
        self.assertEqual(self.status(downloaded)['status'],'failed')

    def test_clear_history_hides_terminal_downloads_in_both_stores(self):
        terminal=('complete','cancelled','canceled')
        failed=('failed',)
        current=('queued','downloading','processing','paused','interrupted')
        magazines={status:self.magazine(status,already=(status=='complete')) for status in terminal+failed+current}
        comics={status:self.comic(status) for status in terminal+failed+current}
        headers={'Origin':'http://localhost'}
        with patch.object(m,'queue_paused',True),signed_in() as client:
            self.assertEqual(client.post('/api/jobs/clear-history',headers=headers).json(),{'cleared':6})
            self.assertEqual(m.sql('SELECT history_hidden FROM jobs WHERE id=?',(magazines['failed'],),one=True)['history_hidden'],0)
            self.assertIn('failed',{job['status'] for job in self.tracker.listing()})
            self.assertEqual(client.post('/api/jobs/clear-failed',headers=headers).json(),{'cleared':2})
            self.assertEqual(client.post('/api/jobs/clear-failed',headers=headers).json(),{'cleared':0})
            self.assertEqual(client.post('/api/jobs/clear-history',headers=headers).json(),{'cleared':0})
            self.assertEqual(client.post('/api/jobs/retry-failed',headers=headers).json(),{'queued':0})
        self.assertTrue((self.path/'saved.pdf').is_file())
        for status in terminal+failed+current:
            self.assertEqual(m.sql('SELECT status,history_hidden FROM jobs WHERE id=?',(magazines[status],),one=True),
                             {'status':status,'history_hidden':int(status in terminal+failed)})
        with self.tracker.db() as db:
            for status in terminal+failed+current:
                row=db.execute('SELECT status,hidden FROM jobs WHERE id=?',(comics[status],)).fetchone()
                self.assertEqual(tuple(row),(status,int(status in terminal+failed)))
        self.assertEqual({job['status'] for job in self.tracker.listing()},set(current))

    def test_three_workers_and_processing_finish_before_retry(self):
        rows=[self.magazine('queued') for _ in range(3)]
        started=[threading.Event() for _ in rows]
        release=[threading.Event() for _ in rows]
        retried=threading.Event()
        attempts={jid:0 for jid in rows}
        def fake_download(jid,iid,dest,event):
            i=rows.index(jid)
            attempts[jid]+=1
            if attempts[jid]==1:
                m.update_job(jid,status='processing' if i==2 else 'downloading')
                started[i].set()
                release[i].wait(10)
                m.update_job(jid,status='failed' if i==0 else 'complete')
            else:
                m.update_job(jid,status='failed')
                retried.set()
        def poll_idle(n):
            cutoff=time.monotonic()+4
            while time.monotonic()<cutoff:
                with m.queue_gate:
                    if len(m.running_downloads)==n:
                        return
                time.sleep(.01)
            self.fail('Fixture workers did not reach expected state')
        with patch.object(m,'download',fake_download),patch.object(m,'download_parallelism',3),patch.object(m,'cancels',{}):
            try:
                for jid in rows:
                    row=m.sql('SELECT issue_id,destination FROM jobs WHERE id=?',(jid,),one=True)
                    m.schedule_download(jid,row['issue_id'],row['destination'])
                for e in started: self.assertTrue(e.wait(4))
                release[0].set(); poll_idle(2)
                m.retry_drained_downloads()
                self.assertFalse(retried.is_set())
                self.assertEqual(self.status(rows[0]),dict(status='failed',retry_state=1))
                release[1].set(); poll_idle(1)
                m.retry_drained_downloads()
                self.assertFalse(retried.is_set())
                release[2].set(); poll_idle(0)
                m.retry_drained_downloads()
                self.assertTrue(retried.wait(4)); poll_idle(0)
                m.retry_drained_downloads()
                self.assertEqual(attempts,{rows[0]:2,rows[1]:1,rows[2]:1})
            finally:
                for e in release:e.set()
                poll_idle(0)

    def test_reserved_queued_retry_survives_restart(self):
        pdf=self.magazine('queued',2)
        self.comic('queued',2)
        m.init()
        self.assertEqual(self.status(pdf)['status'],'queued')
        tracker=Transfers(self.tracker.path,lambda:True,lambda:False)
        with patch.object(tracker,'_put_retries') as put:
            tracker.restore_retries();tracker.restore_retries()
            put.assert_called_once()
            self.assertEqual(len(put.call_args.args[0]),1)
