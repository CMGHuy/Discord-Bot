# v266 — One 23/5 session clock, part 8: frontend phase labels, Providers guard line, docs

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V266-18..V266-20. V266-18 types the server's new `phase` and guard
counters into `MarketStatus` (all optional, so an older server and every
existing literal still type-check) and makes the age label name the
overnight session and the 20:00-21:00 pause from the server's phase instead
of guessing from the New York hour. V266-19 shows the two cumulative
RTH-guard totals on System → Providers. V266-20 writes the operator docs:
the new config keys, the two kill switches with their per-container reload
paths, the `rebuild` cost, and a known-traps entry for the overnight
forming bar and the per-field SIP daily basis.

Frontend commands run in `frontend/` (`cd frontend && npx ng test --watch=false --include <spec>`).
UI checks follow `docs/claude/ui-design.md` (phone < 640, tablet 640-1023,
desktop >= 1024; the layout audit runs at 390, 768 and 1440).

# Phase 2 — Ops polish on the phases (after the pre-launch set)

### Task V266-18: Frontend `MarketStatus.phase` and age-hint phase labels

**Model:** sonnet — two small TypeScript edits with a pure-function label table; the care is in keeping every older-server path byte-identical.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (`MarketStatus` :65-71, new `MarketPhase` above it)
- Modify: `frontend/src/app/ui/age-hint.ts` (`offHoursText` :48-52, `marketAgeLabel` :68-70, `snapshotLabel` :83; new `PHASE_PREFIX`, `offHoursPrefix`, `snapshotsAtClose`)
- Test: `frontend/src/app/ui/age-hint.spec.ts` (models import; new `describe` blocks at the end)

**Interfaces:**
- Consumes: the `/api/v1/market/updates` `status` block from V266-17: `session` (unchanged three-state), `phase` (`session.session_phase`: `overnight`/`premarket`/`regular`/`afterhours`/`pause`/`closed`), `heartbeat.rth_guard_mismatches`, `heartbeat.rth_guard_unexplained` (ints, cumulative). During 20:00-04:00 New York the server sends `session: 'closed'` with `phase: 'pause'` or `'overnight'`; `stale_snapshot_s` is the overnight threshold overnight and `null` in the pause.
- Produces (consumed by V266-19):
  - `export type MarketPhase = 'overnight' | 'premarket' | 'regular' | 'afterhours' | 'pause' | 'closed'` in `models.ts`.
  - `MarketStatus.phase?: MarketPhase`; `MarketStatus.heartbeat.rth_guard_mismatches?: number`; `MarketStatus.heartbeat.rth_guard_unexplained?: number`.
  - `marketAgeLabel(asOf, nowMs, status, opts?)` keeps its signature; with `phase` present the off-hours prefix comes from the phase.

Why: under the 23/5 clock the server's three-state `session` calls the whole
20:00-04:00 night `closed`, so today every price shown overnight reads
`market closed · last trade 3 min ago` although the market is trading. The
phase says which part of the night it is. Without `phase` (an older server,
or any literal in the five spec files that build `MarketStatus`) the v248
behaviour stays exactly as it is: `closed` reads `market closed`, `extended`
guesses pre-market vs after hours from the New York hour.

Labels (the prefix before ` · last trade <age>`, tone `closed`, grey, as for
pre-market today): `overnight` → `overnight`, `premarket` → `pre-market`,
`afterhours` → `after hours`, `pause` → `market pause`, `closed` →
`market closed`. None is longer than `market closed`, so every cell that fits
today's closed label fits the night ones at all three widths (`sb-market-value`
already wraps its meta under the value on a phone; a spec pins the lengths).

Snapshots: `snapshotLabel` answers "as of last close" while nothing trades.
With `phase` present that is `closed` or `pause`; the overnight session is
judged on its age against `stale_snapshot_s`, like pre-market (the server
rebuilds snapshots overnight on the overnight cadence, V266-15b/16, so a
snapshot built at 02:00 must not read "as of last close"). Without `phase`,
the old `session === 'closed'` rule holds.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/age-hint.spec.ts`, change the models import line at
the top to:

```typescript
import { MarketPhase, MarketStatus } from '../api/models';
```

and append:

```typescript
// v266: the server's six-phase clock names the night. 2026-12-08 is a Tuesday (EST, UTC-5).
const TUE_0200_ET = Date.parse('2026-12-08T07:00:00Z');   // overnight session
const MON_2030_ET = Date.parse('2026-12-08T01:30:00Z');   // maintenance pause

