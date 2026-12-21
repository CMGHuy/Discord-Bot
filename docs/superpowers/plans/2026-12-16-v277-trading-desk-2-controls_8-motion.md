# v277 — Trading desk, release 2, part 8: async empty states, count-up, tab slide, cross-fade and page enter

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.5 Other primitives, §2.6 Motion; "Brief-time corrections, release 2", corrections 7, 9 and 10, win over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md): Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

This part finishes the empty states and starts the motion cut. `sb-async`'s 24 caller files give every
`<sb-async>` a sentence saying when its data will appear, and `emptyWhen` becomes required (V277-42), the third and
last entry point after part 7's direct tags and data-table states. Then four motions go, each with its directive,
keyframes, tokens and tests: count-up, after the four figure hosts render their value by plain interpolation and
`sbFlash` carries their change tint (V277-43); the tab body slide (V277-44); the route cross-fade (V277-45); and the
page enter with its stagger (V277-45b). The layout audit's `--mid-transition` held the tab slide and the page enter
as two of its three in-page cases; each case leaves with its keyframe so the audit's own tests stay green, and
V277-51 re-points the list at the motions that survive.

Every frontend command runs from the repository root of the release-2 worktree (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 17: Async empty states say when data will appear

### Task V277-42: Async empty states carry their reason

**Model:** sonnet — one input made required and 52 tags in 22 workspace files given a true sentence each, with a source gate; simple edits whose copy must be right.

**Files:**
- Modify: `frontend/src/app/ui/async.ts` (`emptyWhen` required, its doc comment)
- Modify: `frontend/src/app/ui/async.spec.ts` (the host passes a sentence; two tests)
- Modify: `frontend/src/app/ui/async-coverage.spec.ts` (gate G4)
- Modify (the 22 workspace files holding `<sb-async>`, all under `frontend/src/app/workspaces/`):
  `analytics/tabs/attribution.ts`, `analytics/tabs/cancels.ts`, `analytics/tabs/edge.ts`, `analytics/tabs/execution.ts`,
  `analytics/tabs/overview.ts`, `calendar/calendar.ts`, `credit/credit.ts`, `dashboard/dashboard.ts`,
  `dashboard/panels/equity-candles.ts`, `dashboard/positions-table.ts`, `gallery/gallery.ts`, `guide/guide.ts`,
  `plans/plan-detail.ts`, `reports/reports.ts`, `research/research.ts`, `risk/risk.ts`, `system/logs-tab.ts`,
  `system/settings-tab.ts`, `trades/trade-detail.ts`, `trades/trades.ts`, `versions/versions.ts`, `watchlist/watchlist.ts`

**Interfaces:**
- Consumes (V277-40): `EmptyStateComponent.reason = input.required<string>()` drawn as `p.empty-reason` (an empty
  string draws nothing); `async.ts`'s empty branch
  `<sb-empty-state [title]="emptyTitle()" [hint]="emptyHint()" [kind]="emptyReason()" [reason]="emptyWhen()" />` and
  `readonly emptyWhen = input<string>('');` under the doc comment `/** v277 §2.5: when the data will appear, passed to
  sb-empty-state's \`reason\`. Optional only until V277-42 gives every caller a sentence and makes it required. */`.
  (V277-40) `overview.ts`'s `protected readonly emptyScopeReason = 'Figures appear here once a trade in this scope closes.';`.
  (V277-39) `async.ts`'s class doc comment as part 7 left it.
- Produces: `Async.emptyWhen = input.required<string>()`. The `[kind]="emptyReason()"` binding is V277-40's and is
  not touched here. Nothing later reads this task's output; V277-44 and V277-46 edit some of the same workspace
  files (other lines).

The last of the three entry points (index Handoff item 2, part 7 Handoff: "V277-42 turns `emptyWhen` into
`input.required<string>()`, fixes its doc comment and gives the 24 callers a sentence"). The 24 files are the 22
workspace files above plus the two `ui/` specs. Every `<sb-async>` gets one, including the tags whose empty branch
cannot render today (`[empty]="false"`, or the `class="pending"` placeholders that are always loading): the input
is required, and a sentence that is true costs nothing while a missing one fails the build.

Each sentence says when the rows or figures arrive. A hint that says what to do stays a hint. Attributes are
double-quoted template attributes inside a TypeScript backtick template, so the sentences avoid the apostrophe.

| File (line on main) | Add to the tag |
|---|---|
| `analytics/tabs/attribution.ts` (:77, :88, :99, :112, :124, :136, :148, :167, eight `class="pending"` placeholders) | `emptyWhen="This panel fills in as soon as its data loads."` |
| `analytics/tabs/edge.ts` (:32–35, four placeholders) | `emptyWhen="This panel fills in as soon as its data loads."` |
| `analytics/tabs/execution.ts` (:34, :37–40, five placeholders) | `emptyWhen="This panel fills in as soon as its data loads."` |
| `analytics/tabs/overview.ts` (:162, :227, :281, `emptyTitle="Loading"` placeholders) | `emptyWhen="This panel fills in as soon as its data loads."` |
| `analytics/tabs/overview.ts` (:178, :251, :306, `[emptyTitle]="emptyScopeText"` placeholders) | `[emptyWhen]="emptyScopeReason"` |
| `analytics/tabs/cancels.ts` (:23, "Nothing to replay") | `emptyWhen="A plan appears here once the bot cancels one in this scope."` |
| `calendar/calendar.ts` (:171, "No closed trades this month") | `emptyWhen="A trade appears on its day once it closes."` |
| `calendar/calendar.ts` (:272, "No closed trades on this day") | `emptyWhen="Trades appear here on the day they close."` |
| `credit/credit.ts` (:55) | `emptyWhen="It appears here once an admin saves the Credit page."` |
| `dashboard/dashboard.ts` (:267, KPI tiles) | `emptyWhen="Figures appear here once the book loads."` |
| `dashboard/dashboard.ts` (:391, "Recent activity") | `emptyWhen="Activity appears here as plans post and trades fill."` |
| `dashboard/dashboard.ts` (:398, "Today's flips") | `emptyWhen="Flips appear here as the intraday scans run."` |
| `dashboard/dashboard.ts` (:407, "Held back today") | `emptyWhen="Held-back plans appear here as the intraday scans run."` |
| `dashboard/dashboard.ts` (:414, "Market movers") | `emptyWhen="Movers appear here once watchlist prices arrive."` |
| `dashboard/panels/equity-candles.ts` (:193) | `emptyWhen="Candles appear here once the recorder has stored samples for this timeframe."` |
| `dashboard/positions-table.ts` (:76) | `emptyWhen="Positions appear here once an entry fills."` |
| `gallery/gallery.ts` (:599, the async demo) | `emptyWhen="Rows appear here once the demo request returns."` |
| `gallery/gallery.ts` (:1076, the announce demo) | `emptyWhen="Never shown: this demo is never empty."` |
| `guide/guide.ts` (:64) | `[emptyWhen]="emptyWhen()"` (computed below) |
| `plans/plan-detail.ts` (:188, "Plan not found") | `emptyWhen="A plan appears here once the bot posts it under this id."` |
| `reports/reports.ts` (:51, "Not yet run") | `emptyWhen="The report appears here once its script has run on the VM."` |
| `research/research.ts` (:80 and :156, "No ledger") | `emptyWhen="Rows appear here once the first pre-registration is recorded."` |
| `research/research.ts` (:93, "No strategy has a registry entry") | `emptyWhen="A strategy appears here once a validation run registers it."` |
| `risk/risk.ts` (:339, heat) | `emptyWhen="Heat appears here once an entry fills."` |
| `risk/risk.ts` (:502, resting orders) | `emptyWhen="Resting orders appear here once a plan is posted."` |
| `risk/risk.ts` (:562, metric tiles) | `emptyWhen="Figures appear here once an entry fills."` |
| `system/logs-tab.ts` (:121, "This log is empty") | `emptyWhen="Lines appear here as soon as the bot writes to this log."` |
| `system/settings-tab.ts` (:59, "No settings loaded") | `emptyWhen="Settings appear here once the server has read its configuration."` |
| `trades/trade-detail.ts` (:287, "Trade not found") | `emptyWhen="A trade appears here once the bot records it under this id."` |
| `trades/trades.ts` (:426) | `[emptyWhen]="store.activeFilterCount() > 0 ? 'A trade appears here once one matches the filters.' : 'Trades appear here once the bot posts its first plan.'"` |
| `versions/versions.ts` (:69, "No version history") | `emptyWhen="History appears here once the version matrix is built."` |
| `watchlist/watchlist.ts` (:290, "No tickers on the watchlist") | `emptyWhen="Rows appear as soon as you add a ticker."` |
| `watchlist/watchlist.ts` (:332, "No earnings to display") | `emptyWhen="Dates appear here once a watched ticker has an earnings date on record."` |

Put the attribute on the line after `emptyTitle` (or `[emptyTitle]`) where the tag is multi-line; on a one-line tag,
right after `emptyTitle="…"`. Line numbers are those of main when this plan was written; parts 1–7 shift some of
them, so find each tag by its `emptyTitle`.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/async-coverage.spec.ts`: after `describe('G2: every sb-async names which empty it is', …)` add:

```ts
/** `emptyWhen="…"` or `[emptyWhen]="…"` with a non-empty value, as an attribute. */
const hasWhen = (tag: string): boolean => /\s(?:emptyWhen|\[emptyWhen\])="[^"]+"/.test(tag);

describe('G4: every sb-async says when its data will appear (v277 §2.5)', () => {
  for (const { name, source } of callSites()) {
    const uses = asyncTags(source);
    if (!uses.length) continue;
    it(`${name} passes a non-empty emptyWhen on every sb-async`, () => {
      expect(uses.filter((tag) => !hasWhen(tag))).toEqual([]);
    });
  }

  it('tells a tag with a sentence from one without', () => {
    expect(hasWhen('<sb-async emptyWhen="Rows appear once one closes." shape="table">')).toBe(true);
    expect(hasWhen('<sb-async\n  [emptyWhen]="when()"\n  shape="panel">')).toBe(true);
    expect(hasWhen('<sb-async emptyWhen="" shape="table">')).toBe(false);
    expect(hasWhen('<sb-async emptyTitle="No rows" shape="table">')).toBe(false);
  });
});
```

`frontend/src/app/ui/async.spec.ts`:

- In the `Host` template, after `[emptyTitle]="'No closed trades'"` add the line
  `[emptyWhen]="'Trades appear here once one closes.'"`.
- After `it('distinguishes a measured zero from missing data', …)` add:

```ts
  it('says when the data will appear, under the title (v277 §2.5)', () => {
    const { el } = render({ empty: true });
    const reason = el.querySelector('sb-empty-state .empty-reason');
    expect(reason).not.toBeNull();
    expect(reason!.textContent!.trim()).toBe('Trades appear here once one closes.');
  });
```

- After `it('requires shape and has no rows or cols input any more (source text)', …)` add:

```ts
  it('requires the when-sentence: no caller can leave it out (v277 §2.5, source text)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/ui/async.ts'), 'utf8');
    expect(src).toContain('readonly emptyWhen = input.required<string>();');
    expect(src).not.toContain("input<string>('')");
    expect(src).not.toContain('Optional only until V277-42');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/async.spec.ts --include src/app/ui/async-coverage.spec.ts`
Expected: FAIL — `emptyWhen` is still `input<string>('')`; G4 lists every workspace file (none passes `emptyWhen`).
The new rendering test passes already (V277-40 bound the input): that is expected.

- [ ] **Step 3: Make the input required**

`frontend/src/app/ui/async.ts`: replace the two-line doc comment and declaration V277-40 added with:

```ts
  /** v277 §2.5: when the data will appear, one sentence for sb-empty-state's `reason`. Required, like
   *  emptyReason: a call site that has not said when its rows arrive does not compile. */
  readonly emptyWhen = input.required<string>();
