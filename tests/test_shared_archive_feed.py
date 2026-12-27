from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import unittest

import archive_catalog
import catalog_feed
import source_categories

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
        self.payload = {
            'schema_version': 3,
            'revision': 1,
            'entries': [{
                'name': 'Woodsmith',
                'item': 'woodsmith-vol-15-087',
                'category': 'Business & Trades',
                'description': 'A deterministic archive-feed test source.',
                'latest_issue_year': 2025,
                'catalog_batch': '2026-12-19T00:00:00Z',
                'issues': [[f'Issue #{n}', '1979-01' if n == 1 else '2025-01',
                            'woodsmith-vol-15-087', f'issue-{n}.pdf'] for n in range(1, 39)],
                'specials': [[f'Special: Exhibit {n}', '2025-01',
                              'woodsmith-vol-15-087', f'extra-{n}.pdf'] for n in range(1, 4)],
            }],
        }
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

    def test_accepts_exactly_2000_issues_through_both_validators(self):
        entry = self.payload['entries'][0]
        entry['issues'] = [[f'Issue #{n}', '2025-01', entry['item'], f'issue-{n}.pdf']
                           for n in range(1, 2001)]
        _, (listing,) = self.validate(self.payload)
        self.assertEqual(listing['issue_count'], 2000)
        self.assertEqual(len(listing['special_rows']), 3)
        self.assertEqual(archive_catalog.index([entry])[URL]['issue_count'], 2000)

    def test_rejects_2001_ordinary_issues_through_both_validators(self):
        entry = self.payload['entries'][0]
        entry['issues'] = [[f'Issue #{n}', '2025-01', entry['item'], f'issue-{n}.pdf']
                           for n in range(1, 2002)]
        with self.assertRaisesRegex(ValueError, 'issue limit'):
            self.validate(self.payload)
        with self.assertRaisesRegex(ValueError, 'issue count'):
            archive_catalog.index([entry])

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

    def test_extended_feed_uses_separate_url_and_cache(self):
        self.payload['schema_version'] = 4
        entry = self.payload['entries'][0]
        entry['issues'] = [[f'Issue #{n}', '2025-01', entry['item'], f'issue-{n}.pdf']
                           for n in range(1, 1844)]
        with self.assertRaisesRegex(ValueError, 'Invalid shared archive feed'):
            self.validate(self.payload)
        from tempfile import TemporaryDirectory
        @contextmanager
        def fetch(url, **kwargs):
            self.assertEqual(url, catalog_feed.URL_V4)
            self.assertTrue(kwargs['same_origin'] and kwargs['no_redirects'])
            response = Response(self.payload)
            response.url = url
            yield response
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'extended-archive-feed.json'
            cache = catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch, clock=lambda: self.now, version=4)
            self.assertEqual(cache.refresh(), 'updated')
            self.assertEqual(cache.items()[0]['issue_count'], 1843)
            self.assertEqual(catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch, clock=lambda: self.now, version=4).items()[0]['issue_count'], 1843)
            self.assertEqual(catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch, clock=lambda: self.now, version=3).items(), ())

    def test_additional_feed_is_independent_and_keeps_legacy_budget(self):
        from tempfile import TemporaryDirectory
        from contextlib import contextmanager
        self.payload['schema_version'] = 5
        entry = self.payload['entries'][0]
        entry['issues'] = [[f'Issue #{n}', '2025-01', entry['item'], f'issue-{n}.pdf']
                           for n in range(1, 501)]
        with self.assertRaisesRegex(ValueError, 'Invalid shared archive feed'):
            self.validate(self.payload)
        @contextmanager
        def fetch(url, **kwargs):
            self.assertEqual(url, catalog_feed.URL_V5)
            self.assertTrue(kwargs['same_origin'] and kwargs['no_redirects'])
            response = Response(self.payload)
            response.url = url
            yield response
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'additional-feed.json'
            cache = catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch,
                                            clock=lambda: self.now, version=5)
            self.assertEqual(cache.max_bytes, catalog_feed.MAX_BYTES_V3)
            self.assertEqual(cache.refresh(), 'updated')
            self.assertEqual(cache.items()[0]['issue_count'], 500)
            self.assertEqual(catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch,
                                                     clock=lambda: self.now, version=5).items()[0]['issue_count'], 500)
            self.assertEqual(catalog_feed.CatalogFeed(path, source_categories.LABELS, fetch,
                                                     clock=lambda: self.now, version=4).items(), ())
            entry['issues'] = [[f'Issue #{n}', '2025-01', entry['item'], f'issue-{n}.pdf']
                               for n in range(1, 2002)]
            with self.assertRaisesRegex(ValueError, 'issue limit'):
                catalog_feed.validate(json.dumps(self.payload).encode(),
                                      source_categories.LABELS, self.now, 5)

    def test_modern_feed_expands_capacity_without_weakening_existing_schema(self):
        from tempfile import TemporaryDirectory
        self.payload['schema_version'] = 6
        prototype = self.payload['entries'][0]
        self.payload['entries'] = []
        for n in range(4):
            e = deepcopy(prototype)
            e['name'] = f'Modern fixture {n}'
            e['item'] = f'modern-fixture-{n}'
            e['issues'] = [[f'Issue #{k}', '2025-01', e['item'], f'issue-{k}.pdf']
                           for k in range(1, 1801)]
            e['specials'] = []
            self.payload['entries'].append(e)
        blob = json.dumps(self.payload).encode()
        _, records = catalog_feed.validate(blob, source_categories.LABELS, self.now, 6)
        self.assertEqual(sum(r['issue_count'] for r in records), 7200)
        older = deepcopy(self.payload)
        older['schema_version'] = 5
        with self.assertRaisesRegex(ValueError, 'issue budget'):
            catalog_feed.validate(json.dumps(older).encode(), source_categories.LABELS, self.now, 5)
        invalid = deepcopy(self.payload)
        invalid['entries'][0]['issues'][0][3] = 'file.pdf#bad'
        with self.assertRaises(ValueError):
            catalog_feed.validate(json.dumps(invalid).encode(), source_categories.LABELS, self.now, 6)
        @contextmanager
        def fetch(url, **kwargs):
            self.assertEqual(url, catalog_feed.URL_V6)
            response = Response(self.payload)
            response.url = url
            yield response
        with TemporaryDirectory() as folder:
            cache = catalog_feed.CatalogFeed(Path(folder)/'v6.json', source_categories.LABELS,
                                            fetch, clock=lambda: self.now, version=6)
            self.assertEqual(cache.max_bytes, catalog_feed.MAX_BYTES_V6)
            self.assertEqual(cache.refresh(), 'updated')
            self.assertEqual(sum(r['issue_count'] for r in cache.items()), 7200)

    def test_manual_refresh_and_application_catalog_include_additional_feed(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock, patch
        import app as m
        self.payload['schema_version'] = 5
        self.payload['entries'][0]['name'] = 'Additional Archive Fixture'
        self.payload['entries'][0]['item'] = 'additional-archive-fixture'
        @contextmanager
        def fetch(url, **kwargs):
            self.assertEqual(url, catalog_feed.URL_V5)
            result = Response(self.payload)
            result.url = url
            yield result
        empty = Mock()
        empty.items.return_value = ()
        empty.refresh.return_value = 'unchanged'
        empty.status.return_value = dict(available=False, stale=False, checked_at=None,
                                         attempted_at=None, revision=0, items=0)
        with TemporaryDirectory() as folder:
            cache = catalog_feed.CatalogFeed(Path(folder)/'v5.json', source_categories.LABELS,
                                            fetch, clock=lambda: self.now, version=5)
            with patch.multiple(m, catalog_updates=empty, curated_updates=empty,
                                archive_updates=empty, extended_archive_updates=empty,
                                additional_archive_updates=cache, modern_archive_updates=empty), patch.object(m.archive_catalog,'ENTRIES',{}):
                self.assertFalse(m.indexed_archives())
                self.assertEqual(m.check_source_catalog()['result'],'updated')
                rows=m.indexed_archives()
                fixture=rows['https://archive.org/details/additional-archive-fixture']
                self.assertEqual(fixture['issue_count'], 38)
