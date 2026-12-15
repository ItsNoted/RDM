import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_mdm import m, signed_in


class CatalogAddFeedbackTests(unittest.TestCase):
    def test_actual_queued_ready_and_plain_added(self):
        folder=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(m,'DB',folder/'magazines.sqlite3'))
        self.enterContext(patch.object(m.daily_scanner,'start'))
        self.enterContext(patch.object(m.initial_scanner,'start'))
        notice=self.enterContext(patch.object(m.initial_scanner,'notify'))
        self.enterContext(patch.object(m.catalog_updates,'start'))
        self.enterContext(patch.object(m.curated_updates,'start'))
        m.init()
        entry=lambda n,kind:dict(name=n,url='https://group-fixture.example/'+n,kind=kind,enabled=1,starter=False,category='Science & Technology')
        cards={'waiting':entry('Waiting','publisher'),'ready':entry('Ready','direct'),'plain':entry('Plain','direct')}
        ready = m.source('Ready',cards['ready']['url'],'direct',category='Science & Technology')
        m.issue(ready,'Fixture Title','Fixture Issue','2025-01','https://group-fixture.example/issue.pdf')
        with patch.object(m,'catalog_entries',return_value=cards), signed_in() as client:
            def add(card):
                response=client.post('/api/sources/catalog/'+card)
                self.assertEqual(response.status_code,200,response.text)
                result=response.json()
                return result['added'],result['queued'],result.get('ready',False)
            self.assertEqual(add('waiting'),(True,True,False))
            self.assertEqual(add('waiting'),(False,False,False))
            self.assertEqual(add('ready'),(False,False,True))
            self.assertEqual(add('plain'),(True,False,False))
            m.sql("UPDATE sources SET status='Error: unavailable' WHERE id=?",(ready,))
            self.assertEqual(add('ready'),(False,False,False))
        self.assertEqual(notice.call_count,1)
        self.assertEqual(m.sql("SELECT COUNT(*) AS n FROM jobs",one=True)['n'],0)
