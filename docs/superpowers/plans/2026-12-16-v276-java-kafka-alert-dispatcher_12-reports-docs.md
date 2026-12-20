# v276 — Java 25 + Kafka alert dispatcher, part 12: rollout reports and docs

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-43..V276-46. Three read-only tools decide the rollout steps (spec § Rollout, § Capacity gate), and one task writes the operator docs:

- **V276-43** `scripts/reports/alert_dispatcher_parity.py` gives the step-2 (`shadow`) verdict from the shadow log (`shadow_sent` lines from V276-15, `shadow_result` lines from V276-17) and the rows `notify_queue` delivered.
- **V276-44** `scripts/ops/capacity_sample.py` takes one sample per minute of the VM through `scripts/ops/ssh-hetzner.sh` and can resume after a restart. `scripts/reports/capacity_gate.py` judges a candidate pass (B, C or D) against pass A. A miss rolls back the step and goes to the partner with both passes' numbers. **No tool or doc proposes a resize** (index Handoff: billed).
- **V276-45** `scripts/reports/plan_events_check.py` runs the step-1 event-stream check: one distinct `event_id` per row, and `/plans/{id}/state` agreeing with Postgres.
- **V276-46** covers the docs: the DEPLOY_HETZNER rollout section (switch table, profile, swap file, rotation, rollback drain), the lifecycle notes and the `.env.example` comments.

Every report runs **inside the bot container on the VM** (`docker compose exec -T bot python scripts/...`), because that container already has the database URL, `confluent-kafka`, the internal network (`kafka:9092`, `alert-dispatcher:8080`) and `/app/logs`. The capacity sampler is the exception. It runs on the operator's machine and calls `ssh-hetzner.sh` once a minute, so it never installs anything on the VM. Every Python task verifies with `python scripts/dev/testrun.py file <test>`. No task runs the full suite. The controller commits, and each commit step names only the files and the message.

Shared report conventions (all three scripts):
- Header: module docstring with the usage line, then `ROOT = Path(__file__).resolve().parent.parent.parent` and `sys.path.insert(0, str(ROOT))`, as in `scripts/reports/intraday_trend_shadow_report.py`. Tests load the script with `importlib.util.spec_from_file_location`, as `tests/reports/test_async_shadow_report.py` does.
- Percentiles use the **nearest rank**: `sorted(values)[ceil(q / 100 * n) - 1]`, and None for an empty list. Each script has its own private `_pct(values, q)`, because the copies differ in units and no shared module is in the ledger.
- Times are aware UTC. A naive `--since`/`--until` is refused with `SystemExit(2)` through `argparse` `error`.
- Exit codes: `0` PASS, `1` FAIL, `3` INCOMPLETE (V276-44 only), `2` usage (argparse).

# Phase 12 — Rollout reports and docs

### Task V276-43: Shadow parity report

**Model:** sonnet — pure functions over two JSONL line shapes pinned by earlier tasks, plus one compiled SQL statement; the bars are the spec's.

**Files:**
- Create: `scripts/reports/alert_dispatcher_parity.py`
- Create: `tests/reports/test_alert_dispatcher_parity.py`

**Interfaces:**
- Consumes: the shadow log at `kafka_envelope.SHADOW_LOG` (`"logs/alert_dispatcher_shadow.jsonl"`, V276-12). V276-15 writes a `shadow_sent` line `{"type": "shadow_sent", "event_id", "kind", "phase", "claimed_at", "relay_started_at", "published_at", "broker_acked_at", "posts": [{"role", "digest"}]}`, with `published_at` equal to the copy's `handed_off_at` and appended only after the broker ack. V276-17 writes a `shadow_result` line `{"type": "shadow_result", **delivery_result}`, carrying the result fields of Global Constraints (`kind`, `phase`, `handed_off_at`, `posts[{role, channel_id, message_id, acked_at, digest}]`). Also the existing `swingbot.core.db.schema.manual_close_notify`, `swingbot.core.db.engine.get_engine`, and `alert_delivery.HELD`/`STALE` (`"held"`/`"stale"`, the message ids of rows that posted nothing).
- Produces (ledger, final): `load_shadow(path) -> list[dict]`; `parity(lines, delivered_ids: set[str]) -> dict`; `latency(lines) -> dict`; `verdict(report) -> str`; `main(argv=None) -> int`. Also `delivered_ids(since, until) -> set[str]` and `_delivered_statement(since, until)`, which tests patch and compile. V276-50 runs `main`.

**Decisions this task pins (spec § Rollout step 2):**
- **Which rows must match.** A row counts as one the Python loop delivered when its `delivered_at` falls in `[since, until)` and its `doc->>'delivered_message_id'` is all digits (`~ '^[0-9]+$'`). A row acknowledged as `held` or `stale` posted nothing, so it got no shadow copy (V276-15b copies only when its collector is non-empty), and it is excluded.
- **Pairing.** A row can have several `shadow_sent` lines, one per phase (a v273 alert: `simple`, then `full`). A line pairs with the `shadow_result` of the same `(event_id, phase)`. When several results exist for one pair, the `delivered` one wins. Failure reasons, in this order of checks, one per line: `no_shadow_copy` (a delivered row with no `shadow_sent` line, phase None), `no_result`, `result_<kind>` (the result is not `delivered`), `post_count`, `roles` (role lists differ in order), `digest` (digest lists differ). `channel_id` and `message_id` are never compared: the shadow copy goes to the test channel, and the digest excludes them (Global Constraints, Post digest).
- **DLQ** is the count of `shadow_result` lines with `kind == "rejected"`, over every line in the window, delivered row or not.
- **Hop latency** is `acked_at - handed_off_at` of the result, in ms, for each landed post of a `delivered` shadow result. It is grouped `overall` and by role (`mirror`, `full`, `single`). The spec reports the mirror (simple) post and the full alert separately, and the bars apply to every group with `n > 0`.
- **Busiest 5 minutes.** Each post is placed at its result's `handed_off_at`. The window is the `[t, t + 300 s)` that starts at a post's time and holds the most posts. A tie goes to the earliest. Its p99 must be ≤ 8000 ms.
- **Relay cost** is `broker_acked_at - relay_started_at` of every `shadow_sent` line, in ms, with p95 ≤ 1000. Not `published_at - claimed_at`: in `shadow` mode `claimed_at` is taken before the live Python post, so that span would include Python's own Discord time (controller decision, 2026-12-17).
- **Sessions** are the distinct New York dates (`zoneinfo` `America/New_York`) of `shadow_sent` lines published between 09:30 and 16:00 ET. At least 5 are needed. **Open burst:** a window `[t, t + 300 s)` that starts at a `shadow_sent` line of `kind == "alert"` and phase `single` or `simple`, published 09:30–10:00 ET, and holds ≥ 5 distinct such `event_id`s. Too few sessions or no burst both FAIL, with "extend the shadow run" in the reason (spec: extend until one occurs).
- **Window filter in `main`.** The `shadow_sent` lines kept are those with `published_at` in `[since, until)`. A `shadow_result` line is kept when its `(event_id, phase)` pairs with a kept `shadow_sent` line, or (for the DLQ count) when its `handed_off_at` is in the window.
- `verdict(report)` takes `{"parity": parity(...), "latency": latency(...)}` and returns `"PASS"` or `"FAIL: " + "; ".join(reasons)`, with reasons in the order of the checks below. `main` prints a short table, then the verdict line. `--json PATH` writes `{**report, "verdict": text}`. The exit code is 0 for PASS and 1 for FAIL.

- [ ] **Step 1: Write the failing tests**

Create `tests/reports/test_alert_dispatcher_parity.py`:

