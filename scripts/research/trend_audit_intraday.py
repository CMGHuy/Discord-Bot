"""v270 Part 2: the intraday (15-minute SPY) trend audit, staged and checkpointed.

    python scripts/research/trend_audit_intraday.py [--store NAME] [--cache-dir DIR] [--work-dir DIR] {stage0,stage1,stage2,stage3}
    python scripts/research/trend_audit_intraday.py stage3 [--trades PATH]

DESCRIBES DETECTORS, NOT A STRATEGY: it moves no gate and selects no entry.
Input rule: SPY 15-minute RTH bars come through history_store.load (never
read_csv), cut at 2023-12-31 15:45; the sessions come from SPY's daily bars in
the hash-pinned data/backtest_cache_regime/. The 15-minute file is pinned too:
its SHA-256 is recorded at the first run and a later change refuses the run.
Each stage writes stage<N>.json and stage<N>.md and refuses to run until the
previous stage's JSON is ok; Stage 0 (inputs, coverage, half days, D0 parity
with v259's classify, perturbation) is the audit's stop rule.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time
from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "data")]

import fetch_regime_data as frd  # noqa: E402
from scripts.reports.reconcile.checkpoint import JsonlCheckpoint  # noqa: E402
from scripts.research import regime_base_rates as rbr  # noqa: E402
from scripts.research import trend_audit_general as gs  # noqa: E402
from swingbot.core.backtesting import trend_audit as ta  # noqa: E402
from swingbot.core.backtesting.trend_audit import fingerprint as fp  # noqa: E402
from swingbot.core.backtesting.trend_audit import forecast as fc  # noqa: E402
from swingbot.core.backtesting.trend_audit import intraday_detectors as idet  # noqa: E402
from swingbot.core.backtesting.trend_audit import intraday_metrics as im  # noqa: E402
from swingbot.core.backtesting.trend_audit import intraday_truth as itr  # noqa: E402
from swingbot.core.backtesting.trend_audit import lookahead as la  # noqa: E402
from swingbot.core.backtesting.trend_audit import sessions as tas  # noqa: E402
from swingbot.core.backtesting.trend_audit import states  # noqa: E402
from swingbot.core.backtesting.trend_audit import trade_split as ts  # noqa: E402
from swingbot.core.backtesting.trend_audit.sessions import AuditSession  # noqa: E402
from swingbot.core.market import bear_regime as br  # noqa: E402
from swingbot.core.market import intraday_trend as it  # noqa: E402
from swingbot.core.market import session  # noqa: E402
from swingbot.core.marketdata import history_store as hs  # noqa: E402

WORK_DIR = ROOT / "data" / "research" / "v270" / "intraday"
PARITY_START = date(2019, 11, 18)
PARITY_SESSIONS = 20
CUTS = 12
LAST_BAR = datetime.combine(ta.END, time(15, 45))
STORE_HASHES = "store_hashes.json"
STORE_KEY = "SPY_15min"
STATES_CHECKPOINT = "states.jsonl"
HAS_UP = {det: True for det in idet.INTRADAY_DETECTORS}
FILL_FIELD = "issued_at"
R_FIELD = "r_net"
PLAN_B = "docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md"
NY = "America/New_York"
NO_STAGE1_PASSER = "no Stage-1 passer: the intraday chain ends at Stage 1"


# ---------------------------------------------------------------- inputs

def expected_days(spy_daily: pd.DataFrame) -> list[date]:
    return tas.spy_sessions(spy_daily, ta.INTRADAY_START, ta.END)


def load_inputs(store: str | None = None, cache_dir: Path = frd.CACHE_DIR
                ) -> tuple[pd.DataFrame, pd.DataFrame, list[AuditSession]]:
    """(bars_rth, bars, sessions): the store's RTH bars cut at LAST_BAR, the
    sessions SPY's daily bars expect that hold bars, and the session-tagged bars."""
    raw = hs.load("SPY", "15min", "rth", store=store)
    if raw is None:
        raise FileNotFoundError(f"no SPY 15-minute bars at {hs.file_path('SPY', '15min', store=store)}")
    bars_rth = tas.trim_early_close(raw.loc[:pd.Timestamp(LAST_BAR)])
    sessions = tas.audit_sessions(expected_days(gs.load_inputs(Path(cache_dir))[0]),
                                  tas.bar_counts(bars_rth))
    return bars_rth, tas.session_bars(bars_rth, sessions), sessions


