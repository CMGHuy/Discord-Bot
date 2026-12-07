# v256 plan, part 1: page enter and tab primitives

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-27-v256-page-tab-and-list-transitions-design.md](../../specs/implemented/2026-11-27-v256-page-tab-and-list-transitions-design.md)
**Index:** [2026-11-27-v256-page-tab-and-list-transitions_0-index.md](2026-11-27-v256-page-tab-and-list-transitions_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the Handoff decisions apply to every task here.

All paths are relative to the plan's worktree root. Files marked "created by V252-n / V253-n" do not exist on `main` until those plans merge; V256-1 Step 1 proves they do before anything else runs. Run every command from the worktree root, never `cd` into a sub-folder first.

Local browser instance (used by V256-1 Step 8 and the width checks of V256-4/V256-5): `/replicate-prod-db`, `npm --prefix frontend run build`, copy `frontend/dist/frontend/browser/.` over `swingbot/admin/static/app` (gitignored; `admin_ui.py` serves that copy, not `dist`), `python admin_ui.py`, then sign in once with `node frontend/scripts/browse.mjs login --base http://localhost:1234` (it loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` itself; never print them). In a worktree, its gitignored `.env` must point `DATABASE_URL` at the shared `swing-db` replica, because `.env` wins over the process environment.

# Phase 1: Page enter and the tab primitives

### Task V256-1: Dependency check; page enter: route sections fade up in order

**Model:** sonnet -- a dependency gate plus CSS and one template binding against fixed v253 contracts; no cross-module design.

**Files:**
- Modify: `frontend/src/app/shell/shell.html` (`.workspace-content` gains `[attr.data-route-enter]`)
- Modify: `frontend/src/app/shell/shell.spec.ts`
- Modify (created by V252-4, block by V253-5): `frontend/src/styles/_motion.scss` (`sb-enter-up`, the stagger rules, one reduced-motion line and its comment line)
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (`KEYFRAMES` gains `'sb-enter-up'`, new `describe`, `STAGGER_STEPS`)

**Interfaces:**
- Consumes (v253 V253-10): `RouteLoadingService.entering: Signal<boolean>` (true for `ROUTE_ENTER_MS` = 750ms after a `NavigationEnd` that is neither a background refresh nor a same-path navigation). Shell already injects it as `protected readonly routeLoading` (`shell.ts`). V253-5: `reducedMotionBlock(css)` in `ui/testing/style-rules.ts`. V253-6: tokens `--dur-enter` (450ms), `--stagger` (60ms), `--ease-out`. Spec helpers already in `motion-css.spec.ts`: `MOTION` (the uncommented `_motion.scss` source), `rules`, `splitList`, `bodiesFor`, `keyframeList`, `KEYFRAMES`.
- Produces: `[attr.data-route-enter]` on `.workspace-content` (`''` while `routeLoading.entering()`, otherwise absent); keyframe `sb-enter-up`; `const STAGGER_STEPS = 5` in `motion-css.spec.ts`.

Why the selector names five classes and not `.slot`: `sb-page`'s header is `<header class="bar">` (no `slot` class), and `.actions.slot` sits inside it. The five direct children in DOM order are `.bar`, `.scope`, `.kpis`, `.primary`, `.secondary` (`ui/page.ts`). Delays are fixed per class (0..4 steps), so an empty slot (`.slot:empty { display: none }`) leaves a 60ms gap rather than shifting the rest; the largest delay is 4 x 60 = 240ms, inside the 300ms cap, and the last section ends at 240 + 450 = 690ms, before `entering` turns off at 750ms, so removing the attribute never cuts a running fade. `sb-section-tabs` is a sibling of the routed page inside `.workspace-content`, not inside `sb-page`, so it never fades (index Architecture). Nothing is recorded in `MotionStarts` (Handoff 3).

- [ ] **Step 1: Dependency check (stops the plan when v252 or v253 is missing)**

```bash
missing=0
for f in frontend/src/styles/_motion.scss frontend/src/app/ui/testing/component-css.ts \
         frontend/src/app/ui/layout.tab-bar.component.scss frontend/src/app/ui/segmented.component.scss \
         frontend/src/app/shell/section-tabs.component.scss frontend/src/app/shell/shell.component.scss \
         frontend/src/app/ui/data-table/data-table.component.scss; do
  git ls-files --error-unmatch "$f" >/dev/null 2>&1 || { echo "missing $f"; missing=1; }
done
if git ls-files --error-unmatch frontend/src/styles/motion.css >/dev/null 2>&1; then echo "still present frontend/src/styles/motion.css"; missing=1; fi
check() { git grep -q -e "$2" -- "$1" || { echo "no '$2' in $1"; missing=1; }; }
check frontend/src/app/routing/route-loading.service.ts 'readonly entering'
check frontend/src/app/ui/testing/style-rules.ts 'export function reducedMotionBlock'
check frontend/src/app/ui/motion/motion.service.ts 'readonly animate'
check frontend/src/app/ui/motion-css.spec.ts 'COLLAPSE_KEYFRAMES'
check frontend/src/styles/_tokens.scss '--stagger:'
check frontend/src/styles/_tokens.scss '--dur-enter:'
[ "$missing" = 0 ] && echo "V256 START OK" || echo "BLOCKED"
```

Expected: `V256 START OK`. Anything else: stop and return `BLOCKED: v252/v253 not merged` with the printed lines; no later step runs. If only a `.component.scss` name differs (v252 named it otherwise), run `git ls-files frontend/src/app/ui | grep -E "layout|segmented"` and `git ls-files frontend/src/app/shell | grep section-tabs`, and return `BLOCKED` naming the real file so the controller corrects the ledger.

- [ ] **Step 2: Write the failing CSS tests**

In `frontend/src/app/ui/motion-css.spec.ts`, append `'sb-enter-up',` as the last entry of the `KEYFRAMES` array (after the entries v253 added), and append this block at the end of the file:

```ts
/* Spec v256 §1 "Page enter": a new route's sb-page sections fade up 8px in
 * DOM order, --stagger apart, capped at STAGGER_STEPS steps. The attribute
 * the shell sets while RouteLoadingService.entering() is the only trigger:
 * without [data-route-enter] nothing animates, so a background refresh, a
 * same-URL reload or a tab switch (a query-param navigation) stays still. */
const STAGGER_STEPS = 5;
const PAGE_SECTIONS = ['.bar', '.scope', '.kpis', '.primary', '.secondary'];
const ENTER_TARGET = `[data-route-enter] sb-page > :is(${PAGE_SECTIONS.join(', ')})`;

describe('page enter (v256 §1)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));
  const enterRules = rules(MOTION).filter(({ selector }) => selector.startsWith('[data-route-enter]'));
  const delayOf = (section: string) => bodiesFor(MOTION, `[data-route-enter] sb-page > ${section}`).join(' ');

  it('fades up 8px from transparent, on transform and opacity only', () => {
    expect(frames['sb-enter-up']).toBe('from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; }');
  });

  it('runs on the five sb-page sections, held at its start through the delay', () => {
    expect(bodiesFor(MOTION, ENTER_TARGET)).toEqual(['animation: sb-enter-up var(--dur-enter) var(--ease-out) backwards;']);
  });

  it('staggers the sections in DOM order, one --stagger apart', () => {
    expect(PAGE_SECTIONS.map(delayOf)).toEqual(PAGE_SECTIONS.map((_, i) => `animation-delay: calc(var(--stagger) * ${i});`));
  });

  it(`caps the stagger below ${STAGGER_STEPS} steps, so no delay reaches 300ms`, () => {
    const steps = enterRules.flatMap(({ body }) => [...body.matchAll(/calc\(var\(--stagger\) \* (\d+)\)/g)].map((m) => Number(m[1])));
    expect(steps).toHaveLength(PAGE_SECTIONS.length);
    expect(Math.max(...steps)).toBeLessThan(STAGGER_STEPS);
  });

  it('targets sb-page sections only: never the section tabs or a nested panel', () => {
    const targets = enterRules.flatMap(({ selector }) => splitList(selector));
    expect(targets.length).toBeGreaterThan(0);
    expect(targets.filter((selector) => !selector.startsWith('[data-route-enter] sb-page > '))).toEqual([]);
    expect(MOTION).not.toMatch(/data-route-enter[^{]*sb-section-tabs/);
  });

  it('turns the fade-up off under reduced motion: the sections appear at once', () => {
    expect(bodiesFor(reducedMotionBlock(MOTION), `:root ${ENTER_TARGET}`)).toEqual(['animation: none;']);
  });
});
```

- [ ] **Step 3: Write the failing shell test**

In `frontend/src/app/shell/shell.spec.ts`, first give every existing `RouteLoadingService` stub the new signal (the shell template reads it, so a stub without it throws `routeLoading.entering is not a function`):

```bash
git grep -n "overrideProvider(RouteLoadingService" -- frontend/src/app/shell/shell.spec.ts
```

For each hit, add `entering: signal(false)` to the stub object one line above it, e.g. `const routeLoading = { visible: signal(false), label: signal('Loading Trades'), entering: signal(false) };`. Then add this test inside `describe('shell navigation', …)`, directly after V253-10's route-bar test:

```ts
  it('marks the outlet host while a new route is entering, and only then (v256 §1)', () => {
    const routeLoading = { visible: signal(false), label: signal(''), entering: signal(false) };
    TestBed.overrideProvider(RouteLoadingService, { useValue: routeLoading });
    const f = createShell();
    f.detectChanges();
    const content = () => (f.nativeElement as HTMLElement).querySelector('.workspace-content')!;
    expect(content().hasAttribute('data-route-enter')).toBe(false);
    routeLoading.entering.set(true);
    f.detectChanges();
    expect(content().getAttribute('data-route-enter')).toBe('');
    // sb-section-tabs is chrome beside the routed page, not a stagger target.
    expect(content().querySelector(':scope > sb-section-tabs')).not.toBeNull();
    routeLoading.entering.set(false);
    f.detectChanges();
    expect(content().hasAttribute('data-route-enter')).toBe(false);
  });
```

- [ ] **Step 4: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts --include src/app/shell/shell.spec.ts`
Expected: FAIL. `defines every keyframe exactly once` (no `sb-enter-up` yet), every `page enter (v256 §1)` case, and the new shell case (`data-route-enter` absent after `entering.set(true)`).

- [ ] **Step 5: Add the keyframe, the stagger rules and the reduced-motion line**

In `frontend/src/styles/_motion.scss`, append after the last `@keyframes` block (keep keyframes together; do not touch v253's rules):

```scss
/* v256 §1 page enter: a new route's sb-page sections fade up 8px in DOM
 * order, --stagger apart. The shell sets [data-route-enter] on the outlet
 * host while RouteLoadingService.entering() (750ms) -- never for a
 * background refresh, a same-URL reload or a tab switch. `backwards` holds
 * each section at the `from` state through its delay, so no section shows
 * at full opacity first; nothing is left on the element afterwards. */
@keyframes sb-enter-up {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: none; }
}
[data-route-enter] sb-page > :is(.bar, .scope, .kpis, .primary, .secondary) { animation: sb-enter-up var(--dur-enter) var(--ease-out) backwards; }
[data-route-enter] sb-page > .bar { animation-delay: calc(var(--stagger) * 0); }
[data-route-enter] sb-page > .scope { animation-delay: calc(var(--stagger) * 1); }
[data-route-enter] sb-page > .kpis { animation-delay: calc(var(--stagger) * 2); }
[data-route-enter] sb-page > .primary { animation-delay: calc(var(--stagger) * 3); }
[data-route-enter] sb-page > .secondary { animation-delay: calc(var(--stagger) * 4); }
```

Each selector stays on one line: the spec collapses whitespace but matches the `:is(…)` list verbatim.

Inside the one `@media (prefers-reduced-motion: reduce)` block, append as its last rule:

```scss
  :root [data-route-enter] sb-page > :is(.bar, .scope, .kpis, .primary, .secondary) { animation: none; }
```

and in the comment list above the block add one line under the existing entries (same column layout):

```text
 *   page enter (v256)        none: the sections appear at once
```

- [ ] **Step 6: Bind the attribute in the shell**

In `frontend/src/app/shell/shell.html`, change the opening tag of `.workspace-content` (it keeps V253-10's `inert` binding as it is):

```html
        <div class="workspace-content" [attr.inert]="routeLoading.visible() ? '' : null"
             [attr.data-route-enter]="routeLoading.entering() ? '' : null">
```

(If V253-10 changed the `inert` expression, keep its version and only add the second attribute line.)

- [ ] **Step 7: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts --include src/app/shell/shell.spec.ts --include src/app/routing/route-loading.service.spec.ts --include src/app/ui/motion-home.spec.ts`
Expected: PASS, 0 failed. `route-loading.service.spec.ts` (V253-10's `entering (v253 §4)` cases) is the proof that a background refresh and a same-path navigation never raise `entering`, so never set the attribute. `motion-home.spec.ts` confirms the new `animation:` name is a keyframe defined in `_motion.scss` and there is still exactly one reduced-motion block.

Then: `grep -cP "\x08" frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts frontend/src/app/shell/shell.spec.ts` -- every count 0.

- [ ] **Step 8: Browser check: no full-opacity first frame (Handoff 4)**

Build and serve the local instance (part header), then save this probe as `logs/v256/page-enter-probe.mjs` (`logs/` is gitignored; do not commit it):

```js
// v256 V256-1: the first frame of a new route must show the header section
// faded (backwards fill), with [data-route-enter] already on the outlet host.
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const { chromium } = createRequire(join(process.cwd(), 'frontend/package.json'))('playwright');
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const BASE = 'http://localhost:1234';
const results = [];
for (const width of [390, 820, 1023, 1024, 1440]) {
  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: true, viewport: { width, height: 900 }, serviceWorkers: 'block', reducedMotion: 'no-preference',
  });
  const page = ctx.pages()[0] ?? (await ctx.newPage());
  await page.goto(`${BASE}/dashboard`, { waitUntil: 'networkidle' });
  await page.locator('sb-page').first().waitFor();
  const first = await page.evaluate(() => new Promise((resolve) => {
    const old = document.querySelector('sb-page');
    const prefix = location.pathname.replace(/\/dashboard.*$/, '');
    const watch = new MutationObserver(() => {
      const fresh = [...document.querySelectorAll('sb-page')].find((p) => p !== old);
      if (!fresh) return;
      watch.disconnect();
      requestAnimationFrame(() => resolve({
        opacity: Number(getComputedStyle(fresh.querySelector(':scope > .bar')).opacity),
        entering: document.querySelector('.workspace-content[data-route-enter]') !== null,
      }));
    });
    watch.observe(document.body, { childList: true, subtree: true });
    history.pushState({}, '', `${prefix}/insights/analytics`);
    dispatchEvent(new PopStateEvent('popstate'));
  }));
  results.push({ width, ...first });
  await ctx.close();
}
console.log(JSON.stringify(results));
process.exit(results.some((r) => !r.entering || r.opacity > 0.5) ? 1 : 0);
```

Run: `node logs/v256/page-enter-probe.mjs`
Expected: exit 0, five rows each with `"entering":true` and `opacity` well below 0.5. Exit 1 at any width: stop and return `BLOCKED: page-enter first frame` with the printed JSON (Handoff 4: never move the trigger to fix it).

- [ ] **Step 9: Commit**

```bash
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): new route's page sections fade up in order while entering (V256-1)"
```

### Task V256-2: Indicator helpers; indicator and slide CSS

**Model:** sonnet -- pure helpers and global CSS with exact pins; the contracts are fixed by the ledger.

**Files:**
- Create: `frontend/src/app/ui/motion/indicator.ts`
- Create: `frontend/src/app/ui/motion/indicator.spec.ts`
- Modify (created by V252-4): `frontend/src/styles/_motion.scss` (`.sb-indicator`, `.sb-indicator.ready`, `.sb-tab-slide`, `sb-slide-from-left`, `sb-slide-from-right`, two reduced-motion lines and their comment lines)
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (`KEYFRAMES` gains two names, new `describe`)

**Interfaces:**
- Consumes: V256-1's `motion-css.spec.ts` state (`KEYFRAMES` ends with `'sb-enter-up'`); helpers `MOTION`, `uncomment`, `rules`, `bodiesFor`, `blocksOf`, `keyframeList`, `reducedMotionBlock`, `compileScssFile` (imported there by V253-5). Tokens `--dur-slow` (260ms), `--ease-out`, `--space-10`. v252's `phone` mixin (`max-width: 639px`) from `@use 'sb' as *;`.
- Produces (ledger): `type Travel = 'left' | 'right'`; `travelOf(previous: number, next: number): Travel | null`; `interface IndicatorBox { left: number; width: number }`; `indicatorTransform(box: IndicatorBox): string` -> `translateX(<left>px) scaleX(<width>)`; `measureIndicator(active: HTMLElement | null): IndicatorBox | null`; CSS classes `sb-indicator`, `ready`, `sb-tab-slide`, `slide-left`, `slide-right`; CSS variable `--slide-dx`.
- Produces (part-internal, used by V256-5 only): `observeResize(targets: readonly Element[], onResize: () => void): () => void` (the disconnect; a no-op without `ResizeObserver` or targets).

Direction words: `travel` is where the reader moved. Choosing a tab to the right of the current one is `'right'`, so the new content comes in from the right (`slide-right` -> `sb-slide-from-right`, starting at `+--slide-dx`).

- [ ] **Step 1: Write the failing helper tests**

Create `frontend/src/app/ui/motion/indicator.spec.ts`:

```ts
import { afterEach, describe, expect, it, vi } from 'vitest';

import { indicatorTransform, measureIndicator, observeResize, travelOf } from './indicator';

/* Spec v256 §1 "Tab and segment switch": one indicator moved by transform,
 * measured from layout; the tab body slides from the side of travel. */
describe('travelOf (v256 §1)', () => {
  it('reads a move to a later tab as right and to an earlier one as left', () => {
    expect(travelOf(0, 2)).toBe('right');
    expect(travelOf(3, 1)).toBe('left');
  });

  it('has no travel for the same tab or an unknown one', () => {
    expect(travelOf(1, 1)).toBeNull();
    expect(travelOf(-1, 2)).toBeNull();
    expect(travelOf(2, -1)).toBeNull();
    expect(travelOf(-1, -1)).toBeNull();
  });
});

describe('indicatorTransform (v256 §1)', () => {
  it('moves the 1px bar to the left edge and scales it to the width', () => {
    expect(indicatorTransform({ left: 24, width: 96 })).toBe('translateX(24px) scaleX(96)');
    expect(indicatorTransform({ left: 0, width: 40 })).toBe('translateX(0px) scaleX(40)');
  });

  it('keeps fractional layout values as they are', () => {
    expect(indicatorTransform({ left: 10.5, width: 80.25 })).toBe('translateX(10.5px) scaleX(80.25)');
  });
});

describe('measureIndicator (v256 §1)', () => {
  const sized = (left: number, width: number) => {
    const el = document.createElement('button');
    Object.defineProperty(el, 'offsetLeft', { configurable: true, value: left });
    Object.defineProperty(el, 'offsetWidth', { configurable: true, value: width });
    return el;
  };

  it('reads the active element from layout', () => {
    expect(measureIndicator(sized(130, 88))).toEqual({ left: 130, width: 88 });
  });

  it('has nothing to place without an active element or before it has a width', () => {
    expect(measureIndicator(null)).toBeNull();
    expect(measureIndicator(sized(0, 0))).toBeNull();
    expect(measureIndicator(document.createElement('button'))).toBeNull(); // jsdom: no layout
  });
});

describe('observeResize (v256 §1)', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('is a no-op without ResizeObserver, as in jsdom', () => {
    vi.stubGlobal('ResizeObserver', undefined);
    const stop = observeResize([document.createElement('div')], () => undefined);
    expect(() => stop()).not.toThrow();
  });

  it('observes every target, calls back on resize and disconnects', () => {
    const observe = vi.fn();
    const disconnect = vi.fn();
    let fire: (() => void) | undefined;
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { fire = () => callback([], this as unknown as ResizeObserver); }
      observe = observe;
      disconnect = disconnect;
    });
    const onResize = vi.fn();
    const targets = [document.createElement('div'), document.createElement('button')];
    const stop = observeResize(targets, onResize);
    expect(observe.mock.calls.map(([target]) => target)).toEqual(targets);
    fire?.();
    expect(onResize).toHaveBeenCalledTimes(1);
    stop();
    expect(disconnect).toHaveBeenCalledTimes(1);
  });

  it('creates no observer for an empty target list', () => {
    const made = vi.fn();
    vi.stubGlobal('ResizeObserver', class { constructor() { made(); } observe() {} disconnect() {} });
    observeResize([], () => undefined)();
    expect(made).not.toHaveBeenCalled();
  });
});
```

- [ ] **Step 2: Write the failing CSS tests**

In `frontend/src/app/ui/motion-css.spec.ts`, append `'sb-slide-from-left', 'sb-slide-from-right',` to the end of `KEYFRAMES` (after `'sb-enter-up'`), and append at the end of the file:

```ts
/* Spec v256 §1 "Tab and segment switch": one indicator element moved by a
 * transform transition that only `.ready` carries (no slide in from 0 on
 * mount), and a clipping tab body whose children slide --slide-dx (16px,
 * 12px on a phone) from the side of travel. */
