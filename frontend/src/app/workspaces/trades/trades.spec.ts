import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ApplicationRef, Component, provideZonelessChangeDetection, signal, Provider, TemplateRef } from '@angular/core';
import { By } from '@angular/platform-browser';
import { provideRouter, Router, RouterOutlet, withComponentInputBinding } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import { TradeRow } from '../../api/models';
import { ConnectionStore } from '../../stores/connection.store';
import { RouteTitleService } from '../../routing/route-title.service';
import { routeHeading } from '../../testing/route-heading';
import { provideRouteFocus } from '../../shell/route-focus';
import { PreferencesStore } from '../../stores/preferences.store';
import { TradesStore } from '../../stores/trades.store';
import { ATTENTION_STORAGE, AttentionService } from '../../ui/attention/attention.service';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { LiveValuesStore } from '../../stores/live-values.store';
import { isInline } from '../../ui/priority';
import { ToolbarControl } from '../../ui/toolbar';
import { ViewportService } from '../../ui/breakpoints';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { ColumnPickerComponent as ColumnPicker } from '../../ui/column-picker';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { compactKeys, drawerKeys, openRowDrawer, phoneViewport } from '../../ui/data-table/testing/reachability';
import { CLOSED_WINDOW_INVALID } from './closed-window';
import { LEG_HINT_TEXT } from './leg-label';
import { numText } from './trades.columns';
import { partialOpenTitle } from '../../ui/status-cell';
import { fxMissingText } from '../analytics/scope-bar';
import { ROW_COUNT_NOTE, EXPORT_HINT, Trades, TRADES_CONTROLS, TRADES_FILTER_RESET } from './trades';
import { Role } from '../../api/models';
import { SessionStore } from '../../stores/session.store';

let role: Role = 'admin';
/** V253-15: the seen-store. null = a first run (the default, so older tests see their first answer seeded, no cues). */
let seenRaw: string | null = null;
const seenStore = { getItem: () => seenRaw, setItem: (_k: string, v: string) => { seenRaw = v; } };
beforeEach(() => { installMatchMediaPolyfill(); role = 'admin'; seenRaw = null; });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: as === 'admin' ? 'admin' : 'viewer1', role: as,
  });
}

function row(overrides: Partial<TradeRow>): TradeRow {
  return {
    id: 't1', origin: 'plan', status: 'CLOSED', ticker: 'AAPL',
    direction: 'bullish', strategy: null, horizon: null, tier: null, badge: null,
    confidence_level: null, confidence_score: null, quality_score: null,
    entry: 100, stop_loss: 95, target: 110, target2: null,
    banked_fraction: null, banked_exit_price: null, banked_r: null,
    risk_reward: null, shares: 5, open_shares: null, position_value: null,
    current_price: null, current_price_stale: false, exit_price: 110, realized_pnl_amount: 50,
    pnl_pct: 10, r_multiple: 2, held_hours: 1, opened_at: null, closed_at: null,
    has_note: false, today: true, created_at: null, trigger_price: null,
    follow_score: null, progress_pct: null, entry_pct: null, progress_band: null,
    blink_seconds: null, status_label: 'CLOSED', target_is_banked_tp1: false,
    stop_kind: 'risk', bar_kind: 'none', floor_r: null, price_r: null,
    headroom_r: null, distance_to_trigger_r: null, bars_to_expiry: null,
    leg_index: 0, leg_total: 1,
    ...overrides,
  };
}

describe('Trades rowKey', () => {
  it('is unique for two leg-rows sharing one id', () => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideRouter([]),
        provideHttpClient(), provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        TradesStore,
        { provide: ATTENTION_STORAGE, useValue: seenStore },
      ],
    });
    signInAs(role);
    const f = TestBed.createComponent(Trades);
    const rowKey = (f.componentInstance as unknown as { rowKey: (r: TradeRow) => string }).rowKey;
    const a = row({ leg_index: 0, leg_total: 2 });
    const b = row({ leg_index: 1, leg_total: 2 });
    expect(rowKey(a)).not.toBe(rowKey(b));
  });
});

/* -- v85 D32 -- the promoted status/outcome/direction chip lane ---------- */

/** Trades reads only currency() from ConnectionStore and
 *  values()/isLoaded()/update() from PreferencesStore -- stubbed rather than
 *  let their own onInit hooks issue real HTTP requests this spec does not
 *  care about (same convention as dashboard.spec.ts). */
const connectionStub = { currency: signal('$') };
const preferencesStub = {
  values: signal({}),
  isLoaded: signal(true),
  update: () => undefined,
};

/** R6-05's own footer tests supply the store's answer directly rather than
 *  standing up a real HTTP round trip -- `total`/`page`/`perPage` become the
 *  `TradesStore`'s `data` (what `pagination()` is computed from), and
 *  `activeFilterCount` becomes that many throwaway query filters (the
 *  computed counts keys, not their names, so which keys is arbitrary). */
interface FooterFixture {
  total: number;
  page: number;
  perPage: number;
  activeFilterCount?: number;
}

/** Mount Trades directly, with no route matching it. Every route-bound
 *  input (`status`, `outcome`, `direction`, ...) sits at its unset default,
 *  which is what "nothing in the lane is filtered" and "renders the eight
 *  chips" need -- neither reads the URL. Passing `footer` additionally seeds
 *  the store's pagination for the count-footer tests below; every earlier
 *  call site here omits it and is unaffected. */
/** v277 §2.2: the two sb-select modes, stated by the tests that read a select. */
const NATIVE_SELECT: Provider = { provide: ViewportService, useValue: viewportStub('md') };
const LISTBOX_SELECT: Provider = {
  provide: ViewportService,
  useValue: viewportStub('md', { finePointer: true, listboxSelect: true }),
};

function render(footer?: FooterFixture, providers: Provider[] = []): ComponentFixture<Trades> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      TradesStore,
      { provide: ATTENTION_STORAGE, useValue: seenStore },
      { provide: ConnectionStore, useValue: connectionStub },
      { provide: PreferencesStore, useValue: preferencesStub },
      ...providers,
    ],
  });
  signInAs(role);
  const fixture = TestBed.createComponent(Trades);
  fixture.detectChanges();
  if (footer) {
    const filterKeys = ['ticker', 'origin', 'strategy', 'horizon', 'tier', 'badge'] as const;
    const filters: Record<string, string> = {};
    for (let i = 0; i < (footer.activeFilterCount ?? 0); i++) filters[filterKeys[i]] = 'x';

    patchState(unprotected(TestBed.inject(TradesStore)), {
      data: {
        items: footer.total > 0 ? [row({})] : [],
        total: footer.total,
        page: footer.page,
        per_page: footer.perPage,
      },
      query: { page: footer.page, per_page: footer.perPage, ...filters },
    });
    fixture.detectChanges();
  }
  return fixture;
}

/** The `.chip` inside the toolbar's status slot whose text trims to `label`.
 *  v95 C1: the lane used to live inside `sb-control-bar [filters]`; it is
 *  now `sb-toolbar`'s `slot="status"` child, always inline (TRADES_CONTROLS),
 *  so it renders whether or not anything is demoted. */
