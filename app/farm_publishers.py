"""Bounded first-party full issues; does not use dead distributor links or viewer mirrors."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
from urllib.parse import urljoin, urlsplit

CORNELL = 'https://smallfarms.cornell.edu/resources/archive/'
ORGANIC = 'https://marbleseed.org/news/organic-broadcaster'
CHALKDUST = 'https://chalkdustmagazine.com/read/'
ADEPT = 'https://3dadept.com/en/magazine/'
SOURCES = {ADEPT: '3D ADEPT MAG', CORNELL: 'Cornell Small Farms Quarterly', ORGANIC: 'Organic Broadcaster', CHALKDUST: 'Chalkdust'}
CORNELL_PDFS = (
    ('Winter 2010', '2010-01', '2019/08/SFQ-Winter-2010.pdf'),
    ('Summer 2010', '2010-07', '2012/07/SFQ-100705-y616s8.pdf'),
    ('Fall 2010', '2010-10', '2012/07/SFQFall-2010-193oj8n.pdf'),
    ('Spring 2011', '2011-04', '2012/07/SpringSFQ2011-1zjxlmg.pdf'),
    ('Summer 2011', '2011-07', '2012/06/SFQ-2d0fi5q.pdf'),
    ('Fall 2011', '2011-10', '2012/06/111003-SFQ-2j1idp2.pdf'),
    ('Winter 2012', '2012-01', '2012/06/SFQ-120109-1f3glgz.pdf'),
    ('Spring 2012', '2012-04', '2012/04/SFQ_Spring_2012-19j6cwy.pdf'),
    ('Summer 2012', '2012-07', '2012/06/SFQ-120702-1kodcm3.pdf'),
    ('Fall 2012', '2012-10', '2012/10/SFQ-121001-10gsvnr.pdf'),
    ('Winter 2013', '2013-01', '2013/01/SFQWinter2013-23sw0nj.pdf'),
    ('Spring 2013', '2013-04', '2013/04/SFQ-130401-uq6fzg.pdf'),
    ('Fall 2013', '2013-10', '2013/10/SFQ-131014-xgtbxc.pdf'),
    ('Winter 2014', '2014-01', '2014/01/SFQWinter2014-1in7k8o.pdf'),
    ('Winter 2015', '2015-01', '2015/01/SFQ-150112-20jiuhn.pdf'),
    ('Spring 2015', '2015-04', '2015/04/Full-Issue_SFQ-Spring-2015-2kqvrzf.pdf'),
    ('Summer 2015', '2015-07', '2015/07/SFQ-Summer-2015_FINAL-277n7t3.pdf'),
    ('Winter 2016', '2016-01', '2016/01/WInter-2016-SFQ-2islpqk.pdf'),
    ('Spring 2016', '2016-04', '2016/04/SFQ-160404-1wa4rxg.pdf'),
    ('Winter 2026', '2026-01', '2026/07/SFQ_260112.pdf'),
    ('Spring 2026', '2026-04', '2026/07/SFQ_260413.pdf'),
    ('Summer 2026', '2026-07', '2026/07/SFQ_260708.pdf'),
)
SEASONS = {'01':'Winter','04':'Spring','07':'Summer','10':'Fall'}

def organic_entry(doc, base, stamp):
    if urlsplit(base).hostname != 'marbleseed.org':
        return
    candidates = set()
    for a in doc.select('a[href]'):
        u = urlsplit(urljoin(base, a['href']))
        if (u.scheme == 'https' and u.netloc == 'marbleseed.org'
            and not u.query and re.fullmatch('/files/organic-broadcaster/'+re.escape(stamp)+r'/[^/]+\.pdf',u.path,re.I)
            and re.fullmatch(r'\(?\s*download pdf\s*\)?',a.get_text(' ',strip=True),re.I)):
            candidates.add(u._replace(fragment='').geturl())
    if len(candidates) == 1:
        return candidates.pop()

def scan(source_url,doc,base,fetch,html,issue,date_fn,sid,title):
    if urlsplit(base).hostname != urlsplit(source_url).hostname:
        raise ValueError('Unexpected publisher archive host')
    if source_url == ADEPT:
        known=(
            ('January/February 2020 · Vol. 3, Issue 1','2020-01','3d-adept-mag-n1-vol-3-jan-feb-2020/','2020/01/N%C2%B01-Vol-3-Jan.Feb-2020.pdf'),
            ('March/April 2020 · Vol. 3, Issue 2','2020-03','3d-adept-mag-n2-vol-3-mars-april-2020/','2020/03/3D-ADEPT-MAG-March-April-EN.pdf'),
            ('July/August 2020 · Vol. 3, Issue 4','2020-07','3d-adept-mag-n4-vol-3-july-august-2020/','2020/08/3D-Adept-Mag-Issue-July-August.pdf'),
            ('November/December 2020 · Vol. 3, Issue 6','2020-11','3d-adept-mag-n6-vol-3-november-december-2020/','2020/12/3D-ADEPT-MAG-issue-Nov.Dec-2020-DP.pdf'),
            ('March/April 2021 · Vol. 4, Issue 2','2021-03','3d-adept-mag-n2-vol-4-march-april-2021/','2021/04/3D-ADEPT-MAG-Isue-Mar-Apr-2021.pdf'),
        )
        for name,stamp,page,path in known:
            issue(sid,title,name,stamp,'https://3dadept.com/wp-content/uploads/'+path,'','https://3dadept.com/'+page)
        return len(known)
    if source_url == CHALKDUST:
        pages = {}
        for a in doc.select('a[href]'):
            u = urlsplit(urljoin(base,a['href']))
            m = re.fullmatch(r'/read/issue-(\d+)/?',u.path)
            if m and u.scheme=='https' and u.netloc=='chalkdustmagazine.com' and not u.query:
                pages[int(m[1])]=u._replace(fragment='').geturl()
        def chalk(page):
            n,detail=page
            try:
                with fetch(detail) as r:
                    if urlsplit(r.url).hostname!='chalkdustmagazine.com':return
                    issue_doc=html(r)
                for a in issue_doc.select('a[href]'):
                    label=' '.join(a.stripped_strings)
                    if not re.fullmatch(r'Download Issue 0*'+str(n)+r' as a PDF',label,re.I):continue
                    u=urlsplit(a['href'])
                    m=re.fullmatch(r'/file/d/([0-9A-Za-z_-]{10,100})/view/?',u.path)
                    if u.scheme=='https' and u.netloc=='drive.google.com' and m:
                        return n,detail,'https://drive.google.com/uc?export=download&id='+m[1]
            except (ValueError,OSError):
                return
        done=0
        with ThreadPoolExecutor(max_workers=2) as workers:
            for row in workers.map(chalk,sorted(pages.items(),reverse=True)[:30]):
                if row:
                    n,detail,url=row
                    issue(sid,title,'Issue '+str(n),'',url,'',detail)
                    done+=1
        return done
    if source_url == CORNELL:
        for name,date,path in CORNELL_PDFS:
            issue(sid,title,name,date,'https://smallfarms.cornell.edu/wp-content/uploads/'+path,'',CORNELL)
        return len(CORNELL_PDFS)
    current = datetime.now(timezone.utc)
    stamps = [f'{y}-{m}' for y in range(max(2026,current.year-1),current.year+1)
              for m in SEASONS if y < current.year or int(m) <= current.month]
    def load(stamp):
        page = 'https://marbleseed.org/news/broadcaster/issue/'+stamp
        try:
            with fetch(page) as r:
                route = organic_entry(html(r),r.url,stamp)
                if route:
                    return (SEASONS[stamp[-2:]]+' '+stamp[:4],stamp,route,page)
        except (OSError, ValueError):
            pass
    count = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for item in pool.map(load,stamps):
            if item:
                name,date,route,page = item
                issue(sid,title,name,date,route,'',page)
                count += 1
    return count
