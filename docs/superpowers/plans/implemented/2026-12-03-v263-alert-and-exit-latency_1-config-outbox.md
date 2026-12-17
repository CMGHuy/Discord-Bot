# v263 — Alert and exit latency, part 1: switches, events, alert outbox, delivery

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part A (switch, durable alert outbox, heat reserve), § Part B (switch), § Goals and measurement, § Error handling, § Rollout
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation (including the cross-plan edges) and Handoff live there and bind every task below.

This part lays the ground the scan and stream parts build on, and changes no
behaviour while both switches stay `off`. V263-1 adds the three switches.
V263-2 widens the v261 event catalogue (`alert.suppressed`, `stream.down`,
`stream.up`, `scan_start_to_post_s`, `source`) and gives `alert.posted` a real
"frame analysed → Discord ack" clock. V263-3 adds the `alert` kind to the
durable `notify_queue`: a stub written before `log_trade` and held 120 s, then
a fill carrying the rendered embeds that makes the row due (index Handoff 9).
V263-4 teaches the lifecycle drain to send `alert` rows through the same
per-alert body `_send_alerts` uses, credits early posts against the per-scan
cap, and adds the coalescing waker that kicks the drain from the consumer
thread (index Handoff 10, 11).

Cross-plan: V263-1 needs V261-1 merged; V263-2 needs V261-2, V261-11 and
V261-12 merged. An implementer who finds those files or symbols missing stops
and reports (index § Parallelisation, Cross-plan).

---

# Phase 1 — Switches and events

### Task V263-1: Config keys `ALERT_EARLY_POST`, `HEAT_EARLY_RESERVE_PCT`, `STREAM_MONITOR`

**Model:** haiku — three `Field` rows, two `_MODE_VALUES` entries, one clamp table and `.env.example` lines, against an existing test pattern.

**Files:**
- Modify: `swingbot/config.py` — three `Field` rows (placement below), `_MODE_VALUES` (l.1822), a new `_CLAMPED_FLOATS` table beside `_POSITIVE_FLOATS` (l.1850) and one branch in `_cast` (l.1869)
- Modify: `.env.example` — three keys with comment lines (placement below)
- Create: `tests/test_config_v263_keys.py` (root `tests/` files already belong to a suite, as `tests/test_config_v171_keys.py` does; no `suites.toml` change)

**Interfaces:**
- Consumes: nothing new. V261-1 (`config.PROCESS_ROLE`, `EVENTS_ENABLED`) must be merged first so `config.py` and `.env.example` are edited on its shape (index § Parallelisation, Cross-plan). `PROCESS_ROLE` is only named in the `STREAM_MONITOR` help text here.
- Produces (index Contracts, V263-1): `config.ALERT_EARLY_POST: str` (`"off"`/`"on"`), `config.HEAT_EARLY_RESERVE_PCT: float` (0.0–90.0), `config.STREAM_MONITOR: str` (`"off"`/`"on"`). All three hot-reloadable (the `Field` default), `search_class` left at its default `"excluded"`.

**Placement** (keep these anchors; other plans add fields elsewhere):
- `ALERT_EARLY_POST` in `"Scanning & Session"`, directly after `HEALTH_ALERT_AFTER_FAILURES` (l.171-175). `.env.example`: after `HEALTH_ALERT_AFTER_FAILURES=3` (l.80), before the `# --- Trade Filters & Risk ---` line.
- `HEAT_EARLY_RESERVE_PCT` in `"Account Defaults"`, directly after `PORTFOLIO_HEAT_CAP_PCT` (l.611-616). `.env.example`: after `PORTFOLIO_HEAT_CAP_PCT=6.0` (l.360).
- `STREAM_MONITOR` in `"Data Sources"`, directly after `ALPACA_DATA_FEED_LIVE` (l.822-824). `.env.example`: after `ALPACA_DATA_FEED_LIVE=iex` (l.472). Not after the v171 block: `tests/test_config_v171_keys.py::test_fields_sit_together_after_the_spot_quote_age` pins that block contiguous.

**Values:**

| attr | section | label | type | default | extra |
|---|---|---|---|---|---|
| `ALERT_EARLY_POST` | Scanning & Session | `Post alerts as each ticker finishes` | `select` | `off` | `options=["off", "on"]` |
| `HEAT_EARLY_RESERVE_PCT` | Account Defaults | `Heat reserve for the end-of-scan pass (%)` | `float` | `25` | `min=0, max=90, step=5` |
| `STREAM_MONITOR` | Data Sources | `Stream open and pending symbols (Alpaca IEX)` | `select` | `off` | `options=["off", "on"]` |

Help texts (each starts with `v263.`):
- `ALERT_EARLY_POST`: "v263. 'off' = alerts post once the whole scan finishes (today). 'on' = the scheduled session scan posts each alert as soon as its ticker is analysed, through the durable alert outbox; manual /scan, recap, the admin-UI scan, strategy-pass and short-universe alerts keep the end-of-scan path. Read once per scan; a SIGHUP never changes it mid-scan."
- `HEAT_EARLY_RESERVE_PCT`: "v263. With ALERT_EARLY_POST=on, early posts may fill portfolio heat only up to the cap minus this share of it (25 = early posts stop at 75 % of PORTFOLIO_HEAT_CAP_PCT). A plan that would dip into the reserve is held and decided best-first at scan end. Clamped to 0-90. Ignored when ALERT_EARLY_POST=off."
- `STREAM_MONITOR`: "v263. 'on' = open positions and pending entries (max 30 symbols) are watched on Alpaca's IEX trade stream; a print at a stop, target or entry wakes the existing monitors at once instead of waiting for the 60 s poll. A touch is a wake-up, never a fill. Connects only in the bot container (SWINGBOT_CONTAINER=bot), 04:00-20:00 ET on trading days; Alpaca allows one stream per account, so a dev instance never connects. 'off' closes the socket at the next 60 s resync."

`.env.example` comment lines are the help text condensed to 2–3 `#` lines, then `KEY=default` (`ALERT_EARLY_POST=off`, `HEAT_EARLY_RESERVE_PCT=25`, `STREAM_MONITOR=off`).

- [ ] **Step 1: Write the failing tests** — create `tests/test_config_v263_keys.py`

```python
"""v263: the early-post, heat-reserve and stream-monitor switches (spec § Switch, § Heat reserve)."""
import math
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (section, type, default, anchor field it follows).
V263_FIELDS = {
    "ALERT_EARLY_POST": ("Scanning & Session", "select", "off", "HEALTH_ALERT_AFTER_FAILURES"),
    "HEAT_EARLY_RESERVE_PCT": ("Account Defaults", "float", "25", "PORTFOLIO_HEAT_CAP_PCT"),
    "STREAM_MONITOR": ("Data Sources", "select", "off", "ALPACA_DATA_FEED_LIVE"),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V263_FIELDS))
def test_field_is_a_hot_reloadable_excluded_knob(attr):
    field = _field(attr)
    section, kind, default, _anchor = V263_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (attr, section, kind, default)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert field.help.startswith("v263.")


@pytest.mark.parametrize("attr", sorted(V263_FIELDS))
def test_field_sits_directly_after_its_anchor(attr):
    attrs = [f.attr for f in config.FIELDS]
    assert attrs[attrs.index(V263_FIELDS[attr][3]) + 1] == attr


@pytest.mark.parametrize("attr", ["ALERT_EARLY_POST", "STREAM_MONITOR"])
def test_switch_is_off_or_on_and_a_typo_falls_back_to_off(attr):
    field = _field(attr)
    assert [value for value, _label in field.options] == ["off", "on"]
    assert config._MODE_VALUES[attr] == ("off", "on")
    assert config._cast(field, "ON") == "on"
    assert config._cast(field, "off") == "off"
    assert config._cast(field, "shadow") == "off"
    assert config._cast(field, "") == "off"


def test_reserve_casts_to_a_float_and_is_clamped_to_0_90():
    field = _field("HEAT_EARLY_RESERVE_PCT")
    assert (field.min, field.max, field.step) == (0, 90, 5)
    assert config._cast(field, "25") == 25.0
    assert isinstance(config._cast(field, "25"), float)
    assert config._cast(field, "0") == 0.0
    assert config._cast(field, "90") == 90.0
    assert config._cast(field, "150") == 90.0
    assert config._cast(field, "-5") == 0.0


@pytest.mark.parametrize("raw", ["nan", "inf", "-inf", "abc"])
def test_a_non_finite_or_garbage_reserve_is_a_parse_failure(raw):
    with pytest.raises(ValueError):
        config._cast(_field("HEAT_EARLY_RESERVE_PCT"), raw)


@pytest.mark.parametrize("attr", sorted(V263_FIELDS))
def test_env_example_lists_the_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V263_FIELDS[attr][2]}\n" in text


def test_module_attributes_hold_valid_values():
    for attr in V263_FIELDS:
        assert hasattr(config, attr), attr
    assert config.ALERT_EARLY_POST in ("off", "on")
    assert config.STREAM_MONITOR in ("off", "on")
    assert isinstance(config.HEAT_EARLY_RESERVE_PCT, float)
    assert not math.isnan(config.HEAT_EARLY_RESERVE_PCT)
    assert 0.0 <= config.HEAT_EARLY_RESERVE_PCT <= 90.0
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/test_config_v263_keys.py`
Expected: FAIL — `StopIteration` in `_field` (no such `Field`) and the `.env.example` assertions.

