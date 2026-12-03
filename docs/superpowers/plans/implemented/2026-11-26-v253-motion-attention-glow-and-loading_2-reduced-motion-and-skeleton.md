# v253 Part 2 — One reduced-motion block, plain duration tokens, `sb-load-bar` and the shimmering sized skeleton

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../../specs/implemented/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Index:** [2026-11-26-v253-motion-attention-glow-and-loading_0-index.md](2026-11-26-v253-motion-attention-glow-and-loading_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions all live there and bind every task below.

Tasks V253-5..V253-7. Run strictly in id order, after Part 1 (V253-4 merged:
`MotionService.animate`, no TS writer of `data-motion`). Every path below is
the **post-v252** form: `frontend/src/styles/_motion.scss`, `_tokens.scss`,
component styles in sibling `<base>.component.scss`, component style text read
in specs through `componentCss('app/…/x.ts')` (`ui/testing/component-css.ts`,
compiled by Sass, so one-line rules expand and `.4` reads `0.4`), partials
read as raw text with `readFileSync(join(process.cwd(), 'src/styles/…'))`.
Pre-v252 line numbers quoted below are hints: re-find them with `git grep -n`.
Frontend specs run with `node frontend/scripts/ng-test.mjs frontend --include <spec>`
(the `--include` path is relative to `frontend/`); Python tests with
`python scripts/dev/testrun.py file <test>`. No task runs the full suite.

# Phase 3 — Reduced motion and plain tokens

### Task V253-5: One `prefers-reduced-motion` block in `_motion.scss`; per-site fallbacks fold in; gates inverted

**Model:** sonnet — a CSS block from a fixed rule table plus two gate inversions; the one judgement (specificity) is pinned by the plan.

Split for size (SPLIT V253-5 -> V253-5b): this task **adds** the one block
and the gates that require it; V253-5b deletes the inert `[data-motion=…]`
rules, makes the `_motion.scss` durations plain and moves the satellite
gates. Both commits stay green: after V253-3 nothing writes `data-motion`, so
the old rules match nothing while they wait one task.

**Files:**
- Modify (v252 creates it): `frontend/src/styles/_motion.scss` (append the block at the end of the file)
- Modify: `frontend/src/app/ui/testing/style-rules.ts` + `style-rules.spec.ts` (`reducedMotionBlock`)
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (a new describe), `frontend/src/app/ui/motion-home.spec.ts` (the reduced-motion describe inverted)

The component `.component.scss` files the ledger names for this task
(`scan-progress`, `shell`, `data-table`, `chart-container`,
`status-indicator`, `status-cell`, `spinner`, `button`) hold **no**
`[data-motion=…]` rule: every fallback already lives in `_motion.scss`
(measured on `main` 8aa2e2b4). The one-block gate covers them; none is edited.

**Interfaces:**
- Consumes: V253-3 (nothing writes `data-motion`), V253-4 (`MotionService` reads `(prefers-reduced-motion: reduce)` through `REDUCED_MOTION_QUERY` in `ui/motion/motion.service.ts`).
- Produces: `reducedMotionBlock(css: string): string` in `ui/testing/style-rules.ts` (the body of the one `@media (prefers-reduced-motion: reduce)` block, comments stripped; throws when there are 0 or more than 1). Every selector in the block starts at `:root`. Later tasks add rules to it: V253-5b, V253-7, V253-10, V253-12, and later v256.

Rules for the fold (spec §1, Global Constraints, D1): movement goes, fades
and colour stay; spinners slow to 2.4s and never stop. Every rule in the block
starts at `:root` — `:root` weighs (0,1,0), exactly what the retired
`[data-motion=…]` attribute weighed, so `:root sb-async .skeleton-bar`
(0,2,1) still beats the component's emulated `.skeleton-bar[_ngcontent-…]`
(0,2,0). Without the prefix the fold would silently lose to every component
rule. Rules that carried `!important` keep it.

| Old rule(s) | In the block |
|---|---|
| Reduced: pop/drawer/sheet in → fade; drawer out → fade out | kept (`:root .sb-pop-in` …) |
| Reduced: draw-in none; skeleton bars none | kept |
| Reduced: button press no scale | kept |
| Off/Reduced/pending: tape frozen + `overflow-x: auto` | kept (`!important`) |
| Off: scan-progress `.fill` transition none, `.fill.sweeping` static at .4 | kept |
| Off: shell sidebar transition none; status-cell `.fill` transition none | kept |
| Off: route, data-table, chart-container spinners and `sb-spinner .ring` at 2.4s | kept, one rule each |
| Off/pending: every new class `animation: none`; backdrops none | dropped: under reduced motion they fade (above); backdrops keep their fade |
| Reduced/Off/pending: profile-menu `.halo` none | dropped: an opacity blink, kept |
| Off: scan-progress `.strip` none | dropped: an opacity fade-in, kept |
| Off: data-table `.blink` steady tint | dropped: a colour blink, kept |
| Off: status-indicator `.open`, status-cell `.dot` none | dropped: opacity pulses, kept |
| `[data-motion=off] { --motion-scale: 0; }` | V253-5b deletes it |

- [ ] **Step 1: Write the failing tests — the helper**

Append to `frontend/src/app/ui/testing/style-rules.spec.ts` (add
`reducedMotionBlock` to its `./style-rules` import):

```ts
describe('reducedMotionBlock (v253 §1)', () => {
  it('returns the body of the one block, comments stripped', () => {
    const css = `.a { b: c; }\n@media (prefers-reduced-motion: reduce) {\n  /* why */\n  :root .x { animation: none; }\n}\n.d { e: f; }`;
    expect(reducedMotionBlock(css).replace(/\s+/g, ' ').trim()).toBe(':root .x { animation: none; }');
  });

  it('reads nested braces to the matching close', () => {
    const css = '@media (prefers-reduced-motion: reduce) { :root .x { a: b; } :root .y { c: d; } }';
    expect(reducedMotionBlock(css)).toContain(':root .y { c: d; }');
  });

  it('accepts tight spacing', () => {
    expect(reducedMotionBlock('@media (prefers-reduced-motion:reduce){:root .x{a:b}}')).toBe(':root .x{a:b}');
  });

  it('throws on none', () => {
    expect(() => reducedMotionBlock('.a { b: c; }')).toThrow(/exactly one.*found 0/);
  });

  it('throws on two', () => {
    const one = '@media (prefers-reduced-motion: reduce) { :root .x { a: b; } }';
    expect(() => reducedMotionBlock(`${one}\n${one}`)).toThrow(/found 2/);
  });

  it('ignores a block that only a comment names', () => {
    expect(() => reducedMotionBlock('/* @media (prefers-reduced-motion: reduce) { } */')).toThrow(/found 0/);
  });

  it('throws on an unclosed block', () => {
    expect(() => reducedMotionBlock('@media (prefers-reduced-motion: reduce) { :root .x { a: b; }')).toThrow(/unclosed/);
  });
});
```

- [ ] **Step 2: Write the failing tests — the gates**

`frontend/src/app/ui/motion-css.spec.ts`: add
`import { compileScssFile } from './testing/compile-scss';` and
`import { reducedMotionBlock } from './testing/style-rules';`, then add this
describe at the end of the file (the old `[data-motion]` describes stay
until V253-5b):

```ts
/* Spec v253 §1, D1: the OS setting is the only switch. One block, every
 * selector at :root so it weighs what the retired attribute weighed. */
describe('the one reduced-motion block (v253 §1)', () => {
  const BLOCK = reducedMotionBlock(MOTION);
  const inBlock = (selector: string) => bodiesFor(BLOCK, selector);
  const touched = rules(BLOCK).flatMap(({ selector }) => splitList(selector));

  it('compiles: the Sass output still carries exactly one', () => {
    expect(() => reducedMotionBlock(compileScssFile('styles/_motion.scss'))).not.toThrow();
  });

  it('starts every selector at :root', () => {
    expect(touched.length).toBeGreaterThan(0);
    expect(touched.filter((selector) => !selector.startsWith(':root '))).toEqual([]);
  });

  it('turns the dialogs and sheets into a plain fade', () => {
    for (const cls of ['.sb-pop-in', '.sb-drawer-in', '.sb-sheet-in']) {
      expect(inBlock(`:root ${cls}`), cls).toContain('animation-name: sb-fade-in; animation-duration: var(--dur-base);');
    }
    expect(inBlock(':root .sb-drawer-out')).toContain('animation-name: sb-fade-out;');
  });

  it('draws no chart in and stills the skeleton bars', () => {
    for (const selector of [':root .sb-draw-in', ':root .sb-draw-in-radial', ':root sb-async .skeleton-cell::before', ':root sb-async .skeleton-bar']) {
      expect(inBlock(selector).join(' '), selector).toContain('animation: none;');
    }
  });

  it('stops the movement: press scale, tape, scan sweep, sidebar and bar widths', () => {
    expect(inBlock(':root button[sb-button]:not([disabled]):active')).toEqual(['transform: none;']);
    expect(inBlock(':root sb-tape .track')).toEqual(['animation: none !important;']);
    expect(inBlock(':root sb-tape .viewport')).toEqual(['overflow-x: auto !important;']);
    expect(inBlock(':root sb-scan-progress .fill')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-scan-progress .fill.sweeping')).toEqual([
      'animation: none !important; width: 100% !important; opacity: .4 !important;',
    ]);
    expect(inBlock(':root sb-shell .shell')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-shell .shell.overlay .sidebar')).toEqual(['transition: none !important;']);
    expect(inBlock(':root sb-status-cell .fill')).toEqual(['transition: none !important;']);
  });

  it('slows every spinner to 2.4s and stops none (a spinner is status)', () => {
    for (const spinner of ['sb-shell .route-loading-mark', 'sb-data-table .loading-spinner', 'sb-chart-container .spinner', 'sb-spinner .ring']) {
      expect(inBlock(`:root ${spinner}`), spinner).toEqual(['animation-duration: 2.4s !important;']);
    }
    expect(MOTION).not.toMatch(/(?:spinner|route-loading-mark|\.ring)[^{}]*\{[^}]*animation:\s*none/);
  });

  it('keeps fades and colour: flash, backdrop, strip fade-in, halo blink, pulses, row blink', () => {
    const KEPT = ['.flash-up', '.flash-down', 'dialog[open]::backdrop', 'sb-scan-progress .strip', 'sb-profile-menu .halo', 'sb-data-table .blink', 'sb-status-indicator .open', 'sb-status-cell .dot'];
    for (const kept of KEPT) expect(touched.filter((selector) => selector.endsWith(kept)), kept).toEqual([]);
  });
});
```

`frontend/src/app/ui/motion-home.spec.ts` — replace the whole
`describe('the OS reduced-motion setting (spec v168 D2)', …)` with
(V253-5b adds a third case):

```ts
/* Spec v253 D1 (inverts v168 D2): the OS setting is honoured, in CSS by one
 * block in the keyframe home, in TypeScript only by MotionService. */
describe('the OS reduced-motion setting (spec v253 D1)', () => {
  const MEDIA = /@media[^{;]*\(\s*prefers-reduced-motion\b/g;
  const QUERY = /\(\s*prefers-reduced-motion\b/;

  it('has exactly one @media block, in styles/_motion.scss', () => {
    const blocks = sourceFiles().flatMap(({ name, source }) => [...uncomment(source).matchAll(MEDIA)].map(() => name));
    expect(blocks).toEqual([KEYFRAME_HOME]);
  });

  it('is read in TypeScript only by MotionService', () => {
    const readers = sourceFiles()
      .filter(({ name, source }) => name.endsWith('.ts') && QUERY.test(uncomment(source)))
      .map(({ name }) => name);
    expect(readers).toEqual(['app/ui/motion/motion.service.ts']);
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/testing/style-rules.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts
```

Expected: FAIL — `reducedMotionBlock` is not exported, `_motion.scss` has no
block, and `motion-home` finds no `@media` block (its old case has been red
on `MotionService`'s query string since V253-4; this replaces it).

- [ ] **Step 4: Implement — the helper**

Append to `frontend/src/app/ui/testing/style-rules.ts` (`stripComments` is
already imported from `./all-sources`):

```ts
const REDUCED_MOTION_RE = /@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)\s*\{/g;

/**
 * The body of the ONE `@media (prefers-reduced-motion: reduce)` block in a
 * stylesheet, comments stripped (spec v253 §1: one block, in
 * styles/_motion.scss). Throws when there is none or more than one, so a gate
 * reading it fails loudly instead of passing on an empty string.
 */
export function reducedMotionBlock(css: string): string {
  const text = stripComments(css);
  const opens = [...text.matchAll(REDUCED_MOTION_RE)];
  if (opens.length !== 1) {
    throw new Error(`expected exactly one @media (prefers-reduced-motion: reduce) block, found ${opens.length}`);
  }
  const open = opens[0].index! + opens[0][0].length - 1;
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === '{') depth++;
    if (text[i] === '}' && --depth === 0) return text.slice(open + 1, i);
  }
  throw new Error('unclosed @media (prefers-reduced-motion: reduce) block');
}
```

- [ ] **Step 5: Implement — the block**

Append to the end of `frontend/src/styles/_motion.scss`:

```css
/* ===== OS reduced motion (spec v253 §1, D1) ================================
 * The one block. It replaces v168's Reduced, Off and pending rules and the
 * per-site Off fallbacks. Movement goes, fades and colour stay:
 *   dialogs, drawer, sheet   fade instead of scaling or sliding
 *   chart draw-in            none (a clip-path reveal)
 *   skeleton bars            still
 *   button press             no scale
 *   tape                     frozen, scrollable by hand
 *   scan strip sweep         a static bar at .4, still told apart
 *   sidebar and bar widths   snap
 *   spinners                 slow to 2.4s, never stop (status)
 * Kept on purpose: the cell flash, the backdrop fade, the scan strip's
 * fade-in, the bot-status halo blink, the status pulses and the
 * earnings-week row blink -- opacity and colour, not movement.
 * Every selector starts at :root, which weighs (0,1,0), so it still beats
 * a component's emulated `.x[_ngcontent-…]` when it names the host too.
 */
@media (prefers-reduced-motion: reduce) {
  :root .sb-pop-in,
  :root .sb-drawer-in,
  :root .sb-sheet-in {
    animation-name: sb-fade-in;
    animation-duration: var(--dur-base);
  }
  :root .sb-drawer-out { animation-name: sb-fade-out; }
  :root .sb-draw-in,
  :root .sb-draw-in-radial { animation: none; }
  :root sb-async .skeleton-cell::before,
  :root sb-async .skeleton-bar { animation: none; }
  :root button[sb-button]:not([disabled]):active { transform: none; }
  :root sb-tape .track { animation: none !important; }
  :root sb-tape .viewport { overflow-x: auto !important; }
  :root sb-scan-progress .fill { transition: none !important; }
  :root sb-scan-progress .fill.sweeping { animation: none !important; width: 100% !important; opacity: .4 !important; }
  :root sb-shell .shell,
  :root sb-shell .shell.overlay .sidebar { transition: none !important; }
  :root sb-status-cell .fill { transition: none !important; }
  :root sb-shell .route-loading-mark { animation-duration: 2.4s !important; }
  :root sb-data-table .loading-spinner { animation-duration: 2.4s !important; }
  :root sb-chart-container .spinner { animation-duration: 2.4s !important; }
  :root sb-spinner .ring { animation-duration: 2.4s !important; }
}
```

The comment already describes the end state: the rules it replaces stay
in the file, matching nothing, until V253-5b deletes them.

- [ ] **Step 6: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/testing/style-rules.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/tokens.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/spinner.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/stat-strip.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/scss-rules.spec.ts
```

Expected: PASS. The second run proves the additive block breaks no other
reader of `_motion.scss` (the old pins still find their old rules). The
browser check of the block runs in V253-5b, on the final file.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/testing/style-rules.ts frontend/src/app/ui/testing/style-rules.spec.ts
git commit -m "test(ui): reducedMotionBlock reads the one prefers-reduced-motion block (V253-5)"
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts frontend/src/app/ui/motion-home.spec.ts
git commit -m "feat(ui): one prefers-reduced-motion block in _motion.scss, gated (V253-5)"
```

### Task V253-5b: Delete the `[data-motion]` rules, plain `_motion.scss` durations, satellite gates and the browser check

**Model:** sonnet — deletions and pin moves against a block V253-5 already gated; the browser probe is a fixed script.

Second half of V253-5 (split for size). After it, `_motion.scss` writes no
`data-motion` and reads no `--motion-scale`, and no source under
`frontend/src/` names `data-motion`, comments included.

**Files:**
- Modify (v252 creates it): `frontend/src/styles/_motion.scss` (header comment, the scale rule, every `calc(Nms * var(--motion-scale))`, the press rule, and every `[data-motion…]`/`:is([data-motion…])` rule from `/* -- Reduced: no transform-based motion` down to the V253-5 block)
- Modify (v252 creates it): `frontend/src/styles/_tokens.scss` (comments only: the motion paragraph above `--dur-instant`, the one-line comment on the `--dur-*` block, the tier-3 motion comment)
- Modify: `frontend/src/app/ui/motion-css.spec.ts`, `ui/motion-home.spec.ts` (one case), `ui/tokens.spec.ts` (one case), `ui/button.spec.ts` (one case), `ui/spinner.spec.ts` (one case), `ui/scss-rules.spec.ts` (one sample line; `ui/testing/scss-rules.ts` only if `git grep -n "data-motion" frontend/src/app/ui/testing/scss-rules.ts` finds a literal there)
- Modify (comment only): `frontend/src/app/ui/data-table/data-table.ts` (the `.blink` comment that says `motion.css` falls it back under Off)

**Interfaces:**
- Consumes: V253-5 `reducedMotionBlock` and the block; V253-3/V253-4 (no writer or TS reader of `data-motion`).
- Produces: `_motion.scss` durations are plain (`1100ms`, `450ms`, `200ms`); no `data-motion` text under `frontend/src/` outside specs; untracked probe `logs/v253/reduced-motion-probe.mjs <base> <path> <selector>...` (V253-7 reuses it). `--motion-scale` is still declared in `_tokens.scss` and read by its `--dur-*` tokens and `async.component.scss`; V253-6 deletes it.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/motion-css.spec.ts`:

1. Replace the case `it('zeroes the scale only under Off', …)` with:

```ts
  it('writes no data-motion rule and reads no --motion-scale (v253 D1)', () => {
    expect(MOTION).not.toContain('data-motion');
    expect(MOTION).not.toContain('--motion-scale');
  });
```

2. In `refines the cell flash`, the two `bodiesFor` pins become
`'animation: sb-flash-up 1100ms var(--ease-out);'` and
`'animation: sb-flash-down 1100ms var(--ease-out);'`. In `fades and blurs the
dialog backdrops in`, the pin becomes
`'backdrop-filter: blur(2px); animation: sb-fade-in 200ms var(--ease-out) backwards;'`.

3. Delete the whole `describe('the mode rules for the new classes (v168 §1)', …)`
and the whole `describe('Off keeps every fallback (spec v168 §1)', …)`, and
the `NEW_CLASSES` constant. Move two of their cases, unchanged except as
noted, to the end of V253-5's `describe('the one reduced-motion block (v253 §1)', …)`:

```ts
  /* v195 §1.2: the ambient layer is gone (V195-4), and so is its drift. */
  it('has no ambient drift', () => {
    expect(rules(MOTION).filter(({ selector }) => selector.includes('.ambient'))).toEqual([]);
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-ambient-drift');
  });

  it('pulses the skeleton bars gently, opacity 0.5 to 0.9 and back (v186 D5)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-skeleton-pulse']).toBe('0%, 100% { opacity: 0.5; } 50% { opacity: 0.9; }');
  });
