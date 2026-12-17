# v263 — Alert and exit latency: post each alert as soon as it is built; stream open and pending symbols for ≤ 10 s touches

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** veteran-trader, risk-manager, staff-engineer

## Why

Program 2026-12-02 (opened by v260), spec 4 of 6. The partner asked for
faster "issuing trade", and chose (2026-12-02) two meanings:

1. **Signal-to-alert latency.** Alerts are built and sent only after the
   whole scan ends (`scan_run.py:1056-1058`: dedup over every scan item,
   best-first sort, then the alert loop). A setup found on an early ticker
   waits for all 92: up to the full scan, 356 s p50 / 423 s p90 today. The
   partner places resting orders from alerts, so minutes of delay cost
   fills.
2. **Exit and fill detection.** `trade_monitor` (`loops.py:705`) polls
   every 60 s; the heartbeat shows tick and price ages of 10–66 s. The
   partner chose **≤ 10 s, near real time**.

**Edge: none (integrity).** Earlier alerts are expected to give earlier
resting orders, and faster touch detection makes paper fills and closes land
at the print that caused them. No setup is judged differently. **Screen:
exempt (integrity)**: this changes when a signal is delivered and when a
touch is noticed, not which signals exist and not any stop or target
(reclassified from `harvest`, partner, 2026-12-02).

Depends on v261 (events: `alert.posted`, `exit.detected`) and v262 (the
market-data loop thread and the alert-time freshness check).

## Design

### Part A: post each alert as soon as it is built

**Scope.** Only the scheduled scan loop (`loops.py:116`) early-posts. A
manual `/scan` (`commands.py:199`) and the recap scan (`recap.py:104`,
`require_confirmation=False`) keep today's end-of-scan path, as do
strategy-pass alerts (`scan_run.py:1438-1443`) and the short-universe scan
(`short_run.py`). Measured gain for those paths is small (they are rare
or already short), and keeping them unchanged bounds the blast radius.

**One consumer thread, not the pool.** The analysis loop runs in
`SCAN_WORKERS` pool threads through `map_tickers` (`fetch.py:825-839`,
`scan_run.py:881`), which returns only when every ticker is done. Those
threads do **not** build, persist or post. When `_scan_one` returns, the
worker only puts the ticker's result on a bounded in-process queue. A
single **early-post consumer thread** drains it and, for each ticker, runs
the same per-item body today's alert loop runs, extracted into one
function both paths call:

1. per-ticker dedup across horizons (the within-ticker part of
   `dedup.dedup_scan_items`);
2. plan build (`_attach_item_plan`) and the existing rejections;
3. the pre-post requote and rebuild (`Requote.iter_fresh` /
   `_rebuild_item`, `scan_run.py:1094-1098`, with v262's alert-time
   freshness check inside D5);
4. already-open and reversal settlement (`_settle_reversal`,
   `scan_run.py:1113-1140`);
5. the flag-not-hide checks exactly as today (`scan_run.py:1366-1398`):
   heat (against **cap − reserve** on this path), the cluster cap
   (`corr_mod.cluster_check`) and the kill-switch label;
6. the v116 ordering (`scan_run.py:1287-1290`): persist the plan, write
   the durable alert outbox row (below), then `log_trade`.

Because one thread does every heat check and store write, two tickers can
never both pass the cap − reserve check, and heat re-read per item
includes trades this thread logged moments earlier. A `StoreWriteHalt` on
the consumer (`scan_run.py:498`) is not swallowed: the consumer sets the
scan's halt flag, stops draining, and the scan raises it after
`map_tickers` returns, exactly as the end-of-scan loop halts today. The
per-ticker requote turns one batch quote call into up to N single calls;
at ~5 alerts per scan this is ≤ 5 extra budget tokens, recorded in the
headroom table v262 commits.

**Durable alert outbox.** Today alert embeds go out only through the
in-memory `_send_alerts` (`alerts.py:276`); the durable `notify_queue`
(`lifecycle_delivery.py:1-17`) carries lifecycle notices only. Posting
early widens the crash window between `log_trade` and Discord. So the
consumer writes each alert to the `notify_queue` as a new kind `alert`
(plan id, chart path, embed inputs), **before** `log_trade`; the Discord
loop drains it, sends, and marks it delivered. On restart the existing
lifecycle drain re-sends undelivered `alert` rows, rebuilding the embed
from the stored plan. A new kind in an existing table follows
`schema-evolution.md` (an Alembic revision if the kind is constrained).

