# v252 Part 3 — the five scripted move batches (V252-9..V252-13)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md](../specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md)
**Index:** [2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md](2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

This part moves every remaining component's styles into its own
`.component.scss` with V252-7's script, in five batches, one commit each.
Every batch follows the one procedure below; a task lists only what is its
own: the files, the spec sites that read their style text, the gate-list
entries that rename, and the expected counts. Inline literals that
interpolate TS are gone already (V252-8), so the script refuses nothing.

Contracts used throughout, from earlier parts: `componentCss(tsSrcRelPath, selector?)`,
`ruleBody(css, selector)` and `globalCss()` in `frontend/src/app/ui/testing/component-css.ts`
(V252-5); `styleRules(name, source)` compiling a `.scss` name (V252-5); the
move script `scripts/dev/v252_move_styles.py` and its naming rule (V252-7:
one styled component → `<base>.component.scss`, several →
`<base>.<selector minus sb->.component.scss`); `inline_style_blocks` and
`unescape_template` in `scripts/dev/v252_style_inventory.py` (V252-1); the
source rules in `frontend/src/app/ui/testing/scss-rules.ts`, which already
run over every `.scss` (V252-6), so each moved file must land obeying them.

# Batch procedure (every task in this part follows it)

**Why the order is what it is.** `componentCss()` reads a component's
compiled CSS wherever its styles live, so a spec switched to it is green
*before* the move and stays green after it. Each batch therefore switches
its known spec sites first on the unmoved tree (P3), proves them green
(P4), moves (P5), proves the compiled CSS of every moved component is the
same as before (P6) and then reruns the specs (P7). An assertion still
reading a `.ts` for style text then fails loudly — except a **negative**
one (`.not.toContain('--text-faint')`), which would pass on nothing once
the styles leave the `.ts`. Every negative style assertion of each batch is
therefore listed in its task, by spec and line (line numbers as of
2026-11-26; match on the quoted text if they moved).

**P0. Preconditions.** The previous task is committed; `git status --short`
prints nothing; you are in the plan's worktree (every path below is
relative to its root).

**P1. The checker (one-off, never committed).** V252-9 saves this as
`logs/v252/batch_check.py`; later tasks reuse it (if it is missing, save it
again from here). `logs/` is git-ignored.

```python
"""v252 V252-9..13: per-batch checks for the style move. One-off, never committed.

    python logs/v252/batch_check.py snapshot <label> <ts-path-or-glob>...
        compile every styled component's CSS into logs/v252/compiled/<label>/
    python logs/v252/batch_check.py compare <before> <after>
        exit 1 unless every component compiles to the same CSS (comments aside)
    python logs/v252/batch_check.py sites <ts-path-or-glob>...
        every spec line that names one of the files: review that each reads componentCss
    python logs/v252/batch_check.py includes <git-pathspec>...
        the --include arguments for the batch's specs plus the shared style gates
"""
import glob
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
APP = FRONTEND / "src" / "app"
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
from v252_style_inventory import inline_style_blocks, unescape_template  # noqa: E402

SASS = ["node", str(FRONTEND / "node_modules" / "sass" / "sass.js"), "--no-source-map",
        f"--load-path={FRONTEND / 'src' / 'styles'}"]
OUT = ROOT / "logs" / "v252" / "compiled"
COMPONENT = re.compile(r"@Component\(\s*\{")
SELECTOR = re.compile(r"selector:\s*'([^']+)'")
STYLE_URL = re.compile(r"styleUrl:\s*'(\./[^']+)'")
COMMENT = re.compile(r"/\*.*?\*/", re.S)
GATES = [f"src/app/ui/{name}.spec.ts" for name in (
    "all-sources", "testing/style-rules", "testing/component-css", "scss-rules", "primitives", "radius",
    "elevation", "headings", "hit-area", "money-colour", "text-styles", "type-gates", "control-border",
    "contrast", "spinner", "motion-css", "motion-home", "breakpoint-guard", "spacing", "tokens",
    "vertical-centre", "register", "icon-glyphs", "stat-strip", "layout", "button")] + [
    "src/app/workspaces/workspace-consistency.spec.ts"]


def ts_files(args: list[str]) -> list[Path]:
    paths = [Path(p) for arg in args for p in sorted(glob.glob(arg, recursive=True))]
    return [p.resolve() for p in paths if p.suffix == ".ts" and not p.name.endswith(".spec.ts")]


def styled(ts: Path) -> dict[str, tuple[str, Path | None]]:
    text = ts.read_text(encoding="utf-8")
    out = {b.selector: (unescape_template(b.text), None) for b in inline_style_blocks(text)}
    starts = [m.start() for m in COMPONENT.finditer(text)] + [len(text)]
    for a, b in zip(starts, starts[1:]):
        url, selector = STYLE_URL.search(text[a:b]), SELECTOR.search(text[a:b])
        if url and selector:
            out[selector.group(1)] = ("", ts.parent / url.group(1))
    return out


def compiled(source: str, path: Path | None) -> str:
    args = SASS + ([str(path)] if path else ["--stdin"])
    done = subprocess.run(args, input=None if path else source, capture_output=True,
                          text=True, encoding="utf-8", check=True)
    return COMMENT.sub("", done.stdout)


def snapshot(label: str, args: list[str]) -> int:
    count = 0
    for ts in ts_files(args):
        for selector, (source, path) in styled(ts).items():
            key = ts.relative_to(APP).as_posix().replace("/", "__") + "#" + re.sub(r"[^\w-]+", "-", selector)
            target = OUT / label / f"{key}.css"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(compiled(source, path), encoding="utf-8", newline="\n")
            count += 1
    print(f"{label}: {count} components compiled")
    return 0


def compare(before: str, after: str) -> int:
    a = {p.name: p.read_text(encoding="utf-8") for p in (OUT / before).glob("*.css")}
    b = {p.name: p.read_text(encoding="utf-8") for p in (OUT / after).glob("*.css")}
    bad = sorted(set(a) ^ set(b)) + sorted(n for n in set(a) & set(b) if a[n] != b[n])
    for name in bad:
        print(f"DIFFERS {name}")
    print(f"{len(set(a) & set(b)) - len(bad)} of {len(a)} components compile identically")
    return 1 if bad or not a else 0


def sites(args: list[str]) -> int:
    for ts in ts_files(args):
        stem = ts.relative_to(APP).as_posix().removesuffix(".ts") + "."
        found = subprocess.run(["git", "grep", "-n", "-F", stem, "--", "frontend/src/*.spec.ts"],
                               cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout
        print(found, end="")
    return 0


def includes(pathspecs: list[str]) -> int:
    specs = subprocess.run(["git", "ls-files", "--", *pathspecs], cwd=ROOT, capture_output=True,
                           text=True, encoding="utf-8", check=True).stdout.split()
    names = sorted({s.removeprefix("frontend/") for s in specs} | set(GATES))
    print(" ".join(f"--include {name}" for name in names))
    return 0


if __name__ == "__main__":
    command, rest = sys.argv[1], sys.argv[2:]
    sys.exit({"snapshot": lambda: snapshot(rest[0], rest[1:]), "compare": lambda: compare(*rest),
              "sites": lambda: sites(rest), "includes": lambda: includes(rest)}[command]())
```

Comments are dropped before comparing because they cannot paint a pixel
and prettier may re-indent their continuation lines; every declaration,
selector and at-rule must be byte-identical (D4). Identical compiled CSS
also means identical compiled size, so no component can cross the 8kB
`anyComponentStyle` budget in a batch whose compare passes.

**P2. Snapshot before.** `python logs/v252/batch_check.py snapshot v<N>-before <the task's globs>`.

**P3. Switch the task's spec sites** (on the unmoved tree), with these recipes:

- **R1 — a spec reads a component's `.ts` for style text.** Keep the read
  (template and class assertions still use it) and add, beside it, the
  compiled CSS: `const SOURCE_CSS = componentCss('app/ui/chip.ts');` (an
  UPPER name gets `_CSS`, a lower one `Css`: `source` → `sourceCss`; a file
  styling several components passes the selector). Import it with the
  relative path from the spec: `ui/` → `'./testing/component-css'`,
  `ui/<sub>/` → `'../testing/component-css'`, `shell/` → `'../ui/testing/component-css'`,
  `shell/<sub>/` and `workspaces/<ws>/` → `'../../ui/testing/component-css'`,
  `workspaces/<ws>/<sub>/` → `'../../../ui/testing/component-css'`. Every
  assertion about style text then reads the CSS variable; if the original
  variable is left with no reader, delete it (and `readFileSync`/`join`
  imports nobody uses, or lint fails).
- **R2 — the negatives listed in the task.** Each reads the CSS variable;
  one marked **both** asserts on `` `${SOURCE}\n${SOURCE_CSS}` `` because its
  text could sit in a template or a stylesheet (`--text-faint`, a hex
  colour, a keyframe name).
- **R3 — Sass's output form.** Compiled CSS is Sass `expanded`: one
  declaration per line, `selector {` on its own line, selector lists joined
  with `, ` (`styleRules` and `ruleBody` already flatten them), numbers
  normalised (`.4` → `0.4`). A regex such as `/\.a\s*\{[^}]*gap:/` works
  unchanged. An exact one-line text (`'.a { x: 1; y: 2; }'`) becomes
  `expect(ruleBody(CSS, '.a')).toBe('x: 1; y: 2;')`. A regex that needs a
  newline before a selector (`\n\s*\.ring\s*\{`) reads `'\n' + CSS`, since a
  file's first rule has none. Indentation anchors copied from an inline
  literal do not exist in compiled CSS (a top-level rule starts at column 0
  and closes with `
}`; a rule inside `@media` is indented two spaces):
  `
 {4}\}` becomes `
\}` and `
 {4}input \{` becomes `
\s*input \{`.
  An extractor ending in `?? ''` (`const PHONE = SOURCE.match(/@media …/)?.[1] ?? ''`)
  also gains `expect(PHONE).not.toBe('')` in its first case, so its
  negatives cannot pass on nothing. A minified literal
  (`':host{display:block;min-width:0}'`) becomes
  `expect(ruleBody(CSS, ':host')).toBe('display: block; min-width: 0;')`.
  Never weaken a case to a fragment, never drop
  a case the task does not name; if Sass's form differs, print
  `componentCss('<path>')` once and write the expected text in that form.
- **R4 — gate lists keyed by a file name** (`allSources()` / `styleRules`
  names, `readFileSync` paths). The task names each entry and its new
  value: a `.ts` name becomes the `.component.scss` the script writes,
  because that is where the rule now lives.

**P4. Run the batch's specs and the shared gates on the unmoved tree:**
`node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes <the task's spec pathspecs>)`.
Expected: PASS, 0 failed. A failure here is a switch written wrongly; fix it
before moving anything. (R4 renames point at files that do not exist yet,
so P3 leaves them for P7a.)

**P5. Move.** `python scripts/dev/v252_move_styles.py <the task's globs>`.
Expected: exit 0, no `REFUSED` line, and the task's count of `wrote` lines.
A refusal is a form the script does not know: stop with
`BLOCKED: <file>: <reason>` rather than editing the script or the file.

**P6. Compare.** `python logs/v252/batch_check.py snapshot v<N>-after <the task's globs>`, then
`python logs/v252/batch_check.py compare v<N>-before v<N>-after`.
Expected: `<count> of <count> components compile identically`, exit 0.
A `DIFFERS` line is a defect in the script or a mixin: stop with
`BLOCKED:` and the file name; never hand-edit the output to match.

**P7a. Apply the task's R4 renames**, now that the `.component.scss` files exist.

