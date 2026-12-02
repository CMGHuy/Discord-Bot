# v259 Plan A — Part 6: frontend (store, banner segment, phone pill, flips card, held-back list)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (Section 3 — What the partner sees)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) — Global Constraints, Contracts (the `/market/intraday` payload and the frontend types), Parallelisation and the task ledger live there.

This is the last part of Plan A. It renders what `GET /api/v1/market/intraday` (V259-17) serves: an intraday segment in `sb-regime-banner` ("Intraday: Down since 11:15 ET"), a compact phone pill beside `sb-shock-pill`, a "Today's flips" timeline card and a "Held back today" list on the dashboard. Nothing here changes what the scan decides.

Facts every task relies on (from V259-17, part 5):

- Off (or unknown mode): `{"mode": "off", "session": null, "state": null, "flips": [], "holds": []}`. The store's `segment` is null and the dashboard cards are not rendered.
- `state` is derived on the server: `OFF_HOURS` (since null) outside the session or on a non-session day, else today's last flip's `to_state` with `since` = its `flipped_at` (UTC ISO), else `NEUTRAL` with `since` null.
- An unreadable store answers `{"mode": <live mode>, "session": null, "state": null, ...}`: mode not off with state null shows **No data**.
- Holds are grouped per (ticker, direction, strategy, horizon) in first-hold order; a group's `mode` is its last hold row's mode; `sector` may be null (SHORT lane); `released_at`/`released_entry` are null unless a `released` row exists. A `released` row means the setup **came free** on a later pass, not that an alert was sent, so the site says "re-qualified", never "issued". Rows may come from `!check` manual checks.
- Times on the wire are UTC ISO. The site shows New York wall-clock time ("11:15 ET") through one helper, `etClock` (V259-19).

Frontend checks: `npm test -- --include <spec>` from `frontend/` (vitest via `ng test`). Visual checks use Playwright only (never claude-in-chrome), signed in through `node scripts/browse.mjs login --base http://localhost:1234`, which loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` inside the script and never prints them; at most 4 image reads per task (`docs/claude/ui-design.md` § UI tasks). No task runs the full suite; CI does.

Files this part adds or edits beyond the ledger rows (all used only inside part 6, in task order): `frontend/src/app/stores/intraday-trend.fixture.ts` (created by V259-19, test data and a store double), `frontend/src/app/shell/shell.spec.ts` (V259-20), `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` (V259-21, V259-22), `frontend/src/app/workspaces/dashboard/panels/panel-help.ts` and `panel-help.spec.ts` (V259-21, V259-22).

# Phase 6: frontend

### Task V259-19: Frontend API models, client and `IntradayTrendStore`

**Model:** sonnet — typed client method and a signal store on the existing `RegimeStore` pattern; the care is the segment wording and New York time

**Files:**
- Modify: `frontend/src/app/api/models.ts` (append after `RegimeResponse`, ~:2640)
- Modify: `frontend/src/app/api/api-client.ts` (models import list ~:60; method after `marketRegime()` ~:658)
- Modify: `frontend/src/app/api/api-client.spec.ts` (test after the `marketRegime` test ~:100)
- Create: `frontend/src/app/stores/intraday-trend.store.ts`
- Create: `frontend/src/app/stores/intraday-trend.fixture.ts` (test data and a store double for V259-20..V259-22's specs)
- Create: `frontend/src/app/stores/intraday-trend.store.spec.ts`

**Interfaces:**
- Consumes: `GET /api/v1/market/intraday` (V259-17b) with the body in the index Contracts; `EventStream.changes('scan', { minIntervalMs: MARKET_DATA_MIN_INTERVAL_MS })` (`frontend/src/app/api/event-stream.ts`, exists, used by `stores/regime.store.ts:98`).
- Produces (index Contracts, final): the `Intraday*` model types; `ApiClient.marketIntraday(): Observable<IntradayResponse>`; `IntradaySegment`; `IntradayTrendStore` with `response`, `status`, `segment`, `flips`, `holds`, `shadow`, `refresh()`. Additive members used by V259-20..V259-22: `enabled: Signal<boolean>` (last answer's mode is `shadow` or `on`), `intradaySegment(res)` and `etClock(iso)` exported from the store file; `utc()`, `intradayResponse()`, `intradayFlip()`, `intradayHold()` and `intradayStoreStub()` from `intraday-trend.fixture.ts`.

- [ ] **Step 1: Add the model types** — append to `frontend/src/app/api/models.ts` right after the `RegimeResponse` interface:

```ts
/** v259: SPY's 15-minute intraday trend (`GET /api/v1/market/intraday`). */
export type IntradayStateName = 'UP' | 'DOWN' | 'NEUTRAL' | 'OFF_HOURS';

export interface IntradaySession {
  date: string;
  /** UTC ISO. */
  open: string;
  /** UTC ISO; 13:00 New York on an early close. */
  close: string;
  early_close: boolean;
}

export interface IntradayState {
  state: IntradayStateName;
  /** UTC ISO of the confirming bar's close; null for NEUTRAL and OFF_HOURS. */
  since: string | null;
}

export interface IntradayFlip {
  flipped_at: string;
  from_state: string;
  to_state: string;
  spy_close: number;
  vwap: number | null;
  ema_fast: number;
  ema_slow: number;
}

/** One held setup today: all hold rows of one (ticker, direction, strategy,
 *  horizon), first-hold order. `released_*` mean the setup came free on a
 *  later pass, not that an alert was sent. */
export interface IntradayHold {
  ticker: string;
  direction: 'bullish' | 'bearish';
  strategy: string;
  horizon: string;
  sector: string | null;
  mode: 'shadow' | 'on';
  reason: string;
  first_held_at: string;
  last_held_at: string;
  first_entry: number;
  first_stop: number;
  released_at: string | null;
  released_entry: number | null;
}

export interface IntradayResponse {
  mode: 'off' | 'shadow' | 'on';
  /** Null on a non-session day, when off, and when the store is unreadable. */
  session: IntradaySession | null;
  /** Null when off, and when the store is unreadable (mode not off: "No data"). */
  state: IntradayState | null;
  flips: IntradayFlip[];
  holds: IntradayHold[];
}
```

- [ ] **Step 2: Write the failing client test** — in `frontend/src/app/api/api-client.spec.ts`, after the `marketRegime GETs /market/regime ...` test:

```ts
  it('marketIntraday GETs /market/intraday with no params and returns the body untouched', () => {
    let got: unknown;
    api.marketIntraday().subscribe((r) => (got = r));
    const req = http.expectOne((r) => r.url.endsWith('/market/intraday'));
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys()).toEqual([]);
    const body = { mode: 'off', session: null, state: null, flips: [], holds: [] };
    req.flush(body);
    expect(got).toEqual(body);
  });
```

- [ ] **Step 3: Write the fixture file** `frontend/src/app/stores/intraday-trend.fixture.ts` (December, so New York is UTC−5: 16:15Z is 11:15 ET):

```ts
import { computed, signal } from '@angular/core';

import { IntradayFlip, IntradayHold, IntradayResponse } from '../api/models';
import { intradaySegment } from './intraday-trend.store';

/** `utc(16, 15)` -> '2026-12-01T16:15:00+00:00' (11:15 New York in December). */
export function utc(hour: number, minute: number): string {
  const two = (n: number) => String(n).padStart(2, '0');
  return `2026-12-01T${two(hour)}:${two(minute)}:00+00:00`;
}

export function intradayFlip(over: Partial<IntradayFlip> = {}): IntradayFlip {
  return { flipped_at: utc(16, 15), from_state: 'UP', to_state: 'DOWN', spy_close: 651.2,
           vwap: 652.05, ema_fast: 651.5, ema_slow: 651.9, ...over };
}

export function intradayHold(over: Partial<IntradayHold> = {}): IntradayHold {
  return { ticker: 'NVDA', direction: 'bullish', strategy: 'confluence', horizon: 'swing',
           sector: 'Technology', mode: 'on', reason: 'intraday_trend_down',
           first_held_at: utc(16, 20), last_held_at: utc(19, 35), first_entry: 142.1, first_stop: 139.5,
           released_at: null, released_entry: null, ...over };
}

export function intradayResponse(over: Partial<IntradayResponse> = {}): IntradayResponse {
  return {
    mode: 'shadow',
    session: { date: '2026-12-01', open: utc(14, 30), close: utc(21, 0), early_close: false },
    state: { state: 'DOWN', since: utc(16, 15) },
    flips: [intradayFlip({ flipped_at: utc(15, 30), from_state: 'NEUTRAL', to_state: 'UP' }), intradayFlip()],
    holds: [intradayHold()],
    ...over,
  };
}

