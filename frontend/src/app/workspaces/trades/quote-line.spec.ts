import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { QuoteStamp } from '../../api/models';
import { quoteLabel, quoteLine } from './quote-line';

const stamp = (patch: Partial<QuoteStamp> = {}): QuoteStamp => ({
  at: '2026-10-15T13:00:01+00:00', kind: 'trade', age_s: 2.4, session: 'regular', confirmed: true,
  label: null, ...patch,
});

describe('quoteLine (v171 D2/D5)', () => {
  it('reads n/a before v171', () => {
    expect(quoteLine(null)).toBe('n/a');
    expect(quoteLine(undefined)).toBe('n/a');
  });
  it('names the kind and the time to post', () => {
    expect(quoteLine(stamp())).toBe('Live trade, 2.4 s to post');
    expect(quoteLine(stamp({ kind: 'mid', age_s: 0.8 }))).toBe('Bid/ask mid, 0.8 s to post');
    expect(quoteLine(stamp({ kind: 'yf-1m', age_s: 3 }))).toBe('Yahoo 1-min bar, 3.0 s to post');
  });
  it('adds the session outside regular hours', () => {
    expect(quoteLine(stamp({ kind: 'mid', age_s: 1.7, session: 'pre-market' })))
      .toBe('Bid/ask mid, 1.7 s to post, pre-market');
  });
  it('says the price was not confirmed live', () => {
    expect(quoteLine(stamp({ kind: 'scan', confirmed: false, session: 'pre-market' })))
      .toBe('Price not confirmed live, pre-market');
    expect(quoteLine(stamp({ kind: 'scan', confirmed: false, age_s: null }))).toBe('Price not confirmed live');
  });
  it('omits an unknown age', () => {
    expect(quoteLine(stamp({ age_s: null }))).toBe('Live trade');
  });
});

describe('quoteLabel (v262)', () => {
  it('is null before v171, before v262 and when the server has nothing to say', () => {
    expect(quoteLabel(null)).toBeNull();
    expect(quoteLabel(undefined)).toBeNull();
    expect(quoteLabel(stamp())).toBeNull();
    const pre262: QuoteStamp = { at: null, kind: 'trade', age_s: 2.4, session: 'regular', confirmed: true };
    expect(quoteLabel(pre262)).toBeNull();
    expect(quoteLabel({ ...stamp(), label: undefined })).toBeNull();
  });
  it('passes the server label through untouched', () => {
    const label = 'as of 11:35 ET (17:35 Berlin) · 7 min old';
    expect(quoteLabel(stamp({ kind: 'scan', confirmed: false, label }))).toBe(label);
    expect(quoteLabel(stamp({ label: 'last close, Fri 16 Oct' }))).toBe('last close, Fri 16 Oct');
    expect(quoteLabel(stamp({ kind: 'yf-1m', label: 'yfinance, delayed' }))).toBe('yfinance, delayed');
  });
  it('never folds the label into the first line', () => {
    expect(quoteLine(stamp({ kind: 'scan', confirmed: false, label: 'as of 11:35 ET (17:35 Berlin) · 7 min old' })))
      .toBe('Price not confirmed live');
  });
});

/* Source pins: jsdom does not lay these pages out; V171-33 checks them rendered. */
const src = (path: string) => readFileSync(join(process.cwd(), 'src/app', path), 'utf8');

describe('v171 page wiring', () => {
  it('dashboard live P&L carries its price age through sb-market-value (v201)', () => {
    expect(src('workspaces/dashboard/dashboard.ts')).toMatch(/<sb-market-value \[asOf\]="row\.price_as_of \?\? null"/);
  });
  it('watchlist price and the trade detail price tile carry their age through sb-market-value (v201)', () => {
    expect(src('workspaces/watchlist/watchlist.ts')).toMatch(/<sb-market-value \[asOf\]="row\.price_as_of \?\? null"/);
    expect(src('workspaces/trades/outcome-strip.ts')).toMatch(/<sb-market-value \[asOf\]="tile\.asOf"/);
  });
  it('trade detail and plan page show the alert price line', () => {
    expect(src('workspaces/trades/trade-detail.ts')).toContain('alertPrice: quoteLine(this.store.detail()?.quote ?? null)');
    expect(src('workspaces/plans/plan-detail.ts')).toContain('Alert price: {{ quoteLine(store.detail()?.quote ?? null) }}');
  });
  it('plan page shows the freshness label on its own wrapping row (v262)', () => {
    const page = src('workspaces/plans/plan-detail.ts');
    expect(page).toContain('@if (quoteLabel(store.detail()?.quote ?? null); as label)');
    expect(page).toContain('<span class="created quote-label">{{ label }}</span>');
    const css = src('workspaces/plans/plan-detail.component.scss');
    const rule = css.match(/\.quote-label\s*\{([^}]*)\}/);
    expect(rule?.[1]).toContain('flex-basis: 100%');
    expect(rule?.[1]).toContain('overflow-wrap: anywhere');
    expect(rule?.[1]).toContain('min-width: 0');
  });
});
