import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { LiveHeat } from '../../api/models';
import { STALE_AFTER_SEC } from '../../ui/freshness';
import {
  DOCK_DEFAULT_OPEN, DOCK_PREF_KEY, KILLSWITCH_WORDS, LiveWarning, LiveWarningInput, StatusEntry, StatusInput, StatusKind,
  alarmFor, awaitingText, dockDefaultOpen, heatStripText, heatTone, isStale, liveTime, liveWarnings, readDockOpen,
  statusEntries, warningLabel, writeDockOpen,
} from './live-state';

const NOW = new Date('2026-10-29T13:00:00Z');            // 14:00 in Berlin (CET)
const ago = (min: number) => new Date(NOW.getTime() - min * 60_000).toISOString();
const calm: LiveWarningInput = { utilisationPct: 50, lastSuccess: ago(2), now: NOW, streamState: 'live', botAlive: true, killswitchOn: false, sessionActive: true };
const heat = (over: Partial<LiveHeat> = {}): LiveHeat => ({
  availability: 'ok', as_of: ago(0), reason: null, open_pct: 4.2, cap_pct: 6, utilisation_pct: 70, open_amount: 2010.4,
  cap_amount: 2893, headroom_pct: 1.8, headroom_amount: 883, balance: 48210, includes_resting: true, ...over,
});

describe('the stale rule (one 900 s rule, ui/freshness.ts)', () => {
  it('exports 900 s and freshness.ts uses it as its default', () => {
    expect(STALE_AFTER_SEC).toBe(900);
    expect(readFileSync(join(process.cwd(), 'src/app/ui/freshness.ts'), 'utf8')).toContain('input<number>(STALE_AFTER_SEC)');
  });
  it.each([[null, true], ['not a time', true], [ago(14), false], [ago(15), false], [ago(16), true]])(
    'isStale(%s) is %s', (at, stale) => expect(isStale(at, NOW)).toBe(stale));
  it('takes another window when given one', () => expect(isStale(ago(3), NOW, 60)).toBe(true));
});

describe('heatTone: amber from 80 %, over above 100 %, never clamped', () => {
  it.each([[null, 'unknown'], [Number.NaN, 'unknown'], [0, 'ok'], [79.9, 'ok'], [80, 'near'], [100, 'near'], [100.1, 'over'], [130, 'over']])(
    '%s -> %s', (pct, tone) => expect(heatTone(pct as number | null)).toBe(tone));
});

describe('liveWarnings', () => {
  it('raises nothing on a calm book', () => expect(liveWarnings(calm)).toEqual([]));
  it.each<[Partial<LiveWarningInput>, LiveWarning[]]>([
    [{ utilisationPct: 85 }, ['heat-near-cap']],
    [{ utilisationPct: 130 }, ['over-cap']],
    [{ lastSuccess: ago(20) }, ['stale']],
    [{ lastSuccess: null }, ['stale']],
    [{ streamState: 'degraded' }, ['disconnected']],
    [{ streamState: 'dead' }, ['disconnected']],
    [{ streamState: 'connecting' }, []],
    [{ botAlive: false }, ['bot-down']],
    [{ killswitchOn: true }, ['killswitch']],
    [{ killswitchOn: null }, []],
  ])('%o -> %o', (change, expected) => expect(liveWarnings({ ...calm, ...change })).toEqual(expected));
  it('raises no stale warning outside the scan session, however old the last scan', () => {
    expect(liveWarnings({ ...calm, sessionActive: false, lastSuccess: ago(3000) })).toEqual([]);
    expect(liveWarnings({ ...calm, sessionActive: false, lastSuccess: null })).toEqual([]);
  });
  it('still raises stale when the session is unknown (an older bot without the field)', () => {
    expect(liveWarnings({ ...calm, sessionActive: null, lastSuccess: ago(20) })).toEqual(['stale']);
  });
  it('raises no stale alarm before /health answers', () => {
    expect(liveWarnings({ ...calm, botAlive: null, lastSuccess: null })).toEqual([]);
  });
  it('lists every warning at once, in the fixed order', () => {
    expect(liveWarnings({ utilisationPct: 101, lastSuccess: ago(300), now: NOW, streamState: 'dead', botAlive: false, killswitchOn: true, sessionActive: true }))
      .toEqual(['over-cap', 'stale', 'disconnected', 'bot-down', 'killswitch']);
  });
  it('names each warning', () => {
    expect((['heat-near-cap', 'over-cap', 'stale', 'disconnected', 'bot-down', 'killswitch'] as LiveWarning[]).map(warningLabel))
      .toEqual(['Heat near cap', 'Over cap', 'Data stale', 'Disconnected', 'Bot down', 'Killswitch active']);
  });
});

