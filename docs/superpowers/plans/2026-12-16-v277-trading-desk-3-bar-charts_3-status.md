# v277 — Trading desk, release 3, part 3: the status model and its menu

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.2 and "Brief-time corrections, release 3", items 4–9)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-59, V277-59b, V277-60, V277-60c (the status button, V277-60b and V277-60d, is part 4). This part writes the status model once, in `shell/live/live-state.ts` (pure, it reads no store): ranked `StatusEntry` rows and a `StatusSummary` (worst first, "+n" for the other states ranked 1–8, the full labels for the accessible name). The phase table lives in `ui/attention/phase-words.ts` so that `ui/` never imports from `shell/`; `live-state.ts` re-exports it. Then two presentational components draw the model: `sb-status-menu` (the menu body, which reads the figure stores itself) and `sb-status-button` (label, "+n", live regions, a popover from 1024px and an `sb-drawer` below). Nothing here touches the shell: V277-62 builds the `StatusInput` from the shell's stores and puts the button in the bar; V277-61 draws the banners. `liveWarnings`, `alarmFor` and the dock helpers stay as they are until V277-62/63 delete them.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Release 1 and 2 edited several of the files below: find code by selector or symbol, never by a line number quoted here.

# Phase 29: the status model, worded once

### Task V277-59: Status entries: ranks 1, 2, 3, 6, 7 and the stream split

**Model:** sonnet — a pure, table-driven rule set whose ranks and exact words other tasks and v278's grep depend on.

`live-state.ts` stays the one place that words a state (spec §3.2, correction 4). This task adds the status types, the fixed words of every state, and the rules for ranks 1, 2, 3, 6 and 7, splitting the event stream: `dead` is rank 3 "Disconnected", `degraded` joins rank 6 "Data stale". V277-59b adds ranks 4, 5, 8 and 9 and the summary. `liveWarnings`, `alarmFor`, `warningLabel` and the dock helpers are not touched: the shell still reads them until V277-62/63 delete them, and their specs stay green.

**Files:**
- Modify: `frontend/src/app/shell/live/live-state.ts`, `frontend/src/app/shell/live/live-state.spec.ts`

