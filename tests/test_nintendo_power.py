import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import nintendo_power as np


class NintendoPowerTests(unittest.TestCase):
    def test_all_regular_issues_once(self):
        self.assertEqual([n for n, _, _ in np.ROWS], list(range(1, 286)))
        self.assertEqual(len(np.ITEMS), 285)
        self.assertEqual(np.ROWS[0][1], '1988-07')
        self.assertEqual(np.ROWS[-1][1], '2012-12')

    def test_rejects_foreign_or_unsafe_urls(self):
        self.assertTrue(np.archive_host('https://ia123.us.archive.org/22/items/issue/file.pdf'))
        for url in ['https://archive.org.evil.invalid/a', 'http://archive.org/a',
                    'https://user@archive.org/a', 'https://archive.org:1443/a']:
            self.assertFalse(np.archive_host(url), url)

    def test_metadata_only_accepts_public_bounded_pdfs(self):
        page, ids = next(iter(np.ITEMS.items()))
        class Response(io.BytesIO):
            def iter_content(self, n):
                while data := self.read(n):
                    yield data
        def fetch(url, **options):
            identifier = url.rsplit('/', 1)[-1]
            self.assertIn(identifier, ids)
            self.assertTrue(options['no_redirects'])
            return Response(json.dumps(dict(metadata={'identifier':identifier},files=[
                {'name':'/not-a-flat-name.pdf','size':'200000'},
                {'name':'private.pdf','size':'200000','private':True},
                {'name':'huge.pdf','size':'900000000'},
                {'name':'Full Issue.pdf','size':'200000'}
            ])).encode())
        self.assertEqual(np.download_url(fetch,page,500_000_000),
                         'https://archive.org/download/'+ids[0]+'/Full%20Issue.pdf')
        with self.assertRaises(ValueError):
            np.download_url(fetch,'https://archive.org/details/unknown',500_000_000)

    def test_catalog_add_does_not_download_and_preserves_unverified(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from test_mdm import m
        with TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp)/'archive.sqlite3'), \
                patch.object(m.initial_scanner, 'notify'), patch.object(m, 'fetch') as fetch:
            m.init()
            item=next(x for x in m.source_catalog()['items'] if x['kind']==np.KIND)
            self.assertEqual(item['issue_count'],285)
            self.assertIn(item['category'],m.source_categories.LABELS)
            self.assertIsNone(item['configured_id'])
            self.assertEqual(m.sql('SELECT count(*) AS n FROM sources',one=True)['n'],24)
            result=m.add_catalog_source(item['key'])
            self.assertTrue(result['queued'])
            m.scan(result['id'])
            m.scan(result['id'])
            rows=m.sql('SELECT free,rights,catalog_only FROM issues WHERE source_id=?',(result['id'],))
            self.assertEqual(len(rows),285)
            self.assertTrue(all(not (x['free'] or x['rights'] or x['catalog_only']) for x in rows))
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            fetch.assert_not_called()
