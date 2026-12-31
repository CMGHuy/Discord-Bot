#!/usr/bin/env node
/**
 * v249 V249-18: the "as of" mark (updating, cleared, refresh failed) on the Calendar day page
 * v277 V277-58b: the page title moved to the top bar (h1.bar-title); the mark stays in sb-page's heading and is checked there.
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
  BAR_TITLE, HOP, LONGEST_DAY, NO_TRADE_DAY, VIEWPORTS, degradedVerdict, exitCode, formatResult, isHeld,
  markProblems, parseArgs, reflowVerdict, withoutDockChoice,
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

/** Runs in the page: the heading block and mark boxes, the mark's line height and words, the Retry hit area. */
function measureHeading({ heading: selector, barTitle }) {
  const heading = document.querySelector(selector);
  const mark = heading?.querySelector('sb-as-of-mark .as-of');
  if (!heading || !mark) return null;
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { right: r.right, top: r.top, bottom: r.bottom, height: r.height, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth };
  };
  const style = getComputedStyle(mark);
  const lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2;
  const retry = mark.querySelector('button.retry');
  const r = retry?.getBoundingClientRect();
  // .sb-hit's ::after is max(100%, --hit-min) on each side.
  const hitMin = retry ? parseFloat(getComputedStyle(retry).getPropertyValue('--hit-min')) || 0 : 0;
  return {
    viewport: window.innerWidth, heading: box(heading), mark: box(mark), lineHeight,
    title: (document.querySelector(barTitle)?.textContent ?? '').trim(),
    text: (mark.querySelector('.as-of-text')?.textContent ?? '').trim(),
    hit: r ? { w: Math.max(r.width, hitMin), h: Math.max(r.height, hitMin) } : { w: 0, h: 0 },
    failed: { glyph: (mark.querySelector('.glyph')?.textContent ?? '').trim() !== '', retryVisible: Boolean(r && r.width > 0) },
  };
}

async function settled(page, title = null) {
  await page.locator(BAR_TITLE).first().waitFor({ state: 'visible', timeout: 90000 });
  await page.locator(`${HEADING} sb-as-of-mark`).first().waitFor({ state: 'attached', timeout: 90000 });
  if (title) {
    await page.waitForFunction(([sel, t]) => document.querySelector(sel)?.textContent?.trim() === t,
      [BAR_TITLE, title], { timeout: 30000 });
  }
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
  const empty = await page.evaluate(measureHeading, { heading: HEADING, barTitle: BAR_TITLE });
  if (!empty) return check(`heading-${at}`, 'no sb-page heading with an sb-as-of-mark');
  console.log(`${at}: title "${empty.title}" (${empty.title.length} chars), day read ${status}`);
  read.mode = 'hold';
  await revisit(page);
  await markSays(page, '· updating');
  const updating = await page.evaluate(measureHeading, { heading: HEADING, barTitle: BAR_TITLE });
  await shot(page, join(out, `${at}-updating.png`));
  read.mode = 'pass';
  for (const route of read.held.splice(0)) await route.continue();
  const end = await page.waitForFunction(() => {
    const mark = document.querySelector('sb-as-of-mark .as-of');
    if (mark?.classList.contains('as-of--failed')) return 'refresh failed';
    return mark?.querySelector('.as-of-text') ? false : 'cleared';
  }, null, { timeout: 90000 }).then((handle) => handle.jsonValue());
  check(`cleared-${at}`, end === 'cleared' ? null : `background refresh ended "${end}", expected the mark to clear`);
  const cleared = await page.evaluate(measureHeading, { heading: HEADING, barTitle: BAR_TITLE });
  read.mode = 'fail';
  await revisit(page);
  await markSays(page, 'refresh failed');
  const failed = await page.evaluate(measureHeading, { heading: HEADING, barTitle: BAR_TITLE });
  await shot(page, join(out, `${at}-failed.png`));
  check(`updating-${at}`, markProblems(updating, 'updating'));
  check(`failed-${at}`, markProblems(failed, 'failed'));
  const states = { empty, updating, cleared, failed };
  return check(`reflow-${at}`, reflowVerdict(Object.fromEntries(Object.entries(states).map(([s, m]) => [s, m.heading.height]))));
}

async function checkDegraded(page, viewport, base, out) {
  const docked = viewport.width >= 1024;
  const panel = docked ? 'aside.live-column' : 'sb-live-sheet [role=dialog]';
  await page.route((url) => url.pathname === '/api/v1/events', (route) => route.abort());
  await page.route((url) => url.pathname === '/api/v1/system/preferences', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: withoutDockChoice(await response.json()) });
  });
  await page.goto(`${base}/dashboard`, { waitUntil: 'domcontentloaded' });
  await settled(page);
  if (!docked) await page.locator('sb-live-strip').first().click();
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent?.includes('Live updates paused'),
    panel, { timeout: 90000 }).catch(() => undefined);
  check(`degraded@${viewport.width}`, degradedVerdict(await page.locator(panel).first().innerText().catch(() => '')));
  await page.locator(panel).first().screenshot({ path: join(out, `degraded@${viewport.width}.png`) }).catch(() => undefined);
}

/** Evidence only: the verdicts come from measureHeading, so a heading swapped mid-capture is retried once, then skipped. */
async function shot(page, path) {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try { await page.locator(HEADING).screenshot({ path, timeout: 5000 }); return; } catch { /* re-resolve and retry */ }
  }
  console.log(`evidence shot skipped: ${path}`);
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
