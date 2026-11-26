# v252 Part 1 — tooling and foundation (V252-1..V252-4)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md](../specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md)
**Index:** [2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md](2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

This part builds what the move needs before any component is touched: the
start gate and the measured inventory (V252-1), the screenshot diff tool
and the `before` shots of the unmoved tree (V252-2), the Sass build options
with the three new partials and their compile tests (V252-3), and the
rename of the five global stylesheets to SCSS with every reader moved in
the same commit (V252-4). All four run on the plan's worktree branch, in id
order.

# Phase A — measure before moving

### Task V252-1: Start gate script, style inventory, build-size baseline

**Model:** sonnet — two small stdlib scripts with fixture tests; no design judgement.

**Files:**
- Create: `scripts/dev/frontend_start_gate.py`, `tests/dev/test_frontend_start_gate.py`
- Create: `scripts/dev/v252_style_inventory.py`, `tests/dev/test_v252_style_inventory.py`
- Modify: `docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md` (append `## Results (Part 1)` with the inventory table)
- Artefacts (git-ignored, `logs/` is in `.gitignore`): `logs/v252/inventory.md`, `logs/v252/build-before.txt`

**Interfaces:**
- Produces: `WorktreeDiff = NamedTuple(path: str, head: str, files: int)`; `open_frontend_worktrees(main: str = "main", *, repo: Path = ROOT) -> list[WorktreeDiff]`; CLI `python scripts/dev/frontend_start_gate.py [--allow PATH]...` exit 0 open / 1 blocked.
- Produces: `StyleBlock = NamedTuple(selector: str, start: int, end: int, text: str)`; `inline_style_blocks(ts_text: str) -> list[StyleBlock]`; `media_forms(css: str) -> Counter[str]`; `transition_forms(css: str) -> Counter[str]`; `unescape_template(text: str) -> str`. Deleted again in V252-14.

- [ ] **Step 1: Write the failing gate test**

`tests/dev/test_frontend_start_gate.py`:

```python
"""scripts/dev/frontend_start_gate.py: spec v252 §1.7, the diff-based start gate."""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import frontend_start_gate as gate  # noqa: E402


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "frontend" / "src").mkdir(parents=True)
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "frontend" / "src" / "a.ts").write_text("a\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _commit_in(repo: Path, wt: Path, rel: str, *add_args: str) -> None:
    _git(repo, "worktree", "add", "-q", *add_args, str(wt))
    (wt / rel).write_text("x\n", encoding="utf-8")
    _git(wt, "add", ".")
    _git(wt, "commit", "-q", "-m", "change")


def test_parse_porcelain_reads_branch_and_detached_entries():
    text = "worktree /r\nHEAD aaa\nbranch refs/heads/main\n\nworktree /w\nHEAD bbb\ndetached\n"
    assert gate.parse_porcelain(text) == [("/r", "aaa"), ("/w", "bbb")]


def test_a_clean_repo_is_open(tmp_path):
    assert gate.open_frontend_worktrees(repo=_repo(tmp_path)) == []


def test_a_worktree_with_a_frontend_change_blocks(tmp_path):
    repo = _repo(tmp_path)
    wt = tmp_path / "wt"
    _commit_in(repo, wt, "frontend/src/b.ts", "-b", "feature")
    [blocked] = gate.open_frontend_worktrees(repo=repo)
    assert Path(blocked.path).resolve() == wt.resolve()
    assert blocked.files == 1


def test_a_detached_backend_only_worktree_stays_open(tmp_path):
    repo = _repo(tmp_path)
    _commit_in(repo, tmp_path / "wt", "bot.py", "--detach")
    assert gate.open_frontend_worktrees(repo=repo) == []


def test_main_exit_codes_and_allow(monkeypatch, capsys):
    blocked = [gate.WorktreeDiff("/w/x", "abcdef123456", 5)]
    monkeypatch.setattr(gate, "open_frontend_worktrees", lambda main="main", repo=gate.ROOT: blocked)
    assert gate.main([]) == 1
    assert "/w/x" in capsys.readouterr().out
    assert gate.main(["--allow", "/w/x"]) == 0
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/dev/test_frontend_start_gate.py`
Expected: FAIL, `ModuleNotFoundError: No module named 'frontend_start_gate'`.

- [ ] **Step 3: Write the gate**

`scripts/dev/frontend_start_gate.py`:

```python
"""Spec v252 §1.7 start gate: no worktree may carry frontend/src/ changes
the move would collide with. Every `git worktree list` entry counts,
detached Codex heads included.

    python scripts/dev/frontend_start_gate.py [--allow PATH]...

--allow names a worktree the partner has ruled on (index Handoff 10).
Exit 0 open, 1 blocked.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]


class WorktreeDiff(NamedTuple):
    path: str
    head: str
    files: int


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return done.stdout


def parse_porcelain(text: str) -> list[tuple[str, str]]:
    entries, path = [], None
    for line in text.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line.startswith("HEAD ") and path is not None:
            entries.append((path, line[len("HEAD "):]))
            path = None
    return entries


def open_frontend_worktrees(main: str = "main", *, repo: Path = ROOT) -> list[WorktreeDiff]:
    blocked = []
    for path, head in parse_porcelain(_git(repo, "worktree", "list", "--porcelain")):
        names = _git(repo, "diff", "--name-only", f"{main}...{head}", "--", "frontend/src/").split()
        if names:
            blocked.append(WorktreeDiff(path, head, len(names)))
    return blocked


def _key(path: str) -> str:
    return Path(path).as_posix().rstrip("/").lower()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--allow", action="append", default=[], help="worktree path the partner has ruled on")
    args = parser.parse_args(argv)
    allowed = {_key(p) for p in args.allow}
    blocked = [d for d in open_frontend_worktrees() if _key(d.path) not in allowed]
    for diff in blocked:
        print(f"BLOCKED {diff.path} {diff.head[:8]} {diff.files} frontend/src file(s) differ from main")
    print("start gate: open" if not blocked else f"start gate: {len(blocked)} worktree(s) block the move")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the gate test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/dev/test_frontend_start_gate.py`
Expected: PASS (5 passed).

- [ ] **Step 5: Write the failing inventory test**

`tests/dev/test_v252_style_inventory.py`:

```python
"""scripts/dev/v252_style_inventory.py: the measured inventory behind v252 §1.3/§1.4."""
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import v252_style_inventory as inv  # noqa: E402

TWO = """
@Component({ selector: 'sb-a', template: `<p>{{ x }}</p>`, styles: [`
  .a { color: red; }
`] })
export class A {}
@Component({
  selector: 'sb-b',
  styles: `.b { transition: color var(--transition); }`,
})
export class B {}
@Component({ selector: 'sb-c', template: '' })
export class C {}
"""


def test_inline_style_blocks_pairs_each_literal_with_its_selector():
    blocks = inv.inline_style_blocks(TWO)
    assert [b.selector for b in blocks] == ["sb-a", "sb-b"]
    assert blocks[0].text.strip() == ".a { color: red; }"
    assert TWO[blocks[1].start:blocks[1].end] == blocks[1].text


def test_an_array_of_literals_joins_and_an_interpolation_is_kept_raw():
    ts = "@Component({ selector: 'sb-x', styles: [`.a{}`, `.b { stroke: var(${T.pos}); }`] })"
    [block] = inv.inline_style_blocks(ts)
    assert ".a{}" in block.text and "${T.pos}" in block.text


def test_media_forms_counts_each_spelling_apart():
    css = "@media (max-width: 639px) {} @media (max-width:639px) {} @media  (max-width: 639px) {}"
    assert inv.media_forms(css) == Counter({"(max-width: 639px)": 2, "(max-width:639px)": 1})


def test_transition_forms_ignores_longhands():
    css = ".a { transition: opacity var(--transition); transition-duration: 1s; } .b{transition:none}"
    assert inv.transition_forms(css) == Counter({"opacity var(--transition)": 1, "none": 1})


def test_unescape_template_undoes_only_template_escapes():
    assert inv.unescape_template(r"content: '\\2026'; a: \` \${x}") == r"content: '\2026'; a: ` ${x}"
```

- [ ] **Step 6: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/dev/test_v252_style_inventory.py`
Expected: FAIL, `ModuleNotFoundError: No module named 'v252_style_inventory'`.

- [ ] **Step 7: Write the inventory script**

`scripts/dev/v252_style_inventory.py` (one-shot; V252-14 deletes it):

```python
"""v252 V252-1: measure every style owner before the SCSS move.

    python scripts/dev/v252_style_inventory.py [--out logs/v252/inventory.md]

Walks frontend/src/app/**/*.ts (no specs) and every .css under frontend/src.
Writes owner counts, @media and transition: forms with their files,
non-inset box-shadow sites, interpolating components and the largest inline
style texts. One-shot: deleted by V252-14.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "frontend" / "src"
_COMPONENT = re.compile(r"@Component\(\s*\{")
_SELECTOR = re.compile(r"selector:\s*'([^']+)'")
_STYLES = re.compile(r"\bstyles:\s*\[?\s*`")
_NEXT_LITERAL = re.compile(r"\s*,\s*`")
_MEDIA = re.compile(r"@media\s+([^{]+?)\s*\{")
_TRANSITION = re.compile(r"(?<![\w-])transition:\s*([^;}]+)")
_SHADOW = re.compile(r"(?<![\w-])box-shadow:\s*([^;}]+)")
_UNESCAPE = re.compile(r"\\([\\`$])")


class StyleBlock(NamedTuple):
    selector: str
    start: int
    end: int
    text: str


def _literal_end(text: str, i: int) -> int:
    """Index of the backtick closing the template literal whose body starts at i."""
    depth = 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text.startswith("${", i):
            depth, i = depth + 1, i + 2
            continue
        if text[i] == "}" and depth:
            depth -= 1
        elif text[i] == "`" and not depth:
            return i
        i += 1
    raise ValueError("unterminated template literal")


def _literals(region: str, offset: int) -> tuple[int, int, str] | None:
    found = _STYLES.search(region)
    if not found:
        return None
    start = pos = found.end()
    parts = []
    while True:
        end = _literal_end(region, pos)
        parts.append(region[pos:end])
        nxt = _NEXT_LITERAL.match(region, end + 1)
        if not nxt:
            return offset + start, offset + end, "\n".join(parts)
        pos = nxt.end()


def inline_style_blocks(ts_text: str) -> list[StyleBlock]:
    starts = [m.start() for m in _COMPONENT.finditer(ts_text)] + [len(ts_text)]
    blocks = []
    for a, b in zip(starts, starts[1:]):
        region = ts_text[a:b]
        found, selector = _literals(region, a), _SELECTOR.search(region)
        if found and selector:
            blocks.append(StyleBlock(selector.group(1), *found))
    return blocks


def unescape_template(text: str) -> str:
    return _UNESCAPE.sub(r"\1", text)


def media_forms(css: str) -> Counter[str]:
    return Counter(re.sub(r"\s+", " ", m.group(1)).strip() for m in _MEDIA.finditer(css))


def transition_forms(css: str) -> Counter[str]:
    return Counter(m.group(1).strip() for m in _TRANSITION.finditer(css))


def _owners() -> dict[str, str]:
    owners = {}
    for path in sorted((SRC / "app").rglob("*.ts")):
        if path.name.endswith(".spec.ts"):
            continue
        blocks = inline_style_blocks(path.read_text(encoding="utf-8"))
        if blocks:
            owners[path.relative_to(SRC).as_posix()] = "\n".join(unescape_template(b.text) for b in blocks)
    for path in sorted(SRC.rglob("*.css")):
        owners[path.relative_to(SRC).as_posix()] = path.read_text(encoding="utf-8")
    return owners


def _table(title: str, counts: dict[str, Counter]) -> list[str]:
    total: Counter = Counter()
    files: dict[str, list[str]] = defaultdict(list)
    for name, forms in counts.items():
        total.update(forms)
        for form in forms:
            files[form].append(name)
    lines = [f"## {title}", "", "| Form | Uses | Files |", "|---|---|---|"]
    lines += [f"| `{form}` | {n} | {', '.join(files[form][:6])}{' …' if len(files[form]) > 6 else ''} |"
              for form, n in total.most_common()]
    return lines + [""]


def report(owners: dict[str, str]) -> str:
    inline = [n for n in owners if n.endswith(".ts")]
    interp = [n for n in inline if "${" in owners[n]]
    shadows = [(n, s) for n, c in owners.items() for s in _SHADOW.findall(c) if "inset" not in s]
    lines = ["# v252 style inventory", "",
             f"- inline-styled components: {len(inline)}", f"- .css files: {len(owners) - len(inline)}",
             f"- interpolating components: {len(interp)}: {', '.join(interp)}", ""]
    lines += _table("@media forms", {n: media_forms(c) for n, c in owners.items()})
    lines += _table("transition: forms", {n: transition_forms(c) for n, c in owners.items()})
    lines += ["## Non-inset box-shadow", ""] + [f"- {n}: `{s.strip()}`" for n, s in shadows] + [""]
    biggest = sorted(inline, key=lambda n: -len(owners[n]))[:10]
    lines += ["## Largest inline style text", ""] + [f"- {n}: {len(owners[n])} chars" for n in biggest]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "logs" / "v252" / "inventory.md")
    args = parser.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(_owners()), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 8: Run both tests and the complexity gate**

