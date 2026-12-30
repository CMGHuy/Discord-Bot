# v281 — Production headroom — Part 6: docs, release 2 and acceptance

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-22-v281-production-headroom-design.md](../specs/2026-12-22-v281-production-headroom-design.md)
**Index:** [2026-12-22-v281-production-headroom_0-index.md](2026-12-22-v281-production-headroom_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope: V281-17 documents the finished code. V281-18 ships parts 4 and 5. V281-19 reads one full day, gives every
acceptance bar a verdict and decides per process whether the heap trim stays. V281-20 is **conditional**: it runs only
after a missed memory bar **and** the partner's yes.

Order: strictly 17 → 18 → 19 → 20. The controller runs 18 and 19. Every push, `.env` change and cron waits for the partner.

# Phase 2 — Docs, release 2 and acceptance

### Task V281-17: Docs: the switch, the reads, the traps

**Model:** haiku — four documents, exact text given below.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new section before `## Not scheduled yet: the option-chain archive`)
- Modify: `docs/claude/known-traps.md` (new section at the end)
- Modify: `docs/claude/architecture.md:36-40,89` (one clause, one paragraph)
- Modify: `AGENTS.md:203` (one clause)

**Interfaces:**
- Consumes: the merged names of V281-2, V281-5b, V281-8, V281-12, V281-13, V281-14, V281-15 and V281-16.
- Produces: `### v281 production headroom` in `DEPLOY_HETZNER.md`; V281-19 and V281-20 edit it.

**Rules:**
- `AGENTS.md` stays under Codex's 32 KiB (32,768 bytes as git stores it, LF). It stands at 32,601, so the clause below
  is all that fits. No test checks the size; Step 5 does. `CLAUDE.md` does not change.
- Do not name a ticker with a held bar: which ones are still held is not verified (index, Handoff 1).

- [ ] **Step 1: Check that the names in the text exist**

```bash
git grep -nE "def (owed_notices|for_ticker|open_count|ticker_trades|settled_trades|realized_rows|_spot_batch_worker|_same_bars|_persist|trim|ensure_started)\b" -- swingbot
git grep -n "HEAP_TRIM" -- swingbot/config.py .env.example
```

Expected: every name at least once, and `HEAP_TRIM` in both files. A name that differs in the code wins: use it in the text below.

- [ ] **Step 2: `DEPLOY_HETZNER.md`**

Insert directly above `## Not scheduled yet: the option-chain archive`:

````markdown
### v281 production headroom

Two code-only releases, no migration. The first narrows the plan and trade reads. The second fetches the spot metals
in one worker, stops rewriting unchanged Alpaca bar files and gives freed memory back to the kernel. Either one is
undone with `/rollback`.

| Setting | Default | Effect |
|---|---|---|
| `HEAP_TRIM` | `on` | the process calls glibc's `malloc_trim(0)` after its heavy work; `off` skips the call |

Not in `.env` until changed, so the default applies. Owner: the partner. **Removed at v276's close-out**, with
`swingbot/core/infra/heap_trim.py` and its calls; earlier for a process where a trim returns under 50 MB.

| Process | When it trims |
|---|---|
| `bot` | after each `run_scan`, in a background task that delays no alert; a trim still running makes the next one skip |
| `refresher` | after each snapshot batch, in the worker thread |
| `admin` | every 10 minutes, in one daemon thread started by the first request |

Each trim logs one INFO line in that process's log:
`heap trim process=<name> before_mb=<f> after_mb=<f> returned_mb=<f> ms=<d>`

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -h 'heap trim process=' logs/bot.log logs/refresher.log logs/admin.log | tail -20"
```

Switch it off without a deploy (ask the partner first, then mirror the change here):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py HEAP_TRIM off && docker compose kill -s HUP bot"
```

The refresher and the admin notice the changed `.env` themselves: the refresher on its next tick, the admin on its next request.

Read-only report over a range (UTC): scan phases, `cancel_precision` build time, trims per process, deploys inside it.

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <date>T14:30Z --until <date>T21:00Z" < scripts/perf/headroom_report.py
```
````

- [ ] **Step 3: `known-traps.md`**

Append at the end of the file:

```markdown

## Narrow store reads, unchanged bars and the heap trim (v281)

- **A failed plan read raises; it never answers an empty list.** "No open plans" would stop the stop-loss checks.
  Do not wrap `open_plans()`, `owed_notices()` or `for_ticker()` in a handler that returns `[]`.
- **Inside a `read_memo` scope the narrow reads filter the memoised rows; outside they query.** Never store a
  partial set under `PLANS`, `TRADES` or `TRADE_ROWS`: the next reader would take it for the whole table. A call
  that passes a `conn` never uses the memo.
- **SQL narrows, Python decides.** `owing_notices` drops only the empty forms, and `realized_rows` flags a trade with
  legs so that its full row is read. A row in doubt is read, never dropped.
