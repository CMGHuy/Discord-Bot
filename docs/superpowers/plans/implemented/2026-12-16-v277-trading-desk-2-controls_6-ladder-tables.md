# v277 — Trading desk, release 2, part 6: the price ladder and the table rules

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.4 Tables; Testing and acceptance; "Brief-time corrections, release 2", corrections 5 and 8, win over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md): Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

This part draws `sb-price-ladder` from part 5's `ladderGeometry` (V277-34) inside `sb-status-cell` (V277-35, V277-35b),
then applies the table rules: the symbol first with the row link moved into it and `num` optional (V277-36), one
line per row from a 640px container with figures right-aligned and the plan's stop and target printed (V277-36b),
and wide tables that scroll inside themselves with the symbol pinned and a selected row drawn as a tint only (V277-37).

Every frontend command runs from the repository root of the release-2 worktree (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 12: The price ladder

### Task V277-35: `sb-price-ladder` draws the geometry

**Model:** sonnet — one new presentational component over a finished pure function, its spec and one gallery demo; no state, no parity code.

**Files:**
- Create: `frontend/src/app/ui/price-ladder.ts`
- Create: `frontend/src/app/ui/price-ladder.component.scss`
- Create: `frontend/src/app/ui/price-ladder.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (imports, `imports:` array, the "Data cells and status" panel, a `ladderDemos` field; the gallery's every-primitive gate, `gallery.spec.ts:71`, fails on a primitive the gallery does not render)
- Read only: `frontend/src/app/ui/price-ladder.geometry.ts` (V277-34), `frontend/src/app/ui/format.ts` (`num`, `rMultiple`)

**Interfaces:**
- Consumes (V277-34, part 5): `LadderGeometry`, `LadderInput`, `ladderGeometry(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry`, `LADDER_NOTES`. `LadderGeometry.marker` is `'none'` whenever `pricePct` is null; notes are ordered past note, then "Stop moved" (trailing: "Trailing, no target", then "Past stop").
- Consumes (on `main`): `num(value, decimals = 2): string`, `rMultiple(value): string` from `./format`.
- Produces (V277-35b's `StatusCell` renders it):
  - `PriceLadder` (`sb-price-ladder`): `geometry = input.required<LadderGeometry>()`, `liveR = input<number | null>(null)`; host attribute `data-kind` = `geometry().kind`.
  - DOM: `span.track[role=img][aria-label]` holding `span.cap.cap-stop` (past the stop), `span.tick` (entry, `left: <entryPct>%`), `span.marker.live` or `span.marker.hollow` (`left: <pricePct>%`), `span.cap.cap-target` (past the target); then `span.notes` (the notes joined by " · ") and `span.r` (`rMultiple(liveR)`), each only when present.
  - `export function ladderSummary(g: LadderGeometry): string`, the accessible sentence, e.g. "Stop 96.00, Target 110.00, price at 50% of the way. Stop moved".

The ladder prints no stop or target figure: those are the Plan column's `sb-plan-cell` text (correction 5, "not a second
copy"). The levels are named in the accessible sentence only. Nothing in it moves (§2.6 keeps no bar motion): no
`transition`, no `animation`. Colour: the stop cap `--neg`, the target cap `--pos`, a live marker `--text`, a hollow marker
a `--text-muted` ring on `--surface` (neutral, §2.4); no `--warn` reader, so `warn-readers.spec.ts` is untouched.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/app/ui/price-ladder.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { rMultiple } from './format';
import { LADDER_NOTES, LadderInput, ladderGeometry } from './price-ladder.geometry';
import { PriceLadder, ladderSummary } from './price-ladder';
import { componentCss } from './testing/component-css';

/* Long: stop 96, entry 100, target 110. Short: its mirror about 100 (stop 104, target 90): a long price p and a short
 * price 200 - p sit at the same place on the bar, so every case reads the same on both sides (spec: "tested for a long
 * and a short"). */
const LONG: LadderInput = { status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110 };
const SHORT: LadderInput = { status: 'ACTIVE', direction: 'bearish', entry: 100, stop_loss: 104, risk_stop: 104, target: 90 };
const SIDES = [
  { side: 'long', row: LONG, at: (p: number) => p, stop: '96.00', target: '110.00' },
  { side: 'short', row: SHORT, at: (p: number) => 200 - p, stop: '104.00', target: '90.00' },
] as const;

function render(row: LadderInput, price: number | null, kind: 'live' | 'prev_close' = 'live', liveR: number | null = null) {
  const fixture = TestBed.createComponent(PriceLadder);
  fixture.componentRef.setInput('geometry', ladderGeometry(row, price, kind));
  fixture.componentRef.setInput('liveR', liveR);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}
const leftOf = (el: Element | null) => (el as HTMLElement | null)?.style.left ?? null;

describe.each(SIDES)('sb-price-ladder, $side (v277 §2.4, correction 5)', ({ row, at, stop, target }) => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('between the levels: a live marker and the entry tick on one stop-left, target-right axis', () => {
    const el = render(row, at(103));
    expect(el.getAttribute('data-kind')).toBe('standard');
    expect(leftOf(el.querySelector('.marker.live'))).toBe('50%');
    expect(leftOf(el.querySelector('.tick'))).toBe('28.6%');
    expect(el.querySelector('.cap')).toBeNull();
    expect(el.querySelector('.notes')).toBeNull();
    expect(el.querySelector('.track')!.getAttribute('aria-label'))
      .toBe(`Stop ${stop}, Target ${target}, price at 50% of the way`);
  });

  it('past the stop: the marker sits on the left end, a stop cap and the words', () => {
    const el = render(row, at(94));
    expect(leftOf(el.querySelector('.marker'))).toBe('0%');
    expect(el.querySelector('.cap.cap-stop')).not.toBeNull();
    expect(el.querySelector('.cap-target')).toBeNull();
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.pastStop);
  });

  it('past the target: the marker sits on the right end, a target cap and the words', () => {
    const el = render(row, at(112));
    expect(leftOf(el.querySelector('.marker'))).toBe('100%');
    expect(el.querySelector('.cap.cap-target')).not.toBeNull();
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.pastTarget);
  });

  it('after TP1: the working stop is the left end and the ladder says "Stop moved"', () => {
    const el = render({ ...row, status: 'PARTIAL', stop_loss: at(100) }, at(105));
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.stopMoved);
    expect(el.querySelector('.track')!.getAttribute('aria-label')).toMatch(/^Stop 100\.00, /);
  });

  it('a trailing runner: no entry tick, "Trailing, no target", trailing stop and best price named', () => {
    const el = render({ ...row, status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: at(112) }, at(108));
    expect(el.getAttribute('data-kind')).toBe('trailing');
    expect(el.querySelector('.tick')).toBeNull();
    expect(leftOf(el.querySelector('.marker.live'))).toBe('50%');
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.trailing);
    const label = el.querySelector('.track')!.getAttribute('aria-label')!;
    expect(label).toContain('Trailing stop');
    expect(label).toContain('Best price');
  });

  it('a previous close: a hollow marker, never the live one, and the sentence says so', () => {
    const el = render(row, at(103), 'prev_close');
    expect(el.querySelector('.marker.hollow')).not.toBeNull();
    expect(el.querySelector('.marker.live')).toBeNull();
    expect(el.querySelector('.track')!.getAttribute('aria-label')).toContain('previous close at 50% of the way');
  });

  it('no price: no marker at all, the levels and the entry still drawn', () => {
    const el = render(row, null);
    expect(el.querySelector('.marker')).toBeNull();
    expect(el.querySelector('.tick')).not.toBeNull();
    expect(el.querySelector('.track')!.getAttribute('aria-label')).toBe(`Stop ${stop}, Target ${target}, no price`);
  });
});

describe('sb-price-ladder: live R beside the bar', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('prints the live R after the bar when given, and nothing when not', () => {
    expect(render(LONG, 103, 'live', 1.2).querySelector('.r')!.textContent!.trim()).toBe(rMultiple(1.2));
    expect(render(LONG, 103, 'live', -0.5).querySelector('.r')!.textContent!.trim()).toBe(rMultiple(-0.5));
    expect(render(LONG, 103).querySelector('.r')).toBeNull();
  });
});

describe('ladderSummary', () => {
  it('joins the notes after the levels and the position', () => {
    const g = ladderGeometry({ ...LONG, status: 'PARTIAL', stop_loss: 100 }, 99, 'live');
    expect(ladderSummary(g)).toBe(`Stop 100.00, Target 110.00, price at 0% of the way. ${LADDER_NOTES.pastStop}. ${LADDER_NOTES.stopMoved}`);
  });
});

describe('sb-price-ladder styles', () => {
  const css = componentCss('app/ui/price-ladder.ts');

  it('keeps the track a thin pill that does not clip its marker or caps', () => {
    expect(css).toMatch(/\.track \{[^}]*border-radius:\s*var\(--pill-radius\)/);
    expect(css).not.toMatch(/\.track \{[^}]*overflow:\s*hidden/);
  });

  it('draws the hollow marker neutral and the caps in the level colours', () => {
    expect(css).toMatch(/\.marker\.hollow \{[^}]*border:\s*1px solid var\(--text-muted\)/);
    expect(css).toMatch(/\.cap-stop \{[^}]*background:\s*var\(--neg\)/);
    expect(css).toMatch(/\.cap-target \{[^}]*background:\s*var\(--pos\)/);
  });

  it('moves nothing and reads no warning colour (§2.6, the warn gate)', () => {
    expect(css).not.toMatch(/transition|animation/);
    expect(css).not.toContain('--warn');
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/price-ladder.spec.ts`
Expected: FAIL — `Failed to resolve import "./price-ladder"`.

- [ ] **Step 3: Write the component**

Create `frontend/src/app/ui/price-ladder.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { num, rMultiple } from './format';
import { LadderGeometry } from './price-ladder.geometry';

/**
 * v277 §2.4: what a screen reader hears for the ladder. It is the only place the two levels are named: their figures
 * are printed by the Plan column's `sb-plan-cell` (correction 5: not a second copy beside the bar).
 */
export function ladderSummary(g: LadderGeometry): string {
  const parts: string[] = [];
  if (g.left) parts.push(`${g.left.label} ${num(g.left.price)}`);
  if (g.right) parts.push(`${g.right.label} ${num(g.right.price)}`);
  if (g.pricePct === null) parts.push('no price');
  else parts.push(`${g.marker === 'hollow' ? 'previous close' : 'price'} at ${g.pricePct}% of the way`);
  const head = parts.join(', ');
  return g.notes.length ? `${head}. ${g.notes.join('. ')}` : head;
}

/**
 * The stop-to-target ladder (v277 §2.4, correction 5). It draws `ladderGeometry`'s answer and computes nothing: the
 * stop is the left end and the target the right for longs and shorts alike, a price past either end sits on that end
 * with a cap and the words, a previous close is a hollow neutral marker, and no price draws no marker. Live R, when the
 * host passes it, sits beside the bar. Nothing here moves (§2.6).
 */
@Component({
  selector: 'sb-price-ladder',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-kind]': 'geometry().kind' },
  template: `
    @let g = geometry();
    <span class="track" role="img" [attr.aria-label]="summary()">
      @if (g.past === 'stop') {
        <span class="cap cap-stop" aria-hidden="true"></span>
      }
      @if (g.entryPct !== null) {
        <span class="tick" [style.left.%]="g.entryPct" aria-hidden="true"></span>
      }
      @if (g.marker !== 'none') {
        <span class="marker" [class.live]="g.marker === 'live'" [class.hollow]="g.marker === 'hollow'"
              [style.left.%]="g.pricePct" aria-hidden="true"></span>
      }
      @if (g.past === 'target') {
        <span class="cap cap-target" aria-hidden="true"></span>
      }
    </span>
    @if (g.notes.length) {
      <span class="notes">{{ g.notes.join(' · ') }}</span>
    }
    @if (r(); as text) {
      <span class="r">{{ text }}</span>
    }
  `,
  styleUrl: './price-ladder.component.scss',
})
export class PriceLadder {
  readonly geometry = input.required<LadderGeometry>();
  readonly liveR = input<number | null>(null);

  protected readonly summary = computed(() => ladderSummary(this.geometry()));
  protected readonly r = computed(() => {
    const value = this.liveR();
    return value === null ? null : rMultiple(value);
  });
}
```

Create `frontend/src/app/ui/price-ladder.component.scss`:

```scss
@use 'sb' as *;

/* v277 §2.4: bar, then the words, then live R, on one line and one baseline; the textless bar is centred. */
:host {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-6);
  white-space: nowrap;
}

/* Thin and round-ended like every bar under 6px (radius.spec.ts). Not overflow: hidden: the marker and the caps are
   taller than the track and must show at the ends. */
.track {
  position: relative;
  align-self: center;
  flex: none;
  width: 72px;
  height: 4px;
  border-radius: var(--pill-radius);
  background: var(--surface-raised);
}

/* Where the entry sits on the same axis. */
.tick {
  position: absolute;
  top: -2px;
  width: 1px;
  height: 8px;
  background: var(--text-secondary);
  transform: translateX(-0.5px);
}

.marker {
  position: absolute;
  top: 50%;
  width: 8px;
  height: 8px;
  box-sizing: border-box;
  border-radius: var(--pill-radius);
  transform: translate(-50%, -50%);
}
.marker.live {
  background: var(--text);
}
/* A previous close is not where the price is now: hollow and neutral (§2.4). */
.marker.hollow {
  background: var(--surface);
  border: 1px solid var(--text-muted);
}

/* The end a raw price went past; the words beside the bar say which. */
.cap {
  position: absolute;
  top: -3px;
  width: 2px;
  height: 10px;
}
.cap-stop {
  left: -3px;
  background: var(--neg);
}
.cap-target {
  right: -3px;
  background: var(--pos);
}

.notes {
  font-size: var(--text-chip);
  color: var(--text-secondary);
}
.r {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--text-table);
  color: var(--text-secondary);
}
```

- [ ] **Step 4: Show it in the gallery**

In `frontend/src/app/workspaces/gallery/gallery.ts`, add the imports beside the `StatusCell` import (`gallery.ts:95`):

```ts
import { PriceLadder } from '../../ui/price-ladder';
import { LadderGeometry, LadderInput, ladderGeometry } from '../../ui/price-ladder.geometry';
```

Add `PriceLadder,` to the component's `imports:` array after `StatusCell,` (`gallery.ts:289`). Add these module
constants just above the `@Component` decorator:

```ts
/** v277 §2.4: the ladder's demo trade. Long: stop 96, entry 100, target 110; short: the mirror about 100. */
const LADDER_LONG: LadderInput = { status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110 };
const LADDER_SHORT: LadderInput = { status: 'ACTIVE', direction: 'bearish', entry: 100, stop_loss: 104, risk_stop: 104, target: 90 };
```

In the "Data cells and status" panel, directly after the first `<sb-control-row>`'s closing tag (the row holding
`<sb-status-cell [row]="statusCellRow" />`), add:

```html
      <!-- v277 §2.4: the stop-to-target ladder, one per case the spec names (stop left, target right on both sides). -->
      <sb-control-row>
        @for (demo of ladderDemos; track demo.label) {
          <span><span class="sb-label">{{ demo.label }}</span> <sb-price-ladder [geometry]="demo.geometry" [liveR]="demo.liveR" /></span>
        }
      </sb-control-row>
```

Add this field beside `statusCellRow` (`gallery.ts:1289`):

```ts
  /** v277 §2.4: every case the ladder is tested for, long and short. */
  protected readonly ladderDemos: { label: string; geometry: LadderGeometry; liveR: number | null }[] = [
    { label: 'Long, between', geometry: ladderGeometry(LADDER_LONG, 103, 'live'), liveR: 0.75 },
    { label: 'Short, between', geometry: ladderGeometry(LADDER_SHORT, 97, 'live'), liveR: 0.75 },
    { label: 'Past stop', geometry: ladderGeometry(LADDER_LONG, 94, 'live'), liveR: -1.5 },
    { label: 'Past target', geometry: ladderGeometry(LADDER_LONG, 112, 'live'), liveR: 3 },
    { label: 'Stop moved', geometry: ladderGeometry({ ...LADDER_LONG, status: 'PARTIAL', stop_loss: 100 }, 105, 'live'), liveR: 1.25 },
    {
      label: 'Trailing runner',
      geometry: ladderGeometry({ ...LADDER_LONG, status: 'PARTIAL', bar_kind: 'trailing', stop_loss: 104, runner_best: 112 }, 108, 'live'),
      liveR: null,
    },
    { label: 'Previous close', geometry: ladderGeometry(LADDER_LONG, 103, 'prev_close'), liveR: null },
    { label: 'No price', geometry: ladderGeometry(LADDER_LONG, null, 'live'), liveR: null },
  ];
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/price-ladder.spec.ts --include src/app/ui/price-ladder.geometry.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/scss-foundation.spec.ts`
Expected: PASS (the gallery's "renders sb-price-ladder" case included; `radius.spec.ts` and the release-1 type gates read
the new SCSS through `allSources()`).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/price-ladder.ts frontend/src/app/ui/price-ladder.component.scss frontend/src/app/ui/price-ladder.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): sb-price-ladder draws the stop-to-target geometry (v277 V277-35)"
```

### Task V277-35b: `sb-status-cell` hosts the ladder

**Model:** sonnet — rewrites one component's template and spec around an existing child, plus two pins that name its old track; no new logic.

**Files:**
- Modify: `frontend/src/app/ui/status-cell.ts` (imports, `StatusCellRow`, the class; `partialOpenTitle` unchanged)
- Modify: `frontend/src/app/ui/status-cell.component.scss` (whole file replaced)
- Modify: `frontend/src/app/ui/status-cell.spec.ts`
- Modify: `frontend/src/app/ui/radius.spec.ts` (`PILLS`: the `.track` row now names `price-ladder.component.scss`)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (`statusCellRow`, `gallery.ts:1289`: its old fields leave the interface)
- Unchanged: `position-progress.ts`, `trade_progress.py`, `progress_cases.json`; the old bar fields stay on `TradeRow`.

**Interfaces:**
- Consumes (V277-35): `PriceLadder` (`sb-price-ladder`: `geometry`, `liveR`; host `data-kind`; `.marker.live|.hollow`,
  `.cap-stop`, `.notes`, `.r`). Consumes (V277-34): `ladderGeometry`, `LadderInput`, `LadderGeometry`, `LADDER_NOTES`.
- Produces: `StatusCellRow` gains `direction?`, `entry?`, `stop_loss?`, `risk_stop?`, `target?`, `runner_best?`,
  `r_multiple?` (all `… | null`); `progress_pct`, `entry_pct`, `blink_seconds`, `status_label` and the unread
  `banked_fraction` leave the interface; `TradeRow` still satisfies it (dashboard.ts:439, trades.ts:527). `r_multiple`
  is the row's live R (the live-values store rewrites it per tick, `live-values.store.ts:40`), passed to `liveR`, so live
  R stays beside the bar (§2.4) on the desktop row and on the phone card's status line.
- V277-35c deletes `sb-pulse-blink`, which this task stops reading.

Behaviour (§2.4, correction 5, Handoff 6): a held row with a non-`'empty'` geometry draws the static band dot, the
runner's P&L ends, `sb-price-ladder`, the price hint when the price is missing and "delayed". `PENDING`, `CLOSED`,
`CANCELLED`, `EXPIRED` and a held row without stop or target keep the chip; a trailing runner never does.

- [ ] **Step 1: Write the failing test**

In `frontend/src/app/ui/status-cell.spec.ts`:

1. Imports: delete `import { PREV_CLOSE_LABEL } from './position-progress';`; add
   `import { rMultiple } from './format';` and `import { LADDER_NOTES } from './price-ladder.geometry';`.
2. Replace the `live` fixture (:11-18) and `TRAILING` (:61-62) with these two, declared above `function render`:

```ts
/** A long held at 103: stop 96, entry 100, target 110, so the price is half way along the ladder. */
const live = {
  status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110,
  current_price: 103, price_kind: 'live', progress_band: 'toward_target', current_price_stale: false,
};
const TRAILING = { ...live, status: 'PARTIAL', bar_kind: 'trailing', stop_loss: 104, runner_best: 112,
  current_price: 108, banked_fraction: 0.5, stop_pnl_pct: 1.25, best_pnl_pct: 6 };
