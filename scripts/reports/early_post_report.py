"""v273 V273-14: one New York session's alert clocks, read from the v261 events file.

Reports both clocks (simple and full), the 09:30-10:00 ET open-window split,
per-stage p50s, the clamped, fallback and level_mismatch counts, scan duration
p50, SCAN_WORKERS and the chart worker's RSS. It reads only the events file and prints the spec's pre-registered pass rules (2026-12-15); the v263 shadow dry run is not an input (V263-24 removes it).

    python scripts/reports/early_post_report.py [--date YYYY-MM-DD] [--previous YYYY-MM-DD]
                                                [--events-dir DIR] [--json]

On the VM:
  bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <day>"
"""
import argparse
import json
import math
import os
import sys
from collections import Counter
from datetime import date, datetime, time as dtime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from swingbot import config  # noqa: E402
from swingbot.core.infra import events  # noqa: E402
from swingbot.core.infra.percentiles import percentile  # noqa: E402

#: Spec § Rollout, pass rules pre-registered 2026-12-15 (before any data).
MIN_ALERTS = 5
SIMPLE_P50_S, SIMPLE_P90_S = 15.0, 30.0
FULL_P50_S = 30.0
FALLBACK_PCT = 5.0
SCAN_SLOWDOWN_PCT = 10.0

#: The open burst, when resting orders are placed (reported, not judged).
OPEN_WINDOW = (dtime(9, 30), dtime(10, 0))
#: alerts.POSTED_STAGE_KEYS, kept local so the report never imports discord.
STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s", "embed_s", "simple_to_full_s")


def load_session(events_dir: str, day: date) -> list[dict]:
    """The object lines of one NY day's events file; [] without the file."""
    path = os.path.join(events_dir, events.file_name(day))
    if not os.path.exists(path):
        return []
    lines = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if isinstance(line, dict):
                lines.append(line)
    return lines


def _of(lines: list[dict], name: str) -> list[dict]:
    return [line for line in lines if line.get("event") == name]


def _numbers(values) -> list[float]:
    return [v for v in values
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]


def _clock(lines: list[dict], field: str) -> dict:
    values = _numbers(line.get(field) for line in lines)
    return {"n": len(values), "p50": percentile(values, 50), "p90": percentile(values, 90)}


def _clocks(simple: list[dict], posted: list[dict]) -> dict:
    return {"simple_signal_to_post_s": _clock(simple, "simple_signal_to_post_s"),
            "signal_to_post_s": _clock(posted, "signal_to_post_s")}


def _in_open_window(line: dict) -> bool:
    try:
        ts = datetime.fromisoformat(line.get("ts"))
    except (TypeError, ValueError):
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return OPEN_WINDOW[0] <= ts.astimezone(events.NY).time() < OPEN_WINDOW[1]


def _window(lines: list[dict]) -> list[dict]:
    return [line for line in lines if _in_open_window(line)]


def _true(lines: list[dict], field: str) -> int:
    return sum(1 for line in lines if line.get(field) is True)


def _duplicate_simple_keys(simple: list[dict]) -> int:
    keys = Counter((x.get("ticker"), x.get("horizon"), x.get("direction")) for x in simple)
    return sum(1 for count in keys.values() if count > 1)


def _alert_numbers(simple: list[dict], posted: list[dict]) -> dict:
    alerts, fallback = len(posted), _true(posted, "fallback")
    return {"alerts": alerts, "simple_posts": len(simple), **_clocks(simple, posted),
            "open_window": _clocks(_window(simple), _window(posted)),
            "stages_p50": {key: percentile((x.get(key) for x in posted), 50) for key in STAGE_KEYS},
            "clamped": _true(simple + posted, "clamped"), "fallback": fallback,
            "fallback_pct": round(100 * fallback / alerts, 2) if alerts else 0.0,
            "level_mismatch": _true(posted, "level_mismatch"),
            "duplicate_simple_keys": _duplicate_simple_keys(simple)}


def _scan_numbers(scans: list[dict]) -> dict:
    rss = _numbers(x.get("render_worker_rss_mb") for x in scans)
    workers = [x["scan_workers"] for x in scans if x.get("scan_workers") is not None]
    return {"scans": len(scans),
            "scan_duration_s_p50": percentile((x.get("duration_s") for x in scans), 50),
            "scan_workers": workers[-1] if workers else None,
            "render_worker_rss_mb_max": max(rss) if rss else None}


def session_report(lines: list[dict]) -> dict:
    """Every number the rollout verdict records, for one session's lines."""
    simple, posted = _of(lines, "alert.simple_posted"), _of(lines, "alert.posted")
    return {**_alert_numbers(simple, posted), **_scan_numbers(_of(lines, "scan.finished"))}


