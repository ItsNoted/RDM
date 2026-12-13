
"""Known free publisher/archive layouts; do not follow generic document links."""
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

ARCHIVES={
'NASA Spaceport Magazine':'https://www.nasa.gov/centers-and-facilities/kennedy/spaceport-magazine/',
'Wild Flower Society Magazine':'https://thewildflowersociety.org.uk/wfs-magazines-past-issues/',
'WIPO Magazine':'https://www.wipo.int/en/web/wipo-magazine/archive',
'Wildlife Express':'https://idfg.idaho.gov/media/wildlife-express/archive',
'FAA Safety Briefing':'https://www.faa.gov/newsroom/safety-briefing/archived-faa-safety-briefing-magazine-issues',
'The Messenger':'https://messenger.eso.org/',
'Econ Focus':'https://www.richmondfed.org/publications/research/econ_focus/archive',
'Landscape Management':'https://archive.lib.msu.edu/tic/wetrt/browse.html',
'Fire Management Today':'https://www.fs.usda.gov/managing-land/fire/fire-management-today',
'Cornell CALS Magazine':'https://cals.cornell.edu/about/newsroom/cals-magazine',
'PCLinuxOS Magazine':'https://www.pclosmag.com/pdf.html',
}
KEYS=dict(zip(ARCHIVES.values(),('nasa','flowers','wipo','wildlife','faa','eso','econ','land','fire','cornell','pclos')))
CERN='https://cerncourier.com/p/magazine/'
MAGPI='https://magazine.raspberrypi.com/issues'
FREEBSD='https://freebsdfoundation.org/our-work/journal/browser-based-edition/'
WIREFRAME='https://magazine.raspberrypi.com/collections/wireframe'
WIREFRAME_PDFS=(
    (2,'024','WF_02_Digital_Edition_v3.pdf'),
    (8,'035','Wireframe08.pdf'),
    (14,'081','Wireframe14.pdf'),
    (25,'259','Wireframe25.pdf'),
    (26,'262','Wireframe26.pdf'),
)
KEYS.update({CERN:'cern',MAGPI:'magpi',FREEBSD:'freebsd',WIREFRAME:'wireframe'})
UUID=r'[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}'
CORNELL='https://ecommons.cornell.edu'
SCOPE='4f31945b-b2b1-4259-8360-8e84a89f7d3b'
MONTHS='jan feb mar apr may jun jul aug sep oct nov dec'.split()

def links(doc,base):
    for a in doc.select('a[href]'):
        url=urljoin(base,a['href']).split('#',1)[0]
        u=urlsplit(url)
        if u.scheme=='https' and u.hostname and u.netloc==u.hostname:
            label=' '.join(a.get_text(' ',strip=True).split())
            yield a,url,u.hostname,unquote(u.path),label

