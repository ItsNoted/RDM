from concurrent.futures import ThreadPoolExecutor
from threading import Event,Lock
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_mdm import m, TMP

class BulkQueue(TestCase):
    def test_newest_first_no_overlap_or_duplicates(self):
        def issue(suffix,title,date='',**kw):
            return m.issue(None,'Sequential queue fixture',title,date,'https://example.com/bulk-'+suffix+'.pdf',**kw)
        newest=issue('new','Issue 42','2026-12-08')
        older=issue('old','Issue 40','2025-06')
        unknown5=issue('unk5','No. 5')
        unknown18=issue('unk18','Issue #18')
        saved=issue('local','Issue 43','2026-12-12')
        pd=issue('pd','Issue 10','1920',rights='Fixture rights')
        issue('listing','Listing','2026-12-13',page='https://example.com/listing-only',catalog_only=True)
        saved_path=Path(TMP.name)/'saved-fixture.pdf'
        saved_path.write_bytes(b'%PDF')
        m.sql('UPDATE issues SET local_path=? WHERE id=?',(str(saved_path),saved))
        pid=m.sql('SELECT publication_id FROM issues WHERE id=?',(newest,),True)['publication_id']
        starts=[];running=0;peak=0;guard=Lock();started=Event();allow=Event();done=Event()
        expected=[newest,older,unknown18,unknown5]
        def fake(jid,iid,dest,event):
            nonlocal running,peak
            with guard:
                running+=1;peak=max(peak,running);starts.append(iid)
            m.update_job(jid,status='downloading')
            if iid==newest: started.set(); assert allow.wait(5)
            m.update_job(jid,status='failed' if iid==older else 'complete')
            with guard:
                running-=1
                if len(starts)==4:done.set()
            with m.lock:m.cancels.pop(jid,None)
        # Use an independent executor with the same actual worker count.
        with ThreadPoolExecutor(max_workers=m.pool._max_workers) as worker, patch.object(m,'pool',worker),patch.object(m,'download',fake),TestClient(m.app) as client:
            route=f'/api/discover/{pid}/download-all'
            self.assertEqual(client.post(route).json(),dict(queued=4,skipped=1,unavailable=1))
            self.assertTrue(started.wait(3))
            self.assertEqual(starts,[newest])
            self.assertEqual(client.post(route).json(),dict(queued=0,skipped=5,unavailable=1))
            rows=m.sql('SELECT issue_id FROM jobs WHERE issue_id IN (?,?,?,?) ORDER BY id',expected)
            self.assertEqual([r['issue_id'] for r in rows],expected)
            allow.set()
            self.assertTrue(done.wait(5))
            self.assertEqual(starts,expected);self.assertEqual(peak,1)
            self.assertIsNone(m.sql('SELECT id FROM jobs WHERE issue_id=?',(pd,),True))
    def test_full_title_not_capped_and_rights_scope(self):
        for i in range(103):
            iid=m.issue(None,'Complete queue fixture','Issue '+str(i),'1920','https://example.com/all-'+str(i)+'.pdf',rights='Fixture rights')
        pid=m.sql('SELECT publication_id FROM issues WHERE id=?',(iid,),True)['publication_id']
        with patch.object(m.pool,'submit') as worker,TestClient(m.app) as c:
            result=c.post(f'/api/public-domain/{pid}/download-all')
            self.assertEqual(result.status_code,200);self.assertEqual(result.json()['queued'],103)
            self.assertEqual(worker.call_count,103)
            self.assertEqual(c.post(f'/api/public-domain/{pid}/download-all').json()['queued'],0)
            self.assertEqual(c.post('/api/discover/99999999/download-all').status_code,404)
        for a in worker.call_args_list:m.cancels.pop(a.args[1],None)
