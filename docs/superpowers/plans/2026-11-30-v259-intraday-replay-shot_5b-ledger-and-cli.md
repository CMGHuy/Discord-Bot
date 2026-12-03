# v259 Plan B — Part 5b: the validate_component export, the ledger rows and the CLI

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (§ 4.2, § 4.3, with the § 4.5 corrections winning)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

Part 5 would pass 1500 lines with its last tasks, so they live here.
**V259B-17** and **V259B-17b** turn the stage files into what the record needs:

- the `validate_component` arms and clause 6 file for the bespoke instrument;
- the two `OPEN` ledger rows at freeze;
- one verdict row per arm, with its BH q-value, at verdict time;
- the producer's CLI, which part 6 runs (V259B-17b, split so neither task passes 20 KB).

### Task V259B-17: `validate_component` arms export and ledger rows

**Model:** sonnet — mapping finished stage files onto the existing `validate_component` and ledger formats, both validated by the code that reads them; no statistic is computed here.

**Files:**
- Modify: `scripts/backtest/measure_intraday_trend.py` (imports, `LEDGER_INSTRUMENT`, `LEDGER_DATA_SOURCE`, `LEDGER_IDS`, `HYPOTHESES`, `SHOT_VERDICTS`, `CLOSES`, `_trades_json`, `_year_rows`, `arms_blob`, `_no_build`, `export_arms`, `_ledger_row`, `open_rows`, `_latest`, `_ledger_verdict`, `verdict_rows`, `row_qvalues`)
- Create: `tests/backtest_scripts/test_measure_intraday_trend_ledger.py`

**Interfaces:**
- Consumes (V259B-11..16b): `BESPOKE_REASON`, `RESULTS`, `require_preregistration`, `stage_window`, `STAGES`, `ADVANCES`, `CLOSED`, `FOLD_YEARS`, `stage_path`, `_load_json`, `_arm_pair(arm, ctx)` (reads `ctx` keys `out`, `rows`, `build`, `window`, `tickers`), `run_stage`; test helpers `FULL`, `PREREG`, `_offline`, `_table`, `_winners`, `Fake` from `test_measure_intraday_trend_stages.py`. (V259B-13, V259B-14): `its.to_trades`, `its.arm_rows`, `its.removed_mechanism`, `its.ARMS`. Existing: `instrument.stats.validate_ledger_row`, `stats.load_ledger(path)`, `stats.append_ledger_row(row, path)`, `stats.ledger_qvalues(rows)`, `stats.LEDGER_PATH`, `validate_component.load_arms(path)` / `load_folds(path)` / `load_clause(path)` (the readers of the files written here).
- Produces (index § Contracts, final): `LEDGER_INSTRUMENT = "v2"`, `LEDGER_DATA_SOURCE = "alpaca"`, `LEDGER_IDS`, `arms_blob(stage, arm, baseline_rows, gated_rows) -> dict`, `open_rows(run_date, record) -> list[dict]`, `verdict_rows(out_dir, run_date, record) -> list[dict]`. For V259B-17b and part 6: `export_arms(out_dir, arm, *, stage="3") -> (arms_path, mechanism_path)` writing `<out>/arms-<arm>-stage<stage>.json` and `<out>/mechanism-<arm>-stage<stage>.json`; `row_qvalues(rows, ledger=LEDGER_PATH) -> {id: q}`.

The rules (spec § 4.2 "Instrument", § 4.3 "Looks", § 4.5 items 7 and 8; Global Constraints "Pre-registration and ledger"):
- **Arms for `validate_component --bespoke-instrument`:** `--arms` reads `{"baseline": [ArmTrade fields], "component": [...]}`; `--stage walkforward` reads `{"folds": [{"test_year", "baseline", "component"}]}` with three distinct years.
  - Stage `"3"` writes the first shape and stage `"2"` the second (2021, 2022, 2023 by issue year). Trades come from `its.to_trades` on the arm's rows: filled only, keyed by issue time, net R.
  - A `"v259"` block records arm, stage, bespoke reason and `r_basis`; `export_arms` adds the stage file's `provenance`.
  - Clause 6 goes beside the arms as `--mechanism-json`: `dataclasses.asdict(its.removed_mechanism(...))`, v72's mechanism on removed trades only. `validate_component`'s own clause 6 would see delayed trades as removed plus added.
  - `export_arms` reads the rows files the stage left and never builds (`refused:no-rows`).
