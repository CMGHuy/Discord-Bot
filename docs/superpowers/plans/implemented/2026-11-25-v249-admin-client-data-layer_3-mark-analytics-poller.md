# v249 — Admin client data layer, part 3: the mark, Analytics reads, the degraded poller (V249-10..V249-13)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Pull one task at a time (`grep -n "^### Task V249-11" -A 400 <this file>`); never read the part whole.

**Spec:** [2026-11-25-v249-admin-client-data-layer-design.md](../specs/2026-11-25-v249-admin-client-data-layer-design.md)
**Index:** [2026-11-25-v249-admin-client-data-layer_0-index.md](2026-11-25-v249-admin-client-data-layer_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation and the task ledger live there and bind every task here.

Scope (spec § 1 "as of" mark, § 2, § 5, § 7 "The 'as of' mark", "Poller state", "Loading and checks"): the shared `sb-as-of-mark` in `sb-page`'s heading, Attribution's single `dims=` breakdown request, one `/analytics/performance` read across the four tabs that read it plus per-panel skeletons while they load, and the degraded poller's interest registry and 15 s → 60 s back-off. It consumes parts 2 and 2b (`PageMemoryService.served`, `PageLoader.open` / `retry`, `pageMemoryInterceptor`, `SHARED_READS`).

Shared facts for every task in this part (verified at HEAD 22a6158d):

- `F` = `frontend/src/app`. Angular 21.2 zoneless, RxJS 7.8, Vitest 4, `@ngrx/signals` (`patchState`, `unprotected` from `@ngrx/signals/testing` for tests). `Router` is `providedIn: 'root'`, so `PageMemoryService` (which listens to `NavigationStart`) is injectable in a spec without `provideRouter`.
- Frontend runs: `node frontend/scripts/ng-test.mjs frontend --include <spec path relative to frontend/>`; lint `npm --prefix frontend run lint`. Never `cd` in Bash. No task runs the full suite.
- `F/ui/format.ts:210` `timeInZone(iso, timeZone)` returns a 24-hour `HH:MM` (`en-GB`) or `—` for a missing/invalid value.
- `F/ui/async.ts` `sb-async` (`Async`): `loading` true renders its skeleton (`.skeleton`, `aria-hidden`), `shape: 'table' | 'panel' | 'figure' | 'tiles'`; `emptyReason` and `emptyTitle` are required inputs even when only the skeleton is used.
- Global `.sb-hit` (`F/../styles.css:278`) pads a control's hit area to `--hit-min` without growing what is drawn; `--hit-min` is 24px with a mouse and 44px on touch (`styles/tokens.css:339`, `:423`).
- `ApiError(code, status, message)` (`F/api/api-error.ts:21`); the analytics store maps `code === 'unavailable'` to the panel text `The admin is not responding.`
- `F/api/event-stream.ts`: `POLL_INTERVAL_MS = 5_000` (`:39`, exported, used only by `event-stream.spec.ts`); private `bump`, `bumpAll`, `markLive`, `degrade`, `startPolling`, `stopPolling`, `release`; `resync` listener at `:164`.

# Phase 3 — The mark, Analytics reads, the degraded poller

### Task V249-10: `sb-as-of-mark` (updating / refresh failed + Retry, aria-live, reserved line) placed in `sb-page`'s heading

**Model:** sonnet — one small presentational component, one template line in `sb-page`, rendered-DOM tests.

> **v252 note (2026-11-26):** if v252 Part 1 (SCSS move, through V252-14) has merged before this task runs, write the styles to `as-of-mark.component.scss` via `styleUrl` (inline `styles:` fails rule 4) and cite `styles.scss` / `styles/_tokens.scss` instead of `styles.css` / `styles/tokens.css`. If not, write it as below; v252's move script carries it over.

**Files:**
- Create: `frontend/src/app/ui/as-of-mark.ts`
- Create: `frontend/src/app/ui/as-of-mark.spec.ts`
- Modify: `frontend/src/app/ui/page.ts` (imports, the `<header class="bar">` heading block, the class doc's slot 1)
- Modify: `frontend/src/app/ui/page.spec.ts` (one import, two new tests at the end of `describe('sb-page (v195 Phase 4)')`)

**Interfaces:**
- Consumes (V249-5b): `PageMemoryService.served: Signal<ServedMark | null>`, `showServed(key, fetchedAt)`, `settleServed(key, ok)`; `interface ServedMark { readonly key: string; readonly fetchedAt: number; readonly status: 'updating' | 'failed' }` from `frontend/src/app/routing/page-memory.service.ts`. (V249-7): `PageLoader.retry(): void` from `frontend/src/app/routing/page-loader.service.ts`. Existing: `timeInZone(iso, timeZone)` (`F/ui/format.ts:210`).
- Produces (index ledger, final): `AsOfMark` (selector `sb-as-of-mark`, no inputs, reads `PageMemoryService.served`, Retry calls `PageLoader.retry()`); `export function asOfText(mark: ServedMark, timeZone?: string): string`; root element class `as-of`, failed state class `as-of--failed`. V249-15's golden harness strips the `sb-as-of-mark` element; V249-18 measures `.as-of` at three widths.

Copy and contract (index Global Constraints "Copy, exact" and "Mark contract"):

- Updating: `as of HH:MM · updating`. Failed: a `⚠︎` text glyph (`aria-hidden`), `as of HH:MM · refresh failed`, then a `Retry` button. `HH:MM` = `timeInZone(new Date(fetchedAt).toISOString(), Intl.DateTimeFormat().resolvedOptions().timeZone)`.
- The `<p class="as-of" aria-live="polite">` is always rendered (empty when nothing is served from memory), so the live region exists before its words change and the line's height is reserved on every page: nothing reflows when the mark appears or clears.
- It sits inside `.heading`, on its own line directly under the `<h1>`: on phone it wraps under the title and can never truncate it.
- Retry: a text button with `.sb-hit` and `--hit-min: 44px`, so its target is 44 px at every width without growing the reserved line.

- [ ] **Step 1: Write the failing component spec**

Create `frontend/src/app/ui/as-of-mark.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { PageLoader } from '../routing/page-loader.service';
import { PageMemoryService, ServedMark } from '../routing/page-memory.service';
import { AsOfMark, asOfText } from './as-of-mark';

const T = Date.parse('2026-11-26T14:07:30Z');
const mark = (status: ServedMark['status']): ServedMark => ({ key: '/trades', fetchedAt: T, status });

describe('asOfText (v249)', () => {
  it('reads "as of HH:MM · updating" in the zone it is given', () => {
    expect(asOfText(mark('updating'), 'UTC')).toBe('as of 14:07 · updating');
    expect(asOfText(mark('updating'), 'Europe/Berlin')).toBe('as of 15:07 · updating');
  });

  it('reads "refresh failed" once the background load failed', () => {
    expect(asOfText(mark('failed'), 'UTC')).toBe('as of 14:07 · refresh failed');
  });

  it("defaults to the viewer's own zone, like every other admin time", () => {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    expect(asOfText(mark('updating'))).toBe(asOfText(mark('updating'), zone));
  });
});

describe('sb-as-of-mark (v249)', () => {
  let memory: PageMemoryService;
  let retry: ReturnType<typeof vi.fn>;
  let fixture: ComponentFixture<AsOfMark>;
  let el: HTMLElement;

  const settle = async (): Promise<void> => {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };
  const line = (): HTMLElement => el.querySelector<HTMLElement>('.as-of')!;

  beforeEach(async () => {
    retry = vi.fn();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: PageLoader, useValue: { retry } }],
    });
    memory = TestBed.inject(PageMemoryService);
    fixture = TestBed.createComponent(AsOfMark);
    el = fixture.nativeElement as HTMLElement;
    await settle();
  });

  it('keeps an empty polite live region when no page is served from memory', () => {
    expect(line()).not.toBeNull();
    expect(line().getAttribute('aria-live')).toBe('polite');
    expect(line().textContent!.trim()).toBe('');
    expect(el.querySelector('button')).toBeNull();
  });

  it('shows "as of HH:MM · updating" on a page served from memory, with no Retry', async () => {
    memory.showServed('/trades', T);
    await settle();
    expect(el.querySelector('.as-of-text')!.textContent!.trim()).toBe(asOfText(mark('updating')));
    expect(line().classList.contains('as-of--failed')).toBe(false);
    expect(el.querySelector('.glyph')).toBeNull();
    expect(el.querySelector('button')).toBeNull();
  });

  it('clears when the background load settles cleanly', async () => {
    memory.showServed('/trades', T);
    await settle();
    memory.settleServed('/trades', true);
    await settle();
    expect(line().textContent!.trim()).toBe('');
  });

  it('turns to "refresh failed" with a glyph and words, never colour alone, and Retry runs the page refresh', async () => {
    memory.showServed('/trades', T);
    memory.settleServed('/trades', false);
    await settle();
    expect(line().classList.contains('as-of--failed')).toBe(true);
    const glyph = el.querySelector('.glyph')!;
    expect(glyph.getAttribute('aria-hidden')).toBe('true');
    expect(glyph.textContent).toBe('⚠︎');
    expect(el.querySelector('.as-of-text')!.textContent!.trim()).toBe(asOfText(mark('failed')));
    const button = el.querySelector<HTMLButtonElement>('button.retry')!;
    expect(button.type).toBe('button');
    expect(button.textContent!.trim()).toBe('Retry');
    button.click();
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it('gives Retry a 44 px target without growing the reserved line', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/as-of-mark.ts'), 'utf8');
    expect(source).toContain('class="retry sb-hit"');
    expect(source).toContain('--hit-min: 44px;');
    expect(source).toContain('min-height: calc(var(--text-micro) * 1.5);');
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/as-of-mark.spec.ts`
Expected: FAIL — `Cannot find module './as-of-mark'`.

- [ ] **Step 3: Write the component**

Create `frontend/src/app/ui/as-of-mark.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { PageLoader } from '../routing/page-loader.service';
import { PageMemoryService, ServedMark } from '../routing/page-memory.service';
import { timeInZone } from './format';

/** The viewer's own zone, the one every other admin time is shown in. */
const viewerZone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone;

/** U+26A0 with the text presentation selector: a glyph, never a colour emoji. */
const FAILED_GLYPH = '⚠︎';

/** The mark's words (v249). An entry is at most 60 s old, so no date is needed. */
export function asOfText(mark: ServedMark, timeZone: string = viewerZone()): string {
  const time = timeInZone(new Date(mark.fetchedAt).toISOString(), timeZone);
  return `as of ${time} · ${mark.status === 'failed' ? 'refresh failed' : 'updating'}`;
}

/**
 * The "as of" line of a page served from page memory (v249 spec § 1, § 7).
 *
 * It shows only while `PageMemoryService.served` names the page on screen:
 * from the moment a remembered page renders until its background load
 * settles (cleared) or fails ("refresh failed" + Retry). The paragraph is
 * always rendered, empty when there is nothing to say, so its polite live
 * region exists before the words change and its line is reserved: nothing
 * below it moves when the mark appears or clears.
 */
@Component({
  selector: 'sb-as-of-mark',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p class="as-of" [class.as-of--failed]="failed()" aria-live="polite">
      @if (mark()) {
        @if (failed()) {
          <span class="glyph" aria-hidden="true">{{ glyph }}</span>
        }
        <span class="as-of-text">{{ text() }}</span>
        @if (failed()) {
          <button type="button" class="retry sb-hit" (click)="loader.retry()">Retry</button>
        }
      }
    </p>
  `,
  styles: `
    :host { display: block; min-width: 0; }
    .as-of {
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      gap: 0 var(--space-6);
      min-height: calc(var(--text-micro) * 1.5);
      margin: var(--space-4) 0 0;
      color: var(--text-muted);
      font-size: var(--text-micro);
      line-height: 1.5;
      overflow-wrap: anywhere;
    }
    .as-of--failed { color: var(--warn); }
    /* A text button: the reserved line never grows; .sb-hit pads the target. */
    .retry {
      --hit-min: 44px;
      padding: 0;
      border: 0;
      background: none;
      color: var(--accent);
      font: inherit;
      line-height: inherit;
      text-decoration: underline;
      cursor: pointer;
    }
    .retry:focus-visible { outline: 1px solid var(--accent); outline-offset: 1px; }
  `,
})
export class AsOfMark {
  protected readonly loader = inject(PageLoader);
  private readonly memory = inject(PageMemoryService);

