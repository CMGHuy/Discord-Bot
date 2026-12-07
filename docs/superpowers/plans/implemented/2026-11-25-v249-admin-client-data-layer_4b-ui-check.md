# v249 — Admin client data layer, part 4b: the three-width UI check (V249-18)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Pull the task with `grep -n "^### Task V249-18" -A 500 <this file>`.

**Spec:** [2026-11-25-v249-admin-client-data-layer-design.md](../specs/2026-11-25-v249-admin-client-data-layer-design.md)
**Index:** [2026-11-25-v249-admin-client-data-layer_0-index.md](2026-11-25-v249-admin-client-data-layer_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation and the task ledger bind this task. Part 4 (`_4-degraded-and-verification.md`) reached 1478 lines after V249-17, so its last task lives here.

## What V249-18 checks

Spec § 7 "Loading and checks": "the mark at 390, 768 and 1440 widths with the longest workspace title, plus `layout-audit.mjs`"; § 7 "The 'as of' mark"; § 7 "Poller state" (the indicator); index Global Constraints "Mark contract", "Copy, exact". At phone 390×844, tablet 768×1024 and desktop 1440×900:

- **Page**: Calendar day. Its heading is the long date (`Wednesday, September 30, 2026`), the longest heading any workspace shows; static titles top out at 13 characters, and Guide/Research revisits need no network (`ensureLoaded`), so their mark clears at once and cannot be held. The script uses a fixed day with the longest possible heading, `2026-09-30` (Wednesday + September + a two-digit day, 29 characters); traded or not does not matter (partner, 2026-11-26: a day without trades answers a 404 that page memory keeps as an answer, so its revisit settles clean).
- **no-trade day**: every state again on a Sunday, `2026-09-27` (no session, so no trades): its day read must answer 404 — the script checks the status and fails `answer-…` otherwise, so the check is never vacuous — and after the held read is released the mark clears, never `refresh failed`: the 404-is-an-answer decision end to end (V249-6).
- **updating**: in-app revisit with the day read (`GET /api/v1/calendar/pnl/day`) held → the mark reads exactly `as of HH:MM · updating`; released → the mark clears (`cleared`; ending on `refresh failed` fails it).
- **refresh failed**: revisit with that read answered 503 → `as of HH:MM · refresh failed`, a non-empty `.glyph` (never colour alone), a visible Retry with a hit area ≥ 44×44 px at 390 and 768.
- **layout**, in both states: the title not truncated and inside the viewport; the mark on its own line under the title, unclipped, inside the viewport; the heading's height equal (±1 px) empty, updating, cleared and failed — the reserved line, no reflow.
- **degraded**: with `/api/v1/events` aborted, the Live panel (column at 1440, sheet at 390/768) says `Live updates paused (polling)`.
- **Layout fixes** (V249-18 Step 7), only in `frontend/src/app/ui/as-of-mark.ts` (`.as-of`, `.retry`) or the `.heading` block of `frontend/src/app/ui/page.ts`, tokens only: `reflow` → the reserved `min-height` must equal the line the words take (`line-height` × `--text-micro`; Retry stays inside that line box); `wrap` → `.heading` stays a column, its children `min-width: 0`. Never allow-list a heading finding; at most four image reads.
- Clipped heading and Live-panel shots go to the out dir (never full pages; `ui-design.md` § UI tasks: at most four image reads, only for a failure). The layout audit then covers every other route with the reserved line in place.

Facts the task relies on (HEAD b94c06f9 plus parts 2–4):

- `AsOfMark` (V249-10): `<p class="as-of" aria-live="polite">` inside `sb-page` → `header.bar .heading`, under the `<h1>`; words in `.as-of-text`; failed state `.as-of--failed` with `.glyph` and `button.retry.sb-hit` (`--hit-min: 44px` on the button).
- A page is served from memory only on an **in-app** revisit inside 60 s (the first in-app navigation ends the fresh boot phase). The router follows `popstate`: `history.pushState` + a `popstate` event hops in-app, `page.goBack()` returns in-app. Calendar day loads `/api/v1/calendar/pnl/day` and `/api/v1/calendar/pnl` (`calendar-day.store.ts:161-175`).
- `sb-async` sets `aria-busy="true"` while loading (`F/ui/async.ts:76`). The stream is `GET /api/v1/events`. The Live column is `aside.live-column` from 1024 px; below, a tap on `sb-live-strip` opens `sb-live-sheet [role=dialog]` (`layout-audit-lib.mjs` `DOCK_SELECTORS`).
- `shell-nav-check-lib.mjs` exports `exitCode`, `formatResult`; `v248-price-rows-check.mjs` is the sign-in model (`.env` loaded in-process, `POST /api/v1/session`, storage state reused, never printed).
- Local instance (`ui-design.md` § Checklist): `python admin_ui.py` serves the SPA on `http://localhost:1234` from `swingbot/admin/static/app/` (gitignored), which the Dockerfile fills from `frontend/dist/frontend/browser`.

# Phase 4 (continued) — The three-width UI check

### Task V249-18: UI check: the mark at 390/768/1440 with the longest workspace title, the degraded indicator, `layout-audit.mjs`

**Model:** sonnet — a Playwright check on the v248 pattern plus its pure lib.

**Files:**
- Create: `frontend/scripts/v249-as-of-mark-check-lib.mjs`, `frontend/scripts/v249-as-of-mark-check-lib.test.mjs`, `frontend/scripts/v249-as-of-mark-check.mjs`
- Modify (Step 7 fixes only): `frontend/src/app/ui/as-of-mark.ts`, `frontend/src/app/ui/page.ts`

**Interfaces:**
- Consumes: V249-10's markup, V249-14's words, V249-7's replay; `DEFAULT_BASE`/`parseArgs`/`exitCode`/`formatResult` (`shell-nav-check-lib.mjs`), `MIN_TAP_PX`/`TOUCH_MAX_WIDTH` (`layout-audit-lib.mjs`).
- Produces: the check script (exit 0 pass / 1 failed / 2 cannot run).

- [ ] **Step 1: Write the failing lib tests**

Create `frontend/scripts/v249-as-of-mark-check-lib.test.mjs`:

```js
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  DEGRADED_WORDS, HOP, LONGEST_DAY, NO_TRADE_DAY, VIEWPORTS, degradedVerdict, isHeld, longDateText,
  markProblems, reflowVerdict,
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
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test frontend/scripts/v249-as-of-mark-check-lib.test.mjs`
Expected: FAIL — `Cannot find module './v249-as-of-mark-check-lib.mjs'`.

- [ ] **Step 3: Write the lib**

Create `frontend/scripts/v249-as-of-mark-check-lib.mjs`:

```js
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

/** Calendar day: its heading (the long date) is the longest a workspace shows. */
export const DAY_API = '/api/v1/calendar/pnl/day';
/** Wednesday + September + two digits: the longest heading (traded or not). */
export const LONGEST_DAY = '2026-09-30';
/** A Sunday, so no trades: its day read answers 404 (checked). */
export const NO_TRADE_DAY = '2026-09-27';
/** The in-app hop between visits: a cheap page with a fixed title. */
export const HOP = '/versions';
export const DEGRADED_WORDS = 'Live updates paused (polling)';

/** The background read held or failed: exactly this path, never a sibling. */
export const isHeld = (url) => url.pathname === DAY_API;

/** The day page's heading, as calendar-day.ts `longDate` writes it. */
export function longDateText(date) {
  return new Date(`${date}T00:00:00Z`).toLocaleDateString('en-US', {
    weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC',
  });
}

const MARK = /^as of \d{2}:\d{2} · (updating|refresh failed)$/;

/** `m` from measureHeading: { viewport, h1, mark (boxes), text, hit, failed }. Empty = pass. */
export function markProblems(m, state) {
  const problems = [];
  const words = state === 'failed' ? 'refresh failed' : 'updating';
  const shown = (m.text ?? '').trim();
  if (MARK.exec(shown)?.[1] !== words) problems.push(`mark reads "${shown}", expected "as of HH:MM · ${words}"`);
  if (m.h1.scrollWidth > m.h1.clientWidth + 1) problems.push(`title truncated (${m.h1.scrollWidth} > ${m.h1.clientWidth})`);
  if (m.h1.right > m.viewport + 0.5) problems.push(`title runs past the viewport (${Math.round(m.h1.right)} > ${m.viewport})`);
  if (m.mark.top < m.h1.bottom - 1) problems.push('mark is not on its own line under the title');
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

export function degradedVerdict(text) {
  return (text ?? '').includes(DEGRADED_WORDS) ? null : `the Live panel does not say "${DEGRADED_WORDS}"`;
}
```

- [ ] **Step 4: Run the lib tests**

Run: `node --test frontend/scripts/v249-as-of-mark-check-lib.test.mjs`
Expected: PASS.

- [ ] **Step 5: Write the browser script**

Create `frontend/scripts/v249-as-of-mark-check.mjs`:

```js
#!/usr/bin/env node
/**
 * v249 V249-18: the "as of" mark (updating, cleared, refresh failed) on the Calendar day page
 * revisited in-app from page memory (also a day without trades), and the degraded indicator,
 * at 390, 768 and 1440. Reads only.
 *   node frontend/scripts/v249-as-of-mark-check.mjs [--base http://localhost:1234] [--out DIR]
 * .env ADMIN_USERNAME/ADMIN_PASSWORD stay in this process, never printed. Exit 0 / 1 failed / 2 cannot run.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import {
  HOP, LONGEST_DAY, NO_TRADE_DAY, VIEWPORTS, degradedVerdict, exitCode, formatResult, isHeld,
  markProblems, parseArgs, reflowVerdict,
} from './v249-as-of-mark-check-lib.mjs';

const ENV_FILE = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '.env');
const HEADING = 'sb-page header.bar .heading';
const results = [];

/** `problems`: null / '' / [] passes; a string or a list fails with it as the detail. */
function check(name, problems) {
  const detail = Array.isArray(problems) ? problems.join('; ') : (problems ?? '');
  const result = { name, ok: detail === '', detail };
  results.push(result);
  console.log(formatResult(result));
}

/** Signs in with .env (in-process); returns the storage state the viewports reuse. */
async function signIn(browser, base) {
  const context = await browser.newContext({ serviceWorkers: 'block' });
  const page = await context.newPage();
  await page.goto(base, { waitUntil: 'domcontentloaded' });
  try { process.loadEnvFile(ENV_FILE); } catch { /* no .env: the check below says so */ }
  const { ADMIN_USERNAME: username, ADMIN_PASSWORD: password } = process.env;
  const ok = Boolean(username && password) && await page.evaluate(async ({ url, body }) => (await fetch(url, {
    method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })).ok, { url: `${base}/api/v1/session`, body: { username, password } }).catch(() => false);
  if (!ok) throw new Error(`cannot sign in at ${base}: is the local admin up, and does .env set ADMIN_USERNAME/ADMIN_PASSWORD?`);
  const state = await context.storageState();
  await context.close();
  return state;
}

/** Runs in the page: heading, title and mark boxes, the mark's words, the Retry hit area. */
function measureHeading(selector) {
  const heading = document.querySelector(selector);
  const h1 = heading?.querySelector('h1');
  const mark = heading?.querySelector('sb-as-of-mark .as-of');
  if (!heading || !h1 || !mark) return null;
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { right: r.right, top: r.top, bottom: r.bottom, height: r.height, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth };
  };
  const retry = mark.querySelector('button.retry');
  const r = retry?.getBoundingClientRect();
  // .sb-hit's ::after is max(100%, --hit-min) on each side.
  const hitMin = retry ? parseFloat(getComputedStyle(retry).getPropertyValue('--hit-min')) || 0 : 0;
  return {
    viewport: window.innerWidth, heading: box(heading), h1: box(h1), mark: box(mark), title: h1.textContent.trim(),
    text: (mark.querySelector('.as-of-text')?.textContent ?? '').trim(),
    hit: r ? { w: Math.max(r.width, hitMin), h: Math.max(r.height, hitMin) } : { w: 0, h: 0 },
    failed: { glyph: (mark.querySelector('.glyph')?.textContent ?? '').trim() !== '', retryVisible: Boolean(r && r.width > 0) },
  };
}

async function settled(page, title = null) {
  await page.locator(`${HEADING} h1`).first().waitFor({ state: 'visible', timeout: 90000 });
  if (title) await page.waitForFunction((t) => document.querySelector('sb-page h1')?.textContent?.trim() === t, title, { timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('main [aria-busy="true"]'), null, { timeout: 90000 });
}

/** Out to /versions in-app, then back in-app: the revisit page memory answers. */
async function revisit(page) {
  await page.evaluate((to) => {
    history.pushState(null, '', to);
    dispatchEvent(new PopStateEvent('popstate', { state: null }));
  }, HOP);
  await settled(page, 'Versions');
  await page.goBack();
}

const markSays = (page, words) => page.waitForFunction(
  (w) => document.querySelector('sb-as-of-mark .as-of-text')?.textContent?.includes(w), words, { timeout: 30000 });

/** 'no-trade-day': the day read must answer 404. */
async function checkMark(page, day, viewport, base, out, label = 'calendar-day') {
  const at = `${label}@${viewport.width}`;
  const read = { mode: 'pass', held: [] };
  await page.route(isHeld, (route) => {
    if (read.mode === 'pass') return route.continue();
    if (read.mode === 'fail') return route.fulfill({ status: 503, json: { error: { code: 'unavailable', message: 'v249 check' } } });
    read.held.push(route);
    return undefined;
  });
  const answered = page.waitForResponse((response) => isHeld(new URL(response.url())));
  await page.goto(`${base}/calendar/${day}`, { waitUntil: 'domcontentloaded' });
  const status = (await answered).status();
  if (label === 'no-trade-day' && status !== 404) return check(`answer-${at}`, `${day} answered ${status}, expected 404`);
  await settled(page);
  const empty = await page.evaluate(measureHeading, HEADING);
  if (!empty) return check(`heading-${at}`, 'no sb-page heading with an sb-as-of-mark');
  console.log(`${at}: title "${empty.title}" (${empty.title.length} chars), day read ${status}`);
  read.mode = 'hold';
  await revisit(page);
  await markSays(page, '· updating');
  const updating = await page.evaluate(measureHeading, HEADING);
  await page.locator(HEADING).screenshot({ path: join(out, `${at}-updating.png`) });
  read.mode = 'pass';
  for (const route of read.held.splice(0)) await route.continue();
  const end = await page.waitForFunction(() => {
    const mark = document.querySelector('sb-as-of-mark .as-of');
    if (mark?.classList.contains('as-of--failed')) return 'refresh failed';
    return mark?.querySelector('.as-of-text') ? false : 'cleared';
  }, null, { timeout: 90000 }).then((handle) => handle.jsonValue());
  check(`cleared-${at}`, end === 'cleared' ? null : `background refresh ended "${end}", expected the mark to clear`);
  const cleared = await page.evaluate(measureHeading, HEADING);
  read.mode = 'fail';
  await revisit(page);
  await markSays(page, 'refresh failed');
  const failed = await page.evaluate(measureHeading, HEADING);
  await page.locator(HEADING).screenshot({ path: join(out, `${at}-failed.png`) });
  check(`updating-${at}`, markProblems(updating, 'updating'));
  check(`failed-${at}`, markProblems(failed, 'failed'));
  const states = { empty, updating, cleared, failed };
  return check(`reflow-${at}`, reflowVerdict(Object.fromEntries(Object.entries(states).map(([s, m]) => [s, m.heading.height]))));
}

async function checkDegraded(page, viewport, base, out) {
  const docked = viewport.width >= 1024;
  const panel = docked ? 'aside.live-column' : 'sb-live-sheet [role=dialog]';
  await page.route((url) => url.pathname === '/api/v1/events', (route) => route.abort());
  await page.goto(`${base}/dashboard`, { waitUntil: 'domcontentloaded' });
  await settled(page);
  if (!docked) await page.locator('sb-live-strip').first().click();
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent?.includes('Live updates paused'),
    panel, { timeout: 90000 }).catch(() => undefined);
  check(`degraded@${viewport.width}`, degradedVerdict(await page.locator(panel).first().innerText().catch(() => '')));
  await page.locator(panel).first().screenshot({ path: join(out, `degraded@${viewport.width}.png`) }).catch(() => undefined);
}

async function runViewport(browser, state, viewport, base, out) {
  const options = { storageState: state, viewport: { width: viewport.width, height: viewport.height },
    serviceWorkers: 'block', hasTouch: viewport.width < 1024, isMobile: viewport.width < 640 };
  const runs = [
    (page) => checkMark(page, LONGEST_DAY, viewport, base, out),
    (page) => checkMark(page, NO_TRADE_DAY, viewport, base, out, 'no-trade-day'),
    (page) => checkDegraded(page, viewport, base, out),
  ];
  for (const run of runs) {
    const context = await browser.newContext(options);
    try {
      await run(await context.newPage());
    } catch (error) {
      check(`run@${viewport.width}`, String(error).split(/\r?\n/, 1)[0]);
    } finally {
      await context.close();
    }
  }
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const out = opts.out ?? join(tmpdir(), 'swingbot-v249-as-of-mark');
  mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  try {
    const state = await signIn(browser, opts.base);
    for (const viewport of VIEWPORTS) await runViewport(browser, state, viewport, opts.base, out);
  } finally {
    await browser.close();
  }
  writeFileSync(join(out, 'results.json'), JSON.stringify(results, null, 2));
  console.log(`${results.filter((r) => r.ok).length}/${results.length} passed; shots and results.json in ${out}`);
  return exitCode(results);
}

main().then((code) => process.exit(code), (error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(2);
});
```

- [ ] **Step 6: Stand up the local instance; run the check and the audit**

Run `/replicate-prod-db` if this session has not, then:

```bash
npm --prefix frontend run build
rm -rf swingbot/admin/static/app && cp -r frontend/dist/frontend/browser swingbot/admin/static/app
```

Start `python admin_ui.py` with Bash `run_in_background: true`; once `http://localhost:1234` answers:

Run: `node frontend/scripts/v249-as-of-mark-check.mjs --base http://localhost:1234`
Expected: exit 0 — every check passes at 390, 768 and 1440, `no-trade-day` included (day read 404, revisit cleared); the log names each day's title, length and day-read status.

Run: `node frontend/scripts/layout-audit.mjs --base http://localhost:1234`
Expected: exit 0 at 390, 768 and 1440 (the reserved mark line adds no overflow, clipped, sub-11px or baseline finding on any route).

Exit 2: it could not run (no admin or credentials) — fix the setup, never a verdict. `answer-no-trade-day@…` failing: that Sunday has trades here; pick another, never drop the check.

- [ ] **Step 7: Only if the check or the audit fails — fix the layout**

Read at most the failing shot (`<out>/calendar-day@<width>-<state>.png`), fix per "Layout fixes" above, re-run the lib tests, `src/app/ui/as-of-mark.spec.ts` and `src/app/ui/page.spec.ts`, rebuild and copy (Step 6), and both commands until both exit 0. Stop the background admin when done.

- [ ] **Step 8: Commit**

```bash
git add frontend/scripts/v249-as-of-mark-check-lib.mjs frontend/scripts/v249-as-of-mark-check-lib.test.mjs frontend/scripts/v249-as-of-mark-check.mjs
git commit -m "test(ui): v249 as-of mark (with a day without trades) and degraded indicator check at 390/768/1440"
```

A Step 7 fix is its own earlier `fix(ui): v249 …` commit. Never stage `swingbot/admin/static/app/`.
