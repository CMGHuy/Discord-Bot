#!/usr/bin/env node
/**
 * v277 V277-66c: the top bar with everything it can hold at once (the longest heading on a detail
 * page, a viewer, voice waiting for its tap, two raised states, three wide index figures) at 390,
 * 640, 768, 1023, 1024 and 1440: nothing outside the bar, overlapping, or truncated but the title,
 * the title never under 96px, and every control 44px on touch. Reads only; the states are raised by editing GET answers in the browser.
 *   node frontend/scripts/v277-bar-check.mjs [--base http://localhost:1234] [--out DIR] [--session viewer|admin]
 * The viewer is the layout audit's (AUDIT_VIEWER_USERNAME / AUDIT_VIEWER_PASSWORD); `--session admin`
 * uses ADMIN_USERNAME / ADMIN_PASSWORD. Both from the environment or .env, never printed.
 * Exit 0 / 1 failed / 2 cannot run.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { TOUCH_MAX_WIDTH, isVisuallyHidden, viewerCredentials } from './layout-audit-lib.mjs';
import { LONGEST_DAY, longDateText } from './v249-as-of-mark-check-lib.mjs';
import {
  BAR_ITEMS, BAR_WIDTHS, CASES, INTERCEPTS, barVerdict, exitCode, formatResult, missingItems, parseBarArgs, stagedProblem, stagedSelector,
  tapeFixture, twoStateProblem,
} from './v277-bar-check-lib.mjs';

const ENV_FILE = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '.env');
const results = [];

function check(name, problems) {
  const result = { name, ok: problems.length === 0, detail: problems.join('; ') };
  results.push(result);
  console.log(formatResult(result));
}

function credentialsFor(session) {
  try { process.loadEnvFile(ENV_FILE); } catch { /* no .env: the process environment is all there is */ }
  if (session === 'viewer') return viewerCredentials(process.env);
  const { ADMIN_USERNAME: username, ADMIN_PASSWORD: password } = process.env;
  return username && password ? { username, password } : null;
}

/** Signs in (in-process); returns the storage state every width reuses. */
async function signIn(browser, { base, session }) {
  const credentials = credentialsFor(session);
  if (!credentials) throw new Error(`no credentials for --session ${session} (${session === 'viewer' ? 'AUDIT_VIEWER_*' : 'ADMIN_*'} in the environment or .env)`);
  const context = await browser.newContext({ serviceWorkers: 'block' });
  const page = await context.newPage();
  await page.goto(base, { waitUntil: 'domcontentloaded' });
  const role = await page.evaluate(async ({ url, body }) => {
    const res = await fetch(url, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (!res.ok) return null;
    return (await (await fetch(url, { credentials: 'include' })).json()).role ?? 'admin';
  }, { url: `${base}/api/v1/session`, body: credentials }).catch(() => null);
  if (role !== session) throw new Error(`cannot sign in as ${session} at ${base}`);
  const state = await context.storageState();
  await context.close();
  return state;
}

/** Edits the case's GET answers and serves the index fixture; every other request passes. */
async function stage(page, kase) {
  for (const { path, change } of kase.map((name) => INTERCEPTS[name])) {
    await page.route((url) => url.pathname.endsWith(path), async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const response = await route.fetch();
      return route.fulfill({ response, json: change(await response.json()) });
    });
  }
  await page.route((url) => url.pathname.endsWith('/api/v1/market/tape'), (route) => {
    const asked = new URL(route.request().url()).searchParams.get('symbols') ?? '';
    return route.fulfill({ json: tapeFixture(asked.split(',').filter(Boolean), Date.now()) });
  });
}

