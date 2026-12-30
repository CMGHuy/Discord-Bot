/**
 * The pure half of the v179 layout audit (layout-audit.mjs): the routes it
 * visits, the checks it runs, argument parsing, placeholder resolution,
 * de-duplication and the allow-list verdict. No browser and no I/O, so
 * `node --test frontend/scripts/layout-audit-lib.test.mjs` covers all of it.
 * Spec: docs/superpowers/specs/2026-10-19-v179-mobile-layout-consistency-design.md §3.5, §6a.6.
 */

/** v275: what opens the Credit page's edit form -- Edit on a filled profile,
 *  Add your details on an empty one. */
export const CREDIT_EDIT_CLICK = '[data-testid="credit-edit"], [data-testid="credit-add-details"]';

/** Every route and tab (39) on the v202 paths (spec v202 §2): the old names are redirects and are
 *  not visited. `:id` is a trade id, `:plan` an open (else pending) trade's id, `:symbol` a
 *  watchlist symbol with trades, `:date` the day a closed trade closed -- resolved from the API at
 *  run time. A route or tab added to the app is added here in the same commit.
 *  An entry is the route string, or a frozen { route, label?, click?, sessions? } (v275): `label` names a second
 *  visit of the same route, `click` is pressed before measuring, `sessions` (default admin only) says which
 *  --session runs visit it. */
export const ROUTES = Object.freeze([
  '/dashboard',
  '/trades', '/trades/:id', '/trades/:id?tab=why', '/trades/:id?tab=chart', '/trades/:id?tab=journal',
  '/calendar', '/calendar/:date', '/trades/cancels',
  '/plans/:plan',
  '/insights/analytics', '/insights/analytics?tab=attribution', '/insights/analytics?tab=execution',
  '/insights/analytics?tab=edge', '/insights/analytics?tab=pipeline', '/insights/analytics?tab=tuning',
  '/insights/analytics?tab=partials', '/insights/analytics?tab=cancels', '/insights/analytics?tab=rth-cf', '/insights/analytics?tab=benchmark',
  '/insights/research', '/insights/reports', '/insights/reports?tab=gates', '/guide', '/guide/pipeline', '/guide/strategies',
  '/watchlist', '/watchlist/:symbol',
  '/risk',
  '/system', '/system?tab=logs', '/system?tab=scan', '/system?tab=providers', '/system?tab=events', '/system?tab=users', '/system/versions',
  Object.freeze({ route: '/credit', sessions: Object.freeze(['admin', 'viewer', 'anonymous']) }),
  Object.freeze({ route: '/credit', label: 'Credit — edit', click: CREDIT_EDIT_CLICK, sessions: Object.freeze(['admin']) }),
  '/ui',
]);

/** v275 (spec v274 B7): who the audit signs in as. */
export const SESSIONS = Object.freeze(['admin', 'viewer', 'anonymous']);
const ADMIN_ONLY = Object.freeze(['admin']);

export const routeOf = (entry) => (typeof entry === 'string' ? entry : entry.route);
export const sessionsOf = (entry) => (typeof entry === 'string' ? ADMIN_ONLY : entry.sessions ?? ADMIN_ONLY);
export const clickOf = (entry) => (typeof entry === 'string' ? null : entry.click ?? null);

/** The name a finding (and an allow-list entry) carries: the label, else the
 *  route, plus the session when it is not the admin. */
export function auditKey(entry, session = 'admin') {
  const base = typeof entry === 'string' ? entry : entry.label ?? entry.route;
  return session === 'admin' ? base : `${base} [${session}]`;
}

/** The entries a run visits. A mid-transition run measures the route's
 *  cross-fade, which a click entry would only repeat. */
export function routesFor(session, { midTransition = false } = {}) {
  return ROUTES.filter((entry) => sessionsOf(entry).includes(session) && !(midTransition && clickOf(entry)));
}

/** The one route whose visit also opens the profile menu: the session's first. */
export const profileMenuRoute = (session) => routeOf(routesFor(session)[0]);

/** Every key any run can report: what an allow-list entry may name. */
export const AUDIT_KEYS = Object.freeze(SESSIONS.flatMap((session) => routesFor(session).map((entry) => auditKey(entry, session))));

export const visitedKeys = (session) => new Set(routesFor(session).map((entry) => auditKey(entry, session)));

/** Not the global PLACEHOLDER below: a /g regex keeps lastIndex between .test calls. */
const HAS_PLACEHOLDER = /:(id|plan|symbol|date)\b/;
export const needsIds = (entries) => entries.some((entry) => HAS_PLACEHOLDER.test(routeOf(entry)));

/** The rail, live dock and profile menu are the shell's; the logged-out page has none. */
export const hasShell = (session) => session !== 'anonymous';

/** A viewer or logged-out run visits a subset of the routes: it cannot prune
 *  (every other entry would look stale), and the mid-transition and open
 *  probes are written for the admin's pages. */
export function sessionProblem(opts) {
  if (opts.session === 'admin') return null;
  if (opts.midTransition) return '--mid-transition needs --session admin';
  if (opts.prune) return '--prune needs --session admin (other sessions visit a subset of the routes)';
  return opts.open.length ? '--open needs --session admin' : null;
}

/** The viewer account for --session viewer, from the environment (the CLI
 *  loads .env into it first). Never printed. */
export function viewerCredentials(env) {
  const { AUDIT_VIEWER_USERNAME: username, AUDIT_VIEWER_PASSWORD: password } = env;
  return username && password ? { username, password } : null;
}

export const CHECKS = Object.freeze(['overflow', 'offscreen', 'clipped', 'tap', 'text', 'baseline', 'vcenter', 'hint', 'rail-label', 'dock', 'profile-menu', 'transition', 'open']);

/** Phone, tablet and desktop (docs/claude/ui-design.md § Device classes). */
export const FULL_WIDTHS = Object.freeze([390, 768, 1440]);

/** The two SPA grounds (specs v225, v277): Trading desk, the default, and Dark blue. The audit seeds one into localStorage before load. */
export const THEMES = Object.freeze(['desk', 'navy']);
/** The SPA's own key (ui/theme.service.ts THEME_PREF_KEY). */
export const THEME_KEY = 'ui.theme';
/** Navy runs write `<slug>@<width>-navy.png` and their own out dir, so both themes' shots sit side by side. */
export const themeSuffix = (theme) => (theme === 'navy' ? '-navy' : '');

/** Spec v253 Tests (Layout): the default run measures with every animation frozen at its end
 *  state and judges every check but `transition`. */
