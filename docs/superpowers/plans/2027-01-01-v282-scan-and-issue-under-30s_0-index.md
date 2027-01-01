# v282 — Scan and issue a trade in under 30 seconds (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor (release A), bot patch (release B); the switch step needs none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Brief:** `.superpowers/briefs/2027-01-01-v282-scan-and-issue-under-30s.md` (gathered at `0a0fce5ec`, bot 2.26.4)

## Goal

The partner wants to keep adding tickers and still have a trade found and posted in under 30 seconds. Today no
regular-session scan is that fast: on 31 December the median was 42.9 seconds with 115 tickers, and an alert came
out about 104 seconds after its scan began. Most of that time is waste. Every scenario and every alert reads and
unpacks the trade table again. Every request to Yahoo starts a new Python interpreter. The analysis cache is a few
entries too small for the watchlist, so it never hits. A ticker that was just added makes the whole scan wait
while its history is checked day by day.

Once this ships, the scan's median should be at most 25 seconds, however many scenarios it finds. The alert
arrives first as text, 30 seconds after the scan began at the latest in nine cases of ten, and its chart follows.
New tickers no longer hold up the others: they load in the refresher and join the scan once their file is there.

The idea is to remove repeated work, not to decide anything differently. The bot keeps a small in-memory copy of
the trade fields it needs and asks Postgres on every use which rows changed, so a trade closed a second ago still
counts. One helper process serves all Yahoo requests of a scan and ends before the analysis. The cache takes its
size from the watchlist. The bar guard converts the history to New York time once instead of 11 times per day.
Each new part falls back to today's path when it fails, and the failure is counted.

Trades, levels, scores and sizes stay the same, and tests on the live path prove it. One exception is stated in
the spec: while new tickers load, breadth and relative strength are computed without them. The plan does not
touch the chart's own speed, analysis on more than one core, the server's size, the database schema, or the
missing gold and silver prices of 31 December.

It worked if one full regular session with at least 115 tickers meets every bar in the spec's Acceptance table.
The main ones: scan p50 / p95 at most 25 / 30 s, scan start to simple alert p50 / p90 at most 25 / 30 s, cache hit
share at least 90 %, and lowest `MemAvailable` at least 1.0 GB.

## Architecture

- **Trade digest:** `core/tracking/trade_digest.py` holds slim records keyed by `(trade_id, xmin)`. Its one accessor
  `read(direct, keep)` refreshes, filters, or calls `direct`. `TradeLog.settled_trades`, `TradeLog.level_stats`
  (new) and `TradeLog._shadow_sizing` go through it. Only `bot.py` installs it.
- **Analysis cache:** `structure.py` computes one capacity from the two lanes' ticker counts. `cache_for_mode` and
  the reload hook both use it. At a measured ceiling the cache stops admitting new keys.
- **New tickers:** `core/marketdata/first_load.py` defines "new". The refresher's `first_load_job.py` loads, and
  `core/scanning/warming.py` decides what a scan leaves out. Nothing is stored; the files are the state.
- **Bar guard:** `rth_guard` prepares the bins once per screening call and judges each day on its own slice.
- **Yahoo helper:** `core/scanning/yahoo_helper.py` owns one spawned process per scan. Its `run` has the contract
  of `fetch._run_bounded` and is passed down as `run=`; without it every caller uses `_run_bounded`.
- **Reading the result:** `scripts/perf/scan_goal_report.py`, read-only, piped into the bot container over SSH.

## Global Constraints

- **Same decisions.** No trade, level, score, size, exit or alert text changes. The only allowed difference is
  breadth and relative strength without the warming tickers.
- **Fallback:** every new part falls back to today's behaviour and counts it through `swallowed()` with a new,
  unique literal tag. None may end a scan; none may post a trade from unchecked data.
- **Digest:** never answers from data it could not check. Not installed, inside a `read_memo` scope, on any error,
  on a 2 s statement timeout or a 2 s lock wait, the caller's own direct read runs. It is a checked copy, so it does
  not break v281's "no trade cache in the bot": that rule forbids one that can be stale.
- **Left alone:** `update_open_trades`, `mark_near_close` and `log_trade`'s balance sum. They are measured after
  release A (V282-18), not changed.
- **Complexity:** `_sync_run_scan` (25) and `TradeLog.get_stats` (21) may not rise. `_shadow_sizing` and `log_trade`
  are at 14 and gain no branch. Everything else stays under 15 (`python scripts/dev/complexity_gate.py`).
- **Yahoo:** requests keep today's order, one at a time. A timeout is final for that request; a crash goes to
  `_run_bounded`. `_SPAWN_CTX`, `_run_bounded` and its kill path are unchanged. The stop monitor, the SHORT lane and
  the analysis-phase re-quote never use the helper. No new in-process yfinance use in the bot.
- **Cache:** `STRUCTURE_CACHE_MAX=0` still means no cache. 200 tickers must fit under 150 MB; if not, the numbers go
  to the partner. `tests/fixtures/scanning/v245_scan_one_golden.json` is never refreshed.
- **Guard:** public functions of `rth_guard` keep their signatures and verdicts.
- **New tickers:** warming tickers leave the list before the crawl. They count in neither side of the kill switch's
  20 % check, nor in `errors`, `empty_symbols` or the provider health rate.
- **Existing tests:** only those named in the spec's Testing section change, plus the cases in Handoff 6. Any other
  red scan test is a finding, not a test to edit.
- **Tests:** per task only `python scripts/dev/testrun.py file <test>`. No full suite; CI runs it. Database tests run
  locally after one `/replicate-prod-db` per session, in the shared `swing-db` container; never print `.env` values.
- **No migration, no new dependency, no new setting, nothing billed.**
- **Production:** every push, `.env` change and watchlist change there needs the partner's go in that session.
  Switches go through `mirror-prod`. Read-only checks through `scripts/ops/ssh-hetzner.sh` are allowed.
