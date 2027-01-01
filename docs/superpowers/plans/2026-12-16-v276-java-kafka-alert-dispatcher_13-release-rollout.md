# v276 — Java 25 + Kafka alert dispatcher, part 13: release and rollout

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this part task-by-task, in the session that operates production. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-47..V276-51 release the code with the compose profile off, then switch it on in the spec's four steps (§ Rollout, § Capacity gate). They are operational: each step gives a command, its expected output, the pass bar, what to record and the rollback. They run on `main`, strictly in order, and no task starts before the previous task's verdict is committed.

Rules for every task in this part:
- **Production is `167.233.26.185`, reached only through `scripts/ops/ssh-hetzner.sh`.** Run the `mirror-prod` skill before the first changing command of each task. Reads need no asking. A change is done when its row in the `docs/deploy/DEPLOY_HETZNER.md` § v276 switch table and the spec's `## Results` are committed.
- **Scripts go over stdin:** `bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'`. The wrapper expands `$(...)` and `$VAR` in a quoted command on this machine. Inside such a script every `docker compose exec` takes `</dev/null` or its own redirect, or it swallows the rest of the script (checked 2026-12-17).
- **`.env` is changed only with `scripts/ops/env_set.py`** (same inode, bind mount). Never `sed -i`. Never print a secret or a token; test only for emptiness.
- **The bot polls `.env` every 30 s**, besides the SIGHUP. So a key another key depends on is always written first: the secret before the profile, `PLAN_EVENTS_SINCE` before `PLAN_EVENTS_PUBLISH`, the shadow keys before `ALERT_DELIVERY`.
- **Session times are UTC under US winter time:** 14:30–21:00. From 2027-03-14 subtract one hour from every UTC time in this part (13:30–20:00, `--until 20:00`). Never use an early-close day (2026-12-24) for a capacity pass: it cannot reach 360 samples.
- **No deploy during a capacity pass.** A deploy recreates the containers and resets their restart counts. Do not push to `main` on a pass day before the session ends, and check the last line of the VM's `backups/deploys.jsonl`.
- **A capacity miss goes to the partner with both passes' numbers. Never propose a bigger server or anything billed.**
- **Exit 3 (INCOMPLETE) of `capacity_gate.py` means the pass was too short.** Repeat the pass on the next full session and leave the rollout step where it is. Only exit 1 rolls back.
- **Commits** use `git -c user.email=caominhgiahuy@gmail.com commit`. No task runs the full suite.

**Resuming in a later session.** The rollout spans weeks. The `### Rollout log` table in the spec's `## Results` (created by V276-48) is the state: the last row says which step runs, since when, the earliest time its verdict may be read, and the plan step to resume at. Read it first. Then confirm the live mode, because `.env` is the truth:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
cd /opt/swing-bot
for k in COMPOSE_PROFILES PLAN_EVENTS_PUBLISH PLAN_EVENTS_SINCE ALERT_DELIVERY; do echo "$k=$(python3 scripts/ops/env_set.py --get $k)"; done
docker compose ps --format '{{.Service}} {{.Status}}'
tail -n 1 backups/deploys.jsonl
EOF
```

# Phase 13 — Release and rollout

### Task V276-47: Release: bump per `Bump:`, deploy with the profile off

**Model:** haiku — a version bump by the documented recipe, one push, and six read-only checks with fixed expected output.

**Files:**
- Modify: `VERSION.json` (the line and level named by the spec's `**Bump:**`, from whatever it says at execution)
- Regenerate: `swingbot/admin/version_history.json` (`python scripts/dev/build_version_matrix.py`)

**Interfaces:**
- Consumes: V276-40's CI job `alert-dispatcher` (image tag `ad-<12 hex>`) and V276-41's `deploy.sh`, which with the profile off pulls the dispatcher image best-effort, pins `ALERT_DISPATCHER_IMAGE` in `.env` and starts nothing new.
- Produces: the released bot on production with `ALERT_DELIVERY=python`, no `kafka` or `alert-dispatcher` container, and the dispatcher image already on the VM. V276-48 starts from this state.

**Timing:** push outside 14:00–21:00 UTC on a trading day. The release leaves the `db` service as it was: `oom_score_adj: -500` moved to rollout step 1a (`DEPLOY_HETZNER.md`).

- [ ] **Step 1: Confirm every code task is merged**

```bash
git fetch origin && git status -sb | head -1
ls contracts services/alert-dispatcher/Dockerfile scripts/ops/kafka_init_topics.sh scripts/ops/lib_dispatcher.sh scripts/ops/drain_alert_handoffs.py scripts/ops/capacity_sample.py scripts/reports/capacity_gate.py scripts/reports/plan_events_check.py scripts/reports/alert_dispatcher_parity.py
grep -n "### v276 alert dispatcher rollout" docs/deploy/DEPLOY_HETZNER.md
```

Expected: branch `main`, not behind `origin/main`; every path listed; one heading match. A missing path means an unmerged task: stop, and merge the plan's worktree branch through the `worktree-lifecycle` skill first.

- [ ] **Step 2: Bump `VERSION.json`, its own commit**

Resolve the version now, from disk. Never copy a number from this plan or the spec header.

```bash
python - <<'EOF'
import datetime, json, pathlib, re
spec = pathlib.Path("docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md")
line, level = re.search(r"\*\*Bump:\*\* (bot|ui) (major|minor|patch)", spec.read_text(encoding="utf-8")).groups()
p = pathlib.Path("VERSION.json")
v = json.loads(p.read_text(encoding="utf-8"))
major, minor, patch = (int(x) for x in v[line].split("."))
v[line] = {"major": f"{major + 1}.0.0", "minor": f"{major}.{minor + 1}.0",
           "patch": f"{major}.{minor}.{patch + 1}"}[level]
