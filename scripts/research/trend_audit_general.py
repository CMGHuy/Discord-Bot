"""v270 Part 1: the general (daily SPY) trend audit, staged and checkpointed.

    python scripts/research/trend_audit_general.py [--cache-dir DIR] [--work-dir DIR] {stage0,stage1,stage2,stage3,family}

DESCRIBES DETECTORS, NOT A STRATEGY: it moves no gate and selects no entry. It
reads the hash-pinned data/backtest_cache_regime/ (scripts/data/fetch_regime_data.py)
cut at 2023-12-31 and refuses to run when a CSV's SHA-256 differs from the
manifest or from the hashes recorded at its first run. Each stage writes
stage<N>.json and stage<N>.md and refuses to run until the previous stage's
JSON is ok; Stage 0 (inputs, coverage, G0 parity with v244, 2008 episodes,
perturbation) is the audit's stop rule.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "data")]

import fetch_regime_data as frd  # noqa: E402
from scripts.research import regime_base_rates as rbr  # noqa: E402
from swingbot.core.backtesting import trend_audit as ta  # noqa: E402
from swingbot.core.backtesting.trend_audit import general_detectors as gd  # noqa: E402
from swingbot.core.backtesting.trend_audit import lookahead as la  # noqa: E402
from swingbot.core.backtesting.trend_audit import sessions as tas  # noqa: E402
from swingbot.core.market import bear_regime as br  # noqa: E402
from swingbot.core.market import regime_episodes as ep  # noqa: E402

WORK_DIR = ROOT / "data" / "research" / "v270" / "general"
CUTS = 12
MAX_LINES = 20
V244_DIR = "v244"
WINDOW_2008 = (dt.date(2007, 6, 1), dt.date(2009, 6, 30))
YEAR_2008 = (dt.date(2008, 1, 1), dt.date(2008, 12, 31))
DOWN_KEYS = (ep.BEAR_KEY, ep.CORRECTION_KEY, ep.CORRECTION_STRESS_KEY)
CORRECTION_KEYS = (ep.CORRECTION_KEY, ep.CORRECTION_STRESS_KEY)
SERIES = (("SPY", br.SPY), ("^VIX", br.VIX))


# ---------------------------------------------------------------- inputs

def load_inputs(cache_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    spy, vix = rbr.load_cache(Path(cache_dir))
    cut = pd.Timestamp(ta.END)
    return spy.loc[:cut], vix.loc[:cut]


def sessions_of(spy: pd.DataFrame) -> pd.DatetimeIndex:
    """v244's labelled range: every D scored by a detector."""
    return spy.index[br.MIN_BARS:]


# ---------------------------------------------------------------- outputs

