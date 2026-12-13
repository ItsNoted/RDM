"""Bounded public archive discovery. Never request borrowed or private files."""
import re, json, time
from datetime import datetime, timezone
from urllib.parse import urlencode, quote, urlparse, urljoin

PRESETS=[('Internet Archive Magazine Rack','https://archive.org/details/magazine_rack','public_archive'),('Biodiversity Heritage Library','https://archive.org/details/biodiversity','public_archive'),('Media History Digital Library','https://archive.org/details/mediahistory','public_archive'),('Modernist Journals Project','https://modjourn.org/journal/','modernist')]
TITLES=['Popular Mechanics','Popular Science','Scientific American','National Geographic','Radio News','QST','Radio Craft','Motor','The Horseless Age','Photoplay','The Electrical Experimenter','The Garden Magazine','Amazing Stories','Weird Tales','The Strand Magazine','The Century Magazine']
def cutoff(): return datetime.now(timezone.utc).year-96

def scalar(v): return str(v[0] if isinstance(v,list) and v else v or '')
def truth(v): return scalar(v).lower() not in ('','0','false','no','none')
def year_of(v):
    m=re.match(r'^((?:17|18|19|20)\d{2})(?:-\d{2}(?:-\d{2})?)?$',scalar(v).strip())
    return int(m[1]) if m else None

def rights(m):
    # Explicit archive assertions only; publication age alone is not enough.
    raw=' '.join(str(m.get(k,'')) for k in ('rights','licenseurl','copyright','copyrightstatus','usage')).lower()
    if re.search(r'not (?:in the )?public domain|may not be|copyrighted|all rights reserved|in copyright|permission required|no known copyright',raw): return ''
    if re.search(r'https?://creativecommons\.org/publicdomain/(?:mark|zero)/1\.0(?:/|\b)|https?://rightsstatements\.org/vocab/NoC-US/1\.0/?',raw,re.I) or re.search(r'\bpublic domain\b',raw):
        return 'Archive metadata: '+raw[:350]
    return ''

def collection(url):
    u=urlparse(url); m=re.fullmatch(r'/details/([A-Za-z0-9_.-]+)/?',u.path)
    if u.scheme!='https' or u.hostname!='archive.org' or not m: raise ValueError('Use an Internet Archive collection URL: https://archive.org/details/collection_id')
    return m[1]

def read_json(fetch,url):
    with fetch(url) as r:
        b=bytearray()
        for chunk in r.iter_content(65536):
            b.extend(chunk)
            if len(b)>10*1024*1024: raise ValueError('Archive response too large')
        return json.loads(b)

def identifier(v):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,200}',v): raise ValueError('Invalid archive identifier')
    return v

def search(fetch,source,q='',page=1,lo=1700,hi=None):
    hi=min(hi or cutoff(),cutoff()); lo=max(1700,lo)
    if lo>hi: return {'items':[],'total':0,'page':page}
    # No raw Solr expressions from user input.
    term=re.sub(r'[^\w\s.-]',' ',q).strip()[:120]
    query=f'collection:{collection(source["url"])} AND mediatype:texts AND year:[{lo} TO {hi}] AND (licenseurl:*publicdomain* OR rights:"public domain" OR copyrightstatus:"public domain")'
    if term: query+=f' AND title:"{term}"'
    params=[('q',query),('fl[]','identifier'),('fl[]','title'),('fl[]','date'),('fl[]','year'),('rows',20),('page',page),('sort[]','identifier asc'),('output','json')]
    result=read_json(fetch,'https://archive.org/advancedsearch.php?'+urlencode(params))['response']
    items=[]
    for d in result.get('docs',[]):
        try: key=identifier(scalar(d.get('identifier')))
        except ValueError: continue
        items.append(dict(key=key,title=scalar(d.get('title')),date=scalar(d.get('date') or d.get('year')),cover='https://archive.org/services/img/'+key,page='https://archive.org/details/'+key))
    return dict(items=items,total=int(result.get('numFound',0)),page=page)