- **Releases:** each is its own push after the US close. It is read over one full regular session that begins with
  at least 24 h of uptime. No other deploy lands in that window, v283's refresher views included.
- **Commits:** author and committer `caominhgiahuy@gmail.com`; several scoped commits; one subject line, no body and
  no attribution trailer.

## Review Focus

Cases the spec implies but does not list as tests. The named task owns the test.

1. The digest's first load on a busy server takes more than 2 s for the whole table: it must load in batches and
   finish, not fall back for ever (V282-4).
2. `market_data_refresh` in the bot writes a new ticker's yfinance file first: the ticker must still be loaded by
   the refresher, not inline in the scan (V282-10).
3. Two tickers that can never be fetched must not use up the two safety-net places of every scan (V282-12).
4. A ticker removed from the watchlist and added again starts a new 15 minutes (V282-12).
5. The bot is stopped while the Yahoo helper downloads: no process may stay behind (V282-20).

## Parallelisation

At most two implementers at once. **Database tests share one database per checkout:** never run two of them at the
same time in one worktree.

| Wave | Tasks | Why this order | Tests need the database |
|---|---|---|---|
| A1 | V282-1 → V282-1c, V282-2 → V282-2b | two chains, disjoint files | no |
| A2 | V282-1b, V282-3 | disjoint files; the report already reads the field 1b adds | 1b no, 3 yes |
| A3 | V282-4, V282-6 | 4 uses V282-3; 6 is a new script | 4 yes, 6 no |
| A4 | V282-5, V282-7 | 5 uses V282-4; 7 uses the number from V282-6 | 5 yes, 7 no |
| A5 | V282-5b, V282-10 | 5b uses V282-5; 10 is a new module | 5b yes, 10 no |
| A6 | V282-8, V282-11 | 8 edits `scan_run.py` and `short_run.py` after 5b; 11 uses V282-10 | 8 yes, 11 no |
| A7 | V282-9, V282-12 | 9 uses 5b and 8; 12 uses 10 | 9 yes, 12 no |
| A8 | V282-13 → V282-14 | 13 edits `scan_run.py` and `short_run.py` after 8; 14 reads 13's row | 13 yes (`test_crawl_delta_path.py`), 14 no |
| A9 | V282-15 → V282-16 → V282-17 → V282-18 | docs, "before" column, release A, its reading | no |
| B1 | V282-19 → V282-20 → V282-20b → V282-21 → V282-22 → V282-23 | each uses the one before | no |
| B2 | V282-24 → V282-25 | release B, its reading | no |
| C | V282-26 → V282-27 | the switch, then the verdict | no |

Sequential edges by shared file: `scan_run.py` (5b → 8 → 13 → 22), `short_run.py` (5b → 8 → 13), `structure.py`
(7 → 8), `fetch.py` (21 → 22), `DEPLOY_HETZNER.md` and `known-traps.md` (15 → 23), `VERSION.json` (17 → 24), the
spec's Results (6 → 16 → 17 → 18 → 24 → 25 → 26 → 27).

### What can be built now, and what must wait

| Work | Build | Merge to `main` and push |
|---|---|---|
| Release A code and docs, V282-1..V282-15 | **now**: nothing in it needs v281 phase 2 | **after** the V281-19 verdict (and V281-20 if it runs) and V282-16's reading |
| V282-16, the "before" column | after V281-19, and V281-20 if it runs | docs only |
| Release B code, V282-19..V282-23 | **after V281-12 is on `main`** and merged into this branch | after V282-18's reading |
| V282-26, the switch | no code | after V282-25's reading |

**Release A's branch is not merged to `main` before the V281-19 verdict, even when it is green.** A push carries
everything on `main`, so an early merge would ship it inside v281's measurement window. When v281 phase 2 lands,
merge `main` into this branch: both edit `scan_run.py`, `known-traps.md`, `architecture.md`, `DEPLOY_HETZNER.md`
and `AGENTS.md`. Build release B on its own branch, cut from release A's.

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2027-01-01-v282-scan-and-issue-under-30s_1-report-and-guard.md` | V282-1, V282-1c, V282-1b, V282-2, V282-2b | the goal report, the per-alert scan clock, the linear guard |
| 2 | `2027-01-01-v282-scan-and-issue-under-30s_2-trade-digest.md` | V282-3..V282-5b | row versions, the digest, its consumers, the install |
| 3 | `2027-01-01-v282-scan-and-issue-under-30s_3-cache-size.md` | V282-6..V282-9 | bytes per entry, capacity and ceiling, wiring, same-decisions test |
| 4 | `2027-01-01-v282-scan-and-issue-under-30s_4-new-tickers.md` | V282-10..V282-14 | what "new" means, the refresher's loader, the scan's admission, the notice |
| 5 | `2027-01-01-v282-scan-and-issue-under-30s_5-release-a.md` | V282-15..V282-18 | docs, the "before" column, release A and its session |
| 6 | `2027-01-01-v282-scan-and-issue-under-30s_6-yahoo-helper.md` | V282-19, V282-20, V282-20b, V282-21 | resets, the helper, routing, scan wiring, profiler and docs |
| 6b | `2027-01-01-v282-scan-and-issue-under-30s_6b-helper-in-scan.md` | V282-22, V282-23 | the base scan uses the helper; profiler and docs |
| 7 | `2027-01-01-v282-scan-and-issue-under-30s_7-release-b-and-switch.md` | V282-24..V282-27 | release B and its session, `ALERT_SIMPLE_FIRST`, acceptance |

**Phase A = parts 1-5 = release A. Phase B = part 6 and V282-24..25 = release B. Phase C = V282-26..27 = the switch.**

## Handoff

From the controller's brief (2027-01-01):

1. The design is agreed with the partner and its panel findings are applied. Releases and production switches need
   the partner's go; switches go through `mirror-prod`.
2. Release A, release B and the switch are separate phases, each with its own reading. Release A may not be deployed
   before the V281-19 verdict. Release B needs V281-12 on `main`.
3. The linear guard is its own early task (V282-2, V282-2b).

Author's calls (plan-writer, index phase), all accepted by the controller on 2027-01-01; 5, 7 and 10 are in the spec:

4. **The alert's scan start lives in the `scan_events` registry, not in the outbox payload.** `note_analysed` runs
   inside the alert's own scan, so it also keeps that scan's start. The stub's payload and signature are pinned by
   tests the spec does not list. Cost: after a bot restart between the two writes the field is `null`.
5. **The Yahoo helper also serves the yfinance-basis delta calls and cold batches of the base scan's crawl,** not
   only spot frames, quote fallbacks and spot quotes. The spec's decision is "one helper process per scan", and each
   of these starts an interpreter today. To narrow it, drop `run=` from `_bounded_delta_call` and `_cold_chunk` in
   V282-21.
6. **Fakes of `_crawl_latest_data` and `_fetch_live_prices` on the base-scan path gain a `run=None` keyword**
   (at least `test_shock_step_gate.py:124` and `test_frame_cache_capacity.py:132`). Only the fake's signature
   changes, never an assertion.
7. **"Usable" yfinance file = readable file plus its delta sidecar.** The bot's `market_data_refresh` writes the same
   path without a sidecar. Without this rule that loop would end a ticker's "new" state before its Alpaca file
   exists, and the scan would fetch it inline. A readable Alpaca file, of either Alpaca basis, always means "known".
8. **The digest loads changed rows 250 at a time,** each statement under its own 2 s timeout, so the first load of
   about 1,900 documents cannot time out for ever on a busy server.
9. **A safety-net attempt restarts that ticker's 15 minutes,** so two tickers that always fail do not block others.
10. **The cache ceiling also caps `STRUCTURE_CACHE_MAX`.** Below the ceiling the cache stays an LRU, as today's tests
    expect; "stop admitting" applies only when the capacity has reached the ceiling.
11. **The spec has no `## Results` section.** V282-6 adds it; later tasks append to it.