export const FROZEN_CHECKS = Object.freeze(CHECKS.filter((check) => check !== 'transition'));
/** `--mid-transition` re-measures only sideways overflow: each route entered in-app and measured as it lands (no
 *  route cross-fade since v277 §2.6), then each MID_MOTION_CASES overlay held half-way open; `transition` is a case
 *  whose opening animation never started, or a route that never replaced the page it was entered from. */
export const MID_TRANSITION_CHECKS = Object.freeze(['overflow', 'offscreen', 'transition']);
/** Where the run holds each case's opening animation: this share of its end time. */
export const MID_TRANSITION_FRACTION = 0.5;
export const runChecks = (midTransition) => (midTransition ? MID_TRANSITION_CHECKS : FROZEN_CHECKS);

/** A route template without its query: the cross-fade is skipped when only the query changes (V253-10). */
export const routePathOf = (route) => route.split('?')[0];
/** The page a mid-transition visit starts from: always a different path than the route. */
export const transitionFrom = (route) => (routePathOf(route) === '/dashboard' ? '/trades' : '/dashboard');

/** The app's base path, from where `fromPath` actually loaded (the server may serve it under /app). */
export function appPrefix(loadedPath, fromPath) {
  if (!loadedPath.endsWith(fromPath)) throw new Error(`loaded ${loadedPath}, expected a path ending ${fromPath}`);
  return loadedPath.slice(0, loadedPath.length - fromPath.length);
}

/** Frozen run: a finite animation jumps to its end, an infinite or unknown one is stopped at rest. */
export function freezeAction({ endTime, iterations } = {}) {
  return Number.isFinite(endTime) && Number.isFinite(iterations) ? 'finish' : 'cancel';
}

/** A mid-transition visit's findings: the sideways checks. `paused` is how many animations the visit held; since
 *  v277 §2.6 removed the route cross-fade, zero is no finding by itself (motionMidFindings judges the overlay cases). */
export function midTransitionFindings(raw, paused) {
  return paused >= 0 ? raw.filter((f) => f.check === 'overflow' || f.check === 'offscreen') : [];
}

export const defaultOutName = (theme, midTransition, session = 'admin') =>
  `swingbot-layout-audit${themeSuffix(theme)}${midTransition ? '-mid' : ''}${session === 'admin' ? '' : `-${session}`}`;
/** The tap check runs at or below this width: the 44px rule covers phone
 *  and tablet, `(pointer: coarse), (max-width: 1023px)` (v179 V179-2). */
export const TOUCH_MAX_WIDTH = 1023;
export const MIN_TAP_PX = 44;
export const MIN_TEXT_PX = 11;
export const MAX_BASELINE_OFFSET_PX = 2;
/** A table cell's content, or an icon beside its text, off centre by more than this. */
export const MAX_CENTER_OFFSET_PX = 2;

const DEFAULTS = Object.freeze({ base: 'http://localhost:1234', out: null, allow: null, prune: false, midTransition: false, settle: 1500, theme: 'desk', session: 'admin' });

function parseWidths(value) {
  const widths = value.split(',').map(Number);
  if (widths.some((width) => !Number.isInteger(width) || width < 320)) throw new Error(`bad --widths ${value}`);
  return widths;
}

/** The open states `--open` probes (spec v254 Tests): a row detail, a confirm dialog and the chart fullscreen (v255). */
export const OPEN_KINDS = Object.freeze(['detail', 'dialog', 'fullscreen']);

function parseOpen(value) {
  const kinds = value.split(',');
  if (kinds.some((kind) => !OPEN_KINDS.includes(kind))) throw new Error(`bad --open ${value}`);
  return [...new Set(kinds)];
}

/** The first selector with a visible match is clicked (tapped <= TOUCH_MAX_WIDTH). `required`: the
 *  route always has something to open. The dialog is the gallery's killswitch demo (confirms nothing). */
export const OPEN_PROBES = Object.freeze({
  detail: Object.freeze([
    Object.freeze({ route: '/trades', required: true, compact: true, open: ['sb-data-table li.compact-row button.compact-hit', 'sb-data-table tbody tr'] }),
    Object.freeze({ route: '/dashboard', required: false, compact: true, open: ['sb-positions-table li.compact-row button.compact-hit', 'sb-positions-table tbody tr'] }),
    Object.freeze({ route: '/calendar', required: false, open: ['.grid .cell button.value', 'ul.agenda button.agenda-hit'] }),
    Object.freeze({ route: '/insights/research', required: true,
      open: ['sb-panel:has(sb-toolbar) sb-data-table li.compact-row button.compact-hit', 'sb-panel:has(sb-toolbar) sb-data-table tbody tr'] }),
    // v257: the heatmap's latest day, on fixtures; judged by heatVerdict and dayVerdict as well.
    Object.freeze({ route: '/insights/analytics', required: true, analytics: true, day: true, open: ['.daily-panel button.day[tabindex="0"]'] }),
  ]),
  dialog: Object.freeze([
    Object.freeze({ route: '/ui', required: true, open: ['button[data-demo="killswitch"]'] }),
  ]),
  // `pill`: an open plan's chart is the one with the live pill (V255-13b).
  fullscreen: Object.freeze([
    ...[['/trades/:id?tab=chart', false], ['/plans/:plan', true], ['/watchlist/:symbol', false]]
      .map(([route, pill]) => Object.freeze({ route, required: true, pill, open: ['sb-chart-toolbar button.fullscreen'] })),
    // v257: two sb-time-series, no Layers menu; the selector matches on the page and inside the dialog.
    Object.freeze({
      route: '/insights/analytics', required: true, pill: false, open: ['.equity-bar sb-chart-toolbar button.fullscreen'],
      chart: '.equity-panel sb-time-series', charts: 2, layers: false, analytics: true,
    }),
  ]),
});

/** Injected around the dock check only: v254 phone toasts start just below the top bar, over the
 *  live strip that check taps, and which ones show depends on what the instance just announced. */
export const TOASTS_OFF_CSS = 'sb-toast-host { display: none !important; }';

/** What shows once each open state opened. */
export const OPEN_SELECTORS = Object.freeze({
  detail: 'sb-drawer dialog[open], sb-split-host.open section.pane',
  dialog: 'sb-confirm-dialog dialog[open]',
  fullscreen: 'sb-chart-fullscreen dialog[open]',
});

/** Named 44px targets (spec v254 Tests): judged <= TOUCH_MAX_WIDTH; `always` at every width (the
 *  divider exists on a fine pointer only). */
