# v277 — Trading desk, release 3, part 8: the audit's status and title checks, the stressed bar, phase words, chart palette

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.1, §3.2, §3.3, "Testing and acceptance", and "Brief-time corrections, release 3", items 6, 10, 12, 13 and 17)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-66, V277-66b, V277-66c, V277-67, V277-68. They do not run back to back: the index's waves put V277-68 in wave 1, V277-67 in wave 11 (after V277-65b) and V277-66 then V277-66b and V277-66c in wave 12. The layout audit cannot run green between V277-63 and V277-66, because its `dock` check looks for a column that no longer exists. V277-66 replaces that check with `status` (the status menu and "Open activity" open cleanly) and adds `title` (the bar's title keeps 96px). V277-66b and V277-66c add a probe that fills the bar with everything it can hold at once. V277-67 gives the market chip, the live pill and the fill markers the sentence-case words release 2 left for release 3. V277-68 takes MACD and RSI off amber, so an amber line on a price chart is always an entry.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed); a script library's tests run with `node --test`. Never `cd frontend`; never the full suite. Releases 1 and 2 and earlier parts edited several of the files below: find code by selector or symbol, never by a line number, and keep every edit those tasks made that this task does not name.

# Phase 38: the layout audit judges the new bar

### Task V277-66: Layout audit: `dock` becomes `status`; the title floor

**Model:** sonnet — two audit checks rebuilt across a pure library and its Playwright half, with a deliberate exemption in the shared page measure.