Run: `python scripts/dev/testrun.py file tests/dev/test_v252_style_inventory.py`, then `python scripts/dev/testrun.py file tests/dev/test_frontend_start_gate.py`, then `python scripts/dev/complexity_gate.py`
Expected: PASS, PASS, gate exits 0 (every new function under 15).

- [ ] **Step 9: Run the gate, the inventory and the build baseline**

```bash
python scripts/dev/frontend_start_gate.py
python scripts/dev/v252_style_inventory.py
mkdir -p logs/v252 && npm --prefix frontend run build > logs/v252/build-before.txt 2>&1; echo "build exit $?"
grep -c "anyComponentStyle" logs/v252/build-before.txt
```

Expected: the build exits 0; `build-before.txt` holds the `anyComponentStyle` warnings (components over 5 kB, with their sizes) that V252-14 compares against. The inventory should report about 168 inline-styled components, 12 interpolating ones (brief §1) and the media and transition forms of brief §4. A media form that maps onto none of the mixins in the index's Global Constraints is a `BLOCKED:` for the controller, never a name invented here.

**Gate verdict:** if the gate exits 1 for a worktree the partner has not ruled on in the index `## Handoff` (Handoff 10: `.claude/worktrees/2026-10-05-v132-admin-download-pileup`), commit Steps 1–8 and stop with `BLOCKED: start gate — <paths> differ in frontend/src; the partner must merge, abandon or rule "rebase after Part 1"`. V252-2 and V252-3 may proceed (they move no style file); V252-4 re-runs the gate with `--allow` for every ruled path.

- [ ] **Step 10: Record the inventory in the spec**

Append to the spec (its earlier sections stay as they are):

```markdown
## Results (Part 1)

### Inventory (V252-1, <date>, main @ <sha>)

| Measure | Count |
|---|---|
| Inline-styled components | <n> |
| `styleUrl` components | 4 |
| Interpolating components (moved by hand, V252-8) | <n> |
| Distinct `@media` forms / uses | <n> / <n> |
| Distinct `transition:` forms / uses | <n> / <n> |
| Non-inset `box-shadow` sites | <n> |
| Components warned over 5 kB in `ng build` | <n> |
| Start gate | open / blocked by <paths> (partner ruling: <ruling>) |
```

Fill every `<…>` from `logs/v252/inventory.md`, `logs/v252/build-before.txt` and the gate output.

- [ ] **Step 11: Commit**