  protected readonly glyph = FAILED_GLYPH;
  protected readonly mark = this.memory.served;
  protected readonly failed = computed(() => this.mark()?.status === 'failed');
  protected readonly text = computed(() => {
    const current = this.mark();
    return current ? asOfText(current) : '';
  });
}
```

- [ ] **Step 4: Run the component spec**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/as-of-mark.spec.ts`
Expected: PASS (8 tests).

- [ ] **Step 5: Write the failing `sb-page` tests**

In `frontend/src/app/ui/page.spec.ts` add the import below the `RouteTitleService` import:

```ts
import { PageMemoryService } from '../routing/page-memory.service';
```

and append inside `describe('sb-page (v195 Phase 4)', …)`, after its last `it`:

```ts
  it('reserves the "as of" line directly under the h1, inside the heading (v249)', async () => {
    TestBed.inject(RouteTitleService).set('Risk', 'Open exposure against the cap');
    const { el } = await render(RouteTitled);
    const heading = el.querySelector('header.bar .heading')!;
    expect([...heading.children].map((child) => child.tagName.toLowerCase())).toEqual(['h1', 'sb-as-of-mark', 'p']);
    expect(heading.querySelector('sb-as-of-mark .as-of')!.getAttribute('aria-live')).toBe('polite');
    expect(el.querySelectorAll('sb-as-of-mark')).toHaveLength(1);
  });

  it('shows the mark of a page served from memory in the heading (v249)', async () => {
    TestBed.inject(RouteTitleService).set('Risk', null);
    const { el, fixture } = await render(RouteTitled);
    TestBed.inject(PageMemoryService).showServed('/risk', Date.parse('2026-11-26T14:07:00Z'));
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el.querySelector('header.bar .heading .as-of-text')!.textContent).toContain('· updating');
    expect(el.querySelector('h1')!.textContent!.trim()).toBe('Risk');
  });
```