export const TARGET_SELECTORS = Object.freeze([
  Object.freeze({ name: 'hold', selector: 'sb-confirm-dialog button.confirm', always: false }),
  Object.freeze({ name: 'cancel', selector: 'sb-confirm-dialog button.cancel', always: false }),
  Object.freeze({ name: 'step', selector: 'sb-drawer .step-prev, sb-drawer .step-next, sb-split-host .pane .step', always: false }),
  Object.freeze({ name: 'close', selector: 'sb-drawer button.close, sb-split-host .pane button.close', always: false }),
  Object.freeze({ name: 'grab', selector: 'sb-drawer .grab', always: false }),
  Object.freeze({ name: 'divider', selector: 'sb-split-divider', always: true }),
  Object.freeze({ name: 'chart-button', selector: 'sb-chart-toolbar button', always: false }),
  Object.freeze({ name: 'fullscreen-close', selector: 'sb-chart-fullscreen .close', always: true }),
  Object.freeze({ name: 'day', selector: '.daily-panel button.day', always: false }),
  Object.freeze({ name: 'show-trades', selector: 'sb-daily-r-day-panel a.show', always: false }),
]);

const FLAGS = {
  '--base': (opts, value) => { opts.base = value.replace(/\/$/, ''); },
  '--widths': (opts, value) => { opts.widths = parseWidths(value); },
  '--out': (opts, value) => { opts.out = value; },
  '--allow': (opts, value) => { opts.allow = value; },
  '--settle': (opts, value) => { opts.settle = Number(value); },
  '--theme': (opts, value) => {
    if (!THEMES.includes(value)) throw new Error(`unknown theme ${value}`);
    opts.theme = value;
  },
  '--session': (opts, value) => {
    if (!SESSIONS.includes(value)) throw new Error(`unknown session ${value}`);
    opts.session = value;
  },
  '--open': (opts, value) => { opts.open = parseOpen(value); },
};

/** Flags that take no value: the option each one sets to true. */
const SWITCHES = Object.freeze({ '--prune': 'prune', '--mid-transition': 'midTransition' });

export function parseArgs(argv) {
  const opts = { ...DEFAULTS, widths: [...FULL_WIDTHS], open: [] };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (SWITCHES[flag]) {
      opts[SWITCHES[flag]] = true;
      continue;
    }
    const apply = FLAGS[flag];
    if (!apply || i + 1 >= argv.length) throw new Error(`unknown or incomplete flag ${flag}`);
    i += 1;
    apply(opts, argv[i]);
  }
  return opts;
}

const PLACEHOLDER = /:(id|plan|symbol|date)\b/g;

export function resolveRoute(template, ids) {
  return template.replace(PLACEHOLDER, (_, key) => {
    const value = ids[key];
    if (!value) throw new Error(`no ${key} to visit ${template}: the instance has no such data`);
    return encodeURIComponent(value);
  });
}

/** The ids the placeholders need, from four API answers; null where the
 *  instance has no such row (the CLI then refuses to run, never guesses). */
export function pickIds({ closed, open, pending, tickers }) {
  const trade = closed.items?.[0] ?? null;
  const plan = open.items?.[0] ?? pending.items?.[0] ?? null;
  const ticker = tickers.tickers?.find((t) => t.open_trades + t.closed_trades > 0) ?? null;
  return {
    id: trade?.id ?? null,
    date: trade?.closed_at ? trade.closed_at.slice(0, 10) : null,
    plan: plan?.id ?? null,
    symbol: ticker?.symbol ?? null,
  };
}

/**
 * The standard visually-hidden pattern: out of flow, a 1px box, clipped away.
 * Self-contained -- the audit sends its source into the page (no imports, no closures).
 */
export function isVisuallyHidden(style, rect) {
  const outOfFlow = style.position === 'absolute' || style.position === 'fixed';
  const tiny = rect.width <= 1 && rect.height <= 1;
  const clipped = (style.clipPath && style.clipPath !== 'none') || (style.clip && style.clip !== 'auto');
  return Boolean(outOfFlow && tiny && clipped);
}

/** The vcenter check's geometry, on plain {top, bottom, left, right, height}
 *  rects. Self-contained (no closures over module scope) because the audit
 *  ships it into the page as source, as it does isVisuallyHidden. */
export function vcenterGeometry() {
  const gap = (icon, t) => Math.min(Math.abs(t.left - icon.right), Math.abs(icon.left - t.right));
  return {
    /** How far inner's centre sits below outer's: positive is low, negative high. */
    centreOffset: (inner, outer) => (inner.top + inner.bottom) / 2 - (outer.top + outer.bottom) / 2,
    /** A cell's box without its padding and borders: where its content belongs. */
    contentBox: (rect, { padTop, padBottom, borderTop, borderBottom }) => ({
      top: rect.top + padTop + borderTop, bottom: rect.bottom - padBottom - borderBottom,
    }),
    /** The text line beside an icon: on its line and within maxGap px of either side, nearest first. */
    nearestBeside: (icon, rects, maxGap = 24) => rects
      .filter((t) => t.height > 0 && Math.min(t.bottom, icon.bottom) - Math.max(t.top, icon.top) > 0 && gap(icon, t) < maxGap)
      .sort((a, b) => gap(icon, a) - gap(icon, b))[0] ?? null,
  };
}


/**
 * One hint trigger, opened, measured and closed, where any step may throw because a slow page
 * re-rendered and detached the trigger mid-check. Such a trigger is skipped (onSkip gets the
 * step and the error's first line) and the run goes on: one vanished element must never abort
 * a 30-minute audit. Returns measure()'s result, or null when skipped. A close() failure after
 * a good measurement keeps the measurement.
 */
export async function probeHint({ open, measure, close, onSkip }) {
  let geometry;
  for (const [step, run] of [['open', open], ['measure', async () => { geometry = await measure(); }]]) {
    try {
      await run();
    } catch (error) {
      onSkip(step, String(error).split('\n')[0]);
      return null;
    }
  }
  try {
    await close();
  } catch (error) {
    onSkip('close', String(error).split('\n')[0]);
  }
  return geometry;
}

/**
 * probeHint, run a second time when the first measurement needs it (a zero-size popover). A
 * slow tab can re-render as the trigger is tapped, swapping in an identical trigger whose
 * popover is closed; a genuinely broken popover fails both tries, a re-render only the first.
 */
export async function probeHintTwice(steps, needsRetry) {
  const first = await probeHint(steps);
  if (first === null || !needsRetry(first)) return first;
  return probeHint(steps);
}

