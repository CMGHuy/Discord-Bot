# v278 — Trading desk, page layouts — part 5: ladder facts and row, trade detail tabs and actions, trade detail layout, plan detail

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§1.5, §2.3, §4)

Global constraints, the **v277 assumptions** table (gate commands A1–A17), parallelisation and the
task ledger live in the index: [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md).
Every task here runs on the plan's worktree branch after V277-17, after v277 release 3 merges, and
after the tasks it names (V278-3 `sb-overflow-menu`, V278-4/5 `sb-page` toolbar, V278-14
`sb-instrument-layout`). Wherever a step says "as left by v277 R2/R3", read the file on the branch
first: those releases had no plan when this part was written, so their exact text is not quoted here.

**The phone back link (controller OPEN, settled here).** Spec §1.5 puts the back link first on the
phone toolbar's row 1 and the §2.3 sketch shows `‹ Trades` first on the desktop toolbar; V278-4's
frame has no place that is both (`[page-toolbar]` becomes row 2 on a phone, `[page-actions]` sits at
the right). V278-16 adds one slot to `sb-page`: **`[page-back]`**, drawn as `div.back.slot`, the first
child of `.toolbar`, before `.toolbar-left`. On a desktop it reads `‹ Trades` before the toolbar's left
side; below 640 it stays on row 1 at the left (only `.toolbar-left` moves to row 2), and its
`.back-label` text is hidden there, leaving a 44px icon link whose `aria-label` names it. Trade detail
(V278-16) and plan detail (V278-18) both put the same link in it: `routerLink="/trades"`,
`aria-label="Back to Trades"`, icon `collapse` (the left chevron). V278-24 (symbol detail) may use the slot as is.

# Phase 5 — Trade and plan detail

### Task V278-15: Ladder facts and the ladder row

**Model:** sonnet — one pure function over existing tile and progress helpers plus one presentational component around v277's bar; the only open point is binding `sb-price-ladder`'s inputs as v277 R2 named them.

**Files:**
- Create: `frontend/src/app/workspaces/trades/ladder-facts.ts`
- Create: `frontend/src/app/workspaces/trades/ladder-facts.spec.ts`
- Create: `frontend/src/app/workspaces/trades/instrument-ladder.ts`
- Create: `frontend/src/app/workspaces/trades/instrument-ladder.component.scss`
- Create: `frontend/src/app/workspaces/trades/instrument-ladder.spec.ts`

**Interfaces:**
- Consumes: `StripContext`, `outcomeTiles`, `COST_CAPTION`, `STALE_FLAG` (`trades/outcome-tiles.ts`); `statusGroup`, `outcomeTone`, `averageExit`, `Tone` (`trades/trade-figures.ts`); `liveR`, `ProgressInput` (`ui/position-progress.ts`); `num`, `quantity`, `rMultiple` (`ui/format.ts`); from v277 A9 the `sb-price-ladder` component (stop left, target right, "Stop moved", hollow prev-close marker) and A10 `stalePrice` (read only, for the report).
- Produces (consumed by V278-17 trade detail and V278-18 plan detail):
  - `export type LadderMode = 'open' | 'pending' | 'closed' | 'unfilled';`
  - `export interface LadderFigure { id: string; label: string; value: string; tone: Tone; stale: boolean; sub: string | null; caption: string | null }`
  - `export interface LadderFacts { mode: LadderMode; direction: string | null; stop: number | null; entry: number | null; target: number | null; marker: number | null; markerKind: 'live' | 'prev_close' | 'exit' | null; stopMoved: boolean; levels: readonly LadderFigure[]; figures: readonly LadderFigure[] }`
  - `export function ladderFacts(ctx: StripContext, price: number | null, stale: boolean): LadderFacts` — `price` is the trade's current price (`null` when none), `stale` the caller's price-age verdict (`stalePrice`, A10, or `current_price_stale`).
  - `InstrumentLadder`, selector `sb-instrument-ladder`, `facts = input.required<LadderFacts>()`. DOM: `div.ladder-row[data-mode]` > `sb-price-ladder.bar`, `dl.values.levels`, `dl.values.figures`; each value `div.fig[data-fig=<id>]` with `dt` label, `dd.num` value (classes `pos` / `neg` from `tone`), `span.stale-flag` (text `STALE_FLAG`) when `stale`, `span.fig-sub`, `span.fig-caption`.
  - Figure ids V278-17/18 tests read: levels `stop`, `entry`, `target`; open `live-r`, `remaining` (after TP1), `banked` (after TP1, the banked leg with its pct and amount, caption `COST_CAPTION`), `held` (sub "time exit in Nd"); pending `expires`; closed `result`, `pnl` (caption `COST_CAPTION`), `exit`, `held`; unfilled `status`, `fill`.

Spec §2.3 ladder row: the stop-to-target bar at full width with printed Stop, Entry, Target and Live R,
plus Held and "time exit in Nd" on an open trade, Expires on a pending plan; Live R carries the price-age
cue on the figure itself; after TP1 "Stop moved" and the remaining size; a closed trade shows R, P&L,
exit reason and held, and the bar draws the end state (the average exit); never interactive; on a phone
the values wrap onto two lines under the bar (Stop, Entry, Target; Live R and the deadline), never
ellipsised. Review Focus: a stale or prev-close price marks Live R itself; a pending plan with no price
draws no live marker. The closed / pending / unfilled figures reuse `outcomeTiles` by tile id, so their
wording does not fork.

- [ ] **Step 1: Gate**

```bash
git grep -n "selector: 'sb-price-ladder'" frontend/src/app/ui                          # A9: non-empty
git grep -n "export function stalePrice" frontend/src/app/ui/attention/attention.ts    # A10: non-empty
git grep -n "ladder-facts\|sb-instrument-ladder" frontend/src/app                      # new: empty
```

Read the `sb-price-ladder` file's `input(` lines and its template. Step 4 binds it with the names
below (`direction`, `stop`, `entry`, `target`, `price`, `priceKind`, `stopMoved`); where v277 R2 named
an input differently, bind the same `LadderFacts` field to its name, and list the mapping in the report.
If the bar prints the stop and target values itself, keep the row's `levels` (the spec prints them on
the row, and the phone layout needs them under the bar) and pass the input that turns the bar's own
labels off when it has one; say which in the report. Note `stalePrice`'s signature in the report for
V278-17.

- [ ] **Step 2: Write `ladder-facts.spec.ts` (failing)**

```ts
import { describe, expect, it } from 'vitest';
import type { TradeRow } from '../../api/models';
import type { Leg } from '../../stores/trade-detail.store';
import { date, num, quantity, rMultiple } from '../../ui/format';
import { ladderFacts } from './ladder-facts';
import { COST_CAPTION, StripContext } from './outcome-tiles';

function context(status = 'ACTIVE', overrides: Partial<TradeRow> = {}): StripContext {
  return {
    trade: { status, direction: 'bullish', entry: 100, exit_price: null, shares: 10, open_shares: 10,
      current_price: 105, stop_loss: 95, risk_stop: 95, target: 110, r_multiple: 0.4, pnl_pct: 5,
      realized_pnl_amount: 50, held_hours: 30, trigger_price: 101, bars_to_expiry: 3,
      banked_fraction: null, banked_r: null, price_kind: 'live', ...overrides } as TradeRow,
    legs: [], history: [], riskPerShare: 5, banked: null, bankedStats: null,
    expiresOn: '2026-10-20', timeExitOn: '2026-10-21', now: new Date('2026-10-17T12:00:00Z'),
  };
}
const ids = (figures: readonly { id: string }[]) => figures.map((f) => f.id);

describe('ladderFacts (v278 §2.3)', () => {
  it('prints Stop, Entry and Target, in that order, from the row', () => {
    const facts = ladderFacts(context(), 105, false);
    expect(facts.levels.map((f) => [f.id, f.label, f.value])).toEqual([
      ['stop', 'Stop', num(95)], ['entry', 'Entry', num(100)], ['target', 'Target', num(110)],
    ]);
    expect([facts.stop, facts.entry, facts.target, facts.direction]).toEqual([95, 100, 110, 'bullish']);
  });

  it('gives an open trade a live marker, Live R at that price, and Held with the time exit', () => {
    const facts = ladderFacts(context(), 105, false);
    expect([facts.mode, facts.marker, facts.markerKind]).toEqual(['open', 105, 'live']);
    expect(ids(facts.figures)).toEqual(['live-r', 'held']);
    const live = facts.figures[0];
    expect([live.label, live.value, live.tone, live.stale]).toEqual(['Live R', rMultiple(1), 'pos', false]);
    expect(facts.figures[1].sub).toBe('time exit in 4d');
  });

  it('marks Live R itself when the price is stale', () => {
    expect(ladderFacts(context(), 105, true).figures[0].stale).toBe(true);
  });

  it('marks Live R and names the marker prev_close on a previous-close price, even when not stale', () => {
    const facts = ladderFacts(context('ACTIVE', { price_kind: 'prev_close' }), 105, false);
    expect(facts.markerKind).toBe('prev_close');
    expect(facts.figures[0].stale).toBe(true);
  });

  it('draws no marker without a price and falls back to the row R', () => {
    const facts = ladderFacts(context(), null, false);
    expect([facts.marker, facts.markerKind]).toEqual([null, null]);
    expect(facts.figures[0].value).toBe(rMultiple(0.4));
  });

  it('after TP1 says Stop moved and shows the remaining size', () => {
    const facts = ladderFacts(context('PARTIAL', { stop_loss: 100, open_shares: 5, banked_fraction: 0.5, banked_r: 2 }), 105, false);
    expect(facts.stopMoved).toBe(true);
    expect(facts.levels[0].label).toBe('Stop moved');
    expect(ids(facts.figures)).toEqual(['live-r', 'remaining', 'held']);
    expect(facts.figures[1].value).toBe(`${quantity(5)} sh`);
  });

  it('keeps the banked TP1 leg on the row after TP1, with the cost caption', () => {
    const ctx = context('PARTIAL', { stop_loss: 100, open_shares: 5, banked_fraction: 0.5, banked_r: 2 });
    const facts = ladderFacts({ ...ctx, banked: { fraction: 0.5, exitPrice: 110, r: 2 } as Leg }, 105, false);
    expect(ids(facts.figures)).toEqual(['live-r', 'remaining', 'banked', 'held']);
    expect(facts.figures[2].value).toContain('110.00');
    expect(facts.figures[2].caption).toBe(COST_CAPTION);
  });

  it('gives a pending plan with no price no marker and no Live R, and its Expires deadline', () => {
    const facts = ladderFacts(context('PENDING', { current_price: null }), null, false);
    expect([facts.mode, facts.marker, facts.markerKind, facts.stopMoved]).toEqual(['pending', null, null, false]);
    expect(ids(facts.figures)).toEqual(['expires']);
    expect([facts.figures[0].value, facts.figures[0].sub]).toEqual([date('2026-10-20'), '3 bars left']);
  });

  it('draws a pending plan marker only when a price exists', () => {
    const facts = ladderFacts(context('PENDING'), 102, false);
    expect([facts.marker, facts.markerKind]).toEqual([102, 'live']);
    expect(ids(facts.figures)).toEqual(['expires']);
  });

  it('gives a closed trade the end state and the strip figures: R, P&L with the cost caption, exit, held', () => {
    const facts = ladderFacts(context('CLOSED', { exit_price: 110, r_multiple: 2 }), 104, true);
    expect([facts.mode, facts.marker, facts.markerKind]).toEqual(['closed', 110, 'exit']);
    expect(ids(facts.figures)).toEqual(['result', 'pnl', 'exit', 'held']);
    expect(facts.figures[0].value).toBe(rMultiple(2));
    expect(facts.figures[1].caption).toBe(COST_CAPTION);
    expect(facts.figures.some((f) => f.stale)).toBe(false);
  });

  it('gives a plan that never filled no marker, its status and "Never filled"', () => {
    const facts = ladderFacts(context('CANCELLED', { exit_price: null }), 104, false);
    expect([facts.mode, facts.marker]).toEqual(['unfilled', null]);
    expect(ids(facts.figures)).toEqual(['status', 'fill']);
    expect(facts.figures[1].value).toBe('Never filled');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/ladder-facts.spec.ts`
