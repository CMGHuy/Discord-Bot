# v277 — Trading desk, release 2, part 7: tabs, segments, tags, hints, skeletons and empty states

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.5 Other primitives; "Brief-time corrections, release 2", correction 9, wins over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md): Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

This part applies §2.5 to the small primitives. Tabs keep a static underline and the segmented controls an outlined
selected segment; the sliding indicator that moved between them is deleted (V277-38). An `sb-chip` becomes a tag:
the tone colours its words on one hairline, no tint, `--radius-sm` corners (V277-38b). `sb-hint` icons sit on the
text baseline, skeletons stop shimmering, and a heading focused by the router draws no ring (V277-39). Last, every
empty state says when its data will appear: `sb-empty-state` gains a required `reason` sentence, the old enum input
becomes `kind`, and the direct call sites (V277-40) and the data-table callers (V277-41) pass a sentence. `sb-async`'s
24 callers are part 8's V277-42.

Every frontend command runs from the repository root of the release-2 worktree (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 14: Tabs, segments and tags

### Task V277-38: Tabs underlined, segments outlined, the sliding indicator deleted

**Model:** sonnet — removes one measured element from three components and restyles their selected state, with the specs that pinned the slide; several files, no new logic.

**Files:**
- Modify: `frontend/src/app/ui/layout.ts` (`TabBar`: template span, indicator members, `placeIndicator`, the `./motion/indicator` import)
- Modify: `frontend/src/app/ui/layout.tab-bar.component.scss`, `frontend/src/app/ui/layout.spec.ts`
- Modify: `frontend/src/app/ui/segmented.ts`, `frontend/src/app/ui/segmented.component.scss`, `frontend/src/app/ui/segmented.spec.ts`
- Modify: `frontend/src/app/shell/section-tabs.ts`, `frontend/src/app/shell/section-tabs.component.scss`, `frontend/src/app/shell/section-tabs.spec.ts`
- Delete: `frontend/src/app/ui/motion/indicator.ts`, `frontend/src/app/ui/motion/indicator.spec.ts`
- Modify (outside the ledger row, reported): `frontend/src/app/ui/motion/tab-slide.ts` and `tab-slide.spec.ts` (they import `Travel`/`travelOf` from `./indicator`; both move into `tab-slide.ts` until V277-44 deletes it), `frontend/src/app/ui/toolbar.spec.ts` (`ACCENT_STATE` names `.segment-indicator`)
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`

**Interfaces:**
- Consumes (V277-35c): `_motion.scss` and `motion-css.spec.ts` as V277-35c left them (`KEYFRAMES` without `sb-pulse-blink`).
- Produces: no `.sb-indicator`, `.tab-indicator` or `.segment-indicator` anywhere; `ui/motion/indicator.ts` gone;
  `TabSlide`'s file exports `type Travel = 'left' | 'right'` and `travelOf(previous: number, next: number): Travel | null`
  (V277-44 deletes them with the file). The selected tab is `.tab.active` with `border-bottom-color: var(--accent)`;
  the selected segment (`sb-segmented`, `sb-section-tabs`) is `.segment.current` with `color: var(--accent)` and
  `border-color: var(--accent)`, no fill.

§2.5 says tabs are underlined and segmented controls outlined; correction 7 removes the tab indicator slide. The
indicator was one absolutely positioned span per strip, measured from layout and moved by a transform; with the
slide gone it is only a slower way to draw a border, so each component draws the state on the selected element
itself. Nothing moves: the tab keeps its `transition(color)` (120ms hover colour, kept by §2.6) and its border
changes at once. The segment outline is the `pressed` button's look from V277-18 (accent text and border), so a
segmented group and an independent toggle read the same. The control family stays flat (`toolbar.spec.ts`: no
`box-shadow`), which is why the outline is a border, not an inset shadow.

- [ ] **Step 1: Rewrite the pins (the failing tests)**

`frontend/src/app/ui/layout.spec.ts`: replace the whole `describe('sb-tab-bar sliding indicator (v256 §1)', …)` block
and its leading comment (`/* Spec v256 §1 "Tab and segment switch": one underline that slides …`) with:

```ts
/* v277 §2.5: tabs are underlined, statically. The active tab's own 2px
 * bottom border takes the accent: no indicator element, nothing slides. */
describe('sb-tab-bar static underline (v277 §2.5)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  async function mount(active: string) {
    const f = TestBed.createComponent(ActiveTabHost);
    f.componentInstance.active.set(active);
    f.detectChanges();
    await f.whenStable();
    f.detectChanges();
    return f;
  }

  const activeLabels = (f: ComponentFixture<ActiveTabHost>) =>
    [...(f.nativeElement as HTMLElement).querySelectorAll('[role="tab"].active')].map((tab) => tab.textContent!.trim());

  it('draws no indicator element; the active tab alone carries .active', async () => {
    const f = await mount('execution');
    expect((f.nativeElement as HTMLElement).querySelector('.sb-indicator, .tab-indicator')).toBeNull();
    expect(activeLabels(f)).toEqual(['Execution']);
  });

  it('moves the underline with the active tab', async () => {
    const f = await mount('overview');
    f.componentInstance.active.set('edge');
    f.detectChanges();
    await f.whenStable();
    expect(activeLabels(f)).toEqual(['Edge']);
  });

  it('underlines the active tab with its own accent border, which never transitions', () => {
    const css = componentCss('app/ui/layout.ts', 'sb-tab-bar');
    expect(ruleBody(css, '.active')).toBe('color: var(--text); border-bottom-color: var(--accent);');
    // The transparent 2px border stays on every tab, so choosing one changes no height.
    expect(ruleBody(css, '.tab')).toContain('border-bottom: 2px solid transparent;');
    expect(ruleBody(css, '.tab')).not.toMatch(/transition[^;]*border/);
    expect(css).not.toMatch(/indicator/);
    expect(SOURCE).not.toMatch(/motion\/indicator|placeIndicator|IndicatorBox/);
  });
});
```

`frontend/src/app/ui/segmented.spec.ts`:

- In `describe('Segmented is flat (v195 Phase 2)')`, replace the two lines
  `expect(ruleBody(componentCss('app/ui/segmented.ts'), '.current')).toBe('color: var(--text);');` and
  `expect(ruleBody(componentCss('app/ui/segmented.ts'), '.segment-indicator')).toContain('background: var(--accent-soft);');`
  with
  `expect(ruleBody(componentCss('app/ui/segmented.ts'), '.segment.current')).toBe('color: var(--accent); border-color: var(--accent);');`
- Replace the whole `describe('Segmented sliding pill (v256 §1)', …)` block and its leading comment with:

```ts
/* v277 §2.5: segmented controls are outlined. The selected segment carries the
 * accent as its text and its 1px border, with no fill, and no element moves
 * between segments. */