describe('alarmFor: the top bar alarm, in exactly three conditions', () => {
  const base = { lastSuccess: ago(2), now: NOW, streamState: 'live' as const, botAlive: true, sessionActive: true };
  it('is null when nothing is wrong, and before /health answers', () => {
    expect(alarmFor(base)).toBeNull();
    expect(alarmFor({ ...base, botAlive: null, lastSuccess: null })).toBeNull();
  });
  it.each([[16, 'Data stale 16 min'], [59, 'Data stale 59 min'], [300, 'Data stale 5h'], [3000, 'Data stale 2d']])(
    'words a %s-minute-old success as %s', (min, text) => expect(alarmFor({ ...base, lastSuccess: ago(min) })).toEqual({ kind: 'stale', text }));
  it('words a missing success as plain Data stale', () => {
    expect(alarmFor({ ...base, lastSuccess: null })).toEqual({ kind: 'stale', text: 'Data stale' });
  });
  it('raises no stale alarm outside the scan session (evenings, weekends)', () => {
    expect(alarmFor({ ...base, sessionActive: false, lastSuccess: ago(3000) })).toBeNull();
    expect(alarmFor({ ...base, sessionActive: false, lastSuccess: ago(300), botAlive: false })).toEqual({ kind: 'bot-down', text: 'Bot down' });
  });
  it('puts bot-down over disconnected over stale', () => {
    const all = { ...base, lastSuccess: ago(60), streamState: 'dead' as const, botAlive: false };
    expect(alarmFor(all)).toEqual({ kind: 'bot-down', text: 'Bot down' });
    expect(alarmFor({ ...all, botAlive: true })).toEqual({ kind: 'disconnected', text: 'Disconnected' });
  });
});

describe('heatStripText', () => {
  it('reads dollars, then percent against the cap', () => expect(heatStripText(heat(), '$')).toBe('Heat 2,010 $ · 4.2% / 6%'));
  it('adds Over cap above 100 % and never clamps', () => {
    expect(heatStripText(heat({ open_amount: 3100, open_pct: 7.8, utilisation_pct: 130 }), '$')).toBe('Heat 3,100 $ · 7.8% / 6% · Over cap');
    expect(heatStripText(heat({ utilisation_pct: 100 }), '€')).toBe('Heat 2,010 € · 4.2% / 6%');
  });
  it.each([['null', null], ['unavailable', heat({ availability: 'unavailable' })], ['no amount', heat({ open_amount: null })],
    ['no cap', heat({ cap_pct: null })]])('prints Heat — for %s', (_, value) => expect(heatStripText(value, '$')).toBe('Heat —'));
});

describe('liveTime', () => {
  it('prints Berlin time and the age', () => expect(liveTime(ago(6), NOW)).toBe('13:54 · 6m ago'));
  it('crosses into summer time correctly', () => {
    expect(liveTime('2026-07-01T07:00:00Z', new Date('2026-07-01T12:00:00Z'))).toBe('09:00 · 5h ago');
  });
  it.each([[null], [''], ['garbage']])('prints — for %s', (iso) => expect(liveTime(iso, NOW)).toBe('—'));
});

describe('the dock preference (shell.dock, keyed by destination)', () => {
  it('opens on Dashboard and Risk only by default', () => {
    expect([...DOCK_DEFAULT_OPEN]).toEqual(['/dashboard', '/risk']);
    expect(['/dashboard', '/risk', '/trades', '/insights', '/system', null].map(dockDefaultOpen))
      .toEqual([true, true, false, false, false, false]);
  });
  it('reads a stored boolean, else the fallback', () => {
    const prefs = { [DOCK_PREF_KEY]: { '/trades': true, '/risk': 'yes' } };
    expect(readDockOpen(prefs, '/trades', false)).toBe(true);
    expect(readDockOpen(prefs, '/risk', true)).toBe(true);
    expect(readDockOpen(prefs, '/watchlist', false)).toBe(false);
    for (const junk of [null, 'open', ['/trades'], 7]) {
      expect(readDockOpen({ [DOCK_PREF_KEY]: junk }, '/trades', false), String(junk)).toBe(false);
    }
    expect(readDockOpen({}, '/dashboard', true)).toBe(true);
  });
  it('writes a new object, keeping other keys and destinations', () => {
    const before = { 'x.other': 1, [DOCK_PREF_KEY]: { '/risk': false } };
    const after = writeDockOpen(before, '/trades', true);
    expect(after).toEqual({ 'x.other': 1, [DOCK_PREF_KEY]: { '/risk': false, '/trades': true } });
    expect(before[DOCK_PREF_KEY]).toEqual({ '/risk': false });
    expect(writeDockOpen({ [DOCK_PREF_KEY]: 'junk' }, '/risk', true)).toEqual({ [DOCK_PREF_KEY]: { '/risk': true } });
  });
});

/* -- v277 §3.2: the status button's states ------------------------------ */