```python
"""v276 V276-43: the step-2 shadow parity verdict (spec § Rollout 2)."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "alert_dispatcher_parity", ROOT / "scripts/reports/alert_dispatcher_parity.py")
rpt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rpt)

OPEN = datetime(2026, 12, 14, 14, 31, tzinfo=timezone.utc)      # Mon 09:31 ET (EST)


def _sent(eid, *, at=OPEN, phase="single", kind="plan_transition", roles=("single",),
          relay_ms=300):
    return {"type": "shadow_sent", "event_id": eid, "kind": kind, "phase": phase,
            "claimed_at": (at - timedelta(milliseconds=relay_ms + 900)).isoformat(),
            "relay_started_at": (at - timedelta(milliseconds=relay_ms)).isoformat(),
            "published_at": at.isoformat(),
            "broker_acked_at": at.isoformat(),
            "posts": [{"role": r, "digest": r[0] * 64} for r in roles]}


def _result(sent, *, kind="delivered", hop_ms=800, digest=None, roles=None):
    at = datetime.fromisoformat(sent["published_at"])
    posts = [{"role": r, "channel_id": "4242", "message_id": str(900 + i),
              "acked_at": (at + timedelta(milliseconds=hop_ms)).isoformat(),
              "digest": digest or r[0] * 64}
             for i, r in enumerate(roles or [p["role"] for p in sent["posts"]])]
    return {"type": "shadow_result", "schema_version": 1, "event_id": sent["event_id"],
            "plan_id": None, "lease_token": "tok", "phase": sent["phase"], "shadow": True,
            "kind": kind, "posts": posts if kind in ("delivered", "partial") else [],
            "handed_off_at": sent["published_at"],
            "completed_at": (at + timedelta(seconds=1)).isoformat(),
            "error": None, "retry_after_s": None, "reason": None}


def _pair(eid, **kw):
    hop = kw.pop("hop_ms", 800)
    sent = _sent(eid, **kw)
    return [sent, _result(sent, hop_ms=hop)]


def _clean_week():
    """Five sessions; day one opens with a burst of five two-post alerts."""
    lines = []
    for i in range(5):
        lines += _pair(f"A{i}", at=OPEN + timedelta(seconds=30 * i), kind="alert",
                       roles=("mirror", "full"))
    for day in range(5):
        lines += _pair(f"T{day}", at=OPEN + timedelta(days=day, hours=1))
    return lines


def _ids(lines):
    return {line["event_id"] for line in lines if line["type"] == "shadow_sent"}


def _report(lines, ids=None):
    return {"parity": rpt.parity(lines, _ids(lines) if ids is None else ids),
            "latency": rpt.latency(lines)}


def test_load_shadow_skips_blank_malformed_and_untyped_lines(tmp_path):
    path = tmp_path / "shadow.jsonl"
    good = _sent("E1")
    path.write_text("\n".join(["", json.dumps(good), "{not json", json.dumps({"x": 1}),
                               json.dumps(_result(good))]) + "\n", encoding="utf-8")
    assert [line["type"] for line in rpt.load_shadow(path)] == ["shadow_sent", "shadow_result"]
    assert rpt.load_shadow(tmp_path / "absent.jsonl") == []


def test_parity_matches_on_roles_and_digests_never_on_channels():
    lines = _clean_week()
    out = rpt.parity(lines, _ids(lines))
    assert out == {"delivered_rows": 10, "matched_rows": 10, "mismatches": [], "dlq": 0}


def test_parity_names_each_failure_and_counts_the_dlq():
    lines = []
    for eid in ("R0", "R1", "R2", "R3", "R4"):
        lines.append(_sent(eid, roles=("mirror", "full"), kind="alert"))
    s = {line["event_id"]: line for line in lines}
    lines += [_result(s["R1"], kind="retryable"), _result(s["R2"], roles=["mirror"]),
              _result(s["R3"], roles=["full", "mirror"]), _result(s["R4"], digest="0" * 64),
              _result(_sent("X9"), kind="rejected")]
    out = rpt.parity(lines, {"R0", "R1", "R2", "R3", "R4", "R5"})
    assert out["matched_rows"] == 0 and out["dlq"] == 1
    assert [(m["event_id"], m["reason"]) for m in out["mismatches"]] == [
        ("R0", "no_result"), ("R1", "result_retryable"), ("R2", "post_count"),
        ("R3", "roles"), ("R4", "digest"), ("R5", "no_shadow_copy")]


def test_parity_pairs_by_phase_and_prefers_the_delivered_result():
    simple = _sent("P1", phase="simple", kind="alert", roles=("mirror",))
    full = _sent("P1", phase="full", kind="alert", roles=("full",), at=OPEN + timedelta(minutes=2))
    lines = [simple, full, _result(simple, kind="expired"), _result(simple), _result(full)]
    assert rpt.parity(lines, {"P1"})["matched_rows"] == 1
    assert rpt.parity(lines[:4], {"P1"})["mismatches"] == [
        {"event_id": "P1", "phase": "full", "reason": "no_result"}]


def test_latency_groups_by_role_with_nearest_rank_percentiles():
    lines = []
    for ms in range(1, 101):
        lines += _pair(f"L{ms}", at=OPEN + timedelta(minutes=10 * ms), hop_ms=ms)
    hop = rpt.latency(lines)["hop_ms"]
    assert hop["single"] == {"n": 100, "p95": 95.0, "p99": 99.0} == hop["overall"]
    assert hop["mirror"] == {"n": 0, "p95": None, "p99": None}


def test_busiest_window_and_relay_cost():
    lines = (_pair("B1", hop_ms=100) + _pair("B2", hop_ms=200, relay_ms=1500)
             + _pair("B3", hop_ms=9000) + _pair("B4", at=OPEN + timedelta(minutes=10), hop_ms=50))
    out = rpt.latency(lines)
    assert out["busiest_5min"] == {"start": OPEN.isoformat(), "n": 3, "p99": 9000.0}
    assert out["relay_ms"] == {"n": 4, "p95": 1500.0}


def test_sessions_and_the_open_burst():
    out = rpt.latency(_clean_week())
    assert out["sessions"] == ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17",
                               "2026-12-18"]
    assert out["burst"] == {"start": OPEN.isoformat(), "alerts": 5}
    late = rpt.latency(_pair("Z", at=OPEN + timedelta(hours=2), kind="alert"))
    assert late["burst"] == {"start": None, "alerts": 0}


def test_verdict_passes_a_clean_week():
    assert rpt.verdict(_report(_clean_week())) == "PASS"


def test_verdict_lists_every_miss():
    lines = _pair("S1", hop_ms=6000, relay_ms=1200) + [_result(_sent("X"), kind="rejected")]
    text = rpt.verdict(_report(lines, {"S1", "S2"}))
    assert text.startswith("FAIL: ")
    for reason in ("1 parity mismatch", "dlq 1", "overall hop p95 6000 ms > 2000",
                   "overall hop p99 6000 ms > 5000", "single hop p95 6000 ms > 2000",
                   "relay p95 1200 ms > 1000", "sessions 1 < 5 (extend the shadow run)",
                   "no open burst of >= 5 alerts in 5 min (extend the shadow run)"):
        assert reason in text
    assert rpt.verdict(_report([], set())).startswith("FAIL: no delivered rows")


def test_delivered_statement_counts_only_posted_rows_in_the_window():
    sql = str(rpt._delivered_statement(OPEN, OPEN + timedelta(days=5)).compile(
        dialect=postgresql.dialect()))
    assert "manual_close_notify.delivered_at >=" in sql
    assert "manual_close_notify.delivered_at <" in sql
    assert "delivered_message_id" in sql and "~" in sql


def test_main_filters_the_window_and_sets_the_exit_code(tmp_path, monkeypatch, capsys):
    log = tmp_path / "shadow.jsonl"
    early = _pair("OLD", at=OPEN - timedelta(days=1))
    log.write_text("".join(json.dumps(x) + "\n" for x in early + _clean_week()),
                   encoding="utf-8")
    seen = []
    monkeypatch.setattr(rpt, "delivered_ids",
                        lambda since, until: seen.append((since, until)) or _ids(_clean_week()))
    out = tmp_path / "r.json"
    argv = ["--log", str(log), "--since", OPEN.isoformat(),
            "--until", (OPEN + timedelta(days=5)).isoformat(), "--json", str(out)]
    assert rpt.main(argv) == 0
    assert seen == [(OPEN, OPEN + timedelta(days=5))]
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["verdict"] == "PASS" and report["parity"]["delivered_rows"] == 10
    assert capsys.readouterr().out.rstrip().endswith("PASS")
    monkeypatch.setattr(rpt, "delivered_ids", lambda since, until: {"MISSING"})
    assert rpt.main(argv) == 1


def test_main_refuses_a_naive_since(tmp_path):
    with pytest.raises(SystemExit) as exc:
        rpt.main(["--log", str(tmp_path / "x"), "--since", "2026-12-14T14:31:00"])
    assert exc.value.code == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/reports/test_alert_dispatcher_parity.py`
Expected: FAIL. The collection error is `FileNotFoundError` on `scripts/reports/alert_dispatcher_parity.py`.

- [ ] **Step 3: Implement `scripts/reports/alert_dispatcher_parity.py`**

The module follows the shared conventions in this part's header. Its constants are `SENT = "shadow_sent"`, `RESULT = "shadow_result"`, `HOP_P95_MS = 2000`, `HOP_P99_MS = 5000`, `BUSY_P99_MS = 8000`, `RELAY_P95_MS = 1000`, `MIN_SESSIONS = 5`, `MIN_BURST = 5`, `WINDOW_S = 300`, `ROLES = ("mirror", "full", "single")` and `_ET = ZoneInfo("America/New_York")`. Times are parsed with `datetime.fromisoformat`, and the module never imports `swingbot.commands` at the top level (finding of part 3: the package imports discord.py modules). `_default_log()` imports `kafka_envelope.SHADOW_LOG` inside the function and returns `ROOT / SHADOW_LOG`.

- `load_shadow(path)`: a missing file returns `[]`. Each stripped, non-empty line goes through `json.loads`. A `JSONDecodeError`, a non-dict or a `type` outside `(SENT, RESULT)` is skipped. The count of skipped lines goes to stderr once.
- `parity(lines, delivered_ids)` follows the Decisions. `_results(lines) -> dict[tuple[str, str], dict]` keeps a `delivered` result over any other for the same pair. `_check(sent, result) -> str | None` returns the first failing reason. Mismatches are sorted by `(event_id, phase or "")`.
- `latency(lines)` builds `_hops(lines) -> list[tuple[datetime, str, float]]` (time, role, ms) from delivered results, and `_group(values) -> {"n", "p95", "p99"}` with floats rounded to 1 decimal. `_busiest(hops)` and `_burst(sent_lines)` use a two-pointer sweep over the sorted times. Neither is quadratic: a week of shadow lines is in the thousands.
- `verdict(report)`: reasons are gathered by three helpers, `_parity_reasons`, `_latency_reasons` and `_coverage_reasons`, so each stays well under complexity 15. The wording is exactly what the test asserts: `"<n> parity mismatch(es)"`, `"dlq <n>"`, `"<group> hop p95 <v> ms > 2000"` (the value `:.0f`), `"busiest 5 min hop p99 <v> ms > 8000"`, `"relay p95 <v> ms > 1000"`, `"no hop samples"`, `"no relay samples"`, `"sessions <n> < 5 (extend the shadow run)"`, `"no open burst of >= 5 alerts in 5 min (extend the shadow run)"`, and first of all `"no delivered rows in the window"` when `delivered_rows == 0`.
- `_delivered_statement(since, until)`: `sa.select(manual_close_notify.c.event_id).where(manual_close_notify.c.delivered_at >= since, manual_close_notify.c.delivered_at < until, manual_close_notify.c.doc["delivered_message_id"].astext.op("~")("^[0-9]+$"))`. `delivered_ids(since, until)` runs it on `get_engine().connect()` and returns the set.
- `main(argv=None)`: `argparse` with `--log` (default None, resolved to `_default_log()` only when omitted), `--since` (required), `--until` (default `datetime.now(timezone.utc)`), and `--json`. `_aware(text)` parses with `fromisoformat` and calls `parser.error("naive timestamp: ...")` when `tzinfo` is None. Then it applies the window filter, calls `delivered_ids(since, until)`, builds `{"window": {"since", "until"}, "parity", "latency"}`, prints `_render(report)` (one line per hop group, the busiest window, relay cost, sessions and burst) and the verdict line, writes `--json`, and returns `0 if text == "PASS" else 1`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/reports/test_alert_dispatcher_parity.py`
Expected: PASS, 12 passed.

Run: `python scripts/dev/complexity_gate.py`
Expected: no function of `scripts/reports/alert_dispatcher_parity.py` listed.

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/alert_dispatcher_parity.py tests/reports/test_alert_dispatcher_parity.py
git commit -m "feat(v276): shadow parity report for rollout step 2"
```

### Task V276-44: Capacity sampler: one read-only VM sample a minute, resumable

**Model:** sonnet — text parsing of four fixed command outputs plus a resumable minute loop, all faked in tests.

Split for the 20 KB cap: the sampler is here, and the gate report (`capacity_gate.py`) is V276-44b. Both are in the ledger's V276-44 row.

**Files:**
- Create: `scripts/ops/capacity_sample.py`
- Create: `tests/scripts/test_capacity_sample.py` (suite `tooling-a-d`, which owns `tests/scripts/test_[a-d]*.py`; the Global Constraints line names `tooling-e-z`, but `c` falls in a-d)

**Interfaces:**
- Consumes: `scripts/ops/ssh-hetzner.sh`, which is local and uncommitted (CLAUDE.md: every production connection goes through it). Read-only commands on the VM: `/proc/meminfo`, `vmstat`, `docker stats`, `docker inspect`, and `tail` of `/opt/swing-bot/data/scan_telemetry.jsonl`. That file is the bot's own scan-duration record (`swingbot/core/scanning/telemetry.py::TELEMETRY_PATH`, rows `{"at", "duration_s", ...}`, written by `scan_run.py` at each scan's end).
- Produces (ledger, final): `capacity_sample.main(argv=None) -> int`. It appends one JSONL line per 60 s and resumes after a restart. Also `parse_bundle(text) -> dict`, `sample(pass_name, run, now) -> dict`, `sampled_minutes(path) -> set[str]` and `remote_command() -> str`. **The line shape V276-44b reads:**
  - a good sample: `{"at": <UTC ISO, the minute>, "pass": "A"|"B"|"C"|"D", "mem_available_mb": int, "swap_used_mb": int, "si": float, "so": float, "containers": {name: {"cpu_pct": float, "mem_mb": float}}, "restarts": {name: int}, "oom_killed": [name, ...], "scans": [{"at": str, "duration_s": float}]}`
  - a failed sample: `{"at", "pass", "error": "<ExceptionType>: <message>"}`

