"""Exact publisher URLs for previously omitted, separately published extras."""
from pathlib import Path
from urllib.parse import urlsplit
import json
import re

SOURCES = {
    'https://www.albertamushrooms.ca/spore-print/': 'Spore Print',
    'https://mofts.org/ready-room/': 'The Ready Room',
    'https://www.wealddown.co.uk/resources/museum-magazine/': 'Weald & Downland Living Museum Magazine',
    'https://lsccweb.org/EGobrecht': 'E-Gobrecht',
    'https://www.issaquahalps.org/archive': 'The Alpiner',
    'https://www.nag.co.za/nag-magazine-archives/': 'NAG Magazine',
}

def load(payload):
    if not isinstance(payload, dict) or payload.keys() != SOURCES.keys():
        raise ValueError('Unexpected publisher extras sources')
    for source, entry in payload.items():
        if set(entry) != {'name', 'issues'} or entry['name'] != SOURCES[source] or not 1 <= len(entry['issues']) <= 35:
            raise ValueError('Unexpected publisher extras entry')
        seen=set()
        for pdf,title,stamp in entry['issues']:
            v=urlsplit(pdf)
            if (v.scheme!='https' or v.netloc!=urlsplit(source).netloc or v.query or v.fragment
                    or not v.path.lower().endswith('.pdf') or len(pdf)>400 or pdf in seen
                    or not re.fullmatch(r'Optional extra: [^<>\r\n]{1,130}',title)
                    or (stamp and not re.fullmatch(r'(?:19|20)\d{2}(?:-(?:0[1-9]|1[0-2]))?',stamp))):
                raise ValueError('Unexpected publisher extra')
            seen.add(pdf)
    return payload

INDEX=load(json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8')))