describe('tab indicator and tab slide (v256 §1)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));
  const COMPILED = uncomment(compileScssFile('styles/_motion.scss'));

  it('positions one 1px indicator that scales from its left edge', () => {
    expect(bodiesFor(MOTION, '.sb-indicator')).toEqual(['position: absolute; left: 0; width: 1px; transform-origin: 0 0; pointer-events: none;']);
  });

  it('slides the indicator only once it is ready, on transform alone', () => {
    expect(bodiesFor(MOTION, '.sb-indicator.ready')).toEqual(['transition: transform var(--dur-slow) var(--ease-out);']);
  });

  it('clips the tab body so a slide never widens the page, keeping halos and focus rings visible', () => {
    // Second body: the phone override (raw source; the compiled check below proves it sits in the phone query).
    expect(bodiesFor(MOTION, '.sb-tab-slide')).toEqual([
      '--slide-dx: 16px; overflow: clip; overflow-clip-margin: var(--space-10);',
      '--slide-dx: 12px;',
    ]);
  });

  it('slides 12px on a phone', () => {
    expect(bodiesFor(blocksOf(COMPILED, '@media (max-width: 639px)'), '.sb-tab-slide')).toEqual(['--slide-dx: 12px;']);
  });

  it('slides in from the side of travel by --slide-dx, on transform and opacity only', () => {
    expect(frames['sb-slide-from-right']).toBe('from { opacity: 0; transform: translateX(var(--slide-dx)); } to { opacity: 1; transform: none; }');
    expect(frames['sb-slide-from-left']).toBe('from { opacity: 0; transform: translateX(calc(-1 * var(--slide-dx))); } to { opacity: 1; transform: none; }');
    expect(bodiesFor(MOTION, '.sb-tab-slide > .slide-right')).toEqual(['animation: sb-slide-from-right var(--dur-slow) var(--ease-out);']);
    expect(bodiesFor(MOTION, '.sb-tab-slide > .slide-left')).toEqual(['animation: sb-slide-from-left var(--dur-slow) var(--ease-out);']);
  });

  it('under reduced motion swaps the content and makes the indicator jump', () => {
    const block = reducedMotionBlock(MOTION);
    expect(bodiesFor(block, ':root .sb-tab-slide > .slide-right')).toEqual(['animation: none;']);
    expect(bodiesFor(block, ':root .sb-tab-slide > .slide-left')).toEqual(['animation: none;']);
    expect(bodiesFor(block, ':root .sb-indicator.ready')).toEqual(['transition: none;']);
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/indicator.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: FAIL. `indicator.spec.ts` cannot resolve `./indicator`; the keyframe-list case and every `tab indicator and tab slide` case fail.

- [ ] **Step 4: Write the helpers**

Create `frontend/src/app/ui/motion/indicator.ts`:

```ts
/**
 * The one sliding indicator of a tab strip or segmented control, and the
 * side a tab body slides in from (spec v256 §1 "Tab and segment switch").
 *
 * The indicator is a 1px-wide absolutely positioned span with
 * `transform-origin: 0 0`, moved by `translateX(left) scaleX(width)`: one
 * compositor-only property, transitioned only while it carries `.ready`
 * (styles/_motion.scss), so it never slides in from the left edge on mount.
 * It is measured from the active element's offsetLeft/offsetWidth -- layout,
 * never index x width -- because phone segments flex and late fonts widen
 * tabs after the first paint.
 */

/** Where the reader moved: towards a later tab is 'right'. */
export type Travel = 'left' | 'right';

/** The active element's box inside the strip, in px. */
export interface IndicatorBox { left: number; width: number; }

/** The travel from tab index `previous` to `next`; null when either is unknown (< 0) or they are equal. */
export function travelOf(previous: number, next: number): Travel | null {
  if (previous < 0 || next < 0 || previous === next) return null;
  return next > previous ? 'right' : 'left';
}

/** The transform that lays the 1px indicator over `box`. */
export function indicatorTransform(box: IndicatorBox): string {
  return `translateX(${box.left}px) scaleX(${box.width})`;
}

/** The active element's box, or null when there is none or it has no width yet. */
export function measureIndicator(active: HTMLElement | null): IndicatorBox | null {
  if (!active) return null;
  const width = active.offsetWidth;
  return width > 0 ? { left: active.offsetLeft, width } : null;
}

/** Calls `onResize` when any target changes size; returns the disconnect. A no-op without ResizeObserver (jsdom) or targets. */
export function observeResize(targets: readonly Element[], onResize: () => void): () => void {
  if (typeof ResizeObserver === 'undefined' || targets.length === 0) return () => undefined;
  const observer = new ResizeObserver(() => onResize());
  targets.forEach((target) => observer.observe(target));
  return () => observer.disconnect();
}
```

- [ ] **Step 5: Add the CSS**

At the top of `frontend/src/styles/_motion.scss`, check for a `@use 'sb' as *;` line. If there is none, add it as the first line (Sass requires every `@use` before the first rule; `sb` only forwards mixins and emits no CSS). Then append after the `sb-enter-up` rules from V256-1:

```scss
/* v256 §1 tab and segment switch. One indicator per strip: a 1px span the
 * component moves with translateX(left) scaleX(width). It transitions only
 * once it carries .ready, which the component adds after its first measure,
 * so it never slides in from 0 on mount. */
.sb-indicator {
  position: absolute;
  left: 0;
  width: 1px;
  transform-origin: 0 0;
  pointer-events: none;
}
.sb-indicator.ready { transition: transform var(--dur-slow) var(--ease-out); }

/* The tab body ([sbTabSlide]) clips its sliding children: overflow: clip
 * adds no scroll width and is not a scroll container, so thead th sticky
 * still works; the 10px margin keeps v253's halo and focus rings visible. */
.sb-tab-slide {
  --slide-dx: 16px;
  overflow: clip;
  overflow-clip-margin: var(--space-10);
}
@include phone {
  .sb-tab-slide { --slide-dx: 12px; }
}
@keyframes sb-slide-from-right {
  from { opacity: 0; transform: translateX(var(--slide-dx)); }
  to { opacity: 1; transform: none; }
}
@keyframes sb-slide-from-left {
  from { opacity: 0; transform: translateX(calc(-1 * var(--slide-dx))); }
  to { opacity: 1; transform: none; }
}
.sb-tab-slide > .slide-right { animation: sb-slide-from-right var(--dur-slow) var(--ease-out); }
.sb-tab-slide > .slide-left { animation: sb-slide-from-left var(--dur-slow) var(--ease-out); }
```

Inside the one `@media (prefers-reduced-motion: reduce)` block, append after V256-1's line:

```scss
  :root .sb-tab-slide > .slide-right, :root .sb-tab-slide > .slide-left { animation: none; }
  :root .sb-indicator.ready { transition: none; }
```

and in the comment list above the block add, under V256-1's line:

```text
 *   tab body slide (v256)    none: the new tab's content swaps in place
 *   tab indicator (v256)     jumps to the chosen tab, no slide
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/indicator.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: PASS, 0 failed. `scss-rules.spec.ts` (v252) confirms the phone override uses the mixin and the raw `transition` stays inside `_motion.scss`; the compositor gate passes because both slide keyframes animate only `opacity` and `transform`.

Then: `grep -cP "\x08" frontend/src/app/ui/motion/indicator.ts frontend/src/app/ui/motion/indicator.spec.ts frontend/src/app/ui/motion-css.spec.ts frontend/src/styles/_motion.scss` -- every count 0.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/motion/indicator.ts frontend/src/app/ui/motion/indicator.spec.ts frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): sliding tab indicator helpers and the clipped tab-slide CSS (V256-2)"
```

### Task V256-3: `sbTabSlide` directive: clip container, travel, restart

**Model:** sonnet -- one small directive with signal and after-render timing, tested in jsdom through classes and attributes.

**Files:**
- Create: `frontend/src/app/ui/motion/tab-slide.ts`
- Create: `frontend/src/app/ui/motion/tab-slide.spec.ts`

**Interfaces:**
- Consumes: V256-2 `Travel`, `travelOf` (`ui/motion/indicator.ts`); V256-2 CSS `.sb-tab-slide` (clip, `--slide-dx`), `.sb-tab-slide > .slide-right|.slide-left` (the animations), the reduced-motion lines.
- Produces (ledger): `TabSlide` -- selector `[sbTabSlide]`; `sbTabSlide = input.required<string>()` (the active tab key); `slideOrder = input.required<readonly string[]>()` (tab keys in strip order); host class `sb-tab-slide`; host attribute `data-travel` = the last `Travel`, absent until the first slide. The first value never slides; a key missing from `slideOrder` (or a repeat of the same key) slides nothing. On each slide it restarts `slide-<travel>` on the host's element children after the new content has rendered, and takes the class off at that child's own `sb-slide-from-*` `animationend`.
- Caller rules for part 2 (V256-6 ... V256-10): put `[sbTabSlide]` on the element that wraps the tab body only, never the strip; its direct element children are what slide, so they must not be `display: inline` (a transform does not apply to an inline box; a component host with no `:host { display: … }` is inline). The directive does not read `MotionService`: under OS reduced motion the CSS block sets the animation to `none`, the class is harmless and the content simply swaps.

Why after render: the key changes in the parent's change detection, before the new `@switch` branch exists. The effect only records the travel and bumps a counter; an `afterRenderEffect` keyed on that counter touches the DOM once the new children are in place. One forced reflow (`host.offsetWidth`) between removing and re-adding the class restarts an animation on a child that survived the switch (the positions table's `sb-async`, whose rows change but whose element stays).

- [ ] **Step 1: Re-check that nothing fixed-position lives in a tab body (Handoff 11)**

```bash
git grep -n "position: fixed" -- frontend/src/app/workspaces/analytics frontend/src/app/workspaces/reports \
  frontend/src/app/workspaces/system frontend/src/app/workspaces/watchlist \
  'frontend/src/app/workspaces/trades/trade-detail*' 'frontend/src/app/workspaces/dashboard/positions-table*' \
  'frontend/src/app/workspaces/dashboard/panels/market-movers*' frontend/src/app/workspaces/calendar/day
```

Expected: no output. A transformed ancestor re-anchors `position: fixed` descendants while it slides. A hit that is not inside a `<dialog>` or a native `popover` (both top layer, unaffected): stop and return `BLOCKED: position: fixed under a tab body` with the lines.

- [ ] **Step 2: Write the failing tests**

Create `frontend/src/app/ui/motion/tab-slide.spec.ts`:

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { TabSlide } from './tab-slide';

@Component({
  imports: [TabSlide],
  template: `
    <div class="body" [sbTabSlide]="tab()" [slideOrder]="order()">
      @switch (tab()) {
        @case ('one') { <section class="pane">One</section> }
        @case ('two') { <section class="pane">Two</section> }
        @default { <section class="pane">Other <i class="deep"></i></section> }
      }
    </div>`,
})
class SwitchHost {
  readonly order = signal<readonly string[]>(['one', 'two', 'three']);
  readonly tab = signal('one');
}

@Component({
  imports: [TabSlide],
  template: `<div class="body" [sbTabSlide]="tab()" [slideOrder]="order"><p class="kept">{{ tab() }}</p></div>`,
})
class KeptHost {
  readonly order = ['one', 'two', 'three'];
  readonly tab = signal('one');
}

/* Spec v256 §1 "Tab and segment switch": the tab body slides in from the
 * side the reader moved towards, inside a clipping container. jsdom runs
 * no CSS animation, so the slide is asserted through the class and the
 * data-travel attribute the CSS keys on (V256-2). */
describe('TabSlide (v256 §1)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  async function settle<T>(fixture: ComponentFixture<T>): Promise<void> {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  async function mount<T>(type: new () => T): Promise<ComponentFixture<T>> {
    const fixture = TestBed.createComponent(type);
    await settle(fixture);
    return fixture;
  }

  const body = (f: ComponentFixture<unknown>) => (f.nativeElement as HTMLElement).querySelector('.body') as HTMLElement;
  const pane = (f: ComponentFixture<unknown>) => body(f).querySelector(':scope > .pane') as HTMLElement;
  const slideEnd = (target: Element, animationName: string) =>
    target.dispatchEvent(Object.assign(new Event('animationend', { bubbles: true }), { animationName }));

  it('makes its host the clipping container and slides nothing on the first value', async () => {
    const f = await mount(SwitchHost);
    expect(body(f).classList).toContain('sb-tab-slide');
    expect(body(f).classList).toContain('body');
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    expect(pane(f).className).toBe('pane');
  });

  it('slides the new tab in from the right when the reader moves right', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('three');
    await settle(f);
    expect(body(f).getAttribute('data-travel')).toBe('right');
    expect(body(f).querySelectorAll(':scope > .pane')).toHaveLength(1);
    expect(pane(f).classList).toContain('slide-right');
  });

  it('slides from the left when the reader moves back', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('three');
    await settle(f);
    f.componentInstance.tab.set('one');
    await settle(f);
    expect(body(f).getAttribute('data-travel')).toBe('left');
    expect(pane(f).classList).toContain('slide-left');
    expect(pane(f).classList).not.toContain('slide-right');
  });

  it('restarts the slide on a child that survives the switch', async () => {
    const f = await mount(KeptHost);
    const kept = body(f).querySelector('.kept') as HTMLElement;
    const removed = vi.spyOn(kept.classList, 'remove');
    f.componentInstance.tab.set('two');
    await settle(f);
    f.componentInstance.tab.set('three');
    await settle(f);
    expect(body(f).querySelector('.kept')).toBe(kept);
    expect(removed).toHaveBeenCalledTimes(2);
    expect(removed).toHaveBeenLastCalledWith('slide-left', 'slide-right');
    expect(kept.classList).toContain('slide-right');
    f.componentInstance.tab.set('one');
    await settle(f);
    expect([...kept.classList].filter((c) => c.startsWith('slide-'))).toEqual(['slide-left']);
  });

  it('slides nothing for a key missing from the order, or for the same key again', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('unlisted');
    await settle(f);
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    expect(pane(f).className).toBe('pane');
    f.componentInstance.tab.set('one');
    await settle(f);
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    f.componentInstance.tab.set('one');
    await settle(f);
    expect(pane(f).className).toBe('pane');
  });

  it('does not slide when only the order changes', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.order.set(['three', 'two', 'one']);
    await settle(f);
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    expect(pane(f).className).toBe('pane');
  });

  it("takes the class off at the child's own slide end, and only then", async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('three');
    await settle(f);
    slideEnd(pane(f).querySelector('.deep')!, 'sb-slide-from-right'); // a grandchild's event
    slideEnd(pane(f), 'sb-att-halo'); // another animation on the child
    expect(pane(f).classList).toContain('slide-right');
    slideEnd(pane(f), 'sb-slide-from-right');
    expect(pane(f).className).toBe('pane');
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/tab-slide.spec.ts`
Expected: FAIL, cannot resolve `./tab-slide`.

- [ ] **Step 4: Write the directive**

Create `frontend/src/app/ui/motion/tab-slide.ts`:

```ts
import { Directive, ElementRef, afterRenderEffect, effect, inject, input, signal, untracked } from '@angular/core';

import { Travel, travelOf } from './indicator';

const SLIDE_CLASSES = ['slide-left', 'slide-right'] as const;

/**
 * The tab body that slides (spec v256 §1 "Tab and segment switch"). Put it
 * on the element wrapping a tab's content -- never the strip. Its host is
 * the clipping container (`.sb-tab-slide`: overflow: clip, --slide-dx, in
 * styles/_motion.scss), so the page never scrolls sideways mid-slide.
 *
 * When the active key moves along `slideOrder` it sets `data-travel` and
 * restarts `slide-left`/`slide-right` on its element children once the new
 * content has rendered. The first key, a repeat and a key not in the order
 * slide nothing. Under OS reduced motion the CSS turns the animation off.
 */
@Directive({
  selector: '[sbTabSlide]',
  host: { class: 'sb-tab-slide', '[attr.data-travel]': 'travel()', '(animationend)': 'onAnimationEnd($event)' },
})
export class TabSlide {
  /** The active tab key. */
  readonly sbTabSlide = input.required<string>();
  /** Every tab key, in strip order: the travel is read from it. */
  readonly slideOrder = input.required<readonly string[]>();

  protected readonly travel = signal<Travel | null>(null);
  private readonly slides = signal(0);
  private readonly host: HTMLElement = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
  private previous: string | null = null;

  constructor() {
    effect(() => {
      const key = this.sbTabSlide();
      const order = this.slideOrder();
      untracked(() => this.step(key, order));
    });
    afterRenderEffect(() => {
      if (this.slides() > 0) untracked(() => this.restart());
    });
  }

  private step(key: string, order: readonly string[]): void {
    const previous = this.previous;
    this.previous = key;
    if (previous === null) return;
    const travel = travelOf(order.indexOf(previous), order.indexOf(key));
    if (travel === null) return;
    this.travel.set(travel);
    this.slides.update((count) => count + 1);
  }

  private restart(): void {
    const travel = this.travel();
    if (travel === null) return;
    const children = Array.from(this.host.children);
    children.forEach((child) => child.classList.remove(...SLIDE_CLASSES));
    void this.host.offsetWidth; // one reflow, so re-adding the class restarts a running slide
    children.forEach((child) => child.classList.add(`slide-${travel}`));
  }

  protected onAnimationEnd(event: AnimationEvent): void {
    const target = event.target as Element | null;
    if (target?.parentElement !== this.host || !event.animationName.startsWith('sb-slide-from-')) return;
    target.classList.remove(...SLIDE_CLASSES);
  }
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/tab-slide.spec.ts --include src/app/ui/motion/indicator.spec.ts`
Expected: PASS, 0 failed.

If `restarts the slide on a child that survives the switch` sees one `remove` call instead of two, the after-render effect did not re-run on the second key change: check `slides` is read inside the `afterRenderEffect` callback before `untracked`, not inside it.

Then: `grep -cP "\x08" frontend/src/app/ui/motion/tab-slide.ts frontend/src/app/ui/motion/tab-slide.spec.ts` -- both 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/motion/tab-slide.ts frontend/src/app/ui/motion/tab-slide.spec.ts
git commit -m "feat(ui): sbTabSlide directive slides a tab body from the side of travel (V256-3)"
```

### Task V256-4: `sb-tab-bar`: one sliding underline indicator

**Model:** sonnet -- one component edit on existing measurement hooks, with jsdom layout spies; no new contract outside the ledger.

**Files:**
- Modify: `frontend/src/app/ui/layout.ts` (`TabBar` template and class only)
- Modify (created by V252-10): `frontend/src/app/ui/layout.tab-bar.component.scss`
- Modify: `frontend/src/app/ui/layout.spec.ts` (new `describe`)

**Interfaces:**
- Consumes: V256-2 `IndicatorBox`, `indicatorTransform`, `measureIndicator` (`ui/motion/indicator.ts`) and the global `.sb-indicator` / `.sb-indicator.ready` rules (position, 1px base width, `transform-origin`, the transition, the reduced-motion jump). Existing `TabBar` internals: `tabList` view child (`div.tabs`), `afterRenderEffect` that calls `reveal()` on every `active`/`tabs` change, `observeGeometry()`'s `ResizeObserver` on `.tabs` and every `[role=tab]` (also calls `reveal()`), `revealActive` from `./scroll-rail`. v252 spec helpers `componentCss(tsSrcRelPath, selector?)` and `ruleBody(css, selector)`.
- Produces (ledger): `span.sb-indicator.tab-indicator[aria-hidden=true]` as the last child of `.tabs`; `protected readonly indicator: Signal<IndicatorBox | null>` on `TabBar`; no public API change (`tabs`, `active`, `activeChange` untouched). Part-internal: `protected readonly indicatorReady` (signal), `protected readonly indicatorCss` (computed transform string or null).

Behaviour (Handoff 2): the underline is a 2px `var(--accent)` bar that replaces the per-tab `border-bottom-color`; `.tab` keeps its transparent 2px bottom border so no height changes. The first measured box jumps into place; `ready` is set on the next measure that already had a box, so only later moves slide. Adding `ready` and changing the transform in the same render still transitions (the transition comes from the after-change style). The span is last in `.tabs` so tab indexes, `:first-child` rules and the existing geometry specs are unchanged. `.tabs` becomes `position: relative`: the span then scrolls with the tabs, and each tab's `offsetLeft` is measured from `.tabs`' content edge, independent of `scrollLeft`. Its right edge never passes the active tab's right edge, so `.tabs`' scroll width does not grow.

- [ ] **Step 1: Measure the component stylesheet**

Run: `node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles frontend/src/app/ui/layout.tab-bar.component.scss | wc -c`
Expected: a byte count well under 5000; note it. This task adds about 120 bytes. If the count after Step 5 reaches 5000, stop and return `BLOCKED: tab-bar style budget`.

- [ ] **Step 2: Write the failing tests**

In `frontend/src/app/ui/layout.spec.ts`, import the v252 helpers (use the module that already exports them: `git grep -n "export function ruleBody\|export function componentCss" frontend/src/app/ui/testing`; if layout.spec.ts already imports them after V252-10, reuse that line):

```ts
import { componentCss, ruleBody } from './testing/component-css';
```

and append after `describe('sb-tab-bar keeps the active tab in view (v179 §6b.5)', …)` (it reuses that file's `ActiveTabHost`, 7 tabs starting at `overview`):

```ts
/* Spec v256 §1 "Tab and segment switch": one underline that slides to the
 * chosen tab. jsdom has no layout, so offsetLeft/offsetWidth are spied: tab i
 * sits at i * (gap + width) inside .tabs. */
describe('sb-tab-bar sliding indicator (v256 §1)', () => {
  let tabWidth: number;
  let resized: ResizeObserverCallback | undefined;
  let spies: { mockRestore(): void }[];

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    tabWidth = 100;
    resized = undefined;
    spies = [
      vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
        return this.getAttribute('role') === 'tab' ? tabWidth : 0;
      }),
      vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (this: HTMLElement) {
        return [...(this.parentElement?.children ?? [])].indexOf(this) * (tabWidth + 4);
      }),
    ];
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { resized = callback; }
      observe() {}
      disconnect() {}
    });
  });

  afterEach(() => {
    spies.forEach((spy) => spy.mockRestore());
    vi.unstubAllGlobals();
  });

  async function mount(active: string) {
    const f = TestBed.createComponent(ActiveTabHost);
    f.componentInstance.active.set(active);
    f.detectChanges();
    await f.whenStable();
    f.detectChanges();
    return f;
  }

  async function choose(f: ComponentFixture<ActiveTabHost>, active: string) {
    f.componentInstance.active.set(active);
    f.detectChanges();
    await f.whenStable();
    f.detectChanges();
  }

  const indicators = (f: ComponentFixture<ActiveTabHost>) => [...(f.nativeElement as HTMLElement).querySelectorAll('.sb-indicator')] as HTMLElement[];

  it('draws exactly one indicator, last inside the scrolling list, hidden from assistive tech', async () => {
    const f = await mount('overview');
    const [bar, ...rest] = indicators(f);
    expect(rest).toEqual([]);
    expect(bar.classList).toContain('tab-indicator');
    expect(bar.parentElement!.classList).toContain('tabs');
    expect(bar.parentElement!.lastElementChild).toBe(bar);
    expect(bar.getAttribute('aria-hidden')).toBe('true');
  });

  it('lays it under the active tab on first render without sliding there', async () => {
    const f = await mount('execution');
    const [bar] = indicators(f);
    expect(bar.style.transform).toBe('translateX(208px) scaleX(100)');
    expect(bar.classList).not.toContain('ready');
    expect(bar.style.visibility).toBe('');
  });

  it('slides to a newly chosen tab, still one element', async () => {
    const f = await mount('overview');
    await choose(f, 'edge');
    expect(indicators(f)).toHaveLength(1);
    const [bar] = indicators(f);
    expect(bar.style.transform).toBe('translateX(312px) scaleX(100)');
    expect(bar.classList).toContain('ready');
  });

  it('re-measures when the tabs resize (late fonts, the phone icon-only form)', async () => {
    const f = await mount('attribution');
    tabWidth = 120;
    resized?.([], {} as ResizeObserver);
    f.detectChanges();
    expect(indicators(f)[0].style.transform).toBe('translateX(124px) scaleX(120)');
  });

  it('stays hidden while there is nothing to measure', async () => {
    tabWidth = 0;
    const f = await mount('overview');
    const [bar] = indicators(f);
    expect(bar.style.visibility).toBe('hidden');
    expect(bar.style.transform).toBe('');
  });

  it('draws the underline with the indicator, not with a border on the active tab', () => {
    const css = componentCss('app/ui/layout.ts', 'sb-tab-bar');
    expect(ruleBody(css, '.tab-indicator')).toBe('bottom: 0; height: 2px; background: var(--accent);');
    expect(ruleBody(css, '.tabs')).toContain('position: relative;');
    expect(ruleBody(css, '.active')).toBe('color: var(--text);');
    // The transparent 2px border stays, so a tab's height does not change.
    expect(ruleBody(css, '.tab')).toContain('border-bottom: 2px solid transparent;');
    expect(ruleBody(css, '.tab')).not.toContain('border-color');
  });
});
```

(`afterEach` and `ComponentFixture` are already imported in this file.)

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/layout.spec.ts`
Expected: FAIL. Every `sb-tab-bar sliding indicator` case fails (no `.sb-indicator`; `.tab-indicator` has no rule; `.active` still carries `border-bottom-color`). Every older case still passes.

- [ ] **Step 4: Add the indicator to `TabBar`**

In `frontend/src/app/ui/layout.ts`:

1. Add the import next to the other `./…` imports:

```ts
import { IndicatorBox, indicatorTransform, measureIndicator } from './motion/indicator';
```

2. In the `sb-tab-bar` template, insert the span after the `@for` block's closing `}` and before `</div>` of `.tabs`:

```html
        <span class="sb-indicator tab-indicator" aria-hidden="true" [class.ready]="indicatorReady()"
          [style.transform]="indicatorCss()" [style.visibility]="indicator() ? null : 'hidden'"></span>
```

3. In `class TabBar`, add below `fadeEnd` (make sure `computed` is in the file's `@angular/core` import):

```ts
  /** v256 §1: the active tab's box inside .tabs; null until it has been laid out. */
  protected readonly indicator = signal<IndicatorBox | null>(null, {
    equal: (a, b) => a?.left === b?.left && a?.width === b?.width,
  });
  /** False for the first box, so the underline jumps into place on mount and only later moves slide. */
  protected readonly indicatorReady = signal(false);
  protected readonly indicatorCss = computed(() => {
    const box = this.indicator();
    return box ? indicatorTransform(box) : null;
  });
```

4. Replace `reveal()` and add `placeIndicator()` below it:

```ts
  private reveal(): void {
    const list = this.tabList().nativeElement;
    const active = list.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
    revealActive(list, active);
    this.placeIndicator(active);
    this.measure();
  }

  /** The first box jumps into place; any later measure slides (.ready, styles/_motion.scss). */
  private placeIndicator(active: HTMLElement | null): void {
    const box = measureIndicator(active);
    if (box && this.indicator()) this.indicatorReady.set(true);
    this.indicator.set(box);
  }
```

`reveal()` already runs after every render that changes `active` or `tabs` and from the `ResizeObserver`, so no new hook is needed.

- [ ] **Step 5: Move the accent from the border to the indicator**

In `frontend/src/app/ui/layout.tab-bar.component.scss`:

1. In the `.tabs` rule, add `position: relative;` (keep `display: flex; gap; overflow-x: auto; scrollbar-width: none`).
2. In the `.tab` rule, keep `border-bottom: 2px solid transparent;` and change the transition include so it no longer lists the border, e.g. `@include transition(color, border-color);` becomes `@include transition(color);` (whatever form V252-10 wrote, drop only `border-color`).
3. Change the `.active` rule to `color: var(--text);` only (delete `border-bottom-color: var(--accent);`).
4. Add, after `.active`:

```scss
/* v256 §1: the one underline; the global .sb-indicator rule positions it and slides it. */
.tab-indicator { bottom: 0; height: 2px; background: var(--accent); }
```

Re-run the Step 1 byte count: it must stay under 5000.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/layout.spec.ts --include src/app/ui/motion/indicator.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: PASS, 0 failed (the v80/v179 tab-bar cases included: the span is last in `.tabs`, so their index-based geometry is unchanged).

Then: `npm --prefix frontend run build` -- exit 0 with no `anyComponentStyle` budget warning for `layout`; and `grep -cP "\x08" frontend/src/app/ui/layout.ts frontend/src/app/ui/layout.spec.ts frontend/src/app/ui/layout.tab-bar.component.scss` -- every count 0.

- [ ] **Step 7: Check the strip at five widths**

Refresh the local instance with this build (part header: copy `dist` over `static/app`, restart `admin_ui.py`), then:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-4 \
  --path "/insights/analytics" --path "/dashboard" --widths 390,820,1023,1024,1440 --clip "sb-tab-bar"
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-4-moved \
  --path "/insights/analytics" --widths 390,820,1023,1024,1440 --clip "sb-tab-bar" \
  --click "sb-tab-bar [role=tab]:nth-of-type(3)"
grep -h "page-scroll-x" logs/v256/v256-4/*.txt logs/v256/v256-4-moved/*.txt
```

Expected: every `page-scroll-x: 0`. Read the clipped PNGs: one 2px accent bar exactly under the active tab (the third tab in `-moved`), including the dashboard's phone icon-only tabs at 390, and no second underline.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/layout.ts frontend/src/app/ui/layout.tab-bar.component.scss frontend/src/app/ui/layout.spec.ts
git commit -m "feat(ui): sb-tab-bar draws one underline that slides to the chosen tab (V256-4)"
```

### Task V256-5: `sb-segmented` and `sb-section-tabs`: one sliding pill

**Model:** sonnet -- the V256-4 pattern applied to two components, each with its own measurement hook; spec pins move with it.

**Files:**
- Modify: `frontend/src/app/ui/segmented.ts`
- Modify (created by V252-10): `frontend/src/app/ui/segmented.component.scss`
- Modify: `frontend/src/app/ui/segmented.spec.ts`
- Modify: `frontend/src/app/shell/section-tabs.ts`
- Modify (created by V252-11): `frontend/src/app/shell/section-tabs.component.scss`
- Modify: `frontend/src/app/shell/section-tabs.spec.ts`

**Interfaces:**
- Consumes: V256-2 `IndicatorBox`, `indicatorTransform`, `measureIndicator`, `observeResize` (`ui/motion/indicator.ts`) and the global `.sb-indicator` / `.sb-indicator.ready` rules. v252 `componentCss`, `ruleBody`.
- Produces (ledger): `span.sb-indicator.segment-indicator[aria-hidden=true]` as the last child of `.track` in both components; `.current` loses its `background` (the pill carries `var(--accent-soft)`); no public API change (`Segmented.options/label/value/many`, `SectionTabs.entry/active` untouched). Part-internal in both: `protected indicator`, `indicatorReady`, `indicatorCss` as in V256-4.

Behaviour (Handoff 2): a filled `var(--accent-soft)` pill behind the buttons; `.current` keeps only its text colour. The span is the last child, so `.segment:first-child { border-left: 0 }` still hits the first button. `.track` gets `position: relative` (the offset parent, so the pill scrolls with an overflowing track) and `isolation: isolate`; the pill sits at `z-index: 0` and the segments at `position: relative; z-index: 1`, so labels, the hover tint of other segments and the dividers paint over it. The segment cells are square and the track's radius clips the ends, so `scaleX` distorts nothing. Neither component has a resize hook today, so each gets an `afterRenderEffect` (on the selection and the options/sections) that measures and observes the track and its segments, because the phone `many` mode (`flex: 1 1 0`) changes every width on resize. Section tabs: each segment is a route link, so the content change is v253's route cross-fade; only the pill slides, and only within one destination. A new destination's set jumps into place (`ready` is cleared when `entry().path` changes).

- [ ] **Step 1: Measure the two stylesheets**

```bash
for f in frontend/src/app/ui/segmented.component.scss frontend/src/app/shell/section-tabs.component.scss; do
  printf '%s ' "$f"; node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles "$f" | wc -c
done
```

Expected: both well under 5000; note them (this task adds about 150 bytes to each). Either reaching 5000 after Step 6: stop and return `BLOCKED: segment style budget`.

- [ ] **Step 2: Write the failing `sb-segmented` tests**

In `frontend/src/app/ui/segmented.spec.ts`:

1. Add imports (`afterEach`, `vi` from `vitest`; the v252 helpers from the module that exports them, as in V256-4):

```ts
import { afterEach, vi } from 'vitest';
import { componentCss, ruleBody } from './testing/component-css';
```

2. In `describe('Segmented is flat (v195 Phase 2)')`, replace the line that pins `.current`'s `background: var(--accent-soft);` (v252 moved it onto `componentCss`) with:

```ts
    expect(ruleBody(componentCss('app/ui/segmented.ts'), '.current')).toBe('color: var(--text);');
    expect(ruleBody(componentCss('app/ui/segmented.ts'), '.segment-indicator')).toContain('background: var(--accent-soft);');
```

3. Append at the end of the file:

```ts
/* Spec v256 §1 "Tab and segment switch": one pill slides to the chosen
 * segment. jsdom has no layout: segment i is spied at i * 90px, 90px wide. */
describe('Segmented sliding pill (v256 §1)', () => {
  let fixture: ComponentFixture<Host>;
  let segmentWidth: number;
  let resized: ResizeObserverCallback | undefined;
  let spies: { mockRestore(): void }[];

  beforeEach(async () => {
    segmentWidth = 90;
    resized = undefined;
    spies = [
      vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
        return this.classList.contains('segment') ? segmentWidth : 0;
      }),
      vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (this: HTMLElement) {
        return [...(this.parentElement?.children ?? [])].indexOf(this) * segmentWidth;
      }),
    ];
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { resized = callback; }
      observe() {}
      disconnect() {}
    });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    await settle();
  });

  afterEach(() => {
    spies.forEach((spy) => spy.mockRestore());
    vi.unstubAllGlobals();
  });

  async function settle() {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  const el = () => fixture.nativeElement as HTMLElement;
  const pill = () => el().querySelector('.segment-indicator') as HTMLElement;

  it('draws one pill, last in the track, hidden from assistive tech', () => {
    expect(el().querySelectorAll('.sb-indicator')).toHaveLength(1);
    expect(pill().parentElement!.classList).toContain('track');
    expect(pill().parentElement!.lastElementChild).toBe(pill());
    expect(pill().getAttribute('aria-hidden')).toBe('true');
    expect(el().querySelectorAll('button')).toHaveLength(3);
  });

  it('sits behind the selected segment on first render without sliding there', () => {
    expect(pill().style.transform).toBe('translateX(0px) scaleX(90)');
    expect(pill().classList).not.toContain('ready');
  });

  it('slides to a clicked segment and to one chosen by arrow key', async () => {
    (el().querySelectorAll('button')[2] as HTMLButtonElement).click();
    await settle();
    expect(pill().style.transform).toBe('translateX(180px) scaleX(90)');
    expect(pill().classList).toContain('ready');
    el().querySelector('[role=group]')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    await settle();
    expect(pill().style.transform).toBe('translateX(90px) scaleX(90)');
  });

  it('re-measures when the segments resize (the phone equal-width mode)', () => {
    segmentWidth = 120;
    resized?.([], {} as ResizeObserver);
    fixture.detectChanges();
    expect(pill().style.transform).toBe('translateX(0px) scaleX(120)');
  });

  it('hides the pill when no option holds the value', async () => {
    fixture.componentInstance.value.set('expired');
    await settle();
    expect(pill().style.visibility).toBe('hidden');
  });

  it('stacks the pill under the labels and keeps the selected text colour only', () => {
    const css = componentCss('app/ui/segmented.ts');
    expect(ruleBody(css, '.segment-indicator')).toBe('top: 0; bottom: 0; z-index: 0; background: var(--accent-soft);');
    expect(ruleBody(css, '.track')).toContain('position: relative;');
    expect(ruleBody(css, '.track')).toContain('isolation: isolate;');
    expect(ruleBody(css, '.segment')).toContain('position: relative;');
    expect(ruleBody(css, '.segment')).toContain('z-index: 1;');
  });
});
```

- [ ] **Step 3: Write the failing `sb-section-tabs` tests**

In `frontend/src/app/shell/section-tabs.spec.ts`:

1. Add `afterEach, vi` to the `vitest` import and `import { componentCss, ruleBody } from '../ui/testing/component-css';`.
2. In `grows each segment to the hit size and reuses sb-segmented's tokens`, replace the assertion that `.current` has `background: var(--accent-soft)` with:

```ts
    expect(ruleBody(componentCss('app/shell/section-tabs.ts'), '.current')).toBe('color: var(--text);');
    expect(ruleBody(componentCss('app/shell/section-tabs.ts'), '.segment-indicator')).toBe('top: 0; bottom: 0; z-index: 0; background: var(--accent-soft);');
```

3. Append:

```ts
/* Spec v256 §1: the section tabs' pill slides within one destination; a new
 * destination's sections jump into place. Links are spied at i * 90px. */
describe('SectionTabs sliding pill (v256 §1)', () => {
  let fixture: ComponentFixture<SectionTabs>;
  let spies: { mockRestore(): void }[];

  beforeEach(() => {
    spies = [
      vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
        return this.classList.contains('segment') ? 90 : 0;
      }),
      vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (this: HTMLElement) {
        return [...(this.parentElement?.children ?? [])].indexOf(this) * 90;
      }),
    ];
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([{ path: '**', component: Blank }])],
    });
    fixture = TestBed.createComponent(SectionTabs);
  });

  afterEach(() => spies.forEach((spy) => spy.mockRestore()));

  async function show(navEntry: NavEntry | null, active: NavSection | null) {
    fixture.componentRef.setInput('entry', navEntry);
    fixture.componentRef.setInput('active', active);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  const pill = () => (fixture.nativeElement as HTMLElement).querySelector('.segment-indicator') as HTMLElement;

  it('draws one pill, last in the nav, hidden from assistive tech, under the current section', async () => {
    await show(entry('/insights'), section('/insights/research'));
    const nav = (fixture.nativeElement as HTMLElement).querySelector('nav')!;
    expect(nav.querySelectorAll('.sb-indicator')).toHaveLength(1);
    expect(nav.lastElementChild).toBe(pill());
    expect(pill().getAttribute('aria-hidden')).toBe('true');
    expect(pill().style.transform).toBe('translateX(90px) scaleX(90)');
    expect(pill().classList).not.toContain('ready');
  });

  it('slides to another section of the same destination', async () => {
    await show(entry('/insights'), section('/insights/research'));
    await show(entry('/insights'), section('/insights/reports'));
    expect(pill().style.transform).toBe('translateX(180px) scaleX(90)');
    expect(pill().classList).toContain('ready');
  });

  it("jumps into place on a new destination's sections", async () => {
    await show(entry('/insights'), section('/insights/research'));
    await show(entry('/insights'), section('/insights/reports'));
    await show(entry('/system'), section('/system/versions'));
    expect(pill().style.transform).toBe('translateX(90px) scaleX(90)');
    expect(pill().classList).not.toContain('ready');
  });

  it('hides the pill when no section is current', async () => {
    await show(entry('/system'), null);
    expect(pill().style.visibility).toBe('hidden');
  });
});
```