```

(The pulse case loses its `sb-shimmer` negative; V253-7 replaces the case.)

`frontend/src/app/ui/motion-home.spec.ts` — add this case to V253-5's
`describe('the OS reduced-motion setting (spec v253 D1)', …)`:

```ts
  it('leaves no data-motion anywhere, comments and index.html included', () => {
    expect(sourceFiles().filter(({ source }) => source.includes('data-motion')).map(({ name }) => name)).toEqual([]);
    expect(readFileSync(join(SRC, 'index.html'), 'utf8')).not.toContain('data-motion');
  });
```

`frontend/src/app/ui/tokens.spec.ts` — replace the case
`it('ignores the OS reduced-motion setting: no media block; motion.css carries the Off rules', …)`
and its comment with (import `reducedMotionBlock` from `./testing/style-rules`):

```ts
  /* Inverted again by v253 (spec D1): the OS setting is honoured, but only by
   * the one block in _motion.scss; the token file names it nowhere. */
  it('leaves reduced motion to the one block in _motion.scss', () => {
    expect(CSS).not.toContain('prefers-reduced-motion');
    expect(CSS).not.toContain('data-motion');
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    expect(() => reducedMotionBlock(motion)).not.toThrow();
  });
```

`frontend/src/app/ui/button.spec.ts` — replace
`it('does not scale the press under Motion = Reduced', …)` with:

```ts
  it('does not scale the press under OS reduced motion (v253 §1)', () => {
    expect(reducedMotionBlock(MOTION).replace(/\s+/g, ' ')).toContain(
      ':root button[sb-button]:not([disabled]):active { transform: none; }',
    );
    expect(MOTION).not.toContain('data-motion');
  });
