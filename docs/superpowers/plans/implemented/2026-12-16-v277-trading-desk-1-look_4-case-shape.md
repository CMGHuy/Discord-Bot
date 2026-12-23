# v277 — Trading desk, release 1, part 4: normal case, three weights, flat corners

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§1.3 Type, §1.4 Shape and spacing, Testing and acceptance)
**Index:** [2026-12-16-v277-trading-desk-1-look_0-index.md](2026-12-16-v277-trading-desk-1-look_0-index.md) — Global Constraints, Parallelisation, task ledger and Handoff bind every task here.

Tasks V277-11, V277-12, V277-13. Line numbers are of `main` at `f1fddf08c`; parts 1–3 edit some of the same files
first, so **re-find every line by its quoted text**, never by number alone.

What this part settles that the index did not spell out:

- **Three gates, one shrinking list.** V277-11 adds `caps` (no `text-transform: uppercase`), `tracking` (no
  positive `letter-spacing`) and `weight` (no weight outside 400, 500, 600, `normal`, `inherit` or a `var()`) to
  `type-gates.spec.ts`, beside V277-10's floor gate. The rule gates run over `SOURCES` less `PENDING_V277_12`; a raw
  scan also covers templates and the `styles/` partials. A pending file must still offend, so the list cannot go
  stale. V277-12 cleans the 24 pending files and deletes the list.
- **Weight 650 counts.** Seven rules set `font-weight: 650` and one sets `--figure-weight: 700`. The `weight`
  gate catches both, so these files join the two tasks beyond the brief's lists: `intraday-pill`, `regime-banner`
  (V277-11); `intraday-flips`, `benchmark` (V277-12). Every 650 and 700 becomes 600. The bold Benchmark tile keeps
  its accent outline as its only mark.
- **The chip's `caps` input is deleted** with its `.caps` rule: once nothing uppercases, the input does nothing.
  V277-11 deletes the rule; V277-11b (split for the 20 KB cap) deletes the input and its seven `[caps]="false"`
  bindings.
- **Lower-case words that leaned on capitals** are typed in sentence case: `mkt` → `Mkt`, `state` → `State`,
  `admin` → `Admin`, `all-time` → `All-time` (V277-11); `fallback` → `Fallback`, `thin` → `Thin`,
  `last scan` → `Last scan` (V277-12). A search of the templates found no acronym written in lower case.
  Labels that come from data are shown as the API sends them.
- **`text-styles.spec.ts` moves to V277-12**, because its `.sb-label` pin reads `styles.scss`. `metric-card.spec.ts`
  needs no edit: it already pins `var(--figure-weight)` and "not 700".
- **Corners are 3px at every width.** The phone/tablet `--panel-radius: 12px` block is deleted. `--section-gap` is
  declared once (12px). The touch block stops restating `--panel-pad` and `--section-gap`. The comfortable density
  keeps its own `--panel-pad: var(--space-20)` and cell padding (spec: "Cell padding does not change").
- V277-13 also rewrites `spacing-contexts.spec.ts`, the radius pin in `primitives.spec.ts` and the Density palette
  sub ("34px rows on desktop", with a new pin in `palette-items.spec.ts`), and regenerates `resolved_tokens.json`.

Phases continue from part 3: Phase 7 (normal case and weights), Phase 8 (shape and spacing).

---

# Phase 7 — Normal case and three weights

### Task V277-11: Normal case and weights: gates, shell and ui

**Model:** sonnet — three source gates with their predicates tested, then about 40 single-line SCSS edits; every edit is listed.

**Files:**
- Modify: `frontend/src/app/ui/type-gates.spec.ts` (gates `caps`, `tracking`, `weight`; `PENDING_V277_12`; the raw scan)
- Modify (SCSS): `frontend/src/app/shell/live/live-activity-section.component.scss`, `live-awaiting-section.component.scss`,
  `live-bot-section.component.scss`, `live-edge-tab.component.scss`, `live-heat-section.component.scss` (all under `shell/live/`),
  `frontend/src/app/shell/login/login.component.scss`, `frontend/src/app/shell/refresher-banner.component.scss`,
  `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shock-pill.component.scss`,
  `frontend/src/app/shell/intraday-pill.component.scss`, `frontend/src/app/shell/regime-banner.component.scss`,
  `frontend/src/app/shell/tape/tape.component.scss`, `frontend/src/app/ui/button.component.scss`,
  `frontend/src/app/ui/chart-container.component.scss`, `frontend/src/app/ui/chip.component.scss`,
  `frontend/src/app/ui/gauge.component.scss`, `frontend/src/app/ui/matrix.component.scss`,
  `frontend/src/app/ui/metric-chip.component.scss`, `frontend/src/app/ui/panel-header.component.scss`,
  `frontend/src/app/ui/timeline.component.scss`
- Modify (templates): `frontend/src/app/shell/tape/tape.ts`, `frontend/src/app/shell/login/login.html`,
  `frontend/src/app/ui/panel-header.ts`
- Modify (specs): `frontend/src/app/ui/button.spec.ts`, `frontend/src/app/ui/panel-header.spec.ts`,
  `frontend/src/app/shell/shell.spec.ts`

**Interfaces:**
- Consumes: V277-10's `type-gates.spec.ts` (the `node:fs`/`node:path` imports and the floor describe at the end);
  `allSources`, `allStyleSources`, `stripComments` (`ui/testing/all-sources.ts`); `styleRules`, `StyleRule`
  (`ui/testing/style-rules.ts`); the file's own `Gate`, `SOURCES`, `offenders`.
- Produces: `const PENDING_V277_12: readonly string[]` in `type-gates.spec.ts` (24 names), and `V277_GATES: Gate[]`
  with ids `caps`, `tracking` and `weight`. V277-12 empties and deletes the list and keeps everything else.
  The `.caps` rule leaves `chip.component.scss` here; V277-11b retires the input that still sets the class.

- [ ] **Step 1: Write the failing gates**

In `frontend/src/app/ui/type-gates.spec.ts`, change the import line
`import { allSources, stripComments } from './testing/all-sources';` to
`import { allSources, allStyleSources, stripComments } from './testing/all-sources';`, then append at the end of the
file:

```ts
/**
 * Spec v277 §1.3: normal case everywhere, and weights 400, 500 and 600 only.
 * Three more rule gates over every source:
 * - caps: no rule sets text-transform: uppercase (an acronym is typed in capitals);
 * - tracking: no rule sets a positive letter-spacing (negative heading
 *   tracking, 0 and `normal` stay legal);
 * - weight: every font-weight, every --*-weight custom property and every
 *   `font:` shorthand weight is 400, 500, 600, normal, inherit or a var().
 * A raw scan adds templates, inline styles and the styles/ partials.
 * They started (V277-11) with PENDING_V277_12, the workspace files and
 * styles.scss that still offended; V277-12 cleaned them and deleted the list.
 */
const PENDING_V277_12: readonly string[] = [
  'app/workspaces/analytics/scope-bar.component.scss',
  'app/workspaces/analytics/tabs/benchmark.component.scss',
  'app/workspaces/analytics/tabs/execution.component.scss',
  'app/workspaces/analytics/tabs/override-fidelity-panel.component.scss',
  'app/workspaces/analytics/tabs/overview.component.scss',
  'app/workspaces/analytics/tabs/pipeline.component.scss',
  'app/workspaces/analytics/tabs/runner-endings.component.scss',
  'app/workspaces/analytics/tabs/tuning.component.scss',
  'app/workspaces/calendar/calendar.component.scss',
  'app/workspaces/credit/public-credit.component.scss',
  'app/workspaces/dashboard/panels/intraday-flips.component.scss',
  'app/workspaces/dashboard/panels/watchlist-panel.component.scss',
  'app/workspaces/dashboard/trade-drawer.trade-drawer-header.component.scss',
  'app/workspaces/reports/attribution-tab.component.scss',
  'app/workspaces/reports/gates-tab.component.scss',
  'app/workspaces/risk/risk.component.scss',
  'app/workspaces/system/providers-tab.component.scss',
  'app/workspaces/system/scan-tab.component.scss',
  'app/workspaces/system/settings-tab.component.scss',
  'app/workspaces/trades/trades.component.scss',
  'app/workspaces/versions/versions.component.scss',
  'app/workspaces/watchlist/earnings-calendar.component.scss',
  'app/workspaces/watchlist/watchlist.component.scss',
  'styles.scss',
];

const UPPERCASE = /text-transform\s*:\s*uppercase/;
const TRACKING = /letter-spacing\s*:\s*\+?(\d*\.?\d+)(?:em|px|rem)\b/g;
const WEIGHT_DECL = /(?:^|[\s;{])(?:font-weight|--[\w-]*weight)\s*:\s*([^;]+)/g;
const SHORTHAND_WEIGHT = /(?:^|[\s;{])font\s*:\s*(\d+)\s/g;
const WEIGHTS = new Set(['400', '500', '600', 'normal', 'inherit']);

/** Every positive letter-spacing in `text`, as written ('0.08em'). */
const positiveTracking = (text: string) =>
  [...text.matchAll(TRACKING)].filter(([, n]) => Number(n) > 0).map(([match]) => match.replace(/^letter-spacing\s*:\s*/, ''));

/** Every weight in `text` outside 400, 500, 600, normal, inherit and a var(). */
const badWeights = (text: string) => [
  ...[...text.matchAll(WEIGHT_DECL)].map(([, value]) => value.trim()).filter((value) => !/^var\(--[\w-]+\)$/.test(value)),
  ...[...text.matchAll(SHORTHAND_WEIGHT)].map(([, value]) => value),
].filter((value) => !WEIGHTS.has(value));

const V277_GATES: Gate[] = [
  { id: 'caps', rule: 'sets no text in uppercase', offends: (rule) => UPPERCASE.test(rule.body) },
  { id: 'tracking', rule: 'sets no positive letter-spacing', offends: (rule) => positiveTracking(rule.body).length > 0 },
  { id: 'weight', rule: 'sets weights 400, 500 and 600 only', offends: (rule) => badWeights(rule.body).length > 0 },
];

describe('v277 type gates: the predicates', () => {
  const [caps, tracking, weight] = V277_GATES;
  const rules = (css: string) => styleRules('a.css', css);

  it('caps flags uppercase and passes none and lowercase', () => {
    expect(offenders(caps, rules('.a { text-transform: uppercase; }'))).toEqual(['.a']);
    expect(offenders(caps, rules('.b { text-transform: none; } .c { text-transform: lowercase; }'))).toEqual([]);
  });

  it('tracking flags positive em, px and rem, and passes negative, zero, normal and a var()', () => {
    expect(offenders(tracking, rules('.a { letter-spacing: 0.08em; } .b { letter-spacing: .5px; } .c { letter-spacing: 0.1rem; }')))
      .toEqual(['.a', '.b', '.c']);
    const legal = '.d { letter-spacing: -0.02em; } .e { letter-spacing: 0em; } .f { letter-spacing: normal; } .g { letter-spacing: var(--figure-tracking); }';
    expect(offenders(tracking, rules(legal))).toEqual([]);
  });

  it('weight flags 650, 700, bold, a heavy weight property and a heavy shorthand', () => {
    expect(offenders(weight, rules('.a { font-weight: 650; } .b { font-weight: 700; } .c { font-weight: bold; }'))).toEqual(['.a', '.b', '.c']);
    expect(offenders(weight, rules('.d { --figure-weight: 700; } .e { font: 700 var(--text-chip)/1.5 var(--font-sans); }'))).toEqual(['.d', '.e']);
  });

  it('weight passes 400, 500, 600, normal, inherit, a var() and a 600 shorthand', () => {
    const legal = '.a { font-weight: 400; } .b { font-weight: 500; } .c { font-weight: 600; } .d { font-weight: normal; } '
      + '.e { font-weight: inherit; } .f { font-weight: var(--figure-weight); } .g { --figure-weight: 600; } '
      + '.h { font: 600 var(--text-chip)/1.5 var(--font-num); } .i { font: inherit; }';
    expect(offenders(weight, rules(legal))).toEqual([]);
  });
});

const CHECKED = SOURCES.filter(({ name }) => !PENDING_V277_12.includes(name));

for (const gate of V277_GATES) {
  describe(`v277 type gate: ${gate.id}`, () => {
    for (const { name, rules } of CHECKED) {
      it(`${name} ${gate.rule}`, () => {
        expect(offenders(gate, rules)).toEqual([]);
      });
    }
  });
}

describe('v277 type gates: nothing hides from them', () => {
  const PARTIALS = allStyleSources().filter(({ name }) => name.startsWith('styles/'));
  const RAW = [...allSources(), ...PARTIALS].filter(({ name }) => !PENDING_V277_12.includes(name));

  for (const { name, source } of RAW) {
    it(`${name} writes no uppercase and no positive tracking anywhere, templates and partials included`, () => {
      const code = stripComments(source);
      expect(code).not.toMatch(UPPERCASE);
      expect(positiveTracking(code)).toEqual([]);
    });
  }

  it('reads the styles/ partials, so the raw scan reaches the token files', () => {
    expect(PARTIALS.map(({ name }) => name)).toContain('styles/_tokens.scss');
  });

  it('pends only workspace files and styles.scss', () => {
    expect(PENDING_V277_12.filter((name) => name !== 'styles.scss' && !name.startsWith('app/workspaces/'))).toEqual([]);
  });

  it('pends no file that is missing or already clean, so the list only shrinks', () => {
    const found = PENDING_V277_12.map((name) => SOURCES.find((source) => source.name === name));
    expect(PENDING_V277_12.filter((_, i) => found[i] === undefined)).toEqual([]);
    const clean = PENDING_V277_12.filter((_, i) => V277_GATES.every((gate) => offenders(gate, found[i]?.rules ?? []).length === 0));
    expect(clean).toEqual([]);
  });
});
```

