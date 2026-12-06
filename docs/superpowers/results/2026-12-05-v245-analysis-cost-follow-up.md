# v245 follow-up: where the production analysis time goes

**Spec:** [2026-11-23-v245-exact-analysis-cache-design.md](../specs/2026-11-23-v245-exact-analysis-cache-design.md) (§ Results, Phase C: MISSED)
**Run:** 2026-12-05 (Saturday), production read-only, plus a local profile at commit 9a3983d5. No behaviour change, nothing changed on production.

## Finding

The v245 profile ran with `QUIET_IO` and listed `update_open_trades`,
`_check_near_close` and the journal track record as not measured. The first
of these is a large cost in production: every call to `TradeLog._all()` reads
and normalises the whole `trades` table.

## Measurements

| Measure | Value | How |
|---|---|---|
| One `_load_trade_records()` | 0.96 s wall, 0.735 s client CPU (median of 5) | in `swing-bot`, 1616 rows (11 open), about 4.7 KB per row as JSON |
| Analysis per ticker, production | 2.74 s p50 all day, 3.15 s regular session | `scan_telemetry`, 2026-12-04 after the cache switch |
| Analysis per ticker, laptop, no cache, `QUIET_IO` | 0.24 s completed, 0.20 s forming | `profile_analysis.py`, 15 tickers (AAPL..CRWD); trendline search 56 % |
| Bot CPU limit | `cpu.max` 1.0 core on a 2 vCPU Skylake VM | cgroup |
| Throttled periods | 312,926 of 679,775 (46 %), 16,062 s throttled | `cpu.stat`, about one day of container uptime |
| Spawned quote child | 3 in 180 s, about 7 CPU s each (idle Saturday) | `/proc` sampling |
| Child import cost, laptop | 3.7-5.4 CPU s re-running `bot.py` as `__mp_main__`, 1.3-2.2 s with only what the worker needs | `runpy`, 3 runs each |

## Where the reads happen (from the code)

- Scan: `_live_monitor_scan` -> `update_open_trades` calls `_all()` once per
  ticker, whether or not the ticker has an open trade. About 92 reads, close
  to 1 s per ticker, roughly a third of the analysis phase.
- Scan: `_live_track_record` -> `get_stats` reads it again per scenario.
- `_check_near_close` costs nothing: `NEAR_CLOSE_ALERTS_ENABLED=false`.
- `trade_monitor` (every 60 s), for each open ticker with a fresh quote:
  `close_if_live_price_hit` and `check_near_tp_timeout`
  (`NEAR_TP_TIMEOUT_ENABLED=true`) each call `_all()`. With up to 11 open
  tickers that is up to 22 reads, about 16 CPU s per minute, inside the same
  one-core limit as the scan.
- `plan_manager.monitor_quotes` starts a `spawn` child per fetch. `bot.py`
  imports every command module at top level, so the child loads all of it.

## Not established

- The split of the remaining ~2 s per ticker. Compute on the VM's slower
  cores, the trade monitor's reads, the spawned children and throttling are
  all candidates; none was isolated during a live session.
- The 16 CPU s per minute is derived from the code and the single-read
  timing, not sampled during market hours.
- The read was timed on an idle Saturday, from a second process in the bot's
  cgroup.

## Implemented 2026-12-05 (items 1 and 2 below), deployed the same day (bot 2.20.6, 69fda7a0)

- The scan's and the monitor's open-trade checks, the open listing and the
  open-trade lookups read only open rows. The track record
  (`get_stats`, per scenario) still reads the whole table: it needs the closed
  rows. A tick that closes a trade still re-reads the table once to apply it.
- `bot.py` skips its command imports when run as `__mp_main__`. Laptop child
  import cost: 2.6-3.6 CPU s (was 3.7-5.4); `bot_core` and `discord` still
  load, because the child's logging is configured there.
- Production, 2026-12-05 just after the deploy (read-only, Saturday): the
  open-row read takes 0.011 s median over 5 calls (11 rows; the full read was
  0.96 s). Spawned children used 3.6, 2.6 and 2.7 CPU s (about 7 before).
- Owed: analysis p50 over one regular session, with
  `analysis_phase_report.py --since <deploy>` (2026-12-05, about 12:32 UTC).

## What follows

1. Query only the rows each caller needs (open rows for a ticker; closed rows
   for the track record) instead of the whole table. Same outputs; it removes
   cost from both the scan and the monitor, and the cost otherwise grows with
   every closed trade.
2. Keep `bot.py`'s command imports out of spawned children.
3. Re-measure analysis p50 before reopening the spec's § Deferred
   alternative: that design changes what the bot sees, and neither item above
   does.
