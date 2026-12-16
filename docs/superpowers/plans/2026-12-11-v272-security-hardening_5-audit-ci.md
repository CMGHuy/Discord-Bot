# v272 — Security hardening, part 5: secret scan, VM audit, CI hardening

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Spec B1, B3 and B4. B1 scans every branch and tag ever pushed for secrets and
writes the findings into `docs/security/2026-12-secret-scan.md`; the rotation
itself is V272-23 (part 6). B3 audits the VM read-only, then adds what it lacks
(fail2ban for sshd, unattended-upgrades) to `hetzner-setup.sh` and, with the
partner's go-ahead, to the live VM. B4 makes every workflow read-only by
default and pins every action by commit SHA (V272-18); part 5b
(`_5b-forced-command.md`) puts the CI deploy key behind a forced command: `deploy/ci_entry.sh`, installed outside the checkout, which
accepts exactly three verbs (`hold-status`, `deploy <image> <db-image>`,
`cleanup`) and nothing else, so a stolen CI key can no longer open a shell on
production.

Production in this part: V272-17's audit is read-only (standing permission);
V272-17's fail2ban install (and, in part 5b, V272-19b's forced command) are
changes, run under `mirror-prod`, each waiting for the partner's explicit go-ahead at execution
time. All production access goes through `bash scripts/ops/ssh-hetzner.sh`.

# Phase B1 — Secret scan

### Task V272-16: The secret-scan tool

**Model:** sonnet — one bash tool with an embedded stdlib summariser and its tests; no app code.

**Files:**
- Create: `scripts/ops/secret_scan.sh`
- Create: `tests/hooks/test_security_docs.py` (suite `dev-setup`, which already covers `tests/hooks/`)

**Interfaces:**
- Consumes: `tests/scripts/conftest.py::_working_bash(*paths)` (exists; imported the way `tests/admin_perf/conftest.py` imports from `tests.admin.conftest`).
- Produces: `secret_scan.sh` modes `--work DIR [--repo URL]`, `--summarize REPORT`, `--fingerprints ENVFILE`, `--table FINDINGS --live-fps FPFILE`; exit 2 on a bad mode. `--table` prints rows `| <rule> | `<file>` | `<commit[:12]>` | yes/no | |` or the line `No findings in any branch or tag.` — V272-16b pastes them. `tests/hooks/test_security_docs.py` with the `bash` fixture and `_run(bash, script, *args, **env)` that V272-16b and V272-17 extend. (Split from V272-16 at write time, 20 KB cap: V272-16b runs the scan and writes the doc.)

Spec B1: "`gitleaks detect --log-opts="--all"` (fallback `trufflehog git file://.`) over every branch and tag of a fresh mirror clone. Findings table … (rule, file, first commit, live?, action). **Anything ever pushed is compromised and rotated in B5.** No further history rewrite."

Two choices made here. gitleaks v8.19+ renamed `detect` to `git` (same scanner, `--log-opts=--all` unchanged), so the script calls `gitleaks git`. "Live?" needs a found secret compared with today's `.env` without either being printed: the summariser keeps only a fingerprint (first 8 hex chars of SHA-256) of each found secret and the raw report is deleted; `--fingerprints` hashes every `.env` value (and the password inside every URL value) on the machine that holds it; `--table` marks a finding live when the fingerprints meet.

- [ ] **Step 1: Write the failing tests**

Create `tests/hooks/test_security_docs.py`:

```python
"""v272 spec B1 (doc checks: V272-16b; B3: V272-17): the secret-scan tool and
docs/security/. The tool runs under bash with no Docker: only its summarise /
fingerprint / table modes are exercised here."""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

from tests.scripts.conftest import _working_bash

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCAN = ROOT / "scripts" / "ops" / "secret_scan.sh"
# Built at run time so this file never holds a token-shaped literal (push protection).
FAKE_TOKEN = "ghp_" + "Z9" * 18
FAKE_PASSWORD = "pw-" + "q" * 12


@pytest.fixture
def bash(tmp_path):
    found = _working_bash(SCAN, tmp_path)
    if found is None:
        pytest.skip("no bash that can see both the repo and the tmp dir")
    return found


def _run(bash, script, *args, **env):
    full = {**os.environ, "PYTHON": pathlib.Path(sys.executable).as_posix(), **env}
    return subprocess.run([bash, pathlib.Path(script).as_posix(), *args], env=full,
                          capture_output=True, text=True, timeout=60)


def _fp(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def _gitleaks_report(path):
    items = [
        {"RuleID": "github-pat", "File": "notes.md", "Commit": "b" * 40,
         "Date": "2026-03-02T00:00:00Z", "Secret": FAKE_TOKEN, "Match": FAKE_TOKEN},
        {"RuleID": "github-pat", "File": "notes.md", "Commit": "a" * 40,
         "Date": "2026-03-01T00:00:00Z", "Secret": FAKE_TOKEN, "Match": FAKE_TOKEN},
        {"RuleID": "generic-api-key", "File": "a|b.py", "Commit": "c" * 40,
         "Date": "2026-04-01T00:00:00Z", "Secret": FAKE_PASSWORD, "Match": "k=" + FAKE_PASSWORD},
    ]
    path.write_text(json.dumps(items), encoding="utf-8")
    return path


def _summary(bash, tmp_path):
    proc = _run(bash, SCAN, "--summarize", _gitleaks_report(tmp_path / "raw.json").as_posix())
    assert proc.returncode == 0, proc.stderr
    (tmp_path / "findings.json").write_text(proc.stdout, encoding="utf-8")
    return proc


# --- the tool (V272-16) --------------------------------------------------------

def test_summarize_groups_a_secret_per_file_and_keeps_its_first_commit(bash, tmp_path):
    proc = _summary(bash, tmp_path)
    rows = json.loads(proc.stdout)
    assert [(r["rule"], r["file"], r["first_commit"], r["commits"]) for r in rows] == [
        ("github-pat", "notes.md", "a" * 40, 2), ("generic-api-key", "a|b.py", "c" * 40, 1)]
    assert rows[0]["fp"] == _fp(FAKE_TOKEN) and rows[1]["fp"] == _fp(FAKE_PASSWORD)
    assert FAKE_TOKEN not in proc.stdout + proc.stderr
    assert FAKE_PASSWORD not in proc.stdout + proc.stderr


def test_summarize_reads_trufflehog_json_lines(bash, tmp_path):
    line = {"DetectorName": "Github", "Raw": FAKE_TOKEN, "SourceMetadata": {"Data": {"Git": {
        "commit": "d" * 40, "file": "old/.env", "timestamp": "2026-02-01 10:00:00 +0000"}}}}
    report = tmp_path / "raw.jsonl"
    report.write_text(json.dumps(line) + "\n\n", encoding="utf-8")
    proc = _run(bash, SCAN, "--summarize", report.as_posix())
    rows = json.loads(proc.stdout)
    assert [(r["rule"], r["file"], r["first_commit"]) for r in rows] == [("Github", "old/.env", "d" * 40)]
    assert FAKE_TOKEN not in proc.stdout + proc.stderr


@pytest.mark.parametrize("text", ["[]", ""])
def test_summarize_an_empty_report(bash, tmp_path, text):
    report = tmp_path / "raw.json"
    report.write_text(text, encoding="utf-8")
    proc = _run(bash, SCAN, "--summarize", report.as_posix())
    assert proc.returncode == 0 and json.loads(proc.stdout) == []


def test_fingerprints_hash_values_and_url_passwords_and_print_no_value(bash, tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n\n"
        f"DISCORD_TOKEN='{FAKE_TOKEN}'\n"
        "DEBUG=true\n"
        f"export DATABASE_URL=postgresql+psycopg://swingbot:{FAKE_PASSWORD}@db:5432/swingbot\n",
        encoding="utf-8", newline="\n")
    proc = _run(bash, SCAN, "--fingerprints", env.as_posix())
    lines = proc.stdout.splitlines()
    assert proc.returncode == 0
    assert f"DISCORD_TOKEN {_fp(FAKE_TOKEN)}" in lines
    assert f"DATABASE_URL {_fp(FAKE_PASSWORD)}" in lines
    assert not any(line.startswith("DEBUG ") for line in lines)     # under 8 characters
    assert FAKE_TOKEN not in proc.stdout and FAKE_PASSWORD not in proc.stdout


def test_table_marks_live_by_fingerprint_and_escapes_pipes(bash, tmp_path):
    _summary(bash, tmp_path)
    fps = tmp_path / "live.fps"
    fps.write_text(f"DISCORD_TOKEN {_fp(FAKE_TOKEN)}\n", encoding="utf-8")
    proc = _run(bash, SCAN, "--table", (tmp_path / "findings.json").as_posix(), "--live-fps", fps.as_posix())
    assert proc.stdout.splitlines() == [
        "| github-pat | `notes.md` | `aaaaaaaaaaaa` | yes | |",
        "| generic-api-key | `a\\|b.py` | `cccccccccccc` | no | |",
    ]


def test_table_without_findings_says_so(bash, tmp_path):
    (tmp_path / "findings.json").write_text("[]", encoding="utf-8")
    (tmp_path / "live.fps").write_text("", encoding="utf-8")
    proc = _run(bash, SCAN, "--table", (tmp_path / "findings.json").as_posix(),
                "--live-fps", (tmp_path / "live.fps").as_posix())
    assert proc.stdout.strip() == "No findings in any branch or tag."


@pytest.mark.parametrize("args", [[], ["--nope"], ["--table", "x"], ["--work", "d", "--repo"]])
def test_a_bad_mode_exits_2(bash, args):
    assert _run(bash, SCAN, *args).returncode == 2
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: FAIL — bash exits 127 (`scripts/ops/secret_scan.sh: No such file or directory`).

- [ ] **Step 3: Write `scripts/ops/secret_scan.sh`**

```bash
#!/usr/bin/env bash
# v272 spec B1: full-history secret scan of a fresh mirror clone (every branch,
# tag and GitHub pull ref), plus the fingerprint helpers that decide "Live?".
#
#   bash scripts/ops/secret_scan.sh --work DIR [--repo URL]
#       mirror-clone origin (or URL) into DIR, run gitleaks in Docker (fallback
#       trufflehog), write DIR/findings.json, delete the raw report.
#   bash scripts/ops/secret_scan.sh --summarize REPORT
#       print findings JSON for a gitleaks JSON or trufflehog JSONL report.
#   bash scripts/ops/secret_scan.sh --fingerprints ENVFILE
#       print "KEY fp" per value of 8+ characters (and per URL password).
#   bash scripts/ops/secret_scan.sh --table FINDINGS --live-fps FPFILE
#       print the doc's markdown rows; Live? = yes when a finding's fp is in FPFILE.
#
# A fingerprint is the first 8 hex chars of sha256(value). Nothing here prints
# a secret: the raw report exists only inside DIR (mode 0700) until summarised.
# Runs piped too (`bash -s -- --fingerprints FILE < secret_scan.sh`), so it
# never reads its own path.
set -euo pipefail
GITLEAKS_IMAGE="ghcr.io/gitleaks/gitleaks:v8.30.1"
TRUFFLEHOG_IMAGE="trufflesecurity/trufflehog:3.100.1"
PY="${PYTHON:-$(command -v python3 || command -v python)}"

usage() {
  echo "usage: secret_scan.sh --work DIR [--repo URL] | --summarize REPORT |" \
       "--fingerprints ENVFILE | --table FINDINGS --live-fps FPFILE" >&2
  exit 2
}

py() {
  "$PY" - "$@" <<'PY'
import hashlib, json, pathlib, sys
from urllib.parse import urlsplit


def fp(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def _gitleaks(items):
    for it in items:
        yield it.get("RuleID", "?"), it.get("File", "?"), it.get("Commit", ""), it.get("Date", ""), it.get("Secret", "")


def _trufflehog(lines):
    for line in lines:
        if not line.strip():
            continue
        it = json.loads(line)
        git = it.get("SourceMetadata", {}).get("Data", {}).get("Git", {})
        yield it.get("DetectorName", "?"), git.get("file", "?"), git.get("commit", ""), git.get("timestamp", ""), it.get("Raw", "")


def _rows(path):
    text = pathlib.Path(path).read_text(encoding="utf-8")
    if text.lstrip().startswith("["):
        return _gitleaks(json.loads(text))
    return _trufflehog(text.splitlines())


def summarize(path):
    found = {}
    for rule, file, commit, date, secret in _rows(path):
        key = (rule, file, fp(secret))
        row = found.setdefault(key, {"rule": rule, "file": file, "fp": key[2],
                                     "first_commit": commit, "date": date, "commits": 0})
        row["commits"] += 1
        if date and (not row["date"] or date < row["date"]):
            row["first_commit"], row["date"] = commit, date
    print(json.dumps(sorted(found.values(), key=lambda r: (r["date"], r["rule"], r["file"])), indent=1))


def _values(value):
    yield value
    try:
        password = urlsplit(value).password
    except ValueError:
        password = None
    if password:
        yield password


def fingerprints(path):
    for raw in pathlib.Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        key = key.removeprefix("export ").strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        for candidate in _values(value):
            if len(candidate) >= 8:
                print(f"{key} {fp(candidate)}")


def table(findings, fps_path):
    lines = pathlib.Path(fps_path).read_text(encoding="utf-8").splitlines()
    live = {line.split()[-1] for line in lines if line.strip()}
    rows = json.loads(pathlib.Path(findings).read_text(encoding="utf-8"))
    if not rows:
        print("No findings in any branch or tag.")
    for r in rows:
        file = r["file"].replace("|", "\\|")
        print(f"| {r['rule']} | `{file}` | `{r['first_commit'][:12]}` | {'yes' if r['fp'] in live else 'no'} | |")


def count(findings):
    print(len(json.loads(pathlib.Path(findings).read_text(encoding="utf-8"))))


MODES = {"summarize": summarize, "fingerprints": fingerprints, "table": table, "count": count}
MODES[sys.argv[1]](*sys.argv[2:])
PY
}

docker_path() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s' "$1"; fi
}

