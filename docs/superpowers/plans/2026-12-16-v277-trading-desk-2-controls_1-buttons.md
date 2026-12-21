# v277 — Trading desk, release 2, part 1: buttons and the select-mode signal

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.1 Buttons, §2.2 Selects and dates; "Brief-time corrections, release 2" items 2 and 3 win over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

Tasks V277-18..V277-21. Release 1 (V277-1..V277-17) is merged on `main` before any of these start: the button
stylesheet has already lost `text-transform`/`letter-spacing` and the v240 reset rule (V277-11), `button.spec.ts`
carries `describe('v277: buttons in normal case', …)` (V277-11), `--btn-fill` resolves to the neutral light
`--accent-fill` under Trading desk (V277-2), `--neg-soft` is the desk red tint (V277-2),
`ui/testing/theme-tokens.ts` exports `TOKEN_THEMES = ['desk', 'navy']` and `resolveTokenIn('desk' | 'navy', name)`
(V277-5b), and `ui/testing/colour-distance.ts` exports `oklab(hex): [L, a, b]` (V277-3). Line numbers below are of
`main` before release 1; where release 1 shifts a line, find the quoted text instead.

Frontend narrow run, from the worktree root (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 1: Buttons

### Task V277-18: Buttons: neutral primary pinned in both themes, quiet danger at rest, `pressed`

**Model:** sonnet — three files in one component, CSS-text and token assertions with an established pattern.

**Files:**
- Modify: `frontend/src/app/ui/button.ts` (the `Button` class :52-60, its `host` block :44-48, the doc comment :15-40)
- Modify: `frontend/src/app/ui/button.component.scss` (the primary comment :47-58, `:host(.secondary)` :74-82, `:host(.danger-quiet)` :100-111)
- Test: `frontend/src/app/ui/button.spec.ts`

**Interfaces:**
- Consumes: `resolveTokenIn(theme: TokenTheme, name: string): string` and `TOKEN_THEMES` from `ui/testing/theme-tokens.ts` (V277-5b: `'desk' | 'navy'`); `oklab(hex: string): [number, number, number]` from `ui/testing/colour-distance.ts` (V277-3); tokens `--btn-fill`, `--neg`, `--neg-soft`, `--accent`, `--text-secondary` (V277-2/3).
- Produces: `Button.pressed = input<boolean | null>(null)`. Host binds `[attr.aria-pressed]` to `pressed()` (attribute absent when `null`, `"true"`/`"false"` otherwise) and `[class.pressed]` to `pressed() === true`. `:host(.secondary.pressed)` paints `color: var(--accent)` and `border-color: var(--accent)`, kept on hover. V277-19 and V277-20 bind `[pressed]` on `variant="secondary"` toggles.
- Produces: the overlay rule for `danger-quiet`. Every overlay surface already carries the global `.elev-overlay` class (`styles.scss:190`, `background: var(--surface-overlay)`): the confirm dialog, chart fullscreen, column picker, command palette, profile menu, more sheet, live sheet and toasts. `:host-context(.elev-overlay)` sets the button-local custom property `--danger-quiet-reach-fill: transparent`, and the reached `danger-quiet` rule paints `background: var(--danger-quiet-reach-fill, var(--neg-soft))`. On a page that gives the `--neg-soft` tint; inside an overlay, `--neg` text and border with no fill. Release 1 found that red text on its tint over `--surface-overlay` falls below 4.5:1 (V277-2/3), and this rule follows that finding. A later overlay (V277-22's `[sbPopoverPanel]`, and sheets and menus) gets the rule by carrying `.elev-overlay`.

Nothing in this task removes a variant: `chip` and `segment` stay until V277-20, after their callers move (V277-19).
The press scale (`transform: scale(0.97)`) stays until V277-49. Every bulk close or clear keeps `ConfirmDialog`
with `dangerVariant="danger-quiet"` and its 1200ms hold (`HOLD_MS`); this task changes only how the button looks
at rest, so `controls.spec.ts` and `page.spec.ts` (which assert the `danger-quiet` class) are untouched.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/button.spec.ts`:

1. Add two imports below `import { resolveToken } from './testing/resolve-token';`:

```ts
import { TOKEN_THEMES, resolveTokenIn } from './testing/theme-tokens';
import { oklab } from './testing/colour-distance';
```

2. Change the first line of the file's imports `import { Component, provideZonelessChangeDetection } from '@angular/core';`
   to `import { Component, provideZonelessChangeDetection, signal } from '@angular/core';`.

3. Directly after the `render` function (ends `return f.nativeElement.querySelector('button')!;\n}`), add a second host
   and its describe:

```ts
@Component({
  imports: [Button],
  template: `<button sb-button variant="secondary" type="button" [pressed]="pressed()">Toggle</button>`,
})
class PressedHost {
  readonly pressed = signal<boolean | null>(null);
}

/* v277 §2.1, correction 2: an independent toggle is a secondary button
 * with `pressed`; the state is announced (aria-pressed) and drawn
 * (accent text and border). A plain button carries no aria-pressed. */
describe('Button.pressed (v277 §2.1)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mount(pressed: boolean | null): HTMLButtonElement {
    const f = TestBed.createComponent(PressedHost);
    f.componentInstance.pressed.set(pressed);
    f.detectChanges();
    return f.nativeElement.querySelector('button')!;
  }

  it('renders no aria-pressed and no pressed class when pressed is null', () => {
    const el = mount(null);
    expect(el.hasAttribute('aria-pressed')).toBe(false);
    expect(el.classList.contains('pressed')).toBe(false);
  });

  it('announces aria-pressed="false" without the pressed class when false', () => {
    const el = mount(false);
    expect(el.getAttribute('aria-pressed')).toBe('false');
    expect(el.classList.contains('pressed')).toBe(false);
    expect(el.classList.contains('secondary')).toBe(true);
  });

  it('announces aria-pressed="true" and adds the pressed class beside the variant when true', () => {
    const el = mount(true);
    expect(el.getAttribute('aria-pressed')).toBe('true');
    expect([...el.classList].sort()).toEqual(['pressed', 'secondary']);
  });

  it('follows the input when it flips', () => {
    const f = TestBed.createComponent(PressedHost);
    f.detectChanges();
    const el: HTMLButtonElement = f.nativeElement.querySelector('button');
    f.componentInstance.pressed.set(true);
    f.detectChanges();
    expect(el.getAttribute('aria-pressed')).toBe('true');
    f.componentInstance.pressed.set(false);
    f.detectChanges();
    expect(el.getAttribute('aria-pressed')).toBe('false');
    expect(el.classList.contains('pressed')).toBe(false);
  });
});
```

4. In `describe('v80 D4: the button restyle', …)`, replace the test
   `it('fills primary with the flat button fill and its own ink', …)` (and its v195 comment above) with:

```ts
  /* v277 §2.1: the one primary per page reads its fill from --btn-fill,
   * which is the neutral light ink under Trading desk and the blue fill
   * under Dark blue. Pinned through the tokens, never a restated value. */
  it('fills primary with the flat button fill and its own ink', () => {
    const primary = rule(':host(.primary)');
    expect(primary).toContain('background: var(--btn-fill)');
    expect(primary).toContain('color: var(--on-accent)');
    expect(primary).not.toContain('background-color');
  });

  it('resolves the primary fill neutral light under Trading desk and blue under Dark blue', () => {
    const chroma = (hex: string) => {
      const [, a, b] = oklab(hex);
      return Math.hypot(a, b);
    };
    expect(TOKEN_THEMES).toEqual(['desk', 'navy']);
    const desk = resolveTokenIn('desk', '--btn-fill');
    const navy = resolveTokenIn('navy', '--btn-fill');
    expect(chroma(desk), `desk --btn-fill ${desk}`).toBeLessThan(0.02);
    expect(oklab(desk)[0], `desk --btn-fill ${desk}`).toBeGreaterThan(0.85);
    expect(chroma(navy), `navy --btn-fill ${navy}`).toBeGreaterThan(0.08);
    expect(oklab(navy)[2], `navy --btn-fill ${navy} leans blue`).toBeLessThan(0);
  });
