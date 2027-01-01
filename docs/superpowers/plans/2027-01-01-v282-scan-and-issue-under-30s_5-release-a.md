# v282 — Scan and issue a trade in under 30 seconds — Part 5: release A

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [2027-01-01-v282-scan-and-issue-under-30s_0-index.md](2027-01-01-v282-scan-and-issue-under-30s_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: release A (digest, cache size, linear guard, new-ticker loading) is documented, measured before,
shipped and measured after. No product code changes here.

Order: V282-15 → V282-16 → V282-17 → V282-18. V282-15 can run as soon as part 4 is done. The other three wait for
v281's verdict (index, "What can be built now, and what must wait").

`SPEC` in this part is `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md`.

**Rules for V282-16, V282-17 and V282-18:**

- **The controller runs them, not an unattended implementer.** Steps marked PARTNER need a yes in that session.
- Read-only means read-only. `scripts/perf/scan_goal_report.py` arrives on stdin, so the running image need not hold it.
- **Never put a `$` into the quoted remote command of `ssh-hetzner.sh`:** a shell on the way expands it. Everything that
  needs one runs locally, behind the pipe.
- A session is 14:30-21:00 UTC until 12 March 2027 and 13:30-20:00 UTC from 15 March. Shift every time below, the hour
  patterns of the `grep` commands included, if it applies. Not full NYSE days: index, Handoff 15.
- A session counts only when the **bot** has run for at least 24 h at its start. A push on Monday evening gives
  Wednesday; a push on Friday evening gives Monday. If V281-20 installed the daily restart, `admin` and `refresher`
  are younger by design, and that is no reason to skip a day.
- `deploys` not empty in a session's report means it mixes two versions. Take the next full day.
- The bars are fixed. No reading is repeated because its result was unwelcome.

# Phase A — Release A: docs and release

### Task V282-15: Docs for release A

**Model:** haiku — five documents, exact text given below.

**Files:**
- Modify: `docs/claude/known-traps.md` (the cache-size bullet near `:733`, the section at `:1004`, one new section at the end)
- Modify: `docs/claude/architecture.md` (one paragraph above `## Entry-signal single source`, near `:91`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new section above `## Not scheduled yet: the option-chain archive`, near `:1296`)
- Modify: `.env.example` (the comment above `STRUCTURE_CACHE_MAX`, near `:782`)
- Modify: `AGENTS.md:198` (one clause)

**Interfaces:**
- Consumes: the names of V282-2 to V282-14, checked in Step 1.
- Produces: `### v282 scan and issue under 30 seconds` in `DEPLOY_HETZNER.md`, which V282-23 and V282-26 extend, and
  which V282-17 and V282-18 read their commands from.

**Rules:**
- The heading `## Bulk watchlist adds stall the scan` keeps its first words, so `doc_section.py` still finds it.
- `AGENTS.md` stays under Codex's 32 KiB (32,768 bytes with LF). It stands at 32,474 and at 32,720 on v281's
  phase 2 branch, so only 48 are left after the merge. Use exactly the clause below. `CLAUDE.md` does not change.

- [ ] **Step 1: Check that the names in the text exist**

```bash
git grep -nE "^(MAX_ENTRIES_CEILING|FIELDS|NET_AFTER_S|NET_PER_SCAN)\b" -- swingbot
git grep -nE "def (level_stats|install|derived_capacity|admit|without_new|check_all_warming|_admit_tickers|maybe_run)\b" -- swingbot
git grep -n "trade_digest.install" -- bot.py
git grep -n "^VOLATILE" -- tests/scanning/test_same_decisions_live_path.py
```

Expected: every name at least once. `MAX_ENTRIES_CEILING` is 2100 unless V282-6 measured another number. A value or a name
that differs in the code wins: use it in the texts below.

- [ ] **Step 2: `known-traps.md`, the cache-size bullet**

In `## Analysis prefix cache (v245)`, replace the whole bullet that starts with `- **Cache size.**` with:

```markdown
- **Cache size (v282).** It follows the watchlist: the larger of
  `STRUCTURE_CACHE_MAX` and three entries per base ticker plus three per
  SHORT-lane symbol, plus 10 %. Both lanes report their size
  (`structure.set_lane_tickers`), and a reload keeps it. The hard cap is
  `structure.MAX_ENTRIES_CEILING` (2100, about 150 MB of normal frames). At
  the cap new keys are not admitted, so the tickers that fit keep hitting; one
  warning per process, `analysis cache: full at its ceiling`, names how many
  that is. The cap counts entries, not bytes: a ticker with a full-history
  yfinance file needs about 1.5 MB, not 0.2 MB. `STRUCTURE_CACHE_MAX=0` is no
  cache at all. `cache_evictions` should read 0; `cache_hits` counts key
  matches, not entries actually reused.
```

- [ ] **Step 3: `known-traps.md`, the watchlist section and the digest**

Replace the whole section `## Bulk watchlist adds stall the scan` with the two sections below. They end the file, or
stand before v281's section if that one is already there.

```markdown
## Bulk watchlist adds stall the scan: not since v282

Adding 23 tickers during the session of 2026-12-29 made the next scan take 50 minutes, because the scan fetched and
screened each new ticker's whole history itself. Now the **refresher** loads it and the scan leaves the ticker out
meanwhile, so adding tickers in session is safe.

- **"New" means no usable daily file** on the ticker's own basis and none on the yfinance basis. A yfinance file counts
  only with its delta sidecar. Nothing else is stored: removing a ticker or restarting a container needs no cleanup.
- **Where it shows.** The scan row's `warming` lists the tickers left out, and its `tickers` counts only the others.
  They count in neither side of the kill switch's 20 % data check, nor in `errors` or `empty_symbols`. A scan with
  every ticker warming posts one ops notice.
- **The refresher must run.** `ADMIN_REFRESHER=off` or `MARKETDATA_LAYER=off` stops the first loads. The scan then
  fetches a ticker itself 15 minutes after it first saw it, at most two per scan (`scanning/warming.py`).
- **A ticker that nobody can fetch stays in `warming` for good.** It costs nothing, but it never trades. Look it up in
  `logs/refresher.log` (`first load of <ticker>`) and correct or remove it.
- **Still fetched inside the scan:** an open trade's ticker, SHORT-universe symbols, `SCAN_UNIVERSE` extras that are not
  on the watchlist, and a known ticker's split, dividend or basis refetch.
- **`rth_guard` converts the bins once per call.** Do not put a `tz_convert` or a whole-frame filter back into its loop
  over the days: that was the 50 minutes.

## The trade digest (v282): checked on every use, or not used

`tracking/trade_digest.py` holds 13 small fields of every trade in the **bot process only**. Each read compares the
row versions (`xmin`) first and loads what changed. On any error, a 2 s statement timeout or a 2 s lock wait, the
caller's own direct read answers, and the heartbeat counts `tracking.trade_digest`.

- **A rule that reads another trade field must add it to `trade_digest.FIELDS` first.** With the digest installed,
  `settled_trades` and `level_stats` return only those fields; without it, whole records. A missing field shows up
  on production only.
- **`bot.py` installs it under `__main__`.** Spawned children, the admin, the refresher, scripts and tests read
  directly, so a green test without `trade_digest.install()` says nothing about the digest.
- **Issue paths ask `trade_log.level_stats(level)`**, not `get_stats(level)`, which reads the whole table.
- **Never keep an answer across calls.** The check on every use is what makes it safe; a copy in a variable or a cache
  is the stale trade cache v281 forbids.
- `tests/scanning/test_same_decisions_live_path.py` proves equal decisions with digest and cache on and off. A new random or
  wall-clock field on a trade or plan goes into its `VOLATILE`; never loosen the comparison.
```

- [ ] **Step 4: `architecture.md`**

Directly above `## Entry-signal single source`, insert:

```markdown
**Scan speed (v282).** Three pieces keep a scan's cost flat as the book and the watchlist grow. `core/tracking/trade_digest.py` answers the scan's whole-history questions (`_live_track_record`, `_shadow_sizing`, each alert's `level_stats`) from slim records checked against `xmin` on every use. `core/scanning/structure.py` sizes the analysis cache from both lanes' ticker counts (`derived_capacity`, `set_lane_tickers`, capped at `MAX_ENTRIES_CEILING`). `core/scanning/warming.py` leaves tickers without a daily file out of the base crawl (`scan_run._admit_tickers`) while `swingbot/refresher/first_load_job.py` fetches their history in the refresher's own process, one at a time at the background budget tier. Each falls back to the older path on an error. Measured by `scripts/perf/scan_goal_report.py`. Traps: `known-traps.md` § The trade digest (v282) and § Bulk watchlist adds stall the scan.
```

- [ ] **Step 5: `DEPLOY_HETZNER.md`**

Directly above `## Not scheduled yet: the option-chain archive`, insert:

````markdown
### v282 scan and issue under 30 seconds

Two code releases and one existing switch, no migration, no new setting. Each step is read over one full session that
starts with 24 h of bot uptime. Bars and results: the v282 spec, § Acceptance and § Results.

| Step | What ships |
|---|---|
| Release A | trade digest, analysis cache sized from the watchlist, linear RTH guard, new tickers loaded by the refresher |
| Release B | one Yahoo helper process per scan |
| Switch | `ALERT_SIMPLE_FIRST=on` (§ v273 simple-first alerts and chart render process rollout) |

Read a session (UTC, read-only). `verdicts` holds every bar except memory; `WAIT` means too few cases, not a miss:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <date>T14:30Z --until <date>T21:00Z" < scripts/perf/scan_goal_report.py
```

The bot's fallbacks since its start. None of `tracking.trade_digest`, `scan.warming.*`, `scan.run_scan.watchlist_part` and
`ops.all_warming` should be listed:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -c \"SELECT doc->'swallowed' FROM bot_heartbeat WHERE key = 'bot'\""
```

New tickers, on both sides:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE 'New tickers:|first load' logs/bot.log logs/refresher.log | tail -20"
```

| Log line | Meaning |
|---|---|
| `New tickers: N of M left out` | normal for the first minutes after an add |
| `first load: N of M new ticker(s) loaded` | the refresher did its work |
| `first load of X left no usable file` | retried with growing gaps, up to 30 min; a wrong symbol repeats for ever |
| `still without history after 15 min` | the safety net: the refresher is off, stuck or cannot fetch that ticker |
| `analysis cache: full at its ceiling` | the watchlist has outgrown the cache: the rest is analysed uncached |

**Undo.** The digest, the guard and the new-ticker rule have no switch: `/rollback` (`scripts/ops/rollback_code.sh`) returns
to the release before, with all trading data kept. Files the refresher has loaded are normal daily files that older
code reads. Only the cache has a switch: `STRUCTURE_CACHE_MAX=0` (or `ANALYSIS_CACHE=off`) computes everything again each
scan, with the same alerts and slower scans; see § v245 analysis cache rollout before using it.
````

- [ ] **Step 6: `.env.example` and `AGENTS.md`**

In `.env.example` replace the comment line above `STRUCTURE_CACHE_MAX=320`; the value stays:

```text
# Fewest entries the analysis cache keeps. Since v282 it grows by itself to three per
# watchlist and SHORT-lane ticker plus 10 %, up to 2100. 0 = no cache. Resized on reload.
```

In `AGENTS.md` replace

```text
bulk watchlist adds (not in US session)
```

with

```text
v282 trade digest, new tickers (`warming`)
```

- [ ] **Step 7: Verify**

```bash
python scripts/dev/doc_section.py docs/claude/known-traps.md "Bulk watchlist adds stall the scan" "The trade digest" "Analysis prefix cache"
python -c "print(len(open('AGENTS.md', 'rb').read().replace(b'\r\n', b'\n')))"
git grep -n "320 holds\|holds 106 tickers\|not in US session" -- docs/claude docs/deploy AGENTS.md swingbot
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
```

Expected: the three sections; at most `32768`; no grep hit; `0 failed` twice. Over the cap: shorten another clause of the same
`AGENTS.md` item, drop no rule.

- [ ] **Step 8: Commit**

```bash
git add docs/claude/known-traps.md docs/claude/architecture.md docs/deploy/DEPLOY_HETZNER.md .env.example AGENTS.md
git commit -m "docs(v282): the digest, the derived cache size, new tickers and how to read them"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V282-16: The "before" column

**Model:** sonnet — fixed readings with one report; no verdict and no code.

**Files:**
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (`## Results`, which V282-6 created), on this plan's branch

**Interfaces:**
- Consumes: `scripts/perf/scan_goal_report.py` (V282-1, V282-1c); v281's recorded verdict.
- Produces: `### Before (<BD>)` under Results. V282-18, V282-25 and V282-27 compare with it.

**Why the spec's own column is not enough:**

- It was read on 2026-12-31, before v281's release 2. That release shares one worker between the spot metals, stops
  rewriting unchanged bar files and trims the heap, so crawl and memory move without v282.
- Its scan p95 (69.5 s) came from a nearest-rank formula. This plan's report interpolates and gives **57.1 s for the same
  78 scans**. Every figure compared from here on comes from this one report.
- That session had **1** scan with 10 or more scenarios and **1** alert. `WAIT` in those rows is normal and no reason to
  move the day.

- [ ] **Step 1: Check that v281 has finished**

```bash
git fetch origin
git grep -n "Acceptance read (" origin/main -- docs/superpowers/plans | grep v281
git grep -n "^| V281-20 " origin/main -- docs/superpowers/plans
```

Expected: one Handoff item with v281's verdicts, and V281-20's row either `SKIPPED: ...` or done (its Handoff item names the
installed restart). Nothing found, or V281-20 still open: stop here. Note `AD`, the day v281 read.

- [ ] **Step 2: Choose `BD`**

Use v281's own day, `BD = AD`, when all four hold, because then no extra session is needed:

- no trim was removed after `AD` and nothing else was deployed to the bot since: what ran on `AD` still runs;
- V281-20 was skipped, or its restart was installed before `AD`;
- `AD` lies within the last ten weekdays, since older event files are deleted;
- the watchlist has the size it has today, 115 tickers or more.

Otherwise `BD` is the next full NYSE day whose session starts with 24 h of bot uptime. Check before 14:30 UTC:

```bash
bash scripts/ops/ssh-hetzner.sh "date -u && docker inspect -f '{{.Name}} {{.State.StartedAt}} restarts={{.RestartCount}}' swing-bot swing-bot-admin swing-refresher"
```

- [ ] **Step 3: Read the session**

After 21:00 UTC on `BD`, from the checkout that holds the script:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <BD>T14:30Z --until <BD>T21:00Z" < scripts/perf/scan_goal_report.py
```

Check before using it: `deploys` is `[]`, `missing_event_files` is `[]`, and `scans.n` is 60 or more (78 on 2026-12-31). With
fewer scans, find out why first: a pause, an outage or a watchlist under 115 makes the day useless.
`MISS` verdicts are expected here. `simple.n` is 0: the field does not exist yet.

- [ ] **Step 4: Read the lowest `MemAvailable`**

V281-19's command (`<DD>` is the day of the month; `kbavail` is the third column):

```bash
bash scripts/ops/ssh-hetzner.sh "LC_ALL=C sar -r -f /var/log/sysstat/sa<DD> -s 14:30:00 -e 21:00:00" \
  | awk '$3 ~ /^[0-9]+$/ && (m == "" || $3 + 0 < m) { m = $3 + 0 } END { printf "%d MB\n", m / 1024 }'
```

- [ ] **Step 5: Read the alert stages**

Each early alert logs one `early timing` line (`swingbot/core/scanning/alert_timing.py`). Medians over the session:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE '^<BD> (14:[345]|1[5-9]|20).*early timing' logs/bot.log*" | python -c "
import re, statistics, sys
stages = {}
for line in sys.stdin:
    for name, value in re.findall(r'(\w+)=([\d.]+)s', line):
        stages.setdefault(name, []).append(float(value))
for name, values in stages.items():
    print(f'{name}: n={len(values)} median={statistics.median(values):.1f}s max={max(values):.1f}s')
"
```

Expected: one line per stage and `total`. No output means no early alert that day: write "no alert". A stage without a stamp
is folded into the next one, so a missing `quoted` or `fitted` is not an error.

- [ ] **Step 6: Record it**

Append to `SPEC`, at the end of `## Results`, every `<...>` filled:

```markdown
### Before (<BD>)

Bot <version>, v281 complete, session 14:30-21:00 UTC, bot uptime at its start <h> h, <n> scans over <tickers> tickers.
`scripts/perf/scan_goal_report.py`; its p95 interpolates, so it reads 57.1 s where § Acceptance says 69.5 s for 2026-12-31.

| Figure | 2026-12-31, same report | Before (<BD>) |
|---|---|---|
| Scan duration p50 / p95 | 42.9 / 57.1 s | <s> / <s> s |
| Crawl p50 | 19.0 s | <s> s |
| Live prices p50 | 7.8 s | <s> s |
| Analysis p50 | 13.2 s | <s> s |
| Analysis, 10 or more scenarios minus none (scans) | 37.9 s (1 and 40) | <s> s (<busy_n> and <quiet_n>) |
| Cache hit share after the first scan / evictions | 0 % / 25,506 | <share> / <n> |
| Scan start to alert posted p50 / p90 (alerts) | 105.5 / 105.5 s (1) | <s> / <s> s (<n>) |
| Scan start to simple alert | not measured | not measured |
| Highest bot `rss_mb` | 592 MB | <MB> MB |
| Lowest `MemAvailable` | 1,047 MB | <MB> MB |

Alert stages (median s, <n> alerts): <picked, quoted, requoted, gated, fitted, planned, logged, queued, total; or "no alert">.
```

- [ ] **Step 7: Commit on this plan's branch**

```bash
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md
git commit -m "docs(v282): the before column, read after v281"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V282-17: Release A

**Model:** sonnet — a fixed release sequence; every production step waits for the partner.

**Files:**
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (`## Results`)
- Only where the merge needs it (Step 2): `docs/claude/architecture.md`, `docs/claude/known-traps.md`,
  `docs/deploy/DEPLOY_HETZNER.md`, `AGENTS.md`

**Interfaces:**
- Consumes: V282-1 to V282-15, all reviewed; `### Before (<BD>)` in `SPEC` (V282-16).
- Produces: the deployed release A and `### Release A (<timestamp>)` under Results, with the bot's start time and `AD`, the
  session that V282-18 reads.

**Rules:**
- **Merge, bump and push on one evening.** A commit on `main` leaves with the next push of any session, so a release that
  waits there ships at a time nobody chose.
- Push after the US close (21:00 UTC; 20:00 UTC from 15 March 2027). **Friday evening is best:** Monday's session then
  already has its 24 h. Any other evening costs a session in between. Not on an evening when the partner is away.
- No other deploy may land between this push and the end of `AD`, v283's refresher views included. Every push to `main`
  deploys, docs included, so no session may push in that time. Say so in the question of Step 5.
- The first hour only proves that the new code runs. V282-18 gives the verdicts.

- [ ] **Step 1: Check that release A may ship**

```bash
git fetch origin
git grep -n "^### Before (" HEAD -- docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md
git grep -n "Acceptance read (" origin/main -- docs/superpowers/plans | grep v281
git log --oneline origin/main --grep="v280\|v283" -15
```

Expected: the "before" heading and v281's verdict. In the log, check that no other plan is inside a measurement
window, and whether V280-24 or V280-33b has landed (index, Handoff 12: then V282-7, -8, -10 and -13 re-anchor first).

- [ ] **Step 2: Merge `main` into this branch and put the two sets of docs together**

Follow the `worktree-lifecycle` skill. v281's phase 2 edits `scan_run.py` and four of V282-15's documents. Keep both
sides everywhere, then make these two statements true again:

- `architecture.md`, v281's paragraph **Narrow store reads (v281)**: where it says "The bot holds no plan or trade cache",
  write "The bot holds no plan or trade cache that can be stale (v282's trade digest is checked on every use)".
- `known-traps.md`: v281's and v282's sections both stand, and `DEPLOY_HETZNER.md` has v281's section before v282's.

In `_sync_run_scan` the order stays: `_size_frame_cache(tickers)`, then the admission, then the crawl. v281's heap trim
stays in `run_scan`.

- [ ] **Step 3: Prove the merged code**

Run `/replicate-prod-db` once in this session, then:

```bash
for t in tests/scanning/test_same_decisions_live_path.py tests/scanning/test_digest_in_use.py \
         tests/scanning/test_new_tickers_scan.py tests/scanning/test_warming.py tests/scanning/test_crawl_delta_path.py \
         tests/scanning/test_build_alert.py tests/scanning/test_short_lane_scan.py tests/scanning/test_short_funnel.py \
         tests/tracking/test_trade_digest.py tests/tracking/test_trade_digest_parity.py tests/db/test_trades_row_versions.py \
         tests/analysis_cache/test_cache_capacity.py tests/analysis_cache/test_cache_lanes.py \
         tests/marketdata/test_rth_guard_linear.py tests/marketdata/test_first_load.py \
         tests/refresher/test_first_load_job.py tests/commands/test_all_warming_notice.py \
         tests/commands/test_bot_entry_imports.py tests/hooks/test_codex_mirror.py tests/infra/test_env_example_sync.py; do
  python scripts/dev/testrun.py file $t || echo "FAILED $t"
done
python scripts/dev/complexity_gate.py
python -c "print(len(open('AGENTS.md', 'rb').read().replace(b'\r\n', b'\n')))"
```

Expected: `0 failed`, no skipped database test, no `FAILED` line, `VERDICT: PASS`, at most `32768`. This is the narrow set for
the merge; CI runs the full suite. A red test is fixed and rerun alone.

- [ ] **Step 4: Merge to `main`, bump the bot by a minor, regenerate the history**

Merge with the `worktree-lifecycle` skill. The number is computed from `VERSION.json` as it is on `main` now:

```bash
python - <<'PY'
import datetime, json, pathlib
path = pathlib.Path("VERSION.json")
doc = json.loads(path.read_text(encoding="utf-8"))
major, minor, _patch = doc["bot"].split(".")
doc["bot"] = f"{major}.{int(minor) + 1}.0"
doc["bot_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
print(doc["bot"])
PY
BOT=$(python -c "import json; print(json.load(open('VERSION.json'))['bot'])")
git add VERSION.json
git commit -m "release(bot): $BOT -- busy scans stay fast and new tickers load beside the scan (v282, release A)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(bot): $BOT -- busy scans stay fast and new tickers load beside the scan (v282, release A)"
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
```

Expected: `0 failed`. The bump is committed before the regeneration, because the generator reads `git log`. `ui` does not change.

- [ ] **Step 5: PARTNER — ask for the push**

First list what the push would carry, other sessions' commits included:

```bash
git fetch origin
git log --oneline origin/main..main
```

Ask with `AskUserQuestion`: the commit list, the new bot version, the day V282-18 would read, and "code only, no migration,
no new setting, rollback with `/rollback`". Only after a yes:

```bash
git push origin main
```

On a no or "later", tell the partner that the merge now leaves with any other push, and ask whether to revert it on `main`.

- [ ] **Step 6: Watch CI and the deploy**

```bash
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <id> --exit-status
```

Run the watch in the background. Red: read the failing tests (`gh run view <id> --log-failed`), fix and rerun each alone,
commit; a new push needs a new yes. A failed **deploy job** touches production: stop and tell the partner.

Green:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps bot admin refresher && docker compose exec -T bot cat VERSION.json && docker compose exec -T bot grep -n 'trade_digest.install' bot.py && docker inspect -f '{{.Name}} {{.State.StartedAt}} restarts={{.RestartCount}}' swing-bot swing-bot-admin swing-refresher"
```

Expected: three healthy containers, Step 4's bot version, one `trade_digest.install()` line, `restarts=0`.

- [ ] **Step 7: Check the first hour**

One hour after the bot's `StartedAt`, with that stamp as `<start>` in whole seconds (`2027-01-15T21:34:10Z`):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <start> --until <start plus 1 h>" < scripts/perf/scan_goal_report.py
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -c \"SELECT doc->'swallowed' FROM bot_heartbeat WHERE key = 'bot'\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 60m bot admin refresher 2>&1 | grep -E 'ERROR|Traceback|New tickers:|first load|analysis cache|trade digest|swallowed' | tail -60"
```

`deploys` lists this release itself here; that is expected. Outside the regular session few or no scans find scenarios,
so the durations say nothing yet.

| Look for | Good | Otherwise |
|---|---|---|
| `scans.n` | above 0 | no scan was due: repeat this step over 14:30-15:30 UTC of the next session before calling it passed |
| `cache.hit_share_after_first` | 0.9 or more | near 0: a lane does not report its size, or the version check never matches |
| `cache.evictions`, `cache.entries_max` | 0; about 3 per ticker of both lanes | evictions: the capacity is too small or was reset |
| heartbeat `counts` | no `tracking.trade_digest`, `scan.warming.*`, `scan.run_scan.watchlist_part`, `ops.all_warming` | read `last_error`. A digest count that grows with every alert means it never works: same decisions, no gain |
| `warming.scans` | 0 if nobody added a ticker | Step 8 |
| `ERROR`, `Traceback` | none that was not there before | `prod-incident` |

- [ ] **Step 8: Name what is warming**

If `warming.scans` is above 0, list the tickers. Save this one-off as `<scratchpad>/warming_tickers.py`; it is not committed:

```python
"""Which tickers the scans of a range left out. Read-only."""
import sys
from datetime import datetime

sys.path.insert(0, ".")
from swingbot.core.infra.telemetry_archive import telemetry_rows      # noqa: E402

since, until = (datetime.fromisoformat(stamp.replace("Z", "+00:00")) for stamp in sys.argv[1:3])
seen = {}
for row in telemetry_rows(since):
    if row.get("at") and since <= datetime.fromisoformat(row["at"]) < until:
        for ticker in row.get("warming") or []:
            seen.setdefault(ticker, []).append(row["at"])
print(f"{len(seen)} ticker(s)")
for ticker, scans in sorted(seen.items()):
    print(f"{ticker}: {len(scans)} scan(s), {scans[0]} to {scans[-1]}")
```

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - <start> <start plus 1 h>" < <scratchpad>/warming_tickers.py
```

A ticker that somebody just added and that left the list again is the feature at work. A ticker still listed in the last scan,
30 minutes or more after its first, cannot be loaded: find its `first load of <ticker>` line in `logs/refresher.log` and name
ticker and reason to the partner. Changing the watchlist is the partner's decision. A ticker that **traded before this
release** and is now warming is a fault of this release: go to Step 9.

- [ ] **Step 9: If something is wrong**

- **Plans, stops, closes, alert content, a known ticker missing from the scans, or a kill switch that engaged:** run the
  `prod-incident` skill at once and offer the partner the rollback (`scripts/ops/rollback_code.sh`, through `/rollback`). No data
  has to be undone.
- **Only speed or memory disappoints:** nothing is urgent, because every part falls back to the older path. Tell the
  partner, and let V282-18 read the full session.
- **The cache grows past its size:** with the partner's yes, `STRUCTURE_CACHE_MAX=0` through `mirror-prod`
  (`DEPLOY_HETZNER.md` § v282). V282-18 cannot judge the cache while it is off.

- [ ] **Step 10: Record and commit**

Append to `SPEC`, at the end of `## Results`, every `<...>` filled:

```markdown
### Release A (<timestamp> UTC)

Bot <version>, started <StartedAt> UTC. First hour: <n> scans, cache hit share <share>, <n> evictions, <n> cache entries,
fallbacks counted: <none, or each tag with its count>, tickers warming at its end: <none, or each one with its reason>.
V282-18 reads <AD>, the first full NYSE day whose session starts with 24 h of bot uptime. No deploy may land before that
session ends.
```

```bash
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md
git commit -m "docs(v282): release A live, first hour checked"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only. Every push to `main`
deploys, docs included: leave this commit unpushed until `AD` is over.

### Task V282-18: Release A's session

**Model:** sonnet — fixed readings against fixed bars; a missed bar goes to the partner, not to a code change.

**Files:**
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (`## Results`)
- Modify: `docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md` (`## Handoff`)

**Interfaces:**
- Consumes: `### Before (<BD>)` (V282-16); `AD` and the bot's start time (V282-17); the report's `verdicts`.
- Produces: `### After release A (<AD>)` under Results; the measured cost of the reads the spec left alone; a Handoff item that
  says whether release B may ship, which V282-24 greps for (`Release A read (`).

**What this session can and cannot judge:**

| Bar | In this session |
|---|---|
| Analysis of busy scans minus quiet ones, cache hit share, lowest `MemAvailable` | release A's own bars: judged now |
| Crawl p50, live prices p50, scan duration p50 / p95 | recorded. Release B does most of this work; V282-25 reads it and V282-27 judges it |
| Scan start to simple alert | `WAIT` while `ALERT_SIMPLE_FIRST` is off (V282-26) |
| Scan duration with 10 tickers added | judged in V282-27 with the partner's yes. Add no tickers here |

- [ ] **Step 1: Check the uptime**

On `AD`, before 14:30 UTC:

```bash
bash scripts/ops/ssh-hetzner.sh "date -u && docker inspect -f '{{.Name}} {{.State.StartedAt}} restarts={{.RestartCount}}' swing-bot swing-bot-admin swing-refresher"
```

Expected: the bot's `StartedAt` is at least 24 h before the session. Otherwise `AD` moves to the next full NYSE day.
A `restarts` above 0 that nobody can explain is looked at first (`prod-incident`).

- [ ] **Step 2: Read the session**

After 21:00 UTC:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <AD>T14:30Z --until <AD>T21:00Z" < scripts/perf/scan_goal_report.py
bash scripts/ops/ssh-hetzner.sh "LC_ALL=C sar -r -f /var/log/sysstat/sa<DD> -s 14:30:00 -e 21:00:00" \
  | awk '$3 ~ /^[0-9]+$/ && (m == "" || $3 + 0 < m) { m = $3 + 0 } END { printf "%d MB\n", m / 1024 }'
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -c \"SELECT doc->'swallowed' FROM bot_heartbeat WHERE key = 'bot'\""
```

Check first that `deploys` and `missing_event_files` are `[]` and that `scans.n` is 60 or more.

If `warming.scans` is above 0, run V282-17 Step 8's script over the session and name every ticker. One that is listed in
every scan cannot be loaded: tell the partner, and do not read `warming_over_p50_s` while it is there, because then every scan is
a warming scan.

- [ ] **Step 3: Read the alert stages**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE '^<AD> (14:[345]|1[5-9]|20).*early timing' logs/bot.log*" | python -c "
import re, statistics, sys
stages = {}
for line in sys.stdin:
    for name, value in re.findall(r'(\w+)=([\d.]+)s', line):
        stages.setdefault(name, []).append(float(value))
for name, values in stages.items():
    print(f'{name}: n={len(values)} median={statistics.median(values):.1f}s max={max(values):.1f}s')
"
```

These are the re-quote, gating and planning stages that the spec's Out of scope leaves for this reading (8.1 s in its one
sample). `logged` is the paper trade, balance sum and shadow sizing included; `queued` includes the chart while
`ALERT_SIMPLE_FIRST` is off. Under 5 alerts, give the single values and call nothing a median.