Expected: FAIL — `./ladder-facts` not found.

- [ ] **Step 3: Implement `frontend/src/app/workspaces/trades/ladder-facts.ts`**

Exports exactly the **Interfaces** above, with a doc comment citing spec v278 §2.3 (the row replaces the
outcome strip; figures reuse `outcomeTiles` by id so wording never forks; stale marks the figure, never
only the bar). Rules:

- `mode = statusGroup(t.status, t.exit_price ?? null)`; `stopMoved = mode === 'open' && t.status === 'PARTIAL'`.
- `levels`: `stop` (label `'Stop moved'` when `stopMoved`, else `'Stop'`, value `num(t.stop_loss)`), `entry` (`num(t.entry)`), `target` (`num(t.target)`); tone `null`, not stale, no sub or caption.
- Marker: `open` and `pending` → `price` (kind `'prev_close'` when `t.price_kind === 'prev_close'`, else `'live'`), or `null`/`null` when `price === null`; `closed` → `averageExit(ctx.legs, t.exit_price ?? null)` with kind `'exit'`; `unfilled` → `null`/`null`.
- `open` figures: `live-r` (label `'Live R'`; `r = price === null ? t.r_multiple ?? null : liveR(row, price)` with `row` the `ProgressInput` `{ status, direction, entry, stop_loss, target, risk_stop: t.risk_stop ?? t.stop_loss, banked_fraction, banked_r }`; value `rMultiple(r)`, tone `outcomeTone(r)`, `stale: stale || t.price_kind === 'prev_close'`); then, when `stopMoved` and `t.open_shares != null`, `remaining` (`'Remaining'`, `` `${quantity(t.open_shares)} sh` ``); then the open tiles' `banked` tile when present (TP1 leg, its R, pct and amount; `caption: COST_CAPTION`), so nothing the strip showed after TP1 is lost; then `held` from the open tiles' `held` tile (`value`, and its `sub`, "time exit in Nd").
- `pending` figures: the pending tiles' `expires` tile → `expires` (`'Expires'`, value, sub).
- `closed` figures: tiles `result`, `pnl`, `exit`, `held` in that order, each `{ id, label, value, tone, stale: false, sub }`, and `caption: COST_CAPTION` where the tile has `costCaption`.
- `unfilled` figures: tiles `status` and `fill`.

One private `fromTile(tile: OutcomeTile): LadderFigure` and one `pick(tiles, ids)` helper; a table
`{ open, pending, closed, unfilled }` of figure builders, so `ladderFacts` stays well under complexity 15.

- [ ] **Step 4: Run it to see it pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/ladder-facts.spec.ts`
Expected: PASS, `0 failed`.

- [ ] **Step 5: Write `instrument-ladder.spec.ts` (failing)**

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { componentCss } from '../../ui/testing/component-css';
import { InstrumentLadder } from './instrument-ladder';
import { LadderFacts } from './ladder-facts';

const FIG = { tone: null, stale: false, sub: null, caption: null } as const;
const OPEN: LadderFacts = {
  mode: 'open', direction: 'bullish', stop: 95, entry: 100, target: 110, marker: 105, markerKind: 'live', stopMoved: false,
  levels: [
    { ...FIG, id: 'stop', label: 'Stop', value: '95.00' },
    { ...FIG, id: 'entry', label: 'Entry', value: '100.00' },
    { ...FIG, id: 'target', label: 'Target', value: '110.00' },
  ],
  figures: [
    { ...FIG, id: 'live-r', label: 'Live R', value: '+1.00R', tone: 'pos', stale: true },
    { ...FIG, id: 'held', label: 'Held', value: '1d 6h', sub: 'time exit in 4d' },
  ],
};
const CLOSED: LadderFacts = { ...OPEN, mode: 'closed', markerKind: 'exit',
  figures: [{ ...FIG, id: 'pnl', label: 'P&L', value: '+50.00', tone: 'pos', caption: 'before fees & tax' }] };

const facts = signal<LadderFacts>(OPEN);
@Component({ imports: [InstrumentLadder], template: '<sb-instrument-ladder [facts]="facts()" />' })
class Host { readonly facts = facts; }

function mount(): HTMLElement {
  const fixture = TestBed.createComponent(Host);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

describe('sb-instrument-ladder (v278 §2.3)', () => {
  beforeEach(() => {
    facts.set(OPEN);
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('draws the bar, then the levels line, then the figures line', () => {
    const row = mount().querySelector('.ladder-row')!;
    expect(row.getAttribute('data-mode')).toBe('open');
    expect([...row.children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-price-ladder', 'dl', 'dl']);
    expect(row.children[0].classList).toContain('bar');
    expect(row.children[1].classList).toContain('levels');
    expect(row.children[2].classList).toContain('figures');
    expect([...row.querySelectorAll('.levels .fig')].map((f) => f.getAttribute('data-fig'))).toEqual(['stop', 'entry', 'target']);
  });

  it('marks a stale Live R on the figure itself, with the word, not only the bar', () => {
    const live = mount().querySelector('.figures .fig[data-fig="live-r"]')!;
    expect(live.querySelector('dd')!.classList).toContain('pos');
    expect(live.querySelector('.stale-flag')!.textContent!.trim()).toBe('delayed');
    expect(mount().querySelector('.figures .fig[data-fig="held"] .stale-flag')).toBeNull();
  });

  it('prints the deadline under Held and the cost caption under a closed P&L', () => {
    expect(mount().querySelector('.fig[data-fig="held"] .fig-sub')!.textContent).toContain('time exit in 4d');
    facts.set(CLOSED);
    expect(mount().querySelector('.fig[data-fig="pnl"] .fig-caption')!.textContent).toContain('before fees & tax');
  });

  it('is not interactive: no button, link or tab stop', () => {
    expect(mount().querySelector('sb-instrument-ladder button, sb-instrument-ladder a, sb-instrument-ladder [tabindex]')).toBeNull();
  });

  describe('compiled CSS', () => {
    const css = componentCss('app/workspaces/trades/instrument-ladder.ts');
    it('stacks bar, levels and figures below 1024, wrapping lines, never ellipsised', () => {
      expect(css).toMatch(/\.ladder-row \{[^}]*grid-template-columns: minmax\(0, 1fr\);/);
      expect(css).toMatch(/\.values \{[^}]*flex-wrap: wrap;/);
      expect(css).not.toContain('ellipsis');
    });
    it('puts the bar and both value lines on one row from 1024', () => {
      expect(css).toMatch(/@media \(min-width: 1024px\) \{\s*\.ladder-row \{\s*grid-template-columns: minmax\(240px, 1fr\) auto auto;/);
    });
  });
});
```

If v277 R2's `sb-price-ladder` needs a provider (a store or the clock), add it to `providers` here as its
own spec does, and say so in the report.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/instrument-ladder.spec.ts`
Expected: FAIL — `./instrument-ladder` not found.

- [ ] **Step 6: Implement `instrument-ladder.ts` and its SCSS**

`@Component({ selector: 'sb-instrument-ladder', changeDetection: OnPush, imports: [<the sb-price-ladder class>], styleUrl: './instrument-ladder.component.scss' })`,
`readonly facts = input.required<LadderFacts>()`, `protected readonly staleFlag = STALE_FLAG`. Doc comment:
spec v278 §2.3, not interactive, values never ellipsised, stale marks the figure.

```html
<div class="ladder-row" [attr.data-mode]="facts().mode">
  <sb-price-ladder class="bar" [direction]="facts().direction" [stop]="facts().stop" [entry]="facts().entry"
    [target]="facts().target" [price]="facts().marker" [priceKind]="facts().markerKind" [stopMoved]="facts().stopMoved" />
  @for (line of [facts().levels, facts().figures]; track $index) {
    <dl class="values" [class.levels]="$index === 0" [class.figures]="$index === 1">
      @for (fig of line; track fig.id) {
        <div class="fig" [attr.data-fig]="fig.id">
          <dt class="sb-label">{{ fig.label }}</dt>
          <dd class="num" [class.pos]="fig.tone === 'pos'" [class.neg]="fig.tone === 'neg'">
            {{ fig.value }}@if (fig.stale) {<span class="stale-flag">{{ staleFlag }}</span>}
          </dd>
          @if (fig.sub) { <span class="fig-sub">{{ fig.sub }}</span> }
          @if (fig.caption) { <span class="fig-caption">{{ fig.caption }}</span> }
        </div>
      }
    </dl>
  }