```

`frontend/src/app/ui/spinner.spec.ts` — replace
`it('slows under Motion = Off but never stops (a spinner is status)', …)` with:

```ts
  it('slows under OS reduced motion but never stops (a spinner is status)', () => {
    expect(reducedMotionBlock(MOTION).replace(/\s+/g, ' ')).toContain(':root sb-spinner .ring { animation-duration: 2.4s !important; }');
    expect(MOTION).not.toContain('[data-motion=off] sb-spinner');
    expect(MOTION).not.toMatch(/sb-spinner[^{]*\{[^}]*animation:\s*none/);
  });
```

Both import `reducedMotionBlock` from `./testing/style-rules`.

`frontend/src/app/ui/scss-rules.spec.ts` — the sample homed line
`expect(rawTransitions('styles/_motion.scss', '[data-motion=off] * { transition: none !important; }')).toEqual([]);`
becomes:

```ts
    expect(rawTransitions('styles/_motion.scss', '@media (prefers-reduced-motion: reduce) {\n  :root sb-shell .shell { transition: none !important; }\n}')).toEqual([]);
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/spinner.spec.ts --include src/app/ui/scss-rules.spec.ts
```

Expected: FAIL — `_motion.scss` and `_tokens.scss` still carry
`data-motion` text and `calc(… * var(--motion-scale))` durations.
(`scss-rules.spec.ts` passes already: `_motion.scss` is a rule-2 home.)

- [ ] **Step 3: Implement — `_motion.scss`**

1. In the header comment, replace the two paragraphs from `The mode is the
data-motion attribute on <html>.` through `Motion control in the profile menu
is the switch, default On.` with:

```css
 * Spec v253 D1: there is no in-app Motion switch. Motion runs for everyone;
 * the OS "reduce motion" setting, read only by the block at the end of this
 * file (and by MotionService.animate for motion driven from TypeScript),
 * drops movement -- slides, scale, clip-path reveals, sweeps, size
 * transitions -- and keeps fades and colour: the cell flash, the backdrop
 * fade, the status pulses and blinks. Spinners slow to 2.4s, never stop.
```

and its `Specificity:` paragraph with:

```css
 * Specificity: every rule in the reduced-motion block starts at :root,
 * which weighs (0,1,0) -- what the retired mode attribute weighed -- so
 * `:root sb-async .skeleton-bar` (0,2,1) still beats a component's emulated
 * `.skeleton-bar[_ngcontent-…]` (0,2,0). Rules that fight a selector a
 * component qualifies twice keep !important.
```

and `Imported by styles.css right after tokens.css` with `Imported by
styles.scss right after _tokens.scss` if V252-4 did not already.

2. Delete the `/* -- the mode switch -- */` comment and
`[data-motion=off] { --motion-scale: 0; }`.

3. Every `calc(<N>ms * var(--motion-scale))` becomes `<N>ms` (the scale is a
constant 1 since V253-3, so behaviour is unchanged): `.flash-up`/`.flash-down`
1100ms, `.sb-pop-in`/`.sb-drawer-in`/`.sb-sheet-in` 450ms, `.sb-drawer-out`/
`.sb-fade-out` 200ms, the two `dialog[open]::backdrop` 200ms.

4. In the `/* -- press -- */` comment, `under Reduced it does not scale.`
becomes `under OS reduced motion it does not scale (the block at the end).`;
delete `[data-motion=reduced] button[sb-button]:not([disabled]):active { transform: none; }`.

5. Delete everything from `/* -- Reduced: no transform-based motion (spec §1)`
down to (not including) V253-5's `/* ===== OS reduced motion (spec v253 §1, D1)`
comment: the Reduced block, the Off/pending block and the whole `Off /
Reduced fallbacks for the pre-v168 motion sites` section.

Check: `git grep -n "data-motion\|motion-scale" frontend/src/styles/_motion.scss` prints nothing.

- [ ] **Step 4: Implement — `_tokens.scss` comments and the prose sweep**

CSS comments only: no `//`, and no `prefers-reduced-motion` or
`data-motion` text (both gated).

- In the motion paragraph above `--dur-instant`, replace `Every duration is
  multiplied by --motion-scale (tier 3): 1 normally, 0 under the shell's
  Motion = Off, which styles/motion.css sets.` and the whole `The OS
  reduced-motion setting is deliberately ignored (spec v168 D2)…` paragraph with:

```css
   * Spec v253 D1 (reverses v168 D2): there is no in-app Motion switch. The
   * OS "reduce motion" setting is honoured by one block in
   * styles/_motion.scss, which drops movement and keeps fades and colour.
   * Durations do not shrink under it; the block changes what animates.
```

- The comment `/* v168 §1: scaled by --motion-scale (tier 3, below), which is 1 and becomes 0 only under [data-motion=off] in styles/motion.css. */` becomes `/* Still read through --motion-scale, a constant 1; spec v253 §1.1 step 4 makes these plain values. */`.
- The tier-3 comment above `--motion-scale: 1;` becomes:

```css
  /* -- motion (spec v168 §1, v253 §1) -------------------------------------
   * --motion-scale is a constant 1: nothing sets it to 0 since v253 removed
   * the Off mode. It goes, and every --dur-* becomes a plain value, in
   * v253 §1.1 step 4. */
```

Prose sweep:
`git grep -n "data-motion\|Motion = Off\|Motion = Reduced" -- frontend/src ':!*.spec.ts'`.
Fix the comments it finds outside `ui/async.ts` (V253-7 rewrites that
docstring). Expected: the `data-table.ts` `.blink` comment, which becomes
`The earnings-week row blinks its warn tint; it is colour, not movement, so OS
reduced motion keeps it.` Re-run the grep: only `ui/async.ts` may remain, and
it names no `data-motion`.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/spinner.spec.ts --include src/app/ui/scss-rules.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/primitives.spec.ts --include src/app/ui/stat-strip.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/flash.spec.ts --include src/app/ui/data-table/data-table.spec.ts
```

Expected: PASS.

- [ ] **Step 6: Check the block in a browser at three widths**

jsdom has no `@media`, so the `:root` specificity claim is proved in
Chromium. Create the untracked probe `logs/v253/reduced-motion-probe.mjs`.
It opens the persistent profile `browse.mjs login` signs into, and holds
and prints no credentials:

```js
// logs/v253/reduced-motion-probe.mjs -- untracked. Run from the repo root:
//   node logs/v253/reduced-motion-probe.mjs <base> <path> <css selector>...
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const { chromium } = createRequire(join(process.cwd(), 'frontend/package.json'))('playwright');
const [base, path, ...selectors] = process.argv.slice(2);
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const context = await chromium.launchPersistentContext(PROFILE, { headless: true });
const page = context.pages()[0] ?? (await context.newPage());
for (const reducedMotion of ['no-preference', 'reduce']) {
  await page.emulateMedia({ reducedMotion });
  for (const width of [390, 820, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(`${base}${path}`, { waitUntil: 'load' });
    await page.waitForTimeout(1500);
    const facts = await page.evaluate((list) => list.map((s) => {
      const el = document.querySelector(s);
      if (!el) return `${s}: absent`;
      const cs = getComputedStyle(el);
      return `${s}: animation=${cs.animationName} ${cs.animationDuration} transition=${cs.transitionDuration} overflow-x=${cs.overflowX}`;
    }), selectors);
    const sideways = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    console.log(`${reducedMotion} @${width} sideways=${sideways}\n  ${facts.join('\n  ')}`);
  }
}
await context.close();
```

Against a local instance built from `.env` (signed in once with
`node frontend/scripts/browse.mjs login --base <local>`):

```bash
node logs/v253/reduced-motion-probe.mjs <local> /app/dashboard "sb-tape .track" "sb-tape .viewport" "sb-spinner .ring" "sb-status-indicator .open" > logs/v253/reduced-motion-5.txt
```

Expected in `logs/v253/reduced-motion-5.txt`, at 390, 820 and 1440:
`no-preference` shows `sb-tape-slide` on the track; `reduce` shows the track
`animation=none` and the viewport `overflow-x=auto` (the `:root` prefix beat
the component rule), any present spinner at `2.4s`, the status dot still
animating, and `sideways=false` everywhere. An element reported `absent` is
not a failure (no open position, no refetch at that moment).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/styles/_motion.scss frontend/src/styles/_tokens.scss frontend/src/app/ui/data-table/data-table.ts
git commit -m "refactor(ui): delete the data-motion rules; _motion.scss durations are plain (V253-5b)"
git add frontend/src/app/ui/motion-css.spec.ts frontend/src/app/ui/motion-home.spec.ts frontend/src/app/ui/tokens.spec.ts frontend/src/app/ui/button.spec.ts frontend/src/app/ui/spinner.spec.ts frontend/src/app/ui/scss-rules.spec.ts
git commit -m "test(ui): motion gates pin the reduced-motion block, no data-motion left (V253-5b)"
```

### Task V253-6: Plain duration tokens, `--dur-enter`/`--dur-glow`/`--stagger`, delete `--motion-scale`

**Model:** sonnet — token edits, a regenerated fixture and pin updates; no design choice left open.

Spec §1.1 step 4, last by design: `--motion-scale` goes once nothing reads it.
After V253-5b its only readers are the `--dur-*` tokens in `_tokens.scss`
and the skeleton animation in `async.component.scss`.

**Files:**
- Modify (v252 creates it): `frontend/src/styles/_tokens.scss` (the `--dur-*` block in tier 2 and its comments; the tier-3 motion block)
- Modify (v252 creates it): `frontend/src/app/ui/async.component.scss` (the skeleton bar's `animation`)
- Modify: `frontend/src/app/ui/tokens.spec.ts` (`REQUIRED`, the v168 motion describe, the v195 `DELETED` list and its 120ms case)
- Modify: `frontend/src/app/ui/async.spec.ts` (one pin)
- Modify (regenerated, never hand-edited — Handoff 12): `tests/charts/resolved_tokens.json`
- `tests/dev/test_dump_tokens.py` pins no motion value (`git grep -n "motion\|dur-" tests/dev/test_dump_tokens.py` is empty on `main`): re-run it, edit it only if that grep finds a pin by then.

**Interfaces:**
- Consumes: V253-5b (no `--motion-scale` in `_motion.scss`).
- Produces: tokens `--dur-instant: 90ms`, `--dur-ui: 120ms`, `--dur-base: 160ms`, `--dur-slow: 260ms`, `--dur-enter: 450ms`, `--dur-glow: 1600ms`, `--stagger: 60ms` (tier 2), `--dur-count: 900ms`, `--dur-draw: 1200ms` (tier 3); `resolveToken('--dur-enter') === '450ms'`; `--motion-scale` declared and read nowhere. V253-7 (shimmer), V253-12 (halo, `--dur-glow`) and v256 (`--dur-enter`, `--stagger`) read them.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/tokens.spec.ts` (`allStyleSources` joins the
`./testing/all-sources` import if the file lacks it):

1. In `REQUIRED`, replace the comment and `'--motion-scale',` line with:

```ts
  // v168 §1, motion (tier 3); v253 §1 deleted --motion-scale and re-added
  // --dur-enter (v195 had deleted it), with --dur-glow and --stagger
  '--dur-enter',
  '--dur-glow',
  '--stagger',
```

(keep `'--dur-count'`, `'--dur-draw'` and the two flash colours below it).

2. In `describe('v168 §1: motion tokens', …)`, replace its comment, its
`describe(` line, the `declared` helper, the `DURATIONS` table and the cases
`scales every duration by --motion-scale`, `declares the scale once, as 1,
in tier 3` and `reaches jsdom with the scale already resolved` with the
block below. The cases `puts every new v168 token inside the tier-3 block`,
`keeps both easings exactly as they were` and `gives the flash text its spec
values` stay, unchanged, after it, and the describe's closing `});` stays:

```ts
/**
 * v168 §1, v253 §1: the duration tokens. v168 multiplied every one by
 * --motion-scale so the in-app Off mode could zero them; v253 removed the
 * mode (the OS setting is honoured by one block in _motion.scss, which
 * changes what animates, not how long), so every duration is a plain value
 * and --motion-scale is gone. --dur-count and --dur-draw stay in tier 3
 * (amendment 9: dump_tokens.py reads every top-level :root).
 */
describe('v168 §1, v253 §1: motion tokens', () => {
  const declared = (source: string, name: string) =>
    source.match(new RegExp(`^\\s*${name}:\\s*([^;]+);`, 'm'))?.[1].replace(/\s+/g, ' ').trim();

  const DURATIONS: Record<string, string> = {
    '--dur-instant': '90ms',
    '--dur-ui': '120ms',
    '--dur-base': '160ms',
    '--dur-slow': '260ms',
    '--dur-enter': '450ms',
    '--dur-glow': '1600ms',
    '--stagger': '60ms',
    '--dur-count': '900ms',
    '--dur-draw': '1200ms',
  };

  it('declares every duration once, as a plain value', () => {
    for (const [name, ms] of Object.entries(DURATIONS)) {
      expect(declared(CSS, name), name).toBe(ms);
      expect([...CSS.matchAll(new RegExp(`^\\s*${name}:`, 'gm'))], name).toHaveLength(1);
    }
  });

  it('fits the 5-step stagger cap (300ms) inside the entrance (spec §1)', () => {
    const ms = (name: string) => Number(declared(CSS, name)!.replace('ms', ''));
    expect(5 * ms('--stagger')).toBe(300);
    expect(5 * ms('--stagger')).toBeLessThan(ms('--dur-enter'));
  });

  it('deletes --motion-scale: declared nowhere, read nowhere', () => {
    expect(CSS).not.toMatch(/^\s*--motion-scale:/m);
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes('--motion-scale'))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });

  it('reaches jsdom as plain values, and the scale not at all', () => {
    expect(resolveToken('--dur-base')).toBe('160ms');
    expect(resolveToken('--dur-enter')).toBe('450ms');
    expect(resolveToken('--dur-glow')).toBe('1600ms');
    expect(resolveToken('--stagger')).toBe('60ms');
    expect(() => resolveToken('--motion-scale')).toThrow(/not a token/);
  });
```

3. In `describe('v195 §1.2: decoration tokens deleted, 120ms transitions', …)`:
`DELETED` becomes `['--glow-ambient', '--glow-accent', '--panel-shadow-lift']`
(v253 re-adds `--dur-enter`; add `// --dur-enter came back in v253 §1.` above
it), and `times every UI transition at 120ms through --transition` becomes:

```ts
  it('times every UI transition at 120ms through --transition', () => {
    expect(CSS).toMatch(/^\s*--dur-ui:\s*120ms;/m);
    expect(CSS).toMatch(/^\s*--transition:\s*var\(--dur-ui\) var\(--ease-out\);/m);
    expect(resolveToken('--dur-ui')).toBe('120ms');
  });
```

`frontend/src/app/ui/async.spec.ts` — in `keeps each cell a table row tall
and moves the paint onto a thin bar (source text)`, the animation pin becomes
`expect(bar).toContain('animation: sb-skeleton-pulse 1800ms ease-in-out infinite;');`
and add `expect(bar).not.toContain('--motion-scale');` below it.

- [ ] **Step 2: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/tokens.spec.ts --include src/app/ui/async.spec.ts
```

Expected: FAIL — the durations are still `calc(… * var(--motion-scale))`,
the three new tokens are missing, `--motion-scale` is declared and read.

- [ ] **Step 3: Implement — `_tokens.scss`**

CSS-only syntax (v252): `/* */` comments, no `//`, no `$`, no nesting.

1. In the tier-2 motion paragraph above the `--dur-*` block, the duration
list becomes:

```css
   *   --dur-instant  hover, press, focus ring
   *   --dur-ui       v195 §1.2: the one UI transition (colour, opacity,
   *                  border), read through the --transition alias
   *   --dur-base     state change, value flash, bar easing, reduced-motion fades
   *   --dur-slow     layout: sidebar, panel reflow, tab pill slide
   *   --dur-enter    v253: page and panel entrance, tab content slide
   *   --dur-glow     v253: one attention halo pulse
   *   --stagger      v253: panel entrance step, at most 5 steps (300ms)
   *   --dur-count, --dur-draw (tier 3): count-up, draw-in
```

and V253-5b's one-line comment `/* Still read through --motion-scale, a
constant 1; spec v253 §1.1 step 4 makes these plain values. */` becomes
`/* Plain values (spec v253 §1.1 step 4). */`.

2. The four `--dur-*` declarations become, with the three new tokens right
after `--dur-slow` (the easings below stay):

```css
  --dur-instant: 90ms;
  --dur-ui: 120ms;
  --dur-base: 160ms;
  --dur-slow: 260ms;
  --dur-enter: 450ms;
  --dur-glow: 1600ms;
  --stagger: 60ms;
```

3. In tier 3, replace V253-5b's motion comment and the three lines
`--motion-scale: 1;`, `--dur-count: calc(900ms * var(--motion-scale));`,
`--dur-draw: calc(1200ms * var(--motion-scale));` with:

```css
  /* -- motion (spec v168 §1, v253 §1): plain values, like tier 2's. */
  --dur-count: 900ms;   /* first count-up */
  --dur-draw: 1200ms;   /* chart draw-in */
```

No comment in `_tokens.scss` names `--motion-scale` any more:
`git grep -n "motion-scale" frontend/src/styles` prints nothing.

- [ ] **Step 4: Implement — `async.component.scss`, then regenerate the fixture**

In `frontend/src/app/ui/async.component.scss`, the bar's
`animation: sb-skeleton-pulse calc(1800ms * var(--motion-scale)) ease-in-out infinite;`
becomes `animation: sb-skeleton-pulse 1800ms ease-in-out infinite;` (V253-7
replaces the pulse with the shimmer). Then:

```bash
git grep -n "motion-scale" -- frontend/src ':!*.spec.ts'
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
git diff --stat tests/charts/resolved_tokens.json
```

Expected: the grep prints nothing; `--check` exits 0; the fixture diff
changes `dur-base`, `dur-count`, `dur-draw`, `dur-instant`, `dur-slow`,
`dur-ui` to plain values, adds `dur-enter`, `dur-glow`, `stagger`, and drops
`motion-scale` — nothing else. Any other changed key is a stray edit: stop
and find it.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/tokens.spec.ts --include src/app/ui/async.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/scss-rules.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/count-up.spec.ts --include src/app/ui/motion/draw-in.spec.ts --include src/app/ui/flash.spec.ts
python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
```

Expected: PASS. `resolve-token.spec.ts` and `test_chart_theme.py` prove
both resolvers reproduce the regenerated fixture; `scss-rules.spec.ts`
proves `_tokens.scss` is still CSS-only.

No visible change at any width: every duration keeps its value (the scale
was a constant 1 since V253-3), so this task needs no browser check.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/styles/_tokens.scss frontend/src/app/ui/async.component.scss tests/charts/resolved_tokens.json
git commit -m "refactor(ui): plain duration tokens, --dur-enter/--dur-glow/--stagger, no --motion-scale (V253-6)"
git add frontend/src/app/ui/tokens.spec.ts frontend/src/app/ui/async.spec.ts
git commit -m "test(ui): pin plain durations and the deleted --motion-scale (V253-6)"
```

# Phase 4 — Loading primitives

### Task V253-7: `sb-load-bar`, shimmering shaped skeleton and the `size` input

**Model:** sonnet — one small component and an input on an existing one, with pure-function tests; the CSS is given.

**Files:**
- Create: `frontend/src/app/ui/load-bar.ts`, `frontend/src/app/ui/load-bar.component.scss`, `frontend/src/app/ui/load-bar.spec.ts`
- Modify: `frontend/src/app/ui/async.ts` (types, `skeletonSize`, `size` input, `sized`, template loading branch, class docstring), `frontend/src/app/ui/async.component.scss` (bar paint and animation, `.load-bar`), `frontend/src/app/ui/async.spec.ts`
- Modify (v252 creates it): `frontend/src/styles/_motion.scss` (`sb-skeleton-pulse` → `sb-shimmer`, add `sb-load-bar`; two rules in the reduced-motion block), `frontend/src/app/ui/motion-css.spec.ts`
- `ui/motion-home.spec.ts` names no keyframe (only the home file and the walk), so it is not edited; Step 5 runs it to prove `sb-load-bar` and `sb-shimmer` resolve.

**Interfaces:**
- Consumes: V253-5/5b (the block, `reducedMotionBlock`, plain `_motion.scss`), V253-6 (plain tokens; `async.component.scss` animation `1800ms`).
- Produces: `LoadBar` (`sb-load-bar`, `readonly label = input('Loading')`, host `role="progressbar"` + `aria-label`, no `aria-valuenow`, inner `span.seg`); `export interface SkeletonSize { rows?: number; cols?: number; n?: number }`; `export function skeletonSize(shape: SkeletonShape, size: SkeletonSize): Required<SkeletonSize>` (defaults rows 6, cols 4, n 4; a value that is not a finite number ≥ 1 falls back to the default; normalised to the drawn geometry: panel cols 1, figure rows 2 cols 1, tiles rows 1 cols n); `Async.size = input<SkeletonSize>({})`. Until V253-8 deletes them, `skeletonRows`/`skeletonCols` feed `rows`/`cols` when `size` leaves them unset. V253-8 consumes `size`; V253-10 puts `sb-load-bar` in the shell.

Design (spec §3, Handoff 20/21): the first load draws a 3px accent bar
along the top edge of the `sb-async` box (absolute, so the skeleton keeps
its geometry) plus the shaped skeleton, whose bars shimmer — a
`background-position` sweep of a muted highlight over the strong-rule
colour, 1.4s linear. Under OS reduced motion the bars are a static tint
(no animation, no highlight) and the bar a static full-width strip at .4.
No `color-mix(` (async.spec forbids it); the highlight is `--text-muted`,
softened by the bar's existing `opacity: 0.7`. On phone the tiles skeleton
already drops to two columns through `.sb-strip-fixed`, so `n` never
widens the page.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/ui/load-bar.spec.ts`:

```ts
import { TestBed } from '@angular/core/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { LoadBar } from './load-bar';
import { componentCss, ruleBody } from './testing/component-css';

@Component({ imports: [LoadBar], template: `<sb-load-bar [label]="label" />` })
class Host {
  label = 'Loading';
}

function mount(label?: string): HTMLElement {
  const f = TestBed.createComponent(Host);
  if (label !== undefined) f.componentInstance.label = label;
  f.detectChanges();
  return (f.nativeElement as HTMLElement).querySelector('sb-load-bar')!;
}

describe('LoadBar (v253 §3)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('is an indeterminate progressbar: a role and a label, no value', () => {
    const el = mount();
    expect(el.getAttribute('role')).toBe('progressbar');
    expect(el.getAttribute('aria-label')).toBe('Loading');
    expect(el.hasAttribute('aria-valuenow')).toBe(false);
  });

  it('says what is loading when told', () => {
    expect(mount('Loading trades').getAttribute('aria-label')).toBe('Loading trades');
  });

  it('draws one decorative segment', () => {
    const segs = mount().querySelectorAll('.seg');
    expect(segs).toHaveLength(1);
    expect(segs[0].getAttribute('aria-hidden')).toBe('true');
  });

  it('is 3px tall, clipped, accent, and sweeps on transform only', () => {
    const css = componentCss('app/ui/load-bar.ts');
    expect(ruleBody(css, ':host')).toContain('height: 3px;');
    expect(ruleBody(css, ':host')).toContain('overflow: hidden;');
    const seg = ruleBody(css, '.seg');
    expect(seg).toContain('background: var(--accent);');
    expect(seg).toContain('animation: sb-load-bar 1.2s var(--ease-out) infinite;');
    expect(seg).not.toMatch(/box-shadow|left:\s*\d|margin-left/);
  });
});
```

`frontend/src/app/ui/async.spec.ts`:

1. Import `skeletonSize` and `type SkeletonSize` from `./async`; in `Host`
add `[size]="size"` to the `<sb-async>` tag and `size: SkeletonSize = {};`
to the class.

2. In `draws tiles as label and value bars on the strip grid`, render
`render({ loading: true, shape: 'tiles', size: { n: 6 } })`; the strip-cols
pin becomes `toBe('6')` and the count pin
`expect(tiles.length).toBe(6); // size.n`.

3. In `keeps each cell a table row tall and moves the paint onto a thin bar
(source text)`, replace the animation pin (and V253-6's `--motion-scale`
negative) and the two closing negatives with:

```ts
    expect(bar).toContain('animation: sb-shimmer 1.4s linear infinite;');
    expect(bar).toContain('background-size: 200% 100%;');
    expect(bar).toContain('background-image: linear-gradient(90deg, transparent 35%, var(--text-muted) 50%, transparent 65%);');
    expect(sourceCss).not.toContain('sb-skeleton-pulse');
    expect(sourceCss).not.toContain('sb-pulse-soft');
```

(`sourceCss` is the compiled `componentCss('app/ui/async.ts')` V252-9
introduced; use the case's existing name for it.)

4. In `paints skeleton bars in the strong rule colour and mixes none`, the
pin becomes `expect(bar).toContain('background-color: var(--border-strong);');`.

5. Append:

```ts
describe('skeletonSize (v253 §3)', () => {
  it('defaults to 6 rows of 4 cells, and 4 tiles', () => {
    expect(skeletonSize('table', {})).toEqual({ rows: 6, cols: 4, n: 4 });
    expect(skeletonSize('tiles', {})).toEqual({ rows: 1, cols: 4, n: 4 });
  });

  it('keeps a table at the size it is given', () => {
    expect(skeletonSize('table', { rows: 3, cols: 7 })).toEqual({ rows: 3, cols: 7, n: 4 });
  });

  it('normalises each shape to what it draws', () => {
    expect(skeletonSize('panel', { rows: 5, cols: 9 })).toEqual({ rows: 5, cols: 1, n: 4 });
    expect(skeletonSize('figure', { rows: 9, cols: 9 })).toEqual({ rows: 2, cols: 1, n: 4 });
    expect(skeletonSize('tiles', { rows: 3, cols: 2, n: 7 })).toEqual({ rows: 1, cols: 7, n: 7 });
  });

  it('falls back on zero, negative, fractional-below-one and non-finite values', () => {
    expect(skeletonSize('table', { rows: 0, cols: -2, n: Number.NaN })).toEqual({ rows: 6, cols: 4, n: 4 });
    expect(skeletonSize('table', { rows: 0.5, cols: Number.POSITIVE_INFINITY })).toEqual({ rows: 6, cols: 4, n: 4 });
  });

  it('floors a fractional size', () => {
    expect(skeletonSize('table', { rows: 2.9, cols: 3.2 })).toEqual({ rows: 2, cols: 3, n: 4 });
  });
});

describe('Async first load: top bar and size (v253 §3)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('draws the top bar over the skeleton for every shape', () => {
    for (const shape of ['table', 'panel', 'figure', 'tiles'] as const) {
      const { el } = render({ loading: true, shape });
      const bar = el.querySelector('sb-async > sb-load-bar.load-bar');
      expect(bar, shape).not.toBeNull();
      expect(bar!.getAttribute('role'), shape).toBe('progressbar');
      expect(el.querySelector('.skeleton'), shape).not.toBeNull();
    }
  });

  it('draws no top bar with content, an error or an empty state', () => {
    for (const patch of [{}, { error: 'Request failed' }, { empty: true }]) {
      expect(render(patch).el.querySelector('sb-load-bar'), JSON.stringify(patch)).toBeNull();
    }
  });

  it('sizes a table skeleton from size, over the legacy inputs', () => {
    const { el } = render({ loading: true, size: { rows: 5, cols: 3 } });
    const rows = el.querySelectorAll('.skeleton-row');
    expect(rows.length).toBe(5);
    expect(rows[0].querySelectorAll('.skeleton-cell').length).toBe(3);
  });

  it('keeps the legacy rows and cols when size leaves them unset', () => {
    const { el } = render({ loading: true, size: { cols: 3 } });
    expect(el.querySelectorAll('.skeleton-row').length).toBe(3); // skeletonRows 3
    expect(el.querySelectorAll('.skeleton-row')[0].querySelectorAll('.skeleton-cell').length).toBe(3);
  });

  it('draws n tiles, 4 by default', () => {
    const { el } = render({ loading: true, shape: 'tiles' });
    const grid = el.querySelector('.sb-strip-grid') as HTMLElement;
    expect(grid.querySelectorAll('.skeleton-tile').length).toBe(4);
    expect(grid.style.getPropertyValue('--strip-cols')).toBe('4');
  });
});
```

`frontend/src/app/ui/motion-css.spec.ts`:

1. In `KEYFRAMES`, replace `// new (v186 D5): the skeleton's quiet pulse replaced sb-shimmer`
and `'sb-skeleton-pulse',` with:

```ts
  // v253 §3: the skeleton shimmers again (a background-position sweep), and the top load bar
  'sb-shimmer', 'sb-load-bar',
```

2. In V253-5's reduced-motion describe, replace the case
`pulses the skeleton bars gently, opacity 0.5 to 0.9 and back (v186 D5)` with:

```ts
  it('sweeps the skeleton by background-position and the load bar by transform (v253 §3)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-skeleton-pulse']).toBeUndefined();
    expect(body['sb-shimmer']).toBe('from { background-position: 100% 0; } to { background-position: 0 0; }');
    expect(body['sb-load-bar']).toBe('from { transform: translateX(-100%); } to { transform: translateX(300%); }');
  });

  it('rests the skeleton as a static tint and the load bar as a static strip', () => {
    expect(inBlock(':root sb-async .skeleton-bar')).toEqual(['animation: none; background-image: none;']);
    expect(inBlock(':root sb-async .skeleton-cell::before')).toEqual(['animation: none; background-image: none;']);
    expect(inBlock(':root sb-load-bar .seg')).toEqual(['animation: none; transform: none; width: 100%; opacity: .4;']);
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/load-bar.spec.ts --include src/app/ui/async.spec.ts --include src/app/ui/motion-css.spec.ts
```

Expected: FAIL — `./load-bar` does not exist, `skeletonSize` is not
exported, `sb-shimmer`/`sb-load-bar` are not defined.

- [ ] **Step 3: Implement — `sb-load-bar`**

Create `frontend/src/app/ui/load-bar.ts`:

```ts
import { ChangeDetectionStrategy, Component, input } from '@angular/core';

/**
 * The 3px indeterminate top bar (spec v253 §3): sb-async's first load and,
 * from V253-10, the shell's route change. One accent segment sweeps a
 * clipped track on transform only; under OS reduced motion it rests as a
 * static full-width strip at .4 (styles/_motion.scss). Indeterminate, so
 * role="progressbar" with a label and no aria-valuenow.
 */
@Component({
  selector: 'sb-load-bar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { role: 'progressbar', '[attr.aria-label]': 'label()' },
  template: `<span class="seg" aria-hidden="true"></span>`,
  styleUrl: './load-bar.component.scss',
})
export class LoadBar {
  readonly label = input('Loading');
}
```

Create `frontend/src/app/ui/load-bar.component.scss`:

```scss
:host {
  display: block;
  position: relative;
  height: 3px;
  overflow: hidden;
  pointer-events: none;
}

/* A third of the track, swept from off the left edge to off the right
   (sb-load-bar in styles/_motion.scss); the drop-shadow is the soft glow. */
.seg {
  position: absolute;
  inset: 0 auto 0 0;
  width: 35%;
  background: var(--accent);
  filter: drop-shadow(0 0 3px var(--accent));
  animation: sb-load-bar 1.2s var(--ease-out) infinite;
}
```

- [ ] **Step 4: Implement — `sb-async`, the keyframes and the block**

In `frontend/src/app/ui/async.ts`:

1. Below `export type GridShape …` add:

```ts
/** The skeleton's size (v253 §3): rows and cols for a table, n for tiles. */
export interface SkeletonSize {
  rows?: number;
  cols?: number;
  n?: number;
}

const DEFAULT_SIZE: Required<SkeletonSize> = { rows: 6, cols: 4, n: 4 };

/** A whole count >= 1, or the fallback. */
const whole = (value: number | undefined, fallback: number) =>
  value !== undefined && Number.isFinite(value) && value >= 1 ? Math.floor(value) : fallback;

/** What each shape draws, so the returned size is the geometry on screen. */
const SIZE_RULES: Record<SkeletonShape, (size: Required<SkeletonSize>) => Required<SkeletonSize>> = {
  table: (size) => size,
  panel: (size) => ({ ...size, cols: 1 }),
  figure: (size) => ({ ...size, rows: 2, cols: 1 }),
  tiles: (size) => ({ ...size, rows: 1, cols: size.n }),
};

export function skeletonSize(shape: SkeletonShape, size: SkeletonSize): Required<SkeletonSize> {
  return SIZE_RULES[shape]({
    rows: whole(size.rows, DEFAULT_SIZE.rows),
    cols: whole(size.cols, DEFAULT_SIZE.cols),
    n: whole(size.n, DEFAULT_SIZE.n),
  });
}
```

2. `imports: [EmptyStateComponent]` becomes `imports: [EmptyStateComponent, LoadBar]`
(`import { LoadBar } from './load-bar';`).

3. In the template, the loading branch's first line becomes
`<sb-load-bar class="load-bar" />`, right after `} @else if (loading()) {`
and before `@if (shape() === 'tiles') {`; the tiles grid's
`[style.--strip-cols]="skeletonCols()"` becomes `[style.--strip-cols]="sized().cols"`.

4. In the class, below `shape`:

```ts
  /** The skeleton's size (v253 §3). A key left unset falls back to
   *  skeletonRows / skeletonCols until V253-8 deletes them. */
  readonly size = input<SkeletonSize>({});

  protected readonly sized = computed(() => {
    const size = this.size();
    return skeletonSize(this.shape(), {
      rows: size.rows ?? this.skeletonRows(),
      cols: size.cols ?? this.skeletonCols(),
      n: size.n,
    });
  });
```

and `grid`/`tiles` become:

```ts
  protected readonly grid = computed(() => {
    const shape = this.shape();
    return shape === 'tiles' ? [] : skeletonGrid(shape, this.sized().rows, this.sized().cols);
  });

  /** 'tiles': n tiles on the strip grid (v253 §3). */
  protected readonly tiles = computed(() => Array.from({ length: this.sized().n }, (_, i) => i));
```

5. In the class docstring, replace `thin bars pulsing quietly mark it as
loading (spec v186 D5, after v168 §3 #4's shimmer), still under Motion =
Reduced or Off (styles/motion.css).` with `thin bars shimmer under a 3px top
bar (sb-load-bar) to mark it as loading (spec v253 §3); under OS reduced
motion the bars rest as a static tint and the bar as a still strip
(styles/_motion.scss).`

In `frontend/src/app/ui/async.component.scss`, the `.skeleton-cell::before,
.skeleton-bar` rule's `background: var(--border-strong);` and `animation: …`
lines become the five below, and the comment above the rule becomes
`/* One quiet bar: a shimmer swept by background-position only, so no layout
or neighbour paint. Under OS reduced motion styles/_motion.scss drops the
sweep and the bar rests as a static tint. */`:

```scss
  background-color: var(--border-strong);
  background-image: linear-gradient(90deg, transparent 35%, var(--text-muted) 50%, transparent 65%);
  background-size: 200% 100%;
  background-repeat: no-repeat;
  animation: sb-shimmer 1.4s linear infinite;
```

and below `:host { … }` add:

```scss
/* The first-load top bar rides the box's top edge; the skeleton keeps its geometry. */
.load-bar { position: absolute; inset: 0 0 auto; z-index: 1; }
```

Budget (Handoff 24) — the compiled size stays under 8kB:

```bash
node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles frontend/src/app/ui/async.component.scss | wc -c
```

Expected: < 8192 bytes; note the number in the commit body.

In `frontend/src/styles/_motion.scss`:
- Replace `@keyframes sb-skeleton-pulse { … }` and its comment with:

```css
@keyframes sb-shimmer { from { background-position: 100% 0; } to { background-position: 0 0; } }        /* sb-async skeleton bars (v253 §3) */
@keyframes sb-load-bar { from { transform: translateX(-100%); } to { transform: translateX(300%); } }  /* sb-load-bar segment (v253 §3) */
```

- In the reduced-motion block, the skeleton rule becomes
`:root sb-async .skeleton-cell::before,` / `:root sb-async .skeleton-bar { animation: none; background-image: none; }`;
add `:root sb-load-bar .seg { animation: none; transform: none; width: 100%; opacity: .4; }`
below it; in the block's comment, `skeleton bars            still` becomes
`skeleton bars            a static tint, no sweep` and add the line
`  load bar                 a still strip at .4, still told apart`.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/load-bar.spec.ts --include src/app/ui/async.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/async-coverage.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/scss-rules.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts
```

Expected: PASS. `git grep -n "Motion = \(Off\|Reduced\)\|data-motion" -- frontend/src ':!*.spec.ts'`
now prints nothing.

- [ ] **Step 6: Check the first load at three widths**

Against a local instance built from `.env` (signed in once with
`node frontend/scripts/browse.mjs login --base <local>`), the gallery's
`sb-async` demo holds the loading state on click:

```bash
node frontend/scripts/browse.mjs shots --base <local> --out logs/v253/shots-7 --path /ui --widths 1440,820,390 --click 'button:text-is("loading")'
```

Expected: at each width the demo panel shows the 3px accent bar on its top
edge over a 3×4 skeleton whose bars carry a highlight (motion is caught
mid-sweep), no sideways scroll, and the panel height unchanged from the
`content` state. Then teach the V253-5b probe to click first — in
`logs/v253/reduced-motion-probe.mjs`, before `const facts`, add:

```js
    for (const s of selectors.filter((x) => x.startsWith('click:'))) await page.click(s.slice(6)).catch(() => {});
    await page.waitForTimeout(300);
```

and read only `selectors.filter((x) => !x.startsWith('click:'))` in the
`page.evaluate` call. Run:

```bash
node logs/v253/reduced-motion-probe.mjs <local> /app/ui 'click:button:text-is("loading")' "sb-async .skeleton-bar" "sb-load-bar .seg" > logs/v253/reduced-motion-7.txt
```

Expected at 390, 820 and 1440: `no-preference` → bar `animation=sb-shimmer
1.4s`, segment `sb-load-bar 1.2s`; `reduce` → both `animation=none`;
`sideways=false` everywhere.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/load-bar.ts frontend/src/app/ui/load-bar.component.scss frontend/src/app/ui/load-bar.spec.ts
git commit -m "feat(ui): sb-load-bar, the 3px indeterminate top bar (V253-7)"
git add frontend/src/app/ui/async.ts frontend/src/app/ui/async.component.scss frontend/src/app/ui/async.spec.ts frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): sb-async first load: top bar, shimmering skeleton, size input (V253-7)"
```

