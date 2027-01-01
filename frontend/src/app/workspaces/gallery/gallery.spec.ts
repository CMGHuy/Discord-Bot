import { readFileSync, readdirSync } from 'node:fs';
import { Segmented } from '../../ui/segmented';
import { join } from 'node:path';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { ConnectionStore } from '../../stores/connection.store';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { provideMotion } from '../../ui/motion/motion.service';
import { callSites } from '../../ui/testing/call-sites';

import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { routeHeading } from '../../testing/route-heading';
import { compactKeys, drawerKeys, openRowDrawer } from '../../ui/data-table/testing/reachability';
import { componentCss } from '../../ui/testing/component-css';
import { GALLERY_TOAST, Gallery } from './gallery';
import { ToastService } from '../../shell/toast.service';
import { ViewportService } from '../../ui/breakpoints';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { Hint } from '../../ui/hint';
import { ICON_NAMES } from '../../ui/icon';
import { PageMemoryService } from '../../routing/page-memory.service';
import { RouteTitleService } from '../../routing/route-title.service';
import { PERFORMANCE_CAVEAT, StatTile } from '../../ui/stat-tile';

// Every mounting test here builds the whole gallery: about 3 s for the first
// mount on an idle machine and 1.5 s after, past 5 s on a loaded one.
vi.setConfig({ testTimeout: 30_000, hookTimeout: 30_000 });

/** The text of the sb-hint whose aria label is `label` (A4 audit). */
function hintText(fixture: ComponentFixture<unknown>, label: string): string {
  const hint = fixture.debugElement
    .queryAll(By.directive(Hint))
    .map((debug) => debug.componentInstance as Hint)
    .find((h) => h.label() === label);
  if (!hint) throw new Error(`no sb-hint labelled "${label}"`);
  return hint.text();
}

// The gallery renders a real sb-trade-chart, and lightweight-charts asks for
// matchMedia the moment a chart exists. See the polyfill for why.
installMatchMediaPolyfill();

const UI = join(process.cwd(), 'src/app/ui');
const GALLERY = readFileSync(
  join(process.cwd(), 'src/app/workspaces/gallery/gallery.ts'),
  'utf8',
);
const GALLERY_CSS = componentCss('app/workspaces/gallery/gallery.ts');

/** Every `selector: 'sb-…'` declared under ui/, read off disk so a new
 *  primitive is caught the day it is added rather than the day someone
 *  remembers this file exists. `attr` marks the `button[sb-foo]` shape --
 *  used as `<button sb-foo>`, never `<sb-foo>`, so it needs a different
 *  check than every element-selector primitive. */
function selectors(): { name: string; attr: boolean }[] {
  const found = new Map<string, boolean>();
  const walk = (dir: string) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) { walk(full); continue; }
      if (!entry.name.endsWith('.ts') || entry.name.endsWith('.spec.ts')) continue;
      for (const [, prefix, sel] of readFileSync(full, 'utf8')
        .matchAll(/selector:\s*'((?:button\[)?)(sb-[\w-]+)\]?'/g)) {
        found.set(sel, prefix === 'button[');
      }
    }
  };
  walk(UI);
  return [...found.entries()].map(([name, attr]) => ({ name, attr })).sort((a, b) =>
    a.name.localeCompare(b.name),
  );
}

describe('the gallery shows every primitive', () => {
  for (const { name, attr } of selectors()) {
    it(`renders ${name}`, () => {
      if (attr) {
        // `<button sb-foo` (or any host element) rather than `<sb-foo`,
        // matching how an attribute-selector primitive is actually used.
        expect(GALLERY).toMatch(new RegExp(`<\\w+[^>]*\\b${name}\\b`));
      } else {
        expect(GALLERY).toContain(`<${name}`);
      }
    });
  }
});

/** Not part of the plan's given test -- there is no interactive browser in
 *  this environment to do Step 5's manual "npm start, open /ui" check, so
 *  this is the closest automated substitute: mount the real component and
 *  confirm it renders without throwing. */