- **Ledger rows** (v212 form, validated by `stats.validate_ledger_row`): `instrument` `"v2"` (the closest existing value; the bespoke reason lives in the results doc), `data_source` `"alpaca"`, the arm's hypothesis.
  - **At freeze:** ids `v259-long-open` / `v259-short-open`, `OPEN`, `n`/`exp_r`/`p` null.
  - **At verdict:** ids `v259-long` / `v259-short`. The verdict comes from the arm's latest stage file:
    - a Stage 3 `PASS`/`FAIL` stays `PASS`/`FAIL`, with `n`, `exp_r` (4 decimals) and `p` (the session-permutation p);
    - an earlier close maps `refused:zero-diff` → `UNMEASURABLE`, and `UNDERPOWERED`, `NO_PLATEAU` or a Stage 2 `FAIL` → `NO-LIFT` (v212: only the shot's FAIL is `FAIL`), with `n`/`exp_r`/`p` null;
    - an arm still open has no verdict row (ValueError).
  - The ledger is append-only, so the OPEN rows are never edited.
- **BH q-values** (2 looks, both rows): `stats.ledger_qvalues` over the whole ledger plus the new rows. They are printed beside each row, reported and never gating; the row itself holds no q field (`LEDGER_FIELDS`).

- [ ] **Step 1: Write the failing tests**

Create `tests/backtest_scripts/test_measure_intraday_trend_ledger.py`:

```python
"""V259B-17/17b: the validate_component arms export, the ledger rows (OPEN at freeze, verdicts
with BH q-values at verdict time) and the producer's CLI."""
import json

import pytest

import measure_intraday_trend as mit      # tests/backtest_scripts/conftest.py puts scripts/backtest on sys.path
import validate_component
from tests.backtest_scripts.test_measure_intraday_trend_stages import (  # noqa: F401
    FULL, PREREG, Fake, _offline, _table, _winners)


def _rows(table, window, arm, lane):
    return table(mit.RunSpec(arm, lane, window))


def _all(table, window, arm):
    base = _rows(table, window, "baseline", "base") + _rows(table, window, "baseline", "extra")
    lanes = ("base",) if arm == "long" else ("base", "extra")
    return base, [r for lane in lanes for r in _rows(table, window, arm, lane)]


def _stage_file(tmp_path, stage, arms):
    mit.stage_path(tmp_path, stage).write_text(json.dumps({"stage": stage, "arms": arms,
                                                           "provenance": {"stage": stage}}))


# --- arms for validate_component -------------------------------------------------------

def test_the_stage_3_arms_load_in_validate_component(tmp_path):
    base, gated = _all(_table(short_fn=_winners), mit.stage_window("3"), "short")
    blob = mit.arms_blob("3", "short", base, gated)
    assert blob["v259"] == {"arm": "short", "stage": "3", "r_basis": "net",
                            "bespoke_instrument": mit.BESPOKE_REASON}
    path = tmp_path / "arms.json"
    path.write_text(json.dumps(blob))
    baseline, component = validate_component.load_arms(path)
    assert (len(baseline), len(component)) == (80, 40)        # bullish base rows are cut away
    assert {t.direction for t in baseline} == {"bearish"} and component[0].r_multiple == 1.5


def test_the_stage_2_folds_load_in_validate_component(tmp_path):
    table = _table(short_fn=_winners, starts=("2021-03-01", "2022-03-01", "2023-03-01"))
    base, gated = _all(table, mit.stage_window("2"), "long")
    path = tmp_path / "folds.json"
    path.write_text(json.dumps(mit.arms_blob("2", "long", base, gated)))
    folds = validate_component.load_folds(path)
    assert validate_component._folds_are_well_formed(folds)
    assert [f["test_year"] for f in folds] == ["2021", "2022", "2023"]
    assert [len(f["baseline"]) for f in folds] == [40, 40, 40]
    with pytest.raises(ValueError, match="stage"):
        mit.arms_blob("1", "long", base, gated)


def test_export_writes_the_arms_and_clause_6_from_the_stage_rows(tmp_path):
    table = _table(short_fn=_winners)
    _stage_file(tmp_path, "3", {"long": {"verdict": "FAIL"}, "short": {"verdict": "PASS"}})
    with pytest.raises(SystemExit, match="refused:no-rows"):
        mit.export_arms(tmp_path, "short")
    (tmp_path / "rows").mkdir()
    for arm, lane in (("baseline", "base"), ("baseline", "extra"), ("short", "base"),
                      ("short", "extra")):
        run = mit.RunSpec(arm, lane, mit.stage_window("3"))
        (tmp_path / "rows" / f"{run.tag()}.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in table(run)))
    arms_path, mechanism_path = mit.export_arms(tmp_path, "short")
    assert arms_path.name == "arms-short-stage3.json"
    assert mechanism_path.name == "mechanism-short-stage3.json"
    assert json.loads(arms_path.read_text())["provenance"] == {"stage": "3"}
    clause = validate_component.load_clause(mechanism_path)
    assert (clause.name, clause.verdict) == ("mechanism", "PASS")


# --- ledger rows -----------------------------------------------------------------------

def test_the_open_rows_freeze_both_arms_with_null_outcomes():
    rows = mit.open_rows("2026-12-04", "docs/superpowers/results/2026-12-04-v259-preregistration.md")
    assert [r["id"] for r in rows] == ["v259-long-open", "v259-short-open"]
    assert {(r["verdict"], r["n"], r["exp_r"], r["p"]) for r in rows} == {("OPEN", None, None, None)}
    assert {(r["instrument"], r["data_source"]) for r in rows} == {("v2", "alpaca")}
    assert "LONG" in rows[0]["hypothesis"] and "SHORT" in rows[1]["hypothesis"]


def test_verdict_rows_read_the_shot_or_the_stage_that_closed_each_arm(tmp_path):
    _stage_file(tmp_path, "3", {
        "long": {"verdict": "CLOSED", "closed_at": "-1", "by": "refused:zero-diff"},
        "short": {"verdict": "PASS", "n": 120, "exp_r": 0.123456, "p": 0.012}})
    long_, short = mit.verdict_rows(tmp_path, "2027-01-10", "docs/r.md")
    assert (long_["id"], long_["verdict"], long_["n"], long_["p"]) == ("v259-long", "UNMEASURABLE", None, None)
    assert (short["id"], short["verdict"], short["n"], short["exp_r"], short["p"]) == (
        "v259-short", "PASS", 120, 0.1235, 0.012)


@pytest.mark.parametrize("stage, arms, expected", [
    ("2", {"long": {"verdict": "CLOSED", "closed_at": "0", "by": "UNDERPOWERED"},
           "short": {"verdict": "FAIL"}}, ("NO-LIFT", "NO-LIFT")),
    ("1", {"long": {"verdict": "NO_PLATEAU"}, "short": {"verdict": "CLOSED", "closed_at": "-1",
                                                        "by": "refused:zero-diff"}},
     ("NO-LIFT", "UNMEASURABLE")),
    ("3", {"long": {"verdict": "FAIL", "n": 50, "exp_r": -0.05, "p": 0.4},
           "short": {"verdict": "CLOSED", "closed_at": "2", "by": "FAIL"}}, ("FAIL", "NO-LIFT")),
])
def test_only_the_shot_fails_and_every_earlier_close_is_no_lift(tmp_path, stage, arms, expected):
    _stage_file(tmp_path, stage, arms)
    assert tuple(r["verdict"] for r in mit.verdict_rows(tmp_path, "2027-01-10", "docs/r.md")) == expected


def test_an_open_arm_has_no_verdict_row(tmp_path):
    _stage_file(tmp_path, "1", {"long": {"verdict": "PLATEAU"}, "short": {"verdict": "NO_PLATEAU"}})
    with pytest.raises(ValueError, match="still open"):
        mit.verdict_rows(tmp_path, "2027-01-10", "docs/r.md")


def test_q_values_run_across_the_whole_ledger(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    old = {**mit.open_rows("2026-01-01", "docs/old.md")[0], "id": "old", "p": 0.01, "verdict": "PASS"}
    ledger.write_text(json.dumps(old) + "\n")
    _stage_file(tmp_path, "3", {"long": {"verdict": "PASS", "n": 10, "exp_r": 0.2, "p": 0.04},
                                "short": {"verdict": "CLOSED", "closed_at": "0", "by": "UNDERPOWERED"}})
    q = mit.row_qvalues(mit.verdict_rows(tmp_path, "2027-01-10", "docs/r.md"), ledger=ledger)
    assert q == {"v259-long": pytest.approx(0.04), "v259-short": None}   # BH over p = (0.01, 0.04)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_ledger.py`
Expected: FAIL with `AttributeError: module 'measure_intraday_trend' has no attribute 'arms_blob'` (and `export_arms`, `open_rows`, `verdict_rows`, `row_qvalues`).

- [ ] **Step 3: Write the export and the ledger rows**

In `scripts/backtest/measure_intraday_trend.py`, add `from swingbot.core.backtesting.instrument import stats  # noqa: E402` to the swingbot imports, and append at the end of the module:

```python
# --- validate_component arms and ledger rows (V259B-17) --------------------------------

LEDGER_INSTRUMENT = "v2"          # the closest existing value; the bespoke reason is in the doc
LEDGER_DATA_SOURCE = "alpaca"
LEDGER_IDS = {"long": ("v259-long-open", "v259-long"), "short": ("v259-short-open", "v259-short")}
HYPOTHESES = {
    "long": "Defer new LONG entries while SPY's 15-minute VWAP and EMA 9/21 trend is confirmed "
            "DOWN (2 closed bars); hourly replay, net R, v72 gate with clause 6 on removed trades "
            "and a session-label clause 5 (v259)",
    "short": "Defer new SHORT entries (bearish base lane and the short_universe lane) while SPY's "
             "15-minute VWAP and EMA 9/21 trend is confirmed UP (2 closed bars); hourly replay, "
             "net R, v72 gate with clause 6 on removed trades and a session-label clause 5 (v259)",
}
#: The shot's own verdicts, and what an earlier close records (v212: only the shot FAILs).
SHOT_VERDICTS = {"PASS": "PASS", "FAIL": "FAIL"}
CLOSES = {"refused:zero-diff": "UNMEASURABLE", "UNDERPOWERED": "NO-LIFT", "NO_PLATEAU": "NO-LIFT",
          "FAIL": "NO-LIFT"}


def _trades_json(rows) -> list[dict]:
    return [dataclasses.asdict(trade) for trade in its.to_trades(rows)]


def _year_rows(rows, year: str) -> list:
    return [row for row in rows if row["decision_date"][:4] == year]


def arms_blob(stage: str, arm: str, baseline_rows, gated_rows) -> dict:
    """validate_component's input for one arm: stage "3" -> --arms (baseline/component),
    stage "2" -> --stage walkforward (three folds by issue year)."""
    base, gated = its.arm_rows(baseline_rows, arm), its.arm_rows(gated_rows, arm)
    meta = {"arm": arm, "stage": stage, "bespoke_instrument": BESPOKE_REASON, "r_basis": "net"}
    if stage == "3":
        return {"baseline": _trades_json(base), "component": _trades_json(gated), "v259": meta}
    if stage == "2":
        folds = [{"test_year": year, "baseline": _trades_json(_year_rows(base, year)),
                  "component": _trades_json(_year_rows(gated, year))} for year in FOLD_YEARS]
        return {"folds": folds, "v259": meta}
    raise ValueError(f"no validate_component input at stage {stage!r}; expected '2' or '3'")


def _no_build(run, *, out_dir):
    _refuse("refused:no-rows", f"{out_dir}/rows/{run.tag()}.jsonl is missing; the export never builds")


def export_arms(out_dir, arm: str, *, stage: str = "3") -> tuple[Path, Path]:
    """The arms file (--arms) and clause 6 on removed trades (--mechanism-json) from the
    rows the stage left, with the stage file's provenance."""
    out = Path(out_dir)
    provenance_stamp = _load_json(stage_path(out, stage)).get("provenance")
    ctx = {"out": out, "rows": {}, "build": _no_build, "window": stage_window(stage), "tickers": None}
    base, gated = _arm_pair(arm, ctx)
    arms_path = out / f"arms-{arm}-stage{stage}.json"
    mechanism_path = out / f"mechanism-{arm}-stage{stage}.json"
    _write_json(arms_path, {**arms_blob(stage, arm, base, gated), "provenance": provenance_stamp})
    _write_json(mechanism_path, dataclasses.asdict(its.removed_mechanism(base, gated)))
    return arms_path, mechanism_path


def _ledger_row(arm: str, ledger_id: str, run_date: str, record: str, verdict: str,
                shot: dict) -> dict:
    exp_r = shot.get("exp_r")
    row = {"id": ledger_id, "date": run_date, "hypothesis": HYPOTHESES[arm],
           "instrument": LEDGER_INSTRUMENT, "n": shot.get("n"),
           "exp_r": None if exp_r is None else round(exp_r, 4), "p": shot.get("p"),
           "verdict": verdict, "record": record, "data_source": LEDGER_DATA_SOURCE}
    stats.validate_ledger_row(row)
    return row


def open_rows(run_date: str, record: str) -> list[dict]:
    """The two OPEN rows written with the frozen pre-registration (p null)."""
    return [_ledger_row(arm, LEDGER_IDS[arm][0], run_date, record, "OPEN", {}) for arm in its.ARMS]


def _latest(arm: str, out_dir) -> tuple[str, dict]:
    for stage in reversed(STAGES):
        path = stage_path(out_dir, stage)
        if path.exists():
            return stage, _load_json(path)["arms"][arm]
    raise ValueError(f"no stage file under {out_dir}")


def _ledger_verdict(arm: str, out_dir) -> tuple[str, dict]:
    """(ledger verdict, the shot's record or {}) for an arm whose funnel has ended."""
    stage, record = _latest(arm, out_dir)
    if record["verdict"] == CLOSED:
        return CLOSES[record["by"]], {}
    if stage == "3":
        return SHOT_VERDICTS[record["verdict"]], record
    if record["verdict"] != ADVANCES[stage]:
        return CLOSES[record["verdict"]], {}
    raise ValueError(f"the {arm} arm is still open after stage {stage}; its verdict row waits")


def verdict_rows(out_dir, run_date: str, record: str) -> list[dict]:
    """One verdict row per arm (2 looks); print row_qvalues beside them."""
    rows = []
    for arm in its.ARMS:
        verdict, shot = _ledger_verdict(arm, out_dir)
        rows.append(_ledger_row(arm, LEDGER_IDS[arm][1], run_date, record, verdict, shot))
    return rows


def row_qvalues(rows, ledger=stats.LEDGER_PATH) -> dict:
    """BH q-values of `rows` across the whole ledger plus them: reported, never gating."""
    rows = list(rows)
    q = stats.ledger_qvalues(stats.load_ledger(ledger) + rows)
    return {row["id"]: q[row["id"]] for row in rows}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_ledger.py`
Expected: all pass, `0 failed`.

Then: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_stages.py`
Expected: `0 failed`, unchanged.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py`
Expected: the gate passes (`_ledger_verdict` 4, `export_arms` 1); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/measure_intraday_trend.py tests/backtest_scripts/test_measure_intraday_trend_ledger.py
git commit -m "feat(v259): validate_component arms export and ledger rows with BH q for the intraday shot (V259B-17)"
```

### Task V259B-17b: The producer's CLI: one stage, one ledger step or one export per call

**Model:** sonnet — an argparse front over functions V259B-16..17 define and test; the one rule with weight is the pre-registration refusal before any command.

**Files:**
- Modify: `scripts/backtest/measure_intraday_trend.py` (`import argparse`, module docstring, `_parser`, `_cmd_stage`, `_cmd_ledger`, `_cmd_export`, `COMMANDS`, `main`, the `__main__` guard)
- Modify: `tests/backtest_scripts/test_measure_intraday_trend_ledger.py`

**Interfaces:**
- Consumes (V259B-11, V259B-16, V259B-16b, V259B-17): `require_preregistration`, `RESULTS`, `STAGES`, `ADVANCES`, `run_stage(stage, out_dir, *, preregistration, tickers, resamples)`, `open_rows`, `verdict_rows`, `row_qvalues`, `export_arms`; `its.ARMS`; `acceptance.BOOTSTRAP_RESAMPLES`; `stats.LEDGER_PATH`, `stats.append_ledger_row(row, path)`; test helpers `PREREG`, `_offline` (already imported in the test module).
- Produces (index § Contracts, final): `main(argv=None) -> int`. The commands part 6 runs:
  - `--stage S --preregistration P [--out DIR] [--tickers N] [--resamples N]`;
  - `--ledger open|verdict --run-date D --record DOC [--append] [--ledger-file F]`;
  - `--export-arms long|short [--export-stage 2|3]`.

The rules (Global Constraints "Pre-registration and ledger", "Long runs"; spec § 4.3):
- **Exactly one command** per call: `--stage`, `--ledger` or `--export-arms` (a mutually exclusive, required group). Every command first refuses without the committed pre-registration, before any work.
- **`--stage`** prints one verdict line per arm and exits 0 when any arm advanced (a value of `ADVANCES`, PASS included), else 1. The `backtest-runner` agent reads that exit code.
- **`--ledger`** needs `--run-date` and `--record`. It prints each row as JSON with its BH q-value. With `--append` it writes each row through `stats.append_ledger_row`, which refuses a duplicate id: the ledger is append-only. `--ledger-file` exists for tests; the default is the real ledger.
- **`--export-arms`** prints the two paths `export_arms` wrote.

- [ ] **Step 1: Write the failing tests**

Append to `tests/backtest_scripts/test_measure_intraday_trend_ledger.py`:

```python
# --- the CLI ---------------------------------------------------------------------------

def test_the_ledger_command_appends_once_and_prints_q(tmp_path, capsys):
    ledger = tmp_path / "ledger.jsonl"
    argv = ["--ledger", "open", "--run-date", "2026-12-04", "--record", "docs/p.md",
            "--preregistration", PREREG, "--ledger-file", str(ledger), "--append"]
    assert mit.main(argv) == 0
    assert [json.loads(line)["id"] for line in ledger.read_text().splitlines()] == [
        "v259-long-open", "v259-short-open"]
    assert "BH q=None" in capsys.readouterr().out
    with pytest.raises(ValueError, match="duplicate"):
        mit.main(argv)


def test_the_stage_command_runs_one_stage_and_exits_on_the_arms(tmp_path, monkeypatch, capsys):
    seen = {}

    def run_stage(stage, out_dir, **kw):
        seen.update(stage=stage, out=out_dir, **kw)
        return {"arms": {"long": {"verdict": "REACHABLE"}, "short": {"verdict": "refused:zero-diff"}}}

    monkeypatch.setattr(mit, "run_stage", run_stage)
    argv = ["--stage", "-1", "--preregistration", PREREG, "--out", str(tmp_path), "--tickers", "3"]
    assert mit.main(argv) == 0
    assert (seen["stage"], seen["tickers"], str(seen["out"])) == ("-1", 3, str(tmp_path))
    assert "v259 stage -1 short: refused:zero-diff" in capsys.readouterr().out
    monkeypatch.setattr(mit, "run_stage", lambda stage, out_dir, **kw: {
        "arms": {"long": {"verdict": "CLOSED"}, "short": {"verdict": "UNDERPOWERED"}}})
    assert mit.main(argv) == 1


def test_the_cli_takes_exactly_one_command_and_checks_the_preregistration_first(monkeypatch):
    with pytest.raises(SystemExit):
        mit.main(["--preregistration", PREREG])
    with pytest.raises(SystemExit):
        mit.main(["--stage", "0", "--ledger", "open", "--preregistration", PREREG])

    def refuse(path):
        raise SystemExit("refused:no-preregistration")

    monkeypatch.setattr(mit, "require_preregistration", refuse)
    monkeypatch.setattr(mit, "run_stage", lambda *a, **k: pytest.fail("ran without a pre-registration"))
    with pytest.raises(SystemExit, match="refused:no-preregistration"):
        mit.main(["--stage", "0", "--preregistration", PREREG])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_ledger.py`
Expected: the V259B-17 tests pass; the three new ones fail with `AttributeError: module 'measure_intraday_trend' has no attribute 'main'`.

- [ ] **Step 3: Write the CLI**

In `scripts/backtest/measure_intraday_trend.py`, add `import argparse` to the standard-library imports. Append to the module docstring:

```text
Run (one stage, one ledger step or one export per call; every call refuses
without the committed v259 pre-registration):
  python scripts/backtest/measure_intraday_trend.py --stage -1 --preregistration <doc>
  python scripts/backtest/measure_intraday_trend.py --ledger open --run-date <D> --record <doc> --append --preregistration <doc>
  python scripts/backtest/measure_intraday_trend.py --export-arms long --preregistration <doc>
```

Append at the end of the module:

```python
# --- the CLI ---------------------------------------------------------------------------

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--stage", choices=STAGES)
    command.add_argument("--ledger", choices=("open", "verdict"))
    command.add_argument("--export-arms", choices=its.ARMS)
    parser.add_argument("--preregistration", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--tickers", type=int, default=None)
    parser.add_argument("--resamples", type=int, default=acceptance.BOOTSTRAP_RESAMPLES)
    parser.add_argument("--export-stage", choices=("2", "3"), default="3")
    parser.add_argument("--run-date")
    parser.add_argument("--record")
    parser.add_argument("--append", action="store_true")
    parser.add_argument("--ledger-file", type=Path, default=stats.LEDGER_PATH)
    return parser


def _cmd_stage(args) -> int:
    out = run_stage(args.stage, args.out, preregistration=args.preregistration,
                    tickers=args.tickers, resamples=args.resamples)
    for arm, record in out["arms"].items():
        print(f"v259 stage {args.stage} {arm}: {record['verdict']}", flush=True)
    return 0 if any(r["verdict"] in ADVANCES.values() for r in out["arms"].values()) else 1


def _cmd_ledger(args) -> int:
    if not args.run_date or not args.record:
        raise SystemExit("--ledger needs --run-date and --record")
    rows = (open_rows(args.run_date, args.record) if args.ledger == "open"
            else verdict_rows(args.out, args.run_date, args.record))
    q = row_qvalues(rows, ledger=args.ledger_file)
    for row in rows:
        if args.append:
            stats.append_ledger_row(row, path=args.ledger_file)
        print(json.dumps(row, ensure_ascii=False))
        print(f"  BH q={q[row['id']]} (reported, never gating)", flush=True)
    return 0


def _cmd_export(args) -> int:
    for path in export_arms(args.out, args.export_arms, stage=args.export_stage):
        print(f"-> {path}", flush=True)
    return 0


COMMANDS = (("stage", _cmd_stage), ("ledger", _cmd_ledger), ("export_arms", _cmd_export))


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    require_preregistration(args.preregistration)
    return next(run for name, run in COMMANDS if getattr(args, name) is not None)(args)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_ledger.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity, syntax and the help text**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py`
Expected: the gate passes (`_cmd_ledger` 6, `main` 2); no syntax error.

Then: `python scripts/backtest/measure_intraday_trend.py --help`
Expected: usage naming `--stage`, `--ledger`, `--export-arms`.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/measure_intraday_trend.py tests/backtest_scripts/test_measure_intraday_trend_ledger.py
git commit -m "feat(v259): intraday producer CLI -- stages, ledger rows and the arms export (V259B-17b)"
```
