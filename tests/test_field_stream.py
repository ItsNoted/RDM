import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import catalog_feed
from test_mdm import m


class FieldStreamTests(unittest.TestCase):
    def test_manifest_is_one_optional_row_with_distinct_origins(self):
        s=m.FIELD_STREAM_SOURCE
        self.assertEqual(s['name'],'Field & Stream')
        self.assertFalse(s['starter'])
        self.assertEqual(s['url'],catalog_feed.FIELD_STREAM_ARCHIVE)
        historic=[x for x in s['issues'] if catalog_feed.field_stream_download_matches(x.url,x.url)]
        modern=[x for x in s['issues'] if not catalog_feed.field_stream_download_matches(x.url,x.url)]
        self.assertGreaterEqual(len(historic),5)
        self.assertEqual(len(modern),6)
        self.assertEqual(len({x.url for x in s['issues']}),s['issue_count'])
        all_rows=[r for r in m.catalog_entries().values() if catalog_feed.name_key(r['name'])==catalog_feed.name_key('Field & Stream')]
        self.assertEqual(len(all_rows),1)

    def test_only_exact_file_on_official_archive_mirror(self):
        url=next(x.url for x in m.FIELD_STREAM_SOURCE['issues'] if catalog_feed.field_stream_download_matches(x.url,x.url))
        identifier,filename,_stamp=catalog_feed.field_stream_history_parts(url)
        mirror='https://dn760103.eu.archive.org/0/items/'+identifier+'/'+filename
        self.assertTrue(catalog_feed.field_stream_download_matches(url,mirror))
        self.assertFalse(catalog_feed.field_stream_download_matches(url,mirror.replace(filename,'different.pdf')))
        self.assertFalse(catalog_feed.field_stream_download_matches(url,mirror.replace('dn760103.eu.archive.org','example.com')))
        self.assertFalse(catalog_feed.field_stream_download_matches(url,mirror+'?download=1'))

    def test_first_and_combined_month_issues_keep_their_exact_ids(self):
        for identifier, month in catalog_feed.FIELD_STREAM_SPECIAL_DATES.items():
            url=f'https://archive.org/download/{identifier}/{identifier}.pdf'
            self.assertEqual(catalog_feed.field_stream_history_parts(url),(identifier,identifier+'.pdf',month))

    def test_historical_manifest_date_must_match_file_name(self):
        path=m.BASE/'source_catalog_field_stream.json'
        raw=json.loads(path.read_text())
        issue=next(x for x in raw['entries'][0]['issues'] if 'https://archive.org' in x['url'])
        issue['date']='1930-01' if issue['date']!='1930-01' else '1930-02'
        with self.assertRaisesRegex(ValueError,'issue date does not match'):
            catalog_feed.validate(json.dumps(raw).encode(),m.source_categories.LABELS,m.time.time(),version=2)

    def test_repeat_scan_single_publication_and_both_page_provenances(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'isolated.sqlite3'):
            m.init()
            self.assertFalse(m.sql('SELECT id FROM sources WHERE url=?',(catalog_feed.FIELD_STREAM_ARCHIVE,)))
            source=m.FIELD_STREAM_SOURCE
            sid=m.source(source['name'],source['url'],source['kind'],source['category'])
            m.scan(sid)
            m.scan(sid)
            rows=m.sql('SELECT url,page,publication_id,description,free FROM issues WHERE source_id=?',(sid,))
            self.assertEqual(len(rows),source['issue_count'])
            self.assertEqual(len({r['publication_id'] for r in rows}),1)
            for r in rows:
                self.assertEqual(r['free'],1)
                if catalog_feed.field_stream_download_matches(r['url'],r['url']):
                    archive_id=catalog_feed.field_stream_history_parts(r['url'])[0]
                    self.assertEqual(r['page'],'https://archive.org/details/'+archive_id)
                else:
                    self.assertEqual(r['page'],catalog_feed.FIELD_STREAM_ARCHIVE)
                    self.assertIn('Not public domain',r['description'])
            self.assertEqual(m.sql('SELECT count(*) n FROM jobs',one=True)['n'],0)
