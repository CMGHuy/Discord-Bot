# v259 Plan B — Part 6: the methodology note, the frozen pre-registration and the shot

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) ("Screen ruling", § 4.2, § 4.3, § 4.4, Risks, with the § 4.5 corrections winning; § 4.5 item 4 as clarified 2026-12-03: delayed means a later issue at any entry)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

This is the last part. It writes no production code. It records the screen
ruling, freezes the pre-registration, runs the funnel through the V259B-17b CLI
and writes the record:

- **V259B-18:** the v259 exemption note beside v192 in `backtest-methodology.md`, with its `AGENTS.md` mirror.
- **V259B-19:** the run environment, the production parity check of the frozen short-lane modes, and the fingerprint.
- **V259B-19b:** the pre-registration doc and the two `OPEN` ledger rows (split from V259B-19 to keep each task under 20 KB). Both tasks are committed before any TRAIN row is read.
- **V259B-20..V259B-22:** Stage −1, Stages 0 and 1, and Stage 2. Each runs through the `backtest-runner` agent, and each can end the funnel.
- **V259B-23:** the one budgeted Stage 3 run, `validate_component` on the bespoke instrument, and the verdict rows. The verdict rows are written even when an earlier stage closed both arms.
- **V259B-24:** the results doc beside Plan A's live readback, closed rows for closed arms, and the oversized rows files moved to the main checkout.

**Rules every run task in this part follows** (backtest-methodology § Closed pre-registrations, working-conventions § Long runs must checkpoint):

- **Every producer call goes through `logs/v259-run.py run ...`** (V259B-19 writes it). The plan's worktree has no `.env`. The producer's `universe()` reads the watchlist from Postgres (`load_watchlist` → `watchlist_repo`), and the main checkout's `.env` points `DATABASE_URL` at the docker host `db`, which does not resolve on the dev machine. The wrapper loads the main `.env` into the environment without printing it and points `DATABASE_URL` at the `swing-db` replica through `scripts/dev/swing_db.py`.
- **A preflight comes before every stage:** `python logs/v259-run.py fingerprint` must equal the committed `docs/superpowers/results/v259/fingerprint.json` byte for byte. A difference means that the universe, the data, the config or the frozen modes moved. In that case, stop and ask the partner; never run on a drifted fingerprint. Do not run `/replicate-prod-db` again between stages: a watchlist row that production added would change the universe.
- **No edit under `swingbot/` or `scripts/`** from the pre-registration commit until the last stage file is committed. The producer's checkpoint fingerprint and its engine hash both carry `provenance.code_hash()`, so an edit after the freeze is a different instrument.
- **Each stage is one `backtest-runner` dispatch** (the CLI builds both arms of a stage in one call). Dispatches are made from the plan's worktree. A dispatch that ends before the stage file is written is dispatched again with the same command: the month checkpoints resume (`resuming: n/N units restored`), and rows files already written are reused. A resume with changed code is not a resume. Stop and ask the partner.
- **Exit codes:** `--stage` exits 0 when at least one arm advanced and 1 when none did. Exit 1 ends the funnel: skip to V259B-23 Step 7 (verdict rows), then V259B-24. An arm closed at one stage is carried as `CLOSED` by the next, and is never rebuilt.
- **Rows files over 50 MB are not committed** (GitHub warns at 50 MB and refuses at 100 MB). They stay on disk under `docs/superpowers/results/v259/rows/` for later stages. Their SHA-256 goes into the committed `docs/superpowers/results/v259/rows/SHA256SUMS`, and V259B-24 moves them to the main checkout's git-ignored `logs/v259-rows/`. The pre-registration freezes this rule.

### Task V259B-18: Methodology note: v259 exemption beside v192, closed neighbours named

**Model:** sonnet — two exact text insertions into rule docs, checked by grep and the existing hook tests; no judgement beyond the spec's ruling.

**Files:**
- Modify: `docs/claude/backtest-methodology.md` (§ Funnel stages, the Stage −2 bullet: one paragraph right after the v192 exemption, before "**Avoid mode (v214, ...**")
- Modify: `AGENTS.md` (the condensed `exempt (post-signal)` sentence, lines 161–162)

**Interfaces:**
- Consumes: the spec's "Screen ruling (partner, 2026-11-30)" and § 4.5 item 15; the closed `REGIME_ALLOW` row in `backtest-methodology.md` § Closed pre-registrations.
- Produces: nothing a later task reads in code. V259B-19's pre-registration cites the note by its heading text "Extension (v259, partner 2026-11-30)".

The rules (spec "Screen ruling", § 4.5 item 15):
- **Beside v192, not generalised.** The ruling covers this spec only. The conditions are unchanged: Stage −1 reachability on the bot's own replay before any shot, then the funnel's clauses unchanged.
- **Closed neighbours.** The note says this is not the closed `REGIME_ALLOW` gate (v17 P2a) nor any other daily regime gate. The spec's item 15 also names "the v139 regime veto". The methodology has no such closed row: v139 closed two stop rules, arms S and D. The note names only the row that exists, plus the generic "daily regime gate", so the doc never cites a record that does not exist.
- **Codex mirror:** `AGENTS.md` carries the condensed sentence in the same commit (CLAUDE.md § Claude is the operator). `CLAUDE.md`'s own one-liner ("post-signal fill vetoes `exempt (post-signal)`, v192") is not reworded, so it stays as it is. `docs/claude/document-conventions.md`'s Screen table is not touched (the ruling is not a new class).

- [ ] **Step 1: Show the note is missing**

Run:

```bash
grep -c "Extension (v259, partner 2026-11-30)" docs/claude/backtest-methodology.md
grep -c "v259 extends it" AGENTS.md
```

Expected: `0` twice. Both commands exit 1.

- [ ] **Step 2: Add the note to the methodology**

In `docs/claude/backtest-methodology.md`, replace the two lines

```text
  `exempt (post-signal)` and must clear Stage −1 reachability on the bot's
  own replay before any shot; the funnel's clauses are otherwise unchanged.
```

with

```text
  `exempt (post-signal)` and must clear Stage −1 reachability on the bot's
  own replay before any shot; the funnel's clauses are otherwise unchanged.
  **Extension (v259, partner 2026-11-30), that spec only:** intraday
  deferral of the bot's own plans by SPY's intraday trend is measured as
  the same class. A setup that qualified is held while SPY's 15-minute VWAP
  and EMA 9/21 trend is confirmed against its direction. It is issued at a
  later scan once that trend no longer holds. Its spec says
  `exempt (post-signal)`. It clears Stage −1 reachability on the bot's own
  replay first (the `hourly` cadence of `scan_replay`, driven by
  `scripts/backtest/measure_intraday_trend.py`), and the funnel's clauses
  apply unchanged. It is not the closed `REGIME_ALLOW` regime gate (v17 P2a,
  § Closed pre-registrations) nor any other daily regime gate. Those decide
  on the regime the alert bar knew. This rule acts inside the session,
  between "the setup qualified" and "the alert is issued". The ruling is
  not generalised: any other intraday filter needs a `SCREEN-PASS` or its
  own partner ruling.
```

The minus sign in "Stage −1" is U+2212, as in the surrounding text. Copy it from the line above; do not type a hyphen.

- [ ] **Step 3: Mirror it in AGENTS.md**

In `AGENTS.md`, replace

```text
and a control arm); a fill-timing veto says `exempt (post-signal)` and clears
Stage -1 reachability (v192); a fail is closed, never re-screened; each idea
```

with

```text
and a control arm); a fill-timing veto says `exempt (post-signal)` and clears
Stage -1 reachability (v192; v259 extends it to intraday SPY-trend deferral of
the bot's own plans, that spec only); a fail is closed, never re-screened; each idea
```

- [ ] **Step 4: Verify the text and the hook tests**

Run:

```bash
grep -c "Extension (v259, partner 2026-11-30)" docs/claude/backtest-methodology.md
grep -c "v259 extends it" AGENTS.md
grep -n "Avoid mode (v214" docs/claude/backtest-methodology.md
python scripts/dev/doc_section.py docs/claude/backtest-methodology.md "Funnel stages" | grep -c "v259"
```

Expected: `1`, `1`. The `Avoid mode` line sits 15 lines lower than before and still opens its own sentence. The section shows `v259` at least twice.

Then run each:

```bash
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/hooks/test_spec_screen_header.py
```

Expected: `0 failed` in both. Neither test reads this paragraph. They prove that the mirror and the `exempt (post-signal)` header rule are still intact.

- [ ] **Step 5: Commit**

```bash
git add docs/claude/backtest-methodology.md AGENTS.md
git commit -m "docs(v259): methodology -- intraday SPY-trend deferral exempt beside v192, not the closed REGIME_ALLOW (V259B-18)"
```

### Task V259B-19: The run environment, production parity of the frozen short modes, and the fingerprint

**Model:** opus — the freeze's inputs. A wrong universe, data root or config here silently changes every later number, and the production check must read `.env`-derived settings without printing any of them.

**Files:**
- Create: `logs/v259-run.py` (git-ignored run wrapper, never committed; its full text is frozen in the V259B-19b pre-registration)
- Create: `docs/superpowers/results/v259/fingerprint.json`

