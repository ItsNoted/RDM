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
                covers={row['name']:row['curated_cover'] for row in items if row['curated_cover']}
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
