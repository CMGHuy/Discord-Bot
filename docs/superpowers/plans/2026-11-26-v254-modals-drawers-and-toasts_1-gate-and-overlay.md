# v254 Part 1 — Start gate and site census, pointer signal and overlay mixins, backdrop by pointer

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md)
**Index:** [2026-11-26-v254-modals-drawers-and-toasts_0-index.md](2026-11-26-v254-modals-drawers-and-toasts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions all live there and bind every task below.

Tasks V254-1..V254-3. Run strictly in id order. Every frontend path below is
the **post-v252/v253** form (V254-1 stops with `BLOCKED` when those are not
merged); bullets marked "(v252 creates it)" name files that do not exist on
`main` at writing time. Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (the `--include`
path is relative to `frontend/`); Python tests with
`python scripts/dev/testrun.py file <test>`. No task runs the full suite or the
whole frontend run; CI does.

Style readers used below (all from v252): `componentCss(srcRelPath, selector?)`
in `ui/testing/component-css.ts` takes a path relative to `frontend/src/`
(`'app/ui/layout.ts'`) and returns the compiled `.component.scss`;
`compileScssFile(srcRelPath)` and `compileScss(source)` live in
`ui/testing/compile-scss.ts`; `allStyleSources()` (every `.scss` under
`src/`, `{ name, source }` with `name` relative to `src/`, e.g.
`styles/_motion.scss`) and `stripComments()` live in `ui/testing/all-sources.ts`.
Sass's expanded output puts top-level rules at column 0 and nests a
`@media`/`@supports` body by two spaces; the tests below flatten whitespace
before comparing.

# Phase 1 — Gate, foundations and backdrop

### Task V254-1: Start gate: v252/v253 markers, V253-19 state, confirm-site census

**Model:** sonnet — a standalone read-only script with tmp-tree tests; no cross-module design.

**Files:**
- Create: `scripts/dev/v254_start_gate.py`
- Create: `tests/dev/test_v254_start_gate.py`
- Modify: `docs/superpowers/specs/2026-11-26-v254-modals-drawers-and-toasts-design.md` (append `## Results`)
- Artefact (not committed; `logs/` is ignored): `logs/v254/confirm-sites.txt`

**Interfaces:**
- Consumes: nothing.
- Produces: `missing_dependencies(root: Path) -> list[str]`; `class ConfirmSite(NamedTuple): file: str; line: int; title: str` (`file` posix, relative to `frontend/src/app`); `confirm_sites(root: Path) -> list[ConfirmSite]` (non-spec `.ts` under `frontend/src/app`, sorted by file then line); `census_diff(sites: list[ConfirmSite]) -> list[str]`; `v253_19_merged(root: Path) -> bool`; `EXPECTED_SITES` (Handoff 6 as `(file, title, require_hold)` triples); CLI exit 0 pass / 1 blocked; `logs/v254/confirm-sites.txt` (V254-6 and V254-7 read its `file:line` column to find each site after v252/v253 moved the lines).

Why: v254 edits the post-v252 SCSS tree and v253's `MotionService.animate`,
`AttentionService.announce` and `DataTable.rowAttention` (index Handoff 9);
building on `main`'s inline styles would undo v252. The census proves Handoff
6's 17-site table still matches the code before V254-6/V254-7 stamp a
`[requireHold]` value on each site; a mismatch is the controller's call, never
a silent table edit.

- [ ] **Step 1: Write the failing tests**

```python
# tests/dev/test_v254_start_gate.py
"""v254 V254-1: the start gate reads a repo tree and decides pass / blocked."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "v254_start_gate", Path(__file__).resolve().parents[2] / "scripts/dev/v254_start_gate.py")
gate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gate)

APP = "frontend/src/app"


def _touch(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _merged_tree(root: Path) -> None:
    for rel in gate.PRESENT:
        _touch(root, rel)
    _touch(root, f"{APP}/ui/confirm-dialog.ts", "@Component({ styleUrl: './confirm-dialog.component.scss' })\n")
    _touch(root, f"{APP}/ui/motion/motion.service.ts", "readonly animate = signal(true);\n")
    _touch(root, f"{APP}/ui/data-table/data-table.ts", "rowAttention = input(null);\n")
    _touch(root, f"{APP}/ui/attention/attention.service.ts", "announce(cue: AttentionCue): void {}\n")


def _sites_tree(root: Path) -> None:
    by_file: dict[str, list[str]] = {}
    for file, title, _hold in gate.EXPECTED_SITES:
        by_file.setdefault(file, []).append(title)
    for file, titles in by_file.items():
        tags = "\n".join(f'<sb-confirm-dialog\n  title="{t}"\n  (confirmed)="go()" />' for t in titles)
        _touch(root, f"{APP}/{file}", f"template: `\n{tags}\n`\n")


def test_a_merged_tree_misses_nothing(tmp_path):
    _merged_tree(tmp_path)
    assert gate.missing_dependencies(tmp_path) == []


def test_an_empty_tree_misses_every_file_and_every_required_text(tmp_path):
    expected = [f"missing {p}" for p in gate.PRESENT]
    expected += [label for _rel, _pattern, must, label in gate.TEXT_MARKERS if must]
    assert gate.missing_dependencies(tmp_path) == expected


def test_inline_styles_in_the_confirm_dialog_block(tmp_path):
    _merged_tree(tmp_path)
    _touch(tmp_path, f"{APP}/ui/confirm-dialog.ts", "@Component({ styles: `dialog {}` })\n")
    assert gate.missing_dependencies(tmp_path) == ["v252: inline styles: still in ui/confirm-dialog.ts"]


def test_a_motion_service_still_on_active_blocks(tmp_path):
    _merged_tree(tmp_path)
    _touch(tmp_path, f"{APP}/ui/motion/motion.service.ts", "readonly animate = 1; active() { return true; }\n")
    assert gate.missing_dependencies(tmp_path) == ["V253-4: MotionService.active( still present"]


def test_confirm_sites_read_title_and_line_and_skip_specs(tmp_path):
    _touch(tmp_path, f"{APP}/a/page.ts", (
        "template: `\n"
        "  <sb-confirm-dialog\n"
        '    [open]="x() > 0"\n'
        '    [title]="closeAllTitle()"\n'
        '    [attr.title]="decoy"\n'
        "  />\n"
        '  <sb-confirm-dialog title="Restart the bot" (confirmed)="a > b && go()" />\n'
        "`\n"))
    _touch(tmp_path, f"{APP}/a/page.spec.ts", '<sb-confirm-dialog title="fixture" />')
    _touch(tmp_path, f"{APP}/b/no-title.ts", "<sb-confirm-dialog [open]=\"true\" />")
    assert gate.confirm_sites(tmp_path) == [
        gate.ConfirmSite("a/page.ts", 2, "closeAllTitle()"),
        gate.ConfirmSite("a/page.ts", 7, "Restart the bot"),
        gate.ConfirmSite("b/no-title.ts", 1, ""),
    ]


