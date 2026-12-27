"""Build the public metadata-only directory from versioned RDM manifests."""
import hashlib
from datetime import date, datetime
import json
import re
import shutil
import sys
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
MANIFESTS = (
    ("archive_catalog.json", "Magazine", None),
    ("usmodernist_archive.json", "Magazine", None),
    ("ecologist_archive.json", "Magazine", None),
    ("bundled_historical_magazines.json", "Magazine", "entries"),
    ("source_catalog.json", "Magazine", None),
    ("source_catalog_field_stream.json", "Magazine", "entries"),
    ("source_catalog_feed.json", "Magazine", "entries"),
    ("source_catalog_feed_v2.json", "Magazine", "entries"),
    ("extended_archive_feed.json", "Magazine", "entries"),
    ("additional_archive_feed.json", "Magazine", "entries"),
    ("source_catalog_modern_archive.json", "Magazine", "entries"),
    ("shared_archive_feed.json", "Magazine", "entries"),
    ("comic-catalog.json", "Comic", "series"),
    ("comic-cbr-catalog.json", "Comic", "series"),
    ("comic-pdf-sources.json", "Comic", None),
)

# Preserve preexisting public links and artwork for this alternate spelling.
TITLE_ALIASES = {"wolf-s-head-2017": "wolfs-head-2017"}

def built_in_source_ids():
    sys.path.insert(0, str(APP))
    try:
        import la84_soccer
        import nintendo_power
        return {slug(nintendo_power.NAME), slug(la84_soccer.listing()["name"])}
    finally:
        sys.path.pop(0)

def clean(value):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"(?:https?://|www\.)[^\s<>]+|\S+\.(?:pdf|cbz|cbr)(?:\?\S+)?", "", value, flags=re.I)
    return " ".join(value.split())[:400]

def year(value):
    match = re.match(r"^(\d{4})(?:$|-)", str(value))
    return int(match[1]) if match and 1000 <= int(match[1]) <= 2200 else None

def slug(value):
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")

def catalog_timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value).isoformat()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
            return datetime.fromisoformat(value).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return None

def manifest_rows():
    # Use the same validated regular issue rows as RDM for external PDF archives.
    sys.path.insert(0, str(APP))
    try:
        from archive_catalog import ENTRIES
    finally:
        sys.path.pop(0)
    archives = {entry["name"]: entry for entry in ENTRIES.values()}
    rows = {}
    for filename, kind, key in MANIFESTS:
        payload = json.loads((APP / filename).read_bytes())
        for data in payload if key is None else payload[key]:
            name = clean(data.get("name", data.get("title")))
            identity = slug(name)
            if not identity:
                continue
            if kind == "Comic" and year(data.get("run_year")):
                identity += f"-{year(data['run_year'])}"
            issues = data.get("issues")
            low = year(data.get("run_year"))
            high = year(data.get("latest_issue_year"))
            if filename in ("archive_catalog.json", "usmodernist_archive.json", "ecologist_archive.json") and data.get("external_pdfs"):
                archive = archives[name]
                issues = archive["rows"]
                years = sorted(y for _, stamp, *_ in issues if (y := year(stamp)))
                if years:
                    low, high = years[0], years[-1]
                count = archive["issue_count"]
            elif isinstance(issues, list):
                years = sorted(y for issue in issues if (y := year(issue[1] if isinstance(issue,list) and len(issue)>1 else issue.get("date") if isinstance(issue,dict) else None)))
                if years:
                    low, high = years[0], years[-1]
                count = len(issues)
            else:
                count = data.get("issue_count") or 0
            category = "Comics" if kind == "Comic" else clean(data.get("category")) or "General Collections"
            row = {"id": identity, "name": name, "type": kind, "category": category,
                   "blurb": clean(data.get("description")), "count": count if type(count) is int and count >= 0 else 0,
                   "from": low, "to": high if not (low and high and low > high) else None}
            stamped = catalog_timestamp(data.get("added_on")) or catalog_timestamp(data.get("catalog_batch"))
            existing = rows.get(identity)
            previous = existing.get("addedDate") if existing else None
            if existing is None or not existing["from"] and low:
                rows[identity] = row
            candidates = [d for d in (previous, stamped) if d]
            if candidates:
                rows[identity]["addedDate"] = min(candidates)
                rows[identity]["addedDateBasis"] = "recorded"
    return sorted(rows.values(), key=lambda row: row["name"].casefold())

