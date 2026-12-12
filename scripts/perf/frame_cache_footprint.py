#!/usr/bin/env python3
"""v264 V264-17: bytes per cached frame, and the largest frame-cache multiplier that fits.

Loads up to --frames tickers' daily frames through data_store.load_normalized
in this fresh process, then divides this process's rss_mb growth by the
frames the cache holds (spec § Frame cache sized to the watchlist). The
pandas deep size per frame is printed beside it as a cross-check. Then
max_multiplier: the largest integer m with
(peak + max(0, m * n_tickers - floor) * mb_per_frame) * headroom <= ceiling.

    python scripts/perf/frame_cache_footprint.py [--frames N] [--tickers A,B]
        [--n-tickers 150] [--peak-mb 964]

On production, read-only, piped to the bot container (the running image may
predate this file):
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --frames 150" < scripts/perf/frame_cache_footprint.py

Tickers default to the watchlist (Postgres). Keep --frames <= 256. Prints
key=value lines; exits 2 when rss_mb is unavailable (not Linux) or no frame
was held.
"""
from __future__ import annotations

import argparse
import gc
import os
import sys
from typing import Callable

if "__file__" in globals():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
else:  # piped through `python -`: the image's working directory is /app
    sys.path.insert(0, os.getcwd())

N_TICKERS = 150
PEAK_MB = 964.0
CEILING_MB = 1400.0
HEADROOM = 1.25
FLOOR = 256
MAX_SEARCH = 50
KEYS = ("tickers", "frames_loaded", "frames_held", "rss_before_mb", "rss_after_mb",
        "mb_per_frame", "deep_mb_per_frame")


def fits(multiplier: int, mb_per_frame: float, *, n_tickers: int, peak_mb: float,
         ceiling_mb: float, headroom: float, floor: int) -> bool:
    """True when `multiplier` frames per ticker stay under the ceiling with headroom."""
    extra_frames = max(0, multiplier * n_tickers - floor)
    return (peak_mb + extra_frames * mb_per_frame) * headroom <= ceiling_mb


def max_multiplier(mb_per_frame: float, *, n_tickers: int = N_TICKERS, peak_mb: float = PEAK_MB,
                   ceiling_mb: float = CEILING_MB, headroom: float = HEADROOM,
                   floor: int = FLOOR) -> int:
    """The largest frames-per-ticker multiplier that fits, never below the floor's equivalent."""
    if n_tickers <= 0 or mb_per_frame <= 0:
        raise ValueError(f"need n_tickers > 0 and mb_per_frame > 0, got {n_tickers}, {mb_per_frame}")
    best = 0
    for multiplier in range(1, MAX_SEARCH + 1):
        if not fits(multiplier, mb_per_frame, n_tickers=n_tickers, peak_mb=peak_mb,
                    ceiling_mb=ceiling_mb, headroom=headroom, floor=floor):
            break
        best = multiplier
    return max(floor // n_tickers, best)


def _per_frame(before: float | None, after: float | None, held: int) -> float | None:
    if before is None or after is None or held <= 0:
        return None
    return round((after - before) / held, 4)


def measure(tickers, *, interval: str = "daily", rss: Callable[[], float | None],
            load: Callable, stats: Callable[[], dict], clear: Callable[[], None]) -> dict:
    """Load every ticker's frame once into a cleared cache; report the memory it took."""
    clear()
    gc.collect()
    before = rss()
    loaded, deep_bytes = 0, 0
    for ticker in tickers:
        frame = load(ticker, interval)
        if frame is not None:
            loaded += 1
            deep_bytes += int(frame.memory_usage(deep=True).sum())
        del frame
    gc.collect()
    after = rss()
    held = int(stats()["entries"])
    return {"tickers": len(tickers), "frames_loaded": loaded, "frames_held": held,
            "rss_before_mb": before, "rss_after_mb": after,
            "mb_per_frame": _per_frame(before, after, held),
            "deep_mb_per_frame": round(deep_bytes / loaded / 2 ** 20, 4) if loaded else None}


def _live_hooks() -> dict:
    from swingbot.core.marketdata import data_store
    from swingbot.core.scanning.structure import rss_mb
    return {"rss": rss_mb, "load": data_store.load_normalized,
            "stats": data_store.normalized_frame_cache_stats,
            "clear": data_store.clear_normalized_frame_cache}


def _tickers(spec: str | None) -> list[str]:
    if spec:
        return [t.strip().upper() for t in spec.split(",") if t.strip()]
    from swingbot.core.marketdata.watchlist import load_watchlist
    return list(load_watchlist())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=None, help="load at most N tickers (<= 256)")
    parser.add_argument("--tickers", default=None, help="comma list; default: the watchlist")
    parser.add_argument("--interval", default="daily")
    parser.add_argument("--n-tickers", type=int, default=N_TICKERS, help="watchlist size to fit")
    parser.add_argument("--peak-mb", type=float, default=PEAK_MB, help="today's bot peak rss")
    args = parser.parse_args(argv)
    tickers = _tickers(args.tickers)
    if args.frames:
        tickers = tickers[: args.frames]
    result = measure(tickers, interval=args.interval, **_live_hooks())
    for key in KEYS:
        print(f"{key}={result[key]}")
    mb = result["mb_per_frame"]
    if mb is None or mb <= 0:
        print("max_multiplier=unknown (no rss reading or no frame held)")
        return 2
    print(f"max_multiplier={max_multiplier(mb, n_tickers=args.n_tickers, peak_mb=args.peak_mb)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
