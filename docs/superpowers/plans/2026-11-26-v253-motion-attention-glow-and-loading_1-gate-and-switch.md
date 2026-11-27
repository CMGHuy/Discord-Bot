# v253 Part 1 — Start gate, `close_reason` bot patch, Motion control removal, `MotionService.animate`

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../specs/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Index:** [2026-11-26-v253-motion-attention-glow-and-loading_0-index.md](2026-11-26-v253-motion-attention-glow-and-loading_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions all live there and bind every task below.

Tasks V253-1..V253-4. Run strictly in id order. Every path below is the
**post-v252** form (V253-1 stops with `BLOCKED` if v252 is not merged).
Frontend specs run with `node frontend/scripts/ng-test.mjs frontend --include <spec>`
(the `--include` path is relative to `frontend/`); Python tests with
`python scripts/dev/testrun.py file <test>`. No task runs the full suite.

# Phase 1 — Gate and bot patch

### Task V253-1: Start gate: v252 merged, v249 state, footprint and event-source map

**Model:** sonnet — a standalone read-only script with tmp-tree tests; no cross-module design.

**Files:**
- Create: `scripts/dev/v253_start_gate.py`
- Create: `tests/dev/test_v253_start_gate.py`
- Modify: `docs/superpowers/specs/2026-11-26-v253-motion-attention-glow-and-loading-design.md` (append `## Results`)
- Artefact (not committed; `logs/` is ignored): `logs/v253/footprint.txt`

**Interfaces:**
- Consumes: nothing.
- Produces: `v252_missing(root: Path) -> list[str]`; `v249_state(root: Path) -> str` (`"unbuilt"` / `"built"`); `motion_footprint(root: Path) -> dict[str, int]`; `event_sources(root: Path) -> list[tuple[str, bool]]`; CLI exit 0 pass / 1 blocked; `logs/v253/footprint.txt` (V253-4 uses its file list as the spec list to migrate).

Why: v253 edits the post-v252 SCSS tree (Handoff 23); building on the old
`.css` files would undo v252. The gate also re-derives the Motion-switch
footprint (brief C7, Handoff 7) and confirms every row of Handoff 10's
event-source table against code before V253-2 and V253-11 rely on it.

- [ ] **Step 1: Write the failing tests**

```python
# tests/dev/test_v253_start_gate.py
"""v253 V253-1: the start gate reads a repo tree and decides pass / blocked."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "v253_start_gate", Path(__file__).resolve().parents[2] / "scripts/dev/v253_start_gate.py")
gate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gate)


def _touch(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _v252_tree(root: Path) -> None:
    for rel in gate.V252_PRESENT:
        _touch(root, rel)
    _touch(root, "frontend/src/app/shell/profile-menu.ts",
           "@Component({ styleUrl: './profile-menu.component.scss' })\n")


def test_a_merged_v252_tree_has_nothing_missing(tmp_path):
    _v252_tree(tmp_path)
    assert gate.v252_missing(tmp_path) == []


def test_an_empty_tree_misses_every_marker(tmp_path):
    missing = gate.v252_missing(tmp_path)
    assert missing == [f"missing {p}" for p in gate.V252_PRESENT]


def test_a_leftover_css_file_blocks(tmp_path):
    _v252_tree(tmp_path)
    _touch(tmp_path, "frontend/src/styles/motion.css")
    assert gate.v252_missing(tmp_path) == ["still present frontend/src/styles/motion.css"]


def test_inline_styles_in_the_profile_menu_block(tmp_path):
    _v252_tree(tmp_path)
    _touch(tmp_path, "frontend/src/app/shell/profile-menu.ts", "@Component({ styles: `x` })\n")
    assert gate.v252_missing(tmp_path) == [
        "inline styles: still in frontend/src/app/shell/profile-menu.ts"]


def test_v249_state_reads_the_as_of_mark(tmp_path):
    assert gate.v249_state(tmp_path) == "unbuilt"
    _touch(tmp_path, gate.V249_MARKER)
    assert gate.v249_state(tmp_path) == "built"


def test_footprint_counts_every_token_per_file_and_skips_clean_files(tmp_path):
    _touch(tmp_path, "frontend/src/app/a.ts",
           "import { MotionService, provideMotion } from './m';\nprovideMotion('off');\n")
    _touch(tmp_path, "frontend/src/index.html", '<html data-motion="pending">')
    _touch(tmp_path, "frontend/src/styles/_tokens.scss", "--motion-scale: 1;\n")
    _touch(tmp_path, "frontend/src/app/clean.ts", "export const x = 1;\n")
    _touch(tmp_path, "frontend/src/app/notes.md", "MotionService")  # not a source suffix
    assert gate.motion_footprint(tmp_path) == {
        "frontend/src/app/a.ts": 3,
        "frontend/src/index.html": 1,
        "frontend/src/styles/_tokens.scss": 1,
    }


def test_footprint_of_a_tree_without_frontend_is_empty(tmp_path):
    assert gate.motion_footprint(tmp_path) == {}


def test_event_sources_report_found_and_not_found(tmp_path):
    _touch(tmp_path, "swingbot/core/planning/plan_manager.py",
           '_STOPPED_REASONS = frozenset({"loss", "scratch", "tp1_runner_be", "tp1_runner_trail"})\n')
    found = dict(gate.event_sources(tmp_path))
    assert found["stop-hit reasons are loss/scratch/tp1_runner_be/tp1_runner_trail"] is True
    assert found["plan ids are uuid4"] is False          # builders.py absent
    assert len(found) == len(gate.EVENT_SOURCES)


def test_main_exits_1_and_still_writes_the_footprint_when_blocked(tmp_path, capsys):
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert (tmp_path / "logs/v253/footprint.txt").is_file()
    assert "BLOCKED" in capsys.readouterr().out


def test_main_exits_0_on_a_merged_tree(tmp_path, capsys):
    _v252_tree(tmp_path)
    assert gate.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "PASS" in out and "v249: unbuilt" in out


def test_the_live_repo_has_every_event_source():
    """The real tree: Handoff 10's map must hold before V253-2/V253-11 use it."""
    root = Path(__file__).resolve().parents[2]
    missing = [label for label, ok in gate.event_sources(root) if not ok]
    assert missing == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_v253_start_gate.py`
Expected: FAIL — `FileNotFoundError` / `No such file` for `scripts/dev/v253_start_gate.py`.

- [ ] **Step 3: Write the script**

```python
# scripts/dev/v253_start_gate.py
"""v253 start gate (plan V253-1): v252 merged, v249 state, Motion footprint, event sources.

    python scripts/dev/v253_start_gate.py [--root <repo>]

Exit 0 = pass (every v252 merge marker in place), 1 = blocked. Writes
logs/v253/footprint.txt either way and prints the report. Read-only
otherwise: it never edits a source file.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

V252_PRESENT = (
    "frontend/src/styles.scss",
    "frontend/src/styles/_motion.scss",
    "frontend/src/styles/_tokens.scss",
    "frontend/src/styles/_mixins.scss",
    "frontend/src/styles/_breakpoints.scss",
    "frontend/src/styles/_sb.scss",
    "frontend/src/app/ui/testing/component-css.ts",
    "frontend/src/app/ui/testing/compile-scss.ts",
    "frontend/src/app/ui/testing/scss-rules.ts",
    "frontend/src/app/shell/shell.component.scss",
    "frontend/src/app/shell/profile-menu.component.scss",
    "frontend/src/app/ui/async.component.scss",
)
V252_ABSENT = (
    "frontend/src/styles.css",
    "frontend/src/styles/motion.css",
    "frontend/src/styles/tokens.css",
    "frontend/src/app/shell/shell.css",
)
V249_MARKER = "frontend/src/app/ui/as-of-mark.ts"
FOOTPRINT_TOKENS = ("MotionService", "provideMotion", "data-motion", "--motion-scale",
                    "MotionMode", "MotionState")
_SOURCE_SUFFIXES = {".ts", ".html", ".scss", ".css"}
_INLINE_STYLES = re.compile(r"\bstyles\s*:\s*[`\[]")
_PM = "swingbot/core/planning/plan_manager.py"
# Handoff 10's event-source table, one source-text check per row (label, file, regex).
EVENT_SOURCES = (
    ("stop-hit reasons are loss/scratch/tp1_runner_be/tp1_runner_trail", _PM,
     r'_STOPPED_REASONS = frozenset\(\{"loss", "scratch", "tp1_runner_be", "tp1_runner_trail"\}\)'),
    ("TP1 moves the plan to PARTIAL (tp1_partial)", _PM, r'PlanStatus\.PARTIAL, reason="tp1_partial"'),
    ("TP2 closes the runner as tp1_runner_tp2", _PM, r'_close_runner\(plan, \w+, "tp1_runner_tp2"'),
    ("a whole-position TP1 close reads reason win", _PM, r'reason == "win"'),
    ("expiry cancels with reason expired", _PM, r'PlanStatus\.CANCELLED, reason="expired"'),
    ("invalidation cancels with reason invalidated", _PM, r'PlanStatus\.CANCELLED, reason="invalidated"'),
    ("plan ids are uuid4", "swingbot/core/planning/builders.py", r"plan_id=str\(uuid\.uuid4\(\)\)"),
    ("plan rows key on plan_id", "swingbot/admin/api_v1/trades.py", r'"id": plan\["plan_id"\]'),
    ("rows carry the original risk stop", "swingbot/admin/api_v1/trades.py",
     r'"risk_stop": plan\.get\("stop_loss"\)'),
    ("TradeRow.status reaches the client", "frontend/src/app/api/models.ts", r"^  status: string;"),
)


def v252_missing(root: Path) -> list[str]:
    """Every v252 merge marker not in place, one readable line each."""
    missing = [f"missing {p}" for p in V252_PRESENT if not (root / p).is_file()]
    missing += [f"still present {p}" for p in V252_ABSENT if (root / p).exists()]
    menu = root / "frontend/src/app/shell/profile-menu.ts"
    if menu.is_file() and _INLINE_STYLES.search(menu.read_text(encoding="utf-8")):
        missing.append("inline styles: still in frontend/src/app/shell/profile-menu.ts")
    return missing


def v249_state(root: Path) -> str:
    return "built" if (root / V249_MARKER).is_file() else "unbuilt"


def _sources(root: Path):
    src = root / "frontend/src"
    if not src.is_dir():
        return
    for path in sorted(src.rglob("*")):
        if path.is_file() and path.suffix in _SOURCE_SUFFIXES:
            yield path


def motion_footprint(root: Path) -> dict[str, int]:
    """File (posix, relative to root) -> Motion-switch references, specs included."""
    counts: dict[str, int] = {}
    for path in _sources(root):
        text = path.read_text(encoding="utf-8", errors="replace")
        n = sum(text.count(token) for token in FOOTPRINT_TOKENS)
        if n:
            counts[path.relative_to(root).as_posix()] = n
    return counts


def event_sources(root: Path) -> list[tuple[str, bool]]:
    out = []
    for label, rel, pattern in EVENT_SOURCES:
        path = root / rel
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        out.append((label, re.search(pattern, text, re.MULTILINE) is not None))
    return out


def _report(root: Path, missing: list[str], footprint: dict[str, int]) -> str:
    lines = ["PASS: v252 merged" if not missing else "BLOCKED: v252 not merged"]
    lines += [f"  {m}" for m in missing]
    lines.append(f"v249: {v249_state(root)}")
    lines.append(f"footprint: {sum(footprint.values())} refs in {len(footprint)} files")
    lines += [f"  {n:4d}  {rel}" for rel, n in footprint.items()]
    lines.append("event sources:")
    lines += [f"  {'ok       ' if ok else 'NOT FOUND'}  {label}" for label, ok in event_sources(root)]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    root = Path(parser.parse_args(argv).root)
    missing = v252_missing(root)
    report = _report(root, missing, motion_footprint(root))
    out = root / "logs/v253/footprint.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(report, end="")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_v253_start_gate.py`
Expected: PASS (11 tests). `python scripts/dev/complexity_gate.py` reports no new function at or above 15.

- [ ] **Step 5: Run the gate on the worktree**

Run: `python scripts/dev/v253_start_gate.py`
- Exit 1 (`BLOCKED: v252 not merged`): stop the plan here and return `BLOCKED: v252 not merged — <the missing lines>` to the controller. Do not continue to Step 6.
- Any `NOT FOUND` event-source line: stop and return `BLOCKED: event source <label> not in code` (Handoff 10 — the controller decides; never adjust the map silently).
- Exit 0 with every event source `ok`: continue.

- [ ] **Step 6: Record the results in the spec**

Append to the end of `docs/superpowers/specs/2026-11-26-v253-motion-attention-glow-and-loading-design.md`
(a new section; the spec has no `## Results` yet). Fill the bracketed
values from `logs/v253/footprint.txt` — every file line, not a sample:

```markdown
## Results

### V253-1 start gate (<YYYY-MM-DD>, <short HEAD sha>)

- **v252:** merged (every marker of `scripts/dev/v253_start_gate.py` present).
- **v249:** <unbuilt | built>. Per Handoff 1, the v253 refresh/stale chip
  (per panel, price time) and v249's `sb-as-of-mark` (page heading, fetch
  time) are separate and both stay; V253-9 checks they do not overlap if
  v249 is built by then.
- **Motion-switch footprint:** <N> references in <M> files (tokens
  `MotionService`, `provideMotion`, `data-motion`, `--motion-scale`,
  `MotionMode`, `MotionState`; specs included):

  | File | Refs |
  |---|---|
  | <every line of the footprint list> | <n> |

- **Event sources (§2.4):** every row confirmed against code; the client
  cannot tell why a row closed, so the bot patch adds `close_reason`
  (V253-2).

  | Event | Client source | Confirmed by |
  |---|---|---|
  | New alert | `status === 'PENDING'` | `TradeRow.status` |
  | Entry filled | `status === 'ACTIVE'` | `TradeRow.status` |
  | TP1 | `PARTIAL`, or `CLOSED` + `close_reason === 'win'` | `reason="tp1_partial"`, `reason == "win"` |
  | TP2 | `CLOSED` + `close_reason === 'tp1_runner_tp2'` | `_close_runner(..., "tp1_runner_tp2")` |
  | Stop hit | `CLOSED` + `close_reason` in `loss`/`scratch`/`tp1_runner_be`/`tp1_runner_trail`, not a gap | `_STOPPED_REASONS` |
  | Gap through stop | stop hit with `exit_price` beyond `stop_loss` by > 0.01; R from `risk_stop` | `risk_stop` on the row |
  | Expired / invalidated | `status === 'CANCELLED'` | `reason="expired"`, `reason="invalidated"` |
  | Near stop | open row + fresh price + stop ≤ 0.25R | `stop_loss`, `risk_stop`, `current_price` |
  | Stale | open row + market open + age ≥ `stale_price_s` | `MarketStatus` |

- **Id uniqueness:** plan rows key on `plan_id`, `str(uuid.uuid4())` in
  `swingbot/core/planning/builders.py`, unique across bot restarts; leg
  rows share it, so cues attach to `leg_index === 0` only (Handoff 11).
```

- [ ] **Step 7: Commit**

```bash
git add scripts/dev/v253_start_gate.py tests/dev/test_v253_start_gate.py
git commit -m "feat(dev): v253 start gate -- v252 markers, v249 state, motion footprint, event sources (V253-1)"
git add docs/superpowers/specs/2026-11-26-v253-motion-attention-glow-and-loading-design.md
git commit -m "docs(v253): record start-gate results -- footprint, event-source map, id check (V253-1)"
```

### Task V253-2: Bot patch: read-only `close_reason` on every trade row

**Model:** sonnet — one helper and one dict key on a pinned-complexity builder, plus the contract tests that pin the row shape.

**Files:**
- Modify: `swingbot/admin/api_v1/trades.py` (new `_close_reason` near `_terminal_at`, ~l.249; one key in `_row_from_plan`'s dict literal ~l.375 and in `_row_from_trade`'s ~l.720)
- Modify: `tests/admin/test_api_v1_trades.py` (`TRADE_ROW` contract ~l.86; new tests at the end)
- Modify: `tests/admin_perf/golden_book.py` (`ADDED_POINTERS`, ~l.50)
- Modify: `tests/admin_perf/test_trades_conditional_audit.py` (`_STORED`, ~l.24)
- Modify: `frontend/src/app/api/models.ts` (`TradeRow`, after `leg_exit_reason` ~l.296)
- Modify: `frontend/src/app/workspaces/trades/trades.spec.ts` (`RUNNER_ROWS` fixture ~l.443, keep it faithful to the payload)

`tests/admin/test_trades_golden_rows.py` (named in the ledger) pins values,
not key sets — `git grep -n "runner_exit_reason" tests` shows the only key
pins are the four files above plus `tests/admin_perf/golden/trades*.json`,
which are **frozen and never rewritten** (`record_golden.py`): the new key
is registered in `ADDED_POINTERS` instead. Leave `test_trades_golden_rows.py`
untouched unless Step 4 shows it failing.

**Interfaces:**
- Consumes: Handoff 10 (the event map V253-1 confirmed).
- Produces: Python `_close_reason(plan: dict) -> str | None`; row key `"close_reason"` on every row of `GET /api/v1/trades` (plan rows, leg rows, legacy rows); TS `TradeRow.close_reason?: string | null`. Values are stored `status_history` reasons and pass through untouched: `win`, `tp1_runner_tp2`, `loss`, `scratch`, `tp1_runner_be`, `tp1_runner_trail`, `expired`, `invalidated`, `gap_through_stop`, `open_through_stop`, `gap_no_reclaim`, `risk_cap`, `limit_cancelled`, `missed_open`, `gap_target`, `time_exit`, `stall_exit`, `manual`, … V253-11's `eventCue` reads it.

Rules (Handoff 10): `close_reason` = the `reason` of the **last**
`status_history` entry when the plan's status is `CLOSED` or `CANCELLED`;
`None` for every other status, for an empty history, and on every legacy
row. `_row_from_plan` is pinned at complexity 15 — the helper is called
inside the dict literal, so it gains **no branch**. Read-only: no store, no
schema, no trading logic changes.

- [ ] **Step 1: Write the failing tests**

In `tests/admin/test_api_v1_trades.py`, add to `TRADE_ROW` directly after
`"leg_exit_reason": NULLABLE_STR,`:

```python
    # v253 -- why a CLOSED/CANCELLED plan row ended: the last status_history
    # transition's stored reason (loss, tp1_runner_tp2, expired, ...). None on
    # every other status and on legacy rows. Read by the SPA's attention cues.
    "close_reason": NULLABLE_STR,
```

Append at the end of the file:

```python
# --- v253 V253-2: close_reason ---------------------------------------------

from swingbot.admin.api_v1.trades import _close_reason  # noqa: E402


def _hist(*reasons_by_status):
    return [{"status": s, "reason": r, "at": "2026-08-04T15:00:00+00:00"}
            for s, r in reasons_by_status]


@pytest.mark.parametrize("status, history, expected", [
    ("CLOSED", _hist(("ACTIVE", "trigger"), ("CLOSED", "loss")), "loss"),
    ("CLOSED", _hist(("ACTIVE", "trigger"), ("PARTIAL", "tp1_partial"),
                     ("CLOSED", "tp1_runner_tp2")), "tp1_runner_tp2"),
    ("CLOSED", _hist(("CLOSED", "manual")), "manual"),
    ("CANCELLED", _hist(("CANCELLED", "expired")), "expired"),
    ("CANCELLED", _hist(("CANCELLED", "gap_through_stop")), "gap_through_stop"),
    ("CLOSED", [], None),                                   # no history at all
    ("CLOSED", None, None),                                 # history key null
    ("CLOSED", [{"status": "CLOSED", "at": "x"}], None),    # entry without a reason
    ("PENDING", [], None),
    ("ACTIVE", _hist(("ACTIVE", "trigger")), None),
    ("PARTIAL", _hist(("ACTIVE", "trigger"), ("PARTIAL", "tp1_partial")), None),
])
def test_close_reason_is_the_last_reason_on_a_terminal_plan_only(status, history, expected):
    assert _close_reason({"status": status, "status_history": history}) == expected


def test_close_reason_of_a_plan_without_a_history_key_is_none():
    assert _close_reason({"status": "CLOSED"}) is None


def test_a_stopped_plan_row_carries_its_close_reason(seed, logged_in):
    pid = "44444444-4444-4444-8444-444444444444"
    plan = _plan(pid, status="CLOSED")
    plan["status_history"] = _hist(("ACTIVE", "trigger"), ("CLOSED", "loss"))
    seed(plans=[plan], trades=[_trade("cccccccccccccccc", plan_id=pid, status="loss")])
    body = logged_in.get("/api/v1/trades").get_json()
    assert_collection(body, TRADE_ROW, envelope={"prices_as_of": (str, type(None)), "market_meta": dict})
    assert body["items"][0]["close_reason"] == "loss"


def test_an_expired_plan_row_carries_expired(seed, logged_in):
    plan = _plan("55555555-5555-4555-8555-555555555555", status="CANCELLED")
    plan["status_history"] = _hist(("CANCELLED", "expired"))
    seed(plans=[plan])
    row = logged_in.get("/api/v1/trades?status=CANCELLED").get_json()["items"][0]
    assert row["close_reason"] == "expired"


def test_open_and_pending_rows_have_no_close_reason(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    active = "66666666-6666-4666-8666-666666666666"
    seed(plans=[_plan("77777777-7777-4777-8777-777777777777"), _plan(active, status="ACTIVE")],
         trades=[_trade("dddddddddddddddd", plan_id=active)])
    items = logged_in.get("/api/v1/trades").get_json()["items"]
    assert sorted(r["status"] for r in items) == ["ACTIVE", "PENDING"]
    assert [r["close_reason"] for r in items] == [None, None]


def test_a_legacy_row_has_no_close_reason(seed, logged_in):
    seed(trades=[_trade("eeeeeeeeeeeeeeee", status="loss")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["origin"] == "legacy" and row["close_reason"] is None


def test_every_leg_row_of_a_split_plan_carries_the_plans_close_reason(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    pid = "88888888-8888-4888-8888-888888888888"
    plan = _two_leg_plan(pid, second_leg={"reason": "tp1_runner_be"})
    plan["status_history"] = _hist(("ACTIVE", "trigger"), ("PARTIAL", "tp1_partial"),
                                   ("CLOSED", "tp1_runner_be"))
    seed(plans=[plan], trades=[_trade("ffffffffffffffff", plan_id=pid, status="win")])
    legs = _leg_rows(logged_in, pid)
    assert [(r["leg_index"], r["leg_total"]) for r in legs] == [(0, 2), (1, 2)]
    assert {r["close_reason"] for r in legs} == {"tp1_runner_be"}
```

In `tests/admin_perf/test_trades_conditional_audit.py`, add `close_reason`
to `_STORED` in its alphabetical place (after `best_pnl_pct`):

```python
    "bars_to_expiry best_pnl_pct close_reason closed_at cohort_label cohort_stats confidence_level "
```

In `tests/admin_perf/golden_book.py`, extend `ADDED_POINTERS` (the frozen
`/trades` golden has 7 rows, `/trades?status=…` open golden has 2):

```python
    "trades": {f"/items/{i}/close_reason": "v253 V253-2 read-only close reason; tests/admin/test_api_v1_trades.py"
               for i in range(7)},
    "trades_open": {f"/items/{i}/close_reason": "v253 V253-2 read-only close reason; tests/admin/test_api_v1_trades.py"
                    for i in range(2)},
```

(Check the endpoint names first: `grep -n "ENDPOINTS" -A 12 tests/admin_perf/golden_book.py`
— the keys must be the `ENDPOINTS` names whose goldens are
`golden/trades.json` and `golden/trades_open.json`; and confirm the row
counts with `python -c "import json;print(len(json.load(open('tests/admin_perf/golden/trades.json'))['items']))"`.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_trades.py`
Expected: FAIL — `ImportError: cannot import name '_close_reason'` (collection error).

- [ ] **Step 3: Implement**

In `swingbot/admin/api_v1/trades.py`, directly after `_terminal_at`:

```python
_CLOSE_REASON_STATUSES = frozenset({"CLOSED", "CANCELLED"})


def _close_reason(plan: dict) -> str | None:
    """Why a plan row ended (v253): the stored `reason` of the plan's last
    `status_history` transition, on a CLOSED or CANCELLED plan.

    Passed through as stored (`loss`, `tp1_runner_tp2`, `expired`, `manual`,
    ...); the SPA maps it to an attention cue. None on every other status and
    when the plan has no history. Read-only: nothing is stored.
    """
    if plan.get("status") not in _CLOSE_REASON_STATUSES:
        return None
    history = plan.get("status_history") or []
    return history[-1].get("reason") if history else None
```

In `_row_from_plan`'s dict literal, directly after `"leg_exit_reason": None,`:

```python
        # v253 -- why the plan ended (CLOSED/CANCELLED only), for the SPA's
        # attention cues. A call, not a branch: this function is pinned at 15.
        "close_reason": _close_reason(plan),
```

In `_row_from_trade`'s dict literal, directly after its `"leg_exit_reason": None,`:

```python
        # v253 -- a legacy trade never gets an attention cue (Handoff 10).
        "close_reason": None,
```

`_row_from_leg` builds on `_row_from_plan`, so leg rows inherit the key
with no further edit.

In `frontend/src/app/api/models.ts`, inside `TradeRow` directly after
`leg_exit_reason?: string | null;`:

```ts
  /** v253: why a CLOSED or CANCELLED plan row ended -- the stored reason of
   *  the plan's last status transition (`loss`, `scratch`, `tp1_runner_be`,
   *  `tp1_runner_trail`, `win`, `tp1_runner_tp2`, `expired`, `invalidated`,
   *  `gap_through_stop`, `manual`, ...; unknown strings pass through). Null
   *  on every other status and on legacy rows. Optional: older payloads omit
   *  it. Read by the attention cues (`ui/attention/attention.ts`). */
  close_reason?: string | null;
```

In `frontend/src/app/workspaces/trades/trades.spec.ts`, keep `RUNNER_ROWS`
faithful to what the server now sends: the `c1` row (a plan whose runner
trailed out) gains `close_reason: 'tp1_runner_trail',` after
`runner_exit_reason: 'tp1_runner_trail',`; the `p1` CLOSED leg row of a
still-PARTIAL plan gains `close_reason: null,` after `runner_exit_reason: null,`.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/admin/test_api_v1_trades.py
python scripts/dev/testrun.py file tests/admin_perf/test_trades_conditional_audit.py
python scripts/dev/testrun.py file tests/admin_perf/test_golden_endpoints.py
python scripts/dev/testrun.py file tests/admin/test_trades_partial_row.py
python scripts/dev/testrun.py file tests/admin/test_trades_golden_rows.py
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trades.spec.ts
python scripts/dev/complexity_gate.py
```

Expected: all PASS (`tests/admin_perf` and `tests/admin` reach the local
Postgres: run `/replicate-prod-db` first if this session has not). The
complexity gate reports `_row_from_plan` still at 15 and `_close_reason`
at 3. If `test_golden_endpoints.py` fails on `/items/<i>/close_reason`,
the row count or endpoint key in `ADDED_POINTERS` is wrong — fix the
pointer set, never the golden file.

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/api_v1/trades.py tests/admin/test_api_v1_trades.py \
        tests/admin_perf/golden_book.py tests/admin_perf/test_trades_conditional_audit.py
git commit -m "feat(admin): read-only close_reason on every trade row (V253-2)"
git add frontend/src/app/api/models.ts frontend/src/app/workspaces/trades/trades.spec.ts
git commit -m "feat(ui): TradeRow.close_reason type for the attention cues (V253-2)"
```

# Phase 2 — Remove the Motion switch

### Task V253-3: Remove the Motion control: profile menu, shell `data-motion` effect, `index.html`

**Model:** sonnet — deletions across one component, the shell and their specs; the replacement tests are new but mechanical.

**Files:**
- Modify: `frontend/src/app/shell/profile-menu.ts`, `frontend/src/app/shell/profile-menu.component.scss`, `frontend/src/app/shell/profile-menu.spec.ts`
- Modify: `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/index.html`

**Interfaces:**
- Consumes: V253-1 passed (v252 merged: `profile-menu.component.scss`, `componentCss` from `frontend/src/app/ui/testing/component-css.ts` exist).
- Produces: `ProfileMenu` loses the `motion` input, the `motionChanged` output, `motionOptions`, `onMotion()` and the module const `MOTION_OPTIONS`; `Shell` loses `motion`, `motionMode`, `applyMotion` and `setMotion()`; no element carries `data-motion`. `MotionService` itself is untouched here (V253-4 shrinks it) — after this task nothing outside specs calls `mode()` or `set()` except `flash.ts` (`mode()`), which V253-4 moves.

Why first (Handoff 14): the shell and the profile menu call
`MotionService.mode()`/`set()`; removing the control before the service
keeps every commit green. Between this task and V253-5 the
`[data-motion=…]` CSS rules are inert (nothing writes the attribute); they
are folded into the reduced-motion block by V253-5, **not deleted here**.
A stored `shell.motion` value in `ui_preferences` becomes inert: no
migration, no read-time cleanup (Handoff 15, `schema-evolution.md`).

UI check: the profile menu loses one row; the menu is checked at 390, 820
and 1440 in Step 6.

- [ ] **Step 1: Write the failing tests — profile menu**

In `frontend/src/app/shell/profile-menu.spec.ts`, replace the whole
`describe('Motion control (v168 §1)', () => { … });` block with:

```ts
  describe('no Motion control (v253 §1.1)', () => {
    it('renders no Motion row, label or control: Density and Theme are the only rows', () => {
      openMenu();
      expect(el.querySelector('.motion-row')).toBeNull();
      expect(el.querySelector('sb-segmented.motion-control')).toBeNull();
      const labels = [...el.querySelectorAll('.menu-label')].map((n) => n.textContent!.trim());
      expect(labels).toEqual(['Density', 'Theme']);
      const groups = [...el.querySelectorAll('sb-segmented [role=group]')].map((g) => g.getAttribute('aria-label'));
      expect(groups).toEqual(['Density', 'Theme']);
    });

    it('has no motion input or output any more', () => {
      const menu = fixture.componentInstance as unknown as Record<string, unknown>;
      expect(menu['motion']).toBeUndefined();
      expect(menu['motionChanged']).toBeUndefined();
      expect(menu['onMotion']).toBeUndefined();
    });

    it('carries no motion selector in its stylesheet and no motion import in its class', () => {
      expect(componentCss('app/shell/profile-menu.ts')).not.toMatch(/\.motion-(row|control)/);
      const source = readFileSync(join(process.cwd(), 'src/app/shell/profile-menu.ts'), 'utf8');
      expect(source).not.toMatch(/MotionMode|parseMotion|MOTION_OPTIONS|motion\.service/);
    });
  });
```

Add the import beside the existing ones (skip if v252 already added it):

```ts
import { componentCss } from '../ui/testing/component-css';
```

In the Theme describe's style case (v252 rewrote it to read
`componentCss('app/shell/profile-menu.ts')`), rename it and drop `.motion-row`
from the grouped-selector expectation; keep v252's 44px-on-touch expectation
for `.theme-control .segment` exactly as v252 left it:

```ts
    it('lays the row out like Density, with 44px segments on touch', () => {
      const css = componentCss('app/shell/profile-menu.ts');
      expect(css).toMatch(/\.density-row,\s*\.theme-row\s*\{\s*display:\s*flex;/);
      // …v252's touch expectation for `.theme-control .segment` stays as it is…
    });
```

- [ ] **Step 2: Write the failing tests — shell and `index.html`**

In `frontend/src/app/shell/shell.spec.ts`, replace the whole
`describe('shell motion preference (v168 §1)', () => { … });` block with
the block below. Its `beforeEach` keeps the old block's providers exactly,
**minus** `provideMotion('live')` (the test default applies); `createShell`
is the file's existing module-level helper.

```ts
describe('no in-app motion setting (v253 §1.1)', () => {
  const html = document.documentElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        { provide: TapeStore, useValue: { load: vi.fn(), visible: signal(false), rows: signal([]), asOf: signal(null) } },
        { provide: LiveValuesStore, useValue: fakeLiveValues() },
      ],
    });
  });

  afterEach(() => {
    delete html.dataset['motion'];
  });

  async function settle(fixture: { detectChanges(): void; whenStable(): Promise<unknown> }): Promise<void> {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  it('index.html opens <html> with no data-motion attribute', () => {
    const source = readFileSync(join(process.cwd(), 'src/index.html'), 'utf8');
    expect(source).toMatch(/<html lang="en">/);
    expect(source).not.toContain('data-motion');
  });

  it('never writes data-motion onto <html>, before or after preferences load', async () => {
    const fixture = createShell();
    await settle(fixture);
    expect(html.hasAttribute('data-motion')).toBe(false);
    TestBed.inject(HttpTestingController)
      .expectOne((request) => request.method === 'GET' && request.url.endsWith('/system/preferences'))
      .flush({ preferences: {} });
    await settle(fixture);
    expect(html.hasAttribute('data-motion')).toBe(false);
  });

  it('ignores a legacy stored shell.motion value (left inert, Handoff 15)', async () => {
    const fixture = createShell();
    await settle(fixture);
    TestBed.inject(HttpTestingController)
      .expectOne((request) => request.method === 'GET' && request.url.endsWith('/system/preferences'))
      .flush({ preferences: { 'shell.motion': 'off' } });
    await settle(fixture);
    expect(html.hasAttribute('data-motion')).toBe(false);
    expect(TestBed.inject(PreferencesStore).values()['shell.motion']).toBe('off');
  });

  it('binds no motion input on the profile menu and keeps no motion code', () => {
    const read = (path: string) => readFileSync(join(process.cwd(), path), 'utf8');
    expect(read('src/app/shell/shell.html')).not.toMatch(/motion/i);
    const shellTs = read('src/app/shell/shell.ts');
    expect(shellTs).not.toMatch(/MotionService|MotionMode|setMotion|motionMode|dataset\['motion'\]/);
  });
});
```

`readFileSync`, `join`, `HttpTestingController`, `PreferencesStore`,
`EventStream`, `FakeEventStream`, `TapeStore`, `LiveValuesStore`,
`fakeLiveValues`, `signal`, `vi` are already imported by the file (the old
block used them); keep the `provideMotion` import — line ~1851 still uses
it until V253-4.

- [ ] **Step 3: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/profile-menu.spec.ts --include src/app/shell/shell.spec.ts
```

