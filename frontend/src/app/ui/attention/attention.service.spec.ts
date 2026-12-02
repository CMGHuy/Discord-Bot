import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';

import { AttentionCue } from './attention';
import { ATTENTION_STORAGE, AttentionService, SEEN_LIMIT, SEEN_STORE_KEY, SeenStorage, parseSeen } from './attention.service';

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
    expect(svc.visible(cue('stop'))).toEqual(cue('stop'));
    expect(storage.setItem).not.toHaveBeenCalled();
    svc.markSeen(cue('stop'));
    svc.markSeen(cue('near'));
    expect(stored(storage)).toEqual(['stop:p1']);
    expect([svc.visible(cue('stop')), svc.isSeen(cue('stop')), svc.visible(null)]).toEqual([null, true, null]);
    expect(svc.visible(cue('near'))).toEqual(cue('near'));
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
    expect(svc.visible(cue('stop'))).not.toBeNull();
    expect(() => svc.markSeen(cue('stop'))).not.toThrow();
    expect(svc.visible(cue('stop'))).toBeNull();
    TestBed.resetTestingModule();
    expect(service(null).visible(cue('gap'))).not.toBeNull();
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
    expect(svc.visible(cue('stop', 'a'))).not.toBeNull();
    expect(storage.setItem).not.toHaveBeenCalled();
  });
});