- [ ] **Step 3: Add the three `Field` rows** at the anchors above, with the table's values and help texts. Key and attr are both the name in the table.

- [ ] **Step 4: Register the modes and the clamp in `swingbot/config.py`**

- `_MODE_VALUES`: add `"ALERT_EARLY_POST": ("off", "on")` and `"STREAM_MONITOR": ("off", "on")`. `_MODE_FALLBACK` needs no entry (its fallback is `"off"`).
- Beside `_POSITIVE_FLOATS`, add:

```python
# v263: floats clamped into [lo, hi]; a non-finite value is a parse failure, so
# _apply_env falls back to the field default exactly as for _POSITIVE_FLOATS.
_CLAMPED_FLOATS = {"HEAT_EARLY_RESERVE_PCT": (0.0, 90.0)}


def _cast_clamped_float(attr: str, raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError(f"must be a finite number, got {raw!r}")
    lo, hi = _CLAMPED_FLOATS[attr]
    return min(max(value, lo), hi)
```

- In `_cast`, directly after the `_POSITIVE_FLOATS` branch: `if f.attr in _CLAMPED_FLOATS: return _cast_clamped_float(f.attr, raw)`.

- [ ] **Step 5: Add the three keys to `.env.example`** at the anchors above (comment lines, then `KEY=default`).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/test_config_v263_keys.py`
Expected: PASS (17 passed).

Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Expected: PASS — every `Field` key is in `.env.example` and no extra key appears.

Run: `python scripts/dev/testrun.py file tests/test_config_v171_keys.py`
Expected: PASS — the v171 block is still contiguous after `SPOT_QUOTE_MAX_AGE_SECONDS`.

Run: `python -m radon cc -s -n C swingbot/config.py`
Expected: no line for `_cast` or `_cast_clamped_float` (any other line is a pre-existing legacy function, unchanged).

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v263_keys.py
git commit -m "feat(v263): ALERT_EARLY_POST, HEAT_EARLY_RESERVE_PCT and STREAM_MONITOR switches"
```

### Task V263-2: Catalogue rows and fields; analysed-at clock; `source` on exits

**Model:** sonnet — small edits across four modules another plan creates (v261), where the existing tests assert exact event dicts and must move with the fields.

**Files:**
- Modify (created by V261-2): `swingbot/core/infra/event_catalogue.py` — two rows widened, three rows added, `EXIT_SOURCES`
- Modify (created by V261-11): `swingbot/core/scanning/scan_events.py` — `note_analysed`, `analysed_at` and their bounded registry
- Modify: `swingbot/commands/scanning/alerts.py` — `import time`; `_emit_alert_posted` (added by V261-12) gains `analysed_at` and the two latency fields
- Modify: `swingbot/commands/scanning/loops.py` — `_emit_exits` (added by V261-12) gains `source` and `touch_to_detect_s`
- Modify (created by V261-2): `tests/infra/test_event_catalogue.py` — the `SPEC` table
- Modify (created by V261-12): `tests/commands/test_latency_events.py` — two `alert.posted` expectations and the `_exit` helper
- Create: `tests/commands/test_latency_events_v263.py` (`tests/commands/` already belongs to the `discord` suite)

**Interfaces:**
- Consumes (v261, must be merged: index § Parallelisation, Cross-plan): `event_catalogue.CATALOGUE` (a `MappingProxyType` of `frozenset`s), `event_catalogue.problem(name, fields)`, `event_catalogue.EXIT_KINDS`; `events.emit(name, **fields)`; `scan_events.seconds_since_scan_start(now=None) -> float | None`, `scan_events._started_at`; `alerts._emit_alert_posted(plan)` called once in `_post_alert` right after `log_posted(...)`; `loops._EXIT_KINDS = {"loss": "stop", "win": "target"}` and `loops._emit_exits(ticker, trades, kind=None)` called twice in `_check_open_ticker`.
- Produces (index Contracts, V263-2):
  - `event_catalogue.CATALOGUE`: `alert.posted` → `{ticker, horizon, direction, signal_to_post_s, scan_start_to_post_s}`; `exit.detected` → `{ticker, kind, touch_to_detect_s, source}`; new `alert.suppressed` → `{ticker, by_ticker, score, by_score}` (V263-7 emits it); new `stream.down` → `{reason, symbols}` and `stream.up` → `{down_s, symbols}` (V263-16 emits them). `event_catalogue.EXIT_SOURCES = ("poll", "stream")`.
  - `scan_events.note_analysed(plan_id: str, at: float) -> None`, `scan_events.analysed_at(plan_id: str) -> float | None` — wall-clock `time.time()` values, thread-safe, at most `_ANALYSED_MAX = 500` entries (oldest evicted). V263-7 calls `note_analysed` from the scan's consumer thread; V263-4 reads the value through the outbox payload.
  - `alerts._emit_alert_posted(plan, *, analysed_at: float | None = None) -> None`. V263-4 passes `analysed_at` from `_post_alert`.
  - `loops._emit_exits(ticker: str, trades: list, kind: str | None = None, *, source: str = "poll", touch_to_detect_s: float | None = None) -> None`. V263-18 and V263-19 pass `source="stream"`.

**Design.**

- **`signal_to_post_s`** (index Handoff 16) is now "frame analysed → Discord ack": `round(max(0.0, time.time() - at), 3)` where `at` is the `analysed_at` argument, else `scan_events.analysed_at(plan.plan_id)`, else unknown → `None`. Alerts with no stamp (strategy pass, short scan, legacy) report `None`, never the old scan-start value. The clamp at 0 guards a wall-clock step backwards.
- **`scan_start_to_post_s`** takes over v261's interim value: `scan_events.seconds_since_scan_start()` (goals table row 2). The reader (V261-15) keeps reading `signal_to_post_s`; no reader change.
- **Registry.** `scan_events` keeps an `OrderedDict[str, float]` behind a `threading.Lock`. `note_analysed` ignores an empty `plan_id` or a `None` `at`, stores `float(at)`, moves the key to the newest end, and evicts from the oldest end past 500. `analysed_at` is a non-destructive read (a retried send must find it again) and returns `None` for an empty or unknown id. 500 is ample: a scan posts at most `MAX_ALERTS_PER_SCAN` alerts, and a restart loses the registry, which is why the outbox payload carries the stamp (V263-3).
- **`source`** must be one of `EXIT_SOURCES`; anything else raises `ValueError("unknown exit source ...")` before any emit, so a wiring typo fails its test rather than writing an unreadable event. Every existing call stays `source="poll"`, `touch_to_detect_s=None` (the defaults).
- Edits to v261 files touch only the rows and functions named here. If the v261 `SPEC` table holds rows another plan has added since, keep them.

- [ ] **Step 1: Update the v261 tests**