describe('marketAgeLabel by phase (v266)', () => {
  const st = (session: MarketStatus['session'], phase?: MarketPhase, stalled = false): MarketStatus => ({
    session, phase, last_close_at: '2026-12-07T21:00:00Z', stale_price_s: 900,
    heartbeat: { beat_at: null, cadence_s: 300, stalled },
  });

  it('the overnight session reads "overnight", grey, though the old session says closed', () =>
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed', 'overnight')))
      .toEqual({ text: 'overnight · last trade 30 min ago', tone: 'closed' }));
  it('the 20:00-21:00 pause reads "market pause", grey', () =>
    expect(marketAgeLabel('2026-12-08T01:00:00Z', MON_2030_ET, st('closed', 'pause')))
      .toEqual({ text: 'market pause · last trade 30 min ago', tone: 'closed' }));
  it('a closed phase reads "market closed"', () =>
    expect(marketAgeLabel('2026-10-30T19:59:58Z', NOW, st('closed', 'closed')))
      .toEqual({ text: 'market closed · last trade 19 h ago', tone: 'closed' }));
  it('pre-market comes from the phase, not the New York hour', () =>
    // 21:30 UTC = 17:30 ET: the hour guess would say after hours.
    expect(marketAgeLabel('2026-10-30T21:00:00Z', Date.parse('2026-10-30T21:30:00Z'), st('extended', 'premarket')).text)
      .toBe('pre-market · last trade 30 min ago'));
  it('after hours comes from the phase, not the New York hour', () =>
    // 12:00 UTC = 08:00 ET: the hour guess would say pre-market.
    expect(marketAgeLabel('2026-10-30T11:30:00Z', Date.parse('2026-10-30T12:00:00Z'), st('extended', 'afterhours')).text)
      .toBe('after hours · last trade 30 min ago'));
  it('without a phase (older server) the v248 rule still decides', () => {
    expect(marketAgeLabel('2026-10-29T20:00:00Z', Date.parse('2026-10-30T12:00:00Z'), st('extended')).text)
      .toBe('pre-market · last trade 16 h ago');
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed')).text)
      .toBe('market closed · last trade 30 min ago');
  });
  it('an unknown phase from a newer server falls back to the three-state rule', () =>
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET,
      st('closed', 'lunch' as unknown as MarketPhase)).text).toBe('market closed · last trade 30 min ago'));
  it('a regular phase keeps the fresh/stale reading', () => {
    expect(marketAgeLabel(new Date(NOW - 12_000).toISOString(), NOW, st('regular', 'regular')))
      .toEqual({ text: '12 s ago', tone: 'fresh' });
    expect(marketAgeLabel(new Date(NOW - 1_000_000).toISOString(), NOW, st('regular', 'regular')).tone).toBe('stale');
  });
  it('a stalled feed wins over the overnight label', () =>
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed', 'overnight', true)))
      .toEqual({ text: '30 min ago', tone: 'stalled' }));
  it('no as-of overnight gives no text', () =>
    expect(marketAgeLabel(null, TUE_0200_ET, st('closed', 'overnight'))).toEqual({ text: null, tone: 'closed' }));
  it('no night label is longer than today\'s "market closed", so it fits where that fits', () => {
    const prefix = (phase: MarketPhase) =>
      marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed', phase)).text!.split(' · ')[0];
    for (const phase of ['overnight', 'pause', 'premarket', 'afterhours'] as const) {
      expect(prefix(phase).length).toBeLessThanOrEqual('market closed'.length);
    }
  });
});

describe('marketAgeLabel snapshot by phase (v266)', () => {
  const status = (session: MarketStatus['session'], phase?: MarketPhase): MarketStatus => ({
    session, phase, last_close_at: '2026-10-30T20:00:00Z', stale_price_s: 900, stale_snapshot_s: 1800,
    heartbeat: { beat_at: null, cadence_s: 300, stalled: false },
  });
  const ago = (s: number) => new Date(NOW - s * 1000).toISOString();
  const snap = (computedAt: string | null) => ({ kind: 'snapshot' as const, computedAt, staleInputs: false });

  it('overnight judges a snapshot on its age, not "as of last close"', () => {
    expect(marketAgeLabel(null, NOW, status('closed', 'overnight'), snap(ago(300))))
      .toEqual({ text: '5 min ago', tone: 'fresh' });
    expect(marketAgeLabel(null, NOW, status('closed', 'overnight'), snap(ago(2000))).tone).toBe('stale');
  });
  it('the pause reads "as of last close" like closed', () =>
    expect(marketAgeLabel(null, NOW, status('closed', 'pause'), snap('2026-10-30T21:10:00Z')))
      .toEqual({ text: 'as of last close · Fri 16:00 ET', tone: 'closed' }));
  it('a closed phase reads "as of last close"', () =>
    expect(marketAgeLabel(null, NOW, status('closed', 'closed'), snap('2026-10-30T21:10:00Z')))
      .toEqual({ text: 'as of last close · Fri 16:00 ET', tone: 'closed' }));
  it('without a phase the three-state closed rule holds', () =>
    expect(marketAgeLabel(null, NOW, status('closed'), snap('2026-10-30T21:10:00Z')))
      .toEqual({ text: 'as of last close · Fri 16:00 ET', tone: 'closed' }));
  it('premarket by phase is judged on age, as extended was', () =>
    expect(marketAgeLabel(null, NOW, status('extended', 'premarket'), snap(ago(60))))
      .toEqual({ text: '1 min ago', tone: 'fresh' }));
});
```

(`NOW` is the file's existing Saturday constant, `2026-10-31T15:00:00Z`. On
2026-10-30, New York is on EDT, UTC-4: 21:30 UTC is 17:30 ET, 12:00 UTC is 08:00 ET.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/ui/age-hint.spec.ts`
Expected: FAIL — the build reports `Module '"../api/models"' has no exported member 'MarketPhase'` and `'phase' does not exist in type 'MarketStatus'`.

- [ ] **Step 3: Type the phase and the guard counters**

In `frontend/src/app/api/models.ts`, replace the `MarketStatus` interface with:

```typescript
/** v266: the server's 23/5 clock (`session.session_phase`, New York time). */
export type MarketPhase = 'overnight' | 'premarket' | 'regular' | 'afterhours' | 'pause' | 'closed';

export interface MarketStatus {
  /** The three-state contract; under 23/5 the 20:00-04:00 night still reads `closed`. */
  session: 'regular' | 'extended' | 'closed';
  /** v266: absent from an older server. */
  phase?: MarketPhase;
  last_close_at: string | null;
  stale_price_s: number | null;
  stale_snapshot_s?: number | null;
  heartbeat: {
    beat_at: string | null;
    cadence_s: number;
    stalled: boolean;
    /** v266: cumulative count of daily bars the RTH guard held out of the cache. */
    rth_guard_mismatches?: number;
    /** v266: cumulative count of bars with a discrepancy nothing outside 04:00-20:00 explains (logged, never held). */
    rth_guard_unexplained?: number;
  };
}
```

- [ ] **Step 4: Read the phase in the age label**

In `frontend/src/app/ui/age-hint.ts`, change the models import to:

```typescript
import { MarketPhase, MarketStatus } from '../api/models';
```

Replace `offHoursText` (:48-52) with:

```typescript
/** v266: the off-hours prefix per server phase. `regular` has none (it never
 *  reaches here with a non-regular session). No entry is longer than
 *  `market closed`, so the night labels fit wherever the closed one does. */
const PHASE_PREFIX: Readonly<Partial<Record<MarketPhase, string>>> = {
  overnight: 'overnight',
  premarket: 'pre-market',
  afterhours: 'after hours',
  pause: 'market pause',
  closed: 'market closed',
};

/** The server's phase when it sends a known one; otherwise (an older server)
 *  the v248 rule: `closed`, or pre-market vs after hours from the ET hour. */
function offHoursPrefix(status: MarketStatus, nowMs: number): string {
  const byPhase = status.phase === undefined ? undefined : PHASE_PREFIX[status.phase];
  if (byPhase !== undefined) return byPhase;
  if (status.session === 'closed') return 'market closed';
  return etHour(nowMs) < 12 ? 'pre-market' : 'after hours';
}

function offHoursText(status: MarketStatus, age: string | null, nowMs: number): string | null {
  if (age === null) return null;
  return `${offHoursPrefix(status, nowMs)} · last trade ${age}`;
}

/** v266: snapshots read "as of last close" while nothing trades: the phase
 *  `closed` or `pause`. The overnight session is judged on age, like
 *  pre-market. Without a phase the three-state `closed` rule holds. */
function snapshotsAtClose(status: MarketStatus | null): boolean {
  if (status === null) return false;
  if (status.phase === undefined) return status.session === 'closed';
  return status.phase === 'closed' || status.phase === 'pause';
}
```

In `marketAgeLabel`, replace the off-hours branch (:68-70) with:

```typescript
  if (status && status.session !== 'regular') {
    return { text: offHoursText(status, ageText(age), nowMs), tone: 'closed' };
  }
```

In `snapshotLabel`, replace `if (status?.session === 'closed') {` (:83) with:

```typescript
  if (status !== null && snapshotsAtClose(status)) {
```

The branch body reads `status.last_close_at`; the `!== null` test narrows
`status` to `MarketStatus`, so the body compiles unchanged. Add two lines to
the end of the `marketAgeLabel` doc comment (before ` */`):

```typescript
 * v266: with the server's `phase` the prefix names the overnight session and
 * the 20:00-21:00 pause; without it the v248 rule above stands.
```

- [ ] **Step 5: Run the tests to verify they pass, with every `MarketStatus` literal**

Run: `cd frontend && npx ng test --watch=false --include src/app/ui/age-hint.spec.ts --include src/app/ui/market-value.spec.ts --include src/app/ui/attention/attention.spec.ts --include src/app/ui/attention/market-chip.spec.ts --include src/app/stores/live-values.store.spec.ts --include src/app/stores/risk.store.spec.ts`
Expected: PASS, 0 failed. The other five files build `MarketStatus` literals
without `phase` (optional field) and pass untouched; every pre-v266
`marketAgeLabel` test in `age-hint.spec.ts` passes unchanged.

Then: `cd frontend && npx tsc -p tsconfig.spec.json --noEmit && npx tsc -p tsconfig.app.json --noEmit && npx eslint src/app/ui/age-hint.ts src/app/ui/age-hint.spec.ts src/app/api/models.ts`
Expected: no output.

- [ ] **Step 6: Byte check and the three widths**

Run: `grep -P "\x08" frontend/src/app/ui/age-hint.ts frontend/src/app/ui/age-hint.spec.ts frontend/src/app/api/models.ts`
Expected: no output.

Three widths: the label is text inside `sb-market-value`, whose layout this
task does not touch, and the length spec proves no night prefix is longer
than today's `market closed`. Run the layout audit once against a local
build (`/replicate-prod-db`, `cd frontend && npm run build`, `python admin_ui.py`,
then `node frontend/scripts/browse.mjs login --base http://localhost:1234`):
`node frontend/scripts/layout-audit.mjs --base http://localhost:1234`
Expected: exit 0 at 390, 768 and 1440 (the pages show whatever phase is live at run time).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/ui/age-hint.ts frontend/src/app/ui/age-hint.spec.ts
git commit -m "feat(v266): MarketStatus.phase; age labels name the overnight session and the pause"
```

### Task V266-19: System → Providers: RTH guard line, three widths

**Model:** sonnet — one store pair of computed signals and one panel line with a hint; the panel's spec needs a store fake in both of its `describe` blocks.

**Files:**
- Modify: `frontend/src/app/stores/live-values.store.ts` (two computed signals under `stalled`, :109)
- Modify: `frontend/src/app/workspaces/system/provider-health-panel.ts` (imports; new `RTH_GUARD_HINT`, `RthGuardLine`, `rthGuardLine`; one `<p>` in the template; `live` and `guard` members)
- Test: `frontend/src/app/workspaces/system/provider-health-panel.spec.ts` (store fake in both `beforeEach` blocks; new tests)
- Test: `frontend/src/app/stores/live-values.store.spec.ts` (one new test; not named in the ledger row, no other task touches it)

**Interfaces:**
- Consumes: `MarketStatus.heartbeat.rth_guard_mismatches?: number`, `MarketStatus.heartbeat.rth_guard_unexplained?: number` (V266-18, `models.ts`); the server fills them from the refresher heartbeat row (V266-11 columns, V266-17 `status_block`), cumulative since the columns were added, `0` when missing.
- Produces:
  - `LiveValuesStore.rthGuardMismatches: Signal<number>` and `LiveValuesStore.rthGuardUnexplained: Signal<number>` (`0` until a status names them).
  - `provider-health-panel.ts`: `export const RTH_GUARD_HINT: string`; `export interface RthGuardLine { held: string; unexplained: string; heldBreach: boolean }`; `export function rthGuardLine(status: MarketStatus | null, held: number, unexplained: number): RthGuardLine`.

What the line says, and why here: the RTH guard (V266-12c) screens every new
Alpaca daily bar against 30-minute bins before `write_daily` persists it. A
**held** bar had a field moved by prints outside 04:00-20:00 New York and
was kept out of the cache (with every later bar of that write); an
**unexplained** bar has a discrepancy nothing outside the day session
explains (official open/close, the 2-4 % SIP volume surplus on some tickers)
and is logged and counted, never held. System → Providers is where an
operator reads whether the data feed is sound, so the totals sit at the top
of the "Data providers" panel. Held is the alarm (danger colour plus the
words, as the panel's breaches already do); unexplained is context, so it
stays in the body colour. The line comes from `/market/updates`, not from
`/system/health`, so it shows even when the scan table is unavailable; it
reads `—` only before the first status arrives.

Layout at the three widths: the line is a `<p class="explain">` of inline
spans, so it wraps as text inside the panel's existing 72ch measure on a
phone (390), a tablet (768) and a desktop (1440); no new CSS, no table
column, nothing that can widen the page. The hint is the panel's existing
`sb-hint` (`align="left"`), which the layout audit's `hint` check opens at
all three widths.

- [ ] **Step 1: Write the failing store test**

In `frontend/src/app/stores/live-values.store.spec.ts`, directly after the
test `'stalled follows status.heartbeat.stalled'`, add:

```typescript
  it('rth guard totals follow status.heartbeat, 0 when absent (v266)', () => {
    const counted: MarketUpdates = {
      cursor: 'c1', quotes: [],
      status: { ...status(), heartbeat: { ...status().heartbeat, rth_guard_mismatches: 2, rth_guard_unexplained: 11 } },
    };
    const store = make([of(reply('c0')), of(counted)]);
    expect([store.rthGuardMismatches(), store.rthGuardUnexplained()]).toEqual([0, 0]);
    raiseMarket();
    expect([store.rthGuardMismatches(), store.rthGuardUnexplained()]).toEqual([2, 11]);
  });
