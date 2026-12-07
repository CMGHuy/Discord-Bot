# v256 plan, part 3: list motion

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-27-v256-page-tab-and-list-transitions-design.md](../../specs/implemented/2026-11-27-v256-page-tab-and-list-transitions-design.md)
**Index:** [2026-11-27-v256-page-tab-and-list-transitions_0-index.md](2026-11-27-v256-page-tab-and-list-transitions_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the Handoff decisions apply to every task here (Handoff 1 and 5-8 are this part's).

All paths are relative to the plan's worktree root; run every command from there, never `cd` into a sub-folder first. The local browser instance used by the width checks is the one part 1's header describes (`/replicate-prod-db`, `npm --prefix frontend run build`, copy `frontend/dist/frontend/browser/.` over `swingbot/admin/static/app`, `python admin_ui.py`, `node frontend/scripts/browse.mjs login --base http://localhost:1234`, which loads `.env`'s credentials itself; never print them).

## How list motion fits together

- **V256-11** puts every rule in `frontend/src/styles/_motion.scss`: `sb-row-in` (a 6px slide down plus a fade, transform and opacity), `sb-row-tint` (a mint gradient swept away by `background-position`, Handoff 1) and `sb-row-out` (the one `grid-template-rows` keyframe, named in `COLLAPSE_KEYFRAMES`). A new row carries `.row-enter`; a leaving row carries `.row-leave`, and its content sits inside a fold wrapper that collapses.
- **V256-12** writes the DOM side as plain functions in `ui/data-table/row-motion.ts`: the live-only key diff, `playRowEnter`, `foldForLeave` and `playRowLeave` (built on v168's `playExit`).
- **V256-13** wires them into `sb-data-table` behind `rowMotion` (default off) with Angular 21's `(animate.enter)` / `(animate.leave)` callbacks; **V256-14** opts in the five live tables; **V256-15** adds the gallery demo that V256-17's audit clicks.

**One refinement of Handoff 7, found while writing V256-11/12 (part-internal; no later part consumes it):** the fold is three elements, `div.row-fold > div.row-fold-inner > div.row-fold-pad`, not two. A `grid-template-rows: 0fr` track only reaches 0 when its grid item has no padding and no `min-height` (both feed the track's minimum), so the item `.row-fold-inner` is `min-height: 0; overflow: hidden` and the measured padding plus the cell's vertical slack go on the innermost `.row-fold-pad`. With Handoff 7's two elements the row would stop shrinking at its padding height and then snap out.

Test timing, as in parts 1 and 2: settle with `fixture.detectChanges(); TestBed.tick();`, never `await fixture.whenStable()`. `(animate.enter)` / `(animate.leave)` callbacks run in TestBed only under `TestBed.configureTestingModule({ animationsEnabled: true, ... })`; jsdom never fires `animationend`, so a leave ends on `playExit`'s `EXIT_FALLBACK_MS` (300ms) fallback under fake timers.

# Phase 3: List motion

### Task V256-11: Row motion CSS: `sb-row-in`, `sb-row-tint`, `sb-row-out`, collapse gate, no-`will-change` gate

**Model:** sonnet -- global CSS and source-text gates with exact pins; the one judgement (how the tint and the halo share a row) is settled below.

**Files:**
- Modify (created by V252-4): `frontend/src/styles/_motion.scss` (three keyframes, `.row-enter`, `li.row-enter.att-halo`, `.row-leave`, the leaving-cell reset, `.row-fold`, `.row-fold-inner`, `.row-fold-pad`, the chip margin, two reduced-motion lines and their comment lines)
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (`KEYFRAMES` gains three names, `COLLAPSE_KEYFRAMES = ['sb-row-out']`, two new `describe` blocks)

**Interfaces:**
- Consumes: V256-2's `motion-css.spec.ts` state (`KEYFRAMES` ends with `'sb-slide-from-left', 'sb-slide-from-right'`); helpers `MOTION`, `read`, `rules`, `bodiesFor`, `keyframeList`, `reducedMotionBlock`; v253's `COLLAPSE_KEYFRAMES: string[] = []` and its gate `expect(animating('grid-template-rows').sort()).toEqual(COLLAPSE_KEYFRAMES)`; v253's `.att-halo:not(tr) { animation: sb-att-halo ... }` rule and its reduced line `:root .att-halo:not(tr), :root tr.att-halo > td { animation: none; box-shadow: ... }`; v253's `li.att > .att-chip { margin: ... }`. Tokens `--pos`, `--dur-slow` (260ms), `--ease-out`, `--space-8`, `--space-10`.
- Produces (ledger): keyframes `sb-row-in`, `sb-row-tint`, `sb-row-out`; classes `row-enter` (600ms tint), `row-leave`, `row-fold`, `row-fold-inner`. Part-internal for V256-12: class `row-fold-pad` (the part header's refinement of Handoff 7).

What the rules do:
- **Insert.** `.row-enter` sits on the `<tr class="row">` or `<li class="compact-row">` itself, never on a `td`, so it never overrides v253's `tr.att-halo > td { animation }` (Handoff 1). It runs two animations: `sb-row-in` (from `translateY(-6px)` and transparent, `--dur-slow`) and `sb-row-tint`, which sweeps a half-mint, half-transparent gradient (`background-size: 100% 200%`) from showing its mint half to showing its transparent half over 600ms. Only `background-position` moves, so v253's compositor gate passes unchanged. The resting `background-position: 0 100%` is the transparent half, so nothing changes when the class comes off.
- **Halo plus insert.** v253 gives a compact card with a cue `.att-halo:not(tr) { animation: sb-att-halo ... }`, specificity (0,1,1), which would beat `.row-enter` (0,1,0) and drop the slide and the tint. `li.row-enter.att-halo` (0,2,1) lists all three animations; the halo value is copied from v253's rule, never retyped. A table row's halo is on its `td`s, so it needs nothing.
- **Remove.** `.row-leave` goes on the leaving `tr`/`li` (V256-12's `playRowLeave`). It runs `sb-row-out` on the row (only its opacity applies there; this is also the `animationend` `playExit` waits for) and on every `.row-fold` inside it, where `grid-template-rows: 1fr -> 0fr` closes the height. `.row-fold-inner` is `min-height: 0; overflow: hidden`, the condition for a `0fr` track to reach 0; `.row-fold-pad` holds the measured padding (V256-12). The cells' own padding and `height: var(--row-h)` are reset with `!important`, because the component's emulated `tbody tr.row > td[_ngcontent-…]` rules would otherwise win, and with them the row could not shrink. The cell's 1px bottom border stays until removal (border widths cannot animate): accepted.
- **Reduced motion.** The row appears without the slide and the tint stays (spec §2). A removal never folds: V256-13 calls `done()` at once when `MotionService.animate()` is false, so the block needs no `row-leave` line (a CSS `animation: none` there would only make the row linger until `playExit`'s 300ms fallback).

Accepted, not fixed here: a row whose call-site `rowClass` already sets an `animation` (Watchlist's imminent-date blink) keeps its own animation, because the component's emulated selector outranks `.row-enter`; `.row:hover { background: ... }` replaces the tint while the pointer rests on a new row; opaque pinned cells on a phone hide the tint in that cell (Handoff 1).

- [ ] **Step 1: Read the v253 rules this task builds on**

```bash
git grep -n -A3 "^\.att-halo:not(tr)\|li\.att > \.att-chip\|COLLAPSE_KEYFRAMES" -- frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
```

Expected: the `.att-halo:not(tr)` rule with one `animation:` declaration, the `li.att > .att-chip` margin, and `const COLLAPSE_KEYFRAMES: string[] = [];` plus its use in the `grid-template-rows` gate. If `.att-halo:not(tr)` or `COLLAPSE_KEYFRAMES` is missing, stop and return `BLOCKED: v253 halo/collapse markers missing` with the output. Note the chip margin value; Step 4 copies it.

- [ ] **Step 2: Write the failing CSS tests**

In `frontend/src/app/ui/motion-css.spec.ts`:

1. Append `'sb-row-in', 'sb-row-tint', 'sb-row-out',` to the end of `KEYFRAMES` (after `'sb-slide-from-right'`).
2. Change v253's `const COLLAPSE_KEYFRAMES: string[] = [];` to `const COLLAPSE_KEYFRAMES = ['sb-row-out'];` and leave the comment above it, adding the line ` * v256: sb-row-out folds a leaving sb-data-table row (index Handoff 1, 7).`
3. Append at the end of the file:

```ts
/* Spec v256 §1 "List insert" and "List remove", §2; index Handoff 1 and 7.
 * A new row slides down 6px under a mint tint that a background-position
 * sweep removes; a leaving row fades while a grid wrapper in each cell
 * closes its height. Nothing animates a td, so v253's cell halo survives. */
const ROW_IN = 'sb-row-in var(--dur-slow) var(--ease-out)';
const ROW_TINT = 'sb-row-tint 600ms var(--ease-out)';
const ROW_OUT = 'sb-row-out var(--dur-slow) var(--ease-out) forwards';

describe('row motion (v256 §1)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));

  it('slides a new row down 6px out of transparent, on transform and opacity only', () => {
    expect(frames['sb-row-in']).toBe('from { opacity: 0; transform: translateY(-6px); } to { opacity: 1; transform: none; }');
  });

  it('sweeps the mint tint away with background-position alone', () => {
    expect(frames['sb-row-tint']).toBe('from { background-position: 0 0; } to { background-position: 0 100%; }');
  });

  it('collapses a leaving row with grid-template-rows and fades it', () => {
    expect(frames['sb-row-out']).toBe('from { opacity: 1; grid-template-rows: 1fr; } to { opacity: 0; grid-template-rows: 0fr; }');
  });

  it('paints the tint on the row itself and rests on the transparent half', () => {
    expect(bodiesFor(MOTION, '.row-enter')).toEqual([
      `animation: ${ROW_IN}, ${ROW_TINT}; `
      + 'background-image: linear-gradient(to bottom, color-mix(in srgb, var(--pos) 18%, transparent) 50%, transparent 50%); '
      + 'background-size: 100% 200%; background-repeat: no-repeat; background-position: 0 100%;',
    ]);
  });

  it("keeps a new compact card's attention halo running beside the slide and the tint", () => {
    const halo = /animation: ([^;]+);/.exec(bodiesFor(MOTION, '.att-halo:not(tr)')[0])?.[1];
    expect(halo).toMatch(/^sb-att-halo /);
    expect(bodiesFor(MOTION, 'li.row-enter.att-halo')).toEqual([`animation: ${ROW_IN}, ${ROW_TINT}, ${halo};`]);
  });

  it('folds a leaving row: no pointer, unpadded cells, content in a collapsing grid', () => {
    expect(bodiesFor(MOTION, '.row-leave')).toEqual([`animation: ${ROW_OUT}; pointer-events: none;`]);
    expect(bodiesFor(MOTION, ':root sb-data-table tr.row-leave > td')).toEqual(['padding: 0 !important; height: auto !important;']);
    expect(bodiesFor(MOTION, ':root sb-data-table li.row-leave')).toEqual(['padding: 0 !important; height: auto !important;']);
    expect(bodiesFor(MOTION, '.row-fold')).toEqual(['display: grid; grid-template-rows: 1fr;']);
    expect(bodiesFor(MOTION, '.row-leave .row-fold')).toEqual([`animation: ${ROW_OUT};`]);
    expect(bodiesFor(MOTION, '.row-fold-inner')).toEqual(['min-height: 0; overflow: hidden;']);
    expect(bodiesFor(MOTION, '.row-fold-pad')).toEqual(['box-sizing: border-box;']);
  });

  it("keeps a compact card's chip margin while it folds", () => {
    const margin = /margin: [^;]+;/.exec(bodiesFor(MOTION, 'li.att > .att-chip')[0])?.[0];
    expect(margin).toBeTruthy();
    expect(bodiesFor(MOTION, 'li.att .row-fold-pad > .att-chip')).toEqual([margin]);
  });

  it("sets no animation on any td, so v253's tr.att-halo > td keeps running", () => {
    const cellAnimations = rules(MOTION).filter(
      ({ selector, body }) => /row-(?:enter|leave|fold)/.test(selector) && /\btd\b/.test(selector) && body.includes('animation'),
    );
    expect(cellAnimations).toEqual([]);
  });

  it('under reduced motion drops the slide and keeps the tint, halo card included', () => {
    const block = reducedMotionBlock(MOTION);
    expect(bodiesFor(block, ':root .row-enter')).toEqual([`animation: ${ROW_TINT};`]);
    expect(bodiesFor(block, ':root li.row-enter.att-halo')).toEqual([`animation: ${ROW_TINT};`]);
    expect(block).not.toContain('sb-row-in');
    expect(block).not.toContain('row-leave');
  });
});

/* Spec v256 §1: "No will-change is left on an element after its animation
 * ends." v256's fills are backwards or come off at animationend, so it adds
 * no will-change at all (index Global Constraints). */
describe('no will-change from v256 (spec v256 §1)', () => {
  const V256_SELECTOR = /data-route-enter|sb-indicator|sb-tab-slide|slide-(?:left|right)|row-(?:enter|leave|fold)|count-glow/;
  const TOUCHED = [
    'src/app/ui/data-table/data-table.ts',
    'src/app/ui/data-table/data-table.component.scss',
    'src/app/ui/motion/indicator.ts',
    'src/app/ui/motion/tab-slide.ts',
    'src/app/ui/motion/count-up.ts',
    'src/app/ui/layout.tab-bar.component.scss',
    'src/app/ui/segmented.component.scss',
    'src/app/shell/section-tabs.component.scss',
  ];

  it('sets will-change on no v256 rule in the motion home', () => {
    const offenders = rules(MOTION).filter(({ selector, body }) => V256_SELECTOR.test(selector) && body.includes('will-change'));
    expect(offenders).toEqual([]);
  });

  it('leaves will-change out of every component v256 touches', () => {
    expect(TOUCHED.filter((path) => read(path).includes('will-change'))).toEqual([]);
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts`
Expected: FAIL. `defines every keyframe exactly once` (three names missing), v253's `grid-template-rows only in the collapse ones` (expects `['sb-row-out']`, finds none), and every `row motion (v256 §1)` case. The two `no will-change` cases already pass (they guard the rest of the plan).

- [ ] **Step 4: Add the rules**

In `frontend/src/styles/_motion.scss`, append after V256-2's `.sb-tab-slide > .slide-left` rule (keep it outside the reduced-motion block). Use the margin noted in Step 1 for the chip rule if it differs from the value shown:

```scss
/* v256 §1 list insert and remove, for sb-data-table [rowMotion] (V256-13).
 * Insert: .row-enter on the tr / li (never a td, so v253's cell halo keeps
 * its animation) slides it down 6px and sweeps a mint tint away by
 * background-position; it comes off at sb-row-tint's animationend.
 * Remove: .row-leave fades the row while every .row-fold inside it closes
 * its grid track; .row-fold-inner has no padding or min-height so the 0fr
 * track reaches 0, and .row-fold-pad carries the cell's measured padding.
 * sb-row-out is the only grid-template-rows animation (COLLAPSE_KEYFRAMES). */
@keyframes sb-row-in {
  from { opacity: 0; transform: translateY(-6px); }
  to { opacity: 1; transform: none; }
}
@keyframes sb-row-tint {
  from { background-position: 0 0; }
  to { background-position: 0 100%; }
}
@keyframes sb-row-out {
  from { opacity: 1; grid-template-rows: 1fr; }
  to { opacity: 0; grid-template-rows: 0fr; }
}
.row-enter {
  animation: sb-row-in var(--dur-slow) var(--ease-out), sb-row-tint 600ms var(--ease-out);
  background-image: linear-gradient(to bottom, color-mix(in srgb, var(--pos) 18%, transparent) 50%, transparent 50%);
  background-size: 100% 200%;
  background-repeat: no-repeat;
  background-position: 0 100%;
}
/* v253's .att-halo:not(tr) outranks .row-enter: list all three on a card. */
li.row-enter.att-halo {
  animation: sb-row-in var(--dur-slow) var(--ease-out), sb-row-tint 600ms var(--ease-out), HALO_VALUE;
}
.row-leave {
  animation: sb-row-out var(--dur-slow) var(--ease-out) forwards;
  pointer-events: none;
}
/* !important: the component's emulated tbody tr.row > td[_ngcontent-…]
 * height and padding would otherwise hold the row open. */
:root sb-data-table tr.row-leave > td,
:root sb-data-table li.row-leave {
  padding: 0 !important;
  height: auto !important;
}
.row-fold {
  display: grid;
  grid-template-rows: 1fr;
}
.row-leave .row-fold { animation: sb-row-out var(--dur-slow) var(--ease-out) forwards; }
.row-fold-inner {
  min-height: 0;
  overflow: hidden;
}
.row-fold-pad { box-sizing: border-box; }
li.att .row-fold-pad > .att-chip { margin: 0 var(--space-10) var(--space-8); }
```

Replace `HALO_VALUE` with the exact `animation:` value of v253's `.att-halo:not(tr)` rule from Step 1 (for example `sb-att-halo var(--dur-glow) var(--ease-out) 3`); the test reads it from that rule, so a retyped value that drifts fails.

Inside the one `@media (prefers-reduced-motion: reduce)` block, append after V256-2's lines (after v253's `.att-halo` line, so the card rule wins the tie in specificity by source order):

```scss
  :root .row-enter { animation: sb-row-tint 600ms var(--ease-out); }
  :root li.row-enter.att-halo { animation: sb-row-tint 600ms var(--ease-out); }
```

and in the comment list above the block add, under V256-2's lines:

```text
 *   new table row (v256)     no slide; the mint tint stays (colour only)
 *   new card with a halo     the tint stays; v253's static ring replaces the halo
 *   leaving table row        no CSS line: V256-13 removes it at once, no fold
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: PASS, 0 failed. The compositor gate passes because `sb-row-in` and `sb-row-tint` animate only `opacity`, `transform` and `background-position` and `sb-row-out` is excluded by `COLLAPSE_KEYFRAMES`. Raw durations (`600ms`) are already allowed in `_motion.scss` (v253's block uses `2.4s`); if `scss-rules.spec.ts` flags `!important` or the raw `600ms` here, stop and return `BLOCKED` with the failing case rather than weakening the rule.

Then: `grep -cP "\x08" frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts` -- every count 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): row enter, tint and fold keyframes with the collapse and will-change gates (V256-11)"
```

### Task V256-12: Row motion helpers: diff, enter, fold, leave

**Model:** sonnet -- four small pure or DOM-only functions with exact contracts and jsdom tests; no Angular wiring yet.

**Files:**
- Create: `frontend/src/app/ui/data-table/row-motion.ts`
- Create: `frontend/src/app/ui/data-table/row-motion.spec.ts`

**Interfaces:**
- Consumes: `playExit(element: HTMLElement, cls: string, animate: boolean, done: () => void): () => void` and `EXIT_FALLBACK_MS` (300) from `frontend/src/app/ui/motion/exit.ts` (exists on main); V256-11's classes `row-enter`, `row-leave`, `row-fold`, `row-fold-inner`, `row-fold-pad` and the `sb-row-tint 600ms` animation in `styles/_motion.scss`.
- Produces (ledger, consumed by V256-13): `interface RowMotionDiff { live: boolean; entering: ReadonlySet<string>; leaving: ReadonlySet<string> }`; `EMPTY_ROW_DIFF: RowMotionDiff`; `rowMotionDiff(previous: readonly string[], next: readonly string[]): RowMotionDiff`; `ROW_ENTER_MS = 600`; `playRowEnter(el: Element): () => void`; `foldForLeave(el: HTMLElement): void`; `playRowLeave(el: HTMLElement, animate: boolean, done: () => void): () => void`.

Contracts:
- `rowMotionDiff` is live only when both key lists are non-empty and share at least one key (Handoff 5); then `entering` = next minus previous and `leaving` = previous minus next. Not live returns `EMPTY_ROW_DIFF` (both sets empty), so a first render, a skeleton-to-table swap, a page change, a server sort that replaces the page, a scope change and an emptied table animate nothing. A same-set re-render (sort within a page, a phone/desktop swap) is live with both sets empty, which also animates nothing.
- `playRowEnter` adds `row-enter` and removes it at the element's **own** `animationend` for `sb-row-tint` (the longer of its two animations; under reduced motion the only one), or after `ROW_ENTER_MS + 100` if that never comes (a hidden tab). It returns a cancel that removes the class at once. It does not read `MotionService`: the tint is colour and stays under reduced motion (Handoff 6).
- `foldForLeave` wraps the content of every cell of a `<tr>` (or of the element itself for an `<li>`) in `div.row-fold > div.row-fold-inner > div.row-fold-pad` (part header: three elements). The original child nodes move as they are (same nodes, so listeners and Angular's references survive the few hundred ms until removal). The pad gets the box's computed padding read **before** `.row-leave` zeroes it, plus the box's vertical slack: a table cell is `height: var(--row-h)` with its content centred, so without the slack the content would jump to the top when the cell's height resets. `vertical-align: middle` splits the slack top and bottom, `bottom` puts it on top, anything else below. Calling it twice wraps once.
- `playRowLeave` with `animate` false calls `done()` at once and touches nothing (no fold, no class). Otherwise it removes any running `row-enter` (a row removed mid-insert ends as a leave, spec D3), folds, sets `inert`, and hands over to `playExit(el, 'row-leave', true, done)`, which calls `done` once at the row's own `sb-row-out` `animationend` or after `EXIT_FALLBACK_MS`, and whose returned function cancels.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/ui/data-table/row-motion.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EXIT_FALLBACK_MS } from '../motion/exit';
import {
  EMPTY_ROW_DIFF,
  ROW_ENTER_MS,
  foldForLeave,
  playRowEnter,
  playRowLeave,
  rowMotionDiff,
} from './row-motion';

/* Spec v256 §1 "List insert" / "List remove", D3; index Handoff 5-7. */
describe('rowMotionDiff (v256 Handoff 5)', () => {
  it('animates nothing on a first render or when the table empties', () => {
    expect(rowMotionDiff([], ['a', 'b'])).toBe(EMPTY_ROW_DIFF);
    expect(rowMotionDiff(['a', 'b'], [])).toBe(EMPTY_ROW_DIFF);
    expect(rowMotionDiff([], [])).toBe(EMPTY_ROW_DIFF);
  });

  it('animates nothing when no key survives: a page, sort-replaced page or scope change', () => {
    expect(rowMotionDiff(['a', 'b'], ['c', 'd'])).toBe(EMPTY_ROW_DIFF);
    expect(EMPTY_ROW_DIFF.live).toBe(false);
    expect([...EMPTY_ROW_DIFF.entering, ...EMPTY_ROW_DIFF.leaving]).toEqual([]);
  });

  it('names the keys that arrive and leave in a live change', () => {
    const diff = rowMotionDiff(['a', 'b', 'c'], ['d', 'a', 'c']);
    expect(diff.live).toBe(true);
    expect([...diff.entering]).toEqual(['d']);
    expect([...diff.leaving]).toEqual(['b']);
  });

  it('is live but moves nothing when the same keys re-render in another order', () => {
    const diff = rowMotionDiff(['a', 'b'], ['b', 'a']);
    expect(diff.live).toBe(true);
    expect(diff.entering.size).toBe(0);
    expect(diff.leaving.size).toBe(0);
  });

  it('treats a key that changes during a refresh as one leave and one enter', () => {
    const diff = rowMotionDiff(['a:0', 'b:0'], ['a:0', 'b:1']);
    expect([...diff.leaving]).toEqual(['b:0']);
    expect([...diff.entering]).toEqual(['b:1']);
  });
});

function animationEnd(target: Element, animationName: string): Event {
  const event = new Event('animationend', { bubbles: true });
  Object.defineProperty(event, 'animationName', { value: animationName });
  target.dispatchEvent(event);
  return event;
}

describe('playRowEnter (v256 Handoff 6)', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("adds row-enter and takes it off at the row's own sb-row-tint end", () => {
    const row = document.createElement('tr');
    const cell = row.appendChild(document.createElement('td'));
    playRowEnter(row);
    expect(row.classList.contains('row-enter')).toBe(true);
    animationEnd(cell, 'sb-row-tint'); // a child's: ignored
    animationEnd(row, 'sb-row-in'); // the shorter slide: ignored
    expect(row.classList.contains('row-enter')).toBe(true);
    animationEnd(row, 'sb-row-tint');
    expect(row.classList.contains('row-enter')).toBe(false);
  });

  it('takes the class off after ROW_ENTER_MS + 100 when no animationend comes', () => {
    const row = document.createElement('li');
    playRowEnter(row);
    vi.advanceTimersByTime(ROW_ENTER_MS + 99);
    expect(row.classList.contains('row-enter')).toBe(true);
    vi.advanceTimersByTime(1);
    expect(row.classList.contains('row-enter')).toBe(false);
  });

  it('cancels at once', () => {
    const row = document.createElement('tr');
    const cancel = playRowEnter(row);
    cancel();
    expect(row.classList.contains('row-enter')).toBe(false);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('times the class to the tint in the motion home', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    expect(motion).toContain(`sb-row-tint ${ROW_ENTER_MS}ms`);
  });
});

function tableRow(): { row: HTMLTableRowElement; cells: HTMLTableCellElement[]; contents: Node[] } {
  const table = document.createElement('table');
  const row = table.createTBody().insertRow();
  const cells = [row.insertCell(), row.insertCell()];
  const button = document.createElement('button');
  button.textContent = 'Close';
  cells[0].append('AAPL ', button);
  cells[1].textContent = '4.2';
  cells.forEach((cell) => { cell.style.padding = '6px 10px'; cell.style.verticalAlign = 'middle'; });
  document.body.append(table);
  return { row, cells, contents: [...cells[0].childNodes] };
}

describe('foldForLeave (v256 Handoff 7)', () => {
  afterEach(() => { document.body.innerHTML = ''; vi.restoreAllMocks(); });

  it('wraps every cell in fold > inner > pad and keeps the same child nodes', () => {
    const { row, cells, contents } = tableRow();
    foldForLeave(row);
    for (const cell of cells) {
      expect(cell.children).toHaveLength(1);
      expect(cell.firstElementChild?.className).toBe('row-fold');
      expect(cell.querySelector(':scope > .row-fold > .row-fold-inner > .row-fold-pad')).not.toBeNull();
    }
    expect([...cells[0].querySelector('.row-fold-pad')!.childNodes]).toEqual(contents);
    expect(cells[1].querySelector('.row-fold-pad')!.textContent).toBe('4.2');
  });

  it("moves the cell's padding onto the pad", () => {
    const { row, cells } = tableRow();
    foldForLeave(row);
    const pad = cells[0].querySelector<HTMLElement>('.row-fold-pad')!;
    expect([pad.style.paddingTop, pad.style.paddingRight, pad.style.paddingBottom, pad.style.paddingLeft])
      .toEqual(['6px', '10px', '6px', '10px']);
  });

  it("keeps centred content where it was by splitting the cell's slack", () => {
    const { row, cells } = tableRow();
    cells.forEach((cell) => Object.defineProperty(cell, 'clientHeight', { configurable: true, value: 40 }));
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(28);
    foldForLeave(row);
    const pad = cells[0].querySelector<HTMLElement>('.row-fold-pad')!;
    expect([pad.style.paddingTop, pad.style.paddingBottom]).toEqual(['12px', '12px']);
  });

  it('puts the slack below top-aligned content', () => {
    const { row, cells } = tableRow();
    cells[0].style.verticalAlign = 'top';
    Object.defineProperty(cells[0], 'clientHeight', { configurable: true, value: 40 });
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(28);
    foldForLeave(row);
    const pad = cells[0].querySelector<HTMLElement>('.row-fold-pad')!;
    expect([pad.style.paddingTop, pad.style.paddingBottom]).toEqual(['6px', '18px']);
  });

  it('wraps once when called twice', () => {
    const { row, cells } = tableRow();
    foldForLeave(row);
    foldForLeave(row);
    expect(cells[0].querySelectorAll('.row-fold')).toHaveLength(1);
  });

  it("wraps a compact card's button and attention chip together", () => {
    const li = document.createElement('li');
    const hit = li.appendChild(document.createElement('button'));
    const chip = li.appendChild(document.createElement('span'));
    chip.className = 'att-chip';
    document.body.append(li);
    foldForLeave(li);
    const pad = li.querySelector(':scope > .row-fold > .row-fold-inner > .row-fold-pad')!;
    expect([...pad.children]).toEqual([hit, chip]);
  });
});

describe('playRowLeave (v256 Handoff 7, D3)', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => { vi.useRealTimers(); document.body.innerHTML = ''; });

  it('without motion removes at once: no fold, no class, no inert', () => {
    const { row } = tableRow();
    const done = vi.fn();
    playRowLeave(row, false, done);
    expect(done).toHaveBeenCalledTimes(1);
    expect(row.querySelector('.row-fold')).toBeNull();
    expect(row.classList.contains('row-leave')).toBe(false);
    expect(row.hasAttribute('inert')).toBe(false);
  });

  it('folds, goes inert and plays row-leave, then calls done once', () => {
    const { row } = tableRow();
    const done = vi.fn();
    playRowLeave(row, true, done);
    expect(row.querySelector('.row-fold')).not.toBeNull();
    expect(row.hasAttribute('inert')).toBe(true);
    expect(row.classList.contains('row-leave')).toBe(true);
    expect(done).not.toHaveBeenCalled();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    expect(done).toHaveBeenCalledTimes(1);
    expect(row.classList.contains('row-leave')).toBe(false);
  });

  it("ends a row removed mid-insert as a leave: row-enter comes off first", () => {
    const { row } = tableRow();
    playRowEnter(row);
    playRowLeave(row, true, () => undefined);
    expect(row.classList.contains('row-enter')).toBe(false);
    expect(row.classList.contains('row-leave')).toBe(true);
  });

  it("finishes on the row's own sb-row-out end, before the fallback", () => {
    const { row } = tableRow();
    const done = vi.fn();
    playRowLeave(row, true, done);
    animationEnd(row.querySelector('.row-fold')!, 'sb-row-out'); // a fold's: ignored
    expect(done).not.toHaveBeenCalled();
    animationEnd(row, 'sb-row-out');
    expect(done).toHaveBeenCalledTimes(1);
  });

  it('can be cancelled, and then never calls done', () => {
    const { row } = tableRow();
    const done = vi.fn();
    const cancel = playRowLeave(row, true, done);
    cancel();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    expect(done).not.toHaveBeenCalled();
  });

  it('adds no will-change', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/ui/data-table/row-motion.ts'), 'utf8')).not.toContain('will-change');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/data-table/row-motion.spec.ts`
Expected: FAIL, `Failed to resolve import "./row-motion"`.

- [ ] **Step 3: Write the helpers**

Create `frontend/src/app/ui/data-table/row-motion.ts`:

```ts
/**
 * Row insert and remove motion for sb-data-table [rowMotion] (spec v256 §1
 * "List insert" / "List remove", D3; index Handoff 5-7). Plain functions:
 * the table decides which rows move, these touch the DOM. The classes and
 * keyframes live in styles/_motion.scss.
 */
import { playExit } from '../motion/exit';

/** Which shown keys arrived and left between two renders of one table. */
export interface RowMotionDiff {
  /** True only when both renders had rows and shared at least one key. */
  live: boolean;
  entering: ReadonlySet<string>;
  leaving: ReadonlySet<string>;
}

export const EMPTY_ROW_DIFF: RowMotionDiff = Object.freeze({
  live: false,
  entering: new Set<string>(),
  leaving: new Set<string>(),
});

/** A live change moves rows; a first render, an emptied table or a whole new set (page, scope) moves none. */
export function rowMotionDiff(previous: readonly string[], next: readonly string[]): RowMotionDiff {
  if (previous.length === 0 || next.length === 0) return EMPTY_ROW_DIFF;
  const before = new Set(previous);
  if (!next.some((key) => before.has(key))) return EMPTY_ROW_DIFF;
  const after = new Set(next);
  return {
    live: true,
    entering: new Set(next.filter((key) => !before.has(key))),
    leaving: new Set(previous.filter((key) => !after.has(key))),
  };
}

/** `sb-row-tint`'s 600ms in styles/_motion.scss: how long `row-enter` stays. */
export const ROW_ENTER_MS = 600;

const ENTER = 'row-enter';
const LEAVE = 'row-leave';

/** Slide and tint a new row; the class comes off at its own sb-row-tint end or after ROW_ENTER_MS + 100. Returns a cancel. */
export function playRowEnter(el: Element): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  const stop = (): void => {
    if (timer !== null) clearTimeout(timer);
    timer = null;
    el.removeEventListener('animationend', onEnd);
    el.classList.remove(ENTER);
  };
  const onEnd = (event: Event): void => {
    if (event.target === el && (event as AnimationEvent).animationName === 'sb-row-tint') stop();
  };
  el.classList.add(ENTER);
  el.addEventListener('animationend', onEnd);
  timer = setTimeout(stop, ROW_ENTER_MS + 100);
  return stop;
}

/** Wrap each cell's content (or a card's) in the grid fold that sb-row-out collapses. Idempotent. */
export function foldForLeave(el: HTMLElement): void {
  const boxes = el.tagName === 'TR'
    ? [...el.children].filter((child): child is HTMLElement => child instanceof HTMLElement)
    : [el];
  boxes.filter((box) => !box.querySelector(':scope > .row-fold')).forEach(foldBox);
}

function foldBox(box: HTMLElement): void {
  const style = getComputedStyle(box);
  const height = box.clientHeight;
  const pad = wrapper('row-fold-pad');
  pad.style.padding = `${style.paddingTop} ${style.paddingRight} ${style.paddingBottom} ${style.paddingLeft}`;
  pad.append(...box.childNodes);
  const inner = wrapper('row-fold-inner');
  inner.append(pad);
  const fold = wrapper('row-fold');
  fold.append(inner);
  box.append(fold);
  keepPlace(pad, height - pad.offsetHeight, style.verticalAlign);
}

function wrapper(className: string): HTMLDivElement {
  const div = document.createElement('div');
  div.className = className;
  return div;
}

/** Hand the cell's slack (its fixed height minus the content's) to the pad, where the cell's vertical-align put it. */
function keepPlace(pad: HTMLElement, slack: number, align: string): void {
  if (!(slack > 0)) return;
  const above = align === 'middle' ? slack / 2 : align === 'bottom' ? slack : 0;
  pad.style.paddingTop = `${px(pad.style.paddingTop) + above}px`;
  pad.style.paddingBottom = `${px(pad.style.paddingBottom) + slack - above}px`;
}

function px(value: string): number {
  return Number.parseFloat(value) || 0;
}

/** Fold and fade a leaving row, inert, then `done` once; `animate` false removes it at once. Returns a cancel. */
export function playRowLeave(el: HTMLElement, animate: boolean, done: () => void): () => void {
  if (!animate) {
    done();
    return () => undefined;
  }
  el.classList.remove(ENTER);
  foldForLeave(el);
  el.setAttribute('inert', '');
  return playExit(el, LEAVE, true, done);
}
```

`playRowEnter`'s `stop` leaves the `row-enter` timer and listener cleaned up in every path; `playRowLeave` removes `row-enter` by class only, so an enter's own pending timer later finds nothing to remove (harmless; the row is gone by then).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/data-table/row-motion.spec.ts --include src/app/ui/motion/exit.spec.ts`
Expected: PASS, 0 failed. If the slack cases fail because jsdom's `HTMLElement.prototype.offsetHeight` is not configurable, replace the `vi.spyOn(...)` line with `Object.defineProperty(HTMLDivElement.prototype, 'offsetHeight', { configurable: true, get: () => 28 })` plus `delete (HTMLDivElement.prototype as { offsetHeight?: number }).offsetHeight` in that test's cleanup; the assertion values stay.

Then: `grep -cP "\x08" frontend/src/app/ui/data-table/row-motion.ts frontend/src/app/ui/data-table/row-motion.spec.ts` -- every count 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/data-table/row-motion.ts frontend/src/app/ui/data-table/row-motion.spec.ts
git commit -m "feat(ui): row motion helpers -- live-only diff, enter tint, grid fold and leave (V256-12)"
```

### Task V256-13: `sb-data-table` `rowMotion`: enter/leave hooks, live-only diff, filler hold, inert leaving rows

**Model:** opus -- Angular animation callbacks, a `linkedSignal` diff read at removal time and filler accounting in the load-bearing table: a subtle error animates every scope change or strands a half-folded row.

**Files:**
- Modify: `frontend/src/app/ui/data-table/data-table.ts`
- Modify: `frontend/src/app/ui/data-table/data-table.spec.ts` (new host and `describe` at the end; existing tests unchanged)
- `ui/data-table/data-table.component.scss` is **not** touched: every row-motion rule lives in `styles/_motion.scss` (V256-11).

**Interfaces:**
- Consumes: V256-12 `RowMotionDiff`, `rowMotionDiff`, `playRowEnter`, `playRowLeave` (`ui/data-table/row-motion.ts`); `EXIT_FALLBACK_MS` (`ui/motion/exit.ts`); v253 `MotionService.animate` and `provideMotion(animate: boolean | 'live')` (`ui/motion/motion.service.ts`); `AnimationCallbackEvent` from `@angular/core` (Global Constraints); existing `DataTable` members `rows`, `rowKey`, `shownRows`, `activePagination`, `fillPage`, `fillerRows`, `compact`, `isExpanded`, `toggleExpanded`.
- Produces (ledger): `DataTable.rowMotion = input(false)`; protected `rowDiff` (`linkedSignal` over the shown keys -> `RowMotionDiff`), `leavingCount` (`linkedSignal`, decremented per finished row leave, floored at 0), `onRowEnter(event: AnimationCallbackEvent, row: T): void`, `onRowLeave(event: AnimationCallbackEvent, row: T, counts = true): void`; `fillerRows` subtracts `leavingCount()` while `rowMotion() && motion.animate()`.
- Ledger note: `onRowLeave` takes the row (and a `counts` flag) beyond the index's `onRowLeave(event)`. It is protected and called only from this template, so no other task depends on it. The row is needed because "live" alone is not enough: on a phone/desktop swap the whole `<ul>` or `<table>` goes while the diff is live with nothing leaving, and those rows must vanish at once, not fold. The flag stops a row and its expansion `<tr>` from counting as two leaving rows.

How it behaves (index Handoff 5-8):
- `shownKeys` is a `computed` with **set** equality, so a re-sort within a page or a price refresh that keeps the same keys does not re-run the diff (which would reset `leavingCount` while a row is still folding).
- `rowDiff` is `linkedSignal({ source: shownKeys, computation: (next, prev) => rowMotionDiff(prev?.source ?? [], next) })`: pure, no effect writes. Every render that creates or destroys a row element reads it from the callback, so it is always current when a decision is made.
- `(animate.enter)="onRowEnter($event, row)"` on `tr.row`, `tr.expansion` and `li.compact-row`: when `rowMotion()` and the row's key is in `rowDiff().entering`, `playRowEnter(event.target)`; `event.animationComplete()` at once in every case (enter never blocks). Not gated on `motion.animate()`: the tint stays under reduced motion and the CSS block removes the slide (Handoff 6).
- `(animate.leave)="onRowLeave($event, row)"` (`tr.expansion` passes `false` for `counts`): Angular calls it at removal time, after `rowDiff` reflects the new set. When `rowMotion() && motion.animate()` and the diff is live with this key leaving, `playRowLeave(target, true, done)`; otherwise `event.animationComplete()` at once. `done` = `animationComplete()` plus, for a counting row, `leavingCount` minus 1.
- `fillerRows` subtracts `leavingCount()` while `rowMotion() && motion.animate()`, so a folding row is not joined by a new filler until it is gone.

- [ ] **Step 1: Confirm the Angular API and the post-v252/v253/v254 template**

```bash
grep -rln "animationsEnabled" frontend/node_modules/@angular/core --include=*.d.ts | head -3
grep -rn "interface AnimationCallbackEvent" frontend/node_modules/@angular/core --include=*.d.ts | head -3
git grep -n 'class="compact-row"\|class="row"\|class="expansion\|readonly fillerRows\|provideMotion' -- frontend/src/app/ui/data-table/data-table.ts frontend/src/app/ui/motion/motion.service.ts
```

Expected: `animationsEnabled` in core's testing typings, `AnimationCallbackEvent` exported, one `<li class="compact-row"`, one `<tr class="row"`, one `<tr class="expansion row-detail"` (v254 may have added attributes or a `selection` class; keep them), `fillerRows`, and `export function provideMotion`. A missing `animationsEnabled` or `AnimationCallbackEvent`: stop and return `BLOCKED: Angular animate.enter/leave test API missing` with the output.

- [ ] **Step 2: Write the failing tests**

In `frontend/src/app/ui/data-table/data-table.spec.ts`, add to the imports `import { EXIT_FALLBACK_MS } from '../motion/exit';` and `import { provideMotion } from '../motion/motion.service';`, then append at the end of the file:

```ts
/* Spec v256 §1 "List insert" / "List remove", §2, D3; index Handoff 5-8;
 * Review Focus 1 and 2. Only rows that arrive or leave in a live change of
 * the same set move; everything else re-renders still. */
const AMD: Row = { id: 'd', ticker: 'AMD', pnl: 1.1, held: '2d' };

@Component({
  imports: [DataTable],
  template: `
    <ng-template #expansion let-row><div class="expansion-body">{{ row.ticker }} detail</div></ng-template>
    <sb-data-table
      [rows]="rows()"
      [columns]="columns"
      [visible]="['ticker', 'pnl']"
      [rowKey]="rowKey"
      [pagination]="pagination()"
      [cardsAt]="cardsAt()"
      [rowMotion]="rowMotion()"
      [expansion]="withExpansion() ? expansionTemplate() : null"
    />
  `,
})
class MotionHost {
  readonly rows = signal<Row[]>(ROWS);
  readonly pagination = signal<PageSpec | null>(null);
  readonly cardsAt = signal<boolean | null>(false);
  readonly rowMotion = signal(true);
  readonly withExpansion = signal(false);
  readonly expansionTemplate = viewChild.required<TemplateRef<RowContext<Row>>>('expansion');
  readonly columns: ColumnDef<Row>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true },
  ];
  readonly rowKey = (row: Row) => row.id;
}

describe('DataTable rowMotion (v256 §1)', () => {
  let fixture: ComponentFixture<MotionHost>;
  let host: MotionHost;
  const settle = () => { fixture.detectChanges(); TestBed.tick(); };
  const el = (): HTMLElement => fixture.nativeElement;
  const row = (ticker: string) => [...el().querySelectorAll<HTMLElement>('tbody tr.row, li.compact-row')]
    .find((r) => r.textContent!.includes(ticker));
  const label = (r: Element) => r.querySelector('td:not(.expander-cell), .compact-cell')!.textContent!.trim();
  const entering = () => [...el().querySelectorAll('.row-enter')].map(label);
  const fillers = () => el().querySelectorAll('tbody tr.filler').length;

  function mount(animate: boolean): void {
    TestBed.configureTestingModule({
      animationsEnabled: true,
      providers: [provideZonelessChangeDetection(), provideMotion(animate)],
    });
    fixture = TestBed.createComponent(MotionHost);
    host = fixture.componentInstance;
    settle();
  }

  beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
  afterEach(() => vi.useRealTimers());

  it('moves nothing on the first render', () => {
    mount(true);
    expect(entering()).toEqual([]);
  });

  it('slides and tints only the row that arrives in a live change', () => {
    mount(true);
    host.rows.set([AMD, ...ROWS]);
    settle();
    expect(entering()).toEqual(['AMD']);
  });

  it('moves nothing when no key survives: a page, sort-replaced page or scope change', () => {
    mount(true);
    host.rows.set([AMD, { id: 'e', ticker: 'TSLA', pnl: 0, held: '1d' }]);
    settle();
    expect(entering()).toEqual([]);
    expect(el().querySelector('.row-leave')).toBeNull();
  });

  it('keeps the tint under reduced motion (the CSS block drops the slide)', () => {
    mount(false);
    host.rows.set([AMD, ...ROWS]);
    settle();
    expect(entering()).toEqual(['AMD']);
  });

  it('folds a leaving row, inert, until it is gone, leaving no motion trace', () => {
    mount(true);
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    const leaving = row('MSFT')!;
    expect(leaving.classList.contains('row-leave')).toBe(true);
    expect(leaving.hasAttribute('inert')).toBe(true);
    expect(leaving.querySelectorAll('td > .row-fold')).toHaveLength(leaving.querySelectorAll('td').length);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(row('MSFT')).toBeUndefined();
    expect(el().querySelector('.row-leave, .row-fold, [inert]')).toBeNull();
    expect(el().querySelector('[style*="will-change"]')).toBeNull();
  });

  it('removes a row at once under reduced motion, without a fold', () => {
    mount(false);
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    expect(row('MSFT')).toBeUndefined();
    expect(el().querySelector('.row-fold')).toBeNull();
  });

  it('removes at once and moves nothing when rowMotion is off', () => {
    mount(true);
    host.rowMotion.set(false);
    settle();
    host.rows.set([AMD, ROWS[0], ROWS[2]]);
    settle();
    expect(entering()).toEqual([]);
    expect(row('MSFT')).toBeUndefined();
  });

  it('holds a filler slot back while a row folds, then fills it', () => {
    mount(true);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    expect(fillers()).toBe(1);
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    expect(fillers()).toBe(1);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(fillers()).toBe(2);
  });

  it('folds an open expansion row with its row and counts them as one', () => {
    mount(true);
    host.withExpansion.set(true);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    row('MSFT')!.querySelector<HTMLButtonElement>('.detail-toggle')!.click();
    settle();
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    expect(el().querySelector('tr.expansion')!.classList.contains('row-leave')).toBe(true);
    expect(fillers()).toBe(1);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(el().querySelector('tr.expansion')).toBeNull();
    expect(fillers()).toBe(2);
  });

  it('moves compact cards the same way', () => {
    mount(true);
    host.cardsAt.set(true);
    settle();
    host.rows.set([AMD, ROWS[0], ROWS[2]]);
    settle();
    expect(row('AMD')!.classList.contains('row-enter')).toBe(true);
    expect(row('MSFT')!.querySelector(':scope > .row-fold > .row-fold-inner > .row-fold-pad > .compact-hit')).not.toBeNull();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(row('MSFT')).toBeUndefined();
  });

  it('moves nothing on a phone/desktop swap of the same rows', () => {
    mount(true);
    host.cardsAt.set(true);
    settle();
    expect(entering()).toEqual([]);
    expect(el().querySelector('tbody tr.row')).toBeNull();
    expect(el().querySelectorAll('li.compact-row')).toHaveLength(3);
  });

  it('ends a leave cleanly when the table re-renders mid-fold', () => {
    mount(true);
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    host.rows.set([{ ...ROWS[2], pnl: 9.9 }, { ...ROWS[0], pnl: 5 }]);
    settle();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(row('MSFT')).toBeUndefined();
    expect([...el().querySelectorAll('tbody tr.row')].map(label)).toEqual(['NVDA', 'AAPL']);
    expect(el().querySelector('.row-leave, .row-enter, .row-fold')).toBeNull();
  });

  it('binds the hooks on the row, its expansion and the compact card', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/data-table/data-table.ts'), 'utf8');
    expect(source).toMatch(/<li class="compact-row"[^>]*\(animate\.enter\)="onRowEnter\(\$event, row\)"[^>]*\(animate\.leave\)="onRowLeave\(\$event, row\)"/);
    expect(source).toMatch(/<tr class="row"[^>]*\(animate\.enter\)="onRowEnter\(\$event, row\)"[^>]*\(animate\.leave\)="onRowLeave\(\$event, row\)"/);
    expect(source).toMatch(/<tr class="expansion[^>]*\(animate\.enter\)="onRowEnter\(\$event, row\)"[^>]*\(animate\.leave\)="onRowLeave\(\$event, row, false\)"/);
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/data-table/data-table.spec.ts`
Expected: FAIL. The host does not compile (`Can't bind to 'rowMotion'`), so the new `describe` fails; the existing `DataTable` cases still pass once the input exists.

- [ ] **Step 4: Wire the hooks into the template**

In `frontend/src/app/ui/data-table/data-table.ts`, add the two bindings to the three elements, keeping every attribute v252/v253/v254 put there (`[class]`, `[sbAttention]`, `(click)`, any `selection` binding):

```html
<li class="compact-row" [class]="rowClass()(row)" [sbAttention]="cueOf(row)" (animate.enter)="onRowEnter($event, row)" (animate.leave)="onRowLeave($event, row)">
```

```html
<tr class="row" [class]="rowClass()(row)" [sbAttention]="cueOf(row)" (click)="activate(row, $event)" (animate.enter)="onRowEnter($event, row)" (animate.leave)="onRowLeave($event, row)">
```

```html
<tr class="expansion row-detail" (animate.enter)="onRowEnter($event, row)" (animate.leave)="onRowLeave($event, row, false)">
```

Keep the new bindings after the existing ones on each tag, as shown, so the source pin in Step 2 matches.

- [ ] **Step 5: Add the inputs, the diff and the callbacks**

1. Add `linkedSignal` and `type AnimationCallbackEvent` to the `@angular/core` import, and:

```ts
import { MotionService } from '../motion/motion.service';
import { RowMotionDiff, playRowEnter, playRowLeave, rowMotionDiff } from './row-motion';
```

2. Above `export class DataTable<T>`, add:

```ts
/** Same keys in any order: a re-sort or a refresh of the same rows is not a change of set. */
function sameKeySet(a: readonly string[], b: readonly string[]): boolean {
  if (a.length !== b.length) return false;
  const keys = new Set(a);
  return b.every((key) => keys.has(key));
}
```

3. Directly after the `shownRows` computed, add:

```ts
  /**
   * v256 §1 list insert and remove, opt-in for tables whose rows change
   * while the reader watches (positions, trades, risk, watchlist, ticker
   * detail). Off by default: analytics and report tables change rows on a
   * scope or tab change, which must stay still (index Handoff 5).
   */
  readonly rowMotion = input(false);
  private readonly motion = inject(MotionService);
  private readonly shownKeys = computed(
    () => this.shownRows().map((row) => this.rowKey()(row)),
    { equal: sameKeySet },
  );
  /** The keys that arrived and left since the previous set; live only when the two sets overlap. */
  protected readonly rowDiff = linkedSignal<readonly string[], RowMotionDiff>({
    source: this.shownKeys,
    computation: (next, previous) => rowMotionDiff(previous?.source ?? [], next),
  });
  /** Leaving rows still folding; `fillerRows` holds that many slots back (index Handoff 8). */
  protected readonly leavingCount = linkedSignal(() => this.rowDiff().leaving.size);

  /** A row that arrived in a live change slides and tints; enter never blocks. */
  protected onRowEnter(event: AnimationCallbackEvent, row: T): void {
    if (this.rowMotion() && this.rowDiff().entering.has(this.rowKey()(row))) playRowEnter(event.target);
    event.animationComplete();
  }

  /** A row that left in a live change folds before Angular removes it; anything else goes at once. */
  protected onRowLeave(event: AnimationCallbackEvent, row: T, counts = true): void {
    if (!this.leaveFolds(row)) {
      event.animationComplete();
      return;
    }
    playRowLeave(event.target as HTMLElement, true, () => {
      event.animationComplete();
      if (counts) this.leavingCount.update((n) => Math.max(0, n - 1));
    });
  }

  private leaveFolds(row: T): boolean {
    if (!this.rowMotion() || !this.motion.animate()) return false;
    const diff = this.rowDiff();
    return diff.live && diff.leaving.has(this.rowKey()(row));
  }
```

4. Replace the body of `fillerRows` with:

```ts
  protected readonly fillerRows = computed<number[]>(() => {
    const page = this.activePagination();
    if (!this.fillPage() || !page || page.perPage <= 0) return [];
    const held = this.rowMotion() && this.motion.animate() ? this.leavingCount() : 0;
    const missing = page.perPage - this.shownRows().length - held;
    return missing > 0 ? Array.from({ length: missing }, (_, i) => i) : [];
  });
```

Every new function stays well under complexity 15 (the largest, `fillerRows`, has four branches).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/data-table/data-table.spec.ts --include src/app/ui/data-table/row-motion.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: PASS, 0 failed; every pre-existing `DataTable` case unchanged (they never set `rowMotion`, and `fillerRows` only differs when it is on). `motion-home.spec.ts` checks the class-name form `animate.enter="x"`; the event-binding form `(animate.enter)="…"` names no class. If that gate reads the event form as a class name, stop and return `BLOCKED: motion-home gate rejects (animate.enter) event bindings` with the failing message rather than editing v253's gate.

If the leave cases fail because the row is gone right after the first `settle()`, Angular did not call the leave callback: re-check Step 1's `animationsEnabled` and that the option sits inside `configureTestingModule`. If only the expansion case fails because `tr.expansion` vanished at once, Angular does not run leave callbacks inside a nested `@if` view removed with its parent: change that test's expansion assertion to `expect(el().querySelector('tr.expansion')).toBeNull()` right after the first `settle()` (the expansion then disappears with no fold; `counts = false` still keeps the filler count right) and note it in the commit message.

Then: `grep -cP "\x08" frontend/src/app/ui/data-table/data-table.ts frontend/src/app/ui/data-table/data-table.spec.ts` -- every count 0.

The visual check of a real fold at the five widths runs in V256-15 on the gallery demo, which drives this code in a browser.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/data-table/data-table.ts frontend/src/app/ui/data-table/data-table.spec.ts
git commit -m "feat(ui): sb-data-table rowMotion -- live-only row enter and fold-out leave with filler hold (V256-13)"
```

### Task V256-14: Live tables opt in: positions, trades, risk, watchlist, ticker detail

**Model:** haiku -- one attribute on five templates plus one source-text test per spec; no logic.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/positions-table.ts` + `positions-table.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.ts` + `trades.spec.ts`
- Modify: `frontend/src/app/workspaces/risk/risk.ts` + `risk.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.ts` + `watchlist.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.ts` + `ticker-detail.spec.ts`

**Interfaces:**
- Consumes: V256-13 `DataTable.rowMotion = input(false)`. V256-9 already wrapped the positions table's `sb-async` in `div.positions-pane` and V256-7 put `[sbTabSlide]` on Watchlist's tab body; neither touched the `sb-data-table` tag, so this edit sits on a different line of the same templates.
- Produces (ledger): `[rowMotion]="true"` on the one `sb-data-table` of each of the five files.

Why these five and no others (index Architecture, Handoff 5): their rows change while the reader watches (live pushes and background refreshes of open positions, trades, risk exposure, the watchlist and a ticker's trades), and each has a stable `rowKey` (`${id}:${leg_index}`, `symbol`, `trade_id`). Analytics, reports, research, users, gates and cancels tables change rows only on a scope, tab or filter change; they stay off, which V256-15's call-site guard pins.

- [ ] **Step 1: Write the failing tests**

Append one `describe` at the end of each of the five spec files. Each spec already imports `readFileSync` from `node:fs`; add `import { join } from 'node:path';` to any of them that lacks it (check with `git grep -n "from 'node:path'" -- <spec>`).

`frontend/src/app/workspaces/dashboard/positions-table.spec.ts`:

```ts
/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describe('positions table row motion (v256 §1)', () => {
  it('opts its table into row motion', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/dashboard/positions-table.ts'), 'utf8');
    const tables = src.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];
    expect(tables).toHaveLength(1);
    expect(tables[0]).toContain('[rowMotion]="true"');
  });
});
```

`frontend/src/app/workspaces/trades/trades.spec.ts`:

```ts
/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describe('Trades row motion (v256 §1)', () => {
  it('opts its table into row motion', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/trades/trades.ts'), 'utf8');
    const tables = src.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];
    expect(tables).toHaveLength(1);
    expect(tables[0]).toContain('[rowMotion]="true"');
  });
});
```

`frontend/src/app/workspaces/risk/risk.spec.ts`:

```ts
/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describe('Risk row motion (v256 §1)', () => {
  it('opts its exposure table into row motion', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/risk/risk.ts'), 'utf8');
    const tables = src.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];
    expect(tables).toHaveLength(1);
    expect(tables[0]).toContain('[rowMotion]="true"');
  });
});
```

`frontend/src/app/workspaces/watchlist/watchlist.spec.ts`:

```ts
/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describe('Watchlist row motion (v256 §1)', () => {
  it('opts its table into row motion', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/watchlist/watchlist.ts'), 'utf8');
    const tables = src.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];
    expect(tables).toHaveLength(1);
    expect(tables[0]).toContain('[rowMotion]="true"');
  });
});
```

`frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`:

```ts
/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describe('TickerDetail row motion (v256 §1)', () => {
  it("opts the ticker's trades table into row motion", () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/watchlist/ticker-detail.ts'), 'utf8');
    const tables = src.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];
    expect(tables).toHaveLength(1);
    expect(tables[0]).toContain('[rowMotion]="true"');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts`
Expected: FAIL, exactly the five new cases (`expected '<sb-data-table …' to contain '[rowMotion]="true"'`). If any reports `toHaveLength(1)` failing, that template gained or lost a table since this plan was written: stop and return `BLOCKED` naming the file.

- [ ] **Step 3: Opt the five tables in**

In each of the five component files, add the line `[rowMotion]="true"` directly after the `[rowKey]=…` line inside its `<sb-data-table` tag, at the same indentation. For example, in `frontend/src/app/workspaces/risk/risk.ts`:

```html
      <sb-data-table
        [rows]="exposurePage.visible()"
        [columns]="columns()"
        [visible]="visible"
        [rowKey]="rowKey"
        [rowMotion]="true"
        [sort]="sort()"
```

The positions table binds `[rowKey]="rowKey()"`; trades, risk, watchlist and ticker detail bind `[rowKey]="rowKey"`. Change nothing else in the tags.

- [ ] **Step 4: Run the tests to verify they pass**

Run the Step 2 command again.
Expected: PASS, 0 failed, every existing case in the five specs unchanged (the input defaults to `false`, and the test default `MotionService.animate() === false` means no fold runs in these specs).

Then: `grep -cP "\x08" frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/risk/risk.spec.ts frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts` -- every count 0.

Nothing changes at rest, so there is no width check here: the motion itself is checked at 390, 820, 1023, 1024 and 1440 on the gallery demo (V256-15) and by the mid-motion audit (V256-17).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts \
  frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts \
  frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/risk/risk.spec.ts \
  frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts \
  frontend/src/app/workspaces/watchlist/ticker-detail.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts
git commit -m "feat(ui): live tables opt into row motion -- positions, trades, risk, watchlist, ticker detail (V256-14)"
```

### Task V256-15: Gallery: row-motion and tab-slide demo (audit fixture)

**Model:** sonnet -- a demo section with two buttons, a table and a tab body, plus jsdom tests through real clicks and one call-site guard.

**Files:**
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (template section, four members, one import)
- Modify: `frontend/src/app/workspaces/gallery/gallery.spec.ts` (new `describe` blocks at the end)
- No `.component.scss` change: the section reuses the gallery's existing `sb-panel`, `sb-control-row` and `.section-help`, and every motion rule is global (`styles/_motion.scss`).

**Interfaces:**
- Consumes: V256-13 `DataTable.rowMotion`; V256-3 `TabSlide` (`frontend/src/app/ui/motion/tab-slide.ts`, selector `[sbTabSlide]`, inputs `sbTabSlide` and `slideOrder`, host attribute `data-travel`, child classes `slide-left` / `slide-right`); V256-4 `TabBar` (unchanged API: `tabs`, `active`, `activeChange`); the gallery's existing `GalleryRow`, `tableColumns`, `rowKey`, `Tab`; `callSites()` (`frontend/src/app/ui/testing/call-sites.ts`, exists on main); `EXIT_FALLBACK_MS`; v253 `provideMotion`.
- Produces (ledger, consumed by V256-17): an `sb-panel` with `id="motion-demo"` holding `button[data-demo=add-row]` (text `Add row`), `button[data-demo=remove-row]` (text `Remove row`), an `sb-data-table` with `[rowMotion]="true"` keyed by `id`, and an `sb-tab-bar` whose body carries `[sbTabSlide]`. The gallery is served at **`/ui`** (`app.routes.ts` `path: 'ui'`); the index's Handoff 12 names that route for V256-17's `row-insert` case.

Design of the demo:
- Three seeded rows (`AAPL`, `MSFT`, `NVDA`). `Add row` puts a new row **on top**, so the audit's paused `sb-row-in` frame has the new row sliding while the rows below hold still. `Remove row` removes the top row, so the rows below glide up as it folds.
- `Remove row` is disabled at one row: emptying the table is not a live change (Handoff 5), so the last row would vanish with no fold, and a demo that sometimes does not demonstrate is a trap for a reviewer.
- `[fillPage]="false"` and no pagination: the demo is not about fillers (V256-13's spec covers the hold).
- The tab demo's body children are `<p>` blocks (a transform needs a non-inline box, part 2's rule 2); `demoTabOrder` is built once from `demoTabs` (part 2's rule 4).

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/gallery/gallery.spec.ts`, change the `vitest` import to `import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';` and add:

```ts
import { provideMotion } from '../../ui/motion/motion.service';
import { EXIT_FALLBACK_MS } from '../../ui/motion/exit';
import { callSites } from '../../ui/testing/call-sites';
```

Then append at the end of the file:

```ts
/* Spec v256 §1 "List insert" / "List remove" and "Tab and segment switch":
 * the gallery demo the mid-motion layout audit (V256-17) drives on /ui. */
describe('the gallery motion demo (v256 §1)', () => {
  let fixture: ComponentFixture<Gallery>;
  const settle = () => { fixture.detectChanges(); TestBed.tick(); };
  const demo = (): HTMLElement => (fixture.nativeElement as HTMLElement).querySelector('#motion-demo')!;
  const button = (name: string) => demo().querySelector<HTMLButtonElement>(`button[data-demo=${name}]`)!;
  const shown = () => [...demo().querySelectorAll('tbody tr.row:not(.row-leave), li.compact-row:not(.row-leave)')]
    .map((row) => row.querySelector('td, .compact-cell')!.textContent!.trim());

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({
      animationsEnabled: true,
      providers: [provideZonelessChangeDetection(), provideRouter([]), provideMotion(true),
        { provide: ConnectionStore, useValue: { marketActive: () => true } }],
    });
    fixture = TestBed.createComponent(Gallery);
    settle();
  });
  afterEach(() => vi.useRealTimers());

  it('shows the two labelled buttons and three seeded rows, none moving', () => {
    expect(button('add-row').textContent!.trim()).toBe('Add row');
    expect(button('remove-row').textContent!.trim()).toBe('Remove row');
    expect(shown()).toEqual(['AAPL', 'MSFT', 'NVDA']);
    expect(demo().querySelector('.row-enter, .row-leave')).toBeNull();
  });

  it('slides a new row in on top', () => {
    button('add-row').click();
    settle();
    expect(shown()).toEqual(['AMD', 'AAPL', 'MSFT', 'NVDA']);
    expect(demo().querySelector('.row-enter')!.textContent).toContain('AMD');
  });

  it('folds the top row out, then drops it', () => {
    button('remove-row').click();
    settle();
    expect(demo().querySelector('.row-leave')!.textContent).toContain('AAPL');
    expect(shown()).toEqual(['MSFT', 'NVDA']);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(demo().querySelector('.row-leave')).toBeNull();
    expect(demo().textContent).not.toContain('AAPL');
  });

  it('keeps the last row, so every removal it allows is a live one', () => {
    button('remove-row').click();
    settle();
    button('remove-row').click();
    settle();
    expect(shown()).toEqual(['NVDA']);
    expect(button('remove-row').disabled).toBe(true);
  });

  it('slides the tab body in from the side of travel', () => {
    const tabs = demo().querySelectorAll<HTMLButtonElement>('sb-tab-bar button[role=tab]');
    expect(tabs).toHaveLength(3);
    tabs[1].click();
    settle();
    const body = demo().querySelector<HTMLElement>('[data-demo-body]')!;
    expect(body.classList.contains('sb-tab-slide')).toBe(true);
    expect(body.getAttribute('data-travel')).toBe('right');
    expect(body.querySelector(':scope > [data-demo-panel=two]')!.classList.contains('slide-right')).toBe(true);
  });
});

/* Spec v256 §1; index Handoff 5, Review Focus 1: only tables whose rows
 * change while the reader watches opt in, plus this demo. Analytics,
 * reports and the other tables change rows on a scope or tab change and
 * must stay still. */
describe('row motion call sites (v256 §1)', () => {
  it('is on the five live tables and the gallery demo, nowhere else', () => {
    const sites = callSites().filter(({ source }) => source.includes('[rowMotion]')).map(({ name }) => name).sort();
    expect(sites).toEqual([
      'workspaces/dashboard/positions-table.ts',
      'workspaces/gallery/gallery.ts',
      'workspaces/risk/risk.ts',
      'workspaces/trades/trades.ts',
      'workspaces/watchlist/ticker-detail.ts',
      'workspaces/watchlist/watchlist.ts',
    ]);
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: FAIL. The motion-demo cases fail with `Cannot read properties of null` (no `#motion-demo`), and the call-site case lists the five live tables without `workspaces/gallery/gallery.ts`. Every existing gallery case still passes.

- [ ] **Step 3: Add the demo**

In `frontend/src/app/workspaces/gallery/gallery.ts`:

1. Add `import { TabSlide } from '../../ui/motion/tab-slide';` beside the other `ui/` imports and `TabSlide` to the component's `imports: [...]` array.

2. In the template, directly after the closing `</sb-panel>` of the "Compact rows and row drawer (v179)" section (the panel holding the `[cardsAt]="true"` table) and before `<sb-section-head [heading]="'Content priority (v95)'" …`, insert:

```html
    <!-- -- v256: row and tab motion; the mid-motion layout audit (V256-17)
         clicks Add row here, so keep the ids and data-demo hooks. -------- -->
    <sb-section-head [heading]="'Row and tab motion (v256)'" [level]="2" />
    <sb-panel heading="Rows enter and leave -- spec v256 §1" id="motion-demo">
      <p class="section-help">
        A new row slides down under a brief mint tint; a removed row fades while
        its height closes, so the rows below glide up. Under reduced motion the
        rows appear and vanish at once and only the tint stays.
      </p>
      <sb-control-row>
        <button sb-button variant="secondary" type="button" data-demo="add-row" (click)="addDemoRow()">Add row</button>
        <button
          sb-button
          variant="secondary"
          type="button"
          data-demo="remove-row"
          [disabled]="demoRows().length <= 1"
          (click)="removeDemoRow()"
        >Remove row</button>
      </sb-control-row>
      <sb-data-table
        [rows]="demoRows()"
        [columns]="tableColumns"
        [visible]="['ticker', 'pnl']"
        [rowKey]="rowKey"
        [rowMotion]="true"
        [fillPage]="false"
      />
      <sb-tab-bar [tabs]="demoTabs" [active]="demoTab()" (activeChange)="demoTab.set($event)" />
      <div data-demo-body [sbTabSlide]="demoTab()" [slideOrder]="demoTabOrder">
        @switch (demoTab()) {
          @case ('history') {
            <p class="section-help" data-demo-panel="two">History: the body slid in from the right, the side you moved towards.</p>
          }
          @case ('notes') {
            <p class="section-help" data-demo-panel="three">Notes: one indicator slid under the tab; the page never scrolls sideways.</p>
          }
          @default {
            <p class="section-help" data-demo-panel="one">Positions: pick a tab to the right or the left and watch the direction.</p>
          }
        }
      </div>
    </sb-panel>
```

3. In the `Gallery` class, directly after `protected readonly rowKey = (row: GalleryRow) => row.id;`, add:

```ts
  /** v256 §1 motion demo: rows that enter on top and leave from the top. */
  protected readonly demoRows = signal<GalleryRow[]>([
    { id: 'm1', ticker: 'AAPL', pnl: 42 },
    { id: 'm2', ticker: 'MSFT', pnl: -18 },
    { id: 'm3', ticker: 'NVDA', pnl: 7 },
  ]);
  private demoAdded = 0;
  protected addDemoRow(): void {
    const ticker = DEMO_TICKERS[this.demoAdded % DEMO_TICKERS.length];
    this.demoAdded += 1;
    this.demoRows.update((rows) => [{ id: `m${3 + this.demoAdded}`, ticker, pnl: this.demoAdded * 5 }, ...rows]);
  }
  /** The top row leaves; the last row stays, so every removal is a live change (Handoff 5). */
  protected removeDemoRow(): void {
    this.demoRows.update((rows) => (rows.length > 1 ? rows.slice(1) : rows));
  }
  protected readonly demoTabs: Tab[] = [
    { id: 'positions', label: 'Positions' },
    { id: 'history', label: 'History' },
    { id: 'notes', label: 'Notes' },
  ];
  protected readonly demoTabOrder: readonly string[] = this.demoTabs.map((tab) => tab.id);
  protected readonly demoTab = signal('positions');
```

and at module level, above `interface GalleryRow`:

```ts
/** Tickers the motion demo's Add row cycles through (v256 §1). */
const DEMO_TICKERS = ['AMD', 'TSLA', 'META', 'AMZN', 'GOOG'] as const;
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/data-table/data-table.spec.ts`
Expected: PASS, 0 failed, including `the gallery shows every primitive` and `mounts without throwing`.

Then: `grep -cP "\x08" frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts` -- every count 0.

- [ ] **Step 5: Check the demo in a browser at the five widths**

Start the local instance (part 1's header), then capture the section at rest, after an insert and after a removal:

```bash
node frontend/scripts/browse.mjs shots --out logs/v256-shots/motion-rest --path "/ui" --clip "#motion-demo" --widths 390,820,1023,1024,1440 --base http://localhost:1234
node frontend/scripts/browse.mjs shots --out logs/v256-shots/motion-add --path "/ui" --click "button[data-demo=add-row]" --clip "#motion-demo" --widths 390,820,1023,1024,1440 --base http://localhost:1234
node frontend/scripts/browse.mjs shots --out logs/v256-shots/motion-remove --path "/ui" --click "button[data-demo=remove-row]" --clip "#motion-demo" --widths 390,820,1023,1024,1440 --base http://localhost:1234
```

Read the clipped PNGs (never full-page shots, `docs/claude/ui-design.md`). Expected at every width: phone cards at 390, a table from 820; after `Add row` four rows with `AMD` on top and no leftover tint (the click waits 800ms, past the 600ms tint); after `Remove row` two rows with no gap, no half-faded row and no stray fold padding; the buttons wrap rather than overflow at 390; the tab strip and its body fit the panel. Then open `/ui` in a headed Playwright session at 1440 and at 390, click `Add row` and `Remove row` a few times quickly and switch the demo tabs both ways: rows slide and fold without the rows below jumping, and the page never scrolls sideways. A defect here is fixed in the task that owns it (V256-11 CSS, V256-12 fold, V256-13 wiring) before this commit; `logs/` is gitignored.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts
git commit -m "feat(ui): gallery row and tab motion demo, the mid-motion audit's fixture (V256-15)"
```

