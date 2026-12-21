# v278 — Trading desk, page layouts — part 8: release-2 gate, Calendar, Calendar day, Risk

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§3 Calendar, Calendar day, Calendar (phone), Risk; §1.1, §1.2, §1.4, §1.5, §1.6, §4)

Global constraints, the **v277 assumptions** table (gate commands A1–A17), parallelisation and the
task ledger live in the index: [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md).
Release 2 starts only after release 1 (V278-1..V278-26) has merged. Every task here runs on the
release-2 worktree branch and leans on the frame built in parts 1 and 2 and on one slot added in part 5:
V278-3 `sb-overflow-menu`, V278-4 `sb-page` toolbar, grid classes and `wide`, V278-5 section tabs in the
toolbar (one phone strip and fade, owned by V278-4), V278-6 figure-row strip, V278-7 split pane from
1280, V278-16 the `[page-back]` slot. Wherever a step says "as left by v277 R2/R3", read the file on the
branch first: those releases had no plan when this part was written, so their exact text is not quoted.

Narrow runs used in this part (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Three widths: `node frontend/scripts/layout-audit.mjs --only <route path>` (V278-2's `--only`; widths 390, 768, 1440 plus those a task names; `--measure primary-top` for the budget)
- Screenshots: `python scripts/dev/ui_screenshot_diff.py capture --label <label> --replay-har [--only <route>]`

Author's calls in this part (the spec leaves them open; each is named again in its task's report):

1. **Where Average day and Longest hold go (spec §3 Calendar).** "Move to the day detail and the
   weekday panels" is read as both homes: on the month page they become one line under the
   *By weekday (month)* table (Average day in the metric on show, Longest hold with its ticker), shown
   under the same gate as the figures; on the Calendar day page they join *Month so far* (Average day in
   money and R). V278-28 exports the two pure helpers V278-29 reuses (`monthAverage`, `holdText`).
2. **Phone figures where the spec names none.** Calendar day: Total R, Total P&L, Win rate, Worst
   drawdown (Winners and Losers leave the phone; their count is the Trades (N) heading). Risk:
   Killswitch, Open risk, Cap headroom, Max cluster (Top sector leaves the phone).
3. **Hero.** Calendar's *Net this month* is the hero (the page's v54 presentation register); Calendar day
   and Risk have none.
4. **Risk with the killswitch unknown.** Today both Engage and Release show. With one visible button,
   Engage stays visible (halting is the exception §1.1 protects) and *Release killswitch…* becomes an
   admin-only `⋯` row; both keep the hold-to-confirm dialog. *Refresh prices* (was `sb-market-refresh`)
   is an admin-only `⋯` row, as on Trades (V278-12b).
5. **Risk metrics spans 12** (`wide`): it is the last secondary panel and alone in its row.
6. **As-of on a phone.** Calendar's own as-of (snapshot age or request clock) is not the page memory's
   `sb-as-of-mark`, so the `⋯` cannot carry it. Below 640 it leaves the toolbar and is stamped a second
   time (the same `ng-template`) as the last line of the figures slot. Risk's clocks take the toolbar's
   second phone row, which Risk leaves empty (it has no tabs).

# Phase 8 — Release 2: gate, Calendar, Calendar day, Risk

### Task V278-27: Release-2 gate, inventory and `v278-r2-before` screenshots

**Model:** sonnet — a gate checklist, one grep inventory and a scripted capture run; no code change and no design judgement beyond reading grep output.

**Files:**
- No repository file changes.
- Modify (git-ignored, never committed): `.superpowers/sdd/progress.md` (append the release-2 gate result and spec inventory)
- Output (git-ignored): `logs/v252-shots/v278-r2-before/`

**Interfaces:**
- Consumes: the index's **v277 assumptions** table (A4 for Risk, A6 for Calendar, A14 for Calendar day); release 1 merged on `main` (V278-26 done); V278-1's screenshot plan routes (`calendar/<date>` and `credit` among them); `scripts/dev/ui_screenshot_diff.py capture --label … --replay-har [--only ROUTE]`.
- Produces: screenshot label `v278-r2-before` for every release-2 route in both themes, read by V278-34's before/after diff; the **release-2 spec inventory** in `.superpowers/sdd/progress.md` under the heading `v278 release-2 spec inventory`, read by V278-28..V278-33 (each task rewrites the entries for its files).

Why a second "before": release 2 merges on its own (spec §4), so its baseline is `main` with release 1
merged, not V278-1's untouched `main`. The partner sees Calendar and Risk before and after release 2
(spec §4).

- [ ] **Step 1: Check release 1 is merged and the frame is in place**

On a fresh release-2 worktree branch made from `main`:

```bash
git log --oneline main | grep -c "v278"                                              # many: release 1 merged
git grep -n "export const SPLIT_FROM_PX = 1280" frontend/src/app/ui/split-host.ts  # V278-7
git grep -n "export const FIGURE_ROW_MAX = 6" frontend/src/app/ui/stat-strip.ts   # V278-6
git grep -n "selector: 'sb-overflow-menu'" frontend/src/app/ui/overflow-menu.ts   # V278-3
git grep -n "page-toolbar" frontend/src/app/ui/page.ts                             # V278-4
git grep -n "page-back" frontend/src/app/ui/page.ts                                # V278-16
git grep -n "sb-section-tabs" frontend/src/app/ui/page.ts                          # V278-5
git grep -n "'--only'\|only:" frontend/scripts/layout-audit-lib.mjs                # V278-2
git grep -n "sb-span-6" frontend/src/styles.scss                                   # V278-4
```

Expected: every command prints at least one line. An empty result stops the task `BLOCKED:` with
the command: release 2 never starts on a half-merged release 1.

- [ ] **Step 2: Re-run the release-2 v277 gates**

```bash
git grep -n "Killswitch unknown" frontend/src/app/shell                  # A4: non-empty (V278-30)
git grep -n "More filters" frontend/src/app/ui/filter-bar.ts             # A6: non-empty (V278-28)
git grep -n "sbTabSlide" frontend/src/app/ui                             # A14: empty (V278-29)
git grep -n "sbTabSlide\|TabSlide" frontend/src/app/workspaces/calendar  # read: what R2 left on the day page
```

Expected: as commented. The last line is read, not judged: if R2 removed the breakdown slide from
`calendar-day.ts`, V278-29 finds no `TabSlide`; if a use survived, V278-29 removes it (A14 says the
directive is gone). Any mismatch on A4, A6 or A14 stops the task `BLOCKED:` with the output.

- [ ] **Step 3: Build the release-2 spec inventory**

```bash
git grep -ln -e "header\.bar" -e "page-scope\]" -e "sb-control-row" -e "inlineFrom" -e "calendarDigest" \
  -e "calendarProblem" -e "Longest holding time" -e "Average day" -e "Average trade" -e "nav.steps a.month" \
  -e "p.description" -e "h1.title" -e 'heading="Killswitch"' -e "kill-where" -e "sb-market-refresh" \
  -e "headerActions" -e "sb-section-tabs" -e "1440" -e "secondary.slot" -e "sb-strip-fixed" \
  -- 'frontend/src/app/workspaces/calendar/**/*.spec.ts' 'frontend/src/app/workspaces/risk/*.spec.ts' \
     'frontend/src/app/workspaces/system/**/*.spec.ts' 'frontend/src/app/workspaces/versions/**/*.spec.ts' \
     'frontend/src/app/workspaces/research/**/*.spec.ts' 'frontend/src/app/workspaces/reports/**/*.spec.ts' \
     'frontend/src/app/workspaces/guide/**/*.spec.ts' 'frontend/src/app/workspaces/credit/**/*.spec.ts' \
     'frontend/src/app/workspaces/gallery/**/*.spec.ts' 'frontend/src/app/workspaces/workspace-consistency.spec.ts'
```

