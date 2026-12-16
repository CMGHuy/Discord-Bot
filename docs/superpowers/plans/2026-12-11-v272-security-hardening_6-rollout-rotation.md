# v272 — Security hardening, part 6: Part A rollout, repo private, rotation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

This part takes Parts A and B to production (V272-20..V272-22b); the secret
rotation (V272-23, V272-23b) is part 6b, `_6b-rotation.md`. Parts 1–5b only wrote code in the
plan worktree; nothing reached `main`, so nothing deployed. Production gets the
work in **three cuts of the worktree branch**, each merged into `main` on its
own and deployed by CI on push, so a failure names its cause (spec: "A2 and A3
deploy separately"):

| Cut | Ends at | Brings | Task |
|---|---|---|---|
| A | the last commit of V272-12b | A1 (no socket, restart watcher), A3 (roles), A4 (headers, CSP **report-only**), A5 (budget) | V272-20 |
| B | the last commit of V272-15b | A2 (uid 10001, read-only root, caps, limits) | V272-21 |
| C | the worktree HEAD after V272-22 | B4 (pinned workflows, forced command, V272-19b), the CSP `enforce` default, docs | V272-22b |

**V272-19b's Steps 7–8 (forced CI key) run inside V272-22b**, immediately
before cut C's push: cut C is the first push that carries V272-19b. If an
earlier cut happens to contain V272-19b's commit (a task ran out of order), run
those two steps before that cut's push instead; the check is in each push step.

Every production change waits for the partner's explicit go-ahead at execution
time and runs under the `mirror-prod` skill; read-only checks go through
`bash scripts/ops/ssh-hetzner.sh` without asking. Merges into `main` follow the
`worktree-lifecycle` skill (concurrent sessions share this tree). No value from
`.env` is ever printed: secrets are generated on the VM and written there, or
typed by the partner into a hidden prompt on the VM.

Conventions used in every task below:

- `WT=.claude/worktrees/v272-security-hardening` (the plan worktree), `S=<scratchpad>` (this session's scratchpad directory, never the repo).
- Container names: `swing-bot`, `swing-bot-admin`, `swing-refresher`, `swing-db`, `swing-bot-cloudflared`; database `swingbot`, owner role `swingbot`.
- `ssh-hetzner.sh` expands `$(...)` and `$VAR` locally inside its quoted argument: anything that must expand on the VM goes in a heredoc script piped to `"bash -s"`.
- US regular session is 15:30–22:00 Berlin; compute Berlin time from `date -u` (Git Bash has no timezone data). A deploy or restart is scheduled outside it unless the partner says otherwise.

# Phase A — Part A on production

### Task V272-20: Part A rollout 1: roles, URLs, restart watcher (production)

**Model:** opus — a production deploy plus three gated live changes (watcher unit, role passwords in `.env`, a bot restart); a wrong order locks a process out of its database.

**Files:**
- Modify: `docs/security/rollout-log.md` (created by V272-15b; the `## V272-20` section only)

(`.env.example` needs no change: V272-1 already documents the role URL keys.)

**Interfaces:**
- Consumes: cut A of the worktree branch; `scripts/ops/apply_db_roles.py` and its two `deploy.sh` call sites (V272-3b: prints `apply_db_roles: ok (<roles>)`, never a URL); `grants.WATCHER_ROLE` with `LOGIN PASSWORD NULL` (V272-3); tables `bot_restart_requests`, `restart_watcher_state` (V272-8); the restart API (V272-9); boot resolution after `RESOLVE_GRACE_S = 30` (V272-10); `scripts/ops/restart_watcher.py` (V272-11); `deploy/systemd/swing-restart-watcher.service` and `scripts/ops/install_restart_watcher.sh` (V272-11b); `scripts/ops/env_set.py::get_value`, `set_value`, `write_in_place`, `_snapshot_or_warn` (main); the rollout log (V272-15b).
- Produces: production on cut A: roles `swingbot_bot`, `swingbot_admin`, `restart_watcher`; `DATABASE_URL_BOT`, `DATABASE_URL_REFRESHER` (same password), `DATABASE_URL_ADMIN` set in the VM `.env`; each process connected as its role; `swing-restart-watcher.service` enabled; no Docker socket in any container; CSP **report-only**. V272-21 deploys cut B on top.

Spec A3 order: roles exist before the processes use them; the role URLs are written, then `apply_db_roles.py` gives the roles those passwords, then the three services restart — seconds apart, in one script. Spec A1: the watcher acts on a `requested` row within 15 s; the bot records the outcome at boot.

- [ ] **Step 1: Pick cut A and prove it carries no A2 (local, read-only)**

```bash
WT=.claude/worktrees/v272-security-hardening
CUT_A=$(git -C "$WT" log --format='%H %s' main..HEAD | grep -m1 "(V272-12b)" | cut -d' ' -f1)
echo "cut A = ${CUT_A:0:12}"
git -C "$WT" diff main "$CUT_A" -- Dockerfile | grep -c '^+USER 10001'
git -C "$WT" diff main "$CUT_A" -- docker-compose.yml | grep -c '^+.*read_only'
git -C "$WT" log --format=%s main.."$CUT_A" | grep -c "(V272-19b)"
git -C "$WT" grep -c "docker.sock" "$CUT_A" -- docker-compose.yml || echo "no socket line"
for f in scripts/ops/apply_db_roles.py scripts/ops/restart_watcher.py scripts/ops/install_restart_watcher.sh \
         deploy/systemd/swing-restart-watcher.service swingbot/core/infra/restart_requests.py; do
  git -C "$WT" cat-file -e "$CUT_A:$f" && echo "ok $f"
done
```

Expected: a 12-hex cut, then `0`, `0`, `0`, `no socket line`, five `ok` lines. `CUT_A` empty or any count above 0: stop and report the `git log --reverse --format='%h %s' main..HEAD` list to the controller — the tasks ran out of order and the controller picks the cut. A `V272-18` commit inside the cut is fine (pinned actions, read-only permissions); a `V272-19b` commit is not (its forced key belongs to V272-22b).

- [ ] **Step 2: Production pre-checks (read-only, standing permission)**

```bash
cat > "$S/v272_20_pre.sh" <<'SH'
cd /opt/swing-bot
echo "login=$(whoami) deploy-groups=$(id -nG deploy)"
echo "head=$(git rev-parse --short HEAD) image=$(docker inspect -f '{{.Config.Image}}' swing-bot)"
docker exec swing-db sh -c 'grep -Ev "^[[:space:]]*(#|$)" "$PGDATA/pg_hba.conf"'
echo "log_statement=$(docker exec swing-db psql -U swingbot -d swingbot -Atc 'show log_statement')"
docker exec swing-db psql -U swingbot -d swingbot -Atc "select rolname from pg_roles where rolname like 'swingbot%' or rolname = 'restart_watcher' order by 1"
{ crontab -l 2>/dev/null; sudo -n crontab -l 2>/dev/null; } | grep -oE "compose (exec|run)[^;|&>]*python[^;|&>]*" | sort -u
free -m | sed -n 2p
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_20_pre.sh"
```

Expected and what each one gates:
- `deploy-groups` contains `docker` (the watcher unit runs as `deploy` and calls `docker`). Missing: stop and ask.
- The `pg_hba.conf` lines include `local all all trust` (the postgres image default): `restart_watcher` has no password and signs in only over the db container's socket. Missing: stop and ask — never add a password to the watcher.
- `log_statement=none`. Anything else (`ddl`, `mod`, `all`) means `ALTER ROLE … PASSWORD` would be written to the Postgres log: stop and ask the partner before Step 6.
- Roles: only `swingbot` (first rollout).
- Cron jobs that run Python inside a container: for each script listed, run `git -C "$WT" grep -lE "admin_users|settings_audit|ui_preferences|admin_jobs" -- <script path>`. A hit means a `bot`-container job writes an admin-only table and would fail as `swingbot_bot` after Step 6: stop and report it to the controller (a grant-matrix change, V272-3c's rule).

Record the `head=` and `image=` values: they are the rollback target.

- [ ] **Step 3: Merge cut A and push (production change: wait for the partner's go-ahead, `mirror-prod`)**

Run the `worktree-lifecycle` skill first (another session may be merging). Outside US regular hours unless the partner says otherwise. In the main checkout:

```bash
git fetch origin && git status -sb | head -1     # must read "## main...origin/main" with no ahead/behind
git merge --no-ff "$CUT_A" -m "merge(v272): Part A rollout 1 -- roles, restart watcher, headers report-only, request budget (V272-20)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git push origin main
RUN=$(gh run list --workflow deploy.yml --branch main --limit 1 --json databaseId -q '.[0].databaseId')
gh run watch "$RUN" --exit-status > "$S/v272_20_run.txt" 2>&1; echo "exit=$?"
gh run view "$RUN" --log | grep -c "apply_db_roles: ok (restart_watcher)"
```

Expected: `exit=0` and `2` (both migration sites applied the roles; no role URL is set yet, so only the watcher gets LOGIN). A failed run: read `gh run view "$RUN" --log-failed | tail -40`; if the deploy job failed after `compose up`, roll back (Step 10) and report.

- [ ] **Step 4: Verify the deploy (read-only)**

```bash
cat > "$S/v272_20_verify.sh" <<'SH'
cd /opt/swing-bot
echo "socket mounts: $(docker inspect -f '{{range .Mounts}}{{.Source}} {{end}}' swing-bot-admin | tr ' ' '\n' | grep -c docker.sock)"
docker exec swing-bot-admin python -c "import docker" 2>&1 | tail -1
docker compose exec -T bot alembic current 2>/dev/null | tail -1
docker exec swing-db psql -U swingbot -d swingbot -Atc "select rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole from pg_roles where rolname in ('swingbot_bot', 'swingbot_admin', 'restart_watcher') order by 1"
echo "requests=$(docker exec swing-db psql -U swingbot -d swingbot -Atc 'select count(*) from bot_restart_requests')"
echo "watcher socket login: $(docker exec swing-db psql -U restart_watcher -d swingbot -Atc 'select current_user')"
docker exec swing-db psql -w -h 127.0.0.1 -U restart_watcher -d swingbot -Atc "select 1" </dev/null 2>&1 | tail -1
curl -sI http://127.0.0.1:1234/ | grep -ioE "^(content-security-policy(-report-only)?|strict-transport-security|x-frame-options|x-content-type-options|referrer-policy|permissions-policy|cross-origin-opener-policy)" | tr 'A-Z' 'a-z' | sort
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_20_verify.sh"
```

Expected: `socket mounts: 0`; `ModuleNotFoundError: No module named 'docker'`; `v272_001 (head)`; `restart_watcher|t|f|f|f`, `swingbot_admin|f|f|f|f`, `swingbot_bot|f|f|f|f`; `requests=0`; `watcher socket login: restart_watcher`; a `fe_sendauth: no password supplied` (or password authentication) error for TCP; the header names `content-security-policy-report-only`, `cross-origin-opener-policy`, `permissions-policy`, `referrer-policy`, `strict-transport-security`, `x-content-type-options`, `x-frame-options`. Any difference: stop and report.

- [ ] **Step 5: Install the restart watcher (production change: go-ahead, `mirror-prod`)**

The unit and installer are already in the repo (V272-11b); this installs exactly that.

```bash
bash scripts/ops/ssh-hetzner.sh "sudo -n bash -s" < scripts/ops/install_restart_watcher.sh
cat > "$S/v272_20_watch.sh" <<'SH'
sleep 20
systemctl is-active swing-restart-watcher
docker exec swing-db psql -U swingbot -d swingbot -Atc "select extract(epoch from now() - seen_at)::int, coalesce(last_handled_id::text, '-') from restart_watcher_state"
tail -n 3 /opt/swing-bot/logs/restart-watcher.log
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_20_watch.sh"
```

Expected: `installed swing-restart-watcher.service: active`, then `active`, `<age under 30>|-`, and a `restart watcher started` line. If `sudo -n` is refused, the partner runs `sudo bash /opt/swing-bot/scripts/ops/install_restart_watcher.sh` on the VM. The SPA's Bot process panel now offers Restart bot (watcher seen within 2 minutes).

- [ ] **Step 6: Role URLs, passwords, restart (production change: go-ahead, `mirror-prod`)**

Passwords are generated on the VM and never leave it. The script refuses if any role URL is already set (rotation is V272-23b row 2).

```bash
cat > "$S/v272_20_roles.sh" <<'SH'
set -euo pipefail
cd /opt/swing-bot
python3 - <<'PY'
"""V272-20: write the three role URLs into .env in place. Prints key names only."""
import os
import secrets
import sys
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, "scripts/ops")
import env_set  # noqa: E402  stdlib only; snapshots through env_snapshot

KEYS = (("DATABASE_URL_BOT", "swingbot_bot"), ("DATABASE_URL_REFRESHER", "swingbot_bot"),
        ("DATABASE_URL_ADMIN", "swingbot_admin"))
text = open(".env", encoding="utf-8", newline="").read()
for key, _ in KEYS:
    if env_set.get_value(text, key):
        sys.exit(f"{key} is already set: nothing written")
plain = urlsplit(env_set.get_value(text, "DATABASE_URL") or "")
if plain.username != "swingbot" or not plain.hostname:
    sys.exit("DATABASE_URL is not the swingbot owner URL: nothing written")
host = plain.hostname + (f":{plain.port}" if plain.port else "")
passwords = {"swingbot_bot": secrets.token_urlsafe(32), "swingbot_admin": secrets.token_urlsafe(32)}
new = text
for key, role in KEYS:
    url = urlunsplit((plain.scheme, f"{role}:{passwords[role]}@{host}", plain.path, plain.query, ""))
    new = env_set.set_value(new, key, f"'{url}'")
with open(".env.bak", "w", encoding="utf-8", newline="") as handle:
    handle.write(text)
inode = os.stat(".env").st_ino
env_set.write_in_place(".env", new)
if os.stat(".env").st_ino != inode:
    sys.exit(".env changed inode: restart the containers before anything else")
env_set._snapshot_or_warn(".env", "after")
print("role URLs written: " + " ".join(key for key, _ in KEYS))
PY
docker compose run --rm --no-deps -T bot python scripts/ops/apply_db_roles.py
docker compose restart bot admin refresher
sleep 45
for s in bot admin refresher; do
  printf '%s ' "$s"
  docker compose exec -T "$s" python -c 'import sqlalchemy as sa
from swingbot.core.db.engine import get_engine
with get_engine().connect() as c: print(c.execute(sa.text("select current_user")).scalar())'
done
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_20_roles.sh"
```

Expected: `role URLs written: DATABASE_URL_BOT DATABASE_URL_REFRESHER DATABASE_URL_ADMIN`, `apply_db_roles: ok (swingbot_admin, swingbot_bot, restart_watcher)`, the three restarts, then `bot swingbot_bot`, `admin swingbot_admin`, `refresher swingbot_bot`. The URLs are single-quoted, as V272-1's `_env_line` writes internal Fields. If the apply fails, the URLs are on disk but the processes have not restarted: run Step 10's role-URL rollback at once (the running processes still hold owner connections).

Then open bomeo-capital.com (Playwright, `.env` credentials loaded inside the script, or the partner's browser): Dashboard, Trades and System load; System → Settings shows none of the role URL keys (V272-1b).

- [ ] **Step 7: One restart end to end (production change: go-ahead — the bot restarts)**

The partner clicks **Restart bot** on System → Scan (admin session). Then:

```bash
cat > "$S/v272_20_restart.sh" <<'SH'
sleep 90
docker exec swing-db psql -U swingbot -d swingbot -Atc "select id, status, resolved_at is not null from bot_restart_requests order by id desc limit 1"
docker exec swing-db psql -U swingbot -d swingbot -Atc "select last_handled_id from restart_watcher_state"
grep -i restart /opt/swing-bot/logs/restart-watcher.log | tail -n 2
docker inspect -f '{{.State.StartedAt}}' swing-bot
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_20_restart.sh"
```

Expected: `<id>|completed|t`, `last_handled_id` = that id, a watcher line naming the id, and a bot start time after the click; the Bot process panel shows "completed". `superseded_by_restart` or `expired` instead: stop and report (V272-10/V272-11 disagree on production).

- [ ] **Step 8: 24-hour watch through one US session (read-only)**

The next day, after a full regular session:

```bash
cat > "$S/v272_20_day.sh" <<'SH'
cd /opt/swing-bot
grep -hE "permission denied for|InsufficientPrivilege|password authentication failed" logs/*.log | sed -E 's/^[^A-Za-z]*//' | cut -c1-160 | sort | uniq -c | sort -rn | head -20
echo "heartbeat age s: $(docker exec swing-db psql -U swingbot -d swingbot -Atc 'select extract(epoch from now() - ts)::int from bot_heartbeat')"
systemctl is-active swing-restart-watcher
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_20_day.sh"
```

Expected: no error lines, a heartbeat age under 600 s, `active`. A `permission denied for table <t>` line names a missing grant: first relief is Step 10's role-URL rollback for that one process; then report the table and process to the controller (a `grants.WRITERS` row plus `tests/db/test_grant_matrix.py`, run locally after `/replicate-prod-db`).

- [ ] **Step 9: Fill the rollout log and commit (worktree)**

Replace "Not run yet." under `## V272-20 — Part A rollout 1: roles, URLs, restart watcher` in `$WT/docs/security/rollout-log.md` with (values from Steps 1–8, no secret):

```markdown
- **Cut A:** `<12 hex>` (through V272-12b), merged as `<merge 12 hex>`; CI run <URL>; deployed <YYYY-MM-DD HH:MM> UTC. Previous: head `<hex>`, image `<tag>`.
- **Go-ahead:** <UTC time> push; <UTC time> watcher; <UTC time> role URLs; <UTC time> test restart.
- **Pre-checks:** deploy in `docker`: yes; pg_hba `local all all trust`: yes; `log_statement`: none; container cron jobs: <list, or none>.
- **Deploy:** `apply_db_roles: ok (restart_watcher)` x2; `v272_001 (head)`; socket mounts 0; `import docker` fails; headers: <list>.
- **Watcher:** active; seen_at age <n> s.
- **Role URLs:** written; `apply_db_roles: ok (swingbot_admin, swingbot_bot, restart_watcher)`; current_user bot=swingbot_bot admin=swingbot_admin refresher=swingbot_bot.
- **Test restart:** request <id> -> completed at <UTC>.
- **24 h:** <n> privilege errors; heartbeat <n> s.
- **Rollback used:** none.
```

```bash
python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
git -C "$WT" add docs/security/rollout-log.md
git -C "$WT" commit -m "docs(v272): Part A rollout 1 on production -- roles, role URLs, restart watcher (V272-20)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Expected: both test files PASS (the log keeps its six `## V272-…` headings; no token shape in `docs/security/`).

- [ ] **Step 10: Rollback commands (use only on failure; each is a production change)**

- One process's role (spec A3 row): `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py DATABASE_URL_BOT ''"` (or `_ADMIN` / `_REFRESHER`), then `docker compose restart <service>`: that process falls back to the owner URL.
- The watcher (spec A1 row): `bash scripts/ops/ssh-hetzner.sh "sudo -n systemctl disable --now swing-restart-watcher"`.
- The whole cut: `git revert -m 1 <merge sha>` on `main`, push, watch the run: CI redeploys the previous code with the socket line and the `docker` pin; the v272_001 tables and the roles stay (harmless, `ROLLBACK_SAFE`). Record it under "Rollback used".

### Task V272-21: Part A rollout 2: non-root, read-only containers (production)

**Model:** opus — the deploy that takes root away on production; host ownership must be right before CI's deploy user runs `deploy.sh`, and a missed write path stops the bot.

**Files:**
- Modify: `docs/security/rollout-log.md` (the `## V272-21` section, first half: the A2 deploy)

**Interfaces:**
- Consumes: cut B of the worktree branch; V272-13's image and compose settings (`USER 10001:10001`, `read_only`, `cap_drop: [ALL]`, `no-new-privileges`, `pids_limit: 256`, `mem_limit` bot `1536m` / admin `768m` / refresher `1g`); `helpers._write_in_place(path, text)` and `env_snapshot.snapshot_quietly(path)` (V272-14); `deploy/deploy.sh --ensure-ownership` (V272-14b; prints `ownership ok`); `scripts/dev/readonly_smoke.py` (V272-15/-15b) and the V272-15b rollout-log sections `### Smoke` and `### Memory sizing`; V272-20's production state.
- Produces: production bot, admin and refresher on uid 10001 with a read-only root; the state mounts `10001:<deploy gid>`, dirs `0770`, `.env`/`.env.bak` `0660`. V272-21b then enforces the CSP.

Spec A2 and "Blast radius and rollback" (A2 row: per service `user: "0"`, drop `read_only`; modes revert with `.env.bak`). Handoff 2026-12-11: `.env` is `0660`, not the spec's `0640` (the deploy user edits it in place as the group).

**Why ownership runs first, as root.** Cut B's `deploy.sh` calls `_ownership_or_die` on every deploy as CI's deploy user. On the first A2 deploy the mounts are still deploy-owned, so that call needs root, which CI does not have: the deploy would stop before the services. Running `--ensure-ownership` once as root just before the push makes CI's call a no-op. The running cut-A containers are root with full capabilities, so the new modes change nothing for them; the deploy user keeps access through the group.

- [ ] **Step 1: Pick cut B and read V272-15b's results (local, read-only)**

```bash
WT=.claude/worktrees/v272-security-hardening
CUT_B=$(git -C "$WT" log --format='%H %s' main..HEAD | grep -m1 "(V272-15b)" | cut -d' ' -f1)
echo "cut B = ${CUT_B:0:12}"
for t in V272-13 V272-14 V272-14b V272-15; do echo "$t $(git -C "$WT" log --format=%s main.."$CUT_B" | grep -c "($t)")"; done
git -C "$WT" log --format=%s main.."$CUT_B" | grep -c "(V272-19b)"
git -C "$WT" grep -c "Not run yet" "$CUT_B" -- docs/security/rollout-log.md
sed -n '/^## V272-15b/,/^## V272-20/p' "$WT/docs/security/rollout-log.md"
```

Expected: a cut, each of the four tasks `1` or more, `0` V272-19b commits, and the V272-15b section showing either `readonly_smoke: N/N passed, 0 failed` under `### Smoke` or "Smoke not run: no Docker on the dev machine", and a `### Memory sizing` table whose three verdicts are `ok`. Any `too low`, or no memory table: stop (V272-15b's rule: the partner sets the ceiling). A V272-19b commit inside cut B: run V272-19b Steps 6–7 (part 5b) right before Step 5's push and Step 8 after it.

- [ ] **Step 2: Run the smoke on the VM, only if V272-15b could not (go-ahead: it builds an image and runs a second stack on the production host)**

Skip this step when Step 1 showed a local pass. Otherwise, outside US regular hours:

```bash
git -C "$WT" -c core.autocrlf=false archive --format=tar "$CUT_B" > "$S/v272-cutB.tar"
bash scripts/ops/ssh-hetzner.sh "rm -rf /tmp/v272-smoke && mkdir -p /tmp/v272-smoke && tar -x -C /tmp/v272-smoke" < "$S/v272-cutB.tar"
cat > "$S/v272_21_smoke.sh" <<'SH'
free -m | sed -n 2p
cd /tmp/v272-smoke
python3 scripts/dev/readonly_smoke.py > /tmp/v272-smoke.log 2>&1
echo "exit=$?"
grep -E "^(PASS|FAIL)|readonly_smoke:" /tmp/v272-smoke.log
docker image rm swing-bot:v272-smoke > /dev/null 2>&1 || true
cd / && rm -rf /tmp/v272-smoke /tmp/v272-smoke.log
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_21_smoke.sh"
rm -f "$S/v272-cutB.tar"
```

Expected: the `free` line's last column (available) at least 3000 MB — if lower, stop before anything starts (Ctrl-C) and ask; then `exit=0` and `readonly_smoke: N/N passed, 0 failed`. The smoke uses its own compose project, port 18234, a fresh postgres and a generated `.env` (V272-15b), never production's. Any `FAIL`: stop, as V272-15b Step 6 says — never widen a mount or drop `read_only` to pass.

- [ ] **Step 3: Ownership as root, just before the push (production change: go-ahead, `mirror-prod`)**

Ask the partner not to save Settings until Step 5 finishes (the cut-A admin still runs the old snapshot code, which would set `backups/env` back to `0700`). `deploy.sh` with `bash -s` takes `$0 = bash`, so its `cd "$(dirname "$0")/.."` lands in `/opt/swing-bot` when started from `deploy/`:

```bash
git -C "$WT" show "$CUT_B:deploy/deploy.sh" > "$S/deploy-cutB.sh"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot/deploy && sudo -n bash -s -- --ensure-ownership" < "$S/deploy-cutB.sh"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && stat -c '%u:%g %a %n' .env .env.bak data logs exports market_data backups/env && stat -c 'checkout gid %g' ."
```

Expected: `ownership ok`; every line `10001:<gid> 660` (the two files) or `10001:<gid> 770` (the five dirs), `<gid>` equal to the checkout gid. If `sudo -n` is refused, the partner runs `cd /opt/swing-bot/deploy && sudo bash -s -- --ensure-ownership < <file>` with that file copied over, or as root after Step 5's checkout update — but then the first CI deploy stops at `_ownership_or_die` with the root command to run; run it and re-run the workflow.

- [ ] **Step 4: Confirm the cut-A stack is healthy before switching (read-only)**

```bash
bash scripts/ops/ssh-hetzner.sh "docker ps --format '{{.Names}} {{.Status}}' && systemctl is-active swing-restart-watcher"
```

Expected: `swing-bot`, `swing-bot-admin` (healthy), `swing-refresher`, `swing-db` (healthy), `swing-bot-cloudflared` up; `active`. Anything restarting: stop.

- [ ] **Step 5: Merge cut B and push (production change: go-ahead, `mirror-prod`)**

Run the `worktree-lifecycle` skill first. Outside US regular hours. In the main checkout:

```bash
git fetch origin && git status -sb | head -1     # "## main...origin/main", nothing ahead or behind
git merge --no-ff "$CUT_B" -m "merge(v272): Part A rollout 2 -- uid 10001, read-only root, no capabilities (V272-21)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git push origin main
RUN=$(gh run list --workflow deploy.yml --branch main --limit 1 --json databaseId -q '.[0].databaseId')
gh run watch "$RUN" --exit-status > "$S/v272_21_run.txt" 2>&1; echo "exit=$?"
```

Expected: `exit=0`. A failure inside `deploy.sh` before the services stop (ownership, pull) leaves the cut-A containers running: fix and re-run the job. A failure after `compose up` (unhealthy service): Step 9's rollback, then report.

- [ ] **Step 6: Verify A2 on production (read-only, plus one same-bytes `.env` write covered by Step 5's go-ahead)**

```bash
cat > "$S/v272_21_verify.sh" <<'SH'
cd /opt/swing-bot
for c in swing-bot swing-bot-admin swing-refresher; do
  docker inspect -f '{{.Name}} user={{.Config.User}} ro={{.HostConfig.ReadonlyRootfs}} capdrop={{.HostConfig.CapDrop}} sec={{.HostConfig.SecurityOpt}} pids={{.HostConfig.PidsLimit}} mem={{.HostConfig.Memory}}' "$c"
  echo "$c uid=$(docker exec "$c" id -u) app-write=$(docker exec "$c" sh -c 'touch /app/.v272 2>/dev/null && echo allowed || echo refused')"
done
docker exec swing-bot-admin python -c 'from swingbot.admin import helpers
from swingbot.core.infra import env_snapshot
p = "/app/.env"
t = open(p, encoding="utf-8", newline="").read()
helpers._write_in_place(p, t)
print("admin in-place write ok; snapshot", env_snapshot.snapshot_quietly(p))'
stat -c '%u:%g %a %n' .env .env.bak data logs exports market_data backups/env
sleep 60
find logs -maxdepth 1 -name '*.log' -mmin -2 -printf '%f\n' | sort
docker exec swing-db psql -U swingbot -d swingbot -Atc "select extract(epoch from now() - seen_at)::int from restart_watcher_state"
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_21_verify.sh"
```

Expected per container: `user=10001:10001 ro=true capdrop=[ALL] sec=[no-new-privileges:true] pids=256` and `mem=1610612736` (bot), `805306368` (admin), `1073741824` (refresher); `uid=10001`; `app-write=refused`. Then `admin in-place write ok; snapshot True`, the ownership lines unchanged from Step 3, `bot.log`, `admin.log` and `refresher.log` among the files written in the last two minutes, a watcher age under 30 s, and each container's memory under its limit. Then load bomeo-capital.com Dashboard and System → Scan (Playwright with `.env` credentials loaded inside the script, or the partner's browser): both render, the Bot process panel shows the watcher seen.

- [ ] **Step 7: 24-hour watch through one US session (read-only)**

```bash
cat > "$S/v272_21_day.sh" <<'SH'
cd /opt/swing-bot
grep -hE "Read-only file system|PermissionError|Permission denied|EACCES|EROFS" logs/*.log | sed -E 's/^[^A-Za-z]*//' | cut -c1-160 | sort | uniq -c | sort -rn | head -20
for c in swing-bot swing-bot-admin swing-refresher; do
  echo "$c peak_bytes=$(docker exec "$c" sh -c 'cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo n/a') limit=$(docker inspect -f '{{.HostConfig.Memory}}' "$c") restarts=$(docker inspect -f '{{.RestartCount}}' "$c")"
done
echo "heartbeat age s: $(docker exec swing-db psql -U swingbot -d swingbot -Atc 'select extract(epoch from now() - ts)::int from bot_heartbeat')"
find data logs exports market_data backups/env -mindepth 1 ! -user 10001 ! -user deploy -printf '%u %p\n' | head -5
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_21_day.sh"
```

Expected: no error lines; each `peak_bytes` at most two thirds of `limit` (v264's 1.5x rule) and `restarts=0`; heartbeat under 600 s; no foreign-owned files. An error line naming a path is an unlisted write: report it to the controller with the path (a spec decision, never a quick mount). A peak above two thirds: report the numbers; the partner decides the ceiling.

- [ ] **Step 8: Fill the rollout log and commit (worktree)**

Replace "Not run yet." under `## V272-21 — Part A rollout 2: non-root read-only, CSP enforce` with an `### A2 deploy` subsection (V272-21b appends `### CSP enforce` below it):

```markdown
### A2 deploy

- **Cut B:** `<12 hex>` (through V272-15b), merged as `<merge 12 hex>`; CI run <URL>; deployed <YYYY-MM-DD HH:MM> UTC.
- **Go-ahead:** <UTC> ownership; <UTC> push.
- **Smoke:** <"local pass in V272-15b" or the VM's `readonly_smoke: N/N passed, 0 failed`>.
- **Ownership:** `ownership ok`; `.env`/`.env.bak` `10001:<gid> 660`, five dirs `10001:<gid> 770`.
- **Containers:** user 10001:10001, read-only root, `[ALL]` dropped, no-new-privileges, pids 256, mem 1536m / 768m / 1g; `/app` writes refused; admin in-place `.env` write and snapshot ok.
- **24 h:** <n> write errors; peaks bot <MiB>, admin <MiB>, refresher <MiB>; restarts 0.
- **Rollback used:** none.
```

```bash
python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
git -C "$WT" add docs/security/rollout-log.md
git -C "$WT" commit -m "docs(v272): Part A rollout 2 on production -- uid 10001, read-only root (V272-21)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Expected: both PASS.

- [ ] **Step 9: Rollback (only on failure; a production change)**

`git revert -m 1 <merge B sha>` on `main`, push and watch the run: CI deploys the cut-A image, which runs as root with full capabilities and reads the `10001`-owned `0660` files without trouble (root keeps `DAC_OVERRIDE` there). Leave the ownership as it is; the next A2 attempt needs it again. For a single service, the spec's row also allows `user: "0"` plus dropping `read_only` in `docker-compose.yml` — as a commit on `main`, never a hand edit on the VM (`deploy.sh`'s hard reset would undo it). Record the rollback under "Rollback used".

### Task V272-21b: CSP from report-only to enforce (production, then the default)

**Model:** opus — switches the live site's CSP to blocking after a browser check across every SPA screen; a missed violation blanks the admin for the partner and the interviewer.

**Files:**
- Modify: `swingbot/config.py` (the `ADMIN_CSP_MODE` Field from V272-1: default and help; `_MODE_FALLBACK["ADMIN_CSP_MODE"]`)
- Modify: `.env.example` (the `ADMIN_CSP_MODE` row and its comment, from V272-1)
- Also modify: `tests/admin_security/test_internal_fields.py` (created by V272-1; the CSP typo test and one new test)
- Modify: `docs/security/rollout-log.md` (the `## V272-21` section, `### CSP enforce`)

**Interfaces:**
- Consumes: `security_headers.csp_header_name()` (V272-4: `Content-Security-Policy` only for exactly `enforce`, else `Content-Security-Policy-Report-Only`), read per response from `config.ADMIN_CSP_MODE`; `config._cast` with `_MODE_VALUES` / `_MODE_FALLBACK` (V272-1); `scripts/ops/env_set.py` (main); V272-21's production state.
- Produces: production serving the enforcing `Content-Security-Policy`; `ADMIN_CSP_MODE` default `enforce` and typo fallback `enforce` (a typo never relaxes security, V272-1's own rule); `.env.example` `ADMIN_CSP_MODE=enforce`. (Split from V272-21 at write time, 20 KB cap.)

Spec A4 rollback row: "one deploy as `Content-Security-Policy-Report-Only`, then enforce". The policy carries no `report-uri`, so violations show only in the browser: a Playwright pass over the twelve screens of `scripts/ops/admin_browser_probe.py::ROUTES` at desktop and phone widths collects every `securitypolicyviolation` event and console CSP message, first under report-only, then under enforce (where it also fails on a blank `<sb-root>`).

- [ ] **Step 1: Write the failing tests**

In `tests/admin_security/test_internal_fields.py`, replace `test_csp_mode_falls_back_to_report_only_on_a_typo` with:

```python
def test_csp_mode_falls_back_to_enforce_on_a_typo():
    f = _by_key()["ADMIN_CSP_MODE"]
    assert config._cast(f, "strict") == "enforce"
    assert config._cast(f, "ENFORCE") == "enforce"
    assert config._cast(f, "Report-Only") == "report-only"


def test_csp_is_enforced_by_default_and_in_the_example():
    """V272-21b: report-only was the first deploy's mode; production now enforces."""
    import pathlib

    f = _by_key()["ADMIN_CSP_MODE"]
    assert f.default == "enforce"
    assert config._cast(f, f.default) == "enforce"
    example = pathlib.Path(__file__).resolve().parents[2] / ".env.example"
    lines = example.read_text(encoding="utf-8").splitlines()
    assert "ADMIN_CSP_MODE=enforce" in lines
    assert "ADMIN_CSP_MODE=report-only" not in lines
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Expected: FAIL — `'report-only' == 'enforce'` in both tests; the rest PASS.

- [ ] **Step 3: The browser check (written once, kept in the scratchpad)**

Create `$S/csp_live_check.mjs` (outside the repo; it reads `.env`'s admin credentials inside the process and never prints them):

```javascript
// V272-21b: every SPA screen, desktop and phone, against the live site.
// usage: node csp_live_check.mjs <repo root> [base URL]   exit 1 on any violation or blank page
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const [, , repo, base = 'https://bomeo-capital.com'] = process.argv;
const { chromium } = createRequire(`${repo}/frontend/package.json`)('playwright');
const env = Object.fromEntries(readFileSync(`${repo}/.env`, 'utf8').split(/\r?\n/)
  .map((line) => line.match(/^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$/)).filter(Boolean)
  .map((m) => [m[1], m[2].replace(/^['"]|['"]$/g, '')]));
const day = new Date(Date.now() - 86400000).toISOString().slice(0, 10);
const ROUTES = ['dashboard', 'trades', 'calendar', `calendar/${day}`, 'trades/cancels', 'watchlist', 'risk',
  'insights/analytics', 'insights/research', 'insights/reports', 'system', 'system/versions'];

let problems = 0;
const browser = await chromium.launch();
try {
  for (const width of [1440, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    await context.addInitScript(() => {
      window.__csp = [];
      document.addEventListener('securitypolicyviolation', (e) =>
        window.__csp.push(`${e.disposition} ${e.effectiveDirective} ${e.blockedURI || '(inline)'}`));
    });
    const page = await context.newPage();
    const fromConsole = [];
    page.on('console', (m) => { if (/Content.Security.Policy/i.test(m.text())) fromConsole.push(m.text().slice(0, 160)); });
    const login = await page.request.post(`${base}/api/v1/session`,
      { data: { username: env.ADMIN_USERNAME, password: env.ADMIN_PASSWORD } });
    if (!login.ok()) throw new Error(`sign-in refused: HTTP ${login.status()}`);
    for (const route of ROUTES) {
      fromConsole.length = 0;
      await page.goto(`${base}/${route}`, { waitUntil: 'load', timeout: 60000 }).catch(() => {});
      await page.waitForTimeout(2500);
      const events = await page.evaluate(() => window.__csp ?? []);
      const blank = await page.evaluate(() => (document.querySelector('sb-root')?.textContent ?? '').trim() === '');
      const hits = [...new Set([...events, ...fromConsole])];
      problems += hits.length + (blank ? 1 : 0);
      console.log(`${width} ${route}: ${hits.length} violation(s)${blank ? ', BLANK' : ''}${hits.length ? ' -- ' + hits.join(' | ') : ''}`);
    }
    await context.close();
  }
} finally {
  await browser.close();
}
console.log(`csp_live_check: ${problems} problem(s)`);
process.exit(problems ? 1 : 0);
```

- [ ] **Step 4: Check under report-only (read-only)**

From the main checkout (it holds `.env` and `frontend/node_modules`):

```bash
curl -sI https://bomeo-capital.com/ | grep -ioE "^content-security-policy(-report-only)?"
node "$S/csp_live_check.mjs" "$(pwd)" > "$S/csp_report_only.txt" 2>&1; echo "exit=$?"; tail -1 "$S/csp_report_only.txt"
```

Expected: `content-security-policy-report-only`, `exit=0`, `csp_live_check: 0 problem(s)`. Any violation: stop. Report the lines (directive and blocked URI, no secret) to the controller; the fix is in the bundle (V272-5's rules), or a named origin added to `security_headers.CSP` — never `*`, and never enforce over a known violation.

- [ ] **Step 5: Enforce on production (production change: go-ahead, `mirror-prod`)**

`ADMIN_CSP_MODE` is not a secret; `env_set.py` edits `.env` in place and snapshots it.

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ADMIN_CSP_MODE enforce"
sleep 60
curl -sI https://bomeo-capital.com/ | grep -ioE "^content-security-policy(-report-only)?"
```

Expected: `env_set: ADMIN_CSP_MODE updated in place in /opt/swing-bot/.env`, then `content-security-policy` (no `-report-only`). Still report-only after a minute: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose restart admin"`, wait for healthy, re-check.

```bash
node "$S/csp_live_check.mjs" "$(pwd)" > "$S/csp_enforce.txt" 2>&1; echo "exit=$?"; tail -1 "$S/csp_enforce.txt"
```

Expected: `exit=0`, `csp_live_check: 0 problem(s)` (no violation, no blank screen). Then the partner opens the site on a phone or tablet once (the service worker may hold the old bundle there: one reload). Any problem: roll back at once — `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ADMIN_CSP_MODE report-only"` — and report the lines.

- [ ] **Step 6: The default follows production**

In `swingbot/config.py`, the `ADMIN_CSP_MODE` Field becomes:

```python
    Field("ADMIN_CSP_MODE", "ADMIN_CSP_MODE", "Admin UI", "Content-Security-Policy mode",
          type="select", default="enforce", options=["report-only", "enforce"],
          help="v272. enforce blocks; report-only only reports (the rollback switch for a "
               "blanked page). Read per response."),
```

and in `_MODE_FALLBACK` the line `"ADMIN_CSP_MODE": "report-only",` becomes `"ADMIN_CSP_MODE": "enforce",` (under `# v272: a typo must never relax security.`).

In `.env.example`, replace

```bash
# v272: report-only first, enforce once a deploy shows no violations.
ADMIN_CSP_MODE=report-only
```

with

```bash
# v272: enforce blocks anything the policy does not allow; report-only is the
# rollback switch for a blanked page (no restart: read per response).
ADMIN_CSP_MODE=enforce
```

- [ ] **Step 7: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py
python scripts/dev/testrun.py file tests/admin_security/test_security_headers.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/complexity_gate.py
```

Expected: PASS (the header tests set their mode explicitly through their `csp_mode` fixture, so the new default does not move them); the gate is clean.

- [ ] **Step 8: Rollout log and commit (worktree)**

Append under `### A2 deploy` in the `## V272-21` section of `docs/security/rollout-log.md`:

```markdown
### CSP enforce

- **Report-only check:** <UTC>, 12 screens x 2 widths, 0 problems.
- **Go-ahead:** <UTC>. `ADMIN_CSP_MODE=enforce` set in place (`env_set.py`); header `content-security-policy` at <UTC>.
- **Enforce check:** 0 violations, 0 blank screens; partner's phone/tablet: <ok>.
- **Default:** `enforce` in `config.py` and `.env.example` (ships with cut C).
- **Rollback used:** none.
```

```bash
python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py
git -C "$WT" add swingbot/config.py .env.example tests/admin_security/test_internal_fields.py docs/security/rollout-log.md
git -C "$WT" commit -m "feat(v272): CSP enforced on production and by default (V272-21b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase B — Repo private and rotation

### Task V272-22: SSH clone with a pinned GitHub host key; private-repo docs

**Model:** sonnet — bash functions and doc text given in full, pinned by tests that stub `ssh-keyscan`/`ssh-keygen`; nothing touches production.

**Files:**
- Modify: `deploy/hetzner-setup.sh` (header comment; new `# >>> github-deploy functions` block; deploy-key lines; the clone; next steps)
- Modify: `tests/hooks/test_security_docs.py` (created by V272-16; tests appended — not in the ledger row, but this is where V272-17 pinned `hetzner-setup.sh`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ 2 bootstrap, § 4 the pull credential, Troubleshooting)
- Modify: `deploy/deploy.sh` (the GHCR login comment, ~:12-15)

**Interfaces:**
- Consumes: V272-17's `--harden-only` branch and `harden_host`; V272-19's `# >>> ci-entry functions` … `# <<< ci-entry functions` block; V272-14b's fresh-clone branch (`if [ ! -d "$APP_DIR/.git" ]` … `chown -R` inside it); `tests/hooks/test_security_docs.py`'s `bash` fixture, `ROOT`, `SETUP`, `os`, `re`, `subprocess`. All three blocks stay as they are.
- Produces: `hetzner-setup.sh` block `# >>> github-deploy functions` … `# <<< github-deploy functions` with `GITHUB_ED25519_FP`, `GITHUB_KEY_NAME=github_deploy`, `check_repo_url URL`, `pin_github_host KNOWN_HOSTS`, `github_ssh_config CONFIG`; the bootstrap refuses a non-SSH URL and clones as the deploy user. V272-22b runs the same functions on the live VM.

Spec B2 step 1 (read-only deploy key, `git@github.com:` remote, `github.com` in `known_hosts` for every user that fetches) and step 5 (no doc quotes a token; `hetzner-setup.sh` clones over SSH). The host key is checked against GitHub's published ed25519 fingerprint before it is trusted, so a first-use `ssh-keyscan` cannot be spoofed silently.

- [ ] **Step 1: Write the failing tests**

Append to `tests/hooks/test_security_docs.py`:

```python
# --- the private repo: SSH clone, read-only deploy key (V272-22) ----------------

GH_FP = "SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU"   # GitHub's published ed25519
GH_STUBS = (
    'ssh-keyscan() { echo "# github.com:22 SSH-2.0-babeld"; echo "github.com ssh-ed25519 AAAAFAKEKEY"; }; '
    'ssh-keygen() { cat > /dev/null; echo "256 ${STUB_FP} github.com (ED25519)"; }; '
)


def _github_block(tmp_path):
    text = SETUP.read_text(encoding="utf-8")
    start = text.index("# >>> github-deploy functions")
    end = text.index("# <<< github-deploy functions")
    block = tmp_path / "github_block.sh"
    block.write_text(text[start:end], encoding="utf-8", newline="\n")
    return block


def _gh(bash, tmp_path, script, fp=GH_FP):
    env = {**os.environ, "BLOCK": _github_block(tmp_path).as_posix(), "STUB_FP": fp,
           "T": tmp_path.as_posix()}
    return subprocess.run([bash, "-c", GH_STUBS + 'source "$BLOCK"; ' + script], env=env,
                          capture_output=True, text=True, timeout=60)


def test_only_an_ssh_github_url_is_accepted(bash, tmp_path):
    ok = _gh(bash, tmp_path, "check_repo_url git@github.com:owner/repo.git")
    assert ok.returncode == 0, ok.stderr
    for url in ("https://github.com/owner/repo.git", "https://x@github.com/owner/repo.git",
                "git@gitlab.com:owner/repo.git", ""):
        proc = _gh(bash, tmp_path, f'check_repo_url "{url}"')
        assert proc.returncode == 1 and "SSH clone URL" in proc.stderr, url


def test_the_github_host_key_is_pinned_once_when_the_fingerprint_matches(bash, tmp_path):
    for _ in range(2):
        proc = _gh(bash, tmp_path, 'pin_github_host "$T/known_hosts"')
        assert proc.returncode == 0, proc.stderr
    lines = (tmp_path / "known_hosts").read_text(encoding="utf-8").splitlines()
    assert lines == ["github.com ssh-ed25519 AAAAFAKEKEY"]


def test_a_github_host_key_with_another_fingerprint_is_refused(bash, tmp_path):
    proc = _gh(bash, tmp_path, 'pin_github_host "$T/known_hosts"', fp="SHA256:somebody-else")
    assert proc.returncode == 1 and "published fingerprint" in proc.stderr
    assert not (tmp_path / "known_hosts").exists()


def test_the_ssh_config_sends_the_deploy_key_to_github_only_and_once(bash, tmp_path):
    for _ in range(2):
        assert _gh(bash, tmp_path, 'github_ssh_config "$T/config"').returncode == 0
    assert (tmp_path / "config").read_text(encoding="utf-8").splitlines() == [
        "# swing-bot github deploy key (v272)", "Host github.com",
        "  IdentityFile ~/.ssh/github_deploy", "  IdentitiesOnly yes"]


def test_the_bootstrap_checks_the_url_then_clones_as_the_deploy_user():
    text = SETUP.read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines()]
    check = lines.index('check_repo_url "$REPO_URL" || exit 1')
    keygen = next(n for n, line in enumerate(lines) if '"swing-bot-github-deploy"' in line)
    pin = lines.index('pin_github_host "$DEPLOY_HOME/.ssh/known_hosts"')
    clone = next(n for n, line in enumerate(lines)
                 if 'sudo -u "$DEPLOY_USER" git -C /tmp clone "$REPO_URL" "$APP_DIR"' in line)
    assert text.index("# >>> github-deploy functions") < text.index('check_repo_url "$REPO_URL"')
    assert check < keygen < pin < clone
    assert not any(line.startswith('git clone "$REPO_URL"') for line in lines)
    assert "# >>> ci-entry functions" in text and 'if [ "${1:-}" = "--harden-only" ]' in text


def test_no_deploy_doc_puts_a_token_in_a_clone_url():
    token_url = re.compile(r"https://[^\s/@]+@github\.com")
    for path in (SETUP, ROOT / "deploy" / "deploy.sh", ROOT / "docs" / "deploy" / "DEPLOY_HETZNER.md"):
        assert not token_url.search(path.read_text(encoding="utf-8")), path.name
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: FAIL — the four block tests with `ValueError: substring not found` (no github-deploy block), the bootstrap test with `ValueError` (no `check_repo_url` line), the doc test on `DEPLOY_HETZNER.md` (`https://<token>@github.com`). Earlier tests PASS. (Behaviour tests skip where no usable bash exists; CI runs them on Linux.)

- [ ] **Step 3: `deploy/hetzner-setup.sh`**

1. Header: replace the lines from `#   ssh root@<server-ip>` through `# step works the same either way.)` with:

```bash
# The repo is private (v272): copy this file to the server yourself, e.g.
#   scp deploy/hetzner-setup.sh root@<server-ip>:   (then, on the server)
#   bash hetzner-setup.sh git@github.com:<owner>/<repo>.git [deploy-user]
#
# The URL must be the SSH one: the server fetches with its own read-only
# deploy key, which this script creates. On the first run it stops after
# printing that key's public half; add it under the repo's Settings ->
# Deploy keys (write access off) and run the script again -- every step
# before the clone is idempotent. github.com's host key is pinned against
# GitHub's published fingerprint before anything connects.
```

2. Directly after the line `# <<< ci-entry functions`, insert:

```bash

# >>> github-deploy functions (v272 spec B2; tests/hooks/test_security_docs.py sources this block)
# GitHub's published ed25519 host key fingerprint
# (docs.github.com: "GitHub's SSH key fingerprints"). Re-check it there if
# GitHub ever rotates the key; pin_github_host refuses anything else.
GITHUB_ED25519_FP="SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU"
GITHUB_KEY_NAME="github_deploy"

# The private repo is fetched over SSH with a read-only deploy key: no token
# in a URL, nothing that can push.
check_repo_url() {
  case "$1" in
    git@github.com:*/*.git) return 0 ;;
  esac
  echo "Use the SSH clone URL (git@github.com:<owner>/<repo>.git): the repo is private and the server fetches with a read-only deploy key." >&2
  return 1
}

# Trust github.com's ed25519 host key only when it matches the published
# fingerprint. Idempotent: the line is added once.
pin_github_host() {
  local known="$1" scanned
  scanned="$(ssh-keyscan -t ed25519 github.com 2>/dev/null | grep -v '^#' | head -n 1)"
  if [ -z "$scanned" ]; then
    echo "ssh-keyscan github.com returned nothing" >&2
    return 1
  fi
  if [ "$(printf '%s\n' "$scanned" | ssh-keygen -lf - | awk '{print $2}')" != "$GITHUB_ED25519_FP" ]; then
    echo "github.com's host key does not match GitHub's published fingerprint -- not trusting it" >&2
    return 1
  fi
  touch "$known"
  grep -qxF "$scanned" "$known" || printf '%s\n' "$scanned" >> "$known"
}

# Send the deploy key to github.com only. Idempotent (marker line).
github_ssh_config() {
  local config="$1"
  touch "$config"
  grep -qxF "# swing-bot github deploy key (v272)" "$config" && return 0
  printf '%s\n' "# swing-bot github deploy key (v272)" "Host github.com" \
    "  IdentityFile ~/.ssh/$GITHUB_KEY_NAME" "  IdentitiesOnly yes" >> "$config"
}
# <<< github-deploy functions
```

3. Directly after `DEPLOY_HOME="/home/$DEPLOY_USER"`, add:

```bash
check_repo_url "$REPO_URL" || exit 1
```

4. Directly before `chmod 700 "$DEPLOY_HOME/.ssh"` (end of the CI keypair section), insert:

```bash

echo "==> GitHub read-only deploy key: the repo is private, the server fetches over SSH (v272)"
if [ ! -f "$DEPLOY_HOME/.ssh/$GITHUB_KEY_NAME" ]; then
  sudo -u "$DEPLOY_USER" ssh-keygen -t ed25519 -N "" -f "$DEPLOY_HOME/.ssh/$GITHUB_KEY_NAME" -C "swing-bot-github-deploy"
fi
pin_github_host "$DEPLOY_HOME/.ssh/known_hosts"
github_ssh_config "$DEPLOY_HOME/.ssh/config"
chmod 600 "$DEPLOY_HOME/.ssh/config"
```

5. In the fresh-clone branch, replace `git clone "$REPO_URL" "$APP_DIR"` with:

```bash
  install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$APP_DIR"
  if ! sudo -u "$DEPLOY_USER" git -C /tmp clone "$REPO_URL" "$APP_DIR"; then
    echo "Clone failed. Add this key to the repo as a READ-ONLY deploy key" >&2
    echo "(GitHub -> Settings -> Deploy keys -> Add deploy key, write access off), then re-run:" >&2
    cat "$DEPLOY_HOME/.ssh/$GITHUB_KEY_NAME.pub" >&2
    exit 1
  fi
```

(keep V272-14b's comment and `chown -R` below it, and its `else` branch).

6. In the closing heredoc, after step 3 (the repo secrets), add a step:

```text
  3b. The GHCR package is private: log in once as $DEPLOY_USER AND as root
      (scripts/ops/rollback_to.sh pulls as root) with a read-only packages
      token -- docs/deploy/DEPLOY_HETZNER.md section 4; rotation:
      docs/security/rotation.md row 8.
```

- [ ] **Step 4: `deploy/deploy.sh` comment**

Replace:

```bash
# Pulling a private GHCR package needs a one-off login on the server:
#   echo <read-only-PAT> | docker login ghcr.io -u <github-user> --password-stdin
# The credential persists in ~/.docker/config.json, so this runs unattended
# afterwards. SWING_BOT_IMAGE in .env supplies the default image to pull.
```

with:

```bash
# The GHCR package is private (v272): the server pulls with a read-only
# packages token, logged in once as the deploy user and once as root
# (rollback_to.sh), the token piped on stdin, never typed on a command line:
#   docker login ghcr.io -u <github-user> --password-stdin < <token file>
# The credential persists in ~/.docker/config.json, so this runs unattended
# afterwards; rotation is docs/security/rotation.md row 8. SWING_BOT_IMAGE in
# .env supplies the default image to pull.
```

- [ ] **Step 5: `docs/deploy/DEPLOY_HETZNER.md`**

1. In § 2, replace the code block and the paragraph after it (from ```` ```bash ```` with `ssh root@167.233.26.185` through `after cloning works identically.)`) with:

````markdown
The repo is private (v272), so the script cannot be downloaded anonymously:
copy it from your checkout, then run it with the **SSH** clone URL.

```bash
bash scripts/ops/ssh-hetzner.sh "cat > /tmp/hetzner-setup.sh" < deploy/hetzner-setup.sh
# then, as root on the server:
bash /tmp/hetzner-setup.sh git@github.com:<owner>/<repo>.git
```

It refuses an HTTPS URL. It creates a **read-only deploy key** for the
`deploy` user (`~/.ssh/github_deploy`, used for `github.com` only through
`~/.ssh/config`) and pins `github.com`'s host key after checking it against
GitHub's published ed25519 fingerprint. On the first run the clone fails
and the script prints the key's public half: add it under the repo's
**Settings → Deploy keys** with write access **off**, then run it again.
No token ever goes into a URL.
````

and in the numbered list below it, item 3 becomes: `3. Creates a read-only GitHub deploy key and clones your repo over SSH to `/opt/swing-bot`.`

2. In § 4, replace from `**The server does need one credential to pull**` through the code block ending `--password-stdin` and its closing fence with:

````markdown
**The server does need one credential to pull**, because the package is
private. Create a token that can only read packages: a fine-grained token
with *Packages: read* if GitHub offers that permission for your account,
otherwise a classic token with only `read:packages` (no `repo`), with an
expiry. Put it in a file outside any repo, pipe it in, then delete the file —
once for `deploy` and once for root (`scripts/ops/rollback_to.sh` pulls as
root):

```bash
bash scripts/ops/ssh-hetzner.sh "docker login ghcr.io -u <your-github-username> --password-stdin" < <token file>
bash scripts/ops/ssh-hetzner.sh "sudo -n docker login ghcr.io -u <your-github-username> --password-stdin" < <token file>
```

Rotating it is `docs/security/rotation.md` row 8.
````

and delete the paragraph `(If you'd rather make the package public, skip the PAT entirely — …)`.

3. In Troubleshooting, the `docker pull` bullet's last two sentences become: `Re-run both docker login ghcr.io commands from step 4 with a read-only packages token. A token belonging to someone without access to the package fails the same way.`

- [ ] **Step 6: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
python scripts/dev/testrun.py file tests/hooks/test_ci_entry.py
python scripts/dev/testrun.py file tests/hooks/test_deploy_ownership.py
bash -n deploy/hetzner-setup.sh && bash -n deploy/deploy.sh && echo syntax-ok
git diff --check
```

Expected: PASS (V272-17's harden-only and V272-19's ci-entry tests unchanged and green), `syntax-ok`, no whitespace errors.

- [ ] **Step 7: Commit**

```bash
git add deploy/hetzner-setup.sh deploy/deploy.sh docs/deploy/DEPLOY_HETZNER.md tests/hooks/test_security_docs.py
git commit -m "feat(v272): private repo -- SSH clone with a read-only deploy key and a pinned GitHub host key (V272-22)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-22b: Cut C, deploy key, private GHCR, repo private (production)

**Model:** opus — four gated production and GitHub-setting changes in a fixed order (forced CI key, deploy key, private package, private repo); a wrong order breaks the VM's fetch, its pulls or CI.

**Files:**
- Modify: `docs/security/rollout-log.md` (the `## V272-22` section)

**Interfaces:**
- Consumes: V272-19b Steps 6–8 (forced CI key; part 5b), deferred to this cut's push; V272-22's `github-deploy functions` block; `deploy/deploy.sh` (fetches `origin main` as the deploy user); `backups/deploys.jsonl` records with `bot_image` / `db_image` (v116); V272-20/21/21b's production state.
- Produces: `main` = the whole worktree branch through V272-22; the forced CI key live; the VM's `origin` = `git@github.com:<owner>/<repo>.git` fetched with a read-only deploy key; GHCR packages private, pulled with a read-only packages token logged in as `deploy` and root; the repo private; Dependabot alerts and security updates on. V272-23b rotates the GHCR token (row 8) against this login. (Split from V272-22 at write time, 20 KB cap.)

Spec B2, in its order: 1 deploy key and SSH remote, tested; 2 GHCR private with a read-only token, three pulls tested; 3 flip the repo private, one deploy end to end; 4 security settings; 5 docs pass (done in V272-22). Spec "Not in this spec" excludes paid add-ons: a setting GitHub offers only on a paid plan is recorded as unavailable, never bought (CLAUDE.md § Paid usage).

- [ ] **Step 1: Cut C is the worktree HEAD (local, read-only)**

```bash
WT=.claude/worktrees/v272-security-hardening
git -C "$WT" status --porcelain | head -3          # nothing
CUT_C=$(git -C "$WT" rev-parse HEAD); echo "cut C = ${CUT_C:0:12}"
for t in V272-16b V272-17 V272-18 V272-19 V272-19b V272-20 V272-21 V272-21b V272-22; do
  echo "$t $(git -C "$WT" log --format=%s main.."$CUT_C" | grep -c "($t)")"; done
gh repo view --json nameWithOwner,visibility -q '.nameWithOwner + " " + .visibility'
bash scripts/ops/ssh-hetzner.sh "whoami"
```

Expected: clean tree; every task `1` or more (V272-22b's own commit comes after this push); `<owner>/<repo> PUBLIC`; `deploy`. Another login user: stop and ask (spec B2.1 needs `known_hosts` and the key for every user that fetches; this plan assumes one, `deploy`, which is also CI's `HETZNER_USER`). Keep `R=<owner>/<repo>` for the steps below.

- [ ] **Step 2: Force the CI key, then push cut C (production change: go-ahead, `mirror-prod`)**

Run **V272-19b Step 6 and Step 7** (part 5b, `2026-12-11-v272-security-hardening_5b-forced-command.md`) as written, then immediately, in the main checkout, after the `worktree-lifecycle` skill:

```bash
git fetch origin && git status -sb | head -1     # "## main...origin/main"
git merge --no-ff "$CUT_C" -m "merge(v272): Parts A and B through V272-22 -- forced CI command, pinned workflows, CSP default enforce (V272-22b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git push origin main
```

Then run **V272-19b Step 8** (watch the run: `hold` logs `NOT_HELD`, `cleanup` shows both `docker system df` tables, `deploy` ends healthy; the human key still works). A red run: V272-19b Step 8's rollback (restore `authorized_keys.bak-v272` and revert its `deploy.yml` commit together), then report.

- [ ] **Step 3: What the VM uses today (read-only)**

```bash
cat > "$S/v272_22_now.sh" <<'SH'
cd /opt/swing-bot
echo "origin: $(git remote get-url origin | sed -E 's#//[^@/]+@#//***@#')"
python3 -c 'import json, os; p = os.path.expanduser("~/.docker/config.json"); print("deploy logins:", sorted(json.load(open(p)).get("auths", {})) if os.path.exists(p) else "none")'
sudo -n python3 -c 'import json, os; p = "/root/.docker/config.json"; print("root logins:", sorted(json.load(open(p)).get("auths", {})) if os.path.exists(p) else "none")'
python3 - <<'PY'
import json
rows = [json.loads(line) for line in open("backups/deploys.jsonl", encoding="utf-8") if line.strip()]
cur = rows[-1]
old = next((r for r in reversed(rows[:-1]) if r["bot_image"] != cur["bot_image"]), None)
print("current bot:", cur["bot_image"]); print("current db:", cur["db_image"])
print("older bot:", old["bot_image"] if old else "none")
PY
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_22_now.sh"
```

Expected: an HTTPS `origin` (a `***@` in it means a token sits in the VM's git config: record it as an extra rotation for V272-23b); the login hosts (never the credentials); three image references. Keep the three references as `IMG_BOT`, `IMG_DB`, `IMG_OLD`.

- [ ] **Step 4: Read-only deploy key and SSH remote (production + GitHub change: go-ahead, `mirror-prod`)**

```bash
{ sed -n '/^# >>> github-deploy functions/,/^# <<< github-deploy functions/p' deploy/hetzner-setup.sh
  cat <<'KEY'
set -e
test -f ~/.ssh/github_deploy || ssh-keygen -q -t ed25519 -N "" -f ~/.ssh/github_deploy -C swing-bot-github-deploy
pin_github_host ~/.ssh/known_hosts
github_ssh_config ~/.ssh/config
chmod 600 ~/.ssh/config
cat ~/.ssh/github_deploy.pub
KEY
} | bash scripts/ops/ssh-hetzner.sh "bash -s" | tail -n 1 > "$S/github_deploy.pub"
cut -d' ' -f1,3 "$S/github_deploy.pub"
gh repo deploy-key add "$S/github_deploy.pub" --repo "$R" --title "swing-bot VM (read-only, v272)"
gh repo deploy-key list --repo "$R"
cat > "$S/v272_22_remote.sh" <<SH
set -e
cd /opt/swing-bot
git remote set-url origin git@github.com:$R.git
git fetch origin main && echo fetch-ok
echo "ls-remote: \$(git ls-remote origin refs/heads/main | cut -c1-12)"
SSH_ORIGINAL_COMMAND=hold-status /usr/local/lib/swing-bot/ci_entry.sh
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_22_remote.sh"
```

Expected: `ssh-ed25519 swing-bot-github-deploy`; the key listed with `read-only`; `fetch-ok`; an `ls-remote` hash equal to `git rev-parse origin/main` here; `NOT_HELD`. A `does not match GitHub's published fingerprint` line: stop — compare with GitHub's documented fingerprints before anything else. (The public key is not a secret; the private half never leaves the VM.)

- [ ] **Step 5: GHCR private with a read-only token (production + GitHub change: go-ahead, `mirror-prod`)**

The partner creates the token (Settings → Developer settings: fine-grained with *Packages: read* if offered, else classic with only `read:packages`, an expiry of at most a year) and saves it to `$S/ghcr_token` themselves; Claude never opens, prints or copies that file. The partner also gives their GitHub username as `GH_USER`.

```bash
bash scripts/ops/ssh-hetzner.sh "docker login ghcr.io -u $GH_USER --password-stdin" < "$S/ghcr_token"
bash scripts/ops/ssh-hetzner.sh "sudo -n docker login ghcr.io -u $GH_USER --password-stdin" < "$S/ghcr_token"
rm -f "$S/ghcr_token"
```

Expected: `Login Succeeded` twice (a warning about unencrypted storage is expected: spec accepts `~/.docker/config.json`). Then, in the GitHub UI, each package used by the VM (the two image names in Step 3) → Package settings → Change visibility → **Private** (skip any already private). Test:

```bash
cat > "$S/v272_22_pull.sh" <<SH
for img in $IMG_BOT $IMG_DB $IMG_OLD; do docker pull -q "\$img" > /dev/null && echo "deploy pull ok \$img" || echo "deploy pull FAILED \$img"; done
sudo -n docker pull -q $IMG_OLD > /dev/null && echo "root pull ok" || echo "root pull FAILED"
mkdir -p /tmp/v272-anon && docker --config /tmp/v272-anon pull -q $IMG_BOT > /dev/null 2>&1 && echo "anonymous pull ALLOWED" || echo "anonymous pull refused"
rm -rf /tmp/v272-anon
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/v272_22_pull.sh"
```

Expected: three `deploy pull ok`, `root pull ok`, `anonymous pull refused`. `IMG_OLD` `none`: drop it from the loop and say so in the log.

- [ ] **Step 6: Flip the repo private and deploy end to end (GitHub change: go-ahead, `mirror-prod`)**

First, read-only: the repo's Actions minutes this month (`gh api /users/$GH_USER/settings/billing/actions` if the token allows it, else the partner reads Settings → Billing). A private repo on GitHub Free gets a monthly minutes allowance; if this repo's runs would exceed it, stop and ask — never let it bill (CLAUDE.md § Paid usage).

```bash
gh repo edit "$R" --visibility private --accept-visibility-change-consequences
gh repo view "$R" --json visibility -q .visibility
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && git fetch origin main && echo fetch-ok"
gh workflow run deploy.yml --repo "$R" --ref main
sleep 15
RUN=$(gh run list --repo "$R" --workflow deploy.yml --limit 1 --json databaseId -q '.[0].databaseId')
gh run watch "$RUN" --repo "$R" --exit-status > "$S/v272_22_run.txt" 2>&1; echo "exit=$?"
bash scripts/ops/ssh-hetzner.sh "docker ps --format '{{.Names}} {{.Status}}'"
```

Expected: `PRIVATE`, `fetch-ok`, `exit=0` (hold, cleanup and deploy green: the deploy fetched over SSH and pulled the private image), every container up. A failure: flip back with `gh repo edit "$R" --visibility public --accept-visibility-change-consequences` (spec: one click), then report.

- [ ] **Step 7: Security settings (GitHub change: go-ahead)**

```bash
gh api -X PUT "repos/$R/vulnerability-alerts" && echo "dependabot alerts on"
gh api -X PUT "repos/$R/automated-security-fixes" && echo "security updates on"
echo '{"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}' \
  | gh api -X PATCH "repos/$R" --input - > /dev/null && echo "secret scanning requested" || echo "secret scanning not available on this plan"
gh api "repos/$R" --jq '.security_and_analysis'
```

Expected: the first two lines; the last shows each feature's status. Secret scanning on a private personal repo may need a paid plan: record "unavailable on this plan" and stop there (no purchase). Ask the partner to turn on **Push protection for yourself** (account Settings → Code security), which is free and covers every push they make.

- [ ] **Step 8: Docs pass (read-only)**

```bash
git grep -nE "https://[^ /@]+@github\.com|ghp_[A-Za-z0-9]{10}|github_pat_|C:\\\\Users\\\\|/home/[a-z]+/\.ssh/id_|/mnt/c/Users/" -- docs deploy scripts/ops README.md AGENTS.md CLAUDE.md | head -20
```

Expected: no line. A hit that is a real token: rotate it (add it to V272-23b's extra rotations). A laptop key path or a token-bearing URL in a doc: replace it with a placeholder in this task's commit.

- [ ] **Step 9: Rollout log and commit (worktree)**

Replace "Not run yet." under `## V272-22 — repo private, SSH deploy key, private GHCR`:

```markdown
- **Cut C:** `<12 hex>` (through V272-22), merged as `<merge 12 hex>`; CI run <URL> green with the forced CI key (V272-19b Steps 7–8, backup `authorized_keys.bak-v272`).
- **Go-ahead:** <UTC> forced key + push; <UTC> deploy key; <UTC> GHCR; <UTC> flip; <UTC> settings.
- **Deploy key:** `swing-bot-github-deploy`, read-only; github.com pinned to `SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU`; origin `git@github.com:<owner>/<repo>.git`; fetch ok.
- **GHCR:** packages private; read-only token (<fine-grained | classic read:packages>, expires <date>) logged in as deploy and root; pulls ok: current bot, current db, older bot; anonymous pull refused.
- **Repo:** private at <UTC>; workflow_dispatch deploy <URL> green.
- **Settings:** Dependabot alerts on; security updates on; secret scanning <on | unavailable on this plan>; push protection <on | unavailable>; partner's own push protection <on>.
- **Docs pass:** <no hits | fixed: files>.
- **Old GHCR credential on the VM:** replaced by the new login; its revocation is V272-23b row 8.
- **Rollback used:** none.
```

```bash
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py
git -C "$WT" add docs/security/rollout-log.md
git -C "$WT" commit -m "docs(v272): repo private, deploy key, private GHCR on production (V272-22b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Rollback (spec B2 row): repo public again (`gh repo edit … --visibility public`); the VM `origin` back to `https://github.com/<owner>/<repo>.git`; `gh repo deploy-key delete <id> --repo "$R"`; packages public in the UI. Record any use.
