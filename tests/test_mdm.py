import os, tempfile, unittest, sqlite3, threading, time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
TMP=tempfile.TemporaryDirectory(); os.environ['MDM_DATA']=TMP.name+'/data'; os.environ['MDM_STORAGE_ROOT']=TMP.name+'/magazines'
os.environ['RDM_INITIAL_PASSWORD']='fixture log in password'
os.environ['RDM_SECURE_COOKIE']='off'
import app as m

@contextmanager
def signed_in():
    with TestClient(m.app, base_url='http://localhost') as client:
        response = client.post('/login', headers={'Origin': 'http://localhost'},
                               data={'username':'admin','password':'fixture log in password'},
                               follow_redirects=False)
        assert response.status_code == 303 and response.headers['location'] == '/', response.text
        yield client

class TestMDM(unittest.TestCase):
    def test_sources_seed_once(self):
        before=m.sql('SELECT id,url FROM sources'); m.init(); self.assertEqual(before,m.sql('SELECT id,url FROM sources')); self.assertGreaterEqual(len(before),19)
    def test_fresh_install_and_opt_in_source_pack(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp)/'fresh.sqlite3'), patch.object(m, 'DATA', Path(tmp)):
            m.init()
            self.assertEqual(m.sql('SELECT count(*) AS n FROM sources',one=True)['n'],24)
            configured = m.sql('SELECT name,kind,enabled FROM sources')
            self.assertEqual({r['kind'] for r in configured},
                             {'web','raspberrypi','publisher','publisher_nested'})
            self.assertTrue(all(r['enabled'] for r in configured))
            self.assertTrue({'Free Car Mag','HispaBrick Magazine','The Flyline','PCA Club Racer'}
                            <= {r['name'] for r in configured})
            self.assertEqual({x['name'] for x in m.SOURCE_PACK if x['kind']=='public_archive'},
                             {'Biodiversity Heritage Library'})
            self.assertTrue(all(not x['starter'] for x in m.SOURCE_PACK if x['kind'] in {'public_archive','modernist'}))
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            original=m.sql('SELECT id,url FROM sources ORDER BY id LIMIT 1',one=True)
            m.sql('UPDATE sources SET enabled=0 WHERE id=?',(original['id'],))
            added=m.add_source_pack()
            self.assertEqual((added['added'],added['total']),(len(m.SOURCE_PACK)-24,len(m.SOURCE_PACK)))
            self.assertGreater(added['queued'],0)
            self.assertEqual(m.sql("SELECT COUNT(*) AS n FROM sources WHERE initial_scan_pending=1 AND status='Queued'",one=True)['n'],added['queued'])
            self.assertEqual(m.add_source_pack(),dict(added=0,queued=0,total=len(m.SOURCE_PACK)))
            self.assertEqual(m.sql('SELECT enabled FROM sources WHERE id=?',(original['id'],),True)['enabled'],0)
            self.assertEqual({r['publication'] for r in m.sql('SELECT publication FROM issues')},
                             {'NASA Spinoff','The MagPi','Earth Is Blue','Library of Congress Magazine','Free Car Mag'})
            self.assertEqual(m.sql("SELECT COUNT(*) AS n FROM issues WHERE coalesce(local_path,'')<>''",one=True)['n'],0)
            self.assertFalse(list(Path(tmp).rglob('*.pdf')))
            self.assertFalse(list(Path(tmp).rglob('*.cbz')))
            import comic_pdf
            curated=(*m.comic_catalog.rows(Path(tmp)),*comic_pdf.rows(Path(tmp)))
            self.assertEqual({s['slug'] for s in curated if m.comic_catalog.enabled(Path(tmp),s)},
                             {'astrobiology-graphic-histories','moose-kid-comics','overwatch-london-calling','spiral-accord-book-one'})
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            m.init()
            self.assertEqual(m.sql('SELECT count(*) AS n FROM sources',one=True)['n'],len(m.SOURCE_PACK))
    def test_new_sources_queue_only_eligible_and_resume_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'initial.sqlite3'), patch.object(m,'validate_url'):
            m.init()
            self.assertFalse(m.sql('SELECT id FROM sources WHERE initial_scan_pending=1'))
            first=m.add_source(m.SourceIn(name='Fixture Publisher',url='https://example.com/archive',kind='publisher',category='Computing & Gaming'))
            second=m.add_source(m.SourceIn(name='Skip before start',url='https://example.com/archive2',kind='web',category='Computing & Gaming'))
            direct=m.add_source(m.SourceIn(name='Direct Fixture',url='https://example.com/one.pdf',kind='direct',category='Computing & Gaming'))
            catalog=m.add_source(m.SourceIn(name='Catalog Fixture',url='https://www.pdfmagaz.in/fixture',kind='web',category='Computing & Gaming'))
            self.assertTrue(first['queued'])
            self.assertTrue(second['queued'])
            self.assertFalse(direct['queued'])
            self.assertFalse(catalog['queued'])
            self.assertEqual(len(m.sql('SELECT id FROM issues WHERE source_id=?',(direct['id'],))),1)
            m.set_source_enabled(second['id'],m.SourceEnabled(enabled=False))
            m.set_source_enabled(second['id'],m.SourceEnabled(enabled=True))
            m.sql("UPDATE sources SET status='Scanning' WHERE id=?",(first['id'],))
            m.init()
            self.assertEqual(m.sql("SELECT id FROM sources WHERE status='Queued'"),[{'id':first['id']}])
            scheduled=[True]
            seen=[]
            def scan(sid):
                seen.append(sid)
                m.issue(sid,'Fixture Publisher','Issue 1','2025','https://example.com/full.pdf')
                m.sql("UPDATE sources SET status='1 PDF links found' WHERE id=?",(sid,))
            worker=m.initial_scan.InitialScan(m.sql,m.lock,scan,lambda:scheduled[0])
            self.assertFalse(worker.run_next())
            scheduled[0]=False
            self.assertTrue(worker.run_next())
            self.assertFalse(worker.run_next())
            self.assertEqual(seen,[first['id']])
            self.assertEqual(m.sql('SELECT id FROM sources WHERE initial_scan_pending=1'),[])
            self.assertEqual(m.sql('SELECT COUNT(*) AS n FROM jobs',one=True)['n'],0)

    def test_shopnotes_add_accepts_legacy_catalog_category(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'shopnotes.sqlite3'), \
                patch.object(m,'feed_catalog_items',return_value=()), patch.object(m.initial_scanner,'notify'):
            m.init()
            entries=m.catalog_entries()
            key=next(k for k,v in entries.items() if v['url']=='https://archive.org/details/ShopNotesMag')
            self.assertEqual(entries[key]['category'],'Business & Trades')
            entries[key]=dict(entries[key],category='Woodworking')
            with patch.object(m,'catalog_entries',return_value=entries):
                result=m.add_catalog_source(key)
                self.assertTrue(result['added'])
                self.assertEqual(m.sql('SELECT category FROM sources WHERE id=?',(result['id'],),True),
                                 {'category':'Business & Trades'})
                self.assertFalse(m.add_catalog_source(key)['added'])

    def test_bundled_source_can_be_added_individually_without_overwrite(self):
        # This test counts the bundled catalog, not the separate updating feeds.
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'catalog.sqlite3'), \
                patch.object(m,'feed_catalog_items',return_value=()), \
                patch.object(m.initial_scanner,'notify') as notify:
            m.init()
            items=m.source_catalog()['items']
            self.assertTrue(all(x['description'] and x['checked_on'] and x['issue_count']>0 for x in items))
            available=[x for x in items if not x['configured_id']]
            self.assertEqual(len(available),len(m.SOURCE_PACK)-24+1+len(m.archive_catalog.ENTRIES)+len(m.BUNDLED_HISTORICAL)+2)
            self.assertEqual(sum(row["name"]=="Field & Stream" for row in available),1)
            self.assertEqual({x['name']:x['issue_count'] for x in available if x['url'] in m.BUNDLED_HISTORICAL},
                             {'The Liberator':78,'New Masses':55})
            candidate=next(x for x in available if x['kind']=='publisher')
            result=m.add_catalog_source(candidate['key'])
            self.assertTrue(result['added'])
            self.assertTrue(result['queued'])
            self.assertEqual(sum(x['configured_id'] is None for x in m.source_catalog()['items']),len(m.SOURCE_PACK)-25+1+len(m.archive_catalog.ENTRIES)+len(m.BUNDLED_HISTORICAL)+2)
            self.assertEqual(m.sql("SELECT id FROM sources WHERE status='Queued'"),[{'id':result['id']}])
            m.set_source_enabled(result['id'],m.SourceEnabled(enabled=False))
            repeat=m.add_catalog_source(candidate['key'])
            self.assertEqual(repeat,{'id':result['id'],'added':False,'queued':False})
            self.assertEqual(m.sql('SELECT enabled FROM sources WHERE id=?',(result['id'],),True)['enabled'],0)
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            notify.assert_called_once()
            with self.assertRaises(m.HTTPException) as exc:
                m.add_catalog_source('not-a-source-key')
            self.assertEqual(exc.exception.status_code,404)

    def test_add_all_new_is_idempotent_and_retains_existing_settings(self):
        dated='2026-12-23T10:05:00Z'
        def entry(name, batch=None, day=None, kind='publisher'):
            return dict(name=name,url='https://example.org/'+name,kind=kind,category='Computing & Gaming',
                        starter=False,enabled=True,catalog_batch=batch,added_on=day)
        pack={'keep':entry('keep',dated),'first':entry('first',dated),'second':entry('second',dated),
              'older':entry('older',day='2026-12-23'),'direct':entry('direct',dated,kind='direct')}
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'bulk.sqlite3'), patch.object(m,'SOURCE_PACK_BY_KEY',pack), patch.object(m.initial_scanner,'start'), patch.object(m.initial_scanner,'notify') as notify, patch.object(m.daily_scanner,'start'):
            m.init()
            keep=m.source('Customized',pack['keep']['url'],'publisher','Science & Technology')
            m.set_source_enabled(keep,m.SourceEnabled(enabled=False))
            original=m.sql('SELECT * FROM sources WHERE id=?',(keep,),True)
            with TestClient(m.app,base_url='http://localhost') as guest:
                self.assertEqual(guest.post('/api/sources/catalog/add-all-new',json={'batch':dated}).status_code,401)
            with signed_in() as client:
                path='/api/sources/catalog/add-all-new'
                self.assertEqual(client.post(path,json={'batch':'2026-12-23'}).status_code,409)
                response=client.post(path,json={'batch':dated})
                self.assertEqual(response.status_code,200,response.text)
                added=response.json()
                self.assertEqual((added['added'],added['queued']),(3,2))
                self.assertEqual(added['source_ids']['keep'],keep)
                self.assertNotIn('older',added['source_ids'])
                self.assertIsNone(m.sql('SELECT id FROM sources WHERE url=?',(pack['older']['url'],),True))
                self.assertEqual(m.sql('SELECT * FROM sources WHERE id=?',(keep,),True),original)
                repeat=client.post(path,json={'batch':dated}).json()
                self.assertEqual(repeat,{'added':0,'queued':0,'source_ids':added['source_ids']})
                self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            notify.assert_called_once()

    def test_initial_scan_cadence_serializes_outbound_source_work(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'paced.sqlite3'):
            m.init()
            second=m.source('Older fixture','https://example.org/first','publisher','Computing & Gaming',queue_initial=True)
            first=m.source('Newest fixture','https://example.org/second','publisher','Computing & Gaming',queue_initial=True)
            self.assertGreater(first,second)
            manual=m.source('Manual fixture','https://example.org/manual','publisher','Computing & Gaming')
            entered=threading.Event()
            release=threading.Event()
            done=threading.Event()
            log=[]
            def mock_scan(sid):
                log.append(('start',sid,time.monotonic()))
                if sid==first:
                    entered.set()
                    release.wait(5)
                m.sql("UPDATE sources SET status='1 PDF links found' WHERE id=?",(sid,))
                log.append(('end',sid,time.monotonic()))
                if sid==second: done.set()
            worker=m.initial_scan.InitialScan(m.sql,m.lock,mock_scan,lambda:False)
            worker.start()
            try:
                self.assertTrue(entered.wait(4))
                for start in (lambda:m.scan_source(manual),m.scan_all):
                    with self.assertRaises(m.HTTPException) as ex:
                        start()
                    self.assertEqual(ex.exception.status_code,409)
                self.assertEqual([(step,sid) for step,sid,_ in log],[('start',first)])
                release.set()
                self.assertTrue(done.wait(5))
                self.assertEqual([(step,sid) for step,sid,_ in log],[
                    ('start',first),('end',first),('start',second),('end',second)])
                self.assertGreaterEqual(log[2][2]-log[1][2],0.95)
                self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            finally:
                release.set()
                worker.close()
                worker.thread.join(3)

    def test_initial_scan_waits_for_manual_scan_batch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'manual.sqlite3'):
            m.init()
            new=m.source('New publisher','https://example.org/new','publisher','Computing & Gaming',queue_initial=True)
            old=m.source('Old publisher','https://example.org/old','publisher','Computing & Gaming')
            m.sql("UPDATE sources SET status='Queued' WHERE id=?",(old,))
            worker=m.initial_scan.InitialScan(m.sql,m.lock,lambda sid: self.fail('Started during a manual batch'),lambda:False)
            self.assertFalse(worker.run_next())
            self.assertEqual(m.sql('SELECT status FROM sources WHERE id=?',(new,),True)['status'],'Queued')

    def test_grouping(self):
        a=m.issue(None,'Test Magazine','Issue 1','2024-01','https://example.com/one.pdf'); b=m.issue(None,'test magazine','Issue 2','2024-02','https://example.com/two.pdf'); self.assertEqual(m.sql('SELECT publication_id FROM issues WHERE id=?',(a,),True),m.sql('SELECT publication_id FROM issues WHERE id=?',(b,),True))
    def test_routes(self):
        with signed_in() as c:
            for path in ['/','/discover','/discover/1','/library','/library/1','/downloads','/downloads/1','/admin','/admin/sources','/admin/sources/new','/admin/sources/catalog','/admin/sources/1','/admin/settings','/issues/new','/issues/1','/issues/1/read','/issues/1/pdf']:
                r=c.get(path); self.assertEqual(r.status_code,200,path); self.assertIn('Reading Discovery Manager',r.text)
            state=c.get('/api/state').json(); self.assertTrue(state['publications']); self.assertGreaterEqual(len(state['sources']),19)
    def test_publisher_cards(self):
        sid=m.source('Fixture Archive','https://example.org/archive','publisher','Computing & Gaming'); s=m.sql('SELECT * FROM sources WHERE id=?',(sid,),True)
        doc=BeautifulSoup('<article><h3>Issue 1 January 2025</h3><img src="/cover.jpg"><a href="/issue1.pdf">Download PDF</a></article><article><h3>Issue 2 February 2025</h3><a href="/issue2.pdf">PDF</a></article>','html.parser')
        self.assertEqual(m.publisher_scan(s,doc,s['url']),2); rows=m.sql('SELECT * FROM issues WHERE source_id=?',(sid,)); self.assertEqual(len(rows),2); self.assertEqual(rows[0]['publication_id'],rows[1]['publication_id']); self.assertEqual(rows[0]['cover'],'https://example.org/cover.jpg'); self.assertEqual(rows[0]['date'],'2025-01')
    def test_catalog_only_not_downloadable(self):
        iid=m.issue(None,'Fixture Title','Issue 1','','https://example.org/listing',page='https://example.org/listing',catalog_only=True)
        with signed_in() as c: self.assertEqual(c.post(f'/api/download/{iid}').status_code,400)
    def test_legacy_migration(self):
        old=m.DB; path=Path(TMP.name)/'old.sqlite3'
        with sqlite3.connect(path) as c:
            c.executescript('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT); INSERT INTO settings VALUES("seeded","yes"); CREATE TABLE issues(id INTEGER PRIMARY KEY,source_id INTEGER,publication TEXT,title TEXT,date TEXT,url TEXT UNIQUE,cover TEXT,page TEXT,description TEXT,local_path TEXT DEFAULT "",size INTEGER DEFAULT 0,pages INTEGER DEFAULT 0,body TEXT DEFAULT ""); INSERT INTO issues(id,publication,title,url,local_path) VALUES(42,"Old Title","Issue 1","https://example.org/old.pdf","/keep/old.pdf");')
        try:
            m.DB=path; m.init(); row=m.sql('SELECT * FROM issues WHERE id=42',one=True); self.assertTrue(row['publication_id']); self.assertEqual(row['local_path'],'/keep/old.pdf'); self.assertEqual(row['catalog_only'],0)
        finally: m.DB=old
    def test_freemagazines_catalog_only(self):
        sid=m.source('Free Magazines PDF','https://freemagazinespdf.com/','freemagazinespdf')
        src=m.sql('SELECT * FROM sources WHERE id=?',(sid,),True)
        doc=BeautifulSoup('<article><h2><a href="/fixture-magazine-july-2026/">Fixture Magazine – July 2026</a></h2><img src="/cover.jpg"><a href="https://example.com/file.pdf">Download PDF</a></article><h2><a href="/about-us/">About us</a></h2>','html.parser')
        self.assertEqual(m.discover_freemagazinespdf(src,doc,src['url']),1)
        self.assertEqual(m.discover_freemagazinespdf(src,doc,src['url']),0)
        row=m.sql('SELECT * FROM issues WHERE source_id=?',(src['id'],),True)
        self.assertEqual((row['publication'],row['title'],row['date'],row['catalog_only'],row['free'],row['rights']),('Fixture Magazine','July 2026','2026-07',1,0,''))
        self.assertEqual(row['cover'],'https://freemagazinespdf.com/cover.jpg')
        with signed_in() as c:
            self.assertEqual(c.post('/api/download/'+str(row['id'])).status_code,400)
            self.assertEqual(c.get('/api/indexer',params={'source_id':src['id'],'tag':'unknown','q':'fixture'}).json()['total'],1)
            self.assertEqual(c.get('/api/indexer',params={'source_id':src['id'],'tag':'free'}).json()['total'],0)
    def test_archive_rights_and_index(self):
        self.assertFalse(m.archives.rights({'rights':'Not in the public domain'}))
        self.assertFalse(m.archives.rights({'rights':'No known copyright'}))
        self.assertTrue(m.archives.rights({'licenseurl':'https://creativecommons.org/publicdomain/mark/1.0/'}))
        iid=m.issue(None,'Historical fixture','Issue 1','1925','https://example.org/historical.pdf',rights='Fixture public domain')
        with signed_in() as c:
            for path in ('/public-domain','/public-domain/search','/indexer','/indexer/remote'):
                self.assertEqual(c.get(path).status_code,200)
            for tag in ('free','public-domain'):
                result=c.get('/api/indexer',params={'tag':tag,'q':'Historical fixture'}).json()
                self.assertEqual(result['total'],1); self.assertEqual(result['items'][0]['id'],iid)
            self.assertEqual(c.get('/api/indexer',params={'limit':101}).status_code,400)
if __name__=='__main__': unittest.main()
