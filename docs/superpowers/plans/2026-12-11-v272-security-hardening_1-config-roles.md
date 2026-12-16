# v272 — Security hardening, part 1: config keys and database roles

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Tasks V272-1, V272-1b and V272-2: internal `.env` Fields that Settings can never show or
write, every v272 config key, the per-process database URL with the owner-only
migration URL. The roles and grant matrix (V272-3, -3b, -3c) live in
`2026-12-11-v272-security-hardening_1b-roles.md`.
All work happens in the plan worktree `.claude/worktrees/v272-security-hardening`.

# Phase A — Config keys and database roles


### Task V272-1: Internal Fields and every v272 config key

**Model:** sonnet — schema rows on an established pattern, plus two mode-table entries and a new suite.

**Files:**
- Modify: `swingbot/config.py` (`Field` dataclass ~:84-106; `Admin UI` Fields after `ADMIN_PREBUILT_VIEWS` ~:1363; `Database` Fields after `DATABASE_URL` ~:2014; `_MODE_VALUES` ~:2101 and `_MODE_FALLBACK` ~:2133)
- Modify: `.env.example` (`# --- Admin UI ---` block ~:627-641, `# --- Database ---` block ~:994-1004)
- Modify: `tests/suites.toml` (new suite after `admin-perf`)
- Create: `tests/admin_security/__init__.py`, `tests/admin_security/conftest.py`, `tests/admin_security/test_internal_fields.py`

**Interfaces:**
- Consumes: nothing (first task).
- Produces: `Field.internal: bool = False`. Fields with attr = key: internal + sensitive password with default `""`: `DATABASE_URL_BOT`, `DATABASE_URL_ADMIN`, `DATABASE_URL_REFRESHER`, `MIGRATE_DATABASE_URL`, `ADMIN_PASSWORD_HASH`, `ADMIN_TOTP_KEY`, `SWINGBOT_API_TOKEN`; internal select `ADMIN_ENV` (`production`/`development`, default `production`, typo → `production`); internal checkbox `ADMIN_COOKIE_SECURE` (default `true`); visible select `ADMIN_CSP_MODE` (`report-only`/`enforce`, default `report-only`, typo → `report-only`), checkbox `ADMIN_REQUEST_BUDGET_ENABLED` (`true`), number `ADMIN_REQUEST_BUDGET` (600), number `ADMIN_REQUEST_BUDGET_WINDOW_S` (60), number `ADMIN_VIEWER_SSE_MAX` (2, max 8). Suite `admin-security` = `tests/admin_security/`, conftest re-exporting `tests/admin`'s fixtures.
- V272-1b (next, same file family) consumes `Field.internal` and produces the `helpers.SETTINGS_*` maps and `_env_line`. Until V272-1b lands, Settings still lists the new internal Fields. V272-1 and V272-1b are committed back to back, before any other task.

- [ ] **Step 1: Write the failing tests**

`tests/admin_security/__init__.py`: empty file.

`tests/admin_security/conftest.py`:

```python
"""Fixtures for the v272 admin security tests (suite `admin-security`).

tests/admin's app, client, sessions and autouse pins are imported, not copied
(precedent: tests/admin_perf/conftest.py). The tests live here because the
admin and admin-core suites sit at their max_tests cap. Later v272 tasks add
autouse resets for module state that survives the admin reload (request
budget, TOTP limiter, epoch cache) here AND in tests/admin/conftest.py."""
from tests.admin.conftest import (  # noqa: F401
    _clear_login_limiter, _fast_password_hash, _pin_admin_refresher_off,
    admin_app, auth, client, logged_in, viewer_client)
```

`tests/admin_security/test_internal_fields.py`:

