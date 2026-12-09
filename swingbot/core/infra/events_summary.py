"""Events summariser (V261-15): reads the daily ``events-YYYY-MM-DD.jsonl``
files and folds them into the JSON summary the admin tab shows.

Files only, never the database. Each file is reduced once to a *digest* of
per-section accumulators (counters, float lists), memoised per path under the
signature ``(st_size, st_mtime_ns)``, so an unchanged day is not parsed again
and a growing day is re-read whole. A cold 10-day read is CPU work on the
single admin worker, which is why the tab never auto-polls.
"""
import datetime
import json
import logging
import math
import os
import threading
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from swingbot.core.infra import events
from swingbot.core.infra.percentiles import percentile

log = logging.getLogger(__name__)

ALLOWED_DAYS: tuple[int, ...] = (1, 5, 10)
TOP_ERRORS = 10

_memo: dict[str, tuple[tuple[int, int], dict]] = {}
_memo_lock = threading.Lock()


def clear_memo() -> None:
    with _memo_lock:
        _memo.clear()


def _num(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _parse_line(text: str) -> dict | None:
    try:
        obj = json.loads(text)
    except ValueError:
        return None
    if isinstance(obj, dict) and isinstance(obj.get("event"), str):
        return obj
    return None


def _parse_lines(raw: bytes) -> tuple[list[dict], int]:
    lines: list[dict] = []
    skipped = 0
    for chunk in raw.split(b"\n"):
        text = chunk.decode("utf-8", errors="replace")
        if not text.strip():
            continue
        obj = _parse_line(text)
        if obj is None:
            skipped += 1
        else:
            lines.append(obj)
    return lines, skipped


def _list_files(events_dir: str) -> list[tuple[str, str]]:
    """Every events file in the directory as (day, path), newest first."""
    try:
        names = os.listdir(events_dir)
    except FileNotFoundError:
        return []
    found = []
    for name in names:
        m = events.FILE_RE.match(name)
        if m:
            found.append((m.group(1), os.path.join(events_dir, name)))
    found.sort(key=lambda item: item[0], reverse=True)
    return found


def _choose_files(events_dir: str, days: int, date: str | None,
                  listing: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    if not isinstance(days, int) or isinstance(days, bool) or days < 1:
        raise ValueError(f"days must be an int >= 1, got {days!r}")
    if date is not None:
        d = datetime.date.fromisoformat(date)
        path = os.path.join(events_dir, events.file_name(d))
        return [(d.isoformat(), path)] if os.path.exists(path) else []
    if listing is None:
        listing = _list_files(events_dir)
    return listing[:days]


def _evict(events_dir: str, listed: set[str]) -> None:
    """Drop memo entries of this directory whose file is no longer listed."""
    here = os.path.normpath(events_dir)
    keep = {os.path.normpath(p) for p in listed}
    with _memo_lock:
        for path in [p for p in _memo
                     if os.path.dirname(os.path.normpath(p)) == here
                     and os.path.normpath(p) not in keep]:
            del _memo[path]


def _by_event(lines: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for obj in lines:
        grouped.setdefault(obj["event"], []).append(obj)
    return grouped


def _collect_providers(lines: list[dict]) -> dict:
    acc: dict = {}
    for obj in lines:
        key = (str(obj.get("provider") or "unknown"), str(obj.get("kind") or "unknown"))
        slot = acc.setdefault(key, {"latency": [], "outcomes": Counter()})
        slot["outcomes"][str(obj.get("outcome"))] += 1
        latency = _num(obj.get("latency_ms"))
        if latency is not None:
            slot["latency"].append(latency)
    return acc


def _merge_providers(accs: list[dict]) -> dict:
    merged: dict = {}
    for acc in accs:
        for key, slot in acc.items():
            into = merged.setdefault(key, {"latency": [], "outcomes": Counter()})
            into["latency"].extend(slot["latency"])
            into["outcomes"].update(slot["outcomes"])
    return merged


def _finish_providers(accs: list[dict]) -> list[dict]:
    rows = []
    for (provider, kind), slot in _merge_providers(accs).items():
        rows.append({
            "provider": provider, "kind": kind,
            "calls": sum(slot["outcomes"].values()),
            "latency_ms_p50": percentile(slot["latency"], 50),
            "latency_ms_p95": percentile(slot["latency"], 95),
            "outcomes": dict(sorted(slot["outcomes"].items())),
        })
    rows.sort(key=lambda r: (-r["calls"], r["provider"], r["kind"]))
    return rows


def _collect_ratelimits(lines: list[dict]) -> Counter:
    return Counter((str(o.get("service") or "unknown"), str(o.get("endpoint") or "unknown"))
                   for o in lines)


def _finish_ratelimits(accs: list[Counter]) -> list[dict]:
    total: Counter = Counter()
    for acc in accs:
        total.update(acc)
    rows = [{"service": s, "endpoint": e, "hits": n} for (s, e), n in total.items()]
    rows.sort(key=lambda r: (-r["hits"], r["service"], r["endpoint"]))
    return rows


def _collect_budget(lines: list[dict]) -> Counter:
    return Counter(str(o.get("operation") or "unknown") for o in lines)


def _finish_budget(accs: list[Counter]) -> list[dict]:
    total: Counter = Counter()
    for acc in accs:
        total.update(acc)
    rows = [{"operation": op, "count": n} for op, n in total.items()]
    rows.sort(key=lambda r: (-r["count"], r["operation"]))
    return rows


@dataclass(frozen=True)
class Section:
    key: str                                   # output key in the summary
    events: tuple[str, ...]                    # event names its collect() receives
    collect: Callable[[list[dict]], object]    # one file's lines -> accumulator
    finish: Callable[[list[object]], object]   # accumulators, newest file first -> output


SECTIONS: tuple[Section, ...] = (
    Section("providers", ("provider.call",), _collect_providers, _finish_providers),
    Section("ratelimits", ("ratelimit.hit",), _collect_ratelimits, _finish_ratelimits),
    Section("budget_failed_open", ("budget.failed_open",), _collect_budget, _finish_budget),
)


def _build_digest(path: str) -> dict:
    lines, skipped = _parse_lines(_read_bytes(path))
    grouped = _by_event(lines)
    parts = {}
    for section in SECTIONS:
        mine = [obj for name in section.events for obj in grouped.get(name, [])]
        parts[section.key] = section.collect(mine)
    return {"skipped": skipped, "parts": parts}


def _digest(path: str) -> dict:
    st = os.stat(path)
    sig = (st.st_size, st.st_mtime_ns)
    with _memo_lock:
        hit = _memo.get(path)
    if hit is not None and hit[0] == sig:
        return hit[1]
    digest = _build_digest(path)
    with _memo_lock:
        _memo[path] = (sig, digest)
    return digest


def summarize(events_dir: str, days: int = 1, date: str | None = None) -> dict:
    listing = _list_files(events_dir)
    chosen = _choose_files(events_dir, days, date, listing)
    _evict(events_dir, {path for _, path in listing})
    files: list[str] = []
    failed: list[str] = []
    digests: list[dict] = []
    for day, path in chosen:
        try:
            digests.append(_digest(path))
        except OSError as exc:
            log.warning("events summary: cannot read %s: %s", path, exc)
            failed.append(day)
        else:
            files.append(day)
    return {
        "files": files,
        "files_failed": failed,
        "lines_skipped": sum(d["skipped"] for d in digests),
        **{s.key: s.finish([d["parts"][s.key] for d in digests]) for s in SECTIONS},
    }
