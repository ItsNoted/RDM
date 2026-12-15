import json
import os
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'app'))
from fastapi import FastAPI
from fastapi.testclient import TestClient

import comic_catalog
import comics

class OptionalComicCatalogTests(TestCase):
    def test_thumbnails_and_counts(self):
        catalog=comic_catalog.read(comic_catalog.BUNDLE)
        self.assertEqual((len(catalog),sum(len(s['issues']) for s in catalog)),(41, 277))
        for s in catalog:
            self.assertTrue((comic_catalog.BUNDLE.parent / s['cover'].lstrip('/')).read_bytes().startswith(b'RIFF'))
            self.assertEqual(s['cover'],f"/static/comic-catalog-covers/{s['slug']}.webp")
            self.assertEqual(comic_catalog.cover_for(s),'' if s['slug'] in comic_catalog.INITIALS_ONLY_SLUGS else s['cover'])
        self.assertEqual({s['catalog_id'] for s in catalog if s['slug'] in comic_catalog.INITIALS_ONLY_SLUGS},set(range(64,71)))

    def test_game_runs_are_complete_and_do_not_repeat_existing_pdf_urls(self):
        catalog=comic_catalog.read(comic_catalog.BUNDLE)
        expected={'left-4-dead-the-sacrifice': (36,4),
                  'world-of-warcraft-recent-digital-comics': (37,4),
                  'overwatch-recent-digital-comics': (38,40)}
        old_urls={i['url'] for s in catalog if s['slug'] not in expected for i in s['issues']}
        runs={s['slug']:s for s in catalog if s['slug'] in expected}
        self.assertEqual(set(runs),set(expected))
        for slug, (catalog_id, count) in expected.items():
            series=runs[slug]
            self.assertEqual(series['catalog_id'],catalog_id)
            self.assertTrue(series['optional'])
            self.assertEqual([i['issue_number'] for i in series['issues']],list(range(1,count+1)))
            self.assertFalse(any(i['url'] in old_urls for i in series['issues']))

    def test_recent_runs_match_published_editions(self):
        catalog=comic_catalog.read(comic_catalog.BUNDLE)
        by_slug={s['slug']:s for s in catalog}
        brothers=by_slug['brothers-keeper']
        self.assertEqual([i['edition'] for i in brothers['issues']],
                         ['Prologue', 'Act 1', 'Act 2', 'Act 3', 'Act 4'])
        self.assertEqual([i['pages'] for i in brothers['issues']], [9, 13, 12, 12, 12])
        negation=by_slug['futures-guardian-negation']
        self.assertEqual([i['issue_number'] for i in negation['issues']], [25, 26, 27, 28])
        self.assertEqual([i['pages'] for i in negation['issues']], [32, 28, 30, 50])
        bestiary=by_slug['bestiary-chronicles']
        self.assertEqual([i['issue_number'] for i in bestiary['issues']], list(range(1,6)))
        self.assertEqual([i['pages'] for i in bestiary['issues']], [40, 40, 52, 34, 78])
        urls=[i['url'] for s in catalog for i in s['issues']]
        self.assertEqual(len(urls),len(set(urls)))

    def test_optional_files_do_not_duplicate_starter_or_curated_files(self):
        app = comic_catalog.BUNDLE.parent
        bundled = json.loads((app / 'comic-pdf-sources.json').read_text())
        curated = comic_catalog.read(comic_catalog.CBR_BUNDLE, cbr=True)
        existing = {i['url'] for s in bundled + curated for i in s['issues']}
        optional = comic_catalog.read(comic_catalog.BUNDLE)
        urls = {i['url'] for s in optional for i in s['issues']}
        self.assertFalse(existing & urls)
        sabzi = next(s for s in optional if s['slug'] == 'sabzi-squad')
        self.assertEqual([i['pages'] for i in sabzi['issues']], [93] * 9)
        self.assertEqual(sabzi['hosts'], ['forgebyte.app'])

    def test_every_starter_has_real_local_cover_art(self):
        self.assertEqual(len(comic_catalog.RESERVED),12)
        for slug in comic_catalog.RESERVED:
            url=comic_catalog.starter_cover(slug)
            self.assertTrue(url.endswith('/'+slug+'.webp'))
            data=(comic_catalog.BUNDLE.parent / url.lstrip('/')).read_bytes()
            self.assertEqual(data[:4],b'RIFF')
            self.assertEqual(data[8:12],b'WEBP')

    def test_explicit_add_indexes_without_downloads(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            (path/'data').mkdir()
            app=FastAPI()
            with patch.dict(os.environ, {'RDM_COMICS_ROOT': str(path/'comics')}):
                comics.register(app,path/'data',lambda *_a,**_kw:self.fail('Unexpected network request'),
                                paused=lambda:False,auto_clear=lambda:False)
            client=TestClient(app)
            rows=client.get('/api/comics').json()['series_list']
            row=next(s for s in rows if s['slug']=='starcraft-shadow-wars')
            self.assertFalse(row['added'])
            self.assertEqual(row['count'],12)
            self.assertNotIn('url',row['issues'][0])
            uid=row['issues'][0]['number']
            self.assertEqual(client.post(f'/api/comics/issues/{uid}/save').status_code,404)
            self.assertEqual(client.post('/api/comics/catalog/not-a-source/add').status_code,404)
            for _ in range(2):
                self.assertEqual(client.post('/api/comics/catalog/starcraft-shadow-wars/add').json()['count'],12)
            rows=client.get('/api/comics').json()['series_list']
            self.assertEqual(sum(s['optional'] and s['added'] for s in rows if 'optional' in s),1)
            self.assertEqual(client.get('/api/comics/transfers').json(),[])
            self.assertFalse(any((path/'comics').iterdir()))

    def test_withheld_sources_do_not_reappear_from_a_cached_feed(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            example=comic_catalog.read(comic_catalog.BUNDLE)[0]
            old=deepcopy(example)
            old.update(slug='withheld-example',catalog_id=50,
                       cover='/static/comic-catalog-covers/withheld-example.webp')
            keep=deepcopy(example)
            keep.update(slug='keep-example',catalog_id=250,
                        cover='/static/comic-catalog-covers/keep-example.webp')
            cache=path/'comic-catalog-cache.json'
            cache.write_text(json.dumps({'version':1,'series':[old,keep]}))
            ids={s['catalog_id'] for s in comic_catalog.rows(path)}
            self.assertNotIn(50,ids)
            self.assertIn(250,ids)
            self.assertIsNone(comic_catalog.enable(path,'withheld-example'))
            self.assertEqual(comic_catalog.merge([old],[old]),[])
            self.assertIn('withheld-example',cache.read_text())

    def test_luxplorations_has_all_four_original_english_volumes(self):
        row=next(s for s in comic_catalog.read(comic_catalog.BUNDLE)
                 if s['slug']=='luxplorations-a-universe-of-research')
        self.assertEqual([i['issue_number'] for i in row['issues']],[1,2,3,4])
        self.assertEqual([i['pages'] for i in row['issues']],[27,28,28,28])
        self.assertEqual(row['hosts'],['sciencecomics.uni.lu'])

    def test_recent_catalog_additions_rank_above_the_historical_mixed_batch(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            source=comic_catalog.read(comic_catalog.BUNDLE)[0]
            newest=deepcopy(source)
            newest.update(slug='new-test-source', catalog_id=250,
                          cover='/static/comic-catalog-covers/new-test-source.webp',
                          run_year=1930)
            (path/'comic-catalog-cache.json').write_text(json.dumps({'version':1,'series':[newest]}))
            app=FastAPI()
            with patch.dict(os.environ, {'RDM_COMICS_ROOT': str(path/'comics'),
                                         'RDM_CATALOG_AUTO_CHECK': '0'}):
                comics.register(app,path,lambda *_a,**_kw:self.fail('Unexpected network request'),
                                paused=lambda:False,auto_clear=lambda:False)
            rows=TestClient(app).get('/api/comics?catalog=1').json()['series_list']
            ids=[s['catalog_id'] for s in rows if s.get('optional')]
            self.assertEqual(ids[0],250)
            self.assertGreater(ids.index(902),ids.index(39))
            self.assertEqual(ids[ids.index(902):ids.index(902)+3],[902,901,38])
            self.assertTrue(all(s.get('optional') for s in rows[:len(ids)]))
            self.assertTrue(all(not s.get('optional') for s in rows[len(ids):]))

    def test_comic_feed_rechecks_only_after_two_hours(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            cache=path/'comic-catalog-cache.json'
            cache.write_text('{}')
            os.utime(cache,(100,100))
            with patch.dict(os.environ, {'RDM_CATALOG_AUTO_CHECK':'1'}), \
                 patch.object(comic_catalog.time,'time',return_value=100), \
                 patch.object(comic_catalog.time,'monotonic',return_value=10) as now, \
                 patch.object(comic_catalog.threading,'Thread') as worker:
                updates=comic_catalog.Updates(path,lambda *_a,**_kw:None)
                now.return_value=7209
                self.assertFalse(updates.kick())
                worker.assert_not_called()
                now.return_value=7210
                self.assertTrue(updates.kick())
                worker.return_value.start.assert_called_once()
                self.assertEqual(updates.next,14410)
                updates.lock.release()

    def test_feed_keeps_previous_sources_and_rejects_unsafe_changes(self):
        current=comic_catalog.read(comic_catalog.BUNDLE)
        first=deepcopy(current[0]); first['catalog_id']=250;first['slug']='new-example';first['cover']='/static/comic-catalog-covers/new-example.webp'
        data=json.dumps({'version':1,'series':[first]}).encode()
        with TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            class Response:
                status_code=200;url=comic_catalog.URL
                def __enter__(self):return self
                def __exit__(self,*a):pass
                def iter_content(self,_):yield data
            def fetch(url,**kwargs):
                self.assertEqual(kwargs['no_redirects'],True)
                if url==comic_catalog.NOTICE_URL:
                    raise OSError('Notice feed unavailable')
                self.assertEqual(url,comic_catalog.URL)
                return Response()
            updater=comic_catalog.Updates(tmp,fetch);updater.lock.acquire();updater.refresh()
            self.assertEqual(len(comic_catalog.feed_rows(tmp)),len(current)+1)
            cache=(tmp/'comic-catalog-cache.json').read_bytes()
            first['issues'][0]['url']='https://127.0.0.1/private.pdf'
            data=json.dumps({'version':1,'series':[first]}).encode()
            updater.lock.acquire();updater.refresh()
            self.assertEqual((tmp/'comic-catalog-cache.json').read_bytes(),cache)
            rival={**current[0],'catalog_id':250}
            with self.assertRaises(ValueError):comic_catalog.merge(current,[rival])