describe('Segmented outlined selection (v277 §2.5)', () => {
  let fixture: ComponentFixture<Host>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const current = () => [...el().querySelectorAll('.segment.current')].map((b) => b.textContent!.replace(/\s+/g, ' ').trim());

  it('draws no indicator element: the track holds only its segments', () => {
    expect(el().querySelector('.sb-indicator, .segment-indicator')).toBeNull();
    expect([...el().querySelector('.track')!.children].every((child) => child.classList.contains('segment'))).toBe(true);
  });

  it('moves the current class with the value, and nothing else', () => {
    (el().querySelectorAll('button')[2] as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(current()).toEqual(['Closed 12']);
  });

  it('outlines the selected segment in the accent with no fill; the others keep their separators', () => {
    const css = componentCss('app/ui/segmented.ts');
    expect(ruleBody(css, '.segment.current')).toBe('color: var(--accent); border-color: var(--accent);');
    expect(ruleBody(css, '.segment')).toContain('border: 1px solid transparent;');
    expect(ruleBody(css, '.segment')).toContain('border-left-color: var(--border);');
    expect(ruleBody(css, '.segment:first-child')).toBe('border-left-color: transparent;');
    expect(css).not.toMatch(/accent-soft|isolation|z-index|indicator/);
  });
});
```

- The `vitest` import on line 1 becomes `import { beforeEach, describe, expect, it } from 'vitest';` (`afterEach` and `vi`
  were used only by the deleted block); `ComponentFixture` and `signal` stay.

`frontend/src/app/shell/section-tabs.spec.ts`:

- In `it("grows each segment to the hit size and reuses sb-segmented's tokens, no literal colour", …)` replace the
  `'.current'` and `'.segment-indicator'` lines with
  `expect(ruleBody(componentCss('app/shell/section-tabs.ts'), '.segment.current')).toBe('color: var(--accent); border-color: var(--accent);');`
- Replace the whole `describe('SectionTabs sliding pill (v256 §1)', …)` block and its leading comment with:

```ts
/* v277 §2.5: the section tabs share sb-segmented's outlined selection; nothing slides. */
describe('SectionTabs outlined selection (v277 §2.5)', () => {
  let fixture: ComponentFixture<SectionTabs>;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([{ path: '**', component: Blank }])],
    });
    fixture = TestBed.createComponent(SectionTabs);
  });

  it('draws no indicator; the current section is the one outlined link', () => {
    fixture.componentRef.setInput('entry', entry('/insights'));
    fixture.componentRef.setInput('active', section('/insights/research'));
    fixture.detectChanges();
    const nav = (fixture.nativeElement as HTMLElement).querySelector('nav')!;
    expect(nav.querySelector('.sb-indicator, .segment-indicator')).toBeNull();
    expect([...nav.children].every((child) => child.matches('a.segment'))).toBe(true);
    expect([...nav.querySelectorAll('a.segment.current')].map((a) => a.textContent!.trim())).toEqual(['Research']);
  });

  it('keeps no measuring code', () => {
    expect(SOURCE).not.toMatch(/motion\/indicator|afterRenderEffect|IndicatorBox/);
  });
});
```

- The `vitest` import becomes `import { beforeEach, describe, expect, it } from 'vitest';`.

`frontend/src/app/ui/motion/tab-slide.spec.ts`: add the two `travelOf` cases from `indicator.spec.ts` (copied verbatim,
`describe('travelOf (v256 §1)', …)` with its two `it`s) at the end of the file, and change the import to
`import { TabSlide, travelOf } from './tab-slide';`.

`frontend/src/app/ui/toolbar.spec.ts`: in `ACCENT_STATE`, delete `|\.segment-indicator\b` (the element no longer exists).

`frontend/src/app/ui/motion-css.spec.ts`:

- Rename `describe('tab indicator and tab slide (v256 §1)', …)` to `describe('tab slide (v256 §1); no tab indicator (v277 §2.5)', …)`.
- Replace `it('positions one 1px indicator that scales from its left edge', …)` and
  `it('slides the indicator only once it is ready, on transform alone', …)` with:

```ts
  it('declares no tab or segment indicator: the selected element draws its own state (v277 §2.5)', () => {
    expect(MOTION).not.toContain('sb-indicator');
  });
```

- In `it('under reduced motion swaps the content and makes the indicator jump', …)`, rename it
  `'under reduced motion swaps the tab content in place'` and delete its line
  `expect(bodiesFor(block, ':root .sb-indicator.ready')).toEqual(['transition: none;']);`.
- In `describe('no will-change from v256 (spec v256 §1)')`, delete `'src/app/ui/motion/indicator.ts',` from `TOUCHED`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/layout.spec.ts --include src/app/ui/segmented.spec.ts --include src/app/shell/section-tabs.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion/tab-slide.spec.ts`
Expected: FAIL — the three components still render their indicator span; `.active`/`.current` carry no accent;
`_motion.scss` still declares `.sb-indicator`; `tab-slide.ts` exports no `travelOf`.

- [ ] **Step 3: Move `travelOf` and delete the indicator module**

In `frontend/src/app/ui/motion/tab-slide.ts`, replace `import { Travel, travelOf } from './indicator';` with:

```ts
/** Where the reader moved: towards a later tab is 'right'. */
export type Travel = 'left' | 'right';

/** The travel from tab index `previous` to `next`; null when either is unknown (< 0) or they are equal. */
export function travelOf(previous: number, next: number): Travel | null {
  if (previous < 0 || next < 0 || previous === next) return null;
  return next > previous ? 'right' : 'left';
}
```

Delete `frontend/src/app/ui/motion/indicator.ts` and `frontend/src/app/ui/motion/indicator.spec.ts` from disk; Step 6 stages the deletion.

- [ ] **Step 4: Draw the state on the selected element**

`frontend/src/app/ui/layout.ts`:

- Delete the line `import { IndicatorBox, indicatorTransform, measureIndicator } from './motion/indicator';`.
- In `TabBar`'s template delete the two-line `<span class="sb-indicator tab-indicator" … ></span>`.
- In `TabBar` delete the members `indicator`, `indicatorReady`, `indicatorCss` (with their doc comments) and the
  method `placeIndicator` (with its doc comment). `reveal()` becomes:

```ts
  private reveal(): void {
    const list = this.tabList().nativeElement;
    revealActive(list, list.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]'));
    this.measure();
  }
```

`frontend/src/app/ui/layout.tab-bar.component.scss`: replace

```scss
.active {
  color: var(--text);
}
/* v256 §1: the one underline; the global .sb-indicator rule positions it and slides it. */
.tab-indicator { bottom: 0; height: 2px; background: var(--accent); }
```

with

```scss
/* v277 §2.5: the underline is the active tab's own 2px border, static. */
.active {
  color: var(--text);
  border-bottom-color: var(--accent);
}
```

`frontend/src/app/ui/segmented.ts`:

- The two import lines become
  `import { ChangeDetectionStrategy, Component, ElementRef, computed, input, model, viewChildren } from '@angular/core';`
  (the `./motion/indicator` import is deleted).
- In the template, `<div #track class="track" …>` loses `#track`, and the two-line
  `<span class="sb-indicator segment-indicator" … ></span>` is deleted.
- In `Segmented` delete `track`, `indicator`, `indicatorReady`, `indicatorCss` (with their doc comments), the whole
  `constructor() { … }` and `placeIndicator`. `onKeydown`, `focusIndex`, `segments`, `many`, `radio`, `semantics` stay.

`frontend/src/app/ui/segmented.component.scss`:

- `.track`: delete `position: relative;` and `isolation: isolate;`.
- `.segment`: delete `position: relative;` and `z-index: 1;`; replace `border: 0;` and `border-left: 1px solid var(--border);`
  with `border: 1px solid transparent;` and `border-left-color: var(--border);`.
- `.segment:first-child { border-left: 0; }` becomes `.segment:first-child { border-left-color: transparent; }`.
- Replace `.current { color: var(--text); }` and the `.segment-indicator` rule with its comment by:

```scss
/* v277 §2.5: outlined, as a pressed button is: accent text and border, no fill. */
.segment.current {
  color: var(--accent);
  border-color: var(--accent);
}
```

`frontend/src/app/shell/section-tabs.ts`:

- Imports become `import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';`, the
  `RouterLink` import, and `import { NavEntry, NavSection } from './nav';` (the `../ui/motion/indicator` import is deleted).
- In the template `<nav #track class="track" …>` loses `#track`; the two-line indicator span is deleted.
- In `SectionTabs` delete `track`, `indicator`, `indicatorReady`, `indicatorCss`, `measuredEntry` (with their doc
  comments), the `constructor` and `placeIndicator`. `entry`, `active`, `sections`, `label` stay.

`frontend/src/app/shell/section-tabs.component.scss`: the same edits as `segmented.component.scss` (`.track` loses
`position`/`isolation`; `.segment` loses `position`/`z-index` and `border-left: 1px solid var(--border);` becomes
`border: 1px solid transparent;` plus `border-left-color: var(--border);`; `:first-child` sets
`border-left-color: transparent;`; `.current` and `.segment-indicator` become the `.segment.current` rule above).

`frontend/src/styles/_motion.scss`:

- Delete the comment `/* v256 §1 tab and segment switch. One indicator per strip: …` and the rules `.sb-indicator { … }`
  and `.sb-indicator.ready { … }`.