**Decisions this task pins (spec § Capacity gate; index Handoff: capacity):**
- **Where it runs.** It runs on the operator's machine. Once a minute it runs `<Git bash> <ssh> "bash -s"` through `subprocess.run` (timeout 45 s, `check=True`) with `remote_command()` on stdin. Never pass the command as an argument: the wrapper expands `$(docker ps -aq)` on this machine, which leaves the container state empty. Never start a bare `bash` from Python on Windows: it is WSL's, where the wrapper cannot run. Both were reproduced on 2026-12-17, and the form below was checked against the VM the same day. Nothing is installed, written or scheduled on the VM, so a pass is read-only, as the spec requires. The controller starts it in the background at 14:25 UTC for a session (`--until 21:00`). A restart resumes into the same file.
- **Units** are `free -m`'s (MiB, kB // 1024), which is what the spec's "MB" bars mean. `mem_available_mb = MemAvailable // 1024`, and `swap_used_mb = (SwapTotal - SwapFree) // 1024`. `si`/`so` are the means of `vmstat 1 5`'s last four rows. The first row is the since-boot average and is dropped. Columns are found by the header names `si`/`so`. Docker memory `712.3MiB` / `1.2GiB` / `512KiB` / `0B` becomes MiB (`GiB` × 1024, `KiB` / 1024, `B` / 1048576). A CPU like `99.53%` becomes 99.53. `mem_mb` is rounded to 1 decimal (`1.2GiB` → 1228.8 exactly).
- **Sections.** The remote command prints `@@meminfo`, `@@vmstat`, `@@stats`, `@@state` and `@@scans` before each part. A missing section makes the line an error `ValueError: missing_section:<name>`. An `@@state` section with no container row is an error too, `ValueError: empty_section:state`, or the gate would pass its restart and OOM bars on nothing. Scan rows that are not JSON, or that have no numeric `duration_s` (deploy markers), are dropped. Container names lose their leading `/` (`docker inspect`'s `.Name`).
- **Resume.** `sampled_minutes(path)` collects the `at` of every parseable line, error lines included: a minute that has passed is never taken twice. Each loop pass takes `now = _now()`. When `now >= until` it returns 0. When the minute `now.replace(second=0, microsecond=0)` is not yet sampled, it samples, appends (`open(..., "a")`, then `flush`) and records the minute. Then, unless `--once`, it calls `_sleep(60 - now.second - now.microsecond / 1e6)`. The file is the checkpoint, and the process holds nothing that a restart would lose (CLAUDE.md: long runs persist each unit).
- `sample()` never raises. Any `Exception` from the runner or the parser becomes the error line, so a dropped SSH connection costs one minute, not the pass.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_capacity_sample.py`:

```python
"""v276 V276-44: the capacity sampler (spec § Capacity gate) -- read-only, one
line a minute, resumable."""
from __future__ import annotations

import importlib.util
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("capacity_sample",
                                               ROOT / "scripts/ops/capacity_sample.py")
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)

T = datetime(2026, 12, 21, 14, 41, 20, tzinfo=timezone.utc)
BUNDLE = """@@meminfo
MemAvailable:    1187340 kB
SwapTotal:       2097148 kB
SwapFree:        2045948 kB
@@vmstat
procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----
 r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st
 1  0  51200 210000  90000 900000    3    1    20    40  300  500 20  5 74  1  0
 2  0  51200 209000  90000 900100   10    0     0    12  310  520 55  6 39  0  0
 1  0  51200 208000  90000 900200   20    4     0     8  290  480 50  5 45  0  0
 1  0  51200 208500  90000 900300    0    0     0     4  280  470 48  4 48  0  0
 1  0  51200 208700  90000 900400   30    0     0     0  285  475 47  4 49  0  0
@@stats
swing-bot|99.53%|712.3MiB / 3.725GiB
swing-db|12.10%|1.2GiB / 3.725GiB
alert-dispatcher|0.40%|512KiB / 288MiB
@@state
/swing-bot|0|false
/swing-db|0|false
/alert-dispatcher|1|true
@@scans
{"at": "2026-12-21T14:40:00+00:00", "duration_s": 61.5, "tickers": 92}
{"type": "deploy", "at": "2026-12-21T14:40:30+00:00"}
not json
"""


def test_the_remote_command_only_reads():
    cmd = cs.remote_command()
    for marker in ("@@meminfo", "@@vmstat", "@@stats", "@@state", "@@scans"):
        assert f"echo {marker}" in cmd
    assert "/opt/swing-bot/data/scan_telemetry.jsonl" in cmd
    assert "vmstat 1 5" in cmd and "docker stats --no-stream" in cmd
    for verb in (">", "rm ", "kill", "restart", "up -d", "env_set", "tee ", "sed -i", "crontab"):
        assert verb not in cmd


def test_parse_bundle_reads_every_section():
    out = cs.parse_bundle(BUNDLE)
    assert out == {
        "mem_available_mb": 1159, "swap_used_mb": 50, "si": 15.0, "so": 1.0,
        "containers": {"swing-bot": {"cpu_pct": 99.53, "mem_mb": 712.3},
                       "swing-db": {"cpu_pct": 12.1, "mem_mb": 1228.8},
                       "alert-dispatcher": {"cpu_pct": 0.4, "mem_mb": 0.5}},
        "restarts": {"swing-bot": 0, "swing-db": 0, "alert-dispatcher": 1},
        "oom_killed": ["alert-dispatcher"],
        "scans": [{"at": "2026-12-21T14:40:00+00:00", "duration_s": 61.5}]}


@pytest.mark.parametrize("text,mib", [("712.3MiB", 712.3), ("1.5GiB", 1536.0),
                                      ("512KiB", 0.5), ("0B", 0.0), ("2097152B", 2.0)])
def test_docker_sizes_become_mib(text, mib):
    assert cs._mib(text) == pytest.approx(mib)


def test_a_missing_section_is_an_error_line():
    text = BUNDLE.replace("@@vmstat", "@@nothing")
    line = cs.sample("B", lambda cmd: text, T)
    assert line == {"at": "2026-12-21T14:41:00+00:00", "pass": "B",
                    "error": "ValueError: missing_section:vmstat"}


def test_an_empty_container_state_is_an_error_line():
    head, rest = BUNDLE.split("@@state\n")
    text = head + "@@state\n@@scans\n" + rest.split("@@scans\n")[1]
    assert cs.sample("B", lambda cmd: text, T)["error"] == "ValueError: empty_section:state"


def test_a_failed_ssh_call_never_raises():
    def run(cmd):
        raise subprocess.TimeoutExpired(cmd="ssh", timeout=45)
    line = cs.sample("A", run, T)
    assert line["error"].startswith("TimeoutExpired: ") and line["pass"] == "A"


def test_a_good_sample_carries_the_minute_and_the_pass():
    line = cs.sample("C", lambda cmd: BUNDLE, T)
    assert line["at"] == "2026-12-21T14:41:00+00:00" and line["pass"] == "C"
    assert line["mem_available_mb"] == 1159 and "error" not in line


def test_main_resumes_skips_a_sampled_minute_and_stops_at_until(tmp_path, monkeypatch):
    out = tmp_path / "pass-b.jsonl"
    out.write_text(json.dumps({"at": "2026-12-21T14:41:00+00:00", "pass": "B",
                               "error": "x"}) + "\n", encoding="utf-8")
    clock = iter([T, datetime(2026, 12, 21, 14, 42, 5, tzinfo=timezone.utc),
                  datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)])
    slept, calls = [], []
    monkeypatch.setattr(cs, "_now", lambda: next(clock))
    monkeypatch.setattr(cs, "_sleep", slept.append)
    monkeypatch.setattr(cs, "_ssh_runner",
                        lambda ssh: lambda cmd: calls.append(ssh) or BUNDLE)
    assert cs.main(["--pass", "B", "--out", str(out), "--until", "21:00",
                    "--ssh", "scripts/ops/ssh-hetzner.sh"]) == 0
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert [x["at"] for x in lines] == ["2026-12-21T14:41:00+00:00",
                                        "2026-12-21T14:42:00+00:00"]
    assert calls == ["scripts/ops/ssh-hetzner.sh"]
    assert slept == [pytest.approx(40.0), pytest.approx(55.0)]
    assert cs.sampled_minutes(out) == {"2026-12-21T14:41:00+00:00",
                                       "2026-12-21T14:42:00+00:00"}


def test_once_takes_one_sample_and_exits(tmp_path, monkeypatch):
    out = tmp_path / "nested" / "pass-a.jsonl"
    monkeypatch.setattr(cs, "_now", lambda: T)
    monkeypatch.setattr(cs, "_sleep", lambda s: pytest.fail("slept"))
    monkeypatch.setattr(cs, "_ssh_runner", lambda ssh: lambda cmd: BUNDLE)
    assert cs.main(["--pass", "A", "--out", str(out), "--once"]) == 0
    assert len(out.read_text(encoding="utf-8").splitlines()) == 1


def test_the_ssh_runner_sends_the_command_on_stdin_with_a_timeout(monkeypatch):
    seen = {}

    def fake_run(args, **kw):
        seen.update(args=args, **kw)
        return subprocess.CompletedProcess(args, 0, stdout="ok", stderr="")
    monkeypatch.setattr(cs.subprocess, "run", fake_run)
    monkeypatch.setattr(cs, "_git_bash", lambda: "git-bash")
    assert cs._ssh_runner("scripts/ops/ssh-hetzner.sh")("echo $(hostname)") == "ok"
    assert seen["args"] == ["git-bash", "scripts/ops/ssh-hetzner.sh", "bash -s"]
    assert seen["input"] == "echo $(hostname)"
    assert seen["timeout"] == 45 and seen["check"] is True and seen["text"] is True


def test_git_bash_is_found_beside_git_and_falls_back_to_bash(tmp_path, monkeypatch):
    for name in ("cmd/git.exe", "bin/bash.exe"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).touch()
    monkeypatch.setattr(cs.shutil, "which", lambda name: str(tmp_path / "cmd/git.exe"))
    assert Path(cs._git_bash()) == (tmp_path / "bin/bash.exe").resolve()
    monkeypatch.setattr(cs.shutil, "which", lambda name: None)
    assert cs._git_bash() == "bash"


