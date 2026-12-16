# v272 — Security hardening, part 2: security headers and the request budget

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Tasks V272-4..V272-7 (spec A4 and A5): one after-request hook that puts CSP and
the browser-hardening headers on every admin response, the session cookie's
`HttpOnly`/`Secure` flags and a 2 MB body cap; the theme-boot script moved out
of `index.html` so `script-src 'self'` holds, with a check over the **built**
bundle; a per-principal request budget on `/api/v1` and a two-stream cap for
viewers on `/api/v1/events`; and a measured run of the SPA's real polling that
sets the budget's defaults. All work happens in the plan worktree
`.claude/worktrees/v272-security-hardening`.

Every task here reads V272-1's Fields (`ADMIN_CSP_MODE`, `ADMIN_COOKIE_SECURE`,
`ADMIN_REQUEST_BUDGET_ENABLED`, `ADMIN_REQUEST_BUDGET`,
`ADMIN_REQUEST_BUDGET_WINDOW_S`, `ADMIN_VIEWER_SSE_MAX`) and its
`tests/admin_security/` suite; none adds a route, so `access_expectations.py`
is untouched in this part.

# Phase A4 — Headers, cookie and body size

### Task V272-4: Security headers, cookie flags and body size

**Model:** sonnet — one new hook module with fixed strings and Flask wiring; no auth or schema reasoning.

**Files:**
- Create: `swingbot/admin/security_headers.py`
- Modify: `swingbot/admin/app.py` (imports at `:52-56`; the cookie block `:79-93`, just above `@app.after_request def _gzip_response` at `:96`)
- Create: `tests/admin_security/test_security_headers.py`

**Interfaces:**
- Consumes (V272-1): `config.ADMIN_CSP_MODE: str` (`"report-only"` | `"enforce"`), `config.ADMIN_COOKIE_SECURE: bool`; the `tests/admin_security/` suite and its conftest (re-exports `admin_app`, `client`, `auth`, `logged_in`, `viewer_client` and the autouse pins from `tests/admin/conftest.py`).
- Produces: `security_headers.CSP: str` (spec A4 verbatim); `security_headers.STATIC_HEADERS: dict[str, str]`; `security_headers.csp_header_name() -> str`; `security_headers.apply(response) -> Response`; `security_headers.cookie_config() -> dict`; `security_headers.MAX_BODY_BYTES = 2 * 1024 * 1024`; `security_headers.register(app) -> None` (called in `app.py` before `_gzip_response` is defined); 413 body `{"error": {"code": "too_large", "message": ...}}`. V272-5 reads `CSP`; V272-21 flips `ADMIN_CSP_MODE`'s default to `enforce`.

Facts this task relies on (verified against current `main`):
- `api_v1/__init__.py::_no_store` already `setdefault`s `Cache-Control: no-store` on blueprint routes, and `events/stream.py:166` sets `Cache-Control: no-cache` that `tests/admin/test_event_stream.py` pins. The new hook therefore uses `setdefault` too, and also covers `/api/` responses the blueprint never sees (unmatched `/api/v1/...` 404s).
- `spa.py::asset` sets `IMMUTABLE_CACHE` on hashed files and `INDEX_CACHE` on `index.html`; the hook must not touch `Cache-Control` outside `/api/`.
- Flask runs `after_request` functions in reverse registration order and runs them for error-handler responses too (404, 413, `abort(500)`) and for an unhandled exception when `PROPAGATE_EXCEPTIONS` is off (production). Checked with a scratch app on Flask 3.
- Werkzeug's test client sends `Secure` cookies over plain `http://localhost`, so `SESSION_COOKIE_SECURE=True` does not break `logged_in` and the other session fixtures.
- With a tmp `.env` that does not exist (`admin_app`), `config.auto_reload_if_changed()` never reloads, so a monkeypatched `config.ADMIN_CSP_MODE` holds for the whole request. The tests set the env var as well, belt and braces.

- [ ] **Step 1: Write the failing test**

Create `tests/admin_security/test_security_headers.py`:

```python
"""V272-4 (spec A4): every admin response carries CSP and the hardening
headers -- the SPA index and assets, API answers, 404, 413 and 500 alike;
Cache-Control no-store on /api/ only; the session cookie is HttpOnly and
Secure per ADMIN_COOKIE_SECURE; a body over 2 MB is a JSON 413."""
import pytest
from flask import Response, abort

from swingbot import config
from swingbot.admin import security_headers as sh
from swingbot.admin import spa

SPEC_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
            "worker-src 'self'; manifest-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'; object-src 'none'")
HARDENING = {
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
ENFORCE = "Content-Security-Policy"
REPORT_ONLY = "Content-Security-Policy-Report-Only"
TWO_MB = 2 * 1024 * 1024


@pytest.fixture
def csp_mode(monkeypatch):
    """Sets ADMIN_CSP_MODE in config and the environment; report-only to start."""
    def set_mode(mode: str) -> None:
        monkeypatch.setenv("ADMIN_CSP_MODE", mode)
        monkeypatch.setattr(config, "ADMIN_CSP_MODE", mode)
    set_mode("report-only")
    return set_mode


@pytest.fixture
def built_spa(tmp_path, monkeypatch):
    """A two-file stand-in for the built bundle (spa.py reads APP_DIR per call)."""
    root = tmp_path / "spa"
    root.mkdir()
    (root / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
    (root / "main-ABC123.js").write_text("console.log(1);", encoding="utf-8")
    monkeypatch.setattr(spa, "APP_DIR", str(root))
    return root


def _assert_hardened(response) -> None:
    for name, value in HARDENING.items():
        assert response.headers.get(name) == value, name
    assert REPORT_ONLY in response.headers or ENFORCE in response.headers


def test_the_policy_and_headers_are_the_spec_strings():
    assert sh.CSP == SPEC_CSP
    assert sh.STATIC_HEADERS == HARDENING
    assert sh.MAX_BODY_BYTES == TWO_MB


def test_report_only_mode_sends_only_the_report_only_header(client, csp_mode):
    response = client.get("/api/v1/session")
    assert response.headers[REPORT_ONLY] == SPEC_CSP
    assert ENFORCE not in response.headers


def test_enforce_mode_sends_only_the_enforcing_header(client, csp_mode):
    csp_mode("enforce")
    response = client.get("/api/v1/session")
    assert response.headers[ENFORCE] == SPEC_CSP
    assert REPORT_ONLY not in response.headers


def test_an_unknown_mode_still_sends_the_policy_report_only(client, csp_mode):
    csp_mode("enforced")  # a typo must never drop the header altogether
    response = client.get("/api/v1/session")
    assert response.headers[REPORT_ONLY] == SPEC_CSP


@pytest.mark.parametrize("path", ["/api/v1/session", "/api/v1/no-such-route", "/no-such-page"])
def test_api_and_404_responses_are_hardened(client, csp_mode, path):
    _assert_hardened(client.get(path))


def test_the_spa_index_and_assets_are_hardened_and_keep_their_cache_headers(client, csp_mode, built_spa):
    index = client.get("/dashboard")
    assert index.status_code == 200
    _assert_hardened(index)
    assert index.headers["Cache-Control"] == spa.INDEX_CACHE
    asset = client.get("/app/main-ABC123.js")
    assert asset.status_code == 200
    _assert_hardened(asset)
    assert asset.headers["Cache-Control"] == spa.IMMUTABLE_CACHE
    asset.close()


def test_no_store_lands_on_api_paths_only(client, csp_mode):
    assert client.get("/api/v1/session").headers["Cache-Control"] == "no-store"
    assert client.get("/api/v1/no-such-route").headers["Cache-Control"] == "no-store"
    assert client.get("/no-such-page").headers.get("Cache-Control") is None


def test_a_cache_header_the_view_set_is_kept(admin_app, csp_mode):
    """/api/v1/events sets no-cache itself (pinned by test_event_stream)."""
    with admin_app.test_request_context("/api/v1/events"):
        response = Response("x")
        response.headers["Cache-Control"] = "no-cache"
        out = sh.apply(response)
    assert out.headers["Cache-Control"] == "no-cache"
    assert out.headers[REPORT_ONLY] == SPEC_CSP


def test_an_aborted_500_is_hardened(admin_app, client, csp_mode):
    admin_app.add_url_rule("/_v272_abort", "v272_abort", lambda: abort(500))
    response = client.get("/_v272_abort")
    assert response.status_code == 500
    _assert_hardened(response)


def test_an_unhandled_exception_500_is_hardened(admin_app, client, csp_mode):
    def boom():
        raise RuntimeError("boom")
    admin_app.add_url_rule("/_v272_boom", "v272_boom", boom)
    admin_app.config["PROPAGATE_EXCEPTIONS"] = False  # production's path, not TESTING's
    response = client.get("/_v272_boom")
    assert response.status_code == 500
    _assert_hardened(response)


def test_a_body_over_2_mb_is_a_hardened_json_413(client, csp_mode):
    response = client.post("/api/v1/session", data=b"x" * (TWO_MB + 1),
                           content_type="application/json")
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "too_large"
    _assert_hardened(response)


def test_a_body_at_the_cap_is_read(client, csp_mode):
    body = b"{" + b" " * (TWO_MB - 2) + b"}"
    response = client.post("/api/v1/session", data=body, content_type="application/json")
    assert response.status_code == 401  # parsed: empty credentials, not a 413


def test_the_app_carries_the_cookie_config_and_the_hook_order(admin_app):
    assert admin_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert admin_app.config["SESSION_COOKIE_SECURE"] is bool(config.ADMIN_COOKIE_SECURE)
    assert admin_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert admin_app.config["MAX_CONTENT_LENGTH"] == TWO_MB
    names = [f.__name__ for f in admin_app.after_request_funcs[None]]
    assert names.index("apply") < names.index("_gzip_response")


def test_cookie_config_follows_the_field(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_COOKIE_SECURE", True)
    assert sh.cookie_config() == {"SESSION_COOKIE_HTTPONLY": True,
                                  "SESSION_COOKIE_SECURE": True,
                                  "MAX_CONTENT_LENGTH": TWO_MB}
    monkeypatch.setattr(config, "ADMIN_COOKIE_SECURE", False)
    assert sh.cookie_config()["SESSION_COOKIE_SECURE"] is False


@pytest.mark.parametrize("secure", [True, False])
def test_the_session_cookie_flags(admin_app, client, monkeypatch, secure):
    monkeypatch.setattr(config, "ADMIN_COOKIE_SECURE", secure)
    admin_app.config.update(sh.cookie_config())
    response = client.post("/api/v1/session", json={"username": "admin", "password": "admin"})
    assert response.status_code == 200
    cookie = next(c for c in response.headers.getlist("Set-Cookie") if c.startswith("session="))
    parts = cookie.split("; ")
    assert "HttpOnly" in parts
    assert "SameSite=Lax" in parts
    assert ("Secure" in parts) is secure
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_headers.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.admin.security_headers'`.

