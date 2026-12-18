"""Opt-in, device-scoped push for the existing curated Catalog worker."""
import base64
from contextlib import contextmanager
from hashlib import sha256
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import stat
from urllib.parse import urlsplit

import requests

HOST_PATHS = {
    'fcm.googleapis.com': re.compile(r'/fcm/send/[A-Za-z0-9_:.~-]+'),
    'updates.push.services.mozilla.com': re.compile(r'/(?:w?push)/v[12]/[A-Za-z0-9_.~-]+'),
    'web.push.apple.com': re.compile(r'/[A-Za-z0-9_./~-]+'),
}
MAX_DEVICES = 20
ERR_ENDPOINT = 'This browser push provider is not supported.'


def supported_endpoint(endpoint):
    if not isinstance(endpoint, str) or not 1 <= len(endpoint) <= 2048:
        raise ValueError(ERR_ENDPOINT)
    try:
        parsed = urlsplit(endpoint)
        rule = HOST_PATHS.get(parsed.netloc)
        if (parsed.scheme != 'https' or not rule or parsed.query or parsed.fragment
                or not rule.fullmatch(parsed.path) or any(p in ('', '.', '..') for p in parsed.path[1:].split('/'))
                or endpoint != 'https://' + parsed.netloc + parsed.path):
            raise ValueError(ERR_ENDPOINT)
    except ValueError:
        raise ValueError(ERR_ENDPOINT) from None
    return parsed


def b64_key(value, size):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,90}', value):
        raise ValueError('Invalid browser push keys.')
    try:
        raw = base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))
    except ValueError:
        raise ValueError('Invalid browser push keys.') from None
    if len(raw) != size or (size == 65 and raw[0] != 4):
        raise ValueError('Invalid browser push keys.')
    return value


def clean_subscription(payload):
    try:
        endpoint, keys = payload['endpoint'], payload['keys']
        supported_endpoint(endpoint)
        return {'endpoint': endpoint, 'keys': {
            'p256dh': b64_key(keys['p256dh'], 65), 'auth': b64_key(keys['auth'], 16)}}
    except (KeyError, TypeError):
        raise ValueError('Invalid browser push subscription.') from None


def device_id(endpoint):
    return sha256(endpoint.encode()).hexdigest()


def check_device(key):
    if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{64}', key):
        raise ValueError('Invalid push device ID.')


def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def new_key():
    # Rely on the library for standard key generation and serialization.
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid
    vapid = Vapid()
    vapid.generate_keys()
    pub = vapid.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    private = vapid.private_key.private_bytes(serialization.Encoding.DER,
                                             serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption())
    return encode(pub), encode(private)