Spec corrections 10 and 17. `status`: once per width (on the session's first route, as the `profile-menu` check already does, since the shell is the same on every page) the audit opens the status menu, then "Open activity", and fails on overflow, clipping or, on touch, a target under 44px. Inside each open panel it reuses `auditPage`, limited to that panel, so the text and hit-area rules stay in one place. `title`: on every route at 390, 640 and 1024 the bar's `<h1>` box must be at least 96px wide. The title is also the one element allowed to ellipsise (§3.1), so the `clipped` check skips it and the floor judges it instead.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs`
- Modify: `frontend/scripts/layout-audit.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs`

**Interfaces:**
- Consumes: `button.status-trigger` in `header.topbar`, `.status-popover` from 1024, `sb-drawer.status-drawer dialog` below (V277-60b/60d); `button.status-activity` (V277-60c); `sb-drawer.activity-drawer dialog` (V277-63); `header.topbar h1.bar-title` (V277-58, sized by V277-64). In the audit: `auditPage`, `clickFirst`, `SHEET_SETTLE_MS`, `TOASTS_OFF_CSS`, `outsideViewport`, `profileMenuRoute`.
- Produces: `CHECKS` = `['overflow', 'offscreen', 'clipped', 'tap', 'text', 'baseline', 'vcenter', 'hint', 'rail-label', 'status', 'title', 'profile-menu', 'transition', 'open']`; `STATUS_SELECTORS` (below); `STATUS_POPOVER_MIN_WIDTH = 1024`; `statusPanelSelector(panel: 'menu' | 'activity', width: number): string`; `statusVerdict(facts): string | null`, facts `{ width, box, viewport, overflowPx, clipped, small }`, answers `not-opened`, `overflow`, `clipped`, `tap-under-44`; `BAR_TITLE_SELECTOR = 'header.topbar h1.bar-title'`; `TITLE_MIN_PX = 96`; `TITLE_CHECK_WIDTHS = [390, 640, 1024]`; `titleVerdict({ width, title }): string | null` (`title-missing`, `title-under-96`). Deleted: `DOCK_MIN_WIDTH`, `DOCK_RULES`, `DOCK_SELECTORS`, `dockVerdict`, `WIDE_MIN_WIDTH`, `XL_MIN_WIDTH`, `FOLDED_LIVE_PX` and the dock probe.

`not-opened` is added to the ledger's three reasons: a menu that never opens must fail, not pass for lack of facts.

- [ ] **Step 1: Write the failing tests** in `frontend/scripts/layout-audit-lib.test.mjs`

In the import from `./layout-audit-lib.mjs` remove `DOCK_MIN_WIDTH`, `DOCK_SELECTORS`, `dockVerdict`, `WIDE_MIN_WIDTH`, `XL_MIN_WIDTH`, `FOLDED_LIVE_PX`; add `BAR_TITLE_SELECTOR`, `STATUS_POPOVER_MIN_WIDTH`, `STATUS_SELECTORS`, `TITLE_CHECK_WIDTHS`, `TITLE_MIN_PX`, `statusPanelSelector`, `statusVerdict`, `titleVerdict`.

Replace the test starting `'CHECKS are the spec six plus …'` with:

```js
test('CHECKS name every finding a run can report, in order; status and title (v277) replace dock', () => {
  assert.deepEqual([...CHECKS], ['overflow', 'offscreen', 'clipped', 'tap', 'text', 'baseline', 'vcenter', 'hint', 'rail-label', 'status', 'title', 'profile-menu', 'transition', 'open']);
});
```

In `'countByCheck counts every check, zero included'` replace `dock: 0` with `status: 0, title: 0`. In `'hasShell: …'` the name's "no rail, dock or profile menu" becomes "no rail, status button or profile menu".

Delete the `// dockVerdict (v203 …` comment, `dockBox`, `docked`, `narrow`, the four `dockVerdict: …` tests, `'DOCK_MIN_WIDTH docks at 1440 only …'` and, further down, `'dockVerdict: a split detail folds the column …'`. Where the first block stood add:

```js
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
```

Replace `'the audit page code probes open states and measures the fold'` and `'only the dock check runs with the transient toasts hidden, …'` with:

```js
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
```

- [ ] **Step 2: Run them to see them fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — the module does not export `BAR_TITLE_SELECTOR`.

- [ ] **Step 3: Implement the library half** in `frontend/scripts/layout-audit-lib.mjs`

1. `CHECKS` as in Interfaces. The `hasShell` comment reads "The rail, status button and profile menu are the shell's; …". The `TOASTS_OFF_CSS` comment becomes: "Injected around the status check only: v254 phone toasts start just below the top bar, over the panels that check opens, and which ones show depends on what the instance just announced."
2. Rename `DOCK_EDGE_SLACK_PX` to `EDGE_SLACK_PX` (value and comment kept, "a sheet at -0.4px" included) and update its readers: `outsideViewport`, `PROFILE_MENU_RULES`, `EDGE`.
3. Delete everything from the `DOCK_MIN_WIDTH` comment to the end of `dockVerdict`, except `EDGE_SLACK_PX` and `outsideViewport`; `overlapPx` has no other reader and goes too. In its place:

```js
/** v277 §3.2: the status button and what it opens. From 1024px the menu is a popover, below it a drawer. */
export const STATUS_SELECTORS = Object.freeze({
  trigger: 'header.topbar button.status-trigger',
  popover: '.status-popover',
  drawer: 'sb-drawer.status-drawer dialog',
  activity: 'button.status-activity',
  activityDrawer: 'sb-drawer.activity-drawer dialog',
});
export const STATUS_POPOVER_MIN_WIDTH = 1024;

/** The panel the audit opens: the status `menu`, or `activity` (the Live panel, a drawer at every width). */
export function statusPanelSelector(panel, width) {
  if (panel === 'activity') return STATUS_SELECTORS.activityDrawer;
  return width >= STATUS_POPOVER_MIN_WIDTH ? STATUS_SELECTORS.popover : STATUS_SELECTORS.drawer;
}

const STATUS_RULES = Object.freeze([
  ['not-opened', (f) => !f.box],
  ['overflow', (f) => f.overflowPx > 0 || outsideViewport(f.box, f.viewport)],
  ['clipped', (f) => f.clipped.length > 0],
  ['tap-under-44', (f) => f.width <= TOUCH_MAX_WIDTH && f.small.length > 0],
]);

/** Verdict on one opened panel: `{ width, box, viewport, overflowPx, clipped, small }`. `box` is its rect (null: it
 *  did not open), `clipped` and `small` auditPage's findings inside it. The first broken rule, or null. */
export function statusVerdict(facts) {
  return STATUS_RULES.find(([, fails]) => fails(facts))?.[0] ?? null;
}

/** v277 §3.1: only the bar's title may ellipsise, and never below 96px (correction 17: checked here, not at runtime). */
export const BAR_TITLE_SELECTOR = 'header.topbar h1.bar-title';
export const TITLE_MIN_PX = 96;
/** The narrow end of each bar band. */
export const TITLE_CHECK_WIDTHS = Object.freeze([390, 640, 1024]);

/** Verdict on `{ width, title }`: the title box's rect, or null when the page draws none. */
export function titleVerdict({ width, title }) {
  if (!TITLE_CHECK_WIDTHS.includes(width)) return null;
  if (!title) return 'title-missing';
  return title.right - title.left < TITLE_MIN_PX - EDGE_SLACK_PX ? 'title-under-96' : null;
}
```

`TOUCH_MAX_WIDTH` is already declared in this file; if it stands below the new block, that is fine (it is read when the verdict runs).

- [ ] **Step 4: Implement the browser half** in `frontend/scripts/layout-audit.mjs`

1. Import: remove `DOCK_MIN_WIDTH`, `DOCK_SELECTORS`, `dockVerdict`; add `BAR_TITLE_SELECTOR`, `STATUS_SELECTORS`, `statusPanelSelector`, `statusVerdict`, `titleVerdict`.
2. `auditPage`: the parameter object gains `mayClip, scope = null`. In `checkText`, `const clipped = clipDetail(el, r, box);` becomes `const clipped = el.matches(mayClip) ? null : clipDetail(el, r, box);`. The final loop reads `for (const el of scope ? document.querySelectorAll(`${scope} *`) : document.querySelectorAll('body *')) {`. In `checkBaselines`' comment drop "(v203's dock)".
3. `auditWidth`'s `limits` gains `mayClip: BAR_TITLE_SELECTOR` (every `auditPage` call already spreads `limits`).
4. Delete `measureDock`, `measureSheet`, `openSheet`, `auditDock`, `openDockFindings`; in `openAndJudge` delete the `docks` line and `...docks`, and its comment becomes `/** Open, settle, judge (openVerdict), shoot, Escape. */`. `SHEET_SETTLE_MS` stays; its comment reads "How long an opened menu, sheet or drawer gets for its entrance before it is measured." Then add, below `clickFirst`:

```js
/** Runs inside the page: the open status menu or activity drawer. Self-contained. */
function measurePanel(selector) {
  const root = document.documentElement;
  const panel = document.querySelector(selector);
  const r = panel?.getBoundingClientRect();
  const boxes = panel ? [root, panel, ...panel.querySelectorAll('.body')] : [root];
  return {
    box: r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null,
    viewport: { width: root.clientWidth, height: root.clientHeight },
    overflowPx: Math.max(0, ...boxes.map((el) => el.scrollWidth - el.clientWidth)),
  };
}

/** Press `opener`, then measure `panel` with the page's own text and hit-area rules, limited to it. */
async function openStatusPanel(page, panel, opener, width, opts, limits) {
  const selector = statusPanelSelector(panel, width);
  await clickFirst(page, [opener], width <= TOUCH_MAX_WIDTH)
    .catch((error) => console.error(`  status ${panel} @${width}: cannot press ${opener} (${String(error).split('\n')[0]})`));
  await page.locator(selector).first().waitFor({ state: 'visible', timeout: 5000 }).catch(() => null);
  await page.waitForTimeout(SHEET_SETTLE_MS);
  const facts = await page.evaluate(measurePanel, selector);
  const found = facts.box
    ? await page.evaluate(auditPage, { ...limits, scope: selector, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() })
    : [];
  await page.screenshot({ path: join(opts.out, `status-${panel}@${width}${themeSuffix(opts.theme)}.png`) });
  const of = (...checks) => found.filter((f) => checks.includes(f.check));
  return { ...facts, width, clipped: of('clipped', 'offscreen'), small: of('tap') };
}

function statusFinding(panel, facts) {
  const reason = statusVerdict(facts);
  if (!reason) return [];
  const worst = { clipped: facts.clipped, 'tap-under-44': facts.small }[reason]?.[0];
  return [{
    check: 'status', selector: worst?.selector ?? statusPanelSelector(panel, facts.width), text: worst?.text ?? '',
    detail: `status ${panel} ${reason} at ${facts.width}px${worst ? ` (${worst.detail})` : ''}`,
  }];
}

/** The status check (spec v277 correction 10): the status menu, then "Open activity" from inside it. */
async function auditStatus(page, width, opts, limits) {
  const menu = await openStatusPanel(page, 'menu', STATUS_SELECTORS.trigger, width, opts, limits);
  const findings = statusFinding('menu', menu);
  if (menu.box) {
    const activity = await openStatusPanel(page, 'activity', STATUS_SELECTORS.activity, width, opts, limits);
    findings.push(...statusFinding('activity', activity));
  }
  await page.keyboard.press('Escape');
  await page.waitForTimeout(SHEET_SETTLE_MS);
  return findings;
}

/** The title floor (spec v277 §3.1): the box the bar leaves its title, not the text's own width. */
async function auditTitle(page, width) {
  const title = await page.evaluate((selector) => {
    const r = document.querySelector(selector)?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  }, BAR_TITLE_SELECTOR);
  const reason = titleVerdict({ width, title });
  if (!reason) return [];
  const has = title ? `, has ${Math.round(title.right - title.left)}px` : '';
  return [{ check: 'title', selector: BAR_TITLE_SELECTOR, text: '', detail: `${reason} at ${width}px${has}` }];
}
```

5. In `auditFrozen`, below `const shell = …`, the block from `rails` to `menus` becomes:

```js
  const first = shell && route === profileMenuRoute(opts.session) && !clickOf(entry); // the shell is the same on every page
  const rails = shell ? await auditRailLabels(page, width) : [];
  const titles = shell ? await auditTitle(page, width) : [];
  const mask = await page.addStyleTag({ content: TOASTS_OFF_CSS });
  const status = first ? await auditStatus(page, width, opts, limits) : [];
  await mask.evaluate((el) => el.remove());
  const menus = first && width <= PROFILE_MENU_MAX_WIDTH ? await auditProfileMenu(page, width, opts) : [];
```

   and `found` spreads `...rails, ...titles, ...status, ...menus, ...opens`.
6. Header comment: "reports thirteen checks" becomes "reports fourteen checks". The `dock` paragraph becomes:

```text
 *   status     once per width, the status menu opened from the bar (a popover from 1024px, a drawer
 *              below), then "Open activity" from it: each must open, stay inside the viewport without
 *              sideways scroll, clip no text and, on touch, hold no target under 44px (spec v277 §3.2).
 *              Never allowed.
 *   title      at 390, 640 and 1024 the bar's h1 gets less than 96px, or is missing (spec v277 §3.1).
 *              The title may ellipsise above that, so `clipped` skips it. Never allowed.
```

   In the `clipped` paragraph add "(the bar's title excepted: see title)"; in `open`, "44px targets and, from 1024px, the live column's fold" becomes "and 44px targets"; "The dock check alone runs with sb-toast-host hidden (phone toasts cover the live strip it taps)" becomes "The status check alone runs with sb-toast-host hidden (phone toasts cover the panels it opens)"; in the session paragraph "skip the rail, dock and profile-menu checks" becomes "skip the rail, status, title and profile-menu checks".

- [ ] **Step 5: Run the tests**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs` then `node --check frontend/scripts/layout-audit.mjs`
Expected: all tests pass; the script parses.

- [ ] **Step 6: Run the audit against a local instance**

Start the local admin as `docs/claude/skills-tools.md` describes (credentials from `.env`, never printed), then:
`node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,640,768,1023,1024,1440 --out "$(mktemp -d)"`
Expected: `status=0 title=0`; `status-menu@<width>.png` and `status-activity@<width>.png` show the menu and the drawer. A finding is a defect in the bar or a panel: fix it in this task when it is a style rule in `status-menu`, `status-button` or `live-dock`, otherwise report it with the audit line. Never add an allow-list entry. Findings of other checks that V277-73 or V277-74 own are listed in the report, not fixed here.

- [ ] **Step 7: Commit**

Run `git grep -nP "\x08" -- frontend/src frontend/scripts` first; it prints nothing.

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "test(v277): the layout audit opens the status menu and Open activity and holds the title at 96px, in place of the dock check (V277-66)"
```

### Task V277-66b: The stressed bar: what must show, and the verdict

**Model:** sonnet — geometry verdicts and staged API answers that decide what the bar probe can catch; pure and tested first.

Testing and acceptance: "The bar is tested at those widths with the longest real title, a viewer, voice waiting for its tap and a two-state status label, with nothing clipped but the title." jsdom cannot measure it and the layout audit cannot stage it, so this is its own probe (index Handoff, item 8). This task writes its pure half; V277-66c (split at the 20 KB cap) writes the browser half and runs it. The probe loads the calendar day with the longest heading a workspace shows (a detail page, so the parent link shows too), signed in as the audit's viewer, with voice switched on and untapped, and raises two states by editing API answers in the browser: risk over the cap (`/live`) plus either a dead bot (`/system/scan`) or the engaged killswitch (`/risk/killswitch`), whose label is the longest there is. The three indices come from a fixture with wide figures, so a replica without quotes cannot make the bar look roomy. Nothing on the server changes: only GET answers are edited.

**Files:**
- Create: `frontend/scripts/v277-bar-check-lib.mjs`
- Create: `frontend/scripts/v277-bar-check-lib.test.mjs`