def test_an_unknown_pass_is_a_usage_error(tmp_path):
    with pytest.raises(SystemExit) as exc:
        cs.main(["--pass", "E", "--out", str(tmp_path / "x.jsonl")])
    assert exc.value.code == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_capacity_sample.py`
Expected: FAIL. The collection error is `FileNotFoundError` on `scripts/ops/capacity_sample.py`.

- [ ] **Step 3: Implement `scripts/ops/capacity_sample.py`**

The docstring gives usage `python scripts/ops/capacity_sample.py --pass A|B|C|D --out logs/v276-capacity-<pass>-<date>.jsonl [--until 21:00] [--ssh scripts/ops/ssh-hetzner.sh] [--once]` and says it is read-only and resumable. The module needs no `swingbot` import. Constants: `PASSES = ("A", "B", "C", "D")`, `SECTIONS = ("meminfo", "vmstat", "stats", "state", "scans")`, `TELEMETRY = "/opt/swing-bot/data/scan_telemetry.jsonl"`, `SSH_TIMEOUT_S = 45`, `DEFAULT_SSH = "scripts/ops/ssh-hetzner.sh"`.

`remote_command()` joins these with `"; "`, verbatim:

```python
_REMOTE = (
    "echo @@meminfo", "grep -E '^(MemAvailable|SwapTotal|SwapFree):' /proc/meminfo",
    "echo @@vmstat", "vmstat 1 5",
    "echo @@stats", "docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}'",
    "echo @@state",
    "docker inspect --format '{{.Name}}|{{.RestartCount}}|{{.State.OOMKilled}}' $(docker ps -aq)",
    "echo @@scans", f"tail -n 5 {TELEMETRY}",
)
```

Helpers, one per section and each under complexity 15: `split_sections(text) -> dict[str, list[str]]` (raises `ValueError(f"missing_section:{name}")` for the first absent name, in `SECTIONS` order), `_meminfo(lines)`, `_vmstat(lines)` (the header row is the one whose split contains `"si"`, and the data rows follow it), `_mib(text)`, `_stats(lines)`, `_state(lines) -> tuple[dict, list]` (raises `ValueError("empty_section:state")` when no row parses), `_scans(lines)`. `parse_bundle(text)` returns the dict in exactly the test's key set. `sample(pass_name, run, now)` returns `{"at": minute.isoformat(), "pass": pass_name, **parse_bundle(run(remote_command()))}`, or the error line built from `f"{type(exc).__name__}: {exc}"`. `_ssh_runner(ssh)` is the verbatim block below (the module imports `shutil`). `_now()` is `datetime.now(timezone.utc)`, and `_sleep` is `time.sleep`. `main` creates the parent directory of `--out`, parses `--until` `HH:MM` into an aware UTC datetime on the date of the first loop pass's `now` (no extra `_now()` call: the test's clock yields exactly one value per pass), and runs the loop in the Decisions.

```python
def _git_bash() -> str:
    """Git's bash on Windows (System32's is WSL, where the wrapper cannot run), else bash."""
    git = shutil.which("git")
    for parent in Path(git).resolve().parents if git else ():
        if (parent / "bin" / "bash.exe").exists():
            return str(parent / "bin" / "bash.exe")
    return "bash"


def _ssh_runner(ssh: str):
    """The command goes over stdin: the wrapper would expand its $(...) on this machine."""
    return lambda cmd: subprocess.run([_git_bash(), ssh, "bash -s"], input=cmd, text=True,
                                      capture_output=True, timeout=SSH_TIMEOUT_S, check=True).stdout
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_capacity_sample.py`
Expected: PASS, 16 passed (5 of them from the parametrised size test).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/capacity_sample.py tests/scripts/test_capacity_sample.py
git commit -m "feat(v276): read-only capacity sampler for the rollout gate"
```

### Task V276-44b: Capacity gate report: pass A against a candidate pass

**Model:** sonnet — aggregates over V276-44's line shape against the spec's fixed bars; no I/O beyond two files.

Split from V276-44 for the 20 KB cap (ledger row V276-44: `capacity_gate.verdict`, `capacity_gate.main`).

**Files:**
- Create: `scripts/reports/capacity_gate.py`
- Create: `tests/reports/test_capacity_gate.py`

**Interfaces:**
- Consumes: V276-44's sample lines. A good line is `{"at", "pass", "mem_available_mb", "swap_used_mb", "si", "so", "containers", "restarts": {name: int}, "oom_killed": [name], "scans": [{"at", "duration_s"}]}`, and an error line is `{"at", "pass", "error"}`.
- Produces (ledger, final): `capacity_gate.verdict(baseline: list[dict], candidate: list[dict]) -> dict`; `capacity_gate.main(argv=None) -> int`. Also `load(path) -> list[dict]` and `summary(lines) -> dict`. V276-48..V276-51 run `main` for passes B, C and D.

**Decisions this task pins (spec § Capacity gate):**
- **Bars, on the candidate pass:** minimum `mem_available_mb` ≥ 300. Maximum `swap_used_mb` ≤ 200. The mean of the per-sample `si` is < 50 pages/s. The scan p95 is ≤ `round(baseline_p95 × 1.10, 1)`. No container restarted: a name's `restarts` maximum exceeds its minimum across the pass. No `oom_killed` name appears in any sample. The constants are `MEM_FLOOR_MB = 300`, `SWAP_CEIL_MB = 200`, `SI_CEIL = 50`, `SCAN_FACTOR = 1.10`.
- **Scans** are de-duplicated across a pass by their `at`: the sampler tails 5 rows each minute, so one scan appears in several samples. The p95 is the nearest rank over the distinct `duration_s`.
- **A full session** ("measured during a full NY session", 14:30–21:00 UTC, 390 minutes) means at least `MIN_SAMPLES = 360` good lines and at least `MIN_SCANS = 10` distinct scans in **each** pass. Below either floor the verdict is `INCOMPLETE`, whatever the bars say, because a short pass cannot clear a step. The reasons name the pass: `"baseline: 200 samples < 360"`, `"candidate: 4 scans < 10"`.
- `verdict()` returns `{"verdict": "PASS"|"FAIL"|"INCOMPLETE", "reasons": [str], "checks": [{"name", "value", "bar", "ok"}], "baseline": summary, "candidate": summary}`. The checks are named `mem_available_min_mb`, `swap_used_max_mb`, `si_mean`, `scan_p95_s`, `restarted`, `oom_killed`, in that order. The FAIL reasons are worded exactly as the tests assert.
- `summary(lines)` = `{"samples", "errors", "mem_available_min_mb", "swap_used_max_mb", "si_mean", "scans", "scan_p95_s", "restarted", "oom_killed"}`. `si_mean` is rounded to 1 decimal, and every value is None when the pass has no good line.
- `main` prints both passes side by side (pass A and the candidate, one row per summary key), then `verdict: <V>` and each reason. On FAIL it prints the next step verbatim: `Next: roll this rollout step back (spec § Rollback) and give the partner both passes' numbers above.` On INCOMPLETE it prints `Next: repeat the short pass on the next full session; nothing is rolled back.` The text never suggests a bigger server (index Handoff: a resize is billed and is never proposed). Exit codes: 0 PASS, 1 FAIL, 3 INCOMPLETE. `--json PATH` writes the verdict dict.

- [ ] **Step 1: Write the failing tests**

Create `tests/reports/test_capacity_gate.py`:

```python
"""v276 V276-44b: the capacity gate (spec § Capacity gate) -- pass A against
pass B, C or D."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("capacity_gate",
                                               ROOT / "scripts/reports/capacity_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

START = datetime(2026, 12, 21, 14, 30, tzinfo=timezone.utc)


def _pass(name="B", n=390, *, mem=900, swap=20, si=2.0, scan_s=60.0, restarts=None,
          oom_at=None, every=15):
    lines = []
    for minute in range(n):
        at = START + timedelta(minutes=minute)
        scans = [{"at": (at - timedelta(minutes=k * every)).isoformat(), "duration_s": scan_s}
                 for k in range(3) if minute >= k * every and minute % every == 0]
        lines.append({"at": at.isoformat(), "pass": name, "mem_available_mb": mem,
                      "swap_used_mb": swap, "si": si, "so": 0.0, "containers": {},
                      "restarts": {"swing-bot": (restarts or {}).get(minute, 0)},
                      "oom_killed": ["swing-bot"] if minute == oom_at else [],
                      "scans": scans})
    return lines


def _check(result, name):
    return next(c for c in result["checks"] if c["name"] == name)


def test_summary_dedups_scans_and_skips_error_lines():
    lines = _pass(n=31) + [{"at": "x", "pass": "B", "error": "TimeoutExpired: t"}]
    lines[3]["mem_available_mb"] = 410
    lines[4]["swap_used_mb"] = 75
    out = gate.summary(lines)
    assert out["samples"] == 31 and out["errors"] == 1
    assert out["scans"] == 3 and out["scan_p95_s"] == 60.0
    assert out["mem_available_min_mb"] == 410 and out["swap_used_max_mb"] == 75
    assert out["restarted"] == [] and out["oom_killed"] == []
    assert gate.summary([])["mem_available_min_mb"] is None


def test_pass_when_every_bar_holds():
    result = gate.verdict(_pass("A"), _pass("B", mem=300, swap=200, si=49.9, scan_s=66.0))
    assert result["verdict"] == "PASS" and result["reasons"] == []
    assert [c["name"] for c in result["checks"]] == [
        "mem_available_min_mb", "swap_used_max_mb", "si_mean", "scan_p95_s",
        "restarted", "oom_killed"]
    assert _check(result, "scan_p95_s") == {"name": "scan_p95_s", "value": 66.0,
                                            "bar": 66.0, "ok": True}


@pytest.mark.parametrize("kw,reason", [
    ({"mem": 299}, "min MemAvailable 299 MB < 300"),
    ({"swap": 201}, "swap used max 201 MB > 200"),
    ({"si": 50.0}, "si mean 50.0 >= 50"),
    ({"scan_s": 66.1}, "scan p95 66.1 s > 66.0 s (pass A 60.0 s x 1.10)"),
    ({"restarts": {200: 1}}, "restarted: swing-bot"),
    ({"oom_at": 100}, "oom killed: swing-bot"),
])
def test_each_bar_fails_with_its_reason(kw, reason):
    result = gate.verdict(_pass("A"), _pass("B", **kw))
    assert result["verdict"] == "FAIL"
    assert result["reasons"] == [reason]


def test_a_short_pass_is_incomplete_even_when_the_bars_fail():
    result = gate.verdict(_pass("A", n=200), _pass("B", mem=100, every=60))
    assert result["verdict"] == "INCOMPLETE"
    assert result["reasons"][:2] == ["baseline: 200 samples < 360", "candidate: 7 scans < 10"]


def test_main_prints_both_passes_and_sets_the_exit_code(tmp_path, capsys):
    base, good, bad = (tmp_path / f"{n}.jsonl" for n in ("a", "b", "c"))
    for path, lines in ((base, _pass("A")), (good, _pass("B")), (bad, _pass("B", mem=250))):
        path.write_text("".join(json.dumps(x) + "\n" for x in lines) + "\n", encoding="utf-8")
    assert gate.main(["--baseline", str(base), "--candidate", str(good)]) == 0
    out = capsys.readouterr().out
    assert "verdict: PASS" in out and "mem_available_min_mb" in out and "Next:" not in out
    report = tmp_path / "gate.json"
    assert gate.main(["--baseline", str(base), "--candidate", str(bad),
                      "--json", str(report)]) == 1
    out = capsys.readouterr().out
    assert "min MemAvailable 250 MB < 300" in out
    assert "Next: roll this rollout step back (spec § Rollback)" in out
    assert "resize" not in out.lower() and "upgrade" not in out.lower()
    assert json.loads(report.read_text(encoding="utf-8"))["verdict"] == "FAIL"
    short = tmp_path / "short.jsonl"
    short.write_text(json.dumps(_pass("B", n=1)[0]) + "\n", encoding="utf-8")
    assert gate.main(["--baseline", str(base), "--candidate", str(short)]) == 3
    out = capsys.readouterr().out
    assert "Next: repeat the short pass" in out and "roll this" not in out


def test_load_skips_blank_and_malformed_lines(tmp_path):
    path = tmp_path / "p.jsonl"
    path.write_text('\n{"at": "a", "pass": "A", "error": "e"}\n{broken\n', encoding="utf-8")
    assert gate.load(path) == [{"at": "a", "pass": "A", "error": "e"}]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/reports/test_capacity_gate.py`
