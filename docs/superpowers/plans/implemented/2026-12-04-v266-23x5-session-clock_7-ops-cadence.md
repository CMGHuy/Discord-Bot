# v266 — One 23/5 session clock, part 7: ops cadence on the phases

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md) (§ 2 "Ops cadence on the new phases")
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and Handoff live there and bind every task below.

Tasks V266-15, V266-15b, V266-16 and V266-17 move the admin market refresher
and the admin market status from the three-state `session_state` onto V266-2's
six phases. V266-15 adds the 14 per-phase config keys; V266-15b keys
`admin_refresh` on phases (unknown phase → the `closed` values instead of
`ValueError`). V266-16 runs the
refresher cycle on `session_phase`, so 21:00-04:00 New York gets the overnight
cadence instead of the closed one. V266-17 makes `/market/updates` report
`phase` next to the unchanged `session`, reads staleness by phase in
`market_values`, and carries both RTH-guard heartbeat counters
(`rth_guard_mismatches` = held, `rth_guard_unexplained`) in the status block
and `/system/health` (controller decision: the admin shows both).

Defaults (index Handoff): `premarket`, `afterhours` and `overnight` take
today's `EXTENDED` values, `pause` today's `CLOSED` cadence values with no
staleness. So outside 20:00-04:00 nothing changes, and inside it the overnight
session is treated as a live, thin market.

Before you start any task here, check that V266-1 and V266-2 are merged on the
worktree branch: `git grep -n "def session_phase" swingbot/core/market/session.py`
and `git grep -n "\"RTH_BAR_SOURCE\", \"RTH_BAR_SOURCE\"" swingbot/config.py`
must each print one line. V266-17 also needs V266-11
(`git grep -n "rth_guard_unexplained" swingbot/core/db/repositories/market_refresh.py`).

# Phase 2 — Ops polish on the phases (after the pre-launch set)

### Task V266-15: Phase cadence config keys

**Model:** sonnet — 14 config rows, four help sentences and their `.env.example` lines; mechanical, but three ordering pins decide where the rows may go.

**Files:**
- Modify: `swingbot/config.py` (14 new `Field` rows directly after the `RTH_BAR_SOURCE` field from V266-1, before the `# v148: ops alerts (spec O3/O4).` comment; one sentence appended to the help of the four legacy `*_EXTENDED_S` fields, ~lines 963-1019)
- Modify: `.env.example` (14 rows directly after `RTH_BAR_SOURCE=provider`)
- Modify: `tests/test_config_v266_keys.py` (created by V266-1; append)

**Interfaces:**
- Consumes: `config.Field` (exists, `swingbot/config.py:75`); the `RTH_BAR_SOURCE` Field (V266-1) as the insertion anchor; `REPO` and `_field` in `tests/test_config_v266_keys.py` (V266-1).
- Produces (consumed by V266-15b): 14 hot-reloadable number Fields, section `"Data Sources"`, help prefix `"v266. "`, step 1: `ADMIN_REFRESH_PREMARKET_S`, `ADMIN_REFRESH_AFTERHOURS_S`, `ADMIN_REFRESH_OVERNIGHT_S` (default `"300"`, 60..3600), `ADMIN_REFRESH_PAUSE_S` (`"1800"`, 300..7200); `ADMIN_STALE_PRICE_PREMARKET_S`, `ADMIN_STALE_PRICE_AFTERHOURS_S`, `ADMIN_STALE_PRICE_OVERNIGHT_S` (`"900"`, 60..7200); `ADMIN_SNAPSHOT_PREMARKET_S`, `ADMIN_SNAPSHOT_AFTERHOURS_S`, `ADMIN_SNAPSHOT_OVERNIGHT_S` (`"900"`, 60..7200), `ADMIN_SNAPSHOT_PAUSE_S` (`"3600"`, 300..21600); `ADMIN_STALE_SNAPSHOT_PREMARKET_S`, `ADMIN_STALE_SNAPSHOT_AFTERHOURS_S`, `ADMIN_STALE_SNAPSHOT_OVERNIGHT_S` (`"1800"`, 300..7200). Each default and range equals the legacy `*_EXTENDED_S` key (premarket/afterhours/overnight) or `*_CLOSED_S` key (pause) it mirrors (index Handoff, "Phase defaults"). No reader yet: V266-15b wires them into `admin_refresh`.

**Placement.** `tests/test_config_v208_keys.py` pins `BENCHMARK_PROXY_SYMBOLS`
directly after `ADMIN_STALE_SNAPSHOT_EXTENDED_S`, and V266-1's
`test_fields_sit_together_after_the_benchmark_proxies` pins `SESSION_MODEL`,
`RTH_BAR_SOURCE` as the pair right after it. The v201 and v204 tests pin their
blocks as contiguous runs. So the 14 rows go **after `RTH_BAR_SOURCE`** and
nowhere else; never between `SESSION_MODEL` and `RTH_BAR_SOURCE`.

- [ ] **Step 1: Write the failing config test**

Append to `tests/test_config_v266_keys.py` (V266-1 created it with `REPO`,
`V266_MODES` and `_field`):

```python
#: v266 § 2: attr -> (default, min, max). Dict order is the FIELDS order,
#: directly after RTH_BAR_SOURCE.
V266_PHASE_FIELDS = {
    "ADMIN_REFRESH_PREMARKET_S": ("300", 60, 3600),
    "ADMIN_REFRESH_AFTERHOURS_S": ("300", 60, 3600),
    "ADMIN_REFRESH_OVERNIGHT_S": ("300", 60, 3600),
    "ADMIN_REFRESH_PAUSE_S": ("1800", 300, 7200),
    "ADMIN_STALE_PRICE_PREMARKET_S": ("900", 60, 7200),
    "ADMIN_STALE_PRICE_AFTERHOURS_S": ("900", 60, 7200),
    "ADMIN_STALE_PRICE_OVERNIGHT_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_PREMARKET_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_AFTERHOURS_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_OVERNIGHT_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_PAUSE_S": ("3600", 300, 21600),
    "ADMIN_STALE_SNAPSHOT_PREMARKET_S": ("1800", 300, 7200),
    "ADMIN_STALE_SNAPSHOT_AFTERHOURS_S": ("1800", 300, 7200),
    "ADMIN_STALE_SNAPSHOT_OVERNIGHT_S": ("1800", 300, 7200),
}


def _legacy_of(attr):
    """The pre-v266 key a phase key mirrors: live phases -> EXTENDED, pause -> CLOSED."""
    for phase in ("PREMARKET", "AFTERHOURS", "OVERNIGHT"):
        attr = attr.replace(f"_{phase}_", "_EXTENDED_")
    return attr.replace("_PAUSE_", "_CLOSED_")


@pytest.mark.parametrize("attr", sorted(V266_PHASE_FIELDS))
def test_phase_cadence_fields(attr):
    field = _field(attr)
    default, low, high = V266_PHASE_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", "number", default)
    assert (field.min, field.max, field.step) == (low, high, 1)
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert field.search_class == "excluded"
    assert field.help.startswith("v266. ")
    assert config._cast(field, field.default) == int(default)


def test_phase_fields_sit_together_after_the_rth_bar_source():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("RTH_BAR_SOURCE") + 1
    assert attrs[start:start + len(V266_PHASE_FIELDS)] == list(V266_PHASE_FIELDS)
    # V266-1's pair stays adjacent: nothing lands between the two switches.
    assert attrs.index("RTH_BAR_SOURCE") == attrs.index("SESSION_MODEL") + 1


@pytest.mark.parametrize("attr", sorted(V266_PHASE_FIELDS))
def test_phase_default_and_range_equal_the_legacy_key(attr):
    field, legacy = _field(attr), _field(_legacy_of(attr))
    assert (field.default, field.min, field.max) == (legacy.default, legacy.min, legacy.max)


@pytest.mark.parametrize("attr", sorted(V266_PHASE_FIELDS))
def test_env_example_lists_the_phase_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V266_PHASE_FIELDS[attr][0]}\n" in text


@pytest.mark.parametrize("attr", ["ADMIN_REFRESH_EXTENDED_S", "ADMIN_STALE_PRICE_EXTENDED_S",
                                  "ADMIN_SNAPSHOT_EXTENDED_S", "ADMIN_STALE_SNAPSHOT_EXTENDED_S"])
def test_legacy_extended_help_points_at_the_phase_keys(attr):
    assert "v266" in _field(attr).help and "PREMARKET" in _field(attr).help
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v266_keys.py`
Expected: FAIL — `StopIteration` in `_field` for every phase key, the ordering
test, and the `.env.example` and legacy-help assertions.