v[f"{line}_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
p.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8", newline="\n")
print(line, v[line])
EOF
git diff --stat -- VERSION.json
V=$(python -c "import json; print(json.load(open('VERSION.json'))['bot'])")
git add VERSION.json
git -c user.email=caominhgiahuy@gmail.com commit -m "release(bot): $V -- Java 25 + Kafka alert dispatcher behind ALERT_DELIVERY, off by default (v276)"
```

Expected: `bot <new version>`, and 2 changed lines (`bot`, `bot_updated`).

- [ ] **Step 3: Regenerate the version history, the next commit**

```bash
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
git grep -n '"uncommitted"' -- swingbot/admin/version_history.json
V=$(python -c "import json; print(json.load(open('VERSION.json'))['bot'])")
git add swingbot/admin/version_history.json
git -c user.email=caominhgiahuy@gmail.com commit -m "chore(bot): $V -- Java 25 + Kafka alert dispatcher behind ALERT_DELIVERY, off by default (v276)"
```

Expected: `0 failed`, and the `git grep` prints nothing.

- [ ] **Step 4: Push and watch the pipeline to green**

```bash
git push origin main
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <databaseId> --exit-status      # run_in_background
```

Expected: exit 0, with the jobs `alert-dispatcher` and `deploy` green. A red test: read `gh run view <id> --log-failed`, fix it, run that file alone with `testrun.py file`, commit and push again. A red **deploy** job touches production: stop and tell the partner (`working-conventions.md` § Pipeline watch).

- [ ] **Step 5: Check production (read-only)**

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
cd /opt/swing-bot
echo "deployed $(tail -n 1 backups/deploys.jsonl | cut -c1-110)"
docker compose ps --format '{{.Service}} {{.Status}}'
echo "profiles $(python3 scripts/ops/env_set.py --get COMPOSE_PROFILES)"
docker inspect --format 'db oom_score_adj {{.HostConfig.OomScoreAdj}}' swing-db
IMG=$(python3 scripts/ops/env_set.py --get ALERT_DISPATCHER_IMAGE)
echo "dispatcher image $IMG"
docker image inspect --format 'present {{.Id}}' "$IMG"
docker compose exec -T bot python -c 'from swingbot import config; print(config.ALERT_DELIVERY, config.PLAN_EVENTS_PUBLISH)' </dev/null
EOF
git rev-parse HEAD
```

| Check | Expected |
|---|---|
| `deployed` line | its `git_sha` equals the local `git rev-parse HEAD` |
| services | `bot`, `admin`, `refresher`, `db` healthy, `cloudflared` up; **no** `kafka`, `kafka-init` or `alert-dispatcher` |
| profiles | no `dispatcher` |
| `db oom_score_adj` | `0` (step 1a sets `-500`) |
| dispatcher image | a tag `…:ad-<12 hex>`, then `present sha256:…` |
| last line | `python off` |

If the image is not present, the deploy log has `WARNING: could not pull …` (the profile is off, so the deploy went on). Usually the VM's GHCR login cannot read the new package. Fix that before V276-49 as `DEPLOY_HETZNER.md` § Troubleshooting describes, then run `docker pull` on the tag above. The token is the partner's to create: ask, never print it.

**On a fail of the release itself** (bot unhealthy, alerts not posting): run the `prod-incident` skill, and give the partner the choice of `scripts/ops/rollback_code.sh` (`DEPLOY_HETZNER.md` § Rolling back). Nothing from v276 is active, so no hand-off needs draining, and the script's own drain returns at once.

Nothing is recorded in the spec yet: V276-48 creates `## Results` and its first row names this release.

### Task V276-48: Rollout 0: capacity pass A, admin memory check, swap file

**Model:** sonnet — a long read-only measurement plus one host change on production, with a preflight that decides whether the sampler can be trusted.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md` (a new `## Results` section directly above `## Panel review`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ v276 alert dispatcher rollout, Step 0 item 3: the date the swap file went on)

**Interfaces:**
- Consumes: V276-44 `scripts/ops/capacity_sample.py --pass A|B|C|D --out <jsonl> [--until HH:MM] [--ssh <path>] [--once]` (one line a minute, resumes into the same file); V276-44b `capacity_gate.load(path)`, `capacity_gate.summary(lines)`, `MIN_SAMPLES` 360 and `MIN_SCANS` 10.
- Produces: `logs/v276-capacity-A-<date>.jsonl` on this machine (gitignored; keep it until `/close-out`), the baseline of passes B, C and D; the swap file; the `### Rollout log` and `### Capacity` tables that V276-49..V276-51 fill.

- [ ] **Step 1: Preflight the sampler**

```bash
rm -f logs/v276-capacity-preflight.jsonl
python scripts/ops/capacity_sample.py --pass A --once --out logs/v276-capacity-preflight.jsonl
python - <<'EOF'
import json
s = json.loads(open("logs/v276-capacity-preflight.jsonl", encoding="utf-8").readline())
assert "error" not in s, s["error"]
need = {"swing-bot", "swing-bot-admin", "swing-refresher", "swing-db"}
assert need <= set(s["containers"]) and need <= set(s["restarts"]), (s["containers"], s["restarts"])
assert s["scans"], "no scan rows"
print("preflight ok", s["mem_available_mb"], "MB available,", sorted(s["restarts"]))
EOF
```

Expected: `preflight ok <n> MB available, [...]`. An `error` line or an empty `restarts` makes every pass worthless (no restart would ever be seen). V276-44 sends the command over stdin through Git's bash for this reason (its Decisions). On a fault, fix `_ssh_runner` there with its test, commit it as its own `fix(v276)`, and repeat this step.

- [ ] **Step 2: Confirm the admin memory fix is live (before pass A: it changes the baseline)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin printenv MALLOC_ARENA_MAX"
```

Expected: `2` (it was, on 2026-12-17). Anything else: stop. That fix ships as its own change through `mirror-prod` first (spec § Capacity gate, item 2).

- [ ] **Step 3: Pass A over one full NY session**

Pick a full session with no deploy planned. Start at 14:25 UTC, in the background. This machine must stay awake until 21:00 UTC:

```bash
D=$(date -u +%F)
python scripts/ops/capacity_sample.py --pass A --out logs/v276-capacity-A-$D.jsonl --until 21:00
```

If the process dies, run the same command again: it resumes into the same file, and only the minutes in between are lost. After 21:00 UTC:

```bash
python - logs/v276-capacity-A-$D.jsonl <<'EOF'
import json, sys
sys.path.insert(0, "scripts/reports")
import capacity_gate as gate
s = gate.summary(gate.load(sys.argv[1]))
print(json.dumps(s, indent=1))
ok = s["samples"] >= gate.MIN_SAMPLES and s["scans"] >= gate.MIN_SCANS
print("pass A:", "USABLE" if ok else "TOO SHORT -- repeat it on the next full session")
EOF
bash scripts/ops/ssh-hetzner.sh "tail -n 1 /opt/swing-bot/backups/deploys.jsonl"
```

Expected: `pass A: USABLE` (≥ 360 samples, ≥ 10 scans), and the last deploy is older than 14:25 UTC. Pass A has no pass/fail bar of its own: it is the baseline. Still, `restarted` or `oom_killed` not being empty with today's services only is an existing fault: tell the partner before going on.

- [ ] **Step 4: Add the swap file (production change, after 21:00 UTC)**

Run the `mirror-prod` skill. The change: `/swapfile` (2 GB), one `/etc/fstab` line, and `/etc/sysctl.d/99-swappiness.conf`. On 2026-12-17 the VM had no swap, swappiness 60 and 18 GB free.

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
free_gb=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
[ "$free_gb" -ge 6 ] || { echo "only ${free_gb} GB free, nothing done"; exit 1; }
if swapon --show=NAME --noheadings | grep -x /swapfile >/dev/null; then
  echo "already on"
else
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
fi
grep '^/swapfile ' /etc/fstab >/dev/null || echo '/swapfile none swap sw 0 0' >> /etc/fstab
echo 'vm.swappiness=10' > /etc/sysctl.d/99-swappiness.conf
sysctl -p /etc/sysctl.d/99-swappiness.conf
findmnt --verify | tail -1
swapon --show
grep swapfile /etc/fstab
EOF
```

Expected: `vm.swappiness = 10`; `findmnt --verify` reports `0 errors`; `swapon --show` lists `/swapfile file 2G`; exactly one fstab line. A bad fstab line can stop the next boot, so an error there is fixed before this session ends.

**Rollback of the swap file** (only if the partner asks, or a step above failed half-way):

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -eu
swapoff /swapfile || true
grep -v '^/swapfile ' /etc/fstab > /root/fstab.new && cat /root/fstab.new > /etc/fstab && rm /root/fstab.new
rm -f /swapfile /etc/sysctl.d/99-swappiness.conf
sysctl -w vm.swappiness=60
EOF
```

- [ ] **Step 5: Create `## Results` in the spec**

Insert directly above the first `## Panel review` heading, with the measured values in place of every `<…>`:

```markdown
## Results

### Rollout log

| Step | Started (UTC) | First session | Earliest verdict (UTC) | Verdict | Resume at |
|---|---|---|---|---|---|
| Release | <push time>, bot <version> | — | — | live, profile off | V276-48 |
| 0: pass A, admin, swap | <date> | <date> | — | DONE: `MALLOC_ARENA_MAX=2`, swap on <date> | V276-49 Step 1 |

### Capacity

Bars: min `MemAvailable` ≥ 300 MB, swap ≤ 200 MB, `si` mean < 50 pages/s, scan p95 ≤ pass A × 1.10, no restart, no OOM kill.

| Pass (session) | Samples | Min available MB | Max swap MB | `si` mean | Scan p95 s (bar) | Restarted / OOM | Verdict |
|---|---|---|---|---|---|---|---|
| A (<date>) | <n> | <n> | <n> | <n> | <n> (—) | none / none | baseline |
```

In `docs/deploy/DEPLOY_HETZNER.md`, § v276 alert dispatcher rollout, replace `Record the date here.` in Step 0 item 3 with `On since <date>.`

- [ ] **Step 6: Commit**

```bash
git add docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v276): rollout step 0 -- capacity pass A, admin memory check, 2 GB swap on production"
git push origin main
```

### Task V276-49: Rollout 1: profile on, `python` + publish on, pass B, event-stream check

**Model:** sonnet — a production switch in a fixed order with a secret, then two tool verdicts and a drained rollback path.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md` (`## Results`: rollout log, capacity row B, event-stream entry)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ v276 switch table: the `COMPOSE_PROFILES`, `ALERT_SIGNING_SECRET` and `PLAN_EVENTS_*` rows)

**Interfaces:**
- Consumes: V276-39 (services `kafka`, `kafka-init`, `alert-dispatcher`; containers `swing-kafka`, `swing-kafka-init`, `swing-alert-dispatcher`), V276-39b (`kafka-init: 6 topics ready on kafka:9092`), V276-41 (`deploy.sh` exits 1 before stopping anything when the profile is on and the image or the secret is missing), V276-42 (`lib_dispatcher.sh`: `dispatcher_drain <script>` → 0 drained / 3 not, `dispatcher_stop`), V276-44 and V276-44b (`capacity_gate.py --baseline --candidate [--json]`: 0 PASS, 1 FAIL, 3 INCOMPLETE), V276-45b (`plan_events_check.py [--since] [--until] [--json]`: 0 PASS, 1 FAIL, 2 usage); V276-48's `logs/v276-capacity-A-<date>.jsonl`.
- Produces: the running dispatcher stack with `ALERT_DELIVERY=python`, and a committed PASS of pass B and of the event-stream check. V276-50 needs both.

- [ ] **Step 1: Switch the stack on (production change)**

Run the `mirror-prod` skill. Do this after 21:05 UTC, or at the latest by 13:30 UTC on the pass-B day. The secret and the profile change in one script: with the profile on and no secret the dispatcher's health is DOWN, and the next deploy would refuse to run. The secret is generated on the VM, is never an argument of a process, and is never printed.

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
cd /opt/swing-bot
docker image inspect "$(python3 scripts/ops/env_set.py --get ALERT_DISPATCHER_IMAGE)" >/dev/null
docker compose pull kafka </dev/null
python3 - <<'PY'
import secrets, sys
sys.path.insert(0, "scripts/ops")
import env_set
text = open(".env", encoding="utf-8", newline="").read()
if env_set.get_value(text, "ALERT_SIGNING_SECRET"):
    print("ALERT_SIGNING_SECRET already set, kept")
elif env_set.main(["ALERT_SIGNING_SECRET", secrets.token_hex(32)]):
    sys.exit("secret not written")
names = [n for n in (env_set.get_value(text, "COMPOSE_PROFILES") or "").split(",") if n]
if "dispatcher" not in names and env_set.main(["COMPOSE_PROFILES", ",".join([*names, "dispatcher"])]):
    sys.exit("profile not written")
PY
docker compose up -d --no-build --wait kafka alert-dispatcher </dev/null
docker compose logs --no-log-prefix kafka-init </dev/null | tail -n 1
docker compose ps --format '{{.Service}} {{.Status}}'
docker inspect --format '{{.Name}} {{.HostConfig.OomScoreAdj}} {{.HostConfig.Memory}}' swing-kafka swing-alert-dispatcher
stat -c '%U:%G %a' .env
EOF
```

Expected: `env_set: ALERT_SIGNING_SECRET updated in place …` and the same for `COMPOSE_PROFILES`, with no value shown; `kafka-init: 6 topics ready on kafka:9092`; `kafka` and `alert-dispatcher` both `(healthy)`; `/swing-kafka 300 536870912` and `/swing-alert-dispatcher 300 335544320`; `.env` still owned by `deploy:deploy`. If `up --wait` fails, read `docker compose logs --tail 50 alert-dispatcher kafka` and run the rollback below. The bot is unaffected: it posts by itself in `python` mode.

- [ ] **Step 2: Publish plan events**

`PLAN_EVENTS_SINCE` goes first, because `PLAN_EVENTS_PUBLISH=on` without it is refused:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
cd /opt/swing-bot
python3 scripts/ops/env_set.py PLAN_EVENTS_SINCE "$(date -u +%Y-%m-%dT%H:%M:%S+00:00)"
python3 scripts/ops/env_set.py PLAN_EVENTS_PUBLISH on
docker compose kill -s HUP bot
sleep 40
python3 scripts/ops/env_set.py --get PLAN_EVENTS_SINCE
tail -n 4000 logs/bot.log | grep -E "PLAN_EVENTS_(PUBLISH|SINCE)" | tail -n 4
docker compose exec -T bot python -c 'from swingbot import config; print(config.ALERT_DELIVERY, config.PLAN_EVENTS_PUBLISH)' </dev/null
EOF
```

Expected: the cutoff; log lines ending `PLAN_EVENTS_PUBLISH: 'off' -> 'on'` with no ERROR about a refusal; `python on`.

- [ ] **Step 3: Log the start and commit**

Append to the spec's `### Rollout log`: `| 1: profile on, publish on | <UTC time> | <pass-B date> | <pass-B date> 21:05 | running | V276-49 Step 4 |`. Fill the three switch-table rows in `DEPLOY_HETZNER.md`: `tunnel,dispatcher`; `set, never printed`; `on; <cutoff>`, each with today's date. Commit both files now (`docs(v276): rollout step 1 started -- dispatcher stack on, python delivery, plan events published`), and push before 13:30 UTC or after the pass.

- [ ] **Step 4: Pass B over the next full NY session**

Start at 14:25 UTC in the background. The same command resumes the pass after a crash:

```bash
D=$(date -u +%F)
python scripts/ops/capacity_sample.py --pass B --out logs/v276-capacity-B-$D.jsonl --until 21:00
```

- [ ] **Step 5: Judge pass B (from 21:05 UTC the same day)**

```bash
A=$(ls logs/v276-capacity-A-*.jsonl | tail -1); B=$(ls logs/v276-capacity-B-*.jsonl | tail -1)
python scripts/reports/capacity_gate.py --baseline "$A" --candidate "$B" --json logs/v276-gate-B.json; echo "exit $?"
python - "$B" <<'EOF'
import json, sys
rows = [json.loads(x) for x in open(sys.argv[1], encoding="utf-8")]
for name in ("swing-kafka", "swing-alert-dispatcher"):
    mem = [r["containers"][name]["mem_mb"] for r in rows if name in r.get("containers", {})]
    cpu = [r["containers"][name]["cpu_pct"] for r in rows if name in r.get("containers", {})]
    print(name, "samples", len(mem), "max", max(mem), "MB, mean cpu", round(sum(cpu) / len(cpu), 1), "%")
EOF
bash scripts/ops/ssh-hetzner.sh "tail -n 1 /opt/swing-bot/backups/deploys.jsonl"
```

**Go only on `verdict: PASS`, exit 0:** min `MemAvailable` ≥ 300 MB; swap ≤ 200 MB; `si` mean < 50 pages/s; scan p95 ≤ pass A's × 1.10; no container restarted; no OOM kill. Both new containers must appear in the samples, and no deploy may have run during the session. Record the two memory maxima beside the spec's targets (broker cap 512 MB; dispatcher ≤ 280 MiB). They are not bars of the gate.

Exit 3: repeat Step 4 on the next full session. Exit 1: run the rollback below, record row B with its reasons, and give the partner both rows.

- [ ] **Step 6: Check the event stream (same evening, from 21:05 UTC)**

```bash
D=$(date -u +%F)
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/plan_events_check.py --json /app/logs/v276-events-check-$D.json" </dev/null; echo "exit $?"
```

**PASS is `verdict: PASS`, exit 0:** every `notify_queue` row since `PLAN_EVENTS_SINCE` has exactly one distinct `event_id` in `plan-events.v1` (`missing`, `unpublished`, `unexpected`, `header_mismatch` and `bad_type` empty), and `/plans/{id}/state` matches Postgres for every plan that changed (no state mismatch). `duplicates`, `waiting_fill` and `skipped` are allowed. Record their counts, and each `skipped` reason.

A run with `rows` 0 proves nothing: repeat it after the next session. `TimeoutError` or `state endpoint error` first means looking at `docker compose ps` and the dispatcher's log, then one repeat. Any other FAIL: rollback below, then the partner.

- [ ] **Step 7: Record the verdicts and commit**

Set the Rollout-log row to `PASS` with `Resume at` = `V276-50 Step 1`, add row B to `### Capacity`, and add below that table:

```markdown
### Event stream (step 1, session <date>)

`plan_events_check.py`: <rows> rows, <covered> covered, <n> duplicates, <n> waiting for their fill, <n> skipped (<reasons or none>), 0 missing, 0 unpublished, 0 unexpected; <n> plans' state compared, 0 mismatches. Verdict PASS. Peak memory: kafka <n> MB, alert-dispatcher <n> MB.
```

```bash
git add docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v276): rollout step 1 -- capacity pass B and event-stream verdicts"
git push origin main
```

**Rollback of step 1** (a FAIL in Step 5 or 6, or the stack not healthy; spec § Rollback). It drains first, stops the two services, keeps `kafkadata`, and takes the profile out so that the next deploy does not start them again:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
cd /opt/swing-bot
. scripts/ops/lib_dispatcher.sh
dispatcher_drain scripts/ops/drain_alert_handoffs.py
dispatcher_stop </dev/null
python3 - <<'PY'
import sys
sys.path.insert(0, "scripts/ops")
import env_set
text = open(".env", encoding="utf-8", newline="").read()
names = [n for n in (env_set.get_value(text, "COMPOSE_PROFILES") or "").split(",") if n and n != "dispatcher"]
sys.exit(env_set.main(["COMPOSE_PROFILES", ",".join(names)]))
PY
docker compose ps --format '{{.Service}} {{.Status}}'
for k in COMPOSE_PROFILES ALERT_DELIVERY PLAN_EVENTS_PUBLISH; do echo "$k=$(python3 scripts/ops/env_set.py --get $k)"; done
EOF
```

Expected: `drain: no undelivered row is handed off`; no `kafka` or `alert-dispatcher` service; `COMPOSE_PROFILES=tunnel`; `PLAN_EVENTS_PUBLISH=off`. Exit 3 means a row is still handed off and nothing was stopped: show the printed rows to the partner. Put the switch table back to the rolled-back values, set the log row to `FAIL, rolled back <UTC>: <reasons>`, and commit. The rollout stays here until the partner decides.

### Task V276-50: Rollout 2: `shadow` five sessions, pass C, parity verdict

**Model:** sonnet — a multi-week soak with daily evidence that expires, one capacity gate and a verdict that may only extend or fail, never bend.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md` (`## Results`: rollout log, capacity row C, the shadow entry)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ v276 switch table: the `ALERT_SHADOW_*` and `ALERT_DELIVERY` rows)

