from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_mdm import m, signed_in


class ViewState(TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.root = Path(tmp)
        covers = self.root / 'covers'
        covers.mkdir()
        self.enterContext(patch.object(m, 'DB', self.root / 'state.sqlite3'))
        self.enterContext(patch.object(m, 'COVERS', covers))
        for worker in (m.initial_scanner, m.daily_scanner, m.catalog_updates, m.curated_updates):
            self.enterContext(patch.object(worker, 'start'))
        m.init()
        self.sid = m.source('Fixture Books', 'https://example.com/source', 'web', 'Computing & Gaming')
        self.other = m.source('Unrelated Source', 'https://example.com/another-source', 'web', 'Computing & Gaming')
        self.saved = self.add(self.sid, 'A Fixture', 1, '2024')
        self.new = self.add(self.other, 'A Fixture', 2, '2025')
        self.public = self.add(self.other, 'A Fixture', 3, '1922', rights='Public domain')
        self.unrelated = self.add(self.other, 'Different Fixture', 4, '2025')
        self.pid = m.sql('SELECT publication_id FROM issues WHERE id=?', (self.saved,), True)['publication_id']
        self.path = self.root / 'test.pdf'
        self.path.touch()
        m.sql("UPDATE issues SET local_path=?,size=512 WHERE id=?", (str(self.path), self.saved))
        m.sql("UPDATE issues SET body='distinctive keyword' WHERE id in (?,?)", (self.new, self.unrelated))
        self.job = m.sql("INSERT INTO jobs(issue_id,status) VALUES(?,'processing')", (self.new,))
        self.old_job = m.sql("INSERT INTO jobs(issue_id,status) VALUES(?,'failed')", (self.saved,))

    def add(self, sid, name, number, date, **extra):
        return m.issue(sid, name, f'Issue {number}', date, f'https://example.com/{number}.pdf', **extra)

    def test_overview_indexes_migrate_existing_database_and_keep_results(self):
        from unittest.mock import patch
        names = ('idx_issues_insights','idx_issues_insights_job','idx_issues_overview')
        for name in names:
            m.sql('DROP INDEX '+name)
        m.init()
        m.init()
        for name in names:
            self.assertEqual(m.sql("SELECT count(*) AS n FROM sqlite_master WHERE type='index' AND name=?",(name,),True)['n'],1)
        m.sql("UPDATE issues SET body=? WHERE id=?",('large text '*50000+'body-only-needle',self.saved))
        with patch.object(m.public_catalog_art,'get',return_value={}):
            view = m.build_discover_titles('',False,None,include_remote_art=False)
        fixture=next(t for t in view['titles'] if t['id']==self.pid)
        self.assertEqual((fixture['count'],fixture['saved']),(2,1))
        summary=m.library_title_summaries()
        self.assertEqual((summary['saved'],summary['saved_bytes']),(1,512))
        self.assertEqual(m.library_title_summaries('body-only-needle')['titles'][0]['id'],self.pid)
        grouped=m.missing_catalog_snapshot(('test',), (m.catalog_feed.url_key('https://example.com/source'),))
        self.assertEqual(grouped[self.pid]['saved'],1)
        m.missing_catalog_snapshot.cache_clear()

    def test_page_scopes_and_auth(self):
        with TestClient(m.app, base_url='http://localhost') as guest:
            self.assertEqual(guest.get('/api/activity').status_code, 401)
            self.assertEqual(guest.get('/api/state?scope=issue&item=1').status_code, 401)
        with signed_in() as client:
            def state(scope, item=0):
                r = client.get('/api/state', params={'scope':scope, 'item':item})
                self.assertEqual(r.status_code, 200, r.text)
                return r.json()

            ids = lambda rows: {row['id'] for row in rows}
            for scope in ('meta', 'sources', 'source', 'index', 'downloads'):
                self.assertEqual(state(scope)['issues'], [], scope)
            self.assertEqual(state('meta')['publications'], [])
            self.assertEqual(state('meta')['sources'], [])
            self.assertEqual(ids(state('meta')['jobs']), {self.job})
            self.assertEqual(ids(state('downloads')['jobs']), {self.job,self.old_job})
            self.assertEqual(ids(state('downloads',self.old_job)['jobs']), {self.old_job})
            self.assertEqual(ids(state('issue',self.new)['issues']), {self.new})
            self.assertEqual(ids(state('publication',self.pid)['issues']), {self.saved,self.new,self.public})
            self.assertEqual(ids(state('library')['issues']), {self.saved,self.new,self.public})
            self.assertEqual(ids(state('updates')['issues']), {self.saved,self.new,self.public})
            self.assertEqual(ids(state('files')['issues']), {self.saved})
            self.assertNotIn(self.public,ids(state('discover')['issues']))
            self.assertEqual(ids(state('public')['issues']), {self.public})
            self.assertEqual(state('source',self.sid)['source_titles'],
                             [{'id':self.pid,'name':'A Fixture','n':1,'public':1}])
            self.assertIn({'source_id':self.sid,'n':1}, state('sources')['source_counts'])
            self.assertEqual(client.get('/api/search',params=dict(q='distinctive',scope='publication',
                                                                  item=self.pid)).json(),[self.new])
            self.assertGreater(len(client.get('/api/state').json()['issues']),3)

    def test_discover_issue_listing_reuses_the_title_grid_catalog_cover(self):
        title = 'Electronic Gaming Monthly'
        issue = self.add(self.sid, title, 168, '2003-07')
        pid = m.sql('SELECT publication_id FROM issues WHERE id=?', (issue,), True)['publication_id']
        slug = 'electronic-gaming-monthly'
        art = 'https://itsnoted.github.io/RDM/covers/' + slug + '.webp?v=123456789abc'
        matches = {slug: (art, 'Catalog illustration', 'https://itsnoted.github.io/RDM/?source=' + slug)}
        with patch.object(m.public_catalog_art, 'get', return_value=matches), signed_in() as client:
            self.assertEqual(client.get('/discover/' + str(pid)).status_code, 200)
            titles = client.get('/api/discover-titles').json()['titles']
            detail = client.get('/api/state', params={'scope':'publication', 'item':pid}).json()
            self.assertEqual(detail['publications'][0]['public_cover'],
                             next(t['public_cover'] for t in titles if t['id'] == pid))
            self.assertEqual(detail['publications'][0]['public_cover'], art)
            self.assertEqual([row['id'] for row in detail['issues']], [issue])
            unmatched = client.get('/api/state', params={'scope':'publication', 'item':self.pid}).json()
            self.assertEqual(unmatched['publications'][0]['public_cover'], '')
            library = client.get('/api/state', params={'scope':'library', 'item':pid}).json()
            self.assertNotIn('public_cover', library['publications'][0])

    def test_activity_tracks_changes_but_does_not_return_catalog_or_history(self):
        with signed_in() as client:
            def snapshot():
                response=client.get('/api/activity')
                self.assertEqual(response.status_code, 200)
                self.assertLess(len(response.content),4000)
                return response.json()

            before=snapshot()
            self.assertNotIn('issues',before)
            self.assertNotIn('sources',before)
            self.assertEqual(before['library_count'],1)
            m.sql('UPDATE jobs SET received=123 WHERE id=?',(self.job,))
            progress=snapshot()
            self.assertEqual(progress['revisions'],before['revisions'])
            self.assertEqual(progress['active_jobs'][0]['received'],123)
            m.sql("UPDATE jobs SET status='failed' WHERE id=?",(self.job,))
            m.sql("UPDATE sources SET status='Scanning' WHERE id=?",(self.sid,))
            m.sql("UPDATE issues SET title='Updated title' WHERE id=?",(self.new,))
            after=snapshot()
            self.assertEqual(after['active_jobs'],[])
            for key in ('jobs','sources','issues'):
                self.assertGreater(after['revisions'][key],before['revisions'][key])

    def test_catalog_returns_capped_cover_choices(self):
        sid=m.sql("SELECT id FROM sources WHERE url=?",(m.SOURCE_PACK[0]['url'],),True)
        if sid is None:
            m.add_source_pack()
            sid=m.sql("SELECT id FROM sources WHERE url=?",(m.SOURCE_PACK[0]['url'],),True)
        sid=sid['id']
        for n in range(10):
            iid=m.issue(sid,'Fixture Cover',f'Issue {n}',f'2026-{n+1:02d}',
                       f'https://example.com/fixture-{n}.pdf',cover=f'https://example.com/{n}.png')
        (m.COVERS/f'{iid}.png').touch()
        item=next(row for row in m.source_catalog()['items'] if row['configured_id']==sid)
        self.assertEqual(len(item['issue_covers']),6)
        self.assertEqual(item['issue_covers'][:2],['https://example.com/9.png',f'/api/cover/{iid}'])

    def test_source_descriptions_reuse_vetted_title_copy(self):
        entry=next(x for x in m.archive_catalog.ENTRIES.values() if x['name']=='Maximum PC')
        sid=m.source(entry['name'],entry['url'],entry['kind'],entry['category'])
        with signed_in() as client:
            state=lambda:client.get('/api/state',params={'scope':'source','item':sid}).json()
            self.assertEqual(state()['source_description'],entry['description'])
            self.add(sid,'Maximum PC',7,'2001')
            result=state()
            self.assertEqual(result['source_description'],entry['description'])
            title=result['source_titles'][0]
            self.assertEqual(title['description'],entry['description'])
            detail=client.get('/api/state',params={'scope':'publication','item':title['id']}).json()
            self.assertEqual(detail['publications'][0]['description'],title['description'])
            self.add(sid,'Fixture with no vetted description',8,'2000')
            result=state()
            self.assertFalse(result['source_description'])
            self.assertNotIn('description',result['source_titles'][0])
            self.assertEqual(result['source_titles'][1]['description'],entry['description'])

    def test_discover_catalog_gap_reconciles_actual_issue_ids(self):
        for publication, identifier, known_count in (
                ('Judge', 'fixture-judge', 23), ('Harper’s Bazar', 'fixture-bazar', 25)):
            with self.subTest(publication=publication):
                # Private archive overlays vary across installations. Use
                # local synthetic rows of the same size, not a network scan.
                fixtures=m.archive_catalog.index([dict(
                    name=publication,item=identifier,category='History & Culture',
                    description='Fixture only.',latest_issue_year=1894,
                    issues=[[f'Issue {n}','1894-01',f'{identifier}-{n}',f'{n}.pdf']
                            for n in range(known_count)])])
                entry=next(iter(fixtures.values()))
                self.enterContext(patch.object(
                    m.archive_catalog,'ENTRIES',{**m.archive_catalog.ENTRIES,**fixtures}))
                sid=m.source(publication,entry['url'],entry['kind'],entry['category'])
                mapped = entry['rows']
                for title,stamp,pdf,page in mapped[:5]:
                    m.issue(sid,publication,title,stamp,pdf,page=page)
                # An unrelated edition under the same title doesn't reduce the
                # missing count, and an existing catalog URL is already listed
                # no matter which enabled source originally supplied it.
                self.add(self.other,publication,6 if publication=='Judge' else 7,'1900')
                pid=m.sql('SELECT publication_id FROM issues WHERE source_id=?',(sid,),True)['publication_id']
                with signed_in() as client:
                    def state(scope='publication'):
                        response=client.get('/api/state',params={'scope':scope,'item':pid})
                        self.assertEqual(response.status_code,200)
                        return response.json()
                    self.assertEqual(state()['catalog_gap'],{'source_id':sid,'missing':known_count-5})
                    self.assertIsNone(state('library')['catalog_gap'])
                    title,stamp,pdf,page=mapped[5]
                    m.issue(self.other,publication,title,stamp,pdf,page=page)
                    self.assertEqual(state()['catalog_gap'],{'source_id':sid,'missing':known_count-6})
                    m.sql('UPDATE sources SET enabled=0 WHERE id=?',(sid,))
                    self.assertIsNone(state()['catalog_gap'])
                    m.sql('UPDATE sources SET enabled=1 WHERE id=?',(sid,))
                    m.scan(sid)
                    after=state()
                    self.assertIsNone(after['catalog_gap'])
                    self.assertEqual(len(after['issues']),known_count+1)
                    self.assertFalse(any(issue['downloaded'] for issue in after['issues']))
