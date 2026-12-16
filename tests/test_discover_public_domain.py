from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import archive_catalog
from test_mdm import m


class DiscoverPublicDomainTests(TestCase):
    def test_verified_archive_issues_do_not_change_download_authority(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'covers').mkdir()
            with patch.multiple(m, DB=root/'state.sqlite3', ROOT=root, COVERS=root/'covers'):
                m.init()
                entry = next(x for x in archive_catalog.ENTRIES.values() if x['name'] == 'The Crisis')
                self.assertTrue(entry['public_domain_verified'])
                sid = m.sql('INSERT INTO sources(name,url,kind) VALUES(?,?,?)',
                            (entry['name'], entry['url'], archive_catalog.KIND))
                m.scan(sid)
                title = next(x for x in m.discover_titles('The Crisis', True)['titles'] if x['name'] == 'The Crisis')
                self.assertTrue(title['public_domain_verified'])
                self.assertFalse(title['free'])
                self.assertFalse(m.sql("SELECT 1 FROM issues WHERE source_id=? AND (free OR rights<>'')", (sid,), True))
                m.sql("UPDATE issues SET url='https://archive.org/download/another/other.pdf' WHERE id=(SELECT min(id) FROM issues WHERE source_id=?)", (sid,))
                title = next(x for x in m.discover_titles('The Crisis', True)['titles'] if x['name'] == 'The Crisis')
                self.assertFalse(title['public_domain_verified'])
