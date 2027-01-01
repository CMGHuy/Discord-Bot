// node --test frontend/scripts/layout-audit-lib.test.mjs
// The pure half of the v179 layout audit. The browser half (layout-audit.mjs)
// is exercised by a real run against a local replica (plan task V179-20).
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { describe, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  CHECKS, FROZEN_CHECKS, MID_TRANSITION_CHECKS, MID_TRANSITION_FRACTION, appPrefix, defaultOutName, freezeAction, midTransitionFindings, routePathOf, runChecks, transitionFrom, FULL_WIDTHS, PROFILE_MENU_MAX_WIDTH, PROFILE_MENU_SELECTORS, RAIL_MIN_WIDTH, ROUTES, THEMES, THEME_KEY, classify, countByCheck, dedupe, formatFinding, hintVerdict, inScope, isVisuallyHidden,
  parseArgs, pickIds, probeHint, probeHintTwice, profileMenuVerdict, railLabelVerdict, resolveRoute, slug, themeSuffix, validateAllow, vcenterGeometry,
  MID_MOTION_CASES, motionCaseShot, motionCasesAt, motionMidFindings, markRoutedPage, routedPageGone, staleRouteFindings,
  AUDIT_KEYS, CREDIT_EDIT_CLICK, SESSIONS, auditKey, clickOf, hasShell, needsIds, routeOf, routesFor, profileMenuRoute, sessionProblem, sessionsOf, viewerCredentials, visitedKeys,
  removeTempProfile, dropServiceWorkers,
  OPEN_KINDS, OPEN_PROBES, OPEN_SELECTORS, TARGET_SELECTORS, openVerdict, TOASTS_OFF_CSS,
  BAR_TITLE_SELECTOR, STATUS_POPOVER_MIN_WIDTH, STATUS_SELECTORS, TITLE_CHECK_WIDTHS, TITLE_MIN_PX, statusPanelSelector, statusVerdict, titleVerdict,
  ANALYTICS_API, analyticsFixture, PILL_CHIPS, chartFixture, compactVerdict, dayVerdict, fullscreenVerdict, heatVerdict, pillVerdict, quoteFixture,
} from './layout-audit-lib.mjs';

function hintSteps(overrides = {}) {
  const calls = [];
  const skips = [];
  const step = (name, result) => async () => { calls.push(name); return result; };
  return {
    calls, skips,
    args: {
      open: step('open'), measure: step('measure', { rect: 'r' }), close: step('close'),
      onSkip: (where, reason) => skips.push([where, reason]),
      ...overrides,
    },
  };
}
const detached = async () => { throw new Error('locator.getAttribute: Timeout 30000ms exceeded.\nCall log: ...'); };

test('probeHint returns the measurement after open, measure, close', async () => {
  const { calls, skips, args } = hintSteps();
  assert.deepEqual(await probeHint(args), { rect: 'r' });
  assert.deepEqual(calls, ['open', 'measure', 'close']);
  assert.deepEqual(skips, []);
});

test('probeHint skips a trigger detached before it opens, without measuring', async () => {
  const { calls, skips, args } = hintSteps({ open: detached });
  assert.equal(await probeHint(args), null);
  assert.deepEqual(calls, []);
  assert.deepEqual(skips, [['open', 'Error: locator.getAttribute: Timeout 30000ms exceeded.']]);
});

test('probeHint skips a trigger detached after it opened (the crash that aborted a run)', async () => {
  const { calls, skips, args } = hintSteps({ measure: detached });
  assert.equal(await probeHint(args), null);
  assert.deepEqual(calls, ['open']);
  assert.equal(skips[0][0], 'measure');
});

function measuring(...results) {
  let call = 0;
  const { calls, args } = hintSteps({ measure: async () => results[Math.min(call++, results.length - 1)] });
  return { calls, args, count: () => call };
}
const zero = (m) => m.w === 0;

test('probeHintTwice keeps a good first measurement without retrying', async () => {
  const { args, count } = measuring({ w: 10 });
  assert.deepEqual(await probeHintTwice(args, zero), { w: 10 });
  assert.equal(count(), 1);
});

test('probeHintTwice re-opens once when the first popover measured zero (a re-render)', async () => {
  const { args, count } = measuring({ w: 0 }, { w: 246 });
  assert.deepEqual(await probeHintTwice(args, zero), { w: 246 });
  assert.equal(count(), 2);
});

test('probeHintTwice reports a popover that is zero-size on both tries', async () => {
  const { args, count } = measuring({ w: 0 }, { w: 0 });
  assert.deepEqual(await probeHintTwice(args, zero), { w: 0 });
  assert.equal(count(), 2);
});

test('probeHintTwice does not retry a skipped trigger', async () => {
  const { args } = hintSteps({ open: detached });
  let asked = false;
  assert.equal(await probeHintTwice(args, () => { asked = true; return true; }), null);
  assert.equal(asked, false);
});

test('probeHint keeps a good measurement when only close fails', async () => {
  const { skips, args } = hintSteps({ close: detached });
  assert.deepEqual(await probeHint(args), { rect: 'r' });
  assert.equal(skips[0][0], 'close');
});

const HERE = dirname(fileURLToPath(import.meta.url));
const TODAY = '2026-10-19';

const finding = (over = {}) => ({
  route: '/insights/analytics?tab=attribution', width: 390, check: 'offscreen', selector: 'sb-heat-grid > div.cell',
  text: '8m', detail: 'right edge at 462px of 390px', ...over,
});
const entry = (over = {}) => ({
  route: '/insights/analytics?tab=attribution', width: 390, check: 'offscreen', selector: 'sb-heat-grid > div.cell',
  reason: 'canvas internals of a third-party chart', date: '2026-10-19', ...over,
});

test('ROUTES visits every destination, section and tab once, on the v202 paths only (39)', () => {
  assert.equal(ROUTES.length, 39);
  assert.equal(new Set(ROUTES.map((entry) => auditKey(entry))).size, ROUTES.length);
  assert.ok(ROUTES.every((entry) => routeOf(entry).startsWith('/')));
  for (const tab of ['attribution', 'execution', 'edge', 'pipeline', 'tuning', 'partials', 'cancels', 'rth-cf', 'benchmark']) {
    assert.ok(ROUTES.includes(`/insights/analytics?tab=${tab}`), tab);
  }
  for (const route of ['/dashboard', '/trades', '/trades/:id', '/trades/:id?tab=journal', '/calendar',
    '/calendar/:date', '/trades/cancels', '/plans/:plan', '/insights/analytics', '/insights/research',
    '/insights/reports', '/insights/reports?tab=gates', '/guide', '/guide/pipeline', '/guide/strategies', '/watchlist/:symbol', '/risk', '/system?tab=logs',
    '/system?tab=scan', '/system?tab=providers', '/system?tab=events', '/system/versions', '/ui']) {
    assert.ok(ROUTES.includes(route), route);
  }
  assert.ok(ROUTES.map(routeOf).every((route) => !route.startsWith('/insights/guide')), 'the old Guide path is a redirect, not visited');
  // The five old names and the moved Calendar address redirect (v202 §2, v247): an audit of
  // them would visit the same page twice.
  const old = /^\/(analytics|cancels|research|reports|versions)(\/|\?|$)/;
  assert.deepEqual(ROUTES.map(routeOf).filter((route) => old.test(route)), []);
  assert.deepEqual(ROUTES.map(routeOf).filter((route) => route.startsWith('/trades/calendar')), []);
});

test('CHECKS name every finding a run can report, in order; status and title (v277) replace dock', () => {
  assert.deepEqual([...CHECKS], ['overflow', 'offscreen', 'clipped', 'tap', 'text', 'baseline', 'vcenter', 'hint', 'rail-label', 'status', 'title', 'profile-menu', 'transition', 'open']);
});

test('parseArgs: defaults are the local replica at the three widths', () => {
  const opts = parseArgs([]);
  assert.equal(opts.base, 'http://localhost:1234');
  assert.deepEqual(opts.widths, [...FULL_WIDTHS]);
  assert.deepEqual([...FULL_WIDTHS], [390, 768, 1440]);
  assert.equal(opts.out, null);
  assert.equal(opts.allow, null);
  assert.equal(opts.prune, false);
  assert.equal(opts.settle, 1500);
  assert.equal(opts.theme, 'desk');
});

test('parseArgs: every flag, a trailing slash on --base, and --prune', () => {
  const opts = parseArgs(['--base', 'https://bomeo-capital.com/', '--widths', '390,1440', '--out', 'o',
    '--allow', 'a.json', '--prune', '--settle', '800', '--theme', 'navy']);
  assert.equal(opts.base, 'https://bomeo-capital.com');
  assert.deepEqual(opts.widths, [390, 1440]);
  assert.equal(opts.out, 'o');
  assert.equal(opts.allow, 'a.json');
  assert.equal(opts.prune, true);
  assert.equal(opts.settle, 800);
  assert.equal(opts.theme, 'navy');
});

test('parseArgs: unknown flags, missing values and bad widths throw', () => {
  assert.throws(() => parseArgs(['--path', '/x']), /unknown or incomplete flag --path/);
  assert.throws(() => parseArgs(['--base']), /incomplete flag --base/);
  assert.throws(() => parseArgs(['--widths', '390,abc']), /bad --widths/);
  assert.throws(() => parseArgs(['--widths', '200']), /bad --widths/);
  assert.throws(() => parseArgs(['--theme', 'blue']), /unknown theme blue/);
  assert.throws(() => parseArgs(['--theme', 'NAVY']), /unknown theme NAVY/);
  assert.throws(() => parseArgs(['--theme', 'graphite']), /unknown theme graphite/);
  assert.throws(() => parseArgs(['--theme']), /incomplete flag --theme/);
});

test('resolveRoute fills every placeholder and encodes it', () => {
  const ids = { id: 'abc 1', plan: 'p1', symbol: 'BRK.B', date: '2026-10-01' };
  assert.equal(resolveRoute('/trades/:id?tab=why', ids), '/trades/abc%201?tab=why');
  assert.equal(resolveRoute('/plans/:plan', ids), '/plans/p1');
  assert.equal(resolveRoute('/watchlist/:symbol', ids), '/watchlist/BRK.B');
  assert.equal(resolveRoute('/calendar/:date', ids), '/calendar/2026-10-01');
  assert.equal(resolveRoute('/analytics?tab=edge', {}), '/analytics?tab=edge');
});