Expected: FAIL — the profile menu still renders `.motion-row` and exposes
`motion`; `index.html` still has `data-motion="pending"`; the shell still
writes `data-motion` and references `MotionService`.

- [ ] **Step 4: Implement — profile menu**

`frontend/src/app/shell/profile-menu.ts`:
1. Delete `import { MotionMode, parseMotion } from '../ui/motion/motion.service';`.
2. Delete the `MOTION_OPTIONS` const and its doc comment.
3. In the template, delete the whole `<div class="motion-row" role="none"> … </div>` (label `Motion` and the `sb-segmented.motion-control`).
4. In the class, delete the block:

```ts
  /** The current Motion mode, owned by the shell's MotionService. */
  readonly motion = input<MotionMode>('on');
  readonly motionChanged = output<MotionMode>();

  protected readonly motionOptions = MOTION_OPTIONS;

  /** Validated, not trusted: the segmented control hands back a string. */
  protected onMotion(value: string): void {
    this.motionChanged.emit(parseMotion(value));
  }
```

5. In the class doc comment, replace `Density (v195 §1.4) sits beside Motion: a per-device choice` with `Density (v195 §1.4) is a per-device choice`.

`frontend/src/app/shell/profile-menu.component.scss` (post-v252 form; edit
the selectors, keep whatever mixin v252 wrapped them in):
1. The grouped row rule loses `.motion-row,` — it becomes `.density-row,` / `.theme-row { display: flex; … }`.
2. The touch rule loses its `::ng-deep .motion-control .segment` selector; the `.density-control` and `.theme-control` selectors stay with `min-width: 44px; justify-content: center;`.
3. The comment above the grouped rule, `The Motion control is a segmented group, not a menu row`, becomes `The Density and Theme controls are segmented groups, not menu rows`.
4. The `.halo` comment's `Stilled by styles/motion.css under Reduced, Off and pending, and while the market is closed (.resting)` becomes `Stilled while the market is closed (.resting); styles/_motion.scss owns the reduced-motion fallback`.

