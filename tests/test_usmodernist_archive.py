import unittest
import archive_catalog

class USModernistArchiveTests(unittest.TestCase):
    def test_exact_manifests_and_restrict_external_urls(self):
        for item, count in [('usmodernist-architectural-forum', 987),
                            ('usmodernist-progressive-architecture', 916)]:
            page=archive_catalog.EXTERNAL_SOURCE_URLS[item]
            entry=archive_catalog.ENTRIES[page]
            self.assertEqual(entry['issue_count'], count)
            self.assertEqual(len(entry['mirror_urls']),count)
            self.assertFalse(entry['public_domain_verified'])
            for title, stamp, pdf, source in entry['rows']:
                self.assertEqual(archive_catalog.external_pdf_key(item,title,stamp,source,pdf),pdf.removeprefix('https://www.usmodernist.org').casefold())
            title,stamp,pdf,source=entry['rows'][0]
            for bad, date, archive in [(pdf.replace('www.usmodernist.org','example.org'),stamp,source),(pdf+'?x=1',stamp,source),(pdf,'2000-01',source),(pdf,stamp,source+'/wrong'),(pdf.replace('.pdf','-details.pdf'),stamp,source)]:
                with self.subTest(bad=bad),self.assertRaises(ValueError):
                    archive_catalog.external_pdf_key(item,title,date,archive,bad)

