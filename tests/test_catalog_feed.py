import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import catalog_feed as feed
from source_categories import LABELS

BASE_TIME = datetime(2026, 12,14, 19,tzinfo=timezone.utc).timestamp()
BATCH1 = '2026-12-14T17:00:00Z'
BATCH2 = '2026-12-14T18:00:00Z'
HOST = 'http://localhost'
ORIGIN = {'Origin': HOST}
PASS = 'catalog fixture safe password'


def entry(name='Fixture Gazette',url='https://gazette.publisher.example.com/archive/',batch=BATCH2):
    return dict(name=name,url=url,category='Computing & Gaming',description='Independent games and reviews.',
                scanner=feed.SCANNER,issue_count=42,checked_on='2026-12-14',latest_issue_year=2026,
                catalog_batch=batch)


def body(revision=1,*entries):
    return json.dumps(dict(schema_version=1,revision=revision,entries=list(entries)),separators=(',',':')).encode()


class FixtureResponse:
    status_code=200
    url=feed.URL

    def __init__(self,data,headers=None):
        self.data=data
        self.headers=headers if headers is not None else {}

    def iter_content(self,size):
        for offset in range(0,len(self.data),size):
            yield self.data[offset:offset+size]


class FeedTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'feed.json'
        self.now=BASE_TIME
        self.response=FixtureResponse(body(1,entry()))
        self.calls=[]
        self.store=self.new_store()

    @contextmanager
    def fetch(self,url,**kwargs):
        self.calls.append((url,kwargs))
        if isinstance(self.response,Exception):
            raise self.response
        yield self.response

    def new_store(self):
        return feed.CatalogFeed(self.path,LABELS,self.fetch,lambda:self.now)

    def test_schema_discards_code_and_rejects_bad_public_url_candidates(self):
        url='https://gazette.publisher.example.com/archive/'
        self.assertEqual(feed.publisher_url(url),url)
        for invalid in (
            'http://public.com/issues/', 'https://127.0.0.1/issues/', 'https://[::1]/issues/', 'https://a.local/',
            'https://r.home.arpa/', 'https://0x7f000001/', 'https://example.com:443/a/',
            'https://name:pw@public.com/archive/', 'https://public.com/issues/?token=secret',
            'https://public.com/issues/#page=1', 'https://public.com/issues/../',
            'https://public.com/issues/%2e%2e/', 'https://public.com/only.pdf',
            'https://public.com\\other.com/archive/', 'https://public.com\n/issues/',
            'https://public.com//a', 'https://example.com/a b',
        ):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                feed.validate(body(1,entry(url=invalid)),LABELS,self.now)
        for key,value in (('starter',True),('enabled',False),('pdf_regex','.+'),
                          ('preview_pdfs',['https://bad.com/no.pdf']),('cover_url','https://bad.com/cover'),
                          ('name','<script>'),('description','unsafe\u202estring'),('category','unrecognized'),
                          ('scanner','nested'),('issue_count',True),('checked_on','2026-02-30'),
                          ('latest_issue_year',3000),('catalog_batch','2999-12-14T18:00:00Z')):
            x=entry()
            x[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                feed.validate(body(1,x),LABELS,self.now)
        with self.assertRaises(ValueError):
            feed.validate(body(1,entry(),entry(name='fixture gazette',url='https://other.com/a')),LABELS,self.now)
        with self.assertRaises(ValueError):
            feed.validate(body(1,entry(),entry(name='Other',url='https://www.gazette.publisher.example.com/archive')),LABELS,self.now)
        with self.assertRaises(ValueError):
            feed.validate(b'{"schema_version":1,"schema_version":1,"revision":0,"entries":[]}',LABELS,self.now)

    def test_default_seed_refresh_daily_and_manual_cooldown(self):
        self.assertEqual(self.store.items(),())
        self.assertFalse(self.store.status()['available'])
        self.assertEqual(self.store.refresh(),'updated')
        self.assertEqual(self.calls[0],(feed.URL,dict(timeout=(4,5),same_origin=True,no_redirects=True)))
        self.assertFalse(self.store.items()[0]['starter'])
        self.assertEqual(self.store.items()[0]['kind'],feed.KIND)
        self.now+=5
        self.assertEqual(self.store.refresh(force=True),'unchanged')
        self.now+=feed.MANUAL_COOLDOWN
        self.assertEqual(self.store.refresh(),'unchanged')
        self.assertEqual(len(self.calls),1)
        self.response=FixtureResponse(body(2,entry(),entry('Second','https://second.example.com/issues/')))
        self.assertEqual(self.store.refresh(force=True),'updated')
        self.assertEqual(len(self.store.items()),2)
        self.now+=feed.DAILY
        self.assertEqual(self.store.refresh(),'unchanged')
        self.assertEqual(len(self.calls),3)
        # No cache startup depends on, or enrolls from, an external feed.
        self.assertEqual(json.loads((Path(feed.__file__).with_name('source_catalog_feed.json')).read_text()),feed.EMPTY)

    def test_invalid_snapshot_outage_and_rollback_keep_last_good_across_restart(self):
        self.assertEqual(self.store.refresh(),'updated')
        previous=self.store.items()
        for payload in (b'not json',body(0),body(1,entry(name='Changed')),
                        body(2,dict(entry(),scanner='shell')),b'x'*(feed.MAX_BYTES+1),
                        FixtureResponse(b'{}',{'Content-Length':str(feed.MAX_BYTES+1)}),OSError('offline')):
            self.now+=feed.MANUAL_COOLDOWN
            self.response=FixtureResponse(payload) if isinstance(payload,bytes) else payload
            self.assertEqual(self.store.refresh(force=True),'offline')
            self.assertEqual(self.store.items(),previous)
            self.assertEqual(self.new_store().items(),previous)
            self.assertTrue(self.new_store().status()['stale'])
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
        self.now+=feed.MANUAL_COOLDOWN
        self.response=FixtureResponse(body(2,entry(name='Verified second revision')))
        self.assertEqual(self.store.refresh(force=True),'updated')
        self.assertFalse(self.new_store().status()['stale'])
        self.assertEqual(self.new_store().items()[0]['name'],'Verified second revision')

    def test_atomic_replace_failure_cannot_publish_unpersisted_new_data(self):
        self.assertEqual(self.store.refresh(),'updated')
        before=self.path.read_bytes()
        self.now+=feed.MANUAL_COOLDOWN
        self.response=FixtureResponse(body(2,entry(name='Not persisted')))
        with patch.object(feed.os,'replace',side_effect=OSError('disk test')):
            self.assertEqual(self.store.refresh(force=True),'offline')
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(self.store.items()[0]['name'],'Fixture Gazette')
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_corrupt_cache_uses_empty_optional_catalog_and_network_does_not_block_startup(self):
        self.path.write_text('truncated cache',encoding='utf-8')
        store=self.new_store()
        started,finish=threading.Event(),threading.Event()
        @contextmanager
        def slow_fetch(_url,**_kwargs):
            started.set()
            finish.wait(2)
            yield FixtureResponse(body(1,entry()))
        store.fetch=slow_fetch
        store.start()
        try:
            self.assertTrue(started.wait(1))
            self.assertEqual(store.items(),())
            self.assertEqual(store.refresh(force=True),'busy')
        finally:
            finish.set()
            store.close()
            store._thread.join(2)
        self.assertEqual(store.items()[0]['name'],'Fixture Gazette')

    def test_compiled_scanner_accepts_only_same_origin_whole_direct_pdfs(self):
        src=dict(id=7,name='Fixture Gazette',url=entry()['url'])
        html=BeautifulSoup("""
            <a href="/archive/2026-may.pdf">May 2026</a>
            <a href="/archive/2026-may.pdf#one">May 2026</a>
            <a href="new%20issue.pdf">Download full issue</a>
            <a href="/archive/sample.pdf">Download PDF</a>
            <a href="/archive/issues.pdf">Issue overview</a>
            <a href="/archive/teaser.html">Issue 13</a>
            <a href="/archive/file.pdf?secret=123">Issue 14</a>
            <a href="https://other.domain.net/paper.pdf">Issue 15</a>
            <a href="/%2e%2e/a.pdf">Issue 16</a>
            <a href="http://gazette.publisher.example.com/paper.pdf">Issue 17</a>
        """,'html.parser')
        seen=[]
        self.assertEqual(feed.scan(html,src,lambda *a,**kw:seen.append((a,kw)),lambda _:'2026'),2)
        self.assertEqual([x[0][4] for x in seen],[
            'https://gazette.publisher.example.com/archive/2026-may.pdf',
            'https://gazette.publisher.example.com/archive/new%20issue.pdf'])
        self.assertTrue(all(x[1]['page']==src['url'] for x in seen))

    def test_authenticated_catalog_refresh_and_explicit_latest_batch(self):
        import app as m
        old=entry('Older title','https://older.example.com/archive',BATCH1)
        existing=entry('Existing title','https://configured.example.com/archive/',BATCH2)
        duplicate=entry(m.SOURCE_PACK[0]['name'],m.SOURCE_PACK[0]['url'],BATCH2)
        self.response=FixtureResponse(body(1,old,entry(),existing,duplicate))
        db=self.path.with_name('local.sqlite')
        with patch.object(m,'DB',db),patch.object(m.auth,'path',self.path.with_name('auth.sqlite')), \
             patch.object(m,'archive_catalog_feeds',return_value=()),patch.object(m,'catalog_updates',self.store),patch.object(m,'curated_updates',feed.CatalogFeed(
                 self.path.with_name('v2.json'),LABELS,lambda *a,**kw: (_ for _ in ()).throw(OSError('not served')),version=2)),patch.object(m,'SOURCE_PACK_BY_KEY',{key:{k:v for k,v in x.items() if k not in {'added_on','catalog_batch'}} for key,x in m.SOURCE_PACK_BY_KEY.items()}),patch.object(m,'BUNDLED_HISTORICAL',{}),patch.object(m,'FIELD_STREAM_SOURCE',None),patch.object(m.archive_catalog,'ENTRIES',{}),patch.object(m.la84_soccer,'BATCH','2026-12-14T02:43:30Z'),patch.object(m.initial_scanner,'start'), \
             patch.object(m.initial_scanner,'notify') as notify,patch.object(m.daily_scanner,'start'), \
             patch.dict(os.environ,{'RDM_CATALOG_AUTO_CHECK':'0','RDM_INITIAL_PASSWORD':PASS,'RDM_SECURE_COOKIE':'off'}):
            m.init()
            m.source('Already configured','https://www.configured.example.com/archive','publisher','Computing & Gaming')
            with TestClient(m.app,base_url=HOST,follow_redirects=False) as c:
                self.assertEqual(c.post('/api/sources/catalog/check',headers=ORIGIN).status_code,401)
                self.assertEqual(c.post('/login',headers=ORIGIN,data={'username':'admin','password':PASS}).status_code,303)
                before=c.get('/api/sources/catalog').json()
                self.assertEqual(len(before['items']),len(m.SOURCE_PACK)+2+len(m.archive_catalog.ENTRIES))
                self.assertFalse(before['feed']['available'])
                self.assertEqual(self.calls,[])
                self.assertEqual(c.post('/api/sources/catalog/check',headers={'Origin':'https://another.example.com'}).status_code,403)
                status=c.post('/api/sources/catalog/check',headers=ORIGIN)
                self.assertEqual(status.json()['result'],'updated')
                self.assertEqual(len(self.calls),1)
                self.assertEqual(m.sql('SELECT count(*) AS n FROM sources',one=True)['n'],25)
                self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
                self.assertEqual(m.sql('SELECT id FROM sources WHERE initial_scan_pending=1'),[])
                notify.assert_not_called()
                result=c.get('/api/sources/catalog').json()
                self.assertEqual(len(result['items']),len(m.SOURCE_PACK)+5+len(m.archive_catalog.ENTRIES))
                self.assertEqual(result['latest_batch'],BATCH2)
                newest=[x for x in result['items'] if x['catalog_batch']==BATCH2]
                self.assertEqual({x['name'] for x in newest},{'Fixture Gazette','Existing title'})
                self.assertTrue(all(not x['preview_url'] and not x['cover_url'] for x in newest))
                self.assertTrue(next(x for x in newest if x['name']=='Existing title')['configured_id'])
                self.assertEqual(c.post('/api/sources/catalog/add-all-new',headers=ORIGIN,json={'batch':BATCH1}).status_code,409)
                bulk=c.post('/api/sources/catalog/add-all-new',headers=ORIGIN,json={'batch':BATCH2}).json()
                self.assertEqual((bulk['added'],bulk['queued']),(1,1))
                self.assertEqual(m.sql('SELECT name FROM sources WHERE initial_scan_pending=1'),[{'name':'Fixture Gazette'}])
                self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
                notify.assert_called_once()
                self.assertEqual(c.post('/api/sources/catalog/add-all-new',headers=ORIGIN,json={'batch':BATCH2}).json()['added'],0)
                key=next(x['key'] for x in newest if x['name']=='Fixture Gazette')
                self.assertFalse(c.post('/api/sources/catalog/'+key,headers=ORIGIN).json()['added'])
                self.assertEqual(c.get('/api/state?compact=true').json()['source_pack_total'],len(m.SOURCE_PACK))


if __name__=='__main__':
    unittest.main()