**Interfaces:**
- Consumes: `MIN_TAP_PX`, `TOUCH_MAX_WIDTH` (`layout-audit-lib.mjs`); `parseArgs`, `formatResult`, `exitCode` (`shell-nav-check-lib.mjs`). Selectors in the page: `a.parent-link` (V277-57), `h1.bar-title` (V277-58), `button.status-trigger` (V277-60b), `button.voice-chip` in the bar (V277-62c), `button.palette-trigger` / `button.search-trigger` (V277-64), `.bar-index` (V277-64b), `sb-read-only-badge .badge` from 640 and `sb-profile-menu .avatar` (V277-65b).
- Produces: `BAR_WIDTHS = [390, 768, 1023, 1024, 1440]`; `BAR_ITEMS`; `barVerdict(facts): string[]`, facts `{ width, bar, items }` with items `{ name, left, right, top, bottom, cut, tap }`; `missingItems(facts, session): string[]`; `twoStateProblem(label): string | null`; `CASES`, `INTERCEPTS`, `tapeFixture(symbols, nowMs)`, `parseBarArgs(argv)`; `exitCode` and `formatResult` re-exported. V277-66c reads all of them.

- [ ] **Step 1: Write the failing tests**

Create `frontend/scripts/v277-bar-check-lib.test.mjs`:

```js
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  BAR_ITEMS, BAR_WIDTHS, CASES, INTERCEPTS, barVerdict, missingItems, parseBarArgs, tapeFixture, twoStateProblem,
} from './v277-bar-check-lib.mjs';

const item = (name, left, right, over = {}) => ({ name, left, right, top: 6, bottom: 50, cut: null, tap: { w: right - left, h: 44 }, ...over });
const facts = (over = {}) => ({
  width: 390, bar: { left: 0, right: 390, top: 0, bottom: 56 },
  items: [item('title', 10, 120, { tap: null }), item('status', 128, 236), item('voice', 240, 284), item('search', 288, 332), item('profile', 336, 380)],
  ...over,
});
const swap = (name, over) => facts({ items: facts().items.map((i) => (i.name === name ? { ...i, ...over } : i)) });

test('the widths are the audit widths, and every item has one selector', () => {
  assert.deepEqual([...BAR_WIDTHS], [390, 768, 1023, 1024, 1440]);
  assert.deepEqual(BAR_ITEMS.map((i) => i.name), ['parent link', 'title', 'index', 'status', 'voice', 'search', 'read-only badge', 'profile']);
  assert.ok(BAR_ITEMS.every((i) => i.selector.startsWith('header.topbar ')));
});

test('barVerdict: a full bar passes, its truncated title included', () => {
  assert.deepEqual(barVerdict(facts()), []);
  assert.deepEqual(barVerdict(swap('title', { cut: 'Wednesday, September 30, 2026' })), []);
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
  assert.deepEqual(missingItems({ ...names(...phone, 'parent link', 'index', 'read-only badge'), width: 768 }, 'viewer'), []);
  assert.deepEqual(missingItems({ ...names(...phone, 'parent link', 'index'), width: 1024 }, 'admin'), ['index: 1 of 3 shown']);
  assert.deepEqual(missingItems(names(...phone, 'parent link'), 'viewer'), ['parent link: 1 shown, 0 expected']);
});

test('twoStateProblem: the label must count at least one more state', () => {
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
```

- [ ] **Step 2: Run them to see them fail**

Run: `node --test frontend/scripts/v277-bar-check-lib.test.mjs`
Expected: FAIL — `Cannot find module …/v277-bar-check-lib.mjs`.

- [ ] **Step 3: Write the library** `frontend/scripts/v277-bar-check-lib.mjs`

```js
/**
 * Pure helpers for v277-bar-check.mjs (v277 V277-66b): what the bar must hold per width, the API
 * answers that raise two states, and the verdict on what the browser measured. `node --test` covers it.
 */
import { MIN_TAP_PX, TOUCH_MAX_WIDTH } from './layout-audit-lib.mjs';
import { parseArgs } from './shell-nav-check-lib.mjs';

export { exitCode, formatResult } from './shell-nav-check-lib.mjs';

export const BAR_WIDTHS = Object.freeze([390, 768, 1023, 1024, 1440]);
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
  { name: 'read-only badge', selector: 'header.topbar sb-read-only-badge .badge', tap: false, count: (width, session) => (session === 'viewer' ? fromTablet(width) : 0) },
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

/** Every defect on `{ width, bar, items }`; items `{ name, left, right, top, bottom, cut, tap }`, where `cut` is a
 *  truncated text inside the item or null and `tap` its hit box (null: not a control). Only the title may be cut. */
export function barVerdict({ width, bar, items }) {
  return [
    ...items.filter((i) => outside(i, bar)).map((i) => `${i.name} is outside the bar`),
    ...items.flatMap((a, n) => items.slice(n + 1).filter((b) => overlap(a, b)).map((b) => `${a.name} overlaps ${b.name}`)),
    ...items.filter((i) => i.cut !== null && i.name !== 'title').map((i) => `${i.name} is truncated ("${i.cut}")`),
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
```

Run: `node --test frontend/scripts/v277-bar-check-lib.test.mjs`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

Run `git grep -nP "\x08" -- frontend/src frontend/scripts` first; it prints nothing.

```bash
git add frontend/scripts/v277-bar-check-lib.mjs frontend/scripts/v277-bar-check-lib.test.mjs
git commit -m "test(v277): the stressed bar's expected items, staged states and verdict (V277-66b)"
```

### Task V277-66c: The stressed bar at every width

**Model:** sonnet — a Playwright probe with sign-in, request interception and measured geometry, run against a live instance.

Split from V277-66b for the 20 KB cap; run it directly after. It opens the staged bar at 390, 768, 1023, 1024 and 1440 for both cases and judges it with V277-66b's verdicts. It signs in as the layout audit's viewer: credentials are loaded inside the script and never printed. It only reads; the raised states exist in the browser alone.