/** A stand-in for IntradayTrendStore: `response` and `status` are writable. */
export function intradayStoreStub(res: IntradayResponse | null = intradayResponse()) {
  const response = signal<IntradayResponse | null>(res);
  const status = signal<'loading' | 'ready' | 'error'>('ready');
  return {
    response, status,
    segment: computed(() => (status() === 'ready' ? intradaySegment(response()) : null)),
    flips: computed(() => response()?.flips ?? []),
    holds: computed(() => response()?.holds ?? []),
    shadow: computed(() => response()?.mode === 'shadow'),
    enabled: computed(() => response()?.mode === 'shadow' || response()?.mode === 'on'),
    refresh: () => undefined,
  };
}
```

- [ ] **Step 4: Write the failing store spec** `frontend/src/app/stores/intraday-trend.store.spec.ts`:

```ts
import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiClient } from '../api/api-client';
import { EventStream } from '../api/event-stream';
import { IntradayResponse } from '../api/models';
import { intradayResponse, utc } from './intraday-trend.fixture';
import { IntradayTrendStore, etClock, intradaySegment } from './intraday-trend.store';

describe('etClock', () => {
  it.each([
    [utc(16, 15), '11:15'],                     // December: UTC-5
    ['2026-07-01T15:15:00+00:00', '11:15'],     // July: UTC-4
    [utc(14, 30), '09:30'],
  ])('reads %s as %s New York time', (iso, clock) => {
    expect(etClock(iso)).toBe(clock);
  });

  it.each([null, undefined, '', 'not a time'])('is null for %o', (iso) => {
    expect(etClock(iso)).toBeNull();
  });
});

describe('intradaySegment', () => {
  it('reads Down with its New York time', () => {
    expect(intradaySegment(intradayResponse())).toEqual({
      label: 'Down', since: '11:15 ET', tone: 'neg', arrow: '↓', text: 'Intraday: Down since 11:15 ET',
    });
  });

  it('reads Up in the positive tone', () => {
    const s = intradaySegment(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } }))!;
    expect([s.label, s.since, s.tone, s.arrow, s.text]).toEqual(['Up', '14:30 ET', 'pos', '↑', 'Intraday: Up since 14:30 ET']);
  });

  it.each([
    ['NEUTRAL', 'Neutral', '→', 'Intraday: Neutral'],
    ['OFF_HOURS', 'Off hours', '·', 'Intraday: Off hours'],
  ] as const)('greys %s with no time', (state, label, arrow, text) => {
    const s = intradaySegment(intradayResponse({ state: { state, since: null } }))!;
    expect(s).toEqual({ label, since: null, tone: 'muted', arrow, text });
  });

  it('says No data when the mode is not off but the store was unreadable (state null)', () => {
    expect(intradaySegment(intradayResponse({ session: null, state: null, flips: [], holds: [] }))).toEqual({
      label: 'No data', since: null, tone: 'muted', arrow: '·', text: 'Intraday: No data',
    });
  });

  it('says No data for a state name this build does not know', () => {
    const odd = intradayResponse({ state: { state: 'UNKNOWN' as never, since: utc(16, 15) } });
    expect(intradaySegment(odd)?.label).toBe('No data');
    expect(intradaySegment(odd)?.since).toBeNull();
  });

  it.each([
    ['no answer', null],
    ['mode off', { mode: 'off', session: null, state: null, flips: [], holds: [] } as IntradayResponse],
  ])('is null on %s', (_name, res) => {
    expect(intradaySegment(res)).toBeNull();
  });
});

describe('IntradayTrendStore', () => {
  let calls: Subject<IntradayResponse>[];
  let scan: WritableSignal<number>;

  beforeEach(() => {
    calls = [];
    scan = signal(0);
    const marketIntraday = vi.fn(() => {
      const s = new Subject<IntradayResponse>();
      calls.push(s);
      return s;
    });
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: ApiClient, useValue: { marketIntraday } },
        { provide: EventStream, useValue: { changes: () => scan } },
      ],
    });
  });
  afterEach(() => vi.restoreAllMocks());

  function start(): IntradayTrendStore {
    const store = TestBed.inject(IntradayTrendStore);
    TestBed.tick();
    return store;
  }

  it('is loading with no segment until the first answer, then exposes it', () => {
    const store = start();
    expect([store.status(), store.segment(), store.enabled()]).toEqual(['loading', null, false]);
    calls[0].next(intradayResponse());
    expect(store.status()).toBe('ready');
    expect(store.segment()?.text).toBe('Intraday: Down since 11:15 ET');
    expect(store.flips().map((f) => f.to_state)).toEqual(['UP', 'DOWN']);
    expect(store.holds().map((h) => h.ticker)).toEqual(['NVDA']);
    expect([store.shadow(), store.enabled()]).toEqual([true, true]);
  });

  it('is enabled but not shadow in mode on, and neither when off', () => {
    const store = start();
    calls[0].next(intradayResponse({ mode: 'on' }));
    expect([store.shadow(), store.enabled()]).toEqual([false, true]);
    store.refresh();
    calls[1].next({ mode: 'off', session: null, state: null, flips: [], holds: [] });
    expect([store.shadow(), store.enabled(), store.segment()]).toEqual([false, false, null]);
    expect([store.flips(), store.holds()]).toEqual([[], []]);
  });

  it('clears everything and logs once on a fetch error, never keeping a stale reading', () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const store = start();
    calls[0].next(intradayResponse());
    store.refresh();
    calls[1].error(new Error('502'));
    expect([store.status(), store.segment(), store.response(), store.enabled()]).toEqual(['error', null, null, false]);
    expect(store.flips()).toEqual([]);
    expect(log).toHaveBeenCalledTimes(1);
  });

  it('keeps the shown reading while a refetch is in flight and ignores a superseded answer', () => {
    const store = start();
    calls[0].next(intradayResponse());
    store.refresh();
    store.refresh();
    calls[1].next(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } }));
    expect(store.segment()?.label).toBe('Down');
    calls[2].next(intradayResponse({ state: { state: 'NEUTRAL', since: null } }));
    expect(store.segment()?.label).toBe('Neutral');
  });

  it('refetches when a scan event lands (the pass writes flips and holds)', () => {
    start();
    scan.set(1);
    TestBed.tick();
    expect(calls.length).toBe(2);
  });
});
```

- [ ] **Step 5: Run both specs to verify they fail**

Run (from `frontend/`): `npm test -- --include src/app/stores/intraday-trend.store.spec.ts --include src/app/api/api-client.spec.ts`
Expected: FAIL — `./intraday-trend.store` cannot be resolved and `api.marketIntraday is not a function`.

- [ ] **Step 6: Add the client method** — in `frontend/src/app/api/api-client.ts` add `IntradayResponse,` to the `'./models'` import list, and right after `marketRegime()`:

```ts
  /** v259: SPY's intraday trend, today's flips and today's held setups. */
  marketIntraday(): Observable<IntradayResponse> {
    return this.http.get<IntradayResponse>(`${this.base}/market/intraday`);
  }
```

- [ ] **Step 7: Write the store** `frontend/src/app/stores/intraday-trend.store.ts`:

```ts
import { Injectable, Signal, computed, effect, inject, signal, untracked } from '@angular/core';

import { ApiClient } from '../api/api-client';
import { EventStream, MARKET_DATA_MIN_INTERVAL_MS } from '../api/event-stream';
import { IntradayFlip, IntradayHold, IntradayResponse, IntradayStateName } from '../api/models';

/** What the banner (V259-20) and the phone pill render; `null` means hidden. */
export interface IntradaySegment {
  label: 'Up' | 'Down' | 'Neutral' | 'Off hours' | 'No data';
  /** "11:15 ET"; null when the state carries no time. */
  since: string | null;
  tone: 'pos' | 'neg' | 'muted';
  /** "Intraday: Down since 11:15 ET" */
  text: string;
  arrow: '↑' | '↓' | '→' | '·';
}

type SegmentLook = Pick<IntradaySegment, 'label' | 'tone' | 'arrow'>;

/** Grey for Neutral, Off hours and No data (spec § 3). */
const LOOK: Record<IntradayStateName, SegmentLook> = {
  UP: { label: 'Up', tone: 'pos', arrow: '↑' },
  DOWN: { label: 'Down', tone: 'neg', arrow: '↓' },
  NEUTRAL: { label: 'Neutral', tone: 'muted', arrow: '→' },
  OFF_HOURS: { label: 'Off hours', tone: 'muted', arrow: '·' },
};
const NO_DATA: SegmentLook = { label: 'No data', tone: 'muted', arrow: '·' };

const ET_CLOCK = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

/** `'2026-12-01T16:15:00+00:00'` -> `'11:15'`, New York wall clock (DST included);
 *  null when absent or unparseable. The one place the site turns a UTC instant into ET. */
export function etClock(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? null : ET_CLOCK.format(at);
}

/** The segment for one `/market/intraday` answer; null when off or absent.
 *  Mode not off with no state (store unreadable) reads "No data". */
