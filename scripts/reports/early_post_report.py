"""v263 V263-13: the rollout comparison over early_post_shadow.jsonl.

    python scripts/reports/early_post_report.py [--path P] [--since YYYY-MM-DD] [--json]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from swingbot.core.scanning import early_shadow

#: Spec section Rollout step 2: early posts missing from the shadow set, in percent.
PASS_EARLY_PCT = 5.0


def _key(row: dict) -> tuple:
    return row["ticker"], row["direction"]


def compare(rows: list[dict]) -> dict:
    """The rollout numbers, matching (ticker, direction) within each scan."""
    alerts = early_missing = shadow_missing = over_cap = 0
    for row in rows:
        shadow = {_key(r) for r in row["shadow"]}
        posted = {_key(r) for r in row["posted_early"] + row["end_pass"]}
        alerts += len(row["posted_early"]) + len(row["end_pass"])
        early_missing += sum(_key(r) not in shadow for r in row["posted_early"])
        shadow_missing += sum(_key(r) not in posted for r in row["shadow"])
        over_cap += row["heat_end_pct"] > row["cap_pct"] + 1e-9
    return {"scans": len(rows), "alerts": alerts, "early_not_in_shadow": early_missing,
            "early_not_in_shadow_pct": round(100 * early_missing / alerts, 2) if alerts else 0.0,
            "shadow_not_posted": shadow_missing,
            "max_heat_end_pct": max((r["heat_end_pct"] for r in rows), default=None),
            "cap_pct": rows[-1]["cap_pct"] if rows else None,
            "heat_over_cap_scans": over_cap}


def _load(path: str, since: str | None) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    return [r for r in rows if not since or r["ts"][:10] >= since]


def _verdict(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def _print_report(out: dict) -> None:
    for key, value in out.items():
        print(f"{key}: {value}")
    pct = out["early_not_in_shadow_pct"]
    print(f"early posted, not in shadow: {out['early_not_in_shadow']} of {out['alerts']} "
          f"({pct}%) -- {_verdict(pct <= PASS_EARLY_PCT)}")
    over = out["heat_over_cap_scans"]
    print(f"heat above the cap: {over} scan(s) -- {_verdict(over == 0)}")
    print("signal_to_post_s p50: read alert.posted from the v261 events")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Early-post rollout comparison")
    parser.add_argument("--path", default=early_shadow.SHADOW_PATH)
    parser.add_argument("--since", help="keep scans from this day on (YYYY-MM-DD)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = _load(args.path, args.since)
    if not rows:
        print(f"no early-post shadow rows in {args.path}")
        return 1
    if args.json:
        print(json.dumps(compare(rows), indent=2))
    else:
        _print_report(compare(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