`input` and `output` stay imported (zoom, density, theme still use them);
`Segmented`/`SegmentOption` stay (Density and Theme).

- [ ] **Step 5: Implement — shell and `index.html`**

`frontend/src/app/shell/shell.ts`:
1. Delete `import { MotionMode, MotionService } from '../ui/motion/motion.service';`.
2. Delete the whole `/* -- v168: Motion preference -- */` section: the `motion` field with its doc comment, `motionMode` (computed) and `applyMotion` (effect) with their comments.
3. Delete `protected setMotion(mode: MotionMode): void { this.motion.set(mode); }`.
4. Keep `computed`, `effect` and `PreferencesStore` imported only if still used (`git grep -n "computed(\|effect(\|PreferencesStore" frontend/src/app/shell/shell.ts`; today 17 `computed`/`effect` uses remain and `PreferencesStore` serves `shell.zoom`).

`frontend/src/app/shell/shell.html`: in `<sb-profile-menu …>`, delete the line
`[motion]="motionMode()" (motionChanged)="setMotion($event)"`.

`frontend/src/index.html`: replace lines 2-6 (the `data-motion starts as
"pending"` comment and the `<html …>` tag) with:

```html
<html lang="en">
```

Then check nothing else writes or reads the attribute from TS:
`git grep -n "dataset\['motion'\]\|data-motion" -- frontend/src ':!*.scss' ':!*.spec.ts'`
must print only `frontend/src/app/ui/motion/motion.service.ts` (its doc
comment; V253-4 rewrites it).