const calmStatus: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: ago(2), now: NOW.getTime(), sessionActive: true,
  utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
/** The states that need attention (ranks 1-8); the phase entry (rank 9, V277-59b) is left out,
 *  so these tests hold before and after it lands. */
const raised = (change: Partial<StatusInput> = {}): StatusKind[] =>
  statusEntries({ ...calmStatus, ...change }).filter((e) => e.rank < 9).map((e) => e.kind);
const entryOf = (change: Partial<StatusInput>, kind: StatusKind): StatusEntry | undefined =>
  statusEntries({ ...calmStatus, ...change }).find((e) => e.kind === kind);

describe('statusEntries: ranks 1, 2, 3, 6 and 7 (v277 §3.2, corrections 4 and 7)', () => {
  it('raises nothing on a calm book', () => expect(raised()).toEqual([]));

  it.each<[Partial<StatusInput>, StatusKind[]]>([
    [{ killswitch: 'engaged' }, ['killswitch-engaged']],
    [{ killswitch: 'unknown' }, ['killswitch-unknown']],
    [{ botAlive: false }, ['bot-down']],
    [{ streamState: 'dead' }, ['disconnected']],
    [{ streamState: 'degraded' }, ['stale']],
    [{ streamState: 'connecting' }, []],
    [{ lastSuccess: ago(20) }, ['stale']],
    [{ lastSuccess: null }, ['stale']],
    [{ utilisationPct: 85 }, ['near-cap']],
    [{ utilisationPct: 100 }, ['near-cap']],
    [{ utilisationPct: 100.1 }, ['over-cap']],
    [{ utilisationPct: null }, []],
  ])('%o -> %o', (change, expected) => expect(raised(change)).toEqual(expected));

  it('splits the stream: only dead is Disconnected, degraded reads Data stale', () => {
    expect(entryOf({ streamState: 'dead' }, 'disconnected')?.label).toBe('Disconnected');
    expect(entryOf({ streamState: 'degraded' }, 'disconnected')).toBeUndefined();
    expect(entryOf({ streamState: 'degraded' }, 'stale')?.label).toBe('Data stale');
  });

  it('raises one Data stale for a degraded stream and an old scan together', () => {
    expect(raised({ streamState: 'degraded', lastSuccess: ago(20) })).toEqual(['stale']);
  });

  it('raises no scan staleness outside the scan session, nor before /health answers', () => {
    expect(raised({ sessionActive: false, lastSuccess: ago(3000) })).toEqual([]);
    expect(raised({ botAlive: null, lastSuccess: null })).toEqual([]);
  });

  it('takes the clock as epoch milliseconds', () => {
    expect(raised({ now: NOW.getTime() + 20 * 60_000 })).toEqual(['stale']);
  });

  it('lists every state at once, worst first', () => {
    expect(raised({ killswitch: 'engaged', botAlive: false, streamState: 'dead', lastSuccess: ago(300), utilisationPct: 130 }))
      .toEqual(['killswitch-engaged', 'bot-down', 'disconnected', 'stale', 'over-cap']);
  });

  it.each<[Partial<StatusInput>, StatusKind, Omit<StatusEntry, 'kind'>]>([
    [{ killswitch: 'engaged' }, 'killswitch-engaged', { rank: 1, label: 'Killswitch engaged', short: 'Killswitch', banner: true }],
    [{ killswitch: 'unknown' }, 'killswitch-unknown', { rank: 1, label: 'Killswitch unknown', short: 'Killswitch', banner: true }],
    [{ botAlive: false }, 'bot-down', { rank: 2, label: 'Bot down', short: 'Bot down', banner: true }],
    [{ streamState: 'dead' }, 'disconnected', { rank: 3, label: 'Disconnected', short: 'Offline', banner: true }],
    [{ streamState: 'degraded' }, 'stale', { rank: 6, label: 'Data stale', short: 'Stale', banner: false }],
    [{ utilisationPct: 130 }, 'over-cap', { rank: 7, label: 'Over cap', short: 'Over cap', banner: false }],
    [{ utilisationPct: 85 }, 'near-cap', { rank: 7, label: 'Near cap', short: 'Near cap', banner: false }],
  ])('words %o as %s', (change, kind, words) => expect(entryOf(change, kind)).toEqual({ kind, ...words }));
});

describe('the status menu rows worded here (v277 §3.2)', () => {
  it('words the killswitch row in each state', () => {
    expect(KILLSWITCH_WORDS).toEqual({ engaged: 'Killswitch engaged', unknown: 'Killswitch unknown', off: 'Killswitch off' });
  });
  it.each<[number | null, string]>([[null, 'Orders waiting —'], [0, 'No orders waiting'], [1, '1 order waiting'], [3, '3 orders waiting']])(
    'awaitingText(%s) is %s', (count, text) => expect(awaitingText(count)).toBe(text));
});