/** Sub-pixel slack for the hint check's viewport test: a rect at -0.4px is a rounding artefact, not off-screen. */
const HINT_EDGE_SLACK_PX = 0.5;

/**
 * The hint check's verdict (spec v194 A2) on one opened sb-hint popover: its
 * viewport rect, the viewport size, and whether the topmost element at its
 * centre and at its top-left + 8px is inside it (layout-audit.mjs
 * measureHint). The first failing rule is the reason: zero-size (never
 * opened), off-screen (any edge past the viewport), covered-center (an
 * ancestor clips it or something paints over it), covered-corner. Runs in
 * Node on the measured numbers, so unlike vcenterGeometry it is never
 * shipped into the page.
 */
export function hintVerdict(rect, viewport, hits) {
  if (!(rect.width > 0 && rect.height > 0)) return { ok: false, reason: 'zero-size' };
  const inside = rect.left >= -HINT_EDGE_SLACK_PX && rect.top >= -HINT_EDGE_SLACK_PX
    && rect.left + rect.width <= viewport.width + HINT_EDGE_SLACK_PX
    && rect.top + rect.height <= viewport.height + HINT_EDGE_SLACK_PX;
  if (!inside) return { ok: false, reason: 'off-screen' };
  if (!hits.center) return { ok: false, reason: 'covered-center' };
  if (!hits.corner) return { ok: false, reason: 'covered-corner' };
  return { ok: true, reason: null };
}

/** Narrowest width the icon rail shows at: below it (the shell's 639px phone breakpoint) the bottom
 *  tab bar navigates, and its tabs carry visible labels. */
export const RAIL_MIN_WIDTH = 640;

/** Collapses runs of whitespace and trims, so a tooltip's template indentation is no difference. */
const squash = (value) => String(value ?? '').replace(/\s+/g, ' ').trim();

/**
 * The rail-label check's verdict (v247 Decision 12, spec v240 §5) on one icon-rail entry: its
 * accessible name and the text of the role="tooltip" its aria-describedby points at (null when
 * none does; layout-audit.mjs auditRailLabels). No name fails first, then no tooltip, then a
 * tooltip whose text is not the name. The id stays 'rail-label': CHECKS is pinned.
 */
export function railLabelVerdict(entry) {
  const name = squash(entry.name);
  if (!name) return { ok: false, reason: 'no-name' };
  if (entry.tooltip === null || entry.tooltip === undefined) return { ok: false, reason: 'no-tooltip' };
  if (squash(entry.tooltip) !== name) return { ok: false, reason: 'tooltip-not-name' };
  return { ok: true, reason: null };
}

/** The width the Live dock docks from (ui/breakpoints.ts md, DockState.docked). Below it the live
 *  strip opens the dock as a sheet (spec v202 §3). */
export const DOCK_MIN_WIDTH = 1024;
/** Sub-pixel slack: rects meeting at a shared edge, or a sheet at -0.4px, are rounding, not a defect. */
const DOCK_EDGE_SLACK_PX = 0.5;
/** Split view (spec v254 §1.2): from 1440 to 1919 an open split detail folds the column to a 56px
 *  strip; from 1920 nothing folds. */
export const WIDE_MIN_WIDTH = 1440;
export const XL_MIN_WIDTH = 1920;
export const FOLDED_LIVE_PX = 56;
const inFoldRange = (f) => f.width >= WIDE_MIN_WIDTH && f.width < XL_MIN_WIDTH;
const columnWidth = (f) => (f.column ? f.column.right - f.column.left : 0);

const overlapPx = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left);
const outsideViewport = (r, v) => r.left < -DOCK_EDGE_SLACK_PX || r.top < -DOCK_EDGE_SLACK_PX
  || r.right > v.width + DOCK_EDGE_SLACK_PX || r.bottom > v.height + DOCK_EDGE_SLACK_PX;
const isDocked = (f) => f.width >= DOCK_MIN_WIDTH;

/** One rule per reason, in the order they are judged; the first that fails is the finding. */
const DOCK_RULES = Object.freeze([
  ['no-column', (f) => isDocked(f) && !f.column],
  ['overlaps-workspace', (f) => isDocked(f) && Boolean(f.workspace) && overlapPx(f.column, f.workspace) > DOCK_EDGE_SLACK_PX],
  ['strip-when-docked', (f) => isDocked(f) && f.strip],
  ['not-folded', (f) => inFoldRange(f) && Boolean(f.detailOpen) && columnWidth(f) > FOLDED_LIVE_PX + DOCK_EDGE_SLACK_PX],
  ['folded-at-xl', (f) => f.width >= XL_MIN_WIDTH && Boolean(f.folded)],
  ['docked-below-1024', (f) => !isDocked(f) && Boolean(f.column)],
  ['no-strip', (f) => !isDocked(f) && !f.strip],
  ['sheet-not-opened', (f) => !isDocked(f) && !f.sheet],
  ['sheet-off-screen', (f) => !isDocked(f) && outsideViewport(f.sheet, f.viewport)],
]);

/** The element each dock finding points at (layout-audit.mjs prints it as the selector). */
export const DOCK_SELECTORS = Object.freeze({
  'no-column': 'aside.live-column',
  'overlaps-workspace': 'aside.live-column',
  'strip-when-docked': 'sb-live-strip',
  'not-folded': 'aside.live-column',
  'folded-at-xl': 'aside.live-column.folded',
  'docked-below-1024': 'aside.live-column',
  'no-strip': 'sb-live-strip',
  'sheet-not-opened': 'sb-live-sheet [role=dialog]',
  'sheet-off-screen': 'sb-live-sheet [role=dialog]',
});

/**
 * The dock check's verdict (spec v202 §8 "Layout", v203) on one page's measured facts:
 * `{ width, column, workspace, strip, sheet, viewport }`. `column` is aside.live-column's rect,
 * `workspace` main.workspace's content box, `strip` whether the live strip shows, `sheet` the opened
 * sheet dialog's rect (null when none opened); rects are {left, right, top, bottom} or null.
 * `detailOpen` (a split detail is open) and `folded` (the column is the folded strip) are false when
 * absent. Runs in Node on the measured numbers, never shipped into the page.
 */
export function dockVerdict(facts) {
  const broken = DOCK_RULES.find(([, fails]) => fails(facts));
  return broken ? { ok: false, reason: broken[0] } : { ok: true, reason: null };
}