describe('the gallery renders', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]),
        { provide: ConnectionStore, useValue: { marketActive: () => true } }],
    });
  });

  it('Expectancy demo hint matches the basis the book is computed on (A4 audit)', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const text = hintText(fixture, 'About expectancy');
    expect(text).toContain(PERFORMANCE_CAVEAT);
    expect(text).not.toContain('after costs');
  });

  it('mounts without throwing', () => {
    const fixture = TestBed.createComponent(Gallery);
    expect(() => fixture.detectChanges()).not.toThrow();
  });

  it('switches the sb-async demo with one sb-segmented and shows the chosen state (v277 §2.1)', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const group = el.querySelector<HTMLElement>('sb-segmented [aria-label="sb-async state"]')!;
    expect(group).not.toBeNull();
    const segments = [...group.querySelectorAll<HTMLButtonElement>('button.segment')];
    expect(segments.map((s) => s.textContent!.trim())).toEqual([
      'content', 'refreshing', 'stale', 'loading', 'error', 'empty: no-data-yet', 'empty: measured-zero',
    ]);
    expect(segments[0].getAttribute('aria-pressed')).toBe('true');
    expect(el.textContent).not.toContain('Request failed');
    segments[4].click();
    fixture.detectChanges();
    expect(segments[4].getAttribute('aria-pressed')).toBe('true');
    expect(segments[0].getAttribute('aria-pressed')).toBe('false');
    expect(el.textContent).toContain('Request failed');
  });

  it('ignores a value the sb-async demo does not list (v277 §2.1)', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const gallery = fixture.componentInstance as unknown as { asyncDemo(): string };
    const segmented = fixture.debugElement.queryAll(By.directive(Segmented))
      .map((d) => d.componentInstance as Segmented)
      .find((s) => s.label() === 'sb-async state')!;
    segmented.value.set('error');
    expect(gallery.asyncDemo()).toBe('error');
    segmented.value.set('nope');
    expect(gallery.asyncDemo()).toBe('error');
  });

  it('shows the whole icon set at each of the three sizes', () => {
    // The gallery is where a redraw is reviewed by eye: every name, at the
    // table (16), list (20) and rail (24) sizes, one wrapping row each.
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const rows = [...(fixture.nativeElement as HTMLElement).querySelectorAll('.icon-set')];
    expect(rows).toHaveLength(3);
    rows.forEach((row, index) => {
      const size = String([16, 20, 24][index]);
      const svgs = [...row.querySelectorAll('sb-icon svg')];
      expect(svgs).toHaveLength(ICON_NAMES.length);
      for (const svg of svgs) expect(svg.getAttribute('width')).toBe(size);
    });
  });

  it('exhibits every v85 primitive and representative edge states', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    for (const selector of ['sb-stat-tile', 'sb-control-bar', 'sb-gauge', 'sb-matrix',
      'sb-timeline', 'sb-freshness', 'sb-date-range']) {
      expect(element.querySelector(selector)).not.toBeNull();
    }
    expect(element.querySelectorAll('sb-stat-tile .thin').length).toBeGreaterThan(0);
    expect(element.querySelectorAll('sb-gauge .over').length).toBeGreaterThan(0);
    expect(element.querySelectorAll('sb-freshness .stale').length).toBeGreaterThan(0);
    expect(element.querySelectorAll('sb-matrix .missing').length).toBeGreaterThan(0);
  });

  it('shows both as-of mark states from local demos, leaving the page\'s own mark empty (v249)', () => {
    // Synchronous on purpose: awaiting here lets the demo chart draw a frame in
    // jsdom, which has no canvas, and lightweight-charts throws.
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    const words = (selector: string) => element.querySelector(selector)!.textContent!.replace(/\s+/g, ' ').trim();

    expect(words('[data-demo="as-of-updating"] .as-of')).toMatch(/^as of \d\d:\d\d · updating$/);
    expect(words('[data-demo="as-of-failed"] .as-of-text')).toMatch(/^as of \d\d:\d\d · refresh failed$/);
    expect(words('header.bar .heading .as-of')).toBe('');

    element.querySelector<HTMLButtonElement>('[data-demo="as-of-failed"] button.retry')!.click();
    fixture.detectChanges();
    expect(words('[data-demo="as-of-failed"] .as-of')).toMatch(/· updating$/);
    expect(TestBed.inject(PageMemoryService).served()).toBeNull();
  });

  it('renders one row per cell-contract case, with minutes in every Held value', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const table = (fixture.nativeElement as HTMLElement).querySelector('.cell-contracts')!;
    const rows = [...table.querySelectorAll('tbody tr.row')];
    const cell = (row: Element, selector: string) =>
      row.querySelector(selector)!.textContent!.replace(/\s+/g, ' ').trim();

    expect(rows).toHaveLength(4);
    expect(rows.map((r) => r.querySelector('td:last-child')!.textContent!.trim()))
      .toEqual(['4d 2h 15m', '4d 0h 5m', '3h 0m', '45m']);
    // Direction is an icon now (v240 §4): no text, the name on the cell.
    const arrowName = (row: Element) =>
      row.querySelector('sb-direction-arrow [aria-label]')!.getAttribute('aria-label');
    expect(cell(rows[0], 'sb-direction-arrow')).toBe('');
    expect(arrowName(rows[0])).toBe('Long (bullish)');
    expect(arrowName(rows[1])).toBe('Short (bearish)');
    expect(cell(rows[0], 'sb-pnl-cell')).toBe('+4.20% (+9.80 €)');
    expect(cell(rows[2], 'sb-pnl-cell')).toBe('+0.40%');
    expect(cell(rows[3], 'sb-pnl-cell')).toBe('—');
    expect(cell(rows[0], 'sb-confidence-cell')).toBe('Lv4 · 78');
    expect(cell(rows[2], 'sb-confidence-cell')).toBe('Lv5');
    expect(cell(rows[0], 'sb-plan-cell')).toContain('→');
  });
});

