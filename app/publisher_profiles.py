
"""Small allowlisted publisher profiles for free full magazine issues.

This scanner does not infer pages, alter requests to get past an access check,
follow file hosts, import unrelated articles, or start downloads.
"""
from calendar import month_name
from concurrent.futures import ThreadPoolExecutor
from html import unescape
import json, re
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

PROFILES=json.loads(Path(__file__).with_name('publisher_profiles.json').read_text())
SOURCES={p['url']:p for p in PROFILES}
assert len(SOURCES)==len(PROFILES)

def entries(doc,base,profile):
    roots=doc.select(profile['selector']) if profile.get('selector') else [doc.select_one('main') or doc]
    selector='a[href],item enclosure[url],item link'+(',iframe[src]' if profile.get('frame_viewer') else '')
    for a in (a for root in roots for a in root.select(selector)):
        raw=a.get('href') or a.get('url') or (a.get('src') if a.name=='iframe' else '') or ''
        if not raw:continue
        target=urljoin(base,unescape(raw)).split('#',1)[0]
        u=urlsplit(target)
        # This publisher's own archive emits a malformed same-host Drupal URL.
        if profile.get('unwrap_publisher_file') and u.hostname==urlsplit(profile['url']).hostname:
            same=unquote(u.path)
            prefix='/index.php/https://'+u.hostname+'/sites/default/files/'
            if same.startswith(prefix):
                rest=same.removeprefix(prefix)
                if not re.fullmatch(r'20\d{2}-\d{2}/[^/]+\.pdf', rest, re.I) or '..' in rest:continue
                target='https://'+u.hostname+'/sites/default/files/'+quote(rest,safe='/')
                u=urlsplit(target)
        # Direct full PDF explicitly passed to the publisher's own public viewer.
        param=profile.get('viewer_paths',{}).get(u.path) if u.netloc==profile.get('viewer_host') else None
        if a.name=='iframe' and not param:continue
        if u.scheme=='https' and param:
            options=parse_qs(u.query).get(param,[])
            if len(options)!=1:continue
            candidate=urlsplit(options[0])
            if candidate.scheme!='https' or candidate.netloc!=u.netloc or candidate.query:continue
            u=candidate._replace(fragment='');target=u.geturl()
        if u.scheme=='http' and u.netloc in profile.get('upgrade_http_hosts',[]):
            target='https:'+target[5:]
            u=urlsplit(target)
        if u.scheme!='https' or u.netloc.lower()!=u.hostname:continue
        if u.netloc!=u.hostname:
            u=u._replace(netloc=u.hostname);target=u.geturl()
        if profile.get('trim_pdf_trailing_space') and u.netloc == urlsplit(profile['url']).netloc:
            clean = re.sub(r'(\.pdf)(?:%20)+$', r'\1', u.path, flags=re.I)
            if clean != u.path:
                u = u._replace(path=clean); target = u.geturl()
        if profile.get('normalize_paths'):
            u=u._replace(path=quote(unquote(u.path),safe='/'));target=u.geturl()
        if u.netloc in profile.get('canonical_hosts',{}):
            u=u._replace(netloc=profile['canonical_hosts'][u.netloc]);target=u.geturl()
        label=' '.join(a.get_text(' ',strip=True).split())
        if a.name=='enclosure':
            item=a.find_parent('item')
            if item and item.title:label=item.title.get_text(' ',strip=True)
        fallback=(a.get('aria-label') or a.get('title') or (a.img.get('alt','') if a.img else '')).strip()
        hint=''
        if profile.get('context_pattern'):
            parents=list(a.parents)[:int(profile.get('context_levels',2))]
            if profile.get('context_container'):
                parents=[node for node in parents if profile['context_container'].lstrip('.') in (node.get('class') or [])]
            for parent in parents:
                text=parent.get_text(' ',strip=True)[:350]
                if profile.get('context_container'):
                    hd=parent.find(re.compile(r'^h[2-5]$'))
                    if hd:text=hd.get_text(' ',strip=True)
                m=re.search(profile['context_pattern'],text,re.I)
                if m:
                    hint=m[0]
                    break
        yield target,u.hostname,unquote(u.path),label or fallback,hint

def name_and_date(p,path,label,context,date_fn,hint=''):
    name=Path(path).stem
    if override := p.get('title_overrides',{}).get(Path(path).name.casefold()):
        return override,date_fn(override)
    if p.get('unwrap_publisher_file'):
        if name=='Winter - A natter about bats':
            return 'Winter 2023 | Habitats','2023'
        label=re.sub(r'(?:_\d+)?\.pdf$','',label,flags=re.I)
    if hint: return hint,date_fn(hint)
    if p.get('title_pattern'):
        m=re.search(p['title_pattern'],label if p.get('title_input')=='label' else path,re.I)
        if m:
            parts=m.groupdict(default='')
            if p.get('title_uses_label'):parts['label']=label
            if p.get('label_as_month'):parts['mon']=label[:3]
            if p.get('label_year_from_context') and re.fullmatch(r'20\d{2}', context):
                parts['year']=context
            if parts.get('short_year') and p.get('short_year_base'):
                parts['year']=int(parts['short_year'])+int(p['short_year_base'])
            if parts.get('mon'):
                parts['month_name']=next((x for x in month_name if x[:3].casefold()==parts['mon'].casefold()),'')
            if parts.get('season'):
                parts['season']=parts['season'].replace('_','/').title()
                parts['season']=p.get('season_labels',{}).get(parts['season'],parts['season'])
            if parts.get('month'):
                n=int(parts['month'])
                if 1<=n<=12:parts['month_name']=month_name[n]
            if parts.get('end'):
                n=int(parts['end'])
                if 1<=n<=12:parts['end_name']=month_name[n]
            if parts.get('month_name') and (not parts.get('end_name') or parts.get('end_name')==parts['month_name']):
                parts['months']=parts['month_name']
            elif parts.get('month_name') and parts.get('end_name'):
                parts['months']=parts['month_name']+'/'+parts['end_name']
            try:
                final=p['title_template'].format(**parts)
                return final,date_fn(final)
            except KeyError:pass
    generic=lambda x:not x or bool(re.fullmatch(r'(?:read|view|see|open|download|click here|the|this|as|a|single|pages|print|complete|full|now|pdf|archived|online|edition|issue|here|copy|digital|[()/:\s])+',x,re.I))
    if not generic(label):name=label
    elif not generic(context):name=context
    else:name=re.sub(r'[_-]+',' ',name)
    return name.strip()[:140],date_fn(name) or date_fn(context)