def candidate(k,a,url,host,path,label,context,base,base_host):
    name=path.rsplit('/',1)[-1].lower()
    pdf=name.endswith('.pdf')
    if k=='nasa' and host in ('www.nasa.gov','www3.nasa.gov','nasa.gov') and pdf and re.fullmatch(r'Spaceport Magazine,\s*.+\b20\d{2}',label,re.I):
        return re.sub(r'^Spaceport Magazine,\s*','',label,flags=re.I),''
    if k=='flowers' and host==base_host and pdf and re.search(r'wfs.?magazine|wild.?flower',name,re.I):
        if re.fullmatch(r'WFS Magazine #\d+.+\b20\d{2}',label,re.I): return label,''
        if m:=re.search(r'wfs[-_ ]*magazine[-_ ]*(\d+)[-_ ]*(.+?)\.pdf$',name,re.I): return f'Issue {m[1]} · {m[2].replace("-", " ").title()}',''
    if k=='wipo' and host==base_host and pdf and ('/edocs/pubdocs/en/' in path or '/wipo_magazine/en/pdf/' in path):
        m=re.search(r'121-(20\d{2})-(\d+)-en',name) or re.search(r'121_(20\d{2})_(\d+)',name)
        if m:return f'{m[1]} · Issue {int(m[2])}',m[1]
    if k=='wildlife' and host==base_host and pdf and name.startswith('wildlife-express') and label and not re.search(r'activit|worksheet|teacher|coloring|calendar|index|archive|poster',name+' '+label,re.I):
        m=re.search(r'[-_]([01]\d)([012]\d)\.pdf$',name)
        date=f'20{m[2]}-{m[1]}' if m and 1<=int(m[1])<=12 else ''
        return label,date
    if k=='faa' and host in ('www.faa.gov','cms.faa.gov') and pdf and path.startswith('/sites/faa.gov/files/'):
        if re.search(r'crossword|chart|poster|infographic|calendar|article|checklist|media.?kit',name,re.I):return None
        if base==ARCHIVES['FAA Safety Briefing']:
            if re.fullmatch(r'[A-Za-z]+(?:/[A-Za-z]+)? 20\d{2}',label):return label,''
        elif re.search(r'^(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|spring|summer|fall|winter)|faa.?safety.?briefing)',name,re.I) or re.search(r'\b(full (?:issue|magazine)|download the .+ issue)\b',label,re.I):
            return context or label,''
    if k=='eso' and host in ('www.eso.org','eso.org','cdn.eso.org','cdn3.eso.org','elt.eso.org') and pdf and label.casefold()=='read the full pdf':
        m=re.search(r'messenger(?:-no|_)(0*\d+)',name)
        if m:return f'Issue {int(m[1])}', ''
    if k=='econ' and host==base_host and pdf and path.lower().endswith('/full_issue.pdf') and '/econ_focus/' in path.lower():
        return context or label,''
    if k=='land' and host==base_host and pdf and label.casefold()=='full issue pdf' and (m:=re.fullmatch(r'/tic/wetrt/article/((?:19|20)\d{2})([a-z]{3})\.pdf',path,re.I)):
        if m[2].lower() in MONTHS:
            month=MONTHS.index(m[2].lower())+1
            import calendar
            return f'{calendar.month_name[month]} {m[1]}',f'{m[1]}-{month:02}'
    if k=='fire' and host==base_host and pdf and '/fire-management-today/' in path and (m:=re.fullmatch(r'fmt-(?:vol-?)?(\d+)-n?(\d+)(?:[-_].*)?\.pdf',name,re.I)):
        return f'Volume {m[1]}, Issue {m[2]}',''
    if k=='cern' and host=='cerncourier.com' and pdf and re.fullmatch(r'cerncourier20\d{2}[a-z]+-?digitaledition\.pdf',name,re.I) and re.fullmatch(r'[A-Za-z]+(?:/[A-Za-z]+)?\s+20\d{2}',label):
        return label,''
    if k=='freebsd' and host==base_host and pdf and path.startswith('/wp-content/uploads/') and re.search(r'download\s+the\s+full\s+(?:issue|pdf)\b',a.parent.get_text(' ',strip=True),re.I):
        return context,''
    if k=='cornell' and host=='ecommons.cornell.edu' and re.fullmatch('/bitstreams/'+UUID+'/download',path,re.I) and re.search(r'^periodiCALS.+\.pdf(?:\s|$)',label,re.I):
        return context,''
    if k=='pclos' and host in ('www.pclosmag.com','pclosmag.com') and path=='/download.php' and label.casefold()=='pdf':
        fields=parse_qs(urlsplit(url).query)
        vals=[v for lst in fields.values() for v in lst if re.fullmatch(r'\d{4}-?\d{2}\.pdf',v,re.I)]
        if len(vals)==1:
            digits=vals[0][:-4].replace('-','')
            for year,month in ((digits[:4],digits[4:]),(digits[2:],digits[:2])):
                if year.startswith('20') and 1<=int(month)<=12:
                    import calendar
                    return f'{calendar.month_name[int(month)]} {year}',f'{year}-{month}'
    return None