describe('the gallery is the v80 D6 reference', () => {
  it("shows every button variant, including v77's danger-icon", () => {
    for (const variant of ['primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'danger-icon', 'link']) {
      expect(GALLERY).toContain(`'${variant}'`);
    }
  });

  it('demos the two in-place states of sb-async (v253 §3), switched by one sb-segmented (v277 §2.1)', () => {
    expect(GALLERY).toContain(`[refreshing]="asyncDemo() === 'refreshing'"`);
    expect(GALLERY).toContain(`[stale]="asyncDemo() === 'stale'"`);
    expect(GALLERY).toContain(`<sb-segmented label="sb-async state" [options]="asyncDemoOptions"`);
    expect(GALLERY).not.toContain('(click)="asyncDemo.set(');
  });

  it('shows all nine chip tones', () => {
    for (const tone of ['neutral', 'good', 'warn', 'info', 'q1', 'q2', 'q3', 'q4', 'q5']) {
      expect(GALLERY).toContain(`'${tone}'`);
    }
  });

  it('shows every status shape and both panel-grid tracks', () => {
    for (const needle of ["'PENDING'", "'ACTIVE'", "'PARTIAL'", "'CLOSED'", 'track="narrow"', 'track="wide"']) {
      expect(GALLERY).toContain(needle);
    }
  });

  it('scrolls the numerics table in its own box and keeps the plain and kinded empty states in separate grids (v179 layout audit)', () => {
    // 6 columns plus sb-magnitude are wider than a 356px panel at 390: the table scrolls inside its panel.
    expect(GALLERY).toMatch(/<div class="numerics-scroll">\s*<table class="numerics-demo">/);
    expect(GALLERY_CSS).toMatch(/\.numerics-scroll\s*\{[^}]*overflow-x:\s*auto/);
    // Cards side by side start on one baseline only when they share a structure: a card that opens with the
    // kind tag beside one that opens with the 14px title put two first lines 4px apart.
    const grids = [...GALLERY.matchAll(/<sb-panel-grid track="narrow"[^>]*>((?:(?!<\/sb-panel-grid>)[\s\S])*?<sb-empty-state[\s\S]*?)<\/sb-panel-grid>/g)]
      .map((m) => m[1]).filter((body) => !body.includes('sb-panel '));
    const emptyGrids = grids.filter((body) => (body.match(/<sb-empty-state/g) ?? []).length > 0);
    expect(emptyGrids.length).toBeGreaterThanOrEqual(2);
    for (const body of emptyGrids) {
      const states = body.match(/<sb-empty-state[^>]*>/g)!;
      const kinded = states.filter((tag) => tag.includes('kind='));
      expect(kinded.length === 0 || kinded.length === states.length).toBe(true);
    }
  });

  it('shows both empty-state kinds, each with its reason sentence', () => {
    expect(GALLERY).toMatch(/<sb-empty-state[^>]*kind="measured-zero"[^>]*reason="[^"]+"/);
    expect(GALLERY).toMatch(/<sb-empty-state[^>]*kind="no-data-yet"[^>]*reason="[^"]+"/);
  });

  it('renders the new components in both registers', () => {
    expect(GALLERY).toContain("'register-presentation'");
    expect(GALLERY).toContain("'register-instrument'");
  });
});

describe('the gallery covers the v95 content-priority primitives', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]),
        { provide: ConnectionStore, useValue: { marketActive: () => true } }],
    });
  });

  it.each([
    ['toolbar sheet', '.toolbar-sheet-button'],
    ['toolbar chip line', '.toolbar-chips .filter-chip'],
    ['toolbar Clear all', '.toolbar-summary .toolbar-clear'],
    ['collapsed panel digest', '.panel-digest'],
    ['force-expanded panel', '.panel-problem'],
    ['row detail', 'button.detail-toggle'],
  ])('demonstrates the %s', (_name, selector) => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector(selector)).not.toBeNull();
  });

  it('demonstrates removing a hidden filter chip and Clear all (v277 §2.3)', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const words = () => [...el.querySelectorAll('.toolbar-chips .filter-chip')].map((c) => c.textContent!.trim());
    expect(words()).toEqual(['Strategy: RSI', 'Horizon: 4w']);
    expect(el.querySelector('.toolbar-summary .toolbar-active')!.textContent!.trim()).toBe('3 active');
    el.querySelector<HTMLButtonElement>('.toolbar-chips .filter-chip')!.click();
    fixture.detectChanges();
    expect(words()).toEqual(['Horizon: 4w']);
    el.querySelector<HTMLButtonElement>('.toolbar-summary .toolbar-clear')!.click();
    fixture.detectChanges();
    expect(el.querySelector('.toolbar-chips')).toBeNull();
    expect(el.querySelector('.toolbar-summary')).toBeNull();
  });
});

