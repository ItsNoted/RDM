import copy
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import fitz
import catalog_feed as feed
from daily_scan import DailyScan
from source_categories import LABELS
from test_catalog_feed import BATCH1, BATCH2, BASE_TIME, HOST, ORIGIN, PASS, entry, body


def curated(name='Curated Gaming', host='catalog.publisher.example.com', size=5):
    source=entry(name,'https://'+host+'/archive')
    source.update(scanner=feed.SCANNER_V2,issue_count=size,latest_issue_year=2026)
    stamps=['2025','2025-12','2026-01-15']
    source['pdf_hosts']=['cdn.publisher.example.com']
    source['issues']=[dict(title=f'Issue {n+1}',date=stamps[n%3],
                           url='https://cdn.publisher.example.com/'+host+f'/issue-{n+1}.PDF') for n in range(size)]
    return source


def railway_modeller(size=5):
    source=curated('Railway Modeller Australia',size=size)
    source['url']=feed.RMA_ARCHIVE
    source['pdf_hosts']=[feed.RMA_PDF_HOST]
    for n,record in enumerate(source['issues']):
        record['url']=f'https://{feed.RMA_PDF_HOST}/download?id=publicFixtureDriveId{n:02}&export=download'
    return source


def manifest(revision,*entries):
    return json.dumps(dict(schema_version=2,revision=revision,entries=entries)).encode()


class Response:
    status_code=200
    def __init__(self,url,data,content_type='application/json'):
        self.url=url
        self.data=data
        self.headers={'Content-Length':str(len(data)),'Content-Type':content_type}

    def iter_content(self,size):
        for n in range(0,len(self.data),size):
            yield self.data[n:n+size]

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()


