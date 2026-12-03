# v261 — Event logging, part 1: config, catalogue, writer, retention, logging handlers

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v261-event-logging-design.md](../specs/2026-12-02-v261-event-logging-design.md)
**Index:** [2026-12-03-v261-event-logging_0-index.md](2026-12-03-v261-event-logging_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Contracts` (fixed names and signatures), `## Parallelisation` and `## Handoff` live there and bind every task below.

Tasks V261-1..V261-6. Order: V261-1 → V261-2 → V261-3, then V261-4 and V261-5 in parallel, then V261-6 (after both: it edits `bot_core.py` like V261-4 and `event_handlers.py` like V261-5).

Python listings below separate top-level definitions with one blank line to keep this file under the line cap; write them to disk with PEP 8's two.

Decisions this part fixes for later parts (beyond the index contracts):

- An event line is `{"ts": "<UTC ISO, milliseconds>", "event", "container", "pid", "scan_id": <str | null>, ...fields}`; `scan_id` is JSON `null` outside a scan (`logsetup.NO_SCAN` maps to `null`). `"uncatalogued": true` and `"truncated": true` appear only when set.
- The catalogue check runs **before** the weekend and off-switch checks inside `record`, so strict mode catches a mis-shaped emit on any day; `emit` with `EVENTS_ENABLED` off returns before `record` (a pure no-op).
- The autouse fixture `_events_strict_sandbox` (V261-3) points `config.EVENTS_DIR` at one session-wide temp directory, so no test ever writes the repo's `logs/events/`; a test that reads lines sets `config.EVENTS_DIR` to its own `tmp_path`.
- Discord endpoints are normalised: prefix `https://discord.com/api/v10` stripped, query string dropped, every run of 15+ digits replaced by `{id}` (`POST /channels/{id}/messages`).

---

# Phase 1 — Settings and the writer

### Task V261-1: Process role, event settings, compose identity

**Model:** haiku — three constants, one schema `Field`, one `.env.example` block and three compose lines, all pinned verbatim by the index contracts.

**Files:**
- Modify: `swingbot/config.py` (paths block l.64-69; `FIELDS`, right after the `LOG_LEVEL` Field at l.168-170)
- Modify: `.env.example` (section `# --- Scanning & Session ---`, right after `LOG_LEVEL=INFO` at l.75)
- Modify: `docker-compose.yml` (services `bot` l.105, `admin` l.177/194, `refresher` l.247)
- Create: `tests/infra/test_events_config.py`

**Interfaces:**
- Consumes: nothing.
- Produces (index `## Contracts` › config):
  - `config.PROCESS_ROLE: str` — `os.environ.get("SWINGBOT_CONTAINER", "").strip().lower() or "local"`, computed once at import; **not** a `Field`, **not** in `.env.example`. Computed by the private helper `_process_role(environ: Mapping[str, str]) -> str`.
  - `config.EVENTS_DIR = os.path.join(LOG_DIR, "events")`
  - `config.REFRESHER_LOG_FILE = os.path.join(LOG_DIR, "refresher.log")`
  - `config.EVENTS_ENABLED: bool` from `Field("EVENTS_ENABLED", "EVENTS_ENABLED", "Scanning & Session", "Event log (logs/events)", type="checkbox", default="true", hot_reloadable=True, help=...)`.

- [ ] **Step 1: Write the failing tests**

`tests/infra/test_events_config.py`:

```python
"""v261 V261-1: the process role, the event-log switch and the compose identity."""
import os
import re
from pathlib import Path

import yaml

from swingbot import config

REPO = Path(__file__).resolve().parents[2]

def _field(key):
    [f] = [f for f in config.FIELDS if f.key == key]
    return f

def test_process_role_is_the_stripped_lowercased_compose_value():
    assert config._process_role({"SWINGBOT_CONTAINER": "  Refresher "}) == "refresher"
    assert config._process_role({"SWINGBOT_CONTAINER": "bot"}) == "bot"

def test_process_role_is_local_when_unset_or_blank():
    assert config._process_role({}) == "local"
    assert config._process_role({"SWINGBOT_CONTAINER": "   "}) == "local"

def test_the_module_value_is_read_from_the_process_environment():
    assert config.PROCESS_ROLE == config._process_role(os.environ)

def test_process_role_is_not_a_setting():
    assert all(f.key != "SWINGBOT_CONTAINER" and f.attr != "PROCESS_ROLE" for f in config.FIELDS)
    example = (REPO / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"^SWINGBOT_CONTAINER=", example, re.MULTILINE)

def test_event_paths_sit_under_the_shared_logs_dir():
    assert config.EVENTS_DIR == os.path.join(config.LOG_DIR, "events")
    assert config.REFRESHER_LOG_FILE == os.path.join(config.LOG_DIR, "refresher.log")

def test_events_enabled_is_a_hot_checkbox_defaulting_on():
    f = _field("EVENTS_ENABLED")
    assert (f.attr, f.section, f.label) == ("EVENTS_ENABLED", "Scanning & Session", "Event log (logs/events)")
    assert (f.type, f.default, f.hot_reloadable) == ("checkbox", "true", True)
    assert "logs/events" in f.help
    assert isinstance(config.EVENTS_ENABLED, bool)

def test_events_enabled_is_in_env_example_switched_on():
    example = (REPO / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^EVENTS_ENABLED=true$", example, re.MULTILINE)

def test_every_app_service_names_its_container_role():
    services = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    for name in ("bot", "admin", "refresher"):
        assert services[name]["environment"]["SWINGBOT_CONTAINER"] == name
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_config.py`
Expected: FAIL — `AttributeError: module 'swingbot.config' has no attribute '_process_role'`, `ValueError` unpacking `_field("EVENTS_ENABLED")`, and `KeyError: 'environment'` for `bot`.

- [ ] **Step 3: Add the constants to `swingbot/config.py`**

Directly below `ADMIN_LOG_FILE` (l.69):

```python
EVENTS_DIR = os.path.join(LOG_DIR, "events")              # v261 daily event files
REFRESHER_LOG_FILE = os.path.join(LOG_DIR, "refresher.log")
# v261: which container this process is (compose sets SWINGBOT_CONTAINER on
# bot/admin/refresher). Not a setting: read once at import, never hot-reloaded.
# v260's pool sizing treats "local" like "bot" (plan index § Handoff).
def _process_role(environ) -> str:
    return environ.get("SWINGBOT_CONTAINER", "").strip().lower() or "local"

PROCESS_ROLE = _process_role(os.environ)
```

The helper exists so the tests never `importlib.reload(config)` (a reload re-reads `.env` and rebuilds `FIELDS` under every module holding a reference).

- [ ] **Step 4: Add the `EVENTS_ENABLED` Field**

In `FIELDS`, directly after the `LOG_LEVEL` Field (l.168-170):

```python
    Field("EVENTS_ENABLED", "EVENTS_ENABLED", "Scanning & Session", "Event log (logs/events)",
          type="checkbox", default="true", hot_reloadable=True,
          help="v261: every container appends one JSON line per notable event (provider calls, "
               "rate limits, scan end, alerts, errors) to logs/events/events-YYYY-MM-DD.jsonl, "
               "New York date, weekdays only; the bot keeps the newest 10 files. Off makes the "
               "writer a no-op without a redeploy."),
```

- [ ] **Step 5: Add the `.env.example` entry**

After `LOG_LEVEL=INFO` (l.75) and its blank line, insert:

```text
# v261: daily JSON event log under logs/events/ (one line per provider call,
# rate-limit hit, scan, alert, error). Read by System > Events and
# scripts/ops/events_report.py. false stops writing without a redeploy.
EVENTS_ENABLED=true
```

- [ ] **Step 6: Name each container in `docker-compose.yml`**

`bot` and `refresher` have no `environment:` block today (only `env_file:`); add one directly below their `env_file:` list. `admin` already has one (l.194); add the line to it.

```yaml
    env_file:
      - .env
    environment:
      # v261: the `container` field of every event line (config.PROCESS_ROLE).
      SWINGBOT_CONTAINER: bot
```

`refresher` gets `SWINGBOT_CONTAINER: refresher`; `admin` gets `SWINGBOT_CONTAINER: admin` under its existing `BOT_CONTAINER_NAME: swing-bot` line.

- [ ] **Step 7: Run the new tests and the settings tests they touch**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_config.py`
Expected: PASS (8 passed).

Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Expected: PASS (`EVENTS_ENABLED` is in both the schema and `.env.example`).

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: PASS (the compose file still parses and keeps its other invariants).

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example docker-compose.yml tests/infra/test_events_config.py
git commit -m "feat(v261): process role, EVENTS_ENABLED setting and compose container identity"
```

### Task V261-2: Catalogue and the line writer (`record`/`emit`, NY date, weekend, truncation)

**Model:** sonnet — two new stdlib modules with a small byte-budget truncation loop; the contracts and tests pin every name.

**Files:**
- Create: `swingbot/core/infra/event_catalogue.py`
- Create: `swingbot/core/infra/events.py`
- Create: `tests/infra/test_event_catalogue.py`
- Create: `tests/infra/test_events_writer.py`

**Interfaces:**
- Consumes: `config.EVENTS_ENABLED`, `config.PROCESS_ROLE`, `config.EVENTS_DIR` (V261-1); `logsetup.scan_id_var`, `logsetup.NO_SCAN`, `logsetup.scan_context` (`swingbot/core/infra/logsetup.py:28,32,86`).
- Produces: index `## Contracts` › event_catalogue (all of it) and › events: `MAX_LINE_BYTES`, `NY`, `FILE_RE`, `_clock`, `ny_date`, `is_weekend`, `file_name`, `build_line` (here `scan_id: str | None`), `record`, `emit`, with the signatures given there.
  - V261-3 adds the catalogue check, strict mode, the swallow and the re-entrancy guard inside `record`; this task's `record` has none of them yet.

- [ ] **Step 1: Write the failing catalogue tests**

`tests/infra/test_event_catalogue.py`:

```python
"""v261: the fixed event catalogue (spec § Catalogue)."""
import pytest

from swingbot.core.infra import event_catalogue as cat

SPEC = {
    "scan.finished": {"duration_s", "tickers", "phases_s", "alerts", "errors"},
    "provider.call": {"provider", "kind", "symbols", "latency_ms", "outcome", "http_status"},
    "quotes.summary": {"by_source", "age_s_p50", "age_s_p95", "age_s_max", "missing"},
    "ratelimit.hit": {"service", "endpoint", "retry_after_s"},
    "budget.failed_open": {"operation", "reason"},
    "alert.posted": {"ticker", "horizon", "direction", "signal_to_post_s"},
    "exit.detected": {"ticker", "kind", "touch_to_detect_s"},
    "refresher.job": {"job", "duration_s", "outcome", "items"},
    "backup.job": {"job", "duration_s", "outcome"},
    "error": {"logger", "exc_type", "message"},
}

def test_the_catalogue_is_exactly_the_spec_table():
    assert {name: set(req) for name, req in cat.CATALOGUE.items()} == SPEC
    assert all(isinstance(req, frozenset) for req in cat.CATALOGUE.values())

def test_the_catalogue_is_read_only():
    with pytest.raises(TypeError):
        cat.CATALOGUE["new.event"] = frozenset()

def test_enum_values_match_the_spec():
    assert cat.PROVIDER_KINDS == ("bars", "quotes", "intraday", "fundamentals")
    assert cat.CALL_OUTCOMES == ("ok", "empty", "error", "timeout", "ratelimited")
    assert cat.RATELIMIT_SERVICES == ("alpaca", "yfinance", "discord")
    assert cat.EXIT_KINDS == ("stop", "target", "time")

def test_a_complete_event_has_no_problem_even_with_extras_and_nulls():
    fields = {"provider": "alpaca", "kind": "bars", "symbols": 3, "latency_ms": 12.5,
              "outcome": "ok", "http_status": None, "extra": 1}
    assert cat.problem("provider.call", fields) is None

def test_an_unknown_name_is_a_problem():
    assert cat.problem("scan.started", {}) == "unknown event 'scan.started'"

def test_missing_fields_are_listed_sorted():
    assert cat.problem("backup.job", {"job": "pitr"}) == "event 'backup.job' missing: duration_s, outcome"
```

- [ ] **Step 2: Write the failing writer tests**

`tests/infra/test_events_writer.py`:

```python
"""v261: the event line writer -- envelope, NY date, weekends, off switch, 4000-byte cap."""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from swingbot import config
from swingbot.core.infra import events, logsetup

REPO = Path(__file__).resolve().parents[2]
UTC = dt.timezone.utc
WED_10_NY = dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC)      # Wednesday 10:00 New York

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED_10_NY)
    return tmp_path

def _lines(path):
    return [json.loads(raw) for raw in path.read_bytes().splitlines()]

def test_ny_date_is_the_new_york_date_not_utc():
    assert events.ny_date(dt.datetime(2026, 12, 3, 3, 30, tzinfo=UTC)) == dt.date(2026, 12, 2)   # EST
    assert events.ny_date(dt.datetime(2026, 7, 1, 3, 30, tzinfo=UTC)) == dt.date(2026, 6, 30)    # EDT
    assert events.ny_date(dt.datetime(2026, 7, 1, 4, 30, tzinfo=UTC)) == dt.date(2026, 7, 1)

def test_saturday_and_sunday_are_weekends_a_weekday_holiday_is_not():
    assert events.is_weekend(dt.date(2026, 12, 5)) and events.is_weekend(dt.date(2026, 12, 6))
    assert not events.is_weekend(dt.date(2026, 12, 4))
    assert not events.is_weekend(dt.date(2026, 12, 25))

def test_file_name_and_its_pattern():
    assert events.file_name(dt.date(2026, 12, 2)) == "events-2026-12-02.jsonl"
    assert events.FILE_RE.match("events-2026-12-02.jsonl").group(1) == "2026-12-02"
    assert not events.FILE_RE.match("events-2026-12-02.jsonl.bak")

def test_emit_appends_one_line_with_the_envelope(edir):
    events.emit("budget.failed_open", operation="quotes.take", reason="db down")
    [line] = _lines(edir / "events-2026-12-02.jsonl")
    assert line == {"ts": "2026-12-02T15:00:00.000+00:00", "event": "budget.failed_open",
                    "container": "bot", "pid": os.getpid(), "scan_id": None,
                    "operation": "quotes.take", "reason": "db down"}
    assert list(line)[:5] == ["ts", "event", "container", "pid", "scan_id"]

def test_inside_a_scan_the_line_carries_the_scan_id(edir):
    with logsetup.scan_context("S1430ab"):
        events.emit("budget.failed_open", operation="o", reason="r")
    assert _lines(edir / "events-2026-12-02.jsonl")[0]["scan_id"] == "S1430ab"

def test_a_late_evening_utc_event_lands_in_the_new_york_days_file(edir, monkeypatch):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 3, 2, 0, tzinfo=UTC))
    events.emit("budget.failed_open", operation="o", reason="r")
    assert [p.name for p in edir.iterdir()] == ["events-2026-12-02.jsonl"]

def test_appends_never_overwrite(edir):
    for n in range(3):
        events.emit("budget.failed_open", operation=f"op{n}", reason="r")
    assert [l["operation"] for l in _lines(edir / "events-2026-12-02.jsonl")] == ["op0", "op1", "op2"]

@pytest.mark.parametrize("name, fields", [
    ("error", {"logger": "x", "exc_type": "KeyError", "message": "m"}),
    ("backup.job", {"job": "pitr", "duration_s": 3.0, "outcome": "ok"}),
    ("refresher.job", {"job": "quotes", "duration_s": 1.0, "outcome": "ok", "items": 4}),
])
def test_a_weekend_new_york_date_writes_nothing(edir, monkeypatch, name, fields):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 5, 15, 0, tzinfo=UTC))
    events.emit(name, **fields)
    assert list(edir.iterdir()) == []

def test_a_weekday_exchange_holiday_still_writes(edir, monkeypatch):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 25, 15, 0, tzinfo=UTC))
    events.emit("budget.failed_open", operation="o", reason="r")
    assert (edir / "events-2026-12-25.jsonl").exists()

def test_switched_off_emit_is_a_no_op(edir, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_ENABLED", False)
    events.emit("budget.failed_open", operation="o", reason="r")
    assert list(edir.iterdir()) == []

def test_record_takes_explicit_container_time_and_scan_id(tmp_path):
    sub = tmp_path / "nested" / "events"
    wrote = events.record("backup.job", {"job": "pitr", "duration_s": 2.5, "outcome": "ok"},
                          container="host", events_dir=str(sub), now=WED_10_NY,
                          scan_id=logsetup.NO_SCAN)
    assert wrote is True
    [line] = _lines(sub / "events-2026-12-02.jsonl")
    assert (line["container"], line["scan_id"], line["duration_s"]) == ("host", None, 2.5)

def test_record_ignores_the_off_switch_and_writes_to_its_explicit_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_ENABLED", False, raising=False)   # only emit() reads it
    assert events.record("budget.failed_open", {"operation": "o", "reason": "r"},
                         container="host", events_dir=str(tmp_path), now=WED_10_NY) is True
    assert (tmp_path / "events-2026-12-02.jsonl").exists()

def test_record_without_a_scan_id_stamps_the_current_scan(tmp_path):
    with logsetup.scan_context("S0930zz"):
        events.record("budget.failed_open", {"operation": "o", "reason": "r"},
                      container="bot", events_dir=str(tmp_path), now=WED_10_NY)
    assert _lines(tmp_path / "events-2026-12-02.jsonl")[0]["scan_id"] == "S0930zz"

def test_record_on_a_weekend_returns_false(tmp_path):
    sunday = dt.datetime(2026, 12, 6, 15, 0, tzinfo=UTC)
    assert events.record("backup.job", {"job": "j", "duration_s": 1, "outcome": "ok"},
                         container="host", events_dir=str(tmp_path), now=sunday) is False

def _line(fields, name="error"):
    return events.build_line(name, fields, ts=WED_10_NY, container="bot", scan_id=None)

def test_a_short_line_carries_no_truncated_flag():
    raw = _line({"logger": "x", "exc_type": "E", "message": "short"})
    assert raw.endswith(b"\n") and "truncated" not in json.loads(raw)

def test_a_long_multibyte_field_is_cut_to_4000_bytes_and_stays_json():
    raw = _line({"logger": "x", "exc_type": "E", "message": "é" * 5000})
    assert len(raw) <= events.MAX_LINE_BYTES and raw.endswith(b"\n")
    line = json.loads(raw)
    assert line["truncated"] is True
    assert line["message"].startswith("éé") and set(line["message"]) == {"é"}
    assert (line["logger"], line["exc_type"]) == ("x", "E")

def test_a_huge_non_string_field_is_cut_as_its_json_text():
    by_source = {f"src{n}": n for n in range(2000)}
    raw = _line({"by_source": by_source, "age_s_p50": None, "age_s_p95": None,
                 "age_s_max": None, "missing": 0}, name="quotes.summary")
    line = json.loads(raw)
    assert len(raw) <= events.MAX_LINE_BYTES and line["truncated"] is True
    assert isinstance(line["by_source"], str) and line["by_source"].startswith('{"src0":0')

def test_quote_and_control_characters_never_break_the_cap():
    raw = _line({"logger": "x", "exc_type": "E", "message": '"\n\\' * 3000})
    assert len(raw) <= events.MAX_LINE_BYTES and json.loads(raw)["truncated"] is True

def test_non_finite_floats_become_null_and_odd_values_become_text():
    line = json.loads(_line({"provider": "alpaca", "kind": "bars", "symbols": 1,
                             "latency_ms": float("nan"), "outcome": "ok",
                             "http_status": None, "when": dt.date(2026, 12, 2)},
                            name="provider.call"))
    assert line["latency_ms"] is None and line["when"] == "2026-12-02"

def test_fields_cannot_overwrite_the_envelope():
    line = json.loads(_line({"event": "spoof", "pid": -1, "logger": "x",
                             "exc_type": "E", "message": "m"}))
    assert (line["event"], line["pid"]) == ("error", os.getpid())

def test_the_writer_imports_without_third_party_packages_or_config():
    code = ("import sys, swingbot.core.infra.events; "
            "print(sorted(m for m in ('pandas', 'numpy', 'discord', 'swingbot.config') "
            "if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True,
                         text=True, check=True).stdout.strip()
    assert out == "[]"
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py`
Expected: FAIL — `ImportError: cannot import name 'event_catalogue'`.

Run: `python scripts/dev/testrun.py file tests/infra/test_events_writer.py`
Expected: FAIL — `ImportError: cannot import name 'events'`.

- [ ] **Step 4: Create `swingbot/core/infra/event_catalogue.py`**

A leaf module (stdlib only, no `swingbot` import). Docstring: the names and required fields are fixed by the v261 spec; a later spec fills values, never renames. `CATALOGUE` is exactly the test's `SPEC` mapping (the spec table), each value a `frozenset`, the whole wrapped in `MappingProxyType`; plus the four enum tuples verbatim from the contract, and `problem(name, fields)`: `None` when `name in CATALOGUE` and every required key is present (a `None` value counts as present: `http_status` is nullable); `"unknown event '<name>'"` for an unknown name; `"event '<name>' missing: <sorted names joined by ', '>"` otherwise. The enum tuples are exported for emit sites; `problem` does not check values.

- [ ] **Step 5: Create `swingbot/core/infra/events.py`**

Module imports: `datetime`, `json`, `math`, `os`, `re`, `zoneinfo.ZoneInfo`, and the leaf `from swingbot.core.infra import logsetup` (stdlib-only today). `swingbot.config` is imported **inside `emit` only**, so `scripts/ops/emit_event.py` (V261-14) and the import test above never load it. Docstring: the spec § Writer in four lines (one `O_APPEND` write per line, no lock; NY date; weekends write nothing; never raises into the caller — V261-3).

Constants and small helpers, exactly as contracted:
- `MAX_LINE_BYTES = 4000`, `NY = ZoneInfo("America/New_York")`, `FILE_RE`.
- `_clock()` returns `datetime.now(timezone.utc)`.
- `ny_date(ts)`: a naive `ts` is read as UTC; returns `ts.astimezone(NY).date()`.
- `is_weekend(d)`: `d.weekday() >= 5`.
- `file_name(d)`: `f"events-{d.isoformat()}.jsonl"`.

`build_line(name, fields, *, ts, container, scan_id) -> bytes`:
- Head, in this key order: `ts` (`ts` as UTC, `isoformat(timespec="milliseconds")`), `event`, `container`, `pid` (`os.getpid()`), `scan_id` (`None` when `scan_id` is `None` or `logsetup.NO_SCAN`). Field keys equal to a head key are dropped (the head wins).
- Field values: a non-finite `float` becomes `None` (top level only).
- `_encode(obj) -> bytes` is `json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False).encode("utf-8") + b"\n"`; the cap includes the newline. `_compact(v) -> str` is the same `json.dumps(...)` without the encoding and the newline.
- At or under the cap, return the line as it is (no `truncated` key). Over the cap, return `_fit(head, body)`: it sets `body["truncated"] = True` and loops — take the field with the longest encoded value (never `truncated`); a non-`str` value is first replaced by its compact JSON text; cut `over` characters from its end, where `over` is the current byte excess (every character costs at least one byte in the encoded line, so one cut removes at least `over` bytes). If no field is left or the longest is already empty, return the head plus `truncated` alone. Each pass shrinks the line, so the loop ends:

```python
def _fit(head: dict, body: dict) -> bytes:
    body["truncated"] = True
    while True:
        line = _encode({**head, **body})
        over = len(line) - MAX_LINE_BYTES
        if over <= 0:
            return line
        key = max((k for k in body if k != "truncated"),
                  key=lambda k: len(_encode(body[k])), default=None)
        text = None if key is None else (body[key] if isinstance(body[key], str) else _compact(body[key]))
        if not text:
            return _encode({**head, "truncated": True})
        body[key] = text[: max(0, len(text) - over)]
```

`record(name, fields, *, container, events_dir, now=None, scan_id=None) -> bool`:
`record` never reads `EVENTS_ENABLED` (only `emit` does) and always writes into its `events_dir` argument — part 2 and the host CLI rely on both. `ts = now or _clock()`; `day = ny_date(ts)`; a weekend `day` returns `False` before anything is built; `scan_id=None` means `logsetup.scan_id_var.get()`; build the line, `_append(os.path.join(events_dir, file_name(day)), line)`, return `True`.

`_append(path, line)`: `os.makedirs(dirname, exist_ok=True)`; `fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0), 0o644)`; one `os.write(fd, line)`; `os.close(fd)` in `finally`.

`emit(name, **fields) -> None`: lazy `from swingbot import config`; return at once when `getattr(config, "EVENTS_ENABLED", True)` is false; otherwise `record(name, fields, container=getattr(config, "PROCESS_ROLE", "local"), events_dir=config.EVENTS_DIR)`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py`
Expected: PASS (6 passed).

Run: `python scripts/dev/testrun.py file tests/infra/test_events_writer.py`
Expected: PASS (23 passed — the weekend test runs 3 times).

Run: `python -m radon cc -s -n C swingbot/core/infra/events.py swingbot/core/infra/event_catalogue.py`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/infra/event_catalogue.py swingbot/core/infra/events.py tests/infra/test_event_catalogue.py tests/infra/test_events_writer.py
git commit -m "feat(v261): event catalogue and the daily JSONL line writer"
```

### Task V261-3: Never break the caller: strict mode, uncatalogued, swallow, re-entrancy, concurrency

**Model:** opus — failure-path design across a thread-local guard, the swallow ratchet and a process-wide autouse fixture every later task relies on; a mistake here either hides mis-shaped events or breaks unrelated tests.

**Files:**
- Modify: `swingbot/core/infra/events.py` (`record`, new helpers)
- Modify: `tests/conftest.py` (new fixtures after `restore_root_logging`, l.213-231)
- Modify: `tests/infra/test_swallowed_ratchet.py:45` (`TAG_RE`) and add one test after `test_bad_tags_are_found` (l.213-222)
- Create: `tests/infra/test_events_failures.py`
- Create: `tests/infra/test_events_concurrency.py`

**Interfaces:**
- Consumes: `record`, `emit`, `_append`, `build_line` (V261-2); `event_catalogue.problem` (V261-2); `swallowed(log, tag, exc, msg="", *args, level=logging.WARNING, exc_info=False)` and `swallowed.snapshot() -> dict[str, dict]`, `swallowed.reset()` (`swingbot/core/infra/swallowed.py:62,77,105`).
- Produces (index `## Contracts`):
  - `class EventCatalogueError(ValueError)`; `set_strict(flag: bool) -> None`; `strict() -> bool`.
  - swallowed tag `infra.events.emit`; `TAG_RE` accepts the `infra.` area.
  - autouse fixture `_events_strict_sandbox` in `tests/conftest.py`: strict mode on, `config.EVENTS_DIR` pointed at one session-wide temp directory (fixture `_events_session_dir`). Every later test that emits runs under it; a test that reads lines sets `config.EVENTS_DIR` to its own `tmp_path`.
  - Private, for tests: `events._mono` (monotonic clock for the hourly warning), `events._warned_names: set[str]`, `events._last_failure_warn: float | None`.

- [ ] **Step 1: Widen the ratchet's tag pattern (test first)**

In `tests/infra/test_swallowed_ratchet.py`, add after `test_bad_tags_are_found`:

```python
def test_the_infra_area_is_a_valid_tag_area(tmp_path):
    sample = tmp_path / "infra.py"
    sample.write_text(textwrap.dedent('''\
        def h(log):
            swallowed(log, "infra.events.emit", ValueError())
            swallowed(log, "infra", ValueError())
        '''), encoding="utf-8")
    assert bad_tags(sample) == [(3, "infra")]
```

Run: `python -m pytest tests/infra/test_swallowed_ratchet.py::test_the_infra_area_is_a_valid_tag_area -v`
Expected: FAIL — `bad_tags` also reports `(2, "infra.events.emit")`.

Then change l.45 to:

```python
TAG_RE = re.compile(r"^(scan|marketdata|earnings|runstate|ops|infra)\.[a-z0-9_]+(\.[a-z0-9_]+)*$")
```

`BASELINE = 227` stays: every handler this plan adds is tagged.

- [ ] **Step 2: Add the strict sandbox to `tests/conftest.py`**

After `restore_root_logging` (l.231):

```python
@pytest.fixture(scope="session")
def _events_session_dir(tmp_path_factory):
    """One scratch events directory per test worker (v261)."""
    return str(tmp_path_factory.mktemp("events"))

@pytest.fixture(autouse=True)
def _events_strict_sandbox(_events_session_dir, monkeypatch):
    """v261: an uncatalogued or incomplete event fails the test that emits it, and no
    test ever writes the repo's logs/events/. Never relax this to pass a test: fix
    the emit site's fields (plan index § Global Constraints)."""
    from swingbot import config
    from swingbot.core.infra import events

    monkeypatch.setattr(config, "EVENTS_DIR", _events_session_dir, raising=False)
    events.set_strict(True)
    yield
    events.set_strict(False)
```

- [ ] **Step 3: Write the failing failure-mode tests**

`tests/infra/test_events_failures.py`:

```python
"""v261: the writer never breaks its caller -- strict mode, uncatalogued events,
swallowed write failures (one WARNING per hour), the re-entrancy guard."""
import datetime as dt
import json
import logging
import threading

import pytest

from swingbot import config
from swingbot.core.infra import events
from swingbot.core.infra import swallowed as swallowed_mod

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)
TAG = "infra.events.emit"

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED)
    monkeypatch.setattr(events, "_warned_names", set())
    monkeypatch.setattr(events, "_last_failure_warn", None)
    swallowed_mod.reset()
    yield tmp_path
    swallowed_mod.reset()

def _lines(edir):
    path = edir / "events-2026-12-02.jsonl"
    return [json.loads(r) for r in path.read_bytes().splitlines()] if path.exists() else []

def test_the_sandbox_runs_every_test_strict():
    assert events.strict() is True
    assert issubclass(events.EventCatalogueError, ValueError)

def test_strict_mode_raises_on_an_unknown_name(edir):
    with pytest.raises(events.EventCatalogueError, match="unknown event 'scan.started'"):
        events.emit("scan.started", tickers=3)
    assert _lines(edir) == []

def test_strict_mode_raises_on_a_missing_field(edir):
    with pytest.raises(events.EventCatalogueError, match="missing: outcome"):
        events.emit("backup.job", job="pitr", duration_s=1.0)

def test_strict_mode_raises_even_on_a_weekend(edir, monkeypatch):
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 5, 15, 0, tzinfo=dt.timezone.utc))
    with pytest.raises(events.EventCatalogueError):
        events.emit("error", logger="x")

def test_switched_off_never_checks_or_raises(edir, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_ENABLED", False)
    events.emit("not.an.event")
    assert _lines(edir) == []

def test_outside_strict_mode_it_writes_uncatalogued_and_warns_once_per_name(edir, caplog):
    events.set_strict(False)
    caplog.set_level(logging.WARNING, logger=events.log.name)
    events.emit("scan.started", tickers=3)
    events.emit("scan.started", tickers=4)
    events.emit("backup.job", job="pitr")
    lines = _lines(edir)
    assert [(l["event"], l["uncatalogued"]) for l in lines] == [
        ("scan.started", True), ("scan.started", True), ("backup.job", True)]
    warned = [r.getMessage() for r in caplog.records if r.name == events.log.name]
    assert len(warned) == 2 and "scan.started" in warned[0] and "backup.job" in warned[1]

def test_a_complete_event_carries_no_uncatalogued_flag(edir):
    events.emit("budget.failed_open", operation="o", reason="r")
    assert "uncatalogued" not in _lines(edir)[0]

def _disk_full(path, line):
    raise OSError(28, "No space left on device")

def test_a_failing_write_is_swallowed_and_warns_once_an_hour(edir, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=events.log.name)
    monkeypatch.setattr(events, "_append", _disk_full)
    now = [1000.0]
    monkeypatch.setattr(events, "_mono", lambda: now[0])
    for _ in range(3):
        events.emit("budget.failed_open", operation="o", reason="r")    # must not raise
    now[0] += 3601
    events.emit("budget.failed_open", operation="o", reason="r")
    tagged = [r for r in caplog.records if getattr(r, "swallowed_tag", None) == TAG]
    assert [r.levelno for r in tagged] == [logging.WARNING, logging.DEBUG, logging.DEBUG, logging.WARNING]
    assert swallowed_mod.snapshot()[TAG]["count"] == 4

def test_record_reports_a_failed_write_as_false(edir, monkeypatch):
    monkeypatch.setattr(events, "_append", _disk_full)
    assert events.record("budget.failed_open", {"operation": "o", "reason": "r"},
                         container="host", events_dir=str(edir), now=WED) is False

def test_an_unserialisable_value_is_swallowed_not_raised(edir):
    events.emit("quotes.summary", by_source={"alpaca": float("nan")}, age_s_p50=None,
                age_s_p95=None, age_s_max=None, missing=0)
    assert _lines(edir) == [] and swallowed_mod.snapshot()[TAG]["count"] == 1

def test_a_permission_error_on_open_is_swallowed(edir, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(events.os, "open", denied)
    events.emit("budget.failed_open", operation="o", reason="r")
    assert swallowed_mod.snapshot()[TAG]["count"] == 1

def test_an_emit_from_a_logging_handler_inside_emit_is_dropped(edir, monkeypatch):
    inner = []

    class Echo(logging.Handler):
        def emit(self, record):
            inner.append(events.record("error", {"logger": record.name, "exc_type": "E",
                                                 "message": record.getMessage()},
                                       container="bot", events_dir=str(edir)))

    noisy_log = logging.getLogger("tests.infra.events_reentry")
    handler = Echo(level=logging.ERROR)
    noisy_log.addHandler(handler)
    monkeypatch.setattr(noisy_log, "propagate", False)
    real_append = events._append

    def logging_append(path, line):
        noisy_log.error("disk is slow")
        real_append(path, line)

    monkeypatch.setattr(events, "_append", logging_append)
    try:
        events.emit("budget.failed_open", operation="o", reason="r")
    finally:
        noisy_log.removeHandler(handler)
    assert inner == [False]
    assert [l["event"] for l in _lines(edir)] == ["budget.failed_open"]

def test_the_guard_is_per_thread(edir, monkeypatch):
    real_append = events._append
    spawned = []

    def append_while_another_thread_emits(path, line):
        if not spawned:                      # the worker's own append must not spawn again
            spawned.append(True)
            worker = threading.Thread(target=events.emit, args=("budget.failed_open",),
                                      kwargs={"operation": "other-thread", "reason": "r"})
            worker.start()
            worker.join()
        real_append(path, line)

    monkeypatch.setattr(events, "_append", append_while_another_thread_emits)
    events.emit("budget.failed_open", operation="main", reason="r")
    assert sorted(l["operation"] for l in _lines(edir)) == ["main", "other-thread"]
```

- [ ] **Step 4: Write the Linux-only concurrency test**

`tests/infra/test_events_concurrency.py`:

```python
"""v261: four processes x 500 appends to one daily file give 2000 whole lines.

Linux only: an O_APPEND write under 4000 bytes to a local filesystem lands whole
there; Windows gives no such guarantee and the dev box would flake (spec § Writer)."""
import collections
import datetime as dt
import json
import multiprocessing
import sys

import pytest

from swingbot.core.infra import events

pytestmark = pytest.mark.skipif(sys.platform != "linux",
                                reason="O_APPEND atomicity is a Linux local-filesystem guarantee")

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)

def _writer(args):
    events_dir, worker = args
    for n in range(500):
        events.record("error", {"logger": f"w{worker}", "exc_type": "E",
                                "message": f"{n}:" + "x" * 3000},
                      container="bot", events_dir=events_dir, now=WED, scan_id=None)

def test_four_processes_append_2000_parseable_lines(tmp_path):
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        pool.map(_writer, [(str(tmp_path), w) for w in range(4)])
    raw = (tmp_path / "events-2026-12-02.jsonl").read_bytes().splitlines()
    lines = [json.loads(r) for r in raw]
    assert len(lines) == 2000
    assert collections.Counter(l["logger"] for l in lines) == {f"w{w}": 500 for w in range(4)}
    assert not any(l.get("truncated") for l in lines)
```

- [ ] **Step 5: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_failures.py`
Expected: FAIL — the conftest fixture errors with `AttributeError: module 'swingbot.core.infra.events' has no attribute 'set_strict'`.

- [ ] **Step 6: Implement the failure paths in `swingbot/core/infra/events.py`**

New module state and API (add `logging`, `threading`, `time` to the stdlib imports, and the leaf imports `from swingbot.core.infra import event_catalogue` and `from swingbot.core.infra.swallowed import swallowed` — the ratchet only recognises a bare-name `swallowed(...)` call):

- `log = logging.getLogger(__name__)`; `class EventCatalogueError(ValueError)`.
- `_STRICT = False`; `set_strict(flag)` sets it (`bool(flag)`); `strict()` returns it.
- `_local = threading.local()`; `_warned_names: set[str] = set()`; `_mono = time.monotonic`; `_last_failure_warn: float | None = None`; `_FAILURE_WARN_EVERY_S = 3600.0`.
- `_checked(name, fields) -> dict`: `problem = event_catalogue.problem(name, fields)`; `None` → `fields` unchanged; strict → `raise EventCatalogueError(problem)`; otherwise log `log.warning("uncatalogued event written: %s", problem)` the first time the name is seen this process (`_warned_names`) and return `{**fields, "uncatalogued": True}`.
- `_failure_level() -> int`: `logging.WARNING` when `_last_failure_warn is None` or `_mono() - _last_failure_warn >= _FAILURE_WARN_EVERY_S` (and stamps `_last_failure_warn = _mono()`), else `logging.DEBUG` — every failure is still counted by `swallowed`; only the WARNING is hourly.

`record` keeps its V261-2 signature and becomes the guarded shell; the V261-2 body moves into `_write(name, fields, container, events_dir, now, scan_id) -> bool` unchanged:

```python
def record(name, fields, *, container, events_dir, now=None, scan_id=None) -> bool:
    if getattr(_local, "busy", False):
        return False                      # re-entered from a logging handler: drop
    fields = _checked(name, fields)      # the only raise that reaches a caller
    _local.busy = True
    try:
        return _write(name, fields, container, events_dir, now, scan_id)
    except Exception as exc:
        swallowed(log, "infra.events.emit", exc, level=_failure_level())
        return False
    finally:
        _local.busy = False
```

The catalogue check runs before the weekend test inside `_write`, so strict mode bites on any day. `emit` is unchanged (off switch first, so a switched-off writer never checks or raises). Update the module docstring: strict mode is the pytest autouse fixture's, production writes `"uncatalogued": true` instead.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_failures.py`
Expected: PASS (13 passed).

Run: `python scripts/dev/testrun.py file tests/infra/test_events_concurrency.py`
Expected: on Windows `1 skipped`; on Linux (CI) `1 passed`.

Run: `python scripts/dev/testrun.py file tests/infra/test_events_writer.py`
Expected: PASS (23 passed — still green under the strict sandbox).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (the new test included; the repo-wide untagged count is still ≤ 227 and `infra.events.emit` is a valid, unique tag).

Run: `python scripts/dev/testrun.py suite infra`
Expected: `0 failed` — the autouse sandbox breaks no existing infra test.

Run: `python -m radon cc -s -n C swingbot/core/infra/events.py`
Expected: no output.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/infra/events.py tests/conftest.py tests/infra/test_swallowed_ratchet.py tests/infra/test_events_failures.py tests/infra/test_events_concurrency.py
git commit -m "feat(v261): event writer never breaks its caller; strict catalogue under pytest"
```

# Phase 2 — Retention and logging handlers

### Task V261-4: Retention: `prune` and the date-change trigger

**Model:** sonnet — one filename-date pruner and two one-line call sites, with the bot's scan tick and startup hook as integration points.

**Files:**
- Modify: `swingbot/core/infra/events.py` (append `prune`, `prune_if_new_day`)
- Modify: `swingbot/bot_core.py:327-335` (`setup_hook`) and its imports (l.16-18)
- Modify: `swingbot/commands/scanning/loops.py:231-239` (`_session_scan_tick`, right after `runstate._write_heartbeat()`) and its imports (l.9-28)
- Create: `tests/infra/test_events_prune.py`

**Interfaces:**
- Consumes: `FILE_RE`, `ny_date`, `_clock`, `log`, `swallowed` (V261-2/V261-3); `config.EVENTS_DIR` (V261-1); the sandbox fixture (V261-3).
- Produces (index `## Contracts`):
  - `prune(events_dir: str, keep_weekdays: int = 10) -> list[str]` — deleted paths.
  - `prune_if_new_day(now: datetime | None = None) -> bool` — prunes `config.EVENTS_DIR` on the first call in a process and on each New York date change; `True` when it pruned (ran), never raises.
  - Private module state `_last_prune_day: date | None`.
  - Swallow tags `infra.events.prune` (one file failed to delete) and `infra.events.prune_if_new_day`.
- Both call sites import the module as `from swingbot.core.infra import events as event_log` (`loops.py` already uses `events` as a local name in four functions) and call `event_log.prune_if_new_day()`, so a test patches `events.prune_if_new_day` on the module.

- [ ] **Step 1: Write the failing tests**

`tests/infra/test_events_prune.py`:

```python
"""v261 § Retention: the bot keeps the newest 10 weekday files by the date in
the name, at startup and whenever the New York date changes."""
import asyncio
import datetime as dt
import os

import pytest

from swingbot import config
from swingbot.core.infra import events
from swingbot.core.infra import swallowed as swallowed_mod

UTC = dt.timezone.utc

def _weekdays(start, n):
    day, out = start, []
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day += dt.timedelta(days=1)
    return out

def _touch(directory, days):
    for day in days:
        (directory / events.file_name(day)).write_text("{}\n", encoding="utf-8")

def _names(directory):
    return sorted(p.name for p in directory.iterdir())

@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(events, "_last_prune_day", None)
    swallowed_mod.reset()
    yield
    swallowed_mod.reset()

def test_twelve_weekday_files_keep_the_newest_ten(tmp_path):
    days = _weekdays(dt.date(2026, 11, 16), 12)
    _touch(tmp_path, days)
    deleted = events.prune(str(tmp_path))
    assert sorted(os.path.basename(p) for p in deleted) == [events.file_name(d) for d in days[:2]]
    assert _names(tmp_path) == [events.file_name(d) for d in days[2:]]

def test_the_eleventh_file_removes_the_oldest(tmp_path):
    days = _weekdays(dt.date(2026, 11, 16), 11)
    _touch(tmp_path, days)
    assert [os.path.basename(p) for p in events.prune(str(tmp_path))] == [events.file_name(days[0])]

def test_ten_or_fewer_files_delete_nothing(tmp_path):
    _touch(tmp_path, _weekdays(dt.date(2026, 11, 16), 10))
    assert events.prune(str(tmp_path)) == []
    assert len(_names(tmp_path)) == 10

def test_the_filename_date_decides_never_the_mtime(tmp_path):
    days = _weekdays(dt.date(2026, 11, 16), 11)
    _touch(tmp_path, days)
    oldest = tmp_path / events.file_name(days[0])
    future = dt.datetime(2030, 1, 1).timestamp()
    os.utime(oldest, (future, future))                    # newest mtime, oldest name
    events.prune(str(tmp_path))
    assert not oldest.exists()

def test_files_off_the_exact_pattern_are_never_touched(tmp_path):
    _touch(tmp_path, _weekdays(dt.date(2026, 11, 16), 12))
    strays = ["events-2026-11-02.jsonl.bak", "notes.txt", "events-latest.jsonl",
              "events-2026-11-2.jsonl", "old-events-2026-11-03.jsonl"]
    for name in strays:
        (tmp_path / name).write_text("x", encoding="utf-8")
    events.prune(str(tmp_path))
    assert set(strays) <= set(_names(tmp_path))
    assert len([n for n in _names(tmp_path) if events.FILE_RE.match(n)]) == 10

def test_a_missing_directory_prunes_nothing(tmp_path):
    assert events.prune(str(tmp_path / "absent")) == []

def test_a_file_that_cannot_be_deleted_is_swallowed_and_the_rest_go(tmp_path, monkeypatch):
    days = _weekdays(dt.date(2026, 11, 16), 12)
    _touch(tmp_path, days)
    stuck = str(tmp_path / events.file_name(days[0]))
    real_remove = os.remove

    def remove(path):
        if path == stuck:
            raise PermissionError(13, "Permission denied")
        real_remove(path)

    monkeypatch.setattr(events.os, "remove", remove)
    deleted = events.prune(str(tmp_path))
    assert [os.path.basename(p) for p in deleted] == [events.file_name(days[1])]
    assert swallowed_mod.snapshot()["infra.events.prune"]["count"] == 1

def test_the_trigger_prunes_once_per_new_york_date(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path))
    seen = []
    monkeypatch.setattr(events, "prune", lambda d, keep_weekdays=10: seen.append(d) or [])
    calls = [dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC),    # Wed 10:00 NY -- first call prunes
             dt.datetime(2026, 12, 2, 20, 0, tzinfo=UTC),    # same NY day
             dt.datetime(2026, 12, 3, 3, 0, tzinfo=UTC),     # Wed 22:00 NY, Thu in UTC
             dt.datetime(2026, 12, 3, 15, 0, tzinfo=UTC)]    # Thu -- new NY day
    assert [events.prune_if_new_day(now=t) for t in calls] == [True, False, False, True]
    assert seen == [str(tmp_path), str(tmp_path)]

def test_the_trigger_reads_the_injected_clock(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path))
    monkeypatch.setattr(events, "_clock", lambda: dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC))
    _touch(tmp_path, _weekdays(dt.date(2026, 11, 16), 11))
    assert events.prune_if_new_day() is True
    assert len(_names(tmp_path)) == 10

def test_the_trigger_never_raises(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("listdir exploded")
    monkeypatch.setattr(events, "prune", broken)
    assert events.prune_if_new_day(now=dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC)) is False
    assert swallowed_mod.snapshot()["infra.events.prune_if_new_day"]["count"] == 1

def test_bot_startup_prunes(monkeypatch):
    from swingbot import bot_core
    from swingbot.commands import views
    calls = []
    monkeypatch.setattr(views, "register_persistent_views", lambda bot: None)
    monkeypatch.setattr(events, "prune_if_new_day", lambda now=None: calls.append(now) or True)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == [None]

def test_every_scan_tick_checks_the_date_even_when_paused(monkeypatch):
    from swingbot.commands.scanning import loops, presence, runstate
    calls = []

    async def _noop(*args, **kwargs):
        pass

    monkeypatch.setattr(presence, "_refresh_presence", _noop, raising=False)
    monkeypatch.setattr(runstate, "_write_heartbeat", lambda: None, raising=False)
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "", raising=False)
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: True, raising=False)
    monkeypatch.setattr(events, "prune_if_new_day", lambda now=None: calls.append(now) or False)
    asyncio.run(loops._session_scan_tick())
    assert calls == [None]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_prune.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.infra.events' has no attribute '_last_prune_day'` (the autouse `_fresh` fixture).

- [ ] **Step 3: Implement `prune` and `prune_if_new_day` in `swingbot/core/infra/events.py`**

`prune(events_dir, keep_weekdays=10) -> list[str]`:
- `os.listdir(events_dir)`; a `FileNotFoundError` returns `[]`.
- Keep only names where `FILE_RE.match(name)`; sort by the captured date string, newest first (ISO dates sort lexically); everything past the first `keep_weekdays` is deleted with `os.remove`. mtime is never read.
- A delete that fails: `except OSError as exc: swallowed(log, "infra.events.prune", exc)` and carry on with the next file.
- Returns the deleted paths (`os.path.join(events_dir, name)`).

`prune_if_new_day(now=None) -> bool` — the whole body sits in one `try`; `except Exception as exc: swallowed(log, "infra.events.prune_if_new_day", exc)` and return `False`:
- lazy `from swingbot import config`;
- `day = ny_date(now or _clock())`; equal to `_last_prune_day` → return `False`;
- otherwise set `_last_prune_day = day` (module `global`), `deleted = prune(config.EVENTS_DIR)`, `log.info("events: pruned %d old file(s)", len(deleted))` when any, return `True`.

Docstring: only the bot calls it (spec § Retention: two containers never race; while the bot is down nothing prunes).

- [ ] **Step 4: Prune at bot startup**

In `swingbot/bot_core.py`, import `from swingbot.core.infra import events as event_log` beside the `logsetup` import (l.17), and at the end of `setup_hook`:

```python
    # v261 § Retention: the bot is the only pruner of logs/events/; the scan
    # tick repeats this whenever the New York date changes.
    event_log.prune_if_new_day()
```

- [ ] **Step 5: Prune on the New York date change in the scan tick**

In `swingbot/commands/scanning/loops.py`, import `from swingbot.core.infra import events as event_log` beside the other `swingbot.core.infra` imports (l.15-20), and in `_session_scan_tick` directly after `runstate._write_heartbeat()` (before every early return, so a paused or off-session bot still prunes):

```python
    # v261 § Retention: one listdir a tick; deletes only when the NY date changed.
    event_log.prune_if_new_day()
```

No branch is added to `_session_scan_tick`, so its complexity does not change.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_prune.py`
Expected: PASS (12 passed).

Run: `python scripts/dev/testrun.py file tests/commands/test_loops_cooldown.py`
Expected: PASS (the tick still posts; the prune runs against the sandbox directory).

Run: `python scripts/dev/testrun.py file tests/commands/test_views_persistent.py`
Expected: PASS (`setup_hook` still registers the views).

Run: `python -m radon cc -s -n C swingbot/core/infra/events.py swingbot/bot_core.py swingbot/commands/scanning/loops.py`
Expected: no line for `prune`, `prune_if_new_day` or `setup_hook`; if `_session_scan_tick` is listed, its score equals the one `radon` printed for it before this task (one call added, no branch).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/infra/events.py swingbot/bot_core.py swingbot/commands/scanning/loops.py tests/infra/test_events_prune.py
git commit -m "feat(v261): bot prunes logs/events to the newest 10 weekday files"
```

### Task V261-5: `error` handler with per-scan / 5-minute de-dup

**Model:** sonnet — one `logging.Handler` subclass with a bounded de-dup map; the contract fixes fields, key and window.

**Files:**
- Create: `swingbot/core/infra/event_handlers.py`
- Create: `tests/infra/test_event_error_handler.py`

**Interfaces:**
- Consumes: `events.emit`, `events.EventCatalogueError` (V261-2/V261-3); `logsetup.scan_id_var`, `logsetup.NO_SCAN`, `logsetup.scan_context` (`logsetup.py:28,32,86`); `swallowed`.
- Produces (index `## Contracts`):
  - `class ErrorEventHandler(logging.Handler)` — level `ERROR`; class attributes `WINDOW_S = 300` and `MAX_KEYS = 2048`; `__init__(self, *, clock: Callable[[], float] = time.monotonic)`.
  - `error` fields: `logger` (`record.name`), `exc_type` (`record.exc_info[0].__name__` when the record carries an exception, else `record.levelname`), `message` (`record.getMessage()`, first 500 characters).
  - De-dup key `(scan_id, logger, exc_type, str(record.msg))` inside a scan (the first occurrence per scan is written); `(logger, exc_type, str(record.msg))` outside a scan (written again once 300 s have passed since the last written one).
  - Swallow tag `infra.event_handlers.error`.
  - V261-6 adds `DiscordRateLimitHandler`, `install_event_handlers`, `uninstall_event_handlers` to this module.

- [ ] **Step 1: Write the failing tests**

`tests/infra/test_event_error_handler.py`:

```python
"""v261: ERROR+ log records become `error` events, one per (logger, type,
message template) per scan, or per 5 minutes outside scans."""
import datetime as dt
import json
import logging

import pytest

from swingbot import config
from swingbot.core.infra import events, logsetup
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.infra.event_handlers import ErrorEventHandler

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)
SITE = logging.getLogger("tests.infra.error_site")

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED)
    swallowed_mod.reset()
    yield tmp_path
    swallowed_mod.reset()

@pytest.fixture
def clock():
    return [1000.0]

@pytest.fixture
def handler(clock, monkeypatch):
    h = ErrorEventHandler(clock=lambda: clock[0])
    SITE.addHandler(h)
    monkeypatch.setattr(SITE, "propagate", False)
    yield h
    SITE.removeHandler(h)

def _lines(edir):
    path = edir / "events-2026-12-02.jsonl"
    return [json.loads(r) for r in path.read_bytes().splitlines()] if path.exists() else []

def test_it_is_an_error_level_handler():
    h = ErrorEventHandler()
    assert h.level == logging.ERROR and ErrorEventHandler.WINDOW_S == 300

def test_the_same_error_50_times_in_one_scan_is_one_event(edir, handler):
    with logsetup.scan_context("S1430ab"):
        for _ in range(50):
            SITE.error("quote fetch failed for %s", "AAPL")
    [line] = _lines(edir)
    assert (line["event"], line["scan_id"], line["logger"], line["exc_type"], line["message"]) == (
        "error", "S1430ab", SITE.name, "ERROR", "quote fetch failed for AAPL")

def test_the_template_not_the_arguments_is_the_key(edir, handler):
    with logsetup.scan_context("S1430ab"):
        SITE.error("quote fetch failed for %s", "AAPL")
        SITE.error("quote fetch failed for %s", "MSFT")
        SITE.error("store write failed")
    assert [l["message"] for l in _lines(edir)] == ["quote fetch failed for AAPL", "store write failed"]

def test_the_same_error_in_the_next_scan_is_written_again(edir, handler):
    for scan in ("S1430ab", "S1435cd"):
        with logsetup.scan_context(scan):
            SITE.error("boom")
            SITE.error("boom")
    assert [l["scan_id"] for l in _lines(edir)] == ["S1430ab", "S1435cd"]

def test_outside_scans_it_repeats_after_five_minutes(edir, handler, clock):
    SITE.error("refresher step failed")
    clock[0] += 299
    SITE.error("refresher step failed")
    clock[0] += 2                                 # 301 s after the written one
    SITE.error("refresher step failed")
    assert [l["scan_id"] for l in _lines(edir)] == [None, None]

def test_exc_type_is_the_exception_class_else_the_level(edir, handler):
    try:
        {}["missing"]
    except KeyError:
        SITE.exception("lookup failed")
    SITE.critical("bot is going down")
    assert [l["exc_type"] for l in _lines(edir)] == ["KeyError", "CRITICAL"]

def test_the_message_is_capped_at_500_characters(edir, handler):
    SITE.error("x" * 2000)
    assert len(_lines(edir)[0]["message"]) == 500

def test_warnings_are_not_errors(edir, handler):
    SITE.warning("slow provider")
    assert _lines(edir) == []

@pytest.mark.parametrize("failure", [OSError(28, "No space left on device"),
                                     events.EventCatalogueError("event 'error' missing: message")])
def test_a_failing_emit_never_reaches_the_code_that_logged(edir, handler, monkeypatch, failure):
    def broken(name, **fields):
        raise failure
    monkeypatch.setattr(events, "emit", broken)
    SITE.error("boom")                            # must not raise
    assert swallowed_mod.snapshot()["infra.event_handlers.error"]["count"] == 1

def test_the_dedup_memory_stays_bounded(edir, handler, monkeypatch):
    monkeypatch.setattr(events, "emit", lambda name, **fields: None)
    for n in range(ErrorEventHandler.MAX_KEYS + 500):
        SITE.error("distinct %d" % n)
    assert len(handler._seen) <= ErrorEventHandler.MAX_KEYS
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_event_error_handler.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.infra.event_handlers'`.

- [ ] **Step 3: Create `swingbot/core/infra/event_handlers.py`**

Stdlib plus the leaf modules `events`, `logsetup` and `swallowed` (bare-name import `from swingbot.core.infra.swallowed import swallowed`). Docstring: the two logging-to-event bridges of v261; installed by bot, admin and refresher (V261-6, V261-13); a failure inside a handler is swallowed and never reaches the code that logged; `events.record`'s thread-local guard stops recursion.

`ErrorEventHandler(logging.Handler)`:
- `__init__(*, clock=time.monotonic)`: `super().__init__(level=logging.ERROR)`; `self._clock`; `self._seen: dict[tuple, float] = {}`; `self._scan: str | None = None`; `self._guard = threading.Lock()`.
- `emit(record)`:

```python
    def emit(self, record: logging.LogRecord) -> None:
        try:
            fields = _error_fields(record)
            if self._is_duplicate(fields, str(record.msg)):
                return
            events.emit("error", **fields)
        except Exception as exc:
            swallowed(log, "infra.event_handlers.error", exc)
```

  (`swallowed` logs at WARNING, below this handler's level, so it cannot loop back here.)
- `_is_duplicate(fields, template) -> bool` under `self._guard`: `scan_id = logsetup.scan_id_var.get()`; `base = (fields["logger"], fields["exc_type"], template)`. Inside a scan (`scan_id != logsetup.NO_SCAN`) delegate to `_seen_in_scan(scan_id, base)`: when `scan_id` differs from `self._scan`, drop every 4-tuple key (the previous scan's) and remember the new scan; the key `(scan_id, *base)` is a duplicate when already present, otherwise record it. Outside a scan delegate to `_seen_recently(base)`: a duplicate when its last written time is less than `WINDOW_S` ago, otherwise stamp `self._clock()`. Before inserting, clear `self._seen` when it holds `MAX_KEYS` entries (the bound the test checks).
- `_error_fields(record) -> dict` (module function): `{"logger": record.name, "exc_type": <class name or record.levelname>, "message": record.getMessage()[:500]}`.

`log = logging.getLogger(__name__)` at module level.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_event_error_handler.py`
Expected: PASS (11 passed — the failure test runs twice).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (`infra.event_handlers.error` is valid and unique; the untagged count does not rise).

Run: `python -m radon cc -s -n C swingbot/core/infra/event_handlers.py`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/event_handlers.py tests/infra/test_event_error_handler.py
git commit -m "feat(v261): error log records become de-duplicated error events"
```

### Task V261-6: Discord rate-limit handler and handler install in bot/admin

**Model:** sonnet — parses one pinned discord.py warning and wires an idempotent install into two existing logging setups.

**Files:**
- Modify: `swingbot/core/infra/event_handlers.py` (append)
- Modify: `swingbot/bot_core.py:20-26` (`configure_bot_logging`)
- Modify: `admin_ui.py:52-61` (`setup_logging`) and its imports (l.23-24)
- Modify: `tests/conftest.py:213-231` (`restore_root_logging` also uninstalls the event handlers) — not in the index ledger's file list for this task; V261-3 edits the same file earlier and nothing parallel touches it
- Create: `tests/infra/test_event_discord_handler.py`

**Interfaces:**
- Consumes: `ErrorEventHandler` (V261-5); `events.emit` (V261-2); `swallowed`.
- Produces (index `## Contracts`):
  - `class DiscordRateLimitHandler(logging.Handler)` — level `WARNING`, attached to `logging.getLogger("discord.http")`.
  - `ratelimit.hit` from discord: `service="discord"`, `endpoint="<METHOD> <path>"` (scheme, host and `/api/v<N>` stripped, query dropped, every run of 15+ digits replaced by `{id}`), `retry_after_s: float`.
  - `install_event_handlers() -> None` — idempotent; one `ErrorEventHandler` on the root logger and one `DiscordRateLimitHandler` on `discord.http`, each marked `_swingbot_events = True`. `uninstall_event_handlers() -> None` removes and closes every marked handler on both loggers and nothing else.
  - Swallow tag `infra.event_handlers.discord`.
  - V261-13 calls `install_event_handlers()` from the refresher.

discord.py 2.7.1 (`requirements.txt:22`) logs each 429 on `discord.http` as the test's `RETRY` or `TOO_LONG` text with args `(method, url, retry_after)`; the `Global rate limit has been hit` line that follows a global 429 is not counted again.

- [ ] **Step 1: Write the failing tests**

`tests/infra/test_event_discord_handler.py`:

```python
"""v261: discord.py's 429 warning becomes one `ratelimit.hit` event (service discord).

Pinned to discord.py 2.7.1. A discord.py upgrade must re-check the warning text
this parses (discord/http.py, `_log.warning(... 'responded with 429' ...)`):
test_the_parsed_text_is_still_in_discord_py fails first when it changes."""
import datetime as dt
import inspect
import json
import logging

import discord
import discord.http
import pytest

from swingbot import bot_core, config
from swingbot.core.infra import events
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.infra.event_handlers import (DiscordRateLimitHandler, ErrorEventHandler,
                                                 install_event_handlers, uninstall_event_handlers)

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)
RETRY = "We are being rate limited. %s %s responded with 429. Retrying in %.2f seconds."
TOO_LONG = ("We are being rate limited. %s %s responded with 429. "
            "Timeout of %.2f was too long, erroring instead.")
DISCORD_LOG = logging.getLogger("discord.http")
URL = "https://discord.com/api/v10/channels/1234567890123456789/messages"

@pytest.fixture
def edir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVENTS_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(config, "EVENTS_ENABLED", True, raising=False)
    monkeypatch.setattr(events, "_clock", lambda: WED)
    swallowed_mod.reset()
    yield tmp_path
    swallowed_mod.reset()

@pytest.fixture
def handler(monkeypatch):
    h = DiscordRateLimitHandler()
    DISCORD_LOG.addHandler(h)
    monkeypatch.setattr(DISCORD_LOG, "propagate", False)
    yield h
    DISCORD_LOG.removeHandler(h)

@pytest.fixture
def clean_handlers(restore_root_logging):
    yield restore_root_logging
    uninstall_event_handlers()

def _lines(edir):
    path = edir / "events-2026-12-02.jsonl"
    return [json.loads(r) for r in path.read_bytes().splitlines()] if path.exists() else []

def _marked(logger, cls):
    return [h for h in logger.handlers if isinstance(h, cls) and getattr(h, "_swingbot_events", False)]

def test_discord_py_is_the_pinned_version():
    assert discord.__version__ == "2.7.1", "re-check the 429 warning text this handler parses"

def test_the_parsed_text_is_still_in_discord_py():
    source = inspect.getsource(discord.http)
    assert RETRY in source and "Timeout of %.2f was too long, erroring instead." in source
    assert discord.http._log.name == "discord.http"

def test_a_429_warning_becomes_one_ratelimit_event(edir, handler):
    DISCORD_LOG.warning(RETRY, "POST", URL, 1.25)
    [line] = _lines(edir)
    assert (line["event"], line["service"], line["endpoint"], line["retry_after_s"]) == (
        "ratelimit.hit", "discord", "POST /channels/{id}/messages", 1.25)

def test_the_erroring_variant_counts_too(edir, handler):
    DISCORD_LOG.warning(TOO_LONG, "PATCH", URL + "/1234567890123456780", 75.0)
    assert _lines(edir)[0]["endpoint"] == "PATCH /channels/{id}/messages/{id}"

def test_the_query_string_is_dropped_and_short_numbers_kept(edir, handler):
    DISCORD_LOG.warning(RETRY, "GET", "https://discord.com/api/v10/guilds/42/members?limit=50", 0.5)
    assert _lines(edir)[0]["endpoint"] == "GET /guilds/42/members"

def test_the_global_follow_up_and_other_warnings_are_not_counted(edir, handler):
    DISCORD_LOG.warning("Global rate limit has been hit. Retrying in %.2f seconds.", 3.0)
    DISCORD_LOG.warning("Shard ID %s has stopped responding to the gateway.", 0)
    assert _lines(edir) == []

def test_a_malformed_429_record_is_swallowed(edir, handler):
    DISCORD_LOG.warning(RETRY, "POST", URL, "soon")    # getMessage() raises inside the handler: swallowed
    DISCORD_LOG.warning("We are being rate limited. responded with 429.")   # no args: parser returns None
    assert _lines(edir) == []

def test_a_failing_emit_never_reaches_discord_py(edir, handler, monkeypatch):
    def broken(name, **fields):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(events, "emit", broken)
    DISCORD_LOG.warning(RETRY, "POST", URL, 1.0)        # must not raise
    assert swallowed_mod.snapshot()["infra.event_handlers.discord"]["count"] == 1

def test_install_is_idempotent_and_uninstall_removes_only_ours(clean_handlers):
    other = logging.NullHandler()
    DISCORD_LOG.addHandler(other)
    try:
        install_event_handlers()
        install_event_handlers()
        assert len(_marked(logging.getLogger(), ErrorEventHandler)) == 1
        assert len(_marked(DISCORD_LOG, DiscordRateLimitHandler)) == 1
        uninstall_event_handlers()
        assert _marked(logging.getLogger(), ErrorEventHandler) == []
        assert _marked(DISCORD_LOG, DiscordRateLimitHandler) == []
        assert other in DISCORD_LOG.handlers
    finally:
        DISCORD_LOG.removeHandler(other)

def test_bot_logging_installs_the_event_handlers(tmp_path, monkeypatch, clean_handlers):
    monkeypatch.setattr(config, "LOG_FILE", str(tmp_path / "bot.log"))
    bot_core.configure_bot_logging()
    bot_core.configure_bot_logging()
    assert len(_marked(logging.getLogger(), ErrorEventHandler)) == 1
    assert len(_marked(DISCORD_LOG, DiscordRateLimitHandler)) == 1

def test_admin_logging_installs_the_event_handlers(tmp_path, monkeypatch, clean_handlers):
    import admin_ui
    monkeypatch.setattr(config, "ADMIN_LOG_FILE", str(tmp_path / "admin.log"))
    admin_ui.setup_logging()
    assert len(_marked(logging.getLogger(), ErrorEventHandler)) == 1
    assert len(_marked(DISCORD_LOG, DiscordRateLimitHandler)) == 1
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_event_discord_handler.py`
Expected: FAIL — `ImportError: cannot import name 'DiscordRateLimitHandler'`.

- [ ] **Step 3: Implement the handler and the install pair in `event_handlers.py`**

- `_ENDPOINT_PREFIX = re.compile(r"^https?://[^/]+/api/v\d+")`, `_SNOWFLAKE = re.compile(r"\d{15,}")`, `_MARK = "_swingbot_events"`, `_DISCORD_LOGGER = "discord.http"`.
- `_discord_endpoint(method, url) -> str`: `str(url)` without `_ENDPOINT_PREFIX`, cut at the first `?`, snowflakes → `{id}`; returns `f"{str(method).upper()} {path}"`.
- `_discord_ratelimit(record) -> dict | None`: `None` unless `"responded with 429" in str(record.msg)` and `record.args` is a tuple of at least 3; else `{"service": "discord", "endpoint": _discord_endpoint(args[0], args[1]), "retry_after_s": float(args[2])}`.
- `DiscordRateLimitHandler(logging.Handler)`: `__init__` → `super().__init__(level=logging.WARNING)`; `emit(record)`:

```python
    def emit(self, record: logging.LogRecord) -> None:
        try:
            record.getMessage()                       # a record discord.py could not format is not a 429 we can trust
            fields = _discord_ratelimit(record)
            if fields is not None:
                events.emit("ratelimit.hit", **fields)
        except Exception as exc:
            swallowed(log, "infra.event_handlers.discord", exc)
```

  `swallowed` logs on this module's logger, not on `discord.http`, so it cannot loop back here.
- `install_event_handlers()`: for `(logging.getLogger(), ErrorEventHandler)` and `(logging.getLogger(_DISCORD_LOGGER), DiscordRateLimitHandler)`, add a new instance with `setattr(handler, _MARK, True)` unless the logger already has a handler of that class carrying the mark. Docstring: called after `configure_logging`; that function only removes handlers carrying its own `_swingbot_logsetup` mark, so the two never fight; the handler sees what the logger's effective level (from `LOG_LEVEL`) lets through.
- `uninstall_event_handlers()`: on both loggers, remove and `close()` every handler carrying `_MARK`.

- [ ] **Step 4: Install in the bot and the admin**

`swingbot/bot_core.py` `configure_bot_logging`, after the `configure_logging(...)` call:

```python
    # v261: ERROR records -> `error` events, discord.py 429 warnings -> `ratelimit.hit`.
    install_event_handlers()
```

with `from swingbot.core.infra.event_handlers import install_event_handlers` beside the `logsetup` import (l.17). `admin_ui.py` `setup_logging`, after `configure_logging(...)` and before the werkzeug pin, the same call, importing it beside `logsetup` (l.24). Both functions keep their docstrings; add one sentence each naming the event handlers.

- [ ] **Step 5: Let `restore_root_logging` remove them**

At the end of `restore_root_logging` in `tests/conftest.py` (after `root.setLevel(saved_level)`):

```python
    # v261: configure_bot_logging / setup_logging also install event handlers,
    # one of them on the discord.http logger, which the root snapshot above misses.
    from swingbot.core.infra.event_handlers import uninstall_event_handlers
    uninstall_event_handlers()
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_event_discord_handler.py`
Expected: PASS (11 passed).

Run: `python scripts/dev/testrun.py file tests/infra/test_bot_core_logging.py`
Expected: PASS (`test_importing_bot_core_installs_no_handlers` still sees no file handler: the install runs only inside `configure_bot_logging`).

Run: `python scripts/dev/testrun.py file tests/admin/test_admin_logging.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (`infra.event_handlers.discord` valid and unique; untagged count unchanged).

Run: `python -m radon cc -s -n C swingbot/core/infra/event_handlers.py swingbot/bot_core.py admin_ui.py`
Expected: no line for any function this task wrote or touched.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/infra/event_handlers.py swingbot/bot_core.py admin_ui.py tests/conftest.py tests/infra/test_event_discord_handler.py
git commit -m "feat(v261): discord 429 warnings become ratelimit.hit events; bot and admin install the event handlers"
```