```bash
git add scripts/dev/frontend_start_gate.py tests/dev/test_frontend_start_gate.py
git commit -m "feat(v252): diff-based frontend start gate (V252-1)"
git add scripts/dev/v252_style_inventory.py tests/dev/test_v252_style_inventory.py docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md
git commit -m "chore(v252): one-shot style inventory and Part 1 inventory results (V252-1)"
```

### Task V252-2: Screenshot diff tool and the before-shots

**Model:** sonnet — a self-contained Playwright script with numpy maths and fixture tests; the plan fixes the design.

**Files:**
- Create: `scripts/dev/ui_screenshot_diff.py`, `scripts/dev/ui_screenshot_plan.json`, `tests/dev/test_ui_screenshot_diff.py`
- Artefacts (git-ignored): `logs/v252-shots/<label>/`, `logs/v252-shots/har/`, `logs/v252-shots/compare-<a>-<b>.md`

**Interfaces:**
- Produces: CLI `capture --label L [--base URL] (--record-har | --replay-har) [--only ROUTE]`, `compare --before L1 --after L2` (exit 1 on any region over 0.1%), `review --before L1 --after L2` (writes `logs/v252-shots/review/index.html`); `diff_ratio(a, b, threshold=0.1) -> float`; `compare_dirs(before: Path, after: Path) -> list[tuple[str, float]]`; `SHOT_WIDTHS`, `THEMES`, `VARIANTS` as in the ledger. Used by V252-4 (spot check), V252-15 (`after-p1`), V252-19 (`after-p2`, review).
- Consumes: `scripts/ops/admin_browser_probe.py` `_login`, `default_env_path`, `load_credentials` (exist).

Design (index Handoff 9): HAR files are the seeded fixtures. `--record-har` hits the local API once per shot and keeps no reference; every reference run is `--replay-har`, so data cannot drift. Clock frozen, `/api/v1/events` aborted, service worker blocked, every non-GET `/api/` answered 503, `.env` credentials loaded in-process and never printed. A shot writes `done.json` last; a restart skips it.

- [ ] **Step 1: Write the failing test**

`tests/dev/test_ui_screenshot_diff.py`:

```python
"""scripts/dev/ui_screenshot_diff.py: spec v252 §1.6, the per-region no-pixel proof."""
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import ui_screenshot_diff as sh  # noqa: E402


def _img(rgb=(0, 0, 0), alpha=255, size=10):
    img = np.zeros((size, size, 4), np.uint8)
    img[..., :3], img[..., 3] = rgb, alpha
    return img


@pytest.mark.parametrize("a, b, ratio", [
    (_img(), _img(), 0.0),
    (_img(), _img(rgb=(3, 3, 3)), 0.0),                # under the YIQ threshold
    (_img(alpha=0), _img(rgb=(255, 255, 255)), 0.0),   # transparent blends onto white
    (_img(size=10), _img(size=11), 1.0),               # a size change is all changed
])
def test_diff_ratio_edges(a, b, ratio):
    assert sh.diff_ratio(a, b) == ratio


def test_one_changed_pixel_in_a_hundred_is_one_percent():
    b = _img()
    b[0, 0, :3] = 255
    assert sh.diff_ratio(_img(), b) == pytest.approx(0.01)


def test_compare_dirs_flags_a_changed_and_a_missing_region(tmp_path):
    before, after = tmp_path / "b" / "s", tmp_path / "a" / "s"
    before.mkdir(parents=True)
    after.mkdir(parents=True)
    for name in ("page.png", "00-region.png", "01-region.png"):
        Image.fromarray(_img()).save(before / name)
    Image.fromarray(_img()).save(after / "page.png")
    half = _img()
    half[:5, :, :3] = 255
    Image.fromarray(half).save(after / "00-region.png")
    results = dict(sh.compare_dirs(tmp_path / "b", tmp_path / "a"))
    assert results == {"s/00-region.png": pytest.approx(0.5), "s/01-region.png": 1.0, "s/page.png": 0.0}


def test_the_plan_covers_every_width_theme_and_variant():
    plan = sh.load_plan()
    shots = sh.shot_matrix(plan)
    base = [s for s in shots if s.state is None and s.variant == "base"]
    assert len(base) == len(plan["routes"]) * len(sh.SHOT_WIDTHS) * len(sh.THEMES)
    assert {s.width for s in base} == set(sh.SHOT_WIDTHS)
    assert {s.variant for s in shots} == set(sh.VARIANTS)
    names = [sh.shot_name(s) for s in shots]
    assert len(names) == len(set(names))
    for state in plan["states"]:
        assert state["routes"] and ("steps" in state or "fulfill" in state), state["name"]
        assert set(state.get("widths", [1440])) <= set(sh.SHOT_WIDTHS), state["name"]


def test_compare_exits_one_on_a_region_over_the_limit(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sh, "SHOTS", tmp_path)
    for label, rgb in (("x", (0, 0, 0)), ("y", (255, 255, 255))):
        (tmp_path / label / "s").mkdir(parents=True)
        Image.fromarray(_img(rgb=rgb)).save(tmp_path / label / "s" / "page.png")
    assert sh.main(["compare", "--before", "x", "--after", "x"]) == 0
    assert sh.main(["compare", "--before", "x", "--after", "y"]) == 1
    assert "s/page.png" in capsys.readouterr().out
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`
Expected: FAIL, `ModuleNotFoundError: No module named 'ui_screenshot_diff'`.

- [ ] **Step 3: Write the shot plan**

`scripts/dev/ui_screenshot_plan.json` (data: a selector that matches nothing makes `capture` exit 2 naming it; the fix is an edit here). The `toast` confirm sends a POST, the guard answers 503, so the dashboard shows its error toast and nothing closes.

```json
{
  "routes": ["dashboard", "trades", "calendar", "watchlist", "risk", "system", "system/versions",
             "insights/analytics", "insights/research", "insights/reports", "insights/guide", "ui"],
  "regions": [".topbar", ".sb-panel", ".elev-overlay", "dialog[open]"],
  "masks": ["sb-tape"],
  "states": [
    {"name": "profile-menu", "routes": ["dashboard"], "widths": [390, 1440], "steps": [{"click": "sb-profile-menu button.avatar"}]},
    {"name": "more-sheet", "routes": ["dashboard"], "widths": [390], "steps": [{"click": "sb-phone-tab-bar .tab.more"}]},
    {"name": "live-sheet", "routes": ["dashboard"], "widths": [390], "steps": [{"click": "sb-live-strip button.live-strip"}]},
    {"name": "row-actions", "routes": ["dashboard"], "widths": [390, 1440], "steps": [{"click": "sb-row-actions .trigger"}]},
    {"name": "confirm", "routes": ["dashboard"], "steps": [{"click": "[data-action=close-all]"}, {"click": "[role=menuitem]"}]},
    {"name": "toast", "routes": ["dashboard"], "steps": [{"click": "[data-action=close-all]"}, {"click": "[role=menuitem]"},
                                                       {"click": "sb-confirm-dialog button[sb-button] >> nth=-1"}]},
    {"name": "hover-button", "routes": ["dashboard", "trades", "insights/analytics", "system"], "steps": [{"hover": "button[sb-button]"}]},
    {"name": "hover-row", "routes": ["trades", "insights/analytics", "watchlist"], "steps": [{"hover": "sb-data-table tbody tr"}]},
    {"name": "focus-input", "routes": ["trades", "watchlist", "system"], "steps": [{"focus": "input"}]},
    {"name": "empty", "routes": ["trades"], "fulfill": {"url": "**/api/v1/trades*", "status": 200,
                                                     "json": {"items": [], "total": 0, "page": 1, "per_page": 25}}},
    {"name": "error", "routes": ["trades"], "fulfill": {"url": "**/api/v1/trades*", "status": 500, "json": {"error": "forced"}}}
  ]
}
```

- [ ] **Step 4: Write the tool**

`scripts/dev/ui_screenshot_diff.py`:

```python
"""Per-region screenshot proof for UI refactors (spec v252 §1.6; reused by v253-v255).

    python scripts/dev/ui_screenshot_diff.py capture --label before (--record-har | --replay-har)
        [--base http://localhost:1234] [--only ROUTE]
    python scripts/dev/ui_screenshot_diff.py compare|review --before L1 --after L2

Only --record-har logs in, with .env's ADMIN_USERNAME / ADMIN_PASSWORD loaded
in-process and never printed. Non-GET /api/ requests get 503: no run writes.
Exit 0 ok, 1 a region differs > 0.1%, 2 cannot run.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

SHOTS = ROOT / "logs" / "v252-shots"
PLAN = Path(__file__).with_name("ui_screenshot_plan.json")
SHOT_WIDTHS = (390, 820, 1023, 1024, 1440)
THEMES = ("graphite", "navy")
VARIANTS = ("base", "coarse", "comfortable")
LIMIT, HEIGHT, SETTLE_MS = 0.001, 900, 600
FROZEN = datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc)
_YIQ = np.array([[0.29889531, 0.58662247, 0.11448223], [0.59597799, -0.27417610, -0.32180189],
                 [0.21147017, -0.52261711, 0.31114694]])
_WEIGHTS = np.array([0.5053, 0.299, 0.1957])


class Shot(NamedTuple):
    route: str
    width: int
    theme: str
    variant: str
    state: str | None


class CannotShoot(Exception):
    pass


def _yiq(img: np.ndarray) -> np.ndarray:
    rgba = img.astype(np.float64)
    rgb = 255 + (rgba[..., :3] - 255) * (rgba[..., 3:] / 255)   # blend onto white, as pixelmatch does
    return rgb @ _YIQ.T


def diff_ratio(a: np.ndarray, b: np.ndarray, threshold: float = 0.1) -> float:
    """Share of pixels over pixelmatch's YIQ threshold; no anti-alias exemption (stricter)."""
    if a.shape != b.shape:
        return 1.0
    delta = (_yiq(a) - _yiq(b)) ** 2 @ _WEIGHTS
    return float((delta > 35215 * threshold * threshold).mean()) if delta.size else 0.0


def _png(path: Path) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGBA"))


def compare_dirs(before: Path, after: Path) -> list[tuple[str, float]]:
    results = []
    for path in sorted(before.rglob("*.png")):
        rel = path.relative_to(before).as_posix()
        results.append((rel, diff_ratio(_png(path), _png(after / rel)) if (after / rel).exists() else 1.0))
    return results


def load_plan(path: Path = PLAN) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def shot_matrix(plan: dict) -> list[Shot]:
    shots = [Shot(r, w, t, "base", None) for r in plan["routes"] for w in SHOT_WIDTHS for t in THEMES]
    shots += [Shot(r, 1440, t, v, None) for r in plan["routes"] for t in THEMES for v in VARIANTS[1:]]
    return shots + [Shot(r, w, t, "base", s["name"]) for s in plan["states"]
                    for r in s["routes"] for w in s.get("widths", [1440]) for t in THEMES]


def shot_name(shot: Shot) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", shot.route.lower()).strip("-")
    return f"{slug}@{shot.width}-{shot.theme}-{shot.variant}" + (f"-{shot.state}" if shot.state else "")


def _guard(route) -> None:
    if route.request.method != "GET":
        route.fulfill(status=503, body="v252 screenshot run: writes are blocked")
    else:
        route.fallback()


def _prepare(ctx, shot: Shot, state: dict, base: str, record: bool) -> None:
    har = SHOTS / "har" / f"{shot_name(shot._replace(theme='any'))}.har"   # the API is theme-blind
    ctx.route_from_har(har, url="**/api/**", update=record, update_content="embed", not_found="abort")
    ctx.route("**/api/**", _guard)
    ctx.route("**/api/v1/events**", lambda route: route.abort())
    fulfil = state.get("fulfill")
    if fulfil:
        ctx.route(fulfil["url"], lambda route: route.fulfill(status=fulfil["status"], json=fulfil["json"]))
    density = "comfortable" if shot.variant == "comfortable" else "dense"
    ctx.add_init_script(script=f"localStorage.setItem('ui.theme','{shot.theme}');"
                               f"localStorage.setItem('ui.density','{density}');")
    if record:
        from admin_browser_probe import _login, default_env_path, load_credentials
        _login(ctx, base, load_credentials(default_env_path()))


def _apply(page, steps: list[dict]) -> None:
    for step in steps:
        (action, selector), = step.items()
        target = page.locator(selector)
        if target.count() == 0:
            raise CannotShoot(f"selector matched nothing: {selector}")
        getattr(target.first, action)(timeout=5000)


def _check(page, shot: Shot) -> None:
    if not page.url.split("?")[0].endswith(shot.route):
        raise CannotShoot(f"route bounced: {shot.route} -> {page.url}")
    if shot.variant == "coarse" and not page.evaluate("matchMedia('(pointer: coarse)').matches"):
        raise CannotShoot("has_touch did not give (pointer: coarse)")


def _save(page, plan: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    opts = {"animations": "disabled", "caret": "hide", "mask": [page.locator(s) for s in plan["masks"]]}
    page.screenshot(path=out / "page.png", full_page=True, **opts)
    regions = [loc for sel in plan["regions"] for loc in page.locator(sel).all() if loc.is_visible()]
    for i, loc in enumerate(regions):
        loc.screenshot(path=out / f"{i:02d}-region.png", **opts)
    (out / "done.json").write_text(json.dumps({"regions": len(regions)}), encoding="utf-8")


def _shoot(browser, plan: dict, shot: Shot, out: Path, base: str, record: bool) -> None:
    state = next((s for s in plan["states"] if s["name"] == shot.state), {})
    ctx = browser.new_context(viewport={"width": shot.width, "height": HEIGHT},
                              has_touch=shot.variant == "coarse", service_workers="block")
    try:
        _prepare(ctx, shot, state, base, record)
        page = ctx.new_page()
        page.clock.set_fixed_time(FROZEN)
        page.goto(f"{base}/app/{shot.route}", wait_until="networkidle")
        _check(page, shot)
        _apply(page, state.get("steps", []))
        page.wait_for_timeout(SETTLE_MS)
        _save(page, plan, out)
    finally:
        ctx.close()   # flushes a recorded HAR


def capture(label: str, base: str, record: bool, only: str | None) -> int:
    from playwright.sync_api import Error, sync_playwright
    plan = load_plan()
    shots = [s for s in shot_matrix(plan)
             if (only is None or s.route == only) and not (record and s.theme != THEMES[0])]
    (SHOTS / "har").mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for n, shot in enumerate(shots, 1):
            out = SHOTS / label / shot_name(shot)
            try:
                if not (out / "done.json").exists():
                    _shoot(browser, plan, shot, out, base, record)
            except (Error, CannotShoot) as exc:
                print(f"cannot shoot {out.name}: {type(exc).__name__}: {str(exc)[:300]}")
                return 2
            print(f"{100 * n // len(shots)}% {out.name}", flush=True)
    return 0


def compare(before: str, after: str) -> int:
    results = compare_dirs(SHOTS / before, SHOTS / after)
    failing = [(rel, r) for rel, r in results if r > LIMIT]
    lines = [f"# {before} vs {after}: {len(results)} regions, {len(failing)} over {LIMIT:.1%}", "",
             "| Region | Differs |", "|---|---|"] + [f"| {rel} | {r:.3%} |" for rel, r in failing]
    (SHOTS / f"compare-{before}-{after}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 1 if failing else 0


def review(before: str, after: str) -> int:
    img = lambda label, rel: f'<td><img src="../{label}/{html.escape(rel)}" loading="lazy"></td>'
    rows = "".join(f"<tr><th>{html.escape(rel)}<br>{r:.2%}</th>{img(before, rel)}{img(after, rel)}</tr>"
                   for rel, r in compare_dirs(SHOTS / before, SHOTS / after) if rel.endswith("page.png"))
    out = SHOTS / "review" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("<!doctype html><meta charset=utf-8><style>img{width:100%}td{width:45%;vertical-align:top}"
                   f"</style><table><tr><th></th><th>{before}</th><th>{after}</th></tr>{rows}</table>",
                   encoding="utf-8")
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("--label", required=True)
    cap.add_argument("--base", default="http://localhost:1234")
    cap.add_argument("--only")
    mode = cap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record-har", action="store_true")
    mode.add_argument("--replay-har", action="store_true")
    for name in ("compare", "review"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--before", required=True)
        cmd.add_argument("--after", required=True)
    args = parser.parse_args(argv)
    if args.cmd == "capture":
        return capture(args.label, args.base.rstrip("/"), args.record_har, args.only)
    return (compare if args.cmd == "compare" else review)(args.before, args.after)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 5: Run the tests and the complexity gate**

Run: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`, then `python scripts/dev/complexity_gate.py`
Expected: PASS (8 passed); gate exits 0.