- **A new `PlanStore` read needs three more places:** `rollback_smoke.ReadOnlyPlanStore`, the fake stores under
  `tests/scanning/`, and a counting test if the monitor or the scan calls it.
- **Do not bring `store.all()` or a bare `get_stats()` back into a per-ticker or per-tick path.** Use
  `open_count()`, `ticker_trades(ticker)`, `settled_trades(level)` or `for_ticker(ticker)`.
- **An Alpaca bar file's mtime means "content changed", not "last checked".** `daily_delta._persist` skips an equal
  frame. The yfinance file is always written, because `data_refresh.is_stale` and the admin read its mtime.
- **Spot metals share one worker.** The one-by-one fallback runs only after a crash, never after a timeout, which
  would spend the scan's time twice.
- **`heap_trim.trim` belongs after heavy work, off the event loop, and never raises.** `run_scan` does not await it.
  It does nothing on Windows and musl, so a local run shows no `heap trim` line.
  `HEAP_TRIM` goes at v276's close-out (`docs/deploy/DEPLOY_HETZNER.md` § v281 production headroom).
```

- [ ] **Step 4: `architecture.md` and `AGENTS.md`**

In `architecture.md`, in the `core/infra/` item, replace

```text
the admin-only per-process snapshot behind that memo, see `ADMIN_STORE_SNAPSHOT`), plus the four that predate the
```

with

```text
the admin-only per-process snapshot behind that memo, see `ADMIN_STORE_SNAPSHOT`;
  v281 `heap_trim.py`, `malloc_trim(0)` after heavy work), plus the four that predate the
```

In the same file, directly above `## Entry-signal single source`, insert:

```markdown
**Narrow store reads (v281).** The monitor and the scan ask Postgres only for the rows they need. `PlanStore.get_record`, `open_plans`, `owed_notices` and `for_ticker` go through `PlanRepository`; `TradeLog.open_count`, `ticker_trades`, `settled_trades` and `open_trade_for_ticker` through `TradeRepository`; `account._sum_realized_pnl` over `realized_rows`. Reports and once-a-day jobs keep `all()` / `records()`. The bot holds no plan or trade cache: `poll` reads each plan again just before its step. Traps: `known-traps.md` § Narrow store reads, unchanged bars and the heap trim (v281).
```

In `AGENTS.md`, in the `known-traps.md` item, replace

```text
v267 23h plan lifecycle (`ext_brake`, heat at issue).
```

with

```text
v267 23h plan lifecycle (`ext_brake`, heat at issue),
  v281 narrow store reads (a failed read raises, never `[]`) and `HEAP_TRIM`.
```

- [ ] **Step 5: Verify**

```bash
python -c "print(len(open('AGENTS.md', 'rb').read().replace(b'\r\n', b'\n')))"
python scripts/dev/doc_section.py docs/claude/known-traps.md "Narrow store reads, unchanged bars and the heap trim (v281)"
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
```

Expected: at most `32768`; the section is printed; `0 failed`. Over the cap: shorten another clause of the same item, drop no rule.

- [ ] **Step 6: Commit**

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/claude/known-traps.md docs/claude/architecture.md AGENTS.md
git commit -m "docs(v281): the heap trim switch, the narrow reads and their traps"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-18: Release 2: spot, bar writes, trim

**Model:** sonnet — a fixed release sequence; every production step waits for the partner.

**Files:**
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`
- Modify: `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md` (`## Results`)
- Modify: `docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md` (`## Handoff`)

**Interfaces:**
- Consumes: V281-12 to V281-17, all reviewed; V281-11's Handoff item saying that phase 2 may merge; the report's JSON keys.
- Produces: the deployed final code and its deploy stamp, which V281-19 reads over a full day.

**Rules:**
- **The controller runs this task, not an unattended implementer.** Steps marked PARTNER need a yes in that session.
- `HEAP_TRIM` defaults to `on`, so this release needs no `.env` change.
- Push after the US close (21:00 UTC; 20:00 UTC from 14 March 2027), and not on an evening when the partner is away.
- The first hour only proves that the new code runs. V281-19 gives the verdicts.

- [ ] **Step 1: Check that phase 2 may merge**

```bash
grep -n "Release 1 read back" docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md
```

Expected: one item that ends in "Phase 2 may merge". No item, or "waits for the partner": stop here.

- [ ] **Step 2: Merge phase 2 to `main`**

Follow the `worktree-lifecycle` skill (another session may have moved `main`; v272 and v276 touch `scan_run.py`,
`config.py`, `app.py` and `.env.example` too, index Handoff 12). If the merge had conflicts, rerun the narrow test file of each
file that conflicted. Then, conflicts or not:

```bash
python scripts/dev/complexity_gate.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
```

