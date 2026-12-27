"""Opt-in, read-only OPDS 1.2 access to RDM's saved library."""
import base64
import binascii
import contextlib
import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("", ATOM)
NAV = "application/atom+xml;profile=opds-catalog;kind=navigation"
ACQ = "application/atom+xml;profile=opds-catalog;kind=acquisition"
FREE = "http://opds-spec.org/acquisition"
PAGE_SIZE = 50
HEADERS = {"Cache-Control": "private, no-store", "Vary": "Authorization",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
KINDS = {"books": "Books", "magazines": "Magazines", "comics": "Comics"}
MEDIA = {"books": "application/epub+zip", "magazines": "application/pdf"}
KEY = "opds_access_digest"
IDENTIFIER = "opds_catalog_id"


class Configuration(BaseModel):
    enabled: bool = Field(strict=True)
    rotate: bool = Field(default=False, strict=True)


def xml_text(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value or ""))


def element(parent, tag, value=None, **attrs):
    node = ET.SubElement(parent, "{%s}%s" % (ATOM, tag), attrs)
    if value is not None:
        node.text = xml_text(value)
    return node


def file_within(root, supplied, suffix):
    if not supplied:
        return None
    try:
        path = Path(supplied)
        if path.is_symlink() or path.suffix.lower() != suffix:
            return None
        resolved = path.resolve(strict=True)
        return resolved if resolved.is_relative_to(root) and resolved.is_file() else None
    except (OSError, RuntimeError, ValueError):
        return None