- [ ] **Step 6: Capture the before-shots on the unmoved tree**

Serve the admin locally from `.env` (never `admin/admin`): `npm --prefix frontend run build`, copy `frontend/dist/frontend/browser/` into `swingbot/admin/static/app/` (what the Dockerfile does), start `python admin_ui.py` (port 1234) in the background; `.env`'s `DATABASE_URL` is the shared `swing-db` replica (`/replicate-prod-db` first if it is down). Then:

```bash
python scripts/dev/ui_screenshot_diff.py capture --label rec --record-har
python scripts/dev/ui_screenshot_diff.py capture --label before --replay-har
python scripts/dev/ui_screenshot_diff.py capture --label before-check --replay-har
python scripts/dev/ui_screenshot_diff.py compare --before before --after before-check
```

Expected: each capture ends `100%`; the compare exits 0. On exit 2 `selector matched nothing`, read that state's component, fix the selector in the JSON and re-run (finished shots are skipped). If the determinism compare fails, add each moving element's selector to `masks`, delete `logs/v252-shots/before*` and re-run both replays. Never loosen `LIMIT`.

- [ ] **Step 7: Commit**

```bash
git add scripts/dev/ui_screenshot_diff.py scripts/dev/ui_screenshot_plan.json tests/dev/test_ui_screenshot_diff.py
git commit -m "feat(v252): per-region screenshot diff tool with HAR replay (V252-2)"
```

Report the shot and region counts, and every selector or mask edit Step 6 needed.

# Phase B — the Sass foundation

### Task V252-3: `sass` devDependency, angular.json SCSS options, `_breakpoints`/`_mixins`/`_sb` partials, compile tests

**Model:** sonnet — build config plus three small partials pinned by compile tests; one probe with a stated fallback.

**Files:**
- Modify: `frontend/package.json`, `frontend/package-lock.json`, `frontend/angular.json`
- Create: `frontend/src/styles/_breakpoints.scss`, `frontend/src/styles/_mixins.scss`, `frontend/src/styles/_sb.scss`
- Create: `frontend/src/app/ui/testing/compile-scss.ts`, `frontend/src/app/ui/scss-foundation.spec.ts`

**Interfaces:**
- Produces: `compileScss(source: string): string` (expanded CSS, `loadPaths: [<cwd>/src/styles]`); `compileScssFile(srcRelPath: string): string` (path relative to `frontend/src/`, e.g. `'styles.scss'`). Every mixin name in the index's Global Constraints, reachable through `@use 'sb' as *;`.
- Consumes: `BREAKPOINTS` (`frontend/src/app/ui/breakpoints.ts:13`, exists).

Why `createRequire` and not `import * as sass from 'sass'`: the unit-test builder bundles specs with esbuild, and `sass`'s `exports` map sends anything but the `node` condition to `sass.default.js`, a build that cannot read files (no `loadPaths`). Requiring it at run time from `frontend/package.json` loads `sass.node.js` from `frontend/node_modules` — the same 1.97.3 the builder compiles with. The `type` import is erased.

- [ ] **Step 1: Pin `sass` to the builder's version**

```bash
npm --prefix frontend install --save-dev --save-exact sass@1.97.3
git diff --stat frontend/package.json frontend/package-lock.json
```

Expected: `frontend/package.json` devDependencies gain `"sass": "1.97.3"` (no caret, no tilde); the lock diff is the root `devDependencies` entry and nothing else of substance (sass 1.97.3 is already installed, hoisted, line ~8961).

- [ ] **Step 2: Write the failing compile spec**

`frontend/src/app/ui/scss-foundation.spec.ts`:

```ts
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { BREAKPOINTS } from './breakpoints';
import { compileScss, compileScssFile } from './testing/compile-scss';

/** v252 §1.1 and §1.3: the Sass build, the partials and every mixin's CSS output, pinned. */
const read = (path: string) => readFileSync(join(process.cwd(), path), 'utf8');
const flat = (css: string) => css.replace(/\s+/g, ' ').trim();
const withSb = (body: string) => flat(compileScss(`@use 'sb' as *;\n${body}`));

describe('v252 §1.1: the builder and the gates share one Sass', () => {
  it('pins sass exactly to the version @angular/build depends on', () => {
    const pkg = JSON.parse(read('package.json'));
    const lock = JSON.parse(read('package-lock.json'));
    expect(pkg.devDependencies.sass).toBe('1.97.3');
    expect(lock.packages['node_modules/@angular/build'].dependencies.sass).toBe(pkg.devDependencies.sass);
  });

  it('compiles inline styles as SCSS with src/styles on the load path', () => {
    const options = JSON.parse(read('angular.json')).projects.frontend.architect.build.options;
    expect(options.inlineStyleLanguage).toBe('scss');
    expect(options.stylePreprocessorOptions.includePaths).toEqual(['src/styles']);
  });
});

@Component({
  selector: 'sb-scss-probe',
  template: '<p>probe</p>',
  styles: [`@use 'sb' as *; p { @include focus-ring; @include phone { color: red; } }`],
})
class ScssProbe {}

describe('v252 §1.1: the unit-test builder compiles component SCSS', () => {
  it('resolves @use sb and expands its mixins in a component', () => {
    TestBed.configureTestingModule({ imports: [ScssProbe], providers: [provideZonelessChangeDetection()] });
    TestBed.createComponent(ScssProbe).detectChanges();
    const css = [...document.head.querySelectorAll('style')].map((s) => s.textContent ?? '').join('\n');
    expect(css).toMatch(/outline-offset:\s*1px/);
    expect(css).toMatch(/@media \(max-width:\s*639px\)/);
  });
});

describe('v252 §1.3: _breakpoints.scss mirrors BREAKPOINTS', () => {
  it('declares $sm $md $lg $xl as the BREAKPOINTS values', () => {
    const css = flat(compileScss("@use 'breakpoints' as bp; a { sm: bp.$sm; md: bp.$md; lg: bp.$lg; xl: bp.$xl; }"));
    const { sm, md, lg, xl } = BREAKPOINTS;
    expect(css).toBe(`a { sm: ${sm}px; md: ${md}px; lg: ${lg}px; xl: ${xl}px; }`);
  });

  const QUERIES: [string, string][] = [
    ['phone', '(max-width: 639px)'],
    ['tablet-up', '(min-width: 640px)'],
    ['tablet-down', '(max-width: 1023px)'],
    ['desktop-up', '(min-width: 1024px)'],
    ['touch', '(pointer: coarse), (max-width: 1023px)'],
    ['fine-desktop', '(min-width: 1024px) and (pointer: fine)'],
    ['below-wide', '(max-width: 1439px)'],
    ['wide', '(min-width: 1440px)'],
    ['below-xl', '(max-width: 1919px)'],
    ['xl', '(min-width: 1920px)'],
    ['no-hover', '(hover: none)'],
    ['tablet-only', '(min-width: 640px) and (max-width: 1023px)'],
    ['tablet-landscape', '(min-width: 640px) and (orientation: landscape)'],
    ['earnings-narrow', '(max-width: 720px)'],
    ['tape-narrow', '(max-width: 640px)'],
  ];
  it.each(QUERIES)('@include %s is @media %s', (mixin, query) => {
    expect(withSb(`a { @include ${mixin} { color: red; } }`)).toBe(`@media ${query} { a { color: red; } }`);
  });
});

describe('v252 §1.3: _mixins.scss output, pinned', () => {
  const PANEL = 'background: var(--panel-bg); border: var(--panel-border); border-radius: var(--panel-radius); box-shadow: var(--panel-shadow);';
  const OUTPUT: [string, string][] = [
    ['transition(opacity)', 'transition: opacity var(--transition);'],
    ['transition(color, background)', 'transition: color var(--transition), background var(--transition);'],
    ['transition-list(width var(--dur-base) var(--ease-out))', 'transition: width var(--dur-base) var(--ease-out);'],
    ['transition-list(width var(--transition) linear, transform var(--dur-instant) var(--ease-out))',
      'transition: width var(--transition) linear, transform var(--dur-instant) var(--ease-out);'],
    ['no-transition', 'transition: none;'],
    ['focus-ring', 'outline: 2px solid var(--accent); outline-offset: 1px;'],
    ['elevation(overlay)', 'box-shadow: var(--shadow-overlay);'],
    ['elevation(panel)', 'box-shadow: var(--panel-shadow);'],
    ['panel', PANEL],
    ['panel($pad: true)', `${PANEL} padding: var(--panel-pad);`],
  ];
  it.each(OUTPUT)('@include %s', (include, declarations) => {
    expect(withSb(`a { @include ${include}; }`)).toBe(`a { ${declarations} }`);
  });

  it('refuses an unknown elevation and an empty transition', () => {
    expect(() => withSb('a { @include elevation(lift); }')).toThrow(/elevation/);
    expect(() => withSb('a { @include transition(); }')).toThrow(/transition/);
  });
});

describe('v252 D1/D2: the partials stay token-free and colour-function-free', () => {
  const partials = readdirSync(join(process.cwd(), 'src/styles')).filter((f) => f.endsWith('.scss'));

  it('finds the new partials', () => {
    expect(partials).toEqual(expect.arrayContaining(['_breakpoints.scss', '_mixins.scss', '_sb.scss']));
  });

  it('_sb.scss forwards breakpoints and mixins only', () => {
    const forwards = [...read('src/styles/_sb.scss').matchAll(/^@forward\s+'([^']+)'/gm)].map(([, m]) => m);
    expect(forwards).toEqual(['breakpoints', 'mixins']);
  });

  it.each(partials)('%s declares no top-level $ variable but $sm $md $lg $xl', (file) => {
    const names = [...read(`src/styles/${file}`).matchAll(/^\$([\w-]+)\s*:/gm)].map(([, n]) => n);
    expect(names.filter((n) => !['sm', 'md', 'lg', 'xl'].includes(n))).toEqual([]);
  });

  it.each(partials)('%s calls no Sass colour function', (file) => {
    const fn = /(?<![\w-])(lighten|darken|mix|saturate|desaturate|adjust-hue|transparentize|opacify|fade-in|fade-out|color\.\w+)\(/;
    expect(read(`src/styles/${file}`)).not.toMatch(fn);
  });

  it('compileScssFile compiles a file under src/', () => {
    expect(flat(compileScssFile('styles/_mixins.scss'))).toBe('');
  });
});
```