def _verdict(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def _rule_1(report: dict) -> bool:
    clock = report["simple_signal_to_post_s"]
    return clock["n"] > 0 and clock["p50"] <= SIMPLE_P50_S and clock["p90"] <= SIMPLE_P90_S


def _rule_2(report: dict) -> bool:
    clock = report["signal_to_post_s"]
    return clock["n"] > 0 and clock["p50"] <= FULL_P50_S


def _rule_5(report: dict) -> str:
    previous, current = report.get("previous_scan_duration_s_p50"), report.get("scan_duration_s_p50")
    if not previous or current is None:
        return "n/a (no --previous session)"
    pct = round(100 * (current / previous - 1), 2)
    return f"{_verdict(pct <= SCAN_SLOWDOWN_PCT)} ({pct:+.2f} %)"


def verdicts(report: dict) -> dict[str, str]:
    """Pass rules 1, 2, 3 (events part), 4 and 5; a thin session is not judged."""
    if report["alerts"] < MIN_ALERTS:
        return {"session": f"NOT JUDGED ({report['alerts']} alerts, fewer than {MIN_ALERTS})"}
    clean = report["level_mismatch"] == 0 and report["duplicate_simple_keys"] == 0
    return {"rule_1": _verdict(_rule_1(report)), "rule_2": _verdict(_rule_2(report)),
            "rule_3_events": _verdict(clean),
            "rule_4": _verdict(report["fallback_pct"] <= FALLBACK_PCT),
            "rule_5": _rule_5(report)}


def _previous_p50(events_dir: str, day: date | None) -> float | None:
    if day is None:
        return None
    return session_report(load_session(events_dir, day))["scan_duration_s_p50"]


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}" if isinstance(value, float) else str(value)


def _clock_text(clock: dict) -> str:
    return f"p50 {_fmt(clock['p50'])} s, p90 {_fmt(clock['p90'])} s (n={clock['n']})"


def _window_text(window: dict) -> str:
    simple, full = window["simple_signal_to_post_s"], window["signal_to_post_s"]
    return (f"open window 09:30-10:00 ET: simple p50 {_fmt(simple['p50'])} s (n={simple['n']}); "
            f"full p50 {_fmt(full['p50'])} s (n={full['n']})")


def _print_report(r: dict) -> None:
    print(f"session {r['date']}: {r['alerts']} alerts, {r['simple_posts']} simple posts, "
          f"{r['scans']} scans")
    print(f"simple_signal_to_post_s: {_clock_text(r['simple_signal_to_post_s'])}")
    print(f"signal_to_post_s: {_clock_text(r['signal_to_post_s'])}")
    print(_window_text(r["open_window"]))
    print("stages p50: " + ", ".join(f"{k} {_fmt(v)}" for k, v in r["stages_p50"].items()))
    print(f"clamped: {r['clamped']}; level_mismatch: {r['level_mismatch']}; "
          f"duplicate simple keys: {r['duplicate_simple_keys']}")
    print(f"fallback: {r['fallback']} of {r['alerts']} ({r['fallback_pct']}%)")
    print(f"scan duration p50: {_fmt(r['scan_duration_s_p50'])} s "
          f"(previous {_fmt(r['previous_scan_duration_s_p50'])} s); "
          f"SCAN_WORKERS {_fmt(r['scan_workers'])}; "
          f"worker RSS max {_fmt(r['render_worker_rss_mb_max'])} MB")
    for rule, verdict in r["verdicts"].items():
        print(f"{rule}: {verdict}")
    print("rule 3 (stored plan and paper trade): read-only psql check, not in the events")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="v273 alert clocks for one NY session")
    p.add_argument("--date", type=date.fromisoformat, default=None,
                   help="NY session date (default: today in New York)")
    p.add_argument("--previous", type=date.fromisoformat, default=None,
                   help="the previous full weekday, for rule 5's scan-duration comparison")
    p.add_argument("--events-dir", default=None, help="default: config.EVENTS_DIR")
    p.add_argument("--json", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    events_dir = args.events_dir or config.EVENTS_DIR
    day = args.date or events.ny_date(datetime.now(timezone.utc))
    lines = load_session(events_dir, day)
    if not lines:
        print(f"no events for {day.isoformat()} in {events_dir}")
        return 1
    report = {"date": day.isoformat(), **session_report(lines),
              "previous_scan_duration_s_p50": _previous_p50(events_dir, args.previous)}
    report["verdicts"] = verdicts(report)
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
