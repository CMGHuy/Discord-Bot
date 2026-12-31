import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  BAR_ITEMS, BAR_WIDTHS, CASES, INTERCEPTS, barVerdict, missingItems, parseBarArgs, stagedProblem, stagedSelector, tapeFixture, twoStateProblem,
} from './v277-bar-check-lib.mjs';

test('stagedProblem: the accessible name must lead with the case\'s state and name the other', () => {
  assert.equal(stagedProblem('Status: Bot down, Over cap, Uptrend, Market open', 'bot-down'), null);
  assert.equal(stagedProblem('Status: Killswitch engaged, Over cap', 'killswitch'), null);
  // The server's own trend gives a "+n" too: that must not pass for the staged pair.
  assert.match(stagedProblem('Status: Over cap, Uptrend, Market open', 'bot-down'), /not staged/);
  assert.match(stagedProblem('Status: Bot down, Uptrend', 'bot-down'), /not staged/);
  assert.match(stagedProblem('Status: Killswitch unknown, Over cap', 'killswitch'), /not staged/);
  assert.match(stagedProblem('Status: Killswitch engaged, Over cap', 'bot-down'), /not staged/);
  assert.match(stagedProblem(null, 'bot-down'), /not staged/);
});

test('stagedSelector: the status button once it names the case\'s two states', () => {
  assert.equal(stagedSelector('bot-down'), 'header.topbar button.status-trigger[aria-label^="Status: Bot down, "][aria-label*=", Over cap"]');
  assert.match(stagedSelector('killswitch'), /\[aria-label\^="Status: Killswitch engaged, "\]/);
});

const item = (name, left, right, over = {}) => ({ name, left, right, top: 6, bottom: 50, cut: null, tap: { w: right - left, h: 44 }, ...over });
const facts = (over = {}) => ({
  width: 390, bar: { left: 0, right: 390, top: 0, bottom: 56 },
  items: [item('title', 10, 120, { tap: null }), item('status', 128, 236), item('voice', 240, 284), item('search', 288, 332), item('profile', 336, 380)],
  ...over,
});
const swap = (name, over) => facts({ items: facts().items.map((i) => (i.name === name ? { ...i, ...over } : i)) });

test('the widths are the audit widths, and every item has one selector', () => {
  assert.deepEqual([...BAR_WIDTHS], [390, 640, 768, 1023, 1024, 1440]);
  assert.deepEqual(BAR_ITEMS.map((i) => i.name), ['parent link', 'title', 'index', 'status', 'voice', 'search', 'read-only badge', 'profile']);
  assert.ok(BAR_ITEMS.every((i) => i.selector.startsWith('header.topbar ')));
});

test('barVerdict: a full bar passes, its truncated title included', () => {
  assert.deepEqual(barVerdict(facts()), []);
  assert.deepEqual(barVerdict(swap('title', { cut: 'Wednesday, September 30, 2026' })), []);
});

test('barVerdict: the title is squeezed below the audit\'s floor', () => {
  assert.deepEqual(barVerdict(swap('title', { left: 10, right: 90 })), ['title is 80px, under the 96px floor']);
  assert.deepEqual(barVerdict(swap('title', { left: 24, right: 119.6 })), []);
});

test('barVerdict: an item past any edge of the bar', () => {
  assert.deepEqual(barVerdict(swap('profile', { right: 392 })), ['profile is outside the bar']);
  assert.deepEqual(barVerdict(swap('status', { bottom: 58 })), ['status is outside the bar']);
  assert.deepEqual(barVerdict(swap('profile', { right: 390.4 })), []);
});

test('barVerdict: two items over each other, touching edges allowed', () => {
  assert.deepEqual(barVerdict(swap('voice', { left: 230 })), ['status overlaps voice']);
  assert.deepEqual(barVerdict(swap('voice', { left: 236 })), []);
});

test('barVerdict: any item but the title truncated', () => {
  assert.deepEqual(barVerdict(swap('status', { cut: 'Killswitch +1' })), ['status is truncated ("Killswitch +1")']);
});