Expected: FAIL. The collection error is `FileNotFoundError` on `scripts/reports/capacity_gate.py`.

- [ ] **Step 3: Implement `scripts/reports/capacity_gate.py`**

The module follows the shared conventions in this part's header. It needs no `swingbot` import. The docstring gives usage `python scripts/reports/capacity_gate.py --baseline logs/v276-capacity-A-<date>.jsonl --candidate logs/v276-capacity-B-<date>.jsonl [--json out.json]`. `load(path)` reads the JSONL lines, skipping blank and undecodable ones. `summary(lines)` splits good and error lines (good = no `"error"` key). It uses `_distinct_scans(good) -> list[float]` (a dict keyed by scan `at`), `_restarted(good) -> list[str]` (sorted names whose `restarts` max > min) and `_oom(good) -> list[str]` (sorted union). `verdict(baseline, candidate)` gathers `_coverage_reasons(label, summary)` for both passes first (`INCOMPLETE` when any), and then `_checks(base, cand) -> list[dict]`. A failed check's reason comes from a small `_REASONS` dict of format strings keyed by check name:

```python
_REASONS = {
    "mem_available_min_mb": "min MemAvailable {value} MB < 300",
    "swap_used_max_mb": "swap used max {value} MB > 200",
    "si_mean": "si mean {value:.1f} >= 50",
    "scan_p95_s": "scan p95 {value} s > {bar} s (pass A {base} s x 1.10)",
    "restarted": "restarted: {names}",
    "oom_killed": "oom killed: {names}",
}
```