In `tests/infra/test_event_catalogue.py`, the `SPEC` mapping gets exactly these changes (every other row unchanged):

```python
    "alert.posted": {"ticker", "horizon", "direction", "signal_to_post_s", "scan_start_to_post_s"},
    "exit.detected": {"ticker", "kind", "touch_to_detect_s", "source"},
    "alert.suppressed": {"ticker", "by_ticker", "score", "by_score"},     # v263
    "stream.down": {"reason", "symbols"},                                 # v263
    "stream.up": {"down_s", "symbols"},                                   # v263
```

and `test_enum_values_match_the_spec` gains `assert cat.EXIT_SOURCES == ("poll", "stream")`.

In `tests/commands/test_latency_events.py`:

```python
def test_a_posted_plan_alert_is_one_event_with_the_scan_start_latency(emitted, quiet_post, monkeypatch):
    """v263: the scan-start figure moved to scan_start_to_post_s; with no analysed stamp
    signal_to_post_s is null, never the scan-start value."""
    monkeypatch.setattr(scan_events, "seconds_since_scan_start", lambda now=None: 42.5)
    monkeypatch.setattr(scan_events, "analysed_at", lambda plan_id: None)
    _post(_Channel(), PLAN)
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w",
                                         "direction": "bullish", "signal_to_post_s": None,
                                         "scan_start_to_post_s": 42.5})]


def test_before_any_scan_the_latency_is_null_not_zero(emitted, quiet_post, monkeypatch):
    monkeypatch.setattr(scan_events, "_started_at", None)
    monkeypatch.setattr(scan_events, "analysed_at", lambda plan_id: None)
    _post(_Channel(), PLAN)
    [(_, fields)] = emitted
    assert fields["scan_start_to_post_s"] is None and fields["signal_to_post_s"] is None
```

and the exit helper becomes:

```python
def _exit(ticker, kind):
    return ("exit.detected", {"ticker": ticker, "kind": kind, "touch_to_detect_s": None,
                              "source": "poll"})
```

- [ ] **Step 2: Write the new failing tests** — create `tests/commands/test_latency_events_v263.py`

```python
"""v263: the precise alert clock (frame analysed -> Discord ack), the scan-start
field, the analysed-at registry, and `source` on exit.detected.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
import threading
from collections import OrderedDict
from types import SimpleNamespace

import pytest

from swingbot.commands.scanning import alerts, loops
from swingbot.core.infra import event_catalogue, events
from swingbot.core.scanning import scan_events

PLAN = SimpleNamespace(plan_id="v263-p1", ticker="AAPL", horizon_key="2w", direction="bullish")


@pytest.fixture(autouse=True)
def clean_registry(monkeypatch):
    monkeypatch.setattr(scan_events, "_analysed", OrderedDict())


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture
def at_1010(monkeypatch):
    monkeypatch.setattr(alerts, "time", SimpleNamespace(time=lambda: 1010.0))
    monkeypatch.setattr(scan_events, "seconds_since_scan_start", lambda now=None: 95.0)


# --- catalogue ---------------------------------------------------------------

def test_the_new_rows_are_catalogued():
    cat = event_catalogue.CATALOGUE
    assert cat["alert.suppressed"] == frozenset({"ticker", "by_ticker", "score", "by_score"})
    assert cat["stream.down"] == frozenset({"reason", "symbols"})
    assert cat["stream.up"] == frozenset({"down_s", "symbols"})
    assert {"signal_to_post_s", "scan_start_to_post_s"} <= cat["alert.posted"]
    assert "source" in cat["exit.detected"]
    assert event_catalogue.EXIT_SOURCES == ("poll", "stream")


def test_a_suppression_with_scores_has_no_problem():
    fields = {"ticker": "MSFT", "by_ticker": "AAPL", "score": 61.0, "by_score": 74.5}
    assert event_catalogue.problem("alert.suppressed", fields) is None


# --- analysed-at registry ----------------------------------------------------

def test_a_noted_stamp_reads_back_and_an_unknown_id_is_none():
    scan_events.note_analysed("p1", 1000.5)
    assert scan_events.analysed_at("p1") == 1000.5
    assert scan_events.analysed_at("p1") == 1000.5          # the read does not consume it
    assert scan_events.analysed_at("nope") is None
    assert scan_events.analysed_at("") is None
    assert scan_events.analysed_at(None) is None


def test_an_empty_id_or_missing_stamp_is_ignored():
    scan_events.note_analysed("", 1.0)
    scan_events.note_analysed("p2", None)
    assert len(scan_events._analysed) == 0


def test_the_registry_keeps_the_newest_500():
    for n in range(501):
        scan_events.note_analysed(f"p{n}", float(n))
    assert len(scan_events._analysed) == scan_events._ANALYSED_MAX == 500
    assert scan_events.analysed_at("p0") is None
    assert scan_events.analysed_at("p1") == 1.0 and scan_events.analysed_at("p500") == 500.0


def test_renoting_refreshes_the_entry_so_it_is_not_the_next_evicted():
    for n in range(500):
        scan_events.note_analysed(f"p{n}", float(n))
    scan_events.note_analysed("p0", 7.0)
    scan_events.note_analysed("p-new", 9.0)
    assert scan_events.analysed_at("p0") == 7.0
    assert scan_events.analysed_at("p1") is None


def test_concurrent_writers_never_exceed_the_bound():
    def write(base):
        for n in range(300):
            scan_events.note_analysed(f"{base}-{n}", float(n))

    threads = [threading.Thread(target=write, args=(f"t{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(scan_events._analysed) == 500


# --- alert.posted --------------------------------------------------------------

def test_the_explicit_stamp_gives_signal_to_post(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0)
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w", "direction": "bullish",
                                         "signal_to_post_s": 10.0, "scan_start_to_post_s": 95.0})]


def test_without_an_argument_the_registry_stamp_is_used(emitted, at_1010):
    scan_events.note_analysed("v263-p1", 1004.25)
    alerts._emit_alert_posted(PLAN)
    assert emitted[0][1]["signal_to_post_s"] == 5.75


def test_the_argument_wins_over_the_registry(emitted, at_1010):
    scan_events.note_analysed("v263-p1", 900.0)
    alerts._emit_alert_posted(PLAN, analysed_at=1008.0)
    assert emitted[0][1]["signal_to_post_s"] == 2.0


def test_no_stamp_anywhere_is_null_not_the_scan_start_value(emitted, at_1010):
    alerts._emit_alert_posted(PLAN)
    assert emitted[0][1]["signal_to_post_s"] is None
    assert emitted[0][1]["scan_start_to_post_s"] == 95.0


def test_a_stamp_in_the_future_clamps_to_zero(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1020.0)
    assert emitted[0][1]["signal_to_post_s"] == 0.0


def test_the_value_is_rounded_to_milliseconds(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0 - 1 / 3)
    assert emitted[0][1]["signal_to_post_s"] == 10.333


def test_a_plan_less_alert_still_emits_nothing(emitted, at_1010):
    alerts._emit_alert_posted(None, analysed_at=1000.0)
    assert emitted == []


# --- exit.detected source --------------------------------------------------------

def test_the_default_source_is_poll_with_a_null_touch(emitted):
    loops._emit_exits("AAPL", [{"status": "loss"}])
    assert emitted == [("exit.detected", {"ticker": "AAPL", "kind": "stop",
                                          "touch_to_detect_s": None, "source": "poll"})]


def test_a_stream_exit_carries_its_touch_latency(emitted):
    loops._emit_exits("NVDA", [{"status": "win"}], source="stream", touch_to_detect_s=1.25)
    assert emitted == [("exit.detected", {"ticker": "NVDA", "kind": "target",
                                          "touch_to_detect_s": 1.25, "source": "stream"})]


def test_an_unknown_source_raises_before_any_emit(emitted):
    with pytest.raises(ValueError, match="unknown exit source"):
        loops._emit_exits("AAPL", [{"status": "loss"}], source="websocket")
    assert emitted == []


def test_the_position_monitor_still_reports_poll(emitted, monkeypatch):
    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit",
                        lambda ticker, live: [{"id": "t1", "status": "loss"}])
    monkeypatch.setattr(loops.trade_log, "check_near_tp_timeout", lambda ticker, live: [])
    asyncio.run(loops._check_open_ticker("AAPL", 100.0))
    assert [f["source"] for _, f in emitted] == ["poll"]
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events_v263.py`
Expected: FAIL — `AttributeError: ... scan_events has no attribute '_analysed'` (fixture), then `KeyError: 'alert.suppressed'`.

