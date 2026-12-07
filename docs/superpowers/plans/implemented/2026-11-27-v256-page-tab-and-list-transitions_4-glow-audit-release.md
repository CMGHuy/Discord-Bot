# v256 plan, part 4: count-change glow, mid-motion audit, release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-27-v256-page-tab-and-list-transitions-design.md](../../specs/implemented/2026-11-27-v256-page-tab-and-list-transitions-design.md)
**Index:** [2026-11-27-v256-page-tab-and-list-transitions_0-index.md](2026-11-27-v256-page-tab-and-list-transitions_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the Handoff decisions apply to every task here (Handoff 1, 9, 12 and 13 are this part's).

All paths are relative to the plan's worktree root; run every command from there, never `cd` into a sub-folder first. The local browser instance is the one part 1's header describes (`/replicate-prod-db`, `npm --prefix frontend run build`, copy `frontend/dist/frontend/browser/.` over `swingbot/admin/static/app`, `python admin_ui.py`, `node frontend/scripts/browse.mjs login --base http://localhost:1234`, which loads `.env`'s credentials itself; never print them).

## How this part fits together

- **V256-16** adds the last piece of the spec's motion: a figure whose value changes on a later update glows softly mint (up) or coral (down) for the count's own 900ms. The glow is a class `CountUp` puts on its host; the keyframes animate `filter: drop-shadow(...)` (Handoff 1: never `text-shadow`), so v253's compositor gate passes unchanged. It shows whether or not the number counts, because spec §2 keeps colour cues under reduced motion (Handoff 9).
- **V256-17** teaches the layout audit to stop three in-page motions half-way (a page enter, a tab slide, a row insert) and measure sideways overflow while they move. It rides on v253's `--mid-transition` run, adds only new exports and a new `describe`, and needs no new check name: "nothing moved" is reported as v253's `transition` check.
- **V256-18** runs that audit and the frozen one at the five widths, compares v252's screenshots, records the results, updates `docs/claude/ui-design.md`, bumps ui minor and hands the merge, push, CI watch and `/close-out` to the controller.

**One refinement of Handoff 12, found while writing V256-17 (part-internal; no other part consumes it):** the analytics page's real path is `/insights/analytics`; `/analytics` is only a redirect (`app.routes.ts`, `redirectTo: 'insights/analytics'`). The cases use the real paths, and each case's `route` is the route the paused frame is measured on: `page-enter` on `/insights/analytics`, `tab-slide` on `/insights/analytics?tab=attribution` (it starts on `/insights/analytics` and clicks the Attribution tab, the second one), `row-insert` on `/ui`. All three are in `ROUTES`, so an allow-list entry for a case validates (`ENTRY_RULES` requires a `ROUTES` path), and the three cases never share a dedupe key.

Test timing, as in parts 1 to 3: settle with `fixture.detectChanges(); TestBed.tick();` where a test needs a render pass, never `await fixture.whenStable()`. jsdom never fires `animationend` by itself; a spec dispatches it.

# Phase 4: Glow, mid-motion audit and release

### Task V256-16: Count-change glow on `sbCountUp`

**Model:** sonnet -- one directive gains a class it owns plus two global keyframes, against fixed v253 contracts; the jsdom tests drive it through classes and dispatched events.

**Files:**
- Modify: `frontend/src/app/ui/motion/count-up.ts` (`CountGlow`, `glowFor`, a host `(animationend)` listener, `showGlow`, `clearGlow`, one line each in `render` and `cancel`)
- Modify: `frontend/src/app/ui/motion/count-up.spec.ts` (the `./count-up` import gains `glowFor`; a new host and two new `describe` blocks at the end; every existing test stays byte-identical)
- Modify (created by V252-4): `frontend/src/styles/_motion.scss` (`sb-count-glow-up`, `sb-count-glow-down`, `.count-glow-up`, `.count-glow-down`, one comment line above the reduced-motion block)
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (`KEYFRAMES` gains two names; one new `describe`)

**Interfaces:**
- Consumes: v253's `CountUp` as V253-4 left it (`kindFor` calls `this.motion.animate()`; `private cancel()` runs at the top of `render` and on destroy); `count-up.spec.ts` helpers as V253-4 left them (`configure(animate: boolean)`, `frames`, `frame(at)`, the rAF stubs, `MotionStarts`); V256-11's `motion-css.spec.ts` state (`KEYFRAMES` ends `'sb-row-in', 'sb-row-tint', 'sb-row-out'`; the comment list above the reduced-motion block ends with V256-11's three lines); helpers `MOTION`, `bodiesFor`, `keyframeList`, `reducedMotionBlock`. Tokens `--pos`, `--neg` (theme colours: mint and coral on navy), `--dur-count` (900ms, v253), `--ease-out`.
- Produces (ledger): `export function glowFor(previous: number | null, value: number): 'count-glow-up' | 'count-glow-down' | null` (written through `export type CountGlow = 'count-glow-up' | 'count-glow-down'`); classes `count-glow-up`, `count-glow-down`; keyframes `sb-count-glow-up`, `sb-count-glow-down`. No later task consumes them (V256-11's no-`will-change` gate already lists `count-up.ts`).

What changes and what stays:
- **When it glows.** `render` computes `glowFor(previous, value)` from the value it last showed. The first value (previous `null`) never glows, and neither does an unchanged value or the first value after an absent one. Any later change glows, whether or not `kindFor` lets the number count: spec §2 keeps colour cues under reduced motion (Handoff 9), and `MotionService.animate()` is exactly the reduced-motion switch. So the glow never reads `motion`.
- **How it comes off.** `cancel()` (top of every `render`, and destroy) removes the class. A second change therefore removes the class, forces one reflow and adds it again, so the keyframe replays. The host's `(animationend)` listener removes it when its own keyframe ends; any other animation on the host (none today) is ignored. Nothing in `play()`, `kindFor`, `COUNT_MS` or `RouteEntryService` changes, and `MotionStarts` records no new kind.
- **Why a class survives the hosts' `[class]` bindings.** `figure.ts`, `metric-card.ts`, `metric-chip.ts` and `stat-tile.ts` bind `[class]="toneClass()"`-style maps on the same `.value` element. Angular's class binding only adds and removes the names it set itself, so a class added with `classList.add` stays when the tone changes. A test pins that.
- **Layout.** `filter` paints only; it never changes a box, so the glow cannot cause overflow at any width. V256-18's audit runs over every route at five widths anyway, so this task has no browser step.

- [ ] **Step 1: Confirm the v253 and V256-11 state this task edits**

```bash
git grep -n "motion.animate()\|private cancel\|this.cancel()" -- frontend/src/app/ui/motion/count-up.ts
git grep -n "function configure\|provideMotion(" -- frontend/src/app/ui/motion/count-up.spec.ts
git grep -n "'sb-row-out',\|^const COMPOSITOR" -- frontend/src/app/ui/motion-css.spec.ts
git grep -n "leaving table row" -- frontend/src/styles/_motion.scss
git grep -n "animation" -- 'frontend/src/app/ui/figure*.scss' 'frontend/src/app/ui/metric-card*.scss' 'frontend/src/app/ui/metric-chip*.scss' 'frontend/src/app/ui/stat-tile*.scss'
```

Expected: `count-up.ts` calls `this.motion.animate()` twice and `this.cancel()` in `render` and in the destroy hook; the spec has `function configure(animate: boolean)` passing `provideMotion(animate)`; `motion-css.spec.ts` has `'sb-row-out',` in `KEYFRAMES` and a `COMPOSITOR` set containing `'filter'`; `_motion.scss` has V256-11's `leaving table row` comment line; the four host stylesheets print nothing (no host rule sets `animation` on `.value`, which would outrank the global glow class). If any of the first four is missing, stop and return `BLOCKED: V253-4 / V256-11 state missing` with the output. If a host stylesheet sets `animation` on the counted element, stop and return `BLOCKED: <file> animates the count-up host` with the line.

- [ ] **Step 2: Write the failing CSS tests**

In `frontend/src/app/ui/motion-css.spec.ts`:

1. Append `'sb-count-glow-up', 'sb-count-glow-down',` to the end of `KEYFRAMES` (after `'sb-row-out'`).
2. Append at the end of the file:

```ts
/* Spec v256 §1 "Value change" and §2; index Handoff 1 and 9. A later value
 * change glows mint (up) or coral (down) for the count's own --dur-count.
 * The glow animates filter: drop-shadow, never text-shadow, so v253's
 * compositor gate holds; it is colour only, so reduced motion keeps it. */
describe('count-change glow (v256 §1)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));

  it('glows mint up and coral down through filter: drop-shadow, fading to nothing', () => {
    expect(frames['sb-count-glow-up']).toBe('from { filter: drop-shadow(0 0 6px var(--pos)); } to { filter: drop-shadow(0 0 0 transparent); }');
    expect(frames['sb-count-glow-down']).toBe('from { filter: drop-shadow(0 0 6px var(--neg)); } to { filter: drop-shadow(0 0 0 transparent); }');
  });

  it('animates text-shadow in no keyframe at all', () => {
    const offenders = Object.entries(frames).filter(([, body]) => body.includes('text-shadow')).map(([name]) => name);
    expect(offenders).toEqual([]);
  });

  it("runs each glow once for --dur-count, the count-up's 900ms, with no fill", () => {
    expect(bodiesFor(MOTION, '.count-glow-up')).toEqual(['animation: sb-count-glow-up var(--dur-count) var(--ease-out);']);
    expect(bodiesFor(MOTION, '.count-glow-down')).toEqual(['animation: sb-count-glow-down var(--dur-count) var(--ease-out);']);
  });

  it('keeps the glow under reduced motion: the block never names it', () => {
    expect(reducedMotionBlock(MOTION)).not.toContain('count-glow');
  });
});
```

- [ ] **Step 3: Run the CSS tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts`
Expected: FAIL. `defines every keyframe exactly once` (two names missing) and the `glows mint up …` and `runs each glow …` cases. `animates text-shadow in no keyframe` and `keeps the glow under reduced motion` already pass (they guard the rule).

- [ ] **Step 4: Add the rules**

In `frontend/src/styles/_motion.scss`, append after V256-11's `li.att .row-fold-pad > .att-chip` rule (outside the reduced-motion block):

```scss
/* v256 §1 count-change glow. CountUp (ui/motion/count-up.ts) puts
 * .count-glow-up / .count-glow-down on its host for every later value change,
 * motion on or off, and takes it off at animationend. filter: drop-shadow,
 * not text-shadow, keeps the compositor gate (index Handoff 1); it runs for
 * --dur-count, the count's own 900ms, and leaves no fill behind. */
@keyframes sb-count-glow-up {
  from { filter: drop-shadow(0 0 6px var(--pos)); }
  to { filter: drop-shadow(0 0 0 transparent); }
}
@keyframes sb-count-glow-down {
  from { filter: drop-shadow(0 0 6px var(--neg)); }
  to { filter: drop-shadow(0 0 0 transparent); }
}
.count-glow-up { animation: sb-count-glow-up var(--dur-count) var(--ease-out); }
.count-glow-down { animation: sb-count-glow-down var(--dur-count) var(--ease-out); }
```

The reduced-motion block itself gets no line (spec §2: the glow stays). In the comment list above the block, add under V256-11's `leaving table row` line:

```text
 *   count-change glow (v256) no CSS line: colour only, it stays
```

- [ ] **Step 5: Run the CSS tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: PASS, 0 failed. The compositor gate passes because both keyframes animate only `filter`; `motion-home.spec.ts` finds both animation names defined in `_motion.scss`. If `scss-rules.spec.ts` flags a rule here, stop and return `BLOCKED` with the failing case rather than weakening the rule.

Then: `grep -cP "\x08" frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts` -- every count 0.

- [ ] **Step 6: Commit the CSS**

```bash
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): count-change glow keyframes on filter: drop-shadow, kept under reduced motion (V256-16)"
```

- [ ] **Step 7: Write the failing directive tests**

In `frontend/src/app/ui/motion/count-up.spec.ts`, change only the import line `import { COUNT_MS, CountUp, easeOutCubic } from './count-up';` to `import { COUNT_MS, CountUp, easeOutCubic, glowFor } from './count-up';`. Do not touch any existing `describe`, `it`, helper or host. Append at the end of the file:

```ts
/* Spec v256 §1 "Value change" and §2; index Handoff 9. A later value change
 * glows mint (up) or coral (down), whether or not the number counts; the first
 * value never glows. The class comes off at its own animationend, on the next
 * change (to replay) and on destroy. */
describe('glowFor (v256 §1)', () => {
  it('names no glow for a first value or an unchanged one', () => {
    expect(glowFor(null, 5)).toBeNull();
    expect(glowFor(5, 5)).toBeNull();
    expect(glowFor(0, -0)).toBeNull();
  });

  it('glows up for a rise and down for a fall, negatives included', () => {
    expect(glowFor(5, 6)).toBe('count-glow-up');
    expect(glowFor(6, 5)).toBe('count-glow-down');
    expect(glowFor(-2, -1)).toBe('count-glow-up');
    expect(glowFor(-1, -2)).toBe('count-glow-down');
  });
});

@Component({
  imports: [CountUp],
  template: `<span class="value" [class]="tone()" [sbCountUp]="value()" [countFormat]="format" countKey="figure:Win rate"></span>`,
})
class ToneHost {
  readonly value = signal<number | null>(50);
  readonly tone = signal('pos');
  readonly format = (value: number) => value.toFixed(1);
}

describe('CountUp count-change glow (v256 §1)', () => {
  const GLOWS = ['count-glow-up', 'count-glow-down'];

  function mountTone() {
    const fixture = TestBed.createComponent(ToneHost);
    fixture.detectChanges();
    const span = (fixture.nativeElement as HTMLElement).querySelector('.value') as HTMLElement;
    const change = (value: number | null) => {
      fixture.componentInstance.value.set(value);
      fixture.detectChanges();
    };
    const glows = () => GLOWS.filter((cls) => span.classList.contains(cls));
    return { fixture, span, change, glows };
  }

  /** jsdom has no AnimationEvent; the directive reads only animationName. */
  const animationEnd = (name: string) => Object.assign(new Event('animationend'), { animationName: name });

  for (const animate of [true, false]) {
    it(`never glows the first value (motion ${animate ? 'on' : 'off'})`, () => {
      configure(animate);
      const { glows } = mountTone();
      expect(glows()).toEqual([]);
    });

    it(`glows mint on a rise and coral on a fall (motion ${animate ? 'on' : 'off'})`, () => {
      configure(animate);
      const { change, glows } = mountTone();
      change(60);
      expect(glows()).toEqual(['count-glow-up']);
      change(40);
      expect(glows()).toEqual(['count-glow-down']);
    });
  }

  it('glows under reduced motion while the text is final at once and nothing counts', () => {
    configure(false);
    const { change, glows, span } = mountTone();
    change(75);
    expect(span.textContent).toBe('75.0');
    expect(frames).toHaveLength(0);
    expect(glows()).toEqual(['count-glow-up']);
    expect(TestBed.inject(MotionStarts).entries()).toEqual([]);
  });

  it('glows while the number counts, and the count itself is unchanged', () => {
    configure(true);
    const { change, glows, span } = mountTone();
    frame(0);
    frame(COUNT_MS);
    change(100);
    expect(glows()).toEqual(['count-glow-up']);
    expect(span.textContent).toBe('50.0');
    frame(1000);
    frame(1000 + COUNT_MS);
    expect(span.textContent).toBe('100.0');
    expect(TestBed.inject(MotionStarts).count('count-change')).toBe(1);
  });

  it('drops the glow at its own animationend and keeps it for any other animation', () => {
    configure(false);
    const { change, glows, span } = mountTone();
    change(60);
    span.dispatchEvent(animationEnd('sb-flash-up'));
    expect(glows()).toEqual(['count-glow-up']);
    span.dispatchEvent(animationEnd('sb-count-glow-down'));
    expect(glows()).toEqual(['count-glow-up']);
    span.dispatchEvent(animationEnd('sb-count-glow-up'));
    expect(glows()).toEqual([]);
  });

  it('replays the glow on a second rise: removed, then added again', () => {
    configure(false);
    const { change, glows, span } = mountTone();
    change(60);
    const removed = vi.spyOn(span.classList, 'remove');
    change(70);
    expect(removed).toHaveBeenCalledWith('count-glow-up');
    expect(glows()).toEqual(['count-glow-up']);
  });

  it("keeps the glow when the host's [class] binding changes in the same pass", () => {
    configure(false);
    const { fixture, span, glows } = mountTone();
    fixture.componentInstance.value.set(30);
    fixture.componentInstance.tone.set('neg');
    fixture.detectChanges();
    expect(span.classList.contains('value')).toBe(true);
    expect(span.classList.contains('neg')).toBe(true);
    expect(span.classList.contains('pos')).toBe(false);
    expect(glows()).toEqual(['count-glow-down']);
  });

  it('drops the glow when the value goes absent, and the value after that does not glow', () => {
    configure(false);
    const { change, glows } = mountTone();
    change(60);
    change(null);
    expect(glows()).toEqual([]);
    change(80);
    expect(glows()).toEqual([]);
  });

  it('drops the glow on destroy', () => {
    configure(false);
    const { fixture, change, glows } = mountTone();
    change(60);
    fixture.destroy();
    expect(glows()).toEqual([]);
  });
});
```

- [ ] **Step 8: Run the directive tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/count-up.spec.ts`
Expected: FAIL to compile or at run time on `glowFor` (not exported). Every existing case in the file is untouched and passes once it compiles.

- [ ] **Step 9: Implement the glow**

In `frontend/src/app/ui/motion/count-up.ts`:

1. Below `easeOutCubic`, add:

```ts
/** The two count-change glows (spec v256 §1); `styles/_motion.scss` animates them for `--dur-count`. */
export type CountGlow = 'count-glow-up' | 'count-glow-down';

/**
 * The glow a value change shows (spec v256 §1 "Value change", index Handoff 9):
 * none for a first value or an unchanged one, mint for a rise, coral for a fall.
 */
export function glowFor(previous: number | null, value: number): CountGlow | null {
  if (previous === null || previous === value) return null;
  return value > previous ? 'count-glow-up' : 'count-glow-down';
}
```

2. Change the decorator to `@Directive({ selector: '[sbCountUp]', host: { '(animationend)': 'onAnimationEnd($event)' } })`.

3. Add to the class doc comment, as its last paragraph:

```ts
 *
 * A later value change also puts `count-glow-up` or `count-glow-down` on the
 * host (spec v256 §1), whether or not the number counts: the glow is colour
 * only, so reduced motion keeps it (§2). The class comes off at its own
 * `animationend`, on the next change (so the keyframe replays) and on destroy.
```

4. Add the field `private glowing: CountGlow | null = null;` after `private frame: number | null = null;`.

5. In `render`, insert `this.showGlow(glowFor(previous, value));` directly after the `if (value === null) { … return; }` block and before `const kind = this.kindFor(previous, value);`. The method now reads:

```ts
  private render(value: number | null, format: Format, absent: string): void {
    this.cancel();
    const previous = this.target;
    this.target = value;
    if (value === null) {
      this.write(absent);
      return;
    }
    this.showGlow(glowFor(previous, value));
    const kind = this.kindFor(previous, value);
    if (kind === null || typeof requestAnimationFrame === 'undefined') {
      this.write(format(value));
      return;
    }
    this.play(kind === 'count-first' ? 0 : (previous ?? 0), value, format, kind);
  }
```

6. Replace `cancel` and add the three glow members after it:

```ts
  private cancel(): void {
    if (this.frame !== null && typeof cancelAnimationFrame !== 'undefined') cancelAnimationFrame(this.frame);
    this.frame = null;
    this.clearGlow();
  }

  /** Called from render after cancel() took any earlier glow off. */
  private showGlow(glow: CountGlow | null): void {
    if (glow === null) return;
    void this.host.offsetWidth; // one reflow between the removal and this add, so the keyframe replays
    this.host.classList.add(glow);
    this.glowing = glow;
  }

  private clearGlow(): void {
    if (this.glowing === null) return;
    this.host.classList.remove(this.glowing);
    this.glowing = null;
  }

  /** Only the glow's own keyframe (`sb-count-glow-up` / `-down`) ends it. */
  protected onAnimationEnd(event: AnimationEvent): void {
    if (this.glowing !== null && event.animationName === `sb-${this.glowing}`) this.clearGlow();
  }
```

`kindFor`, `play`, `write`, `COUNT_MS` and the constructor stay as they are (the destroy hook already calls `cancel()`).

- [ ] **Step 10: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/count-up.spec.ts --include src/app/ui/figure.spec.ts --include src/app/ui/metric-card.spec.ts --include src/app/ui/metric-chip.spec.ts --include src/app/ui/stat-tile.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: PASS, 0 failed. The four host specs prove the class does not disturb their `[class]` pins.

Then prove the existing count-up tests are byte-identical: `git diff -U0 frontend/src/app/ui/motion/count-up.spec.ts | grep "^-" | grep -v "^---"` prints exactly one line, the old `./count-up` import. And: `grep -cP "\x08" frontend/src/app/ui/motion/count-up.ts frontend/src/app/ui/motion/count-up.spec.ts` -- every count 0.

- [ ] **Step 11: Commit the directive**

```bash
git add frontend/src/app/ui/motion/count-up.ts frontend/src/app/ui/motion/count-up.spec.ts
git commit -m "feat(ui): sbCountUp glows mint or coral on every later value change, motion on or off (V256-16)"
```

### Task V256-17: Layout audit: mid-motion cases (page enter, tab slide, row insert)

**Model:** sonnet -- pure helpers with `node --test` cases plus a browser driver whose page functions are given in full; the only judgement (how to hold a CSS animation whose class comes off) is settled below.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` (three new exports appended at the end of the file)
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (one new import line and one new `describe` block, both at the end of the file)
- Modify: `frontend/scripts/layout-audit.mjs` (docstring paragraph, one import, two page functions, five driver functions, one line in `auditWidth`)

**Interfaces:**
- Consumes: v253 V253-19's lib exports `MID_TRANSITION_CHECKS` (`['overflow', 'offscreen', 'transition']`), `MID_TRANSITION_FRACTION` (0.5), `midTransitionFindings(raw, paused)`, `routePathOf(route)`, `transitionFrom(route)`, `appPrefix(loadedPath, fromPath)`, the existing `ROUTES`, `themeSuffix(theme)`; v253's driver pieces `navigateInApp(target)` (page function), `auditMid`, `auditPage`, `ready`, `isVisuallyHidden`, `vcenterGeometry`, `auditWidth`'s `opts.midTransition ? auditMid : auditFrozen` loop and its `limits`. V256-15's gallery hooks on `/ui`: `#motion-demo` and `button[data-demo=add-row]`. V256-6's `[sbTabSlide]` on the Analytics tab body (overview → attribution travels right, so `sb-slide-from-right` runs). V256-1's `sb-enter-up`, V256-2's `sb-slide-from-right`, V256-11's `sb-row-in` in `styles/_motion.scss`.
- Produces (ledger): `MID_MOTION_CASES` (frozen array of frozen `{ id: 'page-enter' | 'tab-slide' | 'row-insert', route: string, animations: readonly string[] }`); `motionCaseShot(caseId, width, theme): string` → `<case>@<width>[-navy]-motion.png`; `motionMidFindings(raw, paused)`; driver `pauseCssAnimations(page, names, fraction)` → number held, `auditMotionMid(page, kase, width, opts, limits)`, both run only under `--mid-transition`. V256-18 consumes the CLI (`--mid-transition` now also logs `[<case>]: paused N in-page animation(s)`).

How a case runs (per width, after v253's route loop, on the same page):
1. **Start the motion.** `page-enter`: load `transitionFrom(route)` (`/dashboard`) and navigate in-app to `/insights/analytics`, so v253's `entering` turns on and the slots fade up. `tab-slide`: load `/insights/analytics`, settle, click the tab named by the route's `tab=` query (Attribution). `row-insert`: load `/ui`, settle, click `Add row` in `#motion-demo`.
2. **Hold it half-way.** Pausing a CSS animation is not enough here: `data-route-enter` comes off after 750ms and `.row-enter` at `animationend`, and when the rule stops matching the browser cancels the CSS animation, paused or not, and the element jumps to its end state before the audit has measured it. So the page function waits (up to 60 frames) for the named animations, then replaces each with a paused script copy on the same element (`element.animate(effect.getKeyframes(), effect.getTiming())`) held at `MID_TRANSITION_FRACTION` of its end time, and cancels the CSS original. Script animations do not depend on selectors, so the frame holds until the release.
3. **Measure, shoot, release.** `auditPage` runs with v253's limits; `motionMidFindings` keeps `overflow` and `offscreen`, or reports `transition` when nothing was held (the motion never started: a broken case, never allow-listed). The shot is a viewport shot without `animations: 'disabled'` (that option would finish the held copies). Then every held copy is cancelled, so the next case starts clean.

Each case's findings carry `route: kase.route` (the part header's refinement of Handoff 12), so they validate against the allow-list. A sideways finding that v253's route loop already reported on the same route and selector merges with it under `dedupe` (count 2), which is right: it is the same defect.

- [ ] **Step 1: Confirm v253's audit shape and the hooks the cases drive**

```bash
git grep -n "export const MID_TRANSITION_CHECKS\|export const MID_TRANSITION_FRACTION\|export function midTransitionFindings\|export const routePathOf\|export const transitionFrom\|export function appPrefix" -- frontend/scripts/layout-audit-lib.mjs
git grep -n "async function auditMid\|function navigateInApp\|auditMid : auditFrozen\|const limits" -- frontend/scripts/layout-audit.mjs
git grep -n "^import\|^} from\|describe" -- frontend/scripts/layout-audit-lib.test.mjs
git grep -n 'id="motion-demo"\|data-demo="add-row"' -- frontend/src/app/workspaces/gallery/gallery.ts
git grep -n "@keyframes sb-enter-up\|@keyframes sb-slide-from-right\|@keyframes sb-row-in" -- frontend/src/styles/_motion.scss
```

Expected: all six lib exports; the driver's `auditMid`, `navigateInApp`, the `auditMid : auditFrozen` choice and `const limits` inside `auditWidth`; the test file's imports (note whether `describe` is already imported from `node:test`); both gallery hooks; all three keyframes. A missing v253 name or V256-15 hook: stop and return `BLOCKED: <name> missing` with the output. If v254, v255 or v257 restructured `auditWidth` (for example one context per route), the one-line hook in Step 6 goes wherever the per-width page is still open after the route loop; say where in the commit message.

- [ ] **Step 2: Write the failing lib tests**

Append at the end of `frontend/scripts/layout-audit-lib.test.mjs` (a separate import line keeps the existing import list untouched, so a rebase over v254/v255/v257 merges cleanly; ES imports are hoisted, so its place in the file does not matter). Drop the `import { describe } from 'node:test';` line if Step 1 showed the file already imports `describe`; `test`, `assert`, `readFileSync`, `join`, `dirname`, `fileURLToPath`, `ROUTES`, `MID_TRANSITION_CHECKS` and `routePathOf` are already imported:

```js
// v256 mid-motion cases (spec v256 Tests, Layout; index Handoff 12; part 4 header).
import { describe } from 'node:test';
import { MID_MOTION_CASES, motionCaseShot, motionMidFindings } from './layout-audit-lib.mjs';

describe('v256 mid-motion cases (spec v256 Tests, Layout)', () => {
  const appDir = join(dirname(fileURLToPath(import.meta.url)), '..', 'src');

  test('MID_MOTION_CASES: page enter, tab slide, row insert, in that order, all frozen', () => {
    assert.deepEqual(MID_MOTION_CASES.map((kase) => kase.id), ['page-enter', 'tab-slide', 'row-insert']);
    assert.ok(Object.isFrozen(MID_MOTION_CASES));
    for (const kase of MID_MOTION_CASES) {
      assert.ok(Object.isFrozen(kase), kase.id);
      assert.ok(Object.isFrozen(kase.animations), kase.id);
    }
  });

  test('each case holds the keyframe its motion runs', () => {
    assert.deepEqual(Object.fromEntries(MID_MOTION_CASES.map((kase) => [kase.id, [...kase.animations]])), {
      'page-enter': ['sb-enter-up'],
      'tab-slide': ['sb-slide-from-right'],
      'row-insert': ['sb-row-in'],
    });
  });

  test('every held animation is a keyframe defined in styles/_motion.scss', () => {
    const scss = readFileSync(join(appDir, 'styles', '_motion.scss'), 'utf8');
    for (const name of MID_MOTION_CASES.flatMap((kase) => kase.animations)) {
      assert.match(scss, new RegExp(`@keyframes ${name}\\s*\\{`), name);
    }
  });

  test('every case is measured on a distinct ROUTES path, so allow-list entries validate', () => {
    for (const kase of MID_MOTION_CASES) assert.ok(ROUTES.includes(kase.route), kase.route);
    assert.equal(new Set(MID_MOTION_CASES.map((kase) => kase.route)).size, MID_MOTION_CASES.length);
  });

  test('the tab slide starts on the page-enter page and lands on its Attribution tab; rows insert on /ui', () => {
    const [pageEnter, tabSlide, rowInsert] = MID_MOTION_CASES;
    assert.equal(pageEnter.route, '/insights/analytics');
    assert.equal(routePathOf(tabSlide.route), pageEnter.route);
    assert.equal(new URLSearchParams(tabSlide.route.split('?')[1]).get('tab'), 'attribution');
    assert.equal(rowInsert.route, '/ui');
  });

  test('the hooks the driver clicks exist: the gallery demo button and Attribution as the second tab', () => {
    const gallery = readFileSync(join(appDir, 'app', 'workspaces', 'gallery', 'gallery.ts'), 'utf8');
    assert.match(gallery, /id="motion-demo"/);
    assert.match(gallery, /data-demo="add-row"/);
    const analytics = readFileSync(join(appDir, 'app', 'workspaces', 'analytics', 'analytics.ts'), 'utf8');
    assert.match(analytics, /\{ id: 'overview', label: 'Overview' \}, \{ id: 'attribution', label: 'Attribution' \}/);
  });

  test('motionCaseShot names one viewport shot per case, width and theme', () => {
    assert.equal(motionCaseShot('row-insert', 390, 'graphite'), 'row-insert@390-motion.png');
    assert.equal(motionCaseShot('tab-slide', 1440, 'navy'), 'tab-slide@1440-navy-motion.png');
  });

  test('motionMidFindings: nothing held is one transition finding; otherwise only the sideways checks stay', () => {
    const raw = [
      { check: 'overflow', selector: 'main', text: '', detail: 'wider' },
      { check: 'tap', selector: 'a', text: 'x', detail: 'small' },
      { check: 'offscreen', selector: 'p', text: 'y', detail: 'past edge' },
    ];
    assert.deepEqual(motionMidFindings(raw, 2).map((f) => f.check), ['overflow', 'offscreen']);
    assert.deepEqual(motionMidFindings(raw, 0),
      [{ check: 'transition', selector: 'in-page animation', text: '', detail: 'no in-page animation to pause' }]);
    assert.deepEqual(motionMidFindings([], 1), []);
  });

  test('every check a motion case can report is one the mid-transition run judges', () => {
    const raw = [{ check: 'overflow' }, { check: 'offscreen' }, { check: 'clipped' }];
    for (const f of [...motionMidFindings(raw, 1), ...motionMidFindings(raw, 0)]) {
      assert.ok(MID_TRANSITION_CHECKS.includes(f.check), f.check);
    }
  });
});
```

- [ ] **Step 3: Run the lib tests to verify they fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL at load: `layout-audit-lib.mjs` does not provide an export named `MID_MOTION_CASES`.

- [ ] **Step 4: Add the lib exports**

Append at the end of `frontend/scripts/layout-audit-lib.mjs` (after `slug`; `themeSuffix` and `midTransitionFindings` are defined above it):

```js
/** Spec v256 Tests (Layout): the in-page motions `--mid-transition` also holds half-way, after the
 *  route cross-fades. `route` is where the held frame is measured (a ROUTES path, so an allow-list
 *  entry validates); `animations` are the CSS animation names held. The tab slide starts on the
 *  route's path and clicks the tab its `tab=` query names. */
export const MID_MOTION_CASES = Object.freeze([
  Object.freeze({ id: 'page-enter', route: '/insights/analytics', animations: Object.freeze(['sb-enter-up']) }),
  Object.freeze({ id: 'tab-slide', route: '/insights/analytics?tab=attribution', animations: Object.freeze(['sb-slide-from-right']) }),
  Object.freeze({ id: 'row-insert', route: '/ui', animations: Object.freeze(['sb-row-in']) }),
]);

/** A motion case's viewport shot: `<case>@<width>[-navy]-motion.png`. */
export const motionCaseShot = (caseId, width, theme) => `${caseId}@${width}${themeSuffix(theme)}-motion.png`;

/** A motion case's findings: the sideways checks, or `transition` when none of its animations ran. */
export function motionMidFindings(raw, paused) {
  if (paused === 0) return [{ check: 'transition', selector: 'in-page animation', text: '', detail: 'no in-page animation to pause' }];
  return midTransitionFindings(raw, paused);
}
```

- [ ] **Step 5: Run the lib tests to verify they pass**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, `fail 0` (v253's and every other plan's cases included).

- [ ] **Step 6: Wire the driver**

In `frontend/scripts/layout-audit.mjs` (the browser half has no unit test, v179's rule; the smoke run below and V256-18's runs are its proof):

1. Add `MID_MOTION_CASES, motionCaseShot, motionMidFindings` to the `./layout-audit-lib.mjs` import list.
2. In the docstring, after v253's `--mid-transition` paragraph, add:

```text
 * Under --mid-transition the run also holds three in-page motions per width, after the routes
 * (layout-audit-lib MID_MOTION_CASES, spec v256 Tests): a page enter (in-app navigation to
 * /insights/analytics, holding sb-enter-up), a tab slide (the Attribution tab on /insights/analytics,
 * holding sb-slide-from-right) and a row insert (Add row in the /ui gallery demo, holding sb-row-in).
 * Each named animation is swapped for a paused copy at MID_TRANSITION_FRACTION of its end time, so a
 * class that comes off meanwhile cannot end it; overflow and offscreen are re-measured, a viewport shot
 * <case>@<width>[-navy]-motion.png is written, and a case whose animation never started reports
 * `transition`.
```

3. Next to v253's page functions (after `navigateInApp`), add:

```js
/** Mid-transition run, v256 cases: wait up to `frames` frames for the CSS animations named in `names`,
 *  then swap each for a paused script copy at `fraction` of its end time. A CSS animation is cancelled
 *  when its rule stops matching (data-route-enter after 750ms, .row-enter at animationend), paused or
 *  not; a script copy is not. Returns how many were held. */
async function holdCssAnimations({ names, fraction, frames }) {
  const named = () => document.getAnimations().filter((animation) => names.includes(animation.animationName));
  let found = named();
  for (let i = 0; i < frames && found.length === 0; i += 1) {
    await new Promise((resolve) => requestAnimationFrame(resolve));
    found = named();
  }
  window.__sbAuditHeld = found.map((css) => {
    const { effect } = css;
    const end = effect.getComputedTiming().endTime;
    const pseudo = effect.pseudoElement ? { pseudoElement: effect.pseudoElement } : {};
    const held = effect.target.animate(effect.getKeyframes(), { ...effect.getTiming(), ...pseudo });
    held.pause();
    held.currentTime = Number.isFinite(end) ? end * fraction : 0;
    css.cancel();
    return held;
  });
  return found.length;
}

/** Ends every held copy: the elements show their end state and the next case starts clean. */
function releaseCssAnimations() {
  for (const held of window.__sbAuditHeld ?? []) held.cancel();
  window.__sbAuditHeld = [];
}
```

4. After `auditMid`, add:

```js
/** How long a v256 case waits for its animations to start: about one second of frames. */
const MOTION_WAIT_FRAMES = 60;

/** Holds every CSS animation named in `names` at `fraction` of its end time; resolves to how many. */
function pauseCssAnimations(page, names, fraction) {
  return page.evaluate(holdCssAnimations, { names: [...names], fraction, frames: MOTION_WAIT_FRAMES });
}

async function gotoReady(page, url, label) {
  await page.goto(url, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 })
    .catch(() => console.error(`still loading after 30s: ${label}`));
}

/** How each v256 case sets its motion going (spec v256 Tests, Layout; index Handoff 12). */
const MOTION_STARTS = Object.freeze({
  'page-enter': async (page, kase, opts, width) => {
    const from = transitionFrom(kase.route);
    await gotoReady(page, `${opts.base}${from}`, `${from} @${width}`);
    const prefix = appPrefix(new URL(page.url()).pathname, from);
    await page.evaluate(navigateInApp, `${prefix}${kase.route}`);
  },
  'tab-slide': async (page, kase, opts, width) => {
    const start = routePathOf(kase.route);
    await gotoReady(page, `${opts.base}${start}`, `${start} @${width}`);
    await page.waitForTimeout(opts.settle);
    const tab = new URLSearchParams(kase.route.split('?')[1]).get('tab');
    await page.getByRole('tab', { name: new RegExp(`^${tab}$`, 'i') }).click();
  },
  'row-insert': async (page, kase, opts, width) => {
    await gotoReady(page, `${opts.base}${kase.route}`, `${kase.route} @${width}`);
    await page.waitForTimeout(opts.settle);
    await page.locator('#motion-demo button[data-demo=add-row]').click();
  },
});

/** One v256 case at one width: start it, hold it half-way, measure sideways overflow, shoot, release. */
async function auditMotionMid(page, kase, width, opts, limits) {
  await MOTION_STARTS[kase.id](page, kase, opts, width);
  const paused = await pauseCssAnimations(page, kase.animations, MID_TRANSITION_FRACTION);
  const raw = await page.evaluate(auditPage, { ...limits, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() });
  await page.screenshot({ path: join(opts.out, motionCaseShot(kase.id, width, opts.theme)) }); // no animations: 'disabled', it would finish the held copies
  await page.evaluate(releaseCssAnimations);
  console.error(`${kase.route} @${width} [${kase.id}]: paused ${paused} in-page animation(s), ${raw.length} raw finding(s)`);
  return motionMidFindings(raw, paused);
}

async function auditMotionCases(page, width, opts, limits) {
  const findings = [];
  for (const kase of MID_MOTION_CASES) {
    const found = await auditMotionMid(page, kase, width, opts, limits);
    findings.push(...found.map((f) => ({ route: kase.route, width, ...f })));
  }
  return findings;
}
```

5. In `auditWidth`, after the route loop and before `return findings;`, add the one line:

```js
    if (opts.midTransition) findings.push(...(await auditMotionCases(page, width, opts, limits)));
```

No other function changes: `main`, `report`, `setUp` and the allow-list scope already use `runChecks(opts.midTransition)`, which judges `overflow`, `offscreen` and `transition`.

Run: `node --check frontend/scripts/layout-audit.mjs && node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: no syntax error; `fail 0`.

- [ ] **Step 7: Smoke run at one width**

Build and serve the local instance (part header), then:

```bash
mkdir -p logs/v256
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390 --mid-transition --out logs/v256/audit-mid-smoke > logs/v256/audit-mid-smoke.txt 2>&1; echo "mid exit $?"
grep -E "\[(page-enter|tab-slide|row-insert)\]" logs/v256/audit-mid-smoke.txt
ls logs/v256/audit-mid-smoke/*-motion.png
```

Expected: an exit of `0` or `1` (findings are V256-18's to judge); three case lines, each `paused N in-page animation(s)` with N at least 1 (page enter: one per non-empty slot; tab slide: the new tab body's children; row insert: 1); three `*@390-motion.png` shots. Read at most one shot, `row-insert@390-motion.png`: the new row is part-way down and part-faded on top of the demo table. A case line with `paused 0` is a driver or hook defect: fix it here (the case's start function, or the hook named in Step 1) and re-run; never hand V256-18 a case that holds nothing. Stop `admin_ui.py` afterwards.

Then: `grep -cP "\x08" frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs frontend/scripts/layout-audit.mjs` -- every count 0.

- [ ] **Step 8: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(ui): layout audit lib -- v256 mid-motion cases, shot names and findings (V256-17)"
git add frontend/scripts/layout-audit.mjs
git commit -m "feat(ui): --mid-transition holds a page enter, a tab slide and a row insert half-way and checks sideways overflow (V256-17)"
```

### Task V256-18: Audit and screenshots at five widths, docs, results, release

**Model:** haiku -- scripted runs with stated pass criteria, one doc paragraph and the standard bump; every finding that needs a judgement stops the task with `BLOCKED` instead of being decided here.

**Files:**
- Modify only if justified (Step 3): `frontend/scripts/layout-audit.allow.json`
- Modify: `docs/claude/ui-design.md` (one bullet in `## Checklist for every screen or control`) and its Codex mirror line in `AGENTS.md` (the `ui-design.md` bullet)
- Modify only if Step 6 finds a citation of the audit's modes: `.claude/skills/ux-designer/SKILL.md` plus `python scripts/dev/sync_codex.py`
- Modify: `docs/superpowers/specs/2026-11-27-v256-page-tab-and-list-transitions-design.md` (`## Results`, created here if no earlier task made it)
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`

**Interfaces:**
- Consumes: V256-17's CLI: `node frontend/scripts/layout-audit.mjs --base URL --widths W [--theme navy] [--mid-transition] [--out DIR]` (exit 0 clean, 1 unallowed findings, 2 cannot run); its log lines `paused N view-transition animation(s)` (v253 routes) and `[page-enter|tab-slide|row-insert]: paused N in-page animation(s)`; shots `<case>@<width>[-navy]-motion.png`. v252's `scripts/dev/ui_screenshot_diff.py` (`capture --label L [--replay-har]`, `compare --before L1 --after L2` exit 1 on any region over 0.1%, `review --before L1 --after L2`; `--widths` exists only once v254's V254-18 has landed). `scripts/dev/guide_sources.py`, `scripts/dev/skill_citations.py`, `scripts/dev/sync_codex.py`, `scripts/dev/build_version_matrix.py`, `tests/scripts/test_build_version_matrix.py`, `tests/hooks/test_codex_mirror.py`.
- Produces: the spec's `### V256-18` results, the ui-design bullet, the ui minor release and the regenerated `version_history.json`. Nothing later consumes them; the controller's merge, push, CI watch, `/panel` and `/close-out` follow (Step 10).

No full suite and no whole frontend run anywhere in this task: CI runs them after the push.

- [ ] **Step 1: Build and serve the final v256 tree**

Run `/replicate-prod-db` first if the shared `swing-db` container is down. Then:

```bash
mkdir -p logs/v256
npm --prefix frontend run build > logs/v256/build-18.txt 2>&1; echo "build exit $?"
grep -n -i "budget\|exceeded" logs/v256/build-18.txt
rm -rf swingbot/admin/static/app && mkdir -p swingbot/admin/static/app
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Expected: `build exit 0` and no budget line. Start `python admin_ui.py` in the background (Bash `run_in_background`) and wait until `python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:1234/app/', timeout=10).status)"` prints `200`. Sign in once with `node frontend/scripts/browse.mjs login --base http://localhost:1234` if the profile has no session (it loads `.env`'s credentials itself; never print them).

- [ ] **Step 2: Frozen audit, then the mid-transition audit, one width per run**

Each finished run leaves a `.ok` marker, so a cut-off session resumes where it stopped (`working-conventions.md` § Long runs must checkpoint):

```bash
run() { # $1 = name, rest = flags
  name=$1; shift
  [ -f "logs/v256/$name.ok" ] && { echo "$name done"; return; }
  node frontend/scripts/layout-audit.mjs --base http://localhost:1234 "$@" --out "logs/v256/$name" > "logs/v256/$name.txt" 2>&1
  code=$?; echo "$name exit $code"
  [ "$code" -eq 0 ] && touch "logs/v256/$name.ok"
}
for w in 390 820 1023 1024 1440; do
  run "audit-graphite-$w" --widths "$w"
  run "audit-navy-$w" --widths "$w" --theme navy
  run "audit-mid-$w" --widths "$w" --mid-transition
done
grep -h "paused 0" logs/v256/audit-mid-*.txt | wc -l
grep -hE "\[(page-enter|tab-slide|row-insert)\]" logs/v256/audit-mid-*.txt | wc -l
grep -h "unallowed" logs/v256/audit-*.txt
```

Expected: fifteen `exit 0` lines (or `done` for runs a previous session finished); the `paused 0` count `0` (every route cross-fades and every in-page case held its animation); the case-line count `15` (three cases at five widths); every `layout audit …` summary line `0 unallowed`. The mid run is graphite only: a theme changes colours, not geometry.

- [ ] **Step 3: Read a red run**

- **Exit 2** is a setup fault (session, server, theme, no data for a `:placeholder`): fix the setup and re-run that width (its `.ok` is missing, so `run` repeats it), never skip a width.
- **`paused 0` on an in-page case** (`[page-enter]`, `[tab-slide]` or `[row-insert]` with `transition`): the motion never started at that width. Stop with `BLOCKED: <case> holds nothing @<width>` and the log lines; it is a V256-17 driver or hook defect, not an allow-list entry.
- **`paused 0` on a route** (v253's line): the route cross-fade did not run there; stop with `BLOCKED: no view transition on <route> @<width>` (a v253 hook defect).
- **`overflow`, `offscreen`, `clipped` or `tap`** on an app control, label or row, frozen or mid-motion, is a defect, never allow-listed. Per the UI fix-wave rule (one page per task, `ui-design.md` § UI tasks), stop with `BLOCKED: layout audit findings on <n> pages: <route @width check selector …>` so the controller adds one fix task per page; after those land, delete the affected `.ok` markers and re-run Step 2.
- **A finding inside a canvas, a third-party chart or a browser-native part** gets an `entries` row in `frontend/scripts/layout-audit.allow.json` (`route`, `width`, `check`, `selector` exactly as printed, a `reason` of 10+ characters, today's `date`), committed with Step 8's results commit; delete that width's `.ok` and re-run it to confirm `0 unallowed`.

Then look at four shots, no more (`ui-design.md`: at most four image reads): `logs/v256/audit-mid-390/tab-slide@390-motion.png` (the Attribution body part-way in from the right, nothing past the right edge), `logs/v256/audit-mid-390/row-insert@390-motion.png` (the new row part-way down and faded, the rows below still), `logs/v256/audit-mid-390/page-enter@390-motion.png` (the analytics sections part-way up, later ones fainter) and `logs/v256/audit-mid-1440/tab-slide@1440-motion.png`. A shot that shows content past the viewport's right edge while the audit said `0 unallowed` is a `BLOCKED` with the shot's path.

- [ ] **Step 4: v252's screenshot script at the same widths**

`logs/` is git-ignored, so the earlier shots and the HAR set live in the checkout of whichever plan captured them last. Find them:

```bash
for d in . $(git worktree list --porcelain | sed -n 's/^worktree //p'); do ls -dt "$d"/logs/v252-shots/*/ 2>/dev/null | head -3; done
git log --oneline -6 --grep "release(ui)" main
python scripts/dev/ui_screenshot_diff.py capture --help | grep -c -- "--widths"
```

The baseline is the label of the plan whose `release(ui)` commit is the newest one on `main` before v256's branch point (`v257`, `v255`, `v254` or `v253`, else `after-p2`). Copy that checkout's whole `logs/v252-shots/` into this worktree's `logs/` if it is not here. With `W` set to ` --widths 390,820,1023,1024,1440` when the help count printed `1` and to nothing when it printed `0` (v252's default widths are those five):

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v256 --replay-har$W > logs/v256/shots.txt 2>&1; echo "capture exit $?"
python scripts/dev/ui_screenshot_diff.py compare --before <baseline> --after v256; echo "compare exit $?"
python scripts/dev/ui_screenshot_diff.py review --before <baseline> --after v256
```

Expected: `capture exit 0`, no `cannot shoot` line; `compare exit 0` (spec Goal: no region over 0.1% once motion has settled; the tab underline and the pill sit where the old border and background were, and every v256 animation ends at rest). On `compare exit 1`, open `logs/v252-shots/review/index.html`: a region explained by a plan that merged after the baseline was captured is recorded in the Results with that plan's id; a region v256 explains (an indicator off by a pixel, a row tint left behind, a slot not at full opacity) is a defect handled like an audit finding in Step 3. If no baseline exists in any checkout, capture live (drop `--replay-har`), skip `compare` and `review`, and say so in the Results. Stop `admin_ui.py` afterwards.

- [ ] **Step 5: Which guide chapters the plan touched**

Run: `python scripts/dev/guide_sources.py main..HEAD`
Expected: `guide: no chapter sources touched` (brief §1: guide `sources:` list backend paths and `workspaces/guide/pipeline-diagram.ts` only, none of v256's files). If it names a chapter, stop with `BLOCKED: guide chapter <name> lists a v256 file` (the reader-visible text is the controller's call).

- [ ] **Step 6: Skills and agents that cite the audit**

```bash
git grep -n "mid-transition\|MID_TRANSITION\|MID_MOTION\|count-up\|sbCountUp\|rowMotion\|sbTabSlide" -- .claude/skills .claude/agents
python scripts/dev/skill_citations.py
```

Expected: no hit, and `skill_citations.py` exits 0. `ux-designer` and `task-implementer` cite `layout-audit.mjs` without its modes, which stays true. A hit that describes the audit's modes or a v256 symbol wrongly: correct that line, run `python scripts/dev/sync_codex.py`, and commit both as `docs(skills): align <skill> with v256 (V256-18)`. Record `skills: none affected` or the commit in the Results.

- [ ] **Step 7: The ui-design bullet and its Codex mirror**

In `docs/claude/ui-design.md`, `## Checklist for every screen or control`, insert this bullet directly after the `- **Before merging any UI change, run the layout audit** …` bullet (it ends `It is not in CI (spec v179 §6a.6).`):

```markdown
- **Motion is audited while it moves (v253, v256).** The default audit run
  freezes every animation at its end state before it measures. A change that
  adds or changes motion (a transition, a keyframe, an enter or leave
  animation) also runs
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,820,1023,1024,1440 --mid-transition`:
  it enters every route in-app with the route cross-fade paused half-way, then
  holds three in-page motions half-way (`MID_MOTION_CASES` in
  `layout-audit-lib.mjs`: a page enter on `/insights/analytics`, a tab slide to
  its Attribution tab, a row insert in the `/ui` gallery demo) and judges only
  `overflow`, `offscreen` and `transition` (nothing was there to pause). It runs
  in graphite only and never with `--prune`. A new in-page motion that could
  widen a page adds its case to `MID_MOTION_CASES` in the same commit.
```

In `AGENTS.md`, in the `ui-design.md` bullet (the one that already names `layout-audit.mjs`), insert this sentence directly before its last sentence, the one starting `UI: `:

```text
A change that adds motion also runs it with `--mid-transition` (route cross-fade and in-page motion held half-way).
```

Run: `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`
Expected: PASS (`0 failed`). Then `grep -cP "\x08" docs/claude/ui-design.md AGENTS.md` -- every count 0.

```bash
git add docs/claude/ui-design.md AGENTS.md
git commit -m "docs(ui-design): the layout audit's mid-transition run and v256's in-page motion cases (V256-18)"
```

- [ ] **Step 8: Results in the spec**

If the spec has no `## Results` heading, add one at the end of the file. Under it append, every bracket filled from Steps 2-6 now (the release line after Step 9 prints the versions):

```markdown
### V256-18 -- audits, screenshots and release (<YYYY-MM-DD>)

- Frozen audit, 390/820/1023/1024/1440: graphite [n] unallowed, navy [n] unallowed; allowed [n] ([list or "none"]).
- Mid-transition audit (graphite): routes with no view transition [n]; in-page cases holding nothing [n] of 15; sideways findings [n]. Shots read: tab slide @390 and @1440, row insert @390, page enter @390 -- [one line on what they show].
- Allow-list entries added: [n] ([route @width check selector -- reason] or "none").
- Screenshots `v256` against `[baseline]`: compare exit [n]; [regions over 0.1% and which plan explains each, or "none", or "live capture, no compare: no baseline"].
- Guide: [guide_sources.py output]; close-out records `guide: no reader-visible change`. Skills: [none affected / commit].
- Release: ui [old] -> [new]; bot unchanged.
```

```bash
git add docs/superpowers/specs/2026-11-27-v256-page-tab-and-list-transitions-design.md frontend/scripts/layout-audit.allow.json
git commit -m "docs(v256): results -- frozen and mid-motion layout audits, screenshots (V256-18)"
```

`git add` of an unchanged allow-list adds nothing.

- [ ] **Step 9: Bump ui minor, then regenerate the history (Handoff 13)**

The spec's `**Version:**` line is a forecast; v252, v253 and possibly v254, v255 and v257 bump first. Read `VERSION.json` now and bump only `ui` (the plan changes no bot code):

```bash
python - <<'EOF'
import datetime, json, pathlib
p = pathlib.Path("VERSION.json")
v = json.loads(p.read_text(encoding="utf-8"))
before = v["ui"]
major, minor, _ = (int(x) for x in v["ui"].split("."))
v["ui"] = f"{major}.{minor + 1}.0"
v["ui_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
p.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8")
print("ui", before, "->", v["ui"], "| bot", v["bot"], "unchanged")
EOF
```

Fill the Results' release line and amend it into Step 8's commit (`git add <spec>; git commit --amend --no-edit`), then commit the bump alone (the generator reads `git log` for `VERSION.json`; an uncommitted bump is recorded as `working tree`), regenerate, and commit the artifact with the same summary:

```bash
git add VERSION.json
git commit -m "release(ui): <ui> -- v256 page sections fade up, tabs slide with one indicator, live table rows enter and leave, count-change glow"
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): <ui> -- v256 page sections fade up, tabs slide with one indicator, live table rows enter and leave, count-change glow"
git status --short
```

Replace `<ui>` with the printed version. Expected: the matrix test PASS (`0 failed`); `git status --short` prints nothing (`logs/` and `swingbot/admin/static/app/` are git-ignored). The implementer stops here and reports the commit list, the Results block and any `BLOCKED` line.

- [ ] **Step 10: Controller: merge, push, CI watch, panel, close-out**

Run by the controller on `main`, not by the implementer:

1. Merge the worktree branch into `main` per the `worktree-lifecycle` skill (check for a concurrent session on the branch first), then `git push origin main`.
2. Watch the pipeline (`working-conventions.md` § Pipeline watch): `gh run list --branch main --limit 1 --json databaseId,status,conclusion` for the id, then `gh run watch <id> --exit-status` with `run_in_background`. Red: `gh run view <id> --log-failed > <scratchpad>/v256-ci.txt`, read only the failing test names and assertion lines, fix each alone (`node frontend/scripts/ng-test.mjs frontend --include <spec>` or `python scripts/dev/testrun.py file <test>`), commit scoped, push and watch the new run. A load-sensitive timeout that passes alone is re-run with `gh run rerun <id> --failed` and recorded. A deploy-job failure touches production: stop and tell the partner. The plan is not closed while the run is red or pending.
3. `/panel ux-designer,senior-engineer` over `<merge>^1...<branch>` and the spec's Results (the spec's `**Panel:**` line). An unresolved `BLOCKING` finding stops here.
4. `/close-out`. Its Steps 3-4 (bump, then regenerate) are already in the log from Step 9: confirm with `git log --oneline -3 -- VERSION.json swingbot/admin/version_history.json` and do not bump again. Step 5b: `skills: none affected` (or Step 6's commit) and `guide: no reader-visible change` in the move commit. Step 6: `git mv` the index and the four part files into `docs/superpowers/plans/implemented/` and the spec into `docs/superpowers/specs/implemented/` (no other live plan builds from it), re-pointing any reference to their paths. Step 7: remove the worktree and its branch after `git rev-list --count main..<branch>` prints `0`; never a branch whose name contains `backup`.