function chip(fixture: ComponentFixture<Trades>, label: string): HTMLButtonElement {
  const found = Array.from(
    (fixture.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>(
      'sb-toolbar [slot=status] .chip',
    ),
  ).find((el) => el.textContent!.trim() === label);
  if (!found) throw new Error(`no chip labelled "${label}"`);
  return found;
}

describe('Trades — the promoted status/outcome/direction lane', () => {
  it('renders the eight promoted chips in the toolbar', () => {
    const labels = Array.from(
      (render().nativeElement as HTMLElement).querySelectorAll('sb-toolbar [slot=status] .chip'),
    ).map((c) => c.textContent!.trim());
    expect(labels).toEqual(['All', 'Open', 'Closed', 'Pending', 'Win', 'Loss', 'Long', 'Short']);
  });

  it('marks All active when nothing in the lane is filtered', () => {
    const el = render().nativeElement as HTMLElement;
    expect(el.querySelector('.chip')!.classList).toContain('active');
  });

  it('ends the toolbar row with "N active" and Clear all once a filter is on (v277 §2.3)', () => {
    const fixture = render();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-filter-bar')).toBeNull();
    expect(el.querySelector('sb-toolbar > .toolbar-summary')).toBeNull();
    fixture.componentRef.setInput('ticker', 'AAPL');
    fixture.detectChanges();
    fixture.detectChanges();
    const summary = el.querySelector('sb-toolbar > .toolbar-summary')!;
    expect(summary.querySelector('.toolbar-active')!.textContent!.trim()).toBe('1 active');
    expect(summary.querySelector('.toolbar-clear')!.textContent!.trim()).toBe('Clear all');
  });

  /*
   * These two assert on the real `Router.navigate` call rather than on
   * `TradesStore.query()` after the click. That is a deliberate departure
   * from the task brief's own sketch, which seeds `store.query()` directly
   * and expects the click to merge over it -- the same "setQuery already
   * projects to the URL" assumption R6-02 already found false. The real
   * mechanism (confirmed by reading trades.ts:713-748) is: `navigate()`
   * calls `Router.navigate([], { queryParams, queryParamsHandling: 'merge' })`;
   * the router then updates this component's route-bound input SIGNALS
   * (`status`, `outcome`, `direction`, ...) from the resulting URL; and only
   * THEN does the constructor's effect rebuild the whole `TradeQuery` from
   * every one of those signals and call `store.setQuery()`. Observing a
   * click land in `store.query()` would mean standing up a real route, its
   * resolver, and `PreferencesStore.resolve()` -- exercising the router's
   * input-binding feature, not this chip lane -- and it still wouldn't
   * support the brief's 4th test, whose manually-seeded `strategy: 'RSI'`
   * would be wiped out by that same real rebuild-from-URL rather than
   * preserved, since nothing put `strategy=RSI` in the URL. `navigate()`'s
   * argument is the one real, already-load-bearing seam every existing
   * filter in this file goes through (ticker/origin/strategy/... above), so
   * asserting it directly is the faithful way to verify "this chip drives
   * navigate(), for exactly these keys" without re-testing the router.
   */
  it('sets the status filter when Open is pressed', () => {
    const f = render();
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    chip(f, 'Open').click();

    expect(navigateSpy).toHaveBeenCalledWith([], {
      queryParams: { status: 'open', outcome: null, direction: null, page: null },
      queryParamsHandling: 'merge',
    });
  });

  it('clears status, outcome and direction when All is pressed, and nothing else', () => {
    const f = render();
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    chip(f, 'All').click();

    expect(navigateSpy).toHaveBeenCalledWith([], {
      queryParams: { status: null, outcome: null, direction: null, page: null },
      queryParamsHandling: 'merge',
    });
    // "Nothing else": the patch does not even mention strategy (or any other
    // filter) -- queryParamsHandling: 'merge' is what leaves it in the URL.
    const [, extras] = navigateSpy.mock.calls[0]!;
    expect(Object.keys(extras!.queryParams as object).sort()).toEqual([
      'direction', 'outcome', 'page', 'status',
    ]);
  });
});

/* -- v85 D32 -- the opened-at range picker's own translation ------------- */

describe('Trades — the opened-at range', () => {
  /*
   * `onDateRange` is not a plain passthrough like the Export CSV link's
   * `href` binding or the column picker's writes into `PreferencesStore` --
   * it translates `sb-date-range`'s `{from, to}` into the query's
   * `opened_from`/`opened_to` keys before handing the patch to `navigate()`.
   * That mapping is exactly the kind of logic `onLaneChip` above already has
   * a test for ("sets the status filter when Open is pressed"), so this
   * follows the same shape: render, spy on `Router.navigate`, dispatch a
   * real `change` event on the mounted native input, assert the exact patch.
   */
  it('translates a date-range change into opened_from/opened_to and navigates', () => {
    const f = render(undefined, [NATIVE_SELECT]);
    const navigateSpy = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    const to = (f.nativeElement as HTMLElement).querySelector(
      'sb-toolbar [slot=dates] input.to',
    ) as HTMLInputElement;
    to.value = '2026-04-28';
    to.dispatchEvent(new Event('change'));

    expect(navigateSpy).toHaveBeenCalledWith([], {
      queryParams: { opened_from: null, opened_to: '2026-04-28', page: null },
      queryParamsHandling: 'merge',
    });
  });
});

/* -- v277 V277-53 -- picking a date must not move focus off the panel ------- */

@Component({ imports: [RouterOutlet], template: '<main class="workspace"><router-outlet /></main>' })
class RoutedHost {}

describe('Trades — the range panel with the router wired (V277-53)', () => {
  it('stays open when From changes the query', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([{ path: 'trades', component: Trades }], withComponentInputBinding()),
        provideRouteFocus(),
        provideHttpClient(), provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        TradesStore,
        { provide: ATTENTION_STORAGE, useValue: seenStore },
        { provide: ConnectionStore, useValue: connectionStub },
        { provide: PreferencesStore, useValue: preferencesStub },
        NATIVE_SELECT,
      ],
    });
    signInAs(role);
    const fixture = TestBed.createComponent(RoutedHost);
    const router = TestBed.inject(Router);
    const settle = async () => {
      TestBed.inject(ApplicationRef).tick();
      await fixture.whenStable();
    };
    await router.navigateByUrl('/trades');
    await settle();
    const el = fixture.nativeElement as HTMLElement;
    const trigger = el.querySelector<HTMLButtonElement>('sb-toolbar [slot=dates] button.date-trigger')!;
    trigger.click();
    await settle();
    const from = el.querySelector<HTMLInputElement>('sb-toolbar [slot=dates] input.from')!;
    from.focus();
    from.value = '2026-04-01';
    from.dispatchEvent(new Event('change'));
    await settle();
    await settle();
    expect(router.url).toContain('opened_from=2026-04-01');
    expect(trigger.getAttribute('aria-expanded')).toBe('true');
    expect(document.activeElement).toBe(from);
  });
});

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

/* -- v246 §A2 -- every toolbar control in one sb-field ------------------- */

