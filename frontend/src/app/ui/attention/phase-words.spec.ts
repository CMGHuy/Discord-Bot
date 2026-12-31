import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { MarketPhase, MarketStatus } from '../../api/models';
import { PHASE_WORDS, phaseOf } from './phase-words';

const status = (session: MarketStatus['session'], phase?: string): MarketStatus => ({
  session, phase: phase as MarketPhase | undefined, last_close_at: null, stale_price_s: null,
  heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
});

describe('PHASE_WORDS: the market phase in sentence case (v277 correction 6)', () => {
  it('words every phase, full and short', () => {
    expect(PHASE_WORDS).toEqual({
      regular: { label: 'Market open', short: 'Open' },
      premarket: { label: 'Pre-market', short: 'Pre' },
      afterhours: { label: 'After hours', short: 'After' },
      overnight: { label: 'Overnight', short: 'Overnight' },
      pause: { label: 'Market pause', short: 'Pause' },
      closed: { label: 'Market closed', short: 'Closed' },
    });
  });

  it('never shouts: each word is sentence case', () => {
    for (const { label, short } of Object.values(PHASE_WORDS)) {
      for (const word of [label, short]) expect(word).toBe(word.charAt(0).toUpperCase() + word.slice(1).toLowerCase());
    }
  });

  it('imports nothing from shell/ (ui/ never reaches into the shell)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/attention/phase-words.ts'), 'utf8');
    expect(source).not.toMatch(/from '[^']*shell\//);
  });
});

describe('phaseOf: the server phase, else the v253 session rule', () => {
  it.each<MarketPhase>(['overnight', 'premarket', 'regular', 'afterhours', 'pause', 'closed'])(
    'takes the server phase %s', (phase) => expect(phaseOf(status('regular', phase))).toBe(phase));
  it.each<[MarketStatus | null, MarketPhase]>([
    [status('regular'), 'regular'],
    [status('extended'), 'closed'],
    [status('closed'), 'closed'],
    [status('regular', 'lunch'), 'regular'],
    [status('closed', 'lunch'), 'closed'],
    [null, 'regular'],
  ])('reads %o as %s', (value, phase) => expect(phaseOf(value)).toBe(phase));
});