Run: `python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py`
Expected: FAIL — `test_the_catalogue_is_exactly_the_spec_table` and the `EXIT_SOURCES` assertion.

- [ ] **Step 4: Implement**

- `event_catalogue.py`: the five rows exactly as the Step 1 `SPEC` lines; `EXIT_SOURCES = ("poll", "stream")` beside `EXIT_KINDS`. The docstring's "a later spec fills values, never renames" holds: v263 adds fields and rows, renames none.
- `scan_events.py`: `import threading` and `from collections import OrderedDict`; module state `_ANALYSED_MAX = 500`, `_analysed: OrderedDict = OrderedDict()`, `_analysed_lock = threading.Lock()`; `note_analysed(plan_id, at)` and `analysed_at(plan_id)` per the Design.
- `alerts.py`: `import time` with the stdlib imports. Above `_emit_alert_posted`, a helper `_signal_to_post_s(plan, analysed_at: float | None) -> float | None` per the Design. `_emit_alert_posted(plan, *, analysed_at=None)` emits `ticker`, `horizon`, `direction` (unchanged `getattr` reads), `signal_to_post_s=_signal_to_post_s(plan, analysed_at)` and `scan_start_to_post_s=scan_events.seconds_since_scan_start()`. Its call in `_post_alert` is unchanged here (V263-4 passes `analysed_at`).
- `loops.py`: import `event_catalogue` beside `events`. `_emit_exits` gains the two keyword-only parameters, checks `source not in event_catalogue.EXIT_SOURCES` first (`raise ValueError(f"unknown exit source {source!r}")`), then emits `touch_to_detect_s=touch_to_detect_s, source=source` on each event. Update its docstring: `touch_to_detect_s` is the print-to-decision time for stream exits and `None` for poll exits.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events_v263.py`
Expected: PASS (18 passed).

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py`
Expected: PASS — V261-11's tests are untouched by the new registry.

Run: `python scripts/dev/testrun.py suite discord`
Expected: `0 failed` — every alert send in the suite now emits the extra field under the strict sandbox (V261-3); fix an emit site, never relax strict mode.

Run: `python -m radon cc -s -n C swingbot/commands/scanning/alerts.py swingbot/commands/scanning/loops.py swingbot/core/scanning/scan_events.py`
Expected: no line for `_signal_to_post_s`, `_emit_alert_posted`, `_emit_exits`, `note_analysed` or `analysed_at`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/infra/event_catalogue.py swingbot/core/scanning/scan_events.py swingbot/commands/scanning/alerts.py swingbot/commands/scanning/loops.py tests/infra/test_event_catalogue.py tests/commands/test_latency_events.py tests/commands/test_latency_events_v263.py
git commit -m "feat(v263): alert.posted frame-to-ack clock, exit source, suppression and stream events"
```

# Phase 2 — Durable alert outbox

### Task V263-3: Outbox `alert` kind: validator, repository `fill_payload`

**Model:** sonnet — a new kind on an existing validated queue and one repository method with a row lock; the shapes are fixed by the index Contracts.

**Files:**
- Modify: `swingbot/core/infra/lifecycle_events.py` — `KINDS` (l.10), new `_validate_alert_payload`, `_STATUS_VALIDATORS` (l.122), new public `validate_payload`
- Modify: `swingbot/core/db/repositories/notify_queue.py` — new method `NotifyQueueRepository.fill_payload` (after `reschedule`, l.137)
- Create: `tests/scanning/test_alert_outbox.py` (validator tests; V263-3b appends the outbox tests; `tests/scanning/` already belongs to the `scanning` suite)
- Create: `tests/db/test_notify_queue_alert_kind.py` (`tests/db/` already belongs to its suite)

Split from the ledger's V263-3 at the 20 KB cap: this task is the queue side; V263-3b adds `swingbot/core/scanning/alert_outbox.py` (`ALERT_KIND`, `ALERT_STUB_HOLD_S`, `stub_alert`, `fill_alert`).

**Interfaces:**
- Consumes: `lifecycle_events.make_event(*, transition_id, kind, target_channel_id, occurred_at, payload) -> dict` (validates; sets `blocked`/`last_error="destination_unresolved"` for a missing or non-decimal channel), `_identity`, `_aware`, `_validate_payload`, `_STATUS_VALIDATORS`; `NotifyQueueRepository.enqueue(event, *, conn=None)`, `_check_now`, `_record`, `_write`, `_tx`, `list_all`, `pending`.
- Produces (index Contracts, V263-3), consumed by V263-3b and V263-4:
  - `lifecycle_events.KINDS == ("trade_closed", "plan_transition", "market_shock", "bear_regime", "alert")`.
  - `lifecycle_events.validate_payload(kind: str, payload: dict) -> None` — public wrapper of `_validate_payload`.
  - `NotifyQueueRepository.fill_payload(event_id: str, updates: dict, *, now: datetime, conn=None) -> bool`.

**Design.**

- **The `alert` payload** (index Contracts, V263-3; Handoff 9): `plan_id` and `ticker` non-empty `str`; `occurred_at` aware ISO; `analysed_at` `None` or a finite `int`/`float` that is not a `bool`; `embed` and `simple_embed` `dict` or `None`; `chart_path` `str` or `None`. A stub carries the last three as `None`; the fill sets them.
- **`_validate_alert_payload(payload)`** checks `occurred_at` through `_aware` (so a bad time raises `"invalid_transition_time"`, the queue's existing code) and every other key through a table of `(key, predicate)` pairs, raising `ValueError("invalid_alert_payload")` on the first failure. Table-driven, it stays far under complexity 15. It is registered in `_STATUS_VALIDATORS` because an alert carries none of the lifecycle fields (`direction`, `prior_status`, ...).
- **No schema change.** `kind` and `payload` live in the `doc` JSON with no CHECK constraint (`schema-evolution.md`: a new value in an unconstrained field needs no revision). An older image's drain blocks an `alert` row as `malformed_payload`; the rollback note (spec § Rollout 5) is recorded by V263-21.
- **`fill_payload`** follows `retarget`'s shape: one `with self._tx(conn) as connection:` block; `SELECT ... FOR UPDATE` where `event_id` matches, `delivered_at IS NULL` and the lease is free (`lease_until IS NULL OR lease_until <= now`). No row → `False`. Otherwise it merges `updates` into a copy of the stored payload, runs `validate_payload(event["kind"], merged)` (a bad update raises `ValueError` and nothing is written), sets `payload = merged` and `next_attempt_at = now.isoformat()`, and `_write`s. A naive `now` raises `ValueError("timezone_required")` via `_check_now`. It is generic (any kind), but only the alert outbox calls it.
- The DB tests never call `claim_one`: the replica may hold other due rows. Lease and delivery state are set on the event before `enqueue` instead (`_values` promotes `lease_until`/`delivered_at`).

- [ ] **Step 1: Write the failing validator tests** — create `tests/scanning/test_alert_outbox.py`

```python
"""v263: the notify_queue `alert` kind -- its payload validator (V263-3) and the
two-phase stub/fill outbox with the PushEmbed round trip (V263-3b). No database."""
from datetime import datetime, timezone

import pytest

from swingbot.core.infra import lifecycle_events as le

NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


def _payload(**over):
    base = dict(plan_id="plan-abc", ticker="AAPL", occurred_at=NOW.isoformat(),
                analysed_at=1000.5, embed=None, simple_embed=None, chart_path=None)
    return {**base, **over}


def test_alert_is_appended_to_the_kinds():
    assert le.KINDS == ("trade_closed", "plan_transition", "market_shock", "bear_regime", "alert")


