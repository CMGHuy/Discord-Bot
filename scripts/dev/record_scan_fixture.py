"""v262 V262-20: record the enrichment golden from recorded daily frames.

    python scripts/dev/record_scan_fixture.py --source <dir of TICKER.csv> \
        [--tickers SPY,AAPL,...] [--yfinance SPY,XOM,...] [--rows 600] \
        [--out tests/fixtures/v262_recorded_scan]

`--source` is a copy of production's market_data/daily_alpaca/ (the live
crawl's cache with DAILY_DELTA_FETCH=true), one file per name, named
<TICKER>.csv or the VM's <TICKER>_daily.csv.
data/backtest_cache/ is refused: the backtest cache is a different adjustment
basis and never the scan's input (docs/claude/known-traps.md, Two OHLCV
caches). Each copied file keeps its header and its last --rows data lines.
Tickers the VM's daily_alpaca/ does not carry (the regime ticker and the sector
ETFs) are named in --yfinance and fetched over the span the copied frames
cover, written in the same column shape (auto_adjust=True, matching the live
scan's yfinance frames; accepted for SPY, XOM, XLK and XLF). golden_hashes.json is computed with
the market_context.attach of the checkout this runs in -- record before V262-21.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "tests" / "fixtures" / "v262_recorded_scan"
DEFAULT_TICKERS = ("SPY", "AAPL", "MSFT", "NVDA", "JPM", "XOM", "XLK", "XLF")
DEFAULT_ROWS = 600
COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def refuse_backtest_cache(source: Path) -> None:
    if "backtest_cache" in Path(source).resolve().as_posix():
        raise SystemExit(f"refused: {source} is the backtest cache; record from the live "
                         "market_data/ cache (known-traps.md, Two OHLCV caches)")


def _source_file(source: Path, ticker: str) -> Path:
    """<TICKER>.csv, else the VM's <TICKER>_daily.csv."""
    for name in (f"{ticker}.csv", f"{ticker}_daily.csv"):
        if (source / name).is_file():
            return source / name
    raise SystemExit(f"missing {source / (ticker + '.csv')} (or {ticker}_daily.csv)")


def copy_frames(source: Path, out: Path, tickers: list[str], rows: int) -> dict[str, str]:
    """Header plus the last `rows` lines of each <TICKER>.csv; sha256 per written file."""
    out.mkdir(parents=True, exist_ok=True)
    digests: dict[str, str] = {}
    for ticker in tickers:
        src = _source_file(Path(source), ticker)
        lines = src.read_bytes().splitlines(keepends=True)
        data = b"".join(lines[:1] + lines[1:][-rows:])
        (out / f"{ticker}.csv").write_bytes(data)
        digests[ticker] = hashlib.sha256(data).hexdigest()
    return digests


def staged_span(directory: Path, tickers: list[str]) -> tuple[str, str]:
    """(earliest first date, latest last date) over the copied frames."""
    firsts, lasts = [], []
    for ticker in tickers:
        lines = (Path(directory) / f"{ticker}.csv").read_text(encoding="utf-8").splitlines()
        rows = [ln for ln in lines[1:] if ln.strip()]
        firsts.append(rows[0].split(",")[0])
        lasts.append(rows[-1].split(",")[0])
    return min(firsts), max(lasts)


def _yf_download(ticker: str, **kwargs):
    import yfinance
    return yfinance.download(ticker, progress=False, auto_adjust=True, **kwargs)


def fetch_yfinance(out: Path, tickers: list[str], start: str, end: str,
                   download=_yf_download) -> dict[str, str]:
    """Write <TICKER>.csv as Date,Open,High,Low,Close,Volume; sha256 per file."""
    out.mkdir(parents=True, exist_ok=True)
    digests: dict[str, str] = {}
    for ticker in tickers:
        df = download(ticker, start=start, end=end)
        if df is None or df.empty:
            raise SystemExit(f"yfinance returned nothing for {ticker}")
        if getattr(df.columns, "nlevels", 1) > 1:
            df = df.droplevel(1, axis=1)
        df = df[COLUMNS].astype(float)
        df.index.name = "Date"
        path = out / f"{ticker}.csv"
        df.to_csv(path, lineterminator="\n")
        digests[ticker] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digests


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _split_tickers(raw: str) -> list[str]:
    return [t.strip().upper() for t in raw.split(",") if t.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--tickers", default=",".join(DEFAULT_TICKERS))
    parser.add_argument("--yfinance", default="", help="tickers fetched, not copied")
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    refuse_backtest_cache(args.source)
    tickers = _split_tickers(args.tickers)
    fetched = _split_tickers(args.yfinance)
    copied = [t for t in tickers if t not in fetched]
    digests = copy_frames(args.source, args.out, copied, args.rows)
    if fetched:
        first, last = staged_span(args.out, copied)
        end = (date.fromisoformat(last) + timedelta(days=1)).isoformat()   # yfinance end is exclusive
        digests.update(fetch_yfinance(args.out, fetched, first, end))

    import pandas as pd
    sys.path.insert(0, str(REPO))
    from tests.scanning.test_enrichment_golden import enrich_frames, hash_frames, load_frames
    _write_json(args.out / "manifest.json", {
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "market_data_live",
        "sources": {**{t: "copied from production market_data/daily_alpaca/" for t in copied},
                    **{t: "yfinance daily, auto_adjust=True" for t in fetched}},
        "tickers": tickers, "rows": args.rows, "sha256": digests, "pandas": pd.__version__,
        "note": "never data/backtest_cache/; see sources for each frame's origin"})
    frames = load_frames(args.out)
    _write_json(args.out / "golden_hashes.json", hash_frames(enrich_frames(frames, frames[tickers[0]])))
    print(f"recorded {len(tickers)} frame(s) into {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