- [ ] **Step 2: Run the gates to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/type-gates.spec.ts`
Expected: FAIL. The four predicate tests and the three list tests pass. The per-file gates fail for exactly the
twenty shell and ui stylesheets listed under **Files**; the raw scan fails for the eighteen of them that carry
capitals or tracking (`intraday-pill` and `regime-banner` offend only by weight). The `v240`
gates and V277-10's floor gate still pass.

- [ ] **Step 3: Clean the twenty stylesheets**

Each change deletes or rewrites one declaration line. Find the rule by its selector. Nothing else in the rule moves.

| File (under `frontend/src/app/`) | Rule | Change |
|---|---|---|
| `shell/live/live-activity-section.component.scss`, `live-awaiting-section…`, `live-bot-section…`, `live-heat-section…` | `.title` | delete `letter-spacing: 0.08em;` and `text-transform: uppercase;` |
| `shell/live/live-edge-tab.component.scss` | `.word` | delete `letter-spacing: 0.08em;` and `text-transform: uppercase;` |
| `shell/login/login.component.scss` | `.mark` | `font-weight: 700;` → `font-weight: 600;` |
| same | `.sub` | delete `text-transform: uppercase;` and `letter-spacing: 0.14em;` |
| `shell/refresher-banner.component.scss` | `.refresher-strip` | delete `letter-spacing: 0.08em;` |
| `shell/shell.component.scss` | `.brand .word` | `font-weight: 700;` → `font-weight: 600;` |
| same | `.killswitch-strip` | delete `letter-spacing: 0.08em;` |
| `shell/shock-pill.component.scss` | `.shock-pill` | `font-weight: 650;` → `font-weight: 600;`; delete `letter-spacing: 0.06em;` |
| `shell/intraday-pill.component.scss` | `.face` | `font-weight: 650;` → `font-weight: 600;` |
| `shell/regime-banner.component.scss` | `.lead`, `.intraday-seg` | `font-weight: 650;` → `font-weight: 600;` (both) |
| same | `.regime-strip .regime-toggle` | delete `letter-spacing: normal;` and `text-transform: none;` (they only undid the button's capitals) |
| `shell/tape/tape.component.scss` | `.cap`, `.shock-badge` | delete `letter-spacing: 0.06em;` and `text-transform: uppercase;` (both rules) |
| same | `.sym`, `.shock-label` | `font-weight: 650;` → `font-weight: 600;` (both) |
| `ui/button.component.scss` | `:host` | delete `text-transform: uppercase;` and `letter-spacing: 0.04em;` |
| same | `:host(.icon), :host(.danger-icon), :host(.chip), :host(.segment), :host(.link)` | delete the whole rule and the `/* v240 §3 (index Decision 6): doctena uppercases its text buttons only. …*/` comment above it |
| `ui/chart-container.component.scss` | `figcaption` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `ui/chip.component.scss` | `.caps` | delete the whole rule and its comment `/* The .sb-label spacing, for the same reason: capitals need air. */` |
| `ui/gauge.component.scss` | `.label` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `ui/matrix.component.scss` | `th` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `ui/metric-chip.component.scss` | `.label` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `ui/panel-header.component.scss` | `.n, .all-time` | delete `letter-spacing: 0.06em;` and `text-transform: uppercase;` |
| `ui/timeline.component.scss` | `.badge` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |

Then check that none is left:

```bash
git grep -nE "text-transform: uppercase|letter-spacing: \+?0?\.[0-9]|font-weight: (650|700)" -- frontend/src/app/shell frontend/src/app/ui
```

Expected: no output.

- [ ] **Step 4: Type the words that leaned on capitals**

- `frontend/src/app/shell/tape/tape.ts`: `<div class="cap">mkt</div>` → `<div class="cap">Mkt</div>`, and
  `<span class="shock-cap">state</span>` → `<span class="shock-cap">State</span>`.
- `frontend/src/app/shell/login/login.html`: `<p class="sub">admin</p>` → `<p class="sub">Admin</p>`.
- `frontend/src/app/ui/panel-header.ts`: `<span class="all-time">all-time</span>` → `<span class="all-time">All-time</span>`.

- [ ] **Step 5: Rewrite the specs that named the old rules**

`frontend/src/app/ui/button.spec.ts`: replace the comment that begins `/* v240 §3 and index Decision 6: a text button reads
UPPERCASE` and the whole `describe('v240: uppercase text buttons', …)` with:

```ts
/* v277 §1.3: a button reads its label as typed, at weight 600, with no
 * tracking. v240's uppercase text buttons and the reset rule that kept
 * icon controls, chips, segments and links in mixed case are gone. */
