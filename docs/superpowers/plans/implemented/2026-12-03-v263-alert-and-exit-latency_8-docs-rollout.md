# v263 — Alert and exit latency, part 8: docs, the two switch-on sessions, shadow removal

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Rollout, § Goals and measurement, § Error handling, § Results, § Part A (Shadow end-of-scan set)
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md). The Goal, Global Constraints, Contracts, Parallelisation and Handoff there bind every task below.

This part takes v263 from merged code to a judged rollout. V263-21 writes the
docs, traps, deploy runbook and skill text for what parts 1-7 built, so the
release ships with both switches `off` and an operator who knows how to turn
them on and back off. V263-22 and V263-23 are the spec's Rollout steps 2 and
3. Each is one weekday session on production with one switch on. Each
session's numbers go into the spec's `## Results`, and the verdict goes into
the index `## Handoff`. V263-24 deletes the shadow dry run, its JSONL file and
its report one release after V263-22's verdict, as the spec's Part A says
(owner: "this spec's final task").

**Operational tasks.** V263-22 and V263-23 change no code. Their scratch
scripts live in the session scratchpad and are piped to the VM over stdin,
never committed. Every production change goes through the `mirror-prod`
skill, which means a `.env` flip is mirrored into
`docs/deploy/DEPLOY_HETZNER.md`'s v263 table and committed the same session
(spec § Rollout 4). Read-only production access through
`scripts/ops/ssh-hetzner.sh` needs no asking (CLAUDE.md). Flipping a switch
is the partner's call (spec: "Partner turns ..."), so the controller asks
first with `AskUserQuestion`.

**Clock trap.** Git Bash has no timezone data, so `TZ=Europe/Berlin date`
prints UTC. Work every New York and Berlin time out from `date -u`. In
December, New York is UTC−5 and Berlin is UTC+1. The scratch scripts convert
with `zoneinfo` inside the container, which has the data.

# Phase 8 — Docs and rollout

### Task V263-21: Docs, traps, deploy notes, skill alignment, Codex mirror

**Model:** haiku — fixed text into six docs at named anchors, plus one generator run; every word is given below.

**Needs:** V263-14, V263-19 and V263-20 merged on the branch, so every symbol named below exists. Run `git grep -n "def _build_alert\|def _early_process\|def _end_pass\|def stub_alert\|def send_alert_event\|def stream_wake\|def woken_pass\|_MONITOR_LOCK =\|def current_levels\|def _monitor_quotes_async" -- swingbot` first. Every name must hit. A miss means an earlier task is not merged, so stop.

**Files:**
- Modify: `docs/claude/architecture.md` (new bullet directly above `- Tests build OHLCV frames with`, l.215 today)
- Modify: `docs/claude/known-traps.md` (new last section)
- Modify: `AGENTS.md` (the `known-traps.md` bullet, l.194 today)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new `###` section directly above `## Not scheduled yet: the option-chain archive`)
- Modify: `docs/deploy/LIFECYCLE_NOTIFICATIONS.md` (new section above `## Rollback`, plus one paragraph at the end of `## Rollback`)
- Modify: `.claude/skills/alert-surface/SKILL.md`, then regenerate `.agents/skills/alert-surface/` with `python scripts/dev/sync_codex.py`
- Test: `tests/hooks/test_codex_mirror.py`, `tests/hooks/test_skill_shape.py`, `tests/hooks/test_doc_sections.py`, `tests/hooks/test_skill_citations.py` (existing; no new test, see Step 1)

**Interfaces:**
- Consumes: the names in the Needs line, plus `config.ALERT_EARLY_POST`, `config.HEAT_EARLY_RESERVE_PCT`, `config.STREAM_MONITOR` (V263-1), `alert_outbox.ALERT_STUB_HOLD_S` (V263-3b), `alert_delivery.waker` (V263-4b), `scripts/reports/early_post_report.py` (V263-13).
- Produces: the known-traps heading `## Early alert path and the stream monitor (v263)`, which the skill reads through `doc_section.py` with the argument `"Early alert path"`. It also produces the DEPLOY_HETZNER section `### v263 early alerts and stream monitor rollout` with its flag table. V263-22 and V263-23 fill that table's rows, and V263-24 removes its shadow line.

**Rule for this task.** The shadow file and its report are named in **one place only**, the DEPLOY_HETZNER v263 section. V263-24 deletes them, and keeping the names out of the other docs means V263-24 edits one doc, not five.

- [ ] **Step 1: Record the red state.** No new test file. The existing hook tests guard every edit here:
  - `test_every_doc_section_command_in_a_skill_names_real_headings` fails while the skill names `"Early alert path"` and known-traps has no such heading.
  - `test_codex_mirror_is_current` fails while `.agents/skills/alert-surface/` is stale.
  - `test_new_skills_stay_within_the_line_budget` caps the skill at 80 lines.
  - The citation lint fails on a skill path or symbol that does not exist.

  Do Step 6 (the skill) first, then run:
  `python scripts/dev/testrun.py file tests/hooks/test_doc_sections.py tests/hooks/test_codex_mirror.py`
  Expected: FAIL in both tests named above.

- [ ] **Step 2: `docs/claude/architecture.md`.** Insert this bullet directly above the line `- Tests build OHLCV frames with ...`:

````markdown
- **Early alerts and the stream monitor (v263).** Two switches, both `off`
  by default and both hot-reloadable. With `ALERT_EARLY_POST=on`, only the
  scheduled scan (`_session_scan_tick` → `_run_scan_posting_partial(early_post=True)`
  → `run_scan(early_post_wake=...)`) posts each alert as soon as its ticker
  is analysed. Manual `/scan`, recap, the admin-UI scan, the strategy pass and
  `short_run` keep the end-of-scan path. The switch is read once per scan,
  right after `_reload_config_before_scan()`. Pool threads only analyse and
  enqueue. One consumer thread (`early_post.EarlyPoster`, thread
  `early-post`) runs `_early_process` per ticker: `_merge_ticker`, then the
  shared per-item body `_build_alert` in the order requote → reversal
  settlement → heat against `cap × (1 − HEAT_EARLY_RESERVE_PCT/100)` →
  cluster → kill label → persist plan → outbox stub → `log_trade` → chart
  and embed → outbox fill → wake. After `map_tickers` returns, `_end_pass`
  runs today's best-first pass over held and undecided items at the full
  cap. Alerts reach Discord through the durable `notify_queue` (kind
  `alert`, `alert_outbox.stub_alert`/`fill_alert`), drained by
  `deliver_lifecycle_tick` through `alert_delivery.send_alert_event` →
  `alerts._deliver_alert`, the same per-alert body `_send_alerts` uses. The
  consumer's `EarlySink.fill` calls `alert_delivery.waker`, which drains at
  once; the 30 s `config_watcher` call is the restart and retry path. With
  `STREAM_MONITOR=on` in the bot container only (`config.PROCESS_ROLE ==
  "bot"`), `stream_watch.StreamWatcher` holds one Alpaca IEX trades socket on
  its own thread and loop, 04:00–20:00 ET, over at most 30 symbols from
  `stream_levels.current_levels()`. A qualifying print that touches a level
  is a wake-up for `stream_monitor.stream_wake`. It runs `woken_pass` under
  `loops._MONITOR_LOCK`, the lock the 60 s `trade_monitor` tick also takes:
  the whole `run_manager_tick()` for plans, `_check_open_ticker` with a
  `monitor_quotes` price for non-plan trades. The 60 s poll stays as the
  backstop. Under `MARKETDATA_ASYNC=on`, `monitor_quotes` asks the v262
  `md_loop` (`plan_manager._monitor_quotes_async`) instead of a spawned
  process; spot metals keep the spawned worker. Traps:
  `known-traps.md` § Early alert path and the stream monitor (v263).
````

- [ ] **Step 3: `docs/claude/known-traps.md`.** Append at the end of the file (after the last line of the v192 section, one blank line between):

````markdown
## Early alert path and the stream monitor (v263)

- **A posted alert is never withdrawn.** On an early scan, a later cluster
  sibling that conflicts with a plan posted earlier in the same scan is
  *suppressed*: not persisted, not logged, not posted, and it emits
  `alert.suppressed(ticker, by_ticker, score, by_score)`. Nothing goes back
  and revokes the posted plan. The partner accepted this cost on 2026-12-02.
  Do not add a revoke.
- **`ALERT_EARLY_POST=off` is byte-identical to the pre-v263 scan, its heat
  double count included.** On the `off` order the heat label runs after
  `log_trade`, so at the cap's edge the candidate counts twice (once in
  `open_trades`, once as `candidate_risk_pct`). The early order counts it
  once. `tests/scanning/test_build_alert_checks.py` pins both. Removing the
  `off` double count changes `off` and needs its own spec.
- **Early posting is scheduled-scan only.** The kwarg is
  `_run_scan_posting_partial(early_post=True)`, set only by
  `_session_scan_tick`. The admin-UI scan shares `_run_scan_posting_partial`,
  so never default it to True.
- **One thread writes.** Heat checks and store writes of an early scan run
  only on the `early-post` consumer thread. A pool-thread callback that does
  more than `EarlyPoster.submit` lets two tickers pass the reserve together.
  `map_tickers` swallows every worker exception to `None`, so a bug there is
  silent.
- **`StoreWriteHalt` on the consumer** stops the drain and is raised by
  `_sync_run_scan` after `map_tickers` returns. A `try/except` around the
  consumer that swallows it lets an early scan keep issuing after a write
  failure.
- **Running `data_fail_frac` uses `len(tickers)` as its denominator**, not
  the count seen so far. A seen-so-far denominator engages the kill switch on
  one early failure, and only a manual `!killswitch off` releases it.
- **The `alert` outbox kind and rollback.** Early alerts are `notify_queue`
  rows of kind `alert`: a stub written before `log_trade`, held
  `ALERT_STUB_HOLD_S` (120 s), then filled with the embed. An image older than
  the v263 release blocks `alert` rows as `malformed_payload`, so a rollback
  goes to the v263 release or newer (`docs/deploy/LIFECYCLE_NOTIFICATIONS.md`).
  A stub never filled posts `build_strategy_alert_embed(plan)` after the hold.
  That fallback embed is the only alert embed rebuilt from a stored plan.
- **The per-item body is `_build_alert`, not `_sync_run_scan`.** Source-text
  pins that used `inspect.getsource(_sync_run_scan)` for alert-loop lines
  (reversal settlement, lane overlap, chart call, heat and cluster call
  sites) now read `_build_alert`. A pin moved back to `_sync_run_scan` passes
  vacuously, or fails for the wrong reason.
- **A stream touch is a wake-up, never a fill.** Plan-linked trades and
  pending entries change state only through `run_manager_tick`, which fetches
  its own quotes. Non-plan trades use the `monitor_quotes` price for that
  symbol, never the print. Exit levels come from ACTIVE and PARTIAL plans,
  never from a plan-linked trade's frozen `stop_loss`/`take_profit`.
- **One Alpaca websocket per account.** Dev and production share the `.env`
  keys. The watcher connects only when `STREAM_MONITOR == "on"` **and**
  `config.PROCESS_ROLE == "bot"`. Never gate it on a raw environment read,
  and never open a socket in a test (inject `connect=`).
- **Quiet hours win over the stream.** The socket stays up 04:00–20:00 ET,
  but a woken plan check returns `[]` in quiet hours exactly like the poll
  (partner, 2026-12-03). With the defaults (23:00–08:00 Berlin, 17:00–02:00
  ET) touches between 17:00 and 20:00 ET act only after quiet hours end. The
  spec's Results records this as a known limit, not a bug.
- **`loops._MONITOR_LOCK` is an `asyncio.Lock`.** It binds to the first loop
  that contends it, so a test driving contention under `asyncio.run`
  monkeypatches a fresh Lock. `PlanManager.poll` is baselined at complexity 19,
  so the lock goes around the call, never inside it.
````

- [ ] **Step 4: `AGENTS.md`.** In the bullet that starts ``- `known-traps.md`: data caching``, replace its last clause, ``the liquidity floor, production `.env` (never `sed -i`).``, so that the bullet's continuation line reads:

```markdown
  cap/clamp, the liquidity floor, production `.env` (never `sed -i`), the
  v263 early alert path and stream monitor (`ALERT_EARLY_POST`,
  `STREAM_MONITOR`; a posted alert is never withdrawn, `off` is
  byte-identical, a stream touch is a wake-up, never a fill).
```

  Keep the bullet's first line as it is.