- In the reduced-motion header list delete the line ` *   tab indicator (v256)     jumps to the chosen tab, no slide`.
- Inside `@media (prefers-reduced-motion: reduce)` delete `  :root .sb-indicator.ready { transition: none; }`.

Then `git grep -n "sb-indicator\|segment-indicator\|tab-indicator\|motion/indicator" -- frontend/src` prints only the
assertions written in Step 1.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/layout.spec.ts --include src/app/ui/segmented.spec.ts --include src/app/shell/section-tabs.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion/tab-slide.spec.ts --include src/app/ui/toolbar.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/shell/shell.spec.ts`
Expected: PASS. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/layout.ts frontend/src/app/ui/layout.tab-bar.component.scss frontend/src/app/ui/layout.spec.ts \
  frontend/src/app/ui/segmented.ts frontend/src/app/ui/segmented.component.scss frontend/src/app/ui/segmented.spec.ts \
  frontend/src/app/shell/section-tabs.ts frontend/src/app/shell/section-tabs.component.scss frontend/src/app/shell/section-tabs.spec.ts \
  frontend/src/app/ui/motion/tab-slide.ts frontend/src/app/ui/motion/tab-slide.spec.ts frontend/src/app/ui/toolbar.spec.ts \
  frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git rm frontend/src/app/ui/motion/indicator.ts frontend/src/app/ui/motion/indicator.spec.ts
git commit -m "feat(ui): static tab underline and outlined segments; the sliding indicator is deleted (v277 V277-38)"
```

### Task V277-38b: `sb-chip` is a tag: tone as text on one hairline, `--radius-sm` corners, no tint

**Model:** haiku — one stylesheet loses four tints and changes one corner token, two doc comments and two spec gates follow; mechanical.

**Files:**
- Modify: `frontend/src/app/ui/chip.component.scss` (`.chip` corner; `.good`, `.warn`, `.info`, `.bad` lose the tint)
- Modify: `frontend/src/app/ui/chip.ts` (doc comments only)
- Modify: `frontend/src/app/ui/chip.spec.ts`
- Modify (outside the ledger row, reported): `frontend/src/app/ui/toolbar.spec.ts` (the control-family radius gate
  allows only `--panel-inner-radius` and `--chip-radius`; `chip.ts` is in `FAMILY`)

**Interfaces:**
- Consumes (release 1): V277-11b's `Chip` (inputs `label`, `tone`; no `caps`), V277-14c's warn chip that draws the
  glyph itself (`chip.component.scss` is a `KEEP` row in `warn-readers.spec.ts`, proof `WARNING_ICON` in `chip.ts`;
  `.warn` keeps `color: var(--warn)`, so the row stays true). V277-38's `toolbar.spec.ts` (no `.segment-indicator`).
- Produces: `.chip { border: 1px solid var(--border-strong); border-radius: var(--radius-sm); … }`; every tone rule is
  `color: <token>` alone; no chip rule reads a `-soft` token or sets a background.

Correction 9: a chip with no tone is the neutral status tag; a toned chip keeps its tone as text and a 1px border
and loses the background tint; corners are `--radius-sm`. The 1px border is the chip's one hairline
(`--border-strong`), which every chip already draws: the quality bands have read as "text colour on the hairline"
since v195, and the four state tones (`good`, `warn`, `info`, `bad`) now read the same way instead of a tint with a
transparent border. The word says what kind of chip it is; the warn chip also leads with the release-1 glyph.
`--chip-radius` stays a token (the shell pills, toolbar, switch and others still read it); only `sb-chip` moves to
`--radius-sm`. The value is never restated here (Global Constraints).

- [ ] **Step 1: Rewrite the pins (the failing tests)**

In `frontend/src/app/ui/chip.spec.ts`:

- Replace `it('tints the three state tones rather than outlining them', …)` and
  `it('v86: tints bad as good\'s mirror and leaves muted dimmer than neutral', …)` with:

```ts
  it('v277 §2.5: a state tone colours its words on the hairline and tints nothing', () => {
    for (const [tone, token] of [['good', '--pos'], ['warn', '--warn'], ['info', '--info'], ['bad', '--neg']] as const) {
      expect(ruleBody(SOURCE_CSS, `.${tone}`), tone).toBe(`color: var(${token});`);
    }
    expect(SOURCE_CSS).not.toMatch(/background|-soft\)|border-color:\s*transparent/);
    // v86 still holds: muted stays dimmer than neutral.
    expect(ruleBody(SOURCE_CSS, '.muted')).toBe('color: var(--text-muted);');
  });

  it('v277 §2.5: with no tone it is the neutral status tag', () => {
    const f = TestBed.createComponent(Chip);
    f.componentRef.setInput('label', 'Swing');
    f.detectChanges();
    const chip = (f.nativeElement as HTMLElement).querySelector('.chip')!;
    expect(chip.className).toBe('chip neutral');
    expect(chip.querySelector('sb-icon')).toBeNull();
    expect(ruleBody(SOURCE_CSS, '.neutral')).toBe('color: var(--text-secondary);');
  });
```

- Replace the comment above `describe('Chip is flat (v195 Phase 2)', …)` with
  `/* v195 Phase 2: a chip is flat. v277 §2.5: it is a tag with --radius-sm corners on one hairline; a band or tone is
   * told by its text colour and its label, never by a tint or a border mixed from a valence hue. */`
- In that describe, replace `it('draws every chip on one hairline frame with the chip radius', …)` with:

```ts
  it('draws every chip on one hairline frame with the small radius (v277 §2.5)', () => {
    const chip = SOURCE_CSS.match(/\.chip \{[^}]*\}/)![0];
    expect(chip).toContain('border: 1px solid var(--border-strong);');
    expect(chip).toContain('border-radius: var(--radius-sm);');
    expect(SOURCE_CSS).not.toContain('--chip-radius');
  });
```

In `frontend/src/app/ui/toolbar.spec.ts`, in `describe('the control family is flat (v195 Phase 2)')`, replace

```ts
  it.each(FAMILY)('%s rounds every corner with the inner or chip radius', (file) => {
    const radii = [...stylesOf(file).matchAll(/border(?:-[a-z]+)*-radius:\s*([^;}]+)/g)].map(([, value]) => value.trim());
    for (const value of radii) expect(['var(--panel-inner-radius)', 'var(--chip-radius)'], `${file}: ${value}`).toContain(value);
  });
```

with

```ts
  // v277 §2.5: sb-chip is a status tag with --radius-sm corners.
  it.each(FAMILY)('%s rounds every corner with the inner, chip or small radius', (file) => {
    const radii = [...stylesOf(file).matchAll(/border(?:-[a-z]+)*-radius:\s*([^;}]+)/g)].map(([, value]) => value.trim());
    for (const value of radii) {
      expect(['var(--panel-inner-radius)', 'var(--chip-radius)', 'var(--radius-sm)'], `${file}: ${value}`).toContain(value);
    }
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chip.spec.ts`
Expected: FAIL — `.good` still holds `background: var(--pos-soft)` and `border-color: transparent`; `.chip` still reads
`--chip-radius`.

- [ ] **Step 3: Restyle the chip**

In `frontend/src/app/ui/chip.component.scss`:

- In `.chip`, `border-radius: var(--chip-radius);` becomes `border-radius: var(--radius-sm);`.
- Replace the rules `.good`, `.warn`, `.info`, the comment `/* v86 -- bad is good's mirror image, … */` and `.bad` with:

```scss
/* v277 §2.5: a state tone colours the words on the chip's one hairline,
   as the quality bands do; no tint. bad is good's mirror (v86). */
.good {
  color: var(--pos);
}
.warn {
  color: var(--warn);
}
.info {
  color: var(--info);
}
.bad {
  color: var(--neg);
}
```

Leave `.chip`'s other declarations, `.neutral`, `.muted`, `.q1`…`.q5` and any glyph rule release 1 added as they are.

In `frontend/src/app/ui/chip.ts`:

- In the `ChipTone` doc comment, replace `quality levels (a gate passed, a stale feed, a note). They tint rather than
  outline, which is what tells them apart from a quality chip in one row.` with `quality levels (a gate passed, a
  stale feed, a note). v277 §2.5: they colour their words on the hairline, as a quality band does; the word tells
  them apart.`