- [ ] **Step 4: Time the three reads that release A left alone**

`update_open_trades` and `mark_near_close` have no clock of their own. Their cost is one full read of `trades` per call
that closes a trade or flips its near-level flag. `log_trade`'s balance sum is `account._sum_realized_pnl`, once per
logged trade. Time those reads, then count the calls.

Save this one-off as `<scratchpad>/time_left_alone.py`; it is not committed. It was run against production on 2027-01-01:

```python
"""The reads v282 left alone, timed in the bot container. Read-only, a one-off."""
import sys
import time

sys.path.insert(0, ".")
from swingbot.core.db.engine import get_engine                      # noqa: E402
from swingbot.core.planning import account                          # noqa: E402
from swingbot.core.tracking import performance, trade_digest        # noqa: E402


def timed(name, call, runs=10):
    seconds = []
    for _ in range(runs):
        started = time.perf_counter()
        call()
        seconds.append(time.perf_counter() - started)
    later = sorted(seconds[1:])
    print(f"{name}: first={seconds[0]:.3f}s median={later[len(later) // 2]:.3f}s max={later[-1]:.3f}s")


with get_engine().connect() as conn:
    print("read_only =", conn.exec_driver_sql("SHOW transaction_read_only").scalar())
print("trades =", len(performance._load_trade_records()))
timed("full read (update_open_trades, mark_near_close)", performance._load_trade_records)
timed("balance sum (log_trade)", account._sum_realized_pnl)
trade_digest.install()                                              # in this process only
timed("digest check", lambda: trade_digest.read(performance._load_trade_records))
print("digest:", trade_digest.stats())
```

