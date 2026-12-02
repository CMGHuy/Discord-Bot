# v252 Part 5 — Part 2: spacing and corner refresh, panel chrome, audit and partner review (V252-16..V252-19)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md](../specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md) (Part 2, §2.1-§2.2)
**Index:** [2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md](2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Part 1 left a tree whose every style sits in a `.component.scss` and whose
pixels match `main` before the move (V252-15's `after-p1` shots). Part 2
now changes pixels on purpose, in four steps that each stay reviewable:
V252-16 sets the spacing and corner token values per density and pointer
context (§2.1's table); V252-17 swaps every `--control-radius` corner for
`--panel-inner-radius` (8px) and deletes the old token, so controls nest
inside their panels; V252-18 draws the divider under every panel header and
runs phone panels edge to edge; V252-19 proves it with the layout audit, a
phone-panel probe and new shots, puts the before/after page in front of the
partner, fixes at most one flagged page and ships the ui minor.

Contracts used, from earlier parts: `componentCss(tsSrcRelPath, selector?)`
and `ruleBody(css, selector)` (`ui/testing/component-css.ts`, V252-5;
`componentCss` reads `styleUrl` only since V252-14); `allStyleSources()`
and `MIN_STYLE_SOURCES` (`ui/testing/all-sources.ts`, V252-5);
`styleRules(name, source)` (`ui/testing/style-rules.ts`, compiles `.scss`
then parses); `resolveToken` (`ui/testing/resolve-token.ts`, `STYLE_FILES`
pointing at `_palette.scss`/`_tokens.scss` since V252-4);
`scripts/dev/ui_screenshot_diff.py` (`capture`, `compare`, `review`,
`Shot`, `_prepare`, `load_plan`, `FROZEN`, `HEIGHT`, `SETTLE_MS`, V252-2)
with the HAR set and the `after-p1` shots (V252-15); the mixin names in the
index's Global Constraints (`phone` emits `@media (max-width: 639px)`).

Readings of the spec this part fixes (controller may overrule; each is
repeated where it is used):

- **R-a (Handoff 14).** §2.1's "`@include touch`" / "`@include phone`" are
  the raw `@media (pointer: coarse), (max-width: 1023px)` and
  `@media (max-width: 639px)` blocks in `_tokens.scss` (CSS-only, rule 5).
  The phone block moves **below** the touch block: phone sits "on top of
  touch", and the touch block now sets `--section-gap`, which would
  otherwise override the phone value.
- **R-b.** "`--panel-radius` 14 at ≥1024, 12 below" is by width only, so a
  coarse-pointer desktop keeps 14. The 12px override is a
  `@media (max-width: 1023px)` block placed **after** the tier-3 `:root`
  (it would lose the cascade before it); `tokens.spec.ts`'s "no `@media` in
  tier 3" check becomes "exactly this one". The resolvers read only bare
  `:root`, so the fixture holds 14px.
- **R-c (§2.1 Panel header).** "12px below it and a 1px divider (8px on
  phone, so the header adds 9px, not 13px)" is read as: every header's 1px
  bottom rule is visible, and the first content sits 12px (phone 8px) under
  it. For `sb-panel`'s own header that is the `.body.tight` top padding (was
  4px; header padding and min-height unchanged, so two panels side by side
  still share one header height). For `sb-panel-header`, which sits inside a
  panel body and had neither rule nor gap, it is `border-bottom` plus
  `margin-bottom` — the 12+1 / 8+1 the spec counts.
- **R-d (§2.1 phone panels).** Edge to edge = the `sb-panel` host bleeds
  over the workspace's 14px phone gutter (`margin-inline:
  calc(-1 * var(--space-14))`, pinned against `shell.component.scss`), its
  side borders drop and only its top corners round. A panel nested in a
  `.panel` takes `--panel-inner-radius` on all four corners; a panel inside
  a `.drawer` keeps today's look (v254 owns drawers and sheets). A flush body
  gains a 12px inline gutter on phone so table text and focus rings keep
  off the viewport edge. `spacing.spec.ts`'s "no outer margin on a panel"
  rule governs vertical gaps between panels in `workspaces/`, so an inline
  bleed on `sb-panel`'s own host does not cross it.

# Phase G — Part 2: spacing and corner refresh

### Task V252-16: Spacing and radius token values per context (§2.1)

**Model:** sonnet — value edits in one CSS-only partial plus a regenerated fixture; the one judgement is cascade order, and the new spec evaluates it.

**Files:**
- Modify (renamed from `tokens.css` by V252-4): `frontend/src/styles/_tokens.scss` (space scale, dense defaults, touch block, phone block moved below it, comfortable block, tier-3 `--panel-radius`, one new trailing `@media` block)
- Modify: `tests/charts/resolved_tokens.json` (regenerated by `python scripts/dev/dump_tokens.py`)
- Modify: `frontend/src/app/ui/tokens.spec.ts`
- Modify: `frontend/src/app/ui/hit-area.spec.ts`
- Create: `frontend/src/app/ui/spacing-contexts.spec.ts`

**Interfaces:**
- Consumes: `_tokens.scss` as V252-4 renamed it (CSS-only syntax, rule 5); `resolveToken` (bare-`:root` resolver); `scripts/dev/dump_tokens.py` (`main([])` writes the fixture, `--check` exits 1 when stale).
- Produces: `--space-12: 12px`, `--space-16: 16px`, `--space-24: 24px`; dense `:root` `--cell-pad-y: var(--space-6)`, `--cell-pad-x: var(--space-10)`, `--panel-pad: var(--space-16)`, `--section-gap: var(--space-24)`; comfortable `--cell-pad-y: var(--space-12)`, `--cell-pad-x: var(--space-16)`; touch block adds `--section-gap: var(--space-20)`; phone block (now after touch) `--section-gap: var(--space-16)`, `--panel-pad: var(--space-12)`; tier-3 `--panel-radius: 14px` with `@media (max-width: 1023px) { :root { --panel-radius: 12px; } }` after the tier-3 `:root`; `--panel-inner-radius` stays 8px (it is the spec's `--inner-radius`, Handoff 4). V252-17 and V252-18 build on these names.

The spec's §2.1 table, in token terms (readings R-a and R-b in this part's header):

| Context | `--cell-pad-y/x` | `--row-h` | `--panel-pad` | `--section-gap` | `--panel-radius` |
|---|---|---|---|---|---|
| Dense, fine pointer, ≥1024 (`:root`) | 6/10 | 28 | 16 | 24 | 14 |
| Comfortable, fine pointer, ≥1024 | 12/16 | 44 | 20 | 24 | 14 |
| Touch: coarse at any width, or ≤1023 | 10/10 | 44 | 14 | 20 | 14 at ≥1024, 12 below |
| Phone ≤639 (on top of touch) | 10/10 | 44 | 12 | 16 | 12 |

- [ ] **Step 1: Precondition — Part 1 shipped**

```bash
git log --oneline -3 -- VERSION.json
test -f frontend/src/styles/_tokens.scss && echo "partial present"
git grep -c -- "--control-radius" -- frontend/src | wc -l
```

Expected: the newest `VERSION.json` commit is V252-15's `release(ui): … (v252 Part 1)`; `partial present`; a non-zero file count (V252-17 has not run). Part 1 not released yet: stop with `BLOCKED: Part 1 (V252-15) not merged and released` (index Handoff 17: Part 2 starts only after Part 1 ships as its own image).

- [ ] **Step 2: Write the failing context spec**

Create `frontend/src/app/ui/spacing-contexts.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

/**
 * v252 §2.1: option C, "airy frame, dense data", per density and pointer
 * context. jsdom applies no media query and the resolvers read only bare
 * :root, so this spec evaluates _tokens.scss's own cascade: every top-level
 * block, each @media matched against a described context, the higher
 * specificity first and then the later block, var() chains followed to px.
 */
const CSS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

type Context = { width: number; coarse: boolean; comfortable: boolean };
type Block = { media: string | null; selector: string; decls: Map<string, string>; order: number };

/** Every query _tokens.scss writes. An unknown one throws: a new block must be described here first. */
const MEDIA: Record<string, (c: Context) => boolean> = {
  '(max-width: 639px)': (c) => c.width <= 639,
  '(max-width: 1023px)': (c) => c.width <= 1023,
  '(pointer: coarse), (max-width: 1023px)': (c) => c.coarse || c.width <= 1023,
  '(min-width: 1024px) and (pointer: fine)': (c) => c.width >= 1024 && !c.coarse,
};

/** Selector -> [specificity rank, applies]. Navy is a theme, not a spacing context. */
const SELECTORS: Record<string, [number, (c: Context) => boolean]> = {
  ':root': [10, () => true],
  'html[data-density=comfortable]': [11, (c) => c.comfortable],
  ':root[data-theme="navy"]': [20, () => false],
};

function closing(text: string, open: number): number {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === '{') depth++;
    else if (text[i] === '}' && --depth === 0) return i;
  }
  throw new Error(`unbalanced brace at ${open}`);
}