describe('Trades toolbar fields (v246 §A2)', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/workspaces/trades/trades.ts'), 'utf8');
  const SOURCE_CSS = componentCss('app/workspaces/trades/trades.ts');
  const FIELDS: [slot: string, label: string, size: string][] = [
    ['density', 'Density', 'auto'],
    ['dates', 'Opened', 'auto'],
    ['ticker', 'Ticker', 'l'],
    ['origin', 'Origin', 's'],
    ['strategy', 'Strategy', 'm'],
    ['horizon', 'Horizon', 's'],
    ['confidence', 'Confidence', 's'],
    ['tier', 'Tier', 's'],
    ['badge', 'Badge', 's'],
    ['note', 'Note', 's'],
  ];
  const slot = (el: HTMLElement, id: string) =>
    el.querySelector(`sb-toolbar [slot="${id}"]`) as HTMLElement;

  it.each(FIELDS)('puts %s in an sb-field labelled %s at size %s, the field carrying the slot', (id, label, size) => {
    const field = slot(render().nativeElement as HTMLElement, id);
    expect(field.tagName.toLowerCase()).toBe('sb-field');
    expect(field.getAttribute('data-size')).toBe(size);
    expect(field.querySelector('.field-label')!.textContent!.trim()).toBe(label);
  });

  it('draws one caption per field: no wrapped control prints its own label', () => {
    const el = render().nativeElement as HTMLElement;
    for (const [id] of FIELDS) expect(slot(el, id).querySelectorAll('.sb-label'), id).toHaveLength(1);
  });

  it('names every wrapped control from its field', () => {
    const el = render(undefined, [NATIVE_SELECT]).nativeElement as HTMLElement;
    for (const [id, label] of FIELDS.filter(([id]) => id !== 'density' && id !== 'dates')) {
      expect(slot(el, id).querySelector('select, input')!.getAttribute('aria-label'), id).toBe(label);
    }
    expect(slot(el, 'dates').querySelector('input.from')!.getAttribute('aria-label')).toBe('Opened from');
    expect(slot(el, 'dates').querySelector('input.to')!.getAttribute('aria-label')).toBe('Opened to');
  });

  it('names every wrapped control from its field when the select is a listbox (v277 §2.2)', () => {
    const el = render(undefined, [LISTBOX_SELECT]).nativeElement as HTMLElement;
    for (const [id, label] of FIELDS.filter(([id]) => id !== 'density' && id !== 'dates')) {
      expect(slot(el, id).querySelector('select'), id).toBeNull();
      expect(slot(el, id).querySelector('button.select-trigger, input')!.getAttribute('aria-label'), id).toBe(label);
    }
  });

  it('gives the date range the whole row: flex row on a phone, grid row in the sheet', () => {
    const dates = slot(render().nativeElement as HTMLElement, 'dates');
    expect(dates.classList).toContain('full-row');
    expect(dates.classList).toContain('range-field');
    // flex-end: the date trigger's text baseline is not a select's, so on the inline row its box lines up instead.
    expect(ruleBody(SOURCE_CSS, '.range-field')).toBe('grid-column: 1/-1; align-self: flex-end;');
  });

  it('keeps the leg name 44px tall on touch without adding height to the ticker line', () => {
    expect(SOURCE_CSS).toMatch(/max-width: 1023px\)\s*\{\s*\.leg\s*\{\s*margin-block: calc\(\(1lh - var\(--control-h\)\) \/ 2\);/);
  });

  it('wraps every select, text input, date range and segmented in the template in a field', () => {
    const template = SOURCE.slice(SOURCE.indexOf('<sb-toolbar'), SOURCE.indexOf('</sb-toolbar>'));
    const controls = template.match(/<sb-(select|text-input|date-range|segmented)\b/g) ?? [];
    const fields = template.match(/<sb-field\b/g) ?? [];
    expect(controls).toHaveLength(10);
    expect(fields).toHaveLength(10);
    expect(template).not.toMatch(/<sb-(select|text-input|date-range|segmented)\b[^>]*\bslot=/);
  });

  it('renders Compact / Full as one sb-segmented group, not two ghost buttons', () => {
    const el = render().nativeElement as HTMLElement;
    const group = slot(el, 'density').querySelector('sb-segmented [role="group"]')!;
    expect(group.getAttribute('aria-label')).toBe('Row density');
    expect([...group.querySelectorAll('button')].map((b) => b.textContent!.trim())).toEqual(['Compact', 'Full']);
    expect(el.querySelector('.density')).toBeNull();
    expect(SOURCE_CSS).not.toBe('');
    expect(SOURCE_CSS).not.toMatch(/\.density\s*\{/);
  });

  it('presses the current density (compact by default) and switches on a press', () => {
    const f = render();
    const el = f.nativeElement as HTMLElement;
    const buttons = () => [...slot(el, 'density').querySelectorAll<HTMLButtonElement>('button')];
    const density = (f.componentInstance as unknown as { density: () => string }).density;
    expect(density()).toBe('compact');
    expect(buttons().map((b) => b.getAttribute('aria-pressed'))).toEqual(['true', 'false']);

    buttons()[1].click();
    f.detectChanges();
    expect(density()).toBe('full');
    expect(buttons().map((b) => b.getAttribute('aria-pressed'))).toEqual(['false', 'true']);
  });

  it('ignores a value that is not a density', () => {
    const f = render();
    const trades = f.componentInstance as unknown as { density: () => string; onDensity(v: string): void };
    trades.onDensity('roomy');
    expect(trades.density()).toBe('compact');
  });

  it('centres the Export CSV link on the control row: its box is one control tall', () => {
    expect(SOURCE_CSS).toMatch(/\.export-wrap\s*\{[^}]*min-height:\s*var\(--control-h\)/);
  });

  it('bottom-aligns the Export CSV box in the toolbar row: its hint made the last baseline sit 4px off the chips (v253 audit)', () => {
    expect(SOURCE_CSS).toMatch(/\.export-wrap\s*\{[^}]*align-self:\s*flex-end/);
  });
});

/* -- R6-05 -- the count footer ------------------------------------------- */

/*
 * The task brief's own sketch queries a bare `.count` -- but `sb-column-picker`
 * (mounted in the same control bar, unconditionally, above) already owns that
 * exact class name for its own "12/29" visible-columns badge (see
 * `column-picker.ts:59` and `column-picker.spec.ts:169`, which already depends
 * on `.count` meaning that badge). A bare `el.querySelector('.count')` finds
 * THAT node first, since it renders earlier in the DOM than this footer.
 * `p.count` disambiguates on tag (the badge is a `<span>`; this footer is a
 * `<p>`) without touching the shared component. Same kind of brief-vs-reality
 * departure as the lane-chip tests above, and for the same reason: verified
 * by reading the actual render tree rather than assumed from the sketch.
 */
describe('Trades — the count footer', () => {
  it('leaves the non-empty range to the pager, printed once', () => {
    const el = render({ total: 142, page: 1, perPage: 12 }).nativeElement as HTMLElement;
    expect(el.querySelector('p.count')!.textContent).not.toMatch(/\d+–\d+/);
    expect(el.querySelectorAll('.bar .range')).toHaveLength(1);
    expect(el.querySelector('.bar .range')!.textContent).toContain('1–12 of 142');
  });

  // Merged (v268) from "distinguishes a filter that matched nothing from an empty
  // log" and "says the log is empty when nothing is filtered and there is nothing".
  it.each([
    { case: 'a filter that matched nothing', activeFilterCount: 2, text: 'No trades match' },
    { case: 'an empty log: nothing is filtered and there is nothing', activeFilterCount: 0,
      text: 'No trades yet' },
  ])('says so for $case', ({ activeFilterCount, text }) => {
    const el = render({ total: 0, page: 1, perPage: 12, activeFilterCount }).nativeElement as HTMLElement;
    expect(el.querySelector('p.count')!.textContent).toContain(text);
  });
});

/* -- v95 C1 -- the toolbar's priorities ----------------------------------- */

describe('Trades toolbar priorities', () => {
  it('declares a floor for every control', () => {
    // A control with no floor is inline everywhere, which is how the 1700px
    // stack happened. Requiring the declaration makes the choice deliberate.
    expect(TRADES_CONTROLS.every((c) => c.inlineFrom !== undefined)).toBe(true);
  });

  it('keeps the status filter and the column picker inline on a phone', () => {
    const inlineAtXs = TRADES_CONTROLS.filter((c) => c.inlineFrom === 'xs').map((c) => c.id);
    expect(inlineAtXs).toEqual(expect.arrayContaining(['status', 'columns']));
  });

  it('demotes the eight field filters and the date range below md', () => {
    const demoted = ['ticker', 'origin', 'strategy', 'horizon', 'confidence', 'tier', 'badge', 'note', 'dates'];
    for (const id of demoted) {
      const control = TRADES_CONTROLS.find((c) => c.id === id);
      expect(control, `missing control ${id}`).toBeDefined();
      expect(isInline(control!.inlineFrom, 'sm')).toBe(false);
      expect(isInline(control!.inlineFrom, 'md')).toBe(true);
    }
  });

  it('reports a filter as active when it is not at its default', () => {
    // Guard 1: a hidden filter that is narrowing the table must be counted.
    const f = render();
    f.componentRef.setInput('ticker', 'AAPL');
    f.detectChanges();
    const controls = (f.componentInstance as unknown as {
      toolbarControls: () => ToolbarControl[];
    }).toolbarControls();
    expect(controls.find((c) => c.id === 'ticker')!.active).toBe(true);
  });

  it('leaves a filter at its default unmarked', () => {
    const f = render();
    const controls = (f.componentInstance as unknown as {
      toolbarControls: () => ToolbarControl[];
    }).toolbarControls();
    expect(controls.find((c) => c.id === 'ticker')!.active).toBe(false);
    // columns/density/export are not filters and report no state.
    expect(controls.find((c) => c.id === 'columns')!.active).toBe(false);
  });
});

/* -- v177: the Plan cell's runner forms on the Trades page -------------- */

/** The RKLB plan as V177-1 serves it: the realized TP1 leg (a CLOSED row
 *  of a still-PARTIAL plan), the open runner, and a second plan whose
 *  runner has closed. */
const RUNNER_ROWS: TradeRow[] = [
  row({ id: 'p1', status: 'CLOSED', direction: 'bearish', entry: 60.67,
        stop_loss: 52.437, target: null, target_is_banked_tp1: true,
        stop_kind: 'trailing', bar_kind: 'trailing', exit_price: 58.33,
        risk_stop: 61.85, runner_best: 49.94, tp1: null, best_pnl_pct: null,
        stop_pnl_pct: null, runner_exit_price: null, runner_exit_reason: null,
        close_reason: null,
        leg_index: 0, leg_total: 2 }),
  row({ id: 'p1', status: 'PARTIAL', status_label: 'PARTIAL', direction: 'bearish',
        entry: 60.67, stop_loss: 52.437, target: null, target_is_banked_tp1: true,
        stop_kind: 'trailing', bar_kind: 'trailing', banked_fraction: 0.5,
        banked_exit_price: 58.33, banked_r: 1.98, exit_price: null,
        risk_stop: 61.85, runner_best: 49.94, tp1: 58.33,
        best_pnl_pct: 17.69, stop_pnl_pct: 13.57, leg_index: 1, leg_total: 2 }),
  row({ id: 'c1', status: 'CLOSED', direction: 'bearish', entry: 60.67,
        stop_loss: 61.85, target: 58.33, exit_price: 52.44, tp1: null,
        runner_exit_price: 52.44, runner_exit_reason: 'tp1_runner_trail',
        close_reason: 'tp1_runner_trail',
        leg_index: 1, leg_total: 2 }),
];

/** Trades with `items` in its store, the way the footer tests seed it. */
function renderRows(items: TradeRow[]): HTMLElement {
  const fixture = render();
  patchState(unprotected(TestBed.inject(TradesStore)), {
    data: { items, total: items.length, page: 1, per_page: 12 },
    query: { page: 1, per_page: 12 },
  });
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

const AT = '2026-10-29T14:00:00Z';
const META = { as_of: AT, refreshing: false, stale_count: 0, missing_count: 2, incomplete: true,
  source: 'request' as const, error: null };

/** Trades with `items` and a server market_meta in its store. */
function renderPriced(items: TradeRow[], market_meta: typeof META | undefined = META): HTMLElement {
  const fixture = render();
  patchState(unprotected(TestBed.inject(TradesStore)), {
    data: { items, total: items.length, page: 1, per_page: 12, market_meta },
    query: { page: 1, per_page: 12 },
  });
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

describe('Trades - price age and Refresh (v201)', () => {
  const priced = (id: string, ticker: string, status: string) =>
    row({ id, ticker, status, pnl_pct: 1, current_price: 100, price_as_of: AT });

  it('prints the stop and the target as figures in the Plan column (v277 §2.4)', () => {
    const el = renderRows([row({ status: 'ACTIVE', entry: 100, target: 110, target1: 110, stop_loss: 96 })]);
    const plan = el.querySelector('tbody tr.row sb-plan-cell')!;
    expect(plan.querySelector('.target')!.textContent).toContain('110');
    expect(plan.querySelector('.stop')!.textContent).toContain('96');
  });

  it('the Now column shows price and age', () => {
    const el = renderPriced([priced('a', 'MSFT', 'ACTIVE'), priced('b', 'AAPL', 'ACTIVE')]);
    const cells = el.querySelectorAll('tbody sb-market-value');
    expect(cells.length).toBeGreaterThanOrEqual(2);
    expect(cellText(cells[0])).toContain('100.00');
  });

  it('an unpriced row shows its last close greyed and dated, not as a live price', () => {
    const el = renderPriced([row({ id: 'a', ticker: 'ASTS', status: 'ACTIVE', current_price: null,
      last_close: 36.86, last_close_date: '2026-11-09' })]);
    const lc = el.querySelector('tbody .last-close')!;
    expect(cellText(lc)).toContain('36.86');
    expect(cellText(lc)).toContain('close 11-09');
  });

  it('a priced row shows no last-close note', () => {
    const el = renderPriced([row({ id: 'a', ticker: 'MSFT', status: 'ACTIVE', current_price: 100, price_as_of: AT,
      last_close: 99, last_close_date: '2026-11-09' })]);
    expect(el.querySelector('tbody .last-close')).toBeNull();
  });

  it('the header shows prices as-of, the incomplete note and Refresh', () => {
    const el = renderPriced([priced('a', 'MSFT', 'ACTIVE')]);
    const header = el.querySelector('sb-page [page-actions]')!;
    expect(cellText(header.querySelector('sb-market-value')!)).toContain('Prices');
    expect(cellText(header)).toContain('incomplete: 2 positions unpriced');
    expect(header.querySelector('sb-market-refresh button')).not.toBeNull();
  });

  it('the header shows no incomplete note when nothing is missing', () => {
    const el = renderPriced([priced('a', 'MSFT', 'ACTIVE')], { ...META, missing_count: 0 });
    expect(cellText(el.querySelector('sb-page [page-actions]')!)).not.toContain('incomplete');
  });

  it('Refresh asks for the live tickers only', () => {
    const el = renderPriced([priced('a', 'MSFT', 'ACTIVE'), priced('b', 'AAPL', 'CLOSED')]);
    el.querySelector<HTMLButtonElement>('sb-page [page-actions] sb-market-refresh button')!.click();
    const live = TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues;
    expect(live.requestRefresh).toHaveBeenCalledWith(['MSFT'], []);
  });
});

const cellText = (el: Element): string => el.textContent!.replace(/\s+/g, ' ').trim();

describe('Trades — the Plan cell for runners (v177)', () => {
  it('renders one Plan cell per row', () => {
    expect(renderRows(RUNNER_ROWS).querySelectorAll('sb-plan-cell')).toHaveLength(3);
  });

  it('keeps today\'s single-line cell on the TP1-leg row of a still-PARTIAL plan', () => {
    const [leg] = renderRows(RUNNER_ROWS).querySelectorAll('sb-plan-cell');
    expect(leg.querySelector('.runner')).toBeNull();
    expect(leg.querySelector('.line')).toBeNull();
  });

  it('reads the open runner on two lines', () => {
    const runner = renderRows(RUNNER_ROWS).querySelectorAll('sb-plan-cell')[1];
    expect(cellText(runner.querySelector('.l1')!)).toBe('60.67 → 58.33 / 61.85');
    expect(cellText(runner.querySelector('.l2')!)).toBe('Trail 49.94 → 52.44 (+17.7% / +13.6%)');
  });

  it('keeps the closed runner leg\'s own target and shows its exit after the icon', () => {
    const closed = renderRows(RUNNER_ROWS).querySelectorAll('sb-plan-cell')[2];
    // Target 58.33 is the leg's own; 52.44 is where it actually closed.
    expect(cellText(closed)).toBe('60.67 → 58.33 / 61.85 · 52.44');
    expect(closed.querySelector('.closed-icon')).not.toBeNull();
    expect(closed.querySelector('[title]')!.getAttribute('title')).toContain('Target 58.33');
  });
});

/* -- v179 §3.1 -- Trades on a phone: compact rows and the row drawer ------ */

function renderPhone(items: TradeRow[]): ComponentFixture<Trades> {
  installDialogPolyfill();
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      TradesStore,
      { provide: ATTENTION_STORAGE, useValue: seenStore },
      { provide: ConnectionStore, useValue: connectionStub },
      { provide: PreferencesStore, useValue: preferencesStub },
      phoneViewport(),
    ],
  });
  signInAs(role);
  const fixture = TestBed.createComponent(Trades);
  fixture.detectChanges();
  patchState(unprotected(TestBed.inject(TradesStore)), {
    data: { items, total: items.length, page: 1, per_page: 20 },
    query: { page: 1, per_page: 20 },
  });
  fixture.detectChanges();
  return fixture;
}