class CuratedTests(unittest.TestCase):
    def test_generic_publisher_index_accepts_issues_before_2000(self):
        source = curated('Historical Fixture')
        stamps = ['1599', '1899-12', '1900-02-28', '1999-12', '2000']
        for issue, stamp in zip(source['issues'], stamps):
            issue['date'] = stamp
        source['latest_issue_year'] = 2000
        _, entries = feed.validate(manifest(1, source), LABELS, BASE_TIME, version=2)
        self.assertEqual([row.date for row in entries[0]['issues']], stamps)

    def test_shared_worker_automatically_refreshes_curated_but_not_legacy(self):
        first = curated()
        second = curated('Another Curated Source', 'other.publisher.example.com')
        legacy = entry('Legacy source')
        with TemporaryDirectory() as folder:
            for version in (1, 2):
                with self.subTest(version=version):
                    t = [BASE_TIME]
                    started = []
                    records = []
                    filename = Path(folder) / f'feed-{version}.json'

                    def fetch(url, **kwargs):
                        started.append(t[0] - BASE_TIME)
                        if version == 1:
                            raw = body(1, legacy)
                        else:
                            raw = manifest(1, first) if len(started) == 1 else manifest(2, first, second)
                        return Response(url, raw)

                    store = feed.CatalogFeed(filename, LABELS, fetch, lambda: t[0], version=version)
                    deadline = BASE_TIME + 5 * 60
                    stop = Mock()
                    stop.is_set.side_effect = lambda: t[0] > deadline

                    def wait(seconds):
                        self.assertEqual(seconds, 60)
                        records.append((t[0] - BASE_TIME, store.status()['revision'],
                                        {feed.url_key(x['url']) for x in store.items()}))
                        t[0] += seconds

                    stop.wait.side_effect = wait
                    store._stop = stop
                    store._loop()  # The real worker, without a manual refresh or network.
                    self.assertEqual(records[-2][1], 1)
                    if version == 2:
                        self.assertEqual(started, [0, 300])
                        self.assertEqual(records[-1][1], 2)
                        self.assertEqual(records[-1][2] - records[-2][2], {feed.url_key(second['url'])})
                        self.assertEqual(json.loads(filename.read_text())['feed']['revision'], 2)
                    else:
                        self.assertEqual(started, [0])
                        self.assertEqual(records[-1], (300, 1, {feed.url_key(legacy['url'])}))

    def test_curated_manual_cooldown_and_offline_retry_unchanged(self):
        with TemporaryDirectory() as folder:
            t = [BASE_TIME]
            calls = []
            def fetch(url, **kwargs):
                calls.append(t[0])
                if len(calls) == 2:
                    raise OSError('fixture offline')
                return Response(url, manifest(1, curated()))
            store = feed.CatalogFeed(Path(folder) / 'feed.json', LABELS, fetch, lambda: t[0], version=2)
            self.assertEqual(store.refresh(), 'updated')
            t[0] += 29
            self.assertEqual(store.refresh(force=True), 'unchanged')
            t[0] += 1
            self.assertEqual(store.refresh(force=True), 'offline')
            t[0] += 3599
            self.assertEqual(store.refresh(), 'unchanged')
            self.assertEqual(len(calls), 2)
            t[0] += 1
            self.assertEqual(store.refresh(), 'unchanged')  # Valid unchanged revision, fetched again.
            self.assertEqual(len(calls), 3)
            self.assertFalse(store.status()['stale'])

    def test_dlarc_archive_direct_url_and_same_file_mirrors(self):
        source=curated('CQ Amateur Radio')
        source.update(url=feed.CQ_ARCHIVE,latest_issue_year=1945)
        source.pop('pdf_hosts')
        source['issues']=[dict(title=f'Issue {n}',date=f'1945-{n:02}',
            url=f'https://archive.org/download/cq-1-{n}/cq-1-{n}.pdf') for n in range(1,6)]
        feed.validate(manifest(1,source),LABELS,BASE_TIME,2)
        original=source['issues'][0]['url']
        for url in (original,'https://ia800806.us.archive.org/27/items/cq-1-1/cq-1-1.pdf',
                    'https://dn721700.ca.archive.org/0/items/cq-1-1/cq-1-1.pdf'):
            self.assertTrue(feed.dlarc_download_matches(feed.CQ_ARCHIVE,original,url))
        for url in ('https://example.com/27/items/cq-1-1/cq-1-1.pdf',
                    'https://ia800806.us.archive.org/27/items/cq-1-1/other.pdf',
                    'https://ia800806.us.archive.org/27/items/cq-1-2/cq-1-1.pdf',
                    'https://ia800806.us.archive.org/27/items/cq-1-1/cq-1-1.pdf?file=other',
                    'https://ia800806.us.archive.org:80/27/items/cq-1-1/cq-1-1.pdf'):
            self.assertFalse(feed.dlarc_download_matches(feed.CQ_ARCHIVE,original,url))
        for key,value in (('url','https://archive.org/download/other-title/file.pdf'),('date','1944-01')):
            bad=copy.deepcopy(source)
            bad['issues'][0][key]=value
            with self.assertRaises(ValueError):
                feed.validate(manifest(1,bad),LABELS,BASE_TIME,2)

    def test_73_magazine_requires_exact_issue_date_and_holiday_path(self):
        source=curated('73 Magazine')
        source.update(url=feed.SEVENTY_THREE_ARCHIVE,latest_issue_year=2003)
        source.pop('pdf_hosts')
        source['issues']=[
            dict(title='1960 October',date='1960-10',url='https://archive.org/download/73-magazine-1960-10/10_October_1960.pdf'),
            dict(title='1960 November',date='1960-11',url='https://archive.org/download/73-magazine-1960-11/11_November_1960.pdf'),
            dict(title='Holiday 1976',date='1976',url='https://archive.org/download/73Magazineholiday1976/73Magazine197613.pdf'),
            dict(title='2003 August',date='2003-08',url='https://archive.org/download/73-magazine-2003-08/08_August_2003.pdf'),
            dict(title='2003 September',date='2003-09',url='https://archive.org/download/73-magazine-2003-09/09_September_2003.pdf'),
        ]
        feed.validate(manifest(1,source),LABELS,BASE_TIME,2)
        for i,key,value in (
            (0,'date','1960-09'), (0,'date','1960-10-01'),
            (2,'url','https://archive.org/download/73Magazineholiday1976/other.pdf'),
            (2,'date','1976-12'), (4,'url','https://archive.org/download/unrelated/09_September_2003.pdf'),
        ):
            broken=copy.deepcopy(source)
            broken['issues'][i][key]=value
            with self.subTest(i=i,key=key,value=value),self.assertRaises(ValueError):
                feed.validate(manifest(1,broken),LABELS,BASE_TIME,2)

    def test_precise_and_partial_dates_and_explicit_publisher_hosts(self):
        source=curated()
        _,rows=feed.validate(manifest(1,entry('Legacy'),source),LABELS,BASE_TIME,2)
        self.assertEqual([x['kind'] for x in rows],[feed.KIND,feed.KIND_V2])
        self.assertEqual(rows[1]['issues'][0].date,'2025')
        self.assertEqual(rows[1]['issues'][1].date,'2025-12')
        self.assertEqual(rows[1]['issues'][2].date,'2026-01-15')
        self.assertEqual(rows[1]['issues'][0].url,source['issues'][0]['url'])
        self.assertRaises(ValueError,feed.validate,manifest(1,source),LABELS,BASE_TIME)
        for n in (4,feed.MAX_INDEX_ISSUES+1):
            with self.subTest(n=n),self.assertRaises(ValueError):
                feed.validate(manifest(1,curated(size=n)),LABELS,BASE_TIME,2)
        same=curated()
        del same['pdf_hosts']
        for issue in same['issues']:
            issue['url']=issue['url'].replace('cdn.publisher.example.com','catalog.publisher.example.com')
        feed.validate(manifest(1,same),LABELS,BASE_TIME,2)

    def test_counts_keys_duplicates_and_real_calendar(self):
        variants=[]
        for key,value in (('issue_count',4),('issue_count',6),('latest_issue_year',2025),
                          ('issue_count',True),('pdf_hosts',['*.publisher.example.com']),
                          ('pdf_hosts',['https://cdn.publisher.example.com']),('pdf_hosts',['127.0.0.1']),
                          ('pdf_hosts',['cdn.publisher.example.com','cdn.publisher.example.com']),
                          ('executable','noop')):
            variants.append(dict(curated(),**{key:value}))
        for field, values in (
            ('title',['<img>','x'*181,'Sample\u202e']),
            ('date',['0000','2025-13','2026-02-29','2024-02-30','2025-1','2098','2025-04-31']),
            ('url',['http://cdn.publisher.example.com/1.pdf','https://cdn.publisher.example.com:443/1.pdf',
                    'https://cdn.publisher.example.com/1.pdf?signature=invalid',
                    'https://cdn.publisher.example.com/1.pdf#one','https://cdn.publisher.example.com/1.html',
                    'https://other.publisher.example.com/1.pdf','https://user@cdn.publisher.example.com/1.pdf',
                    'https://cdn.publisher.example.com/path/%2E%2E/1.pdf',
                    'https://cdn.publisher.example.com/%252e%252e/1.pdf',
                    'https://cdn.publisher.example.com/%2F1.pdf','https://private.local/1.pdf',
                    'https://cdn.publisher.example.com/%00.pdf'])):
            for value in values:
                bad=curated()
                bad['issues'][0][field]=value
                variants.append(bad)
        bad=curated()
        bad['issues'][0]['url']=bad['issues'][1]['url']
        variants.append(bad)
        bad=curated()
        bad['issues'][0].update(title=bad['issues'][1]['title'],date=bad['issues'][1]['date'])
        variants.append(bad)
        for n,row in enumerate(variants):
            with self.subTest(n=n),self.assertRaises(ValueError):
                feed.validate(manifest(1,row),LABELS,BASE_TIME,2)
        first,second=curated(),curated('Other','other.publisher.example.com')
        second['issues'][0]['url']=first['issues'][0]['url']
        self.assertRaises(ValueError,feed.validate,manifest(1,first,second),LABELS,BASE_TIME,2)

    def test_railway_modeller_public_drive_form_only(self):
        source=railway_modeller()
        _,items=feed.validate(manifest(1,source),LABELS,BASE_TIME,2)
        self.assertEqual(items[0]['issues'][0].url,source['issues'][0]['url'])
        for change in (
            {'url':'https://sites.google.com/view/another/issue'},
            {'url':feed.RMA_ARCHIVE+'/'},
            {'pdf_hosts':['cdn.publisher.example.com']},
            {'pdf_hosts':[]},
        ):
            with self.subTest(change=change),self.assertRaises(ValueError):
                feed.validate(manifest(1,dict(source,**change)),LABELS,BASE_TIME,2)
        valid=source['issues'][0]['url']
        for url in (
            valid.replace('/download?','/download/?'),valid.replace('id=public','id=%70ublic'),
            valid.replace('?id=publicFixtureDriveId00&export=download','?export=download&id=publicFixtureDriveId00'),
            valid+'&confirm=1',valid+'&token=ignored',valid+'#one',
            valid.replace('publicFixtureDriveId00','short'),valid.replace('publicFixtureDriveId00','a'*81),
            valid.replace(feed.RMA_PDF_HOST,'drive.google.com'),
            valid.replace(feed.RMA_PDF_HOST,feed.RMA_PDF_HOST+':443'),
            valid.replace(feed.RMA_PDF_HOST,'admin@'+feed.RMA_PDF_HOST),
        ):
            bad=copy.deepcopy(source)
            bad['issues'][0]['url']=url
            with self.subTest(url=url),self.assertRaises(ValueError):
                feed.validate(manifest(1,bad),LABELS,BASE_TIME,2)

    def test_fixed_endpoint_independent_restart_and_last_good(self):
        with TemporaryDirectory() as d:
            now=BASE_TIME
            row=curated()
            response=Response(feed.URL_V2,manifest(1,row))
            fetch=Mock(side_effect=lambda *a,**kw: response)
            path=Path(d)/'v2.json'
            new=lambda: feed.CatalogFeed(path,LABELS,fetch,lambda:now,version=2)
            store=new()
            self.assertEqual(store.refresh(),'updated')
            fetch.assert_called_once_with(feed.URL_V2,timeout=(4,5),same_origin=True,no_redirects=True)
            self.assertEqual(new().source(row['url']),store.source(row['url']))
            good=store.items()
            with patch('catalog_feed.os.replace',side_effect=OSError('disk')):
                now+=feed.MANUAL_COOLDOWN
                response=Response(feed.URL_V2,manifest(2,row))
                self.assertEqual(store.refresh(force=True),'offline')
                self.assertEqual(new().items(),good)
            for payload in (b'?',manifest(0),manifest(1,dict(row,name='change in place')),
                            b'x'*(feed.MAX_BYTES_V2+1)):
                now+=feed.MANUAL_COOLDOWN
                response=Response(feed.URL_V2,payload)
                self.assertEqual(store.refresh(force=True),'offline')
                self.assertEqual(new().items(),good)
                self.assertTrue(new().status()['stale'])


    def test_computer_entertainer_archival_dates_are_source_scoped(self):
        row = curated('Computer Entertainer')
        row['url'] = feed.COMPUTER_ENTERTAINER_ARCHIVE
        row['latest_issue_year'] = 1990
        for issue, stamp in zip(row['issues'], ('1982', '1982-04', '1986-06', '1989-12', '1990-03')):
            issue['date'] = stamp
        self.assertEqual([i.date for i in feed.validate(manifest(1,row),LABELS,BASE_TIME,2)[1][0]['issues']],
                         ['1982','1982-04','1986-06','1989-12','1990-03'])
        for source, date in ((row['url'],'1981-12'),(row['url'],'1991-01'),
                             (row['url']+'/','1986-06'),('https://others.org/archive','1986-06')):
            candidate = copy.deepcopy(row)
            candidate['url'] = source
            candidate['issues'][0]['date'] = date
            with self.assertRaises(ValueError):
                feed.validate(manifest(1,candidate),LABELS,BASE_TIME,2)

    def test_authenticated_add_scan_update_and_explicit_pdf(self):
        import app as m
        with TemporaryDirectory() as d:
            root=Path(d)
            now=BASE_TIME
            links=[]
            legacy=entry('Direct Legacy','https://legacy.publisher.example.com/archive',BATCH1)
            row=railway_modeller()
            payload=manifest(1,legacy,row)
            with fitz.open() as doc:
                doc.new_page().insert_text((40,40),'Verified fixture issue with ordinary selectable text.')
                pdf=doc.tobytes()
            def fetch(url,**kwargs):
                links.append((url,kwargs))
                if url==feed.URL:
                    return Response(url,body(1,legacy))
                if url==feed.URL_V2:
                    return Response(url,payload)
                if url in {x['url'] for x in row['issues']}:
                    return Response(url,pdf,'application/pdf')
                raise AssertionError('Unexpected publisher traffic: '+url)
            direct=feed.CatalogFeed(root/'v1.json',LABELS,fetch,lambda:now)
            store=feed.CatalogFeed(root/'v2.json',LABELS,fetch,lambda:now,version=2)
            with patch.multiple(m,DB=root/'app.sqlite',ROOT=root/'pdfs',catalog_updates=direct,curated_updates=store,
                                fetch=fetch),patch.object(m,'archive_catalog_feeds',return_value=()),patch.object(m.auth,'path',root/'auth.sqlite'),                  patch.object(m,'SOURCE_PACK_BY_KEY',{key:{k:v for k,v in x.items() if k not in {'added_on','catalog_batch'}} for key,x in m.SOURCE_PACK_BY_KEY.items()}),patch.object(m,'BUNDLED_HISTORICAL',{}),patch.object(m,'FIELD_STREAM_SOURCE',None),patch.object(m.archive_catalog,'ENTRIES',{}),patch.object(m.la84_soccer,'BATCH','2026-12-14T02:43:30Z'),patch.object(m.initial_scanner,'start'),patch.object(m.initial_scanner,'notify') as notify,                  patch.object(m.daily_scanner,'start'),patch.object(m,'schedule_download') as schedule,                  patch.dict(os.environ,{'RDM_CATALOG_AUTO_CHECK':'0','RDM_INITIAL_PASSWORD':PASS,'RDM_SECURE_COOKIE':'off'}):
                m.ROOT.mkdir()
                m.init()
                with TestClient(m.app,base_url=HOST,follow_redirects=False) as c:
                    self.assertEqual(c.post('/api/sources/catalog/check',headers=ORIGIN).status_code,401)
                    self.assertEqual(c.post('/login',headers=ORIGIN,data={'username':'admin','password':PASS}).status_code,303)
                    self.assertEqual(len(c.get('/api/sources/catalog').json()['items']),len(m.SOURCE_PACK)+2+len(m.archive_catalog.ENTRIES))
                    checked=c.post('/api/sources/catalog/check',headers=ORIGIN).json()
                    self.assertEqual(checked['result'],'updated')
                    self.assertEqual([x[0] for x in links],[feed.URL_V2,feed.URL])
                    result=c.get('/api/sources/catalog').json()
                    self.assertEqual(sum(x['name']==legacy['name'] for x in result['items']),1)
                    self.assertEqual(result['latest_batch'],BATCH2)
                    listing=next(x for x in result['items'] if x['name']==row['name'])
                    self.assertNotIn('issues',listing)
                    self.assertEqual(listing['configured_id'],None)
                    self.assertEqual(listing['cover_url'],'')
                    self.assertEqual(m.sql('SELECT count(*) AS n FROM sources',one=True)['n'],24)
                    self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
                    notify.assert_not_called()
                    self.assertEqual(c.post('/api/sources/catalog/add-all-new',headers=ORIGIN,json={'batch':BATCH1}).status_code,409)
                    added=c.post('/api/sources/catalog/add-all-new',headers=ORIGIN,json={'batch':BATCH2}).json()
                    self.assertEqual((added['added'],added['queued']),(1,1))
                    sid=added['source_ids'][listing['key']]
                    self.assertEqual(c.post('/api/sources/catalog/'+listing['key'],headers=ORIGIN).json()['added'],False)
                    m.scan(sid)
                    m.scan(sid)
                    self.assertEqual(len(m.sql('SELECT id FROM issues WHERE source_id=?',(sid,))),5)
                    self.assertEqual(len(links),2)
                    self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
                    notify.assert_called_once()
                    clock=[datetime(2026,12,14,18,tzinfo=timezone.utc)]
                    after=Mock()
                    scheduler=DailyScan(m.sql,m.lock,m.scan,active_urls=set(),now=lambda:clock[0],after_scan=after)
                    scheduler.enabled=True
                    self.assertFalse(scheduler.run_due())
                    self.assertIn(sid,scheduler.eligible_source_ids())
                    self.assertNotIn(sid,scheduler.eligible_source_ids(include_local=False))
                    self.assertNotIn(sid,m._auto_source_ids())
                    m.sql('UPDATE sources SET initial_scan_pending=0 WHERE id=?',(sid,))
                    # Validate real download route, strict transport, and file processing.
                    iid=m.sql('SELECT id FROM issues WHERE url=?',(row['issues'][0]['url'],),True)['id']
                    jid=c.post('/api/download/'+str(iid),headers=ORIGIN).json()['id']
                    schedule.assert_called_once()
                    m.download(*schedule.call_args.args,threading.Event())
                    self.assertEqual(m.sql('SELECT status FROM jobs WHERE id=?',(jid,),True)['status'],'complete')
                    self.assertEqual(links[-1],(row['issues'][0]['url'],dict(no_redirects=True)))
                    self.assertTrue(Path(m.sql('SELECT local_path FROM issues WHERE id=?',(iid,),True)['local_path']).is_file())
                    change=railway_modeller(size=6)
                    change['issues'].pop(1)
                    change['issue_count']=5
                    payload=manifest(2,legacy,change)
                    now+=61
                    self.assertEqual(c.post('/api/sources/catalog/check',headers=ORIGIN).json()['result'],'updated')
                    self.assertEqual(len(m.sql('SELECT id FROM issues WHERE source_id=?',(sid,))),5)
                    clock[0]=datetime(2026,12,14,21,tzinfo=timezone.utc)
                    m.sql("UPDATE sources SET last_scan='' WHERE id=?",(sid,))
                    self.assertTrue(scheduler.run_due())
                    after.assert_not_called()
                    self.assertEqual(scheduler.status()['last_sources_failed'],0)
                    self.assertEqual(len(m.sql('SELECT id FROM issues WHERE source_id=? AND free=1',(sid,))),5)
                    removed=m.sql('SELECT id,free,catalog_only FROM issues WHERE url=?',(row['issues'][1]['url'],),True)
                    self.assertEqual((removed['free'],removed['catalog_only']),(0,1))
                    self.assertEqual(c.post('/api/download/'+str(removed['id']),headers=ORIGIN).status_code,400)
                    self.assertEqual(sum(kw==dict(no_redirects=True) for _,kw in links),1)
                    self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],1)
                    self.assertEqual(c.put(f'/api/sources/{sid}/enabled',headers=ORIGIN,json={'enabled':False}).status_code,200)
                    self.assertNotIn(sid,scheduler.eligible_source_ids())