```

3. Delete these tests, which pin the old bar: "renders dot, bar and percentage for a live position", "drives the pulse
   period from blink_seconds", "falls back to the status chip when there is no live price", "says \"trailing\", not
   \"no price\", for a runner with no target", "draws the bar with P&L at both ends and no icon (the icon lives in the
   ID cell)", "says how much of a trailing runner is still open", "shows the open share for a PARTIAL runner that still
   has a bar", "clamps a price beyond the target to a full bar", "exposes the bar to assistive tech as a progressbar",
   and the whole `describe('StatusCell v248', …)` block (its cases move into the blocks below).
4. In `describe('status cell on one baseline (v179 layout audit)')` replace the first test with:

```ts
  it('sets the cell on the text baseline; the textless track, now the ladder\'s, is centred', () => {
    expect(srcCss.match(/\.cell \{[^}]*\}/)![0]).toMatch(/align-items:\s*baseline/);
    expect(componentCss('app/ui/price-ladder.ts')).toMatch(/\.track \{[^}]*align-self:\s*center/);
  });
```

5. Append:

```ts
const ladder = (el: HTMLElement) => el.querySelector('sb-price-ladder');
const markerLeft = (el: HTMLElement) => el.querySelector<HTMLElement>('sb-price-ladder .marker')?.style.left ?? null;