describe('v277: buttons in normal case', () => {
  const body = (selector: string) =>
    styleRules('button.css', SOURCE_CSS).find((rule) => rule.selector === selector)?.body ?? '';

  it('sets every button at weight 600 on :host, in normal case', () => {
    const host = body(':host');
    expect(host).toContain('font-weight: 600;');
    expect(host).not.toContain('text-transform');
    expect(host).not.toContain('letter-spacing');
  });

  it('sets text-transform and letter-spacing in no rule, so no variant drifts into capitals', () => {
    const setters = styleRules('button.css', SOURCE_CSS)
      .filter((rule) => /text-transform:|letter-spacing:/.test(rule.body))
      .map((rule) => rule.selector);
    expect(setters).toEqual([]);
  });
});
```

`frontend/src/app/ui/panel-header.spec.ts`: in `it('badges all-time panels and hides unknown N', …)`,
`.toContain('all-time')` becomes `.toContain('All-time')`.

`frontend/src/app/shell/shell.spec.ts`: the test
`'draws Bomeo in the text colour at 700 and Capital in the accent at 500, in the sans face, linking to the Dashboard'`
is renamed `'draws Bomeo in the text colour at 600 and Capital in the accent at 500, in the sans face, linking to the Dashboard'`,
and its declaration `'font-weight: 700;',` becomes `'font-weight: 600;',`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/type-gates.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/chip.spec.ts --include src/app/ui/panel-header.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/ui/metric-card.spec.ts --include src/app/shell/shell.spec.ts --include src/app/shell/regime-banner.spec.ts --include src/app/shell/tape/tape.spec.ts --include src/app/shell/login/login.spec.ts`
Expected: all pass (`chip.spec.ts` still finds the `caps` class, which now carries no rule). An `--include` naming a
spec that does not exist matches nothing and is harmless. The
`type-gates.spec.ts` gates pass for every file outside `PENDING_V277_12`, and the "already clean" test passes because
each of the 24 pending files still offends.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/type-gates.spec.ts frontend/src/app/shell frontend/src/app/ui
git status --short
git commit -m "feat(type): v277 normal case and three weights in shell and ui, with gates over every source (V277-11)"
```

`git status --short` must show nothing staged outside the files listed under **Files**.

### Task V277-11b: Retire the chip's `caps` input

**Model:** haiku — delete one input, one class binding and seven identical attribute bindings, and rewrite three assertions; every line is quoted.

**Files:**
- Modify: `frontend/src/app/ui/chip.ts` (`Chip.caps` deleted, template, doc comment, `QualityChip` template)
- Modify: `frontend/src/app/shell/regime-banner.ts`, `frontend/src/app/workspaces/calendar/day/day-trade-card.ts`,
  `frontend/src/app/workspaces/trades/position-card.ts`, `frontend/src/app/workspaces/trades/trade-detail.ts`,
  `frontend/src/app/workspaces/trades/why/regime-chip.ts`, `frontend/src/app/workspaces/trades/why/sizing-panel.ts`
  (one ` [caps]="false"` each)
- Modify: `frontend/src/app/ui/chip.spec.ts`, `frontend/src/app/workspaces/trades/why/regime-chip.spec.ts`

**Interfaces:**
- Consumes: V277-11's `chip.component.scss` with no `.caps` rule.
- Produces: `Chip` with inputs `label` (required) and `tone` only. No other task reads `caps`.

- [ ] **Step 1: Write the failing test**

In `frontend/src/app/ui/chip.spec.ts`:

- `render` loses its `caps` parameter: the signature becomes `function render(tone: ChipTone): HTMLElement {` and the
  line `if (caps !== undefined) f.componentRef.setInput('caps', caps);` is deleted.
- Replace `it('sets mono caps by default', …)` and `it('lets a caller keep mixed case', …)` with:

```ts
  it('shows its label as typed: no case or tracking rule, no case class (v277 §1.3)', () => {
    const chip = render('neutral');
    expect(chip.textContent!.trim()).toBe('Swing');
    expect(chip.className).toBe('chip neutral');
    expect(SOURCE_CSS).not.toMatch(/text-transform|letter-spacing/);
  });
```

- In `it('keeps a quality chip mixed case, so Lv4 still reads Lv4', …)`, delete the line
  `expect(chip.classList).not.toContain('caps');`.

In `frontend/src/app/workspaces/trades/why/regime-chip.spec.ts`, in
`it('renders the prefix, the words and the tone, lower case', …)`, delete the line
`expect(chip.classList).not.toContain('caps');`.

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chip.spec.ts`
Expected: FAIL on `'shows its label as typed…'`: `className` is `'chip neutral caps'`.

- [ ] **Step 3: Delete the input and its bindings**

In `frontend/src/app/ui/chip.ts`, replace the doc paragraph

```ts
 * Mono caps by default (v80 D4), so a tag reads as a tag and not as a word in
 * the sentence beside it. `caps` exists for the one chip that must keep its
 * case: a quality level is named `Lv4`, and `LV4` reads as something else.

 *
 * v195 Phase 2: flat. One hairline frame (--border-strong) and the 4px
 * --chip-radius; the state tones tint, the quality tones colour the text.
```

with

```ts
 * Mono, in the case its label is typed (v277 §1.3: normal case everywhere),
 * so a quality level reads `Lv4` and an acronym reads as its caller typed it.
 *
 * v195 Phase 2: flat. One hairline frame (--border-strong) and the
 * --chip-radius corner; the state tones tint, the quality tones colour the text.
```

In `Chip`:

- `` template: `<span class="chip" [class]="tone()" [class.caps]="caps()">{{ label() }}</span>`, `` becomes
  `` template: `<span class="chip" [class]="tone()">{{ label() }}</span>`, ``
- delete the line `readonly caps = input(true);`

In `QualityChip`, `` template: `<sb-chip [label]="label()" [tone]="tone()" [caps]="false" />`, `` becomes
`` template: `<sb-chip [label]="label()" [tone]="tone()" />`, ``.

Delete ` [caps]="false"` (with its leading space) from the one `<sb-chip …>` in each file:

| File | The tag before → after |
|---|---|
| `frontend/src/app/shell/regime-banner.ts` | `<sb-chip label="Pullback watch" tone="info" [caps]="false" />` → `<sb-chip label="Pullback watch" tone="info" />` |
| `frontend/src/app/workspaces/calendar/day/day-trade-card.ts` | `<sb-chip [label]="t.exit_reason" [tone]="exitTone()" [caps]="false" />` → `<sb-chip [label]="t.exit_reason" [tone]="exitTone()" />` |
| `frontend/src/app/workspaces/trades/position-card.ts` | `<sb-chip label="fragile" tone="warn" [caps]="false" />` → `<sb-chip label="fragile" tone="warn" />` |
| `frontend/src/app/workspaces/trades/trade-detail.ts` | `<sb-chip [label]="label" tone="warn" [caps]="false" />` → `<sb-chip [label]="label" tone="warn" />` |
| `frontend/src/app/workspaces/trades/why/regime-chip.ts` | `<sb-chip [label]="c.text" [tone]="c.tone" [caps]="false" />` → `<sb-chip [label]="c.text" [tone]="c.tone" />` |
| `frontend/src/app/workspaces/trades/why/sizing-panel.ts` | `<sb-chip label="fragile" tone="warn" [caps]="false" />` → `<sb-chip label="fragile" tone="warn" />` |

Then check that nothing names the input:

```bash
git grep -n '\[caps\]' -- frontend/src; git grep -nE "caps\(\)|caps = input" -- frontend/src/app/ui/chip.ts
```

Expected: no output from either.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chip.spec.ts --include src/app/workspaces/trades/why/regime-chip.spec.ts --include src/app/shell/regime-banner.spec.ts --include src/app/workspaces/calendar/day/day-trade-card.spec.ts --include src/app/workspaces/trades/position-card.spec.ts --include src/app/workspaces/trades/why/sizing-panel.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/ui/type-gates.spec.ts`
Expected: all pass. Each changed template still compiles: a leftover `[caps]` binding fails its spec with
"Can't bind to 'caps'".

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chip.ts frontend/src/app/ui/chip.spec.ts frontend/src/app/shell/regime-banner.ts \
  frontend/src/app/workspaces/calendar/day/day-trade-card.ts frontend/src/app/workspaces/trades/position-card.ts \
  frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/why/regime-chip.ts \
  frontend/src/app/workspaces/trades/why/regime-chip.spec.ts frontend/src/app/workspaces/trades/why/sizing-panel.ts
git commit -m "refactor(chip): v277 retires the caps input now that no chip uppercases (V277-11b)"
```

### Task V277-12: Normal case and weights: workspaces and `styles.scss`; allow-list deleted

**Model:** sonnet — about 45 single-line SCSS edits from a table, three template words, four spec rewrites and one list deleted; every edit is listed.

**Files:**
- Modify (SCSS, under `frontend/src/app/workspaces/`): `analytics/scope-bar.component.scss`,
  `analytics/tabs/benchmark.component.scss`, `analytics/tabs/execution.component.scss`,
  `analytics/tabs/override-fidelity-panel.component.scss`, `analytics/tabs/overview.component.scss`,
  `analytics/tabs/pipeline.component.scss`, `analytics/tabs/runner-endings.component.scss`,
  `analytics/tabs/tuning.component.scss`, `calendar/calendar.component.scss`, `credit/public-credit.component.scss`,
  `dashboard/panels/intraday-flips.component.scss`, `dashboard/panels/watchlist-panel.component.scss`,
  `dashboard/trade-drawer.trade-drawer-header.component.scss`, `reports/attribution-tab.component.scss`,
  `reports/gates-tab.component.scss`, `risk/risk.component.scss`, `system/providers-tab.component.scss`,
  `system/scan-tab.component.scss`, `system/settings-tab.component.scss`, `trades/trades.component.scss`,
  `versions/versions.component.scss`, `watchlist/earnings-calendar.component.scss`, `watchlist/watchlist.component.scss`
- Modify: `frontend/src/styles.scss` (`.sb-label` and its comment)
- Modify (templates): `frontend/src/app/workspaces/watchlist/watchlist.ts`,
  `frontend/src/app/workspaces/analytics/tabs/runner-endings.ts`, `frontend/src/app/workspaces/system/providers-tab.ts`
- Modify (specs): `frontend/src/app/ui/type-gates.spec.ts` (`PENDING_V277_12` deleted),
  `frontend/src/app/ui/text-styles.spec.ts`, `frontend/src/app/workspaces/analytics/tabs/benchmark.spec.ts`,
  `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`

**Interfaces:**
- Consumes: V277-11's `PENDING_V277_12`, `V277_GATES`, `CHECKED`, `positiveTracking` and the
  `'v277 type gates: nothing hides from them'` describe in `type-gates.spec.ts`.
- Produces: the three v277 gates and the raw scan over every source with no exemptions. No later task reads the list.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/type-gates.spec.ts`:

1. Delete the whole `const PENDING_V277_12: readonly string[] = [ … ];` declaration.
2. In the doc comment above where it stood, after the sentence ending `V277-12 cleaned them and deleted the list.`, add
   the line ` * They now run over every source with no exemptions: fix the rule, never add one back.`
3. Delete `const CHECKED = SOURCES.filter(({ name }) => !PENDING_V277_12.includes(name));`, and in the
   `for (const gate of V277_GATES)` loop change `for (const { name, rules } of CHECKED) {` to
   `for (const { name, rules } of SOURCES) {`.
4. In `describe('v277 type gates: nothing hides from them', …)`, the `RAW` line becomes
   `const RAW = [...allSources(), ...PARTIALS];`, and the two tests `it('pends only workspace files and styles.scss', …)`
   and `it('pends no file that is missing or already clean, so the list only shrinks', …)` are deleted.

In `frontend/src/app/ui/text-styles.spec.ts`, replace `it('.sb-label is 12px monospace capitals at 0.08em in muted text', …)` with:

```ts
  it('.sb-label is micro monospace at weight 500 in muted text, as typed: no capitals, no tracking (v277 §1.3)', () => {
    const r = rule('sb-label');
    expect(r).toContain('font-family: var(--font-mono)');
    expect(r).toContain('font-size: var(--text-micro)');
    expect(r).toContain('font-weight: 500');
    expect(r).toContain('color: var(--text-muted)');
    expect(r).not.toContain('text-transform');
    expect(r).not.toContain('letter-spacing');
  });
```

In `frontend/src/app/workspaces/analytics/tabs/benchmark.spec.ts`, replace
`it('increases the figure weight only for the headline alpha tile', …)` with:

```ts
  it('marks only the headline alpha tile, by its accent outline, never by a weight above 600 (v277 §1.3)', () => {
    const payload = benchmarkWith({ vs: { ...BENCHMARK_FIXTURE.vs,
      SPY: { ...BENCHMARK_FIXTURE.vs.SPY!,
        alpha: { value: 4.2, t: 1.1, n: 80, reason: null, headline: true } } } });
    const { el } = renderTab(stubStore(payload));
    const tiles = [...el.querySelectorAll<HTMLElement>('.stats .tile')];
    const emphasized = tiles.filter((tile) => tile.classList.contains('bold'));
    expect(emphasized).toHaveLength(1);
    expect(text(emphasized[0])).toContain('Alpha (rf = 0)');
    expect(text(emphasized[0].closest('.group')!.querySelector('h3'))).toBe('SPY total return');
    expect(getComputedStyle(emphasized[0]).getPropertyValue('--figure-weight').trim()).not.toBe('700');
  });
```

In `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`, both `expect(badge.textContent!.trim()).toBe('fallback');`
lines become `expect(badge.textContent!.trim()).toBe('Fallback');`.

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/type-gates.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/workspaces/analytics/tabs/benchmark.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: FAIL. The per-file gates now fail for the 24 files that were pending, and the raw scan for the 21 of them
that carry capitals or tracking (`benchmark`, `intraday-flips` and `public-credit` offend only by weight); the
`.sb-label`, benchmark and watchlist tests fail.

- [ ] **Step 3: Clean the 24 stylesheets**

Each change deletes or rewrites one declaration line. Find the rule by its selector. Nothing else in the rule moves.

| File (under `frontend/src/app/workspaces/`) | Rule | Change |
|---|---|---|
| `analytics/scope-bar.component.scss` | `.all-time` | delete `text-transform: uppercase;` and `letter-spacing: 0.06em;` |
| `analytics/tabs/benchmark.component.scss` | `.tile.bold` | delete `--figure-weight: 700;` (the outline is the mark) |
| `analytics/tabs/execution.component.scss`, `…/override-fidelity-panel.component.scss`, `…/pipeline.component.scss` | `dt` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `analytics/tabs/overview.component.scss` | `.pairs dt` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `analytics/tabs/runner-endings.component.scss` | `.thin-mark` | delete `text-transform: uppercase;` |
| `analytics/tabs/tuning.component.scss` | `.diff th` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `calendar/calendar.component.scss` | `.head-cell`, `.dow thead th` | delete `letter-spacing: 0.1em;` and `text-transform: uppercase;` (both rules) |
| same | `.day-leaders h3` | delete `text-transform: uppercase;` and `letter-spacing: 0.08em;` |
| `credit/public-credit.component.scss` | `.public-brand` | `font-weight: 700;` → `font-weight: 600;` (it mirrors the shell's `.brand .word`, 600 since V277-11) |
| `dashboard/panels/intraday-flips.component.scss` | `.state` | `font-weight: 650;` → `font-weight: 600;` |
| `dashboard/panels/watchlist-panel.component.scss` | `th` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `dashboard/trade-drawer.trade-drawer-header.component.scss` | `.paper-marker` | delete `letter-spacing: 0.04em;` and `text-transform: uppercase;` |
| `reports/attribution-tab.component.scss` | `.population` | delete `text-transform: uppercase;` and `letter-spacing: 0.08em;` |
| `reports/gates-tab.component.scss` | `.word` | delete `letter-spacing: 0.08em;` |
| `risk/risk.component.scss` | `.kill-value` | `font-weight: 700;` → `font-weight: 600;`; delete `letter-spacing: 0.04em;` |
| same | `.heat-figure` | `font-weight: 700;` → `font-weight: 600;` |
| same | `.state` | delete `text-transform: uppercase;` and `letter-spacing: 0.08em;` (the eyebrow comment stays) |
| `system/providers-tab.component.scss` | `.scan-label` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `system/scan-tab.component.scss` | `.state` | delete `text-transform: uppercase;` and `letter-spacing: 0.08em;` |
| `system/settings-tab.component.scss` | `.diff th` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |
| `trades/trades.component.scss` | `.group` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` (the eyebrow comment stays) |
| `versions/versions.component.scss` | `.label` | delete `text-transform: uppercase;` and `letter-spacing: 0.04em;` |
| `watchlist/earnings-calendar.component.scss` | `.weekday` | delete `text-transform: uppercase;` and `letter-spacing: 0.08em;` |
| `watchlist/watchlist.component.scss` | `.source-badge` | delete `text-transform: uppercase;` and `letter-spacing: 0.1em;` |

In `frontend/src/styles.scss`, replace the `.sb-label` comment and rule:

```scss
/* v80 D3 -- the one label style. Eleven files hand-built uppercase labels
 * with four different letter-spacings; this is the single definition every
 * component uses now and every workspace moves to in Migration. Weight 500
 * in --font-mono, which is Jost since v240 (a variable face: every weight
 * exists, nothing is synthesised). */
.sb-label {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--text-micro);
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-muted);
}
```

with

```scss
/* v80 D3 -- the one label style, the single definition every component
 * and workspace uses. v277 §1.3: normal case and no tracking, so a label
 * reads as typed and an acronym is written in capitals in the template.
 * Weight 500 in --font-mono, IBM Plex Mono since v277 (static 400, 500
 * and 600 faces: nothing is synthesised). */
.sb-label {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--text-micro);
  font-weight: 500;
  color: var(--text-muted);
}
```

Then check that none is left anywhere under `frontend/src` (specs excluded):

```bash
git grep -nE "text-transform: uppercase|letter-spacing: \+?0?\.[0-9]|font-weight: (650|700)|--figure-weight: 700" -- frontend/src ':!*.spec.ts'
```

Expected: no output.

- [ ] **Step 4: Type the words that leaned on capitals**

- `frontend/src/app/workspaces/watchlist/watchlist.ts`: both `<span class="source-badge">fallback</span>` become
  `<span class="source-badge">Fallback</span>`.
- `frontend/src/app/workspaces/analytics/tabs/runner-endings.ts`: the three `<span class="thin-mark">thin <sb-hint`
  become `<span class="thin-mark">Thin <sb-hint`.
- `frontend/src/app/workspaces/system/providers-tab.ts`: `<span class="scan-label">last scan</span>` →
  `<span class="scan-label">Last scan</span>`.

`scope-bar.ts`'s `{{ allTimePanels() }} panels all-time` starts with a number and stays as written.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/type-gates.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/workspaces/analytics/tabs/benchmark.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/workspaces/analytics/tabs/runner-endings.spec.ts --include src/app/workspaces/system/providers-tab.spec.ts --include src/app/workspaces/analytics/scope-bar.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/workspaces/system/settings-tab.spec.ts --include src/app/workspaces/system/scan-tab.spec.ts --include src/app/workspaces/reports/attribution-tab.spec.ts --include src/app/workspaces/reports/gates-tab.spec.ts --include src/app/workspaces/versions/versions.spec.ts --include src/app/workspaces/dashboard/trade-drawer.spec.ts`
Expected: all pass. `type-gates.spec.ts` runs the three v277 gates and the raw scan over every source, with no list.

```bash
git grep -n "PENDING_V277_12" -- frontend
```

Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces frontend/src/styles.scss frontend/src/app/ui/type-gates.spec.ts frontend/src/app/ui/text-styles.spec.ts
git status --short
git commit -m "feat(type): v277 normal case and three weights in workspaces and global styles; gates run with no exemptions (V277-12)"
```

`git status --short` must show nothing staged outside the files listed under **Files**.

# Phase 8 — Shape and spacing

### Task V277-13: Shape and spacing tokens

**Model:** sonnet — eight token values and the blocks that restated them, then the specs that pinned the old ones; every value given.

**Files:**
- Modify: `frontend/src/styles/_tokens.scss` (`--section-gap`, `--control-h`, `--row-h`, `--panel-pad`, the touch and
  phone blocks, the four radii, `--panel-inner-radius`, the tablet-down radius block deleted, their comments)
- Modify: `frontend/src/app/ui/tokens.spec.ts`, `frontend/src/app/ui/hit-area.spec.ts`,
  `frontend/src/app/ui/spacing-contexts.spec.ts`, `frontend/src/app/ui/primitives.spec.ts` (the nesting describe)
- Modify: `tests/charts/resolved_tokens.json` (regenerated)
- Modify: `frontend/src/app/shell/palette/palette-items.ts` (Density sub) and `frontend/src/app/shell/palette/palette-items.spec.ts`

**Interfaces:**
- Consumes: V277-10's `_tokens.scss`, `tokens.spec.ts` and `resolved_tokens.json`.
- Produces, resolved in the bare `:root`: `--panel-radius`, `--panel-inner-radius`, `--chip-radius` `3px`;
  `--radius-sm` `2px`; `--pill-radius` `999px`; `--section-gap` `12px` (declared once); `--panel-pad` `14px`
  (phone `12px`); `--row-h` `34px` (`44px` touch and comfortable); `--control-h` `32px` (`44px` touch). Cell padding
  and the comfortable block's own `--panel-pad: var(--space-20)` do not change.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/tokens.spec.ts`:

1. `it('sizes controls with a single height token', …)`: the regex becomes `/^\s*--control-h:\s*32px;/m`.
2. In `describe('v80 D3: type, shape and touch', …)`, replace the comment that begins
   `/* v167 §3 supersedes v80 D3's single 2px` with `it('defines the four radius targets', …)` below it, and
   separately `it('resolves a chip corner to the pill and a nested panel to 8px (v240 §3)', …)`, with the block below;
   put both tests where the first one stood and leave `it('has retired --control-radius (v252 §2.1)', …)` where it is:

```ts
  /* v167 §3 supersedes v80 D3's single 2px: four targets, all in tier 3,
   * and the two old tokens are gone so no unclassified corner survives.
   * v277 §1.4 flattens them: 3px panels, nested panels, controls and chips,
   * 2px cells; --pill-radius stays for switches, bars and status dots. */
  it('defines the four radius targets', () => {
    expect(TIER3).toMatch(/^\s*--panel-radius:\s*3px;/m);
    expect(TIER3).toMatch(/^\s*--panel-inner-radius:\s*3px;/m);
    expect(TIER3).toMatch(/^\s*--pill-radius:\s*999px;/m);
    expect(TIER3).toMatch(/^\s*--chip-radius:\s*3px;/m);
    expect(TIER3).toMatch(/^\s*--radius-sm:\s*2px;/m);
    expect(CSS).not.toMatch(/^\s*--radius(?:-chip)?:/m);
  });

  it('resolves a chip, a panel and a nested panel to 3px, a cell to 2px, and keeps the pill (v277 §1.4)', () => {
    expect(resolveToken('--chip-radius')).toBe('3px');
    expect(resolveToken('--panel-radius')).toBe('3px');
    expect(resolveToken('--panel-inner-radius')).toBe('3px');
    expect(resolveToken('--radius-sm')).toBe('2px');
    expect(resolveToken('--pill-radius')).toBe('999px');
  });
```

3. In the same describe, the comment `/* v195 §1.4: the one row height is the dense 28px on desktop; the touch` … `raise it to 44px. */`
   becomes `/* v277 §1.4: the one row height is the dense 34px on desktop; the touch block and the comfortable density raise it to 44px. */`,
   and `expect(CSS).toMatch(/^\s*--row-h:\s*28px;/m);` becomes `expect(CSS).toMatch(/^\s*--row-h:\s*34px;/m);`.
4. In `describe('v167 §3: the tier-3 component tokens', …)`, `VALUES` becomes `'--panel-radius': '3px'`,
   `'--chip-radius': '3px'`, `'--radius-sm': '2px'`, `'--panel-inner-radius': '3px'` (the other entries stay).
   Replace the two tests `it('sits in one :root block after every other block, under its banner, followed only by the tablet-down corner', …)`
   and `it('resolves the panel corner to the 14px desktop default (v252 §2.1)', …)` with:

```ts
  it('sits in one :root block after every other block, under its banner, with nothing after it', () => {
    expect(TIER3).not.toBe('');
    const code = TIER3.replace(/\/\*[\s\S]*?\*\//g, '');
    expect(code).not.toMatch(/@media/);
    expect(code.match(/:root\s*\{/g)).toHaveLength(1);
    expect(code).toMatch(/\n\}\s*$/);
  });

  it('rounds a panel 3px at every width: one --panel-radius, no width override (v277 §1.4)', () => {
    expect(CSS.match(/^\s*--panel-radius:/gm)).toHaveLength(1);
    expect(resolveToken('--panel-radius')).toBe('3px');
  });
```

5. In `describe('v195 §1.4: row density', …)`:
   - its doc comment's first line becomes `* v195 §1.4 (corrections 11, 15), v277 §1.4: row density. Dense is the :root default,`;
   - `it('defaults to dense in :root: 28px rows, 6x10px cells, 16px panel padding, 24px section gap (v252 §2.1)', …)`
     is renamed `it('defaults to dense in :root: 34px rows, 6x10px cells, 14px panel padding, 12px section gap (v277 §1.4)', …)`,
     and in its body `'28px'` → `'34px'` (both lines), `'var(--space-16)'` → `'var(--space-14)'`,
     `'var(--space-24)'` → `'var(--space-12)'`, `'16px'` → `'14px'`, `'24px'` → `'12px'`;
   - in `it('lets the touch block win below 1024px and under a coarse pointer at any width', …)`, the last two lines become
     `expect(declared(body, '--panel-pad')).toBeUndefined();` and `expect(declared(body, '--section-gap')).toBeUndefined();`;
   - add, after that test:

```ts
  it('declares --section-gap once: 12px at every width, and phone moves only the panel padding (v277 §1.4)', () => {
    expect(CSS.match(/^\s*--section-gap:/gm)).toHaveLength(1);
    const phone = CSS.match(/@media \(max-width: 639px\)\s*\{\s*:root\s*\{([^}]*)\}/)?.[1] ?? '';
    expect(declared(phone, '--panel-pad')).toBe('var(--space-12)');
    expect([...phone.matchAll(/^\s*(--[a-z-]+):/gm)].map((m) => m[1])).toEqual(['--panel-pad']);
  });
```

In `frontend/src/app/ui/hit-area.spec.ts`, replace the last two tests of `describe('v195 §1.4: density never reaches touch', …)`:

```ts
  it('keeps the touch cell padding, and phone moves only the panel padding (v277 §1.4)', () => {
    const touch = TOKENS.match(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{([\s\S]*?)\n\}/)![1];
    expect(touch).toMatch(/--cell-pad-y:\s*var\(--space-10\);/);
    expect(touch).toMatch(/--cell-pad-x:\s*var\(--space-10\);/);
    expect(touch).not.toMatch(/--(panel-pad|section-gap)\s*:/);
    const phone = TOKENS.match(/@media \(max-width: 639px\)\s*\{([\s\S]*?)\n\}/);
    expect(phone).not.toBeNull();
    expect(phone![1]).not.toMatch(/--(row-h|control-h|hit-min|cell-pad-[xy]|section-gap)\s*:/);
    expect(phone![1]).toMatch(/--panel-pad:\s*var\(--space-12\);/);
  });

  it('holds the dense desktop default at a 34px row over the 24px minimum target', () => {
    expect(resolveToken('--row-h')).toBe('34px');
    expect(resolveToken('--hit-min')).toBe('24px');
  });
```

In `frontend/src/app/ui/spacing-contexts.spec.ts`:

- delete the `MEDIA` entry `'(max-width: 1023px)': (c) => c.width <= 1023,`;
- `expect(BLOCKS.length).toBeGreaterThanOrEqual(7);` → `expect(BLOCKS.length).toBeGreaterThanOrEqual(6);`;
- `CASES` becomes:

```ts
const CASES: Array<[string, Context, Record<string, string>]> = [
  ['dense, fine pointer, 1440', { width: 1440, coarse: false, comfortable: false }, ROW('6px', '10px', '34px', '14px', '12px', '3px')],
  ['dense, fine pointer, 1024', { width: 1024, coarse: false, comfortable: false }, ROW('6px', '10px', '34px', '14px', '12px', '3px')],
  ['comfortable, fine pointer, 1440', { width: 1440, coarse: false, comfortable: true }, ROW('12px', '16px', '44px', '20px', '12px', '3px')],
  ['touch: coarse pointer at 1440, comfortable chosen', { width: 1440, coarse: true, comfortable: true }, ROW('10px', '10px', '44px', '14px', '12px', '3px')],
  ['touch: fine pointer at 1023', { width: 1023, coarse: false, comfortable: false }, ROW('10px', '10px', '44px', '14px', '12px', '3px')],
  ['touch: tablet 820, comfortable chosen', { width: 820, coarse: false, comfortable: true }, ROW('10px', '10px', '44px', '14px', '12px', '3px')],
  ['phone 639', { width: 639, coarse: true, comfortable: false }, ROW('10px', '10px', '44px', '12px', '12px', '3px')],
  ['phone 390, comfortable chosen', { width: 390, coarse: true, comfortable: true }, ROW('10px', '10px', '44px', '12px', '12px', '3px')],
];
```

- in the `for (const [label, context, expected] of CASES)` loop, `.toBe('8px')` → `.toBe('3px')`;
- replace `it('leaves a dense 28px row 16px for its 13px table text, so a dense table shows as many rows', …)` with:

```ts
  it('leaves a dense 34px row 22px inside its unchanged 6px cell padding, room for the 13.5px table text (v277 §1.4)', () => {
    const dense = tokensIn(CASES[0][1]);
    expect(parseFloat(value(dense, '--row-h')) - 2 * parseFloat(value(dense, '--cell-pad-y'))).toBe(22);
  });
```

In `frontend/src/app/ui/primitives.spec.ts`, replace the comment that begins `/* v252 §2.1 -- corners nest: a control inside a
padded panel rounds 8px` and the test `it('rounds a control tighter than the panel that holds it, at both panel sizes', …)`:

```ts
/* v252 §2.1 named the nested corner (--panel-inner-radius); v277 §1.4 sets
 * it and the panel's to the same 3px at every width, so a control is never
 * rounder than the panel that holds it. --control-radius is retired, so no
 * source may name it; switches, bars and dots keep --pill-radius. */
```

```ts
  it('rounds a control no rounder than the panel that holds it: both 3px (v277 §1.4)', () => {
    expect(resolveToken('--panel-inner-radius')).toBe('3px');
    expect(resolveToken('--panel-radius')).toBe('3px');
  });
```

In `frontend/src/app/shell/palette/palette-items.spec.ts`, inside
`it('offers the density preference both ways and the theme switch, all applied in place', …)`, add after the first
`expect(…).toEqual([…]);`:

```ts
    expect(PREFERENCE_ITEMS.slice(0, 2).map((item) => item.sub)).toEqual(['34px rows on desktop', '44px rows on desktop']);
```

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/spacing-contexts.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/shell/palette/palette-items.spec.ts`
Expected: FAIL on every rewritten value test, the new section-gap and panel-radius tests and the Density sub. The
`spacing-contexts.spec.ts` "reads every block" test still passes: the `(max-width: 1023px)` block is still in the file.

- [ ] **Step 3: Set the tokens**

In `frontend/src/styles/_tokens.scss` (none of the new comments contains `{` or `}`):

1. The section gap. Replace

```scss
  /* v89 -- THE gap between sibling panels, vertical and horizontal, in both
   * registers (spec §4.2). --register-pad still governs density INSIDE a
   * panel; it no longer decides how far apart two panels sit. */
  --section-gap: var(--space-24);
```

with

```scss
  /* v89 -- THE gap between sibling panels, vertical and horizontal, in both
   * registers (spec §4.2). --register-pad still governs density INSIDE a
   * panel; it no longer decides how far apart two panels sit. v277 §1.4:
   * 12px at every width, so no block below restates it. */
  --section-gap: var(--space-12);
```

2. The control height. Replace the comment that begins `/* -- controls ----` (it ends
   `` * `.icon` buttons are exempt -- square by construction, sized by glyph.
   */ ``) and `--control-h: 28px;` with:

```scss
  /* -- controls --------------------------------------------------------
   * ONE height for every interactive control, so a button beside a field
   * is flush (v80 D3 settled on 28px between a 29px button and a 25px
   * input). v277 §1.4: 32px with a mouse, on the 4px grid the spacing scale
   * implies; the touch block below raises it to 44px.
   *
   * `.icon` buttons are exempt -- square by construction, sized by glyph.
   */
  --control-h: 32px;
```

3. The row height. Replace

```scss
  /* v80 D3: one row height for every table row, so a table beside a list
   * lines up. v195 §1.4: 28px is the dense default (was 32px); the touch
   * block below and the comfortable density raise it to 44px. */
  --row-h: 28px;
```

with

```scss
  /* v80 D3: one row height for every table row, so a table beside a list
   * lines up. v277 §1.4: 34px is the dense default (v195's was 28px); the
   * touch block below and the comfortable density raise it to 44px. */
  --row-h: 34px;
```

4. The panel padding. In the comment above `--cell-pad-y`, the lines
   `* 6/10 cells inside the same 28px row (16px left for 13px table text),` and `* a 16px panel body. */` become
   `* 6/10 cells, unchanged by v277 §1.4 inside its 34px row (22px left for` and
   `* the 13.5px table text), a 14px panel body. */`. Then `--panel-pad: var(--space-16);` → `--panel-pad: var(--space-14);`.

5. The touch block (`@media (pointer: coarse), (max-width: 1023px)`): delete the two lines
   `--panel-pad: var(--space-14);` and `--section-gap: var(--space-20);`. In its comment,
   `* about 44px; a mouse row of 28px controls shows more data.` becomes `* about 44px; a mouse row of 32px controls shows more data.`,
   and the two lines `* (v252 §2.1 also holds the section gap at 20px here while the desktop` and
   `* default grows to 24): gutters stay put, so this is a hit-target change,` become
   `* (the panel padding and the section gap are the :root values, v277 §1.4):` and
   `* gutters stay put, so this is a hit-target change,`.

6. The phone block. Replace

```scss
/* v89, v252 §2.1 -- width only, not pointer: a touch laptop at 1440 keeps
 * desktop rhythm; only a narrow viewport tightens the frame (16px between
 * panels, 12px inside them). Below the touch block on purpose: a phone is
 * also touch, and this --section-gap must win over the touch block's. */
@media (max-width: 639px) {
  :root {
    --section-gap: var(--space-16);
    --panel-pad: var(--space-12);
  }
}
```

with

```scss
/* v89, v252 §2.1, v277 §1.4 -- width only, not pointer: a touch laptop at
 * 1440 keeps desktop rhythm; only a narrow viewport tightens a panel's
 * padding to 12px (the 12px gap between panels is the same at every width).
 * Below the touch block on purpose: a phone is also touch, so a phone value
 * wins over anything the touch block sets. */
@media (max-width: 639px) {
  :root {
    --panel-pad: var(--space-12);
  }
}
```

7. Tier 2's radii note: `* file (v240 §3: --panel-radius 14px/12px (v252 §2.1), --chip-radius` and
   `* the 999px --pill-radius, --radius-sm 6px); --radius and --radius-chip` become
   `* file (v277 §1.4: --panel-radius, --panel-inner-radius and --chip-radius` and
   `* 3px, --radius-sm 2px, --pill-radius 999px); --radius and --radius-chip`.

8. Tier 3's banner: the lines `* The last :root block in the file on purpose (only the tablet-down corner` and
   `* override below follows it): scripts/dev/dump_tokens.py and` become
   `* The last block in the file on purpose: scripts/dev/dump_tokens.py and`.

9. Tier 3's radii. Replace

```scss
  /* The radius targets (v195 §1.5; v240 §3; v252 §2.1 nests them: 14px
   * panels, 8px controls inside them). Every border-radius in the app is one
   * of these, --panel-inner-radius, 50% (status dots), 0 (flush edges) or
   * inherit. */
  --panel-radius: 14px;    /* panels, cards, drawers' inner sections, dialogs; 12px below 1024px */
  --pill-radius: 999px;    /* fully round ends: chips, tags, bars and tracks under 6px tall */
  --chip-radius: var(--pill-radius); /* chips and tags are pills (v240 §3) */
  --radius-sm: 6px;        /* cells, swatches, bars and tracks 6px tall or more */
```

with

```scss
  /* The radius targets (v195 §1.5; v240 §3; v277 §1.4 flattens them: 3px
   * panels, controls and chips, 2px cells, at every width). Every
   * border-radius in the app is one of these, --panel-inner-radius, 50%
   * (status dots), 0 (flush edges) or inherit. */
  --panel-radius: 3px;     /* panels, cards, drawers' inner sections, dialogs */
  --pill-radius: 999px;    /* fully round ends: switches, bars and tracks under 6px tall */
  --chip-radius: 3px;      /* chips and tags (v277 §1.4; pills under v240) */
  --radius-sm: 2px;        /* cells, swatches, bars and tracks 6px tall or more */
```

   and `--panel-inner-radius: 8px; /* v252 §2.1, the spec's --inner-radius: buttons,` becomes
   `--panel-inner-radius: 3px; /* v252 §2.1 (3px since v277 §1.4), the spec's --inner-radius: buttons,`.

10. Delete the last block of the file, with its comment:

```scss
/* v252 §2.1 -- panels round 14px from 1024px up and 12px below, by width
 * only (a touch laptop at 1440 keeps 14). After the tier-3 :root on
 * purpose: placed earlier, that :root would win the cascade back. The
 * resolvers read only bare :root, so the fixture holds the 14px default. */
@media (max-width: 1023px) {
  :root { --panel-radius: 12px; }
}
```

    The file now ends with tier 3's closing `}` and one newline.

In `frontend/src/app/shell/palette/palette-items.ts`, the Density: Dense item's `sub: '28px rows on desktop'` becomes
`sub: '34px rows on desktop'`.

- [ ] **Step 4: Regenerate the token fixture**

```bash
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
git diff --stat tests/charts/resolved_tokens.json
git diff tests/charts/resolved_tokens.json
```

Expected: `--check` exits 0, and the diff changes exactly eight lines: `chip-radius` `"3px"`, `control-h` `"32px"`,
`panel-inner-radius` `"3px"`, `panel-pad` `"14px"`, `panel-radius` `"3px"`, `radius-sm` `"2px"`, `row-h` `"34px"`,
`section-gap` `"12px"`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/spacing-contexts.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/shell/palette/palette-items.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/data-table/row-motion.spec.ts --include src/app/ui/layout.spec.ts`
Expected: all pass. `row-motion.spec.ts` still reads 6px and 10px cell padding, and `layout.spec.ts`'s phone drawer
still reads `var(--panel-radius)`.

Run: `python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py`
Expected: all pass. `THEME` names no shape token, so the `STYLE_PINS` digest does not move.

```bash
git grep -nE "28px rows|--panel-radius: 1[24]px|--chip-radius: var\(--pill-radius\)" -- frontend/src
```

Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/styles/_tokens.scss frontend/src/app/ui/tokens.spec.ts frontend/src/app/ui/hit-area.spec.ts \
  frontend/src/app/ui/spacing-contexts.spec.ts frontend/src/app/ui/primitives.spec.ts tests/charts/resolved_tokens.json \
  frontend/src/app/shell/palette/palette-items.ts frontend/src/app/shell/palette/palette-items.spec.ts
git commit -m "feat(shape): v277 3px corners, 12px section gap, 34px rows and 32px controls (V277-13)"
```

