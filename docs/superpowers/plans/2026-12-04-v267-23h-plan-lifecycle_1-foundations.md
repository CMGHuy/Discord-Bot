# v267 — 23h plan lifecycle, part 1: foundations (minute bars, config keys, plan fields and `plan_rth_cf`, brake state)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)
**Index:** [2026-12-04-v267-23h-plan-lifecycle_0-index.md](2026-12-04-v267-23h-plan-lifecycle_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V267-1..V267-4. V267-1, V267-2 and V267-3 are independent of each other; V267-4 needs V267-2 (`EXT_ENTRIES`, `EXT_LOSS_STREAK`). Before the first task: `git grep -n "def session_phase" swingbot/core/market/session.py` must hit (v266 merged); if not, stop.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part fixes (beyond the index contracts):

- **Minute-bar feed.** `AlpacaProvider.minute_bars` asks the provider's configured live feed (`ALPACA_DATA_FEED_LIVE`, `iex` on the free plan) with no SIP-delay clamp, because a delayed bar is useless to a poll. If that feed carries no overnight trades, the newest bar lags past `MINUTE_BARS_MAX_LAG`, the router returns None and the PlanManager books `sampled` (Handoff 6). Switching the overnight read to another feed (`overnight`, `boats`) is a follow-up the provider check's result decides; it is not built here.
- **Provider check.** `scripts/ops/overnight_feed_check.py` probes the feeds `iex`, `sip`, `overnight`, `boats` directly (latest trade, latest quote, 1-minute bars over the last 30 minutes) and prints a markdown table for the spec's `## Results`. It is read-only and runs on the VM through `scripts/ops/ssh-hetzner.sh` during an `overnight` phase (Sunday to Thursday, 20:00 to 03:50 New York).
- **`plan_rth_cf` shape.** Modelled on `killswitch`: `id BigInteger` primary key plus `plan_id Text NOT NULL UNIQUE`, so `plan_id` is promoted like `killswitch.key`. No index beyond the unique constraint, no SSE channel, no check constraint on `rth_cf_outcome` (the replay's own outcome string).
- **Brake streak.** `ext_brake.record_exit(outside_regular_stop=True)` adds one to the streak; any other exit (a target, a time exit, a regular-hours stop) resets it to 0, because the spec counts *consecutive* outside-regular stop-outs. A record that changes nothing writes nothing.
- **Export of the kill switch.** `scripts/db/export_json._shape_killswitch` takes `rows[0]` of an unordered read; with the `ext_brake` row beside `global` it could export the wrong row. V267-4 filters it to `key == "global"`.

# Phase 1: Feed and switches

### Task V267-1: Overnight feed: 1-minute Alpaca bars and the provider check

**Model:** sonnet — a new provider method and router wrapper following the existing `history_bars` / `intraday_bars` patterns, plus a read-only ops script with pure decision logic.

**Files:**
- Modify: `swingbot/core/marketdata/providers/alpaca_provider.py` (`HISTORY_TIMEFRAMES` gains `"1min"`; new `AlpacaProvider.minute_bars` after `history_bars`)
- Modify: `swingbot/core/marketdata/providers/router.py` (`_QUOTE_METHODS` gains `"minute_bars"`; new `MINUTE_BARS_MAX_LAG`, `minute_bars_since` after `intraday_bars`)
- Create: `scripts/ops/overnight_feed_check.py`
- Create: `tests/marketdata/test_minute_bars.py` (suite `marketdata`, existing directory)
- Modify: `docs/superpowers/specs/2026-12-04-v267-23h-plan-lifecycle-design.md` (new `## Results` section after `## Rollout`, before `## Panel review`)

**Interfaces:**
- Consumes: `alpaca_provider._frames_from_raw`, `AlpacaProvider._call`, `AlpacaProvider._bars_client`, `AlpacaProvider._live_feed`, `base.to_alpaca_symbol`, `base.is_alpaca_eligible`, `router._active_provider`, `router._attempt`, `base.SOURCE_ALPACA`; v266 `session.session_phase`, `session.PHASE_OVERNIGHT` (script only).
- Produces (consumed by V267-11):
  - `alpaca_provider.HISTORY_TIMEFRAMES["1min"]` = `TimeFrame.Minute` (wire `"1Min"`).
  - `AlpacaProvider.minute_bars(self, ticker: str, start: datetime, end: datetime) -> pd.DataFrame | None` — one symbol, 1-minute bars over `[start, end]` on the configured live feed, `Adjustment.RAW`, **no SIP-delay clamp**; lowercase `open..volume`, tz-aware UTC index; None when no bars; raises `AlpacaMiss` / `AlpacaAuthError` like every provider call.
  - `router.MINUTE_BARS_MAX_LAG = timedelta(seconds=120)`.
  - `router.minute_bars_since(ticker: str, since: datetime, now: datetime) -> pd.DataFrame | None` — rows with index in `(since, now]`, sorted, `attrs["source"] == "alpaca"`; None when Alpaca is not the active provider, the ticker is not Alpaca-eligible, the call misses, nothing is left after filtering, or the newest bar starts before `now - MINUTE_BARS_MAX_LAG`. `since`/`now` must be tz-aware (`ValueError` otherwise).

- [ ] **Step 1: Write the failing tests** — create `tests/marketdata/test_minute_bars.py`:

```python
"""v267 V267-1: 1-minute Alpaca bars, router.minute_bars_since, the overnight feed check."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata.providers import alpaca_provider as ap
from swingbot.core.marketdata.providers import router

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import overnight_feed_check as ofc  # noqa: E402

NOW = datetime(2026, 12, 8, 7, 15, tzinfo=timezone.utc)   # Tue 02:15 ET, overnight phase

def _raw(symbol, stamps):
    return {symbol: [{"t": t, "o": 10.0, "h": 10.5, "l": 9.5, "c": 10.2, "v": 300, "n": 3, "vw": 10.1}
                     for t in stamps]}

class FakeClient:
    def __init__(self, bars=None, exc=None):
        self.bars, self.exc, self.requests = bars, exc, []
    def get_stock_bars(self, req):
        self.requests.append(req)
        if self.exc: raise self.exc
        return self.bars

def _prov(client):
    return ap.AlpacaProvider("k", "s", "iex", client=client, now=lambda: NOW)

# --- provider ---------------------------------------------------------------
def test_1min_joins_the_history_timeframes():
    assert ap.HISTORY_TIMEFRAMES["1min"].value == "1Min"
    assert set(ap.HISTORY_TIMEFRAMES) == {"15min", "30min", "1d", "1min"}

def test_minute_bars_ask_the_live_feed_raw_without_the_sip_clamp():
    c = FakeClient(bars=_raw("AAPL", ["2026-12-08T07:13:00Z", "2026-12-08T07:14:00Z"]))
    out = _prov(c).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW)
    req = c.requests[0]
    assert req.symbol_or_symbols == ["AAPL"] and req.timeframe.value == "1Min"
    assert str(req.feed.value) == "iex" and str(req.adjustment.value) == "raw"
    assert req.end == NOW.replace(tzinfo=None)          # not clamped to NOW - 16 min
    assert list(out.columns) == ["open", "high", "low", "close", "volume"]
    assert str(out.index.tz) == "UTC" and len(out) == 2

@pytest.mark.parametrize("bars", [{}, {"AAPL": []}, None])
def test_minute_bars_without_bars_is_none(bars):
    assert _prov(FakeClient(bars=bars)).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW) is None

def test_minute_bars_class_share_uses_the_dotted_symbol():
    c = FakeClient(bars=_raw("BRK.B", ["2026-12-08T07:14:00Z"]))
    assert len(_prov(c).minute_bars("BRK-B", NOW - timedelta(minutes=2), NOW)) == 1
    assert c.requests[0].symbol_or_symbols == ["BRK.B"]

def test_minute_bars_errors_are_misses():
    with pytest.raises(ap.AlpacaMiss):
        _prov(FakeClient(exc=RuntimeError("500"))).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW)
    err = Exception("forbidden"); err.status_code = 403
    with pytest.raises(ap.AlpacaAuthError):
        _prov(FakeClient(exc=err)).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW)

# --- router -----------------------------------------------------------------
def _frame(*minutes_before_now):
    idx = pd.DatetimeIndex([NOW - timedelta(minutes=m) for m in minutes_before_now], name="timestamp")
    return pd.DataFrame({"open": 10.0, "high": 10.5, "low": 9.5, "close": 10.2, "volume": 300.0}, index=idx)

class FakeProvider:
    def __init__(self, frame=None, exc=None):
        self.frame, self.exc, self.calls = frame, exc, []
    def minute_bars(self, ticker, start, end):
        self.calls.append((ticker, start, end))
        if self.exc: raise self.exc
        return self.frame

@pytest.fixture
def enabled(monkeypatch):
    for attr, value in (("ALPACA_ENABLED", True), ("ALPACA_API_KEY_ID", "k"), ("ALPACA_API_SECRET_KEY", "s"),
                        ("ALPACA_TIMEOUT_SECONDS", 0.5), ("ALPACA_BARS_TIMEOUT_SECONDS", 0.5),
                        ("ALPACA_BREAKER_FAILURES", 2), ("ALPACA_BREAKER_COOLDOWN_SECONDS", 60)):
        monkeypatch.setattr(config, attr, value)
    router.reset()
    yield
    router.reset()

def _use(monkeypatch, prov):
    monkeypatch.setattr(router, "_provider_factory", lambda *a: prov)
    return prov

def test_rows_since_the_last_poll_up_to_now(enabled, monkeypatch):
    prov = _use(monkeypatch, FakeProvider(_frame(3, 2, 1, 0)))
    out = router.minute_bars_since("AAPL", NOW - timedelta(minutes=2), NOW)
    assert list(out.index) == [NOW - timedelta(minutes=1), NOW]     # (since, now]: the 2-min bar is out
    assert out.attrs["source"] == "alpaca"
    assert prov.calls == [("AAPL", NOW - timedelta(minutes=2), NOW)]

def test_a_bar_exactly_at_the_lag_limit_is_kept_one_second_older_is_not(enabled, monkeypatch):
    since = NOW - timedelta(minutes=10)
    _use(monkeypatch, FakeProvider(_frame(5, 2)))
    assert router.minute_bars_since("AAPL", since, NOW) is not None
    old = _frame(5).set_axis([NOW - router.MINUTE_BARS_MAX_LAG - timedelta(seconds=1)])
    _use(monkeypatch, FakeProvider(old))
    assert router.minute_bars_since("AAPL", since, NOW) is None
    assert router.MINUTE_BARS_MAX_LAG == timedelta(seconds=120)

def test_disabled_alpaca_is_none_without_a_call(monkeypatch):
    monkeypatch.setattr(config, "ALPACA_ENABLED", False); router.reset()
    prov = _use(monkeypatch, FakeProvider(_frame(0)))
    assert router.minute_bars_since("AAPL", NOW - timedelta(minutes=1), NOW) is None
    assert prov.calls == []

def test_an_ineligible_ticker_is_none_without_a_call(enabled, monkeypatch):
    prov = _use(monkeypatch, FakeProvider(_frame(0)))
    assert router.minute_bars_since("^VIX", NOW - timedelta(minutes=1), NOW) is None
    assert prov.calls == []

@pytest.mark.parametrize("prov", [FakeProvider(exc=ap.AlpacaMiss("500")), FakeProvider(None),
                                  FakeProvider(_frame(5, 4))])
def test_miss_empty_or_nothing_after_since_is_none(enabled, monkeypatch, prov):
    _use(monkeypatch, prov)
    assert router.minute_bars_since("AAPL", NOW - timedelta(minutes=2), NOW) is None

def test_naive_datetimes_are_refused(enabled):
    with pytest.raises(ValueError):
        router.minute_bars_since("AAPL", datetime(2026, 12, 8, 7, 0), NOW)

# --- ops check (decision logic, no network) ---------------------------------
def _probe(feed, trade_s=None, quote_s=None, bars=0, bar_s=None, error=""):
    at = lambda s: None if s is None else NOW - timedelta(seconds=s)
    return ofc.FeedProbe(feed, at(trade_s), at(quote_s), bars, at(bar_s), error)

def test_summary_names_the_first_feed_serving_fresh_quotes_and_bars():
    probes = [_probe("iex", trade_s=30000), _probe("sip", error="subscription does not permit"),
              _probe("overnight", trade_s=20, quote_s=5, bars=12, bar_s=60)]
    assert ofc.summarise(probes, NOW) == {"quotes_feed": "overnight", "bars_feed": "overnight",
                                          "trades_feed": "overnight"}

def test_summary_without_any_fresh_feed_is_all_none():
    probes = [_probe("iex", trade_s=30000, quote_s=30000, bars=0)]
    assert ofc.summarise(probes, NOW) == {"quotes_feed": None, "bars_feed": None, "trades_feed": None}

def test_results_table_has_one_row_per_feed_and_the_phase():
    text = ofc.results_table([_probe("iex", trade_s=30000), _probe("overnight", 20, 5, 12, 60)],
                             NOW, "overnight")
    assert "| iex |" in text and "| overnight |" in text and "phase `overnight`" in text
    assert ofc.FRESH_S == 300 and ofc.FEEDS == ("iex", "sip", "overnight", "boats")

def test_exit_code_is_2_outside_overnight_0_when_served_1_when_not():
    served = {"quotes_feed": "overnight", "bars_feed": "overnight", "trades_feed": "overnight"}
    assert ofc.exit_code("regular", served) == 2
    assert ofc.exit_code("overnight", served) == 0
    assert ofc.exit_code("overnight", {**served, "bars_feed": None}) == 1
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_minute_bars.py`
Expected: collection error `ModuleNotFoundError: No module named 'overnight_feed_check'`.

- [ ] **Step 3: Implement the provider method** in `alpaca_provider.py`: add `"1min": TimeFrame.Minute` to `HISTORY_TIMEFRAMES` (extend its comment: `1min` is the v267 live intra-poll read, never stored). Add `minute_bars(self, ticker, start, end)` after `history_bars`: `symbol = to_alpaca_symbol(ticker)`; `StockBarsRequest(symbol_or_symbols=[symbol], timeframe=HISTORY_TIMEFRAMES["1min"], start=start, end=end, feed=self._live_feed, adjustment=Adjustment.RAW)`; `raw = self._call("get_stock_bars", req, self._bars_client) or {}`; return `_frames_from_raw(raw).get(symbol)` or None when missing/empty. Docstring: live poll path (v267 spec § 2), the configured live feed because SIP bars are 16 min late on the free plan, RAW because the levels are compared with live prints.

- [ ] **Step 4: Implement the router wrapper** in `router.py`: add `"minute_bars"` to `_QUOTE_METHODS` (it sits on the poll's short deadline, so it must not queue behind bulk bars; extend the comment). Add `from datetime import timedelta` and, after `intraday_bars`:

```python
#: v267: a newest minute bar older than this means the feed is not printing the
#: ticker now (no overnight feed, or no trades); the PlanManager then books `sampled`.
MINUTE_BARS_MAX_LAG = timedelta(seconds=120)

def minute_bars_since(ticker, since, now):
    """v267 spec § 2: the 1-minute bars printed since the last poll, (since, now],
    or None when they cannot be trusted as complete (see MINUTE_BARS_MAX_LAG)."""
    if since.tzinfo is None or now.tzinfo is None:
        raise ValueError("minute_bars_since needs tz-aware datetimes")
    if not is_alpaca_eligible(ticker) or _active_provider() is None:
        return None
    df = _attempt("minute_bars", ticker, since, now)
    if df is None or df.empty:
        return None
    df = df[(df.index > since) & (df.index <= now)].sort_index()
    if df.empty or df.index[-1] < now - MINUTE_BARS_MAX_LAG:
        return None
    df.attrs["source"] = SOURCE_ALPACA
    return df
```

- [ ] **Step 5: Write the ops check** `scripts/ops/overnight_feed_check.py` (`#!/usr/bin/env python3`, `chmod +x` not needed on Windows; `git update-index --chmod=+x` it like its siblings). Module docstring: read-only; run during an `overnight` phase as `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - AAPL SPY NVDA" < scripts/ops/overnight_feed_check.py`; prints the table for the v267 spec's `## Results`; exit 0 = a feed serves fresh quotes and 1-minute bars, 1 = none does, 2 = not run in the overnight phase. Same `ROOT`/`sys.path` preamble as `data_sources_check.py` (with `ROOT` falling back to `/app` when `__file__` is `<stdin>`: `ROOT = "/app" if not os.path.exists(__file__) else ...`). Contents:
  - `FEEDS = ("iex", "sip", "overnight", "boats")`, `FRESH_S = 300`, `TICKERS = ("AAPL", "SPY", "NVDA")`.
  - `@dataclass FeedProbe(feed: str, trade_at: datetime | None, quote_at: datetime | None, bars: int, last_bar_at: datetime | None, error: str = "")`.
  - `fresh(ts, now) -> bool` — `ts is not None and (now - ts).total_seconds() <= FRESH_S`.
  - `probe_feed(client, feed: str, ticker: str, now: datetime) -> FeedProbe` — `StockLatestTradeRequest`, `StockLatestQuoteRequest` (both `symbol_or_symbols=[ticker], feed=DataFeed(feed)`) via `client.get_stock_latest_trade` / `get_stock_latest_quote`, and `StockBarsRequest(timeframe=TimeFrame.Minute, start=now - timedelta(minutes=30), end=now, feed=DataFeed(feed))` via `get_stock_bars`; the quote counts only with both sides > 0; any exception becomes `FeedProbe(feed, None, None, 0, None, f"{type(exc).__name__}: {exc}")`, never a raise.
  - `summarise(probes, now) -> dict` — keys `quotes_feed`, `bars_feed`, `trades_feed`: the first feed in `FEEDS` order with a fresh quote / a fresh last bar and `bars > 0` / a fresh trade, else None.
  - `results_table(probes, now, phase) -> str` — a line `Run <now ISO> UTC, phase \`<phase>\`.`, then a markdown table `| feed | trade age s | quote age s | 1-min bars (30 min) | last bar age s | error |`, one row per probe (`-` for None).
  - `exit_code(phase, summary) -> int` — 2 when `phase != session.PHASE_OVERNIGHT`; 0 when `quotes_feed` and `bars_feed` are both set; else 1.
  - `main(argv)` — client `StockHistoricalDataClient(config.ALPACA_API_KEY_ID, config.ALPACA_API_SECRET_KEY)`, probes every feed for the first ticker of `argv or TICKERS` (one ticker is enough: a feed either carries the session or not), prints `results_table`, then `summarise` as `key: value` lines, returns `exit_code`. Guarded by `if __name__ == "__main__": sys.exit(main(sys.argv[1:]))`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_minute_bars.py`
Expected: all pass. Then `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py` and `python scripts/dev/testrun.py file tests/marketdata/test_provider_router.py`: green (the existing history-timeframe parametrisation is untouched).

- [ ] **Step 7: Run the provider check and record it.** During an `overnight` phase (Sunday to Thursday 20:00-03:50 New York; compute from `date -u`, Git Bash has no timezone data), run the read-only command from the docstring. Add to the spec, between `## Rollout` and `## Panel review`:

```markdown
## Results

### Overnight feed check (V267-1)

<the script's table and summary lines, verbatim>

Verdict: <"Alpaca serves overnight quotes and 1-minute bars on feed `<x>`" | "no overnight quotes or bars on this plan: the no-quote path (poll confirmation, model cost, `sampled`) is in force">.
```

If the task runs outside an overnight window, write the section with `Pending: run at the first overnight session after deploy (script exit 2 here).` and note it in `.superpowers/sdd/progress.md`; the controller fills it in. Never add a paid feed (spec § 7).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_provider.py swingbot/core/marketdata/providers/router.py scripts/ops/overnight_feed_check.py tests/marketdata/test_minute_bars.py docs/superpowers/specs/2026-12-04-v267-23h-plan-lifecycle-design.md
git commit -m "feat(v267): 1-minute Alpaca bars, router.minute_bars_since and the overnight feed check"
```

### Task V267-2: Config keys `EXT_ENTRIES`, `EXT_PRINT_BAND_R`, `EXT_QUOTE_MAX_AGE_S`, `EXT_LOSS_STREAK`

**Model:** haiku — four `Field` rows, their search class, mode table entries and `.env.example` lines, all values fixed below and pinned by a mirrored schema test.

**Files:**
- Modify: `swingbot/config.py` (four Fields after `TRAIL_NOTIFY_MIN_R` in section "Plan Engine v2"; `_SEARCH_CLASSES["live_only"]`; `_MODE_VALUES`; `_MODE_FALLBACK`)
- Modify: `.env.example` (four lines after `TRAIL_NOTIFY_MIN_R=0.25`)
- Create: `tests/test_config_v267_keys.py` (suite `config`, like `tests/test_config_v212_limit_entry.py`)

**Interfaces:**
- Consumes: `config.Field`, `config._cast`, `config.searchable_attrs`, `config.FIELDS`.
- Produces (consumed by V267-4, V267-6, V267-16, V267-17, V267-22 and later): module attributes `config.EXT_ENTRIES: str` (`"on"`/`"off"`, default `"on"`, unknown → `"on"`), `config.EXT_PRINT_BAND_R: float` (0.10), `config.EXT_QUOTE_MAX_AGE_S: int` (60), `config.EXT_LOSS_STREAK: int` (4). All hot-reloadable, `live_only`, never searchable.

- [ ] **Step 1: Write the failing test** — create `tests/test_config_v267_keys.py`:

```python
"""v267: the extended-hours switch, print-filter knobs and loss-streak brake threshold."""
import logging
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]
SECTION = "Plan Engine v2"
EXPECTED = {
    # attr: (type, default, cast default, min, max, step)
    "EXT_ENTRIES": ("select", "on", "on", None, None, None),
    "EXT_PRINT_BAND_R": ("float", "0.10", 0.10, 0, 1, 0.01),
    "EXT_QUOTE_MAX_AGE_S": ("number", "60", 60, 5, 600, 1),
    "EXT_LOSS_STREAK": ("number", "4", 4, 1, 20, 1),
}
ORDER = ["EXT_ENTRIES", "EXT_PRINT_BAND_R", "EXT_QUOTE_MAX_AGE_S", "EXT_LOSS_STREAK"]

def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)

@pytest.mark.parametrize("attr", ORDER)
def test_field_schema(attr):
    ftype, default, cast, lo, hi, step = EXPECTED[attr]
    field = _field(attr)
    assert field.key == attr
    assert (field.section, field.type, field.default) == (SECTION, ftype, default)
    assert (field.min, field.max, field.step) == (lo, hi, step)
    assert config._cast(field, field.default) == cast
    assert field.hot_reloadable is True
    assert field.search_class == "live_only"
    assert attr not in config.searchable_attrs()

@pytest.mark.parametrize("attr", ORDER)
def test_module_attribute_defaults(attr):
    assert getattr(config, attr) == EXPECTED[attr][2]
    assert type(getattr(config, attr)) is type(EXPECTED[attr][2])

def test_the_four_follow_the_stop_move_threshold_in_order():
    attrs = [f.attr for f in config.FIELDS]
    base = attrs.index("TRAIL_NOTIFY_MIN_R")
    assert attrs[base + 1:base + 5] == ORDER

def test_ext_entries_options_and_typo_fallback_keep_23h_on(caplog):
    field = _field("EXT_ENTRIES")
    assert [value for value, _ in field.options] == ["on", "off"]
    assert config._cast(field, "OFF") == "off"
    with caplog.at_level(logging.WARNING):
        assert config._cast(field, "of") == "on"       # a typo never silently turns 23h off
    assert "EXT_ENTRIES" in caplog.text

def test_help_names_the_spec_rules():
    assert "issued after" in _field("EXT_ENTRIES").help
    assert "stops" in _field("EXT_ENTRIES").help.lower()
    assert "NBBO" in _field("EXT_PRINT_BAND_R").help
    assert "poll confirmation" in _field("EXT_QUOTE_MAX_AGE_S").help
    assert "brake" in _field("EXT_LOSS_STREAK").help and "admin" in _field("EXT_LOSS_STREAK").help

def test_env_example_lists_all_four():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    for line in ("EXT_ENTRIES=on", "EXT_PRINT_BAND_R=0.10", "EXT_QUOTE_MAX_AGE_S=60",
                 "EXT_LOSS_STREAK=4"):
        assert f"\n{line}\n" in text, line
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v267_keys.py`
Expected: FAIL with `StopIteration` from `_field` (no such Field).

- [ ] **Step 3: Add the Fields** directly after the `TRAIL_NOTIFY_MIN_R` Field in `swingbot/config.py`, under a comment `# v267 (spec 2026-12-04-v267-23h-plan-lifecycle-design): extended-hours resting orders.`:

```python
    Field("EXT_ENTRIES", "EXT_ENTRIES", "Plan Engine v2",
          "Extended-hours entries and targets (23h)", type="select", default="on",
          options=["on", "off"],
          help="on = new plans rest their entry limit and target through the 23-hour session "
               "(pre-market, after-hours, overnight) like the broker's GTC extended-hours orders. "
               "off = entries and targets fill in regular hours only. Stops rest 23h in both modes. "
               "A flip applies only to plans issued after it; resting plans keep the order line "
               "they were issued with. The loss-streak brake (EXT_LOSS_STREAK) can force off "
               "without editing this value. v267."),
    Field("EXT_PRINT_BAND_R", "EXT_PRINT_BAND_R", "Plan Engine v2",
          "Extended-hours print band (R)", type="float", default="0.10", min=0, max=1, step=0.01,
          help="Outside regular hours a print or minute bar counts for any leg only inside the "
               "current NBBO widened by max(1 tick, this many R). Rejects bad ticks a real "
               "resting order would never fill on. v267."),
    Field("EXT_QUOTE_MAX_AGE_S", "EXT_QUOTE_MAX_AGE_S", "Plan Engine v2",
          "Extended-hours quote max age (s)", type="number", default="60", min=5, max=600, step=1,
          help="A quote older than this does not vouch for an extended-hours print; the leg then "
               "needs poll confirmation (PREMARKET_STOP_CONFIRM_POLLS consecutive polls beyond "
               "the level). v267."),
    Field("EXT_LOSS_STREAK", "EXT_LOSS_STREAK", "Plan Engine v2",
          "Extended-hours loss-streak brake", type="number", default="4", min=1, max=20, step=1,
          help="This many consecutive stop-outs whose crossing print came outside regular hours "
               "set the extended-hours brake: new plans are issued with regular-hours entries "
               "only and a Discord notice is posted. The admin clears the brake on the Risk "
               "page; it never rewrites EXT_ENTRIES. A safety brake, not a reading of the "
               "pre-registration. v267."),
```

- [ ] **Step 4: Classify and register the mode.** Append `"EXT_ENTRIES", "EXT_PRINT_BAND_R", "EXT_QUOTE_MAX_AGE_S", "EXT_LOSS_STREAK",` to `_SEARCH_CLASSES["live_only"]` (after the `SHORT_GAP_SIZING ...` line). Add `"EXT_ENTRIES": ("on", "off"),` to `_MODE_VALUES` and `"EXT_ENTRIES": "on"` to `_MODE_FALLBACK` (comment: v267, a typo must keep 23h on, the partner's default).

- [ ] **Step 5: `.env.example`** — after `TRAIL_NOTIFY_MIN_R=0.25` insert:

```text
# v267: on = new plans rest entry limit and target 23h (stops always rest 23h);
# off = entries and targets in regular hours only. Applies to plans issued after a flip.
EXT_ENTRIES=on
# Outside regular hours a print counts only inside the NBBO widened by max(1 tick, this x R).
EXT_PRINT_BAND_R=0.10
# Quote age limit for that check; older or missing quote -> poll confirmation.
EXT_QUOTE_MAX_AGE_S=60
# Consecutive outside-regular stop-outs that set the extended-hours brake (admin clears it).
EXT_LOSS_STREAK=4
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/test_config_v267_keys.py`
Expected: all pass. Then `python scripts/dev/testrun.py file tests/infra/test_scan_params_coverage.py` (every Field classified): green.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v267_keys.py
git commit -m "feat(v267): EXT_ENTRIES, EXT_PRINT_BAND_R, EXT_QUOTE_MAX_AGE_S, EXT_LOSS_STREAK config keys"
```

# Phase 2: State

### Task V267-3: Plan fields, `activated_at` writer, table `plan_rth_cf` (Alembic `v267_001`)

**Model:** opus — a schema migration on the production database plus new stored plan fields whose shape every later part reads; a wrong default or a non-omitted None rewrites every plan document.

**Files:**
- Modify: `swingbot/core/planning/plan_types.py` (eight `TradePlanV2` fields after `limit_entry_f`; `_OMIT_WHEN_NONE`; `record_transition`)
- Modify: `swingbot/core/db/schema.py` (table `plan_rth_cf` after `market_regime_days`; its `PROMOTION_REASONS` entry)
- Create: `swingbot/core/db/migrations/versions/v267_001_plan_rth_cf.py`
- Create: `swingbot/core/db/repositories/plan_rth_cf.py`
- Create: `tests/db/test_v267_plan_rth_cf_schema.py`
- Create: `tests/db/test_plan_rth_cf_repository.py`
- Create: `tests/planning/test_v267_plan_fields.py`
- Modify: `tests/db/test_unknown_field_round_trip.py` (`NOT_REPOSITORY_BACKED` gains `plan_rth_cf`)
- Modify: `tests/backtesting/test_v212_flag_off_golden.py` (`_rows` leaves `activated_at` out of the key list: the golden predates the key, and replayed market plans now carry it)

**Interfaces:**
- Consumes: `schema.register`, `schema.standard_columns`, `Repository`, `codec.sanitise_non_finite`; v266 Alembic head `v266_001`.
- Produces (consumed by V267-10, V267-15, V267-17, V267-24..V267-26):
  - `TradePlanV2` fields, all default None, all in `_OMIT_WHEN_NONE`: `activated_at: str | None`, `ext_eligible: bool | None`, `fill_session: str | None`, `exit_session: str | None`, `net_r_total: float | None`, `exit_print_r: float | None`, `fill_print: dict | None`, `exit_print: dict | None`.
  - `record_transition(plan, PlanStatus.ACTIVE, at=X)` sets `plan.activated_at = X` when it is still None.
  - Table `plan_rth_cf`: `id BigInteger PK`, `plan_id Text NOT NULL UNIQUE`, `rth_cf_filled Boolean NOT NULL`, `rth_cf_outcome Text NOT NULL`, `rth_cf_net_r Float(53) NOT NULL`, `terminated_at TIMESTAMPTZ NOT NULL`, `replay_version Text NOT NULL`, `doc`, `updated_at`. No SSE channel.
  - `repositories.plan_rth_cf`: `COLUMNS` (the six named columns), `PlanRthCfRepository` with `write_once(row: dict, *, conn=None) -> bool`, `get(plan_id: str, *, conn=None) -> dict | None`, `rows(*, conn=None) -> list[dict]` (oldest `terminated_at` first), `plan_ids(*, conn=None) -> set[str]`; `upsert`/`insert` raise `TypeError`; `plan_rth_cf_repo() -> PlanRthCfRepository` (singleton). A row read back is `{<COLUMNS>, "doc": dict}`.

- [ ] **Step 1: Write the failing plan-field tests** — create `tests/planning/test_v267_plan_fields.py`:

```python
"""v267: the stored plan fields of the 23h lifecycle and the activated_at writer."""
import pytest

from swingbot.core.planning import plan_types
from swingbot.core.planning.plan_types import (PlanStatus, TradePlanV2, plan_from_dict,
                                               plan_to_dict, record_transition)

NEW = ("activated_at", "ext_eligible", "fill_session", "exit_session", "net_r_total",
       "exit_print_r", "fill_print", "exit_print")

def _plan(**kw):
    base = dict(plan_id="p1", ticker="AAPL", created_at="2026-12-07T15:00:00+00:00",
                source="strategy", strategy="Fibonacci", horizon_key="4w", direction="bullish",
                entry_type="limit", trigger_price=100.0, entry_price=None, expiry_bars=5,
                stop_loss=95.0, tp1=110.0, tp1_fraction=0.5, tp2=115.0,
                breakeven_trigger_fraction=0.5, trail_atr_mult=2.5, quality_score=0,
                quality_breakdown=[], badge="WEAK", badge_stats={},
                status=PlanStatus.PENDING, status_history=[])
    return TradePlanV2(**{**base, **kw})

def test_new_fields_default_to_none_and_are_omitted_while_none():
    plan = _plan()
    assert all(getattr(plan, name) is None for name in NEW)
    assert set(NEW) <= set(plan_types._OMIT_WHEN_NONE)
    assert not set(NEW) & set(plan_to_dict(plan))      # pre-v267 document shape unchanged

def test_set_fields_round_trip():
    values = dict(activated_at="2026-12-08T07:14:00+00:00", ext_eligible=True,
                  fill_session="overnight", exit_session="regular", net_r_total=1.234,
                  exit_print_r=-1.6, fill_print={"price": 99.98, "source": "bar", "sampled": False},
                  exit_print={"price": 94.1, "source": "poll", "quote_age_s": None, "sampled": True})
    doc = plan_to_dict(_plan(**values))
    assert {k: doc[k] for k in NEW} == values
    back = plan_from_dict(doc)
    assert {k: getattr(back, k) for k in NEW} == values

def test_a_pre_v267_document_loads_with_none():
    doc = plan_to_dict(_plan())
    assert all(getattr(plan_from_dict(doc), name) is None for name in NEW)

def test_first_active_stamps_activated_at_and_later_transitions_keep_it():
    plan = _plan()
    record_transition(plan, PlanStatus.ACTIVE, reason="limit_fill", at="2026-12-08T07:14:00+00:00")
    assert plan.activated_at == "2026-12-08T07:14:00+00:00"
    record_transition(plan, PlanStatus.PARTIAL, reason="tp1", at="2026-12-08T15:00:00+00:00")
    record_transition(plan, PlanStatus.CLOSED, reason="stop", at="2026-12-09T15:00:00+00:00")
    assert plan.activated_at == "2026-12-08T07:14:00+00:00"

@pytest.mark.parametrize("status,at", [(PlanStatus.CANCELLED, "2026-12-08T07:14:00+00:00"),
                                       (PlanStatus.ACTIVE, None)])
def test_cancel_or_an_unstamped_fill_leaves_activated_at_none(status, at):
    plan = _plan()
    record_transition(plan, status, reason="x", at=at)
    assert plan.activated_at is None

def test_a_stored_activated_at_is_never_overwritten():
    plan = _plan(activated_at="2026-12-08T07:14:00+00:00")
    record_transition(plan, PlanStatus.ACTIVE, reason="limit_fill", at="2026-12-08T09:30:00-05:00")
    assert plan.activated_at == "2026-12-08T07:14:00+00:00"
```

- [ ] **Step 2: Write the failing schema test** — create `tests/db/test_v267_plan_rth_cf_schema.py`, mirroring `tests/db/test_v239_market_regime_schema.py` (same imports and `REPO`):

```python
NAME = "plan_rth_cf"
PREVIOUS = "v266_001"   # = python -m alembic heads before this revision
PROMOTED = ("plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r", "terminated_at",
            "replay_version")

def test_registered_with_reasons_contract_and_no_sse():
    table = schema.METADATA.tables[NAME]
    assert schema.promoted_for(NAME) == PROMOTED
    assert set(schema.PROMOTION_REASONS[NAME]) == set(PROMOTED)
    assert all(len(reason) <= 100 for reason in schema.PROMOTION_REASONS[NAME].values())
    assert schema.contract_violations(table) == []
    assert NAME not in events.TABLE_CHANNELS

def test_columns_all_not_null_and_plan_id_unique():
    t = schema.plan_rth_cf
    assert [c.name for c in t.primary_key.columns] == ["id"]
    assert isinstance(t.c.id.type, sa.BigInteger)
    for name in PROMOTED:
        assert t.c[name].nullable is False, name
    assert t.c.plan_id.unique is True and isinstance(t.c.plan_id.type, sa.Text)
    assert isinstance(t.c.rth_cf_filled.type, sa.Boolean)
    assert isinstance(t.c.rth_cf_net_r.type, sa.Float) and t.c.rth_cf_net_r.type.precision == 53
    assert t.c.terminated_at.type.timezone is True
    assert list(t.indexes) == []

def test_v267_001_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    revision = scripts.get_revision("v267_001")
    assert revision.down_revision == PREVIOUS
    assert "plan_rth_cf" in revision.module.ROLLBACK_SAFE
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v267_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}

def test_downgrade_drops_the_table_and_upgrade_restores_it(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, PREVIOUS)
        remaining = set(sa.inspect(connection).get_table_names())
        assert NAME not in remaining and "market_regime_days" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert NAME in set(sa.inspect(connection).get_table_names())
```

- [ ] **Step 3: Write the failing repository test** — create `tests/db/test_plan_rth_cf_repository.py`:

```python
"""v267: PlanRthCfRepository -- one write-once counterfactual row per plan, never rewritten."""
import math
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.core.db.repositories import plan_rth_cf as cf

T0 = datetime(2026, 12, 9, 21, 30, tzinfo=timezone.utc)

def _row(plan_id="P-1", **over):
    base = dict(plan_id=plan_id, rth_cf_filled=True, rth_cf_outcome="stop", rth_cf_net_r=-1.07,
                terminated_at=T0, replay_version="exit_sim_v2@v267", doc={"exit_index": 3})
    return {**base, **over}

@pytest.fixture
def repo():
    return cf.PlanRthCfRepository()

def test_the_singleton_is_reused():
    assert cf.plan_rth_cf_repo() is cf.plan_rth_cf_repo()
    assert cf.COLUMNS == ("plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r",
                          "terminated_at", "replay_version")

def test_an_empty_table_reads_as_nothing(repo, db_conn):
    assert repo.get("P-1", conn=db_conn) is None
    assert repo.rows(conn=db_conn) == [] and repo.plan_ids(conn=db_conn) == set()

def test_a_row_round_trips(repo, db_conn):
    assert repo.write_once(_row(), conn=db_conn) is True
    got = repo.get("P-1", conn=db_conn)
    assert {k: got[k] for k in cf.COLUMNS} == {k: _row()[k] for k in cf.COLUMNS}
    assert got["doc"] == {"exit_index": 3}

def test_a_second_write_for_the_same_plan_is_refused_and_changes_nothing(repo, db_conn):
    assert repo.write_once(_row(), conn=db_conn) is True
    assert repo.write_once(_row(rth_cf_outcome="tp2", rth_cf_net_r=2.0), conn=db_conn) is False
    got = repo.get("P-1", conn=db_conn)
    assert (got["rth_cf_outcome"], got["rth_cf_net_r"]) == ("stop", -1.07)

def test_an_unfilled_arm_is_stored_as_zero_r(repo, db_conn):
    repo.write_once(_row("P-2", rth_cf_filled=False, rth_cf_outcome="expired", rth_cf_net_r=0.0),
                    conn=db_conn)
    got = repo.get("P-2", conn=db_conn)
    assert got["rth_cf_filled"] is False and got["rth_cf_net_r"] == 0.0

def test_rows_oldest_first_and_plan_ids(repo, db_conn):
    repo.write_once(_row("P-late", terminated_at=T0 + timedelta(days=1)), conn=db_conn)
    repo.write_once(_row("P-early"), conn=db_conn)
    assert [r["plan_id"] for r in repo.rows(conn=db_conn)] == ["P-early", "P-late"]
    assert repo.plan_ids(conn=db_conn) == {"P-early", "P-late"}

@pytest.mark.parametrize("over", [dict(plan_id=""), dict(rth_cf_filled="yes"),
                                  dict(rth_cf_outcome=""), dict(rth_cf_net_r=math.nan),
                                  dict(rth_cf_net_r=None), dict(terminated_at=datetime(2026, 12, 9)),
                                  dict(replay_version="")])
def test_an_incomplete_row_is_refused_before_any_write(repo, over):
    with pytest.raises(ValueError):
        repo.write_once(_row(**over))

def test_upsert_and_insert_are_refused(repo):
    with pytest.raises(TypeError):
        repo.upsert(_row())
    with pytest.raises(TypeError):
        repo.insert(_row())
```

- [ ] **Step 4: Run the three files to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_v267_plan_fields.py` (FAIL: `TypeError: unexpected keyword argument 'activated_at'`), `python scripts/dev/testrun.py file tests/db/test_v267_plan_rth_cf_schema.py` (FAIL: `KeyError: 'plan_rth_cf'`), `python scripts/dev/testrun.py file tests/db/test_plan_rth_cf_repository.py` (collection error, no module). Run `/replicate-prod-db` first (DB tests).

- [ ] **Step 5: Plan fields.** In `plan_types.py` append after `limit_entry_f`, under one comment block (v267, `planning/plan_manager.py` and `analytics`: `activated_at` = `at` of the first ACTIVE, written by `record_transition`, the only reader so far is `recycle_candidates`; `ext_eligible` stamped once at issue, never rewritten (Handoff 2); `fill_session`/`exit_session` = the v266 phase at fill/exit, stored so a later boundary change never rewrites history; `net_r_total` all legs net of frictions over planned risk; `exit_print_r` R of the accepted exit print; `fill_print`/`exit_print` = the accepted print `{price, at, source, quote_age_s, sampled}`; all omitted while None) the eight fields in the order of the Interfaces block, each `= None`. Append the eight names to `_OMIT_WHEN_NONE` and add `v267` to its comment. In `record_transition`, after `plan.status = new_status`:

```python
    if new_status == PlanStatus.ACTIVE and plan.activated_at is None:
        plan.activated_at = at   # v267: the first fill time; a stored value is never rewritten
```

- [ ] **Step 6: Schema and migration.** In `schema.py`, after `market_regime_days`, a comment (v267: the RTH counterfactual arm, one write-once row per plan, written by `repositories/plan_rth_cf.write_once` once the replay walk terminates; never updated; no SSE) and:

```python
plan_rth_cf = register(sa.Table("plan_rth_cf", METADATA,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("plan_id", sa.Text, nullable=False, unique=True),
    sa.Column("rth_cf_filled", sa.Boolean, nullable=False),
    sa.Column("rth_cf_outcome", sa.Text, nullable=False),
    sa.Column("rth_cf_net_r", sa.Float(53), nullable=False),
    sa.Column("terminated_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("replay_version", sa.Text, nullable=False),
    *standard_columns()),
    ("plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r", "terminated_at",
     "replay_version"))
```

`PROMOTION_REASONS["plan_rth_cf"]` (each ≤ 100 chars): `plan_id` "NOT NULL UNIQUE plan key; write-once ON CONFLICT target and the pairing join", `rth_cf_filled` "NOT NULL whether the RTH arm filled; an unfilled arm scores 0R in the pairing", `rth_cf_outcome` "NOT NULL replay outcome (stop/tp2/time/expired...); the Insights table", `rth_cf_net_r` "NOT NULL net R of the RTH arm; the paired difference and the decisive CI", `terminated_at` "NOT NULL when the walk ended; pair order and the week clusters", `replay_version` "NOT NULL replay code version; a later model change never mixes with old pairs".

Migration `v267_001_plan_rth_cf.py`, in the style of `v239_001_market_regime.py`: docstring (additive; rollback is the downgrade; leaving the table after a code rollback is safe; an image-only rollback runs `alembic downgrade v266_001` from this image first), `revision = "v267_001"`, `down_revision = "v266_001"`, `branch_labels = None`, `depends_on = None`, `ROLLBACK_SAFE = "Older code does not read or write plan_rth_cf."`; `upgrade()` creates the same columns with `op.create_table` (`sa.Column("plan_id", sa.Text, nullable=False, unique=True)`, the doc/updated_at pair via a local `_standard()`); `downgrade()` drops it.

- [ ] **Step 7: Repository** `swingbot/core/db/repositories/plan_rth_cf.py`, modelled on `repositories/market_regime.py` (module docstring names the writer — the V267-25 refresher step through `write_once` — and the readers V267-26/V267-27):
  - `COLUMNS` as in the test. `_values(row) -> dict` raises `ValueError` unless `plan_id`, `rth_cf_outcome`, `replay_version` are non-empty `str`, `rth_cf_filled` is a `bool`, `rth_cf_net_r` is a finite number (`math.isfinite(float(...))`, None refused), `terminated_at` is a tz-aware `datetime` or ISO string that parses tz-aware; returns the six columns plus `doc=sanitise_non_finite(dict(row.get("doc") or {}))`, `updated_at=sa.func.clock_timestamp()`.
  - `_read(row) -> dict` = `{name: mapping[name] for name in COLUMNS}` plus `"doc": dict(mapping["doc"] or {})`.
  - `class PlanRthCfRepository(Repository)`: `__init__` → `super().__init__(plan_rth_cf, key="plan_id")`; `write_once` = `pg_insert(...).values(**_values(row)).on_conflict_do_nothing(index_elements=[plan_rth_cf.c.plan_id]).returning(plan_rth_cf.c.id)` inside `self._tx(conn)`, True when an id came back; `get` selects by `plan_id` and returns `_read` or None; `rows` orders by `terminated_at, plan_id`; `plan_ids` selects the column into a set; `upsert`/`insert` raise `TypeError("plan_rth_cf is write-once: use write_once")`.
  - `_repo` singleton and `plan_rth_cf_repo()`.

- [ ] **Step 8: Keep the guards green.** In `tests/db/test_unknown_field_round_trip.py` add to `NOT_REPOSITORY_BACKED`: `"plan_rth_cf": "write-once (write_once only, ON CONFLICT DO NOTHING; upsert/insert refused); its round trip is tests/db/test_plan_rth_cf_repository.py",`. In `tests/backtesting/test_v212_flag_off_golden.py::_rows` replace `sorted(plan_to_dict(plan))` with `sorted(k for k in plan_to_dict(plan) if k != "activated_at")` and a comment (v267 key, written by `record_transition` on market plans; the golden predates it). Do not regenerate the golden.

- [ ] **Step 9: Run the tests to verify they pass**

Run, each green: `python scripts/dev/testrun.py file tests/planning/test_v267_plan_fields.py`, `... file tests/db/test_v267_plan_rth_cf_schema.py`, `... file tests/db/test_plan_rth_cf_repository.py`, `... file tests/db/test_migrations.py`, `... file tests/db/test_schema_contract.py`, `... file tests/db/test_unknown_field_round_trip.py`, `... file tests/backtesting/test_v212_flag_off_golden.py`, `... file tests/planning/test_plan_serialization.py`, `... file tests/planning/test_plan_engine_model.py`.

- [ ] **Step 10: Commit**

```bash
git add swingbot/core/planning/plan_types.py swingbot/core/db/schema.py swingbot/core/db/migrations/versions/v267_001_plan_rth_cf.py swingbot/core/db/repositories/plan_rth_cf.py tests/planning/test_v267_plan_fields.py tests/db/test_v267_plan_rth_cf_schema.py tests/db/test_plan_rth_cf_repository.py tests/db/test_unknown_field_round_trip.py tests/backtesting/test_v212_flag_off_golden.py
git commit -m "feat(v267): 23h plan fields, activated_at writer and the plan_rth_cf table (v267_001)"
```

### Task V267-4: Extended-hours brake state on the kill-switch table

**Model:** sonnet — a small DB-backed state module on an existing repository, with a read-modify-write under a row lock and a fail-closed read; no migration.

**Files:**
- Create: `swingbot/core/edge/ext_brake.py`
- Create: `tests/edge/test_ext_brake.py` (suite of `tests/edge/`, existing directory)
- Modify: `scripts/db/export_json.py` (`_shape_killswitch` picks the `global` row, never the brake row)

**Interfaces:**
- Consumes: `config.EXT_ENTRIES`, `config.EXT_LOSS_STREAK` (V267-2); `killswitch_repo()` (`swingbot/core/db/repositories/killswitch.py`: a generic `Repository` keyed by `key`, promoted `key`, `engaged`, `engaged_at`; everything else lives in `doc`); `get_for_update`, `upsert`; `swingbot.core.db.engine.transaction`; `swingbot.core.infra.swallowed.swallowed`.
- Produces (consumed by V267-16, V267-17, V267-19):
  - `ext_brake.BRAKE_KEY = "ext_brake"` — a second row of the existing `killswitch` table (Handoff 2), beside `key = "global"`.
  - `brake_state() -> dict` — `{"on": bool, "reason": str | None, "at": str | None, "streak": int}`; no row → `{"on": False, "reason": None, "at": None, "streak": 0}`. `at` is an ISO string (the last trip or clear). Raises on a DB failure (callers decide).
  - `record_exit(*, outside_regular_stop: bool) -> dict` — the state after the exit plus `"tripped": bool`, True only on the off→on transition. `True` adds one to the streak; `False` (any other exit) resets it to 0. The brake trips when the streak reaches `config.EXT_LOSS_STREAK` while off; reason `"<n> consecutive outside-regular stop-outs"`. A brake already on stays on (streak keeps counting, `tripped` False). An exit that changes nothing writes nothing.
  - `clear_brake() -> dict` — off, reason None, streak 0, `at` = now; returns `brake_state()`.
  - `ext_entries_effective() -> bool` — `config.EXT_ENTRIES == "on"` and the brake off; False (logged through `swallowed`) when the brake cannot be read. Reads no DB when `EXT_ENTRIES` is `"off"`.

- [ ] **Step 1: Write the failing tests** — create `tests/edge/test_ext_brake.py`:

```python
"""v267: the extended-hours brake -- a DB flag beside the kill switch, never a .env write."""
import pytest

from scripts.db import export_json
from swingbot import config
from swingbot.core.edge import ext_brake, throttle

@pytest.fixture
def db_ready(monkeypatch, db_committed, db_engine):
    monkeypatch.setattr(config, "DATABASE_URL", db_engine.url.render_as_string(hide_password=False))
    monkeypatch.setattr(config, "EXT_LOSS_STREAK", 4)
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")
    from swingbot.core.db.engine import reset_engine
    reset_engine()

def _stops(n):
    return [ext_brake.record_exit(outside_regular_stop=True) for _ in range(n)]

def test_default_state_is_off_with_no_streak(db_ready):
    assert ext_brake.brake_state() == {"on": False, "reason": None, "at": None, "streak": 0}
    assert ext_brake.BRAKE_KEY == "ext_brake"

def test_the_fourth_consecutive_outside_regular_stop_trips_once(db_ready):
    states = _stops(4)
    assert [s["streak"] for s in states] == [1, 2, 3, 4]
    assert [s["tripped"] for s in states] == [False, False, False, True]
    assert states[-1]["on"] is True
    assert states[-1]["reason"] == "4 consecutive outside-regular stop-outs"
    assert states[-1]["at"] is not None
    fifth = ext_brake.record_exit(outside_regular_stop=True)
    assert fifth["on"] is True and fifth["tripped"] is False and fifth["streak"] == 5
    assert fifth["reason"] == states[-1]["reason"]

def test_any_other_exit_resets_the_streak(db_ready):
    _stops(3)
    after = ext_brake.record_exit(outside_regular_stop=False)
    assert after["streak"] == 0 and after["on"] is False and after["tripped"] is False
    assert [s["tripped"] for s in _stops(3)] == [False, False, False]

def test_a_threshold_of_one_trips_on_the_first_stop(db_ready, monkeypatch):
    monkeypatch.setattr(config, "EXT_LOSS_STREAK", 1)
    assert ext_brake.record_exit(outside_regular_stop=True)["tripped"] is True

def test_an_exit_that_changes_nothing_writes_nothing(db_ready, monkeypatch):
    writes = []
    repo = ext_brake.killswitch_repo()
    monkeypatch.setattr(repo, "upsert", lambda *a, **k: writes.append(a))
    state = ext_brake.record_exit(outside_regular_stop=False)
    assert writes == [] and state == {"on": False, "reason": None, "at": None, "streak": 0,
                                      "tripped": False}

def test_clear_turns_it_off_and_resets_the_streak(db_ready):
    _stops(4)
    cleared = ext_brake.clear_brake()
    assert cleared["on"] is False and cleared["streak"] == 0 and cleared["reason"] is None
    assert cleared["at"] is not None
    assert ext_brake.ext_entries_effective() is True

def test_the_brake_and_the_kill_switch_are_separate_rows(db_ready):
    _stops(4)
    assert throttle.kill_state()["on"] is False
    throttle.set_kill(True, reason="drawdown")
    throttle.set_kill(False, reason="manual")
    assert ext_brake.brake_state()["on"] is True

def test_effective_entries_need_the_switch_on_and_the_brake_off(db_ready, monkeypatch):
    assert ext_brake.ext_entries_effective() is True
    _stops(4)
    assert ext_brake.ext_entries_effective() is False
    ext_brake.clear_brake()
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    assert ext_brake.ext_entries_effective() is False

def test_off_mode_reads_no_brake(monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    monkeypatch.setattr(ext_brake, "brake_state", lambda: pytest.fail("read the brake"))
    assert ext_brake.ext_entries_effective() is False

def test_an_unreadable_brake_fails_closed(monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")
    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "brake_state", boom)
    assert ext_brake.ext_entries_effective() is False

def test_the_json_export_keeps_the_global_row_whatever_the_order():
    rows = [{"key": "ext_brake", "on": True, "reason": "4 consecutive outside-regular stop-outs"},
            {"key": "global", "on": False, "reason": None}]
    for ordered in (rows, rows[::-1]):
        assert export_json._shape_killswitch(ordered) == {"on": False, "reason": None}
    assert export_json._shape_killswitch([rows[0]]) == {}
```

- [ ] **Step 2: Run them to verify they fail**

Run: `/replicate-prod-db` first (DB tests), then `python scripts/dev/testrun.py file tests/edge/test_ext_brake.py`
Expected: collection error `ImportError: cannot import name 'ext_brake'`.

- [ ] **Step 3: Implement `swingbot/core/edge/ext_brake.py`.** Module docstring: v267 spec § 3 loss brake and Handoff 2 — the bot never rewrites `.env`; the brake is the `killswitch` row `ext_brake`; effective extended-hours entries = `EXT_ENTRIES == "on"` and brake off; a flip applies to plans issued afterwards (`ext_eligible` is stamped at issue); the Discord notice is posted by the caller on `tripped` (V267-16); the admin clears it (V267-19). Imports `killswitch_repo` at module level (the test patches `ext_brake.killswitch_repo()`'s instance). Shape:

```python
BRAKE_KEY = "ext_brake"
_OFF = {"on": False, "reason": None, "at": None, "streak": 0}

def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value

def _state(row) -> dict:
    if row is None:
        return dict(_OFF)
    return {"on": bool(row.get("engaged")), "reason": row.get("reason"),
            "at": _iso(row.get("engaged_at")), "streak": int(row.get("streak") or 0)}

def _write(repo, conn, *, on, reason, at, streak):
    repo.upsert({"key": BRAKE_KEY, "engaged": on, "engaged_at": at, "reason": reason,
                 "streak": streak}, conn=conn)
```

  - `brake_state()` → `_state(killswitch_repo().get(BRAKE_KEY))`.
  - `record_exit(*, outside_regular_stop)` — inside `with transaction() as conn:` read `repo.get_for_update(BRAKE_KEY, conn=conn)`, compute `streak = prior["streak"] + 1 if outside_regular_stop else 0` and `tripped = outside_regular_stop and not prior["on"] and streak >= int(config.EXT_LOSS_STREAK)`; when `streak == prior["streak"] and not tripped` return `{**prior, "tripped": False}` without a write; otherwise `_write` with `on = prior["on"] or tripped`, the new reason/now (UTC ISO) on a trip, else the prior reason/at; `log.warning("extended-hours brake set: %s", reason)` on a trip; return `{**_state(written row), "tripped": tripped}` (re-read with `repo.get(BRAKE_KEY, conn=conn)`). Keep each function under complexity 15.
  - `clear_brake()` — `_write(on=False, reason=None, at=<now UTC ISO>, streak=0)` in a transaction, `log.info("extended-hours brake cleared")`, return `brake_state()`.
  - `ext_entries_effective()` — `if config.EXT_ENTRIES != "on": return False`; `try: return not brake_state()["on"]` / `except Exception as exc: swallowed(log, "edge.ext_brake.read", exc, "extended-hours brake unreadable; entries regular-hours only"); return False`.

- [ ] **Step 4: Fix the export shape** in `scripts/db/export_json.py`:

```python
def _shape_killswitch(rows: list[dict]) -> Any:
    # v267: the table also holds the extended-hours brake row ("ext_brake"); the
    # killswitch.json file is the global switch only.
    row = next((r for r in rows if r.get("key") == "global"), None)
    return _without(row, "key") if row else {}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/edge/test_ext_brake.py` — all pass. Then `python scripts/dev/testrun.py file tests/edge/test_killswitch_db.py` and `python scripts/dev/testrun.py file tests/db/test_export_json_part3.py`: green.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/edge/ext_brake.py tests/edge/test_ext_brake.py scripts/db/export_json.py
git commit -m "feat(v267): extended-hours brake state on the kill-switch table"
```

