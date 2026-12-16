import json
import secrets
import time
import tempfile
import unittest
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from requests import Response

import notifications
from app import app, db, init, github_keys, GITHUB_ISSUER
from send_reminders import run_once


class NotificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = patch.dict(app.config, DATABASE=tmp.name + "/test.db", TESTING=True)
        config.start()
        self.addCleanup(config.stop)
        init()
        with app.app_context(), db():
            db().executemany("INSERT INTO users(id,name) VALUES(?,?)", [(1, "Alex"), (2, "Sam")])
            notifications.reset_reminder(db())
        self.clients = {}
        self.subs = {}
        for uid, provider in [(1, "web.push.apple.com"), (2, "fcm.googleapis.com")]:
            client = app.test_client()
            self.clients[uid] = client
            with client.session_transaction() as session:
                session.update(uid=uid, csrf="test")
            key = ec.generate_private_key(ec.SECP256R1()).public_key()
            self.subs[uid] = json.dumps({
                "endpoint": f"https://{provider}/test",
                "keys": {"p256dh": notifications.encode(key.public_bytes(
                    Encoding.X962, PublicFormat.UncompressedPoint)),
                    "auth": notifications.encode(secrets.token_bytes(16))}
            })
            self.assertTrue(self.post(uid, "/push/subscribe", subscription=self.subs[uid]).json["enabled"])

    def post(self, uid, path, **data):
        return self.clients[uid].post(path, data=dict(csrf="test", **data))

    def create(self):
        return self.post(1, "/tasks", title="Groceries", lat=51, lon=-3)

    @patch("notifications.send", return_value=201)
    def test_signed_reminder_job(self, send):
        client = app.test_client()
        path = "/jobs/reminders"
        self.assertEqual(client.post(path).status_code, 404)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        repo = "owner/TaskVI"
        claims = dict(iss=GITHUB_ISSUER, aud="https://localhost" + path,
                      iat=int(time.time()), exp=int(time.time()) + 300,
                      repository=repo, event_name="schedule", ref="refs/heads/main",
                      workflow_ref=repo + "/.github/workflows/reminders.yml@refs/heads/main")

        def check(**changes):
            token = jwt.encode(dict(claims, **changes), key, algorithm="RS256", headers={"kid": "test"})
            return client.post(path, headers={"Authorization": "Bearer " + token}).status_code

        with patch.dict(app.config, REMINDER_REPO=repo), patch.object(github_keys, "get_signing_key") as lookup:
            lookup.return_value.key = key.public_key()
            with app.app_context(), db():
                db().execute("UPDATE push_settings SET next_reminder=1")
            self.assertEqual(self.post(1, path).status_code, 401)
            self.assertEqual(check(aud="other"), 401)
            self.assertEqual(check(exp=1), 401)
            self.assertEqual(check(repository="other/repo"), 403)
            self.assertEqual(check(workflow_ref="other"), 403)
            self.assertEqual(check(event_name="pull_request"), 403)
            self.assertFalse(send.called)
            self.assertEqual(check(), 204)
            self.assertEqual(check(event_name="workflow_dispatch"), 204)
            self.assertEqual(send.call_count, 2)

    @patch("notifications.send", return_value=201)
    def test_recipients_and_reminders(self, send):
        def messages():
            result = [(json.loads(call.args[0]["subscription"])["endpoint"],
                       json.loads(call.args[1])) for call in send.call_args_list]
            send.reset_mock()
            return result

        def due():
            with app.app_context(), db():
                db().execute("UPDATE push_settings SET next_reminder=1")

        due()
        self.create()
        run_once()
        assigned, = messages()
        self.assertIn("googleapis", assigned[0])
        self.assertEqual(assigned[1]["path"], "/#task-1")
        for _ in range(2):
            self.post(2, "/tasks/1", done="1")
        review, = messages()
        self.assertIn("apple.com", review[0])
        self.assertIn("Review", review[1]["body"])
        with app.app_context(), db():
            db().execute("INSERT INTO tasks(title,assignee,deadline,expires,lat,lon) VALUES('Missed',1,1,1,51,-3)")
        for _ in range(2):
            self.post(1, "/tasks/1", done="1")
        confirmed = messages()
        self.assertEqual(len(confirmed), 2)
        for endpoint, message in confirmed:
            self.assertIn("1 done · 0 open · 0 relationship points", message["body"])
            self.assertEqual(message["path"], "/#stats")
        due()
        run_once()
        run_once()
        self.assertEqual([m["path"] for _,m in messages()], ["/#new-task"] * 2)
        self.post(1, "/logout")
        self.post(2, "/push/unsubscribe", subscription=self.subs[2])
        due()
        run_once()
        self.assertEqual(messages(), [])

    @patch("requests.Session.post")
    def test_encrypted_delivery_and_cleanup(self, transport):
        response = Response()
        response.status_code = 201
        transport.return_value = response
        for uid in (1, 2):
            result = self.post(uid, "/push/test", subscription=self.subs[uid])
            self.assertTrue(result.json["sent"])
            kwargs = transport.call_args.kwargs
            self.assertFalse(kwargs["allow_redirects"])
            self.assertIn("vapid", kwargs["headers"]["authorization"])
            self.assertNotIn(b"working", kwargs["data"])
        response.status_code = 410
        response._content = b"Gone"
        self.assertEqual(self.create().status_code, 200)
        self.assertFalse(self.post(2, "/push/status", subscription=self.subs[2]).json["enabled"])
        bad = self.subs[1].replace('web.push.apple.com', 'example.org')
        self.assertEqual(self.post(1, "/push/subscribe", subscription=bad).status_code, 400)

    @patch("notifications.send", side_effect=[503, 201])
    def test_retry(self, send):
        self.assertEqual(self.create().status_code, 200)
        with app.app_context(), db():
            db().execute("UPDATE deliveries SET retry_at=0")
        run_once()
        run_once()
        self.assertEqual(send.call_count, 2)