```

Leave the empty branch's binding as V277-40 wrote it (`[reason]="emptyWhen()"`); do not search for the older
`[reason]="emptyReason()"` text, which no longer exists.

- [ ] **Step 4: Give every tag its sentence**

Apply the table above. In `frontend/src/app/workspaces/guide/guide.ts`, after the `emptyTitle` computed add:

```ts
  /** v277 §2.5: when a chapter will appear, for the empty state above. */
  protected readonly emptyWhen = computed(() => this.activeSlug() === null
    ? 'Chapters appear here once a release ships the guide.'
    : 'A chapter appears here once a release ships one under that name.');
```

Then `git grep -c "<sb-async" -- frontend/src/app/workspaces` and `git grep -c "emptyWhen" -- frontend/src/app/workspaces`
give the same count for every file except `guide.ts` (one more: the computed) and `overview.ts` (equal: the three
`[emptyWhen]="emptyScopeReason"` tags count once each).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/async.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/workspaces/guide/guide.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/credit/credit.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts --include src/app/workspaces/reports/reports.spec.ts --include src/app/workspaces/versions/versions.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/workspaces/system/logs-tab.spec.ts --include src/app/workspaces/system/settings-tab.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: PASS, and the build (which compiles every template) reports no `Required input 'emptyWhen'`. A workspace
spec that asserted an empty state's full text (title and hint only) and now also sees the sentence is updated to
include it, never skipped. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Look at it**

At 390 and 1440: the Trades log with a filter that matches nothing ("A trade appears here once one matches the
filters." under the title, then "Clear the filters to see the full log."), the Watchlist Earnings tab on a list
with no dates, and the Reports page for a report not yet run. Each shows title, sentence, hint, in that order.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/async.ts frontend/src/app/ui/async.spec.ts frontend/src/app/ui/async-coverage.spec.ts \
  frontend/src/app/workspaces/analytics/tabs/attribution.ts frontend/src/app/workspaces/analytics/tabs/cancels.ts \
  frontend/src/app/workspaces/analytics/tabs/edge.ts frontend/src/app/workspaces/analytics/tabs/execution.ts \
  frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/calendar/calendar.ts \
  frontend/src/app/workspaces/credit/credit.ts frontend/src/app/workspaces/dashboard/dashboard.ts \
  frontend/src/app/workspaces/dashboard/panels/equity-candles.ts frontend/src/app/workspaces/dashboard/positions-table.ts \
  frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/guide/guide.ts \
  frontend/src/app/workspaces/plans/plan-detail.ts frontend/src/app/workspaces/reports/reports.ts \
  frontend/src/app/workspaces/research/research.ts frontend/src/app/workspaces/risk/risk.ts \
  frontend/src/app/workspaces/system/logs-tab.ts frontend/src/app/workspaces/system/settings-tab.ts \
  frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trades.ts \
  frontend/src/app/workspaces/versions/versions.ts frontend/src/app/workspaces/watchlist/watchlist.ts
git commit -m "feat(ui): sb-async empty states say when data will appear; emptyWhen required (v277 V277-42)"
```

# Phase 18: Count-up and the tab slide removed

### Task V277-43: Figures print their value; `sbFlash` carries the tint, text included

**Model:** sonnet — four components move their text from a directive to interpolation and one directive widens its type with a pure rule; exact code below.

**Files:**
- Modify: `frontend/src/app/ui/flash.ts`, `frontend/src/app/ui/flash.spec.ts`
- Modify: `frontend/src/app/ui/figure.ts`, `figure.spec.ts`, `metric-card.ts`, `metric-card.spec.ts`,
  `metric-card.component.scss` (comment), `metric-chip.ts`, `metric-chip.spec.ts`, `stat-tile.ts`, `stat-tile.spec.ts`
  (all under `frontend/src/app/ui/`)
- Modify: `frontend/src/styles/_motion.scss` (the `#8 cell value flash` block), `frontend/src/app/ui/motion-css.spec.ts`
- Modify (outside the ledger row, reported): `frontend/src/app/testing/page-memory-golden.ts` (its normaliser strips
  `count-glow-*`, which the figures stop wearing; it strips the flash classes they wear now)

**Interfaces:**
- Consumes: nothing from earlier release-2 tasks.
- Produces (V277-43b deletes count-up once nothing imports it; V277-50 retimes the flash rules):
  - `ui/flash.ts`: `export type FlashValue = number | string | null | undefined;`,
    `export type FlashClass = 'flash-up' | 'flash-down' | 'flash-change';`,
    `export function flashFor(prior: FlashValue, next: FlashValue): FlashClass | null`;
    `Flash.sbFlash = input.required<FlashValue>()`
  - `_motion.scss`: `sb-flash-up` paints `var(--flash-bg)` / `var(--flash-fg)`; `.flash-up` sets them to `--pos-soft` /
    `--flash-up-text`; `.flash-change` sets `--accent-soft` / `--text` and reuses `sb-flash-up` (index Handoff item 5:
    the keyframe list does not grow)
  - `sb-figure`, `sb-metric-card`, `sb-metric-chip`: `protected readonly shown: Signal<string>` printed in `.value`,
    `[sbFlash]="value()"`; `sb-stat-tile`: `.value` prints `value() ?? '—'` with `[sbFlash]="value()"`. None imports
    `CountUp` or `figure-text` any more.

§2.6: "Count-up is also the only writer of the figures in `sb-figure`, `sb-metric-card`, `sb-metric-chip` and
`sb-stat-tile`. The task that removes it first renders those figures by ordinary interpolation and moves their tint
to `sbFlash`, with a test that each shows its value on first render and after a change." Correction 10:
`sb-stat-tile` holds a formatted string, so its tint is neutral. This task is that first half; V277-43b deletes the
directive.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/flash.spec.ts`: the import becomes `import { Flash, flashFor } from './flash';`; at the end add:

```ts
@Component({
  imports: [Flash],
  template: `<span [sbFlash]="text()">{{ text() }}</span>`,
})
class TextHost { text = signal<string | null>('68%'); }

