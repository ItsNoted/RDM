import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from comic_transfers import Transfers,checkpoint,cleanup_partials,publish
from test_mdm import m, signed_in


class SlowPdf:
    url='https://publisher.example/issue.pdf'
    headers={'Content-Type':'application/pdf'}
    def __init__(self,spooling,released):
        self.spooling=spooling
        self.released=released
    def __enter__(self):
        return self
    def __exit__(self,*args):
        pass
    def iter_content(self, size):
        yield b'%PDF-1.7\npartial issue'
        self.spooling.set()
        if not self.released.wait(7):
            raise RuntimeError('test did not release fixture stream')
        # Simulate transport failing just after a user cancels.
        raise OSError('late publisher interruption')


class StopQueueTest(unittest.TestCase):
    def test_active_comic_cleanup_failure_in_canceled_history(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            tracker=Transfers(root/'comic.sqlite',lambda:False,lambda:False)
            blocked=root/'unremovable'
            blocked.mkdir()
            other=root/'other.part'
            other.touch()
            ready=threading.Event()
            release=threading.Event()

            def run(progress):
                ready.set()
                try:
                    if not release.wait(5):
                        raise RuntimeError('fixture not released')
                    checkpoint(progress)
                finally:
                    cleanup_partials(blocked,other)

            tracker.enqueue(1,'Fixture',1,run)
            try:
                self.assertTrue(ready.wait(5))
                self.assertEqual(tracker.stop_and_clear(),(1,1))
                self.assertEqual(tracker.listing()[0]['status'],'downloading')
            finally:
                release.set()
            for _ in range(200):
                if tracker.listing()[0]['status']=='cancelled':
                    break
                time.sleep(.01)
            row=tracker.listing()[0]
            self.assertEqual(row['status'],'cancelled')
            self.assertEqual(row['error'],'Could not remove the incomplete download.')
            self.assertTrue(blocked.is_dir())
            self.assertFalse(other.exists())

    def test_endpoint_stops_mixed_queue_preserves_pause_files_and_history(self):
        self.check_mixed_queue()

    def test_single_item_endpoints_remove_only_the_requested_jobs(self):
        self.check_mixed_queue(single=True)

    def check_mixed_queue(self,single=False):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            tracker=Transfers(root/'comic.sqlite',lambda:m.queue_paused,lambda:False,m.lock)
            pdf_started=threading.Event()
            comic_started=threading.Event()
            release=threading.Event()
            should_not_start=threading.Event()
            pdf_final=root/'finished.pdf'
            comic_final=root/'finished.cbz'
            comic_partial=root/'.comic-only-this-job'
            other_partial=root/'.comic-unrelated'
            for f in (pdf_final,comic_final,other_partial):
                f.write_bytes(b'keep this')
            def running_comic(progress):
                comic_partial.write_bytes(b'incomplete')
                comic_started.set()
                try:
                    if not release.wait(7):
                        raise RuntimeError('test did not release fixture comic')
                    publish(progress,comic_partial,root/'must-not-publish.cbz')
                finally:
                    comic_partial.unlink(missing_ok=True)
            with patch.multiple(m,DB=root/'magazine.sqlite',ROOT=root,COVERS=root):
                m.init()
            patches=dict(DB=root/'magazine.sqlite',ROOT=root,COVERS=root,cancels={},pending_downloads={},running_downloads=set(),queue_paused=False,
                         fetch=lambda *a,**kw: SlowPdf(pdf_started,release))
            def insert(label):
                return m.sql("INSERT INTO issues(publication,title,date,url) VALUES('Fixture',?,'2020-05',?)",
                             (label, 'https://publisher.example/'+label+'.pdf'))
            with patch.multiple(m,**patches),patch.object(m.saved_comic_count,'retry_tracker',tracker),patch.object(m.initial_scanner,'start'),patch.object(m.daily_scanner,'start'),signed_in() as client:
                headers={'Origin':'http://localhost'}
                iid=insert('running')
                queued_issue=insert('queued')
                failed_issue=insert('failed')
                saved_issue=insert('completed')
                active=client.post(f'/api/download/{iid}',headers=headers).json()['id']
                running=tracker.enqueue(7,'Running comic',3,running_comic)['id']
                try:
                    self.assertTrue(pdf_started.wait(3))
                    self.assertTrue(comic_started.wait(3))
                    self.assertTrue(client.post('/api/jobs/queue-pause',headers=headers,json={'paused':True}).json()['paused'])
                    queued=client.post(f'/api/download/{queued_issue}',headers=headers).json()['id']
                    comic_waiting=tracker.enqueue(9,'Waiting comic',3,lambda _:should_not_start.set())['id']
                    with tracker.db() as c:
                        c.execute("UPDATE jobs SET retry_state=2 WHERE id=?",(comic_waiting,))
                        c.execute("INSERT INTO jobs(number,title,status,pages,total,retry_state) VALUES(12,'Failed','failed',0,3,1)")
                        c.execute("INSERT INTO jobs(number,title,status,pages,total) VALUES(13,'Done','complete',3,3)")
                    m.update_job(queued,retry_state=2)
                    failed=m.sql("INSERT INTO jobs(issue_id,status,destination,retry_state) VALUES(?,'failed',?,1)",(failed_issue,str(root)))
                    completed=m.sql("INSERT INTO jobs(issue_id,status,destination) VALUES(?,'complete',?)",(saved_issue,str(root)))
                    folder=root/'Fixture'/'2020'
                    orphan=folder/f'.mdm-{queued}.part'; orphan.write_bytes(b'orphan')
                    other=folder/'.mdm-999999.part';other.write_bytes(b'keep')
                    partial=folder/f'.mdm-{active}.part'
                    self.assertTrue(partial.exists())
                    if single:
                        waiting_url=f'/api/jobs/{queued}/cancel'
                        comic_url=f'/api/comics/transfers/{running}/cancel'
                        self.assertEqual(client.post(waiting_url,headers=headers).json(),
                                         {'ok':True,'active_stopping':False,'cleanup_failed':False})
                        self.assertEqual(client.post(comic_url,headers=headers).json(),
                                         {'ok':True,'active_stopping':True,'cleanup_failed':False})
                        self.assertFalse(orphan.exists())
                        self.assertTrue(partial.exists())
                        self.assertFalse(m.cancels[active].is_set())
                        self.assertEqual(next(j for j in tracker.listing() if j['id']==comic_waiting)['status'],'queued')
                        self.assertEqual(client.post(waiting_url,headers=headers).status_code,409)
                        self.assertEqual(client.post(f'/api/jobs/{active}/cancel',headers=headers).json()['active_stopping'],True)
                        self.assertEqual(client.post(f'/api/comics/transfers/{comic_waiting}/cancel',headers=headers).json()['active_stopping'],False)
                        self.assertEqual(client.post(f'/api/jobs/{completed}/cancel',headers=headers).status_code,409)
                        with tracker.db() as db:
                            completed_comic=db.execute('SELECT id FROM jobs WHERE number=13').fetchone()[0]
                        self.assertEqual(client.post(f'/api/comics/transfers/{completed_comic}/cancel',headers=headers).status_code,409)
                    res=client.post('/api/jobs/stop-and-clear',headers=headers)
                    self.assertEqual(res.status_code,200,res.text)
                    self.assertEqual(res.json(),{'stopped':2 if single else 4,'active_stopping':2,'cleanup_failed':0})
                    self.assertTrue(m.queue_paused)
                    self.assertFalse(orphan.exists())
                    # Poll and full Downloads show the stopping state while
                    # the worker still owns its partial. Finished rows stay finished.
                    progress = client.get('/api/activity').json()['active_jobs']
                    self.assertEqual([(j['id'],j.get('stopping'),j['speed']) for j in progress],[(active,True,0)])
                    detailed = client.get('/api/state?scope=downloads').json()['jobs']
                    self.assertTrue(next(j for j in detailed if j['id']==active)['stopping'])
                    self.assertFalse(next(j for j in detailed if j['id']==completed).get('stopping',False))
                    comic_rows = tracker.listing()
                    self.assertTrue(next(j for j in comic_rows if j['id']==running)['stopping'])
                    self.assertTrue(all(not j.get('stopping',False) for j in comic_rows if j['id']!=running))
                    # Active workers still own their files until they exit.
                    self.assertTrue(partial.exists())
                    self.assertTrue(comic_partial.exists())
                    release.set()
                    deadline=time.monotonic()+4
                    while time.monotonic()<deadline and (active in m.running_downloads or tracker.has_active()):
                        time.sleep(.025)
                    self.assertFalse(partial.exists())
                    self.assertFalse(comic_partial.exists())
                    self.assertFalse((root/'must-not-publish.cbz').exists())
                    self.assertEqual(client.get('/api/activity').json()['active_jobs'],[])
                    self.assertFalse(any(j.get('stopping',False) for j in tracker.listing()))
                    self.assertFalse(any(j.get('stopping',False) for j in client.get('/api/state?scope=downloads').json()['jobs']))
                    self.assertTrue(other.exists())
                    self.assertEqual(pdf_final.read_bytes(),b'keep this')
                    self.assertEqual(comic_final.read_bytes(),b'keep this')
                    self.assertEqual(other_partial.read_bytes(),b'keep this')
                    status=lambda j:tuple(m.sql("SELECT status,retry_state,history_hidden FROM jobs WHERE id=?",(j,),True).values())
                    self.assertEqual(status(active),('cancelled',0,0))
                    self.assertEqual(status(queued),('cancelled',0,0))
                    self.assertEqual(status(failed),('failed',0,0))
                    self.assertEqual(status(completed),('complete',0,0))
                    with tracker.db() as db:
                        lookup={row['number']:(row['status'],row['retry_state'],row['hidden']) for row in db.execute('SELECT * FROM jobs')}
                    self.assertEqual(lookup,{7:('cancelled',0,0),9:('cancelled',0,0),12:('failed',0,0),13:('complete',0,0)})
                    client.post('/api/jobs/queue-pause',headers=headers,json={'paused':False})
                    m.retry_drained_downloads()
                    self.assertFalse(should_not_start.wait(.1))
                    self.assertEqual(client.post('/api/jobs/stop-and-clear',headers=headers).json(),{'stopped':0,'active_stopping':0,'cleanup_failed':0})
                    self.assertEqual(client.post('/api/jobs/clear-failed',headers=headers).json(),{'cleared':2})
                    self.assertEqual(client.post('/api/jobs/clear-history',headers=headers).json(),{'cleared':6})
                finally:
                    release.set()

    def test_publication_wins_if_committed_before_stop(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            tracker=Transfers(p/'comic.sqlite',lambda:False,lambda:False)
            committed=threading.Event()
            released=threading.Event()
            def run(progress):
                temp=p/'.comic-fixture'
                temp.write_bytes(b'complete')
                try:
                    publish(progress,temp,p/'finished.cbz')
                    committed.set()
                    released.wait(3)
                finally:
                    temp.unlink(missing_ok=True)
            tracker.enqueue(1,'Published comic',1,run)
            try:
                self.assertTrue(committed.wait(3))
                self.assertEqual(tracker.stop_and_clear(),(0,0))
                self.assertEqual((p/'finished.cbz').read_bytes(),b'complete')
                self.assertEqual(tracker.listing()[0]['status'],'complete')
            finally:
                released.set()
                deadline=time.monotonic()+3
                while tracker.running and time.monotonic()<deadline:
                    time.sleep(.01)
