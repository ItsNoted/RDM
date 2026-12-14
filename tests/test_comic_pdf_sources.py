"""Offline checks for the source-only comic bundle and its saved-file boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import fitz

from test_mdm import m
import comics
import comic_pdf
from fastapi import FastAPI
from unittest.mock import patch
from fastapi.testclient import TestClient


class ComicPdfSources(TestCase):
    def test_bundled_sources_are_verified_metadata_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            series = comic_pdf.collection(root / 'comics', root / 'data')
            self.assertEqual(len(series), 40)  # Plus Pepper & Carrot.
            self.assertEqual(sum(s['count'] for s in series), 333)
            self.assertTrue(all(s['free'] and s['verified'] for s in series))
            self.assertEqual(sum(s['added'] for s in series), 11)
            issues = [i for s in series for i in s['issues']]
            self.assertEqual(len(issues), len({i['number'] for i in issues}))
            self.assertTrue(all(not i['saved'] for i in issues))
            self.assertFalse((root / 'comics').exists())

    def test_wolfs_head_accepts_only_known_archive_download_hosts(self):
        slug = 'wolfs-head'
        for country in ('us', 'ca'):
            self.assertTrue(comic_pdf.allowed(f'https://dn710106.{country}.archive.org/file.pdf', slug))
        for url in (
            'http://dn710106.ca.archive.org/file.pdf',
            'https://dn710106.ca.archive.org.evil.test/file.pdf',
            'https://archive.org@evil.test/file.pdf',
            'https://archive.org:8443/file.pdf',
        ):
            self.assertFalse(comic_pdf.allowed(url, slug))
        self.assertFalse(comic_pdf.allowed('https://dn710106.ca.archive.org/file.pdf', 'fodongo'))

    def test_library_only_lists_saved_issues_grouped_by_series(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / 'data'
            data.mkdir()
            saved_root = root / 'comics'
            app = FastAPI()
            with patch.dict('os.environ', {'RDM_COMICS_ROOT': str(saved_root)}):
                comics.register(app, data, lambda *_args, **_kw: self.fail('Unexpected web fetch'),
                               paused=lambda: False, auto_clear=lambda: False)
            chosen = [s['issues'][0] for s in comic_pdf.collection(saved_root, data) if s['slug'] in ('fodongo', 'wintermoot')]
            for issue in chosen:
                issue['dest'].parent.mkdir(parents=True, exist_ok=True)
                with fitz.open() as pdf:
                    for n in range(issue['pages']):
                        pdf.new_page().insert_text((50, 50), f'Synthetic page {n+1}')
                    pdf.save(issue['dest'])
            client = TestClient(app)
            public = client.get('/api/comics').json()
            self.assertEqual(len(public['series_list']) + 1, 41)
            self.assertEqual((public['added'], public['count']), (True, 39))
            library = client.get('/api/comics/library').json()
            self.assertEqual(library['count'], 2)
            self.assertEqual({s['slug'] for s in library['series_list']}, {'fodongo', 'wintermoot'})
            self.assertEqual({i['slug'] for i in library['issues']}, {'fodongo', 'wintermoot'})
            self.assertEqual(library['saved_bytes'], sum(i['dest'].stat().st_size for i in chosen))
            self.assertEqual(client.get('/api/comics/transfers').json(), [])
            for issue in chosen:
                reader = client.get(f"/api/comics/issues/{issue['number']}/reader").json()
                self.assertEqual(reader['slug'], issue['slug'])
                self.assertEqual(reader['pages'], issue['pages'])
                self.assertEqual(reader.get('edition'), issue.get('edition'))