const TARGET_SLACK_PX = 0.5;
const judged = (width, name) => width <= TOUCH_MAX_WIDTH || TARGET_SELECTORS.some((t) => t.name === name && t.always);

/** Verdict on `{ kind, width, opened, overflowPx, sizes }` (sizes: visible TARGET_SELECTORS matches
 *  as `{ name, selector, width, height }`): `[{ reason, selector }]`, empty when it passes. */
export function openVerdict(facts) {
  if (!facts.opened) return [{ reason: 'not-opened', selector: OPEN_SELECTORS[facts.kind] }];
  const found = facts.overflowPx > 0 ? [{ reason: 'sideways-scroll', selector: 'document' }] : [];
  for (const target of facts.sizes) {
    if (judged(facts.width, target.name) && Math.min(target.width, target.height) < MIN_TAP_PX - TARGET_SLACK_PX) {
      found.push({ reason: `${target.name}-under-44`, selector: target.selector });
    }
  }
  return found;
}

/** The profile menu holds the phone's only theme switch (spec v225), so at phone widths the audit
 *  opens it: below RAIL_MIN_WIDTH, i.e. 390 of the three widths. */
export const PROFILE_MENU_MAX_WIDTH = RAIL_MIN_WIDTH - 1;

const PROFILE_MENU_RULES = Object.freeze([
  ['menu-not-opened', (f) => !f.menu],
  ['menu-off-screen', (f) => outsideViewport(f.menu, f.viewport)],
  ['no-theme-row', (f) => f.segments.length < 2],
  ['segment-under-44', (f) => f.segments.some((width) => width < MIN_TAP_PX - DOCK_EDGE_SLACK_PX)],
]);

export const PROFILE_MENU_SELECTORS = Object.freeze({
  'menu-not-opened': 'sb-profile-menu [role=menu]',
  'menu-off-screen': 'sb-profile-menu [role=menu]',
  'no-theme-row': 'sb-profile-menu .theme-control',
  'segment-under-44': 'sb-profile-menu .theme-control .segment',
});

/** Verdict on `{ menu, segments, viewport }`: the opened menu's rect (or null), the widths of the
 *  Theme row's segments, the viewport size. Runs in Node on measured numbers. */
export function profileMenuVerdict(facts) {
  const broken = PROFILE_MENU_RULES.find(([, fails]) => fails(facts));
  return broken ? { ok: false, reason: broken[0] } : { ok: true, reason: null };
}

const EDGE = DOCK_EDGE_SLACK_PX;
const isPhoneWidth = (f) => f.width < RAIL_MIN_WIDTH;
const within = (a, b) => a.left >= b.left - EDGE && a.right <= b.right + EDGE && a.top >= b.top - EDGE && a.bottom <= b.bottom + EDGE;
/** Every broken rule of a `[reason, selector, fails]` table. */
const brokenRules = (rules, facts) => rules.filter(([, , fails]) => fails(facts))
  .map(([reason, selector]) => ({ reason, selector: typeof selector === 'function' ? selector(facts) : selector }));

const FULLSCREEN = OPEN_SELECTORS.fullscreen;
const LAYERS = 'sb-chart-toolbar [role=menu]';
const covers = (r, v) => r.left <= EDGE && r.top <= EDGE && r.right >= v.width - EDGE && r.bottom >= v.height - EDGE;
const chartOf = (f) => f.chartSelector ?? 'sb-trade-chart';
const chartInDialog = (f) => `${FULLSCREEN} ${chartOf(f)}`;
const insideSides = (a, b) => a.left >= b.left - EDGE && a.right <= b.right + EDGE;
/** A pair scrolls in a short sheet by design: only its sides are judged. */
const chartFits = (f) => (f.charts > 1 ? insideSides : within)(f.chart, f.dialog);
const needsLayers = (f) => isPhoneWidth(f) && f.layers !== false;
const FULLSCREEN_RULES = Object.freeze([
  ['not-full-screen', FULLSCREEN, (f) => !covers(f.dialog, f.viewport)],
  ['dialog-sideways-scroll', FULLSCREEN, (f) => f.innerOverflowPx > 0],
  ['no-chart', chartInDialog, (f) => !f.chart],
  ['chart-missing', chartInDialog, (f) => Boolean(f.chart) && f.charts > 1 && f.chartCount < f.charts],
  ['chart-past-edge', chartInDialog, (f) => Boolean(f.chart) && !chartFits(f)],
  ['layers-not-opened', LAYERS, (f) => needsLayers(f) && (f.menus.length === 0 || f.menus.includes(null))],
  ['layers-off-screen', LAYERS, (f) => f.menus.some((m) => m && outsideViewport(m, f.viewport))],
  ['back-left-it-open', FULLSCREEN, (f) => !f.back.closed],
  ['back-left-the-page', 'document', (f) => !f.back.sameUrl],
  ['back-rebuilt-the-page-chart', chartOf, (f) => !f.back.kept],
  ['back-moved-the-page', 'document', (f) => Math.abs(f.back.scrolled) > 1],
]);

/** Verdict on the opened chart fullscreen (spec v255 §4, Handoff 12): openVerdict's facts plus
 *  `{ viewport, dialog, chart, innerOverflowPx, menus, back }`. `menus` are the Layers menus opened
 *  on a phone (page, then fullscreen; null = it did not open); `back` is the page after browser Back.
 *  `chartSelector`, `charts` and `layers` are the probe's (v257); `chartCount` is how many charts the dialog shows. */
export function fullscreenVerdict(facts) {
  const common = openVerdict(facts);
  return facts.opened ? [...common, ...brokenRules(FULLSCREEN_RULES, facts)] : common;
}

const COMPACT = 'sb-plan-chart.detail-chart';
const COMPACT_RULES = Object.freeze([
  // `drawer` false: the detail that opened is the table's own phone drawer, which carries no chart by design.
  ['compact-missing', COMPACT, (f) => f.drawer !== false && !f.host],
  ['compact-past-edge', COMPACT, (f) => Boolean(f.host) && (f.host.left < f.pane.left - EDGE || f.host.right > f.pane.right + EDGE)],
  ['compact-toolbar', `${COMPACT} sb-chart-toolbar`, (f) => f.toolbars > 0],
]);

/** Verdict on the compact chart in an open detail (§1.6): `{ host, pane, toolbars, drawer }`; `drawer` is
 *  whether the trade drawer (the detail that embeds the chart) is what opened. */
export const compactVerdict = (facts) => brokenRules(COMPACT_RULES, facts);