- [ ] **Step 5: `docs/deploy/DEPLOY_HETZNER.md`.** Insert directly above `## Not scheduled yet: the option-chain archive`:

````markdown
### v263 early alerts and stream monitor rollout

| Flag | Production value | Set |
|---|---|---|
| `ALERT_EARLY_POST` | `off` | with the v263 release (V263-21) |
| `HEAT_EARLY_RESERVE_PCT` | `25` | default, never set in `.env` |
| `STREAM_MONITOR` | `off` | with the v263 release (V263-21) |

One switch per weekday session, in order: `ALERT_EARLY_POST` (V263-22),
then `STREAM_MONITOR` (V263-23). Set and unset each through `mirror-prod`:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_EARLY_POST on && docker compose kill -s HUP bot"`.
Then update the row above and commit. Both switches are hot-reloadable. A scan
already running keeps the value it read at its start.

Session read-back (read-only):
- Latency: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --date <YYYY-MM-DD> --json"`
  gives `latency.signal_to_post_s` and `latency.touch_to_detect_s`.
- Early posting against the shadow end-of-scan set (`logs/early_post_shadow.jsonl`):
  `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --since <YYYY-MM-DD>"`.
  The shadow file and this report are removed one release after the
  `ALERT_EARLY_POST` verdict (V263-24).

Rollback: `python3 scripts/ops/env_set.py <FLAG> off` plus
`docker compose kill -s HUP bot`. An `off` early-post scan is byte-identical
to the pre-v263 scan. An image rollback goes no further back than the v263
release: older images block the queue's `alert` rows as `malformed_payload`
(LIFECYCLE_NOTIFICATIONS.md § Rollback). Never set `STREAM_MONITOR=on` on a
dev instance in the hope that it connects. `PROCESS_ROLE` keeps it off there,
and Alpaca allows one stream socket per account.
````

- [ ] **Step 6: `.claude/skills/alert-surface/SKILL.md`** (77 lines today, 80 at most after this edit):
  - In the frontmatter `description`, replace `scan_run.py's alert-building loop` with `scan_run.py's alert-building body (_build_alert, the early-post path)`. Keep it one double-quoted scalar.
  - In Step 1's command line, append the argument ` "Early alert path"` after `"The market_data cache never self-heals"`.
  - In **Where the code actually is**, replace the closing words ``and `scan_run.py` (`_sync_run_scan`'s alert-building loop).`` (they span two lines) with:

```markdown
and `scan_run.py` (`_build_alert`, the per-item body both the end-of-scan
loop and the v263 early path call). Early alerts are sent from the outbox
by `alert_delivery.send_alert_event` through `alerts._deliver_alert`.
```

  - Add one row at the end of the **Known wrong turns** table:

```markdown
| "The early path is faster if the consumer sends the alert itself" | Every early alert goes through the `notify_queue` `alert` row and `_deliver_alert`; a direct send skips the outbox (no restart re-send), the cooldown, the simple-channel mirror and `record_feed_post`. |
```

  - Run `python scripts/dev/sync_codex.py`, then `python scripts/dev/sync_codex.py --check`. Expected: exit 0.
  - Run `wc -l .claude/skills/alert-surface/SKILL.md`. Expected: 80 or fewer. If it is over, join the new **Where the code** sentence onto the line before it rather than dropping any text.

- [ ] **Step 7: `docs/deploy/LIFECYCLE_NOTIFICATIONS.md`.** Insert directly above `## Rollback`:

````markdown
## Alert rows (v263)

With `ALERT_EARLY_POST=on`, the scheduled scan writes each early alert to
this queue as kind `alert`, in two phases. The stub (plan id, ticker,
analysed time) is written before the trade is logged and is due only after
120 seconds. The fill (the built embed, the simple embed and the chart path)
makes the row due at once and wakes delivery. Delivery sends through the
same per-alert body as an end-of-scan alert (cooldown, simple-channel
mirror, firehose routing). An alert the symbol cooldown holds is
acknowledged with message ID `held`. A stub never filled (a crash between
the phases) is sent after its hold with the plan's fallback embed. Alert
rows count in the health panel's pending, blocked and oldest-age figures
like any other row. The 30-second watcher tick re-sends them after a restart
or a Discord outage, at least once and with the same Event ID.
````

  Then append this paragraph at the end of `## Rollback`:

```markdown
**v263 `alert` rows.** An image older than the v263 release does not know the
`alert` kind and blocks those rows as `malformed_payload`. Roll the image back
to the v263 release or newer only. To stop new rows, set
`ALERT_EARLY_POST=off` (DEPLOY_HETZNER.md § v263 early alerts and stream
monitor rollout); rows already queued are still delivered by this release.
```

- [ ] **Step 8: Check the shadow rule and the docs tests**

Run: `git grep -n "early_post_shadow\|early_post_report\|early_shadow" -- docs/claude AGENTS.md docs/deploy .claude .agents`
Expected: matches only in `docs/deploy/DEPLOY_HETZNER.md`.

Run: `python scripts/dev/testrun.py file tests/hooks/test_doc_sections.py tests/hooks/test_codex_mirror.py tests/hooks/test_skill_shape.py tests/hooks/test_skill_citations.py`
Expected: PASS, `0 failed`, `0 xfailed`. The Needs grep has already proved the code, so a citation finding on a name above means the name is wrong in this text, not missing from the code. Fix the text, never the allowlist.

Run: `python scripts/dev/doc_section.py docs/claude/known-traps.md "Early alert path"`
Expected: prints the new section only, exit 0.

- [ ] **Step 9: Commit**

```bash
git add docs/claude/architecture.md docs/claude/known-traps.md AGENTS.md docs/deploy/DEPLOY_HETZNER.md docs/deploy/LIFECYCLE_NOTIFICATIONS.md .claude/skills/alert-surface/SKILL.md .agents/skills/alert-surface
git commit -m "docs(v263): early alert path and stream monitor in architecture, traps, deploy runbook, outbox notes and the alert-surface skill"
```

### Task V263-22: Rollout step 2: `ALERT_EARLY_POST=on` session, report, verdict

**Model:** opus — a production switch, a pass/fail verdict against the spec's numbers, and a written judgement the partner acts on.

**Needs:** V263-21 merged to `main`, released and deployed with both switches `off` (index § Parallelisation, Tail). v261 must be writing events on production (`logs/events/events-<date>.jsonl`). This task changes no code and runs on `main`.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-v263-alert-and-exit-latency-design.md` (`## Results`: the placeholder line `_Filled after each switch-on session._` is replaced by this task's subsection; V263-23 appends below it)
- Modify: `docs/superpowers/plans/2026-12-03-v263-alert-and-exit-latency_0-index.md` (`## Handoff`: a new item after the last numbered one)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the `ALERT_EARLY_POST` row of the v263 table). This is the `mirror-prod` record of the `.env` flip (spec § Rollout 4), and it is not in the ledger row.
- Scratch, never committed: `<scratchpad>/v263_early_session.py`