def test_a_stub_and_a_filled_payload_are_valid():
    le.validate_payload("alert", _payload())
    le.validate_payload("alert", _payload(analysed_at=None, embed={"title": "x"},
                                          simple_embed={"title": "y"}, chart_path="/c/a.png"))
    le.validate_payload("alert", _payload(analysed_at=1000))


@pytest.mark.parametrize("over", [
    {"plan_id": ""}, {"plan_id": None}, {"ticker": ""}, {"ticker": 5},
    {"analysed_at": True}, {"analysed_at": "1000"}, {"analysed_at": float("nan")},
    {"analysed_at": float("inf")}, {"embed": "x"}, {"embed": []}, {"simple_embed": 3},
    {"chart_path": 7},
])
def test_a_malformed_alert_payload_is_rejected(over):
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        le.validate_payload("alert", _payload(**over))


@pytest.mark.parametrize("stamp", ["2026-12-03T15:00:00", "not a time", None])
def test_an_alert_needs_an_aware_occurred_at(stamp):
    with pytest.raises(ValueError, match="invalid_transition_time"):
        le.validate_payload("alert", _payload(occurred_at=stamp))


def test_a_payload_missing_a_key_is_rejected():
    payload = _payload()
    del payload["plan_id"]
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        le.validate_payload("alert", payload)


def test_a_whole_alert_event_validates_through_make_event():
    event = le.make_event(transition_id="plan-abc", kind="alert", target_channel_id="42",
                          occurred_at=NOW.isoformat(), payload=_payload())
    assert event["event_id"] == le._identity("plan-abc", "alert")
    assert event["blocked"] is False


def test_the_existing_kinds_still_validate_their_own_shapes():
    with pytest.raises(ValueError, match="incomplete_payload"):
        le.validate_payload("plan_transition", _payload())
```

- [ ] **Step 2: Write the failing DB tests** — create `tests/db/test_notify_queue_alert_kind.py`

Run `/replicate-prod-db` first (shared `swing-db` container).

```python
"""v263: NotifyQueueRepository.fill_payload and the `alert` kind against Postgres."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
HOLD = timedelta(seconds=120)


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _stub(db_conn, **event_over):
    """A held alert stub (V263-3b's stub_alert builds the same row)."""
    repo, plan_id, stamp = NotifyQueueRepository(), f"v263-{uuid4()}", NOW.isoformat()
    event = make_event(transition_id=plan_id, kind="alert", target_channel_id="42",
                       occurred_at=stamp,
                       payload=dict(plan_id=plan_id, ticker="AAPL", occurred_at=stamp,
                                    analysed_at=1000.5, embed=None, simple_embed=None,
                                    chart_path=None))
    event["next_attempt_at"] = (NOW + HOLD).isoformat()
    event.update(event_over)
    repo.enqueue(event, conn=db_conn)
    return repo, event["event_id"]


def test_a_stub_is_stored_pending_and_held(db_conn):
    repo, event_id = _stub(db_conn)
    row = _row(repo, db_conn, event_id)
    assert row["kind"] == "alert" and row["payload"]["embed"] is None
    assert _at(row["next_attempt_at"]) == NOW + HOLD
    assert row["delivered_at"] is None


def test_fill_merges_the_render_fields_and_makes_the_row_due(db_conn):
    repo, event_id = _stub(db_conn)
    filled_at = NOW + timedelta(seconds=4)
    updates = {"embed": {"title": "AAPL"}, "simple_embed": None, "chart_path": "/c/a.png"}
    assert repo.fill_payload(event_id, updates, now=filled_at, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert row["payload"]["embed"] == {"title": "AAPL"}
    assert row["payload"]["chart_path"] == "/c/a.png"
    assert row["payload"]["analysed_at"] == 1000.5 and row["payload"]["ticker"] == "AAPL"
    assert _at(row["next_attempt_at"]) == filled_at


def test_a_delivered_row_is_not_filled(db_conn):
    repo, event_id = _stub(db_conn, delivered_at=NOW.isoformat(), delivered_message_id="9")
    assert repo.fill_payload(event_id, {"chart_path": "/c/a.png"}, now=NOW, conn=db_conn) is False


def test_a_leased_row_is_not_filled_until_its_lease_expires(db_conn):
    lease_until = NOW + timedelta(seconds=60)
    repo, event_id = _stub(db_conn, lease_token="t1", lease_owner="w",
                           lease_until=lease_until.isoformat())
    assert repo.fill_payload(event_id, {"chart_path": "/c/a.png"}, now=NOW, conn=db_conn) is False
    later = lease_until + timedelta(seconds=1)
    assert repo.fill_payload(event_id, {"chart_path": "/c/a.png"}, now=later, conn=db_conn) is True


def test_an_unknown_event_is_not_filled(db_conn):
    repo = NotifyQueueRepository()
    assert repo.fill_payload(str(uuid4()), {"chart_path": None}, now=NOW, conn=db_conn) is False


def test_a_bad_update_writes_nothing(db_conn):
    repo, event_id = _stub(db_conn)
    nested = db_conn.begin_nested()
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        repo.fill_payload(event_id, {"embed": "not a dict"}, now=NOW, conn=db_conn)
    nested.rollback()
    row = _row(repo, db_conn, event_id)
    assert row["payload"]["embed"] is None
    assert _at(row["next_attempt_at"]) == NOW + HOLD


def test_a_naive_clock_is_refused(db_conn):
    repo, event_id = _stub(db_conn)
    with pytest.raises(ValueError, match="timezone_required"):
        repo.fill_payload(event_id, {}, now=NOW.replace(tzinfo=None), conn=db_conn)


def test_an_alert_row_counts_as_pending(db_conn):
    repo = NotifyQueueRepository()
    before = repo.pending(conn=db_conn)
    _stub(db_conn)
    assert repo.pending(conn=db_conn) == before + 1
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_alert_outbox.py`
Expected: FAIL — `AttributeError: module ... lifecycle_events has no attribute 'validate_payload'` and the `KINDS` assertion.

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_alert_kind.py`
Expected: FAIL — `ValueError: invalid_event_kind_or_identity` from `make_event` (and `fill_payload` missing). Every test skipped means the database port is wrong: fix the environment, a skip is not a pass.

- [ ] **Step 4: Implement `lifecycle_events.py`**

`KINDS` gains `"alert"` at the end; the comment above it names v263 (the durable alert outbox). Add `_validate_alert_payload` per the Design, register it in `_STATUS_VALIDATORS`, and add:

```python
def validate_payload(kind: str, payload: dict) -> None:
    """Public check of one payload against its kind (v263: NotifyQueueRepository.fill_payload)."""
    _validate_payload(kind, payload)
```

- [ ] **Step 5: Implement `NotifyQueueRepository.fill_payload`** per the Design; import `validate_payload` beside `validate_event`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_alert_outbox.py`
Expected: PASS (20 passed).

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_alert_kind.py`
Expected: PASS (8 passed), none skipped.

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_delivery.py`
Expected: PASS — the existing kinds are unchanged.

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery.py`
Expected: PASS.

Run: `python -m radon cc -s -n C swingbot/core/infra/lifecycle_events.py swingbot/core/db/repositories/notify_queue.py`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/infra/lifecycle_events.py swingbot/core/db/repositories/notify_queue.py tests/scanning/test_alert_outbox.py tests/db/test_notify_queue_alert_kind.py
git commit -m "feat(v263): notify_queue alert kind and fill_payload"
```

### Task V263-3b: `alert_outbox`: held stub, fill, and the `PushEmbed` round trip

**Model:** sonnet — a small new module on V263-3's queue contract; the one subtle part is carrying `PushEmbed`'s extra slots through JSON.

**Files:**
- Create: `swingbot/core/scanning/alert_outbox.py`
- Modify: `tests/scanning/test_alert_outbox.py` (created by V263-3; append the outbox tests)
- Modify: `tests/db/test_notify_queue_alert_kind.py` (created by V263-3; append one end-to-end test)

**Interfaces:**
- Consumes: V263-3's `KINDS` with `"alert"`, `validate_payload`, `NotifyQueueRepository.fill_payload(event_id, updates, *, now, conn=None) -> bool`; `make_event`, `_identity` (`swingbot/core/infra/lifecycle_events.py`); `NotifyQueueRepository.enqueue(event, *, conn=None)` and `notify_queue_repo()` (`swingbot/core/db/repositories/notify_queue.py`); `presentation.PushEmbed` (`swingbot/core/presentation/components.py:111`, slots `push_text`, `kind`, `direction`, `entry_price`), `presentation.push_embed`, `presentation.push_kwargs`, `presentation.kinds.Kind`.
- Produces (index Contracts, V263-3), consumed by V263-4 and V263-10:
  - `ALERT_KIND = "alert"`, `ALERT_STUB_HOLD_S = 120`.
  - `stub_alert(plan, *, analysed_at: float | None, channel_id, repo=None, now: datetime | None = None) -> str` — the event id.
  - `fill_alert(event_id: str, alert: tuple, *, repo=None, now: datetime | None = None) -> bool` — `alert` = `(embed, chart_path, plan, simple_embed)` (a 3-tuple means no mirror).
  - `embed_to_doc(embed) -> dict | None` and `embed_from_doc(doc: dict | None) -> PushEmbed | None` — V263-4 rebuilds the sent embeds with the second.

**Design.**

- **Two phases** (spec § Durable alert outbox; index Handoff 9). The stub is written by the scan's consumer thread *before* `log_trade` (V263-7, V263-10), so a crash after the trade is logged still leaves a durable row. Payload `{plan_id, ticker, occurred_at, analysed_at, embed: None, simple_embed: None, chart_path: None}`; `transition_id = plan.plan_id`, `kind = "alert"`, `target_channel_id = channel_id`; and after `make_event`, `event["next_attempt_at"] = (now + 120 s).isoformat()` — the hold. `stub_alert` enqueues it and returns `event["event_id"]`. `analysed_at` is stored as `float(...)` or `None`.
- The fill is written once the embed exists (after `log_trade`, V263-7): `updates = {"embed": embed_to_doc(alert[0]), "simple_embed": embed_to_doc(alert[3]) if len(alert) > 3 else None, "chart_path": alert[1] or None}` and `return repo.fill_payload(event_id, updates, now=now)`, which also makes the row due at once. `False` means the hold expired and the stub was claimed, or it was delivered; the caller (V263-10) logs that — the claimed stub posts the plan's fallback embed (V263-4).
- **Identity.** `event_id = uuid5(...:<plan_id>:alert)`, so a re-stub of the same plan with the same payload is a no-op (`enqueue`'s idempotency); a different payload raises `ValueError("conflicting_event")`, which surfaces a double-build bug instead of hiding it.
- **`PushEmbed` extras.** `Embed.to_dict()` drops the four slots, and the sent message needs `push_text` (the content line, `push_kwargs`) and `kind` (`_ticket_view`, `log_posted`, `record_feed_post`). `embed_to_doc(embed)` returns `None` for `None`, else `{**embed.to_dict(), "swingbot_push": {"push_text": ..., "kind": kind.name or None, "direction": ..., "entry_price": float or None}}`, reading each with `getattr(embed, name, None)` (a plain `discord.Embed` has none). `embed_from_doc(doc)` returns `None` for `None`; otherwise it copies the dict, pops `swingbot_push`, calls `PushEmbed.from_dict(rest)` and sets the four slots (`Kind[name]` when the name exists, else `None`). `from_dict(to_dict())` is discord.py's own round trip, so the content sent is identical.
- `now` defaults to `datetime.now(timezone.utc)`; `repo` defaults to `notify_queue_repo()`. Storage errors propagate; V263-10's `EarlySink` maps them to `StoreWriteHalt`.

- [ ] **Step 1: Append the failing outbox tests** to `tests/scanning/test_alert_outbox.py`

Add to the imports: `import json`, `from datetime import timedelta`, `from types import SimpleNamespace`, `import discord`, `from swingbot.core import presentation as ui`, `from swingbot.core.presentation.kinds import Kind`, `from swingbot.core.scanning import alert_outbox as ob`. Then append:

```python
PLAN = SimpleNamespace(plan_id="plan-abc", ticker="AAPL")


class Repo:
    def __init__(self, fill_result=True):
        self.enqueued, self.fills, self.fill_result = [], [], fill_result

    def enqueue(self, event):
        self.enqueued.append(event)

    def fill_payload(self, event_id, updates, *, now):
        self.fills.append((event_id, updates, now))
        return self.fill_result


def test_the_outbox_constants():
    assert ob.ALERT_KIND == "alert" and ob.ALERT_STUB_HOLD_S == 120


def test_the_stub_is_held_for_120_seconds_with_empty_render_fields():
    repo = Repo()
    event_id = ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    [event] = repo.enqueued
    assert event_id == event["event_id"] == le._identity("plan-abc", "alert")
    assert (event["kind"], event["transition_id"], event["target_channel_id"]) == ("alert", "plan-abc", "42")
    assert event["queued_at"] == NOW.isoformat()
    assert event["next_attempt_at"] == (NOW + timedelta(seconds=120)).isoformat()
    assert event["payload"] == _payload()
    assert event["blocked"] is False


def test_an_integer_stamp_is_stored_as_a_float():
    repo = Repo()
    ob.stub_alert(PLAN, analysed_at=1000, channel_id="42", repo=repo, now=NOW)
    stamp = repo.enqueued[0]["payload"]["analysed_at"]
    assert stamp == 1000.0 and isinstance(stamp, float)


def test_a_missing_channel_is_queued_blocked_not_dropped():
    repo = Repo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id=None, repo=repo, now=NOW)
    [event] = repo.enqueued
    assert event["blocked"] is True and event["last_error"] == "destination_unresolved"
    assert event["payload"]["analysed_at"] is None


def test_the_same_plan_always_maps_to_the_same_row():
    repo = Repo()
    first = ob.stub_alert(PLAN, analysed_at=1.0, channel_id="42", repo=repo, now=NOW)
    second = ob.stub_alert(PLAN, analysed_at=1.0, channel_id="42", repo=repo, now=NOW)
    assert first == second


def test_the_default_clock_is_aware_utc():
    repo = Repo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo)
    assert datetime.fromisoformat(repo.enqueued[0]["queued_at"]).tzinfo is not None


