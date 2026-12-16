"""Persistent Web Push subscriptions, delivery queue and inactivity reminders."""
import base64
import json
import logging
import os
import secrets
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pywebpush import webpush, WebPushException
import requests

log = logging.getLogger(__name__)
DAY = 86400


def encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def init_push(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS push_settings (
          id INTEGER PRIMARY KEY CHECK(id=1), private_key TEXT NOT NULL,
          public_key TEXT NOT NULL, next_reminder INTEGER);
        CREATE TABLE IF NOT EXISTS devices (
          id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL,
          endpoint TEXT NOT NULL UNIQUE, subscription TEXT NOT NULL, subject TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS deliveries (
          id INTEGER PRIMARY KEY AUTOINCREMENT, device INTEGER REFERENCES devices(id) ON DELETE CASCADE,
          payload TEXT NOT NULL, topic TEXT NOT NULL, retry_at INTEGER NOT NULL, expires INTEGER NOT NULL);
    """)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM push_settings").fetchone():
            key = ec.generate_private_key(ec.SECP256R1())
            private = key.private_numbers().private_value.to_bytes(32, "big")
            public = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
            conn.execute("INSERT INTO push_settings VALUES(1,?,?,NULL)", (encode(private), encode(public)))
        if conn.execute("SELECT count(*) FROM users").fetchone()[0] == 2:
            if conn.execute("SELECT next_reminder FROM push_settings").fetchone()[0] is None:
                reset_reminder(conn)


def reset_reminder(conn):
    due = int(time.time()) + 2 * DAY + secrets.randbelow(2 * DAY + 1)
    conn.execute("UPDATE push_settings SET next_reminder=?", (due,))
    conn.execute("DELETE FROM deliveries WHERE topic='reminder'")


def validate_subscription(data):
    endpoint = data["endpoint"]
    url = urlsplit(endpoint)
    # Only browser push providers may receive outbound requests.
    if (url.scheme != 'https' or url.netloc not in ('web.push.apple.com', 'fcm.googleapis.com')
            or not url.path.strip('/') or len(endpoint) > 2048):
        raise ValueError("Unsupported push service")
    keys = data["keys"]
    public = base64.urlsafe_b64decode(keys["p256dh"] + "==")
    auth = base64.urlsafe_b64decode(keys["auth"] + "==")
    if len(auth) != 16 or len(public) != 65:
        raise ValueError("Invalid subscription")
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
    return {"endpoint": endpoint, "keys": {"p256dh": encode(public), "auth": encode(auth)}}


def enqueue(conn, recipients, title, body, path, topic):
    now = int(time.time())
    payload = json.dumps(dict(title=title, body=body, path=path, tag=topic), ensure_ascii=False)
    conn.execute("DELETE FROM deliveries WHERE topic=?", (topic,))
    for uid in recipients:
        conn.execute("""
            INSERT INTO deliveries(device,payload,topic,retry_at,expires)
            SELECT id,?,?,?,? FROM devices WHERE uid=?
        """, (payload, topic, now, now + DAY, uid))


def schedule_reminders(conn):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        due = conn.execute("SELECT next_reminder FROM push_settings").fetchone()[0]
        if due is not None and due <= time.time():
            reset_reminder(conn)
            enqueue(conn, (1, 2), "Time for a new task?",
                    "Set a task for your partner and earn a relationship point together.",
                    "/#new-task", "reminder")


class PushSession(requests.Session):
    def post(self, url, **kwargs):
        return super().post(url, allow_redirects=False, **kwargs)


def send(device, payload, private_key, ttl):
    """Return the HTTP status without logging a subscription URL or payload."""
    try:
        with PushSession() as client:
            response = webpush(
                subscription_info=json.loads(device["subscription"]), data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": os.environ.get("TASKVI_VAPID_SUBJECT") or device["subject"]},
                ttl=ttl, timeout=5, requests_session=client)
            return response.status_code
    except WebPushException as error:
        status = error.response.status_code if error.response is not None else 0
    except Exception as error:
        log.warning("Push delivery failed (%s)", type(error).__name__)
        return 0
    log.warning("Push service returned status %s", status)
    return status


def deliver(conn):
    # Claim each delivery before network I/O so concurrent workers cannot both send it.
    private = conn.execute("SELECT private_key FROM push_settings").fetchone()[0]
    while True:
        now = int(time.time())
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM deliveries WHERE expires<=?", (now,))
            entry = conn.execute("""
                SELECT d.*, devices.subscription, devices.subject FROM deliveries d
                JOIN devices ON devices.id=d.device WHERE retry_at<=? ORDER BY d.id LIMIT 1
            """, (now,)).fetchone()
            if not entry:
                return
            conn.execute("UPDATE deliveries SET retry_at=? WHERE id=?", (now + 300, entry["id"]))
        status = send(entry, entry["payload"], private, entry["expires"] - now)
        with conn:
            if status in (404, 410):
                conn.execute("DELETE FROM devices WHERE id=?", (entry["device"],))
            elif 200 <= status < 300 or status in (400, 413):
                conn.execute("DELETE FROM deliveries WHERE id=?", (entry["id"],))