- [ ] **Step 4: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/segmented.spec.ts --include src/app/shell/section-tabs.spec.ts`
Expected: FAIL. Both new `sliding pill` describes and both edited pins (no `.segment-indicator` rule; `.current` still has its background). All other cases pass.

- [ ] **Step 5: Add the pill to both components**

`frontend/src/app/ui/segmented.ts`:

1. Extend the `@angular/core` import with `afterRenderEffect, signal, untracked, viewChild` and add `import { IndicatorBox, indicatorTransform, measureIndicator, observeResize } from './motion/indicator';`.
2. Template: give the track a ref (`<div #track class="track" role="group" …>`) and insert after the `@for` block, before `</div>`:

```html
      <span class="sb-indicator segment-indicator" aria-hidden="true" [class.ready]="indicatorReady()"
        [style.transform]="indicatorCss()" [style.visibility]="indicator() ? null : 'hidden'"></span>
```

3. In `class Segmented`, below `focusIndex`, add:

```ts
  private readonly track = viewChild.required<ElementRef<HTMLElement>>('track');
  /** v256 §1: the selected segment's box; null when no option holds the value. */
  protected readonly indicator = signal<IndicatorBox | null>(null, {
    equal: (a, b) => a?.left === b?.left && a?.width === b?.width,
  });
  /** False for the first box: the pill jumps into place on mount, later moves slide. */
  protected readonly indicatorReady = signal(false);
  protected readonly indicatorCss = computed(() => {
    const box = this.indicator();
    return box ? indicatorTransform(box) : null;
  });

  constructor() {
    afterRenderEffect((onCleanup) => {
      this.value();
      this.options();
      untracked(() => {
        const track = this.track().nativeElement;
        this.placeIndicator(track);
        onCleanup(observeResize([track, ...track.querySelectorAll('.segment')], () => this.placeIndicator(track)));
      });
    });
  }

  private placeIndicator(track: HTMLElement): void {
    const box = measureIndicator(track.querySelector<HTMLElement>('.segment.current'));
    if (box && this.indicator()) this.indicatorReady.set(true);
    this.indicator.set(box);
  }
```