scan() {
  local work="$1" repo="$2" mount
  [ -n "$repo" ] || repo="$(git remote get-url origin)"
  mkdir -p "$work" && chmod 700 "$work"
  rm -rf "$work/mirror.git"
  git clone --quiet --mirror "$repo" "$work/mirror.git"
  mount="$(docker_path "$work")"
  # The mirror belongs to this user, not the container's: let git read it.
  local safe=(-e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*')
  if MSYS_NO_PATHCONV=1 docker run --rm "${safe[@]}" -v "$mount:/scan" "$GITLEAKS_IMAGE" \
      git --log-opts=--all --report-format json --report-path /scan/raw.json \
      --exit-code 0 --no-banner /scan/mirror.git > "$work/scanner.log" 2>&1; then
    echo "scanner: gitleaks ($GITLEAKS_IMAGE)"
  else
    echo "gitleaks failed (see $work/scanner.log); falling back to trufflehog" >&2
    MSYS_NO_PATHCONV=1 docker run --rm "${safe[@]}" -v "$mount:/scan" "$TRUFFLEHOG_IMAGE" \
      git file:///scan/mirror.git --bare --json --no-update > "$work/raw.json" 2>> "$work/scanner.log"
    echo "scanner: trufflehog ($TRUFFLEHOG_IMAGE)"
  fi
  py summarize "$work/raw.json" > "$work/findings.json"
  rm -f "$work/raw.json"
  echo "findings: $(py count "$work/findings.json") (in $work/findings.json)"
}

main() {
  case "${1:-}" in
    --summarize) [ $# -eq 2 ] || usage; py summarize "$2" ;;
    --fingerprints) [ $# -eq 2 ] || usage; py fingerprints "$2" ;;
    --table) { [ $# -eq 4 ] && [ "$3" = "--live-fps" ]; } || usage; py table "$2" "$4" ;;
    --work)
      if [ $# -eq 2 ]; then scan "$2" ""
      elif [ $# -eq 4 ] && [ "$3" = "--repo" ]; then scan "$2" "$4"
      else usage; fi ;;
    *) usage ;;
  esac
}

main "$@"
```

(`.gitattributes` already has `*.sh text eol=lf`.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: PASS (11 tests). Then `bash -n scripts/ops/secret_scan.sh` — exit 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/secret_scan.sh tests/hooks/test_security_docs.py
git commit -m "feat(v272): full-history secret scan tool with a fingerprint live check (V272-16)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-16b: Run the scan and write the findings doc

**Model:** sonnet — runs V272-16's tool, one read-only production read, and fills a doc whose shape a test pins.

**Files:**
- Create: `docs/security/2026-12-secret-scan.md`
- Modify: `tests/hooks/test_security_docs.py` (created by V272-16)

**Interfaces:**
- Consumes: `scripts/ops/secret_scan.sh` and the test file's `bash` fixture / `_run` (V272-16).
- Produces: `docs/security/2026-12-secret-scan.md` with `## Findings` (header exactly `| Rule | File | First commit | Live? | Action |`), `## Rotation list` (header `| Secret | Found in history | B5 row |`, one row per B5 row 1–9) and `### Extra rotations` — V272-23 reads the rotation list and the extra rotations; V272-17 appends `## VM audit`. (Split from V272-16 at write time, 20 KB cap.)

Spec B1: "Findings table in `docs/security/2026-12-secret-scan.md` (rule, file, first commit, live?, action). **Anything ever pushed is compromised and rotated in B5.** No further history rewrite." Fingerprints stay in the scratch work dir: never in the doc, a commit or a chat message.

- [ ] **Step 1: Write the failing doc tests**

Append to `tests/hooks/test_security_docs.py`:

```python
# --- the findings doc (V272-16b) -----------------------------------------------

SECDOC = ROOT / "docs" / "security"
DOC = SECDOC / "2026-12-secret-scan.md"
FINDINGS_HEADER = "| Rule | File | First commit | Live? | Action |"
ROTATION_HEADER = "| Secret | Found in history | B5 row |"
ACTION = re.compile(r"B5 row [1-9]|extra rotation|false positive|not a secret|already revoked")
TOKEN_SHAPES = (
    r"ghp_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}", r"-----BEGIN [A-Z ]*PRIVATE KEY",
    r"AKIA[0-9A-Z]{16}", r"xox[abps]-[A-Za-z0-9-]{10,}", r"[MN][A-Za-z\d_-]{23,}\.[\w-]{6}\.[\w-]{27,}",
)


def _table(text, header):
    """Rows of the markdown table under `header` (cells split on unescaped |)."""
    lines = text.splitlines()
    start = lines.index(header)
    rows = []
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]])
    return rows


def test_the_table_reader_handles_escaped_pipes_and_stops_at_prose():
    text = "\n".join([FINDINGS_HEADER, "|---|---|---|---|---|",
                      "| r | `a\\|b` | `c` | no | false positive: fixture |", "", "| later | x |"])
    assert _table(text, FINDINGS_HEADER) == [["r", "`a\\|b`", "`c`", "no", "false positive: fixture"]]


def test_the_findings_table_is_complete():
    text = DOC.read_text(encoding="utf-8")
    rows = _table(text, FINDINGS_HEADER)
    if not rows:
        assert "No findings in any branch or tag." in text
    for row in rows:
        assert len(row) == 5, row
        assert row[3] in {"yes", "no"}, row
        assert ACTION.search(row[4]), row


def test_the_rotation_list_covers_every_b5_row():
    text = DOC.read_text(encoding="utf-8")
    rows = _table(text, ROTATION_HEADER)
    assert sorted(int(row[2]) for row in rows) == list(range(1, 10))
    assert all(row[1].split()[0] in {"yes", "no"} for row in rows)
    assert "### Extra rotations" in text


def test_every_extra_rotation_finding_is_listed_under_extra_rotations():
    text = DOC.read_text(encoding="utf-8")
    extras = text.split("### Extra rotations", 1)[1]
    for row in _table(text, FINDINGS_HEADER):
        if row[4].startswith("extra rotation"):
            assert row[0] in extras, row


def test_no_security_doc_quotes_a_token():
    for path in sorted(SECDOC.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for shape in TOKEN_SHAPES:
            assert not re.search(shape, text), (path.name, shape)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: the three doc tests FAIL with `FileNotFoundError` on `2026-12-secret-scan.md`; the table-reader test and `test_no_security_doc_quotes_a_token` pass (the latter vacuously, or over `rollout-log.md` / `request-budget.md` if earlier parts are merged).

- [ ] **Step 3: Run the scan**

Docker Desktop must be running (`docker info > /dev/null && echo ok`). The work dir lives in the session scratchpad, never in the repo. Show only the script's verdict lines and the final table; never `cat` `live.fps` or `findings.json`.

```bash
W="<scratchpad>/v272-secret-scan"
bash scripts/ops/secret_scan.sh --work "$W"
```

Expected: `scanner: gitleaks (...)` and `findings: <N> (...)`. If it fell back to trufflehog, read `$W/scanner.log` for the reason and name the scanner in the doc header.

Fingerprints of today's values. Production's `.env` is hashed on the VM (read-only, standing permission) and only `KEY fp` lines come back, straight into the work dir; the script travels on stdin because the VM checkout does not have it yet:

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s -- --fingerprints /opt/swing-bot/.env" < scripts/ops/secret_scan.sh > "$W/live.fps"
bash scripts/ops/secret_scan.sh --fingerprints .env >> "$W/live.fps"
wc -l < "$W/live.fps"
bash scripts/ops/secret_scan.sh --table "$W/findings.json" --live-fps "$W/live.fps"
```

`wc -l` must be well above zero (production's `.env` has dozens of long values). If the VM answers `Permission denied` on `.env`, rerun the first line with `"sudo -n bash -s -- --fingerprints /opt/swing-bot/.env"`. If the auto-mode check refuses the `ssh-hetzner.sh` call, stop and ask the partner to allow that one read-only call; do not route around it.

- [ ] **Step 4: Write `docs/security/2026-12-secret-scan.md`**

Paste the `--table` rows under the findings header and fill each Action. Allowed actions (the test's pattern): `rotate: B5 row <n>` when the secret is one of the nine B5 secrets; `extra rotation: <step>` for a secret B5 does not list (also give it a line under "Extra rotations", starting with its rule name — V272-23 copies it into `rotation.md`); `false positive: <why>` / `not a secret: <why>` (test fixtures, example values, hashes); `already revoked: <how you know>`. Every pushed real secret is rotated, live or not.

```markdown
# Secret scan, December 2026 (v272 B1)

**Scanned:** <YYYY-MM-DD>, a fresh `git clone --mirror` of `origin` (every branch, tag and GitHub pull ref), with `<scanner line printed by secret_scan.sh>`; <N> grouped findings below (one row per secret per file).
**Rule:** anything ever pushed is compromised and is rotated in B5 (`docs/security/rotation.md`, V272-23), live or not. No further history rewrite.
**Live?:** `yes` when the secret's fingerprint (first 8 hex chars of its SHA-256) matches a value in production's or this machine's `.env` on the scan date. Fingerprints never enter this file.
**Tool:** `scripts/ops/secret_scan.sh` (modes in its header).

## Findings

| Rule | File | First commit | Live? | Action |
|---|---|---|---|---|
<rows from --table, Action filled>

## Rotation list

Consumed by V272-23. Every B5 row is rotated whether or not this scan saw it; "Found in history" says whether it did (`yes (<rule>)` / `no`).

| Secret | Found in history | B5 row |
|---|---|---|
| session secret | <yes (rule) / no> | 1 |
| Postgres passwords (owner and the app roles) | <…> | 2 |
| `DISCORD_TOKEN` | <…> | 3 |
| `CLOUDFLARE_TUNNEL_TOKEN` | <…> | 4 |
| Alpaca keys | <…> | 5 |
| admin password, then `ADMIN_PASSWORD_HASH` | <…> | 6 |
| `ADMIN_TOTP_KEY` | <…> | 7 |
| GHCR pull token | <…> | 8 |
| eToro keys (only if set) | <…> | 9 |

### Extra rotations

<one line per `extra rotation:` finding: its rule name, the secret's name, where it is issued, the rotation step; or "None.">
```

With no findings, keep the findings header and its `|---|` line and put `No findings in any branch or tag.` on the line after them. Then delete the work dir: `rm -rf "$W"`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: PASS (all). Then `python scripts/dev/testrun.py file tests/dev/test_suites.py` — PASS (dev-setup stays under `max_tests`; it held ~1090 of 1200 on 2026-12-16).

- [ ] **Step 6: Commit**

```bash
git add tests/hooks/test_security_docs.py docs/security/2026-12-secret-scan.md
git commit -m "docs(v272): secret scan findings and the B5 rotation list (V272-16b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase B3 — VM audit

### Task V272-17: VM read-only audit, fail2ban and unattended-upgrades

**Model:** sonnet — a read-only checklist, one idempotent bash function with stubbed-command tests, and one gated production run of it.

**Files:**
- Modify: `deploy/hetzner-setup.sh` (`--harden-only` mode and `harden_host` near the top; `harden_host` call after `ufw --force enable` ~:98; header list item 7)
- Modify: `docs/security/2026-12-secret-scan.md` (created by V272-16b; append `## VM audit`)
- Modify: `tests/hooks/test_security_docs.py` (created by V272-16)

**Interfaces:**
- Consumes: `tests/hooks/test_security_docs.py::bash`, `_table(text, header)`, `DOC` (V272-16 / V272-16b).
- Produces: `hetzner-setup.sh --harden-only` (root only; runs `harden_host` and exits, no repo URL needed; env `HARDEN_ETC_DIR` overrides `/etc` for tests); `harden_host` writes `/etc/fail2ban/jail.d/swing-bot-sshd.local`, `/etc/apt/apt.conf.d/20auto-upgrades`, `/etc/apt/apt.conf.d/52swing-bot-unattended`. V272-19 adds `install_ci_entry` beside it and calls it from the same `--harden-only` path.

Spec B3: "`sshd -T` (`passwordauthentication no`, `permitrootlogin no`/`prohibit-password`, pubkey on); `ufw status verbose`; fail2ban for sshd (install if absent, mirrored into `hetzner-setup.sh`); `unattended-upgrades`; `ss -tlnp` shows only 22 and `127.0.0.1:1234`; `docker` group members. The deploy user's docker membership stays, an accepted risk narrowed by B4." The audit is read-only (standing permission). Installing fail2ban / unattended-upgrades on the VM is a production change: `mirror-prod`, and **wait for the partner's explicit go-ahead** before Step 7.

- [ ] **Step 1: Write the failing tests**

Append to `tests/hooks/test_security_docs.py` (add `import configparser` to the imports):

```python
# --- the VM audit and host hardening (V272-17) ---------------------------------

SETUP = ROOT / "deploy" / "hetzner-setup.sh"
AUDIT_HEADER = "| Check | Expected | Result | Evidence |"
AUDIT_CHECKS = {"ssh-password", "ssh-root", "ssh-pubkey", "ufw", "fail2ban",
                "unattended-upgrades", "listeners", "docker-group"}
HOST_STUBS = (
    'id() { echo "${STUB_UID:-0}"; }; '
    'apt-get() { echo "apt-get $*" >> "$CALLS"; }; '
    'systemctl() { echo "systemctl $*" >> "$CALLS"; }; '
    'fail2ban-client() { echo "fail2ban-client $*" >> "$CALLS"; echo "Status for the jail: sshd"; }; '
    "export -f id apt-get systemctl fail2ban-client; "
)


@pytest.fixture
def etc(tmp_path):
    root = tmp_path / "etc"
    root.mkdir()
    return root


def _harden(bash, etc, uid="0"):
    calls = etc.parent / "calls.log"
    calls.write_text("", encoding="utf-8")
    env = {**os.environ, "SETUP": SETUP.as_posix(), "HARDEN_ETC_DIR": etc.as_posix(),
           "CALLS": calls.as_posix(), "STUB_UID": uid}
    proc = subprocess.run([bash, "-c", HOST_STUBS + 'bash "$SETUP" --harden-only'], env=env,
                          capture_output=True, text=True, timeout=60)
    return proc, calls.read_text(encoding="utf-8").splitlines()


def _files(etc):
    return {p.relative_to(etc).as_posix(): p.read_bytes() for p in etc.rglob("*") if p.is_file()}


def test_harden_only_installs_and_configures_without_a_repo_url(bash, etc):
    proc, calls = _harden(bash, etc)
    assert proc.returncode == 0, proc.stderr
    assert calls == [
        "apt-get update -y",
        "apt-get install -y fail2ban python3-systemd unattended-upgrades",
        "systemctl enable --now fail2ban unattended-upgrades",
        "systemctl restart fail2ban",
        "fail2ban-client status sshd",
    ]
    jail = configparser.ConfigParser()
    jail.read_string((etc / "fail2ban" / "jail.d" / "swing-bot-sshd.local").read_text(encoding="utf-8"))
    assert dict(jail["sshd"]) == {"enabled": "true", "backend": "systemd", "port": "ssh",
                                  "maxretry": "5", "findtime": "10m", "bantime": "1h"}
    auto = (etc / "apt" / "apt.conf.d" / "20auto-upgrades").read_text(encoding="utf-8").splitlines()
    assert auto == ['APT::Periodic::Update-Package-Lists "1";', 'APT::Periodic::Unattended-Upgrade "1";']
    reboot = (etc / "apt" / "apt.conf.d" / "52swing-bot-unattended").read_text(encoding="utf-8")
    assert reboot.strip() == 'Unattended-Upgrade::Automatic-Reboot "false";'


def test_harden_only_is_idempotent(bash, etc):
    _harden(bash, etc)
    first = _files(etc)
    proc, _ = _harden(bash, etc)
    assert proc.returncode == 0 and _files(etc) == first
    assert sorted(first) == ["apt/apt.conf.d/20auto-upgrades", "apt/apt.conf.d/52swing-bot-unattended",
                             "fail2ban/jail.d/swing-bot-sshd.local"]


def test_harden_only_refuses_a_non_root_user(bash, etc):
    proc, calls = _harden(bash, etc, uid="1000")
    assert proc.returncode == 1 and "Run this as root" in proc.stderr
    assert calls == [] and _files(etc) == {}


def test_the_bootstrap_hardens_after_the_firewall():
    lines = [line.strip() for line in SETUP.read_text(encoding="utf-8").splitlines()]
    calls = [n for n, line in enumerate(lines) if line == "harden_host"]
    assert len(calls) == 2                                # --harden-only, then the bootstrap
    assert calls[-1] > lines.index("ufw --force enable")


def test_the_vm_audit_answers_every_check():
    rows = {row[0].strip("`"): row for row in _table(DOC.read_text(encoding="utf-8"), AUDIT_HEADER)}
    assert set(rows) == AUDIT_CHECKS
    for row in rows.values():
        assert row[2] in {"pass", "fixed", "accepted risk"}, row
        assert row[3], row
    assert rows["docker-group"][2] == "accepted risk"      # spec B3: narrowed by B4
    assert rows["fail2ban"][2] in {"pass", "fixed"}
    assert rows["unattended-upgrades"][2] in {"pass", "fixed"}
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: FAIL — the three `--harden-only` tests fail (the script reads `--harden-only` as the repo URL and its stubbed `apt-get` calls do not match), `test_the_bootstrap_hardens_after_the_firewall` fails (`assert 0 == 2`), the audit test fails (`'| Check | Expected | Result | Evidence |' is not in list`).

- [ ] **Step 3: `hetzner-setup.sh`**

Right after `set -euo pipefail` (before `REPO_URL=...`), insert:

```bash

# v272 (spec B3): `--harden-only` runs just harden_host on a live VM, with no
# repo URL and none of the bootstrap:
#   sudo bash -s -- --harden-only < deploy/hetzner-setup.sh
HARDEN_ONLY=0
if [ "${1:-}" = "--harden-only" ]; then HARDEN_ONLY=1; fi
ETC_DIR="${HARDEN_ETC_DIR:-/etc}"   # tests point this at a tmp dir

# fail2ban for sshd and daily unattended security upgrades. Idempotent: a
# rerun rewrites the same three files. sshd already refuses passwords; the
# jail slows a key-guessing scan and reads the journal (no auth.log needed).
# Never an automatic reboot: the bot runs on this host.
harden_host() {
  echo "==> Installing fail2ban (sshd jail) and unattended-upgrades (v272)"
  apt-get update -y
  DEBIAN_FRONTEND=noninteractive apt-get install -y fail2ban python3-systemd unattended-upgrades
  install -d -m 0755 "$ETC_DIR/fail2ban/jail.d" "$ETC_DIR/apt/apt.conf.d"
  cat > "$ETC_DIR/fail2ban/jail.d/swing-bot-sshd.local" <<'JAIL'
[sshd]
enabled = true
backend = systemd
port = ssh
maxretry = 5
findtime = 10m
bantime = 1h
JAIL
  cat > "$ETC_DIR/apt/apt.conf.d/20auto-upgrades" <<'APT'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT
  cat > "$ETC_DIR/apt/apt.conf.d/52swing-bot-unattended" <<'APT'
Unattended-Upgrade::Automatic-Reboot "false";
APT
  systemctl enable --now fail2ban unattended-upgrades
  systemctl restart fail2ban
  fail2ban-client status sshd
}

if [ "$HARDEN_ONLY" = 1 ]; then
  if [ "$(id -u)" -ne 0 ]; then
    echo "Run this as root (or with sudo)." >&2
    exit 1
  fi
  harden_host
  exit 0
fi
```

After the firewall block (`ufw allow OpenSSH` / `ufw --force enable`), add:

```bash

harden_host
```

In the header's "What this does" list, after item 6, add:

```bash
#   7. Installs fail2ban (sshd jail) and unattended-upgrades, security
#      updates daily, never an automatic reboot (v272; `--harden-only` runs
#      just this on a live VM)
```

- [ ] **Step 4: Run the script tests**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: every test PASSES except `test_the_vm_audit_answers_every_check`. Then `python scripts/dev/testrun.py file tests/scripts/test_host_files.py` and `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py` (both read `hetzner-setup.sh`) — PASS; `bash -n deploy/hetzner-setup.sh` — exit 0.

- [ ] **Step 5: The read-only audit (standing permission)**

Write the probe into the scratchpad (not the repo) and pipe it; the wrapper expands `$()` locally, so nothing with `$` goes on its command line:

```bash
A="<scratchpad>/vm_audit.sh"
cat > "$A" <<'AUDIT'
s() { sudo -n "$@" 2>/dev/null; }
echo "sudo: $(sudo -n true 2>/dev/null && echo yes || echo no)"
s sshd -T | grep -E '^(passwordauthentication|permitrootlogin|pubkeyauthentication|kbdinteractiveauthentication) '
s ufw status verbose | sed -n '1,25p'
echo "fail2ban: $(systemctl is-active fail2ban 2>/dev/null || true)"
s fail2ban-client status sshd | grep -E 'Currently banned|Total banned'
echo "uu-package: $(dpkg-query -W -f='${Status}' unattended-upgrades 2>/dev/null || echo absent)"
echo "uu-service: $(systemctl is-enabled unattended-upgrades 2>/dev/null || true)"
cat /etc/apt/apt.conf.d/20auto-upgrades 2>/dev/null
s ss -tlnp | awk 'NR>1 {print "listen", $4, $6}'
echo "docker-group: $(getent group docker | cut -d: -f4)"
AUDIT
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$A"
```

Nothing in it reads `.env` or a key. If `sudo: no`, the root-only lines print nothing: ask the partner to run `sudo sshd -T`, `sudo ufw status verbose` and `sudo ss -tlnp` on the VM (or allow `sudo` for the audit) before filling those rows.

**Stop and ask the partner (AskUserQuestion) before going on** if `passwordauthentication yes`, `permitrootlogin yes`, `pubkeyauthentication no`, `ufw` inactive, or any listener on a non-loopback address other than port 22. Those are not this task's to change; the audit row cannot pass until the partner decides.

- [ ] **Step 6: Write `## VM audit`**

Append to `docs/security/2026-12-secret-scan.md`:

```markdown
## VM audit

Read-only, <YYYY-MM-DD>, through `scripts/ops/ssh-hetzner.sh` (spec B3). `fixed` means V272-17 changed it, through `mirror-prod`, after the partner's go-ahead; `accepted risk` names who accepted it and why.

| Check | Expected | Result | Evidence |
|---|---|---|---|
| `ssh-password` | `passwordauthentication no` | <pass> | `sshd -T`: <value> |
| `ssh-root` | `permitrootlogin no` or `prohibit-password` | <pass> | `sshd -T`: <value> |
| `ssh-pubkey` | `pubkeyauthentication yes` | <pass> | `sshd -T`: <value> |
| `ufw` | active, deny incoming, allow 22/tcp only | <pass> | `ufw status verbose`: <default policy, rules> |
| `fail2ban` | active, `sshd` jail | <pass / fixed> | <before: …; after: `fail2ban-client status sshd`> |
| `unattended-upgrades` | installed, enabled, `Unattended-Upgrade "1"` | <pass / fixed> | <dpkg status, `is-enabled`, 20auto-upgrades> |
| `listeners` | only `*:22` and `127.0.0.1:1234` | <pass / accepted risk> | <every `ss -tlnp` line, address and process> |
| `docker-group` | deploy user only | accepted risk | members: <…>; spec B3: kept, narrowed by B4's forced command (V272-19) |
```

`listeners` is `pass` only for exactly the spec's two; extra **loopback** listeners (`127.0.0.1:55432` Postgres when published, `127.0.0.53:53` systemd-resolved) make it `accepted risk` with each one named and why it is loopback-only.

- [ ] **Step 7: Harden the live VM (production change, `mirror-prod`)**

Only if `fail2ban` or `unattended-upgrades` is not already `pass`. **Wait for the partner's explicit go-ahead.** Run the `mirror-prod` skill, then:

```bash
bash scripts/ops/ssh-hetzner.sh "sudo -n bash -s -- --harden-only" < deploy/hetzner-setup.sh
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$A"
```

Expected: the first prints the `==> Installing …` line and `Status for the jail: sshd`; the re-run audit shows `fail2ban: active`, `uu-service: enabled`, and the two `APT::Periodic` lines. The mirror is this task's own `hetzner-setup.sh` change (the same script ran). If `sudo -n` is refused, the partner runs the same command as root on the VM. Rollback: `sudo systemctl disable --now fail2ban && sudo rm /etc/fail2ban/jail.d/swing-bot-sshd.local`; unattended-upgrades: `sudo rm /etc/apt/apt.conf.d/20auto-upgrades /etc/apt/apt.conf.d/52swing-bot-unattended`. Mark those rows `fixed` with the after-evidence.

- [ ] **Step 8: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Expected: PASS (all).

- [ ] **Step 9: Commit**

```bash
git add deploy/hetzner-setup.sh tests/hooks/test_security_docs.py
git commit -m "feat(v272): hetzner-setup installs fail2ban and unattended-upgrades, --harden-only (V272-17)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add docs/security/2026-12-secret-scan.md
git commit -m "docs(v272): VM read-only audit results (V272-17)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase B4 — CI hardening

### Task V272-18: Workflow permissions and SHA-pinned actions

**Model:** sonnet — mechanical YAML edits behind a new guard test; the SHAs are resolved below and re-verified.

**Files:**
- Modify: `.github/workflows/deploy.yml` (top-level `permissions` after the `concurrency` block ~:15-17; every `uses:` line)
- Modify: `.github/workflows/pin-stable-image.yml` (top-level `permissions` after `concurrency` ~:30-32; `uses:` ~:61)
- Modify: `.github/workflows/registry-retention.yml` (top-level `permissions` before `jobs:` ~:19; `uses:` ~:62)
- Create: `tests/hooks/test_workflow_security.py`
- Modify: `tests/dev/test_deploy_hold_job.py` (`test_the_hold_job_runs_first_and_publishes_held` ~:36)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: top-level `permissions: {contents: read}` in every workflow; every `uses:` is `<owner>/<repo>@<40-hex>  # v<exact version>`; `tests/hooks/test_workflow_security.py` with `WORKFLOWS`, `FILES`, `_load(path)`, `_jobs(path)`, `_triggers(doc)` and `_ssh_steps()` — V272-19b appends its single-verb checks there.

Spec B4: "Top-level `permissions: contents: read` in every workflow; jobs widen only what they already use. … Actions pinned by SHA; no `pull_request_target`; no workflow runs on `pull_request` with secrets." Today no workflow has a top-level `permissions` key, every action is pinned by a moving tag, and none triggers on `pull_request` or `pull_request_target` (deploy.yml: push to main and `workflow_dispatch`).

The pins (resolved 2026-12-16 with `git ls-remote`; all lightweight tags, so the tag SHA is the commit). A moving major tag is pinned to the exact release it points at today, so behaviour does not change:

| Today | Pin | Comment |
|---|---|---|
| `actions/checkout@v7` | `3d3c42e5aac5ba805825da76410c181273ba90b1` | `v7.0.1` |
| `actions/setup-python@v7` | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | `v7.1.0` |
| `actions/setup-node@v7` | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` | `v7.2.0` |
| `actions/upload-artifact@v7` | `cf430e030ddbb5b0abf93d22962f4752f3646cd9` | `v7.0.2` |
| `astral-sh/setup-uv@v10.0.0` | `ae62891fec2bb8e7d6c99fc78c9fec3a63790f8d` | `v10.0.0` |
| `docker/setup-buildx-action@v4` | `f87e5991a6d7451dcb8d9637bfbc97413f497069` | `v4.4.1` |
| `docker/login-action@v3` | `c94ce9fb468520275223c153574b00df6fe4bcc9` | `v3.7.0` |
| `docker/build-push-action@v7` | `c3c9e263c25d99ce0380d002d59b67737d91b0dc` | `v7.4.0` |
| `appleboy/ssh-action@v1.2.5` | `0ff4204d59e8e51228ff73bce53f80d53301dee2` | `v1.2.5` |
| `snok/container-retention-policy@v3.1.0` | `d3bdcf5ce9b05f685154e4a16c39233b245e3d53` | `v3.1.0` |

- [ ] **Step 1: Write the failing guard test**

Create `tests/hooks/test_workflow_security.py`:

```python
"""v272 spec B4: every workflow starts read-only and widens per job only what
that job uses; every action is pinned by commit SHA with its version in a
comment; nothing runs on pull_request_target or hands a secret to a PR run."""
import pathlib
import re

import pytest

yaml = pytest.importorskip("yaml")
WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"
FILES = sorted([*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")])
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(?P<ref>[^\s#]+)(?P<rest>.*)$")
PINNED = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s+#\s+v\d+(?:\.\d+)*\s*$")
# The only jobs that widen the read-only default, and exactly what they use.
JOB_PERMISSIONS = {
    ("deploy.yml", "docker-build"): {"contents": "read", "packages": "write"},
    ("deploy.yml", "db-image"): {"contents": "read", "packages": "write"},
    ("deploy.yml", "container-healthcheck"): {"contents": "read", "packages": "read"},
    ("deploy.yml", "publish-image"): {"contents": "read", "packages": "write"},
    ("pin-stable-image.yml", "pin"): {"contents": "read", "packages": "write"},
    ("registry-retention.yml", "prune"): {"packages": "write"},
}


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _jobs(path):
    return _load(path)["jobs"]


def _triggers(doc):
    on = doc.get("on", doc.get(True))      # PyYAML reads a bare `on:` key as True
    if isinstance(on, str):
        return {on}
    return set(on or ())


def _ssh_steps():
    """(job, step) for every appleboy/ssh-action step in deploy.yml."""
    return [(name, step) for name, job in _jobs(WORKFLOWS / "deploy.yml").items()
            for step in job.get("steps", []) if step.get("uses", "").startswith("appleboy/ssh-action@")]


def _unpinned(text):
    """Every `uses:` line that is not `<action>@<40-hex>  # v<version>`."""
    bad = []
    for line in text.splitlines():
        match = USES.match(line)
        if match and not (PINNED.match(match["ref"]) and VERSION_COMMENT.match(match["rest"])):
            bad.append(line.strip())
    return bad


def _yaml_uses(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "uses":
                yield value
            else:
                yield from _yaml_uses(value)
    elif isinstance(node, list):
        for item in node:
            yield from _yaml_uses(item)


def test_every_workflow_file_is_checked():
    assert {p.name for p in FILES} >= {"deploy.yml", "pin-stable-image.yml", "registry-retention.yml"}


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_workflow_starts_read_only(path):
    assert _load(path).get("permissions") == {"contents": "read"}


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_jobs_widen_only_what_they_use(path):
    for name, job in _jobs(path).items():
        assert job.get("permissions") == JOB_PERMISSIONS.get((path.name, name)), f"{path.name}:{name}"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_pull_request_target_and_no_secret_on_a_pull_request(path):
    triggers = _triggers(_load(path))
    assert "pull_request_target" not in triggers
    if "pull_request" in triggers:
        used = set(re.findall(r"secrets\.([A-Za-z0-9_]+)", path.read_text(encoding="utf-8")))
        assert used <= {"GITHUB_TOKEN"}, used


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_action_is_pinned_by_commit_sha(path):
    text = path.read_text(encoding="utf-8")
    assert _unpinned(text) == []
    # The line scan sees every `uses:` the YAML holds (no flow-style escapes).
    line_refs = sorted(USES.match(l)["ref"] for l in text.splitlines() if USES.match(l))
    assert line_refs == sorted(_yaml_uses(_load(path)))


@pytest.mark.parametrize("line, ok", [
    ("      - uses: actions/checkout@" + "a" * 40 + "  # v7.0.1", True),
    ("        uses: docker/login-action@" + "b" * 40 + " # v3", True),
    ("      - uses: actions/checkout@v7", False),
    ("      - uses: actions/checkout@" + "a" * 40, False),             # no version comment
    ("      - uses: actions/checkout@" + "A" * 40 + "  # v7", False),  # not lowercase hex
    ("      - uses: actions/checkout@" + "a" * 39 + "  # v7", False),
    ("      - uses: actions/checkout@main  # v7", False),
])
def test_the_pin_check_itself(line, ok):
    assert (_unpinned(line) == []) is ok


def test_the_ssh_steps_are_found():
    assert sorted(name for name, _ in _ssh_steps()) == ["cleanup", "deploy", "hold"]
```

In `tests/dev/test_deploy_hold_job.py::test_the_hold_job_runs_first_and_publishes_held`, replace

```python
    assert read["id"] == "read" and read["uses"] == "appleboy/ssh-action@v1.2.5"
```

with

```python
    assert read["id"] == "read"
    assert read["uses"] == "appleboy/ssh-action@0ff4204d59e8e51228ff73bce53f80d53301dee2"   # v1.2.5
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_workflow_security.py`
Expected: FAIL — `test_every_workflow_starts_read_only` (×3: `None == {'contents': 'read'}`) and `test_every_action_is_pinned_by_commit_sha` (×3, lists the tag-pinned lines); the rest pass.
Run: `python scripts/dev/testrun.py file tests/dev/test_deploy_hold_job.py`
Expected: FAIL on the `uses` pin.

- [ ] **Step 3: Re-verify the SHAs**

```bash
check() {
  local out peeled plain
  out="$(git ls-remote "https://github.com/$1" "refs/tags/$3" "refs/tags/$3^{}")"
  peeled="$(printf '%s\n' "$out" | awk '/\^\{\}$/ {print $1}')"
  plain="$(printf '%s\n' "$out" | awk '!/\^\{\}$/ {print $1}')"
  if [ "${peeled:-$plain}" = "$2" ]; then echo "ok $1 $3"; else echo "MISMATCH $1 $3 -> ${peeled:-$plain}"; fi
}
check actions/checkout 3d3c42e5aac5ba805825da76410c181273ba90b1 v7.0.1
check actions/setup-python 6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 v7.1.0
check actions/setup-node 8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce v7.2.0
check actions/upload-artifact cf430e030ddbb5b0abf93d22962f4752f3646cd9 v7.0.2
check astral-sh/setup-uv ae62891fec2bb8e7d6c99fc78c9fec3a63790f8d v10.0.0
check docker/setup-buildx-action f87e5991a6d7451dcb8d9637bfbc97413f497069 v4.4.1
check docker/login-action c94ce9fb468520275223c153574b00df6fe4bcc9 v3.7.0
check docker/build-push-action c3c9e263c25d99ce0380d002d59b67737d91b0dc v7.4.0
check appleboy/ssh-action 0ff4204d59e8e51228ff73bce53f80d53301dee2 v1.2.5
check snok/container-retention-policy d3bdcf5ce9b05f685154e4a16c39233b245e3d53 v3.1.0
```

Expected: ten `ok` lines. A `MISMATCH` means a release tag was re-pointed: stop and ask the partner (a moved release tag is itself a supply-chain signal), do not pin the new SHA silently.

- [ ] **Step 4: Pin every `uses:`**

Run this one-off from the repo root (scratchpad file, not committed); an unknown ref raises `KeyError` instead of being skipped:

```python
import pathlib
import re

PINS = {
    "actions/checkout@v7": ("3d3c42e5aac5ba805825da76410c181273ba90b1", "v7.0.1"),
    "actions/setup-python@v7": ("6d4fd22b20465ccc0f7354476588e8df7c9ca0e0", "v7.1.0"),
    "actions/setup-node@v7": ("8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce", "v7.2.0"),
    "actions/upload-artifact@v7": ("cf430e030ddbb5b0abf93d22962f4752f3646cd9", "v7.0.2"),
    "astral-sh/setup-uv@v10.0.0": ("ae62891fec2bb8e7d6c99fc78c9fec3a63790f8d", "v10.0.0"),
    "docker/setup-buildx-action@v4": ("f87e5991a6d7451dcb8d9637bfbc97413f497069", "v4.4.1"),
    "docker/login-action@v3": ("c94ce9fb468520275223c153574b00df6fe4bcc9", "v3.7.0"),
    "docker/build-push-action@v7": ("c3c9e263c25d99ce0380d002d59b67737d91b0dc", "v7.4.0"),
    "appleboy/ssh-action@v1.2.5": ("0ff4204d59e8e51228ff73bce53f80d53301dee2", "v1.2.5"),
    "snok/container-retention-policy@v3.1.0": ("d3bdcf5ce9b05f685154e4a16c39233b245e3d53", "v3.1.0"),
}
LINE = re.compile(r"^(?P<lead>\s*(?:-\s+)?uses:\s*)(?P<ref>\S+@\S+)[ \t]*$", re.M)


def pin(match):
    sha, version = PINS[match["ref"]]
    return f"{match['lead']}{match['ref'].split('@')[0]}@{sha}  # {version}"


for name in ("deploy.yml", "pin-stable-image.yml", "registry-retention.yml"):
    path = pathlib.Path(".github/workflows") / name
    text = path.read_bytes().decode("utf-8")
    path.write_bytes(LINE.sub(pin, text).encode("utf-8"))
    print(name, "pinned")
```

Then `git diff --stat .github/workflows` — only `uses:` lines changed, no line-ending churn (`git diff --check` clean).

- [ ] **Step 5: Top-level `permissions`**

`deploy.yml`, after the `concurrency:` block (before `jobs:`):

```yaml

# v272 (spec B4): every job starts read-only. A job that needs more widens it
# in its own `permissions:` block (docker-build, db-image, container-healthcheck,
# publish-image); tests/hooks/test_workflow_security.py pins that list.
permissions:
  contents: read
```

`pin-stable-image.yml`, after its `concurrency:` block:

```yaml

# v272 (spec B4): read-only by default; the pin job widens to packages: write.
permissions:
  contents: read
```

`registry-retention.yml`, after the `on:` block (before `jobs:`):

```yaml

# v272 (spec B4): read-only by default; the prune job replaces this with
# packages: write only (job-level permissions replace, not merge).
permissions:
  contents: read
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/hooks/test_workflow_security.py`
Run: `python scripts/dev/testrun.py file tests/dev/test_deploy_hold_job.py`
Run: `python scripts/dev/testrun.py file tests/dev/test_ci_db_image.py`
Expected: PASS (all three; `test_ci_db_image` finds the retention step by the `container-retention-policy` substring, which the pin keeps).

- [ ] **Step 7: Commit**

```bash
git add .github/workflows/deploy.yml .github/workflows/pin-stable-image.yml .github/workflows/registry-retention.yml tests/hooks/test_workflow_security.py tests/dev/test_deploy_hold_job.py
git commit -m "ci(v272): read-only workflow permissions and SHA-pinned actions (V272-18)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

The workflow change only runs on the next push to `main` (the controller's merge); CI watching after that push is the check that the pinned actions resolve.