describe('Flash on text (v277 §2.6)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mount() {
    const f = TestBed.createComponent(TextHost);
    f.detectChanges();
    return { f, span: (f.nativeElement as HTMLElement).querySelector('span')! };
  }

  it('tints a changed string neutrally, never up or down', () => {
    const { f, span } = mount();
    expect(span.className).toBe('');
    f.componentInstance.text.set('71%');
    f.detectChanges();
    expect([...span.classList]).toEqual(['flash-change']);
    expect(TestBed.inject(MotionStarts).count('flash')).toBe(1);
  });

  it('leaves the same string, and an arriving or vanishing one, untinted', () => {
    const { f, span } = mount();
    for (const next of ['68%', null, '70%']) {
      f.componentInstance.text.set(next);
      f.detectChanges();
    }
    expect(span.className).toBe('');
  });

  it('decides the class as a pure rule', () => {
    expect(flashFor(1, 2)).toBe('flash-up');
    expect(flashFor(2, 1)).toBe('flash-down');
    expect(flashFor('a', 'b')).toBe('flash-change');
    expect(flashFor(1, '2')).toBe('flash-change');
    for (const [prior, next] of [[1, 1], ['a', 'a'], [null, 1], [1, null], [undefined, 'a'], ['a', undefined]] as const) {
      expect(flashFor(prior, next), `${prior} -> ${next}`).toBeNull();
    }
  });
});
```

`frontend/src/app/ui/figure.spec.ts`: after `describe('FigureStrip (v80 D4)', …)` add:

```ts
describe('Figure value (v277 §2.6: no count-up)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('shows its value on first render and after a change, and tints the change', () => {
    const f = TestBed.createComponent(Figure);
    f.componentRef.setInput('label', 'Expectancy');
    f.componentRef.setInput('value', 0.2);
    f.componentRef.setInput('unit', 'R');
    f.detectChanges();
    const shown = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(shown.textContent!.trim()).toBe('0.20R');
    expect(shown.className).not.toMatch(/flash-/);
    f.componentRef.setInput('value', 0.35);
    f.detectChanges();
    expect(shown.textContent!.trim()).toBe('0.35R');
    expect(shown.classList).toContain('flash-up');
  });
});
```

`frontend/src/app/ui/metric-card.spec.ts`, inside `describe('sb-metric-card tint (v181 §5)', …)` after
`it('keeps the v80 tone rule when no tint is given', …)`, and `frontend/src/app/ui/metric-chip.spec.ts`, inside
`describe('sb-metric-chip', …)` after `it('shows the label', …)`, add the same test with its component, label and
unit (`MetricCard`, `'Figure'`, `'%'`, values `12.5` → `9`, texts `'12.50%'` → `'9.00%'`, class `flash-down`;
`MetricChip`, `'ExpR'`, `'R'`, values `0.1` → `0.3`, texts `'0.10R'` → `'0.30R'`, class `flash-up`). For the card:

```ts
  it('shows its value on first render and after a change, and tints the change (v277 §2.6)', () => {
    const f = TestBed.createComponent(MetricCard);
    f.componentRef.setInput('label', 'Figure');
    f.componentRef.setInput('value', 12.5);
    f.componentRef.setInput('unit', '%');
    f.detectChanges();
    const shown = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(shown.textContent!.trim()).toBe('12.50%');
    f.componentRef.setInput('value', 9);
    f.detectChanges();
    expect(shown.textContent!.trim()).toBe('9.00%');
    expect(shown.classList).toContain('flash-down');
  });
```

and for the chip:

```ts
  it('shows its value on first render and after a change, and tints the change (v277 §2.6)', () => {
    const f = TestBed.createComponent(MetricChip);
    f.componentRef.setInput('label', 'ExpR');
    f.componentRef.setInput('value', 0.1);
    f.componentRef.setInput('unit', 'R');
    f.detectChanges();
    const shown = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(shown.textContent!.trim()).toBe('0.10R');
    f.componentRef.setInput('value', 0.3);
    f.detectChanges();
    expect(shown.textContent!.trim()).toBe('0.30R');
    expect(shown.classList).toContain('flash-up');
  });
```

`frontend/src/app/ui/stat-tile.spec.ts`, inside `describe('StatTile (v85 D23)', …)` after
`it('renders a null value as no-value, never as zero', …)`:

```ts
  it('shows its text on first render and after a change, tinted neutrally (v277 §2.6, correction 10)', () => {
    const f = TestBed.createComponent(StatTile);
    f.componentRef.setInput('label', 'Win rate');
    f.componentRef.setInput('value', '68%');
    f.detectChanges();
    const shown = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(shown.textContent!.trim()).toBe('68%');
    f.componentRef.setInput('value', '71%');
    f.detectChanges();
    expect(shown.textContent!.trim()).toBe('71%');
    expect(shown.classList).toContain('flash-change');
    expect(shown.classList).not.toContain('flash-up');
  });
```

`frontend/src/app/ui/motion-css.spec.ts`: in `it('refines the cell flash: 1.1s, tint plus the tier-3 text colour (#8)', …)`
replace the four `expect`s with the block below, and after that test add the `flash-change` test; in
`it('keeps fades and colour: …', …)` add `'.flash-change'` to `KEPT` after `'.flash-down'`.

```ts
    expect(bodiesFor(MOTION, '.flash-up')).toEqual(['--flash-bg: var(--pos-soft); --flash-fg: var(--flash-up-text); animation: sb-flash-up 1100ms var(--ease-out);']);
    expect(bodiesFor(MOTION, '.flash-down')).toEqual(['animation: sb-flash-down 1100ms var(--ease-out);']);
    expect(body['sb-flash-up']).toBe('from { background: var(--flash-bg); color: var(--flash-fg); } to { background: transparent; }');
    expect(body['sb-flash-down']).toBe('from { background: var(--neg-soft); color: var(--flash-down-text); } to { background: transparent; }');
