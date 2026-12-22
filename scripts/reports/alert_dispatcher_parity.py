"""v276: the step-2 shadow parity report of the Java alert dispatcher (spec § Rollout 2).

    python scripts/reports/alert_dispatcher_parity.py --since ISO [--until ISO] [--log PATH] [--json PATH]

Reads the shadow log (`shadow_sent` and `shadow_result` lines) and the rows the
Python loop delivered in [since, until), then judges parity (every recorded
phase copied, with the same roles and digests), the DLQ count, hop latency,
relay cost and coverage (sessions and an open burst). Read-only. Exit 0 for
PASS, 1 for FAIL.

Run it within 7 days of --since: the bot prunes delivered rows after that, and
an older window fails. A copy published in the window needs a delivered row in
it, or a row that was still undelivered at --until, was acknowledged `held`,
`stale` or `abandoned`, or was delivered at most 300 s before --since (the copy
follows the ack). A delivered row's copies are matched wherever in the log they
are; one not yet logged at run time is a mismatch. Any unreadable log line fails.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.db.engine import get_engine  # noqa: E402
from swingbot.core.db.schema import manual_close_notify  # noqa: E402

SENT = "shadow_sent"
RESULT = "shadow_result"
HOP_P95_MS = 2000
HOP_P99_MS = 5000
BUSY_P99_MS = 8000
RELAY_P95_MS = 1000
MIN_SESSIONS = 5
MIN_BURST = 5
WINDOW_S = 300
ROLES = ("mirror", "full", "single")
EDGE_S = 300                       # a copy may land this long after its row's ack
RETENTION = timedelta(days=7)      # `notify_queue.prune_delivered` drops older delivered rows
_ET = ZoneInfo("America/New_York")
_SESSION_OPEN, _SESSION_CLOSE = dtime(9, 30), dtime(16, 0)
_BURST_UNTIL = dtime(10, 0)


def _default_log() -> Path:
    # Imported here: the swingbot.commands package pulls in the Discord loops.
    from swingbot.commands.scanning.kafka_envelope import SHADOW_LOG

    return ROOT / SHADOW_LOG


def _parse(line: str) -> dict | None:
    try:
        row = json.loads(line)
    except json.JSONDecodeError:
        return None
    return row if isinstance(row, dict) and row.get("type") in (SENT, RESULT) else None


def _read(path) -> tuple[list[dict], int]:
    """(shadow lines, unreadable line count) of the log; a missing file is empty."""
    path = Path(path)
    if not path.exists():
        return [], 0
    with path.open(encoding="utf-8", errors="replace") as handle:
        parsed = [_parse(line) for line in (raw.strip() for raw in handle) if line]
    rows = [row for row in parsed if row is not None]
    return rows, len(parsed) - len(rows)


def load_shadow(path) -> list[dict]:
    """The `shadow_sent` and `shadow_result` lines of the log; a missing file is empty."""
    return _read(path)[0]


def _of(lines, kind: str) -> list[dict]:
    return [line for line in lines if line["type"] == kind]


def _key(line: dict) -> tuple[str, str]:
    return line["event_id"], line["phase"]


def _results(lines) -> dict[tuple[str, str], dict]:
    """One result per (event_id, phase); a `delivered` one wins over any other."""
    found: dict[tuple[str, str], dict] = {}
    for line in _of(lines, RESULT):
        if _key(line) not in found or line["kind"] == "delivered":
            found[_key(line)] = line
    return found


def _check(sent: dict, result: dict | None) -> str | None:
    """The first reason this shadow copy does not match its result, else None."""
    if result is None:
        return "no_result"
    if result["kind"] != "delivered":
        return f"result_{result['kind']}"
    want, got = sent["posts"], result["posts"]
    if len(want) != len(got):
        return "post_count"
    for field, reason in (("role", "roles"), ("digest", "digest")):
        if [post[field] for post in want] != [post[field] for post in got]:
            return reason
    return None


def _expected_phases(payload: dict) -> set[str]:
    """The envelope phases Python posted for a delivered row, from its payload marks."""
    if payload.get("simple_done_at") is None:
        return {"single"}
    return {"simple", "full"} if payload.get("mirror_posted") else {"full"}


def _missing_copies(delivered_ids: set[str], sent: list[dict], rows: dict) -> list[dict]:
    """Delivered rows with no copy at all, then the recorded phases with none."""
    copied: dict[str, set[str]] = {}
    for line in sent:
        copied.setdefault(line["event_id"], set()).add(line["phase"])
    found = [{"event_id": event_id, "phase": None, "reason": "no_shadow_copy"}
             for event_id in delivered_ids - set(copied)]
    for event_id in delivered_ids & set(copied) & set(rows):
        found += [{"event_id": event_id, "phase": phase, "reason": "no_shadow_copy"}
                  for phase in _expected_phases(rows[event_id]["payload"]) - copied[event_id]]
    return found


def _missing_mirrors(delivered_ids: set[str], sent: list[dict], rows: dict) -> list[dict]:
    """One-phase rows that record a landed mirror but whose copy carries none."""
    singles = {line["event_id"]: line for line in sent if line["phase"] == "single"}
    found = []
    for event_id in delivered_ids & set(singles) & set(rows):
        payload = rows[event_id]["payload"]
        if payload.get("simple_done_at") is not None or not payload.get("mirror_posted"):
            continue
        if "mirror" not in {post["role"] for post in singles[event_id]["posts"]}:
            found.append({"event_id": event_id, "phase": "single", "reason": "mirror_missing"})
    return found


def _copy_mismatches(sent: list[dict], results: dict, known: set[str]) -> list[dict]:
    found = []
    for line in sent:
        known_row = line["event_id"] in known
        reason = _check(line, results.get(_key(line))) if known_row else "no_delivered_row"
        if reason:
            found.append({"event_id": line["event_id"], "phase": line["phase"], "reason": reason})
    return found


def parity(lines, delivered_ids: set[str], *, rows: dict | None = None,
           explained: set[str] = frozenset()) -> dict:
    """Match every shadow copy against its result, and every delivered row
    against its copies. `rows` (by event_id) says which phases each row posted;
    `explained` names the rows outside `delivered_ids` that may have a copy."""
    sent = _of(lines, SENT)
    mismatches = (_missing_copies(delivered_ids, sent, rows or {})
                  + _missing_mirrors(delivered_ids, sent, rows or {})
                  + _copy_mismatches(sent, _results(lines), delivered_ids | set(explained)))
    mismatches.sort(key=lambda m: (m["event_id"], m["phase"] or ""))
    failed = {m["event_id"] for m in mismatches}
    return {"delivered_rows": len(delivered_ids),
            "matched_rows": len(delivered_ids - failed),
            "mismatches": mismatches,
            "dlq": sum(1 for line in _of(lines, RESULT) if line["kind"] == "rejected")}


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _ms(start: str, end: str) -> float:
    return (_at(end) - _at(start)).total_seconds() * 1000


def _rank(ordered: list[float], pct: int) -> float | None:
    """Nearest-rank percentile of an ascending list."""
    if not ordered:
        return None
    return round(ordered[math.ceil(pct * len(ordered) / 100) - 1], 1)


def _group(values) -> dict:
    ordered = sorted(values)
    return {"n": len(ordered), "p95": _rank(ordered, 95), "p99": _rank(ordered, 99)}


def _hops(lines) -> list[tuple[datetime, str, float]]:
    """(handed off at, role, ms) of every landed post of the delivered results."""
    return [(_at(result["handed_off_at"]), post["role"],
             _ms(result["handed_off_at"], post["acked_at"]))
            for result in _results(lines).values() if result["kind"] == "delivered"
            for post in result["posts"]]


def _windows(times: list[datetime]):
    """(first, end) slice bounds of the [t, t + WINDOW_S) window at each sorted time."""
    end = 0
    for first, start in enumerate(times):
        while end < len(times) and (times[end] - start).total_seconds() < WINDOW_S:
            end += 1
        yield first, end


def _busiest(hops) -> dict:
    ordered = sorted(hops, key=lambda hop: hop[0])
    times = [hop[0] for hop in ordered]
    # max() keeps the first of equal windows, so a tie goes to the earliest.
    first, end = max(_windows(times), key=lambda w: w[1] - w[0], default=(0, 0))
    return {"start": times[first].isoformat() if times else None, "n": end - first,
            "p99": _rank(sorted(hop[2] for hop in ordered[first:end]), 99)}


def _published_et(line: dict) -> datetime:
    return _at(line["published_at"]).astimezone(_ET)


def _opens_burst(line: dict) -> bool:
    return (line["kind"] == "alert" and line["phase"] in ("single", "simple")
            and _SESSION_OPEN <= _published_et(line).time() < _BURST_UNTIL)


def _burst(sent_lines) -> dict:
    """The open window with the most distinct alerts (earliest on a tie)."""
    alerts = sorted((_at(line["published_at"]), line["event_id"])
                    for line in sent_lines if _opens_burst(line))
    best = {"start": None, "alerts": 0}
    inside: dict[str, int] = {}
    added = 0
    for first, end in _windows([at for at, _ in alerts]):
        for _, event_id in alerts[added:end]:
            inside[event_id] = inside.get(event_id, 0) + 1
        added = end
        if len(inside) > best["alerts"]:
            best = {"start": alerts[first][0].isoformat(), "alerts": len(inside)}
        leaving = alerts[first][1]
        inside[leaving] -= 1
        if not inside[leaving]:
            del inside[leaving]
    return best


def _sessions(sent_lines) -> list[str]:
    published = (_published_et(line) for line in sent_lines)
    return sorted({at.date().isoformat() for at in published
                   if _SESSION_OPEN <= at.time() < _SESSION_CLOSE})


def latency(lines) -> dict:
    """Hop latency by role, the busiest 5 minutes, relay cost and coverage."""
    hops = _hops(lines)
    sent = _of(lines, SENT)
    hop_ms = {"overall": _group(hop[2] for hop in hops)}
    for role in ROLES:
        hop_ms[role] = _group(hop[2] for hop in hops if hop[1] == role)
    relay = sorted(_ms(line["relay_started_at"], line["broker_acked_at"]) for line in sent)
    return {"hop_ms": hop_ms, "busiest_5min": _busiest(hops),
            "relay_ms": {"n": len(relay), "p95": _rank(relay, 95)},
            "sessions": _sessions(sent), "burst": _burst(sent)}


def _parity_reasons(found: dict) -> list[str]:
    reasons = []
    if found["mismatches"]:
        reasons.append(f"{len(found['mismatches'])} parity mismatch(es)")
    if found["dlq"]:
        reasons.append(f"dlq {found['dlq']}")
    return reasons


def _over(label: str, value: float | None, bar: int) -> list[str]:
    if value is None or value <= bar:
        return []
    return [f"{label} {value:.0f} ms > {bar}"]


def _latency_reasons(timing: dict) -> list[str]:
    reasons = []
    for name, group in timing["hop_ms"].items():
        reasons += _over(f"{name} hop p95", group["p95"], HOP_P95_MS)
        reasons += _over(f"{name} hop p99", group["p99"], HOP_P99_MS)
    reasons += _over("busiest 5 min hop p99", timing["busiest_5min"]["p99"], BUSY_P99_MS)
    reasons += _over("relay p95", timing["relay_ms"]["p95"], RELAY_P95_MS)
    if not timing["hop_ms"]["overall"]["n"]:
        reasons.append("no hop samples")
    if not timing["relay_ms"]["n"]:
        reasons.append("no relay samples")
    return reasons


def _coverage_reasons(timing: dict) -> list[str]:
    reasons = []
    if len(timing["sessions"]) < MIN_SESSIONS:
        reasons.append(f"sessions {len(timing['sessions'])} < {MIN_SESSIONS} (extend the shadow run)")
    if timing["burst"]["alerts"] < MIN_BURST:
        reasons.append(f"no open burst of >= {MIN_BURST} alerts in {WINDOW_S // 60} min "
                       "(extend the shadow run)")
    return reasons


def _input_reasons(inputs: dict) -> list[str]:
    reasons = []
    if inputs.get("unreadable_lines"):
        reasons.append(f"{inputs['unreadable_lines']} unreadable shadow line(s)")
    if inputs.get("beyond_retention"):
        reasons.append(f"window starts outside the {RETENTION.days}-day row retention "
                       f"(run within {RETENTION.days} days of --since)")
    return reasons


def verdict(report: dict) -> str:
    """"PASS", or "FAIL: " and every bar the shadow run missed."""
    reasons = [] if report["parity"]["delivered_rows"] else ["no delivered rows in the window"]
    reasons += (_input_reasons(report.get("inputs", {})) + _parity_reasons(report["parity"]) + _latency_reasons(report["latency"])
                + _coverage_reasons(report["latency"]))
    return "FAIL: " + "; ".join(reasons) if reasons else "PASS"


def _delivered_statement(since: datetime, until: datetime):
    """Rows that posted something: a `held`/`stale` message id is not all digits."""
    table = manual_close_notify.c
    # A literal key, not a bind parameter, so the printed statement names it.
    message_id = table.doc[sa.literal_column("'delivered_message_id'")].astext
    return sa.select(table.event_id).where(
        table.delivered_at >= since, table.delivered_at < until,
        message_id.op("~")("^[0-9]+$"))


def delivered_ids(since: datetime, until: datetime) -> set[str]:
    with get_engine().connect() as conn:
        return set(conn.execute(_delivered_statement(since, until)).scalars())


def _rows_statement(ids: set[str]):
    table = manual_close_notify.c
    return sa.select(table.event_id, table.delivered_at, table.doc).where(
        table.event_id.in_(sorted(ids)))


def recorded_rows(ids: set[str]) -> dict[str, dict]:
    """What each row that still exists records: ack time, message id and payload."""
    with get_engine().connect() as conn:
        return {row.event_id: {"delivered_at": row.delivered_at,
                               "message_id": row.doc.get("delivered_message_id"),
                               "payload": row.doc.get("payload") or {}}
                for row in conn.execute(_rows_statement(ids))}


def _is_explained(row: dict | None, since: datetime, until: datetime) -> bool:
    """Whether a row that is not a delivered row of the window may have a copy in it."""
    if row is None:
        return False
    delivered_at = row["delivered_at"]
    if delivered_at is None or delivered_at >= until:
        return True                       # still undelivered when the window ended
    if not str(row["message_id"]).isdecimal():
        return True                       # held, stale or abandoned
    return since - timedelta(seconds=EDGE_S) <= delivered_at < since


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _in_window(text: str | None, since: datetime, until: datetime) -> bool:
    return bool(text) and since <= _at(text) < until


def _select(lines, since: datetime, until: datetime, ids: set[str] = frozenset()) -> list[dict]:
    """Copies published in the window or of the rows `ids`, their results, and
    the window's rejections."""
    sent = [line for line in _of(lines, SENT)
            if line["event_id"] in ids or _in_window(line["published_at"], since, until)]
    pairs = {_key(line) for line in sent}
    results = [line for line in _of(lines, RESULT)
               if _key(line) in pairs
               or (line["kind"] == "rejected" and _in_window(line["handed_off_at"], since, until))]
    return sent + results