```python
"""V272-1: the v272 keys and the internal flag on the config schema.

An internal Field (role database URLs, admin password hash, TOTP key, API
token, ADMIN_ENV, ADMIN_COOKIE_SECURE) is read from .env like any other but
the admin UI never shows, exports, imports or writes it (V272-1b)."""
from swingbot import config

INTERNAL = {
    "DATABASE_URL_BOT", "DATABASE_URL_ADMIN", "DATABASE_URL_REFRESHER",
    "MIGRATE_DATABASE_URL", "ADMIN_PASSWORD_HASH", "ADMIN_TOTP_KEY",
    "SWINGBOT_API_TOKEN", "ADMIN_ENV", "ADMIN_COOKIE_SECURE",
}
VISIBLE = ("ADMIN_CSP_MODE", "ADMIN_REQUEST_BUDGET_ENABLED", "ADMIN_REQUEST_BUDGET",
           "ADMIN_REQUEST_BUDGET_WINDOW_S", "ADMIN_VIEWER_SSE_MAX")


def _by_key():
    return {f.key: f for f in config.FIELDS}


def test_a_field_is_not_internal_unless_it_says_so():
    assert config.Field("X", "X", "S", "x").internal is False


def test_the_internal_set_is_exactly_the_v272_keys():
    assert {f.key for f in config.FIELDS if f.internal} == INTERNAL


def test_internal_secrets_are_masked_password_fields_with_empty_defaults():
    by_key = _by_key()
    for key in INTERNAL - {"ADMIN_ENV", "ADMIN_COOKIE_SECURE"}:
        f = by_key[key]
        assert (f.type, f.sensitive, f.default, f.attr) == ("password", True, "", key)


def test_the_operational_switches_stay_visible():
    by_key = _by_key()
    for key in VISIBLE:
        assert not by_key[key].internal, key


def test_admin_env_falls_back_to_production_on_a_typo():
    f = _by_key()["ADMIN_ENV"]
    assert config._cast(f, f.default) == "production"
    assert config._cast(f, "dev") == "production"
    assert config._cast(f, "Development") == "development"


def test_csp_mode_falls_back_to_report_only_on_a_typo():
    f = _by_key()["ADMIN_CSP_MODE"]
    assert config._cast(f, "strict") == "report-only"
    assert config._cast(f, "ENFORCE") == "enforce"


def test_the_cookie_is_secure_by_default():
    f = _by_key()["ADMIN_COOKIE_SECURE"]
    assert config._cast(f, f.default) is True
    assert config._cast(f, "false") is False


def test_the_budget_numbers_and_their_bounds():
    by_key = _by_key()
    assert config._cast(by_key["ADMIN_REQUEST_BUDGET"], by_key["ADMIN_REQUEST_BUDGET"].default) == 600
    assert config._cast(by_key["ADMIN_REQUEST_BUDGET_WINDOW_S"], "60") == 60
    assert (by_key["ADMIN_VIEWER_SSE_MAX"].default, by_key["ADMIN_VIEWER_SSE_MAX"].max) == ("2", 8)
    assert config._cast(by_key["ADMIN_REQUEST_BUDGET_ENABLED"], "true") is True


def test_each_section_stays_one_contiguous_run():
    """helpers groups FIELDS with itertools.groupby: a new Field placed away
    from its section's run would split the section in the Settings form."""
    sections = [f.section for f in config.FIELDS]
    runs = [s for i, s in enumerate(sections) if i == 0 or sections[i - 1] != s]
    assert len(runs) == len(set(runs))


def test_secret_values_are_masked_in_the_startup_log(monkeypatch, caplog):
    monkeypatch.setattr(config, "ADMIN_TOTP_KEY", "not-a-real-key-123")
    monkeypatch.setattr(config, "DATABASE_URL_ADMIN", "postgresql+psycopg://a:pw-xyz@db/s")
    with caplog.at_level("INFO"):
        config.log_startup_config()
    assert "not-a-real-key-123" not in caplog.text
    assert "pw-xyz" not in caplog.text
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Expected: FAIL. `Field` has no `internal` argument, and `ADMIN_ENV` is not in `config.FIELDS`. If the runner reports the directory unowned, add the suite (Step 5) first.

- [ ] **Step 3: Add the flag and the Fields in `swingbot/config.py`**

In `class Field`, after `hot_reloadable`:

```python
    # v272: read from .env like any Field, but never shown, exported, imported or
    # written by the admin UI; a save writes its existing line back unchanged.
    internal: bool = False
```

After the `ADMIN_PREBUILT_VIEWS` Field (inside the contiguous `Admin UI` run):

```python
    # --- v272 security (internal Fields are invisible to Settings) ---
    Field("ADMIN_ENV", "ADMIN_ENV", "Admin UI", "Admin environment",
          type="select", default="production", options=["production", "development"],
          hot_reloadable=False, internal=True,
          help="v272. 'development' only on a local instance: it allows the plaintext "
               "ADMIN_PASSWORD fallback. Edited in .env, never in Settings."),
    Field("ADMIN_COOKIE_SECURE", "ADMIN_COOKIE_SECURE", "Admin UI", "Secure session cookie",
          type="checkbox", default="true", hot_reloadable=False, internal=True,
          help="v272. false only for plain-HTTP localhost. Edited in .env, never in Settings."),
    Field("ADMIN_PASSWORD_HASH", "ADMIN_PASSWORD_HASH", "Admin UI", "Admin password hash",
          type="password", sensitive=True, hot_reloadable=False, internal=True,
          help="v272. werkzeug scrypt hash; written only by scripts/ops/set_admin_password.py."),
    Field("ADMIN_TOTP_KEY", "ADMIN_TOTP_KEY", "Admin UI", "Admin 2FA encryption key",
          type="password", sensitive=True, internal=True,
          help="v272. Fernet key for the stored TOTP secret; rotated by scripts/ops/rotate_totp_key.py."),
    Field("SWINGBOT_API_TOKEN", "SWINGBOT_API_TOKEN", "Admin UI", "Scripts' API token",
          type="password", sensitive=True, internal=True,
          help="v272. Bearer token the ops and dev scripts send; minted in Settings -> Security."),
    Field("ADMIN_CSP_MODE", "ADMIN_CSP_MODE", "Admin UI", "Content-Security-Policy mode",
          type="select", default="report-only", options=["report-only", "enforce"],
          help="v272. report-only sends Content-Security-Policy-Report-Only; enforce blocks. "
               "Rollback switch for a blanked page. Read per response."),
    Field("ADMIN_REQUEST_BUDGET_ENABLED", "ADMIN_REQUEST_BUDGET_ENABLED", "Admin UI",
          "Request budget on", type="checkbox", default="true",
          help="v272. Off switch for the per-principal /api/v1 request budget."),
    Field("ADMIN_REQUEST_BUDGET", "ADMIN_REQUEST_BUDGET", "Admin UI", "Request budget (requests)",
          type="number", default="600", min=1, max=100000, step=1,
          help="v272. Requests one principal (anonymous: one IP) may make per window."),
    Field("ADMIN_REQUEST_BUDGET_WINDOW_S", "ADMIN_REQUEST_BUDGET_WINDOW_S", "Admin UI",
          "Request budget window (s)", type="number", default="60", min=1, max=3600, step=1,
          help="v272. Sliding window of the request budget, in seconds."),
    Field("ADMIN_VIEWER_SSE_MAX", "ADMIN_VIEWER_SSE_MAX", "Admin UI", "Viewer live streams",
          type="number", default="2", min=1, max=8, step=1,
          help="v272. Concurrent /api/v1/events streams per viewer, of the broker's 8."),