function declarations(body: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const m of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)) out.set(m[1], m[2].trim());
  return out;
}

function blocks(css: string): Block[] {
  const out: Block[] = [];
  let i = 0;
  for (let open = css.indexOf('{'); open >= 0; open = css.indexOf('{', i)) {
    const head = css.slice(i, open).trim().replace(/\s+/g, ' ');
    const end = closing(css, open);
    const inner = css.slice(open + 1, end);
    if (head.startsWith('@media')) {
      const media = head.slice('@media'.length).trim();
      for (const m of inner.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
        out.push({ media, selector: m[1].trim(), decls: declarations(m[2]), order: out.length });
      }
    } else {
      out.push({ media: null, selector: head, decls: declarations(inner), order: out.length });
    }
    i = end + 1;
  }
  return out;
}

const BLOCKS = blocks(CSS);

function applies(block: Block, c: Context): boolean {
  const selector = SELECTORS[block.selector];
  if (!selector) throw new Error(`unknown selector in _tokens.scss: ${block.selector}`);
  if (block.media === null) return selector[1](c);
  const media = MEDIA[block.media];
  if (!media) throw new Error(`unknown @media in _tokens.scss: ${block.media}`);
  return media(c) && selector[1](c);
}

function tokensIn(c: Context): Map<string, string> {
  const winners = new Map<string, { rank: number; order: number; value: string }>();
  for (const block of BLOCKS.filter((b) => applies(b, c))) {
    const rank = SELECTORS[block.selector][0];
    for (const [name, value] of block.decls) {
      const seen = winners.get(name);
      if (!seen || rank > seen.rank || (rank === seen.rank && block.order > seen.order)) {
        winners.set(name, { rank, order: block.order, value });
      }
    }
  }
  return new Map([...winners].map(([name, w]) => [name, w.value]));
}

function value(tokens: Map<string, string>, name: string, depth = 0): string {
  const raw = tokens.get(name);
  if (raw === undefined || depth > 8) throw new Error(`${name} does not resolve`);
  const ref = /^var\((--[a-z0-9-]+)\)$/.exec(raw);
  return ref ? value(tokens, ref[1], depth + 1) : raw;
}

const ROW = (y: string, x: string, row: string, pad: string, gap: string, radius: string) => ({
  '--cell-pad-y': y, '--cell-pad-x': x, '--row-h': row, '--panel-pad': pad, '--section-gap': gap, '--panel-radius': radius,
});

const CASES: Array<[string, Context, Record<string, string>]> = [
  ['dense, fine pointer, 1440', { width: 1440, coarse: false, comfortable: false }, ROW('6px', '10px', '28px', '16px', '24px', '14px')],
  ['dense, fine pointer, 1024', { width: 1024, coarse: false, comfortable: false }, ROW('6px', '10px', '28px', '16px', '24px', '14px')],
  ['comfortable, fine pointer, 1440', { width: 1440, coarse: false, comfortable: true }, ROW('12px', '16px', '44px', '20px', '24px', '14px')],
  ['touch: coarse pointer at 1440, comfortable chosen', { width: 1440, coarse: true, comfortable: true }, ROW('10px', '10px', '44px', '14px', '20px', '14px')],
  ['touch: fine pointer at 1023', { width: 1023, coarse: false, comfortable: false }, ROW('10px', '10px', '44px', '14px', '20px', '12px')],
  ['touch: tablet 820, comfortable chosen', { width: 820, coarse: false, comfortable: true }, ROW('10px', '10px', '44px', '14px', '20px', '12px')],
  ['phone 639', { width: 639, coarse: true, comfortable: false }, ROW('10px', '10px', '44px', '12px', '16px', '12px')],
  ['phone 390, comfortable chosen', { width: 390, coarse: true, comfortable: true }, ROW('10px', '10px', '44px', '12px', '16px', '12px')],
];

