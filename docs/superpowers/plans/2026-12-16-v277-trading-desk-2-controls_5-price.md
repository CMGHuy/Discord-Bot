# v277 — Trading desk, release 2, part 5: price age and the ladder geometry

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.4 Tables, and "Brief-time corrections, release 2", corrections 4 and 5, which win over §2.4)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md): Goal, Global Constraints, Parallelisation, the ledger and `## Handoff` live there and bind every task below.

Tasks V277-32, V277-33, V277-34. V277-32 and V277-33 put "old price" in one function and draw it in the price
cell; V277-34 is the pure geometry of the stop-to-target bar that part 6's `sb-price-ladder` (V277-35) draws.
None of them touches `positionProgress`, `swingbot/admin/api_v1/trade_progress.py` or
`tests/fixtures/v248/progress_cases.json`.

Release-1 outputs used here: the warning glyph `<sb-icon class="glyph" name="risk" title="" />` and its
`:host(.glyph)` rule (V277-14), `warn-readers.spec.ts` with `KEEP` and `WARNING_ICON` (V277-14, final shape after
V277-15b), and V277-14c's muting of `.mv-age` (it deleted `market-value.component.scss`'s
`[data-tone='stale'] .mv-age, [data-tone='stalled'] .mv-age { color: var(--warn); }` rule, so the file reads no
`--warn` and sits in neither list when this part starts).

**Rules decided at writing time** (correction 4 read against the code; check in review):

- **The session rule is `marketClosed`.** The cell's "closed market or pause keeps `… · last trade <age>`" uses the
  existing `marketClosed(status)` in `attention.ts`: with the v266 phase, only `closed` and `pause`; without it (an
  older server), anything but the regular session. So an older server keeps today's grey off-hours wording, and a
  current one shows "Old price" in the overnight, pre-market and after-hours sessions.
- **The row cue's session gate is unchanged.** `staleCue` keeps `status?.session !== 'regular'` (v267's pinned
  "keeps the stale cue on the session, whatever the phase says"). Correction 4 makes the *threshold* one rule
  (`isOldPrice`, `>=`); widening when the cue fires is not asked for, and V277-47 owns the cue vocabulary.
- **"The figure alone" is the position price cell's, not every age.** `marketAgeLabel` still words a fresh regular
  price ("12 s ago") because the tape, the watchlist, Trades' "Prices" meta and the P&L cells read it as a
  freshness note. `sb-market-value` gains `ageWhenFresh` (default `true`); `sb-position-price` passes `false`, so the
  NOW cell of Trades and the Dashboard shows the figure alone when it is fresh in the regular session.
- **The server flag reaches the cell.** `current_price_stale` already makes `stalePrice` true; `marketAgeLabel`
  gains `priceStale` and `sb-market-value` a `stale` input, so a row the server calls stale shows "Old price" in the
  cell too. The `2 × window` fallback stays cue-only (the cell has no page window); both rules agree whenever the
  server sends `stale_price_s`, which every current server does.

# Phase 10: Price age

### Task V277-32: `isOldPrice`: one rule for cell and cue

**Model:** sonnet — two pure functions and one reordered label function, with three phase tests rewritten to fresh ages; every expected value is given.

**Files:**
- Modify: `frontend/src/app/ui/attention/attention.ts` (`isOldPrice`, `oldPriceLabel`, `stalePrice` exported and
  calling `isOldPrice`)