From the part writers (accepted by the controller):

- **Part 1:** V282-1 and V282-2 were split for the 20 KB cap (V282-1c, V282-2b). The "10 tickers added" bar only sees
  scans whose `warming` list is not empty. V282-27 therefore also reads by hand the scan in which the new tickers
  first join with a cold cache, and any scan with every ticker warming.
- **Part 2:** `test_short_qualify.py` needs no edit, although the spec lists it. The short lane's fakes gain a
  `level_stats` method; no assertion changes. With the digest installed `settled_trades` returns only the 13
  `FIELDS`; its one production caller reads nothing else. A 2 s lock wait takes the direct read without dropping
  the digest, because another thread owns that refresh.
- **Part 4:** no existing test in `test_crawl_delta_path.py` changes; V282-13 only adds cases, and that file needs the
  database. A watchlist ticker that can never be fetched stays in `warming` for good: V282-17, V282-18 and V282-27
  check which tickers `warming` lists before using `warming_over_p50_s`, and name such a ticker to the partner.
  V282-22 calls `_fetch_phase` after the admission. The part file is one line under the 1500-line cap: any
  addition splits it.
- **Part 3:** the cache keeps one version per ticker and unit at every size, not only at the ceiling (Handoff 10), so
  yesterday's entries never push out another ticker. Measured on 2027-01-01 with 115 tickers: 74.7 KB per entry,
  47 MB for 200 tickers, ceiling 2100 entries. The ceiling counts entries, not bytes: a ticker with a full-history
  yfinance file needs about 1.5 MB instead of 0.2 MB, so V282-18 and V282-27 report `rss_mb` with it.
- **Part 5:** a scenario bar on `WAIT` after release A does not hold back release B (spec, Acceptance). V282-25 and
  V282-27 read it again; the plan does not close with a bar on `WAIT` unless the partner says so. V282-16 may reuse
  v281's acceptance day when its four conditions hold. Every push to `main` deploys, docs included: no session
  pushes until a measured session is over. V282-23 must shorten a clause in `AGENTS.md` before it adds one (limit
  32,768 bytes).
- **Part 7:** V282-27 adds the 10 tickers about 30 s before a scan starts, because the refresher can otherwise load
  them all between two scans and the bar stays on `WAIT`. In V282-26 one partner question covers switching on and
  switching off again if a v273 rule fails. On 2026-12-31 the one alert gives an estimate of 22.8 s from analysis to
  the simple alert, against v273's 15 s rule: the question to the partner says so.
- **Part 6:** V282-20 was split (V282-20b) and the part too (`_6b`). Handoff 6 has one exception: five existing tests
  that read the source text of `_sync_run_scan` (`test_shadow_wiring.py`, `test_live_prices_async.py`,
  `test_scan_events.py`, two in `test_shock_step_gate.py`) look in `_fetch_phase` instead, for the same order and
  expressions. A crash of the helper gives that one request a full new time budget in `_run_bounded`; a timeout does
  not. A stop request takes effect at the crawl's next stop check, as today.

Order with other plans:

12. v282 merges before V280-24 and V280-33b; v280 re-anchors afterwards. If v280 has landed them first, V282-7,
    V282-8, V282-10 and V282-21 re-anchor instead: re-check every line number with `git grep` when a task starts.
13. v273 keeps its own rules. V282-26 judges them in the same session; if v273's rule fails, the switch goes off even
    when this spec's bar passes, and the partner decides with both sets of numbers.
14. Run `git log --oneline origin/main..main` before each push: other sessions commit to `main`, and a push carries
    their commits too. Show the list to the partner with the question.
15. Not full NYSE days: weekends, 1 January, 18 January, 15 February and 26 March 2027. The regular session is
    14:30-21:00 UTC until 12 March and 13:30-20:00 UTC from 15 March 2027.

## Task ledger

`SC/` = `swingbot/core/scanning/`. `SPEC` = `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md`.