test('resolveRoute refuses a route it cannot fill', () => {
  assert.throws(() => resolveRoute('/plans/:plan', { plan: null }), /no plan to visit \/plans\/:plan/);
});

test('pickIds: a closed trade (id and day), an open plan, a symbol with trades', () => {
  const ids = pickIds({
    closed: { items: [{ id: 't1', closed_at: '2026-10-01T15:30:00Z' }] },
    open: { items: [{ id: 'p9' }] },
    pending: { items: [{ id: 'p0' }] },
    tickers: { tickers: [{ symbol: 'ZZZ', open_trades: 0, closed_trades: 0 }, { symbol: 'AAPL', open_trades: 1, closed_trades: 3 }] },
  });
  assert.deepEqual(ids, { id: 't1', date: '2026-10-01', plan: 'p9', symbol: 'AAPL' });
});

test('pickIds: a pending plan when nothing is open; null for a gap, never a guess', () => {
  const empty = { items: [] };
  assert.equal(pickIds({ closed: empty, open: empty, pending: { items: [{ id: 'p0' }] }, tickers: { tickers: [] } }).plan, 'p0');
  assert.deepEqual(pickIds({ closed: empty, open: empty, pending: empty, tickers: { tickers: [] } }),
    { id: null, date: null, plan: null, symbol: null });
});

test('dedupe keeps one finding per route, width, check and selector, with a count', () => {
  const out = dedupe([finding(), finding({ text: '9m' }), finding({ width: 768 })]);
  assert.equal(out.length, 2);
  assert.equal(out[0].count, 2);
  assert.equal(out[0].text, '8m');
  assert.equal(out[1].count, 1);
});

test('classify: a finding no entry matches is unallowed', () => {
  const { unallowed, allowed, stale } = classify([finding()], [], TODAY);
  assert.equal(unallowed.length, 1);
  assert.equal(allowed.length, 0);
  assert.equal(stale.length, 0);
});

test('classify: an exact entry allows the finding and carries its reason', () => {
  const { unallowed, allowed } = classify([finding()], [entry()], TODAY);
  assert.equal(unallowed.length, 0);
  assert.equal(allowed[0].reason, 'canvas internals of a third-party chart');
});

test("classify: width '*' matches every width, a number only its own", () => {
  assert.equal(classify([finding({ width: 1440 })], [entry({ width: '*' })], TODAY).unallowed.length, 0);
  assert.equal(classify([finding({ width: 1440 })], [entry({ width: 390 })], TODAY).unallowed.length, 1);
});

test('classify: route, check and selector must match exactly', () => {
  for (const over of [{ route: '/insights/analytics' }, { check: 'clipped' }, { selector: 'sb-heat-grid > div' }]) {
    assert.equal(classify([finding(over)], [entry()], TODAY).unallowed.length, 1, JSON.stringify(over));
  }
});

test('classify: an entry no finding matches is stale', () => {
  const kept = entry();
  const gone = entry({ selector: 'sb-waterfall > text.label' });
  assert.deepEqual(classify([finding()], [kept, gone], TODAY).stale, [gone]);
});

test('classify rejects an entry without a reason, with a bad or future date, or naming what does not exist', () => {
  const cases = [
    [{ reason: '' }, /reason/],
    [{ reason: 'ok' }, /reason/],
    [{ date: '19-10-2026' }, /date/],
    [{ date: '2026-10-20' }, /date/],
    [{ route: '/nowhere' }, /unknown route/],
    [{ check: 'colour' }, /unknown check/],
    [{ width: '390' }, /width/],
    [{ selector: '' }, /selector/],
  ];
  for (const [over, message] of cases) {
    assert.throws(() => classify([], [entry(over)], TODAY), message, JSON.stringify(over));
  }
});

test("inScope: '*' always, a number only when that width ran", () => {
  assert.equal(inScope(entry({ width: '*' }), [390]), true);
  assert.equal(inScope(entry({ width: 768 }), [390, 1440]), false);
  assert.equal(inScope(entry({ width: 390 }), [390]), true);
});

test('formatFinding names route, width, check, selector, text, detail and repeats', () => {
  assert.equal(formatFinding({ ...finding(), count: 3 }),
    '/insights/analytics?tab=attribution @390 offscreen sb-heat-grid > div.cell "8m" -- right edge at 462px of 390px (x3)');
  assert.equal(formatFinding({ ...finding({ text: '' }), count: 1 }),
    '/insights/analytics?tab=attribution @390 offscreen sb-heat-grid > div.cell -- right edge at 462px of 390px');
});

test('countByCheck counts every check, zero included', () => {
  assert.deepEqual(countByCheck([finding(), finding({ check: 'tap' }), finding({ check: 'tap' })]),
    { overflow: 0, offscreen: 1, clipped: 0, tap: 2, text: 0, baseline: 0, vcenter: 0, hint: 0, 'rail-label': 0, status: 0, title: 0, 'profile-menu': 0, transition: 0, open: 0 });
});

test('slug matches browse.mjs file names', () => {
  assert.equal(slug('/analytics?tab=partials'), 'analytics_tab_partials');
  assert.equal(slug('/trades/:id'), 'trades_id');
  assert.equal(slug('/'), 'root');
});

test('the checked-in allow-list is valid today', () => {
  const doc = JSON.parse(readFileSync(join(HERE, 'layout-audit.allow.json'), 'utf8'));
  assert.equal(typeof doc.$comment, 'string');
  assert.ok(Array.isArray(doc.entries));
  assert.doesNotThrow(() => validateAllow(doc.entries, new Date().toISOString().slice(0, 10)));
});

test('isVisuallyHidden: the standard clipped 1px absolute box is hidden, however it clips', () => {
  const box = { position: 'absolute', overflow: 'hidden', clip: 'auto', clipPath: 'inset(50%)' };
  assert.equal(isVisuallyHidden(box, { width: 1, height: 1 }), true);
  assert.equal(isVisuallyHidden({ ...box, clipPath: 'none', clip: 'rect(0px, 0px, 0px, 0px)' }, { width: 1, height: 1 }), true);
});

test('isVisuallyHidden: a visibly clipped or visibly sized element is still audited', () => {
  const box = { position: 'absolute', overflow: 'hidden', clip: 'auto', clipPath: 'inset(50%)' };
  assert.equal(isVisuallyHidden({ ...box, position: 'static' }, { width: 1, height: 1 }), false);
  assert.equal(isVisuallyHidden(box, { width: 120, height: 18 }), false);
  assert.equal(isVisuallyHidden({ ...box, clipPath: 'none' }, { width: 1, height: 1 }), false);
  assert.equal(isVisuallyHidden({ position: 'static', overflow: 'hidden', clip: 'auto', clipPath: 'none' }, { width: 90, height: 18 }), false);
});