**Files:**
- Create: `frontend/scripts/v277-bar-check.mjs`
- Modify (only if the run finds a defect): `frontend/src/app/shell/shell.component.scss`

**Interfaces:**
- Consumes: V277-66b's `BAR_ITEMS`, `BAR_WIDTHS`, `CASES`, `INTERCEPTS`, `barVerdict`, `missingItems`, `parseBarArgs`, `tapeFixture`, `twoStateProblem`, `exitCode`, `formatResult`; `TOUCH_MAX_WIDTH`, `isVisuallyHidden`, `viewerCredentials` (`layout-audit-lib.mjs`); `LONGEST_DAY = '2026-09-30'`, `longDateText` (`v249-as-of-mark-check-lib.mjs`); `VOICE_STORAGE_KEY = 'swingbot.voice.v1'` (`frontend/src/app/voice/voice-prefs.ts`).
- Produces: `node frontend/scripts/v277-bar-check.mjs [--base URL] [--out DIR] [--session viewer|admin]`, exit 0 / 1 / 2; V277-74 runs it.

- [ ] **Step 1: See it missing**

Run: `node frontend/scripts/v277-bar-check.mjs`
Expected: FAIL — `Cannot find module`. The verdicts it applies are already tested by V277-66b; this file's test is its run in Step 3.

- [ ] **Step 2: Write the probe** `frontend/scripts/v277-bar-check.mjs`

```js
#!/usr/bin/env node
/**
 * v277 V277-66c: the top bar with everything it can hold at once (the longest heading on a detail
 * page, a viewer, voice waiting for its tap, two raised states, three wide index figures) at 390,
 * 768, 1023, 1024 and 1440: nothing outside the bar, overlapping, or truncated but the title, and
 * every control 44px on touch. Reads only; the states are raised by editing GET answers in the browser.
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
  BAR_ITEMS, BAR_WIDTHS, CASES, INTERCEPTS, barVerdict, exitCode, formatResult, missingItems, parseBarArgs, tapeFixture, twoStateProblem,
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
  try {
    const page = await context.newPage();
    await stage(page, CASES[name]);
    await page.goto(`${opts.base}/calendar/${LONGEST_DAY}`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction((title) => document.querySelector('header.topbar h1')?.textContent.trim() === title, longDateText(LONGEST_DAY), { timeout: 60_000 });
    await page.waitForFunction(() => /\+\s*\d/.test(document.querySelector('header.topbar button.status-trigger')?.innerText ?? ''), null, { timeout: 30_000 }).catch(() => null);
    await page.evaluate(() => document.fonts.ready.then(() => undefined));
    await page.waitForTimeout(1000);
    const facts = { ...(await page.evaluate(measureBar, { items: BAR_ITEMS.map(({ name: n, selector, tap }) => ({ name: n, selector, tap })), hiddenSrc: isVisuallyHidden.toString() })), width };
    await page.locator('header.topbar').screenshot({ path: join(opts.out, `bar-${at}.png`) });
    const title = facts.items.find((i) => i.name === 'title');
    console.log(`${at}: "${facts.label}", title ${title ? Math.round(title.right - title.left) : 0}px`);
    check(`bar-${at}`, [twoStateProblem(facts.label), ...missingItems(facts, opts.session), ...barVerdict(facts)].filter(Boolean));
  } catch (error) {
    check(`bar-${at}`, [String(error).split(/\r?\n/, 1)[0]]);
  } finally {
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
```

- [ ] **Step 3: Run it**

