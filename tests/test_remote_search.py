import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from unittest import TestCase
from unittest.mock import patch

import requests

import archives
from test_mdm import m, signed_in


SOURCE = {"url": "https://archive.org/details/magazine_rack"}
RESULT = {"response": {"numFound": 3, "docs": [
    {"identifier": "unordered", "title": "Mechanics: Popular Edition", "date": "1926"},
    {"identifier": "prefix", "title": "Popular Mechanics January 1925", "date": "1925-01"},
    {"identifier": "exact", "title": "Popular Mechanics", "date": "1924"},
]}}


def response(payload):
    class Response:
        def iter_content(self, n):
            yield json.dumps(payload).encode()
    return nullcontext(Response())


class RemoteSearch(TestCase):
    def setUp(self):
        with archives._search_cache_lock:
            archives._search_cache.clear()

    def test_looser_title_words_rank_exact_as_top_without_changing_rights(self):
        with patch.object(archives, "read_json", return_value=RESULT) as send:
            result = archives.search(None, SOURCE, 'Popular Mechanics', 2, 1900, 1930)
        self.assertEqual([x["key"] for x in result["items"]], ["exact", "prefix", "unordered"])
        p = parse_qs(urlsplit(send.call_args.args[1]).query)
        self.assertEqual(p["page"], ["2"])
        self.assertNotIn("sort[]", p)
        query = p["q"][0]
        self.assertIn('collection:magazine_rack AND mediatype:texts AND year:[1900 TO 1930]', query)
        self.assertIn('rights:"public domain"', query)
        self.assertIn('title:"popular mechanics" OR (title:"popular" AND title:"mechanics")', query)

    def test_punctuation_cannot_introduce_raw_operators_and_blank_browse_is_stable(self):
        with patch.object(archives, "read_json", return_value=RESULT) as send:
            archives.search(None, SOURCE, 'a:evil AND *:*', 1)
            p = parse_qs(urlsplit(send.call_args.args[1]).query)
            self.assertNotIn('a:evil', p["q"][0])
            self.assertIn('title:"evil"', p["q"][0])
            with self.assertRaises(archives.InvalidSearch):
                archives.cached_search(None, SOURCE, '***')
            archives.search(None, SOURCE, '')
            p = parse_qs(urlsplit(send.call_args.args[1]).query)
            self.assertEqual(p["sort[]"], ["date desc", "identifier asc"])

    def test_cached_repetition_does_not_cache_failures_or_mix_pages(self):
        with patch.object(archives, "read_json", side_effect=[requests.Timeout(), RESULT, RESULT]) as send:
            with self.assertRaises(requests.Timeout):
                archives.cached_search(None, SOURCE, 'Popular Mechanics')
            a = archives.cached_search(None, SOURCE, 'Popular Mechanics')
            self.assertEqual(archives.cached_search(None, SOURCE, ' popular MECHANICS '), a)
            b = archives.cached_search(None, SOURCE, 'Popular Mechanics', page=2)
            self.assertEqual(b["page"], 2)
            self.assertEqual(send.call_count, 3)

    def test_http_archive_timeout_and_cached_results(self):
        with TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp)/'remote.sqlite3'):
            m.init()
            # Test an explicitly configured archive, not the changing bundled catalog.
            archive = dict(SOURCE, name='Fixture Magazine Archive', kind='public_archive',
                           category='General Collections', enabled=True, starter=False)
            with m.connect(m.DB) as db:
                self.assertEqual(m.add_pack_entries(db, entries=[archive]), (1, 0))
            sid = m.sql("SELECT id FROM sources WHERE url=?", (SOURCE["url"],), True)["id"]
            with signed_in() as client, patch.object(m, "fetch", side_effect=[requests.Timeout(), response(RESULT)]) as fetch:
                path = f"/api/archives/{sid}/search?q=Popular+Mechanics"
                self.assertEqual(client.get(path).status_code, 504)
                self.assertEqual(fetch.call_args.kwargs["timeout"], (3, 5))
                self.assertEqual(client.get(path).status_code, 200)
                self.assertEqual(client.get(path).json()["total"], 3)
                self.assertEqual(fetch.call_count, 2)
