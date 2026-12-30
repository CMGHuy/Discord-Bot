import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AttentionCue } from './attention';
import { ANNOUNCE_CLEAR_MS, ATTENTION_STORAGE, AttentionService, SEEN_LIMIT, SEEN_STORE_KEY, SeenStorage, parseSeen } from './attention.service';

const cue = (kind: AttentionCue['kind'], id = 'p1'): AttentionCue => ({ kind, id, chip: kind, announce: null, assertive: false });
function memory(initial?: string[]) {
  const map = new Map<string, string>(initial ? [[SEEN_STORE_KEY, JSON.stringify(initial)]] : []);
  return { map, getItem: vi.fn((k: string) => map.get(k) ?? null), setItem: vi.fn((k: string, v: string) => void map.set(k, v)) };
}
function service(storage: SeenStorage | null): AttentionService {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: storage }] });
  return TestBed.inject(AttentionService);
}
const stored = (s: { map: Map<string, string> }) => JSON.parse(s.map.get(SEEN_STORE_KEY) ?? 'null');
const fail = () => { throw new Error('denied'); };

describe('AttentionService seen-store (spec v253 §2.2)', () => {
  it('writes on open, never on render; near and stale are never hidden', () => {
    const storage = memory([]);
    const svc = service(storage);
    expect(svc.isSeen(cue('stop'))).toBe(false);
    expect(storage.setItem).not.toHaveBeenCalled();
    svc.markSeen(cue('stop'));
    svc.markSeen(cue('near'));
    expect(stored(storage)).toEqual(['stop:p1']);
    expect([svc.isSeen(cue('stop')), svc.isSeen(cue('near'))]).toEqual([true, false]);
  });

  it('prunes to the last 500, a re-seen key moving to the end', () => {
    const storage = memory(Array.from({ length: SEEN_LIMIT }, (_, i) => `new:${i}`));
    const svc = service(storage);
    svc.markSeen(cue('new', '0'));
    svc.markSeen(cue('stop', 'x'));
    const keys = stored(storage) as string[];
    expect([keys.length, keys[0], ...keys.slice(-2)]).toEqual([SEEN_LIMIT, 'new:2', 'new:0', 'stop:x']);
  });

  it('survives storage that throws, none at all and a full quota: an open hides the cue until reload', () => {
    const svc = service({ getItem: fail, setItem: fail });
    svc.seedIfFirstRun([cue('stop')]);
    expect(svc.isSeen(cue('stop'))).toBe(false);
    expect(() => svc.markSeen(cue('stop'))).not.toThrow();
    expect(svc.isSeen(cue('stop'))).toBe(true);
    TestBed.resetTestingModule();
    expect(service(null).isSeen(cue('gap'))).toBe(false);
    TestBed.resetTestingModule();
    const full = { ...memory([]), setItem: vi.fn(fail) };
    const quota = service(full);
    expect(() => quota.markSeen(cue('gap'))).not.toThrow();
    expect(quota.isSeen(cue('gap'))).toBe(true);
  });

  it('syncs across tabs through the storage event; a clear empties it', () => {
    const svc = service(memory([]));
    window.dispatchEvent(new StorageEvent('storage', { key: SEEN_STORE_KEY, newValue: '["tp1:p9"]' }));
    window.dispatchEvent(new StorageEvent('storage', { key: 'other', newValue: '[]' }));
    expect(svc.isSeen(cue('tp1', 'p9'))).toBe(true);
    window.dispatchEvent(new StorageEvent('storage', { key: null, newValue: null }));
    expect(svc.seen().size).toBe(0);
  });

  it('reads anything but an array of strings as empty', () => {
    expect(['{oops', '{"a":1}'].map(parseSeen)).toEqual([[], []]);
    expect([parseSeen(null), parseSeen('["stop:a", 3, "new:b"]')]).toEqual([[], ['stop:a', 'new:b']]);
  });
});

describe('first-run seeding (Handoff 16)', () => {
  it('seeds every persistent cue all page load when the key was absent, and writes [] for none', () => {
    const storage = memory();
    const svc = service(storage);
    svc.seedIfFirstRun([]);
    expect(stored(storage)).toEqual([]);
    svc.seedIfFirstRun([cue('stop', 'a'), cue('near', 'a')]);
    svc.seedIfFirstRun([cue('expired', 'b')]);
    expect(stored(storage)).toEqual(['stop:a', 'expired:b']);
  });

  it('seeds nothing once the key exists', () => {
    const storage = memory([]);
    const svc = service(storage);
    svc.seedIfFirstRun([cue('stop', 'a')]);
    expect(svc.isSeen(cue('stop', 'a'))).toBe(false);
    expect(storage.setItem).not.toHaveBeenCalled();
  });
});