Expected: nothing new from the gate, `0 failed`.

- [ ] **Step 3: Bump the bot by a patch, then regenerate the history**

The number is computed from `VERSION.json` as it is on `main` now:

```bash
python - <<'PY'
import datetime, json, pathlib
path = pathlib.Path("VERSION.json")
doc = json.loads(path.read_text(encoding="utf-8"))
major, minor, patch = doc["bot"].split(".")
doc["bot"] = f"{major}.{minor}.{int(patch) + 1}"
doc["bot_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
print(doc["bot"])
PY
BOT=$(python -c "import json; print(json.load(open('VERSION.json'))['bot'])")
git add VERSION.json
git commit -m "release(bot): $BOT -- one spot worker, no rewrite of unchanged bars, freed memory returned (v281, release 2)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(bot): $BOT -- one spot worker, no rewrite of unchanged bars, freed memory returned (v281, release 2)"
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
```

Expected: `0 failed`. The bump is committed before the regeneration: the generator reads `git log`. `ui` does not change.

- [ ] **Step 4: PARTNER — ask for the push**

First list what the push would carry, other sessions' commits included:

```bash
git fetch origin
git log --oneline origin/main..main
```

Ask with `AskUserQuestion`: the commit list, the new bot version, "code only, no migration, `HEAP_TRIM` on by default and
off without a deploy, rollback with `/rollback`". Only after a yes:

```bash
git push origin main
```

- [ ] **Step 5: Watch CI and the deploy**

```bash
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <id> --exit-status
```

Run the watch in the background. Red: read the failing tests (`gh run view <id> --log-failed`), fix and rerun each alone,
commit; a new push needs a new yes. A failed **deploy job** touches production: stop and tell the partner.

Green: check that the new version runs, and note the three start times:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps bot admin refresher && docker compose exec -T bot cat VERSION.json && docker inspect -f '{{.Name}} {{.State.StartedAt}} restarts={{.RestartCount}}' swing-bot swing-bot-admin swing-refresher"
```

Expected: three healthy containers, Step 3's bot version, `restarts=0`.

- [ ] **Step 6: Check the first hour**

One hour after the latest `StartedAt`, with that stamp as `<start>` (whole seconds, for example `2027-01-05T21:34:10Z`):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <start> --until <start plus 1 h>" < scripts/perf/headroom_report.py
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 60m bot admin refresher 2>&1 | grep -E 'ERROR|Traceback|heap.trim|spot (fetch|quote)|daily_delta|trade_monitor' | tail -60"
```

| Look for | Good | Otherwise |
|---|---|---|
| `heap_trim.admin.n` | 5 or 6 | 0: the job never started. The container's own health check is a request, so a missing visit is no excuse |
| `heap_trim.bot.n` | equals the number of `run_scan` calls that ended (a manual or recap scan counts, the short lane does not) | 0 with `scans.n` above 0: the background task fails or never starts |
| `heap_trim.refresher.n` | at least 1 once a snapshot was built | 0 with builds in the log: the call is misplaced |
| Spot lines | no `spot fetch failed or timed out` | the shared worker crashes or runs out of time |
| `ERROR`, `Traceback` | none that was not there before | `prod-incident` |

If `scans.n` is 0 because no scan was due after the close, repeat both commands over 14:30-15:30 UTC of the next session
for the bot, the refresher and the spot lines, before calling the check passed.

- [ ] **Step 7: If something is wrong**

- **Plans, stops, closes or alerts:** run the `prod-incident` skill at once and offer the partner the rollback
  (`scripts/ops/rollback_code.sh`, through `/rollback`). It returns to release 1, which stays valid.
- **Only the trim misbehaves** (errors, or a long `ms_p95` with slower scans): offer the partner the switch. After a yes, through `mirror-prod`:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py HEAP_TRIM off && docker compose kill -s HUP bot"
```

  Then write the value and the timestamp into `DEPLOY_HETZNER.md` § v281 production headroom and commit. V281-19 cannot judge the
  trim or the memory bar while it is off: fix the cause and release again first.

- [ ] **Step 8: Record and commit**

Append to the spec's `## Results`, every `<...>` filled:

```markdown
### Release 2: spot, bar writes and heap trim

Bot <version>, deployed <timestamp> UTC. First hour: <n> scans, <n> `cancel_precision` builds, no new errors.

| Process | Trims | Median MB returned | p95 ms |
|---|---|---|---|
| `bot` | <n> | <MB> | <ms> |
| `refresher` | <n> | <MB> | <ms> |
| `admin` | <n> | <MB> | <ms> |

These are first-hour figures, not a verdict: the 50 MB rule is judged after 24 h of uptime.
```

Add to the index's `## Handoff`, as the next numbered item:

