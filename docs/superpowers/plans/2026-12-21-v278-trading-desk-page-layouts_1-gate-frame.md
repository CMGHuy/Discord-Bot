# v278 — Trading desk, page layouts — part 1: start gate, audit budget, `sb-overflow-menu`, `sb-page` frame

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§ Program position and start gate, §1.1, §1.3, §1.5, §1.6, §4)

Global constraints, the **v277 assumptions** table (gate commands A1–A17), parallelisation and the
task ledger live in the index: [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md).
Every task here runs on the plan's worktree branch after V277-17 and after v277 release 3 merges.
Wherever a step says "as left by v277 R2/R3", read the file on the branch first: those releases had
no plan when this part was written, so their exact text is not quoted here.

Narrow runs used in this part:

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/<file>.spec.ts`
- Audit tool tests: `node --test frontend/scripts/layout-audit-lib.test.mjs`
- Python: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`

# Phase 1 — Gate and the shared frame

### Task V278-1: Start gate, spec inventory and `v278-before` screenshots

**Model:** sonnet — a gate checklist, two JSON/test edits and a scripted capture run; no design judgement beyond reading grep output.

**Files:**
- Modify: `scripts/dev/ui_screenshot_plan.json` (`routes`: one concrete id per detail route, plus `credit`)
- Modify: `tests/dev/test_ui_screenshot_diff.py` (one new test pinning the detail routes)
- Modify: `.superpowers/sdd/progress.md` (append the gate result and the spec inventory)
- Output (git-ignored, never committed): `logs/v252-shots/v278-before/`, new HAR files under `logs/v252-shots/har/`

**Interfaces:**
- Consumes: the index's **v277 assumptions** table (gate commands A1–A17); `scripts/dev/ui_screenshot_diff.py` (`capture --label … --record-har|--replay-har [--only ROUTE]`, `THEMES` as left by V277-7, `_check` requires the page URL to end with the route string); `frontend/scripts/browse.mjs api --path …` (prints JSON).
- Produces: screenshot label `v278-before` covering every route in the plan JSON at `SHOT_WIDTHS` in both themes (`desk`, `navy` after V277-7); a **release-1 spec inventory** (the list of `*.spec.ts` files that pin an old position) recorded in `.superpowers/sdd/progress.md` under the heading `v278 release-1 spec inventory`, consumed by V278-4..V278-24 (each task that recomposes a page rewrites the inventory entries for its files).

Why the extra routes: the plan JSON today shoots only list pages. The spec (§4) asks the partner to
see trade detail before and after, and V278-14..18, V278-24 and V278-29 recompose plan detail,
symbol detail and the calendar day. The ledger named `plans/:plan` and `calendar/:date`; the JSON
has no `trades/<id>` or `watchlist/<symbol>` either, and no `credit`, so all five are added here (the
screenshot tool takes literal paths, never `:id` templates, because it replays recorded HAR files).

- [ ] **Step 1: Run the start gate**

On the worktree branch, with v277 release 3 merged into `main` and the branch rebased on it, run
every gate command of the index's **v277 assumptions** table except A5 (A5 is measured in V278-2):

```bash
git grep -n "<h1" frontend/src/app/ui/page.ts                                  # A1: empty
git grep -n "workspace h1" frontend/src/app/shell/route-focus.ts                # A2: empty
git grep -n "live-column" frontend/src/app/shell/shell.html                     # A3: empty
git grep -n "Killswitch unknown" frontend/src/app/shell                         # A4: non-empty
git grep -n "More filters" frontend/src/app/ui/filter-bar.ts                    # A6: non-empty
git grep -n "presets" frontend/src/app/ui/date-range.ts                         # A7: non-empty
git grep -n "sb-filter-chips" frontend/src/app                                  # A8: empty
git grep -n "selector: 'sb-price-ladder'" frontend/src/app/ui                   # A9: non-empty
git grep -n "export function stalePrice" frontend/src/app/ui/attention/attention.ts   # A10: non-empty
git grep -n "sb-price-ladder" frontend/src/app/workspaces/dashboard             # A11: non-empty
git grep -ln "sb-chart-toolbar" frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts   # A12: both files
git grep -n "12" frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts  # A13: read; names the line rule
git grep -n "sbTabSlide" frontend/src/app/ui                                    # A14: empty
git grep -ln "popover" frontend/src/app/ui/*.ts                                 # A15: names the primitive
git grep -n "DENSITY_OPTIONS" frontend/src/app/shell/profile-menu.ts            # A16: non-empty
git grep -n "'desk'" frontend/scripts/layout-audit-lib.mjs                      # A17: non-empty
git grep -n "\-\-section-gap" frontend/src/styles/_tokens.scss                  # V277-13: non-empty
```