def apply_published_feeds(rows, feed_dir):
    published_ids = set()
    if feed_dir is None:
        return published_ids
    sys.path.insert(0, str(APP))
    try:
        from catalog_feed import validate
        from source_categories import LABELS
    finally:
        sys.path.pop(0)
    for version, filename in ((1, "source_catalog_feed.json"), (2, "source_catalog_feed_v2.json")):
        _raw, entries = validate((feed_dir / filename).read_bytes(), LABELS, time.time(), version=version)
        for source in entries:
            name = clean(source["name"])
            ident = slug(name)
            if not ident:
                raise ValueError("A published title has no stable public catalog ID.")
            published_ids.add(ident)
            stamp = source["catalog_batch"]
            previous = rows.get(ident)
            if previous is not None and previous["type"] != "Magazine":
                raise ValueError("A published magazine conflicts with another catalog type.")
            old_batch = previous.get("catalogDate", "") if previous else ""
            if previous and old_batch and old_batch[:10] > stamp[:10]:
                continue
            row = previous or {"id": ident, "name": name, "type": "Magazine", "from": None}
            issues = source.get("issues", ())
            earliest = min((int(x.date[:4]) for x in issues), default=None)
            if earliest is not None or row.get("from") is None:
                row["from"] = earliest
            row.update(category=source["category"], blurb=clean(source["description"]),
                       count=source["issue_count"], to=source["latest_issue_year"], catalogDate=stamp)
            if previous and row.get("addedDate") and row["addedDate"][:10] < stamp[:10]:
                row["updatedDate"] = stamp
            elif not row.get("addedDate"):
                row["addedDate"], row["addedDateBasis"] = stamp, "recorded"
            rows[ident] = row
    return published_ids


