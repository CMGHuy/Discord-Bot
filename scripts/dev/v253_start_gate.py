"""v253 start gate (plan V253-1): v252 merged, v249 state, Motion footprint, event sources.

    python scripts/dev/v253_start_gate.py [--root <repo>]

Exit 0 = pass (every v252 merge marker in place), 1 = blocked. Writes
logs/v253/footprint.txt either way and prints the report. Read-only
otherwise: it never edits a source file.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

V252_PRESENT = (
    "frontend/src/styles.scss",
    "frontend/src/styles/_motion.scss",
    "frontend/src/styles/_tokens.scss",
    "frontend/src/styles/_mixins.scss",
    "frontend/src/styles/_breakpoints.scss",
    "frontend/src/styles/_sb.scss",
    "frontend/src/app/ui/testing/component-css.ts",
    "frontend/src/app/ui/testing/compile-scss.ts",
    "frontend/src/app/ui/testing/scss-rules.ts",
    "frontend/src/app/shell/shell.component.scss",
    "frontend/src/app/shell/profile-menu.component.scss",
    "frontend/src/app/ui/async.component.scss",
)
V252_ABSENT = (
    "frontend/src/styles.css",
    "frontend/src/styles/motion.css",
    "frontend/src/styles/tokens.css",
    "frontend/src/app/shell/shell.css",
)
V249_MARKER = "frontend/src/app/ui/as-of-mark.ts"
FOOTPRINT_TOKENS = ("MotionService", "provideMotion", "data-motion", "--motion-scale",
                    "MotionMode", "MotionState")
_SOURCE_SUFFIXES = {".ts", ".html", ".scss", ".css"}
_INLINE_STYLES = re.compile(r"\bstyles\s*:\s*[`\[]")
_PM = "swingbot/core/planning/plan_manager.py"
# Handoff 10's event-source table, one source-text check per row (label, file, regex).
EVENT_SOURCES = (
    ("stop-hit reasons are loss/scratch/tp1_runner_be/tp1_runner_trail", _PM,
     r'_STOPPED_REASONS = frozenset\(\{"loss", "scratch", "tp1_runner_be", "tp1_runner_trail"\}\)'),
    ("TP1 moves the plan to PARTIAL (tp1_partial)", _PM, r'PlanStatus\.PARTIAL, reason="tp1_partial"'),
    ("TP2 closes the runner as tp1_runner_tp2", _PM, r'_close_runner\(plan, \w+, "tp1_runner_tp2"'),
    ("a whole-position TP1 close reads reason win", _PM, r'reason == "win"'),
    ("expiry cancels with reason expired", _PM, r'PlanStatus\.CANCELLED, reason="expired"'),
    ("invalidation cancels with reason invalidated", _PM, r'PlanStatus\.CANCELLED, reason="invalidated"'),
    ("plan ids are uuid4", "swingbot/core/planning/builders.py", r"plan_id=str\(uuid\.uuid4\(\)\)"),
    ("plan rows key on plan_id", "swingbot/admin/api_v1/trades.py", r'"id": plan\["plan_id"\]'),
    ("rows carry the original risk stop", "swingbot/admin/api_v1/trades.py",
     r'"risk_stop": plan\.get\("stop_loss"\)'),
    ("TradeRow.status reaches the client", "frontend/src/app/api/models.ts", r"^  status: string;"),
)


def v252_missing(root: Path) -> list[str]:
    """Every v252 merge marker not in place, one readable line each."""
    missing = [f"missing {p}" for p in V252_PRESENT if not (root / p).is_file()]
    missing += [f"still present {p}" for p in V252_ABSENT if (root / p).exists()]
    menu = root / "frontend/src/app/shell/profile-menu.ts"
    if menu.is_file() and _INLINE_STYLES.search(menu.read_text(encoding="utf-8")):
        missing.append("inline styles: still in frontend/src/app/shell/profile-menu.ts")
    return missing


def v249_state(root: Path) -> str:
    return "built" if (root / V249_MARKER).is_file() else "unbuilt"


def _sources(root: Path):
    src = root / "frontend/src"
    if not src.is_dir():
        return
    for path in sorted(src.rglob("*")):
        if path.is_file() and path.suffix in _SOURCE_SUFFIXES:
            yield path


def motion_footprint(root: Path) -> dict[str, int]:
    """File (posix, relative to root) -> Motion-switch references, specs included."""
    counts: dict[str, int] = {}
    for path in _sources(root):
        text = path.read_text(encoding="utf-8", errors="replace")
        n = sum(text.count(token) for token in FOOTPRINT_TOKENS)
        if n:
            counts[path.relative_to(root).as_posix()] = n
    return counts


def event_sources(root: Path) -> list[tuple[str, bool]]:
    out = []
    for label, rel, pattern in EVENT_SOURCES:
        path = root / rel
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        out.append((label, re.search(pattern, text, re.MULTILINE) is not None))
    return out


def _report(root: Path, missing: list[str], footprint: dict[str, int]) -> str:
    lines = ["PASS: v252 merged" if not missing else "BLOCKED: v252 not merged"]
    lines += [f"  {m}" for m in missing]
    lines.append(f"v249: {v249_state(root)}")
    lines.append(f"footprint: {sum(footprint.values())} refs in {len(footprint)} files")
    lines += [f"  {n:4d}  {rel}" for rel, n in footprint.items()]
    lines.append("event sources:")
    lines += [f"  {'ok       ' if ok else 'NOT FOUND'}  {label}" for label, ok in event_sources(root)]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    root = Path(parser.parse_args(argv).root)
    missing = v252_missing(root)
    report = _report(root, missing, motion_footprint(root))
    out = root / "logs/v253/footprint.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(report, end="")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
