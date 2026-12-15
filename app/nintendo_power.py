"""Optional, unverified catalog of public Internet Archive item records."""
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

KIND = 'nintendo_power_archive'
URL = 'https://archive.org/details/nintendo-power-magazines'
NAME = 'Nintendo Power'
DESCRIPTION = ("Nintendo's North American gaming magazine, with reviews, maps and tips from the NES "
               "through the Wii and 3DS. Internet Archive PDFs are unverified for distribution rights.")
ROWS = tuple(json.loads(Path(__file__).with_name('nintendo_power.json').read_text(encoding='utf-8')))
ITEMS = {f'https://archive.org/details/{record[2][0]}': record[2] for record in ROWS}


def archive_host(url):
    p = urlsplit(url)
    return (p.scheme == 'https' and not p.username and not p.password and p.port in (None, 443)
            and (p.hostname == 'archive.org' or bool(re.fullmatch(r'[a-z0-9.-]+\.archive\.org', p.hostname or ''))))


def archive_file_stream(url):
    if not archive_host(url):
        return False
    p=urlsplit(url)
    if p.hostname in {'archive.org','www.archive.org'}:
        return bool(re.fullmatch(r'/download/[^/]+/.+',p.path))
    return bool(re.fullmatch(r'/(?:[0-9]{1,3}/)?items/[^/]+/.+',p.path))


def download_url(fetch, page, max_bytes):
    return public_pdf(fetch,ITEMS.get(page, ()),max_bytes)


def public_pdf(fetch, ids, max_bytes):
    for identifier in ids:
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,120}', identifier) or identifier in ('.','..'):
            continue
        try:
            with fetch(f'https://archive.org/metadata/{identifier}', timeout=(6, 12), no_redirects=True) as response:
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > 4 * 1024 * 1024:
                        raise ValueError('Archive metadata exceeds 4 MB')
            record = json.loads(data)
            meta = record.get('metadata') or {}
            if (meta.get('identifier') != identifier or meta.get('access-restricted-item')
                    or meta.get('is_dark') or record.get('is_dark')):
                continue
            candidates = []
            for f in record.get('files', []):
                name = f.get('name', '')
                size = f.get('size', '')
                if (not isinstance(name, str) or not name.lower().endswith('.pdf')
                        or len(name) > 210 or re.search(r'[<>/\\%\x00-\x1f\x7f]', name)
                        or f.get('private') or not str(size).isascii() or not str(size).isdigit()
                        or not 100_000 <= int(size) <= max_bytes):
                    continue
                candidates.append((int(size), f.get('source') != 'original', name))
            if candidates:
                return f'https://archive.org/download/{identifier}/{quote(min(candidates)[2], safe="")}'
        except (OSError, ValueError):
            continue
    raise ValueError('Archive did not list a public PDF within the download limit for this issue')