describe('StatusCell draws the price ladder (v277 §2.4, correction 5)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('draws the band dot and the ladder for a live position, the price half way', () => {
    const el = render(live);
    expect(el.querySelector('.dot')!.classList).toContain('toward_target');
    expect(ladder(el)!.getAttribute('data-kind')).toBe('standard');
    expect(markerLeft(el)).toBe('50%');
    expect(el.querySelector('.fill, .pct, .track[role=progressbar]')).toBeNull();
  });

  it('draws a short the same way: stop on the left, target on the right', () => {
    expect(markerLeft(render({ ...live, direction: 'bearish', stop_loss: 104, risk_stop: 104, target: 90, current_price: 97 }))).toBe('50%');
  });

  it('says "Stop moved" after TP1 and "Past stop" beyond the stop', () => {
    expect(render({ ...live, status: 'PARTIAL', stop_loss: 100, current_price: 105 }).querySelector('.notes')!.textContent!.trim())
      .toBe(LADDER_NOTES.stopMoved);
    const past = render({ ...live, current_price: 94 });
    expect(past.querySelector('.cap-stop')).not.toBeNull();
    expect(past.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.pastStop);
  });

  it('keeps the dot still: no pulse period on it and no animation in its styles (§2.6)', () => {
    expect(render(live).querySelector('.dot')!.hasAttribute('style')).toBe(false);
    expect(componentCss('app/ui/status-cell.ts')).not.toMatch(/animation/);
  });

  it('a previous close: neutral dot, hollow marker, whatever band arrives', () => {
    const el = render({ ...live, price_kind: 'prev_close', current_price: 97, progress_band: 'toward_stop' });
    expect(el.querySelector('.dot')!.classList).toContain('neutral');
    expect(el.querySelector('.dot')!.classList).not.toContain('toward_stop');
    expect(el.querySelector('sb-price-ladder .marker.hollow')).not.toBeNull();
  });

  it('prints the live R beside the ladder', () => {
    expect(render({ ...live, r_multiple: 0.75 }).querySelector('sb-price-ladder .r')!.textContent!.trim()).toBe(rMultiple(0.75));
    expect(render(live).querySelector('sb-price-ladder .r')).toBeNull();
  });

  it('a trailing runner draws the ladder with P&L at both ends and no icon, never the missing-data chip', () => {
    const el = render(TRAILING);
    expect(ladder(el)!.getAttribute('data-kind')).toBe('trailing');
    expect(el.querySelector('sb-status-indicator')).toBeNull();
    expect(el.querySelector('.hint')).toBeNull();
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.trailing);
    expect(el.querySelector('.end.neg')!.textContent).toBe('+1.3%');
    expect(el.querySelector('.end.pos')!.textContent).toBe('+6.0%');
    expect([...el.querySelectorAll('sb-icon')].filter((i) => !i.closest('sb-hint')).length).toBe(0);
    expect(el.textContent).not.toContain('open');
  });

  it('a trailing runner with no best price still draws', () => {
    expect(ladder(render({ ...TRAILING, runner_best: null, best_pnl_pct: null }))!.getAttribute('data-kind')).toBe('trailing');
  });
});

describe('StatusCell without a price or without a position', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  const unpriced = { ...live, current_price: null, last_close: null };

  it('a held row with levels and no price: the ladder without a marker, and "no price yet" with why', () => {
    for (const status of ['ACTIVE', 'PARTIAL']) {
      const el = render({ ...unpriced, status });
      expect(ladder(el)).not.toBeNull();
      expect(el.querySelector('sb-price-ladder .marker')).toBeNull();
      expect(el.querySelector('.hint')!.textContent!.trim()).toBe('no price yet');
      expect(el.querySelector('.reason')!.textContent!.trim()).toBe(NO_PRICE_REASON);
    }
  });

  it('"no price yet" also on a trailing runner with no price at all', () => {
    expect(render({ ...TRAILING, current_price: null, last_close: null }).querySelector('.hint')!.textContent!.trim()).toBe('no price yet');
  });

  it('a held row with a cached close, or with no current_price field, says "no price"', () => {
    expect(render({ ...unpriced, last_close: 36.86 }).querySelector('.hint')!.textContent!.trim()).toBe('no price');
    const { current_price: _, ...noField } = live;
    expect(render(noField).querySelector('.hint')!.textContent!.trim()).toBe('no price');
    expect(render(noField).querySelector('.reason')).toBeNull();
  });

  it.each(['PENDING', 'CLOSED', 'CANCELLED', 'EXPIRED'])('a %s row keeps the bare chip, levels and price or not', (status) => {
    const el = render({ ...live, status });
    expect(ladder(el)).toBeNull();
    expect(el.textContent).toContain(status);
    expect(el.querySelector('.hint')).toBeNull();
  });

  it('a held row without stop or target keeps the chip, saying "no price" only when the price is missing too', () => {
    const levelless = { status: 'ACTIVE', progress_band: null, current_price_stale: false };
    expect(ladder(render({ ...levelless, current_price: 103 }))).toBeNull();
    expect(render({ ...levelless, current_price: 103 }).querySelector('.hint')).toBeNull();
    expect(render(levelless).querySelector('.hint')!.textContent!.trim()).toBe('no price');
  });
});
```

In `frontend/src/app/ui/radius.spec.ts` `PILLS`, replace `['app/ui/status-cell.component.scss', '.track'],` with
`['app/ui/price-ladder.component.scss', '.track'],`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/status-cell.spec.ts`
Expected: FAIL — no `sb-price-ladder` in the cell, the dot still carries a `style`, the chip still drawn for a trailing runner.

