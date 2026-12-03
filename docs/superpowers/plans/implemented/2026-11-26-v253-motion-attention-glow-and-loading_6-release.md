# v253 Part 6 — Layout audit frozen and mid-transition, Guide paragraph, release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../../specs/implemented/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Index:** [2026-11-26-v253-motion-attention-glow-and-loading_0-index.md](2026-11-26-v253-motion-attention-glow-and-loading_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions bind the task below (here Handoff 2, 23, 25, 26 and 29).

Tasks V253-19 and V253-19b, last of the plan (V253-19 passed 20 KB, so it is split: the audit tool, then the runs, the Guide and the release). They audit the final tree, so they run after V253-15 is merged on the plan's branch. Ids V253-16..V253-18 are retired (moved to v256, Handoff 25). Post-v252 paths throughout; browser work is Playwright on a local instance built from `.env` (never `admin/admin`, no credential printed). No task runs the full suite; CI does.

# Phase 9 — Release

### Task V253-19: Layout audit -- frozen default run and a --mid-transition route cross-fade run

**Model:** sonnet — given code for a pure-helper extension and a split of one browser loop.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` + `frontend/scripts/layout-audit-lib.test.mjs`
- Modify: `frontend/scripts/layout-audit.mjs` (frozen default run, `--mid-transition` run)

**Interfaces:**
- Consumes: V253-10's route cross-fade (`withViewTransitions({ skipInitialTransition: true, onViewTransitionCreated })`, which calls `document.startViewTransition`; skipped when the path does not change; `:root::view-transition-*(*)` set to `animation: none` under OS reduced motion); `sb-load-bar.route-bar` with `view-transition-name: route-bar`.
- Produces (layout-audit-lib.mjs): `CHECKS` gains `'transition'` (last); `FROZEN_CHECKS`, `MID_TRANSITION_CHECKS = ['overflow', 'offscreen', 'transition']`, `MID_TRANSITION_FRACTION = 0.5`, `runChecks(midTransition)`, `routePathOf(route)`, `transitionFrom(route)`, `appPrefix(loadedPath, fromPath)`, `freezeAction({ endTime, iterations }) -> 'finish' | 'cancel'`, `midTransitionFindings(raw, paused)`, `defaultOutName(theme, midTransition)`; `parseArgs` reads `--mid-transition` (`opts.midTransition`); `inScope(entry, widths, checks = CHECKS)`. CLI: `node frontend/scripts/layout-audit.mjs --widths 390,820,1023,1024,1440 [--mid-transition]`. V253-19b runs it; v256 adds its own mid-transition cases on top of this run.

What "frozen" and "mid-transition" mean here (spec Tests, Layout; panel ux-designer 9). The default run now freezes every animation at its end state before measuring: a finite animation is `finish()`ed, an infinite one (shimmer, status pulses) is `cancel()`led back to rest, and the full-page shot uses Playwright's `animations: 'disabled'`. The `--mid-transition` run loads a different-path page first (`/dashboard`, or `/trades` for the dashboard itself), navigates in-app to each route (`history.pushState` + `popstate`, which Angular's router follows, so the cross-fade runs), waits for the view transition, pauses every `::view-transition-*` animation at half its end time, then re-measures only the sideways checks (`overflow`, `offscreen`) and takes a viewport shot. A route that reaches its page with no view transition to pause is a `transition` finding: the cross-fade did not run where V253-10 says it must. The mid run never prunes (it judges only three checks) and its allow-list scope is those three checks.

- [ ] **Step 1: Write the failing lib tests**

In `frontend/scripts/layout-audit-lib.test.mjs`: add `FROZEN_CHECKS, MID_TRANSITION_CHECKS, MID_TRANSITION_FRACTION, appPrefix, defaultOutName, freezeAction, midTransitionFindings, routePathOf, runChecks, transitionFrom` to the import list; change the `CHECKS are the spec six …` test's title to end `… profile-menu (v225) and transition (v253), in order` and its array to end `'profile-menu', 'transition']`; add `transition: 0` to the `countByCheck` expectation. Append:

```js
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

