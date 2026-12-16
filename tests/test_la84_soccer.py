from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest import TestCase
from unittest.mock import patch

import fitz
import la84_soccer
from test_mdm import m, signed_in


class Response:
    status_code = 200
    def __init__(self, url, data):
        self.url=url
        self.body=data
        self.headers={'Content-Type':'application/pdf','Content-Length':str(len(data))}
    def __enter__(self):
        return self
    def __exit__(self, *args):
        self.close()
    def close(self):
        pass
    def iter_content(self, size):
        yield from (self.body[i:i+size] for i in range(0,len(self.body),size))


def stub_pdf(pages):
    with fitz.open() as doc:
        for i in range(pages):
            p=doc.new_page()
            p.insert_text((30,40),f'Synthetic fixture page {i+1}')
        return doc.tobytes()


class SoccerArchiveTests(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        covers=root/'covers'
        covers.mkdir()
        self.enterContext(patch.multiple(m,DB=root/'db.sqlite3',ROOT=root,COVERS=covers,
                                        pending_downloads={},running_downloads=set(),cancels={},queue_paused=False))
        self.enterContext(patch.object(m.initial_scanner,'start'))
        self.enterContext(patch.object(m.initial_scanner,'notify'))
        self.enterContext(patch.object(m.daily_scanner,'start'))
        self.enterContext(patch.object(m.catalog_updates,'start'))
        self.enterContext(patch.object(m.curated_updates,'start'))
        self.enterContext(patch.object(m,'retry_drained_downloads'))
        self.schedule=self.enterContext(patch.object(m,'schedule_download'))
        self.fetch=self.enterContext(patch.object(m,'fetch'))
        m.init()
        self.client=self.enterContext(signed_in())

    def select(self):
        rows=self.client.get('/api/sources/catalog').json()['items']
        entry=next(x for x in rows if x['url']==la84_soccer.ARCHIVE)
        self.assertEqual((entry['issue_count'],entry['configured_id'],entry['kind']), (len(la84_soccer.ISSUES),None,la84_soccer.KIND))
        self.assertFalse(entry['curated_cover'] or entry['cover_url'] or entry['preview_url'])
        added=self.client.post('/api/sources/catalog/'+entry['key']).json()
        self.assertTrue(added['added'] and added['queued'])
        self.assertEqual(m.sql("SELECT count(*) AS n FROM issues WHERE source_id=?",(added['id'],),True)['n'],0)
        m.scan(added['id']); m.scan(added['id'])
        self.fetch.assert_not_called()
        issues=m.sql('SELECT id,title,url,page,date,free,rights,local_path FROM issues WHERE source_id=? ORDER BY date',(added['id'],))
        self.assertEqual([(i['title'],i['date'],i['url'],i['page']) for i in issues],list(la84_soccer.rows()))
        self.assertTrue(all(i['free']==1 and not(i['rights'] or i['local_path']) for i in issues))
        self.assertFalse(m.sql('SELECT id FROM jobs'))
        self.assertFalse(list(m.ROOT.rglob('*.pdf')))
        return added['id'],issues

    def download(self,iid):
        response=self.client.post('/api/download/'+str(iid))
        self.assertEqual(response.status_code,200,response.text)
        m.download(*self.schedule.call_args.args,threading.Event())
        return m.sql('SELECT status,error FROM jobs WHERE id=?',(response.json()['id'],),True)

    def test_exact_parent_issues_are_opt_in_and_manual_only(self):
        source,issues=self.select()
        target=issues[0]['url']
        pages=la84_soccer.PAGES[target]
        def fetch(url,*,no_redirects,allowed_url):
            self.assertEqual(url,target)
            self.assertTrue(no_redirects and allowed_url(target))
            self.assertFalse(allowed_url(la84_soccer.pdf_url(10351)))
            self.assertFalse(allowed_url(target.replace('digital.la84.org','elsewhere.example')))
            return Response(url,stub_pdf(pages))
        self.fetch.side_effect=fetch
        self.assertEqual(self.download(issues[0]['id']),{'status':'complete','error':''})
        self.assertEqual(self.fetch.call_count,1)
        iid=issues[1]['id']
        job=m.sql("INSERT INTO jobs(issue_id,status,origin,destination) VALUES(?,'queued','automatic',?)",(iid,str(m.ROOT)))
        m.download(job,iid,str(m.ROOT),threading.Event())
        self.assertEqual(m.sql('SELECT status FROM jobs WHERE id=?',(job,),True)['status'],'failed')
        self.assertEqual(self.fetch.call_count,1)

    def test_unlisted_child_or_wrong_host_never_fetched(self):
        source,issues=self.select()
        iid=issues[0]['id']
        real=issues[0]['url']
        for bad in (la84_soccer.pdf_url(10351),la84_soccer.issue_url(23320),
                    real+'?page=1',real+'#page=1',
                    real.replace(la84_soccer.COLLECTION,'other-collection'),
                    real.replace('digital.la84.org','elsewhere.example')):
            with self.subTest(url=bad):
                m.sql('UPDATE issues SET url=? WHERE id=?',(bad,iid))
                result=self.download(iid)
                self.assertEqual(result['status'],'failed')
                self.assertIn('parent issue',result['error'])
        self.fetch.assert_not_called()
        with self.assertRaises(ValueError):
            la84_soccer.expected_pages(la84_soccer.ARCHIVE+'/other',real)

    def test_redirect_or_too_short_body_never_saved(self):
        _,issues=self.select()
        iid=issues[0]['id']
        url=issues[0]['url']
        self.fetch.return_value=Response('https://elsewhere.example/other',stub_pdf(20))
        self.assertIn('exact public PDF',self.download(iid)['error'])
        self.fetch.return_value=Response(url,stub_pdf(1))
        self.assertIn('complete indexed issue',self.download(iid)['error'])
        self.assertFalse(list(m.ROOT.rglob('*.pdf')))
        self.assertFalse(list(m.ROOT.rglob('*.part')))