- [ ] **Step 3: Rewrite the component**

In `frontend/src/app/ui/status-cell.ts` replace everything above `export function partialOpenTitle` with:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { pct, share } from './format';
import { Hint } from './hint';
import { HELD_STATUSES, NO_PRICE_REASON, NO_PRICE_TEXT } from './position-format';
import { type PriceKind } from './position-progress';
import { PriceLadder } from './price-ladder';
import { LadderGeometry, LadderInput, ladderGeometry } from './price-ladder.geometry';
import { PERFORMANCE_CAVEAT } from './stat-tile';
import { StatusIndicator } from './status-indicator';

/** Statuses with no position by nature: nothing has opened, or it is over. Such a row keeps the bare chip. Derived
 *  from the status, never from `status_label`, so better wording cannot break it. */
const NO_POSITION_YET = new Set(['PENDING', 'CLOSED', 'CANCELLED', 'EXPIRED']);

/** The subset of a TradeRow this cell reads; structural, so a fixture renders it. v277 correction 5: the ladder's
 *  fields are all already on TradeRow, no new API field. */
export interface StatusCellRow {
  status: string;
  /** The server's band (SR7): only the dot's colour now. */
  progress_band: string | null;
  /** Not a live tick this request (the MRNA incident, 2026-09-18): the ladder still draws; "delayed" says so. */
  current_price_stale: boolean;
  /** 'trailing' = a PARTIAL runner with no TP2: the ladder runs from trailing stop to best price. */
  bar_kind?: string;
  /** Trailing runner only: P&L % vs the original fill at the trailing stop and at the best price since TP1. */
  stop_pnl_pct?: number | null;
  best_pnl_pct?: number | null;
  /** Spec v248 § 1d: 'prev_close' turns the dot neutral and the marker hollow. */
  price_kind?: PriceKind;
  /** Spec v248 § 1e: null (not absent) with no last_close means "no price yet". */
  current_price?: number | null;
  last_close?: number | null;
  direction?: string | null;
  entry?: number | null;
  /** The working stop: after TP1 it differs from the original `risk_stop` and the ladder says "Stop moved". */
  stop_loss?: number | null;
  risk_stop?: number | null;
  target?: number | null;
  runner_best?: number | null;
  /** The live R (the live-values store rewrites it per tick), printed beside the ladder (§2.4). */
  r_multiple?: number | null;
}

/** Spec v248 § 1e: a held row with neither a current price nor a cached close. Strict `=== null` on current_price:
 *  a row without the field keeps "no price". */
function noPriceYet(r: StatusCellRow): boolean {
  return HELD_STATUSES.has(r.status) && r.current_price === null && (r.last_close ?? null) === null;
}

/** Why a held row shows no price, when it has none; null when it has one or holds no position. */
function priceHint(r: StatusCellRow): { text: string; reason: string | null } | null {
  if (NO_POSITION_YET.has(r.status)) return null;
  if (noPriceYet(r)) return { text: NO_PRICE_TEXT, reason: NO_PRICE_REASON };
  return r.current_price == null ? { text: 'no price', reason: null } : null;
}

function ladderInput(r: StatusCellRow): LadderInput {
  return {
    status: r.status, direction: r.direction ?? null, entry: r.entry ?? null, stop_loss: r.stop_loss ?? null,
    risk_stop: r.risk_stop ?? null, target: r.target ?? null, runner_best: r.runner_best ?? null, bar_kind: r.bar_kind ?? null,
  };
}

/** v194 A3: what the two ends of a trailing runner's bar are. */
export const STATUS_ENDS_HINT = 'Left figure: P&L if the trailing stop is hit. Right figure: P&L at the best price since TP1. '
  + `Both per share from the original entry, in percent. ${PERFORMANCE_CAVEAT}`;
/** v194 A3: why "delayed" shows. */
export const STATUS_STALE_HINT = "This position's price could not be freshly fetched; the number shown may be delayed.";

/**
 * Where a live position sits between its stop and its target (spec v18 Decision 5, redrawn by v277 §2.4): a static
 * dot in the band's colour, then `sb-price-ladder` drawing `ladderGeometry`. That function sits beside the parity
 * code (`positionProgress`, its Python twin and their fixture are unchanged); the server's `progress_pct`,
 * `entry_pct` and `blink_seconds` are no longer read here. The stop and target figures are the Plan column's
 * `sb-plan-cell` text, not repeated beside the bar (correction 5). Degraded states reuse `StatusIndicator`.
 * No per-status icon here (2026-09-14): a runner's trailing-stop icon sits in the ticker cell.
 */
@Component({
  selector: 'sb-status-cell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [StatusIndicator, Hint, PriceLadder],
  template: `
    @if (geometry(); as g) {
      <span class="cell">
        <span class="dot" [class]="band()" aria-hidden="true"></span>
        @if (ends(); as e) {
          <span class="end neg">{{ e.stop }}</span>
        }
        <sb-price-ladder [geometry]="g" [liveR]="row().r_multiple ?? null" />
        @if (ends(); as e) {
          <span class="end pos">{{ e.best }}</span>
          <sb-hint [text]="endsHint" label="About the two P&L figures" align="left" />
        }
        @if (hint(); as h) {
          <span class="hint">{{ h.text }}</span>
          @if (h.reason) {
            <span class="reason">{{ h.reason }}</span>
          }
        }
        @if (row().current_price_stale) {
          <span class="hint stale">delayed</span>
          <sb-hint [text]="staleHint" label="About delayed prices" align="left" />
        }
      </span>
    } @else {
      <span class="cell no-bar">
        <sb-status-indicator [status]="row().status" />
        @if (hint(); as h) {
          <span class="hint">{{ h.text }}</span>
          @if (h.reason) {
            <span class="reason">{{ h.reason }}</span>
          }
        }
      </span>
    }
  `,
  styleUrl: './status-cell.component.scss',
})
export class StatusCell {
  readonly row = input.required<StatusCellRow>();
  protected readonly endsHint = STATUS_ENDS_HINT;
  protected readonly staleHint = STATUS_STALE_HINT;

  /** The ladder, or null for the chip: no position by nature, or no stop or target to draw between. */
  protected readonly geometry = computed((): LadderGeometry | null => {
    const r = this.row();
    if (NO_POSITION_YET.has(r.status)) return null;
    const g = ladderGeometry(ladderInput(r), r.current_price ?? null, r.price_kind ?? 'live');
    return g.kind === 'empty' ? null : g;
  });

  /** The dot's colour: the server's band; neutral on a previous close (spec v248 § 1d) or without a band. */
  protected readonly band = computed(() => {
    const r = this.row();
    return r.price_kind === 'prev_close' ? 'neutral' : (r.progress_band ?? 'neutral');
  });

  protected readonly hint = computed(() => priceHint(this.row()));

  /** Signed P&L % at both ends of a trailing runner's ladder, or null. */
  protected readonly ends = computed(() => {
    const r = this.row();
    if (r.bar_kind !== 'trailing' || r.stop_pnl_pct == null || r.best_pnl_pct == null) return null;
    const f = (v: number) => pct(v, 1);
    return { stop: f(r.stop_pnl_pct), best: f(r.best_pnl_pct) };
  });
}

```

`share` stays imported: `partialOpenTitle` uses it.

Replace `frontend/src/app/ui/status-cell.component.scss` with:

```scss
@use 'sb' as *;

.cell {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-6);
}
/* The hint + reason cell wraps; the ladder cell (dot, ladder, words) never does. */
.cell.no-bar {
  flex-wrap: wrap;
}