test('the audit page code asks the lib predicate, not a class-name list', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  assert.match(src, /isVisuallyHidden/);
  assert.doesNotMatch(src, /closest\('\.sr-only/);
});

const geo = vcenterGeometry();
const rect = (top, bottom, left = 0, right = 10) => ({ top, bottom, left, right, height: bottom - top });

test('centreOffset: positive when the inner box sits low, negative when high, zero when centred', () => {
  assert.equal(geo.centreOffset(rect(10, 20), rect(0, 30)), 0);
  assert.equal(geo.centreOffset(rect(14, 24), rect(0, 30)), 4);
  assert.equal(geo.centreOffset(rect(5, 15), rect(0, 30)), -5);
});

test('contentBox: a cell is measured inside its padding and borders, so uneven padding shows as an offset', () => {
  const box = geo.contentBox(rect(0, 40), { padTop: 6, padBottom: 6, borderTop: 0, borderBottom: 1 });
  assert.deepEqual(box, { top: 6, bottom: 33 });
  // Text 10..27 in a 6/6-padded 42px cell (content 6..36): 2.5px high, past the 2px limit.
  assert.equal(geo.centreOffset(rect(10, 27), geo.contentBox(rect(0, 42), { padTop: 6, padBottom: 6, borderTop: 0, borderBottom: 0 })), -2.5);
});

test('nearestBeside: picks the closest text on the same line as the icon, either side', () => {
  const icon = rect(10, 26, 100, 116);
  const right = rect(11, 27, 120, 180);
  const left = rect(11, 27, 40, 98);
  assert.equal(geo.nearestBeside(icon, [right, left]), left);
  assert.equal(geo.nearestBeside(icon, [right]), right);
});

test('nearestBeside: ignores text on another line, too far away, or with no height', () => {
  const icon = rect(10, 26, 100, 116);
  assert.equal(geo.nearestBeside(icon, [rect(40, 56, 120, 180)]), null);
  assert.equal(geo.nearestBeside(icon, [rect(11, 27, 141, 200)]), null);
  assert.equal(geo.nearestBeside(icon, [rect(18, 18, 120, 180)]), null);
  assert.equal(geo.nearestBeside(icon, []), null);
});

test('vcenterGeometry survives the trip into the page as source', () => {
  const shipped = new Function(`return (${vcenterGeometry.toString()})()`)();
  assert.equal(shipped.centreOffset(rect(14, 24), rect(0, 30)), 4);
});

// hintVerdict (v194 A2): an opened sb-hint popover's rect, the viewport, and whether the
// topmost element at its centre and at its top-left + 8px lies inside it.
const VIEW = { width: 1440, height: 900 };
const box = (left, top, width = 200, height = 60) => ({ left, top, width, height });
const BOTH = { center: true, corner: true };

test('hintVerdict: a popover inside the viewport and on top passes', () => {
  assert.deepEqual(hintVerdict(box(100, 100), VIEW, BOTH), { ok: true, reason: null });
  assert.deepEqual(hintVerdict(box(8, 8, 1424, 884), VIEW, BOTH), { ok: true, reason: null });
});

test('hintVerdict: clipped by an ancestor or painted over at its centre fails covered-center', () => {
  // The v194 regression: an .sb-lift card's transform made the card the containing block, and the
  // card's overflow clip left the card itself, not the popover, topmost at the popover's centre.
  assert.deepEqual(hintVerdict(box(100, 100), VIEW, { center: false, corner: true }), { ok: false, reason: 'covered-center' });
  assert.deepEqual(hintVerdict(box(100, 100), VIEW, { center: false, corner: false }), { ok: false, reason: 'covered-center' });
});

test('hintVerdict: covered only at the top-left corner fails covered-corner', () => {
  assert.deepEqual(hintVerdict(box(100, 100), VIEW, { center: true, corner: false }), { ok: false, reason: 'covered-corner' });
});

test('hintVerdict: past any viewport edge fails off-screen, before the hit test', () => {
  for (const rect of [box(-20, 100), box(100, -20), box(1300, 100), box(100, 870)]) {
    assert.deepEqual(hintVerdict(rect, VIEW, BOTH), { ok: false, reason: 'off-screen' }, JSON.stringify(rect));
  }
  assert.equal(hintVerdict(box(1300, 100), VIEW, { center: false, corner: false }).reason, 'off-screen');
});

test('hintVerdict: sub-pixel rects within half a pixel of an edge are inside', () => {
  assert.equal(hintVerdict(box(-0.4, 0, 200, 60), VIEW, BOTH).ok, true);
  assert.equal(hintVerdict(box(1240.3, 100, 200, 60), VIEW, BOTH).ok, true);
  assert.equal(hintVerdict(box(1241, 100, 200, 60), VIEW, BOTH).reason, 'off-screen');
});

test('hintVerdict: a popover with no area fails zero-size, whatever else is true', () => {
  assert.deepEqual(hintVerdict(box(0, 0, 0, 0), VIEW, { center: false, corner: false }), { ok: false, reason: 'zero-size' });
  assert.deepEqual(hintVerdict(box(100, 100, 200, 0), VIEW, BOTH), { ok: false, reason: 'zero-size' });
  assert.deepEqual(hintVerdict(box(-500, 100, 0, 60), VIEW, BOTH), { ok: false, reason: 'zero-size' });
});

// railLabelVerdict (v247 Decision 12): an icon-rail entry draws no label. It needs an accessible
// name and a role="tooltip" (its sb-hint, through aria-describedby) whose text is that name.
test('railLabelVerdict: a named entry whose tooltip reads its name passes', () => {
  assert.deepEqual(railLabelVerdict({ name: 'Dashboard', tooltip: 'Dashboard' }), { ok: true, reason: null });
  // Whitespace around and inside either side is not a difference.
  assert.deepEqual(railLabelVerdict({ name: ' Calendar ', tooltip: '\n   Calendar\n' }), { ok: true, reason: null });
});

test('railLabelVerdict: no accessible name fails no-name first, whatever the tooltip does', () => {
  for (const name of ['', '   ', null, undefined]) {
    assert.deepEqual(railLabelVerdict({ name, tooltip: 'Risk' }), { ok: false, reason: 'no-name' }, String(name));
    assert.deepEqual(railLabelVerdict({ name, tooltip: null }), { ok: false, reason: 'no-name' }, String(name));
  }
});

test('railLabelVerdict: no tooltip fails no-tooltip; an empty or different one fails tooltip-not-name', () => {
  for (const tooltip of [null, undefined]) {
    assert.deepEqual(railLabelVerdict({ name: 'Risk', tooltip }), { ok: false, reason: 'no-tooltip' }, String(tooltip));
  }
  assert.deepEqual(railLabelVerdict({ name: 'Risk' }), { ok: false, reason: 'no-tooltip' });
  for (const tooltip of ['', '  ', 'Trades', 'risk', 'Risk page']) {
    assert.deepEqual(railLabelVerdict({ name: 'Risk', tooltip }), { ok: false, reason: 'tooltip-not-name' }, tooltip);
  }
});

test('railLabelVerdict: the pre-v247 visible-label fields no longer pass an entry', () => {
  assert.deepEqual(railLabelVerdict({ name: 'Risk', label: 'Risk', labelVisible: true }), { ok: false, reason: 'no-tooltip' });
});

test('RAIL_MIN_WIDTH: the rail check runs at the tablet and desktop widths, never the phone', () => {
  assert.equal(RAIL_MIN_WIDTH, 640);
  assert.deepEqual(FULL_WIDTHS.filter((width) => width >= RAIL_MIN_WIDTH), [768, 1440]);
});

test('ROUTES: the providers tab sits with the other System tabs', () => {
  assert.equal(ROUTES[ROUTES.indexOf('/system?tab=providers') - 1], '/system?tab=scan');
});

// statusVerdict and titleVerdict (v277 §3.1, §3.2, corrections 10 and 17). Rects are {left, right, top, bottom}.
const panelFacts = (over = {}) => ({
  width: 390, box: { left: 0, right: 390, top: 300, bottom: 844 }, viewport: { width: 390, height: 844 },
  overflowPx: 0, clipped: [], small: [], ...over,
});
const offender = { selector: 'sb-status-menu > a.status-row', text: 'Last scan 3 min ago', detail: '120x36px' };

test('STATUS_SELECTORS name the button, the menu at each width, Open activity and its drawer', () => {
  assert.deepEqual({ ...STATUS_SELECTORS }, {
    trigger: 'header.topbar button.status-trigger', popover: '.status-popover', drawer: 'sb-drawer.status-drawer dialog',
    activity: 'button.status-activity', activityDrawer: 'sb-drawer.activity-drawer dialog',
  });
  assert.equal(STATUS_POPOVER_MIN_WIDTH, 1024);
  assert.equal(statusPanelSelector('menu', 1023), STATUS_SELECTORS.drawer);
  assert.equal(statusPanelSelector('menu', 1024), STATUS_SELECTORS.popover);
  for (const width of [390, 1023, 1440]) assert.equal(statusPanelSelector('activity', width), STATUS_SELECTORS.activityDrawer);
});

test('statusVerdict: an open panel inside the viewport, whole and tappable, passes', () => {
  assert.equal(statusVerdict(panelFacts()), null);
  assert.equal(statusVerdict(panelFacts({ box: { left: 0, right: 390.4, top: 300, bottom: 844.4 } })), null);
});

test('statusVerdict: not opened, overflow, clipped, then a small target, the first that fails', () => {
  assert.equal(statusVerdict(panelFacts({ box: null, overflowPx: 9 })), 'not-opened');
  assert.equal(statusVerdict(panelFacts({ overflowPx: 1, clipped: [offender] })), 'overflow');
  assert.equal(statusVerdict(panelFacts({ box: { left: 0, right: 392, top: 300, bottom: 844 } })), 'overflow');
  assert.equal(statusVerdict(panelFacts({ box: { left: 0, right: 390, top: 300, bottom: 900 } })), 'overflow');
  assert.equal(statusVerdict(panelFacts({ clipped: [offender], small: [offender] })), 'clipped');
  assert.equal(statusVerdict(panelFacts({ small: [offender] })), 'tap-under-44');
});

test('statusVerdict: target size is judged on touch widths only', () => {
  assert.equal(statusVerdict(panelFacts({ width: 1023, small: [offender] })), 'tap-under-44');
  assert.equal(statusVerdict(panelFacts({ width: 1024, small: [offender] })), null);
});

test('titleVerdict: 96px of title at 390, 640 and 1024, half a pixel of rounding allowed', () => {
  assert.deepEqual([TITLE_MIN_PX, [...TITLE_CHECK_WIDTHS], BAR_TITLE_SELECTOR], [96, [390, 640, 1024], 'header.topbar h1.bar-title']);
  const title = (px) => ({ left: 10, right: 10 + px, top: 0, bottom: 20 });
  for (const width of TITLE_CHECK_WIDTHS) {
    assert.equal(titleVerdict({ width, title: title(96) }), null);
    assert.equal(titleVerdict({ width, title: title(95.6) }), null);
    assert.equal(titleVerdict({ width, title: title(95) }), 'title-under-96');
    assert.equal(titleVerdict({ width, title: null }), 'title-missing');
  }
  assert.equal(titleVerdict({ width: 768, title: title(40) }), null);
});

test('the theme is seeded under the SPA key, and Navy output is told apart by a suffix', () => {
  assert.equal(THEME_KEY, 'ui.theme');
  assert.deepEqual([...THEMES], ['desk', 'navy']);
  assert.equal(themeSuffix('desk'), '');
  assert.equal(themeSuffix('navy'), '-navy');
});

test('PROFILE_MENU_MAX_WIDTH: the menu check runs at the phone width only of the three', () => {
  assert.deepEqual(FULL_WIDTHS.filter((w) => w <= PROFILE_MENU_MAX_WIDTH), [390]);
  assert.equal(PROFILE_MENU_MAX_WIDTH, RAIL_MIN_WIDTH - 1);
});

const PHONE_VIEW = { width: 390, height: 900 };
const PHONE_MENU = { left: 150, right: 382, top: 56, bottom: 420 };

test('profileMenuVerdict: an opened menu inside the viewport with two 44px theme segments passes', () => {
  assert.deepEqual(profileMenuVerdict({ menu: PHONE_MENU, segments: [60, 88], viewport: PHONE_VIEW }), { ok: true, reason: null });
  assert.deepEqual(profileMenuVerdict({ menu: { ...PHONE_MENU, right: 390.4 }, segments: [44, 44], viewport: PHONE_VIEW }), { ok: true, reason: null });
});

test('profileMenuVerdict: not opened, off-screen, no theme row, then a narrow segment, first rule first', () => {
  assert.equal(profileMenuVerdict({ menu: null, segments: [], viewport: PHONE_VIEW }).reason, 'menu-not-opened');
  assert.equal(profileMenuVerdict({ menu: { ...PHONE_MENU, right: 402 }, segments: [], viewport: PHONE_VIEW }).reason, 'menu-off-screen');
  assert.equal(profileMenuVerdict({ menu: { ...PHONE_MENU, left: -8 }, segments: [60, 60], viewport: PHONE_VIEW }).reason, 'menu-off-screen');
  assert.equal(profileMenuVerdict({ menu: PHONE_MENU, segments: [60], viewport: PHONE_VIEW }).reason, 'no-theme-row');
  assert.equal(profileMenuVerdict({ menu: PHONE_MENU, segments: [60, 43], viewport: PHONE_VIEW }).reason, 'segment-under-44');
});

test('every profile-menu reason names its element', () => {
  for (const reason of ['menu-not-opened', 'menu-off-screen', 'no-theme-row', 'segment-under-44']) {
    assert.match(PROFILE_MENU_SELECTORS[reason], /^sb-profile-menu /);
  }
});

test('the audit seeds the theme before any page script, and checks it took', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  assert.match(src, /addInitScript\(/);
  assert.match(src, /THEME_KEY/);
  assert.match(src, /dataset\.theme/);
  assert.match(src, /profileMenuVerdict/);
});

test('parseArgs: --mid-transition is a switch, off by default', () => {
  assert.equal(parseArgs([]).midTransition, false);
  const opts = parseArgs(['--mid-transition', '--widths', '390,820,1023,1024,1440']);
  assert.equal(opts.midTransition, true);
  assert.deepEqual(opts.widths, [390, 820, 1023, 1024, 1440]);
  assert.equal(parseArgs(['--prune', '--mid-transition']).prune, true);
});

test('runChecks: a frozen run judges every check but transition; a mid-transition run only the sideways ones', () => {
  assert.deepEqual([...FROZEN_CHECKS], CHECKS.filter((check) => check !== 'transition'));
  assert.deepEqual([...MID_TRANSITION_CHECKS], ['overflow', 'offscreen', 'transition']);
  assert.equal(runChecks(false), FROZEN_CHECKS);
  assert.equal(runChecks(true), MID_TRANSITION_CHECKS);
  assert.equal(MID_TRANSITION_FRACTION, 0.5);
});

test('transitionFrom: every route is entered from a different path, so it enters each route in-app', () => {
  assert.equal(routePathOf('/trades/:id?tab=why'), '/trades/:id');
  assert.equal(routePathOf('/risk'), '/risk');
  assert.equal(transitionFrom('/dashboard'), '/trades');
  assert.equal(transitionFrom('/trades'), '/dashboard');
  for (const route of ROUTES.map(routeOf)) assert.notEqual(routePathOf(transitionFrom(route)), routePathOf(route), route);
});

test('appPrefix: the part of the loaded path before the route, or a clear error', () => {
  assert.equal(appPrefix('/app/dashboard', '/dashboard'), '/app');
  assert.equal(appPrefix('/dashboard', '/dashboard'), '');
  assert.throws(() => appPrefix('/login', '/dashboard'), /loaded \/login, expected a path ending \/dashboard/);
});

test('freezeAction: finite animations finish, infinite or unknown ones are cancelled', () => {
  assert.equal(freezeAction({ endTime: 450, iterations: 1 }), 'finish');
  assert.equal(freezeAction({ endTime: 4800, iterations: 3 }), 'finish');
  assert.equal(freezeAction({ endTime: Infinity, iterations: Infinity }), 'cancel');
  assert.equal(freezeAction({ endTime: 1400, iterations: Infinity }), 'cancel');
  assert.equal(freezeAction({}), 'cancel');
});

test('midTransitionFindings: only the sideways checks stay (v277 §2.6)', () => {
  const raw = [finding({ check: 'overflow', selector: 'document' }), finding({ check: 'tap' }), finding({ check: 'offscreen' }), finding({ check: 'clipped' })];
  assert.deepEqual(midTransitionFindings(raw).map((f) => f.check), ['overflow', 'offscreen']);
  assert.deepEqual(midTransitionFindings([]), []);
});

test('inScope: a run judges only the entries for the checks it ran', () => {
  assert.equal(inScope(entry({ check: 'tap' }), [390], MID_TRANSITION_CHECKS), false);
  assert.equal(inScope(entry({ check: 'offscreen' }), [390], MID_TRANSITION_CHECKS), true);
  assert.equal(inScope(entry({ check: 'transition', selector: 'in-page animation' }), [390], FROZEN_CHECKS), false);
  assert.equal(inScope(entry({ check: 'tap' }), [390]), true);
});

test('validateAllow accepts a transition entry; defaultOutName keeps the runs apart', () => {
  assert.doesNotThrow(() => validateAllow([entry({ check: 'transition', selector: 'in-page animation' })], TODAY));
  assert.equal(defaultOutName('desk', false), 'swingbot-layout-audit');
  assert.equal(defaultOutName('navy', false), 'swingbot-layout-audit-navy');
  assert.equal(defaultOutName('desk', true), 'swingbot-layout-audit-mid');
  assert.equal(defaultOutName('navy', true), 'swingbot-layout-audit-navy-mid');
  assert.equal(defaultOutName('desk', false, 'admin'), 'swingbot-layout-audit');
  assert.equal(defaultOutName('desk', false, 'viewer'), 'swingbot-layout-audit-viewer');
  assert.equal(defaultOutName('navy', false, 'anonymous'), 'swingbot-layout-audit-navy-anonymous');
});

// v254: open states and named 44px targets.
test('parseArgs takes the six v254 widths and the open states, default none', () => {
  const opts = parseArgs(['--widths', '390,768,1023,1024,1440,1920', '--open', 'detail,dialog']);
  assert.deepEqual(opts.widths, [390, 768, 1023, 1024, 1440, 1920]);
  assert.deepEqual(opts.open, ['detail', 'dialog']);
  assert.deepEqual(parseArgs([]).open, []);
  assert.deepEqual(parseArgs([]).widths, [...FULL_WIDTHS]);
  assert.deepEqual(parseArgs(['--open', 'dialog,dialog']).open, ['dialog']);
  assert.throws(() => parseArgs(['--open', 'drawer']), /bad --open/);
});

test('OPEN_PROBES open on audited routes, the dialog only on the gallery demo', () => {
  assert.deepEqual(Object.keys(OPEN_PROBES), [...OPEN_KINDS]);
  for (const probe of Object.values(OPEN_PROBES).flat()) assert.ok(ROUTES.includes(probe.route) && probe.open.length, probe.route);
  assert.deepEqual(OPEN_PROBES.dialog.map((p) => p.route), ['/ui']);
});

test('TARGET_SELECTORS name the hold button, prev/next, close, divider, the sheet grab handle, chart buttons and fullscreen close', () => {
  assert.deepEqual(TARGET_SELECTORS.map((t) => t.name), ['hold', 'cancel', 'step', 'close', 'grab', 'divider', 'chart-button', 'fullscreen-close', 'day', 'show-trades']);
  assert.equal(TARGET_SELECTORS.find((t) => t.name === 'grab').selector, 'sb-drawer .grab');
  assert.deepEqual(TARGET_SELECTORS.filter((t) => t.always).map((t) => t.name), ['divider', 'fullscreen-close']);
});

const openFacts = (over = {}) => ({ kind: 'detail', width: 390, opened: true, overflowPx: 0, sizes: [], ...over });
const tgt = (name, width, height, selector = name) => ({ name, selector, width, height });

test('openVerdict: 44px targets pass (half-pixel slack); not opened, sideways scroll, a small touch target fail', () => {
  assert.deepEqual(openVerdict(openFacts({ sizes: [tgt('close', 43.6, 44), tgt('grab', 390, 44)] })), []);
  assert.deepEqual(openVerdict(openFacts({ opened: false, kind: 'dialog' })), [{ reason: 'not-opened', selector: OPEN_SELECTORS.dialog }]);
  assert.deepEqual(openVerdict(openFacts({ overflowPx: 12 })), [{ reason: 'sideways-scroll', selector: 'document' }]);
  assert.deepEqual(openVerdict(openFacts({ width: 1023, sizes: [tgt('hold', 120, 28, 'sb-confirm-dialog button.confirm')] })),
    [{ reason: 'hold-under-44', selector: 'sb-confirm-dialog button.confirm' }]);
});

test('openVerdict: above 1023 only the divider is judged', () => {
  assert.deepEqual(openVerdict(openFacts({ width: 1440, sizes: [tgt('step', 28, 28), tgt('close', 28, 28)] })), []);
  assert.deepEqual(openVerdict(openFacts({ width: 1920, sizes: [tgt('divider', 20, 800)] })),
    [{ reason: 'divider-under-44', selector: 'divider' }]);
});

test('the audit page code probes open states, and nothing of the Live column is left', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  for (const name of ['OPEN_PROBES', 'openVerdict', 'TARGET_SELECTORS', 'statusVerdict', 'titleVerdict']) assert.match(src, new RegExp(name));
  for (const file of ['layout-audit.mjs', 'layout-audit-lib.mjs']) {
    const text = readFileSync(join(HERE, file), 'utf8');
    for (const gone of ['live-column', 'sb-live-strip', 'sb-live-sheet', 'dockVerdict', 'DOCK_', 'FOLDED_LIVE_PX']) {
      assert.equal(text.includes(gone), false, `${file} still names ${gone}`);
    }
  }
});