**Interfaces:**
- Consumes: V276-15 and V276-17 (`/app/logs/alert_dispatcher_shadow.jsonl`), V276-43 (`alert_dispatcher_parity.py --since [--until] [--json]`: prints `PASS` or `FAIL: …`; 0 / 1 / 2 usage; JSON keys `window`, `parity` {`delivered_rows`, `matched_rows`, `mismatches`, `dlq`}, `latency`, `verdict`), V276-44 and V276-44b, V276-49's PASS.
- Produces: the committed shadow PASS, and the **signal-to-post baseline** (p95 of `signal_to_post_s` and of `simple_signal_to_post_s` while Python still posted), which V276-51's verdict takes as its two numbers.

**Why there is a daily check:** `notify_queue` deletes delivered rows after 7 days (`prune_delivered`). Five sessions can span more than that, and an extended run always does, so one report at the end would only compare the newest rows. Each session is therefore checked on its own evening, and the final run adds latency, session count and burst over the whole window.

- [ ] **Step 1: Get the test application from the partner**

Ask with `AskUserQuestion`: a **second, free** Discord application with a bot user, invited to the server, with View Channel, Send Messages, Embed Links and Attach Files in one private test channel only. The partner enters both values in the admin Settings page, section "Alert Dispatcher" (`ALERT_SHADOW_CHANNEL_ID`, `ALERT_SHADOW_DISCORD_TOKEN`). The token is never pasted into the chat. Then check them without printing either. The probe logs in over REST only; it opens no gateway session and posts nothing:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" <<'EOF'
import asyncio
import discord
from swingbot import config
shadow, token = str(config.ALERT_SHADOW_CHANNEL_ID).strip(), config.ALERT_SHADOW_DISCORD_TOKEN
live = " ".join(str(getattr(config, f.attr)) for f in config.FIELDS
                if "CHANNEL" in f.attr and f.attr != "ALERT_SHADOW_CHANNEL_ID")