`main` takes `--baseline`, `--candidate` and `--json`, prints the table, the verdict and the reasons (plus the verdict's `Next:` line when it is not PASS), and returns the exit code from `{"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}`. When the coverage check fails, the bars are still evaluated and listed under `checks`, so the partner sees both.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/reports/test_capacity_gate.py`
Expected: PASS, 11 passed (6 of them from the parametrised bar test).

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/capacity_gate.py tests/reports/test_capacity_gate.py
git commit -m "feat(v276): capacity gate report against pass A"
```

### Task V276-45: Event-stream check, the judgement: coverage and plan-state agreement

**Model:** sonnet — pure set and field comparisons over shapes pinned by V276-19, V276-20 and V276-32/34.

Split for the 20 KB cap. The pure judgement (coverage, state agreement, the plan facts and the skip replay) is here. The I/O and `main` (the Kafka read, the row query, the HTTP fetch) are V276-45b. Both are in the ledger's V276-45 row.

**Files:**
- Create: `scripts/reports/plan_events_check.py`
- Create: `tests/reports/test_plan_events_check.py`

**Interfaces:**
- Consumes: V276-19 `plan_events.EVENT_TYPES`, `plan_events.STATUS_KINDS`, `plan_events.is_complete(row) -> bool` and `plan_events.to_plan_event(row, plan=None) -> dict | None`, which raises `ValueError("plan_missing" | "trade_without_plan" | ...)` or `jsonschema.ValidationError`. V276-20's rules: a row is marked `event_published_at` only after the broker ack, or with no event at all when `to_plan_event` refuses it, and an incomplete `alert` stub stays unmarked. V276-32/V276-34: `GET /plans/{id}/state` returns the snake_case `PlanState` (`plan_id`, `ticker`, `direction`, `entry`, `stop`, `status` ∈ `OPEN`/`CLOSED`/`CANCELLED`, `created_at` null for a plan first seen through an end event, `last_event_id`, …), or 404. Existing: `PlanStatus` `PENDING`/`ACTIVE`/`PARTIAL`/`CLOSED`/`CANCELLED` (`swingbot/core/planning/plan_types.py:6`), and plan objects with `status`, `ticker`, `direction`, `entry_price` (None for a stop entry), `trigger_price` and `stop_loss`.
- Produces (ledger, final): `distinct_coverage(rows, records, *, skipped=None) -> dict` (the ledger's `(rows, records)` plus one optional keyword); `state_mismatches(plans, fetch_state) -> list[str]`. Also `plan_facts(rows, record_ids, load_plan) -> list[dict]` and `skip_reasons(rows, record_ids, load_plan) -> dict[str, str]`, which V276-45b's `main` calls. A **record** is `{"event_id": <header value or None>, "key": str, "doc": dict | None}` (V276-45b builds it from a Kafka message), and a **row** is a `notify_queue` doc (`event_id`, `kind`, `queued_at`, `payload`, optional `event_published_at`).

**Decisions this task pins (spec § Rollout step 1; § Domain events):**
- **Distinct coverage.** The spec asks that every row of the session at or after `PLAN_EVENTS_SINCE` have exactly one **distinct** `event_id` in `plan-events.v1`. A record's id is its `event_id` header, or `doc["event_id"]` when the header is missing. Repeats of one id are legitimate (a crash between produce and mark): they are counted under `duplicates` and never fail. Each row falls in exactly one class, checked in this order: `covered` (its id is among the record ids), `skipped` (its id is in `skipped`, the poison rows V276-20 marks without an event), `waiting_fill` (`not plan_events.is_complete(row)`, an alert stub), `unpublished` (complete, with no `event_published_at`: the publisher fell behind or stopped), and `missing` (marked published, with no record). Record-side failures are `unexpected` (an id that is no row in the window, so the cutoff leaked), `header_mismatch` (`doc` is a dict and the header is absent or differs from `doc["event_id"]`; a None `doc` is only `bad_type`), and `bad_type` (`doc` is None or `doc["type"]` is not in `EVENT_TYPES`). `ok` is True only when `unpublished`, `missing`, `unexpected`, `header_mismatch` and `bad_type` are all empty. The result is `{"rows", "covered", "duplicates": {id: n}, "waiting_fill", "unpublished", "skipped": {id: reason}, "missing", "unexpected", "header_mismatch", "bad_type", "ok"}`. Every list is sorted.
- **Which plans "changed that session".** These are the payload `plan_id`s of rows whose kind is not in `STATUS_KINDS`, in first-seen queue order. A plan's expected `last_event_id` is the `event_id` of its **last** row (queue order) whose id is among the record ids. Rows with no event never move the projection. `plan_facts` returns `{"plan_id", "status", "ticker", "direction", "entry", "stop", "last_event_id"}`, where `entry` = `entry_price`, or `trigger_price` when that is None (V276-19's rule), and the floats go through `float()`. It returns `{"plan_id", "status": None}` when `load_plan` returns None.
- **State agreement**, one message per disagreement, in plan order then this check order: `"<id>: not in postgres"` (status None, nothing else checked); `"<id>: state endpoint error <ExcType>"` (fetch raised); `"<id>: no state"` (fetch returned None); `"<id>: unknown postgres status <S>"` (the status comparison is then skipped); `"<id>: status <got> != postgres <want>"`, where `PENDING`/`ACTIVE`/`PARTIAL` mean `OPEN`; and `"<id>: last_event_id <got> != <want>"` when the expected id is not None. Only when the state's `created_at` is not null (its `PlanCreated` was seen): `"<id>: <field> <got> != <want>"` for `ticker` and `direction` (equality) and for `entry` and `stop` (`abs(got - want) > 1e-6`).
- **Skip replay.** `skip_reasons` re-runs `plan_events.to_plan_event` (with `load_plan(plan_id)` for `alert` rows only, None otherwise) on every row that is not among the record ids, is complete, and carries `event_published_at`. A `ValueError` records `str(exc)`, and a `jsonschema.ValidationError` records `"schema"`. This is the same refusal V276-20 logged as `plan_event skipped`. A row that maps cleanly stays unexplained, so the coverage counts it `missing`.

- [ ] **Step 1: Write the failing tests**

Create `tests/reports/test_plan_events_check.py`:

```python
"""v276 V276-45: the rollout step-1 event-stream check (spec § Rollout 1)."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from swingbot.core.infra import plan_events

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("plan_events_check",
                                               ROOT / "scripts/reports/plan_events_check.py")
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)

Q = "2026-12-21T15:00:{:02d}+00:00"


def row(eid, kind="plan_transition", plan="p-1", *, published=True, n=0, **payload):
    out = {"event_id": eid, "kind": kind, "queued_at": Q.format(n),
           "payload": {"plan_id": plan, **payload}}
    if published:
        out["event_published_at"] = Q.format(n + 1)
    return out


def stub(eid, plan="p-2"):
    return row(eid, "alert", plan, published=False, ticker="AAPL", analysed_at=1.0,
               embed=None, simple_embed=None, chart_path=None)


def rec(eid, doc_id=None, type_="PlanEnded", header=True):
    return {"event_id": eid if header else None, "key": "p-1",
            "doc": {"event_id": doc_id or eid, "type": type_}}


def test_coverage_names_every_class_and_counts_duplicates_without_failing():
    rows = [row("E1"), stub("E2"), row("E3", published=False), row("E4"),
            row("E5", "trade_closed", None), row("E6")]
    records = [rec("E1"), rec("E1"), rec("E9"), rec("E6", doc_id="E6x")]
    out = chk.distinct_coverage(rows, records, skipped={"E5": "trade_without_plan"})
    assert out == {"rows": 6, "covered": 2, "duplicates": {"E1": 2},
                   "waiting_fill": ["E2"], "unpublished": ["E3"],
                   "skipped": {"E5": "trade_without_plan"}, "missing": ["E4"],
                   "unexpected": ["E9"], "header_mismatch": ["E6"], "bad_type": [],
                   "ok": False}


def test_coverage_is_ok_when_rows_are_covered_skipped_or_waiting():
    rows = [row("E1"), stub("E2"), row("E3", "trade_closed", None)]
    out = chk.distinct_coverage(rows, [rec("E1"), rec("E1")], skipped={"E3": "x"})
    assert out["ok"] is True and out["duplicates"] == {"E1": 2}
    assert chk.distinct_coverage([], [])["ok"] is True


def test_a_record_without_header_or_with_an_unknown_type_fails():
    rows = [row("E1"), row("E2")]
    records = [rec("E1", header=False), rec("E2", type_="PlanFilled"),
               {"event_id": "E3", "key": "k", "doc": None}]
    out = chk.distinct_coverage(rows, records)
    assert out["covered"] == 2 and out["header_mismatch"] == ["E1"]
    assert out["bad_type"] == ["E2", "E3"] and out["unexpected"] == ["E3"]
    assert out["ok"] is False


def _plan(pid, status="ACTIVE", **kw):
    base = {"plan_id": pid, "status": status, "ticker": "AAPL", "direction": "bullish",
            "entry": 187.5, "stop": 182.0, "last_event_id": "E7"}
    return {**base, **kw}


def _state(pid, status="OPEN", created=True, **kw):
    base = {"plan_id": pid, "ticker": "AAPL", "direction": "bullish", "entry": 187.5,
            "stop": 182.0, "status": status, "last_event_id": "E7",
            "created_at": "2026-12-21T15:00:00+00:00" if created else None}
    return {**base, **kw}


def test_state_mismatches_names_each_disagreement_in_order():
    states = {"ok": _state("ok"), "st": _state("st"), "le": _state("le", last_event_id="E6"),
              "fx": _state("fx", entry=187.6, ticker="MSFT"),
              "un": _state("un", "CANCELLED", created=False, ticker=None, entry=None),
              "odd": _state("odd")}

    def fetch(pid):
        if pid == "err":
            raise ConnectionError("down")
        return states.get(pid)

    plans = [_plan("ok"), {"plan_id": "gone", "status": None}, _plan("err"), _plan("none"),
             _plan("st", "CLOSED"), _plan("le"), _plan("fx"), _plan("un", "CANCELLED"),
             _plan("odd", "WEIRD")]
    assert chk.state_mismatches(plans, fetch) == [
        "gone: not in postgres", "err: state endpoint error ConnectionError",
        "none: no state", "st: status OPEN != postgres CLOSED",
        "le: last_event_id E6 != E7", "fx: ticker MSFT != AAPL", "fx: entry 187.6 != 187.5",
        "odd: unknown postgres status WEIRD"]


@pytest.mark.parametrize("status", ["PENDING", "ACTIVE", "PARTIAL"])
def test_open_postgres_statuses_mean_OPEN(status):
    assert chk.state_mismatches([_plan("p", status)], lambda pid: _state("p")) == []


def test_plan_facts_take_the_last_row_that_has_an_event():
    rows = [row("E1", "alert", "p-1", ticker="AAPL"), row("E2", n=2),
            row("E3", "market_shock", None, n=3), row("E4", "trade_closed", "p-1", n=4),
            row("E5", plan="p-2", n=5)]
    plans = {"p-1": SimpleNamespace(status="CLOSED", ticker="AAPL", direction="bullish",
                                    entry_price=None, trigger_price=187.5, stop_loss=182)}
    out = chk.plan_facts(rows, {"E1", "E2", "E5"}, plans.get)
    assert out == [{"plan_id": "p-1", "status": "CLOSED", "ticker": "AAPL",
                    "direction": "bullish", "entry": 187.5, "stop": 182.0,
                    "last_event_id": "E2"},
                   {"plan_id": "p-2", "status": None}]


def test_skip_reasons_replays_the_mapping_only_where_an_event_is_absent(monkeypatch):
    seen, loaded = [], []

    def to_plan_event(r, plan=None):
        seen.append((r["event_id"], plan))
        if r["event_id"] == "E1":
            raise ValueError("plan_missing")
        return {"event_id": r["event_id"]}

    monkeypatch.setattr(chk.plan_events, "to_plan_event", to_plan_event)
    rows = [row("E1", "alert", "p-9", ticker="X", embed={"t": 1}), row("E2"), row("E3"),
            row("E4", published=False), stub("E5")]
    out = chk.skip_reasons(rows, {"E3"}, lambda pid: loaded.append(pid))
    assert out == {"E1": "plan_missing"}
    assert seen == [("E1", None), ("E2", None)] and loaded == ["p-9"]


def test_the_status_kinds_and_types_come_from_plan_events():
    assert chk.plan_events is plan_events
    assert set(plan_events.STATUS_KINDS) == {"market_shock", "bear_regime", "intraday_trend"}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/reports/test_plan_events_check.py`
Expected: FAIL. The collection error is `FileNotFoundError` on `scripts/reports/plan_events_check.py`.

- [ ] **Step 3: Implement the judgement in `scripts/reports/plan_events_check.py`**

The module follows the shared conventions in this part's header, with `from swingbot.core.infra import plan_events` at module level (`swingbot/core` imports no discord module). Constants: `OPEN_STATUSES = frozenset({"PENDING", "ACTIVE", "PARTIAL"})`, `TERMINAL = frozenset({"CLOSED", "CANCELLED"})`, `PRICE_TOL = 1e-6`.

- `_record_id(record) -> str | None`: the header, else `(record.get("doc") or {}).get("event_id")`.
- `distinct_coverage`: count ids with `collections.Counter`. `_classify(row, ids, skipped) -> str` implements the row order in the Decisions. `_record_faults(records) -> tuple[list, list]` gives `header_mismatch` and `bad_type`. Keep each helper under complexity 15.
- `state_mismatches(plans, fetch_state)`: one `_plan_messages(plan, fetch_state) -> list[str]` per plan, built from `_status_message(pid, plan, state)` and `_field_messages(pid, plan, state)`. Catch `Exception` only around `fetch_state` and report `type(exc).__name__`. A script under `scripts/` is outside the `swallowed` ratchet, which covers `swingbot/` only.
- `plan_facts(rows, record_ids, load_plan)` and `skip_reasons(rows, record_ids, load_plan)` follow the Decisions. `skip_reasons` calls `plan_events.to_plan_event` through the module attribute (the test patches it) and imports `jsonschema` inside the function. In `skip_reasons`, `load_plan` is called only for `alert` rows, with the row's payload `plan_id`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/reports/test_plan_events_check.py`
Expected: PASS, 10 passed (3 of them from the parametrised status test).

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/plan_events_check.py tests/reports/test_plan_events_check.py
git commit -m "feat(v276): event-stream coverage and plan-state agreement checks"
```

### Task V276-45b: Event-stream check, the I/O: topic read by time, row query, state fetch, `main`

**Model:** sonnet — a bounded `confluent-kafka` read with a fake consumer, one compiled query, one HTTP GET and the wiring; no judgement of its own.

Split from V276-45 for the 20 KB cap (ledger row V276-45: `main(argv=None) -> int`).

**Files:**
- Modify (created by V276-45): `scripts/reports/plan_events_check.py`
- Modify (created by V276-45): `tests/reports/test_plan_events_check.py`

**Interfaces:**
- Consumes: V276-45 `distinct_coverage`, `state_mismatches`, `plan_facts`, `skip_reasons`; V276-1 `config.plan_events_since() -> datetime | None`, `config.KAFKA_BOOTSTRAP`; V276-12 `kafka_envelope.TOPIC_PLAN_EVENTS` (`"plan-events.v1"`); V276-34 `GET /plans/{id}/state` (404 when unknown); V276-20 `plan_event_publisher` (5 s loop); existing `alert_delivery._load_plan(plan_id)`, `swingbot.core.db.schema.manual_close_notify`, `swingbot.core.db.engine.get_engine`, `swingbot.core.db.codec.normalise`; `confluent_kafka.Consumer`, `TopicPartition` (V276-2's pin).
- Produces (ledger, final): `plan_events_check.main(argv=None) -> int` (0 = coverage `ok` and no state mismatch, 1 otherwise, 2 = usage, including an unset `PLAN_EVENTS_SINCE` with no `--since`). Also `read_records(bootstrap, since, *, factory=None, timeout_s=10.0, deadline_s=60.0) -> list[dict]`, `load_rows(since, until) -> list[dict]`, `_rows_statement(since, until)`, `fetch_state(base_url, plan_id) -> dict | None`, `TOPIC = "plan-events.v1"`, `DISPATCHER_URL = "http://alert-dispatcher:8080"`. V276-49 runs `main` in the bot container.

**Decisions this task pins (spec § Rollout step 1):**
- **`read_records` reads the module global `TOPIC` when it is called**, never as a default argument: V276-51 sets `plan_events_check.TOPIC` to read `delivery-results.v1` with the same code.
- **The read is read-only.** The consumer gets a throwaway `group.id` `f"plan-events-check-{uuid4().hex[:12]}"`, `enable.auto.commit` False and `auto.offset.reset` `earliest`, and uses `assign()`, never `subscribe()`. It commits nothing, so no group (least of all the reserved `etoro-demo-executor`) gains an offset. It seeks by time: `offsets_for_times` with `since` in epoch ms for every partition of `TOPIC` (`list_topics(TOPIC, timeout=timeout_s)`). A partition answering offset `-1` holds nothing that new and is not assigned. Each assigned partition is read up to its high watermark taken before the read (`get_watermark_offsets(tp, timeout=timeout_s)[1]`). A partition that is not caught up when `deadline_s` passes raises `TimeoutError("plan-events read incomplete: partitions [..]")`. A message whose `error()` is set raises `RuntimeError(f"kafka error {err}")`. The consumer is closed in `finally`.
- **A record** is `{"event_id": headers.get("event_id"), "key": key.decode(), "doc": json.loads(value) or None on a JSON error}`, with header values decoded as UTF-8.
- **The window.** `--since` defaults to `config.plan_events_since()`. With neither, `parser.error("PLAN_EVENTS_SINCE is unset; pass --since")` exits with 2. `--until` defaults to `now - 120 s`, so rows queued in the last two minutes, which the 5 s publisher may not have reached, are left out. Rows come from `load_rows(since, until)`: `queued_at >= since`, `< until`, ordered by `(queued_at, event_id)`, each `normalise(row.doc)`. Records keep only those whose `doc["queued_at"]` is before `until`. A record with a None `doc` is kept, so V276-45 reports it under `bad_type`.
- **Run it after the session**, in the bot container (it has the database, `kafka:9092` and `alert-dispatcher:8080`): `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/plan_events_check.py --json /app/logs/v276-events-check-<date>.json"`.
- `fetch_state` GETs `f"{base_url}/plans/{urllib.parse.quote(plan_id, safe='')}/state"` with `urllib.request.urlopen(..., timeout=5)`. An `HTTPError` with code 404 returns None, and anything else propagates (V276-45 turns it into a message). `main` prints the coverage counts, each non-empty list, the state mismatches, and `verdict: PASS` or `verdict: FAIL`. `--json` writes `{"window", "coverage", "state_mismatches", "verdict"}`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/reports/test_plan_events_check.py`. Move the new imports into the module's import block at the top, which is where the file keeps its imports:

```python
import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone

from sqlalchemy.dialects import postgresql

from swingbot import config
from swingbot.commands.scanning import kafka_envelope

SINCE = datetime(2026, 12, 21, 14, 0, tzinfo=timezone.utc)


class Msg:
    def __init__(self, partition, offset, eid, doc, err=None):
        self._p, self._o, self._eid, self._doc, self._err = partition, offset, eid, doc, err

    def error(self):
        return self._err

    def partition(self):
        return self._p

    def offset(self):
        return self._o

    def key(self):
        return b"p-1"

    def value(self):
        return self._doc if isinstance(self._doc, bytes) else json.dumps(self._doc).encode()

    def headers(self):
        return [("event_id", self._eid.encode())]


class FakeConsumer:
    def __init__(self, conf, messages, offsets):
        self.conf, self.messages, self.offsets = conf, list(messages), offsets
        self.assigned, self.closed, self.subscribed = None, False, False

    def list_topics(self, topic, timeout):
        return SimpleNamespace(topics={topic: SimpleNamespace(partitions={0: None, 1: None})})

    def offsets_for_times(self, tps, timeout):
        self.asked = [(tp.partition, tp.offset) for tp in tps]
        for tp in tps:
            tp.offset = self.offsets[tp.partition]
        return tps

    def get_watermark_offsets(self, tp, timeout):
        return (0, 7)

    def assign(self, tps):
        self.assigned = [(tp.partition, tp.offset) for tp in tps]

    def subscribe(self, topics):
        self.subscribed = True

    def poll(self, timeout):
        return self.messages.pop(0) if self.messages else None

    def close(self):
        self.closed = True


def test_read_records_seeks_by_time_and_stops_at_the_high_watermark():
    made = []

    def factory(conf):
        made.append(FakeConsumer(conf, [Msg(0, 5, "E1", {"event_id": "E1"}), None,
                                        Msg(0, 6, "E2", b"{broken")], {0: 5, 1: -1}))
        return made[0]

    out = chk.read_records("kafka:9092", SINCE, factory=factory)
    consumer = made[0]
    assert out == [{"event_id": "E1", "key": "p-1", "doc": {"event_id": "E1"}},
                   {"event_id": "E2", "key": "p-1", "doc": None}]
    assert consumer.conf["enable.auto.commit"] is False
    assert consumer.conf["group.id"].startswith("plan-events-check-")
    assert consumer.conf["bootstrap.servers"] == "kafka:9092"
    since_ms = int(SINCE.timestamp() * 1000)
    assert consumer.asked == [(0, since_ms), (1, since_ms)]
    assert consumer.assigned == [(0, 5)] and not consumer.subscribed and consumer.closed


def test_read_records_raises_when_a_partition_never_catches_up():
    holder = []

    def factory(conf):
        holder.append(FakeConsumer(conf, [], {0: 0, 1: 0}))
        return holder[0]

    with pytest.raises(TimeoutError, match="plan-events read incomplete"):
        chk.read_records("kafka:9092", SINCE, factory=factory, deadline_s=0.0)
    assert holder[0].closed


def test_a_kafka_error_message_raises():
    def factory(conf):
        return FakeConsumer(conf, [Msg(0, 0, "E1", {}, err="broker down")], {0: 0, 1: -1})

    with pytest.raises(RuntimeError, match="kafka error broker down"):
        chk.read_records("kafka:9092", SINCE, factory=factory)


def test_rows_statement_reads_the_window_in_queue_order():
    sql = str(chk._rows_statement(SINCE, SINCE + timedelta(hours=7)).compile(
        dialect=postgresql.dialect()))
    assert "manual_close_notify.queued_at >=" in sql and "manual_close_notify.queued_at <" in sql
    assert "ORDER BY manual_close_notify.queued_at, manual_close_notify.event_id" in sql


def test_fetch_state_reads_json_and_maps_404_to_none(monkeypatch):
    seen = []

    def urlopen(url, timeout):
        seen.append((url, timeout))
        if "missing" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return io.BytesIO(b'{"plan_id": "p/1", "status": "OPEN"}')

    monkeypatch.setattr(chk.urllib.request, "urlopen", urlopen)
    assert chk.fetch_state("http://alert-dispatcher:8080", "p/1")["status"] == "OPEN"
    assert chk.fetch_state("http://alert-dispatcher:8080", "missing") is None
    assert seen[0] == ("http://alert-dispatcher:8080/plans/p%2F1/state", 5)


def test_the_topic_is_the_envelope_constant():
    assert chk.TOPIC == kafka_envelope.TOPIC_PLAN_EVENTS == "plan-events.v1"


def test_main_wires_the_check_and_sets_the_exit_code(monkeypatch, tmp_path, capsys):
    until = SINCE + timedelta(hours=7)
    rows = [row("E1"), row("E2", plan="p-2", n=1)]
    late = {"event_id": "E9", "key": "p-1",
            "doc": {"event_id": "E9", "type": "PlanEnded",
                    "queued_at": (until + timedelta(minutes=1)).isoformat()}}
    records = [{"event_id": e, "key": "p-1",
                "doc": {"event_id": e, "type": "PlanEnded", "queued_at": Q.format(0)}}
               for e in ("E1", "E2")] + [late]
    calls = {}
    monkeypatch.setattr(chk, "load_rows", lambda s, u: calls.setdefault("rows", (s, u)) and rows)
    monkeypatch.setattr(chk, "read_records", lambda b, s: calls.setdefault("kafka", (b, s))
                        and records)
    plan = SimpleNamespace(status="CLOSED", ticker="AAPL", direction="bullish",
                           entry_price=187.5, trigger_price=None, stop_loss=182.0)
    monkeypatch.setattr(chk, "_load_plan", lambda pid: plan)
    states = {"p-1": {"status": "CLOSED", "last_event_id": "E1", "created_at": None},
              "p-2": {"status": "CLOSED", "last_event_id": "E2", "created_at": None}}
    monkeypatch.setattr(chk, "fetch_state", lambda base, pid: states.get(pid))
    out = tmp_path / "check.json"
    argv = ["--since", SINCE.isoformat(), "--until", until.isoformat(),
            "--bootstrap", "kafka:9092", "--json", str(out)]
    assert chk.main(argv) == 0
    assert calls == {"rows": (SINCE, until), "kafka": ("kafka:9092", SINCE)}
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["verdict"] == "PASS" and report["coverage"]["unexpected"] == []
    assert "verdict: PASS" in capsys.readouterr().out
    states["p-2"]["status"] = "OPEN"
    assert chk.main(argv) == 1
    assert "p-2: status OPEN != postgres CLOSED" in capsys.readouterr().out


def test_main_refuses_an_unset_cutoff(monkeypatch):
    monkeypatch.setattr(config, "plan_events_since", lambda: None)
    with pytest.raises(SystemExit) as exc:
        chk.main([])
    assert exc.value.code == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/reports/test_plan_events_check.py`
Expected: FAIL. The new tests fail with `AttributeError: module 'plan_events_check' has no attribute 'read_records'` (and `_rows_statement`, `fetch_state`, `TOPIC`, `main`). V276-45's 10 tests still pass.

- [ ] **Step 3: Implement the I/O and `main` in `scripts/reports/plan_events_check.py`**

Add `import urllib.error`, `import urllib.parse` and `import urllib.request` at module level (the test patches `chk.urllib.request.urlopen`), plus `TOPIC`, `DISPATCHER_URL` and `UNTIL_LAG_S = 120`. Keep `from swingbot import config` at module level. Import `confluent_kafka` inside `_default_consumer(conf)` and `read_records` (`TopicPartition`), so the judgement tests never load librdkafka. `_load_plan(plan_id)` imports `alert_delivery._load_plan` inside the call, as V276-20's publisher does. `read_records` splits into `_seek(consumer, since, timeout_s) -> list` (the assigned `TopicPartition`s), `_drain(consumer, ends, deadline_s) -> list[dict]` and `_record(msg) -> dict`. Each stays under complexity 15. `_rows_statement` is `sa.select(manual_close_notify.c.doc).where(manual_close_notify.c.queued_at >= since, manual_close_notify.c.queued_at < until).order_by(manual_close_notify.c.queued_at, manual_close_notify.c.event_id)`. `load_rows` runs it on `get_engine().connect()`. `main` parses `--since`, `--until`, `--bootstrap` (default `config.KAFKA_BOOTSTRAP`), `--dispatcher-url` (default `DISPATCHER_URL`) and `--json`, refuses a naive timestamp (header conventions), and then runs, in this order: `load_rows`, `read_records(bootstrap, since)`, the `until` filter on records, the record-id set, `skip_reasons`, `distinct_coverage`, `plan_facts` and `state_mismatches` with `lambda pid: fetch_state(url, pid)`. Then it prints, writes `--json`, and returns 0 or 1.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/reports/test_plan_events_check.py`
Expected: PASS, 18 passed.

Run: `python scripts/dev/complexity_gate.py`
Expected: no function of `scripts/reports/plan_events_check.py` listed.

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/plan_events_check.py tests/reports/test_plan_events_check.py
git commit -m "feat(v276): event-stream check reads the topic, the queue and the state endpoint"
```

### Task V276-46: Docs: deploy guide, switch table, rotation, lifecycle notes

**Model:** haiku — the text is given verbatim below; the work is inserting it at three named anchors and running two existing checks.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (a new `### v276 alert dispatcher rollout` section directly before `## Not scheduled yet: the option-chain archive`, and one paragraph directly before `### Undoing the v264 host guardrails`)
- Modify: `docs/deploy/LIFECYCLE_NOTIFICATIONS.md` (a new `## Delivery modes (v276)` section after `## Alert rows (v263)`, and one paragraph at the end of `## Rollback`)
- Modify: `.env.example` (comment lines only, inside V276-1's `# --- Alert Dispatcher (v276; ...) ---` block, with no key added or changed)

**Interfaces:**
- Consumes the commands and names of: V276-1 (keys), V276-39 (services `kafka`, `kafka-init`, `alert-dispatcher`, profile `dispatcher`, volume `kafkadata`), V276-41 (`.env` key `ALERT_DISPATCHER_IMAGE`), V276-42 (`scripts/ops/drain_alert_handoffs.py`: 0 drained, 3 timed out with a report; the rollback scripts call it first), V276-43/44/44b/45/45b (the report commands), V276-22/23 (the ops-watch rules) and V276-16 (the delay banner). Existing: `scripts/ops/env_set.py KEY value` (edits `.env` in place and prints only `KEY updated in place`), `scripts/ops/ssh-hetzner.sh`, and `mirror-prod`.
- Produces: the anchor `#v276-alert-dispatcher-rollout`, which V276-48..V276-51 update (each fills its row of the switch table and commits). No code.

**Decisions this task pins:**
- `docs/deploy/` is not `docs/claude/`, and no `CLAUDE.md` line changes, so **no `AGENTS.md` mirror is due** (CLAUDE.md § Codex mirror). An implementer who finds they must touch `docs/claude/` too (they should not) ships the `AGENTS.md` mirror in the same commit.
- The switch table's "Production value / Set" cells start as `—` and are filled by the rollout tasks (V276-48..V276-51), never guessed here.
- A capacity miss rolls back and goes to the partner. The docs never suggest resizing the VM (index Handoff).

- [ ] **Step 1: Insert the rollout section into `docs/deploy/DEPLOY_HETZNER.md`**

Insert directly before the line `## Not scheduled yet: the option-chain archive`:

````markdown
### v276 alert dispatcher rollout

Discord delivery of `notify_queue` rows can move from the bot to the Java
service `alert-dispatcher`, through Kafka (spec
`docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md`).
Three compose services in profile `dispatcher` carry it: `kafka` (KRaft, one
node, volume `kafkadata`), `kafka-init` (creates the six topics, then exits)
and `alert-dispatcher`. The release deploys with the profile **off**, so
`deploy.sh` pulls `ALERT_DISPATCHER_IMAGE` but starts nothing new until step 1.

| Setting | Values | Default | Production value | Set |
|---|---|---|---|---|
| `COMPOSE_PROFILES` | add `dispatcher` | `tunnel` | — | — (step 1) |
| `ALERT_SIGNING_SECRET` | 64 hex chars | empty | set, never printed | — (step 1) |
| `PLAN_EVENTS_PUBLISH` / `PLAN_EVENTS_SINCE` | `off`/`on`; ISO-8601 with offset | `off`; empty | — | — (step 1) |
| `ALERT_SHADOW_CHANNEL_ID` / `ALERT_SHADOW_DISCORD_TOKEN` | test channel; test bot token | empty | — | — (step 2) |
| `ALERT_DELIVERY` | `python`/`shadow`/`java` | `python` | — | — (steps 2, 3) |
| `ALERT_HANDOFF_DEADLINE_S` / `ALERT_HELD_MAX_S` | 5-120 / 60-3600 | `20` / `300` | default | never set in `.env` |

All keys hot-reload through `docker compose kill -s HUP bot` except
`ALERT_SHADOW_DISCORD_TOKEN`, which the dispatcher reads at start
(`docker compose up -d alert-dispatcher`). `shadow`/`java` with no
`ALERT_SIGNING_SECRET` are refused (logged ERROR, treated as `python`), and so
is `PLAN_EVENTS_PUBLISH=on` without a valid `PLAN_EVENTS_SINCE`. Every change
goes through `mirror-prod`; after each step, fill its row above and commit.

**Step 0 — capacity pass A, admin memory, swap** (read-only, then one host change):
1. Pass A, from this machine, over a full NY session (14:30-21:00 UTC):
   `python scripts/ops/capacity_sample.py --pass A --out logs/v276-capacity-A-<date>.jsonl --until 21:00`
   (started at 14:25 UTC; a restart resumes into the same file).
2. Admin memory fix live? `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin printenv MALLOC_ARENA_MAX"` must print `2`. If it does not, that fix ships as its own change first.
3. Swap file, through `mirror-prod`:
   `bash scripts/ops/ssh-hetzner.sh "fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab && echo 'vm.swappiness=10' > /etc/sysctl.d/99-swappiness.conf && sysctl -p /etc/sysctl.d/99-swappiness.conf"`.
   Check with `swapon --show` and `cat /proc/sys/vm/swappiness` (`10`). Record the date here.

**Step 1 — services on, `python` delivery, events published:**
`python3 scripts/ops/env_set.py ALERT_SIGNING_SECRET "$(python3 -c 'import secrets; print(secrets.token_hex(32))')"`
(the value is generated and written without being shown), then
`python3 scripts/ops/env_set.py COMPOSE_PROFILES tunnel,dispatcher`,
`docker compose up -d kafka kafka-init alert-dispatcher`, then
`PLAN_EVENTS_SINCE=<now, UTC ISO>` and `PLAN_EVENTS_PUBLISH=on` plus
`docker compose kill -s HUP bot`. Set the secret in the same change as the
profile: without it the dispatcher's health is DOWN. Over one full session run
pass B (`--pass B`), then judge it against pass A:
`python scripts/reports/capacity_gate.py --baseline logs/v276-capacity-A-<date>.jsonl --candidate logs/v276-capacity-B-<date>.jsonl`
(exit 0 PASS, 1 FAIL, 3 INCOMPLETE: re-run the pass). After the session, the
event stream:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/plan_events_check.py --json /app/logs/v276-events-check-<date>.json"`.
A FAIL from either rolls step 1 back (below) and goes to the partner with both
passes' numbers.

**Step 2 — `shadow`, at least five NY sessions including an open burst of ≥ 5 alerts in 5 minutes:**
set `ALERT_SHADOW_CHANNEL_ID` and `ALERT_SHADOW_DISCORD_TOKEN` (a separate, free
test application), `docker compose up -d alert-dispatcher`, then
`ALERT_DELIVERY=shadow` plus SIGHUP. Pass C on the first shadow session. Verdict:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/alert_dispatcher_parity.py --since <switch time, UTC ISO> --json /app/logs/v276-parity.json"`.
`FAIL: ... (extend the shadow run)` means more sessions, not a miss.

**Step 3 — `java`**, switched outside 09:00-10:30 ET on a trading day. Pass D
on the first session. Ten NY sessions with zero abandoned rows caused by the
relay or the dispatcher, zero delayed-banner posts, and the step-2 latency bars
on the live log (`events_report.py`'s `latency.signal_to_post_s`). The ops
channel pings at once for a held hand-off, warns for a row due and undelivered
for more than 3 minutes, and warns when the dispatcher's 5-minute hop p95 is
over 5 s, it saw a `rejected` result, or its stats endpoint is unreachable (each
rule at most once per 15 minutes).

**Signing secret rotation, in this order:** (1) set
`ALERT_SIGNING_SECRET_PREVIOUS` to the old secret and `ALERT_SIGNING_SECRET` to
the new one, then `docker compose up -d alert-dispatcher` (it now accepts both);
(2) `docker compose kill -s HUP bot` (the bot signs with the new one); (3) after
one deploy, clear `ALERT_SIGNING_SECRET_PREVIOUS` and restart the dispatcher.
Doing (2) before (1) rejects every alert into direct posting: safe, but noisy.

**Rollback.** Mode only: `ALERT_DELIVERY=python` plus SIGHUP. Rows already
handed off are not posted before their lease ends (deadline + 15 s), and then
post with the same nonces, so Discord returns the existing message instead of a
second one. Step 1 or an image rollback: `scripts/ops/rollback_to.sh` and
`scripts/ops/rollback_code.sh` drain first (`ALERT_DELIVERY=python`,
`PLAN_EVENTS_PUBLISH=off`, SIGHUP, then
`scripts/ops/drain_alert_handoffs.py` waits up to 60 s for no undelivered
handed-off row; exit 3 prints the rows still out and stops for the partner).
They then stop `alert-dispatcher` and `kafka` with `bot admin refresher`.
`kafkadata` is kept. Then remove `dispatcher` from `COMPOSE_PROFILES`. Removing
the service for good is the same drain, then the compose blocks deleted in a
commit.
````

- [ ] **Step 2: Insert the rollback pointer into `docs/deploy/DEPLOY_HETZNER.md`**

Insert directly before the line `### Undoing the v264 host guardrails`:

```markdown
**From v276, the rollback scripts drain alert hand-offs first.** Before any
image or code rollback, `rollback_to.sh` and `rollback_code.sh` switch delivery
back to `python`, stop publishing plan events, and wait (at most 60 s) until no
row is handed off to the dispatcher. An image older than v276 knows neither the
hand-off keys nor the nonces. Detail: [v276 alert dispatcher rollout](#v276-alert-dispatcher-rollout).

```

- [ ] **Step 3: Insert the delivery-mode notes into `docs/deploy/LIFECYCLE_NOTIFICATIONS.md`**

Insert directly before the line `## Rollback`:

```markdown
## Delivery modes (v276)

`ALERT_DELIVERY` decides who posts a claimed row. With `python`, the default,
nothing above changes. With `shadow`, the bot posts as before, and a copy of
each posted row also goes through Kafka to the Java dispatcher, which posts it
to a test channel for comparison. With `java`, the bot still claims the row and
runs every gate and renderer, then hands the rendered posts to the dispatcher
instead of calling Discord:

- A handed-off row's lease is its deadline plus 15 s (35 s by default) instead
  of 120 s. The dispatcher never starts a post after the deadline.
- Every post carries a per-role Discord nonce, so a re-post by either side
  returns the existing message instead of a second one.
- The dispatcher's result is applied to the row by a consumer inside the bot.
  While that consumer is unhealthy, handed-off rows are held, not reclaimed,
  for at most `ALERT_HELD_MAX_S` (300 s). After that they post directly, and
  an `alert` row carries the banner
  `⚠ Delayed {minutes} min — re-check the entry before placing the order`.
- A broker outage costs one 2 s timeout and then 60 s of direct posting.
- Health counts handed-off rows as pending. The tick's log line adds
  `handed_off=`, `deferred=` and `mode=`. The ops channel pings for a held row
  and warns for a row due for more than 3 minutes.

Retries, backoff and attempt limits are unchanged: a hand-off is not an attempt,
and a failed result is one. Rollout, switches and the signing-secret rotation:
DEPLOY_HETZNER.md § v276 alert dispatcher rollout.

```

Then append this paragraph at the end of the `## Rollback` section (after the `**v263 `alert` rows.**` paragraph):

```markdown

**v276 hand-offs.** An image older than v276 knows neither `handed_off_at` nor
the nonces. Never roll back past v276 while a row is handed off: the rollback
scripts drain first (`ALERT_DELIVERY=python`, `PLAN_EVENTS_PUBLISH=off`, wait
at most 60 s) and stop for the partner if a row is still out.
```

- [ ] **Step 4: Extend the `.env.example` comments**

Inside the `# --- Alert Dispatcher (v276; hot-reloadable unless noted) ---` block that V276-1 wrote, insert these comment lines directly below the block's header line, before the existing `# Who posts notify_queue rows ...` comment. No key line changes:

```text
# Rollout order (docs/deploy/DEPLOY_HETZNER.md § v276 alert dispatcher rollout):
# python + PLAN_EVENTS_PUBLISH=on (compose profile "dispatcher" added to
# COMPOSE_PROFILES), then shadow for five sessions, then java -- never switched
# between 09:00 and 10:30 ET. Rollback: ALERT_DELIVERY=python and SIGHUP; the
# rollback scripts drain hand-offs before any image change.
```

- [ ] **Step 5: Verify**

Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Expected: PASS (no key added or removed).

Run: `python scripts/dev/testrun.py file tests/scripts/test_guide_anchors.py`
Expected: PASS.

Run:
```bash
python - <<'EOF'
from pathlib import Path
d = Path("docs/deploy/DEPLOY_HETZNER.md").read_text(encoding="utf-8")
l = Path("docs/deploy/LIFECYCLE_NOTIFICATIONS.md").read_text(encoding="utf-8")
assert d.index("### v276 alert dispatcher rollout") < d.index("## Not scheduled yet")
assert d.index("From v276, the rollback scripts") < d.index("### Undoing the v264")
assert l.index("## Delivery modes (v276)") < l.index("## Rollback")
assert "**v276 hand-offs.**" in l.split("## Rollback", 1)[1]
for word in ("resize", "upgrade the server", "bigger server"):
    assert word not in d.split("### v276 alert dispatcher rollout", 1)[1].split("## Not scheduled")[0]
print("docs ok")
EOF
```
Expected: `docs ok`.

- [ ] **Step 6: Commit**

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/deploy/LIFECYCLE_NOTIFICATIONS.md .env.example
git commit -m "docs(v276): dispatcher rollout, switch table, rotation and hand-off notes"
```