def register(app, data, root, sql, connect, dbpath, comics):
    books_root = Path(os.environ.get("RDM_BOOKS_ROOT", str(data / "books"))).resolve()
    books_db = data / "gutenberg.sqlite3"

    def setting(key):
        row = sql("SELECT value FROM settings WHERE key=?", (key,), True)
        return row["value"] if row else ""

    @app.get("/api/opds/settings")
    def settings():
        return {"enabled": bool(setting(KEY)), "path": "/opds", "username": "rdm"}

    @app.put("/api/opds/settings")
    def configure(x: Configuration):
        password = ""
        with connect(dbpath) as c:
            c.execute("BEGIN IMMEDIATE")
            if not x.enabled:
                c.execute("DELETE FROM settings WHERE key=?", (KEY,))
            else:
                if x.rotate or not c.execute("SELECT 1 FROM settings WHERE key=?", (KEY,)).fetchone():
                    password = secrets.token_urlsafe(32)
                    c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",
                              (KEY, sha256(password.encode()).hexdigest()))
                c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (IDENTIFIER, str(uuid.uuid4())))
        return {**settings(), **({"password": password} if password else {})}

    def authorized(request):
        digest = setting(KEY)
        if not digest:
            raise HTTPException(404, "OPDS is disabled", headers=HEADERS)
        header = request.headers.get("Authorization", "")
        username = password = ""
        if header.lower().startswith("basic ") and len(header) <= 1024:
            try:
                decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
                username, password = decoded.split(":", 1)
            except (ValueError, UnicodeError, binascii.Error):
                pass
        if username != "rdm" or not compare_digest(sha256(password.encode()).hexdigest(), digest):
            raise HTTPException(401, "OPDS credentials required",
                                headers={**HEADERS, "WWW-Authenticate": 'Basic realm="RDM OPDS", charset="UTF-8"'})
        return setting(IDENTIFIER)

    def page_link(kind, page):
        return "/opds/" + kind + "?page=" + str(page)

    def book_rows(page, number=None):
        if not books_db.is_file():
            return []
        with contextlib.closing(sqlite3.connect("file:" + str(books_db) + "?mode=ro", uri=True, timeout=5)) as c:
            c.row_factory = sqlite3.Row
            base = "SELECT book.id,book.title,book.authors,downloaded.relative FROM downloaded JOIN book USING(id)"
            if number is not None:
                return [dict(row) for row in c.execute(base + " WHERE book.id=?", (number,))]
            return [dict(row) for row in c.execute(base + " ORDER BY book.title COLLATE NOCASE,book.id LIMIT ? OFFSET ?",
                                                  (PAGE_SIZE + 1, (page-1) * PAGE_SIZE))]

    def mag_rows(page=None, number=None):
        base = "SELECT id, publication, title, local_path FROM issues WHERE local_path<>''"
        if number is not None:
            return sql(base + " AND id=?", (number,))
        return sql(base + " ORDER BY publication COLLATE NOCASE,title COLLATE NOCASE,id LIMIT ? OFFSET ?",
                   (PAGE_SIZE+1, (page-1)*PAGE_SIZE))

    def new_feed(catalog_id, section, title, self_url, media):
        feed = ET.Element("{%s}feed" % ATOM)
        element(feed, "id", "urn:uuid:" + str(uuid.uuid5(uuid.UUID(catalog_id), section)))
        element(feed, "title", title)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        element(feed, "updated", stamp)
        author = element(feed, "author")
        element(author, "name", "RDM")
        element(feed, "link", rel="self", href=self_url, type=media)
        element(feed, "link", rel="start", href="/opds", type=NAV)
        return feed, stamp

    def entry(feed, cid, key, title, stamp, author=None):
        row = element(feed, "entry")
        element(row, "id", "urn:uuid:" + str(uuid.uuid5(uuid.UUID(cid), key)))
        element(row, "title", title)
        element(row, "updated", stamp)
        if author:
            element(element(row, "author"), "name", author)
        return row

    def xml_response(feed, media):
        return Response(ET.tostring(feed, encoding="utf-8", xml_declaration=True), media_type=media,
                        headers=HEADERS)

    @app.api_route("/opds", methods=["GET", "HEAD"])
    @app.api_route("/opds/", methods=["GET", "HEAD"], include_in_schema=False)
    def index(request: Request):
        cid = authorized(request)
        feed, stamp = new_feed(cid, "root", "Reading Discovery Manager", "/opds", NAV)
        for kind, title in KINDS.items():
            if kind == "comics" and comics is None:
                continue
            row = entry(feed, cid, "nav-" + kind, title, stamp)
            element(row, "link", rel="subsection", href=page_link(kind, 1), type=ACQ)
        return xml_response(feed, NAV)

    def comic_rows(page):
        rows = sorted(comics.opds_library()["issues"], key=lambda x: (
            (x.get("series") or "").casefold(), x.get("issue_number") or 0, x["number"]))
        return rows[(page-1)*PAGE_SIZE:page*PAGE_SIZE+1]

    @app.api_route("/opds/{kind}", methods=["GET", "HEAD"])
    def collection(request: Request, kind: str, page: int = Query(1, ge=1, le=100000)):
        cid = authorized(request)
        if kind not in KINDS or (kind == "comics" and comics is None):
            raise HTTPException(404)
        feed, stamp = new_feed(cid, kind + "-" + str(page), KINDS[kind], page_link(kind, page), ACQ)
        if page > 1:
            element(feed, "link", rel="previous", href=page_link(kind, page-1), type=ACQ)
        rows = book_rows(page) if kind == "books" else mag_rows(page) if kind == "magazines" else comic_rows(page)
        if len(rows) > PAGE_SIZE:
            element(feed, "link", rel="next", href=page_link(kind, page+1), type=ACQ)
        for item in rows[:PAGE_SIZE]:
            if kind == "books":
                if not file_within(books_root, books_root / item["relative"], ".epub"):
                    continue
                number, title, author = item["id"], item["title"], item["authors"]
            elif kind == "magazines":
                if not file_within(root, item["local_path"], ".pdf"):
                    continue
                number, title, author = item["id"], (item["publication"] or "Magazine") + " · " + (item["title"] or "Issue"), item["publication"]
            else:
                number = item["number"]
                author = item.get("series")
                title = (author or "Comic") + " · " + (item.get("title") or ("Issue " + str(item.get("issue_number", number))))
            media = MEDIA.get(kind) or ("application/vnd.comicbook+zip" if item.get("format") == "CBZ" else "application/pdf")
            row = entry(feed, cid, kind + "-" + str(number), title, stamp, author)
            element(row, "link", rel=FREE, href="/opds/" + kind + "/" + str(number) + "/file", type=media)
        return xml_response(feed, ACQ)

    @app.api_route("/opds/{kind}/{number:int}/file", methods=["GET", "HEAD"])
    def download(request: Request, kind: str, number: int):
        authorized(request)
        if kind == "comics":
            if comics is None:
                raise HTTPException(404)
            response = comics.opds_file(number)
            response.headers.update(HEADERS)
            return response
        if kind == "books":
            rows = book_rows(1, number)
            target = file_within(books_root, books_root / rows[0]["relative"], ".epub") if rows else None
        elif kind == "magazines":
            rows = mag_rows(number=number)
            target = file_within(root, rows[0]["local_path"], ".pdf") if rows else None
        else:
            raise HTTPException(404)
        if not target:
            raise HTTPException(404, "Publication is not saved")
        return FileResponse(target, filename=target.name, media_type=MEDIA[kind], headers=HEADERS)