```

5. Replace the test `it('outlines danger-quiet in the loss colour and fills it on hover (the old danger look)', …)` with:

```ts
  /* v277 §2.1: danger-quiet is quiet at rest -- no outline, secondary
   * text -- and takes the red text, outline and soft tint only when it is
   * reached for (hover or keyboard focus), the danger-icon pattern. */
  it('rests danger-quiet without an outline in secondary text', () => {
    const quiet = rule(':host(.danger-quiet)');
    expect(quiet).toContain('background: transparent');
    expect(quiet).toContain('border-color: transparent');
    expect(quiet).toContain('color: var(--text-secondary)');
    expect(quiet).not.toContain('var(--neg)');
  });

  it('turns danger-quiet red with an outline and the soft tint on hover and on keyboard focus', () => {
    expect(SOURCE_CSS).toMatch(
      /:host\(\.danger-quiet:not\(\[disabled\]\):hover\),\s*:host\(\.danger-quiet:not\(\[disabled\]\):focus-visible\)\s*\{/,
    );
    const reached = rule(':host(.danger-quiet:not([disabled]):focus-visible)');
    expect(reached).toContain('color: var(--neg)');
    expect(reached).toContain('border-color: var(--neg)');
    expect(reached).toContain('var(--neg-soft)');
    expect(reached).not.toContain('background: var(--neg);');
  });

  /* Release 1 (v277 §1.2): red text on its tint over --surface-overlay
   * falls below 4.5:1, so inside an overlay (.elev-overlay: confirm dialog,
   * popovers, sheets, menus) the reached danger-quiet drops the tint and
   * keeps the red text and outline. */
  it('drops the soft tint inside an overlay, keeping the red text and outline', () => {
    const reached = rule(':host(.danger-quiet:not([disabled]):focus-visible)');
    expect(reached).toContain('background: var(--danger-quiet-reach-fill, var(--neg-soft))');
    expect(rule(':host-context(.elev-overlay)')).toContain('--danger-quiet-reach-fill: transparent');
  });

  it('keeps --neg on --surface-overlay at 4.5:1 or more in both themes, so the untinted red reads', () => {
    const lum = (hex: string) => {
      const ch = (i: number) => {
        const c = parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16) / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * ch(0) + 0.7152 * ch(1) + 0.0722 * ch(2);
    };
    for (const theme of TOKEN_THEMES) {
      const neg = resolveTokenIn(theme, '--neg');
      const ground = resolveTokenIn(theme, '--surface-overlay');
      const [hi, lo] = [lum(neg), lum(ground)].sort((a, b) => b - a);
      expect((hi + 0.05) / (lo + 0.05), `${theme}: ${neg} on ${ground}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('draws a pressed secondary in accent text and border, and keeps it on hover', () => {
    const pressed = rule(':host(.secondary.pressed)');
    expect(pressed).toContain('color: var(--accent)');
    expect(pressed).toContain('border-color: var(--accent)');
    expect(rule(':host(.secondary.pressed:not([disabled]):hover)')).toContain('border-color: var(--accent)');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/button.spec.ts`
Expected: FAIL — the template build rejects `[pressed]` ("Can't bind to 'pressed' since it isn't a known property of 'button'"); once that is in, the danger-quiet rest, reached and overlay tests and the pressed CSS test fail on the missing rules. The `--neg` on `--surface-overlay` contrast test passes from the start: on release 1's values it measures about 4.78:1 under Trading desk (`#ee5d5d` on `#1f2328`) and about 4.68:1 under Dark blue (`#f07a7a` on `#073652`). If it fails, release 1's values changed: stop and report, and do not relax it. The two primary tests pass (release 1 already set the tokens) and stay as pins.

- [ ] **Step 3: Implement `pressed` in `button.ts`**

In `frontend/src/app/ui/button.ts`, the `host` block becomes:

```ts
  host: {
    '[class]': 'classes()',
    '[class.pressed]': 'pressed() === true',
    '[attr.aria-pressed]': 'pressed()',
    '[attr.aria-busy]': 'loading() || null',
    '[disabled]': 'disabled() || loading() || null',
  },
```

and the class body becomes:

```ts
export class Button {
  readonly variant = input<ButtonVariant>('secondary');
  readonly disabled = input(false);
  /** Disables the button and marks it busy, so a slow command cannot be sent
   *  twice by an impatient second click. */
  readonly loading = input(false);
  /**
   * v277 §2.1 (correction 2): an independent on/off toggle. `null` (the
   * default) is a plain button with no `aria-pressed`; `true`/`false` render
   * `aria-pressed` and, while true, the `pressed` class, which the secondary
   * variant draws in accent text and border. A one-of-N choice is
   * `sb-segmented`, not a row of pressed buttons.
   */
  readonly pressed = input<boolean | null>(null);

  protected readonly classes = computed(() => this.variant());
}
```

In the doc comment above `@Component`, replace the paragraph that starts `* Two danger variants (v195 Phase 2, correction 6)`
through `* \`ConfirmDialog\` exactly as \`danger-quiet\` does.` with:

```ts
 * Two danger variants (v195 Phase 2, correction 6), so a halt never looks
 * like housekeeping:
 * - `danger` is the solid loss-colour fill, for the killswitch ALONE -- the
 *   one safety control. button.spec.ts fails if any other workspace uses it.
 * - `danger-quiet` is every other irreversible action -- close all, clear,
 *   restart, discard, delete. Since v277 §2.1 it is quiet at rest (no
 *   outline, secondary text) and turns red, outlined and tinted only on
 *   hover or keyboard focus, as `danger-icon` already did.
 * Both pair with `ConfirmDialog` (its `dangerVariant` input) and its
 * hold-to-confirm, which is what makes those actions hard to trigger by
 * accident. `danger-icon` is a v77 addition for destructive icon-only
 * controls, and pairs with `ConfirmDialog` exactly as `danger-quiet` does.
 *
 * `primary` is the one filled button on a page (v277 §2.1): the neutral
 * light fill under Trading desk, the blue fill under Dark blue, both read
 * from `--btn-fill`.
```

- [ ] **Step 4: Restyle `danger-quiet`, add the pressed secondary, rewrite the primary comment**

In `frontend/src/app/ui/button.component.scss`:

1. Replace the comment block above `:host(.primary)` (from `/* Blue is interactive-only, which is exactly what a primary button is --`
   to the line ending `glow. */`) with:

```scss
/* The one filled button on a page (v277 §2.1). --btn-fill is the neutral
   light ink under Trading desk and the blue fill under Dark blue, with
   --on-accent on top in each theme; contrast.spec.ts checks both pairs and
   button.spec.ts pins which hue each theme resolves to. Set through the
   background shorthand so no gradient creeps back under a background-color. */
```

2. Directly after the `:host(.secondary:not([disabled]):hover) { … }` rule, add:

```scss
/* v277 §2.1 (correction 2): a pressed toggle. Accent text and border, no
   fill, so it never reads as the page's primary; the border holds on hover. */
:host(.secondary.pressed) {
  color: var(--accent);
  border-color: var(--accent);
}
:host(.secondary.pressed:not([disabled]):hover) {
  border-color: var(--accent);
}
```

3. Replace the comment and both rules from `/* Every other irreversible action: the outline danger had until v195.`
   through the closing `}` of `:host(.danger-quiet:not([disabled]):hover)` with:

```scss
/* Every other irreversible action (v277 §2.1). Quiet at rest -- no outline,
   secondary text -- so a Clear or Close all is no longer the loudest thing
   on its page; red text, outline and the soft tint arrive when it is reached
   for, by pointer or keyboard. ConfirmDialog and its hold stay the guard.
   Inside an overlay the tint is dropped (see :host-context below). */
:host(.danger-quiet) {
  background: transparent;
  border-color: transparent;
  color: var(--text-secondary);
}
:host(.danger-quiet:not([disabled]):hover),
:host(.danger-quiet:not([disabled]):focus-visible) {
  color: var(--neg);
  border-color: var(--neg);
  background: var(--danger-quiet-reach-fill, var(--neg-soft));
}
/* Red text on its tint over --surface-overlay falls below 4.5:1 in both
   themes (v277 §1.2), so on an overlay surface (.elev-overlay: confirm
   dialog, popovers, sheets, menus, toasts) the reached danger-quiet keeps
   the red text and outline and drops the fill. button.spec.ts checks --neg
   on --surface-overlay at 4.5:1. */
:host-context(.elev-overlay) {
  --danger-quiet-reach-fill: transparent;
}
```

4. In the `danger-icon` comment, `Geometry is \`icon\`'s; the colour is \`danger-quiet\`'s.` becomes
   `Geometry is \`icon\`'s; it is quiet until reached for, as \`danger-quiet\` is.`

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/button.spec.ts --include src/app/ui/controls.spec.ts --include src/app/ui/page.spec.ts --include src/app/ui/contrast.spec.ts --include src/app/ui/elevation.spec.ts`
Expected: PASS, 0 failed. `controls.spec.ts` and `page.spec.ts` assert only the `danger-quiet` class and the confirm flow, so they pass unchanged.

- [ ] **Step 6: Check for literal backspaces, then commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/button.ts frontend/src/app/ui/button.component.scss frontend/src/app/ui/button.spec.ts
git commit -m "feat(ui): quiet danger-quiet at rest, pressed toggle state, primary fill pinned per theme (v277 V277-18)"
```

### Task V277-19: Chip and segment callers: gallery toggles to `sb-segmented`, research verdicts `pressed`, attention-count `ghost`

**Model:** sonnet — template moves across three workspaces with DOM tests; each target component already exists.

**Files:**
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (the sb-async demo toggles :580-597; `asyncDemo` :1284-1286)
- Modify: `frontend/src/app/workspaces/research/research.ts` (verdict toggles :116-118)
- Modify: `frontend/src/app/workspaces/research/research.component.scss` (`.verdict.on` :21-23, now dead; see the note below)
- Modify: `frontend/src/app/ui/attention/attention-count.ts` (:13)
- Test: `frontend/src/app/workspaces/gallery/gallery.spec.ts`, `frontend/src/app/workspaces/research/research.spec.ts`, `frontend/src/app/ui/attention/attention-count.spec.ts`

**Interfaces:**
- Consumes: `Button.pressed = input<boolean | null>(null)` and the `pressed` class (V277-18); `Segmented` (`sb-segmented`: `options: SegmentOption[]`, `label: string`, `value` model, `(valueChange)`; buttons `button.segment`, `aria-pressed` in the default `group` semantics) and `SegmentOption { value; label; count? }` from `ui/segmented.ts`.
- Produces: no `variant="chip"` and no `variant="segment"` outside `workspaces/versions/versions.ts` and the gallery's `buttonVariants` list (V277-20 removes those). Gallery members `asyncDemoOptions: SegmentOption[]` and `setAsyncDemo(value: string): void`.

Correction 2 decides the targets: only the seven single-choice gallery toggles become `sb-segmented`; the Research
verdicts are independent toggles (several can be on), so they become `variant="secondary"` with `[pressed]`; the
attention count is a jump button, so it becomes `ghost`. `research.component.scss` is not in the index ledger row:
its `.verdict.on` rule reads a class this task removes, so it is deleted here rather than left dead (no other task
touches that file).

- [ ] **Step 1: Write the failing tests**

1. `frontend/src/app/workspaces/gallery/gallery.spec.ts`, in `describe('the gallery is the v80 D6 reference', …)`:
   replace `it('demos the two in-place states of sb-async (v253 §3)', …)` with

```ts
  it('demos the two in-place states of sb-async (v253 §3), switched by one sb-segmented (v277 §2.1)', () => {
    expect(GALLERY).toContain(`[refreshing]="asyncDemo() === 'refreshing'"`);
    expect(GALLERY).toContain(`[stale]="asyncDemo() === 'stale'"`);
    expect(GALLERY).toContain(`<sb-segmented label="sb-async state" [options]="asyncDemoOptions"`);
    expect(GALLERY).not.toContain('asyncDemo.set(');
    expect(GALLERY).not.toContain('variant="chip"');
  });
```

   and in the same describe, the loop of `it("shows every button variant, including v77's danger-icon", …)` becomes
   `for (const variant of ['primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'danger-icon', 'link']) {`
   (the two deprecated names leave the expectation now; V277-20 removes them from the list itself).

2. Same file, in `describe('the gallery renders', …)`, after `it('mounts without throwing', …)`, add:

```ts
  it('switches the sb-async demo with one sb-segmented and shows the chosen state (v277 §2.1)', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const group = el.querySelector<HTMLElement>('sb-segmented [aria-label="sb-async state"]')!;
    expect(group).not.toBeNull();
    const segments = [...group.querySelectorAll<HTMLButtonElement>('button.segment')];
    expect(segments.map((s) => s.textContent!.trim())).toEqual([
      'content', 'refreshing', 'stale', 'loading', 'error', 'empty: no-data-yet', 'empty: measured-zero',
    ]);
    expect(segments[0].getAttribute('aria-pressed')).toBe('true');
    expect(el.textContent).not.toContain('Request failed');
    segments[4].click();
    fixture.detectChanges();
    expect(segments[4].getAttribute('aria-pressed')).toBe('true');
    expect(segments[0].getAttribute('aria-pressed')).toBe('false');
    expect(el.textContent).toContain('Request failed');
  });
```

3. `frontend/src/app/workspaces/research/research.spec.ts`: replace `it('offers one chip per server verdict, each with its count', …)` with

```ts
  it('offers one toggle per server verdict, each with its count, as pressed secondary buttons (v277 §2.1)', () => {
    const { fixture } = create();
    const toggles = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>('button.verdict'));
    expect(toggles.map((t) => t.textContent?.replace(/\s+/g, ' ').trim()))
      .toEqual(['PASS 1', 'FAIL 1', 'SCREEN-FAIL 1']);
    for (const toggle of toggles) {
      expect(toggle.classList.contains('secondary')).toBe(true);
      expect(toggle.classList.contains('chip')).toBe(false);
      expect(toggle.getAttribute('aria-pressed')).toBe('false');
    }
  });
```

   and in `it('writes a verdict toggle to the URL, and the URL filters the rows', …)`, after the last line
   `expect(fail.getAttribute('aria-pressed')).toBe('true');` add `expect(fail.classList.contains('pressed')).toBe(true);`.

4. `frontend/src/app/ui/attention/attention-count.spec.ts`: after `expect(button.classList.contains('sb-hit')).toBe(true);` add

```ts
    // v277 §2.1: a jump link in a panel header, not a toggle -- the ghost variant, never the deleted chip.
    expect(button.classList.contains('ghost')).toBe(true);
    expect(button.classList.contains('chip')).toBe(false);
    expect(button.hasAttribute('aria-pressed')).toBe(false);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/ui/attention/attention-count.spec.ts`
Expected: FAIL — the gallery has no `sb-async state` segmented and still calls `asyncDemo.set(`; the verdict toggles carry `chip`, not `secondary`; the attention count carries `chip`, not `ghost`.

- [ ] **Step 3: Move the gallery's seven toggles to `sb-segmented`**

In `frontend/src/app/workspaces/gallery/gallery.ts`:

1. Under `<sb-section-head [heading]="'sb-async -- all four states'" [level]="2" />` and `<sb-panel>`, replace the
   whole `<sb-control-row> … </sb-control-row>` holding the seven `variant="chip"` buttons with:

```html
      <sb-segmented label="sb-async state" [options]="asyncDemoOptions" [value]="asyncDemo()"
                    (valueChange)="setAsyncDemo($event)" />
```

2. Directly above `export class Gallery {` (line ~1158), add the module-level type and options:

```ts
/** The states the sb-async demo can show (v253 §3); one sb-segmented picks one (v277 §2.1). */
type AsyncDemo = 'content' | 'refreshing' | 'stale' | 'loading' | 'error' | 'no-data-yet' | 'measured-zero';

const ASYNC_DEMOS: readonly SegmentOption[] = [
  { value: 'content', label: 'content' },
  { value: 'refreshing', label: 'refreshing' },
  { value: 'stale', label: 'stale' },
  { value: 'loading', label: 'loading' },
  { value: 'error', label: 'error' },
  { value: 'no-data-yet', label: 'empty: no-data-yet' },
  { value: 'measured-zero', label: 'empty: measured-zero' },
];
```

3. Replace the `asyncDemo` declaration

```ts
  protected readonly asyncDemo = signal<'content' | 'loading' | 'error' | 'no-data-yet' | 'measured-zero' | 'refreshing' | 'stale'>(
    'content',
  );
```

   with

```ts
  protected readonly asyncDemo = signal<AsyncDemo>('content');
  protected readonly asyncDemoOptions: SegmentOption[] = [...ASYNC_DEMOS];

  /** sb-segmented emits a string; only a listed state is taken. */
  protected setAsyncDemo(value: string): void {
    const option = ASYNC_DEMOS.find((o) => o.value === value);
    if (option) this.asyncDemo.set(option.value as AsyncDemo);
  }
```

`SegmentOption` and `Segmented` are already imported (`import { SegmentOption, Segmented } from '../../ui/segmented';`)
and `Segmented` is already in the component's `imports`.

- [ ] **Step 4: Research verdicts become pressed secondary toggles**

In `frontend/src/app/workspaces/research/research.ts`, the verdict button

```html
              <button sb-button variant="chip" type="button" class="verdict"
                      [class.on]="isOn(verdict)" [attr.aria-pressed]="isOn(verdict)"
                      (click)="toggleVerdict(verdict)">
```

becomes

```html
              <button sb-button variant="secondary" type="button" class="verdict"
                      [pressed]="isOn(verdict)"
                      (click)="toggleVerdict(verdict)">
```

`[pressed]` renders `aria-pressed` itself (V277-18), so the explicit attribute binding goes. In
`frontend/src/app/workspaces/research/research.component.scss`, delete the rule

```scss
.verdict.on {
  color: var(--accent);
}
```

(the pressed secondary draws the accent text and border).

- [ ] **Step 5: The attention count becomes a ghost button**

In `frontend/src/app/ui/attention/attention-count.ts`, `<button sb-button variant="chip" type="button" class="att-count sb-hit"`
becomes `<button sb-button variant="ghost" type="button" class="att-count sb-hit"`. `attention-count.component.scss`
keeps its `.att-count` rule (accent text, tabular figures, no wrap).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/research/research.memory.spec.ts --include src/app/ui/attention/attention-count.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts`
Expected: PASS, 0 failed. `dashboard.spec.ts:1601-1607` and `trades.spec.ts:1204-1210` query `.att-count` by class and text, which this task keeps.

- [ ] **Step 7: Check that no caller is left, then commit**

Run: `git grep -nE 'variant="(chip|segment)"' -- frontend/src/app`
Expected: exactly three lines, all in `frontend/src/app/workspaces/versions/versions.ts` (V277-20 moves them).

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts frontend/src/app/workspaces/research/research.ts frontend/src/app/workspaces/research/research.component.scss frontend/src/app/workspaces/research/research.spec.ts frontend/src/app/ui/attention/attention-count.ts frontend/src/app/ui/attention/attention-count.spec.ts
git commit -m "refactor(ui): move gallery, research and attention-count off the chip button variant (v277 V277-19)"
```

### Task V277-20: Versions chips and timeline segment; `chip` and `segment` variants deleted

**Model:** sonnet — one workspace template and stylesheet plus a type narrowing whose compile errors find every leftover.

**Files:**
- Modify: `frontend/src/app/workspaces/versions/versions.ts` ("Running now" chips :91-95, timeline segments :110-116, release-card chips :189-192)
- Modify: `frontend/src/app/workspaces/versions/versions.component.scss` (`.chip` comment and rules :59-82, `.segment` comment and rules :139-154)
- Modify: `frontend/src/app/ui/button.ts` (`ButtonVariant` :3-13, doc comment line "v80 D4 restyles … Migration moves their call sites.")
- Modify: `frontend/src/app/ui/button.component.scss` (the `chip` and `segment` blocks :157-202)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (`buttonVariants` :1185-1187, the help paragraph :338-341)
- Test: `frontend/src/app/workspaces/versions/versions.spec.ts`, `frontend/src/app/ui/button.spec.ts`, `frontend/src/app/ui/tokens.spec.ts` (:288), `frontend/src/app/workspaces/calendar/calendar.spec.ts` (:1010)

**Interfaces:**
- Consumes: `Button.pressed` and `:host(.secondary.pressed)` (V277-18); V277-19 left `variant="chip"`/`variant="segment"` only in `versions.ts`.
- Produces: `export type ButtonVariant = 'primary' | 'secondary' | 'danger' | 'danger-quiet' | 'ghost' | 'icon' | 'link' | 'danger-icon';` Versions timeline blocks are plain `<button type="button" class="timeline-block sb-hit">` with `.current` on the running version, styled by `versions.component.scss` alone.

Correction 2: the Versions "Running now" chips are independent filters, so they become `variant="secondary"` with
`[pressed]`; the release-card "moved" chips are one-shot filter buttons, so they become plain `variant="secondary"`;
the timeline `segment` is an absolutely positioned block, not a button style, so it leaves `sb-button` and becomes
the `.timeline-block` class owned by `versions.component.scss`. The `.chip` class name stays on the versions chips
for their monospaced version scale; colour and the on state move to the button variant.

- [ ] **Step 1: Write the failing tests**

1. `frontend/src/app/workspaces/versions/versions.spec.ts`: in
   `it('shows paired versions on hover, worded "paired with" not "compatible", …')`, the lookup
   `const current = host.querySelector('.segment.current') as HTMLButtonElement;` becomes
   `const current = host.querySelector('.timeline-block.current') as HTMLButtonElement;`, and its comment line
   `// its current segment (ui 1.2.0, closed by release a2).` becomes `// its current timeline block (ui 1.2.0, closed by release a2).`.
   Then, after the `it('puts "Running now" in the chip row, …')` test, add:

```ts
  it('filters with pressed secondary buttons and draws the timeline as plain blocks (v277 §2.1)', async () => {
    const fixture = seed(PAIRED);
    await fixture.whenStable();
    fixture.detectChanges();
    const host = fixture.nativeElement as HTMLElement;

    const chip = host.querySelector<HTMLButtonElement>('sb-control-row.headline button.chip')!;
    expect(chip.classList.contains('secondary')).toBe(true);
    expect(chip.getAttribute('aria-pressed')).toBe('false');
    chip.click();
    fixture.detectChanges();
    expect(chip.getAttribute('aria-pressed')).toBe('true');
    expect(chip.classList.contains('pressed')).toBe(true);

    const blocks = [...host.querySelectorAll<HTMLButtonElement>('.timeline-block')];
    expect(blocks.length).toBeGreaterThan(0);
    for (const block of blocks) {
      expect(block.tagName).toBe('BUTTON');
      expect(block.hasAttribute('sb-button')).toBe(false);
    }
    expect(host.querySelectorAll('.timeline-block.current').length).toBeGreaterThan(0);
    expect(host.querySelector('.segment')).toBeNull();

    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/versions/versions.ts'), 'utf8');
    expect(src).not.toMatch(/variant="(chip|segment)"/);
    const css = componentCss('app/workspaces/versions/versions.ts');
    expect(css).not.toMatch(/\.chip\.on\b/);
    expect(css).toMatch(/\.timeline-block:focus-visible\s*\{[^}]*outline:/);
  });
```

2. `frontend/src/app/ui/button.spec.ts`:
   - The variant loop in `describe('Button variants', …)` becomes
     `for (const variant of ['primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'link', 'danger-icon'] as ButtonVariant[]) {`.
   - In `it('keeps the element a native button so disabled and submit still work', …)`, `render('chip')` becomes `render('secondary')`.
   - Replace `it('marks segment and chip deprecated in favour of sb-segmented', …)` with:

```ts
  /* v277 §2.1, correction 2: the deprecated chip and segment variants are
   * gone. A one-of-N choice is sb-segmented; an independent toggle is a
   * secondary button with [pressed]. */
  it('has no chip or segment variant left in the stylesheet', () => {
    expect(SOURCE_CSS).not.toMatch(/:host\(\.(chip|segment)\b/);
    expect(SOURCE_CSS).not.toContain('Deprecated (v80 D4)');
  });
```

   - In `describe('button touch floor', …)`, the `it.each` list `[':host(.ghost)', ':host(.chip)', ':host(.link)']`
     becomes `[':host(.ghost)', ':host(.link)']`.
   - Append at the end of the file:

```ts
/* v277 §2.1, correction 2: no source asks for a deleted variant, and the
 * gallery shows the toggle that replaced the chip. */
describe('v277: chip and segment are deleted', () => {
  const DELETED = /variant="(chip|segment)"|\[variant\]="'(chip|segment)'"/;

  it('no template asks for a chip or segment button', () => {
    const users = allSources()
      .filter(({ name }) => name.startsWith('app/') && !name.endsWith('.spec.ts'))
      .filter(({ source }) => DELETED.test(stripComments(source)))
      .map(({ name }) => name);
    expect(users).toEqual([]);
  });

  it('the gallery lists the eight variants and demos a pressed toggle', () => {
    const gallery = allSources().find(({ name }) => name === 'app/workspaces/gallery/gallery.ts')!.source;
    expect(gallery).toMatch(
      /buttonVariants: ButtonVariant\[\] = \[\s*'primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'danger-icon', 'link',\s*\];/,
    );
    expect(gallery).toContain('[pressed]="true"');
  });
});
```

3. `frontend/src/app/ui/tokens.spec.ts`: delete the line `  'chip', // the inside of a bordered chip, not a row of controls`
   from `NOT_CONTROL_ROWS` (no workspace rule `.chip { display: flex; align-items: … }` exists, and the chip variant is gone).

4. `frontend/src/app/workspaces/calendar/calendar.spec.ts`: in
   `it('draws the metric switch with the shared segmented, whose cells keep the hit minimum …')`, delete the line
   `    expect(SOURCE).not.toContain('variant="segment"');` (the variant no longer exists; `button.spec.ts`
   'v277: chip and segment are deleted' guards every source).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/button.spec.ts --include src/app/workspaces/versions/versions.spec.ts`
Expected: FAIL — the stylesheet still has `:host(.chip` and `Deprecated (v80 D4)`; `versions.ts` still has `variant="chip"`/`variant="segment"` and no `.timeline-block`; the gallery still lists `'chip', 'segment'` and has no `[pressed]="true"`.

- [ ] **Step 3: Move the Versions chips and timeline blocks**

In `frontend/src/app/workspaces/versions/versions.ts`:

1. "Running now" chip — replace

```html
            <button sb-button variant="chip" type="button" class="chip" [class.on]="isFiltered(component, version)"
                    (click)="store.toggleFilter(component, version)"
```

   with

```html
            <button sb-button variant="secondary" type="button" class="chip" [pressed]="isFiltered(component, version)"
                    (click)="store.toggleFilter(component, version)"
```

2. Timeline block — replace

```html
                <button sb-button variant="segment" type="button" class="segment sb-hit" [class.current]="segment.current"
```

   with

```html
                <button type="button" class="timeline-block sb-hit" [class.current]="segment.current"
                        [attr.aria-label]="lane.component + ' ' + segment.version + ', filter'"
```

   (the remaining attribute lines — `[style.left.%]`, `[style.width.%]`, `[style.background]`, `(click)`,
   `(pointerenter)`, `(pointerleave)` — stay as they are). The block had no text and no `aria-label`, so the
   label is added now that the button is plain.

3. Release-card chip — `<button sb-button variant="chip" type="button" class="chip moved"` becomes
   `<button sb-button variant="secondary" type="button" class="chip moved"`.

`Button` stays in the component's `imports` (the chips and the "Show all" link still use it).

- [ ] **Step 4: Restyle the Versions classes**

In `frontend/src/app/workspaces/versions/versions.component.scss`:

1. Replace the comment `/* font-family/font-size/colour/padding override the chip variant's … the variant owns background, border and the .on state. */`
   and the rules `.chip { … }`, `.chip strong { … }`, `.chip.on { … }`, `.chip.quiet { … }` with:

```scss
/* The monospaced release-version scale on the versions' secondary buttons
   (v277 §2.1). Colour, border and the pressed state belong to the button
   variant; .chip.quiet is a plain span for an unchanged component. */
.chip {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--register-label);
  padding: var(--space-4) var(--space-6);
}
.chip strong {
  color: var(--text);
  font-weight: 600;
}
.chip.quiet {
  color: var(--text-muted);
  cursor: default;
}
```

2. Replace the comment above `.segment` (`/* The 2px surface-colour ring is the separator …`) and the rules
   `.segment { … }` and `.segment.current { … }` with:

```scss
/* One version's span on a lane (v277 §2.1: a positioned block, not a
   button variant). The 1px ground-colour ring separates two blocks that
   land on adjacent shades -- inset, so it adds no width. Every block gets
   one, current included, so the seam is consistent end to end. */
.timeline-block {
  position: absolute;
  top: 0;
  height: 100%;
  border: 0;
  padding: 0;
  border-radius: var(--radius-sm);
  box-shadow: inset 0 0 0 1px var(--bg);
  cursor: pointer;
}
.timeline-block.current {
  background: var(--accent);
}
.timeline-block:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 2px;
}
```

`.sw.seg` (the legend swatch) keeps its name: it is a legend class, not the block.

- [ ] **Step 5: Delete the variants**

1. `frontend/src/app/ui/button.ts`: the type becomes

```ts
export type ButtonVariant =
  | 'primary'
  | 'secondary'
  | 'danger'
  | 'danger-quiet'
  | 'ghost'
  | 'icon'
  | 'link'
  | 'danger-icon';
```

   and in the doc comment, `* v80 D4 restyles every variant through tokens. \`segment\` and \`chip\` are`
   `* deprecated in favour of \`sb-segmented\`; Migration moves their call sites.` becomes
   `* v80 D4 restyles every variant through tokens. v277 §2.1 deleted \`chip\` and`
   `* \`segment\`: a one-of-N choice is \`sb-segmented\`, an independent toggle is`
   `* \`secondary\` with \`[pressed]\`.`

2. `frontend/src/app/ui/button.component.scss`: delete everything from `/* Deprecated (v80 D4): a toggle is sb-segmented now.`
   through the closing `}` of `:host(.segment.current) { … }` (the comment, `:host(.chip)`, `:host(.chip:not([disabled]):hover)`,
   `:host(.chip.on)`, the second deprecation comment, `:host(.segment)`, `:host(.segment:not([disabled]):hover)` and
   `:host(.segment.current)`).

3. `frontend/src/app/workspaces/gallery/gallery.ts`:
   - `buttonVariants` becomes

```ts
  protected readonly buttonVariants: ButtonVariant[] = [
    'primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'danger-icon', 'link',
  ];
```

   - In the Buttons panel, replace the help paragraph

```html
      <p class="sb-help">
        Hover any button above to see its hover state. <code>chip</code> and
        <code>segment</code> are deprecated (v80 D4): use sb-segmented. <code>danger</code> (solid) is the killswitch's alone; every other destructive control is <code>danger-quiet</code>.
      </p>
```

   with

```html
      <sb-control-row>
        <button sb-button variant="secondary" type="button" [pressed]="false">toggle off</button>
        <button sb-button variant="secondary" type="button" [pressed]="true">toggle on</button>
      </sb-control-row>
      <p class="sb-help">
        Hover or tab to any button above to see its reached state. One <code>primary</code> per page.
        An independent toggle is <code>secondary</code> with <code>[pressed]</code>; a one-of-N choice is sb-segmented.
        <code>danger</code> (solid) is the killswitch's alone; every other destructive control is <code>danger-quiet</code>,
        red only when reached for.
      </p>
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/button.spec.ts --include src/app/workspaces/versions/versions.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: PASS, 0 failed. A TypeScript error naming `'chip'` or `'segment'` in any file means a caller was missed: move it as in V277-19 and add the file to the commit.

- [ ] **Step 7: Confirm nothing names the variants, then commit**

Run: `git grep -nE "variant=\"(chip|segment)\"|:host\(\.(chip|segment)|'chip', 'segment'" -- frontend/src`
Expected: no output.

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/workspaces/versions/versions.ts frontend/src/app/workspaces/versions/versions.component.scss frontend/src/app/workspaces/versions/versions.spec.ts
git commit -m "refactor(versions): pressed secondary filters and plain timeline blocks (v277 V277-20)"
git add frontend/src/app/ui/button.ts frontend/src/app/ui/button.component.scss frontend/src/app/ui/button.spec.ts frontend/src/app/ui/tokens.spec.ts frontend/src/app/workspaces/calendar/calendar.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "refactor(ui): delete the chip and segment button variants (v277 V277-20)"
```

# Phase 2: Select mode

### Task V277-21: Select-mode signal on `ViewportService`

**Model:** haiku — one query constant, one signal following an existing pattern in the same class, and a stub option.

**Files:**
- Modify: `frontend/src/app/ui/breakpoints.ts` (after `FINE_POINTER_QUERY` :21; `ViewportService` :42-70)
- Modify: `frontend/src/app/ui/testing/viewport-stub.ts`
- Test: `frontend/src/app/ui/breakpoints.spec.ts` (the `describe('ViewportService.finePointer (v254 §1.2, §3)', …)` block :74-135), `frontend/src/app/ui/testing/viewport-stub.spec.ts` (the stub's own spec; not in the index ledger row, added because the stub's options are tested there)

**Interfaces:**
- Consumes: nothing new.
- Produces: `export const LISTBOX_SELECT_QUERY = '(pointer: fine) and (min-width: 1024px)';` `ViewportService.listboxSelect: Signal<boolean>` — true when that query matches, following its `change` events; false where `matchMedia` is missing (jsdom, SSR). `finePointer` keeps its meaning. `viewportStub(viewport: Viewport, opts: { finePointer?: boolean; listboxSelect?: boolean } = {})` returns `listboxSelect: signal(opts.listboxSelect ?? false)`. V277-23, V277-25, V277-26 and V277-28 read the signal and set it in specs through the stub.

Correction 3: one injectable decides the select mode — a custom listbox on a fine pointer at 1024px and wider,
the native `<select>` otherwise. It is the inverse of the 44px-control condition `(pointer: coarse), (max-width: 1023px)`
for a mouse user, and it is its own query because `finePointer` alone ignores width. The width literal is
`BREAKPOINTS.md`, written into the query from the constant so the two cannot drift.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/breakpoints.spec.ts`:

1. The import becomes
   `import { BREAKPOINTS, FINE_POINTER_QUERY, LISTBOX_SELECT_QUERY, ViewportService, viewportFor } from './breakpoints';`.

2. In `describe('ViewportService.finePointer (v254 §1.2, §3)', …)`, `fakeMatchMedia` becomes

```ts
  function fakeMatchMedia(fine: boolean, listbox = false): void {
    listeners = new Map();
    window.matchMedia = ((query: string) => ({
      matches: query === FINE_POINTER_QUERY ? fine : query === LISTBOX_SELECT_QUERY ? listbox : false,
      media: query,
      addEventListener: (_type: string, listener: Listener) => listeners.set(query, listener),
      removeEventListener: () => undefined,
    })) as unknown as typeof window.matchMedia;
  }
```

   and the test `it('keeps the four width listeners and adds exactly one pointer listener', …)` becomes

```ts
  it('keeps the four width listeners, one pointer listener and one select-mode listener', () => {
    fakeMatchMedia(true);
    service();
    expect([...listeners.keys()]).toEqual([
      ...Object.values(BREAKPOINTS).map((value) => `(min-width: ${value}px)`),
      FINE_POINTER_QUERY,
      LISTBOX_SELECT_QUERY,
    ]);
  });
```

3. After that describe, add:

```ts
/* v277 §2.2, correction 3: one signal decides sb-select's mode -- the
 * listbox on a fine pointer at 1024px and wider, the native select
 * everywhere else. finePointer keeps its own meaning. */
describe('ViewportService.listboxSelect (v277 §2.2)', () => {
  type Listener = (event: { matches: boolean }) => void;
  const original = window.matchMedia;
  let listeners: Map<string, Listener>;

  function fakeMatchMedia(matches: Record<string, boolean>): void {
    listeners = new Map();
    window.matchMedia = ((query: string) => ({
      matches: matches[query] ?? false,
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

  it('asks for a fine pointer at the md floor and wider', () => {
    expect(LISTBOX_SELECT_QUERY).toBe('(pointer: fine) and (min-width: 1024px)');
    expect(LISTBOX_SELECT_QUERY).toContain(`(min-width: ${BREAKPOINTS.md}px)`);
    expect(LISTBOX_SELECT_QUERY.startsWith(FINE_POINTER_QUERY)).toBe(true);
  });

  it('is false where matchMedia is missing, as in jsdom', () => {
    (window as { matchMedia?: unknown }).matchMedia = undefined;
    expect(service().listboxSelect()).toBe(false);
  });

  it.each([
    { case: 'a mouse on a wide screen', fine: true, listbox: true, expected: true },
    { case: 'a mouse below 1024px', fine: true, listbox: false, expected: false },
    { case: 'touch on a wide screen', fine: false, listbox: false, expected: false },
  ])('reads the query at start: $case', ({ fine, listbox, expected }) => {
    fakeMatchMedia({ [FINE_POINTER_QUERY]: fine, [LISTBOX_SELECT_QUERY]: listbox });
    const viewport = service();
    expect(viewport.listboxSelect()).toBe(expected);
    expect(viewport.finePointer()).toBe(fine);
  });

  it('follows the query when the window crosses 1024px or the pointer changes', () => {
    fakeMatchMedia({ [FINE_POINTER_QUERY]: true, [LISTBOX_SELECT_QUERY]: true });
    const viewport = service();
    listeners.get(LISTBOX_SELECT_QUERY)!({ matches: false });
    expect(viewport.listboxSelect()).toBe(false);
    expect(viewport.finePointer()).toBe(true);
    listeners.get(LISTBOX_SELECT_QUERY)!({ matches: true });
    expect(viewport.listboxSelect()).toBe(true);
  });
});
```

4. In `frontend/src/app/ui/testing/viewport-stub.spec.ts`, after `it('is a coarse pointer unless told otherwise', …)`, add:

```ts
  it('is the native select unless told otherwise, independent of finePointer (v277 §2.2)', () => {
    expect(viewportStub('lg').listboxSelect!()).toBe(false);
    expect(viewportStub('lg', { finePointer: true }).listboxSelect!()).toBe(false);
    const listbox = viewportStub('lg', { finePointer: true, listboxSelect: true });
    expect(listbox.listboxSelect!()).toBe(true);
    expect(listbox.finePointer!()).toBe(true);
  });
```

   and in `it('backs phoneViewport(), which still provides a phone with a coarse pointer', …)` the assertion becomes

```ts
    expect([viewport.viewport(), viewport.isPhone(), viewport.isNarrow(), viewport.finePointer(), viewport.listboxSelect()])
      .toEqual(['xs', true, true, false, false]);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/breakpoints.spec.ts --include src/app/ui/testing/viewport-stub.spec.ts`
Expected: FAIL — `LISTBOX_SELECT_QUERY` is not exported, `listboxSelect` does not exist on the service or the stub.

- [ ] **Step 3: Add the query and the signal**

In `frontend/src/app/ui/breakpoints.ts`, directly after the `FINE_POINTER_QUERY` line, add:

```ts
/**
 * sb-select's mode (spec v277 §2.2, correction 3): the custom listbox on a
 * fine pointer at the md floor and wider, the native `<select>` everywhere
 * else -- touch, and any window narrower than 1024px. Built from the two
 * constants above so neither literal can drift.
 */
export const LISTBOX_SELECT_QUERY = `${FINE_POINTER_QUERY} and (min-width: ${BREAKPOINTS.md}px)`;
```

In `ViewportService`, after `readonly finePointer = this.fine.asReadonly();` add:

```ts

  private readonly listbox = signal(false);

  /** True where sb-select draws its listbox (`LISTBOX_SELECT_QUERY`); false where `matchMedia` is missing. */
  readonly listboxSelect = this.listbox.asReadonly();
```

and at the end of the constructor, after `pointer.addEventListener('change', (event) => this.fine.set(event.matches));`, add:

```ts
    const select = window.matchMedia(LISTBOX_SELECT_QUERY);
    this.listbox.set(select.matches);
    select.addEventListener('change', (event) => this.listbox.set(event.matches));
```

- [ ] **Step 4: Let the stub set it**

`frontend/src/app/ui/testing/viewport-stub.ts` becomes:

```ts
import { signal } from '@angular/core';

import { Viewport, ViewportService } from '../breakpoints';

/**
 * A `ViewportService` for specs (v254). jsdom never matches a media query,
 * so a spec that needs a width or a pointer provides this instead:
 * `{ provide: ViewportService, useValue: viewportStub('lg', { finePointer: true }) }`.
 * isPhone/isNarrow are derived exactly as the service derives them.
 * `listboxSelect` (v277 §2.2) is its own option, false by default, so a
 * spec that drives sb-select states its mode: `{ listboxSelect: true }` for
 * the listbox, nothing for the native select.
 */
export function viewportStub(
  viewport: Viewport,
  opts: { finePointer?: boolean; listboxSelect?: boolean } = {},
): Partial<ViewportService> {
  return {
    viewport: signal(viewport),
    isPhone: signal(viewport === 'xs'),
    isNarrow: signal(viewport === 'xs' || viewport === 'sm'),
    finePointer: signal(opts.finePointer ?? false),
    listboxSelect: signal(opts.listboxSelect ?? false),
  };
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/breakpoints.spec.ts --include src/app/ui/testing/viewport-stub.spec.ts --include src/app/ui/split-host.spec.ts --include src/app/ui/data-table/data-table.spec.ts`
Expected: PASS, 0 failed (`split-host.spec.ts` and `data-table.spec.ts` are existing `viewportStub` callers, through `phoneViewport()` too, and must be unaffected).

- [ ] **Step 6: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/breakpoints.ts frontend/src/app/ui/breakpoints.spec.ts frontend/src/app/ui/testing/viewport-stub.ts frontend/src/app/ui/testing/viewport-stub.spec.ts
git commit -m "feat(ui): ViewportService.listboxSelect decides the select mode (v277 V277-21)"
```

