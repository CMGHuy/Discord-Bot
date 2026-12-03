import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ATTENTION_KINDS, AttentionCue, AttentionKind } from '../ui/attention/attention';
import { ATTENTION_STORAGE, AttentionService } from '../ui/attention/attention.service';
import { ATTENTION_TOAST_KIND, AttentionToasts } from './attention-toasts';
import { TOAST_MS, TOAST_VISIBLE, ToastService, isAttentionKind } from './toast.service';

const cue = (kind: AttentionKind, id: string, announce: string | null = `${kind} ${id}`): AttentionCue =>
  ({ kind, id, chip: kind.toUpperCase(), announce, assertive: kind === 'stop' || kind === 'gap' });

describe('AttentionToasts (spec v254 §4, Handoff 1)', () => {
  let attention: AttentionService;
  let toasts: ToastService;
  let bridge: AttentionToasts;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: null }],
    });
    attention = TestBed.inject(AttentionService);
    toasts = TestBed.inject(ToastService);
    bridge = TestBed.inject(AttentionToasts);
  });

  afterEach(() => {
    TestBed.resetTestingModule();
    vi.useRealTimers();
  });

  it('maps every attention kind; near and stale raise nothing', () => {
    expect(ATTENTION_TOAST_KIND).toEqual({
      new: 'alert', filled: 'fill', tp1: 'target', tp2: 'target', stop: 'stop',
      gap: 'gap', expired: 'expired', near: null, stale: null,
    });
    expect(Object.keys(ATTENTION_TOAST_KIND).sort()).toEqual([...ATTENTION_KINDS].sort());
    for (const kind of Object.values(ATTENTION_TOAST_KIND)) {
      if (kind !== null) expect(isAttentionKind(kind)).toBe(true);
    }
  });

  it('raises nothing before start()', () => {
    attention.announce(cue('filled', 'p1'));
    expect(toasts.toasts()).toEqual([]);
  });

  it('raises one toast per announced event, with its text, kind, time and trade target', () => {
    bridge.start();
    attention.announce(cue('filled', 'p1', 'AAPL entry filled'));
    expect(toasts.toasts()).toEqual([{
      id: expect.any(Number), kind: 'fill', message: 'AAPL entry filled',
      target: { kind: 'trade', id: 'p1' }, ms: TOAST_MS.fill, paused: false,
    }]);
    vi.advanceTimersByTime(TOAST_MS.fill! - 1);
    expect(toasts.toasts().length).toBe(1);
    vi.advanceTimersByTime(1);
    expect(toasts.toasts()).toEqual([]);
  });

  it('turns new into alert and tp1/tp2 into target, and keeps stop, gap and expired', () => {
    bridge.start();
    const events = [['new', 'a'], ['tp1', 'b'], ['tp2', 'c'], ['stop', 'd'], ['gap', 'e'], ['expired', 'f']] as const;
    for (const [kind, id] of events) attention.announce(cue(kind, id));
    expect(toasts.toasts().map((t) => [t.kind, t.target?.id, t.ms])).toEqual([
      ['alert', 'a', 12000], ['target', 'b', 15000], ['target', 'c', 15000],
      ['stop', 'd', 15000], ['gap', 'e', 15000], ['expired', 'f', 12000],
    ]);
  });

  it('stays silent for near, stale, kind-only cues and a repeat of an event, even after dismissal', () => {
    bridge.start();
    attention.announce(cue('near', 'a', 'AAPL near its stop'));
    attention.announce(cue('stale', 'b', 'Prices are stale'));
    attention.announce(cue('stop', '', 'kind-only'));
    attention.announce(cue('filled', 'p1'));
    expect(toasts.toasts().map((t) => t.kind)).toEqual(['fill']);
    toasts.dismiss(toasts.toasts()[0].id);
    attention.announce(cue('filled', 'p1'));
    expect(toasts.toasts()).toEqual([]);
  });

  it('subscribes once however often start() runs', () => {
    bridge.start();
    bridge.start();
    attention.announce(cue('gap', 'p1'));
    expect(toasts.toasts().length).toBe(1);
  });

  it('stacks a burst after a reload as four visible plus the rest hidden', () => {
    bridge.start();
    for (let i = 0; i < 10; i++) attention.announce(cue('filled', `p${i}`));
    expect(toasts.visible().length).toBe(TOAST_VISIBLE);
    expect(toasts.visible()[0].target).toEqual({ kind: 'trade', id: 'p9' });
    expect(toasts.hiddenCount()).toBe(6);
  });

  it('unsubscribes when its injector is destroyed', () => {
    const off = vi.fn();
    vi.spyOn(attention, 'onEvent').mockReturnValue(off);
    bridge.start();
    expect(off).not.toHaveBeenCalled();
    TestBed.resetTestingModule();
    expect(off).toHaveBeenCalledTimes(1);
  });
});