print("channel set:", shadow.isdecimal())
print("not a live channel:", bool(shadow) and shadow not in live)
print("token set:", bool(token))
print("not the live token:", token != config.TOKEN)

async def probe():
    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(token)
        return (await client.fetch_channel(int(shadow))).id == int(shadow)

print("test bot reads the channel:", asyncio.run(probe()))
EOF
```

Expected: five times `True`. `LoginFailure` means a wrong token, and `Forbidden` or `NotFound` means the test bot is not in that channel. Stop and tell the partner which. A missing token makes every shadow copy `rejected`.

- [ ] **Step 2: Switch to `shadow` (production change, after 21:05 UTC)**

Run the `mirror-prod` skill. The dispatcher reads the token only at start, so it is recreated before the mode changes:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
cd /opt/swing-bot
docker compose up -d --no-build --wait kafka alert-dispatcher </dev/null
docker compose exec -T alert-dispatcher sh -c 'test -n "$ALERT_SHADOW_DISCORD_TOKEN" && echo "dispatcher has the token"' </dev/null
python3 scripts/ops/env_set.py ALERT_DELIVERY shadow
docker compose kill -s HUP bot
sleep 40
tail -n 4000 logs/bot.log | { grep "ALERT_DELIVERY" || true; } | tail -n 2
date -u +%Y-%m-%dT%H:%M:%S+00:00
EOF
```