def check_store(path: Path, work_dir: Path) -> str | None:
    """None to go on; otherwise why the 15-minute file refuses the run. The
    first run records the file's SHA-256, a later run must match it."""
    path = Path(path)
    if not path.is_file():
        return f"{path} is missing; the 15-minute SPY store is required"
    current = {STORE_KEY: frd.sha256_file(path)}
    recorded = Path(work_dir) / STORE_HASHES
    if recorded.exists():
        if json.loads(recorded.read_text(encoding="utf-8")) != current:
            return (f"{path} differs from the hash recorded at its first run ({recorded}); "
                    "refusing: restore the file or start a fresh work dir")
        return None
    recorded.parent.mkdir(parents=True, exist_ok=True)
    recorded.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")
    return None


# ---------------------------------------------------------------- Stage 0

def _coverage(bars_rth: pd.DataFrame, days: Sequence[date]) -> tuple[list[dict], list[str], list[date]]:
    counts = tas.bar_counts(bars_rth)
    rows = tas.coverage(days, counts, expected_bars=(tas.FULL_BARS, tas.HALF_BARS))
    wanted = set(days)
    extra = [d for d in counts if d >= ta.INTRADAY_START and d not in wanted]
    return ([r.to_dict() for r in rows], [f"coverage {line}" for line in tas.coverage_stops(rows)],
            extra)


def _d0_parity(bars_rth: pd.DataFrame, bars: pd.DataFrame,
               sessions: Sequence[AuditSession]) -> tuple[dict, list[str]]:
    sample = [s for s in sessions if s.day >= PARITY_START][:PARITY_SESSIONS]
    block = {"sample": [s.day.isoformat() for s in sample], "mismatch_count": 0, "mismatches": []}
    if len(sample) < PARITY_SESSIONS:
        return block, [f"D0 parity: only {len(sample)} sessions from {PARITY_START.isoformat()}"]
    lines = idet.d0_parity(bars_rth, bars, sessions, sample)
    block.update(mismatch_count=len(lines), mismatches=lines[:gs.MAX_LINES])
    if not lines:
        return block, []
    return block, [f"D0 parity: {len(lines)} mismatches (first: {lines[0]})"]