After the close, so that it takes no time from the session's scans:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T -e PGOPTIONS='-c default_transaction_read_only=on' bot python -" < <scratchpad>/time_left_alone.py
```

Expected: `read_only = on`, then the four figures; `digest:` with `fallbacks` 0. On 2027-01-01 a full read of 1,899 trades
took 1.28 s and the balance sum 0.29 s. Measured after the close these are the low end: in a busy scan they share one core.

The calls of the session:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE '^<AD> (14:[345]|1[5-9]|20).*(open trade\(s\) closed this scan|newly near their stop-loss)' logs/bot.log*"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -c \"SELECT count(*) FROM trades WHERE opened_at >= '<AD> 14:30+00' AND opened_at < '<AD> 21:00+00'\""
```

Each `closed this scan` line is one `update_open_trades` call that read everything. Each `newly near` line names how many
flags were set, one read each; a flag that is cleared logs nothing, so this count is a lower bound. Trades with a plan are
closed by `plan_manager` and never by `update_open_trades`, so 0 is a normal answer. The last figure is the number of balance sums.

- [ ] **Step 5: Check that the decisions did not change**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE '^<AD> (14:[345]|1[5-9]|20).*\[(WARNING|ERROR)\]' logs/bot.log*" \
  | sed -E 's/^[^ ]+ [^ ]+ //; s/\[s-[0-9a-z]+\]/[-]/; s/[0-9]+(\.[0-9]+)?/N/g' | sort | uniq -c | sort -rn | head -40
