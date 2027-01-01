# v282 — Scan and issue a trade in under 30 seconds — Part 7: release B, the switch and the verdict

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [2027-01-01-v282-scan-and-issue-under-30s_0-index.md](2027-01-01-v282-scan-and-issue-under-30s_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: release B (the Yahoo helper) ships and is read, `ALERT_SIMPLE_FIRST` is tried once more, and every
acceptance bar gets a verdict. No product code changes here.

Order: V282-24 → V282-25 → V282-26 → V282-27. Each waits for the session of the one before.

`SPEC` in this part is `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md`. `PART5` is
`docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_5-release-a.md`; its "Rules for V282-16, V282-17 and
V282-18" hold for every task below too. The three that matter most:

- **The controller runs these tasks.** A step marked PARTNER needs a yes in that session, before the command.
- **Every push to `main` deploys, docs included.** No session may push while a measured session is waiting or running.
- **Session times are UTC** and move an hour earlier from 15 March 2027, with the hour patterns of the `grep` commands.

| Name | The session of |
|---|---|
| `BD`, `AD` | V282-16 (before) and V282-18 (release A) |
| `RD` | release B, read in V282-25 |
| `SD` | `ALERT_SIMPLE_FIRST=on`, read in V282-26 |
| `TD` | 10 tickers added, read in V282-27 |

# Phase B — Release B (end)

### Task V282-24: Release B

**Model:** sonnet — a fixed release sequence, the same as V282-17; every production step waits for the partner.

**Files:**
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (`## Results`)
- Only where the merge needs it (Step 2): `docs/claude/architecture.md`, `docs/claude/known-traps.md`,
  `docs/deploy/DEPLOY_HETZNER.md`, `AGENTS.md`

**Interfaces:**
- Consumes: V282-19 to V282-23, all reviewed; the index Handoff item `Release A read (` (V282-18).
- Produces: the deployed release B and `### Release B (<timestamp>)` under Results, with the bot's start time and `RD`,
  the session that V282-25 reads.

**Rules:** those of V282-17: merge, bump and push on one evening, after the US close, Friday best, never on an evening when
the partner is away, and no other deploy before `RD` is over.

- [ ] **Step 1: Check that release B may ship**

```bash
git fetch origin
git grep -n -A4 "Release A read (" HEAD -- docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md
git grep -n "def _spot_batch_worker" origin/main -- swingbot/core/scanning/fetch.py
git log --oneline origin/main --grep="v280\|v283" -15
```

Expected: the item ends with "Release B may ship", and V281-12's `_spot_batch_worker` is on `main`. "waits for the partner"
without a later recorded yes: stop. Check too that no other plan is inside a measurement window, and whether V280-24 or
V280-33b has landed (index, Handoff 12: then V282-21 and V282-22 re-anchor first).

- [ ] **Step 2: Merge `main` into release B's branch**

Follow the `worktree-lifecycle` skill. The branch was cut from release A's, so most conflicts are in documents: keep both
sides. In `_sync_run_scan` the order is `_size_frame_cache(tickers)`, the admission, then `_fetch_phase` with the tickers
that the admission let through.

- [ ] **Step 3: Prove the merged code**

Run `/replicate-prod-db` once in this session, then:

```bash
for t in tests/scanning/test_yahoo_helper.py tests/scanning/test_helper_in_scan.py tests/scanning/test_fetch_runner.py \
         tests/scanning/test_crawl_spot.py tests/scanning/test_frames_async.py tests/scanning/test_crawl_delta_path.py \
         tests/scanning/test_new_tickers_scan.py tests/scanning/test_shock_step_gate.py \
         tests/scanning/test_same_decisions_live_path.py tests/scanning/test_digest_in_use.py \
         tests/marketdata/test_request_resets.py tests/marketdata/test_frame_cache_capacity.py \
         tests/infra/test_swallowed.py tests/infra/test_swallowed_ratchet.py tests/dev/test_profile_scan_phases.py \
         tests/commands/test_bot_entry_imports.py tests/hooks/test_codex_mirror.py; do
  python scripts/dev/testrun.py file $t || echo "FAILED $t"
done
python scripts/dev/complexity_gate.py
python -c "print(len(open('AGENTS.md', 'rb').read().replace(b'\r\n', b'\n')))"
```

Expected: `0 failed`, no skipped database test, no `FAILED` line, `VERDICT: PASS`, at most `32768`. CI runs the full suite.
A red test is fixed and rerun alone.

- [ ] **Step 4: Name the helper's fallback tags**

```bash
git grep -n -A2 "swallowed(" -- swingbot/core/scanning/yahoo_helper.py
git diff origin/main...HEAD -- swingbot | grep -E '^\+.*"(scan|marketdata|infra)\.[a-z0-9_.]+"'
```

Write down the tags that release B adds. Step 7 and V282-25 look for exactly these in the heartbeat.

- [ ] **Step 5: Merge to `main`, bump the bot by a patch, regenerate the history**

Merge with the `worktree-lifecycle` skill. The number is computed from `VERSION.json` as it is on `main` now:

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
git commit -m "release(bot): $BOT -- one Yahoo helper process per scan (v282, release B)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(bot): $BOT -- one Yahoo helper process per scan (v282, release B)"
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
```

Expected: `0 failed`. The bump is committed before the regeneration, because the generator reads `git log`. `ui` does not change.

- [ ] **Step 6: PARTNER — ask for the push, then watch it**

```bash
git fetch origin
git log --oneline origin/main..main
```

Ask with `AskUserQuestion`: the commit list (other sessions' commits included), the new bot version, the day V282-25 would
read, that no session may push before that day is over, and "code only, no migration, no new setting, rollback to release A
with `/rollback`". Only after a yes:

```bash
git push origin main
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <id> --exit-status
```

Run the watch in the background. On a no, a red test or a failed deploy job, do what V282-17 Steps 5 and 6 say. Green:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps bot admin refresher && docker compose exec -T bot cat VERSION.json && docker compose exec -T bot ls swingbot/core/scanning/yahoo_helper.py && docker inspect -f '{{.Name}} {{.State.StartedAt}} restarts={{.RestartCount}}' swing-bot swing-bot-admin swing-refresher"
```

Expected: three healthy containers, Step 5's bot version, the helper's file, `restarts=0`.

- [ ] **Step 7: Check the first hour**

Run the three commands of V282-17 Step 7 with this release's `<start>` (`StartedAt` in whole seconds) and read them
against its table. In addition:

| Look for | Good | Otherwise |
|---|---|---|
| heartbeat `counts` | none of Step 4's tags | read `last_error`. A count that grows with every scan means the helper never serves: same prices, no gain |
| `scans.crawl_p50_s`, `scans.live_prices_p50_s` | clearly below the "After release A" column | the helper is not used, or falls back |
| gold and silver in the log | quoted or skipped for the same reasons as before | a **new** reason for either: Step 9 |

- [ ] **Step 8: Check that the helper ends with its scan**

Watch the bot's child processes for seven minutes, which covers at least one whole scan. Run it in the background; the
shell tool may cut a longer foreground command:

```bash
bash scripts/ops/ssh-hetzner.sh "timeout 420 sh -c 'while sleep 2; do docker top swing-bot -eo pid,etimes,rss,args | grep spawn_main; done'" \
  | awk '{ if (!($1 in age)) n++; if ($2 > age[$1]) age[$1] = $2; if ($3 > rss[$1]) rss[$1] = $3 } END { for (p in age) printf "pid %s: seen up to %d s old, %d MB\n", p, age[p], rss[p] / 1024; print n + 0, "processes" }'
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -h 'Scan finished in' logs/bot.log | tail -3"
```

Expected: at most one process per scan that lives for most of its crawl and live-price phase, and none older than the longest
scan. Several more that live a few seconds are normal: the stop monitor, the SHORT lane and the re-quote still start
their own. A process that stays alive after its scan has finished is a leak of about 150 MB: go to Step 9.

Scans run only in the extended session. Was no scan due in the first hour, repeat Steps 7 and 8 over 14:30-15:30 UTC of the
next session before calling them passed.

- [ ] **Step 9: If something is wrong**

- **A wrong or missing price, a plan, stop or alert that differs, a leaked process, or a scan that hangs:** run the
  `prod-incident` skill at once and offer the partner the rollback to release A (`scripts/ops/rollback_code.sh`, through
  `/rollback`). No data has to be undone. The helper has no switch of its own.
- **Only the speed disappoints:** nothing is urgent. Tell the partner and let V282-25 read the full session.

- [ ] **Step 10: Record and commit**

Append to `SPEC`, at the end of `## Results`, every `<...>` filled:

```markdown
### Release B (<timestamp> UTC)

Bot <version>, started <StartedAt> UTC. First hour: <n> scans, crawl p50 <s> s, live prices p50 <s> s, cache hit share <share>.
Fallbacks counted: <none, or each tag with its count>. Helper processes: <one per scan, ended with it; or what was seen>.
V282-25 reads <RD>, the first full NYSE day whose session starts with 24 h of bot uptime. No deploy may land before that
session ends.
```

```bash
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md
git commit -m "docs(v282): release B live, first hour checked"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only. Leave this commit
unpushed until `RD` is over.

### Task V282-25: Release B's session

**Model:** sonnet — fixed readings against fixed bars; a missed bar goes to the partner, not to a code change.

**Files:**
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (`## Results`)
- Modify: `docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md` (`## Handoff`)

**Interfaces:**
- Consumes: `### Before (<BD>)` (V282-16); `### After release A (<AD>)` (V282-18); `RD`, the bot's start time and the helper's
  tags (V282-24).
- Produces: `### After release B (<RD>)` under Results; a Handoff item that says whether the switch may be tried, which V282-26
  greps for (`Release B read (`).

**What this session judges:** crawl p50 and live prices p50 are release B's own bars, and the scan duration is complete now.
The scenario difference, hit share and memory are read again; the first was possibly on `WAIT` after release A. The simple
alert stays on `WAIT` while the switch is off. Add no tickers here.

- [ ] **Step 1: Check the uptime**

V282-18 Step 1's command on `RD`, before 14:30 UTC. The bot's `StartedAt` is at least 24 h before the session; otherwise `RD`
moves to the next full NYSE day.

- [ ] **Step 2: Read the session**

After 21:00 UTC, the three commands of V282-18 Step 2 (goal report, `sar`, heartbeat) with `<RD>` in place of `<AD>`. Check first
that `deploys` and `missing_event_files` are `[]` and that `scans.n` is 60 or more. In the heartbeat look for release A's tags
and for those of V282-24 Step 4.

If `warming.scans` is above 0, name the tickers with V282-17 Step 8's script, as V282-18 does.

- [ ] **Step 3: Read the alert stages and estimate the simple alert**

Run V282-18 Step 3's command over `<RD>`. Then estimate what a simple alert would have taken, from the analysis to Discord's
answer. `queued` holds the chart while the switch is off, and a simple alert does not wait for it; 3.5 s is the median time
Discord took to answer on 2026-12-22:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE '^<RD> (14:[345]|1[5-9]|20).*early timing' logs/bot.log*" | python -c "
import re, statistics, sys
est = []
for line in sys.stdin:
    stage = {name: float(value) for name, value in re.findall(r'(\w+)=([\d.]+)s', line)}
    est.append(stage['total'] - stage.get('queued', 0.0) + 3.5)
if est:
    print(f'{len(est)} alert(s): median {statistics.median(est):.1f}s, slowest {max(est):.1f}s')
"
```

On 2026-12-31 this gave 22.8 s for one alert. Add release A's alerts (`<AD>`) as a second line, never pooled into one median.
This is an estimate for the partner's decision, not a verdict.

- [ ] **Step 4: Check that the decisions did not change**

V282-18 Step 5's command over `<RD>`, compared with `<AD>`. A kind of warning that is new and comes from `fetch`, `fetch_async`,
`yahoo_helper`, `spot_metals`, `router` or `scan_run` is a finding: read its lines before going on. Then compare the price
sources, because the helper now serves the Yahoo part of them. Save as `<scratchpad>/price_sources.py`; it is not committed:

```python
"""Where the prices of a range's scans came from, summed per source. Read-only."""
import sys
from collections import Counter
from datetime import datetime

sys.path.insert(0, ".")
from swingbot.core.infra.telemetry_archive import telemetry_rows      # noqa: E402

since, until = (datetime.fromisoformat(stamp.replace("Z", "+00:00")) for stamp in sys.argv[1:3])
prices, frames, scans = Counter(), Counter(), 0
for row in telemetry_rows(since):
    if row.get("at") and row.get("price_sources") and since <= datetime.fromisoformat(row["at"]) < until:
        scans += 1
        prices.update(row["price_sources"])
        frames.update(row.get("data_sources") or {})
for name, counts in (("prices", prices), ("frames", frames)):
    print(name, {key: round(value / max(scans, 1), 2) for key, value in sorted(counts.items())}, "per scan over", scans)
```

```bash
for day in <AD> <RD>; do
  bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - ${day}T14:30Z ${day}T21:00Z" < <scratchpad>/price_sources.py
done
```

Expected: `none` and `stale` no higher on `RD` than on `AD`, apart from a ticker with a known fault. More `none` with the
helper means it loses requests: a finding.

- [ ] **Step 5: Record it**

Append to `SPEC`, at the end of `## Results`, every `<...>` filled:

```markdown
### After release B (<RD>)

Bot <version>, session 14:30-21:00 UTC, bot uptime at its start <h> h, <n> scans over <tickers> tickers.

| Figure | Before (<BD>) | After release A (<AD>) | After release B | Bar | Verdict |
|---|---|---|---|---|---|
| Scan duration p50 / p95 | <s> / <s> s | <s> / <s> s | <s> / <s> s | ≤ 25 / 30 s | <PASS or MISS, each> |
| Crawl p50 | <s> s | <s> s | <s> s | ≤ 8 s | <PASS or MISS> |
| Live prices p50 | <s> s | <s> s | <s> s | ≤ 4 s | <PASS or MISS> |
| Analysis, 10 or more scenarios minus none (scans) | <s> s | <s> s | <s> s (<busy_n> and <quiet_n>) | ≤ 4 s | <PASS, MISS or WAIT> |
| Cache hit share after the first scan | <share> | <share> | <share> | ≥ 90 % | <PASS or MISS> |
| Lowest `MemAvailable` | <MB> MB | <MB> MB | <MB> MB | ≥ 1.0 GB | <PASS or MISS> |
| Scan start to alert posted p50 / p90 (alerts) | <s> / <s> s (<n>) | <s> / <s> s (<n>) | <s> / <s> s (<n>) | no bar | — |
| Highest bot `rss_mb` | <MB> MB | <MB> MB | <MB> MB | no bar | — |

Fallbacks counted since the start: <none, or each tag with its count and last error>. Tickers warming: <none, or each one
with its reason>. New kinds of warning: <none, or quoted>. Prices per scan without a source: <AD> <n>, <RD> <n>.
Alert stages (median s, <n> alerts): <picked, quoted, requoted, gated, fitted, planned, logged, queued, total>.
Estimated time from analysis to a simple alert: <median> s (<n> alerts); v273's rule 1 allows 15 s.
```

`verdicts` in the report gives every verdict except memory. Copy `WAIT` as `WAIT`.

- [ ] **Step 6: Decide on the switch**

| Result | Decision |
|---|---|
| Crawl, live prices, duration p50 / p95, hit share and memory all `PASS`, no new kind of warning | **Go** to V282-26, which asks the partner |
| The same, with the scenario bar on `WAIT` | **Go.** The bar stays open and V282-26's session reads it again |
| Any `MISS` | **Stop.** One `AskUserQuestion` with the three columns: find the cause first (recommended), try the switch anyway, or roll release B back |
| A price, level, size or alert that differs | **Stop.** `prod-incident`, and offer the partner the rollback |

Where to look first after a miss, without changing code under this task:

- **Crawl or live prices:** V282-24 Step 8's process list during the session (more than one long-lived process, or only short
  ones: the helper falls back), then the helper's tags in the heartbeat. A single slow Yahoo symbol shows as its timeout in the log.
