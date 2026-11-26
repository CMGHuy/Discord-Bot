# v252 Part 4 — closing Part 1: rule 4, clean-up, size check, the no-pixel proof and the ui patch (V252-14..V252-15)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md](../specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md)
**Index:** [2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md](2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

After V252-13 every component's styles live in a `.component.scss`, but
the gates still carry the transitional readers that let each batch stay
green: `styleRules` still parses `.ts` `styles:` literals, `componentCss`
still compiles an inline literal, `withChartTokens` still resolves TS
constants nobody interpolates any more, and a few specs still slice a `.ts`
for its styles. V252-14 lands rule 4 over the whole tree, removes those
readers so a style can only be read from SCSS, deletes the one-shot
scripts, and records every component's compiled size against the unchanged
8 kB budget. V252-15 then proves on the final tree that not one pixel moved
and ships Part 1 as its own ui patch release (index Handoff 17, 19).

Contracts used, from earlier parts: `componentCss`, `componentCssOf`,
`globalCss`, `ruleBody` (`ui/testing/component-css.ts`, V252-5);
`compileOwnScss`, `styleRules` (`ui/testing/style-rules.ts`, V252-5);
`compileScss`, `compileScssFile` (`ui/testing/compile-scss.ts`, V252-3);
`inlineStyles` (`ui/testing/scss-rules.ts`, V252-6); `MIN_STYLE_SOURCES`,
`allSources` (`ui/testing/all-sources.ts`, V252-5); the batch checker
`logs/v252/batch_check.py` and its snapshots `logs/v252/compiled/v9-before`
… `v13-before` (V252-9..V252-13); `logs/v252/build-before.txt` (V252-1);
`scripts/dev/ui_screenshot_diff.py` with the `before` shots and the HAR set
(V252-2); the R1-R3 recipes in Part 3 § Batch procedure.

# Phase F — close the move and prove it

### Task V252-14: Close the move: rule 4, drop the `.ts` style readers, delete the one-shot scripts, build-size check

**Model:** sonnet — helper files and specs are given in full, the size check is scripted; the only judgement is the short list of leftover `.ts` style readers in Step 5.

**Files:**
- Modify: `frontend/src/app/ui/all-sources.spec.ts` (no `.css` left), `frontend/src/app/ui/scss-rules.spec.ts` (V252-6; rule 4 over the tree, `styleUrl` naming)
- Modify: `frontend/src/app/ui/testing/style-rules.ts`, `frontend/src/app/ui/testing/style-rules.spec.ts` (the `.ts` branch, `stylesLiterals` and `withChartTokens` go)
- Modify: `frontend/src/app/ui/testing/component-css.ts`, `frontend/src/app/ui/testing/component-css.spec.ts` (the inline branch goes; an inline `styles:` is refused)
- Modify (beyond the ledger row, because `withChartTokens` is deleted): `frontend/src/app/ui/money-colour.spec.ts`, `frontend/src/app/ui/type-gates.spec.ts`
- Modify (leftover `.ts` style readers, Step 5; Handoff 23 lets this task drop `stylesOf`): `frontend/src/app/ui/spacing.spec.ts`, `frontend/src/app/ui/guide-link.spec.ts`, and whichever of `ui/toolbar.spec.ts`, `ui/page.spec.ts`, `ui/layout.spec.ts`, `ui/async.spec.ts`, `workspaces/trades/trade-detail.spec.ts` Step 1 still lists
- Delete: `scripts/dev/v252_move_styles.py`, `tests/dev/test_v252_move_styles.py`, `scripts/dev/v252_style_inventory.py`, `tests/dev/test_v252_style_inventory.py`
- Modify: `docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md` (`### Build size (V252-14)` under `## Results (Part 1)`)
- Artefacts (git-ignored): `logs/v252/size_check.py` (one-off), `logs/v252/compiled/final/`, `logs/v252/build-after.txt`, `logs/v252/sizes.md`

**Interfaces:**
- Consumes: see this part's header; `inlineStyles(name: string, ts: string): string[]` (V252-6).
- Produces: `styleRules(name, source)` reads a `.scss` (compiled) or `.css` name and returns `[]` for anything else, `.ts` included; `componentCssOf(...)` throws `/rule 4/` on a component with inline `styles:`; `withChartTokens` and `stylesLiterals` no longer exist. `StyleRule`, `compileOwnScss`, `componentCss`, `componentCssOf`, `globalCss`, `ruleBody` keep their signatures. `logs/v252/build-after.txt`.

- [ ] **Step 1: Preconditions, and list the leftover `.ts` style readers**

```bash
git status --short
git grep -n -E 'styles: ?`|styles:\\s|indexOf\(.styles|split\(.styles|stylesOf|withChartTokens|stylesLiterals' -- 'frontend/src/*.spec.ts' ':!frontend/src/app/ui/scss-rules.spec.ts' ':!frontend/src/app/ui/testing/*.spec.ts'
```

Expected: a clean status; grep hits only among the readers Step 5 lists (some may be gone already). Any other hit is a style read the batches missed: switch it with R1 (`componentCss`), never delete its case.

- [ ] **Step 2: Measure the compiled style sizes, before the scripts the checker imports are deleted**

```bash
python logs/v252/batch_check.py snapshot final 'frontend/src/app/**/*.ts'
npm --prefix frontend run build > logs/v252/build-after.txt 2>&1; echo "build exit $?"
```

Save as `logs/v252/size_check.py` (one-off, never committed):

```python
"""v252 V252-14: compiled style size per component, before (batch snapshots) vs after. One-off.

Writes logs/v252/sizes.md; exit 1 on growth, loss or a new/heavier budget warning, 2 if unparsed.
"""
import re
import sys
from pathlib import Path

LOGS = Path(__file__).resolve().parent
COMPILED = LOGS / "compiled"
BUDGET = re.compile(r"(\S+\.(?:ts|css|scss))\s+exceeded maximum budget.*?total of ([\d.]+) kB")
BASE = re.compile(r"(?:\.[\w-]+)?\.component\.scss$|\.(?:ts|css)$")
SLACK_KB = 0.05


def sizes(dirs: list[Path]) -> dict[str, int]:
    return {p.name: p.stat().st_size for d in dirs for p in d.glob("*.css")}


def warned(log: Path) -> dict[str, float]:
    out: dict[str, float] = {}
    for m in BUDGET.finditer(log.read_text(encoding="utf-8", errors="replace")):
        key = BASE.sub("", m.group(1).replace("\\", "/").removeprefix("src/"))
        out[key] = max(out.get(key, 0.0), float(m.group(2)))
    return out


def main() -> int:
    before, after = sizes(sorted(COMPILED.glob("v*-before"))), sizes([COMPILED / "final"])
    wb, wa = warned(LOGS / "build-before.txt"), warned(LOGS / "build-after.txt")
    if not wb and "maximum budget" in (LOGS / "build-before.txt").read_text(encoding="utf-8", errors="replace"):
        print("budget lines present but unparsed: fit BUDGET to the build's wording")
        return 2
    grew = sorted(k for k in before.keys() & after.keys() if after[k] > before[k])
    lost = sorted(before.keys() - after.keys())
    new_warn = sorted(wa.keys() - wb.keys())
    worse = sorted(k for k in wa.keys() & wb.keys() if wa[k] > wb[k] + SLACK_KB)
    top = sorted(after.items(), key=lambda kv: -kv[1])[:5]
    lines = [f"# v252 style sizes: {len(after)} components after, {len(before)} snapshotted before", "",
             f"- grew: {grew}", f"- lost: {lost}", f"- only after (moved by hand in V252-8): {len(after.keys() - before.keys())}",
             f"- warned over 5 kB before / after: {len(wb)} / {len(wa)}; new: {new_warn}; worse: {worse}", "",
             "| Largest after (expanded CSS) | Bytes |", "|---|---|", *[f"| {k} | {v} |" for k, v in top], "",
             "| Warned component | Before kB | After kB |", "|---|---|---|",
             *[f"| {k} | {wb.get(k, '-')} | {wa.get(k, '-')} |" for k in sorted(wb.keys() | wa.keys())]]
    (LOGS / "sizes.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 1 if grew or lost or new_warn or worse or not after else 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `python logs/v252/size_check.py`
Expected: `build exit 0` (nothing crossed the 8 kB error budget, never raised); exit 0 with every list empty and about 170 components after. Exit 1: stop with `BLOCKED: <component> grew from <a> to <b> bytes`; never regroup `@include` blocks here (that reorders declarations, D4).

- [ ] **Step 3: Write the failing specs**

Count the `styleUrl` components for rule 4's minimum: `git grep -h "styleUrl:" -- 'frontend/src/app/*.ts' ':!*.spec.ts' | wc -l` (expected about 170). `MIN_STYLE_URLS` below is `Math.floor(0.8 × count)`; with 170 it is 136.

`frontend/src/app/ui/scss-rules.spec.ts`: add `import { existsSync } from 'node:fs';` and `import { join, posix } from 'node:path';` above the `vitest` import, add `allSources` to the `./testing/all-sources` import, and append:

```ts
/** 80% of the 170 styleUrl components counted when rule 4 landed (V252-14). */
const MIN_STYLE_URLS = 136;

describe('v252 §1.5 rule 4 over the tree: every component styles itself through a .component.scss', () => {
  const SOURCES = allSources().filter(({ name }) => name.endsWith('.ts'));
  const URLS = SOURCES.flatMap(({ name, source }) =>
    [...source.matchAll(/styleUrl:\s*'([^']+)'/g)].map(([, url]) => ({ name, url })));

  it('no .ts under src/ declares inline styles:', () => {
    expect(SOURCES.flatMap(({ name, source }) => inlineStyles(name, source))).toEqual([]);
  });

  it(`every styleUrl names an existing <base>[.<selector>].component.scss beside its .ts (at least ${MIN_STYLE_URLS})`, () => {
    expect(URLS.length).toBeGreaterThanOrEqual(MIN_STYLE_URLS);
    const wrong = URLS.filter(({ name, url }) => {
      const base = posix.basename(name, '.ts');
      const named = url.startsWith(`./${base}.`) && /^\.\/[\w.-]+\.component\.scss$/.test(url);
      return !named || !existsSync(join(process.cwd(), 'src', posix.dirname(name), url));
    });
    expect(wrong).toEqual([]);
  });
});
```

`frontend/src/app/ui/all-sources.spec.ts`: the case `keeps only .ts, .css, .scss and .html` becomes:

```ts
  it('keeps only .ts, .scss and .html: no .css stylesheet is left under src/ (v252 §1.2, §1.4)', () => {
    expect(names.filter((name) => !/\.(ts|scss|html)$/.test(name))).toEqual([]);
  });
```

`frontend/src/app/ui/testing/style-rules.spec.ts`: delete the cases `reads a .ts file's styles: literal and never its code or template`, `reads every literal of a styles: array`, `neutralises an interpolation so its braces do not split a rule`, `reads past an escaped backtick that a comment quotes inside the literal` and `resolves chart token names and numeric values before parsing`, and the `CHART_CHROME` and `withChartTokens` imports. The real-component cases V252-9 renamed to `button.component.scss`, the `.css`, `.html`, comment and selector-list cases, and V252-5's three `.scss` cases stay. The case `returns nothing for a .ts file without styles:` becomes:

```ts
  it('reads nothing from a .ts file, even one still declaring styles: (rule 4 fails that file)', () => {
    expect(styleRules('app/ui/x.ts', '@Component({ selector: "sb-x", styles: `.a { x: 1; }` })')).toEqual([]);
  });
```

`frontend/src/app/ui/testing/component-css.spec.ts`: delete `compiles an inline styles: literal`, `joins a styles: array and undoes template escapes` and `refuses a literal that interpolates TS`; the `ruleBody and globalCss` describe and `reads real components wherever their styles live` stay. Replace `reads a styleUrl relative to the .ts file` and `needs the selector when a file styles two components` with:

```ts
  it('reads a styleUrl relative to the .ts file', () => {
    const ts = "@Component({ selector: 'sb-x', styleUrl: './button.component.scss' })";
    expect(ruleBody(componentCssOf('app/ui/x.ts', ts), ':host')).toContain('border-radius: var(--control-radius);');
  });

  it('needs the selector when a file styles two components', () => {
    const ts = "@Component({ selector: 'sb-a', styleUrl: '../../styles/_mixins.scss' }) class A {}
"
      + "@Component({ selector: 'sb-b', styleUrl: './button.component.scss' }) class B {}";
    expect(() => componentCssOf('app/ui/x.ts', ts)).toThrow(/pass the selector/);
    expect(componentCssOf('app/ui/x.ts', ts, 'sb-a').trim()).toBe('');
    expect(ruleBody(componentCssOf('app/ui/x.ts', ts, 'sb-b'), ':host')).not.toBe('');
  });

  it('refuses a component that still declares inline styles: (rule 4)', () => {
    const ts = "@Component({ selector: 'sb-x', styles: `.a { color: red; }` })";
    expect(() => componentCssOf('app/ui/x.ts', ts)).toThrow(/rule 4/);
  });
```

- [ ] **Step 4: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/scss-rules.spec.ts --include src/app/ui/all-sources.spec.ts --include src/app/ui/testing/style-rules.spec.ts --include src/app/ui/testing/component-css.spec.ts`
Expected: FAIL in exactly two cases, `reads nothing from a .ts file…` (the `.ts` branch still parses the literal) and `refuses a component that still declares inline styles:` (the inline branch still compiles it). Rule 4 and the `.css` case PASS already (they pin V252-9..13's work); a failure names a missed component: move it with Part 3 P2, P5, P6 and report it.

- [ ] **Step 5: Drop the transitional readers**

`frontend/src/app/ui/testing/style-rules.ts`: delete `stylesLiterals`, `literalAt`, `closingBacktick`, `INTERPOLATION_RE`, `CHART_TOKEN_RE`, `CHART_TOKENS`, `withChartTokens` and the `CHART_CHROME` / `SVG_CHART_TOKENS` imports (`compileScss`, `stripComments`, `RULE_RE`, `GLOBAL_USE_RE`, `compileOwnScss`, `compiledOrNamed`, `rulesIn`, `lastSelector` stay). `styleRules` and the list in its doc comment become:

```ts
/**
 * Every CSS rule in one stylesheet, in order:
 * - a `.scss` file: compiled with Sass first (v252 D7), then read whole;
 * - a `.css` text (compiled output, a fixture): read whole;
 * - anything else (`.ts`, `.html`): nothing. Since v252 no component keeps
 *   inline `styles:` (rule 4, scss-rules.spec.ts), so a `.ts` holds none.
 *
 * Comments are stripped. The selector is the rule's last line, so a stray
 * line above it never leaks in; a selector list broken over lines with
 * trailing commas is joined back. `name` is the file name as allSources()
 * gives it ('app/ui/button.component.scss').
 */
export function styleRules(name: string, source: string): StyleRule[] {
  const texts = name.endsWith('.scss') ? [compiledOrNamed(name, source)] : name.endsWith('.css') ? [source] : [];
  return texts.flatMap((text) => rulesIn(stripComments(text)));
}
```

`frontend/src/app/ui/testing/component-css.ts`: keep the file's doc comment, `SRC`, `SELECTOR_RE`, `STYLE_URL_RE`, `components()`, `componentCss()`, `globalCss()`, `plain`, `bare` and `ruleBody()` as they are; delete `TEMPLATE_ESCAPE_RE`; the imports become

```ts
import { compileScssFile } from './compile-scss';
import { inlineStyles } from './scss-rules';
import { compileOwnScss, styleRules } from './style-rules';
```

and `styled` plus `componentCssOf` become:

```ts
const inline = (region: string) => inlineStyles('region.ts', region).length > 0;
const styled = (region: string) => STYLE_URL_RE.test(region) || inline(region);

export function componentCssOf(tsSrcRelPath: string, source: string, selector?: string): string {
  const found = components(source)
    .filter(styled)
    .filter((region) => selector === undefined || SELECTOR_RE.exec(region)?.[1] === selector);
  if (found.length !== 1) {
    throw new Error(`${tsSrcRelPath}: ${found.length} styled components${selector ? ` named ${selector}` : ''}; pass the selector`);
  }
  const url = STYLE_URL_RE.exec(found[0])?.[1];
  if (!url || inline(found[0])) {
    throw new Error(`${tsSrcRelPath}: declares inline styles:, which rule 4 forbids; move them to a .component.scss`);
  }
  return compileScssFile(posix.join(posix.dirname(tsSrcRelPath), url));
}
```

Change its doc comment's second sentence to: "Since V252-14 it reads only the component's `styleUrl` and refuses an inline `styles:` (rule 4)."

`money-colour.spec.ts` and `type-gates.spec.ts`: drop `withChartTokens` from the `./testing/style-rules` import and call `styleRules(name, source)` where they called `styleRules(name, withChartTokens(source))`; `type-gates.spec.ts`'s header comment `(allSources(): .ts styles: literals and .css files; …` becomes `(allSources(): every .component.scss and styles.scss, compiled; …`.

The leftover readers from Step 1 (each already switched by its batch is simply absent from the grep):

- `spacing.spec.ts`: the loop line becomes `const styles = ownStyles(path);`; delete the `stylesOf` function.
- `guide-link.spec.ts`: `const styles = componentCss('app/ui/guide-link.ts');` with `import { componentCss } from './testing/component-css';`, and the describe's first case gains `expect(styles).not.toBe('');` (its negatives passed on `slice(-1)` after the move). Delete `source` and the `node:fs`/`node:path` imports if nothing else reads them.
- `page.spec.ts:208`: `const styles = componentCss('app/ui/page.ts');` (import as above), plus `expect(styles).not.toBe('');`.
- `toolbar.spec.ts:194`, if it still matches `styles:` literals (`form-controls.ts` styles several components, so `componentCss` without a selector would throw):

```ts
const stylesOf = (file: string) =>
  readdirSync(join(process.cwd(), 'src/app/ui'))
    .filter((f) => f.startsWith(file.replace(/\.ts$/, '.')) && f.endsWith('.component.scss'))
    .map((f) => compileScssFile(`app/ui/${f}`))
    .join('\n')
    .replace(/\/\*[\s\S]*?\*\//g, '');
```

  (`readdirSync` joins the `node:fs` import; import `compileScssFile` from `./testing/compile-scss`.)
- `layout.spec.ts:321`: `const stylesOf = (selector: string) => componentCss('app/ui/layout.ts', selector);` and every call drops its second argument (`stylesOf('sb-panel')`).
- `async.spec.ts:286`, `trade-detail.spec.ts:1051, 1090`: the exact replacements in V252-9 (`ASYNC_STYLES`) and V252-13 (`styles`, the card `it.each`).

A case that then fails on Sass's output form is rewritten with R3 (Part 3 § Batch procedure), never dropped or weakened to a fragment.

- [ ] **Step 6: Run the changed specs, the shared gates and lint**

```bash
node frontend/scripts/ng-test.mjs frontend $(python logs/v252/batch_check.py includes frontend/src/app/ui/guide-link.spec.ts frontend/src/app/ui/toolbar.spec.ts frontend/src/app/ui/page.spec.ts frontend/src/app/ui/async.spec.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts frontend/src/app/shell/section-tabs.spec.ts frontend/src/app/routing/old-paths.spec.ts)
npm --prefix frontend run lint
git grep -n -E 'stylesLiterals|withChartTokens|indexOf\(.styles|split\(.styles' -- frontend/src
```

Expected: PASS, 0 failed; lint exits 0; the grep prints nothing. (`includes` adds Part 3 P1's shared gates, these specs among them.)

- [ ] **Step 7: Delete the one-shot scripts**

```bash
rm scripts/dev/v252_move_styles.py tests/dev/test_v252_move_styles.py scripts/dev/v252_style_inventory.py tests/dev/test_v252_style_inventory.py
git grep -n -E 'v252_move_styles|v252_style_inventory' -- . ':!docs/superpowers'
python scripts/dev/complexity_gate.py
```

Expected: the grep prints nothing (the plan and spec keep their history); the gate exits 0 (if it asks to drop baseline entries for the deleted files, run it with `--update`, which only shrinks). `logs/v252/batch_check.py` cannot run any more; nothing later needs it.

- [ ] **Step 8: Record the sizes in the spec**

Under `## Results (Part 1)` in the spec, after the inventory table, append (filled from `logs/v252/sizes.md`, `build-before.txt`, `build-after.txt` and the V252-1 inventory row):

```markdown
### Build size (V252-14, <date>, worktree @ <sha>)

| Measure | Before (V252-1) | After (V252-14) |
|---|---|---|
| `ng build` exit | 0 | 0 |
| Components warned over 5 kB (`anyComponentStyle`) | <n> | <n> |
| Components over the 8 kB error budget (never raised) | 0 | 0 |
| Largest warned component | <name> <kB> kB | <name> <kB> kB |
| Components whose compiled CSS grew | — | 0 |
| Components styled through a `.component.scss` | 0 | <n> |
| Inline `styles:` left (rule 4) | <n> | 0 |
```

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/testing/style-rules.ts frontend/src/app/ui/testing/style-rules.spec.ts frontend/src/app/ui/testing/component-css.ts frontend/src/app/ui/testing/component-css.spec.ts frontend/src/app/ui/money-colour.spec.ts frontend/src/app/ui/type-gates.spec.ts frontend/src/app/ui/scss-rules.spec.ts frontend/src/app/ui/all-sources.spec.ts
git commit -m "test(v252): rule 4 over the tree; style gates read SCSS only, inline and TS-token readers removed (V252-14)"
git add -u frontend/src
git commit -m "test(v252): the last specs slicing a .ts for styles read the compiled .component.scss (V252-14)"
git add -u scripts/dev tests/dev
git commit -m "chore(v252): delete the one-shot move and inventory scripts (V252-14)"
git add docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md
git commit -m "docs(v252): Part 1 build-size results (V252-14)"
```

Step 7 deletes with plain `rm`, so the deletions stay out of the first two commits and the third stages them; skip the second commit if Step 5 touched no other spec. `git status --short` is clean afterwards apart from git-ignored artefacts.


### Task V252-15: Part 1 proof and release: after-shots, per-region diff, results, ui patch

**Model:** sonnet — runs the V252-2 tool on the final tree, a scripted summary and the documented release ritual; the only judgement is tracing a failing region to its component.

**Files:**
- Modify: `docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md` (`### No-pixel proof (V252-15)` under `## Results (Part 1)`)
- Modify: `VERSION.json` (ui patch, `ui_updated`), `swingbot/admin/version_history.json` (regenerated)
- Modify only if a region fails (Step 4): the failing component's `.component.scss` or `frontend/src/styles.scss`, with the spec that pins it
- Artefacts (git-ignored): `logs/v252-shots/after-p1/`, `logs/v252-shots/compare-before-after-p1.md`, `logs/v252/proof_summary.py` (one-off); the HAR set `logs/v252-shots/har/` stays for V252-19

**Interfaces:**
- Consumes: V252-2 CLI `capture --label L --replay-har [--only ROUTE]`, `compare --before L1 --after L2` (exit 1 on any region over 0.1%), and `LIMIT`, `SHOTS`, `compare_dirs(before: Path, after: Path) -> list[tuple[str, float]]` from `scripts/dev/ui_screenshot_diff.py`; shot directories named `<route-slug>@<width>-<theme>-<variant>[-<state>]` (`shot_name`); the `before` shots and HAR set (V252-2); V252-14's committed tree and `logs/v252/compiled/` snapshots.
- Produces: label `after-p1` (the Part 1 reference V252-19 compares against); the ui patch release, which the controller merges and deploys as its own image before V252-16 starts (index Handoff 17).

The proof runs on the tree V252-14 left: every component moved, the transitional readers gone. It is the same capture as V252-2's `before`, replayed from the same HAR files with the same frozen clock and masks, so any differing region is the move's fault, never the data's.

- [ ] **Step 1: Preconditions**

```bash
git status --short
ls logs/v252-shots/before | wc -l
ls logs/v252-shots/har | wc -l
ls -d logs/v252-shots/after-p1 2>/dev/null || echo "no after-p1 yet"
```

Expected: a clean status; the shot count V252-2 reported for `before`; a non-empty HAR directory; `no after-p1 yet`. Missing `before` shots or HAR files cannot be re-recorded on a moved tree: stop with `BLOCKED: V252-2 before-shots or HAR set missing`. A leftover `after-p1` from an interrupted run is fine: finished shots carry `done.json` and are skipped.

- [ ] **Step 2: Serve the final tree locally from `.env`**

```bash
npm --prefix frontend run build > logs/v252/build-p1.txt 2>&1; echo "build exit $?"
rm -rf swingbot/admin/static/app && mkdir -p swingbot/admin/static/app
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Then start `python admin_ui.py` in the background (Bash `run_in_background`), as in V252-2 Step 6: it reads `.env`, whose `DATABASE_URL` is the shared `swing-db` replica (run `/replicate-prod-db` first if the container is down). Never `admin/admin`; never print `.env` values. Wait until it answers:

```bash
python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:1234/app/', timeout=10).status)"
```

Expected: `build exit 0`, then `200`. `swingbot/admin/static/app/` is git-ignored; emptying it first means no stale bundle from an earlier build is served.

- [ ] **Step 3: Capture the after-shots and compare per region**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label after-p1 --replay-har
python scripts/dev/ui_screenshot_diff.py compare --before before --after after-p1
```

Expected: the capture ends `100%` with no `cannot shoot` line; the compare prints `# before vs after-p1: <N> regions, 0 over 0.1%` and exits 0. A `cannot shoot` line is a selector the move broke (a class renamed or an element gone): treat it as a failing region in Step 4.

- [ ] **Step 4: Only if a region fails: trace it, fix the move, re-shoot that route**

For each row of `logs/v252-shots/compare-before-after-p1.md`:

1. Open `logs/v252-shots/before/<rel>` and `logs/v252-shots/after-p1/<rel>`; the directory names the route, width, theme, variant and state, the file the region (`page.png` or `NN-region.png`, in the plan JSON's region order).
2. Find the component that paints the difference, then compare its compiled CSS before and after: `diff logs/v252/compiled/v<N>-before/<key>.css logs/v252/compiled/final/<key>.css` (keys are `<path under app/ with / as __>#<selector>`). V252-14 proved these identical, so a difference here is new: report it.
3. If the compiled CSS is identical, the cause is order or scope: a `styleUrl` loads the component's CSS where the inline literal used to, `styles.scss` lost or reordered a rule, or a selector reached the wrong element. Fix the `.component.scss` or `styles.scss` so the compiled CSS and its order match the before-state, never by adding a rule the before-state lacked. Run the spec that pins that component (`node frontend/scripts/ng-test.mjs frontend --include <spec>`), and commit the fix on its own: `git commit -m "fix(v252): <component> <what was off> after the move (V252-15)"`.
4. Rebuild and re-copy (Step 2), delete only that route's shot directories under `logs/v252-shots/after-p1/`, re-capture with `--only <route>`, and re-run the compare.

Never raise `LIMIT`. A mask may be added to `scripts/dev/ui_screenshot_plan.json` only for an element that also differs between `before` and `before-check` (live data V252-2 missed), and then it is applied to both labels by deleting and re-taking them from the HAR set. After two fix rounds with regions still failing, stop with `BLOCKED: <n> regions over 0.1%: <first three rel paths>`.

- [ ] **Step 5: Summarise the proof**

Save as `logs/v252/proof_summary.py` (one-off, never committed):

```python
"""v252 V252-15: the before vs after-p1 compare, per variant and width. One-off, never committed."""
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
from ui_screenshot_diff import LIMIT, SHOTS, compare_dirs  # noqa: E402

NAME = re.compile(r"^.+@(?P<width>\d+)-(?:graphite|navy)-(?P<variant>base|coarse|comfortable)(?:-(?P<state>[^/]+))?/")


def main(before: str = "before", after: str = "after-p1") -> int:
    groups: dict[tuple[str, int], list] = defaultdict(lambda: [0, 0.0, 0])
    shots, states = set(), set()
    for rel, ratio in compare_dirs(SHOTS / before, SHOTS / after):
        m = NAME.match(rel)
        group = groups[(m["variant"], int(m["width"])) if m else ("unparsed", 0)]
        group[0] += 1
        group[1] = max(group[1], ratio)
        group[2] += ratio > LIMIT
        shots.add(rel.split("/")[0])
        if m and m["state"]:
            states.add(m["state"])
    regions = sum(g[0] for g in groups.values())
    over = sum(g[2] for g in groups.values())
    worst = max((g[1] for g in groups.values()), default=0.0)
    print(f"{len(shots)} shots, {len(states)} states, {regions} regions, {over} over {LIMIT:.1%}, max {worst:.4%}")
    print("| Variant | Width | Regions | Max differs | Over 0.1% |\n|---|---|---|---|---|")
    for (variant, width), (n, top, bad) in sorted(groups.items()):
        print(f"| {variant} | {width} | {n} | {top:.4%} | {bad} |")
    return 1 if over or not regions or ("unparsed", 0) in groups else 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `python logs/v252/proof_summary.py`
Expected: exit 0; `0 over 0.1%`; rows for `base` at 390, 820, 1023, 1024 and 1440 and for `coarse` and `comfortable` at 1440 (both themes are pooled into each row); no `unparsed` row.

- [ ] **Step 6: Record the proof in the spec**

Under `## Results (Part 1)`, after `### Build size (V252-14)`, append, with the summary line and the table pasted from Step 5:

```markdown
### No-pixel proof (V252-15, <date>, worktree @ <sha>)

`before` (V252-2, unmoved tree) against `after-p1` (this tree), both replayed
from the V252-2 HAR recording with the clock frozen and live regions masked;
every `.sb-panel`, overlay and the shell cropped and diffed on its own
(pixelmatch YIQ threshold 0.1, pass at ≤ 0.1% of a region's pixels).

<summary line from Step 5>

<table from Step 5>

Fixes needed during the proof: <none | one line per `fix(v252)` commit>.
Masks: <the plan JSON's `masks` list, unchanged since V252-2 | the additions and why>.
```

```bash
git add docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md
git commit -m "docs(v252): Part 1 no-pixel proof, <N> regions all within 0.1% (V252-15)"
```

- [ ] **Step 7: Release the ui patch**

The bump is its own commit and goes last (`working-conventions.md` § Versioning, How). Read the current version from `VERSION.json` (the spec's `ui 1.51.0` may have moved since), bump the patch, stamp it in UTC:

```bash
python -c "
import datetime, json, pathlib
p = pathlib.Path('VERSION.json'); v = json.loads(p.read_text(encoding='utf-8'))
major, minor, patch = map(int, v['ui'].split('.'))
v['ui'] = f'{major}.{minor}.{patch + 1}'
v['ui_updated'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H-%M-%S')
p.write_text(json.dumps(v, indent=2) + '\n', encoding='utf-8'); print(v['ui'])"
git diff VERSION.json
git add VERSION.json
git commit -m "release(ui): <new ui> -- SCSS foundation: every component's styles in its own .component.scss, no pixel changed (v252 Part 1)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): <new ui> -- SCSS foundation: every component's styles in its own .component.scss, no pixel changed (v252 Part 1)"
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_versions.py
```

Expected: `git diff` shows exactly the `ui` and `ui_updated` lines (`bot` untouched); the regeneration runs after the bump commit, so the newest pair carries that commit, never `uncommitted`; both test files PASS, 0 failed.

- [ ] **Step 8: Stop the local instance and hand over**

Stop the background `admin_ui.py`. Keep `logs/v252-shots/before`, `after-p1` and `har/`: V252-19 replays the same HAR set and compares Part 2 against `after-p1`. `git status --short` is clean apart from git-ignored artefacts.

Report: the Step 5 summary line, any `fix(v252)` commit or mask change, and the new ui version. The controller merges Part 1 and deploys it as its own image before V252-16 starts (index Handoff 17); until v253 merges, reverting Part 1 is a clean revert of that merge (spec § Rollback).