```

After the `DATABASE_URL` Field:

```python
    Field("DATABASE_URL_BOT", "DATABASE_URL_BOT", "Database", "Bot role URL",
          type="password", sensitive=True, hot_reloadable=False, internal=True,
          help="v272. swingbot_bot's URL for the bot container; empty = DATABASE_URL."),
    Field("DATABASE_URL_ADMIN", "DATABASE_URL_ADMIN", "Database", "Admin role URL",
          type="password", sensitive=True, hot_reloadable=False, internal=True,
          help="v272. swingbot_admin's URL for the admin container; empty = DATABASE_URL."),
    Field("DATABASE_URL_REFRESHER", "DATABASE_URL_REFRESHER", "Database", "Refresher role URL",
          type="password", sensitive=True, hot_reloadable=False, internal=True,
          help="v272. swingbot_bot's URL for the refresher container; empty = DATABASE_URL."),
    Field("MIGRATE_DATABASE_URL", "MIGRATE_DATABASE_URL", "Database", "Migration (owner) URL",
          type="password", sensitive=True, hot_reloadable=False, internal=True,
          help="v272. The schema owner's URL, read only by alembic and apply_db_roles.py; "
               "empty = DATABASE_URL."),
```

In `_MODE_VALUES` add `"ADMIN_ENV": ("production", "development"),` and `"ADMIN_CSP_MODE": ("report-only", "enforce"),`. In `_MODE_FALLBACK` add `"ADMIN_ENV": "production", "ADMIN_CSP_MODE": "report-only",` under the comment `# v272: a typo must never relax security.`

- [ ] **Step 4: `.env.example` rows**

After `ADMIN_PREBUILT_VIEWS=on`:

```bash
# v272: production refuses to start the admin without ADMIN_PASSWORD_HASH
# (scripts/ops/set_admin_password.py). development = a local instance only.
ADMIN_ENV=production
# false only for plain-HTTP localhost.
ADMIN_COOKIE_SECURE=true
# Internal: never shown or written by Settings. Set by the ops scripts.
ADMIN_PASSWORD_HASH=
ADMIN_TOTP_KEY=
SWINGBOT_API_TOKEN=
# v272: report-only first, enforce once a deploy shows no violations.
ADMIN_CSP_MODE=report-only
ADMIN_REQUEST_BUDGET_ENABLED=true
ADMIN_REQUEST_BUDGET=600
ADMIN_REQUEST_BUDGET_WINDOW_S=60
ADMIN_VIEWER_SSE_MAX=2
```

After the `DATABASE_URL=` line:

```bash

# v272: per-process least-privilege URLs (deploy/db/roles.sql). Empty = DATABASE_URL.
# MIGRATE_DATABASE_URL is the schema owner, used only by alembic and apply_db_roles.py.
DATABASE_URL_BOT=
DATABASE_URL_ADMIN=
DATABASE_URL_REFRESHER=
MIGRATE_DATABASE_URL=
```

- [ ] **Step 5: The suite**

In `tests/suites.toml`, after the `[suites.admin-perf]` block:

```toml
[suites.admin-security]
description = "v272 admin security: internal fields, headers, request budget, password hash, TOTP, tokens, security events"
paths = ["tests/admin_security/"]
```

- [ ] **Step 6: Run the tests and the guards**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`, then `python scripts/dev/testrun.py file tests/dev/test_suites.py`, then `python scripts/dev/testrun.py file tests/infra/test_events_config.py`
Expected: PASS (0 failed, 0 xfailed).

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example tests/suites.toml tests/admin_security/__init__.py tests/admin_security/conftest.py tests/admin_security/test_internal_fields.py
git commit -m "feat(v272): every v272 config key and the internal flag; admin-security suite

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-1b: Settings, export and import never touch an internal Field

**Model:** sonnet — three admin helpers re-pointed at filtered maps; the byte-identical contract and the complexity budget are spelled out below.

**Files:**
- Modify: `swingbot/admin/helpers.py` (:43-44 maps, `_build_env_text` :60-97, `_changed_non_hot_reloadable_fields` :126, `settings_diff` :140, `build_settings_export_text` :193, `import_env_text` :213-261)
- Modify: `swingbot/admin/api_v1/system.py` (`_fields_by_key` :54, `_settings_document` :93, `_effective_form` :184)
- Create: `tests/admin_security/test_internal_fields_settings.py`

**Interfaces:**
- Consumes: `Field.internal` and the v272 Fields (V272-1); the `admin-security` suite and its conftest (V272-1).
- Produces: `helpers.SETTINGS_FIELDS_BY_SECTION: list[tuple[str, list[Field]]]`, `helpers.SETTINGS_FIELDS_BY_KEY: dict[str, Field]`, `helpers._env_line(f: Field, value: str) -> str` (internal → `KEY='value'` with `\` and `'` escaped; others → `KEY=value`). V272-25's `set_admin_password.rewrite_env_line` writes the same single-quoted shape, so a later Settings save keeps the line byte-identical.