`frontend/src/app/shell/section-tabs.ts`:

1. Extend the `@angular/core` import with `ElementRef, afterRenderEffect, signal, untracked, viewChild` and add `import { IndicatorBox, indicatorTransform, measureIndicator, observeResize } from '../ui/motion/indicator';`.
2. Template: `<nav #track class="track" [attr.aria-label]="label()">`, and after the `@for` block, before `</nav>`, the same span as above.
3. In `class SectionTabs`, below `label`, add:

```ts
  private readonly track = viewChild<ElementRef<HTMLElement>>('track');
  /** v256 §1: the current section's box; null on a single page or with no current section. */
  protected readonly indicator = signal<IndicatorBox | null>(null, {
    equal: (a, b) => a?.left === b?.left && a?.width === b?.width,
  });
  protected readonly indicatorReady = signal(false);
  protected readonly indicatorCss = computed(() => {
    const box = this.indicator();
    return box ? indicatorTransform(box) : null;
  });
  /** The destination the pill was last measured in: a new one jumps, the same one slides. */
  private measuredEntry: string | null = null;

  constructor() {
    afterRenderEffect((onCleanup) => {
      const track = this.track()?.nativeElement ?? null;
      const path = this.entry()?.path ?? null;
      this.active();
      untracked(() => {
        this.placeIndicator(track, path);
        if (track) onCleanup(observeResize([track, ...track.querySelectorAll('.segment')], () => this.placeIndicator(track, path)));
      });
    });
  }

  private placeIndicator(track: HTMLElement | null, path: string | null): void {
    const box = measureIndicator(track?.querySelector<HTMLElement>('.segment.current') ?? null);
    const sameEntry = path === this.measuredEntry;
    this.measuredEntry = path;
    this.indicatorReady.set(sameEntry && box !== null && this.indicator() !== null);
    this.indicator.set(box);
  }
```

