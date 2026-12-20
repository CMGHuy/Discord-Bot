"""v270 Part 1: the general (daily SPY) trend audit, staged and checkpointed.

    python scripts/research/trend_audit_general.py [--cache-dir DIR] [--work-dir DIR] {stage0,stage1,stage2,stage3,family}
        ... stage3 [--trades PATH]
        ... family --intraday-dir DIR [--out-dir DIR]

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
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "data")]

import fetch_regime_data as frd  # noqa: E402
from scripts.research import regime_base_rates as rbr  # noqa: E402
from swingbot.core.backtesting import trend_audit as ta  # noqa: E402
from scripts.reports.reconcile.checkpoint import JsonlCheckpoint  # noqa: E402
from swingbot.core.backtesting.trend_audit import family as fam  # noqa: E402
from swingbot.core.backtesting.trend_audit import fingerprint as fp  # noqa: E402
from swingbot.core.backtesting.trend_audit import forecast as fc  # noqa: E402
from swingbot.core.backtesting.trend_audit import general_detectors as gd  # noqa: E402
from swingbot.core.backtesting.trend_audit import general_metrics as gm  # noqa: E402
from swingbot.core.backtesting.trend_audit import general_truth as gt  # noqa: E402
from swingbot.core.backtesting.trend_audit import lookahead as la  # noqa: E402
from swingbot.core.backtesting.trend_audit import peaks  # noqa: E402
from swingbot.core.backtesting.trend_audit import sessions as tas  # noqa: E402
from swingbot.core.backtesting.trend_audit import states  # noqa: E402
from swingbot.core.backtesting.trend_audit import trade_split as ts  # noqa: E402
from swingbot.core.backtesting.trend_audit import zigzag as zz  # noqa: E402
from swingbot.core.market import bear_regime as br  # noqa: E402
from swingbot.core.market import intraday_trend as it  # noqa: E402
from swingbot.core.market import regime_episodes as ep  # noqa: E402
from swingbot.core.market import session  # noqa: E402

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


def _write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _json_text(payload: dict) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def write_outputs(work_dir: Path, stage: int, payload: dict, markdown: str) -> None:
    work_dir = Path(work_dir)
    _write_text(work_dir / f"stage{stage}.json", _json_text(payload))
    _write_text(work_dir / f"stage{stage}.md", markdown)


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


# ---------------------------------------------------------------- Stage 1

RAW_CHECKPOINT = "raw_labels.jsonl"
# Every project module general_detectors reaches through its imports, so editing any
# of them (a constant, a raw rule, the state strings in intraday_trend) changes the
# fingerprint. A test walks the imports and fails when a new one is missing here.
RAW_MODULES = (gd, peaks, states, it, session, br, ep)
# swingbot.config: session reads only the quiet-hours bounds from it, which no raw
# label uses; hashing the whole settings schema would recompute on every config edit.
RAW_EXEMPT = ("swingbot.config",)
_SCALARS = (str, int, float, bool, type(None))


def raw_fingerprint() -> str:
    """Fingerprint of the code behind raw labels; a row stamped otherwise is recomputed."""
    return fp.code_fingerprint(RAW_MODULES)


def _check_complete(det: str, series: pd.Series) -> None:
    missing = series.index[series.isna()]
    if len(missing):
        raise ValueError(f"{det} has no raw label for {len(missing)} session(s), "
                         f"first {missing[0].date().isoformat()}")


def _assemble(rows: Sequence[dict], days: pd.DatetimeIndex) -> dict[str, pd.Series]:
    """Rows -> one object series per detector, reindexed exactly onto ``days``;
    a session without a label raises rather than reading as NaN."""
    parts: dict[str, list[pd.Series]] = {det: [] for det in gd.GENERAL_DETECTORS}
    for row in rows:
        parts[row["det"]].append(pd.Series(row["v"], index=pd.DatetimeIndex(row["d"]), dtype=object))
    out = {}
    for det in gd.GENERAL_DETECTORS:
        joined = pd.concat(parts[det]) if parts[det] else pd.Series([], dtype=object)
        out[det] = joined.sort_index().reindex(days).astype(object).rename(det)
        _check_complete(det, out[det])
    return out


def _current_rows(checkpoint: JsonlCheckpoint, stamp: str) -> dict[str, dict]:
    """Latest row per unit, keeping only rows stamped with ``stamp``."""
    return {row["unit"]: row for row in checkpoint.rows() if row.get("fp") == stamp}


def raw_labels_checkpointed(spy, vix, work_dir: Path) -> dict[str, pd.Series]:
    """Raw labels per detector, one checkpointed unit per detector x calendar year.

    A unit is reused only when its row carries ``raw_fingerprint()``; a row from
    other detector code is recomputed and the new row supersedes it."""
    days = sessions_of(spy)
    years = sorted({ts.year for ts in days})
    units = [(det, year) for det in gd.GENERAL_DETECTORS for year in years]
    checkpoint = JsonlCheckpoint(Path(work_dir) / RAW_CHECKPOINT)
    stamp = raw_fingerprint()
    done = set(_current_rows(checkpoint, stamp))
    for n, (det, year) in enumerate(units, start=1):
        key = f"{det}:{year}"
        if key in done:
            continue
        raw = gd.raw_labels(det, spy, vix, sessions=days[days.year == year])
        checkpoint.append(key, {"unit": key, "det": det, "fp": stamp,
                                "d": [ts.date().isoformat() for ts in raw.index],
                                "v": [str(v) for v in raw.tolist()]})
        print(f"raw {key} ({n}/{len(units)}, {100 * n // len(units)}%)", flush=True)
    return _assemble(list(_current_rows(checkpoint, stamp).values()), days)


def confirmed_states(spy, vix, work_dir: Path, names: Sequence[str]) -> dict[str, pd.Series]:
    raw = raw_labels_checkpointed(spy, vix, work_dir)
    return {det: gd.confirmed(det, raw[det]) for det in names}


def gate_table(results: Mapping[str, object], *, baseline: str, reference: Sequence[str],
               gated: Sequence[str], judge) -> dict[str, dict]:
    gate = {baseline: {"status": "baseline", "reasons": []}}
    gate.update({det: {"status": "reference", "reasons": []} for det in reference})
    for det in gated:
        ok, reasons = judge(results[det], results[baseline])
        gate[det] = {"status": "pass" if ok else "fail", "reasons": list(reasons)}
    return gate


def passers_of(gate: Mapping[str, dict], gated: Sequence[str]) -> list[str]:
    return [det for det in gated if gate[det]["status"] == "pass"]


def _flat_cell(value) -> str:
    return f"{value:.4g}" if isinstance(value, float) else _cell(value)


def flat_table(by_detector: Mapping[str, Mapping]) -> list[str]:
    """Scalars as columns (first-seen order), nested values as bullets below."""
    columns: list[str] = []
    for values in by_detector.values():
        columns += [k for k, v in values.items() if isinstance(v, _SCALARS) and k not in columns]
    rows = [[det, *(_flat_cell(values.get(k)) for k in columns)] for det, values in by_detector.items()]
    bullets = [f"- {det} {k}: {json.dumps(v, sort_keys=True)}" for det, values in by_detector.items()
               for k, v in values.items() if not isinstance(v, _SCALARS)]
    return [*md_table(["Detector", *columns], rows), *bullets, ""]


def gate_lines(gate: Mapping[str, dict]) -> list[str]:
    return md_table(["Detector", "Status", "Reasons"],
                    [[det, g["status"], "; ".join(g["reasons"]) or "-"] for det, g in gate.items()])


def _truth(closes: pd.Series) -> dict[str, tuple[list, list]]:
    """anchor -> (all episodes, scored episodes)."""
    out = {}
    for anchor in ("rearm", "ath"):
        every = gt.drawdown_episodes(closes, anchor=anchor)
        out[anchor] = (every, gt.scored_episodes(every, ta.GENERAL_START, ta.END))
    return out


def _scores(by_det: Mapping[str, pd.Series], closes: pd.Series, swings: pd.DataFrame,
            episodes: tuple[list, list]) -> dict[str, object]:
    every, scored = episodes
    return {det: gm.score_general(det, st, scored, closes, swings, has_up=gd.HAS_UP[det],
                                  all_episodes=every) for det, st in by_det.items()}


def stage1(spy: pd.DataFrame, vix: pd.DataFrame, work_dir: Path) -> dict:
    require_ok(work_dir, 0)
    days = sessions_of(spy)
    closes = spy["Close"]
    by_det = confirmed_states(spy, vix, work_dir, gd.GENERAL_DETECTORS)
    truth = _truth(closes)
    swings = zz.general_swings(closes).loc[days]
    scores = _scores(by_det, closes, swings, truth["rearm"])
    ath_scores = _scores(by_det, closes, swings, truth["ath"])
    gate = gate_table(scores, baseline="G0", reference=("G2",), gated=gd.GATED_GENERAL,
                      judge=gm.stage1_general_gate)
    payload = native({
        "ok": True, "problems": [],
        "truth": {"rearm": [e.to_dict() for e in truth["rearm"][0]],
                  "ath": [e.to_dict() for e in truth["ath"][0]],
                  "scored_rearm": len(truth["rearm"][1]), "scored_ath": len(truth["ath"][1])},
        "scores": {det: s.to_dict() for det, s in scores.items()},
        "ath_scores": {det: s.to_dict() for det, s in ath_scores.items()},
        "gate": gate, "passers": passers_of(gate, gd.GATED_GENERAL),
        "unknown": {det: int((st == states.UNKNOWN).sum()) for det, st in by_det.items()},
    })
    write_outputs(work_dir, 1, payload, stage1_markdown(payload))
    return payload


def _truth_row(e: dict) -> list:
    return [e["kind"], e["peak"], e["trough"], e["end"] or "open", _flat_cell(e["depth"]),
            e["sessions"]]


def stage1_markdown(payload: dict) -> str:
    truth = payload["truth"]
    return "\n".join([
        "# v270 general audit, Stage 1", "",
        f"passers: {', '.join(payload['passers']) or 'none'}; scored episodes: "
        f"{truth['scored_rearm']} re-arm, {truth['scored_ath']} ATH", "",
        "## Truth episodes (re-arm)", "",
        *md_table(["Kind", "Peak", "Trough", "End", "Depth", "Sessions"],
                  [_truth_row(e) for e in truth["rearm"]]),
        "## Scores", "", *flat_table(payload["scores"]),
        "## ATH sensitivity (descriptive)", "", *flat_table(payload["ath_scores"]),
        "## Gate", "", *gate_lines(payload["gate"]),
        "## UNKNOWN sessions", "",
        *md_table(["Detector", "UNKNOWN sessions"], list(payload["unknown"].items())),
    ])


# ---------------------------------------------------------------- Stages 2-3

DIRECTIONS = ("bullish", "bearish")
GATED_DIRECTION = "bullish"
NO_STAGE1_PASSER = "no Stage-1 passer: the general chain ends at Stage 1"
NOT_RUN = "not run: no Stage-2 passer"


def comparisons(part: str, stage: int, results: Mapping[str, Mapping]) -> tuple[list[dict], list[str]]:
    """One family comparison per detector; a detector without a p is listed untested."""
    found, untested = [], []
    for det, result in results.items():
        cid = fam.comparison_id(part, stage, det)
        if result.get("p") is None:
            untested.append(cid)
        else:
            found.append({"id": cid, "p": result["p"]})
    return found, untested


def _names(baseline: str, reference: Sequence[str], passers: Sequence[str]) -> list[str]:
    return list(dict.fromkeys([baseline, *reference, *passers]))


def _comparisons_block(part: str, stage: int, by_det: Mapping[str, Mapping],
                       passers: Sequence[str]) -> dict:
    found, untested = comparisons(part, stage, {det: by_det[det] for det in passers})
    return {"comparisons": found, "untested": untested}


def forecast_payload(part: str, states: Mapping[str, pd.Series], *, baseline: str,
                     reference: Sequence[str], passers: Sequence[str], fwd: pd.Series,
                     blocks: pd.Series, has_up: Mapping[str, bool]) -> dict:
    """Stage 2 for one part: forecast every name, gate the passers on stage2_gate."""
    results = {det: fc.forecast(det, states[det], states[baseline], fwd, blocks,
                                has_up=has_up[det], baseline_has_up=has_up[baseline])
               for det in _names(baseline, reference, passers)}
    gate = gate_table(results, baseline=baseline, reference=reference, gated=passers,
                      judge=lambda r, _base: fc.stage2_gate(r))
    dicts = {det: r.to_dict() for det, r in results.items()}
    return native({"results": dicts, "gate": gate, "passers": passers_of(gate, passers),
                   **_comparisons_block(part, 2, dicts, passers)})


def _pre_q(gate: dict, passers: Sequence[str]) -> tuple[dict, list[str]]:
    """Rename the gate's "pass" to "pre-q pass": q only exists once family pools the parts."""
    passed = passers_of(gate, passers)
    for det in passed:
        gate[det]["status"] = "pre-q pass"
    return gate, passed