- **Scan duration with both below their bars:** the rest is enrichment and analysis. Name the largest phase
  (`enrichment_p50_s`, `analysis_p50_s`) to the partner. Enrichment is outside this spec.
- **p95 only:** list the slowest five scans with their `phases_s`. One phase in all five is a cause; five different ones are load.

- [ ] **Step 7: Hand over and commit**

Add to the index's `## Handoff`, as the next numbered item:

```markdown
<n>. **Release B read (<RD>):** bot <version>, scan p50 / p95 <before> -> <after> s <verdicts>, crawl <s> s <verdict>, live prices
    <s> s <verdict>, busy minus quiet analysis <s> s <verdict>, memory <MB> MB <verdict>. Estimated simple alert <s> s after analysis.
    The switch <may be tried / waits for the partner: reason>.
```

```bash
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md
git commit -m "docs(v282): release B read over one full session"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

# Phase C — The switch and the verdict

### Task V282-26: `ALERT_SIMPLE_FIRST=on`

**Model:** sonnet — one production switch through `mirror-prod`, and a verdict read off rules fixed before any data.

**Files:**
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (`## Results`)
- Modify: `docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md` (`## Handoff`; under `implemented/` if v273 was closed)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the `ALERT_SIMPLE_FIRST` row in § v273 simple-first alerts and chart render process rollout)
- Scratch, never committed: `<scratchpad>/v273_integrity.sql`