```

- [ ] **Step 2: Write the failing panel tests**

In `frontend/src/app/workspaces/system/provider-health-panel.spec.ts`:

Replace the import block at the top with:

```typescript
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { MarketStatus, SystemHealth } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import {
  ProviderHealthPanel,
  RTH_GUARD_HINT,
  breaches,
  providerLines,
  rateText,
  rthGuardLine,
} from './provider-health-panel';
```

Directly after the `HEALTH` constant add:

```typescript
const STATUS: MarketStatus = {
  session: 'closed', phase: 'overnight', last_close_at: null, stale_price_s: 900,
  heartbeat: { beat_at: null, cadence_s: 300, stalled: false, rth_guard_mismatches: 0, rth_guard_unexplained: 11 },
};

/** The store slice the panel reads; each test sets the values it needs. */
const live = {
  status: signal<MarketStatus | null>(STATUS),
  rthGuardMismatches: signal(0),
  rthGuardUnexplained: signal(11),
};

function configure(): void {
  live.status.set(STATUS);
  live.rthGuardMismatches.set(0);
  live.rthGuardUnexplained.set(11);
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), { provide: LiveValuesStore, useValue: live }],
  });
}
```

Replace both existing `beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()], }));`
blocks (in `describe('ProviderHealthPanel'` and in
`describe('ProviderHealthPanel unavailable state'`) with:

```typescript
  beforeEach(configure);
```

Append at the end of the file:

```typescript
describe('rthGuardLine (v266)', () => {
  it('reads dashes before the first status', () =>
    expect(rthGuardLine(null, 0, 0)).toEqual({ held: '—', unexplained: '—', heldBreach: false }));
  it('reads zero held as clean, with the unexplained total beside it', () =>
    expect(rthGuardLine(STATUS, 0, 11)).toEqual({ held: '0', unexplained: '11', heldBreach: false }));
  it('marks any held bar', () =>
    expect(rthGuardLine(STATUS, 2, 11)).toEqual({ held: '2', unexplained: '11', heldBreach: true }));
  it('groups thousands like the scan table', () =>
    expect(rthGuardLine(STATUS, 0, 1234).unexplained).toBe('1,234'));
});

describe('ProviderHealthPanel RTH guard line (v266)', () => {
  beforeEach(configure);

  const guard = (el: HTMLElement) => el.querySelector('[data-testid="rth-guard"]') as HTMLElement;

  it('shows both totals, held in plain text while nothing is held', () => {
    const line = guard(render(HEALTH));
    expect(line.textContent).toContain('Daily-bar guard');
    expect(line.textContent).toContain('0 held');
    expect(line.textContent).toContain('11 unexplained');
    expect(line.querySelector('.breach')).toBeNull();
    expect(line.textContent).not.toContain('kept out of the daily cache');
  });

  it('marks held bars with the danger colour and words', () => {
    live.rthGuardMismatches.set(3);
    const held = guard(render(HEALTH)).querySelector('.breach') as HTMLElement;
    expect(held.textContent).toContain('3 held');
    expect(held.textContent).toContain('kept out of the daily cache');
  });

  it('explains held and unexplained in its hint', () => {
    const tip = guard(render(HEALTH)).querySelector('[role="tooltip"]')!.textContent!.trim();
    expect(tip).toBe(RTH_GUARD_HINT);
    expect(tip).toContain('never held');
  });

  it('still shows when the scan table is unavailable (its source is the market status)', () => {
    const el = render(null);
    expect(el.textContent).toContain('Provider health unavailable');
    expect(guard(el).textContent).toContain('11 unexplained');
  });

  it('reads dashes before the first market status', () => {
    live.status.set(null);
    expect(guard(render(HEALTH)).textContent).toContain('— held');
  });

  it('sits after the explanation paragraph, so the existing explain text stays first', () => {
    const el = render(HEALTH);
    expect(el.querySelector('.explain')!.textContent).toContain('Recent scans, newest first');
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/live-values.store.spec.ts --include src/app/workspaces/system/provider-health-panel.spec.ts`
Expected: FAIL — the build reports `Property 'rthGuardMismatches' does not exist on type 'LiveValuesStore'` and `Module '"./provider-health-panel"' has no exported member 'RTH_GUARD_HINT'` / `'rthGuardLine'`.

- [ ] **Step 4: Add the store signals**

In `frontend/src/app/stores/live-values.store.ts`, directly after
`readonly stalled = computed(() => this.status()?.heartbeat.stalled === true);`
add:

```typescript
  /** v266: cumulative RTH-guard totals from the refresher heartbeat: daily
   *  bars held out of the cache, and bars with an unexplained discrepancy
   *  (logged, never held). 0 until a status names them (older server). */
  readonly rthGuardMismatches = computed(() => this.status()?.heartbeat.rth_guard_mismatches ?? 0);
  readonly rthGuardUnexplained = computed(() => this.status()?.heartbeat.rth_guard_unexplained ?? 0);
```

- [ ] **Step 5: Add the guard line to the panel**

In `frontend/src/app/workspaces/system/provider-health-panel.ts`, replace the
import block with:

```typescript
import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { MarketStatus, ProviderHealthRow, SystemHealth } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { ABSENT, dateTime, num, share } from '../../ui/format';
import { Hint } from '../../ui/hint';
import { Panel } from '../../ui/layout';
```

Directly after the `OLD_PRINT_HINT` constant add:

```typescript
/** v266: the daily-bar guard line's hint. */
export const RTH_GUARD_HINT =
  'New Alpaca daily bars are checked against 30-minute bars before they are stored. ' +
  'Held: a field moved by prints outside 04:00-20:00 New York, so the bar was kept out of the daily cache ' +
  'and retried next cycle. Unexplained: a difference nothing outside the day session explains; ' +
  'it is logged and counted, never held. Both are totals since v266.';

/** v266: the guard line's text, built here so the spec can pin it without a DOM. */
export interface RthGuardLine {
  held: string;
  unexplained: string;
  heldBreach: boolean;
}

/** Dashes before the first market status; otherwise both totals, and any held bar marked. */
export function rthGuardLine(status: MarketStatus | null, held: number, unexplained: number): RthGuardLine {
  if (status === null) return { held: ABSENT, unexplained: ABSENT, heldBreach: false };
  return { held: num(held, 0), unexplained: num(unexplained, 0), heldBreach: held > 0 };
}
```

In the template, directly after the closing `</p>` of the first
`<p class="explain">` paragraph (the one ending `...it is shown here, not alerted on.`)
and before `@if (lines().length) {`, insert:

```html
      <p class="explain" data-testid="rth-guard">
        Daily-bar guard<sb-hint [text]="rthGuardHint" label="About the daily-bar guard" align="left" />:
        <span class="num" [class.breach]="guard().heldBreach">{{ guard().held }} held@if (guard().heldBreach) {<span class="flag"> · kept out of the daily cache</span>}</span>
        · <span class="num">{{ guard().unexplained }} unexplained</span>
      </p>
```

In the class, after `protected readonly oldPrintHint = OLD_PRINT_HINT;` add:

```typescript
  protected readonly rthGuardHint = RTH_GUARD_HINT;
  private readonly live = inject(LiveValuesStore);
  /** From `/market/updates`, not `/system/health`: shown even when the scan table is unavailable. */
  protected readonly guard = computed(() =>
    rthGuardLine(this.live.status(), this.live.rthGuardMismatches(), this.live.rthGuardUnexplained()));
```

Extend the component doc comment with one line:

```typescript
 * v266: above the table, the RTH guard's held and unexplained daily-bar totals.
```

- [ ] **Step 6: Run the tests to verify they pass, with the tab that hosts the panel**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/live-values.store.spec.ts --include src/app/workspaces/system/provider-health-panel.spec.ts --include src/app/workspaces/system/providers-tab.spec.ts --include src/app/workspaces/system/system.spec.ts`
Expected: PASS, 0 failed. Every pre-v266 panel test passes unchanged (they
count `td.breach` and read the first `.explain`, which stays the scan
paragraph). `providers-tab.spec.ts` renders the panel with real HTTP testing
providers; the root `LiveValuesStore` it creates leaves one unanswered
`/api/v1/market/updates` request, which that spec never verifies.

Then: `cd frontend && npx tsc -p tsconfig.spec.json --noEmit && npx tsc -p tsconfig.app.json --noEmit && npx eslint src/app/stores/live-values.store.ts src/app/workspaces/system/provider-health-panel.ts src/app/workspaces/system/provider-health-panel.spec.ts src/app/stores/live-values.store.spec.ts`
Expected: no output.

Run: `grep -P "\x08" frontend/src/app/stores/live-values.store.ts frontend/src/app/workspaces/system/provider-health-panel.ts frontend/src/app/workspaces/system/provider-health-panel.spec.ts frontend/src/app/stores/live-values.store.spec.ts`
Expected: no output.

- [ ] **Step 7: Check the page at the three widths**

Build and serve a local instance (`/replicate-prod-db` first, then
`cd frontend && npm run build`, `python admin_ui.py`, and sign in once with
`node frontend/scripts/browse.mjs login --base http://localhost:1234`). Then:

Run: `node frontend/scripts/layout-audit.mjs --base http://localhost:1234`
Expected: exit 0 at 390, 768 and 1440, `/system?tab=providers` included
(overflow, clipped text, 44px targets on phone and tablet, baseline offsets,
and the `hint` check opening "About the daily-bar guard").

Run: `node frontend/scripts/browse.mjs shots --path "/system?tab=providers" --widths 390,1440 --clip "[data-testid=rth-guard]"`
Expected: two clipped images (2 of the 4 image reads allowed); the line
wraps inside the panel at 390 and sits on one line at 1440, numbers in the
numeric face.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/stores/live-values.store.ts frontend/src/app/stores/live-values.store.spec.ts frontend/src/app/workspaces/system/provider-health-panel.ts frontend/src/app/workspaces/system/provider-health-panel.spec.ts
git commit -m "feat(v266): System Providers shows the RTH guard's held and unexplained totals"
```

### Task V266-20: Docs: known trap, deploy knobs and rollback, Codex mirror

**Model:** haiku — prose placed at named anchors, with every name copied from the plan; the checks are a doc-section test, the guide content test and a key-name script.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new `### v266 session clock and RTH-only daily bars` at the end of `## Updating settings without a code deploy`, directly before `## Not scheduled yet: the option-chain archive`; new paragraph `**Rolling back past v266 ...**` in `## Rolling back`, directly before `**Rolling back past v209: downgrade first, from the new image.**`)
- Modify: `docs/claude/known-traps.md` (new last section `## 23/5 session: the overnight forming bar and the SIP daily basis (v266)`)
- Modify: `AGENTS.md` (the condensed `known-traps.md` line, :194-195)
- Modify: `docs/guide/04-levels.md` (§ Closed bars only, :126 and :130; the chapter sources `strategy_pass.py:completed_frame`, which V266-4 changed; not named in the ledger row, no other task touches it)

**Interfaces:**
- Consumes (names only, all created by earlier tasks): config keys `SESSION_MODEL`, `RTH_BAR_SOURCE` (V266-1) and the 14 phase keys (V266-15); `data_store.ALPACA_RTH_DAILY_DIR` = `market_data/daily_alpaca_rth/` and basis `alpaca-rth` (V266-14); log lines `full refetch (basis-switch)` (V266-14b), `rth rebuild <ticker>: close_approx on <N> day(s), last <date>` (V266-13b), `rth_guard mismatch <ticker> <date> <Fields>`, `rth_guard unexplained <ticker> <date> <Fields>`, `rth_guard rewrite held <ticker>: <N> rewritten bar(s) kept from the cache, nothing written` (V266-12b); heartbeat columns `rth_guard_mismatches`, `rth_guard_unexplained` and Alembic revision `v266_001` (V266-11); `completed_frame` cut at `session.last_regular_close(now)` (V266-4); `last_persistable` and `SIP_DELAY` (V266-3); `scripts/ops/rth_guard_check.py` (V266-9).
- Produces: nothing code reads. V266-21 fills the production column of the new rollout table.

Per-container reload paths (read from the code at plan time, so the doc is
exact): the **bot** re-reads `.env` only on SIGHUP (`bot_core.py`,
`docker compose kill -s HUP bot`); the **admin** re-reads it when its mtime
changes, on the next request (`config.auto_reload_if_changed`, `admin/app.py:287`);
the **refresher** compares the `.env` signature on every inner tick
(`refresher/loop.py:154`). `scripts/ops/env_set.py` edits the bind-mounted
`.env` in place (never `sed -i`, known-traps). Both switches are read per
call, so no restart is needed anywhere.

- [ ] **Step 1: Write the deploy section**

In `docs/deploy/DEPLOY_HETZNER.md`, directly before the line
`## Not scheduled yet: the option-chain archive`, insert the level-3 heading
line `### v266 session clock and RTH-only daily bars` (three `#`, then that
title), one blank line, and then this body:

````markdown
From Sunday 2026-12-06 21:00 New York, US equities trade 23/5: day session
04:00-20:00, a pause 20:00-21:00, and an overnight session 21:00-04:00 whose
prints carry the next trading day's date. Two hot-reloaded switches
(section "Data Sources", both read per call):

| Flag | Values | Default | Production value | Set |
|---|---|---|---|---|
| `SESSION_MODEL` | `23x5` \| `rth` | `23x5` | `23x5` | at the v266 deploy (V266-21 writes the date) |
| `RTH_BAR_SOURCE` | `provider` \| `rebuild` | `provider` | `provider` | at the v266 deploy (V266-21 writes the date) |

A bad value falls back to the default, never to `off`.

**Phase knobs** (seconds, hot-reloaded). The refresher, the admin market
status and the admin price/snapshot staleness are keyed on the session phase
(`overnight`, `premarket`, `regular`, `afterhours`, `pause`, `closed`). The
regular and closed keys stay as they were; the 14 new keys:

| Key | Default | Meaning |
|---|---|---|
| `ADMIN_REFRESH_PREMARKET_S`, `ADMIN_REFRESH_AFTERHOURS_S`, `ADMIN_REFRESH_OVERNIGHT_S` | 300 | refresher quote cycle |
| `ADMIN_REFRESH_PAUSE_S` | 1800 | refresher quote cycle in the 20:00-21:00 pause |
| `ADMIN_STALE_PRICE_PREMARKET_S`, `ADMIN_STALE_PRICE_AFTERHOURS_S`, `ADMIN_STALE_PRICE_OVERNIGHT_S` | 900 | a price older than this is labelled stale and re-queued |
| `ADMIN_SNAPSHOT_PREMARKET_S`, `ADMIN_SNAPSHOT_AFTERHOURS_S`, `ADMIN_SNAPSHOT_OVERNIGHT_S` | 900 | snapshot rebuild interval |
| `ADMIN_SNAPSHOT_PAUSE_S` | 3600 | snapshot rebuild interval in the pause |
| `ADMIN_STALE_SNAPSHOT_PREMARKET_S`, `ADMIN_STALE_SNAPSHOT_AFTERHOURS_S`, `ADMIN_STALE_SNAPSHOT_OVERNIGHT_S` | 1800 | a snapshot older than this is labelled stale |

The defaults equal the old `*_EXTENDED_S` values (the pause takes the
`*_CLOSED_S` cadence and, like `closed`, has no staleness), so nothing
changes outside the new night window. The four `*_EXTENDED_S` keys now serve
only a caller passing the three-state `extended`. Under `SESSION_MODEL=rth`
the phase is never `overnight` or `pause`, so those keys go unused.

**Kill switch 1, the clock: `SESSION_MODEL=rth`.** Use it if the exchanges
slip the launch or the night cadence misbehaves. 20:00-04:00 reads `closed`
again: the refresher cadence, the admin `phase` and staleness, and the
Alpaca price verdict go back to today's three-state behaviour. It never
touches bars.

**Kill switch 2, the bars: `RTH_BAR_SOURCE=rebuild`.** Use it if the RTH
guard holds bars after launch (V266-22 decides). The Alpaca provider then
builds daily bars from 30-minute bins: Open, High, Low from the regular
session, Volume over 04:00-20:00, Close = the provider's daily close when it
lies inside that range, else the 16:00 bin's Open (logged at INFO as
`rth rebuild <ticker>: close_approx on <N> day(s), last <date>`). They are
written under basis `alpaca-rth` to `market_data/daily_alpaca_rth/`, a cache
of their own. What `rebuild` costs:

- **30-minute bins on every daily request.** Each daily fetch, the short
  delta window included, reads 48 rows per symbol per day instead of one, so
  far fewer symbols fit one request (`alpaca_provider.rows_per_symbol`).
- **A cold cache.** The switch logs `full refetch (basis-switch)` once per
  symbol and refetches `DEFAULT_HISTORY_PERIOD` (10 years: about
  80,000-115,000 rows, 8-12 pages per symbol). A symbol whose batch misses
  is served from yfinance for that call and retried, so the `alpaca-rth`
  cache may take a few scan cycles to fill.
- **The Alpaca rate-limit tier is unchecked.** v266 never measured the
  requests per minute a full `rebuild` refetch makes against the account's
  tier. After the switch, watch the bot log for Alpaca errors and the
  Fallback column on System → Providers.

Switching back to `provider` finds the `alpaca-all` files in
`market_data/daily_alpaca/` untouched (no second refetch). The
`daily_alpaca_rth/` folder can stay; never copy files between the two.

**Flipping either switch** (from the laptop, through the wrapper; mirror the
VM `.env` change into the repo per `mirror-prod`):

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py SESSION_MODEL rth && docker compose kill -s HUP bot"
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py RTH_BAR_SOURCE rebuild && docker compose kill -s HUP bot"

Per container: the **bot** (scan, stop monitor, daily-bar writes) applies a
change only on that SIGHUP; check `SIGHUP reload complete -- 1 setting(s) changed`
in its log. The **admin** re-reads `.env` when its mtime changes, on its next
request. The **refresher** compares the `.env` signature on every inner tick.
Neither needs a restart. `env_set.py` edits the bind-mounted `.env` in place;
never `sed -i` it (known-traps).

**The RTH guard** screens each new `alpaca-all` daily bar against 30-minute
bins before it is written. Its log lines (bot log):
`rth_guard mismatch <ticker> <date> <Fields>` (WARNING: a field moved by
prints outside 04:00-20:00; that bar and every later bar of the write are
held and retried next cycle), `rth_guard unexplained <ticker> <date> <Fields>`
(INFO: logged and counted, never held; the SIP basis makes a few of these
normal, see known-traps), and
`rth_guard rewrite held <ticker>: <N> rewritten bar(s) kept from the cache, nothing written`.
Both totals are cumulative columns on the `refresher_heartbeat` row
(`rth_guard_mismatches`, `rth_guard_unexplained`) and show on System →
Providers as "Daily-bar guard". Read-only check:
`bash scripts/ops/ssh-hetzner.sh "grep -h 'rth_guard' /opt/swing-bot/logs/*.log | tail -20"`.
````

- [ ] **Step 2: Write the rollback paragraph**

In the same file, directly before the line
`**Rolling back past v209: downgrade first, from the new image.** The image-only`,
insert:

````markdown
**Rolling back past v266: downgrade `v266_001` first, from the new image.**
The image-only path aborts before `up` when the older image does not know
`v266_001` (the two RTH-guard counter columns on `refresher_heartbeat`). Read
its parent with
`grep -n "^down_revision" swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py`,
then run, from the image that is still running:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade <that down_revision>"

This drops both counters (the totals are lost; nothing else reads them).
Check `alembic history` first for revisions stacked on `v266_001`. Before
any code rollback, try the two switches above: `SESSION_MODEL=rth` restores
the clock and `RTH_BAR_SOURCE` governs the bars, both without a deploy.
`scripts/ops/rollback_to.sh` needs no extra step (PITR restores the database
at the target's own revision).

````

- [ ] **Step 3: Write the known trap**

Append to the end of `docs/claude/known-traps.md`, after one blank line, the
level-2 heading line `## 23/5 session: the overnight forming bar and the SIP daily basis (v266)`
(two `#`, then that title), one blank line, and then this body:

````markdown
From 2026-12-06 US equities trade 23/5: day session 04:00-20:00 New York,
pause 20:00-21:00, overnight 21:00-04:00, whose prints carry the **next**
trading day's date. `session.session_phase`, `trade_date` and
`is_market_live` (switch `SESSION_MODEL`) describe it; `session_state`,
`is_tape_open`, `session_date` and the other old helpers are unchanged and
still call the night `closed`.

- **A next-day-dated forming bar exists from 00:00 New York.**
  `daily_delta._with_forming` attaches every provider bar dated on or after
  the calendar today, and overnight prints start bar D+1 after midnight.
  `strategy_pass.completed_frame(df, now)` therefore keeps rows up to the New
  York date of `session.last_regular_close(now)` and drops every later row,
  at any hour and under either `SESSION_MODEL`. Never key a closed-bar cut
  on the calendar today, on `is_regular_session`, or on "drop the last row":
  between 00:00 and 09:30 that lets the D+1 bar of partial overnight prints
  reach the strategies, which is lookahead into the next session (`no-lookahead`).
  The persist side has the same rule: `write_daily(now=)` keeps bar D only
  when `D <= last_persistable(now)`, the date of the last regular close
  before `now - SIP_DELAY` (16 minutes).
- **Non-trading-dated rows are dropped in the Alpaca provider, never in
  `to_yf_daily`.** A Sunday-dated bar from the 21:00 open goes in
  `AlpacaProvider.daily_bars` / `daily_bars_between`; `to_yf_daily` stays
  byte-identical because the v162 training store uses it.
- **SIP daily bars cannot be rebuilt from 30-minute bins, field by field.**
  Measured 2026-12-04 (8 tickers, 112 days, `scripts/ops/rth_guard_check.py`):
  Open is the official opening print (inside the 09:30 bin, not that bin's
  Open); Close is the official closing print (off the 16:00 bin's Open beyond
  tolerance on about 8 days in 42); High and Low are the regular-session
  range; Volume is the **04:00-20:00** sum, not the regular session's, and on
  some tickers (AAPL, MSFT, IWM, GLD) 2.1-4.4 % above even that, with no
  print that explains it. So the guard (`rth_guard.attribute_bar`)
  attributes, it does not reconstruct: a field is held only when prints
  outside 04:00-20:00 explain its difference (premarket too, for the Open).
  Anything else is `rth_guard unexplained <ticker> <date> <Fields>` (INFO),
  counted in `refresher_heartbeat.rth_guard_unexplained`, never held. Do not
  "fix" unexplained volume by tightening the check: it is the SIP basis. A
  held field (`rth_guard mismatch ...`, WARNING, `rth_guard_mismatches`) is
  the real signal.
- **A held bar holds every later bar of its write**, so the cache never gains
  a hole; a held rewrite keeps the whole cached frame. The day's own
  20:00-24:00 bins do not exist at a 16:16 write, so an evening leak into a
  written bar is caught only when a later refetch changes that bar.
- **Three daily caches now, one basis each.** `market_data/daily_alpaca_rth/`
  (basis `alpaca-rth`, written only under `RTH_BAR_SOURCE=rebuild`) joins
  `daily_alpaca/` (`alpaca-all`) and `daily/` (yfinance). Each refuses the
  others' frames; never copy a file across. Rebuilt bars are not
  guard-screened (they come from the same bins). `close_approx` lives only
  in the frame's `attrs` and an INFO line: the caches hold OHLCV only.
- **The guard screens `alpaca-all` only.** yfinance daily bars are measured
  by `scripts/ops/rth_guard_check.py`, never screened on write.
````

- [ ] **Step 4: Mirror the trap into `AGENTS.md`**

In `AGENTS.md`, replace the two-line `known-traps.md` bullet (:194-195) with:

```markdown
- `known-traps.md`: data caching (every provider call goes through `core/marketdata/shared/`), scan output, embeds, the 2% stop
  cap/clamp, the liquidity floor, production `.env` (never `sed -i`), the v245 analysis prefix cache (`ANALYSIS_CACHE`),
  the 23/5 overnight forming bar and the SIP daily basis (v266, `SESSION_MODEL`, `RTH_BAR_SOURCE`).
```

- [ ] **Step 5: Bring the guide chapter in line with `completed_frame`**

In `docs/guide/04-levels.md`, § Closed bars only, replace the sentence
`Strategy signals read [completed bars](/insights/guide/glossary#completed-bar) only: during the trading session the still-forming bar is dropped, so the live scan sees the bars a backtest of that day would see.`
with:

```markdown
Strategy signals read [completed bars](/insights/guide/glossary#completed-bar) only: every bar dated after the last completed regular session is dropped, at any hour, so the live scan sees the bars a backtest of that day would see. That includes the next day's bar that overnight trading starts forming at midnight New York.
```

and replace the line
`` `strategy_pass.completed_frame(df, now)` removes only today's bar, and only during the regular session. ``
(the first sentence under "Under the hood") with:

```markdown
`strategy_pass.completed_frame(df, now)` keeps bars up to the New York date of the last regular close (`session.last_regular_close(now)`, early closes included) and drops every later one.
```

Leave `reviewed_for` alone: `/close-out` sets it to the new bot version.

- [ ] **Step 6: Check every name against the code, and the touched chapters**

Run:

```bash
python - <<'EOF'
from pathlib import Path
from swingbot import config
doc = Path("docs/deploy/DEPLOY_HETZNER.md").read_text(encoding="utf-8")
keys = ["SESSION_MODEL", "RTH_BAR_SOURCE"] + [
    f"ADMIN_{kind}_{phase}_S"
    for kind, phases in [("REFRESH", ["PREMARKET", "AFTERHOURS", "OVERNIGHT", "PAUSE"]),
                         ("STALE_PRICE", ["PREMARKET", "AFTERHOURS", "OVERNIGHT"]),
                         ("SNAPSHOT", ["PREMARKET", "AFTERHOURS", "OVERNIGHT", "PAUSE"]),
                         ("STALE_SNAPSHOT", ["PREMARKET", "AFTERHOURS", "OVERNIGHT"])]
    for phase in phases]
assert len(keys) == 16
missing_doc = [k for k in keys if f"`{k}" not in doc]
missing_cfg = [k for k in keys if not hasattr(config, k)]
print("missing in doc:", missing_doc, "missing in config:", missing_cfg)
assert not missing_doc and not missing_cfg
for name in ("daily_alpaca_rth", "full refetch (basis-switch)", "rth_guard unexplained", "v266_001"):
    assert name in doc, name
print("ok")
EOF
```

Expected: `missing in doc: [] missing in config: []` then `ok`.

Run: `python scripts/dev/guide_sources.py main..HEAD`
Expected: it names `docs/guide/04-levels.md` (source `strategy_pass.py:completed_frame`, updated in Step 5) and the chapters that list `swingbot/config.py` fields (01, 03, 04): those fields did not change, so they need no text. Write the result into the task's report so `/close-out` records `guide: no reader-visible change` for 01 and 03.

- [ ] **Step 7: Run the doc tests**

Run: `python scripts/dev/testrun.py file tests/hooks/test_doc_sections.py tests/hooks/test_codex_mirror.py tests/admin/test_guide_content.py`
Expected: PASS, `0 failed`, `0 xfailed`. `test_doc_sections.py` pins the
skill-read headings of `known-traps.md` (the new section goes last and its
heading matches none of the skills' arguments); `test_guide_content.py`
checks `04-levels.md`'s sources and placeholders.

Run: `grep -P "\x08" docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md AGENTS.md docs/guide/04-levels.md`
Expected: no output.

- [ ] **Step 8: Commit (two scoped commits)**

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v266): deploy knobs, kill switches with reload paths, rebuild cost, v266_001 rollback"
git add docs/claude/known-traps.md AGENTS.md docs/guide/04-levels.md
git commit -m "docs(v266): known trap for the overnight forming bar and the SIP daily basis; guide closed-bar rule"
```