- [ ] **Step 6: Run the tests to verify they pass, then check the menu at three widths**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/profile-menu.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/all-sources.spec.ts
```

Expected: PASS (`primitives.spec.ts` and `all-sources.spec.ts` read
`index.html`; they must still pass with the shorter head).

Layout: against a local instance built from `.env` (signed in per
`layout-audit.mjs`'s header; credentials loaded inside the script, never
printed or passed on a command line), run
`node frontend/scripts/layout-audit.mjs --base <local> --widths 390,820,1440`.
Its built-in `profile-menu` check (below 640px) and `overflow`/`tap`
checks cover the menu. Expected: exit 0 with no new finding; opened by
hand at each width, the menu shows Text size, Density (with its note),
Theme and Sign out, and every segment is ≥ 44px at 390 and 820.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/shell/profile-menu.ts frontend/src/app/shell/profile-menu.component.scss frontend/src/app/shell/profile-menu.spec.ts
git commit -m "feat(ui): drop the Motion control from the profile menu (V253-3)"
git add frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.spec.ts frontend/src/index.html
git commit -m "feat(ui): shell and index.html stop writing data-motion (V253-3)"
```

### Task V253-4: `MotionService` shrinks to `animate`; test default; every caller moves

**Model:** sonnet — a service rewrite plus mechanical caller and spec moves across ~18 files; the risk is a missed caller, which the source-scan test catches.