Expected: at least the spec §4 release-2 files (`calendar/calendar.spec.ts`, `risk/risk.spec.ts`,
`system/*.spec.ts`, `versions/*.spec.ts`, the research, reports and guide specs) plus
`calendar/day/calendar-day.spec.ts`. For each hit open the matching lines and keep it only if it pins
a position release 2 moves; name the owning task from the index ledger (Calendar V278-28, Calendar day
V278-29, Risk V278-30, System V278-31, Versions and Research V278-32, Reports, Guide, Credit and the
gallery V278-33). A hit that only names a word (for example "1440" in a comment about the old split)
is dropped with a one-line reason.

Append to `.superpowers/sdd/progress.md` (never rewrite earlier lines):

```markdown
## v278 release-2 spec inventory (V278-27, <date>)
Release 1 merged at <main sha>. Gate A4/A6/A14: as expected (calendar-day TabSlide: <present|gone>).
| Spec file | Pins | Rewritten by |
|---|---|---|
| frontend/src/app/workspaces/calendar/calendar.spec.ts | eight tiles, digest panel, scope row in sb-field, head-status | V278-28 |
| frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts | seven tiles, stepper in page-actions with month link | V278-29 |
| frontend/src/app/workspaces/risk/risk.spec.ts | Killswitch panel, header actions, clocks with Refresh, secondary order | V278-30 |
| … one row per kept hit … | | |
```

- [ ] **Step 4: Capture `v278-r2-before`**

Bring up the local instance as V278-1 Step 5 did (`/replicate-prod-db`, `npm --prefix frontend run build`,
`python admin_ui.py`, `node frontend/scripts/browse.mjs login --base http://localhost:1234`). Read the
literal Calendar day route from the plan JSON, then capture the release-2 routes from the recorded HAR:

```bash
DAY=$(python -c "import json;print(next(r for r in json.load(open('scripts/dev/ui_screenshot_plan.json'))['routes'] if r.startswith('calendar/')))")
for r in calendar "$DAY" risk system system/versions insights/research insights/reports guide credit ui; do
  python scripts/dev/ui_screenshot_diff.py capture --label v278-r2-before --replay-har --only "$r" || break
done
```

Expected: every run ends on a `100% …` line and exits 0; `logs/v252-shots/v278-r2-before/` holds a
folder per shot for the ten routes in both themes. On exit 2 with a HAR `not_found` abort, record that
route again (`--record-har --only <route>`, label `v278-r2-before`) and re-run the loop (finished shots
are skipped). The HAR was recorded before release 1; a request release 1 added is exactly what such an
abort names, so name it in the report.

- [ ] **Step 5: Report**

No commit: this task changes no tracked file (`git status --short` shows nothing new outside
`logs/` and `.superpowers/`). The report gives the `main` sha release 2 starts from, the gate output
of Steps 1–2, the inventory table, the screenshot folder count, and any route re-recorded in Step 4.

### Task V278-28: Calendar month: toolbar, figures, grid with day pane, weekday pair

**Model:** sonnet — one page re-slotted onto shared primitives (toolbar, filter bar, figure row, `wide`), two figures moved to a caption line with two small pure helpers; the R2 filter-bar API is read at the gate.

**Files:**
- Modify: `frontend/src/app/workspaces/calendar/calendar.ts`
- Modify: `frontend/src/app/workspaces/calendar/calendar.component.scss`
- Modify: `frontend/src/app/workspaces/calendar/calendar.spec.ts`