def scan(source_url,doc,base,fetch,html,issue,issue_date,sid,title,known_magpi=None):
    k=KEYS[source_url]
    original=urlsplit(source_url).hostname
    if urlsplit(base).hostname!=original: raise ValueError('Unexpected publisher archive host')
    if k=='wireframe':
        count=0
        for number,key,filename in WIREFRAME_PDFS:
            url=f'https://magazines-static.raspberrypi.org/issues/full_pdfs/000/000/{key}/original/{filename}'
            try:
                with fetch(url) as pdf:
                    if pdf.raw.read(5)!=b'%PDF-':continue
                issue(sid,title,f'Issue {number:03}','',url,'',base)
                count+=1
            except OSError:continue
        return count
    if k=='magpi':
        return scan_magpi(doc,base,fetch,html,issue,sid,title,known_magpi or set())
    roots=[(doc,base)]
    if k=='freebsd':
        for _ in range(7):
            last,page=roots[-1]
            n=last.select_one('a.next.page-numbers[href]')
            if not n:break
            u=urlsplit(urljoin(page,n['href']))
            if u.scheme!='https' or u.netloc!=original or u.path!=urlsplit(FREEBSD).path or not re.fullmatch(r'paged=\d+',u.query):break
            with fetch(u.geturl()) as r:
                if urlsplit(r.url).hostname!=original:break
                roots.append((html(r),r.url))
    results={}

    def collect(doc,url,context=''):
        fresh={}
        for a,endpoint,h,path,label in links(doc,url):
            q=candidate(k,a,endpoint,h,path,label,context,url,original)
            if not q or not q[0]: continue
            name,date=q
            if k=='cornell':
                endpoint=CORNELL+'/server/api/core/bitstreams/'+path.split('/')[2]+'/content'
            fresh.setdefault(endpoint,(name[:150],date or issue_date(context or name),url))
        return fresh

    results.update(collect(doc,base))
    rules={
        'faa':r'/newsroom/safety-briefing/[^/]*(?:20\d{2}|issue)[^/]*/?',
        'eso':r'/\d{1,4}/?',
        'econ':r'/publications/research/econ_focus/20\d{2}/q[1-4](?:[-_]q[1-4])?/?',
        'land':r'/tic/wetrt/(?:19|20)\d{2}\.html',
        'freebsd':r'/our-work/journal/browser-based-edition/[a-z0-9-]+/?',
        'fire':r'/managing-land/fire/fire-management-today/fire-management-today-volume-\d+-issue-\d+/?',
    }
    allowed={'www.faa.gov','cms.faa.gov'} if k=='faa' else {original}
    pages={}
    if k in rules:
        for a,u,h,path,label in (a for x,y in roots for a in links(x,y)):
            if h not in allowed or not re.fullmatch(rules[k],path,re.I):continue
            if k=='faa':
                if not re.search(r'\bdownload\b.+\bissue\b',label,re.I):continue
                label=re.sub(r'^Download the | issue$', '',label,flags=re.I)
            if label or u not in pages:pages[u]=label
        if k=='land':
            # Keep an older full-issue year in the bounded scan alongside recent years.
            pages=dict(list(pages.items())[:22]);pages.setdefault('https://archive.lib.msu.edu/tic/wetrt/1994.html','1994')
    if k=='cornell':
        params=urlencode({'scope':SCOPE,'size':30,'query':'periodiCALS'})
        with fetch(CORNELL+'/server/api/discover/search/objects?'+params) as r:
            if urlsplit(r.url).hostname!='ecommons.cornell.edu':raise ValueError('Unexpected Cornell repository host')
            payload=r.json()
        hits=payload['_embedded']['searchResult']['_embedded']['objects']
        for hit in hits:
            record=hit['_embedded']['indexableObject']
            label=record.get('name',''); ident=record.get('uuid','')
            if re.fullmatch(UUID,ident) and re.fullmatch(r'periodiCALS (?:Vol\..*Issue.*|(?:Spring|Summer|Fall|Winter)\s+20\d{2})',label,re.I):
                pages[CORNELL+'/entities/publication/'+ident]=label
        allowed={'ecommons.cornell.edu'}

    def load(pair):
        url,label=pair
        try:
            with fetch(url) as r:
                if urlsplit(r.url).hostname not in allowed:return {}
                sub=html(r)
                final=r.url
            if k=='freebsd':
                h=sub.select_one('h1.post-title'); subhead=sub.select_one('h4.post-subtitle')
                if not h or not subhead:return {}
                label=subhead.get_text(' ',strip=True)+' · '+h.get_text(' ',strip=True)
            if k=='eso' and not label:
                label='Issue '+urlsplit(url).path.strip('/')
            return collect(sub,final,label)
        except Exception:
            return {}

    if pages:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for batch in pool.map(load,list(pages.items())[:65 if k=="freebsd" else 36]):
                for url,row in batch.items():results.setdefault(url,row)
    for endpoint,(name,date,page) in results.items():
        issue(sid,title,name,date,endpoint,'',page)
    return len(results)



def scan_magpi(doc,base,fetch,html,issue,sid,title,known):
    host='magazine.raspberrypi.com'
    def read(url):
        try:
            with fetch(url) as r:
                if urlsplit(r.url).hostname==host:return html(r),r.url
        except Exception:return None
    def pg(u):
        u=urlsplit(u); q=parse_qs(u.query)
        if u.netloc==host and u.path=='/issues' and set(q)=={'page'} and len(q['page'])==1 and q['page'][0].isdigit():
            return int(q['page'][0])
        return 0
    pages=max([pg(u) for _,u,*_ in links(doc,base)]+[1])
    with ThreadPoolExecutor(max_workers=3) as worker:
        archives=[(doc,base)]+[v for v in worker.map(read,[MAGPI+'?'+urlencode({'page':n}) for n in range(2,min(pages,24)+1)]) if v]
        index={int(m[1]):u for a,b in archives for _,u,h,path,_ in links(a,b) if h==host and (m:=re.fullmatch(r'/issues/(\d+)/?',path))}
        def collect(pair):
            n,u=pair
            if n in known:return None
            loaded=read(u)
            if not loaded:return None
            soup,detail=loaded
            landing=next((link for _,link,h,path,label in links(soup,detail) if h==host and path==f'/issues/{n}/pdf' and re.fullmatch(r'(?:free pdf download|download (?:the |free )?pdf|pdf download|get (?:your )?free pdf)',label,re.I)),None)
            if not landing:return None
            dt=soup.find('time',attrs={'datetime':True})
            date=(dt.get('datetime','') if dt else '')[:10]
            cover=soup.select_one('meta[property="og:image"][content]')
            image=cover['content'] if cover and urlsplit(cover['content']).hostname==host else ''
            return n,u,landing.rstrip('/')+'/download',date,image
        total=len(known&set(index))
        for r in worker.map(collect,sorted(index.items(),reverse=True)):
            if not r:continue
            n,page,pdf,date,img=r
            issue(sid,title,f'Issue {n:03}',date,pdf,img,page)
            total+=1
    return total