test('only the status check runs with the transient toasts hidden, and they come back after it', () => {
  assert.equal(TOASTS_OFF_CSS, 'sb-toast-host { display: none !important; }');
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  const frozen = src.slice(src.indexOf('async function auditFrozen'), src.indexOf('async function auditMid'));
  const at = (text) => {
    assert.ok(frozen.includes(text), text);
    return frozen.indexOf(text);
  };
  const order = ['await screenshot(', 'await auditHints(', 'await auditRailLabels(', 'await auditTitle(',
    'addStyleTag({ content: TOASTS_OFF_CSS })', 'await auditStatus(', 'el.remove()', 'await auditProfileMenu(', 'await auditOpen('].map(at);
  assert.deepEqual(order, [...order].sort((a, b) => a - b));
});

test('the page measure lets the bar title ellipsise and can be limited to one panel', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  assert.match(src, /el\.matches\(mayClip\) \? null : clipDetail\(el, r, box\)/);
  assert.match(src, /mayClip: BAR_TITLE_SELECTOR/);
  assert.match(src, /querySelectorAll\(`\$\{scope\} \*`\)/);
});

// v277 §2.6 correction 6: drawer, sheet, popover, dialog and toast, each held half-way open where it exists.
describe('mid-motion cases: the overlays that open (spec v277 §2.6, correction 6)', () => {
  const appDir = join(dirname(fileURLToPath(import.meta.url)), '..', 'src');

  test('MID_MOTION_CASES: drawer, sheet, popover, dialog, toast, in that order, all frozen', () => {
    assert.deepEqual(MID_MOTION_CASES.map((kase) => kase.id), ['drawer', 'sheet', 'popover', 'dialog', 'toast']);
    assert.ok(Object.isFrozen(MID_MOTION_CASES));
    for (const kase of MID_MOTION_CASES) {
      assert.ok(Object.isFrozen(kase), kase.id);
      assert.ok(Object.isFrozen(kase.animations), kase.id);
      assert.equal(typeof kase.open, 'string', kase.id);
      assert.ok(kase.minWidth <= kase.maxWidth, kase.id);
    }
  });

  test('each case holds its overlay\'s opening keyframe; the drawer rises as a sheet below 640', () => {
    assert.deepEqual(Object.fromEntries(MID_MOTION_CASES.map((kase) => [kase.id, [...kase.animations]])), {
      drawer: ['sb-drawer-in', 'sb-sheet-in'],
      sheet: ['sb-sheet-in'],
      popover: ['sb-pop-in'],
      dialog: ['sb-pop-in'],
      toast: ['sb-pop-in'],
    });
  });

  test('every held animation is a keyframe defined in styles/_motion.scss', () => {
    const scss = readFileSync(join(appDir, 'styles', '_motion.scss'), 'utf8');
    for (const name of MID_MOTION_CASES.flatMap((kase) => kase.animations)) {
      assert.match(scss, new RegExp(`@keyframes ${name}\\s*\\{`), name);
    }
  });

  test('every case is measured on a ROUTES path, so allow-list entries validate', () => {
    for (const kase of MID_MOTION_CASES) assert.ok(ROUTES.includes(kase.route), kase.route);
    assert.deepEqual(Object.fromEntries(MID_MOTION_CASES.map((kase) => [kase.id, kase.route])), {
      drawer: '/ui', sheet: '/dashboard', popover: '/trades', dialog: '/ui', toast: '/ui',
    });
  });

  test('motionCasesAt: the sheet below 640, the popover from 1024, the rest at every audited width', () => {
    const at = (width) => motionCasesAt(width).map((kase) => kase.id);
    assert.deepEqual(at(390), ['drawer', 'sheet', 'dialog', 'toast']);
    assert.deepEqual(at(639), ['drawer', 'sheet', 'dialog', 'toast']);
    assert.deepEqual(at(768), ['drawer', 'dialog', 'toast']);
    assert.deepEqual(at(1023), ['drawer', 'dialog', 'toast']);
    assert.deepEqual(at(1024), ['drawer', 'popover', 'dialog', 'toast']);
    assert.deepEqual(at(1440), ['drawer', 'popover', 'dialog', 'toast']);
  });

  test('the driver opens every case, and no view transition is left to catch', () => {
    const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
    assert.doesNotMatch(src, /startViewTransition|__sbAuditVt|view-transition/);
    assert.match(src, /MOTION_STARTS = Object\.freeze\(Object\.fromEntries\(MID_MOTION_CASES\.map/);
    assert.match(src, /for \(const kase of motionCasesAt\(width\)\)/);
  });

  test('motionCaseShot names one viewport shot per case, width and theme', () => {
    assert.equal(motionCaseShot('row-insert', 390, 'desk'), 'row-insert@390-motion.png');
    assert.equal(motionCaseShot('row-insert', 1440, 'navy'), 'row-insert@1440-navy-motion.png');
  });

  test('motionMidFindings: nothing held is one transition finding; otherwise only the sideways checks stay', () => {
    const raw = [
      { check: 'overflow', selector: 'main', text: '', detail: 'wider' },
      { check: 'tap', selector: 'a', text: 'x', detail: 'small' },
      { check: 'offscreen', selector: 'p', text: 'y', detail: 'past edge' },
    ];
    assert.deepEqual(motionMidFindings(raw, 2, 'toast').map((f) => [f.check, f.selector]),
      [['overflow', 'main [toast]'], ['offscreen', 'p [toast]']]);
    assert.deepEqual(motionMidFindings(raw, 0, 'dialog'),
      [{ check: 'transition', selector: 'in-page animation [dialog]', text: '', detail: 'no in-page animation to pause' }]);
    assert.deepEqual(motionMidFindings([], 1, 'drawer'), []);
  });

  test('the overlays sharing a route stay apart: no fold, and one allow entry excuses one case', () => {
    const shared = MID_MOTION_CASES.filter((kase) => kase.route === '/ui');
    for (const raw of [[], [{ check: 'overflow', selector: 'document', text: '', detail: 'wider' }]]) {
      const paused = raw.length;
      const found = shared.flatMap((kase) => motionMidFindings(raw, paused, kase.id).map((f) => ({ route: '/ui', width: 390, ...f })));
      assert.equal(dedupe(found).length, shared.length);
      const allow = [entry({ route: '/ui', width: 390, check: found[0].check, selector: found[0].selector })];
      assert.equal(classify(found, allow, TODAY).unallowed.length, shared.length - 1);
    }
  });

  test('every check a motion case can report is one the mid-transition run judges', () => {
    const raw = [{ check: 'overflow' }, { check: 'offscreen' }, { check: 'clipped' }];
    for (const f of [...motionMidFindings(raw, 1, 'sheet'), ...motionMidFindings(raw, 0, 'sheet')]) {
      assert.ok(MID_TRANSITION_CHECKS.includes(f.check), f.check);
    }
  });

  test('every opener and opening class the cases rely on exists in the app', () => {
    const read = (...parts) => readFileSync(join(appDir, 'app', ...parts), 'utf8');
    const gallery = read('workspaces', 'gallery', 'gallery.ts');
    for (const hook of ['drawer', 'killswitch', 'toast']) assert.match(gallery, new RegExp(`data-demo="${hook}"`), hook);
    assert.match(read('shell', 'phone-tab-bar.ts'), /class="tab more"/);
    assert.match(read('shell', 'more-sheet.ts'), /sb-sheet-in/);
    assert.match(read('ui', 'layout.ts'), /\[class\.sb-drawer-in\]/);
    assert.match(read('ui', 'confirm-dialog.ts'), /\[class\.sb-pop-in\]/);
    assert.match(read('shell', 'toast-host.ts'), /animate\.enter="sb-pop-in"/);
    assert.match(read('ui', 'popover-panel.ts'), /class: 'elev-overlay sb-pop-in'/);
    assert.match(read('ui', 'form-controls.ts'), /class="select-trigger"/);
  });
});

describe('mid-transition: the new route is measured, never the page it was entered from', () => {
  const fakeDoc = () => {
    const attributes = new Set();
    const page = { setAttribute: (name) => attributes.add(name) };
    const doc = {
      rendered: page,
      querySelector(selector) {
        if (selector === 'router-outlet') return { nextElementSibling: doc.rendered };
        return doc.rendered === page && attributes.has(selector.slice(1, -1)) ? page : null;
      },
    };
    return doc;
  };

  test('the marked page counts as there until the outlet renders another one', () => {
    const doc = fakeDoc();
    assert.equal(markRoutedPage(doc), true);
    assert.equal(routedPageGone(doc), false);
    doc.rendered = { setAttribute: () => {} };
    assert.equal(routedPageGone(doc), true);
  });

  test('both page functions work from their source alone, as page.evaluate ships them', () => {
    const shipped = (fn) => new Function(`return ${fn.toString()}`)();
    const doc = fakeDoc();
    assert.equal(shipped(markRoutedPage)(doc), true);
    assert.equal(shipped(routedPageGone)(doc), false);
    doc.rendered = { setAttribute: () => {} };
    assert.equal(shipped(routedPageGone)(doc), true);
  });

  test('nothing rendered beside the outlet cannot be marked', () => {
    assert.equal(markRoutedPage({ querySelector: () => null }), false);
    assert.equal(markRoutedPage({ querySelector: () => ({ nextElementSibling: null }) }), false);
  });

  test('a page that never goes is a transition finding', () => {
    assert.deepEqual(staleRouteFindings('/dashboard'), [{
      check: 'transition', selector: 'router-outlet', text: '', detail: 'the page entered from (/dashboard) was never replaced',
    }]);
  });

  test('the driver marks before it navigates and waits for the swap before it measures', () => {
    const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
    const mid = src.slice(src.indexOf('async function auditMid('), src.indexOf('const MOTION_WAIT_FRAMES'));
    const order = ['markRoutedPage', 'navigateInApp', 'routedPageGone', 'staleRouteFindings(from)', 'auditPage', 'page.screenshot']
      .map((text) => mid.indexOf(text));
    assert.ok(order.every((index) => index >= 0), String(order));
    assert.deepEqual(order, [...order].sort((a, b) => a - b));
  });
});

// v255: fullscreen, the Layers menu, the compact chart and the live pill.
const ltrb = (left, top, right, bottom) => ({ left, top, right, bottom });
const reasons = (found) => found.map((f) => f.reason);

test('--open takes fullscreen beside detail and dialog', () => {
  assert.deepEqual(parseArgs(['--open', 'detail,dialog,fullscreen']).open, ['detail', 'dialog', 'fullscreen']);
});

test('OPEN_PROBES.fullscreen covers the closed trade, the open plan, the ticker and the overview pair; only the plan carries the pill', () => {
  assert.deepEqual(OPEN_PROBES.fullscreen.map((p) => [p.route, p.required, p.pill]), [
    ['/trades/:id?tab=chart', true, false], ['/plans/:plan', true, true], ['/watchlist/:symbol', true, false],
    ['/insights/analytics', true, false],
  ]);
  assert.equal(OPEN_SELECTORS.fullscreen, 'sb-chart-fullscreen dialog[open]');
  const [trade, , , overview] = OPEN_PROBES.fullscreen;
  assert.deepEqual([trade.chart, trade.charts, trade.layers, trade.analytics], [undefined, undefined, undefined, undefined]);
  assert.deepEqual([overview.chart, overview.charts, overview.layers, overview.analytics],
    ['.equity-panel sb-time-series', 2, false, true]);
});

test('the detail probes of Trades and Dashboard judge the compact chart', () => {
  assert.deepEqual(OPEN_PROBES.detail.filter((p) => p.compact).map((p) => p.route), ['/trades', '/dashboard']);
});

const full = (over = {}) => ({
  kind: 'fullscreen', width: 390, opened: true, overflowPx: 0, sizes: [],
  viewport: { width: 390, height: 900 }, dialog: ltrb(0, 0, 390, 900), chart: ltrb(4, 120, 386, 890), innerOverflowPx: 0,
  menus: [ltrb(100, 200, 260, 480), ltrb(4, 110, 164, 300)],
  back: { closed: true, sameUrl: true, kept: true, scrolled: 0 }, ...over,
});

test('fullscreenVerdict passes a covering dialog with both menus inside and a clean Back', () => {
  assert.deepEqual(fullscreenVerdict(full()), []);
  assert.deepEqual(fullscreenVerdict(full({
    width: 1440, viewport: { width: 1440, height: 900 }, dialog: ltrb(0, 0, 1440, 900), chart: ltrb(14, 60, 1426, 880), menus: [],
  })), []);
});

test('fullscreenVerdict names every break, and stops at a dialog that never opened', () => {
  assert.deepEqual(reasons(fullscreenVerdict(full({ opened: false, dialog: null, chart: null, menus: [], back: null }))), ['not-opened']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ dialog: ltrb(0, 0, 390, 700) }))), ['not-full-screen', 'chart-past-edge']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ chart: null }))), ['no-chart']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ innerOverflowPx: 8 }))), ['dialog-sideways-scroll']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ overflowPx: 8 }))), ['sideways-scroll']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [null, ltrb(4, 110, 164, 300)] }))), ['layers-not-opened']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [ltrb(4, 110, 164, 300), ltrb(-96, 110, 64, 300)] }))), ['layers-off-screen']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [] }))), ['layers-not-opened']);
});