```markdown
<n>. **Release 2 live (<timestamp> UTC):** bot <version>, first hour clean. V281-19 reads <AD>, the first full NYSE day that
    starts its session with 24 h of uptime. No deploy may land on that day.
```

```bash
git add docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md
git commit -m "docs(v281): release 2 live, first hour checked"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-19: Acceptance reading and the trim decision

**Model:** sonnet — fixed readings against fixed bars; a missed bar goes to the partner, not to a code change.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md` (`## Results`)
- Modify: `docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md` (`## Handoff`, the V281-20 ledger row)
- Only where a process fails the 50 MB rule: the files of Step 6, and `VERSION.json` with `swingbot/admin/version_history.json`

**Interfaces:**
- Consumes: V281-11's `D0` figures in the spec's Results; V281-18's start times; the report's keys
  `cpu.between_scans.cores_mean`, `scans.*`, `cancel_precision.ms`, `heap_trim.<process>.{n, returned_mb_median, ms_p95}`,
  `deploys`, `log_starts`.
- Produces: a verdict per bar; the scan p95 that v276 compares with; the keep or remove decision per process; whether V281-20 runs.

**Rules:**
- **The controller runs this task, not an unattended implementer.** Steps marked PARTNER need a yes in that session.
- `AD` is one full NYSE day whose session **begins** with at least 24 h of uptime in all three containers. A push on Monday evening
  gives Wednesday; a push on Friday evening gives Monday.
- Not a full day: weekends, 1 January, 18 January (Martin Luther King Jr. Day), 15 February and 26 March 2027, and early closes.
- The session is 14:30-21:00 UTC until 12 March 2027, and 13:30-20:00 UTC from 15 March. Shift every time below if it applies.
- `cancel_precision` is judged over the **whole UTC day** `AD`, because the bar is per day. Everything else is judged over the session.
- A deploy inside a range (`deploys` not empty), or a `log_starts` later than `since`, makes that range worthless. Take the next full day.
- The bars are fixed. No reading is repeated because its result was unwelcome.

- [ ] **Step 1: Check the uptime, then sample the CPU over the session**

On `AD`, before 14:30 UTC:

```bash
bash scripts/ops/ssh-hetzner.sh "date -u && docker inspect -f '{{.Name}} {{.State.StartedAt}} restarts={{.RestartCount}}' swing-bot swing-bot-admin swing-refresher"
```

Expected: every `StartedAt` is at or before 14:30 UTC of the day before `AD`. Otherwise `AD` moves to the next full day.
A `restarts` above 0 that nobody can explain is a finding: look at it first (`prod-incident`).

At 14:30 UTC, as a background command (it runs 380 minutes), with a **new** file name:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --cpu-minutes 380 --cpu-file /tmp/headroom_v281_final.jsonl" < scripts/perf/headroom_report.py
```

If the connection drops, run the same command again: it carries on from the file. If the session is over by then, use
`--cpu-minutes 0` to report what is on file.

- [ ] **Step 2: Read the session**

After 21:00 UTC:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <AD>T14:30Z --until <AD>T21:00Z" < scripts/perf/headroom_report.py
```

The monitor's warnings, one line per kind with its count:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE '^<AD> (14:[345]|1[5-9]|20).*\[(WARNING|ERROR)\].*(trade_monitor|plan_manager)' logs/bot.log*" \
  | sed -E 's/^[^ ]+ [^ ]+ //; s/\[s-[0-9a-z]+\]/[-]/; s/[0-9]+(\.[0-9]+)?/N/g' | sort | uniq -c | sort -rn
```

The lowest `MemAvailable` of the session (`<DD>` is the day of the month; `kbavail` is the third column):

```bash
bash scripts/ops/ssh-hetzner.sh "LC_ALL=C sar -r -f /var/log/sysstat/sa<DD> -s 14:30:00 -e 21:00:00" \
  | awk '$3 ~ /^[0-9]+$/ && (m == "" || $3 + 0 < m) { m = $3 + 0 } END { printf "%d MB\n", m / 1024 }'
```

- [ ] **Step 3: Read the whole day for `cancel_precision`**

After midnight UTC, with `<AD+1>` the next calendar date:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <AD>T00:00Z --until <AD+1>T00:00Z" < scripts/perf/headroom_report.py
```

Use only `cancel_precision` from this output: `ms / 1000` is the day's build time in seconds. `log_starts.refresher` must be
earlier than `<AD>T00:00Z`.

- [ ] **Step 4: Rerun the parity tests**

The row "alerts and exits" rests on these. CI skips the ones that need the database, so run them here, after one
`/replicate-prod-db` in this session:

```bash
for t in tests/db/test_plans_repository.py tests/db/test_trades_narrow_reads.py \
         tests/planning/test_plan_store_narrow_reads.py tests/planning/test_poll_load_budget.py \
         tests/planning/test_sum_realized_pnl_db.py tests/tracking/test_trade_log_narrow_reads.py \
         tests/scanning/test_strategy_pass_dedup_store.py tests/scanning/test_track_record_read.py \
         tests/scanning/test_reversal_reads.py; do
  python scripts/dev/testrun.py file $t || echo "FAILED $t"
done
```