def split_payload(part: str, states: Mapping[str, pd.Series], *, baseline: str,
                  reference: Sequence[str], passers: Sequence[str], rows: Sequence[dict],
                  time_field: str, r_field: str) -> dict:
    """Stage 3 for one part: split trades by state; the bullish side is gated before q."""
    names = _names(baseline, reference, passers)
    tagged = {det: ts.tag(rows, states[det], time_field=time_field, r_field=r_field)
              for det in names}
    results = {det: {d: ts.split(det, tagged[det], d) for d in DIRECTIONS} for det in names}
    gated = {det: by_dir[GATED_DIRECTION] for det, by_dir in results.items()}
    gate = gate_table(gated, baseline=baseline, reference=reference, gated=passers,
                      judge=lambda r, b: ts.stage3_gate(r, b, 0.0))
    gate, passed = _pre_q(gate, passers)
    dicts = {det: {d: r.to_dict() for d, r in by_dir.items()} for det, by_dir in results.items()}
    bullish = {det: by_dir[GATED_DIRECTION] for det, by_dir in dicts.items()}
    return native({"results": dicts, "gate": gate, "passers": passed,
                   **_comparisons_block(part, 3, bullish, passers)})


def _comparison_lines(payload: dict) -> list[str]:
    rows = [[c["id"], _flat_cell(c["p"])] for c in payload["comparisons"]]
    untested = [f"- untested (no p): {cid}" for cid in payload.get("untested", [])]
    return [*md_table(["Id", "p"], rows), *untested, ""]