const tradesTable = (fixture: ComponentFixture<Trades>) =>
  (fixture.nativeElement as HTMLElement).querySelector('sb-data-table') as HTMLElement;

describe('Trades on a phone (v179 §3.1)', () => {
  it('reaches every visible column between the compact row and the drawer (§7.5)', () => {
    const fixture = renderPhone([row({})]);
    openRowDrawer(tradesTable(fixture));
    fixture.detectChanges();
    const shown = (fixture.componentInstance as unknown as { visible: () => string[] }).visible();
    expect([...compactKeys(tradesTable(fixture)), ...drawerKeys(tradesTable(fixture))].sort()).toEqual([...shown].sort());
  });

  it('keeps the P&L amount and the stop on the compact row (money floor)', () => {
    const table = tradesTable(renderPhone([row({ realized_pnl_amount: 50, stop_loss: 95 })]));
    expect(table.querySelector('.line1 > [data-col="pnl_pct"]')!.textContent).toContain('50.00');
    expect(table.querySelector('.line2 > [data-col="plan"] .stop')!.textContent).toContain('95.00');
  });

  it('shows a PENDING row with no fill as em dashes, never NaN, undefined or an empty line', () => {
    const pending = row({
      id: 'p1', status: 'PENDING', status_label: 'PENDING', entry: null, stop_loss: null, target: null,
      exit_price: null, pnl_pct: null, realized_pnl_amount: null, r_multiple: null, shares: null, trigger_price: 101,
    });
    const compactRow = tradesTable(renderPhone([pending])).querySelector('li.compact-row')!;
    expect(compactRow.textContent).not.toMatch(/NaN|undefined|null/);
    for (const line of compactRow.querySelectorAll('.line1, .line2')) expect(line.textContent!.trim()).not.toBe('');
    expect(compactRow.querySelector('[data-col="pnl_pct"]')!.textContent).toContain('—');
  });

  it('links the drawer to the full trade page and does not navigate on the tap', () => {
    const fixture = renderPhone([row({ id: 't9' })]);
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate');
    openRowDrawer(tradesTable(fixture));
    fixture.detectChanges();
    const link = tradesTable(fixture).querySelector('a.drawer-detail-link')!;
    expect(link.textContent!.trim()).toBe('Open full trade →');
    expect(link.getAttribute('href')).toBe('/trades/t9');
    expect(navigate).not.toHaveBeenCalled();
  });

  it('opens one drawer on a phone tap, the table’s own, never the page detail too', () => {
    const fixture = renderPhone([row({})]);
    openRowDrawer(tradesTable(fixture));
    fixture.detectChanges();
    const open = (fixture.nativeElement as HTMLElement).querySelectorAll('sb-drawer dialog[open]');
    expect(open).toHaveLength(1);
    expect(open[0].closest('sb-drawer')!.classList).toContain('row-drawer');
  });
});