Expected: `0 failed`, no skips, no `FAILED` line.

- [ ] **Step 5: Give every bar its verdict**

| Bar | Figure | Pass |
|---|---|---|
| Bot CPU between scans | `cpu.between_scans.cores_mean` (Step 1) | ≤ 0.05 |
| Crawl p50 | `scans.crawl_p50_s` (Step 2) | ≤ 14 |
| `cancel_precision` per day | `cancel_precision.ms / 1000` (Step 3) | ≤ 600 s |
| Lowest `MemAvailable` | the `sar` line (Step 2) | ≥ 1024 MB |
| Alerts and exits | Step 4, and the warning kinds of Step 2 against `D0`'s | all green, no new kind |

Recorded without a bar: `scans.scan_p95_s` (v276's pass A baseline) and `scans.analysis_p50_s`.

Append to the spec's `## Results`, every `<...>` filled:

```markdown
### Acceptance (<AD>)

Bot <version>. Session 14:30-21:00 UTC, uptime at its start <h> h; `cancel_precision` over the whole UTC day.

| Bar | Before | After | Pass | Verdict |
|---|---|---|---|---|
| Bot CPU between scans, cores (windows) | <D0 mean> (<n>) | <mean> (<n>) | ≤ 0.05 | <PASS or MISS> |
| Crawl p50 | <D0> s | <s> s | ≤ 14 s | <PASS or MISS> |
| `cancel_precision` build time per day | 2,932 s | <s> s (<n> builds) | ≤ 600 s | <PASS or MISS> |
| Lowest `MemAvailable` | <D0> MB | <MB> MB | ≥ 1.0 GB | <PASS or MISS> |
| Alerts and exits | — | parity tests green; new warning kinds: <none or quoted> | same decisions | <PASS or MISS> |

No bar: scan p95 <D0> -> <s> s (v276's pass A baseline), analysis p50 <D0> -> <s> s.

| Process | Trims in the session | Median MB returned | p95 ms | Decision |
|---|---|---|---|---|
| `bot` | <n> | <MB> | <ms> | <keep or remove> |
| `refresher` | <n> | <MB> | <ms> | <keep or remove> |
| `admin` | <n> | <MB> | <ms> | <keep or remove> |
```

The decision per process: `returned_mb_median` **under 50 is remove, 50 or more is keep**. There is no other removal rule; a long
`ms_p95` is told to the partner, not acted on. A process with `n` 0 has **no** verdict: find out why it never trimmed.

- [ ] **Step 6: Remove the trim where it returned under 50 MB**

Skip this step if every process keeps its call. Otherwise work in a worktree (`worktree-lifecycle`) and delete, per process:

| Process | Delete in the code | Delete in the tests |
|---|---|---|
| `bot` | in `swingbot/core/scanning/scan_run.py`: the start of the background trim in `run_scan`, its helper, the module-level reference that held the task, the `heap_trim` import | the whole file `tests/scanning/test_run_scan_trim.py` |
| `refresher` | in `swingbot/refresher/snapshot_job.py`: the `heap_trim.trim("refresher")` call in `SnapshotWorker._loop`, the `heap_trim` import | in `tests/admin_snapshots/test_snapshot_worker.py`: only the tests that name `heap_trim` |
| `admin` | the whole file `swingbot/admin/heap_trim_job.py`; in `swingbot/admin/app.py`: its import and the `heap_trim_job.install(app)` call | the whole file `tests/admin/test_heap_trim_job.py` |

If **all three** go, delete the switch as well: `swingbot/core/infra/heap_trim.py`, the `HEAP_TRIM` field in
`swingbot/config.py`, its lines in `.env.example`, its pin in `tests/conftest.py`, `tests/infra/test_heap_trim.py` and `tests/test_config_v281_keys.py`. Keep
`headroom_report.py`: it still reads the old logs.

In `DEPLOY_HETZNER.md` § v281 production headroom, delete the process's row and write
"`<process>`: removed <date>, a trim returned <MB> MB (median)". If all three go, do the same to the setting's table and the
switch-off command, and remove the trim from `known-traps.md`, `architecture.md` and `AGENTS.md`.

Check, for the processes removed:

```bash
git grep -n "heap_trim\|HEAP_TRIM" -- swingbot tests .env.example
python scripts/dev/testrun.py file tests/scanning/test_run_scan_scan_id.py          # bot
python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_worker.py    # refresher
python scripts/dev/testrun.py file tests/admin/test_snapshot_listener.py            # admin
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py             # all three
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py                 # AGENTS.md edited
```

Expected: the grep shows only the processes that stay; `0 failed` in each file that applies.

```bash
git add -A swingbot tests .env.example docs/deploy/DEPLOY_HETZNER.md docs/claude AGENTS.md
git status --short
git commit -m "perf(v281): no heap trim where it returned under 50 MB"
```

Check in `git status` that only this step's files are staged. Merge to `main`, then bump and regenerate:

```bash
python - <<'PY'
import datetime, json, pathlib
path = pathlib.Path("VERSION.json")
doc = json.loads(path.read_text(encoding="utf-8"))
major, minor, patch = doc["bot"].split(".")
doc["bot"] = f"{major}.{minor}.{int(patch) + 1}"
doc["bot_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
print(doc["bot"])
PY
BOT=$(python -c "import json; print(json.load(open('VERSION.json'))['bot'])")
git add VERSION.json
git commit -m "release(bot): $BOT -- no heap trim where it returned under 50 MB (v281)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(bot): $BOT -- no heap trim where it returned under 50 MB (v281)"
git fetch origin
git log --oneline origin/main..main
```

**PARTNER:** after the US close, ask for the push with that commit list and the median figures. After a yes: `git push origin main`, watch
the run (`gh run watch <id> --exit-status`), then check that three healthy containers run the new version.

If the memory bar had **passed**, it passed with the trim in place, so read it once more: Step 1's uptime check and Step 2's `sar` command on the next
day that qualifies as `AD`. Add the figure to the acceptance table as "after the removal"; that figure is the verdict. If the bar was
missed already, do not wait for a second reading: go on to Step 7.

- [ ] **Step 7: PARTNER — report, and ask only what a miss needs**

Tell the partner all five verdicts, the trim decisions and the margin:

| Lowest `MemAvailable` | Tell the partner |
|---|---|
| ≥ 1178 MB (1.15 GB) | comfortable for v276 |
| 1024-1177 MB | passes, but marginal: minus v276's 650-700 MB it leaves little above the required 300 MB, less than one more fetch worker (133 MB) needs |
| < 1024 MB | missed; v276 would not fit |

v276's own capacity gate is unchanged and still decides. Its pass A is taken **after** this release, never before.

Then one `AskUserQuestion` per miss, with the figures in it:

- **CPU:** look for the remaining load in a new spec (recommended), or accept the figure.
- **Crawl p50:** the same two options.
- **`cancel_precision`:** the spec dropped a minimum gap between builds, because inside the gap the admin computes the view itself (about 13 s).
  Take that up in a new spec, or accept the figure.
- **Memory:** a daily restart of `admin` and `refresher` at 09:30 UTC, never the bot (V281-20), or leave it and let v276's gate decide.
- **A new kind of monitor warning, or a red parity test:** no question. Run `prod-incident`.

- [ ] **Step 8: Record the outcome and commit**

Add to the index's `## Handoff`, as the next numbered item:

```markdown
<n>. **Acceptance read (<AD>):** CPU <verdict>, crawl <verdict>, `cancel_precision` <verdict>, memory <MB> MB <verdict>, decisions <verdict>.
    Trim kept in <processes>, removed in <processes or none>. Partner's answers: <each one, or none needed>.
```

In the index's `## Task ledger`, set V281-20's title to one of:

- memory bar met: `SKIPPED: memory bar met`
- missed, and the partner said no: `SKIPPED: partner declined the restart (<date>)`
- missed, and the partner said yes: leave the row as it is and go on to V281-20.

```bash
git add docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md
git commit -m "docs(v281): acceptance read over one full session, trim decided per process"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only. If V281-20 is skipped, run `/close-out`.

### Task V281-20: Conditional: daily restart of admin and refresher

**Model:** sonnet — a small installer, but it writes root's crontab on production, where the bot must never be touched.

**Run this task only if** V281-19 recorded a missed memory bar **and** the partner answered yes to the restart. In every other case the
ledger row says `SKIPPED` and nothing here is done.

**Files:**
- Create: `scripts/ops/install_v281_restart_cron.sh`
- Create: `tests/scripts/test_install_v281_restart_cron.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ v281 production headroom)
- Modify: `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md` (`## Results`), once the effect is read

