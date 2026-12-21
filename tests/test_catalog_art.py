import json
import unittest

from catalog_art import Cache, PREFIX, URL, for_title, validate

KEY = 'the-australian-women-s-weekly'
ROW = [f'covers/{KEY}.webp?v=123456789abc', 'Catalog illustration']


def index(row=ROW):
    return (PREFIX + json.dumps({KEY: row}) + ';\n').encode()


class CatalogArtTests(unittest.TestCase):
    def test_reuses_only_a_matching_public_title(self):
        covers = validate(index())
        self.assertEqual(for_title(covers, 'The Australian Women’s Weekly'), covers[KEY])
        self.assertEqual(for_title(covers, 'The Australian Women’s Weekly US'), ('', '', ''))

    def test_rejects_untrusted_urls_and_executable_content(self):
        for row in (['https://elsewhere.invalid/x.webp', ROW[1]],
                    [ROW[0].replace(KEY, 'other-title'), ROW[1]],
                    [ROW[0], '<script>x</script>']):
            with self.assertRaises(ValueError):
                validate(index(row))
        with self.assertRaises(ValueError):
            validate(index() + b'otherCall();')

    def test_cache_preserves_last_known_art_after_404(self):
        clock = [0]
        responses = [200, 404]
        calls = []

        class Reply:
            url = URL
            headers = {}
            def __init__(self, status):
                self.status_code = status
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def iter_content(self, size):
                return [index()]

        def fetch(url, **opts):
            calls.append((url, opts))
            return Reply(responses.pop(0))
        cache = Cache(fetch, lambda: clock[0])
        first = cache.get()
        self.assertTrue(first)
        clock[0] = 100
        self.assertEqual(cache.get(), first)
        clock[0] = 301
        self.assertEqual(cache.get(), first)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(call[0] == URL and call[1]['no_redirects'] for call in calls))
