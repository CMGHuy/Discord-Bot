import { componentCss } from './testing/component-css';
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { MarketStatus } from '../api/models';
import { LiveValuesStore } from '../stores/live-values.store';
import { CLOCK } from './clock';
import { PREV_CLOSE_ARIA, NO_PRICE_REASON } from './position-format';
import { PositionFigure, PositionPrice, PositionPriceRow } from './position-price';
import type { PriceKind } from './position-progress';

const FIX = JSON.parse(readFileSync(join(process.cwd(), 'src/app/testing/fixtures/v248-worst-case-row.json'), 'utf8'));
const rowOf = (name: string, o: Record<string, unknown> = {}): PositionPriceRow =>
  ({ ...FIX.base, ...FIX.rows[name], ...o }) as PositionPriceRow;
const NOW = Date.parse(FIX.now);
const regular: MarketStatus = {
  session: 'regular',
  last_close_at: '2026-11-24T21:00:00Z',
  stale_price_s: 120,
  stale_snapshot_s: 600,
  heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
} as MarketStatus;

function setup(status: MarketStatus): void {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: CLOCK, useValue: signal(NOW) },
      { provide: LiveValuesStore, useValue: { status: signal(status) } },
    ],
  });
}

function renderPrice(row: PositionPriceRow, status: MarketStatus = regular): HTMLElement {
  setup(status);
  const fixture = TestBed.createComponent(PositionPrice);
  fixture.componentRef.setInput('row', row);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

function renderFigure(value: number | null, unit: 'pct' | 'r', kind: PriceKind | null): HTMLElement {
  setup(regular);
  const fixture = TestBed.createComponent(PositionFigure);
  fixture.componentRef.setInput('value', value);
  fixture.componentRef.setInput('unit', unit);
  fixture.componentRef.setInput('kind', kind);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

describe('PositionPrice', () => {
  it('a prev-close row shows its value, a dated prev close tag with an accessible name, and no age', () => {
    const el = renderPrice(rowOf('worst_case'));
    expect(el.querySelector('.pp-value')!.textContent!.trim()).toBe('1,234.56');
    const tag = el.querySelector('.pp-tag')!;
    expect(tag.textContent!.trim()).toBe('prev close 11-24');
    expect(tag.getAttribute('aria-label')).toBe(PREV_CLOSE_ARIA);
    expect(el.querySelector('.pp')!.getAttribute('title')).toBe('Previous close, 2026-11-24 -- not a live price');
    expect(el.querySelector('.mv-age')).toBeNull();
  });
  it('the worst case keeps its error in the regular session', () => {
    expect(renderPrice(rowOf('worst_case')).querySelector('.mv-err')?.textContent).toContain('refresh failed');
  });
  it('outside the regular session the same row shows no error', () => {
    const el = renderPrice(rowOf('worst_case'), { ...regular, session: 'extended' } as MarketStatus);
    expect(el.querySelector('.mv-err')).toBeNull();
    expect(el.querySelector('.pp-tag')).not.toBeNull();
  });
  it('a stale live row shows its price through sb-market-value with the error and no prev close tag', () => {
    const el = renderPrice(rowOf('stale_live'));
    expect(el.querySelector('sb-market-value')!.textContent).toContain('131.07');
    expect(el.querySelector('.mv-err')).not.toBeNull();
    expect(el.querySelector('.pp-tag')).toBeNull();
  });
  it('a fresh live row in the regular session shows the figure alone (v277 §2.4)', () => {
    const asOf = new Date(NOW - 12_000).toISOString();
    const el = renderPrice(
      rowOf('stale_live', { price_as_of: asOf, price_error: null, price_error_at: null, current_price_stale: false }),
    );
    expect(el.querySelector('sb-market-value')!.textContent).toContain('131.07');
    expect(el.querySelector('.mv-age')).toBeNull();
    expect(el.querySelector('.mv-err')).toBeNull();
  });
  it('a held row with no price at all says so and why, never a bare dash', () => {
    const el = renderPrice(rowOf('no_price'));
    expect(el.querySelector('.pp-none')!.textContent!.trim()).toBe('no price yet');
    expect(el.querySelector('.pp-reason')!.textContent!.trim()).toBe(NO_PRICE_REASON);
    expect(el.textContent).not.toContain('—');
  });
  it('a held row with no live price but a cached close keeps the dated last-close note', () => {
    const el = renderPrice(rowOf('no_price', { last_close: 36.86, last_close_date: '2026-11-09' }));
    expect(el.querySelector('.last-close')!.textContent).toContain('36.86');
    expect(el.querySelector('.last-close')!.textContent).toContain('close 11-09');
    expect(el.querySelector('.pp-none')).toBeNull();
  });
  it('a PENDING row with no price shows no no-price note', () => {
    expect(renderPrice(rowOf('no_price', { status: 'PENDING', price_error: null })).querySelector('.pp-none')).toBeNull();
  });
  const glyph = (el: HTMLElement) => el.querySelector('.mv-age.price-old sb-icon.glyph[name="risk"]');
  const ageOf = (el: HTMLElement) => el.querySelector('.mv-age')?.textContent?.trim() ?? null;

  it('an old live row draws the warning glyph and "Old price, <age>" beside its error (v277 correction 4)', () => {
    const el = renderPrice(rowOf('stale_live'));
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

  it('holds nothing focusable, so a live update cannot move focus', () => {
    for (const name of ['worst_case', 'stale_live', 'no_price']) {
      TestBed.resetTestingModule();
      expect(renderPrice(rowOf(name)).querySelectorAll('button, a, [tabindex]').length).toBe(0);
    }
  });
});

describe('PositionFigure', () => {
  it('sb-position-figure renders the figure and a labelled suffix on prev close only', () => {
    const prev = renderFigure(-11.82, 'pct', 'prev_close');
    expect(prev.querySelector('.fig')!.textContent!.trim()).toBe('−11.82%');
    expect(prev.querySelector('.fig-suffix')!.textContent!.trim()).toBe('at prev close');
    expect(prev.querySelector('.fig-suffix')!.getAttribute('aria-label')).toBe(PREV_CLOSE_ARIA);
    TestBed.resetTestingModule();
    expect(renderFigure(1.38, 'r', 'live').querySelector('.fig-suffix')).toBeNull();
    TestBed.resetTestingModule();
    expect(renderFigure(null, 'r', 'prev_close').querySelector('.fig')!.textContent!.trim()).toBe('—');
  });
});

describe('position cells in a table row (V277-35b fix round)', () => {
  it('keeps the price, its tag and the no-price reason on one line from 640 (§2.4)', () => {
    expect(componentCss('app/ui/position-price.ts', 'sb-position-price'))
      .toMatch(/@container table \(min-width: 640px\) \{\s*:host,\s*\.pp,\s*\.last-close \{[^}]*flex-wrap:\s*nowrap/);
  });

  it('keeps a figure beside its suffix from 640', () => {
    expect(componentCss('app/ui/position-price.ts', 'sb-position-figure'))
      .toMatch(/@container table \(min-width: 640px\) \{\s*:host \{[^}]*flex-wrap:\s*nowrap/);
  });
});