def stage2(spy: pd.DataFrame, vix: pd.DataFrame, work_dir: Path) -> dict:
    s1 = require_ok(work_dir, 1)
    passers = list(s1["passers"])
    st = confirmed_states(spy, vix, work_dir, _names("G0", ("G2",), passers))
    body = forecast_payload("general", st, baseline="G0", reference=("G2",), passers=passers,
                            fwd=fc.general_forward(spy["Close"]),
                            blocks=fc.general_blocks(spy.index), has_up=gd.HAS_UP)
    notes = [] if passers else [NO_STAGE1_PASSER]
    payload = native({"ok": True, "problems": [], **body, **({"notes": notes} if notes else {})})
    write_outputs(work_dir, 2, payload, stage2_markdown(payload))
    return payload


def stage2_markdown(payload: dict) -> str:
    notes = [f"- {n}" for n in payload.get("notes", [])]
    return "\n".join([
        "# v270 general audit, Stage 2", "",
        f"passers: {', '.join(payload['passers']) or 'none'}", "", *notes, "",
        "## Forecast", "", *flat_table(payload["results"]),
        "## Gate", "", *gate_lines(payload["gate"]),
        "## Comparisons", "", *_comparison_lines(payload),
    ])


def _not_run() -> dict:
    return {"ok": True, "problems": [], "status": NOT_RUN, "passers": [], "results": {},
            "gate": {}, "comparisons": [], "untested": [], "trades": None, "trades_sha256": None}