- [ ] **Step 6: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/page.spec.ts`
Expected: FAIL — the heading's children are `['h1', 'p']`; no `.as-of-text`.

- [ ] **Step 7: Place the mark in `sb-page`**

In `frontend/src/app/ui/page.ts`:

Add the import below `import { RouteTitleService } from '../routing/route-title.service';`:

```ts
import { AsOfMark } from './as-of-mark';
```

In the `@Component` metadata add `imports: [AsOfMark],` after `changeDetection: ChangeDetectionStrategy.OnPush,`.

Replace the heading block

```html
      <div class="heading">
        <h1 class="title">{{ headingText() }}</h1>
        @if (descriptionText(); as text) {
```

with

```html
      <div class="heading">
        <h1 class="title">{{ headingText() }}</h1>
        <sb-as-of-mark />
        @if (descriptionText(); as text) {
```

In the class doc, replace item 1's first line ` * 1. Header: the page's one `<h1>` and a one-line description on the left,` with:

```ts
 * 1. Header: the page's one `<h1>`, the reserved "as of" line of a page
 *    served from page memory (`sb-as-of-mark`, v249), and a one-line
 *    description on the left,
```

- [ ] **Step 8: Run both specs and lint**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/page.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/as-of-mark.spec.ts`
Expected: PASS.

Run: `npm --prefix frontend run lint`
Expected: no errors.

Every workspace page renders `sb-page`, so its specs now construct `AsOfMark` (root `PageLoader`, `PageMemoryService`, `FreshRequestService`; no extra providers needed). A page spec that compared the heading's whole `textContent` still passes: the mark's paragraph is empty unless something was served from memory. CI's frontend job is the wide check.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/as-of-mark.ts frontend/src/app/ui/as-of-mark.spec.ts
git commit -m "feat(ui): v249 sb-as-of-mark -- as of HH:MM updating / refresh failed + Retry, polite, reserved line"
git add frontend/src/app/ui/page.ts frontend/src/app/ui/page.spec.ts
git commit -m "feat(ui): v249 sb-page reserves the as-of line under the h1"
```

### Task V249-11: Attribution: one `dims=` breakdown request (api client, models, `analytics-breakdowns.ts`, store)

**Model:** sonnet — a client method, pure helpers in a new file, two loader rewrites, HttpTestingController tests.

**Files:**
- Create: `frontend/src/app/stores/analytics-breakdowns.ts`
- Create: `frontend/src/app/stores/analytics-breakdowns.spec.ts`
- Modify: `frontend/src/app/api/models.ts` (after `interface AnalyticsByDimension`, `:771-777`)
- Modify: `frontend/src/app/api/api-client.ts` (after `analyticsByDimension`, `:341-345`; the models import list)
- Modify: `frontend/src/app/api/api-client.spec.ts` (one test)
- Modify: `frontend/src/app/stores/analytics.store.ts` (`loadAttribution` `:796-806`, `resolveAttribution` `:961-969`, one import)
- Modify: `frontend/src/app/stores/analytics.store.spec.ts` (Attribution tests `:520-570`, three new)

**Interfaces:**
- Consumes: the `dims=` envelope in the index Global Constraints "Server envelope (V249-2)" (`{"blocks": {dim: body | {"error": {code, message}}}}`, all failing → 500). Tests use `HttpTestingController`; V249-2's server code is not needed to run them.
- Produces (index ledger, final; full signatures in the code below): `ApiClient.analyticsByDimensions(dims, scope?)`; models `AnalyticsDimensionError`, `AnalyticsByDimensions`, `isDimensionError`; `analytics-breakdowns.ts`: `ATTRIBUTION_FIXED_DIMS`, `attributionDims`, `breakdownPatch`, `breakdownFailure`. V249-12's four-tab test flushes this one request.

Rules (spec § 2, index Review Focus 5, `known-traps.md` measured answers): one `dims=` request, grouped dimension first, duplicates collapsed; an error block or a missing block sets only that bar list's `*Error` (data left as it was, like `panelFail`), never an empty list; a failed request sets all four `*Error`; `reload(...)` and `setBreakdown` keep the single `?dim=` form (a Retry or a regroup moves one panel).

- [ ] **Step 1: Write the failing helper spec**

Create `frontend/src/app/stores/analytics-breakdowns.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { ApiError } from '../api/api-error';
import { AnalyticsByDimension, AnalyticsByDimensions, isDimensionError } from '../api/models';
import { ATTRIBUTION_FIXED_DIMS, attributionDims, breakdownFailure, breakdownPatch } from './analytics-breakdowns';

const SCOPE = { from: null, to: null, ledger: 'main' as const, strategy: null, horizon: null, direction: null };
const body = (n: number): AnalyticsByDimension => ({ rows: [], as_of: null, min_cell_n: 20, scope: SCOPE, n });
const failed = { error: { code: 'dimension_failed', message: 'KeyError: dow' } };

describe('Attribution breakdowns (v249)', () => {
  it('asks for the grouped dimension first, then the fixed three', () => {
    expect(ATTRIBUTION_FIXED_DIMS).toEqual(['horizon', 'direction', 'dow']);
    expect(attributionDims('strategy')).toEqual(['strategy', 'horizon', 'direction', 'dow']);
  });

  it('collapses the grouped dimension into the fixed three when they coincide', () => {
    expect(attributionDims('dow')).toEqual(['dow', 'horizon', 'direction']);
    expect(attributionDims('horizon')).toEqual(['horizon', 'direction', 'dow']);
  });

  it('tells an error block from a body', () => {
    expect(isDimensionError(failed)).toBe(true);
    expect(isDimensionError(body(1))).toBe(false);
  });

  it('maps every block to its bar list and clears each error', () => {
    const all: AnalyticsByDimensions = { blocks: { strategy: body(1), horizon: body(2), direction: body(3), dow: body(4) } };
    expect(breakdownPatch(all, 'strategy')).toEqual({
      byDimension: body(1), byDimensionError: null,
      byHorizon: body(2), byHorizonError: null,
      byDirection: body(3), byDirectionError: null,
      byDow: body(4), byDowError: null,
    });
  });

  it("sets only a failed block's error and leaves its data untouched -- never an empty list", () => {
    const patch = breakdownPatch({ blocks: { strategy: body(1), horizon: body(2), direction: body(3), dow: failed } }, 'strategy');
    expect(patch.byDowError).toBe('KeyError: dow');
    expect('byDow' in patch).toBe(false);
    expect(patch.byHorizon).toEqual(body(2));
    expect(patch.byHorizonError).toBeNull();
  });

  it('treats a block missing from the body as that panel failing', () => {
    const patch = breakdownPatch({ blocks: { strategy: body(1), horizon: body(2), dow: body(4) } }, 'strategy');
    expect(patch.byDirectionError).toBe('The response carried no direction breakdown.');
    expect('byDirection' in patch).toBe(false);
  });

  it('feeds one block to both panels when the grouped dimension is a fixed one', () => {
    const patch = breakdownPatch({ blocks: { horizon: body(2), direction: body(3), dow: body(4) } }, 'horizon');
    expect(patch.byDimension).toEqual(body(2));
    expect(patch.byHorizon).toEqual(body(2));
  });

  it('fails all four bar lists when the request fails, worded like every panel error', () => {
    expect(breakdownFailure(new ApiError('unavailable', 503, 'Service Unavailable'))).toEqual({
      byDimensionError: 'The admin is not responding.', byHorizonError: 'The admin is not responding.',
      byDirectionError: 'The admin is not responding.', byDowError: 'The admin is not responding.',
    });
    expect(breakdownFailure(new ApiError('dimension_failed', 500, 'every dimension failed')).byDowError)
      .toBe('every dimension failed');
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics-breakdowns.spec.ts`
Expected: FAIL — `Cannot find module './analytics-breakdowns'`.

- [ ] **Step 3: Add the models**

In `frontend/src/app/api/models.ts`, directly after the closing `}` of `export interface AnalyticsByDimension extends Scoped { … }`:

```ts
/** v249: one dimension that failed inside a `dims=` response, in place of its body. */
export interface AnalyticsDimensionError {
  error: { code: string; message: string };
}

/** v249: `/analytics/by-dimension?dims=a,b,…` -- one block per requested
 *  dimension, in request order, each identical to that `?dim=` body or an
 *  error block. */
export interface AnalyticsByDimensions {
  blocks: Record<string, AnalyticsByDimension | AnalyticsDimensionError>;
}

export function isDimensionError(block: AnalyticsByDimension | AnalyticsDimensionError): block is AnalyticsDimensionError {
  return 'error' in block;
}
```

- [ ] **Step 4: Write the helpers**

Create `frontend/src/app/stores/analytics-breakdowns.ts`:

```ts
import { ApiError } from '../api/api-error';
import { AnalyticsByDimension, AnalyticsByDimensions, isDimensionError } from '../api/models';

/** The Attribution tab's fixed bar lists (v94 T2), after the grouped one. */
export const ATTRIBUTION_FIXED_DIMS = ['horizon', 'direction', 'dow'] as const;

/** What one `dims=` response writes into the analytics store (v249). */
export interface BreakdownPatch {
  byDimension?: AnalyticsByDimension; byDimensionError?: string | null;
  byHorizon?: AnalyticsByDimension; byHorizonError?: string | null;
  byDirection?: AnalyticsByDimension; byDirectionError?: string | null;
  byDow?: AnalyticsByDimension; byDowError?: string | null;
}

type BreakdownKey = 'byDimension' | 'byHorizon' | 'byDirection' | 'byDow';
type ErrorKey = `${BreakdownKey}Error`;

/** Each bar list and the dimension that feeds it. */
const slots = (breakdown: string): readonly (readonly [BreakdownKey, string])[] => [
  ['byDimension', breakdown], ['byHorizon', 'horizon'], ['byDirection', 'direction'], ['byDow', 'dow'],
];

/** The dimensions of the one request: grouped first, duplicates collapsed. */
export function attributionDims(breakdown: string): string[] {
  return [...new Set<string>([breakdown, ...ATTRIBUTION_FIXED_DIMS])];
}

/** A failed block or a missing one sets only that panel's error, so its own
 *  error state shows; data already on screen is never blanked (v94 H4). */
export function breakdownPatch(body: AnalyticsByDimensions, breakdown: string): BreakdownPatch {
  const patch: Partial<Record<BreakdownKey, AnalyticsByDimension>> & Partial<Record<ErrorKey, string | null>> = {};
  for (const [key, dim] of slots(breakdown)) {
    const block = body.blocks?.[dim];
    if (block === undefined) patch[`${key}Error`] = `The response carried no ${dim} breakdown.`;
    else if (isDimensionError(block)) patch[`${key}Error`] = block.error.message;
    else {
      patch[key] = block;
      patch[`${key}Error`] = null;
    }
  }
  return patch;
}

/** The whole request failed: every bar list says so, in the store's words. */
export function breakdownFailure(error: ApiError): BreakdownPatch {
  const text = error.code === 'unavailable' ? 'The admin is not responding.' : error.message;
  return { byDimensionError: text, byHorizonError: text, byDirectionError: text, byDowError: text };
}
```

- [ ] **Step 5: Run the helper spec**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics-breakdowns.spec.ts`
Expected: PASS (8 tests).

- [ ] **Step 6: Write the failing client test, then the method**

In `frontend/src/app/api/api-client.spec.ts`, after the `'by-dimension and heat-grid carry the same scope'` test:

```ts
  it('asks for several dimensions in one by-dimension request (v249)', () => {
    let body: unknown;
    api.analyticsByDimensions(['strategy', 'horizon', 'direction', 'dow'], { direction: 'bearish' })
      .subscribe((value) => { body = value; });
    const req = http.expectOne((r) => r.url.endsWith('/analytics/by-dimension'));
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('dims')).toBe('strategy,horizon,direction,dow');
    expect(req.request.params.has('dim')).toBe(false);
    expect(req.request.params.get('direction')).toBe('bearish');
    req.flush({ blocks: {} });
    expect(body).toEqual({ blocks: {} });
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/api-client.spec.ts`
Expected: FAIL — `api.analyticsByDimensions is not a function`.

In `frontend/src/app/api/api-client.ts` add `AnalyticsByDimensions,` to the `from './models'` import list (next to `AnalyticsByDimension`), and directly after the `analyticsByDimension` method:

```ts
  /** v249 -- several dimensions in one request; one block per dimension. */
  analyticsByDimensions(dims: readonly string[], scope?: Partial<BookScope> | null): Observable<AnalyticsByDimensions> {
    const params = scopeParams(scope, { dims: dims.join(',') });
    return this.http.get<AnalyticsByDimensions>(`${this.base}/analytics/by-dimension`, { params });
  }
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/api-client.spec.ts`
Expected: PASS.

- [ ] **Step 7: Rewrite the store's Attribution tests**

In `frontend/src/app/stores/analytics.store.spec.ts` add, next to the other imports:

```ts
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { firstValueFrom } from 'rxjs';
```

(skip any of these already imported). Inside `describe('AnalyticsStore', …)`, after `const HEAT_GRID = {…};`, add:

```ts
  /** v249: Attribution's one breakdown request. */
  const breakdownsRequest = () =>
    backend.expectOne((req) => req.url === '/api/v1/analytics/by-dimension' && req.params.has('dims'));
  const BLOCKS = {
    strategy: BY_DIMENSION, horizon: { ...BY_DIMENSION, n: 40 },
    direction: { ...BY_DIMENSION, n: 41 }, dow: { ...BY_DIMENSION, n: 42 },
  };
```

Replace the whole test `'fetches the breakdown, heat grid, registry and record for Attribution'` with:

```ts
  it('fetches the four bar lists in one request, then the heat grid, registry and record for Attribution', () => {
    tick();
    respondOverview();

    store.setTab('attribution');
    tick();
    const breakdowns = breakdownsRequest();
    // v249: one request -- the dimension the store is grouped by, then the
    // fixed horizon/direction/day-of-week lists.
    expect(breakdowns.request.params.get('dims')).toBe('strategy,horizon,direction,dow');
    expect(breakdowns.request.params.has('dim')).toBe(false);
    breakdowns.flush({ blocks: BLOCKS });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);

    expect(store.heatGrid()?.cols).toEqual(['2w', '4w']);
    expect(store.byDimension()?.n).toBe(34);
    expect(store.byHorizon()?.n).toBe(40);
    expect(store.byDirection()?.n).toBe(41);
    expect(store.byDow()?.n).toBe(42);
    backend.verify();
  });
```

In `'refetches only the breakdown when its dimension changes'`, replace the lines from `const byDim = (dim: string) =>` through `byDim('dow').flush(BY_DIMENSION);` with:

```ts
    breakdownsRequest().flush({ blocks: BLOCKS });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    const byDim = (dim: string) =>
      backend.expectOne((req) => req.url === '/api/v1/analytics/by-dimension' && req.params.get('dim') === dim);
```

(the rest of that test stays: a regroup still sends one `?dim=` request).

Then add after that test:

```ts
  it("shows a failed dimension as that bar list's own error, never as an empty list (v249)", () => {
    tick();
    respondOverview();
    store.setTab('attribution');
    tick();
    breakdownsRequest().flush({ blocks: {
      ...BLOCKS, direction: { error: { code: 'dimension_failed', message: 'KeyError: direction' } },
    } });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    expect(store.byDirectionError()).toBe('KeyError: direction');
    expect(store.byDirection()).toBeNull();
    expect(store.byHorizon()?.n).toBe(40);
    expect(store.byHorizonError()).toBeNull();
    backend.verify();
  });

  it('fails all four bar lists when the breakdown request fails, and the neighbours still land (v249)', () => {
    tick();
    respondOverview();
    store.setTab('attribution');
    tick();
    breakdownsRequest().flush({ error: { code: 'dimension_failed', message: 'every dimension failed' } },
      { status: 500, statusText: 'Server Error' });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    for (const error of [store.byDimensionError(), store.byHorizonError(), store.byDirectionError(), store.byDowError()]) {
      expect(error).not.toBeNull();
    }
    expect(store.heatGrid()?.cols).toEqual(['2w', '4w']);
    backend.verify();
  });

  it('resolves Attribution on the one breakdown request, collapsing a grouped fixed dimension (v249)', async () => {
    tick();
    respondOverview();
    patchState(unprotected(store), { breakdown: 'dow' });
    const done = firstValueFrom(store.resolveTab('attribution'), { defaultValue: undefined });
    const breakdowns = breakdownsRequest();
    expect(breakdowns.request.params.get('dims')).toBe('dow,horizon,direction');
    breakdowns.flush({ blocks: { dow: { ...BY_DIMENSION, n: 42 }, horizon: BY_DIMENSION, direction: BY_DIMENSION } });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    await done;
    expect(store.loading()).toBe(false);
    expect(store.byDimension()?.n).toBe(42);
    expect(store.byDow()?.n).toBe(42);
    backend.verify();
  });
```

- [ ] **Step 8: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics.store.spec.ts`
Expected: FAIL — `Expected one matching request … found none` for the `dims` request (the store still sends four `?dim=` requests).

- [ ] **Step 9: Route the store's Attribution loads through the one request**

In `frontend/src/app/stores/analytics.store.ts` add below `import { CancelsStore } from './cancels.store';`:

```ts
import { attributionDims, breakdownFailure, breakdownPatch } from './analytics-breakdowns';
```

Replace `const loadAttribution = (): void => { … };` (`:796-806`, the seven `fetchPanel` lines) with:

```ts
    /** v249: the four Attribution bar lists in one `dims=` request; each
     *  block lands in its own panel, a failed block as that panel's error. */
    const loadBreakdowns = (): void => {
      const breakdown = store.breakdown();
      api.analyticsByDimensions(attributionDims(breakdown), s()).subscribe({
        next: (body) => patchState(store, breakdownPatch(body, breakdown)),
        error: (error: ApiError) => patchState(store, breakdownFailure(error)),
      });
    };
    const loadAttribution = (): void => {
      loadBreakdowns();
      fetchPanel(api.analyticsHeatGrid(s()), 'heatGrid', 'heatGridError');
      fetchPanel(api.analyticsStrategies(s()), 'strategies', 'strategiesError');
      fetchPanel(api.analyticsPerformance(s()), 'performance', 'performanceError');
    };
```

Replace `const resolveAttribution = (): Observable<void> => resolveOne(…);` (`:961-969`) with:

```ts
    /** The breakdown request is the tab's headline (v249: one `dims=` call
     *  where there were four); the rest start alongside it. */
    const resolveAttribution = (): Observable<void> => {
      const breakdown = store.breakdown();
      return routeRequest(api.analyticsByDimensions(attributionDims(breakdown), s()), {
        start: () => {
          patchState(store, { loading: true });
          fetchPanel(api.analyticsHeatGrid(s()), 'heatGrid', 'heatGridError');
          fetchPanel(api.analyticsStrategies(s()), 'strategies', 'strategiesError');
          fetchPanel(api.analyticsPerformance(s()), 'performance', 'performanceError');
        },
        next: (body) => patchState(store, { ...breakdownPatch(body, breakdown), loading: false, error: null }),
        error: (error: ApiError) => { fail(error); patchState(store, breakdownFailure(error)); },
      });
    };
```

Leave `reload(...)` and `setBreakdown` on `api.analyticsByDimension`. If TypeScript rejects a `patchState(store, breakdownPatch(...))` call, cast as the neighbouring `fetchPanel` does (`as never`), nothing wider.

- [ ] **Step 10: Run every touched spec and lint**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics.store.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics-breakdowns.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/attribution.spec.ts`
Expected: PASS (unchanged).

Run: `git grep -c "analyticsByDimension('dow'" -- frontend/src/app/stores/analytics.store.ts`
Expected: `1` (only `reload(...)`'s entry).

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 11: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/api/api-client.spec.ts frontend/src/app/stores/analytics-breakdowns.ts frontend/src/app/stores/analytics-breakdowns.spec.ts
git commit -m "feat(ui): v249 analyticsByDimensions client, dims= envelope models and breakdown patch helpers"
git add frontend/src/app/stores/analytics.store.ts frontend/src/app/stores/analytics.store.spec.ts
git commit -m "feat(ui): v249 Attribution makes one dims= breakdown request; a failed block is that panel's error"
```

### Task V249-12: Analytics: one performance request across Overview/Attribution/Execution/Edge inside 60 s; per-panel skeletons on every tab while loading

**Model:** sonnet — two new spec files driving existing services, plus mechanical template branches in four tab files.

**Files:**
- Create: `frontend/src/app/stores/analytics.page-memory.spec.ts`
- Create: `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`, `tabs/attribution.ts`, `tabs/execution.ts`, `tabs/edge.ts` (template branches + the `Async` import; none of them renders a skeleton today)
- Modify: `frontend/src/app/workspaces/analytics/tabs/edge.spec.ts`, `tabs/execution.spec.ts` (store stubs gain the error signals the new branches read)

**Interfaces:**
- Consumes (V249-5/5b/6/7): `PageLoader.open(page, load)`, `PageMemoryService.markStale(event)`, `PAGE_MEMORY_TTL_MS`, `pageMemoryInterceptor`, `SHARED_READS` (performance keyed by request URL, served only inside a page scope). (V249-11): Attribution's one `dims=` request. Existing: `AnalyticsStore.resolveTab(tab)`, `hydrate(scope)`, `reload('performance')`; `Async` (`sb-async`, `F/ui/async.ts`).
- Produces: none.

What this task establishes (spec § 2 "held at store level and reused by every tab", § 7 "Loading and checks"):

- **No new production code for the shared read**: V249-6 already answers a `/analytics/performance` GET from the shared entry inside any page scope, and every tab's resolver issues it inside `startRoute`'s scope. This task proves it end to end: four tab URLs (four page keys) inside 60 s cost one performance request; 60 s later, an `analytics` event, or another scope each cost a new one; `reload('performance')` (the snapshot follower, outside any scope) always reaches the network.
- **Skeletons**: today a still-loading panel draws empty charts, and Overview's Equity panel says "No closed trades in this scope" (a measured-zero claim) before the curve has arrived. Each panel of the four performance tabs now shows an `sb-async` skeleton (class `pending`) while its payload is `null` and it has no error; the branch disappears as soon as data or an error lands, so a loaded panel's DOM is unchanged. The other five tabs (Pipeline, Tuning, Partials, Cancels, Benchmark) do not read `/analytics/performance` and are out of this task (Cancels already uses `sb-async`).

The skeleton element, used verbatim at every site below (`shape="tiles"` for the KPI strip only):

```html
<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />
```

- [ ] **Step 1: Write the shared-read spec**

Create `frontend/src/app/stores/analytics.page-memory.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { computed, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EventName, EventStream } from '../api/event-stream';
import { errorInterceptor, freshInterceptor } from '../api/interceptors';
import { PageLoader } from '../routing/page-loader.service';
import { pageMemoryInterceptor } from '../routing/page-memory.interceptor';
import { PAGE_MEMORY_TTL_MS, PageMemoryService } from '../routing/page-memory.service';
import { AnalyticsStore, AnalyticsTab } from './analytics.store';
import { LiveValuesStore } from './live-values.store';

const PERF = '/api/v1/analytics/performance';
const T0 = Date.parse('2026-11-26T15:00:00Z');
const STALE_ON = (event: EventName): boolean => event === 'analytics';

describe('Analytics reads /analytics/performance once per scope across its tabs (v249)', () => {
  let store: InstanceType<typeof AnalyticsStore>;
  let backend: HttpTestingController;
  let loader: PageLoader;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(T0);
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([errorInterceptor, freshInterceptor, pageMemoryInterceptor])),
      provideHttpClientTesting(),
      // Live stream; V249-14 makes PageMemoryService read `state` and `reconnects`.
      { provide: EventStream, useValue: {
        changes: () => signal(0).asReadonly(), state: signal('live'), raised: new Subject<EventName>(),
        reconnects: new Subject<void>(), pollInterest: () => () => undefined,
      } },
      { provide: LiveValuesStore, useValue: {
        snaps: signal({}), status: signal(null), snapshot: () => computed(() => null),
        quote: () => signal(null), requestRefresh: vi.fn(),
      } },
      AnalyticsStore,
    ] });
    store = TestBed.inject(AnalyticsStore);
    backend = TestBed.inject(HttpTestingController);
    loader = TestBed.inject(PageLoader);
  });

  afterEach(() => vi.useRealTimers());

  /** Open a tab the way `startRoute` does: its own page key, through PageLoader. */
  const openTab = (tab: AnalyticsTab, query = ''): void => {
    loader.open({ key: `/insights/analytics?tab=${tab}${query}`, staleOn: STALE_ON }, () => store.resolveTab(tab)).subscribe();
  };
  /** Answer every open request; return how many were performance reads. */
  const settle = (): number => {
    const open = backend.match(() => true);
    for (const req of open) {
      const url = req.request.url;
      req.flush(url === PERF ? { n: 34 } : url.endsWith('/by-dimension') ? { blocks: {} } : {});
    }
    return open.filter((req) => req.request.url === PERF).length;
  };

  it('Overview, Attribution, Execution and Edge inside 60 s cost one performance request', () => {
    openTab('overview');
    expect(settle()).toBe(1);
    for (const tab of ['attribution', 'execution', 'edge'] as const) {
      openTab(tab);
      expect(settle()).toBe(0);
      expect(store.performance()?.n).toBe(34);
    }
  });

  it('reads it again once the shared entry is 60 s old', () => {
    openTab('overview');
    settle();
    vi.setSystemTime(T0 + PAGE_MEMORY_TTL_MS);
    openTab('edge');
    expect(settle()).toBe(1);
  });

  it('reads it again after an analytics event', () => {
    openTab('overview');
    settle();
    TestBed.inject(PageMemoryService).markStale('analytics');
    openTab('execution');
    expect(settle()).toBe(1);
  });

  it('reads it again for another scope: the shared key is the request URL', () => {
    openTab('overview');
    settle();
    store.hydrate({ ledger: 'both' });
    openTab('edge', '&ledger=both');
    expect(settle()).toBe(1);
  });

  it("never answers the snapshot follower's reload from memory", () => {
    openTab('overview');
    settle();
    store.reload('performance');
    expect(backend.match((req) => req.url === PERF)).toHaveLength(1);
  });
});
```

- [ ] **Step 2: Run it**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics.page-memory.spec.ts`
Expected: PASS (5 tests) on top of V249-6/V249-7/V249-11. A failure here is a defect in those tasks' shared-read path (scope not set while a resolver's `start` issues its side requests, or the shared key not the full `urlWithParams`): fix it there, never by special-casing Analytics.

- [ ] **Step 3: Write the failing skeleton spec**

Create `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { AnalyticsStore, AnalyticsTab } from '../../stores/analytics.store';
import { ConnectionStore } from '../../stores/connection.store';
import { SessionStore } from '../../stores/session.store';
import { Analytics } from './analytics';

/** Panels of each performance tab that wait on a payload (v249 § 7). */
const PANELS: Record<'overview' | 'attribution' | 'execution' | 'edge', number> = {
  overview: 5, attribution: 8, execution: 5, edge: 4,
};
const ERRORS = [
  'performanceError', 'equityCurveError', 'strategiesError', 'byDimensionError', 'heatGridError',
  'byHorizonError', 'byDirectionError', 'byDowError', 'exitQualityError', 'journalError', 'calibrationError',
] as const;

describe('Analytics tabs show per-panel skeletons while loading (v249)', () => {
  let fixture: ComponentFixture<Analytics>;
  let store: InstanceType<typeof AnalyticsStore>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: ConnectionStore, useValue: { currency: signal('$') } },
      AnalyticsStore,
    ] });
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'admin', role: 'admin' });
    store = TestBed.inject(AnalyticsStore);
    fixture = TestBed.createComponent(Analytics);
  });

  const open = (tab: AnalyticsTab): HTMLElement => {
    store.setTab(tab, false);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  };

  for (const [tab, panels] of Object.entries(PANELS) as [AnalyticsTab, number][]) {
    it(`${tab}: every waiting panel shows a skeleton, never an empty chart or a measured-zero claim`, () => {
      const el = open(tab);
      expect(el.querySelectorAll(`sb-${tab}-tab sb-async.pending .skeleton`)).toHaveLength(panels);
      // Edge's two tables keep their own empty state; no panel may claim a measured zero.
      expect(el.querySelector(`sb-${tab}-tab sb-empty-state[reason="measured-zero"]`)).toBeNull();
    });

    it(`${tab}: a failed payload replaces its skeleton with the panel's own state`, () => {
      patchState(unprotected(store), Object.fromEntries(ERRORS.map((key) => [key, 'The admin is not responding.'])));
      const el = open(tab);
      expect(el.querySelectorAll(`sb-${tab}-tab sb-async.pending`)).toHaveLength(0);
    });
  }
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/analytics.loading.spec.ts`
Expected: FAIL — `expected [] to have a length of 5` (no tab renders `sb-async.pending`), and Overview's measured-zero empty state is found.

- [ ] **Step 4: Overview — five skeleton branches**

In `frontend/src/app/workspaces/analytics/tabs/overview.ts` add `import { Async } from '../../../ui/async';` to the imports and `Async` to the component's `imports` array, then in the template:

1. Wrap the KPI strip (`<sb-stat-strip class="kpis">@for (tile of kpiTiles(); …) { … }</sb-stat-strip>`):

```html
    @if (store.performance() === null && !store.performanceError()) {
      <sb-async class="pending" [loading]="true" shape="tiles" emptyReason="no-data-yet" emptyTitle="Loading" />
    } @else {
      <sb-stat-strip class="kpis">…</sb-stat-strip>
    }