def test_fill_stores_both_embeds_and_the_chart_and_returns_the_repo_answer():
    repo = Repo()
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    mirror = ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv4")
    assert ob.fill_alert("E1", (full, "/charts/a.png", PLAN, mirror), repo=repo, now=NOW) is True
    [(event_id, updates, now)] = repo.fills
    assert (event_id, now) == ("E1", NOW)
    assert updates == {"embed": ob.embed_to_doc(full), "simple_embed": ob.embed_to_doc(mirror),
                       "chart_path": "/charts/a.png"}


def test_a_three_tuple_and_an_empty_chart_path_fill_nones():
    repo = Repo(fill_result=False)
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    assert ob.fill_alert("E1", (full, "", PLAN), repo=repo, now=NOW) is False
    updates = repo.fills[0][1]
    assert updates["simple_embed"] is None and updates["chart_path"] is None


def test_a_filled_payload_passes_the_validator():
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    le.validate_payload("alert", _payload(embed=ob.embed_to_doc(full), chart_path="/c/a.png"))


def test_a_push_embed_round_trips_with_its_extras():
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4 ⭐")
    full.entry_price = 101.5
    full.add_field(name="Entry", value="101.50")
    doc = ob.embed_to_doc(full)
    json.dumps(doc)                                    # storable as JSON
    back = ob.embed_from_doc(doc)
    assert isinstance(back, ui.PushEmbed)
    assert back.to_dict() == full.to_dict()
    assert (back.push_text, back.kind, back.direction, back.entry_price) == (
        full.push_text, Kind.SETUP_ALERT, "bullish", 101.5)
    assert ui.push_kwargs(back)["content"] == ui.push_kwargs(full)["content"]


