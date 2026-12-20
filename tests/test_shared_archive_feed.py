from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import unittest

import catalog_feed
import source_categories

FIXTURE = Path(__file__).resolve().parents[1] / 'app' / 'shared_archive_feed.json'
URL = 'https://archive.org/details/woodsmith-vol-15-087'

class Response:
    status_code = 200
    url = catalog_feed.URL_V3
    def __init__(self, feed):
        self.blob = json.dumps(feed).encode()
        self.headers = {'Content-Length': str(len(self.blob))}
    def iter_content(self, _size):
        yield self.blob

class TestSharedArchiveFeed(unittest.TestCase):
    def setUp(self):
        self.payload = json.loads(FIXTURE.read_text())
        self.now = int(datetime(2026, 12, 20, 2, tzinfo=timezone.utc).timestamp())

    def validate(self, payload):
        return catalog_feed.validate(json.dumps(payload).encode(), source_categories.LABELS, self.now, 3)

    def test_full_historical_source_and_optional_records(self):
        _, records = self.validate(self.payload)
        listing, = records
        self.assertEqual((listing['url'], listing['issue_count']), (URL, 38))
        self.assertTrue(any(r[1] and r[1] < '2000' for r in listing['rows']))
        self.assertEqual(len(listing['special_rows']), 3)
        self.assertTrue(all(r[0].startswith('Optional extra:') for r in listing['special_rows']))
        self.assertFalse(listing['public_domain_verified'])

    def test_rejects_untrusted_fields(self):
        mods = [
            lambda x: x.update(public_domain=True),
            lambda x: x.update(external_pdfs=[]),
            lambda x: x['issues'][0].__setitem__(2, '../outside'),
            lambda x: x['issues'][0].__setitem__(3, 'file.pdf#x'),
            lambda x: x['issues'][0].__setitem__(3, 'same%2fpath.pdf'),
            lambda x: x['issues'][0].__setitem__(3, ''),
            lambda x: x['issues'][0].__setitem__(1, '1988-99'),
            lambda x: x['issues'].append(x['issues'][0][:]),
            lambda x: x.update(latest_issue_year=2000),
        ]
        for i, scenario in enumerate(mods):
            with self.subTest(i=i):
                p = deepcopy(self.payload)
                scenario(p['entries'][0])
                with self.assertRaises(ValueError):
                    self.validate(p)

    def test_current_feed_incompatible_woodsmith_not_mixed_into_v2(self):
        with self.assertRaises(ValueError):
            catalog_feed.validate(json.dumps(self.payload).encode(), source_categories.LABELS, self.now, 2)

    def test_archive_cache_has_independent_revision_and_keeps_last_valid_run(self):
        from tempfile import TemporaryDirectory
        from contextlib import contextmanager
        @contextmanager
        def fetch(url, **kwargs):
            self.assertEqual(url, catalog_feed.URL_V3)
            self.assertTrue(kwargs['same_origin'] and kwargs['no_redirects'])
            yield Response(self.payload)
        with TemporaryDirectory() as folder:
            clock = [self.now]
            now = lambda: clock[0]
            path = Path(folder) / 'archive-feed.json'
            cache = catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch, clock=now, version=3)
            self.assertEqual(cache.refresh(), 'updated')
            self.assertEqual(cache.refresh(), 'unchanged')
            self.assertEqual(len(cache.items()), 1)
            self.payload['revision'] += 1
            self.payload['entries'][0]['external_pdfs'] = []
            clock[0] += 301
            self.assertEqual(cache.refresh(), 'offline')
            self.assertEqual(cache.items()[0]['url'], URL)
            self.assertEqual(catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch, clock=now, version=3).status()['revision'], 1)
