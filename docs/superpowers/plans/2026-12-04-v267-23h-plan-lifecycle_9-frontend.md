# v267 — 23h plan lifecycle, part 9: frontend (V267-28..V267-30c; V267-31 in part 9b)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them, and the index's `## Handoff`
decisions are fixed. This part is the admin UI half of spec § 3, § 4 and § 8:
the header `MarketChip` reads v266's `phase` so the overnight session no longer
says MARKET CLOSED (V267-28); the trade page's Plan card shows the order line
and the cancel-by time from the trades row instead of "fills at the open"
(V267-29, Handoff 13); a new Insights tab "23h vs RTH" draws the live book
against its RTH counterfactual from V267-27's route (V267-30, Handoff 10 for
the tab list); the Risk page shows the heat the issuer enforces, resting plans
included, and lets the admin clear the extended-hours brake (V267-31,
Handoff 2 and 11). This file would pass 1500 lines with the Risk page, so
V267-31 and V267-31b live in part 9b,
[`_9b-frontend-risk.md`](2026-12-04-v267-23h-plan-lifecycle_9b-frontend-risk.md).

**Shared rules for every task here:**

- Frontend commands run in `frontend/`: `cd frontend && npx ng test --watch=false --include <spec>`
  (`testrun.py` has no frontend mode).
- Three widths (`docs/claude/ui-design.md`): phone < 640, tablet 640-1023,
  desktop >= 1024. Each task ends with the layout audit exiting 0 at 390, 768
  and 1440 against a local build: `/replicate-prod-db`, `cd frontend && npm run build`,
  copy `frontend/dist/.../browser` over `static/app` (the layout audit reads the
  served bundle; a stale copy audits yesterday's page), `python admin_ui.py`,
  `node frontend/scripts/browse.mjs login --base http://localhost:1234`, then
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234`. At most
  4 clipped screenshots per task (`browse.mjs shots --clip <selector>`).
- Every new payload field on a model is **optional** (`?`): specs build full
  literals of `Risk`, `TradeRow` and `MarketStatus`, and an older server omits
  the key.
- Before the commit: `grep -P "\x08" <every touched file>` prints nothing (a
  typed `\b` can land as byte 0x08 and make a regex test vacuous).
- v266 merged first: `MarketPhase` and `MarketStatus.phase?` come from V266-18
  (`frontend/src/app/api/models.ts`). Check `git grep -n "export type MarketPhase" frontend/src/app/api/models.ts`
  hits before V267-28 starts; if not, stop.

# Phase: Frontend

### Task V267-28: MarketChip and `marketClosed` on the phase

**Model:** sonnet — one pure label table and a predicate on a v266 field, with existing no-phase behaviour pinned; no layout change.

Spec § 8: the header `MarketChip` reads the three-state `session`, which the
server sets to `closed` for the whole 20:00-04:00 New York night, so it says
MARKET CLOSED while the overnight session trades. It moves to v266's `phase`.
With `phase` present the chip names it: `overnight` → OVERNIGHT, `premarket`
→ PRE-MARKET, `afterhours` → AFTER HOURS, `pause` → MARKET PAUSE, `closed` →
MARKET CLOSED, `regular` → nothing. Without `phase` (an older server, and the
literals in `dashboard.spec.ts:1603` and `trades.spec.ts:1199`) today's rule
stays byte-identical: anything but `regular` reads MARKET CLOSED. An unknown
phase string falls back to the same session rule.

`marketClosed(status)` (`ui/attention/attention.ts:103`) is true only when
nothing trades: with `phase` present, `closed` or `pause`; without it, today's
`session !== 'regular'`. Its only callers are `MarketChip` and
`attention.spec.ts`; `staleCue` (:140) keeps reading `session` directly
(a stale chip only during regular hours) and is not touched.

Three widths: the chip is one nowrap muted span inside panel headers
(`market-chip.component.scss`, unchanged). No new label is longer than
`MARKET CLOSED` (13 characters), which already fits every header at 390, 768
and 1440; a spec pins the lengths so a later label cannot outgrow it.

**Files:**
- Modify: `frontend/src/app/ui/attention/attention.ts` (`marketClosed` :103-105)
- Modify: `frontend/src/app/ui/attention/market-chip.ts` (template, new `MARKET_CHIP_TEXT`, `marketChipText`)
- Test: `frontend/src/app/ui/attention/market-chip.spec.ts` (status helper gains `phase`; new cases)
- Test: `frontend/src/app/ui/attention/attention.spec.ts` (:19-20 `market` helper gains `phase`; :127-130 case extended)

**Interfaces:**
- Consumes: V266-18 `export type MarketPhase = 'overnight' | 'premarket' | 'regular' | 'afterhours' | 'pause' | 'closed'`, `MarketStatus.phase?: MarketPhase` (`frontend/src/app/api/models.ts`).
- Produces:
  - `marketClosed(status: MarketStatus | null): boolean` — phase present: `phase === 'closed' || phase === 'pause'`; else `session !== 'regular'`; `null` → false.
  - `MARKET_CHIP_TEXT: Readonly<Record<MarketPhase, string | null>>` and `marketChipText(status: MarketStatus | null): string | null` in `market-chip.ts`.

- [ ] **Step 1: Write the failing tests**

Replace the `status` helper and the first `it` of `frontend/src/app/ui/attention/market-chip.spec.ts`, and add the new cases (the two CSS cases stay as they are):

```typescript
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketPhase, MarketStatus } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { componentCss, ruleBody } from '../testing/component-css';
import { MARKET_CHIP_TEXT, MarketChip, marketChipText } from './market-chip';

const status = (session: MarketStatus['session'], phase?: MarketPhase): MarketStatus =>
  ({ session, ...(phase ? { phase } : {}), last_close_at: null, stale_price_s: 180,
     heartbeat: { beat_at: null, cadence_s: 15, stalled: false } });

function mountChip() {
  const live = new FakeLiveValues();
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: LiveValuesStore, useValue: live }] });
  const fixture = TestBed.createComponent(MarketChip);
  const text = () => {
    fixture.detectChanges();
    return (fixture.nativeElement as HTMLElement).querySelector('.market-chip')?.textContent?.trim() ?? null;
  };
  return { live, text };
}

describe('sb-market-chip (spec v253 D6)', () => {
  it('says MARKET CLOSED while closed or in extended hours, nothing when open or unknown', () => {
    const { live, text } = mountChip();
    expect(text()).toBeNull();
    live.status.set(status('closed'));
    expect(text()).toBe('MARKET CLOSED');
    live.status.set(status('extended'));
    expect(text()).toBe('MARKET CLOSED');
    live.status.set(status('regular'));
    expect(text()).toBeNull();
  });

  it('stays on one line in muted text, and never glows', () => {
    const body = ruleBody(componentCss('app/ui/attention/market-chip.ts'), '.market-chip');
    expect(body).toContain('white-space: nowrap');
    expect(body).toContain('color: var(--text-muted)');
    expect(body).not.toMatch(/box-shadow|animation/);
  });

  it('is no box of its own, so an empty chip is not a zero-height flex item that sets the header baseline', () => {
    expect(ruleBody(componentCss('app/ui/attention/market-chip.ts'), ':host')).toContain('display: contents');
  });
});

describe('sb-market-chip on the v266 phase (v267 spec § 8)', () => {
  it.each([
    ['closed', 'overnight', 'OVERNIGHT'],
    ['closed', 'pause', 'MARKET PAUSE'],
    ['closed', 'closed', 'MARKET CLOSED'],
    ['extended', 'premarket', 'PRE-MARKET'],
    ['extended', 'afterhours', 'AFTER HOURS'],
  ] as const)('session %s, phase %s reads %s', (session, phase, label) => {
    const { live, text } = mountChip();
    live.status.set(status(session, phase));
    expect(text()).toBe(label);
  });

  it('shows nothing in the regular phase', () => {
    const { live, text } = mountChip();
    live.status.set(status('regular', 'regular'));
    expect(text()).toBeNull();
  });

  it('lets the phase win over the session, so the overnight session is never MARKET CLOSED', () => {
    expect(marketChipText(status('closed', 'overnight'))).toBe('OVERNIGHT');
    expect(marketChipText(status('closed', 'overnight'))).not.toBe('MARKET CLOSED');
  });

  it('falls back to the session rule for an unknown phase and for no status', () => {
    expect(marketChipText(status('closed', 'lunch' as unknown as MarketPhase))).toBe('MARKET CLOSED');
    expect(marketChipText(status('regular', 'lunch' as unknown as MarketPhase))).toBeNull();
    expect(marketChipText(null)).toBeNull();
  });

  it('never prints a label longer than MARKET CLOSED, so every header that fits it fits the night', () => {
    const labels = Object.values(MARKET_CHIP_TEXT).filter((label): label is string => label !== null);
    expect(labels).toHaveLength(5);
    for (const label of labels) expect(label.length).toBeLessThanOrEqual('MARKET CLOSED'.length);
  });
});
```

In `frontend/src/app/ui/attention/attention.spec.ts`, change the `market` helper (:19-20) and extend the case at :127-130:

```typescript
const market = (session: MarketStatus['session'], stale_price_s: number | null = 180, phase?: MarketPhase): MarketStatus =>
  ({ session, ...(phase ? { phase } : {}), last_close_at: null, stale_price_s,
     heartbeat: { beat_at: null, cadence_s: 15, stalled: false } });