**Interfaces:**
- Consumes: the Handoff item `Release B read (` (V282-25); `scan_start_to_simple_s` (V282-1b); the report's `simple_p50_s` and
  `simple_p90_s`; `scripts/reports/early_post_report.py` with `rule_1`, `rule_3_events`, `rule_4`, `rule_5`.
- Produces: `### ALERT_SIMPLE_FIRST=on (<SD>)` under Results, a v273 Handoff item, and the switch kept `on` or back `off`.

This is the repeat of V273-17 that the partner asked for on 2027-01-01 (v273 Handoff). Its rules are not touched:

| Rule | Passes when | Read from |
|---|---|---|
| v273, 1 | `simple_signal_to_post_s` p50 ≤ 15 s and p90 ≤ 30 s | `rule_1` |
| v273, 3 | 0 alerts without a stored plan or paper trade, 0 doubled simple posts, 0 `level_mismatch` | Step 2's query, `rule_3_events` |
| v273, 4 | fallback posts ≤ 5 % of the alerts | `rule_4` |
| v273, 5 | scan duration p50 at most 10 % above the last full weekday with the switch `off` | `rule_5` |
| v282 | scan start to simple alert p50 ≤ 25 s and p90 ≤ 30 s | `simple_p50_s`, `simple_p90_s` |