**Files:**
- Modify: `frontend/src/app/ui/motion/motion.service.ts` (rewrite), `frontend/src/app/ui/motion/motion.service.spec.ts` (rewrite)
- Modify: `frontend/src/test-setup.ts` (~l.49-67)
- Modify (callers): `frontend/src/app/ui/flash.ts` (l.3-47: the motion check and `MotionService` go), `ui/motion/count-up.ts` (l.74-82), `ui/motion/draw-in.ts` (l.58), `ui/confirm-dialog.ts` (l.158), `ui/layout.ts` (l.680)
- Modify (specs, under `frontend/src/app/`): `shell/shell.spec.ts`, `shell/tab-bar-editor.spec.ts`, `ui/controls.spec.ts`, `ui/flash.spec.ts`, `ui/hint.spec.ts`, `ui/layout.spec.ts`, `ui/motion/count-up.spec.ts`, `ui/motion/draw-in.spec.ts`, `ui/pnl-cell.spec.ts`, `workspaces/dashboard/dashboard.spec.ts`, `workspaces/dashboard/trade-drawer.spec.ts`

Line numbers are pre-v252: re-find them with `git grep`, and cross-check
against `logs/v253/footprint.txt` (Handoff 7; its CSS files are V253-5/6's).

**Interfaces:**
- Consumes: V253-3 (no shell/profile-menu caller of `mode()`/`set()` left).
- Produces: `MotionService.animate: Signal<boolean>`; `REDUCED_MOTION_QUERY`; `MOTION_FIXED: InjectionToken<boolean | null>`; `MOTION_TEST_DEFAULT_KEY = '__sbMotionTestDefault'` (test-setup: `false`); `provideMotion(animate: boolean | 'live'): Provider`. Deleted: `MotionMode`, `MotionState`, `MOTION_MODES`, `MOTION_PREF_KEY`, `parseMotion`, `defaultMotion`, `mode`, `full`, `active`, `set`. Later motion specs use `provideMotion(true)`.

Rules: the test default stays a `globalThis` key, never a TestBed provider
(Handoff 4). Caller mapping (Handoff 6, controller ruling 2026-11-27):
`full()` (count-up, draw-in) and `active()` (confirm dialog, drawer exits)
become `animate()`; the value flash **drops its motion check entirely** —
it is colour, not movement, so it shows always, under OS reduced motion
too (spec §1). Its `animationend` still fires: after V253-3 nothing scales
`--motion-scale` to 0, and V253-6 deletes it. The service drops
`PreferencesStore`/`ViewportService`: phones animate unless the OS asks
otherwise (Handoff 2).

- [ ] **Step 1: Write the failing spec**

Replace `frontend/src/app/ui/motion/motion.service.spec.ts` whole:

```ts
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';

import {
  MOTION_FIXED,
  MOTION_TEST_DEFAULT_KEY,
  MotionService,
  REDUCED_MOTION_QUERY,
  provideMotion,
} from './motion.service';

type Listener = (event: { matches: boolean }) => void;

/** A controllable matchMedia: the shared polyfill never evaluates a query,
 *  so a spec that needs `matches` or a change event installs this. */
function installFakeMedia(initial: boolean | null) {
  let current = initial ?? false;
  const fake = {
    queries: [] as string[],
    listeners: new Set<Listener>(),
    flip(matches: boolean) {
      current = matches;
      for (const listener of [...fake.listeners]) listener({ matches });
    },
  };
  window.matchMedia = (initial === null ? undefined : ((query: string) => {
    fake.queries.push(query);
    return {
      media: query,
      get matches() { return current; },
      onchange: null,
      addEventListener: (_type: string, fn: Listener) => fake.listeners.add(fn),
      removeEventListener: (_type: string, fn: Listener) => fake.listeners.delete(fn),
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => true,
    } as unknown as MediaQueryList;
  })) as typeof window.matchMedia;
  return fake;
}

const realMatchMedia = window.matchMedia;
afterEach(() => {
  window.matchMedia = realMatchMedia;
  (globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY] = false;
});

function service(...providers: unknown[]): MotionService {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), ...(providers as never[])] });
  return TestBed.inject(MotionService);
}

describe('MotionService.animate (spec v253 §1.1)', () => {
  it('is false in every spec that does not ask: the global test default', () => {
    expect((globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY]).toBe(false);
    const motion = service();
    expect(TestBed.inject(MOTION_FIXED)).toBe(false);
    expect(motion.animate()).toBe(false);
  });

  it('provideMotion(true) and provideMotion(false) pin it without asking the browser', () => {
    const fake = installFakeMedia(true);
    expect(service(provideMotion(true)).animate()).toBe(true);
    TestBed.resetTestingModule();
    expect(service(provideMotion(false)).animate()).toBe(false);
    expect(fake.queries).toEqual([]);
  });

  it("'live' animates when the OS does not ask for reduced motion", () => {
    const fake = installFakeMedia(false);
    expect(service(provideMotion('live')).animate()).toBe(true);
    expect(fake.queries).toEqual([REDUCED_MOTION_QUERY]);
  });

  it("'live' stops when the OS asks for reduced motion", () => {
    installFakeMedia(true);
    expect(service(provideMotion('live')).animate()).toBe(false);
  });

  it('follows a change of the OS setting while running, both ways', () => {
    const fake = installFakeMedia(false);
    const motion = service(provideMotion('live'));
    fake.flip(true);
    expect(motion.animate()).toBe(false);
    fake.flip(false);
    expect(motion.animate()).toBe(true);
  });

  it('stops listening when its injector is destroyed', () => {
    const fake = installFakeMedia(false);
    service(provideMotion('live'));
    expect(fake.listeners.size).toBe(1);
    TestBed.resetTestingModule();
    expect(fake.listeners.size).toBe(0);
  });

  it('animates when the browser has no matchMedia at all', () => {
    installFakeMedia(null);
    expect(service(provideMotion('live')).animate()).toBe(true);
  });

  it('ignores a non-boolean test default (a stale mode string) and follows the browser', () => {
    (globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY] = 'off';
    installFakeMedia(false);
    expect(service().animate()).toBe(true);
  });

  it('test-setup sets the same key to false', () => {
    const setup = readFileSync(join(process.cwd(), 'src/test-setup.ts'), 'utf8');
    expect(setup).toContain(`['${MOTION_TEST_DEFAULT_KEY}'] = false;`);
  });
});

describe('the Motion switch is gone from source (spec v253 Tests)', () => {
  const walk = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) return walk(path);
      return /\.(ts|html)$/.test(entry.name) ? [path] : [];
    });
  const root = join(process.cwd(), 'src');
  const all = walk(join(root, 'app'));
  // Specs may name the old API in their own negative regexes (V253-3's do).
  const sources = all.filter((path) => !path.endsWith('.spec.ts'));
  const specs = all.filter((path) => path.endsWith('.spec.ts') && !path.endsWith('motion.service.spec.ts'));
  const hits = (files: string[], pattern: RegExp) =>
    files.filter((path) => pattern.test(readFileSync(path, 'utf8'))).map((path) => path.slice(root.length + 1));

  const SOURCE_FORBIDDEN: [string, RegExp][] = [
    ['mode()/full()/active()/set() on the service', /\bmotion\.(mode|full|active|set)\(/],
    ['the MotionMode / MotionState types', /\bMotion(Mode|State)\b/],
    ['the stored-preference helpers', /\b(MOTION_PREF_KEY|MOTION_MODES|parseMotion|defaultMotion)\b/],
  ];
  const SPEC_FORBIDDEN: [string, RegExp][] = [
    ['a mode string passed to provideMotion', /provideMotion\('(on|off|reduced|pending)'\)/],
    ['an import of MotionMode / MotionState', /import \{[^}]*\bMotion(Mode|State)\b[^}]*\} from/],
  ];

  it('walks a real tree', () => {
    expect(sources.length).toBeGreaterThan(300);
    expect(specs.length).toBeGreaterThan(300);
  });

  for (const [what, pattern] of SOURCE_FORBIDDEN) {
    it(`no source names ${what}`, () => expect(hits(sources, pattern)).toEqual([]));
  }
  for (const [what, pattern] of SPEC_FORBIDDEN) {
    it(`no spec uses ${what}`, () => expect(hits(specs, pattern)).toEqual([]));
  }
});
```

- [ ] **Step 2: Run it to verify it fails**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/motion.service.spec.ts
```

Expected: FAIL — `REDUCED_MOTION_QUERY` is not exported, `animate` is undefined, and the source scan lists every caller and spec still on the old API.

- [ ] **Step 3: Rewrite the service and the test default**

Replace `frontend/src/app/ui/motion/motion.service.ts` whole:

```ts
import { DestroyRef, Injectable, InjectionToken, Provider, Signal, inject, signal } from '@angular/core';

/** The OS "reduce motion" setting; the CSS side is the one
 *  `@media (prefers-reduced-motion: reduce)` block in styles/_motion.scss. */
export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

/** Set to `false` by src/test-setup.ts (a global: under `ng test` that file is
 *  its own module copy, `globalThis` is shared). Unset in the browser. */
export const MOTION_TEST_DEFAULT_KEY = '__sbMotionTestDefault';

function testDefault(): boolean | null {
  const value = (globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY];
  return typeof value === 'boolean' ? value : null;
}

/** A pinned answer, for tests. `null` = follow the browser; the root default
 *  is `null` in the browser and the test default (`false`) in a spec. */
export const MOTION_FIXED = new InjectionToken<boolean | null>('MOTION_FIXED', {
  providedIn: 'root',
  factory: testDefault,
});

/** Pin `animate` (`true` / `false`) or follow the OS setting (`'live'`). */
export function provideMotion(animate: boolean | 'live'): Provider {
  return { provide: MOTION_FIXED, useValue: animate === 'live' ? null : animate };
}

function reducedMotionList(): MediaQueryList | null {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia(REDUCED_MOTION_QUERY)
    : null;
}

/**
 * The one TS source of "may this browser animate?" (spec v253 §1.1, D1): true
 * unless the OS asks for reduced motion, following a change live. No in-app
 * switch, no stored preference. Count-up, draw-in and the exit helper read it;
 * CSS honours the same query in styles/_motion.scss. No matchMedia: animates.
 */
@Injectable({ providedIn: 'root' })
export class MotionService {
  private readonly state = signal(true);
  readonly animate: Signal<boolean> = this.state.asReadonly();

  constructor() {
    const fixed = inject(MOTION_FIXED);
    const destroyRef = inject(DestroyRef);
    if (fixed !== null) {
      this.state.set(fixed);
      return;
    }
    const list = reducedMotionList();
    if (list === null) return;
    this.state.set(!list.matches);
    const onChange = (event: { matches: boolean }) => this.state.set(!event.matches);
    list.addEventListener('change', onChange);
    destroyRef.onDestroy(() => list.removeEventListener('change', onChange));
  }
}
```

In `frontend/src/test-setup.ts`, replace the motion block (the doc comment
starting `Motion is Off in every spec unless the spec asks` and the
assignment) with:

```ts
/**
 * Motion is off in every spec unless the spec asks (spec v253 §1.1):
 * `MotionService.animate()` is false, so count-up text is final after one
 * detectChanges(), draw-in never clips, exits close at once. Opt in with
 * provideMotion(true), or provideMotion('live') for the OS media query.
 *
 * A global, not a TestBed provider: under `ng test` this file is a separate
 * module copy, so a provideMotion imported here would carry a different
 * MOTION_FIXED token and do nothing. MOTION_FIXED's root factory reads this
 * key; keep it in step with MOTION_TEST_DEFAULT_KEY (motion.service.spec.ts
 * checks it).
 */
(globalThis as Record<string, unknown>)['__sbMotionTestDefault'] = false;
```

- [ ] **Step 4: Move every caller**

| File | Before | After |
|---|---|---|
| `ui/flash.ts` | the comment `// Read untracked: a mode change …` and `if (untracked(() => this.motion.mode()) === 'off') return;` | deleted; also delete `private readonly motion = inject(MotionService);` and the `MotionService` import; drop `untracked` from the `@angular/core` import if nothing else uses it |
| `ui/motion/count-up.ts` (`kindFor`, two lines) | `this.motion.full()` | `this.motion.animate()` |
| `ui/motion/draw-in.ts` (`begin`) | `!this.motion.full()` | `!this.motion.animate()` |
| `ui/confirm-dialog.ts` | `playExit(element, 'sb-fade-out', this.motion.active(), …)` | `playExit(element, 'sb-fade-out', this.motion.animate(), …)` |
| `ui/layout.ts` (drawer) | `playExit(element, 'sb-drawer-out', this.motion.active(), …)` | `playExit(element, 'sb-drawer-out', this.motion.animate(), …)` |

In the `Flash` doc comment, replace the three sentences from `Motion = Off
scales that duration to zero` to `it is colour, not movement.` with: `It
runs whatever the OS motion setting: the tint is colour, not movement, so
the reduced-motion block in styles/_motion.scss keeps it (spec v253 §1).`
and `styles/motion.css` (twice) with `styles/_motion.scss`. `count-up.ts`
"only On ever counts" → "only an animating browser counts"; `draw-in.ts`
"the mode only decides whether to clip" → "`animate()` only decides
whether to clip". `ui/motion/exit.ts` is not touched (v254).

- [ ] **Step 5: Move every spec**

Every `provideMotion('on')` becomes `provideMotion(true)`; every
`provideMotion('off')` becomes `provideMotion(false)`:
`shell/shell.spec.ts` (the tab-bar editor block), `shell/tab-bar-editor.spec.ts`,
`ui/controls.spec.ts` (×2), `ui/hint.spec.ts` (×2), `ui/layout.spec.ts` (×3),
`workspaces/dashboard/dashboard.spec.ts`, `workspaces/dashboard/trade-drawer.spec.ts`.

`ui/flash.spec.ts` (Flash no longer reads `MotionService`):
- Delete the `provideMotion` import and every `provideMotion(…)` entry
  (l.23, 75, 92), keeping `provideZonelessChangeDetection()`.
- Replace the comment and `describe('Flash under Motion = Off', …)` block with:

```ts
/* Spec v253 §1: the flash is colour, not movement, so it runs with motion
 * off too -- the spec default (`animate()` false) and the OS reduced-motion
 * setting alike. Nothing scales its duration to zero any more, so its
 * animationend still fires and takes the class off. */
describe('Flash with motion off', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('still flashes under the false test default', () => {
    expect(TestBed.inject(MotionService).animate()).toBe(false);
    const { f, span } = setup();
    f.componentInstance.value.set(2);
    f.detectChanges();
    expect(span.classList).toContain('flash-up');
    expect(TestBed.inject(MotionStarts).count('flash')).toBe(1);
  });

  it('takes the class off on animationend', () => {
    const { f, span } = setup();
    f.componentInstance.value.set(0);
    f.detectChanges();
    expect(span.classList).toContain('flash-down');
    span.dispatchEvent(new Event('animationend'));
    expect(span.className).toBe('');
  });

  it('does not read MotionService at all', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/flash.ts'), 'utf8');
    expect(source).not.toMatch(/MotionService|motion\.(mode|animate)\(/);
  });
});
```

  importing `MotionService` from `./motion/motion.service`, and
  `readFileSync`/`join` from `node:fs`/`node:path` if the file lacks them.
- Delete the `still flashes under Reduced` case (covered above).

Specs that relied on the old Off default suppressing flash classes:
- `ui/pnl-cell.spec.ts` — its `beforeEach` pinned `provideMotion('on')` only
  so the flash case could see the class. Drop that provider and its
  import, and replace its comment with `// The flash case asserts the class:
  the flash runs with motion off too (spec v253 §1).`; the case
  `flashes when the percentage changes, never on first render` now asserts
  the class under the default, unchanged.
- The other `[sbFlash]` hosts — `shell/tape/tape.spec.ts`,
  `workspaces/dashboard/dashboard.spec.ts`, `workspaces/gallery/gallery.spec.ts`,
  `workspaces/risk/risk.spec.ts`, `workspaces/trades/trades.spec.ts` — make
  no exact-class or `MotionStarts` assertion on a flashing element
  (`grep -n "className\|classList).toEqual\|MotionStarts"` finds none), so
  they tolerate a `flash-up`/`flash-down` class with no edit; Step 6 runs
  them to prove it. If one fails on a flash class, assert the class
  explicitly in that case (never re-pin motion to hide it).

`ui/motion/count-up.spec.ts` and `ui/motion/draw-in.spec.ts`:
- `import { MotionState, provideMotion } from './motion.service';` → `import { provideMotion } from './motion.service';`
- `function configure(mode: MotionState): void` → `function configure(animate: boolean): void`, passing `provideMotion(animate)`.
- `configure('on')` → `configure(true)`; `configure('off')` → `configure(false)`.
- The `for (const mode of ['off', 'reduced', 'pending'] as const)` loop
  (count-up) and `['reduced', 'off', 'pending']` loop (draw-in) collapse
  to one case each, keeping the body: count-up
  `it('with motion off renders the final value synchronously, first value and changes alike', () => { configure(false); … })`;
  draw-in `it('spends the claim but never clips with motion off', () => { configure(false); … })`.

- [ ] **Step 6: Run the specs to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/motion.service.spec.ts --include src/app/ui/flash.spec.ts --include src/app/ui/motion/count-up.spec.ts --include src/app/ui/motion/draw-in.spec.ts --include src/app/ui/controls.spec.ts --include src/app/ui/hint.spec.ts --include src/app/ui/layout.spec.ts --include src/app/ui/pnl-cell.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/tape/tape.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/trades/trades.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts --include src/app/shell/tab-bar-editor.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/dashboard/trade-drawer.spec.ts --include src/app/ui/stat-strip.spec.ts --include src/app/ui/toast-host.spec.ts
```

Expected: PASS, and the source-scan cases in `motion.service.spec.ts`
print `[]` for every pattern.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/motion/motion.service.ts frontend/src/app/ui/motion/motion.service.spec.ts frontend/src/test-setup.ts
git commit -m "feat(ui): MotionService is one animate signal from prefers-reduced-motion (V253-4)"
git add frontend/src/app/ui/flash.ts frontend/src/app/ui/motion/count-up.ts frontend/src/app/ui/motion/draw-in.ts frontend/src/app/ui/confirm-dialog.ts frontend/src/app/ui/layout.ts
git commit -m "refactor(ui): motion callers read animate(); the value flash always runs (V253-4)"
git add frontend/src/app/shell/shell.spec.ts frontend/src/app/shell/tab-bar-editor.spec.ts frontend/src/app/ui/controls.spec.ts frontend/src/app/ui/flash.spec.ts frontend/src/app/ui/hint.spec.ts frontend/src/app/ui/layout.spec.ts frontend/src/app/ui/motion/count-up.spec.ts frontend/src/app/ui/motion/draw-in.spec.ts frontend/src/app/ui/pnl-cell.spec.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts
git commit -m "test(ui): specs pin motion with provideMotion(true|false) (V253-4)"
```