**The contract.** `FIELDS_BY_SECTION` / `FIELDS_BY_KEY` keep every Field because they write `.env`. The `SETTINGS_*` maps drop internal Fields, and every Settings, preview, save, export and import path reads them. On a save or an import an internal key is written back only when it was already in the file, as `_env_line(f, existing[key])`; its value never comes from a form or a pasted file. A value already single-quoted in `.env` comes back byte-identical. python-dotenv expands `${NAME}` even inside single quotes, so a value containing `${` is the only one that does not round-trip. None of the v272 secrets (scrypt hash, Fernet key, URL, `sb_` token) contains `${`.

- [ ] **Step 1: Write the failing tests**

`tests/admin_security/test_internal_fields_settings.py`:

```python
"""V272-1b: Settings, preview, save, export and import never touch an internal
Field; a save or import leaves its .env line byte-identical, quotes included."""
import io

import pytest
from dotenv import dotenv_values

from tests.admin.api_v1_contract import assert_error
from tests.admin_security.test_internal_fields import INTERNAL

SECRET_LINES = [
    "ADMIN_PASSWORD_HASH='scrypt:32768:8:1$c2FsdA$aGFzaA'",
    "DATABASE_URL_BOT='postgresql+psycopg://swingbot_bot:pw@db:5432/swingbot'",
    "ADMIN_TOTP_KEY='ab\\'c\\\\d'",
    "ADMIN_ENV='development'",
]


@pytest.fixture(autouse=True)
def no_restart_signal(admin_app, monkeypatch):
    """After admin_app's reload. raising=False: V272-9 deletes the helper."""
    from swingbot.admin import helpers
    monkeypatch.setattr(helpers, "_hot_reload_bot_container",
                        lambda: (True, "reloaded"), raising=False)


@pytest.fixture
def env_file(admin_app, tmp_path):
    from swingbot.admin import helpers
    path = tmp_path / ".env"
    assert helpers.ENV_PATH == str(path), "a write here would hit the real .env"

    def _write(lines):
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    _write.path = path
    _write.lines = lambda: path.read_text(encoding="utf-8").splitlines()
    return _write


def test_the_settings_maps_hold_every_field_but_the_internal_ones(admin_app):
    from swingbot.admin import helpers
    settings_keys = set(helpers.SETTINGS_FIELDS_BY_KEY)
    assert not settings_keys & INTERNAL
    assert settings_keys | INTERNAL == set(helpers.FIELDS_BY_KEY)
    assert {f.key for _, fs in helpers.SETTINGS_FIELDS_BY_SECTION for f in fs} == settings_keys
    assert all(fs for _, fs in helpers.SETTINGS_FIELDS_BY_SECTION)


def test_the_settings_document_never_shows_an_internal_field(logged_in, env_file):
    env_file(SECRET_LINES)
    body = logged_in.get("/api/v1/system/settings").get_json()
    keys = {f["key"] for s in body["sections"] for f in s["fields"]}
    assert not keys & INTERNAL
    assert {"ADMIN_CSP_MODE", "ADMIN_REQUEST_BUDGET", "ADMIN_VIEWER_SSE_MAX"} <= keys


@pytest.mark.parametrize("key", sorted(INTERNAL))
def test_a_save_naming_an_internal_field_is_refused(logged_in, env_file, key):
    env_file(SECRET_LINES)
    before = env_file.path.read_bytes()
    response = logged_in.put("/api/v1/system/settings", json={"settings": {key: "x"}})
    assert_error(response, "invalid", 400)
    assert env_file.path.read_bytes() == before


def test_a_save_keeps_every_internal_line_byte_identical(logged_in, env_file):
    env_file(SECRET_LINES + ["DASHBOARD_REFRESH_SECONDS=10"])
    response = logged_in.put("/api/v1/system/settings",
                             json={"settings": {"DASHBOARD_REFRESH_SECONDS": "12"}})
    assert response.status_code == 200
    lines = env_file.lines()
    for line in SECRET_LINES:
        assert lines.count(line) == 1, line
    assert "DASHBOARD_REFRESH_SECONDS=12" in lines


def test_a_save_adds_no_internal_key_the_file_lacked(logged_in, env_file):
    env_file(["DASHBOARD_REFRESH_SECONDS=10"])
    logged_in.put("/api/v1/system/settings", json={"settings": {"DASHBOARD_REFRESH_SECONDS": "12"}})
    written = {line.split("=", 1)[0] for line in env_file.lines() if "=" in line}
    assert not written & INTERNAL


def test_the_preview_never_names_an_internal_field(logged_in, env_file):
    """ADMIN_COOKIE_SECURE is a checkbox: absent from a form it would read as
    unchecked and manufacture a true->false diff if the diff still saw it."""
    env_file(SECRET_LINES + ["ADMIN_COOKIE_SECURE='true'"])
    body = logged_in.post("/api/v1/system/settings/preview",
                          json={"settings": {"DASHBOARD_REFRESH_SECONDS": "12"}}).get_json()
    assert not {d["key"] for d in body["diff"]} & INTERNAL


def test_export_omits_every_internal_field(logged_in, env_file):
    env_file(SECRET_LINES + ["ADMIN_COOKIE_SECURE='false'"])
    text = logged_in.get("/api/v1/system/settings/export").get_data(as_text=True)
    assert not set(dotenv_values(stream=io.StringIO(text))) & INTERNAL


def test_import_cannot_write_an_internal_field(logged_in, env_file):
    env_file(SECRET_LINES)
    body = logged_in.post("/api/v1/system/settings/import", json={
        "text": "ADMIN_PASSWORD_HASH=evil\nADMIN_ENV=development\nLOG_LEVEL=DEBUG\n"}).get_json()
    assert body["applied"] == 1
    assert set(body["unknown_keys"]) == {"ADMIN_PASSWORD_HASH", "ADMIN_ENV"}
    lines = env_file.lines()
    for line in SECRET_LINES:
        assert lines.count(line) == 1, line


def test_import_adds_no_internal_key_the_file_lacked(logged_in, env_file):
    env_file(["LOG_LEVEL=INFO"])
    logged_in.post("/api/v1/system/settings/import", json={"text": "LOG_LEVEL=DEBUG\n"})
    written = {line.split("=", 1)[0] for line in env_file.lines() if "=" in line}
    assert not written & INTERNAL


def test_env_line_quotes_internal_values_and_round_trips(admin_app):
    from swingbot.admin import helpers
    f = helpers.FIELDS_BY_KEY["ADMIN_TOTP_KEY"]
    for value in ["plain", "ab'c", "back\\slash", "scrypt:1$a$b", ""]:
        line = helpers._env_line(f, value)
        assert dotenv_values(stream=io.StringIO(line + "\n"))["ADMIN_TOTP_KEY"] == value
    assert helpers._env_line(helpers.FIELDS_BY_KEY["LOG_LEVEL"], "INFO") == "LOG_LEVEL=INFO"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields_settings.py`