**Interfaces:**
- Consumes: `ConnectionState` (`stores/connection.store.ts`: `'connecting' | 'live' | 'degraded' | 'dead'`); `TapeShock`, `MarketPhase` (`api/models.ts`); `RegimeBanner` (`stores/regime.store.ts`); `IntradaySegment` (`stores/intraday-trend.store.ts`); the file's own `heatTone`, `scanStale`, `ABSENT`.
- Produces (ledger contract): `type StatusKind`, `type StatusRank`, `interface StatusEntry { kind; rank; label; short; banner }`, `type KillswitchState = 'engaged' | 'unknown' | 'off'`, `interface StatusInput` (all twelve fields; `now` is epoch ms, `sessionActive` is a plain boolean the shell passes as `true` while unknown), `statusEntries(i: StatusInput): StatusEntry[]` (rank order; this task's ranks only). Also, for V277-60's menu rows (no ledger change: same file): `KILLSWITCH_WORDS: Readonly<Record<KillswitchState, string>>` and `awaitingText(count: number | null): string`. V277-59b extends `STATUS_RULES`; it relies on `STATUS_WORDS` already holding the fixed words of `shock`, `paused` and `intraday`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/shell/live/live-state.spec.ts`, replace the import block from `'./live-state'` with:

```ts
import {
  DOCK_DEFAULT_OPEN, DOCK_PREF_KEY, KILLSWITCH_WORDS, LiveWarning, LiveWarningInput, StatusEntry, StatusInput, StatusKind,
  alarmFor, awaitingText, dockDefaultOpen, heatStripText, heatTone, isStale, liveTime, liveWarnings, readDockOpen,
  statusEntries, warningLabel, writeDockOpen,
} from './live-state';
```

and append at the end of the file:

```ts
/* -- v277 §3.2: the status button's states ------------------------------ */

const calmStatus: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: ago(2), now: NOW.getTime(), sessionActive: true,
  utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
/** The states that need attention (ranks 1-8); the phase entry (rank 9, V277-59b) is left out,
 *  so these tests hold before and after it lands. */
const raised = (change: Partial<StatusInput> = {}): StatusKind[] =>
  statusEntries({ ...calmStatus, ...change }).filter((e) => e.rank < 9).map((e) => e.kind);
const entryOf = (change: Partial<StatusInput>, kind: StatusKind): StatusEntry | undefined =>
  statusEntries({ ...calmStatus, ...change }).find((e) => e.kind === kind);

describe('statusEntries: ranks 1, 2, 3, 6 and 7 (v277 §3.2, corrections 4 and 7)', () => {
  it('raises nothing on a calm book', () => expect(raised()).toEqual([]));

  it.each<[Partial<StatusInput>, StatusKind[]]>([
    [{ killswitch: 'engaged' }, ['killswitch-engaged']],
    [{ killswitch: 'unknown' }, ['killswitch-unknown']],
    [{ botAlive: false }, ['bot-down']],
    [{ streamState: 'dead' }, ['disconnected']],
    [{ streamState: 'degraded' }, ['stale']],
    [{ streamState: 'connecting' }, []],
    [{ lastSuccess: ago(20) }, ['stale']],
    [{ lastSuccess: null }, ['stale']],
    [{ utilisationPct: 85 }, ['near-cap']],
    [{ utilisationPct: 100 }, ['near-cap']],
    [{ utilisationPct: 100.1 }, ['over-cap']],
    [{ utilisationPct: null }, []],
  ])('%o -> %o', (change, expected) => expect(raised(change)).toEqual(expected));

  it('splits the stream: only dead is Disconnected, degraded reads Data stale', () => {
    expect(entryOf({ streamState: 'dead' }, 'disconnected')?.label).toBe('Disconnected');
    expect(entryOf({ streamState: 'degraded' }, 'disconnected')).toBeUndefined();
    expect(entryOf({ streamState: 'degraded' }, 'stale')?.label).toBe('Data stale');
  });

  it('raises one Data stale for a degraded stream and an old scan together', () => {
    expect(raised({ streamState: 'degraded', lastSuccess: ago(20) })).toEqual(['stale']);
  });

  it('raises no scan staleness outside the scan session, nor before /health answers', () => {
    expect(raised({ sessionActive: false, lastSuccess: ago(3000) })).toEqual([]);
    expect(raised({ botAlive: null, lastSuccess: null })).toEqual([]);
  });

  it('takes the clock as epoch milliseconds', () => {
    expect(raised({ now: NOW.getTime() + 20 * 60_000 })).toEqual(['stale']);
  });

  it('lists every state at once, worst first', () => {
    expect(raised({ killswitch: 'engaged', botAlive: false, streamState: 'dead', lastSuccess: ago(300), utilisationPct: 130 }))
      .toEqual(['killswitch-engaged', 'bot-down', 'disconnected', 'stale', 'over-cap']);
  });

  it.each<[Partial<StatusInput>, StatusKind, Omit<StatusEntry, 'kind'>]>([
    [{ killswitch: 'engaged' }, 'killswitch-engaged', { rank: 1, label: 'Killswitch engaged', short: 'Killswitch', banner: true }],
    [{ killswitch: 'unknown' }, 'killswitch-unknown', { rank: 1, label: 'Killswitch unknown', short: 'Killswitch', banner: true }],
    [{ botAlive: false }, 'bot-down', { rank: 2, label: 'Bot down', short: 'Bot down', banner: true }],
    [{ streamState: 'dead' }, 'disconnected', { rank: 3, label: 'Disconnected', short: 'Offline', banner: true }],
    [{ streamState: 'degraded' }, 'stale', { rank: 6, label: 'Data stale', short: 'Stale', banner: false }],
    [{ utilisationPct: 130 }, 'over-cap', { rank: 7, label: 'Over cap', short: 'Over cap', banner: false }],
    [{ utilisationPct: 85 }, 'near-cap', { rank: 7, label: 'Near cap', short: 'Near cap', banner: false }],
  ])('words %o as %s', (change, kind, words) => expect(entryOf(change, kind)).toEqual({ kind, ...words }));
});

describe('the status menu rows worded here (v277 §3.2)', () => {
  it('words the killswitch row in each state', () => {
    expect(KILLSWITCH_WORDS).toEqual({ engaged: 'Killswitch engaged', unknown: 'Killswitch unknown', off: 'Killswitch off' });
  });
  it.each<[number | null, string]>([[null, 'Orders waiting —'], [0, 'No orders waiting'], [1, '1 order waiting'], [3, '3 orders waiting']])(
    'awaitingText(%s) is %s', (count, text) => expect(awaitingText(count)).toBe(text));
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/live/live-state.spec.ts`
Expected: FAIL — `statusEntries`, `KILLSWITCH_WORDS` and `awaitingText` are not exported (`statusEntries is not a function`); the older describes still pass.

- [ ] **Step 3: Implement**

In `frontend/src/app/shell/live/live-state.ts`:

1. Replace the first import line with these three (type-only imports of interfaces are elided, so no store is loaded):

```ts
import { LiveHeat, MarketPhase, Preferences, TapeShock } from '../../api/models';
import { IntradaySegment } from '../../stores/intraday-trend.store';
import { RegimeBanner } from '../../stores/regime.store';
```

2. In the doc comment at the top of the file, after "so a state never reads two ways on two surfaces.", add the sentence
   ` * v277 §3.2: the status button's ranked states are worded here too (statusEntries).`

3. Insert this block directly above the `/* -- the dock's open/collapsed preference` comment:

```ts
/* -- the status button's states (spec v277 §3.2, corrections 4-8) --------- */

export type KillswitchState = 'engaged' | 'unknown' | 'off';
export type StatusKind =
  | 'killswitch-engaged' | 'killswitch-unknown' | 'bot-down' | 'disconnected' | 'shock' | 'paused'
  | 'stale' | 'over-cap' | 'near-cap' | 'trend' | 'intraday' | 'phase';
/** 1 is the most serious; 9 (the market phase) is what the button reads when nothing needs attention. */
export type StatusRank = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9;

export interface StatusEntry {
  kind: StatusKind;
  rank: StatusRank;
  /** The full words: the label from 640px and always in the accessible name. */
  label: string;
  /** The phone's words, below 640px. */
  short: string;
  /** Ranks 1-5 are also banners (the kept killswitch strip and refresher banner, new ones for 2-4). */
  banner: boolean;
}

/** The store values the shell hands over; this file reads no store. */
export interface StatusInput {
  killswitch: KillswitchState;
  botAlive: boolean | null;
  streamState: ConnectionState;
  lastSuccess: string | null;
  /** Epoch milliseconds (the shell's CLOCK). */
  now: number;
  /** The heartbeat's `session_active`. The shell passes `true` while it is unknown (an older bot),
   *  which is how scanStale already reads null. */
  sessionActive: boolean;
  utilisationPct: number | null;
  shock: TapeShock | null;
  /** LiveValuesStore.stalled: the refresher's heartbeat stopped. */
  pricesPaused: boolean;
  regime: RegimeBanner | null;
  intraday: IntradaySegment | null;
  phase: MarketPhase | null;
}

interface StatusWords { label: string; short: string }
type FixedKind = Exclude<StatusKind, 'trend' | 'phase'>;

/** Every state whose words never change; trend and phase take theirs from the reading (V277-59b). */
const STATUS_WORDS: Readonly<Record<FixedKind, StatusWords>> = {
  'killswitch-engaged': { label: 'Killswitch engaged', short: 'Killswitch' },
  'killswitch-unknown': { label: 'Killswitch unknown', short: 'Killswitch' },
  'bot-down': { label: 'Bot down', short: 'Bot down' },
  disconnected: { label: 'Disconnected', short: 'Offline' },
  shock: { label: 'Market shock', short: 'Shock' },
  paused: { label: 'Prices paused', short: 'Paused' },
  stale: { label: 'Data stale', short: 'Stale' },
  'over-cap': { label: 'Over cap', short: 'Over cap' },
  'near-cap': { label: 'Near cap', short: 'Near cap' },
  intraday: { label: 'Intraday down', short: 'Down' },
};

interface StatusRule {
  kind: StatusKind;
  rank: StatusRank;
  banner: boolean;
  applies: (i: StatusInput) => boolean;
  words: (i: StatusInput) => StatusWords;
}

const fixed = (kind: FixedKind) => (): StatusWords => STATUS_WORDS[kind];

/** The scans are stale (the 900 s rule) or the stream is degraded: one rank-6 state (correction 4). */
const dataStale = (i: StatusInput): boolean => i.streamState === 'degraded'
  || scanStale({ botAlive: i.botAlive, lastSuccess: i.lastSuccess, now: new Date(i.now), sessionActive: i.sessionActive });

/** Worst first. Rank 1 holds two kinds that never apply together, as does rank 7. */
const STATUS_RULES: readonly StatusRule[] = [
  { kind: 'killswitch-engaged', rank: 1, banner: true, applies: (i) => i.killswitch === 'engaged', words: fixed('killswitch-engaged') },
  { kind: 'killswitch-unknown', rank: 1, banner: true, applies: (i) => i.killswitch === 'unknown', words: fixed('killswitch-unknown') },
  { kind: 'bot-down', rank: 2, banner: true, applies: (i) => i.botAlive === false, words: fixed('bot-down') },
  { kind: 'disconnected', rank: 3, banner: true, applies: (i) => i.streamState === 'dead', words: fixed('disconnected') },
  { kind: 'stale', rank: 6, banner: false, applies: dataStale, words: fixed('stale') },
  { kind: 'over-cap', rank: 7, banner: false, applies: (i) => heatTone(i.utilisationPct) === 'over', words: fixed('over-cap') },
  { kind: 'near-cap', rank: 7, banner: false, applies: (i) => heatTone(i.utilisationPct) === 'near', words: fixed('near-cap') },
];

/** Every state that applies, worst first (spec v277 §3.2). */
export function statusEntries(i: StatusInput): StatusEntry[] {
  return STATUS_RULES.filter((rule) => rule.applies(i))
    .map(({ kind, rank, banner, words }) => ({ kind, rank, banner, ...words(i) }));
}

/** The status menu's killswitch row (spec v277 §3.2). */
export const KILLSWITCH_WORDS: Readonly<Record<KillswitchState, string>> = {
  engaged: STATUS_WORDS['killswitch-engaged'].label,
  unknown: STATUS_WORDS['killswitch-unknown'].label,
  off: 'Killswitch off',
};

/** The status menu's orders-waiting row: '3 orders waiting', 'No orders waiting', 'Orders waiting —'. */
export function awaitingText(count: number | null): string {
  if (count === null) return `Orders waiting ${ABSENT}`;
  if (count === 0) return 'No orders waiting';
  return `${count} ${count === 1 ? 'order' : 'orders'} waiting`;
}
```

`ConnectionState` is already imported. Do not edit `LiveWarning`, `WARNING_RULES`, `WARNING_LABELS`, `liveWarnings`, `warningLabel`, `ALARM_RULES` or `alarmFor`: the strip, the fold strip and the alarm chip still read the old merged `disconnected`, and V277-62/63 delete them with their readers.

- [ ] **Step 4: Run the spec and check the v278 grep**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/live/live-state.spec.ts --include src/app/shell/live/live-dock.spec.ts`
Expected: PASS, 0 failed (`live-dock.spec.ts` is the old reader of this file and must not move).

Run: `git grep -n "Killswitch unknown" -- frontend/src/app/shell`
Expected: at least `frontend/src/app/shell/live/live-state.ts` (v278 gate A4).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/live/live-state.ts frontend/src/app/shell/live/live-state.spec.ts
git commit -m "feat(v277): ranked status entries, ranks 1-3, 6, 7 and the stream split (V277-59)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-59b: Ranks 4, 5, 8, 9, the phase words and the summary

**Model:** sonnet — completes the ranked model across four sources and a new `ui/` module whose import direction is a rule.

Corrections 4–6: shock, paused, trend and intraday are worded in `live-state.ts` from values the shell hands over; rank 9 is the market phase in sentence case. The phase table and `phaseOf` live in `ui/attention/phase-words.ts` (index Handoff, controller item 2), next to `market-chip.ts` which V277-67 points at them, and `live-state.ts` re-exports both: nothing in `ui/` imports from `shell/`. `MARKET_CHIP_TEXT` is not touched here (V277-67 deletes it).

**Files:**
- Create: `frontend/src/app/ui/attention/phase-words.ts`, `frontend/src/app/ui/attention/phase-words.spec.ts`
- Modify: `frontend/src/app/shell/live/live-state.ts`, `frontend/src/app/shell/live/live-state.spec.ts`

**Interfaces:**
- Consumes: V277-59's `StatusInput`, `StatusEntry`, `STATUS_WORDS`, `STATUS_RULES`, `statusEntries`; `marketClosed(status: MarketStatus | null): boolean` (`ui/attention/attention.ts`: a known phase is closed when `closed` or `pause`, else the session is not `regular`); `MarketPhase`, `MarketStatus`, `TapeShock`, `ShockLabel` (`api/models.ts`); `RegimeBanner.label` (e.g. `'Correction'`, `'Correction · Stress'`); `IntradaySegment.label` (`'Up' | 'Down' | 'Neutral' | 'Off hours' | 'No data'`).
- Produces (ledger contract): in `ui/attention/phase-words.ts`, re-exported by `live-state.ts`: `PHASE_WORDS: Readonly<Record<MarketPhase, { label: string; short: string }>>`, `phaseOf(status: MarketStatus | null): MarketPhase`. In `live-state.ts`: `statusEntries` adds `shock` (rank 4, `shock.label === 'SHOCK'`), `paused` (5), `trend` (8), `intraday` (8) and exactly one `phase` entry (9), last; `interface StatusSummary { top; more; label; short; accessibleName; killswitch }`; `statusSummary(entries: readonly StatusEntry[]): StatusSummary`. Also exported for the menu (same file): `trendWord(label: string): string`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/ui/attention/phase-words.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { MarketPhase, MarketStatus } from '../../api/models';
import { PHASE_WORDS, phaseOf } from './phase-words';

const status = (session: MarketStatus['session'], phase?: string): MarketStatus => ({
  session, phase: phase as MarketPhase | undefined, last_close_at: null, stale_price_s: null,
  heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
});

describe('PHASE_WORDS: the market phase in sentence case (v277 correction 6)', () => {
  it('words every phase, full and short', () => {
    expect(PHASE_WORDS).toEqual({
      regular: { label: 'Market open', short: 'Open' },
      premarket: { label: 'Pre-market', short: 'Pre' },
      afterhours: { label: 'After hours', short: 'After' },
      overnight: { label: 'Overnight', short: 'Overnight' },
      pause: { label: 'Market pause', short: 'Pause' },
      closed: { label: 'Market closed', short: 'Closed' },
    });
  });

  it('never shouts: each word is sentence case', () => {
    for (const { label, short } of Object.values(PHASE_WORDS)) {
      for (const word of [label, short]) expect(word).toBe(word.charAt(0).toUpperCase() + word.slice(1).toLowerCase());
    }
  });

  it('imports nothing from shell/ (ui/ never reaches into the shell)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/attention/phase-words.ts'), 'utf8');
    expect(source).not.toMatch(/from '[^']*shell\//);
  });
});

describe('phaseOf: the server phase, else the v253 session rule', () => {
  it.each<MarketPhase>(['overnight', 'premarket', 'regular', 'afterhours', 'pause', 'closed'])(
    'takes the server phase %s', (phase) => expect(phaseOf(status('regular', phase))).toBe(phase));
  it.each<[MarketStatus | null, MarketPhase]>([
    [status('regular'), 'regular'],
    [status('extended'), 'closed'],
    [status('closed'), 'closed'],
    [status('regular', 'lunch'), 'regular'],
    [status('closed', 'lunch'), 'closed'],
    [null, 'regular'],
  ])('reads %o as %s', (value, phase) => expect(phaseOf(value)).toBe(phase));
});
```

In `frontend/src/app/shell/live/live-state.spec.ts`, replace the existing `import { LiveHeat } from '../../api/models';` line with these four lines:

```ts
import { LiveHeat, MarketPhase, ShockLabel, TapeShock } from '../../api/models';
import { IntradaySegment } from '../../stores/intraday-trend.store';
import { RegimeBanner } from '../../stores/regime.store';
import { PHASE_WORDS as UI_PHASE_WORDS } from '../../ui/attention/phase-words';
```

and replace the `'./live-state'` import block (V277-59's) with:

```ts
import {
  DOCK_DEFAULT_OPEN, DOCK_PREF_KEY, KILLSWITCH_WORDS, LiveWarning, LiveWarningInput, PHASE_WORDS, StatusEntry, StatusInput,
  StatusKind, alarmFor, awaitingText, dockDefaultOpen, heatStripText, heatTone, isStale, liveTime, liveWarnings, phaseOf,
  readDockOpen, statusEntries, statusSummary, trendWord, warningLabel, writeDockOpen,
} from './live-state';
```

Append at the end of the file:

```ts
const regimeAt = (label: string): RegimeBanner => ({
  kind: 'reading', tone: 'correction', label, since: 3, numbers: null, words: null, pullback: false, accessibleName: `Regime ${label}`,
});
const intradayAt = (label: IntradaySegment['label']): IntradaySegment => ({
  label, since: '11:15 ET', tone: label === 'Down' ? 'neg' : 'muted', text: `Intraday: ${label}`, arrow: '·',
});
const shockAt = (label: ShockLabel): TapeShock => ({
  label, since: null, as_of: null, breadth_pct: null, sectors_down: null, sectors_total: null, spy_atr_move: null,
  qqq_atr_move: null, vix_level: null, vix_chg_pct: null, vix_missing: false,
});
const kinds = (change: Partial<StatusInput> = {}) => statusEntries({ ...calmStatus, ...change }).map((e) => e.kind);

describe('statusEntries: ranks 4, 5, 8 and 9 (v277 §3.2, corrections 4-6)', () => {
  it('raises Market shock on SHOCK only, a rank-4 banner', () => {
    expect(entryOf({ shock: shockAt('SHOCK') }, 'shock')).toEqual({ kind: 'shock', rank: 4, label: 'Market shock', short: 'Shock', banner: true });
    expect(raised({ shock: shockAt('NORMAL') })).toEqual([]);
    expect(raised({ shock: shockAt('RECOVERY') })).toEqual([]);
  });

  it('raises Prices paused while the refresher has stalled, a rank-5 banner', () => {
    expect(entryOf({ pricesPaused: true }, 'paused')).toEqual({ kind: 'paused', rank: 5, label: 'Prices paused', short: 'Paused', banner: true });
  });

  it('raises the regime word whenever the daily banner shows', () => {
    expect(entryOf({ regime: regimeAt('Correction') }, 'trend')).toEqual({ kind: 'trend', rank: 8, label: 'Correction', short: 'Correction', banner: false });
    expect(entryOf({ regime: regimeAt('Correction · Stress') }, 'trend')?.label).toBe('Correction');
    expect(entryOf({ regime: regimeAt('BEAR') }, 'trend')?.label).toBe('Bear');
  });

  it.each<[IntradaySegment['label'], MarketPhase | null, boolean]>([
    ['Down', 'regular', true], ['Down', 'premarket', true], ['Down', 'afterhours', true], ['Down', 'overnight', true],
    ['Down', null, true], ['Down', 'closed', false], ['Down', 'pause', false],
    ['Up', 'regular', false], ['Neutral', 'regular', false], ['Off hours', 'regular', false], ['No data', 'regular', false],
  ])('raises Intraday down for %s in phase %s: %s', (label, phase, shown) => {
    const found = entryOf({ intraday: intradayAt(label), phase }, 'intraday');
    expect(found ?? null).toEqual(shown ? { kind: 'intraday', rank: 8, label: 'Intraday down', short: 'Down', banner: false } : null);
  });

  it.each(Object.entries(PHASE_WORDS) as [MarketPhase, { label: string; short: string }][])(
    'ends with exactly one phase entry for %s', (phase, words) => {
      const entries = statusEntries({ ...calmStatus, phase });
      expect(entries.filter((e) => e.kind === 'phase')).toEqual([{ kind: 'phase', rank: 9, banner: false, ...words }]);
      expect(entries.at(-1)?.kind).toBe('phase');
    });

  it('reads an unknown phase as phaseOf(null), Market open', () => {
    expect(entryOf({ phase: null }, 'phase')?.label).toBe('Market open');
  });

  it('puts every state in rank order', () => {
    expect(kinds({
      killswitch: 'unknown', botAlive: false, streamState: 'dead', shock: shockAt('SHOCK'), pricesPaused: true,
      lastSuccess: ago(30), utilisationPct: 90, regime: regimeAt('Correction'), intraday: intradayAt('Down'), phase: 'afterhours',
    })).toEqual(['killswitch-unknown', 'bot-down', 'disconnected', 'shock', 'paused', 'stale', 'near-cap', 'trend', 'intraday', 'phase']);
  });

  it('re-exports the ui/ phase table and phaseOf unchanged', () => {
    expect(PHASE_WORDS).toBe(UI_PHASE_WORDS);
    expect(phaseOf(null)).toBe('regular');
  });

  it.each([['Correction', 'Correction'], ['Correction · Stress', 'Correction'], ['BEAR', 'Bear'], ['Bear market', 'Bear market'], ['No reading', 'No reading']])(
    'trendWord(%s) is %s', (label, word) => expect(trendWord(label)).toBe(word));
});

describe('statusSummary: worst first, +n for the others ranked 1-8 (v277 §3.2)', () => {
  it('reads the phase alone on a calm book', () => {
    expect(statusSummary(statusEntries(calmStatus))).toEqual({
      top: { kind: 'phase', rank: 9, label: 'Market open', short: 'Open', banner: false },
      more: 0, label: 'Market open', short: 'Open', accessibleName: 'Status: Market open', killswitch: false,
    });
  });

  it('leads with the worst state and counts the others, never the phase', () => {
    const summary = statusSummary(statusEntries({ ...calmStatus, killswitch: 'engaged', botAlive: false, regime: regimeAt('Correction') }));
    expect(summary.top.kind).toBe('killswitch-engaged');
    expect([summary.more, summary.label, summary.short]).toEqual([2, 'Killswitch engaged +2', 'Killswitch +2']);
    expect(summary.accessibleName).toBe('Status: Killswitch engaged, Bot down, Correction, Market open');
    expect(summary.killswitch).toBe(true);
  });

  it('never hides a dead bot behind a stale scan', () => {
    const summary = statusSummary(statusEntries({ ...calmStatus, botAlive: false, lastSuccess: ago(40) }));
    expect([summary.top.kind, summary.label]).toEqual(['bot-down', 'Bot down +1']);
    expect(summary.killswitch).toBe(false);
  });

  it('reads a trend alone with no count', () => {
    const summary = statusSummary(statusEntries({ ...calmStatus, regime: regimeAt('Correction'), phase: 'closed' }));
    expect([summary.label, summary.short, summary.more]).toEqual(['Correction', 'Correction', 0]);
    expect(summary.accessibleName).toBe('Status: Correction, Market closed');
  });

  it('falls back to the phaseOf(null) phase for an empty list', () => {
    expect(statusSummary([]).label).toBe('Market open');
  });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/phase-words.spec.ts --include src/app/shell/live/live-state.spec.ts`
Expected: FAIL — `./phase-words` does not exist; `statusSummary`, `trendWord`, `PHASE_WORDS` are not exported from `live-state`.

- [ ] **Step 3: Implement**

Create `frontend/src/app/ui/attention/phase-words.ts`:

```ts
import { MarketPhase, MarketStatus } from '../../api/models';
import { marketClosed } from './attention';

/**
 * The market phase in sentence case (spec v277 §3.2, correction 6): the status
 * button's rank 9 and, from V277-67, the market chip and the live pill. Lives in
 * ui/ so ui/ readers never import from shell/; shell/live/live-state.ts
 * re-exports it and stays the one place a state is worded.
 */
export const PHASE_WORDS: Readonly<Record<MarketPhase, { label: string; short: string }>> = {
  regular: { label: 'Market open', short: 'Open' },
  premarket: { label: 'Pre-market', short: 'Pre' },
  afterhours: { label: 'After hours', short: 'After' },
  overnight: { label: 'Overnight', short: 'Overnight' },
  pause: { label: 'Market pause', short: 'Pause' },
  closed: { label: 'Market closed', short: 'Closed' },
};

/** The server's v266 phase when it sends a known one; otherwise the v253 rule
 *  (`marketClosed` on the session): closed outside the regular session, else regular.
 *  No status yet reads regular. */
export function phaseOf(status: MarketStatus | null): MarketPhase {
  const phase = status?.phase;
  if (phase && Object.hasOwn(PHASE_WORDS, phase)) return phase;
  return marketClosed(status) ? 'closed' : 'regular';
}
```

In `frontend/src/app/shell/live/live-state.ts`:

1. Under the `import { scanAge } from '../freshness-chip';` line add:

```ts
import { PHASE_WORDS, phaseOf } from '../../ui/attention/phase-words';

/** v277 §3.2: the phase words live in ui/ (no ui/ file imports shell/); they are reached through here. */
export { PHASE_WORDS, phaseOf };
```

2. Below `const fixed = …` add:

```ts
/** 'Correction · Stress' -> 'Correction'; 'BEAR' -> 'Bear': the regime's own word, sentence case (correction 6). */
export function trendWord(label: string): string {
  const first = label.split('·')[0].trim();
  return first.charAt(0).toUpperCase() + first.slice(1).toLowerCase();
}

/** The phase the status reads: the shell passes phaseOf(status); null reads as phaseOf(null). */
const phaseNow = (i: StatusInput): MarketPhase => i.phase ?? phaseOf(null);

/** Intraday Down is a state only during a trading session (correction 6); closed and pause are not one. */
const IN_SESSION: ReadonlySet<MarketPhase> = new Set<MarketPhase>(['premarket', 'regular', 'afterhours', 'overnight']);

function phaseEntry(phase: MarketPhase): StatusEntry {
  return { kind: 'phase', rank: 9, banner: false, ...PHASE_WORDS[phase] };
}
```

3. Make `STATUS_RULES` (replace V277-59's array whole):

```ts
/** Worst first. Ranks 1, 7 and 8 each hold two kinds; the phase applies always and comes last. */
const STATUS_RULES: readonly StatusRule[] = [
  { kind: 'killswitch-engaged', rank: 1, banner: true, applies: (i) => i.killswitch === 'engaged', words: fixed('killswitch-engaged') },
  { kind: 'killswitch-unknown', rank: 1, banner: true, applies: (i) => i.killswitch === 'unknown', words: fixed('killswitch-unknown') },
  { kind: 'bot-down', rank: 2, banner: true, applies: (i) => i.botAlive === false, words: fixed('bot-down') },
  { kind: 'disconnected', rank: 3, banner: true, applies: (i) => i.streamState === 'dead', words: fixed('disconnected') },
  { kind: 'shock', rank: 4, banner: true, applies: (i) => i.shock?.label === 'SHOCK', words: fixed('shock') },
  { kind: 'paused', rank: 5, banner: true, applies: (i) => i.pricesPaused, words: fixed('paused') },
  { kind: 'stale', rank: 6, banner: false, applies: dataStale, words: fixed('stale') },
  { kind: 'over-cap', rank: 7, banner: false, applies: (i) => heatTone(i.utilisationPct) === 'over', words: fixed('over-cap') },
  { kind: 'near-cap', rank: 7, banner: false, applies: (i) => heatTone(i.utilisationPct) === 'near', words: fixed('near-cap') },
  {
    kind: 'trend', rank: 8, banner: false, applies: (i) => i.regime !== null,
    words: (i) => { const word = trendWord(i.regime!.label); return { label: word, short: word }; },
  },
  {
    kind: 'intraday', rank: 8, banner: false,
    applies: (i) => i.intraday?.label === 'Down' && IN_SESSION.has(phaseNow(i)), words: fixed('intraday'),
  },
  { kind: 'phase', rank: 9, banner: false, applies: () => true, words: (i) => PHASE_WORDS[phaseNow(i)] },
];
```

4. Below `statusEntries` add:

```ts
export interface StatusSummary {
  top: StatusEntry;
  /** The other states ranked 1-8; the phase is never counted. */
  more: number;
  /** The top state's words, plus ' +n' when n > 0. */
  label: string;
  short: string;
  /** 'Status: ' and every full label, the phase included. */
  accessibleName: string;
  /** The top state is the killswitch (rank 1): announced assertively. */
  killswitch: boolean;
}

/** One label for the button, worst first, so one state never hides another (spec v277 §3.2).
 *  statusEntries always ends with the phase; an empty list reads as phaseOf(null). */
export function statusSummary(entries: readonly StatusEntry[]): StatusSummary {
  const all = entries.length ? entries : [phaseEntry(phaseOf(null))];
  const top = all[0];
  const more = all.slice(1).filter((e) => e.rank <= 8).length;
  const plus = more > 0 ? ` +${more}` : '';
  return {
    top, more, label: `${top.label}${plus}`, short: `${top.short}${plus}`,
    accessibleName: `Status: ${all.map((e) => e.label).join(', ')}`, killswitch: top.rank === 1,
  };
}
```

- [ ] **Step 4: Run the specs**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/phase-words.spec.ts --include src/app/shell/live/live-state.spec.ts --include src/app/ui/attention/market-chip.spec.ts --include src/app/ui/attention/attention.spec.ts`
Expected: PASS, 0 failed (the market chip and attention specs are untouched readers of the same folder).

Run: `git grep -n "from '[^']*shell/" -- frontend/src/app/ui/attention`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/attention/phase-words.ts frontend/src/app/ui/attention/phase-words.spec.ts frontend/src/app/shell/live/live-state.ts frontend/src/app/shell/live/live-state.spec.ts
git commit -m "feat(v277): status ranks 4, 5, 8, 9, phase words and the status summary (V277-59b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase 30: the status menu

### Task V277-60: Status menu body: states, trend and indices

**Model:** sonnet — a new presentational component reading four figure stores, whose group order and index rule the button and the audit rely on.

Spec §3.2 and correction 8: opening the status button shows the states that need attention, trend and its figures, then one market-wide phase line followed by S&P 500, Nasdaq 100 and VIX, each with its figure and price age (`age_s`). This task builds `sb-status-menu` with those three groups; V277-60c adds the four page rows, voice and "Open activity" (split from one ledger row at the 20 KB cap). The ranked states and the killswitch come in as inputs, so the shell computes them once for the button, the menu and the banners; the figures are read from their stores here. No `--warn` reader: states ranked 4–7 carry the risk glyph in the text colour, ranks 1–3 read `--neg`, so `warn-readers.spec.ts` needs no row. The host draws no surface: V277-60b/60d's popover or drawer does.

**Files:**
- Create: `frontend/src/app/shell/status/status-menu.ts`, `frontend/src/app/shell/status/status-menu.component.scss`, `frontend/src/app/shell/status/status-menu.spec.ts`
- Modify: `frontend/src/app/shell/tape/tape.ts` (one word: `INDEX_LABELS` is exported, so the menu and V277-64b read the tape's one label table)

**Interfaces:**
- Consumes: V277-59/59b's `StatusEntry`, `KillswitchState`, `trendWord`, `PHASE_WORDS`, `phaseOf`, `statusEntries` (`shell/live/live-state.ts`); `scanAge(at, now)` (`shell/freshness-chip.ts`); `num`, `pct` (`ui/format.ts`); `MarketIndexStore.rows` (`TapeRow`: `symbol`, `price`, `change_pct`, `age_s?`); `RegimeStore.banner` (`RegimeBanner`: `label`, `since`, `numbers`, `words`); `IntradayTrendStore.segment` (`IntradaySegment.text`); `LiveValuesStore.status`; `CLOCK`; `Icon` and the glyph markup `<sb-icon class="glyph" name="risk" title="" />` (V277-14).
- Produces (ledger contract, completed by V277-60c): `StatusMenu` (`sb-status-menu`) with `entries = input.required<readonly StatusEntry[]>()` and `killswitch = input.required<KillswitchState>()`; children in order `ul.status-states` (entries ranked 1–8, only when there are any; `li.status-state[data-kind]`, `.tone-neg` for ranks 1–3, glyph for ranks 1–7), `section.status-trend` (only with a regime banner or an intraday segment: `p.trend-lead` "Trend: <word> · n sessions", `p.trend-numbers.num`, `p.trend-words`, `p.trend-intraday`), `section.status-indices` (`p.status-phase`, then `li.status-index[data-symbol]` per symbol of `STATUS_MENU_INDICES = ['^GSPC', '^NDX', '^VIX'] as const` the store has: `.index-label`, `.index-price.num`, `.index-change.num`, `.index-age` when the row has an age). Also `indexAge(ageS: number | null | undefined, now: number): string | null`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/shell/status/status-menu.spec.ts`:

```ts
import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { MarketStatus, TapeRow } from '../../api/models';
import { IntradaySegment, IntradayTrendStore } from '../../stores/intraday-trend.store';
import { LiveValuesStore } from '../../stores/live-values.store';
import { MarketIndexStore } from '../../stores/market-index.store';
import { RegimeBanner, RegimeStore } from '../../stores/regime.store';
import { CLOCK } from '../../ui/clock';
import { num, pct } from '../../ui/format';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { KillswitchState, StatusInput, statusEntries } from '../live/live-state';
import { STATUS_MENU_INDICES, StatusMenu, indexAge } from './status-menu';

const NOW = Date.parse('2026-10-29T13:00:00Z');
const ago = (min: number) => new Date(NOW - min * 60_000).toISOString();
const calm: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: ago(2), now: NOW, sessionActive: true,
  utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
const row = (symbol: string, price: number | null, change: number | null, ageS: number | null): TapeRow => ({
  symbol, price, change_pct: change, age_s: ageS, context_kind: null, context_label: null, sort_rank: 2,
});
const BANNER: RegimeBanner = {
  kind: 'reading', tone: 'correction', label: 'Correction · Stress', since: 3, numbers: 'SPX −8.2% from high',
  words: 'Dip in an uptrend.', pullback: false, accessibleName: 'Regime Correction, stress',
};
const SEGMENT: IntradaySegment = { label: 'Down', since: '11:15 ET', tone: 'neg', text: 'Intraday: Down since 11:15 ET', arrow: '↓' };
const status = (phase: MarketStatus['phase']): MarketStatus => ({
  session: 'extended', phase, last_close_at: null, stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
});

let rows: WritableSignal<TapeRow[]>;
let banner: WritableSignal<RegimeBanner | null>;
let segment: WritableSignal<IntradaySegment | null>;
let marketStatus: WritableSignal<MarketStatus | null>;

function mount(change: Partial<StatusInput> = {}, killswitch: KillswitchState = 'off'): ComponentFixture<StatusMenu> {
  const fixture = TestBed.createComponent(StatusMenu);
  fixture.componentRef.setInput('entries', statusEntries({ ...calm, ...change }));
  fixture.componentRef.setInput('killswitch', killswitch);
  fixture.detectChanges();
  return fixture;
}
const host = (fixture: ComponentFixture<StatusMenu>) => fixture.nativeElement as HTMLElement;
const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((n) => n.textContent!.replace(/\s+/g, ' ').trim());

describe('StatusMenu (v277 §3.2, corrections 8 and 9)', () => {
  beforeEach(() => {
    rows = signal([row('^GSPC', 5812.4, 0.42, 120), row('^NDX', 20511.3, -0.31, null), row('^DJI', 42011, 0.1, 60), row('^VIX', 18.24, 3.1, 30)]);
    banner = signal(null);
    segment = signal(null);
    marketStatus = signal(status('afterhours'));
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: CLOCK, useValue: signal(NOW) },
        { provide: MarketIndexStore, useValue: { rows } },
        { provide: RegimeStore, useValue: { banner } },
        { provide: IntradayTrendStore, useValue: { segment } },
        { provide: LiveValuesStore, useValue: { status: marketStatus } },
      ],
    });
  });

  it('opens with the states, then trend, then the indices', () => {
    banner.set(BANNER);
    const el = host(mount({ botAlive: false, regime: BANNER }));
    expect([...el.children].slice(0, 3).map((child) => child.classList[0])).toEqual(['status-states', 'status-trend', 'status-indices']);
  });

  it('lists the states ranked 1-8 worst first, never the phase', () => {
    const el = host(mount({ killswitch: 'engaged', botAlive: false, regime: BANNER }, 'engaged'));
    const states = [...el.querySelectorAll<HTMLElement>('.status-states .status-state')];
    expect(states.map((s) => s.dataset['kind'])).toEqual(['killswitch-engaged', 'bot-down', 'trend']);
    expect(texts(el, '.status-state')).toEqual(['Killswitch engaged', 'Bot down', 'Correction']);
    expect(states.map((s) => s.classList.contains('tone-neg'))).toEqual([true, true, false]);
    expect(states.map((s) => s.querySelector('sb-icon.glyph[name="risk"]') !== null)).toEqual([true, true, false]);
  });

  it('draws no states list when only the phase applies, and no trend without a reading', () => {
    const el = host(mount());
    expect(el.querySelector('.status-states')).toBeNull();
    expect(el.querySelector('.status-trend')).toBeNull();
  });

  it('shows the regime word, its sessions and figures, then the intraday segment', () => {
    banner.set(BANNER);
    segment.set(SEGMENT);
    const el = host(mount());
    expect(texts(el, '.status-trend p')).toEqual(['Trend: Correction · 3 sessions', 'SPX −8.2% from high', 'Dip in an uptrend.', 'Intraday: Down since 11:15 ET']);
    expect(el.querySelector('.trend-numbers')!.classList).toContain('num');
  });

  it('shows the intraday segment alone when the regime is normal', () => {
    segment.set(SEGMENT);
    expect(texts(host(mount()), '.status-trend p')).toEqual(['Intraday: Down since 11:15 ET']);
  });

  it('heads the indices with one market-wide phase line', () => {
    expect(texts(host(mount()), '.status-indices .status-phase')).toEqual(['After hours']);
  });

  it('reads Market open before any market status arrives', () => {
    marketStatus.set(null);
    expect(texts(host(mount()), '.status-phase')).toEqual(['Market open']);
  });

  it('shows S&P 500, Nasdaq 100 and VIX with figure, change and age, never the Dow', () => {
    const el = host(mount());
    const items = [...el.querySelectorAll<HTMLElement>('li.status-index')];
    expect(items.map((li) => li.dataset['symbol'])).toEqual(['^GSPC', '^NDX', '^VIX']);
    expect(texts(el, 'li.status-index .index-label')).toEqual(['S&P 500', 'Nasdaq 100', 'VIX']);
    expect(texts(el, 'li.status-index .index-price')).toEqual([num(5812.4), num(20511.3), num(18.24)]);
    expect(texts(el, 'li.status-index .index-change')).toEqual([pct(0.42), pct(-0.31), pct(3.1)]);
    expect(items.map((li) => li.querySelector('.index-age')?.textContent?.trim() ?? null)).toEqual(['2m ago', null, 'just now']);
    expect(items[0].querySelector('.index-price')!.classList).toContain('num');
  });

  it('skips an index the feed has not priced', () => {
    rows.set([row('^VIX', 18.24, 3.1, 30)]);
    expect(texts(host(mount()), '.index-label')).toEqual(['VIX']);
  });

  it('shows the three indices in a fixed order', () => expect(STATUS_MENU_INDICES).toEqual(['^GSPC', '^NDX', '^VIX']));

  it.each<[number | null | undefined, string | null]>([[null, null], [undefined, null], [30, 'just now'], [300, '5m ago'], [7200, '2h ago']])(
    'indexAge(%s) is %s', (ageS, text) => expect(indexAge(ageS, NOW)).toBe(text));

  it('draws no surface of its own (the popover or drawer does)', () => {
    expect(ruleBody(componentCss('app/shell/status/status-menu.ts'), ':host')).not.toMatch(/background|box-shadow|border:/);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-menu.spec.ts`
Expected: FAIL — `./status-menu` does not exist.

- [ ] **Step 3: Implement**

In `frontend/src/app/shell/tape/tape.ts`, change `const INDEX_LABELS: Record<string, string> = {` to `export const INDEX_LABELS: Record<string, string> = {` (nothing else).

Create `frontend/src/app/shell/status/status-menu.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { IntradayTrendStore } from '../../stores/intraday-trend.store';
import { LiveValuesStore } from '../../stores/live-values.store';
import { MarketIndexStore } from '../../stores/market-index.store';
import { RegimeStore } from '../../stores/regime.store';
import { CLOCK } from '../../ui/clock';
import { num, pct } from '../../ui/format';
import { Icon } from '../../ui/icon';
import { scanAge } from '../freshness-chip';
import { KillswitchState, PHASE_WORDS, StatusEntry, phaseOf, trendWord } from '../live/live-state';
import { INDEX_LABELS } from '../tape/tape';

/** Correction 8: the menu's indices, in this order. The Dow stays on the Dashboard tape. */
export const STATUS_MENU_INDICES = ['^GSPC', '^NDX', '^VIX'] as const;

/** A tape row's `age_s` in the freshness chip's words ('just now', '5m ago'); null when the row has none. */
export function indexAge(ageS: number | null | undefined, now: number): string | null {
  if (ageS === null || ageS === undefined || !Number.isFinite(ageS)) return null;
  return scanAge(new Date(now - ageS * 1000).toISOString(), now);
}

interface IndexLine { symbol: string; label: string; price: string; change: string; age: string | null }
interface TrendLine { lead: string; numbers: string | null; words: string | null }

/**
 * The status menu body (spec v277 §3.2, corrections 8 and 9): the states that
 * need attention, trend, the indices under one market-wide phase line, then
 * the rows that link to the pages owning them. The owner (sb-status-button's
 * popover or drawer) draws the surface; this sets out the groups only.
 */
@Component({
  selector: 'sb-status-menu',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    @if (states().length) {
      <ul class="status-states" aria-label="Needs attention">
        @for (entry of states(); track entry.kind) {
          <li class="status-state" [attr.data-kind]="entry.kind" [class.tone-neg]="entry.rank <= 3">
            @if (entry.rank <= 7) { <sb-icon class="glyph" name="risk" title="" /> }
            <span>{{ entry.label }}</span>
          </li>
        }
      </ul>
    }
    @if (trend() || intraday()) {
      <section class="status-trend" aria-label="Trend">
        @if (trend(); as t) {
          <p class="trend-lead">{{ t.lead }}</p>
          @if (t.numbers) { <p class="trend-numbers num">{{ t.numbers }}</p> }
          @if (t.words) { <p class="trend-words">{{ t.words }}</p> }
        }
        @if (intraday(); as s) { <p class="trend-intraday">{{ s.text }}</p> }
      </section>
    }
    <section class="status-indices" aria-label="Indices">
      <p class="status-phase">{{ phaseLabel() }}</p>
      <ul>
        @for (line of indices(); track line.symbol) {
          <li class="status-index" [attr.data-symbol]="line.symbol">
            <span class="index-label">{{ line.label }}</span>
            <span class="index-price num">{{ line.price }}</span>
            <span class="index-change num">{{ line.change }}</span>
            @if (line.age) { <span class="index-age">{{ line.age }}</span> }
          </li>
        }
      </ul>
    </section>
  `,
  styleUrl: './status-menu.component.scss',
})
export class StatusMenu {
  readonly entries = input.required<readonly StatusEntry[]>();
  readonly killswitch = input.required<KillswitchState>();

  private readonly market = inject(MarketIndexStore);
  private readonly values = inject(LiveValuesStore);
  private readonly regime = inject(RegimeStore).banner;
  protected readonly clock = inject(CLOCK);
  protected readonly intraday = inject(IntradayTrendStore).segment;

  protected readonly states = computed(() => this.entries().filter((entry) => entry.rank <= 8));

  protected readonly trend = computed<TrendLine | null>(() => {
    const banner = this.regime();
    if (!banner) return null;
    const sessions = banner.since === null ? '' : ` · ${banner.since} ${banner.since === 1 ? 'session' : 'sessions'}`;
    return { lead: `Trend: ${trendWord(banner.label)}${sessions}`, numbers: banner.numbers, words: banner.words };
  });

  protected readonly phaseLabel = computed(() => PHASE_WORDS[phaseOf(this.values.status())].label);

  protected readonly indices = computed<IndexLine[]>(() => {
    const now = this.clock();
    const bySymbol = new Map(this.market.rows().map((row) => [row.symbol, row]));
    return STATUS_MENU_INDICES.flatMap((symbol) => {
      const row = bySymbol.get(symbol);
      return row ? [{
        symbol, label: INDEX_LABELS[symbol] ?? symbol, price: num(row.price), change: pct(row.change_pct), age: indexAge(row.age_s, now),
      }] : [];
    });
  });
}
```

Create `frontend/src/app/shell/status/status-menu.component.scss`:

```scss
@use 'sb' as *;

/* v277 §3.2: the status menu body. The popover (sbPopoverPanel) or the
   drawer draws the surface, border and padding; this sets out the groups. */
:host {
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
  min-width: 0;
  font-size: var(--text-table);
}

.status-states,
.status-indices ul {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
}

.status-state {
  display: flex;
  align-items: center;
  font-weight: 500;
}

/* Ranks 1-3: fills and stops are no longer tracked (good/bad status, not navigation). */
.status-state.tone-neg {
  color: var(--neg);
}

.status-trend p,
.status-phase {
  margin: 0;
}

.trend-lead {
  font-weight: 500;
}

.trend-numbers,
.trend-words,
.trend-intraday,
.status-phase {
  color: var(--text-muted);
}

.status-index {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto auto;
  align-items: baseline;
  gap: var(--space-8);
}

.index-age {
  color: var(--text-muted);
  font-size: var(--text-micro);
}
```

If release 1 renamed `--text-table`, `--text-micro` or `--text-muted`, use the token the release-1 type gate (`type-gates.spec.ts`) names for table text, the smallest text and muted text; never a raw size.

- [ ] **Step 4: Run the spec and the gates it reaches**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-menu.spec.ts --include src/app/shell/tape/tape.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/testing/component-css.spec.ts`
Expected: PASS, 0 failed. `warn-readers.spec.ts` stays green because the menu reads no `--warn`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/status/status-menu.ts frontend/src/app/shell/status/status-menu.component.scss frontend/src/app/shell/status/status-menu.spec.ts frontend/src/app/shell/tape/tape.ts
git commit -m "feat(v277): sb-status-menu states, trend and indices (V277-60)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-60c: Status menu rows: last scan, risk, orders waiting, killswitch, voice, Open activity

**Model:** sonnet — four routed rows whose owners and words are spec rules, plus the voice chip and the output the shell wires to the activity drawer.

Spec §3.2: after the indices come last scan, risk in use against the cap, orders waiting, killswitch and voice, then "Open activity"; each row links to the page that owns it (split from V277-60 at the 20 KB cap). Every word comes from `live-state.ts` (`liveTime`, `heatStripText`, `awaitingText`, `KILLSWITCH_WORDS`). Last scan belongs to System › Health, which is admin-only, so a viewer's row goes to the Dashboard. "Open activity" only emits: V277-60d closes the menu first and V277-62/63 open the activity drawer.

**Files:**
- Modify: `frontend/src/app/shell/status/status-menu.ts`, `frontend/src/app/shell/status/status-menu.component.scss`, `frontend/src/app/shell/status/status-menu.spec.ts`

**Interfaces:**
- Consumes: V277-60's `StatusMenu` (its `clock`, `killswitch` input); V277-59's `KILLSWITCH_WORDS`, `awaitingText`, and the existing `heatStripText(heat: LiveHeat | null, currency: string)`, `liveTime(iso: string | null, now: Date)` (`shell/live/live-state.ts`); `ConnectionStore.botLastSuccess`, `.currency`; `LiveStore.heat`, `.awaiting` (`LiveAwaiting.count`); `SessionStore.isAdmin`; `VoiceChip` (`sb-voice-chip`, injects `VoiceSpeaker`: `state`, `busy`, `unlock`, `mute`, `rearm`); `Button` (`button[sb-button]`, variant `secondary`; V277-18/20); `RouterLink`.
- Produces (ledger contract, completing V277-60): after `section.status-indices`, `nav.status-rows[aria-label="Status pages"]` with `a.status-row.sb-hit[data-row]` × 4 — `scan` ("Last scan 13:54 · 6m ago") → `/system` for an admin, `/dashboard` otherwise; `risk` (`heatStripText`) → `/risk`; `awaiting` (`awaitingText`) → `/trades?status=PENDING`; `killswitch` (`KILLSWITCH_WORDS`) → `/risk` — then `div.status-voice` holding `sb-voice-chip`, then `button.status-activity[sb-button]` "Open activity"; `activityRequested = output<void>()`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/shell/status/status-menu.spec.ts`:

1. Make the imports read (new lines and names added; keep the rest):

```ts
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { LiveAwaiting, LiveHeat, MarketStatus, TapeRow } from '../../api/models';
import { ConnectionStore } from '../../stores/connection.store';
import { LiveStore } from '../../stores/live.store';
import { SessionStore } from '../../stores/session.store';
import { VoiceSpeaker, VoiceState } from '../../voice/voice-speaker';
import { KillswitchState, StatusInput, heatStripText, liveTime, statusEntries } from '../live/live-state';
```

2. Under the `SEGMENT` constant add:

```ts
const HEAT: LiveHeat = {
  availability: 'ok', as_of: ago(0), reason: null, open_pct: 4.2, cap_pct: 6, utilisation_pct: 70, open_amount: 2010.4,
  cap_amount: 2893, headroom_pct: 1.8, headroom_amount: 883, balance: 48210, includes_resting: true,
};
const AWAITING: LiveAwaiting = { availability: 'ok', as_of: ago(0), reason: null, count: 3, next_expiry: null };
```

   and under `let marketStatus …` add:

```ts
let isAdmin: WritableSignal<boolean>;
let voice: WritableSignal<VoiceState>;
```

3. Replace the describe's `beforeEach` with:

```ts
  beforeEach(() => {
    rows = signal([row('^GSPC', 5812.4, 0.42, 120), row('^NDX', 20511.3, -0.31, null), row('^DJI', 42011, 0.1, 60), row('^VIX', 18.24, 3.1, 30)]);
    banner = signal(null);
    segment = signal(null);
    marketStatus = signal(status('afterhours'));
    isAdmin = signal(true);
    voice = signal('live');
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        { provide: CLOCK, useValue: signal(NOW) },
        { provide: MarketIndexStore, useValue: { rows } },
        { provide: RegimeStore, useValue: { banner } },
        { provide: IntradayTrendStore, useValue: { segment } },
        { provide: LiveValuesStore, useValue: { status: marketStatus } },
        { provide: ConnectionStore, useValue: { botLastSuccess: signal(ago(6)), currency: signal('$') } },
        { provide: LiveStore, useValue: { heat: signal(HEAT), awaiting: signal(AWAITING) } },
        { provide: SessionStore, useValue: { isAdmin } },
        { provide: VoiceSpeaker, useValue: { state: voice, busy: signal(false), unlock: vi.fn(), mute: vi.fn(), rearm: vi.fn() } },
      ],
    });
  });