```

(the `@else` holds the existing strip element exactly as it is today).

2. Equity: replace `} @else if (!points().length) {` with:

```html
        } @else if (store.equityCurve() === null) {
          <sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />
        } @else if (!points().length) {
```

3. Outcome: the `} @else {` right after `<sb-panel-error [message]="error" (retry)="store.reload('performance')" />` becomes:

```html
        } @else if (store.performance() === null) {
          <sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />
        } @else {
```

4. R distribution: replace `<sb-histogram [bins]="rBins()" [isNegative]="negativeBin" />` with:

```html
        @if (store.performance() === null && !store.performanceError()) {
          <sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />
        } @else {
          <sb-histogram [bins]="rBins()" [isNegative]="negativeBin" />
        }
```

5. By month: replace `<sb-bar-list [rows]="monthBars()" mode="signed" [format]="monthFormat" />` the same way (same condition, the bar list in the `@else`).

- [ ] **Step 5: Attribution — eight `@else if` branches**

In `frontend/src/app/workspaces/analytics/tabs/attribution.ts` add `import { Async } from '../../../ui/async';` and `Async` to `imports`. Each panel already reads `@if (store.<K>Error(); as error) { <sb-panel-error … (retry)="store.reload('<K>')" /> } @else { … }`. Change the `} @else {` that follows each `(retry)="store.reload('<K>')" />` to:

```html
        } @else if (store.<K>() === null) {
          <sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />
        } @else {
```

with `<K>` = `strategies` (Contribution), `byDimension` (vs sample size), `heatGrid` (Strategy x horizon), `byHorizon`, `byDirection`, `byDow`, `performance` (By month), and `byDimension` again for the breakdown table at the bottom (use `shape="table"` there). Eight sites; `store.<K>()` is the panel's own payload, so the error branch still wins whenever it is set.

- [ ] **Step 6: Execution and Edge — wrap the bodies**

In `frontend/src/app/workspaces/analytics/tabs/execution.ts` add the `Async` import and `Async` to `imports`. Let `W(X, body)` stand for `@if (store.X() === null && !store.XError()) {<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />} @else {body}`; write it out literally at each site:

- Verdict: `<dl class="verdict">…</dl>` → `W(exitQuality, <dl class="verdict">…</dl>)`.
- Exit reasons: `}@else{<sb-share-bar label="Exit reasons" [segments]="exitReasonSegments()" />}` → `}@else if(store.exitQuality()===null){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" />}@else{<sb-share-bar label="Exit reasons" [segments]="exitReasonSegments()" />}`.
- Hold time: `<sb-strip-plot [groups]="holdGroups()" unit="d" />` → `W(exitQuality, …)`.
- Exit efficiency: `<sb-histogram [bins]="efficiencyBins()" />@if (efficiencyCaption(); as caption) {…}` → `W(exitQuality, …)` around both.
- Journal: `@for(line of journal()?.digest ?? [];track line){…}` → `W(journal, …)`.

In `frontend/src/app/workspaces/analytics/tabs/edge.ts` add the import and `Async` to `imports`; wrap with the same `W(…)` form: Rolling win rate's `<sb-line-chart [series]="rollingWr()" …/>` and Rolling ExpR's `<sb-line-chart [series]="rollingExpR()" …/>` with `performance`, `<sb-small-multiples …/>` with `strategies`, the calibration `<sb-histogram [bins]="decileBins()"/>` with `calibration`. Live loss watch and Win-rate drift keep their tables (each has its own `emptyState`).

- [ ] **Step 7: Give the tab stubs the error signals the branches read**

`frontend/src/app/workspaces/analytics/tabs/edge.spec.ts`, in the stub's base object after `calibration: signal({ deciles: [] }),`:

```ts
    performanceError: signal(null), strategiesError: signal(null), calibrationError: signal(null),
```

`frontend/src/app/workspaces/analytics/tabs/execution.spec.ts`, in the `AnalyticsStore` `useValue` object after `journal: signal({ digest: ['Wait for the retest.'] }),`:

```ts
journalError: signal(null),
```

- [ ] **Step 8: Run the specs and lint**

Run each:

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/analytics.loading.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/attribution.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/execution.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/edge.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/analytics.spec.ts
npm --prefix frontend run lint
```

Expected: all PASS, no lint errors. `attribution.spec.ts`'s stub has `performance: signal(null)`, so its By month panel now draws the skeleton: a test there that expected the month bar list passes `performance: signal({ calendar: [] })` in its own `render({...})` override (the panel's payload arrived, empty), never by removing the branch.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/stores/analytics.page-memory.spec.ts
git commit -m "test(ui): v249 Analytics reads performance once per scope across Overview/Attribution/Execution/Edge"
git add frontend/src/app/workspaces/analytics/analytics.loading.spec.ts frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/attribution.ts frontend/src/app/workspaces/analytics/tabs/execution.ts frontend/src/app/workspaces/analytics/tabs/edge.ts frontend/src/app/workspaces/analytics/tabs/edge.spec.ts frontend/src/app/workspaces/analytics/tabs/execution.spec.ts frontend/src/app/workspaces/analytics/tabs/attribution.spec.ts
git commit -m "feat(ui): v249 per-panel skeletons on the four performance tabs while their payloads load"
```

### Task V249-13: Degraded poller: `pollInterest` registry, 15 s → 60 s back-off with outage clock, `reconnects` stream

**Model:** sonnet — one service's timer logic under fake timers; the rules are fully pinned by the index constants.

**Files:**
- Modify: `frontend/src/app/api/event-stream.ts` (constants `:38-39`, fields `:99-111`, `resync` listener `:164-167`, `disconnect` `:177-189`, `markLive` `:243-259`, `degrade` / `startPolling` / `stopPolling` `:279-308`, class doc "Degraded mode" paragraph `:86-90`)
- Modify: `frontend/src/app/api/event-stream.spec.ts` (import line `:5`; the polling-fallback tests `:223-280`; `:343-351`; `:421-468`)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces (index ledger, final): `export const POLL_FAST_MS = 15_000`, `POLL_SLOW_MS = 60_000`, `POLL_FAST_WINDOW_MS = 120_000` (`POLL_INTERVAL_MS` removed); `EventStream.pollInterest(accepts: (event: EventName) => boolean): () => void`; `EventStream.reconnects: Observable<void>` (one emission per `resync` frame, before that frame's bumps). V249-14 registers the current route's `refreshOn` and `DASHBOARD_STALE_ON` as interests and clears page memory on `reconnects`.

Rules (spec § 5, § 7 "Poller state"; index Global Constraints "Degraded polling"):

- While degraded, a poll tick bumps only the events some registered `pollInterest` accepts (nothing registered → nothing bumped) and still nulls the scan payload. The live stream path (`receive`, `resync`'s `bumpAll`) is untouched: every counter still moves on a real frame.
- Delay: `POLL_FAST_MS` while `now - degradedAt < POLL_FAST_WINDOW_MS`, else `POLL_SLOW_MS`, chosen as each tick is scheduled (a `setTimeout` chain). `degradedAt` is set on the first degrade of an outage (a failed recovery attempt re-degrading keeps it), cleared by `markLive` and `disconnect`; registering or dropping interests (a route change) never touches it.
- Hidden tab: the tick skips its bumps and reschedules; the visibility catch-up bumps the polled events once. The 30 s recovery attempt is unchanged.
- `reconnects` emits once per `resync` frame (not `ping`, not event frames), after `markLive` and before `bumpAll`, so a cache cleared on it is already empty when the bumps make stores refetch.

- [ ] **Step 1: Rewrite the polling tests**

In `frontend/src/app/api/event-stream.spec.ts` change the import to:

```ts
import { EVENT_NAMES, EventName, EventStream, POLL_FAST_MS, POLL_FAST_WINDOW_MS, POLL_SLOW_MS } from './event-stream';
```

Replace the two tests `'polls every five seconds once degraded'` and `'polls every event type, so no workspace is left stale'` with:

```ts
  it('names the back-off: 15 s for two minutes, then 60 s (v249)', () => {
    expect([POLL_FAST_MS, POLL_SLOW_MS, POLL_FAST_WINDOW_MS]).toEqual([15_000, 60_000, 120_000]);
  });

  it('polls every 15 s for the first two minutes of an outage, then every 60 s', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS - 1);
    expect(trades()).toBe(0);
    vi.advanceTimersByTime(1);
    expect(trades()).toBe(1);
    vi.advanceTimersByTime(POLL_FAST_WINDOW_MS - POLL_FAST_MS);
    expect(trades()).toBe(8); // ticks at 15, 30, … 120 s
    vi.advanceTimersByTime(POLL_SLOW_MS - 1);
    expect(trades()).toBe(8);
    vi.advanceTimersByTime(1);
    expect(trades()).toBe(9);
  });

  it('bumps only the events some registered interest accepts', () => {
    const counters = new Map(EVENT_NAMES.map((name) => [name, stream.changes(name)]));
    const raised: EventName[] = [];
    stream.raised.subscribe((name) => raised.push(name));
    stream.pollInterest((event) => event === 'trades');
    stream.pollInterest((event) => event === 'account');
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS);
    for (const [name, counter] of counters) expect(counter()).toBe(name === 'trades' || name === 'account' ? 1 : 0);
    expect(raised.sort()).toEqual(['account', 'trades']);
  });

  it('polls nothing once the last interest is dropped', () => {
    const trades = stream.changes('trades');
    const stop = stream.pollInterest((event) => event === 'trades');
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(1);
    stop();
    vi.advanceTimersByTime(POLL_FAST_MS * 2);
    expect(trades()).toBe(1);
  });

  it('keeps the outage clock across a route change', () => {
    const risk = stream.changes('risk');
    const stopTrades = stream.pollInterest((event) => event === 'trades');
    degradeNow();
    vi.advanceTimersByTime(100_000);
    stopTrades();
    stream.pollInterest((event) => event === 'risk');
    vi.advanceTimersByTime(20_000);
    expect(risk()).toBe(2); // the 105 s and 120 s ticks
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(risk()).toBe(2); // the next tick is at 180 s, not 135 s
  });

  it('keeps the outage clock when a recovery attempt fails again', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    degradeNow();
    vi.advanceTimersByTime(30_000); // the recovery attempt opens a second source
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_WINDOW_MS - 30_000);
    expect(trades()).toBe(8);
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(8);
  });

  it('clears the clock on recovery, so a second outage starts a fresh 15 s window', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    degradeNow();
    vi.advanceTimersByTime(150_000);
    FakeEventSource.latest().emit('resync');
    expect(stream.state()).toBe('live');
    const afterRecovery = trades();
    vi.advanceTimersByTime(POLL_SLOW_MS);
    expect(trades()).toBe(afterRecovery);
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(afterRecovery + 1);
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(afterRecovery + 2);
  });

  it('emits reconnects once per resync frame, before its bumps (v249)', () => {
    const order: string[] = [];
    stream.reconnects.subscribe(() => order.push('reconnect'));
    stream.raised.subscribe((name) => order.push(name));
    const source = FakeEventSource.latest();
    source.emit('resync');
    expect(order[0]).toBe('reconnect');
    expect(order).toHaveLength(1 + EVENT_NAMES.length);
    source.emit('trades');
    source.emit('ping');
    source.emit('resync');
    expect(order.filter((entry) => entry === 'reconnect')).toHaveLength(2);
  });
```

In `'stops polling when the stream comes back'` add `stream.pollInterest(() => true);` as the first line and change `vi.advanceTimersByTime(POLL_INTERVAL_MS * 3);` to `vi.advanceTimersByTime(POLL_SLOW_MS * 3);`.

Replace the scan-payload test `'is cleared on degrade, and a 5 s poll tick never brings it back'` with:

```ts
  it('is cleared on degrade, and a poll tick never brings it back', () => {
    stream.pollInterest(() => true);
    const scan = stream.changes('scan');
    scanFrame(1);
    degradeNow();
    expect(stream.payload('scan')()).toBeNull();
    vi.advanceTimersByTime(POLL_FAST_MS * 2);
    expect(scan()).toBe(3); // the frame, then two poll ticks
    expect(stream.payload('scan')()).toBeNull();
  });
```

In `'defers a pending fallback refresh while hidden until the tab returns'` add `stream.pollInterest(() => true);` as the first line and change `POLL_INTERVAL_MS * 2` to `POLL_FAST_MS * 2`. In `'does not poll while the document is hidden, and catches up once on return'` add the same first line and change `POLL_INTERVAL_MS * 3` to `POLL_FAST_MS * 3`. In `'closes everything on disconnect'` add the same first line and change `POLL_INTERVAL_MS * 3 + 60_000` to `POLL_SLOW_MS * 3`.

`degradeNow` is the existing helper declared beside the scan-payload tests; every `it` body runs after the `describe` body, so the polling tests can call it.

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/event-stream.spec.ts`
Expected: FAIL — `POLL_FAST_MS` is not exported; `stream.pollInterest is not a function`; `stream.reconnects` is undefined.

- [ ] **Step 3: Replace the constant**

In `frontend/src/app/api/event-stream.ts` replace

```ts
/** The interval the old Jinja UI polled at, and what this falls back to. */
export const POLL_INTERVAL_MS = 5_000;
```

with

```ts
/** Degraded polling (v249 § 5): every 15 s for the first two minutes of an
 *  outage, then every 60 s until the stream is back. A time-based back-off
 *  needs no change signal from the server. */
export const POLL_FAST_MS = 15_000;
export const POLL_SLOW_MS = 60_000;
export const POLL_FAST_WINDOW_MS = 120_000;
```

- [ ] **Step 4: Fields, `pollInterest`, `reconnects`**

Replace `private pollTimer: ReturnType<typeof setInterval> | null = null;` with:

```ts
  private pollTimer: ReturnType<typeof setTimeout> | null = null;
  /** When this outage began; null while live. A route change never resets it. */
  private degradedAt: number | null = null;
  /** What the pages on screen listen to (v249): the poller bumps only these. */
  private readonly interests = new Set<(event: EventName) => boolean>();
  private readonly reconnectsSubject = new Subject<void>();
  /** One emission per `resync` frame, before its bumps (v249: page memory empties here). */
  readonly reconnects = this.reconnectsSubject.asObservable();
```

Add as the first public method after `payload(…)`:

```ts
  /**
   * Register what a page listens to while the stream is degraded (v249 § 5).
   * A poll tick bumps only events some registered interest accepts; with
   * none registered nothing is polled. Live frames are unaffected. Returns
   * the unregister function.
   */
  pollInterest(accepts: (event: EventName) => boolean): () => void {
    const entry = (event: EventName): boolean => accepts(event);
    this.interests.add(entry);
    return () => { this.interests.delete(entry); };
  }
```

In `connect()` change the `resync` listener body to:

```ts
    source.addEventListener('resync', (event) => {
      this.markLive(event as MessageEvent);
      this.reconnectsSubject.next();
      this.bumpAll();
    });
```

In `disconnect()` add `this.degradedAt = null;` after `this.stopPolling();`. In `markLive()` add `this.degradedAt = null;` after `this.stopPolling();`.

- [ ] **Step 5: The back-off**

Replace `degrade()`, `startPolling()` and `stopPolling()` with:

```ts
  private degrade(): void {
    this.state.set('degraded');
    this.scanPayload.set(null);
    this.source?.close();
    this.source = null;
    // A failed recovery attempt degrades again inside the same outage.
    if (this.degradedAt === null) this.degradedAt = Date.now();
    this.startPolling();
    this.startRecovery();
  }

  private startPolling(): void {
    if (this.pollTimer !== null) return;
    this.schedulePoll();
    if (!this.visibilityBound && typeof document !== 'undefined') {
      this.visibilityBound = true;
      // One catch-up refetch when the tab is looked at again.
      document.addEventListener('visibilitychange', () => {
        if (!document.hidden && this.pollTimer !== null) this.bumpPolled();
      });
    }
  }

  /** One tick at a time, so each delay is read off the outage clock. */
  private schedulePoll(): void {
    this.pollTimer = setTimeout(() => {
      // A tab nobody is looking at must not cost the server a refetch (v132).
      if (typeof document === 'undefined' || !document.hidden) this.bumpPolled();
      if (this.pollTimer !== null) this.schedulePoll();
    }, this.pollDelay());
  }

  private pollDelay(): number {
    const elapsed = Date.now() - (this.degradedAt ?? Date.now());
    return elapsed < POLL_FAST_WINDOW_MS ? POLL_FAST_MS : POLL_SLOW_MS;
  }

  /** A poll tick: only what some page listens to (v249). */
  private bumpPolled(): void {
    this.scanPayload.set(null);
    for (const name of EVENT_NAMES) {
      if (this.polled(name)) this.bump(name);
    }
  }

  private polled(name: EventName): boolean {
    for (const accepts of this.interests) {
      if (accepts(name)) return true;
    }
    return false;
  }

  private stopPolling(): void {
    if (this.pollTimer === null) return;
    clearTimeout(this.pollTimer);
    this.pollTimer = null;
  }
```

`bumpAll()` stays for `resync`. `release()` keeps its `this.pollTimer !== null && document.hidden` guard unchanged (the handle is non-null for the whole outage).

- [ ] **Step 6: Update the class doc**

Replace the `**Degraded mode is invisible to subscribers.**` paragraph with:

```ts
 * **Degraded mode polls what the page on screen listens to (v249).** When
 * the stream fails, a timer bumps the counters instead -- every 15 s for the
 * first two minutes of the outage, then every 60 s -- but only for events a
 * registered {@link pollInterest} accepts (the current route's `refreshOn`,
 * the Dashboard's events). A store still never asks which mode it is in;
 * shell-level counters nobody registered simply wait for the stream.
```

- [ ] **Step 7: Run the spec, check the old name is gone, lint**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/event-stream.spec.ts`
Expected: PASS.

Run: `git grep -n "POLL_INTERVAL_MS" -- frontend/src`
Expected: no output.

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/api/event-stream.ts frontend/src/app/api/event-stream.spec.ts
git commit -m "feat(ui): v249 degraded poller -- pollInterest registry, 15 s to 60 s back-off on an outage clock, reconnects stream"
```