def _trade_file(trades: Path | None) -> Path:
    if trades is None:
        return _refuse("Stage 2 has passers: Stage 3 needs --trades PATH")
    if not Path(trades).is_file():
        return _refuse(f"trade file {trades} is missing")
    return Path(trades)


def stage3(spy: pd.DataFrame, vix: pd.DataFrame, work_dir: Path, trades: Path | None) -> dict:
    s2 = require_ok(work_dir, 2)
    passers = list(s2["passers"])
    if not passers:
        payload = _not_run()
    else:
        path = _trade_file(trades)
        rows, drops = ts.load_trade_rows(path)
        st = confirmed_states(spy, vix, work_dir, _names("G0", ("G2",), passers))
        body = split_payload("general", st, baseline="G0", reference=("G2",), passers=passers,
                             rows=rows, time_field="signal_date", r_field="r_multiple")
        payload = native({"ok": True, "problems": [], **body, "status": "ran",
                          "rows": len(rows), "drops": drops, "trades": str(path),
                          "trades_sha256": frd.sha256_file(path)})
    write_outputs(work_dir, 3, payload, stage3_markdown(payload))
    return payload


def _direction(results: Mapping[str, Mapping], direction: str) -> dict:
    return {det: by_dir[direction] for det, by_dir in results.items()}


def stage3_markdown(payload: dict) -> str:
    drops = payload.get("drops") or {}
    return "\n".join([
        "# v270 general audit, Stage 3", "",
        f"status: {payload['status']}; rows: {_cell(payload.get('rows'))}; "
        f"pre-q passers: {', '.join(payload['passers']) or 'none'}", "",
        "## Bullish", "", *flat_table(_direction(payload["results"], "bullish")),
        "## Bearish (reported, not gated)", "", *flat_table(_direction(payload["results"], "bearish")),
        "## Gate (before q)", "", *gate_lines(payload["gate"]),
        "## Comparisons", "", *_comparison_lines(payload),
        "## Dropped rows", "", *md_table(["Reason", "Rows"], sorted(drops.items())),
    ])


# ---------------------------------------------------------------- family

PARTS = ("general", "intraday")
FAMILY_STAGES = (2, 3)