```

Compare with the same command over `<BD>`. A kind of warning that is new and comes from `scan_run`, `structure`, `warming`,
`trade_digest`, `performance` or `rth_guard` is a finding: read its lines before going on. If a trade was issued, open its
alert: level statistics, score and share count must be present and plausible.

- [ ] **Step 6: Record it**

Append to `SPEC`, at the end of `## Results`, every `<...>` filled:

```markdown
### After release A (<AD>)

Bot <version>, session 14:30-21:00 UTC, bot uptime at its start <h> h, <n> scans over <tickers> tickers.

| Figure | Before (<BD>) | After release A | Bar | Verdict |
|---|---|---|---|---|
| Analysis, 10 or more scenarios minus none (scans) | <s> s | <s> s (<busy_n> and <quiet_n>) | ≤ 4 s | <PASS, MISS or WAIT> |
| Cache hit share after the first scan | <share> | <share> | ≥ 90 % | <PASS or MISS> |
| Lowest `MemAvailable` | <MB> MB | <MB> MB | ≥ 1.0 GB | <PASS or MISS> |
| Scan duration p50 / p95 | <s> / <s> s | <s> / <s> s | ≤ 25 / 30 s | after release B |
| Crawl p50 | <s> s | <s> s | ≤ 8 s | after release B |
| Live prices p50 | <s> s | <s> s | ≤ 4 s | after release B |
| Scan start to alert posted p50 / p90 (alerts) | <s> / <s> s (<n>) | <s> / <s> s (<n>) | no bar | — |
| Highest bot `rss_mb`; cache entries / evictions | <MB> MB | <MB> MB; <n> / <n> | no bar | — |

Fallbacks counted since the start: <none, or each tag with its count and last error>. Tickers warming: <none, or each one
with its reason>. New kinds of warning: <none, or quoted>.

| Left alone by release A | Per call (after the close) | Calls in the session | Together |
|---|---|---|---|
| `update_open_trades`, a trade closes | <s> s | <n> | <s> s |
| `mark_near_close` | <s> s | at least <n> | <s> s |
| `log_trade`'s balance sum | <s> s | <n> | <s> s |
| For comparison: one digest check | <s> s | — | — |

Alert stages (median s, <n> alerts; before in brackets): <picked, quoted, requoted, gated, fitted, planned, logged, queued, total>.
```

