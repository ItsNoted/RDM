from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from test_mdm import m, signed_in


class DiscoveryStartTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        covers = root / 'covers'
        covers.mkdir()
        self.enterContext(patch.multiple(m, DB=root/'first-run.sqlite3', ROOT=root, COVERS=covers))
        for worker in (m.initial_scanner, m.daily_scanner, m.catalog_updates, m.curated_updates):
            self.enterContext(patch.object(worker, 'start'))
        self.notify = self.enterContext(patch.object(m.initial_scanner, 'notify'))
        m.init()
        self.client = self.enterContext(signed_in())

    def discover(self):
        r = self.client.get('/api/discover-titles')
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_fresh_discovery_has_real_nasa_cover_and_no_downloads(self):
        summary=self.discover()
        self.assertTrue(summary['onboarding'])
        self.assertTrue(summary['show_starter_guide'])
        self.assertFalse(m.scheduled_discovery_ready())
        self.assertEqual(summary['saved'],0)
        nasa=next(t for t in summary['titles'] if t['name']=='NASA Spinoff')
        self.assertEqual(nasa['count'],1)
        self.assertEqual(nasa['covers'],[m.NASA_SPINOFF_2025_COVER])
        image=self.client.get(m.NASA_SPINOFF_2025_COVER)
        self.assertEqual(image.status_code,200)
        self.assertEqual(image.content[:4],b'RIFF')
        self.assertEqual(image.content[8:12],b'WEBP')
        stored=m.sql('SELECT cover,local_path FROM issues WHERE url=?',(m.NASA_SPINOFF_2025_PDF,),True)
        self.assertEqual(stored,{'cover':m.NASA_SPINOFF_2025_COVER,'local_path':''})
        m.sql("UPDATE issues SET cover='https://example.com/custom-cover.jpg' WHERE url=?",(m.NASA_SPINOFF_2025_PDF,))
        m.init()
        self.assertEqual(m.sql('SELECT cover FROM issues WHERE url=?',(m.NASA_SPINOFF_2025_PDF,),True)['cover'],'https://example.com/custom-cover.jpg')

    def test_start_queues_once_only_for_eligible_starters(self):
        addon=m.sql("INSERT INTO sources(name,url,kind,category,enabled,status) VALUES('Optional fixture','https://example.com/archive','web','History & Culture',1,'Ready')")
        before=m.sql("SELECT id,url,kind,enabled FROM sources")
        starter={x['id'] for x in before if x['url'] in m.ONBOARDING_STARTER_URLS and x['kind'] not in m.initial_scan.SKIP_KINDS and x['enabled']}
        first=self.client.post('/api/discover/start')
        self.assertEqual(first.json(),{'count':len(starter)})
        self.assertGreater(len(starter),0)
        self.assertEqual({x['id'] for x in m.sql('SELECT id FROM sources WHERE initial_scan_pending=1')},starter)
        self.assertNotIn(addon,starter)
        self.assertEqual(self.client.post('/api/discover/start').json(),{'count':0})
        self.notify.assert_called_once_with()
        self.assertFalse(self.discover()['onboarding'])
        self.assertTrue(self.discover()['show_starter_guide'])
        self.assertTrue(m.scheduled_discovery_ready())
        m.init()
        self.assertTrue(self.discover()['show_starter_guide'])
        self.client.post('/api/discover/dismiss-start')
        self.assertFalse(self.discover()['show_starter_guide'])
        self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)

    def test_dismissal_persists_and_does_not_scan(self):
        self.assertEqual(self.client.post('/api/discover/dismiss-start').json(),{'ok':True})
        m.init()
        self.assertFalse(self.discover()['onboarding'])
        self.assertFalse(self.discover()['show_starter_guide'])
        self.assertEqual(self.client.post('/api/discover/start').json(),{'count':0})
        self.notify.assert_not_called()

    def test_existing_scan_or_signed_out_does_not_expose_onboarding(self):
        m.sql("UPDATE sources SET last_scan='2026-12-15 18:00:00' WHERE id=(SELECT min(id) FROM sources)")
        self.assertFalse(self.discover()['onboarding'])
        self.assertTrue(self.discover()['show_starter_guide'])
        m.sql("DELETE FROM settings WHERE key='discover_start_pending'")
        self.assertFalse(self.discover()['show_starter_guide'])
        with TestClient(m.app,base_url='http://localhost') as guest:
            self.assertEqual(guest.post('/api/discover/start').status_code,401)