test('fullscreenVerdict: Back closes only the fullscreen', () => {
  const back = (over) => reasons(fullscreenVerdict(full({ back: { closed: true, sameUrl: true, kept: true, scrolled: 0, ...over } })));
  assert.deepEqual(back({ closed: false }), ['back-left-it-open']);
  assert.deepEqual(back({ sameUrl: false }), ['back-left-the-page']);
  assert.deepEqual(back({ kept: false }), ['back-rebuilt-the-page-chart']);
  assert.deepEqual(back({ scrolled: 40 }), ['back-moved-the-page']);
});

test('chart buttons are 44px up to 1023, the fullscreen close at every width', () => {
  const small = (width, name) => openVerdict(openFacts({ kind: 'fullscreen', width, sizes: [tgt(name, 32, 32)] }));
  assert.deepEqual(reasons(small(390, 'chart-button')), ['chart-button-under-44']);
  assert.deepEqual(reasons(small(1023, 'chart-button')), ['chart-button-under-44']);
  assert.deepEqual(small(1024, 'chart-button'), []);
  assert.deepEqual(reasons(small(1920, 'fullscreen-close')), ['fullscreen-close-under-44']);
});

test('compactVerdict: the chart is there, inside its pane, and has no toolbar', () => {
  const facts = (over = {}) => ({ host: ltrb(20, 100, 370, 500), pane: ltrb(0, 0, 390, 900), toolbars: 0, ...over });
  assert.deepEqual(compactVerdict(facts()), []);
  assert.deepEqual(reasons(compactVerdict(facts({ host: null }))), ['compact-missing']);
  assert.deepEqual(reasons(compactVerdict(facts({ host: ltrb(20, 100, 402, 500) }))), ['compact-past-edge']);
  assert.deepEqual(reasons(compactVerdict(facts({ toolbars: 1 }))), ['compact-toolbar']);
});

