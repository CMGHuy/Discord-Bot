/**
 * Pure helpers for v277-bar-check.mjs (v277 V277-66b): what the bar must hold per width, the API
 * answers that raise two states, and the verdict on what the browser measured. `node --test` covers it.
 */
import { MIN_TAP_PX, TITLE_MIN_PX, TOUCH_MAX_WIDTH } from './layout-audit-lib.mjs';
import { parseArgs } from './shell-nav-check-lib.mjs';

export { exitCode, formatResult } from './shell-nav-check-lib.mjs';

export const BAR_WIDTHS = Object.freeze([390, 640, 768, 1023, 1024, 1440]);
const EDGE_PX = 0.5;
const PHONE_BELOW = 640;
const FULL_FROM = 1024;
const one = () => 1;
const fromTablet = (width) => (width >= PHONE_BELOW ? 1 : 0);

/** §3.1's row per band. `count(width, session)` is how many must show; `tap` marks a control. */
export const BAR_ITEMS = Object.freeze([
  { name: 'parent link', selector: 'header.topbar a.parent-link', tap: true, count: fromTablet },
  { name: 'title', selector: 'header.topbar h1.bar-title', tap: false, count: one },
  { name: 'index', selector: 'header.topbar .bar-index', tap: false, count: (width) => (width >= FULL_FROM ? 3 : fromTablet(width)) },
  { name: 'status', selector: 'header.topbar button.status-trigger', tap: true, count: one },
  { name: 'voice', selector: 'header.topbar button.voice-chip', tap: true, count: one },
  { name: 'search', selector: 'header.topbar :is(button.palette-trigger, button.search-trigger)', tap: true, count: one },
  { name: 'read-only badge', selector: 'header.topbar sb-read-only-badge .badge', tap: false, count: (width, session) => (session === 'viewer' && width >= FULL_FROM ? 1 : 0) },
  { name: 'profile', selector: 'header.topbar sb-profile-menu .avatar', tap: true, count: one },
].map(Object.freeze));

/** Items the band owes and the bar does not show, or shows although the band drops them. */
export function missingItems(facts, session) {
  return BAR_ITEMS.flatMap(({ name, count }) => {
    const expected = count(facts.width, session);
    const shown = facts.items.filter((i) => i.name === name).length;
    if (shown === expected) return [];
    return [shown < expected ? `${name}: ${shown} of ${expected} shown` : `${name}: ${shown} shown, ${expected} expected`];
  });
}

const outside = (i, bar) => i.left < bar.left - EDGE_PX || i.right > bar.right + EDGE_PX || i.top < bar.top - EDGE_PX || i.bottom > bar.bottom + EDGE_PX;
const overlap = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > EDGE_PX && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > EDGE_PX;
const small = (i, width) => width <= TOUCH_MAX_WIDTH && i.tap !== null && Math.min(i.tap.w, i.tap.h) < MIN_TAP_PX - EDGE_PX;

/** The audit's title floor: the title may ellipsise, never below it. */
const squeezed = (i) => i.name === 'title' && i.right - i.left < TITLE_MIN_PX - EDGE_PX;

/** Every defect on `{ width, bar, items }`; items `{ name, left, right, top, bottom, cut, tap }`, where `cut` is a
 *  truncated text inside the item or null and `tap` its hit box (null: not a control). Only the title may be cut. */
export function barVerdict({ width, bar, items }) {
  return [
    ...items.filter((i) => outside(i, bar)).map((i) => `${i.name} is outside the bar`),
    ...items.flatMap((a, n) => items.slice(n + 1).filter((b) => overlap(a, b)).map((b) => `${a.name} overlaps ${b.name}`)),
    ...items.filter((i) => i.cut !== null && i.name !== 'title').map((i) => `${i.name} is truncated ("${i.cut}")`),
    ...items.filter(squeezed).map((i) => `title is ${Math.round(i.right - i.left)}px, under the ${TITLE_MIN_PX}px floor`),
    ...items.filter((i) => small(i, width)).map((i) => `${i.name} is a ${Math.round(i.tap.w)}x${Math.round(i.tap.h)}px target`),
  ];
}

export function twoStateProblem(label) {
  if (!label) return 'no status label';
  return /\+\d+$/.test(label) ? null : `the status label "${label}" shows one state, two were raised`;
}

/** The GET answers a case edits; the rest of each body stays the server's. */
export const INTERCEPTS = Object.freeze({
  heat: { path: '/api/v1/live', change: (body) => ({ ...body, heat: { ...body.heat, availability: 'ok', reason: null, open_pct: 6.4, utilisation_pct: 106.7 } }) },
  scan: { path: '/api/v1/system/scan', change: (body) => ({ ...body, bot_alive: false }) },
  killswitch: { path: '/api/v1/risk/killswitch', change: (body) => ({ ...body, killswitch: { ...body.killswitch, on: true } }) },
});
/** Two states each: over the cap plus the worst (longest label) or second-worst state. */
export const CASES = Object.freeze({ 'bot-down': ['heat', 'scan'], killswitch: ['heat', 'killswitch'] });

/** The full labels each case stages, the top one first. The server's trend alone gives a "+n", so a count proves nothing. */
const RAISED = Object.freeze({ 'bot-down': ['Bot down', 'Over cap'], killswitch: ['Killswitch engaged', 'Over cap'] });

/** The status button once its accessible name (every full label, at every width) names the case's two states. */
export function stagedSelector(kase) {
  const [top, other] = RAISED[kase];
  return `header.topbar button.status-trigger[aria-label^="Status: ${top}, "][aria-label*=", ${other}"]`;
}

/** The same rule as a verdict on the accessible name the browser showed. */
export function stagedProblem(accessibleName, kase) {
  const [top, other] = RAISED[kase];
  const names = (accessibleName ?? '').replace(/^Status: /, '').split(', ');
  return names[0] === top && names.includes(other) ? null : `${kase} is not staged: the status button says "${accessibleName}"`;
}

/** A `/market/tape` body with a wide figure for every symbol asked for, and no shock. */
export function tapeFixture(symbols, nowMs) {
  const at = new Date(nowMs).toISOString();
  return {
    as_of: at, shock: null,
    rows: symbols.map((symbol) => ({
      symbol, price: 24_812.35, change_pct: -10.25, context_kind: null, context_label: null, sort_rank: 2, age_s: 5, price_as_of: at,
    })),
  };
}

export function parseBarArgs(argv) {
  const at = argv.indexOf('--session');
  const session = at < 0 ? 'viewer' : argv[at + 1];
  if (!['viewer', 'admin'].includes(session)) throw new Error('--session viewer|admin');
  return { ...parseArgs(at < 0 ? argv : argv.filter((_, i) => i !== at && i !== at + 1)), session };
}
