"""Publication/year and Extras storage and an offline migration for cataloged PDFs."""
from datetime import date
import os
from pathlib import Path
import re
import sqlite3
import unicodedata

YEAR = re.compile(r'(?<!\d)(1[5-9]\d{2}|20\d{2}|21\d{2})(?!\d)')
COVER_LABEL = re.compile(
    r'\b(?:spring|summer|fall|autumn|winter|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b',re.I)
WINDOWS_RESERVED = {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}

def filename_component(value, max_bytes=180):
    value=unicodedata.normalize('NFC',str(value or ''))
    value=re.sub(r'(?<=\w)\s*/\s*(?=\w)','–',value)
    value=''.join(' ' if c in '<>:"/\\|?*' or unicodedata.category(c).startswith('C') else c for c in value)
    value=' '.join(value.split()).strip(' .') or 'Untitled'
    if value.split('.',1)[0].upper() in WINDOWS_RESERVED:
        value='_'+value
    return value.encode()[:max_bytes].decode(errors='ignore').rstrip(' .') or 'Untitled'

OPTIONAL_EXTRA = re.compile(r'^\s*Optional extra:\s+',re.I)

def is_optional_extra(record):
    return bool(OPTIONAL_EXTRA.match(str(record['title'] or '')))

def issue_year_and_label(record):
    title=' '.join(OPTIONAL_EXTRA.sub('',str(record['title'] or ''),count=1).split())
    stamp=' '.join(str(record['date'] or '').split())
    match=re.fullmatch(r'(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?',stamp)
    structured=''
    if match and YEAR.fullmatch(match[1]):
        try:
            date(int(match[1]),int(match[2] or '1'),int(match[3] or '1'))
            structured=stamp
        except ValueError:
            pass
    years=set(YEAR.findall(stamp)) or set(YEAR.findall(title))
    year=(structured[:4] if structured else next(iter(years)) if len(years)==1 else 'Unknown year')
    if COVER_LABEL.search(title):
        suffix=title + (' '+year if year!='Unknown year' and not YEAR.search(title) else '')
    elif YEAR.search(title):
        suffix=title
    else:
        suffix=' - '.join(part for part in (structured or (year if year!='Unknown year' else ''),title)
                          if part)
    return year,suffix or 'Undated issue'

def ensure_within(path,root):
    path=Path(path)
    root=Path(root).resolve()
    if not path.resolve().is_relative_to(root):
        raise ValueError('Magazine path is outside the configured storage root')
    # Treat symlinked paths as unsafe even if their destination is still in the root.
    relative=path.relative_to(root)
    step=root
    for part in relative.parts:
        step=step/part
        if step.is_symlink():
            raise ValueError('Magazine paths cannot use symbolic links')
    return path

def desired_path(root,dest,record):
    year,label=issue_year_and_label(record)
    publication=filename_component(record['publication'],100)
    folder=ensure_within(Path(dest)/publication/('Extras' if is_optional_extra(record) else year),root)
    name=filename_component(publication+' - '+label,180)
    return folder/(name+'.pdf')

def allocate_path(path,iid,reserved=None,existing=None):
    reserved=set() if reserved is None else reserved
    candidate=path
    n=0
    while candidate!=existing and (candidate in reserved or os.path.lexists(candidate)):
        n+=1
        suffix=f' ({iid})' if n==1 else f' ({iid}-{n})'
        candidate=path.with_name(path.stem+suffix+'.pdf')
    return candidate

def plan_migration(conn,root):
    root=Path(root).resolve()
    conn.row_factory=sqlite3.Row
    rows=conn.execute("""SELECT i.id,i.publication,i.title,i.date,i.local_path,
                 (SELECT j.destination FROM jobs j WHERE j.issue_id=i.id AND j.status='complete'
                  ORDER BY j.id DESC LIMIT 1) AS destination
                 FROM issues i WHERE COALESCE(i.local_path,'')<>'' ORDER BY i.id""").fetchall()
    moves=[];missing=0;reserved=set()
    for row in rows:
        old=ensure_within(Path(row['local_path']),root)
        if not old.is_file():
            missing+=1
            continue
        year,_=issue_year_and_label(row)
        # A completed job preserves each issue's original selected download subfolder.
        dest=Path(row['destination']) if row['destination'] else (
            old.parent.parent.parent if (old.parent.name==year or
                (is_optional_extra(row) and old.parent.name=='Extras')) and old.parent.parent!=root else
            old.parent.parent)
        dest=ensure_within(dest,root)
        new=allocate_path(desired_path(root,dest,row),row['id'],reserved,old)
        reserved.add(new)
        if old!=new:
            moves.append((row['id'],old,new))
    return moves,missing

def migrate(conn,root):
    """Only run with MDM stopped. Link first, commit paths, then retire old links."""
    conn.execute('BEGIN IMMEDIATE')
    created=[]
    try:
        moves,missing=plan_migration(conn,root)
        for iid,old,new in moves:
            new.parent.mkdir(parents=True,exist_ok=True)
            ensure_within(new,root)
            os.link(old,new,follow_symlinks=False)  # Atomic, same volume, never overwrites.
            created.append(new)
            assert conn.execute('UPDATE issues SET local_path=? WHERE id=? AND local_path=?',
                                (str(new),iid,str(old))).rowcount==1
        conn.commit()
    except BaseException:
        conn.rollback()
        for new in reversed(created):
            new.unlink(missing_ok=True)
        raise
    referenced={r[0] for r in conn.execute("SELECT local_path FROM issues WHERE COALESCE(local_path,'')<>''")}
    leftover=0
    for old in {old for _,old,_ in moves}:
        if str(old) not in referenced:
            try: old.unlink(missing_ok=True)
            except OSError: leftover+=1  # Still readable at the new path; disclose retained old copy.
    return {'moved':len(moves),'missing':missing,'retained_old_links':leftover}

if __name__=='__main__':
    import json,sys
    with sqlite3.connect('/data/mdm.sqlite3',timeout=15) as db:
        if sys.argv[1:]==['--apply']:
            print(json.dumps(migrate(db,'/magazines')))
        else:
            moves,missing=plan_migration(db,'/magazines')
            print(json.dumps({'would_move':len(moves),'missing':missing}))