test('compactVerdict: a detail without the trade drawer (the table\'s own phone drawer) owes no chart', () => {
  const none = { host: null, pane: ltrb(0, 0, 390, 900), toolbars: 0 };
  assert.deepEqual(compactVerdict({ ...none, drawer: false }), []);
  assert.deepEqual(reasons(compactVerdict({ ...none, drawer: true })), ['compact-missing']);
});

const pill = (over = {}) => ({
  width: 390, state: 'stale', chip: 'Old price, 3m', pill: ltrb(220, 290, 330, 310), chipBox: ltrb(285, 292, 324, 308),
  plot: ltrb(4, 200, 386, 700), axis: ltrb(332, 200, 386, 600), strip: 'E 100.00 0R · SL 95.00 −1R', pointerEvents: 'none', ...over,
});

test('pillVerdict on a phone: left of the axis numbers, chip whole, plan in the strip', () => {
  assert.deepEqual(pillVerdict(pill()), []);
  assert.deepEqual(pillVerdict(pill({ state: 'closed', chip: 'Market closed' })), []);
  assert.deepEqual(reasons(pillVerdict(pill({ pill: null }))), ['pill-missing']);
  assert.deepEqual(reasons(pillVerdict(pill({ chip: 'Old price, 2m' }))), ['wrong-chip']);
  assert.deepEqual(reasons(pillVerdict(pill({ chip: null, chipBox: null }))), ['wrong-chip']);
  assert.deepEqual(reasons(pillVerdict(pill({ pill: ltrb(270, 290, 386, 310), chipBox: ltrb(330, 292, 380, 308) }))), ['covers-price-tags']);
  assert.deepEqual(reasons(pillVerdict(pill({ axis: null }))), ['no-axis']);
  assert.deepEqual(reasons(pillVerdict(pill({ pill: ltrb(-2, 290, 330, 310) }))), ['pill-outside-plot']);
  assert.deepEqual(reasons(pillVerdict(pill({ chipBox: ltrb(285, 292, 344, 308) }))), ['chip-cut']);
  assert.deepEqual(reasons(pillVerdict(pill({ strip: null }))), ['no-plan-strip']);
  assert.deepEqual(reasons(pillVerdict(pill({ strip: 'O 1 H 2 L 1 C 2' }))), ['no-plan-strip']);
  assert.deepEqual(reasons(pillVerdict(pill({ pointerEvents: 'auto' }))), ['takes-taps']);
});

test('pillVerdict from 640px: on the axis, no strip needed', () => {
  const wide = (over = {}) => pill({ width: 768, pill: ltrb(276, 290, 386, 310), chipBox: ltrb(340, 292, 380, 308), strip: null, ...over });
  assert.deepEqual(pillVerdict(wide()), []);
  assert.deepEqual(reasons(pillVerdict(wide({ pill: ltrb(220, 290, 330, 310), chipBox: ltrb(285, 292, 324, 308) }))), ['off-axis']);
});

test('chartFixture: 120 bars ending today around the entry, both levels, a layer to toggle', () => {
  const now = Date.UTC(2026, 10, 30, 15);
  const data = chartFixture('AAPL', { entry: 100, stop_loss: 95 }, now);
  assert.deepEqual([data.ticker, data.ohlcv.length, data.ohlcv.at(-1).t], ['AAPL', 120, Date.UTC(2026, 10, 30) / 1000]);
  assert.ok(data.ohlcv.every((b, i) => b.l <= Math.min(b.o, b.c) && b.h >= Math.max(b.o, b.c) && (i === 0 || b.t > data.ohlcv[i - 1].t)));
  assert.deepEqual(data.levels, { entry: 100, stop: 95, target1: 110, target2: 115, working_stop: null });
  assert.equal(data.indicators.rsi.length, 120);
  assert.equal(chartFixture('SPY', null, now).levels, null);
  assert.equal(chartFixture('X', { entry: null, stop_loss: 4 }, now).levels, null);
  assert.equal(chartFixture('X', { entry: 50, stop_loss: null }, now).levels.stop, 47.5);
  assert.equal(chartFixture('BE', { entry: 50, stop_loss: 50 }, now).levels.stop, 47.5);
});

test('quoteFixture: a 210s-old quote in session reads Old price, 3m, the closed one is out of session', () => {
  const now = Date.UTC(2026, 10, 30, 15);
  const stale = quoteFixture('AAPL', 100, 'stale', now);
  assert.equal(now - Date.parse(stale.quotes[0].as_of), 210_000);
  assert.deepEqual([stale.quotes[0].symbol, stale.quotes[0].price, stale.status.session], ['AAPL', 100, 'regular']);
  assert.equal(quoteFixture('AAPL', 100, 'closed', now).status.session, 'closed');
  assert.deepEqual(PILL_CHIPS, { stale: 'Old price, 3m', closed: 'Market closed' });
});

test('the compact chart probe answers the chart request itself, never the live market feed (V255-15c)', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  const probeOpen = /async function probeOpen[\s\S]*?\r?\n}\r?\n/.exec(src)?.[0] ?? '';
  assert.match(probeOpen, /probe\.compact[\s\S]*stubChart\(page/);
  assert.match(probeOpen, /unroute\(CHART_API\)/);
});

test('the audit page code probes fullscreen, the compact chart and the pill', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  for (const name of ['fullscreenVerdict', 'compactVerdict', 'pillVerdict', 'chartFixture', 'quoteFixture', 'goBack']) assert.match(src, new RegExp(name));
});

test('ROUTES: the events tab follows the providers tab (v261)', () => {
  assert.equal(ROUTES[ROUTES.indexOf('/system?tab=events') - 1], '/system?tab=providers');
});

// v257: the overview's fullscreen pair, the daily-R heatmap and its day panel.
test('the day panel is a detail probe on the overview, on fixtures', () => {
  assert.deepEqual(OPEN_PROBES.detail.filter((p) => p.day).map((p) => [p.route, p.required, p.analytics, p.open]),
    [['/insights/analytics', true, true, ['.daily-panel button.day[tabindex="0"]']]]);
});

const pair = (over = {}) => full({ menus: [], layers: false, charts: 2, chartCount: 2, chartSelector: '.equity-panel sb-time-series', ...over });

test('fullscreenVerdict: a probe without layers needs no menu on a phone; every other still does', () => {
  assert.deepEqual(fullscreenVerdict(pair()), []);
  assert.deepEqual(reasons(fullscreenVerdict(full({ menus: [] }))), ['layers-not-opened']);
});

