import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  DEGRADED_WORDS, HOP, LONGEST_DAY, NO_TRADE_DAY, VIEWPORTS, degradedVerdict, isHeld, longDateText,
  markProblems, reflowVerdict, withoutDockChoice,
} from './v249-as-of-mark-check-lib.mjs';

const box = (over = {}) => ({ right: 300, top: 20, bottom: 50, height: 30, scrollWidth: 284, clientWidth: 284, ...over });
const ok = { glyph: true, retryVisible: true };
const measured = (over = {}) => ({
  viewport: 390, h1: box(), mark: box({ top: 54 }), text: 'as of 14:05 · updating', hit: { w: 44, h: 44 }, failed: ok, ...over,
});

test('three widths, the hop page and the held read', () => {
  assert.deepEqual(VIEWPORTS.map((v) => [v.name, v.width]), [['phone', 390], ['tablet', 768], ['desktop', 1440]]);
  assert.equal(HOP, '/versions');
  assert.equal(isHeld(new URL('http://x/api/v1/calendar/pnl/day?date=2026-09-30')), true);
  assert.equal(isHeld(new URL('http://x/api/v1/calendar/pnl?month=2026-09')), false);
});

test('the two days: the longest heading, and a Sunday (no trades)', () => {
  assert.equal(longDateText(LONGEST_DAY), 'Wednesday, September 30, 2026');
  assert.equal(longDateText(NO_TRADE_DAY), 'Sunday, September 27, 2026');
});

test('markProblems: the exact copy per state', () => {
  assert.deepEqual(markProblems(measured(), 'updating'), []);
  assert.deepEqual(markProblems(measured({ text: ' as of 09:30 · refresh failed ' }), 'failed'), []);
  assert.deepEqual(markProblems(measured(), 'failed'), ['mark reads "as of 14:05 · updating", expected "as of HH:MM · refresh failed"']);
  assert.match(markProblems(measured({ text: 'as of 2:05 PM · updating' }), 'updating')[0], /mark reads/);
});

test('markProblems: title whole and inside, mark on its own line, unclipped and inside', () => {
  assert.deepEqual(markProblems(measured({ h1: box({ scrollWidth: 400 }) }), 'updating'), ['title truncated (400 > 284)']);
  assert.deepEqual(markProblems(measured({ h1: box({ right: 395 }) }), 'updating'), ['title runs past the viewport (395 > 390)']);
  assert.deepEqual(markProblems(measured({ mark: box({ top: 25 }) }), 'updating'), ['mark is not on its own line under the title']);
  assert.deepEqual(markProblems(measured({ mark: box({ top: 54, right: 420 }) }), 'updating'), ['mark runs past the viewport (420 > 390)']);
  assert.deepEqual(markProblems(measured({ mark: box({ top: 54, scrollWidth: 300 }) }), 'updating'), ['mark text is clipped']);
});

test('markProblems (failed): glyph and visible Retry always, a 44 px hit area on touch widths only', () => {
  const failed = (over) => measured({ text: 'as of 09:30 · refresh failed', ...over });
  assert.deepEqual(markProblems(failed({ viewport: 768, hit: { w: 40, h: 24 } }), 'failed'), ['Retry hit area 40x24px < 44px']);
  assert.deepEqual(markProblems(failed({ viewport: 1440, h1: box({ right: 900 }), hit: { w: 40, h: 24 } }), 'failed'), []);
  assert.deepEqual(markProblems(failed({ failed: { glyph: false, retryVisible: false } }), 'failed'),
    ['failed state has no glyph', 'no visible Retry button']);
});

test('reflowVerdict allows 1 px across the four states', () => {
  assert.equal(reflowVerdict({ empty: 70, updating: 70.5, cleared: 70, failed: 71 }), null);
  assert.match(reflowVerdict({ empty: 52, updating: 70, cleared: 52, failed: 70 }), /heading height moves by 18.0px/);
});

test('degradedVerdict looks for the exact words', () => {
  assert.equal(DEGRADED_WORDS, 'Live updates paused (polling)');
  assert.equal(degradedVerdict('Event stream Live updates paused (polling)'), null);
  assert.match(degradedVerdict('Event stream Polling (stream down)'), /does not say "Live updates paused \(polling\)"/);
});

test('withoutDockChoice drops only the stored dock choice, so the Dashboard dock takes its open default', () => {
  const body = { preferences: { 'shell.dock': { '/dashboard': false }, 'shell.tabs': [1] }, extra: 1 };
  assert.deepEqual(withoutDockChoice(body), { preferences: { 'shell.tabs': [1] }, extra: 1 });
  assert.equal(body.preferences['shell.dock']['/dashboard'], false);
  assert.deepEqual(withoutDockChoice({}), { preferences: {} });
});
