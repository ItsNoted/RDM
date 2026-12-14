import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import archive_source_review as review
from test_mdm import m, signed_in


def response(payload):
    class Response:
        status_code=200
        def __enter__(self): return self
        def __exit__(self,*_): pass
        def iter_content(self,_): yield json.dumps(payload).encode()
    return Response()


class ArchiveSourceReviewTests(TestCase):
    def test_collection_checks_explicit_issue_numbers_not_raw_items(self):
        def get(url,**kw):
            self.assertFalse(kw['allow_redirects'])
            if '/metadata/' in url:
                self.assertEqual(url,'https://archive.org/metadata/edge-magazine-uk')
                return response({'metadata':{'identifier':'edge-magazine-uk','title':'EDGE UK Magazine','mediatype':'collection'}})
            self.assertIn('collection:"edge-magazine-uk"',kw['params']['q'])
            docs=[
                {'identifier':'edge001-cover','title':'EDGE 001 October 1993 Cover'},
                {'identifier':'edge001','title':'EDGE 001 October 1993'},
                {'identifier':'edge001-duplicate','title':'EDGE Issue 001'},
                {'identifier':'edge002','title':'EDGE 002 November 1993'},
                {'identifier':'edge002-supplement','title':'EDGE 002 Supplement'},
                {'identifier':'book','title':'Not a magazine 003'},
            ]
            return response({'response':{'numFound':len(docs),'docs':docs}})
        out=review.inspect('edge-magazine-uk',get=get)
        self.assertEqual([(x.title,x.date) for x in out.records],
                         [('Issue #1','1993-10'),('Issue #2','1993-11')])
        self.assertEqual(out.records[0].url,'https://archive.org/details/edge001')

    def test_pack_checks_unique_original_numbered_filenames_without_fetching_files(self):
        calls=[]
        def get(url,**kw):
            calls.append(url)
            files=[
                {'source':'original','name':'Edge Gaming Magazine 001.pdf'},
                {'source':'derivative','name':'Edge Gaming Magazine 001_text.pdf'},
                {'source':'original','name':'old/Edge Gaming Magazine 001.pdf'},
                {'source':'original','name':'Edge Gaming Magazine 002.pdf','private':'true'},
                {'source':'original','name':'Edge Gaming Magazine 003.pdf'},
                {'source':'original','name':'Edge Gaming Magazine Supplement 004.pdf'},
            ]
            return response({'metadata':{'identifier':'Edge_Gaming','title':'Edge Gaming','mediatype':'texts'},'files':files})
        out=review.inspect('Edge_Gaming',get=get)
        self.assertEqual(calls,['https://archive.org/metadata/Edge_Gaming'])
        self.assertEqual([x.title for x in out.records],['Issue #1','Issue #3'])
        self.assertTrue(all(x.page==out.url and not x.date for x in out.records))
        self.assertEqual(len({x.url for x in out.records}),2)

    def test_single_is_blocked_and_review_is_saved_atomically_as_metadata(self):
        with TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'test.db'), \
            patch.object(m.daily_scanner,'start'),patch.object(m.initial_scanner,'start'):
            m.init()
            single=review.Review('Single issue','https://archive.org/details/single',(
                review.Issue('Issue #1','','https://archive.org/details/single','https://archive.org/details/single'),))
            multiple=review.Review('Fixture Collection','https://archive.org/details/fixture-collection',(
                review.Issue('Issue #1','1993-10','https://archive.org/details/fixture-001','https://archive.org/details/fixture-001'),
                review.Issue('Issue #2','1993-11','https://archive.org/details/fixture-002','https://archive.org/details/fixture-002')))
            with signed_in() as client, patch.object(review,'inspect',side_effect=[single,multiple]) as inspect:
                url='/api/indexer/find'
                sources_before=m.sql('SELECT count(*) n FROM sources',one=True)['n']
                one=client.get(url+'/single/check').json()
                self.assertEqual((one['count'],one['token']),(1,None))
                denied=client.post('/api/sources/archive-review',
                    json=dict(token='fabricated-review-token',name='Single issue',category='Computing & Gaming'))
                self.assertEqual(denied.status_code,409)
                two=client.get(url+'/fixture-collection/check').json()
                self.assertEqual(two['count'],2)
                self.assertEqual(m.sql('SELECT count(*) n FROM sources',one=True)['n'],sources_before)
                fields=dict(token=two['token'],name='Fixture Magazine',category='Computing & Gaming')
                saved=client.post('/api/sources/archive-review',json=fields)
                self.assertEqual(saved.status_code,200,saved.text)
                sid=saved.json()['id']
                self.assertEqual(saved.json()['issues'],2)
                again=client.post('/api/sources/archive-review',json=fields).json()
                self.assertEqual(again,{'id':sid,'added':False})
                self.assertEqual(client.get(url+'/fixture-collection/check').json(),{'source_id':sid})
                self.assertEqual(inspect.call_count,2)
                self.assertEqual(m.sql('SELECT count(*) n FROM jobs',one=True)['n'],0)
                rows=m.sql('SELECT id,free,rights,catalog_only FROM issues WHERE source_id=?',(sid,))
                self.assertEqual(len(rows),2)
                self.assertTrue(all(x['catalog_only']==1 and x['free']==0 and x['rights']=='' for x in rows))
                self.assertNotEqual(client.post('/api/download/'+str(rows[0]['id'])).status_code,200)
                self.assertEqual(m.sql('SELECT count(*) n FROM jobs',one=True)['n'],0)