def build(out, feed_dir=None):
    # Fail the Pages release if running RDM instances would reject the shared archive.
    sys.path.insert(0, str(APP))
    try:
        from catalog_feed import validate
        from source_categories import LABELS
        validate((APP / "extended_archive_feed.json").read_bytes(), LABELS, time.time(), version=4)
        validate((APP / "additional_archive_feed.json").read_bytes(), LABELS, time.time(), version=5)
        validate((APP / "source_catalog_modern_archive.json").read_bytes(), LABELS, time.time(), version=6)
        validate((APP / "shared_archive_feed.json").read_bytes(), LABELS, time.time(), version=3)
    finally:
        sys.path.pop(0)
    rows = manifest_rows()
    supplemental = json.loads((HERE / "directory-supplement.json").read_text())
    by_id = {row["id"]: row for row in rows}
    source_ids = set(by_id) | built_in_source_ids()
    allowed = {"id", "name", "type", "category", "blurb", "count", "from", "to", "catalogDate"}
    for row in supplemental:
        if not isinstance(row, dict) or set(row) - allowed or not re.fullmatch(r"[a-z0-9-]+", row.get("id", "")):
            raise ValueError("Invalid supplemental catalog metadata")
        ident = TITLE_ALIASES.get(row["id"], row["id"])
        existing = by_id.get(ident)
        if existing is None:
            by_id[ident] = dict(row, id=ident)
        elif row.get("catalogDate"):
            existing["catalogDate"] = row["catalogDate"]
    history = json.loads((HERE / "dates-added.json").read_text())
    for ident, row in by_id.items():
        if ident in history:
            stamp, basis = history[ident]
            if not stamp or catalog_timestamp(stamp) != stamp or basis not in {"history", "recorded"}:
                raise ValueError(f"Invalid catalog addition date: {ident}")
            explicit = row.get("addedDate")
            if not explicit or stamp <= explicit:
                row["addedDate"], row["addedDateBasis"] = stamp, basis
    source_ids.update(apply_published_feeds(by_id, feed_dir))
    # Supplemental metadata cannot create a public listing. Require both a
    # real RDM source and at least one indexed issue.
    visible_by_id = {
        ident: row for ident, row in by_id.items()
        if ident in source_ids and type(row.get("count")) is int and row["count"] > 0
    }
    rows = sorted(visible_by_id.values(), key=lambda row: row["name"].casefold())
    assert rows and any(r["type"] == "Comic" for r in rows)
    exported = json.dumps(rows, ensure_ascii=True, separators=(",", ":"))
    assert not re.search(r"https?://|/download/|\.(?:pdf|cbz|cbr)(?:[\s\"?]|$)", exported, re.I), "Media URL or filename in directory data"
    out.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "app.js"):
        shutil.copyfile(HERE / name, out / name)
    (out / "catalog.js").write_text("window.RDM_DATA=" + exported + ";\n", encoding="utf-8")
    magazines = sum(row["type"] == "Magazine" for row in rows)
    comics = sum(row["type"] == "Comic" for row in rows)
    counts = {"schema_version": 1, "magazines": magazines, "comics": comics, "total": magazines + comics}
    (out / "catalog-counts.json").write_text(json.dumps(counts, separators=(",", ":")) + "\n")

    cover_script = (HERE / "cover-examples.js").read_text()
    covers = json.loads(cover_script.removeprefix("window.RDM_COVER_EXAMPLES=").strip().removesuffix(";"))
    (out / "covers").mkdir(exist_ok=True)
    published_covers = {}
    for ident, (path, credit) in covers.items():
        if TITLE_ALIASES.get(ident, ident) not in by_id or path != f"covers/{ident}.webp" or not credit or re.search(r"https?://|[<>]", credit):
            raise ValueError(f"Invalid cover metadata: {ident}")
        if TITLE_ALIASES.get(ident, ident) not in visible_by_id:
            continue
        thumb = HERE / path
        if thumb.stat().st_size > 60_000:
            raise ValueError(f"Invalid cover thumbnail: {path}")
        thumb_bytes = thumb.read_bytes()
        if thumb_bytes[8:12] != b"WEBP":
            raise ValueError(f"Invalid cover thumbnail: {path}")
        (out / path).write_bytes(thumb_bytes)
        # Hash the same bytes we just wrote so replacing art keeps the source path stable.
        cache_key = hashlib.sha256(thumb_bytes).hexdigest()[:12]
        published_covers[ident] = [f"{path}?v={cache_key}", credit]
    cover_export = json.dumps(published_covers, ensure_ascii=True, separators=(",", ":"))
    (out / "cover-examples.js").write_text("window.RDM_COVER_EXAMPLES=" + cover_export + ";\n", encoding="utf-8")
    html = out / "index.html"
    page = html.read_text()
    for asset in ("app.js", "cover-examples.js", "catalog.js"):
        cache_key = hashlib.sha256((out / asset).read_bytes()).hexdigest()[:12]
        page, matched = re.subn(r'(src="' + re.escape(asset) + r')(?:\?[^"]*)?(")',
                                 lambda m: f"{m[1]}?v={cache_key}{m[2]}", page)
        if matched != 1:
            raise ValueError(f"Expected one script reference for {asset}")
    html.write_text(page)
    (out / ".nojekyll").touch()
    print(f"Built metadata for {len(rows)} sources with indexed issues.")

if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("Usage: build.py OUTPUT_DIRECTORY [PUBLISHED_FEED_DIRECTORY]")
    build(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) == 3 else None)