- [ ] **Step 3: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/scss-foundation.spec.ts`
Expected: FAIL — the build cannot resolve `./testing/compile-scss` (and `@use 'sb'`).

- [ ] **Step 4: Write the compile helper**

`frontend/src/app/ui/testing/compile-scss.ts`:

```ts
import { createRequire } from 'node:module';
import { join } from 'node:path';
import type * as Sass from 'sass';

/**
 * v252 D7: gates compile SCSS with the builder's own Sass, then parse flat CSS.
 *
 * Required at run time, never `import * as sass from 'sass'`: the unit-test
 * builder bundles specs, and sass's `exports` map hands a bundler
 * `sass.default.js`, which cannot read files. `createRequire` from
 * frontend/package.json loads `sass.node.js`, the 1.97.3 that @angular/build
 * compiles with (pinned in package.json; scss-foundation.spec.ts checks it).
 * `process.cwd()` is frontend/ under ng test.
 */
const STYLES = join(process.cwd(), 'src/styles');
let loaded: typeof Sass | undefined;

function sass(): typeof Sass {
  loaded ??= createRequire(join(process.cwd(), 'package.json'))('sass') as typeof Sass;
  return loaded;
}

/** `source` compiled as SCSS with src/styles on the load path; expanded CSS. */
export function compileScss(source: string): string {
  return sass().compileString(source, { loadPaths: [STYLES], style: 'expanded' }).css;
}

/** A file under frontend/src/ (e.g. `'styles.scss'`) compiled the same way. */
export function compileScssFile(srcRelPath: string): string {
  return sass().compile(join(process.cwd(), 'src', srcRelPath), { loadPaths: [STYLES], style: 'expanded' }).css;
}
```

- [ ] **Step 5: Write the three partials**

`frontend/src/styles/_breakpoints.scss`:

```scss
// v252 §1.3: the only home of a breakpoint px value outside the two
// CSS-only token partials. $sm..$xl equal BREAKPOINTS in
// app/ui/breakpoints.ts; scss-foundation.spec.ts compiles and compares them.
$sm: 640px;
$md: 1024px;
$lg: 1440px;
$xl: 1920px;

@mixin phone { @media (max-width: $sm - 1) { @content; } }                          // <= 639
@mixin tablet-up { @media (min-width: $sm) { @content; } }                          // >= 640
@mixin tablet-down { @media (max-width: $md - 1) { @content; } }                    // <= 1023
@mixin desktop-up { @media (min-width: $md) { @content; } }                         // >= 1024
@mixin touch { @media (pointer: coarse), (max-width: $md - 1) { @content; } }
@mixin fine-desktop { @media (min-width: $md) and (pointer: fine) { @content; } }
@mixin below-wide { @media (max-width: $lg - 1) { @content; } }                     // <= 1439
@mixin wide { @media (min-width: $lg) { @content; } }                               // >= 1440
@mixin below-xl { @media (max-width: $xl - 1) { @content; } }                       // <= 1919
@mixin xl { @media (min-width: $xl) { @content; } }                                 // >= 1920

// The five queries today's code uses that sit on no grid line (index
// Handoff 5). Behaviour is kept as found; moving them is a later spec's call.
@mixin no-hover { @media (hover: none) { @content; } }
@mixin tablet-only { @media (min-width: $sm) and (max-width: $md - 1) { @content; } }
@mixin tablet-landscape { @media (min-width: $sm) and (orientation: landscape) { @content; } }
@mixin earnings-narrow { @media (max-width: 720px) { @content; } }                  // watchlist earnings calendar
@mixin tape-narrow { @media (max-width: $sm) { @content; } }                        // tape: <= 640, one px past phone
```

`frontend/src/styles/_mixins.scss`:

```scss
// v252 §1.3: declaration groups written once. Each compiles to exactly the
// declarations it replaces (D4); scss-foundation.spec.ts pins every output.
@use 'sass:list';

// transition(color, background) -> color var(--transition), background var(--transition)
@mixin transition($props...) {
  @if list.length($props) == 0 {
    @error 'transition: name at least one property';
  }
  $parts: ();
  @each $prop in $props {
    $parts: list.append($parts, $prop var(--transition), $separator: comma);
  }
  transition: $parts;
}

// Verbatim entries, for var(--dur-*), `linear` and mixed lists.
@mixin transition-list($entries...) {
  transition: list.join((), $entries, $separator: comma);
}

@mixin no-transition {
  transition: none;
}

