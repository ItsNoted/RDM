import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth import Auth, COOKIE

HOST = "http://localhost"
ORIGIN = {"Origin": HOST}
NEW = "testing a new local password"


class LoginTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "auth.sqlite3"
        env = patch.dict(os.environ, {"RDM_INITIAL_PASSWORD": "", "RDM_SECURE_COOKIE": "", "RDM_GENERATE_INITIAL_PASSWORD": ""})
        env.start()
        self.addCleanup(env.stop)
        self.auth = Auth(self.path)
        self.auth.initialize()
        self.app = FastAPI()
        self.app.middleware("http")(self.auth.middleware)

        @self.app.get("/{path:path}")
        def protected(path):
            return {"private": True}

    def client(self, address=HOST):
        c = TestClient(self.app, base_url=address, follow_redirects=False)
        self.addCleanup(c.close)
        return c

    def login(self, c, password="admin", origin=HOST, username="admin"):
        return c.post("/login", data={"username": username, "password": password}, headers={"Origin": origin})

    def change(self, c, old="admin", new=NEW, origin=HOST):
        return c.post("/account/password", data={"current": old, "password": new, "confirm": new}, headers={"Origin": origin})

    def test_all_private_routes_and_default_password_gate(self):
        c = self.client()
        for path in ("/", "/discover", "/public-domain", "/admin", "/issues/1/pdf", "/docs"):
            self.assertEqual(c.get(path).headers.get("location"), "/login")
        for path in ("/api/state", "/api/cover/1", "/static/app.js"):
            self.assertEqual(c.get(path).status_code, 401)
        self.assertEqual(c.post("/api/sources", json={}).status_code, 401)
        self.assertIn("Sign in", c.get("/login").text)
        self.assertEqual(c.get("/login").headers["Cache-Control"], "no-store")
        r = self.login(c)
        self.assertEqual(r.headers.get("location"), "/account/password")
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertIn("SameSite=strict", r.headers["set-cookie"])
        self.assertEqual(c.get("/").headers.get("location"), "/account/password")
        self.assertEqual(c.get("/api/state").status_code, 403)
        self.assertEqual(self.change(c, new="too short").status_code, 400)
        old_cookie = c.cookies.get(COOKIE)
        self.assertEqual(self.change(c).headers.get("location"), "/")
        self.assertIsNone(self.auth.session(old_cookie))
        self.assertEqual(c.get("/api/state").json(), {"private": True})
        with sqlite3.connect(self.path) as db:
            self.assertIsInstance(db.execute("SELECT pw FROM account").fetchone()[0], bytes)
            self.assertNotEqual(db.execute("SELECT digest FROM sessions").fetchone()[0], c.cookies.get(COOKIE))

    def test_logout_and_password_persist_across_restarts(self):
        c = self.client()
        self.login(c)
        self.change(c)
        cookie = c.cookies.get(COOKIE)
        os.environ["RDM_INITIAL_PASSWORD"] = "different startup words"
        Auth(self.path).initialize()
        self.assertIsNotNone(Auth(self.path).session(cookie))
        self.assertEqual(c.get("/logout").status_code, 405)
        self.assertEqual(c.post("/logout", headers=ORIGIN).headers["location"], "/login")
        self.assertIsNone(Auth(self.path).session(cookie))
        self.assertEqual(self.login(c).status_code, 401)
        self.assertEqual(self.login(c, NEW).headers.get("location"), "/")

    def test_cross_origin_and_remote_default_login_denied(self):
        c = self.client()
        self.assertEqual(self.login(c, origin="https://another.invalid").status_code, 403)
        self.assertEqual(c.post("/login", data={"username": "admin", "password": "admin"}).status_code, 403)
        remote = self.client("http://rdm.test")
        self.assertEqual(self.login(remote, origin="http://rdm.test").status_code, 403)
        self.assertEqual(remote.get("/api/state").status_code, 401)
        self.login(c)
        self.change(c)
        for headers in ({"Origin": "https://another.invalid"}, {"Origin": HOST, "Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(c.post("/logout", headers=headers).status_code, 403)
            self.assertEqual(c.post("/api/sources", headers=headers, json={}).status_code, 403)
        self.assertEqual(c.get("/api/state").status_code, 200)

    def test_throttling_and_secure_cookie(self):
        c = self.client()
        for _ in range(10):
            self.assertEqual(self.login(c, "invalid test value").status_code, 401)
        retry = self.login(c)
        self.assertEqual(retry.status_code, 429)
        self.assertEqual(retry.headers["Retry-After"], "60")
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE attempts SET started=0")
        https = self.client("https://localhost")
        r = self.login(https, origin="https://localhost")
        self.assertIn("Secure", r.headers["set-cookie"])
        self.assertEqual(r.headers["location"], "/account/password")

    def test_custom_first_password_from_lan(self):
        old = self.path
        path = old.with_name("fresh.sqlite3")
        os.environ["RDM_INITIAL_PASSWORD"] = "temporary example passphrase"
        self.auth.path = path
        self.auth.initialize()
        remote = self.client("http://rdm.test")
        r = self.login(remote, os.environ["RDM_INITIAL_PASSWORD"], origin="http://rdm.test")
        self.assertEqual(r.headers["location"], "/")
        self.assertEqual(remote.get("/api/state").status_code, 200)


    def test_unique_generated_lan_password_requires_rotation_and_removes_file(self):
        os.environ["RDM_GENERATE_INITIAL_PASSWORD"] = "1"
        path = self.path.parent / "fresh"
        path.mkdir()
        self.auth.path = path / "auth.sqlite3"
        self.auth.initialize()
        secret = self.auth.first_password_path
        first = secret.read_text().strip()
        self.assertRegex(first, r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual(secret.stat().st_mode & 0o777, 0o600)

        other = path.parent / "other"
        other.mkdir()
        separate = Auth(other / "auth.sqlite3")
        separate.initialize()
        self.assertNotEqual(separate.first_password_path.read_text().strip(), first)
        Auth(self.auth.path).initialize()
        self.assertEqual(secret.read_text().strip(), first)
        remote = self.client("http://rdm.test")
        self.assertEqual(self.login(remote, origin="http://rdm.test").status_code, 401)
        self.assertEqual(self.login(remote, first, origin="http://rdm.test").headers["location"], "/account/password")
        self.assertEqual(remote.get("/api/state").status_code, 403)
        self.assertEqual(self.change(remote, old=first, origin="http://rdm.test").headers["location"], "/")
        self.assertFalse(secret.exists())
        self.assertEqual(remote.get("/api/state").status_code, 200)

        Auth(self.auth.path).initialize()
        self.assertFalse(secret.exists())
        remote.post("/logout", headers={"Origin": "http://rdm.test"})
        self.assertEqual(self.login(remote, first, origin="http://rdm.test").status_code, 401)
        self.assertEqual(self.login(remote, NEW, origin="http://rdm.test").headers["location"], "/")

    def test_opt_in_does_not_reset_an_existing_password_or_allow_default_over_lan(self):
        c = self.client()
        self.login(c)
        self.change(c)
        cookie = c.cookies.get(COOKIE)
        os.environ["RDM_GENERATE_INITIAL_PASSWORD"] = "1"
        Auth(self.path).initialize()
        self.assertFalse(self.auth.first_password_path.exists())
        self.assertIsNotNone(self.auth.session(cookie))

        # An old setup that has never changed its legacy password stays unchanged.
        other = self.path.parent / "other"
        other.mkdir()
        self.auth.path = other / "auth.sqlite3"
        with patch.dict(os.environ, {"RDM_GENERATE_INITIAL_PASSWORD": ""}):
            self.auth.initialize()
        self.auth.initialize()
        self.assertFalse(self.auth.first_password_path.exists())
        self.assertEqual(self.login(self.client("http://rdm.test"), origin="http://rdm.test").status_code, 403)
        self.assertEqual(self.login(self.client()).status_code, 403)  # Spoofed localhost Host, non-loopback peer.
        with TestClient(self.app, base_url=HOST, follow_redirects=False, client=("127.0.0.1", 56000)) as local:
            self.assertEqual(self.login(local).headers["location"], "/account/password")

    def test_explicit_first_password_keeps_precedence_and_prior_behavior(self):
        os.environ["RDM_GENERATE_INITIAL_PASSWORD"] = "1"
        os.environ["RDM_INITIAL_PASSWORD"] = "operator override example password"
        other = self.path.parent / "configured"
        other.mkdir()
        self.auth.path = other / "auth.sqlite3"
        self.auth.initialize()
        self.assertFalse(self.auth.first_password_path.exists())
        remote = self.client("http://rdm.test")
        self.assertEqual(self.login(remote, os.environ["RDM_INITIAL_PASSWORD"], origin="http://rdm.test").headers["location"], "/")
