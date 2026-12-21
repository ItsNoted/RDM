"""Verified original-archive expansions for sources previously limited to previews."""
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

GARDEN = 'https://www.nparks.gov.sg/sbg/research/publications/gardenwise'
WIRE = 'https://magazine.raspberrypi.com/collections/wireframe'
AMIGA = 'https://amiga.zone/mag/downloads/2'
ADEPT = 'https://3dadept.com/en/magazine/'

ARCHIVES = {
    GARDEN: ('Gardenwise', 'publisher', 67),
    WIRE: ('Wireframe', 'raspberrypi', 70),
    AMIGA: ('AmigaMAD', 'publisher', 11),
    ADEPT: ('3D ADEPT MAG', 'publisher', 21),
}


def uri(value):
    if not isinstance(value, str) or len(value) > 500:
        raise ValueError('Invalid archive URI')
    u = urlsplit(value)
    if u.scheme != 'https' or u.netloc != u.hostname or u.query or u.fragment:
        raise ValueError('Invalid archive URI')
    path = unquote(u.path, errors='strict')
    if re.search(r'[\x00-\x1f\x7f\\%?#]', path) or any(x in ('.', '..') for x in path.split('/')):
        raise ValueError('Invalid archive path')
    return u, path


def allowed(archive, u, pdf, page, number):
    if archive == GARDEN:
        return u.netloc == 'www.nparks.gov.sg' and bool(re.fullmatch(r'/sbg/research/publications/-/media/sbg/gardenwise/(?:gw_pdf_(?:2010-2019|2020-2029)/)?[A-Za-z0-9_.() -]+\.pdf', pdf, re.I)) and page == GARDEN
    if archive == AMIGA:
        return u.netloc == 'amiga.zone' and bool(re.fullmatch(r'/download/file/(?:20|21|22|23|24|25|26|27|29|31|37)', pdf)) and page == AMIGA
    if archive == ADEPT:
        return u.netloc == '3dadept.com' and bool(re.fullmatch(r'/wp-content/uploads/20\d{2}/(?:0[1-9]|1[0-2])/[^/]+\.pdf', pdf, re.I)) and bool(re.fullmatch(r'https://3dadept\.com/[a-z0-9-]+/', page))
    if archive == WIRE:
        if u.netloc == 'magazines-static.raspberrypi.org':
            return bool(re.fullmatch(r'/issues/full_pdfs/000/000/\d{3}/original/[A-Za-z0-9_. -]+\.pdf', pdf)) and page == WIRE and number in (2, 8, 14, 25, 26)
        if u.netloc == 'archive.org':
            m = re.fullmatch(r'/download/(Wireframe\d{2})/[^/]+\.pdf', pdf, re.I)
            return bool(m and int(m[1][-2:]) == number and page == 'https://archive.org/details/' + m[1])
        if u.netloc == 'www.mclibre.org':
            m = re.fullmatch(r'/descargar/docs/revistas/wireframe/wireframe-(6[5-9]|70)-en-(?:2022(?:08|09|10|11|12)|202301)\.pdf', pdf)
            return bool(m and int(m[1]) == number and page == 'https://www.mclibre.org/consultar/documentacion/revistas-titulos/revistas-wireframe.html')
    return False


def load(payload):
    out = {}
    urls = set()
    for x in payload:
        if not isinstance(x, dict) or set(x) != {'url', 'name', 'kind', 'description', 'rows'}:
            raise ValueError('Invalid source expansion')
        archive = x['url']
        if archive not in ARCHIVES or archive in out:
            raise ValueError('Unexpected source expansion')
        name, kind, size = ARCHIVES[archive]
        if (x['name'], x['kind'], len(x['rows'])) != (name, kind, size):
            raise ValueError('Unexpected source coverage')
        nums = set()
        for row in x['rows']:
            if not isinstance(row, list) or len(row) != 4 or not all(isinstance(y, str) for y in row):
                raise ValueError('Invalid issue record')
            title, stamp, link, page = row
            if not title or len(title) > 140 or (stamp and not re.fullmatch(r'(?:19|20)\d{2}(?:-(?:0[1-9]|1[0-2]))?', stamp)) or (not stamp and archive != WIRE):
                raise ValueError('Invalid issue title or date')
            m = re.fullmatch(r'Issue (\d{3})', title)
            number = int(m[1]) if m else 0
            uri(page)
            u, pdf = uri(link)
            if link in urls or not allowed(archive, u, pdf, page, number):
                raise ValueError('Unexpected or duplicate expanded issue URL')
            urls.add(link)
            if archive == WIRE:
                nums.add(number)
        if archive == WIRE and nums != set(range(1, 71)):
            raise ValueError('Wireframe coverage must retain all 70 issue numbers')
        out[archive] = x
    if out.keys() != ARCHIVES.keys():
        raise ValueError('Incomplete archive expansions')
    return out


INDEX = load(json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8')))


def latest_year(x):
    return max(int(row[1][:4]) for row in x['rows'] if row[1])
