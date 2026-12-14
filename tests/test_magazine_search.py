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
                    {'identifier':'Edge_Gaming','title':'Edge Gaming','year':2010,'mediatype':'texts','language':['eng','en','fre','und']},
                    {'identifier':'EDGE.N001.1993.10-Escapade','title':'EDGE #1','date':'1993-10-01T00:00:00Z','mediatype':'collection'},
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
            self.assertIn('language',kw['params']['fl[]'])
            self.assertIn('mediatype',kw['params']['fl[]'])
            return Response()
        o=m.search('Edge" AND year:[2000]',2,get=get)
        self.assertEqual([x['url'] for x in o['items']],
                         ['https://archive.org/details/Edge_Gaming',
                          'https://archive.org/details/EDGE.N001.1993.10-Escapade'])
        self.assertEqual(o['total'],44)
        self.assertTrue(o['more'])
        self.assertEqual([(x['kind'],x['year'],x['languages']) for x in o['items']],
                         [('Archive listing','2010',['English','French']),('Collection','1993',[])])

    def test_match_checks_local_source_url_and_does_not_use_title(self):
        with signed_in() as client, patch.object(m,'search',return_value={'items': [
            {'title':'EDGE', 'url':'https://archive.org/details/Edge_Gaming'},
            {'title':'EDGE', 'url':'https://archive.org/details/edge-magazine-uk'}],
            'page':1,'more':False}) as provider, patch.object(app,'sql',return_value=[
                {'id':11,'url':'https://archive.org.invalid/details/edge-magazine-uk'},
                {'id':12,'url':'https://www.archive.org/details/Edge_Gaming/#top'},
                {'id':13,'url':'https://archive.org/details/edge-magazine-uk/supplement'},
                {'id':14,'url':'https://archive.org/details/edge-magazine-uk?q=filtered'},
            ]) as sql:
            response=client.get('/api/indexer/find?q=Edge')
            self.assertEqual(response.status_code,200)
            self.assertEqual([x['source_id'] for x in response.json()['items']],[12,None])
            provider.assert_called_once_with('Edge',1)
            sql.assert_called_once()

    def test_unknown_optional_fields_stay_blank(self):
        self.assertEqual(m.known_year({'year':'unknown','date':'not recorded'}),'')
        self.assertEqual(m.language_names(['zz','und',17,'<not a language>']),[])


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
