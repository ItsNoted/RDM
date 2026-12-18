import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests
import moss_motoring
from test_mdm import m


def pdf_response(url):
    response = Mock(url=url, headers={'Content-Type': 'application/pdf'}, raw=io.BytesIO(b'%PDF-1.4'))
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    return response


class MossMotoringTests(unittest.TestCase):
    def test_manifest_exact_documents_and_cover_dates(self):
        docs = moss_motoring._documents()
        self.assertEqual(len(docs), 9)
        self.assertIn(('Issue 1, 2019', '2019'), docs.values())
        self.assertTrue(all(moss_motoring.is_document(url) for url in docs))
        self.assertFalse(moss_motoring.is_document('https://www.mossmotoring.com/undocumented.pdf'))

    def test_scan_uses_no_redirects_and_ignores_non_pdf(self):
        urls = list(moss_motoring._documents())
        def fake_fetch(url, **options):
            self.assertEqual(options, dict(timeout=(4, 8), no_redirects=True))
            r = pdf_response(url)
            if url == urls[-1]:
                r.headers['Content-Type'] = 'text/html'
            if url == urls[-2]:
                r.raw = io.BytesIO(b'HTML')
            return r
        issue = Mock()
        self.assertEqual(moss_motoring.scan(fake_fetch, issue, 1, 'Moss Motoring'), 7)
        self.assertEqual({call.args[4] for call in issue.call_args_list}, set(urls[:-2]))

    def test_exact_403_fallback_keeps_existing_source_and_deduplicates(self):
        def fake_fetch(url, **_):
            if url == moss_motoring.ARCHIVE:
                response = requests.Response()
                response.status_code = 403
                raise requests.HTTPError('forbidden', response=response)
            return pdf_response(url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp)/'fixture.sqlite3'):
            m.init()
            with sqlite3.connect(m.DB) as con:
                sid = con.execute('INSERT INTO sources (name,url,kind) VALUES (?,?,?)',
                                  ('Moss Motoring', moss_motoring.ARCHIVE, 'publisher')).lastrowid
            with patch.object(m, 'fetch', side_effect=fake_fetch):
                m.scan(sid)
                m.scan(sid)
            self.assertEqual(m.sql('SELECT status FROM sources WHERE id=?',(sid,),True)['status'],
                             '9 verified publisher PDF links · publisher archive returned 403')
            rows=m.sql('SELECT url,free FROM issues WHERE source_id=?',(sid,))
            self.assertEqual(len(rows), 9)
            self.assertTrue(all(row['free'] for row in rows))

    def test_other_http_errors_do_not_enable_the_fallback(self):
        response = requests.Response()
        response.status_code = 503
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp)/'fixture.sqlite3'):
            m.init()
            with sqlite3.connect(m.DB) as con:
                sid=con.execute('INSERT INTO sources (name,url,kind) VALUES (?,?,?)',
                                ('Moss Motoring',moss_motoring.ARCHIVE,'publisher')).lastrowid
            with patch.object(m,'fetch',side_effect=requests.HTTPError('unavailable',response=response)), patch.object(moss_motoring,'scan') as scan:
                m.scan(sid)
                scan.assert_not_called()
