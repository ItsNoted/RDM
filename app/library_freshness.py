"""Match the publication-updates date/range and issue-number semantics."""
import calendar
import re

_DATE = re.compile(r'(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?')
_VOLUME = re.compile(r'\b(?:volume|vol\.?)\s*(\d{1,5})\s*(?:[·,;:/–-]\s*)?(?:issue|no\.?)\s*#?\s*(\d{1,6})\b', re.I)
_VOLUME_WORD = re.compile(r'\b(?:volume|vol\.)\b', re.I)
_ISSUE = re.compile(r'\b(?:issue|number|no\.)\s*#?\s*(\d{1,6})\b|(?:^|\s)#(\d{1,6})(?:\s|$)', re.I)

def parts(row):
    d = None
    m = _DATE.fullmatch(row['date'] or '')
    if m:
        y, mo, day = (int(x or '0') for x in m.groups())
        if y >= 1000 and mo <= 12 and m[2] != '00' and m[3] != '00':
            last = calendar.monthrange(y, mo)[1] if mo else 31
            if day <= last:
                d = (y*10000+(mo or 1)*100+(day or 1), y*10000+(mo or 12)*100+(day or last))
    s = None
    title = row['title'] or ''
    m = _VOLUME.search(title)
    if m:
        s = (int(m[1]), int(m[2]))
    elif not _VOLUME_WORD.search(title) and (m := _ISSUE.search(title)):
        s = (None, int(m[1] or m[2]))
    return d, s

def compare(a, b):
    ad, ai = a
    bd, bi = b
    if ad and bd:
        if ad[0] > bd[1]:
            return 1
        if ad[1] < bd[0]:
            return -1
    if ai and bi and (ai[0] is None) == (bi[0] is None):
        left, right = (ai[0] or 0, ai[1]), (bi[0] or 0, bi[1])
        return (left > right) - (left < right)
    if ad and ad == bd:
        return 0
    return None

def is_newer(candidate, saved):
    positive = False
    for old in saved:
        comparison = compare(candidate, old)
        if comparison is None:
            continue
        if comparison != 1:
            return False
        positive = True
    return positive