**Interfaces:**
- Consumes: `scripts/reports/early_post_report.py::compare(rows) -> dict` and `early_shadow.SHADOW_PATH` (V263-13), `config.EVENTS_DIR` (V261-1), `swingbot.core.infra.percentiles.percentile(values, q)` (V261-11), and the `alert.posted` fields `signal_to_post_s`, `scan_start_to_post_s` and the `alert.suppressed` fields `score`, `by_score` (V263-2).
- Produces: the verdict `PASS` or `FAIL` in the spec's Results and the index Handoff. V263-24 starts only from a recorded verdict.

**Pass rule (spec § Rollout step 2, verbatim numbers).** All three must hold over the session:
1. early alerts the end-of-scan path would not have posted ≤ **5 %** of the session's alerts (`compare.early_not_in_shadow_pct <= 5.0`);
2. heat at scan end never above the cap (`compare.heat_over_cap_scans == 0`);
3. `signal_to_post_s` p50 ≤ **15 s**.

Otherwise the switch goes back to `off` and the Results record why. A session with no alerts at all (`compare.alerts == 0`) cannot be judged: the switch stays on and the next weekday is the session, read the same way. The spec's goal table also has p90 ≤ 30 s. It is reported, but the rollout's pass rule does not use it.

- [ ] **Step 1: Confirm the release and the baseline (read-only)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.STREAM_MONITOR, c.HEAT_EARLY_RESERVE_PCT, c.PORTFOLIO_HEAT_CAP_PCT)\"; ls logs/events | tail -3; docker compose ps bot"
```

Expected: `off off 25.0 <cap>`, today's or the last weekday's events file, and the bot container running the v263 release image (or newer). Anything else means the release is not live, so stop.

- [ ] **Step 2: Write the scratch script** to `<scratchpad>/v263_early_session.py`:

```python
"""V263-22 scratch (never committed): one NY session's early-post numbers, read-only.

bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --date YYYY-MM-DD" < v263_early_session.py
"""
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.getcwd())
from scripts.reports import early_post_report as rep  # noqa: E402
from swingbot import config  # noqa: E402
from swingbot.core.infra.percentiles import percentile  # noqa: E402
from swingbot.core.scanning import early_shadow  # noqa: E402

NY = ZoneInfo("America/New_York")
DAY = sys.argv[sys.argv.index("--date") + 1]


def _jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _stat(values):
    vals = [v for v in values if v is not None]
    return {"n": len(vals), "p50": percentile(vals, 50), "p90": percentile(vals, 90)}


def _ny_day(ts):
    return datetime.fromisoformat(ts).astimezone(NY).date().isoformat()


events = _jsonl(os.path.join(config.EVENTS_DIR, f"events-{DAY}.jsonl"))
posted = [e for e in events if e.get("event") == "alert.posted"]
suppressed = [e for e in events if e.get("event") == "alert.suppressed"]
shadow = [r for r in _jsonl(early_shadow.SHADOW_PATH) if _ny_day(r["ts"]) == DAY]
early_scores = [r["score"] for row in shadow for r in row["posted_early"] if r["score"] is not None]
held_scores = [r["score"] for row in shadow for r in row["held"] if r["score"] is not None]
print(json.dumps({
    "date": DAY,
    "config": {"ALERT_EARLY_POST": config.ALERT_EARLY_POST,
               "HEAT_EARLY_RESERVE_PCT": config.HEAT_EARLY_RESERVE_PCT,
               "PORTFOLIO_HEAT_CAP_PCT": config.PORTFOLIO_HEAT_CAP_PCT,
               "MAX_ALERTS_PER_SCAN": getattr(config, "MAX_ALERTS_PER_SCAN", None)},
    "signal_to_post_s": _stat(e.get("signal_to_post_s") for e in posted),
    "scan_start_to_post_s": _stat(e.get("scan_start_to_post_s") for e in posted),
    "compare": rep.compare(shadow),
    "posted_early_scores": {"n": len(early_scores), "p50": percentile(early_scores, 50)},
    "held_scores": {"n": len(held_scores), "p50": percentile(held_scores, 50)},
    "suppressed": {"n": len(suppressed),
                   "weaker_posted_first": sum(1 for e in suppressed
                                              if e.get("by_score") is not None
                                              and e.get("score") is not None
                                              and e["by_score"] < e["score"])},
}, indent=2, default=str))
```

`weaker_posted_first` counts suppressions where the posted sibling scored lower than the one it blocked. That is the cost the spec's score pair exists to measure.

- [ ] **Step 3: Dry-run the script on the last weekday (read-only)**

Run it with `--date <last weekday, NY>`. Expected: valid JSON, `"ALERT_EARLY_POST": "off"`, `compare.scans == 0` (no early scan yet, so no shadow rows), and `signal_to_post_s.n` > 0 if the scheduled scan posted that day. A traceback means a name above is wrong. Fix the scratch script, never production.

- [ ] **Step 4: Ask the partner.** Use `AskUserQuestion`, one question with these options:
  - "Turn `ALERT_EARLY_POST` on for the `<date>` session (Recommended)"
  - "Pick another weekday"
  - "Not now"

  The session must be a full NYSE weekday. Skip a half day such as the day after Thanksgiving or Christmas Eve, and skip a day with a planned deploy. Any answer except the first ends the task for now, and nothing is recorded.

- [ ] **Step 5: Flip the switch through `mirror-prod`** before that day's first scheduled scan, at the latest the Berlin evening before. Invoke the `mirror-prod` skill first, then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_EARLY_POST on && docker compose kill -s HUP bot"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && sleep 5 && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST)\""
```

