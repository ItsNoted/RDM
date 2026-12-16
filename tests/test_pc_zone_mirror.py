import unittest
import archive_catalog as a

class PCZoneMirrorTest(unittest.TestCase):
    def setUp(self):
        self.page='https://www.pixsoriginadventures.co.uk/PCZone/PC%20Zone%2071%20(Xmas%201998)/'
        self.pdf=self.page+'PC%20Zone%20Issue%2071%20(Xmas%201998).pdf'

    def test_only_matching_regular_issue_on_exact_host(self):
        self.assertEqual(a.pc_zone_mirror_paths(self.page,self.pdf),71)
        for bad in (self.pdf.replace('www.pixsoriginadventures.co.uk','example.com'),
                    self.pdf.replace('https:', 'http:'), self.pdf+'?next=example.com',
                    self.page+'PC%20Zone%2072.pdf', self.page+'PC%20Zone%2071%20Cover.pdf',
                    self.page+'%2e%2e/PC%20Zone%2071.pdf', self.page+'%252f.pdf'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                a.pc_zone_mirror_paths(self.page,bad)

    def test_keeps_existing_archive_rows_and_rejects_duplicates(self):
        old=[['Issue #'+str(n),'1993-04','pc_zone_test','file'+str(n)+'.pdf'] for n in range(1,7)]
        item={'item':'pczonemagazine','name':'PC Zone','category':'Computing & Gaming',
              'description':'Fixture only','latest_issue_year':1998,'issues':old}
        base=a.index([item])['https://archive.org/details/pczonemagazine']
        cooked=a.index([{**item,'pc_zone_mirror':[['1998',self.page,self.pdf]]}])['https://archive.org/details/pczonemagazine']
        self.assertEqual(cooked['rows'][:6],base['rows'])
        self.assertEqual(cooked['rows'][-1],('Issue #71','1998',self.pdf,self.page))
        self.assertEqual(cooked['mirror_urls'],(self.pdf,))
        for wrong in ({**item,'item':'elsewhere','pc_zone_mirror':[['1998',self.page,self.pdf]]},
                      {**item,'pc_zone_mirror':[['1998',self.page,self.pdf]]*2}):
            with self.assertRaises(ValueError): a.index([wrong])
