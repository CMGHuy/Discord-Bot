import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { PositionCard, PositionFigures, positionRows } from './position-card';

const LABEL = 'as of 11:35 ET (17:35 Berlin) · 7 min old';
const base: PositionFigures = { status: 'ACTIVE', shares: 3, positionValue: 300, riskOfLoss: 7.47, openProfitToStop: 12.5,
  sizingMode: 'risk', gapP90Pct: 1.25, gapFragile: false, tp1Pct: 50, breakevenTriggerPct: 60,
  trailAtrMult: 1.5, expiresOn: '2026-10-20', timeExitOn: '2026-10-21', holdCapBars: 10,
  alertPrice: 'Price not confirmed live' };

const alertRow = (f: PositionFigures) => positionRows(f).find(r => r.label === 'Alert price');

describe('position card: quote freshness label (v262)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('puts the label under the alert price', () => {
    expect(alertRow({ ...base, alertPriceLabel: LABEL })).toMatchObject({ value: 'Price not confirmed live', sub: LABEL });
    expect(alertRow({ ...base, alertPriceLabel: 'last close, Fri 16 Oct' })?.sub).toBe('last close, Fri 16 Oct');
  });

  it('shows no sub line without a label', () => {
    expect(alertRow(base)?.sub).toBeNull();
    expect(alertRow({ ...base, alertPriceLabel: null })?.sub).toBeNull();
  });

  it('never shows a label without the alert price row', () => {
    const noPrice: Partial<PositionFigures> = { ...base };
    delete noPrice.alertPrice;
    expect(alertRow({ ...noPrice, alertPriceLabel: LABEL } as PositionFigures)).toBeUndefined();
  });

  it('renders the label as the row sub line', () => {
    const f = TestBed.createComponent(PositionCard);
    f.componentRef.setInput('figures', { ...base, alertPriceLabel: LABEL });
    f.detectChanges();
    const row = (f.nativeElement as HTMLElement).querySelector('[data-row="Alert price"]')!;
    expect(row.querySelector('.num')!.textContent!.trim()).toBe('Price not confirmed live');
    expect(row.querySelector('.row-sub')!.textContent!.trim()).toBe(LABEL);
  });
});

/* Source pins: jsdom does not lay the page out; the rendered check is at 390, 768 and 1440. */
const src = (path: string) => readFileSync(join(process.cwd(), 'src/app', path), 'utf8');

describe('trade page wiring and wrap rules (v262)', () => {
  it('the trade page passes the server label to the position card', () => {
    const page = src('workspaces/trades/trade-detail.ts');
    expect(page).toContain('alertPrice: quoteLine(this.store.detail()?.quote ?? null)');
    expect(page).toContain('alertPriceLabel: quoteLabel(this.store.detail()?.quote ?? null)');
  });

  it('the card wraps long sub lines instead of overflowing', () => {
    const css = src('workspaces/trades/position-card.component.scss');
    expect(css.match(/:host\s*\{([^}]*)\}/)?.[1]).toContain('overflow-wrap: anywhere');
    expect(css.match(/:host\s*\{([^}]*)\}/)?.[1]).toContain('min-width: 0');
    expect(css.match(/\.row-sub\s*\{([^}]*)\}/)?.[1]).toContain('display: block');
    expect(css.match(/dt,\s*dd\s*\{([^}]*)\}/)?.[1]).toContain('min-width: 0');
  });
});