/* v277 §2.6: the dot is static. Its colour names the band; the ladder beside it shows the position. */
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex: none;
  background: currentColor;
}
.dot.toward_target {
  color: var(--pos);
}
.dot.toward_stop {
  color: var(--neg);
}
.dot.neutral {
  color: var(--text-muted);
}

.end {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--text-chip);
}
.end.neg {
  color: var(--neg);
}
.end.pos {
  color: var(--pos);
}
.hint {
  font-size: var(--text-chip);
  color: var(--text-muted);
}
.reason {
  font-size: var(--text-micro);
  color: var(--text-muted);
}
/* v277 §1.2: "delayed" is an age, muted like the other hints; its own hint explains it. */
```

In `frontend/src/app/workspaces/gallery/gallery.ts` replace the `statusCellRow` field with:

```ts
  protected readonly statusCellRow: StatusCellRow = {
    status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110,
    current_price: 105, price_kind: 'live', progress_band: 'toward_target', current_price_stale: false, r_multiple: 1.25,
  };
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/status-cell.spec.ts --include src/app/ui/price-ladder.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/position-progress.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts`
Expected: PASS. `position-progress.spec.ts` (the v248 parity fixture) passes untouched; `dashboard.spec.ts:1579-1585`
still reads "no price yet" and its reason in the worst-case `no_price` row's status cell. Then
`git diff --stat -- frontend/src/app/ui/position-progress.ts swingbot/admin/api_v1/trade_progress.py tests/fixtures/v248/progress_cases.json`
prints nothing.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/status-cell.ts frontend/src/app/ui/status-cell.component.scss frontend/src/app/ui/status-cell.spec.ts frontend/src/app/ui/radius.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): the status cell draws sb-price-ladder with a static dot (v277 V277-35b)"
```

### Task V277-35c: `sb-pulse-blink` and the status bar's reduced-motion rule deleted

**Model:** haiku — deletes two dead CSS lines and rewrites the three assertions that pin them; mechanical.

**Files:**
- Modify: `frontend/src/styles/_motion.scss` (the `sb-pulse-blink` keyframe; the `:root sb-status-cell .fill` reduced-motion rule)
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (`KEYFRAMES` :85, "merges the pulse copies by shape" :135, "stops the movement" :266)

**Interfaces:**
- Consumes (V277-35b): `status-cell.component.scss` no longer names `sb-pulse-blink`, and the cell has no `.fill`.
- Produces (V277-38 onward, which keep shrinking the same list): `motion-css.spec.ts` `KEYFRAMES` without `'sb-pulse-blink'`.
  The §2.6 list of 17 never held it; V277-50 pins the final list.

- [ ] **Step 1: Rewrite the pins (the failing test)**

In `frontend/src/app/ui/motion-css.spec.ts`:

- `KEYFRAMES` (:85): `'sb-pulse-dim', 'sb-pulse-blink', 'sb-spin', 'sb-scan-sweep',` becomes
  `'sb-pulse-dim', 'sb-spin', 'sb-scan-sweep',`.
- In `it('merges the pulse copies by shape, each shape unchanged (amendment 7)')` (:135) replace
  `expect(body['sb-pulse-blink']).toBe('0%, 100% { opacity: 1; } 50% { opacity: 0.25; }');` with
  `expect(body['sb-pulse-blink']).toBeUndefined();   // v277 V277-35c: the status-cell dot is static`.
- In `it('stops the movement: press scale, tape, scan sweep, sidebar and bar widths')` (:266) replace
  `expect(inBlock(':root sb-status-cell .fill')).toEqual(['transition: none !important;']);` with
  `expect(MOTION).not.toContain('sb-status-cell .fill');   // v277 V277-35c: the ladder has no fill and moves nothing`.

`KEPT` (:277) keeps `'sb-status-cell .dot'`: it asserts no reduced-motion rule touches the dot, still true.

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts`
Expected: FAIL — "defines every keyframe exactly once, and no others" finds `sb-pulse-blink`; the pulse-shape test finds
its body; the reduced-motion test finds `sb-status-cell .fill`.

- [ ] **Step 3: Delete the two lines**

In `frontend/src/styles/_motion.scss` delete

```scss
@keyframes sb-pulse-blink { 0%, 100% { opacity: 1; } 50% { opacity: 0.25; } }  /* status-cell dot */
```

and, inside `@media (prefers-reduced-motion: reduce)`, delete

```scss
  :root sb-status-cell .fill { transition: none !important; }
```

Then `git grep -n "sb-pulse-blink\|sb-status-cell .fill" -- frontend/src` prints only the two spec lines from Step 1.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/status-cell.spec.ts`
Expected: PASS (`motion-home.spec.ts` finds no `animation:` naming the deleted keyframe).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "refactor(motion): delete sb-pulse-blink and the status bar's reduced-motion rule (v277 V277-35c)"
```

# Phase 13: Table rules

### Task V277-36: Symbol first: the ticker cell carries the row link, `num` becomes optional

**Model:** sonnet — moves one cell's content to another in two workspaces and reorders two default lists, with the specs that pin them; several files, no new logic.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trades.columns.ts` (`COMPACT_COLUMNS` :33, `FULL_COLUMNS` :81, `PHONE_RANK` :63, the `num` column comment :175)
- Modify: `frontend/src/app/workspaces/trades/trades.columns.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.helpers.ts` (the `CLOSED_DROPS` comment about `num`, :37-46)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.helpers.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.ts` (`#numCell` :504, a new `#tickerCell`, `tickerCell` viewChild, `allColumns` map)
- Modify: `frontend/src/app/workspaces/trades/trades.component.scss` (`.leg` :118)
- Modify: `frontend/src/app/workspaces/trades/trades.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` (`#numCell` :483, `#tickerCell` :505)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.component.scss` (`.leg` :103)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`

**Interfaces:**
- Produces (V277-36b, V277-37 read them): `COMPACT_COLUMNS` = `['ticker', 'status', 'confidence_level', 'direction',
  'badge', 'now', 'plan', 'pnl_pct', 'r_multiple', 'held', 'opened_at', 'closed_at']`; `FULL_COLUMNS` = `['ticker',
  'status', 'confidence_level', 'direction', 'badge', 'now', 'plan', 'risk_reward', 'r_multiple', 'strategy', 'horizon',
  'pnl_pct', 'realized_pnl_amount', 'held', 'opened_at', 'closed_at']`; `PHONE_COMPACT_COLUMNS` leads
  `['ticker', 'status', 'pnl_pct', 'plan']`. `num` stays in `tradeColumns()` (floor `sm`) as a picker column.
- The Trades and Dashboard ticker cells: `sb-row-link` to `/trades/<id>` with the ticker, the partial and trailing
  `sb-icon.leg-icon`s inside the link, the open-share `sb-hint` and `span.leg > sb-leg-name` after it. `#numCell` is
  the short id as a link only. `.leg` is `inline-flex`, so a leg row's label sits beside the ticker on the same line.

The short id was the keyboard route into a row (row clicks are mouse-only by design, `trades.columns.ts:175`), so the
link moves to the symbol, which is the pinned identity column (`data-table.ts:761`, `PIN_KEYS`) and is never hidden.
Saved column arrangements are untouched (`ui/table-prefs.ts`): the new order reaches only browsers without one
(schema-evolution: no stored field changes).

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/trades/trades.columns.spec.ts`:

- "compact is exactly the spec list" expects
  `['ticker', 'status', 'confidence_level', 'direction', 'badge', 'now', 'plan', 'pnl_pct', 'r_multiple', 'held', 'opened_at', 'closed_at']`.
- "full is exactly the spec list" expects
  `['ticker', 'status', 'confidence_level', 'direction', 'badge', 'now', 'plan', 'risk_reward', 'r_multiple', 'strategy', 'horizon', 'pnl_pct', 'realized_pnl_amount', 'held', 'opened_at', 'closed_at']`.
- In "shows the same compact set, with P&L ahead of the 12rem Plan cell" the last line becomes
  `expect(PHONE_COMPACT_COLUMNS.slice(0, 4)).toEqual(['ticker', 'status', 'pnl_pct', 'plan']);`.
- Add to `describe('trade column sets')`:

```ts
  it('puts the symbol first and leaves the short id to the picker (v277 §2.4)', () => {
    for (const set of [COMPACT_COLUMNS, FULL_COLUMNS, PHONE_COMPACT_COLUMNS]) {
      expect(set[0]).toBe('ticker');
      expect(set).not.toContain('num');
    }
    expect(tradeColumns().find((c) => c.key === 'num')!.inlineFrom).toBe('sm');
  });
