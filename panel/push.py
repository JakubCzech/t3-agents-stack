"""Opt-in Web Push. Each terminal job and its pending deliveries share a transaction."""
import base64
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit


def endpoint(value):
    if not isinstance(value, str) or not re.fullmatch(r"[!-~]{1,2048}", value):
        raise ValueError("invalid push endpoint")
    url = urlsplit(value)
    if (url.scheme != "https" or not re.fullmatch(
            r"(?:[a-z0-9-]+\.)+push\.apple\.com|fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com",
            url.netloc) or not url.path.startswith("/") or url.fragment or "\\" in value):
        raise ValueError("unsupported push service")
    return value


def subscription(body):
    address = endpoint(body.get("endpoint"))
    keys = body.get("keys")
    if not isinstance(keys, dict):
        raise ValueError("missing keys")
    for name, length in (("auth", 16), ("p256dh", 65)):
        value = keys.get(name)
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,90}", value):
            raise ValueError("invalid key")
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        if len(raw) != length or (name == "p256dh" and raw[0] != 4):
            raise ValueError("invalid key")
    return {"endpoint": address, "keys": {name: keys[name] for name in ("auth", "p256dh")}}


class Push:
    def __init__(self, path, contact):
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from py_vapid import Vapid
        from pywebpush import webpush
        from requests import Session

        if not re.fullmatch(r"mailto:[^\s@]+@[^\s@]+", contact):
            raise ValueError("provide a mailto contact")
        self.vapid = Vapid.from_pem(Path(path).read_bytes())
        if self.vapid.public_key.curve.name != "secp256r1":
            raise ValueError("expected a P-256 VAPID key")
        raw = self.vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        self.public = base64.urlsafe_b64encode(raw).decode().rstrip("=")
        self.contact = contact
        self.send = webpush
        self.session = Session()
        self.session.max_redirects = 0
        self.session.trust_env = False

    def deliver(self, jobs):
        now = int(time.time())
        with jobs.db() as db:
            db.execute("DELETE FROM deliveries WHERE job IN (SELECT id FROM jobs WHERE finished < ?)", (now - 3600,))
            db.execute("DELETE FROM deliveries WHERE job IN (SELECT id FROM notices WHERE created < ?)", (now - 3600,))
            row = db.execute("""SELECT deliveries.job AS job, endpoint, subscription, attempts,
                    COALESCE(jobs.state, notices.state) AS state, notices.percent AS percent
                    FROM deliveries JOIN subscriptions USING(endpoint)
                    LEFT JOIN jobs ON jobs.id=deliveries.job
                    LEFT JOIN notices ON notices.id=deliveries.job
                    WHERE due<=? AND (jobs.id IS NOT NULL OR notices.id IS NOT NULL)
                    ORDER BY due LIMIT 1""", (now,)).fetchone()
        if not row:
            return False
        payload = {"id": row["job"], "state": row["state"]}
        if row["state"] == "disk" and row["percent"] is not None:
            payload["percent"] = row["percent"]
        try:
            self.send(subscription_info=json.loads(row["subscription"]),
                      data=json.dumps(payload),
                      vapid_private_key=self.vapid, vapid_claims={"sub": self.contact},
                      requests_session=self.session, timeout=8, ttl=3600)
            code = 201
        except Exception as exc:
            # Provider errors can contain the endpoint and keys. Never log the exception.
            code = getattr(getattr(exc, "response", None), "status_code", None)
        with jobs.db() as db:
            key = row["job"], row["endpoint"]
            if code in (404, 410):
                db.execute("DELETE FROM subscriptions WHERE endpoint=?", (row["endpoint"],))
            elif code == 201 or row["attempts"] >= 5:
                db.execute("DELETE FROM deliveries WHERE job=? AND endpoint=?", key)
            else:
                db.execute("""UPDATE deliveries SET attempts=attempts+1,due=? WHERE job=? AND endpoint=?""",
                           (now + 30 * 2**row["attempts"], *key))
        return True

    def run(self, jobs, stop):
        while not stop.is_set():
            try:
                if self.deliver(jobs):
                    continue
            except Exception:
                # The worker must survive a failed delivery without logging subscriber data.
                print("Could not process pending Web Push deliveries.", file=sys.stderr, flush=True)
            stop.wait(3)
