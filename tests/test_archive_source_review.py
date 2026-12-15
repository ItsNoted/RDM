import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import archive_source_review as review
from test_mdm import m, signed_in


def response(payload):
    class Response:
        status_code=200
        def __enter__(self): return self
        def __exit__(self,*_): pass
        def iter_content(self,_): yield json.dumps(payload).encode()
    return Response()


class ArchiveSourceReviewTests(TestCase):
    def test_collection_checks_explicit_issue_numbers_not_raw_items(self):
        def get(url,**kw):
            self.assertFalse(kw['allow_redirects'])
            if '/metadata/' in url:
                self.assertEqual(url,'https://archive.org/metadata/edge-magazine-uk')
                return response({'metadata':{'identifier':'edge-magazine-uk','title':'EDGE UK Magazine','mediatype':'collection'}})
            self.assertIn('collection:"edge-magazine-uk"',kw['params']['q'])
            docs=[
                {'identifier':'edge001-cover','title':'EDGE 001 October 1993 Cover'},
                {'identifier':'edge001','title':'EDGE 001 October 1993'},
                {'identifier':'edge001-duplicate','title':'EDGE Issue 001'},
                {'identifier':'edge002','title':'EDGE 002 November 1993'},
                {'identifier':'edge002-supplement','title':'EDGE 002 Supplement'},
                {'identifier':'book','title':'Not a magazine 003'},
            ]
            return response({'response':{'numFound':len(docs),'docs':docs}})
        out=review.inspect('edge-magazine-uk',get=get)
        self.assertEqual([(x.title,x.date) for x in out.records],
                         [('Issue #1','1993-10'),('Issue #2','1993-11')])
        self.assertEqual(out.records[0].url,'https://archive.org/details/edge001')

    def test_pack_checks_unique_original_numbered_filenames_without_fetching_files(self):
        calls=[]
        def get(url,**kw):
            calls.append(url)
            files=[
                {'source':'original','name':'Edge Gaming Magazine 001.pdf'},
                {'source':'derivative','name':'Edge Gaming Magazine 001_text.pdf'},
                {'source':'original','name':'old/Edge Gaming Magazine 001.pdf'},
                {'source':'original','name':'Edge Gaming Magazine 002.pdf','private':'true'},
                {'source':'original','name':'Edge Gaming Magazine 003.pdf'},
                {'source':'original','name':'Edge Gaming Magazine Supplement 004.pdf'},
            ]
            return response({'metadata':{'identifier':'Edge_Gaming','title':'Edge Gaming','mediatype':'texts'},'files':[dict(row,size='1000000') for row in files]})
        out=review.inspect('Edge_Gaming',get=get)
        self.assertEqual(calls,['https://archive.org/metadata/Edge_Gaming'])
        self.assertEqual([x.title for x in out.records],['Issue #1','Issue #3'])
        self.assertTrue(all(x.page==out.url and not x.date for x in out.records))
        self.assertEqual(len({x.url for x in out.records}),2)
        self.assertTrue(all(x.downloadable for x in out.records))
        self.assertEqual(review.download_target(out.url,out.records[1].url,get=get),
                         'https://archive.org/download/Edge_Gaming/Edge%20Gaming%20Magazine%20003.pdf')
        with self.assertRaisesRegex(ValueError,'public PDF'):
            review.download_target(out.url,out.url+'#rdm-issue-0-2',get=get)
        with self.assertRaisesRegex(ValueError,'Invalid'):
            review.download_target(out.url,'https://elsewhere.example/details/issue',get=get)

    def test_pack_label_does_not_hide_numbered_issues_or_admit_other_titles(self):
        item='history-fixture'
        names=['All About History - 099 - 2021.pdf','All About History 90 - 2020.pdf',
               'All About History 91 - 2020.pdf','All About History 92 - 2020.pdf',
               'All About History 93 - 2020.pdf','All About History 099 Special.pdf',
               'All About History 101 Annual.pdf','Unrelated Magazine 103.pdf']
        def get(url,**kwargs):
            self.assertEqual(url,'https://archive.org/metadata/'+item)
            return response(dict(metadata=dict(identifier=item,title='All About History Treasure Trove',
                                                 mediatype='texts'),
                                 files=[dict(name=n,size='200000',source='original') for n in names]))
        out=review.inspect(item,get=get)
        self.assertEqual([row.title for row in out.records],
                         ['Issue #90','Issue #91','Issue #92','Issue #93','Issue #99'])
        self.assertEqual(review.download_target(out.url,out.records[-1].url,get=get),
                         'https://archive.org/download/history-fixture/All%20About%20History%20-%20099%20-%202021.pdf')
        self.assertEqual(review.series_label('Modern History Today'), 'modern history today')

    def test_infers_masthead_from_consistent_filenames_not_uploader_title(self):
        item='fixture-run'
        names=[f'Cinema Monthly - {n:03} - 2008.pdf' for n in range(1,7)]
        names+=['old/Cinema Monthly - 001 - 2008.pdf','Cinema Monthly Special 009.pdf',
                'Unrelated Review - 001 - 2008.pdf','Misc 01.pdf','Issue 988.pdf']
        def get(url,**kwargs):
            self.assertEqual(url,'https://archive.org/metadata/'+item)
            return response(dict(metadata=dict(identifier=item,title="Bob’s Attic Finds",mediatype='texts'),
                                 files=[dict(name=n,size='200000',source='original') for n in names]))
        out=review.inspect(item,get=get)
        self.assertEqual((out.title,len(out.records)),('Cinema Monthly',6))
        row=out.records[0]
        self.assertEqual(review.download_target(out.url,row.url,get=get),
                         'https://archive.org/download/fixture-run/Cinema%20Monthly%20-%20001%20-%202008.pdf')
        names.append('Unrelated Review - 002 - 2008.pdf')
        for operation in (lambda:review.inspect(item,get=get),
                          lambda:review.download_target(out.url,row.url,get=get)):
            with self.assertRaisesRegex(ValueError,'more than one magazine'):
                operation()
        names[:]=[f'Other Magazine - {n:03}.pdf' for n in range(1,7)]
        with self.assertRaisesRegex(ValueError,'pack changed'):
            review.download_target(out.url,row.url,get=get)

    def test_a_repeated_generic_label_does_not_turn_into_a_magazine(self):
        item='loose-pdfs'
        def get(url,**kwargs):
            return response(dict(metadata=dict(identifier=item,title='Raw backup',mediatype='texts'),
                                 files=[dict(name=f'Scan {n:03}.pdf',size='200000',source='original')
                                        for n in range(1,9)]))
        self.assertEqual(review.inspect(item,get=get).records,())

    def test_collection_resolves_public_member_only(self):
        archive='https://archive.org/details/fixture-archive'
        issue='https://archive.org/details/fixture-issue'
        def get(url, **kwargs):
            self.assertEqual(url,'https://archive.org/metadata/fixture-issue')
            self.assertFalse(kwargs['allow_redirects'])
            return response(dict(metadata=md,files=[{'name':'Issue.pdf','size':'200000','source':'original'},
                          {'name':'../wrong.pdf','size':'20','source':'original'}]))
        md=dict(identifier='fixture-issue',mediatype='texts',collection=['fixture-archive'])
        self.assertEqual(review.download_target(archive,issue,get=get),
                         'https://archive.org/download/fixture-issue/Issue.pdf')
        md['access-restricted-item']='true'
        with self.assertRaisesRegex(ValueError,'restricted'):
            review.download_target(archive,issue,get=get)
        md.pop('access-restricted-item')
        md['collection']=['unrelated']
        with self.assertRaisesRegex(ValueError,'no longer in'):
            review.download_target(archive,issue,get=get)

    def test_single_is_blocked_and_save_preserves_unverified_manual_downloads(self):
        with TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'test.db'), \
            patch.object(m.daily_scanner,'start'),patch.object(m.initial_scanner,'start'):
            m.init()
            single=review.Review('Single issue','https://archive.org/details/single',(
                review.Issue('Issue #1','','https://archive.org/details/single','https://archive.org/details/single'),))
            multiple=review.Review('Fixture Collection','https://archive.org/details/fixture-collection',tuple(
                review.Issue(f'Issue #{n}','1993-10',f'https://archive.org/details/fixture-{n:03}',
                             f'https://archive.org/details/fixture-{n:03}',n!=5) for n in range(1,6)))
            with signed_in() as client, patch.object(review,'inspect',side_effect=[single,multiple]) as inspect:
                url='/api/indexer/find'
                sources_before=m.sql('SELECT count(*) n FROM sources',one=True)['n']
                one=client.get(url+'/single/check').json()
                self.assertEqual((one['count'],one['token']),(1,None))
                denied=client.post('/api/sources/archive-review',
                    json=dict(token='fabricated-review-token',name='Single issue',category='Computing & Gaming'))
                self.assertEqual(denied.status_code,409)
                two=client.get(url+'/fixture-collection/check').json()
                self.assertEqual((two['count'],two['downloadable']),(5,4))
                self.assertEqual(m.sql('SELECT count(*) n FROM sources',one=True)['n'],sources_before)
                fields=dict(token=two['token'],name='Fixture Magazine',category='Computing & Gaming')
                saved=client.post('/api/sources/archive-review',json=fields)
                self.assertEqual(saved.status_code,200,saved.text)
                sid=saved.json()['id']
                self.assertEqual(saved.json()['issues'],5)
                again=client.post('/api/sources/archive-review',json=fields).json()
                self.assertEqual(again,{'id':sid,'added':False})
                self.assertEqual(client.get(url+'/fixture-collection/check').json(),{'source_id':sid})
                self.assertEqual(inspect.call_count,2)
                self.assertEqual(m.sql('SELECT count(*) n FROM jobs',one=True)['n'],0)
                rows=m.sql('SELECT id,free,rights,catalog_only FROM issues WHERE source_id=?',(sid,))
                self.assertEqual(len(rows),5)
                self.assertTrue(all(x['free']==0 and x['rights']=='' for x in rows))
                open_rows=[x for x in rows if not x['catalog_only']]
                self.assertEqual(len(open_rows),4)
                self.assertEqual(client.post('/api/download/'+str(rows[-1]['id'])).status_code,400)
                self.assertEqual(m.sql('SELECT count(*) n FROM jobs',one=True)['n'],0)
                iid=open_rows[0]['id']
                with patch.object(m,'schedule_download') as schedule:
                    self.assertEqual(client.post('/api/download/'+str(iid)).status_code,200)
                    schedule.assert_called_once()
                # A deleted metadata source can be re-added without duplicate issues.
                m.sql("UPDATE issues SET catalog_only=1 WHERE source_id=?",(sid,))
                client.delete(f'/api/sources/{sid}')
                saved_again=client.post('/api/sources/archive-review',json=fields)
                self.assertEqual(saved_again.status_code,200,saved_again.text)
                self.assertEqual(m.sql('SELECT catalog_only FROM issues WHERE id=?',(iid,),True)['catalog_only'],0)
                self.assertEqual(m.sql('SELECT count(*) n FROM jobs',one=True)['n'],1)

    def test_worker_saves_a_queue_requested_pdf_and_rejects_automatic(self):
        from threading import Event
        import fitz

        with TemporaryDirectory() as tmp, patch.object(m,'DB',Path(tmp)/'test.db'), \
            patch.object(m,'ROOT',Path(tmp)/'magazines'), patch.object(m,'COVERS',Path(tmp)), \
            patch.object(m.daily_scanner,'start'),patch.object(m.initial_scanner,'start'):
            m.init()
            p='https://archive.org/details/fixture-pack'
            row=review.Issue('Issue #2','2020-01',p+'#rdm-issue-0-2',p,True)
            sid=m.source('Fixture Magazine',p,review.KIND,'Computing & Gaming')
            with m.connect(m.DB) as db:
                m.store_archive_review(db,sid,'Fixture Magazine',review.Review('Fixture Magazine',p,(row,)))
            issue=m.sql('SELECT id FROM issues WHERE source_id=?',(sid,),True)['id']
            dest=str(m.ROOT)
            jid=m.sql('INSERT INTO jobs(issue_id,status,destination) VALUES(?,?,?)',(issue,'queued',dest))
            with fitz.open() as document:
                document.new_page().insert_text((40,40),'A synthetic magazine page')
                content=document.tobytes()
            class File:
                headers={'Content-Type':'application/pdf','Content-Length':str(len(content))}
                def __enter__(self): return self
                def __exit__(self,*_): pass
                def iter_content(self,_): yield content
            pdf='https://archive.org/download/fixture-pack/Issue%20002.pdf'
            with patch.object(review,'download_target',return_value=pdf) as resolve, patch.object(m,'fetch',return_value=File()) as fetch:
                m.download(jid,issue,dest,Event())
                resolve.assert_called_once_with(p,row.url)
                fetch.assert_called_once_with(pdf,archive_download=True,allowed_url=m.nintendo_power.archive_host)
                saved=m.sql('SELECT local_path,rights,free,pages FROM issues WHERE id=?',(issue,),True)
                self.assertEqual((saved['rights'],saved['free'],saved['pages']),('',0,1))
                self.assertEqual(Path(saved['local_path']).read_bytes(),content)
                self.assertEqual(m.sql('SELECT status FROM jobs WHERE id=?',(jid,),True)['status'],'complete')
                auto=m.sql('INSERT INTO jobs(issue_id,status,destination,origin) VALUES(?,?,?,?)',(issue,'queued',dest,'automatic'))
                m.download(auto,issue,dest,Event())
                self.assertEqual(m.sql('SELECT status FROM jobs WHERE id=?',(auto,),True)['status'],'failed')
                self.assertEqual(resolve.call_count,1)