describe('the gallery shows the one stat tile (v179 §3.3)', () => {
  it('lays the tiles in an auto-fit grid and shows the full stack once', () => {
    expect(GALLERY_CSS).toMatch(/\.stat-grid\s*\{[^}]*repeat\(auto-fit,\s*minmax\(10rem,\s*1fr\)\)/);
    const from = GALLERY.slice(GALLERY.indexOf('<div class="stat-grid">'));
    const block = from.slice(0, from.indexOf('</div>'));
    expect(block.match(/<sb-stat-tile/g)).toHaveLength(4);
    expect(block).toMatch(/secondary="[^"]+"[^>]*hint="[^"]+"/);
  });
});

describe('the gallery shows compact rows (v179 §3.1)', () => {
  it('renders a compact-row table whose tap opens the row drawer', () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([])] });
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const table = (fixture.nativeElement as HTMLElement).querySelector('.compact-demo sb-data-table') as HTMLElement;
    expect(table.querySelectorAll('li.compact-row')).toHaveLength(2);
    openRowDrawer(table);
    fixture.detectChanges();
    expect([...compactKeys(table), ...drawerKeys(table)].sort()).toEqual(['note', 'outcome', 'pnl', 'ticker']);
  });
});

/* -- v195 §5.1 -- the gallery is the reference page for sb-page ------------- */

/** v254 §2: title -> requireHold for every rendered sb-confirm-dialog. */
const holds = (fixture: ComponentFixture<unknown>) => Object.fromEntries(
  fixture.debugElement.queryAll(By.directive(ConfirmDialog))
    .map((d) => d.componentInstance as ConfirmDialog)
    .map((d) => [d.title(), d.requireHold()]),
);

