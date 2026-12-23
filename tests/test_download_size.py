from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import patch
import fitz
from test_mdm import m, signed_in


class DownloadSizeTests(TestCase):
    def setUp(self):
        m.sql("DELETE FROM settings WHERE key='max_download_mib'")
        self.addCleanup(m.sql, "DELETE FROM settings WHERE key='max_download_mib'")

    def test_setting_validation_persistence_and_storage_root(self):
        with signed_in() as client:
            self.assertEqual(client.get('/api/state').json()['max_download_mib'], 2048)
            for value in (0, 16385, True, '1024', 1.5):
                self.assertEqual(client.put('/api/jobs/max-download-size', json={'mib':value}).status_code, 422)
            self.assertEqual(client.put('/api/jobs/max-download-size', json={'mib':4096}).json(), {'mib':4096})
            self.assertEqual(m.download_limit_mib(), 4096)
            self.assertEqual(client.get('/api/state').json()['max_download_mib'], 4096)
            self.assertNotEqual(client.post('/api/settings', json={'folder':'other'}).status_code, 200)
            old=m.sql("SELECT value FROM settings WHERE key='folder'",one=True)['value']
            try:
                m.sql("UPDATE settings SET value=? WHERE key='folder'",(str(m.ROOT/'legacy'),))
                self.assertEqual(client.get('/api/state').json()['folder'],str(m.ROOT))
                iid=m.issue(None,'Size settings fixture','Test root','2026','https://example.com/size-root.pdf')
                with patch.object(m,'schedule_download'):
                    job=client.post('/api/download/'+str(iid)).json()['id']
                self.assertEqual(m.sql('SELECT destination FROM jobs WHERE id=?',(job,),True)['destination'],str(m.ROOT))
            finally:
                m.sql("UPDATE settings SET value=? WHERE key='folder'",(old,))

    def test_header_and_stream_size_limits_and_valid_pdf(self):
        m.set_download_size(m.DownloadSizeIn(mib=1))
        class Response:
            def __init__(self, chunks, declared):
                self.chunks=chunks
                self.headers={'Content-Type':'application/pdf','Content-Length':str(declared)}
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def iter_content(self,*args): yield from self.chunks

        def run(label,chunks,declared,expected):
            iid=m.issue(None,'Download size fixture',label,'2026','https://example.com/size-'+label+'.pdf')
            jid=m.sql("INSERT INTO jobs(issue_id,status,destination) VALUES(?,'queued',?)",(iid,str(m.ROOT)))
            with patch.object(m,'fetch_download',return_value=Response(chunks,declared)):
                m.download(jid,iid,str(m.ROOT),Event())
            job=m.sql("SELECT status,error FROM jobs WHERE id=?",(jid,),True)
            self.assertEqual(job['status'],expected,job)
            if expected=='failed':
                self.assertEqual(job['error'],'PDF exceeds 1 MiB limit')
                self.assertEqual(m.sql("SELECT local_path FROM issues WHERE id=?",(iid,),True)['local_path'],'')
            else:
                self.assertTrue(Path(m.sql("SELECT local_path FROM issues WHERE id=?",(iid,),True)['local_path']).is_file())
        run('header',[],1048577,'failed')
        run('stream',[b'x'*1048576,b'x'],0,'failed')
        with fitz.open() as doc:
            doc.new_page().insert_text((50,50),'Synthetic valid document')
            blob=doc.tobytes()
        run('valid',[blob],len(blob),'complete')
