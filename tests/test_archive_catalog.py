import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import archive_catalog


class ArchiveCatalogTests(unittest.TestCase):
    def test_manifest_paths_and_bounds(self):
        self.assertEqual(len(archive_catalog.ENTRIES),5)
        for entry in archive_catalog.ENTRIES.values():
            self.assertGreaterEqual(len(entry['rows']),5)
            self.assertEqual(len(entry['rows']),len(entry['paths']))
            self.assertTrue(all(u.startswith('https://archive.org/') for u in entry['paths']))
        mad=archive_catalog.ENTRIES['https://archive.org/details/mad-archive_202405']
        self.assertTrue(any('%23' in u for u in mad['paths']))
        self.assertTrue(all('/download/' in u for u in mad['paths']))
        gp=archive_catalog.ENTRIES['https://archive.org/details/gameproissue009april1990']
        self.assertTrue(any(v and u.endswith(v) for u,v in gp['paths'].items()))

    def test_catalog_opt_in_is_unverified_and_never_downloads(self):
        from test_mdm import m
        with TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'db'), \
                patch.object(m.initial_scanner,'notify'), patch.object(m,'fetch') as fetch:
            m.init()
            items=[x for x in m.source_catalog()['items'] if x['kind']==archive_catalog.KIND]
            self.assertEqual(len(items),5)
            self.assertTrue(all(x['configured_id'] is None for x in items))
            for item in items:
                self.assertIn(item['category'],m.source_categories.LABELS)
                result=m.add_catalog_source(item['key'])
                self.assertTrue(result['queued'])
                sid=result['id']
                m.scan(sid);m.scan(sid)
                rows=m.sql('SELECT free,rights,local_path FROM issues WHERE source_id=?',(sid,))
                self.assertEqual(len(rows),item['issue_count'])
                self.assertTrue(all(not (r['free'] or r['rights'] or r['local_path']) for r in rows))
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            fetch.assert_not_called()