test('barVerdict: a control under 44px on touch, not with a mouse', () => {
  const small = { tap: { w: 32, h: 32 } };
  assert.deepEqual(barVerdict(swap('search', small)), ['search is a 32x32px target']);
  assert.deepEqual(barVerdict({ ...swap('search', small), width: 1023 }), ['search is a 32x32px target']);
  assert.deepEqual(barVerdict({ ...swap('search', small), width: 1024 }), []);
});

test('missingItems: a bar that dropped an item is not a passing bar', () => {
  const names = (...list) => ({ width: 390, items: list.map((name) => ({ name })) });
  const phone = ['title', 'status', 'voice', 'search', 'profile'];
  assert.deepEqual(missingItems(names(...phone), 'viewer'), []);
  assert.deepEqual(missingItems(names('title', 'status', 'search', 'profile'), 'viewer'), ['voice: 0 of 1 shown']);
  assert.deepEqual(missingItems({ ...names(...phone, 'parent link', 'index'), width: 768 }, 'viewer'), []);
  assert.deepEqual(missingItems({ ...names(...phone, 'parent link', 'index'), width: 1024 }, 'admin'), ['index: 1 of 3 shown']);
  assert.deepEqual(missingItems(names(...phone, 'parent link'), 'viewer'), ['parent link: 1 shown, 0 expected']);
});

test('the viewer badge is owed from 1024px; below, the profile lock says read-only', () => {
  const badge = BAR_ITEMS.find((i) => i.name === 'read-only badge');
  assert.deepEqual([639, 640, 767, 1023, 1024].map((width) => badge.count(width, 'viewer')), [0, 0, 0, 0, 1]);
  assert.deepEqual([639, 640, 1024].map((width) => badge.count(width, 'admin')), [0, 0, 0]);
});

test('twoStateProblem:the label must count at least one more state', () => {
  assert.equal(twoStateProblem('Killswitch engaged +1'), null);
  assert.equal(twoStateProblem('Bot down +2'), null);
  assert.match(twoStateProblem('Bot down'), /one state/);
  assert.match(twoStateProblem(null), /no status label/);
});

test('each case raises two states by editing GET answers, keeping the rest of the body', () => {
  assert.deepEqual(Object.fromEntries(Object.entries(CASES).map(([k, v]) => [k, [...v]])), { 'bot-down': ['heat', 'scan'], killswitch: ['heat', 'killswitch'] });
  assert.deepEqual(Object.values(INTERCEPTS).map((i) => i.path), ['/api/v1/live', '/api/v1/system/scan', '/api/v1/risk/killswitch']);
  const live = INTERCEPTS.heat.change({ heat: { cap_pct: 6, availability: 'unavailable' }, events: [1] });
  assert.deepEqual([live.heat.availability, live.heat.utilisation_pct > 100, live.heat.cap_pct, live.events], ['ok', true, 6, [1]]);
  assert.deepEqual(INTERCEPTS.scan.change({ bot_alive: true, running: false }), { bot_alive: false, running: false });
  assert.deepEqual(INTERCEPTS.killswitch.change({ killswitch: { on: false, at: null } }), { killswitch: { on: true, at: null } });
});

test('tapeFixture answers every symbol asked for, with no shock', () => {
  const body = tapeFixture(['^GSPC', '^VIX', 'AAPL'], Date.UTC(2026, 11, 21, 15));
  assert.deepEqual(body.rows.map((r) => r.symbol), ['^GSPC', '^VIX', 'AAPL']);
  assert.ok(body.rows.every((r) => r.price >= 10_000 && r.change_pct === -10.25));
  assert.equal(body.shock, null);
  assert.equal(body.as_of, '2026-12-21T15:00:00.000Z');
});

test('parseBarArgs: the viewer by default, an admin run by flag, anything else refused', () => {
  assert.deepEqual(parseBarArgs([]), { base: 'http://localhost:1234', out: null, session: 'viewer' });
  assert.deepEqual(parseBarArgs(['--session', 'admin', '--out', 'x']), { base: 'http://localhost:1234', out: 'x', session: 'admin' });
  assert.throws(() => parseBarArgs(['--session', 'anonymous']), /--session viewer\|admin/);
  assert.throws(() => parseBarArgs(['--width', '390']), /unknown or incomplete flag/);
});
