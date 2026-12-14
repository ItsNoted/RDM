import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import comic_catalog
import comics
from fastapi import FastAPI
from fastapi.testclient import TestClient

def encode(sources):
    return json.dumps({'version':1,'sources':sources}).encode()

class DownloadNoticeTests(TestCase):
    def test_only_explicit_issues_and_sources_are_tagged(self):
        with TemporaryDirectory() as directory:
            data=Path(directory)
            app=FastAPI()
            with patch.dict(os.environ,{'RDM_CATALOG_AUTO_CHECK':'0','RDM_COMICS_ROOT':str(data/'comics')}):
                comics.register(app,data,lambda *_,**__:self.fail('Unexpected network request'),paused=lambda:False,auto_clear=lambda:False)
            client=TestClient(app)
            def all_sources():
                res=client.get('/api/comics')
                self.assertEqual(res.status_code,200)
                return {s['slug']:s for s in res.json()['series_list']}
            before=all_sources()
            self.assertFalse(any(s.get('download_issue') for s in before.values()))
            (data/comic_catalog.NOTICE_NAME).write_bytes(encode({
                'starcraft-shadow-wars':{'issues':[2]},
                'wolfs-head':{'source':True},
                'overwatch-recent-digital-comics':{'issues':[999]},
            }))
            after=all_sources()
            self.assertEqual(set(before),set(after))
            self.assertEqual({k for k,s in after.items() if s.get('download_issue')},{'wolfs-head'})
            actual={(slug,i['issue_number']) for slug,s in after.items() for i in s['issues'] if i.get('download_issue')}
            self.assertEqual(actual,{('starcraft-shadow-wars',2)})
            self.assertEqual(client.get('/api/comics/transfers').json(),[])
            self.assertFalse(any((data/'comics').iterdir()))
            self.assertFalse(any(s.get('download_issue') for s in client.get('/api/comics/library').json()['series_list']))

    def test_refresh_accepts_reviewed_changes_and_clears_repaired_entries(self):
        with TemporaryDirectory() as directory:
            data=Path(directory)
            response=encode({'wolfs-head':{'source':True}})
            class Reply:
                status_code=200
                url=comic_catalog.NOTICE_URL
                def __enter__(self):return self
                def __exit__(self,*_):pass
                def iter_content(self,_):yield response
            def fetch(url,**kwargs):
                self.assertTrue(kwargs['same_origin'])
                self.assertTrue(kwargs['no_redirects'])
                if url==comic_catalog.URL:raise OSError('Main catalog offline')
                self.assertEqual(url,comic_catalog.NOTICE_URL)
                return Reply()
            updater=comic_catalog.Updates(data,fetch)
            def refresh():
                updater.lock.acquire()
                updater.refresh()
            refresh()
            self.assertEqual(comic_catalog.download_notices(data),{'wolfs-head':{'source':True}})
            response=encode({'wolfs-head':{'issues':[True]}})
            refresh()
            self.assertEqual(comic_catalog.download_notices(data),{'wolfs-head':{'source':True}})
            response=encode({})
            refresh()
            self.assertEqual(comic_catalog.download_notices(data),{})

    def test_notice_schema_rejects_unreviewed_shapes_or_injected_text(self):
        for invalid in ({
            'wolf/../../':{'source':True}}, {'wolfs-head':{'source':'yes'}},
            {'wolfs-head':{'issues':[0]}}, {'wolfs-head':{'issues':[2,2]}},
            {'wolfs-head':{'message':'<img onerror=x>'}}, {'wolfs-head':{'issues':[]}}
        ):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                comic_catalog.parse_notices(encode(invalid))