def _window_parity(lines, since: datetime, until: datetime) -> dict:
    ids = delivered_ids(since, until)
    selected = _select(lines, since, until, ids)
    rows = recorded_rows(ids | {line["event_id"] for line in _of(selected, SENT)})
    explained = {event_id for event_id, row in rows.items() if _is_explained(row, since, until)}
    return parity(selected, ids, rows=rows, explained=explained)


def _render(report: dict) -> str:
    found, timing = report["parity"], report["latency"]
    busy, relay, burst = timing["busiest_5min"], timing["relay_ms"], timing["burst"]
    lines = [f"window {report['window']['since']} .. {report['window']['until']}",
             f"rows delivered={found['delivered_rows']} matched={found['matched_rows']} "
             f"mismatches={len(found['mismatches'])} dlq={found['dlq']}"]
    lines += [f"  {m['event_id']} {m['phase'] or '-'} {m['reason']}" for m in found["mismatches"]]
    lines += [f"hop {name:<8} n={group['n']} p95={group['p95']} p99={group['p99']} ms"
              for name, group in timing["hop_ms"].items()]
    lines += [f"busiest 5 min start={busy['start']} n={busy['n']} p99={busy['p99']} ms",
              f"relay n={relay['n']} p95={relay['p95']} ms",
              f"sessions {len(timing['sessions'])}: {', '.join(timing['sessions'])}",
              f"open burst start={burst['start']} alerts={burst['alerts']}"]
    return "\n".join(lines)