- [ ] **Step 6: Move the accent onto the pill in both stylesheets**

In `frontend/src/app/ui/segmented.component.scss` and in `frontend/src/app/shell/section-tabs.component.scss`, make the same four edits:

1. `.track`: add `position: relative; isolation: isolate;` (keep every existing declaration).
2. `.segment`: add `position: relative; z-index: 1;` (keep the existing transition include; hover still tints other segments).
3. `.current`: keep only `color: var(--text);` (delete `background: var(--accent-soft);`).
4. Add after `.current`:

```scss
/* v256 §1: the one pill; the global .sb-indicator rule positions it and slides it. */
.segment-indicator { top: 0; bottom: 0; z-index: 0; background: var(--accent-soft); }
```

Re-run the Step 1 byte counts: both under 5000.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/segmented.spec.ts --include src/app/shell/section-tabs.spec.ts --include src/app/ui/control-border.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: PASS, 0 failed. `control-border`, `hit-area` and `radius` read `segmented.component.scss` (v252 tables) and must not see a changed border, hit size or radius.

Then: `npm --prefix frontend run build` -- exit 0, no `anyComponentStyle` warning for either file; and `grep -cP "\x08" frontend/src/app/ui/segmented.ts frontend/src/app/ui/segmented.spec.ts frontend/src/app/ui/segmented.component.scss frontend/src/app/shell/section-tabs.ts frontend/src/app/shell/section-tabs.spec.ts frontend/src/app/shell/section-tabs.component.scss` -- every count 0.

