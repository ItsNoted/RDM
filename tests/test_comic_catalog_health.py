import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'scripts'))
import check_comic_catalog as health

class CatalogLinkHealthTests(unittest.TestCase):
    def test_magic_matches_declared_format(self):
        self.assertEqual(health.classify(206,b'%PDF-1.3','pdf'),'responsive')
        self.assertEqual(health.classify(206,b'Rar!\x1a\x07','cbr'),'responsive')
        self.assertEqual(health.classify(200,b'PK\x03\x04','pdf'),'not_a_comic')
        self.assertEqual(health.classify(200,b'<html>','pdf'),'not_a_comic')

    def test_blocked_and_rate_limited_are_not_missing(self):
        for status in (401,403,408,416,500,503):
            self.assertEqual(health.classify(status,b''),'unverified')
        self.assertEqual(health.classify(429,b''),'rate_limited')
        self.assertEqual(health.classify(404,b''),'missing')
        self.assertEqual(health.classify(410,b''),'gone_needs_review')

    def test_requires_distinct_days_and_reports_recovery(self):
        d=date(2026,12,14)
        r={'url':'https://example.org/book.pdf', 'result':'missing'}
        state,changes=health.reconcile({},[r],d)
        self.assertEqual(changes,[])
        same,changes=health.reconcile(state,[r],d)
        self.assertEqual((same,changes),(state,[]))
        for offset in range(1,5):
            state,changes=health.reconcile(state,[r],d+timedelta(days=offset))
            self.assertEqual(changes,[])
        state,changes=health.reconcile(state,[r],d+timedelta(days=5))
        self.assertEqual([x['change'] for x in changes],['ready_for_manual_review'])
        state,changes=health.reconcile(state,[{**r,'result':'unverified'}],d+timedelta(days=6))
        self.assertEqual(changes,[])
        self.assertEqual(state[r['url']]['missing_count'],0)
        _,changes=health.reconcile(state,[{**r,'result':'responsive'}],d+timedelta(days=7))
        self.assertEqual([x['change'] for x in changes],['responsive_again'])

    def test_timeout_breaks_an_unconfirmed_404_streak(self):
        r={'url':'https://example.org/book.pdf','result':'missing'}
        d=date(2026,12,14)
        state={}
        for offset in range(5):
            state,_=health.reconcile(state,[r],d+timedelta(days=offset))
        state,_=health.reconcile(state,[{**r,'result':'unverified'}],d+timedelta(days=5))
        state,changes=health.reconcile(state,[r],d+timedelta(days=6))
        self.assertEqual(state[r['url']]['missing_count'],1)
        self.assertEqual(changes,[])

    def test_read_only_https_and_selection_use_latest_and_pending_link(self):
        self.assertFalse(health.valid_https('https://127.0.0.1/a.pdf'))
        self.assertFalse(health.valid_https('https://user@example.org/a.pdf'))
        self.assertFalse(health.valid_https('https://host.internal/a.pdf'))
        self.assertTrue(health.valid_https('https://books.example.org/a.pdf'))
        series={'slug':'publisher','title':'Publisher','issues':[
            {'url':f'https://books.example.org/{i}.pdf','title':f'Issue {i}'} for i in range(5)
        ]}
        urls,_=health.select([series],{'https://books.example.org/0.pdf':{'missing_count':1}},date(2026,12,14))
        self.assertEqual(set(urls['books.example.org']),{'https://books.example.org/0.pdf','https://books.example.org/4.pdf'})

    def test_source_summary_does_not_confuse_one_bad_link_with_total_failure(self):
        rows=[{'slug':'mix','title':'Publisher'},{'slug':'not-present','title':'Unknown'}]
        results=[{'issues':[{'slug':'mix'}],'result':status} for status in ('missing','responsive')]
        mix,untested,manual=health.summarize(rows,results,[])
        self.assertEqual((mix['status'],mix['tested'],mix['responsive']),('mixed',2,1))
        self.assertEqual(untested['status'],'unverified')
        self.assertEqual(manual['status'],'manual')
