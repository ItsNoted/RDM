"""Read-only, small-range check of the public RDM GitHub comic catalog."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo
from collections import defaultdict
import argparse
import json
import re
import time

FILES = ('comic-catalog.json', 'comic-pdf-sources.json', 'comic-cbr-catalog.json')
HTTPS = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$')
UA = 'RDM-catalog-link-check (bounded range GET; https://github.com/ItsNoted/RDM)'
CAP = 1024 * 1024
PAUSE = 0.8
MAX_FOR_HOST = 20
MISSING_RUNS_FOR_REVIEW = 6

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def valid_https(url):
    try:
        p = urlsplit(url)
        return p.scheme == 'https' and p.hostname and p.netloc == p.hostname and bool(HTTPS.fullmatch(p.hostname)) and not p.hostname.endswith(('.localhost','.local','.internal'))
    except ValueError:
        return False

def classify(status, payload, expected=None):
    if status == 404:
        return 'missing'
    if status == 410:
        return 'gone_needs_review'
    if status == 429:
        return 'rate_limited'
    if status not in (200, 206):
        return 'unverified'
    formats = {'pdf': (b'%PDF-',), 'cbr': (b'Rar!\x1a\x07',), 'cbz': (b'PK\x03\x04',)}
    signatures = formats.get(expected, tuple(x for values in formats.values() for x in values))
    if payload.startswith(signatures):
        return 'responsive'
    return 'not_a_comic'

def probe(url):
    if not valid_https(url):
        return ('unsupported', None, None)
    try:
        request = Request(url, headers={'User-Agent': UA, 'Range': 'bytes=0-1023', 'Accept-Encoding': 'identity'})
        with build_opener(NoRedirect()).open(request, timeout=9) as response:
            first = response.read(16)
            ext = urlsplit(url).path.lower().rsplit('.', 1)[-1]
            return (classify(response.status, first, ext), response.status, None)
    except HTTPError as e:
        status = e.code
        code = classify(status, b'') if status not in (301,302,303,307,308) else 'redirect_needs_review'
        retry = e.headers.get('Retry-After') if status == 429 else None
        e.close()
        return (code, status, retry)
    except (OSError, URLError, ValueError, TimeoutError):
        return ('unverified', None, None)

def read_json(path):
    with path.open('rb') as f:
        raw = f.read(CAP+1)
    if len(raw) > CAP:
        raise ValueError(f'Oversize JSON: {path.name}')
    return json.loads(raw)

def manifest(catalog_dir, filename):
    obj=read_json(catalog_dir / filename)
    rows=obj if isinstance(obj,list) else obj['series']
    if not isinstance(rows,list) or len(rows)>300:
        raise ValueError(f'Invalid catalog: {filename}')
    return rows

def select(rows, previous, day):
    jobs=defaultdict(dict)
    unsupported=[]
    today = day.toordinal()
    for series in rows:
        slug=series['slug']
        issues=series['issues']
        if not issues:
            continue
        if slug == 'premier-pulp-comics':
            unsupported.append(slug)
            continue
        latest=issues[-1]
        older=issues[:-1]
        pending=next((x for x in older if 0 < previous.get(x['url'],{}).get('missing_count',0) < MISSING_RUNS_FOR_REVIEW),None)
        pairs=[latest] + ([pending or older[today%len(older)]] if older else [])
        for i in pairs:
            url=i['url']
            if not valid_https(url):
                unsupported.append(slug)
                continue
            host=urlsplit(url).hostname
            item=jobs[host].setdefault(url,{'url':url,'issues':[]})
            item['issues'].append({'slug':slug,'title':series['title'],'issue':i['title']})
    return jobs,sorted(set(unsupported))

def scan(host_items, previous, day, max_for_host):
    host, by_url = host_items
    rows=list(by_url.values())
    rotating=day.toordinal() % len(rows)
    rows=rows[rotating:]+rows[:rotating]
    rows.sort(key=lambda r: not 0 < previous.get(r['url'],{}).get('missing_count',0) < MISSING_RUNS_FOR_REVIEW)
    results=[]
    for row in rows[:max_for_host]:
        verdict, code, retry = probe(row['url'])
        results.append({**row,'result':verdict,'status':code,'host':host,'retry_after':retry})
        if verdict == 'rate_limited':
            break
        time.sleep(PAUSE)
    return results

def reconcile(previous, results, day):
    stamp=day.isoformat()
    fresh={k:v.copy() for k,v in previous.items() if 0 <= (day-datetime.fromisoformat(v['day']).date()).days <= 45}
    changes=[]
    for r in results:
        u=r['url']; old=fresh.get(u,{})
        verdict=r['result']
        was_missing=old.get('missing_count',0)
        reported=old.get('reported_missing',False)
        count = was_missing
        if verdict=='missing':
            if old.get('last_missing')!=stamp:
                count=was_missing+1
            if count >= MISSING_RUNS_FOR_REVIEW and not reported:
                changes.append({**r,'change':'ready_for_manual_review'})
                reported=True
        if verdict!='missing':
            count=0
        if verdict=='responsive':
            if reported:
                changes.append({**r,'change':'responsive_again'})
            reported=False
        fresh[u]={'day':stamp,'result':verdict,'missing_count':count,'reported_missing':reported,
                  'last_missing':stamp if verdict=='missing' else old.get('last_missing')}
    return fresh,changes

def summarize(rows, results, manual):
    by_source=defaultdict(list)
    for result in results:
        for issue in result['issues']:
            by_source[issue['slug']].append(result['result'])
    summary=[]
    for slug,title in [(r['slug'],r['title']) for r in rows]+[('pepper-and-carrot','Pepper & Carrot')]:
        values=by_source[slug]
        if slug in manual or slug=='pepper-and-carrot':
            status='manual'
        elif values and all(v=='responsive' for v in values):
            status='responsive'
        elif 'responsive' in values:
            status='mixed'
        elif 'missing' in values:
            status='missing_on_sample'
        else:
            status='unverified'
        summary.append({'slug':slug,'title':title,'status':status,'tested':len(values),'responsive':values.count('responsive')})
    return summary

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--catalog-dir', type=Path, default=Path('app'))
    ap.add_argument('--state',type=Path,default=Path('comic-catalog-health/history.json'))
    ap.add_argument('--dry-run',action='store_true')
    ap.add_argument('--smoke',action='store_true')
    a=ap.parse_args()
    day=datetime.now(ZoneInfo('America/Detroit')).date()
    previous=read_json(a.state) if a.state.is_file() else {}
    rows=[s for f in FILES for s in manifest(a.catalog_dir,f)]
    jobs,unsupported=select(rows,previous,day)
    if a.smoke:
        jobs={host:jobs[host] for host in ('raw.githubusercontent.com','sciencecomics.uni.lu','pota.goatley.com') if host in jobs}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=[item for block in pool.map(lambda v: scan(v,previous,day,1 if a.smoke else MAX_FOR_HOST),jobs.items()) for item in block]
    state,changes=reconcile(previous,results,day)
    if not (a.dry_run or a.smoke):
        a.state.parent.mkdir(parents=True,exist_ok=True)
        target=a.state.with_suffix('.tmp')
        target.write_text(json.dumps(state,indent=1)+'\n')
        target.replace(a.state)
    stats={key:sum(r['result']==key for r in results) for key in sorted({r['result'] for r in results})}
    sources=summarize(rows,results,unsupported)
    print(json.dumps({'sources':sources,'et_date':day.isoformat(),'catalog_sources':len(rows)+1,'probed':len(results),'stats':stats,
                      'needs_manual':unsupported+['pepper-and-carrot'], 'changes':changes,'noticed':[
        {'slug':r['issues'][0]['slug'],'status':r['status'],'result':r['result'],'host':r['host']} for r in results if r['result']!='responsive'
    ]},indent=1))

if __name__=='__main__':
    main()