test('fullscreenVerdict: a pair is complete, inside the sides, and may scroll down', () => {
  assert.deepEqual(reasons(fullscreenVerdict(pair({ chartCount: 1 }))), ['chart-missing']);
  assert.deepEqual(fullscreenVerdict(pair({ chart: ltrb(4, 120, 386, 1010) })), []);
  assert.deepEqual(reasons(fullscreenVerdict(pair({ chart: ltrb(4, 120, 402, 890) }))), ['chart-past-edge']);
  assert.deepEqual(reasons(fullscreenVerdict(full({ chart: ltrb(4, 120, 386, 1010) }))), ['chart-past-edge']);
});

test('fullscreenVerdict names the chart the probe looked for', () => {
  assert.deepEqual(fullscreenVerdict(pair({ chart: null, chartCount: 0 })),
    [{ reason: 'no-chart', selector: 'sb-chart-fullscreen dialog[open] .equity-panel sb-time-series' }]);
  assert.equal(fullscreenVerdict(full({ chart: null }))[0].selector, 'sb-chart-fullscreen dialog[open] sb-trade-chart');
  assert.equal(fullscreenVerdict(pair({ back: { closed: true, sameUrl: true, kept: false, scrolled: 0 } }))[0].selector,
    '.equity-panel sb-time-series');
});

const heat = (over = {}) => ({
  width: 390, days: 180, phone: true, cells: [{ width: 56, height: 44 }], stops: 1, newestFirst: true,
  grid: ltrb(20, 0, 370, 2400), panel: ltrb(10, 0, 380, 2500), scroll: null, overflowPx: 0, perRow: 5, ...over,
});
const wide = (over = {}) => heat({
  width: 1440, phone: false, cells: [{ width: 34, height: 28 }], newestFirst: false, perRow: null,
  grid: ltrb(60, 0, 2200, 200), panel: ltrb(50, 0, 1000, 300), scroll: { left: 1200, width: 2140, client: 940, right: 1000, overflowX: 'auto' }, ...over,
});

test('heatVerdict passes a phone, a tablet and a desktop grid', () => {
  assert.deepEqual(heatVerdict(heat()), []);
  assert.deepEqual(heatVerdict(wide({ width: 768, cells: [{ width: 44, height: 43.6 }] })), []);
  assert.deepEqual(heatVerdict(wide()), []);
  assert.deepEqual(heatVerdict(wide({ scroll: { left: 0, width: 900, client: 940, right: 1000, overflowX: 'auto' } })), []);
});

test('heatVerdict: no days is one finding, not six', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ days: 0, cells: [], stops: 0, grid: null }))), ['heat-missing']);
});

test('heatVerdict: cell sizes by device', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ cells: [{ width: 56, height: 44 }, { width: 43, height: 44 }] }))), ['day-cell-small']);
  assert.deepEqual(reasons(heatVerdict(wide({ width: 1023, cells: [{ width: 44, height: 40 }] }))), ['day-cell-small']);
  assert.deepEqual(reasons(heatVerdict(wide({ cells: [{ width: 34, height: 27 }] }))), ['day-cell-small']);
});

test('heatVerdict: orientation, order, five across, one tab stop', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ phone: false }))), ['wrong-orientation']);
  assert.deepEqual(reasons(heatVerdict(wide({ phone: true }))), ['wrong-orientation']);
  assert.deepEqual(reasons(heatVerdict(heat({ newestFirst: false }))), ['wrong-week-order']);
  assert.deepEqual(reasons(heatVerdict(wide({ newestFirst: true }))), ['wrong-week-order']);
  assert.deepEqual(reasons(heatVerdict(heat({ perRow: 4 }))), ['not-five-across']);
  assert.deepEqual(reasons(heatVerdict(wide({ stops: 2 }))), ['not-one-tab-stop']);
});

test('heatVerdict: the page never scrolls sideways and the grid scrolls only in its own box, from the latest week', () => {
  assert.deepEqual(reasons(heatVerdict(heat({ overflowPx: 4 }))), ['sideways-scroll']);
  assert.deepEqual(reasons(heatVerdict(heat({ grid: ltrb(20, 0, 384, 2400) }))), ['grid-past-panel']);
  assert.deepEqual(reasons(heatVerdict(heat({ scroll: { left: 0, width: 400, client: 350, right: 370, overflowX: 'auto' } }))), ['phone-scrolls-sideways']);
  const scroll = { left: 1200, width: 2140, client: 940, right: 1000, overflowX: 'auto' };
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: { ...scroll, left: 0 } }))), ['not-at-latest-week']);
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: { ...scroll, right: 1012 } }))), ['grid-past-panel']);
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: { ...scroll, overflowX: 'visible' } }))), ['no-own-scroller']);
  assert.deepEqual(reasons(heatVerdict(wide({ scroll: null }))), ['no-own-scroller']);
});

const window_ = { status: 'closed', closed_from: '2026-11-20T00:00:00+00:00', closed_to: '2026-11-21T00:00:00+00:00' };
const dayFacts = (over = {}) => ({
  date: '2026-11-20', expected: 3, rows: 3, sentence: true, innerOverflowPx: 0, past: 0, dialog: ltrb(0, 300, 390, 900),
  viewport: { width: 390, height: 900 }, link: window_, linkInView: true,
  closes: { Escape: { closed: true, focused: '2026-11-20' }, 'its button': { closed: true, focused: '2026-11-20' } },
  landed: { path: '/trades', requested: window_, note: 'Closed on 20 Nov 2026 (UTC)' },
  back: { sameUrl: true, days: 180, open: false }, ...over,
});

test('dayVerdict passes a day opened, closed twice, followed and left with Back', () => {
  assert.deepEqual(dayVerdict(dayFacts()), []);
});

test('dayVerdict stops at a panel that never opened', () => {
  assert.deepEqual(reasons(dayVerdict(dayFacts({ dialog: null }))), ['day-not-opened']);
});

test('dayVerdict: the content matches the day and fits', () => {
  assert.deepEqual(reasons(dayVerdict(dayFacts({ rows: 2 }))), ['wrong-trades']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ sentence: false }))), ['no-scope-sentence']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ innerOverflowPx: 3 }))), ['day-sideways-scroll']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ past: 1 }))), ['day-text-past-edge']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ linkInView: false }))), ['link-out-of-view']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ dialog: ltrb(0, 300, 402, 900) }))), ['day-off-screen']);
});

test('dayVerdict: both ways out close it and return the focus', () => {
  const closes = (over) => reasons(dayVerdict(dayFacts({ closes: { ...dayFacts().closes, ...over } })));
  assert.deepEqual(closes({ Escape: { closed: false, focused: null } }), ['Escape-left-it-open']);
  assert.deepEqual(closes({ 'its button': { closed: true, focused: null } }), ['its-button-lost-the-focus']);
  assert.deepEqual(closes({ Escape: { closed: true, focused: '2026-11-18' } }), ['Escape-lost-the-focus']);
});

test('dayVerdict: the link carries the UTC day, the list asks for it and says so, Back returns', () => {
  assert.deepEqual(reasons(dayVerdict(dayFacts({ link: { ...window_, closed_to: '2026-11-22T00:00:00+00:00' } }))), ['wrong-window']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ link: null }))), ['wrong-window']);
  const landed = (over) => reasons(dayVerdict(dayFacts({ landed: { ...dayFacts().landed, ...over } })));
  assert.deepEqual(landed({ path: '/trades/x' }), ['wrong-landing']);
  assert.deepEqual(landed({ requested: null }), ['list-not-narrowed']);
  assert.deepEqual(landed({ requested: { ...window_, closed_from: null } }), ['list-not-narrowed']);
  assert.deepEqual(landed({ note: null }), ['window-not-named']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ back: { sameUrl: false, days: 0, open: false } }))), ['back-not-to-overview']);
  assert.deepEqual(reasons(dayVerdict(dayFacts({ back: { sameUrl: true, days: 180, open: true } }))), ['back-reopened-the-day']);
});

test('ANALYTICS_API matches the three routed endpoints and nothing else', () => {
  const name = (path) => ANALYTICS_API.exec(path)?.[1] ?? null;
  assert.deepEqual(['equity-curve', 'r-histogram', 'daily-r'].map((n) => name(`/api/v1/analytics/${n}`)), ['equity-curve', 'r-histogram', 'daily-r']);
  assert.deepEqual(['performance', 'daily-r/x', 'heat-grid'].map((n) => name(`/api/v1/analytics/${n}`)), [null, null, null]);
});

test('the daily-R fixture: 60 weeks, 180 weekday closes, the last one busy; the same on every call', () => {
  const daily = analyticsFixture('daily-r');
  assert.deepEqual([daily.days.length, daily.closing_days, daily.as_of], [180, 180, '2026-11-20']);
  assert.ok(daily.days.every((d, i) => [1, 3, 5].includes(new Date(`${d.date}T00:00:00Z`).getUTCDay())
    && (i === 0 || d.date > daily.days[i - 1].date) && d.trades.length === d.n));
  const last = daily.days.at(-1);
  assert.deepEqual([last.date, last.n], ['2026-11-20', 3]);
  assert.ok(last.trades.some((t) => t.strategy.length > 30));
  assert.equal(daily.n, daily.days.reduce((sum, d) => sum + d.n, 0));
  for (const d of daily.days) assert.ok(Math.abs(d.r - d.trades.reduce((sum, t) => sum + t.r, 0)) < 1e-6);
  assert.deepEqual(analyticsFixture('daily-r'), daily);
});

test('the equity and histogram fixtures agree with the days', () => {
  const daily = analyticsFixture('daily-r');
  const equity = analyticsFixture('equity-curve');
  assert.equal(equity.points.length, daily.days.length);
  assert.ok(equity.points.every((p) => p.drawdown_r >= 0) && Math.max(...equity.points.map((p) => p.drawdown_r)) > 0);
  const hist = analyticsFixture('r-histogram');
  assert.deepEqual([hist.bins.length, hist.bins[0].lo, hist.bins[13].hi], [14, null, null]);
  assert.equal(hist.bins.reduce((sum, b) => sum + b.n, 0), hist.n);
  assert.equal(hist.n, daily.n);
  assert.deepEqual([hist.mean_r, hist.median_r].map((r) => Math.floor(r / 0.5)), [0, 0]);
  assert.ok([daily, equity, hist].every((b) => b.scope.ledger === 'main' && b.n >= 30));
});

