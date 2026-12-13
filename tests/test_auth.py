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
        env = patch.dict(os.environ, {"RDM_INITIAL_PASSWORD": "", "RDM_SECURE_COOKIE": ""})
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

    def change(self, c, old="admin", new=NEW):
        return c.post("/account/password", data={"current": old, "password": new, "confirm": new}, headers=ORIGIN)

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