</div>
```

SCSS (`@use 'sb' as *;`): `:host { display: block; min-width: 0; }`;
`.ladder-row { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-8); align-items: center; }`;
`.values { display: flex; flex-wrap: wrap; gap: var(--space-6) var(--space-12); margin: 0; }`;
`.fig { display: flex; align-items: baseline; gap: var(--space-6); }`; `.fig dd { margin: 0; }`;
`.fig-sub, .fig-caption, .stale-flag { color: var(--text-muted); font-size: var(--text-micro); }`;
`.stale-flag { margin-inline-start: var(--space-6); }`; then
`@include desktop-up { .ladder-row { grid-template-columns: minmax(240px, 1fr) auto auto; } }`.
No `white-space: nowrap` on `.values` and no `text-overflow` anywhere: a value wraps, it is never cut.

- [ ] **Step 7: Run the specs**

```bash
for s in workspaces/trades/ladder-facts workspaces/trades/instrument-ladder ui/scss-rules workspaces/workspace-consistency; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
```

Expected: PASS, `0 failed`. No route renders the row yet (V278-17 and V278-18 do), so no layout audit runs here.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/trades/ladder-facts.ts frontend/src/app/workspaces/trades/ladder-facts.spec.ts \
  frontend/src/app/workspaces/trades/instrument-ladder.ts frontend/src/app/workspaces/trades/instrument-ladder.component.scss \
  frontend/src/app/workspaces/trades/instrument-ladder.spec.ts
git commit -m "feat(v278): ladder facts and the instrument ladder row"
```

### Task V278-16: Trade detail tabs (Why default, Journal), old ids, toolbar actions, the back slot

**Model:** sonnet — a tab table, a URL-compatibility map and a toolbar recomposition on one page, plus one projected slot on `sb-page`; every rule is pinned by a test per status and per old id.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trade-actions.ts`, `frontend/src/app/workspaces/trades/trade-actions.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts`, `frontend/src/app/workspaces/trades/trade-detail.component.scss`
- Modify: `frontend/src/app/workspaces/trades/trade-detail.spec.ts`, `frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts`
- Modify: `frontend/src/app/ui/page.ts`, `frontend/src/app/ui/page.component.scss`, `frontend/src/app/ui/page.spec.ts` (the `[page-back]` slot; outside the ledger row, reported)

**Interfaces:**
- Consumes: `OverflowItem`, `OverflowMenu` (`sb-overflow-menu`: `items`, `asOf`, `picked`; DOM `button.trigger`, `button.item[data-id]`, `.item.destructive`) from V278-3; `sb-page` toolbar (`.toolbar > .toolbar-left`, `.toolbar-right > sb-as-of-mark, .actions`) from V278-4 as left by V278-5; `Icon` names `collapse`, `close`, `cancelled` (`ui/icon.ts`); `LiveValuesStore.requestRefresh(symbols, snapshots)`; v277 A14 (no `sbTabSlide`).
- Produces:
  - `trade-actions.ts`: `export function visibleAction(status: string): TradeActionKind | null` (the first action of `availableActions(status)` that is not destructive; Delete is the only destructive one); `export function menuActions(status: string): OverflowItem[]` (the other actions, each `adminOnly: true`, Delete `destructive: true` and last). The ledger's `TradeAction` is the existing `TradeActionKind`.
  - `trade-detail.ts`: `LEGACY_TABS = { plan: null, live: null, notes: 'journal', strategy: 'why', overview: null, chart: null }` (`null` = the default tab); tabs `why` (default, never written to the URL) and `journal`.
  - `sb-page`: slot **`[page-back]`** → `div.back.slot`, the first child of `.toolbar`; the toolbar is drawn for a back link alone; below 640 the link stays on row 1 at the left, is at least 44×44px, and its `.back-label` is not displayed (the link's `aria-label` names it). Consumed by V278-18 (and free for V278-24).
  - The trade page's back link, reused verbatim by V278-18: `<a page-back class="back-link sb-hit" routerLink="/trades" aria-label="Back to Trades"><sb-icon name="collapse" /><span class="back-label">Trades</span></a>`.

Spec §2.3: Why is the default tab and is omitted from the URL; `?tab=overview` and `?tab=chart` land on
Why with the chart in view; `notes→journal`, `strategy→why`, `plan` and `live` map to the default; one
test per old and legacy id. Toolbar right: the as-of mark; one visible button, the first non-destructive
action of the current set in its existing order; every other action in `⋯`, Delete last. §1.5: on a
phone the visible button is an icon button named by its label. §1.6: a viewer gets no command and no
empty `⋯`. This task leaves the Overview cards and the chart **above** the tab bar, unchanged, so the
page stays whole until V278-17 moves them into the instrument layout.

- [ ] **Step 1: Gate**

```bash
git grep -n "sbTabSlide" frontend/src/app/ui                          # A14: empty
git grep -n "selector: 'sb-overflow-menu'" frontend/src/app/ui         # V278-3: non-empty
git grep -n "toolbar-left" frontend/src/app/ui/page.ts                 # V278-4/5: non-empty
git grep -n "header\.bar" frontend/src/app/workspaces/trades/trade-detail.spec.ts   # V278-4 moved it: empty
```

Read `trade-detail.ts`, `trade-detail.spec.ts`, `page.ts` and `page.component.scss` as left by v277 R3
and V278-4/5: R3 removed the tab slide and its spec block, and may have changed the title tests.

- [ ] **Step 2: `trade-actions.spec.ts` (failing), then implement**

Append to `trade-actions.spec.ts` (import `menuActions`, `visibleAction`):

```ts
describe('visibleAction and menuActions (v278 §2.3)', () => {
  it.each([
    ['ACTIVE', 'close'], ['PARTIAL', 'close'], ['open', 'close'], ['PENDING', 'cancel'],
    ['CLOSED', null], ['CANCELLED', null], ['EXPIRED', null], ['', null],
  ])('shows %s the first non-destructive action: %s', (status, kind) => {
    expect(visibleAction(status as string)).toBe(kind);
  });

  it.each([['ACTIVE'], ['PENDING'], ['CLOSED']])('puts the rest of %s in the menu, Delete last and destructive', (status) => {
    expect(menuActions(status)).toEqual([{ id: 'delete', label: 'Delete', destructive: true, adminOnly: true }]);
  });

  it('never repeats the visible action in the menu, and loses no action', () => {
    for (const status of ['ACTIVE', 'PARTIAL', 'PENDING', 'CLOSED', 'EXPIRED']) {
      const shown = visibleAction(status);
      const rows = menuActions(status).map((item) => item.id);
      expect(rows).not.toContain(shown);
      expect([...(shown ? [shown] : []), ...rows].sort()).toEqual([...availableActions(status)].sort());
    }
  });
});
```

In `trade-actions.ts` (import `type { OverflowItem } from '../../ui/overflow-menu'`):
`const DESTRUCTIVE: ReadonlySet<TradeActionKind> = new Set(['delete']);`, `visibleAction` and
`menuActions` as in **Interfaces** (a non-destructive row carries no `destructive` key; the rows keep
`availableActions` order with destructive rows moved last). Update the file's doc comment: the detail
page's toolbar, not "the Live tab", is the second place the sentences are needed.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trade-actions.spec.ts`
Expected: FAIL before the functions exist, PASS after.

- [ ] **Step 3: The `[page-back]` slot in `sb-page` — test first**

In `page.spec.ts` add a host
`@Component({ imports: [Page], template: '<sb-page><a page-back class="probe-back" href="/trades" aria-label="Back to Trades">‹<span class="back-label">Trades</span></a><div page-primary>P</div></sb-page>' }) class WithBack {}`
and these tests; in V278-4's `draws no toolbar when it has no tab, no action and no as-of words` test,
change the regex to the selector list with `.back > *` first (`\.back > \*, \.toolbar-left > \*, …` as
left by V278-5):

```ts
it('puts [page-back] first in the toolbar, before its left side (v278 §1.5, §2.3)', async () => {
  const { el } = await render(WithBack);
  const toolbar = el.querySelector('sb-page > .toolbar')!;
  expect([...toolbar.children].map((child) => child.classList[0])).toEqual(['back', 'toolbar-left', 'toolbar-right']);
  expect(toolbar.querySelector('.back > .probe-back')).not.toBeNull();
});

it('leaves the back slot empty on a page without one', async () => {
  const { el } = await render(PrimaryOnly);
  expect(el.querySelector('sb-page > .toolbar > .back')!.matches(':empty')).toBe(true);
});

it('draws the toolbar for a back link alone', () => {
  expect(pageCss).toMatch(/:host ::ng-deep \.toolbar:not\(:has\(\.back > \*, \.toolbar-left > \*/);
});

it('keeps the back link on row 1 at the left on a phone: 44px, its label hidden', () => {
  const phone = pageCss.match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)![1];
  expect(phone).toMatch(/:host ::ng-deep \.back > \* \{[^}]*min-width: 44px;[^}]*min-height: 44px;/);
  expect(phone).toMatch(/:host ::ng-deep \.back \.back-label \{\s*display: none;/);
  expect(phone).not.toMatch(/\.back \{[^}]*order:/);
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/page.spec.ts`
Expected: FAIL — no `.back` child.

