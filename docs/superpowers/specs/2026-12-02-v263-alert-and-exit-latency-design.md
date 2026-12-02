# v263 — Alert and exit latency: post each alert as soon as it is built; stream open and pending symbols for ≤ 10 s touches

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot minor
**Edge:** harvest
**Screen:** exempt (post-signal)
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

**Edge: harvest.** Earlier alerts give earlier resting orders; faster
touch detection makes paper fills and closes land at the print that
caused them. No setup is judged differently. **Screen: exempt
(post-signal)**: this changes when a signal is delivered and when a touch
is noticed, not which signals exist.

Depends on v261 (events: `alert.posted`, `exit.detected`) and v262 (the
market-data loop thread and the alert-time freshness check).

## Design

### Part A: post each alert as soon as it is built

**Per-ticker pipeline.** When `_scan_one` returns for a ticker, its
scenarios go through, in this order, still inside the analysis loop:

1. per-ticker dedup across horizons (the part of `dedup.dedup_scan_items`
   that groups within one ticker);
2. plan build (`_attach_item_plan`) and the existing rejections;
3. v262's alert-time freshness check;
4. the heat check against **cap − reserve**.

A plan that passes is handed to a thread-safe delivery queue; the Discord
loop drains it and sends exactly the embed, chart and plan record built
today.

**Heat reserve.** `HEAT_EARLY_RESERVE_PCT` (default 25, % of the heat
cap). Early posting may fill heat only up to `cap × (1 − reserve)`. A plan
that would dip into the reserve is **held**. At scan end, today's
best-first pass (`(all_requirements_met, conf.score)` descending) runs over
the held plans and anything not yet decided, and allocates the remaining
heat, reserve included. So the strongest plans of a scan keep a
guaranteed share of the risk budget.

**Cross-ticker rules.** Cluster-sibling revoke (`_revoke_cluster_siblings`)
and correlated-exposure checks are evaluated when each later ticker of the
same cluster arrives, against plans already posted or held. A later
sibling that conflicts with a posted plan is **suppressed** (logged and
recorded as `suppressed_by_early_post`), never posted; **a posted alert is
never withdrawn.** That is the accepted cost of posting early (partner,
2026-12-02).

**Unchanged content.** Embed, chart, plan fields and the plan store
record are identical to today's for every alert that would also have
posted at scan end.

**Switch.** `ALERT_EARLY_POST=off|on`, default `off`; `off` keeps today's
end-of-scan path untouched.

### Part B: streaming monitor for open positions and pending entries

**`StreamWatcher`** (`swingbot/core/marketdata/stream_watch.py`), running
on v262's market-data loop thread:

- Alpaca IEX websocket (`wss://stream.data.alpaca.markets/v2/iex`),
  authenticated with the existing data keys; subscribes to **trades**.
- **Symbol set:** every symbol with an open paper trade or a pending
  entry (a posted plan waiting for its fill). Free plan cap 30 symbols;
  above it, open positions first, then pending entries nearest their
  entry; the rest stay on the poll.
- On each print: compare against the in-memory levels for that symbol
  (stop, targets, pending entry). On a touch, enqueue a touch event
  `(symbol, price, print_ts)` to the Discord-side consumer, which calls
  the **existing** `close_if_live_price_hit` / fill path with that price
  and time. **No close or fill rule changes**, only how soon a touch is
  seen.
- **Subscriptions** update when a trade opens or closes or a plan is
  posted or expires: the trade log and plan store notify a small
  in-memory set; the watcher also resyncs every 60 s.
- **Reconnect** with exponential backoff capped at 30 s; while down, the
  poll covers everything; `stream.down` / `stream.up` events (v261); one
  Discord ops notice if down > 5 min in session.
- Connected only 04:00–20:00 ET on trading days.

**The 60 s poll stays** as the backstop: IEX carries a small share of US
volume and can miss a brief wick printed elsewhere. It also stays the only
path for futures and metals (GC=F, SI=F, XAUUSD, XAGUSD). A touch first
seen by the poll for a stream-covered symbol is recorded as
`exit.detected source=poll`, so the miss rate is measured, not assumed.

**Switch.** `STREAM_MONITOR=off|on`, default `off`.

## Goals and measurement

| Measure (v261 events) | Today | Target |
|---|---|---|
| `alert.posted signal_to_post_s` (frame analysed → Discord ack) | ~3–6 min | p50 ≤ 15 s, p90 ≤ 30 s |
| `exit.detected touch_to_detect_s`, stream-covered symbols | ≤ ~70 s | p90 ≤ 10 s |
| stream uptime in session | n/a | ≥ 99 % |
| `exit.detected source=poll` share on stream-covered symbols | n/a | reported, no target (IEX coverage) |

## Error handling

- Delivery queue full or Discord down: the plan is already persisted;
  delivery retries through the existing lifecycle delivery path.
- Early-post exception for one ticker: logged, that ticker falls back to
  the end-of-scan path.
- Stream exceptions never touch trade state; the poll continues.

## Testing

- Part A: a recorded scan replayed with `ALERT_EARLY_POST=off` and `on`,
  heat cap not binding → identical set of alerts and identical fields;
  cap binding → early posts stop at `cap × 0.75`, held plans allocated
  best-first at scan end; cluster sibling after an early post is
  suppressed and recorded; per-ticker exception falls back.
- Part B: fake websocket feeding prints → touch enqueued once per level;
  symbol set ordering under the 30 cap; subscribe/unsubscribe on
  open/close/post/expire; reconnect backoff; outside-session disconnect;
  poll-first touch recorded with `source=poll`; close/fill code called
  with the print's price and time (existing tests for those rules stay
  green unchanged).

## Rollout

1. Worktree; Part A then Part B; one release with both switches `off`.
2. Partner turns `ALERT_EARLY_POST=on`; one weekday session; read
   `signal_to_post_s` and compare posted alerts against the shadow
   end-of-scan set logged that day.
3. Partner turns `STREAM_MONITOR=on`; one weekday session; read
   `touch_to_detect_s`, uptime and the poll share.
4. Both `.env` changes are made through `mirror-prod` and recorded.

## Out of scope

- eToro demo order placement (roadmap Stage 1, its own spec).
- Quote-based (bid/ask) triggers: a fill-rule change, not latency.
- Streaming the watchlist for faster next alerts.

## Results

_Filled after each switch-on session._
