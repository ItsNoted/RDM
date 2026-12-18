"""Check that catalog contributions do not create default-on starter sources."""
import json
import subprocess
import sys

MAGAZINES = "app/source_catalog.json"
BUILTIN_COMICS = "app/comic-pdf-sources.json"
OPTIONAL_COMICS = ("app/comic-catalog.json", "app/comic-cbr-catalog.json")


def rows_at(ref, path):
    data = subprocess.check_output(["git", "show", f"{ref}:{path}"])
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Catalog manifest is too large.")
    payload = json.loads(data)
    return payload["series"] if path in OPTIONAL_COMICS else payload


def indexed(rows, key):
    if not isinstance(rows, list):
        raise ValueError("Invalid catalog manifest.")
    result = {}
    for row in rows:
        value = row[key]
        if not isinstance(value, str) or not value or value in result:
            raise ValueError("Missing or duplicate catalog source identifier.")
        result[value] = row
    return result


def check(base, head):
    previous = indexed(rows_at(base, MAGAZINES), "url")
    current = indexed(rows_at(head, MAGAZINES), "url")
    for url, source in current.items():
        old = previous.get(url)
        inherited = old and old.get("starter") is True
        if not inherited and source.get("starter") is not False:
            raise ValueError("New and optional magazine sources must use starter: false.")
        if inherited and type(source.get("starter")) is not bool:
            raise ValueError("The starter field must be a JSON boolean.")
        if inherited and source["starter"] and any(old.get(k) != source.get(k) for k in ("name", "kind")):
            raise ValueError("A new submission must not replace an existing starter source.")
    previous_comics = indexed(rows_at(base, BUILTIN_COMICS), "slug")
    current_comics = indexed(rows_at(head, BUILTIN_COMICS), "slug")
    if current_comics.keys() - previous_comics.keys():
        raise ValueError("Submit new comics to an optional comic catalog, not the built-in PDF list.")
    for path in OPTIONAL_COMICS:
        if any(source.get("optional") is not True for source in indexed(rows_at(head, path), "slug").values()):
            raise ValueError("Comic catalog submissions must use optional: true.")


if __name__ == "__main__":
    try:
        check(*sys.argv[1:])
    except ValueError as exc:
        if isinstance(exc, json.JSONDecodeError):
            raise SystemExit("A source manifest contains invalid JSON.")
        raise SystemExit(str(exc))
    except (subprocess.SubprocessError, KeyError, TypeError):
        raise SystemExit("Could not verify the submitted source manifests.")