export function intradaySegment(res: IntradayResponse | null): IntradaySegment | null {
  if (!res || res.mode === 'off') return null;
  const look = (res.state && LOOK[res.state.state]) || NO_DATA;
  const clock = res.state && look !== NO_DATA ? etClock(res.state.since) : null;
  const since = clock ? `${clock} ET` : null;
  const text = since ? `Intraday: ${look.label} since ${since}` : `Intraday: ${look.label}`;
  return { ...look, since, text };
}

/** v259: SPY's intraday trend, today's flips and holds, refetched after each
 *  scan pass. The segment is hidden while loading, on error and when off. */
@Injectable({ providedIn: 'root' })
export class IntradayTrendStore {
  private readonly api = inject(ApiClient);
  private readonly _response = signal<IntradayResponse | null>(null);
  private readonly _status = signal<'loading' | 'ready' | 'error'>('loading');
  private latest = 0;

  readonly response = this._response.asReadonly();
  readonly status = this._status.asReadonly();
  readonly segment = computed(() => (this._status() === 'ready' ? intradaySegment(this._response()) : null));
  readonly flips: Signal<IntradayFlip[]> = computed(() => this._response()?.flips ?? []);
  readonly holds: Signal<IntradayHold[]> = computed(() => this._response()?.holds ?? []);
  readonly shadow = computed(() => this._response()?.mode === 'shadow');
  /** The gate is shadow or on per the last answer: the dashboard cards show only then. */
  readonly enabled = computed(() => {
    const mode = this._response()?.mode;
    return mode === 'shadow' || mode === 'on';
  });

  constructor() {
    // A scan pass writes flips and holds; `scan` fires ~1/s while a scan runs.
    const scan = inject(EventStream).changes('scan', { minIntervalMs: MARKET_DATA_MIN_INTERVAL_MS });
    effect(() => {
      scan();
      untracked(() => this.refresh());
    });
  }

  refresh(): void {
    const request = ++this.latest;
    this.api.marketIntraday().subscribe({
      next: (res) => {
        if (request !== this.latest) return;
        this._response.set(res ?? null);
        this._status.set('ready');
      },
      error: (err: unknown) => {
        if (request !== this.latest) return;
        console.error('intraday: /market/intraday failed; the segment and cards stay hidden', err);
        this._response.set(null);
        this._status.set('error');
      },
    });
  }
}
```

- [ ] **Step 8: Run both specs to verify they pass**

Run (from `frontend/`): `npm test -- --include src/app/stores/intraday-trend.store.spec.ts --include src/app/api/api-client.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/api/api-client.spec.ts \
  frontend/src/app/stores/intraday-trend.store.ts frontend/src/app/stores/intraday-trend.fixture.ts \
  frontend/src/app/stores/intraday-trend.store.spec.ts
