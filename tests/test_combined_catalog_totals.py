import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))

import comics


class CombinedCatalogTotalsTests(TestCase):
    def test_count_matches_effective_catalog_including_builtin(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            data = base / 'data'
            data.mkdir()
            api = FastAPI()
            with patch.dict(os.environ, {'RDM_COMICS_ROOT': str(base / 'comics')}):
                comics.register(api, data, lambda *_a, **_kw: self.fail('Unexpected network'),
                                paused=lambda: False, auto_clear=lambda: False)
            route = next(route for route in api.routes if route.path == '/api/comics')
            payload = route.endpoint()
            self.assertTrue(payload['series_list'])
            slugs = {payload['slug'], *(series['slug'] for series in payload['series_list'])}
            self.assertEqual(comics.catalog_title_count(data), len(slugs))

    def test_count_deduplicates_catalog_slugs_without_library_access(self):
        rows = [{'slug': 'mixed'}, {'slug': 'mixed'}, {'slug': comics.SLUG}]
        with patch('comic_pdf.catalog_series', return_value=rows):
            self.assertEqual(comics.catalog_title_count(Path('/unused')), 2)