describe('AttentionService off-screen registry (spec §2.2)', () => {
  it('counts the waiting rows inside a scope and jumps to the first in document order', () => {
    const svc = service(memory([]));
    const scope = document.createElement('div');
    const [a, b, outside] = [document.createElement('p'), document.createElement('p'), document.createElement('p')];
    scope.append(a, b);
    a.scrollIntoView = vi.fn();
    b.scrollIntoView = vi.fn();
    svc.setOffscreen('stop:b', b);
    svc.setOffscreen('new:a', a);
    svc.setOffscreen('new:x', outside);
    expect([svc.offscreenIn(scope), svc.offscreen().size]).toEqual([2, 3]);
    svc.jumpTo(scope);
    expect(a.scrollIntoView).toHaveBeenCalledWith({ block: 'center', behavior: 'auto' });
    expect(b.scrollIntoView).not.toHaveBeenCalled();
    const before = svc.offscreen();
    svc.setOffscreen('new:a', a);
    expect(svc.offscreen()).toBe(before);
    svc.setOffscreen('new:a', null);
    svc.setOffscreen('stop:b', null);
    expect(svc.offscreenIn(scope)).toBe(0);
    expect(() => svc.jumpTo(scope)).not.toThrow();
  });
});

describe('AttentionService noticed rows (v277 §2.6)', () => {
  it('remembers, for this page load, that the row of a cue has been on screen; a gap and its stop share it', () => {
    const svc = service(memory([]));
    expect(svc.hasNoticed(cue('stop'))).toBe(false);
    svc.notice('stop:p1');
    expect([svc.hasNoticed(cue('stop')), svc.hasNoticed(cue('gap')), svc.hasNoticed(cue('new'))]).toEqual([true, true, false]);
    expect(svc.isSeen(cue('stop'))).toBe(false);
  });

  it('keeps no halo queue', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/attention/attention.service.ts'), 'utf8');
    expect(source).not.toMatch(/halo/i);
    expect(existsSync(join(process.cwd(), 'src/app/ui/attention/halo-queue.ts'))).toBe(false);
  });
});

describe('AttentionService announcements (spec §2.2)', () => {
  const said = (kind: AttentionCue['kind'], id: string, announce: string | null, assertive = false): AttentionCue =>
    ({ kind, id, chip: kind, announce, assertive });

  it('speaks each event once per page load, stops and gaps assertively, then clears', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const svc = service(memory([]));
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('tp1', 'b', 'MSFT TP1 hit'));
    svc.announce(said('stop', 'c', 'NVDA stop hit, −1.0R', true));
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('stale', 'd', null));
    svc.announce(said('stop', '', 'kind-only', true));
    expect([svc.politeMessage(), svc.assertiveMessage()]).toEqual(['AAPL entry filled. MSFT TP1 hit', 'NVDA stop hit, −1.0R']);
    vi.advanceTimersByTime(ANNOUNCE_CLEAR_MS);
    expect([svc.politeMessage(), svc.assertiveMessage()]).toEqual(['', '']);
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    expect(svc.politeMessage()).toBe('');
    vi.useRealTimers();
  });

  it('cancels the pending clear when the service is destroyed', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const svc = service(memory([]));
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    expect(vi.getTimerCount()).toBe(1);
    TestBed.resetTestingModule();
    expect(vi.getTimerCount()).toBe(0);
    vi.useRealTimers();
  });
});

describe('AttentionService onEvent (spec v254 §4, Handoff 1)', () => {
  const said = (kind: AttentionCue['kind'], id: string, announce: string | null, assertive = false): AttentionCue =>
    ({ kind, id, chip: kind, announce, assertive });

  afterEach(() => {
    vi.useRealTimers();
    TestBed.resetTestingModule();
  });

  it('tells a listener once per announced cue, after speaking it, until it unsubscribes', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const svc = service(memory([]));
    const heard: string[] = [];
    const spoken: string[] = [];
    const off = svc.onEvent((cue) => {
      heard.push(`${cue.kind}:${cue.id}`);
      spoken.push(`${svc.politeMessage()}|${svc.assertiveMessage()}`);
    });
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('stale', 'd', null));
    svc.announce(said('stop', '', 'kind-only', true));
    svc.announce(said('stop', 'c', 'NVDA stop hit, −1.0R', true));
    expect(heard).toEqual(['filled:a', 'stop:c']);
    expect(spoken).toEqual(['AAPL entry filled|', 'AAPL entry filled|NVDA stop hit, −1.0R']);
    off();
    svc.announce(said('tp1', 'b', 'MSFT TP1 hit'));
    expect(heard).toEqual(['filled:a', 'stop:c']);
    expect(svc.politeMessage()).toBe('AAPL entry filled. MSFT TP1 hit');
  });

  it('serves several listeners in order; one leaving keeps the other; announcing works with none', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const svc = service(memory([]));
    const order: string[] = [];
    const offFirst = svc.onEvent((cue) => order.push(`first:${cue.id}`));
    const offSecond = svc.onEvent((cue) => order.push(`second:${cue.id}`));
    svc.announce(said('gap', 'g1', 'TSLA gapped through the stop', true));
    offFirst();
    offFirst();
    svc.announce(said('expired', 'e1', 'AMD plan expired'));
    offSecond();
    expect(() => svc.announce(said('new', 'n1', 'New alert: QQQ'))).not.toThrow();
    expect(order).toEqual(['first:g1', 'second:g1', 'second:e1']);
    expect(svc.politeMessage()).toBe('AMD plan expired. New alert: QQQ');
  });
});