- Modify: `frontend/src/app/ui/attention/attention.spec.ts`
- Modify: `frontend/src/app/ui/age-hint.ts` (`marketAgeLabel`'s price path, `MarketAgeOptions.priceStale`)
- Modify: `frontend/src/app/ui/age-hint.spec.ts`
- Modify: `frontend/src/app/ui/market-value.spec.ts` (one expected string: the old price's words; V277-33 adds the
  glyph tests)

**Interfaces:**
- Consumes: nothing new (`marketClosed`, `staleThresholdS`, `priceAgeS` in `attention.ts` on `main`).
- Produces (V277-33 and V277-47 use these):
  - `export function isOldPrice(ageS: number | null, staleS: number | null): boolean` — `ageS >= staleS`; `false`
    when either is `null` or `ageS` is `NaN`.
  - `export function oldPriceLabel(ageS: number | null): string` — `"Old price"` with no usable age, else
    `"Old price, 12s"`, `"Old price, 5m"`, `"Old price, 2h"` (floored; same buckets as `staleChip`).
  - `export function stalePrice(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): boolean`
    — exported, body `row.current_price_stale || isOldPrice(priceAgeS(row, nowMs), staleThresholdS(status, windowS))`.
  - `marketAgeLabel(asOf, nowMs, status, opts?)` for `kind: 'price'`: stalled → `{ageText, 'stalled'}`;
    `marketClosed(status)` → `{"<prefix> · last trade <age>", 'closed'}`; old (`opts.priceStale` or
    `isOldPrice(age, status?.stale_price_s ?? null)`) → `{oldPriceLabel(age), 'stale'}`; any other non-regular
    session → `{"<prefix> · last trade <age>", 'closed'}`; else `{ageText(age), 'fresh'}`. Snapshots unchanged.
  - `MarketAgeOptions.priceStale?: boolean` — the row's `current_price_stale`.
- `staleChip`, `staleCue`'s session gate and the chip words are unchanged (V277-47 deletes `staleChip` and rewords).

- [ ] **Step 1: Write the failing tests in `attention.spec.ts`**

Extend the import at the top of `frontend/src/app/ui/attention/attention.spec.ts`:

```ts
import {
  ATTENTION_KINDS, ATTENTION_PRIORITY, PERSISTENT_KINDS, eventCue, formatR, isGapStop, isOldPrice, marketClosed,
  nearStopCue, oldPriceLabel, realisedR, rowCue, seenKey, staleCue, stalePrice, staleThresholdS,
} from './attention';
```

Insert after the `describe('staleCue and the session (spec D6, Handoff 8, 9)', …)` block (before
`describe('rowCue: one cue per row', …)`):

```ts
describe('isOldPrice: one rule for the price cell and the row cue (v277 correction 4)', () => {
  it('is old at exactly the limit and beyond, never below it', () => {
    expect([isOldPrice(179, 180), isOldPrice(180, 180), isOldPrice(181, 180)]).toEqual([false, true, true]);
  });

  it('is never old without an age or a limit', () => {
    expect([isOldPrice(null, 180), isOldPrice(9999, null), isOldPrice(null, null), isOldPrice(Number.NaN, 180)])
      .toEqual([false, false, false, false]);
  });
});

describe('oldPriceLabel (v277 correction 4)', () => {
  it('words the age in whole seconds, minutes or hours', () => {
    expect([12, 59.9, 60, 3599, 3600, 7300].map(oldPriceLabel)).toEqual([
      'Old price, 12s', 'Old price, 59s', 'Old price, 1m', 'Old price, 59m', 'Old price, 1h', 'Old price, 2h',
    ]);
  });

  it('says only "Old price" without a usable age', () => {
    expect([oldPriceLabel(null), oldPriceLabel(-5), oldPriceLabel(Number.NaN)]).toEqual(['Old price', 'Old price', 'Old price']);
  });
});

describe('stalePrice (exported, v277 correction 4)', () => {
  const old = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => stalePrice(row(o), s, NOW, 15);

  it('is isOldPrice against the server limit: true at the limit, false a second before', () => {
    expect([old({ price_as_of: ago(180) }), old({ price_as_of: ago(179) })]).toEqual([true, false]);
  });

  it('takes the server flag at any age', () => expect(old({ current_price_stale: true })).toBe(true));

  it('reads price_age_s when there is no as-of time', () => {
    expect([old({ price_as_of: null, price_age_s: 200 }), old({ price_as_of: null, price_age_s: 20 })]).toEqual([true, false]);
  });

  it('falls back to twice the page window without a server limit', () => {
    expect([old({ price_as_of: ago(30) }, market('regular', null)), old({ price_as_of: ago(29) }, market('regular', null))])
      .toEqual([true, false]);
  });
});
```

- [ ] **Step 2: Write the failing tests in `age-hint.spec.ts`**

In `frontend/src/app/ui/age-hint.spec.ts`, extend the imports:

```ts
import { MarketPhase, MarketStatus, TradeRow } from '../api/models';
import { AgeHint, PAGE_PRICE_WINDOW_S, ageText, marketAgeLabel } from './age-hint';
import { stalePrice } from './attention/attention';
```

In `describe('marketAgeLabel (v201)', …)`, replace

```ts
  it('price older than the regular limit is stale', () =>
    expect(marketAgeLabel(new Date(NOW - 180_000).toISOString(), NOW, st('regular')).tone).toBe('stale'));
```

with

```ts
  it('a price at or past the regular limit is old, in words (v277 correction 4)', () => {
    expect(marketAgeLabel(new Date(NOW - 180_000).toISOString(), NOW, st('regular'))).toEqual({ text: 'Old price, 3m', tone: 'stale' });
    expect(marketAgeLabel(new Date(NOW - 120_000).toISOString(), NOW, st('regular')).tone).toBe('stale');
    expect(marketAgeLabel(new Date(NOW - 119_000).toISOString(), NOW, st('regular')).tone).toBe('fresh');
  });
  it('the server flag makes a fresh age old (v277 correction 4)', () =>
    expect(marketAgeLabel(new Date(NOW - 12_000).toISOString(), NOW, st('regular'), { priceStale: true }))
      .toEqual({ text: 'Old price, 12s', tone: 'stale' }));
  it('agrees with the row cue on every age around the limit (v277 correction 4)', () => {
    for (const s of [119, 120, 121, 900]) {
      const asOf = new Date(NOW - s * 1000).toISOString();
      const cue = stalePrice({ price_as_of: asOf, current_price_stale: false } as TradeRow, st('regular'), NOW, 15);
      expect(marketAgeLabel(asOf, NOW, st('regular')).tone === 'stale').toBe(cue);
    }
  });
```

The `it.each` of off-session prices in that block stays as it is: those statuses carry no `phase`, so
`marketClosed` reads them closed (an older server) and they keep the grey `… · last trade` wording at any age.

In `describe('marketAgeLabel by phase (v266)', …)` (its `st` sets `stale_price_s: 900`), the three phase-prefix
tests used a 30-minute age, which is now old. Replace them with fresh ages:

```ts
  it('the overnight session reads "overnight", grey, while the price is fresh', () =>
    expect(marketAgeLabel('2026-12-08T06:55:00Z', TUE_0200_ET, st('closed', 'overnight')))
      .toEqual({ text: 'overnight · last trade 5 min ago', tone: 'closed' }));
```

```ts
  it('pre-market comes from the phase, not the New York hour', () =>
    // 21:30 UTC = 17:30 ET: the hour guess would say after hours.
    expect(marketAgeLabel('2026-10-30T21:25:00Z', Date.parse('2026-10-30T21:30:00Z'), st('extended', 'premarket')).text)
      .toBe('pre-market · last trade 5 min ago'));
  it('after hours comes from the phase, not the New York hour', () =>
    // 12:00 UTC = 08:00 ET: the hour guess would say pre-market.
    expect(marketAgeLabel('2026-10-30T11:55:00Z', Date.parse('2026-10-30T12:00:00Z'), st('extended', 'afterhours')).text)
      .toBe('after hours · last trade 5 min ago'));
```

and in `it('no night label is longer than today\'s "market closed", so it fits where that fits', …)` change the
as-of from `'2026-12-08T06:30:00Z'` to `'2026-12-08T06:55:00Z'` (a fresh price; the pause keeps its label at any
age). The pause, closed-phase, stalled, no-as-of and fallback tests stay as they are. Append inside the same
`describe`:

```ts
  it.each<{ phase: MarketPhase; session: MarketStatus['session'] }>([
    { phase: 'overnight', session: 'closed' },
    { phase: 'premarket', session: 'extended' },
    { phase: 'afterhours', session: 'extended' },
    { phase: 'regular', session: 'regular' },
  ])('an old price in the $phase session reads "Old price" with the warning tone (v277 correction 4)', ({ phase, session }) =>
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st(session, phase)))
      .toEqual({ text: 'Old price, 30m', tone: 'stale' }));
  it('a closed market or the pause keeps "last trade" at any age (v277 correction 4)', () => {
    expect(marketAgeLabel('2026-12-08T01:00:00Z', MON_2030_ET, st('closed', 'pause'), { priceStale: true }))
      .toEqual({ text: 'market pause · last trade 30 min ago', tone: 'closed' });
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed', 'closed')))
      .toEqual({ text: 'market closed · last trade 30 min ago', tone: 'closed' });
  });
  it('old is decided at exactly the limit (>=), as the row cue decides it', () =>
    expect(marketAgeLabel('2026-12-08T06:45:00Z', TUE_0200_ET, st('closed', 'overnight')).tone).toBe('stale'));
```

(`06:45 → 07:00` is 900 s, the limit.)

In `frontend/src/app/ui/market-value.spec.ts`, test `'a stale price shows a current error in red, with its text (v248)'`:
`expect(el.querySelector('.mv-age')?.textContent?.trim()).toBe('14 min ago');` becomes
`expect(el.querySelector('.mv-age')?.textContent?.trim()).toBe('Old price, 14m');`.

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.spec.ts --include src/app/ui/age-hint.spec.ts --include src/app/ui/market-value.spec.ts`
Expected: FAIL — `isOldPrice`, `oldPriceLabel` and `stalePrice` are not exported; the old-price texts read
`3 min ago` / `14 min ago`; the phase tests read `pre-market · last trade 30 min ago` where `Old price, 30m` is expected.

- [ ] **Step 4: Implement in `attention.ts`**

In `frontend/src/app/ui/attention/attention.ts`, replace

```ts
function stalePrice(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): boolean {
  const age = priceAgeS(row, nowMs);
  return row.current_price_stale || (age !== null && age >= staleThresholdS(status, windowS));
}
```

with

```ts
/** v277 correction 4: the one "old price" rule. The row cue (`stalePrice`) and the price cell
 *  (`marketAgeLabel`) both call it, so they never disagree on a price at the limit. */
export function isOldPrice(ageS: number | null, staleS: number | null): boolean {
  return ageS !== null && staleS !== null && !Number.isNaN(ageS) && ageS >= staleS;
}

/** v277 correction 4: an old price in words, for the cell and (V277-47) the cue label. */
export function oldPriceLabel(ageS: number | null): string {
  if (ageS === null || !Number.isFinite(ageS) || ageS < 0) return 'Old price';
  if (ageS < 60) return `Old price, ${Math.floor(ageS)}s`;
  return ageS < 3600 ? `Old price, ${Math.floor(ageS / 60)}m` : `Old price, ${Math.floor(ageS / 3600)}h`;
}

/** The server's flag, or the age against the server's limit (twice the page window without one). */
export function stalePrice(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): boolean {
  return row.current_price_stale || isOldPrice(priceAgeS(row, nowMs), staleThresholdS(status, windowS));
}
```

`nearStopCue`, `staleCue` and `rowCue` keep calling `stalePrice` unchanged.

- [ ] **Step 5: Implement in `age-hint.ts`**

In `frontend/src/app/ui/age-hint.ts`, add the import below the `MarketPhase` import:

```ts
import { isOldPrice, marketClosed, oldPriceLabel } from './attention/attention';
```

(`attention.ts` imports only `../../api/models`, so there is no cycle.) Extend the options:

```ts
interface MarketAgeOptions {
  kind?: 'price' | 'snapshot';
  staleInputs?: boolean;
  computedAt?: string | null;
  /** v277 correction 4: the row's `current_price_stale`; old at any age, as `stalePrice` reads it. */
  priceStale?: boolean;
}
```

Replace the body of `marketAgeLabel` after the snapshot line, and add `priceLabel` below it:

```ts
export function marketAgeLabel(
  asOf: string | null, nowMs: number, status: MarketStatus | null, opts?: MarketAgeOptions,
): MarketAgeLabel {
  if (opts?.kind === 'snapshot') return snapshotLabel(opts.computedAt ?? null, nowMs, status, opts.staleInputs ?? false);
  const age = asOf === null ? null : (nowMs - Date.parse(asOf)) / 1000;
  return priceLabel(age, nowMs, status, opts?.priceStale ?? false);
}

/**
 * v277 correction 4: a stalled refresher first (its age is the honest part); a closed market or the pause keeps
 * "… · last trade <age>" in grey; otherwise an old price (`isOldPrice`, or the server's flag) reads
 * "Old price, <age>" in every session, pre-market included; a fresh off-hours price keeps its grey session age.
 */
function priceLabel(age: number | null, nowMs: number, status: MarketStatus | null, flagged: boolean): MarketAgeLabel {
  if (status?.heartbeat.stalled) return { text: ageText(age), tone: 'stalled' };
  if (status !== null && marketClosed(status)) return { text: offHoursText(status, ageText(age), nowMs), tone: 'closed' };
  if (flagged || isOldPrice(age, status?.stale_price_s ?? null)) return { text: oldPriceLabel(age), tone: 'stale' };
  if (status !== null && status.session !== 'regular') return { text: offHoursText(status, ageText(age), nowMs), tone: 'closed' };
  return { text: ageText(age), tone: 'fresh' };
}
```

Add to the doc comment above `marketAgeLabel`, after the v266 paragraph:

```ts
 * v277 (correction 4): one old-price rule with the row cue (`isOldPrice`, `>=` the server limit). An old price
 * reads "Old price, <age>" in any trading session; only a closed market or the pause keeps the grey
 * "last trade" wording. Without a phase (older server) anything outside the regular session is closed.
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.spec.ts --include src/app/ui/age-hint.spec.ts --include src/app/ui/market-value.spec.ts --include src/app/ui/position-price.spec.ts --include src/app/ui/chart/live-pill.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/shell/tape/tape.spec.ts`
Expected: PASS, 0 failed. The page specs either run with no market status (`FakeLiveValues.status` is `null`,
so the age stays "N min ago") or assert only the error and the tone; a failure there names a spec that pinned an
old-price age as "N min ago" — rewrite its expected text to `oldPriceLabel`'s words, never skip it.

- [ ] **Step 7: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/attention/attention.ts frontend/src/app/ui/attention/attention.spec.ts frontend/src/app/ui/age-hint.ts frontend/src/app/ui/age-hint.spec.ts frontend/src/app/ui/market-value.spec.ts
git commit -m "feat(ui): one old-price rule for the row cue and the price cell (v277 V277-32)"
```

### Task V277-33: Price cell: warning glyph and words when old, muted age off-hours, "prev close"

**Model:** sonnet — two inputs and one template branch on `sb-market-value`, one binding change in `sb-position-price`, a `KEEP` row; the rule itself is V277-32's.

**Files:**
- Modify: `frontend/src/app/ui/market-value.ts` (inputs `stale`, `ageWhenFresh`; the glyph branch; the error rule on `isOldPrice`)
- Modify: `frontend/src/app/ui/market-value.component.scss` (`.mv-age.price-old`)
- Modify: `frontend/src/app/ui/market-value.spec.ts`
- Modify: `frontend/src/app/ui/position-price.ts` (live branch binds `stale` and `ageWhenFresh`)
- Modify: `frontend/src/app/ui/position-price.spec.ts`
- Modify: `frontend/src/app/ui/position-format.ts` (`PositionPriceRow` gains `current_price_stale?`)
- Modify (created by release 1, V277-14; on `main` once the start gate holds): `frontend/src/app/ui/warn-readers.spec.ts` (a `KEEP` row)
- `position-price.position-price.component.scss` (the ledger's "if present") needs no change: the glyph and its
  colour live in `sb-market-value`, which the live branch renders.

**Interfaces:**
- Consumes (V277-32): `isOldPrice`, `MarketAgeOptions.priceStale`, `marketAgeLabel`'s `'stale'` tone with
  `oldPriceLabel` text. Release 1 (V277-14): `<sb-icon class="glyph" name="risk" title="" />`, `KEEP`,
  `WARNING_ICON = 'name="risk"'`.
- Produces:
  - `MarketValue.stale = input(false)` (the row's `current_price_stale`, passed as `priceStale`) and
    `MarketValue.ageWhenFresh = input(true)` (`false` hides a `'fresh'` price age: "the figure alone").
  - Markup: an old price's age is `span.mv-age.price-old` holding `sb-icon.glyph[name=risk]` then
    `oldPriceLabel` text, in `--warn`. Snapshots never draw the glyph (their stale tone is an age, muted by V277-14c).
  - `PositionPriceRow = RowQuoteFields & { status: string; current_price_stale?: boolean }`.
  - `warn-readers.spec.ts` `KEEP` gains `'app/ui/market-value.component.scss': ['app/ui/market-value.ts', WARNING_ICON]`.

What a position's NOW cell shows after this task (correction 4):

| Market and price | Cell |
|---|---|
| Regular, fresh | the figure alone |
| Overnight, pre-market, after hours, fresh | the figure and the grey "pre-market · last trade 30 s ago" |
| Any trading session, old (`isOldPrice` or the server flag) | the figure, the warning glyph and "Old price, 14m" in `--warn` |
| Closed market or pause (a live row) | the figure and the grey "market closed · last trade 19 h ago" |
| A `prev_close` price | the figure and the visible "prev close 11-24" tag (unchanged v248 branch, no age, no glyph) |

- [ ] **Step 1: Write the failing tests in `market-value.spec.ts`**

In `frontend/src/app/ui/market-value.spec.ts`, add the CSS helper import:

```ts
import { componentCss, ruleBody } from './testing/component-css';
```

Bind the two new inputs on the host:

```ts
@Component({
  imports: [MarketValue],
  template: `<sb-market-value [errorOnly]="eo" [asOf]="a" [refreshing]="r" [error]="e" [errorAt]="errAt" [kind]="kind" [computedAt]="computedAt" [staleInputs]="staleInputs" [stale]="stale" [ageWhenFresh]="awf">187.42</sb-market-value>`,
})
class Host {
  a: string | null = ago(12);
  r = false;
  e: string | null = null;
  errAt: string | null = null;
  eo = false;
  kind: 'price' | 'snapshot' = 'price';
  computedAt: string | null = null;
  staleInputs = false;
  stale = false;
  awf = true;
}
```

Append inside `describe('sb-market-value (v201)', …)`, after `'the age ticks with the clock'`:

```ts
  const glyph = (el: HTMLElement) => el.querySelector('.mv-age.price-old sb-icon.glyph[name="risk"]');
  const age = (el: HTMLElement) => el.querySelector('.mv-age')?.textContent?.trim() ?? null;

  it('an old price leads its words with the warning glyph (v277 correction 4)', () => {
    const el = render({ a: ago(180) });
    expect(glyph(el)).not.toBeNull();
    expect(age(el)).toBe('Old price, 3m');
  });

  it('a fresh price, and a stale snapshot, draw no glyph', () => {
    expect(render().querySelector('sb-icon')).toBeNull();
    const snap = render({ kind: 'snapshot', a: '2026-10-28', computedAt: ago(180), staleInputs: true });
    expect(snap.querySelector('.mv')?.getAttribute('data-tone')).toBe('stale');
    expect(snap.querySelector('sb-icon')).toBeNull();
  });

  it('the server flag makes a fresh-aged price old', () => {
    const el = render({ stale: true });
    expect(glyph(el)).not.toBeNull();
    expect(age(el)).toBe('Old price, 12s');
  });

  it('ageWhenFresh=false hides only a fresh regular age: the figure alone (v277 §2.4)', () => {
    const fresh = render({ awf: false });
    expect(fresh.textContent).toContain('187.42');
    expect(fresh.querySelector('.mv-age')).toBeNull();
    expect((fresh.querySelector('sb-market-value') as HTMLElement).classList).not.toContain('mv-empty');
    expect(age(render({ awf: false, a: ago(180) }))).toBe('Old price, 3m');
  });

  it('ageWhenFresh=false still shows the grey session age off-hours, and the glyph when old', () => {
    status.set({ ...regular, session: 'extended', phase: 'premarket' });
    expect(age(render({ awf: false, a: ago(30) }))).toBe('pre-market · last trade 30 s ago');
    expect(glyph(render({ awf: false, a: ago(30) }))).toBeNull();
    expect(glyph(render({ awf: false, a: ago(180) }))).not.toBeNull();
  });

  it('a closed market or the pause keeps "last trade" and draws no glyph, even for an old price', () => {
    status.set({ ...regular, session: 'closed', phase: 'pause' });
    const el = render({ a: ago(840), stale: true });
    expect(age(el)).toBe('market pause · last trade 14 min ago');
    expect(el.querySelector('sb-icon')).toBeNull();
  });

  it('the refresh error follows the shared rule: shown at exactly the limit', () => {
    expect(err(render({ a: ago(120), e: 'no quote', errAt: ago(5) }))).not.toBeNull();
    expect(err(render({ a: ago(119), e: 'no quote', errAt: ago(5) }))).toBeNull();
  });

  it('colours only the old-price age with --warn; every other age stays muted', () => {
    const css = componentCss('app/ui/market-value.ts');
    expect(ruleBody(css, '.mv-age.price-old')).toContain('color: var(--warn)');
    expect(ruleBody(css, '.mv-meta')).toContain('color: var(--text-muted)');
  });
```

- [ ] **Step 2: Write the failing tests in `position-price.spec.ts`**

In `frontend/src/app/ui/position-price.spec.ts`, replace the test `'a fresh live row shows price and age only'` with:

```ts
  it('a fresh live row in the regular session shows the figure alone (v277 §2.4)', () => {
    const asOf = new Date(NOW - 12_000).toISOString();
    const el = renderPrice(
      rowOf('stale_live', { price_as_of: asOf, price_error: null, price_error_at: null, current_price_stale: false }),
    );
    expect(el.querySelector('sb-market-value')!.textContent).toContain('131.07');
    expect(el.querySelector('.mv-age')).toBeNull();
    expect(el.querySelector('.mv-err')).toBeNull();
  });
```

and append inside `describe('PositionPrice', …)`:

```ts
  const glyph = (el: HTMLElement) => el.querySelector('.mv-age.price-old sb-icon.glyph[name="risk"]');
  const ageOf = (el: HTMLElement) => el.querySelector('.mv-age')?.textContent?.trim() ?? null;

  it('an old live row draws the warning glyph and "Old price, <age>" beside its error (v277 correction 4)', () => {
    const el = renderPrice(rowOf('stale_live'));   // as-of 14 min before the fixture's now, server flag set
    expect(glyph(el)).not.toBeNull();
    expect(ageOf(el)).toBe('Old price, 14m');
    expect(el.querySelector('.mv-err')).not.toBeNull();
  });

  it('the server flag alone makes a recent price old', () => {
    const asOf = new Date(NOW - 12_000).toISOString();
    const el = renderPrice(rowOf('stale_live', { price_as_of: asOf, price_error: null, price_error_at: null }));
    expect(ageOf(el)).toBe('Old price, 12s');
  });

  it('pre-market: a fresh price keeps its grey session age, an old one takes the glyph', () => {
    const pre = { ...regular, session: 'extended', phase: 'premarket' } as MarketStatus;
    const asOf = new Date(NOW - 30_000).toISOString();
    const fresh = renderPrice(
      rowOf('stale_live', { price_as_of: asOf, price_error: null, price_error_at: null, current_price_stale: false }), pre);
    expect(ageOf(fresh)).toBe('pre-market · last trade 30 s ago');
    expect(glyph(fresh)).toBeNull();
    TestBed.resetTestingModule();
    expect(glyph(renderPrice(rowOf('stale_live'), pre))).not.toBeNull();
  });

  it('a closed market or the pause keeps "last trade" for a live row, with no glyph', () => {
    const el = renderPrice(rowOf('stale_live'), { ...regular, session: 'closed', phase: 'pause' } as MarketStatus);
    expect(ageOf(el)).toBe('market pause · last trade 14 min ago');
    expect(el.querySelector('sb-icon')).toBeNull();
  });

  it('only a prev_close price reads the visible words "prev close", and it never draws the glyph', () => {
    const prev = renderPrice(rowOf('worst_case'));
    expect(prev.querySelector('.pp-tag')!.textContent).toContain('prev close');
    expect(prev.querySelector('sb-icon')).toBeNull();
    TestBed.resetTestingModule();
    expect(renderPrice(rowOf('stale_live')).textContent).not.toContain('prev close');
  });
```

`renderPrice` calls `TestBed.configureTestingModule` each time, so a second render in one test resets first, as
above.

- [ ] **Step 3: Write the failing gate row**

In `frontend/src/app/ui/warn-readers.spec.ts`, add to `KEEP`, in name order (after
`'app/ui/layout.panel.component.scss'`, before `'app/ui/metric-card.component.scss'`):

```ts
  'app/ui/market-value.component.scss': ['app/ui/market-value.ts', WARNING_ICON],
```

- [ ] **Step 4: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/market-value.spec.ts --include src/app/ui/position-price.spec.ts --include src/app/ui/warn-readers.spec.ts`
Expected: FAIL — `stale` and `ageWhenFresh` are not inputs of `sb-market-value` (template compile error), no
glyph is drawn, the fresh row still shows "12 s ago", and `warn-readers.spec.ts` reports
`app/ui/market-value.component.scss` listed but not reading `--warn`.

- [ ] **Step 5: Implement `sb-market-value`**

In `frontend/src/app/ui/market-value.ts`, add the imports:

```ts
import { isOldPrice } from './attention/attention';
import { Icon } from './icon';
```

Replace `priceErrorVisible`'s stale line so the error uses the shared rule:

```ts
  const stale = asOf === null || isOldPrice((nowMs - Date.parse(asOf)) / 1000, status.stale_price_s);
```

Add `Icon` to the component's `imports: [Spinner, Icon]` and replace the template with:

```ts
  template: `<span class="mv" [attr.data-tone]="tone()"><span class="mv-value" [hidden]="valueHidden()"><ng-content /></span><span class="mv-meta">@if (spinning()) {<sb-spinner label="Refreshing" />} @if (shownAge(); as t) {@if (oldPrice()) {<span class="mv-age price-old"><sb-icon class="glyph" name="risk" title="" />{{ t }}</span>} @else {<span class="mv-age">{{ t }}</span>}} @if (showError()) {<span class="mv-err" [attr.title]="error()">{{ errorText() }}</span>}</span></span>`,
```

Add the inputs after `errorOnly`:

```ts
  /** v277 correction 4: the row's `current_price_stale`; the server's word that the price is old, at any age. */
  readonly stale = input(false);
  /** v277 §2.4: `false` shows a fresh regular-session price as the figure alone (the position NOW cell). */
  readonly ageWhenFresh = input(true);
```

Replace `label`, and add `oldPrice` and `shownAge` below it:

```ts
  protected readonly label = computed(() => this.errorOnly() ? { text: null, tone: 'fresh' as const } : marketAgeLabel(this.asOf(), this.clock(), this.live.status(), {
    kind: this.kind(), staleInputs: this.staleInputs(), computedAt: this.computedAt(), priceStale: this.stale(),
  }));
  /** An old price is the one age that changes what the reader does: glyph and words (v277 correction 4). */
  protected readonly oldPrice = computed(() => this.kind() === 'price' && this.label().tone === 'stale');
  protected readonly shownAge = computed(() => {
    const { text, tone } = this.label();
    return !this.ageWhenFresh() && this.kind() === 'price' && tone === 'fresh' ? null : text;
  });
```

and in `errorText` and `empty`, read `shownAge()` where they read `label().text`:

```ts
    return (this.shownAge() ? '· ' : '') + 'refresh failed: ' + shortError(error);
```

```ts
  protected readonly empty = computed(() =>
    this.valueHidden() && !this.spinning() && !this.showError() && !this.shownAge());
```

Add to the class doc comment: "v277 (correction 4): an old price's age leads with the warning glyph and reads
'Old price, <age>' in `--warn`; `ageWhenFresh` lets the position cell show a fresh regular price as the figure
alone."

- [ ] **Step 6: Implement the style and the position cell**

In `frontend/src/app/ui/market-value.component.scss`, after the `[data-tone='failed'] .mv-age` rule:

```scss
/* v277 correction 4: an old price is the one age that changes what the reader does (the figure may no
   longer match the broker), so it carries the warning glyph, its words and --warn. Every other age stays
   in .mv-meta's muted colour; this rule comes after the failed one so an old, failed price keeps it too. */
.mv-age.price-old {
  color: var(--warn);
  white-space: nowrap;
}
.price-old sb-icon {
  vertical-align: middle;
}
```

In `frontend/src/app/ui/position-format.ts`:

```ts
/** Spec v248 § 1f: the row fields the position formatters read; v277 adds the server's old-price flag. */
export type PositionPriceRow = RowQuoteFields & { status: string; current_price_stale?: boolean };
```

In `frontend/src/app/ui/position-price.ts`, the `@case ('live')` branch becomes:

```html
      @case ('live') {
        <sb-market-value
          [asOf]="row().price_as_of ?? null"
          [stale]="row().current_price_stale ?? false"
          [ageWhenFresh]="false"
          [refreshing]="row().price_refreshing ?? false"
          [error]="row().price_error ?? null"
          [errorAt]="row().price_error_at ?? null"
          >{{ price() }}</sb-market-value
        >
      }
```

and add to its class doc comment: "v277 (correction 4): a fresh regular price is the figure alone; an old one
shows the warning glyph and 'Old price, <age>'; the prev-close branch keeps its visible 'prev close' tag."

- [ ] **Step 7: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/market-value.spec.ts --include src/app/ui/position-price.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/shell/tape/tape.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: PASS, 0 failed. A page spec that set a regular status and asserted a position NOW cell's
"N s ago" now finds the figure alone: rewrite it to the table above, never skip it.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/market-value.ts frontend/src/app/ui/market-value.component.scss frontend/src/app/ui/market-value.spec.ts frontend/src/app/ui/position-price.ts frontend/src/app/ui/position-price.spec.ts frontend/src/app/ui/position-format.ts frontend/src/app/ui/warn-readers.spec.ts
git commit -m "feat(ui): price cell shows an old price with the warning glyph and words (v277 V277-33)"
```

# Phase 11: Ladder geometry

### Task V277-34: Ladder geometry

**Model:** sonnet — one new pure module with a closed case table (long and short mirrored); no Angular, no parity code touched.

**Files:**
- Create: `frontend/src/app/ui/price-ladder.geometry.ts`
- Create: `frontend/src/app/ui/price-ladder.geometry.spec.ts`
- Read only: `frontend/src/app/ui/position-progress.ts` (`hasPosition`, `PriceKind`), `frontend/src/app/api/models.ts`
  (`TradeRow.stop_loss`, `risk_stop?`, `target`, `runner_best?`, `bar_kind`)
- Unchanged, and checked so in Step 5: `frontend/src/app/ui/position-progress.ts`,
  `swingbot/admin/api_v1/trade_progress.py`, `tests/fixtures/v248/progress_cases.json`

**Interfaces:**
- Consumes: `hasPosition(status: string): boolean` and `type PriceKind = 'live' | 'prev_close'` from
  `./position-progress` (both on `main`).
- Produces (V277-35's `sb-price-ladder` and `StatusCell` read these):

```ts
export interface LadderInput {
  status: string;
  direction?: string | null;
  entry: number | null;
  stop_loss: number | null;
  risk_stop?: number | null;
  target: number | null;
  runner_best?: number | null;
  bar_kind?: string | null;
}
export interface LadderGeometry {
  kind: 'standard' | 'trailing' | 'empty';
  left: { label: 'Stop' | 'Trailing stop'; price: number } | null;
  right: { label: 'Target' | 'Best price'; price: number } | null;
  entryPct: number | null;
  pricePct: number | null;
  marker: 'live' | 'hollow' | 'none';
  past: 'stop' | 'target' | null;
  notes: readonly string[];
}
export const LADDER_NOTES: { pastStop: 'Past stop'; pastTarget: 'Past target'; stopMoved: 'Stop moved'; trailing: 'Trailing, no target' };
export function ladderGeometry(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry;
```

The rules (§2.4 and correction 5):

- **Axis.** The left end (0%) is the stop and the right end (100%) the target, for longs and shorts alike:
  `pct = (value − stop) / (target − stop) × 100`, which runs left to right on both sides. Percentages are clamped to
  0..100 and rounded to one decimal; `entryPct` is the entry on that axis (`null` without an entry, and always `null`
  for a trailing runner).
- **Past.** Decided on the raw price against the level, never on the clamped percentage: a long below its stop (a
  short above it) is `past: 'stop'`; a long above its target (a short below it) is `past: 'target'`. Exactly at a
  level is not past. Its note is `Past stop` / `Past target`.
- **Stop moved.** After TP1 the left end is the working stop `stop_loss`. `Stop moved` when `stop_loss` and
  `risk_stop` are both numbers and differ (standard rows; a trailing runner says "Trailing, no target" instead).
  Notes are ordered: the past note, then `Stop moved`.
- **Trailing runner** (`bar_kind === 'trailing'`, status not `CLOSED`/`CANCELLED`): `kind: 'trailing'`, never
  `'empty'`; left `{ 'Trailing stop', stop_loss }` when present; right `{ 'Best price', runner_best }` when present
  and on the profit side of the stop; price on that axis. Without a usable best price the price sits at the right
  end (100) unless it is past the stop (0). Notes: `Trailing, no target`, then `Past stop` when past.
- **Empty.** Not a position (`PENDING`, `CLOSED`, `CANCELLED`), a missing stop or target, or a target on the wrong
  side of the stop: `kind: 'empty'`, both ends `null`, no marker, no notes.
- **Marker.** `'none'` when there is no price (or nowhere to place it); `'hollow'` for a `prev_close` price;
  `'live'` otherwise. A non-finite price counts as no price.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/app/ui/price-ladder.geometry.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { LADDER_NOTES, LadderGeometry, LadderInput, ladderGeometry } from './price-ladder.geometry';

/** Long: stop 96, entry 100, target 110. Short: the mirror image about 100 (stop 104, target 90), so a long
 *  price p and a short price 200 − p sit at the same place on the bar. */
const LONG: LadderInput = { status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110 };
const SHORT: LadderInput = { status: 'ACTIVE', direction: 'bearish', entry: 100, stop_loss: 104, risk_stop: 104, target: 90 };
const mirror = (p: number) => 200 - p;
const SIDES = [
  { side: 'long', row: LONG, at: (p: number) => p },
  { side: 'short', row: SHORT, at: mirror },
] as const;

describe.each(SIDES)('ladderGeometry, $side (v277 §2.4, correction 5)', ({ row, at }) => {
  const g = (o: Partial<LadderInput>, price: number | null, kind: 'live' | 'prev_close' = 'live'): LadderGeometry =>
    ladderGeometry({ ...row, ...o }, price, kind);

  it('between the levels: stop on the left, target on the right, price and entry on one axis', () => {
    expect(g({}, at(103))).toEqual({
      kind: 'standard',
      left: { label: 'Stop', price: at(96) },
      right: { label: 'Target', price: at(110) },
      entryPct: 28.6,
      pricePct: 50,
      marker: 'live',
      past: null,
      notes: [],
    });
  });

  it('past the stop: clamped to the left end, decided on the raw price, worded', () => {
    expect(g({}, at(94))).toMatchObject({ pricePct: 0, past: 'stop', notes: [LADDER_NOTES.pastStop], marker: 'live' });
  });

  it('exactly at the stop or the target is not past', () => {
    expect(g({}, at(96))).toMatchObject({ pricePct: 0, past: null, notes: [] });
    expect(g({}, at(110))).toMatchObject({ pricePct: 100, past: null, notes: [] });
  });

  it('past the target: clamped to the right end, worded', () => {
    expect(g({}, at(112))).toMatchObject({ pricePct: 100, past: 'target', notes: [LADDER_NOTES.pastTarget] });
  });

  it('after TP1 the left end is the working stop and the bar says "Stop moved"', () => {
    const moved = g({ status: 'PARTIAL', stop_loss: at(100) }, at(105));
    expect(moved.left).toEqual({ label: 'Stop', price: at(100) });
    expect(moved).toMatchObject({ entryPct: 0, pricePct: 50, past: null, notes: [LADDER_NOTES.stopMoved] });
  });

  it('a moved stop that is also breached says both, past first', () => {
    expect(g({ status: 'PARTIAL', stop_loss: at(100) }, at(99)).notes).toEqual([LADDER_NOTES.pastStop, LADDER_NOTES.stopMoved]);
  });

  it('says nothing about a moved stop without the original one', () => {
    expect(g({ risk_stop: null }, at(103)).notes).toEqual([]);
    expect(g({ risk_stop: undefined }, at(103)).notes).toEqual([]);
  });

  it('a trailing runner draws trailing stop, price and best price, labelled "Trailing, no target"', () => {
    expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: at(112) }, at(108))).toEqual({
      kind: 'trailing',
      left: { label: 'Trailing stop', price: at(104) },
      right: { label: 'Best price', price: at(112) },
      entryPct: null,
      pricePct: 50,
      marker: 'live',
      past: null,
      notes: [LADDER_NOTES.trailing],
    });
  });

  it('a trailing runner without a best price still draws, never the missing-data state', () => {
    const t = g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: null }, at(108));
    expect(t).toMatchObject({ kind: 'trailing', right: null, pricePct: 100, marker: 'live', notes: [LADDER_NOTES.trailing] });
    expect(t.left).toEqual({ label: 'Trailing stop', price: at(104) });
  });

  it('a trailing runner past its stop says so', () => {
    expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: at(112) }, at(103)))
      .toMatchObject({ pricePct: 0, past: 'stop', notes: [LADDER_NOTES.trailing, LADDER_NOTES.pastStop] });
  });

  it('a trailing runner with neither level stays "trailing" with no marker', () => {
    expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: null, runner_best: null }, at(108))).toMatchObject({
      kind: 'trailing', left: null, right: null, pricePct: null, marker: 'none', notes: [LADDER_NOTES.trailing],
    });
  });

  it('a prev_close price draws a hollow marker in the same place', () => {
    expect(g({}, at(103), 'prev_close')).toMatchObject({ pricePct: 50, marker: 'hollow', past: null });
  });

  it('with no price there is no marker, but the levels and the entry still draw', () => {
    expect(g({}, null)).toMatchObject({ kind: 'standard', pricePct: null, marker: 'none', past: null, notes: [], entryPct: 28.6 });
    expect(g({}, Number.NaN)).toMatchObject({ pricePct: null, marker: 'none' });
  });

  it('keeps every percentage inside 0..100', () => {
    for (let p = 80; p <= 120; p += 0.5) {
      const { pricePct, entryPct } = g({}, at(p));
      for (const v of [pricePct, entryPct]) expect(v === null || (v >= 0 && v <= 100)).toBe(true);
    }
  });
});