Expected: FAIL. `helpers.SETTINGS_FIELDS_BY_KEY` does not exist, and the document lists `ADMIN_ENV`.

- [ ] **Step 3: Route every Settings path through the `SETTINGS_*` maps in `swingbot/admin/helpers.py`**

Below `FIELDS_BY_KEY` (:44):

```python
# v272: what the admin UI may show, export, import or write. Internal Fields
# stay in FIELDS_BY_* (the .env writers need them) and nowhere else.
SETTINGS_FIELDS_BY_SECTION = [(section, [f for f in fields if not f.internal])
                              for section, fields in FIELDS_BY_SECTION
                              if any(not f.internal for f in fields)]
SETTINGS_FIELDS_BY_KEY = {k: f for k, f in FIELDS_BY_KEY.items() if not f.internal}


def _env_line(f, value: str) -> str:
    """One .env line. Internal values are single-quoted, so docker compose and
    python-dotenv leave a `$` in a hash alone; `\\` and `'` are escaped, which
    python-dotenv decodes back. A `${` inside is still expanded by dotenv."""
    if not f.internal:
        return f"{f.key}={value}"
    escaped = str(value).replace("\\", "\\\\").replace("'", "\\'")
    return f"{f.key}='{escaped}'"


def _internal_lines(fields, existing: dict) -> list[str]:
    """The section's internal keys, only those already in the file, as they were."""
    return [_env_line(f, existing[f.key]) for f in fields if f.internal and f.key in existing]


def _plain_lines(fields, values: dict) -> list[str]:
    return [_env_line(f, values.get(f.key, f.default)) for f in fields if not f.internal]


def _form_lines(fields, form, existing: dict) -> list[str]:
    lines = []
    for f in fields:
        if f.internal:
            continue
        if f.type == "checkbox":
            value = "true" if form.get(f.key) == "on" else "false"
        else:
            value = form.get(f.key, "")
            if value == "" and f.key in existing:
                # Blank means "no change", for a secret in particular.
                value = existing[f.key]
        lines.append(f"{f.key}={value}")
    return lines
```

In `_build_env_text`, replace the whole per-field `for f in fields:` loop inside `for section, fields in FIELDS_BY_SECTION:` with:

```python
    for section, fields in FIELDS_BY_SECTION:
        lines.append(f"# --- {section} ---")
        lines.extend(_form_lines(fields, form, existing))
        lines.extend(_internal_lines(fields, existing))
        lines.append("")
```

`known_keys = set(FIELDS_BY_KEY)` stays, so an internal key is never also dumped into the leftover block.

In `_changed_non_hot_reloadable_fields` and `settings_diff`, change `for f in config.FIELDS:` to `for f in SETTINGS_FIELDS_BY_KEY.values():`.

In `build_settings_export_text`, change the generator's filter to `for f in config.FIELDS if not f.sensitive and not f.internal`.

`import_env_text` is at C 14 and must not gain a branch. Change `f = FIELDS_BY_KEY.get(key)` to `f = SETTINGS_FIELDS_BY_KEY.get(key)`. Then replace the writer's inner loop

```python
        for f in fields:
            lines.append(f"{f.key}={new_values.get(f.key, f.default)}")
```

with

```python
        lines.extend(_plain_lines(fields, new_values))
        lines.extend(_internal_lines(fields, existing))
```

The leftover filter keeps `FIELDS_BY_KEY`. The loop's branch goes, so the function drops to 13.

- [ ] **Step 4: Point `swingbot/admin/api_v1/system.py` at the Settings maps**

```python
def _fields_by_key() -> dict:
    from swingbot.admin.helpers import SETTINGS_FIELDS_BY_KEY
    return SETTINGS_FIELDS_BY_KEY