def _jsonable(value):
    if isinstance(value, (dt.date, dt.datetime, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"{type(value).__name__} is not JSON serialisable")


def native(obj) -> object:
    return json.loads(json.dumps(obj, default=_jsonable))


def _cell(value) -> str:
    return "n/a" if value is None else str(value)


def md_table(header: Sequence[str], rows: Sequence[Sequence]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return [*lines, ""]


def write_outputs(work_dir: Path, stage: int, payload: dict, markdown: str) -> None:
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / f"stage{stage}.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    (work_dir / f"stage{stage}.md").write_text(markdown, encoding="utf-8", newline="\n")


def _refuse(reason: str):
    print(f"error: {reason}", file=sys.stderr)
    raise SystemExit(2)


def require_ok(work_dir: Path, stage: int) -> dict:
    path = Path(work_dir) / f"stage{stage}.json"
    if not path.is_file():
        return _refuse(f"stage {stage} has not run: {path} is missing")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("ok") is not True:
        return _refuse(f"stage {stage} is not ok: "
                       + "; ".join(payload.get("problems") or ["no reason recorded"]))
    return payload


# ---------------------------------------------------------------- episodes

def _as_tuple(e: ep.Episode) -> tuple:
    return (e.key, e.start.isoformat(), e.end.isoformat(), e.sessions)


def episode_diff(want: Sequence[ep.Episode], got: Sequence[ep.Episode]) -> list[str]:
    out = [f"count {len(want)} != {len(got)}"] if len(want) != len(got) else []
    for i, (a, b) in enumerate(zip(want, got)):
        if _as_tuple(a) != _as_tuple(b):
            out.append(f"#{i}: v244 {_as_tuple(a)} != g0 {_as_tuple(b)}")
    return out


def _overlaps(e: ep.Episode, lo: dt.date, hi: dt.date) -> bool:
    return e.start <= hi and e.end >= lo


def reading_2008(eps: Sequence[ep.Episode], *, has_2008: bool) -> str:
    if not has_2008:
        return "not in frame"
    down = [e for e in eps if e.key in DOWN_KEYS and _overlaps(e, *YEAR_2008)]
    if not down:
        return "detector miss"
    if any(e.key in CORRECTION_KEYS and e.start.year == 2008 for e in down):
        return "correction confirmed in 2008"
    return "reporting artifact"


# ---------------------------------------------------------------- stage 0 checks

def _window_problems(days: pd.DatetimeIndex) -> list[str]:
    if not len(days):
        return [f"no session to label: fewer than {br.MIN_BARS + 1} SPY bars"]
    first = days[0].date()
    if first != ta.GENERAL_START:
        return [f"first labelled session {first.isoformat()} is not {ta.GENERAL_START.isoformat()}"]
    return []


def _close_counts(frame: pd.DataFrame) -> dict[dt.date, int]:
    present = frame.index[pd.to_numeric(frame["Close"], errors="coerce").notna().to_numpy()]
    return {ts.date(): 1 for ts in present}


def _coverage(spy: pd.DataFrame, vix: pd.DataFrame) -> tuple[list[dict], list[str]]:
    days = list(spy.index.date)
    rows, problems = [], []
    for name, frame in (("SPY", spy), ("^VIX", vix)):
        years = tas.coverage(days, _close_counts(frame))
        rows += [{"series": name, **row.to_dict()} for row in years]
        problems += [f"{name} {line}" for line in tas.coverage_stops(years)]
    return rows, problems


def _g0_parity(spy, vix, work_dir: Path) -> tuple[dict, list[ep.Episode]]:
    v244 = rbr.episodes(rbr.labelled(spy, vix, work_dir / V244_DIR))
    lines = episode_diff(v244, gd.g0_episodes(gd.g0_keys(spy, vix)))
    return {"episodes": len(v244), "mismatch_count": len(lines),
            "mismatches": lines[:MAX_LINES]}, v244


def _parity_problems(parity: dict) -> list[str]:
    if not parity["mismatch_count"]:
        return []
    return [f"G0 parity: {parity['mismatch_count']} mismatches (first: {parity['mismatches'][0]})"]


def _episodes_2008(v244: list[ep.Episode], spy: pd.DataFrame) -> dict:
    lo, hi = WINDOW_2008
    named = [row for row in rbr.named_rows(rbr.correction_spells(v244)) if row["year"] == 2008]
    return {"window": [lo.isoformat(), hi.isoformat()],
            "episodes": [{"key": e.key, "start": e.start, "end": e.end, "sessions": e.sessions}
                         for e in v244 if _overlaps(e, lo, hi)],
            "named_2008": named,
            "reading": reading_2008(v244, has_2008=bool((spy.index.year == 2008).any()))}


def _problems_2008(block: dict) -> list[str]:
    if block["reading"] == "detector miss":
        return ["2008: no BEAR or CORRECTION episode overlaps 2008"]
    return []


def _lookahead(spy: pd.DataFrame, vix: pd.DataFrame) -> dict[str, list[str]]:
    try:
        cuts = la.general_cuts(spy.index, CUTS)
    except ValueError as exc:
        return {det: [f"no cuts: {exc}"] for det in gd.GENERAL_DETECTORS}
    return {det: la.general_failures(det, spy, vix, cuts) for det in gd.GENERAL_DETECTORS}


def _hashes(work_dir: Path) -> dict:
    path = Path(work_dir) / rbr.HASHES
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _inputs(spy: pd.DataFrame, vix: pd.DataFrame, work_dir: Path) -> dict:
    hashes = _hashes(work_dir)
    out = {}
    for (name, symbol), frame in zip(SERIES, (spy, vix)):
        out[name] = {"sha256": hashes.get(symbol), "rows": len(frame),
                     "first": frame.index[0].date() if len(frame) else None,
                     "last": frame.index[-1].date() if len(frame) else None}
    return out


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


# ---------------------------------------------------------------- stage 0 report

def _md_inputs(p: dict) -> list[str]:
    rows = [[name, v["sha256"], v["rows"], v["first"], v["last"]] for name, v in p["inputs"].items()]
    return ["## Inputs", "", *md_table(["Series", "SHA-256", "Rows", "First", "Last"], rows)]


def _md_coverage(p: dict) -> list[str]:
    rows = [[r["series"], r["year"], r["expected"], r["present"], len(r["missing"]),
             ", ".join(r["missing"][:5]) or "none"] for r in p["coverage"]]
    return ["## Coverage", "",
            *md_table(["Series", "Year", "Expected", "Present", "Missing", "First missing"], rows)]


def _md_parity(p: dict) -> list[str]:
    par = p["g0_parity"]
    lines = ["## G0 parity", "", f"v244 episodes: {par['episodes']}; "
             f"mismatches: {par['mismatch_count']}", ""]
    return lines + [f"- {line}" for line in par["mismatches"]] + ([""] if par["mismatches"] else [])


def _md_2008(p: dict) -> list[str]:
    block = p["episodes_2008"]
    lo, hi = block["window"]
    eps = [[e["key"], e["start"], e["end"], e["sessions"]] for e in block["episodes"]]
    named = [[r["year"], r["expected"], r.get("start"), r.get("sessions"), r.get("outcome"),
              r.get("switch")] for r in block["named_2008"]]
    return [f"## Episodes {lo[:7]} .. {hi[:7]}", "", f"Reading: {block['reading']}", "",
            *md_table(["Key", "Start", "End", "Sessions"], eps),
            *md_table(["Year", "Expected", "Start", "Sessions", "Outcome", "Switch"], named)]


def _md_lookahead(p: dict) -> list[str]:
    rows = [[det, len(lines), lines[0] if lines else "none"] for det, lines in p["lookahead"].items()]
    return ["## Lookahead", "", *md_table(["Detector", "Failures", "First"], rows)]


def _md_problems(p: dict) -> list[str]:
    return ["## Problems", "", *([f"- {x}" for x in p["problems"]] or ["none"]), ""]


def stage0_markdown(payload: dict) -> str:
    lines = ["# v270 general audit, Stage 0", "", f"ok: {payload['ok']}; "
             f"first labelled session: {_cell(payload['first_label'])}", ""]
    for part in (_md_inputs, _md_coverage, _md_parity, _md_2008, _md_lookahead, _md_problems):
        lines += part(payload)
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

_RUNNERS: dict = {"stage0": lambda spy, vix, args: stage0(spy, vix, args.work_dir)}
_OFFLINE: dict = {}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache-dir", type=Path, default=frd.CACHE_DIR)
    parser.add_argument("--work-dir", type=Path, default=WORK_DIR)
    sub = parser.add_subparsers(dest="stage", required=True)
    for name in (*_RUNNERS, *_OFFLINE):
        sub.add_parser(name)
    return parser


def exit_code(payload: dict) -> int:
    return 0 if payload.get("ok") is True else 2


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


if __name__ == "__main__":
    sys.exit(main())
