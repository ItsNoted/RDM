import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from comic_transfers import Transfers
import download_reliability as reliability
from test_mdm import m, signed_in


class DownloadReliabilityTests(TestCase):
    NOW = 1_782_000_000

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(m, 'DB', self.root/'mdm.sqlite3'))
        self.enterContext(patch.object(m.initial_scanner,'start'))
        self.enterContext(patch.object(m.daily_scanner,'start'))
        self.enterContext(patch.object(m.catalog_updates,'start'))
        self.enterContext(patch.object(m.curated_updates,'start'))
        self.enterContext(patch.object(m,'queue_paused',True))
        self.enterContext(patch.object(m,'retry_drained_downloads'))
        m.init()

    def issue(self, name, sid=None):
        return m.sql("""INSERT INTO issues(source_id,publication,title,url)
                        VALUES(?,?,?,?)""",(sid,name,name,'https://fixture.example/'+str(name)))

    def magazine(self, iid, state, *, age=1, marker=1, hidden=0, offset=0):
        stamp = reliability.utc_string(self.NOW - age*reliability.DAY + offset)
        return m.sql("""INSERT INTO jobs(issue_id,status,created,retry_state,history_hidden)
                        VALUES(?,?,?,?,?)""",(iid,state,stamp,marker,hidden))

    def comic(self, number, state, *, age=1, marker=1, hidden=0):
        with sqlite3.connect(self.root/'comic-transfers.sqlite3') as db:
            db.execute("""INSERT INTO jobs(number,title,status,pages,total,created,retry_state,hidden)
                          VALUES(?,? ,?,1,2,?,?,?)""",(number,'Sensitive path /foo',state,
                           self.NOW-age*reliability.DAY,marker,hidden))

    def snapshot(self):
        return reliability.snapshot(self.root,m.sql,now=self.NOW)

    def test_empty_new_install_does_not_create_a_comic_db(self):
        result=self.snapshot()
        for key in ('7','30'):
            self.assertEqual(result[key],dict(**reliability.tallies(reliability.empty()),breakdown=[]))
        self.assertFalse((self.root/'comic-transfers.sqlite3').exists())

    def test_rolling_windows_and_terminal_retry_denominators(self):
        sid=m.source('Fixture publisher','https://fixture.example/','publisher',category='Science & Technology')
        issue=self.issue('Fixture title',sid)
        other=self.issue('Another title under same source',sid)
        for status in ('queued','downloading','processing','paused'):
            self.magazine(issue,status,marker=2)
        self.magazine(issue,'complete',age=7,marker=2,hidden=1) # inclusive exact cutoff
        self.magazine(other,'failed',age=7,offset=-1,marker=2)
        self.magazine(issue,'failed',marker=1)
        self.magazine(issue,'complete',age=30,marker=0)
        self.magazine(issue,'complete',age=30,offset=-1)
        self.magazine(issue,'complete',age=0,offset=60)
        self.magazine(issue,'cancelled',marker=0)
        self.magazine(issue,'interrupted',marker=2)
        self.magazine(123456,'failed',marker=2) # absent issue row remains counted
        result=self.snapshot()
        recent=result['7']
        self.assertEqual([recent[k] for k in ('completed','failed','decided','canceled','interrupted','recovered','resolved_retries')],
                         [1,2,3,1,1,1,2])
        month=result['30']
        self.assertEqual([month[k] for k in ('completed','failed','decided','canceled','interrupted','recovered','resolved_retries')],
                         [2,3,5,1,1,1,3])
        self.assertEqual([(r['label'],r['kind'],r['decided']) for r in month['breakdown']],
                         [('Fixture publisher','Magazine source',4),('Unknown magazine','Magazine title',1)])

    def test_comic_imports_excluded_and_source_breakdown_is_honest(self):
        Transfers(self.root/'comic-transfers.sqlite3',lambda:True,lambda:False)
        for state,marker in [('complete',0),('complete',2),('failed',2),('interrupted',2),('canceled',0)]:
            self.comic(10001,state,marker=marker,hidden=int(state=='complete'))
        self.comic(999999,'failed')
        with patch.object(reliability,'comic_series',return_value={10001:('fixture','Fixture comic series')}):
            result=self.snapshot()['30']
        self.assertEqual((result['completed'],result['failed'],result['unmarked_comic_completions']), (1,2,1))
        self.assertEqual((result['canceled'],result['interrupted'],result['recovered'],result['resolved_retries']),(1,1,1,2))
        self.assertEqual([r['label'] for r in result['breakdown']],['Fixture comic series','Unknown comic series'])
        self.assertNotIn('/foo',json.dumps(result))

    def test_clear_history_hides_without_changing_aggregate(self):
        iid=self.issue('Fixture title')
        self.magazine(iid,'complete',marker=2)
        self.magazine(iid,'cancelled',marker=0)
        self.magazine(iid,'failed')
        before=self.snapshot()
        with signed_in() as client:
            headers={'Origin':'http://localhost'}
            self.assertGreaterEqual(client.post('/api/jobs/clear-history',headers=headers).json()['cleared'],2)
            self.assertGreaterEqual(client.post('/api/jobs/clear-failed',headers=headers).json()['cleared'],1)
            endpoint=client.get('/api/insights')
            self.assertEqual(endpoint.status_code,200,endpoint.text)
            self.assertIn('download_reliability',endpoint.json())
        self.assertEqual(self.snapshot(),before)

    def test_bounded_source_list_keeps_exact_other_counts(self):
        for i in range(reliability.SOURCE_LIMIT+4):
            self.magazine(self.issue('Fixture '+str(i)),'failed' if i%2 else 'complete')
        result=self.snapshot()['30']
        rows=result['breakdown']
        self.assertEqual(len(rows),reliability.SOURCE_LIMIT+1)
        self.assertEqual(rows[-1]['kind'],'Other groups')
        for key in ('completed','failed','decided'):
            self.assertEqual(sum(r[key] for r in rows),result[key])
