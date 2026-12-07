"""v259: Yahoo vs v162-store agreement of the SPY intraday trend state
(spec § 1 Live input, vendor agreement check).

    python scripts/reports/intraday_vendor_agreement.py --json out.json [--store PATH]

Live 15-minute bars are Yahoo bars; the Plan B evidence replay reads Alpaca SIP
bars from the v162 history store. This classifies every bar both vendors hold
over the overlapping sessions (after a warm-up so both see a full 10-session
EMA window) and reports the share of bars whose confirmed state agrees.
Shadow stamps count as monitoring evidence only at share >= AGREEMENT_FLOOR.
Monitoring, not a screen: no figure here licenses a gate.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.market import intraday_trend as it  # noqa: E402
from swingbot.core.marketdata import history_store, spy_intraday  # noqa: E402
from swingbot.core.marketdata.data_store import safe_symbol  # noqa: E402

AGREEMENT_FLOOR = 0.95
YAHOO_PERIOD_DAYS = 60          # Yahoo's 15-minute depth limit
WARMUP_SESSIONS = it.HISTORY_SESSIONS - 1
SYMBOL = "SPY"


@dataclass(frozen=True)
class Agreement:
    sessions: int
    bars: int
    agreeing: int
    share: float | None
    by_session: dict[str, float] = field(default_factory=dict)


def _days(frame: pd.DataFrame) -> set:
    return set(pd.DatetimeIndex(frame.index).date)


def _compared_days(yahoo: pd.DataFrame, store: pd.DataFrame) -> list:
    overlap = sorted(d for d in _days(yahoo) & _days(store) if it.session_hours(d) is not None)
    return overlap[WARMUP_SESSIONS:]


def _starts(yahoo: pd.DataFrame, store: pd.DataFrame, hours: it.SessionHours) -> list:
    """Bar starts both vendors hold inside the session, closing before its close."""
    both = pd.DatetimeIndex(yahoo.index).intersection(pd.DatetimeIndex(store.index))
    return [t for t in both.sort_values()
            if hours.open <= t and t + it.INTERVAL < hours.close]


def _state(frame: pd.DataFrame, start, hours: it.SessionHours) -> str:
    now = (start + it.INTERVAL).to_pydatetime()
    return it.classify(frame.loc[:start], now_et=now, session=hours).state


def _session_counts(yahoo, store, hours) -> tuple[int, int]:
    bars = agreeing = 0
    for start in _starts(yahoo, store, hours):
        a, b = _state(yahoo, start, hours), _state(store, start, hours)
        if a == it.UNKNOWN and b == it.UNKNOWN:
            continue
        bars += 1
        agreeing += a == b
    return bars, agreeing


def agreement(yahoo: pd.DataFrame, store: pd.DataFrame) -> Agreement:
    """Bar-level confirmed-state agreement over the compared sessions."""
    yahoo, store = yahoo.sort_index(), store.sort_index()
    total = agree = 0
    by_session: dict[str, float] = {}
    for day in _compared_days(yahoo, store):
        bars, agreeing = _session_counts(yahoo, store, it.session_hours(day))
        if bars:
            by_session[day.isoformat()] = agreeing / bars
            total, agree = total + bars, agree + agreeing
    share = agree / total if total else None
    return Agreement(len(by_session), total, agree, share, by_session)


def _load_store(root: Path) -> pd.DataFrame | None:
    path = root / "15min" / f"{safe_symbol(SYMBOL)}.csv"
    if not path.is_file():
        return None
    raw = pd.read_csv(path, index_col=0)
    index = pd.DatetimeIndex(pd.to_datetime(raw.index))
    if index.tz is not None:
        raise ValueError(f"{path}: tz-aware index; the history store holds naive New York times")
    frame = raw[list(it.OHLCV)].astype("float64")
    frame.index = index
    return frame.sort_index()


def _passes(result: Agreement) -> bool:
    return result.share is not None and result.share >= AGREEMENT_FLOOR


def _payload(result: Agreement) -> dict:
    return {"sessions": result.sessions, "bars": result.bars, "agreeing": result.agreeing,
            "share": result.share, "floor": AGREEMENT_FLOOR, "passes": _passes(result),
            "computed_at": datetime.now(timezone.utc).isoformat()}


def render(result: Agreement, missing: list[str]) -> str:
    lines = ["v259 vendor agreement: Yahoo vs v162 store, SPY 15-minute trend state"]
    lines += [f"missing input: {name}" for name in missing]
    if result.share is None:
        lines.append("Nothing compared: agreement unmeasured; shadow stamps are not evidence yet.")
        return "\n".join(lines) + "\n"
    verdict = "PASS" if _passes(result) else "BELOW FLOOR"
    lines.append(f"{result.share:.1%} of {result.bars} bars agree over {result.sessions} "
                 f"sessions (floor {AGREEMENT_FLOOR:.0%}): {verdict}")
    worst = sorted(result.by_session.items(), key=lambda kv: kv[1])[:5]
    lines += [f"  {day}: {share:.1%}" for day, share in worst if share < AGREEMENT_FLOOR]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Yahoo vs v162-store intraday trend agreement.")
    parser.add_argument("--json", required=True, help="where to write the agreement JSON")
    parser.add_argument("--store", help="history store root (default: the watchlist store)")
    args = parser.parse_args(argv)
    yahoo = spy_intraday.download_spy_15m(YAHOO_PERIOD_DAYS)
    store = _load_store(Path(args.store) if args.store else history_store.store_root())
    missing = [name for name, frame in (("yahoo", yahoo), ("store 15min/SPY.csv", store))
               if frame is None]
    result = Agreement(0, 0, 0, None, {}) if missing else agreement(yahoo, store)
    Path(args.json).write_text(json.dumps(_payload(result), indent=2), encoding="utf-8")
    sys.stdout.write(render(result, missing))
    return 2 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