**Kill switch on the early path.** Two of its three triggers, drawdown and
SPY move (`scan_run.py:1012-1029`), need no ticker results, so they are
evaluated **before** the analysis loop starts and engage the switch then.
The third, `data_fail_frac`, needs every ticker; on this path it is
checked as a running value over the tickers seen so far, and the switch
engages the moment it crosses its threshold, labelling every later alert.
If it first crosses only at scan end, the alerts already posted that scan
are listed in one ops notice (never withdrawn).

**Heat reserve.** `HEAT_EARLY_RESERVE_PCT` (default 25, % of the heat
cap). Early posting may fill heat only up to `cap × (1 − reserve)`. A plan
that would dip into the reserve is **held** (not posted, not logged). At
scan end, today's best-first pass (`(all_requirements_met, conf.score)`
descending) runs over the held plans and anything not yet decided, with
heat re-read per item as today, so the cap is enforced cumulatively. A
held plan that still fails the cap posts flagged with suggested size 0,
exactly as a heat-blocked alert does today. Trade count is unchanged when
the cap does not bind; when it binds, the reserve keeps a quarter of the
risk budget for the scan's strongest plans. Each held and each early-posted
plan logs its score, so the 25 % default can be judged from data.

**Cross-ticker rules.** Cluster-sibling revoke (`_revoke_cluster_siblings`,
`scan_run.py:559-567`) and the cluster cap are evaluated when each later
ticker of the same cluster arrives, against trades already logged. A later
sibling that conflicts with a posted plan is **suppressed**, never posted;
**a posted alert is never withdrawn.** That is the accepted cost of posting
early (partner, 2026-12-02). Suppression is recorded as a v261 event
`alert.suppressed` (`ticker`, `by_ticker`, `score`, `by_score`), added to
the catalogue in the same commit, not as a plan-store status, so no
stored shape changes; the confirmation state of a suppressed sibling under
`require_confirmation` is left exactly as revoke leaves it today. The
score pair measures how often a weaker sibling posted first.
`dedup_sector_items` (`dedup.py:54-70`) is a documented no-op today
(no `ScanItem` carries `sector`); if sector stamping lands, any item with
a `sector` set skips early posting and goes to the end pass.

**Unchanged content.** Embed, chart, plan fields and the plan store
record are identical to today's for every alert that would also have
posted at scan end.