**Interfaces:**
- Consumes: V278-4 (`[page-toolbar]` in `div.toolbar-left`, `[page-actions]` in `div.toolbar-right .actions`, `wide` on a secondary child, page `⋯` shape `<sb-overflow-menu [asOf]="true" …/>`); V278-3 (`OverflowMenu`, `OverflowItem`); V278-6 (`StatStrip.figures`, `StatTile.phone`, `StatTile.hero`, `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX`, `figureCounts(root)`); V278-7 (`sb-split-host` splits from `SPLIT_FROM_PX` 1280, no change here); v277 A6 (`sb-filter-bar`).
- Produces (exported from `calendar.ts`, consumed by V278-29):
  - `export function monthAverage(days: readonly CalendarDay[], metric: CalendarMetric): number | null` — mean of `cellValue(day, metric).value` over days with `trade_count > 0` and a non-null value; `null` when none.
  - `export function holdText(heldHours: number | null | undefined): string` — `ABSENT` for null/undefined; `"<d>d <h>h"` from a whole day up, `"<h>h"` under one, after `Math.round` (today's `longestHoldValue` rule, unchanged).
  - `export const CALENDAR_PHONE_FIGURES: readonly string[] = ['Net this month', 'Trades', 'Win rate', 'Best day'];`

Spec §3 Calendar: toolbar "‹ › month, Show (segmented); Strategy and Horizon as filters"; figures "6:
Net, Trades, Win rate, Winning days, Best day, Worst day. Average day and Longest hold move to the day
detail and the weekday panels"; primary "Month grid; day detail in the §1.4 pane from 1280"; secondary
"By weekday (all) beside By weekday (month)"; phone "4: Net, Trades, Win rate, Best day; agenda list
(unchanged); weekday panels stacked". The header's author's call 1 places Average day and Longest hold;
call 3 makes Net the hero; call 6 stamps the as-of a second time for a phone. The v95 C5 digest panel
(`sb-panel inlineFrom="md"`, `calendarDigest`, `calendarProblem`) goes: the figure row's 2×2 phone grid
is what the digest stood in for, and every figure still carries its own `[sample]`, so a thin month
still shows its thin cue on each tile (Guard 2 survives without the panel). The pair keeps its two
columns from 640 (it is a pair the spec names) and stacks on a phone.

- [ ] **Step 1: Gate and read R2's filter bar**

```bash
git grep -n "More filters" frontend/src/app/ui/filter-bar.ts            # A6: non-empty
git grep -n "FIGURE_ROW_MAX" frontend/src/app/ui/stat-strip.ts           # V278-6: non-empty
git grep -n "SPLIT_FROM_PX" frontend/src/app/ui/split-host.ts            # V278-7: non-empty
git grep -n "sb-control-row\|sb-filter-bar" frontend/src/app/workspaces/calendar/calendar.ts
```

Read `ui/filter-bar.ts` and `calendar.ts` as left by v277 R2/R3 (R2 may already have put this page's
filters on `sb-filter-bar`; then only the toolbar, figures and secondary change). Use the selectors
V278-13 recorded for R2's bar (index Handoff, part 4 note): how a caller marks a control primary,
and the primary row's selector. If R2's bar emits a clear-all output, it is wired to
`store.setStrategy('')` and `store.setHorizon('')`; record which in the report.

- [ ] **Step 2: Write the failing tests (`calendar.spec.ts`)**

Imports: `figureCounts` from `../../ui/testing/figure-row`; `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX`
from `../../ui/stat-strip`; `money`, `rMultiple` from `../../ui/format`; `CALENDAR_PHONE_FIGURES`,
`holdText`, `monthAverage` from `./calendar`. After the imports, R2's primary-row selector (a
placeholder for R2's DOM; only this line changes if R2 named it differently):

```ts
const FILTER_PRIMARY = 'sb-filter-bar .primary';
```

```ts
describe('Calendar on the v278 frame (§3)', () => {
  const ready = async (payload: PnlCalendar = RESPONSE) => {
    const fixture = seed(payload);
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture;
  };
  const labels = (root: ParentNode, selector: string) =>
    [...root.querySelectorAll(selector)].map((n) => n.textContent!.trim());
  const tools = (root: HTMLElement) => root.querySelector('sb-page .toolbar-left [page-toolbar]')!;
  const showButtons = (root: HTMLElement) => [...tools(root).querySelectorAll<HTMLButtonElement>('sb-segmented button')];

  it('puts the month stepper and the Show switch in the toolbar, and nothing else', async () => {
    const root = el(await ready());
    expect(tools(root).classList).toContain('month-tools');
    expect(tools(root).querySelector('.months button[aria-label="Previous month"]')).not.toBeNull();
    expect(tools(root).querySelector('.months button[aria-label="Next month"]')).not.toBeNull();
    expect(tools(root).querySelector('.months .month')!.textContent!.trim()).toBe('August 2026');
    expect(tools(root).querySelector('sb-segmented [role="group"]')!.getAttribute('aria-label')).toBe('Show');
    expect(showButtons(root).map((b) => b.textContent!.trim()).slice(1)).toEqual(['R', 'Trades', 'Win rate']);
    expect(tools(root).querySelector('sb-select, sb-field')).toBeNull();
  });

  it('switches the metric from the toolbar and ignores a value that is not a metric', async () => {
    const fixture = await ready();
    showButtons(el(fixture))[1].click();
    fixture.detectChanges();
    expect(fixture.componentInstance.store.metric()).toBe('r');
    expect(showButtons(el(fixture)).map((b) => b.getAttribute('aria-pressed'))).toEqual(['false', 'true', 'false', 'false']);
    (fixture.componentInstance as unknown as { onMetric(v: string): void }).onMetric('sharpe');
    expect(fixture.componentInstance.store.metric()).toBe('r');
  });

  it('puts Strategy and Horizon on the filter bar, in that order', async () => {
    const scope = el(await ready()).querySelector('sb-page [page-scope]')!;
    expect(scope.tagName.toLowerCase()).toBe('sb-filter-bar');
    expect([...scope.querySelectorAll(`${FILTER_PRIMARY} sb-select select`)].map((s) => s.getAttribute('aria-label')))
      .toEqual(['Strategy', 'Horizon']);
    expect(scope.querySelector('.months, sb-segmented')).toBeNull();
  });

  it('draws six figures in one figure row, four on a phone, Net as the hero', async () => {
    const root = el(await ready());
    const strip = root.querySelector('sb-page [page-kpis] sb-stat-strip.totals')!;
    expect(strip.classList).toContain('figure-row');
    expect(figureCounts(root)).toEqual({ desktop: FIGURE_ROW_MAX, phone: FIGURE_ROW_PHONE_MAX });
    expect(labels(strip, 'sb-stat-tile .label'))
      .toEqual(['Net this month', 'Trades', 'Win rate', 'Winning days', 'Best day', 'Worst day']);
    expect(labels(strip, 'sb-stat-tile:not(.no-phone) .label')).toEqual([...CALENDAR_PHONE_FIGURES]);
    expect(labels(strip, 'sb-stat-tile.hero .label')).toEqual(['Net this month']);
  });

  it('draws no digest panel and no Average day or Longest hold figure', async () => {
    const kpis = el(await ready()).querySelector('sb-page [page-kpis]')!;
    expect(kpis.querySelector('sb-panel')).toBeNull();
    expect(kpis.textContent).not.toContain('Average day');
    expect(kpis.textContent).not.toContain('Longest');
  });

  it('moves Average day and Longest hold under the month weekday table', async () => {
    const root = el(await ready());
    const line = root.querySelector('.month-weekday-panel .month-figures')!;
    // RESPONSE days: +30 and -90 on the currency metric; a 292h hold on AAPL.
    expect(line.querySelector('.avg-day')!.textContent).toContain(money(-30, '€', 2));
    const hold = line.querySelector('.longest-hold')!.textContent!.replace(/\s+/g, ' ');
    expect(hold).toContain('Longest hold 12d 4h');
    expect(hold).toContain('AAPL');
    expect(root.querySelector('.weekday-panel:not(.month-weekday-panel) .month-figures')).toBeNull();
  });

  it('reads Average day in the metric on show', async () => {
    const fixture = await ready();
    fixture.componentInstance.store.setMetric('r');
    fixture.detectChanges();
    expect(el(fixture).querySelector('.month-figures .avg-day')!.textContent).toContain(rMultiple(-0.3));
  });

  it('shows a dash and no ticker when no close has a measurable hold', async () => {
    const hold = el(await ready({ ...RESPONSE, longest_hold: null })).querySelector('.month-figures .longest-hold')!;
    expect(hold.textContent).toContain('—');
    expect(hold.textContent).not.toContain('(');
  });

  it('shows no month figures line for a measured-zero month', async () => {
    const root = el(await ready({ ...RESPONSE, days: [], best_day: null, worst_day: null,
      totals: { net_pnl_amount: 0, net_r: 0, trade_count: 0, win_rate: null }, streak: { direction: null, days: 0 } }));
    expect(root.querySelector('.month-figures')).toBeNull();
  });

  it('keeps both weekday tables as one wide pair, the only secondary child', async () => {
    const secondary = [...el(await ready()).querySelectorAll('sb-page div.secondary.slot > *')];
    expect(secondary).toHaveLength(1);
    expect(secondary[0].classList).toContain('weekday-pair');
    expect(secondary[0].hasAttribute('wide')).toBe(true);
    expect(componentCss('app/workspaces/calendar/calendar.ts')).not.toMatch(/\.weekday-pair\s*\{[^}]*grid-column/);
  });

  it('carries the page menu with the as-of, and stamps the calendar as-of again for a phone', async () => {
    const root = el(await ready({ ...RESPONSE, market_meta: SNAP_META }));
    expect(root.querySelector('sb-page .toolbar-right .actions sb-overflow-menu.as-of-menu')).not.toBeNull();
    expect(root.querySelectorAll('.head-status sb-market-value')).toHaveLength(1);
    expect(root.querySelectorAll('[page-kpis] .as-of-phone sb-market-value')).toHaveLength(1);
    const css = componentCss('app/workspaces/calendar/calendar.ts');
    expect(css).toMatch(/\.as-of-phone \{\s*display: none;/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.head-status \.as-of \{\s*display: none;/);
  });
});

describe('Calendar month helpers (v278 §3)', () => {
  it('averages trading days only, in the metric asked for', () => {
    const days = [...RESPONSE.days, { date: '2026-08-04', net_pnl_amount: null, net_r: null, trade_count: 0, win_rate: null }];
    expect(monthAverage(days, 'currency')).toBe(-30);
    expect(monthAverage(days, 'r')).toBeCloseTo(-0.3);
    expect(monthAverage([], 'r')).toBeNull();
  });

  it('reads a hold in hours under a day and in days plus hours from a day', () => {
    expect(holdText(null)).toBe('—');
    expect([7.4, 23.6, 24, 50, 292].map(holdText)).toEqual(['7h', '1d 0h', '1d 0h', '2d 2h', '12d 4h']);
  });
});
```

Rewrite or delete the old-position pins (the V278-27 inventory rows for this file):
- `describe('Calendar summary strip')`: delete 'shows the longest holding time as a tile…' and 'formats a
  hold in hours…' (now the helper test); 'shows a dash and no ticker…' is replaced by the new test above
  (delete it); in 'reports the month-summary figures…' change `toContain('Average day')` to `not.toContain`.
- Delete `describe('Calendar stat digest')` (the digest and `calendarProblem` are gone with their panel).
- `describe('Calendar totals: one stat tile (v179 §3.3)')` › 'renders every summary figure…': the six labels above.
- `describe('Calendar totals in a stat strip (v186 D3)')` › 'rules the eight summary tiles…' becomes 'rules
  the six figures as one figure row': `toHaveLength(6)` and `strip.classList` contains `figure-row`;
  drop the `--strip-cols` and `sb-strip-fixed` lines.
- `describe('Calendar on sb-page (v195 Phase 4, §5.2)')`: delete 'puts the month filters in the scope bar…'
  (covered above); 'puts the month totals in the KPI strip…' expects 6 tiles.
- Delete `describe('Calendar month row in sb-field (v246 §A2)')`: its Show tests moved above; the month
  row no longer exists (the stepper and switch carry no field caption in a 40px toolbar).

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/calendar/calendar.spec.ts`
Expected: FAIL — `monthAverage` is not exported; no `[page-toolbar]`; eight tiles.

- [ ] **Step 3: Implement (`calendar.ts`)**

- Export `monthAverage`, `holdText`, `CALENDAR_PHONE_FIGURES` (Interfaces). `averageDay()` becomes
  `monthAverage(this.monthDays(), this.store.metric())` formatted as today; `longestHoldValue` becomes
  `computed(() => holdText(this.store.longestHold()?.held_hours))`. Delete `calendarDigest`,
  `calendarProblem` and their doc comments.
- Imports: add `OverflowMenu`, `OverflowItem` (`../../ui/overflow-menu`) and R2's `FilterBar`; drop
  `ControlRow`, `Field` and `Panel` only if nothing else in the template still uses them (`Panel` stays:
  the grid and weekday panels use it).
- `protected readonly noRows: readonly OverflowItem[] = [];`
- Template, in slot order (the `sb-split-host` primary, its `sbSplitDetail` pane and the weekday tables
  stay as they are; the pane comment "split pane from 1440" becomes "from 1280 (v278 §1.4)"):

```html
<div page-toolbar class="month-tools">
  <div class="months">
    <button sb-button type="button" variant="ghost" class="sb-hit" (click)="store.stepMonth(-1)" aria-label="Previous month">‹</button>
    <span class="month">{{ label() }}</span>
    <button sb-button type="button" variant="ghost" class="sb-hit" (click)="store.stepMonth(1)" aria-label="Next month">›</button>
  </div>
  <sb-segmented label="Show" [options]="metrics()" [value]="store.metric()" (valueChange)="onMetric($event)" />
</div>
<div page-actions class="head-status">
  <!-- the store error and the #asOf template, unchanged -->
  <sb-overflow-menu [asOf]="true" [items]="noRows" />
</div>
<!-- [page-scope]: R2's sb-filter-bar holding the Strategy and Horizon sb-field/sb-select pairs of
     today's control row, both marked primary the way Step 1 recorded -->
<div page-kpis class="month-kpis">
  @if (showTotals()) {
    <sb-stat-strip class="totals" [figures]="true">
      <sb-stat-tile label="Net this month" [hero]="true" [value]="totalLabel()" [tone]="totalsTone()"
                    [sample]="monthTrades()" [about]="netAbout" />
      <sb-stat-tile label="Trades" [value]="tradesLabel()" />
      <sb-stat-tile label="Win rate" [value]="monthWinRate()" [sample]="monthTrades()" [about]="winRateAbout" />
      <sb-stat-tile label="Winning days" [phone]="false" [value]="winningDaysLabel()" [sample]="monthDays().length" tone="pos" />
      <sb-stat-tile label="Best day" [value]="monthExtreme('best')" [sample]="monthDays().length" tone="pos" />
      <sb-stat-tile label="Worst day" [phone]="false" [value]="monthExtreme('worst')" [sample]="monthDays().length" tone="neg" />
    </sb-stat-strip>
    <p class="pnl-basis-line"><sb-pnl-basis /></p>
    @if (monthFxMissing() > 0) { <p class="fx-caveat" role="note">{{ fxText(monthFxMissing()) }}</p> }
  }
  @if (store.meta()) {
    <div class="as-of-phone"><ng-container *ngTemplateOutlet="asOf; context: { $implicit: store.meta() }" /></div>
  }
</div>
```

- `.head-status` keeps `display: contents` (its children are the actions row's items).
- The weekday pair: `<div page-secondary wide class="weekday-pair">`; inside the month panel, after
  its `</table>`:

```html
@if (showTotals()) {
  <p class="month-figures">
    <span class="avg-day">Average day {{ averageDay() }}</span> ·
    <span class="longest-hold">Longest hold {{ longestHoldValue() }}@if (store.longestHold()?.ticker; as ticker) { ({{ ticker }})}</span>
  </p>
}
```

- Update the class doc comments that describe the eight tiles, the digest and the scope bar to the v278
  §3 composition.

- [ ] **Step 4: Stylesheet (`calendar.component.scss`)**

- `.weekday-pair`: delete `grid-column: 1 / -1;` (the page spans a `wide` child); keep the one column and
  the `tablet-up` two columns.
- `.month-tools { display: flex; flex-wrap: nowrap; align-items: center; gap: var(--space-10); }` and
  `.months { min-height: var(--hit-min); }` (replaces `var(--control-h)`; the arrows are 44px targets on touch).
- `.month-figures { margin: var(--space-8) 0 0; font-size: var(--text-table); color: var(--text-secondary); }`
- `.as-of-phone { display: none; }`, then
  `@include phone { .head-status .as-of { display: none; } .as-of-phone { display: block; } .stale { flex: 1 0 100%; } }`
- Delete the stale comments about "4 columns, 2 below sm" and the sb-field month row.

Run the Step 2 command. Expected: PASS, every describe green (grid, drawer, states, phone agenda, URL,
as-of and basis, missing-rate caveat). Then:

```bash
for s in src/app/workspaces/calendar/calendar.memory.spec.ts src/app/ui/async-coverage.spec.ts src/app/workspaces/workspace-consistency.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s" || break
done
```

Expected: PASS (`calendar.ts` uses `sb-async`: no literal `skeleton`).

- [ ] **Step 5: Three widths, the pane and the budget**

Run: `node frontend/scripts/layout-audit.mjs --only /calendar --measure primary-top --open detail` then
the same with `--widths 1023,1024,1279,1280`.
Expected: exit 0. At 1440 six figures in one row, the pair side by side, the open day in the side pane;
at 1280 the pane if the host passes the 720px list floor, else the drawer (V278-7's rule: report which);
at 1279 and below the drawer; at 768 figures in two rows of three and the pair side by side; at 390 a
2×2 figure row (Net, Trades, Win rate, Best day), the agenda list, the pair stacked, the toolbar's
second row holding the stepper and Show with no sideways page scroll, the bottom sheet for a day. The
grid's first row within `PRIMARY_TOP_BUDGET.figures` at 1440×900 and within 60% of 844 at 390.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/calendar/calendar.ts frontend/src/app/workspaces/calendar/calendar.component.scss frontend/src/app/workspaces/calendar/calendar.spec.ts
git commit -m "feat(calendar): v278 frame -- month toolbar, filter bar, six figures, weekday pair with month figures"
```

### Task V278-29: Calendar day: stepper, figures, pairs

**Model:** sonnet — one detail page re-slotted (back slot, toolbar stepper, figure row, `wide`) with one figure moved into a comparison list and two month figures added from data the store already holds.

**Files:**
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.ts`
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.component.scss`
- Modify: `frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts`

**Interfaces:**
- Consumes: V278-16 (`[page-back]` → `div.back.slot`, first child of `.toolbar`; the back-link markup `<a page-back class="back-link sb-hit" …><sb-icon name="collapse" /><span class="back-label">…</span></a>`, label hidden below 640); V278-4 (`[page-toolbar]`, `[page-actions]`, `wide`); V278-3 (`OverflowMenu`, `OverflowItem`); V278-6 (`StatStrip.figures`, `StatTile.phone`, `figureCounts`, `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX`); V278-28 (`monthAverage(days, metric)`, `holdText(heldHours)` from `../calendar`); `CalendarDayStore.month(): PnlCalendar | null` (the month response the store already holds: `days`, `longest_hold`); v277 A1 (no `heading`/`description` inputs on `sb-page`), A14 (no `sbTabSlide`).
- Produces (exported from `calendar-day.ts`, read by this task's tests only): `export const DAY_PHONE_FIGURES: readonly string[] = ['Total R', 'Total P&L', 'Win rate', 'Worst drawdown'];`

Spec §3 Calendar day: toolbar "‹ › day stepper"; figures "6: Total R, Total P&L, Win rate, Winners,
Losers, Worst drawdown; Average trade moves into 'How this day compares'"; primary "Trades (N) with
sort"; secondary "How this day compares beside Month so far; What drove it (wide)". The month link
that sat between the steps becomes the page's back link (`‹ August 2026`, same filtered-month URL),
the one control a detail page puts on row 1 left (§1.5, index Handoff: `[page-back]` for detail pages
such as Calendar day). Header author's calls 1 (Average day and Longest hold join *Month so far*) and
2 (phone four). The paper caption (D7: always shown, also on a day with no trades) keeps whatever home
v277 R3 gave it; if R3 left it none, it is the last line of the figures slot, outside the day's `@if`.

- [ ] **Step 1: Gate**

```bash
git grep -n "page-back" frontend/src/app/ui/page.ts                                   # V278-16: non-empty
git grep -n "export function monthAverage\|export function holdText" frontend/src/app/workspaces/calendar/calendar.ts   # V278-28: both
git grep -n "sbTabSlide" frontend/src/app/ui                                          # A14: empty
git grep -n "heading\]\|description\]\|PAPER_CAPTION\|TabSlide" frontend/src/app/workspaces/calendar/day/calendar-day.ts
```

Expected: the first two non-empty, A14 empty. Read the last command's output and `calendar-day.ts` as
left by v277 R3: note where the long date (the bar's `<h1>`, A1/A2) and `PAPER_CAPTION` live now. If R3
kept a caption element, keep it and set this task's `CAPTION` test constant to its selector; if a
`TabSlide` use survived R2, remove it with its `describe('CalendarDayPage breakdown slides (v256 §1)')`
(deleted with its feature) and name it in the report.

- [ ] **Step 2: Write the failing tests (`calendar-day.spec.ts`)**

Imports: `figureCounts` from `../../../ui/testing/figure-row`; `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX`
from `../../../ui/stat-strip`; `DAY_PHONE_FIGURES` from `./calendar-day`.

```ts
/** Where the paper caption renders (Step 1: R3's element if it kept one). */
const CAPTION = 'sb-page .paper-caption';

describe('CalendarDayPage on the v278 frame (§3)', () => {
  const labels = (root: ParentNode, selector: string) =>
    [...root.querySelectorAll(selector)].map((n) => n.textContent!.trim());

  it('links back to the filtered month from the back slot', async () => {
    const link = el(await open('2026-08-05')).querySelector<HTMLAnchorElement>('sb-page .toolbar > .back > a.back-link')!;
    expect(link.getAttribute('href')).toBe('/calendar?month=2026-08&strategy=EMA20');
    expect(link.getAttribute('aria-label')).toBe('Back to August 2026');
    expect(link.querySelector('.back-label')!.textContent!.trim()).toBe('August 2026');
  });

  it('steps days from the toolbar, with no month link and no filter row', async () => {
    const root = el(await open('2026-08-05'));
    const steps = root.querySelector('sb-page .toolbar-left [page-toolbar]')!;
    expect(steps.matches('nav.steps')).toBe(true);
    expect(steps.querySelector('a.prev')!.getAttribute('href')).toBe('/calendar/2026-08-03?strategy=EMA20');
    expect(steps.querySelector('a.next')!.getAttribute('href')).toBe('/calendar/2026-08-10?strategy=EMA20');
    expect(steps.querySelector('a.month')).toBeNull();
    expect(root.querySelector('[page-scope]')).toBeNull();
    expect(root.querySelector('sb-page .toolbar-right .actions sb-overflow-menu.as-of-menu')).not.toBeNull();
  });

  it('draws six figures in one figure row, four on a phone, no hero', async () => {
    const root = el(await open('2026-08-05'));
    const strip = root.querySelector('sb-page [page-kpis] sb-stat-strip.tiles')!;
    expect(strip.classList).toContain('figure-row');
    expect(figureCounts(root)).toEqual({ desktop: FIGURE_ROW_MAX, phone: FIGURE_ROW_PHONE_MAX });
    expect(labels(strip, 'sb-stat-tile .label'))
      .toEqual(['Total R', 'Total P&L', 'Win rate', 'Winners', 'Losers', 'Worst drawdown']);
    expect(labels(strip, 'sb-stat-tile:not(.no-phone) .label')).toEqual([...DAY_PHONE_FIGURES]);
    expect(strip.querySelector('sb-stat-tile.hero')).toBeNull();
  });

  it('moves Average trade into How this day compares, first', async () => {
    const root = el(await open('2026-08-05'));
    expect(labels(root, '.compare dt')).toEqual(
      ['Average trade', 'Among trading days', 'In the month', 'vs average day', 'vs average Wednesday']);
    expect(text(root, '.compare .avg-trade')).toBe('−0.90R');
    expect(root.querySelector('[page-kpis]')!.textContent).not.toContain('Average trade');
  });

  it('adds the month\'s Average day and Longest hold to Month so far', async () => {
    const root = el(await open('2026-08-05'));
    // AUGUST: +30, -90, +120 and 0.6R, -1.8R, 2.4R over three trading days; no measurable hold.
    expect(text(root, '.month-panel .avg-day')).toBe('Average day +20.00 € · +0.40R');
    expect(text(root, '.month-panel .longest-hold')).toBe('Longest hold —');
  });

  it('pairs the comparisons and spans What drove it', async () => {
    const secondary = [...el(await open('2026-08-05')).querySelectorAll<HTMLElement>('sb-page [page-secondary]')];
    expect(secondary.map((panel) => panel.hasAttribute('wide'))).toEqual([false, false, true]);
    expect(componentCss('app/workspaces/calendar/day/calendar-day.ts')).not.toMatch(/\.drove-panel\s*\{[^}]*grid-column/);
  });

  it('shows the paper caption on a day with trades and on a 404 day', async () => {
    expect(text(el(await open('2026-08-05')), CAPTION)).toBe(PAPER_CAPTION);
    expect(text(el(await open('2026-08-04', 404)), CAPTION)).toBe(PAPER_CAPTION);
  });
});
```

Add `import { componentCss } from '../../../ui/testing/component-css';` if the file lacks it.
Rewrite the old-position pins (the V278-27 inventory rows for this file):
- 'shows the paper caption, the long date and the seven tiles, R explained': caption read through
  `CAPTION`; the long-date line as R3 left it; `toHaveLength(6)`; `explained` `toHaveLength(2)`.
- 'shows a 404 day as the empty state…': the caption line reads `CAPTION`.
- Delete 'links back to the same filtered month from the day stepper, with no ← link' (replaced by the
  back-slot test).
- 'steps days from the header, with no scope bar' and 'rules the seven tiles as one strip…': delete the
  first (replaced above); the second becomes 'rules the six figures as one figure row in the KPI slot,
  R explained beneath' with `toHaveLength(6)`.
- 'makes the trades the primary panel and the comparisons the secondary grid' and 'keeps every slot node
  on a 404 day…' stay as they are (three secondary nodes, hidden on a 404 day).

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/calendar/day/calendar-day.spec.ts`
Expected: FAIL — `DAY_PHONE_FIGURES` is not exported; no back link; seven tiles.

- [ ] **Step 3: Implement (`calendar-day.ts`)**

- Imports: add `Icon` (`../../../ui/icon`), `OverflowMenu`, `OverflowItem` (`../../../ui/overflow-menu`),
  `monthAverage`, `holdText` (`../calendar`); drop `TabSlide` if R2 left it.
- Members: `DAY_PHONE_FIGURES` (exported const); `protected readonly noRows: readonly OverflowItem[] = [];`
  `protected readonly holdText = holdText;`
  `protected readonly backLabel = computed(() => this.monthName() ?? 'Calendar');`
  `protected readonly avgDayText = computed(() => { … })` — from `this.store.month()?.days ?? []`:
  `ABSENT` when both `monthAverage(days, 'currency')` and `monthAverage(days, 'r')` are null, else
  `` `${this.ccy(pnl)} · ${this.r(r)}` `` (the same shape as `delta()`).
- Template head (the long-date heading stays as R3 left it):

```html
<a page-back class="back-link sb-hit" [routerLink]="['/calendar']" [queryParams]="backParams()"
   [attr.aria-label]="'Back to ' + backLabel()">
  <sb-icon name="collapse" /><span class="back-label">{{ backLabel() }}</span>
</a>
<nav page-toolbar class="steps" aria-label="Trading days">
  <!-- a.prev / span.prev.off and a.next / span.next.off exactly as today, each with class sb-hit; no a.month -->
</nav>
<div page-actions class="page-actions">
  @if (store.error(); as message) { <p class="stale" role="status">{{ message }}</p> }
  <sb-overflow-menu [asOf]="true" [items]="noRows" />
</div>
```

- Figures: `<sb-stat-strip class="tiles" [figures]="true">` with the six tiles in spec order; the first is
  `label="Total R"` (was "Total"); Winners and Losers carry `[phone]="false"`; the Average trade tile is
  deleted. After the day's `@if` block, still inside `div[page-kpis]`: `<p class="paper-caption">{{ caption }}</p>`
  (only if Step 1 found no R3 home for it).
- *How this day compares*: first row of `dl.compare` is
  `<div><dt>Average trade</dt><dd class="avg-trade">{{ r(day.avg_trade_r) }}</dd></div>`.
- *Month so far*: after `p.mtd`, before `p.rank`:

```html
<p class="month-figures">
  <span class="avg-day">Average day {{ avgDayText() }}</span>
  <span class="longest-hold">Longest hold {{ holdText(store.month()?.longest_hold?.held_hours) }}@if (store.month()?.longest_hold?.ticker; as ticker) { ({{ ticker }})}</span>
</p>
```

- *What drove it*: add the plain attribute `wide`.
- Update the header comment block: v278 §3 composition, the back link replacing the month link.

- [ ] **Step 4: Stylesheet (`calendar-day.component.scss`)**

- Delete the `.drove-panel { grid-column: 1 / -1; }` rule (the page spans a `wide` child).
- `.steps { display: inline-flex; flex-wrap: nowrap; gap: var(--space-10); }` (keeps the 44px rule on
  `.steps a, .steps .off`).
- `.back-link { display: inline-flex; align-items: center; gap: var(--space-6); color: var(--text-secondary); text-decoration: none; }`
- `.month-figures { display: flex; flex-wrap: wrap; gap: var(--space-4) var(--space-10); margin: 0; font-size: var(--text-table); color: var(--text-secondary); }`
- `.paper-caption` joins the `.sample-note, .caveat, .r-note, .win-note` rule.

Run the Step 2 command, then:

```bash
for s in src/app/workspaces/calendar/day/month-context.spec.ts src/app/workspaces/calendar/day/day-trade-card.spec.ts src/app/workspaces/workspace-consistency.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s" || break
done
```

Expected: PASS, `0 failed`, including the `calendar/:date route` and route-crumb describes.

- [ ] **Step 5: Three widths and the budget**

Run: `node frontend/scripts/layout-audit.mjs --only /calendar/:date --measure primary-top`.
Expected: exit 0. At 1440 back link, ‹ prev day · next day › and the `⋯` in one 40px toolbar; six
figures in one row; the comparisons side by side and What drove it full width; at 768 figures in two
rows of three and the panels in one column; at 390 row 1 the 44px back icon and the `⋯`, row 2 the
stepper, a 2×2 figure row (Total R, Total P&L, Win rate, Worst drawdown), no sideways page scroll.
The Trades panel's top within `PRIMARY_TOP_BUDGET.figures` at 1440×900 and 60% of 844 at 390.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/calendar/day/calendar-day.ts frontend/src/app/workspaces/calendar/day/calendar-day.component.scss frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts
git commit -m "feat(calendar): day page on the v278 frame -- back link, toolbar stepper, six figures, month figures"
```

### Task V278-30: Risk: killswitch figure and button, heat and orders pair

**Model:** sonnet — the killswitch panel folds into a figure and the toolbar's one button, a page `⋯` takes Refresh and the unknown-state Release, and the panels are re-slotted; the safety-critical bits (every role sees the state, confirms unchanged, viewer sees no control) are each pinned by a test.

**Files:**
- Modify: `frontend/src/app/workspaces/risk/risk.ts`
- Modify: `frontend/src/app/workspaces/risk/risk.component.scss`
- Modify: `frontend/src/app/workspaces/risk/risk.spec.ts`

**Interfaces:**
- Consumes: V278-3 (`OverflowMenu`, `OverflowItem`, `visibleItems`; DOM `button.trigger`, `button.item[data-id]`); V278-4 (`[page-actions]` at `.toolbar-right .actions`, `div.primary.slot`, `div.secondary.slot`, `wide`, `.sb-grid-12`, `.sb-span-6`); V278-6 (`StatStrip.figures`, `StatTile.phone`, `figureCounts`, `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX`); `SessionStore.isAdmin`; `LiveValuesStore.requestRefresh(symbols, snapshots)`; `RiskStore.killswitchOn(): boolean | null`, `toggling()`, `positionTickers()`; `Icon` name `'risk'`; v277 A4 (an engaged or unknown killswitch is the shell's rank-1 status and banner on every page, every role and width).
- Produces (exported from `risk.ts`, read by this task's tests only):
  - `export const KILLSWITCH_LABEL = 'Killswitch';`
  - `export function killswitchText(on: boolean | null): 'On' | 'Off' | 'Unknown'`
  - `export function killswitchExplain(on: boolean | null, isAdmin: boolean): string` — the three sentences the panel's `p.kill-explain` carried today; `' Choose an explicit action if needed.'` appended only for `on === null && isAdmin`.
  - `export const RISK_REFRESH_ROW: OverflowItem = { id: 'refresh', label: 'Refresh prices', adminOnly: true };`
  - `export const RISK_RELEASE_ROW: OverflowItem = { id: 'release', label: 'Release killswitch…', adminOnly: true };`
  - `export function riskMenu(on: boolean | null, toggling: boolean): OverflowItem[]` — `[RISK_REFRESH_ROW]`, plus `{ ...RISK_RELEASE_ROW, disabled: toggling }` when `on === null`.
  - `export function killAction(on: boolean | null): 'engage' | 'release'` — `'release'` only when `on === true`.
  - `export const RISK_PHONE_FIGURES: readonly string[] = ['Killswitch', 'Open risk', 'Cap headroom', 'Max cluster'];`

Spec §3 Risk: toolbar "as-of clocks; the killswitch is the one visible button (admin; §1.1's
exception)"; figures "**Killswitch** (On / Off / Unknown, shown to every role, rendered outside the
page's async wrapper so it survives a data error), Open risk vs heat cap, Cap headroom, Top sector, Max
cluster"; primary "Portfolio heat (6) beside Resting orders (6)"; secondary "Exposure by position
(wide); Sector heat beside Correlated clusters; Correlation matrix (wide); Risk metrics. The Killswitch
panel's state becomes the first figure; its controls are the toolbar button." Header author's calls 2,
4 and 5. The figure row already sits outside every `sb-async`, so the Killswitch figure survives a
first-load error. Engage and Release keep `requireHold` and `dangerVariant="danger"`. The panel's
explanation becomes the figure's About hint and its stale or engaged detail the figure's secondary
line; `p.kill-where` ("The control is at the top of this page") goes, since the button now sits beside
the figure. The Resting orders panel reuses the `.kill*` classes for its brake: those rules stay. On
other pages nothing changes here: A4 makes an engaged or unknown killswitch the shell's rank-1 status.

- [ ] **Step 1: Gate**

```bash
git grep -n "Killswitch unknown" frontend/src/app/shell                     # A4: non-empty
git grep -n "selector: 'sb-overflow-menu'" frontend/src/app/ui/overflow-menu.ts   # V278-3
git grep -n "FIGURE_ROW_MAX" frontend/src/app/ui/stat-strip.ts               # V278-6
git grep -n "const headerActions\|const pageActions" frontend/src/app/workspaces/risk/risk.spec.ts
```

Expected: the first three non-empty. The last shows the actions helper as V278-4 left it (it moved
the selector off `header.bar`); this task names it `pageActions` =
`(el: HTMLElement) => el.querySelector('sb-page .toolbar-right .actions')!` and updates its callers.

- [ ] **Step 2: Write the failing tests (`risk.spec.ts`)**

Imports: `figureCounts` from `../../ui/testing/figure-row`; `FIGURE_ROW_MAX`, `FIGURE_ROW_PHONE_MAX` from
`../../ui/stat-strip`; `KILLSWITCH_LABEL`, `RISK_PHONE_FIGURES`, `killAction`, `killswitchExplain`,
`killswitchText`, `riskMenu` from `./risk`.

```ts
const menuIds = (el: HTMLElement) =>
  [...pageActions(el).querySelectorAll('sb-overflow-menu button.item')].map((b) => b.getAttribute('data-id'));
async function pick(fixture: ComponentFixture<Risk>, id: string): Promise<void> {
  const el = fixture.nativeElement as HTMLElement;
  pageActions(el).querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger')!.click();
  fixture.detectChanges();
  pageActions(el).querySelector<HTMLButtonElement>(`button.item[data-id="${id}"]`)!.click();
  fixture.detectChanges();
  await fixture.whenStable();
}
const slotHeadings = (slot: Element | null) => [...(slot?.children ?? [])]
  .map((child) => (child.matches('sb-panel') ? child : child.querySelector('sb-panel'))?.getAttribute('heading'));

describe('Risk on the v278 frame (§3)', () => {
  beforeAll(() => installDialogPolyfill());
  const kill = (on: boolean | null) => ({ killswitch: { on, reason: null, at: null, availability: OK } });

  it('leads the figure row with the killswitch: five figures, four on a phone, no hero', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    const strip = el.querySelector('sb-page [page-kpis]')!;
    expect(strip.matches('sb-stat-strip.figure-row')).toBe(true);
    const counts = figureCounts(el);
    expect(counts).toEqual({ desktop: 5, phone: FIGURE_ROW_PHONE_MAX });
    expect(counts.desktop).toBeLessThanOrEqual(FIGURE_ROW_MAX);
    const labels = (sel: string) => [...strip.querySelectorAll(sel)].map((n) => n.textContent!.trim());
    expect(labels('sb-stat-tile .label')).toEqual([KILLSWITCH_LABEL, 'Open risk', 'Cap headroom', 'Top sector', 'Max cluster']);
    expect(labels('sb-stat-tile:not(.no-phone) .label')).toEqual([...RISK_PHONE_FIGURES]);
    expect(strip.querySelector('sb-stat-tile.hero')).toBeNull();
    expect(el.querySelector('sb-panel[heading="Killswitch"]')).toBeNull();
  });

  it.each([[false, 'Off', 'neutral'], [true, 'On', 'neg'], [null, 'Unknown', 'neutral']] as const)(
    'reads the killswitch %s as %s', async (on, text, tone) => {
      const tile = kpis(await renderPage(kill(on))).get(KILLSWITCH_LABEL)!;
      expect(tile.value()).toBe(text);
      expect(tile.tone()).toBe(tone);
      expect(tile.about()).toBe(killswitchExplain(on, true));
    });

  it('keeps the killswitch figure through a failed first load, outside every async wrapper', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/risk').flush(DOWN, UNAVAILABLE);
    await fixture.whenStable(); fixture.detectChanges();
    expect(kpis(fixture).get(KILLSWITCH_LABEL)!.value()).toBe('Unknown');
    expect((fixture.nativeElement as HTMLElement).querySelector('[page-kpis]')!.closest('sb-async')).toBeNull();
  });

  it('shows one killswitch button: Engage while off or unknown, Release while on', async () => {
    for (const [on, label] of [[false, 'Engage killswitch'], [null, 'Engage killswitch'], [true, 'Release killswitch']] as const) {
      const el = (await renderPage(kill(on))).nativeElement as HTMLElement;
      const buttons = pageActions(el).querySelectorAll<HTMLButtonElement>('button[data-action="killswitch"]');
      expect(buttons).toHaveLength(1);
      expect(buttons[0].getAttribute('aria-label')).toBe(label);
      expect(buttons[0].querySelector('sb-icon')).not.toBeNull();
      expect(buttons[0].querySelector('.action-label')!.textContent!.trim()).toBe(label);
    }
    expect(componentCss('app/workspaces/risk/risk.ts'))
      .toMatch(/@media \(max-width: 639px\) \{[^@]*\.action-label \{\s*display: none;/);
  });

  it('offers Refresh prices in the ⋯, and Release there too while the state is unknown', async () => {
    expect(menuIds((await renderPage(kill(false))).nativeElement)).toEqual(['refresh']);
    const fixture = await renderPage(kill(null));
    expect(menuIds(fixture.nativeElement)).toEqual(['refresh', 'release']);
    await pick(fixture, 'release');
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector<HTMLDialogElement>('sb-confirm-dialog dialog')!.open).toBe(true);
    const dialog = fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance as ConfirmDialog;
    expect(dialog.title()).toBe('Release the killswitch');
    expect(dialog.requireHold()).toBe(true);
    TestBed.inject(HttpTestingController).expectNone('/api/v1/risk/killswitch');
    expect(el.querySelector('sb-market-refresh')).toBeNull();
  });

  it('gives a viewer the state and no control: no button, no menu trigger', async () => {
    role = 'viewer';
    for (const on of [false, true, null]) {
      const fixture = await renderPage(kill(on));
      const el = fixture.nativeElement as HTMLElement;
      expect(kpis(fixture).get(KILLSWITCH_LABEL)!.value()).toBe(killswitchText(on));
      expect(kpis(fixture).get(KILLSWITCH_LABEL)!.about()).toBe(killswitchExplain(on, false));
      expect(el.querySelector('button[data-action="killswitch"]')).toBeNull();
      expect(pageActions(el).querySelector('sb-overflow-menu button.trigger')).toBeNull();
    }
  });

  it('pairs Portfolio heat with Resting orders, then the secondary panels in spec order', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    const primary = el.querySelectorAll('sb-page div.primary.slot > *');
    expect(primary).toHaveLength(1);
    expect(primary[0].classList).toContain('sb-grid-12');
    expect(slotHeadings(primary[0])).toEqual(['Portfolio heat', 'Resting orders']);
    expect([...primary[0].children].every((c) => c.classList.contains('sb-span-6'))).toBe(true);
    const secondary = el.querySelector('sb-page div.secondary.slot')!;
    expect(slotHeadings(secondary)).toEqual(
      ['Exposure by position', 'Sector heat', 'Correlated clusters', 'Underlying-asset correlation', 'Risk metrics']);
    expect([...secondary.children].map((c) => c.hasAttribute('wide'))).toEqual([true, false, false, true, true]);
    expect(componentCss('app/workspaces/risk/risk.ts')).not.toMatch(/\.exposure\s*\{[^}]*grid-column/);
  });
});

describe('Risk killswitch helpers (v278 §3)', () => {
  it('names the three states and explains each, the action prompt for an admin only', () => {
    expect([false, true, null].map(killswitchText)).toEqual(['Off', 'On', 'Unknown']);
    expect(killswitchExplain(true, false)).toBe('The bot is not opening new positions. Open trades are still monitored and can still close.');
    expect(killswitchExplain(false, true)).toBe('This killswitch is clear. Other risk controls may still prevent new positions.');
    expect(killswitchExplain(null, true)).toBe('Current killswitch state is unavailable. Choose an explicit action if needed.');
    expect(killswitchExplain(null, false)).toBe('Current killswitch state is unavailable.');
  });

  it('keeps Release in the menu only while the state is unknown, disabled while a toggle runs', () => {
    expect(riskMenu(false, false).map((r) => r.id)).toEqual(['refresh']);
    expect(riskMenu(true, false).map((r) => r.id)).toEqual(['refresh']);
    expect(riskMenu(null, true)).toEqual([
      { id: 'refresh', label: 'Refresh prices', adminOnly: true },
      { id: 'release', label: 'Release killswitch…', adminOnly: true, disabled: true },
    ]);
    expect([false, null, true].map(killAction)).toEqual(['engage', 'engage', 'release']);
  });
});
```

Rewrite or delete the old-position pins (the V278-27 inventory rows for this file):
- `describe('Risk gauge, budget and correlation matrix')` › 'keeps the killswitch panel': delete (the panel is gone; the figure tests above replace it).
- The explicit-from-unknown loop (`for (const on of [true, false])`, 'requests explicit … from unknown
  state'): replace the `.kill-detail` reads with `kpis(fixture).get(KILLSWITCH_LABEL)!.secondary()`; for
  `on === true` click the visible `button[data-action="killswitch"]`, for `on === false` call
  `await pick(fixture, 'release')`; the rest (dialog, confirm, body `on`) is unchanged.
- `describe('Risk on sb-page (v195 Phase 4)')`: delete 'puts Portfolio heat in the primary slot…' (replaced
  above); 'puts the killswitch button in the header actions…' becomes '…in the toolbar actions…' and reads
  the state from `kpis(…).get(KILLSWITCH_LABEL)!.value()` (`'Off'`) instead of the panel; 'offers Release…'
  expects the figure `'On'`; 'reports a failed toggle…' and 'keeps the stale notice…' use `pageActions`;
  'hides the four breakdown panels at zero open risk…' drops `display('Killswitch')` and expects the
  Killswitch figure instead.
- `describe('Risk KPI strip (v195 §5.2)')`: the key list gains `KILLSWITCH_LABEL` first; 'explains every KPI'
  adds `expect(tiles.get(KILLSWITCH_LABEL)!.about()).toBe(killswitchExplain(false, true));`.
- `describe('Risk snapshot clocks and warnings (v204)')` › 'Refresh asks for the position tickers and the risk
  snapshot': replace the `sb-market-refresh button` click with `pick(fixture, 'refresh')` (render through
  `seed([provider])` so the fixture is at hand); the expectation `(['MSFT', 'NVDA'], ['risk'])` stays.
- `describe('Risk for a viewer (v207)')`: 'gives the admin Engage…' drops the `.kill-where` line;
  'hides Engage and Release from a viewer…' and 'never tells a viewer to choose an action…' read the
  figure (`value()`, `about()`) instead of the panel; the KillswitchChip test stays.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/risk/risk.spec.ts`
Expected: FAIL — `KILLSWITCH_LABEL` is not exported; the Killswitch panel is still drawn.

- [ ] **Step 3: Implement (`risk.ts`)**

- Exports: the Interfaces constants and functions above `@Component`.
- Imports: add `Icon`, `OverflowMenu`, `OverflowItem`, `SessionStore`, `LiveValuesStore`; remove `MarketRefresh`.
- Members: `private readonly session = inject(SessionStore); private readonly live = inject(LiveValuesStore);`
  `protected readonly killLabel = KILLSWITCH_LABEL;`
  `protected readonly killText = computed(() => killswitchText(this.store.killswitchOn()));`
  `protected readonly killTone = computed<StatTone>(() => (this.store.killswitchOn() === true ? 'neg' : 'neutral'));`
  `protected readonly killAbout = computed(() => killswitchExplain(this.store.killswitchOn(), this.session.isAdmin()));`
  `protected readonly killButton = computed(() => killAction(this.store.killswitchOn()));`
  `protected readonly killButtonLabel = computed(() => (this.killButton() === 'release' ? 'Release killswitch' : 'Engage killswitch'));`
  `protected readonly pageMenu = computed(() => riskMenu(this.store.killswitchOn(), this.store.toggling()));`
  `protected onPageMenu(id: string): void` — `'refresh'` → `this.live.requestRefresh(this.store.positionTickers(), this.riskKey)`; `'release'` → `this.ask(false)`.
- `[page-actions]`: keep `div.page-actions` with the stale notice, the `.clocks` group without
  `sb-market-refresh`, and the command error; replace `div.kill-actions` with:

```html
<button *sbIfAdmin sb-button data-action="killswitch" type="button" class="kill-button sb-hit"
  [variant]="killButton() === 'engage' ? 'danger' : 'secondary'" [attr.aria-label]="killButtonLabel()"
  [loading]="store.toggling()" [disabled]="store.toggling()" (click)="ask(killButton() === 'engage')">
  <sb-icon name="risk" /><span class="action-label">{{ killButtonLabel() }}</span>
</button>
<sb-overflow-menu [asOf]="true" [items]="pageMenu()" (picked)="onPageMenu($event)" />
```

- Figures: `<sb-stat-strip page-kpis class="kpis" [figures]="true">`, first
  `<sb-stat-tile [label]="killLabel" [value]="killText()" [tone]="killTone()" [secondary]="killswitchDetail()" [about]="killAbout()" />`,
  then the four existing tiles unchanged except `[phone]="false"` on Top sector.
- Primary: one `<div page-primary class="heat-pair sb-grid-12">` holding the existing `sb-async.heat-async`
  (Portfolio heat) and `sb-async.resting-async` (Resting orders), each gaining class `sb-span-6` and losing
  its slot attribute; both keep every input, empty reason and comment.
- Delete the Killswitch `sb-panel` and its comment.
- Secondary, in this order, each keeping its own slot attribute and inputs: Exposure by position (`wide`),
  Sector heat, Correlated clusters, Underlying-asset correlation (`wide`), `sb-async.metrics-async` (`wide`).
- Rewrite the class doc comment's `sb-page` paragraph to v278 §3 (state as first figure, one visible
  button, Refresh and unknown-state Release in `⋯`, heat beside resting orders).

- [ ] **Step 4: Stylesheet (`risk.component.scss`)**

- Delete `.exposure { grid-column: 1 / -1; }` and `.kill-where`; keep every other `.kill*` rule (Resting orders' brake).
- `.kill-button { display: inline-flex; align-items: center; gap: var(--space-6); }`
- In the existing `@include phone` block: `.action-label { display: none; }` and `.clocks { order: 1; }`
  (the clocks keep `flex-basis: 100%`, so they take the toolbar's second phone row after the button and `⋯`).
- Rewrite the `.page-actions` comment (the toolbar's right side, not the header).

Run the Step 2 command, then:

```bash
for s in src/app/workspaces/risk/risk.memory.spec.ts src/app/ui/async-coverage.spec.ts src/app/workspaces/workspace-consistency.spec.ts src/app/shell/killswitch-chip.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s" || break
done
```

Expected: PASS, `0 failed` (first-load states and row-motion contracts included).

- [ ] **Step 5: Three widths and the budget**

Run: `node frontend/scripts/layout-audit.mjs --only /risk --measure primary-top` and the same with `--widths 1023,1024`.
Expected: exit 0. At 1440 the toolbar holds the clocks, Engage killswitch and `⋯`; five figures in one row,
Killswitch first; Portfolio heat beside Resting orders; Exposure full width, Sector heat beside Correlated
clusters, correlation and metrics full width; at 1023 and 768 one column; at 390 row 1 the shield icon
button and `⋯`, row 2 the clocks, a 2×2 figure row (Killswitch, Open risk, Cap headroom, Max cluster), no
sideways page scroll. If the clocks squeeze onto row 1 at 390, the toolbar's actions do not wrap: give
`.page-actions` `display: flex; flex-wrap: wrap; justify-content: flex-end; gap: var(--space-8)` inside the
phone block (this file only) and re-run. Heat's top within `PRIMARY_TOP_BUDGET.figures` at 1440×900.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/risk/risk.component.scss frontend/src/app/workspaces/risk/risk.spec.ts
git commit -m "feat(risk): killswitch figure and one toolbar button, Refresh in the page menu, heat beside resting orders"
```

