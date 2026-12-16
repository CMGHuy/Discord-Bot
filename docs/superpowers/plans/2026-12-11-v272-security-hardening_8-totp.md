# v272 — Security hardening, part 8: TOTP core, the TOTP limiter, enrolment and recovery codes

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md) (Part C — C2; Decisions 6, 7; Testing)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks: V272-28 (RFC 6238 TOTP, Fernet, QR and the two exact pins), V272-29 (a second `LoginLimiter` keyed on IP **and** account), V272-30 (the `admin_totp` repository, the `two_factor` service and recovery codes), V272-30b (the enrolment routes under System → Security; split from V272-30 at write time for the 20 KB cap). The two-step login, regenerate/disable and the reset and key-rotation scripts are part 8b (V272-31, V272-32).

Order: V272-28 and V272-29 are disjoint and may run in parallel; V272-30 needs V272-28 and V272-26b; V272-30b needs V272-30. V272-30 and V272-30b reach the database: run `/replicate-prod-db` first in the session.

**What this part does not do.** Nobody signs in with a code yet: `POST /api/v1/session` is untouched until V272-31, so enrolling here changes nothing about sign-in. No security event is recorded here (V272-38 wires every call site). The SPA screen is V272-40.

# Phase 8 — TOTP

### Task V272-28: TOTP core, Fernet, QR and the two pins

**Model:** sonnet — a small pure module against published RFC vectors plus two exact dependency pins; the replay rule and the "no usable key" contract are what to review.

**Files:**
- Create: `swingbot/admin/totp.py`
- Modify: `requirements.txt` (two exact pins in a new commented block, after `PyYAML==6.0.3`)
- Create: `tests/admin_security/test_totp.py`