git commit -m "feat(v259): intraday API models, client method and IntradayTrendStore"
```

### Task V259-20: Regime banner intraday segment

**Model:** sonnet — one presentational addition to the existing banner, checked at three widths

V259-20 passed the 20 KB cap and is split: this task adds the intraday segment to `sb-regime-banner` (tablet and desktop); **V259-20b** (next) adds the phone pill and mounts it in the shell.

**Files:**
- Modify: `frontend/src/app/shell/regime-banner.ts` (43 lines)
- Modify: `frontend/src/app/shell/regime-banner.component.scss`
- Modify: `frontend/src/app/shell/regime-banner.spec.ts`

**Interfaces:**
- Consumes (V259-19): `IntradayTrendStore.segment: Signal<IntradaySegment | null>`; `IntradaySegment` (`label`, `since` "11:15 ET" or null, `tone` `'pos'|'neg'|'muted'`, `text`, `arrow`); test helpers `intradaySegment` (store file) and `intradayResponse`, `utc` (`stores/intraday-trend.fixture.ts`).
- Produces: `.intraday-seg` inside `sb-regime-banner` (no new symbol).

Design (spec § 3): tablet and desktop read "Intraday: Down since 11:15 ET" as a segment of `sb-regime-banner`, after the daily strip when it shows and alone on a NORMAL day (the daily part hides, the segment does not). Up is `--pos`, Down `--neg`, Neutral / Off hours / No data grey. Below 640px the segment is hidden; V259-20b's phone pill carries it. The banner's source keeps no arrow glyph (its existing spec forbids them).

- [ ] **Step 1: Write the failing banner tests** — in `frontend/src/app/shell/regime-banner.spec.ts`:

Add imports:

```ts
import { IntradaySegment, IntradayTrendStore, intradaySegment } from '../stores/intraday-trend.store';
import { intradayResponse, utc } from '../stores/intraday-trend.fixture';
```

Add beside `READING`:

```ts
const DOWN = intradaySegment(intradayResponse())!;
const UP = intradaySegment(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } }))!;
const NEUTRAL = intradaySegment(intradayResponse({ state: { state: 'NEUTRAL', since: null } }))!;
```

Replace the `let banner ...` / `beforeEach` / `render` block with:

```ts
  let banner: WritableSignal<RegimeBanner | null>;
  let segment: WritableSignal<IntradaySegment | null>;

  beforeEach(() => {
    banner = signal<RegimeBanner | null>(null);
    segment = signal<IntradaySegment | null>(null);
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(),
                  { provide: RegimeStore, useValue: { banner, status: signal('ready'), refresh: () => undefined } },
                  { provide: IntradayTrendStore, useValue: { segment } }],
    });
  });

  function render(value: RegimeBanner | null, seg: IntradaySegment | null = null): HTMLElement {
    banner.set(value);
    segment.set(seg);
    const fixture = TestBed.createComponent(RegimeBannerComponent);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
```

Append inside the describe:

```ts
  it('shows the intraday segment alone on a NORMAL day, when the daily part is hidden', () => {
    const el = render(null, DOWN);
    const seg = el.querySelector('.intraday-seg')!;
    expect(seg.textContent?.trim()).toBe('Intraday: Down since 11:15 ET');
    expect(seg.getAttribute('role')).toBe('status');
    expect(seg.getAttribute('data-tone')).toBe('neg');
    expect(el.querySelector('.regime-strip')).toBeNull();
  });

  it('puts the intraday segment right after the daily strip when both show', () => {
    const el = render(READING, UP);
    expect(el.querySelector('.regime-strip + .intraday-seg')?.textContent?.trim()).toBe('Intraday: Up since 14:30 ET');
    expect(el.querySelector('.intraday-seg')?.getAttribute('data-tone')).toBe('pos');
    expect(el.querySelector('.regime-toggle')?.getAttribute('aria-label')).toBe(READING.accessibleName);
  });

  it('greys a Neutral reading and shows it without a time', () => {
    const seg = render(null, NEUTRAL).querySelector('.intraday-seg')!;
    expect([seg.textContent?.trim(), seg.getAttribute('data-tone')]).toEqual(['Intraday: Neutral', 'muted']);
  });

  it('gives the segment a 44px line and leaves it to the phone pill below 640px', () => {
    const srcCss = componentCss('app/shell/regime-banner.ts');
    expect(srcCss).toMatch(/\.intraday-seg \{[^}]*min-height: 44px;/);
    expect(srcCss).toMatch(/@media \(max-width: 639px\) \{[^@]*\.intraday-seg \{\s*display: none;\s*\}/);
  });
```

The existing "renders nothing without a banner" test now also covers "no segment" (`render(null)` passes `seg = null`).

- [ ] **Step 2: Run the banner spec to verify it fails**

Run (from `frontend/`): `npm test -- --include src/app/shell/regime-banner.spec.ts`
Expected: FAIL — no `.intraday-seg` in the rendered banner.

- [ ] **Step 3: Add the segment to the banner** — in `frontend/src/app/shell/regime-banner.ts` add `import { IntradayTrendStore } from '../stores/intraday-trend.store';`, append to the class doc comment `v259: the intraday segment follows the strip, and shows alone on NORMAL; a phone reads it in sb-intraday-pill instead.`, append this block at the end of the template, after the closing `}` of `@if (banner(); as b) { ... }`:

```html
    @if (intraday(); as s) {
      <div class="intraday-seg" role="status" [attr.data-tone]="s.tone">{{ s.text }}</div>
    }
```

and add the field to the class:

```ts
  protected readonly intraday = inject(IntradayTrendStore).segment;
```

In `frontend/src/app/shell/regime-banner.component.scss` change `:host { display: block; }` to the flex row, give the strip a flex basis, add the segment, and extend the phone block (keep `.numbers` first inside it, the existing spec's regex reads it there):

```scss
:host {
  display: flex;
  flex-wrap: wrap;
}
.regime-strip {
  flex: 1 1 24rem;
  /* existing border/background/color lines stay */
}
/* v259: the intraday segment -- after the daily strip, or alone on NORMAL. */
.intraday-seg {
  display: flex;
  align-items: center;
  flex: 1 1 12rem;
  min-height: 44px;
  padding: 0 var(--space-14);
  border-bottom: 1px solid var(--border);
  color: var(--text-muted);
  font-size: var(--text-chip);
  font-weight: 650;
  white-space: nowrap;
}
.regime-strip + .intraday-seg {
  flex: 0 1 auto;
  border-left: 1px solid var(--border);
}
.intraday-seg[data-tone='pos'] {
  color: var(--pos);
}
.intraday-seg[data-tone='neg'] {
  color: var(--neg);
}
@include phone {
  .numbers {
    display: none;
  }
  .intraday-seg {
    display: none;
  }
}
```

(Merge `flex: 1 1 24rem;` into the existing `.regime-strip` rule rather than adding a second one; replace the existing `@include phone` block with the one above.)

- [ ] **Step 4: Run the banner spec to verify it passes**

Run (from `frontend/`): `npm test -- --include src/app/shell/regime-banner.spec.ts`
Expected: PASS, 0 failed (the existing banner tests included).

- [ ] **Step 5: Check phone, tablet and desktop** (Playwright only; local admin from this worktree on `http://localhost:1234`, the instance `layout-audit.mjs` uses):

1. From `frontend/`: `node scripts/browse.mjs login --base http://localhost:1234` (loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` in-process; never print them), then `node scripts/layout-audit.mjs --base http://localhost:1234` — must exit 0 at 390, 768 and 1440.
2. A local `.env` has `INTRADAY_TREND_MODE=off`, so nothing intraday would render; mock the endpoint instead. Write `<your scratchpad>/intraday-shots.mjs` (not committed):

```js
// From frontend/: node <scratchpad>/intraday-shots.mjs <outDir> "<css selector>" [widths] [click selector]
// Mocks GET /api/v1/market/intraday (shadow day, 3 flips, 12 holds). Sign in first with browse.mjs login.
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const require = createRequire(join(process.cwd(), 'package.json'));
const { chromium } = require('playwright');
const [out, selector, widths = '390,768,1440', click] = process.argv.slice(2);
const BASE = 'http://localhost:1234';
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const utc = (h, m) => new Date(Date.UTC(2026, 11, 1, h, m)).toISOString();
const flip = (h, m, from, to) => ({ flipped_at: utc(h, m), from_state: from, to_state: to, spy_close: 651.2,
  vwap: 652.05, ema_fast: 651.5, ema_slow: 651.9 });
const TICKERS = ['NVDA', 'AAPL', 'MSFT', 'AMD', 'META', 'TSLA', 'AMZN', 'GOOGL', 'NFLX', 'ORCL', 'CRM', 'AVGO'];
const hold = (ticker, i) => ({ ticker, direction: i % 3 ? 'bullish' : 'bearish', strategy: 'confluence',
  horizon: 'swing', sector: i % 3 ? 'Technology' : null, mode: i % 4 ? 'on' : 'shadow',
  reason: i % 3 ? 'intraday_trend_down' : 'intraday_trend_up', first_held_at: utc(16, 20 + i),
  last_held_at: utc(19, 35), first_entry: 142.1 + i, first_stop: 139.5 + i,
  released_at: i % 2 ? utc(19, 50) : null, released_entry: i % 2 ? 143.2 + i : null });
const BODY = { mode: 'shadow', session: { date: '2026-12-01', open: utc(14, 30), close: utc(21, 0), early_close: false },
  state: { state: 'UP', since: utc(19, 30) },
  flips: [flip(15, 30, 'NEUTRAL', 'UP'), flip(16, 15, 'UP', 'DOWN'), flip(19, 30, 'DOWN', 'UP')],
  holds: TICKERS.map(hold) };

mkdirSync(out, { recursive: true });
const context = await chromium.launchPersistentContext(PROFILE, { headless: true });
await context.route('**/api/v1/market/intraday', (route) => route.fulfill({ json: BODY }));
const page = context.pages()[0] ?? (await context.newPage());
for (const width of widths.split(',').map(Number)) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`${BASE}/dashboard`, { waitUntil: 'load' });
  await page.waitForTimeout(1500);
  if (click) { await page.locator(click).first().click(); await page.waitForTimeout(400); }
  const target = page.locator(selector).first();
  if (!(await target.isVisible())) { console.log(`${width}: ${selector} not visible`); continue; }
  await target.screenshot({ path: join(out, `${width}.png`) });
  const scrollX = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  console.log(`${width}: ${join(out, `${width}.png`)} page-scroll-x ${scrollX}`);
}
await context.close();
```

3. Run `node <scratchpad>/intraday-shots.mjs <scratchpad>/banner "sb-regime-banner .intraday-seg"` (390, 768, 1440). Expect `390: ... not visible` (the pill carries it on a phone) and `page-scroll-x 0` on the other two lines. Read the 768 and 1440 PNGs (2 image reads, cap 4): "Intraday: Up since 14:30 ET" in the positive colour on one 44 px line, never wrapped mid-phrase. Anything clipped is fixed before the commit.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/shell/regime-banner.ts frontend/src/app/shell/regime-banner.component.scss \
  frontend/src/app/shell/regime-banner.spec.ts
git commit -m "feat(v259): intraday segment in the regime banner"
```

### Task V259-20b: Phone intraday pill in the top bar

**Model:** sonnet — a small control on the existing `ShockPill` pattern plus one shell mount, checked at three widths

Second half of the split V259-20: the banner segment (V259-20) is hidden below 640px, so a phone reads SPY's intraday trend from this pill.

**Files:**
- Create: `frontend/src/app/shell/intraday-pill.ts`
- Create: `frontend/src/app/shell/intraday-pill.component.scss`
- Create: `frontend/src/app/shell/intraday-pill.spec.ts`
- Modify: `frontend/src/app/shell/shell.html` (the phone `@if (isPhone())` block with `<sb-shock-pill>`, ~:89-91)
- Modify: `frontend/src/app/shell/shell.ts` (imports ~:45-61, the `imports:` array ~:93-98, a field beside `shock` ~:114)
- Modify: `frontend/src/app/shell/shell.spec.ts` (new describe after `shell voice notifications (v227)`)

**Interfaces:**
- Consumes (V259-19): `IntradayTrendStore.segment`, `IntradaySegment`, `intradaySegment` (store file); `intradayResponse`, `intradayStoreStub`, `utc` (`stores/intraday-trend.fixture.ts`). Existing in `shell.spec.ts`: `shellProviders()` (:115), `createShell()`, `readSource` (:129), the `ViewportService` import (:29), `signal`.
- Produces (index ledger): `sb-intraday-pill` (`IntradayPill`, input `segment: IntradaySegment | null`).

Design (spec § 3): the pill sits in the phone top bar right after `sb-shock-pill`: arrow + time (or the label when there is no time) on a 24 px face inside a 44 px native button, toned like the segment. A tap shows the full sentence below it; a second tap or Escape hides it. Its host is hidden from 640px and the shell mounts it only `@if (isPhone())`, beside the shock pill. The arrow comes from the store (`IntradaySegment.arrow`).

- [ ] **Step 1: Write the failing pill spec** `frontend/src/app/shell/intraday-pill.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { intradayResponse, utc } from '../stores/intraday-trend.fixture';
import { IntradaySegment, intradaySegment } from '../stores/intraday-trend.store';
import { componentCss } from '../ui/testing/component-css';
import { IntradayPill } from './intraday-pill';

const DOWN = intradaySegment(intradayResponse())!;
const flat = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();
const empty = (el: HTMLElement) => el.innerHTML.replace(/<!--[\s\S]*?-->/g, '').trim();

describe('sb-intraday-pill (v259, phone top bar)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function render(segment: IntradaySegment | null): HTMLElement {
    const fixture = TestBed.createComponent(IntradayPill);
    fixture.componentRef.setInput('segment', segment);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('renders nothing without a segment (gate off, loading, error)', () => {
    expect(empty(render(null))).toBe('');
  });

  it('shows arrow and time on a native button whose name is the full text', () => {
    const el = render(DOWN);
    const button = el.querySelector('button.intraday-pill')!;
    expect(button.getAttribute('type')).toBe('button');
    expect(button.getAttribute('aria-label')).toBe('Intraday: Down since 11:15 ET');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(button.getAttribute('data-tone')).toBe('neg');
    expect(flat(button.querySelector('.face'))).toBe('↓ 11:15 ET');
    expect(button.querySelector('[aria-hidden="true"]')?.textContent).toBe('↓');
    expect((el.querySelector('.intraday-pill-text') as HTMLElement).hidden).toBe(true);
  });

  it('shows the label when the state carries no time', () => {
    const neutral = intradaySegment(intradayResponse({ state: { state: 'NEUTRAL', since: null } }))!;
    const button = render(neutral).querySelector('button.intraday-pill')!;
    expect(flat(button.querySelector('.face'))).toBe('→ Neutral');
    expect(button.getAttribute('data-tone')).toBe('muted');
  });

  it('opens the full text on a tap and closes it on a second tap or Escape', () => {
    const el = render(intradaySegment(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } })));
    const button = el.querySelector<HTMLButtonElement>('button.intraday-pill')!;
    const text = el.querySelector(`#${button.getAttribute('aria-controls')}`) as HTMLElement;
    button.click();
    TestBed.tick();
    expect([button.getAttribute('aria-expanded'), text.hidden]).toEqual(['true', false]);
    expect(text.textContent?.trim()).toBe('Intraday: Up since 14:30 ET');
    button.click();
    TestBed.tick();
    expect(text.hidden).toBe(true);
    button.click();
    TestBed.tick();
    button.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    TestBed.tick();
    expect([button.getAttribute('aria-expanded'), text.hidden]).toEqual(['false', true]);
  });

  it('keeps a 44px target around a 24px face and hides its host from 640px', () => {
    const css = componentCss('app/shell/intraday-pill.ts');
    expect(css).toMatch(/\.intraday-pill \{[^}]*min-height: 44px;/);
    expect(css).toMatch(/\.intraday-pill \{[^}]*min-width: 44px;/);
    expect(css).toMatch(/\.face \{[^}]*height: 24px;/);
    expect(css).toMatch(/\.face \{[^}]*white-space: nowrap;/);
    expect(css).toMatch(/@media \(min-width: 640px\) \{\s*:host \{\s*display: none;\s*\}/);
  });
});
```

- [ ] **Step 2: Write the failing shell test** — in `frontend/src/app/shell/shell.spec.ts` add imports `import { IntradayResponse } from '../api/models';`, `import { IntradayTrendStore } from '../stores/intraday-trend.store';` and `import { intradayStoreStub } from '../stores/intraday-trend.fixture';` (skip any already imported), then after `describe('shell voice notifications (v227)', ...)`:

```ts
describe('shell intraday pill (v259)', () => {
  function mount(phone: boolean, res?: IntradayResponse): HTMLElement {
    TestBed.configureTestingModule({ providers: shellProviders() });
    TestBed.overrideProvider(IntradayTrendStore, { useValue: intradayStoreStub(res) });
    TestBed.overrideProvider(ViewportService, {
      useValue: { isPhone: signal(phone), isNarrow: signal(phone), viewport: signal(phone ? 'xs' : 'md') },
    });
    const fixture = createShell();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('sits in the phone status cluster after the shock pill and before the voice chip', () => {
    const cluster = mount(true).querySelector('header.topbar .status-cluster')!;
    expect(cluster.querySelector('sb-intraday-pill button.intraday-pill')?.getAttribute('aria-label'))
      .toBe('Intraday: Down since 11:15 ET');
    const html = readSource('src/app/shell/shell.html');
    const at = (tag: string) => html.indexOf(tag);
    expect(at('<sb-intraday-pill')).toBeGreaterThan(at('<sb-shock-pill'));
    expect(at('<sb-intraday-pill')).toBeLessThan(at('<sb-voice-chip />'));
  });

  it('renders no pill above phone width: the banner carries the segment there', () => {
    expect(mount(false).querySelector('sb-intraday-pill')).toBeNull();
  });

  it('shows no button when the gate is off', () => {
    const el = mount(true, { mode: 'off', session: null, state: null, flips: [], holds: [] });
    expect(el.querySelector('button.intraday-pill')).toBeNull();
  });
});
```

- [ ] **Step 3: Run both specs to verify they fail**

Run (from `frontend/`): `npm test -- --include src/app/shell/intraday-pill.spec.ts --include src/app/shell/shell.spec.ts`
Expected: FAIL — `./intraday-pill` cannot be resolved; no `sb-intraday-pill` in the shell.

- [ ] **Step 4: Write the pill** `frontend/src/app/shell/intraday-pill.ts`:

```ts
import { ChangeDetectionStrategy, Component, input, signal } from '@angular/core';

import { IntradaySegment } from '../stores/intraday-trend.store';

/**
 * v259: SPY's intraday trend in the phone top bar, beside sb-shock-pill.
 * Below 640px the banner's intraday segment is hidden, so a phone reads the
 * arrow and the time here and taps for the full sentence (spec § 3). Unlike
 * the shock pill it is a control: a 44px native button around a 24px face.
 */
@Component({
  selector: 'sb-intraday-pill',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(keydown.escape)': 'open.set(false)' },
  template: `
    @if (segment(); as s) {
      <button type="button" class="intraday-pill" [attr.data-tone]="s.tone" aria-controls="intraday-pill-text"
              [attr.aria-expanded]="open()" [attr.aria-label]="s.text" (click)="open.set(!open())">
        <span class="face"><span aria-hidden="true">{{ s.arrow }}</span> {{ s.since ?? s.label }}</span>
      </button>
      <span id="intraday-pill-text" class="intraday-pill-text" role="status" [hidden]="!open()">{{ s.text }}</span>
    }
  `,
  styleUrl: './intraday-pill.component.scss',
})
export class IntradayPill {
  readonly segment = input<IntradaySegment | null>(null);
  protected readonly open = signal(false);
}
```

`frontend/src/app/shell/intraday-pill.component.scss`:

```scss
@use 'sb' as *;

:host {
  position: relative;
  display: inline-flex;
}
.intraday-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  min-height: 44px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--text-muted);
  font: inherit;
  cursor: pointer;
}
.intraday-pill[data-tone='pos'] {
  color: var(--pos);
}
.intraday-pill[data-tone='neg'] {
  color: var(--neg);
}
.face {
  display: inline-flex;
  align-items: center;
  gap: var(--space-4);
  height: 24px;
  padding: 0 var(--space-6);
  border: 1px solid currentColor;
  border-radius: var(--chip-radius);
  font-size: var(--text-chip);
  font-weight: 650;
  white-space: nowrap;
}
.intraday-pill-text {
  position: absolute;
  top: 100%;
  right: 0;
  z-index: 20;
  padding: var(--space-6) var(--space-10);
  border: 1px solid var(--border);
  border-radius: var(--chip-radius);
  background: var(--surface-raised);
  color: var(--text);
  font-size: var(--text-chip);
  white-space: nowrap;
}
.intraday-pill-text[hidden] {
  display: none;
}
@include tablet-up {
  :host {
    display: none;
  }
}
```

- [ ] **Step 5: Mount the pill in the shell** — `frontend/src/app/shell/shell.html`, inside the phone block:

```html
        @if (isPhone()) {
          <sb-shock-pill [shock]="shock()" />
          <!-- v259: SPY's intraday trend; tablet and desktop read it in sb-regime-banner. -->
          <sb-intraday-pill [segment]="intradaySegment()" />
        }