```

In `_settings_document`, import `SETTINGS_FIELDS_BY_SECTION` in place of `FIELDS_BY_SECTION` and iterate `for section, fields in SETTINGS_FIELDS_BY_SECTION`. In `_effective_form`, change `for f in config.FIELDS:` to `for f in _fields_by_key().values():`. `_validate` (D 21) is unchanged: it already refuses any key `_fields_by_key()` lacks, which now includes every internal key.

- [ ] **Step 5: Run the tests and the neighbours**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields_settings.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py`, then `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Expected: PASS (0 failed, 0 xfailed).

Run: `python scripts/dev/complexity_gate.py`
Expected: no function at or above 15; `import_env_text` no worse than its baseline.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/helpers.py swingbot/admin/api_v1/system.py tests/admin_security/test_internal_fields_settings.py
git commit -m "feat(v272): Settings, export and import never show or write an internal Field

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-2: Per-process database URL and the migration URL

**Model:** opus — changes what every database reader connects as, at import and on every hot reload; a slip logs a password or migrates as a role without `CREATE`.

**Files:**
- Modify: `swingbot/config.py` (imports :34-38; the `DATABASE_URL` Field ~:2014 now populates attr `PLAIN_DATABASE_URL`; new resolver block just above `def _apply_env` ~:2241; `_apply_env` gains one call before `return changed`)
- Modify: `swingbot/core/db/migrations/env.py` (whole file, 50 lines)
- Create: `tests/infra/test_role_database_url.py`

**Interfaces:**
- Consumes: the Fields `DATABASE_URL_BOT`, `DATABASE_URL_ADMIN`, `DATABASE_URL_REFRESHER`, `MIGRATE_DATABASE_URL` (V272-1); `config.PROCESS_ROLE` (`_process_role`, :75-78, from `SWINGBOT_CONTAINER`).
- Produces: `config.ROLE_DATABASE_URL_KEYS: dict[str, str]` (`{"bot": "DATABASE_URL_BOT", "admin": "DATABASE_URL_ADMIN", "refresher": "DATABASE_URL_REFRESHER"}`); `config.role_database_url(role: str, values: Mapping[str, str]) -> str` (pure; an empty or blank role URL, or a role not in the map such as `local`, falls back to `values["DATABASE_URL"]`); `config.PLAIN_DATABASE_URL: str` (the `.env` `DATABASE_URL` as written); `config.DATABASE_URL` = the resolved URL after `_apply_env()`, and so after import and every `reload()`; `config.migration_database_url() -> str` (`MIGRATE_DATABASE_URL` stripped, else `PLAIN_DATABASE_URL`); `migrations/env.py::migration_url() -> str` (returns `config.migration_database_url()`). V272-3's `apply_db_roles.py` reads `config.migration_database_url()` too, so the two owner URLs cannot drift.

**Why the Field's attr moves.** `_apply_env` records `{attr: (old, new)}`, and `reload()` masks a change only when it finds a Field with that attr. If the `DATABASE_URL` Field still populated `DATABASE_URL`, every reload with a role URL set would flip the global from resolved to plain and back. Worse, the resolver's own write has no Field, so `reload()` would log it unmasked. So the Field (key still `DATABASE_URL`, so `.env`, `.env.example` and Settings are unchanged) now populates `PLAIN_DATABASE_URL`. The resolver writes `DATABASE_URL` outside `changed`, so the resolved URL is never logged. The role Fields and `PLAIN_DATABASE_URL` are `sensitive`, so their own changes log as `***`.

**Readers.** `engine.get_engine` (:91), `side_engine._url` (:115) and `notify.listen` (:113) read `config.DATABASE_URL` at call time, so they pick up the resolved URL with no edit. Tests that `monkeypatch.setattr(config, "DATABASE_URL", ...)` (tests/db/conftest.py `store_db`, tests/infra/test_state_db.py and others) keep working: they patch the global the readers read. Compose `environment:` cannot carry the role URLs because `load_dotenv(override=True)` lets `.env` win (spec, Contradictions 12). They live in `.env`, and `SWINGBOT_CONTAINER` picks one.

**Migrations.** `migration_url()` is the owner URL. When it equals `config.DATABASE_URL` (no role URLs, which covers every test and every pre-rollout deploy), the online path keeps today's `get_engine()` pool. Otherwise it opens its own `NullPool` engine on the owner URL. In a container the app engine carries the process role's URL, which has no `CREATE`. The test hook `cfg.attributes["connection"]` stays first and unchanged. No test runs alembic online without it (`git grep -n 'attributes\["connection"\]' tests` lists them all).

- [ ] **Step 1: Write the failing tests**

`tests/infra/test_role_database_url.py`:

```python
"""V272-2: each container connects as its own role; migrations as the owner.

config.DATABASE_URL resolves per PROCESS_ROLE (SWINGBOT_CONTAINER) to that
role's URL, falling back to the plain DATABASE_URL, so tests and every
pre-rollout deploy run exactly as before. No database needed."""
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[2]
PLAIN = "postgresql+psycopg://swingbot:owner-pw@db:5432/swingbot"
BOT = "postgresql+psycopg://swingbot_bot:bot-pw@db:5432/swingbot"
ADMIN = "postgresql+psycopg://swingbot_admin:admin-pw@db:5432/swingbot"
OWNER = "postgresql+psycopg://swingbot:migrate-pw@db:5432/swingbot"
_ATTRS = ("DATABASE_URL", "PLAIN_DATABASE_URL", "DATABASE_URL_BOT", "DATABASE_URL_ADMIN",
          "DATABASE_URL_REFRESHER", "MIGRATE_DATABASE_URL", "PROCESS_ROLE")


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    """_apply_env rewrites module globals; give every touched one back."""
    for attr in _ATTRS:
        monkeypatch.setattr(config, attr, getattr(config, attr))


