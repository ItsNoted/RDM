import json
from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
import magazine_search as m
from test_mdm import m as app, signed_in


class SearchMagazineTest(TestCase):
    def test_normalized_query_and_canonical_links(self):
        class Response:
            status_code=200
            def __enter__(self): return self
            def __exit__(self,*_): pass
            def iter_content(self,_):
                yield json.dumps({'response':{'numFound':44,'docs':[
                    {'identifier':'Edge_Gaming','title':'Edge Gaming','year':2010},
                    {'identifier':'EDGE.N001.1993.10-Escapade','title':'EDGE #1','date':'1993-10-01T00:00:00Z'},
                    {'identifier':'../bad','title':'Bad URL'},
                    {'identifier':'Edge_Gaming','title':'Duplicate'}]}}).encode()
        def get(url,**kw):
            self.assertEqual(url,'https://archive.org/advancedsearch.php')
            self.assertEqual(kw['timeout'],(3,15))
            self.assertFalse(kw['allow_redirects'])
            self.assertIn('title:"Edge AND year 2000"',kw['params']['q'])
            self.assertIn('collection:magazine_rack',kw['params']['q'])
            self.assertEqual(kw['params']['rows'],20)
            self.assertEqual(kw['params']['page'],2)
            return Response()
        o=m.search('Edge" AND year:[2000]',2,get=get)
        self.assertEqual([x['url'] for x in o['items']],
                         ['https://archive.org/details/Edge_Gaming',
                          'https://archive.org/details/EDGE.N001.1993.10-Escapade'])
        self.assertTrue(o['more'])

    def test_timeout_is_not_an_empty_success(self):
        with TestClient(app.app,base_url='http://localhost') as guest:
            self.assertEqual(guest.get('/api/indexer/find?q=Edge').status_code,401)
        with signed_in() as client,patch.object(m,'search',side_effect=m.ArchiveUnavailable):
            r=client.get('/api/indexer/find?q=Edge')
            self.assertEqual(r.status_code,503)
            self.assertIn('unavailable',r.json()['detail'])
            self.assertEqual(client.get('/api/indexer/find?q=Edge&page=9999').status_code,422)

    def test_search_requires_words(self):
        with self.assertRaises(ValueError):
            m.archive_query('---')
