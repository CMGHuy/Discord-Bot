# v259 Plan A — Intraday market trend: reader, gate, shadow, surfaces (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor · ui minor
**Edge:** expectancy
**Screen:** exempt (post-signal)
**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Brief:** `.superpowers/briefs/2026-11-30-v259-intraday-trend-shadow.md`
**Scope:** Plan A of two from this spec (§ Build order): Sections 1, 2, 3 and the § 4.4 live-book readback. Plan B (the `hourly` replay cadence, the pre-registration and the shot) is a later sibling v259 plan.

## Goal

The bear-regime engine (v239) labels the market once per session from daily
SPY and ^VIX bars. Inside a session the market can turn several times, and
nothing the scan decides with knows which way SPY is moving *now*, even though
the scan runs every 5 minutes. On 2026-11-27 the engine read "correction" all
day while SPY rallied, and 8 of the 9 longs it would have skipped won (one
day, an anecdote, not evidence). The spec predicts that new entries taken
against the intraday trend have lower ExpR than the rest. Removing them would
then raise pooled ExpR, with win rate no lower.

Once this plan ships, the bot reads SPY's 15-minute bars every scan and
classifies the session as Up, Down, Neutral, Unknown or Off hours. The rule:
close above session VWAP and fast EMA above slow means Up, both below means
Down, and a state counts only after two closed bars in a row. One decision
function then sits at every place the scan builds a plan: the long base lane,
the short lane, both requote rebuilds and the strategy pass. It can hold back
a new long while SPY is Down and a new short while SPY is Up. A held setup
gives back its signal confirmation, so it re-confirms on later scans and
issues on current prices once the trend is no longer against it. Open trades
and alerts already sent are never touched. Every flip and every hold is stored
and shown on the site (banner segment, today's flips, held-back list), named
in the alert and posted to the simple Discord channel, at most three posts per
session.

It ships with `INTRADAY_TREND_MODE=off`, which is byte-identical to today: the
reader is not called, nothing is fetched, stamped, counted or stored. After the
deploy, production moves to `shadow` through `mirror-prod`. In shadow nothing
is held. Every plan is stamped with what the gate *would* have done, and the
would-holds are recorded. `on` per direction stays off until Plan B's
pre-registered shot passes for that direction (§ 4.4). This plan leaves alone
the daily regime engine, open trades, issued alerts, the replay (`scan_replay`
receives no intraday input until Plan B), `gate_rejections` and the
counterfactual resolver.

Success is measured in two ways. Correctness: `off` is pinned byte-identical
on every call site, and the live base lane matches the replay base lane on
held/passed sets. Monitoring: the shadow readback reports would-hold counts
per direction, would-hold outcomes against the rest, the share of alerts
issued inside the gated window, and the Yahoo-vs-Alpaca vendor agreement
(shadow stamps count as evidence only at ≥ 95%). The readback licenses
nothing; only Plan B's shot can.

## Architecture

- **Pure reader** `swingbot/core/market/intraday_trend.py` (V259-1, V259-2): no network, store or clock. Takes naive America/New_York bar-start 15-minute bars, `now_et` and a `SessionHours`. Drops unclosed and off-session bars, trims to the last 10 sessions, then computes VWAP, EMAs, raw and confirmed states. `flips()` walks one session. Plan B calls the same functions.
- **Live input** `swingbot/core/marketdata/spy_intraday.py` (V259-3): Yahoo 15-minute SPY through `yf_safe.download`, bypassing `data_store.get_intraday`'s 4-hour gate. It converts to naive NY and memoises by the newest bar actually returned. Any failure gives None, which the reader reports as `UNKNOWN`/`stale`.
- **Pure decision** `swingbot/core/scanning/intraday_gate.py` (V259-6): `decide()` is table-driven. `IntradayContext` is one immutable snapshot per scan pass, and `stamp_plan()` writes the `entry_context["intraday_trend"]` stamp.
- **Pass wiring** `swingbot/core/scanning/intraday_scan.py` (V259-10): `context_for_pass()` runs once per scan pass, beside `regime_scan.regime_for_pass()`. It never raises, and under `off` it returns None without fetching. It writes new flips write-once, enqueuing the capped simple-channel notice in the same transaction, and loads today's prior holds. `gate_plan()` and `record_verdict()` do the DB-writing half. `qualify.py` stays pure (it only decides and stamps), so Plan B can use it in the replay.
- **Call sites:** `qualify.qualify_short_item` returns `Rejected(item, "intraday_trend", reason)` on a hold (V259-11). `short_run` covers the short lane plus its requote rebuild (V259-12). `scan_run` covers the base lane merge loop through the new branch-free `_keep_unless_held`, plus `_rebuild_item` (V259-13). `strategy_pass._emit_signal` gates before `plan_store.add` (V259-14). Holds revoke through hold-specific wrappers, never `_revoke`/`_skip_rejected_plan` (their "plan rejected" log would be wrong).
- **Storage:** Alembic `v259_001` creates the write-once `intraday_trend_flips` and `intraday_trend_holds` tables (V259-7), with repositories in V259-8 (flips) and V259-8b (holds). The holds table also carries `released` rows: the first pass after a hold in mode `on` records when the setup came free and at what entry.
- **Surfaces:** a lifecycle kind `intraday_trend` with its own simple-channel routing (V259-9); alert lines read from the plan's own stamp (V259-16); `GET /api/v1/market/intraday` (V259-17); the readback script (V259-18); Angular store, banner segment, phone pill, flips card and held-back list (V259-19..V259-22).

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-30-v259-intraday-trend-shadow_1-reader-and-input.md` | V259-1..V259-4 | pure reader, live SPY adapter, vendor agreement script |
| 2 | `2026-11-30-v259-intraday-trend-shadow_2-config-gate-storage.md` | V259-5..V259-8 | config keys and deploy doc, decision module, Alembic tables, flips repository |
| 2b | `2026-11-30-v259-intraday-trend-shadow_2b-holds-repository.md` | V259-8b | holds repository |
| 3 | `2026-11-30-v259-intraday-trend-shadow_3-notices-and-pass.md` | V259-9..V259-10b | wording, lifecycle kind and flip notices, pass wiring and hold lineage |
| 3b | `2026-11-30-v259-intraday-trend-shadow_3b-qualify-gate.md` | V259-11 | qualify gate and funnel stage |
| 4 | `2026-11-30-v259-intraday-trend-shadow_4-call-sites.md` | V259-12..V259-15 | short lane, base lane, strategy pass, live/replay parity |
| 5 | `2026-11-30-v259-intraday-trend-shadow_5-alerts-api-readback.md` | V259-16..V259-18b | alert lines, admin endpoint, shadow readback |
| 6 | `2026-11-30-v259-intraday-trend-shadow_6-frontend.md` | V259-19..V259-21b | API client and store, banner segment, phone pill, flips card |
| 6b | `2026-11-30-v259-intraday-trend-shadow_6b-held-back.md` | V259-22, V259-22b | held-back panel and mount (last task) |

## Global Constraints

- **Frozen reader constants** (spec § 1, pinned by a test; changing any is not a new idea, § 4.4): `INTERVAL` 15 min, `EMA_FAST` 9, `EMA_SLOW` 21 (on 15-minute closes, `adjust=False`), `CONFIRM_BARS` 2, `OPENING_BARS` 2, `STALE_MINUTES` 30, `HISTORY_SESSIONS` 10. Short history = fewer than `EMA_SLOW × 3` (63) closed bars.
- **No lookahead:** a bar starting at `t` is usable at `now_et` only when `t + 15 min <= now_et`, and unclosed bars are dropped before anything is computed. `classify` raises `ValueError` on a tz-aware index or a tz-aware `now_et`; only the adapter converts timezones.
- **Session hours come from `swingbot/core/market/session.py`** (`session_close`, `is_early_close`, holidays). Early closes end at 13:00 ET. Never trim by `history_store._regular_hours`, which ignores early closes.
- **Mode `off` is byte-identical** on every call site: no fetch, no reader call, no stamp, no funnel row, no table write, no notice. Each call-site task pins this with the `ARMS` pattern (`tests/scanning/test_shock_plans_byte_identical.py`, `tests/regime/test_regime_off_byte_identical.py`).
- **Longs are never downgraded by short work:** the short rule is a separate branch of `decide`, and a byte-identical long regression runs with `INTRADAY_TREND_SHORT` toggled (V259-15).
- **Funnel rows only on a hold or a would-hold** (stage `intraday_trend`). Hold reasons are `intraday_trend_down` and `intraday_trend_up`; would-hold reasons are `would_hold_down` and `would_hold_up`. An ordinary accepted item records no `intraday_trend` row.
- **Holds never go to `gate_rejections`** (`rejection_recorder.py`): that table is day-unique and feeds the counterfactual resolver.
- **Flip notices go to `config.DISCORD_CHANNEL_TRADES_SIMPLE_ID` only**, never the ops, trades or main alert channel. A blank id leaves `target_channel_id=None`, so `make_event` marks the event blocked/`destination_unresolved` (no fallback channel). The cap is 3 notices per session; the 4th flip posts one "Choppy session: N flips so far — details on the site" line; later flips post nothing. The flips key deduplicates, so a restart never reposts.
- **Notice wording (verbatim, spec § 3):** "Market turned DOWN 11:15 ET — new long alerts on hold. Alerts already sent and your resting orders are unchanged." / "Market turned UP 14:30 ET — new short alerts on hold. Alerts already sent and your resting orders are unchanged." / "Market NEUTRAL 15:00 ET — no hold. Held setups may be re-issued at new prices if they still qualify." Shadow replaces "on hold" with "would hold" and "no hold" with "would not hold".
- **Alert lines (verbatim shape):** "Intraday market: Up since 10:45 ET"; after a hold: "held back 11:20–14:35 while the market trend was down · first qualified at 142.10 · expiry counts from now". Both are read from the plan's own `entry_context["intraday_trend"]` stamp, never from today's live state. A plan without the stamp renders exactly as before.
- **Complexity < 15** for every function written or changed (`python scripts/dev/complexity_gate.py`). `_sync_run_scan` (F 94) and `build_embed` (E 33) must not get worse: new calls there are branch-free (a helper call, a keyword argument, one `sections["plan"].extend(...)`). `qualify_short_item` (B 10) and `attach_plan_v2` (C 12) have little headroom.
- **Schema discipline** (`docs/claude/schema-evolution.md`): both tables carry `doc JSONB NOT NULL DEFAULT '{}'` and `updated_at`, with promoted columns plus `PROMOTION_REASONS` (≤ 100 characters each), a `tests/db/test_unknown_field_round_trip.py` entry, a one-head Alembic test, `ROLLBACK_SAFE` text and a `docs/deploy/DEPLOY_HETZNER.md` section. Rows are write-once (`on_conflict_do_nothing`).
- **Tests that reach Postgres run `/replicate-prod-db` first** in the one shared `swing-db` container (port 56789, `.env` credentials never printed). Applies to V259-7, V259-8, V259-8b, V259-10 and V259-10b.
- **`tests/conftest.py` autouse pin** `_pin_dotenv_settings` sets `config.INTRADAY_TREND_MODE = "off"`, `INTRADAY_TREND_LONG = False` and `INTRADAY_TREND_SHORT = False` (V259-5).
- **Suites:** new Python tests go in existing directories: `tests/market/` and `tests/regime/` (suite `market-signals`), `tests/marketdata/` (`market-data`), `tests/scanning/` (`scanning`), `tests/db/` (`storage`), `tests/infra/` (`infra`), `tests/admin/test_api*.py` (`admin`), loose `tests/test_*.py` (`config`). Do not add to `tests/scripts/` (suite `tooling` sits near `max_tests`). Never raise `max_tests`.
- **UI:** every screen is designed and checked at phone (<640), tablet (640–1023) and desktop (≥1024) widths together (`frontend/src/app/ui/breakpoints.ts`, `ViewportService`), with 44 px touch targets, stated empty states and pagers per `docs/claude/ui-design.md` § Tables and pagers. Component styles live in a sibling `*.component.scss` via `styleUrl` (current repo convention).
- **Verification per task:** `python scripts/dev/testrun.py file <test>`; frontend `npx ng test --include <spec>` from `frontend/`. No task runs the full suite; CI does.
- **No version bump in any task:** `/close-out` resolves `Bump:` (bot minor · ui minor) and regenerates `version_history.json`.
- **Production `shadow` is not a plan task:** after deploy it is a `.env` change through `mirror-prod` (`python3 scripts/ops/env_set.py INTRADAY_TREND_MODE shadow`), mirrored and committed.
- Work in the plan's worktree; each task ends in its own scoped commit there. Nothing is committed on `main` by an implementer.

## Contracts

Final names and signatures. A part may add private helpers, never change these.

`swingbot/core/market/intraday_trend.py` (V259-1 creates types, constants, `session_hours`, `usable_bars`, `bar_table`; V259-2 adds `classify`, `flips`):

```python
INTERVAL = timedelta(minutes=15); EMA_FAST = 9; EMA_SLOW = 21; CONFIRM_BARS = 2
OPENING_BARS = 2; STALE_MINUTES = 30; HISTORY_SESSIONS = 10
UP, DOWN, NEUTRAL, UNKNOWN, OFF_HOURS = "UP", "DOWN", "NEUTRAL", "UNKNOWN", "OFF_HOURS"
REASON_SHORT_HISTORY, REASON_STALE, REASON_OFF_HOURS = "short_history", "stale", "off_hours"

@dataclass(frozen=True)
class SessionHours:
    day: date
    open: datetime            # naive America/New_York
    close: datetime           # naive America/New_York; 13:00 on an early close
def session_hours(day: date) -> SessionHours | None        # None when `day` is not an NYSE session

@dataclass(frozen=True)
class IntradayTrend:
    state: str                # UP | DOWN | NEUTRAL | UNKNOWN | OFF_HOURS
    since: datetime | None    # naive NY bar close the current state was confirmed
    last_bar_close: datetime | None
    vwap: float | None
    ema_fast: float | None
    ema_slow: float | None
    raw_state: str | None     # this bar's unconfirmed reading
    reason: str | None        # None, or REASON_*

@dataclass(frozen=True)
class Flip:
    at: datetime              # naive NY close of the confirming bar
    from_state: str
    to_state: str
    close: float
    vwap: float | None
    ema_fast: float
    ema_slow: float

def usable_bars(bars_15m: pd.DataFrame, *, now_et: datetime) -> pd.DataFrame
    # closed bars only, inside each session's open-close, last HISTORY_SESSIONS sessions
def bar_table(bars: pd.DataFrame) -> pd.DataFrame
    # input = usable_bars output; adds columns "session" (date), "vwap", "ema_fast", "ema_slow",
    # "raw" (raw state), "bar_no" (0-based index inside its session)
def classify(bars_15m: pd.DataFrame, *, now_et: datetime, session: SessionHours | None) -> IntradayTrend
def flips(bars_15m: pd.DataFrame, session: SessionHours) -> list[Flip]
```

`swingbot/core/marketdata/spy_intraday.py` (V259-3):

```python
SYMBOL = "SPY"; LIVE_PERIOD_DAYS = 15
def download_spy_15m(period_days: int, *, download=None) -> pd.DataFrame | None
    # naive NY bar-start DatetimeIndex, columns Open/High/Low/Close/Volume; None on any failure
def fetch_spy_15m(now_et: datetime, *, download=None) -> pd.DataFrame | None
    # memoised: re-asks only when the newest closed bar expected at now_et is newer than the newest bar memoised
def clear_memo() -> None
```

`scripts/reports/intraday_vendor_agreement.py` (V259-4):

```python
AGREEMENT_FLOOR = 0.95
@dataclass(frozen=True)
class Agreement:
    sessions: int; bars: int; agreeing: int; share: float | None; by_session: dict[str, float]
def agreement(yahoo: pd.DataFrame, store: pd.DataFrame) -> Agreement
def main(argv: list[str] | None = None) -> int   # --json PATH (required), --store PATH (default history_store root)
# JSON written: {"sessions", "bars", "agreeing", "share", "floor", "passes", "computed_at"}
```

`swingbot/config.py` (V259-5): `INTRADAY_TREND_MODE` select `off|shadow|on`, default `off`, in `_MODE_VALUES` with `_MODE_FALLBACK` `"off"`. `INTRADAY_TREND_LONG` and `INTRADAY_TREND_SHORT` are checkboxes defaulting to `"false"`, exposed as module bools. All three sit in section "Scanning & Session" and are hot-reloadable.

`swingbot/core/scanning/intraday_gate.py` (V259-6):

```python
HOLD, PASS = "HOLD", "PASS"
REASON_DOWN, REASON_UP, REASON_RELEASED = "intraday_trend_down", "intraday_trend_up", "released"
WOULD_DOWN, WOULD_UP = "would_hold_down", "would_hold_up"
STAMP_KEY = "intraday_trend"

@dataclass(frozen=True)
class Decision:
    action: str               # HOLD | PASS
    would_hold: bool          # the trend is against the direction (true for a HOLD too)
    reason: str | None        # REASON_DOWN | REASON_UP when would_hold, else None
def decide(direction: str, trend: IntradayTrend | None, mode: str, long_on: bool, short_on: bool) -> Decision

@dataclass(frozen=True)
class HoldRef:
    held_at: datetime         # aware UTC, earliest mode-"on" hold of the key this session
    entry: float
    stop: float

@dataclass(frozen=True)
class IntradayContext:
    trend: IntradayTrend | None
    mode: str                 # "shadow" | "on" (never built under "off")
    long_on: bool
    short_on: bool
    now: datetime             # aware UTC, the scan pass time
    session_date: date | None
    prior_holds: Mapping[tuple[str, str, str], HoldRef] = field(default_factory=dict)

def hold_key(plan) -> tuple[str, str, str]                 # (ticker, direction, strategy)
def decide_for(plan, ctx: IntradayContext | None) -> Decision   # ctx None -> PASS, would_hold False
def stamp_plan(plan, ctx: IntradayContext | None, decision: Decision) -> None
    # ctx None -> no-op. Else entry_context[STAMP_KEY] = {"state", "since" (naive-NY ISO | None),
    #   "would_hold", "vwap", "ema_fast", "ema_slow"} plus, when decision is PASS and
    #   hold_key(plan) in ctx.prior_holds: "first_held_at" (UTC ISO), "first_entry",
    #   "first_stop", "released_at" (ctx.now UTC ISO)
def funnel_reason(decision: Decision) -> str | None         # HOLD -> reason; would-hold PASS -> WOULD_*; else None
```

`swingbot/core/db/` (V259-7, V259-8):

```text
intraday_trend_flips  PK (session_date, flipped_at)
  session_date date, flipped_at timestamptz, from_state text, to_state text, spy_close double,
  vwap double NULL, ema_fast double, ema_slow double, computed_at timestamptz, doc jsonb, updated_at timestamptz
  CHECK from_state/to_state IN ('UP','DOWN','NEUTRAL')
intraday_trend_holds  PK (session_date, ticker, direction, strategy, horizon, held_at)
  session_date date, held_at timestamptz, ticker text, direction text, strategy text, horizon text,
  reason text, mode text, sector text NULL, entry double, stop double, computed_at timestamptz, doc, updated_at
  CHECK reason IN ('intraday_trend_down','intraday_trend_up','released'); mode IN ('shadow','on');
        direction IN ('bullish','bearish')
Alembic revision "v259_001", down_revision "v239_001", file versions/v259_001_intraday_trend.py
```

```python
# swingbot/core/db/repositories/intraday_trend.py
class IntradayFlipsRepository(Repository):
    def insert_flip(self, row: dict, *, notice_for: Callable[[int], dict | None] | None = None, conn=None) -> bool
        # write-once; on a won insert counts today's rows (this one included) = n and enqueues notice_for(n)
        # when it returns an event, in the same transaction
    def flips_on(self, day: date) -> list[dict]             # ordered by flipped_at
class IntradayHoldsRepository(Repository):
    def insert(self, row: dict, *, conn=None) -> bool        # write-once
    def holds_on(self, day: date) -> list[dict]             # ordered by held_at
def intraday_flips_repo() -> IntradayFlipsRepository
def intraday_holds_repo() -> IntradayHoldsRepository
# row dict keys = the table's column names minus doc/updated_at
```

Notices (V259-9):

```python
# swingbot/core/infra/lifecycle_events.py
KINDS = (..., "bear_regime", "intraday_trend")              # appended last; validator in _STATUS_VALIDATORS
# swingbot/core/scanning/intraday_notices.py
KIND = "intraday_trend"; NOTICE_CAP = 3
def payload(flip_row: dict, *, mode: str, count: int) -> dict | None
    # None when count > NOTICE_CAP + 1; keys: occurred_at (aware ISO), session_date, flipped_at,
    # from_state, to_state, mode, count, choppy (count == NOTICE_CAP + 1), spy_close
def notice_event(payload: dict, *, session_date: str) -> dict
    # transition_id f"intraday_trend:{session_date}:{payload['flipped_at']}", target = DISCORD_CHANNEL_TRADES_SIMPLE_ID or None
def notice_for(flip_row: dict, *, mode: str) -> Callable[[int], dict | None]
def build_intraday_embed(event: dict) -> discord.Embed
# swingbot/core/presentation/intraday_text.py
def et_clock(iso: str) -> str                              # "11:15 ET"
def notice_line(payload: Mapping) -> str
def alert_line(stamp: Mapping | None) -> str | None        # "Intraday market: Up since 10:45 ET"
def held_line(stamp: Mapping | None) -> str | None         # None unless first_held_at present
```

`swingbot/core/scanning/intraday_scan.py` (V259-10):

```python
def intraday_mode() -> str                                 # normalised config.INTRADAY_TREND_MODE; unknown -> "off"
def context_for_pass(now: datetime | None = None, *, fetch=None, flips_repo=None,
                     holds_repo=None) -> IntradayContext | None
    # None under off (no fetch); never raises; trend None/UNKNOWN on fetch failure
def gate_plan(plan, ctx: IntradayContext | None, *, sector: str | None, repo=None) -> Decision
    # decide_for + stamp_plan + hold/would-hold/release row; ctx None -> PASS with no side effect
def record_verdict(verdict, ctx: IntradayContext | None, *, sector_of: Mapping) -> bool
    # the DB half for a qualify verdict: Rejected("intraday_trend") -> hold row; Accepted with
    # item.intraday_decision.would_hold -> shadow row; Accepted PASS with a prior hold -> released row
```

Call sites (V259-11..V259-14):

```python
# swingbot/core/scanning/short_funnel.py
STAGES = ("candidate", "aligned", "scenario", "geometry", "confidence",
          "rs", "plan", "intraday_trend", "trade_decision", "dedup", "send")
# swingbot/core/scanning/qualify.py
QualifyContext.intraday: IntradayContext | None = None     # last field
def _revoke_hold(item, context: QualifyContext) -> None    # hold log line + revoke_confirmation
# qualify_short_item sets item.intraday_decision (Decision) when context.intraday is not None;
# a HOLD returns Rejected(item, "intraday_trend", decision.reason)
# swingbot/core/scanning/short_run.py
_lane_state(...)["intraday"]; _bare_context(frames, shock_state=None, regime_day=None, intraday=None)
# swingbot/core/scanning/scan_run.py
def _revoke_hold(item, require_confirmation: bool) -> None
def _keep_unless_held(scan_items: list, item, intraday, *, funnel, require_confirmation: bool,
                      sector_of: Mapping) -> None
_rebuild_item(..., intraday=None); _maybe_run_strategy_pass(..., intraday=None)
# swingbot/core/scanning/strategy_pass.py
run_strategy_pass(..., intraday=None, sector_of=None); _PassDeps.intraday, _PassDeps.sector_of
PassResult.intraday_held: int = 0
```

`GET /api/v1/market/intraday` (V259-17, `swingbot/admin/api_v1/intraday_trend.py`, `intraday_payload(now=None, *, flips_repo=None, holds_repo=None) -> dict`):

```json
{"mode": "off|shadow|on",
 "session": {"date": "YYYY-MM-DD", "open": "<iso>", "close": "<iso>", "early_close": false},
 "state": {"state": "UP|DOWN|NEUTRAL|OFF_HOURS", "since": "<iso>|null"},
 "flips": [{"flipped_at": "<iso>", "from_state": "", "to_state": "", "spy_close": 0.0,
            "vwap": null, "ema_fast": 0.0, "ema_slow": 0.0}],
 "holds": [{"ticker": "", "direction": "bullish|bearish", "strategy": "", "horizon": "",
            "sector": null, "mode": "shadow|on", "reason": "intraday_trend_down|intraday_trend_up",
            "first_held_at": "<iso>", "last_held_at": "<iso>", "first_entry": 0.0, "first_stop": 0.0,
            "released_at": null, "released_entry": null}]}
```

Off: `{"mode": "off", "session": null, "state": null, "flips": [], "holds": []}`. `session` is null on a non-session day. `state` is derived: `OFF_HOURS` outside the session, else the `to_state` of today's last flip (with `since` = its `flipped_at`), else `NEUTRAL` with `since` null. Holds are grouped per (ticker, direction, strategy, horizon): first and last hold row, first entry and stop, and the earliest `released` row after the first hold.

Frontend (V259-19..V259-22):

```ts
// frontend/src/app/api/models.ts
export type IntradayStateName = 'UP' | 'DOWN' | 'NEUTRAL' | 'OFF_HOURS';
export interface IntradaySession { date: string; open: string; close: string; early_close: boolean; }
export interface IntradayState { state: IntradayStateName; since: string | null; }
export interface IntradayFlip { flipped_at: string; from_state: string; to_state: string; spy_close: number;
  vwap: number | null; ema_fast: number; ema_slow: number; }
export interface IntradayHold { ticker: string; direction: 'bullish' | 'bearish'; strategy: string; horizon: string;
  sector: string | null; mode: 'shadow' | 'on'; reason: string; first_held_at: string; last_held_at: string;
  first_entry: number; first_stop: number; released_at: string | null; released_entry: number | null; }
export interface IntradayResponse { mode: 'off' | 'shadow' | 'on'; session: IntradaySession | null;
  state: IntradayState | null; flips: IntradayFlip[]; holds: IntradayHold[]; }
// api-client.ts: marketIntraday(): Observable<IntradayResponse>   (GET `${base}/market/intraday`)
// stores/intraday-trend.store.ts: IntradayTrendStore { response, status ('loading'|'ready'|'error'),
//   segment: Signal<IntradaySegment | null>, flips: Signal<IntradayFlip[]>, holds: Signal<IntradayHold[]>,
//   shadow: Signal<boolean>, refresh(): void }
export interface IntradaySegment { label: 'Up' | 'Down' | 'Neutral' | 'Off hours' | 'No data';
  since: string | null /* "11:15 ET" */; tone: 'pos' | 'neg' | 'muted'; text: string /* "Intraday: Down since 11:15 ET" */;
  arrow: '↑' | '↓' | '→' | '·'; }
// selectors: sb-intraday-pill (shell/intraday-pill.ts), sb-intraday-flips
//   (workspaces/dashboard/panels/intraday-flips.ts), sb-held-back (workspaces/dashboard/panels/held-back.ts)
```

The store's `segment` is null when `mode` is `off` or the request is still loading, or failed. The banner shows the intraday segment whenever `segment` is not null, including on days the daily regime part is hidden (NORMAL).

## Parallelisation

Disjoint files and no contract dependency make tasks parallel. Every edge
below is sequential, with its reason.

- **V259-1 → V259-2:** same file (`intraday_trend.py`); `classify` builds on `bar_table`.
- **V259-3** has no dependency (it only returns a DataFrame); it runs in parallel with V259-1/V259-2.
- **V259-4 after V259-2 and V259-3:** it calls `classify` and `download_spy_15m`.
- **V259-5** has no dependency; it runs in parallel with part 1.
- **V259-6 after V259-2:** it consumes `IntradayTrend` and the state constants.
- **V259-7 → V259-8:** the repositories need the registered tables.
- **V259-8 → V259-8b:** same module and test file; the holds repository reuses V259-8's row checks. **V259-8b before V259-9, V259-10 and V259-17** (V259-10 and V259-17 need the holds repository).
- **V259-9 after V259-2** (state names). **V259-9 → V259-9b:** V259-9b imports `intraday_text`. **V259-9b after V259-8** (its tests drive `notice_for` through `insert_flip`). Neither shares a file with V259-6/V259-7.
- **V259-10 after V259-3, V259-5, V259-6, V259-8, V259-9b:** it composes all of them. **V259-10 → V259-10b** (same files); V259-10b also needs V259-8b.
- **V259-11 after V259-6:** `qualify.py` imports `intraday_gate`; it also edits `short_funnel.py` and `tests/scanning/test_short_funnel.py`.
- **V259-12 after V259-10b and V259-11:** `short_run.py` uses `intraday_scan` and the qualify gate.
- **V259-13 after V259-10b and V259-11:** `scan_run.py` uses `intraday_scan` and the new funnel stage. It shares no file with V259-12, so they run in parallel.
- **V259-13 → V259-13b** (same files).
- **V259-14 after V259-13b:** both edit `scan_run.py` (`_maybe_run_strategy_pass` signature).
- **V259-15 after V259-12 and V259-13b:** the parity test drives both lanes.
- **V259-16 after V259-6 and V259-9:** it reads the stamp shape and calls `intraday_text`.
- **V259-17 after V259-2, V259-8, V259-8b and V259-10:** it uses `session_hours`, the repositories and `intraday_scan.intraday_mode`. **V259-17 → V259-17b** (same files).
- **V259-18 after V259-6:** it reads the stamp shape. **V259-18 → V259-18b** (same files); **V259-18b after V259-4** (reads the agreement JSON, imports `AGREEMENT_FLOOR`).
- **V259-19's real dependency is V259-17b** (the endpoint); the contract alone lets it start earlier.
- **V259-19** depends only on the endpoint contract above (fixed here), so it may start once the ledger exists.
- **V259-20 and V259-21 after V259-19**, in parallel (disjoint files: shell vs dashboard panels). **V259-20 → V259-20b** and **V259-21 → V259-21b**; 20/20b and 21/21b stay parallel to each other.
- **V259-22 after V259-21:** both edit `panels/panel-help.ts` and its spec. **V259-22b after V259-22 and V259-21b:** both edit `dashboard.ts` and its spec.

## Task ledger

| ID | Title | Part | Model | Files (C = create, M = modify) | Creates for later tasks |
|---|---|---|---|---|---|
| V259-1 | Reader bars: constants, session hours, usable bars, VWAP, EMAs, raw states | 1 | opus | C `swingbot/core/market/intraday_trend.py`, C `tests/market/test_intraday_trend_bars.py` | constants, `SessionHours`, `session_hours`, `IntradayTrend`, `Flip`, `usable_bars`, `bar_table` |
| V259-2 | Reader states: `classify` and `flips` | 1 | opus | M `swingbot/core/market/intraday_trend.py`, C `tests/market/test_intraday_trend_classify.py` | `classify`, `flips` |
| V259-3 | Live SPY 15-minute adapter | 1 | sonnet | C `swingbot/core/marketdata/spy_intraday.py`, C `tests/marketdata/test_spy_intraday.py` | `download_spy_15m`, `fetch_spy_15m`, `clear_memo` |
| V259-4 | Vendor agreement script (Yahoo vs v162 store) | 1 | sonnet | C `scripts/reports/intraday_vendor_agreement.py`, C `tests/regime/test_intraday_vendor_agreement.py` | `Agreement`, `agreement`, JSON shape, `AGREEMENT_FLOOR` |
| V259-5 | Config keys, `.env.example`, test pin, deploy doc | 2 | haiku | M `swingbot/config.py`, M `.env.example`, M `tests/conftest.py`, C `tests/test_config_v259_keys.py`, M `docs/deploy/DEPLOY_HETZNER.md` | `config.INTRADAY_TREND_MODE`, `INTRADAY_TREND_LONG`, `INTRADAY_TREND_SHORT` |
| V259-6 | Decision module: `decide`, context, stamp | 2 | sonnet | C `swingbot/core/scanning/intraday_gate.py`, C `tests/scanning/test_intraday_gate.py` | `Decision`, `decide`, `HoldRef`, `IntradayContext`, `hold_key`, `decide_for`, `stamp_plan`, `funnel_reason`, reason constants |
| V259-7 | Alembic `v259_001`: flips and holds tables | 2 | opus | C `swingbot/core/db/migrations/versions/v259_001_intraday_trend.py`, M `swingbot/core/db/schema.py`, M `tests/db/test_unknown_field_round_trip.py`, C `tests/db/test_v259_intraday_trend_schema.py` | tables `intraday_trend_flips`, `intraday_trend_holds` |
| V259-8 | Flips repository and shared row checks | 2 | sonnet | C `swingbot/core/db/repositories/intraday_trend.py`, C `tests/db/test_intraday_trend_repository.py` | `IntradayFlipsRepository`, `intraday_flips_repo` |
| V259-8b | Holds repository | 2b | sonnet | M `swingbot/core/db/repositories/intraday_trend.py`, M `tests/db/test_intraday_trend_repository.py` | `IntradayHoldsRepository`, `intraday_holds_repo` |
| V259-9 | Intraday wording module | 3 | sonnet | C `swingbot/core/presentation/intraday_text.py`, C `tests/scanning/test_intraday_text.py` | `et_clock`, `notice_line`, `alert_line`, `held_line(stamp, *, direction=None)`, `LABELS` |
| V259-9b | Lifecycle kind, notice payload/event/embed, renderer | 3 | opus | M `swingbot/core/infra/lifecycle_events.py`, M `swingbot/core/scanning/lifecycle_notifications.py`, C `swingbot/core/scanning/intraday_notices.py`, M `tests/infra/test_lifecycle_events_market_shock.py`, M `tests/infra/test_lifecycle_events_bear_regime.py`, C `tests/infra/test_lifecycle_events_intraday_trend.py`, C `tests/scanning/test_intraday_notices.py` | `KIND`, `NOTICE_CAP`, `payload`, `notice_event`, `notice_for`, `build_intraday_embed`, `lifecycle_events.INTRADAY_STATES`, `lifecycle_events.INTRADAY_MODES` |
| V259-10 | Pass wiring: `intraday_mode`, `context_for_pass`, flips writer | 3 | opus | C `swingbot/core/scanning/intraday_scan.py`, C `tests/scanning/test_intraday_scan.py` | `intraday_mode`, `context_for_pass` |
| V259-10b | Hold lineage: prior holds, `gate_plan`, `record_verdict` | 3 | opus | M `swingbot/core/scanning/intraday_scan.py`, M `tests/scanning/test_intraday_scan.py` | `gate_plan`, `record_verdict`, `STAGE`, prior holds in `context_for_pass` |
| V259-11 | Qualify gate, hold revoke, funnel stage | 3b | opus | M `swingbot/core/scanning/qualify.py`, M `swingbot/core/scanning/short_funnel.py`, M `tests/scanning/test_short_funnel.py`, M `tests/scanning/test_shock_short_lane.py`, M `tests/regime/test_regime_stamp.py`, C `tests/scanning/test_intraday_qualify.py` | `QualifyContext.intraday`, `qualify._revoke_hold`, `item.intraday_decision`, stage `intraday_trend` |
| V259-12 | Short lane and short requote wiring | 4 | opus | M `swingbot/core/scanning/short_run.py`, C `tests/scanning/test_intraday_short_lane.py` | `_lane_state()["intraday"]`, `_bare_context(..., intraday=None)` |
| V259-13 | Base lane merge loop: `_keep_unless_held` and the pass snapshot | 4 | opus | M `swingbot/core/scanning/scan_run.py`, C `tests/scanning/test_intraday_base_lane.py` | `scan_run._keep_unless_held`, `scan_run._revoke_hold`, the `_sync_run_scan` local `intraday` |
| V259-13b | Base lane requote: `_rebuild_item` gate and pass threading | 4 | opus | M `swingbot/core/scanning/scan_run.py`, M `tests/scanning/test_intraday_base_lane.py` | `_rebuild_item(intraday=, sector_of=)`, `_maybe_run_strategy_pass(intraday=)` |
| V259-14 | Strategy pass gate | 4 | sonnet | M `swingbot/core/scanning/strategy_pass.py`, M `swingbot/core/scanning/scan_run.py`, C `tests/scanning/test_intraday_strategy_pass.py` | `run_strategy_pass(intraday=, sector_of=)`, `PassResult.intraday_held` |
| V259-15 | Live/replay base-lane parity and short-toggle long pin | 4 | sonnet | C `tests/scanning/test_intraday_live_replay_parity.py` | none |
| V259-16 | Alert embed intraday lines | 5 | sonnet | M `swingbot/core/scanning/alert_embeds.py`, C `tests/scanning/test_intraday_alert_lines.py` | `alert_embeds.intraday_fields` |
| V259-17 | Intraday payload: derived state, flips, holds per setup | 5 | sonnet | C `swingbot/admin/api_v1/intraday_trend.py`, C `tests/admin/test_api_v1_intraday_trend.py` | `intraday_payload`, `_utc_now` |
| V259-17b | Route `GET /market/intraday`, registration and access row | 5 | sonnet | M `swingbot/admin/api_v1/intraday_trend.py`, M `swingbot/admin/api_v1/__init__.py`, M `tests/admin/access_expectations.py`, M `tests/admin/test_api_v1_intraday_trend.py` | the endpoint |
| V259-18 | Shadow readback report: gated window and would-hold outcomes | 5 | sonnet | C `scripts/reports/intraday_trend_shadow_report.py`, C `tests/regime/test_intraday_trend_shadow_report.py` | none |
| V259-18b | Shadow readback: vendor agreement verdict | 5 | sonnet | M `scripts/reports/intraday_trend_shadow_report.py`, M `tests/regime/test_intraday_trend_shadow_report.py` | none |
| V259-19 | Frontend API models, client and `IntradayTrendStore` | 6 | sonnet | M `frontend/src/app/api/models.ts`, M `frontend/src/app/api/api-client.ts`, M `frontend/src/app/api/api-client.spec.ts`, C `frontend/src/app/stores/intraday-trend.store.ts`, C `frontend/src/app/stores/intraday-trend.fixture.ts`, C `frontend/src/app/stores/intraday-trend.store.spec.ts` | `IntradayResponse` types, `marketIntraday()`, `IntradayTrendStore` (incl. `enabled`), `IntradaySegment`, `etClock`, `intradaySegment` |
| V259-20 | Regime banner intraday segment | 6 | sonnet | M `frontend/src/app/shell/regime-banner.ts`, M `frontend/src/app/shell/regime-banner.component.scss`, M `frontend/src/app/shell/regime-banner.spec.ts` | none (`.intraday-seg` only) |
| V259-20b | Phone intraday pill in the top bar | 6 | sonnet | C `frontend/src/app/shell/intraday-pill.ts`, C `frontend/src/app/shell/intraday-pill.component.scss`, C `frontend/src/app/shell/intraday-pill.spec.ts`, M `frontend/src/app/shell/shell.html`, M `frontend/src/app/shell/shell.ts`, M `frontend/src/app/shell/shell.spec.ts` | `sb-intraday-pill` |
| V259-21 | "Today's flips" panel component | 6 | sonnet | C `frontend/src/app/workspaces/dashboard/panels/intraday-flips.ts`, C `frontend/src/app/workspaces/dashboard/panels/intraday-flips.component.scss`, C `frontend/src/app/workspaces/dashboard/panels/intraday-flips.spec.ts`, M `frontend/src/app/workspaces/dashboard/panels/panel-help.ts`, M `frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts` | `sb-intraday-flips`, `flipRow`, `flipsEmptyText` |
| V259-21b | Mount Today's flips on the dashboard | 6 | sonnet | M `frontend/src/app/workspaces/dashboard/dashboard.ts`, M `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` | `Dashboard.intraday`, `intradayShown`, `intradayError` |
| V259-22 | "Held back today" panel with pager | 6b | sonnet | C `frontend/src/app/workspaces/dashboard/panels/held-back.ts`, C `frontend/src/app/workspaces/dashboard/panels/held-back.component.scss`, C `frontend/src/app/workspaces/dashboard/panels/held-back.spec.ts`, M `frontend/src/app/workspaces/dashboard/panels/panel-help.ts`, M `frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts` | `sb-held-back`, `heldRow`, `heldThen` |
| V259-22b | Mount Held back today on the dashboard; plan's last task (three-width check, pipeline is the gate) | 6b | sonnet | M `frontend/src/app/workspaces/dashboard/dashboard.ts`, M `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` | none |

## Context refs

```text
V259-1 | part: 1 | code: +swingbot/core/market/intraday_trend.py, +tests/market/test_intraday_trend_bars.py, swingbot/core/market/session.py::session_close, swingbot/core/market/session.py::RTH_OPEN, swingbot/core/market/session.py::NYSE_HOLIDAYS, swingbot/core/market/bear_regime.py | spec: Section 1 — The intraday trend reader; Testing | needs: -
V259-2 | part: 1 | code: swingbot/core/market/intraday_trend.py, +tests/market/test_intraday_trend_classify.py, tests/market/test_intraday_trend_bars.py | spec: Section 1 — The intraday trend reader; Testing | needs: V259-1
V259-3 | part: 1 | code: +swingbot/core/marketdata/spy_intraday.py, +tests/marketdata/test_spy_intraday.py, swingbot/core/marketdata/yf_safe.py::download, swingbot/core/marketdata/data_store.py::get_intraday, swingbot/core/market/session.py::session_close | spec: Live input | needs: -
V259-4 | part: 1 | code: +scripts/reports/intraday_vendor_agreement.py, +tests/regime/test_intraday_vendor_agreement.py, swingbot/core/market/intraday_trend.py, swingbot/core/marketdata/spy_intraday.py::download_spy_15m, swingbot/core/marketdata/history_store.py::store_root, swingbot/core/marketdata/data_store.py::safe_symbol, scripts/reports/regime_shadow_report.py | spec: Live input; 4.2 Universe, data and instrument | needs: V259-2, V259-3
V259-5 | part: 2 | code: swingbot/config.py::_MODE_VALUES, swingbot/config.py::_MODE_FALLBACK, .env.example, tests/conftest.py::_pin_dotenv_settings, +tests/test_config_v259_keys.py, docs/deploy/DEPLOY_HETZNER.md | spec: Section 2 — The gate | needs: -
V259-6 | part: 2 | code: +swingbot/core/scanning/intraday_gate.py, +tests/scanning/test_intraday_gate.py, swingbot/core/market/intraday_trend.py::IntradayTrend, swingbot/core/planning/params.py::regime_asof, swingbot/core/planning/params.py::_merge_regime | spec: Section 2 — The gate; Testing | needs: V259-1, V259-2
V259-7 | part: 2 | code: +swingbot/core/db/migrations/versions/v259_001_intraday_trend.py, swingbot/core/db/schema.py::+intraday_trend_flips, swingbot/core/db/schema.py::+intraday_trend_holds, swingbot/core/db/schema.py::market_regime_days, swingbot/core/db/schema.py::PROMOTION_REASONS, tests/db/test_unknown_field_round_trip.py::NOT_REPOSITORY_BACKED, +tests/db/test_v259_intraday_trend_schema.py, swingbot/core/db/migrations/versions/v239_001_market_regime.py | spec: Section 3 — What the partner sees | needs: -
V259-8 | part: 2 | code: +swingbot/core/db/repositories/intraday_trend.py, +tests/db/test_intraday_trend_repository.py, swingbot/core/db/repositories/market_regime.py, swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository.enqueue, swingbot/core/db/schema.py::intraday_trend_flips | spec: Section 3 — What the partner sees | needs: V259-7
V259-8b | part: 2b | code: swingbot/core/db/repositories/intraday_trend.py, tests/db/test_intraday_trend_repository.py, swingbot/core/db/schema.py::intraday_trend_holds | spec: Section 3 — What the partner sees | needs: V259-7, V259-8
V259-9 | part: 3 | code: +swingbot/core/presentation/intraday_text.py, +tests/scanning/test_intraday_text.py, swingbot/core/presentation/regime_text.py, swingbot/core/market/session.py::US_MARKET_TZ | spec: Section 3 — What the partner sees | needs: V259-2
V259-9b | part: 3 | code: swingbot/core/infra/lifecycle_events.py::KINDS, swingbot/core/infra/lifecycle_events.py::_STATUS_VALIDATORS, swingbot/core/infra/lifecycle_events.py::+INTRADAY_STATES, swingbot/core/infra/lifecycle_events.py::+INTRADAY_MODES, swingbot/core/infra/lifecycle_events.py::+_validate_intraday_flip, swingbot/core/infra/lifecycle_events.py::+_validate_intraday_payload, swingbot/core/scanning/lifecycle_notifications.py::_STATUS_RENDERERS, +swingbot/core/scanning/intraday_notices.py, swingbot/core/scanning/regime_notices.py, tests/infra/test_lifecycle_events_market_shock.py::+test_kinds_list_every_queue_kind_in_order, tests/infra/test_lifecycle_events_bear_regime.py::+test_kinds_gain_bear_regime_before_intraday_trend, +tests/infra/test_lifecycle_events_intraday_trend.py, +tests/scanning/test_intraday_notices.py | spec: Section 3 — What the partner sees | needs: V259-8, V259-9
V259-10 | part: 3 | code: +swingbot/core/scanning/intraday_scan.py, +tests/scanning/test_intraday_scan.py, swingbot/core/scanning/regime_scan.py, swingbot/core/marketdata/spy_intraday.py::fetch_spy_15m, swingbot/core/scanning/intraday_gate.py::IntradayContext, swingbot/core/scanning/intraday_notices.py::notice_for | spec: Live input; Section 2 — The gate; Section 3 — What the partner sees | needs: V259-2, V259-3, V259-5, V259-6, V259-8, V259-9b
V259-10b | part: 3 | code: swingbot/core/scanning/intraday_scan.py, tests/scanning/test_intraday_scan.py, swingbot/core/scanning/intraday_gate.py::decide_for, swingbot/core/scanning/intraday_gate.py::stamp_plan, swingbot/core/scanning/intraday_gate.py::hold_key, swingbot/core/db/repositories/intraday_trend.py | spec: Section 2 — The gate; Section 3 — What the partner sees | needs: V259-6, V259-8b, V259-10
V259-11 | part: 3b | code: swingbot/core/scanning/qualify.py::QualifyContext, swingbot/core/scanning/qualify.py::qualify_short_item, swingbot/core/scanning/qualify.py::_FUNNEL_STAGES, swingbot/core/scanning/qualify.py::record_verdict, swingbot/core/scanning/qualify.py::+_intraday_hold, swingbot/core/scanning/qualify.py::+_revoke_hold, swingbot/core/scanning/qualify.py::+_record_reached, swingbot/core/scanning/short_funnel.py::STAGES, tests/scanning/test_short_funnel.py::test_stable_stage_names_and_serialisable_keys, tests/scanning/test_short_funnel.py::+test_the_intraday_trend_stage_is_recorded_with_its_reason, +tests/scanning/test_intraday_qualify.py, tests/scanning/test_short_qualify.py, tests/scanning/test_shock_short_lane.py, tests/regime/test_regime_stamp.py, swingbot/core/infra/state.py::StateStore.revoke_confirmation | spec: Section 2 — The gate; 4.3 The funnel, stage by stage | needs: V259-1, V259-6
V259-12 | part: 4 | code: swingbot/core/scanning/short_run.py::_lane_state, swingbot/core/scanning/short_run.py::_bare_context, swingbot/core/scanning/short_run.py::_qualify_context, swingbot/core/scanning/short_run.py::_qualified_items, swingbot/core/scanning/short_run.py::_rebuild_fn, +tests/scanning/test_intraday_short_lane.py, swingbot/core/scanning/intraday_scan.py::context_for_pass | spec: Section 2 — The gate | needs: V259-10, V259-10b, V259-11
V259-13 | part: 4 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::+_keep_unless_held, swingbot/core/scanning/scan_run.py::+_revoke_hold, swingbot/core/scanning/scan_run.py::+_intraday_decision, +tests/scanning/test_intraday_base_lane.py, swingbot/core/scanning/intraday_scan.py::gate_plan | spec: Section 2 — The gate; 4.3 The funnel, stage by stage | needs: V259-6, V259-10, V259-10b, V259-11
V259-13b | part: 4 | code: swingbot/core/scanning/scan_run.py::_rebuild_item, swingbot/core/scanning/scan_run.py::+_gate_rebuilt, swingbot/core/scanning/scan_run.py::_revoke_cluster_siblings, swingbot/core/scanning/scan_run.py::_maybe_run_strategy_pass, tests/scanning/test_intraday_base_lane.py::+test_a_requote_hold_revokes_the_item_and_its_siblings | spec: Section 2 — The gate | needs: V259-13
V259-14 | part: 4 | code: swingbot/core/scanning/strategy_pass.py::run_strategy_pass, swingbot/core/scanning/strategy_pass.py::_PassDeps, swingbot/core/scanning/strategy_pass.py::PassResult, swingbot/core/scanning/scan_run.py::_maybe_run_strategy_pass, +tests/scanning/test_intraday_strategy_pass.py | spec: Section 2 — The gate | needs: V259-10b, V259-13b
V259-15 | part: 4 | code: +tests/scanning/test_intraday_live_replay_parity.py, tests/scanning/test_atr_band_live_replay_parity.py, swingbot/core/scanning/scan_replay.py::_qualify_context, swingbot/core/scanning/scan_replay.py::_qualified, swingbot/core/scanning/outlook_run.py::_context | spec: Section 2 — The gate; Testing | needs: V259-11, V259-12, V259-13b
V259-16 | part: 5 | code: swingbot/core/scanning/alert_embeds.py::regime_fields, swingbot/core/scanning/alert_embeds.py::_add_regime_field, swingbot/core/scanning/alert_embeds.py::build_strategy_alert_embed, swingbot/core/scanning/alert_embeds.py::build_strategy_simple_embed, swingbot/core/scanning/alert_embeds.py::build_simple_alert, swingbot/core/scanning/alert_embeds.py::+intraday_fields, +tests/scanning/test_intraday_alert_lines.py, swingbot/core/presentation/intraday_text.py::alert_line, swingbot/core/presentation/intraday_text.py::held_line | spec: Section 3 — What the partner sees | needs: V259-6, V259-9
V259-17 | part: 5 | code: +swingbot/admin/api_v1/intraday_trend.py, +tests/admin/test_api_v1_intraday_trend.py, swingbot/admin/api_v1/market_regime.py, swingbot/core/market/intraday_trend.py::session_hours, swingbot/core/market/session.py::is_early_close, swingbot/core/db/repositories/intraday_trend.py, swingbot/core/scanning/intraday_scan.py::intraday_mode | spec: Section 3 — What the partner sees | needs: V259-1, V259-8, V259-8b, V259-10
V259-17b | part: 5 | code: swingbot/admin/api_v1/intraday_trend.py, swingbot/admin/api_v1/__init__.py::register, tests/admin/access_expectations.py, tests/admin/test_api_v1_intraday_trend.py, tests/admin/test_api_v1_market_regime.py | spec: Section 3 — What the partner sees | needs: V259-17
V259-18 | part: 5 | code: +scripts/reports/intraday_trend_shadow_report.py, +tests/regime/test_intraday_trend_shadow_report.py, scripts/reports/regime_shadow_report.py, tests/regime/test_regime_shadow_report.py, swingbot/core/scanning/intraday_gate.py::STAMP_KEY | spec: 4.4 Outcome | needs: V259-6
V259-18b | part: 5 | code: scripts/reports/intraday_trend_shadow_report.py, tests/regime/test_intraday_trend_shadow_report.py, scripts/reports/intraday_vendor_agreement.py | spec: 4.4 Outcome; Live input | needs: V259-4, V259-18
V259-19 | part: 6 | code: frontend/src/app/api/models.ts::RegimeResponse, frontend/src/app/api/api-client.ts::marketRegime, frontend/src/app/api/api-client.spec.ts, +frontend/src/app/stores/intraday-trend.store.ts, +frontend/src/app/stores/intraday-trend.fixture.ts, +frontend/src/app/stores/intraday-trend.store.spec.ts, frontend/src/app/stores/regime.store.ts, frontend/src/app/stores/regime.store.spec.ts | spec: Section 3 — What the partner sees | needs: V259-17
V259-20 | part: 6 | code: frontend/src/app/shell/regime-banner.ts, frontend/src/app/shell/regime-banner.component.scss, frontend/src/app/shell/regime-banner.spec.ts | spec: Section 3 — What the partner sees | needs: V259-19
V259-20b | part: 6 | code: +frontend/src/app/shell/intraday-pill.ts, +frontend/src/app/shell/intraday-pill.component.scss, +frontend/src/app/shell/intraday-pill.spec.ts, frontend/src/app/shell/shell.html, frontend/src/app/shell/shell.ts, frontend/src/app/shell/shell.spec.ts, frontend/src/app/shell/shock-pill.ts | spec: Section 3 — What the partner sees | needs: V259-19, V259-20
V259-21 | part: 6 | code: +frontend/src/app/workspaces/dashboard/panels/intraday-flips.ts, +frontend/src/app/workspaces/dashboard/panels/intraday-flips.component.scss, +frontend/src/app/workspaces/dashboard/panels/intraday-flips.spec.ts, frontend/src/app/workspaces/dashboard/panels/panel-help.ts, frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts, frontend/src/app/workspaces/dashboard/panels/market-movers.ts | spec: Section 3 — What the partner sees | needs: V259-19
V259-21b | part: 6 | code: frontend/src/app/workspaces/dashboard/dashboard.ts, frontend/src/app/workspaces/dashboard/dashboard.spec.ts | spec: Section 3 — What the partner sees | needs: V259-19, V259-21
V259-22 | part: 6b | code: +frontend/src/app/workspaces/dashboard/panels/held-back.ts, +frontend/src/app/workspaces/dashboard/panels/held-back.component.scss, +frontend/src/app/workspaces/dashboard/panels/held-back.spec.ts, frontend/src/app/workspaces/dashboard/panels/panel-help.ts, frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts, frontend/src/app/workspaces/analytics/tabs/override-fidelity-panel.ts, frontend/src/app/ui/data-table/client-page.ts | spec: Section 3 — What the partner sees | needs: V259-19, V259-21
V259-22b | part: 6b | code: frontend/src/app/workspaces/dashboard/dashboard.ts, frontend/src/app/workspaces/dashboard/dashboard.spec.ts | spec: Section 3 — What the partner sees | needs: V259-21b, V259-22
```

## Spec coverage

| Spec section | Tasks |
|---|---|
| § 1 reader, rules 1–9, frozen constants, `flips` | V259-1, V259-2 |
| § 1 live input (Yahoo, tz, memo, failure, revisions) | V259-3 (fetch), V259-10 (write-once flips under a revised bar) |
| § 1 vendor agreement check | V259-4, read back in V259-18 |
| § 2 `decide`, table, mode switch, independent longs/shorts | V259-5, V259-6, V259-15 |
| § 2 call sites 1–4, order, branch-free base lane, parity | V259-11, V259-12, V259-13, V259-14, V259-15 |
| § 2 defer by revoking the confirmation, release test | V259-11 (qualify), V259-12 (short requote siblings), V259-13 (base lane and requote siblings) |
| § 2 re-issue on current prices, "first qualified at", expiry from issue | V259-6 (stamp), V259-10 (prior holds, release row), V259-16 (alert line) |
| § 2 funnel row only on hold, both stage lists, no `gate_rejections` | V259-11, V259-13 |
| § 2 entry-context stamp | V259-6, wired at every call site |
| § 3 flips and holds tables | V259-7, V259-8, V259-8b |
| § 3 site: banner segment, phone pill, flips card, held-back list, API | V259-17, V259-19..V259-22 |
| § 3 alert lines | V259-16 |
| § 3 Discord flip notices, simple channel, cap, choppy line, dedup, `KINDS` pins | V259-9, V259-10 |
| § 4.4 live-book readback | V259-18 |
| § 4.1–4.3 replay, pre-registration, shot | Plan B (not here) |