@pytest.mark.parametrize("role,values,expected", [
    ("bot", {"DATABASE_URL": PLAIN, "DATABASE_URL_BOT": BOT}, BOT),
    ("admin", {"DATABASE_URL": PLAIN, "DATABASE_URL_ADMIN": ADMIN}, ADMIN),
    ("refresher", {"DATABASE_URL": PLAIN, "DATABASE_URL_REFRESHER": BOT}, BOT),
    ("admin", {"DATABASE_URL": PLAIN, "DATABASE_URL_ADMIN": ""}, PLAIN),
    ("admin", {"DATABASE_URL": PLAIN, "DATABASE_URL_ADMIN": "   "}, PLAIN),
    ("admin", {"DATABASE_URL": PLAIN}, PLAIN),
    ("admin", {"DATABASE_URL": PLAIN, "DATABASE_URL_BOT": BOT}, PLAIN),
    ("local", {"DATABASE_URL": PLAIN, "DATABASE_URL_BOT": BOT, "DATABASE_URL_ADMIN": ADMIN}, PLAIN),
    ("bot", {"DATABASE_URL": ""}, ""),
])
def test_role_database_url_picks_the_role_url_or_falls_back(role, values, expected):
    assert config.role_database_url(role, values) == expected


def test_the_role_map_names_the_three_containers():
    assert config.ROLE_DATABASE_URL_KEYS == {
        "bot": "DATABASE_URL_BOT", "admin": "DATABASE_URL_ADMIN",
        "refresher": "DATABASE_URL_REFRESHER"}


def test_the_database_url_field_populates_the_plain_global():
    f = next(f for f in config.FIELDS if f.key == "DATABASE_URL")
    assert (f.attr, f.sensitive) == ("PLAIN_DATABASE_URL", True)
    assert all(f.attr != "DATABASE_URL" for f in config.FIELDS)