Expected: `dispatcher has the token`; a log line ending `ALERT_DELIVERY: 'python' -> 'shadow'`, and no ERROR about a refusal. **SINCE** is the printed time. Use that exact text in every command below.

- [ ] **Step 3: Compute the earliest verdict date, log it, commit**

```bash
PYTHONPATH=. python - "<SINCE>" <<'EOF'
import datetime as dt, sys
from zoneinfo import ZoneInfo
from swingbot.core.market.session import nyse_calendar
at = dt.datetime.fromisoformat(sys.argv[1]).astimezone(ZoneInfo("America/New_York"))
first = at.date() + dt.timedelta(days=at.time() >= dt.time(9, 30))
print([d.isoformat() for d in nyse_calendar().sessions(first, first + dt.timedelta(days=20))[:5]])
EOF
```

Expected: five dates. The **earliest verdict is 21:10 UTC on the fifth**. Append to the Rollout log: `| 2: shadow | <SINCE> | <first> | <fifth> 21:10, later if no open burst | running | V276-50 Step 5, every session evening |`. Fill the switch-table rows (`test channel; set, never printed` and `shadow`, with the date). Commit (`docs(v276): rollout step 2 started -- shadow delivery`) and push.

- [ ] **Step 4: Pass C on the first shadow session**

From 14:25 UTC, in the background:

```bash
python scripts/ops/capacity_sample.py --pass C --out logs/v276-capacity-C-$(date -u +%F).jsonl --until 21:00
```

After 21:05 UTC:

```bash
python scripts/reports/capacity_gate.py --baseline "$(ls logs/v276-capacity-A-*.jsonl | tail -1)" --candidate "$(ls logs/v276-capacity-C-*.jsonl | tail -1)" --json logs/v276-gate-C.json; echo "exit $?"
```

Same bars as pass B: min `MemAvailable` ≥ 300 MB, swap ≤ 200 MB, `si` mean < 50 pages/s, scan p95 ≤ pass A × 1.10, no restart, no OOM kill. Add row C to `### Capacity`. Exit 3: repeat on the next full session, the soak goes on. Exit 1: rollback below, then the partner with rows A, B and C.

- [ ] **Step 5: Check each session on its own evening (from 21:10 UTC, at most 6 days later)**

The window is the previous session's 16:05 ET to this session's 16:05 ET, never before SINCE:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - <date> <SINCE>" <<'EOF'
import datetime as dt, json, subprocess, sys
from zoneinfo import ZoneInfo
from swingbot.core.market.session import nyse_calendar
day, since = dt.date.fromisoformat(sys.argv[1]), dt.datetime.fromisoformat(sys.argv[2])
cuts = [dt.datetime.combine(d, dt.time(16, 5), ZoneInfo("America/New_York")).astimezone(dt.timezone.utc)
        for d in nyse_calendar().sessions(day - dt.timedelta(days=14), day)[-2:]]
out = f"/app/logs/v276-parity-{day}.json"
run = subprocess.run([sys.executable, "scripts/reports/alert_dispatcher_parity.py", "--since",
                      max(cuts[0], since).isoformat(), "--until", cuts[1].isoformat(), "--json", out],
                     stdout=subprocess.DEVNULL)
if run.returncode not in (0, 1):
    sys.exit(f"report failed, exit {run.returncode}")
r = json.load(open(out, encoding="utf-8"))
p = r["parity"]
print(day, "rows", p["delivered_rows"], "matched", p["matched_rows"], "dlq", p["dlq"], "burst", r["latency"]["burst"])
print("DAY CLEAN" if not p["mismatches"] and p["dlq"] == 0 else f"DAY MISS {p['mismatches'][:10]}")
EOF
```

Expected: `DAY CLEAN`. The report itself says FAIL on a single day, because one session is fewer than five; only the line above counts here. A single `no_shadow_copy` or `no_result` whose row was delivered within seconds of 16:05 ET is the window edge: the final run shows whether it pairs. Note each day's line in `.superpowers/sdd/progress.md`.

- [ ] **Step 6: The verdict, from the earliest verdict date on**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/alert_dispatcher_parity.py --since <SINCE> --json /app/logs/v276-parity.json" </dev/null; echo "exit $?"
```

