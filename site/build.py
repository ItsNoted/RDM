"""Build the public metadata-only directory from versioned RDM manifests."""
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
MANIFESTS = (
    ("archive_catalog.json", "Magazine", None),
    ("bundled_historical_magazines.json", "Magazine", "entries"),
    ("source_catalog.json", "Magazine", None),
    ("source_catalog_feed.json", "Magazine", "entries"),
    ("source_catalog_feed_v2.json", "Magazine", "entries"),
    ("comic-catalog.json", "Comic", "series"),
    ("comic-cbr-catalog.json", "Comic", "series"),
    ("comic-pdf-sources.json", "Comic", None),
)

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

def manifest_rows():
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
            if isinstance(issues, list):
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
            if identity not in rows or not rows[identity]["from"] and low:
                rows[identity] = row
    return sorted(rows.values(), key=lambda row: row["name"].casefold())

def build(out):
    rows = manifest_rows()
    assert rows and any(r["type"] == "Comic" for r in rows)
    exported = json.dumps(rows, ensure_ascii=True, separators=(",", ":"))
    assert not re.search(r"https?://|/download/|\.(?:pdf|cbz|cbr)(?:[\s\"?]|$)", exported, re.I), "Media URL or filename in directory data"
    out.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "app.js"):
        shutil.copyfile(HERE / name, out / name)
    (out / "catalog.js").write_text("window.RDM_DATA=" + exported + ";\n", encoding="utf-8")
    (out / ".nojekyll").touch()
    print(f"Built metadata for {len(rows)} sources.")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: build.py OUTPUT_DIRECTORY")
    build(Path(sys.argv[1]))