describe('the gallery is the sb-page reference (v195 §5.1, Phase 4)', () => {
  beforeEach(() => {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]),
        { provide: ConnectionStore, useValue: { marketActive: () => true } }],
    });
    TestBed.inject(RouteTitleService).set('UI gallery');
  });

  function mount() {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }

  it('demos every destructive confirm with a hold (v254 §2)', () => {
    const { fixture } = mount();
    expect(holds(fixture)).toEqual({
      'Delete this?': true,
      'Clear the demo log?': true,
      'Halt trading?': true,
      'Delete this demo row?': true,
    });
  });

  it('heads the page with the route title, and writes no h1 itself', () => {
    mount();
    expect(routeHeading()).toBe('UI gallery');
    expect(GALLERY).not.toMatch(/<h1[\s>]/);
  });

  it('fills every slot: actions, scope, KPIs, the primary reference and two secondary panels', () => {
    const { el } = mount();
    for (const slot of ['[page-actions]', '[page-scope]', '[page-kpis]', '[page-primary]']) {
      expect(el.querySelectorAll(`sb-page ${slot}`), slot).toHaveLength(1);
    }
    expect(el.querySelectorAll('sb-page [page-secondary]')).toHaveLength(2);
    expect(el.querySelector('sb-page [page-primary] sb-stat-tile .thin')).not.toBeNull();
  });

  it('demos the header action as danger-quiet, behind its confirm', () => {
    const { fixture, el } = mount();
    const button = el.querySelector<HTMLButtonElement>('sb-page [page-actions] [data-action="demo-clear"]')!;
    expect(button.classList).toContain('danger-quiet');
    expect(button.classList).not.toContain('danger');
    button.click();
    fixture.detectChanges();
    expect(el.querySelector('dialog[open]')!.textContent).toContain('Clear the demo log?');
  });

  it('shows danger for the killswitch alone and danger-quiet for housekeeping, each confirming', () => {
    const { fixture, el } = mount();
    const halt = el.querySelector<HTMLButtonElement>('[data-demo="killswitch"]')!;
    const quiet = el.querySelector<HTMLButtonElement>('[data-demo="housekeeping"]')!;
    expect(halt.classList).toContain('danger');
    expect(halt.classList).not.toContain('danger-quiet');
    expect(quiet.classList).toContain('danger-quiet');
    halt.click();
    fixture.detectChanges();
    const dialog = el.querySelector('dialog[open]')!;
    expect(dialog.textContent).toContain('Halt trading?');
    expect(dialog.querySelector('button.danger')).not.toBeNull();
  });

  it('raises one info toast from its demo button, the layout audit\'s toast case (v277 §2.6)', () => {
    const { fixture, el } = mount();
    const toasts = TestBed.inject(ToastService);
    const before = toasts.toasts().length;
    el.querySelector<HTMLButtonElement>('button[data-demo="toast"]')!.click();
    fixture.detectChanges();
    expect(toasts.toasts()).toHaveLength(before + 1);
    expect(toasts.toasts().at(-1)).toMatchObject({ kind: 'info', message: GALLERY_TOAST });
  });

  it('opens the drawer demo from a stable hook (v277 §2.6)', () => {
    const { fixture, el } = mount();
    el.querySelector<HTMLButtonElement>('button[data-demo="drawer"]')!.click();
    fixture.detectChanges();
    expect(el.querySelector('sb-drawer dialog[open]')).not.toBeNull();
  });

  it('leads the demo KPI strip with ExpR, with N and the basis, and risk in two units', () => {
    const { fixture } = mount();
    const tiles = fixture.debugElement.queryAll(By.css('[page-kpis] sb-stat-tile'))
      .map((d) => d.componentInstance as StatTile);
    expect(tiles.map((t) => t.label())).toEqual(['ExpR', 'Win rate', 'Open risk', 'Payoff ratio']);
    for (const tile of [tiles[0], tiles[1], tiles[3]]) {
      expect(tile.sample(), tile.label()).not.toBeNull();
      expect(tile.about(), tile.label()).toContain(PERFORMANCE_CAVEAT);
    }
    expect(tiles[2].value()).toMatch(/ · \d+\.\d{2}%$/);
  });

  it('demos the rail label: an anchored hint beside a link, with no trigger button', () => {
    const { el } = mount();
    const link = el.querySelector<HTMLAnchorElement>('a.rail-demo')!;
    expect(link.getAttribute('aria-label')).toBe('Dashboard');
    const hint = link.nextElementSibling!;
    expect(hint.tagName.toLowerCase()).toBe('sb-hint');
    expect(hint.querySelector('button')).toBeNull();
  });
});

