import { Component, WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EventStream } from '../api/event-stream';
import { TRADE_EVENT_DEBOUNCE_MS, reloadOnTradeEvents } from './trade-events';

/** The one EventStream method the helper reads, with a way to raise events. */
class FakeEventStream {
  readonly counters = new Map<string, WritableSignal<number>>();
  changes(name: string): WritableSignal<number> {
    if (!this.counters.has(name)) this.counters.set(name, signal(0));
    return this.counters.get(name)!;
  }
  raise(name: string): void {
    this.changes(name).update((n) => n + 1);
  }
}

const load = vi.fn();

@Component({ selector: 'sb-host', template: '' })
class Host {
  constructor() {
    reloadOnTradeEvents({ load });
  }
}

describe('reloadOnTradeEvents', () => {
  let events: FakeEventStream;

  beforeEach(() => {
    vi.useFakeTimers();
    load.mockReset();
    events = new FakeEventStream();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: EventStream, useValue: events }],
    });
  });

  afterEach(() => vi.useRealTimers());

  function mount() {
    const f = TestBed.createComponent(Host);
    f.detectChanges();
    return f;
  }

  function settle(f: ReturnType<typeof mount>): void {
    f.detectChanges();
    vi.advanceTimersByTime(TRADE_EVENT_DEBOUNCE_MS);
  }

  it('does not reload on mount: the owner\'s own setQuery is the first load', () => {
    const f = mount();
    settle(f);
    expect(load).not.toHaveBeenCalled();
  });

  it('reloads once a trades event has settled', () => {
    const f = mount();
    events.raise('trades');
    f.detectChanges();
    expect(load).not.toHaveBeenCalled();
    vi.advanceTimersByTime(TRADE_EVENT_DEBOUNCE_MS);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it('collapses a burst of trades events into one reload', () => {
    const f = mount();
    events.raise('trades');
    f.detectChanges();
    events.raise('trades');
    f.detectChanges();
    settle(f);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it('reloads again for a later, separate event', () => {
    const f = mount();
    events.raise('trades');
    settle(f);
    events.raise('trades');
    settle(f);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it('ignores other event types', () => {
    const f = mount();
    events.raise('account');
    events.raise('market');
    settle(f);
    expect(load).not.toHaveBeenCalled();
  });

  it('stops reloading once its owner is destroyed', () => {
    const f = mount();
    f.destroy();
    events.raise('trades');
    vi.advanceTimersByTime(TRADE_EVENT_DEBOUNCE_MS);
    expect(load).not.toHaveBeenCalled();
  });
});
