import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import requests
import catalog_push as push


def device(tag, host='fcm.googleapis.com', path='/fcm/send/'):
    return {'endpoint': 'https://' + host + path + tag, 'keys': {
        'auth': push.encode(b'a' * 16), 'p256dh': push.encode(b'\x04' + b'a' * 64),
    }}


class CatalogPushTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / 'push.sqlite3'
        self.send = Mock(return_value=201)
        self.push = push.CatalogPush(self.file, self.send, lambda: ('public', 'private'))

    def test_off_then_quiet_baseline_grouping_and_restart(self):
        self.push.observe((1, ('a',)))
        self.assertFalse(self.file.exists())
        self.assertEqual(self.push.public_key(), 'public')
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        d1, d2 = (device('a'), device('b'))
        self.push.enable(d1, (1, ('a',)))
        self.push.enable(d2, (1, ('a',)))
        self.push.observe((1, ('a',)))
        self.push.observe((2, ('a',)))  # Issue/metadata update only.
        self.send.assert_not_called()
        self.push.observe((3, ('a', 'b', 'c')))
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual([json.loads(call.args[2]) for call in self.send.call_args_list], [{'count':2}]*2)
        restored = push.CatalogPush(self.file, self.send)
        restored.observe((3, ('a', 'b', 'c')))
        restored.observe((4, ('a', 'b')))
        restored.observe((5, ('a', 'b', 'c')))
        self.assertEqual(self.send.call_count, 2)
        restored.observe((6, ('a', 'b', 'c', 'd')))
        self.assertEqual(self.send.call_count, 4)

    def test_disable_only_one_device_and_expiry(self):
        self.push.public_key()
        a = self.push.enable(device('a'), (1, ('a',)))
        b = self.push.enable(device('b'), (1, ('a',)))
        self.assertTrue(self.push.enabled(a))
        self.assertTrue(self.push.enabled(b))
        self.push.disable(a)
        self.send.return_value = 410
        self.push.observe((2, ('a', 'b')))
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[0], device('b'))
        self.assertFalse(self.push.enabled(a))
        self.assertFalse(self.push.enabled(b))
        self.push.enable(device('a'), (3, ('a', 'b', 'c')))
        self.push.observe((3, ('a', 'b', 'c')))
        self.assertEqual(self.send.call_count, 1)

    def test_first_valid_feed_after_signup_is_a_baseline(self):
        self.push.public_key()
        self.push.enable(device('a'), None)
        self.push.observe(None)
        self.push.observe((1, ('a','b')))
        self.send.assert_not_called()
        self.push.observe((2, ('a','b','c')))
        self.send.assert_called_once()

    def test_only_known_exact_public_https_providers(self):
        for provider, path in (
                ('updates.push.services.mozilla.com', '/wpush/v2/'),
                ('web.push.apple.com', '/')):
            self.assertEqual(push.clean_subscription(device('abc', provider, path))['endpoint'],
                             'https://' + provider + path + 'abc')
        for endpoint in (
                'http://fcm.googleapis.com/fcm/send/abc',
                'https://fcm.googleapis.com:443/fcm/send/abc',
                'https://fcm.googleapis.com.evil.example/fcm/send/abc',
                'https://fcm.googleapis.com@169.254.169.254/fcm/send/abc',
                'https://fcm.googleapis.com/fcm/send/%2fabc',
                'https://fcm.googleapis.com/fcm/send/abc?redirect=evil',
                'https://web.push.apple.com/../../abc',
                'https://127.0.0.1/push/v1/abc',
                'https://[::1]/push/v1/abc'):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                push.clean_subscription(device('abc') | {'endpoint':endpoint})
        with self.assertRaises(ValueError):
            push.clean_subscription(device('abc') | {'keys':{'auth':'dGVzdA','p256dh':'dGVzdA'}})

    def test_transport_disallows_internal_dns_and_redirects(self):
        def addr(ip):
            return [(None, None, None, '', (ip, 443))]
        with push.ProviderSession() as session, patch.object(requests.Session, 'post') as send:
            self.assertFalse(session.trust_env)
            endpoint = device('abc')['endpoint']
            for ip in ('127.0.0.1', '169.254.169.254', '10.1.2.3', '224.0.0.1'):
                with patch.object(push.socket, 'getaddrinfo', return_value=addr(ip)), self.assertRaises(ValueError):
                    session.post(endpoint)
            send.assert_not_called()
            with patch.object(push.socket, 'getaddrinfo', return_value=addr('8.8.8.8')):
                session.post(endpoint, allow_redirects=True)
            send.assert_called_once_with(endpoint, allow_redirects=False)

    def test_public_key_is_stable_and_private_not_returned(self):
        key = self.push.public_key()
        self.assertEqual(push.CatalogPush(self.file).public_key(), key)
        os.chmod(self.file, 0o644)
        with self.assertRaises(OSError):
            self.push.public_key()

    def test_standard_web_push_encodes_payload_through_restricted_session(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        public, private = push.new_key()
        self.assertTrue(push.b64_key(public, 65))
        receiver = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        subscription = device('fixture')
        subscription['keys']['p256dh'] = push.encode(receiver)
        response = requests.Response()
        response.status_code = 201
        response._content = b''
        response._content_consumed = True
        addresses = [(None, None, None, '', ('8.8.8.8', 443))]
        with patch.object(push.socket, 'getaddrinfo', return_value=addresses), \
                patch.object(requests.Session, 'post', return_value=response) as send:
            self.assertEqual(push.deliver(subscription, private, '{"count":1}'), 201)
        args, kwargs = send.call_args
        self.assertEqual(args, (subscription['endpoint'],))
        self.assertIs(kwargs['allow_redirects'], False)
        self.assertNotIn(b'{"count":1}', kwargs['data'])
        self.assertEqual(kwargs['headers']['content-encoding'], 'aes128gcm')
