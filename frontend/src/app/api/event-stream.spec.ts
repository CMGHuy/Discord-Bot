import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EVENT_NAMES, EventName, EventStream, POLL_FAST_MS, POLL_FAST_WINDOW_MS, POLL_SLOW_MS, SILENCE_LIMIT_MS } from './event-stream';

/* NG31 — the event stream.
 *
 * jsdom has no EventSource, which is convenient: the fake below is the
 * whole browser side of the contract, so a test can raise an event, fail a
 * connection, or fail three, without a server.
 */

class FakeEventSource {
  static instances: FakeEventSource[] = [];

  readonly listeners = new Map<string, ((event: MessageEvent) => void)[]>();
  onerror: (() => void) | null = null;
  closed = false;
  /** 0 connecting (the browser is retrying), 2 closed for good. */
  readyState = 0;

  constructor(
    readonly url: string,
    readonly init?: EventSourceInit,
  ) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(name: string, handler: (event: MessageEvent) => void): void {
    const existing = this.listeners.get(name) ?? [];
    this.listeners.set(name, [...existing, handler]);
  }

  close(): void {
    this.closed = true;
  }

  /** Deliver a frame the way the server sends it: named event, thin body,
   *  plus any extra keys (v206: `progress` on `scan`). */
  emit(name: string, seq = 1, body: object = {}): void {
    this.emitRaw(name, JSON.stringify({ seq, at: '2026-08-12T00:00:00+00:00', ...body }));
  }

  /** Deliver a frame whose data is exactly `data`, parseable or not. */
  emitRaw(name: string, data: string): void {
    const event = new MessageEvent(name, { data });
    for (const handler of this.listeners.get(name) ?? []) handler(event);
  }

  fail(): void {
    this.onerror?.();
  }

  /** A non-200 answer: the browser fails the connection and never retries. */
  refuse(): void {
    this.readyState = 2;
    this.fail();
  }

  static latest(): FakeEventSource {
    return FakeEventSource.instances[FakeEventSource.instances.length - 1];
  }

  static reset(): void {
    FakeEventSource.instances = [];
  }
}

