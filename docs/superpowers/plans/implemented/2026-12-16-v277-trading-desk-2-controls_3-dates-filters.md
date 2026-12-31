# v277 — Trading desk, release 2, part 3: date presets and panel, narrow inline dates, toolbar More filters (n)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.2 Selects and dates, §2.3 Filters; "Brief-time corrections, release 2" items 1 and 3 win over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

Tasks V277-26, V277-26b, V277-27, V277-28, V277-28b (26b and 28b split at writing time, task cap). They build on part 1's V277-18 (`Button.pressed`) and V277-21 (`viewportStub(viewport, { finePointer?, listboxSelect? })`), part 2's V277-22 (`PopoverPanel`, `[sbPopoverPanel]`, `PopoverDismiss`; it never closes itself, its host carries `.elev-overlay` and `popover="manual"`) and part 2b's V277-25 (`trades.spec.ts` `render(footer?, providers: Provider[] = [])`, `ViewportService` and `viewportStub` imported there and in `scope-bar.spec.ts`). Line numbers are of `main` before release 2.

Two jsdom facts shape every test here: the real `ViewportService` reports width 1024 (`'md'`), and the global popover polyfill (`src/test-setup.ts`) records the open state as `data-popover-open` (`POPOVER_OPEN_ATTR`) without simulating the UA `display: none` of a closed popover, so the inputs inside a closed panel stay queryable and the callers' existing `input.from` / `input.to` tests keep passing in panel mode.

