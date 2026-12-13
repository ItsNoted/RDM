import os, tempfile, unittest, sqlite3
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
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp)/'fresh.sqlite3'):
            m.init()
            self.assertEqual(m.sql('SELECT count(*) AS n FROM sources',one=True)['n'],24)
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            original=m.sql('SELECT id,url FROM sources ORDER BY id LIMIT 1',one=True)
            m.sql('UPDATE sources SET enabled=0 WHERE id=?',(original['id'],))
            self.assertEqual(m.add_source_pack(),dict(added=109,total=133))
            self.assertEqual(m.add_source_pack(),dict(added=0,total=133))
            self.assertEqual(m.sql('SELECT enabled FROM sources WHERE id=?',(original['id'],),True)['enabled'],0)
            self.assertEqual(m.sql('SELECT count(*) AS n FROM issues',one=True)['n'],4)
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            m.init()
            self.assertEqual(m.sql('SELECT count(*) AS n FROM sources',one=True)['n'],133)
    def test_grouping(self):
        a=m.issue(None,'Test Magazine','Issue 1','2024-01','https://example.com/one.pdf'); b=m.issue(None,'test magazine','Issue 2','2024-02','https://example.com/two.pdf'); self.assertEqual(m.sql('SELECT publication_id FROM issues WHERE id=?',(a,),True),m.sql('SELECT publication_id FROM issues WHERE id=?',(b,),True))
    def test_routes(self):
        with signed_in() as c:
            for path in ['/','/discover','/discover/1','/library','/library/1','/downloads','/downloads/1','/admin','/admin/sources','/admin/sources/new','/admin/sources/1','/admin/settings','/issues/new','/issues/1','/issues/1/read','/issues/1/pdf']:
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
