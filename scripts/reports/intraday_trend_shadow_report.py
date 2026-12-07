"""v259: the intraday trend shadow readback (spec § 4.4 Live-book readback).

    python scripts/reports/intraday_trend_shadow_report.py [--trades trades.json]
        [--agreement logs/v259-vendor-agreement.json]

Reads main-ledger trades and their entry_context["intraday_trend"] stamp and
prints, per side: the share of alerts issued inside the gated window (stamp
would_hold true), and N, WR, ExpR and sum R of closed would-hold trades vs the
rest. Below MIN_N a row prints "too few". It also prints the Yahoo vs v162-store vendor
agreement (scripts/reports/intraday_vendor_agreement.py): shadow stamps count as monitoring
evidence only at share >= 95%. This is LIVE MONITORING, NOT A
SCREEN: no figure from it licenses a gate (the Plan B replay shot does;
pooled-numbers skill).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from collections.abc import Iterable, Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from scripts.reports.intraday_vendor_agreement import AGREEMENT_FLOOR  # noqa: E402
from swingbot.core.analytics.scope import CLOSED_STATUSES  # noqa: E402
from swingbot.core.scanning.intraday_gate import STAMP_KEY  # noqa: E402
from swingbot.core.tracking import ledger as _ledger  # noqa: E402
from swingbot.core.tracking.performance import closed_r_multiple  # noqa: E402

MIN_N = 30
SIDES = ("LONG", "SHORT")
ROWS = tuple((side, group) for side in SIDES for group in ("would_hold", "rest"))
_SIDE = {"bullish": "LONG", "bearish": "SHORT"}
NO_STAMPS = f"No stamped trades yet: no main-ledger trade carries entry_context.{STAMP_KEY}."
DEFAULT_AGREEMENT = ROOT / "logs" / "v259-vendor-agreement.json"
_NOT_EVIDENCE = "shadow stamps are not monitoring evidence."
_ET = ZoneInfo("America/New_York")
NO_MODE_CAVEAT = ("The stamp carries no mode, so these rows pool shadow and `on` periods"
                  " -- monitoring only.")


def _key(trade: Mapping) -> tuple[str, str] | None:
    ctx = trade.get("entry_context")
    stamp = ctx.get(STAMP_KEY) if isinstance(ctx, Mapping) else None
    side = _SIDE.get(trade.get("direction"))
    if side is None or not isinstance(stamp, Mapping):
        return None
    return side, "would_hold" if stamp.get("would_hold") is True else "rest"


def _closed(trade: Mapping) -> bool:
    return trade.get("status") in CLOSED_STATUSES


def window(trades: Iterable[Mapping]) -> list[dict]:
    """Per side: stamped alerts (any status), would-hold alerts, their share."""
    counts = {side: [0, 0] for side in SIDES}
    for trade in trades:
        key = _key(trade)
        if key is not None:
            counts[key[0]][0] += 1
            counts[key[0]][1] += key[1] == "would_hold"
    return [{"direction": side, "stamped": stamped, "would_hold": held,
             "share": round(held / stamped, 4) if stamped else None}
            for side, (stamped, held) in counts.items()]


def _stats(direction: str, group: str, rs: list[float]) -> dict:
    n = len(rs)
    return {"direction": direction, "group": group, "n": n,
            "win_rate": round(100.0 * sum(1 for r in rs if r > 0) / n, 2) if n else 0.0,
            "expectancy_r": round(sum(rs) / n, 4) if n else 0.0,
            "sum_r": round(sum(rs), 2), "too_few": n < MIN_N}


def summarise(trades: Iterable[Mapping]) -> list[dict]:
    """Closed would-hold trades vs the rest, per side."""
    buckets: dict[tuple[str, str], list[float]] = {key: [] for key in ROWS}
    for trade in trades:
        key = _key(trade) if _closed(trade) else None
        r = closed_r_multiple(dict(trade)) if key else None
        if r is not None:
            buckets[key].append(r)
    return [_stats(direction, group, buckets[(direction, group)]) for direction, group in ROWS]


def _session(trade: Mapping) -> str | None:
    """ET session date of the trade's opened_at (naive times are taken as UTC), or None."""
    try:
        opened = datetime.fromisoformat(str(trade["opened_at"]))
    except (KeyError, ValueError):
        return None
    if opened.tzinfo is None:
        opened = opened.replace(tzinfo=ZoneInfo("UTC"))
    return opened.astimezone(_ET).date().isoformat()


def spans(trades: Iterable[Mapping]) -> dict[tuple[str, str], dict]:
    """Per row: first and last ET session of the closed trades behind N, and distinct sessions."""
    days: dict[tuple[str, str], set[str]] = {key: set() for key in ROWS}
    for trade in trades:
        key = _key(trade) if _closed(trade) else None
        day = _session(trade) if key and closed_r_multiple(dict(trade)) is not None else None
        if day:
            days[key].add(day)
    return {key: {"first": min(d) if d else None, "last": max(d) if d else None,
                  "sessions": len(d)} for key, d in days.items()}


