# v280 — Feature-switch cleanup — Part 3: posting, stream, tape, fetch and admin parity

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the parity net around what leaves or enters the process. V280-12 freezes what the scheduled scan
and the admin's scan post, where and in which order. V280-12b freezes what a stream print sets off and what the tape
serves. V280-13 freezes the frames, prices and provider asks of the fetch path. V280-14 freezes 27 admin bodies with
production's switch values. Only test files are created; no line under `swingbot/` changes.

Order: V280-12 → V280-12b (it reuses V280-12's fake bot). V280-12 needs V280-9 merged. V280-13 and V280-14 need only
V280-7. The three chains share no file.

Rules for every task here:

- **Record once, then run unedited.** Every golden is written by its own test with `V280_PARITY_RECORD=1` while all the
  switches it guards still exist. `parity.write_golden` refuses to overwrite a file. After that a red test means the
  code is fixed, never the golden. Index § Handoff call 7 is the only way to record one again; call 8 (the older admin
  goldens are never regenerated) is untouched by this part.
- **Outcomes, not mechanics.** The tests compare posts, books, frames, bodies and which symbol was asked of which
  provider. They never compare worker names, batch sizes, statement counts or file times, because v281 changes those.
- **Database.** V280-12, V280-12b and V280-14 use `tests/conftest.py`'s test database in the shared `swing-db`
  container. Run `/replicate-prod-db` once per session before the first run, run these files one at a time per
  checkout, and never create another container. Never print a database URL. V280-13 opens no database and fails if the
  fetch path tries to.
- **A coverage assertion that fails on the first run** means a merge since 2026-12-29 (v281 above all) changed an
  outcome. Confirm that the merge meant it, then correct the expectation before anything is recorded.

# Phase 6 — Posting, stream and tape parity

### Task V280-12: Posting parity: the scheduled tick and the admin's scan

**Model:** opus — the net under `ALERT_EARLY_POST`; a hole in it lets an alert go missing, move channel or post twice.

**Files:**
- Create: `tests/scanning/test_posting_parity.py`
- Create: `tests/scanning/golden/posting_parity.json` (recorded, about 52 KB)

**Interfaces:**
- Consumes (V280-9): `tests.scanning.parity_scan` — `arm(monkeypatch, tmp, *, quotes, plan_failure, **over) -> (dropped,
  network calls)`, and its helpers `_plain`, `_named_ids`, `_render_job`, `_lane_chart`. Consumes (V280-7):
  `tests.parity.assert_golden`, `write_golden`.
- Produces: `test_posting_parity.Bot` (`posts`, `phase`, `get_channel(id)`; each post is a dict with `channel`, `phase`,
  `content`, `embed`, `files`, `silent`, `buttons`), used by V280-12b. V280-17 adds the `real_requote` marker to this
  file; V280-28, V280-31 and V280-32 run it unedited.

Both paths are the production code from the top: `loops._scan_and_send` for the scheduled tick, and
`loops._run_scan_posting_partial` + `alerts.send_then_short` for the admin's scan. The outbox, its delivery, the
cooldown, the routing and the SHORT lane are real. Only two things differ from production, both to make the order
repeatable: one analysis worker, and a waker that waits until its drain has posted. The heat cap is set so that three
setups post early and a fourth is held for the end pass.

- [ ] **Step 1: Write the test**

Create `tests/scanning/test_posting_parity.py`:

```python
"""v280 V280-12: what the scheduled scan posts, where and in what order, both ways.

`early` is the scheduled tick (`loops._scan_and_send`): setups post through the outbox while
the scan still analyses, the held ones follow in the end pass, then the SHORT lane. `end_of_scan`
is the admin's scan, which has no waker and posts when the scan is done. Real: the scan of
tests/scanning/parity_scan.py, the outbox, its delivery, the cooldown and the routing. Faked:
Discord's channels.

A failing golden means the code is fixed, never the golden."""
from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

import pytest

from swingbot.commands.scanning import alert_delivery, alerts, lifecycle_delivery, loops
from swingbot.core.db import side_engine
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.plan_types import plan_to_dict
from swingbot.core.scanning import chart_worker, scan_run, short_run, telemetry
from swingbot.core.tracking.performance import TradeLog
from tests import parity
from tests.scanning import parity_scan

GOLDEN = Path(__file__).with_name("golden") / "posting_parity.json"
#: The switches the golden stands guard for: it can only be recorded while all exist.
GUARDS = ("ALERT_EARLY_POST", "PLAN_ENGINE_V2", "PLAN_REBUILD_ENABLED", "ANALYSIS_CACHE")
CHANNELS = {"DISCORD_CHANNEL_TRADES_ID": "42", "DISCORD_CHANNEL_TRADES_SIMPLE_ID": "43",
            "DISCORD_CHANNEL_OPS_ID": "44", "DISCORD_CHANNEL_FIREHOSE_ID": "45"}
#: One analysis worker: setups reach the early poster in watchlist order, not by thread timing.
#: Three setups fit under the early reserve (60 % of the cap); the fourth waits for the end pass.
OVER = {**CHANNELS, "DISCORD_CHANNEL_NOTIFY_ID": "", "SCAN_WORKERS": 1,
        "PORTFOLIO_HEAT_CAP_PCT": 2.6, "HEAT_EARLY_RESERVE_PCT": 40.0}
#: The two blocks of the scan's telemetry row that a removal could move.
STATS = ("rebuild", "early_post")


class Channel:
    def __init__(self, bot, channel_id: int):
        self.bot, self.id, self.name = bot, channel_id, f"channel-{channel_id}"
        self.mention, self.guild = f"<#{channel_id}>", None

    async def send(self, content=None, **kwargs):
        embed = kwargs.get("embed")
        files = [f.filename for f in [kwargs.get("file"), *(kwargs.get("files") or [])] if f]
        self.bot.posts.append({
            "channel": self.id, "phase": self.bot.phase, "content": content,
            "embed": embed.to_dict() if embed else None, "files": files,
            "silent": bool(kwargs.get("silent")), "buttons": _buttons(kwargs.get("view"))})
        return type("Message", (), {"id": len(self.bot.posts), "channel": self})()


def _buttons(view) -> list:
    """[label, custom id or address] per button; a dynamic item wraps its button in `item`."""
    buttons = [getattr(item, "item", item) for item in getattr(view, "children", [])]
    return [[button.label, button.url or button.custom_id] for button in buttons]


class Bot:
    """`phase` is "scan" while the scan runs, "end" once it returned."""

    def __init__(self):
        self.posts, self.phase, self.channels = [], "scan", {}

    def get_channel(self, channel_id):
        return self.channels.setdefault(int(channel_id), Channel(self, int(channel_id)))


def _draining_waker(bot, loop):
    """The real waker returns at once and its drain may land after the end pass. This one waits
    for the drain, so an early post is on the channel before the scan takes the next setup."""
    def wake():
        asyncio.run_coroutine_threadsafe(
            lifecycle_delivery.deliver_lifecycle_tick(bot), loop).result(timeout=60)
    return wake


def _charts_as_files(mp, tmp) -> None:
    """parity_scan's stand-in charts name their levels; a post attaches a file of that name."""
    def stored(label: str) -> str:
        path = Path(tmp) / f"{label}.png"
        path.write_bytes(b"chart")
        return str(path)

    render, draw = parity_scan._render_job, parity_scan._lane_chart

    def render_job(job):
        outcome = render(job)
        return type(outcome)(stored(outcome.chart_path), job.chart_filename, outcome.stages)
    mp.setattr(chart_worker, "render", render_job)
    mp.setattr(short_run, "generate_trade_chart", lambda *a, **k: stored(draw(*a, **k)))


def _phases(mp, bot) -> None:
    real = loops.scan_engine.run_scan

    async def run_scan(*args, **kwargs):
        try:
            return await real(*args, **kwargs)
        finally:
            bot.phase = "end"
    mp.setattr(loops.scan_engine, "run_scan", run_scan)


def _payload(bot, progress, stats: list, dropped: list) -> dict:
    plans = [plan_to_dict(plan) for plan in PlanStore().all()]
    trades = TradeLog().get_trades(status=None, limit=None)
    scan = next(row for row in stats if "rebuild" in row)
    payload = parity_scan._plain({
        "posts": bot.posts,
        "booked": sorted(plan["ticker"] for plan in plans),
        "stats": {key: scan.get(key) for key in STATS},
        "progress": {"early": len(progress.early_alerts), "held": progress.held,
                     "posted_before_kill": progress.posted_before_kill},
        "dropped": dropped,
    })
    return parity_scan._named_ids(payload, plans, trades)


async def _scheduled(channel, bot, progress) -> None:
    await loops._scan_and_send(channel, progress)


async def _from_the_admin(channel, bot, progress) -> None:
    alerts_ = await loops._run_scan_posting_partial(
        channel, require_confirmation=False, bot=bot, progress=progress)
    await alerts.send_then_short(channel, alerts_, bot=bot, require_confirmation=False,
                                 route_by_confidence=True)


def _run(monkeypatch, post, **over) -> dict:
    with monkeypatch.context() as mp, tempfile.TemporaryDirectory() as tmp:
        dropped, network = parity_scan.arm(mp, tmp, **{**OVER, **over})
        bot, progress, stats = Bot(), scan_run.ScanProgress(), []
        mp.setattr(loops, "bot", bot)
        mp.setattr(alerts, "bot", bot)
        mp.setattr(alert_delivery, "waker", _draining_waker)
        mp.setattr(telemetry, "log_scan_telemetry", lambda row, path=None: stats.append(row))
        _charts_as_files(mp, tmp)
        _phases(mp, bot)
        try:
            asyncio.run(post(bot.get_channel(42), bot, progress))
            payload = _payload(bot, progress, stats, dropped)
        finally:
            side_engine.reset()
    assert not network, f"the posting run reached the network: {network}"
    return payload

_SEEN: dict = {}


def _both(monkeypatch) -> dict:
    """Both paths, scanned once per process. The admin's scan runs without a firehose channel,
    so its full alerts land in the alerts channel."""
    if not _SEEN:
        _SEEN["early"] = _run(monkeypatch, _scheduled)
        _SEEN["end_of_scan"] = _run(monkeypatch, _from_the_admin, DISCORD_CHANNEL_FIREHOSE_ID="")
    return _SEEN


def _order(payload: dict) -> list:
    return [(post["phase"], post["channel"], post["embed"]["title"].split()[3])
            for post in payload["posts"]]


def test_the_two_scans_cover_both_ways_to_post(monkeypatch):
    """The golden is worth nothing if no alert goes out early: name what must be in it."""
    both = _both(monkeypatch)
    order = _order(both["early"])
    assert order[:2] == [("scan", 43, "PLONG"), ("scan", 45, "PLONG")]      # simple first, then full
    assert {phase for phase, _, _ in order} == {"scan", "end"}
    assert ("end", 45, "PLANA") == order[-1]                                 # the SHORT lane comes last
    assert both["early"]["stats"]["early_post"]["held"] >= 1
    assert {(phase, channel) for phase, channel, _ in _order(both["end_of_scan"])} == {
        ("end", 43), ("end", 42)}
    assert both["end_of_scan"]["stats"]["early_post"] is None
    assert both["early"]["booked"] == both["end_of_scan"]["booked"]


@pytest.mark.invariant
def test_the_posts_match_their_golden(monkeypatch):
    payload = _both(monkeypatch)
    if os.environ.get("V280_PARITY_RECORD"):
        parity.write_golden(GOLDEN, payload, guards=GUARDS)
    parity.assert_golden(GOLDEN, payload)
```

- [ ] **Step 2: Run it; only the golden may be missing**

```bash
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
```

Expected: `1 failed, 1 passed`. The failure is `no golden at ...posting_parity.json: record it before the first
removal`. If `test_the_two_scans_cover_both_ways_to_post` fails, stop: the scan no longer posts early, or the held setup
is gone, and a golden of that would prove nothing.

- [ ] **Step 3: Record once, then run against the file**

```bash
V280_PARITY_RECORD=1 python -m pytest -q -n 0 tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
```

Expected: `2 passed`, then `0 failed` (about 20 s each).

- [ ] **Step 4: Prove that it bites**

Add `"ALERT_EARLY_POST": "off",` to `OVER` and run the file: both tests must fail. Replace it with
`"PLAN_REBUILD_ENABLED": False,` and run again: both must fail. Remove the line and run once more: `0 failed`.

- [ ] **Step 5: Read the golden before trusting it**

```bash
git grep --no-index -nE "https?://|postgres|password|token" -- tests/scanning/golden/posting_parity.json
git grep --no-index -n "$(date +%Y-%m-%d)" -- tests/scanning/golden/posting_parity.json
```

Expected: no line from either. A hit in the second is a wall-clock value that would fail tomorrow: freeze its source,
delete the uncommitted golden and record again. This is the last moment that is allowed.

- [ ] **Step 6: Commit**

```bash
python scripts/dev/testrun.py file tests/dev/test_suites.py
git add tests/scanning/test_posting_parity.py tests/scanning/golden/posting_parity.json
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): freeze what the scheduled and the admin scan post, and in what order (V280-12)"
```

### Task V280-12b: Stream and tape parity

**Model:** opus — it decides whether the stream still wakes the monitors after `STREAM_MONITOR` is gone.

**Files:**
- Create: `tests/commands/test_stream_tape_parity.py`
- Create: `tests/commands/golden/stream_tape_parity.json` (recorded, about 28 KB)

**Interfaces:**
- Consumes: `tests.scanning.test_posting_parity.Bot` (V280-12); `tests.scanning.parity_scan` — `NOW`, `ACCOUNT`,
  `freeze_clock`, `isolate_data_dir`, `clean_test_database`, `forbid_network`, `_plain`, `_named_ids` (V280-9);
  `tests.parity` (V280-7); `tests/planning/test_plan_engine_model.py::_plan`; the fixtures `admin_app`, `client`, `auth`
  and `_clear_login_limiter` of `tests/admin/conftest.py`.
- Produces: nothing for later tasks. V280-22, V280-27 and V280-31 run the file unedited.

The stream half drives the real loop body and the real `StreamWatcher` over a scripted socket: one second hands the
levels over, the connection delivers its prints, the next second wakes the pass. The role gate is read twice in
production (`stream_monitor._active` and `stream_watch._enabled_from_config`), so the same run in the `admin` role must
subscribe to nothing and close nothing. The tape half runs the order production sees: a page asks, the bot's minute tick
fetches, the page is served from the store. `_pin_admin_refresher_off` is deliberately not imported.

- [ ] **Step 1: Write the test**

Create `tests/commands/test_stream_tape_parity.py`:

```python
"""v280 V280-12b: what a stream print sets off in the bot, and what the tape serves.

Stream: one connection of the real watcher over a scripted socket. A print through a stop
wakes one monitor pass; the book, the posts and the subscription are compared.
Tape: the admin asks, the bot's minute tick fetches, the admin serves the stored rows.

A failing golden means the code is fixed, never the golden."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import uuid
from pathlib import Path

import pandas as pd
import pytest

from swingbot import config
from swingbot.admin.api_v1 import watchlist
from swingbot.commands.scanning import loops, presence, stream_monitor
from swingbot.core.db import side_engine
from swingbot.core.db.repositories.account import AccountRepository
from swingbot.core.marketdata import data, stream_watch, yf_safe
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import plan_manager, stream_levels
from swingbot.core.planning.plan_engine import PlanStatus, record_transition
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.plan_types import plan_to_dict
from swingbot.core.tracking.performance import TradeLog
from tests import parity
from tests.admin.conftest import _clear_login_limiter, admin_app, auth, client  # noqa: F401
from tests.planning.test_plan_engine_model import _plan
from tests.scanning import parity_scan
from tests.scanning.test_posting_parity import Bot

GOLDEN = Path(__file__).with_name("golden") / "stream_tape_parity.json"
GUARDS = ("STREAM_MONITOR", "TAPE_SHARED_ENABLED", "MARKETDATA_LAYER", "ADMIN_REFRESHER")
CHANNELS = {"DISCORD_CHANNEL_TRADES_ID": "42", "DISCORD_CHANNEL_TRADES_SIMPLE_ID": "43",
            "DISCORD_CHANNEL_OPS_ID": "44", "DISCORD_CHANNEL_TRADES_HISTORY_ID": "46",
            "DISCORD_CHANNEL_FIREHOSE_ID": "", "DISCORD_CHANNEL_NOTIFY_ID": "", "ADMIN_PUBLIC_URL": ""}
WALL = parity_scan.NOW.timestamp()


def _isolated(mp, tmp, **over) -> list:
    """parity_scan's rules: production's values, an empty test database, its clock, no network."""
    parity.pin_production(mp, **{**CHANNELS, **over})
    parity_scan.isolate_data_dir(mp, tmp)
    parity_scan.clean_test_database(mp)
    parity_scan.freeze_clock(mp, parity_scan.NOW)
    AccountRepository().save(dict(parity_scan.ACCOUNT))
    return parity_scan.forbid_network(mp)


# --- the stream ------------------------------------------------------------------------

#: ticker -> (direction, active, price now). LSTOP and SSTOP are through their stops, LRUN and
#: SRUN hold, LREST waits for its entry. Entry 100, stop 98.5 / 101.5, TP1 103 / 97.
BOOK = {"LSTOP": ("bullish", True, 98.2), "SSTOP": ("bearish", True, 101.8),
        "LRUN": ("bullish", True, 100.6), "SRUN": ("bearish", True, 99.4),
        "LREST": ("bullish", False, 99.4)}
#: A trade without a plan: the woken pass checks it itself, on the fresh quote.
NO_PLAN = ("LOLD", 98.0)
CREATED = "2026-10-06T20:05:00+00:00"


def _seed_book() -> None:
    store, log = PlanStore(), TradeLog()
    for ticker, (direction, active, _price) in BOOK.items():
        sign = 1 if direction == "bullish" else -1
        plan = _plan(plan_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, ticker)), ticker=ticker, direction=direction,
                     created_at=CREATED, entry_type="market" if active else "stop_entry",
                     trigger_price=100.0, stop_loss=100 - 1.5 * sign, tp1=100 + 3.0 * sign,
                     tp2=100 + 6.0 * sign, expiry_bars=5)
        if active:
            plan.entry_price, plan.activated_at = 100.0, CREATED
            record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at=CREATED)
        store.add(plan)
        _log_trade(log, plan.ticker, direction, plan.stop_loss, plan.tp1, plan_id=plan.plan_id)
    _log_trade(log, NO_PLAN[0], "bullish", 98.5, 103.0)


def _log_trade(log, ticker, direction, stop, target, **extra) -> None:
    log.log_trade(ticker=ticker, strategy="S/R Confluence", horizon_key="4w", direction=direction,
                  confidence_level=3, confidence_label="Medium", entry=100.0, stop_loss=stop,
                  take_profit=target, **extra)


def _quotes(tickers) -> dict:
    prices = {**{t: row[2] for t, row in BOOK.items()}, NO_PLAN[0]: NO_PLAN[1]}
    return {t: QuoteDetail(t, prices[t], parity_scan.NOW, None, None, None, "alpaca-iex")
            for t in tickers if t in prices}


def _daily(_ticker) -> pd.DataFrame:
    """Sixty flat sessions; a daily range of 0.6 makes the ATR 0.6."""
    index = pd.bdate_range(end="2026-10-06", periods=60)
    return pd.DataFrame({"Open": 100.0, "High": 100.3, "Low": 99.7, "Close": 100.0,
                         "Volume": 1e6}, index=index)


def _frame(*messages) -> str:
    return json.dumps(list(messages))


def _print(symbol, price, size=100) -> dict:
    return {"T": "t", "S": symbol, "p": price, "s": size, "c": ["@"], "t": "2026-10-07T14:59:58Z"}


class Socket:
    """One scripted connection; the script's end closes it."""

    def __init__(self):
        self.sent = []
        self.frames = [
            _frame({"T": "success", "msg": "connected"}),
            _frame({"T": "success", "msg": "authenticated"}),
            _frame(_print("LSTOP", 98.4), _print("SSTOP", 101.6), _print("LOLD", 98.1)),
            _frame(_print("LRUN", 100.7), _print("SRUN", 101.9, size=10))]    # no touch, odd lot

    async def __call__(self, _url):
        return self

    async def send(self, text):
        message = json.loads(text)
        if message["action"] != "auth":
            self.sent.append(message)

    async def recv(self):
        if not self.frames:
            raise ConnectionError("end of script")
        return self.frames.pop(0)

    async def close(self):
        pass


async def _no_sleep(_seconds) -> None:
    pass


async def _nothing() -> None:
    pass


def _wire_bot(mp, bot, socket, role: str):
    """The bot's loops over the fakes. The watcher is real; the test runs its connection."""
    mp.setattr(config, "PROCESS_ROLE", role)
    watcher = stream_watch.StreamWatcher(connect=socket, sleep=_no_sleep, now_fn=lambda: WALL,
                                         in_window=lambda: True, credentials=lambda: ("key", "secret"))
    mp.setattr(watcher, "start", lambda: None)
    mp.setattr(stream_watch, "get_watcher", lambda: watcher)
    for name, value in (("_wall", lambda: WALL), ("_last_pass", {}), ("_noticed_outage", None),
                        ("_levels_read_at", float("-inf"))):
        mp.setattr(stream_monitor, name, value)
    mp.setattr(loops, "bot", bot)
    mp.setattr(presence, "_refresh_presence", _nothing)
    for name, fake in (("_MANAGER", None), ("monitor_quotes", _quotes), ("_manager_daily", _daily),
                       ("_minute_bars_since", lambda ticker, since, now: None),
                       ("_cached_hourly", lambda ticker: None)):
        mp.setattr(plan_manager, name, fake)
    mp.setattr(data, "get_daily_data", lambda ticker, *a, **k: _daily(ticker))      # the journal
    for ticker in (*BOOK, NO_PLAN[0]):
        mp.setitem(data._currency_cache, ticker, "$")
    return watcher


async def _wake_connect_wake(watcher) -> None:
    """The loop's second (it hands over the levels), the connection, the loop's next second."""
    loops._MONITOR_LOCK = asyncio.Lock()          # an asyncio.Lock belongs to one event loop
    await stream_monitor.stream_wake.coro()
    await watcher.serve(max_cycles=1)
    await stream_monitor.stream_wake.coro()


def _run_stream(monkeypatch, role: str) -> dict:
    with monkeypatch.context() as mp, tempfile.TemporaryDirectory() as tmp:
        network = _isolated(mp, tmp)
        bot, socket = Bot(), Socket()
        mp.setattr(loops, "_MONITOR_LOCK", None)
        watcher = _wire_bot(mp, bot, socket, role)
        try:
            _seed_book()
            stream_levels.mark_dirty()
            asyncio.run(_wake_connect_wake(watcher))
            plans = sorted((plan_to_dict(p) for p in PlanStore().all()), key=lambda p: p["ticker"])
            trades = sorted(TradeLog().get_trades(status=None, limit=None), key=lambda t: t["ticker"])
        finally:
            side_engine.reset()
    assert not network, f"the stream run reached the network: {network}"
    payload = parity_scan._plain({"subscriptions": socket.sent, "posts": _by_channel(bot.posts),
                                  "plans": plans, "trades": trades})
    return parity_scan._named_ids(payload, [], trades)


def _by_channel(posts: list) -> list:
    """Two closes of one pass post in the store's row order, which is no contract."""
    return sorted(posts, key=lambda post: (post["channel"], json.dumps(post["embed"], sort_keys=True)))


# --- the tape ----------------------------------------------------------------------------

ASKED = "^GSPC,^VIX,SI=F,AAPL"
TAPE_URL = f"/api/v1/market/tape?symbols={ASKED}"
#: Yahoo's last two daily closes; SI=F is blank there, so its proxy SLV answers with a change.
CLOSES = {"^GSPC": (6650.0, 6700.5), "^NDX": (24000.0, 23880.0), "^DJI": (46000.0, 46092.0),
          "^VIX": (17.0, 16.4)}
TWO_DAYS = pd.DatetimeIndex(["2026-10-06", "2026-10-07"])


def _yahoo(tickers, **_kwargs):
    names = tickers.split() if isinstance(tickers, str) else list(tickers)
    columns = {(name, "Close"): CLOSES[name] for name in names if name in CLOSES}
    return pd.DataFrame(columns, index=TWO_DAYS)


def _proxy_quote(tickers, **_kwargs) -> dict:
    return {t: QuoteDetail(t, 44.0, parity_scan.NOW, None, None, None, "alpaca-iex") for t in tickers}


def _proxy_daily(tickers, **_kwargs) -> dict:
    return {t: pd.DataFrame({"Close": [40.0, 44.0]}, index=TWO_DAYS) for t in tickers}


def _served(http, headers) -> dict:
    """The route's body without `as_of`, its own wall clock (datetime is imported in the view)."""
    response = http.get(TAPE_URL, headers=headers)
    assert response.status_code == 200, response.get_data()[:300]
    body = response.get_json()
    body.pop("as_of")
    return body


def _run_tape(monkeypatch, http, headers) -> dict:
    with monkeypatch.context() as mp, tempfile.TemporaryDirectory() as tmp:
        network = _isolated(mp, tmp, TAPE_PROXY_SYMBOLS="SI=F=SLV")
        mp.setattr(yf_safe, "download", _yahoo)
        mp.setattr(data, "get_quote_batch", _proxy_quote)
        mp.setattr(data, "get_daily_data_batch", _proxy_daily)
        mp.setattr(watchlist, "_next_earnings", lambda symbols: {"AAPL": ("2026-10-08", None)})
        try:
            before = _served(http, headers)            # nothing stored; the ask is noted
            asyncio.run(loops.tape_feed.coro())        # Wednesday 11:00 New York: in session
            after = _served(http, headers)
        finally:
            side_engine.reset()
    assert not network, f"the tape run reached the network: {network}"
    return {"before_the_tick": before, "after_the_tick": after}


# --- the tests ---------------------------------------------------------------------------

def _statuses(rows: list) -> dict:
    return {row["ticker"]: row["status"] for row in rows}


def test_a_print_through_a_stop_wakes_one_pass_in_the_bot(monkeypatch):
    run = _run_stream(monkeypatch, "bot")
    assert _statuses(run["trades"]) == {"LSTOP": "loss", "SSTOP": "loss", "LOLD": "loss",
                                        "LRUN": "open", "SRUN": "open", "LREST": "open"}
    assert _statuses(run["plans"])["LREST"] == "PENDING"
    assert run["posts"]


def test_no_other_container_streams(monkeypatch):
    run = _run_stream(monkeypatch, "admin")
    assert run["subscriptions"] == [] and run["posts"] == []
    assert set(_statuses(run["trades"]).values()) == {"open"}


def test_the_tape_serves_what_the_tick_stored(monkeypatch, client, auth):  # noqa: F811
    run = _run_tape(monkeypatch, client, auth)
    assert {row["price"] for row in run["before_the_tick"]["rows"]} == {None}
    rows = {row["symbol"]: row for row in run["after_the_tick"]["rows"]}
    assert (rows["^GSPC"]["price"], rows["^GSPC"]["change_pct"]) == (6700.5, 0.76)
    assert (rows["SI=F"]["price"], rows["SI=F"]["change_pct"]) == (None, 10.0)
    assert rows["SI=F"]["proxy_symbol"] == "SLV"
    assert rows["AAPL"]["price"] is None                # no page ever fetches


@pytest.mark.invariant
def test_the_stream_and_the_tape_match_their_golden(monkeypatch, client, auth):  # noqa: F811
    payload = {"stream": _run_stream(monkeypatch, "bot"), "tape": _run_tape(monkeypatch, client, auth)}
    if os.environ.get("V280_PARITY_RECORD"):
        parity.write_golden(GOLDEN, payload, guards=GUARDS)
    parity.assert_golden(GOLDEN, payload)
```

- [ ] **Step 2: Run it; only the golden may be missing**

```bash
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
```

Expected: `1 failed, 3 passed`; the failure is `no golden at ...stream_tape_parity.json`.

- [ ] **Step 3: Record once, then run against the file**

```bash
V280_PARITY_RECORD=1 python -m pytest -q -n 0 tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
```

Expected: `4 passed`, then `0 failed` (about 6 s each).

- [ ] **Step 4: Prove that it bites**

Add `"STREAM_MONITOR": "off",` to `CHANNELS` and run the file: the bot-role test and the golden must fail. Replace it
with `"TAPE_SHARED_ENABLED": False,`: the tape test and the golden must fail. Remove the line and run once more:
`0 failed`.

- [ ] **Step 5: Read the golden before trusting it**

```bash
git grep --no-index -nE "https?://|postgres|password|token" -- tests/commands/golden/stream_tape_parity.json
git grep --no-index -n "$(date +%Y-%m-%d)" -- tests/commands/golden/stream_tape_parity.json
```

Expected: no line from either (same rule as V280-12, Step 5).

- [ ] **Step 6: Commit**

```bash
python scripts/dev/testrun.py file tests/dev/test_suites.py
git add tests/commands/test_stream_tape_parity.py tests/commands/golden/stream_tape_parity.json
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): freeze the stream-woken pass and the shared tape (V280-12b)"
```

# Phase 7 — Fetch parity

### Task V280-13: Fetch parity: recorded provider responses

**Model:** opus — a wrong frame moves every level and stop after it; this is the only net under four fetch switches.

**Files:**
- Create: `tests/marketdata/test_fetch_parity.py`
- Create: `tests/marketdata/golden/fetch_parity.json` (recorded, about 32 KB)

**Interfaces:**
- Consumes (V280-7): `tests.parity.pin_production`, `assert_golden`, `write_golden`. Existing:
  `tests/scanning/conftest.py` (`_InlineProcessPool`, fixture `inline_md_loop`),
  `tests/scanning/v245_golden_cases.py` (`CASE_BY_NAME`, `run_case`, `load_golden`, `first_diff`, `frozen_clock`).
- Produces: nothing for later tasks. V280-21, V280-24, V280-33 and V280-37 run the file unedited.

One scripted session (cold crawl, warm crawl, next day's delta crawl, live prices, re-quote, manager frames, hourly
bars, files on disk) runs in three provider states: live, no Alpaca key, breaker open. The six tickers cover an
eligible name, a class share, an eligible name Alpaca does not know, two ineligible ones and an alias; AAPL goes
ex-dividend on the second day, so its cached frame must be refetched whole. The provider asks are kept once per symbol
and sorted, not in batch order: v281 may batch them differently, but may not ask for more, less or something else.
Spot metals are left out because v281 rewrites their worker. The analysis cache is compared with v245's own golden.

- [ ] **Step 1: Write the test**

Create `tests/marketdata/test_fetch_parity.py`:

```python
"""v280 fetch parity: what the scan's fetch path returns, and what it asks each
provider for, in production's switch values. No network and no Postgres: the two
providers answer from one recorded series, the shared layer from a dict.

The golden is frozen (tests/parity.py). A removal that moves a frame, a source
label or a provider ask is wrong; fix the code, never the golden. It holds
outcomes only: how a crawl batches its asks, which worker makes them and when a
cache file was last written are free to change."""
from __future__ import annotations

import contextlib
import hashlib
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.db.repositories import base
from swingbot.core.market.session import NYSE_HOLIDAYS
from swingbot.core.marketdata import daily_delta, data, data_store, yf_backoff, yf_safe
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.shared import budget, counters, layer, tape
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.planning import plan_manager
from swingbot.core.scanning import fetch, runstate, scan_run
from tests import parity
from tests.scanning.conftest import _InlineProcessPool, inline_md_loop  # noqa: F401
from tests.scanning.v245_golden_cases import CASE_BY_NAME, first_diff, frozen_clock, load_golden, run_case

GOLDEN = Path(__file__).with_name("golden") / "fetch_parity.json"
GUARDS = ("ALPACA_ENABLED", "MARKETDATA_LAYER", "DAILY_DELTA_FETCH", "ANALYSIS_CACHE")

DAY0, DAY1 = date(2026, 10, 15), date(2026, 10, 16)
DAYS = pd.DatetimeIndex([d for d in pd.bdate_range("2026-06-01", DAY1) if d.date() not in NYSE_HOLIDAYS])
OHLCV = ["Open", "High", "Low", "Close", "Volume"]
#: symbol -> base price. AAPL, BRK-B: Alpaca serves them. NEWX: eligible, Alpaca has
#: no bars or quote. SAP.DE, ES=F: never eligible.
#: SPX: an alias (Yahoo knows only ^GSPC).
BASE = {"AAPL": 200.0, "BRK-B": 480.0, "NEWX": 12.0, "SAP.DE": 230.0, "ES=F": 6700.0, "^GSPC": 6690.0}
TICKERS = ["AAPL", "BRK-B", "NEWX", "SAP.DE", "ES=F", "SPX"]
ALPACA_KNOWS = {"AAPL", "BRK-B"}
#: AAPL goes ex-dividend on DAY1: the cached day-0 frame is on the old adjustment.
DIVIDEND = ("AAPL", DAY1, 0.5)


def series(symbol: str, as_of: date) -> pd.DataFrame:
    """`symbol`'s daily bars up to `as_of`, adjusted as a vendor adjusts them that day."""
    i = np.arange(len(DAYS), dtype=float)
    close = BASE[symbol] * (1.0 + 0.0004 * i + 0.03 * ((i % 21) - 10) / 10)
    df = pd.DataFrame({"Open": close * 0.998, "High": close * 1.01, "Low": close * 0.99,
                       "Close": close, "Volume": 1e6 + 1000 * i}, index=DAYS)
    df = df[df.index.date <= as_of]
    ticker, ex, amount = DIVIDEND
    if symbol == ticker and as_of >= ex:
        before = df.index < pd.Timestamp(ex)
        df.loc[before, OHLCV[:4]] *= 1.0 - amount / df.loc[before, "Close"].iloc[-1]
    return df


class Feeds:
    """Alpaca and Yahoo as the code under test sees them. Every ask is noted once
    per symbol: (provider, what, symbol, span)."""

    def __init__(self):
        self.asks: list[tuple] = []
        self.today = DAY0
        self.store = MemoryStore()

    def note(self, provider, what, symbols, span=""):
        self.asks += [(provider, what, s, span) for s in symbols]

    def drain(self) -> list[str]:
        out, self.asks = sorted(" ".join(a).strip() for a in self.asks), []
        return out

    # -- Alpaca (sync provider; the async client awaits the same answers) --------------
    def daily_bars(self, tickers, period):
        self.note("alpaca", "daily", tickers, period)
        return {t: series(t, self.today) for t in tickers if t in ALPACA_KNOWS}

    def daily_bars_between(self, tickers, start, end):
        self.note("alpaca", "daily", tickers, f"{start}..{end}")
        got = {t: series(t, self.today) for t in tickers if t in ALPACA_KNOWS}
        return {t: df[(df.index.date >= start) & (df.index.date <= end)] for t, df in got.items()}

    def halfhour_bins(self, tickers, start, end):
        self.note("alpaca", "30m", tickers, f"{start}..{end}")
        return {t: rth_bins(series(t, self.today), start, end) for t in tickers if t in ALPACA_KNOWS}

    def intraday_bars(self, ticker, interval):
        self.note("alpaca", interval, [ticker])
        return hourly(ticker) if ticker in ALPACA_KNOWS else None

    def latest_quote_answers(self, tickers, max_age_s):
        self.note("alpaca", "quote", tickers)
        now = datetime.now(timezone.utc)
        return {t: QuoteDetail(t, last_price(t) + 0.25, now, last_price(t), last_price(t) + 0.5,
                               now, "alpaca-iex") for t in tickers if t in ALPACA_KNOWS}, frozenset()

    # -- Yahoo ---------------------------------------------------------------------
    def download(self, tickers, *, interval="1d", period=None, start=None, end=None,
                 group_by=None, **_kw):
        asked = tickers.split() if isinstance(tickers, str) else list(tickers)
        self.note("yahoo", interval, asked, period or f"{start}..{end}")
        got = {t: self._yahoo(t, interval, start, end) for t in asked if t in BASE}
        if not got:
            return pd.DataFrame()
        return pd.concat(got, axis=1) if group_by == "ticker" else next(iter(got.values()))

    def _yahoo(self, ticker, interval, start, end) -> pd.DataFrame:
        if interval == "1h":
            return hourly(ticker)
        if interval == "1m":
            return minutes(ticker)
        df = series(ticker, self.today).assign(**{"Dividends": 0.0, "Stock Splits": 0.0})
        return df if start is None else df[(df.index >= start) & (df.index < end)]


class AsyncFeeds:
    def __init__(self, feeds):
        self._feeds = feeds

    def __getattr__(self, name):
        async def call(*args):
            return getattr(self._feeds, name)(*args)
        return call


def rth_bins(daily: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """One regular-session bin per day that agrees with its daily bar, so the RTH
    guard (v266) lets the bars into the Alpaca cache."""
    days = daily[(daily.index.date >= start) & (daily.index.date <= end)]
    return days.set_index((days.index + pd.Timedelta(hours=9, minutes=30)).tz_localize("America/New_York"))


def last_price(symbol) -> float:
    return round(float(series(symbol, DAY1)["Close"].iloc[-1]), 2)


def _bars(symbol, stamps) -> pd.DataFrame:
    price = last_price(symbol)
    return pd.DataFrame({"Open": price, "High": price + 1, "Low": price - 1, "Close": price,
                         "Volume": 100.0}, index=pd.DatetimeIndex(stamps, tz="America/New_York"))


def hourly(symbol) -> pd.DataFrame:
    return _bars(symbol, ["2026-10-16 09:30", "2026-10-16 10:30"])


def minutes(symbol) -> pd.DataFrame:
    return _bars(symbol, ["2026-10-16 10:28", "2026-10-16 10:29"])


class MemoryStore:
    """MarketSharedRepository in a dict: the layer's rows, leases, tokens and breaker."""

    def __init__(self):
        self.rows, self.open_until = {}, None

    def read_entries(self, keys, *, conn):
        return {k: dict(self.rows[k]) for k in keys if k in self.rows}

    def write_entries(self, rows, *, conn):
        self.rows.update({r["key"]: {**r, "lease_holder": None, "lease_until": None} for r in rows})

    def try_lease(self, key, holder, seconds, *, kind, symbol, conn):
        row = self.rows.setdefault(key, {"key": key, "fetched_at": None})
        row.update(lease_holder=holder,
                   lease_until=datetime.now(timezone.utc) + timedelta(seconds=seconds))
        return True

    def release_lease(self, key, holder, *, conn):
        if key in self.rows:
            self.rows[key].update(lease_holder=None, lease_until=None)

    def take_token(self, provider, capacity, per_minute, reserve, *, conn):
        return True

    def breaker_state(self, provider, *, conn):
        return 0, self.open_until

    def breaker_record(self, provider, ok, failures_to_open, cooldown_s, *, conn):
        assert ok, f"{provider}: a fake answer was recorded as a failure"

    def add_counts(self, rows, *, conn):
        pass


def _wire(mp, tmp_path) -> Feeds:
    """Production's switches over the fakes, in an empty market_data/."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    mp.chdir(tmp_path)                              # market_data/ is relative to the cwd
    parity.pin_production(mp, QUOTE_MAX_AGE_SCAN_S=3600.0)   # a slow machine still shares the quotes
    mp.setattr(config, "ALPACA_API_KEY_ID", "key")
    mp.setattr(config, "ALPACA_API_SECRET_KEY", "secret")
    feeds = Feeds()
    for module in (layer, budget, counters, tape, yf_backoff):
        mp.setattr(module, "side_connection", lambda: contextlib.nullcontext(None))
        mp.setattr(module, "market_shared_repo", lambda: feeds.store)
    mp.setattr(runstate, "is_stop_requested", lambda: False)
    mp.setattr(base, "get_engine", lambda: pytest.fail("the fetch path opened the database"))
    mp.setattr(router, "_provider_factory", lambda *a: feeds)
    mp.setattr(alpaca_async, "AsyncAlpaca", lambda *a, **k: AsyncFeeds(feeds))
    mp.setattr(yf_safe, "download", feeds.download)
    mp.setattr(fetch, "ProcessPoolExecutor", _InlineProcessPool)
    mp.setattr(data, "is_extended_session_open", lambda now=None: True)
    mp.setattr(daily_delta, "_utc_now", lambda: datetime.combine(
        feeds.today, time(14, 30), timezone.utc))
    return feeds


def _forget() -> None:
    """Every process-wide memory of an earlier fetch."""
    router.reset()
    counters.reset()
    data_store.clear_normalized_frame_cache()
    daily_delta._second_opinions.clear()
    data._price_cache.clear()
    data._last_good_batch_price.clear()
    plan_manager._SHARED_DAILY.clear()


def frame_doc(df) -> dict | None:
    """A frame as the golden holds it. Prices at 6 decimals: CI runs on another platform."""
    if df is None:
        return None
    body = df[OHLCV].astype(float).round(6)
    text = body.to_csv(date_format="%Y-%m-%dT%H:%M:%S%z", lineterminator="\n", float_format="%.6f")
    return {"rows": len(body), "first": str(body.index[0]), "last": str(body.index[-1]),
            "last_close": float(body["Close"].iloc[-1]), "source": df.attrs.get("source"),
            "sha256": hashlib.sha256(text.encode()).hexdigest()}


def _crawl(feeds, today) -> dict:
    feeds.today = today
    data_store.clear_normalized_frame_cache()       # each crawl is a new scan
    frames = fetch._crawl_latest_data(list(TICKERS))
    return {"frames": {t: frame_doc(frames.get(t)) for t in TICKERS}, "asks": feeds.drain()}


def _prices(feeds) -> dict:
    got = fetch._fetch_live_prices(list(TICKERS))
    return {"prices": {t: got.get(t) for t in TICKERS}, "asks": feeds.drain()}


def _quotes(feeds, asker, max_age_s=None) -> dict:
    got = data.get_quote_batch(["AAPL", "NEWX", "SAP.DE"], asker=asker, max_age_s=max_age_s)
    return {"quotes": {t: [q.price, q.source] for t, q in sorted(got.items())}, "asks": feeds.drain()}


def _hourly_bars(feeds) -> dict:
    got = {t: data_store.get_intraday(t) for t in ("AAPL", "NEWX", "SAP.DE")}
    return {"frames": {t: frame_doc(df) for t, df in got.items()}, "asks": feeds.drain()}


def _manager_daily(feeds) -> dict:
    got = {t: plan_manager._manager_daily(t) for t in ("AAPL", "SAP.DE")}
    return {"frames": {t: frame_doc(df) for t, df in got.items()}, "asks": feeds.drain()}


def _daily_files() -> dict:
    """What the crawls left on disk, by content: cache file -> its bars."""
    paths = sorted(p for p in Path("market_data").rglob("*.csv") if "hourly" not in p.parts)
    return {p.as_posix(): frame_doc(data_store.load_normalized_file(str(p), label=p.name)) for p in paths}


def session(feeds) -> dict:
    """One provider state, scripted: a cold crawl, the same crawl warm, the next
    session's delta crawl, live prices fetched then shared, a re-quote, hourly bars."""
    return {
        "crawl_cold": _crawl(feeds, DAY0),
        "crawl_warm": _crawl(feeds, DAY0),
        "crawl_next_day": _crawl(feeds, DAY1),
        "prices_fetched": _prices(feeds),
        "prices_shared": _prices(feeds),
        "quotes_scan": _quotes(feeds, Asker.SCAN),
        "quotes_requote": _quotes(feeds, Asker.REQUOTE, max_age_s=0.0),
        "manager_daily": _manager_daily(feeds),
        "hourly": _hourly_bars(feeds),
        "hourly_again": _hourly_bars(feeds),
        "daily_files": _daily_files(),
    }


def _keyless(mp, feeds) -> None:
    mp.setattr(config, "ALPACA_API_KEY_ID", "")


def _breaker_open(mp, feeds) -> None:
    feeds.store.open_until = datetime.now(timezone.utc) + timedelta(hours=1)


STATES = {"live": lambda mp, feeds: None, "keyless": _keyless, "breaker_open": _breaker_open}


def run_all(monkeypatch, tmp_path) -> dict:
    out = {}
    for state, apply in STATES.items():
        with monkeypatch.context() as mp:
            feeds = _wire(mp, tmp_path / state)
            apply(mp, feeds)
            _forget()
            out[state] = session(feeds)
    _forget()
    return out


@pytest.mark.invariant
def test_the_fetch_path_returns_and_asks_what_the_golden_holds(  # noqa: F811
        monkeypatch, tmp_path, inline_md_loop):  # noqa: F811
    got = run_all(monkeypatch, tmp_path)
    if os.environ.get("V280_PARITY_RECORD"):
        parity.write_golden(GOLDEN, got, guards=GUARDS)
    parity.assert_golden(GOLDEN, got)


def _live_cache():
    """The analysis cache a scan gets today: `cache` or `(mode, cache)`."""
    got = scan_run._start_analysis_cache()
    return got[-1] if isinstance(got, tuple) else got


@pytest.mark.invariant
@pytest.mark.parametrize("name", ["wave_forming", "down_completed", "long_completed"])
def test_analysis_on_the_live_cache_equals_the_uncached_golden(name, monkeypatch):
    """ANALYSIS_CACHE as production runs it: a cold scan fills the cache, a warm one is
    served by it, and both give v245's golden, which was recorded without a cache."""
    frozen_clock(monkeypatch)
    parity.pin_production(monkeypatch)
    cache = _live_cache()
    assert cache is not None, "production analyses with the cache on"
    cache.clear()
    try:
        for step in ("cold", "warm"):
            cache.reset_counters()
            got, want = run_case(CASE_BY_NAME[name], structure=cache), load_golden()[name]
            assert got == want, f"{step}: {first_diff(got, want)}"
        assert cache.stats()["cache_hits"] > 0 and cache.stats()["cache_misses"] == 0
    finally:
        cache.clear()
```

- [ ] **Step 2: Run it; only the golden may be missing**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
```

Expected: `1 failed, 3 passed`; the failure is `no golden at ...fetch_parity.json`. A failure `the fetch path opened the
database` means a merge added a reader of the shared store: add its module to the loop in `_wire`.

- [ ] **Step 3: Record once, then run against the file**

```bash
V280_PARITY_RECORD=1 python -m pytest -q -n 0 tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
```

Expected: `4 passed`, then `0 failed` (about 10 s each).

- [ ] **Step 4: Prove that it bites**

In `_wire`, add each of these to the `pin_production` call in turn and run the file; the golden test must fail every
time: `DAILY_DELTA_FETCH=False`, `ALPACA_ENABLED=False`, `MARKETDATA_LAYER="off"`. Remove the argument and run once
more: `0 failed`.

- [ ] **Step 5: Read the golden before trusting it**

```bash
python - <<'EOF'
import json
doc = json.load(open("tests/marketdata/golden/fetch_parity.json", encoding="utf-8"))
for state, run in doc.items():
    asked = {ask.split()[0] for step in run.values() if "asks" in step for ask in step["asks"]}
    frames = run["crawl_next_day"]["frames"]
    print(state, sorted(asked), {t: f and (f["last"][:10], f["source"]) for t, f in frames.items()})
EOF
```

Expected: `live` asks `alpaca` and `yahoo`; `keyless` and `breaker_open` ask `yahoo` only; every ticker has a frame
that ends on 2026-10-16.

- [ ] **Step 6: Commit**

```bash
python scripts/dev/testrun.py file tests/dev/test_suites.py
git add tests/marketdata/test_fetch_parity.py tests/marketdata/golden/fetch_parity.json
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): freeze the frames, prices and provider asks of the fetch path (V280-13)"
```

# Phase 8 — Admin parity

### Task V280-14: Admin goldens in production mode

**Model:** opus — the net under four admin switches and the layer collapse; the older goldens run with all of them off.

**Files:**
- Create: `tests/admin_perf/production_mode.py`
- Create: `tests/admin_perf/test_production_mode_goldens.py`
- Create: `tests/admin_perf/golden_prod/*.json` (recorded, 27 files, about 127 KB)

**Interfaces:**
- Consumes (V280-7): `tests.parity.pin_production`, `assert_golden`, `write_golden`. Existing:
  `tests/admin_perf/golden_book.py` (`ENDPOINTS`, `FROZEN_NOW`, `PRICES`, `bars`, `fx_frames`, `freeze`, `mask`),
  `tests/admin_perf/analytics_endpoints.py` (`ANALYTICS_ENDPOINTS`, `LAZY_MODULES`, `_load_lazy`, fixture
  `analytics_seed`), `tests/admin_perf/conftest.py` (`golden_seed`, `logged_in`).
- Produces: fixture `production_mode.production_mode`; `production_mode.ENDPOINTS`, `GOLDEN_DIR`,
  `compared(name, payload)`. V280-21, V280-25..V280-27 and V280-35..V280-39 run the test file unedited.

What the fixture stands for: the refresher has built all 27 stored views, the crawl has written the daily files, the
bot has stored quotes and the tape, the FX job has stored both quote currencies, the snapshot listener is connected, and an Alpaca key is configured (so the Risk
page's `data_sources.enabled` is `true` before and after V280-21). Every provider function refuses to be called.
`analytics_seed` gives the request path of the variance band another book than the stored view has, so a route that
stops reading its stored view shows at once. All bodies are read twice in one app: the second pass is the warm one.
`golden/` and `tests/admin_snapshots/golden/` are not touched.

- [ ] **Step 1: Write the fixture**

Create `tests/admin_perf/production_mode.py`:

```python
"""v280 V280-14: the admin as production runs it, over the golden book.

ADMIN_REFRESHER, ADMIN_STORE_SNAPSHOT, ADMIN_PREBUILT_VIEWS and MARKETDATA_LAYER are on, the
snapshot listener counts as connected, quotes and tape rows sit in the shared store, FX in
its table, daily bars in the mounted cache, and the refresher's own worker has built every
stored view. A request that reaches a provider fails.

The goldens in golden_prod/ are recorded ONCE, before the first switch is removed:

    V280_PARITY_RECORD=1 python -m pytest -q -n 0 tests/admin_perf/test_production_mode_goldens.py

Files that exist are left alone. A failing golden means the code is fixed, never the golden."""
from __future__ import annotations

import datetime as dt
import importlib
import itertools
import json
import sys
from pathlib import Path

import pytest

from swingbot import config
from tests import parity
from tests.admin_perf import analytics_endpoints as ae
from tests.admin_perf import golden_book as gb

GOLDEN_DIR = Path(__file__).with_name("golden_prod")
#: The switches these goldens protect: recording is refused once one of them is gone.
GUARDS = ("ALPACA_ENABLED", "ADMIN_REFRESHER", "ADMIN_STORE_SNAPSHOT", "ADMIN_PREBUILT_VIEWS",
          "MARKETDATA_LAYER")
ENDPOINTS: dict[str, str] = {
    **gb.ENDPOINTS, **ae.ANALYTICS_ENDPOINTS,
    "risk": "/api/v1/risk",
    "tape": "/api/v1/market/tape?symbols=^GSPC,AAPL,SAP.DE,SI=F",
}
#: The tape route imports datetime inside the view, so its own clock cannot be frozen.
WALL_CLOCK: dict[str, tuple[str, ...]] = {"tape": ("/as_of",)}

_DATA = "swingbot.core.marketdata.data"
#: Every way a request could fetch. In production mode a page only reads what is stored.
PROVIDER_DOORS: tuple[tuple[str, str], ...] = (
    ("swingbot.core.marketdata.yf_safe", "download"),
    (_DATA, "get_quote_batch"), (_DATA, "get_current_price"), (_DATA, "get_current_price_batch"),
    (_DATA, "get_current_price_detail"), (_DATA, "get_daily_data"), (_DATA, "get_daily_data_batch"),
    (_DATA, "prefetch_prices"),
    ("swingbot.core.marketdata.data_refresh", "refresh_symbol"),
    ("swingbot.core.marketdata.fx", "_refreshed_frame"),
    ("swingbot.admin.dashboard", "get_current_price"),
    ("swingbot.admin.dashboard", "prefetch_prices"),
    ("yfinance", "Ticker"), ("yfinance", "download"),
)
#: Modules that open the shared store's side connection; here it is the test database's.
_SIDE_USERS = ("swingbot.core.marketdata.yf_backoff",) + tuple(
    f"swingbot.core.marketdata.shared.{name}" for name in ("layer", "budget", "counters", "tape"))

#: Imported by a builder or a handler on first use: loaded before the clock is frozen.
LAZY_MODULES: tuple[str, ...] = (
    "swingbot.admin.market_values", "swingbot.core.analytics.prebuilt_views",
    "swingbot.core.analytics.risk_payload", "swingbot.core.analytics.risk_read_model",
    "swingbot.core.analytics.view_bodies", "swingbot.core.edge.portfolio_state",
    "swingbot.core.marketdata.shared.kinds", "swingbot.core.marketdata.shared.layer",
    "swingbot.core.scanning.engine", "swingbot.refresher.snapshot_job",
)


def _ties_by_id(rows: list) -> list:
    """Rows opened at the same instant come in the store's row order, which is no contract
    (v281 changes the reads): sort inside each tie, keep the order between them."""
    return [row for _opened, tie in itertools.groupby(rows, key=lambda row: row["opened_at"])
            for row in sorted(tie, key=lambda row: row["id"])]


def _by_value(points: list) -> list:
    """The points of a chart come in the store's row order too, and carry no id to break a tie."""
    return sorted(points, key=lambda point: json.dumps(point, sort_keys=True))


def compared(name: str, payload):
    """The body as the golden holds it."""
    body = gb.mask(payload, list(WALL_CLOCK.get(name, ())))
    if name in ("trades", "trades_open"):
        body["items"] = _ties_by_id(body["items"])
    if name == "analytics_exit_quality":
        for chart in ("hold_points", "scatter"):
            body[chart] = _by_value(body[chart])
    return body


def _closed(door: str):
    def refuse(*_a, **_k):
        raise AssertionError(f"a request reached {door}: production mode only reads what is stored")
    return refuse


def _freeze_everything(monkeypatch) -> None:
    """Every swingbot module on the book's clock, the ones a view imports late included."""
    for name in ae.LAZY_MODULES + LAZY_MODULES:
        importlib.import_module(name)
    gb.freeze(monkeypatch, [m for n, m in list(sys.modules.items()) if n.startswith("swingbot.") and m])


def _write_bars() -> None:
    """The book's daily bars and FX pair files, where the crawl leaves them."""
    from swingbot.core.marketdata import daily_delta, data_store
    for symbol, frame in {**gb.bars(), **gb.fx_frames()}.items():
        path = Path(daily_delta.cache_file(symbol, daily_delta.BASIS_YF))
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index_label="Date")
    data_store.clear_normalized_frame_cache()


def _store_quotes() -> None:
    """Two watched symbols priced 30 s ago, one index and one proxied future for the tape."""
    from swingbot.core.marketdata.shared import layer
    from swingbot.core.marketdata.shared.kinds import DataKind, QuoteDetail
    at = gb.FROZEN_NOW - dt.timedelta(seconds=30)
    layer.put(DataKind.QUOTE,
              {s: QuoteDetail(s, price, at, None, None, None, "alpaca-iex") for s, price in gb.PRICES.items()},
              provider="alpaca", encode=QuoteDetail.to_doc)
    layer.put(DataKind.INDEX_QUOTE, {
        "^GSPC": {"symbol": "^GSPC", "price": 6700.5, "change_pct": 0.42,
                  "is_proxy": False, "proxy_symbol": None},
        "SI=F": {"symbol": "SI=F", "price": None, "change_pct": -1.1,
                 "is_proxy": True, "proxy_symbol": "SLV"},
    }, provider="yfinance")


def _store_codes(monkeypatch) -> None:
    """Each ticker's quote currency, where the refresher's FX job stores it. Without a row
    every amount of the book is null, and the goldens would pin no money."""
    from swingbot.core.db.repositories.market_refresh import quote_currency_repo
    from swingbot.core.marketdata import fx
    monkeypatch.setattr(fx, "_unknown_until", {})       # "unknown" is remembered for the process
    for symbol, code in gb.QUOTES.items():
        quote_currency_repo().put(symbol, code, "known", checked_at=gb.FROZEN_NOW)


def _build_views() -> None:
    """What the refresher does: every stored view, built and written by its own worker."""
    from swingbot.core.analytics import admin_snapshots
    from swingbot.refresher import snapshot_job
    keys = list(admin_snapshots.builders())
    landed = snapshot_job.SnapshotWorker(publish=lambda _message: None).run_batch(keys)
    assert sorted(landed) == sorted(keys), f"not stored: {sorted(set(keys) - set(landed))}"


def _connect_listener() -> None:
    from swingbot.core.infra import store_generation, store_snapshot
    store_snapshot.reset()
    store_generation.reset()
    store_generation.set_connected(True)
    store_snapshot.install()


@pytest.fixture
def production_mode(analytics_seed, tmp_path, monkeypatch):
    """The golden book served by production's switch values (after every fixture that pins them off)."""
    from swingbot.admin.api_v1 import watchlist
    from swingbot.core.db import engine
    from swingbot.core.infra import store_generation, store_snapshot
    from swingbot.core.marketdata.providers import router
    from swingbot.core.scanning import telemetry
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(telemetry, "TELEMETRY_PATH", str(tmp_path / "scan_telemetry.jsonl"))
    router.reset()                          # the Risk page reports this process's fetch counters
    parity.pin_production(monkeypatch)
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "key")       # production has keys; no request uses them
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "secret")
    for name in _SIDE_USERS:
        monkeypatch.setattr(importlib.import_module(name), "side_connection",
                            lambda: engine.get_engine().begin())
    for module, attr in PROVIDER_DOORS:
        monkeypatch.setattr(importlib.import_module(module), attr, _closed(f"{module}.{attr}"),
                            raising=False)      # a removal may drop an import; the door stays shut
    # An unknown earnings date is fetched on a background thread: the tape sees an empty calendar.
    monkeypatch.setattr(watchlist, "_next_earnings", lambda symbols: {})
    _freeze_everything(monkeypatch)
    _write_bars()
    _store_quotes()
    _store_codes(monkeypatch)
    _connect_listener()
    _build_views()
    yield
    store_snapshot.reset()
    store_generation.reset()
```

- [ ] **Step 2: Write the test**

Create `tests/admin_perf/test_production_mode_goldens.py`:

```python
"""v280 V280-14: every profiled admin body, the Risk page and the tape in production mode.

One pass over one seeded app (a build of the 27 stored views costs seconds), so a failure
lists every body that moved. golden/ holds the same book with the switches off and stays frozen."""
import os

from swingbot.core.infra import store_snapshot
from tests import parity
from tests.admin_perf import production_mode as pm
from tests.admin_perf.analytics_endpoints import analytics_seed  # noqa: F401
from tests.admin_perf.production_mode import production_mode  # noqa: F401


def _body(client, name):
    response = client.get(pm.ENDPOINTS[name])
    assert response.status_code == 200, (name, response.status_code, response.get_data()[:300])
    return pm.compared(name, response.get_json())


def _moved(name, body) -> str | None:
    try:
        parity.assert_golden(pm.GOLDEN_DIR / f"{name}.json", body)
    except AssertionError as exc:
        return str(exc)
    return None


def test_every_body_matches_its_production_golden_cold_and_warm(production_mode, logged_in):  # noqa: F811
    cold = {name: _body(logged_in, name) for name in pm.ENDPOINTS}
    if os.environ.get("V280_PARITY_RECORD"):
        for name, body in cold.items():
            if not (pm.GOLDEN_DIR / f"{name}.json").exists():
                parity.write_golden(pm.GOLDEN_DIR / f"{name}.json", body, guards=pm.GUARDS)
    warm = {name: _body(logged_in, name) for name in pm.ENDPOINTS}
    moved = [f"[{step}] {text}" for step, bodies in (("cold", cold), ("warm", warm))
             for name, body in bodies.items() if (text := _moved(name, body))]
    assert not moved, "\n\n".join(moved)


def test_the_fixture_really_is_production_mode(production_mode, logged_in):  # noqa: F811
    """Not in a body: whether the store snapshot is vouched for. In a body: where it came from."""
    assert store_snapshot.enabled()
    assert _body(logged_in, "risk")["market_meta"]["source"] == "snapshot"
    prices = {row["symbol"]: row["price"] for row in _body(logged_in, "tape")["rows"]}
    assert prices == {"^GSPC": 6700.5, "AAPL": 104.0, "SAP.DE": 212.0, "SI=F": None}


def test_every_golden_belongs_to_an_endpoint():
    assert {path.stem for path in pm.GOLDEN_DIR.glob("*.json")} == set(pm.ENDPOINTS)
```

- [ ] **Step 3: Run it; only the goldens may be missing**

```bash
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
```

Expected: `2 failed, 1 passed`: every body reports `no golden at ...`, and the last test finds no file. A failure
`not stored: [...]` or `a request reached ...` is a real finding: the fixture is not production, or a page fetches. Fix
the fixture, or report the page; do not open the door.

- [ ] **Step 4: Record once, then run against the files**

```bash
V280_PARITY_RECORD=1 python -m pytest -q -n 0 tests/admin_perf/test_production_mode_goldens.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
git status --short tests/admin_perf tests/admin_snapshots
```

Expected: `3 passed`, then `0 failed` (about 15 s each). `git status` lists the two new files and `golden_prod/` only.

- [ ] **Step 5: Prove that it bites**

In the fixture, add each of these to the `pin_production` call in turn and run the file. Remove it afterwards and run
once more: `0 failed`.

| Argument | Must fail |
|---|---|
| `ADMIN_REFRESHER="off"` | both request tests; most bodies move |
| `ADMIN_PREBUILT_VIEWS="off"` | the goldens: `analytics_performance`, `analytics_equity_curve`, `analytics_variance_band`, `cancel_precision` |
| `MARKETDATA_LAYER="off"` | both request tests: a request reaches a provider |
| `ALPACA_ENABLED=False` | the goldens: `risk` |
| `ADMIN_STORE_SNAPSHOT="off"` | `test_the_fixture_really_is_production_mode` only: the snapshot is a cache, so no body may move |

- [ ] **Step 6: Read the goldens before trusting them**

```bash
git grep --no-index -nE "https?://|postgres|password|token" -- tests/admin_perf/golden_prod
git grep --no-index -n "$(date +%Y-%m-%d)" -- tests/admin_perf/golden_prod
git grep --no-index -n "\"source\": \"snapshot\"" -- tests/admin_perf/golden_prod/risk.json
```

Then the money. A book whose quote currencies are missing records every amount as `null`, and such a golden pins nothing:

```bash
python -c "import json; g='tests/admin_perf/golden_prod/'; print(json.load(open(g+'calendar_month.json'))['totals']['net_pnl_amount'], [r['realized_pnl_amount'] for r in json.load(open(g+'trades.json'))['items'][:8]])"
```

Expected: `154.64 [34.8, 120.0, 43.4, -26.04, 60.48, 60.0, 51.72, -40.0]` (measured 2026-12-31). By hand: the first row is
40.00 USD x 0.8700, the `FX_DAILY_ROWS` rate of 2026-11-04. `golden/` shows 34.88 there: it predates v205's day rate and
its tests mask those fields. `null` anywhere in this line: fix the fixture and record again before the commit.

Expected of the three greps: no line from the first two, one line from the third. A hit in the second is a wall-clock value that would
fail tomorrow: add the module that wrote it to `LAZY_MODULES`, delete the uncommitted `golden_prod/` and record again.
This is the last moment that is allowed.

- [ ] **Step 7: Commit**

```bash
python scripts/dev/testrun.py file tests/dev/test_suites.py
git add tests/admin_perf/production_mode.py tests/admin_perf/test_production_mode_goldens.py tests/admin_perf/golden_prod
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): freeze 27 admin bodies with production's switch values (V280-14)"
```
