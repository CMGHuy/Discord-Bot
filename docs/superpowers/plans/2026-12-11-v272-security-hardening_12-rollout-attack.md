# v272 — Security hardening, part 12: Part C rollout, self-attack pass, docs and mirrors

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Review Focus, Parallelisation and the task ledger live there and bind every task below.

Tasks: V272-42, V272-42b (split at write time, 20 KB cap), V272-43, V272-43b (split at write time), V272-44. Sequential: 42 → 42b → 43 → 43b → 44.

Shell conventions for this part (as in parts 6/6b): `WT=.claude/worktrees/v272-security-hardening`; `S` = this session's scratchpad directory; every VM command goes through `bash scripts/ops/ssh-hetzner.sh`. **Commit steps carry a single subject line only (no trailer)** — index Handoff, controller, 2026-12-16. No value from any `.env`, no password, hash, key or token is ever printed, echoed, passed on a command line, pasted into chat or written to a doc; where a person must type a secret, the partner types it into a hidden prompt in their own SSH session or browser.

**Cut D** (this part's name): the worktree branch at HEAD after V272-41, i.e. everything after cut C (V272-22b) — Part C (V272-24..V272-41) plus V272-23/23b's docs. V272-42 merges and deploys it.

# Phase 12 — Part C on production, the self-attack pass, docs

### Task V272-42: Cut D on production — the admin password hash first, then Part C (rotation row 6)

**Model:** opus — a gated production rollout whose order is the whole risk: the Part C admin refuses to start without `ADMIN_PASSWORD_HASH`, so the hash must be on the VM before cut D's image starts, written by a cut-C container that has no `set_admin_password.py` yet.

(Split at write time for the 20 KB cap: 2FA enrolment, the first and rotated `ADMIN_TOTP_KEY`, the API tokens and the smoke re-run are V272-42b, directly below.)

**Files:**
- Also modify: `docs/security/rotation.md` (created by V272-23b: row 6's cells; new `## Row 6` and `## Row 7` procedures between `## Row 5` and `## Row 8`)
- Also modify: `docs/security/rollout-log.md` (created by V272-15b: the `## V272-42` section, first half `### Cut D and row 6`)
- Modify: `.env.example` (the internal-key comment block V272-1 added after `ADMIN_COOKIE_SECURE=true`; CRLF on this machine — keep the file's line endings)
- Modify: `deploy/hetzner-setup.sh` (the bootstrap "Next steps" heredoc, steps 1 and 4: index Handoff, part 7 — they still say set `ADMIN_PASSWORD`)
- Also modify: `tests/scripts/test_rotation_check.py` (created by V272-23; three tests appended)

**Interfaces:**
- Consumes: cut D (index: V272-24..V272-41 plus V272-23/23b); `rotation.md`'s `_table`/`_section` helpers, `ROTATION`, `ROTATION_HEADER`, `WHEN` in `tests/scripts/test_rotation_check.py` (V272-23b); `set_admin_password.py` (V272-25; epoch bump V272-33); `rotate_totp_key.py` (V272-32b); `helpers._write_in_place(path, text)` (V272-14, in the cut-C image); `env_snapshot.snapshot_quietly(env_path) -> bool`, `principals.validate_password(password) -> str | None` (on `main` today); `scripts/ops/env_set.py` `write_in_place`, `_snapshot_or_warn`; `scripts/dev/readonly_smoke.py` (V272-15b/25b).
- Produces: production running cut D with `ADMIN_PASSWORD_HASH` set (scrypt) and no plaintext `ADMIN_PASSWORD` line; rotation row 6 dated `ok`; the `## Row 6` / `## Row 7` procedures V272-42b follows. Nothing in code.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_rotation_check.py`:

```python
# --- Part C: row 6 and the B5 follow-ups (V272-42) -----------------------------------

ENV_EXAMPLE = ROOT / ".env.example"
SETUP = ROOT / "deploy" / "hetzner-setup.sh"
ROW6 = "## Row 6 — admin password → `ADMIN_PASSWORD_HASH`"
ROW7 = "## Row 7 — `ADMIN_TOTP_KEY`"


def test_row_6_is_rotated_and_rows_6_and_7_have_procedures():
    text = ROTATION.read_text(encoding="utf-8")
    rows = {row[0]: row for row in _table(text, ROTATION_HEADER)}
    assert re.fullmatch(WHEN, rows["6"][2]) and rows["6"][4] == "ok", rows["6"]
    assert text.index("## Row 5") < text.index(ROW6) < text.index(ROW7) < text.index("## Row 8")
    assert "set_admin_password.py" in _section(text, ROW6)
    row7 = _section(text, ROW7)
    assert "rotate_totp_key.py" in row7 and ".env.bak" in row7


def test_env_example_names_how_each_internal_auth_key_is_set():
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    for key, how in (("ADMIN_PASSWORD_HASH", "scripts/ops/set_admin_password.py"),
                     ("ADMIN_TOTP_KEY", "scripts/ops/rotate_totp_key.py"),
                     ("SWINGBOT_API_TOKEN", "System -> Security")):
        at = lines.index(f"{key}=")
        assert how in lines[at - 1], (key, lines[at - 1])


def test_the_bootstrap_next_steps_set_a_hash_never_a_plaintext_password():
    steps = SETUP.read_text(encoding="utf-8").split("Next steps:", 1)[1].split("\nEOF", 1)[0]
    assert "ADMIN_PASSWORD" not in steps.replace("ADMIN_PASSWORD_HASH", "")
    assert "scripts/ops/set_admin_password.py" in steps
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py`
Expected: the three new tests FAIL (row 6 reads `V272-42`; no `## Row 6`; the `.env.example` line above `ADMIN_PASSWORD_HASH=` is V272-1's shared comment; the heredoc names `ADMIN_PASSWORD`). Everything else PASSES.

- [ ] **Step 3: The repository edits (no production yet)**

`.env.example`: replace V272-1's single line `# Internal: never shown or written by Settings. Set by the ops scripts.` and the three keys under it with (CRLF kept; `git diff` shows only these lines):

```bash
# Internal keys below: never shown or written by Settings.
# Admin password, scrypt; set by scripts/ops/set_admin_password.py (production refuses to start without it).
ADMIN_PASSWORD_HASH=
# Fernet key for the stored 2FA secret; first set and rotated by scripts/ops/rotate_totp_key.py.
ADMIN_TOTP_KEY=
# Scripts' API token (read scope), minted once in System -> Security; never printed.
SWINGBOT_API_TOKEN=
```

`deploy/hetzner-setup.sh`, in the `Next steps:` heredoc (unquoted `<<EOF`: `$APP_DIR`/`$DEPLOY_USER` expand, add no other `$`). Step 1's parenthesis becomes:

```text
     (DISCORD_TOKEN, DISCORD_CHANNEL_ID, CLOSED_TRADES_CHANNEL_ID,
     ADMIN_USERNAME.) The admin password is stored only as a hash
     (ADMIN_PASSWORD_HASH); the admin refuses to start without it:
       cd $APP_DIR && sudo -u $DEPLOY_USER docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py
     Then sign in and enrol 2FA under System -> Security.
```

Step 4's `(To open it publicly instead: ... only do this with a real ADMIN_PASSWORD set, ...` sentence ends `only do this with ADMIN_PASSWORD_HASH set and 2FA enrolled, and ideally a reverse proxy with TLS in front of it. See docs/deploy/DEPLOY_HETZNER.md.)`. Then `bash -n deploy/hetzner-setup.sh` (no output).

`docs/security/rotation.md`: insert between `## Row 5` and `## Row 8`:

````markdown
## Row 6 — admin password → `ADMIN_PASSWORD_HASH`

First time (V272-42, before cut D's image starts): the running cut-C admin has no `set_admin_password.py`, so the partner runs V272-42 Step 6's hidden-prompt snippet inside it. The old plaintext `ADMIN_PASSWORD` line is removed once the new admin has verified (V272-42 Step 8).

Every later rotation — the partner, in their own SSH session on the VM:

```bash
cd /opt/swing-bot && docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py
```

It asks twice (hidden), writes `.env.bak` then `.env` in place, bumps the session epoch (every admin browser signs in again) and prints `ok`. It runs even while the admin refuses to start. Verify: sign in at bomeo-capital.com with the new password and a 2FA code; `security_events` gains `login totp_required` then `totp ok`. Rollback: `cat .env.bak > .env` (in place, same inode), then sign in with the old password.

## Row 7 — `ADMIN_TOTP_KEY`

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose run --rm --no-deps -T admin python scripts/ops/rotate_totp_key.py && docker compose restart admin"
```

Generates the new key inside the container (never printed, never on a command line), re-encrypts the stored 2FA secret with old + new key, writes `.env.bak` (the old key, kept until verified) then `.env` in place, and compare-and-sets the row; a miss restores `.env`. With no stored secret it only writes a key — that is how the first key is set. Prints `ok`. Verify: sign out, sign in with password + code. Then drop the old key: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && cat .env > .env.bak"`.

Which key decrypts the stored secret (prints one word, never a key):

```bash
cat > "$S/totp_key_check.py" <<'PY'
from swingbot import config
from swingbot.admin import totp
from swingbot.core.db.repositories.admin_totp import admin_totp_repo

row = admin_totp_repo().get()
if not row:
    print("no stored secret")
else:
    try:
        totp.decrypt_secret(row["secret_enc"], config.ADMIN_TOTP_KEY)
        print("decrypts")
    except totp.TotpKeyMissing:
        print("does not decrypt")
PY
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < "$S/totp_key_check.py"
```

Rollback: sign-in answers 503 after the restart and the check says `does not decrypt` → `cat .env.bak > .env && docker compose restart admin` and check again; still `does not decrypt` → `docker compose run --rm -it --no-deps admin python scripts/ops/reset_admin_totp.py` and enrol again (spec rollback C1–C5).
````

- [ ] **Step 4: Cut D, checked locally (read-only, then a local Docker smoke)**

```bash
WT=.claude/worktrees/v272-security-hardening
git -C "$WT" status --porcelain | head -3          # nothing
CUT_D=$(git -C "$WT" rev-parse HEAD); echo "cut D = ${CUT_D:0:12}"
for t in V272-23 V272-23b V272-24 V272-24b V272-25 V272-25b V272-26 V272-26b V272-27 V272-27b \
         V272-28 V272-29 V272-30 V272-30b V272-31 V272-31b V272-32 V272-32b V272-33 V272-33b \
         V272-34 V272-34b V272-35 V272-35b V272-36 V272-36b V272-37 V272-37b V272-38 V272-38b \
         V272-39 V272-40 V272-41; do
  n=$(git -C "$WT" log --format=%s main.."$CUT_D" | grep -c "($t)"); [ "$n" -ge 1 ] || echo "MISSING $t"; done
gh run list --branch "$(git -C "$WT" branch --show-current)" --limit 1 --json conclusion -q '.[0].conclusion' 2>/dev/null
(cd "$WT" && python scripts/dev/readonly_smoke.py)
```

Expected: clean tree; no `MISSING` line; `readonly_smoke: N/N passed, 0 failed` (the smoke boots the admin with `ADMIN_ENV=production` and a hash — V272-25b). A `MISSING` line or a failed smoke: stop and report.

- [ ] **Step 5: What the VM holds today (read-only)**

```bash
cat > "$S/v272_42_state.py" <<'PY'
from dotenv import dotenv_values
from werkzeug.security import check_password_hash

env = dotenv_values("/app/.env")
h = env.get("ADMIN_PASSWORD_HASH") or ""
print("ADMIN_ENV:", env.get("ADMIN_ENV") or "unset (production)")
print("hash:", "missing" if not h else ("scrypt" if h.startswith("scrypt:") else "other method"),
      "| verifies 'admin':", check_password_hash(h, "admin") if h else "n/a")
for key in ("ADMIN_PASSWORD", "ADMIN_TOTP_KEY", "SWINGBOT_API_TOKEN"):
    print(f"{key}:", "absent" if key not in env else ("empty" if not env[key] else "set"))
PY
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < "$S/v272_42_state.py"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -Atc 'select version_num from alembic_version' && git rev-parse --short HEAD"
```

Expected: `ADMIN_ENV: unset (production)` or `production` (`development` on the VM: stop — the plaintext fallback would stay live); `hash: missing`; `ADMIN_PASSWORD: set`; the cut-C revision and commit. Prints names and states only.

- [ ] **Step 6: Set the hash before cut D (production change: go-ahead, `mirror-prod`)**

Ask the partner for the go-ahead; `T6=$(date -u +%Y-%m-%dT%H:%M:%SZ)`. Write the snippet and put it on the VM (it holds no secret):

```bash
cat > "$S/v272_set_hash.py" <<'PY'
"""V272-42: ADMIN_PASSWORD_HASH into /app/.env from a hidden prompt, inside the
running cut-C admin (no set_admin_password.py yet). Prints one verdict."""
import getpass
import re
import sys

from werkzeug.security import check_password_hash, generate_password_hash

from swingbot import config
from swingbot.admin import helpers, principals
from swingbot.core.infra import env_snapshot

KEY = "ADMIN_PASSWORD_HASH"
first = getpass.getpass("new admin password (hidden): ")
if first != getpass.getpass("again (hidden): "):
    sys.exit("the two entries differ; nothing written")
problem = principals.validate_password(first)
if problem:
    sys.exit(f"{problem} Nothing written.")
pw_hash = generate_password_hash(first, method="scrypt")
if check_password_hash(pw_hash, "admin"):
    sys.exit("refused: that is the default password; nothing written")
path = str(config.ENV_PATH)
text = open(path, encoding="utf-8", newline="").read()
line = f"{KEY}='{pw_hash}'"
new, n = re.subn(rf"(?m)^(?:export\s+)?{KEY}=.*$", lambda _m: line, text)
if n == 0:
    new = text + ("" if text.endswith("\n") else "\n") + line + "\n"
helpers._write_in_place(path, new)
env_snapshot.snapshot_quietly(path)
print(f"{KEY} written in place ({'replaced' if n else 'appended'})")
PY
bash scripts/ops/ssh-hetzner.sh "cat > /tmp/v272_set_hash.py && chmod 644 /tmp/v272_set_hash.py" < "$S/v272_set_hash.py"
```

The partner, in their own SSH session on the VM, types the **new** admin password (row 6 rotates it; the old plaintext stays valid for the cut-C admin until cut D starts):

```bash
cd /opt/swing-bot && cat .env > .env.bak && docker compose exec -it admin python -c "$(cat /tmp/v272_set_hash.py)" && rm /tmp/v272_set_hash.py
```

Expected on their screen: `ADMIN_PASSWORD_HASH written in place (replaced)` (or `appended`). Then re-run Step 5's state check: `hash: scrypt | verifies 'admin': False`. The cut-C admin ignores the key (V272-1 made it an internal Field; cut C never reads it).

- [ ] **Step 7: Merge cut D and deploy (production change: go-ahead, `mirror-prod`)**

In the main checkout, after the `worktree-lifecycle` skill (check for concurrent sessions first):

```bash
git fetch origin && git status -sb | head -1     # "## main...origin/main"
git merge --no-ff "$CUT_D" -m "merge(v272): Part C auth layer through V272-41 (V272-42)"
git push origin main
sleep 15
RUN=$(gh run list --workflow deploy.yml --limit 1 --json databaseId -q '.[0].databaseId')
gh run watch "$RUN" --exit-status > "$S/v272_42_run.txt" 2>&1; echo "exit=$?"
grep -E "SKIP +GET /api/v1/health|Admin UI verified|apply_db_roles: ok|pruned [0-9]+" "$S/v272_42_run.txt" | head
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker ps --format '{{.Names}} {{.Status}}' && docker compose exec -T db psql -U swingbot -d swingbot -Atc 'select version_num from alembic_version'"
```

Expected: `exit=0`; the deploy log shows `apply_db_roles: ok`, `pruned 0`, the smoke's `SKIP  GET /api/v1/health -- no SWINGBOT_API_TOKEN ...` (V272-42b mints it) and `Admin UI verified`; every container up/healthy; the revision is `alembic heads` of cut D. A red run: the admin log's one refusal line says why (`docker compose logs --tail=50 admin`); roll back with `sudo bash scripts/ops/rollback_to.sh <cut C image tag>` (its revisions downgrade: v272_002 is `ROLLBACK_SAFE`), then report.

- [ ] **Step 8: Verify row 6, then drop the plaintext (production change: go-ahead)**

The partner signs in at bomeo-capital.com with the new password (one step: 2FA is enrolled in V272-42b) and a viewer account signs in as before. Then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -c \"select kind, outcome, count(*) from security_events where ts > '$T6' group by 1, 2 order by 1, 2\""
cat > "$S/v272_drop_plain.py" <<'PY'
"""V272-42: drop the dead plaintext ADMIN_PASSWORD line(s) from .env in place. Prints a count only."""
import re
import sys

sys.path.insert(0, "scripts/ops")
import env_set  # noqa: E402

text = open(".env", encoding="utf-8", newline="").read()
new, n = re.subn(r"(?m)^(?:export\s+)?ADMIN_PASSWORD=.*(?:\r?\n|\Z)", "", text)
if n:
    env_set.write_in_place(".env.bak", text)
    env_set.write_in_place(".env", new)
    env_set._snapshot_or_warn(".env", "after")
print(f"removed {n} ADMIN_PASSWORD line(s)")
PY
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 -" < "$S/v272_drop_plain.py"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && cat .env > .env.bak && echo bak-refreshed"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < "$S/v272_42_state.py"
```

Expected: `login|ok|1` or more (and `login|fail|...` only if someone typed a wrong password); `removed 1 ADMIN_PASSWORD line(s)`; `bak-refreshed` (the dead password leaves `.env.bak` too); the state check now reads `ADMIN_PASSWORD: absent`. A rollback to the cut-C image after this step needs an `ADMIN_PASSWORD` line again: the partner writes it with `rotation.md`'s hidden prompt.

- [ ] **Step 9: Record and run the tests**

`docs/security/rotation.md` row 6: `Rotated (UTC)` = `T6` as `YYYY-MM-DD HH:MM`, `Result` = `ok`, `Rollback used` = `—`. In `docs/security/rollout-log.md` replace "Not run yet." under `## V272-42 — Part C rollout and rotation rows 6–7` with:

```markdown
### Cut D and row 6

- **Cut D:** `<12 hex>` (V272-23..V272-41), merged as `<merge 12 hex>`; CI run <URL> green; revision `<rev>`.
- **Go-ahead:** <UTC> hash; <UTC> merge + push; <UTC> plaintext removal.
- **Hash:** written in place by the cut-C admin from the partner's hidden prompt at <UTC>; scrypt; does not verify `admin`.
- **Deploy log:** `apply_db_roles: ok`, `pruned 0`, health SKIP (no token yet), `Admin UI verified`.
- **Row 6 verify:** admin signed in with the new password at <UTC> (`login ok`); viewer signed in.
- **Plaintext:** `ADMIN_PASSWORD` line removed from `.env`; `.env.bak` refreshed.
- **Rollback used:** none.
```

```bash
python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py
python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/scripts/test_host_files.py
```

Expected: all PASS (the rollout-log section test still finds `## V272-42`; no token shape in `docs/security/`).

- [ ] **Step 10: Commit (worktree)**

```bash
git -C "$WT" add docs/security/rotation.md docs/security/rollout-log.md .env.example deploy/hetzner-setup.sh tests/scripts/test_rotation_check.py
git -C "$WT" commit -m "docs(v272): Part C on production, admin password hash set, rotation row 6 (V272-42)"
```

### Task V272-42b: 2FA on production, the scripts' API tokens, rotation row 7

**Model:** opus — gated production steps where the partner holds every secret (QR, recovery codes, tokens) and Claude only verifies; a wrong order (enrol before a key, rotate before a verified sign-in) locks the admin out.

(Split from V272-42 at write time, 20 KB cap.)

**Files:**
- Also modify: `docs/security/rotation.md` (created by V272-23b: row 7's cells; new `## API tokens` section at the end)
- Also modify: `docs/security/rollout-log.md` (created by V272-15b: the `## V272-42` section, second half `### 2FA, tokens and row 7`)
- Also modify: `tests/scripts/test_rotation_check.py` (created by V272-23; two tests appended)

**Interfaces:**
- Consumes: V272-42's production state (cut D, hash set, no plaintext); `rotation.md` `## Row 7` and its `totp_key_check.py` snippet, and the hidden-prompt snippet at the top of `rotation.md` (V272-23b); `rotate_totp_key.py` (V272-32b: no stored secret → only writes a key); System → Security enrolment and tokens UI (V272-40) over `POST /api/v1/system/security/totp/enrol|confirm` (V272-30b) and `POST /api/v1/system/tokens` (V272-34b); `smoke_spa.py --from-config` reading `config.SWINGBOT_API_TOKEN` (V272-37); `api_auth.bearer_headers`, `admin_browser_probe.load_env`, `default_env_path` (V272-37).
- Produces: production with 2FA enrolled, `ADMIN_TOTP_KEY` rotated once (row 7), token `vm-smoke` (read, 365 days) in the VM's `.env`, token `laptop-scripts` (read, 90 days) in the main checkout's `.env`; the deploy smoke checks health again. V272-43b uses `laptop-scripts` for the live pass; V272-44's docs name both.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_rotation_check.py`:

```python
TOKENS_HEADER = "| Token | Scope | Lives in | Minted (UTC) | Expires (UTC) |"
DAY = r"\d{4}-\d{2}-\d{2}"


def test_row_7_is_rotated_after_row_6():
    rows = {row[0]: row for row in _table(ROTATION.read_text(encoding="utf-8"), ROTATION_HEADER)}
    assert re.fullmatch(WHEN, rows["7"][2]) and rows["7"][4] == "ok", rows["7"]
    assert rows["7"][2] > rows["6"][2]


def test_the_api_tokens_are_listed_by_name_scope_and_expiry():
    section = _section(ROTATION.read_text(encoding="utf-8"), "## API tokens")
    rows = {row[0]: row for row in _table(section, TOKENS_HEADER)}
    assert set(rows) == {"vm-smoke", "laptop-scripts"}, rows
    for row in rows.values():
        assert row[1] == "read", row
        assert re.fullmatch(DAY, row[3]) and re.fullmatch(DAY, row[4]) and row[4] > row[3], row
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py`
Expected: the two new tests FAIL (row 7 reads `V272-42`; no `## API tokens`); the rest PASS.

- [ ] **Step 3: The first `ADMIN_TOTP_KEY` (production change: go-ahead, `mirror-prod`)**

Re-create `$S/v272_42_state.py` (V272-42 Step 5) and `$S/totp_key_check.py` (`rotation.md` § Row 7) if the scratchpad was cleared. Then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < "$S/totp_key_check.py"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose run --rm --no-deps -T admin python scripts/ops/rotate_totp_key.py && docker compose restart admin && sleep 20"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < "$S/v272_42_state.py"
```

Expected: `no stored secret` first (anything else: stop — something enrolled already); then `ok`; then `ADMIN_TOTP_KEY: set`. The key was generated inside the container; nothing printed it.

- [ ] **Step 4: Enrol 2FA (the partner, in the browser)**

`T=$(date -u +%Y-%m-%dT%H:%M:%SZ)`. The partner, at bomeo-capital.com → System → Security: Enable 2FA, scan the QR with their authenticator app, confirm with one code, and store the ten recovery codes offline (password manager or paper) — never in chat, the repo or a screenshot. Then sign out and sign in: password, then the code step. Verify (read-only):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -c \"select count(*), count(enrolled_at) from admin_totp\" -c \"select kind, outcome, count(*) from security_events where ts > '$T' group by 1, 2 order by 1, 2\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < "$S/totp_key_check.py"
```

Expected: `1|1`; `login|totp_required|1`, `totp|ok|1`, `totp_enrol|ok|1`, `totp_enrol|started|1` (or more starts if the QR was re-opened); `decrypts`. This sign-in with a code is also row 6's "login + TOTP".

- [ ] **Step 5: Mint the two read tokens (the partner holds them; production change: go-ahead)**

The partner, in System → Security → API tokens:
1. Mint `vm-smoke`, scope **read**, 365 days. Copy the token shown once; in their own SSH session on the VM, run `rotation.md`'s hidden prompt with `SWINGBOT_API_TOKEN` and paste it.
2. Mint `laptop-scripts`, scope **read**, 90 days; paste it into the **main checkout's** `.env` as `SWINGBOT_API_TOKEN=<token>` with an editor (V272-37: every script there reads it; a token wins over the password).

Then Claude verifies, printing no token:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python scripts/dev/smoke_spa.py --from-config"
python - <<'PY'
import json
import sys
import urllib.request

sys.path.insert(0, "scripts/ops")
import admin_browser_probe  # noqa: E402
import api_auth  # noqa: E402

env = admin_browser_probe.load_env(admin_browser_probe.default_env_path())
req = urllib.request.Request("https://bomeo-capital.com/api/v1/session", headers=api_auth.bearer_headers(env))
with urllib.request.urlopen(req, timeout=20) as resp:
    body = json.load(resp)
print("authenticated:", body.get("authenticated"), "| role:", body.get("role"))
PY
```

Expected: the smoke prints `PASS  GET /api/v1/health` (no `SKIP` line) and exits 0; `authenticated: True | role: viewer`. An HTML 403 from Cloudflare instead of JSON is a bot challenge, not the app: check with `node frontend/scripts/browse.mjs api --path "api/v1/session"` (it sends the same header through Chromium).

- [ ] **Step 6: Rotation row 7 (production change: go-ahead, `mirror-prod`)**

`T7=$(date -u +%Y-%m-%dT%H:%M:%SZ)`. Run `rotation.md` § Row 7 exactly (rotate + restart), then `totp_key_check.py` → `decrypts`. The partner signs out and signs in with password + code. Then drop the old key from `.env.bak`:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && cat .env > .env.bak && echo bak-refreshed"
```

Expected: `ok`; `decrypts`; the sign-in completes; `bak-refreshed`. A 503 at sign-in: `rotation.md` § Row 7's rollback, and stop.

- [ ] **Step 7: Record**

`docs/security/rotation.md` row 7: `Rotated (UTC)` = `T7` as `YYYY-MM-DD HH:MM`, `Result` = `ok`, `Rollback used` = `—`. Append at the end of the file:

```markdown
## API tokens

Minted in System → Security (V272-42b). Each token lives only where this table says; it is never pasted anywhere else. Re-mint before it expires: mint the new one, write it in place (the hidden prompt above, or the local `.env`), re-run the deploy smoke, then revoke the old one. An expired `vm-smoke` fails the deploy smoke with a 401.

| Token | Scope | Lives in | Minted (UTC) | Expires (UTC) |
|---|---|---|---|---|
| vm-smoke | read | VM `.env` `SWINGBOT_API_TOKEN` (deploy smoke, `admin_endpoint_timing.py`) | <YYYY-MM-DD> | <YYYY-MM-DD> |
| laptop-scripts | read | main checkout `.env` `SWINGBOT_API_TOKEN` (Playwright and probe scripts) | <YYYY-MM-DD> | <YYYY-MM-DD> |
```

Append to the `## V272-42` section of `docs/security/rollout-log.md`:

```markdown
### 2FA, tokens and row 7

- **First key:** `rotate_totp_key.py` with no stored secret at <UTC> (`ok`); admin restarted.
- **Enrolment:** the partner enrolled at <UTC>; recovery codes stored offline; sign-in with a code `totp ok`.
- **Tokens:** `vm-smoke` (read, expires <date>) in the VM `.env`; `laptop-scripts` (read, expires <date>) in the local `.env`; deploy smoke health PASS; live session check `authenticated: True | role: viewer`.
- **Row 7:** rotated at <UTC> (`ok`, `decrypts`), sign-in with a code ok; `.env.bak` refreshed (old key gone).
- **Rollback used:** none.
```

- [ ] **Step 8: Run the tests**

```bash
python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
```

Expected: PASS (no token shape in `docs/security/`: names and dates only).

- [ ] **Step 9: Commit (worktree)**

```bash
git -C "$WT" add docs/security/rotation.md docs/security/rollout-log.md tests/scripts/test_rotation_check.py
git -C "$WT" commit -m "docs(v272): 2FA enrolled, API tokens minted, rotation row 7 on production (V272-42b)"
```

### Task V272-43: Self-attack script — the probe engine and the local mutating pass

**Model:** opus — an adversarial harness whose step order is load-bearing (a brute-force probe run early locks every later sign-in), whose cleanup must run even when a probe crashes, and which must never print a credential it holds.

(Split at write time for the 20 KB cap: the live read-only probes, both real runs and the spec's `## Results` are V272-43b, directly below.)

**Files:**
- Create: `scripts/ops/self_attack.py`
- Create: `tests/scripts/test_self_attack.py` (suite `tooling-e-z`, by its `test_[e-z]*` glob)

**Interfaces:**
- Consumes: `api_auth.bearer_headers(env)`, `api_auth.totp_code(secret: bytes, step: int, digits=6) -> str`, `api_auth.is_local(url) -> bool` (V272-37); `admin_browser_probe.load_env(env_path)`, `default_env_path()` (V272-37); `access.EXEMPT_PATHS`, `access.TOKEN_NEVER`, `access.SESSION_PATH` (V272-31b, V272-35); `security_headers.MAX_BODY_BYTES` (V272-4); routes: `POST /api/v1/session` (`{"step": "totp"}` when enrolled), `POST /api/v1/session/totp` (400 `totp_invalid` / `totp_expired`, 429 `rate_limited`; V272-31b), `GET /api/v1/system/security`, `POST .../security/totp/enrol` → `secret_b32`, `POST .../security/totp/confirm` (V272-30b), `POST|DELETE /api/v1/system/tokens[/<id>]` (V272-34b), `POST|DELETE /api/v1/users[/<id>]` (v207), `GET /api/v1/events` (viewer cap `ADMIN_VIEWER_SSE_MAX`, V272-6b), the request budget (`ADMIN_REQUEST_BUDGET`, 429 + `Retry-After`, V272-6); `scripts/ops/reset_admin_totp.py --yes` (V272-32b).
- Produces (V272-43b builds the live pass on these): `Probe(name: str, target: str, request: str, expected: str)` and `Result(probe: Probe, observed: str, passed: bool)` (frozen dataclasses); `RESULTS_HEADER = "| Probe | Target | Request | Expected | Observed | Pass |"`; `SetupError(RuntimeError)`; `mutating_routes(url_map) -> list[tuple[str, str]]`; `get_routes(url_map, prefixes: Iterable[str]) -> list[str]`; `wrong_codes(secret: bytes, now: float, n: int) -> list[str]`; `next_code(secret: bytes, after_step: int, *, now=time.time, sleep=time.sleep) -> tuple[int, str]`; `sweep(name, target, who, routes, send: Callable[[str, str], int], expected: int = 403) -> Result`; `run_steps(steps: Sequence[tuple[str, Callable[[], list[Result]]]], cleanup: Callable[[], list[Result]]) -> list[Result]`; `redact(text: str, secrets: Iterable[str]) -> str`; `results_markdown(results) -> str`; `LOCAL_ORDER`; `class Local(base, env, session_factory, *, url_map=None)`; `main(argv=None, *, env=None, session_factory=requests.Session, harness_factory=None, out=sys.stdout, err=sys.stderr) -> int` (`--local`, `--base`, `--out`; V272-43b adds `--live`).

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_self_attack.py`:

```python
"""V272-43 (spec § Final step): scripts/ops/self_attack.py -- the probe engine
and the local mutating pass. No network: sessions and harnesses are fakes."""
import importlib.util
import sys
import types
from pathlib import Path

import pytest
from werkzeug.routing import Map, Rule

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import api_auth  # noqa: E402

_SPEC = importlib.util.spec_from_file_location("self_attack", ROOT / "scripts" / "ops" / "self_attack.py")
self_attack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(self_attack)
Probe, Result = self_attack.Probe, self_attack.Result
SECRET = b"12345678901234567890"


class FakeHttp:
    def __init__(self, status):
        self.status, self.headers, self.calls = status, {}, []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url))
        return types.SimpleNamespace(status_code=self.status, headers={})


def _result(name, passed=True, observed="403"):
    return Result(Probe(name, "local", "GET /x", "403"), observed, passed)


def test_mutating_routes_fill_converters_and_skip_reads():
    url_map = Map([
        Rule("/api/v1/a", methods=["GET"], endpoint="a"),
        Rule("/api/v1/a", methods=["POST"], endpoint="a_post"),
        Rule("/api/v1/users/<int:user_id>", methods=["PATCH", "DELETE"], endpoint="u"),
        Rule("/api/v1/jobs/<name>/run", methods=["PUT"], endpoint="j"),
        Rule("/app/<path:filename>", methods=["GET"], endpoint="asset"),
    ])
    assert self_attack.mutating_routes(url_map) == [
        ("POST", "/api/v1/a"), ("PUT", "/api/v1/jobs/x/run"),
        ("DELETE", "/api/v1/users/1"), ("PATCH", "/api/v1/users/1")]


def test_get_routes_match_whole_segments_and_skip_converters():
    url_map = Map([
        Rule("/api/v1/system/tokens", methods=["GET", "POST"], endpoint="t"),
        Rule("/api/v1/system/tokens/<int:token_id>", methods=["GET"], endpoint="td"),
        Rule("/api/v1/systematic", methods=["GET"], endpoint="s"),
        Rule("/api/v1/users", methods=["GET"], endpoint="u"),
        Rule("/api/v1/users/x", methods=["POST"], endpoint="ux"),
    ])
    assert self_attack.get_routes(url_map, ("/api/v1/system", "/api/v1/users")) == [
        "/api/v1/system/tokens", "/api/v1/users"]


def test_wrong_codes_never_hit_the_valid_window():
    now = 1_700_000_000.0
    valid = {api_auth.totp_code(SECRET, int(now // 30) + d) for d in (-1, 0, 1)}
    codes = self_attack.wrong_codes(SECRET, now, 6)
    assert len(set(codes)) == 6 and all(len(c) == 6 and c.isdigit() for c in codes)
    assert not valid & set(codes)


def test_wrong_codes_step_over_a_colliding_candidate(monkeypatch):
    monkeypatch.setattr(self_attack.api_auth, "totp_code", lambda secret, step, digits=6: "000000")
    assert self_attack.wrong_codes(SECRET, 0.0, 2) == ["000001", "000002"]


def test_next_code_waits_for_a_later_step():
    clock = [59.0]
    step, code = self_attack.next_code(SECRET, 1, now=lambda: clock[0],
                                       sleep=lambda s: clock.__setitem__(0, clock[0] + s))
    assert step == 2 and code == api_auth.totp_code(SECRET, 2) and clock[0] >= 60


def test_sweep_names_the_routes_that_answered_otherwise():
    status = {("POST", "/a"): 403, ("PUT", "/b"): 200}
    bad = self_attack.sweep("viewer writes", "local", "viewer", list(status), lambda m, p: status[(m, p)])
    assert not bad.passed and "200 PUT /b" in bad.observed and bad.probe.expected == "403 on all 2"
    good = self_attack.sweep("viewer writes", "local", "viewer", list(status), lambda m, p: 403)
    assert good.passed and good.observed == "403 x2"


def test_run_steps_turn_an_error_into_a_failure_and_always_clean_up():
    calls = []

    def ok():
        calls.append("ok")
        return [_result("a")]

    def boom():
        calls.append("boom")
        raise RuntimeError("detail that must not leak")

    def cleanup():
        calls.append("cleanup")
        raise OSError("cleanup broke")

    results = self_attack.run_steps([("a", ok), ("b", boom), ("c", ok)], cleanup)
    assert calls == ["ok", "boom", "ok", "cleanup"]
    assert [(r.probe.name, r.passed) for r in results] == [("a", True), ("b", False), ("a", True), ("cleanup", False)]
    assert results[1].observed == "error: RuntimeError" and results[3].observed == "error: OSError"


def test_results_markdown_escapes_pipes_and_marks_failures():
    lines = self_attack.results_markdown([
        Result(Probe("p|q", "local", "GET /a", "403"), "403", True),
        Result(Probe("r", "live", "GET /b", "200"), "500", False)]).splitlines()
    assert lines[0] == self_attack.RESULTS_HEADER and lines[1].startswith("|---")
    assert lines[2] == "| p\\|q | local | GET /a | 403 | 403 | pass |"
    assert lines[3] == "| r | live | GET /b | 200 | 500 | FAIL |"


def test_redact_hides_every_secret_and_ignores_empty_ones():
    assert self_attack.redact("a s3cret b tok", ["s3cret", "", "tok"]) == "a *** b ***"


def test_local_refuses_a_non_local_base_before_any_request(capsys):
    def never():
        raise AssertionError("no request may be made")

    rc = self_attack.main(["--local", "--base", "https://bomeo-capital.com"], env={}, session_factory=never)
    assert rc == 2 and "local base" in capsys.readouterr().err


ENV = {"ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": "pw-sentinel-123",
       "SWINGBOT_API_TOKEN": "sb_0123abcd_tok-sentinel"}


def _fake_harness(setup_error=None, failing="lockout"):
    class Fake:
        secrets = ("viewer-sentinel",)
        cleaned = False

        def setup(self):
            if setup_error:
                raise self_attack.SetupError(setup_error)

        def cleanup(self):
            Fake.cleaned = True
            return []

        def __getattr__(self, name):
            leak = "leak pw-sentinel-123 viewer-sentinel sb_0123abcd_tok-sentinel"
            return lambda: [Result(Probe(name, "local", "GET /x", "403"), leak, name != failing)]
    return Fake


def test_main_redacts_every_secret_and_fails_on_a_failed_probe(capsys, tmp_path):
    fake, out = _fake_harness(), tmp_path / "local.md"
    rc = self_attack.main(["--local", "--out", str(out)], env=ENV, harness_factory=lambda *a: fake())
    text = capsys.readouterr().out + out.read_text(encoding="utf-8")
    assert rc == 1 and fake.cleaned and "FAIL lockout" in text and "***" in text
    for secret in ("pw-sentinel-123", "viewer-sentinel", "tok-sentinel"):
        assert secret not in text


def test_a_setup_error_exits_2_and_still_cleans_up(capsys):
    fake = _fake_harness(setup_error="no ADMIN_TOTP_KEY locally")
    rc = self_attack.main(["--local"], env=ENV, harness_factory=lambda *a: fake())
    assert rc == 2 and fake.cleaned and "no ADMIN_TOTP_KEY locally" in capsys.readouterr().err


def test_brute_force_runs_last_and_every_step_exists():
    assert self_attack.LOCAL_ORDER[-2:] == ("totp_bruteforce", "lockout")
    for name in self_attack.LOCAL_ORDER:
        assert callable(getattr(self_attack.Local, name)), name


def test_the_routes_step_sweeps_the_viewer_and_both_token_scopes():
    url_map = Map([Rule("/api/v1/x", methods=["POST"], endpoint="x"),
                   Rule("/api/v1/session", methods=["POST"], endpoint="s")])
    made = []

    def factory():
        made.append(FakeHttp(403))
        return made[-1]

    local = self_attack.Local("http://127.0.0.1:1234", {}, factory, url_map=url_map)
    local.viewer, local.tokens = FakeHttp(403), {"read": "t-read", "admin": "t-admin"}
    assert [r.passed for r in local.routes()] == [True, True, True]
    assert local.viewer.calls == [("POST", "http://127.0.0.1:1234/api/v1/x")]
    assert sorted(h.headers["Authorization"] for h in made) == ["Bearer t-admin", "Bearer t-read"]
    assert all(len(h.calls) == 2 for h in made)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_self_attack.py`
Expected: FAIL at import — no `scripts/ops/self_attack.py`.

- [ ] **Step 3: Write `scripts/ops/self_attack.py`**

Docstring: the spec paragraph in short; "`--local` runs mutating and brute-force probes against a local instance only (`api_auth.is_local`), built from `.env` values; `--live` (V272-43b) is read-only. Credentials come from the main checkout's `.env` inside the script; every line printed or written passes through `redact`." Preamble: `sys.path.insert(0, <this directory>)`, then `import api_auth`, `import admin_browser_probe` (both stdlib-only); `import requests`. Import `swingbot.admin.access` / `security_headers` / `app` lazily inside functions (a `--live` run on a machine without the local config must still start).

Pure helpers (bodies the tests pin; these two are not obvious):

```python
_CONVERTER = re.compile(r"<(?:(\w+)(?:\([^)]*\))?:)?\w+>")
_READS = frozenset({"GET", "HEAD", "OPTIONS"})


def _fill(rule: str) -> str:
    return _CONVERTER.sub(lambda m: "1" if m.group(1) == "int" else "x", rule)


def wrong_codes(secret: bytes, now: float, n: int) -> list[str]:
    step = int(now // 30)
    valid = {api_auth.totp_code(secret, step + d) for d in (-1, 0, 1)}
    out, candidate = [], 0
    while len(out) < n:
        code = f"{candidate:06d}"
        if code not in valid:
            out.append(code)
        candidate += 1
    return out
```

`mutating_routes`: every `(method, _fill(rule.rule))` for `rule in url_map.iter_rules()` and `method in rule.methods - _READS`, sorted by `(path, method)`. `get_routes`: `rule.rule` for rules with `"GET" in rule.methods`, no `<`, and on a segment boundary under a prefix (`path == p or path.startswith(p + "/")`), sorted, de-duplicated. `next_code`: loop `step = int(now() // 30)`; when `step > after_step` return `(step, api_auth.totp_code(secret, step))`, else `sleep(30 - now() % 30 + 0.5)`. `sweep`: `expected = f"{expected} on all {len(routes)}"`; observed `f"{expected} x{n}"` when every status matches, else `f"{matched} x{k}; " + "; ".join(f"{status} {method} {path}" ...)` for the first five misses; `request = f"{len(routes)} mutating routes as {who}"`. `run_steps`: each step's results extended; an exception → `Result(Probe(name, "local", "(step)", "no error"), f"error: {type(exc).__name__}", False)` (never `str(exc)`); cleanup in `finally`, its exception likewise named `cleanup`. `redact`: replace each non-empty secret with `***`. `results_markdown`: header, `|---|---|---|---|---|---|`, one row per result, `|` in any cell written `\|`, last cell `pass`/`FAIL`.

`LOCAL_ORDER = ("routes", "token_scope", "basic", "too_large", "skipped_step", "replay", "stale_marker", "availability", "totp_bruteforce", "lockout")`; `STALE_WAIT_S = 305` (`session.PENDING_TTL_S` 300 + 5).

`class Local` — attributes: `base`, `env`, `session_factory`, `url_map`, `admin` / `viewer` (sessions), `tokens: dict[str, str]` (scope → token), `token_ids: list[int]`, `viewer_id: int | None`, `secret: bytes | None`, `last_step: int`, `own_totp: bool`, `secrets: list[str]` (the admin password, the viewer password, both tokens — `main` redacts them). `_map()` returns `url_map` or `swingbot.admin.app.app.url_map`; `_send(http, method, path, **kw) -> response` (`timeout=10`, `allow_redirects=False`, `json={}` for writes unless given); `_bearer(scope)` = a new `session_factory()` whose `headers` get `api_auth.bearer_headers({"SWINGBOT_API_TOKEN": token})`; `_password_step(http) -> response` posts the `.env` username and password. Every method returns `list[Result]` with `target="local"`:

| Method | Requests (in order) | Expected (`passed` when met) |
|---|---|---|
| `setup` | `ADMIN_USERNAME`/`ADMIN_PASSWORD` missing → `SetupError`; admin password step (with `{"step": "totp"}`: `secret = base64.b32decode(ADMIN_TOTP_SEED_DEV)` and its current code, no seed → `SetupError`); `GET /api/v1/session` not `authenticated` → `SetupError("sign-in did not stick: set ADMIN_COOKIE_SECURE=false in the local .env (plain HTTP)")`; `GET /system/security`: `key_available` false → `SetupError("no ADMIN_TOTP_KEY locally: python scripts/ops/rotate_totp_key.py --env-path .env")`; not enrolled → `enrol`, `confirm` with the current code (codes discarded unseen), `own_totp=True`; `POST /api/v1/users` `selfattack<6 hex>` / `secrets.token_urlsafe(18)` → 201, viewer password step → 200; two tokens `self-attack read` / `self-attack admin`, `expires_days: 1` → 201 | raises `SetupError` (no results) on any refusal |
| `routes` | `sweep` of `mutating_routes(_map())` as the viewer (minus `access.EXEMPT_PATHS`), then with the `read` and the `admin` token | `403` on every route, three results |
| `token_scope` | `admin` token: GET each of `get_routes(_map(), access.TOKEN_NEVER)` except `access.SESSION_PATH`; `admin` token GET `/api/v1/system/scan`; `read` token GET `/api/v1/system/tokens` | `403` sweep; `200`; `403` |
| `basic` | cookie-less session, `Authorization: Basic <base64 user:password>` of the real `.env` admin: GET `/api/v1/system/scan`, GET `/api/v1/events` (`stream=True`, closed at once) | `401` each |
| `too_large` | POST `/api/v1/session`, body `MAX_BODY_BYTES + 1` bytes, `Content-Type: application/json` | `413`, error code `too_large` |
| `skipped_step` | new session: password step → `{"step": "totp"}`; then GET `/api/v1/system/scan`; GET `/api/v1/session` | `401`; `authenticated` false |
| `replay` | admin: password step + `next_code(secret, last_step)` → 200, `last_step` = that step; new session: password step + the same code | `400 totp_invalid` |
| `stale_marker` | new session: password step; print `waiting 305 s for the pending marker to expire`; `sleep(STALE_WAIT_S)`; a fresh `next_code` | `400 totp_expired` |
| `availability` | viewer opens `GET /api/v1/events` (`stream=True`) until a non-200, at most 10; while they are open the admin GETs `/api/v1/system/scan` (`timeout=5`); viewer GETs `/api/v1/system/scan` until a 429, at most `ADMIN_REQUEST_BUDGET` (`.env`, default 600) + 50; the admin GETs it again; close every stream | `200 x<ADMIN_VIEWER_SSE_MAX>` then `429`; `200`; `429` with `Retry-After`; `200` |
| `totp_bruteforce` | new session: password step, then `wrong_codes(secret, time.time(), 6)` one by one, stop at the first 429 | only `400` before a `429 rate_limited` within 6 |
| `lockout` | new session: 6 wrong passwords `wrong-<i>-<4 hex>`, stop at the first 429 | only `401` before a `429` within 6 |
| `cleanup` | admin session: `DELETE /system/tokens/<id>` each; `DELETE /users/<viewer_id>`; `own_totp` → `subprocess.run([sys.executable, "scripts/ops/reset_admin_totp.py", "--yes"], cwd=<main checkout = default_env_path().parent>, capture_output=True, text=True)` | `200` each; `200`/`204`; exit 0 with `ok` |

Each `Result.observed` is built from status codes, error codes and counts only — never a response body, a header value or an exception's text. Keep every function under complexity 10 (split a step into helpers before it grows).

`main`: argparse — `--local` (required in this task), `--base` (default `http://127.0.0.1:1234`), `--out PATH`. `env = env if env is not None else admin_browser_probe.load_env(admin_browser_probe.default_env_path())`. A `--base` that `api_auth.is_local` rejects → stderr `self_attack: refusing: --local runs mutating probes and needs a local base`, return 2, no request. `harness = (harness_factory or Local)(args.base, env, session_factory)`; `secrets = [env.get(k, "") for k in ("ADMIN_PASSWORD", "SWINGBOT_API_TOKEN", "ADMIN_TOTP_SEED_DEV")] + list(harness.secrets)` — read `harness.secrets` again after setup. `setup()` raising `SetupError` → `run_steps([], harness.cleanup)`, stderr `self_attack: cannot start: <message>` (redacted), return 2. Else `results = run_steps([(n, getattr(harness, n)) for n in LOCAL_ORDER], harness.cleanup)`; print `PASS <name>` or `FAIL <name>: <observed>` per result, then `self_attack: <passed>/<total> passed`, all through `redact`; `--out` writes `results_markdown(results)` (redacted). Return 0 when every result passed, else 1.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_self_attack.py
python scripts/dev/complexity_gate.py
python scripts/ops/self_attack.py --local --base https://bomeo-capital.com; echo "exit=$?"
```

Expected: PASS; the gate clean; the refusal line and `exit=2` (nothing sent).

- [ ] **Step 5: Commit (worktree)**

```bash
git -C "$WT" add scripts/ops/self_attack.py tests/scripts/test_self_attack.py
git -C "$WT" commit -m "feat(v272): self-attack script with the local mutating pass (V272-43)"
```

### Task V272-43b: Self-attack — the live read-only pass, both runs, the spec's Results

**Model:** opus — the live half touches production (read-only by construction, which the tests must prove), the local half needs a correctly built local instance, and any FAIL is a finding to stop on, not to paper over.

(Split from V272-43 at write time, 20 KB cap.)

**Files:**
- Modify: `scripts/ops/self_attack.py` (created by V272-43: `Live`, `LIVE_ORDER`, `LIVE_EVENTS`, `WATCHED_TABLES`, pure helpers, `--live`)
- Modify: `tests/scripts/test_self_attack.py` (created by V272-43; tests appended)
- Modify: `docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md` (`## Results` only)

**Interfaces:**
- Consumes: V272-43's `Probe`, `Result`, `SetupError`, `get_routes`, `sweep`, `run_steps`, `redact`, `results_markdown`, `RESULTS_HEADER`, `main`; `security_headers.STATIC_HEADERS`, `security_headers.CSP` (V272-4, enforce since V272-21b); `access.ADMIN_ONLY_PREFIXES`, `VIEWER_GET_ALLOWLIST`, `TOKEN_NEVER`, `SESSION_PATH`; the `laptop-scripts` read token in the local `.env` (V272-42b); `bash scripts/ops/ssh-hetzner.sh` (main checkout, uncommitted); Playwright's sync API (as `admin_browser_probe.py`).
- Produces: `self_attack.Live(base, env, session_factory, *, url_map=None, remote=None, cookie_reader=None)`; `LIVE_ORDER`; `header_findings(headers: Mapping[str, str], kind: str, *, static=None, csp=None) -> list[str]`; `counts_sql(tables) -> str`; `parse_rows(output: str) -> list[list[str]]`; `count_drift(before: Mapping[str, int], after: Mapping[str, int]) -> list[str]`; `unexpected_events(rows) -> list[str]`; `main` with `--local | --live` (one required). The spec's `## Results`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_self_attack.py`:

```python
# --- the live read-only pass (V272-43b) ------------------------------------------------

STATIC = {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"}
CSP = "default-src 'self'"
SPEC = ROOT / "docs" / "superpowers" / "specs" / "2026-12-11-v272-security-hardening-design.md"


def test_header_findings_name_missing_and_differing_headers_never_values():
    good = {**STATIC, "Content-Security-Policy": CSP, "Cache-Control": "no-store"}
    assert self_attack.header_findings(good, "api", static=STATIC, csp=CSP) == []
    assert self_attack.header_findings({**good, "Cache-Control": "max-age=60"}, "asset", static=STATIC, csp=CSP) == []
    bad = {"X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy-Report-Only": CSP}
    assert self_attack.header_findings(bad, "api", static=STATIC, csp=CSP) == [
        "X-Frame-Options: differs", "X-Content-Type-Options: missing",
        "Content-Security-Policy: missing", "CSP still report-only", "Cache-Control: no-store missing"]


def test_counts_sql_parse_rows_and_drift():
    assert self_attack.counts_sql(["a", "b"]) == "select 'a', count(*) from a union all select 'b', count(*) from b"
    assert self_attack.parse_rows("a|3\r\n\nb|0\n") == [["a", "3"], ["b", "0"]]
    assert self_attack.count_drift({"a": 3, "b": 0}, {"a": 3, "b": 1}) == ["b 0->1"]
    assert self_attack.count_drift({"a": 3}, {"a": 3}) == []


def test_only_expected_security_events_pass():
    rows = [["token_use", "ok", "2"], ["totp", "ok", "1"], ["login", "fail", "1"]]
    assert self_attack.unexpected_events(rows) == ["login fail x1"]


def test_the_live_pass_needs_both_tokens():
    live = self_attack.Live("https://example.test", {"SWINGBOT_API_TOKEN": "r"}, lambda: FakeHttp(200))
    with pytest.raises(self_attack.SetupError, match="SELF_ATTACK_ADMIN_TOKEN"):
        live.setup()


def test_the_live_pass_sends_only_reads():
    methods = []

    class Http(FakeHttp):
        def request(self, method, url, **kwargs):
            methods.append(method)
            return types.SimpleNamespace(status_code=200, headers={}, json=lambda: {},
                                         text='<script src="main-abc.js" type="module"></script>')

    url_map = Map([Rule("/api/v1/system/tokens", methods=["GET", "POST"], endpoint="t"),
                   Rule("/api/v1/jobs", methods=["GET", "DELETE"], endpoint="j")])
    cookies = [{"name": "session", "secure": True, "httpOnly": True}]
    live = self_attack.Live("https://example.test", {"SWINGBOT_API_TOKEN": "r", "SELF_ATTACK_ADMIN_TOKEN": "a"},
                            lambda: Http(200), url_map=url_map, remote=lambda sql: "", cookie_reader=lambda base: cookies)
    live.setup()
    results = self_attack.run_steps([(n, getattr(live, n)) for n in self_attack.LIVE_ORDER], live.cleanup)
    assert results and methods and set(methods) <= {"GET", "HEAD"}
    assert next(r for r in results if r.probe.name == "cookie flags").passed
    assert all(r.probe.target == "live" for r in results)


def test_local_and_live_are_exclusive():
    with pytest.raises(SystemExit):
        self_attack.main(["--local", "--live"], env={})


def test_the_spec_results_hold_both_passes_without_a_failure():
    results = SPEC.read_text(encoding="utf-8").split("\n## Results", 1)[1].split("\n## ", 1)[0]
    assert results.count(self_attack.RESULTS_HEADER) == 2
    rows = [line for line in results.splitlines()
            if line.startswith("| ") and line != self_attack.RESULTS_HEADER]
    assert any(" | local | " in r for r in rows) and any(" | live | " in r for r in rows)
    assert all(r.endswith("| pass |") for r in rows), [r for r in rows if not r.endswith("| pass |")]
    assert "Secret scan:" in results and "VM audit:" in results
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_self_attack.py`
Expected: the new tests FAIL (`AttributeError` on `header_findings`, `Live`, …; the spec test on the placeholder `## Results`); V272-43's tests PASS.

- [ ] **Step 3: Add the live pass to `scripts/ops/self_attack.py`**

Pure helpers: `header_findings` — for each `static` item (default `security_headers.STATIC_HEADERS`) in order, `"<name>: missing"` or `"<name>: differs"`; then `Content-Security-Policy` against `csp` (default `security_headers.CSP`) the same way; `"CSP still report-only"` when `Content-Security-Policy-Report-Only` is present; for `kind == "api"`, `"Cache-Control: no-store missing"` unless `no-store` is in `Cache-Control`. Names only, never a value. `counts_sql`, `parse_rows` (strip `\r`, skip blank lines, split on `|`), `count_drift` (sorted union of tables, `"<t> <before>-><after>"` where they differ), `unexpected_events` (`"<kind> <outcome> x<count>"` for each row whose `(kind, outcome)` is not in `LIVE_EVENTS`) as the tests pin.

```python
LIVE_ORDER = ("headers", "anonymous", "token_reads", "admin_only", "basic", "cookie", "cleanup_check")
LIVE_EVENTS = frozenset({("token_use", "ok"), ("login", "totp_required"), ("login", "ok"), ("totp", "ok")})
WATCHED_TABLES = ("admin_users", "settings_audit", "ui_preferences", "admin_jobs", "api_tokens",
                  "admin_totp", "bot_restart_requests", "admin_session_epoch")
ADMIN_TOKEN_KEY = "SELF_ATTACK_ADMIN_TOKEN"
```

`class Live` — every request goes through one `_get(http, path, **kw)` that calls `http.request("GET", base + path, timeout=20, allow_redirects=False, **kw)`; nothing else sends. `remote` defaults to `_ssh_psql(sql) -> str` (`subprocess.run(["bash", "scripts/ops/ssh-hetzner.sh", f"cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -F '|' -c \"{sql}\""], cwd=<main checkout>, capture_output=True, text=True, timeout=120, check=True).stdout`); `cookie_reader` defaults to `_browser_cookies(base) -> list[dict]`: Playwright `chromium.launch(headless=False)`, `page.goto(base + "/app/")`, print `self_attack: sign in in the browser window (password + code); waiting up to 300 s`, poll `context.request.get(base + "/api/v1/session")` every 3 s until `authenticated`, read `context.cookies()`, sign out with `context.request.delete(base + "/api/v1/session")`, close; on timeout return `[]`. Methods (`target="live"`):

| Method | Requests | Expected |
|---|---|---|
| `setup` | `SWINGBOT_API_TOKEN` and `SELF_ATTACK_ADMIN_TOKEN` from `.env`, each missing → `SetupError("<KEY> missing from .env")`; `secrets` = both; `started` = now (UTC); `before` = counts of `WATCHED_TABLES` via `remote(counts_sql(...))` | — |
| `headers` | anonymous GET `/`, `/app/`, `/api/v1/session`, and the first `src="…\.js"` in `/app/`'s HTML | `header_findings` empty for each (`html`, `html`, `api`, `asset`); four results; no script found → a failed `asset` result |
| `anonymous` | GET `/api/v1/system/scan` | `401` |
| `token_reads` | `read`: GET `/api/v1/system/scan`, GET `/api/v1/session` (`authenticated` true, `role` `viewer`), GET `/api/v1/system/tokens`; `admin`: `sweep` of GET `get_routes(url_map, TOKEN_NEVER)` minus `SESSION_PATH`, GET `/api/v1/system/scan` | `200`; `200` + viewer; `403`; `403` on all; `200` |
| `admin_only` | `read` token: `sweep` of GET `get_routes(url_map, ADMIN_ONLY_PREFIXES)` minus `VIEWER_GET_ALLOWLIST` | `403` on all |
| `basic` | `Authorization: Basic` of `self-attack:not-a-password`, GET `/api/v1/system/scan` | `401` |
| `cookie` | `cookie_reader(base)`; the cookie named `session` | probe `cookie flags`: `secure` and `httpOnly` both true |
| `cleanup_check` | `after` counts; `remote` of `select kind, outcome, count(*) from security_events where ts >= '<started iso>' group by 1, 2` | `count_drift` empty; `unexpected_events` empty |
| `cleanup` | nothing to undo (the partner revokes the admin token) | `[]` |

`main`: `--local` / `--live` become a required mutually exclusive group; `--base` defaults to `http://127.0.0.1:1234` (local) or `https://bomeo-capital.com` (live); live picks `Live` and `LIVE_ORDER`, local stays as V272-43 wrote it (the `is_local` refusal applies to `--local` only). Every function under complexity 10.

- [ ] **Step 4: Run the tests (the spec test still fails until Step 7)**

```bash
python scripts/dev/testrun.py file tests/scripts/test_self_attack.py
python scripts/dev/complexity_gate.py
```

Expected: everything PASSES except `test_the_spec_results_hold_both_passes_without_a_failure`; the gate clean.

- [ ] **Step 5: The local pass**

The partner prepares the **main checkout's** `.env` (Claude never reads values out): `ADMIN_ENV=development`, `ADMIN_COOKIE_SECURE=false`, `ADMIN_USERNAME` and a real `ADMIN_PASSWORD` (never `admin`/`admin`; CLAUDE.md). Then, in the main checkout (which carries cut D since V272-42):

```bash
python -m alembic current; python -m alembic heads        # equal; else: python -m alembic upgrade head (the local database only)
python scripts/ops/rotate_totp_key.py --env-path .env      # only if ADMIN_TOTP_KEY is empty locally; prints ok
python admin_ui.py > "$S/local_admin.log" 2>&1 &           # Windows: Flask on 127.0.0.1:1234
sleep 15; curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:1234/app/
python "$WT/scripts/ops/self_attack.py" --local --out "$S/self_attack_local.md"; echo "exit=$?"
```

Expected: `200` from `/app/`; one `PASS` line per result, `self_attack: N/N passed`, `exit=0` (about seven minutes: the stale-marker wait is 305 s). Stop the local admin afterwards (by its PID only); its in-process limiters stay locked for 15 minutes otherwise. A `cannot start` line names the missing local setting. **Any `FAIL`: stop and report it to the controller with the redacted line** — a fix is its own task, and this task resumes after it.

- [ ] **Step 6: The live pass (read-only; go-ahead)**

Ask the partner for the go-ahead. The partner mints an **admin** token `self-attack-live` (1 day) in System → Security and adds it to the main checkout's `.env` as `SELF_ATTACK_ADMIN_TOKEN=<token>`. Then:

```bash
python "$WT/scripts/ops/self_attack.py" --live --out "$S/self_attack_live.md"; echo "exit=$?"
```

When the browser window opens, the partner signs in (password + code); the script reads only the cookie flags and signs that window out (a sign-in ends the partner's other admin sessions: C5). Expected: all `PASS`, `exit=0`. Afterwards the partner revokes `self-attack-live` in System → Security and deletes the `SELF_ATTACK_ADMIN_TOKEN` line. A `FAIL`: as in Step 5. A `cleanup_check` drift that someone else's activity explains (a viewer signed in meanwhile): re-run once and say so.

- [ ] **Step 7: Write the spec's `## Results`**

Replace the placeholder paragraph under `## Results` in the spec with:

```markdown
Filled by the self-attack pass (V272-43b), one row per probe; tokens, passwords and codes never appear.

### Local pass — <YYYY-MM-DD>, local instance from `.env` (`ADMIN_ENV=development`)

<the table from $S/self_attack_local.md>

### Live pass — <YYYY-MM-DD>, https://bomeo-capital.com, read-only

<the table from $S/self_attack_live.md>

### Secret scan and VM audit

- **Secret scan:** <N> findings (`docs/security/2026-12-secret-scan.md`); every live one rotated (`docs/security/rotation.md`, rows 1–9 and extras).
- **VM audit:** <the audit outcome line from the same doc's checklist>.
```

Leave `## Panel review` below it untouched.

- [ ] **Step 8: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_self_attack.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
```

Expected: PASS, the spec test included.

- [ ] **Step 9: Commit (worktree)**

```bash
git -C "$WT" add scripts/ops/self_attack.py tests/scripts/test_self_attack.py docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md
git -C "$WT" commit -m "feat(v272): self-attack live read-only pass; both passes green, spec Results filled (V272-43b)"
```

### Task V272-44: Docs, known traps, the skills that cite the old auth, and the Codex mirror

**Model:** haiku — exact text replacements and two new doc sections whose wording this task fixes; a doc test pins each, and `sync_codex.py` regenerates the mirror.

**Files:**
- Modify: `CLAUDE.md` (lines 25 and 26 in place; the file stays at 199 lines)
- Modify: `AGENTS.md` (the config sentence ~:95; the browser paragraph ~:282-288)
- Modify: `docs/claude/skills-tools.md` (the "Driving a browser" bullet ~:56-75 and its later login sentence ~:86-88)
- Modify: `docs/claude/known-traps.md` (one bullet in `## Measured-empty tables`; new last section)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (§ 3 sentence ~:115-117; new `## Security (v272)` section directly before `## Accessing the admin UI`)
- Modify: `.claude/skills/replicate-prod-db/SKILL.md` (Step 3: roles after every run — index Handoff, part 1's unowned gap)
- Modify: `.claude/skills/prod-incident/SKILL.md` (:35), `.claude/skills/deploy/SKILL.md` (:16-19), `.claude/skills/staff-engineer/SKILL.md` (:27)
- Regenerate: `.agents/skills/{replicate-prod-db,prod-incident,deploy,staff-engineer}/SKILL.md` (`python scripts/dev/sync_codex.py`)
- Also modify: `tests/hooks/test_security_docs.py` (created by V272-16; doc tests appended)

**Interfaces:**
- Consumes (names the docs cite, all shipped by earlier tasks): `SWINGBOT_API_TOKEN`, `ADMIN_TOTP_SEED_DEV`, `scripts/ops/api_auth.py`, `frontend/scripts/auth-lib.mjs` (V272-37/37b); `access.TOKEN_ADMIN_ALLOW`, `TOKEN_NEVER` (V272-35); `set_admin_password.py` (V272-25), `reset_admin_totp.py`, `rotate_totp_key.py` (V272-32b); `admin_session_epoch` (V272-33); `swing-restart-watcher.service`, `scripts/ops/restart_watcher.py`, `logs/restart-watcher.log` (V272-11/11b); `apply_db_roles.py`, `grants.WRITERS`, `tests/db/test_role_grants.py` (V272-3/3b/3c); `tests/infra/test_compose_security.py::HOST_MOUNTS` (V272-13); `deploy/deploy.sh --ensure-ownership` (V272-14b); `/usr/local/lib/swing-bot/ci_entry.sh` (V272-19b); `scripts/dev/csp_bundle_check.py` (V272-5b); `scripts/dev/swing_db.py::local_url`; `docs/security/rotation.md` § API tokens (V272-42b).
- Produces: docs only.

- [ ] **Step 1: Write the failing tests**

Append to `tests/hooks/test_security_docs.py`:

```python
# --- docs follow the auth layer (V272-44) ------------------------------------------------

OLD_LOGIN = {
    "CLAUDE.md": "Log in (bomeo-capital.com or a local instance) with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD`",
    "AGENTS.md": "Log in to bomeo-capital.com or a local testing instance with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD`",
    "docs/claude/skills-tools.md": "for bomeo-capital.com and for a local testing instance alike",
    ".claude/skills/prod-incident/SKILL.md": "logged in with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` loaded inside the script",
}
OLD_SIGHUP = ("hot-reloaded via SIGHUP", "hot-reloaded by SIGHUP", "hot-reloads into the running bot via `SIGHUP`",
              "survives the SIGHUP hot reload")


def _flat(rel):
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("rel", sorted(OLD_LOGIN))
def test_live_site_scripts_use_the_api_token(rel):
    text = _flat(rel)
    assert OLD_LOGIN[rel] not in text and "SWINGBOT_API_TOKEN" in text, rel


@pytest.mark.parametrize("rel", ["CLAUDE.md", "AGENTS.md", ".claude/skills/deploy/SKILL.md",
                                 ".claude/skills/staff-engineer/SKILL.md"])
def test_no_doc_says_settings_reload_by_sighup(rel):
    text = _flat(rel)
    assert not [old for old in OLD_SIGHUP if old in text], rel


def test_replicate_prod_db_applies_the_roles_after_every_run():
    text = _flat(".claude/skills/replicate-prod-db/SKILL.md")
    assert "apply_db_roles" in text and "--no-privileges" in text


def test_known_traps_carry_the_v272_section():
    text = _flat("docs/claude/known-traps.md")
    assert "## Security hardening (v272)" in text
    for name in ("ADMIN_PASSWORD_HASH", "SWINGBOT_API_TOKEN", "TOKEN_ADMIN_ALLOW", "swing-restart-watcher",
                 "grants.WRITERS", "HOST_MOUNTS", "workers", "security_events"):
        assert name in text, name


def test_the_deploy_doc_sets_a_hash_and_names_the_recovery_scripts():
    text = _flat("docs/deploy/DEPLOY_HETZNER.md")
    assert "set `ADMIN_USERNAME`/`ADMIN_PASSWORD` to something real" not in text
    for name in ("## Security (v272)", "set_admin_password.py", "reset_admin_totp.py", "rotate_totp_key.py",
                 "swing-restart-watcher", "ci_entry.sh", "docs/security/rotation.md"):
        assert name in text, name
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: the new tests FAIL (old phrases present, no v272 sections); the earlier ones PASS.

- [ ] **Step 3: `CLAUDE.md` and `AGENTS.md` (line counts unchanged)**

`CLAUDE.md` line 25 becomes `the single config source, hot-reloaded by a 30 s file poll (schema: `swingbot/config.py`).` Line 26 becomes (one line):

```markdown
**Drive bomeo-capital.com (and any browser) with Playwright only**, never claude-in-chrome. **On bomeo-capital.com, scripts and Playwright authenticate with `.env`'s read token `SWINGBOT_API_TOKEN` (a Bearer header; the admin password and its 2FA are the partner's alone, v272); a local instance signs in with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` (`ADMIN_ENV=development`, plus `ADMIN_TOTP_SEED_DEV` if 2FA is enrolled there). Loaded inside the script, never printed or echoed; build any local test instance from those same `.env` values**, never the `admin`/`admin` default. **Partner-allowed (2026-10-21): reading `.env` (and scripts loading it) is fine; never print, echo, log or quote its values.** `skills-tools.md`.
```

`AGENTS.md`: `(`swingbot/config.py`), hot-reloaded by SIGHUP.` → `(`swingbot/config.py`), hot-reloaded by a 30 s file poll.` In the browser paragraph replace from `Log in to bomeo-capital.com or a` through `default.` with:

```markdown
On bomeo-capital.com, authenticate with `.env`'s read token
`SWINGBOT_API_TOKEN` (a Bearer header; it can never write); a local testing
instance signs in with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD`
(`ADMIN_ENV=development`, plus `ADMIN_TOTP_SEED_DEV` with local 2FA). Load
them inside the script, never printed, echoed or passed as arguments; build
any local test instance from those same `.env` values, never the
`admin`/`admin` default.
```

Then `wc -l CLAUDE.md` → `199`.

- [ ] **Step 4: `docs/claude/skills-tools.md`**

In the "Driving a browser" bullet, replace from `**Log in with the credentials in `.env`` through `only when they are missing or refused.` with:

```markdown
**Authenticate from `.env` without exposing it (v272):** on
  bomeo-capital.com with the read API token `SWINGBOT_API_TOKEN`
  (`Authorization: Bearer`; it reads every viewer page and can never write,
  mint tokens or touch 2FA — the admin password and its code are the
  partner's alone); on a local testing instance with
  `ADMIN_USERNAME`/`ADMIN_PASSWORD` (`ADMIN_ENV=development`, plus
  `ADMIN_TOTP_SEED_DEV` when 2FA is enrolled locally). The script loads
  `.env` itself (`process.loadEnvFile('.env')` or equivalent); the values
  never appear in a command line, a log, a screenshot caption, a commit or
  this conversation — never `cat`/`grep`/`echo` them, never pass them as CLI
  arguments, never write them to another file. **A local testing instance
  you spawn (`admin_ui.py`, `docker compose`, `ng serve` + API) is built and
  started with those same `.env` values**, so the `admin`/`admin` default is
  never what it runs on. `browse.mjs` does this through
  `frontend/scripts/auth-lib.mjs` (`authorise`): a token wins whenever it is
  set; without one it signs in to a local base only, one attempt (the login
  limiter counts failures). Python scripts use `scripts/ops/api_auth.py` the
  same way. Token names, scopes and expiry dates: `docs/security/rotation.md`
  § API tokens.
```

Later in the bullet, `login (`ADMIN_USERNAME`/`ADMIN_PASSWORD` from `.env`, as above)` → `authentication (the token, or a local sign-in, as above)`.

- [ ] **Step 5: `docs/claude/known-traps.md`**

In `## Measured-empty tables` append the bullet:

```markdown
- **v272 tables start empty:** `bot_restart_requests`, `security_events`,
  `api_tokens` and `admin_totp` (until 2FA is enrolled) — empty is a normal
  state, never a fault; screens and tests treat it so.
```

Append as the file's last section:

```markdown
## Security hardening (v272): what the auth layer and the hardened stack forbid

- **The admin password is a hash.** `ADMIN_PASSWORD_HASH` (scrypt), written only by `scripts/ops/set_admin_password.py` (`docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py`; it runs while the admin refuses to start). Production (`ADMIN_ENV` unset or `production`) refuses to start the admin without it, in `admin_ui.py` **and** `admin_wsgi.py`. A plaintext `ADMIN_PASSWORD` is read only with `ADMIN_ENV=development` and an empty hash. Settings, import and export never show or write the internal Fields (`ADMIN_PASSWORD_HASH`, `ADMIN_TOTP_KEY`, `SWINGBOT_API_TOKEN`, the role DB URLs, `ADMIN_ENV`, `ADMIN_COOKIE_SECURE`).
- **Admin 2FA.** The secret is encrypted with `ADMIN_TOTP_KEY` alone (rotating the session secret never touches it); enrolled with no usable key → admin login 503, never password-only. A wrong or expired code answers 400, never 401 (a 401 ends the SPA session). Lost device and codes: `reset_admin_totp.py`; key rotation: `rotate_totp_key.py`.
- **No HTTP Basic anywhere.** Scripts send `SWINGBOT_API_TOKEN` as a Bearer header. `access.TOKEN_ADMIN_ALLOW` is GET/HEAD only — **no token of either scope reaches any write** — and `TOKEN_NEVER` (`/api/v1/session` writes, `/api/v1/system/security*`, `/api/v1/system/tokens`, `/api/v1/users`) is checked first. A test or script that writes signs in with a session (`sign_in_admin`, `logged_in`).
- **One admin session epoch** (`admin_session_epoch`): every admin sign-in, `set_admin_password.py` and `reset_admin_totp.py` bump it and end the admin's other browsers within 5 s (in-process cache).
- **In-process state assumes gunicorn `workers = 1`:** the login and TOTP limiters, the request budget (`ADMIN_REQUEST_BUDGET`, 429 + `Retry-After`), the viewer stream slots, the epoch cache. A second worker silently splits each one.
- **Containers run as uid 10001 with `read_only: true`** (`/tmp` is the only tmpfs). A new write path must be a mount listed in `tests/infra/test_compose_security.py::HOST_MOUNTS`, or it fails at run time, not at build. On the VM `.env` is `10001:<deploy gid>` `0660`, written in place (`helpers._write_in_place`, `scripts/ops/env_set.py`), never by rename; `deploy/deploy.sh --ensure-ownership` repairs the mount sources.
- **No Docker socket, no SIGHUP from the admin.** Restart bot writes a `bot_restart_requests` row; the host unit `swing-restart-watcher.service` (`scripts/ops/restart_watcher.py`, every 15 s, `logs/restart-watcher.log`) restarts the bot, which resolves the row at boot. A Settings save is applied by the bot's 30 s `.env` poll.
- **Least-privilege database roles** (`swingbot_bot`, `swingbot_admin`, `restart_watcher`; empty role URLs fall back to the owner's `DATABASE_URL`). Migrations and `apply_db_roles.py` run as the owner; `deploy.sh` applies roles before every migration. **A new table needs its `grants.WRITERS` row** or the app roles cannot write it; `security_events` is append-only. CI skips DB tests, so grants are proven only by `tests/db/test_role_grants.py` run locally.
- **CSP is enforced** (`script-src 'self'`): no inline script or `onload` handler may reach `index.html` (`theme-boot.js`, `inlineCritical: false`); `scripts/dev/csp_bundle_check.py` scans a build.
- **The CI key is a forced command** (`/usr/local/lib/swing-bot/ci_entry.sh`: `hold-status`, `deploy <image> <db-image>`, `cleanup`). A `deploy.yml` SSH step sends exactly one verb line; anything else exits 1.
```

- [ ] **Step 6: `docs/deploy/DEPLOY_HETZNER.md`**

§ 3: replace `and set `ADMIN_USERNAME`/`ADMIN_PASSWORD` to something real (not the defaults).` with `and `ADMIN_USERNAME`; then set the admin password (stored only as `ADMIN_PASSWORD_HASH`; the admin refuses to start without it) with `docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py`, and enrol 2FA under System → Security after the first sign-in.`

Insert directly before `## Accessing the admin UI`:

````markdown
## Security (v272)

Spec: `docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md`; its "Blast radius and rollback" table is the rollback reference. Secrets rotate per `docs/security/rotation.md` (one row at a time, `.env` in place).

- **Admin sign-in:** password (`ADMIN_PASSWORD_HASH`) plus a 2FA code. Locked out (lost password, device or codes), in the partner's own SSH session:

  ```bash
  cd /opt/swing-bot && docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py   # new password
  cd /opt/swing-bot && docker compose run --rm -it --no-deps admin python scripts/ops/reset_admin_totp.py      # 2FA off; enrol again
  ```

  `ADMIN_TOTP_KEY` rotates with `scripts/ops/rotate_totp_key.py` (rotation row 7). Viewers sign in with a password only.
- **API tokens:** minted and revoked in System → Security (admin session only); read or admin scope, both read-only. The VM's `SWINGBOT_API_TOKEN` feeds the deploy smoke — an expired one fails the deploy with a 401; dates in `docs/security/rotation.md` § API tokens.
- **Restart bot:** a database row plus the host unit `swing-restart-watcher.service` (no Docker socket). Status: `systemctl status swing-restart-watcher`; log: `logs/restart-watcher.log`. A request the watcher never handles ends `expired` after 10 minutes.
- **Containers:** uid 10001, read-only root filesystem. `.env`, `.env.bak`, `data`, `logs`, `exports`, `market_data`, `backups/env` belong to `10001:<deploy gid>`; repair with `sudo bash deploy/deploy.sh --ensure-ownership`. Edit `.env` in place only.
- **Database roles:** `scripts/ops/apply_db_roles.py` (owner) runs before every migration in `deploy.sh`; emptying the role URLs falls back to `DATABASE_URL`.
- **CI:** the CI key is forced to `/usr/local/lib/swing-bot/ci_entry.sh`; if a bad entry locks CI out, recover with the human key through `scripts/ops/ssh-hetzner.sh` and restore `~/.ssh/authorized_keys.bak-v272`.
- **Security log:** System → Logs shows the last 50 `security_events` (sign-ins, 2FA, tokens, setting keys, restarts); pruned after 365 days by `scripts/ops/prune_security_events.py` in `deploy.sh`.
- **SSH tunnel:** `http://localhost:1234` still signs in — browsers accept the `Secure` session cookie on `localhost`.
````

- [ ] **Step 7: The four skills**

`.claude/skills/replicate-prod-db/SKILL.md`, at the end of `## Step 3 — Replicate`:

````markdown
**Roles (v272).** The dump is taken with `--no-owner --no-privileges`, so the
replica carries no grants. After every run, apply production's roles and
grant matrix to it as its owner (idempotent; one verdict line, never a URL),
from the main checkout:

```bash
python - <<'PY'
import sys
sys.path[:0] = ["scripts/dev", "scripts/ops", "."]
import swing_db  # noqa: E402
from swingbot import config  # noqa: E402
config.MIGRATE_DATABASE_URL = swing_db.local_url("swingbot_prod_replica")
import apply_db_roles  # noqa: E402
raise SystemExit(apply_db_roles.main([]))
PY
docker compose exec -T db psql -U swingbot -d swingbot_prod_replica -Atc "select has_table_privilege('swingbot_admin', 'security_events', 'INSERT')"
```

Expect `apply_db_roles: ok (...)` and `t`. Another target name: pass it to `local_url`.
````

`.claude/skills/prod-incident/SKILL.md` :35-36: `logged in with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` loaded inside the script, never printed.` → `authenticated with `.env`'s read token `SWINGBOT_API_TOKEN` (a Bearer header) loaded inside the script, never printed; admin-only screens need the partner's own sign-in (password + 2FA).`

`.claude/skills/deploy/SKILL.md` :16-19: `A `.env` value hot-reloads into the running bot via `SIGHUP` — no restart,` … `username/password/port need `docker compose restart admin`` → `A `.env` value hot-reloads into the running bot within 30 s (its `.env` poll; the admin sends no SIGHUP since v272) — no restart, no redeploy (DOCKER.md, "How hot reload actually works"). Two values don't: the bot token needs `docker compose restart bot`, and the admin UI's own username/port need `docker compose restart admin`; the admin password and 2FA key are never hand edits (`set_admin_password.py`, `rotate_totp_key.py`, `docs/security/rotation.md`)` — keep the rest of the paragraph.

`.claude/skills/staff-engineer/SKILL.md` :27: `survives the SIGHUP hot reload` → `survives the 30 s `.env` hot reload (no SIGHUP since v272)`.

- [ ] **Step 8: The Codex mirror and the tests**

```bash
python scripts/dev/sync_codex.py
git status --short .agents AGENTS.md
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/hooks/test_guide_closeout_rule.py
```

Expected: the four `.agents/skills/*/SKILL.md` copies regenerated (and nothing else under `.agents`); all PASS (`test_guide_closeout_rule.py` pins CLAUDE.md under 200 lines).

- [ ] **Step 9: Commit (worktree; two scoped commits)**

```bash
git -C "$WT" add CLAUDE.md AGENTS.md docs/claude/skills-tools.md docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md tests/hooks/test_security_docs.py
git -C "$WT" commit -m "docs(v272): token sign-in, known traps and the VM security section (V272-44)"
git -C "$WT" add .claude/skills .agents/skills
git -C "$WT" commit -m "docs(v272): skills cite token auth, the 30 s reload and replica roles; Codex mirror (V272-44)"
```