if __name__=='__main__':
    unittest.main()


class HistoricalLiteraryIndexTests(unittest.TestCase):
    def test_mia_exact_archive_pdf_and_edition_date_boundaries(self):
        bundled = json.loads((Path(feed.__file__).parent/'bundled_historical_magazines.json').read_bytes())
        for row in bundled['entries']:
            archive = row['url']
            first_url = row['issues'][0]['url']
            first = row['issues'][0]['date']
            year = row['latest_issue_year']
            now = datetime.now(timezone.utc).timestamp()
            feed.validate(manifest(7,row),LABELS,now,version=2,_bundled_historical=True)
            with self.assertRaises(ValueError):
                feed.validate(manifest(7,row),LABELS,now,version=2)
            for field,value in (('date',f'{year+1}-01'),('date',first+'-01'),('date',first[:4]),
                                ('date',first[:4]+'-01'),('url',first_url.replace('www.marxists.org','unused.example.com')),
                                ('url',first_url[:-4]+'-hrcover.pdf'),('url',first_url+'?anything=1')):
                bad={**row,'issues':[{**row['issues'][0],field:value},*row['issues'][1:]]}
                with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                    feed.validate(manifest(7,bad),LABELS,now,version=2,_bundled_historical=True)
            with self.assertRaises(ValueError):
                feed.validate(manifest(7,{**row,'url':archive+'-other'}),LABELS,now,version=2,_bundled_historical=True)