test('every open-state wait outlasts the canvas reveal (V257-0)', () => {
  const settle = Number(/const OPEN_SETTLE_MS = (\d+);/.exec(readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8'))[1]);
  const drawIn = readFileSync(join(HERE, '..', 'src', 'app', 'ui', 'motion', 'draw-in.ts'), 'utf8');
  const reveal = Number(/DRAW_IN_CANVAS_MS = (\d+)/.exec(drawIn)[1]);
  assert.ok(settle >= reveal + 100, `${settle} against a ${reveal} ms reveal`);
});

test('the audit page code reads the chart, the fixtures and the day from the probe', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  for (const name of ['heatVerdict', 'dayVerdict', 'analyticsFixture', 'ANALYTICS_API', 'probe.layers', 'probe.charts', 'probe.day']) {
    assert.ok(src.includes(name), name);
  }
  assert.doesNotMatch(src, /querySelector\('sb-trade-chart'\)/);
});

// v275: the audit signs in as admin, as a viewer, or not at all (spec v274 B7).
describe('sessions (v275)', () => {
  const EDIT = Object.freeze({ route: '/credit', label: 'Credit — edit', click: '#edit', sessions: Object.freeze(['admin']) });
  const OPEN = Object.freeze({ route: '/credit', sessions: Object.freeze(['admin', 'viewer', 'anonymous']) });

  test('SESSIONS are the three ways in, admin first', () => {
    assert.deepEqual([...SESSIONS], ['admin', 'viewer', 'anonymous']);
  });

  test('a plain route string belongs to the admin and has no click', () => {
    assert.equal(routeOf('/risk'), '/risk');
    assert.deepEqual([...sessionsOf('/risk')], ['admin']);
    assert.equal(clickOf('/risk'), null);
  });

  test('an entry object carries its route, sessions and click', () => {
    assert.equal(routeOf(EDIT), '/credit');
    assert.deepEqual([...sessionsOf(EDIT)], ['admin']);
    assert.equal(clickOf(EDIT), '#edit');
    assert.deepEqual([...sessionsOf({ route: '/x' })], ['admin']);
    assert.equal(clickOf(OPEN), null);
  });

  test('auditKey: the label else the route, with the session named unless it is the admin', () => {
    assert.equal(auditKey('/risk'), '/risk');
    assert.equal(auditKey('/risk', 'admin'), '/risk');
    assert.equal(auditKey(EDIT), 'Credit — edit');
    assert.equal(auditKey(OPEN, 'viewer'), '/credit [viewer]');
    assert.equal(auditKey(OPEN, 'anonymous'), '/credit [anonymous]');
  });

  test('routesFor: the admin visits every entry; mid-transition drops click entries', () => {
    assert.deepEqual(routesFor('admin'), [...ROUTES]);
    assert.ok(routesFor('viewer').every((entry) => sessionsOf(entry).includes('viewer')));
    assert.ok(routesFor('admin', { midTransition: true }).every((entry) => clickOf(entry) === null));
  });

  test('profileMenuRoute: the first route this session visits, not the first of all', () => {
    for (const session of SESSIONS) {
      assert.equal(profileMenuRoute(session), routeOf(routesFor(session)[0]), session);
    }
    assert.equal(profileMenuRoute('viewer'), '/credit');
  });

  test('AUDIT_KEYS and visitedKeys: every key a run can report, and the ones this session reports', () => {
    for (const route of ROUTES) assert.ok(AUDIT_KEYS.includes(auditKey(route)), auditKey(route));
    assert.deepEqual([...visitedKeys('admin')], ROUTES.map((entry) => auditKey(entry)));
    assert.ok([...visitedKeys('viewer')].every((key) => key.endsWith(' [viewer]')));
  });

  test('validateAllow checks the route against the keys a run can report', () => {
    assert.doesNotThrow(() => validateAllow([entry({ route: '/risk' })], TODAY));
    assert.throws(() => validateAllow([entry({ route: '/risk [guest]' })], TODAY), /unknown route \/risk \[guest\]/);
  });

  test('needsIds: only routes with a :placeholder need the API ids', () => {
    assert.equal(needsIds(routesFor('admin')), true);
    assert.equal(needsIds(['/risk', OPEN, EDIT]), false);
    assert.equal(needsIds(['/risk', '/trades/:id']), true);
    assert.equal(needsIds(['/watchlist/:symbol', '/watchlist/:symbol']), true);
  });

  test('hasShell: the logged-out page has no rail, status button or profile menu to judge', () => {
    assert.equal(hasShell('admin'), true);
    assert.equal(hasShell('viewer'), true);
    assert.equal(hasShell('anonymous'), false);
  });

  test('parseArgs: --session defaults to admin, takes the three, refuses anything else', () => {
    assert.equal(parseArgs([]).session, 'admin');
    for (const session of SESSIONS) assert.equal(parseArgs(['--session', session]).session, session);
    assert.throws(() => parseArgs(['--session', 'guest']), /unknown session guest/);
    assert.throws(() => parseArgs(['--session']), /incomplete flag --session/);
  });

  test('sessionProblem: a viewer or logged-out run never mid-transitions, prunes or opens', () => {
    assert.equal(sessionProblem(parseArgs(['--prune', '--mid-transition'])), null);
    assert.equal(sessionProblem(parseArgs(['--session', 'viewer'])), null);
    assert.match(sessionProblem(parseArgs(['--session', 'viewer', '--mid-transition'])), /--mid-transition needs --session admin/);
    assert.match(sessionProblem(parseArgs(['--session', 'anonymous', '--prune'])), /--prune needs --session admin/);
    assert.match(sessionProblem(parseArgs(['--session', 'anonymous', '--open', 'dialog'])), /--open needs --session admin/);
  });

  test('viewerCredentials: both variables or nothing', () => {
    assert.deepEqual(viewerCredentials({ AUDIT_VIEWER_USERNAME: 'v', AUDIT_VIEWER_PASSWORD: 'p' }), { username: 'v', password: 'p' });
    assert.equal(viewerCredentials({ AUDIT_VIEWER_USERNAME: 'v' }), null);
    assert.equal(viewerCredentials({ AUDIT_VIEWER_PASSWORD: 'p' }), null);
    assert.equal(viewerCredentials({}), null);
  });

  test('/credit is visited by every session; its edit form by the admin only, opened by Edit or Add your details', () => {
    const credit = ROUTES.filter((entry) => routeOf(entry) === '/credit');
    assert.equal(credit.length, 2);
    assert.deepEqual([...sessionsOf(credit[0])], ['admin', 'viewer', 'anonymous']);
    assert.equal(clickOf(credit[0]), null);
    assert.equal(auditKey(credit[1]), 'Credit — edit');
    assert.deepEqual([...sessionsOf(credit[1])], ['admin']);
    assert.equal(clickOf(credit[1]), CREDIT_EDIT_CLICK);
    assert.equal(CREDIT_EDIT_CLICK, '[data-testid="credit-edit"], [data-testid="credit-add-details"]');
    assert.equal(ROUTES[ROUTES.indexOf(credit[1]) + 1], '/ui');
  });

  test('the viewer and logged-out runs visit /credit only; mid-transition skips the edit form', () => {
    assert.equal(routesFor('admin').length, 39);
    assert.deepEqual(routesFor('viewer').map(routeOf), ['/credit']);
    assert.deepEqual(routesFor('anonymous').map(routeOf), ['/credit']);
    assert.equal(routesFor('admin', { midTransition: true }).length, 38);
    assert.equal(needsIds(routesFor('viewer')), false);
    assert.equal(needsIds(routesFor('anonymous')), false);
  });

  test('the keys a run reports for /credit, and what the allow-list accepts', () => {
    assert.equal(AUDIT_KEYS.length, 41);
    assert.deepEqual([...visitedKeys('viewer')], ['/credit [viewer]']);
    assert.deepEqual([...visitedKeys('anonymous')], ['/credit [anonymous]']);
    assert.ok(visitedKeys('admin').has('Credit — edit'));
    assert.ok(!visitedKeys('admin').has('/credit [viewer]'));
    for (const route of ['/credit', 'Credit — edit', '/credit [viewer]', '/credit [anonymous]']) {
      assert.doesNotThrow(() => validateAllow([entry({ route })], TODAY), route);
    }
    assert.throws(() => validateAllow([entry({ route: '/credit [guest]' })], TODAY), /unknown route/);
  });
});

describe('removeTempProfile (v275)', () => {
  const locked = (code) => () => { throw Object.assign(new Error(code), { code }); };

  test('removes the folder with retries: Chromium releases its files late on Windows', () => {
    const calls = [];
    removeTempProfile('tmp-dir', (...args) => calls.push(args), () => assert.fail('nothing to warn about'));
    assert.deepEqual(calls, [['tmp-dir', { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }]]);
  });

  test('a folder still locked is reported, not thrown: the run keeps its verdict', () => {
    for (const code of ['EPERM', 'EBUSY', 'ENOTEMPTY']) {
      const warnings = [];
      removeTempProfile('tmp-dir', locked(code), (line) => warnings.push(line));
      assert.equal(warnings.length, 1);
      assert.match(warnings[0], /tmp-dir/);
    }
  });

  test('any other failure still throws', () => {
    assert.throws(() => removeTempProfile('tmp-dir', locked('EINVAL'), () => {}), /EINVAL/);
  });
});

describe('dropServiceWorkers (v277 follow-up)', () => {
  test('removes the stored workers only: the session cookie stays', () => {
    const calls = [];
    dropServiceWorkers('profile-dir', (...args) => calls.push(args));
    assert.deepEqual(calls, [[join('profile-dir', 'Default', 'Service Worker'),
      { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }]]);
  });

  test('a worker that cannot be removed ends the run: it would answer instead of the fixtures', () => {
    const locked = () => { throw Object.assign(new Error('EBUSY'), { code: 'EBUSY' }); };
    assert.throws(() => dropServiceWorkers('profile-dir', locked), /EBUSY/);
  });
});