Expected: `on`. Set the `ALERT_EARLY_POST` row of the DEPLOY_HETZNER v263 table to `on` with the UTC time (from `date -u`), then commit on `main`:

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "ops(v263): ALERT_EARLY_POST=on on production for the <date> session"
```

- [ ] **Step 6: First-scan check (read-only)**, after the session's first scheduled scan:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && tail -1 logs/early_post_shadow.jsonl; docker compose logs --since 2h bot 2>&1 | grep -c 'early_post\|StoreWriteHalt\|early-post'"
```

Expected: one shadow row with the eight keys, plus a count of log lines. If any line names a `StoreWriteHalt`, a `scan.early_post.*` swallow or a traceback from the `early-post` thread, set the switch back to `off` now as in Step 9 and record it as a FAIL. The spec's error handling expects a per-ticker fallback, never a halt.

- [ ] **Step 7: Read the session** after 20:00 New York time (02:00 Berlin in December), when the tape is closed and the day's events file is complete:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --date <date>" < "<scratchpad>/v263_early_session.py"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --since <date>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 30h bot 2>&1 | grep -c 'scan.early_post'"
```

The report's `--since` has a lower bound only. Its pass lines are a cross-check, but the scratch script's `compare` (filtered to the NY day) is the number of record.

- [ ] **Step 8: Write the Results.** In the spec, replace `_Filled after each switch-on session._` with this subsection, every `<>` filled from Step 7:

```markdown
### Rollout step 2: `ALERT_EARLY_POST=on`, <date> (V263-22)

Switch on <UTC time> (mirror commit <sha>), NY session <date>, bot <version>.
Reserve <HEAT_EARLY_RESERVE_PCT> % of a <PORTFOLIO_HEAT_CAP_PCT> % heat cap; `MAX_ALERTS_PER_SCAN` <m>.

| Measure | Value | Target | Result |
|---|---|---|---|
| `signal_to_post_s` p50 / p90 (n) | <p50> s / <p90> s (<n>) | p50 ≤ 15 s (pass rule); p90 ≤ 30 s (goal) | <PASS/FAIL> |
| `scan_start_to_post_s` p50 / p90 (n) | <p50> s / <p90> s (<n>) | reported | — |
| Posted early, not in the shadow set | <early_not_in_shadow> of <alerts> (<pct> %) | ≤ 5 % | <PASS/FAIL> |
| Shadow alerts not posted (suppressed, held and dropped, or not built) | <shadow_not_posted> | reported | — |
| Heat at scan end: max / cap; scans over the cap | <max_heat_end_pct> % / <cap_pct> %; <heat_over_cap_scans> | never above the cap | <PASS/FAIL> |
| Early-posted plans: n, score p50 | <n>, <p50> | reported | — |
| Held plans: n, score p50 | <n>, <p50> | reported (judges the 25 % reserve) | — |
| Suppressed siblings: n; weaker sibling posted first | <n>; <k> | reported | — |
| Early-path log lines (`scan.early_post`) | <count> | 0 expected | — |

**Verdict: <PASS | FAIL>.** <One sentence naming the deciding numbers.>
```

  On FAIL, add one paragraph: which rule failed, by how much, what the shadow rows show as the cause, and the time and mirror commit of the switch back to `off`. Write one sentence on the reserve whatever the verdict: compare the held plans' score p50 with the early-posted plans'. Held plans scoring higher means the 25 % reserve kept room for stronger plans. The spec asks for this, and it is data for the partner, not a change.

- [ ] **Step 9: Act on the verdict.**
  - **PASS:** the switch stays `on`, and the DEPLOY_HETZNER row stays `on` with its date.
  - **FAIL:** invoke `mirror-prod` again, then run `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_EARLY_POST off && docker compose kill -s HUP bot"`. Read it back as in Step 5 (expect `off`), then set the DEPLOY_HETZNER row to `off` with the time and "V263-22 FAIL".
  - **No alerts:** append one line to the Results subsection, "<date>: no alerts, not judged; next session <date>", and repeat Steps 6-8 on the next weekday.

- [ ] **Step 10: Handoff and commit.** Append the next numbered item to the index's `## Handoff`:

```markdown
29. **V263-22 verdict (<date>): <PASS | FAIL>.** `ALERT_EARLY_POST` is <on | off> on production since <UTC time>. <The deciding numbers in one line.> V263-23 is next. V263-24 may start one release after <date>.
```

```bash
git add docs/superpowers/specs/2026-12-02-v263-alert-and-exit-latency-design.md docs/superpowers/plans/2026-12-03-v263-alert-and-exit-latency_0-index.md docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v263): rollout step 2 results, ALERT_EARLY_POST verdict <PASS|FAIL>"
```

### Task V263-23: Rollout step 3: `STREAM_MONITOR=on` session, report, quiet-hours limit

**Model:** opus — a production switch, measures computed from raw events with outage arithmetic, and a written known limit the partner decided.

**Needs:** V263-22's verdict recorded (index Handoff item 29). The spec's Rollout runs step 2 before step 3, whatever step 2's verdict, so each session changes one switch. This task changes no code and runs on `main`.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-v263-alert-and-exit-latency-design.md` (`## Results`: a subsection below V263-22's)
- Modify: `docs/superpowers/plans/2026-12-03-v263-alert-and-exit-latency_0-index.md` (`## Handoff`: item 30)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the `STREAM_MONITOR` row: the `mirror-prod` record, not in the ledger row)
- Scratch, never committed: `<scratchpad>/v263_stream_session.py`

**Interfaces:**
- Consumes: the `stream.down(reason, symbols)` and `stream.up(down_s, symbols)` events (V263-16; planned-close reasons `disabled`, `no_credentials`, `session_closed`, `stopped`). Also `exit.detected(ticker, kind, touch_to_detect_s, source)` (V263-2, V263-18, V263-19), `stream_levels.streamable(ticker)` (V263-17), `percentile` and `config.EVENTS_DIR` (v261), and `config.INTRADAY_RTH_ONLY`, `config.QUIET_HOURS_START_BERLIN`, `config.QUIET_HOURS_END_BERLIN` (`swingbot/config.py` l.764-782).
- Produces: the Part B numbers and the quiet-hours known limit in the spec's Results, plus the partner's keep-or-off decision in the Handoff.