def metadata(fetch,source,key,publication=''):
    key=identifier(key); doc=read_json(fetch,'https://archive.org/metadata/'+key); m=doc.get('metadata',{})
    if collection(source['url']) not in ([m.get('collection')] if isinstance(m.get('collection'),str) else m.get('collection',[])): raise ValueError('Item is not in the selected archive')
    if any(truth(m.get(k)) or truth(doc.get(k)) for k in ('access-restricted-item','is_dark','private','restricted','no-download')) or scalar(m.get('mediatype'))!='texts': raise ValueError('Restricted or non-text item')
    date=scalar(m.get('date') or m.get('year')); y=year_of(date); evidence=rights(m)
    if not y or y>cutoff() or not evidence: raise ValueError('Public-domain status or eligible publication date not established')
    pdfs=[f for f in doc.get('files',[]) if scalar(f.get('name')).lower().endswith('.pdf') and not truth(f.get('private')) and not truth(f.get('restricted')) and not truth(f.get('access-restricted-item')) and not re.search(r'encrypted|lcp|drm',scalar(f.get('format')),re.I) and not re.search(r'[_\.-](?:encrypted|lcp|drm)\.pdf$',scalar(f.get('name')),re.I)]
    if not pdfs: raise ValueError('No unrestricted PDF available')
    pdfs.sort(key=lambda f: (scalar(f.get('format'))!='Text PDF',scalar(f.get('name'))))
    filename=scalar(pdfs[0]['name']); title=scalar(m.get('title')) or key
    # Prefer catalog serial title, then known magazine name, then a conservative title cleanup.
    pub=scalar(m.get('series') or m.get('publication'))
    if not pub: pub=next((t for t in sorted(TITLES,key=len,reverse=True) if re.match(re.escape(t)+r'\b',title,re.I)), '')
    if not pub: pub=re.split(r'\s*[:;,]\s*|\s+(?:vol(?:ume)?\.?\s*\d|no\.?\s*\d|issue\s*\d|(?:18|19)\d{2}\b)',title,maxsplit=1,flags=re.I)[0].strip() or title
    return dict(publication=(publication.strip() or pub)[:150],title=title[:250],date=date,url='https://archive.org/download/'+key+'/'+quote(filename,safe=''),cover='https://archive.org/services/img/'+key,page='https://archive.org/details/'+key,description=scalar(m.get('description'))[:1200],rights=evidence)

def modernist(fetch,html,source):
    # Follow the university's journal -> issue -> explicitly offered PDF links.
    def get(url):
        with fetch(url) as r: return html(r)
    def links(doc,base,pattern):
        seen=set()
        for a in doc.select('a[href]'):
            u=urljoin(base,a['href']); p=urlparse(u); label=a.get_text(' ',strip=True)
            if p.hostname=='modjourn.org' and re.fullmatch(pattern,p.path) and u not in seen and label:
                seen.add(u); yield u,label
    base=source['url']; root=get(base)
    if re.fullmatch(r'/journal/[^/]+/?',urlparse(base).path): journals=[(base,root.find('h1').get_text(' ',strip=True) if root.find('h1') else urlparse(base).path.strip('/').split('/')[-1].replace('-',' ').title())]
    else: journals=list(links(root,base,r'/journal/[^/]+/?'))[:5]
    for journal,pub in journals:
        pub=re.sub(r'\s+(?:18|19)\d{2}\s*[—–-].*','',pub).strip()
        doc=root if journal==base else get(journal)
        for page,label in list(links(doc,journal,r'/issue/[^/]+/?'))[:30]:
            d=re.search(r'\b((?:18|19)\d{2}-\d{2}-\d{2})\b',label)
            if not d or year_of(d[1])>cutoff(): continue
            try:
                p=get(page); text=p.get_text(' ',strip=True).lower()
                if 'public domain status in the united states' not in text: continue
                a=next((a for a in p.select('a[href]') if a.get_text(' ',strip=True).lower()=='pdf' and urlparse(urljoin(page,a['href'])).hostname=='repository.library.brown.edu'),None)
                if not a: continue
                img=next((i for i in p.select('img[src]') if urlparse(urljoin(page,i['src'])).hostname=='repository.library.brown.edu'),None)
                yield dict(publication=pub,title=label,date=d[1],url=urljoin(page,a['href']),cover=urljoin(page,img['src']) if img else '',page=page,description='Modernist Journals Project digital edition',rights='Modernist Journals Project: public domain in the United States')
            except Exception: continue
            time.sleep(.25)
