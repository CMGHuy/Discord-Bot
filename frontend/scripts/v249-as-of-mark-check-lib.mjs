/**
 * Pure helpers for v249-as-of-mark-check.mjs (v249 V249-18): widths, the page, the verdicts on
 * what the browser measured. No browser here, so `node --test` covers all of it.
 */
import { MIN_TAP_PX, TOUCH_MAX_WIDTH } from './layout-audit-lib.mjs';

export { DEFAULT_BASE, exitCode, formatResult, parseArgs } from './shell-nav-check-lib.mjs';

export const VIEWPORTS = Object.freeze([
  Object.freeze({ name: 'phone', width: 390, height: 844 }),
  Object.freeze({ name: 'tablet', width: 768, height: 1024 }),
  Object.freeze({ name: 'desktop', width: 1440, height: 900 }),
]);

/** Calendar day: its heading (the long date, in the bar since v277) is the longest one; the mark sits in the page under it. */
export const DAY_API = '/api/v1/calendar/pnl/day';
/** Wednesday + September + two digits: the longest heading (traded or not). */
export const LONGEST_DAY = '2026-09-30';
/** A Sunday, so no trades: its day read answers 404 (checked). */
export const NO_TRADE_DAY = '2026-09-27';
/** The in-app hop between visits: a cheap page with a fixed title. */
export const HOP = '/versions';
export const DEGRADED_WORDS = 'Live updates paused (polling)';

/** v277 §3.1: the page's one h1 is the top bar's; sb-page keeps only the as-of line. */
export const BAR_TITLE = 'header.topbar h1.bar-title';

/** The background read held or failed: exactly this path, never a sibling. */
export const isHeld = (url) => url.pathname === DAY_API;

/** The day page's heading, as calendar-day.ts `longDate` writes it. */
export function longDateText(date) {
  return new Date(`${date}T00:00:00Z`).toLocaleDateString('en-US', {
    weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC',
  });
}

const MARK = /^as of \d{2}:\d{2} · (updating|refresh failed)$/;

/**
 * `m` from measureHeading: { viewport, heading, mark (boxes), lineHeight, text, hit, failed }. Empty = pass.
 * v277: the h1 moved to the bar, so the mark is judged against the heading block it is the only
 * child of -- inside it, on one line, inside the viewport, unclipped -- never against a title.
 */
export function markProblems(m, state) {
  const problems = [];
  const words = state === 'failed' ? 'refresh failed' : 'updating';
  const shown = (m.text ?? '').trim();
  if (MARK.exec(shown)?.[1] !== words) problems.push(`mark reads "${shown}", expected "as of HH:MM · ${words}"`);
  if (m.mark.top < m.heading.top - 1 || m.mark.bottom > m.heading.bottom + 1) problems.push('mark is not inside the page heading');
  if (m.mark.height >= 2 * m.lineHeight) problems.push('mark wraps onto a second line');
  if (m.mark.right > m.viewport + 0.5) problems.push(`mark runs past the viewport (${Math.round(m.mark.right)} > ${m.viewport})`);
  if (m.mark.scrollWidth > m.mark.clientWidth + 1) problems.push('mark text is clipped');
  return state === 'failed' ? [...problems, ...retryProblems(m)] : problems;
}

function retryProblems(m) {
  const problems = [];
  if (!m.failed.glyph) problems.push('failed state has no glyph');
  if (!m.failed.retryVisible) problems.push('no visible Retry button');
  const small = m.hit.w < MIN_TAP_PX - 0.5 || m.hit.h < MIN_TAP_PX - 0.5;
  if (m.viewport <= TOUCH_MAX_WIDTH && small) problems.push(`Retry hit area ${Math.round(m.hit.w)}x${Math.round(m.hit.h)}px < 44px`);
  return problems;
}

/** Heading heights per state: the mark's line is reserved, so they agree within 1 px. */
export function reflowVerdict(heights) {
  const values = Object.values(heights);
  const spread = Math.max(...values) - Math.min(...values);
  if (spread <= 1) return null;
  return `heading height moves by ${spread.toFixed(1)}px (${Object.entries(heights).map(([s, h]) => `${s}=${h}`).join(', ')})`;
}

/**
 * The preferences read minus the stored Live dock choice: /dashboard then docks open (its
 * default) whatever this database holds, so the panel can be read without writing a preference.
 */
export function withoutDockChoice(body) {
  const { 'shell.dock': _stored, ...preferences } = body.preferences ?? {};
  return { ...body, preferences };
}

export function degradedVerdict(text) {
  return (text ?? '').includes(DEGRADED_WORDS) ? null : `the Live panel does not say "${DEGRADED_WORDS}"`;
}
