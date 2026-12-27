"""Aggregate recorded download outcomes without reading library files or contacting sources."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time

import comics
import comic_catalog
import comic_pdf

DAY = 86400
SOURCE_LIMIT = 12
TERMINAL = "('complete','failed','cancelled','canceled','interrupted')"
COUNTS = ('completed','failed','canceled','interrupted','recovered','retry_failed','unmarked_comic_completions')


def utc_string(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def empty():
    return dict.fromkeys(COUNTS, 0)


def tallies(count):
    return {**count, 'decided': count['completed'] + count['failed'],
            'resolved_retries': count['recovered'] + count['retry_failed']}


def count_row(out, row, n, media):
    if media == 'comic' and row['status']=='complete' and not row['retry_state']:
        # A comic backfill records an existing file as complete with state 0.
        # Old unmarked downloads and imported files cannot be separated reliably.
        out['unmarked_comic_completions'] += n
        return
    status = {'complete':'completed','cancelled':'canceled'}.get(row['status'],row['status'])
    out[status] += n
    if row['retry_state']==2 and status=='completed':
        out['recovered'] += n
    if row['retry_state']==2 and status=='failed':
        out['retry_failed'] += n


def comic_series(data):
    # Match the same stable number encoding used by the comic transfer queue;
    # never infer a series from the free-text job title or the download host.
    index = {}
    for loader in (comic_catalog.rows, comic_pdf.rows):
        try:
            for series in loader(data):
                key = series['catalog_id'] if series.get('optional') else comic_pdf.KNOWN[series['slug']][0]
                index.update({key*1000+issue['issue_number']:(series['slug'],series['title'])
                              for issue in series['issues']})
        except (OSError,ValueError,TypeError,KeyError):
            # An unreadable manifest does not erase download history.
            continue
    try:
        for episode in comics.read_index(data):
            index[episode['number']] = (comics.SLUG,comics.TITLE)
    except (OSError,ValueError,TypeError,KeyError):
        pass
    return index


def comic_outcomes(data, cut30, cut7, now):
    # Read-only mode never creates a DB on fresh/partial startup.
    path = data/'comic-transfers.sqlite3'
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(
            f"""SELECT number,status,retry_state,
                        COUNT(*) AS n30, SUM(created>=?) AS n7
                   FROM jobs WHERE created BETWEEN ? AND ? AND status IN {TERMINAL}
                  GROUP BY number,status,retry_state""", (cut7,cut30,now))]


def snapshot(data, sql, *, now=None, include_comics=True):
    now = time.time() if now is None else now
    cut7, cut30 = now-7*DAY, now-30*DAY
    names = ('7','30')
    overall = {period:empty() for period in names}
    groups = {period:defaultdict(empty) for period in names}
    # Magazine timestamps are written by SQLite in UTC, comic timestamps
    # use Unix time. Both measure the original enqueue date.
    mags = sql(f"""SELECT s.id AS source_id,s.name AS source,CASE WHEN s.id IS NULL THEN i.publication_id END AS title_id,
                           CASE WHEN s.id IS NULL THEN NULLIF(TRIM(i.publication),'') END AS group_title,j.status,j.retry_state,
                           COUNT(*) AS n30,SUM(j.created>=?) AS n7
                      FROM jobs j LEFT JOIN issues i INDEXED BY idx_issues_insights_job ON i.id=j.issue_id
                                  LEFT JOIN sources s ON s.id=i.source_id
                     WHERE j.created BETWEEN ? AND ? AND j.status IN {TERMINAL}
                     GROUP BY s.id,s.name,title_id,group_title,j.status,j.retry_state""",
               tuple(utc_string(x) for x in (cut7,cut30,now)))
    def add(item, media, grouping):
        for period in names:
            n = item['n'+period]
            if n:
                count_row(overall[period],item,n,media)
                count_row(groups[period][grouping],item,n,media)
    for row in mags:
        if row['source_id'] is not None and row['source']:
            grouping = ('Magazine source',row['source_id'],row['source'])
        elif row['group_title']:
            grouping = ('Magazine title',row['title_id'] or row['group_title'].casefold(),row['group_title'])
        else:
            grouping = ('Magazine title',None,'Unknown magazine')
        add(row,'magazine',grouping)

    comic = comic_outcomes(Path(data),cut30,cut7,now) if include_comics else []
    series = comic_series(Path(data)) if comic else {}
    for row in comic:
        key,label = series.get(row['number'],(None,'Unknown comic series'))
        add(row,'comic',('Comic series',key,label))

    def period_value(period):
        groups_sorted = []
        for (kind,_,label),count in groups[period].items():
            if n:=sum(count[k] for k in ('completed','failed','canceled','interrupted')):
                groups_sorted.append((n,count['failed'],kind,label,count))
        groups_sorted.sort(key=lambda r:(-r[0],-r[1],r[3].casefold(),r[2]))
        rows = [dict(kind=kind,label=label,**tallies(count))
                for _,_,kind,label,count in groups_sorted[:SOURCE_LIMIT]]
        rest = groups_sorted[SOURCE_LIMIT:]
        if rest:
            total = {key:sum(item[4][key] for item in rest) for key in COUNTS}
            rows.append(dict(kind='Other groups',label=f'{len(rest)} other sources or titles',**tallies(total)))
        return dict(**tallies(overall[period]), breakdown=rows)
    return {period:period_value(period) for period in names}