**Interfaces:**
- Consumes: the partner's yes in the index's `## Handoff`; the fixture `working_bash` of `tests/scripts/conftest.py`;
  `### v281 production headroom` from V281-17.
- Produces: one crontab line at 09:30 UTC. `bash -s -- --remove` deletes it.

**Rules:**
- **Never the bot:** it watches open stops. The line names `admin refresher` and passes `--no-deps`.
- 09:30 UTC lies after the overnight session's end and before the busiest hours. The admin site is away for about half a minute.
- The line calls no script of this repo, so it needs no deploy, and a code rollback cannot break it. For the same reason
  **a rollback does not remove it**; only `--remove` does.
- `%` is special in a crontab line: the line must not contain one.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_install_v281_restart_cron.py`:

```python
"""The v281 daily restart cron (plan v281, V281-20). It runs only on the VM;
these tests run the installer under a stubbed crontab. crontab is an exported
bash function: a stub file is not executable on Windows (the precedent is
tests/scripts/test_v229_cron_scripts.py)."""
import os
import pathlib
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
INSTALLER = REPO / "scripts" / "ops" / "install_v281_restart_cron.sh"
MARKER = "# v281 daily restart of admin and refresher"
OTHERS = ["0 3 * * * /opt/swing-bot/scripts/ops/backup_db.sh",
          "# v116 PITR (installed by install_pitr_crons.sh)",
          "7 * * * * /opt/swing-bot/scripts/ops/restic_hourly.sh"]