test('transitionFrom: every route is entered from a different path, so the cross-fade is never skipped', () => {
  assert.equal(routePathOf('/trades/:id?tab=why'), '/trades/:id');
  assert.equal(routePathOf('/risk'), '/risk');
  assert.equal(transitionFrom('/dashboard'), '/trades');
  assert.equal(transitionFrom('/trades'), '/dashboard');
  for (const route of ROUTES) assert.notEqual(routePathOf(transitionFrom(route)), routePathOf(route), route);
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

test('midTransitionFindings: no paused animation is a transition finding; otherwise only sideways checks stay', () => {
  const raw = [finding({ check: 'overflow', selector: 'document' }), finding({ check: 'tap' }), finding({ check: 'offscreen' }), finding({ check: 'clipped' })];
  assert.deepEqual(midTransitionFindings(raw, 3).map((f) => f.check), ['overflow', 'offscreen']);
  assert.deepEqual(midTransitionFindings(raw, 0),
    [{ check: 'transition', selector: '::view-transition', text: '', detail: 'no view transition to pause' }]);
  assert.deepEqual(midTransitionFindings([], 2), []);
});

test('inScope: a run judges only the entries for the checks it ran', () => {
  assert.equal(inScope(entry({ check: 'tap' }), [390], MID_TRANSITION_CHECKS), false);
  assert.equal(inScope(entry({ check: 'offscreen' }), [390], MID_TRANSITION_CHECKS), true);
  assert.equal(inScope(entry({ check: 'transition', selector: '::view-transition' }), [390], FROZEN_CHECKS), false);
  assert.equal(inScope(entry({ check: 'tap' }), [390]), true);
});

test('validateAllow accepts a transition entry; defaultOutName keeps the runs apart', () => {
  assert.doesNotThrow(() => validateAllow([entry({ check: 'transition', selector: '::view-transition' })], TODAY));
  assert.equal(defaultOutName('graphite', false), 'swingbot-layout-audit');
  assert.equal(defaultOutName('navy', false), 'swingbot-layout-audit-navy');
  assert.equal(defaultOutName('graphite', true), 'swingbot-layout-audit-mid');
  assert.equal(defaultOutName('navy', true), 'swingbot-layout-audit-navy-mid');
});
```

- [ ] **Step 2: Run them and see them fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `does not provide an export named 'FROZEN_CHECKS'` (the whole file fails to load).

- [ ] **Step 3: Implement the lib half**

In `frontend/scripts/layout-audit-lib.mjs`:
- `CHECKS` ends `'dock', 'profile-menu', 'transition']`.
- `DEFAULTS` gains `midTransition: false`. Replace the `if (flag === '--prune')` branch in `parseArgs` with a table, so its complexity does not grow:

```js
/** Flags that take no value: the option each one sets to true. */
const SWITCHES = Object.freeze({ '--prune': 'prune', '--mid-transition': 'midTransition' });
// in parseArgs' loop, first:
    if (SWITCHES[flag]) {
      opts[SWITCHES[flag]] = true;
      continue;
    }
```

- `inScope` gains the checks the run judged:

```js
/** Whether a run at `widths` that judged `checks` can call `entry` stale. */
export const inScope = (entry, widths, checks = CHECKS) => checks.includes(entry.check)
  && (entry.width === '*' || widths.includes(entry.width));
```

- Append the mid-transition helpers below `themeSuffix` (exact names and values are the contract):

```js
/** Spec v253 Tests (Layout): the default run measures with every animation frozen at its end
 *  state and judges every check but `transition`. */
export const FROZEN_CHECKS = Object.freeze(CHECKS.filter((check) => check !== 'transition'));
/** `--mid-transition` re-measures only sideways overflow while the route cross-fade is paused, and
 *  reports `transition` when the in-app navigation reached its route with no view transition. */
export const MID_TRANSITION_CHECKS = Object.freeze(['overflow', 'offscreen', 'transition']);
/** Where the run pauses each ::view-transition-* animation: this share of its end time. */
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

/** A mid-transition visit's findings: the sideways checks, or `transition` when nothing was paused. */
export function midTransitionFindings(raw, paused) {
  if (paused === 0) return [{ check: 'transition', selector: '::view-transition', text: '', detail: 'no view transition to pause' }];
  return raw.filter((f) => f.check === 'overflow' || f.check === 'offscreen');
}

export const defaultOutName = (theme, midTransition) => `swingbot-layout-audit${themeSuffix(theme)}${midTransition ? '-mid' : ''}`;
```

`FROZEN_CHECKS` reads `CHECKS`, so it goes below `CHECKS` as well (the block below `themeSuffix` satisfies both).

- [ ] **Step 4: Run the lib tests**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, `fail 0`.

- [ ] **Step 5: The browser half — frozen by default, `--mid-transition` on request**

In `frontend/scripts/layout-audit.mjs` (the browser half has no unit test, v179's rule; V253-19b's real runs are its proof). Import the new names. Keep every function under complexity 15 by splitting `auditWidth`'s loop body into `auditFrozen` and `auditMid`:

1. Docstring: the check list gains `transition  (--mid-transition only) an in-app navigation that reached its route with no view transition to pause (spec v253 Tests)`; add one paragraph: the default run freezes animations at their end state (finite ones finished, infinite ones cancelled) before measuring; `--mid-transition` enters every route in-app from `transitionFrom(route)`, pauses the `::view-transition-*` animations at `MID_TRANSITION_FRACTION` of their end time, re-measures `overflow` and `offscreen` only, writes `<slug>@<width>[-navy]-mid.png` viewport shots, never prunes, and judges only allow-list entries for its three checks. The usage line gains `[--mid-transition]`.
2. `withContext(width, opts, fn)` takes `opts` (both callers pass `opts`); the launch options add `reducedMotion: 'no-preference'` (under OS reduced motion the cross-fade is dropped, D1); when `opts.midTransition`, also `await context.addInitScript(catchViewTransitions)`.
3. New page functions (they run in the browser, so their bodies are given):

```js
/** Init script (mid-transition run): remember the last view transition Angular's router starts. */
function catchViewTransitions() {
  const start = Document.prototype.startViewTransition;
  if (!start) return;
  Document.prototype.startViewTransition = function startAndKeep(...args) {
    const transition = start.apply(this, args);
    window.__sbAuditVt = transition;
    return transition;
  };
}

/** Frozen run: every animation at its end state (layout-audit-lib freezeAction decides). */
function freezeAnimations(actionSrc) {
  const action = new Function(`return ${actionSrc}`)();
  const animations = document.getAnimations();
  for (const animation of animations) {
    const timing = animation.effect?.getComputedTiming() ?? {};
    try {
      if (action({ endTime: timing.endTime, iterations: timing.iterations }) === 'finish') animation.finish();
      else animation.cancel();
    } catch {
      animation.cancel();
    }
  }
  return animations.length;
}

/** Mid-transition run: pause the cross-fade at `fraction` of each pseudo-element animation. 0 = none ran. */
async function pauseViewTransition(fraction) {
  const transition = window.__sbAuditVt;
  if (!transition) return 0;
  try {
    await transition.ready; // a skipped transition rejects ready
  } catch {
    return 0;
  }
  const parts = document.getAnimations()
    .filter((animation) => String(animation.effect?.pseudoElement ?? '').startsWith('::view-transition'));
  for (const animation of parts) {
    const end = animation.effect.getComputedTiming().endTime;
    animation.pause();
    if (Number.isFinite(end)) animation.currentTime = end * fraction;
  }
  return parts.length;
}

function resumeViewTransition() {
  document.getAnimations().forEach((animation) => animation.play());
  return window.__sbAuditVt?.finished.catch(() => null) ?? null;
}

/** Angular's router follows popstate, so this is an in-app navigation (the cross-fade runs). */
function navigateInApp(target) {
  window.__sbAuditVt = null;
  history.pushState(null, '', target);
  dispatchEvent(new PopStateEvent('popstate', { state: null }));
}
```

4. `auditFrozen(page, route, width, opts, limits)` is today's loop body (goto, `ready`, settle, `auditPage`, shot, hints, rails, dock, profile menu at `ROUTES[0]`) with two changes: after the settle, `const frozen = await page.evaluate(freezeAnimations, freezeAction.toString());` before `auditPage`; the log line reads `${route} @${width}: froze ${frozen} animation(s), ${n} raw finding(s)`. It returns the raw findings of all five sources without `route`/`width`. `screenshot()`'s `page.screenshot` gains `animations: 'disabled'`.
5. `auditMid(page, route, width, opts, limits)`:

```js
async function auditMid(page, route, width, opts, limits) {
  const from = transitionFrom(route);
  await page.goto(`${opts.base}${from}`, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 })
    .catch(() => console.error(`still loading after 30s: ${from} @${width}`));
  const prefix = appPrefix(new URL(page.url()).pathname, from);
  await page.evaluate(navigateInApp, `${prefix}${resolveRoute(route, opts.ids)}`);
  await page.waitForFunction(() => window.__sbAuditVt, null, { timeout: 15_000 }).catch(() => null);
  const paused = await page.evaluate(pauseViewTransition, MID_TRANSITION_FRACTION);
  const raw = await page.evaluate(auditPage, { ...limits, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() });
  await page.screenshot({ path: join(opts.out, `${slug(route)}@${width}${themeSuffix(opts.theme)}-mid.png`) });
  await page.evaluate(resumeViewTransition);
  console.error(`${route} @${width}: paused ${paused} view-transition animation(s), ${raw.length} raw finding(s)`);
  return midTransitionFindings(raw, paused);
}
```

6. `auditWidth(width, opts)` keeps the session check, the limits and the one theme check (moved into `checkTheme(page, opts, width)`, run after the first route's visit), and loops `for (const [index, route] of ROUTES.entries())` over `opts.midTransition ? auditMid : auditFrozen`, pushing `{ route, width, ...f }`.
7. `setUp`: `opts.out ??= join(tmpdir(), defaultOutName(opts.theme, opts.midTransition));` and, before the full-widths check, `if (opts.prune && opts.midTransition) throw new CannotRun('--prune needs a frozen run (drop --mid-transition)');`.
8. `main`: the allow scope is `doc.entries.filter((entry) => inScope(entry, opts.widths, runChecks(opts.midTransition)))`; `audit.json` gains `mode: opts.midTransition ? 'mid-transition' : 'frozen'`. `report`: the header reads `(${opts.theme}${opts.midTransition ? ', mid-transition' : ''})` and the counts line maps `runChecks(opts.midTransition)` instead of `CHECKS`.

Run: `node --check frontend/scripts/layout-audit.mjs && node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: no syntax error; `fail 0`.

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs frontend/scripts/layout-audit.mjs
git commit -m "feat(ui): layout audit freezes animations at their end state and gains a --mid-transition route cross-fade run (V253-19)"
```

### Task V253-19b: Audit runs at five widths, screenshots, Guide paragraph, release

**Model:** sonnet — scripted runs with stated pass criteria, one Guide paragraph with its test, and the standard bump.

**Files:**
- Modify only if justified (Step 1): `frontend/scripts/layout-audit.allow.json`
- Modify: `docs/guide/07-trade-plan.md` (paragraph in `## How a plan closes`, `reviewed_for`) + `tests/admin/test_guide_chapter_text.py`
- Modify: `docs/superpowers/specs/2026-11-26-v253-motion-attention-glow-and-loading-design.md` (`### V253-19` under the `## Results` V253-1 created)
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`

**Interfaces:**
- Consumes: V253-19's CLI `node frontend/scripts/layout-audit.mjs --widths 390,820,1023,1024,1440 [--theme navy] [--mid-transition]` (exit 0 clean, 1 unallowed findings, 2 cannot run; per-route log lines `froze N animation(s)` / `paused N view-transition animation(s)`; checks `overflow`, `offscreen`, `clipped`, `tap`, …, `transition`); V253-10's `skipsTransition` and `.route-status`; v252's `scripts/dev/ui_screenshot_diff.py` (`capture --label L [--replay-har]`, `compare --before L1 --after L2`, `review --before L1 --after L2`, `SHOT_WIDTHS = (390, 820, 1023, 1024, 1440)`) and its `after-p2` shots; `tests/admin/test_guide_chapter_text.py` helpers `_chapter(slug)`, `_section(body, heading)`, `CH7_ANCHORS`.
- Produces: the spec's `### V253-19` results, the Guide paragraph, the ui minor + bot patch release and the regenerated `version_history.json`.