```

In `frontend/src/app/workspaces/dashboard/dashboard.helpers.spec.ts` add (import `COMPACT_COLUMNS` and `FULL_COLUMNS`
from `'../trades/trades.columns'`, and `visibleForTab` from `'./dashboard.helpers'` if not yet imported):

```ts
describe('Dashboard default columns (v277 §2.4)', () => {
  it.each(['PENDING', 'ACTIVE', 'PARTIAL', 'CLOSED', 'CANCELLED'])('the %s tab leads with the symbol and has no # column', (tab) => {
    for (const base of [COMPACT_COLUMNS, FULL_COLUMNS]) {
      const shown = visibleForTab(tab, [...base]);
      expect(shown[0]).toBe('ticker');
      expect(shown).not.toContain('num');
    }
  });
});
```

In `frontend/src/app/workspaces/trades/trades.spec.ts`:

- The test "keeps the # link pointing at the trade page, and a click on it opens no drawer" is renamed
  "keeps the ticker link pointing at the trade page, and a click on it opens no drawer", and its query becomes
  `el.querySelector('tbody td.pin sb-row-link a') as HTMLAnchorElement` (the rest unchanged).
- Add, in `describe('Trades — leg rows (v194 B3)')`:

```ts
  it('puts the leg label and the partial icon in the ticker cell, on the ticker\'s line (v277 §2.4)', () => {
    const el = renderLegRows([row({ status: 'PARTIAL', banked_fraction: 0.5, leg_index: 1, leg_total: 2, leg_exit_reason: 'stop' })]);
    const pin = el.querySelector('tbody tr.row td.pin')!;
    expect(pin.querySelector('sb-row-link')!.textContent).toContain(row({}).ticker);
    expect(pin.querySelector('.leg sb-leg-name')).not.toBeNull();
    expect(pin.querySelector('sb-row-link .leg-icon')).not.toBeNull();
    expect(componentCss('app/workspaces/trades/trades.ts')).toMatch(/\.leg \{[^}]*display:\s*inline-flex/);
  });

  it('shows no # column by default: the symbol is the first column', () => {
    const el = renderLegRows([row({})]);
    const headers = [...el.querySelectorAll('thead th:not(.expander-cell)')].map((th) => th.textContent!.trim());
    expect(headers[0]).toMatch(/^Ticker/);
    expect(headers).not.toContain('#');
  });