- [ ] **Step 3: Add the 14 `Field` rows**

In `swingbot/config.py`, directly after the `RTH_BAR_SOURCE` `Field(...)`
entry (V266-1; it ends with `"call. A bad value falls back to provider."),`)
and before `# v148: ops alerts (spec O3/O4).`, insert:

```python
    # v266 § 2: admin refresher, price-staleness and snapshot knobs per session phase
    # (New York: premarket 04:00-09:30, afterhours close-20:00, overnight 21:00-04:00,
    # pause 20:00-21:00). Defaults copy the EXTENDED keys (live phases) / CLOSED keys (pause).
    Field("ADMIN_REFRESH_PREMARKET_S", "ADMIN_REFRESH_PREMARKET_S", "Data Sources",
          "Refresher cadence: pre-market (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v266. Seconds between refresher quote cycles in pre-market (04:00-09:30 New York)."),
    Field("ADMIN_REFRESH_AFTERHOURS_S", "ADMIN_REFRESH_AFTERHOURS_S", "Data Sources",
          "Refresher cadence: after-hours (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v266. Seconds between refresher quote cycles after the regular close until 20:00 New York."),
    Field("ADMIN_REFRESH_OVERNIGHT_S", "ADMIN_REFRESH_OVERNIGHT_S", "Data Sources",
          "Refresher cadence: overnight session (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v266. Seconds between refresher quote cycles in the overnight session "
               "(21:00-04:00 New York, SESSION_MODEL=23x5)."),
    Field("ADMIN_REFRESH_PAUSE_S", "ADMIN_REFRESH_PAUSE_S", "Data Sources",
          "Refresher cadence: maintenance pause (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. Seconds between refresher quote cycles in the 20:00-21:00 New York "
               "maintenance pause (SESSION_MODEL=23x5). Prices are never labelled stale then."),
    Field("ADMIN_STALE_PRICE_PREMARKET_S", "ADMIN_STALE_PRICE_PREMARKET_S", "Data Sources",
          "Price stale after: pre-market (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. A stored price older than this is labelled stale in pre-market."),
    Field("ADMIN_STALE_PRICE_AFTERHOURS_S", "ADMIN_STALE_PRICE_AFTERHOURS_S", "Data Sources",
          "Price stale after: after-hours (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. A stored price older than this is labelled stale in after-hours."),
    Field("ADMIN_STALE_PRICE_OVERNIGHT_S", "ADMIN_STALE_PRICE_OVERNIGHT_S", "Data Sources",
          "Price stale after: overnight session (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. A stored price older than this is labelled stale in the overnight session."),
    Field("ADMIN_SNAPSHOT_PREMARKET_S", "ADMIN_SNAPSHOT_PREMARKET_S", "Data Sources",
          "Snapshot cadence: pre-market (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. Seconds between admin snapshot rebuilds in pre-market."),
    Field("ADMIN_SNAPSHOT_AFTERHOURS_S", "ADMIN_SNAPSHOT_AFTERHOURS_S", "Data Sources",
          "Snapshot cadence: after-hours (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. Seconds between admin snapshot rebuilds in after-hours."),
    Field("ADMIN_SNAPSHOT_OVERNIGHT_S", "ADMIN_SNAPSHOT_OVERNIGHT_S", "Data Sources",
          "Snapshot cadence: overnight session (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. Seconds between admin snapshot rebuilds in the overnight session."),
    Field("ADMIN_SNAPSHOT_PAUSE_S", "ADMIN_SNAPSHOT_PAUSE_S", "Data Sources",
          "Snapshot cadence: maintenance pause (s)", type="number", default="3600",
          min=300, max=21600, step=1,
          help="v266. Seconds between admin snapshot rebuilds in the 20:00-21:00 New York "
               "maintenance pause. A snapshot is judged then like while the market is closed."),
    Field("ADMIN_STALE_SNAPSHOT_PREMARKET_S", "ADMIN_STALE_SNAPSHOT_PREMARKET_S", "Data Sources",
          "Snapshot stale after: pre-market (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. A snapshot older than this is labelled stale in pre-market."),
    Field("ADMIN_STALE_SNAPSHOT_AFTERHOURS_S", "ADMIN_STALE_SNAPSHOT_AFTERHOURS_S", "Data Sources",
          "Snapshot stale after: after-hours (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. A snapshot older than this is labelled stale in after-hours."),
    Field("ADMIN_STALE_SNAPSHOT_OVERNIGHT_S", "ADMIN_STALE_SNAPSHOT_OVERNIGHT_S", "Data Sources",
          "Snapshot stale after: overnight session (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. A snapshot older than this is labelled stale in the overnight session."),
```

Then append one sentence to the `help=` of the four legacy fields
`ADMIN_REFRESH_EXTENDED_S`, `ADMIN_STALE_PRICE_EXTENDED_S`,
`ADMIN_SNAPSHOT_EXTENDED_S`, `ADMIN_STALE_SNAPSHOT_EXTENDED_S` (the
`"v201. "` / `"v204. "` prefixes the v201/v204 tests pin stay first), as the
last string literal inside each `help=`:

```python
               " v266: the refresher and the admin read the per-phase PREMARKET / AFTERHOURS / "
               "OVERNIGHT keys; this key serves only a caller passing the three-state 'extended'."
```

For example `ADMIN_REFRESH_EXTENDED_S` becomes:

```python
    Field("ADMIN_REFRESH_EXTENDED_S", "ADMIN_REFRESH_EXTENDED_S", "Data Sources",
          "Refresher cadence: pre/after hours (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v201. Seconds between refresher quote cycles in pre-market and after-hours."
               " v266: the refresher and the admin read the per-phase PREMARKET / AFTERHOURS / "
               "OVERNIGHT keys; this key serves only a caller passing the three-state 'extended'."),
```

Change nothing else in those fields (key, label, default, range).

- [ ] **Step 4: Add the `.env.example` rows**

In `.env.example`, directly after the line `RTH_BAR_SOURCE=provider` (V266-1),
insert:

```text
# v266: refresher, price-staleness and snapshot knobs per session phase (New York):
# premarket 04:00-09:30, afterhours close-20:00, overnight 21:00-04:00, pause 20:00-21:00.
# The *_EXTENDED_S keys above now serve only the legacy three-state 'extended'.
ADMIN_REFRESH_PREMARKET_S=300
ADMIN_REFRESH_AFTERHOURS_S=300
ADMIN_REFRESH_OVERNIGHT_S=300
ADMIN_REFRESH_PAUSE_S=1800
ADMIN_STALE_PRICE_PREMARKET_S=900
ADMIN_STALE_PRICE_AFTERHOURS_S=900
ADMIN_STALE_PRICE_OVERNIGHT_S=900
ADMIN_SNAPSHOT_PREMARKET_S=900
ADMIN_SNAPSHOT_AFTERHOURS_S=900
ADMIN_SNAPSHOT_OVERNIGHT_S=900
ADMIN_SNAPSHOT_PAUSE_S=3600
ADMIN_STALE_SNAPSHOT_PREMARKET_S=1800
ADMIN_STALE_SNAPSHOT_AFTERHOURS_S=1800
ADMIN_STALE_SNAPSHOT_OVERNIGHT_S=1800
```

- [ ] **Step 5: Run the tests to verify they pass, with the neighbouring pins**

Run: `python scripts/dev/testrun.py file tests/test_config_v266_keys.py tests/test_config_v201_keys.py tests/test_config_v204_keys.py tests/test_config_v208_keys.py tests/infra/test_env_example_sync.py`
Expected: PASS, `0 failed`, `0 xfailed`. The v201/v204/v208 files prove the
insertion and the help sentences broke no pin; `test_env_example_sync.py`
proves every new key is in `.env.example`.

- [ ] **Step 6: Syntax check**