| Task | Title | Part | Model | Files | Produces for later tasks |
|---|---|---|---|---|---|
| V282-1 | The goal report, its figures | 1 | sonnet | new `scripts/perf/scan_goal_report.py`, new `tests/scripts/test_scan_goal_report.py` | `goal_report(rows, lines, min_tickers=115) -> dict` and (added by V282-1c) the CLI `--since ISO --until ISO [--min-tickers 115] [--data-dir D] [--events-dir D]`, half-open range, JSON on stdout, stdin-pipeable. Keys: `scans.{n, duration_p50_s, duration_p95_s, crawl_p50_s, live_prices_p50_s, enrichment_p50_s, analysis_p50_s}`, `by_scenarios.{busy_n, busy_p50_s, quiet_n, quiet_p50_s, diff_s}` (busy = `signals` >= 10, quiet = 0), `cache.{hit_share_after_first, evictions, entries_max}`, `simple.{n, p50_s, p90_s}` (`scan_start_to_simple_s`), `posted.{n, p50_s, p90_s}` (`scan_start_to_post_s`), `warming.{scans, tickers, duration_p50_s, duration_max_s}`, `rss_mb_max`, `deploys`, `verdicts` (bar name → `{value, bar, verdict}`, verdict `PASS`, `MISS` or `WAIT`). Reads rows with and without a `warming` field |
| V282-1c | The goal report, its verdicts and command line | 1 | sonnet | `scripts/perf/scan_goal_report.py`, `tests/scripts/test_scan_goal_report.py` | the CLI above; `verdicts` with `duration_p50_s`, `duration_p95_s`, `crawl_p50_s`, `live_prices_p50_s`, `scenario_diff_s`, `cache_hit_share`, `simple_p50_s`, `simple_p90_s`, `warming_over_p50_s` (slowest scan that left tickers out, minus the session p50; needs 10 distinct tickers); extra key `missing_event_files` |
| V282-1b | The alert's own scan clock | 1 | sonnet | `SC/scan_events.py`, `swingbot/commands/scanning/alerts.py`, `swingbot/core/infra/event_catalogue.py`, `tests/commands/test_latency_events_v273.py`, `tests/infra/test_event_catalogue.py` | `scan_events.scan_started_for(plan_id: str) -> float or None` (kept by `note_analysed`, same bound); `alert.simple_posted` gains the required field `scan_start_to_simple_s` (float >= 0 or `null`); `_emit_simple_posted` keeps its signature |
| V282-2 | The guard converts the bins once | 1 | opus | `swingbot/core/marketdata/rth_guard.py`, new `tests/marketdata/test_rth_guard_linear.py` | public signatures and verdicts unchanged; each `screen_*` call converts once (`screen_write` still twice until V282-2b); each day judged on its slice from 20:00 the calendar day before to midnight |
| V282-2b | One write screens its bins with one conversion | 1 | opus | `swingbot/core/marketdata/rth_guard.py`, `tests/marketdata/test_rth_guard_linear.py` | one fetch and one `tz_convert` per `screen_write` call; results unchanged |
| V282-3 | Row versions and a read snapshot | 2 | sonnet | `swingbot/core/db/engine.py`, `swingbot/core/db/repositories/trades.py`, new `tests/db/test_trades_row_versions.py` | `engine.read_snapshot(*, statement_timeout_ms: int)` (context manager yielding a connection: read-only, `REPEATABLE READ`, both set for this transaction only); `TradeRepository.row_versions(*, conn=None) -> dict[str, str]` (trade id → `xmin` text); `TradeRepository.rows_by_ids(ids, *, conn=None) -> list[dict]` (shape of `list_all`) |
| V282-4 | The trade digest | 2 | opus | new `swingbot/core/tracking/trade_digest.py`, new `tests/tracking/test_trade_digest.py`, `tests/infra/test_swallowed_ratchet.py` (the new tag area) | `FIELDS: tuple[str, ...]` (the spec's 13); `LOAD_BATCH = 250`; `install() -> None`, `uninstall() -> None`, `installed() -> bool`; `read(direct: Callable[[], list[dict]], keep: Callable[[dict], bool] or None = None) -> list[dict]` (`keep` filters digest records only; `direct()`'s answer is returned as it is); `stats() -> dict` with `records`, `refreshes`, `fallbacks`. A field missing in the row stays missing. Swallowed tag `tracking.trade_digest` |
| V282-5 | `TradeLog` reads through the digest | 2 | sonnet | `swingbot/core/tracking/performance.py`, new `tests/tracking/test_trade_digest_parity.py` | `TradeLog.level_stats(self, confidence_level: int) -> dict` (equals `get_stats(confidence_level)`; rows without a level are skipped); `settled_trades` and `_shadow_sizing` keep signature and result; `get_stats` is not edited |
| V282-5b | The issue paths use it, the bot installs it | 2 | opus | `SC/scan_run.py`, `SC/short_run.py`, `SC/outlook_run.py`, `bot.py`, new `tests/scanning/test_digest_in_use.py`, `tests/scanning/test_build_alert.py`, the fakes in `test_short_lane_scan.py` and `test_short_funnel.py`, `tests/commands/test_bot_entry_imports.py` | `_alert_builder`, the SHORT lane and the outlook call `trade_log.level_stats(level)`; `trade_digest.install()` runs under `__main__` only, never in a spawned child |
| V282-6 | Bytes per cache entry | 3 | sonnet | new `scripts/perf/structure_cache_footprint.py`, new `tests/scripts/test_structure_cache_footprint.py`, `SPEC` (`## Results`) | CLI `[--frames N] [--tickers A,B]`, prints `bytes_per_entry`, `entries_per_ticker`, `mb_for_200_tickers`, `ceiling_entries` (largest multiple of 30 under 150 MB); the numbers in Results. `ceiling_entries` under 660 = stop and ask the partner |
| V282-7 | Capacity, ceiling and admission | 3 | opus | `SC/structure.py`, new `tests/analysis_cache/test_cache_capacity.py` | `MAX_ENTRIES_CEILING: int` (V282-6's number); `derived_capacity(base: int, short: int, setting: int) -> int` (0 when `setting` is 0; `max(setting, ceil(3 * (base + short) * 1.1))`, capped at the ceiling); `set_lane_tickers(lane: str, count: int) -> None` with lanes `"base"` and `"short"`; `current_capacity() -> int`; `StructureCache(max_entries, ceiling=MAX_ENTRIES_CEILING)`; `cache_for_mode` and `apply_config_change` keep their signatures and apply `current_capacity()` |
| V282-8 | Both lanes report their size | 3 | sonnet | `SC/scan_run.py`, `SC/short_run.py`, `swingbot/config.py` (help text), new `tests/analysis_cache/test_cache_lanes.py` | `_size_frame_cache(tickers)` also sets the `"base"` lane; the SHORT lane sets `"short"` before its `_analysis_cache()` call; base, SHORT, base again at 115 and 200 tickers: hits and no evictions |
| V282-9 | Same decisions on the live path | 3 | opus | new `tests/scanning/test_same_decisions_live_path.py` | the pinned proof: `_sync_run_scan` with digest and cache on and off gives equal plans, scores, shares and `shadow_sizing`, LONG and SHORT. Tests only |
| V282-10 | What a new ticker is | 4 | sonnet | new `swingbot/core/marketdata/first_load.py`, new `tests/marketdata/test_first_load.py` | `is_new(ticker: str) -> bool`; `new_tickers(tickers: Iterable[str]) -> list[str]` (order kept; `[]` with `DAILY_DELTA_FETCH` off; aliased tickers and spot metals are never new; Handoff 7's rule) |
| V282-11 | The refresher loads new tickers | 4 | sonnet | new `swingbot/refresher/first_load_job.py`, `swingbot/refresher/loop.py` (`_inner_tick`), new `tests/refresher/test_first_load_job.py` | `maybe_run(now=None) -> bool`: refresher role and switches only, compares every 30 s, one background thread at a time, one ticker at a time through `delta_update(..., asker=Asker.BACKGROUND)`, retry gaps 30 s doubling to 1800 s, never raises; event `refresher.job` with `job="first_load"` when a pass tried something |
| V282-12 | What a scan leaves out | 4 | sonnet | new `SC/warming.py`, new `tests/scanning/test_warming.py` | `NET_AFTER_S = 900.0`, `NET_PER_SCAN = 2`; frozen `Admission(ready: list[str], warming: tuple[str, ...])`; `admit(tickers, *, watchlist: set[str], open_tickers: Callable[[], set[str]], now: float or None = None) -> Admission`; `without_new(tickers, *, watchlist, open_tickers) -> list[str]` (never moves the clock); `reset()` test seam. On an error everything is ready |
| V282-13 | The scan and the SHORT lane admit tickers | 4 | opus | `SC/scan_run.py`, `SC/short_run.py`, new `tests/scanning/test_new_tickers_scan.py`, `tests/scanning/test_crawl_delta_path.py` | `scan_run._admit_tickers(tickers: list) -> Admission`; the scan row gains `warming` (sorted list of tickers) and its `tickers` counts only the ready ones; `_lane_inputs` crawls `without_new(...)` but still excludes the whole base list from its candidates |
| V282-14 | Notice when every ticker is warming | 4 | sonnet | `swingbot/commands/scanning/ops_watch.py`, `swingbot/commands/scanning/loops.py`, new `tests/commands/test_all_warming_notice.py` | `ops_watch.check_all_warming(row: dict or None = None) -> bool`; one notice per episode |
| V282-15 | Docs for release A | 5 | haiku | `docs/claude/known-traps.md`, `docs/claude/architecture.md`, `docs/deploy/DEPLOY_HETZNER.md`, `.env.example`, `AGENTS.md` | `## Bulk watchlist adds stall the scan` rewritten to the new behaviour; `### v282 scan and issue under 30 seconds` in `DEPLOY_HETZNER.md` (what to read, how to roll back) |
| V282-16 | The "before" column | 5 | sonnet | `SPEC` | one full session read with V282-1's report after v281 has finished; `MemAvailable` with V281-19's `sar` command; `### Before` under Results |
| V282-17 | Release A | 5 | sonnet | `VERSION.json`, `swingbot/admin/version_history.json`, `SPEC` | merge, `bot minor`, push after the partner's go, CI watch, first-hour check |
| V282-18 | Release A's session | 5 | sonnet | `SPEC`, this index (`## Handoff`) | `### After release A` under Results; the time of `update_open_trades`, `mark_near_close`, the balance sum and the alert stages; go or stop for release B |
| V282-19 | A clean start for each request | 6 | sonnet | `swingbot/core/infra/swallowed.py`, `swingbot/core/marketdata/data.py`, `swingbot/core/marketdata/providers/router.py`, `swingbot/core/marketdata/spot_metals.py`, new `tests/marketdata/test_request_resets.py`, `tests/infra/test_swallowed.py` | `swallowed.snapshot_and_clear() -> dict[str, dict]`; `data.clear_last_good_prices() -> None`; `router.clear_spot_misses() -> None` (provider, bucket and breaker kept); `spot_metals.reset()` is now a production call |
| V282-20 | The Yahoo helper | 6 | opus | new `SC/yahoo_helper.py`, new `tests/scanning/test_yahoo_helper.py` | `YahooHelper` with `start() -> None`, `run(fn, args: tuple, timeout_seconds: float, label: str)` (the contract of `_run_bounded`), `close() -> None`; context manager `for_scan(tickers) -> Iterator[YahooHelper]` (starts at once when the list holds a spot metal or the previous scan used the helper, else on the first request; always closes) |
| V282-20b | The helper against real processes | 6 | opus | `SC/yahoo_helper.py`, `tests/scanning/test_yahoo_helper.py` | tests with a real spawned process; the helper ends itself when the bot dies; interface unchanged |
| V282-21 | Fetch functions take a runner | 6 | opus | `SC/fetch.py`, `SC/fetch_async.py`, `tests/scanning/test_crawl_spot.py`, `tests/scanning/test_frames_async.py`, new `tests/scanning/test_fetch_runner.py` | `_crawl_latest_data(tickers, progress=None, *, run=None)` and `_fetch_live_prices(tickers, progress=None, *, run=None)`; `bounded_yf_quotes(..., run=None)` and `bounded_yf_daily(..., run=None)`; `None` = `fetch._run_bounded`, looked up at call time |
| V282-22 | The base scan uses the helper | 6b | opus | `SC/scan_run.py`, new `tests/scanning/test_helper_in_scan.py`, the fakes of Handoff 6 | `_fetch_phase(tickers, progress, step_shock, finish_phase) -> _Fetched` (crawl, shadow and live prices inside `with yahoo_helper.for_scan(tickers)`), so the helper has ended before breadth; `_sync_run_scan` only calls it |
| V282-23 | Profiler and docs for release B | 6b | sonnet | `scripts/dev/profile_scan_phases.py`, `tests/dev/test_profile_scan_phases.py`, `docs/claude/known-traps.md`, `docs/claude/architecture.md`, `docs/deploy/DEPLOY_HETZNER.md`, `AGENTS.md` | `BoundedTally` counts helper requests once each |
| V282-24 | Release B | 7 | sonnet | `VERSION.json`, `swingbot/admin/version_history.json`, `SPEC` | merge, `bot patch`, push after the partner's go, CI watch, first-hour check |
| V282-25 | Release B's session | 7 | sonnet | `SPEC`, this index (`## Handoff`) | `### After release B` under Results; go or stop for the switch |
| V282-26 | `ALERT_SIMPLE_FIRST=on` | 7 | sonnet | `SPEC`, `docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md` (`## Handoff`), `docs/deploy/DEPLOY_HETZNER.md` | the switch through `mirror-prod`, one session, v273's rules (`scripts/reports/early_post_report.py`) beside this spec's clock, keep or switch off |
| V282-27 | Acceptance and the growth limit | 7 | sonnet | `SPEC`, this index (`## Handoff`) | a verdict per bar; the session with 10 tickers added, with the partner's yes; the measured ticker limit; then `/panel` and `/close-out` |

## Context refs

```text
V282-1 | part: 1 | code: +scripts/perf/scan_goal_report.py, +tests/scripts/test_scan_goal_report.py, scripts/perf/headroom_report.py, tests/scripts/test_headroom_report.py, swingbot/core/infra/telemetry_archive.py::telemetry_rows, swingbot/core/infra/percentiles.py::percentile, scripts/reports/early_post_report.py::load_session | spec: Measured on production (read-only, 2027-01-01); Acceptance (fixed before any data) | needs: -
V282-1c | part: 1 | code: +scripts/perf/scan_goal_report.py, +tests/scripts/test_scan_goal_report.py, swingbot/core/infra/telemetry_archive.py::telemetry_rows, swingbot/core/infra/events.py | spec: Acceptance (fixed before any data) | needs: V282-1
V282-1b | part: 1 | code: swingbot/core/scanning/scan_events.py, swingbot/core/scanning/scan_events.py::note_analysed, swingbot/core/scanning/scan_events.py::analysed_at, swingbot/core/scanning/scan_events.py::mark_scan_started, swingbot/core/scanning/scan_events.py::+scan_started_for, swingbot/core/scanning/scan_run.py::_note_analysed, swingbot/commands/scanning/alerts.py::_emit_simple_posted, swingbot/core/infra/event_catalogue.py, tests/commands/test_latency_events_v273.py, tests/commands/test_latency_events_v263.py, tests/infra/test_event_catalogue.py | spec: 2. Simple alert first; Testing | needs: V282-1
V282-2 | part: 1 | code: swingbot/core/marketdata/rth_guard.py, swingbot/core/marketdata/rth_guard.py::_wall, swingbot/core/marketdata/rth_guard.py::rebuild_bar, swingbot/core/marketdata/rth_guard.py::guard_bar, swingbot/core/marketdata/rth_guard.py::_span, swingbot/core/marketdata/rth_guard.py::_open_verdict, swingbot/core/marketdata/rth_guard.py::attribute_bar, swingbot/core/marketdata/rth_guard.py::_judge, swingbot/core/marketdata/rth_guard.py::_screen_days, swingbot/core/marketdata/rth_guard.py::screen_new_bars, swingbot/core/marketdata/rth_guard.py::_judge_rewrites, swingbot/core/marketdata/rth_guard.py::screen_rewritten_bars, swingbot/core/marketdata/rth_guard.py::screen_write, +tests/marketdata/test_rth_guard_linear.py, tests/marketdata/test_rth_guard.py, tests/marketdata/test_daily_delta_guard.py | spec: Causes; 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`); Testing | needs: -
V282-2b | part: 1 | code: swingbot/core/marketdata/rth_guard.py::screen_write, swingbot/core/marketdata/rth_guard.py::screen_new_bars, swingbot/core/marketdata/rth_guard.py::screen_rewritten_bars, +tests/marketdata/test_rth_guard_linear.py | spec: 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`); Testing | needs: V282-2
V282-3 | part: 2 | code: swingbot/core/db/engine.py::transaction, swingbot/core/db/engine.py::+read_snapshot, swingbot/core/db/repositories/trades.py::TradeRepository, swingbot/core/db/repositories/base.py::Repository, swingbot/core/analytics/fingerprints.py, +tests/db/test_trades_row_versions.py | spec: 1. Trade digest (`swingbot/core/tracking/trade_digest.py`, new); Testing | needs: -
V282-4 | part: 2 | code: +swingbot/core/tracking/trade_digest.py, +tests/tracking/test_trade_digest.py, swingbot/core/tracking/performance.py::_json_record, swingbot/core/infra/read_memo.py::active, swingbot/core/infra/swallowed.py::swallowed, swingbot/core/infra/store_snapshot.py::install, tests/tracking/test_trade_log_narrow_reads.py, tests/infra/test_swallowed_ratchet.py | spec: 1. Trade digest (`swingbot/core/tracking/trade_digest.py`, new); Error handling; Testing | needs: V282-3
V282-5 | part: 2 | code: swingbot/core/tracking/performance.py::TradeLog._all, swingbot/core/tracking/performance.py::TradeLog.settled_trades, swingbot/core/tracking/performance.py::TradeLog._shadow_sizing, swingbot/core/tracking/performance.py::TradeLog.get_stats, swingbot/core/tracking/performance.py::_load_settled_trade_records, swingbot/core/tracking/performance.py::expand_trade_legs, swingbot/core/tracking/ledger.py::is_main, swingbot/core/analytics/metrics.py::r_multiple, +tests/tracking/test_trade_digest_parity.py, tests/tracking/test_trade_log_narrow_reads.py | spec: 1. Trade digest (`swingbot/core/tracking/trade_digest.py`, new); Testing | needs: V282-4
V282-5b | part: 2 | code: swingbot/core/scanning/scan_run.py::_alert_builder, swingbot/core/scanning/short_run.py::_alert_for, swingbot/core/scanning/outlook_run.py, swingbot/core/scanning/analyze.py::_live_track_record, bot.py, +tests/scanning/test_digest_in_use.py, tests/scanning/test_build_alert.py, tests/scanning/test_short_qualify.py, tests/scanning/test_track_record_read.py, tests/commands/test_bot_entry_imports.py | spec: 1. Trade digest (`swingbot/core/tracking/trade_digest.py`, new); Testing | needs: V282-4, V282-5
V282-6 | part: 3 | code: +scripts/perf/structure_cache_footprint.py, +tests/scripts/test_structure_cache_footprint.py, scripts/perf/frame_cache_footprint.py, swingbot/core/scanning/structure.py::ticker_prefixes, swingbot/core/scanning/structure.py::rss_mb | spec: 4. Cache sized from the watchlist (`structure.py`, `scan_run.py`, `short_run.py`) | needs: -
V282-7 | part: 3 | code: swingbot/core/scanning/structure.py, swingbot/core/scanning/structure.py::StructureCache, swingbot/core/scanning/structure.py::cache_for_mode, swingbot/core/scanning/structure.py::apply_config_change, swingbot/core/scanning/structure.py::+derived_capacity, swingbot/core/scanning/structure.py::+set_lane_tickers, swingbot/core/scanning/structure.py::+current_capacity, swingbot/core/marketdata/data_store.py::frame_cache_capacity, +tests/analysis_cache/test_cache_capacity.py, tests/analysis_cache/test_structure_cache.py | spec: 4. Cache sized from the watchlist (`structure.py`, `scan_run.py`, `short_run.py`); Testing | needs: V282-6
V282-8 | part: 3 | code: swingbot/core/scanning/scan_run.py::_size_frame_cache, swingbot/core/scanning/scan_run.py::_analysis_cache, swingbot/core/scanning/short_run.py::_sync_run_short_scan, swingbot/core/scanning/short_run.py::_scan_context, swingbot/config.py::Field, +tests/analysis_cache/test_cache_lanes.py, tests/marketdata/test_frame_cache_capacity.py | spec: 4. Cache sized from the watchlist (`structure.py`, `scan_run.py`, `short_run.py`); Testing | needs: V282-5b, V282-7
V282-9 | part: 3 | code: +tests/scanning/test_same_decisions_live_path.py, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/short_run.py::_sync_run_short_scan, tests/scanning/test_engine_v2_plans.py, tests/scanning/test_early_post_scan.py, tests/scanning/test_short_lane_scan.py, tests/scanning/conftest.py | spec: Goals; Testing | needs: V282-5b, V282-8
V282-10 | part: 4 | code: +swingbot/core/marketdata/first_load.py, +tests/marketdata/test_first_load.py, swingbot/core/marketdata/daily_delta.py::basis_for, swingbot/core/marketdata/daily_delta.py::read_daily, swingbot/core/marketdata/daily_delta.py::read_meta, swingbot/core/marketdata/daily_delta.py::_cold_reason, swingbot/core/marketdata/daily_delta.py::_switched, swingbot/core/marketdata/spot_metals.py::split_spot, swingbot/core/marketdata/ticker_utils.py::candidate_symbols, swingbot/core/scanning/fetch.py::_needs_alias, tests/marketdata/test_daily_delta.py | spec: 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`) | needs: -
V282-11 | part: 4 | code: +swingbot/refresher/first_load_job.py, +tests/refresher/test_first_load_job.py, swingbot/refresher/loop.py::_inner_tick, swingbot/refresher/loop.py::_emit_job, swingbot/refresher/housekeeping.py::maybe_run, swingbot/refresher/symbols.py::_watchlist, swingbot/core/marketdata/daily_delta.py::delta_update, swingbot/core/marketdata/shared/kinds.py::Asker, tests/refresher/test_loop.py, tests/refresher/test_refresher_events.py | spec: 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`); Error handling; Testing | needs: V282-10
V282-12 | part: 4 | code: +swingbot/core/scanning/warming.py, +tests/scanning/test_warming.py, swingbot/core/infra/swallowed.py::swallowed | spec: 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`); Error handling; Testing | needs: V282-10
V282-13 | part: 4 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::_scan_tickers, swingbot/core/scanning/scan_run.py::_KillWatch, swingbot/core/scanning/short_run.py::_lane_inputs, swingbot/core/scanning/short_run.py::_monitor_stranded, swingbot/core/scanning/short_run.py::_with_book_frames, swingbot/core/scanning/telemetry.py::provider_health, +tests/scanning/test_new_tickers_scan.py, tests/scanning/test_crawl_delta_path.py, tests/scanning/test_short_lane_scan.py | spec: 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`); Testing | needs: V282-8, V282-12
V282-14 | part: 4 | code: swingbot/commands/scanning/ops_watch.py::_post, swingbot/commands/scanning/ops_watch.py::check_stale_frames, swingbot/commands/scanning/ops_watch.py::_latest_scan_row, swingbot/commands/scanning/ops_watch.py::+check_all_warming, swingbot/commands/scanning/notices.py::system_embed, swingbot/commands/scanning/loops.py, +tests/commands/test_all_warming_notice.py | spec: 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`); Testing | needs: V282-13
V282-15 | part: 5 | code: docs/claude/known-traps.md, docs/claude/architecture.md, docs/deploy/DEPLOY_HETZNER.md, .env.example, AGENTS.md | spec: Design; Rollout | needs: V282-2, V282-4, V282-7, V282-8, V282-11, V282-12, V282-13, V282-14
V282-16 | part: 5 | code: scripts/perf/scan_goal_report.py | spec: Rollout; Acceptance (fixed before any data) | needs: V282-1c
V282-17 | part: 5 | code: VERSION.json, scripts/dev/build_version_matrix.py, scripts/ops/rollback_code.sh | spec: Rollout | needs: V282-1b, V282-2b, V282-5b, V282-9, V282-13, V282-14, V282-15, V282-16
V282-18 | part: 5 | code: scripts/perf/scan_goal_report.py, swingbot/core/scanning/alert_timing.py, swingbot/core/tracking/performance.py::TradeLog.update_open_trades, swingbot/core/tracking/performance.py::TradeLog.mark_near_close | spec: 1. Trade digest (`swingbot/core/tracking/trade_digest.py`, new); Rollout; Acceptance (fixed before any data); Out of scope | needs: V282-1c, V282-16, V282-17
V282-19 | part: 6 | code: swingbot/core/infra/swallowed.py, swingbot/core/infra/swallowed.py::snapshot, swingbot/core/infra/swallowed.py::+snapshot_and_clear, swingbot/core/marketdata/data.py::+clear_last_good_prices, swingbot/core/marketdata/providers/router.py::reset, swingbot/core/marketdata/providers/router.py::spot_miss_reason, swingbot/core/marketdata/providers/router.py::+clear_spot_misses, swingbot/core/marketdata/spot_metals.py::reset, +tests/marketdata/test_request_resets.py, tests/infra/test_swallowed.py | spec: 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`) | needs: -
V282-20 | part: 6 | code: +swingbot/core/scanning/yahoo_helper.py, +tests/scanning/test_yahoo_helper.py, swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/scanning/fetch.py::_counted_call, swingbot/core/marketdata/spot_metals.py::split_spot, tests/infra/swallowed_probe.py | spec: 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`); Error handling; Testing | needs: V282-19
V282-20b | part: 6 | code: +swingbot/core/scanning/yahoo_helper.py, +tests/scanning/test_yahoo_helper.py, swingbot/core/scanning/fetch.py::_run_bounded | spec: 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`); Testing | needs: V282-20
V282-21 | part: 6 | code: swingbot/core/scanning/fetch.py::_crawl_latest_data, swingbot/core/scanning/fetch.py::_crawl_delta, swingbot/core/scanning/fetch.py::_delta_chunk, swingbot/core/scanning/fetch.py::_bounded_delta_call, swingbot/core/scanning/fetch.py::_cold_chunk, swingbot/core/scanning/fetch.py::_crawl_spot, swingbot/core/scanning/fetch.py::_fetch_live_prices, swingbot/core/scanning/fetch.py::_live_chunk, swingbot/core/scanning/fetch.py::_sync_live_chunk, swingbot/core/scanning/fetch.py::_async_live_chunk, swingbot/core/scanning/fetch_async.py::_bounded, swingbot/core/scanning/fetch_async.py::bounded_yf_quotes, swingbot/core/scanning/fetch_async.py::bounded_yf_daily, swingbot/core/scanning/fetch_async.py::live_prices, swingbot/core/scanning/fetch_async.py::daily_frames, tests/scanning/test_crawl_spot.py, tests/scanning/test_frames_async.py, +tests/scanning/test_fetch_runner.py | spec: 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`); Testing | needs: V282-20b
V282-22 | part: 6b | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::+_fetch_phase, +tests/scanning/test_helper_in_scan.py, tests/scanning/test_shock_step_gate.py, tests/marketdata/test_frame_cache_capacity.py | spec: 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`); Testing | needs: V282-13, V282-20, V282-21
V282-23 | part: 6b | code: scripts/dev/profile_scan_phases.py, tests/dev/test_profile_scan_phases.py, docs/claude/known-traps.md, docs/claude/architecture.md, docs/deploy/DEPLOY_HETZNER.md, AGENTS.md | spec: 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`); Testing; Rollout | needs: V282-15, V282-20, V282-21, V282-22
V282-24 | part: 7 | code: VERSION.json, scripts/dev/build_version_matrix.py, scripts/ops/rollback_code.sh | spec: Rollout | needs: V282-18, V282-22, V282-23
V282-25 | part: 7 | code: scripts/perf/scan_goal_report.py | spec: Rollout; Acceptance (fixed before any data) | needs: V282-1c, V282-16, V282-24
V282-26 | part: 7 | code: scripts/reports/early_post_report.py, scripts/ops/env_set.py, docs/deploy/LIFECYCLE_NOTIFICATIONS.md, docs/deploy/DEPLOY_HETZNER.md | spec: 2. Simple alert first; Rollout; Acceptance (fixed before any data) | needs: V282-1, V282-1b, V282-25
V282-27 | part: 7 | code: scripts/perf/scan_goal_report.py | spec: Acceptance (fixed before any data); Out of scope | needs: V282-1c, V282-16, V282-26
```