```

```ts
  it('tints a changed text neutrally through sb-flash-up: accent tint, body text, no keyframe of its own (v277 §2.6)', () => {
    expect(bodiesFor(MOTION, '.flash-change')).toEqual(['--flash-bg: var(--accent-soft); --flash-fg: var(--text); animation: sb-flash-up 1100ms var(--ease-out);']);
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-flash-change');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/flash.spec.ts --include src/app/ui/figure.spec.ts --include src/app/ui/metric-card.spec.ts --include src/app/ui/metric-chip.spec.ts --include src/app/ui/stat-tile.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: FAIL — `flashFor` is not exported; the figures wear `count-glow-*`, not `flash-*`; the stat tile has no
`flash-change`; `.flash-change` is not declared.

- [ ] **Step 3: Widen the flash**

`frontend/src/app/ui/flash.ts`: in the class doc comment, after `in --flash-up-text / --flash-down-text (styles/_motion.scss).`
add the sentence `A changed string (sb-stat-tile's pre-formatted figure) has no direction and takes the neutral
--accent-soft and --text instead (v277 §2.6).` Then replace everything from `@Directive({ selector: '[sbFlash]' })` to
the end of the file with:

```ts
/** What a host can flash on: a number (up or down) or a pre-formatted string (neutral). */
export type FlashValue = number | string | null | undefined;
export type FlashClass = 'flash-up' | 'flash-down' | 'flash-change';
const FLASH_CLASSES: readonly FlashClass[] = ['flash-up', 'flash-down', 'flash-change'];

/** The tint a change earns: none when nothing changed or either side is absent, up or down between two
 *  numbers, neutral otherwise (text has no direction). */
export function flashFor(prior: FlashValue, next: FlashValue): FlashClass | null {
  if (next === prior || next === null || next === undefined || prior === null || prior === undefined) return null;
  if (typeof next === 'number' && typeof prior === 'number') return next > prior ? 'flash-up' : 'flash-down';
  return 'flash-change';
}

@Directive({ selector: '[sbFlash]' })
export class Flash {
  readonly sbFlash = input.required<FlashValue>();

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  private readonly starts = inject(MotionStarts);
  private previous: FlashValue;
  private seen = false;

  constructor() {
    effect(() => {
      const next = this.sbFlash();
      const prior = this.previous;
      this.previous = next;

      if (!this.seen) { this.seen = true; return; }
      const cls = flashFor(prior, next);
      if (cls === null) return;

      this.host.classList.remove(...FLASH_CLASSES);
      // Force a reflow so a second change within the animation restarts it
      // rather than being swallowed.
      void this.host.offsetWidth;
      this.host.classList.add(cls);
      this.host.addEventListener('animationend', () => this.host.classList.remove(cls), { once: true });
      this.starts.record('flash', 'flash');
    });
  }
}
```

`frontend/src/styles/_motion.scss`, the `#8 cell value flash` block: the two keyframes and two rules become

```scss
@keyframes sb-flash-up { from { background: var(--flash-bg); color: var(--flash-fg); } to { background: transparent; } }
@keyframes sb-flash-down { from { background: var(--neg-soft); color: var(--flash-down-text); } to { background: transparent; } }
.flash-up { --flash-bg: var(--pos-soft); --flash-fg: var(--flash-up-text); animation: sb-flash-up 1100ms var(--ease-out); }
.flash-down { animation: sb-flash-down 1100ms var(--ease-out); }
/* v277 §2.6: a changed text (sb-stat-tile) has no direction, so it reuses sb-flash-up with neutral colours. */
.flash-change { --flash-bg: var(--accent-soft); --flash-fg: var(--text); animation: sb-flash-up 1100ms var(--ease-out); }
```

- [ ] **Step 4: The four hosts print their value**

Replace the first ten lines of `frontend/src/app/ui/figure.ts` (imports, `FigureTone`, the `@Component` and the
`Figure` class; `FigureStrip`, the last three lines, is unchanged) with:

```ts
import { ChangeDetectionStrategy, Component, computed, contentChildren, input } from '@angular/core';
import { Flash } from './flash';
import { ABSENT, num } from './format';
export type FigureTone = 'plain' | 'pnl' | 'caution';
@Component({ selector: 'sb-figure', changeDetection: ChangeDetectionStrategy.OnPush, imports: [Flash],
  template: `<div class="figure"><span class="sb-label">{{ label() }}</span><span class="value" [class]="toneClass()" [sbFlash]="value()">{{ shown() }}</span>@if (sub(); as text) { <span class="sub num">{{ text }}</span> }</div>`,
  styleUrl: './figure.figure.component.scss',
})
export class Figure {
  readonly label = input.required<string>(); readonly value = input.required<number | null>(); readonly tone = input<FigureTone>('plain'); readonly unit = input(''); readonly decimals = input(2); readonly sub = input<string | null>(null);
  /** v277 §2.6: the value as printed; `null` is the em dash, never "0". A change tints through sbFlash. */
  protected readonly shown = computed(() => { const value = this.value(); return value === null ? ABSENT : `${num(value, this.decimals())}${this.unit()}`; });
  protected readonly toneClass = computed(() => { const value = this.value(); if (value === null) return 'absent'; if (this.tone() === 'caution') return 'warn'; if (this.tone() !== 'pnl') return ''; return value > 0 ? 'pos' : value < 0 ? 'neg' : ''; });
}
```

`frontend/src/app/ui/metric-card.ts`: `import { fixed } from './format';` becomes `import { ABSENT, fixed } from './format';`;
`import { CountUp } from './motion/count-up';` becomes `import { Flash } from './flash';`; `imports: [CountUp, Spinner, Hint]`
becomes `imports: [Flash, Spinner, Hint]`; the two-line value span becomes
`<span class="value" [class]="valueClass()" [sbFlash]="value()">{{ shown() }}</span>`; and the `format` computed with
its doc comment becomes:

```ts
  /** v277 §2.6: the value as printed. `null` is the em dash, not "0" or "—%": a metric with no value yet is not
   *  a metric that is zero, and on a balance those differ by everything. A change tints through sbFlash. */
  protected readonly shown = computed(() => {
    const value = this.value();
    return value === null ? ABSENT : `${fixed(value, this.decimals())}${this.unit()}`;
  });
```

`frontend/src/app/ui/metric-chip.ts`: the same three import edits (`ABSENT, fixed`; `Flash` from `./flash`;
`imports: [Flash]`); the value span becomes
`<span class="value num" [class]="valueClass()" [sbFlash]="value()">{{ shown() }}</span>`; `format` becomes:

```ts
  /** v277 §2.6: the value as printed; `null` is the em dash, matching `MetricCard`. */
  protected readonly shown = computed(() => {
    const value = this.value();
    return value === null ? ABSENT : `${fixed(value, this.decimals())}${this.unit()}`;
  });
```

`frontend/src/app/ui/stat-tile.ts`: delete the imports of `./motion/count-up` and `./motion/figure-text`, add
`import { Flash } from './flash';`; `imports: [Hint, Sparkline, CountUp]` becomes `imports: [Hint, Sparkline, Flash]`;
the two-line `.value` div becomes `<div class="value" [sbFlash]="value()">{{ value() ?? '—' }}</div>`; delete the
`v168 count-up` doc comment with `parsed`, `countValue` and `countFormat`.

`frontend/src/app/ui/metric-card.component.scss`: the comment `/* v168: the number counts up once … */` inside the
`.value` rule becomes `/* v277 §2.6: the figure is printed as it is; a change tints it through sbFlash, colour only. */`.

`frontend/src/app/testing/page-memory-golden.ts`, in `normalise`: replace the two comment lines and
`.replace(/ count-glow-(?:up|down)/g, '')` with:

```ts
    // v277 §2.6: a figure that changed on screen during the fresh visit wears its flash class for 1.1s;
    // a replayed page paints its figures at once. Motion, not content.
    .replace(/ flash-(?:up|down|change)/g, '')
```

Then `git grep -n "CountUp\|figure-text" -- frontend/src/app ':!frontend/src/app/ui/motion'` prints nothing.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/flash.spec.ts --include src/app/ui/figure.spec.ts --include src/app/ui/metric-card.spec.ts --include src/app/ui/metric-chip.spec.ts --include src/app/ui/stat-tile.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/pnl-cell.spec.ts --include src/app/ui/chart/live-pill.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Then the page-memory golden specs: `git grep -l "page-memory-golden" -- frontend/src` and run each with one more
`--include`.
Expected: PASS. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Look at it**

At 1440 and 390 on the Dashboard and the Analytics Overview: the figures appear at once on a fresh visit (no count
from zero); a pushed change tints a figure green or red and fades; a stat tile's changed text tints in the accent
tint. With the OS set to reduce motion the tint still shows.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/flash.ts frontend/src/app/ui/flash.spec.ts frontend/src/app/ui/figure.ts \
  frontend/src/app/ui/figure.spec.ts frontend/src/app/ui/metric-card.ts frontend/src/app/ui/metric-card.spec.ts \
  frontend/src/app/ui/metric-card.component.scss frontend/src/app/ui/metric-chip.ts frontend/src/app/ui/metric-chip.spec.ts \
  frontend/src/app/ui/stat-tile.ts frontend/src/app/ui/stat-tile.spec.ts frontend/src/styles/_motion.scss \
  frontend/src/app/ui/motion-css.spec.ts frontend/src/app/testing/page-memory-golden.ts
git commit -m "feat(ui): figures print their value and tint a change through sbFlash, text included (v277 V277-43)"
```

### Task V277-43b: Count-up deleted, with its glow, its token and its start kinds

**Model:** sonnet — deletions across a directive, its keyframes, a token and three gates, plus a regenerated token fixture; exact edits below.

**Files:**
- Delete: `frontend/src/app/ui/motion/count-up.ts`, `frontend/src/app/ui/motion/count-up.spec.ts`
- Delete: `frontend/src/app/ui/motion/figure-text.ts`, `frontend/src/app/ui/motion/figure-text.spec.ts` (after V277-43
  nothing reads it: `git grep -n "figure-text" -- frontend/src` names only the module and its spec)
- Modify: `frontend/src/app/ui/motion/motion-starts.ts`, `frontend/src/app/ui/motion/motion-starts.spec.ts`
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`
- Modify: `frontend/src/styles/_tokens.scss`, `frontend/src/app/ui/tokens.spec.ts`
- Modify (outside the ledger row, reported): `tests/charts/resolved_tokens.json` (regenerated: it holds
  `"dur-count": "900ms"` and `tests/dev/test_dump_tokens.py::test_the_committed_fixture_is_current` fails a stale
  fixture); comments only in `frontend/src/test-setup.ts` and `frontend/src/app/ui/motion/motion.service.ts`

**Interfaces:**
- Consumes (V277-43): no component imports `CountUp` or `figure-text`; the figures flash through `sbFlash`.
- Produces: `export type MotionStartKind = 'draw-in' | 'flash';` (correction 10: `entrance` and the count kinds go);
  no `sb-count-glow-up`/`-down` keyframe and no `.count-glow-*` rule; token `--dur-count` deleted. V277-44 edits
  `motion-css.spec.ts` and `_motion.scss` next.

(Split from V277-43 for the 20 KB cap.) Correction 7 deletes the tokens left unused, `--dur-count` among them;
correction 10 shrinks `MotionStartKind`.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/motion/motion-starts.spec.ts`: in the class doc comment, `the route host, count-up,` /
`draw-in and flash record every animation they START.` becomes `draw-in and flash record every animation they
START.`; replace the body of `it('logs starts in order and counts them by kind', …)` with:

```ts
    starts.record('draw-in', 'time-series:Equity curve');
    starts.record('flash', 'flash');
    starts.record('flash', 'flash');
    expect(starts.entries()).toEqual([
      { kind: 'draw-in', key: 'time-series:Equity curve' },
      { kind: 'flash', key: 'flash' },
      { kind: 'flash', key: 'flash' },
    ]);
    expect(starts.count('flash')).toBe(2);
    expect(starts.count('draw-in')).toBe(1);
```

and in `it('clears', …)` both `'entrance'` become `'draw-in'`. After `it('clears', …)` add:

```ts
  it('knows only the two motions that still start: draw-in and flash (v277 §2.6, correction 10)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/ui/motion/motion-starts.ts'), 'utf8');
    expect(src).toContain("export type MotionStartKind = 'draw-in' | 'flash';");
  });
```

with `import { readFileSync } from 'node:fs';` and `import { join } from 'node:path';` added to the imports.

`frontend/src/app/ui/motion-css.spec.ts`:

- `import { readFileSync } from 'node:fs';` becomes `import { existsSync, readFileSync } from 'node:fs';`.
- In `KEYFRAMES` delete the comment `// v256 §1: a later count change glows` and the line `'sb-count-glow-up', 'sb-count-glow-down',`.
- In `describe('no will-change from v256 (spec v256 §1)')` delete `'src/app/ui/motion/count-up.ts',` from `TOUCHED`.
- Replace the whole `describe('count-change glow (v256 §1)', …)` block, with the comment above it, by:

```ts
/* v277 §2.6, correction 10: count-up is gone. The four figure hosts print their value and tint a change
 * through sbFlash (V277-43); the glow that marked a counted change went with it. */
describe('count-up removed (v277 §2.6)', () => {
  it('leaves no count-up directive, figure parser, glow keyframe or glow rule', () => {
    for (const path of ['src/app/ui/motion/count-up.ts', 'src/app/ui/motion/figure-text.ts']) {
      expect(existsSync(join(process.cwd(), path)), path).toBe(false);
    }
    expect(MOTION).not.toContain('count-glow');
  });

  it('leaves no reader anywhere', () => {
    const readers = allSources()
      .filter(({ source }) => /sbCountUp|\bCountUp\b|count-glow|motion\/figure-text/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
});
```

`frontend/src/app/ui/tokens.spec.ts`:

- In `REQUIRED` delete `'--dur-count',`.
- In `describe('v168 §1, v253 §1: motion tokens', …)`: the doc comment's `--dur-count and --dur-draw stay in tier 3`
  becomes `--dur-draw stays in tier 3`; `DURATIONS` loses `'--dur-count': '900ms',`; the `NEW` array in
  `it('puts every new v168 token inside the tier-3 block', …)` loses `'--dur-count', `; after
  `it('deletes --motion-scale: declared nowhere, read nowhere', …)` add:

```ts
  it('deletes --dur-count with count-up: declared nowhere, read nowhere (v277 §2.6)', () => {
    expect(CSS).not.toMatch(/^\s*--dur-count:/m);
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes('--dur-count'))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion/motion-starts.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/tokens.spec.ts`
Expected: FAIL — `MotionStartKind` still lists `entrance` and the count kinds; `count-up.ts` and `figure-text.ts`
exist and `_motion.scss` still declares the glow; `--dur-count` is declared.

- [ ] **Step 3: Delete count-up and its glow**

`git rm frontend/src/app/ui/motion/count-up.ts frontend/src/app/ui/motion/count-up.spec.ts frontend/src/app/ui/motion/figure-text.ts frontend/src/app/ui/motion/figure-text.spec.ts`

`frontend/src/app/ui/motion/motion-starts.ts`: the type becomes `export type MotionStartKind = 'draw-in' | 'flash';`
and its doc comment's `recorded by the route host, count-up, draw-in and` / `flash` becomes `recorded by draw-in and flash`.

`frontend/src/styles/_motion.scss`: delete the `/* v256 §1 count-change glow. CountUp (ui/motion/count-up.ts) puts … */`
comment, both `@keyframes sb-count-glow-*` and both `.count-glow-*` rules; in the reduced-motion header list delete
` *   count-change glow (v256) no CSS line: colour only, it stays`.

- [ ] **Step 4: The token, its fixture and the comments**

`frontend/src/styles/_tokens.scss`: delete `  --dur-count: 900ms;   /* first count-up */`; in the motion comment,
`changed: the cell flash and the count-up on a change.` becomes `changed: the cell flash.` and
`   *   --dur-count, --dur-draw (tier 3): count-up, draw-in` becomes `   *   --dur-draw (tier 3): draw-in`.

`frontend/src/test-setup.ts`: `` `MotionService.animate()` is false, so count-up text is final after one `` /
`detectChanges(), draw-in never clips, exits close at once.` becomes `` `MotionService.animate()` is false, so draw-in `` /
`never clips and exits close at once.`. `frontend/src/app/ui/motion/motion.service.ts`:
`Count-up, draw-in and the exit helper read it;` becomes `Draw-in and the exit helper read it;`.

Regenerate the fixture: `python scripts/dev/dump_tokens.py`; then `python scripts/dev/dump_tokens.py --check` exits 0
and `git diff --stat tests/charts/resolved_tokens.json` shows one line removed (`"dur-count"`).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion/motion-starts.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/ui/motion/draw-in.spec.ts --include src/app/ui/motion/route-entry.service.spec.ts --include src/app/ui/chart/time-series.spec.ts`
Then: `python -m pytest tests/dev/test_dump_tokens.py -q`
Expected: PASS. `git grep -n "sbCountUp\|count-up\|count-glow\|dur-count\|'entrance'\|count-first\|count-change" -- frontend/src`
prints only the gate patterns written in Step 1. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/motion/motion-starts.ts frontend/src/app/ui/motion/motion-starts.spec.ts \
  frontend/src/app/ui/motion/motion.service.ts frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts \
  frontend/src/styles/_tokens.scss frontend/src/app/ui/tokens.spec.ts frontend/src/test-setup.ts tests/charts/resolved_tokens.json
git commit -m "feat(ui): count-up deleted with its glow, --dur-count and its start kinds (v277 V277-43b)"
```

### Task V277-44: Tab slide removed

**Model:** haiku — a directive deleted with its bindings, CSS, keyframes, tests and one audit case; every edit is a named deletion below, no design.

**Files:**
- Delete: `frontend/src/app/ui/motion/tab-slide.ts`, `frontend/src/app/ui/motion/tab-slide.spec.ts` (with them go
  `Travel` and `travelOf`, which V277-38 moved in)
- Modify (the nine hosts, under `frontend/src/app/workspaces/`): `analytics/analytics.ts`, `calendar/day/calendar-day.ts`,
  `dashboard/panels/market-movers.ts`, `dashboard/positions-table.ts`, `gallery/gallery.ts`, `reports/reports.ts`,
  `system/system.ts`, `trades/trade-detail.ts`, `watchlist/watchlist.ts`
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`
- Modify (outside the ledger row, reported; their slide tests go with the feature): `analytics/analytics.spec.ts`,
  `calendar/day/calendar-day.spec.ts`, `dashboard/panels/market-movers.spec.ts`, `dashboard/positions-table.spec.ts`,
  `gallery/gallery.spec.ts`, `reports/reports.spec.ts`, `system/system.spec.ts`, `trades/trade-detail.spec.ts`,
  `watchlist/watchlist.spec.ts` (under `frontend/src/app/workspaces/`)
- Modify (outside the ledger row, reported; the audit's tab-slide case holds `sb-slide-from-right`, and
  `layout-audit-lib.test.mjs` fails a held keyframe `_motion.scss` no longer declares):
  `frontend/scripts/layout-audit-lib.mjs`, `frontend/scripts/layout-audit.mjs`, `frontend/scripts/layout-audit-lib.test.mjs`

**Interfaces:**
- Consumes (V277-38): `tab-slide.ts` exports `TabSlide`, `type Travel`, `travelOf`; `motion-css.spec.ts` holds
  `describe('tab slide (v256 §1); no tab indicator (v277 §2.5)', …)` with
  `it('declares no tab or segment indicator: the selected element draws its own state (v277 §2.5)', …)`.
  (V277-43b) `motion-css.spec.ts` imports `existsSync`. (V277-42) the same workspace files carry `emptyWhen`.
- Produces: no `sbTabSlide`, `.sb-tab-slide`, `slide-left`/`slide-right`, `data-travel`, `sb-slide-from-left`/`-right`
  anywhere; `MID_MOTION_CASES` = `page-enter`, `row-insert` (V277-45b removes `page-enter`, V277-46 `row-insert`,
  V277-51 fills the list with the surviving motions).

§2.6 removes "page and tab slides … with their directives, tokens, keyframes and tests"; correction 7 adds the
tab indicator slide (gone in V277-38). A new tab's content now swaps in place.

- [ ] **Step 1: Write the failing test**

`frontend/src/app/ui/motion-css.spec.ts`:

- In `KEYFRAMES` delete `'sb-slide-from-left', 'sb-slide-from-right',` (the `sb-enter-up` entry on that line stays
  until V277-45b).
- Replace the comment above `describe('tab slide (v256 §1); no tab indicator (v277 §2.5)', …)` with
  `/* v277 §2.5, §2.6: the selected tab draws its own underline, and a new tab's content swaps in place. */` and
  rename the describe `'no tab indicator, no tab slide (v277 §2.5, §2.6)'`. Inside it keep the indicator test,
  delete `const frames …`, `const COMPILED …` and the tests `'clips the tab body so a slide never widens the page,
  keeping halos and focus rings visible'`, `'slides 12px on a phone'`, `'slides in from the side of travel by
  --slide-dx, on transform and opacity only'` and `'under reduced motion swaps the tab content in place'`, and add:

```ts
  it('declares no tab slide: no clipping host, no slide keyframe, no directive, no reader', () => {
    expect(existsSync(join(process.cwd(), 'src/app/ui/motion/tab-slide.ts'))).toBe(false);
    expect(MOTION).not.toMatch(/sb-tab-slide|sb-slide-from-|slide-(?:left|right)/);
    const readers = allSources()
      .filter(({ source }) => /sbTabSlide|\bTabSlide\b|slideOrder|data-travel/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
```