Run: `python -m py_compile swingbot/config.py`
Expected: no output (no function changed, so the complexity gate is not affected).

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v266_keys.py
git commit -m "feat(v266): per-phase refresher, price-staleness and snapshot config keys"
```

### Task V266-15b: `admin_refresh` keyed on the session phases

**Model:** sonnet — a table-driven rewrite of three lookups with one flipped contract in two test files; the closed-values fallback is the only rule to get right.

**Files:**
- Modify: `swingbot/core/marketdata/shared/admin_refresh.py` (module docstring, `_CADENCE_ATTR` :27-31, `_STALE_ATTR` :32-37, `cadence_s` :44, `stale_after_s` :51, `_SNAPSHOT_CADENCE_ATTR` :77-81, `snapshot_cadence_s` :98)
- Modify: `tests/refresher/test_admin_refresh_contract.py` (flip `test_cadence_and_staleness_read_config_at_call_time`, add phase tests)
- Modify: `tests/admin_snapshots/test_snapshot_contract.py` (`test_snapshot_cadence_per_session` pins `ValueError` for `"lunch"`; flips to the closed cadence)

**Interfaces:**
- Consumes: `session.PHASE_OVERNIGHT`, `PHASE_PREMARKET`, `PHASE_REGULAR`, `PHASE_AFTERHOURS`, `PHASE_PAUSE`, `PHASE_CLOSED`, `session.PHASES` (V266-2, `swingbot/core/market/session.py`); `session.SESSION_EXTENDED` (exists, `== "extended"`); the 14 phase Fields (V266-15).
- Produces (consumed by V266-16, V266-17):
  - `admin_refresh.cadence_s(phase: str) -> float`, `admin_refresh.snapshot_cadence_s(phase: str) -> float`: accept the six phases and the legacy `"extended"`; any other value returns the `closed` value (never raises).
  - `admin_refresh.stale_after_s(kind: str, phase: str) -> float | None`: `kind` must be `"price"` or `"snapshot"` (else `ValueError`, in every phase); `None` for `closed`, `pause` and any unknown phase.

- [ ] **Step 1: Write the failing contract tests**

In `tests/refresher/test_admin_refresh_contract.py`, replace
`test_cadence_and_staleness_read_config_at_call_time` with the version below
and append the new tests after it:

```python
def test_cadence_and_staleness_read_config_at_call_time(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REFRESH_REGULAR_S", 11)
    assert ar.cadence_s("regular") == 11.0
    assert ar.cadence_s("extended") == 300.0 and ar.cadence_s("closed") == 1800.0
    assert ar.stale_after_s("price", "regular") == 120.0
    assert ar.stale_after_s("price", "extended") == 900.0
    assert ar.stale_after_s("price", "closed") is None
    # v266 § 2: an unknown phase reads the closed values instead of raising.
    assert ar.cadence_s("lunch") == 1800.0
    assert ar.stale_after_s("price", "lunch") is None
    with pytest.raises(ValueError):
        ar.stale_after_s("bogus", "regular")


#: phase -> (cadence, stale price, stale snapshot, snapshot cadence) at the defaults.
PHASE_DEFAULTS = {
    "overnight": (300.0, 900.0, 1800.0, 900.0),
    "premarket": (300.0, 900.0, 1800.0, 900.0),
    "regular": (30.0, 120.0, 600.0, 300.0),
    "afterhours": (300.0, 900.0, 1800.0, 900.0),
    "pause": (1800.0, None, None, 3600.0),
    "closed": (1800.0, None, None, 3600.0),
}


def _values(phase):
    return (ar.cadence_s(phase), ar.stale_after_s("price", phase),
            ar.stale_after_s("snapshot", phase), ar.snapshot_cadence_s(phase))


def test_the_default_table_covers_exactly_the_session_phases():
    assert tuple(PHASE_DEFAULTS) == session.PHASES


@pytest.mark.parametrize("phase", session.PHASES)
def test_every_phase_has_a_cadence_staleness_and_snapshot_cadence(phase):
    assert _values(phase) == PHASE_DEFAULTS[phase]


@pytest.mark.parametrize("phase,suffix", [("overnight", "OVERNIGHT"),
                                          ("premarket", "PREMARKET"),
                                          ("afterhours", "AFTERHOURS")])
def test_each_live_phase_reads_its_own_keys(monkeypatch, phase, suffix):
    monkeypatch.setattr(config, f"ADMIN_REFRESH_{suffix}_S", 61)
    monkeypatch.setattr(config, f"ADMIN_STALE_PRICE_{suffix}_S", 62)
    monkeypatch.setattr(config, f"ADMIN_STALE_SNAPSHOT_{suffix}_S", 301)
    monkeypatch.setattr(config, f"ADMIN_SNAPSHOT_{suffix}_S", 63)
    assert _values(phase) == (61.0, 62.0, 301.0, 63.0)
    # The legacy three-state key keeps its own value.
    assert ar.cadence_s("extended") == 300.0 and ar.stale_after_s("price", "extended") == 900.0


def test_pause_reads_its_own_cadence_keys_and_is_never_stale(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REFRESH_PAUSE_S", 600)
    monkeypatch.setattr(config, "ADMIN_SNAPSHOT_PAUSE_S", 700)
    assert _values("pause") == (600.0, None, None, 700.0)
    assert _values("closed") == (1800.0, None, None, 3600.0)


@pytest.mark.parametrize("phase", ["lunch", "", None, "EXTENDED", "Regular"])
def test_an_unknown_phase_returns_the_closed_values(phase):
    assert _values(phase) == _values("closed")


@pytest.mark.parametrize("phase", list(session.PHASES) + ["extended", "lunch"])
def test_an_unknown_staleness_kind_raises_in_every_phase(phase):
    with pytest.raises(ValueError):
        ar.stale_after_s("bogus", phase)
```

In `tests/admin_snapshots/test_snapshot_contract.py`, replace the last two
lines of `test_snapshot_cadence_per_session`

```python
    with pytest.raises(ValueError):
        ar.snapshot_cadence_s("lunch")
```

with

```python
    # v266 § 2: an unknown phase reads the closed cadence instead of raising.
    assert ar.snapshot_cadence_s("lunch") == 3600.0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_admin_refresh_contract.py tests/admin_snapshots/test_snapshot_contract.py`
Expected: FAIL — `ValueError: unknown session state 'lunch'` (and `'overnight'`,
`'premarket'`, `'afterhours'`, `'pause'`), and `stale_after_s("bogus", "closed")`
returns `None` instead of raising.

- [ ] **Step 3: Key `admin_refresh` on the phases**

In `swingbot/core/marketdata/shared/admin_refresh.py`, replace the module
docstring with:

```python
"""v201: the one contract the refresher, the request door and the SPA payloads share.

Cadences and staleness thresholds are read from ``swingbot.config`` at call
time, so a hot reload takes effect on the next cycle. Imports nothing but
config, datetime and the session clock. v204 adds the snapshot staleness
kind, cadence and key shapes. v266 keys every lookup on the six session
phases (``session.session_phase``) plus the legacy three-state ``extended``;
an unknown phase reads the ``closed`` values, and ``closed``/``pause`` are
never stale.
"""
```

Replace `_CADENCE_ATTR` and `_STALE_ATTR` (lines 27-37) with:

```python
_CADENCE_ATTR = {
    session.PHASE_OVERNIGHT: "ADMIN_REFRESH_OVERNIGHT_S",
    session.PHASE_PREMARKET: "ADMIN_REFRESH_PREMARKET_S",
    session.PHASE_REGULAR: "ADMIN_REFRESH_REGULAR_S",
    session.PHASE_AFTERHOURS: "ADMIN_REFRESH_AFTERHOURS_S",
    session.PHASE_PAUSE: "ADMIN_REFRESH_PAUSE_S",
    session.PHASE_CLOSED: "ADMIN_REFRESH_CLOSED_S",
    session.SESSION_EXTENDED: "ADMIN_REFRESH_EXTENDED_S",   # legacy three-state key
}
_STALE_KINDS = ("price", "snapshot")
#: closed and pause have no entry: never stale (labelled closed).
_STALE_ATTR = {
    ("price", session.PHASE_OVERNIGHT): "ADMIN_STALE_PRICE_OVERNIGHT_S",
    ("price", session.PHASE_PREMARKET): "ADMIN_STALE_PRICE_PREMARKET_S",
    ("price", session.PHASE_REGULAR): "ADMIN_STALE_PRICE_REGULAR_S",
    ("price", session.PHASE_AFTERHOURS): "ADMIN_STALE_PRICE_AFTERHOURS_S",
    ("price", session.SESSION_EXTENDED): "ADMIN_STALE_PRICE_EXTENDED_S",
    ("snapshot", session.PHASE_OVERNIGHT): "ADMIN_STALE_SNAPSHOT_OVERNIGHT_S",
    ("snapshot", session.PHASE_PREMARKET): "ADMIN_STALE_SNAPSHOT_PREMARKET_S",
    ("snapshot", session.PHASE_REGULAR): "ADMIN_STALE_SNAPSHOT_REGULAR_S",
    ("snapshot", session.PHASE_AFTERHOURS): "ADMIN_STALE_SNAPSHOT_AFTERHOURS_S",
    ("snapshot", session.SESSION_EXTENDED): "ADMIN_STALE_SNAPSHOT_EXTENDED_S",
}
```

Replace `cadence_s` and `stale_after_s` (lines 44-58) with:

```python
def _phase_value(table: dict, phase) -> float:
    """``table[phase]``'s config value; an unknown phase reads the closed key (v266 § 2)."""
    attr = table.get(phase) or table[session.PHASE_CLOSED]
    return float(getattr(config, attr))


def cadence_s(phase: str) -> float:
    """Seconds between refresher cycles in ``phase`` (a session phase or legacy state)."""
    return _phase_value(_CADENCE_ATTR, phase)


def stale_after_s(kind: str, phase: str) -> float | None:
    """Absolute threshold; None when closed, paused or unknown (never stale)."""
    if kind not in _STALE_KINDS:
        raise ValueError(f"unknown staleness kind {kind!r}")
    attr = _STALE_ATTR.get((kind, phase))
    return None if attr is None else float(getattr(config, attr))
```

Replace `_SNAPSHOT_CADENCE_ATTR` (lines 77-81) with:

```python
_SNAPSHOT_CADENCE_ATTR = {
    session.PHASE_OVERNIGHT: "ADMIN_SNAPSHOT_OVERNIGHT_S",
    session.PHASE_PREMARKET: "ADMIN_SNAPSHOT_PREMARKET_S",
    session.PHASE_REGULAR: "ADMIN_SNAPSHOT_REGULAR_S",
    session.PHASE_AFTERHOURS: "ADMIN_SNAPSHOT_AFTERHOURS_S",
    session.PHASE_PAUSE: "ADMIN_SNAPSHOT_PAUSE_S",
    session.PHASE_CLOSED: "ADMIN_SNAPSHOT_CLOSED_S",
    session.SESSION_EXTENDED: "ADMIN_SNAPSHOT_EXTENDED_S",   # legacy three-state key
}
```

and `snapshot_cadence_s` (line 98) with:

```python
def snapshot_cadence_s(phase: str) -> float:
    """Seconds between snapshot rebuilds in ``phase``; unknown -> the closed cadence."""
    return _phase_value(_SNAPSHOT_CADENCE_ATTR, phase)
```

`session.PHASE_REGULAR == session.SESSION_REGULAR == "regular"` and
`PHASE_CLOSED == SESSION_CLOSED` (pinned by V266-2), so callers still passing
`session_state()` values get exactly today's numbers until V266-16/17 move
them. One behaviour change to know: `stale_after_s("bogus", "closed")` used to
return `None` and now raises (the kind is checked first); no caller passes a
kind other than the two literals (`git grep -n "stale_after_s(" swingbot`).

- [ ] **Step 4: Run the tests to verify they pass, with the callers' tests**

Run: `python scripts/dev/testrun.py file tests/refresher/test_admin_refresh_contract.py tests/admin_snapshots/test_snapshot_contract.py tests/admin_snapshots/test_snapshot_schedule.py tests/refresher/test_loop.py tests/admin_market/test_market_values.py tests/admin_market/test_market_updates.py`
Expected: PASS, `0 failed`, `0 xfailed` (the callers still pass `session_state`
values, which keep their numbers).

- [ ] **Step 5: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/shared/admin_refresh.py && python scripts/dev/complexity_gate.py`
Expected: no `py_compile` output; the gate reports no regression (`_phase_value` 2, `stale_after_s` 3).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/shared/admin_refresh.py tests/refresher/test_admin_refresh_contract.py tests/admin_snapshots/test_snapshot_contract.py
git commit -m "feat(v266): admin_refresh cadence, staleness and snapshot cadence keyed on session phases"
```

### Task V266-16: Refresher cycle on `session_phase`

**Model:** sonnet — three call sites in one loop module plus tests at fixed New York instants; the only subtlety is which existing tests pin the old three-state strings.

**Files:**
- Modify: `swingbot/refresher/loop.py` (module docstring; `CycleReport.session` / `CycleContext.session` comments :46-67; `_context` :98; `run_cycle` :118-146; `_cadence_now` :174-179)
- Modify: `tests/refresher/test_loop.py` (`test_cadence_follows_the_session` :89, `test_inner_tick_reloads_env_and_returns_when_the_queue_has_work` :114; new tests)

**Interfaces:**
- Consumes: `session.session_phase(now: datetime | None = None) -> str` and `session.PHASES` (V266-2); `admin_refresh.cadence_s(phase)` and `admin_refresh.snapshot_cadence_s(phase)` accepting every phase, unknown → closed (V266-15b); `config.ADMIN_REFRESH_OVERNIGHT_S`, `config.ADMIN_REFRESH_PAUSE_S` (V266-15); `config.SESSION_MODEL` (V266-1); `snapshot_job.due_keys(now, last_runs, *, session, builder_keys, trades_changed, scan_completed, queued)` (exists, `swingbot/refresher/snapshot_job.py:296`).
- Produces: `CycleReport.session`, `CycleContext.session` and the heartbeat row's `session` column carry the phase string (`overnight|premarket|regular|afterhours|pause|closed`) instead of `regular|extended|closed`. No signature changes.

What else reads `ctx.session` (checked with `git grep -n "ctx.session" swingbot/refresher`):
`snapshot_job.snapshot_step` passes it to `due_keys` → `snapshot_cadence_s`,
which accepts every phase after V266-15b; `benchmarks.benchmarks_step`
compares it to `session.SESSION_REGULAR` (`"regular"`, the same string as
`PHASE_REGULAR`), so the intraday benchmark refresh still runs in the regular
session only. Nothing reads the heartbeat row's `session` column back
(`git grep -n "refresher_heartbeat" swingbot scripts` outside `core/db`: only
`market_updates._heartbeat_row`, which uses `beat_at`, `cadence_s` and, from
V266-17, the guard counters). The column is `Text NOT NULL` with no check
constraint, so the new strings need no migration.

- [ ] **Step 1: Write the failing tests**

In `tests/refresher/test_loop.py`, add to the imports:

```python
from swingbot.core.market import session
from swingbot.refresher import snapshot_job
```

and below `REGULAR = ...`:

```python
OVERNIGHT = datetime(2026, 12, 8, 7, 0, tzinfo=UTC)   # Tue 02:00 ET (EST): overnight, trade date Tue
PAUSE = datetime(2026, 12, 8, 1, 30, tzinfo=UTC)      # Mon 20:30 ET: Mon and Tue trade -> pause
```

Replace `test_cadence_follows_the_session` with:

```python
def test_cadence_follows_the_session(env, monkeypatch):
    monkeypatch.setattr(loop.config, "SESSION_MODEL", "23x5")
    assert loop.run_cycle(datetime(2026, 10, 31, 15, 0, tzinfo=UTC)).cadence_s == 1800.0
    # v266: the cycle carries the phase, so Wed 08:00 ET is "premarket", not "extended".
    report = loop.run_cycle(datetime(2026, 10, 28, 12, 0, tzinfo=UTC))
    assert (report.session, report.cadence_s) == ("premarket", 300.0)
```

In `test_inner_tick_reloads_env_and_returns_when_the_queue_has_work`, replace
the line

```python
    monkeypatch.setattr(loop.session, "session_state", lambda now=None: "closed")   # 1800 s cadence
```

with

```python
    monkeypatch.setattr(loop.session, "session_phase", lambda now=None: "closed")   # 1800 s cadence
```

Append the new tests at the end of the file:

```python
def test_overnight_cycle_uses_the_overnight_cadence(env, monkeypatch):
    """Spec Tests: the refresher cycle at 02:00 ET under 23x5 does not raise."""
    monkeypatch.setattr(loop.config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(loop.config, "ADMIN_REFRESH_OVERNIGHT_S", 240)
    seen = []
    loop.STEPS.append(seen.append)
    report = loop.run_cycle(OVERNIGHT)
    assert (report.session, report.cadence_s, report.error) == ("overnight", 240.0, None)
    [ctx] = seen
    assert ctx.session == "overnight" and ctx.symbols.quotes == ("AAPL",)
    [beat] = env.beat.beats
    assert (beat["session"], beat["cadence_s"], beat["last_error"]) == ("overnight", 240.0, None)


def test_pause_cycle_uses_the_pause_cadence(env, monkeypatch):
    monkeypatch.setattr(loop.config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(loop.config, "ADMIN_REFRESH_PAUSE_S", 900)
    report = loop.run_cycle(PAUSE)
    assert (report.session, report.cadence_s, report.error) == ("pause", 900.0, None)
    assert env.beat.beats[-1]["session"] == "pause"


@pytest.mark.parametrize("now", [OVERNIGHT, PAUSE])
def test_rth_model_runs_the_night_on_the_closed_cadence(env, monkeypatch, now):
    monkeypatch.setattr(loop.config, "SESSION_MODEL", "rth")
    report = loop.run_cycle(now)
    assert (report.session, report.cadence_s) == ("closed", 1800.0)
    assert env.beat.beats[-1]["session"] == "closed"


def test_cadence_now_reads_the_phase(monkeypatch):
    monkeypatch.setattr(loop.session, "session_phase", lambda now=None: "overnight")
    monkeypatch.setattr(loop.config, "ADMIN_REFRESH_OVERNIGHT_S", 240)
    assert loop._cadence_now() == 240.0


def test_cadence_now_falls_back_to_the_poll_interval_when_the_clock_fails(monkeypatch):
    def boom(now=None):
        raise RuntimeError("clock")
    monkeypatch.setattr(loop.session, "session_phase", boom)
    assert loop._cadence_now() == loop.QUEUE_POLL_S


@pytest.mark.parametrize("phase", session.PHASES)
def test_every_phase_feeds_the_snapshot_schedule(phase):
    def due(last_runs):
        return snapshot_job.due_keys(REGULAR, last_runs, session=phase, builder_keys=("risk",),
                                     trades_changed=False, scan_completed=False, queued=())
    assert due({}) == ["risk"]
    assert due({"risk": REGULAR - timedelta(seconds=1)}) == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_loop.py`
Expected: FAIL — `test_cadence_follows_the_session` gets `"extended"`,
the overnight/pause tests get `("closed", 1800.0, None)`,
`test_cadence_now_reads_the_phase` gets 1800.0 or 30.0 (it still reads
`session_state`), and the clock-failure test returns a cadence instead of
`QUEUE_POLL_S`. `test_every_phase_feeds_the_snapshot_schedule` and the
`rth` test already pass (V266-15b); they guard against regressions.

- [ ] **Step 3: Run the cycle on the phase**

In `swingbot/refresher/loop.py`, add one paragraph at the end of the module
docstring (before the closing `"""`):

```python
v266: the cycle runs on ``session.session_phase`` (overnight, premarket,
regular, afterhours, pause, closed), so the 21:00-04:00 New York night
session gets its own cadence; ``CycleReport.session``, ``CycleContext.session``
and the heartbeat's ``session`` column carry the phase string.
```

Change the two dataclass fields' lines to carry a comment:

```python
@dataclass
class CycleReport:
    session: str            # v266: the session phase (session.session_phase)
    cadence_s: float
```

```python
@dataclass
class CycleContext:
    now: datetime
    session: str            # v266: the session phase (session.session_phase)
    symbols: SymbolSet
```

Replace `_context` (lines 98-105) with:

```python
def _context(now: datetime, phase: str, report: CycleReport, *, full: bool) -> CycleContext:
    # Symbols first: a failure here must leave the queue untaken, never lost.
    symbols = symbol_set() if full else SymbolSet((), ())
    taken = refresh_queue_repo().take(QUEUE_TAKE_LIMIT)
    quotes = [r["key"] for r in taken if r.get("kind") == admin_refresh.QUEUE_KIND_QUOTE]
    snaps = [r["key"] for r in taken if r.get("kind") == admin_refresh.QUEUE_KIND_SNAPSHOT]
    return CycleContext(now=now, session=phase, symbols=symbols, queued_quotes=quotes,
                        queued_snapshots=snaps, scan_running=_scan_running(), report=report)
```

Replace `run_cycle` (lines 118-146) with:

```python
def run_cycle(now: datetime | None = None) -> CycleReport:
    global _last_full
    now = now or datetime.now(timezone.utc)
    phase = session.session_phase(now)
    report = CycleReport(session=phase, cadence_s=admin_refresh.cadence_s(phase))
    started = time.monotonic()
    try:
        if admin_refresh.refresher_on():
            full = _last_full is None or (now - _last_full).total_seconds() >= report.cadence_s - 1.0
            ctx = _context(now, phase, report, full=full)
            if full:
                _last_full = now
            _run_steps(ctx)
        else:
            # Kill switch (ADMIN_REFRESHER / MARKETDATA_LAYER off): no fetch and
            # no queue drain, but the heartbeat below still beats; the next
            # cycle after a .env hot-reload resumes with a full pass.
            _last_full = None
    except Exception as exc:  # noqa: BLE001 - a cycle never kills the process
        report.error = _describe(exc)
        swallowed(log, "ops.refresher.cycle", exc, level=logging.WARNING)
    _guard("prune", lambda: refresh_queue_repo().prune(
        now - timedelta(seconds=admin_refresh.QUEUE_RETENTION_S)))
    _guard("heartbeat", lambda: refresher_heartbeat_repo().beat(
        cadence_s=report.cadence_s, session=phase, last_error=report.error, now=now,
        cycle_ms=int((time.monotonic() - started) * 1000)))
    if report.changed:
        _guard("notify", lambda: notify.publish("market"))
    return report
```

(Only `state` → `phase` and `session_state` → `session_phase` change; the body
is otherwise identical, so its complexity stays 7.)

Replace `_cadence_now` (lines 174-179) with:

```python
def _cadence_now() -> float:
    try:
        return admin_refresh.cadence_s(session.session_phase())
    except Exception as exc:  # noqa: BLE001 - fall back to the poll interval
        swallowed(log, "ops.refresher.cadence", exc, level=logging.WARNING)
        return QUEUE_POLL_S
```

`_sleep_until_due` re-reads `_cadence_now()` every `QUEUE_POLL_S` tick after
`_reload_if_env_changed()`, so a `SESSION_MODEL` flip or a cadence edit in the
VM `.env` takes effect within 5 s, and a wait begun at 20:59 in `pause`
(1800 s) ends 300 s after that cycle started once the phase turns `overnight`
at 21:00.

- [ ] **Step 4: Run the tests to verify they pass, with the other refresher steps**

Run: `python scripts/dev/testrun.py file tests/refresher/test_loop.py tests/refresher/test_benchmarks_step.py tests/refresher/test_quote_cycle.py tests/admin_snapshots/test_snapshot_schedule.py`
Expected: PASS, `0 failed`, `0 xfailed`.

- [ ] **Step 5: Confirm no `session_state` call is left in the refresher**

Run: `git grep -n "session_state" swingbot/refresher`
Expected: no output.

- [ ] **Step 6: Syntax and complexity check**

Run: `python -m py_compile swingbot/refresher/loop.py && python scripts/dev/complexity_gate.py`
Expected: no `py_compile` output; the gate reports no regression (`run_cycle` 7).

- [ ] **Step 7: Commit**

```bash
git add swingbot/refresher/loop.py tests/refresher/test_loop.py
git commit -m "feat(v266): refresher cycle, cadence poll and heartbeat run on the session phase"
```

### Task V266-17: Admin market status: `phase`, guard counters, market values on phases

**Model:** sonnet — two admin modules switch call sites and gain one small helper; the work is mostly in test fixtures that pin the old three-state clock.

**Files:**
- Modify: `swingbot/admin/api_v1/market_updates.py` (`status_block` :151-168, `refresher_health` :171-181, new `_GUARD_COUNTERS`, `_count`, `_guard_counts` above `status_block`)
- Modify: `swingbot/admin/market_values.py` (`session.session_state()` → `session.session_phase()` at :91, :132, :202, :227)
- Modify: `tests/admin_market/conftest.py` (`session_is` :98-105 pins both clocks)
- Modify: `tests/admin_market/test_market_updates.py` (one existing test extended; new tests)
- Modify: `tests/admin_market/test_market_values.py` (new tests; `config` and `timedelta` imports)
- Modify: `tests/admin/test_api_quote_fields.py` (`door` fixture :97-104 also pins `session_phase`)

**Interfaces:**
- Consumes: `session.session_phase(now=None) -> str` (V266-2); `admin_refresh.cadence_s(phase)`, `admin_refresh.stale_after_s(kind, phase)` (V266-15b); `config.ADMIN_STALE_PRICE_OVERNIGHT_S`, `ADMIN_STALE_SNAPSHOT_OVERNIGHT_S`, `ADMIN_REFRESH_PAUSE_S` (V266-15); `RefresherHeartbeatRepository.read()` returning keys `rth_guard_mismatches`, `rth_guard_unexplained` (V266-11); `iso` (exists, `swingbot/admin/api_v1/__init__.py:111`, imported by `market_updates`).
- Produces (consumed by V266-18, V266-19, V266-20):
  - `status_block(now: datetime | None = None) -> dict` keys: `session` (unchanged three-state `session_state`), **`phase`** (`session_phase`), `last_close_at`, `stale_price_s` / `stale_snapshot_s` (now by phase), `heartbeat: {"beat_at", "cadence_s", "stalled", "rth_guard_mismatches": int, "rth_guard_unexplained": int}` (cumulative totals, `0` when the row or column is missing or unusable).
  - `refresher_health() -> dict`: when on, adds `rth_guard_mismatches: int` and `rth_guard_unexplained: int`; the off dict stays exactly `{"status": "off", "beat_at": None, "cadence_s": None, "last_error": None}` (no heartbeat read when off; the counters still reach the SPA through `/market/updates`).
  - `tests/admin_market/conftest.py::session_is(value)` pins `session_state` and `session_phase` together: a phase pins its three-state image (`premarket`/`afterhours` → `extended`, `overnight`/`pause` → `closed`), a three-state value its phase image (`extended` → `premarket`).

Why `market_values` switches: its four staleness lookups decide whether a
stored price is labelled stale and re-queued. On `session_state` the
21:00-04:00 night reads `closed` (never stale), so an overnight price hours
old would show as current; on the phase it is judged with the overnight
threshold, and the 20:00-21:00 `pause` stays never-stale like `closed`.

- [ ] **Step 1: Make `session_is` pin both clocks**

In `tests/admin_market/conftest.py`, replace the `session_is` fixture with:

```python
#: v266: session_is pins both clocks. A phase pins its session_state image, a
#: three-state value its phase image ("extended" -> "premarket").
_STATE_OF_PHASE = {"premarket": "extended", "afterhours": "extended",
                   "overnight": "closed", "pause": "closed"}
_PHASE_OF_STATE = {"extended": "premarket"}


@pytest.fixture
def session_is(monkeypatch):
    from swingbot.core.market import session

    def pin(value):
        state = _STATE_OF_PHASE.get(value, value)
        phase = _PHASE_OF_STATE.get(value, value)
        monkeypatch.setattr(session, "session_state", lambda now=None: state)
        monkeypatch.setattr(session, "session_phase", lambda now=None: phase)
    pin("regular")
    return pin
```

In `tests/admin/test_api_quote_fields.py`, in the `door` fixture, directly
after `monkeypatch.setattr(session, "session_state", lambda now=None: "extended")`
add:

```python
    monkeypatch.setattr(session, "session_phase", lambda now=None: "premarket")
```

- [ ] **Step 2: Write the failing tests**

In `tests/admin_market/test_market_updates.py`, extend
`test_without_since_only_status_is_filled` with three lines at its end:

```python
    assert status["phase"] == "regular"
    assert status["heartbeat"]["rth_guard_mismatches"] == 0
    assert status["heartbeat"]["rth_guard_unexplained"] == 0
```

Then append:

```python
UTC = timezone.utc
OVERNIGHT = datetime(2026, 12, 8, 7, 0, tzinfo=UTC)   # Tue 02:00 ET (EST): overnight
PAUSE = datetime(2026, 12, 8, 1, 30, tzinfo=UTC)      # Mon 20:30 ET: maintenance pause


def _row(beat_at, **extra):
    return {"beat_at": beat_at, "cadence_s": 300.0, "session": "overnight",
            "cycle_ms": 900, "last_error": None, **extra}


@pytest.fixture
def phase_clock(market, monkeypatch):
    """The real clock (no session_is) at fixed instants, refresher on."""
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "ADMIN_REFRESHER", "on")
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    return market


def test_status_block_reports_phase_and_guard_count(phase_clock, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_STALE_PRICE_OVERNIGHT_S", 901)
    monkeypatch.setattr(config, "ADMIN_STALE_SNAPSHOT_OVERNIGHT_S", 1801)
    beat = OVERNIGHT - timedelta(seconds=30)
    phase_clock.heartbeat.row = _row(beat, rth_guard_mismatches=2, rth_guard_unexplained=11)
    block = market_updates.status_block(OVERNIGHT)
    assert (block["session"], block["phase"]) == ("closed", "overnight")
    assert (block["stale_price_s"], block["stale_snapshot_s"]) == (901.0, 1801.0)
    assert block["heartbeat"] == {"beat_at": market_updates.iso(beat), "cadence_s": 300.0,
                                  "stalled": False, "rth_guard_mismatches": 2,
                                  "rth_guard_unexplained": 11}
    assert block["last_close_at"] == market_updates.iso(datetime(2026, 12, 7, 21, 0, tzinfo=UTC))


def test_status_block_in_the_pause_uses_the_pause_cadence_and_is_never_stale(phase_clock,
                                                                             monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REFRESH_PAUSE_S", 900)
    block = market_updates.status_block(PAUSE)          # no heartbeat row
    assert (block["session"], block["phase"]) == ("closed", "pause")
    assert block["stale_price_s"] is None and block["stale_snapshot_s"] is None
    assert block["heartbeat"]["cadence_s"] == 900.0 and block["heartbeat"]["stalled"] is True
    assert (block["heartbeat"]["rth_guard_mismatches"],
            block["heartbeat"]["rth_guard_unexplained"]) == (0, 0)


def test_status_block_under_rth_reports_the_night_as_closed(phase_clock, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    block = market_updates.status_block(OVERNIGHT)
    assert (block["session"], block["phase"], block["stale_price_s"]) == ("closed", "closed", None)


@pytest.mark.parametrize("extra", [
    {},
    {"rth_guard_mismatches": None, "rth_guard_unexplained": None},
    {"rth_guard_mismatches": "x", "rth_guard_unexplained": -1},
])
def test_guard_counts_read_zero_when_missing_or_unusable(phase_clock, extra):
    phase_clock.heartbeat.row = _row(OVERNIGHT, **extra)
    hb = market_updates.status_block(OVERNIGHT)["heartbeat"]
    assert (hb["rth_guard_mismatches"], hb["rth_guard_unexplained"]) == (0, 0)


def test_health_carries_both_guard_counters(on_client, market):
    market.heartbeat.row = {**_beat(10), "rth_guard_mismatches": 3, "rth_guard_unexplained": 7}
    block = on_client.get("/api/v1/system/health").get_json()["refresher"]
    assert (block["status"], block["rth_guard_mismatches"],
            block["rth_guard_unexplained"]) == ("ok", 3, 7)
```

`test_health_reports_off_when_the_flag_is_off` stays unchanged: it pins the
off dict exactly, without counters.

In `tests/admin_market/test_market_values.py`, change the first import line
to `from datetime import datetime, timedelta, timezone`, add
`from swingbot import config` below it, and append:

```python
def test_overnight_reads_the_overnight_price_staleness(market, session_is, monkeypatch):
    session_is("overnight")
    monkeypatch.setattr(config, "ADMIN_STALE_PRICE_OVERNIGHT_S", 100)
    market.quote("A", 1.0, age_s=10)
    market.quote("B", 2.0, age_s=200)
    quotes = mv.read_quotes(["A", "B"])
    assert market.queue.pending == {(QUEUE_KIND_QUOTE, "B"): PRIORITY_MISSING}
    assert mv.total_meta(quotes.values())["stale_count"] == 1
    assert mv.quote_fields(quotes["B"])["current_price_stale"] is True


def test_pause_never_labels_or_requeues_old_quotes(market, session_is):
    session_is("pause")
    market.quote("A", 1.0, age_s=3 * 86400)
    quotes = mv.read_quotes(["A"])
    assert market.queue.pending == {}
    assert mv.total_meta(quotes.values())["stale_count"] == 0
    assert mv.quote_fields(quotes["A"])["current_price_stale"] is False


def test_snapshot_in_the_pause_is_judged_against_the_last_close(session_is):
    session_is("pause")
    now = datetime(2026, 12, 8, 1, 30, tzinfo=timezone.utc)      # Mon 20:30 ET
    close = datetime(2026, 12, 7, 21, 0, tzinfo=timezone.utc)    # Mon 16:00 ET
    assert mv._snapshot_stale(close - timedelta(minutes=1), now) is True
    assert mv._snapshot_stale(close + timedelta(minutes=1), now) is False
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_market/test_market_updates.py tests/admin_market/test_market_values.py`
Expected: FAIL — `KeyError: 'phase'` and missing `rth_guard_*` keys in the
status and health blocks; the overnight market-values test sees no stale
quote (the door still reads `session_state`, pinned `closed`). The pause
tests already pass (pause and closed agree); they guard the new path.

- [ ] **Step 4: Add `phase` and the guard counters to the status and health blocks**

In `swingbot/admin/api_v1/market_updates.py`, directly above
`def status_block`, add:

```python
#: v266: cumulative RTH-guard counters on the refresher heartbeat row (V266-11):
#: held bars, and bars with an unexplained discrepancy (logged, never held).
_GUARD_COUNTERS = ("rth_guard_mismatches", "rth_guard_unexplained")


def _count(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _guard_counts(row: dict) -> dict[str, int]:
    """Both counters as non-negative ints; 0 when the row or column is missing."""
    return {key: _count(row.get(key)) for key in _GUARD_COUNTERS}
```

Replace `status_block` with:

```python
def status_block(now: datetime | None = None) -> dict:
    from swingbot.core.market import session
    from swingbot.core.marketdata.shared import admin_refresh
    now = now or datetime.now(timezone.utc)
    state = session.session_state(now)
    phase = session.session_phase(now)
    row = _heartbeat_row() or {}
    beat_at = row.get("beat_at")
    cadence = row.get("cadence_s") or admin_refresh.cadence_s(phase)
    stalled = admin_refresh.refresher_on() and admin_refresh.heartbeat_stalled(
        beat_at, cadence, now)
    return {
        "session": state,
        "phase": phase,
        "last_close_at": iso(session.last_regular_close(now)),
        "stale_price_s": admin_refresh.stale_after_s("price", phase),
        "stale_snapshot_s": admin_refresh.stale_after_s("snapshot", phase),
        "heartbeat": {"beat_at": iso(beat_at), "cadence_s": cadence,
                      "stalled": bool(stalled), **_guard_counts(row)},
    }
```

Replace `refresher_health` with:

```python
def refresher_health() -> dict:
    from swingbot.core.market import session
    from swingbot.core.marketdata.shared import admin_refresh
    if not admin_refresh.refresher_on():
        return {"status": "off", "beat_at": None, "cadence_s": None, "last_error": None}
    row = _heartbeat_row() or {}
    beat_at = row.get("beat_at")
    cadence = row.get("cadence_s") or admin_refresh.cadence_s(session.session_phase())
    stalled = admin_refresh.heartbeat_stalled(beat_at, cadence)
    return {"status": "stalled" if stalled else "ok", "beat_at": iso(beat_at),
            "cadence_s": cadence, "last_error": row.get("last_error"),
            **_guard_counts(row)}
```

`Any` is already imported (`from typing import Any`, line 14).

- [ ] **Step 5: Read staleness by phase in the market-values door**

In `swingbot/admin/market_values.py`, replace each of the four
`session.session_state()` calls with `session.session_phase()`:

- `_due` (:91): `limit = admin_refresh.stale_after_s("price", session.session_phase())`
- `quote_fields` (:132): `limit = admin_refresh.stale_after_s("price", session.session_phase())`
- `_stale_count` (:202): `limit = admin_refresh.stale_after_s("price", session.session_phase())`
- `_snapshot_stale` (:227): `limit = admin_refresh.stale_after_s("snapshot", session.session_phase())`

Nothing else in the module changes (`_session_day` keeps its own
`TAPE_OPEN` rule; `session_priced` is v267's).

- [ ] **Step 6: Run the tests to verify they pass, with every `session_is` user**

Run: `python scripts/dev/testrun.py file tests/admin_market/test_market_updates.py tests/admin_market/test_market_values.py tests/admin_market/test_tape_watchlist_market.py tests/admin_snapshots/test_market_updates_snapshots.py tests/admin_snapshots/test_risk_route.py tests/admin_snapshots/test_snapshot_door.py tests/admin/test_api_quote_fields.py tests/admin/test_api_v1_ops_health.py`
Expected: PASS, `0 failed`, `0 xfailed`.

- [ ] **Step 7: Confirm the admin clock reads**

Run: `git grep -n "session_state" swingbot/admin/market_values.py swingbot/admin/api_v1/market_updates.py`
Expected: exactly one line, `market_updates.py` `state = session.session_state(now)` (the kept `session` key).

- [ ] **Step 8: Syntax and complexity check**

Run: `python -m py_compile swingbot/admin/api_v1/market_updates.py swingbot/admin/market_values.py && python scripts/dev/complexity_gate.py`
Expected: no `py_compile` output; the gate reports no regression (`status_block` 2, `refresher_health` 3, `_count` 2).

- [ ] **Step 9: Commit**

```bash
git add swingbot/admin/api_v1/market_updates.py swingbot/admin/market_values.py tests/admin_market/conftest.py tests/admin_market/test_market_updates.py tests/admin_market/test_market_values.py tests/admin/test_api_quote_fields.py
git commit -m "feat(v266): market status reports phase and both RTH-guard counters; admin staleness by phase"
```