```

In `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`, in `describe('Dashboard — explanations are hints, not titles (v194 A3)')` add:

```ts
  it('carries the row link, the partial icon and the hint in the ticker cell, the first column (v277 §2.4)', async () => {
    const row = tradeRow({ id: 'p9', status: 'PARTIAL', status_label: 'PARTIAL', banked_fraction: 0.5 });
    const el = await loadedWithRows([row]);
    const pin = el.querySelector('sb-positions-table tbody tr.row td.pin')!;
    expect(pin.querySelector('sb-row-link a')!.getAttribute('href')).toBe('/trades/p9');
    expect(pin.querySelector('sb-row-link')!.textContent).toContain('AAPL');
    expect(pin.querySelector('sb-row-link .leg-icon')).not.toBeNull();
    expect(pin.querySelector('sb-hint')).not.toBeNull();
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.columns.spec.ts --include src/app/workspaces/dashboard/dashboard.helpers.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: FAIL — the default lists still start with `num`; Trades' ticker cell has no link; the leg sits in the `#` cell.

- [ ] **Step 3: Reorder the defaults**

In `frontend/src/app/workspaces/trades/trades.columns.ts`, remove `'num',` from the top of `COMPACT_COLUMNS` and of
`FULL_COLUMNS` and move `'ticker',` to the top of both, so each reads `'ticker', 'status', 'confidence_level', …`
(the rest of each list in its current order). Add under the `COMPACT_COLUMNS` doc comment's first paragraph:

```ts
 * v277 §2.4: the symbol is the first column and carries the row link; the short id `num` is a picker column.
```

In `PHONE_RANK` change the lead to `const lead = ['ticker', 'status', 'pnl_pct', 'plan'];` and the
`PHONE_COMPACT_COLUMNS` comment's "status, ticker" wording to "ticker, status". Replace the comment above the `num`
column (:175-178) with:

```ts
    // v277 §2.4: optional, in the picker only. The ticker cell is the row's link (the keyboard route into a row,
    // since row clicks are mouse-only by design); this column is the short id. No fixed width: a 6-char id.
```

In `frontend/src/app/workspaces/dashboard/dashboard.helpers.ts`, in the `CLOSED_DROPS` comment, after
"so 'num' is a real, useful column again" add " -- optional since v277 §2.4, when the ticker cell took the link".

- [ ] **Step 4: Move the link, icons, hint and leg into the ticker cell**

In `frontend/src/app/workspaces/trades/trades.ts` replace the whole `<ng-template #numCell let-row>…</ng-template>`
(:504-524) with:

```html
      <!-- v277 §2.4: the symbol is the first column and the row's link, the keyboard route into a row (row clicks are
           mouse-only by design). The partial and trailing icons, the open-share hint and the leg label (v194 B3: a
           leg row says which part it is; the hint sits outside the link, a button cannot nest in an anchor) moved
           here from the short id, which is a picker column now. -->
      <ng-template #tickerCell let-row>
        <sb-row-link [link]="['/trades', row.id]">
          {{ row.ticker }}
          @if (partialOpenTitle(row)) {
            <sb-icon name="partial" class="leg-icon" />
          }
          @if (row.bar_kind === 'trailing') {
            <sb-icon name="trailing" class="leg-icon" title="Trailing stop" />
          }
        </sb-row-link>
        @if (partialOpenTitle(row); as openTitle) {
          <sb-hint [text]="openTitle" label="About this partial position" align="left" />
        }
        @if (legLabel(row); as leg) {
          <span class="leg"><sb-leg-name [label]="leg" [help]="legHelp(row)" /></span>
        }
      </ng-template>

      <ng-template #numCell let-row>
        <sb-row-link [link]="['/trades', row.id]">{{ shortId(row) }}</sb-row-link>
      </ng-template>
```

Below `private readonly numCell = …` (:922) add
`private readonly tickerCell = viewChild.required<TemplateRef<unknown>>('tickerCell');`, and in `allColumns`'s
`cells` map add `ticker: this.tickerCell(),` after `num: this.numCell(),`.

In `frontend/src/app/workspaces/dashboard/dashboard.ts` replace the `#numCell` template (:483-501) and the
`#tickerCell` template with its comment (:503-507) by:

```html
    <!-- v277 §2.4: the symbol is the first column and the row's link (row activation is mouse-only by the table's
         design, so this anchor is the keyboard route into a position). The partial and trailing icons, the
         open-share hint and the leg label (v194 B3) moved here from the short id, a picker column now. -->
    <ng-template #tickerCell let-row>
      <sb-row-link [link]="['/trades', row.id]">
        {{ row.ticker }}
        @if (partialOpenTitle(row)) {
          <sb-icon name="partial" class="leg-icon" />
        }
        @if (row.bar_kind === 'trailing') {
          <sb-icon name="trailing" class="leg-icon" title="Trailing stop" />
        }
      </sb-row-link>
      @if (partialOpenTitle(row); as openTitle) {
        <sb-hint [text]="openTitle" label="About this partial position" align="left" />
      }
      @if (legLabel(row); as leg) {
        <span class="leg"><sb-leg-name [label]="leg" [help]="legHelp(row)" /></span>
      }
    </ng-template>

    <!-- row.id IS the plan id (dashboard.py's _row_from_plan); shortId trims it for the optional # column. -->
    <ng-template #numCell let-row>
      <sb-row-link [link]="['/trades', row.id]">{{ shortId(row) }}</sb-row-link>
    </ng-template>
```

In both `frontend/src/app/workspaces/trades/trades.component.scss` (:118) and
`frontend/src/app/workspaces/dashboard/dashboard.component.scss` (:103) the `.leg` rule becomes:

```scss
/* v277 §2.4: beside the ticker, on the row's one line (it sat on its own line under the short id). */
.leg {
  display: inline-flex;
  align-items: center;
  gap: var(--space-4);
  margin-left: var(--space-6);
  color: var(--text-muted);
  font-size: var(--text-chip);
  white-space: nowrap;
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.columns.spec.ts --include src/app/workspaces/dashboard/dashboard.helpers.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS (the v194 B3 leg tests and the v194 A3 hint tests still find `.leg`, `sb-leg-name`, `.leg-icon` and
the open-share hint, now in the ticker cell).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/trades/trades.columns.ts frontend/src/app/workspaces/trades/trades.columns.spec.ts frontend/src/app/workspaces/dashboard/dashboard.helpers.ts frontend/src/app/workspaces/dashboard/dashboard.helpers.spec.ts frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.component.scss frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.component.scss frontend/src/app/workspaces/dashboard/dashboard.spec.ts
git commit -m "feat(tables): the symbol is the first column and the row link; # becomes optional (v277 V277-36)"
```

### Task V277-36b: One line per row from 640, figures right, stop and target printed

**Model:** sonnet — one container rule and a set of pins over column declarations that already hold; the judgement is in naming which columns are figures.

**Files:**
- Modify: `frontend/src/app/ui/data-table/data-table.component.scss` (a new `@container table (min-width: 640px)` rule; the wrapping comment :70-84)
- Modify: `frontend/src/app/ui/data-table/data-table.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.columns.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.spec.ts`

**Interfaces:**
- Consumes (V277-36): `COMPACT_COLUMNS`, `FULL_COLUMNS`, `PHONE_COMPACT_COLUMNS` (ticker first, no `num`).
- Produces (V277-37 builds on it): from a 640px container every `tbody tr.row > td` is `white-space: nowrap`, so a
  column set wider than the table scrolls inside `.scroller` instead of wrapping rows. Below 640 the phone form (compact
  cards, or v80's pinned table for a table without compact slots) is unchanged.
- Unchanged, and pinned here: `.num` (header and cell) right-aligned, `th, td` left-aligned, `.num.sort, th.num .sort`
  justified to the end, `.compact-cell.num` right-aligned; the `plan` column keeps `inlineFrom: 'xs'` with its compact
  slot `{ line: 2, order: 1 }`, so `sb-plan-cell`'s `.target` and `.stop` figures are in the row at 1024 and wider and on
  the phone card (correction 5: the Plan column's text, not a second copy).

The index ledger row for this work said `plan` `inlineFrom: 'md'`. Kept at `'xs'` instead: `'xs'` already prints the
plan from 1024 and on the phone card as §2.4 asks, and `'md'` would demote the stop into the row expansion on a
tablet, which `NEVER_COLLAPSED_COLUMNS` (v195 correction 8) and its tests forbid. `plan` is composite text (entry →
target / stop with percentages), so it stays left-aligned like other text; single figures are right-aligned.

The v177 trailing-runner Plan cell is two lines by design (`plan-cell.ts:21`: the original plan, then the trail); it is
a block inside one cell, not a wrapped row, and stays.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/data-table/data-table.spec.ts`, after `describe('DataTable row tints leave the insert tint visible (v256 §1)')`, add:

```ts
interface AlignRow { id: string; ticker: string; pnl: number }

@Component({
  imports: [DataTable],
  template: `<sb-data-table [rows]="rows" [columns]="columns" [visible]="visible" [rowKey]="key" viewportAt="md" [cardsAt]="false" />`,
})
class AlignHost {
  readonly rows: AlignRow[] = [{ id: 'a', ticker: 'AAPL', pnl: 4.2 }];
  readonly columns: ColumnDef<AlignRow>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true, sortable: true },
    { key: 'note', header: 'Note', value: () => 'text' },
  ];
  readonly visible = ['ticker', 'pnl', 'note'];
  readonly key = (row: AlignRow) => row.id;
}

describe('DataTable rows and alignment (v277 §2.4)', () => {
  it('keeps every row on one line from a 640px container, and leaves the phone form below it alone', () => {
    expect(DATA_TABLE_CSS).toMatch(/@container table \(min-width: 640px\)\s*\{\s*tbody tr\.row > td\s*\{\s*white-space:\s*nowrap;\s*\}/);
    expect(DATA_TABLE_CSS).not.toMatch(/@container table \(max-width: 639px\)\s*\{[^@]*white-space:\s*nowrap/);
  });

  it('right-aligns figures and left-aligns text, headers included', () => {
    expect(tableRule('th, td')).toContain('text-align: left');
    expect(tableRule('.num')).toContain('text-align: right');
    expect(tableRule('.num.sort, th.num .sort')).toContain('justify-content: flex-end');
    expect(tableRule('.compact-cell.num')).toContain('text-align: right');
  });

  it('marks a numeric column\'s header and its cells alike, and no text column', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(AlignHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const numeric = (selector: string) => [...el.querySelectorAll(selector)].map((cell) => cell.classList.contains('num'));
    expect(numeric('thead th')).toEqual([false, true, false]);
    expect(numeric('tbody tr.row td')).toEqual([false, true, false]);
  });
});
```

(`Component`, `provideZonelessChangeDetection`, `TestBed`, `ColumnDef` and `DataTable` are already imported at the top
of the spec.)

In `frontend/src/app/workspaces/trades/trades.columns.spec.ts` add:

```ts
describe('Trades figures and the printed plan (v277 §2.4)', () => {
  const columns = tradeColumns();
  const def = (key: string) => columns.find((column) => column.key === key)!;
  /** Single figures: right-aligned in header and cell through `numeric`. */
  const FIGURES = ['now', 'pnl_pct', 'held', 'entry', 'stop_loss', 'target', 'risk_reward', 'r_multiple', 'shares',
    'position_value', 'realized_pnl_amount', 'exit_price', 'trigger_price', 'target2', 'follow_score'];
  /** Words, dates and composite cells: left-aligned. */
  const TEXT = ['ticker', 'num', 'status', 'direction', 'badge', 'plan', 'strategy', 'horizon', 'tier', 'origin', 'opened_at', 'closed_at'];

  it.each(FIGURES)('%s is a right-aligned figure', (key) => expect(def(key).numeric).toBe(true));
  it.each(TEXT)('%s is left-aligned text', (key) => expect(def(key).numeric).toBeFalsy());

  it('prints stop and target in the row from 1024 and on the phone card: the plan column', () => {
    const plan = def('plan');
    expect(isInline(plan.inlineFrom, 'md')).toBe(true);
    expect(isInline(plan.inlineFrom, 'xs')).toBe(true);
    expect(plan.compact).toEqual({ line: 2, order: 1 });
    for (const set of [COMPACT_COLUMNS, FULL_COLUMNS, PHONE_COMPACT_COLUMNS]) expect(set).toContain('plan');
  });
});
```

In `frontend/src/app/workspaces/trades/trades.spec.ts`, in `describe('Trades - price age and Refresh (v201)')`, add:

```ts
  it('prints the stop and the target as figures in the Plan column (v277 §2.4)', () => {
    const el = renderRows([row({ status: 'ACTIVE', entry: 100, target: 110, target1: 110, stop_loss: 96 })]);
    const plan = el.querySelector('tbody tr.row sb-plan-cell')!;
    expect(plan.querySelector('.target')!.textContent).toContain('110');
    expect(plan.querySelector('.stop')!.textContent).toContain('96');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/trades/trades.columns.spec.ts --include src/app/workspaces/trades/trades.spec.ts`
Expected: FAIL only on "keeps every row on one line from a 640px container" (no such rule yet); the alignment and
plan pins pass already and stay as the record that they hold.

- [ ] **Step 3: Write the rule**

In `frontend/src/app/ui/data-table/data-table.component.scss`, append to the comment that starts "Wrapping is the
default now" (:70-84):

```scss
/* v277 §2.4 overrides that from a 640px container: one line per row (the rule after `.num` below). A column set wider
 * than the table then scrolls inside .scroller with the symbol pinned (`:host(.scrolls) .pin`), never wraps a row.
 * Below 640 the phone form keeps wrapping. Headers still wrap. */
```

and directly after the `.num { … }` rule (:107-111) add:

```scss
@container table (min-width: 640px) {
  tbody tr.row > td {
    white-space: nowrap;
  }
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/trades/trades.columns.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/data-table/data-table.component.scss frontend/src/app/ui/data-table/data-table.spec.ts frontend/src/app/workspaces/trades/trades.columns.spec.ts frontend/src/app/workspaces/trades/trades.spec.ts
git commit -m "feat(tables): one line per row from 640, figure alignment and the printed plan pinned (v277 V277-36b)"
```

### Task V277-37: Wide tables scroll inside themselves with the symbol pinned; a selected row is a tint

**Model:** sonnet — one observed signal and a host class on the shared table, CSS rules moved from phone-only to any width, and a browser look at 1440; the shared component reaches every table.

**Files:**
- Modify: `frontend/src/app/ui/data-table/data-table.ts` (imports :2-15, `@Component` host, the `.scroller` div :160, a `scrolls` signal and its observer, exported `overflowsX`)
- Modify: `frontend/src/app/ui/data-table/data-table.component.scss` (new `:host(.scrolls)` pin rules beside the phone pin rules :277-305)
- Modify: `frontend/src/app/ui/data-table/data-table.spec.ts`
- Not modified (ledger row named them): `frontend/src/app/workspaces/trades/trades.columns.ts`,
  `frontend/src/app/workspaces/dashboard/positions-table.ts`. A declared `width` on an auto-layout `<table>` is a
  minimum: it cannot stop a default column from being clipped, only add width. The fit at 1440 is content (V277-36
  removed the `#` column with its leg text; V277-35b's ladder is a fixed 72px track) and is checked in Step 5.

**Interfaces:**
- Consumes (V277-36b): one line per row from a 640px container, so a wide column set overflows `.scroller` instead of
  wrapping. Consumes (V277-36): the symbol is the first default column and `pinKey()` (`data-table.ts:761`) picks it.
  Consumes (V277-36b): `AlignHost` in `data-table.spec.ts` (ticker, a numeric `pnl`, a text `note`).
- Produces: `export function overflowsX(box: { scrollWidth: number; clientWidth: number }): boolean` (true when
  `scrollWidth > clientWidth + 1`); `DataTable` host class `scrolls` while the table is wider than `.scroller`;
  `:host(.scrolls) .pin` sticky at `left: 0` on an opaque `--surface` at every width (the phone rules stay);
  `#scroller` template ref on `.scroller`. V277-41/46/48 edit the same files after this.
- Unchanged, and pinned: a selected row is `tbody tr.row.selected > td { background: var(--accent-soft) }` (a pinned
  cell layers it over `--surface`), with no edge, outline, border or shadow of its own, so V277-48's 3px cue edge and
  label stay distinguishable from it on the same row.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/data-table/data-table.spec.ts` add `overflowsX` to the `import { DataTable, SPINNER_DELAY_MS } from './data-table';`
line and `import { styleRules } from '../testing/style-rules';` below the `component-css` import. Then add after
`describe('DataTable rows and alignment (v277 §2.4)')` (V277-36b):

```ts
describe('DataTable wide tables (v277 §2.4)', () => {
  const observers: ResizeObserverCallback[] = [];

  beforeEach(() => {
    observers.length = 0;
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { observers.push(callback); }
      observe(): void {}
      disconnect(): void {}
    });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });
  afterEach(() => vi.unstubAllGlobals());

  /** jsdom lays nothing out: give the scroller its widths, then let the observer report a resize. */
  function mount(scrollWidth: number, clientWidth: number): HTMLElement {
    const fixture = TestBed.createComponent(AlignHost);
    fixture.detectChanges();
    const table = (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('sb-data-table')!;
    const scroller = table.querySelector<HTMLElement>('.scroller')!;
    Object.defineProperty(scroller, 'scrollWidth', { configurable: true, value: scrollWidth });
    Object.defineProperty(scroller, 'clientWidth', { configurable: true, value: clientWidth });
    for (const callback of observers) callback([], {} as ResizeObserver);
    fixture.detectChanges();
    return table;
  }

  it('overflowsX: wider than the box by more than a rounding pixel', () => {
    expect(overflowsX({ scrollWidth: 1302, clientWidth: 1300 })).toBe(true);
    expect(overflowsX({ scrollWidth: 1301, clientWidth: 1300 })).toBe(false);
    expect(overflowsX({ scrollWidth: 0, clientWidth: 0 })).toBe(false);
  });

  it('flags the host while the table is wider than its box, at a desktop width, and clears it when it fits', () => {
    expect(mount(2000, 1300).classList).toContain('scrolls');
    expect(mount(1300, 1300).classList).not.toContain('scrolls');
  });

  it('pins the symbol, header and cells, while the table scrolls at any width', () => {
    const table = mount(2000, 1300);
    expect(table.querySelector('thead th.pin')!.textContent!.trim()).toBe('Ticker');
    expect(table.querySelector('tbody tr.row td.pin')!.textContent).toContain('AAPL');
    const pin = tableRule(':host(.scrolls) .pin');
    for (const declaration of ['position: sticky', 'left: 0', 'z-index: 1', 'background: var(--surface)']) {
      expect(pin).toContain(declaration);
    }
    expect(tableRule(':host(.scrolls) thead th.pin')).toContain('z-index: 3');
    expect(tableRule(':host(.scrolls) .row:hover .pin')).toContain('background: var(--surface-raised)');
  });

  it('keeps the phone pin rules: below 640 the symbol pins whether or not the host scrolls', () => {
    expect(DATA_TABLE_CSS).toMatch(/@container table \(max-width: 639px\)\s*\{[\s\S]*?\.pin\s*\{[^}]*position:\s*sticky/);
    expect(tableRule('.phone .pin')).toContain('position: sticky');
  });

  it('draws a selected row as the accent tint only: no edge, outline, border or shadow of its own', () => {
    const selected = styleRules('data-table.css', DATA_TABLE_CSS).filter(({ selector }) => selector.includes('.selected'));
    expect(selected.length).toBeGreaterThan(0);
    for (const { selector, body } of selected) expect(body, selector).not.toMatch(/box-shadow|outline|border/);
    expect(tableRule('tbody tr.row.selected > td')).toContain('background: var(--accent-soft)');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts`
Expected: FAIL — `overflowsX` is not exported; the host never carries `scrolls`; no `:host(.scrolls) .pin` rule.
The selected-row and phone-pin tests pass already and stay as the record.

- [ ] **Step 3: Observe the overflow**

In `frontend/src/app/ui/data-table/data-table.ts`:

- Add `ElementRef`, `afterRenderEffect` and `viewChild` to the `@angular/core` import list.
- Below `const PIN_KEYS = ['ticker', 'symbol'];` (:53) add:

```ts
/** v277 §2.4: the table is wider than its scroller (one rounding pixel tolerated). */
export function overflowsX(box: { scrollWidth: number; clientWidth: number }): boolean {
  return box.scrollWidth > box.clientWidth + 1;
}
```

- In the `@Component({...})` metadata, after `imports: [...]`, add `host: { '[class.scrolls]': 'scrolls()' },`.
- The scroller div (:160) becomes `<div #scroller class="scroller" [attr.tabindex]="gridSelection() ? null : 0">`.
- Directly after the `pinKey` computed (:761-764) add:

```ts
  /**
   * v277 §2.4: true while the table is wider than its box. From 640px rows stay on one line (V277-36b), so a column
   * set wider than the table scrolls inside `.scroller`; the host class pins the symbol then, at any width, and no
   * default column is meant to need it at 1440. Observes the scroller (the page resized) and the table (columns
   * changed); jsdom reports zero widths, so it stays false there unless a test sets them.
   */
  protected readonly scrolls = signal(false);
  private readonly scrollerRef = viewChild<ElementRef<HTMLElement>>('scroller');

  /** Field initialiser, so it runs in the injection context beside the constructor at :543. */
  private readonly watchScroll = afterRenderEffect((onCleanup) => {
    const scroller = this.scrollerRef()?.nativeElement;
    if (!scroller) {
      this.scrolls.set(false);
      return;
    }
    const read = () => this.scrolls.set(overflowsX(scroller));
    read();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(read);
    observer.observe(scroller);
    const table = scroller.querySelector('table');
    if (table) observer.observe(table);
    onCleanup(() => observer.disconnect());
  });
```

- [ ] **Step 4: Pin while scrolling**

In `frontend/src/app/ui/data-table/data-table.component.scss`, directly above `.phone .pin {` (:277) add:

```scss
/* v277 §2.4: a table wider than its box scrolls inside .scroller at any width with the symbol pinned; the host
   carries .scrolls only while it overflows (data-table.ts `scrolls`). Opaque, so scrolled cells pass under it; a
   selected row's pinned cell layers the tint over it (the rule at the end of this file). No shadow here: the cue
   edge (§2.6) is a box-shadow on the first cell. */
:host(.scrolls) .pin {
  position: sticky;
  left: 0;
  z-index: 1;
  background: var(--surface);
}
:host(.scrolls) thead th.pin {
  z-index: 3;
}
:host(.scrolls) .row:hover .pin {
  background: var(--surface-raised);
}
```

The `.phone .pin` rules and the `@container table (max-width: 639px)` block stay: a phone-width table pins whether or
not it overflows.

- [ ] **Step 5: Run the tests, then look at 1440**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: PASS.

Then, with the local instance (`ng serve` at `http://localhost:1234` over the replica, as in `docs/claude/ui-design.md`
§ UI tasks) and the default column set on both tables (if the local account saved an arrangement, open the column
picker and press "Reset to default" first):

`node frontend/scripts/browse.mjs shots --base http://localhost:1234 --path /trades --path /dashboard --widths 1440 --clip sb-data-table`

Read these two clipped images only. Pass: on Trades the last default column ("Closed") and on the Dashboard's Open tab
the last one ("Opened") are whole, with no horizontal scrollbar under either table; the row actions are reachable.
If a default column is cut, stop and report `BLOCKED:` with the route, the cut column and the cell content that
widened the table: the fix (a shorter cell, or a column leaving the default set) is a product call, not this task's.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/data-table/data-table.ts frontend/src/app/ui/data-table/data-table.component.scss frontend/src/app/ui/data-table/data-table.spec.ts
git commit -m "feat(tables): a wide table scrolls inside itself with the symbol pinned at any width (v277 V277-37)"
```