describe('EventStream', () => {
  let stream: EventStream;

  beforeEach(() => {
    vi.useFakeTimers();
    FakeEventSource.reset();
    vi.stubGlobal('EventSource', FakeEventSource);

    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection()],
    });
    stream = TestBed.inject(EventStream);
    stream.connect();
  });

  afterEach(() => {
    stream.disconnect();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  /* -- connecting ------------------------------------------------------ */

  it('opens one credentialed connection to the events endpoint', () => {
    expect(FakeEventSource.instances).toHaveLength(1);
    expect(FakeEventSource.latest().url).toBe('/api/v1/events');
    // EventSource cannot set headers, so the cookie is the only way it can
    // authenticate at all.
    expect(FakeEventSource.latest().init?.withCredentials).toBe(true);
  });

  it('does not open a second connection', () => {
    // One stream per app: the server caps connections at 8, and a second
    // one here would spend that budget on a single tab.
    stream.connect();
    expect(FakeEventSource.instances).toHaveLength(1);
  });

  it('starts in connecting, not live', () => {
    // Claiming to be live before the server has said anything is exactly
    // the "looks live and is not" failure the indicator exists to prevent.
    expect(stream.state()).toBe('connecting');
  });

  /* -- events ---------------------------------------------------------- */

  it('emits every raised event name alongside its counter update', () => {
    const raised: string[] = [];
    stream.raised.subscribe((name) => raised.push(name));
    FakeEventSource.latest().emit('trades');
    expect(raised).toEqual(['trades']);
  });
  it('bumps the counter for the event that arrived', () => {
    const trades = stream.changes('trades');
    const account = stream.changes('account');

    FakeEventSource.latest().emit('trades');

    expect(trades()).toBe(1);
    expect(account()).toBe(0);
  });

  it('counts repeats, so a second event is a second refetch', () => {
    // A boolean would be one change here, and the second event would be
    // silently dropped by any effect watching it.
    const trades = stream.changes('trades');

    FakeEventSource.latest().emit('trades');
    FakeEventSource.latest().emit('trades');

    expect(trades()).toBe(2);
  });

  it('goes live on the first frame', () => {
    FakeEventSource.latest().emit('resync');
    expect(stream.state()).toBe('live');
  });

  it('bumps every counter on a resync', () => {
    // "Refetch everything on screen" -- the client has been away for an
    // unknown time, and thin events mean one refetch fixes any staleness.
    const counters = EVENT_NAMES.map((name) => stream.changes(name));

    FakeEventSource.latest().emit('resync');

    expect(counters.every((c) => c() === 1)).toBe(true);
  });

  it('records the last seq', () => {
    FakeEventSource.latest().emit('trades', 4812);
    expect(stream.lastSeq()).toBe(4812);
  });

  it('survives a frame it cannot parse', () => {
    // The event's meaning is its NAME; the body is a bonus.
    const trades = stream.changes('trades');
    const handlers = FakeEventSource.latest().listeners.get('trades') ?? [];
    handlers[0](new MessageEvent('trades', { data: 'not json' }));

    expect(trades()).toBe(1);
    expect(stream.state()).toBe('live');
  });

  it('does not treat a ping as a change', () => {
    // Its only job is stopping a proxy dropping an idle connection.
    const counters = EVENT_NAMES.map((name) => stream.changes(name));

    FakeEventSource.latest().emit('ping');

    expect(stream.state()).toBe('live');
    expect(counters.every((c) => c() === 0)).toBe(true);
  });

  /* -- degrading ------------------------------------------------------- */

  it('tolerates two failures in a minute', () => {
    // EventSource reconnects on its own; an occasional drop is normal and
    // must not cost the stream.
    FakeEventSource.latest().fail();
    FakeEventSource.latest().fail();

    expect(stream.state()).toBe('connecting');
    expect(FakeEventSource.latest().closed).toBe(false);
  });

  it('degrades on the third failure in a minute', () => {
    const source = FakeEventSource.latest();
    source.fail();
    source.fail();
    source.fail();

    expect(stream.state()).toBe('degraded');
    // Closed, not left retrying: its retry is unbounded, and the two
    // failures worth naming -- a 401 and the server's connection cap --
    // are both permanent, with the second made worse by retrying.
    expect(source.closed).toBe(true);
  });

  it('does not degrade on failures spread beyond the window', () => {
    FakeEventSource.latest().fail();
    vi.advanceTimersByTime(61_000);
    FakeEventSource.latest().fail();
    vi.advanceTimersByTime(61_000);
    FakeEventSource.latest().fail();

    expect(stream.state()).toBe('connecting');
  });

  it('forgets earlier failures once a frame arrives', () => {
    const source = FakeEventSource.latest();
    source.fail();
    source.fail();
    source.emit('trades'); // the connection is demonstrably working
    source.fail();
    source.fail();

    expect(stream.state()).toBe('live');
  });

  /* -- the polling fallback -------------------------------------------- */

  it('names the back-off: 15 s for two minutes, then 60 s (v249)', () => {
    expect([POLL_FAST_MS, POLL_SLOW_MS, POLL_FAST_WINDOW_MS]).toEqual([15_000, 60_000, 120_000]);
  });

  it('polls every 15 s for the first two minutes of an outage, then every 60 s', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS - 1);
    expect(trades()).toBe(0);
    vi.advanceTimersByTime(1);
    expect(trades()).toBe(1);
    vi.advanceTimersByTime(POLL_FAST_WINDOW_MS - POLL_FAST_MS);
    expect(trades()).toBe(8); // ticks at 15, 30, … 120 s
    vi.advanceTimersByTime(POLL_SLOW_MS - 1);
    expect(trades()).toBe(8);
    vi.advanceTimersByTime(1);
    expect(trades()).toBe(9);
  });

  it('bumps only the events some registered interest accepts', () => {
    const counters = new Map(EVENT_NAMES.map((name) => [name, stream.changes(name)]));
    const raised: EventName[] = [];
    stream.raised.subscribe((name) => raised.push(name));
    stream.pollInterest((event) => event === 'trades');
    stream.pollInterest((event) => event === 'account');
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS);
    for (const [name, counter] of counters) expect(counter()).toBe(name === 'trades' || name === 'account' ? 1 : 0);
    expect(raised.sort()).toEqual(['account', 'trades']);
  });

  it('polls nothing once the last interest is dropped', () => {
    const trades = stream.changes('trades');
    const stop = stream.pollInterest((event) => event === 'trades');
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(1);
    stop();
    vi.advanceTimersByTime(POLL_FAST_MS * 2);
    expect(trades()).toBe(1);
  });

  it('keeps the outage clock across a route change', () => {
    const risk = stream.changes('risk');
    const stopTrades = stream.pollInterest((event) => event === 'trades');
    degradeNow();
    vi.advanceTimersByTime(100_000);
    stopTrades();
    stream.pollInterest((event) => event === 'risk');
    vi.advanceTimersByTime(20_000);
    expect(risk()).toBe(2); // the 105 s and 120 s ticks
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(risk()).toBe(2); // the next tick is at 180 s, not 135 s
  });

  it('keeps the outage clock when a recovery attempt fails again', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    degradeNow();
    vi.advanceTimersByTime(30_000); // the recovery attempt opens a second source
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_WINDOW_MS - 30_000);
    expect(trades()).toBe(8);
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(8);
  });

  it('clears the clock on recovery, so a second outage starts a fresh 15 s window', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    degradeNow();
    vi.advanceTimersByTime(150_000);
    FakeEventSource.latest().emit('resync');
    expect(stream.state()).toBe('live');
    const afterRecovery = trades();
    vi.advanceTimersByTime(POLL_SLOW_MS);
    expect(trades()).toBe(afterRecovery);
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(afterRecovery + 1);
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(afterRecovery + 2);
  });

  it('clears the clock on disconnect, so the next connection starts a fresh 15 s window', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    degradeNow();
    vi.advanceTimersByTime(POLL_FAST_WINDOW_MS + POLL_SLOW_MS);
    stream.disconnect();
    stream.connect();
    degradeNow();
    const before = trades();
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(before + 1);
  });

  it('emits reconnects once per resync frame, before its bumps (v249)', () => {
    const order: string[] = [];
    stream.reconnects.subscribe(() => order.push('reconnect'));
    stream.raised.subscribe((name) => order.push(name));
    const source = FakeEventSource.latest();
    source.emit('resync');
    expect(order[0]).toBe('reconnect');
    expect(order).toHaveLength(1 + EVENT_NAMES.length);
    source.emit('trades');
    source.emit('ping');
    source.emit('resync');
    expect(order.filter((entry) => entry === 'reconnect')).toHaveLength(2);
  });

  it('retries the stream while degraded', () => {
    const first = FakeEventSource.latest();
    first.fail();
    first.fail();
    first.fail();
    expect(FakeEventSource.instances).toHaveLength(1);

    vi.advanceTimersByTime(30_000);

    // Otherwise one bad minute -- an admin restart, a closed laptop lid --
    // leaves the tab polling until someone thinks to reload it.
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it('stops polling when the stream comes back', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    const first = FakeEventSource.latest();
    first.fail();
    first.fail();
    first.fail();

    vi.advanceTimersByTime(30_000);
    FakeEventSource.latest().emit('resync');
    const afterRecovery = trades();
    // Read now: the wait below outlasts the silence limit, which replaces the stream.
    expect(stream.state()).toBe('live');

    vi.advanceTimersByTime(POLL_SLOW_MS * 3);

    expect(trades()).toBe(afterRecovery); // no poll ticks on top of live events
  });

  /* -- a stream that dies without saying so ----------------------------- */

  it('degrades at once when the browser gives up on the connection', () => {
    stream.pollInterest(() => true);
    // One onerror and nothing after it: counting to three would wait for
    // ever, and no store would hear another event until a reload.
    const trades = stream.changes('trades');
    const source = FakeEventSource.latest();
    source.emit('resync');
    source.refuse();

    expect(stream.state()).toBe('degraded');
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(2);
    vi.advanceTimersByTime(30_000);
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it('replaces a stream that has gone silent past the pings', () => {
    const first = FakeEventSource.latest();
    first.emit('resync');

    vi.advanceTimersByTime(SILENCE_LIMIT_MS + 15_000);

    expect(first.closed).toBe(true);
    expect(FakeEventSource.instances).toHaveLength(2);
    expect(stream.state()).toBe('connecting');
  });

  it('keeps a stream that is still pinging', () => {
    const source = FakeEventSource.latest();
    for (let i = 0; i < 12; i++) {
      source.emit('ping');
      vi.advanceTimersByTime(20_000);
    }

    expect(FakeEventSource.instances).toHaveLength(1);
    expect(source.closed).toBe(false);
  });

  it('checks for silence as soon as the tab is looked at again', () => {
    const first = FakeEventSource.latest();
    first.emit('resync');
    // A slept laptop: the clock moved on, no timer ran.
    vi.setSystemTime(Date.now() + SILENCE_LIMIT_MS + 1);

    document.dispatchEvent(new Event('visibilitychange'));

    expect(first.closed).toBe(true);
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it('leaves a fresh stream alone when the tab is looked at again', () => {
    FakeEventSource.latest().emit('resync');

    document.dispatchEvent(new Event('visibilitychange'));

    expect(FakeEventSource.instances).toHaveLength(1);
  });

  it('stops watching for silence after disconnect', () => {
    stream.disconnect();
    vi.advanceTimersByTime(SILENCE_LIMIT_MS * 3);
    document.dispatchEvent(new Event('visibilitychange'));

    expect(FakeEventSource.instances).toHaveLength(1);
  });

  it('stops watching for silence when its injector is destroyed, so no instance outlives its app', () => {
    const first = FakeEventSource.latest();

    TestBed.resetTestingModule();
    vi.setSystemTime(Date.now() + SILENCE_LIMIT_MS + 1);
    document.dispatchEvent(new Event('visibilitychange'));

    expect(first.closed).toBe(true);
    expect(FakeEventSource.instances).toHaveLength(1);
  });

  /* -- the scan payload (v206 P1-c) ------------------------------------- */

  const RECORD = {
    at: '2026-11-05T15:40:00+00:00', pct: 66, stage: 'analyzing',
    current_ticker: 'AAPL', done: 50, total: 100, qualifying_found: 3,
  };
  const PAYLOAD = { running: true, progress: RECORD };
  const scanFrame = (seq = 1) => FakeEventSource.latest().emit('scan', seq, { progress: PAYLOAD });
  const degradeNow = () => {
    const source = FakeEventSource.latest();
    source.fail();
    source.fail();
    source.fail();
  };

  it('holds nothing before the first scan frame', () => {
    expect(stream.payload('scan')()).toBeNull();
  });

  it('holds the last validated payload of a scan frame', () => {
    scanFrame(1);
    FakeEventSource.latest().emit('scan', 2, { progress: { running: true, progress: { ...RECORD, pct: 70 } } });
    expect(stream.payload('scan')()).toEqual({ running: true, progress: { ...RECORD, pct: 70 } });
  });

  it('a thin scan frame sets it back to null, so the store falls back to fetching', () => {
    scanFrame(1);
    FakeEventSource.latest().emit('scan', 2);
    expect(stream.payload('scan')()).toBeNull();
  });

  it('a malformed payload is null, and the counter still bumps', () => {
    const scan = stream.changes('scan');
    scanFrame(1);
    FakeEventSource.latest().emit('scan', 2, { progress: { running: 'yes', progress: RECORD } });
    expect(stream.payload('scan')()).toBeNull();
    expect(scan()).toBe(2);
  });

  it('an unparseable frame is null, and the counter still bumps', () => {
    const scan = stream.changes('scan');
    scanFrame(1);
    FakeEventSource.latest().emitRaw('scan', '{not json');
    expect(stream.payload('scan')()).toBeNull();
    expect(scan()).toBe(2);
  });

  it('is set before the counters move, so a reaction reads the payload it came with', () => {
    const seen: unknown[] = [];
    stream.raised.subscribe(() => seen.push(stream.payload('scan')()));
    scanFrame(1);
    expect(seen).toEqual([PAYLOAD]);
  });

  it('is cleared on resync: the client refetches everything', () => {
    scanFrame(1);
    FakeEventSource.latest().emit('resync');
    expect(stream.payload('scan')()).toBeNull();
  });

  it('is cleared on degrade, and a poll tick never brings it back', () => {
    stream.pollInterest(() => true);
    const scan = stream.changes('scan');
    scanFrame(1);
    degradeNow();
    expect(stream.payload('scan')()).toBeNull();
    vi.advanceTimersByTime(POLL_FAST_MS * 2);
    expect(scan()).toBe(3); // the frame, then two poll ticks
    expect(stream.payload('scan')()).toBeNull();
  });

  it('is cleared when the stream reconnects', () => {
    scanFrame(1);
    stream.disconnect();
    stream.connect();
    expect(FakeEventSource.instances).toHaveLength(2);
    expect(stream.payload('scan')()).toBeNull();
  });

  it('is left alone by every other event, and no other counter moves on a scan frame', () => {
    const trades = stream.changes('trades');
    const bot = stream.changes('bot');
    const scan = stream.changes('scan');
    scanFrame(1);
    FakeEventSource.latest().emit('trades', 2);
    FakeEventSource.latest().emit('ping', 3);
    expect(stream.payload('scan')()).toEqual(PAYLOAD);
    expect([trades(), bot(), scan()]).toEqual([1, 0, 1]);
  });

  it('feeds the throttled scan view exactly as before', () => {
    const slow = stream.changes('scan', { minIntervalMs: 5_000 });
    for (let i = 0; i < 5; i++) scanFrame(i + 1);
    expect(slow()).toBe(1);
    vi.advanceTimersByTime(5_000);
    expect(slow()).toBe(2);
    expect(stream.payload('scan')()).toEqual(PAYLOAD);
  });

  /* -- throttled subscription (v132) ------------------------------------ */

  it('collapses a burst into one immediate and one trailing bump', () => {
    const raw = stream.changes('scan');
    const slow = stream.changes('scan', { minIntervalMs: 30_000 });
    for (let i = 0; i < 10; i++) FakeEventSource.latest().emit('scan', i + 1);
    expect(raw()).toBe(10);
    expect(slow()).toBe(1);
    vi.advanceTimersByTime(30_000);
    expect(slow()).toBe(2);
    vi.advanceTimersByTime(60_000);
    expect(slow()).toBe(2);
  });

  it('passes a lone event straight through after a quiet interval', () => {
    const slow = stream.changes('scan', { minIntervalMs: 30_000 });
    FakeEventSource.latest().emit('scan', 1);
    vi.advanceTimersByTime(31_000);
    FakeEventSource.latest().emit('scan', 2);
    expect(slow()).toBe(2);
  });

  it('shares one throttle between subscribers of the same event and interval', () => {
    expect(stream.changes('scan', { minIntervalMs: 30_000 }))
      .toBe(stream.changes('scan', { minIntervalMs: 30_000 }));
  });

  it('cancels an overdue trailing timer when a new event releases immediately', () => {
    const slow = stream.changes('scan', { minIntervalMs: 30_000 });
    vi.setSystemTime(0);
    FakeEventSource.latest().emit('scan', 1);
    vi.setSystemTime(5_000);
    FakeEventSource.latest().emit('scan', 2);
    vi.setSystemTime(31_000);
    FakeEventSource.latest().emit('scan', 3);
    expect(slow()).toBe(2);
    vi.runOnlyPendingTimers();
    expect(slow()).toBe(2);
  });

  it('defers a pending fallback refresh while hidden until the tab returns', () => {
    stream.pollInterest(() => true);
    const slow = stream.changes('scan', { minIntervalMs: 30_000 });
    const source = FakeEventSource.latest();
    source.fail();
    source.fail();
    source.fail();
    vi.advanceTimersByTime(POLL_FAST_MS * 2);
    expect(slow()).toBe(1);

    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    vi.advanceTimersByTime(30_000);
    expect(slow()).toBe(1);
    hidden.mockReturnValue(false);
    document.dispatchEvent(new Event('visibilitychange'));
    expect(slow()).toBe(2);
    hidden.mockRestore();
  });

  it('does not poll while the document is hidden, and catches up once on return', () => {
    stream.pollInterest(() => true);
    const source = FakeEventSource.latest();
    source.fail();
    source.fail();
    source.fail();
    const trades = stream.changes('trades');
    const before = trades();
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    vi.advanceTimersByTime(POLL_FAST_MS * 3);
    expect(trades()).toBe(before);
    hidden.mockReturnValue(false);
    document.dispatchEvent(new Event('visibilitychange'));
    expect(trades()).toBe(before + 1);
    vi.advanceTimersByTime(POLL_FAST_MS); // the hidden ticks kept the chain going
    expect(trades()).toBe(before + 2);
    hidden.mockRestore();
  });

  it('closes everything on disconnect', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    const source = FakeEventSource.latest();
    source.fail();
    source.fail();
    source.fail();

    stream.disconnect();
    vi.advanceTimersByTime(POLL_SLOW_MS * 3);

    // A timer surviving teardown would keep refetching against a logged-out
    // session for as long as the tab is open.
    expect(trades()).toBe(0);
    expect(FakeEventSource.instances).toHaveLength(1);
  });
});

describe('market event (v201)', () => {
  // Merged (v268) from "sits just before feed, the last name EVENT_NAMES subscribes to" (v201)
  // and the feed event's "is the last name EVENT_NAMES subscribes to" (v227).
  it.each([
    { case: 'market sits just before feed (v201)', fromEnd: 2, name: 'market' },
    { case: 'feed is the last name it subscribes to (v227)', fromEnd: 1, name: 'feed' },
  ])('orders EVENT_NAMES so $case', ({ fromEnd, name }) => {
    expect(EVENT_NAMES[EVENT_NAMES.length - fromEnd]).toBe(name);
  });

  it('a market SSE message bumps changes(market)', () => {
    FakeEventSource.reset();
    vi.stubGlobal('EventSource', FakeEventSource);
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const stream = TestBed.inject(EventStream);
    stream.connect();
    const market = stream.changes('market');
    FakeEventSource.latest().emit('market');
    expect(market()).toBe(1);
    stream.disconnect();
    vi.unstubAllGlobals();
  });
});

describe('feed event (v227)', () => {
  it('a feed SSE message bumps changes(feed) and nothing else', () => {
    FakeEventSource.reset();
    vi.stubGlobal('EventSource', FakeEventSource);
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const stream = TestBed.inject(EventStream);
    stream.connect();
    const feed = stream.changes('feed');
    const market = stream.changes('market');
    FakeEventSource.latest().emit('feed');
    expect(feed()).toBe(1);
    expect(market()).toBe(0);
    stream.disconnect();
    vi.unstubAllGlobals();
  });
});