**PASS needs both:** every session of the window `DAY CLEAN` in Step 5, and this run printing `PASS` (exit 0), which means:

| Bar | Value |
|---|---|
| Delivered rows with an identical `delivered` shadow result (post count, roles, digests) | 100 % |
| DLQ | 0 |
| Hop latency (`handed_off_at` → Discord ack), overall and each of `mirror`, `full`, `single` | p95 ≤ 2000 ms, p99 ≤ 5000 ms |
| Busiest 5-minute window | p99 ≤ 8000 ms |
| Relay cost (`broker_acked_at - relay_started_at`) | p95 ≤ 1000 ms |
| NYSE sessions | ≥ 5 |
| An open burst | ≥ 5 alerts inside 5 minutes, starting 09:30–10:00 ET |

- **Every reason ends in `(extend the shadow run)`:** this is not a miss. Stay in `shadow`, go on with Step 5 each session, and run Step 6 again each evening. Update the log row's earliest-verdict cell to the next session. Do not lower the burst bar.
- **Any other reason, or a `DAY MISS`:** a real miss. Roll back below, record the numbers, and report to the partner. After a fix ships, the soak starts again from zero with a new SINCE: sessions from before the fix never count towards the new window.

- [ ] **Step 7: Record the signal-to-post baseline (the evening of the PASS)**

Event files are kept for 10 weekdays, so read it now:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - <SINCE>" <<'EOF'
import datetime as dt, json, math, sys
from pathlib import Path
since = dt.datetime.fromisoformat(sys.argv[1])
keys = {"alert.posted": "signal_to_post_s", "alert.simple_posted": "simple_signal_to_post_s"}
got = {name: [] for name in keys}
for path in Path("/app/logs/events").glob("events-*.jsonl"):
    for line in path.read_text(encoding="utf-8").splitlines():
        obj = json.loads(line) if '"alert.' in line else {}
        value = obj.get(keys.get(obj.get("event"), ""))
        if value is not None and dt.datetime.fromisoformat(obj["ts"]) >= since:
            got[obj["event"]].append(value)
for name, values in got.items():
    p95 = sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else None
    print(name, "n", len(values), "p95", p95, "s")
EOF
```

Expected: two lines with `n` above 0. If `alert.simple_posted` has `n 0` although a simple channel is configured, v273's event name differs from its plan: read the realised name in the index `## Handoff` (V276-0) and repeat.

- [ ] **Step 8: Record and commit**

Set the log row to `PASS` with `Resume at` = `V276-51 Step 1`, and add to `## Results`:

```markdown
### Shadow (step 2, <first> to <last>, <n> sessions)

| Measure | Bar | Result |
|---|---|---|
| Rows matched | 100 % | <matched> of <delivered>, each session clean on its own evening |
| DLQ | 0 | 0 |
| Hop p95 / p99 ms: overall, mirror, full, single | 2000 / 5000 | <…> |
| Busiest 5 min p99 ms (n) | 8000 | <…> |
| Relay p95 ms | 1000 | <…> |
| Open burst | ≥ 5 alerts in 5 min | <n> alerts from <time> |
| Baseline `signal_to_post_s` p95 (n) | — | <full> s |
| Baseline `simple_signal_to_post_s` p95 (n) | — | <simple> s |
```

Commit both files (identity: this part's header) as `docs(v276): rollout step 2 -- shadow parity, latency and capacity pass C`, and push.

**Rollback of step 2** (back to the previous mode, `python`; the stack and the plan events stay on):

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
cd /opt/swing-bot
python3 scripts/ops/env_set.py ALERT_DELIVERY python
docker compose kill -s HUP bot
sleep 40
tail -n 4000 logs/bot.log | { grep "ALERT_DELIVERY" || true; } | tail -n 1
EOF
```

Expected: `ALERT_DELIVERY: 'shadow' -> 'python'`. Live alerts were never affected: Python posted them all along. If the miss was memory (pass C), run V276-49's rollback too, so that the stack does not stay up on a VM that failed the gate. Set the log row to `FAIL, rolled back <UTC>: <reasons>`, put the switch table back, and commit.

### Task V276-51: Rollout 3: `java` ten sessions, pass D, Results, close-out

**Model:** sonnet — the live switch, a ten-session soak judged by a given script, then the panel and the close-out ritual.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md` (`## Results`: rollout log, capacity row D, the java entry)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ v276 switch table: the `ALERT_DELIVERY` row)

**Interfaces:**
- Consumes: V276-50's PASS and its two baseline numbers; V276-43 `latency(lines)` (hops from `delivered` results in `delivery-result.v1` shape) and `_pct(values, q)`; V276-45b `read_records(bootstrap, since)` and its module constant `TOPIC`; V276-14's log line `kafka_relay handed_off event=<id> relay_ms=<int>`; V276-16's warning `… held <n> min: a direct post carries the delayed banner`; `ABANDONED = "abandoned"` (`lifecycle_delivery.py`); V276-44 and V276-44b.
- Produces: the plan's final verdict, and v276 closed.

**Bars (spec § Rollout 3), over the first 10 NYSE sessions after the switch:** zero abandoned rows caused by the relay or the dispatcher; zero delayed-banner posts; the step-2 latency bars on the live log (hop p95 ≤ 2000 ms and p99 ≤ 5000 ms, overall and per role; busiest 5 minutes p99 ≤ 8000 ms; relay p95 ≤ 1000 ms); and p95 of `signal_to_post_s` and of `simple_signal_to_post_s` ≤ V276-50's baseline + 3 s.

- [ ] **Step 1: Write the readback script (local, gitignored)**

Copy it out of this plan, so every later session runs the same code:

```bash
sed -n '/^# v276-java-day begin/,/^# v276-java-day end/p' docs/superpowers/plans/2026-12-16-v276-java-kafka-alert-dispatcher_13-release-rollout.md | tr -d '\r' > logs/v276_java_day.py
python -m py_compile logs/v276_java_day.py && wc -l logs/v276_java_day.py
```