describe('Trades row click vs the ticker link', () => {
  const desktopRows = () => {
    const el = renderLegRows([row({ id: 'plan-aaa111' })]);
    return el;
  };

  it('opens the overview drawer on a row click without navigating', () => {
    const el = desktopRows();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate');
    expect(el.querySelector('sb-trade-drawer')).toBeNull();
    (el.querySelector('tbody tr') as HTMLElement).click();
    TestBed.tick();
    expect(navigate).not.toHaveBeenCalled();
    expect(document.querySelector('sb-trade-drawer') ?? el.querySelector('sb-trade-drawer')).not.toBeNull();
  });

  it('steps the overview to the next row with ‹ › (v254 §1.1)', () => {
    const el = renderLegRows([row({ id: 'a1', ticker: 'AAA' }), row({ id: 'b2', ticker: 'BBB' })]);
    (el.querySelector('tbody tr') as HTMLElement).click();
    TestBed.tick();
    const drawer = el.querySelector('sb-split-host.trades-split sb-drawer')!;
    expect(drawer.querySelector('header h2')!.textContent!.trim()).toBe('AAA');
    drawer.querySelector<HTMLButtonElement>('.step-next')!.click();
    TestBed.tick();
    expect(drawer.querySelector('header h2')!.textContent!.trim()).toBe('BBB');
    expect(drawer.querySelector('sb-trade-drawer')).not.toBeNull();
  });

  /** Two open rows, the first one's overview open with its actions menu out. */
  function openedWithMenu() {
    seenRaw = '[]';
    const open = (id: string, ticker: string) => row({
      id, ticker, status: 'ACTIVE', status_label: 'ACTIVE', exit_price: null, pnl_pct: null,
      opened_at: new Date().toISOString(),
    });
    const fixture = render();
    const page = fixture.componentInstance as unknown as { selection: { next(): void } };
    const answer = (items: TradeRow[]) => {
      patchState(unprotected(TestBed.inject(TradesStore)), {
        data: { items, total: items.length, page: 1, per_page: 50 }, query: { page: 1, per_page: 50 },
      });
      fixture.detectChanges();
    };
    answer([open('a1', 'AAA'), open('b2', 'BBB')]);
    const el = fixture.nativeElement as HTMLElement;
    (el.querySelector('tbody tr') as HTMLElement).click();
    fixture.detectChanges();
    const detail = () => el.querySelector('sb-split-host.trades-split sb-trade-drawer')!;
    detail().querySelector<HTMLButtonElement>('sb-row-actions .trigger')!.click();
    fixture.detectChanges();
    expect(detail().querySelector('[role="menu"]')).not.toBeNull();
    const step = () => { page.selection.next(); fixture.detectChanges(); };
    const refresh = () => answer([{ ...open('a1', 'AAA'), current_price: 111 }, open('b2', 'BBB')]);
    return { detail, step, refresh };
  }

  it('never carries an open actions menu to another trade when the selection moves (v254 V254-16)', () => {
    const page = openedWithMenu();
    const before = page.detail();
    page.step();
    expect(page.detail()).not.toBe(before);
    expect(page.detail().querySelector('a.full-trade')!.getAttribute('href')).toBe('/trades/b2');
    expect(page.detail().querySelector('[role="menu"]')).toBeNull();
    expect(JSON.parse(seenRaw!)).toEqual(expect.arrayContaining(['filled:a1', 'filled:b2']));
  });

  it('keeps the open actions menu when the same row is refreshed', () => {
    const page = openedWithMenu();
    const before = page.detail();
    page.refresh();
    expect(page.detail()).toBe(before);
    expect(page.detail().querySelector('[role="menu"]')).not.toBeNull();
  });

  it('keeps the ticker link pointing at the trade page, and a click on it opens no drawer', () => {
    const el = desktopRows();
    const link = el.querySelector('tbody td.pin sb-row-link a') as HTMLAnchorElement;
    expect(link.getAttribute('href')).toBe('/trades/plan-aaa111');
    // RouterLink navigates asynchronously on click; stub it so nothing runs
    // after the TestBed is torn down (NG0205 in CI).
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    link.click();
    expect(go).toHaveBeenCalledTimes(1);
    TestBed.tick();
    expect(el.querySelector('sb-trade-drawer')).toBeNull();
  });
});


describe('Trades page-size URL precedence (v194 B2)', () => {
  afterEach(() => preferencesStub.values.set({}));

  const cases = [
    { name: 'URL All over the default', raw: '0', saved: 10, api: 200, choice: '0', range: '1–200 of 1272 (capped)' },
    { name: 'URL 50 over saved All', raw: '50', saved: 0, api: 50, choice: '50', range: '1–50 of 1272' },
    { name: 'saved choice for an invalid URL', raw: '7', saved: 20, api: 20, choice: '20', range: '1–20 of 1272' },
    { name: 'saved All when the URL is absent', raw: undefined, saved: 0, api: 200, choice: '0', range: '1–200 of 1272 (capped)' },
  ];

  for (const testCase of cases) {
    it(`shows and queries ${testCase.name}`, () => {
      preferencesStub.values.set({ 'tables.trades.desktop.per_page': testCase.saved });
      const fixture = render({ total: 1272, page: 1, perPage: testCase.api });
      if (testCase.raw !== undefined) fixture.componentRef.setInput('per_page', testCase.raw);
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      const rows = root.querySelector<HTMLSelectElement>('sb-pagination select[aria-label="Rows per page"]')!;
      expect(rows.value).toBe(testCase.choice);
      expect(root.querySelector('sb-pagination .range')!.textContent).toBe(testCase.range);
      expect(TestBed.inject(TradesStore).query().per_page).toBe(testCase.api);
    });
  }
});

/* -- v194 B3 -- leg rows say which part of the plan they are ------------- */

