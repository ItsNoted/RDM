import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import archive_catalog


class ArchiveCatalogTests(unittest.TestCase):
    def test_manifest_paths_and_bounds(self):
        legacy = {'Computer Gaming World','Electronic Gaming Monthly','Maximum PC','GamePro','MAD Magazine'}
        self.assertEqual({p['name'] for p in archive_catalog.ENTRIES.values() if p['catalog_batch']==archive_catalog.BATCH},legacy)
        for entry in archive_catalog.ENTRIES.values():
            self.assertGreaterEqual(len(entry['rows']),5)
            self.assertEqual(len(entry['rows']),len(entry['paths']))
            mirror = set(entry.get('mirror_urls', ()))
            self.assertTrue(all(u.startswith('https://archive.org/') for u in set(entry['paths']) - mirror))
            if entry['url'] == 'https://archive.org/details/' + archive_catalog.PC_ZONE_ITEM:
                self.assertEqual(entry['url'], 'https://archive.org/details/' + archive_catalog.PC_ZONE_ITEM)
                self.assertEqual(len(mirror), 219)
                self.assertEqual(entry['issue_count'], 225)
                for _, _, pdf, page in entry['rows']:
                    if pdf in mirror:
                        self.assertTrue(archive_catalog.pc_zone_mirror_paths(page, pdf))
            else:
                for title, stamp, pdf, page in entry['rows']:
                    if pdf in mirror:
                        item = next((key for key, url in archive_catalog.EXTERNAL_SOURCE_URLS.items()
                                     if url == entry['url']), entry['url'].split('/')[-1])
                        self.assertTrue(archive_catalog.external_pdf_key(item, title, stamp, page, pdf))
        mad=archive_catalog.ENTRIES['https://archive.org/details/mad-archive_202405']
        self.assertTrue(any('%23' in u for u in mad['paths']))
        self.assertTrue(all('/download/' in u for u in mad['paths']))
        gp=archive_catalog.ENTRIES['https://archive.org/details/gameproissue009april1990']
        self.assertTrue(any(v and u.endswith(v) for u,v in gp['paths'].items()))

    def test_vintage_sources_preserve_issue_identity_and_1995_warning(self):
        entries=archive_catalog.ENTRIES
        byte=entries['https://archive.org/details/byte-magazine']
        self.assertEqual((len(byte['rows']),len(byte['mirror_urls'])), (287,273))
        self.assertEqual(len({r[1] for r in byte['rows']}),275)
        macworld=entries['https://vintageapple.org/macworld/index.html']
        self.assertEqual(len(macworld['rows']),258)
        macuser=entries['https://vintageapple.org/macuser/index.html']
        self.assertEqual(len(macuser['rows']),145)
        self.assertEqual(sum('scan missing pages' in row[0] for row in macuser['rows']),12)
        self.assertTrue(all('scan missing pages' in title for title,date,*_ in macuser['rows'] if date.startswith('1995-')))

    def test_external_rows_only_allow_the_exact_archive_and_issue(self):
        title, stamp, pdf, page=archive_catalog.ENTRIES['https://vintageapple.org/macworld/index.html']['rows'][0]
        check=archive_catalog.external_pdf_key
        self.assertEqual(check('vintageapple-macworld',title,stamp,page,pdf),stamp)
        for bad_page,bad_pdf,bad_stamp in (
                (page,pdf.replace('vintageapple.org','example.org'),stamp),
                (page,pdf.replace('https:', 'http:'),stamp),
                (page,pdf+'?download=yes',stamp),
                (page,pdf.replace('/pdf/', '/pdf/%2e%2e/'),stamp),
                (page,pdf,'2005-12'), (page+'/other',pdf,stamp)):
            with self.subTest(pdf=bad_pdf), self.assertRaises(ValueError):
                check('vintageapple-macworld',title,bad_stamp,bad_page,bad_pdf)
        with self.assertRaises(ValueError):
            check('unrelated',title,stamp,page,pdf)

    def test_pc_world_issue_count_dates_and_specials(self):
        key = 'vintageapple-pcworld'
        page = 'https://vintageapple.org/pcworld/index.html'
        entry = archive_catalog.ENTRIES[page]
        rows = entry['rows']
        self.assertEqual(len(rows), 330)
        self.assertEqual(len({row[1] for row in rows}), 327)
        specials = [row for row in rows if ' · Special: ' in row[0]]
        self.assertEqual([row[1] for row in specials], ['1984-04', '1984-11', '1985-05'])
        self.assertEqual([archive_catalog.external_pdf_key(key, title, stamp, source, pdf)
                          for title, stamp, pdf, source in specials],
                         [('1984-04', True), ('1984-11', True), ('1985-05', True)])
        title, stamp, pdf, _ = rows[0]
        for row in (
            ('PC World · 1983-04', '1983-04', pdf, page),
            (title, stamp, pdf.replace('/pcworld/pdf/', '/macworld/pdf/'), page),
            (title, stamp, pdf.replace('vintageapple.org', 'example.org'), page),
            (title, stamp, pdf + '?mirror=1', page),
            (title + ' · Special: Fake', stamp, pdf, page),
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                archive_catalog.external_pdf_key(key, row[0], row[1], row[3], row[2])

    def test_per_archive_batch_preserves_legacy_and_requires_real_utc_time(self):
        source=dict(item='fixture-archive',name='Fixture',category='Computing & Gaming',description='Synthetic only',
                    latest_issue_year=2000,issues=[[f'Issue {n}','2000-01','fixture-archive',f'{n}.pdf'] for n in range(1,6)])
        for given,want in (({},archive_catalog.BATCH),({'catalog_batch':'2026-12-16T00:15:00Z'},'2026-12-16T00:15:00Z')):
            row=next(iter(archive_catalog.index([{**source,**given}]).values()))
            self.assertEqual((row['catalog_batch'],row['added_on'],row['checked_on']),(want,want[:10],want[:10]))
        for invalid in (None,12,'2026-12-16','2026-12-16T00:15:00+00:00','2026-02-30T00:15:00Z','2026-12-16T24:05:01Z'):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                archive_catalog.index([{**source,'catalog_batch':invalid}])

    def test_catalog_opt_in_is_unverified_and_never_downloads(self):
        from test_mdm import m
        with TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'db'), \
                patch.object(m.initial_scanner,'notify'), patch.object(m,'fetch') as fetch:
            m.init()
            items=[x for x in m.source_catalog()['items'] if x['kind']==archive_catalog.KIND]
            self.assertEqual(len(items),len(archive_catalog.ENTRIES))
            self.assertTrue(all(x['configured_id'] is None for x in items))
            for item in items:
                self.assertIn(item['category'],m.source_categories.LABELS)
                result=m.add_catalog_source(item['key'])
                self.assertTrue(result['queued'])
                sid=result['id']
                m.scan(sid);m.scan(sid)
                rows=m.sql('SELECT free,rights,local_path FROM issues WHERE source_id=?',(sid,))
                self.assertEqual(len(rows),item['issue_count'])
                self.assertTrue(all(not (r['free'] or r['rights'] or r['local_path']) for r in rows))
            self.assertEqual(m.sql('SELECT count(*) AS n FROM jobs',one=True)['n'],0)
            fetch.assert_not_called()