- [ ] **Step 3: Write the module**

Create `swingbot/admin/security_headers.py`:

```python
"""Browser-hardening headers, session-cookie flags and the body cap (v272 A4).

Spec: docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md, A4.

One after_request hook covers every admin response -- the SPA's index and
hashed assets, every /api/v1 answer, 404s, 413s and 500s -- because Flask runs
app-level after_request functions for error-handler responses too.

The CSP header's NAME follows ADMIN_CSP_MODE, read per response: report-only
until a deploy shows no violations (V272-21), and the operator's rollback
switch for a blanked page afterwards. Any value other than "enforce" reports,
so a typo can relax enforcement but never drop the policy.

Cache-Control: no-store is set only on /api/ and only when the view set
nothing: the SPA's hashed assets keep their immutable header and the SSE
stream keeps its no-cache (spa.py, events/stream.py).

This module imports nothing from swingbot.admin: app.py imports it at its top,
before any blueprint exists."""
from __future__ import annotations

from flask import jsonify, request

from swingbot import config

#: Spec A4, verbatim. style-src keeps 'unsafe-inline' (Decision 5): the built
#: index.html still carries inline <style> blocks; script-src 'self' is the
#: half that closes script injection.
CSP = "; ".join((
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "worker-src 'self'",
    "manifest-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
))

STATIC_HEADERS: dict[str, str] = {
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

ENFORCE_HEADER = "Content-Security-Policy"
REPORT_ONLY_HEADER = "Content-Security-Policy-Report-Only"
API_PREFIX = "/api/"
MAX_BODY_BYTES = 2 * 1024 * 1024


def csp_header_name() -> str:
    """The enforcing header only for exactly "enforce"; report-only otherwise."""
    return ENFORCE_HEADER if config.ADMIN_CSP_MODE == "enforce" else REPORT_ONLY_HEADER


def apply(response):
    """The after_request hook: CSP, the static headers, no-store on /api/."""
    response.headers[csp_header_name()] = CSP
    for name, value in STATIC_HEADERS.items():
        response.headers[name] = value
    if request.path.startswith(API_PREFIX):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def cookie_config() -> dict:
    """Session-cookie flags and the body cap, for app.config.update().

    SESSION_COOKIE_SECURE comes from ADMIN_COOKIE_SECURE (default true); set
    it false only for an instance served over plain HTTP on a LAN address."""
    return {
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SECURE": bool(config.ADMIN_COOKIE_SECURE),
        "MAX_CONTENT_LENGTH": MAX_BODY_BYTES,
    }


def too_large(_exc):
    """The 413 as the v1 error body, on every path (the SPA parses JSON only)."""
    body = {"error": {"code": "too_large", "message": "Request body is over 2 MB."}}
    return jsonify(body), 413


def register(app) -> None:
    """Install the cookie config, the hook and the 413 handler.

    app.py calls this before defining _gzip_response; Flask runs after_request
    functions in reverse order, so gzip compresses first and the headers are
    added to the final response."""
    app.config.update(cookie_config())
    app.after_request(apply)
    app.register_error_handler(413, too_large)
```

- [ ] **Step 4: Wire it into `app.py`**

In `swingbot/admin/app.py`, add to the relative imports (after `from . import request_timing`):

```python
from . import security_headers
```

Replace the cookie block (the comment above `app.config["SESSION_COOKIE_SAMESITE"] = "Lax"` and that line) with:

```python
# Lax (not the Flask/Werkzeug default of no attribute at all) means the
# browser never attaches this cookie to a cross-site POST/PUT/DELETE -- the
# session cookie can't be ridden by a CSRF attempt from another origin.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# v272 A4: HttpOnly, Secure (from ADMIN_COOKIE_SECURE, default true -- set it
# false only for plain HTTP on a LAN address; browsers treat localhost as
# secure), the 2 MB body cap with its JSON 413, and the CSP/hardening hook.
# Registered before _gzip_response below: after_request runs in reverse.
security_headers.register(app)
```

Do not touch `_gzip_response` or anything below it.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_headers.py`
Expected: all pass, `0 failed`.

Run the neighbours whose headers and cookies this touches:
`python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
`python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`
Expected: `0 failed` each (the SSE `no-cache` is kept; the cookie gains flags only).

Run: `python scripts/dev/complexity_gate.py`
Expected: passes (every new function is A-rank).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/security_headers.py swingbot/admin/app.py tests/admin_security/test_security_headers.py
git commit -m "feat(admin): CSP and hardening headers, HttpOnly/Secure cookie, 2 MB body cap (V272-4)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-5: Theme boot out of index.html; critical-CSS inlining off

**Model:** sonnet — moves one script verbatim, adjusts a spec, the build config and one cache header.

(Split at write time for the 20 KB task cap: the built-bundle check script is V272-5b, directly below.)

**Files:**
- Create: `frontend/src/theme-boot.js`
- Modify: `frontend/src/index.html` (the comment + inline `<script>` at `:28-56`; the colour-literal note at `:73-82`)
- Modify: `frontend/angular.json` (`build.options.assets` at `:23-28`; `configurations.production` at `:36-51`)
- Modify: `frontend/src/app/ui/primitives.spec.ts` (`HEX_ALLOWLIST` at `:195-202`; the pre-paint `describe` at `:308-349`)
- Modify: `swingbot/admin/spa.py` (`asset()` at `:104-118`) — not in the ledger row; see the second fact below
- Create: `tests/admin_security/test_theme_boot_cache.py`