- In `describe('no will-change from v256 (spec v256 §1)')` delete `'src/app/ui/motion/tab-slide.ts',` from `TOUCHED`.

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts`
Expected: FAIL — `tab-slide.ts` exists, `_motion.scss` declares `.sb-tab-slide` and both keyframes, nine workspaces
read `sbTabSlide`.

- [ ] **Step 3: Delete the directive, its CSS and its bindings**

`git rm frontend/src/app/ui/motion/tab-slide.ts frontend/src/app/ui/motion/tab-slide.spec.ts`

`frontend/src/styles/_motion.scss`: delete the comment `/* The tab body ([sbTabSlide]) clips its sliding children: … */`,
the `.sb-tab-slide { … }` rule, the `@include phone { .sb-tab-slide { --slide-dx: 12px; } }` block, both
`@keyframes sb-slide-from-*`, both `.sb-tab-slide > .slide-*` rules, the reduced-motion line
`  :root .sb-tab-slide > .slide-right, :root .sb-tab-slide > .slide-left { animation: none; }` and the header-list
line ` *   tab body slide (v256)    none: the new tab's content swaps in place`.

In each host: delete the `import { TabSlide } from '…/ui/motion/tab-slide';` line, `TabSlide` from `imports: [...]`,
the attributes `[sbTabSlide]="…"` and `[slideOrder]="…"` from the wrapping element (the element and its class stay),
and the field that only fed `slideOrder`:

| File | Element keeps | Field deleted |
|---|---|---|
| `analytics/analytics.ts` | `<div page-primary class="tab-body">` | `tabOrder` (the `computed`) |
| `dashboard/panels/market-movers.ts` | `<div class="movers-pane">` | `tabOrder` |
| `dashboard/positions-table.ts` | `<div class="positions-pane">` | `tabOrder`, and the module const `POSITION_TAB_ORDER` |
| `gallery/gallery.ts` | `<div data-demo-body>` | `demoTabOrder` |
| `reports/reports.ts` | `<div page-primary class="report-body">` | `tabOrder` |
| `system/system.ts` | `<div page-primary class="tab-body">` | `tabOrder` |
| `trades/trade-detail.ts` | `<div class="tab-pane">` | `tabOrder` |
| `watchlist/watchlist.ts` | `<div page-primary class="tab-body">` | `tabOrder` |

`calendar/day/calendar-day.ts`: the wrapper existed only for the slide, so it goes: delete the two-line comment
`<!-- v256 §1: wrap the scroller, never sit on it: … -->`, make
`<div class="breakdown-slide" [sbTabSlide]="dimension()" [slideOrder]="tabOrder"><div class="table-wrap"><table class="breakdown">`
read `<div class="table-wrap"><table class="breakdown">`, make the matching `</table></div></div>` read
`</table></div>`, and delete the field `tabOrder`.

`gallery/gallery.ts`, the three demo paragraphs under `data-demo-body` become:
`History: the body swaps in place; only the underline moved.`,
`Notes: nothing slides; the selected tab carries the state.` and
`Positions: pick another tab and its content replaces this one at once.`

Then `git grep -n "tabOrder\|TabSlide\|slideOrder\|breakdown-slide" -- frontend/src/app ':!*.spec.ts'` prints nothing.

- [ ] **Step 4: Delete the slide tests**

Each is deleted whole, with its comment line above and the helpers only it uses (`settleSlide`, `body`, `pane`,
`slide`, `pick`):

- `analytics/analytics.spec.ts`: `describe('Analytics tab body slides (v256 §1)', …)`.
- `calendar/day/calendar-day.spec.ts`: `describe('CalendarDayPage breakdown slides (v256 §1)', …)`.
- `dashboard/panels/market-movers.spec.ts`: `describe('market movers list slides (v256 §1)', …)`.
- `reports/reports.spec.ts`: `describe('Reports tab body slides (v256 §1)', …)`.
- `system/system.spec.ts`: `describe('System tab body slides (v256 §1)', …)`.
- `trades/trade-detail.spec.ts`: `describe('TradeDetail tab body slides (v256 §1)', …)`.
- `watchlist/watchlist.spec.ts`: `describe('Watchlist tab body slides (v256 §1)', …)`.
- `dashboard/positions-table.spec.ts`: inside its describe, the comment `/* v256 §1: the table body slides … */`,
  `const pane = …`, and the four tests `'wraps only the table body in the clipping slide host'`, `'slides the same
  body in from the right for Closed and from the left for Pending'`, `'slides nothing when the open tab is clicked
  again'`, `'slides a block box: sb-async is display block'`.
- `gallery/gallery.spec.ts`: `it('slides the tab body in from the side of travel', …)` becomes:

```ts
  it('swaps the tab body in place: no slide host, no travel, no slide class (v277 §2.6)', () => {
    const tabs = demo().querySelectorAll<HTMLButtonElement>('sb-tab-bar button[role=tab]');
    expect(tabs).toHaveLength(3);
    tabs[1].click();
    settle();
    const body = demo().querySelector<HTMLElement>('[data-demo-body]')!;
    expect(body.classList.contains('sb-tab-slide')).toBe(false);
    expect(body.hasAttribute('data-travel')).toBe(false);
    const panel = body.querySelector(':scope > [data-demo-panel=two]')!;
    expect(panel.className).not.toMatch(/slide-/);
  });
```

Then `git grep -n "sb-tab-slide\|data-travel\|slide-right\|slide-left" -- frontend/src` prints only the two
gate tests (`motion-css.spec.ts`, `gallery.spec.ts`).

- [ ] **Step 5: The audit's tab-slide case**

`frontend/scripts/layout-audit-lib.mjs`: in `MID_MOTION_CASES` delete the line
`Object.freeze({ id: 'tab-slide', route: '/insights/analytics?tab=attribution', animations: Object.freeze(['sb-slide-from-right']) }),`;
in its doc comment delete the sentence `The tab slide starts on the` / `route's path and clicks the tab its \`tab=\` query names.`

`frontend/scripts/layout-audit.mjs`: in `MOTION_STARTS` delete the `'tab-slide': async (page, kase, opts, width) => { … },`
entry; if `git grep -n "routePathOf" -- frontend/scripts/layout-audit.mjs` then shows only the import, delete
`routePathOf` from that import. In the header comment, `the run also holds three in-page motions per width` becomes
`the run also holds two in-page motions per width`, and `, a tab slide (the Attribution tab on /insights/analytics,`
/ `holding sb-slide-from-right)` is deleted.

`frontend/scripts/layout-audit-lib.test.mjs`, in `describe('v256 mid-motion cases …')`:

- `'MID_MOTION_CASES: page enter, tab slide, row insert, in that order, all frozen'` becomes
  `'MID_MOTION_CASES: page enter, row insert, in that order, all frozen'`, its ids `['page-enter', 'row-insert']`.
- In `'each case holds the keyframe its motion runs'` delete `'tab-slide': ['sb-slide-from-right'],`.
- `'the tab slide starts on the page-enter page and lands on its Attribution tab; rows insert on /ui'` becomes:

```js
  test('the page enter lands on /insights/analytics; rows insert on /ui', () => {
    const [pageEnter, rowInsert] = MID_MOTION_CASES;
    assert.equal(pageEnter.route, '/insights/analytics');
    assert.equal(rowInsert.route, '/ui');
  });
```

- In `'the hooks the driver clicks exist: …'` rename it `'the hook the driver clicks exists: the gallery demo button'`
  and delete its two `analytics` lines.
- In `'motionCaseShot names one viewport shot per case, width and theme'`, `motionCaseShot('tab-slide', 1440, 'navy')`
  and its expected `'tab-slide@1440-navy-motion.png'` become `'page-enter'` and `'page-enter@1440-navy-motion.png'`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/workspaces/calendar/day/calendar-day.spec.ts --include src/app/workspaces/dashboard/panels/market-movers.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/reports/reports.spec.ts --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 7: Look at it**

At 1440 and 390, switch tabs on Analytics, System, a trade's detail and the Dashboard positions table: the new
content replaces the old at once, the underline marks the chosen tab, and the page never scrolls sideways.

- [ ] **Step 8: Commit**

```bash
git rm frontend/src/app/ui/motion/tab-slide.ts frontend/src/app/ui/motion/tab-slide.spec.ts
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts \
  frontend/src/app/workspaces/analytics/analytics.ts frontend/src/app/workspaces/analytics/analytics.spec.ts \
  frontend/src/app/workspaces/calendar/day/calendar-day.ts frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts \
  frontend/src/app/workspaces/dashboard/panels/market-movers.ts frontend/src/app/workspaces/dashboard/panels/market-movers.spec.ts \
  frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts \
  frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts \
  frontend/src/app/workspaces/reports/reports.ts frontend/src/app/workspaces/reports/reports.spec.ts \
  frontend/src/app/workspaces/system/system.ts frontend/src/app/workspaces/system/system.spec.ts \
  frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts \
  frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts \
  frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(ui): tab content swaps in place; the tab slide is deleted (v277 V277-44)"
```

# Phase 19: Route cross-fade and page enter removed

### Task V277-45: Route cross-fade removed

**Model:** sonnet — a router feature and its hook module deleted, with the CSS and gates that only it used; touches app bootstrap, so a careful pass.