**P7. Rerun P4's command**, plus
`python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py`.
Expected: PASS, 0 failed. A newly failing assertion is a style read the
task's list missed: switch it with R1/R3 and rerun. Then
`python logs/v252/batch_check.py sites <the task's globs>` and check every
line it prints is either a `componentCss`/`.component.scss` read or a read
of template or class code.

**P8. Build.** `npm --prefix frontend run build > logs/v252/build-v<N>.txt 2>&1; echo "build exit $?"`.
Expected: `build exit 0`, and
`grep -c "exceeded maximum budget" logs/v252/build-v<N>.txt` no higher than
the same count over `logs/v252/build-before.txt` (V252-1). A non-zero exit
after a passing P6 is not a budget problem: stop with `BLOCKED:` and the
first error line.

**P9. Commit** once, so the moved components and the specs that read them
are never apart: `git add -u frontend/src`, `git add` the task's new
`.component.scss` glob, then `git status --short` must list nothing
unstaged or untracked under `frontend/src`. The commit message is given in
each task.

# Phase E — the five batches

### Task V252-9: Move batch 1: `ui/` files `a`–`k`

**Model:** sonnet — a scripted move plus spec rewrites whose every site is listed; the one judgment is writing an expectation in Sass's output form (R3).

**Files:**
- Modify (by the script): `frontend/src/app/ui/{age-hint,async,button,chart-container,chip-row,chip,column-picker,confidence-cell,confirm-dialog,control-bar,date-range,direction-arrow,donut,empty-state,excursion-estimate,exposure-strip,field,figure,filter-bar,form-controls,freshness,guide-link,heat-grid,hint,icon,incomplete-note,inline-md}.ts` (27 files)
- Create (by the script): 31 `frontend/src/app/ui/*.component.scss` — one per file, except `figure.{figure,figure-strip}`, `filter-bar.{filter-bar,filter-chips}` and `form-controls.{select,text-input,checkbox}.component.scss`
- Modify (component specs): `frontend/src/app/ui/{async,button,chip,confidence-cell,control-bar,date-range,empty-state,field,filter-bar,form-controls,freshness,heat-grid,hint}.spec.ts`
- Modify (gates, switched whole so later batches need not touch them): `frontend/src/app/ui/{contrast,spinner,vertical-centre,elevation,text-styles}.spec.ts`
- Modify (R4 renames): `frontend/src/app/ui/{all-sources,money-colour,control-border,hit-area,headings,motion-css}.spec.ts`, `frontend/src/app/ui/testing/style-rules.spec.ts`
- Create, never committed: `logs/v252/batch_check.py` (§ Batch procedure P1)

**Interfaces:**
- Consumes: V252-5 `componentCss`, `ruleBody`, `styleRules` (`.scss` branch); V252-7 CLI; V252-1 `inline_style_blocks`, `unescape_template`.
- Produces: none new. `logs/v252/batch_check.py` is reused by V252-10..V252-13.

Follow § Batch procedure with `<N>` = 9, the glob `'frontend/src/app/ui/[a-k]*.ts'` and the spec pathspec `':(glob)frontend/src/app/ui/[a-k]*.spec.ts'`. The glob also matches the five V252-8 components (`bar-list`, `chart-tooltip`, `dot-plot`, `gauge`, `histogram`) and non-component files; the script leaves both alone.

- [ ] **Step 1: Save the checker and snapshot (P1, P2)**

Save `logs/v252/batch_check.py` from § Batch procedure P1, then:

```bash
python logs/v252/batch_check.py snapshot v9-before 'frontend/src/app/ui/[a-k]*.ts'
```

Expected: `v9-before: 36 components compiled` (the 31 to move and the 5 moved in V252-8).

- [ ] **Step 2: Switch the component specs (P3, R1-R3)**

R1 on each read below (keep the `.ts` read for template assertions, add the CSS twin, point every style assertion at it), then R2 on the listed negatives:

| Spec | Read (line) | CSS twin | Negatives (R2) |
|---|---|---|---|
| `async.spec.ts` | `source` (218), `ASYNC` (285) | `sourceCss` = `componentCss('app/ui/async.ts')`; `ASYNC_STYLES` (286, today `ASYNC.slice(ASYNC.indexOf('styles:'))…`, which would slice from -1 once the styles leave) becomes `componentCss('app/ui/async.ts').replace(/\/\*[\s\S]*?\*\//g, '')`, and every style case in that describe reads it | 230 `'sb-shimmer'` **both**, 231 `'sb-pulse-soft'` **both**, 320 `'color-mix('` on `ASYNC_STYLES` |
| `button.spec.ts` | `SOURCE` (55) | `SOURCE_CSS` = `componentCss('app/ui/button.ts')`; the `rule` helper (57) and the `own` box-shadow scan (185) read it | — |
| `chip.spec.ts` | `SOURCE` (9) | `SOURCE_CSS` = `componentCss('app/ui/chip.ts')` | 68 `'min-height: 28px'`, 72 `/\.q4 \{[^}]*--info/`, 82 `'color-mix('` |
| `confidence-cell.spec.ts` | `SOURCE` (9) | `SOURCE_CSS` | 99 `'--text-faint'` **both** |
| `control-bar.spec.ts` | `CONTROL_BAR_SOURCE` (70) | `CONTROL_BAR_CSS`; the phone extractors (79, 154) and the two `rule` helpers (104, 152) read it | 84 `'max-width: 640px'`, 167 `/align-items:\s*center/` |
| `date-range.spec.ts` | `RANGE_SOURCE` (65) | `RANGE_CSS`; `RANGE_PHONE` (66) and the `input` rule (115) read it | — |
| `empty-state.spec.ts` | `SOURCE` (10) | `SOURCE_CSS`; the `.empty` match in 24 reads it | (24's `not.toMatch(/border|background/)` follows its match) |
| `field.spec.ts` | `SOURCE` (10) | `SOURCE_CSS`; `PHONE` (11), 96-99 and the `:host` rule (103) read it | — |
| `filter-bar.spec.ts` | `SOURCE` (8) | `BAR_CSS` = `componentCss('app/ui/filter-bar.ts', 'sb-filter-bar')`, `CHIPS_CSS` = `componentCss('app/ui/filter-bar.ts', 'sb-filter-chips')` | 94 `/\.chip:hover \{/` on `CHIPS_CSS` |
| `form-controls.spec.ts` | `SOURCE` (10) | `SOURCE_CSS` = the three components joined (code below) | 64 `/text-transform:\s*uppercase/`, 65 `/letter-spacing:\s*0\.1em/`, 102 `'background: var(--surface);'`; 73 `'--text-faint'` **both** |
| `freshness.spec.ts` | `source` (64) | `sourceCss` = `componentCss('app/ui/freshness.ts')` | — |
| `heat-grid.spec.ts` | `HEAT_SOURCE` (5) | `HEAT_CSS`; 44-45 become `ruleBody` cases (below); 46 (an import) stays on `HEAT_SOURCE` | — |
| `hint.spec.ts` | `SOURCE` (16) | `SOURCE_CSS` = `componentCss('app/ui/hint.ts')` | 184 `/\.glyph\s*\{/` (183, 734, 735 are code: they stay) |

In `filter-bar.spec.ts`, 20 (`:host { … container: filter-bar / inline-size`) and 42 (`:host:has(> .bar:empty)`) read `BAR_CSS`; 50 (`/* v179 chips */ @media …`) and 65 (`selector: 'sb-filter-chips'[\s\S]*?:host { …`) read `CHIPS_CSS`, 65 as `expect(ruleBody(CHIPS_CSS, ':host')).toContain('display: block; min-width: 0; max-width: 100%;')`. Sass keeps the `/* v179 chips */` comment, so 50 keeps its anchor and closes on `\n\}` (R3).

`form-controls.spec.ts`, beside `SOURCE`:

```ts
/** v252: the three form controls' compiled CSS, wherever it lives. */
const SOURCE_CSS = ['sb-select', 'sb-text-input', 'sb-checkbox']
  .map((selector) => componentCss('app/ui/form-controls.ts', selector))
  .join('\n');
```

`heat-grid.spec.ts` 44-45:

```ts
    expect(ruleBody(HEAT_CSS, ':host')).toBe('display: block; min-width: 0; max-width: 100%;');
    expect(ruleBody(HEAT_CSS, '.scroll-x')).toBe('overflow-x: auto;');
```

`confidence-cell.spec.ts` 99's positive half:

```ts
    expect(ruleBody(SOURCE_CSS, '.score')).toBe('color: var(--text-secondary);');
```

`button.spec.ts`, three more sites. The touch-floor list:

```ts
  it.each(['app/ui/button.ts', 'app/ui/chip.ts', 'app/ui/control-bar.ts'])(
    '%s never sets min-height: 0 on an interactive host',
    (path) => {
      // tokens.css raises --control-h to 44px under a coarse pointer. A
      // component that sets min-height: 0 opts every one of its call sites out
      // of that floor, which is how chips reached ~28px on a phone.
      expect(componentCss(path)).not.toMatch(/min-height:\s*0\b/);
    },
  );
```

(the describe's `read` helper then has no reader: delete it); the touch-press case:

```ts
  it('tints the press on touch with an inset, so it is not elevation', () => {
    const block = SOURCE_CSS.match(/@media \(hover: none\) \{[\s\S]*?\n\}/);
    expect(block).not.toBeNull();
    expect(ruleBody(block![0], ':host(:not([disabled]):active)')).toBe('box-shadow: inset 0 0 0 100vmax var(--accent-soft);');
  });
```

and the uppercase describe's two `styleRules('app/ui/button.ts', SOURCE)` calls become `styleRules('button.css', SOURCE_CSS)` (a `.css` name parses the compiled text as it is).

- [ ] **Step 3: Switch the gates that read across batches**

Each of these reads `componentCss`, which is right before and after any batch, so no later task edits them again. Add the import (`'./testing/component-css'`) where it is missing.

`contrast.spec.ts`: `V186_FILES` and its loop's read become:

```ts
/** [file under src/, selector] (v252: the compiled CSS, wherever it lives). */
const V186_FILES: [file: string, selector?: string][] = [
  ['app/ui/stat-tile.ts'],
  ['app/ui/metric-card.ts'],
  ['app/ui/layout.ts', 'sb-panel'],
  ['app/ui/layout.ts', 'sb-tab-bar'],
  ['app/ui/layout.ts', 'sb-control-row'],
  ['app/ui/layout.ts', 'sb-drawer'],
  ['app/ui/panel-header.ts'],
  ['app/ui/figure.ts', 'sb-figure'],
  ['app/ui/figure.ts', 'sb-figure-strip'],
  ['app/workspaces/dashboard/panels/portfolio-value.ts'],
];
```

```ts
  for (const [file, selector] of V186_FILES) {
    it(`${file}${selector ? ` ${selector}` : ''} paints no text in --text-faint`, () => {
      const source = stripComments(componentCss(file, selector));
```

(the rest of the loop body is unchanged).

`spinner.spec.ts`: `RINGS` paths drop `src/` (`['app/ui/spinner.ts', '.ring']`, `['app/ui/data-table/data-table.ts', '.loading-spinner']`, `['app/ui/chart-container.ts', '.spinner']`) and the case reads `const source = '\n' + componentCss(path);` instead of `readFileSync`.

`vertical-centre.spec.ts`: `read('src/app/ui/magnitude.ts')`, `read('src/app/ui/icon.ts')`, `read('src/app/workspaces/gallery/gallery.ts')` and `read('src/app/ui/data-table/data-table.ts')` become `componentCss('app/ui/magnitude.ts')`, `componentCss('app/ui/icon.ts')`, `componentCss('app/workspaces/gallery/gallery.ts')` and `componentCss('app/ui/data-table/data-table.ts')`; delete `read` and the imports nobody uses.

`elevation.spec.ts`, panel primitives (the template halves stay on `ui(…)`):

```ts
  it('sb-panel puts .sb-panel on its section and paints .panel from the tokens', () => {
    expect(ui('layout.ts')).toContain('<section class="panel sb-panel">');
    expectPanelRule(componentCss('app/ui/layout.ts', 'sb-panel').match(/\.panel\s*\{[^}]*\}/)![0]);
  });

  it('sb-figure-strip carries .sb-panel on its host and paints :host from the tokens', () => {
    const line = ui('figure.ts').split('\n').find((l) => l.includes("selector: 'sb-figure-strip'"))!;
    expect(line).toMatch(/host:\s*\{\s*class:\s*'sb-panel'/);
    expectPanelRule(componentCss('app/ui/figure.ts', 'sb-figure-strip').match(/:host\s*\{[^}]*\}/)![0]);
  });

  it('sb-chart-container puts .sb-panel on its frame and paints .frame from the tokens', () => {
    expect(ui('chart-container.ts')).toContain('<figure class="frame sb-panel" [style.height.px]="height()">');
    expectPanelRule(componentCss('app/ui/chart-container.ts').match(/\.frame\s*\{[^}]*\}/)![0]);
  });
```

and in `v195 Phase 2: one overlay surface`, below `TOAST`:

```ts
  const DIALOG_CSS = '\n' + stripComments(componentCss('app/ui/confirm-dialog.ts'));
  const DRAWER_CSS = '\n' + stripComments(componentCss('app/ui/layout.ts', 'sb-drawer'));
  const TOAST_CSS = '\n' + stripComments(componentCss('app/shell/toast-host.ts'));
```

Every `ruleOf(DIALOG|DRAWER|TOAST, …)` (the `own` list, both `::backdrop` cases, the `h2` loop, `header`, `.body`) reads the `_CSS` twin, and `for (const source of [DIALOG, DRAWER, TOAST]) expect(source).not.toMatch(/box-shadow\s*:/);` loops over `[DIALOG_CSS, DRAWER_CSS, TOAST_CSS]`. The `toContain('<dialog …')` and `toContain('<button class="toast elev-overlay"')` cases stay on the `.ts` text.

`text-styles.spec.ts`, `one panel title, sentence case` (the `titles` helper and `TITLE` list stay):

```ts
  const LAYOUT_CSS = ['sb-panel', 'sb-tab-bar', 'sb-control-row', 'sb-drawer']
    .map((selector) => componentCss('app/ui/layout.ts', selector))
    .join('\n');

  it('sets sb-panel and sb-panel-header titles identically, at the 13px table step', () => {
    const panel = titles('\n' + componentCss('app/ui/layout.ts', 'sb-panel'))[0];
    const header = titles('\n' + componentCss('app/ui/panel-header.ts'))[0];
    for (const declaration of TITLE) {
      expect(panel, `layout.ts ${declaration}`).toContain(declaration);
      expect(header, `panel-header.ts ${declaration}`).toContain(declaration);
    }
  });

  it('uppercases no title in the panel, panel-header or section-head primitive', () => {
    const sheets: [string, string][] = [
      ['layout.ts', LAYOUT_CSS],
      ['panel-header.ts', componentCss('app/ui/panel-header.ts')],
      ['section-head.ts', componentCss('app/ui/section-head.ts')],
    ];
    for (const [path, css] of sheets) {
      const found = titles('\n' + css);
      expect(found.length, path).toBeGreaterThan(0);
      for (const title of found) expect(title, path).not.toContain('text-transform');
    }
  });
```

- [ ] **Step 4: Run on the unmoved tree (P4)**

```bash
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes ':(glob)frontend/src/app/ui/[a-k]*.spec.ts')
```

Expected: PASS, 0 failed.

- [ ] **Step 5: Move and compare (P5, P6)**

```bash
python scripts/dev/v252_move_styles.py 'frontend/src/app/ui/[a-k]*.ts'
python logs/v252/batch_check.py snapshot v9-after 'frontend/src/app/ui/[a-k]*.ts'
python logs/v252/batch_check.py compare v9-before v9-after
```

Expected: exit 0 with 31 `wrote` lines and no `REFUSED`; `v9-after: 36 components compiled`; `36 of 36 components compile identically`.

- [ ] **Step 6: The renames (P7a, R4)**

| Spec | Entry | Becomes |
|---|---|---|
| `all-sources.spec.ts` | `name === 'app/ui/button.ts'` (returns-the-raw-source case) | `name === 'app/ui/button.component.scss'` |
| `testing/style-rules.spec.ts` | both `button.ts` cases: `readFileSync(… 'src/app/ui/button.ts' …)`, `styleRules('app/ui/button.ts', source)` | `'src/app/ui/button.component.scss'`, `styleRules('app/ui/button.component.scss', source)`; their titles say `button.component.scss` |
| `money-colour.spec.ts` | `STATUS_STATES` `'app/ui/button.ts'` | `'app/ui/button.component.scss'` |
| `control-border.spec.ts` | `['app/ui/form-controls.ts', 'select']`, `['app/ui/form-controls.ts', 'input']`, `['app/ui/date-range.ts', 'input']` | `'app/ui/form-controls.select.component.scss'`, `'app/ui/form-controls.text-input.component.scss'`, `'app/ui/date-range.component.scss'` |
| `hit-area.spec.ts` `GROWN` | `'src/app/ui/filter-bar.ts'` (2), `'src/app/ui/column-picker.ts'` (3), `'src/app/ui/form-controls.ts'` (`.box`) | `'src/app/ui/filter-bar.filter-chips.component.scss'`, `'src/app/ui/column-picker.component.scss'`, `'src/app/ui/form-controls.checkbox.component.scss'` |
| `headings.spec.ts` `NOT_HEADINGS` | `['app/ui/figure.ts', '.value', …]` | `['app/ui/figure.figure.component.scss', '.value', …]` (check: `grep -l "value" frontend/src/app/ui/figure.*.component.scss` names that file) |
| `motion-css.spec.ts` `fallbackSites` | `file: 'app/ui/chart-container.ts'` | `file: 'app/ui/chart-container.component.scss'` |

`hit-area.spec.ts`'s `PADDED` entries are template regexes: they stay on the `.ts` files.

- [ ] **Step 7: Rerun, review the sites, build (P7, P8)**

```bash
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes ':(glob)frontend/src/app/ui/[a-k]*.spec.ts')
python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py
python logs/v252/batch_check.py sites 'frontend/src/app/ui/[a-k]*.ts'
npm --prefix frontend run build > logs/v252/build-v9.txt 2>&1; echo "build exit $?"
grep -c "exceeded maximum budget" logs/v252/build-before.txt logs/v252/build-v9.txt
```

Expected: PASS, 0 failed (both runs); every `sites` line reads `componentCss`/`.component.scss` or template/class code (`direction-arrow.spec.ts`, `figure.spec.ts`, `guide-link.spec.ts` and `shell/live/live-state.spec.ts` read only template or class code); `build exit 0`; the second count no higher than the first.

- [ ] **Step 8: Commit (P9)**

```bash
git add -u frontend/src
git add 'frontend/src/app/ui/*.component.scss'
git status --short frontend/src
git commit -m "refactor(v252): move batch 1 -- ui/ a-k styles into .component.scss, specs read compiled CSS (V252-9)"
```

`git status --short frontend/src` prints nothing before the commit. `logs/v252/batch_check.py` stays uncommitted.

### Task V252-10: Move batch 2: `ui/` files `l`–`z`, `ui/chart`, `ui/data-table`, `ui/testing`

**Model:** sonnet — the same scripted procedure as V252-9 over the next folder set; every spec site and rename is listed.

**Files:**
- Modify (by the script): `frontend/src/app/ui/{layout,magnitude,matrix,metric-card,metric-chip,page,pagination,panel-error,panel-grid,panel-header,plan-cell,plan-lifecycle-diagram,pnl-basis,pnl-cell,row-link,scatter,section-head,segmented,small-multiples,spinner,stat-strip,stat-tile,status-cell,status-indicator,status,switch,timeline,toolbar}.ts`, `frontend/src/app/ui/chart/{time-series,trade-chart}.ts`, `frontend/src/app/ui/data-table/data-table.ts` (31 files; `ui/testing/` holds no component, so the script writes nothing there)
- Create (by the script): 34 `.component.scss` — one per file, except `layout.{panel,tab-bar,control-row,drawer}.component.scss`
- Modify (component specs): `frontend/src/app/ui/{layout,matrix,metric-card,page,pagination,panel-grid,panel-header,plan-cell,plan-lifecycle-diagram,section-head,segmented,stat-strip,stat-tile,status-cell,status,switch,toolbar}.spec.ts`, `frontend/src/app/ui/data-table/data-table.spec.ts`
- Modify (specs elsewhere reading these components): `frontend/src/app/ui/async.spec.ts` (`panel-error.ts`), `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` (`data-table.ts`), `frontend/src/app/workspaces/calendar/calendar.spec.ts` (`segmented.ts`), `frontend/src/app/workspaces/trades/trade-detail.spec.ts` (`status-indicator.ts`)
- Modify (R4 renames): `frontend/src/app/ui/{radius,control-border,hit-area,headings,motion-css}.spec.ts`

**Interfaces:**
- Consumes: V252-5 `componentCss`, `ruleBody`; V252-7 CLI; V252-9's `logs/v252/batch_check.py`.
- Produces: none new. V252-18 later edits `frontend/src/app/ui/layout.panel.component.scss` and `frontend/src/app/ui/panel-header.component.scss`, which this task creates.

Follow § Batch procedure with `<N>` = 10. The globs, used by P2, P5, P6 and P7:

```bash
G10="frontend/src/app/ui/[l-z]*.ts frontend/src/app/ui/chart/*.ts frontend/src/app/ui/data-table/*.ts frontend/src/app/ui/testing/*.ts"
```

and the spec pathspecs, used by P4 and P7:

```bash
S10="':(glob)frontend/src/app/ui/[l-z]*.spec.ts' ':(glob)frontend/src/app/ui/chart/*.spec.ts' frontend/src/app/ui/data-table/data-table.spec.ts ':(glob)frontend/src/app/ui/testing/*.spec.ts' frontend/src/app/ui/async.spec.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/calendar/calendar.spec.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts"
```

Each command below spells them out, so no shell variable has to survive between calls. The `[l-z]` glob also matches the seven V252-8 components there (`line-chart`, `market-value`, `position-price` with two, `share-bar`, `sparkline`, `strip-plot`, `waterfall`); the script leaves them alone.

- [ ] **Step 1: Snapshot (P2)**

```bash
python logs/v252/batch_check.py snapshot v10-before 'frontend/src/app/ui/[l-z]*.ts' 'frontend/src/app/ui/chart/*.ts' 'frontend/src/app/ui/data-table/*.ts' 'frontend/src/app/ui/testing/*.ts'
```

Expected: `v10-before: 42 components compiled` (34 to move, 8 moved in V252-8).

- [ ] **Step 2: Switch the specs (P3, R1-R3)**

| Spec | Read (line) | CSS twin | Negatives (R2) |
|---|---|---|---|
| `layout.spec.ts` | `SOURCE` (16) | `LAYOUT_CSS` (code below); the `rule` helper (18) reads it | 158 `/\.stacked \{/` |
| `matrix.spec.ts` | `src` (72) | `srcCss` = `componentCss('app/ui/matrix.ts')` | — |
| `metric-card.spec.ts` | `SOURCE` (59, 125) | `SOURCE_CSS` = `componentCss('app/ui/metric-card.ts')` | 82, 93, 94 `'--tile-tint-off'`, 95 `'linear-gradient'`, 114 `.label` rule, 119 `color: var(--text-faint)` |
| `page.spec.ts` | `pageSource` (78), `source` (161) | `pageCss`, `sourceCss` = `componentCss('app/ui/page.ts')` | — |
| `pagination.spec.ts` | `SOURCE` (10) | `SOURCE_CSS` | 108 `'--text-faint'` **both** |
| `panel-grid.spec.ts` | `SOURCE` (5) | `SOURCE_CSS` | — |
| `panel-header.spec.ts` | `SOURCE` (49, 91, 133, 168) | `SOURCE_CSS` = `componentCss('app/ui/panel-header.ts')` | 55 `/align-items:\s*center/` |
| `plan-cell.spec.ts` | `source` (21) | `sourceCss` | — |
| `plan-lifecycle-diagram.spec.ts` | `src` (78, 84) | `srcCss` | 87 `/overflow-x:\s*(auto|scroll)/` |
| `section-head.spec.ts` | `SOURCE` (70, 82) | `SOURCE_CSS` | — |
| `segmented.spec.ts` | `SOURCE` (4) | `SOURCE_CSS` | 33 `/\.segment:hover \{/`, 95 `/flex-wrap:\s*wrap/`, 102 `'max-width: 640px'` |
| `stat-strip.spec.ts` | `STRIP_CSS` (23), `CARD` (25) | `STRIP_CSS` becomes `uncomment(componentCss('app/ui/stat-strip.ts'))` (today it slices `styles:` to `export class StatStrip`); `CARD_CSS` = `componentCss('app/ui/metric-card.ts')` | on `STRIP`: 108 `'--panel-bg'`, 109 `'::ng-deep'`, 158 `'--tile-tint-off'`, 212 `'--panel-shadow-lift'` move to `STRIP_CSS`; on `CARD`: 159, 261, 262 move to `CARD_CSS` |
| `stat-tile.spec.ts` | `SOURCE` (89, 160) | `SOURCE_CSS` = `componentCss('app/ui/stat-tile.ts')` | 122, 179, 201 `color: var(--text-faint)` |
| `status-cell.spec.ts` | `src` (159) | `srcCss`; 167's `src.match(/\.cell \{[^}]*\}/)` reads it | 167 `/flex-wrap/` (follows its match) |
| `status.spec.ts` | `SOURCE` (2) | `SOURCE_CSS` | 9 `/--pos|--neg/` **both** |
| `switch.spec.ts` | `source` (102) | `sourceCss` | 104 `/text-overflow|white-space: nowrap/`, 105 `/pointer: coarse/`; 106 hex/rgb **both** |
| `toolbar.spec.ts` | `TOOLBAR_SOURCE` (121) | `TOOLBAR_CSS` | — |
| `data-table/data-table.spec.ts` | `DATA_TABLE_SOURCE` (969) | `DATA_TABLE_CSS` = `componentCss('app/ui/data-table/data-table.ts')` | 1321 `'color: var(--text-faint)'` (887-889 are template: they stay) |
| `async.spec.ts` | `PANEL_ERROR` (287) | `PANEL_ERROR_CSS` = `componentCss('app/ui/panel-error.ts')`; every `ruleIn(PANEL_ERROR, …)` reads it | — |
| `dashboard.spec.ts` | 669's `read('src/app/ui/data-table/data-table.ts')` | — | 670 `/Cards instead of a table/` **both**: `` `${read('src/app/ui/data-table/data-table.ts')}\n${componentCss('app/ui/data-table/data-table.ts')}` `` (the citation may sit in a style comment, which Sass keeps) |
| `calendar.spec.ts` | `segmented` (851) | becomes `componentCss('app/ui/segmented.ts')` (852 is its only reader) | — |
| `trade-detail.spec.ts` | `indicator` (1136) | `indicatorCss` = `componentCss('app/ui/status-indicator.ts')`; 1137-1138 read it | — |

`layout.spec.ts`, replacing `SOURCE`'s `rule` helper (keep `SOURCE` for the template cases):

```ts
/** v252: the four layout components' compiled CSS, in file order, wherever it lives. */
const LAYOUT_CSS = ['sb-panel', 'sb-tab-bar', 'sb-control-row', 'sb-drawer']
  .map((selector) => componentCss('app/ui/layout.ts', selector))
  .join('\n');
const rule = (selector: string) => LAYOUT_CSS.match(new RegExp(`${esc(selector)}\\s*\\{[^}]*\\}`))?.[0] ?? '';
```

and its drawer phone case (166-172) becomes:

```ts
    const phone = componentCss('app/ui/layout.ts', 'sb-drawer').match(/@media \(max-width: 639px\) \{\s*\.drawer \{[\s\S]*?\n\}/);
    expect(phone).not.toBeNull();
    expect(ruleBody(phone![0], '.drawer')).toBe('margin: auto 0 0; width: 100vw; height: auto; max-height: 85dvh;');
    expect(ruleBody(phone![0], '.drawer.elev-overlay')).toBe('border-radius: var(--panel-radius) var(--panel-radius) 0 0; border-width: 1px 0 0;');
    expect(ruleBody(phone![0], '.drag-handle')).toMatch(/^display: block;/);
    expect(rule('.drag-handle')).toContain('display: none');
```

Every other `SOURCE.match(…)` in `layout.spec.ts` that reads a rule (170's neighbours, 339-369, 736, 758, 765) reads `LAYOUT_CSS` with R3; the template cases (`<section class="panel sb-panel">`, `<dialog …`) stay on `SOURCE`.

`status.spec.ts` 9:

```ts
  it('uses shape/fill rather than P&L hue', () => {
    expect(ruleBody(SOURCE_CSS, '.partial .marker')).toBe('background: linear-gradient(to right, currentColor 50%, transparent 50%);');
    expect(`${SOURCE}\n${SOURCE_CSS}`).not.toMatch(/--pos|--neg/);
  });
```

`trade-detail.spec.ts` 1137-1138:

```ts
    expect(ruleBody(indicatorCss, '.wrap')).toContain('align-items: baseline');
    expect(ruleBody(indicatorCss, '.dot, .track')).toBe('align-self: center;');
```

(1133-1135, `.trade-title` in `trade-detail.ts`, is V252-13's.)

- [ ] **Step 3: Run on the unmoved tree (P4)**

```bash
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes ':(glob)frontend/src/app/ui/[l-z]*.spec.ts' ':(glob)frontend/src/app/ui/chart/*.spec.ts' frontend/src/app/ui/data-table/data-table.spec.ts ':(glob)frontend/src/app/ui/testing/*.spec.ts' frontend/src/app/ui/async.spec.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/calendar/calendar.spec.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts)
```

Expected: PASS, 0 failed.

- [ ] **Step 4: Move and compare (P5, P6)**

```bash
python scripts/dev/v252_move_styles.py 'frontend/src/app/ui/[l-z]*.ts' 'frontend/src/app/ui/chart/*.ts' 'frontend/src/app/ui/data-table/*.ts' 'frontend/src/app/ui/testing/*.ts'
python logs/v252/batch_check.py snapshot v10-after 'frontend/src/app/ui/[l-z]*.ts' 'frontend/src/app/ui/chart/*.ts' 'frontend/src/app/ui/data-table/*.ts' 'frontend/src/app/ui/testing/*.ts'
python logs/v252/batch_check.py compare v10-before v10-after
```

Expected: exit 0, 34 `wrote` lines, no `REFUSED`; `v10-after: 42 components compiled`; `42 of 42 components compile identically`. `data-table.ts`, `layout.ts` and `stat-tile.ts` are among the largest stylesheets: identical CSS keeps them inside the budget they already met.

- [ ] **Step 5: The renames (P7a, R4)**

| Spec | Entry | Becomes |
|---|---|---|
| `radius.spec.ts` `PILLS` | `['app/ui/layout.ts', '.drag-handle']`, `['app/ui/magnitude.ts', ':host']`, `['app/ui/magnitude.ts', '.bar']`, `['app/ui/status-cell.ts', '.track']`, `['app/ui/status-indicator.ts', '.track']` | `'app/ui/layout.drawer.component.scss'`, `'app/ui/magnitude.component.scss'` (both), `'app/ui/status-cell.component.scss'`, `'app/ui/status-indicator.component.scss'` |
| `control-border.spec.ts` `CONTROLS` | `'app/ui/segmented.ts'`, `'app/ui/pagination.ts'`, `'app/ui/data-table/data-table.ts'` | `'app/ui/segmented.component.scss'`, `'app/ui/pagination.component.scss'`, `'app/ui/data-table/data-table.component.scss'` |
| `hit-area.spec.ts` `GROWN` | the three `'src/app/ui/segmented.ts'` entries | `'src/app/ui/segmented.component.scss'` |
| `headings.spec.ts` `HEADINGS` | `['app/ui/page.ts', '.title']`, `['app/ui/section-head.ts', 'h1']` | `'app/ui/page.component.scss'`, `'app/ui/section-head.component.scss'` |
| `motion-css.spec.ts` `fallbackSites` | `file: 'app/ui/data-table/data-table.ts'`, `'app/ui/status-indicator.ts'`, `'app/ui/status-cell.ts'` | `'app/ui/data-table/data-table.component.scss'`, `'app/ui/status-indicator.component.scss'`, `'app/ui/status-cell.component.scss'` |

`icon-glyphs.spec.ts`'s `GUARDED_SITES` (`plan-cell.ts`, `layout.ts`, `data-table.ts`) check accessible names in templates: they stay on the `.ts` files.

- [ ] **Step 6: Rerun, review the sites, build (P7, P8)**

```bash
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes ':(glob)frontend/src/app/ui/[l-z]*.spec.ts' ':(glob)frontend/src/app/ui/chart/*.spec.ts' frontend/src/app/ui/data-table/data-table.spec.ts ':(glob)frontend/src/app/ui/testing/*.spec.ts' frontend/src/app/ui/async.spec.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/calendar/calendar.spec.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts)
python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py
python logs/v252/batch_check.py sites 'frontend/src/app/ui/[l-z]*.ts' 'frontend/src/app/ui/chart/*.ts' 'frontend/src/app/ui/data-table/*.ts'
npm --prefix frontend run build > logs/v252/build-v10.txt 2>&1; echo "build exit $?"
grep -c "exceeded maximum budget" logs/v252/build-before.txt logs/v252/build-v10.txt
```

Expected: PASS, 0 failed (both runs); every `sites` line reads `componentCss`/`.component.scss` or template/class code (`pnl-cell.spec.ts` and `stat-tile.spec.ts`'s `table` read at 139 are template reads); `build exit 0`; the second count no higher than the first.

- [ ] **Step 7: Commit (P9)**

```bash
git add -u frontend/src
git add 'frontend/src/app/ui/*.component.scss' 'frontend/src/app/ui/chart/*.component.scss' 'frontend/src/app/ui/data-table/*.component.scss'
git status --short frontend/src
git commit -m "refactor(v252): move batch 2 -- ui/ l-z, chart and data-table styles into .component.scss (V252-10)"
```

`git status --short frontend/src` prints nothing before the commit.

### Task V252-11: Move batch 3: `shell/`, including the four `styleUrl` CSS files

**Model:** sonnet — the same scripted procedure plus one walker widening; `shell.spec.ts` has many reads, all switched by one constant.

**Files:**
- Modify (by the script): `frontend/src/app/shell/{alarm-chip,breadcrumb,killswitch-chip,more-sheet,phone-tab-bar,profile-menu,read-only-badge,refresher-banner,regime-banner,section-tabs,shock-pill,tab-bar-editor,toast-host,voice-chip}.ts`, `frontend/src/app/shell/live/{live-activity-section,live-awaiting-section,live-bot-section,live-dock,live-edge-tab,live-heat-section,live-sheet,live-strip}.ts`, `frontend/src/app/shell/palette/command-palette.ts` (23 inline) and `frontend/src/app/shell/{shell,scan-progress}.ts`, `frontend/src/app/shell/login/login.ts`, `frontend/src/app/shell/tape/tape.ts` (their `styleUrl`)
- Create (by the script): 23 `.component.scss` beside the inline components
- Rename (by the script, `git mv`): `frontend/src/app/shell/shell.css` → `shell.component.scss`, `frontend/src/app/shell/scan-progress.css` → `scan-progress.component.scss`, `frontend/src/app/shell/login/login.css` → `login.component.scss`, `frontend/src/app/shell/tape/tape.css` → `tape.component.scss` (converted onto the mixins as they move)
- Modify: `frontend/src/app/ui/testing/call-sites.ts` (walks `.scss` too)
- Modify (component specs): `frontend/src/app/shell/{alarm-chip,breadcrumb,phone-tab-bar,profile-menu,read-only-badge,regime-banner,section-tabs,shell,shock-pill,tab-bar-editor,toast-host}.spec.ts`
- Modify (R4 renames): `frontend/src/app/ui/{all-sources,headings,hit-area,money-colour,motion-css,motion-home,radius,breakpoint-guard}.spec.ts`

**Interfaces:**
- Consumes: V252-5 `componentCss`, `ruleBody`; V252-7 CLI (its `_url_move` renames a `.css` `styleUrl`); V252-9's checker.
- Produces: `callSites()` now also yields the `.scss` files outside `ui/` and `testing/` (names like `shell/alarm-chip.component.scss`), so the call-site style gates in `primitives.spec.ts` (valence law, promoted composites, G3 shadows) keep reading the styles of every component that moves from here on. V252-13 relies on it for `trade-detail.component.scss`.

Follow § Batch procedure with `<N>` = 11, the glob `'frontend/src/app/shell/**/*.ts'` and the spec pathspec `':(glob)frontend/src/app/shell/**/*.spec.ts'`.

- [ ] **Step 1: Keep the call-site gates reading the styles**

`callSites()` walks `.ts` and `.html` outside `ui/`; once a shell or workspace component's styles leave its `.ts`, the three `primitives.spec.ts` gates over it (`does not redefine .pos, .neg or .muted`, `defines none of the promoted classes`, `casts no elevation shadow`) would pass on nothing. In `frontend/src/app/ui/testing/call-sites.ts`:

```ts
      if (!/\.(ts|html|scss)$/.test(entry) || entry.endsWith('.spec.ts')) continue;
```

and append to its doc comment: ` * v252: and every .component.scss there, so the style gates over call sites still read the styles once they leave the .ts.` No `.scss` exists outside `ui/` yet, so this changes nothing until Step 5.

- [ ] **Step 2: Snapshot (P2)**

```bash
python logs/v252/batch_check.py snapshot v11-before 'frontend/src/app/shell/**/*.ts'
```

Expected: `v11-before: 27 components compiled` (23 inline, 4 `styleUrl` `.css`).

- [ ] **Step 3: Switch the specs (P3, R1-R3)**

| Spec | Read (line) | CSS twin | Negatives (R2) |
|---|---|---|---|
| `alarm-chip.spec.ts` | `source` (64) | `sourceCss` = `componentCss('app/shell/alarm-chip.ts')` | 67 `/var\(--neg/` **both** |
| `breadcrumb.spec.ts` | `SOURCE` (12) | `SOURCE_CSS` | 161 `'--text-faint'` **both** |
| `phone-tab-bar.spec.ts` | `styles` helper (38), `source` (178) | `styles` becomes `() => componentCss('app/shell/phone-tab-bar.ts')` (its `rule` helper and 188, 201, 210 follow it); `sourceCss` for 178's style cases | 188 `/repeat\(5/`, 201, 210 (through `styles()`) |
| `profile-menu.spec.ts` | `source` (249) | `sourceCss` = `componentCss('app/shell/profile-menu.ts')` | — |
| `read-only-badge.spec.ts` | `source` (44) | `sourceCss` | — |
| `regime-banner.spec.ts` | `src` (90) | `srcCss` | (93's glyph check is template: it stays) |
| `section-tabs.spec.ts` | `SOURCE` (16) | `SOURCE_CSS` | 79 hex/rgb **both** |
| `shock-pill.spec.ts` | `src` (64) | `srcCss` | — |
| `tab-bar-editor.spec.ts` | `source` (235, 361) | `sourceCss` | 246 `/(?:^|[\s;{])width:\s*\d/m`, 259 `/border-radius:\s*\d+px/`; 254 `'--text-faint'` **both** |
| `toast-host.spec.ts` | `source` (40, 75) | `sourceCss` = `componentCss('app/shell/toast-host.ts')` | — |
| `command-palette.spec.ts` | `source` (294) | none: 297 checks imports, not styles | — |

`shell.spec.ts`: below `readSource` (128) add

```ts
/** v252: sb-shell's compiled stylesheet, read the same before and after shell.css becomes shell.component.scss. */
const SHELL_CSS = componentCss('app/shell/shell.ts');
```

(import from `'../ui/testing/component-css'`) and replace every `readSource('src/app/shell/shell.css')` and `read('src/app/shell/shell.css')` (185, 246, 332, 350, 395, 427, 442, 558, 580, 956, 1019, 1134, 1265, 1630, 1747, 1839) with `SHELL_CSS`, keeping any `.replace(/\/\*[\s\S]*?\*\//g, '')` chained after it. 573's `read('src/app/shell/scan-progress.css')` becomes `componentCss('app/shell/scan-progress.ts')`; 566's profile-menu `source` gains `profileCss` = `componentCss('app/shell/profile-menu.ts')` for its style cases. The negatives on the shell sheet (185 `/\.clock\b/`, 346, 358, 399, 560, 1020) follow `SHELL_CSS` with no further edit. The `readSource('src/app/shell/shell.ts')` / `read('src/app/shell/shell.ts')` reads (186, 268, 561-562, 847) check class code: they stay. `shell.css` is flat CSS, so R3 applies to its exact-text cases: Sass expands one-line rules and normalises numbers.

- [ ] **Step 4: Run on the unmoved tree (P4)**

```bash
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes ':(glob)frontend/src/app/shell/**/*.spec.ts')
```

Expected: PASS, 0 failed (`primitives.spec.ts` is among the gates, so Step 1 is covered).

- [ ] **Step 5: Move and compare (P5, P6)**

```bash
python scripts/dev/v252_move_styles.py 'frontend/src/app/shell/**/*.ts'
python logs/v252/batch_check.py snapshot v11-after 'frontend/src/app/shell/**/*.ts'
python logs/v252/batch_check.py compare v11-before v11-after
git status --short frontend/src/app/shell | grep -c "^R"
```

Expected: exit 0, 27 `wrote` lines, no `REFUSED`; `27 of 27 components compile identically`; the four `.css` files show as renames (`4`). `tape.component.scss` now uses `@include tape-narrow` and `@include xl`, and `shell.component.scss` its own mixins, so rule 1 holds for them too.

- [ ] **Step 6: The renames (P7a, R4)**

| Spec | Entry | Becomes |
|---|---|---|
| `all-sources.spec.ts` | `'app/shell/shell.css'` in the included list | `'app/shell/shell.component.scss'` |
| `headings.spec.ts` `HEADINGS` | `['app/shell/login/login.css', '.mark']` | `['app/shell/login/login.component.scss', '.mark']` |
| `hit-area.spec.ts` `GROWN` | both `'src/app/shell/shell.css'` entries | `'src/app/shell/shell.component.scss'` |
| `money-colour.spec.ts` | `NAV_FILES` `'app/shell/{breadcrumb,more-sheet,phone-tab-bar,section-tabs,tab-bar-editor}.ts'`; `SHELL_CSS = 'app/shell/shell.css'` | `'app/shell/<same>.component.scss'` each; `SHELL_CSS = 'app/shell/shell.component.scss'` |
| `money-colour.spec.ts` fixture (68) | `moneyOffenders('app/shell/breadcrumb.ts', 'styles: \`.sep { color: var(--neg); }\`')` | `moneyOffenders('app/shell/breadcrumb.component.scss', '.sep { color: var(--neg); }')`, still `['.sep']` |
| `motion-css.spec.ts` `fallbackSites` | `'app/shell/profile-menu.ts'`, `'app/shell/scan-progress.css'`, `'app/shell/shell.css'`, `'app/shell/tape/tape.css'` | `'app/shell/profile-menu.component.scss'`, `'app/shell/scan-progress.component.scss'`, `'app/shell/shell.component.scss'`, `'app/shell/tape/tape.component.scss'` |
| `motion-home.spec.ts` | `expect(names).toContain('app/shell/scan-progress.css')` | `'app/shell/scan-progress.component.scss'` |
| `radius.spec.ts` `PILLS` | `['app/shell/scan-progress.css', '.track']` | `['app/shell/scan-progress.component.scss', '.track']` |
| `breakpoint-guard.spec.ts` `EXEMPT` | `'shell/tape/tape.css'` | `'shell/tape/tape.component.scss'` (its queries are now `@include tape-narrow`/`xl`; the entry stays as the record of the v95 §6 exception) |

`primitives.spec.ts`'s `RAW_BUTTON_ALLOWLIST`/`RAW_CONTROL_ALLOWLIST` shell entries are template markup: they stay on the `.ts` files.

- [ ] **Step 7: Rerun, review the sites, build (P7, P8)**

```bash
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes ':(glob)frontend/src/app/shell/**/*.spec.ts')
python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py
python logs/v252/batch_check.py sites 'frontend/src/app/shell/**/*.ts'
git grep -n -E "(shell|tape|login|scan-progress)\.css" -- frontend/src
npm --prefix frontend run build > logs/v252/build-v11.txt 2>&1; echo "build exit $?"
grep -c "exceeded maximum budget" logs/v252/build-before.txt logs/v252/build-v11.txt
```

Expected: PASS, 0 failed (both runs); every `sites` line reads `componentCss`/`.component.scss` or template/class code; the `git grep` prints only prose comments (none in a spec assertion or a `styleUrl`; edit a comment that would now mislead, such as one naming the file a rule lives in, to the new name); `build exit 0`; the second count no higher than the first.

- [ ] **Step 8: Commit (P9)**

Two commits; the first is green on its own (Step 1 changes nothing before the move):

```bash
git add frontend/src/app/ui/testing/call-sites.ts
git commit -m "test(v252): callSites() also walks .component.scss, so the call-site style gates follow the move (V252-11)"
git add -u frontend/src
git add 'frontend/src/app/shell/*.component.scss'
git status --short frontend/src
git commit -m "refactor(v252): move batch 3 -- shell/ styles into .component.scss, the four .css styleUrl files renamed onto the mixins (V252-11)"
```

`git status --short frontend/src` prints nothing before the second commit.

### Task V252-12: Move batch 4: workspaces analytics, dashboard, calendar, guide, reports, watchlist

**Model:** sonnet — the same scripted procedure over six folders, plus three workspace walkers taught to read a component's sibling `.component.scss`; every edit is spelled out.

**Files:**
- Modify (by the script): every styled `.ts` under `frontend/src/app/workspaces/{analytics,dashboard,calendar,guide,reports,watchlist}/` — 37 files, one styled component each (analytics 14, dashboard 11, calendar 4, guide 2, reports 3, watchlist 3)
- Create (by the script): 37 `<base>.component.scss` beside them
- Modify (walkers, Step 1): `frontend/src/app/ui/spacing.spec.ts`, `frontend/src/app/ui/tokens.spec.ts`, `frontend/src/app/workspaces/workspace-consistency.spec.ts`
- Modify (component specs): `frontend/src/app/workspaces/analytics/{scope-bar,tabs/attribution,tabs/benchmark,tabs/edge,tabs/execution,tabs/override-fidelity-panel,tabs/overview,tabs/partials,tabs/pipeline,tabs/runner-endings,tabs/variance-band-panel}.spec.ts`, `frontend/src/app/workspaces/dashboard/{dashboard,positions-table,trade-drawer,panels/equity-candles,panels/portfolio-value,panels/recent-activity,panels/trading-performance}.spec.ts`, `frontend/src/app/workspaces/calendar/calendar.spec.ts`, `frontend/src/app/workspaces/guide/{guide,pipeline-diagram}.spec.ts`, `frontend/src/app/workspaces/watchlist/{ticker-detail,watchlist}.spec.ts`
- Modify (R4 renames): `frontend/src/app/ui/{breakpoint-guard,headings,contrast}.spec.ts`

**Interfaces:**
- Consumes: V252-5 `componentCss`, `ruleBody`, `styleRules` (a `.css` name parses compiled text as it is); V252-7 CLI; V252-9's checker; V252-4 Step 8b's `spacing.spec.ts` walker filter `/\.(ts|css|scss)$/`.
- Produces: the three workspace walkers pair each `.ts` with the `.component.scss` files whose names start with its base name, and each asserts a minimum count of styled files, so V252-13's move cannot empty them either. No new exported symbol.

Follow § Batch procedure with `<N>` = 12. Python `glob` has no brace expansion, so every command block below starts by defining the six globs and the six spec pathspecs as Bash arrays (Git Bash); paste the two lines with each block:

```bash
B4=('frontend/src/app/workspaces/analytics/**/*.ts' 'frontend/src/app/workspaces/dashboard/**/*.ts' 'frontend/src/app/workspaces/calendar/**/*.ts' 'frontend/src/app/workspaces/guide/**/*.ts' 'frontend/src/app/workspaces/reports/**/*.ts' 'frontend/src/app/workspaces/watchlist/**/*.ts')
S4=(':(glob)frontend/src/app/workspaces/analytics/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/dashboard/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/calendar/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/guide/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/reports/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/watchlist/**/*.spec.ts')
```

- [ ] **Step 1: Keep the three workspace walkers reading the styles**

Each pairs a component's template with its styles *in the same `.ts` text*, and each asserts on negatives (`toEqual([])`). Once the styles leave the `.ts`, all three would pass on nothing. Each now appends the `.component.scss` files written beside the `.ts` (none exist before this batch, so the step changes no result) and asserts a minimum count of styled files (80% of today's: spacing 70 → 56, tokens 19 → 15, workspace-consistency 35 → 28).

`frontend/src/app/ui/spacing.spec.ts`, below `panelClassesOf`:

```ts
/** v252: the .component.scss files beside a .ts (the move writes them), comments
 *  stripped, so the margin check pairs the template's panel classes with the
 *  styles wherever they live. `<base>.` keeps trades.columns.ts off trades.ts. */
function ownStyles(tsPath: string): string {
  const prefix = tsPath.replace(/\.ts$/, '.');
  return FILES.filter((f) => f.path.startsWith(prefix) && f.path.endsWith('.component.scss'))
    .map((f) => f.text.replace(/\/\*[\s\S]*?\*\//g, ''))
    .join('\n');
}
```

and the case `declares no outer margin on a panel-level selector` becomes:

```ts
  it('declares no outer margin on a panel-level selector', () => {
    const offenders: string[] = [];
    let styled = 0;
    for (const { path, text } of FILES.filter((f) => f.path.startsWith('app/workspaces/') && f.path.endsWith('.ts'))) {
      const panelClasses = panelClassesOf(text);
      const styles = `${stylesOf(text)}\n${ownStyles(path)}`;
      if (styles.trim()) styled += 1;
      for (const m of styles.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
```

keeping the loop body as it is, and adding `expect(styled).toBeGreaterThan(56);` right before `expect(offenders).toEqual([]);`. (`stylesOf` stays for the unmoved `.ts`; V252-14 retires `.ts` style readers.)

`frontend/src/app/ui/tokens.spec.ts`, inside `workspaceSources()`, the `out.push` becomes:

```ts
      const base = file.slice(0, -'.ts'.length);
      // v252: and the .component.scss files the move wrote beside it, so the
      // control-row check still reads the styles once they leave the .ts.
      const own = readdirSync(join(WORKSPACES, dir.name))
        .filter((f) => f.startsWith(`${base}.`) && f.endsWith('.component.scss'))
        .map((f) => readFileSync(join(WORKSPACES, dir.name, f), 'utf8'));
      out.push({
        name: `${dir.name}/${file}`,
        source: [readFileSync(join(WORKSPACES, dir.name, file), 'utf8'), ...own].join('\n'),
      });
```

and the describe `no workspace hand-rolls a control row` gains, before its `for`:

```ts
  it('reads the styles of the workspace files that carry controls', () => {
    const styled = workspaceSources().filter(({ source }) => CONTROLS.test(source) && /display:\s*flex/.test(source));
    expect(styled.length).toBeGreaterThan(15);
  });
```

`frontend/src/app/workspaces/workspace-consistency.spec.ts`, inside `workspaceSources()`, the `out.push` becomes:

```ts
      const base = file.slice(0, -'.ts'.length);
      // v252: and the .component.scss files beside it, so the style checks
      // below (metric grids, compact rows) still read the moved styles.
      const own = readdirSync(join(ROOT, dir.name))
        .filter((f) => f.startsWith(`${base}.`) && f.endsWith('.component.scss'))
        .map((f) => readFileSync(join(ROOT, dir.name, f), 'utf8'));
      out.push({ name: `${dir.name}/${file}`, path, source: [readFileSync(path, 'utf8'), ...own].join('\n') });
```

and `finds workspace sources at all` gains a second assertion:

```ts
    // v252: the styles are read too, wherever they live.
    expect(SOURCES.filter((s) => /display:\s*(grid|flex)/.test(s.source)).length).toBeGreaterThan(28);
```

Run them on the unmoved tree:

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/spacing.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts
```

Expected: PASS, 0 failed. A count failing here means today's count was misread: print it once and set the bound to 80% of it.

- [ ] **Step 2: Snapshot (P2)**

```bash
B4=('frontend/src/app/workspaces/analytics/**/*.ts' 'frontend/src/app/workspaces/dashboard/**/*.ts' 'frontend/src/app/workspaces/calendar/**/*.ts' 'frontend/src/app/workspaces/guide/**/*.ts' 'frontend/src/app/workspaces/reports/**/*.ts' 'frontend/src/app/workspaces/watchlist/**/*.ts')
python logs/v252/batch_check.py snapshot v12-before "${B4[@]}"
```

Expected: `v12-before: 37 components compiled`.

- [ ] **Step 3: Switch the specs (P3, R1-R3)**

Import path: `workspaces/<ws>/` specs use `'../../ui/testing/component-css'`, `analytics/tabs/` and `dashboard/panels/` specs `'../../../ui/testing/component-css'`. "BP" below is the v95 A7 case `uses only declared breakpoint values in width queries` (or dashboard's `no longer carries an undeclared breakpoint`): its `src` becomes the CSS twin, and its `widths.length > 0` guard keeps it honest (dashboard's lacks one: add `expect(widths.length).toBeGreaterThan(0);`). Every twin is `componentCss('app/workspaces/<path>.ts')` for the spec's own component.

**R3 on negatives.** A negative copied from a one-line or minified literal (`/\.panels \{ grid-template-columns: 1fr; \}/`, `/\.panels\{grid-template-columns:1fr\}/`) can never match expanded CSS, so switching its variable alone makes it vacuous. Rewrite each such pattern with `\s*` wherever Sass may put whitespace (`/\.panels\s*\{\s*grid-template-columns:\s*1fr;\s*\}/`) and prove it once in a scratch case that `compileScss('.panels { grid-template-columns: 1fr; }')` matches it, then delete the scratch case.

| Spec | Read (line) | CSS twin | Style cases switched | Negatives (R2) |
|---|---|---|---|---|
| `analytics/scope-bar.spec.ts` | `src` (93), `SOURCE` (123), `PHONE` (124) | `srcCss`, `SOURCE_CSS`; `PHONE` reads `SOURCE_CSS` | 95, 194, 195 (R3; `PHONE`'s `\n {4}\}` becomes `\n\s*\}` as in R3, plus `expect(PHONE).not.toBe('')`) | — (198-202 slice the template: stay) |
| `analytics/tabs/attribution.spec.ts` | `src` (37), BP `src` (180) | `srcCss` | 40, 44 exact text → `ruleBody` (R3) | 45 (R3 on negatives) |
| `analytics/tabs/benchmark.spec.ts` | `src` (397) | `srcCss` | 398 → `ruleBody(srcCss, '.more')` contains `min-height: 44px`; 399 minified (R3) | — |
| `analytics/tabs/edge.spec.ts`, `execution.spec.ts`, `pipeline.spec.ts` | BP `src` (146, 87, 37) | `srcCss` | BP | BP's `toEqual([])` |
| `analytics/tabs/override-fidelity-panel.spec.ts` | `src` (167, the styles describe) | `src` itself becomes `componentCss('app/workspaces/analytics/tabs/override-fidelity-panel.ts')` (nothing there reads the template) | BP; `q` (`?? ''`, minified `@media(max-width:1023px)`: R3 + `expect(q).not.toBe('')`); `rule` → `ruleBody(src, '.caption')` | 188 (`white-space:nowrap` → `white-space:\s*nowrap`), 192 |
| `analytics/tabs/overview.spec.ts` | BP `src` (293), `src` (382) | `srcCss` | BP | 383 `/\.kpis\s*\{/` |
| `analytics/tabs/partials.spec.ts` | BP `src` (153), `src` (162) | `srcCss` | BP; 167, 171, 177 minified (R3) | 172 (R3 on negatives); 176 is template: stays |
| `analytics/tabs/runner-endings.spec.ts` | `src` (190) | `srcCss` | 200, 201, 202, 207, 208 minified (R3) | — (206 template: stays) |
| `analytics/tabs/variance-band-panel.spec.ts` | `src` (140) | `srcCss` | 145 one-line `@media` (R3) | 152 `text-overflow`, 153 `white-space: nowrap` (→ `white-space:\s*nowrap`) |
| `dashboard/dashboard.spec.ts` | `src` (663), BP `src` (688), `src` (1343) | `srcCss` | BP | 664 `--cell-wrap`, 665 `--sep-wrap` **both**; 1344 `'sb-exposure-by-horizon'` **both** |
| `dashboard/positions-table.spec.ts` | `source` (203), `src` (278) | `srcCss` | 285 | 281 `'table-actions'` **both** (204 is template: stays) |
| `dashboard/trade-drawer.spec.ts` | `css` (266), `src` (295) | `css` itself becomes `componentCss('app/workspaces/dashboard/trade-drawer.ts')`; `srcCss` | 267, 268, 296, 299 | 271 `/@media/` |
| `dashboard/panels/equity-candles.spec.ts` | `source` (532), `SOURCE` (937) | `sourceCss`, `SOURCE_CSS` | 533 one-line (R3: `ruleBody(sourceCss, '.controls, .readout')` is `align-self: last baseline;`), 970 | 971 `/\.controls \{[^}]*align-items: center;/`, 972 `/\.controls sb-segmented/` (976 slices the template: stays) |
| `dashboard/panels/portfolio-value.spec.ts` | `SOURCE` (123) | `SOURCE_CSS` | 137 one-line (R3: `ruleBody(SOURCE_CSS, '.figure.muted')` is `color: var(--text-muted);`) | 138 `--text-faint` **both** |
| `dashboard/panels/recent-activity.spec.ts` | `SOURCE` (100) and its `rule` helper | `SOURCE_CSS`; `rule` reads `SOURCE_CSS` | every `rule(…)` case (145-156) | 156 `rule('.event-hit sb-direction-arrow')` `toBe('')` (kept: 151-154's positives prove `rule` reads CSS); 157 `/\.event \{[^}]*display: grid/` → `/\.event\s*\{[^}]*display:\s*grid/`; 219 `/class\.(win\|loss)/` **both** |
| `dashboard/panels/trading-performance.spec.ts` | `src` (430, 535) | `srcCss` | 463, 579, 589 | 443, 450, 585, 587 (437, 441, 455 are template: stay) |
| `calendar/calendar.spec.ts` | `SOURCE` (820, 866) | `SOURCE_CSS` in both describes | — | 849 `/^\s*\.metric\b/m`, 856 `/::ng-deep/`, 857 `/grid-auto-rows/`, 886, 887 (850, 860, 881, 882 are template: stay; the reads at 973 and 1078 check template and imports: stay) |
| `guide/guide.spec.ts` | `source` (304) | `sourceCss` | 307, 308 (R3: 308 → `ruleBody(sourceCss, 'sb-guide .md a')` is `position: relative;`); 314 `styleRules('app/workspaces/guide/guide.ts', source)` → `styleRules('guide.css', sourceCss)` | 333 `` /content: '[▸▾]'/ `` **both**; the `open` negative follows `rules` |
| `guide/pipeline-diagram.spec.ts` | `src` (83) | `srcCss` | — | 84 hex/rgb/hsl **both** |
| `watchlist/ticker-detail.spec.ts` | `src` (188) | `srcCss` | 189 | — |
| `watchlist/watchlist.spec.ts` | `src` (774) | `srcCss` | — | 777 `/:host \{[^}]*grid-template-columns/` → `/:host\s*\{[^}]*grid-template-columns/` (775, 776 template: stay; `SOURCE` 836 slices the toolbar: stays) |

`analytics/analytics.spec.ts` (170) and `reports/reports.spec.ts` (172) read the `.ts` for `<sb-page` and imports only: they stay. `ui/layout.spec.ts` 778-782, `ui/hit-area.spec.ts` 89-93, `ui/icon-glyphs.spec.ts` 48/58/130, `ui/primitives.spec.ts` 29, `ui/register.spec.ts`, `ui/async-coverage.spec.ts` and `trades/quote-line.spec.ts` name batch files for template or class code: they stay.

- [ ] **Step 4: Run on the unmoved tree (P4)**

```bash
S4=(':(glob)frontend/src/app/workspaces/analytics/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/dashboard/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/calendar/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/guide/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/reports/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/watchlist/**/*.spec.ts')
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes "${S4[@]}")
```

Expected: PASS, 0 failed (`spacing`, `tokens`, `contrast`, `headings`, `breakpoint-guard` and `workspace-consistency` are among the gates).

- [ ] **Step 5: Move and compare (P5, P6)**

```bash
B4=('frontend/src/app/workspaces/analytics/**/*.ts' 'frontend/src/app/workspaces/dashboard/**/*.ts' 'frontend/src/app/workspaces/calendar/**/*.ts' 'frontend/src/app/workspaces/guide/**/*.ts' 'frontend/src/app/workspaces/reports/**/*.ts' 'frontend/src/app/workspaces/watchlist/**/*.ts')
python scripts/dev/v252_move_styles.py "${B4[@]}"
python logs/v252/batch_check.py snapshot v12-after "${B4[@]}"
python logs/v252/batch_check.py compare v12-before v12-after
```

Expected: exit 0, 37 `wrote` lines, no `REFUSED`; `37 of 37 components compile identically`. `earnings-calendar.component.scss` now reads `@include earnings-narrow { … }` where the `.ts` had `@media (max-width: 720px)`.

- [ ] **Step 6: The renames (P7a, R4)**

| Spec | Entry | Becomes |
|---|---|---|
| `breakpoint-guard.spec.ts` `EXEMPT` | `'workspaces/watchlist/earnings-calendar.ts'` | `'workspaces/watchlist/earnings-calendar.component.scss'` (its query is now `@include earnings-narrow`; the entry stays as the record of the off-grid exception, Handoff 5) |
| `headings.spec.ts` `HEADINGS` | `['app/workspaces/dashboard/panels/portfolio-value.ts', '.figure']` | `['app/workspaces/dashboard/panels/portfolio-value.component.scss', '.figure']` |
| `contrast.spec.ts` `V186_FILES` | `'src/app/workspaces/dashboard/panels/portfolio-value.ts'` | `'src/app/workspaces/dashboard/panels/portfolio-value.component.scss'` |

- [ ] **Step 7: Rerun, review the sites, build (P7, P8)**

```bash
B4=('frontend/src/app/workspaces/analytics/**/*.ts' 'frontend/src/app/workspaces/dashboard/**/*.ts' 'frontend/src/app/workspaces/calendar/**/*.ts' 'frontend/src/app/workspaces/guide/**/*.ts' 'frontend/src/app/workspaces/reports/**/*.ts' 'frontend/src/app/workspaces/watchlist/**/*.ts')
S4=(':(glob)frontend/src/app/workspaces/analytics/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/dashboard/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/calendar/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/guide/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/reports/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/watchlist/**/*.spec.ts')
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes "${S4[@]}")
python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py
python logs/v252/batch_check.py sites "${B4[@]}"
git grep -n -E "(portfolio-value|earnings-calendar)\.ts'" -- frontend/src/app/ui
npm --prefix frontend run build > logs/v252/build-v12.txt 2>&1; echo "build exit $?"
grep -c "exceeded maximum budget" logs/v252/build-before.txt logs/v252/build-v12.txt
```

Expected: PASS, 0 failed (both runs); every `sites` line reads `componentCss`/`.component.scss` or template/class code; the `git grep` prints nothing; `build exit 0`; the second count no higher than the first. `calendar.component.scss` and `guide.component.scss` are among the five largest inline sheets (brief §1): P6's identical compile already proves their size did not move.

- [ ] **Step 8: Commit (P9)**

Two commits; the first is green on its own (Step 1 changes no result before the move):

```bash
git add frontend/src/app/ui/spacing.spec.ts frontend/src/app/ui/tokens.spec.ts frontend/src/app/workspaces/workspace-consistency.spec.ts
git commit -m "test(v252): workspace walkers read a component's .component.scss and pin a styled-file count, so they follow the move (V252-12)"
git add -u frontend/src
git add 'frontend/src/app/workspaces/*.component.scss'
git status --short frontend/src
git commit -m "refactor(v252): move batch 4 -- analytics, dashboard, calendar, guide, reports, watchlist styles into .component.scss (V252-12)"
```

`git status --short frontend/src` prints nothing before the second commit (`git add` with a quoted `*` pathspec matches nested folders too).

### Task V252-13: Move batch 5: workspaces system, trades, cancels, gallery, plans, research, risk, versions

**Model:** sonnet — the last scripted batch; the one two-component file follows V252-7's naming rule and every spec edit is listed.

**Files:**
- Modify (by the script): every styled `.ts` under `frontend/src/app/workspaces/{system,trades,cancels,gallery,plans,research,risk,versions}/` — 33 files, 34 styled components (system 10 files / 11 components, trades 17 incl. `trades/why/` 7, `cancels/cancels-summary.ts`, `gallery/gallery.ts`, `plans/plan-detail.ts`, `research/research.ts`, `risk/risk.ts`, `versions/versions.ts`)
- Create (by the script): 34 `.component.scss`; `system/users-tab.ts` styles two components, so it gets `users-tab.user-form-dialog.component.scss` and `users-tab.users-tab.component.scss`; `gallery/gallery.ts` styles one of its two declarations and gets `gallery.component.scss`
- Modify (component specs): `frontend/src/app/workspaces/system/{settings-tab,voice-settings}.spec.ts`, `frontend/src/app/workspaces/trades/{scores-card,trade-detail,trades}.spec.ts`, `frontend/src/app/workspaces/trades/why/regime-chip.spec.ts`, `frontend/src/app/workspaces/gallery/gallery.spec.ts`, `frontend/src/app/workspaces/plans/plan-detail.spec.ts`, `frontend/src/app/workspaces/risk/risk.spec.ts`, `frontend/src/app/workspaces/versions/versions.spec.ts`, `frontend/src/app/ui/vertical-centre.spec.ts`
- Modify (R4 renames): `frontend/src/app/ui/{headings,hit-area,primitives}.spec.ts`

**Interfaces:**
- Consumes: V252-5 `componentCss`, `ruleBody`; V252-7 CLI and naming rule; V252-9's checker; V252-11's `callSites()` `.scss` walk (the promoted-composite allow-list entry renames onto it); V252-12's three workspace walkers (they already read sibling `.component.scss`, so they need no edit here).
- Produces: no component `.ts` under `frontend/src/app` carries a `styles:` literal any more (V252-14 asserts it as rule 4). No new symbol.

Follow § Batch procedure with `<N>` = 13. As in V252-12, every command block starts with the two Bash arrays:

```bash
B5=('frontend/src/app/workspaces/system/**/*.ts' 'frontend/src/app/workspaces/trades/**/*.ts' 'frontend/src/app/workspaces/cancels/**/*.ts' 'frontend/src/app/workspaces/gallery/**/*.ts' 'frontend/src/app/workspaces/plans/**/*.ts' 'frontend/src/app/workspaces/research/**/*.ts' 'frontend/src/app/workspaces/risk/**/*.ts' 'frontend/src/app/workspaces/versions/**/*.ts')
S5=(':(glob)frontend/src/app/workspaces/system/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/trades/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/cancels/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/gallery/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/plans/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/research/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/risk/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/versions/**/*.spec.ts')
```

- [ ] **Step 1: Snapshot (P2)**

```bash
B5=('frontend/src/app/workspaces/system/**/*.ts' 'frontend/src/app/workspaces/trades/**/*.ts' 'frontend/src/app/workspaces/cancels/**/*.ts' 'frontend/src/app/workspaces/gallery/**/*.ts' 'frontend/src/app/workspaces/plans/**/*.ts' 'frontend/src/app/workspaces/research/**/*.ts' 'frontend/src/app/workspaces/risk/**/*.ts' 'frontend/src/app/workspaces/versions/**/*.ts')
python logs/v252/batch_check.py snapshot v13-before "${B5[@]}"
```

Expected: `v13-before: 34 components compiled`.

- [ ] **Step 2: Switch the specs (P3, R1-R3)**

Import path: `workspaces/<ws>/` specs use `'../../ui/testing/component-css'`, `trades/why/` specs `'../../../ui/testing/component-css'`, `ui/vertical-centre.spec.ts` `'./testing/component-css'`. Every twin is `componentCss('app/workspaces/<path>.ts')` for the component the read names. **R3 on negatives** (V252-12 Step 3) applies: a negative whose pattern spells one-line spacing (`/\.density \{/`) is rewritten with `\s*` (`/\.density\s*\{/`) so it would still match expanded CSS.

| Spec | Read (line) | CSS twin | Style cases switched | Negatives (R2) |
|---|---|---|---|---|
| `system/settings-tab.spec.ts` | `src` (81), `src` (142) | `srcCss` in both describes | 98; 176; 177 one-line (R3: `ruleBody(srcCss, '.rail-strip.fade-start::before, .rail-strip.fade-end::after')` is `opacity: 1;`); 182 | — (94 template, 181 host listener, `source` 217 template: stay) |
| `system/voice-settings.spec.ts` | `source` (196, 239, 345, 351) | `sourceCss` in each | 199, 240, 346, 347, 352, 353, 354 | 203 `/text-overflow\|white-space: nowrap/` → `/text-overflow\|white-space:\s*nowrap/` (204 `\stitle=` is template: stays) |
| `trades/scores-card.spec.ts` | `source` (11) | `source` itself becomes `componentCss('app/workspaces/trades/scores-card.ts')` (the case reads only styles) | 12, 13 | — |
| `trades/trades.spec.ts` | `SOURCE` (272), `source` (747, `leg-name.ts`), `src` (897) | `SOURCE_CSS`; 747's `source` becomes `componentCss('app/workspaces/trades/leg-name.ts')`; `srcCss` | 313 one-line (R3: `ruleBody(SOURCE_CSS, '.range-field')` is `grid-column: 1 / -1;`); 356; 748 | 331 `/\.density\s*\{/`; 899 `/:host\s*\{[^}]*grid-template-columns/` (322, 898 template: stay) |
| `trades/why/regime-chip.spec.ts` | `src` (78) | `src` itself becomes the CSS (the case reads only styles) | 79 one-line `@media` (R3: `/@media \(max-width: 639px\)\s*\{\s*:host\s*\{\s*flex-basis: 100%;/`) | 81 `/text-overflow\|max-width: \d+\w*;/` |
| `gallery/gallery.spec.ts` | `GALLERY` (34) | `GALLERY_CSS` | 179, 227 | — (every other `GALLERY` case checks markup or TS text: stays) |
| `plans/plan-detail.spec.ts` | `src` (356) and its `rule` helper, `src` (441) | 356's `src` becomes the CSS (that describe reads only rules); `srcCss` for 442 | every `rule(…)` case of the describe; 442 | — |
| `risk/risk.spec.ts` | `src` (283), `src` (492), `src` (1154) | `srcCss` for 283's describe; 492's `src` becomes `` `${src}\n${srcCss}` `` | — | 306 `/\.metric-grid\s*\{/`; 497 `minmax\(\s*(\d+)px` floor check **both** (an inline `style=` could carry one); 307 and 1157-1165 are template: stay |
| `versions/versions.spec.ts` | `src` (228), `src` (280), `src` (308) | `srcCss` for 228's case; 280's and 308's `src` become the CSS (both describes read only styles) | 287, 288-294 (its `consumers.length > 0` guard stays), 298, 311 | 230 `/\.headline\s*\{[^}]*display:\s*flex/`; 303 `strip` (`?? ''`: add `expect(strip).not.toBe('')`); 229 is template: stays |
| `ui/vertical-centre.spec.ts` | `source` (41) | `source` becomes `componentCss('app/workspaces/gallery/gallery.ts')` | 42 → `ruleBody(source, '.numerics-demo th.num, .numerics-demo td.num')` (compiled CSS puts a selector list on two lines, which the file's `rule()` regex cannot read; `ruleBody` flattens it); 43-45 keep `rule(source, '.numerics-demo sb-magnitude')` | — |

`trades/trade-detail.spec.ts`, describe `TradeDetail — responsive card layout (v166 TD11)` (1049): keep `source` (1082 slices its template) and replace the literal split on the next line with

```ts
  /** v252: the compiled stylesheet, read the same before and after the move. */
  const styles = componentCss('app/workspaces/trades/trade-detail.ts');
```

Every `styles` case (1054-1083, incl. the negatives 1064 `/@media|@container[^{]*[<>]/` and 1083) then reads CSS unchanged: their patterns already allow `\s*`. The `it.each` over the four cards (1086-1094) becomes:

```ts
    'lets %s use two definition columns only when its cell has room', name => {
      const card = componentCss(`app/workspaces/trades/${name}.ts`);
      expect(card).toMatch(/@container \(min-width: 640px\)\s*\{\s*dl\s*\{[^}]*grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\)[^}]*column-gap:\s*var\(--space-20\)/);
      // Keep the wide-cell override last: a later base gap shorthand would
      // reset its column-gap even though the container query still matches.
      expect(card).toMatch(/@container \(min-width: 640px\)\s*\{\s*dl\s*\{[^}]+\}\s*\}\s*$/);
    },
```

In describe `TradeDetail — one numeric face, one baseline` (1097): add `const css = (path: string) => componentCss(\`app/${path}\`);` beside `read`. The two `CARDS` loops (1112, 1117) check template markup: they stay on `read`. The `dl > div` loop (1121-1129) reads `css(path)`; 1133's `title` becomes `css('workspaces/trades/trade-detail.ts').match(/\.trade-title \{[^}]*\}/)![0]` (1134, 1135 negatives follow it); 1142's `src` becomes `css('workspaces/trades/trade-detail.ts')`. The `indicator` read (1136) was switched by V252-10. 1261's `src` gains `srcCss` for 1262.

`system/scan-tab.spec.ts` (17, 27), `system/system.spec.ts` (250), `trades/quote-line.spec.ts` and `ui/button.spec.ts` (204-215) read these `.ts` files for template or class text; `ui/hit-area.spec.ts` `PADDED` (91, 94-96, 107), `ui/primitives.spec.ts` `RAW_CONTROL_ALLOWLIST` (70, 80), `ui/layout.spec.ts` 783 and `ui/icon-glyphs.spec.ts` 130 name them for markup or as walk witnesses: all stay.

- [ ] **Step 3: Run on the unmoved tree (P4)**

```bash
S5=(':(glob)frontend/src/app/workspaces/system/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/trades/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/cancels/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/gallery/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/plans/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/research/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/risk/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/versions/**/*.spec.ts')
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes "${S5[@]}")
```

Expected: PASS, 0 failed (`vertical-centre`, `headings`, `hit-area`, `primitives`, `button`, `spacing`, `tokens` and `workspace-consistency` are among the gates).

- [ ] **Step 4: Move and compare (P5, P6)**

```bash
B5=('frontend/src/app/workspaces/system/**/*.ts' 'frontend/src/app/workspaces/trades/**/*.ts' 'frontend/src/app/workspaces/cancels/**/*.ts' 'frontend/src/app/workspaces/gallery/**/*.ts' 'frontend/src/app/workspaces/plans/**/*.ts' 'frontend/src/app/workspaces/research/**/*.ts' 'frontend/src/app/workspaces/risk/**/*.ts' 'frontend/src/app/workspaces/versions/**/*.ts')
python scripts/dev/v252_move_styles.py "${B5[@]}"
python logs/v252/batch_check.py snapshot v13-after "${B5[@]}"
python logs/v252/batch_check.py compare v13-before v13-after
ls frontend/src/app/workspaces/system/users-tab.*.component.scss frontend/src/app/workspaces/gallery/*.component.scss
```

Expected: exit 0, 34 `wrote` lines, no `REFUSED`; `34 of 34 components compile identically`; `ls` lists `users-tab.user-form-dialog.component.scss`, `users-tab.users-tab.component.scss` and `gallery.component.scss`. `settings-tab.ts` and `versions.ts` are among the five largest inline sheets (brief §1); the identical compile proves their size did not move.

- [ ] **Step 5: The renames (P7a, R4)**

| Spec | Entry | Becomes |
|---|---|---|
| `headings.spec.ts` `HEADINGS` | `['app/workspaces/gallery/gallery.ts', 'h1']`, `['app/workspaces/plans/plan-detail.ts', '.plan-title']`, `['app/workspaces/trades/outcome-strip.ts', '.tile-value']`, `['app/workspaces/trades/trade-detail.ts', '.trade-title']` | the same with `.component.scss` for `.ts` (`'app/workspaces/gallery/gallery.component.scss'`, …) |
| `hit-area.spec.ts` `GROWN` | `['src/app/workspaces/system/settings-tab.ts', '.import-file input', 'min-height: var(--control-h)']` | `['src/app/workspaces/system/settings-tab.component.scss', '.import-file input', 'min-height: var(--control-h)']` |
| `primitives.spec.ts` `PROMOTED_ALLOWLIST` | `['workspaces/trades/trade-detail.ts', ['head']]` | `['workspaces/trades/trade-detail.component.scss', ['head']]` (the `.head` rule now lives there, and `callSites()` names it so since V252-11) |

- [ ] **Step 6: Rerun, review the sites, build (P7, P8)**

```bash
B5=('frontend/src/app/workspaces/system/**/*.ts' 'frontend/src/app/workspaces/trades/**/*.ts' 'frontend/src/app/workspaces/cancels/**/*.ts' 'frontend/src/app/workspaces/gallery/**/*.ts' 'frontend/src/app/workspaces/plans/**/*.ts' 'frontend/src/app/workspaces/research/**/*.ts' 'frontend/src/app/workspaces/risk/**/*.ts' 'frontend/src/app/workspaces/versions/**/*.ts')
S5=(':(glob)frontend/src/app/workspaces/system/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/trades/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/cancels/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/gallery/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/plans/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/research/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/risk/**/*.spec.ts' ':(glob)frontend/src/app/workspaces/versions/**/*.spec.ts')
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes "${S5[@]}")
python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py
python logs/v252/batch_check.py sites "${B5[@]}"
git grep -n -E "(gallery/gallery|plan-detail|outcome-strip|trade-detail|settings-tab)\.ts'" -- frontend/src/app/ui/headings.spec.ts frontend/src/app/ui/hit-area.spec.ts frontend/src/app/ui/primitives.spec.ts
git grep -l -E "styles:[[:space:]]*[[\`]" -- 'frontend/src/app/*.ts' ':!*.spec.ts'
npm --prefix frontend run build > logs/v252/build-v13.txt 2>&1; echo "build exit $?"
grep -c "exceeded maximum budget" logs/v252/build-before.txt logs/v252/build-v13.txt
```

Expected: PASS, 0 failed (both runs); every `sites` line reads `componentCss`/`.component.scss` or template/class code; the first `git grep` prints only `hit-area.spec.ts`'s two `PADDED` `settings-tab.ts` markup lines (95, 96) and `primitives.spec.ts`'s `RAW_CONTROL_ALLOWLIST` `settings-tab.ts` line (template entries); the second prints nothing outside `ui/testing/` (a helper there that names the pattern in code is not a component) — no component in `frontend/src/app` keeps a `styles:` literal (a hit is a component no batch glob covered: stop with `BLOCKED: <file> has no batch` rather than moving it here); `build exit 0`; the second count no higher than the first.

- [ ] **Step 7: Commit (P9)**

```bash
git add -u frontend/src
git add 'frontend/src/app/workspaces/*.component.scss'
git status --short frontend/src
git commit -m "refactor(v252): move batch 5 -- system, trades, cancels, gallery, plans, research, risk, versions styles into .component.scss (V252-13)"
```

`git status --short frontend/src` prints nothing before the commit. With this batch every component's styles live in a `.component.scss`; V252-14 turns that into rule 4 and retires the `.ts` style readers.