Implement: in `page.ts`'s template, `<div class="back slot"><ng-content select="[page-back]" /></div>`
as the first child of `div.toolbar`; the doc comment names the slot (§1.5 row 1, §2.3 `‹ Trades`). In
`page.component.scss`: `.back { display: flex; align-items: center; flex: 0 0 auto; }`; add `.back > *`
first in the empty-toolbar `:has()` list; inside the existing single `@include phone` block add
`:host ::ng-deep .back > * { display: inline-flex; align-items: center; justify-content: center; min-width: 44px; min-height: 44px; }`
and `:host ::ng-deep .back .back-label { display: none; }`. `.back` takes no `order`: with
`.toolbar-left` at `order: 2`, the back link and `.toolbar-right` share row 1, the right side pushed
right by its `margin-left: auto`. Re-run: PASS.

- [ ] **Step 4: Rewrite the trade-detail tests (failing)**

In `trade-detail.spec.ts`, add in the `on sb-page` describe:

```ts
const actions = (el: HTMLElement) => el.querySelector('sb-page .toolbar-right > .actions')!;
const shown = (el: HTMLElement) => [...actions(el).querySelectorAll<HTMLButtonElement>('button.visible-action')];
function menuRows(fixture: ComponentFixture<TradeDetail>, el: HTMLElement): string[] {
  actions(el).querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger')!.click();
  fixture.detectChanges();
  return [...actions(el).querySelectorAll('sb-overflow-menu button.item')].map((row) => row.getAttribute('data-id')!);
}

it.each([
  ['ACTIVE', 'Close', ['refresh', 'delete']], ['PARTIAL', 'Close', ['refresh', 'delete']],
  ['PENDING', 'Cancel plan', ['refresh', 'delete']], ['CLOSED', null, ['delete']],
])('gives %s one visible button (%s) and the rest in the page menu, Delete last', (status, label, rows) => {
  const { fixture, el } = mount(status as string);
  expect(shown(el).map((button) => button.getAttribute('aria-label'))).toEqual(label ? [label] : []);
  expect(menuRows(fixture, el)).toEqual(rows);
  expect(actions(el).querySelector('sb-overflow-menu button.item:last-of-type')!.classList).toContain('destructive');
});

it('opens the hold-to-confirm from the visible button and from the menu row', () => {
  const { fixture, el } = mount('ACTIVE');
  shown(el)[0].click();
  fixture.detectChanges();
  expect(el.querySelector('sb-page sb-confirm-dialog')!.textContent).toContain('Close trade');
  expect(holdValues(fixture)).toEqual([true]);
  fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance.cancelled.emit();
  fixture.detectChanges();
  menuRows(fixture, el);
  actions(el).querySelector<HTMLButtonElement>('button.item[data-id="delete"]')!.click();
  fixture.detectChanges();
  expect(el.querySelector('sb-page sb-confirm-dialog')!.textContent).toContain('Delete trade');
});

it('refreshes the ticker from the Refresh price row', () => {
  const { fixture, el } = mount('ACTIVE');
  menuRows(fixture, el);
  actions(el).querySelector<HTMLButtonElement>('button.item[data-id="refresh"]')!.click();
  expect((TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).requestRefresh).toHaveBeenCalledWith(['AAPL'], []);
});

it('names the visible button for a phone, where only its icon shows (§1.5)', () => {
  const button = shown(mount('ACTIVE').el)[0];
  expect(button.querySelector('sb-icon')).not.toBeNull();
  expect(button.querySelector('.action-label')!.textContent!.trim()).toBe('Close');
  expect(componentCss('app/workspaces/trades/trade-detail.ts'))
    .toMatch(/@media \(max-width: 639px\) \{[^@]*\.action-label \{\s*display: none;/);
});

it('puts the back link to Trades in the page-back slot (§1.5, §2.3)', () => {
  const link = mount().el.querySelector<HTMLAnchorElement>('sb-page .toolbar > .back > a.back-link')!;
  expect(link.getAttribute('href')).toBe('/trades');
  expect(link.getAttribute('aria-label')).toBe('Back to Trades');
  expect(link.querySelector('.back-label')!.textContent!.trim()).toBe('Trades');
});
```

Delete there, replaced by the tests above: `renders no command before the trade has loaded` (keep its
first half: before load, `shown(el)` is empty and the menu trigger is absent), `opens the delete confirm
from the header`, `has no scope bar and no in-page back link` (keep `[page-scope]` absent), and in the
identity describe `offers the %s commands in the header` and `offers Close on a live position` (SR48 is
now the `ACTIVE` row above). In the Why-components describe, `offers Refresh for the ticker while the
trade is live` and `no Refresh on a closed trade` become menu-row checks (`refresh` present for ACTIVE,
absent for CLOSED). In the viewer describe, `header` becomes `actions`; rewrite:

```ts
it('gives the admin the visible Close and Refresh price and Delete in the menu on a live trade', () => {
  const { fixture, el } = mount('why');
  expect(actions(el).querySelectorAll('button.visible-action')).toHaveLength(1);
  expect(menuRows(fixture, el)).toEqual(['refresh', 'delete']);
});

it('leaves a viewer no command and no menu trigger on a live trade (§1.6)', () => {
  signInAs('viewer');
  const { el } = mount('why');
  expect(actions(el).querySelector('button.visible-action')).toBeNull();
  expect(actions(el).querySelector('sb-overflow-menu button.trigger')).toBeNull();
});
```

(`never offers a viewer Delete on a closed trade` stays.) Tabs, in the Why-components describe:

```ts
it('shows Why then Journal, and keeps the Journal body', () => {
  const el = mount('journal');
  expect([...el.querySelectorAll('[role="tab"]')].map((tab) => tab.textContent?.trim())).toEqual(['Why', 'Journal']);
  expect(el.querySelector('.notes .note-field')).toBeTruthy();
});

it.each([
  ['plan', null, 'Why'], ['live', null, 'Why'], ['overview', null, 'Why'], ['chart', null, 'Why'],
  ['notes', 'journal', 'Journal'], ['strategy', 'why', 'Why'],
])('lands old id %s on its tab and rewrites the URL to %s', (old, target, label) => {
  const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
  const el = mount(old);
  expect(el.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toContain(label);
  expect(el.querySelector('sb-plan-chart')).toBeTruthy();
  expect(navigate).toHaveBeenCalledWith([], { queryParams: { tab: target }, queryParamsHandling: 'merge', replaceUrl: true });
});

it.each([undefined, 'unknown'])('falls back to Why without rewriting tab %s', (requested) => {
  const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
  const el = mount(requested as string);
  expect(el.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toContain('Why');
  expect(el.querySelector('sb-why-panel')).toBeTruthy();
  expect(navigate).not.toHaveBeenCalled();
});

it('removes the tab parameter when Why is chosen', () => {
  const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
  const el = mount('journal');
  el.querySelectorAll<HTMLButtonElement>('[role="tab"]')[0].click();
  expect(navigate).toHaveBeenCalledWith([], { queryParams: { tab: null }, queryParamsHandling: 'merge', replaceUrl: true });
});
```

