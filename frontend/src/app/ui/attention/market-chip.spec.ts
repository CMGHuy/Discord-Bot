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

  it('is no box of its own, so an empty chip is not a zero-height flex item that sets the header baseline', () => {
    expect(ruleBody(componentCss('app/ui/attention/market-chip.ts'), ':host')).toContain('display: contents');
  });
});