- **Fewer than 5 alerts is no verdict,** in either report. The switch stays on and the next full NYSE day is `SD`. Days are never
  added together.
- v273's report covers the whole New York day, this plan's report only 14:30-21:00 UTC. Their alert counts may differ.
- `CHART_RENDER_PROCESS` stays `off`. V273-18 is not part of this plan.
- `.env` changes reload with a signal; nothing restarts, so the bot keeps its uptime.

- [ ] **Step 1: Check the start (read-only)**

```bash
git grep -n -A4 "Release B read (" HEAD -- docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST, c.CHART_RENDER_PROCESS, c.ALERT_FULL_HOLD_S, c.SCAN_WORKERS)\""
```

Expected: the item ends with "may be tried", and the line reads `on off off 120 1`. Anything else: stop and ask.

- [ ] **Step 2: Prepare rule 3's query and run it once**

Save as `<scratchpad>/v273_integrity.sql` (V273-17's query, run against production on 2027-01-01):

```sql
SELECT count(*) AS posted,
       count(*) FILTER (WHERE p.plan_id IS NULL) AS no_stored_plan,
       count(*) FILTER (WHERE NOT EXISTS (
           SELECT 1 FROM trades t
           WHERE t.doc->>'plan_id' = q.doc->'payload'->>'plan_id')) AS no_paper_trade,
       count(*) FILTER (WHERE q.doc->'payload' ? 'simple_done_at') AS simple_first_rows
FROM manual_close_notify q
LEFT JOIN plans p ON p.plan_id = q.doc->'payload'->>'plan_id'
WHERE q.doc->>'kind' = 'alert'
  AND q.doc->>'delivered_message_id' ~ '^[0-9]+$'
  AND (q.delivered_at AT TIME ZONE 'America/New_York')::date = :'day'::date;
```

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T -e PGOPTIONS='-c default_transaction_read_only=on' db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -v day=<RD> -f -" < <scratchpad>/v273_integrity.sql
```

Expected: one row; `no_stored_plan`, `no_paper_trade` and `simple_first_rows` are 0. Delivered rows are kept for seven days.
A count above 0 in the first two is older than this switch: tell the partner before going on.

- [ ] **Step 3: PARTNER — ask for the switch**

`AskUserQuestion`, with V282-25's estimate and v273's limit side by side (<s> s against 15 s). The question names the whole
agreement: on for the `<SD>` session, **off again without another question** if a v273 rule fails or Step 5 finds a fault, no
push by any session until `SD` is read.

- Estimate at most 15 s: recommend "Turn it on for `<SD>`".
- Estimate above 15 s, or no alert to estimate from: say so. Offer "Cut the longest stage first" and "Turn it on for `<SD>` anyway",
  and recommend the first when the estimate rests on 5 alerts or more, else the second, because only a session can tell.

`SD` is a full NYSE day (index, Handoff 15) with no planned deploy. Any other answer ends the task for now.

- [ ] **Step 4: Turn it on through `mirror-prod`**

Invoke the `mirror-prod` skill first. Do it in the evening before `SD`, after the last scan of the day (22:00 UTC):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_SIMPLE_FIRST on && docker compose kill -s HUP bot"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && sleep 5 && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST)\" && docker compose logs --since 2m bot 2>&1 | grep -c 'needs ALERT_EARLY_POST=on\|below its floor'; docker inspect -f '{{.State.StartedAt}}' swing-bot; date -u"
```

Expected: `on on`, a count of `0`, and the same `StartedAt` as on `RD`. The Python line reads `.env` afresh and proves the file;
the running bot's proof is its first `alert.simple_posted` (Step 5).

Mirror it on `main`: the `ALERT_SIMPLE_FIRST` row's production value becomes `on`, its last column the UTC time and
"V282-26, session `<SD>`".

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "ops(v282): ALERT_SIMPLE_FIRST=on on production for the <SD> session"
```

Do **not** push it: that would deploy and restart the bot inside the 24 hours.

- [ ] **Step 5: Check the first alert**

On `SD`, after the first scan that posted an alert:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -h '\"alert.simple_posted\"' logs/events/events-<SD>.jsonl | tail -3; docker compose logs --since 2h bot 2>&1 | grep -c 'StoreWriteHalt\|scan.early_post.finisher\|simple_send_failed\|level_mismatch\|Traceback'"
```

Expected: a line with `scan_start_to_simple_s` as a number, and `0`. Look at the two messages in Discord as well: the simple one
first, the full one with its chart after it, with the same entry, stop and targets.

A `StoreWriteHalt`, a `finisher` line, a `Traceback` from `alert-finisher`, any `level_mismatch`, or two different sets of levels:
go to Step 7's `off` at once and record a FAIL with the lines. One `simple_send_failed` is covered by the retry: note it.
`scan_start_to_simple_s: null` means the bot restarted between analysis and post, or the field is broken: with no restart it
is a finding.

- [ ] **Step 6: Read the session**

After 01:00 UTC of the next day (20:00 New York), when the day's events are complete. `<OFF>` is the last full weekday
with the switch off, normally `RD`; it stays the same day if `SD` has to move:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <SD> --previous <OFF>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T -e PGOPTIONS='-c default_transaction_read_only=on' db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -v day=<SD> -f -" < <scratchpad>/v273_integrity.sql
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 30h bot 2>&1 | grep -c 'scan.early_post.finisher\|simple_send_failed\|level_mismatch\|StoreWriteHalt'"
```

Then the three commands of V282-18 Step 2 and the stage command of V282-18 Step 3, over `<SD>`. They also give this session's
value of every other bar, which V282-27 judges.

Is `<OFF>` older than ten weekdays, its events file is gone and `rule_5` reads `n/a`. Then take its scan p50 from the copy in
Results and compute the rule by hand.

- [ ] **Step 7: Act on the result**

| v273's rules | This spec's clock | What happens |
|---|---|---|
| all pass | `PASS` | The switch stays `on`. |
| all pass | `MISS` | The switch stays `on`: an earlier text is no harm. The missed bar goes to the partner in V282-27. |
| one fails | `PASS` or `MISS` | **Off**, as agreed in Step 3, even when this spec's bar passes. Then ask the partner with both sets of numbers: leave it off and cut the longest stage (recommended), or turn it on again knowing which rule it fails. |
| `NOT JUDGED` | `WAIT` | The switch stays `on`. Record the day in one line and repeat Steps 5 and 6 on the next full NYSE day. |
| all pass | `WAIT` | As above for this spec's clock: v273's verdict stands, the bar is read again on the next full NYSE day. |

Off, through `mirror-prod`:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_SIMPLE_FIRST off && docker compose kill -s HUP bot"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && sleep 5 && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST)\"; docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT count(*) FROM manual_close_notify WHERE delivered_at IS NULL AND doc->>'kind' = 'alert' AND doc->'payload'->>'full_pending' = 'true'\""
```

Expected: `on off`, and a count that reaches 0 within two minutes of the last scan. **A code rollback may start only after that**
(`LIFECYCLE_NOTIFICATIONS.md` § Rollback), which also holds for any later rollback while the switch is on.

- [ ] **Step 8: Record it**

Append to `SPEC`, at the end of `## Results`, every `<...>` filled:

```markdown
### `ALERT_SIMPLE_FIRST=on` (<SD>)

On since <UTC time> (mirror commit <sha>), bot <version>, `CHART_RENDER_PROCESS=off`. Compared with <OFF> (switch off).

| Rule | Value | Limit | Verdict |
|---|---|---|---|
| v282: scan start to simple alert p50 / p90 (alerts) | <s> / <s> s (<n>) | ≤ 25 / 30 s | <PASS, MISS or WAIT> |
| v273, 1: analysis to simple alert p50 / p90 (alerts) | <s> / <s> s (<n>) | ≤ 15 / 30 s | <PASS or FAIL> |
| v273, 3: without plan; without paper trade; doubled; level mismatch | <n>; <n>; <n>; <n> | 0 each | <PASS or FAIL> |
| v273, 4: fallback posts | <n> of <n> (<pct> %) | ≤ 5 % | <PASS or FAIL> |
| v273, 5: scan p50 against <OFF>, whole New York day | <s> against <s> s (<pct> %) | ≤ +10 % | <PASS or FAIL> |
| v273, 2: analysis to full alert p50 | <s> s | reported only | — |

In the trial of 2026-12-22 rule 1 read 37.1 / 41.7 s over 13 alerts.
Alert stages (median s): <picked, quoted, requoted, gated, fitted, planned, logged, queued, total>.
Days without a verdict: <none, or each day with its alert count>.
**The switch is <on / off since UTC time, mirror commit sha>.** <One sentence naming the deciding number, and the partner's answer if there was one.>
```

Update the `DEPLOY_HETZNER.md` row: `on`, "V282-26 PASS `<SD>`", or `off` with its UTC time and "V282-26 FAIL".

Append to v273's `## Handoff`:

```markdown
- <date>, **V273-17 repeated as V282-26 (session <SD>): <PASS | FAIL>.** Simple p50/p90 <s> / <s> s against 15 / 30 s; fallback <n> of <n>;
  scan p50 <pct> % against <OFF>; integrity counts <n>/<n>/<n>/<n>. `ALERT_SIMPLE_FIRST` is `<on | off>` in production since <UTC time>.
  V273-18 <is the partner's next decision | waits for a fix>. Table: the v282 spec, § Results.
```

- [ ] **Step 9: Commit**

```bash
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v282): ALERT_SIMPLE_FIRST verdict <PASS|FAIL>"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only. Leave it unpushed while another
session is still to be read.

### Task V282-27: Acceptance and the growth limit

**Model:** sonnet — collects recorded readings, one fixed trial and its table; every judgement beyond the bars is the partner's.

**Files:**
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (`## Results`)
- Modify: `docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md` (`## Handoff`)

**Interfaces:**
- Consumes: every section under Results so far; `SD`'s goal report (V282-26 Step 6); the report's `warming_over_p50_s`;
  `first_load.new_tickers` (V282-10).
- Produces: `### Acceptance` under Results with one verdict per bar and the measured ticker limit; the Handoff item
  `Acceptance read (`; then `/panel` and `/close-out`.

**Rules:**
- The bars are fixed. A `MISS` is never read again in the hope of a better day; it goes to the partner with its numbers.
- **`WAIT` is not a pass.** The plan stays open while a bar is on `WAIT`, unless the partner says in so many words that it
  may close with that bar unjudged.
- A bar on `WAIT` is read one session at a time. Sessions are never added together to reach five cases.
- The acceptance session is `SD`, the first with every part live. `TD` judges only the bar with 10 added tickers and may not
  be the same day, because new tickers change the other figures.

- [ ] **Step 1: Fill the verdicts from `SD`**

Take all bars except the last from `SD`'s goal report and its `sar` reading. If v273's rules turned the switch off, the two
simple-alert bars keep `SD`'s verdict with the note "switch off since": then the feature that meets the bar is not running, and
Step 7 puts that to the partner.

- [ ] **Step 2: Read on for a bar on `WAIT`**

Expect this for the scenario bar (5 scans with 10 or more scenarios; 2026-12-31 had 1) and the simple-alert bar (5 alerts;
2026-12-31 had 1, 2026-12-22 had 13). After each full NYSE day with `deploys` `[]` and 24 h of bot uptime, run the goal report
over that day. The first day with enough cases gives the verdict, whatever it is. Event files are kept for ten weekdays, so do
not postpone it. One line per day goes into Results: date, cases, verdict. Steps 3 to 5 need not wait for this.

- [ ] **Step 3: PARTNER — ask for 10 new tickers**

This changes production's watchlist, so it needs its own yes. `AskUserQuestion`, and say in it:

- what happens: 10 tickers join at about 16:00 UTC on `TD`; the scans should stay within 5 s of their median, and no session
  may push before `TD` is read;
- what it costs: they are real watchlist entries, so they can produce alerts and paper trades from then on;
- what the partner decides: which 10, when `TD` is, and whether they stay afterwards. The partner names the tickers (US
  stocks or ETFs that Alpaca serves) or approves a proposed list;
- what it does not do: gold, silver, aliased and previously watched tickers do not count, because they are never "new".

A no, or "later": the bar stays on `WAIT` and goes to Step 7.

Then check that all ten are new, before `TD`. A ticker that was watched once may still have its file:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c \"from swingbot.core.marketdata.first_load import new_tickers; print(new_tickers('<T1> <T2> <T3> <T4> <T5> <T6> <T7> <T8> <T9> <T10>'.split()))\""
```

Expected: all ten. Ask for a replacement for any that is missing.

- [ ] **Step 4: Add them just before a scan starts**

Check `TD`'s uptime as in V282-18 Step 1. **The moment matters:** scans start every 5 minutes, and the refresher may load ten
tickers in less than that. Added right after a scan started, they can all be loaded before the next one, no scan
ever leaves them out, and the bar stays on `WAIT`. So find the rhythm first, at about 16:00 UTC:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -h '\"scan.finished\"' logs/events/events-<TD>.jsonl | tail -4" | python -c "
import datetime, json, sys
for line in sys.stdin:
    row = json.loads(line)
    end = datetime.datetime.fromisoformat(row['ts'])
    start = end - datetime.timedelta(seconds=row['duration_s'])
    print('started', start.strftime('%H:%M:%S'), 'took', row['duration_s'], 's, next about', (start + datetime.timedelta(minutes=5)).strftime('%H:%M:%S'))
"
```

About 30 s before the next start, add all ten **in one go**: Watchlist page, the add box takes a pasted list. The partner does it, or
the controller with Playwright and the `.env` login, never printed. The page looks each symbol up first, so the
tickers reach the list a few seconds later. It answers with `added`; a symbol under `not_found` or `already_present` does not count.

Then watch, without touching anything else:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -hE 'New tickers:|first load|still without history' logs/bot.log logs/refresher.log | tail -20"
```

Expected: `New tickers: 10 of <n> left out` in the next scan, then `first load` lines, then scans with the larger list. A ticker still
warming after 15 minutes is the safety net at work and a finding. If scans slow down badly or other tickers vanish from them,
remove the ten with the partner's yes and run `prod-incident`.

- [ ] **Step 5: Read `TD`**

Save as `<scratchpad>/growth.py`; it is not committed. It was run against production on 2027-01-01:

```python
"""Scan time by watchlist size, and the size that still fits in 30 s. Read-only, a one-off."""
import sys
from datetime import datetime

sys.path.insert(0, ".")
from swingbot.core.infra.percentiles import percentile                # noqa: E402
from swingbot.core.infra.telemetry_archive import telemetry_rows      # noqa: E402

LIMIT_S, CACHE_ENTRIES = 30.0, 2100
since, until = (datetime.fromisoformat(stamp.replace("Z", "+00:00")) for stamp in sys.argv[1:3])
rows = [row for row in telemetry_rows(since)
        if row.get("at") and since <= datetime.fromisoformat(row["at"]) < until and row.get("duration_s") is not None]
warming = [n for n, row in enumerate(rows) if row.get("warming")]
if warming:                                  # by hand: every scan around the new tickers' arrival
    for row in rows[max(0, warming[0] - 2):warming[-1] + 4]:
        print(row["at"][11:19], f"{row['duration_s']:.1f}s", "tickers", row.get("tickers"),
              "warming", len(row.get("warming") or []), "hits", row.get("cache_hits"), "misses", row.get("cache_misses"))

by_size = {}
for row in rows:
    if row.get("tickers") and not row.get("warming"):
        by_size.setdefault(row["tickers"], []).append(row)
for size, scans in sorted(by_size.items()):
    def at(name, q=50):
        return percentile([(s.get("phases_s") or {}).get(name) for s in scans], q) or 0.0
    p50, p95 = (percentile([s["duration_s"] for s in scans], q) for q in (50, 95))
    grows = at("crawl") + at("live_prices") + at("enrichment") + at("analysis")
    print(f"{size} tickers, {len(scans)} scans: p50 {p50:.1f}s p95 {p95:.1f}s analysis {at('analysis'):.1f}s "
          f"({at('analysis') / size:.3f} s per ticker)")
    for name, cost in (("only analysis grows", at("analysis")), ("every phase grows", grows)):
        fits = [f"{size + (LIMIT_S - t) * size / cost:.0f}" if t < LIMIT_S and cost else "already over" for t in (p50, p95)]
        print(f"  tickers at 30 s if {name}: p50 {fits[0]}, p95 {fits[1]}")
last = rows[-1] if rows else {}
if last.get("cache_entries") and last.get("tickers"):
    print(f"cache: {last['cache_entries']} entries, {last.get('cache_evictions')} evictions, full at about "
          f"{last['tickers'] * CACHE_ENTRIES / last['cache_entries']:.0f} tickers (only without evictions); "
          f"rss_mb max {max(row.get('rss_mb') or 0 for row in rows)}")
```

After 21:00 UTC:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - \
  --since <TD>T14:30Z --until <TD>T21:00Z" < scripts/perf/scan_goal_report.py
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - <TD>T14:30Z <TD>T21:00Z" < <scratchpad>/growth.py
bash scripts/ops/ssh-hetzner.sh "LC_ALL=C sar -r -f /var/log/sysstat/sa<DD> -s 14:30:00 -e 21:00:00" \
  | awk '$3 ~ /^[0-9]+$/ && (m == "" || $3 + 0 < m) { m = $3 + 0 } END { printf "%d MB\n", m / 1024 }'
```

**The bar** is the report's `warming_over_p50_s`. It is `WAIT` when fewer than 10 different tickers were ever seen warming.
Then the add was too quick to be seen: say so, and ask the partner whether to try ten others or to leave the bar unjudged.

**By hand,** from the scan list that `growth.py` prints first, because the report does not see them:

- the first scan in which the new tickers take part. It analyses them with a cold cache (`misses` jumps). Give its time minus the
  session p50. More than 5 s over does not change the bar's verdict, but it is a finding for the partner;
- any scan with `tickers 0`: every ticker was warming. Not possible while the old ones have their files, so one is a fault.

- [ ] **Step 6: State the growth limit**

`growth.py` gives two figures per list size: how many tickers fit in 30 s if only the analysis grows with the list, and if
every phase does. The truth lies between, because Alpaca answers many tickers per request. Report:

- **the measured part:** scan p50 and p95 at the old and at the new size. Ten tickers are few: a difference below 2 s is
  noise, and then say "no difference measured";
- **the limit:** the range for p50 and for p95 at the new size, called an extrapolation. The spec's estimate was about 200;
- **what ends it first:** the time, the cache (full at 2,100 entries; the script names the ticker count, both lanes'
  symbols included), or memory (`MemAvailable` above 1.0 GB and the growth of `rss_mb` from `SD` to `TD`).

- [ ] **Step 7: PARTNER — what is left to decide**

One question per message, only those that apply, numbers first:

1. **A missed bar:** find the cause in a follow-up (recommended), accept the measured value, or roll that release back.
   A rollback while the switch is on starts with V282-26 Step 7's `off`.
2. **A bar on `WAIT`:** keep the plan open and read the next sessions (recommended), or close it with the bar recorded as
   unjudged. Name the bar, the days read and how many cases each had.
3. **The switch is off although this spec's clock passed:** both tables, options as in V282-26 Step 7.
4. **The ten tickers:** keep or remove them. Removing one goes through the Watchlist page; its trades are not touched.
5. **The three reads left alone** (`update_open_trades`, `mark_near_close`, the balance sum), with V282-18's table: nothing
   (recommended while they take under 2 s together in a session), or their own spec.
6. **The limit is below the size the partner plans:** analysis on more than one core is its own spec.

- [ ] **Step 8: Record it**

Append to `SPEC`, at the end of `## Results`, every `<...>` filled:

```markdown
### Acceptance (<date>)

Acceptance session <SD>, bot <version>, <n> scans over <tickers> tickers. Session with 10 added tickers: <TD>.

| Bar | Before (<BD>) | Result | Pass mark | Verdict (session) |
|---|---|---|---|---|
| Scan duration p50 / p95 | <s> / <s> s | <s> / <s> s | ≤ 25 / 30 s | <PASS or MISS, each> |
| Crawl p50 | <s> s | <s> s | ≤ 8 s | <PASS or MISS> |
| Live prices p50 | <s> s | <s> s | ≤ 4 s | <PASS or MISS> |
| Analysis, 10 or more scenarios minus none (scans) | <s> s | <s> s (<n> and <n>) | ≤ 4 s | <PASS, MISS or WAIT> (<day>) |
| Cache hit share after the first scan | <share> | <share> | ≥ 90 % | <PASS or MISS> |
| Scan start to simple alert p50 / p90 (alerts) | not measured | <s> / <s> s (<n>) | ≤ 25 / 30 s | <PASS, MISS or WAIT> (<day>) |
| Lowest `MemAvailable` (bot `rss_mb` before and after) | <MB> MB | <MB> MB (<MB> and <MB> MB) | ≥ 1.0 GB | <PASS or MISS> |
| Scan duration with 10 tickers added, slowest minus p50 | 3,019.6 s with 23 (2026-12-29) | <s> s | ≤ 5 s | <PASS, MISS or WAIT> (<TD>) |

First scan with the new tickers: <s> s over the p50. Switch: <on, or off since ...>. Days read for a waiting bar: <none, or each day with its cases>.
**Growth limit:** <old size> tickers took p50 / p95 <s> / <s> s, <new size> took <s> / <s> s. Extrapolated, a scan reaches 30 s at <low>-<high>
tickers for its p50 and <low>-<high> for its p95; <time, cache or memory> ends it first. The spec had estimated 200.
The partner decided: <each question with its answer>.
```

Add to the index's `## Handoff`, as the next numbered item:

```markdown
<n>. **Acceptance read (<date>):** <n> bars PASS, <n> MISS (<names>), <n> WAIT (<names>). Limit <low>-<high> tickers. `ALERT_SIMPLE_FIRST` <on / off>.
    <The plan may close / stays open for: bar names.> Partner: <decisions>.
```

```bash
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md docs/superpowers/plans/2027-01-01-v282-scan-and-issue-under-30s_0-index.md
git commit -m "docs(v282): acceptance verdicts and the measured ticker limit"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

- [ ] **Step 9: Close the plan, or leave it open**

Go on only when every bar is `PASS`, or the partner has answered Step 7 for each one that is not. Otherwise stop here: the
Handoff item says which bar is open, and Step 2 goes on day by day.

1. `/panel staff-engineer,quant-engineer,senior-engineer` over the merged diff of both releases and § Results, the roles of the
   spec's `Panel:` line. A `BLOCKING` finding stops the close-out.
2. `/close-out`. For this plan: **no bump**, both releases made theirs; skills that cite `_crawl_latest_data`,
   `STRUCTURE_CACHE_MAX`, `settled_trades` or the watchlist warning are aligned; `guide_sources.py` decides about the
   guide; spec and all parts of the plan move to `implemented/`; the worktrees of both release branches go.
3. Tell the sessions of v280 and v283 through their plans' `## Handoff`, one line each: v282 is on `main`, V280-24 and V280-33b
   re-anchor now, and v282 holds no measurement window any more.
4. **PARTNER:** the documents are still unpushed. Show `git log --oneline origin/main..main`, say that the push redeploys
   the same code, and push after the US close with a yes. Then watch CI until it is green.

