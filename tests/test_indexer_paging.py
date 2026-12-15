import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_mdm import m, signed_in


class IndexerPagingTests(unittest.TestCase):
    def test_deferred_and_count_only_match_legacy_order_and_literal_search(self):
        with tempfile.TemporaryDirectory() as d, patch.object(m,'DB',Path(d)/'indexer.sqlite3'):
            m.init()
            sid=m.source('Fixture Source Name','https://example.org/indexer-fixtures','publisher','Computing & Gaming')
            path=Path(d)/'saved.pdf'
            path.write_bytes(b'%PDF-file')
            ids=[]
            for n,title in enumerate(('A_100%','Second','Third','Fourth','Fifth')):
                iid=m.issue(sid, 'Ä Fixture',title,'2022-08',f'https://example.org/t{n}.pdf',
                            description='cross field',rights='public domain' if n==2 else '')
                ids.append(iid)
                m.sql('UPDATE issues SET body=?,free=?,catalog_only=?,local_path=? WHERE id=?',
                      ('shared LONG_100% Élan',int(n%2==0),int(n==4),str(path) if n==0 else '',iid))
            with signed_in() as c:
                def get(**kw):
                    r=c.get('/api/indexer',params={'source_id':sid,**kw})
                    self.assertEqual(r.status_code,200,r.text)
                    return r.json()
                for query,expected in (('LONG_100%',5),('g_1',5),('LONGx100',0),('field shared',5),
                    ('% Élan Fixture Source',5),('élan',0),('Élan',5),('A_100%',1),('A%100%',0),
                    ('Ä f',5),('ä f',0),('',5)):
                    for sort in ('new','old','az'):
                        for page in (1,2,5):
                            with self.subTest(query=query,sort=sort,page=page):
                                p=dict(q=query,sort=sort,page=page,limit=2,lo=2022,hi=2022)
                                original=get(**p)
                                deferred=get(**p,count='deferred')
                                self.assertEqual(original['total'],expected)
                                self.assertEqual(get(**p,count='only'),{'total':expected})
                                self.assertEqual(deferred['items'],original['items'])
                                self.assertIsNone(deferred['total'])
                                self.assertEqual(deferred['has_more'],page*2<expected)
                self.assertEqual([x['id'] for x in get(sort='new')['items']],ids[::-1])
                self.assertEqual([x['id'] for x in get(sort='old')['items']],ids)
                self.assertEqual(get(q='A_100%',count='deferred')['items'][0]['downloaded'],True)
                self.assertEqual(get(tag='free')['total'],2)
                self.assertEqual(get(tag='public-domain',count='only')['total'],1)
                self.assertEqual(get(tag='unknown')['total'],2)
                # Without a source filter, exercise both the shallow ranked probe
                # and its exact fallback on a rare term and deep offsets.
                for q in ('shared','A_100%','nonexistent probe term'):
                    for sort in ('new','old','az'):
                        for page in (1,2,300):
                            args={'q':q,'sort':sort,'page':page,'limit':2}
                            original=c.get('/api/indexer',params=args).json()
                            fast=c.get('/api/indexer',params={**args,'count':'deferred'}).json()
                            self.assertEqual(fast['items'],original['items'])
                            self.assertEqual(fast['has_more'],page*2<original['total'])
                self.assertEqual(c.get('/api/indexer?count=unknown').status_code,400)
                m.sql('UPDATE sources SET name=? WHERE id=?',('Renamed Source',sid))
                m.sql('UPDATE issues SET body=? WHERE id=?',('new BODY only',ids[0]))
                self.assertEqual(get(q='renamed source',count='only')['total'],5)
                self.assertEqual(get(q='new body',count='deferred')['items'][0]['id'],ids[0])