These replace `shows the final tab labels…`, `renders and replaces legacy tab %s immediately`, `falls
back to Overview…` and `removes the tab parameter when Overview is selected`. In `loads the registry only
on first arrival at Why`, mount with `tab = 'journal'` (expectNone), then `setInput('tab', undefined)`
(expectOne, flush), then `'journal'` and `undefined` again (expectNone). Elsewhere, every `mount(...)`
or `setInput('tab', …)` that passes `'overview'` or `'chart'` without testing an old id passes `'why'`
instead (the helpers' default too), and `hosts all Overview cards…` drops its `sb-why-panel` null line.
In `trade-detail.memory.spec.ts`, drop the `setInput('tab', 'why')` line: Why is the default, and the
golden's `memoryContains` (`three-week base`) must hold without it.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trade-detail.spec.ts`
Expected: FAIL — four tabs, buttons in `[page-actions]`, no back link.

- [ ] **Step 5: Implement in `trade-detail.ts` and its SCSS**

- `LEGACY_TABS` as in **Interfaces**; `TABS = [{ id: 'why', label: 'Why' }, { id: 'journal', label: 'Journal' }]`; `activeTab` falls back to `'why'` (for a missing, unknown or legacy-`null` id); `goToTab` writes `tab: tab === 'why' ? null : tab`. The legacy-rewrite effect is unchanged.
- Imports: add `RouterLink`, `Icon`, `IconName`, `OverflowMenu`, `OverflowItem`, `visibleAction`, `menuActions`, `LiveValuesStore`; drop `MarketRefresh`, `IfAdminDirective`, `actionsFor`, and `TabSlide` if R3 left it.
- `const ACTION_ICONS: Readonly<Record<'close' | 'cancel', IconName>> = { close: 'close', cancel: 'cancelled' };`
- `protected readonly shownAction = computed(() => { const t = this.store.trade(); return t ? visibleAction(t.status) : null; });`
- `protected readonly menuItems = computed<OverflowItem[]>(…)`: empty before the trade loads; else `{ id: 'refresh', label: 'Refresh price', adminOnly: true }` when `refreshSymbols()` is non-empty, then `menuActions(trade.status)`.
- `protected onPicked(id: string): void` — `'refresh'` calls `this.live.requestRefresh(this.refreshSymbols(), [])`; any other id calls `ask(id as TradeActionKind)`.

Template head of `sb-page` (replacing the `*sbIfAdmin` actions element):

```html
<a page-back class="back-link sb-hit" routerLink="/trades" aria-label="Back to Trades">
  <sb-icon name="collapse" /><span class="back-label">Trades</span>
</a>
<div page-actions class="page-actions">
  @if (session.isAdmin() && shownAction(); as kind) {
    <button sb-button variant="secondary" type="button" class="visible-action sb-hit"
            [attr.aria-label]="actionLabels[kind]" (click)="ask(kind)">
      <sb-icon [name]="actionIcons[kind]" /><span class="action-label">{{ actionLabels[kind] }}</span>
    </button>
  }
  <sb-overflow-menu [asOf]="true" [items]="menuItems()" (picked)="onPicked($event)" />
</div>
```

`shownAction()` is never `'delete'`, so `actionIcons[kind]` needs a narrowing cast or a
`kind === 'close' ? 'close' : 'cancelled'` expression; pick one. In `page-primary`, move the `overview`
case's `div.grid-host` (unchanged, under `@if (store.trade(); as trade)`) and the `chart` case's
`div.chart` out of the `@switch` to just before `<sb-tab-bar>`; the switch keeps `journal` and `why`.
SCSS: `.back-link { display: inline-flex; align-items: center; gap: var(--space-6); color: var(--text-secondary); text-decoration: none; }`,
`.visible-action { display: inline-flex; align-items: center; gap: var(--space-6); }`, and
`@include phone { .action-label { display: none; } }`. Update the class doc comment: Why and Journal tabs,
one visible command, the rest in `⋯`, the back link (spec v278 §2.3).

- [ ] **Step 6: Run the specs**

```bash
for s in workspaces/trades/trade-actions workspaces/trades/trade-detail workspaces/trades/trade-detail.memory \
         ui/page ui/async-coverage workspaces/workspace-consistency; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
```

Expected: PASS, `0 failed`.

- [ ] **Step 7: Three widths**

`node frontend/scripts/layout-audit.mjs --only /trades/:id --widths 390,768,1024,1440 --theme desk`
Expected: exit 0, or only findings `main` already had there. In the 390 shot, row 1 is `‹`, the visible
icon button and `⋯`, with no sideways page scroll; `?tab=chart` shows Why with the chart above the tabs.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/trades/trade-actions.ts frontend/src/app/workspaces/trades/trade-actions.spec.ts \
  frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.component.scss \
  frontend/src/app/workspaces/trades/trade-detail.spec.ts frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts \
  frontend/src/app/ui/page.ts frontend/src/app/ui/page.component.scss frontend/src/app/ui/page.spec.ts
git commit -m "feat(v278): trade detail Why and Journal tabs, one visible command, back slot on sb-page"
```

### Task V278-17: Trade detail on the instrument layout

**Model:** sonnet — recomposes one page's template into V278-14's slots with V278-15's ladder and a chart fill mode; many existing assertions move, none of the data logic changes.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts`, `frontend/src/app/workspaces/trades/trade-detail.component.scss`, `frontend/src/app/workspaces/trades/trade-detail.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.ts`, `frontend/src/app/workspaces/trades/why/plan-chart.component.scss`, `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts` (fill mode; outside the ledger row, reported)
- Modify: `frontend/src/app/workspaces/trades/why-areas.ts`, `frontend/src/app/workspaces/trades/why-areas.spec.ts` (drop `OVERVIEW_AREAS`, whose only reader goes; reported)

(The outcome-tile trim and the strip's deletion are V278-17b.)

**Interfaces:**
- Consumes: `sb-instrument-layout` slots `[instrument-identity]`, `[instrument-ladder]`, `[instrument-lead]`, `[instrument-chart]`, `[instrument-facts]`, `[instrument-tabs]` and `--instrument-chart-h` (V278-14); `ladderFacts`, `LadderFacts`, `InstrumentLadder` (V278-15); V278-16's tabs, toolbar and back link; `ViewportService.isPhone`; `PAPER_FILLS_LINE` (`outcome-tiles.ts`); v277 A10 `stalePrice` (signature in V278-15's report) and A12 (`sb-chart-toolbar` in `plan-chart.ts`).
- Produces:
  - `PlanChart.fill = input(false)`: host class `fill`; the chart takes its parent's height (toolbar on top, the frame the rest). Consumed by V278-18.
  - The facts-column foot `p.facts-foot` (text `PAPER_FILLS_LINE`, last child of `[instrument-facts]`, spans every column of the tablet grid) and its SCSS rule, which V278-18 copies.
  - Phone disclosures `details.fact-disclosure[data-card="position"|"outcome"]`, Outcome open by default only on a closed trade.

Spec §2.3: identity row (not a heading), ladder row, chart 8 of 12 from 1024 and always visible
(`clamp(320px, 52vh, 640px)`, 300px on a phone), facts column 4 of 12 with the Plan, Position and
Outcome cards stacked (no Position card without a position), tabs under the chart. Phone order:
identity, ladder, Plan card, chart, tab bar (sticky); Position and Outcome as one-line disclosures, open
by default only on a closed trade (Outcome). Index Handoff 3: `PAPER_FILLS_LINE` is the facts column's
last line. Handoff 13: chips beside the chart move into its toolbar, if any exist.

- [ ] **Step 1: Gate**

```bash
git grep -n "selector: 'sb-instrument-layout'" frontend/src/app/ui                    # V278-14: non-empty
git grep -n "selector: 'sb-instrument-ladder'" frontend/src/app/workspaces/trades       # V278-15: non-empty
git grep -ln "sb-chart-toolbar" frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts   # A12: both
git grep -n "export function stalePrice" frontend/src/app/ui/attention/attention.ts     # A10: non-empty
git grep -n "metric-chip" frontend/src/app/workspaces/trades/trade-detail.ts            # Handoff 13
git grep -n "OVERVIEW_AREAS" frontend/src/app                                           # why-areas.ts, its spec, trade-detail.ts only
```

Handoff 13: if every `sb-metric-chip` hit sits in the Journal case (the excursions), nothing moves into
the chart toolbar; say so in the report. A chip rendered beside `sb-plan-chart` moves into
`sb-chart-toolbar` through whatever slot v277 R3 gave it, and the report names it.

- [ ] **Step 2: The chart fill mode — test first**

In `plan-chart.spec.ts`, with its existing mount helper and `componentCss`:

```ts
it('fills its parent in fill mode: the toolbar on top, the frame takes the rest (v278 §2.3)', () => {
  const css = componentCss('app/workspaces/trades/why/plan-chart.ts');
  expect(css).toMatch(/:host\(\.fill\) \{[^}]*display: flex;[^}]*flex-direction: column;[^}]*height: 100%;/);
  expect(css).toMatch(/:host\(\.fill\) ::ng-deep sb-chart-container \{[^}]*flex: 1 1 0;[^}]*min-height: 0;/);
  expect(css).toMatch(/:host\(\.fill\) ::ng-deep sb-chart-container > \.frame \{[^}]*flex: 1 1 0;[^}]*min-height: 0;/);
});

it('takes the fill class only when asked', () => {
  const fixture = mount('AAPL', null);
  const host = fixture.nativeElement as HTMLElement;
  expect(host.classList).not.toContain('fill');
  fixture.componentRef.setInput('fill', true);
  fixture.detectChanges();
  expect(host.classList).toContain('fill');
});
```

Implement: `readonly fill = input(false);`, host `{ '[class.fill]': 'fill()' }`; in
`plan-chart.component.scss`:
`:host(.fill) { display: flex; flex-direction: column; height: 100%; min-height: 0; }`,
`:host(.fill) ::ng-deep sb-chart-container { display: flex; flex-direction: column; flex: 1 1 0; min-height: 0; }`,
`:host(.fill) ::ng-deep sb-chart-container > .frame { flex: 1 1 0; min-height: 0; }`, with a comment:
the container binds a pixel height inline; a column flex item with a zero basis ignores it, and the
chart (`autoSize`) follows the frame. The default (520px, the compact 300px) is unchanged.

- [ ] **Step 3: Rewrite the trade-detail layout tests (failing)**

Add a describe `TradeDetail on the instrument layout (v278 §2.3)` with the Why-components providers
and `mount(tab, detail, status, overrides)` helper, plus:

```ts
const layout = (el: HTMLElement) => el.querySelector('sb-page [page-primary] sb-instrument-layout')!;
const ladderOf = (fixture: ComponentFixture<TradeDetail>) =>
  (fixture.debugElement.query(By.directive(InstrumentLadder)).componentInstance as InstrumentLadder).facts();

it('slots identity, ladder, Plan card, chart, facts and tabs into the layout', () => {
  const el = mount('why');
  const root = layout(el);
  expect(root.querySelector('[instrument-identity] .trade-title .ticker')!.textContent).toBe('AAPL');
  expect(root.querySelector('[instrument-ladder] sb-instrument-ladder')).toBeTruthy();
  expect(root.querySelector('[instrument-lead] sb-trade-plan-card')).toBeTruthy();
  expect(root.querySelector('[instrument-chart] sb-plan-chart')).toBeTruthy();
  const facts = root.querySelector('[instrument-facts]')!;
  expect([...facts.children].map((card) => card.tagName.toLowerCase())).toEqual(['sb-trade-position-card', 'sb-trade-outcome-card', 'p']);
  expect(facts.lastElementChild!.classList).toContain('facts-foot');
  expect(facts.lastElementChild!.textContent).toContain('Paper fills at plan levels; real fills and slippage may differ.');
  expect(root.querySelector('[instrument-tabs] > sb-tab-bar:first-child')).toBeTruthy();
  expect(el.querySelector('sb-page [page-kpis]')).toBeNull();
  expect(el.querySelector('sb-outcome-strip, .overview-grid')).toBeNull();
});

it('keeps the chart drawn, filling its slot, on the Journal tab', () => {
  const el = mount('journal');
  expect(layout(el).querySelector('[instrument-chart] sb-plan-chart.fill')).toBeTruthy();
});

it('draws no Position card for a plan that has not filled', () => {
  const facts = layout(mount('why', DETAIL, 'PENDING')).querySelector('[instrument-facts]')!;
  expect(facts.querySelector('sb-trade-position-card')).toBeNull();
  expect(facts.querySelector('sb-trade-outcome-card')).toBeTruthy();
});

it('names the trade in an identity row that is not a heading (the bar h1 is)', () => {
  const identity = layout(mount('why')).querySelector('[instrument-identity]')!;
  expect(identity.querySelector('[role="heading"], h1, h2, h3')).toBeNull();
});
```

Ladder feed, one test per status group (fixture-based mount, same flush):

```ts
it.each([
  ['ACTIVE', 'open', ['live-r', 'held']], ['PENDING', 'pending', ['expires']],
  ['CLOSED', 'closed', ['result', 'pnl', 'exit', 'held']], ['CANCELLED', 'unfilled', ['status', 'fill']],
])('feeds the ladder the %s facts', (status, mode, ids) => {
  const fixture = mountFixture('why', DETAIL, status as string);
  const facts = ladderOf(fixture);
  expect(facts.mode).toBe(mode);
  expect(facts.figures.map((figure) => figure.id)).toEqual(ids);
});

it('marks a stale Live R on the ladder itself', () => {
  const el = mount('why', DETAIL, 'ACTIVE', { current_price_stale: true });
  expect(el.querySelector('sb-instrument-ladder .fig[data-fig="live-r"] .stale-flag')).toBeTruthy();
});

it('says Stop moved and shows what is left once TP1 has banked', () => {
  const fixture = mountFixture('why', { ...DETAIL, legs_realized: [{ fraction: 0.5, exit_price: 110, r: 2, reason: 'tp1' }] },
    'PARTIAL', { exit_price: 110, stop_loss: 101, target: 118, open_shares: 5 });
  const facts = ladderOf(fixture);
  expect(facts.levels[0].label).toBe('Stop moved');
  expect(facts.figures.map((figure) => figure.id)).toContain('remaining');
});
```

(`mountFixture` is `mount` returning the fixture; add it beside `mount`. The spec imports `InstrumentLadder` from `./instrument-ladder`, `ViewportService` from `../../ui/breakpoints`.) Phone disclosures — a
describe whose providers add `{ provide: ViewportService, useValue: { isPhone: signal(true) } }` (if
another component on the page reads more of `ViewportService`, give the fake those signals too):

```ts
it.each([['ACTIVE', false], ['CLOSED', true]])('on a phone, folds Position and Outcome into disclosures (%s: Outcome open %s)', (status, open) => {
  const facts = layout(mount('why', DETAIL, status as string)).querySelector('[instrument-facts]')!;
  const position = facts.querySelector<HTMLDetailsElement>('details.fact-disclosure[data-card="position"]')!;
  const outcome = facts.querySelector<HTMLDetailsElement>('details.fact-disclosure[data-card="outcome"]')!;
  expect(position.querySelector('summary')!.textContent!.trim()).toBe('Position');
  expect(position.open).toBe(false);
  expect(outcome.open).toBe(open);
  expect(layout(mount('why', DETAIL, status as string)).querySelector('[instrument-lead] details')).toBeNull();
});
```

Delete with the strip and the Overview grid, each replaced above: `renders the %s strip directly after
the header on every tab`, `renders the %s outcome progress bar…`, `keeps a partial runner open and
separates its banked result` (its banked half is V278-15's `banked` figure), `flags a stale current
price…`, `stop and target proximity carry the price age`, `does not flag a fresh current price…`,
`excludes synthetic created reasons from an unfilled strip`, `hosts all Overview cards in reading order
and responsive grid areas`, `keeps identity then the outcome strip as the summary…`, and in the banked
describe the strip-only text checks (`110.00 … in the strip`, `Banked tile` tests move to the ladder's
`banked` figure: `ladderOf(fixture).figures` has `banked` once TP1 filled and not before). Rewrite
`hosts the plan chart on the Chart tab` and `hands the chart tab…` to mount `'why'` and assert the same
on the always-drawn chart. In the `responsive card layout (v166 TD11)` describe, the container and area
rules stay for the Why grid; keep them. Selector moves: `header.head` → `div.head` (the identity
wrapper inside `[instrument-identity]`), `[page-kpis]` → `[instrument-identity]`.

In `why-areas.spec.ts` delete the `OVERVIEW_AREAS` expectations; in `why-areas.ts` delete the constant.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trade-detail.spec.ts`
Expected: FAIL — no `sb-instrument-layout`.

- [ ] **Step 4: Implement in `trade-detail.ts`**

Imports: add `InstrumentLayout`, `InstrumentLadder`, `ladderFacts`, `LadderFacts`, `ViewportService`,
`stalePrice`, `PAPER_FILLS_LINE`, `StripContext`, `TradeRow`; drop `OutcomeStrip`, `outcomeTiles`,
`OVERVIEW_AREAS`. Replace `stripTiles` with `private stripContext(trade: TradeRow): StripContext` (the
same object literal) and:

```ts
protected readonly phone = inject(ViewportService).isPhone;
protected readonly paperFillsLine = PAPER_FILLS_LINE;
protected readonly showPosition = computed(() => this.outcomeGroup() === 'open' || this.outcomeGroup() === 'closed');
protected readonly ladder = computed<LadderFacts | null>(() => {
  const trade = this.store.trade();
  if (!trade) return null;
  const stale = trade.current_price_stale === true || stalePrice(/* the one-row arguments A10 takes */);
  return ladderFacts(this.stripContext(trade), trade.current_price ?? null, stale);
});
```

`page-primary` becomes one element, `div.detail`, holding one `sb-instrument-layout`:

```html
<div page-primary class="detail">
  <sb-instrument-layout>
    <div instrument-identity>
      <div class="head"><!-- arrival banner, then .identity / error / p.loading-title, as today, minus role="heading" and aria-level --></div>
    </div>
    <div instrument-ladder>@if (ladder(); as facts) {<sb-instrument-ladder [facts]="facts" />}</div>
    <div instrument-lead>@if (planFigures(); as figures) {<sb-trade-plan-card [figures]="figures" />}</div>
    <div instrument-chart>
      <sb-plan-chart [fill]="true" [ticker]="store.trade()?.ticker ?? null" [tradeId]="store.trade()?.id ?? null"
                     [trade]="store.trade()" [journal]="store.journal()" [partialAt]="partialAt()" />
    </div>
    <div instrument-facts class="facts">
      @if (store.trade(); as trade) {
        @if (showPosition() && positionFigures(); as figures) {
          @if (phone()) {
            <details class="fact-disclosure" data-card="position"><summary>Position</summary><sb-trade-position-card [figures]="figures" /></details>
          } @else {<sb-trade-position-card [figures]="figures" />}
        }
        @if (phone()) {
          <details class="fact-disclosure" data-card="outcome" [open]="outcomeGroup() === 'closed'"><summary>Outcome</summary><!-- outcome card --></details>
        } @else {<!-- sb-trade-outcome-card with today's inputs -->}
        <p class="facts-foot">{{ paperFillsLine }}</p>
      }
    </div>
    <div instrument-tabs class="tab-body">
      <!-- V278-16's sb-tab-bar, then the sb-async with the why / journal switch, unchanged -->
    </div>
  </sb-instrument-layout>
</div>
```

The Outcome card keeps today's inputs (`group`, `direction`, `target2`, `stopLoss`, `legs`, `timeline`).
No whitespace-only text between a slot element's tags and its `@if` (`.slot:empty` must hold when
nothing renders). The `p.loading-title` stays hand-rolled (async-coverage G1). Update the class doc
comment: the instrument layout of spec v278 §2.3, chart always drawn, Why and Journal under it.

SCSS: delete `.summary`, the `.grid-host`/`.card-grid` rules only the Overview grid used (keep what the
Why grid uses: `why-areas` container queries stay), and `.overview-grid`; add:

```scss
.detail { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap); min-width: 0; }
.facts { display: grid; gap: var(--space-12); }
/* Index Handoff 3: the paper-fills caveat closes the facts column; on a tablet it spans the 3 columns. */
.facts-foot { grid-column: 1 / -1; margin: 0; color: var(--text-muted); font-size: var(--text-micro); }
.fact-disclosure > summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; font-size: var(--text-table); }
```

- [ ] **Step 5: Run the specs**

```bash
for s in workspaces/trades/trade-detail workspaces/trades/trade-detail.memory workspaces/trades/why/plan-chart \
         workspaces/trades/why-areas ui/async-coverage ui/headings workspaces/workspace-consistency; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
```

Expected: PASS, `0 failed`.

- [ ] **Step 6: Three widths and the budget**

```bash
node frontend/scripts/layout-audit.mjs --only /trades/:id --widths 390,768,1023,1024,1280,1440 --measure primary-top --theme desk
node frontend/scripts/layout-audit.mjs --only /trades/:id --widths 390,1440 --theme desk --open fullscreen
```

Expected: exit 0 (or only findings `main` had), the primary block's top within the §1.1 budget. In the
shots: 1440, chart 8 columns with the facts column beside it and tabs under it; 1023 and 768, the cards
in three columns under the chart; 390, identity, ladder (bar, then Stop/Entry/Target, then Live R and
the deadline, nothing cut), Plan card, a 300px chart, the sticky tab bar, Position and Outcome folded.
The fullscreen open still works from the chart toolbar.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.component.scss \
  frontend/src/app/workspaces/trades/trade-detail.spec.ts frontend/src/app/workspaces/trades/why/plan-chart.ts \
  frontend/src/app/workspaces/trades/why/plan-chart.component.scss frontend/src/app/workspaces/trades/why/plan-chart.spec.ts \
  frontend/src/app/workspaces/trades/why-areas.ts frontend/src/app/workspaces/trades/why-areas.spec.ts
git commit -m "feat(v278): trade detail on the instrument layout, chart always drawn"
```

### Task V278-17b: Trim the outcome tiles to what the ladder reads; delete the outcome strip

**Model:** haiku — dead-code removal after V278-17: one component and its SCSS deleted, the tile builder trimmed to the ids V278-15 reads, three specs edited; no behaviour on screen changes.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/outcome-tiles.ts`, `frontend/src/app/workspaces/trades/outcome-tiles.spec.ts`
- Delete: `frontend/src/app/workspaces/trades/outcome-strip.ts`, `frontend/src/app/workspaces/trades/outcome-strip.component.scss`
- Modify: `frontend/src/app/ui/headings.spec.ts` (the `outcome-strip.component.scss` row), `frontend/src/app/workspaces/trades/quote-line.spec.ts` (the `outcome-strip.ts` pin)

**Interfaces:**
- Consumes: V278-17 (nothing renders `sb-outcome-strip`); V278-15's `ladderFacts`, which reads open tiles `held` and `banked`, pending `expires`, closed `result` / `pnl` / `exit` / `held`, unfilled `status` / `fill`, and `COST_CAPTION`, `STALE_FLAG`, `PAPER_FILLS_LINE`.
- Produces: `OutcomeTile` = `{ id: string; label: string; value: string; sub: string | null; tone: Tone; costCaption: boolean }`; the open builder returns `held`, then `banked` when TP1 has filled; `StripIndicator` and the `price`, `unrealised` and `progress` tiles are gone. `StripContext`, `outcomeTiles`, `COST_CAPTION`, `PAPER_FILLS_LINE`, `STALE_FLAG` keep their names and shapes.

Global Constraints (tests): a feature no longer used is deleted with its tests, never left dead. The
strip's price, unrealised and progress tiles now live on the ladder (marker, Live R with its stale
mark) and in the page's as-of mark; the v201 per-tile price age (`asOf`, `refreshing`, `error`) had
only the strip as a reader.