def test_confirm_sites_of_a_tree_without_frontend_is_empty(tmp_path):
    assert gate.confirm_sites(tmp_path) == []


def test_the_expected_census_has_no_diff(tmp_path):
    _sites_tree(tmp_path)
    assert len(gate.confirm_sites(tmp_path)) == 17
    assert gate.census_diff(gate.confirm_sites(tmp_path)) == []


def test_census_diff_names_an_extra_and_a_missing_site():
    sites = [gate.ConfirmSite(f, 1, t) for f, t, _h in gate.EXPECTED_SITES[1:]]
    sites.append(gate.ConfirmSite("workspaces/new/new.ts", 9, "Delete everything?"))
    first_file, first_title, _ = gate.EXPECTED_SITES[0]
    assert gate.census_diff(sites) == [
        "unexpected site workspaces/new/new.ts :: Delete everything?",
        f"missing site {first_file} :: {first_title}",
    ]


def test_the_handoff_table_holds_17_sites_in_9_files_with_3_plain_clicks():
    assert len(gate.EXPECTED_SITES) == 17
    assert len({f for f, _t, _h in gate.EXPECTED_SITES}) == 9
    assert sorted(t for _f, t, hold in gate.EXPECTED_SITES if not hold) == [
        "Discard unsaved settings?", "Remove from the watchlist", "Stage these parameters?"]


def test_v253_19_merged_reads_the_audit_flag(tmp_path):
    assert gate.v253_19_merged(tmp_path) is False
    _touch(tmp_path, gate.V253_19_FILE, "const FLAGS = ['--widths'];\n")
    assert gate.v253_19_merged(tmp_path) is False
    _touch(tmp_path, gate.V253_19_FILE, "if (args.includes('--mid-transition')) {}\n")
    assert gate.v253_19_merged(tmp_path) is True


def test_main_exits_1_and_still_writes_the_census_when_blocked(tmp_path, capsys):
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert (tmp_path / "logs/v254/confirm-sites.txt").is_file()
    assert capsys.readouterr().out.startswith("BLOCKED")


def test_main_exits_1_on_a_merged_tree_whose_census_differs(tmp_path, capsys):
    _merged_tree(tmp_path)
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert "missing site" in capsys.readouterr().out


def test_main_exits_0_on_a_merged_tree_with_the_expected_census(tmp_path, capsys):
    _merged_tree(tmp_path)
    _sites_tree(tmp_path)
    assert gate.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("PASS")
    assert "V253-19: not merged" in out
    census = (tmp_path / "logs/v254/confirm-sites.txt").read_text(encoding="utf-8")
    assert "hold=true " in census and "hold=false" in census


def test_the_live_repo_matches_handoff_6():
    """The real tree: the census V254-6/V254-7 rely on."""
    root = Path(__file__).resolve().parents[2]
    assert gate.census_diff(gate.confirm_sites(root)) == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_v254_start_gate.py`
Expected: FAIL — `FileNotFoundError` / `No such file` for `scripts/dev/v254_start_gate.py`.

- [ ] **Step 3: Write the script**

`EXPECTED_SITES` and the markers are copied verbatim from index Handoff 6 and
Handoff 9; titles are the attribute values exactly as the templates write
them (checked on `main` 2026-11-27).

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_v254_start_gate.py`
Expected: PASS (14 tests). `python scripts/dev/complexity_gate.py` reports no new function at or above 15.

- [ ] **Step 5: Run the gate on the worktree**

Run: `python scripts/dev/v254_start_gate.py`
- A `missing …` / `V253-… missing` / `still present` / `inline styles` line: stop the plan here and return `BLOCKED: v252/v253 not merged — <the lines>` to the controller. Nothing below runs.
- An `unexpected site` / `missing site` line: stop and return `BLOCKED: confirm census differs from Handoff 6 — <the lines>`. Never edit `EXPECTED_SITES` to make it pass; the controller decides each new site's `requireHold`.
- Exit 0: continue. `V253-19: not merged` is not a block here (only V254-18 waits for it).

- [ ] **Step 6: Record the results in the spec**

Append to the end of `docs/superpowers/specs/2026-11-26-v254-modals-drawers-and-toasts-design.md`
(a new section; the spec has no `## Results` yet). Fill the bracketed values
from `logs/v254/confirm-sites.txt` — every site line, not a sample:

```markdown
## Results

### V254-1 start gate (<YYYY-MM-DD>, <short HEAD sha>)

- **Dependencies:** v252 Part 1 and v253 through V253-14 merged (every marker
  of `scripts/dev/v254_start_gate.py` present). **V253-19:** <merged | not
  merged; V254-18 waits for it>.
- **Confirm sites:** 17 production sites in 9 files, equal to the plan's
  Handoff 6. `requireHold` per site (rule: spec §2's minimum list, then
  "destructive" = loses data or state the partner cannot restore from the UI;
  Q1 ruled by the partner, Q2 by the controller, 2026-11-27):

  | Site (file:line at this HEAD) | Title | `requireHold` |
  |---|---|---|
  | <every census line: file:line> | <title> | <true/false> |

  The spec's "24 uses in 14 files" counted spec fixtures and negative scans
  as well; the census above is the source of truth.
```

- [ ] **Step 7: Commit**

```bash
git add scripts/dev/v254_start_gate.py tests/dev/test_v254_start_gate.py
git commit -m "feat(dev): v254 start gate -- v252/v253 markers, V253-19 state, confirm-site census (V254-1)"
git add docs/superpowers/specs/2026-11-26-v254-modals-drawers-and-toasts-design.md
git commit -m "docs(v254): record start-gate results -- 17 confirm sites and their requireHold (V254-1)"
```

### Task V254-2: Pointer signal, named overlay mixins, `--scrim-blur` token

**Model:** sonnet — additive foundations (one signal, one test helper, four mixins, one token) each pinned by an existing gate; no design choice left open.

**Files:**
- Modify: `frontend/src/app/ui/breakpoints.ts` (`FINE_POINTER_QUERY`, `ViewportService.finePointer`)
- Modify: `frontend/src/app/ui/breakpoints.spec.ts` (a new describe)
- Create: `frontend/src/app/ui/testing/viewport-stub.ts`
- Create: `frontend/src/app/ui/testing/viewport-stub.spec.ts`
- Modify: `frontend/src/app/ui/data-table/testing/reachability.ts` (`phoneViewport()` delegates to `viewportStub('xs')`)
- Modify (v252 creates it): `frontend/src/styles/_breakpoints.scss` (three mixins)
- Modify (v252 creates it): `frontend/src/styles/_mixins.scss` (one mixin)
- Modify (v252 creates it): `frontend/src/app/ui/scss-foundation.spec.ts` (three `QUERIES` rows, one describe)
- Modify (v252 creates it): `frontend/src/styles/_palette.scss` (two alpha entries)
- Modify (v252 creates it): `frontend/src/styles/_tokens.scss` (`--scrim-blur` in tier 2 and in the Navy block; header and Navy comment count)
- Modify: `frontend/src/app/ui/testing/theme-tokens.ts` (`NAVY_TOKENS` gains `--scrim-blur`; not in the ledger's file list, needed because `tokens.spec.ts` checks the Navy block against it both ways)
- Modify: `frontend/src/app/ui/tokens.spec.ts` (`REQUIRED`, the Graphite and Navy tables, the header case)
- Modify (regenerated, never hand-edited): `tests/charts/resolved_tokens.json`

**Interfaces:**
- Consumes: V252-3 `compileScss`, `_breakpoints.scss`/`_mixins.scss`/`_sb.scss` and the `withSb()` helper in `scss-foundation.spec.ts`; V252-5 `allStyleSources()`, `stripComments()` (`ui/testing/all-sources.ts`); V252-4 `_palette.scss`/`_tokens.scss` and `python scripts/dev/dump_tokens.py`.
- Produces:
  - `export const FINE_POINTER_QUERY = '(pointer: fine)'` and `ViewportService.finePointer: Signal<boolean>` (`ui/breakpoints.ts`): true when the primary pointer is fine (mouse, trackpad); `false` where `matchMedia` is missing (jsdom). V254-12 and V254-13 read it (no divider and a fixed 60/40 split on a coarse pointer).
  - `viewportStub(viewport: Viewport, opts?: { finePointer?: boolean }): Partial<ViewportService>` (`ui/testing/viewport-stub.ts`): `viewport`, `isPhone`, `isNarrow`, `finePointer` as signals, derived the way `ViewportService` derives them; `finePointer` defaults to `false`. Tests provide it with `{ provide: ViewportService, useValue: viewportStub('lg', { finePointer: true }) }`. `phoneViewport()` (reachability.ts) keeps its signature and returns `{ provide: ViewportService, useValue: viewportStub('xs') }`.
  - Mixins (via `@use 'sb' as *;`): `fine-pointer` → `@media (pointer: fine)`, `coarse-pointer` → `@media (pointer: coarse)`, `reduced-transparency` → `@media (prefers-reduced-transparency: reduce)` (all in `_breakpoints.scss`), `supports-backdrop-blur` → `@supports (backdrop-filter: blur(1px))` (in `_mixins.scss`). V254-3 and later tasks write these queries only through them.
  - Tokens: palette `--graphite-950-a45: rgba(13, 15, 18, 0.45)`, `--doctena-950-a45: rgba(0, 19, 31, 0.45)`; tier 2 `--scrim-blur: var(--graphite-950-a45)`, re-pointed in Navy to `var(--doctena-950-a45)`. V254-3 paints the blurred backdrop with it.

Why: spec §3 (D6) gates the blur on a fine pointer, `@supports` and
`prefers-reduced-transparency`, and §1.2 drops the divider on a coarse
pointer. v252 named every width query but none of these (index Handoff 4);
`rawMediaPx` rejects only px, so without named mixins each component would
write them raw. `reduced-transparency` is an override (`reduce`), never a
`no-preference` gate, so a browser that lacks the feature still blurs.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/breakpoints.spec.ts`, extend the imports
(`provideZonelessChangeDetection` from `@angular/core`, `TestBed` from
`@angular/core/testing`, `afterEach` from `vitest`, and `FINE_POINTER_QUERY`,
`ViewportService` from `./breakpoints`) and append:

```ts
describe('ViewportService.finePointer (v254 §1.2, §3)', () => {
  type Listener = (event: { matches: boolean }) => void;
  const original = window.matchMedia;
  let listeners: Map<string, Listener>;

  function fakeMatchMedia(fine: boolean): void {
    listeners = new Map();
    window.matchMedia = ((query: string) => ({
      matches: query === FINE_POINTER_QUERY ? fine : false,
      media: query,
      addEventListener: (_type: string, listener: Listener) => listeners.set(query, listener),
      removeEventListener: () => undefined,
    })) as unknown as typeof window.matchMedia;
  }

  function service(): ViewportService {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    return TestBed.inject(ViewportService);
  }

  afterEach(() => {
    window.matchMedia = original;
    TestBed.resetTestingModule();
  });

  it('asks the OS for (pointer: fine)', () => {
    expect(FINE_POINTER_QUERY).toBe('(pointer: fine)');
  });

  it('is false where matchMedia is missing, as in jsdom', () => {
    (window as { matchMedia?: unknown }).matchMedia = undefined;
    expect(service().finePointer()).toBe(false);
  });

  it('reads the query at start: true on a mouse', () => {
    fakeMatchMedia(true);
    expect(service().finePointer()).toBe(true);
  });

  it('reads the query at start: false on touch', () => {
    fakeMatchMedia(false);
    expect(service().finePointer()).toBe(false);
  });

  it('follows the query when the pointer changes (a tablet docks a mouse, then undocks)', () => {
    fakeMatchMedia(false);
    const viewport = service();
    listeners.get(FINE_POINTER_QUERY)!({ matches: true });
    expect(viewport.finePointer()).toBe(true);
    listeners.get(FINE_POINTER_QUERY)!({ matches: false });
    expect(viewport.finePointer()).toBe(false);
  });

  it('keeps the four width listeners and adds exactly one pointer listener', () => {
    fakeMatchMedia(true);
    service();
    expect([...listeners.keys()]).toEqual([
      ...Object.values(BREAKPOINTS).map((value) => `(min-width: ${value}px)`),
      FINE_POINTER_QUERY,
    ]);
  });
});
```

Create `frontend/src/app/ui/testing/viewport-stub.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { Viewport, ViewportService } from '../breakpoints';
import { phoneViewport } from '../data-table/testing/reachability';
import { viewportStub } from './viewport-stub';

describe('viewportStub (v254)', () => {
  afterEach(() => TestBed.resetTestingModule());

  it.each<[Viewport, boolean, boolean]>([
    ['xs', true, true],
    ['sm', false, true],
    ['md', false, false],
    ['lg', false, false],
    ['xl', false, false],
  ])('%s reads isPhone %s and isNarrow %s, as ViewportService derives them', (viewport, phone, narrow) => {
    const stub = viewportStub(viewport);
    expect(stub.viewport!()).toBe(viewport);
    expect(stub.isPhone!()).toBe(phone);
    expect(stub.isNarrow!()).toBe(narrow);
  });

  it('is a coarse pointer unless told otherwise', () => {
    expect(viewportStub('lg').finePointer!()).toBe(false);
    expect(viewportStub('lg', { finePointer: true }).finePointer!()).toBe(true);
    expect(viewportStub('xl', { finePointer: false }).finePointer!()).toBe(false);
  });

  it('backs phoneViewport(), which still provides a phone with a coarse pointer', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), phoneViewport()] });
    const viewport = TestBed.inject(ViewportService);
    expect([viewport.viewport(), viewport.isPhone(), viewport.isNarrow(), viewport.finePointer()])
      .toEqual(['xs', true, true, false]);
  });
});
```

In `frontend/src/app/ui/scss-foundation.spec.ts`, append three rows to the
`QUERIES` table of `describe('v252 §1.3: _breakpoints.scss mirrors BREAKPOINTS')`:

```ts
    ['fine-pointer', '(pointer: fine)'],
    ['coarse-pointer', '(pointer: coarse)'],
    ['reduced-transparency', '(prefers-reduced-transparency: reduce)'],