def scan(source_url,doc,base,fetch,html,issue,date_fn,sid,title):
    p=SOURCES[source_url]
    host=urlsplit(source_url).hostname
    page_hosts={host,*p.get('page_hosts',[])}
    pdf_hosts=set(p.get('pdf_hosts',[host]))
    if urlsplit(base).hostname not in page_hosts:raise ValueError('Unexpected publisher host')
    pdf_expr=re.compile(p['pdf'],re.I)
    query_expr=re.compile(p['pdf_query'],re.I) if p.get('pdf_query') else None
    label_expr=re.compile(p['label'],re.I) if p.get('label') else None
    exclusion=re.compile(p.get('exclude',r'\b(?:sample|excerpt|media kit|contents|preview|worksheet|activities|advertis(?:e|ing))\b'),re.I)
    nested=re.compile(p['nested'],re.I) if p.get('nested') else None
    seen={}
    pages={}
    resolvers={}

    def collect(soup,url,context='',follow=False):
        for target,h,path,label,hint in entries(soup,url,p):
            if h in pdf_hosts and pdf_expr.fullmatch(path) and (query_expr is None or query_expr.fullmatch(urlsplit(target).query)) and (label_expr is None or label_expr.search(label)) and not exclusion.search(Path(path).stem.replace('_',' ')+' '+label):
                issue_name,date=name_and_date(p,path,label,context,date_fn,hint)
                if p.get('title_by_query'):
                    qm=re.fullmatch(p['title_by_query']['pattern'],urlsplit(target).query,re.I)
                    if not qm:continue
                    issue_name=p['title_by_query']['template'].format(n=int(qm[1]))
                if p.get('match_issue_id'):
                    n=re.search(r'/publication/issues/(\d+)$',urlsplit(url).path)
                    m=re.search(r'/pubs/pdf_(\d+)\.pdf$',path)
                    if not n or not m or n[1]!=m[1]:continue
                if issue_name:seen.setdefault(target,(issue_name,date,url))
            elif p.get('resolver') and h in page_hosts and re.fullmatch(p['resolver'],path) and re.fullmatch(p['resolver_query'],urlsplit(target).query,re.I):
                resolvers.setdefault(target,context)
            elif follow and nested and h in page_hosts and nested.fullmatch(path):
                if label or target not in pages:pages[target]=label
    collect(doc,base,follow=True)

    def load(pair):
        page,label=pair
        try:
            with fetch(page) as r:
                if urlsplit(r.url).hostname in page_hosts:
                    return html(r),r.url,label
        except (OSError,ValueError):pass
        return None

    if pages and not p.get('subarchive'):
        limit=min(int(p.get('max_pages',24)),36)
        with ThreadPoolExecutor(max_workers=2) as workers:
            for result in workers.map(load,list(pages.items())[:limit]):
                if result:
                    child,url,label=result
                    if p.get('page_heading'):
                        node=child.select_one(p['page_heading'])
                        if node:label=' '.join(node.get_text(' ',strip=True).split())
                    collect(child,url,label)

    if p.get('subarchive') and pages:
        issue_pages={}
        sub=re.compile(p['subarchive'],re.I)
        # Follow only publisher-linked month pages from the already linked years.
        with ThreadPoolExecutor(max_workers=2) as workers:
            for result in workers.map(load,sorted(pages.items(),reverse=True)[:min(int(p.get('max_pages',8)),8)]):
                if not result:continue
                child,url,_=result
                for target,h,path,label,_ in entries(child,url,p):
                    if h in page_hosts and sub.fullmatch(path) and path.startswith(urlsplit(url).path):
                        issue_pages.setdefault(target,label)
        with ThreadPoolExecutor(max_workers=2) as workers:
            for result in workers.map(load,sorted(issue_pages.items(),reverse=True)[:min(int(p.get('max_issue_pages',24)),36)]):
                if result:
                    child,url,label=result
                    collect(child,url,label)

    for endpoint,context in list(resolvers.items())[:16]:
        try:
            with fetch(endpoint) as r:
                if urlsplit(r.url).hostname not in page_hosts:continue
                match=re.search(p['resolver_pdf'],r.text,re.I)
            if not match:continue
            target=match[0];u=urlsplit(target)
            if u.scheme!='https' or u.netloc not in pdf_hosts or not pdf_expr.fullmatch(u.path):continue
            name,date=name_and_date(p,u.path,'',context,date_fn)
            if name:seen.setdefault(target,(name,date,endpoint))
        except OSError:continue

    seen_titles=set()
    count=0
    for route,(name,date,page) in seen.items():
        if p.get('dedupe_titles'):
            key=' '.join(name.casefold().split())
            if key in seen_titles:
                continue
            seen_titles.add(key)
        issue(sid,title,name,date,route,'',page)
        count+=1
    return count