Expected: every line matches its comment. **Any mismatch stops the task `BLOCKED:`** with the
command and its output; a renamed piece is reported (the controller edits the assumptions table and
the consuming task's gate step), never substituted silently. Record the A15 primitive's selector
and the A13 rule's wording in the report: V278-8 and V278-23 read them.

- [ ] **Step 2: Build the release-1 spec inventory**

```bash
git grep -ln -e "header\.bar" -e "secondaryFromTablet" -e "onLaneChip" -e "sb-toolbar \[slot=status\]" \
  -e "tab=overview" -e "'overview'" -e "'chart'" -e "add-panel" -e "Add tickers" -e "mobile-summary" \
  -e "Avg confidence" -e "outcome-strip" -e "sb-outcome-tiles" -e "220px" -e "close-all" \
  -e "secondary-tablet" -e "sb-section-tabs" -e "1440" -- 'frontend/src/app/**/*.spec.ts'
```

Expected: a list that includes at least the spec §4 table's release-1 files (`ui/page.spec.ts`,
`ui/split-host.spec.ts`, `ui/stat-strip.spec.ts`, `dashboard/dashboard.spec.ts`,
`dashboard/panels/trading-performance.spec.ts`, `panel-help.spec.ts`, `trades/trades.spec.ts`,
`trades/trade-detail.spec.ts`, `trades/trade-detail.memory.spec.ts`, `trades/outcome-tiles.spec.ts`,
`plans/plan-detail.spec.ts`, `analytics/analytics.spec.ts`, `watchlist/watchlist.spec.ts`,
`workspace-consistency.spec.ts`) plus anything the grep adds (today also `risk/risk.spec.ts`,
`system/system.spec.ts` and `gallery/gallery.spec.ts`, which query `sb-page header.bar .actions`).
For each hit beyond the §4 table, open the matching line and keep it only if it pins a position
v278 moves; name the owning task from the index ledger (the task that edits the spec's component).

Append to `.superpowers/sdd/progress.md` (never rewrite earlier lines):

```markdown
## v278 release-1 spec inventory (V278-1, <date>)
Gate A1–A17: all as expected (A13 rule: "<quoted line>"; A15 primitive: `<selector>`).
| Spec file | Pins | Rewritten by |
|---|---|---|
| frontend/src/app/ui/page.spec.ts | header row, slot order, 1440 secondary grid | V278-4 |
| … one row per kept hit … | | |
```

- [ ] **Step 3: Write the failing test for the detail routes**

Append to `tests/dev/test_ui_screenshot_diff.py`:

```python
DETAIL_ROUTES = {
    "trade detail": r"trades/[^/?]+",
    "plan detail": r"plans/[^/?]+",
    "calendar day": r"calendar/\d{4}-\d{2}-\d{2}",
    "symbol detail": r"watchlist/[^/?]+",
}


def test_the_plan_shoots_one_page_of_every_detail_route():
    """v278 §4: before/after screenshots cover every routed page, detail pages included.
    The tool replays recorded HAR files, so each detail route is a literal path, never `:id`."""
    routes = sh.load_plan()["routes"]
    for name, pattern in DETAIL_ROUTES.items():
        hits = [route for route in routes if re.fullmatch(pattern, route)]
        assert len(hits) == 1, f"{name}: {hits}"
    assert "credit" in routes
    assert not [route for route in routes if ":" in route]
    assert len(routes) == len(set(routes))
```

Add `import re` to the file's imports if it is not there.

- [ ] **Step 4: Run it to see it fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`
Expected: FAIL in `test_the_plan_shoots_one_page_of_every_detail_route` (`trade detail: []`).

- [ ] **Step 5: Pick the ids and add the routes**

Bring up the local instance (`/replicate-prod-db`, then `npm --prefix frontend run build`,
`python admin_ui.py`, then `node frontend/scripts/browse.mjs login --base http://localhost:1234`).
Read one id of each kind from the local API (the same choices as the layout audit's `pickIds`):

```bash
node frontend/scripts/browse.mjs api --base http://localhost:1234 --path "/api/v1/trades?status=CLOSED&per_page=1"   # trade id + closed_at day
node frontend/scripts/browse.mjs api --base http://localhost:1234 --path "/api/v1/trades?status=OPEN&per_page=1"     # plan id (else PENDING)
node frontend/scripts/browse.mjs api --base http://localhost:1234 --path "/api/v1/watchlist/tickers"                 # first symbol with trades
```

Append to `routes` in `scripts/dev/ui_screenshot_plan.json`, after `"system/versions"` and before
`"insights/analytics"` (detail pages next to their lists, `credit` before `ui`):
`"trades/<closed id>"`, `"plans/<open or pending id>"`, `"calendar/<closed_at YYYY-MM-DD>"`,
`"watchlist/<symbol>"`, `"credit"`. Use the literal values; keep the file's existing wrapping style.

- [ ] **Step 6: Run the test to see it pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`
Expected: PASS, including `test_the_plan_covers_every_width_theme_and_variant` (its count follows the JSON).

- [ ] **Step 7: Record HAR for the new routes, then capture `v278-before`**

Still on untouched frontend code (no v278 change is on the branch yet besides this task's two files):

```bash
for r in "trades/<id>" "plans/<id>" "calendar/<date>" "watchlist/<symbol>" "credit"; do
  python scripts/dev/ui_screenshot_diff.py capture --label v278-before --record-har --only "$r" || break
done
python scripts/dev/ui_screenshot_diff.py capture --label v278-before --replay-har
```

Expected: each run ends on a `100% …` line and exits 0; `logs/v252-shots/v278-before/` holds a
folder per shot for every route in both themes. On exit 2 for an **old** route with a HAR
`not_found` abort, record that route with `--record-har --only <route>` and re-run the replay
(finished shots are skipped). On exit 2 with `selector matched nothing` in a `states` entry, the
state names a v277-removed element (for example `sb-live-strip`, A3): record its name in the report,
leave the JSON state as is (V278-26 owns the states list) and re-run per route with `--only`.

- [ ] **Step 8: Commit**

```bash
git add scripts/dev/ui_screenshot_plan.json tests/dev/test_ui_screenshot_diff.py
git commit -m "test(v278): screenshot plan covers every detail route; v278-before captured"
```

`.superpowers/sdd/progress.md` is git-ignored and never committed. The report lists the gate results, the inventory table and the
screenshot folder count.

### Task V278-2: Audit — seven widths, `--only`, `--measure primary-top` and `chrome`, the budget

**Model:** sonnet — pure functions with node:test cases plus two in-page measurers wired into an existing loop; one measured number decides a constant.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` (widths, `PRUNE_WIDTHS`, `CHECKS`, `MEASURES`, budget constants and functions, `--only`, `--measure`, `routesFor`/`visitedKeys`)
- Modify: `frontend/scripts/layout-audit.mjs` (`measurePrimaryTop`, `primaryTopFindings`, `measureChrome`, `auditChrome`, wiring in `auditFrozen`, `setUp`, `main`)
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (two pinned tests rewritten, new cases)

**Interfaces:**
- Consumes: v277 A3 (no `aside.live-column`), A5 (bar 48px from 1024, `sb-tape` on the Dashboard only), A17 (`THEMES` holds `'desk'`); `routePathOf`, `routeOf`, `ROUTES`, `SESSIONS`, `CHECKS` as left by v277 R3.
- Produces (all exported from `layout-audit-lib.mjs`):
  - `FULL_WIDTHS = [390, 768, 1023, 1024, 1280, 1440, 1920]` (the default `--widths`); `PRUNE_WIDTHS = [390, 768, 1440]` (what `--prune` needs, unchanged rule)
  - `MEASURES = ['primary-top', 'chrome']`; CLI `--measure primary-top,chrome` → `opts.measure: string[]` (default `[]`, so no existing run changes)
  - CLI `--only <route path>` → `opts.only: string | null`, a `ROUTES` path without its query (`/trades/:id` visits every `/trades/:id?tab=…` entry too); leading `/` optional; `routesFor(session, { midTransition, only })`, `visitedKeys(session, opts = {})`
  - `CHECKS` gains `'primary-top'` as its last entry
  - `PRIMARY_TOP_SELECTOR = 'sb-page > .primary > :first-child'`
  - `SPEC_PRIMARY_TOP_BUDGET = { plain: 176, figures: 248, dashboard: 280 }`, `ASSUMED_CHROME = { bar: 48, tape: 32 }`, `CHROME_TOLERANCE_PX = 8`, `MEASURED_CHROME = { bar, tape }` (this task's measurement), `PRIMARY_TOP_BUDGET = deriveBudget(MEASURED_CHROME)`
  - `deriveBudget({ bar, tape }) -> { plain, figures, dashboard }`
  - `BUDGET_WIDTH = 1440`, `PHONE_VIEWPORT_HEIGHT = 844`, `PHONE_PRIMARY_TOP_FRACTION = 0.6`, `CHROME_SELECTORS = { bar: '.topbar', tape: 'sb-tape' }`
  - `primaryTopProblem({ route, width, height, top, hasFigures }) -> string | null`
  - Consumed by every page task (`--only <route> --measure primary-top`), V278-26 and V278-34 (full run with `--measure primary-top`).

The measures are opt-in so a page task can run the audit on its own route before the other pages
are recomposed; the release checks (V278-26, V278-34) run them over every route.

- [ ] **Step 1: Gate**

```bash
git grep -n "live-column" frontend/src/app/shell/shell.html        # A3: empty
git grep -n "'desk'" frontend/scripts/layout-audit-lib.mjs          # A17: non-empty
git grep -n 'class="topbar"' frontend/src/app/shell/shell.html     # the bar is still .topbar
git grep -n "'dock'" frontend/scripts/layout-audit-lib.mjs          # read: is the dock check gone or rewritten by v277 R3?
```

Expected: the first three as commented. If the bar's class is no longer `topbar`, use v277's bar
selector in `CHROME_SELECTORS.bar` and say so in the report. If the dock check still expects a docked
Live column (spec v202 §8 rules such as `docked-below-1024`), v277 R3's removal is unfinished: stop
`BLOCKED:` — v278 does not rewrite v277's dock check.

- [ ] **Step 2: Write the failing tests**

In `frontend/scripts/layout-audit-lib.test.mjs`, add the new names to the import list from
`./layout-audit-lib.mjs`: `ASSUMED_CHROME, BUDGET_WIDTH, CHROME_SELECTORS, CHROME_TOLERANCE_PX,
MEASURED_CHROME, MEASURES, PHONE_PRIMARY_TOP_FRACTION, PHONE_VIEWPORT_HEIGHT, PRIMARY_TOP_BUDGET,
PRIMARY_TOP_SELECTOR, PRUNE_WIDTHS, SPEC_PRIMARY_TOP_BUDGET, deriveBudget, primaryTopProblem,
routesFor, visitedKeys` (skip any already imported).

Rewrite the two tests that pin the old shape:

```js
test('parseArgs: defaults are the local replica at the seven v278 widths, no measures, every route', () => {
  const opts = parseArgs([]);
  assert.equal(opts.base, 'http://localhost:1234');
  assert.deepEqual(opts.widths, [...FULL_WIDTHS]);
  assert.deepEqual([...FULL_WIDTHS], [390, 768, 1023, 1024, 1280, 1440, 1920]);
  assert.deepEqual([...PRUNE_WIDTHS], [390, 768, 1440]);
  assert.deepEqual(opts.measure, []);
  assert.equal(opts.only, null);
  // …keep the existing out / allow / prune / settle / theme assertions as left by V277-7
});
```

In the `CHECKS are …` test, append `'primary-top'` to the pinned array as left by v277 R3 and add
`(v278)` to its title. Then add:

```js
test('parseArgs: --measure takes a comma list of known measures', () => {
  assert.deepEqual(parseArgs(['--measure', 'primary-top,chrome']).measure, ['primary-top', 'chrome']);
  assert.deepEqual([...MEASURES], ['primary-top', 'chrome']);
  assert.throws(() => parseArgs(['--measure', 'primary-top,height']), /unknown measure height/);
  assert.throws(() => parseArgs(['--measure']), /incomplete flag --measure/);
});

test('parseArgs: --only names one route path, with or without its leading slash', () => {
  assert.equal(parseArgs(['--only', '/trades']).only, '/trades');
  assert.equal(parseArgs(['--only', 'trades/:id']).only, '/trades/:id');
  assert.throws(() => parseArgs(['--only', '/nowhere']), /unknown route \/nowhere/);
});

test('routesFor --only keeps that path and its tab variants, nothing else', () => {
  const visited = routesFor('admin', { only: '/trades/:id' }).map(routeOf);
  assert.deepEqual(visited, ROUTES.map(routeOf).filter((route) => routePathOf(route) === '/trades/:id'));
  assert.ok(visited.length >= 2);
  assert.deepEqual([...visitedKeys('admin', { only: '/risk' })], ['/risk']);
  assert.equal(routesFor('admin').length, routesFor('admin', { only: null }).length);
});

test('deriveBudget keeps the spec budget unless the bar or tape is more than 8px off', () => {
  assert.deepEqual(SPEC_PRIMARY_TOP_BUDGET, { plain: 176, figures: 248, dashboard: 280 });
  assert.deepEqual(ASSUMED_CHROME, { bar: 48, tape: 32 });
  assert.equal(CHROME_TOLERANCE_PX, 8);
  assert.deepEqual(deriveBudget({ bar: 48, tape: 32 }), { plain: 176, figures: 248, dashboard: 280 });
  assert.deepEqual(deriveBudget({ bar: 56, tape: 24 }), { plain: 176, figures: 248, dashboard: 280 });
  assert.deepEqual(deriveBudget({ bar: 57, tape: 32 }), { plain: 185, figures: 257, dashboard: 289 });
  assert.deepEqual(deriveBudget({ bar: 48, tape: 44 }), { plain: 176, figures: 248, dashboard: 292 });
  assert.deepEqual(deriveBudget({ bar: 38, tape: 20 }), { plain: 166, figures: 238, dashboard: 258 });
});

test('the budget in force is the one derived from the measured chrome', () => {
  assert.deepEqual(PRIMARY_TOP_BUDGET, deriveBudget(MEASURED_CHROME));
  assert.equal(PRIMARY_TOP_SELECTOR, 'sb-page > .primary > :first-child');
  assert.deepEqual(CHROME_SELECTORS, { bar: '.topbar', tape: 'sb-tape' });
});

test('primaryTopProblem: the 1440 budget by page kind, the Dashboard first', () => {
  const at = (over) => primaryTopProblem({ route: '/trades', width: BUDGET_WIDTH, height: 900, top: 100, hasFigures: false, ...over });
  const { plain, figures, dashboard } = PRIMARY_TOP_BUDGET;
  assert.equal(at({ top: plain }), null);
  assert.match(at({ top: plain + 1 }), new RegExp(`starts at ${plain + 1}px, budget ${plain}px \\(plain\\)`));
  assert.equal(at({ top: figures, hasFigures: true }), null);
  assert.match(at({ top: figures + 1, hasFigures: true }), /\(figures\)/);
  assert.equal(at({ route: '/dashboard', top: dashboard, hasFigures: true }), null);
  assert.match(at({ route: '/dashboard', top: dashboard + 1, hasFigures: false }), /\(dashboard\)/);
  assert.match(at({ route: '/trades/:id?tab=journal', top: plain + 0.6 }), new RegExp(`starts at ${plain + 1}px, budget ${plain}px`));
});

test('primaryTopProblem: on a phone the block starts within the first 60% of 390x844', () => {
  assert.equal(PHONE_VIEWPORT_HEIGHT, 844);
  assert.equal(PHONE_PRIMARY_TOP_FRACTION, 0.6);
  const phone = (top) => primaryTopProblem({ route: '/trades', width: 390, height: PHONE_VIEWPORT_HEIGHT, top, hasFigures: true });
  assert.equal(phone(506), null);
  assert.match(phone(507), /starts at 507px, past 60% of the 844px viewport \(506px\)/);
});

test('primaryTopProblem: other widths and pages without a primary block are not judged', () => {
  for (const width of [768, 1023, 1024, 1280, 1920]) {
    assert.equal(primaryTopProblem({ route: '/trades', width, height: 900, top: 900, hasFigures: false }), null, String(width));
  }
  assert.equal(primaryTopProblem({ route: '/trades', width: 1440, height: 900, top: null, hasFigures: false }), null);
});

test('the audit wires primary-top and chrome only when asked', () => {
  const source = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  assert.match(source, /opts\.measure\.includes\('primary-top'\)/);
  assert.match(source, /opts\.measure\.includes\('chrome'\)/);
  assert.match(source, /primaryTopProblem\(/);
  assert.match(source, /PRUNE_WIDTHS\.every/);
});
```

- [ ] **Step 3: Run them to see them fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — the new names are not exported (`SyntaxError: … does not provide an export named …`).

- [ ] **Step 4: Implement the library half in `frontend/scripts/layout-audit-lib.mjs`**

- `FULL_WIDTHS` becomes the seven widths; add `PRUNE_WIDTHS` beside it with a one-line comment
  ("`--prune` judges the allow-list at the three device classes; the extra widths are boundaries").
- Append `'primary-top'` to `CHECKS` (so `validateAllow`, `countByCheck` and the report know it).
- `DEFAULTS` gains nothing; `parseArgs` starts from
  `{ ...DEFAULTS, widths: [...FULL_WIDTHS], open: [], measure: [], only: null }`.
- `FLAGS['--measure']`: split on `,`, throw `unknown measure <name>` for a name not in `MEASURES`.
  `FLAGS['--only']`: prefix `/` when missing; throw `unknown route <path>` when no `ROUTES` entry has
  `routePathOf(routeOf(entry)) === path`.
- `routesFor(session, { midTransition = false, only = null } = {})` also drops entries whose
  `routePathOf(routeOf(entry))` is not `only` when `only` is set; `visitedKeys(session, opts = {})`
  passes `opts` through. `AUDIT_KEYS` and `profileMenuRoute` keep calling `routesFor(session)`.
- The budget block, with the doc comment citing spec v278 §1.1 and §4:

```js
export const SPEC_PRIMARY_TOP_BUDGET = Object.freeze({ plain: 176, figures: 248, dashboard: 280 });
export const ASSUMED_CHROME = Object.freeze({ bar: 48, tape: 32 });
export const CHROME_TOLERANCE_PX = 8;
/** Measured by V278-2 at 1440x900 on /dashboard (`--measure chrome`), after v277 release 3. */
export const MEASURED_CHROME = Object.freeze({ bar: 48, tape: 32 });

/** A measured height more than 8px off the assumed one moves the budgets by the difference:
 *  the bar moves all three, the tape only the Dashboard's (index Handoff 12). */
export function deriveBudget({ bar, tape }) {
  const shift = (measured, assumed) => (Math.abs(measured - assumed) > CHROME_TOLERANCE_PX ? measured - assumed : 0);
  const b = shift(bar, ASSUMED_CHROME.bar);
  const t = shift(tape, ASSUMED_CHROME.tape);
  const spec = SPEC_PRIMARY_TOP_BUDGET;
  return { plain: spec.plain + b, figures: spec.figures + b, dashboard: spec.dashboard + b + t };
}
export const PRIMARY_TOP_BUDGET = Object.freeze(deriveBudget(MEASURED_CHROME));
```

- `primaryTopProblem({ route, width, height, top, hasFigures })`: `null` when `top` is `null`.
  Below 640: limit `Math.floor(PHONE_PRIMARY_TOP_FRACTION * height)`; over it returns
  `` `primary block starts at ${Math.round(top)}px, past 60% of the ${height}px viewport (${limit}px)` ``.
  At exactly `BUDGET_WIDTH`: kind `'dashboard'` when `routePathOf(route) === '/dashboard'`, else
  `'figures'` when `hasFigures`, else `'plain'`; over `PRIMARY_TOP_BUDGET[kind]` returns
  `` `primary block starts at ${Math.round(top)}px, budget ${limit}px (${kind})` ``. Any other width: `null`.
  Compare the rounded top against the limit.

- [ ] **Step 5: Run the library tests**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: every test passes except `the audit wires primary-top and chrome only when asked`.

- [ ] **Step 6: Wire the CLI in `frontend/scripts/layout-audit.mjs`**

- Import the new names. In `setUp`, the prune guard reads `PRUNE_WIDTHS.every((w) => opts.widths.includes(w))`
  and its message names `PRUNE_WIDTHS`; add `if (opts.prune && opts.only) throw new CannotRun('--prune needs every route (drop --only)')`.
- In-page measurers (self-contained, no closures, like `measureProfileMenu`):

```js
/** Runs inside the page: where [page-primary]'s block starts, and whether a figure row is drawn. */
function measurePrimaryTop(selector) {
  const block = document.querySelector(selector);
  const kpis = document.querySelector('sb-page > .kpis')?.getBoundingClientRect();
  return { top: block ? block.getBoundingClientRect().top : null, hasFigures: Boolean(kpis && kpis.height > 0) };
}

/** Runs inside the page: the bar's and the tape's rendered heights (0 when absent). */
function measureChrome({ bar, tape }) {
  const height = (selector) => document.querySelector(selector)?.getBoundingClientRect().height ?? 0;
  return { bar: Math.round(height(bar)), tape: Math.round(height(tape)) };
}
```

- `async function primaryTopFindings(page, route, width)`: evaluate `measurePrimaryTop` with
  `PRIMARY_TOP_SELECTOR`; `height` is `PHONE_VIEWPORT_HEIGHT` below 640, else `900`; log
  `` `${route} @${width}: primary top ${facts.top === null ? 'none' : Math.round(facts.top) + 'px'}` `` to stderr;
  return `[]` or one finding `{ check: 'primary-top', selector: PRIMARY_TOP_SELECTOR, text: '', detail: problem }`.
- In `auditFrozen`, right after `raw` is measured and **before** `screenshot()` (which resizes the
  viewport): `const tops = opts.measure.includes('primary-top') ? await primaryTopFindings(page, route, width) : [];`
  and add `...tops` to `found` after `...raw`.
- `async function auditChrome(opts)`: in `withContext(1440, opts, …)`, `requireSession`, then
  `gotoReady(page, `${opts.base}/dashboard`, 'chrome @1440')`, wait `opts.settle`, evaluate
  `measureChrome` with `CHROME_SELECTORS`; print
  `` `chrome @1440: bar ${c.bar}px, tape ${c.tape}px -> budget ${JSON.stringify(deriveBudget(c))}, in force ${JSON.stringify(PRIMARY_TOP_BUDGET)}` ``
  to stdout and return `c`.
- In `main`, after `mkdirSync`: `const chrome = opts.measure.includes('chrome') ? await auditChrome(opts) : null;`
  and add `chrome` to the object written to `audit.json`. Pass `opts` (which carries `only`) to
  `visitedKeys(opts.session, opts)`.

- [ ] **Step 7: Run the tool tests**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, 0 failed.

- [ ] **Step 8: Measure the chrome and settle the budget**

Local instance up as in V278-1 Step 5, signed in. Run:

```bash
node frontend/scripts/layout-audit.mjs --only /dashboard --widths 1440 --measure chrome,primary-top --theme desk
```

Expected: a `chrome @1440: bar …px, tape …px -> budget {…}, in force {…}` line, then the audit
summary. Write the measured `bar` and `tape` into `MEASURED_CHROME` (keep the comment, add the date
and "v277 R3"). When `deriveBudget` of them differs from the spec numbers, add a second comment line
naming the new budget, and say so in the report: every later task reads `PRIMARY_TOP_BUDGET`, never
the spec's numbers. The `primary-top` finding on `/dashboard` (if any) is expected until V278-11; it
is not allow-listed.

Re-run `node --test frontend/scripts/layout-audit-lib.test.mjs` — expected: PASS (the pinned
`deriveBudget` cases do not depend on the measurement).

- [ ] **Step 9: Three widths, unchanged behaviour without measures**

```bash
node frontend/scripts/layout-audit.mjs --only /risk --widths 390,768,1440 --theme desk
```

Expected: exit 0 or the same findings `main` had for `/risk` before this task (no new check fires
without `--measure`); `audit.json` carries `"chrome": null`.

- [ ] **Step 10: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(v278): layout audit at seven widths with --only and the primary-top budget"
```

### Task V278-3: `sb-overflow-menu` — the `⋯` menu button

**Model:** sonnet — one new presentational component on the WAI-ARIA menu-button pattern, with a pure filter function and a jsdom keyboard spec; the profile menu is the in-repo precedent.

**Files:**
- Create: `frontend/src/app/ui/overflow-menu.ts`
- Create: `frontend/src/app/ui/overflow-menu.component.scss`
- Create: `frontend/src/app/ui/overflow-menu.spec.ts`

**Interfaces:**
- Consumes (all exist on `main`): `SessionStore.isAdmin` (`stores/session.store.ts:113`, false for a viewer and for an authenticated session whose `role` is `null`); `PageMemoryService.served: Signal<ServedMark | null>` and `asOfText(mark)` (`ui/as-of-mark.ts:15`); `PageLoader.retry()`; `ViewportService.isPhone` (`ui/breakpoints.ts:55`); `Icon` with name `'more'` (`ui/icon.ts:113`); the `touch` mixin (`styles/_breakpoints.scss:13`, `(pointer: coarse), (max-width: 1023px)`).
- Produces, exported from `frontend/src/app/ui/overflow-menu.ts`:
  - `export interface OverflowItem { id: string; label: string; destructive?: boolean; adminOnly?: boolean; disabled?: boolean }`
  - `export function visibleItems(items: readonly OverflowItem[], isAdmin: boolean): OverflowItem[]` — drops `adminOnly` rows unless `isAdmin`; non-destructive rows first, destructive rows last, each group in input order.
  - `OverflowMenu`, selector `sb-overflow-menu`: `owner = input<string | null>(null)`, `items = input.required<readonly OverflowItem[]>()`, `asOf = input(false)`, `picked = output<string>()`; host class `as-of-menu` while `asOf()` is true (V278-4's phone rule keys on it).
  - DOM contract later tasks and the audit read: trigger `button.trigger` (`aria-haspopup="menu"`, `aria-expanded`, `aria-controls`, `aria-label`); `div.menu[role=menu]`; rows `button.item[role=menuitem][data-id=<id>]`, `.item.destructive`; `div.sep[role=separator]` before the first destructive row when a non-destructive row precedes it; phone as-of line `p.as-of-line`.

Behaviour, from spec §1.1, §1.5, §1.6 and index Handoff 8: the trigger is not drawn when no row is
left for this session; the accessible name is "More actions for <owner>" or, with no owner, "More
page actions"; the menu follows the WAI-ARIA menu button pattern (Enter/Space/click open on the first
row, ArrowDown opens on the first, ArrowUp on the last; inside: ArrowDown/ArrowUp wrap, Home, End;
Escape closes and returns focus to the trigger; Tab closes and lets focus move on; a click outside
closes). A disabled row stays focusable (`aria-disabled="true"`) and picks nothing. With `asOf` set
and on a phone (below 640) while the page is served from memory, the first line of the menu is the
as-of text, the trigger is drawn even with no row, and a failed refresh adds a "Retry" row that calls
`PageLoader.retry()` (it is not emitted through `picked`). Panel menus never set `asOf`. The component
adds no confirm: a destructive row only emits its id, and the owner opens its existing
`sb-confirm-dialog` exactly as its old button did.

- [ ] **Step 1: Write the failing spec**

`frontend/src/app/ui/overflow-menu.spec.ts` — Vitest, zoneless, `TestBed`; session through
`patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'u', role })`
(`patchState` from `@ngrx/signals`, `unprotected` from `@ngrx/signals/testing`, as `watchlist.spec.ts` does);
viewport as `{ provide: ViewportService, useValue: { isPhone: phone } }` with `const phone = signal(false)`;
`PageLoader` as `{ provide: PageLoader, useValue: { retry: vi.fn() } }`.

```ts
const ITEMS: readonly OverflowItem[] = [
  { id: 'close-open', label: 'Close open trades', destructive: true, adminOnly: true },
  { id: 'export', label: 'Export CSV' },
  { id: 'refresh', label: 'Refresh market', adminOnly: true },
  { id: 'help', label: 'Help', disabled: true },
];

@Component({
  imports: [OverflowMenu],
  template: `<button type="button" class="outside">x</button>
    <sb-overflow-menu [owner]="owner()" [items]="items()" [asOf]="asOf()" (picked)="picked.push($event)" />`,
})
class Host {
  readonly owner = signal<string | null>('Open positions');
  readonly items = signal<readonly OverflowItem[]>(ITEMS);
  readonly asOf = signal(false);
  readonly picked: string[] = [];
}
```

Helpers: `render(role: Role | null = 'admin')` signs in, creates `Host`, `detectChanges` + `whenStable`
and returns `{ fixture, el }`; `trigger(el)` is `el.querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger')`;
`rows(el)` maps `[role=menuitem]` to `data-id`; `key(target, name)` dispatches
`new KeyboardEvent('keydown', { key: name, bubbles: true })` then `fixture.detectChanges()`.

Tests (names and assertions):

```ts
describe('visibleItems (v278 §1.6)', () => {
  it('keeps every row for an admin, destructive rows last, order kept otherwise', () => {
    expect(visibleItems(ITEMS, true).map((i) => i.id)).toEqual(['export', 'refresh', 'help', 'close-open']);
  });
  it('drops admin-only rows for a viewer', () => {
    expect(visibleItems(ITEMS, false).map((i) => i.id)).toEqual(['export', 'help']);
  });
  it('keeps two destructive rows in their input order', () => {
    const two = [{ id: 'b', label: 'B', destructive: true }, { id: 'a', label: 'A' }, { id: 'c', label: 'C', destructive: true }];
    expect(visibleItems(two, true).map((i) => i.id)).toEqual(['a', 'b', 'c']);
  });
  it('returns nothing for nothing', () => expect(visibleItems([], true)).toEqual([]));
});
```

Component tests:

1. `names its owner and is closed at rest` — `aria-label` is `More actions for Open positions`,
   `aria-haspopup="menu"`, `aria-expanded="false"`, no `[role=menu]`; after
   `fixture.componentInstance.owner.set(null)` the label is `More page actions`.
2. `opens on click with focus on the first row, separator before the destructive one` — click;
   `aria-expanded="true"`, `aria-controls` equals the menu's `id`; `rows(el)` is
   `['export', 'refresh', 'help', 'close-open']`; `document.activeElement` is the `export` row; the
   element before the `close-open` row is `div.sep[role=separator]`; `close-open` has class `destructive`.
3. `draws nothing for a viewer with only admin rows` — items `[ITEMS[0], ITEMS[2]]`, `render('viewer')`:
   `trigger(el)` is `null`. Same with `render(null)` (authenticated, missing role).
4. `moves with the arrows, wrapping, and jumps with Home and End` — open; ArrowUp from `export`
   focuses `close-open`; ArrowDown from `close-open` focuses `export`; End → `close-open`; Home → `export`;
   ArrowDown → `refresh`.
5. `opens from the keyboard on the first or the last row` — ArrowDown on the trigger opens with focus
   on `export`; Escape; ArrowUp on the trigger opens with focus on `close-open`.
6. `closes on Escape and gives focus back to the trigger` — open, Escape on the focused row: no
   `[role=menu]`, `aria-expanded="false"`, `document.activeElement === trigger(el)`.
7. `Escape while closed leaves focus where it is` — focus `.outside`, dispatch Escape on `document`:
   `document.activeElement` is still `.outside`.
8. `emits the picked id, closes and returns focus` — open, click `[data-id=export]`:
   `picked` is `['export']`, menu gone, focus on the trigger.
9. `a disabled row is focusable and picks nothing` — `[data-id=help]` has `aria-disabled="true"`, no
   `disabled` attribute; clicking it leaves `picked` empty and the menu open.
10. `closes on a click outside` — open, `el.querySelector('.outside').click()`: menu gone.
11. `Tab closes without pulling focus back` — open, Tab on the focused row: menu gone,
    `document.activeElement` is not the trigger.
12. `puts the as-of line first on a phone, for the page menu only` — `phone.set(true)`, `asOf.set(true)`,
    `items.set([])`, `TestBed.inject(PageMemoryService).showServed('/trades', Date.parse('2026-11-26T14:07:00Z'))`:
    the trigger is drawn, the host has class `as-of-menu`; open: the menu's first child is
    `p.as-of-line` whose text contains `as of` and `updating`. With `phone.set(false)` the trigger is gone
    (no row, no phone line). With `asOf.set(false)` on a phone and `ITEMS`, no `p.as-of-line` is drawn.
13. `offers Retry on a phone after a failed refresh` — as test 12, then
    `settleServed('/trades', false)`; open: a `[role=menuitem].retry` row with text `Retry`; clicking it
    calls the `PageLoader` fake's `retry` once and `picked` stays empty.
14. `is a 44px target on touch` — `const css = componentCss('app/ui/overflow-menu.ts')`;
    `expect(css).toMatch(/@media \(pointer: coarse\), \(max-width: 1023px\) \{[^}]*\.trigger \{[^}]*min-width: 44px;[^}]*min-height: 44px;/)`.

- [ ] **Step 2: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/overflow-menu.spec.ts`
Expected: FAIL — `Cannot find module './overflow-menu'`.

- [ ] **Step 3: Implement `frontend/src/app/ui/overflow-menu.ts`**

A doc comment citing spec v278 §1.1 (one visible button, every other page action a `⋯` row), §1.5
(phone as-of line) and §1.6 (viewers), and saying the server stays the guard. `OnPush`, imports
`[Icon]`, `styleUrl: './overflow-menu.component.scss'`, host
`{ '[class.as-of-menu]': 'asOf()', '(document:click)': 'onDocumentClick($event)', '(document:keydown.escape)': 'close()' }`.
A module counter gives each instance `menuId = \`sb-overflow-${n}\``. Template (exact attributes; the
class body follows from the tests):

```html
@if (drawn()) {
  <button type="button" class="trigger sb-hit" aria-haspopup="menu"
          [attr.aria-expanded]="open()" [attr.aria-controls]="menuId" [attr.aria-label]="label()"
          (click)="toggle($event)" (keydown)="onTriggerKey($event)">
    <sb-icon name="more" [size]="20" aria-hidden="true" />
  </button>
  @if (open()) {
    <div class="menu elev-overlay" role="menu" [id]="menuId" [attr.aria-label]="label()" (keydown)="onMenuKey($event)">
      @if (showAsOf()) {
        <p class="as-of-line" role="none">{{ asOfLine() }}</p>
        @if (failed()) {
          <button type="button" role="menuitem" class="item retry" tabindex="-1" (click)="retry()">Retry</button>
        }
      }
      @for (item of rows(); track item.id; let i = $index) {
        @if (i === separatorAt()) { <div class="sep" role="separator"></div> }
        <button type="button" role="menuitem" class="item" tabindex="-1"
                [class.destructive]="item.destructive" [attr.data-id]="item.id"
                [attr.aria-disabled]="item.disabled ? 'true' : null" (click)="pick(item)">{{ item.label }}</button>
      }
    </div>
  }
}
```

Members: `rows = computed(() => visibleItems(this.items(), this.session.isAdmin()))`;
`showAsOf = computed(() => this.asOf() && this.viewport.isPhone() && this.memory.served() !== null)`;
`failed` from `served()?.status === 'failed'`; `asOfLine` from `asOfText(served)`;
`drawn = computed(() => this.rows().length > 0 || this.showAsOf())`;
`separatorAt = computed(…)` — index of the first destructive row when it is greater than 0, else `-1`;
`label` per the Interfaces block; `open = signal(false)`. Focus moves with `afterNextRender` (inject
`Injector`) once the menu exists: `[role=menuitem]` rows of the host, by index (first, last, or the
current one ±1 modulo the count). `pick(item)`: a disabled row returns; otherwise close, focus the
trigger, `picked.emit(item.id)`. `close()` is a no-op when closed (test 7). `onDocumentClick` closes
when the target is outside the host. Tab inside the menu sets `open` false without focusing.
Keep every method under complexity 15: a `Record<string, (rows: HTMLElement[], at: number) => number>`
table for the arrow/Home/End moves.

- [ ] **Step 4: Style it in `frontend/src/app/ui/overflow-menu.component.scss`**

`@use 'sb' as *;` — `:host { position: relative; display: inline-flex; }`; `.trigger` a borderless
icon button in the panel-head tokens (`color: var(--text-secondary)`, hover `var(--text)`), 32px square
on a fine pointer and `@include touch { .trigger { min-width: 44px; min-height: 44px; } }`;
`.menu` `position: absolute; top: calc(100% + var(--space-4)); right: 0; z-index: 20;` (the profile
menu's layer), `min-width: 200px; max-width: min(320px, calc(100vw - 16px));`, column flex,
`padding: var(--space-4)`; `.item` full-width left-aligned rows, `min-height: 32px`, 44px under
`@include touch`, `font-size: var(--text-body)`; `.item.destructive { color: var(--neg); }`;
`.item[aria-disabled='true'] { color: var(--text-muted); cursor: default; }`;
`.sep { border-top: 1px solid var(--border); margin: var(--space-4) 0; }`;
`.as-of-line { margin: 0; padding: var(--space-4) var(--space-6); color: var(--text-muted); font-size: var(--text-chip); }`.
Use only tokens that exist after v277 R1 (`git grep -n -- "--border:" frontend/src/styles/_tokens.scss`
before using `--border`; fall back to the token the profile menu's separators use). No motion of its own.

- [ ] **Step 5: Run the spec to see it pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/overflow-menu.spec.ts`
Expected: PASS, 18 tests, 0 failed.

- [ ] **Step 6: Neighbour gates**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/headings.spec.ts`
and the same for `src/app/ui/scss-rules.spec.ts`.
Expected: PASS (the new SCSS uses tokens and the shared mixins only).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/overflow-menu.ts frontend/src/app/ui/overflow-menu.component.scss frontend/src/app/ui/overflow-menu.spec.ts
git commit -m "feat(v278): sb-overflow-menu, the one menu button for page and panel actions"
```

### Task V278-4: `sb-page` frame — toolbar row, `[page-toolbar]`, 12-column grid, `wide`, aside layout

**Model:** sonnet — a template and SCSS rewrite of one shared component against an exact slot contract, with compiled-CSS assertions and a mechanical selector update in four neighbour specs.

**Files:**
- Modify: `frontend/src/app/ui/page.ts` (doc comment, template, `secondaryFromTablet` deleted, `layout` input, host class)
- Modify: `frontend/src/app/ui/page.component.scss` (rewritten)
- Modify: `frontend/src/app/ui/page.spec.ts`
- Modify: `frontend/src/styles.scss` (`.sb-grid-12`, `.sb-span-4|6|8|12`, `.sb-prose`)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` (`<sb-page [secondaryFromTablet]="true">` → `<sb-page>`, nothing else)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`, `frontend/src/app/workspaces/risk/risk.spec.ts`, `frontend/src/app/workspaces/system/system.spec.ts`, `frontend/src/app/workspaces/gallery/gallery.spec.ts` (selector `header.bar` → toolbar selectors only; no assertion changes)
- Modify: `frontend/src/app/ui/headings.spec.ts` (only if its `['app/ui/page.component.scss', '.title']` row survived v277 R3)

**Interfaces:**
- Consumes: v277 A1 (no `<h1>`, no description in `sb-page`) and A2 (route focus lands on the bar's `<h1>`); `--section-gap` (V277-13); `AsOfMark` (`sb-as-of-mark`); `OverflowMenu` host class `as-of-menu` (V278-3); breakpoint mixins `phone`, `desktop-up`, `wide` (`styles/_breakpoints.scss`).
- Produces:
  - `sb-page` children, in order: `div.toolbar`, `div.scope.slot`, `div.kpis.slot`, `div.primary.slot`, `div.secondary.slot`, then unslotted content. Inside `.toolbar`: `div.toolbar-left.slot` (`[page-toolbar]`) and `div.toolbar-right` holding `sb-as-of-mark` then `div.actions.slot` (`[page-actions]`).
  - **Phone rule V278-5 builds on:** below 640, `.toolbar-left` is the toolbar's second row (`order: 2; flex: 1 0 100%`), one strip that never wraps (`flex-wrap: nowrap`) and scrolls sideways itself (`overflow-x: auto`), so section tabs and a page's own view switch (index Handoff 7) share it as ONE scrolling strip; its fade sits at the strip's cut (right) edge. V278-5 adds only the fade on the section-tabs track.
  - `export type PageLayout = 'stack' | 'aside'`; `Page.layout = input<PageLayout>('stack')`; host class `layout-aside` (from 1440: primary spans 8 columns, secondary is one stack in the other 4).
  - A `[page-secondary]` element with the plain attribute `wide` spans all 12 columns from 1024; every other secondary child spans 6.
  - Global classes (in `styles.scss`): `.sb-grid-12` (one column below 1024, 12 columns from 1024, gap `--section-gap`), `.sb-span-4`, `.sb-span-6`, `.sb-span-8`, `.sb-span-12` (from 1024), `.sb-prose` (`max-width: 72ch`). Consumed by V278-11, V278-14, V278-21..24, V278-28..33.
  - The page's own `⋯`: a page puts `<sb-overflow-menu page-actions [asOf]="true" … />` (owner `null`) inside its one `[page-actions]` element; V278-5 and every page task follow that shape.

Spec §1.1/§1.3/§1.5: the toolbar is one 40px row (left: tabs or view switch; right: as-of mark, at most
one visible button, `⋯`), not drawn when it has nothing to show; on a phone it wraps to two rows, the
left side becoming a sideways-scrolling second row with a fade, and the as-of mark leaves the row
when the page's `⋯` carries it (`as-of-menu`). Old slot names stay; nothing is renamed.

- [ ] **Step 1: Gate**

```bash
git grep -n "<h1" frontend/src/app/ui/page.ts                      # A1: empty
git grep -n "workspace h1" frontend/src/app/shell/route-focus.ts    # A2: empty
git grep -n -- "--section-gap" frontend/src/styles/_tokens.scss     # V277-13: non-empty
git grep -n "secondaryFromTablet" frontend/src/app                  # page.ts and dashboard.ts only
git grep -ln "header\.bar" -- 'frontend/src/app/**/*.spec.ts'      # the specs to move to the toolbar selectors
```

Expected: as commented. Read `page.ts`, `page.component.scss` and `page.spec.ts` as left by v277 R3
before editing; R3 removed the `<h1>` and description, and may have left `header.bar` holding only
`sb-as-of-mark` and the actions. A hit in the last grep outside the four specs listed under **Files**
is moved the same way and named in the report.

- [ ] **Step 2: Rewrite `frontend/src/app/ui/page.spec.ts` to the v278 frame (failing)**

Keep the file's hosts, `render()` and `pageCss`; import `globalCss` beside `componentCss`.
`EverySlot` gains a first child `<nav page-toolbar class="probe-toolbar">Tabs</nav>`; add hosts
`@Component({ imports: [Page], template: '<sb-page layout="aside"><div page-primary>P</div><div page-secondary>S</div></sb-page>' }) class Aside {}`
and `@Component({ imports: [Page], template: '<sb-page><div page-primary>P</div><div page-secondary wide>W</div><div page-secondary>A</div></sb-page>' }) class Wide {}`.
Delete every test about the `<h1>`, the description, the header baseline and the
`secondaryFromTablet` opt-in that R3 left. Tests after the rewrite:

```ts
it('projects each slot into its own region, toolbar first (v278 §1.1)', async () => {
  const { el } = await render(EverySlot);
  const page = el.querySelector('sb-page')!;
  expect([...page.children].map((child) => child.classList[0])).toEqual(['toolbar', 'scope', 'kpis', 'primary', 'secondary']);
  expect(page.querySelector('.toolbar > .toolbar-left > .probe-toolbar')).not.toBeNull();
  const right = page.querySelector('.toolbar > .toolbar-right')!;
  expect([...right.children].map((child) => child.tagName.toLowerCase())).toEqual(['sb-as-of-mark', 'div']);
  expect(right.lastElementChild!.classList).toContain('actions');
  expect(right.querySelector('.actions > .probe-action')).not.toBeNull();
  expect(page.querySelector('.scope > .probe-scope')).not.toBeNull();
  expect(page.querySelector('.kpis > .probe-kpis')).not.toBeNull();
  expect(page.querySelector('.primary > .probe-primary')).not.toBeNull();
  expect(page.querySelectorAll('.secondary > .probe-secondary')).toHaveLength(2);
});

it('takes no space for an empty slot, the toolbar sides included', async () => {
  const { el } = await render(PrimaryOnly);
  const page = el.querySelector('sb-page')!;
  for (const name of ['toolbar-left', 'actions', 'scope', 'kpis', 'secondary']) {
    expect(page.querySelector(`.${name}`)!.matches(':empty'), name).toBe(true);
  }
  expect(ruleBody(pageCss, '.slot:empty')).toBe('display: none;');
});

it('draws no toolbar when it has no tab, no action and no as-of words', () => {
  expect(pageCss).toMatch(/:host ::ng-deep \.toolbar:not\(:has\(\.toolbar-left > \*, \.actions > \*, \.as-of-text\)\) \{\s*display: none;\s*\}/);
});

it('lays the toolbar out as one 40px row, left side then right side', () => {
  expect(ruleBody(pageCss, '.toolbar')).toContain('min-height: 40px;');
  expect(ruleBody(pageCss, '.toolbar')).toContain('justify-content: space-between;');
  expect(ruleBody(pageCss, '.toolbar-right')).toContain('margin-left: auto;');
});

it('on a phone, makes the left side one unwrapped, sideways-scrolling second row with a fade (§1.5, Handoff 7)', () => {
  const phone = pageCss.match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)![1];
  expect(phone).toMatch(/\.toolbar \{\s*flex-wrap: wrap;/);
  const left = phone.match(/\.toolbar-left \{([^}]*)\}/)![1];
  for (const decl of ['order: 2;', 'flex: 1 0 100%;', 'flex-wrap: nowrap;', 'overflow-x: auto;', 'mask-image: linear-gradient(to right']) {
    expect(left, decl).toContain(decl);
  }
});

it("hands the as-of mark to the page's menu on a phone (§1.5, index Handoff 8)", () => {
  const phone = pageCss.match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)![1];
  expect(phone).toMatch(/:host ::ng-deep \.toolbar-right:has\(sb-overflow-menu\.as-of-menu\) > sb-as-of-mark \{\s*display: none;/);
});

it('stacks secondary panels below 1024 and puts them on 12 columns from 1024: two of 6, wide spans 12 (§1.3)', async () => {
  expect(pageCss).toMatch(/\.secondary \{[^}]*grid-template-columns: minmax\(0, 1fr\);[^}]*gap: var\(--section-gap\);/);
  expect(pageCss).toMatch(/@media \(min-width: 1024px\) \{\s*\.secondary \{\s*grid-template-columns: repeat\(12, minmax\(0, 1fr\)\);\s*\}\s*:host ::ng-deep \.secondary > \* \{\s*grid-column: span 6;\s*\}\s*:host ::ng-deep \.secondary > \[wide\] \{\s*grid-column: 1 \/ -1;\s*\}/);
  const { el } = await render(Wide);
  expect(el.querySelector('.secondary > [wide]')!.textContent).toBe('W');
});

it('puts primary beside a 4-column secondary stack from 1440 in the aside layout', async () => {
  expect(pageCss).toMatch(/@media \(min-width: 1440px\) \{[^@]*:host\(\.layout-aside\) > \.primary \{\s*grid-column: 1 \/ span 8;/);
  expect(pageCss).toMatch(/:host\(\.layout-aside\) > \.secondary \{\s*grid-column: 9 \/ span 4;\s*grid-template-columns: minmax\(0, 1fr\);/);
  expect(pageCss).toMatch(/:host\(\.layout-aside\) ::ng-deep \.secondary > \* \{\s*grid-column: auto;/);
  expect((await render(Aside)).el.querySelector('sb-page')!.classList).toContain('layout-aside');
  expect((await render(PrimaryOnly)).el.querySelector('sb-page')!.classList).not.toContain('layout-aside');
});

it('spaces its rows with the section gap', () => {
  expect(ruleBody(pageCss, ':host')).toContain('gap: var(--section-gap);');
});

it('has no secondaryFromTablet input and no tablet opt-in rule left', () => {
  const source = readFileSync(join(process.cwd(), 'src/app/ui/page.ts'), 'utf8');
  expect(source).not.toContain('secondaryFromTablet');
  expect(pageCss).not.toContain('secondary-tablet');
});
```

Rewrite, do not delete: the destructive-action test becomes
`"draws [page-actions] at the toolbar's right, and its confirm still opens"` with the selector
`sb-page .toolbar-right > .actions button.restart` (the rest unchanged); the as-of tests (v249, v269)
keep their assertions and read the mark at `.toolbar-right > sb-as-of-mark` and
`.toolbar-right .as-of-text`; their focus targets stay as left by v277 R3 (the bar's `<h1>`).
Keep `projects anything without a slot after the grid` and `paints no surface of its own` as they are.

Add a `describe('v278 global grid and prose classes', …)` using `globalCss()`:

```ts
it('gives pages a 12-column grid from 1024, spans, and a 72ch prose cap', () => {
  const css = globalCss();
  expect(ruleBody(css, '.sb-prose')).toBe('max-width: 72ch;');
  expect(css).toMatch(/\.sb-grid-12 \{\s*display: grid;\s*grid-template-columns: minmax\(0, 1fr\);\s*gap: var\(--section-gap\);/);
  expect(css).toMatch(/@media \(min-width: 1024px\) \{\s*\.sb-grid-12 \{\s*grid-template-columns: repeat\(12, minmax\(0, 1fr\)\);\s*\}/);
  for (const n of [4, 6, 8, 12]) expect(css).toMatch(new RegExp(`\\.sb-span-${n} \\{\\s*grid-column: span ${n};`));
});
```

- [ ] **Step 3: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/page.spec.ts`
Expected: FAIL — no `.toolbar` child or rules, no `.sb-prose`.

- [ ] **Step 4: Implement `frontend/src/app/ui/page.ts`**

Doc comment rewritten to spec v278 §1.1: the five rows (toolbar, filters = `[page-scope]`, figures =
`[page-kpis]`, `[page-primary]`, `[page-secondary]`); the toolbar's left is `[page-toolbar]` (tabs or
the page's view switch, never two tab rows; on a phone one scrolling strip on row 2), its right the
as-of mark then `[page-actions]` with **at most one visible button and the page's `sb-overflow-menu`**;
destructive actions are never the visible one (the Risk killswitch is the one exception) and keep their
`sb-confirm-dialog`; bulk close and clear are menu rows only; `wide` on a secondary child spans 12
columns; `layout="aside"`; the slot rule (one element per slot carrying its attribute, conditionals
inside it) and "no surface of its own" kept. Remove the header-only-destructive wording and the
`secondaryFromTablet` input and host binding.

```ts
export type PageLayout = 'stack' | 'aside';
```

Host: `{ '[class.layout-aside]': "layout() === 'aside'" }`. Template:

```html
<div class="toolbar">
  <div class="toolbar-left slot"><ng-content select="[page-toolbar]" /></div>
  <div class="toolbar-right">
    <sb-as-of-mark />
    <div class="actions slot"><ng-content select="[page-actions]" /></div>
  </div>
</div>
<div class="scope slot"><ng-content select="[page-scope]" /></div>
<div class="kpis slot"><ng-content select="[page-kpis]" /></div>
<div class="primary slot"><ng-content select="[page-primary]" /></div>
<div class="secondary slot"><ng-content select="[page-secondary]" /></div>
<ng-content />
```

`readonly layout = input<PageLayout>('stack');`. Any `heading` / `description` inputs v277 R3 left in
place stay untouched (they feed `RouteTitleService` callers outside this task).

- [ ] **Step 5: Rewrite `frontend/src/app/ui/page.component.scss`**

```scss
@use 'sb' as *;

:host { display: flex; flex-direction: column; gap: var(--section-gap); min-width: 0; }
.slot:empty { display: none; }

/* v278 §1.1: one 40px row. Left: tabs or the view switch. Right: as-of, one button, the ⋯ menu. */
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-8) var(--space-14);
  min-height: 40px;
  min-width: 0;
}
.toolbar-left { display: flex; align-items: center; gap: var(--space-8); flex: 1 1 auto; min-width: 0; }
.toolbar-right { display: flex; align-items: center; gap: var(--space-8); flex: 0 0 auto; margin-left: auto; }
.actions { display: flex; align-items: center; gap: var(--space-8); }
/* Nothing to show (no tab, no action, no as-of words): the row is not drawn. */
:host ::ng-deep .toolbar:not(:has(.toolbar-left > *, .actions > *, .as-of-text)) { display: none; }

.scope, .kpis, .primary { min-width: 0; }
.secondary { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap); }

/* §1.5: two rows on a phone, never a sideways page scroll. Row 2 is the left side: section tabs and
   the page's view switch as ONE unwrapped strip that scrolls inside itself, faded at the cut edge. */
@include phone {
  .toolbar { flex-wrap: wrap; }
  .toolbar-left {
    order: 2;
    flex: 1 0 100%;
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
    mask-image: linear-gradient(to right, black calc(100% - var(--space-24)), transparent);
  }
  :host ::ng-deep .toolbar-right:has(sb-overflow-menu.as-of-menu) > sb-as-of-mark { display: none; }
}

/* §1.3: 12 columns from 1024; secondary panels two of 6, a `wide` one all 12. */
@include desktop-up {
  .secondary { grid-template-columns: repeat(12, minmax(0, 1fr)); }
  :host ::ng-deep .secondary > * { grid-column: span 6; }
  :host ::ng-deep .secondary > [wide] { grid-column: 1 / -1; }
}

/* layout="aside": from 1440, primary 8 columns, secondary one stack in the other 4. */
@include wide {
  :host(.layout-aside) { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); align-items: start; }
  :host(.layout-aside) > * { grid-column: 1 / -1; }
  :host(.layout-aside) > .primary { grid-column: 1 / span 8; }
  :host(.layout-aside) > .secondary { grid-column: 9 / span 4; grid-template-columns: minmax(0, 1fr); }
  :host(.layout-aside) ::ng-deep .secondary > * { grid-column: auto; }
}
```

The phone block must stay one `@include phone` block (the tests cut it out of the compiled CSS by its
`@media (max-width: 639px)` line). Projected children (`.secondary > *`, the `:has()` probes) are
reached through `:host ::ng-deep`, as `ui/layout.panel.component.scss:74` does. If the token
`--space-14` no longer exists after V277-13 (`git grep -n -- "--space-14:" frontend/src/styles/_tokens.scss`),
use the spacing token V277-13 put in its place for the toolbar's column gap, and say so in the report.

- [ ] **Step 6: Add the global classes to `frontend/src/styles.scss`**

After the `.sb-row` block, with a comment citing spec v278 §1.3 and why they are global (an `@media`
cannot read `var()`, and `workspace-consistency.spec.ts` flags a fixed `repeat(N` in a workspace):

```scss
.sb-grid-12 { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap); }
@include desktop-up {
  .sb-grid-12 { grid-template-columns: repeat(12, minmax(0, 1fr)); }
  .sb-span-4 { grid-column: span 4; }
  .sb-span-6 { grid-column: span 6; }
  .sb-span-8 { grid-column: span 8; }
  .sb-span-12 { grid-column: span 12; }
}
.sb-prose { max-width: 72ch; }
```

- [ ] **Step 7: Drop the dashboard binding and move the neighbour selectors**

In `frontend/src/app/workspaces/dashboard/dashboard.ts`, `<sb-page [secondaryFromTablet]="true">`
becomes `<sb-page>`. In the four neighbour specs, replace only the selector text:
`sb-page header.bar .actions` → `sb-page .toolbar-right > .actions`, and in `gallery.spec.ts`
`header.bar .heading .as-of` (or the form R3 left) → `.toolbar-right sb-as-of-mark .as-of`. In
`headings.spec.ts`, delete the `['app/ui/page.component.scss', '.title']` row if it is still there
(the rule is gone).

- [ ] **Step 8: Run the specs**

```bash
for s in ui/page ui/headings ui/scss-rules ui/spacing-contexts workspaces/workspace-consistency \
         workspaces/dashboard/dashboard workspaces/risk/risk workspaces/system/system workspaces/gallery/gallery; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/$s.spec.ts" || break
done
```

Expected: PASS, 0 failed. A dashboard, risk or system test that asserts the old header *position*
(not just its selector) is listed in V278-1's inventory for its page task; rewrite it here only if it
cannot pass with the new selector, and name it in the report.

- [ ] **Step 9: Three widths**

Local instance up (V278-1 Step 5), frontend rebuilt. For each of `/risk`, `/trades`, `/system`:
`node frontend/scripts/layout-audit.mjs --only <route> --widths 390,768,1024,1440 --theme desk`.
Expected: exit 0, or only findings `main` already had for that route (record any new one; a new
`overflow` at 390 means the toolbar did not wrap or the strip pushed the page sideways). Spot-check
the 390 shot of `/system`: its tabs sit on row 2 as one strip that scrolls inside itself, the actions
on row 1, no sideways page scroll.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/ui/page.ts frontend/src/app/ui/page.component.scss frontend/src/app/ui/page.spec.ts \
  frontend/src/styles.scss frontend/src/app/workspaces/dashboard/dashboard.ts \
  frontend/src/app/workspaces/dashboard/dashboard.spec.ts frontend/src/app/workspaces/risk/risk.spec.ts \
  frontend/src/app/workspaces/system/system.spec.ts frontend/src/app/workspaces/gallery/gallery.spec.ts \
  frontend/src/app/ui/headings.spec.ts
git commit -m "feat(v278): sb-page toolbar row, 12-column grid, wide panels and the aside layout"
```