def _stage_payload(folder: Path, stage: int) -> tuple[dict | None, str]:
    """(payload when present and ok, else None; its status or 'absent')."""
    path = Path(folder) / f"stage{stage}.json"
    if not path.is_file():
        return None, "absent"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("ok") is not True:
        return None, str(payload.get("status") or "not ok")
    return payload, "ok"


def _final(gate: Mapping[str, dict], part: str, q: Mapping[str, float | None]) -> dict[str, dict]:
    """Stage 3 verdicts after q; q <= Q_MAX is inclusive with EPS, as in trade_split."""
    out = {}
    for det, row in gate.items():
        if row["status"] not in ("pre-q pass", "fail"):
            continue
        qv = q.get(fam.comparison_id(part, 3, det))
        reasons = list(row["reasons"])
        passed = row["status"] == "pre-q pass" and qv is not None and qv <= ts.Q_MAX + zz.EPS
        if row["status"] == "pre-q pass" and not passed:
            reasons.append("q missing" if qv is None else f"q {qv:.3f} > {ts.Q_MAX:.2f}")
        out[det] = {"pre_q": row["status"], "q": qv, "final": "pass" if passed else "fail",
                    "reasons": reasons}
    return out


def _collect(folders: Mapping[str, Path]) -> tuple[dict, list[str]]:
    """{(part, stage): ok payload} in part-then-stage order, and what is missing."""
    found, missing = {}, []
    for part in PARTS:
        for stage in FAMILY_STAGES:
            payload, status = _stage_payload(folders[part], stage)
            if payload is None:
                missing.append(f"{part} stage{stage}: {status}")
            else:
                found[(part, stage)] = payload
    return found, missing


def family(general_dir: Path, intraday_dir: Path, out_dir: Path) -> dict:
    require_ok(general_dir, 2)
    found, missing = _collect({"general": general_dir, "intraday": intraday_dir})
    pooled = [c for payload in found.values() for c in payload.get("comparisons", [])]
    q = fam.qvalues(pooled) if pooled else {}
    verdicts = {part: _final(payload.get("gate", {}), part, q)
                for (part, stage), payload in found.items() if stage == 3}
    payload = native({"ok": True, "problems": [], "count": len(pooled), "q_max": ts.Q_MAX,
                      "comparisons": [{"id": c["id"], "p": c["p"], "q": q.get(c["id"])}
                                      for c in pooled],
                      "verdicts": {part: v for part, v in verdicts.items() if v},
                      "missing": missing})
    _write_text(Path(out_dir) / "family.json", _json_text(payload))
    _write_text(Path(out_dir) / "family.md", family_markdown(payload))
    return payload


def _verdict_rows(verdicts: Mapping[str, Mapping[str, dict]]) -> list[list]:
    return [[part, det, v["pre_q"], _flat_cell(v["q"]), v["final"], "; ".join(v["reasons"]) or "-"]
            for part, by_det in verdicts.items() for det, v in by_det.items()]


def family_markdown(payload: dict) -> str:
    rows = [[c["id"], _flat_cell(c["p"]), _flat_cell(c["q"])] for c in payload["comparisons"]]
    missing = [f"- missing: {m}" for m in payload["missing"]]
    return "\n".join([
        "# v270 family q-values", "",
        f"q_max: {payload['q_max']}", "", *missing, "",
        f"## Comparisons ({payload['count']})", "", *md_table(["Id", "p", "q"], rows),
        "## Stage 3 verdicts", "",
        *md_table(["Part", "Detector", "Pre-q", "q", "Final", "Reasons"],
                  _verdict_rows(payload["verdicts"])),
    ])


# ---------------------------------------------------------------- CLI

_RUNNERS: dict = {"stage0": lambda spy, vix, args: stage0(spy, vix, args.work_dir),
                  "stage1": lambda spy, vix, args: stage1(spy, vix, args.work_dir),
                  "stage2": lambda spy, vix, args: stage2(spy, vix, args.work_dir),
                  "stage3": lambda spy, vix, args: stage3(spy, vix, args.work_dir, args.trades)}
_OFFLINE: dict = {"family": lambda args: family(args.work_dir, args.intraday_dir,
                                                args.out_dir or args.work_dir)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache-dir", type=Path, default=frd.CACHE_DIR)
    parser.add_argument("--work-dir", type=Path, default=WORK_DIR)
    sub = parser.add_subparsers(dest="stage", required=True)
    subs = {name: sub.add_parser(name) for name in (*_RUNNERS, *_OFFLINE)}
    subs["stage3"].add_argument("--trades", type=Path, default=None)
    subs["family"].add_argument("--intraday-dir", type=Path, required=True)
    subs["family"].add_argument("--out-dir", type=Path, default=None)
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