@pytest.fixture
def run(tmp_path, working_bash):
    """run(*args) -> (process, crontab lines) against a crontab holding OTHERS."""
    bash = working_bash(INSTALLER, tmp_path)
    if bash is None:
        pytest.skip("no bash that can see host paths")
    store = tmp_path / "cron.txt"
    store.write_text("\n".join(OTHERS) + "\n", encoding="utf-8")
    # The stub reads stdin whole before writing, like the real crontab.
    stub = (f'crontab() {{ if [ "$1" = "-l" ]; then cat "{store.as_posix()}"; '
            f'else d=$(cat); printf "%s\n" "$d" > "{store.as_posix()}"; fi; }}; export -f crontab; ')
    env = {**os.environ, "SWING_BOT_DIR": tmp_path.as_posix()}

    def _run(*args):
        quoted = " ".join(f'"{arg}"' for arg in args)
        out = subprocess.run([bash, "-c", f'{stub} bash "{INSTALLER.as_posix()}" {quoted}'],
                             env=env, capture_output=True, text=True)
        return out, store.read_text(encoding="utf-8").splitlines()

    return _run


def _restart_lines(lines):
    return [line for line in lines if "docker compose restart" in line]


def test_the_script_is_strict_and_lf():
    text = INSTALLER.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text and "sed -i" not in text
    assert b"\r" not in INSTALLER.read_bytes()


def test_it_restarts_admin_and_refresher_at_0930_and_never_the_bot(run, tmp_path):
    out, lines = run()
    assert out.returncode == 0, out.stderr
    base = tmp_path.as_posix()
    assert _restart_lines(lines) == [
        f"30 9 * * * cd {base} && (date -u; /usr/bin/docker compose restart --no-deps admin refresher)"
        f" >> {base}/logs/v281_restart.log 2>&1"]
    services = _restart_lines(lines)[0].split("--no-deps ")[1].split(")")[0].split()
    assert services == ["admin", "refresher"]
    assert "%" not in _restart_lines(lines)[0]
    assert (tmp_path / "logs").is_dir()


def test_installing_twice_leaves_one_line_and_the_other_crons(run):
    run()
    out, lines = run()
    assert out.returncode == 0, out.stderr
    assert len(_restart_lines(lines)) == 1 and lines.count(MARKER) == 1
    assert lines[:3] == OTHERS


def test_remove_undoes_it_and_keeps_the_other_crons(run):
    run()
    out, lines = run("--remove")
    assert out.returncode == 0, out.stderr
    assert lines == OTHERS


def test_remove_without_an_install_changes_nothing(run):
    out, lines = run("--remove")
    assert out.returncode == 0, out.stderr
    assert lines == OTHERS


def test_an_unknown_argument_changes_nothing(run):
    out, lines = run("--delete")
    assert out.returncode == 2 and "usage:" in out.stderr
    assert lines == OTHERS
```

- [ ] **Step 2: Run them to see them fail**

```bash
python scripts/dev/testrun.py file tests/scripts/test_install_v281_restart_cron.py
```

Expected: one failure (`FileNotFoundError`, the script is missing) and five skips, because `working_bash` looks for the
script's path first. After Step 3 there must be **no** skip.

- [ ] **Step 3: Write the installer**

Create `scripts/ops/install_v281_restart_cron.sh`, with LF line endings:

```bash
#!/usr/bin/env bash
# Installs (idempotently) or removes the v281 daily restart of the admin and
# the refresher on the Hetzner VM: the fallback after the missed memory bar
# (plan v281, Task V281-20). 09:30 UTC, after the overnight session's end.
# NEVER the bot: it watches open stops. --no-deps keeps it that way.
# Run ON the VM as root:
#   bash scripts/ops/ssh-hetzner.sh "bash -s" < scripts/ops/install_v281_restart_cron.sh
#   bash scripts/ops/ssh-hetzner.sh "bash -s -- --remove" < scripts/ops/install_v281_restart_cron.sh
# An image or code rollback does not remove the line; only --remove does.
# SWING_BOT_DIR is a test seam; a real run takes the default.
set -euo pipefail