Frontend narrow run, from the worktree root (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 6: The date range

### Task V277-26: Date presets and the two-field panel

**Model:** sonnet — a pure local-date helper with calendar edge cases (Monday weeks across month and year ends, local midnight).

Split at writing time (task cap): this task is the pure preset module; **V277-26b** rebuilds `sb-date-range` on the
popover with it. The ledger row's files and contracts are the union of the two.

**Files:**
- Create: `frontend/src/app/ui/date-presets.ts`
- Create: `frontend/src/app/ui/date-presets.spec.ts`

**Interfaces:**
- Consumes: nothing.
- Produces (V277-26b and V277-27 rely on these names):
  - `export type DatePreset = 'today' | 'week' | 'month' | 'all';`
  - `export const DATE_PRESETS: readonly { value: DatePreset; label: string }[]` — Today, This week, This month, All.
  - `export function datePresetRange(preset: DatePreset, now: Date): { from: string | null; to: string | null }` — local `YYYY-MM-DD`; Today = today..today, This week = Monday..open, This month = the 1st..open, All = no bounds.
  - `export function localIsoDate(day: Date): string`; `export function matchingPreset(from: string | null, to: string | null, now: Date): DatePreset | null` (the first preset whose range equals the bounds); `export function rangeSummary(from: string | null, to: string | null): string` ("Any date", "From 2026-04-01", "Until 2026-04-28", "2026-04-01 – 2026-04-28").

Correction 3: presets use the browser's local date; This week starts on Monday, This month on the 1st, both leave
`to` open (controller, 2026-12-21); All has no bounds.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/app/ui/date-presets.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { DATE_PRESETS, datePresetRange, localIsoDate, matchingPreset, rangeSummary } from './date-presets';

/** Thursday 17 December 2026, a minute before local midnight: a UTC reading would roll the day in UTC- zones. */
const THU = new Date(2026, 11, 17, 23, 59);

describe('date presets (v277 §2.2, correction 3)', () => {
  it('lists Today, This week, This month and All, in that order', () => {
    expect(DATE_PRESETS.map((p) => [p.value, p.label])).toEqual([
      ['today', 'Today'], ['week', 'This week'], ['month', 'This month'], ['all', 'All'],
    ]);
  });

  it('makes Today run from today to today on the local calendar', () => {
    expect(datePresetRange('today', THU)).toEqual({ from: '2026-12-17', to: '2026-12-17' });
  });

  it.each([
    ['a Thursday', new Date(2026, 11, 17, 9), '2026-12-14'],
    ['the Monday itself, at midnight', new Date(2026, 11, 21, 0, 0), '2026-12-21'],
    ['a Sunday, the last day of a Monday week', new Date(2026, 11, 20, 12), '2026-12-14'],
    ['a week that began last month', new Date(2026, 8, 2, 12), '2026-08-31'],
    ['a week that began last year', new Date(2027, 0, 1, 12), '2026-12-28'],
  ])('starts This week on Monday and leaves it open (%s)', (_case, now, monday) => {
    expect(datePresetRange('week', now)).toEqual({ from: monday, to: null });
  });

  it('starts This month on the 1st and leaves it open', () => {
    expect(datePresetRange('month', new Date(2026, 1, 28, 12))).toEqual({ from: '2026-02-01', to: null });
  });

  it('gives All no bounds', () => {
    expect(datePresetRange('all', THU)).toEqual({ from: null, to: null });
  });

  it('pads single-digit months and days', () => {
    expect(localIsoDate(new Date(2027, 0, 5, 8))).toBe('2027-01-05');
  });

  it('reads the local calendar day, never the UTC one', () => {
    // CI runs in UTC, where the THU cases cannot catch a UTC reading; the source can.
    const source = readFileSync(join(process.cwd(), 'src/app/ui/date-presets.ts'), 'utf8');
    expect(source).not.toContain('toISOString');
    expect(source).not.toMatch(/getUTC/);
  });

  it('names the preset a range equals, and null for any other range', () => {
    expect(matchingPreset('2026-12-17', '2026-12-17', THU)).toBe('today');
    expect(matchingPreset('2026-12-14', null, THU)).toBe('week');
    expect(matchingPreset('2026-12-01', null, THU)).toBe('month');
    expect(matchingPreset(null, null, THU)).toBe('all');
    expect(matchingPreset('2026-12-01', '2026-12-10', THU)).toBeNull();
  });

  it('words a range for the trigger', () => {
    expect(rangeSummary(null, null)).toBe('Any date');
    expect(rangeSummary('2026-04-01', null)).toBe('From 2026-04-01');
    expect(rangeSummary(null, '2026-04-28')).toBe('Until 2026-04-28');
    expect(rangeSummary('2026-04-01', '2026-04-28')).toBe('2026-04-01 – 2026-04-28');
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/date-presets.spec.ts`
Expected: FAIL — `./date-presets` cannot be resolved.

- [ ] **Step 3: Write `date-presets.ts`**

Create `frontend/src/app/ui/date-presets.ts`:

```ts
/**
 * The date range's preset list (spec v277 §2.2, correction 3): Today; This
 * week from Monday; This month from the 1st; All with no bounds. This week and
 * This month leave `to` open (index Handoff, controller 2026-12-21), so a
 * range picked on Thursday still catches Friday's trades.
 *
 * Dates are the browser's local calendar day as `YYYY-MM-DD`, built from the
 * local getters. Date's UTC ISO form would turn 23:30 in New York into the
 * next day.
 */
export type DatePreset = 'today' | 'week' | 'month' | 'all';

export const DATE_PRESETS: readonly { value: DatePreset; label: string }[] = [
  { value: 'today', label: 'Today' },
  { value: 'week', label: 'This week' },
  { value: 'month', label: 'This month' },
  { value: 'all', label: 'All' },
];

export interface DateBounds {
  from: string | null;
  to: string | null;
}

export function localIsoDate(day: Date): string {
  const month = String(day.getMonth() + 1).padStart(2, '0');
  const date = String(day.getDate()).padStart(2, '0');
  return `${day.getFullYear()}-${month}-${date}`;
}

export function datePresetRange(preset: DatePreset, now: Date): DateBounds {
  const year = now.getFullYear();
  const month = now.getMonth();
  switch (preset) {
    case 'today':
      return { from: localIsoDate(now), to: localIsoDate(now) };
    case 'week': {
      // getDay(): Sunday 0 .. Saturday 6, so the days since Monday are (day + 6) % 7.
      const monday = new Date(year, month, now.getDate() - ((now.getDay() + 6) % 7));
      return { from: localIsoDate(monday), to: null };
    }
    case 'month':
      return { from: localIsoDate(new Date(year, month, 1)), to: null };
    case 'all':
      return { from: null, to: null };
  }
}

/** The preset these bounds equal today, or null: marks the pressed preset and names the trigger. */
export function matchingPreset(from: string | null, to: string | null, now: Date): DatePreset | null {
  const match = DATE_PRESETS.find(({ value }) => {
    const range = datePresetRange(value, now);
    return range.from === from && range.to === to;
  });
  return match?.value ?? null;
}

/** The trigger's words for a range no preset names. */
export function rangeSummary(from: string | null, to: string | null): string {
  if (from && to) return `${from} – ${to}`;
  if (from) return `From ${from}`;
  if (to) return `Until ${to}`;
  return 'Any date';
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/date-presets.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/date-presets.ts frontend/src/app/ui/date-presets.spec.ts
git commit -m "feat(ui): date presets on the local calendar -- Today, This week, This month, All (v277 V277-26)"
```

### Task V277-26b: `sb-date-range` is one trigger with a two-field panel

**Model:** sonnet — a component rebuilt on the shared popover, with focus management and a dozen DOM tests.

**Files:**
- Modify: `frontend/src/app/ui/date-range.ts` (whole file, 67 lines), `frontend/src/app/ui/date-range.component.scss` (46 lines), `frontend/src/app/ui/date-range.spec.ts` (append one describe)
- Read only: `frontend/src/app/ui/popover-panel.ts` (V277-22), `frontend/src/app/ui/button.ts` (`Button`, `pressed`, V277-18), `frontend/src/app/ui/form-controls.select.component.scss` (`.select-trigger`, V277-23b: the look the trigger copies)

**Interfaces:**
- Consumes: `DATE_PRESETS`, `DatePreset`, `datePresetRange`, `matchingPreset`, `rangeSummary` (V277-26); `PopoverPanel` (`[sbPopoverPanel]="<anchor el>"`, `[open]`, `(dismissed)`), `PopoverDismiss` (V277-22); `Button` with `[pressed]` (V277-18); `SB_FIELD` (exists); `POPOVER_OPEN_ATTR` from `frontend/src/app/testing/popover-polyfill.ts` (exists).
- Produces (V277-27 relies on these): `DateRange.presets = input(false)`; markup `button.date-trigger[aria-haspopup=dialog][aria-expanded][aria-controls][aria-label="<field label or 'Date range'>: <summary>"]` > `span.date-value`, then `div.date-panel[role=dialog][sbPopoverPanel]` > `div.date-panel-body` holding the body template `#fields`: (when `presets()`) `div.date-presets` with four `button.date-preset[sb-button][aria-pressed]`, then `span.field` > `input.from`, `span.sep`, `input.to`. The body is one `<ng-template #fields>` rendered by `NgTemplateOutlet`, so V277-27 can render it inline. Protected `open: WritableSignal<boolean>`, `close(refocus: boolean): void`.

Correction 3 and the Global Constraints: from 1024px the range is **one control** that opens a two-field panel; the
preset list is an input, off by default (the Analytics scope bar keeps its own preset select); in the panel Tab runs
presets → from → to, Escape closes, focus returns to the trigger. `{from, to}` and its `null`-for-empty rule do not
change. This task always renders the trigger; V277-27 adds the below-1024 inline form. The inputs stay in the DOM
inside the closed panel, so caller specs that type into `input.from` / `input.to` keep passing (part header).

- [ ] **Step 1: Write the failing test**

Append to `frontend/src/app/ui/date-range.spec.ts`. The file already imports `Component`,
`provideZonelessChangeDetection`, `signal`, `TestBed`, `beforeEach`, `describe`, `expect`, `it`, `DateRange`, `Field`,
`componentCss`, `ruleBody` and defines `RANGE_CSS`; add `ComponentFixture` to the `@angular/core/testing` import,
`afterEach` and `vi` to the `vitest` import, and `import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';`.

```ts
@Component({
  imports: [Field, DateRange],
  template: `
    <sb-field label="Opened" size="auto">
      <sb-date-range [from]="from()" [to]="to()" [presets]="presets()" (changed)="onChanged($event)" />
    </sb-field>
    <button type="button" class="after">After</button>
  `,
})
class PanelHost {
  readonly from = signal<string | null>(null);
  readonly to = signal<string | null>(null);
  readonly presets = signal(true);
  readonly emitted: { from: string | null; to: string | null }[] = [];
  onChanged(range: { from: string | null; to: string | null }): void {
    this.emitted.push(range);
    this.from.set(range.from);
    this.to.set(range.to);
  }
}

describe('DateRange panel (v277 §2.2, correction 3)', () => {
  let fixture: ComponentFixture<PanelHost>;
  const el = () => fixture.nativeElement as HTMLElement;
  const trigger = () => el().querySelector('button.date-trigger') as HTMLButtonElement;
  const panel = () => el().querySelector('.date-panel') as HTMLElement;
  const presetButtons = () => [...el().querySelectorAll<HTMLButtonElement>('.date-panel button.date-preset')];
  const isOpen = () => panel().hasAttribute(POPOVER_OPEN_ATTR);
  const settle = async () => {
    fixture.detectChanges();
    await fixture.whenStable();
  };
  const mount = (presets = true) => {
    fixture = TestBed.createComponent(PanelHost);
    fixture.componentInstance.presets.set(presets);
    fixture.detectChanges();
  };
  const openPanel = async () => {
    trigger().click();
    await settle();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });
  afterEach(() => vi.useRealTimers());

  it('draws one trigger naming the field and the range, wired to a closed dialog panel', () => {
    mount(false);
    const t = trigger();
    expect(t.textContent!.trim()).toBe('Any date');
    expect([t.type, t.getAttribute('aria-haspopup'), t.getAttribute('aria-expanded'), t.getAttribute('aria-label')])
      .toEqual(['button', 'dialog', 'false', 'Opened: Any date']);
    expect(t.getAttribute('aria-controls')).toBe(panel().id);
    expect([panel().getAttribute('role'), panel().getAttribute('aria-label'), panel().getAttribute('popover')])
      .toEqual(['dialog', 'Opened', 'manual']);
    expect(panel().classList).toContain('elev-overlay');
    expect(isOpen()).toBe(false);
    expect(presetButtons()).toHaveLength(0);
  });

  it('words the bounds on the trigger', () => {
    mount(false);
    fixture.componentInstance.from.set('2026-04-01');
    fixture.componentInstance.to.set('2026-04-28');
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('2026-04-01 – 2026-04-28');
    fixture.componentInstance.to.set(null);
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('From 2026-04-01');
  });

  it('opens on click and puts focus on the first preset', async () => {
    mount();
    await openPanel();
    expect(isOpen()).toBe(true);
    expect(trigger().getAttribute('aria-expanded')).toBe('true');
    expect(document.activeElement).toBe(presetButtons()[0]);
  });

  it('orders the panel: presets, then From, then To', () => {
    mount();
    const stops = [...panel().querySelectorAll<HTMLElement>('button, input')]
      .map((node) => node.getAttribute('aria-label') ?? node.textContent!.trim());
    expect(stops).toEqual(['Today', 'This week', 'This month', 'All', 'Opened from', 'Opened to']);
  });

  it('puts focus on From when the preset list is off', async () => {
    mount(false);
    await openPanel();
    expect(document.activeElement).toBe(panel().querySelector('input.from'));
  });

  it('closes on Escape and gives focus back to the trigger', async () => {
    mount();
    await openPanel();
    presetButtons()[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await settle();
    expect(isOpen()).toBe(false);
    expect(document.activeElement).toBe(trigger());
  });

  it('closes on a press outside without taking focus back', async () => {
    mount();
    await openPanel();
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await settle();
    expect(isOpen()).toBe(false);
    expect(document.activeElement).not.toBe(trigger());
  });

  it('closes when Tab leaves To for the next control on the page', async () => {
    mount();
    await openPanel();
    const after = el().querySelector('button.after') as HTMLButtonElement;
    panel().querySelector('input.to')!.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: after }));
    await settle();
    expect(isOpen()).toBe(false);
  });

  it('applies a preset in local dates, closes, refocuses the trigger and shows the preset pressed', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 11, 17, 10, 0));
    mount();
    await openPanel();
    presetButtons()[2].click();
    await settle();
    expect(fixture.componentInstance.emitted).toEqual([{ from: '2026-12-01', to: null }]);
    expect(isOpen()).toBe(false);
    expect(document.activeElement).toBe(trigger());
    expect(trigger().textContent!.trim()).toBe('This month');
    expect(presetButtons().map((b) => b.getAttribute('aria-pressed'))).toEqual(['false', 'false', 'true', 'false']);
  });

  it('keeps the preset list off by default and names itself outside a field', () => {
    const bare = TestBed.createComponent(DateRange);
    bare.detectChanges();
    const root = bare.nativeElement as HTMLElement;
    expect(root.querySelector('.date-preset')).toBeNull();
    expect(root.querySelector('button.date-trigger')!.getAttribute('aria-label')).toBe('Date range: Any date');
  });

  it('draws the trigger as the select trigger: control height, control border, control text', () => {
    const rule = ruleBody(RANGE_CSS, '.date-trigger');
    for (const declaration of ['height: var(--control-h)', 'border: 1px solid var(--control-border)',
      'border-radius: var(--panel-inner-radius)', 'font-size: var(--text-control)', 'min-width: var(--field-m)']) {
      expect(rule).toContain(declaration);
    }
    expect(RANGE_CSS).toMatch(/\.date-trigger\[aria-expanded=(?:'true'|true)\]\s*\{[^}]*border-color: var\(--accent\)/);
    // Surface, border and shadow are .elev-overlay's (sbPopoverPanel), never restated.
    expect(ruleBody(RANGE_CSS, '.date-panel-body')).not.toMatch(/background|box-shadow|border:/);
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/date-range.spec.ts`
Expected: FAIL — the new describe finds no `button.date-trigger` (the two older describes still pass).

- [ ] **Step 3: Rebuild `date-range.ts` on the popover**

Replace `frontend/src/app/ui/date-range.ts` with:

```ts
import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, inject, input, output,
  signal, viewChild,
} from '@angular/core';

import { Button } from './button';
import { DATE_PRESETS, DatePreset, datePresetRange, matchingPreset, rangeSummary } from './date-presets';
import { SB_FIELD } from './field';
import { PopoverDismiss, PopoverPanel } from './popover-panel';

let nextRangeId = 0;

/**
 * A reusable opened-at range picker (v85 D32, and R9-04's second consumer).
 *
 * Two native `<input type="date">` elements, not a calendar widget: no
 * third-party dependency, and the browser's date input is already right on
 * every platform, phones included. `from`/`to` are `YYYY-MM-DD` or `null`;
 * every change re-emits both as `changed`, an emptied input as `null`, never
 * `''` (the `navigate()`/URL convention). v277 changes neither.
 *
 * v277 §2.2: one control. A trigger words the range ("Any date", "From …",
 * "This month") and opens a two-field panel on the shared popover
 * (`sbPopoverPanel`: top layer, closes on route change, outside press and
 * Escape). `presets` adds Today, This week, This month and All above the
 * fields; off by default, since the Analytics scope bar has its own preset
 * select. Tab runs presets, From, To; Escape and a preset refocus the trigger.
 *
 * v246 §A2: in a bar it sits in `<sb-field label="Opened" size="auto">`; the
 * inputs take their names from the field's label ("Opened from").
 */
@Component({
  selector: 'sb-date-range',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, NgTemplateOutlet, PopoverPanel],
  template: `
    <button
      #trigger
      type="button"
      class="date-trigger"
      aria-haspopup="dialog"
      [attr.aria-expanded]="open()"
      [attr.aria-controls]="panelId"
      [attr.aria-label]="triggerName()"
      (click)="toggle()"
    >
      <span class="date-value">{{ summary() }}</span>
    </button>
    <div
      #panel
      class="date-panel"
      role="dialog"
      [id]="panelId"
      [attr.aria-label]="rangeName()"
      [sbPopoverPanel]="trigger"
      [open]="open()"
      (dismissed)="onDismissed($event)"
      (focusout)="onFocusOut($event)"
    >
      <div class="date-panel-body"><ng-container [ngTemplateOutlet]="fields" /></div>
    </div>

    <ng-template #fields>
      @if (presets()) {
        <div class="date-presets" role="group" aria-label="Presets">
          @for (preset of presetList; track preset.value) {
            <button
              sb-button
              type="button"
              variant="secondary"
              class="date-preset"
              [pressed]="preset.value === activePreset()"
              (click)="applyPreset(preset.value)"
            >{{ preset.label }}</button>
          }
        </div>
      }
      <span class="field">
        <input
          type="date"
          class="from"
          [attr.aria-label]="fromName()"
          [value]="from() ?? ''"
          (change)="emit($any($event.target).value || null, to())"
        />
        <span class="sep" aria-hidden="true">–</span>
        <input
          type="date"
          class="to"
          [attr.aria-label]="toName()"
          [attr.min]="from()"
          [value]="to() ?? ''"
          (change)="emit(from(), $any($event.target).value || null)"
        />
      </span>
    </ng-template>
  `,
  styleUrl: './date-range.component.scss',
})
export class DateRange {
  readonly from = input<string | null>(null);
  readonly to = input<string | null>(null);
  /** Today, This week, This month, All above the fields (v277 §2.2). Trades turns it on. */
  readonly presets = input(false);
  readonly changed = output<{ from: string | null; to: string | null }>();

  private readonly field = inject(SB_FIELD, { optional: true });
  private readonly injector = inject(Injector);
  private readonly trigger = viewChild<ElementRef<HTMLButtonElement>>('trigger');
  private readonly panel = viewChild<ElementRef<HTMLElement>>('panel');

  protected readonly presetList = DATE_PRESETS;
  protected readonly open = signal(false);
  protected readonly panelId = `sb-date-panel-${nextRangeId++}`;

  /** "Opened from" inside a labelled field; "From date" anywhere else. */
  protected readonly fromName = computed(() => this.boundName('from', 'From date'));
  protected readonly toName = computed(() => this.boundName('to', 'To date'));
  /** The field's caption, else a generic name: names the panel and leads the trigger's name. */
  protected readonly rangeName = computed(() => this.field?.label() || 'Date range');

  /** The preset the bounds equal on today's local date; read only while the list is on. */
  protected readonly activePreset = computed<DatePreset | null>(() =>
    this.presets() ? matchingPreset(this.from(), this.to(), new Date()) : null,
  );
  protected readonly summary = computed(() => {
    const preset = this.activePreset();
    const named = preset && preset !== 'all' ? DATE_PRESETS.find((p) => p.value === preset)?.label : undefined;
    return named ?? rangeSummary(this.from(), this.to());
  });
  /** The visible words stay inside the name (WCAG 2.5.3): "Opened: This month". */
  protected readonly triggerName = computed(() => `${this.rangeName()}: ${this.summary()}`);

  protected toggle(): void {
    if (this.open()) this.close(false);
    else this.openPanel();
  }

  protected applyPreset(preset: DatePreset): void {
    const range = datePresetRange(preset, new Date());
    this.emit(range.from, range.to);
    this.close(true);
  }

  /** The popover asks; the range closes, refocusing the trigger after Escape (V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.close(reason === 'escape');
  }

  /** Tab past To leaves no panel floating over the page. */
  protected onFocusOut(event: FocusEvent): void {
    const next = event.relatedTarget as Node | null;
    if (!next || this.panel()?.nativeElement.contains(next) || this.trigger()?.nativeElement.contains(next)) return;
    this.close(false);
  }

  protected close(refocus: boolean): void {
    this.open.set(false);
    if (refocus) this.trigger()?.nativeElement.focus();
  }

  protected emit(from: string | null, to: string | null): void {
    this.changed.emit({ from, to });
  }

  private openPanel(): void {
    this.open.set(true);
    // sbPopoverPanel shows the panel during this render; a hidden element cannot take focus before it.
    afterNextRender(
      () => this.panel()?.nativeElement.querySelector<HTMLElement>('button, input')?.focus(),
      { injector: this.injector },
    );
  }

  private boundName(bound: 'from' | 'to', fallback: string): string {
    const label = this.field?.label();
    return label ? `${label} ${bound}` : fallback;
  }
}
```

- [ ] **Step 4: Style the trigger and the panel body**

In `frontend/src/app/ui/date-range.component.scss`, insert after the `:host { … }` rule (line 6), leaving `.field`,
`.sep`, `input`, its states and the `@include phone` block as they are:

```scss
/* v277 §2.2: one control from 1024px, drawn as sb-select's listbox trigger
   (V277-23b), the range in words and the same caret. */
.date-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-8);
  height: var(--control-h);
  min-width: var(--field-m);
  max-width: 100%;
  padding: 0 var(--space-8);
  background: var(--bg);
  border: 1px solid var(--control-border);
  border-radius: var(--panel-inner-radius);
  color: var(--text);
  font: inherit;
  font-size: var(--text-control);
  text-align: left;
  cursor: pointer;
  @include transition(border-color);
}
.date-trigger::after {
  content: '';
  flex: none;
  border-left: 4px solid transparent;
  border-right: 4px solid transparent;
  border-top: 5px solid var(--text-muted);
}
.date-value {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.date-trigger:hover {
  border-color: var(--text-muted);
}
.date-trigger:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 1px;
}
/* Open: the trigger's one state, so its one accent. */
.date-trigger[aria-expanded='true'] {
  border-color: var(--accent);
}
/* The panel: .elev-overlay (sbPopoverPanel) gives its surface, border,
   radius and shadow; placement is the directive's. */
.date-panel-body {
  display: flex;
  flex-direction: column;
  gap: var(--space-10);
  padding: var(--space-10);
}
.date-presets {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-6);
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/date-range.spec.ts --include src/app/ui/control-border.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/analytics/scope-bar.spec.ts`
Expected: PASS, 0 failed. `control-border.spec.ts` still finds the `input` rule; release 1's `type-gates.spec.ts`
passes the new rules; both callers still reach `input.from` / `input.to` inside the closed panel.

If a focus test sees `document.body` active, the `afterNextRender` hook has not run: keep `await fixture.whenStable()`
in `settle()` — in a zoneless fixture it waits for the scheduled render that runs the hook.

- [ ] **Step 6: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/date-range.ts frontend/src/app/ui/date-range.component.scss frontend/src/app/ui/date-range.spec.ts
git commit -m "feat(ui): sb-date-range is one trigger with a two-field panel and optional presets (v277 V277-26b)"
```

### Task V277-27: Narrow date range inline; Trades turns presets on; caller specs

**Model:** sonnet — one viewport branch in a component plus caller-spec twins across Trades, Analytics, gallery and a source gate.

**Files:**
- Modify: `frontend/src/app/ui/date-range.ts`, `frontend/src/app/ui/date-range.component.scss` (one rule), `frontend/src/app/ui/date-range.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.ts` (:328, the `sb-date-range` in `slot="dates"`), `frontend/src/app/workspaces/trades/trades.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/scope-bar.spec.ts` (`describe('ScopeBar fields (v246 §A2)')`, :123)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (:773, the bare `sb-date-range` demo), `frontend/src/app/workspaces/gallery/gallery.spec.ts`
- Modify: `frontend/src/app/workspaces/workspace-consistency.spec.ts` (one describe appended)
- Read only: `frontend/src/app/workspaces/analytics/scope-bar.ts` (:38-53, its two `sb-date-range`s stay without `presets`)

**Interfaces:**
- Consumes: V277-26b's `DateRange` (`presets`, `button.date-trigger`, `.date-panel`, `button.date-preset`, `#fields` template, protected `open`); `isInline` from `frontend/src/app/ui/priority.ts` (exists); `viewportStub` (V277-21); in `trades.spec.ts` V277-25's `render(footer?, providers: Provider[] = [])`, `NATIVE_SELECT` (`viewportStub('md')`) and its `ViewportService` / `viewportStub` / `Provider` imports; in `scope-bar.spec.ts` V277-25's `viewportStub('md')` provider in the fields describe and its imports.
- Produces: below 1024px (`viewport()` under `'md'`) `sb-date-range` renders `div.date-inline` holding the same body (presets when on, then `input.from`, `input.to`) and no trigger and no panel; from 1024px the V277-26b trigger and panel. Trades' range has `[presets]="true"`; no other workspace sets `presets`.

Global Constraints: below 1024px the two native date inputs render inline — in the toolbar sheet when slotted there,
never a second sheet; Trades turns the preset list on, the Analytics scope bar does not; `{from, to}` and the URL
parameters do not change. The mode reads `ViewportService.viewport()` only — every caller's fake already has it —
and not `listboxSelect`: §2.2 sets the date range's line at 1024px wide, not at the pointer (index Handoff, part 3).

- [ ] **Step 1: Write the failing tests**

1. `frontend/src/app/ui/date-range.spec.ts` — add the imports `import { WritableSignal } from '@angular/core';` (join the
   existing `@angular/core` import), `import { Viewport, ViewportService } from './breakpoints';` and
   `import { viewportStub } from './testing/viewport-stub';`. In both older describes (`'DateRange (v85 D32)'` and
   `'DateRange as one field (v246 §A2)'`) the `beforeEach` providers become
   `[provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub('sm') }]` (they test the inline
   inputs and the phone row); in `'DateRange panel (v277 §2.2, correction 3)'` they become
   `[provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub('md') }]`. Then append:

```ts
describe('DateRange below 1024px (v277 §2.2)', () => {
  let stub: Partial<ViewportService>;

  function mount(viewport: Viewport, presets = false) {
    stub = viewportStub(viewport);
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: stub }],
    });
    const f = TestBed.createComponent(DateRange);
    f.componentRef.setInput('presets', presets);
    f.detectChanges();
    return f;
  }
  const root = (f: ReturnType<typeof mount>) => f.nativeElement as HTMLElement;

  it.each(['xs', 'sm'] as Viewport[])('renders the two date inputs inline at %s: no trigger, no panel', (viewport) => {
    const el = root(mount(viewport));
    expect(el.querySelector('.date-trigger')).toBeNull();
    expect(el.querySelector('.date-panel, [role="dialog"], [popover]')).toBeNull();
    expect(el.querySelector('.date-inline > .field > input.from')).not.toBeNull();
    expect(el.querySelector('.date-inline > .field > input.to')).not.toBeNull();
  });

  it('puts the presets inline above the fields and emits from them', () => {
    const f = mount('sm', true);
    let emitted: unknown = null;
    f.componentInstance.changed.subscribe((v: unknown) => (emitted = v));
    const presets = [...root(f).querySelectorAll<HTMLButtonElement>('.date-inline > .date-presets button.date-preset')];
    expect(presets.map((b) => b.textContent!.trim())).toEqual(['Today', 'This week', 'This month', 'All']);
    presets[3].click();
    expect(emitted).toEqual({ from: null, to: null });
  });

  it('becomes the trigger at 1024px and back, never reopening a panel left open', () => {
    const f = mount('md');
    (root(f).querySelector('button.date-trigger') as HTMLButtonElement).click();
    f.detectChanges();
    expect(root(f).querySelector('.date-trigger')!.getAttribute('aria-expanded')).toBe('true');
    (stub.viewport as WritableSignal<Viewport>).set('sm');
    f.detectChanges();
    expect(root(f).querySelector('.date-trigger')).toBeNull();
    expect(root(f).querySelector('.date-inline input.to')).not.toBeNull();
    (stub.viewport as WritableSignal<Viewport>).set('lg');
    f.detectChanges();
    expect(root(f).querySelector('.date-trigger')!.getAttribute('aria-expanded')).toBe('false');
  });
});
```

2. `frontend/src/app/workspaces/trades/trades.spec.ts` — in `describe('Trades — the opened-at range', …)`, the existing
   test's `render()` becomes `render(undefined, [NATIVE_SELECT])` (1024px: the inputs sit in the closed panel). Below
   that describe, append:

```ts
/* -- v277 §2.2 -- Trades turns the date presets on -------------------------- */

describe('Trades — date presets and the narrow range (v277 §2.2)', () => {
  /** Below 1024px: the toolbar's sheet holds the range, drawn inline. */
  const NARROW: Provider = { provide: ViewportService, useValue: viewportStub('sm') };
  afterEach(() => vi.useRealTimers());

  it('offers Today, This week, This month and All in the panel from 1024px, and navigates on one', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 11, 17, 10, 0));
    const f = render(undefined, [NATIVE_SELECT]);
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const dates = (f.nativeElement as HTMLElement).querySelector('sb-toolbar [slot=dates]') as HTMLElement;
    (dates.querySelector('button.date-trigger') as HTMLButtonElement).click();
    f.detectChanges();
    const presets = [...dates.querySelectorAll<HTMLButtonElement>('.date-panel button.date-preset')];
    expect(presets.map((b) => b.textContent!.trim())).toEqual(['Today', 'This week', 'This month', 'All']);
    presets[2].click();
    expect(navigateSpy).toHaveBeenCalledWith([], {
      queryParams: { opened_from: '2026-12-01', opened_to: null, page: null },
      queryParamsHandling: 'merge',
    });
  });

  it('draws the two inputs inline in the filter sheet below 1024px, never a second sheet', () => {
    const f = render(undefined, [NARROW]);
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('sb-toolbar .date-trigger, sb-toolbar .date-panel')).toBeNull();
    expect(el.querySelectorAll('.toolbar-sheet [slot=dates] .date-inline button.date-preset')).toHaveLength(4);
    const to = el.querySelector('.toolbar-sheet [slot=dates] .date-inline input.to') as HTMLInputElement;
    to.value = '2026-04-28';
    to.dispatchEvent(new Event('change'));
    expect(navigateSpy).toHaveBeenCalledWith([], {
      queryParams: { opened_from: null, opened_to: '2026-04-28', page: null },
      queryParamsHandling: 'merge',
    });
  });
});
```

3. `frontend/src/app/workspaces/analytics/scope-bar.spec.ts` — inside `describe('ScopeBar fields (v246 §A2)', …)`,
   after its last `it`, add:

```ts
  it('keeps the date range presets off: the Range select is this bar\'s preset list (v277 §2.2)', () => {
    for (const inputs of [{ scope: CUSTOM }, { benchmark: true }]) {
      const range = create(inputs).el.querySelector('sb-date-range') as HTMLElement;
      expect(range.querySelector('button.date-trigger'), JSON.stringify(inputs)).not.toBeNull();
      expect(range.querySelector('.date-preset'), JSON.stringify(inputs)).toBeNull();
    }
  });

  it('draws the custom dates inline below 1024px (v277 §2.2)', () => {
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub('sm') });
    const range = create({ scope: CUSTOM }).el.querySelector('sb-date-range') as HTMLElement;
    expect(range.querySelector('.date-trigger')).toBeNull();
    expect(range.querySelector('.date-inline input.from')!.getAttribute('aria-label')).toBe('From date');
  });
```

4. `frontend/src/app/workspaces/gallery/gallery.spec.ts` — add `import { ViewportService } from '../../ui/breakpoints';`
   and `import { viewportStub } from '../../ui/testing/viewport-stub';`, then append:

```ts
describe('the gallery shows the date range with its presets (v277 §2.2)', () => {
  it('draws the trigger and the four presets in its panel at 1024px', () => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]),
        { provide: ConnectionStore, useValue: { marketActive: () => true } },
        { provide: ViewportService, useValue: viewportStub('md') }],
    });
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const range = (fixture.nativeElement as HTMLElement).querySelector('sb-field sb-date-range') as HTMLElement;
    expect(range.querySelector('button.date-trigger')!.getAttribute('aria-label')).toBe('Opened: 2026-01-01 – 2026-09-12');
    expect(range.querySelectorAll('.date-panel button.date-preset')).toHaveLength(4);
  });
});
```

5. `frontend/src/app/workspaces/workspace-consistency.spec.ts` — append:

```ts
describe('only Trades turns the date presets on (v277 §2.2)', () => {
  it('leaves the Analytics scope bar on its own preset select', () => {
    const scopeBar = SOURCES.find(({ name }) => name === 'analytics/scope-bar.ts')!.source;
    expect(scopeBar).toContain('<sb-date-range');
    const withPresets = SOURCES
      .filter(({ source }) => /<sb-date-range\b[^>]*\[presets\]=/.test(source))
      .map(({ name }) => name);
    expect(withPresets).toEqual(['trades/trades.ts']);
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/date-range.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/analytics/scope-bar.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: FAIL — `.date-inline` does not exist (the two older date-range describes, the narrow describe, Trades' sheet
test, the scope bar's narrow test); Trades and the gallery have no `.date-preset`; the source gate finds no file with
`[presets]`.

- [ ] **Step 3: Render the body inline below 1024px**

In `frontend/src/app/ui/date-range.ts`:

- Imports: add `effect` to the `@angular/core` import, and
  `import { ViewportService } from './breakpoints';` and `import { isInline } from './priority';`.
- Template: wrap the trigger `<button #trigger …>` and the `<div #panel …>` (unchanged) in `@if (wide()) { … }` and
  add the inline branch, so the part above `<ng-template #fields>` reads:

```html
    @if (wide()) {
      <button
        #trigger
        type="button"
        class="date-trigger"
        aria-haspopup="dialog"
        [attr.aria-expanded]="open()"
        [attr.aria-controls]="panelId"
        [attr.aria-label]="triggerName()"
        (click)="toggle()"
      >
        <span class="date-value">{{ summary() }}</span>
      </button>
      <div
        #panel
        class="date-panel"
        role="dialog"
        [id]="panelId"
        [attr.aria-label]="rangeName()"
        [sbPopoverPanel]="trigger"
        [open]="open()"
        (dismissed)="onDismissed($event)"
        (focusout)="onFocusOut($event)"
      >
        <div class="date-panel-body"><ng-container [ngTemplateOutlet]="fields" /></div>
      </div>
    } @else {
      <!-- Below 1024px: the native inputs in place -- in the toolbar sheet when slotted
           there -- never a sheet of their own (v277 §2.2). -->
      <div class="date-inline"><ng-container [ngTemplateOutlet]="fields" /></div>
    }
```

- Class: below `private readonly field = …` add the mode and, as the class's constructor, the reset:

```ts
  private readonly viewport = inject(ViewportService);
  /** v277 §2.2: the trigger and panel from 1024px wide; the inputs inline below it. */
  protected readonly wide = computed(() => isInline('md', this.viewport.viewport()));

  constructor() {
    // Crossing below 1024px drops the panel, so it never comes back open on the way up.
    effect(() => {
      if (!this.wide()) this.open.set(false);
    });
  }
```

- Add to the class doc comment, after the v277 paragraph: `Below 1024px the same body (presets, From, To) renders inline in
  \`.date-inline\`; one template, two places.`

In `frontend/src/app/ui/date-range.component.scss`, after the `.date-presets` rule add:

```scss
/* Below 1024px: presets (when on) above the two inputs, in place. */
.date-inline {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}
```

- [ ] **Step 4: Turn the presets on for Trades and the gallery**

In `frontend/src/app/workspaces/trades/trades.ts` (:328-332) the range becomes:

```html
          <sb-date-range
            [from]="opened_from() ?? null"
            [to]="opened_to() ?? null"
            [presets]="true"
            (changed)="onDateRange($event)"
          />
```

In `frontend/src/app/workspaces/gallery/gallery.ts` (:773) the bare demo becomes:

```html
      <sb-field label="Opened" size="auto">
        <sb-date-range [from]="'2026-01-01'" [to]="'2026-09-12'" [presets]="true" />
      </sb-field>
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/date-range.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/analytics/scope-bar.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS, 0 failed. The older date-range describes keep their exact phone-row CSS (`:host`, `.field`, `input`
in the 639px block are untouched).

- [ ] **Step 6: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/date-range.ts frontend/src/app/ui/date-range.component.scss frontend/src/app/ui/date-range.spec.ts
git commit -m "feat(ui): sb-date-range draws its inputs inline below 1024px, no second sheet (v277 V277-27)"
git add frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/analytics/scope-bar.spec.ts frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts frontend/src/app/workspaces/workspace-consistency.spec.ts
git commit -m "feat(trades): the opened-at range offers Today, This week, This month, All (v277 V277-27)"
```

# Phase 7: More filters (n)

### Task V277-28: Toolbar: More filters (n), popover from 1024, prefix demotion

**Model:** sonnet — a pure split helper replaces the per-control filter, and the button's words, badge and spec readers change together.

Split at writing time (task cap): this task gives the toolbar prefix demotion and the **More filters (n)** button over
the existing sheet; **V277-28b** adds the popover from 1024px. The ledger row's files and contracts are the union.

**Files:**
- Modify: `frontend/src/app/ui/toolbar.ts` (whole file, 141 lines), `frontend/src/app/ui/toolbar.component.scss` (99 lines), `frontend/src/app/ui/toolbar.spec.ts` (278 lines)
- Modify: `frontend/src/app/ui/column-picker.spec.ts` (:190-208, `describe('ColumnPicker trigger (v179 §3.3)')`: its second test compares the picker's `.count` with the toolbar's, which this task deletes)
- Read only: `frontend/src/app/ui/priority.ts` (`isInline` :36), `frontend/scripts/v246-bar-alignment-check.mjs:73` (clicks `.toolbar-sheet-button[aria-expanded="false"]` when visible: class kept, still works)

**Interfaces:**
- Consumes: `isInline(inlineFrom, viewport)` (exists).
- Produces (V277-28b and V277-29 build on these):
  - `export function splitControls(controls: readonly ToolbarControl[], viewport: Viewport): { inline: ToolbarControl[]; hidden: ToolbarControl[] }` — inline is the longest declaration-order prefix whose floors are met.
  - `Toolbar.hiddenActive: Signal<number>` (public `readonly … = computed(…)`): active hidden controls.
  - protected `viewport: Signal<Viewport>` (effective: `viewportAt() ?? service`), `split`, `hidden: Signal<ToolbarControl[]>`, `open: WritableSignal<boolean>`, `buttonText: Signal<string>`, `buttonLabel: Signal<string>`, private `slotted(): HTMLElement[]`.
  - Markup: `div.toolbar-inline`; `button.toolbar-sheet-button` **always rendered**, `[hidden]` while nothing is hidden, text `More filters` or `More filters (n)`, `aria-label` `"<text>, <k> hidden"`, `aria-expanded`; `div.toolbar-sheet` (`.open`); `div.toolbar-source[hidden]`.
  - Deleted: the `.count` badge and its rule, `.active-dot` and its rule, the protected `inlineControls`, `demoted`, `activeCount`, `sheetLabel`.

Correction 1 and the Global Constraints: the button reads **More filters**, plus ` (n)` when n > 0, n = active hidden
controls; fit stays on declared `inlineFrom` floors with no measurement, and controls leave in reverse declaration
order. Prefix demotion (index Handoff item 4) gives that order: the first control below its floor and all after it go
behind the button. Every caller on `main` declares floors that never fall (`TRADES_CONTROLS`, `WATCHLIST_CONTROLS`,
`LOG_CONTROLS`, `SCAN_CONTROLS`, Research's `controls`, the gallery's `priorityToolbarControls`), so no caller changes
what it shows. The button is always rendered because V277-28b anchors the popover on it.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/toolbar.spec.ts`:

1. Imports: `By` from `@angular/platform-browser`; `splitControls` joins the `./toolbar` import.
2. In `describe('sb-toolbar', …)` replace `'offers no sheet button when nothing is demoted'` and
   `'names how many demoted controls it holds'` with:

```ts
  it('hides More filters while nothing is hidden', () => {
    host.viewportAt.set('xl');
    fixture.detectChanges();
    expect((el().querySelector('.toolbar-sheet-button') as HTMLButtonElement).hidden).toBe(true);
    expect(toolbarRule('.toolbar-sheet-button[hidden]')).toContain('display: none');
  });

  it('reads "More filters" while no hidden filter is active', () => {
    expect(el().querySelector('.toolbar-sheet-button')!.textContent!.trim()).toBe('More filters');
  });
```

3. Replace the whole `describe('sb-toolbar active badge', …)` with:

```ts
describe('sb-toolbar More filters (n) (v277 §2.3, correction 1)', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.viewportAt.set('sm');
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const button = () => el().querySelector('.toolbar-sheet-button')!;
  const toolbar = () => fixture.debugElement.query(By.directive(Toolbar)).componentInstance as Toolbar;

  it('names how many controls it holds, and shows no count while none is active', () => {
    expect(button().getAttribute('aria-label')).toBe('More filters, 2 hidden');
    expect(el().querySelector('.toolbar-sheet-button .count, .active-dot')).toBeNull();
    expect(toolbar().hiddenActive()).toBe(0);
  });

  it('counts the active hidden filters in its words', () => {
    host.controls.set([
      { id: 'status', label: 'Status' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true },
      { id: 'badge', label: 'Badge', inlineFrom: 'md', active: true },
    ]);
    fixture.detectChanges();
    expect(button().textContent!.trim()).toBe('More filters (2)');
    expect(button().getAttribute('aria-label')).toBe('More filters (2), 2 hidden');
    expect(toolbar().hiddenActive()).toBe(2);
  });

  it('counts only HIDDEN actives -- an inline active is already visible', () => {
    host.controls.set([
      { id: 'status', label: 'Status', active: true },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ]);
    fixture.detectChanges();
    expect(button().textContent!.trim()).toBe('More filters');
    expect(toolbar().hiddenActive()).toBe(0);
  });
});

describe('splitControls (v277 §2.3, correction 1)', () => {
  const c = (id: string, inlineFrom?: Viewport): ToolbarControl => ({ id, label: id, inlineFrom });
  const ids = (controls: ToolbarControl[]) => controls.map((control) => control.id);
  const LADDER = [c('a'), c('b', 'sm'), c('c', 'md'), c('d', 'lg')];

  it('keeps every control inline once every floor is met', () => {
    expect(ids(splitControls(LADDER, 'xl').inline)).toEqual(['a', 'b', 'c', 'd']);
    expect(splitControls(LADDER, 'xl').hidden).toEqual([]);
  });

  it.each([
    ['lg', []], ['md', ['d']], ['sm', ['c', 'd']], ['xs', ['b', 'c', 'd']],
  ] as [Viewport, string[]][])('hides the last controls first as the bar narrows (%s)', (viewport, hidden) => {
    expect(ids(splitControls(LADDER, viewport).hidden)).toEqual(hidden);
  });

  it('treats an undeclared floor as always inline', () => {
    expect(ids(splitControls([c('a'), c('b')], 'xs').inline)).toEqual(['a', 'b']);
  });

  it('hides an xs control declared after an md one: the row is a prefix (index Handoff item 4)', () => {
    const split = splitControls([c('a', 'md'), c('b', 'xs')], 'sm');
    expect(ids(split.inline)).toEqual([]);
    expect(ids(split.hidden)).toEqual(['a', 'b']);
  });

  it('splits an empty list into two empty lists', () => {
    expect(splitControls([], 'md')).toEqual({ inline: [], hidden: [] });
  });
});
```

4. In `describe('sb-toolbar one row pattern (v179 §3.3)', …)` rename the first test to
   `'styles More filters as a normal control button, not the browser-default grey block'` (body unchanged), and replace
   `'shows the demoted count as a numeric badge'` with:

```ts
  it('says its count in words: no badge, no dot (v277 §2.3)', () => {
    expect((fixture.nativeElement as HTMLElement).querySelector('.toolbar-sheet-button .count')).toBeNull();
    expect(toolbarRule('.count')).toBe('');
    expect(TOOLBAR_CSS).not.toContain('.active-dot');
  });
```

In `frontend/src/app/ui/column-picker.spec.ts`, in `describe('ColumnPicker trigger (v179 §3.3)', …)`: rename the first
test to `'matches the More filters button: one height, one look'` (body unchanged), and replace the second with:

```ts
  it('shows visible/total as an outlined count that takes no accent', () => {
    expect(picker).toContain('<span class="count num">{{ visible().length }}/{{ columns().length }}</span>');
    expect(ruleIn(pickerCss, '.count')).not.toBe('');
    expect(ruleIn(pickerCss, '.count')).not.toContain('accent');
    // Its toolbar twin is gone: More filters says its count in words (v277 §2.3).
    expect(ruleIn(toolbarCss, '.count')).toBe('');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/toolbar.spec.ts --include src/app/ui/column-picker.spec.ts`
Expected: FAIL — `splitControls` is not exported; the button reads "Filters 2" and is absent at `xl`; the toolbar still
has its `.count` rule.

- [ ] **Step 3: Rewrite the `Toolbar` class and template**

In `frontend/src/app/ui/toolbar.ts` keep the imports, the long doc comment and the `ToolbarControl` interface
(lines 1-49). Append to the doc comment, before its closing `*/`:

```text
 *
 * v277 §2.3 (correction 1): what does not fit goes behind **More filters**,
 * which says how many hidden filters are active ("More filters (2)").
```

Replace everything from `@Component({` (line 51) to the end of the file with:

```ts
/**
 * Which controls sit in the row and which go behind More filters (v277 §2.3).
 * The row is the longest declaration-order prefix whose floors are met: the
 * first control below its floor and every one after it are hidden, so the
 * last-declared leave first, by declared floor, never by measurement. A
 * caller whose floors fall (an `xs` control after an `md` one) sees the `xs`
 * one hidden too (index Handoff item 4).
 */
export function splitControls(
  controls: readonly ToolbarControl[],
  viewport: Viewport,
): { inline: ToolbarControl[]; hidden: ToolbarControl[] } {
  const cut = controls.findIndex((control) => !isInline(control.inlineFrom, viewport));
  const at = cut === -1 ? controls.length : cut;
  return { inline: controls.slice(0, at), hidden: controls.slice(at) };
}

@Component({
  selector: 'sb-toolbar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="toolbar-inline" #inlineHost></div>

    <!-- Always rendered (V277-28b anchors its popover here); hidden while nothing is hidden. -->
    <button
      type="button"
      class="toolbar-sheet-button"
      [hidden]="!hidden().length"
      [attr.aria-expanded]="open()"
      [attr.aria-label]="buttonLabel()"
      (click)="open.set(!open())"
    >{{ buttonText() }}</button>

    <div class="toolbar-sheet" [class.open]="open()" #sheetHost></div>

    <div class="toolbar-source" hidden #sourceHost><ng-content /></div>
  `,
  styleUrl: './toolbar.component.scss',
})
export class Toolbar {
  private readonly viewportService = inject(ViewportService);

  readonly controls = input<ToolbarControl[]>([]);
  /** Test override — jsdom resolves no media query. */
  readonly viewportAt = input<Viewport | null>(null);

  protected readonly open = signal(false);

  private readonly inlineHost = viewChild.required<ElementRef<HTMLElement>>('inlineHost');
  private readonly sheetHost = viewChild.required<ElementRef<HTMLElement>>('sheetHost');
  private readonly sourceHost = viewChild.required<ElementRef<HTMLElement>>('sourceHost');

  protected readonly viewport = computed<Viewport>(
    () => this.viewportAt() ?? this.viewportService.viewport(),
  );
  protected readonly split = computed(() => splitControls(this.controls(), this.viewport()));
  protected readonly hidden = computed(() => this.split().hidden);

  /** Guard 1 (v95 §5): a filter you cannot see that narrows your data is a
   *  correctness bug, so the ACTIVE hidden ones are counted on the button. */
  readonly hiddenActive = computed(() => this.hidden().filter((control) => control.active).length);
  protected readonly buttonText = computed(() => {
    const active = this.hiddenActive();
    return active ? `More filters (${active})` : 'More filters';
  });
  protected readonly buttonLabel = computed(() => `${this.buttonText()}, ${this.hidden().length} hidden`);

  constructor() {
    // Nothing hidden, nothing to show: never reopen on the next narrowing.
    effect(() => {
      if (!this.hidden().length) this.open.set(false);
    });
    effect(() => {
      const inlineIds = new Set(this.split().inline.map((control) => control.id));
      const inlineHost = this.inlineHost().nativeElement;
      const sheetHost = this.sheetHost().nativeElement;

      for (const element of this.slotted()) {
        const id = element.getAttribute('slot');
        const target = id !== null && inlineIds.has(id) ? inlineHost : sheetHost;
        // appendChild on a node already in `target` would still reorder it,
        // so the parent check keeps a control that did not move in its place.
        if (element.parentElement !== target) target.appendChild(element);
      }
    });
  }

  /** Every projected control, wherever it currently sits. */
  private slotted(): HTMLElement[] {
    return [this.sourceHost(), this.inlineHost(), this.sheetHost()]
      .flatMap((host) => [...host.nativeElement.children])
      .filter((node): node is HTMLElement => node instanceof HTMLElement && node.hasAttribute('slot'));
  }
}
```

- [ ] **Step 4: Restyle the button**

In `frontend/src/app/ui/toolbar.component.scss`:

- After the `.toolbar-sheet-button[aria-expanded='true']` rule (:53-55) add:

```scss
/* Always rendered (it anchors the popover); the display above would beat the attribute. */
.toolbar-sheet-button[hidden] {
  display: none;
}
```

- Delete the `.count` rule with its comment (:56-69) and the `.active-dot::after` rule (:96-99).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/toolbar.spec.ts --include src/app/ui/column-picker.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: PASS, 0 failed. The flat-family gate in `toolbar.spec.ts` still passes; Trades, gallery (`'demonstrates the
toolbar sheet'` finds the always-rendered `.toolbar-sheet-button`) and Watchlist show the same controls as before.

- [ ] **Step 6: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/toolbar.ts frontend/src/app/ui/toolbar.component.scss frontend/src/app/ui/toolbar.spec.ts frontend/src/app/ui/column-picker.spec.ts
git commit -m "feat(ui): toolbar More filters (n), controls leave last first (v277 V277-28)"
```

### Task V277-28b: Toolbar: More filters opens a popover from 1024px

**Model:** sonnet — a third reparenting host on the shared popover, its dismissals and focus return, pinned by DOM tests.

**Files:**
- Modify: `frontend/src/app/ui/toolbar.ts`, `frontend/src/app/ui/toolbar.component.scss`, `frontend/src/app/ui/toolbar.spec.ts`
- Read only: `frontend/src/app/ui/popover-panel.ts` (V277-22)

**Interfaces:**
- Consumes: V277-28's `Toolbar` (`viewport`, `split`, `hidden`, `open`, the always-rendered `button.toolbar-sheet-button`, `slotted()`); `PopoverPanel`, `PopoverDismiss` (V277-22); `POPOVER_OPEN_ATTR` (exists).
- Produces (V277-29 builds on these): protected `wide: Signal<boolean>` (effective viewport ≥ `md`); `div.toolbar-popover[role=group][aria-label="More filters"][sbPopoverPanel][id]` right after the button, holding `div.toolbar-popover-body` where hidden controls live from md; `div.toolbar-sheet[id]` holds them below md, `.open` only below md; the button's `aria-controls` names whichever holds them; `onDismissed(reason: PopoverDismiss)` closes and, on `'escape'`, refocuses the button.

Correction 1: from 1024px More filters opens a popover, below it the existing sheet. Popovers stay inside the
viewport, above drawers and split views, and close on route change (V277-22 does placement and the dismissal signals;
the toolbar closes, per the part-2 Handoff). The same elements move between row, popover and sheet. Its body must
always exist: a reparented control inside a destroyed `@if` block would be destroyed with it. The gallery's
`priorityToolbarControls` (`always` xs, `demoted` lg) is the one caller whose control reaches the popover at 1024.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/toolbar.spec.ts` add `import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';` and append:

```ts
@Component({
  imports: [Toolbar],
  template: `
    <sb-toolbar [controls]="controls()" [viewportAt]="viewportAt()">
      <button slot="status">Status</button>
      <button slot="ticker">Ticker</button>
    </sb-toolbar>
    <button type="button" class="outside">Outside</button>
  `,
})
class WideHost {
  readonly viewportAt = signal<Viewport | null>('md');
  readonly controls = signal<ToolbarControl[]>([
    { id: 'status', label: 'Status' },
    { id: 'ticker', label: 'Ticker', inlineFrom: 'lg', active: true },
  ]);
}

describe('sb-toolbar More filters popover from 1024px (v277 §2.3)', () => {
  let fixture: ComponentFixture<WideHost>;
  const el = () => fixture.nativeElement as HTMLElement;
  const button = () => el().querySelector('.toolbar-sheet-button') as HTMLButtonElement;
  const popover = () => el().querySelector('.toolbar-popover') as HTMLElement;
  const isOpen = () => popover().hasAttribute(POPOVER_OPEN_ATTR);
  const fire = (target: EventTarget, event: Event) => {
    target.dispatchEvent(event);
    fixture.detectChanges();
  };
  const click = () => fire(button(), new MouseEvent('click', { bubbles: true }));

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(WideHost);
    fixture.detectChanges();
  });

  it('holds a hidden control in a closed popover, never in the sheet', () => {
    expect(el().querySelector('.toolbar-popover-body > [slot="ticker"]')).not.toBeNull();
    expect(el().querySelector('.toolbar-sheet [slot="ticker"]')).toBeNull();
    expect([popover().getAttribute('role'), popover().getAttribute('aria-label'), popover().getAttribute('popover')])
      .toEqual(['group', 'More filters', 'manual']);
    expect(popover().classList).toContain('elev-overlay');
    expect(isOpen()).toBe(false);
    expect(button().getAttribute('aria-controls')).toBe(popover().id);
    expect(button().textContent!.trim()).toBe('More filters (1)');
  });

  it('opens the popover on click, and not the sheet', () => {
    click();
    expect(button().getAttribute('aria-expanded')).toBe('true');
    expect(isOpen()).toBe(true);
    expect(el().querySelector('.toolbar-sheet.open')).toBeNull();
  });

  it('closes on Escape inside it and hands focus back to More filters', () => {
    click();
    fire(el().querySelector('[slot="ticker"]')!, new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect(isOpen()).toBe(false);
    expect(button().getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(button());
  });

  it('closes on a press outside it and its button, and toggles shut from the button', () => {
    click();
    fire(el().querySelector('.outside')!, new Event('pointerdown', { bubbles: true }));
    expect(isOpen()).toBe(false);
    click();
    fire(button(), new Event('pointerdown', { bubbles: true }));
    expect(isOpen()).toBe(true);
    click();
    expect(isOpen()).toBe(false);
  });

  it('moves the same element into the sheet below 1024px, and the button follows', () => {
    const ticker = el().querySelector('[slot="ticker"]');
    fixture.componentInstance.viewportAt.set('sm');
    fixture.detectChanges();
    expect(el().querySelector('.toolbar-sheet > [slot="ticker"]')).toBe(ticker);
    expect(button().getAttribute('aria-controls')).toBe(el().querySelector('.toolbar-sheet')!.id);
    click();
    expect(el().querySelector('.toolbar-sheet.open')).not.toBeNull();
    expect(isOpen()).toBe(false);
  });

  it('brings it inline once its floor is met, and hides the button', () => {
    const ticker = el().querySelector('[slot="ticker"]');
    fixture.componentInstance.viewportAt.set('lg');
    fixture.detectChanges();
    expect(el().querySelector('.toolbar-inline > [slot="ticker"]')).toBe(ticker);
    expect(button().hidden).toBe(true);
  });

  it('lays the popover out without restating the overlay surface', () => {
    const body = toolbarRule('.toolbar-popover-body');
    expect(body).toContain('flex-wrap: wrap');
    expect(body).toContain('padding: var(--space-12)');
    expect(body).not.toMatch(/background|box-shadow|border:/);
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/toolbar.spec.ts`
Expected: FAIL — no `.toolbar-popover`; at `md` the `lg` control sits in the sheet.

- [ ] **Step 3: Add the popover to `toolbar.ts`**

1. Imports: add `import { PopoverDismiss, PopoverPanel } from './popover-panel';` and, above the doc comment of
   `splitControls`, `let nextToolbarId = 0;`.
2. Doc comment of the file: after the "More filters" paragraph V277-28 added, add the line
   ` * From 1024px it opens a popover (sbPopoverPanel), below it the inline sheet.`
3. `@Component`: add `imports: [PopoverPanel],` and make the template:

```html
    <div class="toolbar-inline" #inlineHost></div>

    <!-- Always rendered: it anchors the popover. Hidden while nothing is hidden. -->
    <button
      #moreButton
      type="button"
      class="toolbar-sheet-button"
      [hidden]="!hidden().length"
      [attr.aria-expanded]="open()"
      [attr.aria-controls]="wide() ? popoverId : sheetId"
      [attr.aria-label]="buttonLabel()"
      (click)="open.set(!open())"
    >{{ buttonText() }}</button>

    <!-- Never inside an @if: a control reparented into a destroyed block is destroyed with it. -->
    <div
      class="toolbar-popover"
      role="group"
      aria-label="More filters"
      [id]="popoverId"
      [sbPopoverPanel]="moreButton"
      [open]="open() && wide()"
      (dismissed)="onDismissed($event)"
    >
      <div class="toolbar-popover-body" #popoverHost></div>
    </div>

    <div class="toolbar-sheet" [id]="sheetId" [class.open]="open() && !wide()" #sheetHost></div>

    <div class="toolbar-source" hidden #sourceHost><ng-content /></div>
```

4. Class: below `protected readonly open = signal(false);` add

```ts
  private readonly id = nextToolbarId++;
  protected readonly popoverId = `sb-toolbar-more-${this.id}`;
  protected readonly sheetId = `sb-toolbar-sheet-${this.id}`;
  private readonly moreButton = viewChild.required<ElementRef<HTMLButtonElement>>('moreButton');
  private readonly popoverHost = viewChild.required<ElementRef<HTMLElement>>('popoverHost');
```

   below `protected readonly viewport = …` add

```ts
  /** v277 §2.3: from 1024px hidden controls open in a popover; below it, in the inline sheet. */
  protected readonly wide = computed(() => isInline('md', this.viewport()));
```

   in the reparenting effect replace the line `const sheetHost = this.sheetHost().nativeElement;` with
   `const hiddenHost = (this.wide() ? this.popoverHost() : this.sheetHost()).nativeElement;` and `: sheetHost;` in
   the `target` line with `: hiddenHost;`; in `slotted()` the host list becomes
   `[this.sourceHost(), this.inlineHost(), this.popoverHost(), this.sheetHost()]`; and above `slotted()` add

```ts
  /** The popover asks; the toolbar closes it, refocusing More filters after Escape (V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.open.set(false);
    if (reason === 'escape') this.moreButton().nativeElement.focus();
  }
```

- [ ] **Step 4: Lay out the popover body**

In `frontend/src/app/ui/toolbar.component.scss`, after the `.toolbar-sheet-button[hidden]` rule add:

```scss
/* v277 §2.3: from 1024px More filters opens a popover. sbPopoverPanel gives
   its surface, border, radius, shadow and place; the body sets out the hidden
   fields as the sheet does, up to three L fields a line. */
.toolbar-popover-body {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--space-10);
  padding: var(--space-12);
  max-width: calc(var(--field-l) * 3 + var(--space-10) * 2 + var(--space-12) * 2);
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/toolbar.spec.ts --include src/app/ui/popover-panel.spec.ts --include src/app/ui/column-picker.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/trades/trades.spec.ts`
Expected: PASS, 0 failed. The flat-family gate covers the new rule (no shadow, no transform, no radius, no accent);
Trades at jsdom's 1024 hides nothing (every floor is `md` or lower), so its sheet and popover stay empty.

- [ ] **Step 6: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/toolbar.ts frontend/src/app/ui/toolbar.component.scss frontend/src/app/ui/toolbar.spec.ts
git commit -m "feat(ui): More filters opens a top-layer popover from 1024px, the sheet below (v277 V277-28b)"
```