def test_apply_env_resolves_the_admin_container_to_its_role(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", PLAIN)
    monkeypatch.setenv("DATABASE_URL_ADMIN", ADMIN)
    monkeypatch.setattr(config, "PROCESS_ROLE", "admin")
    changed = config._apply_env()
    assert config.DATABASE_URL == ADMIN
    assert config.PLAIN_DATABASE_URL == PLAIN
    assert "DATABASE_URL" not in changed  # the resolved URL is never logged


def test_apply_env_falls_back_when_the_role_url_is_empty(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", PLAIN)
    monkeypatch.setenv("DATABASE_URL_BOT", "")
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot")
    config._apply_env()
    assert config.DATABASE_URL == PLAIN


def test_a_second_apply_reports_no_database_change(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", PLAIN)
    monkeypatch.setenv("DATABASE_URL_BOT", BOT)
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot")
    config._apply_env()
    changed = config._apply_env()
    assert not {"DATABASE_URL", "PLAIN_DATABASE_URL", "DATABASE_URL_BOT"} & set(changed)
    assert config.DATABASE_URL == BOT


def test_the_side_engine_reads_the_resolved_url(monkeypatch):
    from swingbot.core.db import side_engine
    monkeypatch.setenv("DATABASE_URL", PLAIN)
    monkeypatch.setenv("DATABASE_URL_ADMIN", ADMIN)
    monkeypatch.setattr(config, "PROCESS_ROLE", "admin")
    config._apply_env()
    assert side_engine._url() == ADMIN


@pytest.mark.parametrize("migrate,expected", [(OWNER, OWNER), ("", PLAIN), ("  ", PLAIN)])
def test_the_migration_url_is_the_owner_or_the_plain_url(monkeypatch, migrate, expected):
    monkeypatch.setattr(config, "MIGRATE_DATABASE_URL", migrate)
    monkeypatch.setattr(config, "PLAIN_DATABASE_URL", PLAIN)
    monkeypatch.setattr(config, "DATABASE_URL", ADMIN)
    assert config.migration_database_url() == expected


class _Captured(Exception):
    pass


def _run_alembic_online(monkeypatch):
    """Run env.py online with both engine doors replaced by a recorder."""
    import sqlalchemy
    from alembic.command import upgrade
    from alembic.config import Config

    from swingbot.core.db import engine

    def _fake_create_engine(url, **_kw):
        raise _Captured(str(url))

    def _fake_get_engine():
        raise _Captured("app-engine")

    monkeypatch.setattr(sqlalchemy, "create_engine", _fake_create_engine)
    monkeypatch.setattr(engine, "get_engine", _fake_get_engine)
    with pytest.raises(_Captured) as caught:
        upgrade(Config(str(REPO / "alembic.ini")), "head")
    return str(caught.value)


def test_alembic_runs_as_the_owner_when_a_migrate_url_is_set(monkeypatch):
    monkeypatch.setattr(config, "MIGRATE_DATABASE_URL", OWNER)
    monkeypatch.setattr(config, "PLAIN_DATABASE_URL", PLAIN)
    monkeypatch.setattr(config, "DATABASE_URL", BOT)
    assert _run_alembic_online(monkeypatch) == OWNER


def test_alembic_keeps_the_app_engine_with_one_role(monkeypatch):
    monkeypatch.setattr(config, "MIGRATE_DATABASE_URL", "")
    monkeypatch.setattr(config, "PLAIN_DATABASE_URL", PLAIN)
    monkeypatch.setattr(config, "DATABASE_URL", PLAIN)
    assert _run_alembic_online(monkeypatch) == "app-engine"


def test_alembic_never_migrates_as_a_role_url(monkeypatch):
    """Role URLs set but MIGRATE_DATABASE_URL empty: the plain (owner) URL, not
    the container's role, whose missing CREATE would fail the upgrade."""
    monkeypatch.setattr(config, "MIGRATE_DATABASE_URL", "")
    monkeypatch.setattr(config, "PLAIN_DATABASE_URL", PLAIN)
    monkeypatch.setattr(config, "DATABASE_URL", BOT)
    assert _run_alembic_online(monkeypatch) == PLAIN
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_role_database_url.py`
Expected: FAIL. `config.role_database_url` does not exist and `config.PLAIN_DATABASE_URL` is missing; the alembic tests see `"app-engine"` everywhere.

- [ ] **Step 3: Implement the resolver in `swingbot/config.py`**

Imports (after `import os`): `from collections.abc import Mapping`.

The `DATABASE_URL` Field: change only its attr, from `"DATABASE_URL"` to `"PLAIN_DATABASE_URL"`, and append to its help: `" v272: the URL as written; each container connects through DATABASE_URL_<ROLE> when set."`

Just above `def _apply_env() -> dict:`:

```python
# v272 A3: each container connects as its own least-privilege role. The plain
# DATABASE_URL Field fills PLAIN_DATABASE_URL; DATABASE_URL, which every reader
# uses (engine, side engine, notify), is resolved from it per PROCESS_ROLE.
# Not compose `environment:`: load_dotenv(override=True) lets .env win.
ROLE_DATABASE_URL_KEYS = {
    "bot": "DATABASE_URL_BOT",
    "admin": "DATABASE_URL_ADMIN",
    "refresher": "DATABASE_URL_REFRESHER",
}


def role_database_url(role: str, values: Mapping[str, str]) -> str:
    """The URL `role` connects with: its own, else the plain DATABASE_URL."""
    own = str(values.get(ROLE_DATABASE_URL_KEYS.get(role, "")) or "").strip()
    return own or str(values.get("DATABASE_URL") or "")


def _resolve_database_url() -> None:
    """Set DATABASE_URL for this process. Deliberately outside `changed`: the
    resolved URL has no Field, so reload() could not mask it in its log."""
    g = globals()
    values = {key: g.get(key) or "" for key in ROLE_DATABASE_URL_KEYS.values()}
    values["DATABASE_URL"] = g.get("PLAIN_DATABASE_URL") or ""
    g["DATABASE_URL"] = role_database_url(PROCESS_ROLE, values)


def migration_database_url() -> str:
    """The schema owner's URL: MIGRATE_DATABASE_URL, else the plain DATABASE_URL.
    Read by migrations/env.py and scripts/ops/apply_db_roles.py, nothing else."""
    g = globals()
    return (g.get("MIGRATE_DATABASE_URL") or "").strip() or (g.get("PLAIN_DATABASE_URL") or "")
```

In `_apply_env`, after the two coupling checks and immediately before `return changed`:

```python
    _resolve_database_url()
```

`_apply_env` gains no branch. `reload()` calls `_apply_env()`, so a hot reload re-resolves too. The URL is restart-only, so the pools rebuild only at restart.

- [ ] **Step 4: Rewrite `swingbot/core/db/migrations/env.py`**

```python
"""Alembic environment: the schema owner's URL and the declared schema.

v272 A3: migrations run as the owner. MIGRATE_DATABASE_URL names it; empty
means the plain DATABASE_URL. Inside a container config.DATABASE_URL is the
process role's URL, which has no CREATE, so the app engine is used only when
the owner URL IS that URL (one role: every test and pre-rollout deploy)."""
from logging.config import fileConfig

import sqlalchemy as sa
from alembic import context
from sqlalchemy.pool import NullPool

from swingbot import config as app_config
from swingbot.core.db.engine import get_engine
from swingbot.core.db.schema import METADATA

cfg = context.config
if cfg.config_file_name is not None:
    fileConfig(cfg.config_file_name, disable_existing_loggers=False)

target_metadata = METADATA


def migration_url() -> str:
    """The owner URL: MIGRATE_DATABASE_URL, else the plain DATABASE_URL."""
    return app_config.migration_database_url()


def _owner_engine():
    url = migration_url()
    if url == app_config.DATABASE_URL:
        return get_engine()
    return sa.create_engine(url, poolclass=NullPool, future=True)


def run_migrations_offline() -> None:
    """Generate SQL without opening a database connection."""
    context.configure(
        url=migration_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations as the schema owner."""
    # Tests hand Alembic their rollback-isolated connection explicitly.
    supplied = cfg.attributes.get("connection")
    if supplied is not None:
        context.configure(connection=supplied, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        return
    with _owner_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

A `NullPool` engine owns no long-lived connection, so nothing needs disposing after the single `connect()`.

- [ ] **Step 5: Run the tests and the neighbours**

Run: `python scripts/dev/testrun.py file tests/infra/test_role_database_url.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/infra/test_events_config.py`, then `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`, then `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Expected: PASS.

DB check (skipped in CI): run `/replicate-prod-db` first, then `python scripts/dev/testrun.py file tests/db/test_migrations.py` and `python scripts/dev/testrun.py file tests/infra/test_state_db.py`
Expected: PASS. Both migrate and read through the patched URL exactly as before.

Run: `python scripts/dev/complexity_gate.py`
Expected: clean; `_apply_env` unchanged in rank.

- [ ] **Step 6: Commit**

```bash
git add swingbot/config.py swingbot/core/db/migrations/env.py tests/infra/test_role_database_url.py
git commit -m "feat(v272): per-container database URL and an owner-only migration URL

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