```

4. Add these tests at the end of the `describe('StatusMenu (v277 §3.2, corrections 8 and 9)', …)` block:

```ts
  it('lays out states, trend, indices, the four rows, voice, then Open activity', () => {
    banner.set(BANNER);
    const el = host(mount({ botAlive: false, regime: BANNER }));
    expect([...el.children].map((child) => child.classList[0]))
      .toEqual(['status-states', 'status-trend', 'status-indices', 'status-rows', 'status-voice', 'status-activity']);
  });

  it('words the four rows and links each to the page that owns it', () => {
    const el = host(mount({}, 'engaged'));
    const links = [...el.querySelectorAll<HTMLAnchorElement>('nav.status-rows a.status-row')];
    expect(links.map((a) => a.dataset['row'])).toEqual(['scan', 'risk', 'awaiting', 'killswitch']);
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['/system', '/risk', '/trades?status=PENDING', '/risk']);
    expect(texts(el, 'a.status-row')).toEqual([
      `Last scan ${liveTime(ago(6), new Date(NOW))}`, heatStripText(HEAT, '$'), '3 orders waiting', 'Killswitch engaged',
    ]);
    expect(links.every((a) => a.classList.contains('sb-hit'))).toBe(true);
  });

  it('sends a viewer to the Dashboard for the last scan (System is admin-only)', () => {
    isAdmin.set(false);
    expect(host(mount()).querySelector('a.status-row[data-row="scan"]')!.getAttribute('href')).toBe('/dashboard');
  });

  it.each<[KillswitchState, string]>([['engaged', 'Killswitch engaged'], ['unknown', 'Killswitch unknown'], ['off', 'Killswitch off']])(
    'words the killswitch row %s', (state, text) => expect(texts(host(mount({}, state)), 'a[data-row="killswitch"]')).toEqual([text]));

  it('holds the voice chip in the menu', () => {
    expect(texts(host(mount()), '.status-voice sb-voice-chip button')).toEqual(['Voice on']);
  });

  it('asks for the activity drawer from Open activity', () => {
    const fixture = mount();
    const asked = vi.fn();
    fixture.componentInstance.activityRequested.subscribe(asked);
    const button = host(fixture).querySelector<HTMLButtonElement>('button.status-activity')!;
    expect(button.textContent!.trim()).toBe('Open activity');
    expect(button.classList).toContain('secondary');
    button.click();
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it('gives each row a control-height target', () => {
    expect(ruleBody(componentCss('app/shell/status/status-menu.ts'), '.status-row')).toContain('min-height: var(--control-h)');
  });
```

- [ ] **Step 2: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-menu.spec.ts`
Expected: FAIL — no `nav.status-rows`, `.status-voice` or `button.status-activity`; `activityRequested` is undefined. V277-60's tests still pass.

- [ ] **Step 3: Implement**

In `frontend/src/app/shell/status/status-menu.ts`:

1. Imports: `input` gains `output` (`import { ChangeDetectionStrategy, Component, computed, inject, input, output } from '@angular/core';`), and add:

```ts
import { RouterLink } from '@angular/router';

import { ConnectionStore } from '../../stores/connection.store';
import { LiveStore } from '../../stores/live.store';
import { SessionStore } from '../../stores/session.store';
import { Button } from '../../ui/button';
import { VoiceChip } from '../voice-chip';
```

   and widen the `live-state` import to
   `import { KILLSWITCH_WORDS, KillswitchState, PHASE_WORDS, StatusEntry, awaitingText, heatStripText, liveTime, phaseOf, trendWord } from '../live/live-state';`.

2. `@Component`: `imports: [RouterLink, Button, Icon, VoiceChip],` and, after the closing `</section>` of `.status-indices` in the template, add:

```html
    <nav class="status-rows" aria-label="Status pages">
      <a class="status-row sb-hit" data-row="scan" [routerLink]="scanLink()">{{ scanText() }}</a>
      <a class="status-row sb-hit" data-row="risk" routerLink="/risk">{{ riskText() }}</a>
      <a class="status-row sb-hit" data-row="awaiting" routerLink="/trades" [queryParams]="pendingParams">{{ awaitingLine() }}</a>
      <a class="status-row sb-hit" data-row="killswitch" routerLink="/risk">{{ killswitchText() }}</a>
    </nav>
    <div class="status-voice"><sb-voice-chip /></div>
    <button sb-button variant="secondary" type="button" class="status-activity" (click)="activityRequested.emit()">Open activity</button>
```

3. Class: under the `killswitch` input add `readonly activityRequested = output<void>();`, and at the end of the class add:

```ts
  private readonly connection = inject(ConnectionStore);
  private readonly live = inject(LiveStore);
  private readonly session = inject(SessionStore);
  /** The Book's own filter for plans waiting for their order (as the dock's awaiting section links). */
  protected readonly pendingParams = { status: 'PENDING' };

  /** Last scan is System › Health's; a viewer cannot open System, so theirs goes to the Dashboard. */
  protected readonly scanLink = computed(() => (this.session.isAdmin() ? '/system' : '/dashboard'));
  protected readonly scanText = computed(() => `Last scan ${liveTime(this.connection.botLastSuccess(), new Date(this.clock()))}`);
  protected readonly riskText = computed(() => heatStripText(this.live.heat(), this.connection.currency()));
  protected readonly awaitingLine = computed(() => awaitingText(this.live.awaiting()?.count ?? null));
  protected readonly killswitchText = computed(() => KILLSWITCH_WORDS[this.killswitch()]);
```

In `frontend/src/app/shell/status/status-menu.component.scss`, append:

```scss
.status-rows {
  display: flex;
  flex-direction: column;
}

.status-row {
  display: flex;
  align-items: center;
  min-height: var(--control-h);
  color: var(--text);
  text-decoration: none;
}

.status-row:hover {
  color: var(--accent);
}

.status-activity {
  align-self: flex-start;
}
```

- [ ] **Step 4: Run the spec and the gates it reaches**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-menu.spec.ts --include src/app/shell/voice-chip.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/spacing.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/status/status-menu.ts frontend/src/app/shell/status/status-menu.component.scss frontend/src/app/shell/status/status-menu.spec.ts
git commit -m "feat(v277): status menu rows, voice and Open activity (V277-60c)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
