"""Starter magazine art is local and independent of scans."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_mdm import m, signed_in


class StarterMagazineCovers(TestCase):
    def test_fresh_catalog_serves_all_24_bundled_covers(self):
        with TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'fresh.sqlite3'), patch.dict('os.environ',{'RDM_CATALOG_AUTO_CHECK':'0'}):
            m.init()
            with signed_in() as client:
                items=client.get('/api/sources/catalog').json()['items']
                starters={row['name'] for row in m.SOURCE_PACK if row['starter']}
                covers={row['name']:row['curated_cover'] for row in items if row['curated_cover'].startswith('/static/starter-magazine-covers/')}
                self.assertEqual(set(covers),starters)
                self.assertEqual(len(set(covers.values())),24)
                for url in covers.values():
                    with self.subTest(url=url):
                        self.assertRegex(url,r'^/static/starter-magazine-covers/[0-9a-f]{24}\.webp$')
                        image=client.get(url)
                        self.assertEqual(image.status_code,200)
                        self.assertEqual(image.headers['content-type'],'image/webp')
                        self.assertEqual((image.content[:4],image.content[8:12]),(b'RIFF',b'WEBP'))
                self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)


class MissingMagazineCovers(TestCase):
    def test_reusable_covers_are_bundled_without_catalog_credit_rows(self):
        expected = {
            'Aviation Safety Callback': 'callback-november-2026.webp',
            'NWS Aware': 'nws-aware-june-2024.webp',
            'PCLinuxOS Magazine': 'pclinuxos-december-2026.webp',
        }
        with TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp)/'fresh.sqlite3'), patch.dict('os.environ', {'RDM_CATALOG_AUTO_CHECK':'0'}):
            m.init()
            with signed_in() as client:
                items = {row['name']: row for row in client.get('/api/sources/catalog').json()['items']}
                for name, fn in expected.items():
                    with self.subTest(name=name):
                        row = items[name]
                        self.assertEqual(row['curated_cover'], '/static/licensed-catalog-covers/'+fn)
                        self.assertFalse(row['cover_credit'])
                        image = client.get(row['curated_cover'])
                        self.assertEqual((image.status_code, image.headers['content-type']), (200,'image/webp'))
                        self.assertEqual((image.content[:4],image.content[8:12]),(b'RIFF',b'WEBP'))
                with patch.object(m, 'source_cover_choices', return_value = {99:['/api/cover/9']}), patch.object(m, 'configured_catalog_id', return_value=99):
                    items={row['name']: row for row in client.get('/api/sources/catalog').json()['items']}
                    for name in expected:
                        self.assertFalse(items[name]['curated_cover'])
                        self.assertEqual(items[name]['issue_covers'], ['/api/cover/9'])
                self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)

    def test_computer_entertainer_keeps_art_without_catalog_caption(self):
        row={'name':'Computer Entertainer','kind':m.catalog_feed.KIND_V2,
             'url':m.catalog_feed.COMPUTER_ENTERTAINER_ARCHIVE,'category':'Computing & Gaming'}
        with TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'fresh.sqlite3'), patch.dict('os.environ', {'RDM_CATALOG_AUTO_CHECK':'0'}):
            m.init()
            with signed_in() as client, patch.object(m,'catalog_entries',return_value={'computer-entertainer':row}):
                item=client.get('/api/sources/catalog').json()['items'][0]
                self.assertEqual(item['curated_cover'],'/static/licensed-catalog-covers/computer-entertainer.webp')
                self.assertFalse(item['cover_credit'])
                self.assertFalse(item['cover_link'])