**Interfaces:**
- Consumes (V259B-11, V259B-11b, V259B-17b): `measure_intraday_trend.EXTRA_MODES`, `data_until(window)`, `stage_window(stage)`, `_select(until)`, `universe()`, `main(argv)` (run as `__main__`). Existing: `scripts/dev/swing_db.py` `main_checkout()`, `local_url(database)`; `history_store.store_root(history_store.PIT)` (falls back to the main checkout's `data/market_data_pit/` from a worktree); `pit_integrity.load_integrity(root)` → `Integrity` with `.doc` and `.manifest_sha256(timeframe)`; `config.FIELDS` (`Field.attr`, `Field.sensitive`); `short_candidates.admitted_short_modes(cfg)`; `scripts/ops/ssh-hetzner.sh`.
- Produces (V259B-19b..V259B-24): `python logs/v259-run.py run <producer args>` (every producer call in this part) and `python logs/v259-run.py fingerprint <path>`. Also `docs/superpowers/results/v259/fingerprint.json` with keys `pit_root`, `store`, `manifest_sha256` (`daily`, `hourly`, `15min`), `config_sha256`, `extra_modes`, `pilot` (10 tickers), `universe_train` and `universe_validation` (each `until`, `n`, `sha256`, `tickers`). The production parity result, `MATCH` or `MISMATCH` plus the partner's answer, goes into V259B-19b's doc.

Why this task exists (findings, part 6):
- `measure_intraday_trend.universe()` reads the watchlist through `load_watchlist()` → `watchlist_repo()`, which is Postgres. A worktree has no `.env`, so `config` falls back to defaults. The main checkout's `.env` has `DATABASE_URL` on the docker host `db`, which does not resolve on the dev machine. The wrapper fixes both without printing a value. It loads the main `.env` into `os.environ` before `swingbot.config` is imported, and sets `DATABASE_URL` to `swing_db.local_url("swingbot_prod_replica")`, the one shared replica.
- **Carry-over (part 4):** `EXTRA_MODES` is frozen at `("broad", "isolated")`, while `.env.example` turns every `SHORT_UNIVERSE_*` flag off. The short arm pools the extra lane on the partner's 2026-12-02 call. Before the freeze, production's actual setting is compared with the frozen tuple. The check is read-only, uses the standing permission through `scripts/ops/ssh-hetzner.sh`, and prints a single word.
- The fingerprint pins what the stage stamps do not: the universe lists at both `data_until` dates, the PIT manifest SHA-256s, the store span and a hash of every non-sensitive config value. The hash excludes the three `INTRADAY_TREND_*` keys, which `arm_config` sets per arm. Each run task compares the fingerprint byte for byte before it runs.

- [ ] **Step 1: Preconditions**

The code is complete and green in the plan's worktree:

```bash
git status --short
python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend.py
python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py
python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_stages.py
python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_ledger.py
python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_pairs.py
python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_clauses.py
python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_strata.py
grep -c "Extension (v259, partner 2026-11-30)" docs/claude/backtest-methodology.md
git ls-files tests/fixtures/v259
```

Expected:
- an empty status;
- `0 failed` in each file;
- `1`, because V259B-18 is committed;
- both V259B-10b fixtures listed: `bars_15m.csv` and `provider_partial_row.json`.

If the fixtures are missing, stop. V259B-10b's recording waits for a US regular session, and V259B-19b quotes its gap.

- [ ] **Step 2: Production parity of the frozen extra-lane modes**

Run from the worktree. It is read-only under the standing permission, and the script prints one word and no `.env` value:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" <<'PY'
from swingbot import config
from swingbot.core.scanning.short_candidates import admitted_short_modes
print("MATCH" if admitted_short_modes(config) == frozenset({"broad", "isolated"}) else "MISMATCH")
PY
```

Expected: exactly `MATCH` or `MISMATCH`.

- **`MATCH`:** record "production admits the frozen modes, checked <UTC date>" for V259B-19b and carry on.
- **`MISMATCH`:** stop. Do not print, read out or guess which modes production admits. Ask the partner with `AskUserQuestion`, one question, recommended option first:
  - Question: "Production's short_universe lane does not admit exactly ('broad', 'isolated'), the modes the v259 short arm freezes. Which population should the short arm pool?"
  - Option 1 (recommended): "Keep the frozen ('broad', 'isolated'). The pre-registration records the mismatch as a disclosure, and a later enable of either mode stays covered by the evidence."
  - Option 2: "Match production first. A new producer task changes `EXTRA_MODES` and its test before anything is frozen, and this task restarts at Step 1."

  Record the answer verbatim for V259B-19b. On option 2, stop this task until that change is committed.

- [ ] **Step 3: Top up the replica**

Run the `replicate-prod-db` skill once. It may run from the worktree, and it uses the one `swing-db` container. Expected final line: `replicate_prod_db: MATCH ...` or `DRIFT ...`. Stop on `MISMATCH` or `FAIL`, as the skill says. This is the only replica refresh for the whole shot, because the universe is frozen from this copy of the watchlist.

- [ ] **Step 4: Write the run wrapper**

Create `logs/v259-run.py` (`logs/` is git-ignored):

```python
"""v259 run wrapper -- git-ignored, never committed; its text is frozen in the
v259 pre-registration (Commands).

The plan's worktree has no .env, and the producer's universe() reads the
watchlist from Postgres. This loads the MAIN checkout's .env into the process
environment (nothing printed), points DATABASE_URL at the swing-db replica, then
runs the producer's CLI or writes the run fingerprint.

    python logs/v259-run.py run <measure_intraday_trend.py arguments>
    python logs/v259-run.py fingerprint <out.json>
"""
from __future__ import annotations

import hashlib
import json
import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCER = ROOT / "scripts" / "backtest" / "measure_intraday_trend.py"
REPLICA = "swingbot_prod_replica"
#: Set per arm by the producer's arm_config, or local to this machine: outside the frozen config.
UNFROZEN = frozenset({"INTRADAY_TREND_MODE", "INTRADAY_TREND_LONG", "INTRADAY_TREND_SHORT",
                      "DATABASE_URL"})
TIMEFRAMES = ("daily", "hourly", "15min")


def _environment() -> None:
    if (ROOT / ".env").exists():
        raise SystemExit("refused:own-env -- this checkout has its own .env; the run reads the main checkout's")
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "backtest"), str(ROOT / "scripts" / "dev")]
    import swing_db
    from dotenv import dotenv_values
    values = dotenv_values(swing_db.main_checkout() / ".env")
    os.environ.update({key: value for key, value in values.items() if value is not None})
    os.environ["DATABASE_URL"] = swing_db.local_url(REPLICA)