```

add `import { allStyleSources, stripComments } from './testing/all-sources';`
(merge into an existing import from that module if there is one) and append:

```ts
describe('v254 §3: the overlay queries are named once', () => {
  it('@include supports-backdrop-blur is @supports (backdrop-filter: blur(1px))', () => {
    expect(withSb('a { @include supports-backdrop-blur { color: red; } }'))
      .toBe('@supports (backdrop-filter: blur(1px)) { a { color: red; } }');
  });

  it('nests: a fine pointer that supports the blur', () => {
    expect(withSb('a { @include fine-pointer { @include supports-backdrop-blur { color: red; } } }'))
      .toBe('@media (pointer: fine) { @supports (backdrop-filter: blur(1px)) { a { color: red; } } }');
  });

  it('writes a bare pointer query, the transparency query and the backdrop-filter test only in the two partials', () => {
    const RAW = /@media\s*\(pointer:\s*(?:fine|coarse)\)\s*\{|prefers-reduced-transparency|@supports\s*\(\s*backdrop-filter/;
    const HOMES = ['styles/_breakpoints.scss', 'styles/_mixins.scss'];
    const offenders = allStyleSources()
      .filter(({ name, source }) => !HOMES.includes(name) && RAW.test(stripComments(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
});
```

In `frontend/src/app/ui/tokens.spec.ts`:

1. `REQUIRED`: add `'--scrim-blur',` on the line after `'--scrim',`.
2. `describe('v195 §1.1: the Graphite palette')` `EXPECTED`: after the
   `--overlay-dim` row add
   `['--scrim-blur', '--graphite-950-a45', 'rgba(13, 15, 18, 0.45)'],`.
3. `describe('v240: the Navy block (doctena night)')` `NAVY`: after the
   `--overlay-dim` row add
   `['--scrim-blur', '--doctena-950-a45', 'rgba(0, 19, 31, 0.45)'],`.
4. In `states the Navy rule in the tokens.css header`, replace
   `expect(header).toMatch(/twenty tokens/i);` with
   `expect(header).toMatch(/twenty-one tokens/i);` and add
   `expect(header).toContain('--scrim-blur');`.

- [ ] **Step 2: Run the specs to verify they fail**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/breakpoints.spec.ts \
  --include src/app/ui/testing/viewport-stub.spec.ts --include src/app/ui/scss-foundation.spec.ts \
  --include src/app/ui/tokens.spec.ts
```
Expected: FAIL — `FINE_POINTER_QUERY` / `./viewport-stub` cannot be resolved; `Undefined mixin` for `fine-pointer`, `coarse-pointer`, `reduced-transparency`, `supports-backdrop-blur`; the token cases fail on the missing `--scrim-blur`.

- [ ] **Step 3: Add the pointer signal**

In `frontend/src/app/ui/breakpoints.ts` export
`FINE_POINTER_QUERY = '(pointer: fine)'` (with a one-line doc: the primary
pointer is a mouse or trackpad; spec v254 §1.2, §3). In `ViewportService` add
a private `signal(false)` and expose it as `readonly finePointer` (read-only,
documented: false where `matchMedia` is missing, as in jsdom and SSR). In the
constructor, after the existing early return and the breakpoint loop, read
`window.matchMedia(FINE_POINTER_QUERY)`: set the signal from `.matches`, then
`addEventListener('change', (event) => …set(event.matches))`. The width
listeners stay byte for byte.

- [ ] **Step 4: Add the stub and point `phoneViewport()` at it**

`frontend/src/app/ui/testing/viewport-stub.ts`:

```ts
import { signal } from '@angular/core';

import { Viewport, ViewportService } from '../breakpoints';

/**
 * A `ViewportService` for specs (v254). jsdom never matches a media query,
 * so a spec that needs a width or a pointer provides this instead:
 * `{ provide: ViewportService, useValue: viewportStub('lg', { finePointer: true }) }`.
 * isPhone/isNarrow are derived exactly as the service derives them.
 */
export function viewportStub(viewport: Viewport, opts: { finePointer?: boolean } = {}): Partial<ViewportService> {
  return {
    viewport: signal(viewport),
    isPhone: signal(viewport === 'xs'),
    isNarrow: signal(viewport === 'xs' || viewport === 'sm'),
    finePointer: signal(opts.finePointer ?? false),
  };
}
```

In `frontend/src/app/ui/data-table/testing/reachability.ts`, `phoneViewport()`
keeps its doc comment (add "and a coarse pointer") and its `Provider` return
type, and becomes `return { provide: ViewportService, useValue: viewportStub('xs') };`
with `import { viewportStub } from '../../testing/viewport-stub';`. Drop the
now-unused `signal` and `Viewport` imports if nothing else in the file uses them.

- [ ] **Step 5: Add the mixins**

At the end of `frontend/src/styles/_breakpoints.scss`:

```scss
// v254 §1.2, §3: the pointer and transparency queries, named so no component
// writes them raw (scss-foundation.spec.ts scans for that). Not width queries,
// so they carry no $sm..$xl.
@mixin fine-pointer { @media (pointer: fine) { @content; } }
@mixin coarse-pointer { @media (pointer: coarse) { @content; } }
// An override, never a `no-preference` gate: a browser without the feature
// keeps the default (the blur), and only an explicit `reduce` removes it.
@mixin reduced-transparency { @media (prefers-reduced-transparency: reduce) { @content; } }
```

At the end of `frontend/src/styles/_mixins.scss`:

```scss
// v254 §3: the one feature test for a blurred backdrop. Without support the
// backdrop keeps the plain --scrim dim.
@mixin supports-backdrop-blur {
  @supports (backdrop-filter: blur(1px)) {
    @content;
  }
}
```

- [ ] **Step 6: Add the token**

`frontend/src/styles/_palette.scss`, in the alpha-entries group right after
`--doctena-950-a72: …;`:

```scss
  --graphite-950-a45: rgba(13, 15, 18, 0.45);
  --doctena-950-a45: rgba(0, 19, 31, 0.45);
```

`frontend/src/styles/_tokens.scss`:

1. Tier 2, right after `--scrim: var(--overlay-dim);`:

```scss
  /* v254 §3 (D6): the lighter dim behind a modal when the backdrop is also
   * blurred (a fine pointer that supports backdrop-filter). The blur carries
   * the separation, so the dim drops from 0.72 to 0.45; everywhere else the
   * backdrop stays on --scrim. */
  --scrim-blur: var(--graphite-950-a45);
```

2. The Navy block, right after `--overlay-dim: var(--doctena-950-a72);`:
   `  --scrim-blur: var(--doctena-950-a45);`
3. The header paragraph: `The Navy list is named, twenty tokens:` becomes
   `The Navy list is named, twenty-one tokens:` and `--overlay-dim, --border,`
   becomes `--overlay-dim, --scrim-blur, --border,` (rewrap the comment lines
   as needed). The Navy block's own comment: `Re-points exactly the twenty
   tokens` becomes `Re-points exactly the twenty-one tokens`.

`frontend/src/app/ui/testing/theme-tokens.ts`: in `NAVY_TOKENS` insert
`'--scrim-blur',` right after `'--overlay-dim',` (the list is in tokens.css
order).

- [ ] **Step 7: Regenerate the token fixture**

```bash
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
git diff --stat tests/charts/resolved_tokens.json
```
Expected: `--check` exits 0; the fixture diff adds exactly
`doctena-950-a45`, `graphite-950-a45` and `scrim-blur` (`"rgba(13, 15, 18, 0.45)"`)
and changes nothing else.

Run: `python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py` and
`python scripts/dev/testrun.py file tests/charts/test_chart_theme.py`
Expected: PASS.

- [ ] **Step 8: Run the specs to verify they pass**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/breakpoints.spec.ts \
  --include src/app/ui/testing/viewport-stub.spec.ts --include src/app/ui/scss-foundation.spec.ts \
  --include src/app/ui/tokens.spec.ts --include src/app/ui/contrast.spec.ts \
  --include src/app/ui/data-table/data-table.spec.ts
```
Expected: PASS. Then every other spec that provides `phoneViewport()` still
passes: `git grep -l "phoneViewport" -- frontend/src/app` and add each listed
`.spec.ts` as an `--include` to one more run; expected PASS.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/breakpoints.ts frontend/src/app/ui/breakpoints.spec.ts \
  frontend/src/app/ui/testing/viewport-stub.ts frontend/src/app/ui/testing/viewport-stub.spec.ts \
  frontend/src/app/ui/data-table/testing/reachability.ts
git commit -m "feat(ui): ViewportService.finePointer and a viewportStub test helper (V254-2)"
git add frontend/src/styles/_breakpoints.scss frontend/src/styles/_mixins.scss frontend/src/app/ui/scss-foundation.spec.ts
git commit -m "feat(ui): fine-pointer, coarse-pointer, reduced-transparency and supports-backdrop-blur mixins (V254-2)"
git add frontend/src/styles/_palette.scss frontend/src/styles/_tokens.scss frontend/src/app/ui/testing/theme-tokens.ts \
  frontend/src/app/ui/tokens.spec.ts tests/charts/resolved_tokens.json
git commit -m "feat(ui): --scrim-blur token at 0.45 in both themes (V254-2)"
```

### Task V254-3: Backdrop by pointer and overlay shape

**Model:** sonnet — three style edits pinned by compiled-CSS assertions; the specificity split between the global and component rules is decided below.

**Files:**
- Modify (v252 creates it): `frontend/src/styles/_motion.scss` (`@use 'sb' as *;` at the top; the backdrop rule)
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (the `MOTION` constant, the `#7` case, one new describe)
- Modify (v252 creates it): `frontend/src/app/ui/layout.drawer.component.scss` (`.drawer::backdrop`, `.drawer.elev-overlay` and its comment)
- Modify (v252 creates it): `frontend/src/app/ui/confirm-dialog.component.scss` (`dialog::backdrop`)
- Modify: `frontend/src/app/ui/elevation.spec.ts` (two cases in `describe('v195 Phase 2: one overlay surface')`)
- Modify: `frontend/src/app/ui/layout.spec.ts` (one new describe; the geometry tests stay untouched)
- Modify, only if the `@use` line breaks them: other specs that read `_motion.scss` as raw text (Step 6)

**Interfaces:**
- Consumes: V254-2 mixins `fine-pointer`, `reduced-transparency`, `supports-backdrop-blur` and the `--scrim-blur` token; v252 `componentCss`, `compileScssFile`, `allStyleSources`, `stripComments`, the post-v252 `DIALOG_CSS`/`DRAWER_CSS` constants of `elevation.spec.ts` (compiled `componentCss('app/ui/confirm-dialog.ts')` and `componentCss('app/ui/layout.ts', 'sb-drawer')`; if V252 named them differently, use the compiled twins that describe declares); v253's backdrop fade (`animation: sb-fade-in 200ms var(--ease-out) backwards;`, V253-5b).
- Produces: the backdrop selector list `sb-drawer dialog[open]::backdrop, sb-confirm-dialog dialog[open]::backdrop` in `_motion.scss` holds the only `backdrop-filter` declarations under `src/`: `blur(6px)` under `fine-pointer` + `supports-backdrop-blur`, `none` under `reduced-transparency`. Each overlay's own `::backdrop` rule paints `--scrim` and swaps to `--scrim-blur` under the same pair. `.drawer.elev-overlay` at ≥640px is `border-radius: var(--panel-radius) 0 0 var(--panel-radius)`. Tool drawers (tab-bar editor, Guide, Gallery) inherit all of it through `sb-drawer` with no edit (index Handoff 21).

Why: spec §3 (D6). Today a `blur(2px)` backdrop applies on every device
(index Handoff 3); a blur costs frames on low-end phones, and
`prefers-reduced-transparency` asks for none. Fine pointer + support gets a
stronger 6px blur over a lighter 0.45 dim; touch, no support and reduced
transparency keep the plain 0.72 `--scrim`. The fade-in stays.

Where each half lives: the `backdrop-filter` stays in `_motion.scss` beside
the fade (one rule for both hosts). The background cannot: Angular's
encapsulated `.drawer[_ngcontent-…]::backdrop` (specificity 0,2,1) outranks
the global `sb-drawer dialog[open]::backdrop` (0,1,3), so a global
`background` would never reach the drawer. Each component's existing
`::backdrop` rule therefore swaps its own background, under the same two
mixins, so the dim and the blur switch on the same condition.

Overlay shape (spec §3 "`--panel-radius` on their open edges and
`elevation(overlay)`"): the confirm dialog floats clear on every edge and
already takes `.elev-overlay`'s `border-radius: var(--panel-radius)` and
`--shadow-overlay` (the global twin of `elevation(overlay)`; component CSS may
not cast a shadow, `elevation.spec.ts` pins that). The phone sheet already
rounds its open top edge. The side drawer (≥640px) is the one change: its
open edge is the left one, so its top-left and bottom-left corners take the
radius, the way the sheet's top corners do.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/motion-css.spec.ts`:

1. The `MOTION` constant drops `@use` lines, so the parser's first rule does
   not swallow the new `@use 'sb' as *;`:
   `const MOTION = uncomment(read('src/styles/_motion.scss')).replace(/^@use\s[^;]+;\s*$/gm, '');`
2. Replace the case `fades and blurs the dialog backdrops in (#7)` with
   (the first body is v253's fade exactly as V253-5b left it; if v253 wrote
   another duration, keep v253's string):

```ts
  it('fades the dialog backdrops in and leaves the blur to the pointer rules (#7, v254 §3)', () => {
    for (const host of ['sb-drawer', 'sb-confirm-dialog']) {
      expect(bodiesFor(MOTION, `${host} dialog[open]::backdrop`)).toEqual([
        'animation: sb-fade-in 200ms var(--ease-out) backwards;',
        'backdrop-filter: blur(6px);',
        'backdrop-filter: none;',
      ]);
    }
  });
```

3. Add `import { compileScssFile } from './testing/compile-scss';` and
   `import { allStyleSources, stripComments } from './testing/all-sources';`
   (merge with existing imports) and append:

```ts
describe('v254 §3 (D6): the backdrop blurs on a fine pointer only', () => {
  const LIST = 'sb-drawer dialog[open]::backdrop, sb-confirm-dialog dialog[open]::backdrop';
  const COMPILED = compileScssFile('styles/_motion.scss').replace(/\s+/g, ' ');
  const FINE = `@media (pointer: fine) { @supports (backdrop-filter: blur(1px)) { ${LIST} { backdrop-filter: blur(6px); } } }`;
  const REDUCED = `@media (prefers-reduced-transparency: reduce) { ${LIST} { backdrop-filter: none; } }`;

  it('blurs 6px under a fine pointer where backdrop-filter is supported', () => {
    expect(COMPILED).toContain(FINE);
  });

  it('drops the blur under prefers-reduced-transparency, after the fine-pointer rule so it wins', () => {
    expect(COMPILED).toContain(REDUCED);
    expect(COMPILED.indexOf(REDUCED)).toBeGreaterThan(COMPILED.indexOf(FINE));
  });

  it('declares no other backdrop-filter: touch and unsupported browsers get no blur', () => {
    expect(COMPILED.match(/\{ backdrop-filter: [^;]+;/g)).toEqual([
      '{ backdrop-filter: blur(6px);',
      '{ backdrop-filter: none;',
    ]);
    expect(COMPILED).not.toContain('blur(2px)');
  });

  it('is the only file under src/ that declares backdrop-filter (tool drawers inherit it)', () => {
    const holders = allStyleSources()
      .filter(({ source }) => /^\s*backdrop-filter\s*:/m.test(stripComments(source)))
      .map(({ name }) => name);
    expect(holders).toEqual(['styles/_motion.scss']);
  });
});
```

In `frontend/src/app/ui/elevation.spec.ts`, inside
`describe('v195 Phase 2: one overlay surface')`, add (import
`compileScssFile` from `./testing/compile-scss` if the file does not yet):

```ts
  it('lightens the dim to --scrim-blur only where the backdrop blurs (v254 §3)', () => {
    const cases = [
      ['confirm-dialog', DIALOG_CSS, 'dialog::backdrop'],
      ['drawer', DRAWER_CSS, '.drawer::backdrop'],
    ] as const;
    for (const [name, css, selector] of cases) {
      const flat = css.replace(/\s+/g, ' ');
      const fine = `@media (pointer: fine) { @supports (backdrop-filter: blur(1px)) { ${selector} { background: var(--scrim-blur); } } }`;
      const reduced = `@media (prefers-reduced-transparency: reduce) { ${selector} { background: var(--scrim); } }`;
      expect(flat, name).toContain(fine);
      expect(flat, name).toContain(reduced);
      expect(flat.indexOf(reduced), name).toBeGreaterThan(flat.indexOf(fine));
      expect(flat.match(/var\(--scrim-blur\)/g), name).toHaveLength(1);
    }
  });

  it('keeps the confirm dialog on .elev-overlay: panel radius on every edge, the overlay shadow (v254 §3)', () => {
    expect(ruleOf(DIALOG_CSS, 'dialog')).not.toMatch(/border-radius|box-shadow/);
    const overlay = compileScssFile('styles.scss').match(/(?:^|\n)\.elev-overlay \{([^}]*)\}/)?.[1] ?? '';
    expect(overlay).toContain('border-radius: var(--panel-radius);');
    expect(overlay).toContain('box-shadow: var(--shadow-overlay);');
  });
```

The existing `dims behind a modal with the scrim token` case stays as is: the
first `::backdrop` rule in each compiled file is still the plain
`background: var(--scrim)`.

In `frontend/src/app/ui/layout.spec.ts` (import `componentCss` from
`./testing/component-css` if the file does not yet), append:

```ts
describe('sb-drawer overlay shape (v254 §3)', () => {
  const DRAWER = componentCss('app/ui/layout.ts', 'sb-drawer');
  /** A top-level rule's body (column 0 in Sass's expanded output), never one nested in @media. */
  const topLevel = (selector: string) => {
    const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return DRAWER.match(new RegExp(`^${esc} \\{([^}]*)\\}`, 'm'))?.[1].replace(/\s+/g, ' ').trim() ?? '';
  };

  it('rounds the side drawer on its open (left) edge only, from 640px', () => {
    expect(topLevel('.drawer.elev-overlay')).toBe(
      'border-radius: var(--panel-radius) 0 0 var(--panel-radius); border-width: 0 0 0 1px;',
    );
  });

  it('keeps the phone sheet rounded on its open (top) edge', () => {
    expect(DRAWER.replace(/\s+/g, ' ')).toContain(
      '.drawer.elev-overlay { border-radius: var(--panel-radius) var(--panel-radius) 0 0; border-width: 1px 0 0; }',
    );
  });
});
```

- [ ] **Step 2: Run the specs to verify they fail**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts \
  --include src/app/ui/elevation.spec.ts --include src/app/ui/layout.spec.ts
```
Expected: FAIL — the `#7` case still sees `backdrop-filter: blur(2px); …`; the
v254 describes find no `(pointer: fine)` rules and no `--scrim-blur`; the drawer
radius reads `border-radius: 0;`. Every pre-existing case passes.

- [ ] **Step 3: Rewrite the backdrop rule in `_motion.scss`**

Put `@use 'sb' as *;` as the first statement of `frontend/src/styles/_motion.scss`
(after the header comment, before any rule; Sass requires `@use` first). The
rule `sb-drawer dialog[open]::backdrop, sb-confirm-dialog dialog[open]::backdrop`
loses `backdrop-filter: blur(2px);` and keeps its fade; right after it add:

```scss
// v254 §3 (D6): blur only where it is cheap and wanted -- a fine pointer on a
// browser that supports it. Touch keeps the plain dim (a blur costs frames on
// low-end phones); reduced transparency removes it, and comes second so it
// wins. The lighter --scrim-blur dim lives in each overlay's own ::backdrop
// rule, whose encapsulated selector outranks this one.
@include fine-pointer {
  @include supports-backdrop-blur {
    sb-drawer dialog[open]::backdrop,
    sb-confirm-dialog dialog[open]::backdrop {
      backdrop-filter: blur(6px);
    }
  }
}
@include reduced-transparency {
  sb-drawer dialog[open]::backdrop,
  sb-confirm-dialog dialog[open]::backdrop {
    backdrop-filter: none;
  }
}
```

Do not touch v253's `@media (prefers-reduced-motion: reduce)` block (it keeps
the backdrop fade) and add no second one.

- [ ] **Step 4: Swap the dim in each overlay's `::backdrop` rule**

`frontend/src/app/ui/confirm-dialog.component.scss`, the `dialog::backdrop`
rule becomes:

```scss
dialog::backdrop {
  background: var(--scrim);
  // v254 §3 (D6): the lighter dim goes with the blur _motion.scss adds under
  // the same two conditions; reduced transparency keeps the plain dim.
  @include fine-pointer {
    @include supports-backdrop-blur {
      background: var(--scrim-blur);
    }
  }
  @include reduced-transparency {
    background: var(--scrim);
  }
}
```

`frontend/src/app/ui/layout.drawer.component.scss`: the `.drawer::backdrop`
rule gets the same body. The top-level `.drawer.elev-overlay` rule becomes
`border-radius: var(--panel-radius) 0 0 var(--panel-radius); border-width: 0 0 0 1px;`
and its comment is rewritten to say why:

```scss
// Right, top and bottom sit flush against the screen, so they keep no border;
// the left edge is the open one, against the page behind it, so it keeps the
// hairline and -- v254 §3, "--panel-radius on their open edges" -- its two
// corners take the panel radius, as the phone sheet's top corners do.
```

The phone sheet's `.drawer.elev-overlay` inside `@include phone` and every
width rule stay byte for byte.

- [ ] **Step 5: Run the specs to verify they pass**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts \
  --include src/app/ui/elevation.spec.ts --include src/app/ui/layout.spec.ts \
  --include src/app/ui/controls.spec.ts --include src/app/ui/scss-foundation.spec.ts
```
Expected: PASS, including every existing drawer geometry case in
`layout.spec.ts` (85dvh sheet, 85vw tablet, 80px drag) unchanged.

- [ ] **Step 6: Check every other raw reader of `_motion.scss`**

Run: `git grep -l "_motion.scss" -- 'frontend/src/app/*.spec.ts'` and run
every listed spec with one `--include` each (expect `motion-home`,
`stat-strip`, `spinner`, `button`, `primitives`, `tokens`, `toast-host`
among them). Expected: PASS. A spec that fails only because its raw-text
parser now meets the `@use 'sb' as *;` line gets the same
`.replace(/^@use\s[^;]+;\s*$/gm, '')` on its read and is re-run alone; any
other failure is a real regression to fix in `_motion.scss`, not in the spec.

- [ ] **Step 7: Budget and build**

```bash
node -e "const s=require('./frontend/node_modules/sass');for(const f of process.argv.slice(1))console.log(f, s.compile(f,{loadPaths:['frontend/src/styles'],style:'compressed'}).css.length)" \
  frontend/src/app/ui/layout.drawer.component.scss frontend/src/app/ui/confirm-dialog.component.scss
npm --prefix frontend run build > logs/v254/build-3.txt 2>&1; echo "build exit $?"
grep -n "anyComponentStyle\|ERROR" logs/v254/build-3.txt
```
Expected: each compressed size well under 8192 bytes (note the drawer's
figure in the commit body for V254-11, which adds the stepper CSS); build exit
0; no `anyComponentStyle` error and no new warning for either file.

- [ ] **Step 8: Look at it at the six widths**

With a local instance built from `.env` and the persistent profile signed in
(`node frontend/scripts/browse.mjs login --base <local>`; no credential on the
command line):

```bash
node frontend/scripts/browse.mjs shots --base <local> --out logs/v254/shots-3-drawer --path /ui \
  --widths 390,768,1023,1024,1440,1920 --click 'button:text-is("Open drawer")' --clip 'sb-drawer dialog'
node frontend/scripts/browse.mjs shots --base <local> --out logs/v254/shots-3-confirm --path /ui \
  --widths 390,768,1023,1024,1440,1920 --click 'button:text-is("Open confirm dialog")' --clip 'sb-confirm-dialog dialog'
```
Expected: every `.txt` starts with `page-scroll-x: 0`; at 390 the sheet's top
corners are rounded; from 768 the drawer's left corners are rounded and its
right edge is flush; the confirm dialog is rounded on all four corners at
every width. Any other change is a regression to fix before committing.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): blur the modal backdrop 6px on a fine pointer only, none under reduced transparency (V254-3)"
git add frontend/src/app/ui/layout.drawer.component.scss frontend/src/app/ui/confirm-dialog.component.scss \
  frontend/src/app/ui/elevation.spec.ts frontend/src/app/ui/layout.spec.ts
git commit -m "feat(ui): lighter --scrim-blur dim under the blur; side drawer rounds its open edge (V254-3)"
```
Add any spec Step 6 touched to the first commit.