**Interfaces:**
- Consumes: `security_headers.CSP` (V272-4): `script-src 'self'` forbids inline script and inline handlers.
- Produces: `frontend/src/theme-boot.js` (copied unhashed to the build root); `spa.UNHASHED: frozenset[str]`; production build with `optimization.styles.inlineCritical: false`. V272-5b asserts both build settings and scans the output.

Facts this task relies on (verified against current `main`):
- **The built bundle breaks under the policy today.** `swingbot/admin/static/app/index.html` (the last local build) carries `<link rel="stylesheet" href="styles-….css" media="print" onload="this.media='all'">`: Angular's critical-CSS inliner (`optimization.styles.inlineCritical`, on by default in production). `script-src 'self'` blocks that inline handler, so the stylesheet would stay `media="print"` and the app would render unstyled. `inlineCritical: false` makes the build emit a plain `<link rel="stylesheet">`. Inline `<style>` stays legal (`style-src 'unsafe-inline'`, Decision 5).
- `spa.py::asset` serves every `/app/<file>` except `index.html` with `IMMUTABLE_CACHE` (one year). `theme-boot.js` keeps a fixed name, so without `UNHASHED` a later edit would never reach a browser that already has it. The service worker's `/*.js` group (`ngsw-config.json:15`) hash-tracks it through `ngsw.json`; this is only about the HTTP cache.
- `baseHref` is `/app/`, so `<script src="theme-boot.js">` resolves to `/app/theme-boot.js` (served by `spa.asset`). A plain `<script src>` in the head, with no `defer`/`async`, runs before the body parses, so the first frame is still painted in the chosen look (v225/v240). Angular's `"scripts"` array is not used: it injects a deferred script at the end of the body.
- `allSources()` (`ui/testing/all-sources.ts`) walks only `.ts/.css/.scss/.html`, so the colour gate stops seeing NAVY_BG/GRAPHITE_BG once they leave `index.html`. The pre-paint `describe` keeps pinning both values from the new file (`'holds each ground once'`); the `HEX_ALLOWLIST` entry for `index.html` shrinks to its two remaining copies.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_theme_boot_cache.py`:

```python
"""V272-5: theme-boot.js has a fixed name, so spa.py must never long-cache it."""
from swingbot.admin import spa


def test_theme_boot_is_served_no_cache_and_hashed_files_stay_immutable(client, tmp_path, monkeypatch):
    root = tmp_path / "spa"
    root.mkdir()
    (root / "index.html").write_text("<!doctype html>", encoding="utf-8")
    (root / "theme-boot.js").write_text("(function () {})();", encoding="utf-8")
    (root / "main-ABC123.js").write_text("1;", encoding="utf-8")
    monkeypatch.setattr(spa, "APP_DIR", str(root))
    boot = client.get("/app/theme-boot.js")
    assert boot.status_code == 200
    assert boot.headers["Cache-Control"] == spa.INDEX_CACHE
    boot.close()
    main = client.get("/app/main-ABC123.js")
    assert main.headers["Cache-Control"] == spa.IMMUTABLE_CACHE
    main.close()
    assert spa.UNHASHED == frozenset({"index.html", "theme-boot.js"})
```

In `frontend/src/app/ui/primitives.spec.ts`, replace the `HEX_ALLOWLIST` entry and its comment with:

```ts
  // The two cold-load copies left in index.html, in file order: the
  // theme-color meta (Navy, the default look since v240) and the inline
  // html/body ground (Navy). They paint before any stylesheet has loaded, so
  // they cannot read var(--bg); NAVY_BG and GRAPHITE_BG moved to
  // theme-boot.js in v272 (CSP) and are pinned by the pre-paint describe.
  ['index.html', ['#00131f', '#00131f']],