def _sha(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def _config_sha() -> str:
    from swingbot import config
    frozen = {f.attr: repr(getattr(config, f.attr, None)) for f in config.FIELDS
              if not f.sensitive and f.attr not in UNFROZEN}
    return _sha(frozen)


def _universe(mit, stage: str) -> dict:
    until = mit.data_until(mit.stage_window(stage))
    mit._select(until)
    tickers = mit.universe()
    return {"until": until, "n": len(tickers), "sha256": _sha(tickers), "tickers": tickers}


def fingerprint() -> dict:
    import measure_intraday_trend as mit
    from swingbot.core.marketdata import history_store
    from swingbot.core.marketdata.pit_integrity import load_integrity
    root = history_store.store_root(history_store.PIT)
    integrity = load_integrity(root)
    if integrity is None:
        raise SystemExit(f"refused:no-integrity -- {root} has no _integrity.json")
    train = _universe(mit, "0")
    return {"pit_root": root.resolve().as_posix(),
            "store": [integrity.doc.get("store_start"), integrity.doc.get("store_end")],
            "manifest_sha256": {tf: integrity.manifest_sha256(tf) for tf in TIMEFRAMES},
            "config_sha256": _config_sha(), "extra_modes": list(mit.EXTRA_MODES),
            "pilot": train["tickers"][:10], "universe_train": train,
            "universe_validation": _universe(mit, "3")}


def main(argv: list[str]) -> int:
    _environment()
    if len(argv) == 2 and argv[0] == "fingerprint":
        Path(argv[1]).write_text(json.dumps(fingerprint(), indent=1, sort_keys=True) + "\n",
                                 encoding="utf-8")
        return 0
    if len(argv) > 1 and argv[0] == "run":
        sys.argv = [str(PRODUCER), *argv[1:]]
        runpy.run_path(str(PRODUCER), run_name="__main__")   # its sys.exit(main()) carries the exit code
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

`pilot` is the first 10 of the sorted TRAIN universe, which is how V259B-16 picks Stage −1's tickers (`sorted(universe_full)[:windows.PILOT_TICKERS]`). The fingerprint lists tickers only. Listing them reads the store's integrity file, not a single bar, so it touches no window.

- [ ] **Step 5: Run the fingerprint twice and check it**

```bash
python logs/v259-run.py fingerprint logs/v259-fingerprint-a.json
python logs/v259-run.py fingerprint logs/v259-fingerprint-b.json
cmp logs/v259-fingerprint-a.json logs/v259-fingerprint-b.json && echo IDENTICAL
python - <<'PY'
import json
f = json.load(open("logs/v259-fingerprint-a.json", encoding="utf-8"))
print("pit_root", f["pit_root"].endswith("data/market_data_pit"), "store", f["store"])
print("manifests", {k: bool(v) for k, v in f["manifest_sha256"].items()})
print("train", f["universe_train"]["until"], f["universe_train"]["n"],
      "validation", f["universe_validation"]["until"], f["universe_validation"]["n"])
print("pilot", f["pilot"], "modes", f["extra_modes"])
PY
```

Expected:
- `IDENTICAL`.
- `pit_root True store ['2016-01-04', '2025-12-31']`.
- All three manifests `True`.
- `train 2023-12-31 <n>` and `validation 2025-12-31 <n>`. Each `n` is the replica's watchlist less the tickers the PIT store lacks. An `n` of 3 or less means a fixture watchlist leaked in: stop, and check that `DATABASE_URL` reached the replica.
- `pilot` holds 10 tickers.
- `modes ['broad', 'isolated']`.

A `refused:own-env` means someone copied a `.env` into the worktree. Remove that copy (never the main checkout's), then rerun.

- [ ] **Step 6: Freeze the fingerprint**

```bash
mkdir -p docs/superpowers/results/v259
cp logs/v259-fingerprint-a.json docs/superpowers/results/v259/fingerprint.json
python logs/v259-run.py fingerprint logs/v259-fingerprint-check.json
cmp logs/v259-fingerprint-check.json docs/superpowers/results/v259/fingerprint.json && echo FROZEN
```

Expected: `FROZEN`. Every run task repeats the last two lines as its preflight.

- [ ] **Step 7: Gather the values the pre-registration cites**

```bash
date -u +%F
git rev-parse --abbrev-ref HEAD
git rev-parse --short HEAD
git log -1 --format=%h -- docs/superpowers/specs/2026-11-30-v259-intraday-market-trend-gate-design.md
git log -1 --format=%h -- swingbot/core/scanning/intraday_gate.py
python -c "import sys; sys.path.insert(0, '.'); from swingbot.core.backtesting.arms import provenance; print(provenance.code_hash())"
sha256sum logs/v259-run.py
python scripts/reports/partial_bar_reconcile.py report --fixtures tests/fixtures/v259
```

Expected, line by line:
1. The freeze date.
2. The branch.
3. The head SHA, before Step 8's commit; V259B-19b cites the head after that commit.
4. The spec's last commit.
5. Plan A's last commit on its gate module, cited as the commit Plan A was merged at.
6. The code hash. Step 8 commits only a JSON file, so the hash does not change.
7. The wrapper's SHA-256.
8. One header line and five field lines (Open, High, Low, Close, Volume) from V259B-10b's recorded SPY session. Keep the Close and Volume lines word for word.

- [ ] **Step 8: Commit**

```bash
git add docs/superpowers/results/v259/fingerprint.json
git commit -m "docs(v259): freeze the run fingerprint -- universes, PIT manifests, config hash, extra modes (V259B-19)"
```

Report these to the controller for V259B-19b:
- the production parity word, plus the partner's answer on `MISMATCH`;
- the replica verdict line;
- both universe sizes;
- the eight Step 7 values, plus `git rev-parse --short HEAD` after this commit.

### Task V259B-19b: Frozen pre-registration doc and the two `OPEN` ledger rows

**Model:** opus — the frozen record that every later verdict is judged against. Each constant, convention and mapping must match what parts 1–5 built, and once committed it is never edited.

**Files:**
- Create: `docs/superpowers/results/<freeze date>-v259-preregistration.md` (`<freeze date>` = V259B-19 Step 7's UTC date)
- Modify: `docs/superpowers/results/preregistration-ledger.jsonl` (two appended rows)

**Interfaces:**
- Consumes (V259B-19): `logs/v259-run.py`, `docs/superpowers/results/v259/fingerprint.json`, the production parity word and any partner answer. (V259B-10b): `python scripts/reports/partial_bar_reconcile.py report --fixtures tests/fixtures/v259`. (V259B-11..17b): `PREREG_SUFFIX` (`-v259-preregistration.md`), `BESPOKE_REASON`, `require_preregistration` (the file must be tracked and clean), `main` (`--ledger open --run-date --record --append`), `LEDGER_IDS`, `HYPOTHESES`. Constants as built: `scan_replay._HOURLY_FIRST_DAY` `"2018-06-01"`, `PERMUTATIONS` 200, `its.GAP_LOOKBACK` 20, `its.BETA_SESSIONS` 252, `its.BETA_MIN_RETURNS` 60, `its.BETA_EDGES` (0.8, 1.2), `backtest_wf.PLATEAU_TOLERANCE_R` 0.03, `NEIGHBOUR_AXES`, `FOLD_YEARS`, `ADVANCES`, `CLOSES`. Existing: `scripts/dev/doc_section.py`, `provenance.code_hash()`.
- Produces (V259B-20..V259B-24): the pre-registration path, found later with `ls docs/superpowers/results/*-v259-preregistration.md` and written `$P` in every command. Also the ledger rows `v259-long-open` and `v259-short-open` (`OPEN`, `n`/`exp_r`/`p` null).

The rules (spec § 4.3, § 4.5 item 8; Global Constraints "Pre-registration and ledger"; carry-overs from parts 1, 2, 3 and 5):
- **Two commits, both before any TRAIN row.** First the doc alone, which the producer refuses to run without. Then the `OPEN` rows, written by the producer's own `--ledger open --append`, which refuses until the doc is committed. No stage runs between or before them.
- **Frozen in the doc:**
  - part 1's fill-bar rule;
  - part 2's 2018-06-01 floor;
  - part 5's constants;
  - the ledger verdict mapping;
  - the clause 6 groups;
  - the test statistic of each stage;
  - the PIT root and the three manifest SHA-256s;
  - the universe rule and both lists;
  - the volume convention, with V259B-10b's recorded gap;
  - the production parity result;
  - the rows-file rule;
  - the wrapper's text.
- **Verbatim spec quotes come from `doc_section.py`, never retyped.** The quoted sections are Section 1, Section 2, 4.1, 4.2, 4.3, 4.4 and 4.5, so a retyping slip cannot enter the frozen text.

- [ ] **Step 1: Take the values from V259B-19**

Use V259B-19's report:
- the eight Step 7 values: freeze date, branch, spec SHA, Plan A SHA, code hash, wrapper SHA-256, and the gap's Close and Volume lines;
- the head SHA after its commit;
- the production parity result.

If any value is missing, rerun V259B-19 Step 7. Every value is read-only.

- [ ] **Step 2: Write the doc**

Set `P=docs/superpowers/results/<freeze date>-v259-preregistration.md`, using the freeze date from Step 1. Create `$P` with the text below. Replace every `<...>` with a Step 1 value or a value from `docs/superpowers/results/v259/fingerprint.json`. No `<...>` survives Step 4.

````markdown
# v259 pre-registration — Intraday market trend gate (defer entries against SPY's 15-minute trend)

**Spec:** `docs/superpowers/specs/2026-11-30-v259-intraday-market-trend-gate-design.md`, last changed in `<spec sha>`.
**Plans:** Plan A `docs/superpowers/plans/2026-11-30-v259-intraday-trend-shadow_0-index.md` (merged, gate module at `<plan A sha>`); Plan B `docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md`.
**Code:** branch `<branch>` at `<head sha>` (V259B-1..V259B-19 committed); `provenance.code_hash()` = `<code hash>`. No edit under `swingbot/` or `scripts/` until the last stage file is committed.
**Driver:** `scripts/backtest/measure_intraday_trend.py`, always through `logs/v259-run.py run` (sha256 `<wrapper sha>`, text below). Stage files are under `docs/superpowers/results/v259/`, with the run fingerprint in `docs/superpowers/results/v259/fingerprint.json`.
**Instrument:** bespoke, `validate_component.py --bespoke-instrument "hourly intraday cadence (v259)"` (no `--instrument`, which defaults to v1, the only value `validate_component` accepts). The ledger `instrument` is `v2`, the closest existing value (spec § 4.5 item 8), with `data_source` `alpaca`.
**Screen:** `exempt (post-signal)`, `backtest-methodology.md` § Funnel stages, "Extension (v259, partner 2026-11-30)".
**Committed before any compute.** The two `OPEN` ledger rows follow in the next commit, still before any TRAIN row is read.

## The measurement (verbatim from the spec)

<!-- spec-quote-begin -->
<!-- spec-quote-end -->

## The rule as implemented

| Item | Frozen value | Where |
|---|---|---|
| Reader constants | `EMA_FAST` 9, `EMA_SLOW` 21, `CONFIRM_BARS` 2, `OPENING_BARS` 2, `STALE_MINUTES` 30, `HISTORY_SESSIONS` 10 | `swingbot/core/market/intraday_trend.py` |
| Gate | a LONG is held while SPY's trend reads confirmed `DOWN`, a SHORT while it reads confirmed `UP` (spec Section 2, quoted above); replay contexts carry no `first_held_at` (`prior_holds` empty) | `intraday_gate.py`, `scan_replay_intraday.intraday_context_at` |
| Arms | baseline `INTRADAY_TREND_MODE=off`; long `on` with `INTRADAY_TREND_LONG` true; short `on` with `INTRADAY_TREND_SHORT` true; one run per (arm, lane) | `measure_intraday_trend.ARM_CONFIG` |
| Cadence | hourly closes on the 09:30-anchored grid, strictly before `session_hours(D).close`: 10:30..15:30 (6 scans), half days 10:30..12:30 (3); no scan before 2018-06-01 | `scan_replay_intraday.scan_times`, `scan_replay._HOURLY_FIRST_DAY` |
| As-of frames | daily rows dated before D plus the partial bar from 15-minute bars with start + 15 min ≤ scan time, trimmed to `session_hours(D)`; D's completed row never; the forming bar is dropped where live drops it (`scan_run._short_reference`, `short_reference.align_completed`, `strategy_pass.completed_frame`, given the aware-UTC scan time as `now`) | `scan_replay_intraday.asof_at`, `scan_replay._scan_inputs` |
| Volume convention | partial-bar volume is the sum of the session's RTH 15-minute volumes (session-only). Recorded gap on V259B-10b's SPY session: `<Close line>`; `<Volume line>`. Reported, never gating | `partial_bar_reconcile.py` |
| Fill | a market plan fills at the Open of the first 15-minute bar after the scan time. Stop-entry and limit plans trigger on D's 15-minute bars after the scan time, then on daily bars from D+1. v180 next-open and v192 waiting plans keep their next-session-open rule. Pending invalidation is checked on D's last session close, then daily | `intraday_walk.walk_intraday` |
| Fill-bar rule | the fill bar of a market, limit or compression fill is checked for the stop (`exit_sim._fill_bar_exit`); a TP1 touch on the market fill bar itself is not counted; stop-entry fills skip the fill-bar check, as in the daily walk | `intraday_walk._checks_fill_bar` |
| D's segment and handover | stop and TP1 only, stop first on the same bar; break-even, stall and acceptance from D+1; handover at D's daily row to `simulate_exit` (pending), `simulate_exit_from_fill(fill_bar_check=False)` (filled, nothing hit) or `runner_from_tp1` (TP1 banked on D); ATR, pivots and structure from daily rows only | `intraday_walk`, `exit_sim.runner_from_tp1` |
| Hold cap | sessions from the fill session (`exit_sim._hold_cap_bars`) | `exit_sim` |
| Frictions | every row net: `frictions.net_r_legs` (entry and exits slipped against the trade, one round-trip commission; shorts pay borrow through the same call); `r_basis` `net`; a 2 × slippage line printed beside each result, never gating | `intraday_walk.net_r`, `its.slippage_line` |
| Open-ticker rule | `open_until` holds exit timestamps; a scan is blocked only while it falls before the exit time | `scan_replay._Lane.open_at` |
| Pairing | `ArmTrade.entry_date` = issue time `YYYY-MM-DDTHH:MM`; join on (ticker, strategy, horizon_key, direction, decision_date). **removed** = baseline only. **delayed** = the gated run issued it at a later scan, at any entry (spec § 4.5 item 4, clarified 2026-12-03). **unchanged** = the same scan and the same entry. Any other same-key pair counts as removed plus added | `its.classify_pairs` |
| Populations | long arm = base-lane bullish rows; short arm = base-lane bearish rows plus the `short_universe` lane with modes `("broad", "isolated")` | `its.arm_rows`, `measure_intraday_trend.EXTRA_MODES` |
| Production parity | `<MATCH, checked YYYY-MM-DD>` or `<MISMATCH, checked YYYY-MM-DD; partner's answer verbatim>` | V259B-19 Step 2 |

## Stages and pass rule

| Stage | Window | Statistic and verdict | Advances on |
|---|---|---|---|
| −1 | pilot 2018-06-01..2020-12-31, the 10 pilot tickers below | removed / delayed / unchanged / added counts; `refused:zero-diff` when removed, delayed and added are all 0 | `REACHABLE` |
| 0 | fold-train 2018-06-01..2022-12-31 | clause 1's statistic (`acceptance.win_rate_statistic("standardised")`) on TRAIN against `acceptance.mde_paired` at VALIDATION's projected N (`project_target_n`); TRAIN net ΔExpR and the delayed re-pricing printed | `POWERED` (else `UNDERPOWERED`) |
| 1 | fold-train | the frozen cell against the disclosed neighbours on two one-step axes, EMA 8/21 · 9/21 · 9/26 and `CONFIRM_BARS` 1 · 2 · 3, each on net ΔExpR; `plateau_report` with `PLATEAU_TOLERANCE_R` 0.03 R; neighbours are never selectable | `PLATEAU` (else `NO_PLATEAU`) |
| 2 | test years 2021, 2022, 2023 | `gate_win_rate`: ≥ 2 of 3 folds improving, no fold below −1.0 pp, ≥ 30 trades per fold; net ΔExpR per fold printed | `PASS` |
| 3 | VALIDATION 2024-01-01..2025-12-31, one run | v72 as written, with three specifics. Clause 6 is scored on **removed** trades only (`its.removed_mechanism`: removed vs unchanged; delayed in neither group; no filled removed trade → `SKIPPED`). Clause 5 is a session-label permutation: 200 shuffles (`PERMUTATIONS`) of SPY intraday-state labels across sessions, statistic = clause 1's, p = share of permuted ≥ observed. Seed 42 | `PASS` |

An arm that does not advance closes at that stage; the other arm carries on. The one-shot guard refuses Stage 3 once `stage3.json` exists.

**Reported beside Stage 3, never gating:**
- the delayed trades' paired re-pricing (gated r_net − baseline r_net per pair);
- a `week_cluster_bootstrap` interval for clauses 1 and 2;
- gap-day strata: |open − prior close| above the ticker's median gap over the 20 prior sessions;
- sector and beta-bucket strata of held vs retained trades: beta over the 252 sessions before the window start, with at least 60 returns, buckets low < 0.8 ≤ mid ≤ 1.2 < high;
- the 2 × slippage line.

**Ledger verdict mapping:**

| Arm ended at | Ledger verdict |
|---|---|
| Stage 3 `PASS` | `PASS`, with `n`, `exp_r` (4 decimals) and the session-permutation `p` |
| Stage 3 `FAIL` | `FAIL`, with the same three fields |
| Stage −1 `refused:zero-diff` | `UNMEASURABLE` |
| `UNDERPOWERED`, `NO_PLATEAU` or a Stage 2 `FAIL` | `NO-LIFT` (v212: only the shot's FAIL is `FAIL`) |

An arm still open has no verdict row.

## Universe and data

- **Data:** PIT Alpaca store `<pit_root>`, span `<store>` (warm-up from 2016-01-04). Manifest SHA-256: daily `<sha>`, hourly `<sha>`, 15min `<sha>`. Loaded per ticker and year through `training_data.select("alpaca", "pit", until)`. `until` is 2023-12-31 for every stage before VALIDATION and 2025-12-31 for Stage 3.
- **Universe rule:** the watchlist tickers the PIT store holds (`measure_intraday_trend.universe()`), read from the `swingbot_prod_replica` replica topped up on <freeze date>, × all 10 horizons. The `short_universe` lane adds the point-in-time members outside it per date, as live does.
- **TRAIN universe** (until 2023-12-31): n = `<n>`, sha256 `<sha>`. Tickers: `<comma-separated list>`.
- **Stage 3 universe** (until 2025-12-31): n = `<n>`, sha256 `<sha>`. Tickers: `<comma-separated list>`.
- **Pilot (Stage −1):** `<10 tickers>`.
- **Config:** sha256 `<config_sha256>` over every non-sensitive `config.FIELDS` value except the three `INTRADAY_TREND_*` keys (set per arm) and `DATABASE_URL`.

## Run rules

- Every stage is preceded by `python logs/v259-run.py fingerprint logs/v259-fingerprint-check.json`. Its output must equal `docs/superpowers/results/v259/fingerprint.json` byte for byte; any difference stops the run and goes to the partner.
- Checkpoints are per (run, month) under `logs/v259-ckpt/`. A resume with changed code is not a resume.
- Rows files over 50 MB are not committed. Their SHA-256 goes into `docs/superpowers/results/v259/rows/SHA256SUMS`, and the files move to the main checkout's `logs/v259-rows/` at the end.

## Commands

`$P` = this file. Every command runs from the plan's worktree.

```bash
python logs/v259-run.py run --stage -1 --preregistration $P
python logs/v259-run.py run --stage 0 --preregistration $P
python logs/v259-run.py run --stage 1 --preregistration $P
python logs/v259-run.py run --stage 2 --preregistration $P
python logs/v259-run.py run --export-arms <arm> --export-stage 2 --preregistration $P
python scripts/backtest/validate_component.py --stage walkforward --arms docs/superpowers/results/v259/arms-<arm>-stage2.json --bespoke-instrument "hourly intraday cadence (v259)" --title "v259 <arm> arm, Stage 2" --window 2021..2023 --out-json docs/superpowers/results/v259/validate-<arm>-stage2.json
python logs/v259-run.py run --stage 3 --preregistration $P
python logs/v259-run.py run --export-arms <arm> --preregistration $P
python scripts/backtest/validate_component.py --stage validation --arms docs/superpowers/results/v259/arms-<arm>-stage3.json --mechanism-json docs/superpowers/results/v259/mechanism-<arm>-stage3.json --bespoke-instrument "hourly intraday cadence (v259)" --title "v259 <arm> arm, Stage 3" --window 2024-01-01..2025-12-31 --permutation-p <arm p from stage3.json> --out-md docs/superpowers/results/v259/validate-<arm>.md --out-json docs/superpowers/results/v259/validate-<arm>.json
python logs/v259-run.py run --ledger verdict --run-date <run date, UTC> --record <results doc> --append --preregistration $P
```

The run wrapper, `logs/v259-run.py`:

<!-- wrapper-begin -->
<!-- wrapper-end -->

## Multiple testing

Two looks, one per arm (2 arms × 1 frozen cell). Both verdict rows enter the ledger's `ledger_qvalues` BH family. The q-values are printed beside the rows, reported and never gating. The four disclosed neighbours are reported, never selected, and are not looks.

## Not re-run

`REGIME_ALLOW` (v17 P2a, a daily regime gate) and every closed daily regime idea stay closed. This rule defers entries inside the session on SPY's 15-minute trend, a mechanism no closed row covers (`backtest-methodology.md`, "Extension (v259, partner 2026-11-30)"). A failed arm is closed. Reopening needs a mechanism other than "defer new entries while SPY's 15-minute VWAP and EMA trend is confirmed against the direction". A different grid, window, threshold or name is not a new mechanism (spec § 4.4).
````

- [ ] **Step 3: Fill the two verbatim blocks**

Insert the spec sections between the spec-quote markers, and the wrapper between the wrapper markers:

```bash
python - "$P" <<'PY'
import subprocess
import sys
from pathlib import Path

path = Path(sys.argv[1])
spec = "docs/superpowers/specs/2026-11-30-v259-intraday-market-trend-gate-design.md"
sections = ["Section 1 — The intraday trend reader", "Section 2 — The gate",
            "4.1 Intraday replay mode", "4.2 Universe, data and instrument",
            "4.3 The funnel, stage by stage", "4.4 Outcome",
            "4.5 Corrections against the Plan B code brief (2026-12-02)"]
quote = subprocess.run([sys.executable, "scripts/dev/doc_section.py", spec, *sections],
                       capture_output=True, text=True, encoding="utf-8", check=True).stdout
wrapper = Path("logs/v259-run.py").read_text(encoding="utf-8")
text = path.read_text(encoding="utf-8")
text = text.replace("<!-- spec-quote-begin -->\n", "<!-- spec-quote-begin -->\n" + quote.rstrip() + "\n", 1)
text = text.replace("<!-- wrapper-begin -->\n", "<!-- wrapper-begin -->\n```python\n" + wrapper.rstrip() + "\n```\n", 1)
path.write_text(text, encoding="utf-8")
PY
```

Expected: no output and exit 0. `doc_section.py` exits 2 when a heading is not found; `check=True` then raises, and nothing is written.

- [ ] **Step 4: Check the doc**

```bash
python - "$P" <<'PY'
import json, re, sys
text = open(sys.argv[1], encoding="utf-8").read()
outside = re.sub(r"<!-- (spec-quote|wrapper)-begin -->.*?<!-- \1-end -->", "", text, flags=re.S)
runtime = ("<arm>", "<arm p from stage3.json>", "<run date, UTC>", "<results doc>")
left = [m for m in re.findall(r"<[^>\n]+>", outside) if m not in runtime and not m.startswith("<!--")]
f = json.load(open("docs/superpowers/results/v259/fingerprint.json", encoding="utf-8"))
need = [f["universe_train"]["sha256"], f["universe_validation"]["sha256"], f["config_sha256"],
        *f["manifest_sha256"].values(), *f["pilot"]]
quoted = all(h in text for h in ("Section 1 — The intraday trend reader", "4.3 The funnel, stage by stage",
                                 "4.5 Corrections against the Plan B code brief", "def fingerprint() -> dict:"))
print("unfilled", left, "missing", [v for v in need if v not in text], "quoted", quoted)
PY
```

Expected: `unfilled [] missing [] quoted True`. The `<...>` still in the Commands block are run-time arguments, which V259B-22 and V259B-23 supply. The spec quotes and the wrapper keep their own angle brackets, so the check skips both blocks.

- [ ] **Step 5: Commit the doc alone**

```bash
git add "$P"
git commit -m "docs(v259): frozen pre-registration -- two arms, hourly replay, net R, clause 6 on removed (V259B-19b)"
git status --short "$P"
```

Expected: the status line is empty, so the file is tracked and clean.

- [ ] **Step 6: Write the two `OPEN` rows through the producer**

Preview them first, then append:

```bash
python logs/v259-run.py run --ledger open --run-date "$(date -u +%F)" --record "$P" --preregistration "$P"
python logs/v259-run.py run --ledger open --run-date "$(date -u +%F)" --record "$P" --preregistration "$P" --append
tail -2 docs/superpowers/results/preregistration-ledger.jsonl
```

Expected:
- The preview prints two JSON rows, `v259-long-open` and `v259-short-open`, each `"verdict": "OPEN"` with `n`, `exp_r` and `p` null, `"instrument": "v2"` and `"data_source": "alpaca"`, then `BH q=None (reported, never gating)`.
- The append prints the same.
- `tail` shows those two rows.

A `refused:uncommitted-preregistration` means Step 5 did not leave the doc clean.

- [ ] **Step 7: Run the ledger's readers**

```bash
python scripts/dev/testrun.py file tests/backtesting/test_instrument_stats_ledger.py
python scripts/dev/testrun.py file tests/hooks/test_spec_screen_header.py
```

Expected: `0 failed` in both.

- [ ] **Step 8: Commit the rows**

```bash
git add docs/superpowers/results/preregistration-ledger.jsonl
git commit -m "docs(v259): OPEN ledger rows for the long and short arms, before any TRAIN row (V259B-19b)"
```

### Task V259B-20: Stage −1 reachability run (pilot)

**Model:** sonnet — one CLI stage through `backtest-runner`, with fixed preflight and output checks; it reads counts only, never an outcome.

**Files:**
- Create: `docs/superpowers/results/v259/stage-1.json`
- Create: `docs/superpowers/results/v259/rows/` (one `<run tag>.jsonl` per (arm, lane) on the pilot window; files over 50 MB stay uncommitted)
- Create: `docs/superpowers/results/v259/rows/SHA256SUMS`

**Interfaces:**
- Consumes (V259B-19, V259B-19b): `logs/v259-run.py`, `docs/superpowers/results/v259/fingerprint.json` (`pilot`, `universe_train`), the committed pre-registration `$P` and its two `OPEN` rows. (V259B-16, V259B-17b): `--stage -1`, which writes `stage-1.json` = `{"stage": "-1", "arms": {"long": {...}, "short": {...}}, "provenance": {...}}`. Each arm record holds `removed`, `delayed`, `unchanged`, `added`, `status` and `verdict` (`REACHABLE` or `refused:zero-diff`). The provenance holds `universe`, `universe_full`, `universe_count`, `signal_window`, `data_until`, `horizons`, `stamp_refusal`, `smoke` and `git_head`. Smoke runs: `--tickers N --out <scratch>`.
- Produces (V259B-21, V259B-23, V259B-24): `stage-1.json`, plus the pilot rows that V259B-24 cites as census counts.

The rules (spec § 4.3 Stage −1; § 4.5 item 6; Global Constraints "Bespoke instrument", "Long runs", "Checkpoints"; this part's run rules):
- **Counts only.** Stage −1 reports how many trades the gate removed, delayed or left unchanged on the pilot (10 tickers, 2018-06-01..2020-12-31, all 10 horizons). An arm with zero removed, delayed and added is `refused:zero-diff` and closes. Reading the counts reads no outcome.
- **A smoke run first,** in a scratch directory, to time the stage and catch an environment fault before the real run. It never writes to `docs/superpowers/results/v259/` (the producer refuses `--tickers` there). Its stamp records `refused:narrow-universe` and carries on.

- [ ] **Step 1: Preflight**

```bash
P=$(ls docs/superpowers/results/*-v259-preregistration.md); echo "$P"
git status --short
grep -c '"id": "v259-\(long\|short\)-open"' docs/superpowers/results/preregistration-ledger.jsonl
ls docs/superpowers/results/v259/
python logs/v259-run.py fingerprint logs/v259-fingerprint-check.json
cmp logs/v259-fingerprint-check.json docs/superpowers/results/v259/fingerprint.json && echo FROZEN
```

Expected:
- one path;
- an empty status;
- `2`;
- only `fingerprint.json`, so no stage file yet;
- `FROZEN`.

Anything else stops the task. A missing pre-registration or `OPEN` row means V259B-19b is not done. A drifted fingerprint goes to the partner.

- [ ] **Step 2: Smoke run (2 tickers, scratch directory)**

```bash
rm -rf logs/v259-smoke
time python -u logs/v259-run.py run --stage -1 --preregistration "$P" --out logs/v259-smoke --tickers 2
python - <<'PY'
import json
blob = json.load(open("logs/v259-smoke/stage-1.json", encoding="utf-8"))
p = blob["provenance"]
print("smoke", p["smoke"], "refusal", p["stamp_refusal"], "universe", p["universe"])
print({arm: {k: rec.get(k) for k in ("removed", "delayed", "unchanged", "added", "verdict")}
       for arm, rec in blob["arms"].items()})
PY
```

Expected:
- the run prints two lines, `v259 stage -1 long: ...` and `v259 stage -1 short: ...`, and exits 0 or 1;
- `smoke True refusal refused:narrow-universe universe [<the first 2 pilot tickers>]`;
- one dict of counts per arm.

A traceback is an environment fault. Typical ones: a refused DB connection, which means `swing-db` is stopped (`docker start swing-db`); and a missing store file. Fix the environment, never the code, then rerun this step.

Note the `real` time. The pilot runs 10 tickers. The extra lane's reference panel does not scale with the ticker count, so estimate the pilot at about 5 × the smoke time and report the estimate. Then remove the scratch directory:

```bash
rm -rf logs/v259-smoke
```

- [ ] **Step 3: Dispatch the pilot run to `backtest-runner`**

The controller dispatches the `backtest-runner` agent once, from the plan's worktree, with this prompt (fill in the worktree path and `$P`):

```text
Run v259 Stage -1 (pilot) in the worktree <worktree path>. Do not edit any file.
Command, from the worktree root, in the background, logging to a file:
  python -u logs/v259-run.py run --stage -1 --preregistration <P> > logs/v259-stage-1.log 2>&1
It checkpoints each finished month under logs/v259-ckpt/ and prints a percent.
If your run ends before the command exits, say so: the controller dispatches the same
command again, and it resumes ("resuming: n/N units restored").
Return only: the exit code; the two lines starting "v259 stage -1"; the last
"resuming:" line and the last percent line if any; any line containing "refused:" or
"Traceback" with the 5 lines after it; the wall time. Do not interpret the result.
```

Expected return: exit code 0 or 1, and two `v259 stage -1 <arm>: REACHABLE|refused:zero-diff` lines. If the agent reports the command still running when its dispatch ended, dispatch the same prompt again. It resumes from the checkpoints. A resume after a code change is not allowed (this part's run rules).

- [ ] **Step 4: Check the stage file**

```bash
python - <<'PY'
import json
blob = json.load(open("docs/superpowers/results/v259/stage-1.json", encoding="utf-8"))
frozen = json.load(open("docs/superpowers/results/v259/fingerprint.json", encoding="utf-8"))
p = blob["provenance"]
print("stage", blob["stage"], "smoke", p["smoke"], "refusal", p["stamp_refusal"])
print("window", p["signal_window"], "until", p["data_until"], "horizons", len(p["horizons"]))
print("pilot ok", p["universe"] == frozen["pilot"], "full ok", p["universe_full"] == frozen["universe_train"]["tickers"])
for arm, rec in blob["arms"].items():
    print(arm, rec["verdict"], {k: rec[k] for k in ("removed", "delayed", "unchanged", "added")})
PY
```

Expected:
- `stage -1 smoke False refusal None`;
- `window ['2018-06-01', '2020-12-31'] until 2023-12-31 horizons 10`;
- `pilot ok True full ok True`;
- one line per arm.

A `False` on either check means the run did not use the frozen universe. Stop and ask the partner; do not commit.

- [ ] **Step 5: Size check, then commit**

```bash
find docs/superpowers/results/v259/rows -name "*.jsonl" -size +50000k
(cd docs/superpowers/results/v259/rows && sha256sum *.jsonl > SHA256SUMS)
```

The first command lists the rows files over 50 MB, which this part's run rules keep out of git. Stage only the others:

```bash
git add docs/superpowers/results/v259/stage-1.json docs/superpowers/results/v259/rows/SHA256SUMS
find docs/superpowers/results/v259/rows -name "*.jsonl" ! -size +50000k -print0 | xargs -0 -r git add
git status --short docs/superpowers/results/v259
git commit -m "docs(v259): Stage -1 reachability on the pilot -- removed/delayed/unchanged per arm (V259B-20)"
```

Expected: `git status` shows only the files over 50 MB as untracked (`??`), or nothing.

- [ ] **Step 6: Decide the next task**

- At least one arm `REACHABLE` (the run's exit code was 0): go on to V259B-21. A `refused:zero-diff` arm is carried as `CLOSED` from here.
- Both arms `refused:zero-diff` (exit code 1): the funnel ends. Go to V259B-23 Step 7 (verdict rows), then V259B-24.

Report to the controller: both arms' verdicts and counts, the pilot wall time, and the list of uncommitted rows files.

### Task V259B-21: Stage 0 MDE and Stage 1 plateau run (fold-train)

**Model:** sonnet — two CLI stages through `backtest-runner`, each with a fixed preflight and stamp check; the verdicts are computed by the producer, not judged here.

**Files:**
- Create: `docs/superpowers/results/v259/stage0.json`
- Create: `docs/superpowers/results/v259/stage1.json`
- Modify: `docs/superpowers/results/v259/rows/SHA256SUMS` (the fold-train rows and the neighbour rows join it)

**Interfaces:**
- Consumes (V259B-20): `stage-1.json`. (V259B-16b, V259B-17b): `--stage 0`, then `--stage 1`.
  - A Stage 0 arm record holds `verdict` (`POWERED` or `UNDERPOWERED`), `observed_n`, `target_n`, `mde_pp`, `train_effect_pp`, `train_dexpr` and `repricing`.
  - A Stage 1 arm record holds `verdict` (`PLATEAU` or `NO_PLATEAU`), `axes` (two `plateau_report` dicts: `param`, `grid`, `expectancies`, `adopted`, `neighbors`, `is_plateau`) and `selectable: false`.
  - An arm closed earlier is `{"verdict": "CLOSED", "closed_at": ..., "by": ...}`.
  - Also used: `logs/v259-run.py`, `fingerprint.json`, `$P`.
- Produces (V259B-22..V259B-24): `stage0.json`, `stage1.json`, and the fold-train rows (`rows/<tag>.jsonl` for the frozen reader and the four disclosed neighbours).

The rules (spec § 4.3 Stages 0 and 1; § 4.5 item 5; the pre-registration's "Stages and pass rule"):
- **Stage 0:** clause 1's statistic on fold-train (2018-06-01..2022-12-31) against the paired MDE at VALIDATION's projected N. `UNDERPOWERED` closes the arm with its budget intact. The TRAIN net ΔExpR and the delayed re-pricing are printed and never gate.
- **Stage 1:** no selection. The frozen cell (EMA 9/21, `CONFIRM_BARS` 2) is run beside the disclosed neighbours EMA 8/21, 9/26 and `CONFIRM_BARS` 1, 3, on net ΔExpR. An isolated peak fails: a one-step move must stay within `PLATEAU_TOLERANCE_R` 0.03 R. The neighbours are reported and never adopted, even when one scores higher.
- Each stage is its own dispatch. Stage 1 runs only after `stage0.json` is committed. Stage 1 builds four neighbour runs per advancing arm, so it is the longest TRAIN stage.

- [ ] **Step 1: Preflight**

```bash
P=$(ls docs/superpowers/results/*-v259-preregistration.md); echo "$P"
git status --short
ls docs/superpowers/results/v259/
python logs/v259-run.py fingerprint logs/v259-fingerprint-check.json
cmp logs/v259-fingerprint-check.json docs/superpowers/results/v259/fingerprint.json && echo FROZEN
python -c "import json; print({a: r['verdict'] for a, r in json.load(open('docs/superpowers/results/v259/stage-1.json'))['arms'].items()})"
```

Expected:
- one path;
- an empty status;
- `fingerprint.json`, `rows/` and `stage-1.json` (no `stage0.json` yet);
- `FROZEN`;
- at least one arm `REACHABLE`.

Otherwise stop. If both arms are closed, V259B-20 Step 6 sends you to V259B-23 Step 7 instead.

- [ ] **Step 2: Dispatch Stage 0 to `backtest-runner`**

The controller dispatches the `backtest-runner` agent with this prompt (fill in the worktree path and `$P`):

```text
Run v259 Stage 0 (fold-train MDE) in the worktree <worktree path>. Do not edit any file.
Command, from the worktree root, in the background, logging to a file:
  python -u logs/v259-run.py run --stage 0 --preregistration <P> > logs/v259-stage0.log 2>&1
It checkpoints each finished month under logs/v259-ckpt/ and prints a percent.
If your run ends before the command exits, say so: the controller dispatches the same
command again, and it resumes ("resuming: n/N units restored").
Return only: the exit code; the two lines starting "v259 stage 0"; the last
"resuming:" line and the last percent line if any; any line containing "refused:" or
"Traceback" with the 5 lines after it; the wall time. Do not interpret the result.
```

Expected: exit code 0 or 1, and two `v259 stage 0 <arm>: POWERED|UNDERPOWERED|CLOSED` lines. An unfinished dispatch is dispatched again unchanged.

- [ ] **Step 3: Check `stage0.json`**

```bash
python - <<'PY'
import json
blob = json.load(open("docs/superpowers/results/v259/stage0.json", encoding="utf-8"))
frozen = json.load(open("docs/superpowers/results/v259/fingerprint.json", encoding="utf-8"))
p = blob["provenance"]
print("stage", blob["stage"], "smoke", p["smoke"], "refusal", p["stamp_refusal"])
print("window", p["signal_window"], "until", p["data_until"], "horizons", len(p["horizons"]))
print("universe ok", p["universe"] == p["universe_full"] == frozen["universe_train"]["tickers"])
for arm, rec in blob["arms"].items():
    keys = ("observed_n", "target_n", "mde_pp", "train_effect_pp", "train_dexpr")
    print(arm, rec["verdict"], {k: rec.get(k) for k in keys},
          "repricing n", (rec.get("repricing") or {}).get("n"))
PY
```

Expected:
- `stage 0 smoke False refusal None`;
- `window ['2018-06-01', '2022-12-31'] until 2023-12-31 horizons 10`;
- `universe ok True`;
- one line per arm (a `CLOSED` arm prints `None` values).

`universe ok False` stops the task: ask the partner, and do not commit.

- [ ] **Step 4: Commit Stage 0**

```bash
find docs/superpowers/results/v259/rows -name "*.jsonl" -size +50000k
(cd docs/superpowers/results/v259/rows && sha256sum *.jsonl > SHA256SUMS)
git add docs/superpowers/results/v259/stage0.json docs/superpowers/results/v259/rows/SHA256SUMS
find docs/superpowers/results/v259/rows -name "*.jsonl" ! -size +50000k -print0 | xargs -0 -r git add
git commit -m "docs(v259): Stage 0 paired MDE on fold-train, per arm (V259B-21)"
```

If the exit code was 1 (no arm `POWERED`), the funnel ends here. Skip Steps 5–7 and go to V259B-23 Step 7.

- [ ] **Step 5: Dispatch Stage 1 to `backtest-runner`**

Repeat Step 1's fingerprint lines (`FROZEN`), then dispatch the same prompt with `Stage 1 (fold-train plateau, disclosed neighbours)`, `--stage 1`, `logs/v259-stage1.log` and `"v259 stage 1"` in place of the Stage 0 values.

Expected: exit code 0 or 1, and two `v259 stage 1 <arm>: PLATEAU|NO_PLATEAU|CLOSED` lines.

- [ ] **Step 6: Check `stage1.json`**

```bash
python - <<'PY'
import json
blob = json.load(open("docs/superpowers/results/v259/stage1.json", encoding="utf-8"))
frozen = json.load(open("docs/superpowers/results/v259/fingerprint.json", encoding="utf-8"))
p = blob["provenance"]
print("stage", blob["stage"], "refusal", p["stamp_refusal"], "window", p["signal_window"])
print("universe ok", p["universe"] == p["universe_full"] == frozen["universe_train"]["tickers"])
for arm, rec in blob["arms"].items():
    print(arm, rec["verdict"], "selectable", rec.get("selectable"))
    for axis in rec.get("axes", []):
        print("  ", axis["param"], axis["grid"], axis["expectancies"], "adopted", axis["adopted"],
              "plateau", axis["is_plateau"])
PY
```

Expected:
- `stage 1 refusal None window ['2018-06-01', '2022-12-31']`;
- `universe ok True`;
- per open arm: `selectable False`, then two axis lines. Their adopted values are `9/21` and `2`, the frozen cell. Each grid has three entries, with the frozen cell in the middle.

- [ ] **Step 7: Commit Stage 1**

```bash
find docs/superpowers/results/v259/rows -name "*.jsonl" -size +50000k
(cd docs/superpowers/results/v259/rows && sha256sum *.jsonl > SHA256SUMS)
git add docs/superpowers/results/v259/stage1.json docs/superpowers/results/v259/rows/SHA256SUMS
find docs/superpowers/results/v259/rows -name "*.jsonl" ! -size +50000k -print0 | xargs -0 -r git add
git commit -m "docs(v259): Stage 1 plateau over the disclosed neighbours, never selectable (V259B-21)"
```

Then decide:
- An arm `PLATEAU` (exit code 0): go to V259B-22.
- No arm `PLATEAU` (exit code 1): go to V259B-23 Step 7, then V259B-24.

Report to the controller: each arm's Stage 0 numbers, its Stage 1 axes, both verdicts, and the uncommitted rows files.

### Task V259B-22: Stage 2 walk-forward run (2021–2023)

**Model:** sonnet — one CLI stage through `backtest-runner` plus a cross-check through `validate_component`'s own walk-forward reader; both verdicts come from code.

**Files:**
- Create: `docs/superpowers/results/v259/stage2.json`
- Create: `docs/superpowers/results/v259/arms-<arm>-stage2.json` (one per arm that ran Stage 2)
- Create: `docs/superpowers/results/v259/validate-<arm>-stage2.json` (one per arm that ran Stage 2)
- Modify: `docs/superpowers/results/v259/rows/SHA256SUMS`

**Interfaces:**
- Consumes (V259B-21): `stage1.json`. (V259B-16b, V259B-17, V259B-17b): `--stage 2`, which writes `stage2.json`. An arm record holds `verdict` (`PASS` or `FAIL`, from `gate_win_rate`), `folds` (per test year: `test_years`, `delta_win_rate_pp`, `n`, `delta_expectancy_r`) and `repricing`; a closed arm is `CLOSED`. Also `--export-arms <arm> --export-stage 2`, which writes `arms-<arm>-stage2.json` in `validate_component`'s walk-forward shape (`{"folds": [{"test_year", "baseline", "component"}], "v259": {...}, "provenance": {...}}`). Existing: `validate_component.py --stage walkforward --arms --bespoke-instrument --title --window --out-json`, which prints its verdict and exits 0 on `PASS`.
- Produces (V259B-23, V259B-24): `stage2.json`, plus the per-arm cross-check files that V259B-24 cites.

The rules (spec § 4.3 Stage 2; methodology § Funnel stages; this part's run rules):
- **The methodology's rule, unchanged:** ≥ 2 of 3 folds improving, no fold below −1.0 pp, ≥ 30 trades per fold. Test years are 2021, 2022 and 2023, grouped by issue year, net R. The producer's verdict is the record.
- **Cross-check, never a second verdict.** `validate_component --stage walkforward` reads the exported folds through the funnel's own reader (`load_folds`, `_folds_are_well_formed`, `gate_win_rate`) under `--bespoke-instrument`. Its verdict must equal the producer's. A disagreement is a defect in one of the two readers, not a choice. Stop and ask the partner. Re-running Stage 2 never settles it, because the producer refuses once a later stage exists and the code is frozen.
- **No `--instrument` flag.** `validate_component._instrument_gate` accepts only v1, its default, and refuses any other value before it reads a file.

- [ ] **Step 1: Preflight**

```bash
P=$(ls docs/superpowers/results/*-v259-preregistration.md); echo "$P"
git status --short
ls docs/superpowers/results/v259/
python logs/v259-run.py fingerprint logs/v259-fingerprint-check.json
cmp logs/v259-fingerprint-check.json docs/superpowers/results/v259/fingerprint.json && echo FROZEN
python -c "import json; print({a: r['verdict'] for a, r in json.load(open('docs/superpowers/results/v259/stage1.json'))['arms'].items()})"
```

Expected: one path, an empty status, no `stage2.json` yet, `FROZEN`, and at least one arm `PLATEAU`. Otherwise stop.

- [ ] **Step 2: Dispatch Stage 2 to `backtest-runner`**

The controller dispatches the `backtest-runner` agent with this prompt (fill in the worktree path and `$P`):

```text
Run v259 Stage 2 (walk-forward 2021-2023) in the worktree <worktree path>. Do not edit any file.
Command, from the worktree root, in the background, logging to a file:
  python -u logs/v259-run.py run --stage 2 --preregistration <P> > logs/v259-stage2.log 2>&1
It checkpoints each finished month under logs/v259-ckpt/ and prints a percent.
If your run ends before the command exits, say so: the controller dispatches the same
command again, and it resumes ("resuming: n/N units restored").
Return only: the exit code; the two lines starting "v259 stage 2"; the last
"resuming:" line and the last percent line if any; any line containing "refused:" or
"Traceback" with the 5 lines after it; the wall time. Do not interpret the result.
```

Expected: exit code 0 or 1, and two `v259 stage 2 <arm>: PASS|FAIL|CLOSED` lines. An unfinished dispatch is dispatched again unchanged.

- [ ] **Step 3: Check `stage2.json`**

```bash
python - <<'PY'
import json
blob = json.load(open("docs/superpowers/results/v259/stage2.json", encoding="utf-8"))
frozen = json.load(open("docs/superpowers/results/v259/fingerprint.json", encoding="utf-8"))
p = blob["provenance"]
print("stage", blob["stage"], "smoke", p["smoke"], "refusal", p["stamp_refusal"])
print("window", p["signal_window"], "until", p["data_until"], "horizons", len(p["horizons"]))
print("universe ok", p["universe"] == p["universe_full"] == frozen["universe_train"]["tickers"])
for arm, rec in blob["arms"].items():
    print(arm, rec["verdict"])
    for fold in rec.get("folds", []):
        print("  ", fold["test_years"], fold["delta_win_rate_pp"], fold["n"], fold["delta_expectancy_r"])
PY
```

Expected:
- `stage 2 smoke False refusal None`;
- a window inside 2021-01-01..2023-12-31, `until 2023-12-31`, `horizons 10`;
- `universe ok True`;
- per open arm, three fold lines: `2021`, `2022`, `2023`.

`universe ok False` stops the task: ask the partner, and do not commit.

- [ ] **Step 4: Cross-check each arm that ran Stage 2**

For each arm whose Stage 2 verdict is `PASS` or `FAIL` (not `CLOSED`), with `ARM` set to `long` or `short`:

```bash
python logs/v259-run.py run --export-arms "$ARM" --export-stage 2 --preregistration "$P"
python scripts/backtest/validate_component.py --stage walkforward \
  --arms "docs/superpowers/results/v259/arms-$ARM-stage2.json" \
  --bespoke-instrument "hourly intraday cadence (v259)" \
  --title "v259 $ARM arm, Stage 2" --window 2021..2023 \
  --out-json "docs/superpowers/results/v259/validate-$ARM-stage2.json"
echo "exit $?"
python -c "import json, sys; a = sys.argv[1]; print(a, 'producer', json.load(open('docs/superpowers/results/v259/stage2.json'))['arms'][a]['verdict'], 'validate_component', json.load(open(f'docs/superpowers/results/v259/validate-{a}-stage2.json'))['verdict'])" "$ARM"
```

Expected:
- the export prints two `-> ...` paths. The `mechanism-<arm>-stage2.json` it also writes is not used at Stage 2; delete it with `rm docs/superpowers/results/v259/mechanism-$ARM-stage2.json`.
- `validate_component` prints `BESPOKE INSTRUMENT: hourly intraday cadence (v259)`, then `PASS -- stage 2 walkforward win-rate consistency gate` or `FAIL -- ...`, then three fold rows. `exit 0` means `PASS`, `exit 1` means `FAIL`.
- The last line shows the same verdict twice.

A different verdict, or a `REFUSED -- gate_win_rate requires exactly 3 folds` line, stops the task. Report both files to the partner, and do not commit.

- [ ] **Step 5: Commit**

```bash
find docs/superpowers/results/v259/rows -name "*.jsonl" -size +50000k
(cd docs/superpowers/results/v259/rows && sha256sum *.jsonl > SHA256SUMS)
git add docs/superpowers/results/v259/stage2.json docs/superpowers/results/v259/rows/SHA256SUMS
git add docs/superpowers/results/v259/*.json
find docs/superpowers/results/v259/rows -name "*.jsonl" ! -size +50000k -print0 | xargs -0 -r git add
git status --short docs/superpowers/results/v259
git commit -m "docs(v259): Stage 2 walk-forward 2021-2023 per arm, cross-checked by validate_component (V259B-22)"
```

Expected: `git status` shows at most the oversized rows files as untracked. The `*.json` glob covers the stage file, the exported arms and the cross-check files, and leaves `fingerprint.json` unchanged.

- [ ] **Step 6: Decide the next task**

- An arm `PASS` (exit code 0): go to V259B-23, the one Stage 3 run.
- No arm `PASS` (exit code 1): the funnel ends with VALIDATION unspent. Go to V259B-23 Step 7, then V259B-24.

Report to the controller: each arm's folds and verdict, the cross-check verdicts, and the uncommitted rows files.

### Task V259B-23: Stage 3 validation shot, `validate_component`, verdict rows

**Model:** opus — the one budgeted VALIDATION run and the ledger's verdict rows. A slip here spends the shot or writes an append-only row wrong, and neither can be undone.

**Files:**
- Create: `docs/superpowers/results/v259/stage3.json`
- Create: `docs/superpowers/results/v259/arms-<arm>-stage3.json` and `docs/superpowers/results/v259/mechanism-<arm>-stage3.json` (one pair per arm that ran Stage 3)
- Create: `docs/superpowers/results/v259/validate-<arm>.json` and `docs/superpowers/results/v259/validate-<arm>.md` (one pair per arm that ran Stage 3)
- Modify: `docs/superpowers/results/preregistration-ledger.jsonl` (verdict rows `v259-long`, `v259-short`)
- Modify: `docs/superpowers/results/v259/rows/SHA256SUMS`

**Interfaces:**
- Consumes (V259B-22): `stage2.json`. (V259B-16b, V259B-17, V259B-17b):
  - `--stage 3` writes `stage3.json`. An arm record holds `verdict` (`PASS` or `FAIL`), `n`, `exp_r`, `p` (the session-permutation p), `clauses`, `permutation`, `repricing`, `strata`, `week_bootstrap` and `slippage`. A closed arm is `CLOSED`. The producer refuses a second Stage 3 (`refused:shot-spent`).
  - `--export-arms <arm>` writes `arms-<arm>-stage3.json` (`--arms` shape) and `mechanism-<arm>-stage3.json` (exactly the `ClauseResult` fields, v72 clause 6 on removed trades).
  - `--ledger verdict --run-date --record [--append]`.
- Also consumed: `validate_component.py`, as the code accepts it:
  - `_instrument_gate` refuses every `--instrument` but v1, its default, so no `--instrument` is passed. The ledger's `v2` is only the ledger enum value.
  - `--title` and `--window` are required.
  - `--bespoke-instrument` skips only `_stamp_gate` (the producer enforced the stamp itself).
  - `--mechanism-json` goes through `load_clause` and `with_mechanism_clause`, which replace clause 6.
  - `--permutation-p` feeds clause 5.
  - `--resamples` and `--seed` keep their defaults (`BOOTSTRAP_RESAMPLES`, 42), the values the producer used.
- Produces (V259B-24): `stage3.json`, the `validate-<arm>` files, and the two verdict rows with their printed BH q-values. Also the results doc path the rows name as `record`, `docs/superpowers/results/<run date>-v259-intraday-trend-gate.md`, which V259B-24 creates under exactly that name.

The rules (spec § 4.3 Stage 3, § 4.4; Global Constraints "Closed pre-registrations never re-run"; the pre-registration's pass rule and ledger mapping):
- **One run.** Stage 3 runs once, only for an arm that passed Stage 2. A dispatch that ends before `stage3.json` exists is resumed with the same command and unchanged code. A traceback that needs a code fix is not fixed here. Stop and ask the partner, because any change to the code that builds VALIDATION rows is a decision about the spent budget.
- **The producer's Stage 3 verdict is the record.** `validate_component` renders the same v72 gate through the funnel's own code, as the bespoke instrument requires (spec § 4.2). A different overall verdict is a defect, never a choice. Stop and ask the partner. Re-running is never the answer: the producer refuses with `refused:shot-spent`.
- **Verdict rows always.** Step 7 runs even when an earlier stage closed both arms (V259B-20, V259B-21 and V259B-22 send you here). Each row's verdict follows the pre-registration's mapping. Only a Stage 3 `FAIL` is `FAIL`; an earlier close is `NO-LIFT`, or `UNMEASURABLE` after a Stage −1 `refused:zero-diff`. The ledger is append-only, and `append_ledger_row` refuses a duplicate id.

- [ ] **Step 1: Preflight**

```bash
P=$(ls docs/superpowers/results/*-v259-preregistration.md); echo "$P"
git status --short
ls docs/superpowers/results/v259/stage3.json 2>/dev/null || echo "no shot yet"
python logs/v259-run.py fingerprint logs/v259-fingerprint-check.json
cmp logs/v259-fingerprint-check.json docs/superpowers/results/v259/fingerprint.json && echo FROZEN
python -c "import json; print({a: r['verdict'] for a, r in json.load(open('docs/superpowers/results/v259/stage2.json'))['arms'].items()})"
```

Expected: one path, an empty status, `no shot yet`, `FROZEN`, and at least one arm `PASS`. With no arm `PASS`, skip to Step 7.

- [ ] **Step 2: Dispatch the shot to `backtest-runner`**

The controller dispatches the `backtest-runner` agent with this prompt (fill in the worktree path and `$P`):

```text
Run v259 Stage 3 (the one VALIDATION run, 2024-2025) in the worktree <worktree path>. Do not edit any file.
Command, from the worktree root, in the background, logging to a file:
  python -u logs/v259-run.py run --stage 3 --preregistration <P> > logs/v259-stage3.log 2>&1
It checkpoints each finished month under logs/v259-ckpt/ and prints a percent.
If your run ends before the command exits, say so: the controller dispatches the same
command again, and it resumes ("resuming: n/N units restored"). Never start it a second
time after it exited.
Return only: the exit code; the two lines starting "v259 stage 3"; the last
"resuming:" line and the last percent line if any; any line containing "refused:" or
"Traceback" with the 5 lines after it; the wall time. Do not interpret the result.
```

Expected: exit code 0 or 1, and two `v259 stage 3 <arm>: PASS|FAIL|CLOSED` lines. An unfinished dispatch is dispatched again unchanged.

- [ ] **Step 3: Check `stage3.json`**

```bash
python - <<'PY'
import json
blob = json.load(open("docs/superpowers/results/v259/stage3.json", encoding="utf-8"))
frozen = json.load(open("docs/superpowers/results/v259/fingerprint.json", encoding="utf-8"))
p = blob["provenance"]
print("stage", blob["stage"], "smoke", p["smoke"], "refusal", p["stamp_refusal"])
print("window", p["signal_window"], "until", p["data_until"], "horizons", len(p["horizons"]))
print("universe ok", p["universe"] == p["universe_full"] == frozen["universe_validation"]["tickers"])
for arm, rec in blob["arms"].items():
    print(arm, rec["verdict"], "n", rec.get("n"), "exp_r", rec.get("exp_r"), "p", rec.get("p"))
    if rec["verdict"] != "CLOSED":
        print("  repricing", {k: rec["repricing"].get(k) for k in ("n", "mean_delta_r", "unpriced")})
        print("  slippage", rec["slippage"])
PY
```

Expected:
- `stage 3 smoke False refusal None`;
- `window ['2024-01-01', '2025-12-31'] until 2025-12-31 horizons 10`;
- `universe ok True`;
- per arm that ran: its verdict, `n`, `exp_r`, `p`, the re-pricing and the slippage line.

`universe ok False` is reported to the partner before anything else, and nothing is committed until they answer.

- [ ] **Step 4: Export the arms and run `validate_component` for each arm that ran Stage 3**

For each arm whose Stage 3 verdict is `PASS` or `FAIL`, with `ARM` set to `long` or `short`:

```bash
python logs/v259-run.py run --export-arms "$ARM" --preregistration "$P"
PERM_P=$(python -c "import json, sys; print(json.load(open('docs/superpowers/results/v259/stage3.json'))['arms'][sys.argv[1]]['p'])" "$ARM")
python scripts/backtest/validate_component.py --stage validation \
  --arms "docs/superpowers/results/v259/arms-$ARM-stage3.json" \
  --mechanism-json "docs/superpowers/results/v259/mechanism-$ARM-stage3.json" \
  --bespoke-instrument "hourly intraday cadence (v259)" \
  --title "v259 $ARM arm, Stage 3" --window 2024-01-01..2025-12-31 \
  --permutation-p "$PERM_P" \
  --out-md "docs/superpowers/results/v259/validate-$ARM.md" \
  --out-json "docs/superpowers/results/v259/validate-$ARM.json"
echo "exit $?"
```

Expected:
- the export prints `-> .../arms-<arm>-stage3.json` and `-> .../mechanism-<arm>-stage3.json`;
- `validate_component` prints `BESPOKE INSTRUMENT: hourly intraday cadence (v259)`, then the v72 markdown table. Its notes start `BESPOKE INSTRUMENT (not measure_arms.py)`, and clause 6 is the `mechanism` clause read from the file;
- `exit 0` on `PASS`, `exit 1` otherwise.

A `validate_component.py: --instrument ...` refusal means an `--instrument` flag crept in; remove it. Then compare the two verdicts:

```bash
python - "$ARM" <<'PY'
import json, sys
arm = sys.argv[1]
shot = json.load(open("docs/superpowers/results/v259/stage3.json", encoding="utf-8"))["arms"][arm]
vc = json.load(open(f"docs/superpowers/results/v259/validate-{arm}.json", encoding="utf-8"))
print(arm, "producer", shot["verdict"], "validate_component", vc["verdict"])
print("  clauses", [(c["name"], c["verdict"]) for c in vc["clauses"]])
PY
```

Expected: the same verdict twice, with six clauses listed (`win_rate`, `profit_floor`, `geometry`, `volume`, `permutation`, `mechanism`). A different verdict stops the task. Report both files to the partner. Commit nothing, and never run Stage 3 again.

- [ ] **Step 5: Commit the shot**

```bash
find docs/superpowers/results/v259/rows -name "*.jsonl" -size +50000k
(cd docs/superpowers/results/v259/rows && sha256sum *.jsonl > SHA256SUMS)
git add docs/superpowers/results/v259/stage3.json docs/superpowers/results/v259/rows/SHA256SUMS
git add docs/superpowers/results/v259/*.json docs/superpowers/results/v259/*.md
find docs/superpowers/results/v259/rows -name "*.jsonl" ! -size +50000k -print0 | xargs -0 -r git add
git status --short docs/superpowers/results/v259
git commit -m "docs(v259): Stage 3 VALIDATION shot per arm, rendered by validate_component (bespoke instrument) (V259B-23)"
```

Expected: `git status` shows at most the oversized rows files as untracked.

- [ ] **Step 6: Mark the shot spent**

```bash
python logs/v259-run.py run --stage 3 --preregistration "$P"; echo "exit $?"
```

Expected: `refused:shot-spent ...` and a non-zero exit. This proves the guard holds. It builds nothing.

- [ ] **Step 7: Verdict rows (always)**

Name the results doc now. V259B-24 creates it under exactly this name:

```bash
RUN_DATE=$(date -u +%F)
DOC="docs/superpowers/results/$RUN_DATE-v259-intraday-trend-gate.md"
python logs/v259-run.py run --ledger verdict --run-date "$RUN_DATE" --record "$DOC" --preregistration "$P"
```

Expected: two JSON rows, `v259-long` and `v259-short`, each followed by `  BH q=<q or None> (reported, never gating)`. Check each verdict against the latest stage file of its arm:

| Latest record of the arm | Row |
|---|---|
| Stage 3 `PASS` / `FAIL` | `PASS` / `FAIL`, with `n`, `exp_r` (4 decimals) and `p` equal to `stage3.json` |
| `refused:zero-diff` (Stage −1) | `UNMEASURABLE`, `n`/`exp_r`/`p` null |
| `UNDERPOWERED`, `NO_PLATEAU` or Stage 2 `FAIL` | `NO-LIFT`, `n`/`exp_r`/`p` null |

A `ValueError: ... still open` means a stage was skipped. Go back to the task that runs that stage; never write a row by hand. Once both rows match, append them:

```bash
python logs/v259-run.py run --ledger verdict --run-date "$RUN_DATE" --record "$DOC" --preregistration "$P" --append
tail -2 docs/superpowers/results/preregistration-ledger.jsonl
python scripts/dev/testrun.py file tests/backtesting/test_instrument_stats_ledger.py
python scripts/dev/testrun.py file tests/hooks/test_spec_screen_header.py
```

Expected: the same two rows and q lines, `tail` shows them, and `0 failed` in both test files. Keep the printed q lines for V259B-24.

- [ ] **Step 8: Commit the verdict rows**

```bash
git add docs/superpowers/results/preregistration-ledger.jsonl
git commit -m "docs(v259): verdict rows for the long and short arms with BH q-values printed (V259B-23)"
```

Report to the controller: each arm's verdict and where it ended, the Stage 3 numbers if any, the validate_component cross-check, both q-values, `$DOC`, and the uncommitted rows files.

### Task V259B-24: Results doc beside the live readback; plan's last task

**Model:** opus — the written verdict. It must state what was and was not measured, carry the live-book gap beside the replay claim, and close each failed arm in the methodology without overstating it.

**Files:**
- Create: `docs/superpowers/results/<run date>-v259-intraday-trend-gate.md` (exactly the `record` of the `v259-long` / `v259-short` ledger rows from V259B-23 Step 7)
- Modify: `docs/claude/backtest-methodology.md` (§ Closed pre-registrations: one row per arm that did not pass)

**Interfaces:**
- Consumes (V259B-19..V259B-23): `fingerprint.json`, the pre-registration `$P`, `stage-1.json` .. `stage3.json` (whichever exist), `validate-<arm>-stage2.json`, `validate-<arm>.json` / `.md`, the verdict rows and the q lines V259B-23 Step 7 printed, `rows/SHA256SUMS`. Plan A V259-18 / V259-18b: `scripts/reports/intraday_trend_shadow_report.py`, run on production (monitoring, licenses nothing). Precedent layout: `docs/superpowers/results/2026-11-11-v212-confluence-limit-entry.md`.
- Produces: the results doc and the closed rows. Nothing in code reads them. After this task, the controller runs `/panel quant-researcher,quant-engineer,veteran-trader` on the doc, then `/close-out`.

The rules (spec § 4.3, § 4.4, Risks; methodology § Closed pre-registrations; v212 precedent):
- **The verdict per arm, never pooled.** A short result never changes the long decision.
- **A passing arm licenses the partner, not this task.** The partner may set `INTRADAY_TREND_MODE=on` with that direction's boolean true. Nothing here touches `.env`, production or a default.
- **A failed arm is closed.** Reopening needs a mechanism other than "defer new entries while SPY's 15-minute VWAP and EMA trend is confirmed against the direction". A different grid, window, threshold or name is not a new mechanism. An arm closed before Stage 3 is closed "with its budget intact" (VALIDATION unspent), as v191 and v212 were.
- **The live readback sits beside the replay result** (spec § 4.4 "Live-book readback"). The doc states the replay's known gap to live: hourly Alpaca SIP scans against live 5-minute Yahoo scans, so the replay can only under-count holds and releases (spec Risks). The doc also gives the share of off-hours alerts, which are ungated.
- **Stated, not hidden:** delayed trades as paired re-pricing (never clause 6); the non-gating strata, week bootstrap and 2 × slippage line; anything not computed because the funnel ended early.

- [ ] **Step 1: Preflight and the doc's path**

```bash
P=$(ls docs/superpowers/results/*-v259-preregistration.md); echo "$P"
git status --short
DOC=$(python -c "import json; rows = [json.loads(l) for l in open('docs/superpowers/results/preregistration-ledger.jsonl', encoding='utf-8')]; print(next(r['record'] for r in reversed(rows) if r['id'] == 'v259-long'))")
echo "$DOC"; test -e "$DOC" && echo "EXISTS" || echo "new"
ls docs/superpowers/results/v259/
```

Expected:
- one path;
- an empty status;
- `docs/superpowers/results/<run date>-v259-intraday-trend-gate.md`;
- `new`;
- the stage files the funnel reached.

No `v259-long` row means V259B-23 Step 7 is not done.

- [ ] **Step 2: The live readback from production**

Run it read-only through the standing permission. The report prints counts and outcomes, never a `.env` value:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/intraday_trend_shadow_report.py" > logs/v259-readback.txt 2>&1; echo "exit $?"
cat logs/v259-readback.txt
```

Expected: exit 0 and the readback. It shows the would-hold count per direction, the outcomes of would-hold trades against the rest, the share of alerts issued inside the gated window, and the vendor-agreement line. Plan A may not be deployed yet. The output then names a missing file or module. In that case the doc records "live readback not available on <date>: Plan A's shadow is not on production yet" and nothing else. Do not deploy anything here.

- [ ] **Step 3: Print the evidence as tables**

```bash
python - <<'PY' > logs/v259-tables.md
import json
from pathlib import Path

out = Path("docs/superpowers/results/v259")
names = {"-1": "stage-1.json", "0": "stage0.json", "1": "stage1.json", "2": "stage2.json", "3": "stage3.json"}
skip = {"repricing", "strata", "week_bootstrap", "slippage", "clauses", "permutation", "axes", "folds"}
for stage, name in names.items():
    path = out / name
    if not path.exists():
        print(f"## Stage {stage}\n\nNot run: the funnel ended earlier.\n")
        continue
    blob = json.loads(path.read_text(encoding="utf-8"))
    print(f"## Stage {stage}\n")
    for arm, rec in blob["arms"].items():
        flat = {k: v for k, v in rec.items() if k not in skip}
        print(f"**{arm}:** " + ", ".join(f"{k} {v}" for k, v in flat.items()) + "\n")
        for axis in rec.get("axes", []):
            print(f"- {axis['param']}: grid {axis['grid']}, net dExpR {axis['expectancies']}, plateau {axis['is_plateau']}")
        for fold in rec.get("folds", []):
            print(f"- {fold['test_years']}: dWR {fold['delta_win_rate_pp']} pp, n {fold['n']}, dExpR {fold['delta_expectancy_r']}")
        for key in ("repricing", "week_bootstrap", "slippage", "strata", "permutation"):
            if key in rec:
                print(f"- {key}: `{json.dumps(rec[key], sort_keys=True)[:600]}`")
        print()
for path in sorted(out.glob("validate-*.json")):
    vc = json.loads(path.read_text(encoding="utf-8"))
    print(f"**{path.name}:** verdict {vc['verdict']}; "
          + ", ".join(f"{c['name']} {c['verdict']}" for c in vc.get("clauses", [])) + "\n")
for path in sorted(out.rglob("*")):
    if path.is_file():
        print(f"- `{path.relative_to(out).as_posix()}` ({path.stat().st_size} bytes)")
PY
wc -l logs/v259-tables.md
```

Expected: a markdown file with one section per stage (`Not run` for the stages the funnel never reached), the validate_component lines, and the evidence file list with sizes. The doc in Step 4 quotes from it and does not retype numbers.

- [ ] **Step 4: Write the results doc**

Create `$DOC` with these sections, in this order. Fill each from `logs/v259-tables.md`, `logs/v259-readback.txt`, the ledger rows and V259B-23's q lines.

````markdown
# v259 — Intraday market trend gate (defer entries against SPY's 15-minute trend): results

**Spec:** `docs/superpowers/specs/2026-11-30-v259-intraday-market-trend-gate-design.md`.
**Pre-registration record:** `<$P>` (committed `<sha of the V259B-19b doc commit>`; `OPEN` rows in `<sha>`), fingerprint `docs/superpowers/results/v259/fingerprint.json`.
**Plan:** `docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md`.
**Driver:** `scripts/backtest/measure_intraday_trend.py` through `logs/v259-run.py` at `<git_head from the last stage file's provenance>`; bespoke instrument "hourly intraday cadence (v259)"; stage files under `docs/superpowers/results/v259/`.
**Verdict:** long `<ledger verdict>` (`<where it ended>`); short `<ledger verdict>` (`<where it ended>`). `<For a PASS arm: "The partner may set INTRADAY_TREND_MODE=on with INTRADAY_TREND_<LONG|SHORT> true; nothing was changed here." For no PASS: "INTRADAY_TREND_MODE stays shadow.">`

## Frozen before any run
One paragraph pointing to the pre-registration: the reader constants, the rule, the hourly conventions, the net-R frictions, the windows, the universe (n and sha256 for both lists), the PIT manifests, the production parity result, and the two looks.

## Stage −1 (reachability on the pilot, counts only)
## Stage 0 (paired MDE, fold-train)
## Stage 1 (disclosed neighbours, never selectable)
## Stage 2 (walk-forward 2021–2023), with the validate_component cross-check
## Stage 3 (VALIDATION, one run), with the validate_component rendering and its six clauses
Each stage section gives, per arm, the numbers from logs/v259-tables.md. A stage that never ran says why (which arm closed where).

## Disclosures (printed, never gating)
Delayed trades as paired re-pricing (n, mean ΔR, unpriced); the week-cluster bootstrap interval; gap-day strata; sector and beta-bucket strata of held vs retained; the 2 × slippage line. Anything not computed is named as such.

## Live-book readback (monitoring, licenses nothing)
The Step 2 output, or the "not available" line. Then the stated gap: replay = hourly Alpaca SIP scans, live = 5-minute Yahoo scans, so the replay can only under-count holds and releases; off-hours alerts are ungated, and the readback gives their share.

## Prediction
The `Edge: expectancy` claim: entries against SPY's 15-minute trend have lower ExpR than the rest, so holding them back raises pooled ExpR with win rate no lower. Hit, missed or not measured, per arm.

## Multiple testing (reported, never gating)
The two looks and their BH q-values as V259B-23 printed them, and the number of ledger p-values they ran across.

## Panel review
Left for `/panel quant-researcher,quant-engineer,veteran-trader`, which runs on this doc before `/close-out`.

## Evidence files
The file list with sizes from logs/v259-tables.md. For every rows file over 50 MB: its SHA-256 from rows/SHA256SUMS and "kept in the main checkout's logs/v259-rows/, not in git".

## What follows
Per arm: PASS → the partner's call on INTRADAY_TREND_MODE=on for that direction (a separate production change through mirror-prod). FAIL or an earlier close → closed, row in backtest-methodology.md § Closed pre-registrations. Spec Risks: a queue for released setups is a follow-on spec only if removed dominates delayed in Stage −1 and Stage 3; state whether it does.
````

The six section bodies written as instructions above are replaced by prose and numbers. The headings stay. Before Step 5, no `<...>` remains outside the code fences.

- [ ] **Step 5: Close each arm that did not pass**

For each arm whose ledger verdict is not `PASS`, add one row to the end of the table in `docs/claude/backtest-methodology.md` § Closed pre-registrations. Use the table's three columns:

```text
| Intraday SPY-trend deferral, <LONG|SHORT> arm — hold new <LONG|SHORT> entries while SPY's 15-minute VWAP and EMA 9/21 trend is confirmed <DOWN|UP> (2 closed bars), re-issue at a later hourly scan; hourly replay, net R, clause 6 on removed trades, session-label clause 5 (v259) | **<FAIL at Stage 3 | NO-LIFT: UNDERPOWERED at Stage 0 | NO-LIFT: NO_PLATEAU at Stage 1 | NO-LIFT: Stage 2 FAIL | UNMEASURABLE: refused:zero-diff at Stage −1><, budget intact when Stage 3 never ran>.** <window and universe n; the deciding numbers from the stage that closed it; removed / delayed / unchanged counts; BH q>. Reopening needs a mechanism other than "defer new entries while SPY's 15-minute VWAP and EMA trend is confirmed against the direction". A different grid, window, threshold or name is not a new mechanism. | `results/<run date>-v259-intraday-trend-gate.md`, `results/<freeze date>-v259-preregistration.md` |
```

A passing arm gets no row.

- [ ] **Step 6: Keep the oversized rows files**

```bash
MAIN=$(cd "$(git rev-parse --git-common-dir)/.." && pwd)
BIG=$(find docs/superpowers/results/v259/rows -name "*.jsonl" -size +50000k)
echo "${BIG:-none}"
if [ -n "$BIG" ]; then
  mkdir -p "$MAIN/logs/v259-rows"
  cp $BIG "$MAIN/logs/v259-rows/"
  (cd docs/superpowers/results/v259/rows && grep -F -e "$(basename -a $BIG)" SHA256SUMS) > logs/v259-big.sha
  (cd "$MAIN/logs/v259-rows" && sha256sum -c -) < logs/v259-big.sha
fi
```

Expected: `none`, or the oversized files, each followed later by an `OK` line. The check runs against the committed `SHA256SUMS`, so a copy that differs from the file the stages read fails. The main checkout's `logs/` is git-ignored, so the copies outlive the worktree's removal at `/close-out`.

- [ ] **Step 7: Check and commit**

```bash
python - "$DOC" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
body = re.sub(r"```.*?```", "", text, flags=re.S)
print("unfilled", re.findall(r"<[^>\n]+>", body))
print("sections", [h for h in ("## Stage 3", "## Live-book readback", "## Multiple testing", "## What follows") if h not in text])
PY
grep -c "(v259) |" docs/claude/backtest-methodology.md
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
```

Expected:
- `unfilled []` and `sections []`;
- the count of arms that did not pass;
- `0 failed`.

Then commit in two scoped commits:

```bash
git add "$DOC"
git commit -m "docs(v259): intraday trend gate results -- per-arm verdicts beside the live readback (V259B-24)"
git add docs/claude/backtest-methodology.md
git commit -m "docs(v259): closed pre-registration rows for the arms that did not pass (V259B-24)"
```

If every arm passed, the second commit has nothing to add; skip it. This is the plan's last task. Report the verdicts, `$DOC` and the closed rows to the controller. The controller then runs `/panel` on the doc and `/close-out`.