BASE=${SWING_BOT_DIR:-/opt/swing-bot}
MARKER='# v281 daily restart of admin and refresher'
LOG="$BASE/logs/v281_restart.log"
CRON_LINE="30 9 * * * cd $BASE && (date -u; /usr/bin/docker compose restart --no-deps admin refresher) >> $LOG 2>&1"

others() {  # the crontab without this script's two lines
    crontab -l 2>/dev/null | grep -vF "$MARKER" | grep -vF "v281_restart.log" || true
}

case "${1:-}" in
    "")
        mkdir -p "$BASE/logs"
        { others; echo "$MARKER"; echo "$CRON_LINE"; } | crontab -
        ;;
    --remove)
        others | crontab -
        ;;
    *)
        echo "usage: install_v281_restart_cron.sh [--remove]" >&2
        exit 2
        ;;
esac

echo "Crontab now:"
crontab -l
```

- [ ] **Step 4: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_install_v281_restart_cron.py
```

Expected: 6 passed, no skips.

- [ ] **Step 5: Document it**

In `docs/deploy/DEPLOY_HETZNER.md`, at the end of § v281 production headroom, add:

````markdown
**Daily restart of `admin` and `refresher`.** The memory bar was missed on <AD> (lowest `MemAvailable` <MB> MB), so a
crontab line restarts both at 09:30 UTC, with the partner's yes of <date>. Never the bot: it watches open stops. The site
is away for about half a minute. Log: `logs/v281_restart.log`.

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" < scripts/ops/install_v281_restart_cron.sh               # install
bash scripts/ops/ssh-hetzner.sh "bash -s -- --remove" < scripts/ops/install_v281_restart_cron.sh   # remove
```

**A rollback does not remove it:** the line lives in root's crontab, not in the image. Remove it with the second command
when the memory work makes it needless, or when rolling back past v281.
````

- [ ] **Step 6: Commit before touching production**

```bash
git add scripts/ops/install_v281_restart_cron.sh tests/scripts/test_install_v281_restart_cron.py docs/deploy/DEPLOY_HETZNER.md
git commit -m "feat(v281): daily restart cron for the admin and the refresher"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only. Merge to `main`
(`worktree-lifecycle`). With the commit in `git log`, the `mirror-prod` gate is met before the change is made.

- [ ] **Step 7: PARTNER — install it**

Read-only checks first:

```bash
bash scripts/ops/ssh-hetzner.sh "date +%z; crontab -l; docker compose restart --help | grep -- --no-deps"
```

Expected: `+0000` (cron uses the VM's local time; anything else means the hour in the script is wrong: stop), the crontab as it is now
(keep the output: it is the way back), and one `--no-deps` line. Without that option the line would fail every day: stop.

Show the partner the line and the crontab, and ask with `AskUserQuestion`, even though the idea already has a yes. Only after a yes, with
the `mirror-prod` skill:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" < scripts/ops/install_v281_restart_cron.sh
```

Expected: every line of the earlier crontab, unchanged, then the marker and the 09:30 line.

- [ ] **Step 8: Check the first restart**

After 09:35 UTC on the next day:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && tail -8 logs/v281_restart.log && docker compose ps bot admin refresher && docker inspect -f '{{.Name}} {{.State.StartedAt}}' swing-bot swing-bot-admin swing-refresher"
```

Expected: `admin` and `refresher` started at 09:30, all three healthy, and **the bot's start time unchanged**. If the bot restarted, remove
the line at once (the `--remove` command) and tell the partner.

- [ ] **Step 9: Read one session, record it and commit**

On the first full NYSE day that began with a restart, after 21:00 UTC (`<DD>` is the day of the month; from 15 March 2027 the
session is 13:30-20:00 UTC):

```bash
bash scripts/ops/ssh-hetzner.sh "LC_ALL=C sar -r -f /var/log/sysstat/sa<DD> -s 14:30:00 -e 21:00:00" \
  | awk '$3 ~ /^[0-9]+$/ && (m == "" || $3 + 0 < m) { m = $3 + 0 } END { printf "%d MB\n", m / 1024 }'
```

Append to the spec's `## Results`:

```markdown
### Fallback: daily restart (<date>)

`admin` and `refresher` restart at 09:30 UTC since <date>, with the partner's yes. Lowest `MemAvailable` over the session of <day>:
<MB> MB (acceptance reading: <MB> MB). The bar of 1.0 GB is <met or still missed>; the acceptance verdict above stays as it was read.
```

```bash
git add docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md
git commit -m "docs(v281): the daily restart read back over one session"
```

Still under 1024 MB: tell the partner with both figures. v276's capacity gate then decides, and nothing more is built under this plan.
Otherwise run `/close-out`.