@mixin focus-ring {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

// The one way to cast a non-inset shadow outside the token partial.
@mixin elevation($level) {
  @if $level == overlay {
    box-shadow: var(--shadow-overlay);
  } @else if $level == panel {
    box-shadow: var(--panel-shadow);
  } @else {
    @error 'elevation: unknown level #{$level} (overlay or panel)';
  }
}

// Panel chrome. Padding only on request: today's .panel sets none (index Handoff 15).
@mixin panel($pad: false) {
  background: var(--panel-bg);
  border: var(--panel-border);
  border-radius: var(--panel-radius);
  @include elevation(panel);
  @if $pad {
    padding: var(--panel-pad);
  }
}
```

`frontend/src/styles/_sb.scss`:

```scss
// v252 §1.2: the one module a component imports (`@use 'sb' as *;`).
// Tokens are CSS custom properties and are never forwarded (D1).
@forward 'breakpoints';
@forward 'mixins';
```

- [ ] **Step 6: Point the build at SCSS**

In `frontend/angular.json`, `projects.frontend.architect.build.options`, after `"styles": ["src/styles.css"]` (V252-4 renames that entry):

```json
            "styles": ["src/styles.css"],
            "inlineStyleLanguage": "scss",
            "stylePreprocessorOptions": {
              "includePaths": ["src/styles"]
            }
```

The `test` target sets no `buildTarget` and inherits `build.options`; the probe spec in Step 2 is what proves it.

- [ ] **Step 7: Run the spec to verify it passes**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/scss-foundation.spec.ts`
Expected: PASS (all cases). If only the `sb-scss-probe` case fails (`Can't find stylesheet to import`), add the same `inlineStyleLanguage` and `stylePreprocessorOptions` to `projects.frontend.architect.test.options` and re-run; if the unit-test builder's schema rejects them, stop with `BLOCKED: unit-test builder ignores stylePreprocessorOptions`. If `createRequire` itself fails to load under the builder, stop with `BLOCKED: node:module unavailable in specs` — never switch to `import 'sass'`.

- [ ] **Step 8: Build and compare against the baseline**

```bash
npm --prefix frontend run build > logs/v252/build-v3.txt 2>&1; echo "build exit $?"
grep "anyComponentStyle" logs/v252/build-before.txt | sed 's/ with a total.*//' | sort > logs/v252/warn-before.txt
grep "anyComponentStyle" logs/v252/build-v3.txt | sed 's/ with a total.*//' | sort > logs/v252/warn-v3.txt
diff logs/v252/warn-before.txt logs/v252/warn-v3.txt && echo "same components over 5 kB"
```

Expected: build exit 0 (no component crossed 8 kB) and the same set of components warned. Every inline style is now parsed as SCSS; a component whose CSS Sass rejects fails this build — stop with `BLOCKED: <file> is not valid SCSS: <error>` rather than rewriting its styles here (V252-8..V252-13 own component styles).

- [ ] **Step 9: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/angular.json
git commit -m "build(v252): pin sass 1.97.3, compile inline styles as SCSS with src/styles on the path (V252-3)"
git add frontend/src/styles/_breakpoints.scss frontend/src/styles/_mixins.scss frontend/src/styles/_sb.scss frontend/src/app/ui/testing/compile-scss.ts frontend/src/app/ui/scss-foundation.spec.ts
git commit -m "feat(v252): breakpoint and mixin partials with compile tests (V252-3)"
```

### Task V252-4: Rename the global CSS files to SCSS partials and move every reader

**Model:** sonnet — a mechanical rename with a scripted reference sweep and four hand edits; correctness is proven by the build, the token fixture and a screenshot compare.

**Files:**
- Rename: `frontend/src/styles.css` → `frontend/src/styles.scss`; `frontend/src/styles/{palette,tokens,motion,fonts}.css` → `frontend/src/styles/_{palette,tokens,motion,fonts}.scss`
- Modify: `frontend/angular.json`, `frontend/src/app/ui/testing/resolve-token.ts`, `frontend/src/app/ui/testing/theme-tokens.ts` (comments), `frontend/src/app/ui/spacing.spec.ts` (walker filter only, Step 8b), every `frontend/src/**/*.spec.ts` the sweep finds (brief §3 list: `motion-css`, `motion-home`, `all-sources`, `primitives`, `tokens`, `elevation`, `hit-area`, `contrast`, `fonts`, `long-press`, `register`, `spinner`, `stat-strip`, `stat-tile`, `text-styles`, `toast-host`, `button`, `trading-performance`, `trade-drawer`), `scripts/dev/dump_tokens.py`, `tests/dev/test_dump_tokens.py`, `tests/dev/test_vendored_fonts.py`, `tests/scripts/test_testrun_escalation.py`
- Create: `frontend/chart-harness/tokens.scss`; Modify: `frontend/chart-harness/index.html`, `frontend/chart-harness/README.md`, `frontend/.gitignore`
- Modify (comment and doc cites only): the component `.ts` files, `frontend/src/index.html`, `frontend/proxy.conf.json`, `frontend/vitest.config.ts`, `frontend/scripts/v246-bar-alignment-check-lib.mjs`, `scripts/dev/select_tests.py`, `swingbot/admin/api_v1/trade_progress.py`, `tests/charts/test_chart_theme.py`, `docs/features/features-admin.md`, `docs/claude/document-conventions.md`

**Interfaces:**
- Produces: `STYLE_FILES = ['src/styles/_palette.scss', 'src/styles/_tokens.scss']` (TS, `resolve-token.ts:24`) and `STYLE_FILES = (_STYLES / "_palette.scss", _STYLES / "_tokens.scss")` (`dump_tokens.py:33`); `src/styles.scss` opening `@use 'styles/fonts'; @use 'styles/palette'; @use 'styles/tokens'; @use 'styles/motion';`.
- Consumes: V252-2 `capture`/`compare` and label `before`; V252-3 `compileScssFile` and the build options.

Not touched: `swingbot/core/**` (Global Constraints) keeps its `tokens.css` comment cites in `chart_style.py`; `swingbot/admin/static/tokens.css` cites (a file deleted long ago) stay; `style-rules.spec.ts:51`'s `'styles.css'` is a fake name that selects the `.css` branch and stays. Between this task and V252-5, `allSources()` does not walk `styles.scss` (it reads `.ts/.css/.html`); V252-5 widens the walk and puts it back in `all-sources.spec.ts`.

- [ ] **Step 1: Re-run the start gate**

Run: `python scripts/dev/frontend_start_gate.py` plus `--allow <path>` for each worktree the partner ruled on in the index `## Handoff`.
Expected: exit 0. Exit 1 → stop with `BLOCKED: start gate` naming the paths; nothing below runs.

- [ ] **Step 2: Keep the unrenamed global stylesheet for comparison**

```bash
npm --prefix frontend run build > logs/v252/build-v4-pre.txt 2>&1; echo "build exit $?"
cp frontend/dist/frontend/browser/styles-*.css logs/v252/styles-pre.css
```

- [ ] **Step 3: Write the failing spec change**

In `frontend/src/app/ui/motion-css.spec.ts` replace the `@import` case (lines 94–98):

```ts
  it('is used by styles.scss right after _tokens.scss, every partial in tier order', () => {
    const uses = [...STYLES.matchAll(/@use\s+'([^']+)';/g)].map(([, path]) => path);
    expect(uses).toEqual(['styles/fonts', 'styles/palette', 'styles/tokens', 'styles/motion']);
    expect(STYLES).not.toMatch(/@import\b/);
  });
```

and change line 15 to `const STYLES = uncomment(read('src/styles.scss'));`.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts`
Expected: FAIL, `ENOENT … src/styles.scss`.

- [ ] **Step 4: Rename**

```bash
git mv frontend/src/styles.css frontend/src/styles.scss
for f in palette tokens motion fonts; do git mv "frontend/src/styles/$f.css" "frontend/src/styles/_$f.scss"; done
```

- [ ] **Step 5: Turn the imports into `@use`**

The top of `frontend/src/styles.scss` becomes (Sass requires `@use` before any rule; comments may sit between):

```scss
/* Global styles. Everything component-level lives with its component --
 * this file is tokens, the document base, and nothing else. */
@use 'styles/fonts';
/* Tier 1 before tiers 2 and 3: _tokens.scss refers to these names (spec v167 § 1). */
@use 'styles/palette';
@use 'styles/tokens';
@use 'styles/motion';
```

Everything below line 8 stays byte for byte. In `frontend/angular.json` change `"styles": ["src/styles.css"]` to `"styles": ["src/styles.scss"]`.

- [ ] **Step 6: Sweep every other reference**

Save as `logs/v252/sweep.py` (a one-off, not committed) and run `python logs/v252/sweep.py`:

```python
"""v252 V252-4: rename every cite of the five global stylesheets. One-off."""
import re
import subprocess
from pathlib import Path

ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
PARTIAL = re.compile(r"(?<!static/)(?<![\w.-])(palette|tokens|motion|fonts)\.css\b")
ENTRY = re.compile(r"(?<![\w.-])styles\.css\b")
SKIP = ("docs/superpowers/", ".superpowers/", "swingbot/core/", "frontend/package-lock.json",
        "frontend/chart-harness/index.html", "frontend/src/app/ui/testing/style-rules.spec.ts")

listed = subprocess.check_output(
    ["git", "grep", "-l", "-E", r"(palette|tokens|motion|fonts|styles)\.css"], cwd=ROOT, text=True).split()
for rel in listed:
    if rel.startswith(SKIP):
        continue
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    new = ENTRY.sub("styles.scss", PARTIAL.sub(r"_\1.scss", text))
    if new != text:
        path.write_bytes(new.encode("utf-8"))
        print("swept", rel)
```

Then the hand edits the sweep cannot make:

- `frontend/src/app/ui/motion-home.spec.ts`: the walker filter `/\.(ts|css)$/` becomes `/\.(ts|css|scss)$/` (the sweep already set `KEYFRAME_HOME = 'styles/_motion.scss'` and the `'styles.scss'` name).
- `frontend/src/app/ui/all-sources.spec.ts`: the included list becomes `['app/ui/button.ts', 'app/shell/shell.css', 'index.html']`, with the comment `// styles.scss rejoins when V252-5 walks .scss` above it.
- `frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts:231`: `.replace(/@import[^;]+;/g, '')` becomes `.replace(/@(?:import|use)[^;]+;/g, '')`.

Check nothing stale is left:

```bash
git grep -nP "(?<!static/)(?<![\w.-])(palette|tokens|motion|fonts|styles)\.css\b" -- ':!docs/superpowers' ':!.superpowers' ':!swingbot/core' ':!frontend/package-lock.json'
```

Expected: only `frontend/src/app/ui/testing/style-rules.spec.ts:51` (the fake name) and the two `chart-harness/index.html` links, which Step 7 replaces.

- [ ] **Step 7: Give the chart harness a compiled stylesheet**

`frontend/chart-harness/tokens.scss`:

```scss
/* The harness loads tokens in a plain browser, which cannot read SCSS. The
 * README's run steps compile this to tokens.css (git-ignored). */
@use '../src/styles/palette';
@use '../src/styles/tokens';
```

In `frontend/chart-harness/index.html` replace the two `<link rel="stylesheet" href="../src/styles/…css" />` lines (6–7) with `<link rel="stylesheet" href="./tokens.css" />`. In `frontend/chart-harness/README.md`'s run block, after the `npx esbuild …` line add `npx sass --no-source-map chart-harness/tokens.scss chart-harness/tokens.css`. In `frontend/.gitignore` under `# Miscellaneous` add `/chart-harness/tokens.css`. Check it compiles:

```bash
node frontend/node_modules/sass/sass.js --no-source-map frontend/chart-harness/tokens.scss frontend/chart-harness/tokens.css && grep -c -- "--panel-radius" frontend/chart-harness/tokens.css
git status --short frontend/chart-harness/
```

Expected: a count ≥ 1, and `tokens.css` absent from `git status` (ignored).

- [ ] **Step 8: Run the Python readers**

Run each: `python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py`, `... file tests/dev/test_vendored_fonts.py`, `... file tests/scripts/test_testrun_escalation.py`, `... file tests/charts/test_chart_theme.py`; then `python scripts/dev/dump_tokens.py --check`.
Expected: all PASS; `--check` exits 0 (the resolved fixture is unchanged, content is byte-identical).

- [ ] **Step 8b: Keep `spacing.spec.ts` seeing the tokens**

`frontend/src/app/ui/spacing.spec.ts` walks `/\.(ts|css)$/`, so after the rename it no longer sees `styles/_tokens.scss` and reports every `var(--…)` as undefined. Change that one filter to `/\.(ts|css|scss)$/` here (controller fix, 2026-11-26) so this commit stays green. V252-5b still adds the minimum file count to it; it finds the filter already widened and leaves it.

- [ ] **Step 9: Run the frontend readers**

```bash
node frontend/scripts/ng-test.mjs frontend \
  --include src/app/ui/spacing.spec.ts \
  --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts \
  --include src/app/ui/all-sources.spec.ts --include src/app/ui/primitives.spec.ts \
  --include src/app/ui/tokens.spec.ts --include src/app/ui/elevation.spec.ts \
  --include src/app/ui/hit-area.spec.ts --include src/app/ui/contrast.spec.ts \
  --include src/app/ui/fonts.spec.ts --include src/app/ui/long-press.spec.ts \
  --include src/app/ui/register.spec.ts --include src/app/ui/spinner.spec.ts \
  --include src/app/ui/stat-strip.spec.ts --include src/app/ui/stat-tile.spec.ts \
  --include src/app/ui/text-styles.spec.ts --include src/app/shell/toast-host.spec.ts \
  --include src/app/ui/button.spec.ts --include src/app/ui/resolve-token.spec.ts \
  --include src/app/ui/scss-foundation.spec.ts --include src/app/ui/testing/style-rules.spec.ts \
  --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/theme.service.spec.ts \
  --include src/app/workspaces/dashboard/panels/trading-performance.spec.ts \
  --include src/app/workspaces/dashboard/trade-drawer.spec.ts
```

Expected: PASS, 0 failed. `scss-foundation.spec.ts` now also checks `_palette/_tokens/_motion/_fonts.scss` for top-level `$` variables and colour functions; a hit there is a real D1/D2 finding to report, not to suppress. A worker-start timeout is a re-run (vitest.config.ts header).

- [ ] **Step 10: Prove the global stylesheet did not change**

```bash
npm --prefix frontend run build > logs/v252/build-v4.txt 2>&1; echo "build exit $?"
cp frontend/dist/frontend/browser/styles-*.css logs/v252/styles-post.css
cmp logs/v252/styles-pre.css logs/v252/styles-post.css && echo "global CSS byte-identical"
```

Expected: build exit 0. If `cmp` reports a difference, the screenshot compare below is the judge. Then copy `frontend/dist/frontend/browser/` into `swingbot/admin/static/app/`, restart the local `python admin_ui.py` from `.env` (as in V252-2 Step 6), and run:

```bash
python scripts/dev/ui_screenshot_diff.py capture --label after-v4 --replay-har
python scripts/dev/ui_screenshot_diff.py compare --before before --after after-v4
```

Expected: compare exits 0 (no region over 0.1%). Any failing region is a defect in this task or V252-3: fix it, never loosen the limit. Delete `logs/v252-shots/after-v4` once it passes (V252-15 takes the real `after-p1` shots).

- [ ] **Step 11: Commit**

```bash
git add -A frontend/src frontend/angular.json scripts/dev/dump_tokens.py tests/dev tests/scripts tests/charts
git commit -m "refactor(v252): global stylesheets become SCSS partials loaded with @use, every reader moved with them (V252-4)"
git add frontend/chart-harness/tokens.scss frontend/chart-harness/index.html frontend/chart-harness/README.md frontend/.gitignore
git commit -m "build(v252): chart harness compiles its tokens from the partials (V252-4)"
git add -u frontend/proxy.conf.json frontend/vitest.config.ts frontend/scripts scripts/dev/select_tests.py swingbot/admin docs/features docs/claude
git commit -m "docs(v252): cite the renamed stylesheets (V252-4)"
```

The rename and its readers share one commit (spec §1.2), so no commit is red. Check `git status --short` is clean apart from git-ignored artefacts; `logs/v252/sweep.py` is never committed.

