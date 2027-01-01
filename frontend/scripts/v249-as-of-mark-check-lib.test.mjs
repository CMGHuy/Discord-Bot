import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  ACTIVITY_SELECTORS, BAR_TITLE, DEGRADED_WORDS, HOP, LONGEST_DAY, NO_TRADE_DAY, VIEWPORTS, degradedVerdict, isHeld, longDateText,
  markProblems, reflowVerdict,
} from './v249-as-of-mark-check-lib.mjs';

const box = (over = {}) => ({ right: 300, top: 20, bottom: 40, height: 20, scrollWidth: 284, clientWidth: 284, ...over });
const ok = { glyph: true, retryVisible: true };
/** v277: the heading block holds the mark alone; no title box any more. */
const measured = (over = {}) => ({
  viewport: 390, heading: box({ top: 10, bottom: 50, height: 40 }), mark: box(), lineHeight: 19,
  text: 'as of 14:05 · updating', hit: { w: 44, h: 44 }, failed: ok, ...over,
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

test('BAR_TITLE: the page heading lives in the top bar (v277 §3.1)', () => {
  assert.equal(BAR_TITLE, 'header.topbar h1.bar-title');
});

test('markProblems: the mark inside the heading, on one line, unclipped and inside the viewport', () => {
  assert.deepEqual(markProblems(measured({ mark: box({ top: 5 }) }), 'updating'), ['mark is not inside the page heading']);
  assert.deepEqual(markProblems(measured({ mark: box({ bottom: 60 }) }), 'updating'), ['mark is not inside the page heading']);
  assert.deepEqual(markProblems(measured({ mark: box({ height: 38 }) }), 'updating'), ['mark wraps onto a second line']);
  assert.deepEqual(markProblems(measured({ mark: box({ right: 420 }) }), 'updating'), ['mark runs past the viewport (420 > 390)']);
  assert.deepEqual(markProblems(measured({ mark: box({ scrollWidth: 300 }) }), 'updating'), ['mark text is clipped']);
});

test('markProblems has no title rule: a title box, even a truncated one, changes nothing (v277)', () => {
  assert.deepEqual(markProblems(measured({ h1: box({ scrollWidth: 999, right: 999 }) }), 'updating'), []);
});

test('markProblems (failed): glyph and visible Retry always, a 44 px hit area on touch widths only', () => {
  const failed = (over) => measured({ text: 'as of 09:30 · refresh failed', ...over });
  assert.deepEqual(markProblems(failed({ viewport: 768, hit: { w: 40, h: 24 } }), 'failed'), ['Retry hit area 40x24px < 44px']);
  assert.deepEqual(markProblems(failed({ viewport: 1440, hit: { w: 40, h: 24 } }), 'failed'), []);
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

test('ACTIVITY_SELECTORS opens the Live panel through the status menu, at every width', () => {
  assert.deepEqual(ACTIVITY_SELECTORS, {
    trigger: 'header.topbar button.status-trigger',
    activity: 'button.status-activity',
    panel: 'sb-drawer.activity-drawer dialog',
  });
  assert.ok(Object.isFrozen(ACTIVITY_SELECTORS));
});

test('the degraded check reads the activity drawer, never the deleted column, strip or sheet', () => {
  const source = readFileSync(new URL('./v249-as-of-mark-check.mjs', import.meta.url), 'utf8');
  for (const gone of ['aside.live-column', 'sb-live-strip', 'sb-live-sheet', 'withoutDockChoice', 'shell.dock']) {
    assert.equal(source.includes(gone), false, gone);
  }
  assert.match(source, /ACTIVITY_SELECTORS/);
});