/** Mount Trades with `items` as the loaded page, in full density. */
function renderLegRows(items: TradeRow[]): HTMLElement {
  const fixture = render();
  (fixture.componentInstance as unknown as { setDensity(d: 'full' | 'compact'): void }).setDensity('full');
  patchState(unprotected(TestBed.inject(TradesStore)), {
    data: { items, total: items.length, page: 1, per_page: 50 },
    query: { page: 1, per_page: 50 },
  });
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

describe('Trades — the # column stays when picked (v277 §2.4)', () => {
  afterEach(() => preferencesStub.values.set({}));
  const shown = (f: ComponentFixture<Trades>) => (f.componentInstance as unknown as { visible: () => string[] }).visible();

  it('keeps # from a saved arrangement', () => {
    preferencesStub.values.set({ 'tables.trades.compact.columns': ['num', 'ticker'] });
    const fixture = render();
    expect(shown(fixture).slice(0, 2)).toEqual(['num', 'ticker']);
  });

  it('keeps # ticked in the picker once the saved preference reads back', () => {
    const stub = preferencesStub as unknown as { update: (fn: (prefs: object) => object) => void };
    const original = stub.update;
    stub.update = (fn) => preferencesStub.values.set(fn(preferencesStub.values()));
    try {
      const fixture = render();
      const picker = fixture.debugElement.query(By.directive(ColumnPicker)).componentInstance;
      (picker as unknown as { toggle(key: string): void }).toggle('num');
      TestBed.tick();
      fixture.detectChanges();
      expect(shown(fixture)).toContain('num');
    } finally {
      stub.update = original;
    }
  });
});

describe('Trades — the open share on a phone (v277 §2.4)', () => {
  it('reads the share still open as text in the row drawer', () => {
    const fixture = renderPhone([row({ status: 'PARTIAL', status_label: 'PARTIAL', banked_fraction: 0.5 })]);
    openRowDrawer(tradesTable(fixture));
    fixture.detectChanges();
    expect(tradesTable(fixture).querySelector('.drawer-expansion .open-share-detail dd')!.textContent)
      .toContain('50% still open');
  });

  it('adds no open-share line to a row that is not partial', () => {
    const fixture = renderPhone([row({})]);
    openRowDrawer(tradesTable(fixture));
    fixture.detectChanges();
    expect(tradesTable(fixture).querySelector('.open-share-detail')).toBeNull();
  });
});

describe('Trades — leg rows (v194 B3)', () => {
  it('puts the leg label and the partial icon in the ticker cell, on the ticker\'s line (v277 §2.4)', () => {
    const el = renderLegRows([row({ status: 'PARTIAL', banked_fraction: 0.5, leg_index: 1, leg_total: 2, leg_exit_reason: 'stop' })]);
    const pin = el.querySelector('tbody tr.row td.pin')!;
    expect(pin.querySelector('sb-row-link')!.textContent).toContain(row({}).ticker);
    expect(pin.querySelector('.leg sb-leg-name')).not.toBeNull();
    expect(pin.querySelector('sb-row-link .leg-icon')).not.toBeNull();
    // One wrapper holds link, hint and leg: on its own the link's anchor is a block box.
    for (const part of ['sb-row-link', 'sb-hint', '.leg']) {
      expect(pin.querySelector(`.ticker-cell > ${part}`)).not.toBeNull();
    }
    const css = componentCss('app/workspaces/trades/trades.ts');
    expect(css).toMatch(/\.ticker-cell \{[^}]*display:\s*inline-flex/);
    // Beside the ticker the label's 44px touch box centres its text; its default is the bottom edge (v253).
    expect(css).toMatch(/\.ticker-cell \{[^}]*--leg-name-align:\s*center/);
    expect(css).toMatch(/\.leg \{[^}]*display:\s*inline-flex/);
  });

  it('shows no # column by default: the symbol is the first column', () => {
    const el = renderLegRows([row({})]);
    const headers = [...el.querySelectorAll('thead th:not(.expander-cell)')].map((th) => th.textContent!.trim());
    expect(headers[0]).toMatch(/^Ticker/);
    expect(headers).not.toContain('#');
  });

  it('labels both legs of a two-leg plan with their exit reason', () => {
    const el = renderLegRows([
      row({ id: 'plan-aaaaaa', leg_index: 0, leg_total: 2, leg_exit_reason: 'tp1' }),
      row({ id: 'plan-aaaaaa', leg_index: 1, leg_total: 2, leg_exit_reason: 'stop' }),
    ]);
    const labels = [...el.querySelectorAll('.leg .name')].map((n) => n.textContent!.trim());
    expect(labels[0]).toMatch(/^Leg 1 of 2 · /);
    expect(labels[1]).toMatch(/^Leg 2 of 2 · /);
  });

  it('labels a leg with no recorded reason by its position alone', () => {
    const el = renderLegRows([row({ leg_index: 2, leg_total: 3, leg_exit_reason: null })]);
    expect(el.querySelector('.leg .name')!.textContent!.trim()).toBe('Leg 3 of 3');
  });

  it('shows no label and no leg tooltip on a single-leg trade', () => {
    const el = renderLegRows([row({ leg_index: 0, leg_total: 1 })]);
    expect(el.querySelector('.leg')).toBeNull();
    expect(el.querySelector('sb-leg-name')).toBeNull();
  });

  it('explains each leg in a tooltip on its own text, with no info icon beside it', () => {
    const el = renderLegRows([
      row({ leg_index: 0, leg_total: 2, leg_exit_reason: 'tp1' }),
      row({ leg_index: 1, leg_total: 2, leg_exit_reason: 'tp1_runner_tp2' }),
    ]);
    const names = [...el.querySelectorAll('.leg sb-leg-name')];
    expect(names).toHaveLength(2);
    expect(el.querySelector('.leg button.trigger')).toBeNull();
    const tips = names.map((n) => n.querySelector('[role="tooltip"]')!.textContent!);
    expect(tips[0]).toContain('Leg 1 of 2 is the first part of the plan to close');
    expect(tips[0]).toContain('first target was reached');
    expect(tips[1]).toContain('Leg 2 of 2 is the last part of the plan to close');
    expect(tips[1]).toContain('second target, T2');
    expect(tips[1]).toContain(LEG_HINT_TEXT);
    expect(tips[1]).toContain('count plans on Analytics');   // A4 audit
  });

  it('gives a leg tooltip its own touch area below the trade identifier', () => {
    const el = renderLegRows([row({ leg_index: 0, leg_total: 2, leg_exit_reason: 'tp1' })]);
    expect(el.querySelector('sb-leg-name .name')?.getAttribute('tabindex')).toBe('0');
    const source = componentCss('app/workspaces/trades/leg-name.ts');
    expect(source).toMatch(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{\s*\.name\s*\{[^}]*min-height:\s*var\(--control-h\)/);
  });

  it('carries the label into the expansion the phone drawer reuses', () => {
    const el = renderLegRows([row({ leg_index: 1, leg_total: 2, leg_exit_reason: 'stop' })]);
    // numText is what the drawer's "Hidden in this view" list prints for the
    // `#` column whenever that column is not inline.
    expect(numText(row({ id: 'plan-123456', leg_index: 1, leg_total: 2, leg_exit_reason: null })))
      .toBe('123456 · Leg 2 of 2');
    expect(el.querySelector('.leg')).not.toBeNull();
  });
});

describe('numText', () => {
  // Merged (v268) from "is the short id alone for a single-leg trade" and "keeps
  // a short id whole".
  it.each([
    { case: 'is the short id alone for a single-leg trade', id: 'abcdefghij', expected: 'efghij' },
    { case: 'keeps a short id whole', id: 't1', expected: 't1' },
  ])('numText $case', ({ id, expected }) => {
    expect(numText(row({ id, leg_total: 1 }))).toBe(expected);
  });
});

describe('Trades — the total counts rows, not plans (v194 B3)', () => {
  it('says so under a non-empty table, and the pager still prints the range once', () => {
    const el = render({ total: 142, page: 1, perPage: 12 }).nativeElement as HTMLElement;
    expect(el.querySelector('p.count')!.textContent!.trim()).toBe(ROW_COUNT_NOTE);
    expect(el.querySelectorAll('.bar .range')).toHaveLength(1);
  });

  it('announces rows, not trades', () => {
    const fixture = render({ total: 3, page: 1, perPage: 12 });
    const announce = (fixture.componentInstance as unknown as { announce: () => string | null }).announce;
    expect(announce()).toBe('3 rows');
  });
});

describe('Trades — missing FX rate caveat (v194 B7)', () => {
  it('names how many rows on the page have no rate', () => {
    const el = renderLegRows([
      row({ id: 'a', fx_missing: true, realized_pnl_amount: null }),
      row({ id: 'b', fx_missing: true, realized_pnl_amount: null }),
      row({ id: 'c', fx_missing: false }),
    ]);
    expect(el.querySelector('.fx-caveat')!.textContent!.trim()).toBe(fxMissingText(2));
  });

  it('is absent when every row converted', () => {
    const el = renderLegRows([row({ fx_missing: false }), row({ id: 'b' })]);
    expect(el.querySelector('.fx-caveat')).toBeNull();
  });
});

describe('Trades — explanations are hints, not titles (v194 A3)', () => {
  it('says the export ignores the filters, in a hint beside the link', () => {
    const el = render().nativeElement as HTMLElement;
    expect(el.querySelector('a.export')!.hasAttribute('title')).toBe(false);
    expect(el.querySelector('.export-wrap sb-hint [role="tooltip"]')!.textContent!.trim()).toBe(EXPORT_HINT);
  });

  it('explains a partly closed position in a hint outside the row link', () => {
    const r = row({ status: 'PARTIAL', status_label: 'PARTIAL', banked_fraction: 0.25, exit_price: null });
    const el = renderRows([r]);
    expect(el.querySelector('sb-row-link sb-hint')).toBeNull();
    const texts = [...el.querySelectorAll('sb-hint [role="tooltip"]')].map((n) => n.textContent!.trim());
    expect(texts).toContain(partialOpenTitle(r)!);
  });
});

/* -- v195 Phase 4 and §5.2 -- Trades on sb-page ----------------------------- */

const holdValues = (fixture: ComponentFixture<unknown>) =>
  fixture.debugElement.queryAll(By.directive(ConfirmDialog))
    .map((d) => (d.componentInstance as ConfirmDialog).requireHold());

describe('Trades on sb-page (v195 Phase 4, §5.2)', () => {
  function mountPage(): ComponentFixture<Trades> {
    installDialogPolyfill();
    const fixture = render({ total: 0, page: 1, perPage: 12 });
    TestBed.inject(RouteTitleService).set('Trades');
    fixture.detectChanges();
    return fixture;
  }
  const el = (fixture: ComponentFixture<Trades>) => fixture.nativeElement as HTMLElement;

  it('heads the page with the route title, through RouteTitleService', () => {
    mountPage();
    expect(routeHeading()).toBe('Trades');
  });

  it('holds the trade, bulk-clear and force-reset confirms (v254 §2)', () => {
    expect(holdValues(mountPage())).toEqual([true, true, true]);
  });

  it('puts Clear open and Clear history in the header actions, quiet, never solid', () => {
    const actions = el(mountPage()).querySelector('sb-page [page-actions]')!;
    const buttons = [...actions.querySelectorAll<HTMLButtonElement>('button[sb-button]:not(sb-market-refresh button)')];
    expect(buttons.map((b) => b.getAttribute('data-action'))).toEqual(['clear-open', 'clear-history']);
    expect(buttons.map((b) => b.textContent!.trim())).toEqual(['Clear open', 'Clear history']);
    for (const button of buttons) {
      expect(button.classList).toContain('danger-quiet');
      expect(button.classList).not.toContain('danger');
    }
  });

  it('confirms a bulk clear from the header before anything is deleted', () => {
    const fixture = mountPage();
    el(fixture).querySelector<HTMLButtonElement>('[page-actions] [data-action="clear-history"]')!.click();
    fixture.detectChanges();
    // The force-reset dialog (v189) follows the bulk one, so :last-of-type no longer picks it.
    const dialog = [...el(fixture).querySelectorAll('sb-page sb-confirm-dialog')]
      .find((d) => d.textContent!.includes('Reset trade history'))!;
    expect(dialog.textContent).toContain('full reset');
    expect(TestBed.inject(TradesStore).clearing()).toBeNull();
  });

  it('reports a clear result and a clear error beside the buttons that sent it', () => {
    const fixture = mountPage();
    patchState(unprotected(TestBed.inject(TradesStore)), {
      clearResult: 'Cleared 3 open positions.',
      clearError: 'Clear failed: unavailable',
    });
    fixture.detectChanges();
    const actions = el(fixture).querySelector('sb-page [page-actions]')!;
    expect(actions.querySelector('p.cleared[role="status"]')!.textContent).toContain('Cleared 3 open positions.');
    expect(actions.querySelector('p.command-error[role="alert"]')!.textContent).toContain('Clear failed: unavailable');
  });

  it('keeps the scope bar to filters and scope: no destructive control in it', () => {
    const scope = el(mountPage()).querySelector('sb-page [page-scope]')!;
    expect(scope.querySelector('sb-toolbar [slot="status"]')).toBeTruthy();
    expect(scope.querySelector('sb-toolbar [slot="columns"]')).toBeTruthy();
    expect(scope.querySelector('sb-filter-bar')).toBeNull();
    expect(scope.querySelector('[slot^="clear"]')).toBeNull();
    expect(scope.querySelector('.danger, .danger-quiet')).toBeNull();
  });

  it('drops the two clear controls from the toolbar priorities', () => {
    expect(TRADES_CONTROLS.map((c) => c.id)).toEqual([
      'status', 'columns', 'density', 'export', 'dates', 'ticker', 'origin',
      'strategy', 'horizon', 'confidence', 'tier', 'badge', 'note',
    ]);
  });

  it('makes the trade table, with its count footer, the primary panel', () => {
    const primary = el(mountPage()).querySelector('sb-page [page-primary]')!;
    expect(primary.querySelector('sb-async')).toBeTruthy();
    expect(primary.querySelector('p.count')!.textContent).toContain('No trades yet');
  });

  it('renders the table rows through the cell templates in the default slot', () => {
    const page = renderRows([row({ id: 'abcdef123456' })]);
    expect(page.querySelector('sb-page [page-primary] tbody tr.row sb-row-link')).toBeTruthy();
  });

  it('carries no hand-laid page grid of its own any more', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/trades/trades.ts'), 'utf8');
    expect(src).toContain('<sb-page');
    const srcCss = componentCss('app/workspaces/trades/trades.ts');
    expect(srcCss).not.toBe('');
    expect(srcCss).not.toMatch(/:host\s*\{[^}]*grid-template-columns/);
  });
});

/* -- v207 -- a viewer reads Trades and changes nothing ------------------ */

describe('Trades for a viewer (v207)', () => {
  const columnKeys = (f: ComponentFixture<Trades>): string[] =>
    (f.componentInstance as unknown as { allColumns: () => { key: string }[] })
      .allColumns().map((c) => c.key);
  const header = (f: ComponentFixture<Trades>) =>
    (f.nativeElement as HTMLElement).querySelector('sb-page header.bar .actions')!;

  it('gives the admin both clears, Refresh and the row-actions column (unchanged)', () => {
    const f = render();
    expect(header(f).querySelector('[data-action="clear-open"]')).not.toBeNull();
    expect(header(f).querySelector('[data-action="clear-history"]')).not.toBeNull();
    expect(header(f).querySelector('.prices-meta sb-market-refresh')).not.toBeNull();
    expect(columnKeys(f)).toContain('actions');
  });

  it('hides both clears and Refresh from a viewer and keeps the price age', () => {
    role = 'viewer';
    const f = render();
    expect(header(f).querySelector('[data-action="clear-open"]')).toBeNull();
    expect(header(f).querySelector('[data-action="clear-history"]')).toBeNull();
    expect(header(f).querySelector('sb-market-refresh')).toBeNull();
    expect(header(f).querySelector('.prices-meta sb-market-value')).not.toBeNull();
    expect(header(f).querySelectorAll('button')).toHaveLength(0);
  });

  it('drops only the actions column for a viewer: every read column stays', () => {
    const adminKeys = columnKeys(render());
    role = 'viewer';
    expect(columnKeys(render())).toEqual(adminKeys.filter((key) => key !== 'actions'));
  });

  it('follows a role change without a remount', () => {
    const f = render();
    signInAs('viewer');
    f.detectChanges();
    expect(header(f).querySelector('[data-action="clear-open"]')).toBeNull();
    expect(columnKeys(f)).not.toContain('actions');
  });

  it('offers Close in the admin phone drawer and no command in a viewer one', () => {
    // `actions` is not in the phone baseline: a saved layout that lists it is
    // what puts the column in the drawer, so seed that.
    const withActions = (f: ComponentFixture<Trades>): ComponentFixture<Trades> => {
      (f.componentInstance as unknown as { visible: { update: (fn: (v: string[]) => string[]) => void } })
        .visible.update((keys) => [...keys, 'actions']);
      f.detectChanges();
      return f;
    };
    const drawer = (f: ComponentFixture<Trades>) => {
      openRowDrawer(tradesTable(f));
      f.detectChanges();
      const el = (f.nativeElement as HTMLElement).querySelector('sb-drawer.row-drawer')!;
      return { keys: drawerKeys(tradesTable(f)), labels: [...el.querySelectorAll('button')].map((b) => b.textContent!.trim()) };
    };
    const active = row({ status: 'ACTIVE', status_label: 'ACTIVE', exit_price: null, pnl_pct: null });
    const admin = drawer(withActions(renderPhone([active])));
    expect(admin.keys).toContain('actions');
    expect(admin.labels).toContain('Close');
    role = 'viewer';
    const viewer = drawer(withActions(renderPhone([active])));
    expect(viewer.keys).not.toContain('actions');
    expect(viewer.labels).not.toContain('Close');
    expect(viewer.labels).not.toContain('Delete');
  });
});

const FIX = JSON.parse(readFileSync(join(process.cwd(), 'src/app/testing/fixtures/v248-worst-case-row.json'), 'utf8'));
const wc = (name: string, o: Partial<TradeRow> = {}) => ({ ...FIX.base, ...FIX.rows[name], ...o }) as TradeRow;

describe('Trades - shared position cells (v248)', () => {
  it('the NOW cell of a prev-close row is sb-position-price with a dated prev close tag', () => {
    const el = renderPriced([wc('worst_case')]);
    const now = el.querySelector('tbody sb-position-price')!;
    expect(now.querySelector('.pp-value')!.textContent!.trim()).toBe('1,234.56');
    expect(cellText(now.querySelector('.pp-tag')!)).toBe('prev close 11-24');
  });

  it('P&L % and R carry "at prev close" and read grey, not red', () => {
    const el = renderPriced([wc('worst_case')]);
    const figs = [...el.querySelectorAll('tbody sb-position-figure')];
    const texts = figs.map((f) => f.querySelector('.fig')!.textContent!.trim());
    expect(texts).toContain('−11.82%');
    expect(texts).toContain('−1.65');
    for (const f of figs) {
      expect(f.querySelector('.fig-suffix')!.textContent!.trim()).toBe('at prev close');
      expect(f.parentElement!.classList).toContain('muted');
      expect(f.parentElement!.classList).not.toContain('neg');
    }
  });

  it('a live row keeps its sign colour and no suffix', () => {
    const el = renderPriced([wc('stale_live')]);
    const figs = [...el.querySelectorAll('tbody sb-position-figure')];
    expect(figs.map((f) => f.querySelector('.fig')!.textContent!.trim())).toEqual(expect.arrayContaining(['+9.23%', '+1.38']));
    for (const f of figs) {
      expect(f.querySelector('.fig-suffix')).toBeNull();
      expect(f.parentElement!.classList).toContain('pos');
    }
  });

  it('a held row with no price at all says "no price yet" in NOW, never a bare dash', () => {
    const el = renderPriced([wc('no_price')]);
    const now = el.querySelector('tbody sb-position-price')!;
    expect(cellText(now)).toContain('no price yet');
    expect(cellText(now)).not.toBe('—');
  });

  it('the P&L amount stays beside the figure', () => {
    const el = renderPriced([wc('stale_live', { realized_pnl_amount: 132.84 })]);
    expect(el.querySelector('tbody .pnl-amount')).not.toBeNull();
  });
});

describe('Trades on a phone - refresh error in the P&L cell (v248)', () => {
  const regular = {
    session: 'regular' as const, last_close_at: '2026-10-29T20:00:00Z', stale_price_s: 120, stale_snapshot_s: 600,
    heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
  };
  const phoneRow = (o: Partial<TradeRow>) => row({ id: 'p1', status: 'ACTIVE', current_price: 100, pnl_pct: 3,
    price_as_of: '2026-10-29T14:00:00Z', price_error: 'no quote', ...o });
  const pnlCellText = (fixture: ComponentFixture<Trades>, status: typeof regular | { session: 'closed' } & Omit<typeof regular, 'session'> = regular): string => {
    (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set(status as never);
    fixture.detectChanges();
    const cell = tradesTable(fixture).querySelector('li.compact-row [data-col="pnl_pct"]')!;
    return cellText(cell);
  };

  it('a current error shows "refresh failed" in the collapsed row P&L cell', () => {
    const fixture = renderPhone([phoneRow({ price_error_at: '2026-10-29T14:05:00Z' })]);
    expect(pnlCellText(fixture)).toContain('refresh failed: no quote');
  });

  it('an error older than the price shows none', () => {
    const fixture = renderPhone([phoneRow({ price_error_at: '2026-10-29T13:00:00Z' })]);
    const text = pnlCellText(fixture);
    expect(text).not.toContain('refresh failed');
    expect(text).not.toMatch(/ago|last trade/);
  });

  it('a fresh price with a current error shows none', () => {
    const fixture = renderPhone([phoneRow({ price_as_of: new Date().toISOString(),
      price_error_at: new Date(Date.now() + 1000).toISOString() })]);
    expect(pnlCellText(fixture)).not.toContain('refresh failed');
  });

  it('a closed session with a current error shows none', () => {
    const fixture = renderPhone([phoneRow({ price_error_at: '2026-10-29T14:05:00Z' })]);
    expect(pnlCellText(fixture, { ...regular, session: 'closed' })).not.toContain('refresh failed');
  });
});

describe('Trades attention cues (V253-15)', () => {
  const active = (id: string, ticker = 'AAPL') =>
    row({ id, ticker, status: 'ACTIVE', exit_price: null, current_price: 105, price_as_of: AT });
  function mounted(): ComponentFixture<Trades> {
    const fixture = render();
    (fixture.componentInstance as unknown as { setDensity(d: 'full' | 'compact'): void }).setDensity('full');
    return fixture;
  }
  function answer(fixture: ComponentFixture<Trades>, items: TradeRow[]): HTMLElement {
    patchState(unprotected(TestBed.inject(TradesStore)), {
      data: { items, total: items.length, page: 1, per_page: 50 }, query: { page: 1, per_page: 50 },
    });
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('cues an unseen fill with its label; a row click marks it seen and the cue drops', () => {
    seenRaw = '[]';
    const f = mounted();
    const el = answer(f, [active('a')]);
    const tr = el.querySelector<HTMLElement>('tbody tr.row')!;
    expect([...tr.classList]).toEqual(expect.arrayContaining(['att', 'att-filled']));
    expect(tr.querySelector('.att-chip')!.textContent).toBe('Filled');
    tr.querySelector('td')!.click();
    f.detectChanges();
    expect(JSON.parse(seenRaw!)).toEqual(['filled:a']);
    expect(el.querySelector('tbody tr.row')!.classList).not.toContain('att');
  });

  it('on a first run the first answer is history; a fill on a later answer is news', () => {
    const f = mounted();
    let el = answer(f, [active('a')]);
    expect(el.querySelectorAll('tbody .att').length).toBe(0);
    el = answer(f, [active('a'), active('b', 'MSFT')]);
    const rows = el.querySelectorAll('tbody tr.row');
    expect([rows[0].classList.contains('att'), rows[1].classList.contains('att-filled')]).toEqual([false, true]);
  });

  it('a close with no cue draws nothing (CLOSED, manual)', () => {
    seenRaw = '[]';
    const el = answer(mounted(), [row({ id: 'a', close_reason: 'manual' })]);
    expect(el.querySelectorAll('tbody .att, tbody .att-chip').length).toBe(0);
  });

  it('puts Market closed and the off-screen count in the page header', () => {
    const f = mounted();
    const el = answer(f, [active('a')]);
    const header = () => el.querySelector('sb-page [page-actions]')!;
    expect([header().querySelector('.market-chip'), header().querySelector('.att-count')]).toEqual([null, null]);
    (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set({ session: 'closed', last_close_at: null,
      stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 15, stalled: false } } as never);
    TestBed.inject(AttentionService).setOffscreen('filled:x', el.querySelector('.table-body sb-data-table')!);
    f.detectChanges();
    expect(header().querySelector('sb-market-chip')!.textContent!.trim()).toBe('Market closed');
    expect(header().querySelector('.att-count')!.textContent).toContain('1 new');
  });
});

describe('Trades — the close window of a day link (v257)', () => {
  const from = '2026-11-20T00:00:00+00:00';
  const to = '2026-11-21T00:00:00+00:00';
  function withWindow(inputs: Record<string, unknown>, total = 1) {
    const fixture = render({ total, page: 1, perPage: 10 });
    for (const [key, value] of Object.entries(inputs)) fixture.componentRef.setInput(key, value);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    return { fixture, el, note: () => el.querySelector('[page-scope] .close-window'), store: TestBed.inject(TradesStore) };
  }

  it('keeps the window in the query its own effect rebuilds, so a reload stays narrowed', () => {
    const { store } = withWindow({ status: 'closed', closed_from: from, closed_to: to });
    expect(store.query()).toMatchObject({ status: 'closed', closedFrom: from, closedTo: to });
  });

  it('says which day is listed', () => {
    const { note } = withWindow({ closed_from: from, closed_to: to });
    expect(note()!.textContent).toContain('Closed on 20 Nov 2026 (UTC)');
    expect(note()!.getAttribute('role')).toBe('note');
  });

  it('shows nothing about a window when there is none', () => {
    const { note, store } = withWindow({ status: 'closed' });
    expect(note()).toBeNull();
    expect(store.query().closedFrom).toBeUndefined();
  });

  it('refuses half a window: the sentence instead of the rows, and a query the server refuses', () => {
    const { el, note, store } = withWindow({ closed_from: from });
    expect(store.query()).toMatchObject({ closedFrom: 'invalid', closedTo: 'invalid' });
    expect(el.querySelector('[page-primary] sb-data-table')).toBeNull();
    expect(el.querySelector('[page-primary] .failed')!.textContent).toContain(CLOSED_WINDOW_INVALID);
    expect(note()!.querySelector('button')!.textContent!.trim()).toBe('Remove');
  });

  it('refuses a repeated bound, which the router hands over as a list', () => {
    expect(withWindow({ closed_from: [from, from], closed_to: to }).store.query()).toMatchObject({ closedFrom: 'invalid' });
  });

  it('removes only the window, and Clear all takes it with the rest', () => {
    const { fixture, el, note } = withWindow({ closed_from: from, closed_to: to });
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    note()!.querySelector<HTMLButtonElement>('button')!.click();
    expect(navigate.mock.lastCall).toEqual([[], {
      queryParams: { closed_from: null, closed_to: null, page: null }, queryParamsHandling: 'merge',
    }]);
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('sb-toolbar > .toolbar-summary .toolbar-clear')!.click();
    expect(navigate.mock.lastCall![1]!.queryParams).toMatchObject({ status: null, closed_from: null, closed_to: null });
  });

  it('marks the Closed chip for the link\'s lower-case status', () => {
    const { fixture } = withWindow({ status: 'closed', closed_from: from, closed_to: to });
    expect(chip(fixture, 'Closed').getAttribute('aria-pressed')).toBe('true');
    expect(chip(fixture, 'All').getAttribute('aria-pressed')).toBe('false');
  });

  it('still shows an unknown status as no chip', () => {
    const { fixture } = withWindow({ status: 'expired' });
    expect(chip(fixture, 'All').getAttribute('aria-pressed')).toBe('false');
  });
});

describe('Trades — hidden filters as removable chips (v277 §2.3)', () => {
  const SM: Provider = { provide: ViewportService, useValue: viewportStub('sm') };
  /** At sm the row keeps status, columns and density; every filter after them is hidden. */
  function narrowWith(inputs: Record<string, string>) {
    const fixture = render(undefined, [SM]);
    for (const [key, value] of Object.entries(inputs)) fixture.componentRef.setInput(key, value);
    fixture.detectChanges();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const chips = () => [...el.querySelectorAll<HTMLButtonElement>('sb-toolbar .toolbar-chips .filter-chip')];
    return { fixture, el, chips, words: () => chips().map((c) => c.textContent!.trim()) };
  }

  it('names each hidden filter that is on, in the words its control shows', () => {
    const { words } = narrowWith({
      opened_from: '2026-04-01', ticker: 'AAPL', origin: 'plan', horizon: '4w', confidence: '3', tier: 'A', badge: 'WEAK', has_note: '1',
    });
    expect(words()).toEqual([
      'Opened: From 2026-04-01', 'Ticker: AAPL', 'Origin: Plan', 'Horizon: 4w', 'Confidence: Lv3', 'Tier: A', 'Badge: Weak', 'Note: Has a note',
    ]);
  });

  it('counts hidden actives on More filters and every active at the row end', () => {
    const { el, words } = narrowWith({ status: 'open', strategy: 'RSI' });
    expect(words()).toEqual(['Strategy: RSI']);
    expect(el.querySelector('.toolbar-sheet-button')!.textContent!.trim()).toBe('More filters (1)');
    expect(el.querySelector('sb-toolbar > .toolbar-summary .toolbar-active')!.textContent!.trim()).toBe('2 active');
  });

  it('removes one filter from the URL with its chip and leaves the others', () => {
    const { chips } = narrowWith({ ticker: 'AAPL', strategy: 'RSI' });
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    chips().find((chip) => chip.textContent!.includes('Ticker'))!.click();
    expect(navigate.mock.lastCall).toEqual([[], { queryParams: { ticker: null, page: null }, queryParamsHandling: 'merge' }]);
  });

  it('resets the whole status lane and both date bounds as one filter each, and ignores a non-filter', () => {
    const fixture = render();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    fixture.componentInstance.onFilterRemoved('status');
    expect(navigate.mock.lastCall![1]!.queryParams).toEqual({ status: null, outcome: null, direction: null, page: null });
    fixture.componentInstance.onFilterRemoved('dates');
    expect(navigate.mock.lastCall![1]!.queryParams).toEqual({ opened_from: null, opened_to: null, page: null });
    fixture.componentInstance.onFilterRemoved('columns');
    expect(navigate).toHaveBeenCalledTimes(2);
  });

  it('gives every filter control a reset, and Clear all resets each of them', () => {
    const notFilters = ['columns', 'density', 'export'];
    expect(Object.keys(TRADES_FILTER_RESET)).toEqual(
      TRADES_CONTROLS.map((c) => c.id).filter((id) => !notFilters.includes(id)),
    );
    const { el } = narrowWith({ ticker: 'AAPL' });
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    el.querySelector<HTMLButtonElement>('sb-toolbar > .toolbar-summary .toolbar-clear')!.click();
    expect(navigate.mock.lastCall![1]!.queryParams).toMatchObject(Object.assign({}, ...Object.values(TRADES_FILTER_RESET)));
  });
});

describe('Trades — what left the cells is in the row detail (v277 width decision)', () => {
  it('says the distances and the position words in the expansion, and Held is not a default column', () => {
    const past = { status: 'ACTIVE' as const, direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110, current_price: 94 };
    const fixture = renderPhone([row(past)]);
    const component = fixture.componentInstance as unknown as { visible(): string[]; expansionTemplate(): TemplateRef<unknown> };
    expect(component.visible()).not.toContain('held');
    const view = component.expansionTemplate().createEmbeddedView({ $implicit: row(past) });
    view.detectChanges();
    const text = view.rootNodes.map((n: Node) => n.textContent).join(' ').replace(/\s+/g, ' ');
    expect(text).toContain('To target - stop10.0% - 4.0%');
    expect(text).toContain('PositionPast stop');
  });
});