/* v252 §2.1: phone panels run edge to edge. sb-panel bleeds by the 14px shell
 * gutter only, so this page's own side padding must go on a phone. */
describe('v252 §2.1: the gallery lets phone panels reach the screen edges', () => {
  it('drops the host side padding on a phone', () => {
    expect(GALLERY_CSS).toMatch(/@media \(max-width: 639px\)\s*\{\s*:host\s*\{\s*padding-inline: 0;/);
  });
});

/* v277 §2.6: the gallery's row demo; rows appear and leave at once, and the tab body swaps in place. */
describe('the gallery row and tab demo (v277 §2.6)', () => {
  let fixture: ComponentFixture<Gallery>;
  const settle = () => { fixture.detectChanges(); TestBed.tick(); };
  const demo = (): HTMLElement => (fixture.nativeElement as HTMLElement).querySelector('#motion-demo')!;
  const button = (name: string) => demo().querySelector<HTMLButtonElement>(`button[data-demo=${name}]`)!;
  const shown = () => [...demo().querySelectorAll('tbody tr.row, li.compact-row')].map((row) => row.querySelector('td, .compact-cell')!.textContent!.trim());

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({
      animationsEnabled: true,
      providers: [provideZonelessChangeDetection(), provideRouter([]), provideMotion(true),
        { provide: ConnectionStore, useValue: { marketActive: () => true } }],
    });
    fixture = TestBed.createComponent(Gallery);
    settle();
  });
  afterEach(() => vi.useRealTimers());

  it('shows the two labelled buttons and three seeded rows', () => {
    expect(button('add-row').textContent!.trim()).toBe('Add row');
    expect(button('remove-row').textContent!.trim()).toBe('Remove row');
    expect(shown()).toEqual(['AAPL', 'MSFT', 'NVDA']);
  });

  it('puts a new row on top at once, with nothing moving', () => {
    button('add-row').click();
    settle();
    expect(shown()).toEqual(['AMD', 'AAPL', 'MSFT', 'NVDA']);
    expect(demo().querySelector('[class*="row-enter"], [class*="row-leave"], [class*="row-fold"]')).toBeNull();
  });

  it('drops the top row at once', () => {
    button('remove-row').click();
    settle();
    expect(shown()).toEqual(['MSFT', 'NVDA']);
    expect(demo().textContent).not.toContain('AAPL');
  });

  it('keeps the last row', () => {
    button('remove-row').click();
    settle();
    button('remove-row').click();
    settle();
    expect(shown()).toEqual(['NVDA']);
    expect(button('remove-row').disabled).toBe(true);
  });

  it('swaps the tab body in place: no slide host, no travel, no slide class (v277 §2.6)', () => {
    const tabs = demo().querySelectorAll<HTMLButtonElement>('sb-tab-bar button[role=tab]');
    expect(tabs).toHaveLength(3);
    tabs[1].click();
    settle();
    const body = demo().querySelector<HTMLElement>('[data-demo-body]')!;
    expect(body.classList.contains('sb-tab-slide')).toBe(false);
    expect(body.hasAttribute('data-travel')).toBe(false);
    const panel = body.querySelector(':scope > [data-demo-panel=two]')!;
    expect(panel.className).not.toMatch(/slide-/);
  });
});

/* v277 §2.6: no table opts into row motion any more; the input is gone. */
describe('no row motion call site (v277 §2.6)', () => {
  it('binds rowMotion nowhere', () => {
    expect(callSites().filter(({ source }) => source.includes('rowMotion')).map(({ name }) => name)).toEqual([]);
  });
});

describe('the gallery shows the date range with its presets (v277 §2.2)', () => {
  it('draws the trigger and the four presets in its panel at 1024px', () => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]),
        { provide: ConnectionStore, useValue: { marketActive: () => true } },
        { provide: ViewportService, useValue: viewportStub('md') }],
    });
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const range = (fixture.nativeElement as HTMLElement).querySelector('sb-field sb-date-range') as HTMLElement;
    expect(range.querySelector('button.date-trigger')!.getAttribute('aria-label')).toBe('Opened: 2026-01-01 – 2026-09-12');
    expect(range.querySelectorAll('.date-panel button.date-preset')).toHaveLength(4);
  });
});
