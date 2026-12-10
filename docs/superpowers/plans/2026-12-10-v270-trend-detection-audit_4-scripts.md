# v270 part 4: the two checkpointed research scripts

**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Index:** [2026-12-10-v270-trend-detection-audit_0-index.md](2026-12-10-v270-trend-detection-audit_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the task ledger apply to every task here.

This part wires the pure `trend_audit` package (parts 1-3) to real data in two
scripts under `scripts/research/`. `trend_audit_general.py` (`gs` below) reads
the hash-pinned regime cache, cut at 2023-12-31, and runs `stage0`..`stage3`
plus the `family` q-value command. `trend_audit_intraday.py` (`isx` below)
reads the SPY 15-minute history store through `history_store.load(..., "rth")`
and the audit sessions, and runs `stage0`..`stage3`. Each stage writes
`stageN.json` and `stageN.md` into its work dir and refuses to start until the
previous stage's JSON exists and is ok. Long label computations go through
`JsonlCheckpoint`: one unit per detector x year (general, key `"<det>:<year>"`)
or detector x month (intraday, key `"<det>:<YYYY-MM>"`). A restart skips
finished units, and progress prints `(<n>/<N>, <pct>%)`.

Shared conventions for every task here:

- Script imports follow `scripts/research/regime_base_rates.py`: `ROOT`, then
  `sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "data")]`, then
  `import fetch_regime_data as frd` and the package modules, each with
  `# noqa: E402`. Tests import the scripts as
  `from scripts.research import trend_audit_general as gs` and
  `from scripts.research import trend_audit_intraday as isx`.
- Package aliases: `ta` (`trend_audit`), `gd` (`general_detectors`), `gt`
  (`general_truth`), `zz` (`zigzag`), `gm` (`general_metrics`), `idet`
  (`intraday_detectors`), `itr` (`intraday_truth`), `im`
  (`intraday_metrics`), `la` (`lookahead`), `tas` (`sessions`), `fc`
  (`forecast`), `ts` (`trade_split`), `fam` (`family`); `rbr` for
  `scripts.research.regime_base_rates`, `hs` for
  `swingbot.core.marketdata.history_store`, `br`/`ep` for
  `bear_regime`/`regime_episodes`.
- Every stage function returns its payload already round-tripped through JSON
  (`gs.native`), so the returned dict equals what `stageN.json` holds.
- Tests touch no database and no real data: synthetic frames come from
  `tests/regime/test_regime_base_rates.py` (`_frames`, `_cache`) and
  `tests/trend_audit/test_intraday_d0.py` (`intraday_fixture`, `wave`,
  `GAP_DAY`). Tests that would depend on part 3's scoring internals replace the
  scoring call with a stub through `monkeypatch`, so they pin the wiring and
  not the metric.
- Exit codes: `0` ok, `2` refused or a stage that is not ok, `3` intraday
  Stage 3 blocked (no v259 Plan B rows).

# Phase 5: Research scripts

### Task V270-14: General script: inputs, hash pin, Stage 0 (2008 episodes, coverage, G0 parity, perturbation)

**Model:** opus — Stage 0 is the audit's stop rule; a parity or coverage check that cannot fail lets every later stage score a broken baseline

**Files:**
- Create: `scripts/research/trend_audit_general.py`
- Create: `tests/trend_audit/test_trend_audit_general.py`
- Modify: `scripts/research/README.md` (one table row)
- Modify: `.gitignore` (add `data/research/`; the work dirs are not ignored today, `git check-ignore data/research/v270/general/x.json` prints nothing)

**Interfaces:**
- Consumes: `ta.END`, `ta.GENERAL_START` (V270-1); `tas.coverage`,
  `tas.coverage_stops`, `CoverageYear.to_dict()` (V270-2);
  `gd.g0_keys(spy, vix)`, `gd.g0_episodes(keys) -> list[ep.Episode]`,
  `gd.GENERAL_DETECTORS` (V270-6); `la.general_cuts(index, n)`,
  `la.general_failures(detector, spy, vix, cuts) -> list[str]` (V270-9);
  `rbr.check_hashes(cache_dir, work_dir) -> str | None`,
  `rbr.load_cache(cache_dir) -> (spy, vix)`, `rbr.labelled(spy, vix, work_dir)`,
  `rbr.episodes(days)`, `rbr.correction_spells(eps)`, `rbr.named_rows(spells)`;
  `frd.CACHE_DIR`, `frd.csv_path`; `ep.Episode(key, start, end, sessions)`,
  `ep.BEAR_KEY`, `ep.CORRECTION_KEY`, `ep.CORRECTION_STRESS_KEY`.
- Produces (V270-15..V270-18 call them):
  - `ROOT`, `WORK_DIR = ROOT / "data" / "research" / "v270" / "general"`,
    `CUTS = 12`, `MAX_LINES = 20`, `V244_DIR = "v244"`,
    `WINDOW_2008 = (date(2007, 6, 1), date(2009, 6, 30))`.
  - `load_inputs(cache_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]` — `rbr.load_cache` then `.loc[:pd.Timestamp(ta.END)]` on both.
  - `sessions_of(spy: pd.DataFrame) -> pd.DatetimeIndex` — `spy.index[br.MIN_BARS:]`, v244's labelled range (the D every detector is scored on).
  - `native(obj) -> object` — `json.loads(json.dumps(obj, default=_jsonable))`; `_jsonable` turns `date`/`datetime`/`Timestamp` into ISO strings and `np.generic` into `.item()`.
  - `md_table(header: Sequence[str], rows: Sequence[Sequence]) -> list[str]` — Markdown table lines plus a trailing `""`; `None` prints `n/a`.
  - `write_outputs(work_dir: Path, stage: int, payload: dict, markdown: str) -> None` — `stage<N>.json` (indent 2, sorted keys, trailing newline) and `stage<N>.md`, both `encoding="utf-8", newline="\n"`, creating `work_dir`.
  - `require_ok(work_dir: Path, stage: int) -> dict` — the stage's payload; prints `error: <reason>` to stderr and raises `SystemExit(2)` when `stage<N>.json` is missing or its `"ok"` is not true (reason = the path, or the payload's `problems` joined with `; `).
  - `episode_diff(want: Sequence[ep.Episode], got: Sequence[ep.Episode]) -> list[str]`.
  - `reading_2008(eps: Sequence[ep.Episode], *, has_2008: bool) -> str` — one of `"not in frame"`, `"reporting artifact"`, `"correction confirmed in 2008"`, `"detector miss"`.
  - `stage0(spy, vix, work_dir: Path) -> dict` — keys `ok`, `problems`, `first_label`, `inputs`, `coverage`, `g0_parity`, `episodes_2008`, `lookahead`.
  - `build_parser() -> argparse.ArgumentParser` (globals `--cache-dir`, `--work-dir`; subcommand `stage0`); `main(argv=None) -> int`; module dicts `_RUNNERS` (needs the data) and `_OFFLINE` (needs none) that later tasks extend.

**Stage 0 rules (spec § Stage 0; Corrections):**