**What is measured (spec § Goals and measurement).**
- **`touch_to_detect_s`** on `exit.detected` with `source == "stream"`: n, p50 and p90. The target is p90 ≤ **10 s**.
- **Stream uptime in session.** The window is 04:00–20:00 ET (57 600 s). Downtime is the time from the window's start to the first `stream.up`, plus every outage. An outage opens at a `stream.down` whose reason is anything but `session_closed` or `disabled` (a failure, or `stopped` and `no_credentials`, which are real gaps mid-session). It closes at the next `stream.up`, or at the window's end. A `session_closed` or `disabled` down ends the measured time. The target is ≥ **99 %**.
- **Poll share on stream-covered symbols.** Exits of streamable tickers that fall inside a connected interval, `source == "poll"` over all of them. There is no target (IEX coverage). This is a proxy: the 30-symbol cap may leave a streamable ticker unsubscribed, so it can only overstate the poll share.
- **Quiet-hours gap.** The production quiet-hours settings, the ET window they give on the session date, and exits by source between quiet-hours start and 20:00 ET. Plan exits there should come to none from the stream.

The spec sets no automatic pass or fail for step 3. The numbers are set against the targets, and the partner decides whether the switch stays on (Step 7).

- [ ] **Step 1: Write the scratch script** to `<scratchpad>/v263_stream_session.py`:

```python
"""V263-23 scratch (never committed): one NY session's stream numbers, read-only.

bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --date YYYY-MM-DD" < v263_stream_session.py
"""
import json
import os
import sys
from datetime import date, datetime, time as dtime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.getcwd())
from swingbot import config  # noqa: E402
from swingbot.core.infra.percentiles import percentile  # noqa: E402
from swingbot.core.planning.stream_levels import streamable  # noqa: E402

NY = ZoneInfo("America/New_York")
DAY = sys.argv[sys.argv.index("--date") + 1]
D = date.fromisoformat(DAY)
OPEN = datetime.combine(D, dtime(4, 0), NY).timestamp()
CLOSE = datetime.combine(D, dtime(20, 0), NY).timestamp()
ENDS_MEASURE = {"session_closed", "disabled"}


def _ts(e):
    return min(max(datetime.fromisoformat(e["ts"]).timestamp(), OPEN), CLOSE)


def _events():
    path = os.path.join(config.EVENTS_DIR, f"events-{DAY}.jsonl")
    with open(path, encoding="utf-8") as fh:
        return sorted((json.loads(line) for line in fh if line.strip()), key=_ts)


def _walk(stream):
    """(downtime seconds, connected intervals, outages over 300 s, failure downs)."""
    down, since, up_at, intervals, long_outages, failures = 0.0, OPEN, None, [], 0, 0
    for e in stream:
        t = _ts(e)
        if e["event"] == "stream.up":
            if since is not None:
                down += t - since
                long_outages += (t - since) > 300
            since, up_at = None, t
            continue
        if up_at is not None:
            intervals.append((up_at, t))
            up_at = None
        if e.get("reason") in ENDS_MEASURE:
            down, since = down + ((t - since) if since is not None else 0.0), None
        elif since is None:
            since, failures = t, failures + (e.get("reason") not in ("stopped", "no_credentials"))
    if since is not None:
        down += CLOSE - since
    if up_at is not None:
        intervals.append((up_at, CLOSE))
    return down, intervals, long_outages, failures


events = _events()
down, intervals, long_outages, failures = _walk(
    [e for e in events if e.get("event") in ("stream.up", "stream.down")])
exits = [e for e in events if e.get("event") == "exit.detected"]
covered = [e for e in exits if streamable(e["ticker"])
           and any(a <= datetime.fromisoformat(e["ts"]).timestamp() < b for a, b in intervals)]
ttd = [e["touch_to_detect_s"] for e in exits
       if e.get("source") == "stream" and e.get("touch_to_detect_s") is not None]
late = [e for e in exits if datetime.fromisoformat(e["ts"]).astimezone(NY).hour >= 17]
print(json.dumps({
    "date": DAY,
    "config": {k: getattr(config, k, None) for k in (
        "STREAM_MONITOR", "INTRADAY_RTH_ONLY", "QUIET_HOURS_START_BERLIN",
        "QUIET_HOURS_END_BERLIN")},
    "touch_to_detect_s": {"n": len(ttd), "p50": percentile(ttd, 50), "p90": percentile(ttd, 90)},
    "uptime_pct": round(100 * (1 - down / (CLOSE - OPEN)), 3),
    "downtime_s": round(down, 1),
    "failure_outages": failures,
    "outages_over_300s": int(long_outages),
    "exits": {"all": len(exits), "covered": len(covered),
              "covered_poll": sum(e.get("source") == "poll" for e in covered),
              "covered_stream": sum(e.get("source") == "stream" for e in covered)},
    "exits_17_to_20_et_by_source": {s: sum(e.get("source") == s for e in late)
                                     for s in ("poll", "stream")},
}, indent=2, default=str))
```

`exits_17_to_20_et_by_source` counts exits from 17:00 ET to the file's end. With the default quiet hours, the stream count there is expected to be 0 (index Handoff 1). If the production quiet hours are not the defaults, read the window from `config` and say so in the Results.

- [ ] **Step 2: Dry-run the script on V263-22's session date (read-only).** Expected: valid JSON, `"STREAM_MONITOR": "off"`, `uptime_pct` = `0.0` (no `stream.up` at all, so the whole window counts as down) and `touch_to_detect_s.n` = 0. That proves the outage walk counts a socket that never connected. A traceback means a name is wrong. Fix the scratch script.

- [ ] **Step 3: Ask the partner.** Use `AskUserQuestion`, one question with these options:
  - "Turn `STREAM_MONITOR` on for the `<date>` session (Recommended)"
  - "Pick another weekday"
  - "Not now"

  The session is a full NYSE weekday after V263-22's session, with no deploy planned for it. If V263-22 passed, `ALERT_EARLY_POST` stays as it is. If it failed, `ALERT_EARLY_POST` is already `off`.