```

Rename `describe('the pre-paint theme script (v225, v240)'` to `'the pre-paint theme script (v225, v240, v272)'`, say in its JSDoc that the script lives in `src/theme-boot.js`, and replace its first two lines with:

```ts
  const INDEX = readFileSync(join(process.cwd(), 'src/index.html'), 'utf8');
  const script = readFileSync(join(process.cwd(), 'src/theme-boot.js'), 'utf8');
```

Replace the test `'sits after the theme-color meta and before the inline ground style'` with:

```ts
  it('is loaded by a src script between the theme-color meta and the inline ground style', () => {
    const at = INDEX.indexOf('<script src="theme-boot.js"></script>');
    expect(at).toBeGreaterThan(INDEX.indexOf('<meta name="theme-color"'));
    expect(at).toBeLessThan(INDEX.indexOf('<style>html, body {'));
  });

  it('leaves no inline script in index.html (CSP script-src self, v272)', () => {
    const uncommented = INDEX.replace(/<!--[\s\S]*?-->/g, '');
    const scripts = [...uncommented.matchAll(/<script\b([^>]*)>/g)].map(([, attrs]) => attrs);
    expect(scripts).toEqual([' src="theme-boot.js"']);
  });
```

No other test in the file changes: `run = () => new Function(script)()` runs the file's IIFE exactly as it ran the inline one.

Run: `grep -P "\x08" frontend/src/app/ui/primitives.spec.ts`
Expected: no output (no literal backspace from the regex edits).

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_theme_boot_cache.py`
Expected: FAIL — `theme-boot.js` gets the immutable header and `spa` has no `UNHASHED`.
Run: `cd frontend && npx ng test --include src/app/ui/primitives.spec.ts`
Expected: FAIL — `src/theme-boot.js` does not exist (ENOENT) and `index.html` still holds four colour literals.

- [ ] **Step 3: Serve `theme-boot.js` no-cache**

In `swingbot/admin/spa.py`, below `INDEX_CACHE = "no-cache, no-store, must-revalidate"` add:

```python
#: Files the bundle names WITHOUT a content hash, served like index.html.
#: theme-boot.js (v272) is copied from src/ as-is by angular.json's assets so
#: index.html can load it with a plain synchronous <script src>; a year of
#: immutable caching would pin a browser to its first copy.
UNHASHED = frozenset({"index.html", "theme-boot.js"})
```

In `asset()`, replace `INDEX_CACHE if filename == "index.html" else IMMUTABLE_CACHE` with `INDEX_CACHE if filename in UNHASHED else IMMUTABLE_CACHE`, and the comment above it with `# index.html and theme-boot.js can be requested through this route and must not inherit the immutable header -- their names are not hashed.`

- [ ] **Step 4: Move the script**

Create `frontend/src/theme-boot.js` (the IIFE byte-for-byte from `index.html:38-55`, plus a header):

```js
// v225, v240, v272: paints the chosen look from the first frame. index.html
// loads this with a plain synchronous <script src> in its head -- it runs
// before the bundle parses -- and not inline, because CSP script-src 'self'
// forbids inline script (spec v272 A4). It mirrors ui/theme.service.ts
// readTheme: Black only for exactly ui.theme = 'graphite', Navy otherwise
// (missing, junk, or a blocked localStorage). It always sets data-theme. For
// Black it also swaps the theme-color meta to GRAPHITE_BG and adds a Black
// ground scoped to html[data-theme="graphite"], so a later switch to Dark
// blue drops it. ThemeService applies the same theme on bootstrap. NAVY_BG is
// a copy of _palette.scss --doctena-950 and GRAPHITE_BG of --graphite-950;
// primitives.spec.ts pins both. angular.json copies this file to the build
// root unhashed; spa.py serves it no-cache.
(function () {
  var NAVY_BG = '#00131f';
  var GRAPHITE_BG = '#0d0f12';
  var theme = 'navy';
  try {
    if (localStorage.getItem('ui.theme') === 'graphite') theme = 'graphite';
  } catch (e) {
    /* Blocked storage: Navy, the default. */
  }
  document.documentElement.setAttribute('data-theme', theme);
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', theme === 'graphite' ? GRAPHITE_BG : NAVY_BG);
  if (theme === 'graphite') {
    var ground = document.createElement('style');
    ground.textContent = 'html[data-theme="graphite"], html[data-theme="graphite"] body { background: ' + GRAPHITE_BG + '; }';
    document.head.appendChild(ground);
  }
})();
```

In `frontend/src/index.html`, replace lines 28-56 (the `<!-- v225, v240: paints the chosen look ... -->` comment and the whole `<script>...</script>`) with:

```html
  <!-- v225, v240, v272: the pre-paint theme script. It lives in theme-boot.js
       because CSP script-src 'self' forbids inline script; a plain
       synchronous <script src> in the head still runs before the bundle
       parses, so the first frame is painted in the chosen look. See that
       file for what it does. -->
  <script src="theme-boot.js"></script>
```

In the long comment above `<style>html, body { background: #00131f; }</style>`, replace the sentence from `This hex is one of the four colour literals` through `so it cannot read \`--bg\`.` with:

```html
       This hex is one of the two colour literals the colour gate
       deliberately leaves in index.html (the theme-color meta and this
       one; NAVY_BG and GRAPHITE_BG live in theme-boot.js since v272): it
       has to be inline and it has to work before any stylesheet loads, so
       it cannot read `--bg`.
```

Keep the rest of that comment, including `manifest.webmanifest takes the Navy ground` (pinned by `primitives.spec.ts`).

- [ ] **Step 5: Build config**

In `frontend/angular.json`, `projects.frontend.architect.build.options.assets` becomes:

```json
            "assets": [
              {
                "glob": "**/*",
                "input": "public"
              },
              {
                "glob": "theme-boot.js",
                "input": "src",
                "output": "/"
              }
            ],
```

In `configurations.production`, after `"outputHashing": "all",` add:

```json
              "optimization": {
                "scripts": true,
                "styles": {
                  "minify": true,
                  "inlineCritical": false
                },
                "fonts": true
              },
```

- [ ] **Step 6: Run the tests and look at the build**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_theme_boot_cache.py`
Expected: pass.
Run: `cd frontend && npx ng test --include src/app/ui/primitives.spec.ts`
Expected: all pass.
Run: `cd frontend && npx ng build`
Expected: build succeeds.
Run: `grep -c 'onload=' frontend/dist/frontend/browser/index.html; grep -c 'src="theme-boot.js"' frontend/dist/frontend/browser/index.html; test -f frontend/dist/frontend/browser/theme-boot.js && echo shipped`
Expected: `0`, `1`, `shipped`.

Then open the built app once locally at all three widths (390, 768, 1440) with both looks (Navy, and `ui.theme = 'graphite'` in localStorage) and check the first paint matches the chosen look and the page is styled. Use Playwright, logging in with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` read inside the script (never printed), after copying `frontend/dist/frontend/browser/` over `swingbot/admin/static/app/` and blocking the service worker (`service_workers="block"`).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/theme-boot.js frontend/src/index.html frontend/angular.json frontend/src/app/ui/primitives.spec.ts swingbot/admin/spa.py tests/admin_security/test_theme_boot_cache.py
git commit -m "feat(ui): theme boot leaves index.html; critical-CSS inlining off for CSP (V272-5)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-5b: Built-bundle CSP check

**Model:** sonnet — a pure stdlib HTML/CSS scanner with table-driven tests.

(Split from V272-5 at write time for the 20 KB task cap; runs after V272-5.)

**Files:**
- Create: `scripts/dev/csp_bundle_check.py`
- Create: `tests/scripts/test_csp_bundle_check.py` (tooling suite)

**Interfaces:**
- Consumes: V272-5's `frontend/src/index.html` (no inline script) and `frontend/angular.json` (`inlineCritical: false`, the `theme-boot.js` asset entry); `security_headers.CSP` (V272-4).
- Produces: `csp_bundle_check.inline_findings(dist: Path) -> list[str]` (`"<file>: <finding>"`, files sorted, `.html` first then `.css`); `csp_bundle_check.html_findings(text: str) -> list[str]`; `csp_bundle_check.css_findings(text: str) -> list[str]`; `csp_bundle_check.main(argv: list[str] | None = None) -> int` (prints `ok`, exit 0; else one line per finding plus `N CSP finding(s)`, exit 1). V272-21 runs it on the release build before flipping `ADMIN_CSP_MODE` to `enforce`.

What counts (the policy is `security_headers.CSP`):
- an inline `<script>` without `src` (JSON data blocks `application/json` / `application/ld+json` are not executed and do not count);
- any `on*=` attribute (inline event handler) — the exact shape Angular's critical-CSS inliner emits;
- a `javascript:` URL in a load attribute;
- an external origin (`scheme://` or `//`) in a load attribute (`src`, `href`, `action`, `formaction`, `poster`, `data`) of any tag but `<a>` (a navigation, not a load), and in a CSS `url(...)` or `@import`.
- Inline `<style>` is legal (`style-src 'unsafe-inline'`). JS chunks are not scanned (licence banners and doc links would drown the signal); report-only mode in production catches any remote load the bundle really makes.

- [ ] **Step 1: Write the failing test**

Create `tests/scripts/test_csp_bundle_check.py`:

```python
"""V272-5b: the built-bundle CSP check (scripts/dev/csp_bundle_check.py)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import csp_bundle_check as csp  # noqa: E402

CLEAN_INDEX = """<!doctype html><html><head><base href="/app/">
<link rel="icon" href="favicon.svg"><script src="theme-boot.js"></script>
<style>html, body { background: #00131f; }</style>
<link rel="stylesheet" href="styles-ABC.css"></head>
<body><sb-root></sb-root><script src="main-XYZ.js" type="module"></script>
<a href="https://example.com/docs">docs</a></body></html>"""
INLINE = "inline <script> (script-src 'self' blocks it)"


def _dist(tmp_path, index=CLEAN_INDEX, css="body{color:red}"):
    (tmp_path / "index.html").write_text(index, encoding="utf-8")
    (tmp_path / "styles-ABC.css").write_text(css, encoding="utf-8")
    return tmp_path


def test_a_clean_bundle_has_no_findings(tmp_path):
    assert csp.inline_findings(_dist(tmp_path)) == []


def test_an_inline_script_is_a_finding():
    assert csp.html_findings("<head><script>alert(1)</script></head>") == [INLINE]


def test_a_json_data_script_is_not_a_finding():
    assert csp.html_findings('<script type="application/json">{"a":1}</script>') == []


def test_the_critical_css_onload_handler_is_a_finding():
    found = csp.html_findings(
        '<link rel="stylesheet" href="s.css" media="print" onload="this.media=\'all\'">')
    assert found == ["inline handler onload= on <link> (script-src 'self' blocks it)"]


def test_a_javascript_url_is_a_finding():
    found = csp.html_findings('<iframe src="javascript:alert(1)"></iframe>')
    assert found == ["javascript: URL in <iframe src=> (script-src 'self' blocks it)"]


def test_external_loads_are_findings_but_links_and_data_uris_are_not():
    found = csp.html_findings(
        '<script src="https://cdn.example.com/x.js"></script>'
        '<img src="//img.example.com/a.png"><img src="data:image/png;base64,AAAA">'
        '<a href="https://example.com/">out</a>')
    assert found == [
        "external origin https://cdn.example.com/x.js in <script src=>",
        "external origin //img.example.com/a.png in <img src=>",
    ]


def test_css_remote_urls_and_imports_are_findings_data_uris_are_not():
    css = ("@import url('https://fonts.example.com/f.css');"
           ".a{background:url(//img.example.com/b.png)}"
           ".b{background:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'/%3E\")}")
    assert csp.css_findings(css) == [
        "external origin https://fonts.example.com/f.css in CSS",
        "external origin //img.example.com/b.png in CSS",
    ]


def test_an_empty_stylesheet_and_document_have_no_findings():
    assert csp.css_findings("") == []
    assert csp.html_findings("") == []


def test_findings_name_the_file_and_reach_nested_html(tmp_path):
    dist = _dist(tmp_path, css=".a{background:url(https://x.example/a.png)}")
    (dist / "sub").mkdir()
    (dist / "sub" / "page.html").write_text("<script>1</script>", encoding="utf-8")
    assert csp.inline_findings(dist) == [
        f"sub/page.html: {INLINE}",
        "styles-ABC.css: external origin https://x.example/a.png in CSS",
    ]


def test_a_missing_build_is_a_finding(tmp_path):
    found = csp.inline_findings(tmp_path / "nope")
    assert len(found) == 1 and "no index.html" in found[0]


def test_main_prints_ok_and_exits_zero_on_a_clean_bundle(tmp_path, capsys):
    assert csp.main([str(_dist(tmp_path))]) == 0
    assert capsys.readouterr().out.strip() == "ok"


def test_main_prints_each_finding_and_exits_one(tmp_path, capsys):
    dist = _dist(tmp_path, index="<html><script>1</script></html>")
    assert csp.main([str(dist)]) == 1
    assert capsys.readouterr().out.splitlines() == [f"index.html: {INLINE}", "1 CSP finding(s)"]


def test_the_source_index_has_no_inline_script_or_handler():
    text = (ROOT / "frontend" / "src" / "index.html").read_text(encoding="utf-8")
    assert csp.html_findings(text) == []


def test_the_production_build_turns_critical_css_inlining_off_and_ships_theme_boot():
    build = json.loads((ROOT / "frontend" / "angular.json").read_text(encoding="utf-8"))
    target = build["projects"]["frontend"]["architect"]["build"]
    styles = target["configurations"]["production"]["optimization"]["styles"]
    assert styles["inlineCritical"] is False
    assert {"glob": "theme-boot.js", "input": "src", "output": "/"} in target["options"]["assets"]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scripts/test_csp_bundle_check.py`
Expected: collection error, `ModuleNotFoundError: No module named 'csp_bundle_check'`.

- [ ] **Step 3: Write the script**

Create `scripts/dev/csp_bundle_check.py`:

```python
"""Check the BUILT admin bundle against the v272 CSP (spec A4, Decision 5).

    python scripts/dev/csp_bundle_check.py [frontend/dist/frontend/browser]

script-src 'self' blocks every inline <script>, every inline event handler
(onload=, onclick=, ...) and javascript: URLs; default-src 'self' blocks every
other origin. Angular's build can emit the handler on its own: with
inlineCritical on, index.html links the stylesheet as
media="print" onload="this.media='all'", and under the policy that handler
never runs, so the app renders unstyled. This reads every .html and .css in
the build output, prints one line per finding and exits 1 when there is any,
else prints "ok" and exits 0.

Inline <style> is legal (style-src keeps 'unsafe-inline'). <a href> is a
navigation, not a load, so it is not checked. Remote origins inside JS chunks
are not scanned (licence banners and doc links would drown the signal);
report-only mode in production (V272-21) catches any the bundle really loads.
"""
from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIST = ROOT / "frontend" / "dist" / "frontend" / "browser"

_URL_ATTRS = frozenset({"src", "href", "action", "formaction", "poster", "data"})
_NAVIGATION_TAGS = frozenset({"a"})
_DATA_SCRIPT_TYPES = frozenset({"application/json", "application/ld+json"})
_EXTERNAL = re.compile(r"^\s*(?:[a-z][a-z0-9+.-]*:)?//", re.I)
_CSS_REMOTE = re.compile(
    r"""(?:url\(|@import\s+)\s*['"]?((?:[a-z][a-z0-9+.-]*:)?//[^'")\s;]+)""", re.I)
_INLINE_SCRIPT = "inline <script> (script-src 'self' blocks it)"


def _attr_finding(tag: str, name: str, value: str) -> str | None:
    """The finding for one attribute, or None."""
    if name.startswith("on"):
        return f"inline handler {name}= on <{tag}> (script-src 'self' blocks it)"
    if name not in _URL_ATTRS or tag in _NAVIGATION_TAGS:
        return None
    if value.strip().lower().startswith("javascript:"):
        return f"javascript: URL in <{tag} {name}=> (script-src 'self' blocks it)"
    if _EXTERNAL.match(value):
        return f"external origin {value.strip()} in <{tag} {name}=>"
    return None


class _Scanner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.findings: list[str] = []

    def handle_starttag(self, tag, attrs):
        values = {name.lower(): (value or "") for name, value in attrs}
        is_data = values.get("type", "").strip().lower() in _DATA_SCRIPT_TYPES
        if tag == "script" and not values.get("src") and not is_data:
            self.findings.append(_INLINE_SCRIPT)
        for name, value in values.items():
            finding = _attr_finding(tag, name, value)
            if finding:
                self.findings.append(finding)

    handle_startendtag = handle_starttag


def html_findings(text: str) -> list[str]:
    """Findings in one HTML document, in document order."""
    scanner = _Scanner()
    scanner.feed(text)
    scanner.close()
    return scanner.findings


def css_findings(text: str) -> list[str]:
    """Remote url(...) and @import targets in one stylesheet."""
    return [f"external origin {m.group(1)} in CSS" for m in _CSS_REMOTE.finditer(text)]


def _named(path: Path, dist: Path, findings: list[str]) -> list[str]:
    name = path.relative_to(dist).as_posix()
    return [f"{name}: {finding}" for finding in findings]


def inline_findings(dist: Path) -> list[str]:
    """Every finding in the build output at `dist`: .html files, then .css, each sorted."""
    dist = Path(dist)
    if not (dist / "index.html").is_file():
        return [f"{dist}: no index.html -- build first (cd frontend && npx ng build)"]
    found: list[str] = []
    for path in sorted(dist.rglob("*.html")):
        found += _named(path, dist, html_findings(path.read_text(encoding="utf-8")))
    for path in sorted(dist.rglob("*.css")):
        found += _named(path, dist, css_findings(path.read_text(encoding="utf-8")))
    return found


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    findings = inline_findings(Path(args[0]) if args else DEFAULT_DIST)
    for line in findings:
        print(line)
    print(f"{len(findings)} CSP finding(s)" if findings else "ok")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
```

Why the CSS regex finds one hit per `@import url('…')`: the `@import\s+` branch cannot match there (it is followed by `url(`, not a quote or `//`), so the scan carries on to the `url(` branch at the next position. A `data:` URL never matches, because the group needs `//` straight after the optional scheme.

- [ ] **Step 4: Run the test, then the real build**

Run: `python scripts/dev/testrun.py file tests/scripts/test_csp_bundle_check.py`
Expected: all pass.
Run: `cd frontend && npx ng build` (skip it if V272-5's build output is still current)
Run: `python scripts/dev/csp_bundle_check.py frontend/dist/frontend/browser`
Expected: `ok`. If it lists an external origin, name that origin in `security_headers.CSP` (never `*`) together with a row in `test_security_headers.py`'s `SPEC_CSP`, and tell the controller, because that is a spec-visible change. If it lists anything else, stop and report it.
Run: `python scripts/dev/complexity_gate.py`
Expected: passes.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/csp_bundle_check.py tests/scripts/test_csp_bundle_check.py
git commit -m "feat(dev): built-bundle CSP check (V272-5b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase A5 — Request budget

### Task V272-6: Request budget on /api/v1

**Model:** sonnet — a limiter in the shape `login_limiter.py` already has, plus one hook call site.

(Split at write time for the 20 KB task cap: the viewer stream cap in `events/stream.py` is V272-6b, directly below. This task creates the whole `request_budget` module, slot counter included.)

**Files:**
- Create: `swingbot/admin/request_budget.py`
- Modify: `swingbot/admin/api_v1/access_hook.py` (`enforce_access` at `:20-25`)
- Modify: `tests/admin/conftest.py` (new autouse fixture beside `_clear_login_limiter`, `:155-164`)
- Also modify `tests/admin_security/conftest.py` (created by V272-1): add that fixture to its re-export list; Global Constraints require the reset in both conftests
- Create: `tests/admin_security/test_request_budget.py`

**Interfaces:**
- Consumes (V272-1): `config.ADMIN_REQUEST_BUDGET_ENABLED: bool`, `config.ADMIN_REQUEST_BUDGET: int` (600), `config.ADMIN_REQUEST_BUDGET_WINDOW_S: int` (60); `login_limiter.client_key() -> str`; `app.resolve_principal() -> dict | None` (module attribute).
- Produces: `request_budget.RequestBudget(limit: int, window_s: float, clock=time.monotonic)` with `.limit`, `.window_s`, `take(key: str) -> int | None` (None = allowed, else whole seconds to wait), `reset()`, `__len__`; `request_budget.BUDGET`; `request_budget.current_budget() -> RequestBudget` (rebuilds `BUDGET` when the config values change); `request_budget.budget_key(principal: Mapping | None) -> str` (`"<role>:<username>"`, anonymous `"ip:<client_key()>"`); `request_budget.EXEMPT_PATHS = frozenset({"/api/v1/session", "/api/v1/health"})`; `request_budget.enforce_budget() -> Response | None`; `request_budget.StreamSlots()` with `acquire(key: str, limit: int) -> bool`, `release(key: str)`, `held(key: str) -> int`, `reset()`, `__len__`; `request_budget.VIEWER_STREAMS`; `request_budget.STREAM_RETRY_S = 30`; `request_budget.reset_all() -> None`; autouse fixture `_reset_request_budget` (in `tests/admin/conftest.py`, re-exported). V272-6b uses `VIEWER_STREAMS`, `budget_key` and `STREAM_RETRY_S`; V272-7 measures against the budget; V272-35's token principals key as `token_read:token:<prefix>` through `budget_key` unchanged.

Design points (spec A5, Error handling; brief traps):
- **One worker.** Like `login_limiter.LIMITER`, the state is in-process and valid only while gunicorn runs one worker (`deploy/gunicorn.conf.py`); the docstring says so.
- **Where it runs.** `enforce_access` (the api_v1 blueprint's `before_request`) asks the budget **before** the role check, so a viewer hammering forbidden routes spends budget too. An unmatched `/api/v1/...` 404 never reaches a blueprint hook and costs nothing to serve.
- **Exempt:** `/api/v1/session` (the SPA's boot probe and logout; the login POST has its own limiter) and `/api/v1/health`. `/api/v1/events` counts once per connection.
- **The 429** is the v1 error body, code `rate_limited`, with `Retry-After`: the shape `api_v1/auth.py::rate_limited` sends, so the SPA's existing retry state handles it (spec Error handling).
- **Refused requests are not recorded**, so hammering never extends the wait. Memory stays bounded: each `take` prunes its own key, and a full sweep runs at most once per window.
- **Tests:** module state survives the admin conftest's reload, so a new autouse fixture resets it and pins the budget **off** for the admin suites (route-matrix tests make hundreds of requests as one principal). This test file turns it back on.

- [ ] **Step 1: Write the failing test**

Create `tests/admin_security/test_request_budget.py`:

```python
"""V272-6 (spec A5): per-principal request budget on /api/v1 -- 429 with
Retry-After past it, exempt session door, per-IP for anonymous callers."""
import pytest

from swingbot import config
from swingbot.admin import request_budget as rb


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def budget_on(monkeypatch):
    """The admin conftest pins the budget off; these tests turn it on at 3/60 s."""
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET", 3)
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_WINDOW_S", 60)


def test_the_budget_allows_up_to_the_limit_then_names_the_wait():
    clock = _Clock()
    budget = rb.RequestBudget(3, 60, clock=clock)
    for step in (0, 10, 20):
        clock.now = 1000.0 + step
        assert budget.take("k") is None
    clock.now = 1030.0
    assert budget.take("k") == 30  # the 1000.0 hit leaves the window at 1060
    assert budget.take("other") is None


def test_a_refused_request_does_not_extend_the_wait():
    clock = _Clock()
    budget = rb.RequestBudget(1, 60, clock=clock)
    assert budget.take("k") is None
    for _ in range(5):
        clock.now += 10
        assert budget.take("k") is not None
    clock.now = 1060.0
    assert budget.take("k") is None


def test_the_wait_is_at_least_one_second():
    clock = _Clock()
    budget = rb.RequestBudget(1, 60, clock=clock)
    budget.take("k")
    clock.now = 1059.9
    assert budget.take("k") == 1


def test_idle_keys_are_swept_so_memory_stays_bounded():
    clock = _Clock()
    budget = rb.RequestBudget(5, 60, clock=clock)
    for n in range(100):
        budget.take(f"ip:{n}")
    assert len(budget) == 100
    clock.now += 61
    budget.take("fresh")
    assert len(budget) == 1


def test_reset_forgets_everything():
    budget = rb.RequestBudget(1, 60, clock=_Clock())
    budget.take("k")
    budget.reset()
    assert len(budget) == 0 and budget.take("k") is None


def test_current_budget_follows_the_config(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET", 7)
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_WINDOW_S", 30)
    current = rb.current_budget()
    assert (current.limit, current.window_s) == (7, 30.0)
    assert rb.current_budget() is current  # unchanged config, same instance


def test_budget_key_names_the_principal_or_the_client_ip(admin_app):
    assert rb.budget_key({"role": "admin", "username": "admin", "user_id": None}) == "admin:admin"
    assert rb.budget_key({"role": "viewer", "username": "viewer1", "user_id": 4}) == "viewer:viewer1"
    with admin_app.test_request_context("/api/v1/dashboard",
                                        headers={"CF-Connecting-IP": "203.0.113.7"}):
        assert rb.budget_key(None) == "ip:203.0.113.7"


def test_stream_slots_count_per_key():
    slots = rb.StreamSlots()
    assert slots.acquire("viewer:a", 2) and slots.acquire("viewer:a", 2)
    assert not slots.acquire("viewer:a", 2)
    assert slots.acquire("viewer:b", 2)
    slots.release("viewer:a")
    assert slots.held("viewer:a") == 1
    slots.release("viewer:a")
    slots.release("viewer:a")  # one too many is a no-op
    assert slots.held("viewer:a") == 0 and len(slots) == 1
    slots.reset()
    assert len(slots) == 0


def test_over_budget_is_a_429_with_retry_after(logged_in, budget_on):
    for _ in range(3):
        assert logged_in.get("/api/v1/system/scan").status_code == 200
    response = logged_in.get("/api/v1/system/scan")
    assert response.status_code == 429
    assert response.get_json()["error"]["code"] == "rate_limited"
    assert 1 <= int(response.headers["Retry-After"]) <= 60


def test_the_exempt_paths_are_never_counted(logged_in, budget_on):
    for _ in range(6):
        assert logged_in.get("/api/v1/session").status_code == 200
    assert logged_in.get("/api/v1/system/scan").status_code == 200


def test_the_off_switch_lets_everything_through(logged_in, budget_on, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_ENABLED", False)
    for _ in range(6):
        assert logged_in.get("/api/v1/system/scan").status_code == 200


def test_anonymous_callers_are_budgeted_per_ip(client, budget_on):
    one = {"CF-Connecting-IP": "203.0.113.7"}
    for _ in range(3):
        assert client.get("/api/v1/system/scan", headers=one).status_code == 401
    assert client.get("/api/v1/system/scan", headers=one).status_code == 429
    other = {"CF-Connecting-IP": "198.51.100.9"}
    assert client.get("/api/v1/system/scan", headers=other).status_code == 401


def test_the_admin_conftest_pins_the_budget_off():
    assert config.ADMIN_REQUEST_BUDGET_ENABLED is False
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_request_budget.py`
Expected: collection error, `ImportError: cannot import name 'request_budget' from 'swingbot.admin'`.

- [ ] **Step 3: Write the module**

Create `swingbot/admin/request_budget.py`:

```python
"""Request budget and viewer stream slots (v272, spec A5: availability).

A per-principal sliding budget on /api/v1: ADMIN_REQUEST_BUDGET requests per
ADMIN_REQUEST_BUDGET_WINDOW_S seconds for each signed-in principal, and for
each client address when anonymous. Over budget is a 429 with Retry-After and
the v1 error body (code rate_limited), so the SPA shows its existing retry
state. The api_v1 access hook asks it before the role check. Exempt: the
session door (/api/v1/session -- the login POST has its own limiter) and
/api/v1/health. The defaults are measured (V272-7,
docs/security/request-budget.md).

A viewer also holds at most ADMIN_VIEWER_SSE_MAX of the broker's 8
/api/v1/events streams; events/stream.py claims and releases the slots.

Like login_limiter.LIMITER this state is in-process and valid only while the
admin runs ONE gunicorn worker (deploy/gunicorn.conf.py). A distributed flood
is out of scope (spec: no WAF).

At module level this imports only login_limiter from swingbot.admin (which
imports nothing from it); the app module is reached lazily, as a module
attribute, because the admin tests reload it."""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Mapping
from typing import Callable

from flask import jsonify, request

from swingbot import config
from swingbot.admin import login_limiter

EXEMPT_PATHS: frozenset[str] = frozenset({"/api/v1/session", "/api/v1/health"})
#: Retry-After for a refused viewer stream: EventSource reconnects on its own.
STREAM_RETRY_S = 30


class RequestBudget:
    """Hit timestamps per key over a sliding window, behind one lock."""

    def __init__(self, limit: int, window_s: float,
                 clock: Callable[[], float] = time.monotonic):
        self.limit = max(1, int(limit))
        self.window_s = float(window_s)
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}
        self._swept_at = clock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._hits)

    def _sweep(self, now: float) -> None:
        """Drop every key with no hit inside the window, at most once a window."""
        if now - self._swept_at < self.window_s:
            return
        cutoff = now - self.window_s
        for key in [k for k, stamps in self._hits.items() if stamps[-1] <= cutoff]:
            del self._hits[key]
        self._swept_at = now

    def take(self, key: str) -> int | None:
        """Record one request for `key`: None when allowed, else whole seconds
        until it would be. A refused request is not recorded."""
        with self._lock:
            now = self._clock()
            self._sweep(now)
            stamps = self._hits.setdefault(key, deque())
            cutoff = now - self.window_s
            while stamps and stamps[0] <= cutoff:
                stamps.popleft()
            if len(stamps) >= self.limit:
                return max(1, math.ceil(stamps[0] + self.window_s - now))
            stamps.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


BUDGET = RequestBudget(config.ADMIN_REQUEST_BUDGET, config.ADMIN_REQUEST_BUDGET_WINDOW_S)


def current_budget() -> RequestBudget:
    """BUDGET, rebuilt when the operator changed its Settings values."""
    global BUDGET
    limit = max(1, int(config.ADMIN_REQUEST_BUDGET))
    window_s = float(config.ADMIN_REQUEST_BUDGET_WINDOW_S)
    if (BUDGET.limit, BUDGET.window_s) != (limit, window_s):
        BUDGET = RequestBudget(limit, window_s)
    return BUDGET


def budget_key(principal: Mapping | None) -> str:
    """`<role>:<username>` for a principal; `ip:<client key>` when anonymous."""
    if not principal:
        return f"ip:{login_limiter.client_key()}"
    return f"{principal.get('role')}:{principal.get('username')}"


def enforce_budget():
    """The api_v1 hook's first question: None lets the request on, else the 429."""
    if not config.ADMIN_REQUEST_BUDGET_ENABLED or request.path in EXEMPT_PATHS:
        return None
    from swingbot.admin import app as _app  # module attribute: tests reload app
    wait = current_budget().take(budget_key(_app.resolve_principal()))
    if wait is None:
        return None
    response = jsonify({"error": {"code": "rate_limited",
                                  "message": f"Too many requests. Try again in {wait} s."}})
    response.status_code = 429
    response.headers["Retry-After"] = str(wait)
    return response


class StreamSlots:
    """Open-stream counts per key. Clock-free: a slot lives as long as its stream."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: dict[str, int] = {}

    def __len__(self) -> int:
        with self._lock:
            return len(self._open)

    def acquire(self, key: str, limit: int) -> bool:
        with self._lock:
            held = self._open.get(key, 0)
            if held >= limit:
                return False
            self._open[key] = held + 1
            return True

    def release(self, key: str) -> None:
        with self._lock:
            held = self._open.get(key, 0) - 1
            if held > 0:
                self._open[key] = held
            else:
                self._open.pop(key, None)

    def held(self, key: str) -> int:
        with self._lock:
            return self._open.get(key, 0)

    def reset(self) -> None:
        with self._lock:
            self._open.clear()


VIEWER_STREAMS = StreamSlots()


def reset_all() -> None:
    """Forget every count (tests: the module survives the admin reload)."""
    BUDGET.reset()
    VIEWER_STREAMS.reset()
```

- [ ] **Step 4: Call it from the access hook**

In `swingbot/admin/api_v1/access_hook.py`, change `from swingbot.admin import access` to `from swingbot.admin import access, request_budget`, add `v272: it asks swingbot.admin.request_budget first.` to the module docstring, and replace `enforce_access` with:

```python
@api_v1.before_request
def enforce_access():
    """None lets the request through. v272: the request budget answers first
    (429 + Retry-After, spec A5); then a viewer outside its rights gets 403."""
    limited = request_budget.enforce_budget()
    if limited is not None:
        return limited
    if access.check_access(_app.resolve_principal(), request.method, request.path):
        return None
    return error("forbidden", FORBIDDEN_MESSAGE, 403)
```

- [ ] **Step 5: Reset the state in both conftests**

In `tests/admin/conftest.py`, below `_clear_login_limiter`:

```python
@pytest.fixture(autouse=True)
def _reset_request_budget(monkeypatch):
    """v272: request_budget is NOT in _RELOAD_MODULES, so its BUDGET and
    VIEWER_STREAMS would carry one test's requests and open streams into the
    next. Cleared before and after every admin test. The budget is pinned OFF
    here: route-matrix tests make hundreds of requests as one principal;
    tests/admin_security/test_request_budget.py turns it on itself."""
    from swingbot import config
    from swingbot.admin import request_budget

    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_ENABLED", False)
    request_budget.reset_all()
    yield
    request_budget.reset_all()
```

In `tests/admin_security/conftest.py`, add `_reset_request_budget` to the `from tests.admin.conftest import (...)` list.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_request_budget.py`
Expected: all pass, `0 failed`.
Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_login_limiter.py`
Expected: `0 failed` each.
Run: `python scripts/dev/complexity_gate.py`
Expected: passes.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/request_budget.py swingbot/admin/api_v1/access_hook.py tests/admin/conftest.py tests/admin_security/conftest.py tests/admin_security/test_request_budget.py
git commit -m "feat(admin): per-principal request budget on /api/v1 (V272-6)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-6b: Viewer stream cap on /api/v1/events

**Model:** sonnet — claims and releases a counter around an existing view; the ordering rules are spelled out below.

(Split from V272-6 at write time for the 20 KB task cap; runs after V272-6.)

**Files:**
- Modify: `swingbot/admin/events/stream.py` (imports at `:38-44`; `events()` at `:133-171`)
- Create: `tests/admin_security/test_viewer_stream_slots.py`

**Interfaces:**
- Consumes (V272-6): `request_budget.VIEWER_STREAMS: StreamSlots` (`acquire(key, limit) -> bool`, `release(key)`, `held(key) -> int`, `__len__`), `request_budget.budget_key(principal) -> str`, `request_budget.STREAM_RETRY_S = 30`, the autouse `_reset_request_budget`; (V272-1) `config.ADMIN_VIEWER_SSE_MAX: int` (default 2, max 8); `api_v1.ApiError(code, message, status, headers)`; `broker.EventBroker(watcher_factory=..., progress_reader=..., max_connections=...)`.
- Produces: `stream._claim_viewer_slot(principal: dict | None) -> str | None` (raises `ApiError("rate_limited", ..., 429, {"Retry-After": "30"})`); `stream._release_slot(slot: str | None) -> None`. V272-33 and V272-35 edit `stream.py`'s `_revalidator` and `events()`; they keep the claim → subscribe → `call_on_close` order below.

Ordering rules (stream.py's own: every failure is a JSON response before the stream opens):
1. The slot is claimed in the view body, after `require_auth` and before `broker.subscribe()`. A viewer past `ADMIN_VIEWER_SSE_MAX` gets a 429 with `Retry-After: 30`, rendered by the app's `ApiError` handler.
2. When `broker.subscribe()` raises its own 503 (the cap of 8), the slot is released before re-raising.
3. Otherwise the slot is released through `Response.call_on_close`, which runs when the WSGI server (or the test client) closes the response iterable. That covers a hang-up, a revoked principal ending the generator, and a generator that never started. The generator's own `finally` does **not** release, so nothing is released twice.
4. Only `role == "viewer"` is capped. The admin, and V272-35's token principals, are bounded by the broker's 8 alone.

- [ ] **Step 1: Write the failing test**

Create `tests/admin_security/test_viewer_stream_slots.py`:

```python
"""V272-6b (spec A5): a viewer holds at most ADMIN_VIEWER_SSE_MAX of the
broker's /api/v1/events streams; the slot is freed when the stream closes."""
import pytest

import swingbot.admin.app  # noqa: F401  (must precede the stream import; see test_event_stream)
from swingbot import config
from swingbot.admin import request_budget as rb
from swingbot.admin.events import broker as b
from swingbot.admin.events import stream as s


class _InertWatcher:
    def start(self):
        return self

    def stop(self):
        return None


def _broker(monkeypatch, **kwargs):
    """An inert-watcher broker installed as the process singleton (no Postgres)."""
    made = b.EventBroker(watcher_factory=lambda emit: _InertWatcher(),
                         progress_reader=lambda: None, **kwargs)
    monkeypatch.setattr(b, "_BROKER", made)
    monkeypatch.setattr(s, "get_broker", lambda: made)
    return made


@pytest.fixture
def two_slots(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_VIEWER_SSE_MAX", 2)


def test_a_viewer_holds_at_most_two_streams(viewer_client, monkeypatch, two_slots):
    _broker(monkeypatch)
    client, _row = viewer_client
    first, second = client.get("/api/v1/events"), client.get("/api/v1/events")
    assert (first.status_code, second.status_code) == (200, 200)
    third = client.get("/api/v1/events")
    assert third.status_code == 429
    assert third.get_json()["error"]["code"] == "rate_limited"
    assert third.headers["Retry-After"] == str(rb.STREAM_RETRY_S)
    first.close()  # the browser hung up: its slot is free again
    fourth = client.get("/api/v1/events")
    assert fourth.status_code == 200
    second.close()
    fourth.close()
    assert len(rb.VIEWER_STREAMS) == 0


def test_the_limit_follows_the_setting(viewer_client, monkeypatch):
    _broker(monkeypatch)
    monkeypatch.setattr(config, "ADMIN_VIEWER_SSE_MAX", 1)
    client, _row = viewer_client
    first = client.get("/api/v1/events")
    assert first.status_code == 200
    assert client.get("/api/v1/events").status_code == 429
    first.close()


def test_a_full_broker_gives_the_viewer_slot_back(viewer_client, monkeypatch, two_slots):
    _broker(monkeypatch, max_connections=1)
    client, _row = viewer_client
    first = client.get("/api/v1/events")
    assert first.status_code == 200
    refused = client.get("/api/v1/events")
    assert refused.status_code == 503  # the broker's own cap, not the slot
    assert len(rb.VIEWER_STREAMS) == 1
    assert rb.VIEWER_STREAMS.held(rb.budget_key({"role": "viewer", "username": _row["username"]})) == 1
    first.close()
    assert len(rb.VIEWER_STREAMS) == 0


def test_a_stream_closed_before_its_first_frame_still_frees_the_slot(viewer_client, monkeypatch, two_slots):
    _broker(monkeypatch)
    client, _row = viewer_client
    response = client.get("/api/v1/events")
    assert len(rb.VIEWER_STREAMS) == 1
    response.close()  # never iterated: the generator's finally never ran
    assert len(rb.VIEWER_STREAMS) == 0


def test_the_admin_is_not_slot_capped(logged_in, monkeypatch, two_slots):
    _broker(monkeypatch)
    responses = [logged_in.get("/api/v1/events") for _ in range(3)]
    assert [r.status_code for r in responses] == [200, 200, 200]
    assert len(rb.VIEWER_STREAMS) == 0
    for response in responses:
        response.close()


def test_claim_returns_none_for_everyone_but_a_viewer(admin_app, two_slots):
    with admin_app.test_request_context("/api/v1/events"):
        assert s._claim_viewer_slot(None) is None
        assert s._claim_viewer_slot({"role": "admin", "username": "admin", "user_id": None}) is None
        assert s._claim_viewer_slot({"role": "token_read", "username": "token:abcd"}) is None
    assert len(rb.VIEWER_STREAMS) == 0
    s._release_slot(None)  # a non-viewer release is a no-op
```

`viewer_client` creates an `admin_users` row, so the viewer tests need the shared `swing-db` like every other viewer test (they skip without it). Run `/replicate-prod-db` first if it is not up.

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_viewer_stream_slots.py`
Expected: FAIL — the third viewer stream answers 200, and `stream` has no attribute `_claim_viewer_slot`.

- [ ] **Step 3: Claim and release the slot in `stream.py`**

Change the imports at the top of `swingbot/admin/events/stream.py` to:

```python
from swingbot import config
from swingbot.admin import app as _app  # module, not names: tests reload app
from swingbot.admin import request_budget
from swingbot.admin.api_v1 import ApiError, api_v1, iso
from swingbot.admin.api_v1.auth import require_auth
```

Add above `events()`:

```python
def _claim_viewer_slot(principal: dict | None) -> str | None:
    """v272 A5: a viewer holds at most ADMIN_VIEWER_SSE_MAX of the broker's
    streams. Returns the slot key to release; None for every other principal.
    The 429 is raised here, in the view body, so it is a JSON answer and never
    a stream that opens and then hangs up (the module docstring's rule)."""
    if not principal or principal.get("role") != "viewer":
        return None
    key = request_budget.budget_key(principal)
    limit = int(config.ADMIN_VIEWER_SSE_MAX)
    if request_budget.VIEWER_STREAMS.acquire(key, limit):
        return key
    raise ApiError("rate_limited",
                   f"Too many live connections for this account (limit {limit}).",
                   429, {"Retry-After": str(request_budget.STREAM_RETRY_S)})


def _release_slot(slot: str | None) -> None:
    if slot is not None:
        request_budget.VIEWER_STREAMS.release(slot)
```

In `events()`, replace

```python
    broker = get_broker()
    subscription = broker.subscribe()
```

with

```python
    slot = _claim_viewer_slot(_app.resolve_principal())
    broker = get_broker()
    try:
        subscription = broker.subscribe()
    except ApiError:
        _release_slot(slot)  # the broker's own cap refused: give the slot back
        raise
```

and between `response.headers["X-Accel-Buffering"] = "no"` and `return response` add:

```python
    # v272: released when the server closes the response iterable -- on a
    # hang-up, a revoked principal, or a generator that never started. The
    # generator's finally does not release, so nothing is released twice.
    response.call_on_close(lambda: _release_slot(slot))
```

Append to the docstring's v207 paragraph: `v272: a viewer holds at most ADMIN_VIEWER_SSE_MAX streams (429 + Retry-After past it); the slot is freed when the response closes.`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_viewer_stream_slots.py`
Expected: all pass, `0 failed`.
Run: `python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
Expected: `0 failed` (no existing test opens more than two viewer streams at once; if one does, give it `ADMIN_VIEWER_SSE_MAX` high enough via `monkeypatch.setattr(config, ...)`, with a comment naming V272-6b).
Run: `python scripts/dev/complexity_gate.py`
Expected: passes (`events()` gains one `try`).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/events/stream.py tests/admin_security/test_viewer_stream_slots.py
git commit -m "feat(admin): cap a viewer at ADMIN_VIEWER_SSE_MAX live streams (V272-6b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