/** The chip each probed pill state must read. */
export const PILL_CHIPS = Object.freeze({ stale: 'Old price, 3m', closed: 'CLOSED' });
const PILL = '.plot > sb-live-pill';
const PILL_RULES = Object.freeze([
  ['wrong-chip', `${PILL} .chip`, (f) => f.chip !== PILL_CHIPS[f.state]],
  ['pill-outside-plot', PILL, (f) => !within(f.pill, f.plot)],
  ['chip-cut', `${PILL} .chip`, (f) => Boolean(f.chipBox) && !within(f.chipBox, f.pill)],
  ['no-axis', '.plot table td', (f) => !f.axis],
  ['covers-price-tags', PILL, (f) => isPhoneWidth(f) && Boolean(f.axis) && f.pill.right > f.axis.left + 1],
  ['off-axis', PILL, (f) => !isPhoneWidth(f) && Math.abs(f.pill.right - f.plot.right) > 1],
  ['no-plan-strip', 'sb-chart-info-strip .plan', (f) => isPhoneWidth(f) && !/\bE \S.*\bSL \S/.test(f.strip ?? '')],
  ['takes-taps', PILL, (f) => f.pointerEvents !== 'none'],
]);

/** Verdict on the live pill with the quote exactly on the entry (D5, Handoff 22): on a phone it
 *  stays left of the axis numbers and the plan reads in the strip; from 640px it sits on the axis. */
export function pillVerdict(facts) {
  return facts.pill ? brokenRules(PILL_RULES, facts) : [{ reason: 'pill-missing', selector: PILL }];
}

const DAY_BUTTON = '.daily-panel button.day';
const HEAT_SCROLL = '.daily-panel .scroll';
/** 44px on every touch or narrow screen, 28px with a mouse (spec v255 §2.3). */
const minCell = (f) => (f.width <= TOUCH_MAX_WIDTH ? MIN_TAP_PX : 28) - TARGET_SLACK_PX;
const gridPast = (f) => (isPhoneWidth(f) ? f.grid.right : f.scroll?.right ?? 0) > f.panel.right + EDGE;
const scrollsOwn = (f) => Boolean(f.scroll) && /^(auto|scroll)$/.test(f.scroll.overflowX);
const atLatest = (f) => f.scroll.left + f.scroll.client >= f.scroll.width - 1;
const HEAT_RULES = Object.freeze([
  ['day-cell-small', DAY_BUTTON, (f) => f.cells.some((c) => Math.min(c.width, c.height) < minCell(f))],
  ['wrong-orientation', '.daily-panel .weeks', (f) => f.phone !== isPhoneWidth(f)],
  ['wrong-week-order', '.daily-panel .weeks', (f) => f.newestFirst !== isPhoneWidth(f)],
  ['not-five-across', '.daily-panel .weeks', (f) => isPhoneWidth(f) && f.perRow !== 5],
  ['not-one-tab-stop', DAY_BUTTON, (f) => f.stops !== 1],
  ['sideways-scroll', 'document', (f) => f.overflowPx > 0],
  ['grid-past-panel', '.daily-panel', gridPast],
  ['phone-scrolls-sideways', HEAT_SCROLL, (f) => isPhoneWidth(f) && Boolean(f.scroll) && f.scroll.width > f.scroll.client + 1],
  ['no-own-scroller', HEAT_SCROLL, (f) => !isPhoneWidth(f) && !scrollsOwn(f)],
  ['not-at-latest-week', HEAT_SCROLL, (f) => !isPhoneWidth(f) && scrollsOwn(f) && !atLatest(f)],
]);

/** Verdict on the closed heatmap (spec v255 §2.3): `{ width, days, phone, cells, stops, newestFirst,
 *  perRow, grid, panel, scroll, overflowPx }`. `scroll` is null when the grid has no scroller. */
export const heatVerdict = (facts) =>
  (facts.days > 0 ? brokenRules(HEAT_RULES, facts) : [{ reason: 'heat-missing', selector: DAY_BUTTON }]);