class ProviderSession(requests.Session):
    """No proxy, redirect, user credentials, or non-public push destination."""
    def __init__(self):
        super().__init__()
        self.trust_env = False

    def post(self, url, **kwargs):
        target = supported_endpoint(url)
        addresses = socket.getaddrinfo(target.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(
                not ipaddress.ip_address(a[4][0]).is_global or ipaddress.ip_address(a[4][0]).is_multicast
                for a in addresses):
            raise ValueError('Push host did not resolve to public addresses.')
        return super().post(url, **{**kwargs, 'allow_redirects': False})


def deliver(subscription, private, payload):
    # Keep provider response bodies, tokens, and exception messages out of logs.
    from pywebpush import WebPushException, webpush
    with ProviderSession() as session:
        try:
            response = webpush(subscription_info=subscription, data=payload, requests_session=session,
                               vapid_private_key=private, vapid_claims={'sub': 'https://itsnoted.github.io'},
                               ttl=3600, timeout=4, verbose=False)
        except WebPushException as error:
            response = error.response
        except (OSError, ValueError, requests.RequestException):
            return None
        if response is None:
            return None
        with response:
            return response.status_code


class CatalogPush:
    def __init__(self, path: Path, send=deliver, make_key=new_key):
        self.path, self.send, self.make_key = path, send, make_key
        self._last = None

    @contextmanager
    def _db(self):
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            state = os.fstat(fd)
            if not stat.S_ISREG(state.st_mode) or state.st_uid != os.getuid() or state.st_mode & 0o077:
                raise OSError('Catalog push state requires private file permissions.')
        finally:
            os.close(fd)
        db = sqlite3.connect(self.path, timeout=5)
        db.execute('PRAGMA secure_delete=ON')
        try:
            db.execute('CREATE TABLE IF NOT EXISTS keys (id INTEGER PRIMARY KEY, public TEXT, private TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, subscription TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS seen (source TEXT PRIMARY KEY)')
            db.execute('CREATE TABLE IF NOT EXISTS catalog (id INTEGER PRIMARY KEY, revision INTEGER NOT NULL)')
            with db:
                db.execute('BEGIN IMMEDIATE')
                yield db
        finally:
            db.close()

    def public_key(self):
        with self._db() as db:
            key = db.execute('SELECT public FROM keys WHERE id=1').fetchone()
            if key is None:
                public, private = self.make_key()
                db.execute('INSERT INTO keys VALUES(1,?,?)', (public, private))
                return public
            return key[0]

    def enabled(self, key):
        check_device(key)
        if not self.path.exists():
            return False
        with self._db() as db:
            return db.execute('SELECT 1 FROM devices WHERE id=?', (key,)).fetchone() is not None

    def disable(self, key):
        check_device(key)
        if self.path.exists():
            with self._db() as db:
                db.execute('DELETE FROM devices WHERE id=?', (key,))
                if not db.execute('SELECT 1 FROM devices LIMIT 1').fetchone():
                    db.execute('DELETE FROM catalog')

    def enable(self, payload, snapshot):
        sub = clean_subscription(payload)
        key = device_id(sub['endpoint'])
        with self._db() as db:
            if not db.execute('SELECT 1 FROM keys WHERE id=1').fetchone():
                raise ValueError('Prepare notifications before enabling them.')
            total = db.execute('SELECT count(*) FROM devices').fetchone()[0]
            if total >= MAX_DEVICES and not db.execute('SELECT 1 FROM devices WHERE id=?', (key,)).fetchone():
                raise ValueError('The device limit has been reached.')
            if not total and snapshot is not None:
                self._record(db, *snapshot)
            db.execute('INSERT OR REPLACE INTO devices VALUES(?,?)', (key, json.dumps(sub)))
        return key

    @staticmethod
    def _record(db, revision, sources):
        db.executemany('INSERT OR IGNORE INTO seen VALUES(?)', ((source,) for source in sources))
        db.execute('INSERT OR REPLACE INTO catalog VALUES(1,?)', (revision,))

    def observe(self, snapshot):
        if snapshot is None or not self.path.exists() or snapshot == self._last:
            return
        revision, sources = snapshot
        with self._db() as db:
            devices = db.execute('SELECT id,subscription FROM devices').fetchall()
            if not devices:
                return
            before = db.execute('SELECT revision FROM catalog WHERE id=1').fetchone()
            if before and revision <= before[0]:
                self._last = snapshot
                return
            seen = {row[0] for row in db.execute('SELECT source FROM seen')}
            # Record before sending so repeated refreshes, processes or restarts
            # cannot produce duplicate notices. Delivery is deliberately best effort.
            self._record(db, revision, sources)
            count = len(set(sources) - seen) if before else 0
            private = db.execute('SELECT private FROM keys WHERE id=1').fetchone()[0]
        self._last = snapshot
        if not count:
            return
        payload = json.dumps({'count': count}, separators=(',', ':'))
        for key, ref in devices:
            # A device can opt out while the earlier subscriptions are processing.
            if self.enabled(key):
                try:
                    status = self.send(json.loads(ref), private, payload)
                    if status in (404, 410):
                        self.disable(key)
                except Exception:
                    # Libraries may include endpoint capabilities in diagnostics.
                    # Keep delivery best effort and never log subscription data.
                    continue