def coverage(trades: Iterable[Mapping]) -> dict:
    trades = list(trades)
    stamped = [t for t in trades if _key(t)]
    closed = [t for t in stamped if _closed(t)]
    return {"records": len(trades), "stamped": len(stamped), "closed_stamped": len(closed),
            "no_r": sum(1 for t in closed if closed_r_multiple(dict(t)) is None)}


def load_agreement(path: Path | str) -> dict | None:
    """The vendor agreement JSON, or None when it is missing or unreadable."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def agreement_line(doc: Mapping | None) -> str:
    """One line: not measured / unmeasured / below the floor / counts as evidence."""
    if doc is None:
        return ("Vendor agreement: not measured (run scripts/reports/intraday_vendor_agreement.py"
                f" --json logs/v259-vendor-agreement.json on the VM) -- {_NOT_EVIDENCE}")
    share, floor = doc.get("share"), doc.get("floor") or AGREEMENT_FLOOR
    if isinstance(share, bool) or not isinstance(share, (int, float)):
        return f"Vendor agreement: unmeasured (an input was missing) -- {_NOT_EVIDENCE}"
    sessions = doc.get("sessions", 0)
    if doc.get("passes") is True and share >= floor:
        return (f"Vendor agreement: {share:.1%} >= {floor:.0%} over {sessions} sessions"
                " -- shadow stamps count as monitoring evidence.")
    return (f"Vendor agreement: {share:.1%} below the {floor:.0%} floor over {sessions} sessions"
            f" -- gap recorded; {_NOT_EVIDENCE}")


def _window_line(row: dict) -> str:
    share = "" if row["share"] is None else f" ({row['share']:.1%})"
    return f"{row['direction']:<6}stamped {row['stamped']} · would hold {row['would_hold']}{share}"


def _line(row: dict) -> str:
    head = f"{row['direction']:<6}{row['group']:<12}{row['n']:>5}"
    if row["too_few"]:
        return f"{head}  too few"
    return (f"{head}  WR {row['win_rate']:>6.2f}%  ExpR {row['expectancy_r']:+.2f}R"
            f"  sum {row['sum_r']:+.2f}R")


def _span_line(row: dict, span: Mapping | None) -> str:
    head = f"{row['direction']:<6}{row['group']:<12}"
    if not span or not span["sessions"]:
        return f"{head}window n/a · 0 sessions"
    return (f"{head}{span['first']} .. {span['last']} ET · {span['sessions']} distinct "
            f"session{'s' if span['sessions'] != 1 else ''}")


def _coverage_lines(cover: dict) -> list[str]:
    lines = [f"records {cover['records']} · stamped {cover['stamped']} · closed stamped "
             f"{cover['closed_stamped']} · no R {cover['no_r']}"]
    return lines + ([NO_STAMPS] if cover["stamped"] == 0 else [])


def render(window_rows: list[dict], rows: list[dict], cover: dict,
           agreement: Mapping | None = None,
           span_rows: Mapping[tuple[str, str], dict] | None = None) -> str:
    lines = ["Intraday trend shadow report -- live monitoring, not a screen.",
             f"Rows below N = {MIN_N} show no figures. No figure here licenses a gate.", "",
             agreement_line(agreement), "", *_coverage_lines(cover), "",
             "Alerts inside the gated window (stamp would_hold):",
             *[_window_line(row) for row in window_rows], "",
             f"{'side':<6}{'group':<12}{'N':>5}", *[_line(row) for row in rows], "",
             "Window behind N (closed trades, ET session of opened_at):",
             *[_span_line(row, (span_rows or {}).get((row["direction"], row["group"])))
               for row in rows], NO_MODE_CAVEAT]
    return "\n".join(lines) + "\n"


def _trades(path: str | None) -> list[dict]:
    """Main-ledger trade records of every status, from a JSON file when ``path`` is given."""
    if path:
        loaded = json.loads(Path(path).read_text(encoding="utf-8"))
        return [t for t in loaded if _ledger.is_main(t)]
    from swingbot.core.tracking.performance import TradeLog
    return list(TradeLog().get_trades(status=None, limit=None, ledger="main"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Intraday trend shadow report (monitoring only).")
    parser.add_argument("--trades", help="JSON list of trade dicts instead of the trades table")
    parser.add_argument("--agreement", default=str(DEFAULT_AGREEMENT),
                        help="vendor agreement JSON (intraday_vendor_agreement.py --json)")
    args = parser.parse_args(argv)
    trades = _trades(args.trades)
    sys.stdout.write(render(window(trades), summarise(trades), coverage(trades),
                            agreement=load_agreement(args.agreement),
                            span_rows=spans(trades)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