const DAY_PANEL = 'sb-daily-r-day-panel';
const nextDate = (date) => new Date(Date.parse(`${date}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
const isDayWindow = (w, date) => w?.status === 'closed' && w.closed_from === `${date}T00:00:00+00:00`
  && w.closed_to === `${nextDate(date)}T00:00:00+00:00`;
const DAY_RULES = Object.freeze([
  ['wrong-trades', `${DAY_PANEL} ul.trades`, (f) => f.rows !== f.expected],
  ['no-scope-sentence', `${DAY_PANEL} .note`, (f) => !f.sentence],
  ['day-sideways-scroll', DAY_PANEL, (f) => f.innerOverflowPx > 0],
  ['day-text-past-edge', DAY_PANEL, (f) => f.past > 0],
  ['day-off-screen', DAY_PANEL, (f) => outsideViewport(f.dialog, f.viewport)],
  ['link-out-of-view', `${DAY_PANEL} a.show`, (f) => !f.linkInView],
  ['wrong-window', `${DAY_PANEL} a.show`, (f) => !isDayWindow(f.link, f.date)],
  ['wrong-landing', 'document', (f) => f.landed.path !== '/trades'],
  ['list-not-narrowed', 'document', (f) => !isDayWindow(f.landed.requested, f.date)],
  ['window-not-named', '.close-window', (f) => !f.landed.note],
  ['back-not-to-overview', 'document', (f) => !f.back.sameUrl || f.back.days === 0],
  ['back-reopened-the-day', DAY_PANEL, (f) => f.back.open],
]);

function closeFindings(facts) {
  return Object.entries(facts.closes).flatMap(([by, after]) => {
    const name = by.replace(/ /g, '-');
    if (!after.closed) return [{ reason: `${name}-left-it-open`, selector: DAY_PANEL }];
    return after.focused === facts.date ? [] : [{ reason: `${name}-lost-the-focus`, selector: DAY_BUTTON }];
  });
}

/** Verdict on the day panel (spec v255 §2.3): its content and geometry while open, both ways out
 *  (`closes`, by name), where its link lands (`landed`) and what Back returns to (`back`). */
export function dayVerdict(facts) {
  if (!facts.dialog) return [{ reason: 'day-not-opened', selector: DAY_PANEL }];
  return [...brokenRules(DAY_RULES, facts), ...closeFindings(facts)];
}

const DAY_S = 86_400;
const FIXTURE_BARS = 120;

/** A break-even stop equals the entry: the fixture keeps the levels apart. */
function fixtureLevels(row) {
  const entry = row?.entry ?? null;
  if (entry === null) return null;
  const stop = row.stop_loss === null || row.stop_loss === entry ? entry * 0.95 : row.stop_loss;
  return { entry, stop, target1: entry + 2 * (entry - stop), target2: entry + 3 * (entry - stop), working_stop: null };
}

/** A `GET /market/chart/:ticker` body: 120 daily bars within 3% of the entry, RSI so a layer exists. */
export function chartFixture(ticker, row, nowMs) {
  const base = row?.entry ?? 100;
  const last = Math.floor(nowMs / 1000 / DAY_S) * DAY_S;
  const ohlcv = Array.from({ length: FIXTURE_BARS }, (_, i) => {
    const o = base * (1 + 0.02 * Math.sin(i / 6));
    const c = base * (1 + 0.02 * Math.sin((i + 1) / 6));
    return { t: last - (FIXTURE_BARS - 1 - i) * DAY_S, o, h: Math.max(o, c) * 1.01, l: Math.min(o, c) * 0.99, c, v: 1_000_000 };
  });
  return {
    ticker, ohlcv, indicators: { rsi: ohlcv.map((_, i) => 50 + 20 * Math.sin(i / 6)) }, volume_profile: [],
    levels: fixtureLevels(row), overlays: [], notes: [], currency: '$',
  };
}

/** The age the stale quote carries: CLOCK lags by up to 30 s, so 180..239 s still reads 3m. */
const STALE_QUOTE_MS = 210_000;

/** A `GET /market/updates` body with one quote, stale in session or after the close. */
export function quoteFixture(ticker, price, state, nowMs) {
  return {
    cursor: new Date(nowMs).toISOString(),
    quotes: [{ symbol: ticker, price, as_of: new Date(nowMs - STALE_QUOTE_MS).toISOString(), refreshing: false, error: null, error_at: null }],
    snapshots: [],
    status: {
      session: state === 'closed' ? 'closed' : 'regular', last_close_at: null, stale_price_s: 120,
      heartbeat: { beat_at: new Date(nowMs).toISOString(), cadence_s: 15, stalled: false },
    },
  };
}

/** The overview's three routed endpoints; group 1 names the fixture. */
export const ANALYTICS_API = /\/api\/v1\/analytics\/(equity-curve|r-histogram|daily-r)(?:\?|$)/;

const FIXTURE_WEEKS = 60;
const FIXTURE_LAST_MONDAY = Date.UTC(2026, 10, 16);
const FIXTURE_TICKERS = ['AAPL', 'MSFT', 'SPY'];
const FIXTURE_STRATEGIES = ['RSI', 'Support/Resistance with volume profile confirmation', 'Fibonacci'];
/** Repeats every eleven trades: mean 0.255R, median 0.2R, both in [0, 0.5). */
const FIXTURE_R = [-1, 0.2, 1.6, -0.4, 0.1, -1, 2.2, 0.4, -1, 0.3, 1.4];
const round4 = (x) => Math.round(x * 10_000) / 10_000;
const sumR = (trades) => round4(trades.reduce((sum, t) => sum + t.r, 0));

/** Mon, Wed and Fri of sixty weeks; the last Friday has three closes, every other day one. */
function fixtureDays() {
  let k = 0;
  const count = (week, dow) => (week === FIXTURE_WEEKS - 1 && dow === 4 ? 3 : 1);
  const makeTrade = (_, i) => {
    const r = FIXTURE_R[k % FIXTURE_R.length];
    k += 1;
    return { trade_id: `fixture-${k}`, ticker: FIXTURE_TICKERS[i], strategy: FIXTURE_STRATEGIES[i], r };
  };
  return Array.from({ length: FIXTURE_WEEKS }, (_, week) => [0, 2, 4].map((dow) => {
    const at = FIXTURE_LAST_MONDAY - ((FIXTURE_WEEKS - 1 - week) * 7 - dow) * DAY_S * 1000;
    const trades = Array.from({ length: count(week, dow) }, makeTrade);
    return { date: new Date(at).toISOString().slice(0, 10), r: sumR(trades), n: trades.length, trades };
  })).flat();
}

function equityPoints(days) {
  let cum = 0;
  let peak = 0;
  return days.map((d) => {
    cum = round4(cum + d.r);
    peak = Math.max(peak, cum);
    return { date: d.date, cum_r: cum, drawdown_r: round4(peak - cum), cum_pnl: round4(cum * 100), cum_pct: cum };
  });
}

function fixtureBins(rs) {
  const edges = Array.from({ length: 13 }, (_, i) => -2 + i * 0.5);
  const bounds = [[null, -2], ...edges.slice(0, -1).map((lo, i) => [lo, edges[i + 1]]), [4, null]];
  return bounds.map(([lo, hi]) => ({ lo, hi, n: rs.filter((r) => (lo === null || r >= lo) && (hi === null || r < hi)).length }));
}

const FIXTURE_BODIES = {
  'daily-r': (days) => ({ days, closing_days: days.length, skipped_n: 0 }),
  'equity-curve': (days) => ({ points: equityPoints(days), points_n: days.length, fx_missing_count: 0 }),
  'r-histogram': (days) => {
    const rs = days.flatMap((d) => d.trades.map((t) => t.r)).sort((a, b) => a - b);
    const mean = (xs) => round4(xs.reduce((a, b) => a + b, 0) / xs.length);
    const mid = rs.length / 2;
    const median = rs.length % 2 ? rs[Math.floor(mid)] : round4((rs[mid - 1] + rs[mid]) / 2);
    return { bins: fixtureBins(rs), mean_r: mean(rs), median_r: median, mean_r_ex_top: mean(rs.slice(0, -1)), skipped_n: 0 };
  },
};

/** One overview payload; fixed dates, so a shot is the same whichever day it is taken. */
export function analyticsFixture(name) {
  const days = fixtureDays();
  return {
    ...FIXTURE_BODIES[name](days), as_of: days.at(-1).date, n: days.reduce((sum, d) => sum + d.n, 0),
    scope: { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null },
  };
}

const findingKey = (f) =>`${f.route} @${f.width} ${f.check} ${f.selector}`;

export function dedupe(findings) {
  const byKey = new Map();
  for (const f of findings) {
    const seen = byKey.get(findingKey(f));
    if (seen) seen.count += 1;
    else byKey.set(findingKey(f), { ...f, count: 1 });
  }
  return [...byKey.values()];
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const ENTRY_RULES = [
  [(e) => AUDIT_KEYS.includes(e.route), (e) => `unknown route ${e.route}`],
  [(e) => e.width === '*' || Number.isInteger(e.width), () => "width must be '*' or a number"],
  [(e) => CHECKS.includes(e.check), (e) => `unknown check ${e.check}`],
  [(e) => typeof e.selector === 'string' && e.selector.length > 0, () => 'selector is empty'],
  [(e) => typeof e.reason === 'string' && e.reason.trim().length >= 10, () => 'every entry needs a reason (10+ characters)'],
  [(e, today) => DATE.test(e.date ?? '') && e.date <= today, () => 'date must be YYYY-MM-DD and not in the future'],
];

export function validateAllow(entries, today) {
  entries.forEach((entry, index) => {
    const broken = ENTRY_RULES.find(([ok]) => !ok(entry, today));
    if (broken) throw new Error(`allow-list entry ${index} (${entry.selector || '?'}): ${broken[1](entry)}`);
  });
}

const matches = (entry, f) => entry.route === f.route && entry.check === f.check
  && entry.selector === f.selector && (entry.width === '*' || entry.width === f.width);

/** The verdict: findings no entry names, findings an entry names (with its
 *  reason), and entries nothing matched any more (stale). */
export function classify(findings, allow, today) {
  validateAllow(allow, today);
  const used = new Set();
  const unallowed = [];
  const allowed = [];
  for (const f of findings) {
    const index = allow.findIndex((entry) => matches(entry, f));
    if (index < 0) {
      unallowed.push(f);
      continue;
    }
    used.add(index);
    allowed.push({ ...f, reason: allow[index].reason });
  }
  return { unallowed, allowed, stale: allow.filter((_, index) => !used.has(index)) };
}

/** Whether a run at `widths` that judged `checks` can call `entry` stale. */
export const inScope = (entry, widths, checks = CHECKS) => checks.includes(entry.check)
  && (entry.width === '*' || widths.includes(entry.width));

export function formatFinding(f) {
  const text = f.text ? ` "${f.text}"` : '';
  const repeat = f.count > 1 ? ` (x${f.count})` : '';
  return `${f.route} @${f.width} ${f.check} ${f.selector}${text} -- ${f.detail}${repeat}`;
}

export function countByCheck(findings) {
  const counts = Object.fromEntries(CHECKS.map((check) => [check, 0]));
  for (const f of findings) counts[f.check] += 1;
  return counts;
}

/** Same file names as browse.mjs `shots`. */
export function slug(path) {
  return path.replace(/^\//, '').replace(/[^a-zA-Z0-9]+/g, '_').replace(/_$/, '') || 'root';
}

/** Spec v277 §2.6 (correction 6): the overlays `--mid-transition` holds half-way open, each only at the widths where
 *  it exists. `route` is where the held frame is measured (a ROUTES path, so an allow-list entry validates; cases may
 *  share one), `open` the selector the driver clicks (its first visible match), `animations` the CSS animation names
 *  held (any one counts: the drawer rises as a sheet below 640), `minWidth`/`maxWidth` the inclusive width range. */
export const MID_MOTION_CASES = Object.freeze([
  Object.freeze({ id: 'drawer', route: '/ui', open: 'button[data-demo="drawer"]', animations: Object.freeze(['sb-drawer-in', 'sb-sheet-in']), minWidth: 0, maxWidth: Infinity }),
  Object.freeze({ id: 'sheet', route: '/dashboard', open: 'sb-phone-tab-bar button.tab.more', animations: Object.freeze(['sb-sheet-in']), minWidth: 0, maxWidth: 639 }),
  Object.freeze({ id: 'popover', route: '/trades', open: 'sb-toolbar sb-select button.select-trigger', animations: Object.freeze(['sb-pop-in']), minWidth: 1024, maxWidth: Infinity }),
  Object.freeze({ id: 'dialog', route: '/ui', open: 'button[data-demo="killswitch"]', animations: Object.freeze(['sb-pop-in']), minWidth: 0, maxWidth: Infinity }),
  Object.freeze({ id: 'toast', route: '/ui', open: 'button[data-demo="toast"]', animations: Object.freeze(['sb-pop-in']), minWidth: 0, maxWidth: Infinity }),
]);

/** The cases that run at `width`: the More sheet exists only on a phone, the listbox popover only from 1024. */
export const motionCasesAt = (width) => MID_MOTION_CASES.filter((kase) => width >= kase.minWidth && width <= kase.maxWidth);

/** A motion case's viewport shot: `<case>@<width>[-navy]-motion.png`. */
export const motionCaseShot = (caseId, width, theme) => `${caseId}@${width}${themeSuffix(theme)}-motion.png`;

/** A motion case's findings: the sideways checks, or `transition` when none of its animations ran. */
export function motionMidFindings(raw, paused, caseId) {
  const found = paused === 0
    ? [{ check: 'transition', selector: 'in-page animation', text: '', detail: 'no in-page animation to pause' }]
    : midTransitionFindings(raw, paused);
  // Cases share routes: the id keeps dedupe and the allow-list from treating several overlays as one.
  return found.map((f) => ({ ...f, selector: `${f.selector} [${caseId}]` }));
}

/** In the page, before an in-app navigation: mark what the router outlet shows. False when it shows nothing.
 *  page.evaluate ships only the source, so the attribute is spelled out here and in routedPageGone. */
export function markRoutedPage(doc = document) {
  const shown = doc.querySelector('router-outlet')?.nextElementSibling;
  if (!shown) return false;
  shown.setAttribute('data-sb-audit-old', '');
  return true;
}

/** In the page: the marked element left the document. */
export function routedPageGone(doc = document) {
  return doc.querySelector('[data-sb-audit-old]') === null;
}

/** The finding of a mid-transition visit whose route never replaced the page it was entered from. */
export const staleRouteFindings = (from) => [{
  check: 'transition', selector: 'router-outlet', text: '', detail: `the page entered from (${from}) was never replaced`,
}];

const STILL_LOCKED = Object.freeze(['EPERM', 'EBUSY', 'ENOTEMPTY']);

/** v275: delete the anonymous run's throwaway profile. `remove` is fs.rmSync.
 *  On Windows Chromium can hold files after close(); a folder still locked
 *  after the retries is reported and left, never allowed to end the run. */
export function removeTempProfile(dir, remove, warn = console.error) {
  try {
    remove(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  } catch (error) {
    if (!STILL_LOCKED.includes(error.code)) throw error;
    warn(`  temp profile left behind (${error.code}): ${dir}`);
  }
}