1. *Window.* `sessions_of(spy)[0].date()` must equal `ta.GENERAL_START`, else the problem `first labelled session <d> is not 1993-12-13`. An empty `sessions_of` is the problem `no session to label: fewer than 221 SPY bars`.
2. *Coverage.* The expected sessions are every SPY date in the cut frame (SPY's daily bars are the calendar). SPY counts `1` per date with a non-null `Close`; `^VIX` counts `1` per VIX date with a non-null `Close`. Both go through `tas.coverage(days, counts)` (default `(1,)`). Each row is `{"series": "SPY" | "^VIX", **row.to_dict()}`. Each `tas.coverage_stops` line becomes the problem `"<series> <line>"`, for example `^VIX 1994: 3 sessions missing (max 2)`.
3. *G0 parity.* v244's list is `rbr.episodes(rbr.labelled(spy, vix, work_dir / V244_DIR))` (its own per-year checkpoint). The adapter's list is `gd.g0_episodes(gd.g0_keys(spy, vix))`. `episode_diff` compares `(key, start, end, sessions)`: first `count <a> != <b>` when the lengths differ, then `#<i>: v244 <tuple> != g0 <tuple>` per differing position. `g0_parity = {"episodes": len(v244), "mismatch_count": n, "mismatches": first MAX_LINES}`. Any mismatch adds the problem `G0 parity: <n> mismatches (first: <line>)`.
4. *2008.* `episodes_2008 = {"window": [iso, iso], "episodes": [...], "named_2008": [...], "reading": ...}`. `episodes` holds v244's episodes that overlap `WINDOW_2008` (`start <= hi and end >= lo`) as `{key, start, end, sessions}`. `named_2008` holds `rbr.named_rows(rbr.correction_spells(v244))` rows with `year == 2008`. `has_2008` is true when any SPY session falls in 2008. The reading `"detector miss"` adds the problem `2008: no BEAR or CORRECTION episode overlaps 2008`. Everything else is recorded for V270-19, where a person decides between artifact and bug.
5. *Perturbation.* `cuts = la.general_cuts(spy.index, CUTS)`, then `lookahead = {det: la.general_failures(det, spy, vix, cuts) for det in gd.GENERAL_DETECTORS}`. Each failure line adds the problem `lookahead <det>: <line>`.
6. *Inputs.* `inputs[symbol] = {"sha256": <from work_dir/"hashes.json" when present, else None>, "rows": n, "first": iso, "last": iso}` for `SPY` and `^VIX`. This is the reproduction block's source.
7. `ok = not problems`. `stage0.md` holds the sections `## Inputs`, `## Coverage`, `## G0 parity`, `## Episodes 2007-06 .. 2009-06`, `## Lookahead` and `## Problems` (`none` when empty).

`reading_2008` rules, in order: `has_2008` false gives `"not in frame"`. If no
episode with key in `(BEAR, CORRECTION, CORRECTION_STRESS)` overlaps
2008-01-01..2008-12-31, the reading is `"detector miss"`. If a `CORRECTION`/`CORRECTION_STRESS`
episode **starts** in 2008, it is `"correction confirmed in 2008"`. Otherwise
it is `"reporting artifact"`: G0 was down in 2008, but on a spell that started earlier
or on BEAR, which `named_rows` does not count.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_trend_audit_general.py`

```python
"""v270 V270-14..16: the general trend audit script on synthetic frames."""
from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from scripts.research import trend_audit_general as gs
from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.market import bear_regime as br
from swingbot.core.market import regime_episodes as ep
from tests.regime.test_regime_base_rates import _cache, _frames

# 221 business days ending 1993-12-13: index[MIN_BARS] is the window start.
START93 = pd.bdate_range(end="1993-12-13", periods=br.MIN_BARS + 1)[0].date().isoformat()


def frames93(n=300):
    return _frames(n, START93)


def run(cache, work, *args):
    return gs.main(["--cache-dir", str(cache), "--work-dir", str(work), *args])


def test_constants():
    assert gs.WORK_DIR == gs.ROOT / "data" / "research" / "v270" / "general"
    assert (gs.CUTS, gs.MAX_LINES, gs.V244_DIR) == (12, 20, "v244")
    assert gs.WINDOW_2008 == (date(2007, 6, 1), date(2009, 6, 30))


def test_frames93_start_at_the_window_start():
    spy, _ = frames93()
    assert gs.sessions_of(spy)[0].date() == ta.GENERAL_START


def test_load_inputs_cuts_at_end(tmp_path):
    spy, vix = gs.load_inputs(_cache(tmp_path, 300, "2023-01-02"))
    assert spy.index[-1].date() == date(2023, 12, 29) == vix.index[-1].date()


def test_write_outputs_round_trips_dates_and_numpy(tmp_path):
    payload = {"ok": True, "problems": [], "day": date(2008, 1, 2), "n": np.int64(3)}
    gs.write_outputs(tmp_path / "w", 0, gs.native(payload), "# s0\n")
    stored = json.loads((tmp_path / "w" / "stage0.json").read_text(encoding="utf-8"))
    assert stored == {"ok": True, "problems": [], "day": "2008-01-02", "n": 3}
    assert (tmp_path / "w" / "stage0.md").read_bytes() == b"# s0\n"
    assert gs.require_ok(tmp_path / "w", 0) == stored


def test_require_ok_refuses_a_missing_or_failed_stage(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        gs.require_ok(tmp_path, 1)
    assert exc.value.code == 2 and "stage1.json" in capsys.readouterr().err
    gs.write_outputs(tmp_path, 1, {"ok": False, "problems": ["1994: 3 sessions missing (max 2)"]}, "")
    with pytest.raises(SystemExit) as exc:
        gs.require_ok(tmp_path, 1)
    assert exc.value.code == 2 and "3 sessions missing" in capsys.readouterr().err


def test_md_table_prints_na_for_none():
    assert gs.md_table(["A", "B"], [[1, None]]) == ["| A | B |", "| --- | --- |", "| 1 | n/a |", ""]


def _e(key, start, end, n):
    return ep.Episode(key, start, end, n)


def test_episode_diff_reports_count_then_positions():
    a = [_e(ep.NORMAL_KEY, date(2007, 1, 2), date(2007, 7, 1), 120)]
    b = [_e(ep.NORMAL_KEY, date(2007, 1, 2), date(2007, 7, 2), 121), a[0]]
    out = gs.episode_diff(a, b)
    assert out[0] == "count 1 != 2" and out[1].startswith("#0: v244 ")
    assert gs.episode_diff(a, list(a)) == []


def test_reading_2008():
    corr = _e(ep.CORRECTION_KEY, date(2007, 11, 1), date(2008, 1, 21), 55)
    bear = _e(ep.BEAR_KEY, date(2008, 1, 22), date(2009, 4, 1), 300)
    normal = _e(ep.NORMAL_KEY, date(2007, 1, 2), date(2009, 6, 30), 600)
    late = _e(ep.CORRECTION_STRESS_KEY, date(2008, 3, 3), date(2008, 5, 1), 40)
    assert gs.reading_2008([corr, bear], has_2008=True) == "reporting artifact"
    assert gs.reading_2008([normal, late], has_2008=True) == "correction confirmed in 2008"
    assert gs.reading_2008([normal], has_2008=True) == "detector miss"
    assert gs.reading_2008([], has_2008=False) == "not in frame"


@pytest.fixture(scope="module")
def stage0_run(tmp_path_factory):
    spy, vix = frames93()
    work = tmp_path_factory.mktemp("s0")
    return work, gs.stage0(spy, vix, work)


def test_stage0_passes_on_clean_synthetic_data(stage0_run):
    work, out = stage0_run
    assert out["ok"] is True and out["problems"] == []
    assert out["first_label"] == "1993-12-13"
    assert out["g0_parity"]["mismatch_count"] == 0 and out["g0_parity"]["episodes"] >= 1
    assert out["lookahead"] == {det: [] for det in gd.GENERAL_DETECTORS}
    assert out["episodes_2008"]["reading"] == "not in frame"
    assert json.loads((work / "stage0.json").read_text(encoding="utf-8")) == out
    text = (work / "stage0.md").read_text(encoding="utf-8")
    for head in ("## Inputs", "## Coverage", "## G0 parity", "## Lookahead", "## Problems"):
        assert head in text


def test_stage0_coverage_rows_cover_spy_and_vix(stage0_run):
    _, out = stage0_run
    assert {r["series"] for r in out["coverage"]} == {"SPY", "^VIX"}
    assert all(r["missing"] == [] for r in out["coverage"])


def test_stage0_stops_on_a_vix_year_missing_three_sessions(tmp_path):
    spy, vix = frames93()
    out = gs.stage0(spy, vix.drop(vix.index[vix.index.year == 1994][:3]), tmp_path)
    assert out["ok"] is False
    assert "^VIX 1994: 3 sessions missing (max 2)" in out["problems"]


def test_stage0_stops_when_g0_differs_from_v244(tmp_path, monkeypatch):
    real = gd.g0_episodes
    monkeypatch.setattr(gs.gd, "g0_episodes", lambda keys: real(keys)[1:])
    out = gs.stage0(*frames93(), tmp_path)
    assert out["ok"] is False and out["g0_parity"]["mismatch_count"] >= 1
    assert any(p.startswith("G0 parity: ") for p in out["problems"])


def test_stage0_stops_on_a_lookahead_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(gs.la, "general_failures",
                        lambda det, spy, vix, cuts, **kw: ["leak at 1994-01-03"] if det == "G3" else [])
    out = gs.stage0(*frames93(), tmp_path)
    assert out["ok"] is False and "lookahead G3: leak at 1994-01-03" in out["problems"]


def test_stage0_stops_when_the_first_label_is_not_the_window_start(tmp_path):
    out = gs.stage0(*_frames(300, "1994-01-03"), tmp_path)
    assert any(p.startswith("first labelled session ") for p in out["problems"])


def test_main_stage0_pins_hashes_and_refuses_a_changed_cache(tmp_path, capsys):
    cache, work = _cache(tmp_path, 300, START93), tmp_path / "work"
    assert run(cache, work, "stage0") == 0
    assert (work / "hashes.json").exists()
    assert json.loads((work / "stage0.json").read_text(encoding="utf-8"))["inputs"]["SPY"]["sha256"]
    path = gs.frd.csv_path(cache, br.SPY)
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert run(cache, work, "stage0") == 2
    assert "refusing" in capsys.readouterr().err


def test_main_returns_2_when_stage0_is_not_ok(tmp_path, monkeypatch):
    monkeypatch.setattr(gs.la, "general_failures", lambda det, *a, **k: ["leak"])
    assert run(_cache(tmp_path, 300, START93), tmp_path / "work", "stage0") == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py`
Expected: FAIL at collection, `cannot import name 'trend_audit_general'`.

- [ ] **Step 3: Implement `scripts/research/trend_audit_general.py`**

Module docstring: the first line is `v270 Part 1: the general (daily SPY) trend audit, staged and checkpointed.`.
It is followed by the usage line `python scripts/research/trend_audit_general.py [--cache-dir DIR] [--work-dir DIR] {stage0,stage1,stage2,stage3,family}`
and one paragraph: it describes detectors, not a strategy; it reads the
hash-pinned `data/backtest_cache_regime/` cut at 2023-12-31; each stage
refuses to run until the previous stage's JSON is ok. Then the imports from
the shared conventions and the constants from Interfaces.

The functions not spelled out below follow the rules above. The non-obvious
parts:

```python
def require_ok(work_dir: Path, stage: int) -> dict:
    path = Path(work_dir) / f"stage{stage}.json"
    if not path.is_file():
        return _refuse(f"stage {stage} has not run: {path} is missing")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("ok") is not True:
        return _refuse(f"stage {stage} is not ok: " + "; ".join(payload.get("problems") or ["no reason recorded"]))
    return payload


def _refuse(reason: str):
    print(f"error: {reason}", file=sys.stderr)
    raise SystemExit(2)


def stage0(spy: pd.DataFrame, vix: pd.DataFrame, work_dir: Path) -> dict:
    work_dir = Path(work_dir)
    days = sessions_of(spy)
    coverage, cov_problems = _coverage(spy, vix)
    parity, v244 = _g0_parity(spy, vix, work_dir)
    lookahead = _lookahead(spy, vix)
    payload = {"first_label": days[0].date() if len(days) else None,
               "inputs": _inputs(spy, vix, work_dir), "coverage": coverage,
               "g0_parity": parity, "episodes_2008": _episodes_2008(v244, spy),
               "lookahead": lookahead}
    problems = [*_window_problems(days), *cov_problems, *_parity_problems(parity),
                *_problems_2008(payload["episodes_2008"]),
                *(f"lookahead {d}: {line}" for d, lines in lookahead.items() for line in lines)]
    payload = native({"ok": not problems, "problems": problems, **payload})
    write_outputs(work_dir, 0, payload, stage0_markdown(payload))
    return payload
```

`main` stays table-driven so the later tasks only add entries:

```python
_RUNNERS: dict = {"stage0": lambda spy, vix, args: stage0(spy, vix, args.work_dir)}
_OFFLINE: dict = {}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.stage in _OFFLINE:
        return exit_code(_OFFLINE[args.stage](args))
    problem = rbr.check_hashes(args.cache_dir, args.work_dir)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    spy, vix = load_inputs(args.cache_dir)
    return exit_code(_RUNNERS[args.stage](spy, vix, args))


def exit_code(payload: dict) -> int:
    return 0 if payload.get("ok") is True else 2


if __name__ == "__main__":
    sys.exit(main())
```

`build_parser` adds `--cache-dir` (`type=Path`, default `frd.CACHE_DIR`),
`--work-dir` (`type=Path`, default `WORK_DIR`) and
`add_subparsers(dest="stage", required=True)` with `stage0`.

Append to the table in `scripts/research/README.md`:

```markdown
| `trend_audit_general.py` (v270 Part 1: v239's regime engine G0 and challengers G1–G4 against a hindsight drawdown / 10% zigzag truth, 1993-12-13 → 2023-12-31; staged `stage0`..`stage3` + `family`; DESCRIPTION, moves no gate) | v270 | `data/backtest_cache_regime/` (`scripts/data/fetch_regime_data.py`) | `data/research/v270/general/stageN.{json,md}`, pasted into `docs/superpowers/results/2026-12-10-v270-trend-audit.md` |
```

Append `data/research/` to `.gitignore`, beside the other `data/` lines.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.
Run: `git check-ignore -q data/research/v270/general/stage0.json && echo ignored`
Expected: `ignored`.

- [ ] **Step 5: Commit**

```bash
git add scripts/research/trend_audit_general.py tests/trend_audit/test_trend_audit_general.py scripts/research/README.md .gitignore
git commit -m "feat(v270): general trend audit script with hash pin and Stage 0"
```

### Task V270-15: General script Stage 1: raw labels checkpointed per detector × year, truth, scores, gate, ATH sensitivity

**Model:** opus — the checkpoint must reassemble labels identical to an uncheckpointed run, and the gate wiring decides which challengers go on

**Files:**
- Modify: `scripts/research/trend_audit_general.py` (created by V270-14)
- Modify: `tests/trend_audit/test_trend_audit_general.py` (created by V270-14)

**Interfaces:**
- Consumes: `sessions_of`, `native`, `md_table`, `write_outputs`,
  `require_ok`, `_RUNNERS`, `build_parser` (V270-14); `gd.GENERAL_DETECTORS`,
  `gd.GATED_GENERAL`, `gd.HAS_UP`, `gd.raw_labels(detector, spy, vix, *, sessions)`,
  `gd.confirmed(detector, raw) -> pd.Series` (V270-6);
  `gt.drawdown_episodes(closes, *, anchor)`, `gt.scored_episodes(eps, start, end)`,
  `TruthEpisode.to_dict()` (V270-3); `zz.general_swings(closes) -> pd.DataFrame`
  (V270-4); `gm.score_general(detector, states, episodes, closes, swings, *, has_up, all_episodes) -> GeneralScore`,
  `GeneralScore.to_dict()`, `gm.stage1_general_gate(challenger, baseline) -> tuple[bool, list[str]]`
  (V270-10); `states.UNKNOWN`; `JsonlCheckpoint`.
- Produces (V270-16..V270-18 call them):
  - `RAW_CHECKPOINT = "raw_labels.jsonl"`.
  - `raw_labels_checkpointed(spy, vix, work_dir: Path) -> dict[str, pd.Series]` —
    one raw series per id in `gd.GENERAL_DETECTORS` (G0: episode keys), index =
    `sessions_of(spy)`, `dtype=object`, name = the id; checkpoint keys `"<det>:<year>"`.
  - `confirmed_states(spy, vix, work_dir: Path, names: Sequence[str]) -> dict[str, pd.Series]` —
    `gd.confirmed(det, raw[det])` for each name, raw from the checkpoint.
  - `gate_table(results: Mapping[str, object], *, baseline: str, reference: Sequence[str], gated: Sequence[str], judge) -> dict[str, dict]` —
    `{det: {"status": "baseline" | "reference" | "pass" | "fail", "reasons": [...]}}`;
    `judge(results[det], results[baseline]) -> (bool, reasons)` runs for `gated` only.
  - `passers_of(gate: Mapping[str, dict], gated: Sequence[str]) -> list[str]` — ids in `gated` order whose status is `"pass"`.
  - `flat_table(by_detector: Mapping[str, Mapping]) -> list[str]` — the Markdown renderer for every score/result dict (rule below).
  - `gate_lines(gate: Mapping[str, dict]) -> list[str]` — `md_table(["Detector", "Status", "Reasons"], ...)`, reasons joined with `; ` (empty → `-`).
  - `stage1(spy, vix, work_dir: Path) -> dict` — keys `ok`, `problems`, `truth`,
    `scores`, `ath_scores`, `gate`, `passers`, `unknown`; subcommand `stage1`.

**Rules:**

- *Units.* `years` = the sorted calendar years of `sessions_of(spy)`. The units
  are `[(det, year) for det in gd.GENERAL_DETECTORS for year in years]`. A unit not
  in `checkpoint.done()` runs `gd.raw_labels(det, spy, vix, sessions=<that year's sessions>)`
  and appends `{"d": [iso dates], "v": [values]}` under `f"{det}:{year}"`. Then
  it prints `raw {det}:{year} (<n>/<N>, <100*n//N>%)` with `flush=True`. Labels
  always come back through `checkpoint.rows()`, as in v244's `labelled`, so a
  fresh run and a resumed run return equal series. A row's detector comes from
  its key, because `rows()` drops keys: store the id in the row too, as
  `{"det": det, "d": ..., "v": ...}`.
- *Truth.* `closes = spy["Close"]`. For each anchor in `("rearm", "ath")`,
  `all = gt.drawdown_episodes(closes, anchor=anchor)` and
  `scored = gt.scored_episodes(all, ta.GENERAL_START, ta.END)`.
  `swings = zz.general_swings(closes).loc[sessions_of(spy)]`.
- *Scores.* `scores[det] = gm.score_general(det, states[det], scored_rearm, closes, swings, has_up=gd.HAS_UP[det], all_episodes=all_rearm)`.
  `ath_scores` is the same call with the ATH lists. It is descriptive and gates nothing.
- *Gate.* `gate_table(scores, baseline="G0", reference=("G2",), gated=gd.GATED_GENERAL, judge=gm.stage1_general_gate)`;
  `passers = passers_of(gate, gd.GATED_GENERAL)`.
- *Payload.* `truth = {"rearm": [e.to_dict() ...], "ath": [...], "scored_rearm": n, "scored_ath": n}`;
  `unknown[det] = int((states[det] == states.UNKNOWN).sum())`; `ok = True`,
  `problems = []` (Stage 1 never stops; an empty `passers` ends the chain at Stage 2).
- *`flat_table`.* Columns: `Detector`, then, in first-seen order across the
  detectors, every key whose value is a `str`/`int`/`float`/`bool`/`None`.
  Floats print with `f"{v:.4g}"`. After the table, one bullet per nested value:
  `- <det> <key>: <json.dumps(value, sort_keys=True)>`, then `""`.
- *`stage1.md`.* `## Truth episodes (re-arm)` as a table
  (Kind, Peak, Trough, End, Depth, Sessions; End `open` when None),
  `## Scores`, `## ATH sensitivity (descriptive)`, `## Gate`,
  `## UNKNOWN sessions`.

- [ ] **Step 1: Write the failing tests** — append to `tests/trend_audit/test_trend_audit_general.py`

```python
import dataclasses

from swingbot.core.backtesting.trend_audit import states


def _ok0(work):
    gs.write_outputs(work, 0, {"ok": True, "problems": []}, "")


def test_raw_labels_checkpointed_equal_a_plain_run_and_resume(tmp_path, monkeypatch, capsys):
    spy, vix = frames93()
    got = gs.raw_labels_checkpointed(spy, vix, tmp_path)
    days = gs.sessions_of(spy)
    assert list(got) == list(gd.GENERAL_DETECTORS)
    for det, series in got.items():
        want = gd.raw_labels(det, spy, vix, sessions=days)
        assert list(series.index) == list(days) and series.tolist() == want.tolist()
        assert series.name == det and series.dtype == object
    lines = (tmp_path / gs.RAW_CHECKPOINT).read_text(encoding="utf-8").splitlines()
    assert {json.loads(x)["key"] for x in lines} == {f"{d}:{y}" for d in gd.GENERAL_DETECTORS
                                                     for y in (1993, 1994)}
    assert "(10/10, 100%)" in capsys.readouterr().out
    monkeypatch.setattr(gs.gd, "raw_labels", lambda *a, **k: pytest.fail("recomputed a finished unit"))
    again = gs.raw_labels_checkpointed(spy, vix, tmp_path)
    assert all(again[d].tolist() == got[d].tolist() for d in got)


def test_gate_table_and_passers():
    judge = lambda c, b: (c > b, [] if c > b else [f"{c} <= {b}"])  # noqa: E731
    gate = gs.gate_table({"G0": 5, "G1": 7, "G2": 9, "G3": 4}, baseline="G0",
                         reference=("G2",), gated=("G1", "G3"), judge=judge)
    assert gate == {"G0": {"status": "baseline", "reasons": []},
                    "G2": {"status": "reference", "reasons": []},
                    "G1": {"status": "pass", "reasons": []},
                    "G3": {"status": "fail", "reasons": ["4 <= 5"]}}
    assert gs.passers_of(gate, ("G1", "G3")) == ["G1"]


def test_flat_table_puts_scalars_in_columns_and_nested_values_below():
    out = gs.flat_table({"G0": {"n": 3, "lag": 1.23456, "groups": {"a": 1}},
                         "G1": {"n": 2, "lag": None}})
    assert out == ["| Detector | n | lag |", "| --- | --- | --- |", "| G0 | 3 | 1.235 |",
                   "| G1 | 2 | n/a |", "", '- G0 groups: {"a": 1}', ""]


def test_stage1_refuses_without_an_ok_stage0(tmp_path):
    with pytest.raises(SystemExit) as exc:
        gs.stage1(*frames93(), tmp_path)
    assert exc.value.code == 2


@dataclasses.dataclass
class _Score:
    detector: str
    has_up: bool
    n_truth: int

    def to_dict(self):
        return dataclasses.asdict(self)


def test_stage1_wires_truth_scores_gate_and_ath(tmp_path, monkeypatch):
    calls = []

    def score(det, st, eps, closes, swings, *, has_up, all_episodes):
        calls.append((det, len(all_episodes), list(swings.index) == list(st.index)))
        return _Score(det, has_up, len(eps))

    monkeypatch.setattr(gs.gm, "score_general", score)
    monkeypatch.setattr(gs.gm, "stage1_general_gate",
                        lambda c, b: (c.detector == "G4", [] if c.detector == "G4" else ["lag"]))
    _ok0(tmp_path)
    out = gs.stage1(*frames93(), tmp_path)
    assert out["ok"] is True and out["passers"] == ["G4"]
    assert out["gate"]["G0"]["status"] == "baseline" and out["gate"]["G2"]["status"] == "reference"
    assert out["gate"]["G1"] == {"status": "fail", "reasons": ["lag"]}
    assert set(out["scores"]) == set(out["ath_scores"]) == set(gd.GENERAL_DETECTORS)
    assert out["scores"]["G0"]["has_up"] is False and out["scores"]["G1"]["has_up"] is True
    assert len(calls) == 10 and all(aligned for *_, aligned in calls)
    assert set(out["unknown"]) == set(gd.GENERAL_DETECTORS)
    assert {"rearm", "ath", "scored_rearm", "scored_ath"} <= set(out["truth"])
    assert json.loads((tmp_path / "stage1.json").read_text(encoding="utf-8")) == out
    text = (tmp_path / "stage1.md").read_text(encoding="utf-8")
    for head in ("## Truth episodes (re-arm)", "## Scores", "## ATH sensitivity (descriptive)",
                 "## Gate", "## UNKNOWN sessions"):
        assert head in text


def test_stage1_runs_on_the_real_metrics(tmp_path):
    _ok0(tmp_path)
    out = gs.stage1(*frames93(), tmp_path)
    assert set(out["scores"]) == set(gd.GENERAL_DETECTORS)
    assert set(out["passers"]) <= set(gd.GATED_GENERAL)
    assert all(out["gate"][d]["status"] in ("pass", "fail") for d in gd.GATED_GENERAL)


def test_main_stage1_refuses_until_stage0_ran(tmp_path):
    cache, work = _cache(tmp_path, 300, START93), tmp_path / "work"
    with pytest.raises(SystemExit) as exc:
        run(cache, work, "stage1")
    assert exc.value.code == 2
    assert run(cache, work, "stage0") == 0 and run(cache, work, "stage1") == 0
    assert (work / "stage1.json").exists()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py`
Expected: FAIL, `AttributeError: module 'scripts.research.trend_audit_general' has no attribute 'raw_labels_checkpointed'` (and siblings); the V270-14 tests still pass.

- [ ] **Step 3: Implement Stage 1 in `scripts/research/trend_audit_general.py`**

Add the imports `general_truth as gt`, `zigzag as zz`, `general_metrics as gm`,
`states` and the functions from Interfaces. The checkpoint loop:

```python
def raw_labels_checkpointed(spy, vix, work_dir: Path) -> dict[str, pd.Series]:
    days = sessions_of(spy)
    years = sorted({ts.year for ts in days})
    units = [(det, year) for det in gd.GENERAL_DETECTORS for year in years]
    checkpoint = JsonlCheckpoint(Path(work_dir) / RAW_CHECKPOINT)
    done = checkpoint.done()
    for n, (det, year) in enumerate(units, start=1):
        key = f"{det}:{year}"
        if key in done:
            continue
        raw = gd.raw_labels(det, spy, vix, sessions=days[days.year == year])
        checkpoint.append(key, {"det": det, "d": [ts.date().isoformat() for ts in raw.index],
                                "v": [str(v) for v in raw.tolist()]})
        print(f"raw {key} ({n}/{len(units)}, {100 * n // len(units)}%)", flush=True)
    return _assemble(checkpoint.rows(), days)
```

`_assemble(rows, days)` groups the rows by `"det"`, concatenates each into a
series indexed by `pd.DatetimeIndex(...)`, sorts it, and reindexes it onto
`days` so that index equality with `sessions_of(spy)` is exact (names
included). It returns the series in `gd.GENERAL_DETECTORS` order, each `dtype=object`
and named by its id.

`stage1` starts with `require_ok(work_dir, 0)`, then follows the Rules. Add
`"stage1": lambda spy, vix, args: stage1(spy, vix, args.work_dir)` to
`_RUNNERS`, plus `sub.add_parser("stage1")` in `build_parser`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add scripts/research/trend_audit_general.py tests/trend_audit/test_trend_audit_general.py
git commit -m "feat(v270): general Stage 1 with per-detector-year checkpoint and gate"
```

### Task V270-16: General script Stages 2–3 and the family q-value command

**Model:** opus — the stage chain, the pre-q Stage 3 gate and the family-wide q-values decide every verdict the results doc prints

**Files:**
- Modify: `scripts/research/trend_audit_general.py`
- Modify: `tests/trend_audit/test_trend_audit_general.py`

**Interfaces:**
- Consumes: `require_ok`, `write_outputs`, `native`, `md_table`, `flat_table`,
  `gate_lines`, `gate_table`, `passers_of`, `confirmed_states`, `exit_code`,
  `_RUNNERS`, `_OFFLINE`, `build_parser` (V270-14/15); `gd.HAS_UP` (V270-6);
  `fc.general_forward(closes)`, `fc.general_blocks(index)`,
  `fc.forecast(detector, states, baseline_states, fwd, blocks, *, has_up, baseline_has_up) -> ForecastResult`,
  `ForecastResult.to_dict()` (**must carry `"p"`**, the one-sided bootstrap p,
  `None` when not computable), `fc.stage2_gate(result) -> (bool, reasons)`
  (V270-12); `ts.load_trade_rows(path, *, end, time_field, r_field) -> (rows, drops)`,
  `ts.tag(rows, states, *, time_field, r_field) -> list[TaggedTrade]`,
  `ts.split(detector, trades, direction) -> SplitResult`, `SplitResult.to_dict()`
  (**must carry `"p"`**), `ts.stage3_gate(result, baseline, q) -> (bool, reasons)`,
  `ts.Q_MAX` (0.10), `fam.comparison_id(part, stage, detector)`,
  `fam.qvalues(comparisons) -> dict[str, float]` (V270-13); `frd.sha256_file`.
- Produces (V270-18 reuses the two payload builders):
  - `DIRECTIONS = ("bullish", "bearish")`; `GATED_DIRECTION = "bullish"`.
  - `comparisons(part: str, stage: int, results: Mapping[str, Mapping]) -> tuple[list[dict], list[str]]` —
    `([{"id": fam.comparison_id(part, stage, det), "p": p}, ...], [ids whose p is None])`.
  - `forecast_payload(part: str, states: Mapping[str, pd.Series], *, baseline: str, reference: Sequence[str], passers: Sequence[str], fwd: pd.Series, blocks: pd.Series, has_up: Mapping[str, bool]) -> dict` —
    keys `results`, `gate`, `passers`, `comparisons`, `untested`.
  - `split_payload(part: str, states: Mapping[str, pd.Series], *, baseline: str, reference: Sequence[str], passers: Sequence[str], rows: Sequence[dict], time_field: str, r_field: str) -> dict` —
    keys `results` (`{det: {direction: dict}}`), `gate`, `passers` (pre-q), `comparisons`, `untested`.
  - `stage2(spy, vix, work_dir: Path) -> dict`; `stage3(spy, vix, work_dir: Path, trades: Path | None) -> dict` (adds `status`, `trades`, `trades_sha256`, `rows`, `drops`);
    `family(general_dir: Path, intraday_dir: Path, out_dir: Path) -> dict` (`family.json`, `family.md`).
  - Subcommands `stage2`, `stage3 [--trades PATH]`, `family --intraday-dir DIR [--out-dir DIR]` (`family` is in `_OFFLINE`: no hash check, no data).

**Rules (spec § Stage 2, § Stage 3, Multiple comparisons; Handoff):**

- *Stage 2.* `s1 = require_ok(work_dir, 1)`. The names are `["G0", "G2", *s1["passers"]]`
  from `confirmed_states` (the checkpoint is complete, so nothing is recomputed).
  `fwd = fc.general_forward(spy["Close"])`, `blocks = fc.general_blocks(spy.index)`.
  `forecast_payload("general", st, baseline="G0", reference=("G2",), passers=s1["passers"], fwd=fwd, blocks=blocks, has_up=gd.HAS_UP)`.
  Each result is `fc.forecast(det, st[det], st[baseline], fwd, blocks, has_up=has_up[det], baseline_has_up=has_up[baseline])`.
  The gate runs `fc.stage2_gate(result)` on passers only. Comparisons cover the
  Stage-1 passers, `stage=2`. With no Stage-1 passer the payload still holds
  G0 and G2 and adds `notes: ["no Stage-1 passer: the general chain ends at Stage 1"]`.
  `ok = True`.
- *Stage 3.* `s2 = require_ok(work_dir, 2)`. With no Stage-2 passer it writes
  `{"ok": True, "problems": [], "status": "not run: no Stage-2 passer", "passers": [], "results": {}, "gate": {}, "comparisons": [], "untested": [], "trades": None, "trades_sha256": None}`
  and needs no `--trades` (Handoff: V270-21 then skips the backtest). With
  passers, a missing `trades` file refuses (`error: ...`, `SystemExit(2)`).
  Otherwise `rows, drops = ts.load_trade_rows(trades)` (defaults: `end=ta.END`,
  `signal_date`, `r_multiple`), then
  `split_payload("general", st, baseline="G0", reference=("G2",), passers=s2["passers"], rows=rows, time_field="signal_date", r_field="r_multiple")`,
  `status = "ran"`, `rows = len(rows)`, `drops` as returned, `trades = str(path)`,
  `trades_sha256 = frd.sha256_file(path)`.
- *`split_payload`.* `tagged[det] = ts.tag(rows, st[det], time_field=..., r_field=...)`,
  `results[det][direction] = ts.split(det, tagged[det], direction)` for every name
  and both `DIRECTIONS`. The gate for each passer is
  `ts.stage3_gate(results[det]["bullish"], results[baseline]["bullish"], 0.0)`.
  The q argument is `0.0` on purpose: q only exists once `family` pools both
  parts, so Stage 3 records the **pre-q** verdict, with every condition but q.
  `gate[det] = {"status": "pre-q pass" | "fail", "reasons": [...]}`; baseline
  and reference read `"baseline"`/`"reference"`. `passers` = pre-q passers.
  Comparisons use the bullish result dicts of the passers, `stage=3`. Shorts are
  reported, never gated.
- *Family.* `require_ok(general_dir, 2)`. For `part, folder` in
  `(("general", general_dir), ("intraday", intraday_dir))` and `stage` in
  `(2, 3)`, it reads `stage<N>.json` when present and ok. Otherwise it appends
  `"<part> stage<N>: <status or 'absent'>"` to `missing` (a blocked intraday
  Stage 3 lands here). `comparisons` = every found payload's list, in that
  order. `q = fam.qvalues(comparisons)` (`{}` when empty). `verdicts[part][det]`
  covers each det in a found Stage 3 `gate` whose status is `"pre-q pass"` or
  `"fail"`: `{"pre_q": status, "q": q.get(id), "final": "pass" | "fail", "reasons": [...]}`.
  `final` is `"pass"` only when pre-q passed and `q <= ts.Q_MAX`. A pre-q pass
  with a larger or missing q gets the reason `q <q:.3f> > 0.10` / `q missing`.
  `family.json` = `{"ok": True, "problems": [], "count": len(comparisons), "q_max": ts.Q_MAX, "comparisons": [{id, p, q}], "verdicts": ..., "missing": [...]}`;
  `family.md` has `## Comparisons (<count>)` (Id, p, q) and `## Stage 3 verdicts` (Part, Detector, Pre-q, q, Final, Reasons).
  Both files go to `out_dir` (default `general_dir`) through the same writer as
  `write_outputs`; factor `_write_text(path, text)` out of it.
- *Markdown.* `stage2.md`: `## Forecast` (`flat_table(results)`), `## Gate`,
  `## Comparisons`. `stage3.md`: a status line, `## Bullish` and
  `## Bearish (reported, not gated)` (each `flat_table` over that direction),
  `## Gate (before q)`, `## Comparisons`, and the drop counts.

- [ ] **Step 1: Write the failing tests** — append to `tests/trend_audit/test_trend_audit_general.py`

```python
from types import SimpleNamespace


def _result(det, p):
    return SimpleNamespace(det=det, to_dict=lambda: {"detector": det, "p": p})


def _ok1(work, passers):
    gs.write_outputs(work, 0, {"ok": True, "problems": []}, "")
    gs.write_outputs(work, 1, {"ok": True, "problems": [], "passers": passers}, "")


def test_comparisons_skip_a_missing_p():
    got, untested = gs.comparisons("general", 2, {"G1": {"p": 0.01}, "G3": {"p": None}})
    assert got == [{"id": "v270-general-s2-G1", "p": 0.01}] and untested == ["v270-general-s2-G3"]


def test_stage2_runs_baseline_reference_and_stage1_passers_only(tmp_path, monkeypatch):
    seen = []

    def forecast(det, st, base, fwd, blocks, *, has_up, baseline_has_up):
        seen.append((det, has_up, baseline_has_up))
        return _result(det, 0.02 if det == "G4" else 0.4)

    monkeypatch.setattr(gs.fc, "forecast", forecast)
    monkeypatch.setattr(gs.fc, "stage2_gate", lambda r: (r.det == "G4", [] if r.det == "G4" else ["ci"]))
    _ok1(tmp_path, ["G1", "G4"])
    out = gs.stage2(*frames93(), tmp_path)
    assert [d for d, *_ in seen] == ["G0", "G2", "G1", "G4"]
    assert seen[0] == ("G0", False, False) and seen[2] == ("G1", True, False)
    assert out["passers"] == ["G4"] and out["gate"]["G1"] == {"status": "fail", "reasons": ["ci"]}
    assert out["comparisons"] == [{"id": "v270-general-s2-G1", "p": 0.4},
                                  {"id": "v270-general-s2-G4", "p": 0.02}]
    assert json.loads((tmp_path / "stage2.json").read_text(encoding="utf-8")) == out


def test_stage2_without_stage1_passers_keeps_the_baseline_rows(tmp_path):
    _ok1(tmp_path, [])
    out = gs.stage2(*frames93(), tmp_path)
    assert set(out["results"]) == {"G0", "G2"} and out["passers"] == []
    assert out["comparisons"] == [] and out["notes"]


def _ok2(work, passers):
    _ok1(work, passers)
    gs.write_outputs(work, 2, {"ok": True, "problems": [], "passers": passers, "comparisons": []}, "")


def test_stage3_without_stage2_passers_is_not_run_and_needs_no_trades(tmp_path):
    _ok2(tmp_path, [])
    out = gs.stage3(*frames93(), tmp_path, None)
    assert out["ok"] is True and out["status"] == "not run: no Stage-2 passer"
    assert out["trades_sha256"] is None and (tmp_path / "stage3.json").exists()


def test_stage3_refuses_a_missing_trade_file(tmp_path):
    _ok2(tmp_path, ["G4"])
    with pytest.raises(SystemExit) as exc:
        gs.stage3(*frames93(), tmp_path, tmp_path / "absent.jsonl")
    assert exc.value.code == 2


def test_stage3_tags_splits_and_records_a_pre_q_gate(tmp_path, monkeypatch):
    trades = tmp_path / "trades.jsonl"
    trades.write_text('{"signal_date": "1994-02-01"}\n', encoding="utf-8", newline="\n")
    monkeypatch.setattr(gs.ts, "load_trade_rows", lambda path, **k: ([{"row": 1}], {"r_null": 2}))
    monkeypatch.setattr(gs.ts, "tag", lambda rows, st, *, time_field, r_field: [(st.name, time_field)])
    monkeypatch.setattr(gs.ts, "split",
                        lambda det, tagged, direction: _result(f"{det}/{direction}", 0.01))
    qs = []
    monkeypatch.setattr(gs.ts, "stage3_gate",
                        lambda r, b, q: (qs.append(q) or r.det == "G4/bullish", ["n"]))
    _ok2(tmp_path, ["G4"])
    out = gs.stage3(*frames93(), tmp_path, trades)
    assert out["status"] == "ran" and out["rows"] == 1 and out["drops"] == {"r_null": 2}
    assert out["trades_sha256"] == gs.frd.sha256_file(trades) and qs == [0.0]
    assert set(out["results"]) == {"G0", "G2", "G4"}
    assert set(out["results"]["G4"]) == set(gs.DIRECTIONS)
    assert out["gate"]["G4"]["status"] == "pre-q pass" and out["passers"] == ["G4"]
    assert out["comparisons"] == [{"id": "v270-general-s3-G4", "p": 0.01}]


def _stage(folder, n, payload):
    gs.write_outputs(folder, n, {"ok": True, "problems": [], **payload}, "")


def test_family_pools_both_parts_and_gates_stage3_on_q(tmp_path):
    gen, intra = tmp_path / "g", tmp_path / "i"
    _stage(gen, 2, {"comparisons": [{"id": "v270-general-s2-G4", "p": 0.5}]})
    _stage(gen, 3, {"comparisons": [{"id": "v270-general-s3-G4", "p": 0.001},
                                    {"id": "v270-general-s3-G1", "p": 0.4}],
                    "gate": {"G0": {"status": "baseline", "reasons": []},
                             "G4": {"status": "pre-q pass", "reasons": []},
                             "G1": {"status": "pre-q pass", "reasons": []}}})
    _stage(intra, 2, {"comparisons": [{"id": "v270-intraday-s2-D2", "p": 0.3}]})
    gs.write_outputs(intra, 3, {"ok": False, "status": "blocked", "problems": []}, "")
    out = gs.family(gen, intra, tmp_path / "out")
    assert out["count"] == 4 and out["q_max"] == 0.10
    assert out["missing"] == ["intraday stage3: blocked"]
    assert out["verdicts"]["general"]["G4"]["final"] == "pass"
    g1 = out["verdicts"]["general"]["G1"]
    assert g1["final"] == "fail" and g1["reasons"][-1].startswith("q ")
    assert "G0" not in out["verdicts"]["general"]
    assert (tmp_path / "out" / "family.json").exists() and (tmp_path / "out" / "family.md").exists()


def test_family_refuses_without_general_stage2(tmp_path):
    with pytest.raises(SystemExit):
        gs.family(tmp_path / "g", tmp_path / "i", tmp_path / "o")


def test_main_family_needs_no_cache(tmp_path):
    gen = tmp_path / "g"
    _stage(gen, 2, {"comparisons": []})
    assert gs.main(["--cache-dir", str(tmp_path / "nocache"), "--work-dir", str(gen),
                    "family", "--intraday-dir", str(tmp_path / "i")]) == 0
    assert json.loads((gen / "family.json").read_text(encoding="utf-8"))["count"] == 0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py`
Expected: FAIL, `AttributeError: ... no attribute 'comparisons'` (and the other new names); the V270-14/15 tests still pass.

- [ ] **Step 3: Implement in `scripts/research/trend_audit_general.py`**

Add the imports `forecast as fc`, `trade_split as ts`, `family as fam` and the
functions from Interfaces, following the Rules. The family verdict is the only
rule with a branch the tests do not fully spell out:

```python
def _final(gate: Mapping[str, dict], part: str, q: Mapping[str, float]) -> dict[str, dict]:
    out = {}
    for det, row in gate.items():
        if row["status"] not in ("pre-q pass", "fail"):
            continue
        cid = fam.comparison_id(part, 3, det)
        qv = q.get(cid)
        reasons = list(row["reasons"])
        passed = row["status"] == "pre-q pass" and qv is not None and qv <= ts.Q_MAX
        if row["status"] == "pre-q pass" and not passed:
            reasons.append("q missing" if qv is None else f"q {qv:.3f} > {ts.Q_MAX:.2f}")
        out[det] = {"pre_q": row["status"], "q": qv, "final": "pass" if passed else "fail",
                    "reasons": reasons}
    return out
```

Wiring: `_RUNNERS["stage2"] = lambda spy, vix, a: stage2(spy, vix, a.work_dir)`;
`_RUNNERS["stage3"] = lambda spy, vix, a: stage3(spy, vix, a.work_dir, a.trades)`;
`_OFFLINE["family"] = lambda a: family(a.work_dir, a.intraday_dir, a.out_dir or a.work_dir)`.
In `build_parser`: `stage2`; `stage3` with `--trades` (`type=Path`, default
None); `family` with `--intraday-dir` (`type=Path`, required) and `--out-dir`
(`type=Path`, default None). Extend the module docstring's usage line with
`stage3 [--trades PATH]` and `family --intraday-dir DIR [--out-dir DIR]`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add scripts/research/trend_audit_general.py tests/trend_audit/test_trend_audit_general.py
git commit -m "feat(v270): general Stages 2-3 and the family q-value command"
```

### Task V270-17: Intraday script: inputs, hash pin, Stage 0, states checkpointed per detector × month, Stage 1

**Model:** opus — the per-month slices must reproduce whole-frame states exactly (D0 reads ten sessions back), and Stage 0 is the intraday stop rule

**Files:**
- Create: `scripts/research/trend_audit_intraday.py`
- Create: `tests/trend_audit/test_trend_audit_intraday.py`
- Modify: `scripts/research/README.md` (one table row, below V270-14's)

**Interfaces:**
- Consumes: `gs.load_inputs`, `gs.require_ok`, `gs.write_outputs`, `gs.native`,
  `gs.md_table`, `gs.flat_table`, `gs.gate_lines`, `gs.gate_table`,
  `gs.passers_of`, `gs.MAX_LINES` (V270-14/15); `ta.END`, `ta.INTRADAY_START`;
  `tas.spy_sessions`, `tas.bar_counts`, `tas.audit_sessions`, `tas.session_bars`,
  `tas.coverage(..., expected_bars=(tas.FULL_BARS, tas.HALF_BARS))`,
  `tas.coverage_stops`, `tas.half_day_mismatches`, `tas.AuditSession` (V270-2);
  `itr.prior_closes`, `itr.truth_frame`, `itr.session_table` (V270-5);
  `idet.d0_parity(bars_rth, bars, sessions, sample) -> list[str]`,
  `idet.INTRADAY_DETECTORS`, `idet.GATED_INTRADAY`,
  `idet.intraday_states(detector, bars, sessions) -> pd.Series` (V270-7/8);
  `la.CONTEXT_SESSIONS`, `la.intraday_cuts(sessions, n)`,
  `la.intraday_failures(detector, bars, sessions, cuts) -> list[str]` (V270-9);
  `im.score_intraday(detector, states, truth, table) -> IntradayScore`,
  `IntradayScore.to_dict()`, `im.stage1_intraday_gate(challenger, baseline)` (V270-11);
  `hs.load(ticker, timeframe, session, *, store)`, `hs.file_path(ticker, timeframe, *, store)`;
  `rbr.check_hashes`; `frd.CACHE_DIR`, `frd.sha256_file`; `JsonlCheckpoint`.
- Produces (V270-18 extends them):
  - `WORK_DIR = ROOT / "data" / "research" / "v270" / "intraday"`,
    `PARITY_START = date(2019, 11, 18)`, `PARITY_SESSIONS = 20`, `CUTS = 12`,
    `LAST_BAR = datetime.combine(ta.END, time(15, 45))`,
    `STORE_HASHES = "store_hashes.json"`, `STATES_CHECKPOINT = "states.jsonl"`.
  - `expected_days(spy_daily: pd.DataFrame) -> list[date]` = `tas.spy_sessions(spy_daily, ta.INTRADAY_START, ta.END)`.
  - `load_inputs(store: str | None = None, cache_dir: Path = frd.CACHE_DIR) -> tuple[pd.DataFrame, pd.DataFrame, list[AuditSession]]` —
    `bars_rth = hs.load("SPY", "15min", "rth", store=store).loc[:pd.Timestamp(LAST_BAR)]`
    (a `None` load raises `FileNotFoundError` naming `hs.file_path`); sessions =
    `tas.audit_sessions(expected_days(gs.load_inputs(cache_dir)[0]), tas.bar_counts(bars_rth))`;
    bars = `tas.session_bars(bars_rth, sessions)`.
  - `check_store(path: Path, work_dir: Path) -> str | None` — the 15-minute file's
    pin: missing file → reason; first run writes `{"SPY_15min": sha}` to
    `work_dir / STORE_HASHES`; a later different sha → reason containing `refusing`.
  - `stage0(bars_rth, bars, sessions, work_dir, *, expected_days: Sequence[date]) -> dict` —
    keys `ok`, `problems`, `inputs`, `coverage`, `extra_days`, `half_day`,
    `d0_parity`, `lookahead`. **Adds the keyword `expected_days` to the ledger
    signature**: coverage needs the SPY sessions that hold no bars, and
    `sessions` omits them.
  - `months(sessions) -> list[str]` (`"YYYY-MM"`, sorted, unique).
  - `states_checkpointed(bars, sessions, work_dir) -> dict[str, pd.Series]` (key `"<det>:<YYYY-MM>"`).
  - `stage1(bars, sessions, work_dir) -> dict` — keys `ok`, `problems`, `scores`, `gate`, `passers`, `unknown`, `sessions`, `bars`.
  - `build_parser()` (globals `--store`, `--cache-dir`, `--work-dir`; subcommands `stage0`, `stage1`),
    `main(argv=None) -> int`, `exit_code(payload) -> int` (`0` ok, `3` when `status == "blocked"`, else `2`), `_RUNNERS`.

**Rules (spec § Stage 0, § Part 2, Data and windows; Corrections):**

- *Stage 0.* `counts = tas.bar_counts(bars_rth)`.
  `coverage = [r.to_dict() for r in tas.coverage(expected_days, counts, expected_bars=(tas.FULL_BARS, tas.HALF_BARS))]`.
  Each `tas.coverage_stops` line becomes the problem `coverage <line>`. Short
  sessions are listed in the rows and do not stop the run.
  `extra_days` = store days ≥ `ta.INTRADAY_START` absent from `expected_days`
  (descriptive). `half_day = tas.half_day_mismatches(sessions)`, and each line
  becomes the problem `half day <line>`.
  *D0 parity:* `sample = [s for s in sessions if s.day >= PARITY_START][:PARITY_SESSIONS]`.
  Fewer than `PARITY_SESSIONS` is the problem `D0 parity: only <n> sessions from 2019-11-18`.
  Otherwise `mismatches = idet.d0_parity(bars_rth, bars, sessions, sample)`;
  `d0_parity = {"sample": [iso days], "mismatch_count": n, "mismatches": first gs.MAX_LINES}`.
  Any mismatch is the problem `D0 parity: <n> mismatches (first: <line>)`.
  *Perturbation:* `cuts = la.intraday_cuts(sessions, CUTS)`,
  `lookahead = {det: la.intraday_failures(det, bars, sessions, cuts) for det in idet.INTRADAY_DETECTORS}`.
  Each line becomes the problem `lookahead <det>: <line>`.
  *Inputs:* `{"SPY_15min": {"sha256": <store_hashes.json or None>, "first": str(bars_rth.index[0]), "last": str(bars_rth.index[-1]), "bars": n}, "SPY": {"sha256": <hashes.json or None>}, "sessions": len(sessions), "first_session": iso, "last_session": iso}`.
  `stage0.md` holds `## Inputs`, `## Coverage` (Year, Expected, Present, Missing, Short), `## Half days`,
  `## D0 parity`, `## Lookahead` and `## Problems`.
- *States checkpoint.* The units are `[(det, m) for det in idet.INTRADAY_DETECTORS for m in months(sessions)]`.
  For one unit, `k0`/`k1` are the positions of the month's first and last
  sessions. The context is `sessions[max(0, k0 - la.CONTEXT_SESSIONS): k1 + 1]`,
  and the slice is `bars[bars["session"].isin({s.day for s in context})]`.
  `idet.intraday_states(det, slice, context)` then keeps only the month's bars.
  `CONTEXT_SESSIONS` (11) covers D0's 10-session window, which the lookahead
  harness also relies on. D1–D3 reset each session. The row is
  `{"det": det, "t": [iso], "s": [state]}`. The progress line is
  `states {det}:{month} (<n>/<N>, <pct>%)`. Reassembly follows
  `gs.raw_labels_checkpointed`: group by `"det"`, sort, reindex onto `bars.index`,
  `dtype=object`, name = the id.
- *Stage 1.* `gs.require_ok(work_dir, 0)`; `st = states_checkpointed(...)`;
  `prior = itr.prior_closes(bars)`; `truth = itr.truth_frame(bars, prior)`;
  `table = itr.session_table(bars, prior)`;
  `scores[det] = im.score_intraday(det, st[det], truth, table)`;
  `gate = gs.gate_table(scores, baseline="D0", reference=(), gated=idet.GATED_INTRADAY, judge=im.stage1_intraday_gate)`;
  `unknown[det] = round(float((st[det] == states.UNKNOWN).mean()), 4)`.
  `stage1.md` holds `## Scores`, `## Gate` and `## UNKNOWN share`.
- *main.* `rbr.check_hashes(cache_dir, work_dir) or check_store(hs.file_path("SPY", "15min", store=args.store), work_dir)`.
  A reason prints `error: ...` and returns 2. Then `load_inputs(args.store, args.cache_dir)`,
  then `_RUNNERS[args.stage](bars_rth, bars, sessions, args)`. The `stage0`
  runner passes `expected_days=expected_days(gs.load_inputs(args.cache_dir)[0])`.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_trend_audit_intraday.py`

```python
"""v270 V270-17/18: the intraday trend audit script on synthetic 15-minute bars."""
from __future__ import annotations

import dataclasses
import json
from datetime import date, datetime, time

import pandas as pd
import pytest

from scripts.research import trend_audit_general as gs
from scripts.research import trend_audit_intraday as isx
from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import sessions as tas
from tests.market.test_intraday_trend_bars import EARLY, TODAY, day_bars, history
from tests.regime.test_regime_base_rates import _cache
from tests.trend_audit.test_intraday_d0 import GAP_DAY, intraday_fixture, wave


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(isx, "PARITY_SESSIONS", 3)
    monkeypatch.setattr(isx, "CUTS", 2)
    return intraday_fixture()


def test_constants():
    assert isx.WORK_DIR == gs.ROOT / "data" / "research" / "v270" / "intraday"
    assert (isx.PARITY_START, isx.PARITY_SESSIONS, isx.CUTS) == (date(2019, 11, 18), 20, 12)
    assert isx.LAST_BAR == datetime(2023, 12, 31, 15, 45)


def test_load_inputs_cuts_at_end_and_takes_sessions_from_spy_daily(tmp_path, monkeypatch):
    days = [date(2023, 12, 27), date(2023, 12, 28), date(2023, 12, 29), date(2024, 1, 2)]
    raw = pd.concat([day_bars(d, [100.0 + i for i in range(26)]) for d in days])
    monkeypatch.setattr(isx.hs, "load", lambda t, tf, s, *, store=None: raw)
    bars_rth, bars, sessions = isx.load_inputs(None, _cache(tmp_path, 300, "2023-01-02"))
    assert bars_rth.index[-1] == pd.Timestamp("2023-12-29 15:45")
    assert [s.day for s in sessions] == days[:3] and all(s.bars == 26 for s in sessions)
    assert set(bars["session"]) == set(days[:3])


def test_load_inputs_without_a_store_file_names_it(tmp_path, monkeypatch):
    monkeypatch.setattr(isx.hs, "load", lambda *a, **k: None)
    with pytest.raises(FileNotFoundError, match="SPY"):
        isx.load_inputs(None, _cache(tmp_path, 300, "2023-01-02"))


def test_check_store_records_then_enforces(tmp_path):
    store = tmp_path / "SPY.csv"
    assert "missing" in isx.check_store(store, tmp_path / "w")
    store.write_text("a\n", encoding="utf-8")
    assert isx.check_store(store, tmp_path / "w") is None
    assert isx.check_store(store, tmp_path / "w") is None
    store.write_text("b\n", encoding="utf-8")
    assert "refusing" in isx.check_store(store, tmp_path / "w")


def test_stage0_passes_on_the_fixture_and_lists_short_sessions(tmp_path, small):
    raw, sessions, bars = small
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert out["ok"] is True, out["problems"]
    short = {d for row in out["coverage"] for d, _ in row["short"]}
    assert {TODAY.isoformat(), GAP_DAY.isoformat()} <= short
    assert out["half_day"] == [] and out["d0_parity"]["mismatch_count"] == 0
    assert len(out["d0_parity"]["sample"]) == 3
    assert out["lookahead"] == {det: [] for det in idet.INTRADAY_DETECTORS}
    assert json.loads((tmp_path / "stage0.json").read_text(encoding="utf-8")) == out


def test_stage0_stops_on_three_missing_sessions_in_a_year(tmp_path, small):
    raw, sessions, bars = small
    holes = [date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 5)]
    out = isx.stage0(raw, bars, sessions, tmp_path,
                     expected_days=sorted([s.day for s in sessions] + holes))
    assert "coverage 2026: 3 sessions missing (max 2)" in out["problems"]


def test_stage0_stops_on_a_half_day_count_mismatch(tmp_path, small):
    raw, _, _ = small
    raw = raw.drop(pd.Timestamp(datetime.combine(EARLY, time(9, 30))))
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    out = isx.stage0(raw, tas.session_bars(raw, sessions), sessions, tmp_path,
                     expected_days=[s.day for s in sessions])
    assert any(p.startswith(f"half day {EARLY.isoformat()}") for p in out["problems"])


def test_stage0_stops_on_parity_or_a_short_sample(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    monkeypatch.setattr(isx.idet, "d0_parity", lambda *a: ["2026-11-25 10:00: d0 UP != classify NEUTRAL"])
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert any(p.startswith("D0 parity: 1 mismatches") for p in out["problems"])
    monkeypatch.setattr(isx, "PARITY_SESSIONS", 99)
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert any(p.startswith("D0 parity: only ") for p in out["problems"])


def _two_months():
    raw = history(30, date(2026, 11, 24), wave)
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return raw, sessions, tas.session_bars(raw, sessions)


def test_states_checkpointed_equal_whole_frame_states_and_resume(tmp_path, monkeypatch, capsys):
    _, sessions, bars = _two_months()
    assert isx.months(sessions) == ["2026-10", "2026-11"]
    got = isx.states_checkpointed(bars, sessions, tmp_path)
    for det in idet.INTRADAY_DETECTORS:
        want = idet.intraday_states(det, bars, sessions)
        assert got[det].index.equals(bars.index) and got[det].tolist() == want.tolist()
    assert "(8/8, 100%)" in capsys.readouterr().out
    monkeypatch.setattr(isx.idet, "intraday_states", lambda *a: pytest.fail("recomputed a unit"))
    again = isx.states_checkpointed(bars, sessions, tmp_path)
    assert all(again[d].tolist() == got[d].tolist() for d in got)


@dataclasses.dataclass
class _Score:
    detector: str

    def to_dict(self):
        return {"detector": self.detector}


def test_stage1_wires_scores_and_gate(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    monkeypatch.setattr(isx.im, "score_intraday", lambda det, st, truth, table: _Score(det))
    monkeypatch.setattr(isx.im, "stage1_intraday_gate",
                        lambda c, b: (c.detector == "D2", [] if c.detector == "D2" else ["lag"]))
    gs.write_outputs(tmp_path, 0, {"ok": True, "problems": []}, "")
    out = isx.stage1(bars, sessions, tmp_path)
    assert out["passers"] == ["D2"] and out["gate"]["D0"]["status"] == "baseline"
    assert set(out["unknown"]) == set(idet.INTRADAY_DETECTORS)
    assert (tmp_path / "stage1.md").exists()


def test_stage1_refuses_without_stage0(tmp_path, small):
    _, sessions, bars = small
    with pytest.raises(SystemExit):
        isx.stage1(bars, sessions, tmp_path)


def test_main_pins_both_inputs_and_runs_stage0(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    store = tmp_path / "SPY.csv"
    store.write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(isx.hs, "file_path", lambda *a, **k: store)
    monkeypatch.setattr(isx, "load_inputs", lambda s, c: (raw, bars, sessions))
    monkeypatch.setattr(isx, "expected_days", lambda daily: [s.day for s in sessions])
    cache, work = _cache(tmp_path, 300, "2023-01-02"), tmp_path / "w"
    args = ["--cache-dir", str(cache), "--work-dir", str(work), "stage0"]
    assert isx.main(args) == 0
    assert (work / "hashes.json").exists() and (work / isx.STORE_HASHES).exists()
    store.write_text("y\n", encoding="utf-8")
    assert isx.main(args) == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_intraday.py`
Expected: FAIL at collection, `cannot import name 'trend_audit_intraday'`.

- [ ] **Step 3: Implement `scripts/research/trend_audit_intraday.py`**

Module docstring: the first line is `v270 Part 2: the intraday (15-minute SPY) trend audit, staged and checkpointed.`.
It is followed by the usage line `python scripts/research/trend_audit_intraday.py [--store NAME] [--cache-dir DIR] [--work-dir DIR] {stage0,stage1,stage2,stage3}`
and the input rule: SPY 15-minute RTH bars through `history_store.load`, never
`read_csv`, cut at 2023-12-31 15:45, sessions from SPY's daily bars. Imports
follow the shared conventions plus `from scripts.research import trend_audit_general as gs`
and `from swingbot.core.marketdata import history_store as hs`. The functions
follow the Rules. `check_store` mirrors `rbr.check_hashes`'s first-run record,
written with `encoding="utf-8", newline="\n"`.

Append to the table in `scripts/research/README.md`:

```markdown
| `trend_audit_intraday.py` (v270 Part 2: v259's intraday reader D0 and challengers D1–D3 against a seeded 0.4% session zigzag, 2016-01-04 → 2023-12-31; staged `stage0`..`stage3`, Stage 3 blocked until v259 Plan B's replay rows exist; DESCRIPTION, moves no gate) | v270 | `data/market_data/15min/SPY.csv` via `history_store.load(..., "rth")` + `data/backtest_cache_regime/SPY.csv` (sessions) | `data/research/v270/intraday/stageN.{json,md}`, pasted into `docs/superpowers/results/2026-12-10-v270-trend-audit.md` |
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_intraday.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add scripts/research/trend_audit_intraday.py tests/trend_audit/test_trend_audit_intraday.py scripts/research/README.md
git commit -m "feat(v270): intraday trend audit script with Stage 0, monthly checkpoint and Stage 1"
```

### Task V270-18: Intraday script Stage 2 and conditional Stage 3 (explicit stop without Plan B rows)

**Model:** opus — the blocked-versus-not-run order decides whether Part 2 closes at Stage 2 honestly, and fill-bar tagging must never read the fill bar

**Files:**
- Modify: `scripts/research/trend_audit_intraday.py` (created by V270-17)
- Modify: `tests/trend_audit/test_trend_audit_intraday.py` (created by V270-17)

**Interfaces:**
- Consumes: `gs.require_ok`, `gs.write_outputs`, `gs.native`, `gs.flat_table`,
  `gs.gate_lines`, `gs.md_table`, `gs.forecast_payload`, `gs.split_payload`,
  `gs.DIRECTIONS` (V270-14..16); `states_checkpointed`, `exit_code`,
  `_RUNNERS`, `build_parser` (V270-17); `idet.INTRADAY_DETECTORS`;
  `fc.intraday_forward(bars)`, `fc.intraday_blocks(bars)` (V270-12);
  `ts.load_trade_rows(path, *, end, time_field, r_field)` (V270-13); `frd.sha256_file`.
- Produces (Part 5's V270-22/V270-23 run them):
  - `HAS_UP = {det: True for det in idet.INTRADAY_DETECTORS}`; `FILL_FIELD = "issued_at"`;
    `R_FIELD = "r_net"`; `PLAN_B = "docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md"`.
  - `stage2(bars, sessions, work_dir) -> dict` — the general shape: `ok`,
    `problems`, `notes`, `results`, `gate`, `passers`, `comparisons`, `untested`.
  - `stage3(bars, sessions, work_dir, trades: Path | None) -> dict` — `status` is
    `"not run: no Stage-2 passer"` (ok, exit 0), `"blocked"` (not ok, exit 3)
    or `"ran"` (ok, exit 0).
  - Subcommands `stage2` and `stage3 [--trades PATH]`.

**Rules (spec § Stage 2, § Stage 3 intraday; Handoff):**

- *Stage 2.* `s1 = gs.require_ok(work_dir, 1)`; `st = states_checkpointed(bars, sessions, work_dir)` (every unit is done);
  `gs.forecast_payload("intraday", st, baseline="D0", reference=(), passers=s1["passers"], fwd=fc.intraday_forward(bars), blocks=fc.intraday_blocks(bars), has_up=HAS_UP)`.
  Without a Stage-1 passer it keeps the D0 row and adds the note
  `no Stage-1 passer: the intraday chain ends at Stage 1`.
- *Stage 3, in this order.* (1) `s2 = gs.require_ok(work_dir, 2)`. (2) No
  Stage-2 passer: the same `"not run: no Stage-2 passer"` payload as the
  general side; nothing is blocked, because nothing needs Plan B's rows.
  (3) `trades` is None or not a file: the payload
  `{"ok": False, "problems": [], "status": "blocked", "reason": "v259 Plan B replay rows are absent (<'no --trades given' | path>): Part 2 stops at Stage 2 (<PLAN_B>)", "passers": [], "results": {}, "gate": {}, "comparisons": [], "untested": [], "trades": <str or None>, "trades_sha256": None}`,
  written to `stage3.json`/`stage3.md`, and `main` returns `3`. (4) Otherwise
  `rows, drops = ts.load_trade_rows(trades, time_field=FILL_FIELD, r_field=R_FIELD)`
  (default `end=ta.END`: only fills on or before 2023-12-31), then
  `gs.split_payload("intraday", st, baseline="D0", reference=(), passers=s2["passers"], rows=rows, time_field=FILL_FIELD, r_field=R_FIELD)`,
  `status = "ran"`, `rows`, `drops`, `trades`, `trades_sha256` as on the general side.
  The fill-bar state reads only bars that closed before the fill bar opened,
  because the states series is indexed by bar start and excludes that bar
  (V270-7/8). `ts.tag` looks the fill time up in it.
- *Markdown.* `stage2.md` uses the general layout. A blocked `stage3.md` is the
  line `**Status:** blocked` and the reason. A run `stage3.md` uses the
  general layout.

- [ ] **Step 1: Write the failing tests** — append to `tests/trend_audit/test_trend_audit_intraday.py`

```python
from types import SimpleNamespace


def _result(det, p):
    return SimpleNamespace(det=det, to_dict=lambda: {"detector": det, "p": p})


def _ok(work, upto, passers):
    for n in range(upto + 1):
        gs.write_outputs(work, n, {"ok": True, "problems": [], "passers": passers,
                                   "comparisons": []}, "")


def test_constants_stage3():
    assert (isx.FILL_FIELD, isx.R_FIELD) == ("issued_at", "r_net")
    assert isx.HAS_UP == {d: True for d in idet.INTRADAY_DETECTORS}
    assert isx.PLAN_B.endswith("2026-11-30-v259-intraday-replay-shot_0-index.md")


def test_stage2_runs_d0_and_stage1_passers(tmp_path, small, monkeypatch):
    _, sessions, bars = small
    seen = []

    def forecast(det, st, base, fwd, blocks, *, has_up, baseline_has_up):
        seen.append((det, has_up, baseline_has_up))
        return _result(det, 0.03)

    monkeypatch.setattr(gs.fc, "forecast", forecast)
    monkeypatch.setattr(gs.fc, "stage2_gate", lambda r: (True, []))
    _ok(tmp_path, 1, ["D2"])
    out = isx.stage2(bars, sessions, tmp_path)
    assert seen == [("D0", True, True), ("D2", True, True)]
    assert out["passers"] == ["D2"]
    assert out["comparisons"] == [{"id": "v270-intraday-s2-D2", "p": 0.03}]
    assert json.loads((tmp_path / "stage2.json").read_text(encoding="utf-8")) == out


def test_stage2_without_passers_keeps_d0_and_says_so(tmp_path, small):
    _, sessions, bars = small
    _ok(tmp_path, 1, [])
    out = isx.stage2(bars, sessions, tmp_path)
    assert set(out["results"]) == {"D0"} and out["passers"] == [] and out["notes"]


def test_stage3_without_stage2_passers_is_not_run(tmp_path, small):
    _, sessions, bars = small
    _ok(tmp_path, 2, [])
    out = isx.stage3(bars, sessions, tmp_path, None)
    assert out["ok"] is True and out["status"] == "not run: no Stage-2 passer"
    assert isx.exit_code(out) == 0


@pytest.mark.parametrize("given", [None, "absent.jsonl"])
def test_stage3_is_blocked_without_plan_b_rows(tmp_path, small, given):
    _, sessions, bars = small
    _ok(tmp_path, 2, ["D2"])
    out = isx.stage3(bars, sessions, tmp_path, None if given is None else tmp_path / given)
    assert out["ok"] is False and out["status"] == "blocked"
    assert "Plan B" in out["reason"] and isx.PLAN_B in out["reason"]
    assert out["comparisons"] == [] and isx.exit_code(out) == 3
    assert json.loads((tmp_path / "stage3.json").read_text(encoding="utf-8"))["status"] == "blocked"
    assert "**Status:** blocked" in (tmp_path / "stage3.md").read_text(encoding="utf-8")


def test_stage3_tags_fills_with_the_plan_b_fields(tmp_path, small, monkeypatch):
    _, sessions, bars = small
    trades = tmp_path / "plan_b.jsonl"
    trades.write_text('{"issued_at": "2026-11-25T10:15", "r_net": 0.4}\n',
                      encoding="utf-8", newline="\n")
    fields = []
    monkeypatch.setattr(gs.ts, "load_trade_rows",
                        lambda path, **k: (fields.append(k) or [{"row": 1}], {"after_end": 0}))
    monkeypatch.setattr(gs.ts, "tag", lambda rows, st, *, time_field, r_field:
                        fields.append((time_field, r_field)) or [])
    monkeypatch.setattr(gs.ts, "split", lambda det, tagged, direction: _result(det, 0.2))
    monkeypatch.setattr(gs.ts, "stage3_gate", lambda r, b, q: (False, ["n"]))
    _ok(tmp_path, 2, ["D2"])
    out = isx.stage3(bars, sessions, tmp_path, trades)
    assert fields[0] == {"time_field": "issued_at", "r_field": "r_net"}
    assert set(fields[1:]) == {("issued_at", "r_net")}
    assert out["status"] == "ran" and out["gate"]["D2"]["status"] == "fail"
    assert out["comparisons"] == [{"id": "v270-intraday-s3-D2", "p": 0.2}]
    assert out["trades_sha256"] == gs.frd.sha256_file(trades)


def test_main_stage3_without_trades_exits_3(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    store = tmp_path / "SPY.csv"
    store.write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(isx.hs, "file_path", lambda *a, **k: store)
    monkeypatch.setattr(isx, "load_inputs", lambda s, c: (raw, bars, sessions))
    work = tmp_path / "w"
    _ok(work, 2, ["D3"])
    cache = _cache(tmp_path, 300, "2023-01-02")
    assert isx.main(["--cache-dir", str(cache), "--work-dir", str(work), "stage3"]) == 3
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_intraday.py`
Expected: FAIL, `AttributeError: module 'scripts.research.trend_audit_intraday' has no attribute 'FILL_FIELD'` (and the stage functions); the V270-17 tests still pass.

- [ ] **Step 3: Implement in `scripts/research/trend_audit_intraday.py`**

Add the imports `forecast as fc` and `trade_split as ts`, the constants and
`stage2`/`stage3` per the Rules. The stage order is the decision:

```python
def stage3(bars, sessions, work_dir: Path, trades: Path | None) -> dict:
    s2 = gs.require_ok(work_dir, 2)
    if not s2["passers"]:
        payload = _not_run()
    elif trades is None or not Path(trades).is_file():
        payload = _blocked(trades)
    else:
        payload = _ran(bars, sessions, work_dir, s2["passers"], Path(trades))
    payload = gs.native(payload)
    gs.write_outputs(work_dir, 3, payload, stage3_markdown(payload))
    return payload
```

Wiring: `_RUNNERS["stage2"] = lambda r, b, s, a: stage2(b, s, a.work_dir)` and
`_RUNNERS["stage3"] = lambda r, b, s, a: stage3(b, s, a.work_dir, a.trades)`.
In `build_parser`: `stage2`; `stage3` with `--trades` (`type=Path`, default
None). Extend the docstring's usage line with `stage3 [--trades PATH]`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_intraday.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trend_audit_general.py`
Expected: PASS, 0 failed (the shared payload builders are unchanged).
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add scripts/research/trend_audit_intraday.py tests/trend_audit/test_trend_audit_intraday.py
git commit -m "feat(v270): intraday Stage 2 and the Plan-B-conditional Stage 3"
```
