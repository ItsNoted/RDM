"""Single-owner sign-in and server-side sessions for RDM."""
from contextlib import contextmanager
from hashlib import pbkdf2_hmac, sha256
from html import escape
from hmac import compare_digest
from pathlib import Path
import os
import re
import secrets
import sqlite3
import stat
import time
from urllib.parse import parse_qs, urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

COOKIE = "rdm_session"
MAX_AGE = 365 * 86400
ATTEMPT_WINDOW = 60
ATTEMPT_LIMIT = 10
LOCAL = {"localhost", "127.0.0.1", "::1"}
FORM_PATHS = {"/login", "/account/password", "/logout"}
BASE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "same-origin"}


def password_hash(password, salt):
    return pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def acceptable(password):
    return 12 <= len(password) <= 256 and password.casefold() != "admin"


def generate_initial_password():
    return os.environ.get("RDM_GENERATE_INITIAL_PASSWORD", "").lower() in {"1", "true", "on"}


def clean_origin(request, required=False):
    if request.headers.get("sec-fetch-site") not in (None, "none", "same-origin"):
        return False
    origin = request.headers.get("origin") or request.headers.get("referer")
    if origin is None:
        return not required or request.headers.get("sec-fetch-site") == "same-origin"
    try:
        parsed = urlsplit(origin)
        return parsed.scheme in {"http", "https"} and parsed.netloc.casefold() == request.headers.get("host", "").casefold()
    except ValueError:
        return False


async def fields(request):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
        return {}
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 4096:
            return {}
        payload.extend(chunk)
    try:
        form = parse_qs(payload.decode(), keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=8)
        return {key: value[0] for key, value in form.items() if len(value) == 1 and len(value[0]) <= 256}
    except (ValueError, UnicodeError):
        return {}


def redirect(path):
    return RedirectResponse(path, status_code=303, headers=BASE_HEADERS)


def screen(mode, message="", status=200, setup=False):
    change = mode == "password"
    title = "Choose a password" if setup else ("Change password" if change else "Sign in")
    action = "/account/password" if change else "/login"
    description = (
        "Replace the first-run password before opening your reading library." if setup
        else ("Set a new password of at least 12 characters." if change else "Sign in to your reading library.")
    )
    current = (
        '<label>Current password<input type="password" name="current" autocomplete="current-password" required maxlength="256"></label>'
        if change else
        '<label>Username<input name="username" autocomplete="username" required autofocus maxlength="80"></label>'
        '<label>Password<input type="password" name="password" autocomplete="current-password" required maxlength="256"></label>'
    )
    new = (
        '<label>New password<input type="password" name="password" autocomplete="new-password" minlength="12" maxlength="256" required></label>'
        '<label>Confirm new password<input type="password" name="confirm" autocomplete="new-password" minlength="12" maxlength="256" required></label>'
        if change else ""
    )
    alert = '<p role="alert" class="error">' + escape(message) + '</p>' if message else ""
    back = ('<a href="/">Back to library</a>' if change and not setup else "")
    logout = '<form method="post" action="/logout"><button class="secondary">Sign out</button></form>' if change and setup else ""
    body = f"""<!doctype html><html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Reading Discovery Manager</title>
<style>
:root{{color-scheme:dark;font:16px system-ui,sans-serif}}
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#111519;color:#f3f1ff}}
main{{width:min(25rem,calc(100% - 5rem));padding:1.75rem;background:#181e23;border:1px solid #293137;border-radius:1rem}}
h1{{margin:.5rem 0;font-size:1.7rem}}p{{color:#b9b9d2;line-height:1.5}}
.brand{{color:#74d6b7;font-weight:700;letter-spacing:.06em;font-size:.82rem}}
form,label{{display:grid;gap:.5rem}}form{{gap:1rem;margin-top:1.2rem}}
input,button{{box-sizing:border-box;width:100%;font:inherit;color:inherit;padding:.65rem .75rem;border-radius:.5rem}}
input{{background:#10111c;border:1px solid #565774}}button{{background:#74d6b7;color:#102b22;font-weight:700;border:0;cursor:pointer}}
.secondary{{background:#292a3d;color:inherit}}.error{{color:#ffb6b6}}a{{display:inline-block;color:#9be5d0;margin-top:1rem}}
:focus-visible{{outline:2px solid #9be5d0;outline-offset:2px}}
</style></head><body><main><div class="brand">READING DISCOVERY MANAGER</div><h1>{title}</h1>
<p>{description}</p>{alert}<form method="post" action="{action}">{current}{new}<button>{title}</button></form>{back}{logout}
</main></body></html>"""
    return HTMLResponse(body, status_code=status, headers={
        **BASE_HEADERS,
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
    })


