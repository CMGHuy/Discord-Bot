"""v262 V262-1: where the scan's non-analysis phases spend their time.

Runs the crawl, live-price and enrichment phases of one scan over the
watchlist -- no analysis, no alerts, no plan writes -- and writes one JSON
report: wall seconds per phase, every fetch._run_bounded call grouped by
phase and worker function (count, seconds; each one is a spawned process),
enrichment sub-step seconds, and the top cumulative functions per phase.

    python scripts/dev/profile_scan_phases.py [--tickers AAPL,MSFT] [--top 25] [--out PATH]

Production (pipes the script; the container's working directory has the
package on sys.path, so this file never relies on __file__):

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --out /app/logs/v262_profile.json" < scripts/dev/profile_scan_phases.py

The crawl and the live-price phase write the live market_data/ cache and take
budget tokens exactly as a scan does. The RS step computes relative_return
directly instead of refresh_rs_cache, which would write data/rs_cache.json.
"""
from __future__ import annotations

import argparse
import cProfile
import json
import os
import pstats
import time
from collections import defaultdict
from datetime import datetime, timezone


def _short(path: str) -> str:
    norm = path.replace("\\", "/")
    for marker in ("/swingbot/", "/site-packages/"):
        if marker in norm:
            return marker.strip("/") + "/" + norm.split(marker, 1)[1]
    return os.path.basename(norm)


def summarize_profile(stats: pstats.Stats, *, top: int = 25) -> dict:
    """Top `top` functions by cumulative time, ties broken by name."""
    rows = []
    for (path, line, name), (_cc, ncalls, tottime, cumtime, _callers) in stats.stats.items():
        rows.append({"func": f"{_short(path)}:{line}({name})", "ncalls": ncalls,
                     "tottime_s": round(tottime, 4), "cumtime_s": round(cumtime, 4)})
    rows.sort(key=lambda r: (-r["cumtime_s"], r["func"]))
    return {"total_s": round(stats.total_tt, 4), "functions": len(rows), "top": rows[:top]}


def bounded_summary(calls: list) -> dict:
    """{phase: {worker: {"calls", "seconds"}}} from (phase, worker, seconds)."""
    out: dict = defaultdict(dict)
    for phase, worker, seconds in calls:
        slot = out[phase].setdefault(worker, {"calls": 0, "seconds": 0.0})
        slot["calls"] += 1
        slot["seconds"] = round(slot["seconds"] + seconds, 4)
    return dict(out)


class BoundedTally:
    """Wraps fetch._run_bounded so every call is recorded under the phase
    that made it. install()/uninstall() swap the module attribute, which is
    what every caller inside fetch.py looks up at call time."""

    def __init__(self):
        self.calls: list = []
        self.phase = "unknown"
        self._real = None

    def install(self) -> None:
        from swingbot.core.scanning import fetch
        self._real = real = fetch._run_bounded

        def counted(fn, *args, **kwargs):
            started = time.perf_counter()
            try:
                return real(fn, *args, **kwargs)
            finally:
                worker = getattr(fn, "__name__", type(fn).__name__)
                self.calls.append((self.phase, worker, time.perf_counter() - started))

        fetch._run_bounded = counted

    def uninstall(self) -> None:
        from swingbot.core.scanning import fetch
        if self._real is not None:
            fetch._run_bounded, self._real = self._real, None


def run_phases(phases: dict, tally: BoundedTally, *, top: int = 25) -> dict:
    """Run each phase once, in order, under cProfile and the tally."""
    phases_s, profiles, errors = {}, {}, {}
    tally.install()
    try:
        for name, fn in phases.items():
            tally.phase = name
            prof = cProfile.Profile()
            started = time.perf_counter()
            try:
                prof.runcall(fn)
            except Exception as exc:          # a failed phase is a finding, not a crash
                errors[name] = f"{type(exc).__name__}: {exc}"
            phases_s[name] = round(time.perf_counter() - started, 3)
            profiles[name] = summarize_profile(pstats.Stats(prof), top=top)
    finally:
        tally.uninstall()
    return {"phases_s": phases_s, "bounded": bounded_summary(tally.calls),
            "profiles": profiles, "errors": errors}


def _timed(steps: dict, name: str, fn):
    started = time.perf_counter()
    try:
        return fn()
    finally:
        steps[name] = round(time.perf_counter() - started, 3)


def _enrichment(tickers: list, frames: dict, steps: dict) -> None:
    """The scan's enrichment phase minus its writes (scan_run.py:719-824)."""
    from swingbot import config
    from swingbot.core.edge import factors as rs_factors, regime2
    from swingbot.core.market import market_context
    from swingbot.core.scanning import fetch

    spy = frames.get(config.MARKET_REGIME_TICKER)
    if spy is None:
        spy = _timed(steps, "spy_frame", lambda: fetch._daily_frame_for(config.MARKET_REGIME_TICKER))
    if spy is None:
        steps["spy_missing"] = 1.0
        return
    _timed(steps, "rs_relative_returns",
           lambda: {s: rs_factors.relative_return(df, spy) for s, df in frames.items()})
    _, needed = _timed(steps, "sector_lookup", lambda: fetch._sector_etfs_for_tickers(tickers))
    if needed:
        _timed(steps, "sector_frames", lambda: fetch._fetch_frames(needed))
    live = {t: df for t, df in frames.items() if df is not None and not getattr(df, "empty", True)}
    _timed(steps, "market_context_attach",
           lambda: [market_context.attach(df, spy_df=spy) for df in live.values()])
    _timed(steps, "regime_series", lambda: regime2.regime_series(spy))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="v262 phase profiler")
    ap.add_argument("--tickers", default="", help="comma list; default = the scan's own tickers")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)

    from swingbot.core.scanning import fetch, scan_run
    tickers = [t for t in args.tickers.split(",") if t] or scan_run._scan_tickers()
    state: dict = {"frames": {}}
    steps: dict = {}
    phases = {
        "crawl": lambda: state.__setitem__("frames", fetch._crawl_latest_data(tickers)),
        "live_prices": lambda: fetch._fetch_live_prices(tickers),
        "enrichment": lambda: _enrichment(tickers, state["frames"], steps),
    }
    report = run_phases(phases, BoundedTally(), top=args.top)
    report.update(tickers=len(tickers), frames=len(state["frames"]), enrichment_steps=steps,
                  at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = args.out or os.path.join("logs", f"v262_profile_{stamp}.json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps({"out": out, "tickers": len(tickers), "phases_s": report["phases_s"],
                      "bounded": report["bounded"], "enrichment_steps": steps,
                      "errors": report["errors"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