```python
# v276-java-day begin
"""Rollout step 3 readback. Runs in the bot container, on stdin, read-only but for its own log.

    python - day YYYY-MM-DD <switch UTC ISO>
    python - verdict <switch UTC ISO> <baseline full p95 s> <baseline simple p95 s>
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import sqlalchemy as sa

sys.path[:0] = ["/app", "/app/scripts/reports"]
import alert_dispatcher_parity as parity  # noqa: E402
import plan_events_check as chk  # noqa: E402
from swingbot import config  # noqa: E402
from swingbot.core.db.engine import get_engine  # noqa: E402
from swingbot.core.db.schema import manual_close_notify as q  # noqa: E402
from swingbot.core.market.session import nyse_calendar  # noqa: E402

ET, CUT, LOGS = ZoneInfo("America/New_York"), dt.time(16, 5), Path("/app/logs")
DAYS = LOGS / "v276-java-days.jsonl"
SIGNAL = {"alert.posted": "signal_to_post_s", "alert.simple_posted": "simple_signal_to_post_s"}


def window(day, switch):
    """[previous session 16:05 ET, this session 16:05 ET), never before the switch."""
    sessions = nyse_calendar().sessions(day - dt.timedelta(days=14), day)
    if not sessions or sessions[-1] != day:
        sys.exit(f"{day} is not a NYSE session")
    start, end = (dt.datetime.combine(d, CUT, ET) for d in sessions[-2:])
    if end > dt.datetime.now(ET):
        sys.exit(f"{day} is not over; run after {end.astimezone(dt.timezone.utc):%H:%M} UTC")
    return max(start, switch), end


def rows_in(start, end):
    stmt = sa.select(q.c.event_id, q.c.doc).where(q.c.delivered_at >= start, q.c.delivered_at < end)
    with get_engine().connect() as conn:
        return {r.event_id: r.doc for r in conn.execute(stmt)}


def results_in(start, end):
    chk.TOPIC = "delivery-results.v1"
    docs = [r["doc"] for r in chk.read_records(config.KAFKA_BOOTSTRAP, start) if r["doc"]]
    if any("lease_token" not in d for d in docs):
        sys.exit("read_records did not read delivery-results.v1")
    return [d for d in docs if not d["shadow"]
            and start <= dt.datetime.fromisoformat(d["handed_off_at"]) < end]


def signals_in(start, end):
    out = {name: [] for name in SIGNAL}
    for path in (LOGS / "events").glob("events-*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            obj = json.loads(line) if '"alert.' in line else {}
            value = obj.get(SIGNAL.get(obj.get("event"), ""))
            if value is not None and start <= dt.datetime.fromisoformat(obj["ts"]) < end:
                out[obj["event"]].append(value)
    return out


def log_hits(ids):
    relay, banner = [], set()
    for path in LOGS.glob("bot.log*"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            found = re.search(r"kafka_relay handed_off event=(\S+) relay_ms=(\d+)", line)
            if found and found[1] in ids:
                relay.append(int(found[2]))
            found = re.search(r"event=(\S+) held \d+ min: .*delayed banner", line)
            if found and found[1] in ids:
                banner.add(found[1])
    return relay, sorted(banner)


def bars(rows, pooled=False, base_full=None, base_simple=None):
    """The misses. A quiet day has no samples; only the pooled verdict needs them."""
    lines = [{**d, "type": "shadow_result"} for r in rows for d in r["results"]]
    lat, bad = parity.latency(lines), []
    for name, g in lat["hop_ms"].items():
        bad += [f"{name} hop {k} {g[k]:.0f} ms > {bar}" for k, bar in (("p95", 2000), ("p99", 5000))
                if g["n"] and g[k] > bar]
    if not lat["hop_ms"]["overall"]["n"]:
        bad += ["no hop samples"] if pooled else []
    elif lat["busiest_5min"]["p99"] > 8000:
        bad.append(f"busiest 5 min hop p99 {lat['busiest_5min']['p99']:.0f} ms > 8000")
    relay = parity._pct([v for r in rows for v in r["relay_ms"]], 95)
    if pooled if relay is None else relay > 1000:
        bad.append(f"relay p95 {relay} ms (bar 1000)")
    signal = {n: parity._pct([v for r in rows for v in r["signal"][n]], 95) for n in SIGNAL}
    for name, base in zip(SIGNAL, (base_full, base_simple)):
        if base is not None and (signal[name] is None or signal[name] > base + 3):
            bad.append(f"{name} p95 {signal[name]} s (bar {base} + 3)")
    for key in ("abandoned", "banner"):
        bad += [f"{r['date']} {key}: {', '.join(r[key])}" for r in rows if r[key]]
    print(json.dumps({"hop_ms": lat["hop_ms"], "busiest_5min": lat["busiest_5min"],
                      "relay_p95_ms": relay, "signal_p95_s": signal}, indent=1))
    return bad


def run_day(day, switch):
    start, end = window(day, switch)
    rows, results = rows_in(start, end), results_in(start, end)
    relay, banner = log_hits(set(rows) | {d["event_id"] for d in results})
    kinds = [d["kind"] for d in results]
    row = {"date": day.isoformat(), "window": [start.isoformat(), end.isoformat()],
           "delivered_rows": len(rows), "kinds": {k: kinds.count(k) for k in sorted(set(kinds))},
           "abandoned": sorted(e for e, d in rows.items() if d["delivered_message_id"] == "abandoned"),
           "banner": banner, "relay_ms": relay, "signal": signals_in(start, end),
           "results": [{k: d[k] for k in ("event_id", "phase", "kind", "handed_off_at", "posts")}
                       for d in results]}
    with DAYS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    print({k: row[k] for k in ("date", "delivered_rows", "kinds", "abandoned", "banner")})
    bad = bars([row])
    print("day: CLEAN" if not bad else "day: " + "; ".join(bad))
    return 1 if bad else 0


def run_verdict(switch, base_full, base_simple):
    local = switch.astimezone(ET)
    first = local.date() + dt.timedelta(days=local.time() >= dt.time(9, 30))
    due = nyse_calendar().sessions(first, first + dt.timedelta(days=40))[:10]
    have = {}
    for line in DAYS.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        have[row["date"]] = row          # a re-run day replaces the earlier row
    missing = [d.isoformat() for d in due if d.isoformat() not in have]
    if missing:
        print("verdict: INCOMPLETE, no readback for " + ", ".join(missing))
        return 3
    bad = bars([have[d.isoformat()] for d in due], True, base_full, base_simple)
    print("verdict: PASS" if not bad else "verdict: FAIL: " + "; ".join(bad))
    return 1 if bad else 0


if sys.argv[1] == "day":
    sys.exit(run_day(dt.date.fromisoformat(sys.argv[2]), dt.datetime.fromisoformat(sys.argv[3])))
sys.exit(run_verdict(dt.datetime.fromisoformat(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])))
# v276-java-day end
```

It reads the rows, the results topic, the event files and `bot.log`, and writes only `/app/logs/v276-java-days.jsonl`. Rows and results are kept 7 days and `bot.log` about 4–6, so a missed evening can be caught up within 3 sessions, not later.

- [ ] **Step 2: Switch to `java` (production change, on a trading day after 21:05 UTC)**