class Auth:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    @property
    def first_password_path(self):
        return self.path.with_name("first-run-password")

    def _generated_password(self):
        # Persist before committing the account, so a failed startup can retry.
        path = self.first_password_path
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "r", encoding="ascii") as file:
                info = os.fstat(file.fileno())
                if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid():
                    raise RuntimeError("The first-run password file must be private and owned by RDM.")
                password = file.read(64).strip()
                if re.fullmatch(r"[A-Za-z0-9_-]{43}", password) is None:
                    raise RuntimeError("The first-run password file is invalid.")
                return password
        password = secrets.token_urlsafe(32)
        try:
            with os.fdopen(fd, "w", encoding="ascii") as file:
                os.fchmod(file.fileno(), 0o600)
                file.write(password + "\n")
                file.flush()
                os.fsync(file.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return password

    def _clear_generated_password(self):
        try:
            self.first_password_path.unlink(missing_ok=True)
        except OSError:
            import logging
            logging.getLogger(__name__).warning("Could not remove the retired first-run password file.")

    def initialize(self):
        initial = os.environ.get("RDM_INITIAL_PASSWORD", "")
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS account (
                  id INTEGER PRIMARY KEY CHECK (id=1), salt BLOB NOT NULL,
                  pw BLOB NOT NULL, must_change INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS attempts (started INTEGER NOT NULL);
            """)
            db.execute("BEGIN IMMEDIATE")
            account = db.execute("SELECT must_change FROM account").fetchone()
            if account is None:
                if initial and not acceptable(initial):
                    raise RuntimeError("RDM_INITIAL_PASSWORD must be a non-default password of 12–256 characters.")
                password = initial or (self._generated_password() if generate_initial_password() else "admin")
                salt = secrets.token_bytes(24)
                db.execute("INSERT INTO account VALUES (1,?,?,?)",
                           (salt, password_hash(password, salt), not initial))
            elif not account[0]:
                self._clear_generated_password()
        self.path.chmod(0o600)

    def session(self, value):
        if not value or re.fullmatch(r"[A-Za-z0-9_-]{43}", value) is None:
            return None
        digest = sha256(value.encode()).hexdigest()
        with self.db() as db:
            return db.execute("""SELECT digest,must_change FROM sessions CROSS JOIN account
                                 WHERE digest=? AND expires>?""", (digest, int(time.time()))).fetchone()

    def _attempt(self):
        now = int(time.time())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM attempts WHERE started<=?", (now - ATTEMPT_WINDOW,))
            if db.execute("SELECT count(*) FROM attempts").fetchone()[0] >= ATTEMPT_LIMIT:
                return None
            db.execute("INSERT INTO attempts VALUES (?)", (now,))
            return db.execute("SELECT salt,pw,must_change FROM account").fetchone()

    @staticmethod
    def _new_session(db):
        value = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        db.execute("INSERT INTO sessions VALUES (?,?)", (sha256(value.encode()).hexdigest(), now + MAX_AGE))
        db.execute("DELETE FROM attempts")
        return value

    def login(self, username, password, local):
        account = self._attempt()
        if account is None:
            return "limited", None, False
        salt, digest, must_change = account
        valid = compare_digest(digest, password_hash(password, salt))
        if not valid or not compare_digest(username.encode(), b"admin"):
            return "invalid", None, False
        if must_change and compare_digest(password.encode(), b"admin") and not local:
            return "local", None, False
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT pw FROM account").fetchone()[0] != digest:
                return "invalid", None, False
            return "ok", self._new_session(db), must_change

    def change(self, session_digest, old, updated):
        account = self._attempt()
        if account is None:
            return "limited", None
        salt, digest, _ = account
        if not compare_digest(digest, password_hash(old, salt)) or old == updated:
            return "invalid", None
        new_salt = secrets.token_bytes(24)
        new_hash = password_hash(updated, new_salt)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if (db.execute("SELECT pw FROM account").fetchone()[0] != digest or
                    db.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?",
                               (session_digest, int(time.time()))).fetchone() is None):
                return "invalid", None
            db.execute("UPDATE account SET salt=?,pw=?,must_change=0", (new_salt, new_hash))
            db.execute("DELETE FROM sessions")
            value = self._new_session(db)
        self._clear_generated_password()
        return "ok", value

    def revoke(self, session):
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (session,))

    @staticmethod
    def secure(request):
        return request.url.scheme == "https" or os.environ.get("RDM_SECURE_COOKIE", "").lower() in {"1", "true", "on"}

    def cookie(self, request, response, value):
        response.set_cookie(COOKIE, value, httponly=True, secure=self.secure(request),
                            samesite="strict", max_age=MAX_AGE, path="/")
        return response

    async def middleware(self, request: Request, call_next):
        path = request.url.path
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not clean_origin(request, required=path in FORM_PATHS):
            return JSONResponse({"detail": "Cross-origin write denied"}, status_code=403, headers=BASE_HEADERS)
        # Only the dedicated read-only OPDS endpoints use their own Basic credentials.
        if request.method in {"GET", "HEAD"} and (path == "/opds" or path.startswith("/opds/")):
            response = await call_next(request)
            response.headers.setdefault("Cache-Control", "private, no-store")
            return response
        session = await run_in_threadpool(self.session, request.cookies.get(COOKIE))
        if path in FORM_PATHS:
            if request.method not in {"GET", "POST"} or (path == "/logout" and request.method != "POST"):
                return JSONResponse({"detail": "Method not allowed"}, status_code=405, headers=BASE_HEADERS)
            if path == "/login":
                if session:
                    return redirect("/account/password" if session[1] else "/")
                if request.method == "GET":
                    return screen("login")
                form = await fields(request)
                result, value, must_change = await run_in_threadpool(
                    self.login, form.get("username", ""), form.get("password", ""),
                    request.url.hostname in LOCAL and (not generate_initial_password() or
                                                       (request.client and request.client.host in LOCAL)))
                if result == "ok":
                    return self.cookie(request, redirect("/account/password" if must_change else "/"), value)
                if result == "limited":
                    result = screen("login", "Too many attempts. Try again in a minute.", 429)
                    result.headers["Retry-After"] = str(ATTEMPT_WINDOW)
                    return result
                if result == "local":
                    return screen("login", "Set up the first password from localhost or configure an initial password on the server.", 403)
                return screen("login", "That username or password didn’t match.", 401)
            if session is None:
                return redirect("/login")
            if path == "/logout":
                await run_in_threadpool(self.revoke, session[0])
                response = redirect("/login")
                response.delete_cookie(COOKIE, path="/", secure=self.secure(request), httponly=True, samesite="strict")
                return response
            if request.method == "GET":
                return screen("password", setup=session[1])
            form = await fields(request)
            updated = form.get("password", "")
            if not acceptable(updated) or updated != form.get("confirm"):
                return screen("password", "Use at least 12 characters and enter the same new password twice.", 400, session[1])
            result, value = await run_in_threadpool(self.change, session[0], form.get("current", ""), updated)
            if result == "limited":
                response = screen("password", "Too many attempts. Try again in a minute.", 429, session[1])
                response.headers["Retry-After"] = str(ATTEMPT_WINDOW)
                return response
            if result != "ok":
                return screen("password", "Check your current password and choose a different new one.", 401, session[1])
            return self.cookie(request, redirect("/"), value)

        if not session or session[1]:
            detail = "Change your initial password first" if session else "Sign in required"
            if path.startswith(("/api/", "/static/")) or request.method not in {"GET", "HEAD"}:
                return JSONResponse({"detail": detail}, status_code=403 if session else 401, headers=BASE_HEADERS)
            return redirect("/account/password" if session else "/login")
        response = await call_next(request)
        if not path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
