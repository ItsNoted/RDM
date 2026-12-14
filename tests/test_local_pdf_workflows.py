"""Local library import, organizer and deletion regression tests."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

import fitz
import zip_import
from test_mdm import m, signed_in


def pdf(*lines):
    with fitz.open() as d:
        d.new_page().insert_text((35,50),'\n'.join(lines))
        return d.tobytes()


class LocalPDFWorkflows(unittest.TestCase):
    def setUp(self):
        tmp=self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(zip_import,'DISK_RESERVE',0))
        self.enterContext(patch.object(m,'DB',Path(tmp)/'fixture.sqlite3'))
        self.enterContext(patch.object(m,'ROOT',Path(tmp)/'magazines'))
        self.enterContext(patch.object(m,'COVERS',Path(tmp)/'covers'))
        self.enterContext(patch.object(m.daily_scanner,'start'))
        self.enterContext(patch.object(m.initial_scanner,'start'))
        m.ROOT.mkdir()
        m.COVERS.mkdir()
        m.init()
        self.client=self.enterContext(signed_in())

    def make_magazine(self,name):
        with m.connect(m.DB) as c:
            return m.publication_id(name,c)

    def test_zip_review_reads_cover_and_keeps_description(self):
        book='Fixture Monthly'
        first=pdf(book,'Issue #42','February 2025')
        stream=BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            z.writestr('sample/Untitled.pdf',first)
            z.writestr('copy.pdf',first)
            z.writestr('ignore.txt','fixture note')
        headers={'Content-Type':'application/zip','X-Import-Title':'Fixture%20Monthly',
                 'X-Import-Progress':'42'*16}
        review=self.client.post('/api/library/import/preview',headers=headers,content=stream.getvalue())
        self.assertEqual(review.status_code,200,review.text)
        review=review.json()
        self.assertEqual((review['ignored'],review['rows'][0]['title'],review['rows'][0]['date']),(1,'Issue #42','2025-02'))
        self.assertTrue(review['rows'][1]['duplicate'])
        self.assertEqual(list(m.ROOT.rglob('*.pdf')),[])
        self.assertEqual(self.client.get('/api/library/import/progress/'+'42'*16).json()['stage'],'ready')
        request=dict(token=review['token'],description='A synthetic monthly.',progress_key='24'*16,
                     issues=[dict(key=n,title='Issue #42',date='2025-02') for n in range(2)])
        saved=self.client.post('/api/library/import/save',json=request)
        self.assertEqual(saved.status_code,200,saved.text)
        results=saved.json()
        self.assertEqual((results['imported'],results['skipped']),(1,1))
        pid=results['publication_id']
        state=self.client.get(f'/api/state?scope=library&item={pid}').json()
        self.assertEqual(state['publications'][0]['description'],'A synthetic monthly.')
        self.assertEqual(self.client.get('/api/library/import/progress/'+'24'*16).json()['completed'],2)
        self.assertEqual(self.client.get(f'/api/read/{results["issue_ids"][0]}').content,first)
        self.assertEqual(self.client.post('/api/library/import/save',json=request).status_code,409)

    def test_organizer_flags_duplicate_and_preserves_unselected_file(self):
        book='Fantasy Figures International'
        pid=self.make_magazine(book)
        paths=[]
        ids=[]
        for i,label in enumerate(('FantasyFiguresInternationalIssue17JulyAugust2022',
                                  'FantasyFiguresInternationalIssue17JulyAugust2022 fixed','No metadata')):
            path=m.ROOT/(label+'.pdf')
            path.write_bytes(pdf(book,'Issue #18','September 2022') if i==2 else pdf(book,'Issue #17','July/August 2022'))
            paths.append(path)
            ids.append(m.sql("INSERT INTO issues(publication_id,publication,title,date,url,local_path) VALUES(?,?,?,?,?,?)",
                             (pid,book,label,'','local-test:'+str(i),str(path))))
        api=f'/api/library/{pid}/organize'
        preview=self.client.get(api).json()
        self.assertEqual(sum(x['status']=='Possible duplicate issue' and not x['checked'] for x in preview['files']),2)
        cover=next(x for x in preview['files'] if x['id']==ids[2])
        self.assertEqual((cover['title'],cover['date']),('Issue #18','2022-09'))
        failed=self.client.post(api,json=dict(token=preview['token'],issues=ids[:2]))
        self.assertEqual(failed.status_code,409)
        self.assertTrue(all(path.exists() for path in paths))
        updated=self.client.post(api,json=dict(token=self.client.get(api).json()['token'],issues=[ids[0],ids[2]]))
        self.assertEqual(updated.json(),dict(updated=2,renamed=2,kept=0))
        self.assertTrue(paths[1].exists())
        self.assertFalse(paths[0].exists())
        self.assertEqual(len(list((m.ROOT/book/'2022').glob('*.pdf'))),2)

    def test_single_upload_and_explicit_delete_keep_issue(self):
        pid=self.make_magazine('Fixture Upload')
        content=pdf('Fixture Upload','Issue #5')
        headers={'Content-Type':'application/pdf','X-Import-Publication':str(pid),'X-Import-Title':'Issue%20%235'}
        uploaded=self.client.post('/api/library/issues/upload',headers=headers,content=content)
        self.assertEqual(uploaded.status_code,200,uploaded.text)
        iid=uploaded.json()['id']
        row=m.sql('SELECT local_path FROM issues WHERE id=?',(iid,),True)
        before=row['local_path']
        path=Path(before)
        route=f'/api/files/{iid}/delete'
        self.assertEqual(self.client.post(route,json=dict(acknowledged=False,expected_path=before)).status_code,422)
        self.assertEqual(self.client.post(route,json=dict(acknowledged=True,expected_path=before+'x')).status_code,409)
        self.assertTrue(path.exists())
        self.assertEqual(self.client.get(f'/api/read/{iid}').content,content)
        blocked=m.sql("INSERT INTO jobs(issue_id,status) VALUES(?,?)",(iid,'queued'))
        self.assertEqual(self.client.post(route,json=dict(acknowledged=True,expected_path=before)).status_code,409)
        m.sql('UPDATE jobs SET status=? WHERE id=?',('cancelled',blocked))
        done=self.client.post(route,json=dict(acknowledged=True,expected_path=before))
        self.assertEqual(done.json(),dict(deleted=True))
        self.assertFalse(path.exists())
        self.assertEqual(self.client.get(f'/api/read/{iid}').status_code,404)
        self.assertEqual(m.sql('SELECT title,local_path,catalog_only FROM issues WHERE id=?',(iid,),True),
                         dict(title='Issue #5',local_path='',catalog_only=1))
        self.assertEqual(self.client.post(route,json=dict(acknowledged=True,expected_path=before)).status_code,404)
        self.assertEqual(self.client.post('/api/library/issues/upload',headers=headers,content=content).json()['id'],iid)

    def test_disk_space_floor_blocks_upload_before_writing_a_pdf(self):
        from types import SimpleNamespace
        with patch.object(zip_import,'DISK_RESERVE',4096),patch.object(zip_import.shutil,'disk_usage',return_value=SimpleNamespace(free=4095)):
            result=self.client.post('/api/library/import/preview',
                                    headers={'Content-Type':'application/zip','X-Import-Title':'Disk Test'},
                                    content=b'small test payload')
            self.assertEqual(result.status_code,507)
        self.assertEqual(list(m.ROOT.rglob('*.pdf')),[])

    def test_upload_limits_refuse_oversized_or_invalid_files(self):
        headers={'Content-Type':'application/zip','X-Import-Title':'Fixture Limits'}
        with patch.object(zip_import,'MAX_UPLOAD',6):
            res=self.client.post('/api/library/import/preview',headers=headers,content=b'not a zip')
            self.assertEqual(res.status_code,413)
        self.assertEqual(self.client.post('/api/library/import/preview',headers=headers,content=b'not a zip').status_code,422)