Run: `node --check frontend/scripts/v277-bar-check.mjs`, then against the local instance V277-66 used: `node frontend/scripts/v277-bar-check.mjs --base http://localhost:1234`
Expected: `10/10 passed` (five widths, two cases). Without a viewer account in the environment it stops with exit 2 and says which variables are missing: run `--session admin` and report that the viewer run is still owed. Look at the ten `bar-*.png`: only the title ends in "…". A failure is a defect in the bar: fix the style rule that causes it (the bar's rules live in `frontend/src/app/shell/shell.component.scss`), never the expectation, and re-run.

- [ ] **Step 4: Commit**

Run `git grep -nP "\x08" -- frontend/src frontend/scripts` first; it prints nothing. Add any style file Step 3 changed.

```bash
git add frontend/scripts/v277-bar-check.mjs
git commit -m "test(v277): a probe fills the top bar and fails on anything clipped but the title (V277-66c)"
```

# Phase 39: the words release 2 left

### Task V277-67: Phase words everywhere; release 2's deferred words

**Model:** sonnet — one vocabulary swapped across a chip, a chart pill and fill markers without changing when each shows, plus the audit constant that pins two of them.

Spec corrections 6 and 12, and release 2's Handoff (part 9), which left four things for this release: the live pill's `CLOSED` chip, the gallery demo, the fill-marker words and `shell.spec`'s announce-cue literals. `MARKET_CHIP_TEXT` is deleted and the market chip reads `PHASE_WORDS`, so the chip, the pill and the status button say one phase one way. Only words change: the chip still shows nothing in the regular session; the pill still follows the session, not the phase, so overnight it reads "Market closed" (the v267 rule).

| Where | From | To |
|---|---|---|
| Market chip | OVERNIGHT, PRE-MARKET, AFTER HOURS, MARKET PAUSE, MARKET CLOSED | Overnight, Pre-market, After hours, Market pause, Market closed |
| Live pill, out of session | CLOSED | Market closed |
| Entry marker | BUY 100.00, SELL 100.00 | Buy 100.00, Sell 100.00 |
| First target marker | TP1 ½ +1.9R | Target 1 ½ +1.9R |
| Exit marker | GAP, STOP, EXIT | Gap, Stop, Exit |

**Files:**
- Modify: `frontend/src/app/ui/attention/market-chip.ts`, `frontend/src/app/ui/attention/market-chip.spec.ts`
- Modify: `frontend/src/app/ui/chart/live-pill.ts`, `frontend/src/app/ui/chart/live-pill.spec.ts`
- Modify: `frontend/src/app/ui/chart/fill-markers.ts`, `frontend/src/app/ui/chart/fill-markers.spec.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.spec.ts`, `frontend/src/app/shell/shell.spec.ts`, `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`, `frontend/src/app/workspaces/trades/trades.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts`
- Modify (outside the ledger row, found by search): `frontend/src/app/workspaces/dashboard/dashboard.ts` (one comment), `frontend/scripts/layout-audit-lib.mjs`, `frontend/scripts/layout-audit-lib.test.mjs`, `frontend/scripts/layout-audit.mjs` (one comment): the audit's `PILL_CHIPS` pins the pill's chip words

**Interfaces:**
- Consumes: `PHASE_WORDS: Readonly<Record<MarketPhase, { label: string; short: string }>>` and `phaseOf(status: MarketStatus | null): MarketPhase` from `ui/attention/phase-words.ts` (V277-59b; `phaseOf` takes a known server phase, else `closed` when the session rule says closed, else `regular`). Import them from there, never from `shell/`. `CUE_LABEL` from `ui/attention/attention.ts` (release 2, V277-47).
- Produces: `marketChipText(status: MarketStatus | null): string | null` (null in the regular phase); `livePill` with `chip: 'Market closed'` when `state` is `closed`; `FillMarker.text` in the words above (`kind` values unchanged). Deleted: `MARKET_CHIP_TEXT`.

- [ ] **Step 1: Write the failing tests**

`market-chip.spec.ts`: import `{ MarketChip, marketChipText }` from `./market-chip` and `{ PHASE_WORDS }` from `./phase-words`. Then:

| Test | Change |
|---|---|
| `'says MARKET CLOSED while closed or in extended hours, …'` | name `'says Market closed while closed …'`; both `'MARKET CLOSED'` → `'Market closed'` |
| `it.each` in the v266 describe | the five labels become `'Overnight'`, `'Market pause'`, `'Market closed'`, `'Pre-market'`, `'After hours'` |
| `'lets the phase win over the session, …'` | name ends `… never Market closed'`; `toBe('Overnight')`, `not.toBe('Market closed')` |
| `'falls back to the session rule …'` | `'MARKET CLOSED'` → `'Market closed'` |

and replace `'never prints a label longer than MARKET CLOSED, …'` with:

```ts
  it('reads the one phase table, and no label outgrows Market closed, so every header that fits it fits the night', () => {
    const phases = (Object.keys(PHASE_WORDS) as MarketPhase[]).filter((phase) => phase !== 'regular');
    expect(phases).toHaveLength(5);
    for (const phase of phases) {
      expect(marketChipText(status('closed', phase))).toBe(PHASE_WORDS[phase].label);
      expect(PHASE_WORDS[phase].label.length).toBeLessThanOrEqual('Market closed'.length);
    }
  });
```

The describe `sb-market-chip (spec v253 D6)` and its "is no box of its own" test keep their names (`tests/.audit-keep.toml` keys the test).

`live-pill.spec.ts`: `'says CLOSED out of session, …'` is renamed `'says Market closed out of session, …'`; `'stays on the session …, so overnight is still CLOSED here (v267)'` becomes `'… is still Market closed here (v267)'`; `'names a falling price down and a closed market CLOSED'` becomes `'names a falling price down and says the market is closed'`. Every `chip: 'CLOSED'` becomes `chip: 'Market closed'` and the last label `'Live price 9.50, down, Market closed'`.

`fill-markers.spec.ts`: in every expected text `BUY ` → `Buy `, `SELL ` → `Sell `, `TP1 ` → `Target 1 `, `GAP ` → `Gap `, `STOP ` → `Stop `, `EXIT` → `Exit`; in test names `STOP −1R` → `"Stop −1R"` and `as GAP` → `as a gap`; the file comment's last words become "a stop filled beyond its level reads Gap." The fixture constant `TP1` and `kind: 'tp1'` stay. In `describe('fillMarkers (v255 §1.2)', …)` add:

```ts
  it('writes every fill in sentence case, no abbreviation (v277 correction 12)', () => {
    const rows = [scaled(), stoppedOut(96, -1, 'loss'), stoppedOut(94.4, -1.4, 'loss'),
                  row({ direction: 'bearish', risk_stop: 104, stop_loss: 104 })];
    const words = rows.flatMap((r) => texts(fillMarkers(r, LONG, BARS, '2026-01-05T14:00:00Z')));
    expect(new Set(words.map((text) => text.replace(/ [\d½−+].*$/, '')))).toEqual(new Set(['Buy', 'Sell', 'Target', 'Exit', 'Stop', 'Gap']));
    expect(words.filter((text) => /[A-Z]{2,}|TP\d/.test(text))).toEqual([]);
  });
```

`trade-chart.spec.ts`: `planStrip` expectations `not.toContain('EXIT')` and `toContain('EXIT')` read `'Exit'`; the `markSpecs` fixture's `'BUY 100.00'` becomes `'Buy 100.00'`; `'turns stale as the clock moves, and CLOSED with the session'` becomes `'… and Market closed with the session'` with `.toBe('Market closed')`.

`shell.spec.ts`: import `CUE_LABEL` from `'../ui/attention/attention'`; the three announced cues take `chip: CUE_LABEL.stop` (was `'STOP'`) and `chip: CUE_LABEL.filled` (was `'FILLED'`, twice).

`dashboard.spec.ts`: `'puts MARKET CLOSED and the off-screen count in the positions panel header'` and `trades.spec.ts`: `'puts MARKET CLOSED and the off-screen count in the page header'` start `'puts Market closed and …'`; both `.toBe('MARKET CLOSED')` become `.toBe('Market closed')`.

`layout-audit-lib.test.mjs`: the expected `PILL_CHIPS` is `{ stale: 'Old price, 3m', closed: 'Market closed' }`; the `pill()` fixture's `chip` and the `quoteFixture` test's name say `Old price, 3m`; the wrong-chip case uses `chip: 'Old price, 2m'`; the closed case `chip: 'Market closed'`. (Release 2's V277-47 worded the stale chip; where its release check already moved the stale constant, only `closed` changes.)

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/market-chip.spec.ts --include src/app/ui/chart/live-pill.spec.ts --include src/app/ui/chart/fill-markers.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — the chip still reads `MARKET CLOSED`, the pill `CLOSED`, the markers `BUY 100.00`; `PILL_CHIPS` differs.

- [ ] **Step 3: Implement**

`market-chip.ts`: delete `MARKET_CHIP_TEXT` with its comment and the `MarketPhase` and `marketClosed` imports; import `{ PHASE_WORDS, phaseOf }` from `./phase-words`, and:

```ts
/** The phase in the words the status button uses (v277 correction 6); nothing in the regular session. */
export function marketChipText(status: MarketStatus | null): string | null {
  const phase = phaseOf(status);
  return phase === 'regular' ? null : PHASE_WORDS[phase].label;
}
```

The component's comment ends "so the overnight session reads Overnight, not Market closed."

`live-pill.ts`: import `{ PHASE_WORDS }` from `'../attention/phase-words'`; in `freshness` the session line returns `{ state: 'closed', chip: PHASE_WORDS.closed.label }` and its comment ends "outside regular hours it says Market closed."

`fill-markers.ts`: `entryMarker`'s text is `` `${long ? 'Buy' : 'Sell'} ${row.entry.toFixed(2)}` ``; `tp1Marker`'s head `` `Target 1 ${fractionText(fraction)}` ``; `exitWord` returns `'Gap' | 'Stop' | 'Exit'`; `exitText` compares `word === 'Exit'`.

`gallery.ts`: below the live pill demo add a second one, so both of the pill's worded looks are on `/ui`: `<div class="live-pill-demo"><sb-live-pill [state]="demoClosedPill" [price]="151.02" [y]="16" /></div>` with `protected readonly demoClosedPill: LivePillState = { text: '151.02', arrow: null, state: 'closed', chip: PHASE_WORDS.closed.label };` below `demoLivePill` and `import { PHASE_WORDS } from '../../ui/attention/phase-words';`.

`dashboard.ts`: the template comment `v253 §2: MARKET CLOSED once instead of dimming rows` says `the market phase once instead of dimming rows`.

`layout-audit-lib.mjs`: `PILL_CHIPS = Object.freeze({ stale: 'Old price, 3m', closed: 'Market closed' })`. `layout-audit.mjs`: the header's "pill's STALE and CLOSED states" becomes "pill's old-price and market-closed states".

- [ ] **Step 4: Run the tests and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/market-chip.spec.ts --include src/app/ui/attention/phase-words.spec.ts --include src/app/ui/chart/live-pill.spec.ts --include src/app/ui/chart/fill-markers.spec.ts --include src/app/ui/chart/trade-chart.spec.ts --include src/app/shell/shell.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/type-gates.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, 0 failed.

Run: `git grep -nE "MARKET_CHIP_TEXT|MARKET CLOSED|MARKET PAUSE|OVERNIGHT|PRE-MARKET|AFTER HOURS|chip: 'CLOSED'" -- frontend/src frontend/scripts`
Expected: no output.

Run: `git grep -nE "'\.\./.*shell/" -- frontend/src/app/ui`
Expected: no import of `shell/` in `market-chip.ts` or `live-pill.ts`.

- [ ] **Step 5: Look at it**

At 390, 768 and 1440 on a local instance outside US market hours: the Dashboard's positions header and the Trades header read the phase in sentence case and still fit one line; `/ui` shows the "Market closed" pill inside its box; a closed trade's chart reads "Buy …", "Target 1 ½ …" and "Stop …" / "Exit …" with no label cut at the plot's edge.

- [ ] **Step 6: Commit**

Run `git grep -nP "\x08" -- frontend/src frontend/scripts` first; it prints nothing.

```bash
git add frontend/src/app/ui/attention/market-chip.ts frontend/src/app/ui/attention/market-chip.spec.ts frontend/src/app/ui/chart/live-pill.ts frontend/src/app/ui/chart/live-pill.spec.ts frontend/src/app/ui/chart/fill-markers.ts frontend/src/app/ui/chart/fill-markers.spec.ts frontend/src/app/ui/chart/trade-chart.spec.ts frontend/src/app/shell/shell.spec.ts frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/gallery/gallery.ts frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs frontend/scripts/layout-audit.mjs
git commit -m "feat(v277): the market chip, live pill and fill markers use the sentence-case words (V277-67)"
```

# Phase 40: an amber line is an entry

### Task V277-68: Chart palette `chart1`/`chart2`; MACD and RSI leave amber

**Model:** sonnet — two palette fields and three series colours on the trade chart; the rule they protect needs its own test.

§3.3 and correction 13: MACD's pair becomes `--chart-1` and `--chart-2`, and RSI moves from the accent to `--chart-1`, so an amber line on a price chart is always the entry. Today MACD's line and RSI wear the entry's `--accent`, and MACD's signal wears the working stop's `--warn`. The plan lines already match §3.3 and stay as they are: entry `--accent` solid, original stop `--neg` dashed, working stop `--warn` dotted, targets `--pos` dashed. This task is in wave 1: it needs no other release-3 task, and V277-69 edits `chart-theme.*` after it.

**Files:**
- Modify: `frontend/src/app/ui/chart/chart-theme.ts`, `frontend/src/app/ui/chart/chart-theme.spec.ts`
- Modify: `frontend/src/app/ui/chart/indicator-panes.ts`, `frontend/src/app/ui/chart/indicator-panes.spec.ts`
- Modify: `frontend/src/app/ui/chart/plan-lines.spec.ts` (its full `ChartPalette` literal)
- Modify: `frontend/src/app/ui/chart-palette.spec.ts`, `frontend/src/app/ui/warn-readers.spec.ts`
- Unchanged (the ledger names them): `excursion-boxes.spec.ts`, `overlays-basic.spec.ts`, `strategy-overlay.spec.ts` build partial palettes with `as ChartPalette`, so new fields do not reach them

**Interfaces:**
- Consumes: `themedToken(name: string): string`; the tokens `--chart-1` and `--chart-2` in `frontend/src/styles/_tokens.scss` (values unchanged); `resolveToken`, `deltaE` (test helpers); `PALETTE`, `BOTH`, `BARS`, `fakeChart`, `inPane` in `indicator-panes.spec.ts`; `EXEMPT` in `warn-readers.spec.ts` (release 1, V277-14).
- Produces: `ChartPalette.chart1: string`, `ChartPalette.chart2: string`, read by `chartPalette()` through `themedToken`. V277-69 and V277-70 keep both fields.

- [ ] **Step 1: Write the failing tests**

`chart-theme.spec.ts`, in `'resolves every colour from the token file'`, below the `infoSoft` line:

```ts
    expect(palette.chart1).toBe(resolveToken('--chart-1'));
    expect(palette.chart2).toBe(resolveToken('--chart-2'));
```

`plan-lines.spec.ts` and `indicator-panes.spec.ts`: the full `PALETTE` literals gain `chart1: 'chart-1-colour',` and `chart2: 'chart-2-colour',` below `infoSoft`.

`indicator-panes.spec.ts`: in `'draws the MACD line, signal and histogram into the MACD pane'` the two colour lines become

```ts
    expect(macd[0].options['color']).toBe(PALETTE.chart1);
    expect(macd[1].options['color']).toBe(PALETTE.chart2);
```

and below `'draws the RSI and its three references into the RSI pane'` add:

```ts
  it('draws no oscillator line in the entry or working-stop colour (v277 §3.3)', () => {
    const { chart, series } = fakeChart();
    new IndicatorPanes(chart as never).render(BOTH, BARS, PALETTE);

    const lines = series.filter((s) => s.definition === LineSeries).map((s) => s.options['color']);
    expect(lines).toEqual([PALETTE.chart1, PALETTE.chart2, PALETTE.chart1]);
    expect(lines).not.toContain(PALETTE.accent);
    expect(lines).not.toContain(PALETTE.warn);
  });
```

`chart-palette.spec.ts`, inside `describe('the chart series namespace', …)`:

```ts
  // v277 §3.3: --accent is the entry line and --warn the working stop on a price chart; the MACD and
  // RSI lines under it use --chart-1 and --chart-2 and must not be taken for either.
  for (const name of ['--chart-1', '--chart-2']) {
    for (const line of ['--accent', '--warn']) {
      it(`${name} is not confusable with the ${line} plan line`, () => {
        expect(deltaE(resolveToken(name), resolveToken(line))).toBeGreaterThan(10);
      });
    }
  }
```

`warn-readers.spec.ts`: the `EXEMPT` reason of `'app/ui/chart/chart-theme.ts'` becomes `'the chart palette: only the working-stop line paints it, and that line carries its title and price'`.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/chart/indicator-panes.spec.ts --include src/app/ui/chart/plan-lines.spec.ts --include src/app/ui/chart-palette.spec.ts`
Expected: FAIL — TypeScript reports that `chart1` does not exist in type `ChartPalette`. (The four distance tests describe tokens release 1 already set: at Trading desk's values the smallest distance is 13.8, `--chart-2` to `--warn`.)

- [ ] **Step 3: Implement**

`chart-theme.ts`: in `ChartPalette`, below `infoSoft`, add

```ts
  /** The oscillators' pair (v277 §3.3): MACD's line and RSI, and MACD's signal. Series hues, so an
   *  amber line on a price chart is always the entry. */
  chart1: string;
  chart2: string;
```

and in `chartPalette()`, below `infoSoft`, `chart1: themedToken('--chart-1'),` and `chart2: themedToken('--chart-2'),`.

`indicator-panes.ts`: in `renderMacd`, `palette.accent` becomes `palette.chart1` and `palette.warn` becomes `palette.chart2`; in `renderRsi`, `palette.accent` becomes `palette.chart1`. The second paragraph of `renderMacd`'s comment becomes:

```ts
   * `--chart-1` and `--chart-2` for the two lines: they have to be told apart at
   * a glance, from each other and from the plan lines above them, where `--accent`
   * is the entry and `--warn` the working stop (v277 §3.3). Neither is a valence:
   * the crossover's meaning is carried by the histogram's sign, which is where
   * `--pos`/`--neg` belong.
```

- [ ] **Step 4: Run the tests and the grep**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/chart/indicator-panes.spec.ts --include src/app/ui/chart/plan-lines.spec.ts --include src/app/ui/chart/excursion-boxes.spec.ts --include src/app/ui/chart/overlays-basic.spec.ts --include src/app/ui/chart/strategy-overlay.spec.ts --include src/app/ui/chart/trade-chart.spec.ts --include src/app/ui/chart-palette.spec.ts --include src/app/ui/warn-readers.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nE "palette\.(accent|warn)\b" -- frontend/src/app/ui/chart/indicator-panes.ts frontend/src/app/ui/chart/plan-lines.ts`
Expected: two lines, both in `plan-lines.ts`: the entry and the working stop.

- [ ] **Step 5: Look at it**

An open trade's chart with MACD and RSI on, at 390 and 1440, in both themes: the MACD line and RSI are blue, the signal line burnt orange, and the only amber line in Trading desk is the entry. In Dark blue the entry keeps that theme's own accent.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/chart-theme.ts frontend/src/app/ui/chart/chart-theme.spec.ts frontend/src/app/ui/chart/indicator-panes.ts frontend/src/app/ui/chart/indicator-panes.spec.ts frontend/src/app/ui/chart/plan-lines.spec.ts frontend/src/app/ui/chart-palette.spec.ts frontend/src/app/ui/warn-readers.spec.ts
git commit -m "feat(v277): MACD and RSI use the chart series colours, so an amber line is always the entry (V277-68)"
```
