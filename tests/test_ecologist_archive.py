import unittest
import archive_catalog
class EcologistTests(unittest.TestCase):
 def test_verified_publisher_download_endpoints(self):
  entry=archive_catalog.ENTRIES[archive_catalog.ECOLOGIST_INDEX]
  self.assertEqual(entry['issue_count'],291)
  self.assertEqual(len(entry['mirror_urls']),291)
  self.assertFalse(entry['public_domain_verified'])
  for title,stamp,pdf,page in entry['rows']:
   self.assertEqual(archive_catalog.external_pdf_key(archive_catalog.ECOLOGIST_ITEM,title,stamp,page,pdf),stamp)
  title,stamp,pdf,page=entry['rows'][0]
  for bad, date, source in [(pdf.replace('www.resurgence.org','example.org'),stamp,page),(pdf+'&other=1',stamp,page),(pdf.replace('download.cgi','other.cgi'),stamp,page),(pdf,'2009-06',page),(pdf,stamp,page.replace('1970-1979','1990-1999'))]:
   with self.subTest(bad=bad),self.assertRaises(ValueError):
    archive_catalog.external_pdf_key(archive_catalog.ECOLOGIST_ITEM,title,date,source,bad)

