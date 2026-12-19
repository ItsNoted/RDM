import unittest
from datetime import datetime, timezone

import catalog_notices


class CatalogNoticeTests(unittest.TestCase):
    def test_catalog_notices_are_stable_and_only_recent_on_setup(self):
        now = datetime(2026, 12, 19, 17, 5, tzinfo=timezone.utc)
        before = [('https://example.org/old', '2026-12-10T17:00:00Z')]
        after = before + [('https://archive.org/details/all-about-history-2019-queen-victoria',
                           '2026-12-19T17:00:00Z')]
        comics = [('a-comic', '2026-12-19T17:01:00Z')]
        old = catalog_notices.payload(before, now=now)
        new = catalog_notices.payload(after, comics, now=now)
        self.assertEqual(len(set(new['catalog_source_ids']) - set(old['catalog_source_ids'])), 2)
        self.assertEqual(len(new['catalog_recent_ids']), 2)
        self.assertEqual(old['catalog_recent_ids'], [])
        self.assertEqual(new, catalog_notices.payload(after + after, comics, now=now))