```

(import `MarketPhase` beside `MarketStatus` at :3), and below the existing `it('never shows while closed, …')`:

```typescript
  it('reads closed from the phase when the server sends one: only closed and the pause (v267)', () => {
    const at = (phase: MarketPhase, session: MarketStatus['session'] = 'closed') => marketClosed(market(session, 180, phase));
    expect([at('closed'), at('pause'), at('overnight'), at('premarket', 'extended'), at('afterhours', 'extended'),
      at('regular', 'regular')]).toEqual([true, true, false, false, false, false]);
    expect(marketClosed(market('closed', 180, 'lunch' as unknown as MarketPhase))).toBe(true);
  });

  it('keeps the stale cue on the session, whatever the phase says (v267)', () => {
    expect(stale({ price_as_of: ago(9999) }, market('closed', 180, 'overnight'))).toBeNull();
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/ui/attention/market-chip.spec.ts --include src/app/ui/attention/attention.spec.ts`
Expected: FAIL — the build reports `Module '"./market-chip"' has no exported member 'MARKET_CHIP_TEXT'` (and `marketChipText`); once those exist, the phase cases fail with `expected 'MARKET CLOSED' to be 'OVERNIGHT'` and `marketClosed` returns `true` for `overnight`.

- [ ] **Step 3: Implement `marketClosed` on the phase**

In `frontend/src/app/ui/attention/attention.ts`, replace :103-105:

```typescript
/** Nothing trades (v267 spec § 8). With the v266 phase present: the
 *  weekend/holiday close and the 20:00-21:00 pause only; the overnight,
 *  pre-market and after-hours sessions trade. Without it (an older server)
 *  the v253 rule: anything but the regular session reads closed. An unknown
 *  phase string falls back to that rule too. */
export function marketClosed(status: MarketStatus | null): boolean {
  if (status === null) return false;
  const phase = status.phase;
  if (phase && KNOWN_PHASES.has(phase)) return phase === 'closed' || phase === 'pause';
  return status.session !== 'regular';
}
```

and above it (after `EPS`):

```typescript
const KNOWN_PHASES: ReadonlySet<string> = new Set(['overnight', 'premarket', 'regular', 'afterhours', 'pause', 'closed']);
```

- [ ] **Step 4: Implement the chip label**

Replace `frontend/src/app/ui/attention/market-chip.ts`:

```typescript
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { MarketPhase, MarketStatus } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { marketClosed } from './attention';

/** v267 spec § 8: what the chip says in each v266 phase. None is longer than
 *  MARKET CLOSED, so a header that fits it fits every night label. */
export const MARKET_CHIP_TEXT: Readonly<Record<MarketPhase, string | null>> = {
  overnight: 'OVERNIGHT', premarket: 'PRE-MARKET', regular: null, afterhours: 'AFTER HOURS',
  pause: 'MARKET PAUSE', closed: 'MARKET CLOSED',
};

/** The phase when the server sends a known one; otherwise the v253 rule
 *  (`marketClosed` on the session): MARKET CLOSED outside the regular session. */
export function marketChipText(status: MarketStatus | null): string | null {
  const phase = status?.phase;
  if (phase && phase in MARKET_CHIP_TEXT) return MARKET_CHIP_TEXT[phase];
  return marketClosed(status) ? 'MARKET CLOSED' : null;
}

/** Spec v253 D6: one market chip in a panel header instead of dimming every
 *  row; the session is the server's. v267: it names the v266 phase, so the
 *  overnight session reads OVERNIGHT, not MARKET CLOSED. */
@Component({
  selector: 'sb-market-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (label(); as text) {<span class="market-chip">{{ text }}</span>}`,
  styleUrl: './market-chip.component.scss',
})
export class MarketChip {
  private readonly live = inject(LiveValuesStore);
  protected readonly label = computed(() => marketChipText(this.live.status()));
}
```

`phase in MARKET_CHIP_TEXT` guards the unknown-string case (`'lunch'` is not a key, so it falls to the session rule); a known phase whose value is `null` (`regular`) returns `null`.

- [ ] **Step 5: Run the tests to verify they pass, and the callers' specs**

Run: `cd frontend && npx ng test --watch=false --include src/app/ui/attention/market-chip.spec.ts --include src/app/ui/attention/attention.spec.ts`
Expected: all pass, `0 failed`.
Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts`
Expected: all pass (their literals carry no `phase`, so they still read MARKET CLOSED).

- [ ] **Step 6: Byte check and the three widths**

Run: `grep -P "\x08" frontend/src/app/ui/attention/attention.ts frontend/src/app/ui/attention/attention.spec.ts frontend/src/app/ui/attention/market-chip.ts frontend/src/app/ui/attention/market-chip.spec.ts`
Expected: no output.

Run the layout audit (part header: local build, `static/app` refreshed, logged in):
`node frontend/scripts/layout-audit.mjs --base http://localhost:1234`
Expected: exit 0 at 390, 768 and 1440. The chip shows whatever phase is live at run time; the length spec covers the others. One clipped shot at the narrowest width:
`node frontend/scripts/browse.mjs shots --path /dashboard --widths 390 --clip "sb-market-chip"` — exits 0 when the chip renders (outside regular hours) and shows the label on one line; inside regular hours it exits 1 naming the selector, which is the expected empty chip.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/attention/attention.ts frontend/src/app/ui/attention/attention.spec.ts frontend/src/app/ui/attention/market-chip.ts frontend/src/app/ui/attention/market-chip.spec.ts
git commit -m "feat(v267): market chip names the v266 phase; overnight is no longer MARKET CLOSED (V267-28)"
```

### Task V267-29: Plan card and trade detail show the order line

**Model:** sonnet — a typed row field, two pure formatting helpers and one template block on an existing card; the copy is fixed by V267-22.

Spec § 4 and § 8: the Plan card on the trade page (`/trades/<id>` and
`/plans/<id>`, Overview tab) shows the order line and the cancel-by time
instead of "A gap through the trigger fills at the open, not at entry."
(`plan-card.ts` `GAP_NOTE`), which is wrong for a plan resting 23h (a limit
fills at the limit, or at the first better print after a gap). Handoff 13:
the order line rides the trades row (`api_v1/trades.py::_row_from_plan`,
V267-22) as `order_line` = `order_line_doc(plan)`, a dict with `entry`,
`stop`, `target`, `mode`, `cancel_by` (ISO string or null) and
`earnings_note` (always null on page loads: the row never fetches earnings);
legacy (trade-log) rows carry `null`.

The card's levels table already shows entry, stop and target, so the order
line adds the two lines the table cannot say, in V267-22's words:

1. the mode — `extended-hours / 23h eligible`, `regular hours only` or
   `market-on-open: fills at the 09:30 auction` — followed, for `ext` and
   `rth`, by ` · cancel by <Ddd> <HH:MM> ET <YYYY-MM-DD>` when `cancel_by` is
   not null (New York wall time, as the Discord line prints it:
   `cancel by Wed 20:00 ET 2026-12-09`);
2. the earnings note, when one is present.

A row with an order line shows these lines and **no** gap note; a row without
one (legacy rows, an older server) shows the gap note exactly as today. The
`Trigger` level row keeps its rule (`gapNoteApplies`), untouched.

Three widths: the lines are `<p>` text in the card's existing flow
(`plan-card.component.scss` `p` rule, `:host { overflow-wrap: anywhere }`),
so they wrap on a phone and sit on one line on a tablet and desktop. The
Overview grid (`--areas-1/2/3`) is not touched.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (new `OrderMode`, `OrderLine` above `TradeRow` :155; `TradeRow` gains `order_line?` after `trigger_price` :253)
- Modify: `frontend/src/app/workspaces/trades/trade-figures.ts` (new `ORDER_MODE_TEXT`, `cancelByText`, `orderLineRows`)
- Modify: `frontend/src/app/workspaces/trades/plan-card.ts` (`PlanFigures.orderLine`, new `orderNotes`, template, `gap` computed)
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts` (`planFigures` :521-531)
- Test: `frontend/src/app/workspaces/trades/trade-figures.spec.ts`, `plan-card.spec.ts`, `trade-detail.spec.ts`

**Interfaces:**
- Consumes: V267-22 trades row key `order_line: {entry: number, stop: number, target: number, mode: "ext"|"rth"|"moo", cancel_by: str|None, earnings_note: str|None} | None` on `/api/v1/trades` and `/api/v1/trades/<id>` rows.
- Produces:
  - `export type OrderMode = 'ext' | 'rth' | 'moo'`; `export interface OrderLine { entry: number; stop: number; target: number; mode: OrderMode; cancel_by: string | null; earnings_note: string | null }`; `TradeRow.order_line?: OrderLine | null` (`models.ts`).
  - `ORDER_MODE_TEXT: Readonly<Record<OrderMode, string>>`, `cancelByText(iso: string | null): string | null`, `orderLineRows(line: OrderLine): string[]` (`trade-figures.ts`).
  - `PlanFigures.orderLine: OrderLine | null`; `orderNotes(f: PlanFigures): string[]` (`plan-card.ts`).

- [ ] **Step 1: Write the failing helper tests**

Append to `frontend/src/app/workspaces/trades/trade-figures.spec.ts` (add `cancelByText`, `orderLineRows` to the import from `./trade-figures` and `import type { OrderLine } from '../../api/models';`):

```typescript
describe('order line (v267 spec § 4)', () => {
  const line = (over: Partial<OrderLine> = {}): OrderLine => ({
    entry: 100, stop: 95, target: 110, mode: 'ext', cancel_by: '2026-12-09T20:00:00-05:00', earnings_note: null, ...over,
  });

  it.each([
    ['2026-12-09T20:00:00-05:00', 'Wed 20:00 ET 2026-12-09'],
    ['2026-12-10T01:00:00Z', 'Wed 20:00 ET 2026-12-09'],          // the same instant written in UTC
    ['2026-07-08T20:00:00-04:00', 'Wed 20:00 ET 2026-07-08'],     // daylight time
    ['2026-12-08T16:00:00-05:00', 'Tue 16:00 ET 2026-12-08'],     // the rth model's close
  ])('writes %s as New York wall time: %s', (iso, text) => {
    expect(cancelByText(iso)).toBe(text);
  });

  it('reads a missing or unparseable time as none', () => {
    expect(cancelByText(null)).toBeNull();
    expect(cancelByText('not a date')).toBeNull();
  });

  it('says the mode and the cancel time on one line', () => {
    expect(orderLineRows(line())).toEqual(['extended-hours / 23h eligible · cancel by Wed 20:00 ET 2026-12-09']);
    expect(orderLineRows(line({ mode: 'rth' }))).toEqual(['regular hours only · cancel by Wed 20:00 ET 2026-12-09']);
  });

  it('drops the cancel clause when there is no cancel time, and for market-on-open always', () => {
    expect(orderLineRows(line({ cancel_by: null }))).toEqual(['extended-hours / 23h eligible']);
    expect(orderLineRows(line({ mode: 'moo' }))).toEqual(['market-on-open: fills at the 09:30 auction']);
  });

  it('adds the earnings note as its own line', () => {
    const note = 'entry order rests through earnings 2026-12-08 after close';
    expect(orderLineRows(line({ earnings_note: note }))).toEqual(
      ['extended-hours / 23h eligible · cancel by Wed 20:00 ET 2026-12-09', note]);
  });

  it('prints an unknown mode as sent rather than nothing', () => {
    expect(orderLineRows(line({ mode: 'gtc' as unknown as OrderLine['mode'], cancel_by: null }))).toEqual(['gtc']);
  });
});
```

- [ ] **Step 2: Write the failing card and page tests**

In `frontend/src/app/workspaces/trades/plan-card.spec.ts`: add `orderLine: null` to `base` (`PlanFigures` gains a required field), import `orderNotes`, and append inside `describe('PlanCard', …)`:

```typescript
  const EXT = { entry: 101, stop: 95, target: 110, mode: 'ext' as const,
    cancel_by: '2026-12-09T20:00:00-05:00', earnings_note: null };

  it('shows the order line instead of the gap note when the row carries one (v267)', () => {
    const f = TestBed.createComponent(PlanCard);
    f.componentRef.setInput('figures', { ...base, status: 'PENDING', orderLine: EXT }); f.detectChanges();
    const el: HTMLElement = f.nativeElement;
    const lines = [...el.querySelectorAll('[data-testid="order-line"] p')].map((p) => p.textContent?.trim());
    expect(lines).toEqual(['extended-hours / 23h eligible · cancel by Wed 20:00 ET 2026-12-09']);
    expect(el.querySelector('.gap-line')).toBeNull();
    expect(el.querySelector('[data-level="Trigger"]')).not.toBeNull();     // the levels table is unchanged
  });

  it('keeps the gap note and draws no order line for a legacy row', () => {
    const f = TestBed.createComponent(PlanCard);
    f.componentRef.setInput('figures', base); f.detectChanges();
    const el: HTMLElement = f.nativeElement;
    expect(el.querySelector('[data-testid="order-line"]')).toBeNull();
    expect(el.querySelector('.gap-line')?.textContent).toContain('A gap through the trigger fills at the open, not at entry.');
  });

  it('lists the market-on-open note and an earnings note line by line', () => {
    const note = 'entry order rests through earnings 2026-12-08 before open';
    expect(orderNotes({ ...base, orderLine: { ...EXT, mode: 'moo', earnings_note: note } }))
      .toEqual(['market-on-open: fills at the 09:30 auction', note]);
    expect(orderNotes(base)).toEqual([]);
  });
```

In `frontend/src/app/workspaces/trades/trade-detail.spec.ts`, inside `describe('TradeDetail — the shared Why components (v151)', …)` after the test `'omits a working stop change when an ACTIVE row has equal original and working stops'`:

```typescript
  it('shows the row order line with its cancel-by time on the Plan card (v267)', () => {
    const el = mount('overview', DETAIL, 'PENDING', { order_line: {
      entry: 100, stop: 95, target: 110, mode: 'ext', cancel_by: '2026-12-09T20:00:00-05:00', earnings_note: null,
    } });
    const plan = el.querySelector('sb-trade-plan-card')!;
    expect(plan.querySelector('[data-testid="order-line"]')?.textContent)
      .toContain('extended-hours / 23h eligible · cancel by Wed 20:00 ET 2026-12-09');
    expect(plan.querySelector('.gap-line')).toBeNull();
  });

  it('draws no order line when the row has none', () => {
    const el = mount('overview', DETAIL, 'PENDING', { order_line: null });
    expect(el.querySelector('sb-trade-plan-card [data-testid="order-line"]')).toBeNull();
  });
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/trades/trade-figures.spec.ts --include src/app/workspaces/trades/plan-card.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts`
Expected: FAIL — the build reports `has no exported member 'cancelByText'` / `'orderLineRows'` / `'orderNotes'` and `'orderLine' does not exist in type 'PlanFigures'`.

- [ ] **Step 4: Add the model**

In `frontend/src/app/api/models.ts`, above `export interface TradeRow` (:155):

```typescript
/** v267 spec § 4: how the entry order rests (`swingbot/core/presentation/order_line.py::order_mode`). */
export type OrderMode = 'ext' | 'rth' | 'moo';

/** v267 V267-22: the order line of a plan row (`order_line_doc`). `cancel_by`
 *  is an ISO instant (20:00 New York under the 23x5 model), null when the
 *  entry is not resting; `earnings_note` is always null on page loads (the row
 *  never fetches earnings; the Discord alert carries it). */
export interface OrderLine {
  entry: number;
  stop: number;
  target: number;
  mode: OrderMode;
  cancel_by: string | null;
  earnings_note: string | null;
}
```

and in `TradeRow`, after `trigger_price: number | null;` (:253):

```typescript
  /** v267: the order line (Handoff 13). Null on a legacy row; absent from an
   *  older server, so optional. */
  order_line?: OrderLine | null;
```

- [ ] **Step 5: Add the helpers to `trade-figures.ts`**

Add `import type { OrderLine, OrderMode } from '../../api/models';` at the top, and append:

```typescript
/** v267 spec § 4: the words V267-22's Discord order line uses. */
export const ORDER_MODE_TEXT: Readonly<Record<OrderMode, string>> = {
  ext: 'extended-hours / 23h eligible',
  rth: 'regular hours only',
  moo: 'market-on-open: fills at the 09:30 auction',
};

const ET_PARTS = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', weekday: 'short', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

/** `Wed 20:00 ET 2026-12-09`: the cancel time in New York wall time, as the
 *  alert prints it. Null for no time or an unparseable one. */
export function cancelByText(iso: string | null): string | null {
  if (iso === null) return null;
  const at = Date.parse(iso);
  if (Number.isNaN(at)) return null;
  const part = Object.fromEntries(ET_PARTS.formatToParts(new Date(at)).map((p) => [p.type, p.value]));
  return `${part['weekday']} ${part['hour']}:${part['minute']} ET ${part['year']}-${part['month']}-${part['day']}`;
}

/** The lines the levels table cannot say: the mode with its cancel time, then
 *  the earnings note. Market-on-open has no resting entry, so no cancel time. */
export function orderLineRows(line: OrderLine): string[] {
  const mode = ORDER_MODE_TEXT[line.mode] ?? String(line.mode);
  const cancel = line.mode === 'moo' ? null : cancelByText(line.cancel_by);
  const rows = [cancel === null ? mode : `${mode} · cancel by ${cancel}`];
  if (line.earnings_note) rows.push(line.earnings_note);
  return rows;
}
```

- [ ] **Step 6: Draw it on the Plan card**

In `frontend/src/app/workspaces/trades/plan-card.ts`:
- import `OrderLine` (`import type { OrderLine } from '../../api/models';`) and `orderLineRows` from `./trade-figures`;
- `PlanFigures` gains `orderLine: OrderLine | null;` (last field);
- after `rrLine`:

```typescript
/** v267: the order line under the levels, or nothing for a row without one. */
export function orderNotes(f: PlanFigures): string[] {
  return f.orderLine ? orderLineRows(f.orderLine) : [];
}
```

- in the template, between `</div>` (end of `.table-scroll`) and the `resting()` line:

```html
      @if (orders().length) {
        <div class="order-line" data-testid="order-line">
          @for (line of orders(); track $index) { <p>{{ line }}</p> }
        </div>
      }
```

- in the class: `protected readonly orders = computed(() => orderNotes(this.figures()));` and the gap computed becomes
  `protected readonly gap = computed(() => this.figures().orderLine === null && gapNoteApplies(this.figures()));`
  (the order line replaces the "fills at the open" note; `gapNoteApplies` keeps deciding the `Trigger` row).

- [ ] **Step 7: Feed it from the trade page**

In `frontend/src/app/workspaces/trades/trade-detail.ts` `planFigures` (:521-531), add `orderLine: trade.order_line ?? null,` after `rewardPerShare: this.store.rewardPerShare(),`.

- [ ] **Step 8: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/trades/trade-figures.spec.ts --include src/app/workspaces/trades/plan-card.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts`
Expected: all pass, `0 failed`.
Run: `cd frontend && npx tsc -p tsconfig.app.json --noEmit`
Expected: no errors (every other `PlanFigures` builder is this one `planFigures`; `git grep -n "PlanFigures" frontend/src/app` lists only `plan-card.ts`, `trade-detail.ts` and the spec).

- [ ] **Step 9: Byte check and the three widths**

Run: `grep -P "\x08" frontend/src/app/api/models.ts frontend/src/app/workspaces/trades/trade-figures.ts frontend/src/app/workspaces/trades/trade-figures.spec.ts frontend/src/app/workspaces/trades/plan-card.ts frontend/src/app/workspaces/trades/plan-card.spec.ts frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts`
Expected: no output.

Run the layout audit (part header): `node frontend/scripts/layout-audit.mjs --base http://localhost:1234`
Expected: exit 0 at 390, 768 and 1440. Then pick a PENDING plan id from the local replica
(`/trades?status=PENDING` in the browser session, or the newest plan row) and take two clipped shots:
`node frontend/scripts/browse.mjs shots --path "/plans/<id>" --widths 390,1440 --clip "sb-trade-plan-card"`
Expected: the order line wraps inside the card at 390 with no horizontal scroll and sits on one line at 1440.
A replica with no v267 plan yet shows a legacy card (gap note, no order line), which is the expected state for old plans.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/workspaces/trades/trade-figures.ts frontend/src/app/workspaces/trades/trade-figures.spec.ts frontend/src/app/workspaces/trades/plan-card.ts frontend/src/app/workspaces/trades/plan-card.spec.ts frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts
git commit -m "feat(v267): plan card shows the order line and cancel-by time from the trades row (V267-29)"
```

### Task V267-30: Insights "23h vs RTH": model, client and store panel

**Model:** sonnet — one read-only payload typed and loaded through the analytics store's existing per-tab loader tables; no figure is computed client-side.

Spec § 8: a new Insights panel "23h vs RTH" shows the live book against its
RTH counterfactual on the same plans. Its data is V267-27's
`GET /api/v1/analytics/rth-cf` (`{summary, decisive, pending, sampled}`). This
task types the payload, adds the client call and makes `'rth-cf'` an analytics
tab in the store with its own panel state, error and retry, plus the fixtures
the component tests use. V267-30b builds the tab component and mounts it in
the Analytics shell, the tab strip and the command palette (Handoff 10: the
`analytics.spec.ts` tab list changes there).

The tab is **unscoped**: V267-27 takes no scope parameters (a filtered CI
would be a second, unregistered test), so the store never passes `s()` and a
scope set on another tab does not reach this request. `'rth-cf'` goes into
`ANALYTICS_TABS` directly before `'benchmark'`, which stays last
(`analytics.store.spec.ts:315` pins that).

`win_rate` arrives as a fraction (V267-26 `arm_summary`: wins / filled);
`dollars` is the sum of R at $100 per R (`FIXED_RISK_DOLLARS`); `max_dd_r` is a
positive depth. The types say so, so the component formats them right.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (new `RthCf*` types after `AnalyticsPartials`)
- Modify: `frontend/src/app/api/api-client.ts` (new `rthCf()` after `analyticsPartials` :361-363)
- Modify: `frontend/src/app/stores/analytics.store.ts` (`AnalyticsTab` :214, `ANALYTICS_TABS` :216-217, `PanelKey` :228-231, state ~:431 and initial ~:525, new `loadRthCf`/`resolveRthCf`, `RESOLVERS` :1016, `LOADERS` :1027, `reload` map :1061)
- Create: `frontend/src/app/workspaces/analytics/tabs/rth-cf.fixture.ts`
- Test: `frontend/src/app/stores/analytics.store.spec.ts` (new `describe` inside `describe('AnalyticsStore', …)`)

**Interfaces:**
- Consumes: V267-27 `GET /api/v1/analytics/rth-cf` → `{summary: {n, unpriced, live, cf, population: {n, live, cf}, by_fill_session, by_exit_session}, decisive: {n, n_required, eligible, seed, resamples, mean_diff, ci_low, ci_high, weeks, window, verdict}, pending, sampled}`; arms `{n, filled, exp_r, win_rate, dollars, worst_r, max_dd_r}`; session keys `overnight`, `premarket`, `regular`, `afterhours`, `unfilled`.
- Produces (V267-30b consumes):
  - models `RthCfArm`, `RthCfGroup`, `RthCfSession`, `RthCfSummary`, `RthCfDecisive`, `RthCfPayload`.
  - `ApiClient.rthCf(): Observable<RthCfPayload>`.
  - `AnalyticsTab` gains `'rth-cf'`; `PanelKey` gains `'rthCf'`; store signals `rthCf(): RthCfPayload | null`, `rthCfError(): string | null`; `reload('rthCf')`.
  - fixtures `RTH_CF_FIXTURE`, `RTH_CF_EMPTY`, `RTH_CF_DECIDED` (`tabs/rth-cf.fixture.ts`).

- [ ] **Step 1: Add the model and the client call**

In `frontend/src/app/api/models.ts`, after `AnalyticsPartials`:

```typescript
/* -- v267: the live book against its RTH counterfactual ---------------- */

/** One arm over a set of pairs (`swingbot/core/analytics/rth_pairs.py::arm_summary`).
 *  `win_rate` is a fraction of filled pairs; `dollars` the sum of R at $100
 *  per R; `max_dd_r` a positive depth. Null where nothing is filled. */
export interface RthCfArm {
  n: number; filled: number; exp_r: number | null; win_rate: number | null;
  dollars: number | null; worst_r: number | null; max_dd_r: number | null;
}
export interface RthCfGroup { n: number; live: RthCfArm; cf: RthCfArm }
export type RthCfSession = 'overnight' | 'premarket' | 'regular' | 'afterhours' | 'unfilled';
export interface RthCfSummary {
  n: number; unpriced: number; live: RthCfArm; cf: RthCfArm; population: RthCfGroup;
  by_fill_session: Partial<Record<RthCfSession, RthCfGroup>>;
  by_exit_session: Partial<Record<RthCfSession, RthCfGroup>>;
}
/** The pre-registered one-shot comparison (spec § 6): `pending` until
 *  `n_required` eligible pairs exist; `off` when the CI's upper end is below 0. */
export interface RthCfDecisive {
  n: number; n_required: number; eligible: number; seed: number; resamples: number;
  mean_diff: number | null; ci_low: number | null; ci_high: number | null; weeks: number | null;
  window: { first: string; last: string } | null; verdict: 'pending' | 'off' | 'stay';
}
export interface RthCfPayload { summary: RthCfSummary; decisive: RthCfDecisive; pending: number; sampled: number }
```

In `frontend/src/app/api/api-client.ts`, after `analyticsPartials` (add `RthCfPayload` to the models import):

```typescript
  /** v267: the 23h-vs-RTH comparison. Unscoped by design: the decisive test is
   *  registered over the whole v267 book (V267-27). */
  rthCf(): Observable<RthCfPayload> {
    return this.http.get<RthCfPayload>(`${this.base}/analytics/rth-cf`);
  }
```

- [ ] **Step 2: Write the fixture** `frontend/src/app/workspaces/analytics/tabs/rth-cf.fixture.ts`

```typescript
import { RthCfArm, RthCfDecisive, RthCfPayload } from '../../../api/models';

const arm = (over: Partial<RthCfArm> = {}): RthCfArm => ({
  n: 3, filled: 2, exp_r: 0.4 / 3, win_rate: 0.5, dollars: 40, worst_r: -1.6, max_dd_r: 1.6, ...over,
});
const NONE: RthCfArm = { n: 0, filled: 0, exp_r: null, win_rate: null, dollars: 0, worst_r: null, max_dd_r: null };
const PENDING: RthCfDecisive = {
  n: 1, n_required: 100, eligible: 1, seed: 42, resamples: 10_000, mean_diff: null,
  ci_low: null, ci_high: null, weeks: null, window: null, verdict: 'pending',
};
const ONE = (live: Partial<RthCfArm>, cf: Partial<RthCfArm>) =>
  ({ n: 1, live: arm({ n: 1, ...live }), cf: arm({ n: 1, ...cf }) });

/** Three complete pairs (V267-26's arm test), one filled overnight. The
 *  session splits arrive out of trading-day order on purpose. */
export const RTH_CF_FIXTURE: RthCfPayload = {
  summary: {
    n: 3, unpriced: 1,
    live: arm(),
    cf: arm({ filled: 3, exp_r: 0.73 / 3, win_rate: 2 / 3, dollars: 73, worst_r: -1.07, max_dd_r: 1.07 }),
    population: { n: 2, live: arm({ n: 2, filled: 1, exp_r: -0.8, win_rate: 0, dollars: -160 }),
                  cf: arm({ n: 2, filled: 2, exp_r: -0.235, win_rate: 0.5, dollars: -47, worst_r: -1.07, max_dd_r: 1.07 }) },
    by_fill_session: {
      unfilled: ONE({ filled: 0, exp_r: 0, win_rate: null, dollars: 0, worst_r: null, max_dd_r: null },
                    { filled: 1, exp_r: 0.6, win_rate: 1, dollars: 60, worst_r: 0.6, max_dd_r: 0 }),
      regular: ONE({ filled: 1, exp_r: 2, win_rate: 1, dollars: 200, worst_r: 2, max_dd_r: 0 },
                   { filled: 1, exp_r: 1.2, win_rate: 1, dollars: 120, worst_r: 1.2, max_dd_r: 0 }),
      overnight: ONE({ filled: 1, exp_r: -1.6, win_rate: 0, dollars: -160 },
                     { filled: 1, exp_r: -1.07, win_rate: 0, dollars: -107, worst_r: -1.07, max_dd_r: 1.07 }),
    },
    by_exit_session: {},
  },
  decisive: PENDING,
  pending: 1, sampled: 0,
};

/** Before the first counterfactual closes: the tab's empty state. */
export const RTH_CF_EMPTY: RthCfPayload = {
  summary: { n: 0, unpriced: 0, live: NONE, cf: NONE, population: { n: 0, live: NONE, cf: NONE },
             by_fill_session: {}, by_exit_session: {} },
  decisive: { ...PENDING, n: 0, eligible: 0 },
  pending: 2, sampled: 0,
};

/** The one-shot verdict read: 23h worse, CI wholly below zero. */
export const RTH_CF_DECIDED: RthCfPayload = {
  ...RTH_CF_FIXTURE,
  decisive: { n: 100, n_required: 100, eligible: 112, seed: 42, resamples: 10_000, mean_diff: -0.46,
              ci_low: -0.71, ci_high: -0.2, weeks: 14,
              window: { first: '2026-12-09T21:30:00+00:00', last: '2027-03-12T21:00:00+00:00' }, verdict: 'off' },
};
```

- [ ] **Step 3: Write the failing store tests**

In `frontend/src/app/stores/analytics.store.spec.ts`, import `RTH_CF_FIXTURE` from `'../workspaces/analytics/tabs/rth-cf.fixture'` and add, inside `describe('AnalyticsStore', …)` after the `describe('the Benchmark tab (v208)', …)` block:

```typescript
  describe('the 23h vs RTH tab (v267)', () => {
    const isRthCf = (req: { url: string }) => req.url === '/api/v1/analytics/rth-cf';

    it('sits right before Benchmark, which stays last, and routes from ?tab=rth-cf', () => {
      expect(ANALYTICS_TABS.indexOf('rth-cf')).toBe(ANALYTICS_TABS.length - 2);
      expect(ANALYTICS_TABS.at(-1)).toBe('benchmark');
      expect(scopeFromParams(convertToParamMap({ tab: 'rth-cf' })).tab).toBe('rth-cf');
    });

    it('asks once, with no scope parameter even when a scope is set', () => {
      tick();
      respondOverview();
      store.setScope({ strategy: 'RSI Divergence' });
      backend.match(() => true);                           // Overview's scoped re-read and the preference write
      store.setTab('rth-cf');
      const req = backend.expectOne(isRthCf);
      expect(req.request.params.keys()).toEqual([]);
      req.flush(RTH_CF_FIXTURE);
      expect(store.rthCf()?.summary.n).toBe(3);
      expect(store.rthCfError()).toBeNull();
    });

    it('keeps its own error and retries only itself', () => {
      tick();
      respondOverview();
      store.setTab('rth-cf');
      backend.expectOne(isRthCf).flush({}, { status: 503, statusText: 'unavailable' });
      expect(store.rthCfError()).toBe('The admin is not responding.');
      store.reload('rthCf');
      backend.expectOne(isRthCf).flush(RTH_CF_FIXTURE);
      expect(store.rthCfError()).toBeNull();
      expect(store.rthCf()?.pending).toBe(1);
      backend.verify();
    });
  });
```

(`ANALYTICS_TABS`, `scopeFromParams`, `convertToParamMap`, `respondOverview`, `tick` are already in scope in this file; the Benchmark block's fake timers are local to it.)

- [ ] **Step 4: Run them to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/analytics.store.spec.ts`
Expected: FAIL — `Property 'rthCf' does not exist on type …`, `Argument of type '"rth-cf"' is not assignable to parameter of type 'AnalyticsTab'`, `'"rthCf"' is not assignable to parameter of type 'PanelKey'`.

- [ ] **Step 5: Wire the tab into the store**

In `frontend/src/app/stores/analytics.store.ts` (import `RthCfPayload` from `../api/models`):

```typescript
export type AnalyticsTab = 'overview' | 'attribution' | 'execution' | 'edge' | 'pipeline' | 'tuning' | 'partials' | 'cancels' | 'rth-cf' | 'benchmark';

export const ANALYTICS_TABS: readonly AnalyticsTab[] =
  ['overview', 'attribution', 'execution', 'edge', 'pipeline', 'tuning', 'partials', 'cancels', 'rth-cf', 'benchmark'] as const;
```

- `PanelKey`: append `| 'rthCf'` after `'benchmark'`.
- State interface, after the `partials` line (~:431):
  `/** v267 — the 23h-vs-RTH tab's one payload. Unscoped: it never feeds `scopeN`. */`
  `rthCf: RthCfPayload | null;                rthCfError: string | null;`
- Initial state, after `partials: null, partialsError: null,` (~:525): `rthCf: null, rthCfError: null,`.
- After `loadPartials` (~:820):

```typescript
    /** v267 — unscoped by design (V267-27): no `s()`. */
    const loadRthCf = (): void => fetchPanel(api.rthCf(), 'rthCf', 'rthCfError');
```

- After `resolvePartials` (~:988):

```typescript
    const resolveRthCf = (): Observable<void> => resolveOne(api.rthCf(), 'rthCf', 'rthCfError');
```

- `RESOLVERS`: `cancels: resolveCancels, 'rth-cf': resolveRthCf, benchmark: resolveBenchmark,`
- `LOADERS`: `cancels: loadCancels, 'rth-cf': loadRthCf, benchmark: loadBenchmark,`
- `reload` map, after `partials: …`: `rthCf: loadRthCf,`

If `scopeN` or `allTimePanelCount` enumerate panel keys explicitly (`git grep -n "partials" frontend/src/app/stores/analytics.store.ts` lists every place `partials` appears), leave `rthCf` out of both: it has no scope.

- [ ] **Step 6: Run the tests to verify they pass, and the shell's**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/analytics.store.spec.ts`
Expected: all pass, `0 failed`.
Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/workspaces/analytics/scope-url.spec.ts`
Expected: all pass — the shell's tab list (`ANALYTICS_TAB_LIST`) is unchanged until V267-30b, and a store tab the shell does not list renders no case.
Run: `cd frontend && npx tsc -p tsconfig.app.json --noEmit`
Expected: no errors (`Record<AnalyticsTab, …>` and `Record<PanelKey, …>` are exhaustive, so a missed table fails here).

- [ ] **Step 7: Byte check and commit**

Run: `grep -P "\x08" frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/stores/analytics.store.ts frontend/src/app/stores/analytics.store.spec.ts frontend/src/app/workspaces/analytics/tabs/rth-cf.fixture.ts`
Expected: no output. No layout audit here: nothing renders yet (V267-30b runs it).

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/stores/analytics.store.ts frontend/src/app/stores/analytics.store.spec.ts frontend/src/app/workspaces/analytics/tabs/rth-cf.fixture.ts
git commit -m "feat(v267): analytics store loads the 23h vs RTH comparison (V267-30)"
```

### Task V267-30b: Insights "23h vs RTH": the tab component

**Model:** sonnet — a read-only tab drawn with existing panel primitives; the copy and the numbers come from V267-26/V267-27.

Spec § 8: "23h vs RTH" shows ExpR, win rate, N, dollars at fixed risk and
worst loss in R for the live book against its counterfactual on the same
plans, split by fill and exit session; mobile, tablet and desktop; empty state
until the first counterfactual closes. This task builds `RthCfTab` on V267-30's
store panel and pins it with component tests; V267-30c mounts it in
`/insights/analytics?tab=rth-cf`, the tab strip and the command palette.

What the tab draws (descriptive; the decisive block is the pre-registered
one-shot verdict, shown as the server reports it, never re-derived):
- the verdict line: `pending` → `Decisive test: <eligible> of <n_required>
  eligible pairs. The verdict is read once, at <n_required>.`; `off` / `stay`
  → `Verdict: switch extended-hours entries off — …` / `Verdict: keep
  extended-hours entries — …` with the mean paired difference and its 95 % CI;
- "Live vs RTH counterfactual" (all complete pairs) and "Where the arms can
  differ" (the union population): rows ExpR, Win rate, Filled / N, At $100
  risk per trade, Worst loss, Max drawdown; columns Live (23h), RTH
  counterfactual;
- "By fill session" and "By exit session": Session, N, Live ExpR, RTH ExpR,
  Live win, RTH win, in trading-day order (overnight, pre-market, regular,
  after hours, not filled), an unknown label kept after them; an empty split
  says "No pairs in this split.";
- the footer: complete pairs, waiting, sampled (shown, never in the decisive
  test), unpriced, and the basis — net of modelled costs, so the tab does not
  reuse `PERFORMANCE_CAVEAT` (which says gross).

Three widths: the comparison tables have three columns and fit a phone; the
session tables have six and scroll inside `.table-scroll` on a phone. The
panels sit two across from the tablet up and stack on a phone (the Partials
grid).

**Files:**
- Create: `frontend/src/app/workspaces/analytics/tabs/rth-cf.ts`, `frontend/src/app/workspaces/analytics/tabs/rth-cf.component.scss`
- Test: `frontend/src/app/workspaces/analytics/tabs/rth-cf.spec.ts` (create)

**Interfaces:**
- Consumes: V267-30 `RthCfArm`, `RthCfGroup`, `RthCfSession`, `RthCfDecisive`, `RthCfPayload`; store `rthCf()`, `rthCfError()`, `reload('rthCf')`; fixtures `RTH_CF_FIXTURE`, `RTH_CF_EMPTY`, `RTH_CF_DECIDED`.
- Produces (V267-30c mounts it): `RthCfTab` (`sb-rth-cf-tab`); `compareRows(live: RthCfArm, cf: RthCfArm): CompareRow[]`, `sessionRows(split): SessionRow[]`, `verdictLine(d: RthCfDecisive): string`, `footerLine(p: RthCfPayload): string`, `RTH_CF_CAVEAT`, `SESSION_ORDER`.

- [ ] **Step 1: Write the failing tab tests** — `frontend/src/app/workspaces/analytics/tabs/rth-cf.spec.ts`:

```typescript
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { RthCfPayload } from '../../../api/models';
import { AnalyticsStore } from '../../../stores/analytics.store';
import { PreferencesStore } from '../../../stores/preferences.store';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { RTH_CF_DECIDED, RTH_CF_EMPTY, RTH_CF_FIXTURE } from './rth-cf.fixture';
import { RthCfTab, compareRows, footerLine, sessionRows, verdictLine } from './rth-cf';

function render(payload: RthCfPayload | null, error: string | null = null) {
  const reload = vi.fn();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: AnalyticsStore, useValue: { rthCf: signal(payload), rthCfError: signal(error), reload } },
      { provide: PreferencesStore, useValue: { values: () => ({}) } },
    ],
  });
  const fixture = TestBed.createComponent(RthCfTab);
  fixture.detectChanges();
  return { el: fixture.nativeElement as HTMLElement, reload };
}

describe('RthCfTab helpers (v267 spec § 8)', () => {
  it('compares the arms measure by measure: win rate as a percentage, dollars at $100 per R', () => {
    const rows = compareRows(RTH_CF_FIXTURE.summary.live, RTH_CF_FIXTURE.summary.cf);
    expect(rows.map((r) => r.metric)).toEqual(
      ['ExpR', 'Win rate', 'Filled / N', 'At $100 risk per trade', 'Worst loss', 'Max drawdown']);
    expect(rows.map((r) => [r.live, r.cf])).toEqual([
      ['+0.13R', '+0.24R'], ['50.0%', '66.7%'], ['2 / 3', '3 / 3'], ['+40 USD', '+73 USD'],
      ['−1.60R', '−1.07R'], ['1.60R', '1.07R'],
    ]);
  });

  it('prints a missing figure as a dash, never as zero', () => {
    const rows = compareRows(RTH_CF_EMPTY.summary.live, RTH_CF_EMPTY.summary.cf);
    expect(rows.find((r) => r.metric === 'ExpR')).toMatchObject({ live: '—', cf: '—' });
    expect(rows.find((r) => r.metric === 'Win rate')).toMatchObject({ live: '—', cf: '—' });
  });

  it('orders sessions through the trading day, whatever order the server sent', () => {
    const rows = sessionRows(RTH_CF_FIXTURE.summary.by_fill_session);
    expect(rows.map((r) => r.session)).toEqual(['Overnight', 'Regular', 'Not filled']);
    expect(rows[0]).toMatchObject({ n: 1, liveExpR: '−1.60R', cfExpR: '−1.07R', liveWin: '0.0%', cfWin: '0.0%' });
    expect(rows[2].liveWin).toBe('—');
    expect(sessionRows({})).toEqual([]);
  });

  it('keeps a session label it does not know, after the known ones', () => {
    const split = RTH_CF_FIXTURE.summary.by_fill_session;
    expect(sessionRows({ ...split, closed: split.regular } as never).map((r) => r.session))
      .toEqual(['Overnight', 'Regular', 'Not filled', 'closed']);
  });

  it('says pending until N is reached, then the verdict with its CI', () => {
    expect(verdictLine(RTH_CF_FIXTURE.decisive))
      .toBe('Decisive test: 1 of 100 eligible pairs. The verdict is read once, at 100.');
    expect(verdictLine(RTH_CF_DECIDED.decisive)).toBe('Verdict: switch extended-hours entries off — 23h minus RTH '
      + '−0.46R per plan, 95% CI −0.71R to −0.20R, 100 pairs over 14 weeks.');
    expect(verdictLine({ ...RTH_CF_DECIDED.decisive, verdict: 'stay', ci_high: 0.1 }))
      .toMatch(/^Verdict: keep extended-hours entries — /);
  });

  it('counts waiting, sampled and unpriced pairs and states the net basis', () => {
    expect(footerLine(RTH_CF_FIXTURE)).toBe('3 complete pairs · 1 waiting · 0 sampled (shown, never in the decisive '
      + 'test) · 1 unpriced. Paper trades, net of modelled costs, pre-tax; R is against the planned risk.');
  });
});

describe('RthCfTab (v267 spec § 8)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('shows the awaiting-data empty state until the first counterfactual closes', () => {
    const { el } = render(RTH_CF_EMPTY);
    const empty = el.querySelector('sb-empty-state')!;
    expect(empty.textContent).toContain('No counterfactual has closed yet');
    expect(empty.textContent).toContain('2 waiting');
    expect(el.querySelector('table')).toBeNull();
  });

  it('shows the panel error and retries this panel only', () => {
    const { el, reload } = render(null, 'The admin is not responding.');
    expect(el.querySelector('sb-panel-error')?.textContent).toContain('The admin is not responding.');
    el.querySelector<HTMLButtonElement>('sb-panel-error button.retry')!.click();
    expect(reload).toHaveBeenCalledWith('rthCf');
  });

  it('draws the verdict, the two comparison tables and the two session tables', () => {
    const { el } = render(RTH_CF_FIXTURE);
    expect(el.querySelector('[data-testid="rth-cf-verdict"]')?.textContent).toContain('1 of 100 eligible pairs');
    expect([...el.querySelectorAll('sb-panel-header h2')].map((h) => h.textContent?.trim()))
      .toEqual(['Live vs RTH counterfactual', 'Where the arms can differ', 'By fill session', 'By exit session']);
    expect(el.querySelector('[data-table="all"] [data-metric="ExpR"]')?.textContent).toContain('+0.13R');
    expect(el.querySelector('[data-table="population"] [data-metric="ExpR"]')?.textContent).toContain('−0.80R');
    expect(el.querySelector('[data-table="fill"] tbody tr')?.textContent).toContain('Overnight');
    expect(el.querySelector('[data-table="exit"]')?.textContent).toContain('No pairs in this split.');
    expect(el.querySelector('.footer')?.textContent).toContain('net of modelled costs');
  });

  it('marks an off verdict so it reads as a decision, not a figure', () => {
    expect(render(RTH_CF_DECIDED).el.querySelector('[data-testid="rth-cf-verdict"]')!.classList).toContain('off');
  });

  it('sets the panels two across and scrolls a wide table inside its panel', () => {
    const css = componentCss('app/workspaces/analytics/tabs/rth-cf.ts');
    expect(ruleBody(css, '.panels')).toContain('repeat(2, minmax(0, 1fr))');
    expect(ruleBody(css, '.table-scroll')).toContain('overflow-x: auto');
  });
});
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/analytics/tabs/rth-cf.spec.ts`
Expected: FAIL — `Cannot find module './rth-cf'`.

- [ ] **Step 3: Write the tab** — `frontend/src/app/workspaces/analytics/tabs/rth-cf.ts`:

```typescript
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { RthCfArm, RthCfDecisive, RthCfGroup, RthCfPayload, RthCfSession } from '../../../api/models';
import { AnalyticsStore } from '../../../stores/analytics.store';
import { EmptyStateComponent } from '../../../ui/empty-state';
import { ABSENT, money, num, rMultiple, share } from '../../../ui/format';
import { Panel } from '../../../ui/layout';
import { PanelError } from '../../../ui/panel-error';
import { PanelHeader } from '../../../ui/panel-header';

/* v267 spec § 6, § 8 — the live 23h book against its RTH counterfactual on the
 * same plans. Descriptive: every figure is server-side (`rth_pairs.py`); the
 * decisive block is the pre-registered one-shot test, shown as reported. */

export const RTH_CF_CAVEAT = 'Paper trades, net of modelled costs, pre-tax; R is against the planned risk.';
export const SESSION_ORDER: readonly RthCfSession[] = ['overnight', 'premarket', 'regular', 'afterhours', 'unfilled'];
const SESSION_LABEL: Readonly<Record<string, string>> = {
  overnight: 'Overnight', premarket: 'Pre-market', regular: 'Regular', afterhours: 'After hours', unfilled: 'Not filled',
};

export interface CompareRow { metric: string; live: string; cf: string }
export interface SessionRow { session: string; n: number; liveExpR: string; cfExpR: string; liveWin: string; cfWin: string }

const winText = (v: number | null): string => (v === null ? ABSENT : share(v * 100, 1));
const depthText = (v: number | null): string => (v === null ? ABSENT : `${num(v)}R`);
const dollarText = (v: number | null): string => money(v, 'USD', 0);

export function compareRows(live: RthCfArm, cf: RthCfArm): CompareRow[] {
  const row = (metric: string, fmt: (v: number | null) => string, key: keyof RthCfArm): CompareRow =>
    ({ metric, live: fmt(live[key]), cf: fmt(cf[key]) });
  return [
    row('ExpR', rMultiple, 'exp_r'),
    row('Win rate', winText, 'win_rate'),
    { metric: 'Filled / N', live: `${live.filled} / ${live.n}`, cf: `${cf.filled} / ${cf.n}` },
    row('At $100 risk per trade', dollarText, 'dollars'),
    row('Worst loss', rMultiple, 'worst_r'),
    row('Max drawdown', depthText, 'max_dd_r'),
  ];
}

export function sessionRows(split: Partial<Record<RthCfSession, RthCfGroup>>): SessionRow[] {
  const groups = split as Record<string, RthCfGroup | undefined>;
  const order = SESSION_ORDER as readonly string[];
  const keys = [...order.filter((key) => groups[key]),
    ...Object.keys(groups).filter((key) => !order.includes(key) && groups[key]).sort()];
  return keys.map((key) => {
    const g = groups[key] as RthCfGroup;
    return { session: SESSION_LABEL[key] ?? key, n: g.n, liveExpR: rMultiple(g.live.exp_r),
      cfExpR: rMultiple(g.cf.exp_r), liveWin: winText(g.live.win_rate), cfWin: winText(g.cf.win_rate) };
  });
}

export function verdictLine(d: RthCfDecisive): string {
  if (d.verdict === 'pending') {
    return `Decisive test: ${d.eligible} of ${d.n_required} eligible pairs. The verdict is read once, at ${d.n_required}.`;
  }
  const basis = `23h minus RTH ${rMultiple(d.mean_diff)} per plan, 95% CI ${rMultiple(d.ci_low)} to `
    + `${rMultiple(d.ci_high)}, ${d.n} pairs over ${d.weeks ?? ABSENT} weeks.`;
  return d.verdict === 'off'
    ? `Verdict: switch extended-hours entries off — ${basis}` : `Verdict: keep extended-hours entries — ${basis}`;
}

export function footerLine(p: RthCfPayload): string {
  return `${p.summary.n} complete pairs · ${p.pending} waiting · ${p.sampled} sampled (shown, never in the `
    + `decisive test) · ${p.summary.unpriced} unpriced. ${RTH_CF_CAVEAT}`;
}

@Component({
  selector: 'sb-rth-cf-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, PanelHeader, PanelError, EmptyStateComponent],
  template: `
    @if (store.rthCfError(); as error) {
      <sb-panel-error [message]="error" (retry)="store.reload('rthCf')" />
    } @else if (data(); as p) {
      @if (p.summary.n === 0) {
        <sb-empty-state title="No counterfactual has closed yet" reason="no-data-yet" [hint]="emptyHint()" />
      } @else {
        <p class="verdict" data-testid="rth-cf-verdict" [class.off]="p.decisive.verdict === 'off'">{{ verdict() }}</p>
        <div class="panels">
          @for (t of compareTables(); track t.key) {
            <sb-panel [attr.data-table]="t.key"><sb-panel-header [titleTip]="true" [title]="t.title" [n]="t.n" [hint]="t.hint" />
              <div class="table-scroll"><table>
                <thead><tr><th scope="col">Measure</th><th scope="col">Live (23h)</th><th scope="col">RTH counterfactual</th></tr></thead>
                <tbody>@for (row of t.rows; track row.metric) {
                  <tr [attr.data-metric]="row.metric"><th scope="row">{{ row.metric }}</th>
                    <td class="num">{{ row.live }}</td><td class="num">{{ row.cf }}</td></tr>
                }</tbody>
              </table></div></sb-panel>
          }
          @for (t of sessionTables(); track t.key) {
            <sb-panel [attr.data-table]="t.key"><sb-panel-header [titleTip]="true" [title]="t.title" [n]="p.summary.n" [hint]="t.hint" />
              @if (t.rows.length) {
                <div class="table-scroll"><table>
                  <thead><tr><th scope="col">Session</th><th scope="col">N</th><th scope="col">Live ExpR</th>
                    <th scope="col">RTH ExpR</th><th scope="col">Live win</th><th scope="col">RTH win</th></tr></thead>
                  <tbody>@for (row of t.rows; track row.session) {
                    <tr><th scope="row">{{ row.session }}</th><td class="num">{{ row.n }}</td><td class="num">{{ row.liveExpR }}</td>
                      <td class="num">{{ row.cfExpR }}</td><td class="num">{{ row.liveWin }}</td><td class="num">{{ row.cfWin }}</td></tr>
                  }</tbody>
                </table></div>
              } @else { <p class="none">No pairs in this split.</p> }
            </sb-panel>
          }
        </div>
        <p class="footer">{{ footer() }}</p>
      }
    }
  `,
  styleUrl: './rth-cf.component.scss',
})
export class RthCfTab {
  readonly store = inject(AnalyticsStore);
  readonly data = computed(() => this.store.rthCf());
  readonly verdict = computed(() => { const p = this.data(); return p ? verdictLine(p.decisive) : ''; });
  readonly footer = computed(() => { const p = this.data(); return p ? footerLine(p) : ''; });
  readonly emptyHint = computed(() => 'Each plan issued under the 23h model is replayed on regular-hours bars '
    + `once it closes; its pair shows here then. ${this.data()?.pending ?? 0} waiting.`);
  readonly compareTables = computed(() => {
    const s = this.data()?.summary;
    if (!s) return [];
    return [
      { key: 'all', title: 'Live vs RTH counterfactual', n: s.n, rows: compareRows(s.live, s.cf),
        hint: `Every complete pair: the live fill and exit against the same plan replayed on regular-hours bars. ${RTH_CF_CAVEAT}` },
      { key: 'population', title: 'Where the arms can differ', n: s.population.n,
        rows: compareRows(s.population.live, s.population.cf),
        hint: 'Pairs filled or exited outside regular hours, or filled in one arm only: the population the decisive test reads.' },
    ];
  });
  readonly sessionTables = computed(() => {
    const s = this.data()?.summary;
    if (!s) return [];
    return [
      { key: 'fill', title: 'By fill session', rows: sessionRows(s.by_fill_session),
        hint: 'Grouped by the session the live entry filled in; Not filled = the live order never filled.' },
      { key: 'exit', title: 'By exit session', rows: sessionRows(s.by_exit_session),
        hint: 'Grouped by the session the live position closed in.' },
    ];
  });
}
```

`frontend/src/app/workspaces/analytics/tabs/rth-cf.component.scss`:

```scss
@use 'sb' as *;

:host { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-14); }
.verdict { margin: 0; font-size: var(--text-table); font-weight: 600; }
.verdict.off { color: var(--warn); }
.panels { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-14); }
.table-scroll { overflow-x: auto; max-width: 100%; }
table { width: 100%; border-collapse: collapse; font-size: var(--text-table); margin-top: var(--space-10); }
th, td { padding: var(--space-4) var(--space-8); text-align: left; border-bottom: 1px solid var(--border); }
.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.none, .footer { margin: 0; color: var(--text-muted); }
.none { font-size: var(--text-table); margin-top: var(--space-10); }
.footer { font-size: var(--text-micro); }
@include phone {
  .panels { grid-template-columns: minmax(0, 1fr); }
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/analytics/tabs/rth-cf.spec.ts`
Expected: all pass, `0 failed`.
Run: `cd frontend && npx tsc -p tsconfig.app.json --noEmit`
Expected: no errors.

- [ ] **Step 5: Byte check and commit**

Run: `grep -P "\x08" frontend/src/app/workspaces/analytics/tabs/rth-cf.ts frontend/src/app/workspaces/analytics/tabs/rth-cf.spec.ts frontend/src/app/workspaces/analytics/tabs/rth-cf.component.scss`
Expected: no output. The three-width audit runs in V267-30c, once the tab is reachable.

```bash
git add frontend/src/app/workspaces/analytics/tabs/rth-cf.ts frontend/src/app/workspaces/analytics/tabs/rth-cf.component.scss frontend/src/app/workspaces/analytics/tabs/rth-cf.spec.ts
git commit -m "feat(v267): 23h vs RTH tab component, both arms and the decisive test (V267-30b)"
```

### Task V267-30c: Insights "23h vs RTH": the tab strip and the palette

**Model:** sonnet — mount an existing component through the shell's tab table, the palette and the audit route list; list literals and one condition, pinned by three specs.

V267-30b built `RthCfTab`; this task makes it reachable at
`/insights/analytics?tab=rth-cf`, between Cancels and Benchmark (Benchmark
stays last), for admin and viewer alike, and from the command palette
(Handoff 10: the `analytics.spec.ts` tab lists change here).

The scope bar is hidden on this tab, as on Cancels: the route takes no scope,
and a bar that filters nothing would mislead.

Three widths: the tab strip already scrolls on a phone; one more short label
("23h vs RTH", 10 characters) is within what it carries today. The page-level
audit below checks the tab at 390, 768 and 1440.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/analytics.ts` (imports, `ANALYTICS_TAB_LIST` :29-34, scope-bar condition :68, `@switch` :77-87, docstring :42-48)
- Modify: `frontend/src/app/shell/palette/palette-items.ts` (`TAB_PAGES` :67-80)
- Modify: `frontend/scripts/layout-audit-lib.mjs` (`ROUTES` :18-20)
- Test: `frontend/src/app/workspaces/analytics/analytics.spec.ts` (:82-88, :136, :182-201; new case), `frontend/src/app/shell/palette/palette-items.spec.ts` (:58-64), `frontend/scripts/layout-audit-lib.test.mjs` (:101-107)

**Interfaces:**
- Consumes: V267-30b `RthCfTab` (`sb-rth-cf-tab`, `./tabs/rth-cf`); V267-30 tab id `'rth-cf'` in `AnalyticsTab`.
- Produces: `ANALYTICS_TAB_LIST` entry `{ id: 'rth-cf', label: '23h vs RTH' }`; `TAB_PAGES` entry and audit `ROUTES` entry for `/insights/analytics?tab=rth-cf`.

- [ ] **Step 1: Update the shell and palette tests**

`frontend/src/app/workspaces/analytics/analytics.spec.ts`:
- :82 label loop and :85-87 `toEqual` list: insert `'23h vs RTH'` between `'Cancels'` and `'Benchmark'`.
- :184-185 viewer ids: `['overview', 'attribution', 'execution', 'edge', 'pipeline', 'partials', 'cancels', 'rth-cf', 'benchmark']`; :194-195 viewer labels: `[…, 'Partials', 'Cancels', '23h vs RTH', 'Benchmark']`; :199 loop: add `'rth-cf'` before `'benchmark'`.
- after the `'mounts the Benchmark tab …'` case (:136-139):

```typescript
  it('mounts 23h vs RTH between Cancels and Benchmark, with no scope bar (v267)', () => {
    const { fixture } = create();
    TestBed.inject(AnalyticsStore).setTab('rth-cf', false);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-rth-cf-tab')).not.toBeNull();
    expect(el.querySelector('sb-scope-bar')).toBeNull();
    const labels = tabLabels(el);
    expect(labels.indexOf('23h vs RTH')).toBe(labels.indexOf('Cancels') + 1);
    expect(labels.at(-1)).toBe('Benchmark');
  });
```

`frontend/src/app/shell/palette/palette-items.spec.ts` (:59-60): insert `'/insights/analytics?tab=rth-cf'` after `'/insights/analytics?tab=cancels'`.

`frontend/scripts/layout-audit-lib.test.mjs` (:101-107): the title's `(35)` and `assert.equal(ROUTES.length, 35)` become `(36)` / `36`, and the tab loop list gains `'rth-cf'` before `'benchmark'`.

- [ ] **Step 2: Run them to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/shell/palette/palette-items.spec.ts`
Expected: FAIL — the shell lists lack `'23h vs RTH'`, `sb-rth-cf-tab` is not rendered, and the palette list lacks the `rth-cf` route.
Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `35 !== 36` and `rth-cf` missing from `ROUTES`.

- [ ] **Step 3: Mount it in the shell and the palette**

`frontend/src/app/workspaces/analytics/analytics.ts`:
- `import { RthCfTab } from './tabs/rth-cf';` and add `RthCfTab` to `imports` after `CancelsTab`.
- `ANALYTICS_TAB_LIST`: `{ id: 'cancels', label: 'Cancels' }, { id: 'rth-cf', label: '23h vs RTH' }, { id: 'benchmark', label: 'Benchmark' },`
- above the component: `/** Tabs whose route takes no scope (v267: the 23h-vs-RTH test is registered over the whole book). */`
  `const UNSCOPED_TABS: ReadonlySet<string> = new Set(['cancels', 'rth-cf']);`
- template :68: `@if (!unscoped()) {`; class: `protected readonly unscoped = computed(() => UNSCOPED_TABS.has(this.store.tab()));`
- `@switch`: `@case ('rth-cf') { <sb-rth-cf-tab /> }` after the `cancels` case.
- docstring (:42-48): "v142 adds Partials, v208 adds Benchmark last, v267 adds 23h vs RTH before it".

`frontend/src/app/shell/palette/palette-items.ts` `TAB_PAGES`, after the `cancels` row:
`tab('/insights/analytics', 'Analytics', 'rth-cf', '23h vs RTH'),`

`frontend/scripts/layout-audit-lib.mjs` `ROUTES` (:20): `'/insights/analytics?tab=partials', '/insights/analytics?tab=cancels', '/insights/analytics?tab=rth-cf', '/insights/analytics?tab=benchmark',`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/shell/palette/palette-items.spec.ts --include src/app/stores/analytics.store.spec.ts`
Expected: all pass, `0 failed`.
Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: all pass.

- [ ] **Step 5: Byte check and the three widths**

Run: `grep -P "\x08" frontend/src/app/workspaces/analytics/analytics.ts frontend/src/app/workspaces/analytics/analytics.spec.ts frontend/src/app/shell/palette/palette-items.ts frontend/src/app/shell/palette/palette-items.spec.ts frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs`
Expected: no output.

Run the layout audit (part header): `node frontend/scripts/layout-audit.mjs --base http://localhost:1234`
Expected: exit 0 at 390, 768 and 1440, `/insights/analytics?tab=rth-cf` included (it is in `ROUTES` now). The replica has no v267 pair yet, so the page shows the empty state; two clipped shots:
`node frontend/scripts/browse.mjs shots --path "/insights/analytics?tab=rth-cf" --widths 390,1440 --clip "sb-rth-cf-tab"`
Expected: the empty state sits inside the page at 390 and 1440; the tab strip reaches "23h vs RTH" by its own scroll on a phone. The filled layout is pinned by the component tests (two panels across, session tables scrolling inside their panel).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/analytics/analytics.ts frontend/src/app/workspaces/analytics/analytics.spec.ts frontend/src/app/shell/palette/palette-items.ts frontend/src/app/shell/palette/palette-items.spec.ts frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(v267): 23h vs RTH joins the Analytics tab strip and the palette (V267-30c)"
```
