import json
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'app'))
from catalog_counts import Cache, URL, validate


class Response:
    status_code = 200
    url = URL
    headers = {}

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def iter_content(self, size):
        for offset in range(0, len(self.body), size):
            yield self.body[offset:offset+size]


class PublicCatalogCountsTests(TestCase):
    def test_exact_url_and_cache_ttl(self):
        payload = {'schema_version':1, 'magazines':346, 'comics':55, 'total':401}
        clock = Mock(return_value=100)
        fetch = Mock(return_value=Response(json.dumps(payload).encode()))
        cache = Cache(fetch, clock=clock)
        fetch.assert_not_called()
        self.assertEqual(cache.get(), payload)
        fetch.assert_called_once_with(URL, timeout=(2, 2), no_redirects=True)
        clock.return_value = 399
        self.assertEqual(cache.get(), payload)
        self.assertEqual(fetch.call_count, 1)
        clock.return_value = 400
        self.assertEqual(cache.get(), payload)
        self.assertEqual(fetch.call_count, 2)

    def test_malformed_oversize_and_offline_fall_back_locally(self):
        base = dict(schema_version=1, magazines=1, comics=1, total=2)
        for payload in (dict(base,total=3),dict(base,comics=True),dict(base,magazines=-1),
                        dict(base,schema_version=2),dict(base,extra=9)):
            with self.assertRaises(ValueError):
                validate(json.dumps(payload).encode())
        self.assertIsNone(Cache(Mock(return_value=Response(b'x' * 1025))).get())
        self.assertIsNone(Cache(Mock(side_effect=OSError('offline'))).get())

    def test_unexpected_location_and_status_are_rejected(self):
        response = Response(b'{"schema_version":1,"magazines":1,"comics":1,"total":2}')
        response.url = 'https://example.com/catalog-counts.json'
        self.assertIsNone(Cache(Mock(return_value=response)).get())
        response.url = URL
        response.status_code = 206
        self.assertIsNone(Cache(Mock(return_value=response)).get())
