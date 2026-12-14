# v266 — One 23/5 session clock, part 9: release, post-launch measurement, early-close check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V266-21..V266-23. These are operational tasks: they run code that the
earlier parts wrote and change at most one table row.

- **V266-21, the release, before the first overnight session.** It runs on
  `main` once the worktree branch is merged. It pushes, watches CI until it is
  green (the CI `deploy` job is the deploy), checks the VM read-only, pins
  `SESSION_MODEL=23x5` and `RTH_BAR_SOURCE=provider` in the VM `.env` through
  the `mirror-prod` skill, and writes the release record. The version bump
  (bot patch, ui patch) belongs to `/close-out`, not this task.
- **V266-22, the post-launch measurement.** It runs on the first trading day
  after the first overnight session (Monday 2026-12-07 after 16:16 New York at
  the earliest; Tuesday 2026-12-08 after 00:16 New York, which also sees
  Monday's own evening). It runs `scripts/ops/rth_guard_check.py` locally
  with `.env`'s Alpaca keys over the overnight-era dates. It records how
  Alpaca buckets night prints (by calendar day or by trade date), held and
  unexplained fields per ticker against the V266-10 baseline, and the
  yfinance result, then applies the decision table. **`/close-out` runs once
  V266-22 is done.**
- **V266-23, a dated follow-up that does not block close-out.** On or after
  the 2026-12-24 early close, it checks whether after-hours ended at 17:00 or
  at 20:00. If it ended at 17:00, it changes one table row.

**v267 follow-up (recorded by V266-22's Results, not built here):** the
admin `MarketChip` (`frontend/src/app/ui/attention/market-chip.ts`) still
reads the three-state `session`. Overnight it shows MARKET CLOSED while
`phase` is `overnight`. The fix belongs to v267's UI work.

Production rules for every task below: read-only access goes through
`bash scripts/ops/ssh-hetzner.sh "<cmd>"` (call the main checkout's copy,
since the script is uncommitted). Any change goes through the `mirror-prod`
skill: `.env` is edited only with `python3 scripts/ops/env_set.py KEY value`
(in place, never `sed -i`), and is followed by `docker compose kill -s HUP bot`.
No value from `.env` is ever printed. Commands below write `$S` for the wrapper; each shell sets
`S=/e/Documents/Private/Projects/Discord-Bot/scripts/ops/ssh-hetzner.sh` first.

# Phase 3 — Release and after launch

### Task V266-21: Release before launch: deploy, VM checks

**Model:** sonnet — an operational release on production with read-backs and one mirrored `.env` pin; no code is written.

**Deadline:** live on the VM before **2026-12-06 21:00 New York = 2026-12-07 02:00 UTC** (the first overnight session). A CI run takes about half an hour, so push by 2026-12-07 01:00 UTC. If the deadline is missed, still release, and record the time in Results: old code during the first night means a closed-state cadence and the pre-V266-4 lookahead hole, and both end at the deploy.

**Runs on:** the main checkout, on `main`, after the controller has merged the plan's worktree branch (`worktree-lifecycle` skill). This task does not merge.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the `Set` column of the two rows `SESSION_MODEL` and `RTH_BAR_SOURCE` in the `### v266 session clock and RTH-only daily bars` table that V266-20 wrote: replace `at the v266 deploy (V266-21 writes the date)` with the UTC date and time of the pin)
- Modify: `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (new `### Release (V266-21)` subsection at the end of `## Results`, after V266-10's `### Control run, pre-launch` and directly above `## Sources`)

**Interfaces:**
- Consumes: every V266-1..V266-20 commit on `main`; Alembic revision `v266_001` (V266-11); `session.session_model`, `session_phase`, `trade_date`, `is_market_live` (V266-2) and `session_state` (pre-v266); `providers.base.rth_bar_source()` (V266-13); `RefresherHeartbeatRepository.read()` with keys `rth_guard_mismatches`, `rth_guard_unexplained` via `market_refresh.refresher_heartbeat_repo()` (V266-11); `market_updates.status_block(now=None)` with `phase` and `heartbeat.rth_guard_*` (V266-17); V266-10's verdict (case A) in the spec's Results.
- Produces: the release record that V266-22 reads (deploy time, image tag, VM `.env` pins). No code.

- [ ] **Step 1: Preconditions (local, read-only)**

```bash
cd /e/Documents/Private/Projects/Discord-Bot
date -u +%Y-%m-%dT%H:%MZ
git status -sb | head -n 1
git fetch origin && git rev-list --left-right --count origin/main...main
git log --oneline main --grep "v266" | head -n 60
grep -n "### Control run, pre-launch" docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md
python -m alembic heads
```

Expected:
- `## main` with a clean tree.
- `0 <n>`: origin is not ahead and main is ahead by the merged commits. If the left number is not 0, another session pushed. Run `git pull --no-rebase origin main`, then `python scripts/dev/testrun.py changed`. On a conflict, or a failure, stop and return `BLOCKED:` with the conflicted paths or the failing test names.
- The `v266` log names the feat, test and docs commits of V266-1..V266-20 (parts 1-8). A missing task means stop and return `BLOCKED:` naming it.
- The control-run heading is present, and its verdict is case A. Case B, or no heading: `BLOCKED:` (V266-12 must not ship without it).
- **Exactly one** Alembic head, `v266_001`, unless a later plan's revision sits on top of it. Two heads would make `deploy.sh`'s `alembic upgrade head` fail. Stop and return `BLOCKED:` with both ids.

- [ ] **Step 2: Check the deploy hold (read-only)**

```bash
bash /e/Documents/Private/Projects/Discord-Bot/scripts/ops/ssh-hetzner.sh "cat /opt/swing-bot/backups/deploy_hold.json 2>/dev/null || echo 'no deploy hold'"
```

Expected: `no deploy hold`. If a hold is printed, stop and return `BLOCKED:`. A held VM skips the CI deploy, and only the partner releases it (`/rollback --release`).

- [ ] **Step 3: Push and watch CI until green**

```bash
git push origin main
gh run list --branch main --limit 1 --json databaseId,status,conclusion,headSha
```

Check that the run's `headSha` is `git rev-parse main`. Then start the watch with `run_in_background: true` and wait for the exit notification (no polling). `<scratchpad>` is the session's scratchpad directory:

```bash
gh run watch <databaseId> --exit-status > "<scratchpad>/v266-21-ci.log" 2>&1; echo "exit $?" >> "<scratchpad>/v266-21-ci.log"
```

Then `tail -n 3` that log.
- `exit 0`: green. The `deploy` job has run `deploy/deploy.sh` with the published `sha-<12>` image, so go to Step 4.
- A red test job: `gh run view <id> --log-failed > "<scratchpad>/v266-ci-failed.log"`, and read only the failing test names and assertion lines. Fix each one alone (`python scripts/dev/testrun.py file <test>`, never the whole suite), make one scoped commit per fix, push, and watch the new run. A load-sensitive timeout that passes alone is re-run with `gh run rerun <id> --failed` and recorded in Results.
- A red `deploy` job, or a failure after `publish-image`: production is touched. Stop and return `BLOCKED:` with the job name and its last 20 log lines. Never retry a deploy job yourself.

- [ ] **Step 4: Verify the VM (read-only)**

```bash
S=/e/Documents/Private/Projects/Discord-Bot/scripts/ops/ssh-hetzner.sh
bash $S "cd /opt/swing-bot && docker compose ps --format '{{.Service}} {{.Status}} {{.Image}}'"
bash $S "cd /opt/swing-bot && docker compose exec -T bot alembic current"
bash $S "cd /opt/swing-bot && grep -hE 'Traceback|rth_guard|SIGHUP reload' logs/*.log | tail -n 20"
```

Expected:
- `bot`, `admin`, `refresher` (and `db`) `Up ... (healthy)`, the three app services on the image tag `sha-<first 12 of main>`.
- `alembic current` names `v266_001 (head)`, or a later head that descends from it.
- No `Traceback` stamped after the deploy. `rth_guard` lines may already appear if the bot wrote a bar since the deploy. If none appear, that is normal: with a weekend deploy no new bar exists before Monday.

A failed check: stop and return `BLOCKED:` with the line. Rolling back follows the paragraph `**Rolling back past v266 ...**` in `docs/deploy/DEPLOY_HETZNER.md` § Rolling back (`scripts/ops/rollback_to.sh` only for damaged data), and the partner decides on it (`/rollback`). This task never rolls back on its own.

- [ ] **Step 5: Pin the two switches in the VM `.env` (`mirror-prod`)**

Invoke the `mirror-prod` skill first. The change, written down before it is made: the VM file `/opt/swing-bot/.env` gets the lines `SESSION_MODEL=23x5` and `RTH_BAR_SOURCE=provider`. These are the defaults, pinned so that the running values are explicit. It is mirrored by `.env.example` (rows from V266-1, same values) and by the `Set` column of the deploy doc's v266 table (Step 7).

Read first. This prints booleans only, never a value:

```bash
bash $S "cd /opt/swing-bot && python3 -c \"import re;t=open('.env').read();print({k: bool(re.search(r'^'+k+r'=', t, re.M)) for k in ('SESSION_MODEL','RTH_BAR_SOURCE')})\""
```

Then set both and send SIGHUP to the bot (the admin and the refresher pick up the change themselves, per V266-20's reload paths):

```bash
bash $S "cd /opt/swing-bot && python3 scripts/ops/env_set.py SESSION_MODEL 23x5 >/dev/null && python3 scripts/ops/env_set.py RTH_BAR_SOURCE provider >/dev/null && docker compose kill -s HUP bot && echo pinned"
date -u +%Y-%m-%dT%H:%MZ
```

Expected: `pinned`. Write down the UTC time for Step 7. Within a minute the bot log shows a reload line: `bash $S "cd /opt/swing-bot && grep -h 'SIGHUP reload complete' logs/*.log | tail -n 1"`. It reads `0 setting(s) changed` when the defaults were already in force, and that is fine.

Check the mirror locally:

```bash
grep -nE "^(SESSION_MODEL=23x5|RTH_BAR_SOURCE=provider)$" .env.example
```

Expected: both lines. A missing or different line is a V266-1 gap. Fix `.env.example` to these exact lines and commit it in Step 8.

- [ ] **Step 6: Read the clock and the counters inside the containers (read-only)**

Write the probe to the scratchpad, then pipe it into the bot container:

```bash
cat > "<scratchpad>/v266_probe.py" <<'EOF'
import datetime as dt
from swingbot.core.market import session as s
from swingbot.core.marketdata.providers.base import rth_bar_source
from swingbot.core.db.repositories.market_refresh import refresher_heartbeat_repo
ET = s.US_MARKET_TZ
print("model_23x5", s.session_model() == "23x5", "bars_provider", rth_bar_source() == "provider")
for m in [(2026, 12, 6, 21, 30), (2026, 12, 7, 3, 0), (2026, 12, 7, 20, 30), (2026, 12, 11, 20, 30)]:
    t = dt.datetime(*m, tzinfo=ET)
    print(t.strftime("%a %H:%M"), s.session_phase(t), s.trade_date(t), s.is_market_live(t))
print("now", s.session_phase(), s.session_state())
hb = refresher_heartbeat_repo().read() or {}
print("heartbeat", {k: hb.get(k) for k in ("session", "rth_guard_mismatches", "rth_guard_unexplained")})
EOF
bash $S "cd /opt/swing-bot && docker compose exec -T bot python -" < "<scratchpad>/v266_probe.py"
bash $S "cd /opt/swing-bot && docker compose exec -T admin python -c \"from swingbot.admin.api_v1.market_updates import status_block as b; d=b(); print(d['session'], d['phase'], d['heartbeat'].get('rth_guard_mismatches'), d['heartbeat'].get('rth_guard_unexplained'))\""
```

Expected, line by line:
- `model_23x5 True bars_provider True`
- `Sun 21:30 overnight 2026-12-07 True`
- `Mon 03:00 overnight 2026-12-07 True`
- `Mon 20:30 pause None False`
- `Fri 20:30 closed None False`
- `now <phase> <state>`: the phase matches the wall clock, for example `closed closed` on a weekend before Sunday 21:00.
- `heartbeat {'session': <a phase string>, 'rth_guard_mismatches': <int>, 'rth_guard_unexplained': <int>}`. Both counters are integers (0 right after the migration). `session` holds a phase string once the refresher has beaten on the new image (V266-16).
- The admin line reads `<state> <phase> <int> <int>`. If `status_block` raises outside the Flask app context, record `admin probe: app context required` and confirm the admin instead with `bash $S "cd /opt/swing-bot && docker compose exec -T admin python scripts/dev/smoke_spa.py --from-config"` (exit 0). The route's fields are pinned by V266-17's tests.

A `False`, a wrong phase or a missing counter key: stop and return `BLOCKED:` with the probe output.

- [ ] **Step 7: Write the release record**

In `docs/deploy/DEPLOY_HETZNER.md`, in the v266 table, replace both `at the v266 deploy (V266-21 writes the date)` cells with `<YYYY-MM-DD HH:MM> UTC (V266-21)` (the pin time from Step 5).

In the spec, directly above `## Sources`, add:

```markdown
### Release (V266-21, <YYYY-MM-DD HH:MM> UTC)

Deployed through CI run <run id> (image `sha-<12>`, commit `<12>`), live on
the VM at <HH:MM> UTC, <before|after> the first overnight session
(2026-12-07 02:00 UTC). `alembic current`: `<revision>`. VM `.env` pinned
`SESSION_MODEL=23x5`, `RTH_BAR_SOURCE=provider` (mirror-prod; defaults, now
explicit). Probe inside the bot container: Sunday 21:30 `overnight`
(trade date 2026-12-07), Monday 03:00 `overnight`, Monday 20:30 `pause`,
Friday 20:30 `closed`; heartbeat counters <m> held, <u> unexplained.
CI re-runs or fixes: <none | the list>. Version bump left to `/close-out`.
```

- [ ] **Step 8: Commit (on `main`; the controller pushes it with the close-out)**

If Step 5 fixed `.env.example`, commit that alone first:

```bash
git add .env.example
git commit -m "fix(v266): .env.example rows for SESSION_MODEL and RTH_BAR_SOURCE match the VM pins"
```

Then the release record:

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md
git commit -m "docs(v266): release record -- deployed <sha12>, VM pins SESSION_MODEL=23x5, RTH_BAR_SOURCE=provider"
```

Report: the CI run id and its verdict, the image tag, the deploy time relative to the deadline, and the probe lines.

### Task V266-22: Post-launch measurement; Alpaca bucketing; kill-switch decision

**Model:** sonnet — an operational measurement with a fixed decision table and at most one mirrored `.env` flip; no code is written.

**When:** the first trading day after the first overnight session. The verdict run starts **at or after Tuesday 2026-12-08 00:16 New York (05:16 UTC)**. Monday's daily bar is final from Monday 16:16 New York, but the calendar-day span of a day (its own 20:00-24:00 bins) only exists after midnight. A run on Monday evening is allowed as a preview only, and its figures are not the verdict. Any later trading day also works; then `--since 2026-12-06` covers every overnight-era date up to that day.

**Runs:** locally from the plan worktree's root, with `.env`'s Alpaca keys loaded inside the script and never printed (controller decision 2026-12-04, as for V266-10: market data is the same from either machine, and copying files into the production container is not read-only). Production is read only, except for the `mirror-prod` flip in Step 7.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (new `### Post-launch` subsection at the end of `## Results`, after V266-21's `### Release (V266-21 ...)` and directly above `## Sources`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (only in Step 7's rebuild case: the `RTH_BAR_SOURCE` row's `Production value` and `Set` cells of the v266 table)
- Not committed: `logs/v266-postlaunch/` (gitignored: tickers, night-bin counts, rows, summary, run log)

**Interfaces:**
- Consumes: the `scripts/ops/rth_guard_check.py` CLI (V266-9b), with `--since`, `--out`, `--summary` and exit codes 0 clean / 1 held / 2 usage; its functions `load_rows(path)`, `make_fetch(provider, start, end)`, `_provider()`; its summary keys (findings `amend-guard.md`): `{"window", "tickers", "sources": {src: {pairs, checked, held, unexplained, non_trading_dates, unchecked}}, "clean"}`, where `held`/`unexplained` are each `{days, tickers, fields, bucketing, field_windows, last}` and each row's `held`/`unexplained` entries are `{date, fields, bucketing, field_windows}` with windows from `rth_guard.WINDOWS` (`rth`, `extended`, `calendar`, `trade_date`) or `"unexplained"`. The baseline is V266-10's `logs/v266-control/rows.jsonl` in the plan worktree, plus its `### Control run, pre-launch` table in the spec. Also the production log lines `rth_guard mismatch|unexplained ...` and the heartbeat counters (V266-12b, V266-11).
- Produces: the post-launch verdict and the bars' switch state on the VM. `/close-out` runs after this task.

- [ ] **Step 1: Preconditions and the first-night read-back (read-only)**

```bash
date -u +%Y-%m-%dT%H:%MZ
grep -n "### Release (V266-21" docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md
python -c "from swingbot import config; print(bool(config.ALPACA_API_KEY_ID), bool(config.ALPACA_API_SECRET_KEY))"
S=/e/Documents/Private/Projects/Discord-Bot/scripts/ops/ssh-hetzner.sh
bash $S "cd /opt/swing-bot && grep -hE 'rth_guard (mismatch|unexplained|rewrite held)' logs/*.log | tail -n 40"
bash $S "cd /opt/swing-bot && grep -hcE 'rth_guard mismatch' logs/*.log; grep -hcE 'rth_guard unexplained' logs/*.log"
printf '%s\n' 'from swingbot.core.db.repositories.market_refresh import refresher_heartbeat_repo as r' 'h = r().read() or {}' 'print({k: h.get(k) for k in ("beat_at", "session", "rth_guard_mismatches", "rth_guard_unexplained")})' \
  | bash $S "cd /opt/swing-bot && docker compose exec -T bot python -"
```

Expected: a time at or after `2026-12-08T05:16Z`; the release heading present; `True True` (only booleans are printed). Write down the production guard lines and counters for Results: they are the guard's own verdicts since the deploy. Earlier than the time, a missing heading or `False`: stop and return `BLOCKED:` with that line.

- [ ] **Step 2: Read the production watchlist (read-only)**

```bash
mkdir -p logs/v266-postlaunch
printf '%s\n' 'from swingbot.core.marketdata.watchlist import load_watchlist' 'print(",".join(load_watchlist()))' \
  | bash $S "cd /opt/swing-bot && docker compose exec -T bot python -" \
  | tail -n 1 > logs/v266-postlaunch/tickers.txt
tr ',' '\n' < logs/v266-postlaunch/tickers.txt | grep -c .
```

Expected: a non-zero count. Zero or an error: stop and return `BLOCKED:` with the error.

- [ ] **Step 3: Did the SIP feed carry night prints at all?**

Five liquid names; the counts are 30-minute bins with volume, by New York date and span. `night` is 00:00-04:00 of a date, `pause` is 20:00-21:00 (it should be empty) and `evening` is 21:00-24:00 of a date:

```bash
python - <<'EOF' | tee logs/v266-postlaunch/night_bins.txt
import datetime as dt, sys
sys.path.insert(0, "scripts/ops")
import rth_guard_check as chk
from swingbot.core.market.session import US_MARKET_TZ, last_regular_close
end = last_regular_close().astimezone(US_MARKET_TZ).date()
fetch = chk.make_fetch(chk._provider(), dt.date(2026, 12, 6), end)
for t in ("SPY", "QQQ", "AAPL", "NVDA", "TSLA"):
    _daily, bins = fetch(t, "alpaca")
    if bins is None:
        print(t, "no bins"); continue
    ny = bins[bins["Volume"] > 0].index.tz_convert(US_MARKET_TZ)
    spans = {}
    for ts in ny:
        h = ts.hour
        span = "night" if h < 4 else "pause" if h == 20 else "evening" if h >= 21 else None
        if span:
            key = f"{ts.date()} {span}"
            spans[key] = spans.get(key, 0) + 1
    print(t, dict(sorted(spans.items())) or "no 20:00-04:00 prints")
EOF
```

Expected: `2026-12-06 evening` and `2026-12-07 night` counts on most names (the first overnight session). If every name prints `no 20:00-04:00 prints`, the SIP feed carries no night session. Then nothing can leak through Alpaca, the bucketing is `unmeasurable`, and that is recorded. Go on: the yfinance figures still matter.

- [ ] **Step 4: Full run over the overnight-era dates (background, checkpointed)**

`--since 2026-12-06` makes Sunday the first date, so a Sunday-dated daily row (calendar-day bucketing) shows up as a non-trading date. The bins reach back to Saturday 20:00. Start it with `run_in_background: true` and wait for the exit notification:

```bash
python scripts/ops/rth_guard_check.py --tickers "$(cat logs/v266-postlaunch/tickers.txt)" --since 2026-12-06 \
  --out logs/v266-postlaunch/rows.jsonl --summary logs/v266-postlaunch/summary.json \
  > logs/v266-postlaunch/run.log 2>&1; echo "exit $?" >> logs/v266-postlaunch/run.log
```

Then `tail -n 4 logs/v266-postlaunch/run.log`. `exit 1` means a held field: go on, Step 6 decides. If the run is interrupted, or rows are left `fetch-failed`, run the same command again: finished pairs are skipped and failed ones are retried. yfinance rows still `fetch-failed` after one retry are recorded as such.

- [ ] **Step 5: Read the figures against the V266-10 baseline**

```bash
BASE="$(git worktree list --porcelain | awk '/^worktree /{print $2}' | grep -i v266 | head -n 1)/logs/v266-control/rows.jsonl"
python - "$BASE" <<'EOF' | tee logs/v266-postlaunch/verdict.txt
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0, "scripts/ops")
import rth_guard_check as chk
s = json.loads(Path("logs/v266-postlaunch/summary.json").read_text())
print("window", s["window"], "tickers", s["tickers"], "clean", s["clean"])
for src, v in s["sources"].items():
    print(src, "pairs", v["pairs"], "checked", v["checked"], "non_trading", v["non_trading_dates"])
    for kind in ("held", "unexplained"):
        k = v[kind]
        print(f"  {kind}: days {k['days']}, tickers {k['tickers']}, fields {k['fields']}, windows {k['field_windows']}")
rows = chk.load_rows(Path("logs/v266-postlaunch/rows.jsonl"))
base_path = Path(sys.argv[1])
base = {(r["ticker"], r["source"]): r for r in chk.load_rows(base_path)} if base_path.is_file() else {}
print("baseline rows", len(base), "from", base_path if base else "MISSING (use the spec's control table)")
windows = Counter()
sunday = [r["ticker"] for r in rows if r["source"] == "alpaca" and "2026-12-06" in r["non_trading_dates"]]
print("alpaca Sunday-dated rows:", len(sunday), sunday[:20])
print("| Ticker | Source | Checked | Held (dates: fields) | Unexplained days | Baseline unexplained days/checked | New unexplained fields |")
print("|---|---|---|---|---|---|---|")
for r in sorted(rows, key=lambda r: (r["source"], r["ticker"])):
    for m in r["held"] + r["unexplained"]:
        if r["source"] == "alpaca":
            for f, w in m["field_windows"].items():
                windows[(f, w)] += 1
    b = base.get((r["ticker"], r["source"]))
    old = {f for m in (b["unexplained"] if b else []) for f in m["fields"]}
    new = sorted({f for m in r["unexplained"] for f in m["fields"]} - old)
    if not (r["held"] or new):
        continue
    held = "; ".join(f"{m['date']}: {','.join(m['fields'])}" for m in r["held"]) or "-"
    bl = f"{len(b['unexplained'])}/{b['checked']}" if b else "n/a"
    print(f"| {r['ticker']} | {r['source']} | {r['checked']} | {held} | {len(r['unexplained'])} | {bl} | {','.join(new) or '-'} |")
print("alpaca field windows:", dict(sorted(windows.items())))
EOF
```

The table lists only tickers that have a held field or an unexplained field their baseline did not have; the summary lines carry the totals. If the baseline path prints `MISSING` (the worktree is gone), compare against the totals in the spec's `### Control run, pre-launch` table instead, and say so in Results.

**Alpaca's bucketing, read from the output (first matching row wins):**

| Evidence | Bucketing |
|---|---|
| Step 3 shows no 20:00-04:00 prints on any name | `unmeasurable: the SIP feed carries no night session` |
| Sunday-dated rows > 0, or an alpaca field window `calendar` | `calendar day` (night prints after 20:00 land in that calendar date's bar) |
| an alpaca field window `trade_date` | `trade date` (21:00-04:00 prints land in the next trading day's bar) |
| both of the two rows above | `mixed`: record both counts; the decision below is unchanged |
| night prints exist, no Sunday rows, no `calendar`/`trade_date` window | `excluded: SIP dailies keep the 04:00-20:00 basis` |

- [ ] **Step 6: Decide by the table**

Held fields decide, as in V266-10. Unexplained counts never change the case, whatever their size; new unexplained fields are recorded for the partner.

| Case | Condition | Action |
|---|---|---|
| A | `alpaca held: days 0`, `yfinance held: days 0`, and no `rth_guard mismatch` line in the VM log since the deploy (Step 1) | keep `RTH_BAR_SOURCE=provider`; Step 8 |
| B | `alpaca held: days` > 0, or any production `rth_guard mismatch` line | set `RTH_BAR_SOURCE=rebuild` on the VM (Step 7). While held, a bar never reaches the cache, so the guard alone would stall the series |
| C | only `yfinance held: days` > 0 | route the affected tickers through the Alpaca `rebuild` path. The only lever that exists is the global `RTH_BAR_SOURCE=rebuild` (Step 7). An eligible ticker still gets yfinance bars when an Alpaca batch misses, so record the ticker list and a follow-up for a per-ticker router rule in `providers/router.py` (a new spec, not this plan) |

Do not tune a tolerance, a span or `VOLUME_HOLD_PCT` here. If a held field looks wrong (its window is not `trade_date`/`calendar`, or the night spans are empty in Step 3), report it, and the controller decides whether it is a guard bug before Step 7.

- [ ] **Step 7: Cases B and C only: flip the bars' switch (`mirror-prod`)**

Invoke the `mirror-prod` skill. The change: in VM `/opt/swing-bot/.env`, `RTH_BAR_SOURCE=provider` becomes `RTH_BAR_SOURCE=rebuild`. It is mirrored in the deploy doc's v266 table (`Production value` = `rebuild`, `Set` = `<YYYY-MM-DD HH:MM> UTC (V266-22)`). `.env.example` keeps the code default `provider`.

```bash
bash $S "cd /opt/swing-bot && python3 scripts/ops/env_set.py RTH_BAR_SOURCE rebuild >/dev/null && docker compose kill -s HUP bot && echo flipped"
date -u +%Y-%m-%dT%H:%MZ
```

Then, after the bot's next scan cycle (about 20 minutes later), read back:

```bash
bash $S "cd /opt/swing-bot && grep -h 'SIGHUP reload complete' logs/*.log | tail -n 1"
bash $S "cd /opt/swing-bot && grep -hc 'full refetch (basis-switch)' logs/*.log; ls market_data/daily_alpaca_rth 2>/dev/null | wc -l"
bash $S "cd /opt/swing-bot && grep -hiE 'alpaca.*(error|429|rate)' logs/*.log | tail -n 10"
```

Expected: `1 setting(s) changed`, a rising `basis-switch` count and a non-zero file count in `daily_alpaca_rth`. Alpaca rate errors are the unmeasured cost named in the deploy doc. If they repeat, stop and return `BLOCKED:` with the lines: the partner decides between waiting for the cache to fill and flipping back to `provider`.

- [ ] **Step 8: Write the spec's Results**

Directly above `## Sources`, add the following, filling each `<...>` from Steps 1-7:

```markdown
### Post-launch (V266-22, <YYYY-MM-DD HH:MM> UTC)

Run locally with `.env`'s Alpaca keys (loaded in the script, never printed),
over the production watchlist (<N> symbols), `--since 2026-12-06` to
<end> New York, judged as the guard judges (`rth_guard.attribute_bar`).
Baseline: V266-10 (<per-ticker rows | the control table only>).

**Night prints in the SIP feed** (30-minute bins with volume, five names):
<one line per name from logs/v266-postlaunch/night_bins.txt>

**Alpaca bucketing: <verdict from Step 5's table>.** Evidence: <n> Sunday-dated
daily rows; alpaca field windows <the Counter line>.

| Source | Pairs | Days checked | Held days | Held fields | Unexplained days | Unexplained fields | Non-trading rows |
|---|---|---|---|---|---|---|---|
| alpaca | ... |
| yfinance | ... |

<Step 5's per-ticker table, or "No ticker has a held field or a new unexplained field.">

**Production guard since the deploy:** <k> `rth_guard mismatch` lines,
<u> `rth_guard unexplained` lines; heartbeat counters <m> / <u>.

**yfinance:** <held days> held on <tickers>; <unexplained days>/<checked>
unexplained, fields <fields>.

**Decision (case <A|B|C>):** <keep `RTH_BAR_SOURCE=provider` | `RTH_BAR_SOURCE=rebuild`
set on the VM at <time> UTC (mirror-prod), <basis-switch count> refetches
after one cycle, <no | the> Alpaca rate errors>.

**Follow-ups (do not block close-out):**
- V266-23: the early-close after-hours check, on or after 2026-12-24 (plan part 9).
- v267: the admin `MarketChip` still reads the three-state `session` and shows
  MARKET CLOSED during the overnight session; it should read `phase`.
- <case C only: per-ticker yfinance routing in `providers/router.py` for <tickers>, a new spec.>
```

- [ ] **Step 9: Commit**

```bash
git add docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md
git commit -m "docs(v266): post-launch measurement -- Alpaca bucketing <verdict>, case <A|B|C>"
```

In case B or C, also commit the mirror on its own:

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "ops(v266): VM RTH_BAR_SOURCE=rebuild after the post-launch measurement (mirror-prod)"
```

Report: the bucketing verdict, the case, the alpaca and yfinance summary lines, the production guard counts, and whether the switch was flipped. The controller runs `/close-out` next.

### Task V266-23: Early-close after-hours check on 2026-12-24

**Model:** sonnet — a dated measurement with a three-row decision table; case A is one table row, a small helper and pinned tests in one module.

**Does not block close-out** (controller decision, index Handoff). `/close-out` runs after V266-22, and this task stays in the plan as a dated follow-up, listed in the spec's `### Post-launch` follow-ups. **Run on or after Thursday 2026-12-24 20:16 New York (2026-12-25 01:16 UTC)**, the first early close of the 23/5 era, once the after-hours bins are final. Later is fine.

**Question (spec § 1):** `SESSION_WINDOWS["23x5"]` keeps after-hours to 20:00 on early-close days, which is the pre-v266 behaviour (`session.py:27`). If exchanges end it at 17:00 instead, that is a one-row table change. The rth table never changes: it is the pre-v266 clock, and the `rth` parity tests pin it to `session_state`.

**Runs:** locally (data from Alpaca with `.env`'s keys, never printed). Case A changes code, so it runs in a fresh worktree named per `docs/claude/document-lifecycle.md` (the plan's worktree is gone after close-out), with the `worktree-lifecycle` skill for the merge.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md` (new `### Early close, 2026-12-24 (V266-23)` subsection at the end of `## Results`, directly above `## Sources`; in case A also the § 1 bullet "Early-close days keep after-hours to 20:00 ...")
- Modify: `swingbot/core/market/session.py` (case A only: `EARLY_TAPE_CLOSE`, `SessionWindow.early_end`, `_end`, the 23x5 after-hours row)
- Modify: `tests/market/test_session_phase.py` (case A only)

**Interfaces:**
- Consumes: `rth_guard_check.make_fetch(provider, start, end)` and `_provider()` (V266-9b); `session.SESSION_WINDOWS`, `SessionWindow`, `_DAY_WINDOWS`, `_bound`, `_contains`, `PHASE_*`, `MIDNIGHT`, `OVERNIGHT_OPEN` (V266-2); `session.is_early_close`, `EARLY_CLOSE`, `TAPE_CLOSE`, `US_MARKET_TZ` (pre-v266).
- Produces (case A only): `session.EARLY_TAPE_CLOSE = dt.time(17, 0)`; `SessionWindow.early_end: dt.time | None = None` (a fifth NamedTuple field, the row's end on early-close days); `session._end(window, day) -> dt.time`. Nothing else in v266 consumes them; v267 builds on the table.

- [ ] **Step 1: Count the after-hours prints of both early closes**

2026-11-27 is the reference: the last early close before 23/5. 2026-12-24 is the question.

```bash
mkdir -p logs/v266-early-close
python - <<'EOF' | tee logs/v266-early-close/bins.txt
import datetime as dt, sys
sys.path.insert(0, "scripts/ops")
import rth_guard_check as chk
from swingbot.core.market.session import US_MARKET_TZ
prov = chk._provider()
SPANS = (("13-17", 13, 17), ("17-20", 17, 20), ("20-24", 20, 24))
for day in (dt.date(2026, 11, 27), dt.date(2026, 12, 24)):
    fetch = chk.make_fetch(prov, day, day)
    for t in ("SPY", "QQQ", "AAPL", "NVDA", "TSLA"):
        _daily, bins = fetch(t, "alpaca")
        if bins is None:
            print(day, t, "no bins"); continue
        ny = bins[bins["Volume"] > 0]
        ny = ny[ny.index.tz_convert(US_MARKET_TZ).date == day]
        hours = ny.index.tz_convert(US_MARKET_TZ).hour
        counts = {name: int(((hours >= lo) & (hours < hi)).sum()) for name, lo, hi in SPANS}
        vol = {name: int(ny["Volume"][(hours >= lo) & (hours < hi)].sum()) for name, lo, hi in SPANS}
        print(day, t, "bins", counts, "volume", vol)
EOF
```

Expected: ten lines, one per day and name. The `17-20` span holds six 30-minute bins (17:00..19:30).

- [ ] **Step 2: Decide by the table (the 2026-12-24 lines decide)**

| Case | Condition on every 2026-12-24 line | Action |
|---|---|---|
| A | `17-20` bins <= 1 on every name (a stray late report at most) | after-hours ended at 17:00: Steps 3-8 |
| B | `17-20` bins >= 4 on every name | after-hours ran to 20:00: the table stays; Step 8 only |
| C | anything else | mixed: Step 8 records the counts, then return `BLOCKED:` with `bins.txt`; the partner decides |

The `20-24` span should be empty on 2026-12-24, because 2026-12-25 is a holiday and no overnight session opens. Record it whatever it shows; it never changes the case.

- [ ] **Step 3 (case A): Write the failing tests**

In `tests/market/test_session_phase.py`:

1. In `CASES`, replace the two rows
   `(_et(2026, 11, 27, 19, 59), "afterhours", D(2026, 11, 27)),` and
   `(_et(2026, 12, 24, 19, 59), "afterhours", D(2026, 12, 24)),` with:

```python
    (_et(2026, 11, 27, 16, 59), "afterhours", D(2026, 11, 27)),
    (_et(2026, 11, 27, 17, 0), "closed", None),
    (_et(2026, 11, 27, 19, 59), "closed", None),
```

and

```python
    (_et(2026, 12, 24, 16, 59), "afterhours", D(2026, 12, 24)),
    (_et(2026, 12, 24, 17, 0), "closed", None),
    (_et(2026, 12, 24, 19, 59), "closed", None),
```

The rth parity test over `CASES` recomputes its expectation from `session_state`, so these rows hold under both models.

2. Replace `test_sweep_23x5_differs_from_session_state_only_in_the_closed_hours` with:

```python
def _early_evening(t):
    """17:00-20:00 New York on an early-close day: after-hours under rth, closed under 23x5."""
    et = now_et(t)
    return session.is_early_close(et.date()) and session.EARLY_TAPE_CLOSE <= et.time() < TAPE_CLOSE


def test_sweep_23x5_differs_from_session_state_only_in_the_closed_hours():
    for t in _sweep():
        phase, state = session_phase(t), session_state(t)
        if state == "closed":
            assert phase in ("overnight", "pause", "closed"), t
        elif _early_evening(t):
            assert (state, phase) == ("extended", "closed"), t
        else:
            assert _RTH_MAP[phase] == state, t
```

3. Append:

```python
def test_early_close_after_hours_ends_at_17_under_23x5():
    for day in (D(2026, 11, 27), D(2026, 12, 24), D(2027, 11, 26)):
        at = lambda hh, mm: dt.datetime.combine(day, dt.time(hh, mm), US_MARKET_TZ)
        assert session_phase(at(13, 0)) == "afterhours"
        assert session_phase(at(16, 59)) == "afterhours"
        assert session_phase(at(17, 0)) == "closed"
        assert trade_date(at(17, 0)) is None
        assert is_market_live(at(17, 0)) is False


def test_full_day_after_hours_still_ends_at_20():
    assert session_phase(_et(2026, 12, 23, 19, 59)) == "afterhours"
    assert session_phase(_et(2026, 12, 23, 20, 0)) == "pause"


def test_rth_model_keeps_early_close_after_hours_to_20(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert session_phase(_et(2026, 12, 24, 19, 59)) == "afterhours"
    assert session_state(_et(2026, 12, 24, 19, 59)) == "extended"


def test_only_the_23x5_after_hours_row_carries_an_early_end():
    rows = [w for windows in SESSION_WINDOWS.values() for w in windows if w.early_end is not None]
    assert rows == [session.SessionWindow("afterhours", session.RTH_CLOSE, TAPE_CLOSE, 0,
                                          session.EARLY_TAPE_CLOSE)]
    assert rows[0] in SESSION_WINDOWS["23x5"]
```

2027-11-26 is the Friday after Thanksgiving 2027 (`is_early_close` derives it).

- [ ] **Step 4 (case A): Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/market/test_session_phase.py`
Expected: FAIL. The new `CASES` rows at 17:00 and 19:59 read `afterhours`, and `session.EARLY_TAPE_CLOSE` / `SessionWindow.early_end` raise `AttributeError`.

- [ ] **Step 5 (case A): Implement the row**

In `swingbot/core/market/session.py`, directly below `EARLY_CLOSE = dt.time(13, 0)`:

```python
#: v266 (V266-23, measured 2026-12-24): under SESSION_MODEL=23x5 after-hours
#: ends at 17:00 on an early-close day. The rth table keeps 20:00 (pre-v266).
EARLY_TAPE_CLOSE = dt.time(17, 0)
```

Add the fifth field at the end of `class SessionWindow(NamedTuple)` and one sentence to its docstring:

```python
    ``early_end``, when set, replaces ``end`` on an early-close day.
    """

    phase: str
    start: dt.time
    end: dt.time
    trade_offset: int
    early_end: dt.time | None = None
```

Replace the `"23x5"` entry of `SESSION_WINDOWS`. `_DAY_WINDOWS` and `"rth"` stay as they are:

```python
SESSION_WINDOWS: dict[str, tuple[SessionWindow, ...]] = {
    "23x5": (
        SessionWindow(PHASE_OVERNIGHT, MIDNIGHT, TAPE_OPEN, 0),
        SessionWindow(PHASE_PREMARKET, TAPE_OPEN, RTH_OPEN, 0),
        SessionWindow(PHASE_REGULAR, RTH_OPEN, RTH_CLOSE, 0),
        SessionWindow(PHASE_AFTERHOURS, RTH_CLOSE, TAPE_CLOSE, 0, EARLY_TAPE_CLOSE),
        SessionWindow(PHASE_PAUSE, TAPE_CLOSE, OVERNIGHT_OPEN, 1),
        SessionWindow(PHASE_OVERNIGHT, OVERNIGHT_OPEN, MIDNIGHT, 1),
    ),
    "rth": _DAY_WINDOWS,
}
```

Replace `_contains` with `_end` plus `_contains`:

```python
def _end(window: SessionWindow, day: dt.date) -> dt.time:
    if window.early_end is not None and is_early_close(day):
        return window.early_end
    return _bound(window.end, day)


def _contains(window: SessionWindow, day: dt.date, t: dt.time) -> bool:
    start, end = _bound(window.start, day), _end(window, day)
    return start <= t and (end == MIDNIGHT or t < end)
```

Between 17:00 and 20:00 on an early-close day, no row contains the time, so the phase falls through to `closed`. The pause row never opens there anyway: every early-close day comes before a non-trading day.

In the spec's § 1, replace the bullet "Early-close days keep after-hours to 20:00 in this table ... is a one-row table change." with: "Early-close days end after-hours at 17:00 under `23x5` (measured 2026-12-24, V266-23); `rth` keeps 20:00 (today's behaviour, `session.py:27`)."

- [ ] **Step 6 (case A): Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/market/test_session_phase.py tests/market/test_session.py tests/refresher/test_admin_refresh_contract.py`
Expected: PASS, `0 failed`, `0 xfailed`. `test_session.py` is unedited: the pre-v266 helpers do not move.

Then the other v266 tests that read the 23x5 clock on an early-close afternoon:

Run: `git grep -ln "2026, 11, 27\|2026, 12, 24" tests/` and run each listed file with `python scripts/dev/testrun.py file <files>`.
Expected: PASS. A failure pinned at 17:00-20:00 on an early-close day under `23x5` is updated to `closed`, and nothing else is.

Run: `python -m py_compile swingbot/core/market/session.py && python scripts/dev/complexity_gate.py && grep -P "\x08" swingbot/core/market/session.py tests/market/test_session_phase.py`
Expected: no output from `py_compile` or `grep`; no gate regression (`_end` 3, `_contains` 2).

- [ ] **Step 7 (case A): Commit, release, deploy**

```bash
git add swingbot/core/market/session.py tests/market/test_session_phase.py
git commit -m "fix(v266): 23x5 after-hours ends at 17:00 on early-close days (measured 2026-12-24)"
```

The plan is already closed out, so this fix carries its own bot patch: bump `VERSION.json` (bot patch, `bot_updated` UTC stamp) in its own last commit `release(bot): <x.y.z> -- 23x5 early-close after-hours ends 17:00`, then run `python scripts/dev/build_version_matrix.py`, commit `swingbot/admin/version_history.json`, and check it with `python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py` (working-conventions § Versioning). Merge the worktree branch with the `worktree-lifecycle` skill, push `main`, and watch CI until green (working-conventions § Pipeline watch). The CI `deploy` job deploys, and no VM `.env` changes.

- [ ] **Step 8: Write the spec's Results and commit**

Directly above `## Sources`, add:

```markdown
### Early close, 2026-12-24 (V266-23, <YYYY-MM-DD HH:MM> UTC)

Alpaca 30-minute bins with volume, five names (SPY, QQQ, AAPL, NVDA, TSLA),
13:00-17:00 / 17:00-20:00 / 20:00-24:00 New York:
<the ten lines of logs/v266-early-close/bins.txt>

**Verdict (case <A|B|C>):** <A: after-hours ended at 17:00; the 23x5 table
ends it at 17:00 on early-close days (`EARLY_TAPE_CLOSE`), rth keeps 20:00;
released as bot <x.y.z>. | B: after-hours ran to 20:00; the table stays. |
C: mixed counts, returned to the partner.>
```

```bash
git add docs/superpowers/specs/2026-12-04-v266-23x5-session-clock-design.md
git commit -m "docs(v266): early-close after-hours check 2026-12-24 -- case <A|B|C>"
```

In case A, this commit goes on the worktree branch before the release commit. In cases B and C it goes on `main`. The spec lives in `docs/superpowers/specs/` whatever happened at close-out, which moved only the plan.

Report: the case and the 2026-12-24 lines; in case A, the release version and the CI run.