- [ ] **Step 4: Flip the switch through `mirror-prod`** before 04:00 ET on that day (10:00 Berlin in December; the Berlin evening before is simplest). Invoke the `mirror-prod` skill first, then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py STREAM_MONITOR on && docker compose kill -s HUP bot"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && sleep 5 && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.STREAM_MONITOR, c.PROCESS_ROLE)\""
```

Expected: `on bot`. Set the `STREAM_MONITOR` row of the DEPLOY_HETZNER v263 table to `on` with the UTC time, then commit on `main`:

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "ops(v263): STREAM_MONITOR=on on production for the <date> session"
```

- [ ] **Step 5: In-session check (read-only)**, about an hour after 09:30 ET:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -h '\"stream\.' logs/events/events-<date>.jsonl | tail -5; docker compose logs --since 2h bot 2>&1 | grep -ci 'stream'"
```

Expected: a `stream.up` with `symbols` > 0 if any position or pending entry is open. A storm of `stream.down` lines (a reconnect every few seconds) or a traceback from the `stream-watch` thread means the switch goes back to `off` now (Step 7, the off branch). Record that as the session's outcome. The spec's error handling says stream errors never touch trade state, so the poll covers everything while the switch is being turned off.

- [ ] **Step 6: Read the session** after 20:00 ET (02:00 Berlin in December):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --date <date>" < "<scratchpad>/v263_stream_session.py"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --date <date> --json"
```

`events_report`'s `latency.touch_to_detect_s` includes every non-null value. It should equal the script's figure, because poll exits carry `null`. A difference means a poll exit carried a value, which is a V263-18 bug. Record it.

- [ ] **Step 7: Results, the known limit, and the partner's decision.** Append below V263-22's subsection in the spec:

```markdown
### Rollout step 3: `STREAM_MONITOR=on`, <date> (V263-23)

Switch on <UTC time> (mirror commit <sha>), NY session <date>, bot <version>. `ALERT_EARLY_POST` was <on | off>.

| Measure | Value | Target |
|---|---|---|
| `touch_to_detect_s`, stream exits: p50 / p90 (n) | <p50> s / <p90> s (<n>) | p90 ≤ 10 s |
| Stream uptime, 04:00–20:00 ET | <uptime_pct> % (<downtime_s> s down; <failure_outages> failure outages, <outages_over_300s> over 5 min) | ≥ 99 % |
| `source=poll` share, streamable tickers while connected | <covered_poll> of <covered> (<pct> %) | reported, no target (IEX coverage; a proxy that can only overstate it) |
| Exits 17:00–20:00 ET by source | poll <a>, stream <b> | stream 0 under default quiet hours |

**Known limit: quiet hours.** Production runs `INTRADAY_RTH_ONLY=<v>` with
quiet hours <start>–<end> Berlin, which is <start_et>–<end_et> ET on <date>.
The stream stays connected 04:00–20:00 ET, but a woken plan check obeys quiet
hours exactly like the 60 s poll (partner, 2026-12-03). A touch between
<start_et> and 20:00 ET therefore wakes nothing: plan-linked trades and
pending entries are acted on after quiet hours end, which is the
pre-v263 behaviour. Pinned by `tests/commands/test_stream_monitor.py::test_quiet_hours_woken_pass_closes_nothing`.

**Decision (partner, <date>):** <kept on | turned off>. <One sentence on the numbers against the targets.>
```

  If `touch_to_detect_s.n` is 0 (no exit touched that day), write "not measured (n = 0)" in that row and offer the partner a further session in the question below.

  Then ask the partner with `AskUserQuestion`, one question. If both targets are met, offer "Keep `STREAM_MONITOR` on (Recommended)", then "Turn it off". If either is missed, offer "Turn it off and open a follow-up (Recommended)", then "Keep it on". With n = 0, offer "Keep it on for one more session (Recommended)", then "Turn it off". Put the measured numbers in the option descriptions. On "off", invoke `mirror-prod`, run `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py STREAM_MONITOR off && docker compose kill -s HUP bot"`, read it back (expect `off`), and set the DEPLOY_HETZNER row to `off` with the time and the reason.

- [ ] **Step 8: Handoff and commit.** Append to the index's `## Handoff`:

```markdown
30. **V263-23 (<date>): `STREAM_MONITOR` <kept on | turned off> by the partner.** touch_to_detect_s p90 <x> s (n <n>), uptime <u> %, poll share <p> %. Quiet-hours gap recorded in the spec's Results as a known limit.
```

```bash
git add docs/superpowers/specs/2026-12-02-v263-alert-and-exit-latency-design.md docs/superpowers/plans/2026-12-03-v263-alert-and-exit-latency_0-index.md docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v263): rollout step 3 results, STREAM_MONITOR session and the quiet-hours limit"
```

### Task V263-24: Remove the shadow dry run and its file (one release after the verdict)

**Model:** sonnet — deleting a measured-out module and its two hooks against fixed names, with absence tests and a complexity check.

