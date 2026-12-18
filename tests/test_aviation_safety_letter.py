"""Fixtures for the exact Canada Publications archive notice flow."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import aviation_safety_letter as asl


class Response:
    def __init__(self, url, status=200, headers=None, body=b''):
        self.url, self.status_code = url, status
        self.headers, self.body = headers or {}, body
        self.raw = Mock()
        self.raw.read.side_effect = lambda n: body[:n]
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise asl.requests.HTTPError(response=self)

    def iter_content(self, _):
        yield self.body

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class Notices(unittest.TestCase):
    def setUp(self):
        self.pdf = next(iter(asl.records()))
        self.notice = 'https://publications.gc.ca/site/archivee-archived.html?' + urlencode({'url': self.pdf})
        self.archive = {'url': asl.ARCHIVE, 'kind': 'publisher'}

    def test_exact_records_and_scope(self):
        rows = asl.records()
        self.assertEqual(len(rows),26)
        self.assertEqual(rows[self.pdf]['issue'],'3/2026')
        self.assertEqual(rows[self.pdf]['pages'],25)
        self.assertTrue(asl.matched(self.archive,self.pdf))
        self.assertFalse(asl.matched(dict(self.archive,kind='catalog_issue_index'),self.pdf))
        self.assertFalse(asl.matched(dict(self.archive,url='https://example.org/'),self.pdf))
        with patch.object(asl.requests, 'Session') as new_session:
            with self.assertRaises(ValueError):
                asl.open_pdf(Mock(),self.pdf+'?new=1')
            new_session.assert_not_called()

    def test_follow_exact_ordinary_notice(self):
        sess=Mock()
        redirect=Response(self.pdf,307,{'Location':self.notice})
        notice=Response(self.notice,200,{'Content-Type':'text/html'},
                        f'<a href="{self.pdf}">Continue to publication</a>'.encode())
        full=Response(self.pdf,200,{'Content-Type':'application/pdf'},b'%PDF-extra')
        sess.get.side_effect=[redirect,notice,full]
        guard=Mock()
        with patch.object(asl.requests,'Session',return_value=sess):
            with asl.open_pdf(guard,self.pdf) as result:
                self.assertEqual(result.raw.read(5),b'%PDF-')
                self.assertEqual([c.args[0] for c in guard.call_args_list],[self.pdf,self.notice,self.pdf])
                self.assertEqual(sess.get.call_args_list[-1].kwargs['headers'],{'Referer':self.notice})
                self.assertTrue(all(not c.kwargs['allow_redirects'] for c in sess.get.call_args_list))
        self.assertFalse(sess.trust_env)
        self.assertTrue(all(r.closed for r in [redirect,notice,full]))
        sess.close.assert_called_once()

    def test_unexpected_destinations_are_never_followed(self):
        for bad in ('https://evil.example/site/archivee-archived.html?url=x',
                    self.notice+'&url=https://evil.example/',
                    self.notice.replace('archivee-archived.html','redirect.html')):
            with self.subTest(bad=bad):
                sess=Mock(); sess.get.return_value=Response(self.pdf,307,{'Location':bad})
                with patch.object(asl.requests,'Session',return_value=sess):
                    with self.assertRaises(ValueError):
                        asl.open_pdf(Mock(),self.pdf)
                sess.get.assert_called_once()

    def test_notice_must_include_exact_original_link(self):
        sess=Mock(); sess.get.side_effect=[Response(self.pdf,307,{'Location':self.notice}),
            Response(self.notice,200,{'Content-Type':'text/html'},
                     b'<a href="https://evil.example/">Continue to publication</a>')]
        with patch.object(asl.requests,'Session',return_value=sess):
            with self.assertRaises(ValueError):
                asl.open_pdf(Mock(),self.pdf)
        self.assertEqual(sess.get.call_count,2)

    def test_scan_yields_metadata_only_from_pack(self):
        issue=Mock()
        response=Response(self.pdf,200,{'Content-Type':'application/pdf'},b'%PDF-example')
        with patch.object(asl,'open_pdf',return_value=response):
            self.assertEqual(asl.scan(Mock(),issue,189,'Aviation Safety Letter'),26)
        self.assertEqual(issue.call_count,26)
        self.assertEqual(issue.call_args_list[0].kwargs,{'page':asl.CATALOGUE})
        self.assertEqual(issue.call_args_list[0].args,(189,'Aviation Safety Letter','Issue 3/2026','2026',self.pdf))
        with patch.object(asl,'open_pdf',return_value=Response(self.pdf,200,{},b'<html>')):
            with self.assertRaises(ValueError):
                asl.scan(Mock(),Mock(),189,'Aviation Safety Letter')


if __name__ == '__main__':
    unittest.main()