**Files:**
- Modify: `frontend/src/app/app.config.ts`
- Delete: `frontend/src/app/routing/view-transitions.ts`, `frontend/src/app/routing/view-transitions.spec.ts`
- Modify: `frontend/src/app/routing/route-loading.service.ts` (one doc comment; `entering()` is V277-45b's)
- Modify: `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`, `frontend/src/app/ui/motion-home.spec.ts`
- Modify (outside the ledger row, reported): `tests/.audit-keep.toml` (its `[keep]` entry names a test in the deleted
  `view-transitions.spec.ts`)

**Interfaces:**
- Consumes (V277-44): `motion-css.spec.ts` and `_motion.scss` as V277-44 left them.
- Produces: `provideRouter(routes, withComponentInputBinding(), withRouterConfig({ onSameUrlNavigation: 'reload' }))`;
  no `::view-transition-*` rule and no `view-transition-name` anywhere under `frontend/src`; `isBackgroundRefresh`
  and `BACKGROUND_REFRESH_INFO` unchanged (the route bar, the resolver, the Dashboard and `RouteEntryService` still
  read them). V277-45b edits the same spec and style files next; V277-51 retires the audit's view-transition pause.

§2.6: "The route cross-fade goes too (`withViewTransitions` and what only it uses)." What only it uses: the hook
module `routing/view-transitions.ts` (`routePath`, `skipsTransition`, `onViewTransitionCreated`), the
`::view-transition-*` rules and the route bar's `view-transition-name`. A route change now paints the new page at
once; the route bar (`sb-load-bar.route-bar`) still marks a slow load.

The layout audit's `--mid-transition` run (`frontend/scripts/layout-audit.mjs`, `catchViewTransitions`) finds no view
transition to pause from this commit on and reports `transition` per route; it is run by hand, not by CI, and
V277-51 re-points it. No test reads it in between.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/motion-home.spec.ts`: after `describe('the OS reduced-motion setting (spec v253 D1)', …)` add:

```ts
/* v277 §2.6: no route cross-fade. A new page paints at once; the route bar alone marks a slow load. */
describe('no route cross-fade (v277 §2.6)', () => {
  const CROSS_FADE = /::view-transition|view-transition-name|withViewTransitions|startViewTransition/;

  it('leaves no view transition, rule or hook anywhere in the app', () => {
    const offenders = sourceFiles()
      .filter(({ source }) => CROSS_FADE.test(uncomment(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
    expect(existsSync(join(SRC, 'app/routing/view-transitions.ts'))).toBe(false);
  });

  it('keeps the router reloading the same URL, which the live refresh needs', () => {
    const config = readFileSync(join(SRC, 'app/app.config.ts'), 'utf8');
    expect(config).toContain("withRouterConfig({ onSameUrlNavigation: 'reload' })");
  });
});
```

and its first import becomes `import { existsSync, readFileSync, readdirSync } from 'node:fs';`.

`frontend/src/app/shell/shell.spec.ts`: replace
`it('names the route bar for view transitions, on the edge opposite the scan strip (source text)', …)` with:

```ts
  it('puts the route bar on the edge opposite the scan strip, named for no transition (v277 §2.6, source text)', () => {
    const css = componentCss('app/shell/shell.ts');
    expect(ruleBody(css, '.topbar > .route-bar')).toContain('inset: 0 0 auto;');
    expect(css).not.toContain('view-transition-name');
    expect(ruleBody(css, '.topbar > sb-scan-progress')).toContain('inset: 100% 0 auto 0;');
    expect(css).not.toMatch(/route-loading-(?:overlay|mark)|sb-route-spin/);
  });
```

`frontend/src/app/ui/motion-css.spec.ts`: delete `describe('route view transitions (v253 §4)', …)` with its comment
line `/* Spec v253 §4, D5: routes cross-fade; the route bar keeps moving through it. */` (the `sb-route-spin` check
inside it stays covered: shell.spec above still forbids the name). In
`describe('the one reduced-motion block (v253 §1)', …)`, `it('starts every selector at :root', …)`: the regex
`/^:root(?: |::view-transition-)/` becomes `/^:root /`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-home.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: FAIL — `app.config.ts`, `view-transitions.ts`, `_motion.scss` and `shell.component.scss` still hold the
cross-fade; the reduced block still has `:root::view-transition-*` selectors, which the narrowed regex rejects.

- [ ] **Step 3: Unwire and delete the cross-fade**

`frontend/src/app/app.config.ts`:

- delete `  withViewTransitions,` from the `@angular/router` import list and the line
  `import { onViewTransitionCreated } from './routing/view-transitions';`;
- delete the comment line `    // v253 §4 (D5): routes cross-fade (routing/view-transitions.ts).`;
- `provideRouter` becomes:

```ts
    provideRouter(
      routes,
      withComponentInputBinding(),
      withRouterConfig({ onSameUrlNavigation: 'reload' }),
    ),
```

`git rm frontend/src/app/routing/view-transitions.ts frontend/src/app/routing/view-transitions.spec.ts`

`frontend/src/app/routing/route-loading.service.ts`: the doc comment
`/** True only for BACKGROUND_REFRESH_INFO's shape; the view-transition hook reads it too (v253 §4). */` becomes
`/** True only for BACKGROUND_REFRESH_INFO's shape; the route resolver and the Dashboard read it too. */`.

`frontend/src/styles/_motion.scss`: delete the comment `/* Route cross-fade (v253 §4). The route bar: no old image, a live new one. */`
and the five rules under it (`::view-transition-old(root),` through `::view-transition-new(route-bar) { animation: none; }`);
inside `@media (prefers-reduced-motion: reduce)` delete the three lines `  :root::view-transition-group(*),`,
`  :root::view-transition-old(*),`, `  :root::view-transition-new(*) { animation: none !important; }`. If the file
header still mentions the route cross-fade, delete that phrase.

`frontend/src/app/shell/shell.component.scss`: the two lines become

```scss
/* v253 §3: on the bar's top edge (the scan strip hangs from its bottom). */
.topbar > .route-bar { position: absolute; inset: 0 0 auto; z-index: 2; }
```

`tests/.audit-keep.toml`: delete the line
`"frontend/src/app/routing/view-transitions.spec.ts::view transitions (v253 §4, D5) > is wired into the router, first paint left alone (source text)" = "contract: same shape, different behaviour"`.

Then `git grep -n "view-transition\|ViewTransition" -- frontend/src` prints only the gate pattern in
`motion-home.spec.ts` and the assertion in `shell.spec.ts`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-home.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/routing/route-loading.service.spec.ts --include src/app/routing/route-resolver.spec.ts --include src/app/routing/route-refresh.service.spec.ts --include src/app/auth/forbidden.interceptor.spec.ts --include src/app/ui/density.service.spec.ts --include src/app/ui/theme.service.spec.ts`
Then: `python -m pytest tests/dev/test_audit_protect.py -q`
Expected: PASS (the three `app.config.ts` readers still find what they pin). `git grep -nP "\x08" -- frontend/src
frontend/scripts` prints nothing.

- [ ] **Step 5: Look at it**

In a production build (`ng serve` keeps view transitions off in some browsers, so check a built bundle when one is
at hand) at 1440 and 390: clicking from Dashboard to Trades swaps the page at once, with no fade; a slow route still
shows the thin route bar on the top edge, and the scan strip still hangs from the bottom edge.

- [ ] **Step 6: Commit**

```bash
git rm frontend/src/app/routing/view-transitions.ts frontend/src/app/routing/view-transitions.spec.ts
git add frontend/src/app/app.config.ts frontend/src/app/routing/route-loading.service.ts \
  frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/styles/_motion.scss \
  frontend/src/app/ui/motion-css.spec.ts frontend/src/app/ui/motion-home.spec.ts tests/.audit-keep.toml
git commit -m "feat(ui): routes swap without a cross-fade; withViewTransitions and its hook deleted (v277 V277-45)"
```

### Task V277-45b: Page enter and stagger removed

**Model:** sonnet — a service loses a timer signal, the shell loses the attribute it drove, and the keyframe, two tokens, their gates, the token fixture and one audit case follow; exact edits below.

**Files:**
- Modify: `frontend/src/app/routing/route-loading.service.ts`, `frontend/src/app/routing/route-loading.service.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`
- Modify: `frontend/src/styles/_tokens.scss`, `frontend/src/app/ui/tokens.spec.ts`
- Modify (outside the ledger row, reported): `tests/charts/resolved_tokens.json` (regenerated; it holds `dur-enter`
  and `stagger`); `frontend/scripts/layout-audit-lib.mjs`, `frontend/scripts/layout-audit.mjs`,
  `frontend/scripts/layout-audit-lib.test.mjs` (the audit's page-enter case holds `sb-enter-up`)

**Interfaces:**
- Consumes (V277-45): `_motion.scss`, `motion-css.spec.ts`, `shell.spec.ts` and `route-loading.service.ts` as it left
  them. (V277-44) `MID_MOTION_CASES` = `page-enter`, `row-insert`.
- Produces: `RouteLoadingService` with `pending`, `visible`, `label` only (no `entering()`, no `ROUTE_ENTER_MS`, no
  `NavigationStart` handling); no `[data-route-enter]` attribute or rule; no `sb-enter-up`; tokens `--dur-enter` and
  `--stagger` deleted; `MID_MOTION_CASES` = `row-insert` alone (V277-46 removes it with row motion; V277-51 fills the
  list with drawer, sheet, popover, dialog and toast).

(Split from V277-45 for the 20 KB cap.) §2.6 removes "staggered entrances" and page slides; correction 7 deletes
`--dur-enter` and `--stagger` with their pins.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/routing/route-loading.service.spec.ts`: delete `describe('entering (v253 §4)', …)` whole; in the
imports drop `NavigationStart` and `ROUTE_ENTER_MS`; after `it('exports the background-refresh predicate, strict on its one shape', …)` add:

```ts
  it('keeps no entrance window: a new route paints at once (v277 §2.6, source text)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/routing/route-loading.service.ts'), 'utf8');
    expect(src).not.toMatch(/entering|ROUTE_ENTER_MS|NavigationStart/);
  });
```

`frontend/src/app/shell/shell.spec.ts`: delete `it('marks the outlet host while a new route is entering, and only then (v256 §1)', …)`;
in `it('draws the route bar on the top bar while a route is pending, and dims the workspace (v253 §3)', …)` the fake
becomes `{ visible: signal(false), label: signal('Loading Trades') }`; after that test add:

```ts
  it('routes into the outlet host with no entrance attribute (v277 §2.6, source text)', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/shell/shell.html'), 'utf8')).not.toContain('data-route-enter');
  });
```

`frontend/src/app/ui/motion-css.spec.ts`:

- In `KEYFRAMES` delete the comment `// v256 §1: a new route's sb-page sections fade up in order` and the entry
  `'sb-enter-up',` (V277-44 left it alone on that line).
- Replace the comment `/* Spec v256 §1 "Page enter": … */`, the constants `STAGGER_STEPS`, `PAGE_SECTIONS`,
  `ENTER_TARGET` and the whole `describe('page enter (v256 §1)', …)` with:

```ts
/* v277 §2.6: no staggered entrance. A new route's sections appear at once. */
describe('no page enter (v277 §2.6)', () => {
  it('declares no entrance keyframe, rule or stagger', () => {
    expect(keyframeList(MOTION).map(([name]) => name)).not.toContain('sb-enter-up');
    expect(MOTION).not.toMatch(/data-route-enter|--stagger|--dur-enter/);
  });

  it('leaves no reader of the entrance anywhere', () => {
    const readers = allSources()
      .filter(({ source }) => /data-route-enter|\bentering\(\)|ROUTE_ENTER_MS/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
});
```

`frontend/src/app/ui/tokens.spec.ts`:

- In `REQUIRED` delete `'--dur-enter',` and `'--stagger',`; the comment above them,
  `// v168 §1, motion (tier 3); v253 §1 deleted --motion-scale and re-added` /
  `// --dur-enter (v195 had deleted it), with --dur-glow and --stagger`, becomes
  `// v168 §1, motion (tier 3); v253 §1 deleted --motion-scale and added --dur-glow`.
- In `describe('v168 §1, v253 §1: motion tokens', …)`: `DURATIONS` loses `'--dur-enter': '450ms',` and
  `'--stagger': '60ms',`; delete `it('fits the 5-step stagger cap (300ms) inside the entrance (spec §1)', …)`; in
  `it('reaches jsdom as plain values, and the scale not at all', …)` delete the `--dur-enter` and `--stagger` lines;
  after the `--dur-count` test V277-43b added, add:

```ts
  it.each(['--dur-enter', '--stagger'])('deletes %s with the page enter: declared nowhere, read nowhere (v277 §2.6)', (name) => {
    expect(CSS).not.toMatch(new RegExp(`^\\s*${name}:`, 'm'));
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes(name))
      .map(({ name: file }) => file);
    expect([...new Set(readers)]).toEqual([]);
  });
```

- In `describe('v195 §1.2: decoration tokens deleted, 120ms transitions', …)` delete the comment line
  `  // --dur-enter came back in v253 §1.`

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/routing/route-loading.service.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/tokens.spec.ts`
Expected: FAIL — the service still has `entering`, the shell still binds `data-route-enter`, `_motion.scss` still
declares `sb-enter-up` and its staggered rules, both tokens are declared.

- [ ] **Step 3: The service and the shell**

`frontend/src/app/routing/route-loading.service.ts`:

- the router import becomes
  `import { NavigationCancel, NavigationEnd, NavigationError, ResolveEnd, ResolveStart, Router } from '@angular/router';`;
- delete `/** How long a new route counts as entering: … */` and `export const ROUTE_ENTER_MS = 450 + 5 * 60;`;
- in the class delete `_entering`, its doc comment and `entering`, `enterTimer`, `background`, `lastPath`, and the
  method `enter` with its doc comment;
- `onEvent` becomes:

```ts
  private onEvent(event: unknown): void {
    if (event instanceof ResolveStart) this.start(event.state.root);
    if (event instanceof ResolveEnd || event instanceof NavigationEnd || event instanceof NavigationCancel || event instanceof NavigationError) this.finish();
  }
```

`frontend/src/app/shell/shell.html`: in the `.workspace-content` div delete the attribute line
`[attr.data-route-enter]="routeLoading.entering() ? '' : null"`, closing the tag on the line before it:

```html
        <div class="workspace-content" [attr.inert]="routeLoading.visible() ? '' : null">
```

- [ ] **Step 4: The keyframe and the tokens**

`frontend/src/styles/_motion.scss`: delete the comment `/* v256 §1 page enter: a new route's sb-page sections fade up 8px … */`,
`@keyframes sb-enter-up { … }` and the six `[data-route-enter] sb-page > …` rules; inside the reduced-motion block
delete `  :root [data-route-enter] sb-page > :is(.bar, .scope, .kpis, .primary, .secondary) { animation: none; }`; in
the header list delete ` *   page enter (v256)        none: the sections appear at once`.

`frontend/src/styles/_tokens.scss`: delete `  --dur-enter: 450ms;` and `  --stagger: 60ms;`, and in the motion comment the
lines `   *   --dur-enter    v253: page and panel entrance, tab content slide` and
`   *   --stagger      v253: panel entrance step, at most 5 steps (300ms)`.

Regenerate the fixture: `python scripts/dev/dump_tokens.py`; then `python scripts/dev/dump_tokens.py --check` exits 0
and `git diff --stat tests/charts/resolved_tokens.json` shows two lines removed (`"dur-enter"`, `"stagger"`).

- [ ] **Step 5: The audit's page-enter case**

`frontend/scripts/layout-audit-lib.mjs`: in `MID_MOTION_CASES` delete
`Object.freeze({ id: 'page-enter', route: '/insights/analytics', animations: Object.freeze(['sb-enter-up']) }),`.

`frontend/scripts/layout-audit.mjs`: in `MOTION_STARTS` delete the `'page-enter': async (page, kase, opts, width) => { … },`
entry (`transitionFrom`, `appPrefix` and `navigateInApp` stay: `auditMid` uses them). In the header comment,
`the run also holds two in-page motions per width` becomes `the run also holds one in-page motion per width`, and
`a page enter (in-app navigation to` / `/insights/analytics, holding sb-enter-up)` is deleted so the sentence names
only the row insert.

`frontend/scripts/layout-audit-lib.test.mjs`, in `describe('v256 mid-motion cases …')`:

- `'MID_MOTION_CASES: page enter, row insert, in that order, all frozen'` becomes
  `'MID_MOTION_CASES: row insert alone, frozen'`, its ids `['row-insert']`.
- In `'each case holds the keyframe its motion runs'` delete `'page-enter': ['sb-enter-up'],`.
- `'the page enter lands on /insights/analytics; rows insert on /ui'` becomes:

```js
  test('rows insert on /ui', () => {
    const [rowInsert] = MID_MOTION_CASES;
    assert.equal(rowInsert.route, '/ui');
  });
```

- In `'motionCaseShot names one viewport shot per case, width and theme'`, `motionCaseShot('page-enter', 1440, 'navy')`
  and `'page-enter@1440-navy-motion.png'` become `'row-insert'` and `'row-insert@1440-navy-motion.png'`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/routing/route-loading.service.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/routing/route-refresh.service.spec.ts --include src/app/shell/route-focus.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs` and `python -m pytest tests/dev/test_dump_tokens.py -q`
Expected: PASS. `git grep -n "data-route-enter\|entering()\|ROUTE_ENTER_MS\|sb-enter-up\|--stagger\|--dur-enter" -- frontend/src frontend/scripts`
prints only the gate patterns of Step 1. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 7: Look at it**

At 1440 and 390, go from Dashboard to Analytics and to Risk: the header, scope bar, figures and panels appear
together, with no fade-up in steps; the route bar still runs on a slow load and the new page's heading still takes
focus for a screen reader.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/routing/route-loading.service.ts frontend/src/app/routing/route-loading.service.spec.ts \
  frontend/src/app/shell/shell.html frontend/src/app/shell/shell.spec.ts frontend/src/styles/_motion.scss \
  frontend/src/app/ui/motion-css.spec.ts frontend/src/styles/_tokens.scss frontend/src/app/ui/tokens.spec.ts \
  tests/charts/resolved_tokens.json frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs \
  frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(ui): new routes appear at once; page enter, stagger and their tokens deleted (v277 V277-45b)"
```