def test_a_plain_embed_round_trips_with_empty_extras():
    plain = discord.Embed(title="t", description="d")
    back = ob.embed_from_doc(ob.embed_to_doc(plain))
    assert back.to_dict() == plain.to_dict()
    assert (back.push_text, back.kind, back.direction, back.entry_price) == (None, None, None, None)


def test_none_and_an_unknown_kind_name_are_tolerated():
    assert ob.embed_to_doc(None) is None and ob.embed_from_doc(None) is None
    doc = ob.embed_to_doc(ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish"))
    doc["swingbot_push"]["kind"] = "RETIRED_KIND"
    assert ob.embed_from_doc(doc).kind is None


def test_embed_from_doc_does_not_mutate_its_input():
    doc = ob.embed_to_doc(ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish"))
    before = json.dumps(doc, sort_keys=True)
    ob.embed_from_doc(doc)
    assert json.dumps(doc, sort_keys=True) == before
```

- [ ] **Step 2: Append the end-to-end DB test** to `tests/db/test_notify_queue_alert_kind.py`

```python
class Bound:
    """The repository bound to the test's transaction, in the shape alert_outbox calls."""
    def __init__(self, repo, conn):
        self.repo, self.conn = repo, conn

    def enqueue(self, event):
        self.repo.enqueue(event, conn=self.conn)

    def fill_payload(self, event_id, updates, *, now):
        return self.repo.fill_payload(event_id, updates, now=now, conn=self.conn)


def test_stub_then_fill_through_the_outbox_module(db_conn):
    from types import SimpleNamespace
    from swingbot.core import presentation as ui
    from swingbot.core.presentation.kinds import Kind
    from swingbot.core.scanning import alert_outbox as ob
    repo = NotifyQueueRepository()
    plan = SimpleNamespace(plan_id=f"v263-{uuid4()}", ticker="AAPL")
    bound = Bound(repo, db_conn)
    event_id = ob.stub_alert(plan, analysed_at=1000.5, channel_id="42", repo=bound, now=NOW)
    assert _at(_row(repo, db_conn, event_id)["next_attempt_at"]) == NOW + HOLD
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    filled_at = NOW + timedelta(seconds=3)
    assert ob.fill_alert(event_id, (full, None, plan, None), repo=bound, now=filled_at) is True
    row = _row(repo, db_conn, event_id)
    assert ob.embed_from_doc(row["payload"]["embed"]).to_dict() == full.to_dict()
    assert row["payload"]["simple_embed"] is None
    assert _at(row["next_attempt_at"]) == filled_at
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_alert_outbox.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.scanning.alert_outbox'` (collection error).

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_alert_kind.py`
Expected: FAIL — the new test only, on the same import.

- [ ] **Step 4: Create `swingbot/core/scanning/alert_outbox.py`**

Module docstring: the two-phase alert outbox (spec § Durable alert outbox; index Handoff 9); the 120 s hold and what happens to a stub never filled; why the `PushEmbed` extras ride beside `to_dict()`; that an older image blocks `alert` rows, so rollback goes to this release or newer. Constants and the four functions per the Design.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_alert_outbox.py`
Expected: PASS (33 passed).

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_alert_kind.py`
Expected: PASS (9 passed), none skipped.

Run: `python -m radon cc -s -n C swingbot/core/scanning/alert_outbox.py`
Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/alert_outbox.py tests/scanning/test_alert_outbox.py tests/db/test_notify_queue_alert_kind.py
git commit -m "feat(v263): alert outbox stub, fill and PushEmbed round trip"
```

# Phase 3 — Discord delivery

### Task V263-4: `_deliver_alert`, `_post_alert` returns the message, per-scan cap credit

**Model:** sonnet — a behaviour-preserving extraction from `_send_alerts` plus one keyword, on the path every alert takes; existing send tests must stay green unchanged.

**Files:**
- Modify: `swingbot/commands/scanning/alerts.py` — `_append_overflow_digest` (l.173-186), `_post_alert` (l.238-255), new `_deliver_alert` (below `_post_alert`), `_send_alerts` (l.276-356), `send_then_short` (l.383-393)
- Create: `tests/commands/test_alert_delivery.py` (alerts-side tests; V263-4b appends the outbox-sender tests; `tests/commands/` already belongs to the `discord` suite)

Split from the ledger's V263-4 at the 20 KB cap: this task is the `alerts.py` side; V263-4b adds `swingbot/commands/scanning/alert_delivery.py` (`send_alert_event`, `waker`) and `lifecycle_delivery._SENDERS`.

**Interfaces:**
- Consumes: `_emit_alert_posted(plan, *, analysed_at=None)` (V263-2); `_mirror(simple_channel, simple_embed, plan) -> bool`, `_destination(destination, firehose_channel, firehose_id, plan, route_by_confidence)`, `_hold_by_cooldown`, `_ordered_alerts`, `_simple_alert_channel`, `cooldown.record` (all in `alerts.py`, unchanged); `views.PlanActionView` (lazy import, as today).
- Produces (index Contracts, V263-4), consumed by V263-4b and V263-12:
  - `_post_alert(send_to, embed, chart_path, plan, mirrored, view_cls, *, record_post=False, analysed_at: float | None = None) -> discord.Message` — returns what `send_to.send` returned.
  - `_deliver_alert(destination, alert: tuple, *, simple_channel, firehose_channel, firehose_id: str, route_by_confidence: bool, apply_cooldown: bool, analysed_at: float | None = None) -> discord.Message | None` — the per-alert body of `_send_alerts` (destination, mirror, post); `None` when the post raised (logged, as today).
  - `_send_alerts(destination, alerts, route_by_confidence=False, *, apply_cooldown=False, cap_used: int = 0) -> list` and `send_then_short(destination, base_alerts, *, bot=None, require_confirmation=True, route_by_confidence=False, apply_cooldown=False, cap_used: int = 0) -> list`.

**Design.**

- **Extraction, no behaviour change** (index Handoff 11). `_deliver_alert` is today's loop body verbatim: tolerant unpack (`alert[3] if len(alert) > 3 else None`), `send_to = _destination(...)`, `mirrored = await _mirror(...)`, then `_post_alert(..., PlanActionView, record_post=apply_cooldown, analysed_at=analysed_at)` inside the same `try`/`except Exception` with the same `log.warning("Could not post alert for %s -- the rest of the batch still posts.", ...)` and `exc_info=True`. It returns the message, or `None` after the warning. The `PlanActionView` lazy import moves into `_deliver_alert`; `follow_score`'s stays in `_send_alerts`. `_send_alerts` resolves the firehose and simple channels once per batch as today and calls `_deliver_alert` per alert. The comments on ping order and v110 §6.2 move with the code.
- **`_post_alert`** keeps its order and gains only `analysed_at` (forwarded as `_emit_alert_posted(plan, analysed_at=analysed_at)`) and `return msg` at the end.
- **Cap credit** (index Handoff 11; Global Constraints). `cap = max(0, getattr(config, "MAX_ALERTS_PER_SCAN", 10) - cap_used)`. V263-12 passes `cap_used = len(progress.early_alerts)` so the end pass sends at most the slots early posting left. `send_then_short` forwards `cap_used` to the **base** `_send_alerts` only; the short-universe lane keeps its own full cap (it never early-posts). Every existing caller passes nothing, so `cap_used = 0` keeps today's numbers.
- **Empty `to_send`.** With `cap_used >= MAX_ALERTS_PER_SCAN` every alert is overflow and `_append_overflow_digest` would index `to_send[-1]` on an empty list. Guard it: when `to_send` is empty, log one INFO line `"alert cap used by early posts; %d plan(s) not posted: %s"` with the digest text and return. (Early posts already carry the scan's alerts; the digest has no embed to ride on.)
- Complexity: `_send_alerts` loses its loop body, so it only falls; `_deliver_alert` is about 3.

- [ ] **Step 1: Write the failing tests** — create `tests/commands/test_alert_delivery.py`

```python
"""v263: the per-alert body `_deliver_alert` shared by `_send_alerts` and the alert
outbox sender, `_post_alert` returning the message, and the per-scan cap credit.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
import logging
import types

import pytest

from swingbot import config
from swingbot.commands.scanning import alerts


def _run(coro):
    return asyncio.run(coro)


class Chan:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    async def send(self, **kwargs):
        if self.fail:
            raise RuntimeError("discord down")
        self.sent.append(kwargs)
        return types.SimpleNamespace(id=len(self.sent) + 100)


class Embed:
    """Enough of an embed for the overflow footer."""
    def __init__(self, title):
        self.title, self.footer = title, None

    def set_footer(self, *, text):
        self.footer = types.SimpleNamespace(text=text)


def _plan(ticker, score=50):
    return types.SimpleNamespace(plan_id=f"p-{ticker}", ticker=ticker, horizon_key="2w",
                                 direction="bullish", score=score)


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "", raising=False)
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "", raising=False)
    monkeypatch.setattr(alerts, "bot", types.SimpleNamespace(get_channel=lambda _id: None),
                        raising=False)
    monkeypatch.setattr(alerts, "_ordered_alerts", lambda batch, today=None: list(batch))
    monkeypatch.setattr(alerts, "log_posted", lambda *a, **k: None)
    monkeypatch.setattr(alerts, "_emit_alert_posted", lambda plan, analysed_at=None: None)
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed})


class View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id, self.message = plan_id, None


# --- _post_alert ----------------------------------------------------------------

def test_post_alert_returns_the_sent_message_and_forwards_the_stamp(quiet, monkeypatch):
    seen = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None: seen.append((plan.ticker, analysed_at)))
    chan = Chan()
    msg = _run(alerts._post_alert(chan, "E", None, _plan("AAPL"), False, View,
                                  analysed_at=1000.5))
    assert msg.id == 101
    assert seen == [("AAPL", 1000.5)]


def test_post_alert_without_a_stamp_forwards_none(quiet, monkeypatch):
    seen = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None: seen.append(analysed_at))
    _run(alerts._post_alert(Chan(), "E", None, _plan("AAPL"), False, View))
    assert seen == [None]


# --- _deliver_alert -------------------------------------------------------------

def _deliver(dest, alert, **over):
    kwargs = dict(simple_channel=None, firehose_channel=None, firehose_id="",
                  route_by_confidence=False, apply_cooldown=False)
    kwargs.update(over)
    return _run(alerts._deliver_alert(dest, alert, **kwargs))


def test_deliver_alert_mirrors_first_then_posts_silenced(quiet):
    simple, main = Chan(), Chan()
    msg = _deliver(main, ("FULL", None, None, "MIRROR"), simple_channel=simple)
    assert [s["embed"] for s in simple.sent] == ["MIRROR"]
    assert main.sent[0]["embed"] == "FULL" and main.sent[0]["silent"] is True
    assert msg.id == 101


def test_deliver_alert_tolerates_a_three_tuple(quiet):
    main = Chan()
    _deliver(main, ("FULL", None, None))
    assert main.sent[0]["silent"] is False


def test_a_failed_post_returns_none_and_logs_the_batch_line(quiet, caplog):
    with caplog.at_level(logging.WARNING):
        assert _deliver(Chan(fail=True), ("FULL", None, None)) is None
    assert any("rest of the batch" in r.getMessage() for r in caplog.records)


def test_deliver_alert_records_the_post_only_with_the_cooldown_flag(quiet, monkeypatch):
    recorded = []
    monkeypatch.setattr(alerts.cooldown, "record", lambda plan, outcome: recorded.append(outcome))
    monkeypatch.setattr(alerts, "_destination", lambda dest, *a: dest)
    from swingbot.commands import views
    monkeypatch.setattr(views, "PlanActionView", View)
    _deliver(Chan(), ("FULL", None, _plan("AAPL")), apply_cooldown=True)
    _deliver(Chan(), ("FULL", None, _plan("MSFT")), apply_cooldown=False)
    assert recorded == ["posted"]


# --- cap credit -----------------------------------------------------------------

@pytest.fixture
def capped(quiet, monkeypatch):
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", 3, raising=False)
    sent = []

    async def fake_deliver(destination, alert, **kwargs):
        sent.append(alert[0].title)
        return types.SimpleNamespace(id=1)

    monkeypatch.setattr(alerts, "_deliver_alert", fake_deliver)
    from swingbot.core.analytics import rank
    monkeypatch.setattr(rank, "follow_score", lambda plan: plan.score)
    return sent


def _batch(n):
    return [(Embed(f"T{i}"), None, _plan(f"T{i}", score=90 - i), None) for i in range(n)]


def test_no_credit_keeps_todays_cap(capped):
    _run(alerts._send_alerts(Chan(), _batch(4)))
    assert capped == ["T0", "T1", "T2"]


def test_early_posts_shrink_the_end_pass_cap(capped):
    batch = _batch(3)
    _run(alerts._send_alerts(Chan(), batch, cap_used=2))
    assert capped == ["T0"]
    assert batch[0][0].footer.text == "+2 more: T1 (89), T2 (88)"


def test_a_spent_cap_sends_nothing_and_does_not_crash(capped, caplog):
    with caplog.at_level(logging.INFO):
        _run(alerts._send_alerts(Chan(), _batch(2), cap_used=5))
    assert capped == []
    assert any("alert cap used by early posts" in r.getMessage() for r in caplog.records)


def test_send_then_short_credits_the_base_alerts_only(monkeypatch):
    calls = {}

    async def fake_send(destination, batch, route_by_confidence=False, *, apply_cooldown=False,
                        cap_used=0):
        calls["base"] = cap_used
        return []

    async def fake_short(destination, **kwargs):
        calls["short"] = kwargs
        return []

    monkeypatch.setattr(alerts, "_send_alerts", fake_send)
    monkeypatch.setattr(alerts, "post_short_universe", fake_short)
    _run(alerts.send_then_short(Chan(), [], cap_used=4))
    assert calls["base"] == 4
    assert "cap_used" not in calls["short"]


def test_send_then_short_defaults_to_no_credit(monkeypatch):
    seen = []

    async def fake_send(destination, batch, route_by_confidence=False, *, apply_cooldown=False,
                        cap_used=0):
        seen.append(cap_used)
        return []

    async def fake_short(destination, **kwargs):
        return []

    monkeypatch.setattr(alerts, "_send_alerts", fake_send)
    monkeypatch.setattr(alerts, "post_short_universe", fake_short)
    _run(alerts.send_then_short(Chan(), []))
    assert seen == [0]
```

The footer string in `test_early_posts_shrink_the_end_pass_cap` follows `_append_overflow_digest`'s existing format (`"+%d more: %s"`, `f"{t} ({s})"`, `round(follow_score(p))`); `capped` patches `rank.follow_score` because `_send_alerts` imports it from there at call time.

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: FAIL — `msg` is `None` (`_post_alert` returns nothing), `TypeError: ... unexpected keyword argument 'analysed_at'` / `'cap_used'`, `AttributeError: ... no attribute '_deliver_alert'`.

- [ ] **Step 3: Implement in `swingbot/commands/scanning/alerts.py`** per the Design: `_post_alert` (kwarg, forward, `return msg`), new `_deliver_alert` directly below it with a docstring naming its two callers, `_send_alerts` calling it (docstring gains one paragraph on `cap_used`), `send_then_short` forwarding `cap_used` to the base send only, and the empty-`to_send` guard in `_append_overflow_digest`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS (11 passed).

Run: `python scripts/dev/testrun.py file tests/commands/test_send_alerts_v110.py`
Expected: PASS — unchanged; it still drives `_send_alerts` end to end.

Run: `python scripts/dev/testrun.py file tests/commands/test_send_alerts_cooldown.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/scanning/test_short_lane_scan.py`
Expected: PASS — its source pins on `send_then_short(channel, alerts` are untouched.

Run: `python -m radon cc -s -n C swingbot/commands/scanning/alerts.py`
Expected: no line for `_post_alert`, `_deliver_alert`, `_send_alerts`, `send_then_short` or `_append_overflow_digest`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/alerts.py tests/commands/test_alert_delivery.py
git commit -m "refactor(v263): extract _deliver_alert; _post_alert returns the message; cap credit"
```