def _lookahead(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> dict[str, list[str]]:
    try:
        cuts = la.intraday_cuts(sessions, CUTS)
    except ValueError as exc:
        return {det: [f"no cuts: {exc}"] for det in idet.INTRADAY_DETECTORS}
    return {det: la.intraday_failures(det, bars, sessions, cuts) for det in idet.INTRADAY_DETECTORS}


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _inputs(bars_rth: pd.DataFrame, sessions: Sequence[AuditSession], work_dir: Path) -> dict:
    store = _read_json(Path(work_dir) / STORE_HASHES)
    daily = _read_json(Path(work_dir) / rbr.HASHES)
    return {STORE_KEY: {"sha256": store.get(STORE_KEY), "first": str(bars_rth.index[0]),
                        "last": str(bars_rth.index[-1]), "bars": len(bars_rth)},
            "SPY": {"sha256": daily.get(br.SPY)},
            "sessions": len(sessions),
            "first_session": sessions[0].day.isoformat() if sessions else None,
            "last_session": sessions[-1].day.isoformat() if sessions else None}


def stage0(bars_rth: pd.DataFrame, bars: pd.DataFrame, sessions: Sequence[AuditSession],
           work_dir: Path, *, expected_days: Sequence[date]) -> dict:
    work_dir = Path(work_dir)
    coverage, cov_problems, extra = _coverage(bars_rth, expected_days)
    half_day = tas.half_day_mismatches(sessions)
    parity, parity_problems = _d0_parity(bars_rth, bars, sessions)
    lookahead = _lookahead(bars, sessions)
    problems = [*cov_problems, *(f"half day {line}" for line in half_day), *parity_problems,
                *(f"lookahead {d}: {line}" for d, lines in lookahead.items() for line in lines)]
    payload = gs.native({"ok": not problems, "problems": problems,
                         "inputs": _inputs(bars_rth, sessions, work_dir), "coverage": coverage,
                         "extra_days": extra, "half_day": half_day, "d0_parity": parity,
                         "lookahead": lookahead})
    gs.write_outputs(work_dir, 0, payload, stage0_markdown(payload))
    return payload


def _md_inputs(p: dict) -> list[str]:
    inp = p["inputs"]
    bars = inp[STORE_KEY]
    rows = [[STORE_KEY, bars["sha256"], bars["bars"], bars["first"], bars["last"]],
            ["SPY (daily sessions)", inp["SPY"]["sha256"], inp["sessions"],
             inp["first_session"], inp["last_session"]]]
    return ["## Inputs", "", *gs.md_table(["Series", "SHA-256", "Rows", "First", "Last"], rows),
            f"Store days outside SPY's sessions: {', '.join(p['extra_days']) or 'none'}", ""]


def _md_coverage(p: dict) -> list[str]:
    rows = [[r["year"], r["expected"], r["present"], len(r["missing"]), len(r["short"])]
            for r in p["coverage"]]
    return ["## Coverage", "", *gs.md_table(["Year", "Expected", "Present", "Missing", "Short"], rows)]


def _bullets(lines: Sequence[str]) -> list[str]:
    return [*([f"- {x}" for x in lines] or ["none"]), ""]


def _md_half_days(p: dict) -> list[str]:
    return ["## Half days", "", *_bullets(p["half_day"])]


def _md_parity(p: dict) -> list[str]:
    par = p["d0_parity"]
    return ["## D0 parity", "", f"sample sessions: {len(par['sample'])}; "
            f"mismatches: {par['mismatch_count']}", "", *_bullets(par["mismatches"])]


def _md_lookahead(p: dict) -> list[str]:
    rows = [[det, len(lines), lines[0] if lines else "none"] for det, lines in p["lookahead"].items()]
    return ["## Lookahead", "", *gs.md_table(["Detector", "Failures", "First"], rows)]


def _md_problems(p: dict) -> list[str]:
    return ["## Problems", "", *_bullets(p["problems"])]


def stage0_markdown(payload: dict) -> str:
    lines = ["# v270 intraday audit, Stage 0", "", f"ok: {payload['ok']}", ""]
    for part in (_md_inputs, _md_coverage, _md_half_days, _md_parity, _md_lookahead, _md_problems):
        lines += part(payload)
    return "\n".join(lines)


# ---------------------------------------------------------------- states checkpoint

# Every project module intraday_detectors reaches through its imports, so editing
# any of them (a constant, a detector rule, the session calendar) changes the
# fingerprint. A test walks the imports and fails when a new one is missing here.
STATE_MODULES = (idet, states, tas, it, session)
# swingbot.config: session reads only the quiet-hours bounds from it, which no
# state uses; hashing the whole settings schema would recompute on every config edit.
STATE_EXEMPT = ("swingbot.config",)


def states_fingerprint() -> str:
    """Fingerprint of the code behind intraday states; a row stamped otherwise is recomputed."""
    return fp.code_fingerprint(STATE_MODULES)


def months(sessions: Sequence[AuditSession]) -> list[str]:
    return sorted({s.day.strftime("%Y-%m") for s in sessions})


def _month_states(det: str, month: str, bars: pd.DataFrame,
                  sessions: Sequence[AuditSession]) -> pd.Series:
    """One detector's states over one month's bars, computed on the month plus
    CONTEXT_SESSIONS before it so D0's ten-session window reads as on the whole frame."""
    ks = [k for k, s in enumerate(sessions) if s.day.strftime("%Y-%m") == month]
    context = list(sessions[max(0, ks[0] - la.CONTEXT_SESSIONS): ks[-1] + 1])
    part = bars[bars["session"].isin({s.day for s in context})]
    got = idet.intraday_states(det, part, context)
    days = {sessions[k].day for k in ks}
    return got[part["session"].isin(days).to_numpy()]


def _check_complete(det: str, series: pd.Series) -> None:
    missing = series.index[series.isna()]
    if len(missing):
        raise ValueError(f"{det} has no state for {len(missing)} bar(s), "
                         f"first {missing[0]:%Y-%m-%d %H:%M}")


def _assemble(rows: Sequence[dict], index: pd.DatetimeIndex) -> dict[str, pd.Series]:
    """Rows -> one object series per detector, reindexed exactly onto ``index``;
    a bar without a state raises rather than reading as NaN."""
    parts: dict[str, list[pd.Series]] = {det: [] for det in idet.INTRADAY_DETECTORS}
    for row in rows:
        parts[row["det"]].append(pd.Series(row["s"], index=pd.DatetimeIndex(row["t"]), dtype=object))
    out = {}
    for det in idet.INTRADAY_DETECTORS:
        joined = pd.concat(parts[det]) if parts[det] else pd.Series([], dtype=object)
        out[det] = joined.sort_index().reindex(index).astype(object).rename(det)
        _check_complete(det, out[det])
    return out


def _current_rows(checkpoint: JsonlCheckpoint, stamp: str) -> dict[str, dict]:
    """Latest row per unit, keeping only rows stamped with ``stamp``."""
    return {row["unit"]: row for row in checkpoint.rows() if row.get("fp") == stamp}


def states_checkpointed(bars: pd.DataFrame, sessions: Sequence[AuditSession],
                        work_dir: Path) -> dict[str, pd.Series]:
    """States per detector, one checkpointed unit per detector x calendar month.

    A unit is reused only when its row carries ``states_fingerprint()``; a row
    from other detector code is recomputed and the new row supersedes it."""
    units = [(det, m) for det in idet.INTRADAY_DETECTORS for m in months(sessions)]
    checkpoint = JsonlCheckpoint(Path(work_dir) / STATES_CHECKPOINT)
    stamp = states_fingerprint()
    done = set(_current_rows(checkpoint, stamp))
    for n, (det, month) in enumerate(units, start=1):
        key = f"{det}:{month}"
        if key in done:
            continue
        got = _month_states(det, month, bars, sessions)
        checkpoint.append(key, {"unit": key, "det": det, "fp": stamp,
                                "t": [ts.isoformat() for ts in got.index],
                                "s": [str(v) for v in got.tolist()]})
        print(f"states {key} ({n}/{len(units)}, {100 * n // len(units)}%)", flush=True)
    return _assemble(list(_current_rows(checkpoint, stamp).values()), bars.index)


# ---------------------------------------------------------------- Stage 1

def stage1(bars: pd.DataFrame, sessions: Sequence[AuditSession], work_dir: Path) -> dict:
    gs.require_ok(work_dir, 0)
    st = states_checkpointed(bars, sessions, work_dir)
    prior = itr.prior_closes(bars)
    truth = itr.truth_frame(bars, prior)
    table = itr.session_table(bars, prior)
    scores = {det: im.score_intraday(det, st[det], truth, table) for det in idet.INTRADAY_DETECTORS}
    gate = gs.gate_table(scores, baseline="D0", reference=(), gated=idet.GATED_INTRADAY,
                         judge=im.stage1_intraday_gate)
    payload = gs.native({
        "ok": True, "problems": [],
        "scores": {det: s.to_dict() for det, s in scores.items()},
        "gate": gate, "passers": gs.passers_of(gate, idet.GATED_INTRADAY),
        "unknown": {det: round(float((s == states.UNKNOWN).mean()), 4) for det, s in st.items()},
        "sessions": len(sessions), "bars": len(bars),
    })
    gs.write_outputs(work_dir, 1, payload, stage1_markdown(payload))
    return payload


def stage1_markdown(payload: dict) -> str:
    return "\n".join([
        "# v270 intraday audit, Stage 1", "",
        f"passers: {', '.join(payload['passers']) or 'none'}; sessions: {payload['sessions']}; "
        f"bars: {payload['bars']}", "",
        "## Scores", "", *gs.flat_table(payload["scores"]),
        "## Gate", "", *gs.gate_lines(payload["gate"]),
        "## UNKNOWN share", "",
        *gs.md_table(["Detector", "UNKNOWN share"], list(payload["unknown"].items())),
    ])


# ---------------------------------------------------------------- Stages 2-3

def _intraday_title(markdown: str) -> str:
    """The general layout under this part's title."""
    return markdown.replace("# v270 general audit", "# v270 intraday audit", 1)


def stage2(bars: pd.DataFrame, sessions: Sequence[AuditSession], work_dir: Path) -> dict:
    s1 = gs.require_ok(work_dir, 1)
    passers = list(s1["passers"])
    st = states_checkpointed(bars, sessions, work_dir)
    body = gs.forecast_payload("intraday", st, baseline="D0", reference=(), passers=passers,
                               fwd=fc.intraday_forward(bars), blocks=fc.intraday_blocks(bars),
                               has_up=HAS_UP)
    notes = [] if passers else [NO_STAGE1_PASSER]
    payload = gs.native({"ok": True, "problems": [], **body, "notes": notes})
    gs.write_outputs(work_dir, 2, payload, stage2_markdown(payload))
    return payload


def stage2_markdown(payload: dict) -> str:
    return _intraday_title(gs.stage2_markdown(payload))


def _blocked(trades: Path | None) -> dict:
    given = "no --trades given" if trades is None else str(trades)
    return {"ok": False, "problems": [], "status": "blocked",
            "reason": f"v259 Plan B replay rows are absent ({given}): "
                      f"Part 2 stops at Stage 2 ({PLAN_B})",
            "passers": [], "results": {}, "gate": {}, "comparisons": [], "untested": [],
            "trades": None if trades is None else str(trades), "trades_sha256": None}


def _naive_new_york(rows: Sequence[dict]) -> list[dict]:
    """Fill times as naive New York, the states index's clock: an aware time is
    converted, since a naive index never matches it and would tag UNKNOWN."""
    out = []
    for row in rows:
        when = pd.Timestamp(row[FILL_FIELD]) if FILL_FIELD in row else None
        if when is not None and when.tzinfo is not None:
            row = {**row, FILL_FIELD: when.tz_convert(NY).tz_localize(None).isoformat()}
        out.append(row)
    return out


def _ran(bars: pd.DataFrame, sessions: Sequence[AuditSession], work_dir: Path,
         passers: Sequence[str], path: Path) -> dict:
    rows, drops = ts.load_trade_rows(path, time_field=FILL_FIELD, r_field=R_FIELD)
    st = states_checkpointed(bars, sessions, work_dir)
    body = gs.split_payload("intraday", st, baseline="D0", reference=(), passers=list(passers),
                            rows=_naive_new_york(rows), time_field=FILL_FIELD, r_field=R_FIELD)
    return {"ok": True, "problems": [], **body, "status": "ran", "rows": len(rows),
            "drops": drops, "trades": str(path), "trades_sha256": frd.sha256_file(path)}


def stage3(bars: pd.DataFrame, sessions: Sequence[AuditSession], work_dir: Path,
           trades: Path | None) -> dict:
    """Order is the decision: no Stage-2 passer is "not run" (nothing needs Plan B's
    rows); passers without the rows file is "blocked"; otherwise the split runs."""
    s2 = gs.require_ok(work_dir, 2)
    if not s2["passers"]:
        payload = gs._not_run()
    elif trades is None or not Path(trades).is_file():
        payload = _blocked(trades)
    else:
        payload = _ran(bars, sessions, work_dir, s2["passers"], Path(trades))
    payload = gs.native(payload)
    gs.write_outputs(work_dir, 3, payload, stage3_markdown(payload))
    return payload


def stage3_markdown(payload: dict) -> str:
    if payload["status"] == "blocked":
        return f"**Status:** blocked\n\n{payload['reason']}\n"
    return _intraday_title(gs.stage3_markdown(payload))


# ---------------------------------------------------------------- CLI

_RUNNERS: dict = {
    "stage0": lambda bars_rth, bars, sessions, args: stage0(
        bars_rth, bars, sessions, args.work_dir,
        expected_days=expected_days(gs.load_inputs(args.cache_dir)[0])),
    "stage1": lambda bars_rth, bars, sessions, args: stage1(bars, sessions, args.work_dir),
    "stage2": lambda bars_rth, bars, sessions, args: stage2(bars, sessions, args.work_dir),
    "stage3": lambda bars_rth, bars, sessions, args: stage3(
        bars, sessions, args.work_dir, args.trades),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", default=None)
    parser.add_argument("--cache-dir", type=Path, default=frd.CACHE_DIR)
    parser.add_argument("--work-dir", type=Path, default=WORK_DIR)
    sub = parser.add_subparsers(dest="stage", required=True)
    stages = {name: sub.add_parser(name) for name in _RUNNERS}
    stages["stage3"].add_argument("--trades", type=Path, default=None)
    return parser


def exit_code(payload: Mapping) -> int:
    if payload.get("ok") is True:
        return 0
    return 3 if payload.get("status") == "blocked" else 2


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    problem = (rbr.check_hashes(args.cache_dir, args.work_dir)
               or check_store(hs.file_path("SPY", "15min", store=args.store), args.work_dir))
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    bars_rth, bars, sessions = load_inputs(args.store, args.cache_dir)
    return exit_code(_RUNNERS[args.stage](bars_rth, bars, sessions, args))


if __name__ == "__main__":
    sys.exit(main())