- In the `Chip` doc comment, replace the paragraph that begins `v195 Phase 2: flat.` (release 1 left it reading
  "One hairline frame (--border-strong) and the --chip-radius corner; the state tones tint, the quality tones colour
  the text.") with:

```ts
 * v277 §2.5: a status tag. One hairline frame (--border-strong) and the
 * --radius-sm corner; a tone colours the words and nothing else, so no chip
 * is tinted. With no tone it is the neutral tag.
```

Then `git grep -n "soft" -- frontend/src/app/ui/chip.component.scss` prints nothing.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chip.spec.ts --include src/app/ui/toolbar.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/trades/why/regime-chip.spec.ts`
Expected: PASS (`warn-readers.spec.ts` still finds `--warn` in `chip.component.scss` with the glyph in `chip.ts`).

- [ ] **Step 5: Look at it**

Run the gallery (`/app/gallery`, release-1 desk theme) at 390, 768 and 1440 and check its chip demos and the
Trades table's tier and confidence chips: every chip has the same hairline and small square-ish corners, the `good`/`bad`
chips have coloured words and no fill, and the warn chip leads with the glyph. Note anything off in the task report.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chip.component.scss frontend/src/app/ui/chip.ts frontend/src/app/ui/chip.spec.ts frontend/src/app/ui/toolbar.spec.ts
git commit -m "feat(ui): sb-chip is a status tag, tone as text on one hairline, small corners (v277 V277-38b)"
```

# Phase 15: Hints, skeletons and the focused heading

### Task V277-39: Hint on the baseline, skeleton without shimmer, heading without a ring

**Model:** sonnet — three small CSS changes in three places, one keyframe deleted with its readers and pins, and a global focus rule with its gate; each is simple, together they touch the shared motion home.

**Files:**
- Modify: `frontend/src/app/ui/hint.component.scss`, `frontend/src/app/ui/hint.spec.ts`
- Modify: `frontend/src/app/ui/async.component.scss`, `frontend/src/app/ui/async.spec.ts`
- Modify: `frontend/src/app/workspaces/system/events-tab.component.scss`
- Modify: `frontend/src/styles.scss`, `frontend/src/app/ui/primitives.spec.ts`
- Modify: `frontend/src/styles/_motion.scss` (`sb-shimmer` and the skeleton's reduced-motion rule deleted), `frontend/src/app/ui/motion-css.spec.ts`
- Modify (outside the ledger row, reported): `frontend/src/app/ui/async.ts` (doc comment only: it says the bars shimmer)
- Read only: `frontend/src/app/ui/focus-heading.ts` (`focusHeading` sets `tabindex="-1"` and focuses with `preventScroll`),
  `frontend/src/app/shell/route-focus.ts` (calls it on `.workspace h1` after each route change but the first)

**Interfaces:**
- Consumes (V277-38): `_motion.scss` and `motion-css.spec.ts` without the indicator.
- Produces: `KEYFRAMES` in `motion-css.spec.ts` without `'sb-shimmer'`; no source names `sb-shimmer`; the global rule
  `h1[tabindex='-1']:is(:focus, :focus-visible) { outline: none; }` in `styles.scss`; `sb-hint`'s host
  `vertical-align: baseline`. V277-42 edits `async.ts` after this task (its template, not this comment).

Three §2.5 sentences (correction 9). **Hint:** the host was `vertical-align: middle`, which puts the icon's centre at
half the x-height above the baseline, so a 16px icon hangs below the words it explains. On the baseline, the inline
icon's box ends where the text sits, the way an inline image does; in a flex row (`align-items: baseline`) it already
lines up the same way. **Skeleton:** the bars keep their shape, width and tint and lose the background-position sweep;
`sb-async`'s bars and the Events tab's copy both go static, so the keyframe, its reduced-motion override and its pin
go with them (§2.6 removes shimmer; the 17-name list never held it). **Heading:** `focusHeading` moves focus to the
page `h1` so a screen reader announces the new page; the global `:focus-visible` ring then draws round a heading
that is not a control. The rule keys on `tabindex="-1"`, which only `focusHeading` sets on a heading, so no control
loses its ring.

- [ ] **Step 1: Write the failing tests**

At the end of `frontend/src/app/ui/hint.spec.ts`:

```ts
/* v277 §2.5: an sb-hint icon sits on the text baseline of the words it explains. */
describe('Hint on the text baseline (v277 §2.5)', () => {
  it('aligns its host on the baseline, not the middle', () => {
    const host = SOURCE_CSS.match(/:host \{[^}]*\}/)![0];
    expect(host).toContain('vertical-align: baseline;');
    expect(host).not.toContain('middle');
  });
});
```

In `frontend/src/app/ui/async.spec.ts`, in `it('keeps each cell a table row tall and moves the paint onto a thin bar (source text)', …)`,
replace the three lines

```ts
    expect(bar).toContain('animation: sb-shimmer 1.4s linear infinite;');
    expect(bar).toContain('background-size: 200% 100%;');
    expect(bar).toContain('background-image: linear-gradient(90deg, transparent 35%, var(--text-muted) 50%, transparent 65%);');
```

with

```ts
    // v277 §2.5: the skeleton keeps its shape and loses its shimmer.
    expect(bar).toContain('background-color: var(--border-strong);');
    expect(bar).not.toMatch(/animation|background-image|background-size|gradient/);
```

At the end of `frontend/src/app/ui/primitives.spec.ts` (add `import { focusHeading } from './focus-heading';` to the imports):

```ts
/* v277 §2.5: the route heading keeps programmatic focus for screen readers
 * (focusHeading sets tabindex="-1") and draws no ring: it is not a control.
 * Every control keeps the global :focus-visible ring. */
describe('a programmatically focused heading draws no ring (v277 §2.5)', () => {
  const GLOBAL = globalCss();

  it('turns the outline off for a tabindex=-1 h1 only', () => {
    expect(GLOBAL).toMatch(/h1\[tabindex=["']?-1["']?\]:is\(:focus,\s*:focus-visible\)\s*\{\s*outline:\s*none;?\s*\}/);
    expect(GLOBAL).toMatch(/(?:^|[\n}])\s*:focus-visible\s*\{\s*outline:/);
  });

  it('focusHeading still makes the heading focusable without a tab stop', () => {
    const heading = document.createElement('h1');
    heading.textContent = 'Trades';
    document.body.appendChild(heading);
    focusHeading(heading);
    expect(heading.getAttribute('tabindex')).toBe('-1');
    expect(document.activeElement).toBe(heading);
    heading.remove();
  });
});
```

In `frontend/src/app/ui/motion-css.spec.ts`:

- `KEYFRAMES`: the comment `// v253 §3: the skeleton shimmers again (a background-position sweep), and the top load bar`
  becomes `// v253 §3: the top load bar (v277 §2.5 removed the skeleton shimmer)`, and `'sb-shimmer', 'sb-load-bar',`
  becomes `'sb-load-bar',`.
- `it('draws no chart in and stills the skeleton bars', …)` becomes `it('draws no chart in', …)` and its selector list
  loses `':root sb-async .skeleton-cell::before', ':root sb-async .skeleton-bar'`.
- In `it('sweeps the skeleton by background-position and the load bar by transform (v253 §3)', …)` rename it
  `'sweeps the load bar by transform (v253 §3); the skeleton has no sweep (v277 §2.5)'` and replace
  `expect(body['sb-shimmer']).toBe('from { background-position: 100% 0; } to { background-position: 0 0; }');` with
  `expect(body['sb-shimmer']).toBeUndefined();`.
- In `it('rests the skeleton as a static tint and the load bar as a static strip', …)` rename it
  `'rests the load bar as a static strip; the static skeleton needs no rule here'` and replace its two skeleton lines
  with `expect(MOTION).not.toContain('skeleton');`.
- After that test add:

```ts
  it('no source anywhere animates a skeleton with sb-shimmer (v277 §2.5)', () => {
    const offenders = allSources().filter(({ source }) => /sb-shimmer/.test(stripComments(source))).map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/hint.spec.ts --include src/app/ui/async.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: FAIL — the hint host is `middle`; the bars still shimmer; no heading rule; `sb-shimmer` is still declared
and read by `async.component.scss` and `events-tab.component.scss`.

- [ ] **Step 3: Implement**

`frontend/src/app/ui/hint.component.scss`, `:host`: `vertical-align: middle;` becomes `vertical-align: baseline;`, and
above `:host` add `/* v277 §2.5: the icon sits on the baseline of the words it explains. */`.

`frontend/src/app/ui/async.component.scss`: replace the comment `/* One quiet bar: a shimmer swept by background-position only, …`
(three lines) and the `.skeleton-cell::before, .skeleton-bar { … }` rule with:

```scss
/* One quiet bar in the shape the content will take; v277 §2.5: no shimmer,
   nothing moves. */
.skeleton-cell::before,
.skeleton-bar {
  content: '';
  display: block;
  height: 8px;
  border-radius: var(--radius-sm);
  background-color: var(--border-strong);
  opacity: 0.7;
}
```

`frontend/src/app/workspaces/system/events-tab.component.scss`, `.skeleton-bar`: delete the four lines
`background-image: …;`, `background-size: 200% 100%;`, `background-repeat: no-repeat;` and
`animation: sb-shimmer 1.4s linear infinite;` (it keeps `display`, `height`, `border-radius`, `background-color`, `opacity`).

`frontend/src/app/ui/async.ts`, in the doc comment above `@Component`: replace
`cols or its tile count; thin bars shimmer under a 3px top` / `bar (sb-load-bar) to mark it as loading (spec v253 §3); under OS reduced` /
`motion the bars rest as a static tint and the bar as a still strip` with
`cols or its tile count; thin static bars (v277 §2.5) sit under a 3px top` / `bar (sb-load-bar) that marks it as loading (spec v253 §3); under OS reduced` /
`motion the bar rests as a still strip`.

`frontend/src/styles.scss`, directly after the `:focus-visible { @include focus-ring; }` rule:

```scss
/* v277 §2.5: a heading focused by the router or the as-of mark's Retry
 * (focusHeading, tabindex="-1") keeps focus for screen readers but is not a
 * control, so it draws no ring. */
h1[tabindex='-1']:is(:focus, :focus-visible) {
  outline: none;
}
```

`frontend/src/styles/_motion.scss`:

- Delete the line `@keyframes sb-shimmer { … }        /* sb-async skeleton bars (v253 §3) */`.
- Replace the two-line comment above `@keyframes sb-pulse-dim` (`/* \`pulse\` was declared four times in three shapes …
  so two shapes remain. */`) with
  ``/* `pulse` was declared four times in three shapes (spec amendment 7); v277 removed the skeleton shimmer and the status-cell blink, so one shape remains. */``
- In the header's specificity note, `:root sb-async .skeleton-bar` becomes `:root sb-tape .track` and
  `.skeleton-bar[_ngcontent-…]` becomes `.track[_ngcontent-…]` (the skeleton rule it cited is gone; the weights hold).
- In the reduced-motion header list delete ` *   skeleton bars            a static tint, no sweep`.
- Inside `@media (prefers-reduced-motion: reduce)` delete the two-line rule
  `:root sb-async .skeleton-cell::before,` / `:root sb-async .skeleton-bar { animation: none; background-image: none; }`.

Then `git grep -n "sb-shimmer" -- frontend/src` prints only the `motion-css.spec.ts` lines from Step 1.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/hint.spec.ts --include src/app/ui/async.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/vertical-centre.spec.ts --include src/app/workspaces/system/events-tab.spec.ts --include src/app/shell/route-focus.spec.ts --include src/app/ui/as-of-mark.spec.ts`
Expected: PASS. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing (Step 1 wrote regexes).

- [ ] **Step 5: Look at it**

In the gallery at 1440 (fine pointer) and 390: a hint icon beside a KPI label sits on the label's baseline, the
`sb-async` skeleton demo is still, and after clicking a nav link with the keyboard (Tab, Enter) the new page's
heading shows no ring while the next Tab still lands on a control that shows one. Note anything off in the report.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/hint.component.scss frontend/src/app/ui/hint.spec.ts frontend/src/app/ui/async.component.scss \
  frontend/src/app/ui/async.spec.ts frontend/src/app/ui/async.ts frontend/src/app/workspaces/system/events-tab.component.scss \
  frontend/src/styles.scss frontend/src/app/ui/primitives.spec.ts frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): hint on the baseline, static skeletons, no ring on a focused heading (v277 V277-39)"
```

# Phase 16: Empty states say when data will appear

### Task V277-40: `sb-empty-state` takes a required `reason` sentence; the enum becomes `kind`; direct call sites

**Model:** sonnet — one input renamed and one added as required, then eleven call sites given a sentence each and two hosts bridged until their own tasks; many files, simple edits, copy that must be true.

**Files:**
- Modify: `frontend/src/app/ui/empty-state.ts`, `frontend/src/app/ui/empty-state.component.scss`, `frontend/src/app/ui/empty-state.spec.ts`
- Modify: `frontend/src/app/ui/chart-container.ts`, `frontend/src/app/ui/title-usage.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/benchmark.ts`, `override-fidelity-panel.ts`, `overview.ts`,
  `partials.ts`, `pipeline.ts`, `rth-cf.ts` (all under `frontend/src/app/workspaces/analytics/tabs/`)
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts`, `frontend/src/app/workspaces/gallery/gallery.spec.ts`
- Modify (outside the ledger row, reported; each is needed to keep this commit green):
  - `frontend/src/app/ui/async.ts` (`:148` binds `[reason]="emptyReason()"`, the enum, on `sb-empty-state`: it becomes
    `[kind]`, and a transitional `emptyWhen = input<string>('')` feeds `[reason]`) and `frontend/src/app/ui/async.spec.ts`
    (one test queries the old `.reason` label);
  - `frontend/src/app/ui/data-table/data-table.types.ts` and `data-table.ts` (`:276` renders `sb-empty-state` without a
    reason, which a required input rejects: `EmptyState` gains an optional `reason?: string` that V277-41 makes required);
  - `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts` (`:54` queries `sb-empty-state[reason="measured-zero"]`,
    which would pass vacuously once the attribute is `kind`).

**Interfaces:**
- Consumes (release 1, V277-14c): `empty-state.component.scss` with no `--warn` rule (the comment `/* v277 §1.2: "Awaiting
  data" and "Result: 0" are both muted; the words tell them apart. */` in its place) and `empty-state.spec.ts`'s case
  `'marks missing data as awaiting and leaves both reasons muted (v277)'`.
- Produces:
  - `EmptyStateComponent.reason = input.required<string>()` (the sentence, `p.empty-reason`, between title and hint;
    an empty string renders no paragraph, which only the two bridged hosts pass until V277-41/42);
  - `EmptyStateComponent.kind = input<AsyncEmptyReason | null>(null)` (the old enum, drawn as `span.empty-kind.sb-label`,
    `.awaiting` for `'no-data-yet'`; was `span.reason`);
  - `Async.emptyWhen = input<string>('')`, bound `[reason]="emptyWhen()"`, and `[kind]="emptyReason()"` in `async.ts`.
    **V277-42 turns it into `input.required<string>()`** and gives its 24 callers a sentence; it does not touch the
    `[kind]` binding again.
  - `EmptyState.reason?: string`, rendered `[reason]="state.reason ?? ''"`; **V277-41 makes it `reason: string`** and
    drops the `?? ''`.

Correction 9 and the index Handoff (item 2): an empty state says what is missing and **when it will appear**. The
component already had an optional enum input named `reason` ("Awaiting data" / "Result: 0"); the required sentence
takes the name and the enum becomes `kind`. The three entry points (direct tags here, the table's `EmptyState` in
V277-41, `sb-async` in V277-42) each get their sentence in their own task; between those commits the two hosts pass an
empty sentence, which renders nothing, so every commit builds and the gate in Step 1 checks only direct tags.

The sentences, one per site. Each says when its rows or figures arrive, in plain words; a hint that already said
when moves into `reason`, a hint that says what to do stays:

| File | Tag after |
|---|---|
| `ui/chart-container.ts` (error) | `<sb-empty-state [title]="error()!" [reason]="canRetry() ? 'It loads again when you press Retry.' : 'The chart will retry on the next update.'" />` (the `[hint]` line is deleted: its one sentence was this reason) |
| `ui/chart-container.ts` (empty) | `<sb-empty-state title="No price history for this window" reason="Bars appear here once prices for this window are fetched." />` |
| `analytics/tabs/benchmark.ts:289` | `<sb-empty-state [title]="emptyBars" kind="measured-zero" reason="Index bars arrive after the refresher's first cycle." />` |
| `analytics/tabs/override-fidelity-panel.ts:30` | `<sb-empty-state [title]="emptyCopy" kind="measured-zero" reason="A row appears here once a trade you overrode closes in this scope." />` |
| `analytics/tabs/overview.ts` (:180, :210, :273, :303) | `<sb-empty-state [title]="emptyScopeText" kind="measured-zero" [reason]="emptyScopeReason" />`, and after `protected readonly emptyScopeText = EMPTY_SCOPE_TEXT;` add `protected readonly emptyScopeReason = 'Figures appear here once a trade in this scope closes.';` |
| `analytics/tabs/partials.ts:142` | `<sb-empty-state title="No partial trades in this scope" kind="measured-zero"` / `reason="A trade appears here once it fills and reaches TP1 in this scope."` / `hint="Widen the date range or clear a filter." />` |
| `analytics/tabs/pipeline.ts:14` | `<sb-empty-state title="No badged strategies yet" kind="measured-zero" reason="Counts appear here once a posted plan carries a badge." />` |
| `analytics/tabs/pipeline.ts:17` | `<sb-empty-state title="No tiered strategies yet" kind="measured-zero" reason="Counts appear here once a posted plan carries a tier." />` |
| `analytics/tabs/rth-cf.ts:77` | `<sb-empty-state title="No counterfactual has closed yet" kind="no-data-yet" [reason]="emptyHint()" />` (its computed text already says when: "…once it closes; its pair shows here then. N waiting.") |
| `calendar/day/calendar-day.ts:170` | `<sb-empty-state [title]="emptyTitle()" reason="Trades appear here on the day they close." hint="Step to a neighbouring trading day, or widen the filters." />` |
| `gallery/gallery.ts:621` | `<sb-empty-state title="No results" reason="Results appear as soon as a row matches." />` |
| `gallery/gallery.ts:622` | `<sb-empty-state title="No results" reason="Results appear as soon as a row matches." hint="Widen the date range." />` |
| `gallery/gallery.ts:625` | `<sb-empty-state title="No trades closed in range" kind="measured-zero" reason="A trade appears here once it closes in range." />` |
| `gallery/gallery.ts:626` | `<sb-empty-state title="No quotes yet" kind="no-data-yet" reason="Quotes appear once the feed reports." hint="The feed has not reported." />` |

- [ ] **Step 1: Rewrite the component spec and the gate (the failing tests)**

Replace the whole of `frontend/src/app/ui/empty-state.spec.ts` with:

```ts
import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import type { AsyncEmptyReason } from './async';
import { EmptyStateComponent } from './empty-state';
import { allSources, stripComments } from './testing/all-sources';
import { componentCss, ruleBody } from './testing/component-css';

const SOURCE_CSS = componentCss('app/ui/empty-state.ts');
const WHEN = 'They appear here once a plan’s entry fills.';
function render(title: string, opts: { reason?: string; hint?: string; kind?: AsyncEmptyReason } = {}): HTMLElement {
  const f = TestBed.createComponent(EmptyStateComponent);
  f.componentRef.setInput('title', title);
  f.componentRef.setInput('reason', opts.reason ?? WHEN);
  if (opts.hint !== undefined) f.componentRef.setInput('hint', opts.hint);
  if (opts.kind !== undefined) f.componentRef.setInput('kind', opts.kind);
  f.detectChanges();
  return f.nativeElement as HTMLElement;
}
const text = (el: HTMLElement, selector: string) => el.querySelector(selector)?.textContent?.trim() ?? null;

describe('EmptyStateComponent (v80 D4)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  it('states title and hint', () => {
    const el = render('No trades match this filter', { hint: 'Clear the filters.' });
    expect(text(el, '.empty-title')).toBe('No trades match this filter');
    expect(text(el, '.empty-hint')).toBe('Clear the filters.');
  });
  it('omits hint when absent', () => expect(render('No trades yet').querySelector('.empty-hint')).toBeNull());
  it('names a measured zero', () => {
    const kind = render('No trades', { kind: 'measured-zero' }).querySelector('.empty-kind')!;
    expect(kind.textContent!.trim()).toBe('Result: 0');
    expect(kind.classList).toContain('sb-label');
  });
  it('names data not arrived', () => expect(text(render('No trades', { kind: 'no-data-yet' }), '.empty-kind')).toBe('Awaiting data'));
  it('shows no kind until specified', () => expect(render('No trades').querySelector('.empty-kind')).toBeNull());
  /* v195 Phase 2: the one empty style sits flat in the panel body; the panel is the frame. */
  it('sits flat in the panel body: no box, border or fill of its own', () => {
    const empty = SOURCE_CSS.match(/\.empty \{[^}]*\}/)![0];
    expect(empty).not.toMatch(/border|background/);
    expect(empty).toContain('padding: var(--space-20) var(--panel-pad)');
  });
  it('marks missing data as awaiting and leaves both kinds muted (v277)', () => {
    expect(render('No trades', { kind: 'no-data-yet' }).querySelector('.empty-kind')!.classList).toContain('awaiting');
    expect(render('No trades', { kind: 'measured-zero' }).querySelector('.empty-kind')!.classList).not.toContain('awaiting');
    expect(SOURCE_CSS).not.toMatch(/--warn/);
  });
});

/* v277 §2.5 (correction 9): an empty state says when its data will appear. */
describe('EmptyStateComponent says when data will appear (v277 §2.5)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('renders the reason sentence between the title and the hint', () => {
    const el = render('No active positions', { hint: 'Nothing is at risk right now.' });
    expect([...el.querySelectorAll('.empty > p')].map((p) => p.className)).toEqual(['empty-title', 'empty-reason', 'empty-hint']);
    expect(text(el, '.empty-reason')).toBe(WHEN);
  });

  it('renders no reason paragraph for an empty sentence (the bridged hosts, until V277-41/42)', () => {
    expect(render('No trades', { reason: '' }).querySelector('.empty-reason')).toBeNull();
  });

  it('draws the reason in secondary text at table size', () => {
    expect(ruleBody(SOURCE_CSS, '.empty-reason')).toBe('margin: 0; color: var(--text-secondary); font-size: var(--text-table);');
  });

  it('every sb-empty-state tag in a template passes a reason', () => {
    const missing = allSources().flatMap(({ name, source }) =>
      [...stripComments(source).matchAll(/<sb-empty-state\b[^>]*>/g)]
        .filter(([tag]) => !/\s\[?reason\]?=/.test(tag))
        .map(([tag]) => `${name}: ${tag.replace(/\s+/g, ' ')}`));
    expect(missing).toEqual([]);
  });

  it('no tag hands the old enum to reason: the kind of an empty state is kind=', () => {
    const offenders = allSources()
      .filter(({ source }) => /<sb-empty-state\b[^>]*\breason="(?:measured-zero|no-data-yet)"/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
});
```

In `frontend/src/app/workspaces/gallery/gallery.spec.ts`:

- In `it('scrolls the numerics table in its own box and keeps the plain and reasoned empty states in separate grids (v179 layout audit)', …)`
  rename it `'… keeps the plain and kinded empty states in separate grids (v179 layout audit)'`; in its comment
  `11px reason tag` becomes `kind tag`; `const reasoned = states.filter((tag) => tag.includes('reason='));` becomes
  `const kinded = states.filter((tag) => tag.includes('kind='));` and the next line reads
  `expect(kinded.length === 0 || kinded.length === states.length).toBe(true);`.
- `it('shows both empty-state reasons', …)` becomes `it('shows both empty-state kinds, each with its reason sentence', …)`:

```ts
  it('shows both empty-state kinds, each with its reason sentence', () => {
    expect(GALLERY).toMatch(/<sb-empty-state[^>]*kind="measured-zero"[^>]*reason="[^"]+"/);
    expect(GALLERY).toMatch(/<sb-empty-state[^>]*kind="no-data-yet"[^>]*reason="[^"]+"/);
  });
```

In `frontend/src/app/ui/title-usage.spec.ts`, the fixture line `<sb-empty-state [title]="error()!" />` becomes
`<sb-empty-state [title]="error()!" reason="The chart will retry on the next update." />` (the case still finds no site).

In `frontend/src/app/ui/async.spec.ts`, in `it('renders its empty state through sb-empty-state, reason included, and styles no second one', …)`:
rename it `'… kind included …'`; `el.querySelectorAll('.reason')` becomes `el.querySelectorAll('.empty-kind')` (the
variable `reasons` becomes `kinds` in its four uses); `expect(ASYNC_STYLES).not.toMatch(/\.empty-wrap|\.reason\b/);`
becomes `expect(ASYNC_STYLES).not.toMatch(/\.empty-wrap|\.empty-kind\b|\.reason\b/);`.

In `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts:54`, `sb-empty-state[reason="measured-zero"]`
becomes `sb-empty-state[kind="measured-zero"]`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/empty-state.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: FAIL — `EmptyStateComponent` has no `kind` input and its `reason` takes the enum; the gate lists every tag
in the table above.

- [ ] **Step 3: The component**

`frontend/src/app/ui/empty-state.ts`: append to the doc comment above `@Component`:

```ts
 *
 * v277 §2.5 (correction 9): `reason` is a required sentence saying when the
 * data will appear ("A position appears here once a plan's entry fills.").
 * `kind` (named `reason` before v277) still tells a measured zero
 * ("Result: 0") from data not yet arrived ("Awaiting data").
```

and replace the template and the class with:

```ts
  template: `
    <div class="empty">
      @if (kind(); as k) {
        <span class="empty-kind sb-label" [class.awaiting]="k === 'no-data-yet'">{{ k === 'measured-zero' ? 'Result: 0' : 'Awaiting data' }}</span>
      }
      <p class="empty-title">{{ title() }}</p>
      @if (reason(); as when) {
        <p class="empty-reason">{{ when }}</p>
      }
      @if (hint(); as hintText) {
        <p class="empty-hint">{{ hintText }}</p>
      }
    </div>
  `,
  styleUrl: './empty-state.component.scss',
})
export class EmptyStateComponent {
  readonly title = input.required<string>();
  /** v277 §2.5: when the data will appear, as one sentence. */
  readonly reason = input.required<string>();
  readonly hint = input<string | undefined>(undefined);
  /** A measured zero or data not yet arrived; null shows no label. */
  readonly kind = input<AsyncEmptyReason | null>(null);
}
```

`frontend/src/app/ui/empty-state.component.scss`: after the `.empty-title` rule add

```scss
/* v277 §2.5: when the data will appear. */
.empty-reason {
  margin: 0;
  color: var(--text-secondary);
  font-size: var(--text-table);
}
```

- [ ] **Step 4: The call sites and the two bridged hosts**

Apply the table above. Every old `reason="measured-zero"` or `reason="no-data-yet"` on these tags becomes `kind=`.

`frontend/src/app/ui/async.ts`: the empty branch becomes
`<sb-empty-state [title]="emptyTitle()" [hint]="emptyHint()" [kind]="emptyReason()" [reason]="emptyWhen()" />`, and
after `readonly emptyHint = input<string | undefined>(undefined);` add:

```ts
  /** v277 §2.5: when the data will appear, passed to sb-empty-state's `reason`. Optional only until V277-42 gives
   *  every caller a sentence and makes it required. */
  readonly emptyWhen = input<string>('');
```

`frontend/src/app/ui/data-table/data-table.types.ts`, in `EmptyState` after `hint?: string;`:

```ts
  /** v277 §2.5: when rows will appear. Optional only until V277-41 gives every caller a sentence. */
  reason?: string;
```

`frontend/src/app/ui/data-table/data-table.ts`: `<sb-empty-state [title]="state.title" [hint]="state.hint" />` becomes
`<sb-empty-state [title]="state.title" [hint]="state.hint" [reason]="state.reason ?? ''" />`.

Then `git grep -n 'reason="measured-zero"\|reason="no-data-yet"' -- frontend/src` prints only the gate's regex in
`empty-state.spec.ts`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/empty-state.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/title-usage.spec.ts --include src/app/ui/async.spec.ts --include src/app/ui/data-table/data-table.spec.ts --include src/app/ui/chart-container.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/analytics/analytics.loading.spec.ts --include src/app/workspaces/analytics/tabs/benchmark.spec.ts --include src/app/workspaces/analytics/tabs/override-fidelity-panel.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/analytics/tabs/partials.spec.ts --include src/app/workspaces/analytics/tabs/pipeline.spec.ts --include src/app/workspaces/analytics/tabs/rth-cf.spec.ts --include src/app/workspaces/calendar/day/calendar-day.spec.ts`
Expected: PASS. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/empty-state.ts frontend/src/app/ui/empty-state.component.scss frontend/src/app/ui/empty-state.spec.ts \
  frontend/src/app/ui/chart-container.ts frontend/src/app/ui/title-usage.spec.ts frontend/src/app/ui/async.ts frontend/src/app/ui/async.spec.ts \
  frontend/src/app/ui/data-table/data-table.types.ts frontend/src/app/ui/data-table/data-table.ts \
  frontend/src/app/workspaces/analytics/tabs/benchmark.ts frontend/src/app/workspaces/analytics/tabs/override-fidelity-panel.ts \
  frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/partials.ts \
  frontend/src/app/workspaces/analytics/tabs/pipeline.ts frontend/src/app/workspaces/analytics/tabs/rth-cf.ts \
  frontend/src/app/workspaces/analytics/analytics.loading.spec.ts frontend/src/app/workspaces/calendar/day/calendar-day.ts \
  frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts
git commit -m "feat(ui): empty states say when data will appear; the old reason enum is kind (v277 V277-40)"
```

### Task V277-41: Data-table empty states carry their reason

**Model:** sonnet — one interface field made required and ten workspace files given a true sentence each, with a source gate; simple edits whose copy must be right.

**Files:**
- Modify: `frontend/src/app/ui/data-table/data-table.types.ts` (`EmptyState.reason` required)
- Modify: `frontend/src/app/ui/data-table/data-table.ts` (the `?? ''` bridge from V277-40 goes)
- Modify: `frontend/src/app/ui/data-table/data-table.spec.ts`
- Modify (the `[emptyState]` callers; the ledger said 12, the code has these 10 — `trades.ts` names `[emptyState]` only in
  a comment at `:986` and binds none):
  - `frontend/src/app/workspaces/analytics/tabs/benchmark.ts` (`:320`, an inline literal in the template)
  - `frontend/src/app/workspaces/analytics/tabs/edge.ts` (`liveLossEmpty`, `driftEmpty`)
  - `frontend/src/app/workspaces/cancels/cancels-table.ts` (`empty`)
  - `frontend/src/app/workspaces/dashboard/positions-table.ts` (`EMPTY_STATES`)
  - `frontend/src/app/workspaces/research/research.ts` (`noMatch`)
  - `frontend/src/app/workspaces/risk/risk.ts` (`emptyState`, untyped today)
  - `frontend/src/app/workspaces/system/events-tab.ts` (`noErrors`)
  - `frontend/src/app/workspaces/system/users-tab.ts` (`empty`)
  - `frontend/src/app/workspaces/watchlist/ticker-detail.ts` (`emptyState`, untyped today)
  - `frontend/src/app/workspaces/watchlist/watchlist.ts` (`emptyState`, untyped today)

**Interfaces:**
- Consumes (V277-40): `EmptyStateComponent.reason = input.required<string>()` rendering `p.empty-reason`;
  `EmptyState.reason?: string` and `data-table.ts`'s `[reason]="state.reason ?? ''"`. (V277-37) the `data-table.*`
  files as part 6 left them.
- Produces: `export interface EmptyState { title: string; hint?: string; reason: string; }`; `data-table.ts` renders
  `<sb-empty-state [title]="state.title" [hint]="state.hint" [reason]="state.reason" />`. V277-46 edits `data-table.ts`
  next (row motion), not these lines.

The second of the three entry points (index Handoff item 2). Each sentence says when the table's rows will appear.
Where the old `hint` already said when (the Dashboard position tabs: "They appear here once…"), the sentence moves
to `reason` and the hint goes; a hint that says what to do stays. The three untyped literals take the `EmptyState`
type so the compiler checks the field. Strings are single-quoted TypeScript, so an apostrophe is the typographic `’`
already used in `positions-table.ts`.

| File | After |
|---|---|
| `benchmark.ts:320` | `[emptyState]="{ title: 'No sessions in this range', reason: 'A session appears here once it closes and its index bars are stored.' }"` |
| `edge.ts` `liveLossEmpty` | `{ title: 'No live loss watch rows yet', reason: 'Rows appear once the snapshot is rebuilt; one older than an hour is rebuilt on the next request.', hint: 'The analytics snapshot predates this table.' }` |
| `edge.ts` `driftEmpty` | `{ title: 'No drift rows', reason: 'A row appears once a validated registry strategy has closed live trades.', hint: 'badge_drift reports only validated registry rows.' }` |
| `cancels-table.ts` `empty` | `{ title: 'No cancelled plans match this filter', reason: 'A plan appears here once the bot cancels it.', hint: 'Clear the filter to see every cancelled plan.' }` |
| `positions-table.ts` `EMPTY_STATES` | `ACTIVE: { title: 'No active positions', reason: 'They appear here once a plan’s entry fills.' }`, `PENDING: { title: 'No pending plans', reason: 'They appear here once a plan is posted, waiting for its entry trigger.' }`, `PARTIAL: { title: 'No partial positions', reason: 'They appear here once TP1 hits and part of the position closes.' }`, `CLOSED: { title: 'No closed trades', reason: 'They appear here once a position’s target or stop closes it out.' }`, `CANCELLED: { title: 'No cancelled plans', reason: 'A plan lands here if it expires or is invalidated before filling.' }` (each old `hint` is now the `reason`) |
| `research.ts` `noMatch` | `{ title: 'No pre-registration matches these filters', reason: 'Pre-registrations appear here as they are recorded; none so far matches these filters.', hint: 'Clear a verdict, the instrument or the search.' }` |
| `risk.ts` `emptyState` | `protected readonly emptyState: EmptyState = { title: 'No open positions', reason: 'A position appears here once a plan’s entry fills.', hint: 'Nothing is at risk right now.' };` and `EmptyState` joins the `data-table.types` import |
| `events-tab.ts` `noErrors` | `{ title: 'No errors in this range.', reason: 'An error appears here when the bot logs one in this range.' }` |
| `users-tab.ts` `empty` | `{ title: 'No viewer accounts yet', reason: 'An account appears here once you create it with New viewer.', hint: 'New viewer creates a read-only sign-in for someone who should see the book but change nothing.' }` |
| `ticker-detail.ts` `emptyState` | `protected readonly emptyState: EmptyState = { title: 'No trades on this ticker', reason: 'A trade appears here once a scan posts a plan for this ticker.', hint: 'It is being scanned; nothing has qualified yet.' };` and `EmptyState` joins the `data-table.types` import |
| `watchlist.ts` `emptyState` | `protected readonly emptyState: EmptyState = { title: 'Nothing on the watchlist', reason: 'Rows appear as soon as you add a symbol.', hint: 'Add a symbol above and the scanner will start covering it.' };` and `EmptyState` joins the `data-table.types` import |

Keep each object's existing layout (one key per line where it was multi-line); only the keys change.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/data-table/data-table.spec.ts`, add `import { allSources, stripComments } from '../testing/all-sources';`
to the imports, then in `it('shows the empty state only once there is nothing and nothing is loading', …)`:

- `host.emptyState.set({ title: 'No trades match this filter', hint: 'Clear the filters' });` becomes
  `host.emptyState.set({ title: 'No trades match this filter', reason: 'Trades appear here once one matches.', hint: 'Clear the filters' });`
- after the `.empty-hint` expectation add
  `expect(el().querySelector('.empty-reason')!.textContent).toContain('Trades appear here once one matches.');`

After that test add:

```ts
  it('v277 §2.5: every workspace that gives a table an empty state says when rows will appear', () => {
    const callers = allSources().filter(({ name, source }) =>
      name.startsWith('app/workspaces/') && name.endsWith('.ts') && /\[emptyState\]=/.test(stripComments(source)));
    expect(callers.map(({ name }) => name).sort()).toEqual([
      'app/workspaces/analytics/tabs/benchmark.ts',
      'app/workspaces/analytics/tabs/edge.ts',
      'app/workspaces/cancels/cancels-table.ts',
      'app/workspaces/dashboard/positions-table.ts',
      'app/workspaces/research/research.ts',
      'app/workspaces/risk/risk.ts',
      'app/workspaces/system/events-tab.ts',
      'app/workspaces/system/users-tab.ts',
      'app/workspaces/watchlist/ticker-detail.ts',
      'app/workspaces/watchlist/watchlist.ts',
    ]);
    for (const { name, source } of callers) {
      expect(stripComments(source), name).toMatch(/\breason:\s*'[^']{12,}'/);
    }
  });

  it('v277 §2.5: renders the reason the caller gives, with no fallback', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/ui/data-table/data-table.ts'), 'utf8'))
      .toContain('<sb-empty-state [title]="state.title" [hint]="state.hint" [reason]="state.reason" />');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts`
Expected: FAIL — no caller declares a `reason:`; `data-table.ts` still has the `?? ''` bridge.

- [ ] **Step 3: Make the field required**

`frontend/src/app/ui/data-table/data-table.types.ts`, `EmptyState`: replace
`/** v277 §2.5: when rows will appear. Optional only until V277-41 gives every caller a sentence. */` /
`reason?: string;` with:

```ts
  /** v277 §2.5: when rows will appear, as one sentence. */
  reason: string;
```

`frontend/src/app/ui/data-table/data-table.ts`: `[reason]="state.reason ?? ''"` becomes `[reason]="state.reason"`.

- [ ] **Step 4: Give every caller its sentence**

Apply the table above. Then
`git grep -n "emptyState\|EmptyState = {" -- frontend/src/app/workspaces ':!*.spec.ts'` shows a `reason:` next to every
object, and the build reports no `Property 'reason' is missing`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts --include src/app/ui/empty-state.spec.ts --include src/app/workspaces/analytics/tabs/benchmark.spec.ts --include src/app/workspaces/analytics/tabs/edge.spec.ts --include src/app/workspaces/cancels/cancels-table.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/system/events-tab.spec.ts --include src/app/workspaces/system/users-tab.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: PASS. A spec that pinned an old `hint` string (none found when this plan was written) is rewritten to the
`reason`, never skipped. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Look at it**

At 390 and 1440 open the Dashboard positions table on an empty tab (Partial or Cancelled), the Risk page with no
open position (or the gallery's data-table demo with no rows) and System → Events with no errors: each shows the
title, the reason sentence under it in secondary text, then the hint when there is one. Note anything off.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/data-table/data-table.types.ts frontend/src/app/ui/data-table/data-table.ts \
  frontend/src/app/ui/data-table/data-table.spec.ts frontend/src/app/workspaces/analytics/tabs/benchmark.ts \
  frontend/src/app/workspaces/analytics/tabs/edge.ts frontend/src/app/workspaces/cancels/cancels-table.ts \
  frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/research/research.ts \
  frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/system/events-tab.ts \
  frontend/src/app/workspaces/system/users-tab.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts \
  frontend/src/app/workspaces/watchlist/watchlist.ts
git commit -m "feat(ui): data-table empty states say when rows will appear (v277 V277-41)"
```
