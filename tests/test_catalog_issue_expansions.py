import copy
import unittest

from catalog_issue_expansions import ADEPT, AMIGA, GARDEN, INDEX, WIRE, load


class CatalogIssueExpansionTests(unittest.TestCase):
    def test_known_complete_counts_and_existing_urls(self):
        self.assertEqual({k:len(v['rows']) for k,v in INDEX.items()},
                         {GARDEN:67, WIRE:70, AMIGA:11, ADEPT:21})
        tw=INDEX[WIRE]['rows']
        self.assertIn('https://magazines-static.raspberrypi.org/issues/full_pdfs/000/000/024/original/WF_02_Digital_Edition_v3.pdf',
                      [x[2] for x in tw])
        self.assertIn('Issue #52/53', [x[0] for x in INDEX[AMIGA]['rows']])
        self.assertFalse(any(x[0].startswith('Optional extra') for x in INDEX[AMIGA]['rows']))

    def test_rejects_outside_and_duplicate_links(self):
        a=copy.deepcopy(list(INDEX.values()))
        a[0]['rows'][0][2]='https://invalid.example/fake.pdf'
        with self.assertRaises(ValueError):
            load(a)
        b=copy.deepcopy(list(INDEX.values()))
        b[0]['rows'][1][2]=b[0]['rows'][0][2]
        with self.assertRaises(ValueError):
            load(b)