**Interfaces:**
- Consumes: nothing from earlier tasks (the `admin-security` suite and its `tests/admin_security/` package exist from V272-1). `Dockerfile` needs no edit: it runs `uv pip install --system -r requirements.txt` (`Dockerfile:91-96`), and CI installs the same file.
- Produces (all consumed by V272-30, V272-31, V272-32):
  - `totp.STEP_S = 30`, `totp.DIGITS = 6`, `totp.SECRET_BYTES = 20`, `totp.ISSUER = "bomeo-capital"`
  - `totp.code_at(secret: bytes, step: int, digits: int = 6) -> str` — RFC 4226 HOTP over HMAC-SHA1 at counter `step`, zero-padded.
  - `totp.verify_totp(secret: bytes, code: str, last_step: int | None, now: float | None = None) -> int | None` — the matched step, or `None`. Accepts the steps `now//30 - 1`, `now//30`, `now//30 + 1`; refuses any step `<= last_step` (replay); a code is 6 ASCII digits after removing whitespace, anything else is `None` without computing an HMAC.
  - `totp.new_secret() -> bytes` (20 random bytes), `totp.b32(secret: bytes) -> str` (base32, no `=` padding)
  - `totp.provisioning_uri(secret: bytes, account: str, issuer: str = "bomeo-capital") -> str` — `otpauth://totp/<issuer>:<account>?secret=…&issuer=…&algorithm=SHA1&digits=6&period=30`, label and values percent-quoted.
  - `totp.qr_svg_data_uri(uri: str) -> str` — `segno`, error level M, an SVG `data:image/svg+xml` URI (V272-4's CSP allows `img-src data:`).
  - `totp.encrypt_secret(secret: bytes, key: str) -> str`, `totp.decrypt_secret(token: str, key: str) -> bytes` — Fernet keyed by `key` alone.
  - `totp.TotpKeyMissing(Exception)` — raised by both Fernet helpers whenever there is **no usable key**: the key is empty, is not a Fernet key, or does not decrypt this token. Callers treat all three the same (V272-31: admin login 503, never password-only).

**Why one exception for three causes:** a wrong `ADMIN_TOTP_KEY` after a botched rotation and a missing one leave the admin in the same place — the stored secret cannot be read — and the spec's rule for that place is one answer (503). A distinct "wrong key" error would invite a caller to fall back to password-only.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_totp.py`:

```python
"""V272-28 (spec C2): RFC 6238 TOTP on stdlib hmac, Fernet storage of the
secret, the enrolment QR, and the two exact dependency pins."""
import base64
import pathlib
import re
import urllib.parse

import pytest
from cryptography.fernet import Fernet

from swingbot.admin import totp

ROOT = pathlib.Path(__file__).resolve().parents[2]
RFC_SECRET = b"12345678901234567890"   # RFC 6238 Appendix B, SHA1
RFC_VECTORS = [(59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
               (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130")]
NOW = 1111111111.0                       # RFC vector time, step 37037037
STEP = 37037037


@pytest.mark.parametrize("unix_time, expected", RFC_VECTORS)
def test_the_rfc_6238_sha1_vectors(unix_time, expected):
    assert totp.code_at(RFC_SECRET, unix_time // totp.STEP_S, digits=8) == expected


def test_six_digits_keep_leading_zeros():
    assert totp.code_at(RFC_SECRET, 1) == "287082"
    assert totp.code_at(RFC_SECRET, 1111111109 // 30) == "081804"


def test_constants():
    assert (totp.STEP_S, totp.DIGITS, totp.SECRET_BYTES, totp.ISSUER) == (30, 6, 20, "bomeo-capital")


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_one_step_either_side_is_accepted(offset):
    code = totp.code_at(RFC_SECRET, STEP + offset)
    assert totp.verify_totp(RFC_SECRET, code, None, now=NOW) == STEP + offset


@pytest.mark.parametrize("offset", [-2, 2, 3])
def test_two_steps_away_is_refused(offset):
    code = totp.code_at(RFC_SECRET, STEP + offset)
    assert totp.verify_totp(RFC_SECRET, code, None, now=NOW) is None


def test_a_step_at_or_below_the_last_used_one_is_a_replay():
    code = totp.code_at(RFC_SECRET, STEP)
    assert totp.verify_totp(RFC_SECRET, code, STEP, now=NOW) is None
    assert totp.verify_totp(RFC_SECRET, code, STEP + 1, now=NOW) is None
    assert totp.verify_totp(RFC_SECRET, code, STEP - 1, now=NOW) == STEP
    later = totp.code_at(RFC_SECRET, STEP + 1)
    assert totp.verify_totp(RFC_SECRET, later, STEP, now=NOW) == STEP + 1


def test_whitespace_inside_a_code_is_ignored():
    assert totp.verify_totp(RFC_SECRET, " 287 082\n", None, now=59.0) == 1


@pytest.mark.parametrize("code", ["", "28708", "2870822", "abcdef", "28708a",
                                  "\uff12\uff18\uff17\uff10\uff18\uff12", "-28708", None, 287082])
def test_a_malformed_code_is_refused_without_an_hmac(code, monkeypatch):
    monkeypatch.setattr(totp, "code_at", lambda *_a, **_k: pytest.fail("HMAC computed"))
    assert totp.verify_totp(RFC_SECRET, code, None, now=59.0) is None


def test_now_defaults_to_the_wall_clock(monkeypatch):
    monkeypatch.setattr(totp.time, "time", lambda: 1111111111.0)
    assert totp.verify_totp(RFC_SECRET, "050471", None) == 1111111111 // 30


def test_new_secret_is_twenty_fresh_bytes():
    first, second = totp.new_secret(), totp.new_secret()
    assert len(first) == 20 and first != second


def test_b32_has_no_padding_and_round_trips():
    text = totp.b32(RFC_SECRET)
    assert text == "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert "=" not in totp.b32(b"\x00" * 21)
    assert base64.b32decode(text) == RFC_SECRET


def test_provisioning_uri():
    uri = totp.provisioning_uri(RFC_SECRET, "admin")
    assert uri.startswith("otpauth://totp/bomeo-capital:admin?")
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(uri).query)
    assert query == {"secret": ["GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"], "issuer": ["bomeo-capital"],
                     "algorithm": ["SHA1"], "digits": ["6"], "period": ["30"]}


def test_provisioning_uri_quotes_the_label():
    uri = totp.provisioning_uri(RFC_SECRET, "a b&c", issuer="x:y")
    assert uri.startswith("otpauth://totp/x%3Ay:a%20b%26c?")
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(uri).query)["issuer"] == ["x:y"]


def test_the_qr_is_an_svg_data_uri():
    data_uri = totp.qr_svg_data_uri(totp.provisioning_uri(RFC_SECRET, "admin"))
    assert data_uri.startswith("data:image/svg+xml")
    svg = urllib.parse.unquote(data_uri.split(",", 1)[1])
    assert "<svg" in svg and "<script" not in svg


def test_fernet_round_trip_hides_the_secret():
    key = Fernet.generate_key().decode()
    token = totp.encrypt_secret(RFC_SECRET, key)
    assert isinstance(token, str) and totp.b32(RFC_SECRET) not in token
    assert totp.decrypt_secret(token, key) == RFC_SECRET


@pytest.mark.parametrize("key", ["", "   ", "not-a-fernet-key"])
def test_no_usable_key_to_encrypt(key):
    with pytest.raises(totp.TotpKeyMissing):
        totp.encrypt_secret(RFC_SECRET, key)


def test_no_usable_key_to_decrypt():
    token = totp.encrypt_secret(RFC_SECRET, Fernet.generate_key().decode())
    other = Fernet.generate_key().decode()
    for key in ("", "not-a-fernet-key", other):
        with pytest.raises(totp.TotpKeyMissing):
            totp.decrypt_secret(token, key)
    with pytest.raises(totp.TotpKeyMissing):
        totp.decrypt_secret("garbage", other)


def test_both_libraries_import_and_are_pinned_exactly():
    import cryptography
    import segno
    assert cryptography.__version__ and segno.__version__
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    for name in ("segno", "cryptography"):
        pins = [line for line in lines if line.split("==")[0].strip() == name]
        assert len(pins) == 1 and re.fullmatch(rf"{name}==\d+(\.\d+)+", pins[0].strip()), pins
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp.py`
Expected: FAIL at collection — `ImportError: cannot import name 'totp' from 'swingbot.admin'`.

- [ ] **Step 3: Pin the two libraries**

Check the current releases first: `python -m pip index versions segno` and `python -m pip index versions cryptography`. On 2026-12-16 they were `segno 1.6.6` and `cryptography 51.0.1`; pin whatever is newest **on the day** (cryptography must have a manylinux wheel for the image's Python — every release since 3.x has). Append to `requirements.txt`, after the `PyYAML==6.0.3` line:

- The block to append (shown indented so its `#` lines are not read as plan headings; append it unindented, after one blank line):

  ```text
  # v272 C2: admin two-factor sign-in (swingbot/admin/totp.py). TOTP itself is
  # stdlib hmac (RFC 6238); segno renders the enrolment QR as an SVG data URI
  # server-side, cryptography's Fernet encrypts the stored secret under
  # ADMIN_TOTP_KEY. Both pinned exactly: pure-Python / manylinux wheels, no
  # build tools in the image.
  segno==1.6.6
  cryptography==51.0.1
  ```

Then: `python -m pip install -r requirements.txt` and `python -m pip check`.
Expected: both install; `pip check` prints `No broken requirements found.` If it names a package that caps `cryptography` lower, pin the newest release that package allows and say so in the commit message — never leave the pin loose.

- [ ] **Step 4: Write `swingbot/admin/totp.py`**

```python
"""v272 C2: time-based one-time codes for the admin (RFC 6238), and the two
helpers that store the TOTP secret encrypted.

Pure and stateless: no Flask, no database, nothing from swingbot.admin, so the
reset and key-rotation scripts (V272-32) import it without the app. The
secret is 20 random bytes (RFC 4226's recommended length), shown to the
admin once as base32 and as a QR code, stored only as a Fernet token keyed by
ADMIN_TOTP_KEY -- independent of the Flask session secret, so either rotates
alone (spec Decision 7).

verify_totp accepts one 30 s step either side of now and refuses any step at
or below the last one used, so a code read over a shoulder cannot be replayed.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
import urllib.parse

import segno
from cryptography.fernet import Fernet, InvalidToken

STEP_S = 30
DIGITS = 6
SECRET_BYTES = 20
ISSUER = "bomeo-capital"
_WINDOW = (-1, 0, 1)
_CODE = re.compile(r"[0-9]{6}")     # ASCII only: str.isdigit() would take fullwidth digits
_SPACE = re.compile(r"\s+")


class TotpKeyMissing(Exception):
    """No usable ADMIN_TOTP_KEY: empty, not a Fernet key, or not the key this
    secret was encrypted with. Every caller answers it the same way."""


def code_at(secret: bytes, step: int, digits: int = DIGITS) -> str:
    """RFC 4226 HOTP (HMAC-SHA1, dynamic truncation) at counter `step`."""
    mac = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


def _normalise(code) -> str | None:
    if not isinstance(code, str):
        return None
    compact = _SPACE.sub("", code)
    return compact if _CODE.fullmatch(compact) else None


def verify_totp(secret: bytes, code: str, last_step: int | None,
                now: float | None = None) -> int | None:
    """The step `code` matches (within one step of now and above `last_step`), else None."""
    wanted = _normalise(code)
    if wanted is None:
        return None
    current = int((time.time() if now is None else now) // STEP_S)
    for step in (current + delta for delta in _WINDOW):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, step), wanted):
            return step
    return None


def new_secret() -> bytes:
    return secrets.token_bytes(SECRET_BYTES)


def b32(secret: bytes) -> str:
    return base64.b32encode(secret).decode("ascii").rstrip("=")


def provisioning_uri(secret: bytes, account: str, issuer: str = ISSUER) -> str:
    label = urllib.parse.quote(issuer, safe="") + ":" + urllib.parse.quote(account, safe="")
    query = urllib.parse.urlencode({"secret": b32(secret), "issuer": issuer, "algorithm": "SHA1",
                                    "digits": DIGITS, "period": STEP_S}, quote_via=urllib.parse.quote)
    return f"otpauth://totp/{label}?{query}"


def qr_svg_data_uri(uri: str) -> str:
    return segno.make(uri, error="m").svg_data_uri(scale=4, border=2)


def _fernet(key: str) -> Fernet:
    if not key or not key.strip():
        raise TotpKeyMissing("ADMIN_TOTP_KEY is not set")
    try:
        return Fernet(key.strip().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise TotpKeyMissing("ADMIN_TOTP_KEY is not a Fernet key") from exc


def encrypt_secret(secret: bytes, key: str) -> str:
    return _fernet(key).encrypt(secret).decode("ascii")


def decrypt_secret(token: str, key: str) -> bytes:
    fernet = _fernet(key)
    try:
        return fernet.decrypt(token.encode("ascii"))
    except (InvalidToken, UnicodeEncodeError) as exc:
        raise TotpKeyMissing("ADMIN_TOTP_KEY does not decrypt the stored secret") from exc
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` (every function here is under 5).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/totp.py requirements.txt tests/admin_security/test_totp.py
git commit -m "feat(v272): RFC 6238 TOTP, Fernet-stored secret and SVG QR, segno and cryptography pinned (V272-28)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-29: Separate TOTP limiter on IP and account

**Model:** sonnet — a second instance of an existing, tested limiter plus one gate function; the point to review is which events touch which keys.

**Files:**
- Modify: `swingbot/admin/login_limiter.py` (module docstring; new block after `attempt()` at the end)
- Modify: `tests/admin/conftest.py` (`_clear_login_limiter`, :156-164)
- Create: `tests/admin_security/test_totp_limiter.py`

**Interfaces:**
- Consumes: `login_limiter.LoginLimiter`, `client_key()`, `Attempt`, `LIMITER`, `attempt_login` (all existing, `swingbot/admin/login_limiter.py`). `tests/admin_security/conftest.py` (V272-1) already re-exports `_clear_login_limiter`, so the reset added here covers both suites with no edit there.
- Produces (consumed by V272-31):
  - `login_limiter.TOTP_LIMITER = LoginLimiter()` (5 failures / 900 s, the module defaults)
  - `login_limiter.totp_keys(account: str) -> tuple[str, str]` → `(f"ip:{client_key()}", f"acct:{account}")`; needs a request context.
  - `login_limiter.attempt_totp(account: str, verify: Callable[[], bool]) -> Attempt` — read `TOTP_LIMITER` at call time; if **either** key is locked return `Attempt(False, <the larger wait>)` without calling `verify`; else call `verify()`: `False` → one failure on **both** keys, `Attempt(False)`; `True` → `succeed` on both keys, `Attempt(True)`. An exception from `verify` (V272-30's `TotpKeyMissing`) propagates and counts nothing.

**The rules (spec C2):** a good password never resets this limiter (`attempt_login` touches only `LIMITER`, and nothing here touches `LIMITER`); only a good code clears both keys; the account key locks the admin out even when an attacker rotates IPs (the `CF-Connecting-IP` header is set by Cloudflare, but five distributed guesses at a 10⁶ space still deserve a lock). That account lock is the price: an attacker who already has the password can keep the real admin's second step locked. They cannot get in, and the recovery path is `reset_admin_totp.py` on the VM (V272-32).

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_totp_limiter.py`:

```python
"""V272-29 (spec C2): the TOTP limiter -- a second LoginLimiter keyed on the
client IP AND the account (5 / 15 min, a lock on either refuses), untouched by
password sign-ins, cleared only by a good code."""
import inspect

import flask
import pytest

from swingbot.admin import login_limiter

APP = flask.Flask(__name__)


def _from(ip):
    return APP.test_request_context("/api/v1/session/totp", headers={"CF-Connecting-IP": ip})


def _totp(ip, ok, account="admin"):
    with _from(ip):
        return login_limiter.attempt_totp(account, lambda: ok)


def _fail(n, ip="203.0.113.9", account="admin"):
    for _ in range(n):
        assert _totp(ip, False, account) == login_limiter.Attempt(False)


def test_the_keys_name_the_ip_and_the_account():
    with _from("203.0.113.9"):
        assert login_limiter.totp_keys("admin") == ("ip:203.0.113.9", "acct:admin")


def test_a_separate_instance_with_the_login_defaults():
    assert login_limiter.TOTP_LIMITER is not login_limiter.LIMITER
    assert isinstance(login_limiter.TOTP_LIMITER, login_limiter.LoginLimiter)


def test_five_failures_from_one_ip_lock_it_without_calling_verify():
    _fail(5, account="admin")
    with _from("203.0.113.9"):
        outcome = login_limiter.attempt_totp("someone-else", lambda: pytest.fail("verified"))
    assert outcome.ok is False and outcome.retry_after > 0


def test_five_failures_on_one_account_lock_it_from_every_ip():
    for i in range(5):
        _fail(1, ip=f"198.51.100.{i}")
    with _from("192.0.2.77"):
        outcome = login_limiter.attempt_totp("admin", lambda: pytest.fail("verified"))
    assert outcome.ok is False and outcome.retry_after > 0


def test_a_good_code_while_locked_is_still_refused():
    _fail(5)
    assert _totp("203.0.113.9", True).ok is False


def test_a_good_code_clears_both_keys():
    _fail(4)
    assert _totp("203.0.113.9", True) == login_limiter.Attempt(True)
    _fail(4)                                   # four more: still under the lock
    assert _totp("203.0.113.9", True).ok is True
    assert len(login_limiter.TOTP_LIMITER) == 0


def test_a_good_password_never_resets_the_totp_limiter():
    _fail(4)
    with _from("203.0.113.9"):
        assert login_limiter.attempt_login("admin", "pw", lambda u, p: {"role": "admin"}).ok
    _fail(1)
    assert _totp("203.0.113.9", True).ok is False


def test_the_two_limiters_do_not_share_failures():
    _fail(5)
    with _from("203.0.113.9"):
        assert login_limiter.attempt_login("admin", "pw", lambda u, p: {"role": "admin"}).ok
    login_limiter.TOTP_LIMITER.reset()
    with _from("203.0.113.9"):
        for _ in range(5):
            login_limiter.attempt_login("admin", "bad", lambda u, p: None)
    assert _totp("203.0.113.9", True).ok is True


def test_retry_after_is_the_longer_of_the_two_waits(monkeypatch):
    now = [1000.0]
    limiter = login_limiter.LoginLimiter(clock=lambda: now[0])
    monkeypatch.setattr(login_limiter, "TOTP_LIMITER", limiter)
    for i in range(5):                          # account key: five failures at t=1000
        _fail(1, ip=f"198.51.100.{i}")
    now[0] = 1600.0
    _fail(4, ip="203.0.113.9", account="other")
    _fail(1, ip="203.0.113.9", account="other")  # this IP: five failures at t=1600
    with _from("203.0.113.9"):
        outcome = login_limiter.attempt_totp("admin", lambda: True)
    assert outcome == login_limiter.Attempt(False, 900)     # IP: 900 s left; account: 300 s


def test_an_exception_from_verify_counts_nothing():
    def broken():
        raise RuntimeError("no key")
    with _from("203.0.113.9"), pytest.raises(RuntimeError):
        login_limiter.attempt_totp("admin", broken)
    assert len(login_limiter.TOTP_LIMITER) == 0


def test_the_admin_conftest_resets_the_totp_limiter_too():
    from tests.admin import conftest
    assert "TOTP_LIMITER.reset()" in inspect.getsource(conftest._clear_login_limiter)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_limiter.py`
Expected: FAIL — `AttributeError: module 'swingbot.admin.login_limiter' has no attribute 'attempt_totp'` (and `TOTP_LIMITER`, `totp_keys`).

- [ ] **Step 3: Implement**

In `swingbot/admin/login_limiter.py`, add to the module docstring after its first paragraph:

```text
v272 C2: a second instance, TOTP_LIMITER, gates the admin's second sign-in
step. It is keyed twice -- on the client address and on the account -- and a
lock on either refuses. A good password never clears it; only a good code
does (attempt_totp).
```

Append at the end of the module:

```python
TOTP_LIMITER = LoginLimiter()


def totp_keys(account: str) -> tuple[str, str]:
    """The two keys one TOTP attempt counts against (needs a request context)."""
    return f"ip:{client_key()}", f"acct:{account}"


def attempt_totp(account: str, verify: Callable[[], bool]) -> Attempt:
    """Gate one second-step code through TOTP_LIMITER (read at call time).

    Either key locked: refused before `verify` runs, retry_after the longer
    wait. A wrong code is one failure on both keys; a good one clears both.
    An exception from `verify` propagates and counts nothing."""
    limiter = TOTP_LIMITER
    keys = totp_keys(account)
    waits = [wait for wait in map(limiter.check, keys) if wait is not None]
    if waits:
        return Attempt(False, max(waits))
    if not verify():
        for key in keys:
            limiter.fail(key)
        return Attempt(False)
    for key in keys:
        limiter.succeed(key)
    return Attempt(True)
```

In `tests/admin/conftest.py`, `_clear_login_limiter` resets both instances before and after (docstring gains "and v272's TOTP_LIMITER"):

```python
    login_limiter.LIMITER.reset()
    login_limiter.TOTP_LIMITER.reset()
    yield
    login_limiter.LIMITER.reset()
    login_limiter.TOTP_LIMITER.reset()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_limiter.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_login_limiter.py` (the password limiter is unchanged)
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` (`attempt_totp` is about 5).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/login_limiter.py tests/admin/conftest.py tests/admin_security/test_totp_limiter.py
git commit -m "feat(v272): separate TOTP limiter keyed on IP and account, cleared only by a good code (V272-29)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-30: TOTP store, enrolment and recovery codes

**Model:** sonnet — a repository of single-statement atomic updates and a small service over V272-28's pure core; the replay claim and the single-use recovery claim are the parts to review.

(Split at write time for the 20 KB task cap: this task builds the repository and the `two_factor` service; V272-30b, directly below, adds the three routes, their access rows and the API tests.)

**Files:**
- Create: `swingbot/core/db/repositories/admin_totp.py`
- Create: `swingbot/admin/two_factor.py`
- Modify: `tests/db/test_unknown_field_round_trip.py` (move `admin_totp` from `NOT_REPOSITORY_BACKED` to `CASES`)
- Create: `tests/db/test_admin_totp_repository.py`
- Create: `tests/admin_security/test_recovery_codes.py`

**Interfaces:**
- Consumes: table `schema.admin_totp` (`account` text PK, `secret_enc` NOT NULL, `enrolled_at` NULL = pending, `last_used_step` bigint, `recovery_hashes` JSONB `[]`; V272-26) and the admin-only `WRITERS` row (V272-26b proves it); `Repository` (`repositories/base.py`); V272-28's `totp.*` and `totp.TotpKeyMissing`; `principals.hash_password`, `principals.verify_password` (`swingbot/admin/principals.py:35,47`).
- Produces:
  - `AdminTotpRepository(account: str = "admin")` (`Repository` over `admin_totp`, key `account`): `.get(key_value: str | None = None, *, conn=None) -> dict | None` (no argument = its own account; the ledger's `.get(*, conn=None)`), `.start_enrolment(secret_enc: str, *, conn=None) -> bool` (insert or replace a **pending** row — secret replaced, `last_used_step` and `recovery_hashes` reset; `False` and nothing written when enrolled), `.confirm(recovery_hashes: list[str], *, conn=None) -> bool` (pending → enrolled: `enrolled_at = now()`), `.claim_step(step: int, *, conn=None) -> bool` (atomic `last_used_step IS NULL OR last_used_step < step`), `.use_recovery(index: int, *, conn=None) -> bool` (atomic: that slot still a string → JSON `null`; enrolled rows only), `.replace_recovery(hashes: list[str], *, conn=None) -> bool` (enrolled rows only), `.disable(*, conn=None) -> bool` (deletes the row); `admin_totp_repo() -> AdminTotpRepository` (singleton, account `"admin"`). (`-> bool` added to the ledger's signatures.)
  - `two_factor`: `ACCOUNT = "admin"`, `RECOVERY_COUNT = 10`, `RECOVERY_ALPHABET`, `AlreadyEnrolled(Exception)`, `enrolled() -> bool`, `pending() -> bool`, `key_available() -> bool`, `begin_enrolment() -> dict` (`qr_svg`, `secret_b32`), `confirm_enrolment(code: str) -> list[str] | None`, `check_code(code: str) -> bool`, `check_recovery_code(code: str) -> bool`, `new_recovery_codes() -> tuple[list[str], list[str]]`, `status() -> dict` — behaviour in Step 4; `TotpKeyMissing` propagates from every function that needs the key.

**Key and format rules.** `ADMIN_TOTP_KEY` is read from `os.environ` at call time, as `admin_password` does (part 7 explains why). A recovery code is 10 characters from `RECOVERY_ALPHABET` (no `i l o 0 1`; about 49 bits), shown as `xxxxx-xxxxx`; input is lower-cased with `-` and whitespace removed, and anything not 10 alphabet characters is refused without a hash check. Stored as `principals.hash_password(<compact code>)` (scrypt in production); a used slot becomes JSON `null`. The confirming code's step is claimed too, so the code typed at enrolment cannot be replayed at sign-in.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_admin_totp_repository.py`:

```python
"""V272-30: AdminTotpRepository on the test database -- every write is one
atomic statement guarded by the row's state."""
from swingbot.core.db.repositories.admin_totp import AdminTotpRepository, admin_totp_repo


def _enrolled(conn, hashes=("h0", "h1")):
    repo = AdminTotpRepository()
    assert repo.start_enrolment("tok-1", conn=conn)
    assert repo.confirm(list(hashes), conn=conn)
    return repo


def test_no_row_is_a_normal_state(db_conn):
    repo = AdminTotpRepository()
    assert repo.get(conn=db_conn) is None
    assert repo.claim_step(5, conn=db_conn) is False
    assert repo.use_recovery(0, conn=db_conn) is False
    assert repo.replace_recovery(["x"], conn=db_conn) is False
    assert repo.disable(conn=db_conn) is False


def test_start_enrolment_writes_a_pending_row(db_conn):
    repo = AdminTotpRepository()
    assert repo.start_enrolment("tok-1", conn=db_conn) is True
    row = repo.get(conn=db_conn)
    assert (row["account"], row["secret_enc"], row["enrolled_at"], row["last_used_step"],
            row["recovery_hashes"]) == ("admin", "tok-1", None, None, [])


def test_a_second_start_replaces_a_pending_secret_and_its_step(db_conn):
    repo = AdminTotpRepository()
    repo.start_enrolment("tok-1", conn=db_conn)
    assert repo.claim_step(7, conn=db_conn)
    assert repo.start_enrolment("tok-2", conn=db_conn) is True
    row = repo.get(conn=db_conn)
    assert (row["secret_enc"], row["last_used_step"]) == ("tok-2", None)


def test_confirm_enrols_once_and_start_then_refuses(db_conn):
    repo = _enrolled(db_conn)
    row = repo.get(conn=db_conn)
    assert row["enrolled_at"] is not None and row["recovery_hashes"] == ["h0", "h1"]
    assert repo.confirm(["other"], conn=db_conn) is False
    assert repo.start_enrolment("tok-9", conn=db_conn) is False
    assert repo.get(conn=db_conn)["secret_enc"] == "tok-1"


def test_claim_step_only_moves_forward(db_conn):
    repo = _enrolled(db_conn)
    assert repo.claim_step(5, conn=db_conn) is True
    assert repo.claim_step(5, conn=db_conn) is False
    assert repo.claim_step(4, conn=db_conn) is False
    assert repo.claim_step(6, conn=db_conn) is True
    assert repo.get(conn=db_conn)["last_used_step"] == 6


def test_a_recovery_slot_is_used_once(db_conn):
    repo = _enrolled(db_conn)
    assert repo.use_recovery(1, conn=db_conn) is True
    assert repo.get(conn=db_conn)["recovery_hashes"] == ["h0", None]
    assert repo.use_recovery(1, conn=db_conn) is False
    assert [repo.use_recovery(i, conn=db_conn) for i in (2, -1)] == [False, False]


def test_recovery_needs_an_enrolled_row(db_conn):
    repo = AdminTotpRepository()
    repo.start_enrolment("tok-1", conn=db_conn)
    assert repo.use_recovery(0, conn=db_conn) is False
    assert repo.replace_recovery(["x"], conn=db_conn) is False


def test_replace_recovery_and_disable(db_conn):
    repo = _enrolled(db_conn)
    assert repo.replace_recovery(["n0", "n1", "n2"], conn=db_conn) is True
    assert repo.get(conn=db_conn)["recovery_hashes"] == ["n0", "n1", "n2"]
    assert repo.disable(conn=db_conn) is True
    assert repo.get(conn=db_conn) is None


def test_accounts_are_separate_rows(db_conn):
    _enrolled(db_conn)
    other = AdminTotpRepository("other")
    assert other.get(conn=db_conn) is None
    assert other.get("admin", conn=db_conn)["secret_enc"] == "tok-1"


def test_the_singleton_is_the_admin_account():
    assert admin_totp_repo() is admin_totp_repo()
    assert admin_totp_repo().account == "admin"
```

Create `tests/admin_security/test_recovery_codes.py`:

```python
"""V272-30 (spec C2): the two_factor service -- enrolment, the TOTP check and
the ten single-use recovery codes. Rows land in the test database through
tests/conftest.py's lazy store engine (truncated after each test): run
/replicate-prod-db first."""
import base64
import re
import time

import pytest
from cryptography.fernet import Fernet
from werkzeug.security import check_password_hash

from swingbot.admin import totp, two_factor
from swingbot.core.db.repositories.admin_totp import admin_totp_repo

CODE_RE = re.compile(r"[a-hj-km-np-z2-9]{5}-[a-hj-km-np-z2-9]{5}")


@pytest.fixture
def totp_key(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ADMIN_TOTP_KEY", key)
    return key


def _secret(secret_b32):
    return base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))


def _now_code(secret, ahead=0):
    return totp.code_at(secret, int(time.time() // totp.STEP_S) + ahead)


@pytest.fixture
def enrolled(totp_key):
    secret = _secret(two_factor.begin_enrolment()["secret_b32"])
    codes = two_factor.confirm_enrolment(_now_code(secret))
    assert codes is not None
    return secret, codes


def test_nothing_enrolled_is_the_normal_start(monkeypatch):
    monkeypatch.delenv("ADMIN_TOTP_KEY", raising=False)
    assert two_factor.status() == {"enrolled": False, "pending": False, "enrolled_at": None,
                                   "recovery_codes_left": 0, "key_available": False}
    assert (two_factor.enrolled(), two_factor.pending()) == (False, False)
    assert two_factor.check_code("123456") is False
    assert two_factor.check_recovery_code("abcde-fghjk") is False
    assert two_factor.confirm_enrolment("123456") is None


def test_new_recovery_codes_are_ten_distinct_hashed_codes():
    codes, hashes = two_factor.new_recovery_codes()
    assert len(codes) == len(set(codes)) == two_factor.RECOVERY_COUNT == 10
    assert all(CODE_RE.fullmatch(code) for code in codes)
    for code, stored in zip(codes, hashes):
        assert code not in stored and check_password_hash(stored, code.replace("-", ""))


def test_begin_without_a_key_writes_nothing(monkeypatch):
    monkeypatch.delenv("ADMIN_TOTP_KEY", raising=False)
    with pytest.raises(totp.TotpKeyMissing):
        two_factor.begin_enrolment()
    assert admin_totp_repo().get() is None


def test_begin_stores_the_secret_encrypted_and_shows_it_once(totp_key):
    shown = two_factor.begin_enrolment()
    assert shown["qr_svg"].startswith("data:image/svg+xml") and len(shown["secret_b32"]) == 32
    row = admin_totp_repo().get()
    assert shown["secret_b32"] not in row["secret_enc"]
    assert totp.decrypt_secret(row["secret_enc"], totp_key) == _secret(shown["secret_b32"])
    assert two_factor.status()["pending"] is True
    assert "secret_b32" not in two_factor.status()


def test_a_wrong_code_leaves_the_enrolment_pending(totp_key):
    secret = _secret(two_factor.begin_enrolment()["secret_b32"])
    assert two_factor.confirm_enrolment(_now_code(secret, ahead=5)) is None
    assert two_factor.confirm_enrolment("not a code") is None
    assert (two_factor.pending(), two_factor.enrolled()) == (True, False)


def test_confirm_enrols_and_returns_the_codes_once(enrolled):
    secret, codes = enrolled
    assert len(codes) == 10 and all(CODE_RE.fullmatch(code) for code in codes)
    status = two_factor.status()
    assert (status["enrolled"], status["pending"], status["recovery_codes_left"]) == (True, False, 10)
    assert status["enrolled_at"] and status["key_available"] is True
    assert two_factor.confirm_enrolment(_now_code(secret, ahead=1)) is None
    with pytest.raises(two_factor.AlreadyEnrolled):
        two_factor.begin_enrolment()


def test_the_confirming_code_cannot_be_replayed_at_sign_in(enrolled):
    secret, _ = enrolled
    assert two_factor.check_code(_now_code(secret)) is False


def test_check_code_claims_its_step(enrolled):
    secret, _ = enrolled
    fresh = _now_code(secret, ahead=1)
    assert two_factor.check_code(fresh) is True
    assert two_factor.check_code(fresh) is False


def test_a_recovery_code_works_once_in_any_case_and_spacing(enrolled):
    _, codes = enrolled
    assert two_factor.check_recovery_code(codes[3].upper().replace("-", " ")) is True
    assert two_factor.check_recovery_code(codes[3]) is False
    assert two_factor.check_recovery_code(codes[4]) is True
    assert two_factor.status()["recovery_codes_left"] == 8


@pytest.mark.parametrize("code", ["", "abcde", "abcde-fghjk-x", "abcd1-fghjk", None, 12345])
def test_a_malformed_recovery_code_is_refused_without_a_hash_check(enrolled, code, monkeypatch):
    monkeypatch.setattr(two_factor.principals, "verify_password",
                        lambda *_a: pytest.fail("hash checked"))
    assert two_factor.check_recovery_code(code) is False


def test_an_unknown_recovery_code_is_refused(enrolled):
    assert two_factor.check_recovery_code("abcde-fghjk") is False
    assert two_factor.status()["recovery_codes_left"] == 10


def test_no_usable_key_raises_and_key_available_says_so(enrolled, monkeypatch):
    secret, _ = enrolled
    monkeypatch.setenv("ADMIN_TOTP_KEY", Fernet.generate_key().decode())
    assert two_factor.key_available() is False
    with pytest.raises(totp.TotpKeyMissing):
        two_factor.check_code(_now_code(secret, ahead=1))
    monkeypatch.setenv("ADMIN_TOTP_KEY", "")
    assert two_factor.key_available() is False
    with pytest.raises(totp.TotpKeyMissing):
        two_factor.check_code(_now_code(secret, ahead=1))


def test_key_available_before_enrolment_checks_the_key_itself(monkeypatch):
    monkeypatch.setenv("ADMIN_TOTP_KEY", "not-a-fernet-key")
    assert two_factor.key_available() is False
    monkeypatch.setenv("ADMIN_TOTP_KEY", Fernet.generate_key().decode())
    assert two_factor.key_available() is True
```

In `tests/db/test_unknown_field_round_trip.py`: delete the `"admin_totp": ...` entry from `NOT_REPOSITORY_BACKED` (added by V272-26), import `from swingbot.core.db.repositories.admin_totp import AdminTotpRepository`, and add to `CASES` (the base `upsert`/`list_all` round-trip `doc`):

```python
    "admin_totp": (AdminTotpRepository, {"account": "admin", "secret_enc": "tok-probe"}),
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (all three files reach the database).
Run: `python scripts/dev/testrun.py file tests/db/test_admin_totp_repository.py`
Expected: FAIL at import — no module `swingbot.core.db.repositories.admin_totp`.
Run: `python scripts/dev/testrun.py file tests/admin_security/test_recovery_codes.py`
Expected: FAIL at import — `cannot import name 'two_factor'`.

- [ ] **Step 3: Write the repository**

Create `swingbot/core/db/repositories/admin_totp.py`. Module docstring: one row per account (only `admin` today); every state change is **one** `UPDATE`/upsert whose `WHERE` carries the guard, so two racing requests cannot both claim one step or one code; an absent row is the normal "2FA off" state.

```python
class AdminTotpRepository(Repository):
    def __init__(self, account: str = "admin"):
        super().__init__(admin_totp, key="account")
        self.account = account

    def get(self, key_value: str | None = None, *, conn=None) -> dict | None:
        return super().get(self.account if key_value is None else key_value, conn=conn)
```

Each method then follows from its Interfaces line; the guards, in SQLAlchemy Core on `self.table` (`t`), with `updated_at = sa.func.now()` on every write:
- `start_enrolment`: `pg_insert(t).values(account, secret_enc, recovery_hashes=[], doc={})` + `.on_conflict_do_update(index_elements=[t.c.account], set_={secret_enc: excluded, enrolled_at: None, last_used_step: None, recovery_hashes: [], updated_at}, where=t.c.enrolled_at.is_(None))`; `rowcount == 1`.
- `confirm`: `UPDATE … SET enrolled_at = now(), recovery_hashes = :hashes WHERE account = :a AND enrolled_at IS NULL`.
- `claim_step`: `UPDATE … SET last_used_step = :step WHERE account = :a AND (last_used_step IS NULL OR last_used_step < :step)`.
- `use_recovery`: return `False` for `index < 0` before any SQL; else
  `sa.text("UPDATE admin_totp SET recovery_hashes = jsonb_set(recovery_hashes, ARRAY[CAST(:i AS text)], CAST('null' AS jsonb)), updated_at = now() WHERE account = :a AND enrolled_at IS NOT NULL AND jsonb_typeof(recovery_hashes -> CAST(:i AS integer)) = 'string'")`.
- `replace_recovery`: `UPDATE … SET recovery_hashes = :hashes WHERE account = :a AND enrolled_at IS NOT NULL`.
- `disable`: `self.delete(self.account, conn=conn)`.

Each returns `result.rowcount == 1` (inside `with self._tx(conn) as connection:`). Add the `admin_totp_repo()` singleton exactly as `security_events_repo()` (V272-27).

- [ ] **Step 4: Write the service**

Create `swingbot/admin/two_factor.py`. Module docstring: v272 C2, the `.env` admin only (Decision 6); imports only `totp` and `principals` from `swingbot.admin` (neither imports the app), so the reloading suite and V272-32's scripts can import it; no route, session or security event here (V272-31, V272-38).

```python
ACCOUNT = "admin"
RECOVERY_COUNT = 10
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
_RECOVERY_LEN = 10
_SEPARATORS = re.compile(r"[\s-]+")


class AlreadyEnrolled(Exception):
    """Enrolment asked for while 2FA is on: disable first (V272-32)."""


def _row_if(enrolled_state: bool) -> dict | None:
    row = admin_totp_repo().get()
    if row is None or (row["enrolled_at"] is not None) != enrolled_state:
        return None
    return row


def _normalise_recovery(code) -> str | None:
    if not isinstance(code, str):
        return None
    compact = _SEPARATORS.sub("", code).lower()
    ok = len(compact) == _RECOVERY_LEN and all(ch in RECOVERY_ALPHABET for ch in compact)
    return compact if ok else None
```

Two more helpers: `_key() -> str` (`os.environ.get("ADMIN_TOTP_KEY", "").strip()`) and `_matching_step(row, code) -> int | None` (`verify_totp(decrypt_secret(row["secret_enc"], _key()), code, row["last_used_step"])`; `TotpKeyMissing` propagates).

The public functions, each a few lines over these helpers:
- `enrolled()` → `_row_if(True) is not None`; `pending()` → `_row_if(False) is not None`.
- `key_available()` → `False` on an empty key; with a row, `decrypt_secret(row["secret_enc"], key)` must succeed; without one, `encrypt_secret(b"probe", key)` must; `TotpKeyMissing` → `False`.
- `begin_enrolment()` → `secret = totp.new_secret()`; `token = totp.encrypt_secret(secret, _key())` **before** touching the repository; `start_enrolment(token)` `False` → `raise AlreadyEnrolled`; return `{"qr_svg": totp.qr_svg_data_uri(totp.provisioning_uri(secret, ACCOUNT)), "secret_b32": totp.b32(secret)}`.
- `confirm_enrolment(code)` → `row = _row_if(False)`; `None` → `None`; `step = _matching_step(row, code)`; `None` → `None`; `claim_step(step)` then `codes, hashes = new_recovery_codes()`; `confirm(hashes)` `False` (a race) → `None`; else `codes`.
- `check_code(code)` → `row = _row_if(True)`; `None` → `False`; `step = _matching_step(row, code)`; `step is not None and claim_step(step)`.
- `check_recovery_code(code)` → `compact = _normalise_recovery(code)`; `None` → `False`; `row = _row_if(True)`; `None` → `False`; first `index` whose hash is a string and `principals.verify_password(stored, compact)` → `return admin_totp_repo().use_recovery(index)`; none → `False`.
- `new_recovery_codes()` → `RECOVERY_COUNT` codes of `secrets.choice(RECOVERY_ALPHABET)` × 10, drawn again on a duplicate, formatted `f"{c[:5]}-{c[5:]}"`; hashes `principals.hash_password(c)` of the compact form.
- `status()` → `row = admin_totp_repo().get()`; `{"enrolled": row is not None and row["enrolled_at"] is not None, "pending": … is None, "enrolled_at": its isoformat when set, else None, "recovery_codes_left": count of str in row["recovery_hashes"] (0 without a row), "key_available": key_available()}` — never the secret, the token or a hash.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_admin_totp_repository.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_recovery_codes.py`
Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Run: `python scripts/dev/testrun.py file tests/db/test_role_grants.py`
Expected: PASS, `0 failed`, no skips. Then `python scripts/dev/complexity_gate.py`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/db/repositories/admin_totp.py swingbot/admin/two_factor.py tests/db/test_unknown_field_round_trip.py tests/db/test_admin_totp_repository.py tests/admin_security/test_recovery_codes.py
git commit -m "feat(v272): admin_totp repository with atomic step and recovery claims, two_factor enrolment service (V272-30)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-30b: Enrolment routes under System → Security

**Model:** sonnet — three thin admin-only routes over V272-30's service, their access rows and API tests; the 400-never-401 rule for a wrong code is the point to review.

(Split from V272-30 at write time for the 20 KB task cap.)

**Files:**
- Create: `swingbot/admin/api_v1/security.py`
- Modify: `swingbot/admin/api_v1/__init__.py` (the endpoint import list in `register()`, :215-219)
- Modify: `tests/admin/access_expectations.py` (new `_SECURITY` list + its `EXPECTATIONS` line)
- Create: `tests/admin_security/test_totp_enrolment.py`

**Interfaces:**
- Consumes: `two_factor.status/pending/begin_enrolment/confirm_enrolment`, `two_factor.AlreadyEnrolled`, `totp.TotpKeyMissing` (V272-28, V272-30); `api_v1.api_v1`, `api_v1.error`; `.auth.require_auth`. `/api/v1/system/security*` is already admin-only through `access.ADMIN_ONLY_PREFIXES` (`/api/v1/system`), so `access.py` does not change; V272-35's `TOKEN_NEVER` later keeps tokens off it.
- Produces (V272-32 adds two routes to this module; V272-40's `SecurityStatus` model mirrors the GET shape):
  - `GET /api/v1/system/security` → 200 `{"totp": {"enrolled": bool, "pending": bool, "enrolled_at": iso | null, "recovery_codes_left": int, "key_available": bool}}`
  - `POST /api/v1/system/security/totp/enrol` (no body) → 200 `{"qr_svg": "data:image/svg+xml…", "secret_b32": str}`; 409 `conflict` when enrolled; 503 `unavailable` when no usable key. Each call starts a fresh secret (a pending one is replaced), so the QR is shown once per call and never by the GET.
  - `POST /api/v1/system/security/totp/confirm` `{"code": str}` → 200 `{"recovery_codes": [10 × "xxxxx-xxxxx"]}` (shown once); 409 `conflict` when nothing is pending (or already enrolled); 400 `totp_invalid` for a wrong, malformed or missing code — **400, never 401**, which would trip the SPA's `UnauthorizedService` and end the session; 503 `unavailable` when no usable key.
  - `security.KEY_MISSING`, `ALREADY_ENROLLED`, `NOTHING_PENDING`, `WRONG_CODE` (message strings).

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_totp_enrolment.py`:

```python
"""V272-30b (spec C2, C6): enrolment under System -> Security -- admin only,
QR shown once per enrolment, confirmed by one valid code, recovery codes shown
once. Reaches the test database (run /replicate-prod-db first)."""
import base64
import time

import pytest
from cryptography.fernet import Fernet

from swingbot.admin import totp
from tests.admin.api_v1_contract import assert_error

V1 = "/api/v1/system/security"
ENROL, CONFIRM = f"{V1}/totp/enrol", f"{V1}/totp/confirm"
ROUTES = [("GET", V1), ("POST", ENROL), ("POST", CONFIRM)]
EMPTY = {"enrolled": False, "pending": False, "enrolled_at": None,
         "recovery_codes_left": 0, "key_available": False}


@pytest.fixture
def totp_key(monkeypatch):
    monkeypatch.setenv("ADMIN_TOTP_KEY", Fernet.generate_key().decode())


def _code(secret_b32, ahead=0):
    secret = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    return totp.code_at(secret, int(time.time() // totp.STEP_S) + ahead)


def _enrol(client):
    response = client.post(ENROL)
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def test_the_status_starts_empty_and_is_not_cached(logged_in, monkeypatch):
    monkeypatch.delenv("ADMIN_TOTP_KEY", raising=False)
    response = logged_in.get(V1)
    assert response.status_code == 200 and response.get_json() == {"totp": EMPTY}
    assert "no-store" in response.headers["Cache-Control"]


@pytest.mark.parametrize("method, path", ROUTES)
def test_no_principal_is_401(client, method, path):
    assert client.open(path, method=method, json={}).status_code == 401


@pytest.mark.parametrize("method, path", ROUTES)
def test_a_viewer_is_403(viewer_client, method, path):
    viewer, _ = viewer_client
    assert_error(viewer.open(path, method=method, json={}), "forbidden", 403)


def test_enrol_without_a_key_is_503_and_writes_nothing(logged_in, monkeypatch):
    monkeypatch.delenv("ADMIN_TOTP_KEY", raising=False)
    assert_error(logged_in.post(ENROL), "unavailable", 503)
    assert logged_in.get(V1).get_json()["totp"]["pending"] is False


def test_enrol_shows_the_qr_once_and_the_status_never_does(logged_in, totp_key):
    shown = _enrol(logged_in)
    assert shown["qr_svg"].startswith("data:image/svg+xml") and len(shown["secret_b32"]) == 32
    status = logged_in.get(V1)
    assert status.get_json()["totp"]["pending"] is True
    assert shown["secret_b32"] not in status.get_data(as_text=True)
    assert "no-store" in logged_in.post(ENROL).headers["Cache-Control"]


def test_a_second_enrol_replaces_the_pending_secret(logged_in, totp_key):
    first, second = _enrol(logged_in), _enrol(logged_in)
    assert first["secret_b32"] != second["secret_b32"]
    assert_error(logged_in.post(CONFIRM, json={"code": _code(first["secret_b32"])}),
                 "totp_invalid", 400)


@pytest.mark.parametrize("body", [{"code": "12345"}, {"code": "abc"}, {"code": 123456}, {}, None])
def test_a_bad_code_is_400_and_keeps_the_session(logged_in, totp_key, body):
    _enrol(logged_in)
    assert_error(logged_in.post(CONFIRM, json=body), "totp_invalid", 400)
    assert logged_in.get(V1).status_code == 200
    assert logged_in.get(V1).get_json()["totp"]["pending"] is True


def test_confirm_with_nothing_pending_is_409(logged_in, totp_key):
    assert_error(logged_in.post(CONFIRM, json={"code": "123456"}), "conflict", 409)


def test_confirm_enrols_and_shows_ten_codes_once(logged_in, totp_key):
    shown = _enrol(logged_in)
    response = logged_in.post(CONFIRM, json={"code": _code(shown["secret_b32"])})
    assert response.status_code == 200
    codes = response.get_json()["recovery_codes"]
    assert len(codes) == len(set(codes)) == 10
    status = logged_in.get(V1).get_json()["totp"]
    assert (status["enrolled"], status["pending"], status["recovery_codes_left"]) == (True, False, 10)
    assert status["enrolled_at"] and status["key_available"] is True
    assert not any(code in logged_in.get(V1).get_data(as_text=True) for code in codes)
    assert_error(logged_in.post(ENROL), "conflict", 409)
    assert_error(logged_in.post(CONFIRM, json={"code": _code(shown["secret_b32"], 1)}),
                 "conflict", 409)


def test_confirm_with_the_key_gone_is_503(logged_in, totp_key, monkeypatch):
    shown = _enrol(logged_in)
    monkeypatch.setenv("ADMIN_TOTP_KEY", "")
    assert_error(logged_in.post(CONFIRM, json={"code": _code(shown["secret_b32"])}),
                 "unavailable", 503)
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first.
Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_enrolment.py`
Expected: FAIL — the routes answer 404 (`not_found`), so the status, enrol and confirm tests fail and the 401/403 rows fail on 404.

- [ ] **Step 3: Write `swingbot/admin/api_v1/security.py`**

Module docstring: v272 C2/C6, System → Security for the `.env` admin; admin-only by the `/api/v1/system` prefix (`access.py`), `@require_auth` answers 401 with no principal; never returns the stored token, a hash or a used code; every answer the SPA can get wrong is a 4xx other than 401, so a typo never ends the session; V272-32 adds regenerate and disable here, V272-38 the security events.

```python
from flask import jsonify, request

from swingbot.admin import totp, two_factor

from . import api_v1, error
from .auth import require_auth

KEY_MISSING = ("Two-factor sign-in needs ADMIN_TOTP_KEY on the server. "
               "Set it and restart the admin.")
ALREADY_ENROLLED = "Two-factor sign-in is already on. Turn it off before enrolling again."
NOTHING_PENDING = "Start enrolment first: no QR code is waiting for a code."
WRONG_CODE = "That code is not valid. Enter the current code from your authenticator app."


def _code() -> str:
    payload = request.get_json(silent=True)
    code = payload.get("code") if isinstance(payload, dict) else None
    return code if isinstance(code, str) else ""
```

Then three handlers, each `@api_v1.route(...)` + `@require_auth` as in `users.py`:
- `security_status()` (`GET /system/security`) → `jsonify({"totp": two_factor.status()})`.
- `totp_enrol()` (`POST /system/security/totp/enrol`) → `two_factor.begin_enrolment()` in a `try`; `totp.TotpKeyMissing` → `error("unavailable", KEY_MISSING, 503)`; `two_factor.AlreadyEnrolled` → `error("conflict", ALREADY_ENROLLED, 409)`; else `jsonify(shown)`.
- `totp_confirm()` (`POST /system/security/totp/confirm`) → `not two_factor.pending()` → `error("conflict", NOTHING_PENDING, 409)`; `codes = two_factor.confirm_enrolment(_code())` in a `try` (`TotpKeyMissing` → 503 as above); `None` → `error("totp_invalid", WRONG_CODE, 400)`; else `jsonify({"recovery_codes": codes})`.

In `swingbot/admin/api_v1/__init__.py`'s `register()` import list, add `security` between `risk` and `session` (alphabetical; the list stays above `register_blueprint`).

In `tests/admin/access_expectations.py`, after `_USERS`:

```python
#: v272 C2 (V272-30b): System -> Security, admin-only by the /system prefix.
#: V272-32 adds the regenerate and disable rows.
_SECURITY = [
    ("/system/security", "GET"), ("/system/security/totp/enrol", "POST"),
    ("/system/security/totp/confirm", "POST"),
]
```

and in `EXPECTATIONS`, after the `_USERS` line: `**{(V1 + rule, method): "admin" for rule, method in _SECURITY},`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_enrolment.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py` (every served rule classified; the access module agrees with the three rows)
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` (each handler is under 5).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/api_v1/security.py swingbot/admin/api_v1/__init__.py tests/admin/access_expectations.py tests/admin_security/test_totp_enrolment.py
git commit -m "feat(v272): System Security routes -- 2FA status, enrolment QR and confirm with recovery codes (V272-30b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

