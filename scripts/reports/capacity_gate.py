#!/usr/bin/env python3
"""v276 capacity gate: pass A against a candidate pass (spec § Capacity gate).

Usage: python scripts/reports/capacity_gate.py \\
    --baseline logs/v276-capacity-A-<date>.jsonl \\
    --candidate logs/v276-capacity-B-<date>.jsonl [--json out.json]

Exit codes: 0 PASS, 1 FAIL, 3 INCOMPLETE (a pass shorter than a full NY
session), 2 bad arguments.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

MEM_FLOOR_MB = 300
SWAP_CEIL_MB = 200
SI_CEIL = 50
SCAN_FACTOR = 1.10
MIN_SAMPLES = 360
MIN_SCANS = 10

_EXIT = {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}
_REASONS = {
    "mem_available_min_mb": "min MemAvailable {value} MB < 300",
    "swap_used_max_mb": "swap used max {value} MB > 200",
    "si_mean": "si mean {value:.1f} >= 50",
    "scan_p95_s": "scan p95 {value} s > {bar} s (pass A {base} s x 1.10)",
    "restarted": "restarted: {names}",
    "oom_killed": "oom killed: {names}",
}
_NEXT = {
    "FAIL": "Next: roll this rollout step back (spec § Rollback) and give the partner "
            "both passes' numbers above.",
    "INCOMPLETE": "Next: repeat the short pass on the next full session; "
                  "nothing is rolled back.",
}


def load(path) -> list[dict]:
    """The sample lines of one pass; blank and undecodable lines are skipped."""
    lines = []
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            lines.append(json.loads(raw))
        except ValueError:
            continue
    return lines


def _pct(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None for no values."""
    if not values:
        return None
    return sorted(values)[math.ceil(q / 100 * len(values)) - 1]


def _distinct_scans(good: list[dict]) -> list[float]:
    """One duration per scan: the sampler's tail repeats a scan across samples."""
    by_at = {scan["at"]: scan["duration_s"] for line in good for scan in line["scans"]}
    return list(by_at.values())


def _restarted(good: list[dict]) -> list[str]:
    counts: dict[str, list[int]] = {}
    for line in good:
        for name, count in line["restarts"].items():
            counts.setdefault(name, []).append(count)
    return sorted(name for name, seen in counts.items() if max(seen) > min(seen))


def _oom(good: list[dict]) -> list[str]:
    return sorted({name for line in good for name in line["oom_killed"]})


def _measured(good: list[dict], scans: list[float]) -> dict:
    """The measured values of a pass; each is None when it has no good line."""
    if not good:
        return dict.fromkeys(("mem_available_min_mb", "swap_used_max_mb", "si_mean",
                              "scan_p95_s", "restarted", "oom_killed"))
    return {
        "mem_available_min_mb": min(line["mem_available_mb"] for line in good),
        "swap_used_max_mb": max(line["swap_used_mb"] for line in good),
        "si_mean": round(sum(line["si"] for line in good) / len(good), 1),
        "scan_p95_s": _pct(scans, 95),
        "restarted": _restarted(good),
        "oom_killed": _oom(good),
    }


def summary(lines: list[dict]) -> dict:
    good = [line for line in lines if "error" not in line]
    scans = _distinct_scans(good)
    values = _measured(good, scans)
    return {
        "samples": len(good),
        "errors": len(lines) - len(good),
        "mem_available_min_mb": values["mem_available_min_mb"],
        "swap_used_max_mb": values["swap_used_max_mb"],
        "si_mean": values["si_mean"],
        "scans": len(scans),
        "scan_p95_s": values["scan_p95_s"],
        "restarted": values["restarted"],
        "oom_killed": values["oom_killed"],
    }


def _coverage_reasons(label: str, pass_summary: dict) -> list[str]:
    floors = (("samples", MIN_SAMPLES), ("scans", MIN_SCANS))
    return [f"{label}: {pass_summary[key]} {key} < {floor}"
            for key, floor in floors if pass_summary[key] < floor]


def _check(name: str, value, bar, holds) -> dict:
    """A check with nothing measured (or no bar to hold it to) is not ok."""
    ok = value is not None and bar is not None and holds(value, bar)
    return {"name": name, "value": value, "bar": bar, "ok": ok}


def _checks(base: dict, cand: dict) -> list[dict]:
    base_p95 = base["scan_p95_s"]
    scan_bar = None if base_p95 is None else round(base_p95 * SCAN_FACTOR, 1)
    table = (
        ("mem_available_min_mb", MEM_FLOOR_MB, lambda value, bar: value >= bar),
        ("swap_used_max_mb", SWAP_CEIL_MB, lambda value, bar: value <= bar),
        ("si_mean", SI_CEIL, lambda value, bar: value < bar),
        ("scan_p95_s", scan_bar, lambda value, bar: value <= bar),
        ("restarted", [], lambda value, bar: not value),
        ("oom_killed", [], lambda value, bar: not value),
    )
    return [_check(name, cand[name], bar, holds) for name, bar, holds in table]


def _failure_reasons(checks: list[dict], base: dict) -> list[str]:
    """Reasons for the bars that were measured and broken."""
    reasons = []
    for check in checks:
        value, bar = check["value"], check["bar"]
        if check["ok"] or value is None or bar is None:
            continue
        names = ", ".join(value) if isinstance(value, list) else ""
        reasons.append(_REASONS[check["name"]].format(
            value=value, bar=bar, base=base["scan_p95_s"], names=names))
    return reasons


def verdict(baseline: list[dict], candidate: list[dict]) -> dict:
    base, cand = summary(baseline), summary(candidate)
    coverage = _coverage_reasons("baseline", base) + _coverage_reasons("candidate", cand)
    checks = _checks(base, cand)
    if coverage:
        outcome = "INCOMPLETE"
    elif all(check["ok"] for check in checks):
        outcome = "PASS"
    else:
        outcome = "FAIL"
    return {"verdict": outcome, "reasons": coverage + _failure_reasons(checks, base),
            "checks": checks, "baseline": base, "candidate": cand}


def _print_report(result: dict) -> None:
    print(f"{'':<22}{'pass A':>16}{'candidate':>16}")
    for key, base_value in result["baseline"].items():
        print(f"{key:<22}{str(base_value):>16}{str(result['candidate'][key]):>16}")
    print(f"verdict: {result['verdict']}")
    for reason in result["reasons"]:
        print(f"  {reason}")
    if result["verdict"] in _NEXT:
        print(_NEXT[result["verdict"]])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", required=True, help="pass A JSONL")
    parser.add_argument("--candidate", required=True, help="pass B, C or D JSONL")
    parser.add_argument("--json", help="also write the verdict dict here")
    args = parser.parse_args(argv)
    result = verdict(load(args.baseline), load(args.candidate))
    _print_report(result)
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return _EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