- [ ] **Step 1: Gate**

```bash
git grep -n "sb-outcome-strip\|OutcomeStrip\|outcome-strip" frontend/src/app
```

Expected: only `outcome-strip.ts` itself, `headings.spec.ts:20` and `quote-line.spec.ts:67` (as numbered
on `main`). Any other hit is a reader V278-17 missed: stop `BLOCKED:` with the output.

```bash
git grep -n "\.indicator\|\.asOf\|StripIndicator\|'progress'\|'unrealised'\|'price'" frontend/src/app/workspaces/trades/ladder-facts.ts frontend/src/app/workspaces/trades/trade-detail.ts
```

Expected: empty (nothing outside the strip reads the fields this task removes).

- [ ] **Step 2: Rewrite `outcome-tiles.spec.ts` (failing)**

Delete the `outcomeTiles price age (v201)` describe and the
`names the target the %s price tile measures to` test (their tiles go). Add:

```ts
it('gives an open trade Held with its time exit, and nothing the ladder draws itself', () => {
  const tiles = outcomeTiles(context('ACTIVE'));
  expect(tiles.map((tile) => tile.id)).toEqual(['held']);
  expect(tiles[0].sub).toBe('time exit in 4d');
});

it('adds the banked leg after Held once TP1 has filled', () => {
  const ctx = context('PARTIAL');
  ctx.banked = { fraction: 0.5, exitPrice: 110, r: 2, reason: 'tp1' };
  expect(outcomeTiles(ctx).map((tile) => tile.id)).toEqual(['held', 'banked']);
});

it('carries no per-tile price age or indicator any more', () => {
  for (const status of ['ACTIVE', 'PARTIAL', 'PENDING', 'CLOSED', 'CANCELLED']) {
    for (const tile of outcomeTiles(context(status))) {
      expect(Object.keys(tile).sort()).toEqual(['costCaption', 'id', 'label', 'sub', 'tone', 'value']);
    }
  }
});
```

