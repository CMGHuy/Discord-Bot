# v270 part 5: real-data runs, the results doc and the ledger rows

**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Index:** [2026-12-10-v270-trend-detection-audit_0-index.md](2026-12-10-v270-trend-detection-audit_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the task ledger apply to every task here.

This part runs the two scripts of part 4 on real data, stage by stage, and
writes what they find into
`docs/superpowers/results/2026-12-10-v270-trend-audit.md` (`RD` below). No
task here changes code under `swingbot/` or `scripts/`. A run that needs a
code fix stops, and the controller sends the fix back to the part-4 task that
owns it; a resume after a code change is not a resume (the checkpoints belong
to the old code), so the work dir of that stage is deleted first.

Shared rules for every task here:

- **Where.** Every command runs from the root of the plan's worktree,
  `.claude/worktrees/v270-trend-detection-audit`, on its branch, with every
  part-1..4 task merged into it. `MAIN` is the main checkout, derived the same
  way in every task:
  `MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")`.
  The regime cache is read from the main checkout through
  `--cache-dir "$MAIN/data/backtest_cache_regime"` (a worktree has no `data/`
  caches; `frd.CACHE_DIR` does not fall back to the main checkout). The
  15-minute store and the TRAIN backtest's history store fall back to the main
  checkout by themselves (`history_store`), so no flag is passed for them.
- **Work dirs.** The scripts' defaults, `data/research/v270/general` (`GW`)
  and `data/research/v270/intraday` (`IW`), inside the worktree. V270-14
  added `data/research/` to `.gitignore`; nothing under it is committed.
- **Runs go to `backtest-runner`.** Each real-data stage is one dispatch from
  the worktree, with the fixed prompt shape below. A dispatch that ends before
  the stage's JSON is written is dispatched again with the same command; the
  checkpoints resume. The runner never edits a file and never interprets.

  ```text
  Run <what> in the worktree <absolute worktree path>. Do not edit any file.
  From the worktree root, in the background, logging to <log>:
    <command> > <log> 2>&1
  It checkpoints each finished unit and prints "(<n>/<N>, <pct>%)".
  If your run ends before the command exits, say so: the controller
  dispatches the same command again and it resumes from its checkpoint.
  Return only: the exit code; the last 3 lines of <log>; every line containing
  "error:", "refusing" or "Traceback" with the 5 lines after it; the wall time.
  Do not interpret the result.
  ```

- **Pasting.** Generated `stageN.md` text goes into `RD` only through
  `logs/v270-paste.py` (V270-19 writes it; `logs/` is ignored, so it is never
  committed). It replaces what sits between `<!-- v270:<marker> -->` and
  `<!-- /v270:<marker> -->` and demotes every Markdown heading by two levels.
  Numbers in `RD` are never typed by hand; prose around them is.
- **Stops.** A stage JSON with `"ok": false` (exit 2), a `refusing` hash
  line, or a lookahead / parity / coverage problem ends the task. The
  implementer reports the `problems` list to the controller, who takes it to
  the partner. The audit never runs on a broken baseline (spec § Stage 0).
- **Logs** go to `logs/v270-<stage>.log` in the worktree.
- **No suite run.** The only test commands here are the narrow
  `python scripts/dev/testrun.py file tests/trend_audit/<file>` preflights.
- **Commits** are one per task, single-line messages, author and committer
  `caominhgiahuy@gmail.com`, made in the worktree.

# Phase 6: Real-data runs and the record

### Task V270-19: Run general Stage 0 on real data; create the results doc

**Model:** sonnet — one scripted run through `backtest-runner`, fixed checks on its JSON, and a doc skeleton whose text is given; the only judgement (the 2008 reading) is a lookup table below.

**Files:**
- Create: `docs/superpowers/results/2026-12-10-v270-trend-audit.md` (`RD`)
- Create, never committed: `logs/v270-paste.py` (the paste helper; `logs/` is git-ignored)

**Interfaces:**
- Consumes: `python scripts/research/trend_audit_general.py [--cache-dir DIR] [--work-dir DIR] stage0` (V270-14): writes `GW/stage0.json` (keys `ok`, `problems`, `first_label`, `inputs`, `coverage`, `g0_parity`, `episodes_2008`, `lookahead`) and `GW/stage0.md` (`## Inputs`, `## Coverage`, `## G0 parity`, `## Episodes 2007-06 .. 2009-06`, `## Lookahead`, `## Problems`); exit `0` ok, `2` refused or not ok. `episodes_2008["reading"]` is one of `"not in frame"`, `"reporting artifact"`, `"correction confirmed in 2008"`, `"detector miss"`.
- Produces (V270-20..V270-24 fill them):
  - `RD` with the top-level sections, in this order: `## Stage 0`, `## Part 1 — General trend`, `## Part 2 — Daily (intraday) trend`, `## Multiple comparisons`, `## Verdicts`, `## Reproduction`.
  - Paste markers (each exactly once): `general-stage0`, `intraday-stage0`, `general-stage1`, `general-stage2`, `general-stage3`, `intraday-stage1`, `intraday-stage2`, `intraday-stage3`, `family`, `verdicts`, `repro-general`, `repro-train`, `repro-intraday`, `repro-final`. A marker not yet filled holds one line starting `_pending`.
  - `python logs/v270-paste.py paste <doc> <marker> <md file>` and `python logs/v270-paste.py pending <doc>` (prints one pending marker per line, exit 0).

- [ ] **Step 1: Preflight**

```bash
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
git rev-parse --abbrev-ref HEAD
git status --short
ls "$MAIN/data/backtest_cache_regime"
git check-ignore -q data/research/v270/general/stage0.json && echo ignored
test -e docs/superpowers/results/2026-12-10-v270-trend-audit.md && echo RD-EXISTS
python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py
```

Expected:
- the plan's branch (the one checked out in `.claude/worktrees/v270-trend-detection-audit`, never `main`), an empty status;
- `^VIX.csv  SPY.csv  manifest.json`;
- `ignored`;
- no `RD-EXISTS` line (a present `RD` means this task ran before: resume at the first step whose result is missing);
- `0 failed` and `0 xfailed`.

Anything else stops the task: a missing test file or a red test means a part-4 task is not merged.

- [ ] **Step 2: Write the paste helper `logs/v270-paste.py` and check it**

```python
"""v270 part 5 (uncommitted): paste generated stage Markdown between RD markers."""
from __future__ import annotations

import re
import sys
from pathlib import Path

HEADING = re.compile(r"#{1,4} ")


def demote(text: str, levels: int = 2) -> list[str]:
    """Every heading line gains `levels` hashes; other lines are kept as they are."""
    return [("#" * levels + line) if HEADING.match(line) else line
            for line in text.strip("\n").split("\n")]


def paste(doc: Path, marker: str, body: Path) -> None:
    lines = doc.read_text(encoding="utf-8").split("\n")
    start, end = f"<!-- v270:{marker} -->", f"<!-- /v270:{marker} -->"
    if lines.count(start) != 1 or lines.count(end) != 1:
        raise SystemExit(f"error: marker {marker!r} must appear exactly once in {doc}")
    i, j = lines.index(start), lines.index(end)
    if j < i:
        raise SystemExit(f"error: marker {marker!r} closes before it opens")
    new = lines[: i + 1] + demote(body.read_text(encoding="utf-8")) + lines[j:]
    doc.write_text("\n".join(new), encoding="utf-8", newline="\n")


def pending(doc: Path) -> list[str]:
    text = doc.read_text(encoding="utf-8")
    return re.findall(r"<!-- v270:([\w-]+) -->\n_pending", text)


def main(argv: list[str]) -> int:
    if argv[:1] == ["paste"] and len(argv) == 4:
        paste(Path(argv[1]), argv[2], Path(argv[3]))
        return 0
    if argv[:1] == ["pending"] and len(argv) == 2:
        print("\n".join(pending(Path(argv[1]))))
        return 0
    print("usage: v270-paste.py paste <doc> <marker> <md> | pending <doc>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

Check it on scratch files before it touches `RD`:

```bash
mkdir -p logs/v270-selftest
printf '# T\n\n<!-- v270:a -->\n_pending X_\n<!-- /v270:a -->\n<!-- v270:b -->\n_pending Y_\n<!-- /v270:b -->\n' > logs/v270-selftest/doc.md
printf '## Gate\n\n| x |\n' > logs/v270-selftest/in.md
python logs/v270-paste.py paste logs/v270-selftest/doc.md a logs/v270-selftest/in.md
python logs/v270-paste.py pending logs/v270-selftest/doc.md
grep -c '^#### Gate$' logs/v270-selftest/doc.md
python logs/v270-paste.py paste logs/v270-selftest/doc.md zz logs/v270-selftest/in.md; echo "exit $?"
rm -rf logs/v270-selftest
```

Expected: `b`, then `1`, then `error: marker 'zz' must appear exactly once ...` and `exit 1`.

- [ ] **Step 3: Create `RD`**

Write this file exactly (`encoding="utf-8"`, LF line ends):

```markdown
# v270 — Trend detection audit: v239/v259 trend readers against fixed challengers (to 2023-12-31)

**Kind:** DESCRIPTION (ledger rows `v270-general-stages-1-2`, `v270-general-stage-3`, `v270-intraday-stages-1-2`; `v270-intraday-stage-3` only once intraday Stage 3 ran). It ships nothing, moves no gate and spends no validation budget. A Stage 3 pass licenses only a follow-on brainstorm, whose spec must argue its mechanism against the closed v17 P2a `REGIME_ALLOW` row; this audit is not a re-run of it.
**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Plan:** [2026-12-10-v270-trend-detection-audit_0-index.md](../plans/2026-12-10-v270-trend-detection-audit_0-index.md)
**Window:** every stage reads no bar after 2023-12-31. General labels 1993-12-13 → 2023-12-31; intraday 2016-01-04 → 2023-12-31; Stage 3 general trades TRAIN 2020-01-01 → 2023-12-31.
**Detectors:** general G0 (v239 baseline), G1, G3, G4 (gated challengers), G2 (reference, never passed); intraday D0 (v259 baseline), D1, D2, D3 (gated challengers).
**Seeds:** bootstrap resamples 10 000, seed 42 (`WEEK_BOOTSTRAP_SEED`); perturbation noise seed 42.

## Stage 0

Each check must pass before any detector is scored: coverage (a year missing more than 2 sessions stops the audit), G0/D0 parity, and the no-lookahead perturbation of every detector.

### General (SPY and ^VIX daily)

<!-- v270:general-stage0 -->
_pending V270-19_
<!-- /v270:general-stage0 -->

### Intraday (SPY 15-minute RTH)

<!-- v270:intraday-stage0 -->
_pending V270-22_
<!-- /v270:intraday-stage0 -->

## Part 1 — General trend

### Stage 1 — timing against the hindsight truth

<!-- v270:general-stage1 -->
_pending V270-20_
<!-- /v270:general-stage1 -->

### Stage 2 — 20-session forecast

<!-- v270:general-stage2 -->
_pending V270-20_
<!-- /v270:general-stage2 -->

### Stage 3 — label split of the TRAIN trades

<!-- v270:general-stage3 -->
_pending V270-21_
<!-- /v270:general-stage3 -->

## Part 2 — Daily (intraday) trend

### Stage 1 — timing against the hindsight truth

<!-- v270:intraday-stage1 -->
_pending V270-22_
<!-- /v270:intraday-stage1 -->

### Stage 2 — 1-hour forecast

<!-- v270:intraday-stage2 -->
_pending V270-22_
<!-- /v270:intraday-stage2 -->

### Stage 3 — label split of the v259 Plan B trades

<!-- v270:intraday-stage3 -->
_pending V270-23_
<!-- /v270:intraday-stage3 -->

## Multiple comparisons

Every gated comparison of the v270 family (Stages 2 and 3, all detectors, both parts) gets a Benjamini–Hochberg q-value from `ledger_qvalues` over an in-memory `{"id", "p"}` list. No p is written to the ledger. A Stage 3 pass also needs q ≤ 0.10.

<!-- v270:family -->
_pending V270-24_
<!-- /v270:family -->

## Verdicts

<!-- v270:verdicts -->
_pending V270-24_
<!-- /v270:verdicts -->

## Reproduction

<!-- v270:repro-general -->
_pending V270-19_
<!-- /v270:repro-general -->

<!-- v270:repro-train -->
_pending V270-21_
<!-- /v270:repro-train -->

<!-- v270:repro-intraday -->
_pending V270-22_
<!-- /v270:repro-intraday -->

<!-- v270:repro-final -->
_pending V270-24_
<!-- /v270:repro-final -->
```

- [ ] **Step 4: Dispatch general Stage 0 to `backtest-runner`**

The command (the prompt shape is in this part's header; `<log>` = `logs/v270-general-stage0.log`):

```bash
python -u scripts/research/trend_audit_general.py --cache-dir "$MAIN/data/backtest_cache_regime" stage0
```

Write `$MAIN` into the prompt as the absolute path, since the runner's shell does not carry it. Expected return: exit code `0`. Exit `2` with `refusing` means the regime cache's sha256 differs from `GW/hashes.json`; stop and report, never delete the pin to get past it.

- [ ] **Step 5: Check `stage0.json`**

```bash
python - <<'PY'
import json
s0 = json.load(open("data/research/v270/general/stage0.json", encoding="utf-8"))
print("ok", s0["ok"], "problems", s0["problems"])
print("first_label", s0["first_label"])
print({sym: (rec["sha256"] is not None, rec["last"]) for sym, rec in s0["inputs"].items()})
print("parity", s0["g0_parity"]["episodes"], s0["g0_parity"]["mismatch_count"])
print("lookahead", {det: len(lines) for det, lines in s0["lookahead"].items()})
print("2008", s0["episodes_2008"]["reading"], len(s0["episodes_2008"]["episodes"]))
PY
```

Expected:
- `ok True problems []`;
- `first_label 1993-12-13`;
- `{'SPY': (True, '2023-12-29'), '^VIX': (True, '2023-12-29')}` (the last session of 2023);
- `parity <episodes> 0`, with `<episodes>` > 0;
- `lookahead {'G0': 0, 'G1': 0, 'G2': 0, 'G3': 0, 'G4': 0}`;
- `2008 <reading> <n>`.

`ok False` stops the task (this part's Stops rule). Report the `problems` list to the controller.

- [ ] **Step 6: Decide the 2008 row (spec § Stage 0)**

v244's results doc (`docs/superpowers/results/2026-11-23-v244-regime-base-rates.md` § Named episodes) prints `2008 | convert | n/a | n/a | no confirmed CORRECTION`. Look the reading up:

| Reading | What it means | Action |
|---|---|---|
| `reporting artifact` | G0 was down in 2008, on a spell that started before 2008 or on BEAR, which `named_rows` does not count | record it (Step 7) and go on |
| `correction confirmed in 2008` | a CORRECTION spell starts in 2008, so v244's row should have counted it | stop: the two readings disagree; report both to the controller |
| `detector miss` | no down episode overlaps 2008 | already a Stage 0 problem; stop |
| `not in frame` | no 2008 session in the frame | the cache is wrong; stop |

- [ ] **Step 7: Paste Stage 0, write the 2008 sentence and the reproduction lines**

```bash
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md general-stage0 data/research/v270/general/stage0.md
python - <<'PY'
import json
s0 = json.load(open("data/research/v270/general/stage0.json", encoding="utf-8"))
lines = [f"- `data/backtest_cache_regime/{sym}.csv`: sha256 `{rec['sha256']}`, {rec['rows']} rows, {rec['first']} → {rec['last']}"
         for sym, rec in s0["inputs"].items()]
lines.append("- General Stage 0: `python scripts/research/trend_audit_general.py --cache-dir <main checkout>/data/backtest_cache_regime stage0`")
open("logs/v270-repro-general.md", "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
PY
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md repro-general logs/v270-repro-general.md
```

Then, with the Edit tool, add one paragraph directly **below** the `<!-- /v270:general-stage0 -->` line (outside the markers, so a later paste never erases it):

`**2008 (v244's "no confirmed CORRECTION" row):** a reporting artifact. G0 was down through 2008 on <the episodes from the pasted "Episodes 2007-06 .. 2009-06" table that overlap 2008, as key start → end>; v244's `named_rows` counts a spell only if it starts in the year or converts to BEAR in it, so <the spell that started in 2007, or "the BEAR episodes"> did not show. Not a detector bug.`

Fill the angle brackets from the pasted table only.

- [ ] **Step 8: Check `RD`**

```bash
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md
python - <<'PY'
text = open("docs/superpowers/results/2026-12-10-v270-trend-audit.md", encoding="utf-8").read()
want = ["## Stage 0", "## Part 1 — General trend", "## Part 2 — Daily (intraday) trend",
        "## Multiple comparisons", "## Verdicts", "## Reproduction"]
at = [text.index("\n" + h + "\n") for h in want]
print("order", at == sorted(at), "crlf", "\r" in text, "2008", "**2008" in text)
print("headings", [l for l in text.split("\n") if l.startswith("#### ")][:6])
PY
```

Expected: the pending list is exactly `intraday-stage0`, `general-stage1`, `general-stage2`, `general-stage3`, `intraday-stage1`, `intraday-stage2`, `intraday-stage3`, `family`, `verdicts`, `repro-train`, `repro-intraday`, `repro-final` (one per line); `order True crlf False 2008 True`; the headings list starts with `#### Inputs`.

- [ ] **Step 9: Commit**

```bash
git add docs/superpowers/results/2026-12-10-v270-trend-audit.md
git status --short
git commit -m "docs(v270): results doc with general Stage 0 -- coverage, G0 parity, lookahead, 2008 reading (V270-19)"
```

Expected: `git status --short` shows only `RD` staged (`A `); nothing under `data/` or `logs/`.

### Task V270-20: Run general Stages 1–2; record tables and gates

**Model:** sonnet — two scripted runs with fixed JSON checks; the gates are computed by the script, the task only pastes and checks them.

**Files:**
- Modify: `docs/superpowers/results/2026-12-10-v270-trend-audit.md` (markers `general-stage1`, `general-stage2`, `repro-general`)

**Interfaces:**
- Consumes: `trend_audit_general.py ... stage1` (V270-15): `GW/raw_labels.jsonl` (checkpoint, key `"<det>:<year>"`, progress `raw <det>:<year> (<n>/<N>, <pct>%)`), `GW/stage1.json` (keys `ok`, `problems`, `truth`, `scores`, `ath_scores`, `gate`, `passers`, `unknown`), `GW/stage1.md` (`## Truth episodes (re-arm)`, `## Scores`, `## ATH sensitivity (descriptive)`, `## Gate`, `## UNKNOWN sessions`); `... stage2` (V270-16): `GW/stage2.json` (keys `ok`, `problems`, `results`, `gate`, `passers`, `comparisons`, `untested`, and `notes` when Stage 1 had no passer), `GW/stage2.md` (`## Forecast`, `## Gate`, `## Comparisons`). Gate statuses: `"baseline"`, `"reference"`, `"pass"`, `"fail"`. Comparison ids `v270-general-s2-<det>` (`fam.comparison_id`). `logs/v270-paste.py` (V270-19).
- Produces: nothing new; V270-21 reads `GW/stage2.json["passers"]`.

- [ ] **Step 1: Preflight**

```bash
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
git status --short
python -c "import json; s=json.load(open('data/research/v270/general/stage0.json', encoding='utf-8')); print('stage0 ok', s['ok'])"
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md | grep -c '^general-stage[12]$'
ls data/research/v270/general/
```

Expected: an empty status; `stage0 ok True`; `2`; `hashes.json`, `stage0.json`, `stage0.md` and the `v244` folder, plus `raw_labels.jsonl` only if an earlier dispatch of Step 2 was cut off (it resumes). A `stage1.json` already present means Step 2 finished before: go to Step 3.

- [ ] **Step 2: Dispatch Stage 1 to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_general.py --cache-dir "$MAIN/data/backtest_cache_regime" stage1
```

`<log>` = `logs/v270-general-stage1.log`. The script prints `raw <det>:<year> (<n>/<N>, <pct>%)` for each of the 5 detectors × 31 years (1993–2023), so `N = 155`. Expected return: exit `0`. A resumed dispatch prints fewer `raw` lines; that is the checkpoint working.

- [ ] **Step 3: Check `stage1.json`**

```bash
python - <<'PY'
import json
s1 = json.load(open("data/research/v270/general/stage1.json", encoding="utf-8"))
print("ok", s1["ok"], "problems", s1["problems"])
print("scored", s1["truth"]["scored_rearm"], s1["truth"]["scored_ath"])
print("scores", sorted(s1["scores"]), "ath", sorted(s1["ath_scores"]))
print("gate", {d: g["status"] for d, g in sorted(s1["gate"].items())})
print("passers", s1["passers"], "unknown", s1["unknown"])
PY
```

Expected:
- `ok True problems []`;
- two positive episode counts (the re-arm truth and the ATH sensitivity);
- `scores ['G0', 'G1', 'G2', 'G3', 'G4'] ath ['G0', 'G1', 'G2', 'G3', 'G4']`;
- `gate` with `G0: baseline`, `G2: reference`, and `pass` or `fail` for each of `G1`, `G3`, `G4`;
- `passers` = the `pass` ids in the order `G1, G3, G4` (possibly `[]`);
- one non-negative UNKNOWN count per detector.

A different `gate` shape is a part-4 defect: stop.

- [ ] **Step 4: Dispatch Stage 2 to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_general.py --cache-dir "$MAIN/data/backtest_cache_regime" stage2
```

`<log>` = `logs/v270-general-stage2.log`. Stage 2 reads the finished label checkpoint and recomputes nothing. Expected return: exit `0`.

- [ ] **Step 5: Check `stage2.json`**

```bash
python - <<'PY'
import json
s1 = json.load(open("data/research/v270/general/stage1.json", encoding="utf-8"))
s2 = json.load(open("data/research/v270/general/stage2.json", encoding="utf-8"))
print("ok", s2["ok"], "problems", s2["problems"], "notes", s2.get("notes"))
print("results", sorted(s2["results"]) == sorted(["G0", "G2", *s1["passers"]]))
print("passers within stage 1", set(s2["passers"]) <= set(s1["passers"]), s2["passers"])
ids = [c["id"] for c in s2["comparisons"]] + s2["untested"]
print("ids", sorted(ids) == sorted(f"v270-general-s2-{d}" for d in s1["passers"]))
print("gate", {d: g["status"] for d, g in sorted(s2["gate"].items())})
PY
```

Expected: `ok True problems []`, and `notes None` unless Stage 1 had no passer (then the note `no Stage-1 passer: the general chain ends at Stage 1`); `results True`; `passers within stage 1 True [...]`; `ids True`; `gate` with `G0: baseline`, `G2: reference` and `pass`/`fail` for each Stage-1 passer.

- [ ] **Step 6: Paste both stages with a generated status line**

```bash
python - <<'PY'
import json
from pathlib import Path
gw = Path("data/research/v270/general")
for n in (1, 2):
    s = json.loads((gw / f"stage{n}.json").read_text(encoding="utf-8"))
    head = f"**Stage {n} passers:** {', '.join(s['passers']) or 'none'}"
    if n == 1 and not s["passers"]:
        head += " — the general chain ends at Stage 1; Stage 2 reports G0 and G2 only."
    if n == 2 and not s["passers"]:
        head += " — the general chain ends at Stage 2; V270-21 runs no backtest."
    body = head + "\n\n" + (gw / f"stage{n}.md").read_text(encoding="utf-8")
    Path(f"logs/v270-general-stage{n}.md").write_text(body, encoding="utf-8", newline="\n")
PY
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md general-stage1 logs/v270-general-stage1.md
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md general-stage2 logs/v270-general-stage2.md
```

- [ ] **Step 7: Extend the general reproduction lines**

```bash
python - <<'PY'
import json
s0 = json.load(open("data/research/v270/general/stage0.json", encoding="utf-8"))
cmd = "python scripts/research/trend_audit_general.py --cache-dir <main checkout>/data/backtest_cache_regime"
lines = [f"- `data/backtest_cache_regime/{sym}.csv`: sha256 `{rec['sha256']}`, {rec['rows']} rows, {rec['first']} → {rec['last']}"
         for sym, rec in s0["inputs"].items()]
lines += [f"- General Stage {n}: `{cmd} stage{n}`" for n in (0, 1, 2)]
lines.append("- General checkpoints: `data/research/v270/general/raw_labels.jsonl` (detector × year), `v244/` (v244's own per-year labels)")
open("logs/v270-repro-general.md", "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
PY
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md repro-general logs/v270-repro-general.md
```

- [ ] **Step 8: Check `RD`**

```bash
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md
grep -c '^\*\*Stage [12] passers:\*\*' docs/superpowers/results/2026-12-10-v270-trend-audit.md
grep -c '^- General Stage [012]:' docs/superpowers/results/2026-12-10-v270-trend-audit.md
grep -n '^#### Gate$' docs/superpowers/results/2026-12-10-v270-trend-audit.md
```

Expected: `general-stage1` and `general-stage2` no longer listed as pending (V270-22 may already have removed the intraday ones); `2`; `3`; at least two `#### Gate` lines (Stage 1 and Stage 2).

- [ ] **Step 9: Commit**

```bash
git add docs/superpowers/results/2026-12-10-v270-trend-audit.md
git commit -m "docs(v270): general Stages 1-2 -- timing scores, Stage 1 gate, 20-session forecast and Stage 2 gate (V270-20)"
```

If V270-22 committed to `RD` first on a parallel line, rebase onto it; the markers are disjoint, so a conflict means a marker was edited by hand.

Report to the controller: the Stage 1 and Stage 2 passers.

### Task V270-21: Pinned TRAIN backtest with trade rows; general Stage 3

**Model:** sonnet — one pinned backtest and one scripted stage, both through `backtest-runner`; the branch on "no Stage-2 passer" is fixed by the Handoff, and the pass rule is computed by the script.

**Files:**
- Modify: `docs/superpowers/results/2026-12-10-v270-trend-audit.md` (markers `general-stage3`, `repro-train`)

**Interfaces:**
- Consumes: `GW/stage2.json["passers"]` (V270-20); `python scripts/backtest/run_backtest_range.py --train --exit-model v2 --scale-out --json PATH --trades-jsonl PATH` (existing; TRAIN 2020-01-01..2023-12-31, instrument `v1` by default, `--trades-jsonl` checkpointed per ticker in `<trades>.done.jsonl` beside `<trades>.run.json`, resuming with `resuming <path>: <n> ticker(s) already done`; the `--json` output gets the sidecar `<json>.provenance.json` with `data_source`, `manifest_hash`, `excluded`); the watchlist comes from Postgres (`fetch_backtest_data.load_watchlist`). `trend_audit_general.py ... stage3 [--trades PATH]` (V270-16): `GW/stage3.json` keys `ok`, `problems`, `status` (`"ran"` or `"not run: no Stage-2 passer"`), `results` (`{det: {"bullish": dict, "bearish": dict}}`), `gate` (`"baseline"`, `"reference"`, `"pre-q pass"`, `"fail"`), `passers` (pre-q), `comparisons` (ids `v270-general-s3-<det>`), `untested`, `trades`, `trades_sha256`, `rows`, `drops`; `GW/stage3.md`.
- Produces: in `RD` § Reproduction (`repro-train`), the pinned command, its git SHA, the trades JSONL path and sha256, and the summary JSON's sha256 (V270-24 cites them).

Paths: `TR = data/research/v270/train` (ignored), `TR/train.json`, `TR/trades.jsonl`.

- [ ] **Step 1: Preflight and branch**

```bash
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
git status --short
python -c "import json; s=json.load(open('data/research/v270/general/stage2.json', encoding='utf-8')); print('stage2 ok', s['ok'], 'passers', s['passers'])"
ls data/research/v270/train 2>/dev/null
```

Expected: an empty status, `stage2 ok True passers [...]`. Files under `TR` mean an earlier dispatch was cut off; keep them (Step 4 resumes).

- `passers []`: **branch A**, go to Step 7. No backtest runs (Handoff).
- Otherwise: **branch B**, Steps 2–8.

- [ ] **Step 2 (B): Make the watchlist production's, then pin the run's inputs**

Run `/replicate-prod-db` (the watchlist the backtest reads lives in the shared `swing-db` replica). Then:

```bash
python -c "import sys; sys.path.insert(0, 'scripts/data'); from fetch_backtest_data import load_watchlist; w = sorted(load_watchlist()); print('watchlist', len(w))"
git rev-parse HEAD > logs/v270-train-sha.txt && cat logs/v270-train-sha.txt
git status --short
```

Expected: `watchlist <n>` with `n > 0`; one SHA; an empty status. A refused connection means `swing-db` is stopped (`docker start swing-db`); fix the environment, never the code. Never print `.env` values. The SHA in `logs/v270-train-sha.txt` is the commit the backtest runs on. The backtest's resume sidecar (`<trades>.run.json`) keys on `git_head`, the ticker list and the command, so **no commit may land in the worktree until Step 4 returns exit 0**, V270-22's included: tell the controller, who holds any parallel commit until then. A resume after a commit refuses (`belongs to a different run`).

- [ ] **Step 3 (B): Smoke the pinned command on two tickers (scratch)**

```bash
mkdir -p logs/v270-smoke
python -c "import sys; sys.path.insert(0, 'scripts/data'); from fetch_backtest_data import load_watchlist; open('logs/v270-smoke/tickers.txt', 'w').write('\n'.join(sorted(load_watchlist())[:2]) + '\n')"
time python -u scripts/backtest/run_backtest_range.py --train --exit-model v2 --scale-out --tickers-file logs/v270-smoke/tickers.txt --json logs/v270-smoke/train.json --trades-jsonl logs/v270-smoke/trades.jsonl
python -c "import json; rows=[json.loads(l) for l in open('logs/v270-smoke/trades.jsonl', encoding='utf-8') if l.strip()]; print('rows', len(rows), sorted({k for r in rows for k in ('signal_date','entry_date','direction','r_multiple') if k in r}))"
rm -rf logs/v270-smoke
```

Expected: exit 0; `rows <n> ['direction', 'entry_date', 'r_multiple', 'signal_date']` (n may be 0 for two quiet tickers; the key list then prints `[]`, which is fine). Note the `real` time: the full run is about `watchlist / 2` times it. Report the estimate.

- [ ] **Step 4 (B): Dispatch the pinned backtest to `backtest-runner`**

```bash
mkdir -p data/research/v270/train
python -u scripts/backtest/run_backtest_range.py --train --exit-model v2 --scale-out --json data/research/v270/train/train.json --trades-jsonl data/research/v270/train/trades.jsonl
```

`<log>` = `logs/v270-train.log`. This is the spec's pinned command, unchanged: no `--data-source`, no `--strategy`, no `--universe`. It checkpoints per ticker; a second dispatch prints `resuming ...: <n> ticker(s) already done`. A `refused: ... belongs to a different run` line means the code or arguments changed since the first dispatch: stop and report, never delete the checkpoint to get past it. Expected return: exit `0`.

- [ ] **Step 5 (B): Check the trade rows**

```bash
python - <<'PY'
import hashlib, json
from pathlib import Path
tr = Path("data/research/v270/train")
rows = [json.loads(l) for l in (tr / "trades.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
prov = json.loads((tr / "train.json.provenance.json").read_text(encoding="utf-8"))
sig = sorted(r["signal_date"] for r in rows)
print("rows", len(rows), "tickers", len({r["ticker"] for r in rows}))
print("signal", sig[0], sig[-1], "directions", sorted({r["direction"] for r in rows}))
print("r null", sum(r.get("r_multiple") is None for r in rows))
print("source", prov["data_source"], "manifest", prov["manifest_hash"], "excluded", len(prov["excluded"]))
run = json.loads((tr / "trades.jsonl.run.json").read_text(encoding="utf-8"))
print("git_head", run["git_head"] == Path("logs/v270-train-sha.txt").read_text(encoding="utf-8").strip(), "watchlist", len(run["watchlist"]["tickers"]))
for name in ("train.json", "trades.jsonl"):
    print(name, hashlib.sha256((tr / name).read_bytes()).hexdigest())
PY
```

Expected: `rows` in the thousands; the first signal date on or after `2020-01-01` and the last on or before `2023-12-31`; `directions ['bearish', 'bullish']`; a count of null `r_multiple` rows (Stage 3 drops and counts them); `source alpaca` (or `yfinance` if `TRAINING_DATA_SOURCE` says so; record whichever it is); `git_head True watchlist <n>` (Step 2's count); two sha256 lines. A signal date outside TRAIN, or `git_head False`, stops the task.

- [ ] **Step 6 (B): Dispatch Stage 3 to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_general.py --cache-dir "$MAIN/data/backtest_cache_regime" stage3 --trades data/research/v270/train/trades.jsonl
```

`<log>` = `logs/v270-general-stage3.log`. Expected return: exit `0`. Go to Step 8.

- [ ] **Step 7 (A): Dispatch Stage 3 without trades to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_general.py --cache-dir "$MAIN/data/backtest_cache_regime" stage3
```

`<log>` = `logs/v270-general-stage3.log`. Expected return: exit `0`.

- [ ] **Step 8: Check `stage3.json`**

```bash
python - <<'PY'
import hashlib, json
from pathlib import Path
s2 = json.loads(Path("data/research/v270/general/stage2.json").read_text(encoding="utf-8"))
s3 = json.loads(Path("data/research/v270/general/stage3.json").read_text(encoding="utf-8"))
print("ok", s3["ok"], "status", s3["status"], "problems", s3["problems"])
if s3["status"] == "ran":
    sha = hashlib.sha256(Path(s3["trades"]).read_bytes()).hexdigest()
    print("sha match", sha == s3["trades_sha256"], "rows", s3["rows"], "drops", s3["drops"])
    print("results", sorted(s3["results"]) == sorted(["G0", "G2", *s2["passers"]]),
          {d: sorted(v) for d, v in s3["results"].items()})
    print("gate", {d: g["status"] for d, g in sorted(s3["gate"].items())}, "pre-q", s3["passers"])
    ids = [c["id"] for c in s3["comparisons"]] + s3["untested"]
    print("ids", sorted(ids) == sorted(f"v270-general-s3-{d}" for d in s2["passers"]))
PY
```

Expected, branch A: `ok True status not run: no Stage-2 passer problems []` and nothing else.
Expected, branch B: `ok True status ran problems []`; `sha match True`, `rows` equal to Step 5's row count minus the drops; `results True` with `['bearish', 'bullish']` per detector; `gate` with `G0: baseline`, `G2: reference`, and `pre-q pass` or `fail` per Stage-2 passer; `ids True`.

- [ ] **Step 9: Paste Stage 3 and the TRAIN reproduction lines**

```bash
python - <<'PY'
import hashlib, json
from pathlib import Path
s3 = json.loads(Path("data/research/v270/general/stage3.json").read_text(encoding="utf-8"))
if s3["status"] == "ran":
    head = (f"**Status:** ran on {s3['rows']} TRAIN trade rows. **Pre-q passers:** {', '.join(s3['passers']) or 'none'}. "
            "A pre-q pass becomes a pass only with q ≤ 0.10 (§ Multiple comparisons). Shorts are reported, not gated.")
    body = head + "\n\n" + Path("data/research/v270/general/stage3.md").read_text(encoding="utf-8")
    tr = Path("data/research/v270/train")
    prov = json.loads((tr / "train.json.provenance.json").read_text(encoding="utf-8"))
    sha = Path("logs/v270-train-sha.txt").read_text(encoding="utf-8").strip()
    repro = [
        f"- TRAIN backtest (git `{sha}`): `python scripts/backtest/run_backtest_range.py --train --exit-model v2 --scale-out --json data/research/v270/train/train.json --trades-jsonl data/research/v270/train/trades.jsonl`",
        f"- `data/research/v270/train/train.json`: sha256 `{hashlib.sha256((tr / 'train.json').read_bytes()).hexdigest()}`",
        f"- `data/research/v270/train/trades.jsonl`: sha256 `{s3['trades_sha256']}`, {s3['rows']} rows kept, drops {json.dumps(s3['drops'], sort_keys=True)}",
        f"- Training bars: `{prov['data_source']}`, manifest hash `{prov['manifest_hash']}`, {len(prov['excluded'])} tickers excluded by the store",
        f"- Watchlist: {len(json.loads((tr / 'trades.jsonl.run.json').read_text(encoding='utf-8'))['watchlist']['tickers'])} tickers, listed in `data/research/v270/train/trades.jsonl.run.json`",
        "- General Stage 3: `python scripts/research/trend_audit_general.py --cache-dir <main checkout>/data/backtest_cache_regime stage3 --trades data/research/v270/train/trades.jsonl`",
    ]
else:
    body = ("**Status:** not run — no Stage-2 passer. The general chain ends at Stage 2, and no TRAIN backtest was run (Handoff).\n\n"
            + Path("data/research/v270/general/stage3.md").read_text(encoding="utf-8"))
    repro = ["- TRAIN backtest: not run (no general Stage-2 passer)",
             "- General Stage 3: `python scripts/research/trend_audit_general.py --cache-dir <main checkout>/data/backtest_cache_regime stage3`"]
Path("logs/v270-general-stage3.md").write_text(body, encoding="utf-8", newline="\n")
Path("logs/v270-repro-train.md").write_text("\n".join(repro) + "\n", encoding="utf-8", newline="\n")
PY
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md general-stage3 logs/v270-general-stage3.md
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md repro-train logs/v270-repro-train.md
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md | grep -c '^\(general-stage3\|repro-train\)$'
```

Expected: the last command prints `0`.

- [ ] **Step 10: Commit**

```bash
git add docs/superpowers/results/2026-12-10-v270-trend-audit.md
git status --short
git commit -m "docs(v270): general Stage 3 -- label split of the pinned TRAIN trades, pre-q gate (V270-21)"
```

Expected: only `RD` staged; nothing under `data/` or `logs/`. Report to the controller: the branch taken, the row count, the pre-q passers.

### Task V270-22: Run intraday Stages 0–2; record

**Model:** sonnet — three scripted runs through `backtest-runner` with fixed JSON checks; every gate is computed by the script.

**Files:**
- Modify: `docs/superpowers/results/2026-12-10-v270-trend-audit.md` (markers `intraday-stage0`, `intraday-stage1`, `intraday-stage2`, `repro-intraday`)

**Interfaces:**
- Consumes: `python scripts/research/trend_audit_intraday.py [--store NAME] [--cache-dir DIR] [--work-dir DIR] {stage0,stage1,stage2,stage3}` (V270-17/18). `main` checks `rbr.check_hashes(cache_dir, IW)` then `check_store(...)` (pins the 15-minute file's sha256 in `IW/store_hashes.json`; a later different sha prints a reason containing `refusing`), exit `2` on a reason. `IW/stage0.json` keys `ok`, `problems`, `inputs`, `coverage`, `extra_days`, `half_day`, `d0_parity`, `lookahead`; `IW/stage0.md` (`## Inputs`, `## Coverage`, `## Half days`, `## D0 parity`, `## Lookahead`, `## Problems`). `IW/states.jsonl` (key `"<det>:<YYYY-MM>"`, progress `states <det>:<YYYY-MM> (<n>/<N>, <pct>%)`). `IW/stage1.json` keys `ok`, `problems`, `scores`, `gate`, `passers`, `unknown`, `sessions`, `bars`; `IW/stage1.md` (`## Scores`, `## Gate`, `## UNKNOWN share`). `IW/stage2.json` keys `ok`, `problems`, `notes`, `results`, `gate`, `passers`, `comparisons` (ids `v270-intraday-s2-<det>`), `untested`; `IW/stage2.md`. `IS.PARITY_START = 2019-11-18`, `IS.PARITY_SESSIONS = 20`. `logs/v270-paste.py` (V270-19).
- Produces: `IW/stage2.json["passers"]` for V270-23.

- [ ] **Step 1: Preflight**

```bash
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
git status --short
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md | grep -c '^intraday-stage[012]$'
python -c "from swingbot.core.marketdata import history_store as hs; p = hs.file_path('SPY', '15min'); print(p.name, p.exists())"
ls data/research/v270/intraday/ 2>/dev/null
python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_intraday.py
```

Expected: an empty status; `3`; `SPY.csv True`; nothing listed, or files from an earlier cut-off dispatch (keep them: the checkpoint resumes, and a present `stageN.json` means that stage is done, so start at the step after it); `0 failed` and `0 xfailed`. `RD` missing (no `logs/v270-paste.py` or no doc) means V270-19 is not done: stop.

- [ ] **Step 2: Dispatch intraday Stage 0 to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_intraday.py --cache-dir "$MAIN/data/backtest_cache_regime" stage0
```

`<log>` = `logs/v270-intraday-stage0.log`. Expected return: exit `0`. Exit `2` with `refusing` is a changed input file against its pin: stop and report.

- [ ] **Step 3: Check `stage0.json` and the shared pin**

```bash
python - <<'PY'
import json
from pathlib import Path
iw, gw = Path("data/research/v270/intraday"), Path("data/research/v270/general")
s0 = json.loads((iw / "stage0.json").read_text(encoding="utf-8"))
print("ok", s0["ok"], "problems", s0["problems"])
i = s0["inputs"]
print("store", i["SPY_15min"]["sha256"] is not None, i["SPY_15min"]["first"], i["SPY_15min"]["last"], i["SPY_15min"]["bars"])
print("sessions", i["sessions"], i["first_session"], i["last_session"])
print("years", sorted({r["year"] for r in s0["coverage"]}))
print("half_day", s0["half_day"], "extra_days", len(s0["extra_days"]))
p = s0["d0_parity"]
print("parity", len(p["sample"]), p["sample"][0] >= "2019-11-18", p["mismatch_count"])
print("lookahead", {d: len(v) for d, v in s0["lookahead"].items()})
same = json.loads((iw / "hashes.json").read_text(encoding="utf-8")) == json.loads((gw / "hashes.json").read_text(encoding="utf-8"))
print("regime pin shared", same)
PY
```

Expected:
- `ok True problems []`;
- `store True <first> 2023-12-29 15:45:00 <bars>`, with `<first>` no later than `2016-01-04 09:30:00`;
- `sessions <n> 2016-01-04 2023-12-29`;
- `years [2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023]`;
- `half_day []` and a count of extra store days (descriptive);
- `parity 20 True 0`;
- `lookahead {'D0': 0, 'D1': 0, 'D2': 0, 'D3': 0}`;
- `regime pin shared True` (both scripts read the same regime cache bytes).

`ok False` stops the task: a half-day mismatch, a parity mismatch or a lookahead line all mean the audit would score on a broken input. Report the `problems` to the controller.

- [ ] **Step 4: Dispatch intraday Stage 1 to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_intraday.py --cache-dir "$MAIN/data/backtest_cache_regime" stage1
```

`<log>` = `logs/v270-intraday-stage1.log`. The units are 4 detectors × 96 months (2016-01..2023-12), `N = 384`. Expected return: exit `0`.

- [ ] **Step 5: Check `stage1.json`**

```bash
python - <<'PY'
import json
s1 = json.load(open("data/research/v270/intraday/stage1.json", encoding="utf-8"))
print("ok", s1["ok"], "problems", s1["problems"], "sessions", s1["sessions"], "bars", s1["bars"])
print("scores", sorted(s1["scores"]))
print("gate", {d: g["status"] for d, g in sorted(s1["gate"].items())}, "passers", s1["passers"])
print("unknown", s1["unknown"])
PY
```

Expected: `ok True problems []` with the same session count as Stage 0; `scores ['D0', 'D1', 'D2', 'D3']`; `gate` with `D0: baseline` and `pass`/`fail` for each of `D1`, `D2`, `D3`; `passers` in the order `D1, D2, D3` (possibly `[]`); one UNKNOWN share in `[0, 1]` per detector.

- [ ] **Step 6: Dispatch intraday Stage 2 to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_intraday.py --cache-dir "$MAIN/data/backtest_cache_regime" stage2
```

`<log>` = `logs/v270-intraday-stage2.log`. Expected return: exit `0`.

- [ ] **Step 7: Check `stage2.json`**

```bash
python - <<'PY'
import json
s1 = json.load(open("data/research/v270/intraday/stage1.json", encoding="utf-8"))
s2 = json.load(open("data/research/v270/intraday/stage2.json", encoding="utf-8"))
print("ok", s2["ok"], "problems", s2["problems"], "notes", s2.get("notes"))
print("results", sorted(s2["results"]) == sorted(["D0", *s1["passers"]]))
print("passers within stage 1", set(s2["passers"]) <= set(s1["passers"]), s2["passers"])
ids = [c["id"] for c in s2["comparisons"]] + s2["untested"]
print("ids", sorted(ids) == sorted(f"v270-intraday-s2-{d}" for d in s1["passers"]))
PY
```

Expected: `ok True problems []`, `notes` empty or `None` unless Stage 1 had no passer (then `no Stage-1 passer: the intraday chain ends at Stage 1`); `results True`; `passers within stage 1 True [...]`; `ids True`.

- [ ] **Step 8: Paste the three stages and the intraday reproduction lines**

```bash
python - <<'PY'
import json
from pathlib import Path
iw = Path("data/research/v270/intraday")
heads = {0: "**Status:** every Stage 0 check passed.",
         1: "**Stage 1 passers:** {p}{tail1}",
         2: "**Stage 2 passers:** {p}{tail2}"}
for n in (0, 1, 2):
    s = json.loads((iw / f"stage{n}.json").read_text(encoding="utf-8"))
    p = ", ".join(s.get("passers", [])) or "none"
    tail1 = "" if s.get("passers") else " — the intraday chain ends at Stage 1; Stage 2 reports D0 only."
    tail2 = "" if s.get("passers") else " — the intraday chain ends at Stage 2."
    body = heads[n].format(p=p, tail1=tail1, tail2=tail2) + "\n\n" + (iw / f"stage{n}.md").read_text(encoding="utf-8")
    Path(f"logs/v270-intraday-stage{n}.md").write_text(body, encoding="utf-8", newline="\n")
s0 = json.loads((iw / "stage0.json").read_text(encoding="utf-8"))
i = s0["inputs"]
cmd = "python scripts/research/trend_audit_intraday.py --cache-dir <main checkout>/data/backtest_cache_regime"
lines = [f"- `data/market_data/15min/SPY.csv` (history store, RTH via `history_store.load`): sha256 `{i['SPY_15min']['sha256']}`, {i['SPY_15min']['bars']} RTH bars, {i['SPY_15min']['first']} → {i['SPY_15min']['last']}",
         f"- Sessions from SPY's daily bars: {i['sessions']}, {i['first_session']} → {i['last_session']}",
         *[f"- Intraday Stage {n}: `{cmd} stage{n}`" for n in (0, 1, 2)],
         "- Intraday checkpoint: `data/research/v270/intraday/states.jsonl` (detector × month)"]
Path("logs/v270-repro-intraday.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
PY
for n in 0 1 2; do python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md intraday-stage$n logs/v270-intraday-stage$n.md; done
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md repro-intraday logs/v270-repro-intraday.md
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md | grep -c '^\(intraday-stage[012]\|repro-intraday\)$'
```

Expected: the last command prints `0`.

- [ ] **Step 9: Commit**

```bash
git add docs/superpowers/results/2026-12-10-v270-trend-audit.md
git status --short
git commit -m "docs(v270): intraday Stages 0-2 -- coverage, D0 parity, lookahead, timing gate, 1-hour forecast (V270-22)"
```

Expected: only `RD` staged. **Hold this commit while V270-21's TRAIN backtest (its Step 4) is still running**: that run's resume key includes the worktree's `git_head`. If V270-20 or V270-21 committed to `RD` on a parallel line first, rebase onto it; the markers are disjoint. Report to the controller: the Stage 1 and Stage 2 passers.

### Task V270-23: Intraday Stage 3, conditional on v259 Plan B (explicit stop)

**Model:** sonnet — a three-way branch fixed by the script's own status and the presence of Plan B's rows; the one judgement (which Plan B rows file) goes to the partner, not the implementer.

**Files:**
- Modify: `docs/superpowers/results/2026-12-10-v270-trend-audit.md` (marker `intraday-stage3`)

**Interfaces:**
- Consumes: `IW/stage2.json["passers"]` (V270-22); `trend_audit_intraday.py ... stage3 [--trades PATH]` (V270-18), whose order is fixed: no Stage-2 passer gives `status "not run: no Stage-2 passer"`, `ok True`, exit `0`; passers without a readable `--trades` file give `status "blocked"`, `ok False`, a `reason` naming `PLAN_B`, exit `3`; otherwise `status "ran"`, exit `0`, with `rows`, `drops`, `trades`, `trades_sha256`, `gate` (`"baseline"`, `"pre-q pass"`, `"fail"`), `comparisons` (ids `v270-intraday-s3-<det>`). Fill time field `IS.FILL_FIELD = "issued_at"`, R field `IS.R_FIELD = "r_net"`; only fills on or before 2023-12-31 are kept. v259 Plan B writes its rows under `docs/superpowers/results/v259/rows/<run tag>.jsonl` with `SHA256SUMS` beside them (rows over 50 MB stay uncommitted in the v259 worktree, `.claude/worktrees/2026-11-30-v259-intraday-replay-shot`).
- Produces: `IW/stage3.json` (`status` decides whether V270-24 writes the `v270-intraday-stage-3` ledger row).

- [ ] **Step 1: Preflight and Plan B's state**

```bash
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
git status --short
python -c "import json; s=json.load(open('data/research/v270/intraday/stage2.json', encoding='utf-8')); print('stage2 ok', s['ok'], 'passers', s['passers'])"
ls "$MAIN/docs/superpowers/results/v259/rows/" 2>/dev/null
ls "$MAIN/.claude/worktrees/2026-11-30-v259-intraday-replay-shot/docs/superpowers/results/v259/rows/" 2>/dev/null
grep -c '"id": "v259-\(long\|short\)' "$MAIN/docs/superpowers/results/preregistration-ledger.jsonl"
```

Expected: an empty status and `stage2 ok True passers [...]`. Then pick the branch:

| Stage-2 passers | Plan B rows files listed | Branch |
|---|---|---|
| `[]` | any | **N** (not run): Step 2 |
| non-empty | none | **X** (blocked, the expected state while Plan B is unimplemented): Step 2 |
| non-empty | one or more `.jsonl` | **R** (run): Step 3 |

- [ ] **Step 2 (N or X): Dispatch Stage 3 without trades to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_intraday.py --cache-dir "$MAIN/data/backtest_cache_regime" stage3
```

`<log>` = `logs/v270-intraday-stage3.log`. Expected return: exit `0` on branch N, exit `3` on branch X. Exit `3` is the designed stop, not a failure; any other code stops the task. Go to Step 5.

- [ ] **Step 3 (R): Ask which rows file is Plan B's trade set**

Report the listed rows files, Plan B's `stage*.json` files and its ledger row count to the controller, who asks the partner which run tag holds Plan B's replay trade rows for v270 to tag. v270 reads those rows and never re-runs or spends Plan B's D0 shot (spec § Stage 3). Then check the chosen file against its checksum:

```bash
ROWS=<the file the partner named, absolute path>
(cd "$(dirname "$ROWS")" && grep " $(basename "$ROWS")$" SHA256SUMS | sha256sum -c -)
python -c "import json,sys; r=[json.loads(l) for l in open(sys.argv[1], encoding='utf-8') if l.strip()]; print('rows', len(r), 'issued_at', sum(x.get('issued_at') is not None for x in r), 'r_net', sum(x.get('r_net') is not None for x in r), 'first', min(x['issued_at'] for x in r if x.get('issued_at')))" "$ROWS"
```

Expected: `<name>: OK`; a positive row count with `issued_at` and `r_net` on most rows, and a first fill on or after 2016-01-04. A checksum mismatch stops the task.

- [ ] **Step 4 (R): Dispatch Stage 3 with Plan B's rows to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_intraday.py --cache-dir "$MAIN/data/backtest_cache_regime" stage3 --trades "$ROWS"
```

Write `$ROWS` into the prompt as the absolute path. `<log>` = `logs/v270-intraday-stage3.log`. Expected return: exit `0`.

- [ ] **Step 5: Check `stage3.json`**

```bash
python - <<'PY'
import json
s2 = json.load(open("data/research/v270/intraday/stage2.json", encoding="utf-8"))
s3 = json.load(open("data/research/v270/intraday/stage3.json", encoding="utf-8"))
print("ok", s3["ok"], "status", s3["status"], "problems", s3["problems"])
print("reason", s3.get("reason"))
if s3["status"] == "ran":
    print("rows", s3["rows"], "drops", s3["drops"], "sha", s3["trades_sha256"])
    print("results", sorted(s3["results"]) == sorted(["D0", *s2["passers"]]))
    print("gate", {d: g["status"] for d, g in sorted(s3["gate"].items())}, "pre-q", s3["passers"])
    ids = [c["id"] for c in s3["comparisons"]] + s3["untested"]
    print("ids", sorted(ids) == sorted(f"v270-intraday-s3-{d}" for d in s2["passers"]))
PY
```

Expected:
- branch N: `ok True status not run: no Stage-2 passer problems []`, `reason None`;
- branch X: `ok False status blocked problems []`, and a reason that reads `v259 Plan B replay rows are absent (no --trades given): Part 2 stops at Stage 2 (docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md)`;
- branch R: `ok True status ran problems []`, a positive `rows`, `results True`, `D0: baseline` plus `pre-q pass` or `fail` per Stage-2 passer, `ids True`.

- [ ] **Step 6: Paste Stage 3 with its status paragraph**

```bash
python - <<'PY'
import json
from pathlib import Path
iw = Path("data/research/v270/intraday")
s3 = json.loads((iw / "stage3.json").read_text(encoding="utf-8"))
cmd = "python scripts/research/trend_audit_intraday.py --cache-dir <main checkout>/data/backtest_cache_regime stage3"
if s3["status"] == "blocked":
    head = ("Part 2 stops at Stage 2, per the spec's stop rule: v259 Plan B's replay has not produced its trade rows. "
            "No `v270-intraday-stage-3` ledger row is written; a later run of this stage, once Plan B ships, adds it.")
elif s3["status"] == "ran":
    head = (f"**Status:** ran on {s3['rows']} Plan B rows filled on or before 2023-12-31 (`{s3['trades']}`, sha256 `{s3['trades_sha256']}`). "
            f"**Pre-q passers:** {', '.join(s3['passers']) or 'none'}. A pre-q pass becomes a pass only with q ≤ 0.10.")
    cmd += f" --trades {s3['trades']}"
else:
    head = "**Status:** not run — no intraday Stage-2 passer. The intraday chain ends at Stage 2."
body = head + f"\n\nCommand: `{cmd}`\n\n" + (iw / "stage3.md").read_text(encoding="utf-8")
Path("logs/v270-intraday-stage3.md").write_text(body, encoding="utf-8", newline="\n")
PY
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md intraday-stage3 logs/v270-intraday-stage3.md
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md
```

Expected: the pending list is exactly `family`, `verdicts`, `repro-final` (V270-20..22 are done) or a superset holding only markers of tasks not yet run.

- [ ] **Step 7: Commit**

```bash
git add docs/superpowers/results/2026-12-10-v270-trend-audit.md
git status --short
git commit -m "docs(v270): intraday Stage 3 -- <ran | not run | blocked on v259 Plan B> (V270-23)"
```

Pick the one word that matches `status`. Expected: only `RD` staged. Report the branch to the controller; branch X is the planned close-out state while Plan B is unimplemented (Handoff).

### Task V270-24: Family q-values, verdicts, reproduction block, ledger rows

**Model:** sonnet — one offline command, then generated tables and ledger rows from fixed rules; `append_ledger_row` validates every row.

**Files:**
- Modify: `docs/superpowers/results/2026-12-10-v270-trend-audit.md` (markers `family`, `verdicts`, `repro-final`)
- Modify: `docs/superpowers/results/preregistration-ledger.jsonl` (three or four appended rows, through `append_ledger_row` only)

**Interfaces:**
- Consumes: `trend_audit_general.py family --intraday-dir DIR [--out-dir DIR]` (V270-16; offline: reads only the stage JSONs, checks no hash). It writes `GW/family.json` = `{"ok", "problems", "count", "q_max", "comparisons": [{"id", "p", "q"}], "verdicts": {part: {det: {"pre_q", "q", "final", "reasons"}}}, "missing": [...]}` and `GW/family.md` (`## Comparisons (<count>)`, `## Stage 3 verdicts`). `final` is `"pass"` only with a pre-q pass and `q <= 0.10`. A blocked intraday Stage 3 shows in `missing` as `intraday stage3: blocked`. The stage JSONs of V270-19..23. `stats.append_ledger_row(row)`, `stats.load_ledger()` (existing; a row needs exactly `id`, `date`, `hypothesis`, `instrument`, `n`, `exp_r`, `p`, `verdict`, `record` plus optional `data_source` in `("alpaca", "yfinance")`; a `DESCRIPTION` row must carry `p: null`; a duplicate id raises). `ta.RESAMPLES`, `ta.SEED` (V270-1), `la.NOISE_SEED` (V270-9, `swingbot.core.backtesting.trend_audit.lookahead`).
- Produces: ledger ids `v270-general-stages-1-2`, `v270-general-stage-3`, `v270-intraday-stages-1-2`, and `v270-intraday-stage-3` only when intraday Stage 3 ran.

- [ ] **Step 1: Preflight**

```bash
git status --short
ls data/research/v270/general/stage3.json data/research/v270/intraday/stage3.json
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md
grep -c '"id": "v270-' docs/superpowers/results/preregistration-ledger.jsonl
```

Expected: an empty status; both files listed; pending exactly `family`, `verdicts`, `repro-final`; `0` (a non-zero count means this task ran before: Step 6 skips rows already written).

- [ ] **Step 2: Dispatch the family command to `backtest-runner`**

```bash
python -u scripts/research/trend_audit_general.py family --intraday-dir data/research/v270/intraday
```

`<log>` = `logs/v270-family.log`. Expected return: exit `0`, in seconds.

- [ ] **Step 3: Check `family.json`**

```bash
python - <<'PY'
import json
from pathlib import Path
gw, iw = Path("data/research/v270/general"), Path("data/research/v270/intraday")
fam = json.loads((gw / "family.json").read_text(encoding="utf-8"))
found = []
for folder in (gw, iw):
    for n in (2, 3):
        p = folder / f"stage{n}.json"
        s = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        if s.get("ok"):
            found += [c["id"] for c in s["comparisons"]]
print("ok", fam["ok"], "q_max", fam["q_max"], "count", fam["count"], fam["count"] == len(found))
print("ids", [c["id"] for c in fam["comparisons"]] == found)
print("q in [0,1]", all(c["q"] is None or 0 <= c["q"] <= 1 for c in fam["comparisons"]))
print("missing", fam["missing"])
print("verdicts", {part: {d: v["final"] for d, v in vs.items()} for part, vs in fam["verdicts"].items()})
PY
```

Expected: `ok True q_max 0.1 count <n> True`; `ids True`; `q in [0,1] True`; `missing` holds `intraday stage3: blocked` when V270-23 took branch X, and nothing for a stage that ran or was "not run" (both are ok payloads); one `pass`/`fail` per Stage 3 pre-q candidate. `count 0` is a valid result: no challenger reached a gated comparison.

- [ ] **Step 4: Paste the family table and generate the verdicts**

```bash
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md family data/research/v270/general/family.md
python - <<'PY'
import json
from pathlib import Path
gw, iw = Path("data/research/v270/general"), Path("data/research/v270/intraday")
fam = json.loads((gw / "family.json").read_text(encoding="utf-8"))


def load(folder, n):
    p = folder / f"stage{n}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def why(stage, det):
    return "; ".join(stage.get("gate", {}).get(det, {}).get("reasons", [])) or "-"


def verdict(part, folder, det):
    s1, s2, s3 = (load(folder, n) for n in (1, 2, 3))
    status = s1["gate"][det]["status"]
    if status == "baseline":
        return "baseline", "the bar to beat; never gated"
    if status == "reference":
        return "reference", "restates the truth; never passed"
    if status == "fail":
        return "fails Stage 1", why(s1, det)
    if s2.get("gate", {}).get(det, {}).get("status") != "pass":
        return "fails Stage 2", why(s2, det)
    final = fam["verdicts"].get(part, {}).get(det)
    if final is None:
        return f"passes Stage 2; Stage 3 {s3.get('status', 'absent')}", "-"
    q = "q missing" if final["q"] is None else f"q {final['q']:.3f}"
    label = "passes Stage 3" if final["final"] == "pass" else "fails Stage 3"
    return label, "; ".join([q, *final["reasons"]])


lines = ["| Part | Detector | Verdict | Detail |", "| --- | --- | --- | --- |"]
for part, folder, dets in (("general", gw, ("G0", "G2", "G1", "G3", "G4")),
                           ("intraday", iw, ("D0", "D1", "D2", "D3"))):
    lines += [f"| {part} | {d} | " + " | ".join(verdict(part, folder, d)) + " |" for d in dets]
lines += ["", "A Stage 3 pass licenses nothing live. It earns the right to brainstorm a follow-on spec, "
          "which needs either an idea-screen variant that can measure a market-wide condition or an exemption "
          "the partner grants in writing; v270 grants neither. That spec must also argue its mechanism against "
          "the closed v17 P2a `REGIME_ALLOW` row (0 of 44 cells on TRAIN)."]
Path("logs/v270-verdicts.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
PY
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md verdicts logs/v270-verdicts.md
```

Then, with the Edit tool, add one sentence directly below the `<!-- /v270:verdicts -->` line, outside the markers, that names the detectors passing Stage 3 (or says that none did) and where each part's chain ended, using only the verdict table above.

- [ ] **Step 5: Write the final reproduction lines**

```bash
python - <<'PY'
import subprocess
from pathlib import Path
from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.trend_audit import lookahead as la
code = subprocess.run(["git", "log", "-1", "--format=%H", "--", "swingbot", "scripts", "tests"],
                      capture_output=True, text=True, check=True).stdout.strip()
lines = [f"- Code: every stage ran on commit `{code}` (the last commit touching `swingbot/`, `scripts/` or `tests/`; part 5 changes only this doc and the ledger)",
         "- Family q-values: `python scripts/research/trend_audit_general.py family --intraday-dir data/research/v270/intraday`",
         f"- Bootstrap: {ta.RESAMPLES} resamples, seed {ta.SEED} (`WEEK_BOOTSTRAP_SEED`); perturbation noise seed {la.NOISE_SEED}",
         "- Outputs: `data/research/v270/general/stage{0,1,2,3}.{json,md}`, `family.{json,md}`; `data/research/v270/intraday/stage{0,1,2,3}.{json,md}` (git-ignored; rebuilt by the commands above)"]
Path("logs/v270-repro-final.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
PY
python logs/v270-paste.py paste docs/superpowers/results/2026-12-10-v270-trend-audit.md repro-final logs/v270-repro-final.md
python logs/v270-paste.py pending docs/superpowers/results/2026-12-10-v270-trend-audit.md
grep -c '_pending' docs/superpowers/results/2026-12-10-v270-trend-audit.md
```

Expected: the pending list is empty and the `_pending` count is `0`. Check the printed seeds read `10000`, `42` and `42`; anything else stops the task (Global Constraints pin them).

- [ ] **Step 6: Append the ledger rows**

```bash
python - <<'PY'
import json
from datetime import date
from pathlib import Path
from swingbot.core.backtesting.instrument import stats

RD = "docs/superpowers/results/2026-12-10-v270-trend-audit.md"
gw, iw = Path("data/research/v270/general"), Path("data/research/v270/intraday")
ld = lambda p: json.loads(p.read_text(encoding="utf-8"))
g1, g2, g3 = (ld(gw / f"stage{n}.json") for n in (1, 2, 3))
i1, i2, i3 = (ld(iw / f"stage{n}.json") for n in (1, 2, 3))
fam = ld(gw / "family.json")
names = lambda s: ", ".join(s.get("passers", [])) or "none"
final = lambda part: ", ".join(d for d, v in fam["verdicts"].get(part, {}).items() if v["final"] == "pass") or "none"
base = {"date": date.today().isoformat(), "instrument": "v1", "exp_r": None, "p": None,
        "verdict": "DESCRIPTION", "record": RD}
split = ("label split by each Stage-2 passer's confirmed label; longs gated (ExpR against < not against, "
         "week-clustered 95% CI of the difference below 0, N against >= 30, at least as negative as the baseline, "
         "q <= 0.10 in the v270 family), shorts reported; a pass licenses only a follow-on brainstorm")
rows = [dict(base, id="v270-general-stages-1-2", n=g1["truth"]["scored_rearm"], data_source="yfinance",
             hypothesis=("v270 Part 1 trend-detector audit, Stages 1-2 (SPY and ^VIX daily, hash-pinned, 1993-12-13 to 2023-12-31): "
                         "G0 (v239 baseline) and challengers G1, G3, G4 (G2 reference) timed against a hindsight drawdown truth "
                         "(re-arm peak) and a 10% zigzag, then a 20-session SPY forward-return spread (20-session block bootstrap). "
                         f"Descriptive; moves no gate. n = scored truth episodes. Stage 1 passers: {names(g1)}; Stage 2 passers: {names(g2)}."))]
if g3["status"] == "ran":
    prov = ld(Path("data/research/v270/train/train.json.provenance.json"))
    rows.append(dict(base, id="v270-general-stage-3", n=g3["rows"], data_source=prov["data_source"],
                     hypothesis=("v270 Part 1 Stage 3: pinned TRAIN trade set (run_backtest_range --train --exit-model v2 --scale-out, "
                                 f"2020-01-01 to 2023-12-31), {split}. n = trade rows kept. Final passes: {final('general')}.")))
else:
    rows.append(dict(base, id="v270-general-stage-3", n=0,
                     hypothesis="v270 Part 1 Stage 3: not run: no Stage-2 passer, so no TRAIN backtest was run (n = 0)."))
rows.append(dict(base, id="v270-intraday-stages-1-2", n=i1["sessions"], data_source="alpaca",
                 hypothesis=("v270 Part 2 intraday trend-detector audit, Stages 1-2 (SPY 15-minute RTH, history store, hash-pinned, "
                             "2016-01-04 to 2023-12-31): D0 (v259 baseline) and challengers D1, D2, D3 timed against a seeded 0.4% "
                             "session zigzag, then a 4-bar SPY forward-return spread (1-session block bootstrap). Descriptive; moves no gate. "
                             f"n = sessions. Stage 1 passers: {names(i1)}; Stage 2 passers: {names(i2)}. Stage 3: {i3['status']}.")))
if i3["status"] == "ran":
    rows.append(dict(base, id="v270-intraday-stage-3", n=i3["rows"], data_source="alpaca",
                     hypothesis=(f"v270 Part 2 Stage 3: v259 Plan B replay rows filled on or before 2023-12-31, tagged at the fill bar, "
                                 f"{split}. n = trade rows kept. Final passes: {final('intraday')}.")))
have = {row["id"] for row in stats.load_ledger()}
for row in rows:
    if row["id"] in have:
        print("skip", row["id"])
        continue
    stats.append_ledger_row(row)
    print("appended", row["id"], "n", row["n"])
PY
git diff --stat docs/superpowers/results/preregistration-ledger.jsonl
python scripts/dev/testrun.py file tests/backtesting/test_preregistration_ledger_file.py
```

Expected: `appended v270-general-stages-1-2 n <k>`, `appended v270-general-stage-3 n <rows or 0>`, `appended v270-intraday-stages-1-2 n <sessions>`, plus `appended v270-intraday-stage-3 ...` only when intraday Stage 3 ran; the diff shows that many added lines and none removed; `0 failed` and `0 xfailed`. A `ValueError` from `append_ledger_row` stops the task: fix the row in this snippet, never the ledger by hand.

- [ ] **Step 7: Final check of `RD`**

```bash
python - <<'PY'
text = open("docs/superpowers/results/2026-12-10-v270-trend-audit.md", encoding="utf-8").read()
for marker in ("general-stage0", "intraday-stage0", "general-stage1", "general-stage2", "general-stage3",
               "intraday-stage1", "intraday-stage2", "intraday-stage3", "family", "verdicts",
               "repro-general", "repro-train", "repro-intraday", "repro-final"):
    assert text.count(f"<!-- v270:{marker} -->") == 1 and text.count(f"<!-- /v270:{marker} -->") == 1, marker
assert "_pending" not in text and "\r" not in text and "**2008" in text
print("RD complete", len(text.splitlines()), "lines")
PY
```

Expected: `RD complete <n> lines`.

- [ ] **Step 8: Commit**

```bash
git add docs/superpowers/results/2026-12-10-v270-trend-audit.md docs/superpowers/results/preregistration-ledger.jsonl
git status --short
git commit -m "docs(v270): family q-values, verdicts, reproduction block and DESCRIPTION ledger rows (V270-24)"
```

Expected: exactly those two files staged. Report to the controller: the verdict table, the ledger ids written, and whether intraday Stage 3 is still blocked (then the plan closes out with Part 2 at Stage 2, Handoff).

