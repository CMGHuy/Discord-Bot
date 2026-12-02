# scripts/dev/v254_start_gate.py
"""v254 start gate (plan V254-1): v252 Part 1 and v253 merged, V253-19 state, confirm-site census.

    python scripts/dev/v254_start_gate.py [--root <repo>]

Exit 0 = pass (every dependency marker in place and the census equals the
plan's Handoff 6), 1 = blocked. Writes logs/v254/confirm-sites.txt either way
and prints the report. Read-only otherwise: it never edits a source file.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

APP = "frontend/src/app"
PRESENT = (
    f"{APP}/ui/testing/component-css.ts",
    "frontend/src/styles/_mixins.scss",
    "frontend/src/styles/_breakpoints.scss",
    "frontend/src/styles/_motion.scss",
    "frontend/src/styles/_palette.scss",
    "frontend/src/styles/_tokens.scss",
    f"{APP}/ui/confirm-dialog.component.scss",
    f"{APP}/ui/layout.drawer.component.scss",
    f"{APP}/shell/toast-host.component.scss",
    f"{APP}/ui/attention/attention.service.ts",
)
# (file, regex, must_match, label printed when the expectation fails)
TEXT_MARKERS = (
    (f"{APP}/ui/confirm-dialog.ts", r"\bstyles\s*:\s*[`\[]", False,
     "v252: inline styles: still in ui/confirm-dialog.ts"),
    (f"{APP}/ui/motion/motion.service.ts", r"\banimate\b", True, "V253-4: MotionService.animate missing"),
    (f"{APP}/ui/motion/motion.service.ts", r"\bactive\(", False, "V253-4: MotionService.active( still present"),
    (f"{APP}/ui/data-table/data-table.ts", r"\browAttention\b", True, "V253-14: DataTable.rowAttention missing"),
    (f"{APP}/ui/attention/attention.service.ts", r"\bannounce\(", True,
     "V253-13: AttentionService.announce( missing"),
)
V253_19_FILE = "frontend/scripts/layout-audit.mjs"
V253_19_FLAG = "--mid-transition"
# Index Handoff 6: (file under frontend/src/app, title as written, requireHold).
EXPECTED_SITES = (
    ("workspaces/analytics/tabs/tuning.ts", "Delete this proposal?", True),
    ("workspaces/analytics/tabs/tuning.ts", "Stage these parameters?", False),
    ("workspaces/dashboard/dashboard.ts", "closeAllTitle()", True),
    ("workspaces/gallery/gallery.ts", "Delete this?", True),
    ("workspaces/gallery/gallery.ts", "Clear the demo log?", True),
    ("workspaces/gallery/gallery.ts", "Halt trading?", True),
    ("workspaces/gallery/gallery.ts", "Delete this demo row?", True),
    ("workspaces/risk/risk.ts", "dialogTitle()", True),
    ("workspaces/system/system.ts", "Restart the bot", True),
    ("workspaces/system/system.ts", "Clear the log", True),
    ("workspaces/system/system.ts", "Discard unsaved settings?", False),
    ("workspaces/system/users-tab.ts", "'Delete ' + (deleting()?.username ?? '')", True),
    ("workspaces/trades/trade-detail.ts", "confirmTitle()", True),
    ("workspaces/trades/trades.ts", "confirmTitle()", True),
    ("workspaces/trades/trades.ts", "bulkTitle()", True),
    ("workspaces/trades/trades.ts", "Reset while the kill switch is tripped", True),
    ("workspaces/watchlist/watchlist.ts", "Remove from the watchlist", False),
)
# A tag up to its closing `>`, skipping any `>` inside a quoted attribute value.
_TAG = re.compile(r"""<sb-confirm-dialog\b((?:[^>"']|"[^"]*"|'[^']*')*)>""")
# `[title]="expr"` or a bare `title="text"`; never `[attr.title]` or `subtitle`.
_TITLE = re.compile(r'(?:\[title\]|(?<![\w\[\].-])title)="([^"]*)"')


class ConfirmSite(NamedTuple):
    file: str
    line: int
    title: str


def _text(root: Path, rel: str) -> str:
    path = root / rel
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def missing_dependencies(root: Path) -> list[str]:
    """Every v252/v253 marker not in place, one readable line each."""
    missing = [f"missing {p}" for p in PRESENT if not (root / p).is_file()]
    for rel, pattern, must, label in TEXT_MARKERS:
        if (re.search(pattern, _text(root, rel)) is not None) != must:
            missing.append(label)
    return missing


def v253_19_merged(root: Path) -> bool:
    return V253_19_FLAG in _text(root, V253_19_FILE)


def confirm_sites(root: Path) -> list[ConfirmSite]:
    app = root / APP
    if not app.is_dir():
        return []
    sites = []
    for path in app.rglob("*.ts"):
        if path.name.endswith(".spec.ts"):
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(app).as_posix()
        for match in _TAG.finditer(text):
            title = _TITLE.search(match.group(1))
            line = text.count("\n", 0, match.start()) + 1
            sites.append(ConfirmSite(rel, line, title.group(1) if title else ""))
    return sorted(sites)


def census_diff(sites: list[ConfirmSite]) -> list[str]:
    found = Counter((s.file, s.title) for s in sites)
    expected = Counter((f, t) for f, t, _hold in EXPECTED_SITES)
    lines = [f"unexpected site {f} :: {t}" for f, t in sorted((found - expected).elements())]
    lines += [f"missing site {f} :: {t}" for f, t in sorted((expected - found).elements())]
    return lines


def _census_lines(sites: list[ConfirmSite]) -> list[str]:
    hold = {(f, t): h for f, t, h in EXPECTED_SITES}
    out = []
    for site in sites:
        value = hold.get((site.file, site.title))
        label = "?    " if value is None else ("true " if value else "false")
        out.append(f"  hold={label}  {site.file}:{site.line}  {site.title}")
    return out


def _report(root: Path, missing: list[str], sites: list[ConfirmSite], diff: list[str]) -> str:
    lines = ["PASS: v252/v253 merged, census matches" if not (missing or diff) else "BLOCKED"]
    lines += [f"  {m}" for m in missing + diff]
    merged = v253_19_merged(root)
    lines.append(f"V253-19: {'merged' if merged else 'not merged (V254-18 waits for it)'}")
    lines.append(f"confirm sites: {len(sites)} in {len({s.file for s in sites})} files")
    lines += _census_lines(sites)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    root = Path(parser.parse_args(argv).root)
    missing = missing_dependencies(root)
    sites = confirm_sites(root)
    diff = census_diff(sites)
    report = _report(root, missing, sites, diff)
    out = root / "logs/v254/confirm-sites.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(report, end="")
    return 1 if missing or diff else 0


if __name__ == "__main__":
    sys.exit(main())