In the remaining tests, the open-trade expectations that index into the old four tiles
(`tiles[3].sub` for the time exit) read the `held` tile by id. `handles omitted fixture values` keeps its
assertion (an ACTIVE row's first tile is now `held`, whose missing value is `ABSENT` too).

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/outcome-tiles.spec.ts`
Expected: FAIL — the open builder still returns `price` first.

- [ ] **Step 3: Trim `outcome-tiles.ts`**

- `OutcomeTile` as in **Interfaces**; `tile()` builds that shape (drop `stale`, `indicator`, `asOf`, `refreshing`, `error`).
- Delete `StripIndicator`.
- `openTiles(ctx)`: `[tile('held', 'Held', held(t.held_hours), { sub: days === null ? null : `time exit in ${days}d` })]`, then `bankedTile(ctx)` when non-null. Drop the now-unused locals and imports (`pctFrom` stays: the pending builder uses it).
- The file's doc comment: the tiles feed the ladder row (`ladder-facts.ts`, spec v278 §2.3), not a strip.

- [ ] **Step 4: Delete the strip and its pins**

```bash
git rm frontend/src/app/workspaces/trades/outcome-strip.ts frontend/src/app/workspaces/trades/outcome-strip.component.scss
```

In `headings.spec.ts`, delete the row `['app/workspaces/trades/outcome-strip.component.scss', '.tile-value']`.
In `quote-line.spec.ts`, the test `watchlist price and the trade detail price tile carry their age
through sb-market-value (v201)` becomes `watchlist price carries its age through sb-market-value (v201)`
and loses its `outcome-strip.ts` line (the watchlist line stays as left by v277 R2; if R2 already
rewrote it, keep R2's form).

- [ ] **Step 5: Run the specs**

```bash
for s in workspaces/trades/outcome-tiles workspaces/trades/ladder-facts workspaces/trades/trade-detail \
         workspaces/trades/quote-line ui/headings ui/async-coverage; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
```

Expected: PASS, `0 failed`. (The complexity gate measures Python only; the trimmed builders only lose branches.)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/trades/outcome-tiles.ts frontend/src/app/workspaces/trades/outcome-tiles.spec.ts \
  frontend/src/app/ui/headings.spec.ts frontend/src/app/workspaces/trades/quote-line.spec.ts
git commit -m "refactor(v278): outcome tiles feed the ladder only; delete the outcome strip"
```

### Task V278-18: Plan detail on the instrument layout, Why/Path tabs

**Model:** sonnet — the second consumer of the instrument layout: the same slots as V278-17 with the plan's own cards, a new two-tab URL parameter, and rewritten position tests.

**Files:**
- Modify: `frontend/src/app/workspaces/plans/plan-detail.ts`, `frontend/src/app/workspaces/plans/plan-detail.component.scss`
- Modify: `frontend/src/app/workspaces/plans/plan-detail.spec.ts`, `frontend/src/app/workspaces/plans/plan-detail.memory.spec.ts`

**Interfaces:**
- Consumes: `sb-instrument-layout` slots (V278-14); `ladderFacts`, `InstrumentLadder` (V278-15); `[page-back]` and the back link markup (V278-16); `PlanChart.fill`, the `p.facts-foot` rule (V278-17); `OverflowMenu` (V278-3); `PAPER_FILLS_LINE`, `StripContext` (`trades/outcome-tiles.ts`); `Tab`, `TabBar` (`ui/layout.ts`); v277 A10 `stalePrice`.
- Produces: `export const PLAN_TABS: Tab[] = [{ id: 'why', label: 'Why' }, { id: 'path', label: 'Path' }]`; `PlanDetail.tab = input<string>()` (bound from `?tab=` by `withComponentInputBinding`); Why is the default and never written to the URL; an unknown id renders Why and leaves the URL alone (index Handoff 5).

Spec §2.3: plan detail uses the trade layout — identity, a ladder drawn from its planned levels (no live
marker on a pending plan unless a price exists), the chart, a facts column of Levels (with the
short-order notes), "If it gets there" (PENDING only), Sizing (PENDING only, as today) and the expiry
line; tabs Why and Path (the outcome path it already draws). The 220px auto-fit grid is deleted. The
page stays read-only: its toolbar holds the back link and the page `⋯` with no row (drawn on a phone
only, for the as-of line, index Handoff 8). Levels is the `[instrument-lead]` card. The strings
`quote-line.spec.ts` pins (`Alert price: {{ quoteLine(store.detail()?.quote ?? null) }}` and
`@if (quoteLabel(store.detail()?.quote ?? null); as label)`) stay verbatim in the identity row.

- [ ] **Step 1: Gate**

```bash
git grep -n "readonly fill = input" frontend/src/app/workspaces/trades/why/plan-chart.ts   # V278-17: non-empty
git grep -n "facts-foot" frontend/src/app/workspaces/trades/trade-detail.component.scss  # V278-17: non-empty
git grep -n "page-back" frontend/src/app/ui/page.ts                                        # V278-16: non-empty
```

Read `plan-detail.ts` and `plan-detail.spec.ts` as left by v277 R3 (the title tests may have moved to
the bar's `<h1>`; keep R3's form).

- [ ] **Step 2: Rewrite `plan-detail.spec.ts` (failing)**

In the `PlanDetail` describe, give `mount(id, tab?: string)` a `tab` that it sets with
`fixture.componentRef.setInput('tab', tab)` when given, and `render(status, overrides, detail, tab?)`
passes it on. Add, importing `InstrumentLadder` and `PLAN_TABS`:

```ts
const layout = (el: HTMLElement) => el.querySelector('sb-page [page-primary] sb-instrument-layout')!;

it('slots identity, ladder, Levels, chart, facts and the tabs into the layout (v278 §2.3)', () => {
  const el = render('PENDING');
  const root = layout(el);
  expect(root.querySelector('[instrument-identity] .plan-title .ticker')!.textContent).toBe('AAPL');
  expect(root.querySelector('[instrument-identity] [role="heading"]')).toBeNull();
  expect(root.querySelector('[instrument-ladder] sb-instrument-ladder')).toBeTruthy();
  expect(root.querySelector('[instrument-lead] .order-block sb-levels-block')).toBeTruthy();
  expect(root.querySelector('[instrument-chart] sb-plan-chart.fill')).toBeTruthy();
  const facts = root.querySelector('[instrument-facts]')!;
  expect([...facts.children].map((child) => child.tagName.toLowerCase() + (child.classList[0] ? '.' + child.classList[0] : '')))
    .toEqual(['sb-if-it-gets-there', 'sb-sizing-panel', 'div.timing-lines', 'a.record-link', 'p.facts-foot']);
  expect(facts.textContent).toContain('Expires 2026-10-12 at the close (ET) (3 bars left)');
  expect(facts.lastElementChild!.textContent).toContain('Paper fills at plan levels; real fills and slippage may differ.');
  expect(root.querySelector('[instrument-tabs] > sb-tab-bar:first-child')).toBeTruthy();
  expect(el.querySelector('sb-page [page-kpis]')).toBeNull();
});

it('draws a filled plan without the PENDING-only cards', () => {
  const facts = layout(render('ACTIVE')).querySelector('[instrument-facts]')!;
  expect(facts.querySelector('sb-if-it-gets-there, sb-sizing-panel')).toBeNull();
  expect(facts.querySelector('a.record-link')!.getAttribute('href')).toBe(`/trades/${PLAN_ID}`);
});

it('draws no live marker on a pending plan without a price, and its Expires deadline', () => {
  const fixture = mount(PLAN_ID);
  backend.expectOne(`/api/v1/trades/${PLAN_ID}`).flush(planResponse('PENDING', { current_price: null }));
  fixture.detectChanges();
  const facts = (fixture.debugElement.query(By.directive(InstrumentLadder)).componentInstance as InstrumentLadder).facts();
  expect([facts.mode, facts.marker]).toEqual(['pending', null]);
  expect(facts.figures.map((figure) => figure.id)).toEqual(['expires']);
});

it('shows Why then Path, Why by default, without touching the URL', () => {
  const el = render('ACTIVE');
  expect([...el.querySelectorAll('[role="tab"]')].map((tab) => tab.textContent?.trim())).toEqual(['Why', 'Path']);
  expect(el.querySelector('[role="tab"][aria-selected="true"]')!.textContent).toContain('Why');
  expect(el.querySelector('sb-why-panel')).toBeTruthy();
  expect(el.querySelector('sb-outcome-path')).toBeNull();
  expect(navigate).not.toHaveBeenCalled();
});

it.each([['path', 'Path', true], ['unknown', 'Why', false]])('opens ?tab=%s on %s, never rewriting the URL', (tab, label, path) => {
  const el = render('ACTIVE', {}, {}, tab);
  expect(el.querySelector('[role="tab"][aria-selected="true"]')!.textContent).toContain(label);
  expect(!!el.querySelector('sb-outcome-path')).toBe(path);
  expect(navigate).not.toHaveBeenCalled();
});

it.each([[1, 'path'], [0, null]])('writes tab %s to the URL as %s, Why omitted', (index, value) => {
  const el = render('ACTIVE', {}, {}, 'path');
  el.querySelectorAll<HTMLButtonElement>('[role="tab"]')[index].click();
  expect(navigate).toHaveBeenLastCalledWith([], { queryParams: { tab: value }, queryParamsHandling: 'merge', replaceUrl: true });
});

it('names its two tabs once', () => {
  expect(PLAN_TABS.map((tab) => tab.id)).toEqual(['why', 'path']);
});
```

Rewrite `renders an ACTIVE plan: header, levels, Why panel, chart, outcome path, record link`: drop
the `sb-outcome-path` line (the Path tab test covers it), keep the rest. In the `on sb-page` describe,
`stays read-only: no header actions, no scope bar, no in-page back link` becomes:

```ts
it('stays read-only: a back link, no command, no menu trigger on a desktop, no scope bar', () => {
  const { el } = mount();
  const link = el.querySelector<HTMLAnchorElement>('sb-page .toolbar > .back > a.back-link')!;
  expect([link.getAttribute('href'), link.getAttribute('aria-label')]).toEqual(['/trades', 'Back to Trades']);
  expect(el.querySelector('sb-page .toolbar-right > .actions button:not(sb-overflow-menu button)')).toBeNull();
  expect(el.querySelector('sb-page sb-overflow-menu button.trigger')).toBeNull();
  expect(el.querySelector('[page-scope]')).toBeNull();
  expect(el.querySelector('sb-page button.danger, sb-page button.danger-quiet')).toBeNull();
});
```

`keeps the plan header as the summary and the plan body as the primary panel` is deleted (the slot test
above replaces it). The `plan-detail panels on a phone` describe is deleted with the grid; in its place:

```ts
describe('plan-detail has no auto-fit grid of its own (v278 §2.3)', () => {
  it('leaves the columns to sb-instrument-layout', () => {
    const css = componentCss('app/workspaces/plans/plan-detail.ts');
    expect(css).not.toContain('minmax(220px');
    expect(css).not.toMatch(/\.panels \{/);
    expect(ruleBody(css, '.facts-foot')).toContain('grid-column: 1 / -1;');
  });
});
```

In `plan-detail.memory.spec.ts`, `memoryContains` becomes `['Price reclaimed the 50-day.', 'Open the full
trade record']`: Why (the default tab) and the facts column both come back from memory.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/plans/plan-detail.spec.ts`
Expected: FAIL — no `sb-instrument-layout`, no tabs.

- [ ] **Step 3: Implement in `plan-detail.ts`**

Imports: add `InstrumentLayout`, `InstrumentLadder`, `ladderFacts`, `LadderFacts`, `TabBar`, `Tab`,
`Icon`, `OverflowMenu`, `OverflowItem`, `PAPER_FILLS_LINE`, `StripContext`, `TradeRow`, `stalePrice`.
Class members:

```ts
readonly tab = input<string>();
protected readonly tabs = PLAN_TABS;
protected readonly activeTab = computed(() => (this.tab() === 'path' ? 'path' : 'why'));
protected readonly noRows: readonly OverflowItem[] = [];
protected readonly paperFillsLine = PAPER_FILLS_LINE;
protected readonly ladder = computed<LadderFacts | null>(() => { /* as V278-17: null before load, else
  ladderFacts(<the StripContext built from the store exactly as trade-detail.ts builds it>,
  trade.current_price ?? null, trade.current_price_stale === true || stalePrice(<one row>)) */ });
protected goToTab(tab: string): void {
  this.router.navigate([], { queryParams: { tab: tab === 'why' ? null : tab }, queryParamsHandling: 'merge', replaceUrl: true });
}
```

(write the `ladder` body out; it mirrors V278-17's, with a private `stripContext(trade: TradeRow)`.)
Template:

```html
<sb-page>
  <a page-back class="back-link sb-hit" routerLink="/trades" aria-label="Back to Trades">
    <sb-icon name="collapse" /><span class="back-label">Trades</span>
  </a>
  <div page-actions class="page-actions"><sb-overflow-menu [asOf]="true" [items]="noRows" /></div>
  <div page-primary class="detail">
    <sb-instrument-layout>
      <div instrument-identity><header class="plan-head"><!-- today's title (minus role/aria-level), tags, quote label; error; p.loading-title --></header></div>
      <div instrument-ladder>@if (ladder(); as facts) {<sb-instrument-ladder [facts]="facts" />}</div>
      <div instrument-lead>@if (store.trade(); as trade) {<div class="order-block"><!-- sb-levels-block and the order notes, unchanged --></div>}</div>
      <div instrument-chart>@if (store.trade(); as trade) {<sb-plan-chart [fill]="true" [ticker]="trade.ticker" [tradeId]="trade.id" [trade]="trade" [journal]="store.journal()" [partialAt]="partialAt()" />}</div>
      <div instrument-facts class="facts">@if (store.trade(); as trade) {
        @if (trade.status === 'PENDING') {<!-- sb-if-it-gets-there, sb-sizing-panel, unchanged -->}
        @if (timing().length) {<div class="timing-lines">@for (line of timing(); track line) {<p class="timing">{{ line }}</p>}</div>}
        <a class="record-link sb-hit" [routerLink]="['/trades', id()]">Open the full trade record</a>
        <p class="facts-foot">{{ paperFillsLine }}</p>
      }</div>
      <div instrument-tabs class="tab-body">
        <sb-tab-bar [tabs]="tabs" [active]="activeTab()" (activeChange)="goToTab($event)" />
        <sb-async <!-- today's inputs: loading, error, empty, refreshing, stale, asOf, emptyReason="measured-zero", emptyTitle="Plan not found", shape, size, (retry) -->>
          @if (store.trade(); as trade) {
            @if (activeTab() === 'path') {<sb-outcome-path [legs]="store.legs()" [timeline]="store.timeline()" />}
            @else {<!-- sb-why-panel with today's inputs -->}
          }
        </sb-async>
      </div>
    </sb-instrument-layout>
  </div>
</sb-page>
```

The `<header class="plan-head">` is a wrapper, not a heading; the `.plan-title` loses `role="heading"`
and `aria-level`. Keep every slot element free of whitespace-only text around its `@if` (`.slot:empty`).
Doc comment: the instrument layout of spec v278 §2.3; read-only, so the toolbar has the back link and an
empty page menu; Why and Path tabs, `?tab=path`.

SCSS: delete `.panels` and `.body`; keep `.plan-head`, `.plan-title`, `.ticker`, `.tags`, `.tag`,
`.created`, `.timing`, `.quote-label`, `.order-block`, `.order-notes`, `.risk-notice`, `.record-link`;
add V278-17's `.detail` and `.facts` rules and its `.facts-foot` rule verbatim, plus `.back-link` as
V278-16 wrote it; `.timing-lines { display: grid; gap: var(--space-6); }`.

- [ ] **Step 4: Run the specs**

```bash
for s in workspaces/plans/plan-detail workspaces/plans/plan-detail.memory workspaces/trades/quote-line \
         ui/headings ui/async-coverage workspaces/workspace-consistency; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
```

Expected: PASS, `0 failed`.

- [ ] **Step 5: Three widths and the budget**

```bash
node frontend/scripts/layout-audit.mjs --only /plans/:plan --widths 390,768,1023,1024,1440 --measure primary-top --theme desk
node frontend/scripts/layout-audit.mjs --only /plans/:plan --widths 390,1440 --theme desk --open fullscreen
```

Expected: exit 0 (or only findings `main` had), the primary block's top within the §1.1 budget. In the
shots: the same frame as trade detail (identity, ladder, chart 8 with Levels on top of the facts column
at 1440; the cards in three columns under the chart at 768; at 390 Levels before the 300px chart, the
sticky Why/Path bar after it). Open `?tab=path` by hand at 390: the outcome path fills the tab body.
The audit has no `?tab=path` route; V278-26 owns `ROUTES` and adds it if the release check wants it.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/plans/plan-detail.ts frontend/src/app/workspaces/plans/plan-detail.component.scss \
  frontend/src/app/workspaces/plans/plan-detail.spec.ts frontend/src/app/workspaces/plans/plan-detail.memory.spec.ts
git commit -m "feat(v278): plan detail on the instrument layout, Why and Path tabs"
```

