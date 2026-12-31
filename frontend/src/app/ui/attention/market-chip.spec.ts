import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketPhase, MarketStatus } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { componentCss, ruleBody } from '../testing/component-css';
import { MarketChip, marketChipText } from './market-chip';
import { PHASE_WORDS } from './phase-words';

const status = (session: MarketStatus['session'], phase?: MarketPhase): MarketStatus =>
  ({ session, ...(phase ? { phase } : {}), last_close_at: null, stale_price_s: 180,
     heartbeat: { beat_at: null, cadence_s: 15, stalled: false } });

function mountChip() {
  const live = new FakeLiveValues();
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: LiveValuesStore, useValue: live }] });
  const fixture = TestBed.createComponent(MarketChip);
  const text = () => {
    fixture.detectChanges();
    return (fixture.nativeElement as HTMLElement).querySelector('.market-chip')?.textContent?.trim() ?? null;
  };
  return { live, text };
}

describe('sb-market-chip (spec v253 D6)', () => {
  it('says Market closed while closed or in extended hours, nothing when open or unknown', () => {
    const { live, text } = mountChip();
    expect(text()).toBeNull();
    live.status.set(status('closed'));
    expect(text()).toBe('Market closed');
    live.status.set(status('extended'));
    expect(text()).toBe('Market closed');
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

describe('sb-market-chip on the v266 phase (v267 spec § 8)', () => {
  it.each([
    ['closed', 'overnight', 'Overnight'],
    ['closed', 'pause', 'Market pause'],
    ['closed', 'closed', 'Market closed'],
    ['extended', 'premarket', 'Pre-market'],
    ['extended', 'afterhours', 'After hours'],
  ] as const)('session %s, phase %s reads %s', (session, phase, label) => {
    const { live, text } = mountChip();
    live.status.set(status(session, phase));
    expect(text()).toBe(label);
  });

  it('shows nothing in the regular phase', () => {
    const { live, text } = mountChip();
    live.status.set(status('regular', 'regular'));
    expect(text()).toBeNull();
  });

  it('lets the phase win over the session, so the overnight session is never Market closed', () => {
    expect(marketChipText(status('closed', 'overnight'))).toBe('Overnight');
    expect(marketChipText(status('closed', 'overnight'))).not.toBe('Market closed');
  });

  it('falls back to the session rule for an unknown phase and for no status', () => {
    expect(marketChipText(status('closed', 'lunch' as unknown as MarketPhase))).toBe('Market closed');
    expect(marketChipText(status('regular', 'lunch' as unknown as MarketPhase))).toBeNull();
    expect(marketChipText(null)).toBeNull();
  });

  it('reads the one phase table, and no label outgrows Market closed, so every header that fits it fits the night', () => {
    const phases = (Object.keys(PHASE_WORDS) as MarketPhase[]).filter((phase) => phase !== 'regular');
    expect(phases).toHaveLength(5);
    for (const phase of phases) {
      expect(marketChipText(status('closed', phase))).toBe(PHASE_WORDS[phase].label);
      expect(PHASE_WORDS[phase].label.length).toBeLessThanOrEqual('Market closed'.length);
    }
  });
});
