"""v276: envelope signing (spec § Envelope integrity).

What is signed is the exact bytes of an ``alerts.v1`` record value; the
signature travels in the ``x-sig`` record header as lowercase hex.

Pinned parameters: the key is HKDF-SHA256 (RFC 5869) with no salt,
``info = b"alerts.v1"`` and a 32-byte output, derived from the UTF-8 bytes of
``ALERT_SIGNING_SECRET``; the signature is HMAC-SHA256 under that key.

The Java dispatcher derives the same key with ``javax.crypto.KDF`` (JEP 510),
so no parameter here changes on one side only. No secret value is ever logged.
"""
import hashlib
import hmac
from collections.abc import Sequence

HKDF_INFO = b"alerts.v1"
SIG_HEADER = "x-sig"
KEY_BYTES = 32
_HASH_LEN = hashlib.sha256().digest_size


def hkdf_sha256(ikm: bytes, *, info: bytes, length: int = KEY_BYTES, salt: bytes = b"") -> bytes:
    """RFC 5869 extract-then-expand with SHA-256. An empty salt is the RFC's
    HashLen zero bytes."""
    if not 0 < length <= 255 * _HASH_LEN:
        raise ValueError(f"HKDF length must be 1..{255 * _HASH_LEN}, got {length}")
    prk = hmac.new(salt or bytes(_HASH_LEN), ikm, hashlib.sha256).digest()
    okm, block, counter = b"", b"", 1
    while len(okm) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        okm += block
        counter += 1
    return okm[:length]


def topic_key(secret: str) -> bytes:
    """The HMAC key for ``alerts.v1``, derived from the master secret."""
    return hkdf_sha256(secret.encode("utf-8"), info=HKDF_INFO, length=KEY_BYTES)


def sign(value: bytes, secret: str) -> str:
    """64 lowercase hex chars of HMAC-SHA256 over ``value``. Refuses an empty secret."""
    if not secret:
        raise ValueError("empty signing secret")
    return hmac.new(topic_key(secret), value, hashlib.sha256).hexdigest()


def verify(value: bytes, signature: str | None, secrets: Sequence[str]) -> bool:
    """True when ``signature`` matches under any non-empty secret (current or
    previous). Compared as bytes in constant time, so a non-ASCII header is a
    plain mismatch."""
    if not signature:
        return False
    given = signature.encode("utf-8")
    return any(hmac.compare_digest(sign(value, secret).encode("ascii"), given)
               for secret in secrets if secret)