describe('ladderGeometry: rows that draw no bar', () => {
  const EMPTY: LadderGeometry = {
    kind: 'empty', left: null, right: null, entryPct: null, pricePct: null, marker: 'none', past: null, notes: [],
  };

  it.each<[string, Partial<LadderInput>]>([
    ['a pending plan', { status: 'PENDING' }],
    ['a closed trade', { status: 'CLOSED' }],
    ['a cancelled plan', { status: 'CANCELLED' }],
    ['no stop', { stop_loss: null }],
    ['no target', { target: null }],
    ['a target on the wrong side of the stop', { target: 95 }],
    ['a closed trailing runner', { status: 'CLOSED', bar_kind: 'trailing', runner_best: 112 }],
  ])('%s', (_, o) => expect(ladderGeometry({ ...LONG, ...o }, 103, 'live')).toEqual(EMPTY));

  it('reads a missing direction as a long', () => {
    expect(ladderGeometry({ ...LONG, direction: null }, 103, 'live').pricePct).toBe(50);
  });

  it('names its four notes in the spec\'s words', () => {
    expect(LADDER_NOTES).toEqual({
      pastStop: 'Past stop', pastTarget: 'Past target', stopMoved: 'Stop moved', trailing: 'Trailing, no target',
    });
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/price-ladder.geometry.spec.ts`
Expected: FAIL — `Failed to resolve import "./price-ladder.geometry"`.

- [ ] **Step 3: Write the implementation**

Create `frontend/src/app/ui/price-ladder.geometry.ts`:

```ts
/**
 * v277 §2.4 (correction 5): the stop-to-target bar's geometry. It sits beside the parity code, never inside it:
 * `positionProgress` (position-progress.ts), its Python twin swingbot/admin/api_v1/trade_progress.py and their
 * shared fixture tests/fixtures/v248/progress_cases.json are unchanged. This reads the row and the price directly.
 *
 * Stop is always the left end and target the right, for longs and shorts alike; percentages are clamped, and
 * "past" is decided on the raw price. A trailing runner draws trailing stop, price and best price, labelled
 * "Trailing, no target", and never the missing-data state. Pure, no Angular imports.
 */
import { hasPosition } from './position-progress';
import type { PriceKind } from './position-progress';

export interface LadderInput {
  status: string;
  direction?: string | null;
  entry: number | null;
  stop_loss: number | null;
  risk_stop?: number | null;
  target: number | null;
  runner_best?: number | null;
  bar_kind?: string | null;
}

export interface LadderGeometry {
  kind: 'standard' | 'trailing' | 'empty';
  left: { label: 'Stop' | 'Trailing stop'; price: number } | null;
  right: { label: 'Target' | 'Best price'; price: number } | null;
  entryPct: number | null;
  pricePct: number | null;
  marker: 'live' | 'hollow' | 'none';
  past: 'stop' | 'target' | null;
  notes: readonly string[];
}

export const LADDER_NOTES = {
  pastStop: 'Past stop',
  pastTarget: 'Past target',
  stopMoved: 'Stop moved',
  trailing: 'Trailing, no target',
} as const;

const TERMINAL: ReadonlySet<string> = new Set(['CLOSED', 'CANCELLED']);
const EMPTY: LadderGeometry = {
  kind: 'empty', left: null, right: null, entryPct: null, pricePct: null, marker: 'none', past: null, notes: [],
};

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const clampPct = (v: number): number => Math.max(0, Math.min(100, v));
const round1 = (v: number): number => Math.round(v * 10) / 10;

/** Percent of the way from the left level to the right one; one formula serves both sides. */
function along(left: number, right: number, value: number): number {
  return round1(clampPct(((value - left) / (right - left)) * 100));
}

/** Beyond the stop, or beyond the target when there is one, on the raw price. Exactly at a level is not past. */
function pastOf(short: boolean, price: number | null, stop: number, target: number | null): 'stop' | 'target' | null {
  if (price === null) return null;
  if (short ? price > stop : price < stop) return 'stop';
  if (target !== null && (short ? price < target : price > target)) return 'target';
  return null;
}

function markerOf(pricePct: number | null, kind: PriceKind): LadderGeometry['marker'] {
  if (pricePct === null) return 'none';
  return kind === 'prev_close' ? 'hollow' : 'live';
}

function standardLadder(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry {
  const { entry, stop_loss: stop, target } = row;
  if (!hasPosition(row.status) || !isNum(stop) || !isNum(target)) return EMPTY;
  const short = row.direction === 'bearish';
  if (short ? target >= stop : target <= stop) return EMPTY;
  const past = pastOf(short, price, stop, target);
  const notes: string[] = [];
  if (past !== null) notes.push(past === 'stop' ? LADDER_NOTES.pastStop : LADDER_NOTES.pastTarget);
  if (isNum(row.risk_stop) && row.risk_stop !== stop) notes.push(LADDER_NOTES.stopMoved);
  const pricePct = price === null ? null : along(stop, target, price);
  return {
    kind: 'standard',
    left: { label: 'Stop', price: stop },
    right: { label: 'Target', price: target },
    entryPct: isNum(entry) ? along(stop, target, entry) : null,
    pricePct,
    marker: markerOf(pricePct, kind),
    past,
    notes,
  };
}

/** Without a usable best price the price is the right end, unless it is past the stop. */
function trailingPct(short: boolean, price: number | null, stop: number | null, best: number | null): number | null {
  if (price === null || stop === null) return null;
  if (best !== null) return along(stop, best, price);
  return pastOf(short, price, stop, null) === 'stop' ? 0 : 100;
}

function trailingLadder(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry {
  const short = row.direction === 'bearish';
  const stop = isNum(row.stop_loss) ? row.stop_loss : null;
  const rawBest = isNum(row.runner_best) ? row.runner_best : null;
  const best = stop !== null && rawBest !== null && (short ? rawBest < stop : rawBest > stop) ? rawBest : null;
  const past = stop === null ? null : pastOf(short, price, stop, null);
  const pricePct = trailingPct(short, price, stop, best);
  return {
    kind: 'trailing',
    left: stop === null ? null : { label: 'Trailing stop', price: stop },
    right: best === null ? null : { label: 'Best price', price: best },
    entryPct: null,
    pricePct,
    marker: markerOf(pricePct, kind),
    past,
    notes: past === 'stop' ? [LADDER_NOTES.trailing, LADDER_NOTES.pastStop] : [LADDER_NOTES.trailing],
  };
}

export function ladderGeometry(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry {
  const p = isNum(price) ? price : null;
  if (row.bar_kind === 'trailing' && !TERMINAL.has(row.status)) return trailingLadder(row, p, kind);
  return standardLadder(row, p, kind);
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/price-ladder.geometry.spec.ts --include src/app/ui/position-progress.spec.ts`
Expected: PASS, 0 failed (`position-progress.spec.ts` still reads the v248 fixture unchanged).

- [ ] **Step 5: Confirm the parity code is untouched and commit**

Run: `git status --porcelain -- frontend/src/app/ui/position-progress.ts swingbot/admin/api_v1/trade_progress.py tests/fixtures/v248/progress_cases.json`
Expected: no output.

```bash
git add frontend/src/app/ui/price-ladder.geometry.ts frontend/src/app/ui/price-ladder.geometry.spec.ts
git commit -m "feat(ui): stop-to-target ladder geometry, stop left and target right for both sides (v277 V277-34)"
```

