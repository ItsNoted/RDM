"""Opt-in curated manifests for public magazine PDFs."""
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

KIND = 'unverified_archive_index'
MAX_ARCHIVE_ISSUES = 2000
BATCH = '2026-12-14T02:43:30Z'
ROOT = 'https://archive.org'
PC_ZONE_ITEM = 'pczonemagazine'
PC_ZONE_HOST = 'www.pixsoriginadventures.co.uk'
PC_ZONE_FOLDER = re.compile(r'/PCZone/PC Zone (\d{1,3}) \(([^()/]{1,60})\)/', re.ASCII)
PC_ZONE_FILE = re.compile(r'PC[ _-]*Zone[ _-]*(?:Issue[ _-]*)?0*(\d{1,3})(?!\d)[^/]*\.pdf', re.ASCII | re.IGNORECASE)
ID = re.compile(r'[A-Za-z0-9_.-]{1,120}')
STAMP = re.compile(r'(?!0000)[0-9]{4}(?:-(?:0[1-9]|1[0-2]))?')
BATCH_STAMP = re.compile(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')


def pc_zone_mirror_paths(page, pdf):
    """Validate an exact public PC Zone issue folder and its direct PDF."""
    urls = (page, pdf)
    for value in urls:
        if not isinstance(value, str) or not value.isascii() or len(value) > 512 or re.search(r'[\x00-\x20\x7f\\]', value):
            raise ValueError('Invalid PC Zone mirror URL')
    parts = [urlsplit(v) for v in urls]
    if any(x.scheme != 'https' or x.netloc != PC_ZONE_HOST or x.query or x.fragment for x in parts):
        raise ValueError('Invalid PC Zone mirror host')
    folder, target = (unquote(x.path, errors='strict') for x in parts)
    if any(re.search(r'[%\\\x00-\x1f\x7f]', value) for value in (folder, target)):
        raise ValueError('Invalid PC Zone mirror path')
    key = PC_ZONE_FOLDER.fullmatch(folder)
    filename = target.removeprefix(folder)
    pdf_key = PC_ZONE_FILE.fullmatch(filename) if target.startswith(folder) else None
    if (not key or not pdf_key or int(key[1]) != int(pdf_key[1]) or
            not 1 <= int(key[1]) <= 225 or re.search(r'(?:supplement|preview|index|cover|demo|sample)', filename, re.I)):
        raise ValueError('Invalid PC Zone mirror issue')
    return int(key[1])


VINTAGE_APPLE = {
    'byte-magazine': ('byte', 'https://vintageapple.org/byte/', 'BYTE'),
    'vintageapple-macworld': ('macworld', 'https://vintageapple.org/macworld/index.html', 'Macworld'),
    'vintageapple-macuser': ('macuser', 'https://vintageapple.org/macuser/index.html', 'MacUser'),
    'vintageapple-pcworld': ('pcworld', 'https://vintageapple.org/pcworld/index.html', 'PC World'),
}
CVG_INDEX = 'https://datassette.org/pt-br/revistas/informatica/uk-reino-unido/computer-videogames'
CVG_FILES = 'datassette.s3.us-west-004.backblazeb2.com'
CVG_ITEM = 'cvg-magazine'
WTFDA_ITEM = 'wtfda'
WTFDA_INDEX = 'https://wtfda.org/vud-archive/'
EXTERNAL_SOURCE_URLS = {
    key: VINTAGE_APPLE[key][1] for key in ('vintageapple-macworld', 'vintageapple-macuser', 'vintageapple-pcworld')
}
USMODERNIST = {
    'usmodernist-architectural-forum': ('https://www.usmodernist.org/index-af.htm', 'AF', ('AF',), '1892-01', '1974-03'),
    'usmodernist-progressive-architecture': ('https://www.usmodernist.org/index-pa.htm', 'PA', ('PP', 'PA'), '1920-06', '1995-12'),
}
EXTERNAL_SOURCE_URLS.update({item: value[0] for item, value in USMODERNIST.items()})
ECOLOGIST_ITEM = 'resurgence-ecologist'
ECOLOGIST_INDEX = 'https://www.resurgence.org/magazine/ecologist/issues1970-1979.html'
ECOLOGIST_PAGES = {
    '1970-1979': (1970, 1979), '1980-1989': (1980, 1989),
    '1990-1999': (1990, 1999), '2000-2012': (2000, 2012),
}
EXTERNAL_SOURCE_URLS[ECOLOGIST_ITEM] = ECOLOGIST_INDEX



def external_pdf_key(item, title, stamp, page, pdf):
    """Allow only bundled archive PDFs for the specifically curated publications."""
    for value in (page, pdf):
        if (not isinstance(value, str) or not value.isascii() or len(value) > 512
                or re.search(r'[\x00-\x20\x7f\\#%]', value)):
            raise ValueError('Invalid external archive URL')
    parts = urlsplit(pdf)
    if parts.scheme != 'https':
        raise ValueError('Invalid external archive scheme')
    if item == ECOLOGIST_ITEM:
        issue = re.fullmatch(r'isid=(\d{4}-(?:0[1-9]|1[0-2]))&serial=ecologist', parts.query)
        page_match = re.fullmatch(r'https://www\.resurgence\.org/magazine/ecologist/issues(\d{4}-\d{4})\.html', page)
        limits = ECOLOGIST_PAGES.get(page_match[1]) if page_match else None
        if (parts.netloc != 'www.resurgence.org' or parts.path != '/download.cgi'
                or not issue or issue[1] != stamp or not '1970-07' <= stamp <= '2009-06'
                or not limits or not limits[0] <= int(stamp[:4]) <= limits[1]):
            raise ValueError('Invalid Ecologist full-issue archive URL')
        return stamp
    if item in USMODERNIST:
        index_url, folder, prefixes, first, last = USMODERNIST[item]
        match = re.fullmatch(r'/' + folder + r'/(' + '|'.join(prefixes) + r')-(\d{4})-(0[1-9]|1[0-2])(?:-([A-Za-z0-9]+))?\.pdf', parts.path, re.I)
        if (page != index_url or parts.netloc != 'www.usmodernist.org' or parts.query
                or not match or stamp != match[2] + '-' + match[3]
                or not first <= stamp <= last or (match[4] or '').lower() in {'index', 'details', 's', 'x'} and folder == 'AF'
                or (match[4] or '').lower() == 'details'):
            raise ValueError('Invalid USModernist full-issue PDF')
        return parts.path.casefold()
    if item in VINTAGE_APPLE:
        folder, index_url, name = VINTAGE_APPLE[item]
        if page != index_url or parts.netloc != 'vintageapple.org' or parts.query:
            raise ValueError('Invalid Vintage Apple archive URL')
        match = re.fullmatch(r'/' + folder + r'/pdf/([A-Za-z0-9_().!+,@&\x27-]+)\.pdf', parts.path, re.I)
        if not match:
            raise ValueError('Invalid Vintage Apple issue filename')
        filename = match[1]
        if item == 'vintageapple-pcworld':
            issue = re.fullmatch(r'PC_World_(\d{2})(0[1-9]|1[0-2])([A-Za-z0-9_().!+,@&\x27-]+)', filename, re.I)
            if not issue or not title.startswith('PC World · ' + stamp):
                raise ValueError('Invalid Vintage Apple PC World issue')
            year = 1900 + int(issue[1]) if int(issue[1]) >= 83 else 2000 + int(issue[1])
            if stamp != f'{year:04d}-{issue[2]}' or not '1983-03' <= stamp <= '2010-12':
                raise ValueError('Vintage Apple PC World issue date mismatch')
            special = re.search(r'_special_edition(?:_Winter)?$', filename, re.IGNORECASE)
            if bool(special) != (' · Special: ' in title):
                raise ValueError('Vintage Apple PC World edition mismatch')
            return (stamp, bool(special))
        if item == 'byte-magazine':
            issue = re.match(r'(\d{4})(\d{2})_', filename)
            if not issue or stamp != f'{issue[1]}-{issue[2]}' or not title.startswith('BYTE · ' + stamp):
                raise ValueError('Vintage BYTE issue date mismatch')
            # Numerous regular/special pairs share a date. The visibly named special is separate.
            key = title if title != 'BYTE · ' + stamp else stamp
        else:
            issue = re.match(name + r'[_-]?(\d{2})(\d{2})(?:_|-)', filename, re.I)
            if not issue or not title.startswith(name + ' · '):
                raise ValueError('Invalid Vintage Apple magazine issue')
            expected = '19' if int(issue[1]) >= 80 else '20'
            expected += issue[1]
            if issue[2] != '00':
                expected += '-' + issue[2]
            if stamp != expected or (issue[2] == '00' and item != 'vintageapple-macuser'):
                raise ValueError('Vintage Apple issue date mismatch')
            key = stamp
        return key
    if item == WTFDA_ITEM:
        issue = re.fullmatch(r'(1971|1972|1974|1975|1976|2024)-(0[1-9]|1[0-2])', stamp)
        if (not issue or page != WTFDA_INDEX or parts.netloc != 'wtfda.org'
                or parts.query or title != 'VHF-UHF Digest · ' + stamp):
            raise ValueError('Invalid VHF-UHF Digest publisher issue')
        year, month = issue.groups()
        if year == '2024':
            expected = f'/wp-content/uploads/vuds/2020s/2024/{month}-2024vud.pdf'
            if month > '10':
                raise ValueError('VHF-UHF Digest publisher date is outside this run')
        elif stamp == '1975-01':
            expected = '/wp-content/uploads/vuds/70s/1975/01-75-vud-1.pdf'
        else:
            expected = f'/wp-content/uploads/vuds/70s/{year}/{month}-{year[-2:]}vud.pdf'
        if parts.path != expected:
            raise ValueError('Invalid VHF-UHF Digest publisher PDF path')
        return stamp
    if item == CVG_ITEM:
        issue = re.fullmatch(r'Issue #(\d{1,3})', title)
        detail = re.fullmatch(re.escape(CVG_INDEX) + r'/computer-and-video-games-(?:no|n)?0*(\d{1,3})(?:-[a-z0-9-]+)?', page)
        file = re.fullmatch(r'/revistas/computer_(?:and_)?video_games_0*(\d{1,3})(?:_[A-Za-z0-9_-]+)?\.pdf', parts.path, re.I)
        if (not issue or not detail or not file or not int(issue[1]) == int(detail[1]) == int(file[1])
                or not 1 <= int(issue[1]) <= 210 or parts.netloc != CVG_FILES
                or not re.fullmatch(r'VersionId=[A-Za-z0-9_-]{20,210}', parts.query)):
            raise ValueError('Invalid Datassette CVG issue')
        return int(issue[1])
    raise ValueError('External rows do not belong to this archive')


# Original U.S. publication only, not the terms on the modern digital objects.
# This exact monthly run is independently documented by the archival edition:
# https://modjourn.org/journal/crisis/
# The U.S. term date comes from https://www.copyright.gov/what-is-copyright/
# Check the entire listed manifest, not just the latest publication year.
U_S_PUBLIC_DOMAIN_ORIGINALS = {
    'sim_crisis_1910-11_1_1': (
        'The Crisis',
        '38939fc8ebfca0ae12f137c316212f8c36368814290a4805123e030f7700ff3c',
    ),
}


def bundled_public_domain_evidence():
    # This file is bundled with the application, never taken from a catalog feed
    # or inferred from a publication year. Invalid proofs fail closed.
    try:
        raw = json.loads(Path(__file__).with_name('archive_public_domain_evidence.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {key: entry for key, entry in raw.items()
            if ID.fullmatch(key) and isinstance(entry, dict)
            and isinstance(entry.get('name'), str)
            and type(entry.get('issue_count')) is int and 5 <= entry['issue_count'] <= 6000
            and isinstance(entry.get('manifest_sha256'), str)
            and re.fullmatch(r'[0-9a-f]{64}', entry['manifest_sha256'])
            and isinstance(entry.get('publication_source'), str)
            and re.fullmatch(r'https://(?:archive\.org/details/|onlinebooks\.library\.upenn\.edu/webbin/serial|(?:(?:www|lccn)\.)?loc\.gov/|old-digitalcollections\.nypl\.org/collections/|archives\.nypl\.org/mss/|library\.si\.edu/digital-library/book/)[^\s]*',
                             entry['publication_source'])
            and entry.get('rights_source') == 'https://www.copyright.gov/what-is-copyright/'}


BUNDLED_PD_EVIDENCE = bundled_public_domain_evidence()


def originals_public_domain_us(source):
    if 'pc_zone_mirror' in source or 'external_pdfs' in source or source.get('specials'):
        return False
    rows = source['issues']
    data = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode()
    digest = sha256(data).hexdigest()
    legacy = U_S_PUBLIC_DOMAIN_ORIGINALS.get(source['item'])
    if legacy:
        return (source['name'], digest) == legacy
    proof = BUNDLED_PD_EVIDENCE.get(source['item'])
    if not proof or source['name'] != proof['name'] or len(rows) != proof['issue_count'] or digest != proof['manifest_sha256']:
        return False
    # Keep display metadata consistent with the individually vetted original issues.
    if any(not stamp or not filename or not STAMP.fullmatch(stamp) or not 1800 <= int(stamp[:4]) <= 1930
           for _, stamp, _, filename in rows):
        return False
    latest=source.get('latest_issue_year')
    return type(latest) is int and latest == max(int(stamp[:4]) for _, stamp, _, _ in rows)


def index(manifest):
    items = {}
    for source in manifest:
        batch = source.get('catalog_batch', BATCH)
        if not isinstance(batch, str) or not BATCH_STAMP.fullmatch(batch):
            raise ValueError('Invalid archive catalog batch')
        datetime.strptime(batch, '%Y-%m-%dT%H:%M:%SZ')
        item = source['item']
        if not ID.fullmatch(item) or item in ('.', '..'):
            raise ValueError('Invalid archive item')
        url = EXTERNAL_SOURCE_URLS.get(item, ROOT + '/details/' + item)
        if url in items:
            raise ValueError('Duplicate archive item')
        rows = []
        paths = {}
        extras = source.get('specials', [])
        if not isinstance(extras, list) or len(extras) > 100:
            raise ValueError('Invalid archive specials')
        special_rows = []
        for special, (title, stamp, identifier, file) in (
                [(False, row) for row in source['issues']] + [(True, row) for row in extras]):
            if special and (not file or not isinstance(title, str) or not re.fullmatch(r'(?:Special|Promo): .+', title)):
                raise ValueError('Invalid archive special')
            segments = file.split('/')
            if (not ID.fullmatch(identifier) or identifier in ('.','..') or (file and (not file.lower().endswith('.pdf')
                    or len(file) > 420 or len(segments) > 6 or any(s in ('','.','..') for s in segments)))
                    or re.search(r'[\\%?\x00-\x1f\x7f]',file) or not title or len(title)>150
                    or (stamp and not STAMP.fullmatch(stamp))):
                raise ValueError('Invalid archive issue')
            page = ROOT + '/details/' + identifier
            pdf = ROOT + '/download/' + identifier + '/' + quote(file,safe='/') if file else page
            if pdf in paths:
                raise ValueError('Duplicate archive PDF')
            paths[pdf] = None if file else identifier
            if special:
                special_rows.append(('Optional extra: ' + title,stamp,pdf,page))
            else:
                rows.append((title,stamp,pdf,page))
        mirror_urls = []
        if 'pc_zone_mirror' in source:
            if item != PC_ZONE_ITEM or not isinstance(source['pc_zone_mirror'], list):
                raise ValueError('PC Zone mirror rows only belong to PC Zone')
            existing = {int(number[1]) for title, *_ in rows if (number := re.fullmatch(r'Issue #(\d+)', title))}
            for stamp, page, pdf in source['pc_zone_mirror']:
                number = pc_zone_mirror_paths(page, pdf)
                if (stamp and not STAMP.fullmatch(stamp)) or number in existing or pdf in paths:
                    raise ValueError('Invalid or duplicate PC Zone mirror issue')
                existing.add(number)
                paths[pdf] = None
                mirror_urls.append(pdf)
                rows.append((f'Issue #{number}', stamp, pdf, page))
        if 'external_pdfs' in source:
            if not isinstance(source['external_pdfs'], list) or item not in (*VINTAGE_APPLE, *USMODERNIST, ECOLOGIST_ITEM, CVG_ITEM, WTFDA_ITEM):
                raise ValueError('Invalid external magazine archive')
            if item == CVG_ITEM:
                existing = {int(m[1]) for title, *_ in rows if (m := re.fullmatch(r'Issue #(\d+)', title))}
            else:
                existing = {stamp for _, stamp, *_ in rows}
            for title, stamp, page, pdf in source['external_pdfs']:
                if (not isinstance(title, str) or len(title) > 150 or not isinstance(stamp, str)
                        or (not stamp and item != CVG_ITEM) or (stamp and not STAMP.fullmatch(stamp))):
                    raise ValueError('Invalid external magazine issue')
                optional = title.startswith('Optional extra: ')
                issue_title = title.removeprefix('Optional extra: ')
                if optional and (item not in ('byte-magazine', 'vintageapple-pcworld')
                                 or not re.search(r'[_-]special[_-]', urlsplit(pdf).path, re.I)):
                    raise ValueError('External optional issue is not a verified special edition')
                key = external_pdf_key(item, issue_title, stamp, page, pdf)
                if key in existing or pdf in paths:
                    raise ValueError('Duplicate external magazine issue')
                existing.add(key)
                paths[pdf] = None
                mirror_urls.append(pdf)
                (special_rows if optional else rows).append((title, stamp, pdf, page))
        verified_pd = originals_public_domain_us(source)
        if not 5 <= len(rows) <= (6000 if verified_pd else MAX_ARCHIVE_ISSUES):
            raise ValueError('Invalid archive issue count')
        items[url] = dict(name=source['name'],url=url,category=source['category'],kind=KIND,
                          description=source['description'],issue_count=len(rows),
                          latest_issue_year=source['latest_issue_year'],added_on=batch[:10],
                          checked_on=batch[:10],catalog_batch=batch,starter=False,enabled=True,
                          rows=tuple(rows),special_rows=tuple(special_rows),paths=paths,mirror_urls=tuple(mirror_urls),
                          public_domain_verified=verified_pd)
    return items


ENTRIES = index(json.loads(Path(__file__).with_name('archive_catalog.json').read_text(encoding='utf-8')) +
                json.loads(Path(__file__).with_name('usmodernist_archive.json').read_text(encoding='utf-8')) +
                json.loads(Path(__file__).with_name('ecologist_archive.json').read_text(encoding='utf-8')))