```

`frontend/src/app/shell/shell.ts`: add `import { IntradayPill } from './intraday-pill';` and `import { IntradayTrendStore } from '../stores/intraday-trend.store';`, add `IntradayPill` to the `imports:` array after `ShockPill`, and below `protected readonly shock = inject(TapeFeed).shock;`:

```ts
  protected readonly intradaySegment = inject(IntradayTrendStore).segment;
```

- [ ] **Step 6: Run both specs to verify they pass**

Run (from `frontend/`): `npm test -- --include src/app/shell/intraday-pill.spec.ts --include src/app/shell/shell.spec.ts`
Expected: PASS, 0 failed (the existing shock-pill and phone-bar tests included).

- [ ] **Step 7: Check phone, tablet and desktop** (Playwright only; local admin from this worktree on `http://localhost:1234`):

1. From `frontend/`: `node scripts/browse.mjs login --base http://localhost:1234` (loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` in-process; never print them), then `node scripts/layout-audit.mjs --base http://localhost:1234` — must exit 0 at 390, 768 and 1440.
2. A local `.env` has `INTRADAY_TREND_MODE=off`, so nothing intraday would render; mock the endpoint instead. Write `<your scratchpad>/intraday-shots.mjs` (not committed):

```js
// From frontend/: node <scratchpad>/intraday-shots.mjs <outDir> "<css selector>" [widths] [click selector]
// Mocks GET /api/v1/market/intraday (shadow day, 3 flips, 12 holds). Sign in first with browse.mjs login.
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const require = createRequire(join(process.cwd(), 'package.json'));
const { chromium } = require('playwright');
const [out, selector, widths = '390,768,1440', click] = process.argv.slice(2);
const BASE = 'http://localhost:1234';
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const utc = (h, m) => new Date(Date.UTC(2026, 11, 1, h, m)).toISOString();
const flip = (h, m, from, to) => ({ flipped_at: utc(h, m), from_state: from, to_state: to, spy_close: 651.2,
  vwap: 652.05, ema_fast: 651.5, ema_slow: 651.9 });
const TICKERS = ['NVDA', 'AAPL', 'MSFT', 'AMD', 'META', 'TSLA', 'AMZN', 'GOOGL', 'NFLX', 'ORCL', 'CRM', 'AVGO'];
const hold = (ticker, i) => ({ ticker, direction: i % 3 ? 'bullish' : 'bearish', strategy: 'confluence',
  horizon: 'swing', sector: i % 3 ? 'Technology' : null, mode: i % 4 ? 'on' : 'shadow',
  reason: i % 3 ? 'intraday_trend_down' : 'intraday_trend_up', first_held_at: utc(16, 20 + i),
  last_held_at: utc(19, 35), first_entry: 142.1 + i, first_stop: 139.5 + i,
  released_at: i % 2 ? utc(19, 50) : null, released_entry: i % 2 ? 143.2 + i : null });
const BODY = { mode: 'shadow', session: { date: '2026-12-01', open: utc(14, 30), close: utc(21, 0), early_close: false },
  state: { state: 'UP', since: utc(19, 30) },
  flips: [flip(15, 30, 'NEUTRAL', 'UP'), flip(16, 15, 'UP', 'DOWN'), flip(19, 30, 'DOWN', 'UP')],
  holds: TICKERS.map(hold) };

mkdirSync(out, { recursive: true });
const context = await chromium.launchPersistentContext(PROFILE, { headless: true });
await context.route('**/api/v1/market/intraday', (route) => route.fulfill({ json: BODY }));
const page = context.pages()[0] ?? (await context.newPage());
for (const width of widths.split(',').map(Number)) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`${BASE}/dashboard`, { waitUntil: 'load' });
  await page.waitForTimeout(1500);
  if (click) { await page.locator(click).first().click(); await page.waitForTimeout(400); }
  const target = page.locator(selector).first();
  if (!(await target.isVisible())) { console.log(`${width}: ${selector} not visible`); continue; }
  await target.screenshot({ path: join(out, `${width}.png`) });
  const scrollX = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  console.log(`${width}: ${join(out, `${width}.png`)} page-scroll-x ${scrollX}`);
}
await context.close();
```

3. Run `node <scratchpad>/intraday-shots.mjs <scratchpad>/pill "header.topbar" 390 ".intraday-pill"` and `node <scratchpad>/intraday-shots.mjs <scratchpad>/pill-wide "sb-intraday-pill" 768,1440` (both wide lines must print `not visible`). The 390 line must print `page-scroll-x 0`. Read the 390 PNG (1 image read, cap 4): the bar shows "↑ 14:30 ET" beside the other chips, the full sentence opens under it, and search and the avatar stay on screen. A clipped or overflowing bar is fixed before the commit.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/shell/intraday-pill.ts frontend/src/app/shell/intraday-pill.component.scss \
  frontend/src/app/shell/intraday-pill.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts \
  frontend/src/app/shell/shell.spec.ts
git commit -m "feat(v259): phone intraday pill beside the shock pill"
```

### Task V259-21: "Today's flips" panel component

**Model:** sonnet — one presentational panel on the dashboard's panel pattern, pure inputs

V259-21 passed the 20 KB cap and is split: this task builds the `sb-intraday-flips` panel and its help copy; **V259-21b** (next) mounts it on the dashboard and checks it at three widths.

**Files:**
- Create: `frontend/src/app/workspaces/dashboard/panels/intraday-flips.ts`
- Create: `frontend/src/app/workspaces/dashboard/panels/intraday-flips.component.scss`
- Create: `frontend/src/app/workspaces/dashboard/panels/intraday-flips.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/panel-help.ts` and `panel-help.spec.ts` (every dashboard panel has help copy; the spec pins the key list)

**Interfaces:**
- Consumes (V259-19): `etClock(iso)` (store file); model types `IntradayFlip`, `IntradaySession`, `IntradayState`; test helpers `intradayFlip`, `intradayResponse`, `utc` (`stores/intraday-trend.fixture.ts`). Existing: `Panel` (`ui/layout`), `PANEL_HELP` (`panels/panel-help.ts`), `componentCss` (`ui/testing/component-css`).
- Produces (index ledger): `sb-intraday-flips` (`IntradayFlips`, inputs `flips: readonly IntradayFlip[]`, `session: IntradaySession | null`, `state: IntradayState | null`); exported `flipRow(flip)` and `flipsEmptyText(state)`; `PANEL_HELP.intradayFlips`.

Design (spec § 3): a timeline card "10:30 Up → 11:15 Down → 14:30 Up" in New York time, Up in `--pos`, Down in `--neg`, Neutral grey; each flip's title carries SPY's close, VWAP and the two averages. Tablet and desktop wrap it on one line; a phone stacks it as a list (no arrows). Empty states: "No flips yet today" during the session, "Market closed" before the open, after the close and on a non-session day, "No data" when the server could not read its store (state null). An early-close day adds "Early close: the session ends at 13:00 ET." The card shows only while the gate is shadow or on (and on a failed fetch, as sb-async's error with Retry); with `INTRADAY_TREND_MODE=off` the dashboard is unchanged. It sits in the secondary column after Recent activity.

How it is checked at three widths here: the component spec pins the wrapped line (`flex-wrap`) and the phone column with no arrows (`@media (max-width: 639px)`); V259-21b checks the mounted card with Playwright at 390, 768 and 1440.

- [ ] **Step 1: Write the failing panel spec** `frontend/src/app/workspaces/dashboard/panels/intraday-flips.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { IntradayFlip, IntradaySession, IntradayState } from '../../../api/models';
import { intradayFlip, intradayResponse, utc } from '../../../stores/intraday-trend.fixture';
import { componentCss } from '../../../ui/testing/component-css';
import { IntradayFlips, flipRow, flipsEmptyText } from './intraday-flips';

const SESSION = intradayResponse().session!;
const UP_1030 = intradayFlip({ flipped_at: utc(15, 30), from_state: 'NEUTRAL', to_state: 'UP' });
const DOWN_1115 = intradayFlip();
const UP_1430 = intradayFlip({ flipped_at: utc(19, 30), from_state: 'DOWN', to_state: 'UP' });
const flat = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();

describe('flipRow', () => {
  it('reads the New York time, the new state, its tone and the numbers', () => {
    const row = flipRow(DOWN_1115);
    expect([row.at, row.clock, row.label, row.tone]).toEqual([utc(16, 15), '11:15', 'Down', 'neg']);
    expect(row.detail).toBe('11:15 ET Down: SPY 651.20, VWAP 652.05, EMA 9 651.50 / EMA 21 651.90');
  });

  it('says VWAP n/a when the flip carries none, and greys a Neutral flip', () => {
    const row = flipRow(intradayFlip({ to_state: 'NEUTRAL', vwap: null }));
    expect([row.label, row.tone]).toEqual(['Neutral', 'muted']);
    expect(row.detail).toContain('VWAP n/a');
  });

  it('shows a state name it does not know as given, greyed', () => {
    expect(flipRow(intradayFlip({ to_state: 'UNKNOWN' }))).toMatchObject({ label: 'UNKNOWN', tone: 'muted' });
  });
});

describe('flipsEmptyText', () => {
  it.each([
    ['the store was unreadable', null, 'No data'],
    ['off hours or a non-session day', { state: 'OFF_HOURS', since: null }, 'Market closed'],
    ['the session is open', { state: 'NEUTRAL', since: null }, 'No flips yet today'],
  ] as const)('says the right thing when %s', (_name, state, text) => {
    expect(flipsEmptyText(state as IntradayState | null)).toBe(text);
  });
});

describe('sb-intraday-flips', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function render(flips: IntradayFlip[], session: IntradaySession | null = SESSION,
                  state: IntradayState | null = { state: 'UP', since: utc(19, 30) }): HTMLElement {
    const fixture = TestBed.createComponent(IntradayFlips);
    fixture.componentRef.setInput('flips', flips);
    fixture.componentRef.setInput('session', session);
    fixture.componentRef.setInput('state', state);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('lists the flips in time order as a timeline, arrows between them only', () => {
    const el = render([UP_1430, UP_1030, DOWN_1115]);
    expect(el.textContent).toContain("Today's flips");
    const items = [...el.querySelectorAll('ol.timeline > li.flip')];
    expect(items.map((li) => flat(li.querySelector('time')) + ' ' + flat(li.querySelector('.state'))))
      .toEqual(['10:30 Up', '11:15 Down', '14:30 Up']);
    expect(items.map((li) => li.getAttribute('data-tone'))).toEqual(['pos', 'neg', 'pos']);
    expect(el.querySelectorAll('.sep').length).toBe(2);
    expect(items[0].querySelector('.sep')).toBeNull();
    expect(items[1].querySelector('.sep')?.getAttribute('aria-hidden')).toBe('true');
    expect(items[1].querySelector('time')?.getAttribute('datetime')).toBe(utc(16, 15));
    expect(items[1].getAttribute('title')).toContain('SPY 651.20');
  });

  it('says "No flips yet today" during the session', () => {
    const el = render([], SESSION, { state: 'NEUTRAL', since: null });
    expect(el.querySelector('ol.timeline')).toBeNull();
    expect(flat(el.querySelector('.empty'))).toBe('No flips yet today');
  });

  it('says "Market closed" off hours and on a non-session day', () => {
    expect(flat(render([], SESSION, { state: 'OFF_HOURS', since: null }).querySelector('.empty'))).toBe('Market closed');
    expect(flat(render([], null, { state: 'OFF_HOURS', since: null }).querySelector('.empty'))).toBe('Market closed');
  });

  it('still lists the day after the close', () => {
    const el = render([UP_1030, DOWN_1115], SESSION, { state: 'OFF_HOURS', since: null });
    expect(el.querySelectorAll('li.flip').length).toBe(2);
    expect(el.querySelector('.empty')).toBeNull();
  });

  it('notes an early close at 13:00 ET, and nothing on a normal day', () => {
    const early = { ...SESSION, close: utc(18, 0), early_close: true };
    expect(flat(render([UP_1030], early).querySelector('.note'))).toBe('Early close: the session ends at 13:00 ET.');
    expect(render([UP_1030]).querySelector('.note')).toBeNull();
  });

  it('stacks the flips without arrows on a phone and wraps them on one line wider', () => {
    const css = componentCss('app/workspaces/dashboard/panels/intraday-flips.ts');
    expect(css).toMatch(/\.timeline \{[^}]*flex-wrap: wrap;/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.timeline \{[^}]*flex-direction: column;/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.sep \{\s*display: none;\s*\}/);
  });
});
```

- [ ] **Step 2: Write the failing help-copy test**

In `frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts`, change the expected key list to `['exposureByHorizon', 'intradayFlips', 'marketMovers', 'openPositions', 'recentActivity', 'tradingPerformance', 'watchlist']` and append to the A4 describe:

```ts
  it('says a flip never touches alerts already sent or resting orders (v259)', () => {
    expect(PANEL_HELP.intradayFlips).toContain('never changes alerts already sent or your resting orders');
  });
```

- [ ] **Step 3: Run both specs to verify they fail**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/panels/intraday-flips.spec.ts --include src/app/workspaces/dashboard/panels/panel-help.spec.ts`
Expected: FAIL — `./intraday-flips` cannot be resolved; `intradayFlips` missing from `PANEL_HELP`.

- [ ] **Step 4: Add the help copy** — in `frontend/src/app/workspaces/dashboard/panels/panel-help.ts`, inside `PANEL_HELP` after `exposureByHorizon`:

```ts
  intradayFlips:
    'When the SPY 15-minute trend turned today, in New York time. Up means price above the session VWAP '
    + 'and the 9-bar average above the 21-bar one; Down means both below; a turn counts after two closed '
    + 'bars in a row. A flip never changes alerts already sent or your resting orders.',
```

- [ ] **Step 5: Write the panel** `frontend/src/app/workspaces/dashboard/panels/intraday-flips.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { IntradayFlip, IntradaySession, IntradayState } from '../../../api/models';
import { etClock } from '../../../stores/intraday-trend.store';
import { Panel } from '../../../ui/layout';
import { PANEL_HELP } from './panel-help';

export interface FlipRow {
  at: string;
  clock: string;
  label: string;
  tone: 'pos' | 'neg' | 'muted';
  detail: string;
}

const TO_STATE: Record<string, Pick<FlipRow, 'label' | 'tone'>> = {
  UP: { label: 'Up', tone: 'pos' },
  DOWN: { label: 'Down', tone: 'neg' },
  NEUTRAL: { label: 'Neutral', tone: 'muted' },
};

const two = (n: number) => n.toFixed(2);

/** One flip as the timeline shows it; `detail` is its title (SPY's numbers). */
export function flipRow(flip: IntradayFlip): FlipRow {
  const look = TO_STATE[flip.to_state] ?? { label: flip.to_state, tone: 'muted' as const };
  const clock = etClock(flip.flipped_at) ?? '—';
  const vwap = flip.vwap === null ? 'VWAP n/a' : `VWAP ${two(flip.vwap)}`;
  return {
    at: flip.flipped_at, clock, ...look,
    detail: `${clock} ET ${look.label}: SPY ${two(flip.spy_close)}, ${vwap}, `
      + `EMA 9 ${two(flip.ema_fast)} / EMA 21 ${two(flip.ema_slow)}`,
  };
}

/** The empty state: no reading, closed (off hours or a non-session day), or open with no flip yet. */
export function flipsEmptyText(state: IntradayState | null): string {
  if (!state) return 'No data';
  return state.state === 'OFF_HOURS' ? 'Market closed' : 'No flips yet today';
}

/** v259: today's SPY intraday trend flips, oldest first (spec § 3). */
@Component({
  selector: 'sb-intraday-flips',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel],
  template: `
    <sb-panel heading="Today's flips" [description]="about">
      @if (earlyClose(); as close) {
        <p class="note">Early close: the session ends at {{ close }} ET.</p>
      }
      @if (rows().length) {
        <ol class="timeline" aria-label="SPY intraday trend flips today, New York time">
          @for (row of rows(); track row.at; let first = $first) {
            <li class="flip" [attr.data-tone]="row.tone" [attr.title]="row.detail">
              @if (!first) { <span class="sep" aria-hidden="true">→</span> }
              <time class="clock" [attr.datetime]="row.at">{{ row.clock }}</time>
              <span class="state">{{ row.label }}</span>
            </li>
          }
        </ol>
      } @else {
        <p class="empty">{{ emptyText() }}</p>
      }
    </sb-panel>
  `,
  styleUrl: './intraday-flips.component.scss',
})
export class IntradayFlips {
  protected readonly about = PANEL_HELP.intradayFlips;
  readonly flips = input<readonly IntradayFlip[]>([]);
  readonly session = input<IntradaySession | null>(null);
  readonly state = input<IntradayState | null>(null);

  /** UTC ISO strings of one format sort as time. */
  protected readonly rows = computed(() =>
    [...this.flips()].sort((a, b) => a.flipped_at.localeCompare(b.flipped_at)).map(flipRow));
  protected readonly emptyText = computed(() => flipsEmptyText(this.state()));
  protected readonly earlyClose = computed(() => {
    const session = this.session();
    return session?.early_close ? etClock(session.close) : null;
  });
}
```

`frontend/src/app/workspaces/dashboard/panels/intraday-flips.component.scss`:

```scss
@use 'sb' as *;

:host {
  display: block;
}
.timeline {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-6) var(--space-10);
  margin: var(--space-8) 0 0;
  padding: 0;
  list-style: none;
}
.flip {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-6);
  font-size: var(--text-table);
  white-space: nowrap;
}
.clock {
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
}
.state {
  font-weight: 650;
  color: var(--text-muted);
}
.flip[data-tone='pos'] .state {
  color: var(--pos);
}
.flip[data-tone='neg'] .state {
  color: var(--neg);
}
.sep {
  color: var(--text-muted);
}
.note,
.empty {
  margin: var(--space-8) 0 0;
  color: var(--text-muted);
  font-size: var(--text-chip);
}
@include phone {
  .timeline {
    flex-direction: column;
    align-items: stretch;
    gap: 0;
  }
  .flip {
    align-items: center;
    min-height: 44px;
    border-bottom: 1px solid var(--border);
  }
  .flip:last-child {
    border-bottom: 0;
  }
  .sep {
    display: none;
  }
}
```

- [ ] **Step 6: Run both specs to verify they pass**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/panels/intraday-flips.spec.ts --include src/app/workspaces/dashboard/panels/panel-help.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/panels/intraday-flips.ts \
  frontend/src/app/workspaces/dashboard/panels/intraday-flips.component.scss \
  frontend/src/app/workspaces/dashboard/panels/intraday-flips.spec.ts \
  frontend/src/app/workspaces/dashboard/panels/panel-help.ts frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts
git commit -m "feat(v259): Today's flips panel and its help copy"
```

### Task V259-21b: Mount "Today's flips" on the dashboard

**Model:** sonnet — one slot and three fields on the dashboard plus its spec updates, checked at three widths

Second half of the split V259-21: the panel exists (V259-21); this task mounts it in the dashboard's secondary column, only while the gate is shadow or on.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` (imports ~:84-85 and the `imports:` array ~:179-185; `PAGE_ORDER` :127; class doc ~:118; template after the `activity-async` block ~:362-367; fields beside `activityAsync` ~:608)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` (`seed()` ~:131, the harness providers ~:821, the panel-order test ~:685, the secondary-slot test ~:1143, a new describe)

**Interfaces:**
- Consumes: `IntradayFlips` / `sb-intraday-flips` (V259-21); `IntradayTrendStore` (`response`, `status`, `flips`, `enabled`, `refresh()`) and test helpers `intradayResponse`, `intradayStoreStub` (V259-19). Existing: `Async` (`ui/async`; inputs `loading`, `error: string | null`, `empty`, `emptyReason`, `emptyTitle`, output `retry`; an error renders `.failed[role=alert]` with `button.retry`); in `dashboard.spec.ts`, `seed()`, `flushTradeGroups()`, `payload()`.
- Produces: on `Dashboard`, `intraday` (the store), `intradayShown: Signal<boolean>`, `intradayError: Signal<string | null>` — V259-22 reuses all three; the `.flips-async` secondary slot.

The card shows only while the gate is shadow or on, and on a failed fetch as sb-async's error with Retry; with `INTRADAY_TREND_MODE=off` the dashboard is unchanged. It sits in the secondary column after Recent activity.

- [ ] **Step 1: Write the failing dashboard tests**

In `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`:
- add imports `import { IntradayTrendStore } from '../../stores/intraday-trend.store';` and `import { intradayResponse, intradayStoreStub } from '../../stores/intraday-trend.fixture';`;
- above `function seed()` add `let intradayStub = intradayStoreStub();`, make `seed()`'s first line after `TestBed.resetTestingModule();` be `intradayStub = intradayStoreStub();`, and add `{ provide: IntradayTrendStore, useValue: intradayStub },` to its providers;
- add `{ provide: IntradayTrendStore, useValue: intradayStoreStub() },` to the harness providers list (~:821, after the `EquityCandlesStore` line);
- in `Dashboard panel order`, expect `['performance', 'positions', 'activity', 'flips', 'movers']`;
- in the secondary-slot test, `const names = ['activity-async', 'flips-async', 'movers-async'];`;
- append:

```ts
describe('Dashboard intraday flips card (v259)', () => {
  async function render(setup: () => void = () => undefined): Promise<HTMLElement> {
    const { fixture, backend } = seed();
    setup();
    fixture.detectChanges();
    flushTradeGroups(backend);
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it("shows Today's flips in shadow, fed from the intraday store", async () => {
    const el = await render();
    expect(el.querySelectorAll('.flips-async sb-intraday-flips li.flip').length).toBe(2);
  });

  it('shows it in mode on too', async () => {
    const el = await render(() => intradayStub.response.set(intradayResponse({ mode: 'on' })));
    expect(el.querySelector('.flips-async sb-intraday-flips')).not.toBeNull();
  });

  it('leaves the dashboard unchanged when the gate is off', async () => {
    const el = await render(() => intradayStub.response.set(
      { mode: 'off', session: null, state: null, flips: [], holds: [] }));
    expect(el.querySelector('.flips-async')).toBeNull();
    expect(el.querySelector('sb-intraday-flips')).toBeNull();
  });

  it('shows the failed state with Retry when the intraday fetch failed', async () => {
    const el = await render(() => { intradayStub.response.set(null); intradayStub.status.set('error'); });
    expect(el.querySelector('.flips-async [role="alert"]')?.textContent).toContain('The intraday market trend did not load.');
    expect(el.querySelector('.flips-async button.retry')).not.toBeNull();
  });
});
```

- [ ] **Step 2: Run the dashboard spec to verify it fails**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: FAIL — no `.flips-async`; the panel order and secondary-slot lists differ.

- [ ] **Step 3: Wire the card into the dashboard** — `frontend/src/app/workspaces/dashboard/dashboard.ts`:

Imports, beside `MarketMovers`:

```ts
import { IntradayFlips } from './panels/intraday-flips';
import { IntradayTrendStore } from '../../stores/intraday-trend.store';
```

Add `IntradayFlips` to the `imports:` array after `RecentActivity`. Change `PAGE_ORDER` to `['performance', 'positions', 'activity', 'flips', 'movers']`, and in the class doc comment replace "and Recent activity and Market movers are secondary." with "and Recent activity, Today's flips (v259, only while the intraday gate is shadow or on) and Market movers are secondary."

Fields, directly above `protected readonly activityAsync`:

```ts
  /** v259: SPY's intraday trend, today's flips and holds (root store; refetches per scan pass). */
  protected readonly intraday = inject(IntradayTrendStore);
  /** The intraday cards show while the gate is shadow or on, and on a failed fetch (with Retry). */
  protected readonly intradayShown = computed(() => this.intraday.enabled() || this.intraday.status() === 'error');
  protected readonly intradayError = computed(() =>
    this.intraday.status() === 'error' ? 'The intraday market trend did not load.' : null);
```

Template, right after the `</sb-async>` that closes `activity-async` (one root element inside the `@if`, so it still projects into `page-secondary`):

```html
    @if (intradayShown()) {
      <sb-async page-secondary class="flips-async" [error]="intradayError()" [empty]="false"
                emptyReason="measured-zero" emptyTitle="Today's flips"
                [skeletonRows]="2" [skeletonCols]="3"
                (retry)="intraday.refresh()">
        <sb-intraday-flips [flips]="intraday.flips()" [session]="intraday.response()?.session ?? null"
                           [state]="intraday.response()?.state ?? null" />
      </sb-async>
    }
```

- [ ] **Step 4: Run the dashboard spec to verify it passes**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Check phone, tablet and desktop** (Playwright only; local admin from this worktree on `http://localhost:1234`):

1. From `frontend/`: `node scripts/browse.mjs login --base http://localhost:1234` (loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` in-process; never print them), then `node scripts/layout-audit.mjs --base http://localhost:1234` — must exit 0 at 390, 768 and 1440 (a local `.env` keeps the gate off, so this proves the off dashboard is unchanged).
2. Write `<your scratchpad>/intraday-shots.mjs` (not committed; it mocks the endpoint with a shadow day):

```js
// From frontend/: node <scratchpad>/intraday-shots.mjs <outDir> "<css selector>" [widths] [click selector]
// Mocks GET /api/v1/market/intraday (shadow day, 3 flips, 12 holds). Sign in first with browse.mjs login.
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const require = createRequire(join(process.cwd(), 'package.json'));
const { chromium } = require('playwright');
const [out, selector, widths = '390,768,1440', click] = process.argv.slice(2);
const BASE = 'http://localhost:1234';
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const utc = (h, m) => new Date(Date.UTC(2026, 11, 1, h, m)).toISOString();
const flip = (h, m, from, to) => ({ flipped_at: utc(h, m), from_state: from, to_state: to, spy_close: 651.2,
  vwap: 652.05, ema_fast: 651.5, ema_slow: 651.9 });
const TICKERS = ['NVDA', 'AAPL', 'MSFT', 'AMD', 'META', 'TSLA', 'AMZN', 'GOOGL', 'NFLX', 'ORCL', 'CRM', 'AVGO'];
const hold = (ticker, i) => ({ ticker, direction: i % 3 ? 'bullish' : 'bearish', strategy: 'confluence',
  horizon: 'swing', sector: i % 3 ? 'Technology' : null, mode: i % 4 ? 'on' : 'shadow',
  reason: i % 3 ? 'intraday_trend_down' : 'intraday_trend_up', first_held_at: utc(16, 20 + i),
  last_held_at: utc(19, 35), first_entry: 142.1 + i, first_stop: 139.5 + i,
  released_at: i % 2 ? utc(19, 50) : null, released_entry: i % 2 ? 143.2 + i : null });
const BODY = { mode: 'shadow', session: { date: '2026-12-01', open: utc(14, 30), close: utc(21, 0), early_close: false },
  state: { state: 'UP', since: utc(19, 30) },
  flips: [flip(15, 30, 'NEUTRAL', 'UP'), flip(16, 15, 'UP', 'DOWN'), flip(19, 30, 'DOWN', 'UP')],
  holds: TICKERS.map(hold) };

mkdirSync(out, { recursive: true });
const context = await chromium.launchPersistentContext(PROFILE, { headless: true });
await context.route('**/api/v1/market/intraday', (route) => route.fulfill({ json: BODY }));
const page = context.pages()[0] ?? (await context.newPage());
for (const width of widths.split(',').map(Number)) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`${BASE}/dashboard`, { waitUntil: 'load' });
  await page.waitForTimeout(1500);
  if (click) { await page.locator(click).first().click(); await page.waitForTimeout(400); }
  const target = page.locator(selector).first();
  if (!(await target.isVisible())) { console.log(`${width}: ${selector} not visible`); continue; }
  await target.screenshot({ path: join(out, `${width}.png`) });
  const scrollX = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  console.log(`${width}: ${join(out, `${width}.png`)} page-scroll-x ${scrollX}`);
}
await context.close();
```

3. Run `node <scratchpad>/intraday-shots.mjs <scratchpad>/flips "sb-intraday-flips"`; all three lines must print `page-scroll-x 0`. Read the 390 and 1440 PNGs (2 image reads, cap 4): at 1440 one line "10:30 Up → 11:15 Down → 14:30 Up" in the state colours; at 390 three stacked rows, no arrows, nothing clipped. Fix before the commit if not.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts
git commit -m "feat(v259): Today's flips on the dashboard while the intraday gate is shadow or on"
```

