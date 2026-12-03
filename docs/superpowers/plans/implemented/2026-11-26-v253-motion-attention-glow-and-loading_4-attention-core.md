# v253 Part 4 — Attention core: cue functions and the seen-store, the halo queue and `sbAttention` with the glow gate, live regions and the header chips

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../../specs/implemented/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Index:** [2026-11-26-v253-motion-attention-glow-and-loading_0-index.md](2026-11-26-v253-motion-attention-glow-and-loading_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions all live there and bind every task below (here above all Handoff 8, 9, 10, 11, 15, 16 and 18, and the V253-11/12/13 notes).

Tasks V253-11..V253-13 (V253-13b is in Part 4b: the file would pass 1500 lines). Run strictly in id order, after Part 3 (V253-10
merged) and V253-2 (`TradeRow.close_reason`). Every path is the
**post-v252** form: global partials `frontend/src/styles/_motion.scss`,
component styles in sibling `<base>.component.scss` (`styleUrl`), partials
read in specs as raw text through `readFileSync(join(process.cwd(), …))`,
component style text through `componentCss()`/`ruleBody()`
(`ui/testing/component-css.ts`). `MotionService.animate` (V253-4),
`reducedMotionBlock` (V253-5) and the `:root`-prefixed reduced-motion block
already exist. Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (`--include`
relative to `frontend/`). No task runs the full suite or the whole frontend
run; CI does. No host wires `sbAttention` before Part 5, so the browser
checks below drive the CSS on a real page by script.

Browser checks reuse the persistent Playwright profile that
`node frontend/scripts/browse.mjs login --base <local>` signs into;
`<local>` is a local instance built from `.env`. No script holds, prints or
passes a credential.

# Phase 7 — Attention core

### Task V253-11: Attention core — the vocabulary, event cues and the seen-store service

**Model:** sonnet — two new modules with every line given; the event map and seeding are settled (Handoff 10, 11, 16, the V253-11 note).

**Files:**
- Create: `frontend/src/app/ui/attention/attention.ts` + `attention.spec.ts`
- Create: `frontend/src/app/ui/attention/attention.service.ts` + `attention.service.spec.ts`

**Interfaces:**
- Consumes: V253-2 `TradeRow.close_reason`.
- Produces: the ledger row's symbols **except** `nearStopCue`, `staleCue`, `marketClosed`, `staleThresholdS` and `rowCue`, which V253-13 adds to the same file (the V253-11 note); plus `CHIP_TEXT`, `formatR(r)`, `SeenStorage`, `ATTENTION_STORAGE` (root factory: `localStorage`, `null` when access throws), `parseSeen(raw)`, `pruneSeen(keys, adds)`.

- [ ] **Step 1: Write the failing tests — the cue functions**

`frontend/src/app/ui/attention/attention.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { TradeRow } from '../../api/models';
import { ATTENTION_KINDS, ATTENTION_PRIORITY, PERSISTENT_KINDS, eventCue, formatR, isGapStop, realisedR, seenKey } from './attention';

const NOW = Date.parse('2026-11-27T15:00:00Z');
const ago = (s: number) => new Date(NOW - s * 1000).toISOString();
/** Long AAPL: entry 100, original and working stop 96 (R = 4), fresh price. */
const row = (o: Partial<TradeRow> = {}) => ({
  id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
  risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: ago(5), exit_price: null,
  leg_index: 0, leg_total: 1, close_reason: null, ...o,
}) as TradeRow;
const closed = (close_reason: string, exit_price: number, o: Partial<TradeRow> = {}) => row({ status: 'CLOSED', close_reason, exit_price, ...o });
const SHORT: Partial<TradeRow> = { direction: 'bearish', stop_loss: 104, risk_stop: 104 };

describe('the vocabulary (spec v253 §2.1, §2.2)', () => {
  it('names nine kinds, seven persistent, ranked stop = gap > tp1 = tp2 > filled > expired > new', () => {
    expect(ATTENTION_KINDS).toEqual(['new', 'filled', 'tp1', 'tp2', 'stop', 'gap', 'expired', 'near', 'stale']);
    expect([...PERSISTENT_KINDS]).toEqual(ATTENTION_KINDS.slice(0, 7));
    const p = ATTENTION_PRIORITY;
    expect([p.stop, p.gap, p.tp1, p.tp2, p.filled, p.expired, p.new, p.near, p.stale]).toEqual([5, 5, 4, 4, 3, 2, 1, 0, 0]);
    expect(seenKey({ kind: 'stop', id: 'p1' })).toBe('stop:p1');
  });
});

describe('eventCue (Handoff 10)', () => {
  it('maps each lifecycle state to its kind and chip', () => {
    const cases: [TradeRow, string, string][] = [
      [row({ status: 'PENDING' }), 'new', 'NEW'], [row(), 'filled', 'FILLED'], [row({ status: 'PARTIAL' }), 'tp1', 'TP1'],
      [closed('win', 110), 'tp1', 'TP1'], [closed('tp1_runner_tp2', 120), 'tp2', 'TP2'],
      [row({ status: 'CANCELLED', close_reason: 'gap_through_stop' }), 'expired', 'EXPIRED'],
    ];
    for (const [r, kind, chip] of cases) expect(eventCue(r), kind).toMatchObject({ kind, chip, id: 'p1', assertive: false });
    expect(eventCue(row({ status: 'CANCELLED', close_reason: 'invalidated' }))?.announce).toBe('AAPL plan invalidated');
  });

  it('reads every stopped reason as a stop, spoken assertively with the realised R', () => {
    for (const reason of ['loss', 'scratch', 'tp1_runner_be', 'tp1_runner_trail']) {
      expect(eventCue(closed(reason, 96)), reason)
        .toEqual({ kind: 'stop', id: 'p1', chip: 'STOP', announce: 'AAPL stop hit, −1.0R', assertive: true });
    }
  });

  it('names a gap with the realised R from the fill, long and short; 0.01 beyond is still a stop', () => {
    expect(eventCue(closed('loss', 94.4))).toMatchObject({ kind: 'gap', chip: 'GAP −1.4R', announce: 'AAPL gapped through stop, −1.4R', assertive: true });
    expect(eventCue(closed('loss', 105.6, SHORT))).toMatchObject({ kind: 'gap', chip: 'GAP −1.4R' });
    expect([isGapStop(closed('loss', 95.99)), isGapStop(closed('loss', 95.98)), isGapStop(closed('win', 80))]).toEqual([false, true, false]);
  });

  it('gives no cue to a manual or unexplained close, a legacy row, a later leg or an unknown status', () => {
    for (const r of [closed('manual', 101), row({ status: 'CLOSED', exit_price: 101 }), row({ origin: 'legacy' }),
      row({ leg_index: 1, leg_total: 2 }), row({ status: 'WHATEVER' })]) expect(eventCue(r)).toBeNull();
  });
});

describe('realisedR and formatR', () => {
  it('measures R against the original stop for both sides, null without exit, entry or risk', () => {
    expect([realisedR(row({ exit_price: 108, stop_loss: 103 })), realisedR(row({ ...SHORT, exit_price: 97 })),
      realisedR(row({ risk_stop: undefined, exit_price: 92 }))]).toEqual([2, 0.75, -2]);
    for (const o of [{}, { exit_price: 99, entry: null }, { exit_price: 99, risk_stop: null, stop_loss: null }, { exit_price: 99, risk_stop: 100 }]) {
      expect(realisedR(row(o)), JSON.stringify(o)).toBeNull();
    }
    expect([formatR(-1.44), formatR(2), formatR(-0.04)]).toEqual(['−1.4R', '+2.0R', '0.0R']);
  });
});

```

- [ ] **Step 2: Write the failing tests — the seen-store**

`frontend/src/app/ui/attention/attention.service.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';

import { AttentionCue } from './attention';
import { ATTENTION_STORAGE, AttentionService, SEEN_LIMIT, SEEN_STORE_KEY, SeenStorage, parseSeen } from './attention.service';

const cue = (kind: AttentionCue['kind'], id = 'p1'): AttentionCue => ({ kind, id, chip: kind, announce: null, assertive: false });
function memory(initial?: string[]) {
  const map = new Map<string, string>(initial ? [[SEEN_STORE_KEY, JSON.stringify(initial)]] : []);
  return { map, getItem: vi.fn((k: string) => map.get(k) ?? null), setItem: vi.fn((k: string, v: string) => void map.set(k, v)) };
}
function service(storage: SeenStorage | null): AttentionService {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: storage }] });
  return TestBed.inject(AttentionService);
}
const stored = (s: { map: Map<string, string> }) => JSON.parse(s.map.get(SEEN_STORE_KEY) ?? 'null');
const fail = () => { throw new Error('denied'); };

describe('AttentionService seen-store (spec v253 §2.2)', () => {
  it('writes on open, never on render; near and stale are never hidden', () => {
    const storage = memory([]);
    const svc = service(storage);
    expect(svc.visible(cue('stop'))).toEqual(cue('stop'));
    expect(storage.setItem).not.toHaveBeenCalled();
    svc.markSeen(cue('stop'));
    svc.markSeen(cue('near'));
    expect(stored(storage)).toEqual(['stop:p1']);
    expect([svc.visible(cue('stop')), svc.isSeen(cue('stop')), svc.visible(null)]).toEqual([null, true, null]);
    expect(svc.visible(cue('near'))).toEqual(cue('near'));
  });

  it('prunes to the last 500, a re-seen key moving to the end', () => {
    const storage = memory(Array.from({ length: SEEN_LIMIT }, (_, i) => `new:${i}`));
    const svc = service(storage);
    svc.markSeen(cue('new', '0'));
    svc.markSeen(cue('stop', 'x'));
    const keys = stored(storage) as string[];
    expect([keys.length, keys[0], ...keys.slice(-2)]).toEqual([SEEN_LIMIT, 'new:2', 'new:0', 'stop:x']);
  });

  it('survives storage that throws, none at all and a full quota: an open hides the cue until reload', () => {
    const svc = service({ getItem: fail, setItem: fail });
    svc.seedIfFirstRun([cue('stop')]);
    expect(svc.visible(cue('stop'))).not.toBeNull();
    expect(() => svc.markSeen(cue('stop'))).not.toThrow();
    expect(svc.visible(cue('stop'))).toBeNull();
    TestBed.resetTestingModule();
    expect(service(null).visible(cue('gap'))).not.toBeNull();
    TestBed.resetTestingModule();
    const full = { ...memory([]), setItem: vi.fn(fail) };
    const quota = service(full);
    expect(() => quota.markSeen(cue('gap'))).not.toThrow();
    expect(quota.isSeen(cue('gap'))).toBe(true);
  });

  it('syncs across tabs through the storage event; a clear empties it', () => {
    const svc = service(memory([]));
    window.dispatchEvent(new StorageEvent('storage', { key: SEEN_STORE_KEY, newValue: '["tp1:p9"]' }));
    window.dispatchEvent(new StorageEvent('storage', { key: 'other', newValue: '[]' }));
    expect(svc.isSeen(cue('tp1', 'p9'))).toBe(true);
    window.dispatchEvent(new StorageEvent('storage', { key: null, newValue: null }));
    expect(svc.seen().size).toBe(0);
  });

  it('reads anything but an array of strings as empty', () => {
    expect(['{oops', '{"a":1}'].map(parseSeen)).toEqual([[], []]);
    expect([parseSeen(null), parseSeen('["stop:a", 3, "new:b"]')]).toEqual([[], ['stop:a', 'new:b']]);
  });
});

describe('first-run seeding (Handoff 16)', () => {
  it('seeds every persistent cue all page load when the key was absent, and writes [] for none', () => {
    const storage = memory();
    const svc = service(storage);
    svc.seedIfFirstRun([]);
    expect(stored(storage)).toEqual([]);
    svc.seedIfFirstRun([cue('stop', 'a'), cue('near', 'a')]);
    svc.seedIfFirstRun([cue('expired', 'b')]);
    expect(stored(storage)).toEqual(['stop:a', 'expired:b']);
  });

  it('seeds nothing once the key exists', () => {
    const storage = memory([]);
    const svc = service(storage);
    svc.seedIfFirstRun([cue('stop', 'a')]);
    expect(svc.visible(cue('stop', 'a'))).not.toBeNull();
    expect(storage.setItem).not.toHaveBeenCalled();
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.spec.ts --include src/app/ui/attention/attention.service.spec.ts
```

Expected: FAIL — `./attention` and `./attention.service` do not exist.

- [ ] **Step 4: Implement — the cue functions**

`frontend/src/app/ui/attention/attention.ts`:

```ts
import { TradeRow } from '../../api/models';

/** Spec v253 §2.1: the whole vocabulary. Nothing outside it glows. */
export type AttentionKind = 'new' | 'filled' | 'tp1' | 'tp2' | 'stop' | 'gap' | 'expired' | 'near' | 'stale';
export const ATTENTION_KINDS: readonly AttentionKind[] = ['new', 'filled', 'tp1', 'tp2', 'stop', 'gap', 'expired', 'near', 'stale'];
/** Last until the row is opened (D2); near and stale last while their condition holds. */
export const PERSISTENT_KINDS: ReadonlySet<AttentionKind> = new Set<AttentionKind>(ATTENTION_KINDS.slice(0, 7));
/** Spec §2.2: the halo slot order. */
export const ATTENTION_PRIORITY: Readonly<Record<AttentionKind, number>> = {
  stop: 5, gap: 5, tp1: 4, tp2: 4, filled: 3, expired: 2, new: 1, near: 0, stale: 0,
};
/** D3: no cue is colour only. */
export const CHIP_TEXT: Readonly<Record<AttentionKind, string>> = {
  new: 'NEW', filled: 'FILLED', tp1: 'TP1', tp2: 'TP2', stop: 'STOP', gap: 'GAP', expired: 'EXPIRED', near: 'NEAR', stale: 'STALE',
};
const GAP_TOLERANCE = 0.01;
/** plan_manager `_STOPPED_REASONS`. */
const STOPPED_REASONS: ReadonlySet<string> = new Set(['loss', 'scratch', 'tp1_runner_be', 'tp1_runner_trail']);
const EPS = 1e-9;

export interface AttentionCue {
  kind: AttentionKind;
  /** The plan id (Handoff 11); '' for a kind-only cue. */
  id: string;
  chip: string;
  announce: string | null;
  assertive: boolean;
}

export function seenKey(cue: Pick<AttentionCue, 'kind' | 'id'>): string {
  return `${cue.kind}:${cue.id}`;
}

function make(kind: AttentionKind, row: TradeRow, announce: string | null, chip: string = CHIP_TEXT[kind]): AttentionCue {
  return { kind, id: row.id, chip, announce, assertive: kind === 'stop' || kind === 'gap' };
}

const isShort = (row: TradeRow) => row.direction === 'bearish';
const carriesCue = (row: TradeRow) => row.origin === 'plan' && row.leg_index === 0;

export function formatR(r: number): string {
  const text = Math.abs(r).toFixed(1);
  return text === '0.0' ? '0.0R' : `${r < 0 ? '−' : '+'}${text}R`;
}

/** Signed risk in the denominator, so one formula serves both sides. */
export function realisedR(row: TradeRow): number | null {
  const stop = row.risk_stop ?? row.stop_loss;
  if (row.entry === null || row.exit_price === null || stop === null || row.entry === stop) return null;
  return (row.exit_price - row.entry) / (row.entry - stop);
}

export function isGapStop(row: TradeRow): boolean {
  const stopped = row.status === 'CLOSED' && STOPPED_REASONS.has(row.close_reason ?? '');
  if (!stopped || row.exit_price === null || row.stop_loss === null) return false;
  const beyond = isShort(row) ? row.exit_price - row.stop_loss : row.stop_loss - row.exit_price;
  return beyond > GAP_TOLERANCE + EPS;
}

const withR = (text: string, r: number | null) => (r === null ? text : `${text}, ${formatR(r)}`);

function closedCue(row: TradeRow): AttentionCue | null {
  const reason = row.close_reason ?? '';
  if (reason === 'win') return make('tp1', row, `${row.ticker} TP1 hit, closed`);
  if (reason === 'tp1_runner_tp2') return make('tp2', row, `${row.ticker} TP2 hit`);
  if (!STOPPED_REASONS.has(reason)) return null;
  const r = realisedR(row);
  if (!isGapStop(row)) return make('stop', row, withR(`${row.ticker} stop hit`, r));
  return make('gap', row, withR(`${row.ticker} gapped through stop`, r), r === null ? 'GAP' : `GAP ${formatR(r)}`);
}

export function eventCue(row: TradeRow): AttentionCue | null {
  if (!carriesCue(row)) return null;
  switch (row.status) {
    case 'PENDING': return make('new', row, `${row.ticker} new alert`);
    case 'ACTIVE': return make('filled', row, `${row.ticker} entry filled`);
    case 'PARTIAL': return make('tp1', row, `${row.ticker} TP1 hit`);
    case 'CLOSED': return closedCue(row);
    case 'CANCELLED': return make('expired', row, `${row.ticker} plan ${row.close_reason === 'invalidated' ? 'invalidated' : 'expired'}`);
    default: return null;
  }
}

```

- [ ] **Step 5: Implement — the seen-store**

`frontend/src/app/ui/attention/attention.service.ts`:

```ts
import { DOCUMENT } from '@angular/common';
import { DestroyRef, Injectable, InjectionToken, Signal, computed, inject, signal } from '@angular/core';

import { AttentionCue, PERSISTENT_KINDS, seenKey } from './attention';

export const SEEN_STORE_KEY = 'sb.attention.seen';
export const SEEN_LIMIT = 500;
export type SeenStorage = Pick<Storage, 'getItem' | 'setItem'>;

function browserStorage(): SeenStorage | null {
  try { return globalThis.localStorage ?? null; } catch { return null; }
}
export const ATTENTION_STORAGE = new InjectionToken<SeenStorage | null>('ATTENTION_STORAGE', { providedIn: 'root', factory: browserStorage });

export function parseSeen(raw: string | null): string[] {
  if (raw === null) return [];
  try {
    const value: unknown = JSON.parse(raw);
    return Array.isArray(value) ? value.filter((key): key is string => typeof key === 'string') : [];
  } catch {
    return [];
  }
}

/** Oldest first; a re-seen key moves to the end. */
export function pruneSeen(keys: readonly string[], adds: readonly string[]): string[] {
  const fresh = new Set(adds);
  return [...keys.filter((key) => !fresh.has(key)), ...fresh].slice(-SEEN_LIMIT);
}

/**
 * Spec v253 §2.2: what this browser has opened. Per browser by design --
 * localStorage, not PreferencesStore (Handoff 15). Written on open, never on
 * render; every access guarded. First run = key absent when the service
 * starts (Handoff 16, the V253-11 note).
 */
@Injectable({ providedIn: 'root' })
export class AttentionService {
  private readonly storage = inject(ATTENTION_STORAGE);
  private readonly keys = signal<readonly string[]>([]);
  private usable: boolean;
  private readonly firstRun: boolean;
  readonly seen: Signal<ReadonlySet<string>> = computed(() => new Set(this.keys()));

  constructor() {
    const raw = this.read();
    this.usable = raw !== undefined;
    this.firstRun = raw === null;
    this.keys.set(parseSeen(raw ?? null));
    this.listen();
  }

  isSeen(cue: AttentionCue): boolean {
    return this.seen().has(seenKey(cue));
  }

  markSeen(cue: AttentionCue): void {
    if (PERSISTENT_KINDS.has(cue.kind)) this.commit([seenKey(cue)]);
  }

  seedIfFirstRun(cues: readonly AttentionCue[]): void {
    if (this.firstRun && this.usable) this.commit(cues.filter((cue) => PERSISTENT_KINDS.has(cue.kind)).map(seenKey));
  }

  visible(cue: AttentionCue | null): AttentionCue | null {
    return cue !== null && PERSISTENT_KINDS.has(cue.kind) && this.isSeen(cue) ? null : cue;
  }

  /** null when absent, undefined when storage is unusable. */
  private read(): string | null | undefined {
    if (!this.storage) return undefined;
    try { return this.storage.getItem(SEEN_STORE_KEY); } catch { return undefined; }
  }

  private commit(adds: readonly string[]): void {
    const next = pruneSeen(this.keys(), adds);
    this.keys.set(next);
    if (!this.usable) return;
    try { this.storage!.setItem(SEEN_STORE_KEY, JSON.stringify(next)); } catch { this.usable = false; }
  }

  private listen(): void {
    const view = inject(DOCUMENT).defaultView;
    if (!view) return;
    const onStorage = (event: StorageEvent) => {
      if (event.key === SEEN_STORE_KEY || event.key === null) this.keys.set(parseSeen(event.newValue));
    };
    view.addEventListener('storage', onStorage);
    inject(DestroyRef).onDestroy(() => view.removeEventListener('storage', onStorage));
  }
}
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.spec.ts --include src/app/ui/attention/attention.service.spec.ts
grep -cP "\x08" frontend/src/app/ui/attention/*.ts
```

Expected: PASS; every grep count `0`. Nothing renders yet (Part 5 wires the
hosts), so no three-width check here.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/attention/attention.ts frontend/src/app/ui/attention/attention.spec.ts
git commit -m "feat(ui): attention vocabulary and cue functions -- lifecycle events and the gap R (V253-11)"
git add frontend/src/app/ui/attention/attention.service.ts frontend/src/app/ui/attention/attention.service.spec.ts
git commit -m "feat(ui): AttentionService seen-store -- per browser, written on open, 500 cap, cross-tab, first-run seeding (V253-11)"
```

### Task V253-12: Halo queue, the `sbAttention` directive and the glow CSS

**Model:** sonnet — given code for a queue, a directive and CSS; halo reading settled (Handoff 32).

**Files:**
- Create: `frontend/src/app/ui/attention/halo-queue.ts` + `.spec.ts`
- Create: `frontend/src/app/ui/attention/attention.directive.ts` + `.spec.ts`
- Modify: `frontend/src/app/ui/attention/attention.service.ts` (halo slots, tested through the directive spec), `frontend/src/styles/_motion.scss`
- Modify (in `frontend/src/app/ui/`): `motion-css.spec.ts`, `primitives.spec.ts`, `testing/scss-rules.ts`, `scss-rules.spec.ts`

**Interfaces:**
- Consumes: V253-11's cue types, `ATTENTION_PRIORITY`, `CHIP_TEXT`, `PERSISTENT_KINDS`, `seenKey`, `AttentionService`; motion-css's `KEYFRAMES`.
- Produces: `HALO_LIMIT`, `HaloQueue` and `SbAttention` (ledger shapes), `HALO_MS = 5000`, the host classes and `span.att-chip`; `AttentionService.requestHalo(cue, start: () => void)`, `releaseHalo(key, played: boolean)`, `hasHaloed(cue)`. The off-screen registry and the rest of the §2.3 gate move to V253-13 (the V253-12 note).

- [ ] **Step 1: Write the failing tests — queue and directive**

`frontend/src/app/ui/attention/halo-queue.spec.ts`:

```ts
import { describe, expect, it, vi } from 'vitest';

import { HALO_LIMIT, HaloQueue } from './halo-queue';

describe('HaloQueue (spec v253 §2.2)', () => {
  it('runs three, queues the rest, ignores duplicates, drops a released waiter', () => {
    const q = new HaloQueue();
    const start = vi.fn();
    ['a', 'b', 'c', 'd', 'a', 'd'].forEach((key) => q.request(key, 9, start));
    expect([HALO_LIMIT, start.mock.calls.length, q.active(), q.waiting()]).toEqual([3, 3, ['a', 'b', 'c'], ['d']]);
    q.release('d');
    q.release('zzz');
    expect([q.active(), q.waiting()]).toEqual([['a', 'b', 'c'], []]);
  });

  it('fills a freed slot by priority, then first come', () => {
    const q = new HaloQueue();
    const order: string[] = [];
    for (const [key, p] of [['a', 1], ['b', 1], ['c', 1], ['new1', 1], ['exp', 2], ['stop', 5], ['new2', 1], ['gap', 5]] as const) {
      q.request(key, p, () => order.push(key));
    }
    expect(q.waiting()).toEqual(['stop', 'gap', 'exp', 'new1', 'new2']);
    q.release('a');
    q.release('b');
    expect(order.slice(3)).toEqual(['stop', 'gap']);
  });
});
```

`frontend/src/app/ui/attention/attention.directive.spec.ts`:

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ATTENTION_KINDS, AttentionCue, AttentionKind, CHIP_TEXT } from './attention';
import { HALO_MS, SbAttention } from './attention.directive';
import { ATTENTION_STORAGE, AttentionService } from './attention.service';

const cue = (kind: AttentionKind, id: string = kind): AttentionCue => ({ kind, id, chip: CHIP_TEXT[kind], announce: null, assertive: false });

@Component({
  imports: [SbAttention],
  template: `
    @for (c of cues(); track $index) { <div class="host" [sbAttention]="c">x</div> }
    <table><tbody><tr [sbAttention]="row()"><td>a</td><td>b</td></tr></tbody></table>
    <span class="kind-only" sbAttention [kind]="kind()"></span>`,
})
class Host {
  readonly cues = signal<(AttentionCue | null)[]>([]);
  readonly row = signal<AttentionCue | null>(null);
  readonly kind = signal<AttentionKind | null>(null);
}

class FakeIO {
  static last: FakeIO;
  constructor(private readonly cb: (entries: { isIntersecting: boolean }[]) => void) { FakeIO.last = this; }
  observe(): void {}
  disconnect(): void {}
  emit(isIntersecting: boolean): void { this.cb([{ isIntersecting }]); }
}

let fixture: ComponentFixture<Host>;
const render = (patch: (h: Host) => void) => { patch(fixture.componentInstance); fixture.detectChanges(); };
const el = () => fixture.nativeElement as HTMLElement;
const hosts = () => [...el().querySelectorAll<HTMLElement>('.host')];
const haloing = () => hosts().map((h) => h.classList.contains('att-halo'));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  vi.stubGlobal('IntersectionObserver', undefined);
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: null }] });
  fixture = TestBed.createComponent(Host);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('sbAttention (spec v253 §2.1-2.2)', () => {
  it('gives each kind its class, its resting look and its chip', () => {
    render((h) => h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))));
    const rest: Record<string, string> = { new: 'att-dot', near: 'att-edge', stale: 'att-stale' };
    hosts().forEach((h, i) => {
      const kind = ATTENTION_KINDS[i];
      expect(h.classList.contains('att') && h.classList.contains(`att-${kind}`), kind).toBe(true);
      expect(h.classList.contains(rest[kind] ?? 'att-ring'), kind).toBe(true);
      expect(h.querySelector(':scope > .att-chip')?.textContent, kind).toBe(CHIP_TEXT[kind]);
    });
  });

  it('rings a table row and puts the chip in its first cell (Handoff 18)', () => {
    render((h) => h.row.set(cue('stop', 'p1')));
    const tr = el().querySelector('tr')!;
    expect([tr.classList.contains('att-ring'), tr.querySelector('td:first-child > .att-chip')?.textContent]).toEqual([true, 'STOP']);
    expect(tr.querySelector(':scope > .att-chip')).toBeNull();
  });

  it('draws a kind-only cue with its chip and no halo, and clears it', () => {
    render((h) => h.kind.set('gap'));
    const span = el().querySelector('.kind-only')!;
    expect([span.className, span.textContent]).toEqual(['kind-only att att-gap att-ring', 'GAP']);
    render((h) => h.kind.set(null));
    expect([span.className, span.querySelector('.att-chip')]).toEqual(['kind-only', null]);
  });

  it('pulses a halo, rests after HALO_MS or the animation end, and never replays it', () => {
    render((h) => h.cues.set([cue('new', 'a'), cue('stop', 'b')]));
    expect(haloing()).toEqual([true, true]);
    hosts()[1].dispatchEvent(Object.assign(new Event('animationend'), { animationName: 'sb-att-halo' }));
    expect(haloing()).toEqual([true, false]);
    vi.advanceTimersByTime(HALO_MS);
    expect(haloing()).toEqual([false, false]);
    expect(hosts()[0].classList.contains('att-dot')).toBe(true);
    render((h) => h.cues.set([null, null]));
    render((h) => h.cues.set([cue('new', 'a'), cue('stop', 'b')]));
    expect(haloing()).toEqual([false, false]);
    expect(TestBed.inject(AttentionService).hasHaloed(cue('new', 'a'))).toBe(true);
  });

  it('caps at three; a removed host ends clean and frees its slot by priority', () => {
    render((h) => h.cues.set([cue('new', 'a'), cue('new', 'b'), cue('new', 'c'), cue('new', 'd'), cue('stop', 'e')]));
    expect(haloing()).toEqual([true, true, true, false, false]);
    render((h) => h.cues.set([null, cue('new', 'b'), cue('new', 'c'), cue('new', 'd'), cue('stop', 'e')]));
    expect(hosts()[0].className).toBe('host');
    expect(hosts()[0].querySelector('.att-chip')).toBeNull();
    expect(haloing()).toEqual([false, true, true, false, true]);
  });

  it('waits off screen and starts when the row scrolls in', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('stop', 'p1')]));
    FakeIO.last.emit(false);
    expect(haloing()).toEqual([false]);
    FakeIO.last.emit(true);
    expect(haloing()).toEqual([true]);
  });
});
```

- [ ] **Step 2: Write the failing tests — the halo CSS and the gate homes**

`frontend/src/app/ui/motion-css.spec.ts`:

1. In `KEYFRAMES`, append
   `// v253 §2: the attention halo, the named box-shadow exception` and
   `'sb-att-halo', 'sb-att-halo-cell',`.
2. Replace `const NEW_KEYFRAMES = …` with
   ```ts
   /** Spec v253 §1: the two named exceptions, confined to _motion.scss. */
   const GLOW_KEYFRAMES = ['sb-att-halo', 'sb-att-halo-cell'];
   const COLLAPSE_KEYFRAMES: string[] = [];
   const NEW_KEYFRAMES = KEYFRAMES.slice(KEYFRAMES.indexOf('sb-fade-in')).filter((name) => ![...GLOW_KEYFRAMES, ...COLLAPSE_KEYFRAMES].includes(name));
   ```

`frontend/src/app/ui/primitives.spec.ts`: replace the case whose title starts
`motion.css casts no shadow` (post-V252-4 it reads `src/styles/_motion.scss`) with:

```ts
  it('_motion.scss casts a shadow only in the attention halo keyframes (v195 §1.2, v253 §2)', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    const halo = /@keyframes sb-att-halo(?:-cell)?\s*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g;
    expect(shadows(motion).length).toBeGreaterThan(0);
    expect(shadows(motion.replace(halo, ''))).toEqual([]);
  });
```

`frontend/src/app/ui/scss-rules.spec.ts`: beside the
`rawTransitions('styles/_motion.scss', …)` home assertion add

```ts
    expect(rawShadows('styles/_motion.scss', '@keyframes sb-att-halo { from { box-shadow: 0 0 0 0 var(--accent); } }')).toEqual([]);
```

- [ ] **Step 3: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/halo-queue.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/primitives.spec.ts
```

Expected: FAIL — the modules do not exist; `sb-att-halo` is missing.

- [ ] **Step 4: Implement — queue and service slots**

`frontend/src/app/ui/attention/halo-queue.ts`:

```ts
export const HALO_LIMIT = 3;

interface Waiting { key: string; priority: number; start: () => void; order: number }

/** Spec v253 §2.2: three at once; a freed slot goes by priority, then age; no pre-emption. */
export class HaloQueue {
  private readonly running: string[] = [];
  private queued: Waiting[] = [];
  private order = 0;

  constructor(private readonly limit = HALO_LIMIT) {}

  request(key: string, priority: number, start: () => void): void {
    if (this.running.includes(key) || this.queued.some((w) => w.key === key)) return;
    if (this.running.length < this.limit) {
      this.running.push(key);
      start();
      return;
    }
    this.queued.push({ key, priority, start, order: this.order++ });
    this.queued.sort((a, b) => b.priority - a.priority || a.order - b.order);
  }

  release(key: string): void {
    this.queued = this.queued.filter((w) => w.key !== key);
    const at = this.running.indexOf(key);
    if (at < 0) return;
    this.running.splice(at, 1);
    const next = this.queued.shift();
    if (next) {
      this.running.push(next.key);
      next.start();
    }
  }

  active(): readonly string[] { return [...this.running]; }
  waiting(): readonly string[] { return this.queued.map((w) => w.key); }
}
```

`frontend/src/app/ui/attention/attention.service.ts`: import
`ATTENTION_PRIORITY` with the other `./attention` names and
`import { HaloQueue } from './halo-queue';`; add to the class, after
`visible()`:

```ts
  private readonly halos = new HaloQueue();
  private readonly haloed = new Set<string>();

  /** Played this page load: a re-render never replays it. */
  hasHaloed(cue: AttentionCue): boolean {
    return this.haloed.has(seenKey(cue));
  }

  requestHalo(cue: AttentionCue, start: () => void): void {
    if (!this.hasHaloed(cue)) this.halos.request(seenKey(cue), ATTENTION_PRIORITY[cue.kind], start);
  }

  releaseHalo(key: string, played: boolean): void {
    if (played) this.haloed.add(key);
    this.halos.release(key);
  }
```

- [ ] **Step 5: Implement — the directive**

`frontend/src/app/ui/attention/attention.directive.ts`:

```ts
import { DestroyRef, Directive, ElementRef, computed, effect, inject, input, untracked } from '@angular/core';

import { AttentionCue, AttentionKind, CHIP_TEXT, PERSISTENT_KINDS, seenKey } from './attention';
import { AttentionService } from './attention.service';

/** 3 x --dur-glow plus slack, for a halo whose animationend never comes. */
export const HALO_MS = 5000;
const REST: Partial<Record<AttentionKind, string>> = { new: 'att-dot', near: 'att-edge', stale: 'att-stale' };
const restOf = (kind: AttentionKind) => REST[kind] ?? 'att-ring';
const same = (a: AttentionCue | null, b: AttentionCue | null) => a?.kind === b?.kind && a?.id === b?.id && a?.chip === b?.chip;

/** Spec v253 §2.2: classes, chip and halo for every cue; no component writes glow CSS. */
@Directive({ selector: '[sbAttention]' })
export class SbAttention {
  readonly sbAttention = input<AttentionCue | null, AttentionCue | null | ''>(null, { transform: (v) => v || null });
  readonly kind = input<AttentionKind | null>(null);

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  private readonly attention = inject(AttentionService);
  private readonly cue = computed<AttentionCue | null>(() => {
    const kind = this.kind();
    return this.sbAttention() ?? (kind ? { kind, id: '', chip: CHIP_TEXT[kind], announce: null, assertive: false } : null);
  });
  private shown: AttentionCue | null = null;
  private chip: HTMLElement | null = null;
  private observer: IntersectionObserver | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private haloing = false;

  constructor() {
    effect(() => {
      const next = this.cue();
      untracked(() => this.show(next));
    });
    inject(DestroyRef).onDestroy(() => this.clear());
  }

  private show(next: AttentionCue | null): void {
    if (same(this.shown, next)) return;
    this.clear();
    if (!next) return;
    this.shown = next;
    this.host.classList.add('att', `att-${next.kind}`, restOf(next.kind));
    this.chip = this.host.ownerDocument.createElement('span');
    this.chip.className = 'att-chip';
    this.chip.textContent = next.chip;
    const cell = this.host.tagName === 'TR' ? this.host.querySelector(':scope > td, :scope > th') : null;
    (cell ?? this.host).appendChild(this.chip);
    if (PERSISTENT_KINDS.has(next.kind) && next.id && !this.attention.hasHaloed(next)) this.watch(next);
  }

  /** Viewport only; no IntersectionObserver counts as visible. */
  private watch(cue: AttentionCue): void {
    const request = () => this.attention.requestHalo(cue, () => this.startHalo());
    if (typeof IntersectionObserver === 'undefined') return request();
    this.observer = new IntersectionObserver((entries) => {
      if (entries[entries.length - 1].isIntersecting) request();
      else if (!this.haloing) this.attention.releaseHalo(seenKey(cue), false);
    });
    this.observer.observe(this.host);
  }

  private startHalo(): void {
    this.haloing = true;
    this.host.classList.add('att-halo');
    this.host.addEventListener('animationend', this.onEnd);
    this.timer = setTimeout(() => this.endHalo(), HALO_MS);
  }

  private readonly onEnd = (event: Event) => {
    if ((event as AnimationEvent).animationName?.startsWith('sb-att-halo')) this.endHalo();
  };

  private endHalo(): void {
    if (!this.haloing || !this.shown) return;
    this.haloing = false;
    this.host.classList.remove('att-halo');
    this.stopHalo();
    this.observer?.disconnect();
    this.observer = null;
    this.attention.releaseHalo(seenKey(this.shown), true);
  }

  private stopHalo(): void {
    clearTimeout(this.timer);
    this.host.removeEventListener('animationend', this.onEnd);
  }

  /** Final state on any change or removal (spec §4). */
  private clear(): void {
    const old = this.shown;
    if (old) {
      this.host.classList.remove('att', `att-${old.kind}`, restOf(old.kind), 'att-halo');
      this.attention.releaseHalo(seenKey(old), this.haloing);
    }
    this.chip?.remove();
    this.observer?.disconnect();
    this.stopHalo();
    this.chip = null;
    this.observer = null;
    this.haloing = false;
    this.shown = null;
  }
}
```

- [ ] **Step 6: Implement — the CSS and the gate homes**

`frontend/src/styles/_motion.scss`: after the last `@keyframes` add

```css
/* ===== Attention cues (spec v253 §2), drawn by [sbAttention] only =========
 * Rings 2px and inset, on a row's cells (Handoff 18); the halo is §1's box-shadow exception. */
.att-new, .att-filled { --att-color: var(--accent); }
.att-tp1, .att-tp2 { --att-color: var(--pos); }
.att-stop, .att-gap, .att-near { --att-color: var(--neg); }
.att-expired, .att-stale { --att-color: var(--warn); }
.att-ring:not(tr) { box-shadow: inset 0 0 0 2px var(--att-color); }
tr.att-ring > td { box-shadow: inset 0 2px 0 var(--att-color), inset 0 -2px 0 var(--att-color); }
tr.att-ring > td:first-child { box-shadow: inset 2px 0 0 var(--att-color), inset 0 2px 0 var(--att-color), inset 0 -2px 0 var(--att-color); }
tr.att-ring > td:last-child { box-shadow: inset -2px 0 0 var(--att-color), inset 0 2px 0 var(--att-color), inset 0 -2px 0 var(--att-color); }
tr.att-ring > td:only-child { box-shadow: inset 0 0 0 2px var(--att-color); }
.att-edge:not(tr), tr.att-edge > td:first-child { box-shadow: inset 2px 0 0 var(--att-color); }
.att-stale { opacity: .55; }
.att-stale:not(tr) { outline: 1px dashed var(--att-color); outline-offset: -1px; }
tr.att-stale > td { border-block: 1px dashed var(--att-color); }
.att-halo:not(tr) { animation: sb-att-halo var(--dur-glow) var(--ease-out) 3; }
tr.att-halo > td { animation: sb-att-halo-cell var(--dur-glow) var(--ease-out) 3; }
.att-chip {
  display: inline-flex; align-items: center; gap: var(--space-4);
  margin-inline-start: var(--space-6); padding: 0 var(--space-6);
  border: 1px solid currentColor; border-radius: var(--radius-sm);
  color: var(--att-color); font: 600 var(--text-chip)/1.5 var(--font-mono);
  font-variant-numeric: tabular-nums; white-space: nowrap; vertical-align: middle;
}
.att-dot:not(.att-halo) .att-chip::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
@keyframes sb-att-halo { from { box-shadow: 0 0 0 0 var(--att-color); } to { box-shadow: 0 0 0 10px transparent; } }
@keyframes sb-att-halo-cell { from { box-shadow: inset 0 0 0 2px var(--att-color); } to { box-shadow: inset 0 0 0 2px transparent; } }
```

and in the reduced-motion block (comment: `  attention halo           a static 2px ring`):

```css
  :root .att-halo:not(tr),
  :root tr.att-halo > td { animation: none; box-shadow: inset 0 0 0 2px var(--att-color); }
```

`frontend/src/app/ui/testing/scss-rules.ts`: `RULE_HOMES.rawShadows`
becomes `['styles/_mixins.scss', 'styles/_tokens.scss', 'styles/_motion.scss']`
with the comment `// _motion.scss: the attention halo keyframes (v253 §1).`

- [ ] **Step 7: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/halo-queue.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/radius.spec.ts
grep -cP "\x08" frontend/src/app/ui/attention/*.ts frontend/src/app/ui/motion-css.spec.ts
```

Expected: PASS; every grep count `0`.

- [ ] **Step 8: Three widths**

No page renders a cue yet; V253-14 checks them at 390, 820, 1440 and reduced motion.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/attention/halo-queue.ts frontend/src/app/ui/attention/halo-queue.spec.ts frontend/src/app/ui/attention/attention.service.ts
git commit -m "feat(ui): halo queue, three at once by priority (V253-12)"
git add frontend/src/app/ui/attention/attention.directive.ts frontend/src/app/ui/attention/attention.directive.spec.ts
git commit -m "feat(ui): sbAttention draws every cue: class, chip, viewport-only halo (V253-12)"
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts frontend/src/app/ui/primitives.spec.ts frontend/src/app/ui/testing/scss-rules.ts frontend/src/app/ui/scss-rules.spec.ts
git commit -m "feat(ui): attention rings, chip and halo in _motion.scss (V253-12)"
```

### Task V253-13: Session and stale cues, the `MARKET CLOSED` chip, the rest of the §2.3 gate

**Model:** sonnet — given code for four pure functions, one small component and gate cases; thresholds settled in Handoff 8, 9 and 31.

**Files:**
- Modify: `frontend/src/app/ui/attention/attention.ts` + `attention.spec.ts`
- Create: `frontend/src/app/ui/attention/market-chip.ts` + `market-chip.component.scss` + `market-chip.spec.ts`
- Modify: `frontend/src/app/ui/motion-css.spec.ts`

**Interfaces:**
- Consumes: V253-11's module-private `make`, `isShort`, `carriesCue`, `EPS` and `eventCue` in `attention.ts`; V253-12's `GLOW_KEYFRAMES`, `COLLAPSE_KEYFRAMES` (motion-css) and `.att*` rules; `LiveValuesStore.status`; `FakeLiveValues` (`testing/fake-live-values.ts`).
- Produces: `NEAR_STOP_R = 0.25`, `nearStopCue`, `staleCue`, `marketClosed`, `staleThresholdS`, `rowCue(row, status, nowMs, windowS, seen?)` (near stop, then an unseen event, then stale); `MarketChip` (`sb-market-chip`, `span.market-chip` reading `MARKET CLOSED` while `marketClosed(status)`).

- [ ] **Step 1: Write the failing tests — the cues**

`frontend/src/app/ui/attention/attention.spec.ts`: the import becomes

```ts
import { MarketStatus, TradeRow } from '../../api/models';
import {
  ATTENTION_KINDS, ATTENTION_PRIORITY, PERSISTENT_KINDS, eventCue, formatR, isGapStop, marketClosed,
  nearStopCue, realisedR, rowCue, seenKey, staleCue, staleThresholdS,
} from './attention';
```

below `const SHORT = …` add

```ts
const market = (session: MarketStatus['session'], stale_price_s: number | null = 180): MarketStatus =>
  ({ session, last_close_at: null, stale_price_s, heartbeat: { beat_at: null, cadence_s: 15, stalled: false } });
const OPEN = market('regular');
const near = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => nearStopCue(row(o), s, NOW, 15);
const stale = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => staleCue(row(o), s, NOW, 15);
```

and append:

```ts
describe('nearStopCue (spec §2.1: within 0.25R of the working stop, inclusive)', () => {
  it('shows at exactly 0.25R and hides just above, for both sides and a trailed stop', () => {
    expect(near({ current_price: 97 })).toMatchObject({ kind: 'near', chip: 'NEAR', announce: 'AAPL near stop' });
    expect(near({ current_price: 97.01 })).toBeNull();
    expect(near({ stop_loss: 101, current_price: 102 })).not.toBeNull();
    expect([near({ ...SHORT, current_price: 103 }) !== null, near({ ...SHORT, current_price: 102.9 })]).toEqual([true, null]);
  });

  it('never shows without a stop or a price, on a stale price, or on a pending row', () => {
    for (const o of [{ stop_loss: null }, { current_price_stale: true }, { price_as_of: ago(180) }, { status: 'PENDING' }]) {
      expect(near({ current_price: 97, ...o }), JSON.stringify(o)).toBeNull();
    }
    expect(near({ current_price: null })).toBeNull();
  });
});

describe('staleCue and the session (spec D6, Handoff 8, 9)', () => {
  it('shows STALE at exactly the server limit while the market is open', () => {
    expect(stale({ price_as_of: ago(180) })).toMatchObject({ kind: 'stale', chip: 'STALE 3m', announce: null });
    expect(stale({ price_as_of: ago(179) })).toBeNull();
  });

  it('falls back to twice the page window when the server sends no limit', () => {
    const noLimit = market('regular', null);
    expect(staleThresholdS(noLimit, 15)).toBe(30);
    expect([stale({ price_as_of: ago(30) }, noLimit)?.chip, stale({ price_as_of: ago(29) }, noLimit)]).toEqual(['STALE 30s', null]);
  });

  it('takes the server flag at any age, and writes hours', () => {
    expect(stale({ current_price_stale: true })?.chip).toBe('STALE 5s');
    expect(stale({ current_price_stale: true, price_as_of: null })?.chip).toBe('STALE');
    expect(stale({ price_as_of: ago(7300) })?.chip).toBe('STALE 2h');
  });

  it('never shows while closed, in extended hours or with no session; extended counts as closed', () => {
    for (const s of [market('closed'), market('extended'), null]) expect(stale({ price_as_of: ago(9999) }, s)).toBeNull();
    expect([market('closed'), market('extended'), OPEN, null].map(marketClosed)).toEqual([true, true, false, false]);
  });
});

describe('rowCue: one cue per row', () => {
  it('puts near stop first, then an unseen event, then stale', () => {
    const old = row({ price_as_of: ago(200) });
    expect(rowCue(row({ current_price: 97 }), OPEN, NOW, 15)?.kind).toBe('near');
    expect(rowCue(old, OPEN, NOW, 15)?.kind).toBe('filled');
    expect(rowCue(old, OPEN, NOW, 15, (cue) => cue.kind === 'filled')?.kind).toBe('stale');
    expect(rowCue(row(), OPEN, NOW, 15, () => true)).toBeNull();
  });
});
```

- [ ] **Step 2: Write the failing tests — the chip**

`frontend/src/app/ui/attention/market-chip.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketStatus } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { componentCss, ruleBody } from '../testing/component-css';
import { MarketChip } from './market-chip';

const status = (session: MarketStatus['session']): MarketStatus =>
  ({ session, last_close_at: null, stale_price_s: 180, heartbeat: { beat_at: null, cadence_s: 15, stalled: false } });

describe('sb-market-chip (spec v253 D6)', () => {
  it('says MARKET CLOSED while closed or in extended hours, nothing when open or unknown', () => {
    const live = new FakeLiveValues();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: LiveValuesStore, useValue: live }] });
    const fixture = TestBed.createComponent(MarketChip);
    const text = () => {
      fixture.detectChanges();
      return (fixture.nativeElement as HTMLElement).querySelector('.market-chip')?.textContent?.trim() ?? null;
    };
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
});
```

- [ ] **Step 3: Write the failing tests — the rest of the §2.3 gate**

`frontend/src/app/ui/motion-css.spec.ts`: add `allSources, allStyleSources`
from `./testing/all-sources`, `styleRules` from `./testing/style-rules`
(beside `reducedMotionBlock`) and `ATTENTION_KINDS` from
`./attention/attention` to the imports, then append:

```ts
/** The kinds a template sets statically on an sbAttention host. */
function templateKinds(source: string): string[] {
  return [...source.matchAll(/<[a-z][^>]*>/gs)]
    .map(([tag]) => tag)
    .filter((tag) => /(?<![\w-])sbAttention(?![\w-])/.test(tag))
    .flatMap((tag) => [...tag.matchAll(/(?<![\w.[-])kind="([\w-]+)"|\[kind\]="'([\w-]+)'"/g)].map((m) => m[1] ?? m[2]));
}

/* Spec v253 §2.3: glow and collapse stay in _motion.scss; only the vocabulary glows. */
describe('attention cues and the named exceptions (v253 §2.3)', () => {
  const frames = Object.fromEntries(keyframeList(MOTION));
  const animating = (property: string) => Object.keys(frames).filter((name) => frames[name].includes(`${property}:`));
  const attRules = rules(MOTION).filter(({ selector }) => selector.includes('.att'));

  it('animates box-shadow only in the halo keyframes and grid-template-rows only in the collapse ones', () => {
    expect(animating('box-shadow').sort()).toEqual(GLOW_KEYFRAMES);
    expect(animating('grid-template-rows').sort()).toEqual(COLLAPSE_KEYFRAMES);
  });

  it('no other stylesheet transitions box-shadow or grid-template-rows', () => {
    const offenders = allStyleSources()
      .filter(({ name }) => name !== 'styles/_motion.scss')
      .flatMap(({ name, source }) => styleRules(name, source)
        .filter(({ body }) => /transition[\w-]*\s*:[^;]*(?:box-shadow|grid-template-rows)/.test(body))
        .map(({ selector }) => `${name} ${selector}`));
    expect(offenders).toEqual([]);
  });

  it('colours the rings with the four existing tokens, never --glow-accent', () => {
    const colour = (cls: string) => bodiesFor(MOTION, cls).join(' ');
    expect(['.att-new', '.att-filled'].map(colour)).toEqual(Array(2).fill('--att-color: var(--accent);'));
    expect(['.att-tp1', '.att-tp2'].map(colour)).toEqual(Array(2).fill('--att-color: var(--pos);'));
    expect(['.att-stop', '.att-gap', '.att-near'].map(colour)).toEqual(Array(3).fill('--att-color: var(--neg);'));
    expect(['.att-expired', '.att-stale'].map(colour)).toEqual(Array(2).fill('--att-color: var(--warn);'));
    expect(attRules.some(({ body }) => body.includes('--glow-accent'))).toBe(false);
  });

  it('draws steady rings 2px and inset, and never glows on hover', () => {
    const shadows = attRules.flatMap(({ body }) => [...body.matchAll(/box-shadow:\s*([^;]+);/g)].map((m) => m[1]));
    expect(shadows.length).toBeGreaterThan(0);
    for (const value of shadows) expect(value.split(/,\s*(?=inset)/).every((layer) => /^inset .*2px/.test(layer)), value).toBe(true);
    expect(attRules.filter(({ selector }) => selector.includes(':hover'))).toEqual([]);
  });

  it('runs the halo three times over --dur-glow, a static 2px ring under reduced motion', () => {
    expect(bodiesFor(MOTION, '.att-halo:not(tr)')).toEqual(['animation: sb-att-halo var(--dur-glow) var(--ease-out) 3;']);
    expect(bodiesFor(MOTION, 'tr.att-halo > td')).toEqual(['animation: sb-att-halo-cell var(--dur-glow) var(--ease-out) 3;']);
    const block = reducedMotionBlock(MOTION);
    for (const selector of [':root .att-halo:not(tr)', ':root tr.att-halo > td']) {
      expect(bodiesFor(block, selector), selector).toEqual(['animation: none; box-shadow: inset 0 0 0 2px var(--att-color);']);
    }
  });

  it('reads static kinds from a template, and every sbAttention kind is in the vocabulary', () => {
    expect(templateKinds(`<tr sbAttention kind="stop"><li [sbAttention]="c" [kind]="'gap'"><p kind="x"><i sbAttention [kind]="k">`))
      .toEqual(['stop', 'gap']);
    const unknown = allSources().flatMap(({ name, source }) =>
      templateKinds(source).filter((kind) => !(ATTENTION_KINDS as readonly string[]).includes(kind)).map((kind) => `${name}: ${kind}`));
    expect(unknown).toEqual([]);
  });
});
```

- [ ] **Step 4: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.spec.ts --include src/app/ui/attention/market-chip.spec.ts --include src/app/ui/motion-css.spec.ts
```

Expected: FAIL — `nearStopCue`, `staleCue`, `rowCue`, `marketClosed`,
`staleThresholdS` and `./market-chip` do not exist. The new motion-css cases
pin V253-12's CSS and pass already; that is expected.

- [ ] **Step 5: Implement — the cues**

`frontend/src/app/ui/attention/attention.ts`: the model import becomes
`import { MarketStatus, TradeRow } from '../../api/models';`; below
`const GAP_TOLERANCE = 0.01;` add

```ts
export const NEAR_STOP_R = 0.25;
const OPEN_STATUSES: ReadonlySet<string> = new Set(['ACTIVE', 'PARTIAL']);
```

and append after `eventCue`:

```ts
export function marketClosed(status: MarketStatus | null): boolean {
  return status !== null && status.session !== 'regular';
}

export function staleThresholdS(status: MarketStatus | null, windowS: number): number {
  return status?.stale_price_s ?? 2 * windowS;
}

function priceAgeS(row: TradeRow, nowMs: number): number | null {
  if (row.price_as_of) return Math.max(0, (nowMs - Date.parse(row.price_as_of)) / 1000);
  return row.price_age_s ?? null;
}

function stalePrice(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): boolean {
  const age = priceAgeS(row, nowMs);
  return row.current_price_stale || (age !== null && age >= staleThresholdS(status, windowS));
}

const openPriced = (row: TradeRow) => carriesCue(row) && OPEN_STATUSES.has(row.status) && row.current_price !== null;

export function nearStopCue(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): AttentionCue | null {
  if (!openPriced(row) || row.entry === null || row.stop_loss === null) return null;
  if (stalePrice(row, status, nowMs, windowS)) return null;
  const risk = Math.abs(row.entry - (row.risk_stop ?? row.stop_loss));
  if (risk === 0) return null;
  const price = row.current_price as number;
  const distance = (isShort(row) ? row.stop_loss - price : price - row.stop_loss) / risk;
  return distance <= NEAR_STOP_R + EPS ? make('near', row, `${row.ticker} near stop`) : null;
}

function staleChip(age: number | null): string {
  if (age === null) return 'STALE';
  if (age < 60) return `STALE ${Math.floor(age)}s`;
  return age < 3600 ? `STALE ${Math.floor(age / 60)}m` : `STALE ${Math.floor(age / 3600)}h`;
}

export function staleCue(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): AttentionCue | null {
  if (status?.session !== 'regular' || !openPriced(row) || !stalePrice(row, status, nowMs, windowS)) return null;
  return make('stale', row, null, staleChip(priceAgeS(row, nowMs)));
}

export function rowCue(
  row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number,
  seen: (cue: AttentionCue) => boolean = () => false,
): AttentionCue | null {
  const near = nearStopCue(row, status, nowMs, windowS);
  if (near) return near;
  const event = eventCue(row);
  return event && !seen(event) ? event : staleCue(row, status, nowMs, windowS);
}
```

- [ ] **Step 6: Implement — the chip**

`frontend/src/app/ui/attention/market-chip.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { LiveValuesStore } from '../../stores/live-values.store';
import { marketClosed } from './attention';

/** Spec v253 D6: one MARKET CLOSED in a panel header instead of dimming every row; the session is the server's. */
@Component({
  selector: 'sb-market-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (closed()) {<span class="market-chip" title="US market closed: prices are the last trade, rows are not dimmed">MARKET CLOSED</span>}`,
  styleUrl: './market-chip.component.scss',
})
export class MarketChip {
  private readonly live = inject(LiveValuesStore);
  protected readonly closed = computed(() => marketClosed(this.live.status()));
}
```

`frontend/src/app/ui/attention/market-chip.component.scss`:

```scss
.market-chip {
  display: inline-flex;
  align-items: center;
  padding: 0 var(--space-6);
  border: 1px solid currentColor;
  border-radius: var(--radius-sm);
  color: var(--text-muted);
  font: 600 var(--text-chip)/1.5 var(--font-sans);
  white-space: nowrap;
}
```

- [ ] **Step 7: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.spec.ts --include src/app/ui/attention/market-chip.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/scss-rules.spec.ts
grep -cP "\x08" frontend/src/app/ui/attention/*.ts frontend/src/app/ui/motion-css.spec.ts
```

Expected: PASS; every grep count `0`.

- [ ] **Step 8: Three widths**

V253-14 places the chip in a panel's `[panel-actions]` slot and checks it at
390, 820 and 1440 (it wraps with the slot on phone); nothing renders it yet.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/attention/attention.ts frontend/src/app/ui/attention/attention.spec.ts
git commit -m "feat(ui): near-stop, session-aware stale and rowCue (V253-13)"
git add frontend/src/app/ui/attention/market-chip.ts frontend/src/app/ui/attention/market-chip.component.scss frontend/src/app/ui/attention/market-chip.spec.ts
git commit -m "feat(ui): sb-market-chip says MARKET CLOSED once (V253-13)"
git add frontend/src/app/ui/motion-css.spec.ts
git commit -m "test(ui): the rest of the v253 2.3 gate -- glow and collapse only in _motion.scss, vocabulary-only kinds (V253-13)"
```