Never between 09:00 and 10:30 ET, nor just before the open. Run the `mirror-prod` skill, then:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
cd /opt/swing-bot
docker compose ps --format '{{.Service}} {{.Status}}' kafka alert-dispatcher
python3 scripts/ops/env_set.py ALERT_DELIVERY java
docker compose kill -s HUP bot
sleep 40
tail -n 4000 logs/bot.log | { grep -E "ALERT_DELIVERY|kafka_results consumer" || true; } | tail -n 3
date -u +%Y-%m-%dT%H:%M:%S+00:00
EOF
```

Expected: both services `(healthy)`; `ALERT_DELIVERY: 'shadow' -> 'java'` with no refusal ERROR. **SWITCH** is the printed time. Run V276-50 Step 3's command with SWITCH and `[:10]` for the ten sessions. Append to the Rollout log: `| 3: java | <SWITCH> | <first> | <tenth> 21:10 | running | V276-51 Step 4, every session evening |`, set the switch-table row to `java`, commit (`docs(v276): rollout step 3 started -- java delivery`) and push.

After the first live row, check that Java posted it: `tail -n 400 /opt/swing-bot/logs/bot.log` on the VM shows `kafka_relay handed_off event=…` and then `kafka_results event=… kind=delivered`, and the message is in the live channel **once**. No result line within a minute, or a doubled message: rollback below.

- [ ] **Step 3: Pass D on the first java session**

From 14:25 UTC, in the background, and the judgement after 21:05 UTC:

```bash
python scripts/ops/capacity_sample.py --pass D --out logs/v276-capacity-D-$(date -u +%F).jsonl --until 21:00
```

```bash
python scripts/reports/capacity_gate.py --baseline "$(ls logs/v276-capacity-A-*.jsonl | tail -1)" --candidate "$(ls logs/v276-capacity-D-*.jsonl | tail -1)" --json logs/v276-gate-D.json; echo "exit $?"
```

Same bars as passes B and C. Add row D. Exit 3: repeat on the next full session. Exit 1: rollback to `shadow`, then the partner with rows A to D.

- [ ] **Step 4: Read back each session (from 21:10 UTC)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - day <date> <SWITCH>" < logs/v276_java_day.py; echo "exit $?"
```

Expected: `day: CLEAN`, exit 0. Running a date twice is safe: the newer row counts.
- **`abandoned` or `banner` is not empty:** the ten-session bar is already missed. Roll back to `shadow`, read the row's log lines (`grep <event_id>` in `bot.log*`) and go to the partner. An abandoned row counts as caused by the dispatcher unless its log line shows a cause that `python` mode would have hit too, and only the partner makes that exception; quote the line in Results.
- **Only latency reasons:** note them and go on. The bars are judged on the ten sessions pooled.
- `kinds` with any `rejected`: Python posted the row itself, and an ops warning came. Find the reason in the dispatcher's log the same evening, and record it.

After a fix ships, the count starts again at a new SWITCH, with the old `/app/logs/v276-java-days.jsonl` renamed first.

- [ ] **Step 5: The verdict (from 21:10 UTC on the tenth session)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - verdict <SWITCH> <baseline full s> <baseline simple s>" < logs/v276_java_day.py; echo "exit $?"
```

`verdict: PASS`, exit 0: go on. `INCOMPLETE`, exit 3: run Step 4 for the dates it names. If their evidence has expired, the partner decides whether to extend by as many sessions. `FAIL`, exit 1: rollback below, then the partner with the printed numbers.

- [ ] **Step 6: Record the result and commit**

Set the log row to `PASS` with `Resume at` = `V276-51 Step 7`, and add to `## Results`:

```markdown
### Java delivery (step 3, <first> to <tenth>, 10 sessions)

| Measure | Bar | Result |
|---|---|---|
| Abandoned rows caused by relay or dispatcher | 0 | 0 |
| Delayed-banner posts | 0 | 0 |
| Hop p95 / p99 ms: overall, mirror, full, single | 2000 / 5000 | <…> |
| Busiest 5 min p99 ms (n) | 8000 | <…> |
| Relay p95 ms | 1000 | <…> |
| `signal_to_post_s` p95 | <baseline> + 3 s | <…> |
| `simple_signal_to_post_s` p95 (v273 target ~15 s) | <baseline> + 3 s | <…> |

**Verdict: PASS.** Live Discord delivery runs on the Java dispatcher since <SWITCH>. Edge: none (integrity): no trading number changed.
```

Commit both files (identity: this part's header) as `docs(v276): rollout step 3 -- ten java sessions, pass D, final results`, and push.

- [ ] **Step 7: Panel, skills and guide**

1. The spec's `**Panel:**` line names `staff-engineer, senior-engineer, veteran-trader`. Run `/panel staff-engineer,senior-engineer,veteran-trader` over the merge of the plan's branch (`<merge>^1..<merge>^2`) and the spec's `## Results`, one seat at a time. A `BLOCKING` finding is fixed with its own test, commit and pipeline run, or recorded as `rejected: <why>` in `.superpowers/sdd/progress.md`, before the close-out.
2. Align the skills. These cite what v276 changed, and each is corrected where it is now wrong:

```bash
git grep -nE "alert_delivery|lifecycle_delivery|notify_queue|swing-refresher|rollback_to.sh|rollback_code.sh|docker compose stop" -- .claude/skills .claude/agents AGENTS.md docs/claude
```

   At least `alert-surface` (a post may leave through `kafka_relay` and the dispatcher), `prod-incident` (two more containers, the held-row pings, mode rollback first) and `rollback` (the drain and exit 3) need a line. Then run `python scripts/dev/sync_codex.py`, mirror any `docs/claude/` change in `AGENTS.md`, run `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py` (expected `0 failed`), and commit all of it together as `docs(skills): align alert-surface, prod-incident and rollback with v276`.
3. Guide: `python scripts/dev/guide_sources.py <merge>^1..<merge>^2`. Update each chapter it names whose text is now wrong and set its `reviewed_for`, or write `guide: no reader-visible change` in the move commit.

- [ ] **Step 8: Run `/close-out`**

V276-47 already resolved the bump and regenerated the history. So its Steps 3 and 4 only confirm that (`git log --oneline --grep "(v276)" -- VERSION.json` shows the release commit), and never bump a second time. The index, all parts and the spec move to `implemented/`. The worktree and its branch go, and so does `.superpowers/ctx/2026-12-16-v276-java-kafka-alert-dispatcher/`. The local `logs/v276-*` files can go too: their numbers are in `## Results`.

**Rollback of step 3** (back to the previous mode, `shadow`):

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
set -euo pipefail
cd /opt/swing-bot
python3 scripts/ops/env_set.py ALERT_DELIVERY shadow
docker compose kill -s HUP bot
docker compose exec -T bot python - --timeout 60 < scripts/ops/drain_alert_handoffs.py
tail -n 4000 logs/bot.log | { grep "ALERT_DELIVERY" || true; } | tail -n 1
EOF
```

Expected: `drain: no undelivered row is handed off`, then `'java' -> 'shadow'`. Rows in flight are posted by Python once their lease ends, with the same nonces, so none is doubled. Exit 3 prints rows still held after 60 s: they post directly within 300 s, so run the drain line again before calling it a fault. If the dispatcher itself is the problem (crash loop, broker down), set `python` instead of `shadow`. Update the log row and the switch table, and commit.