- [ ] **Step 7: Decide on release B**

| Result | Decision |
|---|---|
| Hit share and memory `PASS`, scenario bar `PASS`, no new kind of warning | **Go** |
| The same, but the scenario bar is `WAIT` (fewer than 5 scans of a kind) | **Go.** Release B changes no analysis code, so the bar is read again in V282-25's session. On 2026-12-31 only 1 of 78 scans was busy: waiting here could take weeks |
| Any of the three `MISS`, or scan duration p50 above the "before" column | **Stop.** One `AskUserQuestion` with both columns: find the cause first (recommended), ship release B anyway, or roll back |
| A decision, a level, a size or an alert that differs | **Stop.** `prod-incident`, and offer the partner the rollback |

Where to look first after a miss, without changing code under this task:

- **Scenario bar:** a `tracking.trade_digest` count in the heartbeat (the digest fell back), else `time_left_alone.py`'s digest
  check: it should be far below the full read.
- **Hit share:** `cache.evictions` above 0 (size), or hits that are low in every scan with 0 evictions (the prefix moves).
- **Memory:** `rss_mb_max` against the "before" column. The ceiling counts entries, not bytes: a ticker with a
  full-history yfinance file needs about 1.5 MB instead of 0.2 MB.

Whether the three reads left alone deserve their own spec is the partner's question at V282-27, with this table. It does
not hold up release B.

- [ ] **Step 8: Hand over and commit**

Add to the index's `## Handoff`, as the next numbered item:

```markdown
<n>. **Release A read (<AD>):** bot <version>, busy minus quiet analysis <before> -> <after> s <verdict>, hit share <share> <verdict>,
    memory <MB> MB <verdict>, scan p50 / p95 <before> -> <after> s. Warming for good: <none, or tickers>.
    Release B <may ship / waits for the partner: reason>.
```

```bash
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md
git commit -m "docs(v282): release A read over one full session"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.
