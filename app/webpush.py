"""Minimal Web Push (RFC 8291 aes128gcm + RFC 8292 VAPID) using cryptography."""

import base64
import json
import os
import struct
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

X962 = serialization.Encoding.X962
POINT = serialization.PublicFormat.UncompressedPoint


def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _key():
    raw = os.environ.get("VAPID_PRIVATE_KEY", "")
    if not raw:
        return None
    return ec.derive_private_key(int.from_bytes(unb64u(raw), "big"), ec.SECP256R1())


def public_key():
    key = _key()
    return b64u(key.public_key().public_bytes(X962, POINT)) if key else None


def _hkdf(salt, info, ikm, length):
    return HKDF(hashes.SHA256(), length, salt, info).derive(ikm)


def encrypt(sub, payload):
    ua_pub = unb64u(sub["keys"]["p256dh"])
    auth = unb64u(sub["keys"]["auth"])
    local = ec.generate_private_key(ec.SECP256R1())
    as_pub = local.public_key().public_bytes(X962, POINT)
    shared = local.exchange(
        ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    )
    ikm = _hkdf(auth, b"WebPush: info\x00" + ua_pub + as_pub, shared, 32)
    salt = os.urandom(16)
    cek = _hkdf(salt, b"Content-Encoding: aes128gcm\x00", ikm, 16)
    nonce = _hkdf(salt, b"Content-Encoding: nonce\x00", ikm, 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", 4096, len(as_pub)) + as_pub + body


def _vapid(endpoint):
    key = _key()
    url = urlsplit(endpoint)
    claims = {
        "aud": f"{url.scheme}://{url.netloc}",
        "exp": int(time.time()) + 12 * 3600,
        "sub": os.getenv("FOLIO_DASHBOARD_URL") or "https://localhost",
    }
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    body = b64u(json.dumps(claims).encode())
    r, s = decode_dss_signature(
        key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    )
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={public_key()}"


def valid(sub):
    try:
        return (
            urlsplit(sub["endpoint"]).scheme == "https"
            and len(unb64u(sub["keys"]["p256dh"])) == 65
            and len(unb64u(sub["keys"]["auth"])) == 16
        )
    except Exception:
        return False


def send(sub, message):
    """Send one push. Returns False when the subscription is gone (404/410)."""
    if not _key():
        raise ValueError("VAPID_PRIVATE_KEY is not set")
    response = httpx.post(
        sub["endpoint"],
        content=encrypt(sub, json.dumps(message).encode()),
        headers={
            "Authorization": _vapid(sub["endpoint"]),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": "21600",
            "Urgency": "high",
        },
        timeout=30,
    )
    if response.status_code in (404, 410):
        return False
    response.raise_for_status()
    return True