**Needs:** V263-22's verdict recorded (index Handoff item 29), and at least one release deployed after the verdict commit while the shadow was still in it. Check with `git log --oneline <verdict commit>..main -- VERSION.json`, which must list at least one bump. Run the code steps in the plan's worktree (or a new one per `document-lifecycle.md`), not on `main`. The spec makes this the spec's final task: "removed one release after the switch is judged". That holds for a `FAIL` verdict too. A later retry of early posting restores the shadow by reverting this task's commit.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py`. Remove `early_shadow` from the `from . import (...)` list. Delete `_shadow_open_at_start`, `_shadow_row` and `_write_shadow`. Delete the two lines in `_sync_run_scan`: `open_at_start = _shadow_open_at_start(ectx, ap)` and `_write_shadow(ectx, ap, open_at_start)`.
- Delete: `swingbot/core/scanning/early_shadow.py`, `tests/scanning/test_early_shadow.py`
- Delete: `scripts/reports/early_post_report.py`, `tests/scanning/test_early_post_report.py`. The report's only input is the shadow file, so with the file gone it has nothing to read. The ledger's "M or D" resolves to D. The numbers it produced are kept in the spec's Results.
- Modify: `tests/scanning/test_early_post_scan.py`. The `early` fixture drops its `early_shadow` redirect, and the file gains the two absence tests below. This file is not in the ledger row, but it imports `early_shadow` (V263-13 Step 1), so leaving it untouched breaks collection.
- Modify: `docs/deploy/DEPLOY_HETZNER.md`. The v263 section's shadow bullet goes, because V263-21 kept the shadow named only there. This file is not in the ledger row either.
- Modify, only if found: whatever registers the swallow tag `scan.early_post.shadow` outside `scan_run.py` (V263-13 Step 6 may have added it to the swallow ratchet).

**Interfaces:**
- Consumes: V263-13's names `early_shadow`, `SHADOW_PATH`, `_shadow_open_at_start`, `_shadow_row`, `_write_shadow` (all deleted here), and V263-11's `early`/`outbox` fixtures and the `_run(wake, progress=None)` helper in `tests/scanning/test_early_post_scan.py`.
- Produces: nothing. After this task, `git grep -n "early_shadow\|early_post_shadow\|early_post_report"` outside `docs/superpowers/` returns nothing.

- [ ] **Step 1: Write the failing absence tests.** Append to `tests/scanning/test_early_post_scan.py`. Add `import importlib.util` and `import inspect` at the top if missing, plus `import swingbot.config as config` if the module has no `config` name yet:

```python
def test_an_early_scan_writes_no_shadow_file(early, outbox, monkeypatch, tmp_path):
    """V263-24: the shadow end-of-scan set is gone; an early scan still posts."""
    monkeypatch.setattr(config, "LOG_DIR", str(tmp_path / "logs"))
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(progress.early_alerts) == 1
    assert not (tmp_path / "logs" / "early_post_shadow.jsonl").exists()


def test_the_shadow_dry_run_is_gone():
    assert importlib.util.find_spec("swingbot.core.scanning.early_shadow") is None
    source = inspect.getsource(scan_run)
    for name in ("early_shadow", "_write_shadow", "_shadow_row", "_shadow_open_at_start"):
        assert name not in source, name
```

`tmp_path` is shared by the test and the `early` fixture. Before the removal, the fixture's redirect writes the shadow row to exactly `tmp_path / "logs" / "early_post_shadow.jsonl"`, so the first test is red for the right reason.

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first if this session has not (the `early` fixture is DB-backed). Then:
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py`
Expected: exactly these 2 FAIL. `test_an_early_scan_writes_no_shadow_file` fails on the `exists()` assertion. `test_the_shadow_dry_run_is_gone` fails on `find_spec(...) is None`. The rest of the file passes.

- [ ] **Step 3: Remove the shadow.**
  - `git rm swingbot/core/scanning/early_shadow.py tests/scanning/test_early_shadow.py scripts/reports/early_post_report.py tests/scanning/test_early_post_report.py`
  - In `scan_run.py`, make the edits listed under Files. Leave `heat_mod` and the `datetime` imports alone: `heat_mod` was imported before v263 (`scan_run.py` l.20 today), and `datetime` has other users. Check with `git grep -n "heat_mod\.\|datetime\.now" -- swingbot/core/scanning/scan_run.py`. If the swallow ratchet counts `swallowed(` sites per module, its expected count for `scan_run.py` drops by one.
  - In the `early` fixture of `tests/scanning/test_early_post_scan.py`, delete the line `monkeypatch.setattr(early_shadow, "SHADOW_PATH", ...)` and remove `early_shadow` from the `from swingbot.core.scanning import ...` line. If nothing else in the fixture uses `tmp_path`, remove that parameter as well.
  - Run `git grep -n "scan.early_post.shadow"`. Delete any registration it finds, so that no tag points at a deleted handler.
  - In `docs/deploy/DEPLOY_HETZNER.md` § v263 early alerts and stream monitor rollout, replace the whole bullet that starts `- Early posting against the shadow end-of-scan set` with:

```markdown
- Early posting: the `ALERT_EARLY_POST` verdict and its numbers are in the
  v263 spec's `## Results`. The shadow end-of-scan set, its JSONL file and its
  report were removed by V263-24.
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py tests/scanning/test_early_post_scenarios.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_gap_sizing_cap_invariants.py tests/infra/test_swallowed_ratchet.py`
Expected: PASS, `0 failed`, `0 xfailed`. `test_gap_sizing_cap_invariants.py` still counts exactly two `heat_check`/`cluster_check` call sites, because V263-13 added none.

- [ ] **Step 5: Nothing is left behind**

Run: `git grep -n "early_shadow\|early_post_shadow\|early_post_report\|_write_shadow\|_shadow_row\|_shadow_open_at_start" -- . ":!docs/superpowers"`
Expected: no output.

Run: `python -m py_compile swingbot/core/scanning/scan_run.py`
Expected: exit 0.

- [ ] **Step 6: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0. `_sync_run_scan` loses two plain calls, so its number stays the same. If the gate reports any function below its baseline, run `python scripts/dev/complexity_gate.py --update`, which only lowers it, and stage `scripts/dev/complexity_baseline.json`.

- [ ] **Step 7: Commit**

```bash
git add -A swingbot/core/scanning/scan_run.py swingbot/core/scanning/early_shadow.py scripts/reports/early_post_report.py tests/scanning/test_early_shadow.py tests/scanning/test_early_post_report.py tests/scanning/test_early_post_scan.py docs/deploy/DEPLOY_HETZNER.md
git commit -m "refactor(v263): remove the early-post shadow dry run, its file and its report"
```

  If Step 3 or Step 6 touched the swallow-ratchet file or `scripts/dev/complexity_baseline.json`, add them to the same commit.

- [ ] **Step 8: The file on the VM (controller, after this release is deployed).** The running code no longer writes `logs/early_post_shadow.jsonl`, but the file is still on the VM. Its numbers are already in the spec's Results. Ask the partner with `AskUserQuestion`, one question: "Delete `logs/early_post_shadow.jsonl` on production (Recommended)" (the spec says the file is removed, and Results keeps its numbers) or "Keep it". On delete, invoke `mirror-prod`, then run:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && wc -l logs/early_post_shadow.jsonl && rm logs/early_post_shadow.jsonl && ls logs/early_post_shadow.jsonl 2>&1 | tail -1"
```

  Expected: a line count, then `No such file or directory`. The mirror record is one sentence appended to the DEPLOY_HETZNER bullet from Step 3: "Production file deleted <UTC date>." Commit it on `main` with `docs(v263): early-post shadow file deleted on production`.