/** Runs in the page: each visible bar item's box, a truncated text inside it, and its hit box. Self-contained. */
function measureBar({ items, hiddenSrc }) {
  const hidden = new Function(`return ${hiddenSrc}`)();
  const box = (el) => { const { left, right, top, bottom } = el.getBoundingClientRect(); return { left, right, top, bottom }; };
  const shown = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; };
  const cutText = (root) => {
    for (const el of [root, ...root.querySelectorAll('*')]) {
      const cs = getComputedStyle(el);
      if (el instanceof SVGElement || hidden(cs, el.getBoundingClientRect())) continue;
      const clips = /hidden|clip/.test(cs.overflowX) || cs.textOverflow === 'ellipsis';
      if (clips && el.scrollWidth > el.clientWidth + 1) return el.textContent.trim();
    }
    return null;
  };
  const hit = (el) => {
    const r = el.getBoundingClientRect();
    const min = el.classList.contains('sb-hit') ? parseFloat(getComputedStyle(el).getPropertyValue('--hit-min')) || 0 : 0;
    return { w: Math.max(r.width, min), h: Math.max(r.height, min) };
  };
  return {
    bar: box(document.querySelector('header.topbar')),
    label: document.querySelector('header.topbar button.status-trigger')?.innerText.trim().replace(/\s+/g, ' ') ?? null,
    spoken: document.querySelector('header.topbar button.status-trigger')?.getAttribute('aria-label') ?? null,
    items: items.flatMap(({ name, selector, tap }) => [...document.querySelectorAll(selector)].filter(shown)
      .map((el) => ({ name, ...box(el), cut: cutText(el), tap: tap ? hit(el) : null }))),
  };
}

async function runCase(browser, state, width, name, opts) {
  const context = await browser.newContext({
    storageState: state, viewport: { width, height: 900 }, serviceWorkers: 'block', hasTouch: width <= TOUCH_MAX_WIDTH, isMobile: width < 640,
  });
  // Voice on, and no tap yet: browsers ask for one on every load (v227).
  await context.addInitScript(() => localStorage.setItem('swingbot.voice.v1', JSON.stringify({ enabled: true })));
  const at = `${name}@${width}`;
  let page = null;
  try {
    page = await context.newPage();
    await stage(page, CASES[name]);
    await page.goto(`${opts.base}/calendar/${LONGEST_DAY}`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction((title) => document.querySelector('header.topbar h1')?.textContent.trim() === title, longDateText(LONGEST_DAY), { timeout: 60_000 });
    await page.locator(stagedSelector(name)).waitFor({ timeout: 30_000 }).catch(() => null); // a timeout is stagedProblem's to report
    await page.evaluate(() => document.fonts.ready.then(() => undefined));
    await page.waitForTimeout(1000);
    const facts = { ...(await page.evaluate(measureBar, { items: BAR_ITEMS.map(({ name: n, selector, tap }) => ({ name: n, selector, tap })), hiddenSrc: isVisuallyHidden.toString() })), width };
    await page.locator('header.topbar').screenshot({ path: join(opts.out, `bar-${at}.png`) });
    const title = facts.items.find((i) => i.name === 'title');
    console.log(`${at}: "${facts.label}", title ${title ? Math.round(title.right - title.left) : 0}px`);
    check(`bar-${at}`, [stagedProblem(facts.spoken, name), twoStateProblem(facts.label), ...missingItems(facts, opts.session), ...barVerdict(facts)].filter(Boolean));
  } catch (error) {
    check(`bar-${at}`, [String(error).split(/\r?\n/, 1)[0]]);
  } finally {
    // A staged handler may still be inside route.fetch(); closing under it throws and kills the run.
    await page?.unrouteAll({ behavior: 'ignoreErrors' });
    await context.close();
  }
}

async function main() {
  const parsed = parseBarArgs(process.argv.slice(2));
  const opts = { ...parsed, out: parsed.out ?? join(tmpdir(), 'swingbot-v277-bar') };
  mkdirSync(opts.out, { recursive: true });
  const browser = await chromium.launch();
  try {
    const state = await signIn(browser, opts);
    for (const width of BAR_WIDTHS) for (const name of Object.keys(CASES)) await runCase(browser, state, width, name, opts);
  } finally {
    await browser.close();
  }
  writeFileSync(join(opts.out, 'results.json'), JSON.stringify(results, null, 2));
  console.log(`${results.filter((r) => r.ok).length}/${results.length} passed; shots and results.json in ${opts.out}`);
  return exitCode(results);
}

main().then((code) => process.exit(code), (error) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(2);
});