def _parse_args(argv):
    parser = argparse.ArgumentParser(description="Shadow parity report of the alert dispatcher")
    parser.add_argument("--log", help="shadow log (default: the bot's)")
    parser.add_argument("--since", required=True, help="ISO time with offset, inclusive; run within 7 days of it")
    parser.add_argument("--until", help="ISO time with offset, exclusive (default: now)")
    parser.add_argument("--json", help="also write the report to this path")
    args = parser.parse_args(argv)

    def aware(text: str) -> datetime:
        try:
            when = datetime.fromisoformat(text)
        except ValueError:
            parser.error(f"bad timestamp: {text}")
        if when.tzinfo is None:
            parser.error(f"naive timestamp: {text}")
        return when

    args.since = aware(args.since)
    args.until = aware(args.until) if args.until else _now()
    return args


def main(argv=None) -> int:
    args = _parse_args(argv)
    since, until = args.since, args.until
    lines, unreadable = _read(args.log or _default_log())
    report = {"window": {"since": since.isoformat(), "until": until.isoformat()},
              "inputs": {"unreadable_lines": unreadable,
                         "beyond_retention":
                             since - timedelta(seconds=EDGE_S) < _now() - RETENTION},
              "parity": _window_parity(lines, since, until),
              "latency": latency(_select(lines, since, until))}
    text = verdict(report)
    print(_render(report))
    print(text)
    if args.json:
        Path(args.json).write_text(json.dumps({**report, "verdict": text}, indent=2),
                                   encoding="utf-8")
    return 0 if text == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
