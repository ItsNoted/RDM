"""Verify Archive file timeouts without contacting any publisher."""
import unittest
from unittest.mock import Mock, patch

import catalog_feed as feed
from test_mdm import m


class ArchiveDownloadTimeoutTests(unittest.TestCase):
    def test_cq_file_uses_minute_on_original_and_allowed_same_file_mirror(self):
        original='https://archive.org/download/cq-16-10/CQ_1960_10.pdf'
        mirror='https://ia800806.us.archive.org/27/items/cq-16-10/CQ_1960_10.pdf'
        allowed=lambda url:feed.dlarc_download_matches(feed.CQ_ARCHIVE,original,url)
        for expected, target in ((True,mirror),(False,mirror.replace('CQ_1960_10','Other'))):
            with self.subTest(allowed=expected), patch.object(m.requests,'Session') as session, patch.object(m,'validate_url') as validate:
                client=session.return_value
                redirect=Mock(is_redirect=True,headers={'Location':target})
                data=Mock(is_redirect=False)
                client.get.side_effect=[redirect,data]
                if expected:
                    self.assertIs(m.fetch(original,archive_download=True,allowed_url=allowed),data)
                    self.assertEqual([(c.args[0],c.kwargs['timeout']) for c in client.get.call_args_list],
                                     [(original,(12,60)),(mirror,(12,60))])
                    self.assertEqual([c.args[0] for c in validate.call_args_list],[original,mirror])
                else:
                    with self.assertRaisesRegex(ValueError,'Unexpected archive redirect'):
                        m.fetch(original,archive_download=True,allowed_url=allowed)
                    self.assertEqual(client.get.call_count,1)
                    self.assertEqual(client.get.call_args.kwargs['timeout'],(12,60))
                    validate.assert_called_once_with(original)

    def test_metadata_other_hosts_and_unflagged_requests_keep_their_timeouts(self):
        cases=(
            ('https://archive.org/metadata/cq-16-10',{},(12,25)),
            ('https://archive.org/metadata/cq-16-10',{'timeout':(6,12)},(6,12)),
            ('https://archive.org/metadata/cq-16-10',{'archive_download':True},(12,25)),
            ('https://archive.org/download/cq-16-10/Issue.pdf',{},(12,25)),
            ('https://example.org/download/issue/Issue.pdf',{'archive_download':True},(12,25)),
            ('https://example.org/download/issue/Issue.pdf',{'archive_download':True,'timeout':(7,18)},(7,18)),
        )
        for url,options,expected in cases:
            with self.subTest(url=url,options=options),patch.object(m.requests,'Session') as session,patch.object(m,'validate_url'):
                client=session.return_value
                client.get.return_value.is_redirect=False
                m.fetch(url,**options)
                self.assertEqual(client.get.call_args.kwargs['timeout'],expected)

    def test_comic_stream_keeps_its_original_connection_timeout(self):
        from comic_pdf import downloadable

        cases=(
            ('https://archive.org/download/fixture/Issue.pdf',(7,60)),
            ('https://wolfs-head.vonallan.com/Issue.pdf',(7,18)),
        )
        for url,expected in cases:
            with self.subTest(url=url),patch.object(m.requests,'Session') as session,patch.object(m,'validate_url'):
                client=session.return_value
                client.get.return_value.is_redirect=False
                downloadable(dict(url=url,slug='wolfs-head'),m.fetch)
                self.assertEqual(client.get.call_args.kwargs['timeout'],expected)

    def test_archive_flag_does_not_extend_timeout_after_leaving_archive(self):
        original='https://archive.org/download/example/Issue.pdf'
        publisher='https://example.org/download/example/Issue.pdf'
        with patch.object(m.requests,'Session') as session,patch.object(m,'validate_url'):
            client=session.return_value
            client.get.side_effect=[Mock(is_redirect=True,headers={'Location':publisher}),Mock(is_redirect=False)]
            m.fetch(original,archive_download=True)
            self.assertEqual([c.kwargs['timeout'] for c in client.get.call_args_list],[(12,60),(12,25)])
