"""RDM leaves existing retired-format storage intact and exposes magazines/books only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from test_mdm import m, signed_in

class RetiredFormatTests(TestCase):
    def test_routes_and_workspace(self):
        with patch.object(m.initial_scanner,'start'), patch.object(m.daily_scanner,'start'), patch.object(m.catalog_updates,'start'), patch.object(m.curated_updates,'start'), signed_in() as client:
            for path in ('/discover','/library','/files','/admin/sources/catalog','/discover/books','/downloads','/insights'):
                page=client.get(path)
                self.assertEqual(page.status_code,200,path)
                self.assertNotIn('/static/comics.js',page.text)
            for path in ('/discover/comics','/library/comics','/files/comics','/admin/sources/comics','/admin/sources/catalog/comics','/api/comics','/api/comics/transfers'):
                self.assertEqual(client.get(path).status_code,404,path)
            self.assertNotIn('comics',client.get('/api/insights').json())
            self.assertNotIn('comic_library_count',client.get('/api/activity').json())
            activity=client.get('/api/workspace-activity?details=true&alerts=true')
            self.assertEqual(activity.status_code,200,activity.text)
            self.assertNotIn('Comic download',activity.text)
    def test_existing_files_survive_startup(self):
        with TemporaryDirectory() as temp:
            root=Path(temp); data=root/'data'; data.mkdir()
            old=data/'comics'; old.mkdir()
            media=old/'original.cbz'; media.write_bytes(b'unchanged')
            with patch.object(m,'DATA',data),patch.object(m,'DB',data/'main.sqlite3'):
                m.init()
            self.assertEqual(media.read_bytes(),b'unchanged')
            self.assertFalse((data/'comic-transfers.sqlite3').exists())