- [ ] **Step 8: Check both controls at five widths**

Refresh the local instance with this build, then:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-5 \
  --path "/insights/analytics" --widths 390,820,1023,1024,1440 --clip "sb-section-tabs"
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v256/v256-5-seg \
  --path "/calendar" --widths 390,820,1023,1024,1440 --clip "sb-segmented" \
  --click "sb-segmented .segment:nth-of-type(2)"
grep -h "page-scroll-x" logs/v256/v256-5/*.txt logs/v256/v256-5-seg/*.txt
```

Expected: every `page-scroll-x: 0`. In the clipped PNGs: one accent-soft pill exactly behind the current section (`Analytics`) and behind the second calendar segment after the click; the first segment still has no left divider; labels sit above the pill; at 390 a `many` group's pill fills its equal-width segment.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/segmented.ts frontend/src/app/ui/segmented.component.scss frontend/src/app/ui/segmented.spec.ts
git commit -m "feat(ui): sb-segmented draws one pill that slides to the chosen segment (V256-5)"
git add frontend/src/app/shell/section-tabs.ts frontend/src/app/shell/section-tabs.component.scss frontend/src/app/shell/section-tabs.spec.ts
git commit -m "feat(ui): section tabs' pill slides within a destination, jumps between them (V256-5)"
```