**Shadow end-of-scan set.** With the switch `on`, at scan end the
end-of-scan selection runs once more as a dry run (no persist, post or
log) over the scan's items, and its alert set is appended to
`logs/early_post_shadow.jsonl`. The rollout compares against it. The file
and the dry run are removed one release after the switch is judged
(owner: this spec's final task).

**Switch.** `ALERT_EARLY_POST=off|on`, default `off`, a `Field` in
`swingbot/config.py`; read once per scan at `_reload_config_before_scan`
(`scan_run.py:450`), so a SIGHUP never changes it mid-scan. `off` keeps
today's end-of-scan path untouched.

### Part B: streaming monitor for open positions and pending entries

**Own thread and loop.** `StreamWatcher`
(`swingbot/core/marketdata/stream_watch.py`) runs on **its own** daemon
thread and asyncio loop, not v262's `md_loop`, so a busy symbol or a
reconnect storm can never stall the scan's fetches. Its print handler does
no work beyond a level comparison against an in-memory dict and a
non-blocking put to a bounded queue (dropped and counted when full).
Levels are passed in by `core/planning` as plain data; `marketdata` never
imports `planning`.

- Alpaca IEX websocket (`wss://stream.data.alpaca.markets/v2/iex`),
  authenticated with the existing data keys; subscribes to **trades**.
- **One connection per account.** Alpaca allows one market-data
  websocket per account, and dev instances share `.env`. The watcher
  connects only when `STREAM_MONITOR=on` **and** `SWINGBOT_CONTAINER` is
  explicitly `bot` (set by `docker-compose.yml`, v260; unset on dev and in
  worktrees), so a local instance can never take production's socket.
- **Symbol set:** every symbol with an open paper trade or a pending
  entry (a posted plan waiting for its fill). Free plan cap 30 symbols;
  above it, open positions first, then pending entries nearest their
  entry; the rest stay on the poll.
- **Print filter.** Odd lots (< 100 shares) and trades whose condition
  codes are not last-sale eligible are ignored, so a thin pre-market
  odd-lot print cannot wake anything.

**A touch is a wake-up, not a fill.** On a qualifying print at or through
a level, the watcher enqueues `(symbol, price, print_ts)`. The consumer
does not close or fill at that print. It triggers an immediate,
out-of-cycle pass of the **existing** monitors:

- plan-linked trades and pending entries: `run_manager_tick`
  (`plan_manager.py:2131`), the only path allowed to close them
  (`performance.py:1817-1825`: TP1 scale-out, moved stops). The manager
  re-reads its own plans and levels and fetches its own fresh quote
  (`monitor_quotes`), so a stale in-memory level in the watcher can only
  cause an extra tick, never a false close;
- non-plan trades: `close_if_live_price_hit` (`performance.py:1810`) with
  the manager's fresh quote for that symbol, not the print.

Woken passes and the 60 s tick share one lock, so they never overlap and
a level is acted on once; woken passes are debounced to one per symbol
per 2 s. Close and fill rules, session rules (what the poll does outside
regular hours today) and fill prices are therefore **unchanged**; only
how soon a touch is checked changes. Whether a resting limit entry needs
a trade-through rather than a touch is a fill-rule question, out of scope.
`touch_to_detect_s` is `print_ts` to the woken pass's decision.

- **Subscriptions** update when a trade opens or closes or a plan is
  posted or expires: the trade log and plan store notify a small
  in-memory set; the watcher also resyncs every 60 s, which is also when a
  SIGHUP to `STREAM_MONITOR=off` closes the socket (no restart needed).
- **Reconnect** with exponential backoff capped at 30 s; while down, the
  poll covers everything; `stream.down` / `stream.up` events (v261,
  catalogue amended in the same commit); one Discord ops notice if down
  > 5 min in session.
- Connected only 04:00–20:00 ET on trading days.

**The 60 s poll stays** as the backstop: IEX carries a small share of US
volume and can miss a brief wick printed elsewhere. It also stays the only
path for futures and metals (GC=F, SI=F, XAUUSD, XAGUSD). A touch first
seen by the poll for a stream-covered symbol is recorded as
`exit.detected source=poll`, so the miss rate is measured, not assumed.

**Moving the monitors off spawned processes (handed over by v262).** The
live-price loop (`loops.py:613`) and the stop monitor's quote fetch
(`plan_manager.py:2033, 2061`, `monitor_quotes`) still spawn a process per
batch through `_run_bounded`. With `MARKETDATA_ASYNC=on` they move to
v262's `md_loop` (Alpaca) with yfinance still process-bounded; with it
`off` they stay as today. A woken pass would otherwise pay a 1–2 s
interpreter start, which alone eats a fifth of the 10 s target.

**Switch.** `STREAM_MONITOR=off|on`, default `off`, a `Field` in
`swingbot/config.py`.

## Goals and measurement

| Measure (v261 events) | Today | Target |
|---|---|---|
| `alert.posted signal_to_post_s` (frame analysed → Discord ack) | ~3–6 min | p50 ≤ 15 s, p90 ≤ 30 s |
| `alert.posted` scan start → Discord ack | ~3–6 min | reported (shows what the last tickers still wait) |
| `exit.detected touch_to_detect_s`, stream-covered symbols | ≤ ~70 s | p90 ≤ 10 s |
| stream uptime in session | n/a | ≥ 99 % |
| `exit.detected source=poll` share on stream-covered symbols | n/a | reported, no target (IEX coverage) |
| heat at scan end, `on` vs the shadow set | n/a | never above the cap |

v261 writes no events on weekends, so neither part is validated on the
weekend frozen-bar case; that is accepted.

## Error handling

- Delivery: the alert is already in the durable outbox; Discord down or a
  restart re-sends it from there.
- Early-post exception for one ticker: logged, that ticker falls back to
  the end-of-scan path. `StoreWriteHalt` halts the scan (above).
- Stream exceptions never touch trade state; the poll continues.

## Testing

- Part A: a recorded scan replayed with `ALERT_EARLY_POST=off` and `on`,
  heat cap not binding → identical set of alerts and identical fields;
  cap binding → early posts stop at `cap × 0.75`, held plans allocated
  best-first at scan end, a held plan still over the cap posts flagged with
  size 0; two tickers finishing together never both pass the reserve
  check (single consumer); a cluster sibling after an early post is
  suppressed and emits `alert.suppressed` with both scores; drawdown/SPY
  kill triggers engage before analysis and label every early alert; a
  running `data_fail_frac` crossing mid-scan labels later alerts;
  `StoreWriteHalt` on the consumer halts the scan; a restart between the
  outbox write and Discord re-sends the alert once; requote and reversal
  settlement run on the early path; manual `/scan`, recap, strategy-pass
  and short scans never early-post; per-ticker exception falls back; the
  shadow dry run has no side effects.
- Part B: fake websocket feeding prints → one wake-up per level; odd lots
  and ineligible condition codes ignored; a woken pass calls
  `run_manager_tick` for plan trades and `close_if_live_price_hit` with
  the fresh quote for non-plan trades, never the print price; woken pass
  and 60 s tick never overlap; debounce; a stale watcher level causes no
  close; symbol set ordering under the 30 cap; subscribe/unsubscribe on
  open/close/post/expire; reconnect backoff; outside-session disconnect;
  `STREAM_MONITOR=off` via SIGHUP closes the socket at the next resync;
  no connection unless `SWINGBOT_CONTAINER=bot` is set explicitly; a slow
  handler never blocks `md_loop`; poll-first touch recorded with
  `source=poll`; existing close/fill rule tests stay green unchanged.
- Monitors on `md_loop` with `MARKETDATA_ASYNC=on`, on `_run_bounded`
  with it `off`.

## Rollout

1. Worktree; Part A then Part B; one release with both switches `off`.
2. Partner turns `ALERT_EARLY_POST=on`; one weekday session; read
   `signal_to_post_s` and compare posted alerts against
   `logs/early_post_shadow.jsonl`. Report two numbers: alerts posted early
   that the end-of-scan path would not have posted, and end-of-scan alerts
   that were suppressed or held and dropped; plus heat at scan end. **Pass:**
   the first number ≤ 5 % of the session's alerts, heat never above the
   cap, `signal_to_post_s` p50 ≤ 15 s. Otherwise back to `off` and record
   why.
3. Partner turns `STREAM_MONITOR=on`; one weekday session; read
   `touch_to_detect_s`, uptime and the poll share.
4. Both `.env` changes are made through `mirror-prod` and recorded.
5. Rollback: either switch back to `off` (SIGHUP); the outbox `alert` kind
   is drained by the previous image's lifecycle drain only if it knows
   the kind, so the rollback image is the release that added it, not
   older.

## Out of scope

- eToro demo order placement (roadmap Stage 1, its own spec).
- Quote-based (bid/ask) triggers and trade-through entry fills: fill-rule
  changes, not latency.
- Streaming the watchlist for faster next alerts.

## Results

### Rollout step 2: `ALERT_EARLY_POST=on`, 2026-12-14 (V263-22)

Switch on 2026-12-12 15:00 UTC (mirror commit 05a9a7681), NY session 2026-12-14, bot 2.23.3.
Reserve 25.0 % of a 6.0 % heat cap; `MAX_ALERTS_PER_SCAN` 10.

| Measure | Value | Target | Result |
|---|---|---|---|
| `signal_to_post_s` p50 / p90 (n) | 44.6 s / 54.4 s (14) | p50 ≤ 15 s (pass rule); p90 ≤ 30 s (goal) | FAIL on the rule; waived by the partner (below) |
| `scan_start_to_post_s` p50 / p90 (n) | 101.0 s / 140.8 s (14) | reported | — |
| Posted early, not in the shadow set | 0 of 14 (0.0 %) | ≤ 5 % | PASS |
| Shadow alerts not posted (suppressed, held and dropped, or not built) | 13 | reported | — |
| Heat at scan end: max / cap; scans over the cap | 0.022 % / 6.0 %; 0 | never above the cap | PASS |
| Early-posted plans: n, score p50 | 14, 70 | reported | — |
| Held plans: n, score p50 | 0, — | reported (judges the 25 % reserve) | — |
| Suppressed siblings: n; weaker sibling posted first | 0; 0 | reported | — |
| Early-path log lines (`scan.early_post`) | 0 | 0 expected | — |

179 scans in the NY day. Flag-off baseline (2026-12-11, n=25): `signal_to_post_s` p50 117 s / p90 187 s.

**Verdict: PASS (partner decision, 2026-12-15).** Rules 1 and 2 pass outright. Rule 3 misses: the p50 is 44.6 s against 15 s. The partner accepted the cut from 117 s to 44.6 s (−62 %) as a pass and kept the switch on. The 15 s target moves to a follow-up spec.

Where the 44 s goes (MU, the first early post, 12:31:48 → 12:32:33 UTC): frame analysed → plan armed ~8 s; plan armed → chart generated ~19 s, while the scan's analysis threads keep running; chart done → early post starts ~15 s, waiting in the early-post queue; early post → Discord ack ~3 s. The other 13 alerts fall between 29 s and 67 s. The chart sits on the critical path. The follow-up the partner set: plan and post the simple alert (no chart) at once, then build the full alert from the same plan and render its chart afterwards.

Reserve: no plan was held, so the session says nothing about the 25 % reserve. Held vs early-posted score p50 cannot be compared.

### Rollout step 3: `STREAM_MONITOR=on`, 2026-12-16 (V263-23)

Switch on 2026-12-15 19:27 UTC (mirror commit 786f31c58), NY session 2026-12-16, bot 2.24.2. `ALERT_EARLY_POST` was on. Read on 2026-12-17, after the window closed.

| Measure | Value | Target |
|---|---|---|
| `touch_to_detect_s`, stream exits: p50 / p90 (n) | 19.3 s / 30.1 s (6) | p90 <= 10 s: missed |
| Stream uptime, 04:00-20:00 ET | 99.93 % (40.3 s down; 0 failure outages, 0 over 5 min) | >= 99 %: met |
| `source=poll` share, streamable tickers while connected | 6 of 12 (50 %) | reported, no target (IEX coverage; a proxy that can only overstate it) |
| Exits 17:00-20:00 ET by source | poll 1, stream 0 | stream 0 under default quiet hours |

`events_report` gave the same `touch_to_detect_s`, so no poll exit carried a value. Thirteen exits that day.

Measurement notes: the plan's scratch script reset the start of the connected interval on every repeated `stream.up` (a restart logs no `stream.down`), which gave "0 covered"; the figures above are from the corrected walk. Restarts at 13:47, 21:48 and 22:05 UTC logged no `stream.down`, so uptime does not count those gaps and is slightly high.

**Quiet hours (corrected at close-out).** Production runs `SESSION_MODEL=23x5`, under which the poll window follows the market phase and ignores quiet hours (`plan_manager._poll_window`), so a woken pass between 17:00 and 20:00 ET does step plans. Quiet hours limit a woken pass only under `SESSION_MODEL=rth`, which is what `tests/commands/test_stream_monitor.py::test_quiet_hours_woken_pass_closes_nothing` pins.

**Fixed at close-out.** A woken pass counted toward the outside-regular two-print confirmation (`ext_feed.py`), so two observations could be seconds apart instead of 60 s. Only the 60 s tick confirms now.

**Heat rows (step 2).** Production never came near the cap or the reserve, so the session is no evidence for either limit. Since v267 a held plan that breaches the cap is rejected at issue, not posted with size 0.

**Decision (partner, 2026-12-17):** kept on, follow-up opened. The p90 detect time of 30.1 s is three times the 10 s target (n = 6), so where the time goes is still to be investigated; uptime met its target. This replaces the 2026-12-16 mid-session decision, which was withdrawn.

## Panel review

Panel 2026-12-02 (veteran-trader, risk-manager, staff-engineer). Part A
moved to one consumer thread with a durable outbox, and Part B's touch
became a wake-up for the existing monitors instead of a fill at the print.

- veteran-trader + risk-manager (BLOCKING): `close_if_live_price_hit` takes no time and skips every plan-linked trade (`performance.py:1810-1828`), so the stream would miss the trades that matter -- applied: a touch wakes `run_manager_tick` (plan trades) and the non-plan check, each on its own fresh quote
- veteran-trader (BLOCKING) + risk-manager: thin pre-market prints would fill at a bad price -- applied: odd-lot and condition-code filter; touches never fill at the print; session rules unchanged
- veteran-trader (BLOCKING): sector dedup unaddressed -- applied: it is a no-op today (`dedup.py:65-70`); sector-stamped items skip early posting if that lands
- risk-manager (BLOCKING): kill switch and throttles not on the early path -- applied: drawdown/SPY triggers before analysis, running `data_fail_frac`, labels applied per alert
- risk-manager (BLOCKING): cluster cap not on the early path; held plans add no heat -- applied: full flag-not-hide checks on the early path; end pass re-reads heat per item; held-over-cap posts with size 0
- risk-manager (BLOCKING): stale in-memory levels, idempotency against the poll -- applied: the manager re-reads its own levels; woken pass and tick share a lock
- staff-engineer (BLOCKING): pool threads would write stores and swallow `StoreWriteHalt`; two workers can both pass the reserve -- applied: one consumer thread does every write; the halt propagates
- staff-engineer (BLOCKING): no durable delivery for alerts -- applied: `alert` kind in `notify_queue` written before `log_trade`
- staff-engineer (BLOCKING): the stream on `md_loop` could stall scan fetches -- applied: own thread and loop; the handler only compares and enqueues
- staff-engineer: v262's handover of the live-price loop and stop monitor had no owner -- applied: section added
- staff-engineer: no entry point for an outside price; seam -- applied: no price is injected (fresh quotes); levels passed in as data
- staff-engineer: early path left out requote, reversal settlement and `log_trade` -- applied: the shared per-item body runs all of them; extra quote calls costed
- staff-engineer: strategy-pass and short scans; three `run_scan` callers -- applied: only the scheduled loop early-posts
- staff-engineer: shadow set undefined; where suppression is stored -- applied: dry-run shadow log; `alert.suppressed` event, no stored shape change
- staff-engineer: config `Field`s, SIGHUP mid-scan, socket close on `off` -- applied
- staff-engineer: one websocket per account; dev would fight production -- applied: explicit `SWINGBOT_CONTAINER=bot` guard
- veteran-trader + risk-manager: weaker sibling posts first -- applied: score pair on `alert.suppressed` measures it; partner accepted the cost
- veteran-trader: A/B pass criteria -- applied
- veteran-trader: resting-limit trade-through -- rejected for this spec: a fill-rule change, listed out of scope
- veteran-trader + risk-manager: reserve untuned; drawdown effect -- applied: scores logged; trade-count effect stated
- veteran-trader: scan-start metric; no weekend validation -- applied
- risk-manager: heat guard in goals -- applied

## Pre-close-out panel

Panel 2026-12-17 (veteran-trader, risk-manager, staff-engineer) over the merged diff and Results.

- veteran-trader (BLOCKING): woken passes counted toward the outside-regular confirmation -- applied: only the 60 s tick confirms
- veteran-trader: quiet-hours limit false under `23x5` -- applied: Results corrected
- veteran-trader: a delayed outbox alert can post for an already ACTIVE or PARTIAL plan with nothing saying so -- carried
- veteran-trader: early posts take `MAX_ALERTS_PER_SCAN` slots in completion order -- carried
- risk-manager: the fallback embed lacks the kill-switch warning and size line -- carried
- risk-manager: overflow past the alert cap after early posts is only logged -- carried
- risk-manager: the early reserve ignores resting plans (the full cap still holds) -- carried
- risk-manager: heat rows prove nothing about the cap; size-0 wording out of date -- applied: Results note
- staff-engineer: no rollback boundary for the `alert` queue kind -- applied: `1914b382` in `INCOMPATIBLE_BOUNDARIES`
- staff-engineer: woken passes repeat every 2 s while a price stays beyond a level; quote cost unmeasured -- carried into the latency follow-up
