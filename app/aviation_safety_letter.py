"""Exact English Transport Canada issues mirrored by Government of Canada Publications."""
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
import requests
from bs4 import BeautifulSoup

ARCHIVE = 'https://tc.canada.ca/en/aviation/publications/aviation-safety-letter'
CATALOGUE = 'https://publications.gc.ca/site/eng/9.504982/publication.html'
HOST = 'publications.gc.ca'
NOTICE = '/site/archivee-archived.html'
DOC = re.compile(r'/collections/collection_(20[0-9]{2})/tc/T12-9-(20[0-9]{2})-([1-4])-eng\.pdf\Z')
SEED = Path(__file__).with_name('aviation_safety_letter_issues.json')
MAX_NOTICE = 256 * 1024


@lru_cache(maxsize=1)
def records():
    out = {}
    for row in json.loads(SEED.read_text(encoding='utf-8')):
        url = row['url']
        p = urlsplit(url)
        m = DOC.fullmatch(p.path)
        if ((p.scheme,p.netloc,p.query,p.fragment) != ('https', HOST, '', '')
                or m is None or row['date'] != m[2] or row['issue'] != m[3]+'/'+m[2]
                or not re.fullmatch(r'(?:Special )?Issue '+m[3]+'/'+m[2],row['title'])
                or type(row['pages']) is not int or not 8 <= row['pages'] <= 100 or url in out):
            raise ValueError('Invalid Aviation Safety Letter entry')
        out[url] = row
    return out


def matched(source, url):
    return bool(source and source['url']==ARCHIVE and source['kind']=='publisher' and url in records())


class PublicationResponse:
    def __init__(self,session,response):
        self.session=session
        self.response=response

    def __getattr__(self,key):
        return getattr(self.response,key)

    def close(self):
        try:
            self.response.close()
        finally:
            self.session.close()

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()


def open_pdf(validate_url, url, timeout=(7,18)):
    """Follow only the catalogue's ordinary archive notice and exact continuation."""
    if url not in records():
        raise ValueError('The PDF is not an exact verified Aviation Safety Letter issue')
    validate_url(url)
    session = requests.Session()
    session.trust_env = False
    response = None
    try:
        response = session.get(url, timeout=timeout, stream=True, allow_redirects=False)
        if response.status_code == 307:
            notice = response.headers.get('Location','')
            response.close()
            u = urlsplit(notice)
            if ((u.scheme,u.netloc,u.path,u.fragment) != ('https',HOST,NOTICE,'')
                    or parse_qsl(u.query,keep_blank_values=True,max_num_fields=1)!=[('url',url)]):
                raise ValueError('Unexpected Government of Canada archive notice')
            validate_url(notice)
            with session.get(notice,timeout=timeout,stream=True,allow_redirects=False) as page:
                page.raise_for_status()
                if page.status_code != 200 or page.url != notice or 'text/html' not in page.headers.get('Content-Type','').lower():
                    raise ValueError('Government archive did not return the expected notice')
                content = bytearray()
                for chunk in page.iter_content(32768):
                    content.extend(chunk)
                    if len(content)>MAX_NOTICE:
                        raise ValueError('Government archive notice exceeds expected size')
                links=[a['href'] for a in BeautifulSoup(bytes(content),'html.parser').find_all('a',href=True)
                       if a.get_text(' ',strip=True)=='Continue to publication']
                if links != [url]:
                    raise ValueError('Government archive notice did not link the original issue')
            validate_url(url)
            response=session.get(url,timeout=timeout,stream=True,allow_redirects=False,headers={'Referer':notice})
        response.raise_for_status()
        if (response.status_code != 200 or response.url != url
                or response.headers.get('Content-Type','').split(';',1)[0].strip().lower()!='application/pdf'):
            raise ValueError('Government archive did not return the exact public issue PDF')
        return PublicationResponse(session,response)
    except Exception:
        if response is not None: response.close()
        session.close()
        raise


def scan(validate_url, issue, sid, name):
    # The reviewed manifest comes only from the official English publication record.
    # Check the latest working endpoint on each run; full files were validated when seeded.
    latest=next(iter(records()))
    with open_pdf(validate_url,latest,timeout=(5,10)) as response:
        if response.raw.read(5) != b'%PDF-':
            raise ValueError('Government archive did not return a valid PDF header')
    for url,row in records().items():
        issue(sid,name,row['title'],row['date'],url,page=CATALOGUE)
    return len(records())
