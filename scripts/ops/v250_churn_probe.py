"""v250 V250-2: read-only churn probe for the fingerprint premises (spec § B6, § B7.8).

Take a snapshot inside the admin container, again after a scan and a daily-bar refresh,
then compare the two locally:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin \
        python - --snapshot" < scripts/ops/v250_churn_probe.py > logs/v250-churn/a.json
    python scripts/ops/v250_churn_probe.py --compare logs/v250-churn/a.json logs/v250-churn/b.json

A snapshot holds sha256 digests and file stats only, never a field value. It runs
SELECTs, a store read and os.stat/file reads; it writes nothing."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

#: The plan fields cancel_rows.filled_rows reads (plus first_active_at from status_history).
FILLED_FIELDS = ("plan_id", "ticker", "strategy", "horizon_key", "direction", "source", "origin",
                 "created_at", "trigger_price", "stop_loss", "tp1", "badge", "stop_ceiling_pct",
                 "first_active_at")
OPEN_PLAN_STATUSES = ("PENDING", "ACTIVE", "PARTIAL")


def churn_digest(rows: Iterable[dict], fields: tuple[str, ...] | None = None) -> str:
    """sha256 hex over ``rows`` in the given order, each projected on ``fields`` when given."""
    digest = hashlib.sha256()
    for row in rows:
        picked = row if fields is None else {f: row.get(f) for f in fields}
        digest.update(json.dumps(picked, sort_keys=True, default=str).encode("utf-8") + b"\n")
    return digest.hexdigest()


def _first_active_at(record: dict) -> str | None:
    return next((e.get("at") for e in record.get("status_history") or []
                 if str(e.get("status")) == "ACTIVE"), None)


def filled_digests(records: list[dict]) -> dict[str, list[str]]:
    """plan_id -> [status, digest] for every filled plan (an ACTIVE entry in its history)."""
    out = {}
    for record in records:
        first = _first_active_at(record)
        if first is not None:
            row = {**record, "first_active_at": first}
            out[str(record["plan_id"])] = [str(record.get("status")), churn_digest([row], FILLED_FIELDS)]
    return out


def open_digest(records: list[dict]) -> str:
    rows = sorted((r for r in records if str(r.get("status")) in OPEN_PLAN_STATUSES),
                  key=lambda r: str(r["plan_id"]))
    return churn_digest(rows)


def _ensure_repo_on_path() -> None:
    here = globals().get("__file__")
    if here and Path(here).is_file():
        root = str(Path(here).resolve().parents[2])
        if root not in sys.path:
            sys.path.insert(0, root)


def _plan_records() -> list[dict]:
    from swingbot.core.planning.plan_store import PlanStore
    return PlanStore().records()


def _closed_trade_bodies() -> list[tuple[str, str, str]]:
    """(trade_id, status, whole row minus updated_at) of every non-open trade (V218-1)."""
    import sqlalchemy as sa

    from swingbot.core.db import engine
    query = sa.text("SELECT trade_id, status, (to_jsonb(t) - 'updated_at')::text FROM trades t "
                    "WHERE status <> 'open' ORDER BY trade_id")
    with engine.get_engine().connect() as conn:
        return [(str(a), str(b), str(c)) for a, b, c in conn.execute(query)]


def _bar_paths(tickers: Iterable[str]) -> list[str]:
    from swingbot.core.marketdata import daily_delta
    paths = []
    for ticker in sorted(set(tickers)):
        basis = daily_delta.basis_for(ticker)
        paths += [daily_delta.cache_file(ticker, basis), str(daily_delta.meta_path(ticker, basis))]
    return paths


def file_state(path: str) -> list | None:
    """[mtime_ns, size, sha256 of the content], or None when the file does not exist."""
    try:
        stat = os.stat(path)
        content = Path(path).read_bytes()
    except FileNotFoundError:
        return None
    return [stat.st_mtime_ns, stat.st_size, hashlib.sha256(content).hexdigest()]


def snapshot() -> dict:
    records = _plan_records()
    return {"taken_at": datetime.now(timezone.utc).isoformat(), "open_plans": open_digest(records),
            "filled": filled_digests(records),
            "trades": {tid: [status, hashlib.sha256(body.encode("utf-8")).hexdigest()]
                       for tid, status, body in _closed_trade_bodies()},
            "bars": {p: file_state(p) for p in _bar_paths(str(r.get("ticker")) for r in records)}}


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def _bars_verdict(a: dict, b: dict) -> str:
    both = [f for f in b if f in a and a[f] is not None and b[f] is not None]
    rewritten = [f for f in both if a[f][2] != b[f][2]]
    if not rewritten:
        return "unknown"
    return _yes(all(a[f][0] != b[f][0] for f in rewritten))


def compare(a: dict, b: dict) -> dict[str, str]:
    filled = [p for p, (status, d) in b["filled"].items()
              if p in a["filled"] and a["filled"][p][0] == status and a["filled"][p][1] != d]
    trades = [t for t, entry in b["trades"].items() if t in a["trades"] and a["trades"][t] != entry]
    return {"scan between snapshots": _yes(a["open_plans"] != b["open_plans"]),
            "filled-plans churn": _yes(bool(filled)),
            "non-open trades churn": _yes(bool(trades)),
            "bar writes move mtime_ns": _bars_verdict(a["bars"], b["bars"]),
            "detail": f"{len(filled)} filled plans and {len(trades)} non-open trades changed"}


def format_verdicts(result: dict[str, str]) -> str:
    return "".join(f"{key}: {value}\n" for key, value in result.items())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--snapshot", action="store_true")
    group.add_argument("--compare", nargs=2, metavar=("A", "B"))
    args = parser.parse_args(argv)
    if args.snapshot:
        _ensure_repo_on_path()
        print(json.dumps(snapshot(), sort_keys=True))
        return 0
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare)
    print(format_verdicts(compare(a, b)), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