- [ ] **Step 1: Build, serve and run both audits at the five widths**

Serve the final v253 tree from `.env` exactly as v252's V252-19 Step 2 (run `/replicate-prod-db` first if the shared `swing-db` container is down):

```bash
mkdir -p logs/v253
npm --prefix frontend run build > logs/v253/build-19.txt 2>&1; echo "build exit $?"
grep -n -i "budget\|exceeded" logs/v253/build-19.txt
rm -rf swingbot/admin/static/app && mkdir -p swingbot/admin/static/app
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Start `python admin_ui.py` in the background (Bash `run_in_background`); wait until `python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:1234/app/', timeout=10).status)"` prints `200`. Then:

```bash
W=390,820,1023,1024,1440
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths $W --out logs/v253/audit-graphite > logs/v253/audit-graphite.txt 2>&1; echo "graphite exit $?"
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths $W --theme navy --out logs/v253/audit-navy > logs/v253/audit-navy.txt 2>&1; echo "navy exit $?"
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths $W --mid-transition --out logs/v253/audit-mid > logs/v253/audit-mid.txt 2>&1; echo "mid exit $?"
grep -c "paused 0 view-transition" logs/v253/audit-mid.txt
```

The mid run is graphite only: a theme changes colours, not geometry. Expected: `build exit 0` and no budget line; all three exits `0`; the `paused 0` count `0` (every route cross-fades). Reading the results:
- Exit 2 is a setup fault (session, theme, server): fix it and re-run, never skip a run. If every route logs `still loading after 30s`, read `.route-status`'s text at rest (Handoff 29: it must be empty when no route is loading, or `ready()`'s `/Loading/` test never passes); that is a V253-10 defect, fixed in the shell with its spec, not worked around here.
- `transition` on a route: the cross-fade did not run there. Check `skipsTransition` against that route's path; a real skip is a defect in V253-10's hook.
- `overflow`, `offscreen`, `clipped` or `tap` on an app control, label or row is a defect: fixed, never allow-listed (the allow-list's `$comment`). Per the UI fix-wave rule (one page per task), stop with `BLOCKED: layout audit findings on <n> pages: <route @width check selector ...>` so the controller adds one fix task per page (the plan has room for two before the 20-task cap); then re-run this step.
- A finding inside a canvas, a third-party chart or a browser-native part gets an `entries` row in `layout-audit.allow.json` (`route`, `width`, `check`, `selector` exactly as printed, `reason`, today's `date`), committed with Step 6's results commit.

- [ ] **Step 2: The v252 screenshot script at the same widths**

`logs/` is git-ignored, so the `after-p2` shots and the HAR set live in the checkout V252-19 ran in. If `logs/v252-shots/after-p2/` is missing here, copy `logs/v252-shots/` from that checkout (`git worktree list`); if it is gone everywhere, capture live (drop `--replay-har`) and skip `compare`/`review`, saying so in Step 5.

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v253 --replay-har
python scripts/dev/ui_screenshot_diff.py compare --before after-p2 --after v253; echo "compare exit $?"
python scripts/dev/ui_screenshot_diff.py review --before after-p2 --after v253
```

Expected: the capture ends `100%` with no `cannot shoot` line; `compare exit 0` or `1` (v253 changes the skeleton, the stale badge into the chip and the route bar on purpose; settled pages barely move, and a fresh browser seeds every existing event as seen, Handoff 16, so no ring shows). Open `logs/v252-shots/review/index.html`: a region that moved for a reason this plan does not explain is treated like an audit finding in Step 1. Stop `admin_ui.py` afterwards.

- [ ] **Step 3: Which guide chapters the plan touched**

Run: `python scripts/dev/guide_sources.py main..HEAD`
Expected: `guide: no chapter sources touched` (v253 changes only `frontend/` and `swingbot/admin/api_v1/trades.py`; no chapter lists either). If it names a chapter, update that chapter's text for the change and set its `reviewed_for` like Step 4, in Step 4's commit.

- [ ] **Step 4: The Guide paragraph (Handoff 2, spec §2.2)**

Append to `tests/admin/test_guide_chapter_text.py`, after `test_chapter_7_pending_plan_is_cancelled_when_price_trades_through_the_stop`:

```python
def test_chapter_7_how_a_plan_closes_says_the_marks_wait_until_opened_per_browser():
    """v253 §2.2 and D1: the admin marks last until the plan is opened, 'seen' is per browser,
    and motion follows the device's reduce-motion setting (phones now animate)."""
    section = _section(_chapter("trade-plan").body, "How a plan closes")
    for phrase in ("until you open the plan", "FILLED", "TP1", "STOP", "GAP", "EXPIRED", "NEAR",
                   "this browser only", "Phones now animate too", "reduce-motion setting"):
        assert phrase in section, phrase
```

Run: `python scripts/dev/testrun.py file tests/admin/test_guide_chapter_text.py`
Expected: FAIL on `until you open the plan`.

In `docs/guide/07-trade-plan.md`, `## How a plan closes`, insert this paragraph after the line `A plan whose TP1 share is the whole position closes in full at TP1; every other plan keeps a runner after it.` and before `<details>` (no new heading, so `CH7_ANCHORS` stays as it is):

```markdown
On the admin pages a plan that fills, reaches a target, hits its stop, gaps through it or expires keeps a coloured ring and a short label (FILLED, TP1, TP2, STOP, GAP with the R it closed at, EXPIRED) until you open the plan; a stop or a gap is also read out at once to a screen reader. An open position within a quarter of its risk of the stop shows NEAR while that holds. Which plans you have opened is remembered by this browser only, so a phone and a desktop each keep their own list. The pages also move a little: a fade between pages, a sweep while a table loads, three short pulses on a new mark. Phones now animate too, unless the device's own reduce-motion setting is on; then the movement stops, and fades and colour changes stay.
```

Set the chapter's front-matter `reviewed_for:` to the bot version Step 6 will release: today's `bot` in `VERSION.json` with the patch number plus one (`python -c "import json; a,b,c=json.load(open('VERSION.json'))['bot'].split('.'); print(f'{a}.{b}.{int(c)+1}')"`).

Run: `python scripts/dev/testrun.py file tests/admin/test_guide_chapter_text.py` and `python scripts/dev/testrun.py file tests/admin/test_guide_chapters.py`
Expected: both PASS (`0 failed`).

```bash
git add docs/guide/07-trade-plan.md tests/admin/test_guide_chapter_text.py
git commit -m "docs(guide): trade-plan chapter says the admin marks wait until opened, per browser, and follow reduce-motion (V253-19b)"
```

- [ ] **Step 5: Results in the spec**

Under the spec's `## Results` (V253-1 created it), append:

```markdown
### V253-19 — layout audit and release

- Frozen audit, 390/820/1023/1024/1440: graphite exit [n], navy exit [n]; [n] unallowed, [n] allowed ([list or "none"]).
- Mid-transition audit (route cross-fade paused at 50%), graphite: exit [n]; routes with no transition: [n]; sideways findings: [n].
- Allow-list entries added: [n] ([route @width check selector -- reason] or "none").
- Screenshots `v253` against `after-p2`: compare exit [n]; [one line on what moved and why, or "live capture, no compare: after-p2 missing"].
- Guide: `07-trade-plan.md` § How a plan closes (marks until opened, per browser, reduce-motion); `guide_sources.py`: [output].
- Release: ui [old] → [new], bot [old] → [new].
```

Fill every bracket from Steps 1-3 now, and the release line in Step 6 after the bump prints the versions.

- [ ] **Step 6: Bump the version, then regenerate the history (Handoff 26)**

Bump ui minor and bot patch from whatever `VERSION.json` holds now (v252 bumped ui twice; the spec's `ui 1.51.0 · bot 2.20.2` is a forecast):

```bash
python -c "
import datetime, json, pathlib
path = pathlib.Path('VERSION.json'); v = json.loads(path.read_text())
ma, mi, _ = map(int, v['ui'].split('.')); v['ui'] = f'{ma}.{mi + 1}.0'
ma, mi, pa = map(int, v['bot'].split('.')); v['bot'] = f'{ma}.{mi}.{pa + 1}'
v['ui_updated'] = v['bot_updated'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H-%M-%S')
path.write_text(json.dumps(v, indent=2) + '\n'); print('ui', v['ui'], 'bot', v['bot'])
"
```

Check that the bot number equals Step 4's `reviewed_for`, and fill the spec's release line. Commit the results, then the bump (the generator reads `git log` for `VERSION.json`; an uncommitted bump is recorded as `working tree`), regenerate, and commit the artifact with the same summary:

```bash
git add docs/superpowers/specs/2026-11-26-v253-motion-attention-glow-and-loading-design.md frontend/scripts/layout-audit.allow.json
git commit -m "docs(v253): results -- layout audit frozen and mid-transition, screenshots, guide (V253-19b)"
git add VERSION.json
git commit -m "release(ui): <ui> -- v253 motion for everyone with OS reduced motion, attention rings and chips, loading skeletons and route bar; bot <bot> close_reason on trade rows"
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): regenerate version_history.json for <ui> -- v253 motion, attention rings and chips, loading skeletons and route bar; bot <bot>"
```

Replace `<ui>` and `<bot>` with the printed versions. `git add` of an unchanged allow-list is a no-op. Expected: the matrix test PASS (`0 failed`); `git status --short` clean apart from git-ignored `logs/` and `swingbot/admin/static/app/`. No full suite: CI runs it after the push.
