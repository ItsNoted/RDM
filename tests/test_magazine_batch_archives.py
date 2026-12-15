import copy
import unittest
import catalog_feed as feed
from test_catalog_feed_v2 import curated, manifest, LABELS, BASE_TIME

class MagazineBatchArchiveTests(unittest.TestCase):
    def test_nyu_bounded_paths(self):
        source=curated('The Masses')
        source.update(url=feed.MASSES_ARCHIVE,pdf_hosts=[feed.MASSES_PDF_HOST],latest_issue_year=1912)
        source['issues']=[
            dict(title=f'Issue {n}',date=date,url=f'https://mc.dlib.nyu.edu/files/books/masses{n:03}/masses{n:03}_lo.pdf')
            for n,date in [(1,'1911-01'),(2,'1911-02'),(3,'1911-03'),(4,'1911-04'),(121,'1912-12')]
        ]
        feed.validate(manifest(1,source),LABELS,BASE_TIME,2)
        url=source['issues'][0]['url']
        for key,value in (
            ('date','1910-01'),('date','1911-01-01'),('url',url.replace('masses001_lo','masses005_lo')),
            ('url',url.replace('masses001','masses080')),('url',url.replace('mc.dlib.nyu.edu','dlib.nyu.edu')),
        ):
            test=copy.deepcopy(source);test['issues'][0][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                feed.validate(manifest(1,test),LABELS,BASE_TIME,2)

    def test_monitoring_times_exact_issue_and_same_file_mirror(self):
        source=curated('Monitoring Times')
        source.update(url=feed.MONITORING_TIMES_ARCHIVE,latest_issue_year=2013)
        source.pop('pdf_hosts')
        ids=[f'Monitoring_Times_2013-{n:02}' for n in range(8,13)]
        source['issues']=[dict(title=i,date=i[-7:],url=f'https://archive.org/download/{i}/{i}.pdf') for i in ids]
        feed.validate(manifest(1,source),LABELS,BASE_TIME,2)
        u=source['issues'][0]['url']; i=ids[0]
        mirror=f'https://ia800806.us.archive.org/27/items/{i}/{i}.pdf'
        self.assertTrue(feed.dlarc_download_matches(feed.MONITORING_TIMES_ARCHIVE,u,mirror))
        self.assertFalse(feed.dlarc_download_matches(feed.MONITORING_TIMES_ARCHIVE,u,mirror.replace(f'{i}.pdf','other.pdf')))
        for key,value in [('date','2013-07'),('url',u.replace(f'{i}.pdf','unknown.pdf')),('url',u.replace(i,'monitor-times-2013-08'))]:
            test=copy.deepcopy(source);test['issues'][0][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                feed.validate(manifest(1,test),LABELS,BASE_TIME,2)