describe('v252 §2.1: spacing and corners per density and pointer context', () => {
  it('reads every block of _tokens.scss (never passes on an empty parse)', () => {
    expect(BLOCKS.length).toBeGreaterThanOrEqual(7);
    expect(BLOCKS.filter((b) => b.media !== null).map((b) => b.media)).toEqual(expect.arrayContaining(Object.keys(MEDIA)));
  });

  for (const [label, context, expected] of CASES) {
    it(`${label}: ${Object.values(expected).join(' / ')}`, () => {
      const tokens = tokensIn(context);
      for (const [name, px] of Object.entries(expected)) expect(value(tokens, name), name).toBe(px);
      expect(value(tokens, '--panel-inner-radius')).toBe('8px');
    });
  }

  it('keeps 44px rows and a 44px hit area wherever the touch block applies', () => {
    for (const [, context] of CASES.filter(([, c]) => c.coarse || c.width <= 1023)) {
      const tokens = tokensIn(context);
      expect(value(tokens, '--hit-min')).toBe('44px');
      expect(value(tokens, '--control-h')).toBe('44px');
    }
  });

  it('leaves a dense 28px row 16px for its 13px table text, so a dense table shows as many rows', () => {
    const dense = tokensIn(CASES[0][1]);
    expect(parseFloat(value(dense, '--row-h')) - 2 * parseFloat(value(dense, '--cell-pad-y'))).toBe(16);
  });

  it('keeps comfortable clearly roomier than dense', () => {
    const dense = tokensIn(CASES[0][1]);
    const comfortable = tokensIn(CASES[2][1]);
    for (const name of ['--cell-pad-y', '--cell-pad-x', '--panel-pad']) {
      expect(parseFloat(value(comfortable, name)), name).toBeGreaterThan(parseFloat(value(dense, name)));
    }
  });

  it('closes the spacing scale at 4, 6, 8, 10, 12, 14, 16, 20 and 24', () => {
    const scale = [...tokensIn(CASES[0][1]).keys()].filter((n) => /^--space-\d+$/.test(n)).map((n) => Number(n.slice(8)));
    expect(scale.sort((a, b) => a - b)).toEqual([4, 6, 8, 10, 12, 14, 16, 20, 24]);
  });

  it('puts the phone block after the touch block, so a phone wins over touch', () => {
    const touch = CSS.indexOf('@media (pointer: coarse), (max-width: 1023px)');
    expect(touch).toBeGreaterThan(-1);
    expect(CSS.indexOf('@media (max-width: 639px)')).toBeGreaterThan(touch);
  });
});
```

- [ ] **Step 3: Update the pins in `tokens.spec.ts` and `hit-area.spec.ts`**

`frontend/src/app/ui/tokens.spec.ts` (line numbers as of 2026-11-26; find each by its text):

1. `REQUIRED`: after `'--section-gap',` add `'--space-12',`, `'--space-16',`, `'--space-24',`.
2. `it('defines the four radius targets')`: `--panel-radius:\s*10px;` becomes `--panel-radius:\s*14px;`; its comment's "10px panels" becomes "14px panels (12px below 1024px, v252 §2.1)".
3. `VALUES`: `'--panel-radius': '10px'` becomes `'--panel-radius': '14px'`.
4. Replace the whole `it('sits in one :root block after every other block, under its banner', …)` with:

```ts
  it('sits in one :root block after every other block, under its banner, followed only by the tablet-down corner', () => {
    expect(TIER3).not.toBe('');
    const code = TIER3.replace(/\/\*[\s\S]*?\*\//g, '');
    expect(code.match(/@media[^{]*\{/g)).toEqual(['@media (max-width: 1023px) {']);
    expect(code).toMatch(/\n\}\s*@media \(max-width: 1023px\) \{\s*:root \{\s*--panel-radius: 12px;\s*\}\s*\}\s*$/);
    expect(code.replace(/@media[\s\S]*$/, '').match(/:root\s*\{/g)).toHaveLength(1);
  });

  it('resolves the panel corner to the 14px desktop default (v252 §2.1)', () => {
    expect(resolveToken('--panel-radius')).toBe('14px');
  });
```

5. `it('defaults to dense in :root: 28px rows, 4x8px cells, 14px panel padding')` becomes:

```ts
  it('defaults to dense in :root: 28px rows, 6x10px cells, 16px panel padding, 24px section gap (v252 §2.1)', () => {
    expect(declared(CSS, '--row-h')).toBe('28px');
    expect(declared(CSS, '--cell-pad-y')).toBe('var(--space-6)');
    expect(declared(CSS, '--cell-pad-x')).toBe('var(--space-10)');
    expect(declared(CSS, '--panel-pad')).toBe('var(--space-16)');
    expect(declared(CSS, '--section-gap')).toBe('var(--space-24)');
    expect(resolveToken('--row-h')).toBe('28px');
    expect(resolveToken('--cell-pad-y')).toBe('6px');
    expect(resolveToken('--cell-pad-x')).toBe('10px');
    expect(resolveToken('--panel-pad')).toBe('16px');
    expect(resolveToken('--section-gap')).toBe('24px');
  });
```

6. The comfortable `EXPECTED`: `'--cell-pad-y': 'var(--space-12)'`, `'--cell-pad-x': 'var(--space-16)'` (`--row-h`, `--panel-pad`, `--text-table` unchanged).
7. `it('lets the touch block win below 1024px …')`: add `expect(declared(body, '--section-gap')).toBe('var(--space-20)');` after the `--panel-pad` line.

`frontend/src/app/ui/hit-area.spec.ts`, inside `describe('v195 §1.4: density never reaches touch')`, after `it('keeps 44px rows beside the 44px hit area in the touch block')`:

```ts
  it('keeps the touch padding while the desktop frame grows, and phone moves only the frame (v252 §2.1)', () => {
    const touch = TOKENS.match(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{([\s\S]*?)\n\}/)![1];
    expect(touch).toMatch(/--cell-pad-y:\s*var\(--space-10\);/);
    expect(touch).toMatch(/--cell-pad-x:\s*var\(--space-10\);/);
    expect(touch).toMatch(/--panel-pad:\s*var\(--space-14\);/);
    const phone = TOKENS.match(/@media \(max-width: 639px\)\s*\{([\s\S]*?)\n\}/);
    expect(phone).not.toBeNull();
    expect(phone![1]).not.toMatch(/--(row-h|control-h|hit-min|cell-pad-[xy])\s*:/);
  });
```

- [ ] **Step 4: Run the specs to see them fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/spacing-contexts.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/hit-area.spec.ts`
Expected: FAIL — the context cases (`expected '4px' to be '6px'`, `'10px'` to be `'14px'`), the scale case (no 12/16/24), the block-order case, and the edited tokens.spec cases.

- [ ] **Step 5: Edit `_tokens.scss`**

All edits keep CSS-only syntax (`/* */` comments, no nesting, no `$`, rule 5).

(a) The space scale: insert `--space-12: 12px;` after `--space-10`, `--space-16: 16px;` after `--space-14`, `--space-24: 24px;` after `--space-20`, and end the scale's comment with:

```css
   * v252 §2.1 adds 12, 16 and 24 for the option-C frame (airy frame,
   * dense data): cell, panel and section padding, never row height.
```

(b) `--section-gap: var(--space-20);` becomes `--section-gap: var(--space-24);`.

(c) The dense defaults:

```css
  /* v195 §1.4: the padding that moves with the row height -- a table
   * cell's vertical and horizontal padding and a panel body's padding.
   * Dense values here; comfortable and touch values below. v252 §2.1:
   * 6/10 cells inside the same 28px row (16px left for 13px table text),
   * a 16px panel body. */
  --cell-pad-y: var(--space-6);
  --cell-pad-x: var(--space-10);
  --panel-pad: var(--space-16);
```

(d) Delete the `@media (max-width: 639px) { :root { --section-gap: var(--space-14); } }` block and its `/* v89 -- width only … */` comment from above the touch block. In the touch block's `:root`, add after `--panel-pad: var(--space-14);`:

```css
    --section-gap: var(--space-20);
```

and in its comment change "Only these four move" to "Only these move (v252 §2.1 also holds the section gap at 20px here while the desktop default grows to 24)". Then insert, directly after the touch block's closing `}`:

```css

/* v89, v252 §2.1 -- width only, not pointer: a touch laptop at 1440 keeps
 * desktop rhythm; only a narrow viewport tightens the frame (16px between
 * panels, 12px inside them). Below the touch block on purpose: a phone is
 * also touch, and this --section-gap must win over the touch block's. */
@media (max-width: 639px) {
  :root {
    --section-gap: var(--space-16);
    --panel-pad: var(--space-12);
  }
}
```

(e) The comfortable block: `--cell-pad-y: var(--space-10);` becomes `var(--space-12)` and `--cell-pad-x: var(--space-14);` becomes `var(--space-16)`; `--panel-pad: var(--space-20)` stays.

(f) Tier 3: `--panel-radius: 10px;    /* panels, cards, drawers' inner sections, dialogs */` becomes `--panel-radius: 14px;    /* panels, cards, drawers' inner sections, dialogs; 12px below 1024px */`. In the tier-3 banner comment, "Last block in the file on purpose" becomes "The last :root block in the file on purpose (only the tablet-down corner override below follows it)". In the comment that reads `(v240 §3: --panel-radius 10px, …`, write `--panel-radius 14px/12px (v252 §2.1)` for the panel value. Then append after the tier-3 `:root`'s closing `}` (end of file):

```css

/* v252 §2.1 -- panels round 14px from 1024px up and 12px below, by width
 * only (a touch laptop at 1440 keeps 14). After the tier-3 :root on
 * purpose: placed earlier, that :root would win the cascade back. The
 * resolvers read only bare :root, so the fixture holds the 14px default. */
@media (max-width: 1023px) {
  :root { --panel-radius: 12px; }
}
```

- [ ] **Step 6: Regenerate the token fixture**

```bash
python scripts/dev/dump_tokens.py
git diff --stat tests/charts/resolved_tokens.json
python -c "import json; d = json.load(open('tests/charts/resolved_tokens.json')); print({k: d[k] for k in ('cell-pad-x', 'cell-pad-y', 'panel-pad', 'panel-radius', 'section-gap', 'space-12', 'space-16', 'space-24')})"
```

Expected: `wrote <n> tokens …` with `n` three more than before; the printed map is `cell-pad-x 10px, cell-pad-y 6px, panel-pad 16px, panel-radius 14px, section-gap 24px, space-12 12px, space-16 16px, space-24 24px`. No colour key changes (the Discord chart palette contract reads colours only).

- [ ] **Step 7: Run the specs and the Python contracts**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/spacing-contexts.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/motion-css.spec.ts
python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
git grep -n -E "resolveToken\('--(cell-pad|panel-pad|section-gap|panel-radius)" -- 'frontend/src/**/*.spec.ts'
```

Expected: all PASS, 0 failed; `breakpoint-guard` accepts the new `1023px` query (it is `BREAKPOINTS.md - 1`); `scss-rules` rule 5 still finds `_tokens.scss` CSS-only. The grep lists only `tokens.spec.ts` lines; any other spec it names pins an old value and is updated to the table above in this commit.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/styles/_tokens.scss tests/charts/resolved_tokens.json frontend/src/app/ui/spacing-contexts.spec.ts frontend/src/app/ui/tokens.spec.ts frontend/src/app/ui/hit-area.spec.ts
git commit -m "feat(ui): v252 §2.1 spacing and panel-corner values per density and pointer context (V252-16)"
```

### Task V252-17: Replace `--control-radius` with `--panel-inner-radius` and delete it

**Model:** sonnet — a scripted literal swap across about 38 files, one token deletion and a fixture regeneration; the judgement is reading the leftover grep.

**Files:**
- Modify (by the Step 4 script): every file under `frontend/src/` that writes `var(--control-radius)`, listed by `git grep -l -- "var(--control-radius)" -- frontend/src` (2026-11-26: the component styles of `shell/more-sheet`, `shell/palette/command-palette`, `shell/section-tabs`, `shell/shell`, `shell/tab-bar-editor`, `shell/tape/tape`, `ui/async`, `ui/button`, `ui/chart-container`, `ui/chart-tooltip`, `ui/column-picker`, `ui/control-bar`, `ui/data-table/data-table`, `ui/date-range`, `ui/form-controls`, `ui/line-chart`, `ui/metric-chip`, `ui/pagination`, `ui/panel-error`, `ui/plan-lifecycle-diagram`, `ui/segmented`, `ui/toolbar`, `workspaces/dashboard/panels/trading-performance`, `workspaces/guide/guide`, `workspaces/system/settings-tab`, `workspaces/trades/trade-detail`, `workspaces/versions/versions`, `workspaces/watchlist/watchlist` — now `.component.scss` files — and the specs `ui/column-picker.spec.ts`, `ui/control-bar.spec.ts`, `ui/form-controls.spec.ts`, `ui/toolbar.spec.ts`, `ui/testing/style-rules.spec.ts`, `ui/testing/component-css.spec.ts`)
- Modify (renamed by V252-4): `frontend/src/styles/_tokens.scss` (delete the token, re-word two comments)
- Modify: `tests/charts/resolved_tokens.json` (regenerated)
- Modify: `frontend/src/app/ui/tokens.spec.ts`, `frontend/src/app/ui/primitives.spec.ts`

**Interfaces:**
- Consumes: `--panel-inner-radius: 8px` and `--panel-radius` 14px/12px (V252-16); `allSources`, `allStyleSources`, `stripComments` (`ui/testing/all-sources.ts`); `resolveToken`.
- Produces: `--control-radius` no longer exists anywhere in the repo outside `docs/superpowers/`; every control corner reads `var(--panel-inner-radius)`. `--pill-radius` and `--chip-radius` sites are never touched (Handoff 4: pills keep their round ends).

Why the swap is safe: no site uses `--control-radius` for a pill (pills read `--pill-radius`/`--chip-radius`), so a literal replacement moves exactly the 12px corners the spec retires to 8px. Hit areas are untouched: the radius changes, not `--control-h` or `--hit-min`.

- [ ] **Step 1: Inventory the uses**

```bash
git grep -l -- "var(--control-radius)" -- frontend/src | tee logs/v252/control-radius-files.txt | wc -l
git grep -n -- "control-radius" -- . ':!docs/superpowers' | grep -v "var(--control-radius)"
```

Expected: about 38 files (the list above; a file added since is swapped with the rest). The second command prints only the token's own declaration and comments in `_tokens.scss`, the `primitives.spec.ts` comment, the `tokens.spec.ts` pins and the `tests/charts/resolved_tokens.json` key; anything else (a regex such as `/var\(--control-radius\)/`) is edited by hand in Step 5.

- [ ] **Step 2: Write the failing gates**

`frontend/src/app/ui/primitives.spec.ts`: extend the `./testing/all-sources` import with `allStyleSources`, and append:

```ts
/* v252 §2.1 -- corners nest: a control inside a padded panel rounds 8px
 * (--panel-inner-radius) inside the panel's 14px (12px below 1024px).
 * --control-radius (12px, rounder than its 10px container) is retired, so
 * no source may name it; pills keep --pill-radius and --chip-radius. */
describe('v252 §2.1: controls nest inside their panels', () => {
  const sources = [...allSources(), ...allStyleSources()];

  it('names the retired --control-radius nowhere', () => {
    const offenders = sources
      .filter(({ source }) => /--control-radius\b/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });

  it('rounds a control tighter than the panel that holds it, at both panel sizes', () => {
    expect(resolveToken('--panel-inner-radius')).toBe('8px');
    expect(parseFloat(resolveToken('--panel-inner-radius'))).toBeLessThan(12);
    expect(parseFloat(resolveToken('--panel-radius'))).toBe(14);
  });
});
```

In the same file, the radius-gate comment above `RADIUS_DECL_RE` ("Every corner outside styles/ reads one of the four tier-3 targets: --panel-radius, --control-radius, --chip-radius or --radius-sm") becomes "… one of the tier-3 targets: --panel-radius, --panel-inner-radius, --pill-radius/--chip-radius or --radius-sm (v252 §2.1 retired --control-radius)".

`frontend/src/app/ui/tokens.spec.ts`:

1. `REQUIRED`: delete `'--control-radius',`.
2. `VALUES`: delete `'--control-radius': '12px',`.
3. `it('defines the four radius targets')`: replace `expect(TIER3).toMatch(/^\s*--control-radius:\s*12px;/m);` with `expect(TIER3).toMatch(/^\s*--panel-inner-radius:\s*8px;/m);`, and its comment's "12px controls" with "8px controls (--panel-inner-radius, v252 §2.1)".
4. Add after that `it`:

```ts
  it('has retired --control-radius (v252 §2.1)', () => {
    expect(CSS.replace(/\/\*[\s\S]*?\*\//g, '')).not.toMatch(/--control-radius/);
    expect(resolveToken('--control-radius')).toBe('');
  });
```

Check `resolveToken`'s miss value first: `git grep -n "return ''\|undefined" -- frontend/src/app/ui/testing/resolve-token.ts`; if an unknown name throws instead of returning `''`, write `expect(() => resolveToken('--control-radius')).toThrow();`.

- [ ] **Step 3: Run the gates to see them fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/primitives.spec.ts --include src/app/ui/tokens.spec.ts`
Expected: FAIL — `names the retired --control-radius nowhere` lists about 30 files and `has retired --control-radius` finds the declaration. The edited `defines the four radius targets` already passes (`--panel-inner-radius: 8px` exists since v240).

- [ ] **Step 4: Swap every use with a byte-exact replacement**

```bash
python -c "
import pathlib, subprocess
names = subprocess.run(['git', 'grep', '-l', '--', 'var(--control-radius)', '--', 'frontend/src'], capture_output=True, text=True, check=True).stdout.split()
for name in names:
    if name.endswith('styles/_tokens.scss'):
        continue
    p = pathlib.Path(name)
    p.write_bytes(p.read_bytes().replace(b'var(--control-radius)', b'var(--panel-inner-radius)'))
    print(name)
"
git diff --stat | tail -1
```

Bytes in, bytes out: line endings and every other character stay as they were. Expected: every file of Step 1 except `_tokens.scss` printed; `git diff --stat` shows one changed line per use (the more-sheet, tab-bar-editor, form-controls, pagination and settings-tab files carry two each).

- [ ] **Step 5: Delete the token and clear the leftovers**

In `frontend/src/styles/_tokens.scss` tier 3:

- delete the line `--control-radius: 12px;  /* buttons, inputs, selects, segmented controls */`;
- the comment above the radius block ("The four radius targets …") reads: `The radius targets (v195 §1.5; v240 §3; v252 §2.1 nests them: 14px panels, 8px controls inside them). Every border-radius in the app is one of these, --panel-inner-radius, 50% (status dots), 0 (flush edges) or inherit.`;
- `--panel-inner-radius: 8px;` gains the comment `/* v252 §2.1, the spec's --inner-radius: buttons, inputs, selects, segmented controls and cards inside a padded panel, and a panel nested in a panel */`;
- the earlier comment that names `--control-radius 12px` (near the `v240 §3:` mention above tier 3) drops that name.

Then:

```bash
python scripts/dev/dump_tokens.py
python -c "import json; d = json.load(open('tests/charts/resolved_tokens.json')); assert 'control-radius' not in d and d['panel-inner-radius'] == '8px'; print('fixture ok')"
git grep -n -i -E -- "control-radius|12px control" -- . ':!docs/superpowers'
```

Expected: `wrote <n> tokens` (one fewer than after V252-16), `fixture ok`, and the grep prints nothing. A remaining hit (a regex, a test title, a comment) is edited to `--panel-inner-radius` by hand.

- [ ] **Step 6: Run every touched spec, the radius gates and the Python contracts**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/primitives.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/testing/style-rules.spec.ts --include src/app/ui/testing/component-css.spec.ts --include src/app/ui/column-picker.spec.ts --include src/app/ui/control-bar.spec.ts --include src/app/ui/form-controls.spec.ts --include src/app/ui/toolbar.spec.ts --include src/app/ui/segmented.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/pagination.spec.ts
node frontend/scripts/ng-test.mjs frontend $(git diff --name-only HEAD -- 'frontend/src/**/*.component.scss' | sed -E 's#^frontend/##; s#\.([a-z-]+\.)?component\.scss$#.spec.ts#' | sort -u | while read -r s; do test -f "frontend/$s" && printf -- '--include %s ' "$s"; done)
python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
```

Expected: all PASS, 0 failed. The second line runs the own spec of every component whose `.component.scss` changed (a file without a spec is skipped). `spacing.spec.ts`'s "references no custom property that nothing defines" is the backstop: a missed `var(--control-radius)` fails there by name.

- [ ] **Step 7: Commit in two scoped commits**

```bash
git add $(git diff --name-only -- frontend/src | grep -v -e '_tokens.scss$' -e 'ui/primitives.spec.ts$' -e 'ui/tokens.spec.ts$')
git commit -m "refactor(ui): controls round with --panel-inner-radius, nested inside their panels (V252-17)"
git add frontend/src/styles/_tokens.scss tests/charts/resolved_tokens.json frontend/src/app/ui/primitives.spec.ts frontend/src/app/ui/tokens.spec.ts
git commit -m "feat(ui): retire --control-radius; 8px controls inside 14px/12px panels (v252 §2.1, V252-17)"
```

The first commit is green on its own: the token still exists, so nothing reads an undefined name; the second deletes it with its gates.

### Task V252-18: Panel chrome: phone edge-to-edge panels, header divider, nested corners, sticky check

**Model:** sonnet — two component stylesheets and their pinning specs, with every rule written out here; the judgement is reconciling the old v186 "ruled" assertions with the new divider.

**Files:**
- Modify (created by the V252-10 move script): `frontend/src/app/ui/layout.panel.component.scss` (the `sb-panel` styles)
- Modify (created by the V252-10 move script): `frontend/src/app/ui/panel-header.component.scss`
- Modify: `frontend/src/app/ui/layout.spec.ts`, `frontend/src/app/ui/elevation.spec.ts`
- Run, no edit expected: `frontend/src/app/ui/primitives.spec.ts` (its radius gate must accept the new corners unchanged; edit it only if it flags one, with the reason in the commit)

**Interfaces:**
- Consumes: `--panel-radius` 14px/12px, `--panel-inner-radius` 8px, `--space-8`, `--space-12`, `--panel-pad` 12px on phone (V252-16, V252-17); mixin `phone` (`_breakpoints.scss`, emits `@media (max-width: 639px)`); `componentCss`, `ruleBody` (`ui/testing/component-css.ts`); `allStyleSources` (`ui/testing/all-sources.ts`); `styleRules` (`ui/testing/style-rules.ts`).
- Produces: no new names. The `ruled` class binding in `layout.ts`'s template stays (no `.ts` change); the rule it used to switch on is now on every header.

Readings R-c and R-d in this part's header govern this task. In short: the divider is drawn under every `sb-panel` header and every `sb-panel-header`; the first content sits 12px under it (8px on phone); header padding and min-height stay, so two panels side by side keep one header height. On phone the panel bleeds over the workspace's 14px gutter with square bottom corners and no side borders; nested panels round all four corners at 8px; panels inside a drawer keep today's look (v254 owns drawers and sheets).

- [ ] **Step 1: Find the pins this task replaces**

```bash
git grep -n -E "header\.ruled|solid transparent|body\.tight|space-4" -- frontend/src/app/ui/layout.spec.ts
git grep -n -E "header\.ruled|solid transparent|\.tight" -- 'frontend/src/**/*.spec.ts' ':!frontend/src/app/ui/layout.spec.ts'
head -3 frontend/src/app/ui/layout.panel.component.scss frontend/src/app/ui/panel-header.component.scss
```

Expected: in `layout.spec.ts`, the cases `keeps a 1px header rule on every header, transparent unless ruled` (asserting `header.ruled` sets `border-bottom-color: var(--border)` and the base header is transparent) and `leaves a plain headed panel unruled and tightens its first gap` (asserting `.body.tight` at `var(--space-4)`). The second grep prints nothing; a hit elsewhere is updated in Step 5 the same way. The `head` shows whether each stylesheet already starts with `@use 'sb' as *;` (the move script added it only where it emitted an `@include`).

- [ ] **Step 2: Write the failing specs**

`frontend/src/app/ui/layout.spec.ts`: add `allStyleSources` (from `./testing/all-sources`), `ruleBody` (from `./testing/component-css`, next to `componentCss`) and `styleRules` (from `./testing/style-rules`) to the imports if missing, then append:

```ts
/* v252 §2.1: Sass's expanded output closes each top-level @media at column 0. */
const MEDIA_RE = /@media ([^{]+) \{([\s\S]*?)\n\}/g;
const mediaIn = (css: string, query: string) =>
  [...css.matchAll(MEDIA_RE)].filter((m) => m[1] === query).map((m) => m[2]).join('\n');
const outsideMedia = (css: string) => css.replace(MEDIA_RE, '');
const flat = (css: string) => css.replace(/\s+/g, ' ');

describe('v252 §2.1: panel chrome — header divider, nested corners, phone panels edge to edge', () => {
  const PANEL_CSS = componentCss('app/ui/layout.ts', 'sb-panel');
  const BASE = outsideMedia(PANEL_CSS);
  const PHONE = mediaIn(PANEL_CSS, '(max-width: 639px)');
  const HEADER_CSS = componentCss('app/ui/panel-header.ts');

  it('draws the 1px divider under every sb-panel header, ruled or not', () => {
    expect(ruleBody(BASE, 'header')).toContain('border-bottom: 1px solid var(--border);');
    expect(ruleBody(BASE, 'header')).not.toContain('transparent');
    expect(ruleBody(PANEL_CSS, 'header.ruled')).toBe('');
  });

  it('keeps one header height and padding, so two panels side by side still line up', () => {
    expect(ruleBody(BASE, 'header')).toContain('min-height: calc(var(--control-h) + 2 * var(--space-10) + 1px);');
    expect(ruleBody(BASE, 'header')).toContain('padding: var(--space-10) var(--panel-pad);');
  });

  it('starts a headed body 12px under the divider, 8px on phone', () => {
    expect(ruleBody(BASE, '.body.tight')).toBe('padding-top: var(--space-12);');
    expect(ruleBody(PHONE, '.body.tight')).toBe('padding-top: var(--space-8);');
  });

  it('rules every sb-panel-header and leaves 12px under it, 8px on phone (it adds 13px, 9px on phone)', () => {
    const header = ruleBody(outsideMedia(HEADER_CSS), 'header');
    expect(header).toContain('border-bottom: 1px solid var(--border);');
    expect(header).toContain('margin-bottom: var(--space-12);');
    expect(ruleBody(mediaIn(HEADER_CSS, '(max-width: 639px)'), 'header')).toBe('margin-bottom: var(--space-8);');
  });

  it('runs a phone panel edge to edge over the workspace gutter, rounding only its top corners', () => {
    expect(ruleBody(PHONE, ':host')).toBe('display: block; margin-inline: calc(-1 * var(--space-14));');
    expect(ruleBody(PHONE, '.panel')).toBe('border-inline-width: 0; border-radius: var(--panel-radius) var(--panel-radius) 0 0;');
  });

  it('bleeds exactly the gutter the shell gives a phone workspace', () => {
    const shell = componentCss('app/shell/shell.ts');
    expect(ruleBody(mediaIn(shell, '(max-width: 1439px)'), '.workspace')).toBe('padding: var(--space-14);');
    expect(ruleBody(mediaIn(shell, '(max-width: 639px)'), '.workspace')).toBe('');
  });

  it('keeps a 12px gutter in a flush phone body, so table text and focus rings clear the screen edge', () => {
    expect(ruleBody(PHONE, '.flush')).toBe('padding-inline: var(--space-12);');
  });

  it('rounds a nested panel 8px on all four corners and leaves a drawer\'s panels as they were', () => {
    const phone = flat(PHONE);
    expect(phone).toContain(':host-context(.panel) { margin-inline: 0; }');
    expect(phone).toContain(':host-context(.panel) .panel { border-inline-width: 1px; border-radius: var(--panel-inner-radius); }');
    expect(phone).toContain(':host-context(.drawer) { margin-inline: 0; }');
    expect(phone).toContain(':host-context(.drawer) .panel { border-inline-width: 1px; border-radius: var(--panel-radius); }');
    expect(phone.indexOf(':host-context(.panel) .panel')).toBeGreaterThan(phone.indexOf(':host-context(.drawer) .panel'));
  });

  it('leaves every sticky element on its current offset; sb-panel\'s header is not one of them', () => {
    const OFFSET_RE = /(?:^|;)\s*(top|left|bottom):\s*([^;]+)/;
    const sticky = allStyleSources().flatMap(({ name, source }) =>
      styleRules(name, source)
        .filter((rule) => /position:\s*sticky/.test(rule.body))
        .map((rule) => {
          const offset = OFFSET_RE.exec(rule.body);
          return `${name.replace(/\.component\.scss$/, '')} ${offset ? `${offset[1]}=${offset[2].trim()}` : 'none'}`;
        }));
    expect([...new Set(sticky)].sort()).toEqual([
      'app/shell/shell top=0',
      'app/shell/shell top=var(--topbar-h)',
      'app/ui/data-table/data-table left=0',
      'app/ui/data-table/data-table top=0',
      'app/ui/matrix left=0',
      'app/workspaces/analytics/tabs/runner-endings left=0',
      'app/workspaces/guide/guide top=var(--space-14)',
      'app/workspaces/system/settings-tab bottom=0',
    ]);
  });
});
```

The sticky list is today's (2026-11-26: `shell.css` `.rail`/`.topbar`/`.live-column`, `data-table` `thead th` and `.pin`, `matrix` `th[scope="row"]`, `runner-endings` `.scorecard .pin`, `guide` `.guide-rail`, `settings-tab` `.bar`). None sits under a panel header: `thead th` sticks to the top of the table's own scroll box, which starts below the divider. If `allStyleSources()` names files without the `app/` prefix, drop it from all eight strings; never edit an offset to make the case pass.

`frontend/src/app/ui/elevation.spec.ts`: add `componentCss` (from `./testing/component-css`) to the imports, then append:

```ts
/* v252 §2.1: an edge-to-edge phone panel changes its bleed, side borders and
 * corners, never its surface or depth: it stays the flat v195 panel. */
describe('v252 §2.1: phone panels stay flat', () => {
  const css = componentCss('app/ui/layout.ts', 'sb-panel');
  const phone = [...css.matchAll(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]).join('\n');

  it('has a phone block to check', () => {
    expect(phone).toContain('.panel');
  });

  it('casts no shadow and paints no new surface on phone', () => {
    expect(phone).not.toMatch(/box-shadow|background|--panel-bg|--panel-shadow|elevation/);
  });

  it('keeps the top and bottom borders, so stacked phone panels still read as surfaces', () => {
    expect(phone).not.toMatch(/border(-top|-bottom|-block)?(-width)?:\s*0\b/);
  });
});
```

- [ ] **Step 3: Run the specs to see them fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/layout.spec.ts --include src/app/ui/elevation.spec.ts`
Expected: FAIL — the divider, `.body.tight`, sb-panel-header, phone and nested-corner cases (no such rules yet), and `has a phone block to check`. The shell-gutter and sticky cases already pass (they pin the current tree).

- [ ] **Step 4: Write the rules**

`frontend/src/app/ui/layout.panel.component.scss` — first line `@use 'sb' as *;` if it is not already there. Then:

(a) In `header { … }`, `border-bottom: 1px solid transparent;` becomes `border-bottom: 1px solid var(--border);`. Delete the `header.ruled { border-bottom-color: var(--border); }` rule and replace its v186 D2 comment with:

```scss
/* v252 §2.1 (was v186 D2's rule-only-where-it-separates) -- every header
   carries its 1px --border divider. Padding and min-height did not move,
   so two panels side by side still share one header height. The ruled
   class stays on flush and divided headers for the specs that read it. */
```

(b) `.body.tight { padding-top: var(--space-4); }` becomes:

```scss
/* v252 §2.1 -- the first content sits 12px under the divider (8px on a
   phone, where every pixel of height counts). */
.body.tight {
  padding-top: var(--space-12);
  @include phone { padding-top: var(--space-8); }
}
```

(c) At the end of the file:

```scss
/* v252 §2.1 -- phone panels run edge to edge. The host bleeds over the
   workspace's 14px phone gutter (shell.component.scss, below-wide), the
   side borders drop and only the top corners round, so stacked panels read
   as full-width sheets. A flush body keeps a 12px gutter so table text and
   focus rings never touch the screen edge (overflow: hidden on .panel
   would clip a ring at the edge). A panel inside a drawer keeps its look
   (v254 owns drawers and sheets); a panel nested in a panel rounds all four
   corners at the inner radius. Nested comes last so it wins inside a
   drawer too. Inline bleed only: the vertical gap between panels is still
   the stack's --section-gap (spacing.spec.ts). */
@include phone {
  :host { display: block; margin-inline: calc(-1 * var(--space-14)); }
  .panel { border-inline-width: 0; border-radius: var(--panel-radius) var(--panel-radius) 0 0; }
  .flush { padding-inline: var(--space-12); }
  :host-context(.drawer) { margin-inline: 0; }
  :host-context(.drawer) .panel { border-inline-width: 1px; border-radius: var(--panel-radius); }
  :host-context(.panel) { margin-inline: 0; }
  :host-context(.panel) .panel { border-inline-width: 1px; border-radius: var(--panel-inner-radius); }
}
```

`frontend/src/app/ui/panel-header.component.scss` — first line `@use 'sb' as *;` if missing; in `header { … }` add after `min-height: var(--control-h);`:

```scss
  /* v252 §2.1 -- every panel header carries the 1px divider, with 12px
     under it (8px on a phone): 13px added, 9px on a phone. */
  border-bottom: 1px solid var(--border);
  margin-bottom: var(--space-12);
  @include phone { margin-bottom: var(--space-8); }
```

- [ ] **Step 5: Retire the superseded v186 assertions**

In `layout.spec.ts`:

- `it('keeps a 1px header rule on every header, transparent unless ruled')`: delete its `header.ruled` / `border-bottom-color` and `transparent` assertions; keep its `min-height` assertion and the DOM `classList` checks for `ruled`; rename it `it('keeps the ruled class on flush and divided headers; the divider itself is on every header (v252 §2.1)')`.
- `it('leaves a plain headed panel unruled and tightens its first gap')`: its `.body.tight` assertion becomes `toContain('padding-top: var(--space-12)')`; keep the DOM checks.

Any other spec Step 1 listed gets the same edit. Never delete a DOM assertion: the template did not change.

- [ ] **Step 6: Run the specs and the shared gates**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/layout.spec.ts --include src/app/ui/elevation.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/panel-header.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/vertical-centre.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts
npm --prefix frontend run build > logs/v252/build-v18.txt 2>&1; echo "build exit $?"
grep -n -i "budget\|exceeded" logs/v252/build-v18.txt
```

Expected: all PASS, 0 failed; `build exit 0` and no budget line for `layout` or `panel-header` (the 8 kB `anyComponentStyle` budget is never raised; group the `@include phone` blocks into one if a warning names either file).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/layout.panel.component.scss frontend/src/app/ui/panel-header.component.scss frontend/src/app/ui/layout.spec.ts frontend/src/app/ui/elevation.spec.ts
git commit -m "feat(ui): panel header divider, edge-to-edge phone panels, nested inner corners (v252 §2.1, V252-18)"
```

### Task V252-19: Part 2 acceptance: layout audit at five widths, new shots, partner side-by-side, flagged fix

**Model:** sonnet — runs existing tools (layout audit, the V252-2 screenshot tool, a one-off probe) and the documented release ritual; the judgement is triaging findings, and the partner makes the look call.

**Files:**
- Modify: `docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md` (`## Results (Part 2)`)
- Modify: `VERSION.json` (ui minor), `swingbot/admin/version_history.json` (regenerated)
- Modify only if Step 7 runs: the one flagged page's `.component.scss` and its spec
- Modify only if justified (Step 3): `frontend/scripts/layout-audit.allow.json`
- Artefacts (git-ignored): `logs/v252/audit-{graphite,navy}/` and `.txt`, `logs/v252/phone_panel_probe.py` (one-off), `logs/v252-shots/after-p2/`, `logs/v252-shots/compare-after-p1-after-p2.md`, `logs/v252-shots/review/index.html`

**Interfaces:**
- Consumes: V252-16..V252-18 on the branch; `node frontend/scripts/layout-audit.mjs [--base URL] [--widths …] [--out DIR] [--theme graphite|navy]` (exit 0 clean, 1 findings, 2 cannot run; logs itself in from `.env`); `scripts/dev/ui_screenshot_diff.py` `capture --label L --replay-har [--only ROUTE]`, `compare`, `review`, and `Shot`, `_prepare`, `load_plan`, `FROZEN`, `HEIGHT`, `SETTLE_MS`; the `after-p1` shots and the HAR set (V252-15).
- Produces: label `after-p2`; `logs/v252-shots/review/index.html` (the partner's side-by-side); `## Results (Part 2)`; the ui minor release.

Acceptance is §2.2: the audit reports no sideways scroll and no touch target under 44px at 390/820/1023/1024/1440; the phone panels meet §2.1's five checks; the partner signs off a before/after page covering every route at every width; any route the partner flags is fixed here (at most one page in this task, index Handoff 18).

- [ ] **Step 1: Preconditions**

```bash
git status --short
git log --oneline -6
ls logs/v252-shots/after-p1 | wc -l
ls logs/v252-shots/har | wc -l
```

Expected: a clean tree; the V252-16, V252-17 (two) and V252-18 commits on top; `after-p1` holds the V252-15 shot count; the HAR directory is non-empty. Missing `after-p1` or HAR: stop with `BLOCKED: V252-15 after-p1 shots or the HAR set missing` (they cannot be re-taken on the Part 2 tree).

- [ ] **Step 2: Serve the Part 2 tree locally from `.env`**

```bash
npm --prefix frontend run build > logs/v252/build-p2.txt 2>&1; echo "build exit $?"
grep -n -i "budget\|exceeded" logs/v252/build-p2.txt
rm -rf swingbot/admin/static/app && mkdir -p swingbot/admin/static/app
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Then start `python admin_ui.py` in the background (Bash `run_in_background`), exactly as V252-15 Step 2: it reads `.env`, whose `DATABASE_URL` is the shared `swing-db` replica (run `/replicate-prod-db` first if the container is down). Never `admin/admin`; never print `.env` values. Wait until it answers:

```bash
python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:1234/app/', timeout=10).status)"
```

Expected: `build exit 0`, no budget line (the 8 kB budget is never raised), then `200`.

- [ ] **Step 3: Layout audit at the five widths, both themes**

```bash
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,820,1023,1024,1440 --out logs/v252/audit-graphite > logs/v252/audit-graphite.txt 2>&1; echo "graphite exit $?"
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,820,1023,1024,1440 --theme navy --out logs/v252/audit-navy > logs/v252/audit-navy.txt 2>&1; echo "navy exit $?"
grep -h "^layout audit" logs/v252/audit-graphite.txt logs/v252/audit-navy.txt
```

Expected: both `exit 0`, each verdict line `… 0 unallowed, <k> allowed`. The audit checks touch targets at every width ≤ 1023, which is where the touch tokens apply by width; a coarse pointer at 1440 gets the same touch block (proven by `spacing-contexts.spec.ts`) and is covered by the `coarse` and `comfortable` shot variants in Step 4.

Exit 2 is a setup fault (login, theme, server): fix the setup and re-run, never skip the audit. Exit 1: read each unallowed finding in the `.txt` and its screenshot under the `--out` directory.

- `overflow`, `offscreen`, `clipped` or `tap` on an app control, label or row is a defect: it is fixed, never allow-listed (the allow-list's own `$comment` admits only canvas or third-party chart internals and browser-native parts). A finding on exactly one page is that page's fix in Step 7 (it then counts as the flagged page). Findings on two or more pages: stop with `BLOCKED: layout audit findings on <n> pages: <route:check ...>` so the controller can split a follow-up (index Handoff 18).
- A finding inside a canvas, a third-party chart or a browser-native part gets an `entries` row in `frontend/scripts/layout-audit.allow.json` with `route`, `width`, `check`, `selector` exactly as printed, a `reason` and today's `date`, committed with the results.

- [ ] **Step 4: Take the `after-p2` shots and build the side-by-side page**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label after-p2 --replay-har
python scripts/dev/ui_screenshot_diff.py compare --before after-p1 --after after-p2; echo "compare exit $?"
python scripts/dev/ui_screenshot_diff.py review --before after-p1 --after after-p2
grep -c "^| " logs/v252-shots/compare-after-p1-after-p2.md
```

Expected: the capture ends `100%` with no `cannot shoot` line (one is a selector Part 2 broke: treat it like an audit finding on that page); `compare exit 1` is expected, because Part 2 changes spacing and corners on purpose — its table lists the regions that moved; `review` prints `wrote …/logs/v252-shots/review/index.html`, one row per page shot (every route, every width, both themes, the coarse and comfortable 1440 variants, the states), `after-p1` beside `after-p2`.

- [ ] **Step 5: Probe the phone-panel acceptance checks (§2.1)**

Save as `logs/v252/phone_panel_probe.py` (one-off, never committed):

```python
"""v252 V252-19: the phone-panel acceptance checks (spec §2.1) at 390px, replayed
from the V252-2 HAR set with the clock frozen. One-off, never committed."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
from ui_screenshot_diff import FROZEN, HEIGHT, SETTLE_MS, Shot, _prepare, load_plan  # noqa: E402

BASE = "http://localhost:1234"
CHECK = """() => {
  const vw = innerWidth, out = [];
  const page = document.scrollingElement.scrollWidth;
  if (page > vw) out.push(`page scrolls sideways: ${page}px`);
  for (const panel of document.querySelectorAll('sb-panel > .panel')) {
    const host = panel.parentElement, cs = getComputedStyle(panel), r = panel.getBoundingClientRect();
    if (!r.width) continue;
    const label = (host.querySelector('h2')?.textContent ?? '(untitled)').trim().slice(0, 40);
    if (host.closest('.drawer')) continue;
    if (host.parentElement.closest('.panel')) {
      if (cs.borderTopLeftRadius !== '8px' || cs.borderBottomLeftRadius !== '8px')
        out.push(`${label}: nested corners ${cs.borderTopLeftRadius}/${cs.borderBottomLeftRadius}`);
      continue;
    }
    if (Math.round(r.left) !== 0 || Math.round(r.right) !== vw)
      out.push(`${label}: spans ${Math.round(r.left)}..${Math.round(r.right)}, not 0..${vw}`);
    if (cs.borderTopLeftRadius !== '12px' || cs.borderBottomLeftRadius !== '0px')
      out.push(`${label}: corners ${cs.borderTopLeftRadius}/${cs.borderBottomLeftRadius}`);
    for (const child of panel.querySelectorAll(':scope > .body > *')) {
      const c = child.getBoundingClientRect();
      if (c.width && (c.left < 11.5 || vw - c.right < 11.5))
        out.push(`${label}: <${child.tagName.toLowerCase()}> ${Math.round(Math.min(c.left, vw - c.right))}px from the edge`);
    }
    for (const el of panel.querySelectorAll('.body button, .body input, .body select, .body a[href]')) {
      const e = el.getBoundingClientRect();
      if (e.width && e.right <= r.right && (e.left - r.left < 3 || r.right - e.right < 3))
        out.push(`${label}: focus ring would clip on <${el.tagName.toLowerCase()}>`);
    }
  }
  return out;
}"""


def probe(browser, route: str) -> list[str]:
    ctx = browser.new_context(viewport={"width": 390, "height": HEIGHT}, service_workers="block")
    try:
        _prepare(ctx, Shot(route, 390, "graphite", "base", None), {}, BASE, False)
        page = ctx.new_page()
        page.clock.set_fixed_time(FROZEN)
        page.goto(f"{BASE}/app/{route}", wait_until="networkidle")
        page.wait_for_timeout(SETTLE_MS)
        return page.evaluate(CHECK)
    finally:
        ctx.close()


def main() -> int:
    from playwright.sync_api import sync_playwright
    problems = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for route in load_plan()["routes"]:
            found = probe(browser, route)
            problems += len(found)
            print(f"{route}: {'ok' if not found else '; '.join(found)}")
    print(f"{problems} problems on {len(load_plan()['routes'])} routes")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `python logs/v252/phone_panel_probe.py`
Expected: every route `ok`, last line `0 problems on <n> routes`, exit 0. The checks are §2.1's list: panels span 0..390 with 12px top corners and square bottom ones; body content keeps a 12px gutter; no focusable sits within 3px (the 2px ring plus its 1px offset) of a panel edge; nested panels round 8px all round; the page never scrolls sideways (a wide table scrolls in its own box). Drawers and sheets are skipped (v254). Problems on one page go to Step 7; on two or more pages, stop with `BLOCKED: phone-panel checks fail on <n> pages: <route: first problem ...>`.

- [ ] **Step 6: Hand over for the partner's side-by-side review (the task pauses here)**

Report to the controller and stop:

```
REVIEW-READY V252-19
review page: logs/v252-shots/review/index.html (after-p1 | after-p2, every route and width, both themes, coarse + comfortable at 1440, states)
audit: <graphite verdict line> / <navy verdict line>
phone probe: <last line>
changed regions: <row count from Step 4>
```

The controller asks the partner (AskUserQuestion, one question) to sign off or name one route and what is wrong, and resumes this task at Step 7 with the answer. Two or more flagged routes: the controller splits all but one into a follow-up (index Handoff 18) and resumes with that one. A flag that is a token value (the §2.1 numbers themselves) is a spec change, not a page fix: the controller takes it back to the partner.

- [ ] **Step 7: Only if a page is flagged: fix that one page**

1. Map the route to its page component (`git grep -n "path: '<route>'" -- frontend/src/app/app.routes.ts`, then the component's `.component.scss`). Touch only that page's own stylesheet; never a token value and never a shared `ui/` primitive (a shared change moves every page and is a follow-up).
2. Write the failing case first in that page's spec, pinning the fix through its compiled CSS: `ruleBody(componentCss('app/<page path>.ts'), '<selector>')` must `toContain('<the corrected declaration>;')`. Run it: `node frontend/scripts/ng-test.mjs frontend --include src/app/<page path>.spec.ts` — FAIL.
3. Make the fix in the `.component.scss` with tokens only (`var(--space-*)`, `var(--panel-inner-radius)`, …; the gates fail a raw px, media px or transition), run the spec again — PASS.
4. Rebuild and re-copy (Step 2), delete that route's directories under `logs/v252-shots/after-p2/`, re-capture with `--only <route>`, re-run the Step 3 audit and the Step 5 probe, and re-run `review`.
5. Commit on its own: `git add <the page's .component.scss> <its spec>` then `git commit -m "fix(ui): <route> <what was off> after the v252 refresh (V252-19)"`.
6. Hand back for the partner's look at that route (Step 6's report, naming the fix commit). Continue at Step 8 once signed off.

- [ ] **Step 8: Record the results in the spec**

Append to `docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md`, after `## Results (Part 1)`, with the lines from Steps 3-6 pasted in:

```markdown
## Results (Part 2)

Measured <date> on the worktree @ <sha>, served locally from `.env`, API
replayed from the V252-2 HAR recording with the clock frozen.

### Values shipped (V252-16..V252-18)

| Context | Cell pad y/x | Row | Panel pad | Section gap | Panel corner |
|---|---|---|---|---|---|
| Dense, fine pointer, ≥1024 | 6/10 | 28 | 16 | 24 | 14 |
| Comfortable, fine pointer, ≥1024 | 12/16 | 44 | 20 | 24 | 14 |
| Touch (coarse, or ≤1023) | 10/10 | 44 | 14 | 20 | 14 at ≥1024, 12 below |
| Phone ≤639 | 10/10 | 44 | 12 | 16 | 12, top corners only |

Controls inside panels round 8px (`--panel-inner-radius`; `--control-radius`
retired, pills unchanged). Every panel header carries a 1px `--border`
divider with 12px under it (8px on phone); header height unchanged. The eight
sticky sites keep their offsets (pinned in `layout.spec.ts`); none sits under
a panel header.

### Acceptance (§2.2)

- Layout audit, 390/820/1023/1024/1440: graphite `<verdict line>`; navy `<verdict line>`. Allow-list rows added: <none | route, check, reason>.
- Phone panels (§2.1 checks, 390px): `<probe last line>`.
- Shots: `after-p1` vs `after-p2`, <N> regions compared, <M> changed by design (coarse and comfortable variants at 1440 included); budget: no component over 8 kB.
- Partner side-by-side review (`logs/v252-shots/review/index.html`): signed off <date>. Flagged: <none | route, what, fix commit>.
```

```bash
git add docs/superpowers/specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md
git add frontend/scripts/layout-audit.allow.json 2>/dev/null || true
git commit -m "docs(v252): Part 2 results -- audit clean at five widths, phone panels pass, partner signed off (V252-19)"
```

- [ ] **Step 9: Release the ui minor**

The bump is its own commit and goes last (`working-conventions.md` § Versioning). Read the version from `VERSION.json` (V252-15 moved the patch), bump the minor and reset the patch, stamp it in UTC:

```bash
python -c "
import datetime, json, pathlib
p = pathlib.Path('VERSION.json'); v = json.loads(p.read_text(encoding='utf-8'))
major, minor, patch = map(int, v['ui'].split('.'))
v['ui'] = f'{major}.{minor + 1}.0'
v['ui_updated'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H-%M-%S')
p.write_text(json.dumps(v, indent=2) + '\n', encoding='utf-8'); print(v['ui'])"
git diff VERSION.json
git add VERSION.json
git commit -m "release(ui): <new ui> -- spacing and corner refresh: airy frame, dense data; nested corners; edge-to-edge phone panels (v252 Part 2)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): <new ui> -- spacing and corner refresh: airy frame, dense data; nested corners; edge-to-edge phone panels (v252 Part 2)"
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_versions.py
```

Expected: `git diff` shows exactly the `ui` and `ui_updated` lines (`bot` untouched); the matrix is regenerated after the bump commit, so its newest pair names that commit, never `uncommitted`; both test files PASS, 0 failed. `/close-out` then finds the Part 2 minor already applied and does not bump again.

- [ ] **Step 10: Stop the local instance and hand over**

Stop the background `admin_ui.py`. Keep `logs/v252-shots/` (v253-v255 reuse the tool and may compare against `after-p2`). `git status --short` is clean apart from git-ignored artefacts.

Report: the audit verdict lines, the probe line, the review sign-off and any flagged-page fix commit, and the new ui version. The controller merges Part 2 and deploys it as its own image, so it rolls back alone with `scripts/ops/rollback_to.sh` (spec § Rollback), then runs `/close-out`.

