# v277 — Trading desk, release 1, part 5: `--warn` by meaning, docs, release check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§1.2 Colour: the `--warn` rule; Testing and acceptance; Risks; Rollback)
**Index:** [2026-12-16-v277-trading-desk-1-look_0-index.md](2026-12-16-v277-trading-desk-1-look_0-index.md) — Global Constraints, Parallelisation, task ledger and Handoff bind every task here.

Tasks V277-14, V277-14b, V277-14c, V277-15, V277-15b, V277-16, V277-17. Line numbers are of `main` at `45d80b534`. Parts 1–4
edit some of the same files first (V277-11/12 remove uppercase, positive spacing and weight 650/700; V277-11b
deletes `[caps]="false"`), so **re-find every line by its quoted text**, never by number alone.

What this part settles that the index did not spell out:

- **One test lists every reader.** V277-14 adds `frontend/src/app/ui/warn-readers.spec.ts`. Every file under
  `frontend/src` that reads `--warn` outside a comment must be in `KEEP` (with its template and a string that
  proves the icon is drawn), `EXEMPT` (with the reason it needs none) or `PENDING_WARN` (still to classify). The
  test also fails a listed file that no longer reads `--warn`, so the list cannot go stale. V277-14b, V277-14c, V277-15
  and V277-15b empty `PENDING_WARN`, and V277-15b deletes it. The 64 readers on `45d80b534` are the starting list.
- **The warning glyph** is `<sb-icon class="glyph" name="risk" title="" />`: the toast's `TOAST_META.warn.icon`,
  16px, no tooltip (the words beside it carry the meaning, as in `live-fold-strip`). `icon.component.scss` gains
  `:host(.glyph) { flex: none; margin-inline-end: var(--space-4); }`. The glyph takes the colour of its words.
- **Kept readers that already draw a glyph keep it:** the toast (`TOAST_META`), the voice chip (its speaker svg),
  `sb-as-of-mark` (its `⚠︎`), the live fold strip (its counted icons) and plan-detail's `⚠` lines.
- **Muted means `--text-muted`, or the rule is deleted** when the base rule is already muted. The state class
  stays in the template as a hook the specs read; only the SCSS changes (index decision 8). A template changes for a
  mute only where one class carried two meanings or a tone was a false name: the Settings tab's "No setting matches"
  line gets its own class, the System tab's "Scan queued" loses `warn`, the share bar's and runner endings'
  categorical `warn` tone becomes `muted`, and two chip callers (`WEAK`, `SCREEN-UNDERPOWERED`) re-tone to `muted`.
- **An age is muted everywhere; a failure is kept.** Stale or delayed prices, "as of" ages, "Awaiting data",
  "all-time", thin samples, FX caveats and estimates are muted. A refresh that failed, a stopped refresher, a
  stalled scan, a dead bot or stream, heat near the cap, a paused or throttled scanner, unsaved or outdated
  settings, a pending restart, an open breaker and a "switch it off" verdict are kept.
- **Chart colours are exempt:** `chart-theme.ts`'s `ChartPalette.warn` draws the working-stop line (a caution, with
  its title). The MACD signal line uses it too (`indicator-panes.ts`), which is not a caution. Release 3 owns chart
  colours, so this part leaves it alone and records it in the index Handoff. `_motion.scss` is exempt (release 2).
- **Phases continue from part 4:** this part is Phase 9 (`--warn` by meaning) and Phase 10 (docs and release).

# Phase 9 — `--warn` by meaning

### Task V277-14: `--warn` keep or mute: the reader gate, the glyph and the top bar

**Model:** sonnet — a new gate spec with a 64-file list, the glyph rule, and seven one-line template or SCSS edits from a table; no design left open.

**Files:**
- Create: `frontend/src/app/ui/warn-readers.spec.ts`
- Modify: `frontend/src/app/ui/icon.component.scss` (`:host(.glyph)`)
- Modify (kept, glyph added): `frontend/src/app/shell/alarm-chip.ts` + `alarm-chip.component.scss`,
  `frontend/src/app/shell/login/login.html` + `login.ts`, `frontend/src/app/shell/refresher-banner.ts`,
  `frontend/src/app/shell/regime-banner.ts`, `frontend/src/app/shell/scan-progress.ts`
- Modify (muted): `frontend/src/app/shell/shock-pill.component.scss`, `frontend/src/app/shell/tape/tape.component.scss`
- Unchanged, listed as kept: `toast-host` (`.ts`, `.component.scss`), `voice-chip` (each already draws a glyph and words)
- Test: `frontend/src/app/shell/alarm-chip.spec.ts`, `refresher-banner.spec.ts`, `scan-progress.spec.ts`, `regime-banner.spec.ts`

**Interfaces:**
- Consumes: V277-11b's `regime-banner.ts` (no `[caps]`); V277-11's shell SCSS (no uppercase, spacing, weight 650).
  `stripComments`, `allSources`, `allStyleSources` from `frontend/src/app/ui/testing/all-sources.ts`; `componentCss`
  from `frontend/src/app/ui/testing/component-css.ts`.
- Produces: `warn-readers.spec.ts` with `KEEP: Record<path, [template, proof]>`, `EXEMPT: Record<path, reason>`,
  `PENDING_WARN: readonly string[]` and `WARNING_ICON = 'name="risk"'`. V277-14b (live dock), V277-14c (ui), V277-15 and
  V277-15b (workspaces) move entries out of `PENDING_WARN`; V277-15b deletes it. The `glyph` class on `sb-icon`.

**Keep or mute (top bar and login):**

| File | Reader | Verdict | Why |
|---|---|---|---|
| `alarm-chip` | `.alarm-chip`, `.dot` | keep; the dot becomes the glyph | bot down, stream dead, data stale for 900 s: act now |
| `login` | `.error` | keep; glyph before the message | sign-in refused: retype |
| `refresher-banner` | `.refresher-strip` | keep; glyph | prices paused |
| `regime-banner` | `.regime-strip` (correction tone) | keep; glyph leads "Trend:" | a correction or bear regime |
| `scan-progress` | `.strip.stalled .fill`, `.caption` | keep; glyph in the stalled caption | a frozen bar that looks live |
| `shock-pill`, `tape` | `RECOVERY`, `.shock-vix` | **mute** | the calm after a shock and a missing VIX feed are context; SHOCK stays red |
| `toast-host` (`.scss`, `.ts`) | `.toast.warn`, `TOAST_META.warn` | keep, unchanged | icon and "Warning" label already |
| `voice-chip` | `.voice-chip.warn` | keep, unchanged | speaker icon, "Voice blocked" and its hint |

- [ ] **Step 1: Write the gate spec**

Create `frontend/src/app/ui/warn-readers.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { allSources, allStyleSources, stripComments } from './testing/all-sources';
import { componentCss } from './testing/component-css';

/**
 * v277 §1.2: `--warn` marks a state that changes what the reader should do,
 * always with an icon and words; "all-time", a thin sample and an ordinary age
 * are `--text-muted`. Every file that reads the token is classified here, so a
 * new reader cannot slip in unreviewed:
 *  - KEEP: the template that draws the reader's glyph, and a string proving it;
 *  - EXEMPT: why a reader needs no glyph;
 *  - PENDING_WARN: files V277-14b, V277-14c, V277-15 and V277-15b still have to
 *    classify (V277-15b deletes the list).
 * Paths are relative to src/, as allSources() names them.
 */
const SRC = join(process.cwd(), 'src');
const WARNING_ICON = 'name="risk"';

const KEEP: Readonly<Record<string, readonly [template: string, proof: string]>> = {
  'app/shell/alarm-chip.component.scss': ['app/shell/alarm-chip.ts', WARNING_ICON],
  'app/shell/login/login.component.scss': ['app/shell/login/login.html', WARNING_ICON],
  'app/shell/refresher-banner.component.scss': ['app/shell/refresher-banner.ts', WARNING_ICON],
  'app/shell/regime-banner.component.scss': ['app/shell/regime-banner.ts', WARNING_ICON],
  'app/shell/scan-progress.component.scss': ['app/shell/scan-progress.ts', WARNING_ICON],
  'app/shell/toast-host.component.scss': ['app/shell/toast-host.ts', '[name]="meta.icon"'],
  'app/shell/toast-host.ts': ['app/shell/toast-host.ts', '[name]="meta.icon"'],
  'app/shell/voice-chip.component.scss': ['app/shell/voice-chip.ts', 'class="speaker"'],
};

const EXEMPT: Readonly<Record<string, string>> = {
  'styles/_tokens.scss': 'defines --warn, --warn-soft and --quality-2',
  'styles/_motion.scss': 'the attention cues and the row blink: release 2 (spec §2.6) owns them',
  'app/ui/chart/chart-theme.ts': 'the chart palette: the working-stop line carries its title; release 3 owns chart colours',
};

const PENDING_WARN: readonly string[] = [
  'app/shell/live/live-activity-section.component.scss', 'app/shell/live/live-awaiting-section.component.scss',
  'app/shell/live/live-bot-section.component.scss', 'app/shell/live/live-edge-tab.component.scss',
  'app/shell/live/live-fold-strip.component.scss', 'app/shell/live/live-heat-section.component.scss',
  'app/shell/live/live-strip.component.scss',
  'app/ui/as-of-mark.component.scss', 'app/ui/async.component.scss', 'app/ui/chart/live-pill.component.scss',
  'app/ui/chart/r-ruler.component.scss', 'app/ui/chip.component.scss', 'app/ui/data-table/data-table.component.scss',
  'app/ui/empty-state.component.scss', 'app/ui/excursion-estimate.component.scss', 'app/ui/figure.figure.component.scss',
  'app/ui/freshness.component.scss', 'app/ui/incomplete-note.component.scss', 'app/ui/layout.panel.component.scss',
  'app/ui/market-value.component.scss', 'app/ui/metric-card.component.scss', 'app/ui/metric-chip.component.scss',
  'app/ui/panel-header.component.scss', 'app/ui/share-bar.component.scss', 'app/ui/status-cell.component.scss',
  'app/workspaces/analytics/scope-bar.component.scss', 'app/workspaces/analytics/tabs/benchmark.component.scss',
  'app/workspaces/analytics/tabs/override-fidelity-panel.component.scss',
  'app/workspaces/analytics/tabs/overview.component.scss', 'app/workspaces/analytics/tabs/rth-cf.component.scss',
  'app/workspaces/analytics/tabs/runner-endings.component.scss', 'app/workspaces/analytics/tabs/tuning.component.scss',
  'app/workspaces/analytics/tabs/variance-band-panel.component.scss', 'app/workspaces/calendar/calendar.component.scss',
  'app/workspaces/calendar/day/calendar-day.component.scss', 'app/workspaces/cancels/cancels-summary.component.scss',
  'app/workspaces/dashboard/dashboard.component.scss', 'app/workspaces/dashboard/panels/equity-candles.component.scss',
  'app/workspaces/dashboard/panels/trading-performance.component.scss',
  'app/workspaces/plans/plan-detail.component.scss', 'app/workspaces/reports/gates-tab.component.scss',
  'app/workspaces/risk/risk.component.scss', 'app/workspaces/system/logs-tab.component.scss',
  'app/workspaces/system/providers-tab.component.scss', 'app/workspaces/system/scan-tab.component.scss',
  'app/workspaces/system/settings-tab.component.scss', 'app/workspaces/system/system.component.scss',
  'app/workspaces/trades/strategy-record-card.component.scss', 'app/workspaces/watchlist/ticker-detail.component.scss',
  'app/workspaces/watchlist/watchlist.component.scss', 'styles.scss',
];

/** `--warn` or `--warn-soft` outside a comment (never `--warning`, never the `.warn` class). */
function readsWarn(source: string): boolean {
  return /--warn\b/.test(stripComments(source));
}

/** Every source once: allSources() skips styles/, allStyleSources() adds it. */
function warnReaders(): string[] {
  const sources = new Map<string, string>();
  for (const { name, source } of [...allSources(), ...allStyleSources()]) sources.set(name, source);
  return [...sources].filter(([, source]) => readsWarn(source)).map(([name]) => name).sort();
}

describe('v277 §1.2: every --warn reader is kept with a glyph, exempt with a reason, or pending', () => {
  const readers = warnReaders();
  const listed = [...Object.keys(KEEP), ...Object.keys(EXEMPT), ...PENDING_WARN];

  it('lists every file that reads --warn', () => {
    expect(readers.filter((name) => !listed.includes(name))).toEqual([]);
  });

  it('lists no file that has stopped reading it, and none twice', () => {
    expect(listed.filter((name) => !readers.includes(name))).toEqual([]);
    expect(new Set(listed).size).toBe(listed.length);
  });

  it.each(Object.entries(KEEP))('%s draws its glyph in its template', (_, [template, proof]) => {
    expect(readFileSync(join(SRC, template), 'utf8')).toContain(proof);
  });

  it('gives the glyph a fixed box and a gap before its words', () => {
    expect(componentCss('app/ui/icon.ts')).toMatch(/:host\(\.glyph\) \{\s*flex: none;\s*margin-inline-end: var\(--space-4\);\s*\}/);
  });
});
```

Before writing the list, confirm it is today's: the 64 names above must equal the output of

```bash
git grep -l -e '--warn' -- 'frontend/src/*.ts' 'frontend/src/*.scss' 'frontend/src/*.html' ':!*.spec.ts' \
  | grep -v -e 'ui/chart/indicator-panes.ts' -e 'ui/chart/plan-lines.ts' -e 'panels/equity-range.model.ts'
```

(those three name `--warn` only in comments). A difference means a task since `45d80b534` added or removed a reader:
put a new one in `PENDING_WARN` and say so in the task report.

- [ ] **Step 2: Add the top-bar spec assertions**

`frontend/src/app/shell/alarm-chip.spec.ts`: rename `it('takes the warning tone, never the loss red, and keeps only the dot on a phone', …)`
to `it('takes the warning tone with its glyph, never the loss red, and keeps only the glyph on a phone', …)` and add, after
`expect(sourceCss).toContain('color: var(--warn);');`:

```ts
    expect(sourceCss).not.toMatch(/\.dot\b/);
    expect(render({ kind: 'disconnected', text: 'Disconnected' }).el.querySelector('button sb-icon.glyph')).not.toBeNull();
```

`refresher-banner.spec.ts`, in `it('shows the exact alert when stalled', …)` after the `textContent` line:
`expect(strip?.querySelector('sb-icon.glyph')).not.toBeNull();`

`scan-progress.spec.ts`, in `it('stops claiming live progress once the record has gone stale', …)` after the
`toContain('stalled')` line: `expect(el.querySelector('.caption sb-icon.glyph')).not.toBeNull();`; in
`it('shows a determinate bar carrying the published percentage', …)`, on the element that test renders:
`expect(el.querySelector('sb-icon.glyph')).toBeNull();`

`regime-banner.spec.ts`, in `it('shows the Trend: prefix, …', …)` after the `.lead` line:
`expect(button.querySelector('.lead sb-icon.glyph')).not.toBeNull();` (the `.lead` text stays
`'Trend: Correction · Stress'`: the glyph has no text).

- [ ] **Step 3: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/shell/alarm-chip.spec.ts --include src/app/shell/regime-banner.spec.ts`
Expected: FAIL — `shock-pill` and `tape` read `--warn` unlisted; no top-bar template draws `name="risk"`;
`:host(.glyph)` is missing; the alarm chip has no glyph.

- [ ] **Step 4: Implement**

`frontend/src/app/ui/icon.component.scss`, append:

```scss
/* v277 §1.2: the warning glyph leading a kept --warn reader's words. It takes
   the words' colour (currentColor) and never shrinks in a flex row. */
:host(.glyph) {
  flex: none;
  margin-inline-end: var(--space-4);
}
```

Each changed template imports `Icon` from `'../ui/icon'` (`'../../ui/icon'` in `login.ts`) and adds it to `imports:`
(`login.ts`: `imports: [Button, RouterLink, TextInput, Icon]`; `regime-banner.ts`: `imports: [Button, Chip, Icon]`;
`refresher-banner.ts` gains `imports: [Icon]` if it has none). The glyph is always `<sb-icon class="glyph" name="risk" title="" />`.

| File | From | To |
|---|---|---|
| `alarm-chip.ts` | `<span class="dot" aria-hidden="true"></span><span class="text">` | `<sb-icon class="glyph" name="risk" title="" /><span class="text">` |
| `alarm-chip.ts` doc comment | `Below 640px only the dot shows` | `Below 640px only the warning glyph shows` |
| `alarm-chip.component.scss` | the `/* A status dot … */` comment and the whole `.dot { … }` rule | deleted |
| `login/login.html` | `<p class="error" role="alert">{{ message }}</p>` | `<p class="error" role="alert"><sb-icon class="glyph" name="risk" title="" />{{ message }}</p>` |
| `refresher-banner.ts` | `role="alert">Prices paused: refresher not running</div>` | `role="alert"><sb-icon class="glyph" name="risk" title="" />Prices paused: refresher not running</div>` |
| `regime-banner.ts` | `<span class="lead">Trend: {{ b.label }}</span>` | `<span class="lead"><sb-icon class="glyph" name="risk" title="" />Trend: {{ b.label }}</span>` |
| `scan-progress.ts` | `<p class="caption" aria-live="polite">{{ caption() }}</p>` | `<p class="caption" aria-live="polite">@if (mode() === 'stalled') {<sb-icon class="glyph" name="risk" title="" />}{{ caption() }}</p>` |
| `shock-pill.component.scss` | `.shock-pill[data-label='RECOVERY'] {\n  color: var(--warn);\n  background: var(--warn-soft);\n}` | `.shock-pill[data-label='RECOVERY'] {\n  color: var(--text-muted);\n}` (the border is `currentColor`, so it mutes with the words) |
| `tape/tape.component.scss` | `.shock-badge[data-label='RECOVERY'] .shock-label,\n.shock-vix {\n  color: var(--warn);\n}` | the same two selectors with `color: var(--text-muted);` |

Above the shock-pill and tape rules, write the reason once each:
`/* v277 §1.2: RECOVERY is the calm after a shock and "VIX missing" a feed gap: context, so muted. SHOCK stays --neg. */`

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/shell/alarm-chip.spec.ts --include src/app/shell/refresher-banner.spec.ts --include src/app/shell/scan-progress.spec.ts --include src/app/shell/regime-banner.spec.ts --include src/app/shell/login/login.spec.ts --include src/app/shell/shock-pill.spec.ts --include src/app/shell/tape/tape.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/icon.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/primitives.spec.ts`
Expected: all pass (drop an `--include` whose file does not exist). The glyph has no text, so every existing
`textContent.trim()` assertion is unchanged; one that fails means the glyph landed inside the wrong element.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/warn-readers.spec.ts frontend/src/app/ui/icon.component.scss \
  frontend/src/app/shell/alarm-chip.ts frontend/src/app/shell/alarm-chip.component.scss frontend/src/app/shell/alarm-chip.spec.ts \
  frontend/src/app/shell/login/login.html frontend/src/app/shell/login/login.ts \
  frontend/src/app/shell/refresher-banner.ts frontend/src/app/shell/refresher-banner.spec.ts \
  frontend/src/app/shell/regime-banner.ts frontend/src/app/shell/regime-banner.spec.ts \
  frontend/src/app/shell/scan-progress.ts frontend/src/app/shell/scan-progress.spec.ts \
  frontend/src/app/shell/shock-pill.component.scss frontend/src/app/shell/tape/tape.component.scss
git commit -m "feat(ui): v277 lists every --warn reader; the top bar's warnings lead with a glyph (V277-14)"
```

### Task V277-14b: `--warn` keep or mute: the live dock

**Model:** sonnet — six template or SCSS edits from a table, two muted ages, and assertions beside existing spec cases; one selector change needs care (`.warn` also matched the muted "As of").

**Files:**
- Modify (kept, glyph added): `frontend/src/app/shell/live/live-activity-section.ts` + `.component.scss`,
  `live-bot-section.ts`, `live-edge-tab.ts` + `.component.scss`, `live-strip.ts` + `.component.scss`,
  `live-heat-section.ts` + `.component.scss`
- Modify (muted): `frontend/src/app/shell/live/live-awaiting-section.component.scss`
- Unchanged, listed as kept: `live-fold-strip` (it already counts warnings with icons), `live-bot-section.component.scss`
- Modify: `frontend/src/app/ui/warn-readers.spec.ts` (the seven live entries leave `PENDING_WARN`)
- Test: `frontend/src/app/shell/live/live-edge-tab.spec.ts`, `live-strip.spec.ts`, `live-heat-section.spec.ts`,
  `live-bot-section.spec.ts`, `live-activity-section.spec.ts`

**Interfaces:**
- Consumes: V277-14's `warn-readers.spec.ts` (`KEEP`, `PENDING_WARN`, `WARNING_ICON`) and `:host(.glyph)`.
- Produces: nothing new; `PENDING_WARN` loses the seven `app/shell/live/` names.

**Keep or mute (live dock):**

| File | Reader | Verdict | Why |
|---|---|---|---|
| `live-activity-section` | `.warn` (`.scan-warning`), `.tone-warning .dot` | keep; glyph before the words, and on warning rows in place of the dot | "No scan since 09:00" in the session; a warning event |
| `live-bot-section` | `.warn dd` | keep; glyph in the value | scanner down, stale scan, stream down, killswitch engaged |
| `live-edge-tab`, `live-strip` | `.warn`, `.warn .dot`, `.heat.near` | keep; the dot becomes the glyph while warned | a live warning exists; the label names it |
| `live-fold-strip` | `.warn`, `.warn .dot` | keep, unchanged | already counts warnings with icons and names them |
| `live-heat-section` | `.warn` on at-risk and util, `.fill.warn` | keep; glyph on the util line | heat near or over the cap |
| `live-heat-section`, `live-awaiting-section` | `.as-of.warn` | **mute** | an ordinary age |

- [ ] **Step 1: Write the failing tests**

`live/live-edge-tab.spec.ts` and `live/live-strip.spec.ts`, in the `it.each(ALL)` warning test after
`expect(button.classList).toContain('warn');`:

```ts
    expect(button.querySelector('sb-icon.glyph')).not.toBeNull();
    expect(button.querySelector('.dot')).toBeNull();
```

and in each no-warning test, beside `expect(button.classList).not.toContain('warn');`:
`expect(button.querySelector('sb-icon.glyph')).toBeNull();`

`live/live-heat-section.spec.ts`: in `it('turns amber at 80 % and says Over cap above 100 %, …', …)` after its first line add
`expect(mount(heat({ utilisation_pct: 80 })).el.querySelector('.util sb-icon.glyph')).not.toBeNull();`, and add a case
(import `componentCss` from `'../../ui/testing/component-css'` if the file lacks it):

```ts
  it('v277: leaves a stale "As of" muted; only the heat lines take the warning colour', () => {
    const css = componentCss('app/shell/live/live-heat-section.ts');
    expect(css).not.toMatch(/\.as-of\.warn/);
    expect(css).toMatch(/\.at-risk\.warn,\s*\.util\.warn \{\s*color: var\(--warn\);/);
  });
```

`live/live-bot-section.spec.ts`, in `it('renders a titled section of label/value rows, warning rows marked', …)` after the
`filter(…)` assertion:

```ts
    for (const row of rows) {
      expect(row.querySelector('dd sb-icon.glyph') !== null).toBe(row.classList.contains('warn'));
    }
```

`live/live-activity-section.spec.ts`, in `it('warns No scan since 09:00 (5h ago) when the bot stopped, …', …)` after
`expect(warning.classList).toContain('warn');`: `expect(warning.querySelector('sb-icon.glyph')).not.toBeNull();` and add
(same import):

```ts
  it('v277: a warning row leads with the glyph, the other tones keep their dot', () => {
    const css = componentCss('app/shell/live/live-activity-section.ts');
    expect(css).not.toMatch(/\.tone-warning \.dot/);
    expect(css).toMatch(/\.tone-warning \.glyph \{[^}]*color: var\(--warn\)/);
  });
```

`live/live-awaiting-section.spec.ts` keeps its line 92 (`classList` still holds `warn`: the class stays as a hook).

`frontend/src/app/ui/warn-readers.spec.ts`: delete the seven `'app/shell/live/…'` names from `PENDING_WARN` and add to
`KEEP`, in name order after the alarm chip:

```ts
  'app/shell/live/live-activity-section.component.scss': ['app/shell/live/live-activity-section.ts', WARNING_ICON],
  'app/shell/live/live-bot-section.component.scss': ['app/shell/live/live-bot-section.ts', WARNING_ICON],
  'app/shell/live/live-edge-tab.component.scss': ['app/shell/live/live-edge-tab.ts', WARNING_ICON],
  'app/shell/live/live-fold-strip.component.scss': ['app/shell/live/live-fold-strip.ts', 'class="item warnings"'],
  'app/shell/live/live-heat-section.component.scss': ['app/shell/live/live-heat-section.ts', WARNING_ICON],
  'app/shell/live/live-strip.component.scss': ['app/shell/live/live-strip.ts', WARNING_ICON],
```

(`live-awaiting-section` goes nowhere: once muted it no longer reads `--warn`.)

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/shell/live/live-heat-section.spec.ts --include src/app/shell/live/live-edge-tab.spec.ts`
Expected: FAIL — `live-awaiting-section.component.scss` reads `--warn` unlisted; the live templates draw no glyph;
`.as-of.warn` is still in the heat stylesheet.

- [ ] **Step 3: Implement**

Each changed `.ts` imports `Icon` from `'../../ui/icon'` and adds it to its component's `imports:` (create the array if
the component has none). The glyph is `<sb-icon class="glyph" name="risk" title="" />`.

| File | From | To |
|---|---|---|
| `live-activity-section.ts` | `<p class="scan-warning warn" role="status">{{ warning }}</p>` | `<p class="scan-warning warn" role="status"><sb-icon class="glyph" name="risk" title="" />{{ warning }}</p>` |
| `live-activity-section.ts` | in the `li`: `<span class="dot" aria-hidden="true"></span>` | `@if (row.tone === 'warning') { <sb-icon class="glyph" name="risk" title="" /> } @else { <span class="dot" aria-hidden="true"></span> }` |
| `live-activity-section.component.scss` | `.tone-warning .dot {\n  background: var(--warn);\n}` | `.tone-warning .glyph {\n  grid-row: span 2;\n  align-self: center;\n  margin-inline-end: 0;\n  color: var(--warn);\n}` (the grid's column gap spaces it) |
| `live-bot-section.ts` | `<dd>{{ row.value }}</dd>` | `<dd>@if (row.warn) {<sb-icon class="glyph" name="risk" title="" />}{{ row.value }}</dd>` |
| `live-edge-tab.ts` | `<span class="dot" aria-hidden="true"></span>` | `@if (warn()) { <sb-icon class="glyph" name="risk" title="" /> } @else { <span class="dot" aria-hidden="true"></span> }` |
| `live-edge-tab.component.scss` | `.warn .dot {\n  background: var(--warn);\n}` | deleted (the glyph takes `.warn`'s colour) |
| `live-strip.ts` | `<span class="dot" aria-hidden="true"></span>` | `@if (warnings().length > 0) { <sb-icon class="glyph" name="risk" title="" /> } @else { <span class="dot" aria-hidden="true"></span> }` |
| `live-strip.component.scss` | `.warn .dot {\n  background: var(--warn);\n}` | `.warn .glyph {\n  color: var(--warn);\n}` |
| `live-heat-section.ts` | `<p class="util" [class.warn]="warn()">{{ view().utilisation }}</p>` | `<p class="util" [class.warn]="warn()">@if (warn()) {<sb-icon class="glyph" name="risk" title="" />}{{ view().utilisation }}</p>` |
| `live-heat-section.component.scss` | `.warn,\n.as-of.warn {` | `.at-risk.warn,\n.util.warn {` (the rule's body is unchanged) |
| `live-awaiting-section.component.scss` | `.as-of.warn {\n  color: var(--warn);\n}` | deleted |

Above the heat selector and in place of the awaiting rule, one comment each:
`/* v277 §1.2: an "As of" age is muted even when stale; its warn class stays as the spec's state hook. */`

The edge tab is drawn rotated (`writing-mode`); the 16px glyph takes the dot's place in the column. Check it at
1024px and 1440px in the dev server before committing: it must sit centred above "Live", not beside it.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/shell/live/live-edge-tab.spec.ts --include src/app/shell/live/live-strip.spec.ts --include src/app/shell/live/live-heat-section.spec.ts --include src/app/shell/live/live-bot-section.spec.ts --include src/app/shell/live/live-activity-section.spec.ts --include src/app/shell/live/live-awaiting-section.spec.ts --include src/app/shell/live/live-fold-strip.spec.ts --include src/app/shell/live/live-dock.spec.ts --include src/app/shell/shell.spec.ts`
Expected: all pass. `live-dock.spec.ts:75` and `shell.spec.ts:1646,1693` still find the `warn` class on the heat line,
the edge tab and the strip.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/warn-readers.spec.ts frontend/src/app/shell/live
git commit -m "feat(ui): v277 live dock warnings lead with a glyph; a stale As-of age is muted (V277-14b)"
```

### Task V277-14c: `--warn` keep or mute: the ui primitives

**Model:** sonnet — eighteen primitives classified from a table: five gain the glyph through one `@if`, eleven change one SCSS rule, the share bar loses a false tone with its one caller; four spec pins rewritten.

**Files:**
- Modify (kept, glyph added): `frontend/src/app/ui/async.ts` + `async.component.scss` (the stale chip is muted),
  `frontend/src/app/ui/chip.ts`, `frontend/src/app/ui/layout.ts`, `frontend/src/app/ui/metric-card.ts`,
  `frontend/src/app/ui/metric-chip.ts`, `frontend/src/app/ui/figure.ts`
- Unchanged, listed as kept: `as-of-mark` (it draws `⚠︎` and "refresh failed" with Retry)
- Modify (muted): `frontend/src/app/ui/chart/live-pill.component.scss`, `chart/r-ruler.component.scss`,
  `data-table/data-table.component.scss`, `empty-state.component.scss`, `excursion-estimate.component.scss`,
  `freshness.component.scss`, `incomplete-note.component.scss`, `market-value.component.scss`,
  `panel-header.component.scss`, `status-cell.component.scss`
- Modify (tone deleted): `frontend/src/app/ui/share-bar.ts` + `share-bar.component.scss`,
  `frontend/src/app/workspaces/analytics/tabs/execution.ts` (its one `'warn'` segment becomes `'muted'`)
- Modify: `frontend/src/app/ui/warn-readers.spec.ts` (the eighteen ui entries leave `PENDING_WARN`)
- Test: `frontend/src/app/ui/async.spec.ts`, `chip.spec.ts`, `chart/live-pill.spec.ts`, `empty-state.spec.ts`,
  `panel-header.spec.ts`, `metric-card.spec.ts`, `metric-chip.spec.ts`, `figure.spec.ts`

**Interfaces:**
- Consumes: V277-14's `warn-readers.spec.ts` and `:host(.glyph)`; V277-11b's `chip.ts` (inputs `label`, `tone`).
- Produces: a `warn` chip draws the glyph itself, so V277-15 drops the `! ` it typed into the regime chip's
  "caution". `ShareSegment.tone` is `'pos' | 'neg' | 'muted' | 'accent'`. `MetricCard` and `MetricChip` gain
  `protected readonly cautioned: Signal<boolean>`.

**Keep or mute (ui):**

| File | Reader | Verdict | Why |
|---|---|---|---|
| `async` | `.retry-bar` | keep; glyph before "Refresh failed" | a refetch failed over the data on screen |
| `async` | `.refresh-chip.stale` | **mute** | the chip states the price time, an age |
| `as-of-mark` | `.as-of--failed` | keep, unchanged | `⚠︎`, "refresh failed" and Retry |
| `chip` | `.warn` | keep; a `warn` chip draws the glyph | the caution tone; V277-15 re-tones callers that are not a caution |
| `layout.panel` | `.panel-problem` | keep; glyph | a panel's data problem ("6 hours stale: the last refresh failed") |
| `metric-card`, `metric-chip`, `figure` | `.warn` (tone `caution`, tint `warn`) | keep; glyph leads the label | heat near the cap, the only caution a figure shows |
| `live-pill` | stale border and chip | **mute** | the chip says how old the price is |
| `r-ruler` | `.overflow` dot | **mute** | a price past the ruler's end is a position, not an alarm |
| `data-table` | `.lagging` row tint | **mute** | its own comment: only stale, never urgent |
| `empty-state` | `.reason.awaiting` | **mute** | "Awaiting data" |
| `excursion-estimate`, `incomplete-note` | `:host`, `.incomplete` | **mute** | an estimate and unpriced rows are caveats |
| `freshness`, `market-value`, `status-cell` | `.stale`, `.mv-age`, `.hint.stale` | **mute** | ages ("as of … · stale", "12 s ago", "delayed") |
| `panel-header` | `.all-time` | **mute** | the spec names it |
| `share-bar` | `[data-tone='warn']` | tone deleted | its one caller colours "unrecorded" exits, a category |

- [ ] **Step 1: Write the failing tests**

`async.spec.ts:372` — `expect(ruleBody(css, '.refresh-chip.stale')).toContain('color: var(--warn);');` becomes:

```ts
    expect(ruleBody(css, '.refresh-chip.stale')).toContain('color: var(--text-muted);');
    expect(ruleBody(css, '.refresh-chip.stale')).not.toContain('--warn');
    expect(ruleBody(css, '.retry-bar')).toContain('var(--warn)');
```

and in the case that finds `.retry-bar` with `role="alert"`, add `expect(bar.querySelector('.retry-text sb-icon.glyph')).not.toBeNull();`
(use the variable that case already holds for the bar).

`chip.spec.ts`, after the tone loop:

```ts
  it('v277: a warn chip leads its words with the warning glyph; no other tone draws one', () => {
    expect(render('warn').querySelector('sb-icon.glyph')).not.toBeNull();
    expect(render('warn').textContent!.trim()).toBe('Swing');
    for (const tone of ['neutral', 'good', 'info', 'bad', 'muted', 'q2'] as ChipTone[]) {
      expect(render(tone).querySelector('sb-icon')).toBeNull();
    }
  });
```

`chart/live-pill.spec.ts:143-147` — the case becomes
`it('never takes a pointer, is opaque, and leaves stale in the muted chip colour (v277: an age)', …)` with
`expect(css).toMatch(/data-state=["']?stale["']?[^{]*\{[^}]*var\(--warn\)/);` replaced by `expect(css).not.toMatch(/--warn/);`.

`empty-state.spec.ts:24` — the case is renamed `'marks missing data as awaiting and leaves both reasons muted (v277)'`
and `expect(ruleBody(SOURCE_CSS, '.reason.awaiting')).toBe('color: var(--warn);');` becomes
`expect(SOURCE_CSS).not.toMatch(/--warn/);` (both `classList` checks stay).

`panel-header.spec.ts:120` — `toBe('color: var(--warn);')` becomes `toBe('color: var(--text-muted);')`; rename its case to say
"muted" if its title says "amber" or "warning".

`metric-card.spec.ts`, in `it('colours a warning figure without tinting the card', …)` after the `classList` line:
`expect(host.querySelector('.label sb-icon.glyph')).not.toBeNull();` and, in the case at :42 that checks no tone class,
`expect(host.querySelector('sb-icon.glyph')).toBeNull();` (use that case's `host`).

`metric-chip.spec.ts` (inside its describe, whose `beforeEach` provides zoneless change detection; import `MetricChip`
if it is not yet imported):

```ts
  it('v277: a caution figure leads its label with the warning glyph', () => {
    const f = TestBed.createComponent(MetricChip);
    f.componentRef.setInput('label', 'Heat');
    f.componentRef.setInput('value', 82);
    f.componentRef.setInput('tone', 'caution');
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('.label sb-icon.glyph')).not.toBeNull();
  });
```

`figure.spec.ts:13`, inside `it('uses caution and absent states', …)` add
`expect(figure(82, 'caution').querySelector('.sb-label sb-icon.glyph')).not.toBeNull();` and
`expect(figure(82, 'pnl').querySelector('sb-icon')).toBeNull();` (`figure(…)` returns the host its other assertions query).

`warn-readers.spec.ts`: delete the eighteen `'app/ui/…'` names from `PENDING_WARN` and add to `KEEP`, in name order:

```ts
  'app/ui/as-of-mark.component.scss': ['app/ui/as-of-mark.ts', '{{ glyph }}'],
  'app/ui/async.component.scss': ['app/ui/async.ts', WARNING_ICON],
  'app/ui/chip.component.scss': ['app/ui/chip.ts', WARNING_ICON],
  'app/ui/figure.figure.component.scss': ['app/ui/figure.ts', WARNING_ICON],
  'app/ui/layout.panel.component.scss': ['app/ui/layout.ts', WARNING_ICON],
  'app/ui/metric-card.component.scss': ['app/ui/metric-card.ts', WARNING_ICON],
  'app/ui/metric-chip.component.scss': ['app/ui/metric-chip.ts', WARNING_ICON],
```

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/ui/chip.spec.ts --include src/app/ui/async.spec.ts`
Expected: FAIL — eleven muted ui files still read `--warn` unlisted; no warn chip draws a glyph; the stale chip is orange.

- [ ] **Step 3: Implement the kept primitives**

Each changed `.ts` imports `Icon` from `'./icon'` and adds it to `imports:` (`chip.ts` `Chip`: `imports: [Icon]`;
`figure.ts` `Figure`: `imports: [CountUp, Icon]`; `metric-chip.ts`: `imports: [CountUp, Icon]`; `metric-card.ts`:
`imports: [CountUp, Spinner, Hint, Icon]`; `async.ts` adds `Icon` beside its existing imports; the `Panel` component
in `layout.ts` already imports `Icon`).

| File | From | To |
|---|---|---|
| `async.ts` | `<p class="retry-text">Refresh failed. Showing the last data.</p>` | `<p class="retry-text"><sb-icon class="glyph" name="risk" title="" />Refresh failed. Showing the last data.</p>` |
| `async.component.scss` | in `.refresh-chip.stale`: `background: var(--warn-soft); color: var(--warn);` | `color: var(--text-muted);` (the chip keeps `.refresh-chip`'s `--surface-raised`) |
| `chip.ts` | `` template: `<span class="chip" [class]="tone()">{{ label() }}</span>`, `` | `` template: `<span class="chip" [class]="tone()">@if (tone() === 'warn') {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span>`, `` |
| `layout.ts` | `<p class="panel-problem" role="status">{{ reason }}</p>` | `<p class="panel-problem" role="status"><sb-icon class="glyph" name="risk" title="" />{{ reason }}</p>` |
| `figure.ts` | `<span class="sb-label">{{ label() }}</span>` | `<span class="sb-label">@if (toneClass() === 'warn') {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span>` |
| `metric-card.ts` | `<span class="label sb-label">{{ label() }}</span>` | `<span class="label sb-label">@if (cautioned()) {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span>` |
| `metric-chip.ts` | `<span class="label">{{ label() }}</span>` | `<span class="label">@if (cautioned()) {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span>` |

In `MetricCard` and in `MetricChip`, below `valueClass`:

```ts
  /** v277 §1.2: a caution figure names itself with the warning glyph, never colour alone. */
  protected readonly cautioned = computed(() => this.valueClass().split(' ').includes('warn'));
```

In `chip.ts`'s doc comment above `@Component` for `Chip`, add the sentence: "A `warn` chip leads with the warning glyph
(v277 §1.2), so a caller types only the words."

- [ ] **Step 4: Implement the muted primitives and the share bar**

| File | From | To |
|---|---|---|
| `chart/live-pill.component.scss` | `:host([data-state='stale']) {\n  border-color: var(--warn);\n}` and `:host([data-state='stale']) .chip {\n  color: var(--warn);\n}` | both deleted; one comment in their place: `/* v277 §1.2: STALE is an age, so the chip keeps its muted colour; the words say it. */` |
| `chart/r-ruler.component.scss` | `&.overflow { background: var(--warn); }` | `&.overflow { background: var(--text-muted); }` |
| `data-table/data-table.component.scss` | `color-mix(in srgb, var(--warn) 8%, transparent)` and, in the `.has-position` comment, `--pos instead of --warn.` | `color-mix(in srgb, var(--text-muted) 8%, transparent)` and `--pos instead of --text-muted.` |
| `empty-state.component.scss` | the comment `/* A measured zero is … repeats it. */` and `.reason.awaiting {\n  color: var(--warn);\n}` | `/* v277 §1.2: "Awaiting data" and "Result: 0" are both muted; the words tell them apart. */` (rule deleted) |
| `excursion-estimate.component.scss` | `color: var(--warn);` | `color: var(--text-muted);` |
| `freshness.component.scss` | `.stale {\n  color: var(--warn);\n}` | deleted (the base is `--text-muted`; " · stale" says it) |
| `incomplete-note.component.scss` | `color: var(--warn);` | `color: var(--text-muted);` |
| `market-value.component.scss` | `[data-tone='stale'] .mv-age,\n[data-tone='stalled'] .mv-age {\n  color: var(--warn);\n}` | deleted (`.mv-meta` is `--text-muted`; `failed` keeps `--neg`) |
| `panel-header.component.scss` | `.all-time {\n  color: var(--warn);\n}` | `.all-time {\n  color: var(--text-muted);\n}` |
| `status-cell.component.scss` | the comment `/* --warn is the design system's designated token for stale data …` and `.hint.stale {\n  color: var(--warn);\n}` | `/* v277 §1.2: "delayed" is an age, muted like the other hints; its own hint explains it. */` (rule deleted) |
| `share-bar.ts` | `tone?: 'pos' \| 'neg' \| 'warn' \| 'muted' \| 'accent';` | `tone?: 'pos' \| 'neg' \| 'muted' \| 'accent';` |
| `share-bar.component.scss` | `[data-tone='warn'] {\n  background: var(--warn);\n}` | deleted |
| `workspaces/analytics/tabs/execution.ts` | `tone: r.reason === 'other' ? 'warn' : 'accent'` | `tone: r.reason === 'other' ? 'muted' : 'accent'` |

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/ui/async.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/chip.spec.ts --include src/app/ui/chart/live-pill.spec.ts --include src/app/ui/chart/r-ruler.spec.ts --include src/app/ui/empty-state.spec.ts --include src/app/ui/panel-header.spec.ts --include src/app/ui/metric-card.spec.ts --include src/app/ui/metric-chip.spec.ts --include src/app/ui/figure.spec.ts --include src/app/ui/freshness.spec.ts --include src/app/ui/market-value.spec.ts --include src/app/ui/status-cell.spec.ts --include src/app/ui/share-bar.spec.ts --include src/app/ui/layout.spec.ts --include src/app/workspaces/analytics/tabs/execution.spec.ts --include src/app/workspaces/trades/why/sizing-panel.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/type-gates.spec.ts`
Expected: all pass (drop an `--include` whose file does not exist). `sizing-panel.spec.ts:44` still finds `.warn` on
the fragile chip; `gallery.spec.ts:197` still renders the `warn` tone.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui frontend/src/app/workspaces/analytics/tabs/execution.ts
git commit -m "feat(ui): v277 primitives keep --warn only with a glyph; ages, estimates and all-time are muted (V277-14c)"
```

### Task V277-15: `--warn` keep or mute: Analytics, Calendar, Cancels, Dashboard, Plans, Reports, Research

**Model:** sonnet — sixteen workspace stylesheets classified from a table (mostly one-line mutes), three glyphs added, two dead rules and one unused tone deleted, three chip callers re-toned with their spec pins.

**Files:**
- Modify (muted): `frontend/src/app/workspaces/analytics/scope-bar.component.scss`,
  `analytics/tabs/benchmark.component.scss`, `analytics/tabs/override-fidelity-panel.component.scss`,
  `analytics/tabs/overview.component.scss`, `analytics/tabs/variance-band-panel.component.scss`,
  `calendar/calendar.component.scss`, `calendar/day/calendar-day.component.scss`,
  `cancels/cancels-summary.component.scss`, `dashboard/panels/trading-performance.component.scss`,
  `reports/gates-tab.component.scss`
- Modify (kept, glyph added): `analytics/tabs/rth-cf.ts`, `analytics/tabs/tuning.ts`, `plans/plan-detail.ts`
- Modify (tone renamed): `analytics/tabs/runner-endings.ts` + `runner-endings.component.scss`
- Modify (dead rule or tone deleted): `dashboard/dashboard.component.scss`, `dashboard/panels/equity-candles.component.scss`,
  `dashboard/panels/equity-range.model.ts` (`PnlTone` loses `'warn'`, comment)
- Modify (chip callers that are not a caution): `frontend/src/app/stores/reports.store.ts` (`WEAK`),
  `frontend/src/app/workspaces/research/research.ts` (`SCREEN-UNDERPOWERED`),
  `frontend/src/app/workspaces/trades/why/regime-chip.ts` (`'! caution'` → `'caution'`)
- Modify: `frontend/src/app/ui/warn-readers.spec.ts`
- Test: `frontend/src/app/workspaces/analytics/tabs/runner-endings.spec.ts`, `frontend/src/app/stores/reports.store.spec.ts`,
  `frontend/src/app/workspaces/research/research.spec.ts`, `frontend/src/app/workspaces/trades/why/regime-chip.spec.ts`

**Interfaces:**
- Consumes: V277-12's workspace SCSS (no uppercase, spacing or weight 700); V277-14c's chip, which draws the glyph for
  `tone="warn"`; `warn-readers.spec.ts`.
- Produces: `EndingTone = 'pos' | 'neg' | 'muted' | 'accent'`; `PnlTone = 'pos' | 'neg' | 'neutral'`.
  `PENDING_WARN` keeps only the ten Risk, System, Trades, Watchlist and `styles.scss` names, for V277-15b.

**Keep or mute:**

| File | Reader | Verdict | Why |
|---|---|---|---|
| `scope-bar` | `.fx-caveat`, `.all-time` | **mute** | an FX caveat; "all-time" (spec) |
| `benchmark` | `.banner` (mixed currency), `.stale` (old bars) | **mute** | caveats and an age |
| `override-fidelity-panel` | `.approx` | **mute** | an approximation note |
| `overview` | `.pairs .missing dd`, `.weak-note` | **mute** | missing pair, thin sample |
| `rth-cf` | `.verdict.off` | keep; glyph | "Verdict: switch extended-hours entries off": the partner acts on it |
| `runner-endings` | `[data-tone='warn']` (`Other`, `Giveback`) | tone renamed `muted` | categories of ending, not cautions |
| `tuning` | `.alert` | keep; glyph | a tuning job failed (role alert) |
| `variance-band-panel` | `rough` zone, `.caveat` | **mute** | a band position and a caveat |
| `calendar`, `calendar-day` | `.fx-caveat`, `.stale` | **mute** | a caveat and an age |
| `cancels-summary` | `.small-n` | **mute** | thin sample |
| `dashboard` | `.table-error` | rule deleted | no dashboard template uses the class |
| `equity-candles`, `trading-performance` | `[data-tone='warn']` | rule deleted | no `PnlTone` producer returns `'warn'` |
| `trading-performance` | `.stale-hint` | **mute** | an age |
| `plan-detail` | `.risk-notice .warn`, `.gap.cut` | keep; the `⚠` lines already lead with it, a cut gap line gains the glyph | a size cut for gap risk |
| `gates-tab` | `.label`, `.over-cap` | **mute** | descriptive labels of a study |
| chips: `WEAK`, `SCREEN-UNDERPOWERED` | `tone 'warn'` | re-toned `'muted'` | a weak or underpowered result is a thin sample |
| chips: `GATE COSTS`, a failed tuning job, earnings, fragile stop, regime caution | `tone 'warn'` | keep | each changes what the reader does; the chip now draws the glyph |

- [ ] **Step 1: Write the failing tests**

`runner-endings.spec.ts`: `{ tp2: 'pos', trail: 'accent', floor: 'neg', other: 'warn', giveback: 'warn' }` becomes
`{ tp2: 'pos', trail: 'accent', floor: 'neg', other: 'muted', giveback: 'muted' }`; at :39 `tone: 'warn'` becomes
`tone: 'muted'`; at :125 `['pos', 'neg', 'warn', 'accent']` becomes `['pos', 'neg', 'muted', 'accent']`.

`stores/reports.store.spec.ts:54`: `{ label: 'WEAK', tone: 'warn', … }` becomes `{ label: 'WEAK', tone: 'muted', … }`.

`research/research.spec.ts:162`: `expect(VERDICT_TONE['SCREEN-UNDERPOWERED']).toBe('warn');` becomes `.toBe('muted');`.

`trades/why/regime-chip.spec.ts:11`: `['caution', { label: 'caution', tone: 'warn', text: '! caution' }],` becomes
`['caution', { label: 'caution', tone: 'warn', text: 'caution' }],`; any other `'! caution'` in the file becomes `'caution'`
(the chip's glyph replaces the typed `!`).

`warn-readers.spec.ts`: delete from `PENDING_WARN` the sixteen names of the files in the table above (every `analytics/`,
`calendar/`, `cancels/`, `dashboard/`, `plans/` and `reports/` entry) and add to `KEEP`, in name order:

```ts
  'app/workspaces/analytics/tabs/rth-cf.component.scss': ['app/workspaces/analytics/tabs/rth-cf.ts', WARNING_ICON],
  'app/workspaces/analytics/tabs/tuning.component.scss': ['app/workspaces/analytics/tabs/tuning.ts', WARNING_ICON],
  'app/workspaces/plans/plan-detail.component.scss': ['app/workspaces/plans/plan-detail.ts', WARNING_ICON],
```

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/workspaces/analytics/tabs/runner-endings.spec.ts --include src/app/stores/reports.store.spec.ts`
Expected: FAIL — thirteen muted or dead files still read `--warn` unlisted; the three kept templates draw no glyph;
the tones are still `'warn'`.

- [ ] **Step 3: Implement the mutes and deletions**

| File | From | To |
|---|---|---|
| `analytics/scope-bar.component.scss` | `color: var(--warn);` in `.fx-caveat` and in `.all-time` | `color: var(--text-muted);` (both) |
| `analytics/tabs/benchmark.component.scss` | `color: var(--warn);` in `.banner,\n.stale` | `color: var(--text-muted);` |
| `analytics/tabs/override-fidelity-panel.component.scss` | `color: var(--warn);` in `.approx` | `color: var(--text-muted);` |
| `analytics/tabs/overview.component.scss` | `color: var(--warn);` in `.pairs .missing dd`; `.weak-note { margin: 0; color: var(--warn); …` | `color: var(--text-muted);` (both) |
| `analytics/tabs/variance-band-panel.component.scss` | `background: var(--warn);` in `[data-zone='rough'] .key,\n.seg[data-zone='rough']`; `color: var(--warn);` in `.caveat` | `background: var(--text-muted);`; `color: var(--text-muted);` |
| `calendar/calendar.component.scss` | `color: var(--warn);` in `.fx-caveat` | `color: var(--text-muted);` |
| `calendar/day/calendar-day.component.scss` | `color: var(--warn);` in `.stale` | `color: var(--text-muted);` |
| `cancels/cancels-summary.component.scss` | `color: var(--warn);` in `.small-n` | `color: var(--text-muted);` |
| `dashboard/dashboard.component.scss` | the comment `/* The panel is flush so the table can run edge to edge; …` and the `.table-error { … }` rule | deleted (confirm first: `git grep -n "table-error" -- frontend/src/app/workspaces/dashboard` lists only this stylesheet) |
| `dashboard/panels/equity-candles.component.scss` | `.part[data-tone='warn'] {\n  color: var(--warn);\n}` | deleted |
| `dashboard/panels/trading-performance.component.scss` | `color: var(--warn);` in `.stale-hint`; `.mobile-summary [data-tone='warn'] strong {\n    color: var(--warn);\n  }` | `color: var(--text-muted);`; the second rule deleted |
| `dashboard/panels/equity-range.model.ts` | ``/** `pos` = good for the account (`--pos`), `neg` = bad (`--neg`), `warn` =\n *  risk near its cap (`--warn`), `neutral` = no judgement or no data`` and `export type PnlTone = 'pos' \| 'neg' \| 'warn' \| 'neutral';` | ``/** `pos` = good for the account (`--pos`), `neg` = bad (`--neg`), `neutral` =\n *  no judgement or no data`` (the rest of the comment stays) and `export type PnlTone = 'pos' \| 'neg' \| 'neutral';` |
| `reports/gates-tab.component.scss` | `color: var(--warn);` in `.label,\n.over-cap` | `color: var(--text-muted);` |
| `analytics/tabs/runner-endings.ts` | `export type EndingTone = 'pos' \| 'neg' \| 'warn' \| 'accent';`; `tone: 'warn'` on `other` and `giveback` | `'pos' \| 'neg' \| 'muted' \| 'accent'`; `tone: 'muted'` on both |
| `analytics/tabs/runner-endings.component.scss` | `[data-tone='warn'] {\n  --tone: var(--warn);\n}` | `[data-tone='muted'] {\n  --tone: var(--text-muted);\n}` |
| `stores/reports.store.ts` | `WEAK: 'warn',` (in `ATTRIBUTION_TONE`) | `WEAK: 'muted',` |
| `workspaces/research/research.ts` | `'SCREEN-UNDERPOWERED': 'warn',` | `'SCREEN-UNDERPOWERED': 'muted',` |
| `workspaces/trades/why/regime-chip.ts` | `caution: { label: 'caution', tone: 'warn', text: '! caution' },` | `caution: { label: 'caution', tone: 'warn', text: 'caution' },` |

After the `PnlTone` change, `npx tsc` errors (if any) name a place that still compares a `PnlTone` with `'warn'`: there is
none on `45d80b534`; if one appeared since, it is a caller to re-tone, not a reason to keep the member.

- [ ] **Step 4: Implement the kept glyphs**

Each file imports `Icon` from `'../../../ui/icon'` (`'../../ui/icon'` in `plans/plan-detail.ts`) and adds it to its
component's `imports:` (`tuning.ts`: `imports: [Panel, PanelHeader, ControlRow, Select, Button, Chip, DataTable,
PaginationComponent, ConfirmDialog, Icon]`). The glyph is `<sb-icon class="glyph" name="risk" title="" />`.

| File | From | To |
|---|---|---|
| `analytics/tabs/rth-cf.ts` | `[class.off]="p.decisive.verdict === 'off'">{{ verdict() }}</p>` | `[class.off]="p.decisive.verdict === 'off'">@if (p.decisive.verdict === 'off') {<sb-icon class="glyph" name="risk" title="" />}{{ verdict() }}</p>` |
| `analytics/tabs/tuning.ts` | both `<p class="alert" role="alert">{{ message }}</p>` | `<p class="alert" role="alert"><sb-icon class="glyph" name="risk" title="" />{{ message }}</p>` |
| `plans/plan-detail.ts` | `<p class="gap" [class.cut]="notes.cut">{{ notes.gapLine }}</p>` | `<p class="gap" [class.cut]="notes.cut">@if (notes.cut) {<sb-icon class="glyph" name="risk" title="" />}{{ notes.gapLine }}</p>` |

`plan-detail.spec.ts:279` keeps counting one `li.warn` (the `⚠` lines are unchanged).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/workspaces/analytics/tabs/runner-endings.spec.ts --include src/app/workspaces/analytics/tabs/rth-cf.spec.ts --include src/app/workspaces/analytics/tabs/tuning.spec.ts --include src/app/workspaces/analytics/tabs/benchmark.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/analytics/tabs/variance-band-panel.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/dashboard/panels/trading-performance.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts --include src/app/workspaces/dashboard/panels/equity-range.model.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/reports/gates-tab.spec.ts --include src/app/workspaces/reports/attribution-tab.spec.ts --include src/app/stores/reports.store.spec.ts --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/trades/why/regime-chip.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts`
Expected: all pass (drop an `--include` whose file does not exist).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/warn-readers.spec.ts frontend/src/app/stores/reports.store.ts frontend/src/app/stores/reports.store.spec.ts \
  frontend/src/app/workspaces/analytics frontend/src/app/workspaces/calendar frontend/src/app/workspaces/cancels \
  frontend/src/app/workspaces/dashboard frontend/src/app/workspaces/plans frontend/src/app/workspaces/reports \
  frontend/src/app/workspaces/research frontend/src/app/workspaces/trades/why
git commit -m "feat(ui): v277 Analytics, Calendar, Dashboard, Plans and Reports keep --warn only for an action (V277-15)"
```

### Task V277-15b: `--warn` keep or mute: Risk, System, Trades, Watchlist, global `.stale`; pending list deleted

**Model:** sonnet — ten files classified from a table, a dozen glyphs placed by quoted text, two class changes where one class carried two meanings, and the allow-list deleted.

**Files:**
- Modify (kept, glyph added): `frontend/src/app/workspaces/risk/risk.ts` + `risk.component.scss` (`.clock.stale` muted),
  `system/providers-tab.ts`, `system/scan-tab.ts`, `system/settings-tab.ts` + `settings-tab.component.scss`,
  `system/system.ts`, `trades/strategy-record-card.ts`, `watchlist/ticker-detail.ts`
- Modify (muted): `frontend/src/app/workspaces/watchlist/watchlist.component.scss`, `frontend/src/styles.scss` (`.stale`)
- Modify (comment): `frontend/src/styles/_motion.scss`
- Unchanged, exempt: `system/logs-tab.component.scss`
- Modify: `frontend/src/app/ui/warn-readers.spec.ts` (`PENDING_WARN` deleted)
- Test: `frontend/src/app/workspaces/system/settings-tab.spec.ts`, `system/scan-tab.spec.ts` (only where they pin the
  classes changed below)

**Interfaces:**
- Consumes: V277-15's `warn-readers.spec.ts` (ten names left in `PENDING_WARN`); V277-12's workspace SCSS.
- Produces: the final `warn-readers.spec.ts`: `KEEP` and `EXEMPT` only. Every later `--warn` reader (releases 2–3, v278,
  v279) must be added to one of them with its glyph or reason. The Settings tab's no-match line is `.no-match`.

**Keep or mute:**

| File | Reader | Verdict | Why |
|---|---|---|---|
| `risk` | `.warn` (heat note near the cap, "At or over the cap", external brake on) | keep; glyph | new plans are rejected or the brake blocks entries |
| `risk` | `.state.warn` ("Scanning paused", "Drawdown throttle at ×…") | keep; glyph | sizing or scanning is constrained |
| `risk` | `.fill.warn` | keep | the heat meter; the note beside it carries glyph and words |
| `risk` | `.clock.stale` | **mute** | data clocks are ages ("no daily bars: …" names the gap) |
| `logs-tab` | `.lvl-warning` | exempt | each line carries its level word; a glyph per line inside `<pre>` breaks copying the log |
| `providers-tab` | `.sources.warn .source-name`, `.warn` (slow scans) | keep; glyph | an open breaker; "setups and prices may be stale" |
| `scan-tab` | `.state.warn` ("Automatic scanning paused", bot not alive) | keep; glyph | the scanner is not running |
| `scan-tab` | `.state.warn` "Scan queued" | `warn` class removed | a queued scan only waits its turn |
| `settings-tab` | `.stale-form` (role alert), `.restart-note` | keep; glyph | edits would overwrite newer values; a restart is owed |
| `settings-tab` | `.stale-form` (role status, "No setting matches") | new class `.no-match`, muted | an empty filter result, not a warning |
| `settings-tab` | `.restart` mark, `.hot-reload` | **mute** | a property of a setting; a routine non-signal after a good save |
| `system` | `.dirty` | keep; glyph | "Unsaved settings" |
| `strategy-record-card` | `.decayed` | keep; glyph | live results decayed against the record |
| `ticker-detail` | `.table-error` | keep; glyph | the table failed to load |
| `watchlist` | `.source-badge` ("fallback") | **mute** | a price source, explained by its hint |
| `styles.scss` | `.stale` | **mute** | "a refetch failed over data still on screen" is shown by `sb-async`'s kept retry bar; the class marks the age |
| `_motion.scss` | cues, row blink | exempt (already) | release 2 |

- [ ] **Step 1: Write the failing test**

In `frontend/src/app/ui/warn-readers.spec.ts`:

- Delete the whole `const PENDING_WARN: readonly string[] = [ … ];` block, the `PENDING_WARN` bullet of the doc comment
  (the comment's list keeps `KEEP` and `EXEMPT`, and ends: "A new reader joins one of them in the commit that adds it."),
  and `...PENDING_WARN` from `listed`: `const listed = [...Object.keys(KEEP), ...Object.keys(EXEMPT)];`
- Add to `KEEP`, in name order:

```ts
  'app/workspaces/risk/risk.component.scss': ['app/workspaces/risk/risk.ts', WARNING_ICON],
  'app/workspaces/system/providers-tab.component.scss': ['app/workspaces/system/providers-tab.ts', WARNING_ICON],
  'app/workspaces/system/scan-tab.component.scss': ['app/workspaces/system/scan-tab.ts', WARNING_ICON],
  'app/workspaces/system/settings-tab.component.scss': ['app/workspaces/system/settings-tab.ts', WARNING_ICON],
  'app/workspaces/system/system.component.scss': ['app/workspaces/system/system.ts', WARNING_ICON],
  'app/workspaces/trades/strategy-record-card.component.scss': ['app/workspaces/trades/strategy-record-card.ts', WARNING_ICON],
  'app/workspaces/watchlist/ticker-detail.component.scss': ['app/workspaces/watchlist/ticker-detail.ts', WARNING_ICON],
```

- Add to `EXEMPT`:
  `'app/workspaces/system/logs-tab.component.scss': 'a log line carries its own level word; a glyph per line inside <pre> would break copying the log',`
- Add a case at the end of the describe:

```ts
  it('mutes the global .stale: an age, with the retry bar carrying any failure', () => {
    const styles = readFileSync(join(SRC, 'styles.scss'), 'utf8');
    expect(styles).toMatch(/\.stale \{ color: var\(--text-muted\); font-size: var\(--text-table\); \}/);
  });
```

If `settings-tab.spec.ts` finds the "No setting matches" line by `.stale-form`, change that selector to `.no-match`.
If `scan-tab.spec.ts` expects `warn` on "Scan queued", change it to `expect(…classList).not.toContain('warn')`.

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts`
Expected: FAIL — `watchlist.component.scss` and `styles.scss` read `--warn` unlisted; the seven kept templates draw no
glyph; the global `.stale` is orange.

- [ ] **Step 3: Implement the glyphs**

Each kept `.ts` imports `Icon` from `'../../ui/icon'` and adds it to its component's `imports:` (`strategy-record-card.ts`:
`imports: [Panel, Icon]`; `system.ts` and `ticker-detail.ts`: append `Icon`; `risk.ts`: add `Icon` to the list at its
`imports: [`; `providers-tab.ts`: `[Panel, Sparkline, ProviderHealthPanel, SwallowedErrorsPanel, NotificationHealthPanel, Icon]`;
`scan-tab.ts`: `[Panel, Button, Toolbar, Freshness, Icon]`; `settings-tab.ts`: append `Icon`). `G` below is
`<sb-icon class="glyph" name="risk" title="" />`.

| File | From | To |
|---|---|---|
| `risk/risk.ts` | `<p class="heat-note" [class.warn]="store.heatNearCap()">\n        {{ heatNote() }}` | `<p class="heat-note" [class.warn]="store.heatNearCap()">\n        @if (store.heatNearCap()) {G}{{ heatNote() }}` |
| `risk/risk.ts` | `<p class="heat-note warn issue-over">At or over the cap:` | `<p class="heat-note warn issue-over">GAt or over the cap:` |
| `risk/risk.ts` | `[class.warn]="store.extBrake()?.on === true">\n            {{ brakeState() }}` | `[class.warn]="store.extBrake()?.on === true">\n            @if (store.extBrake()?.on === true) {G}{{ brakeState() }}` |
| `risk/risk.ts` | `<span class="state warn">Scanning paused</span>` | `<span class="state warn">GScanning paused</span>` (G, then the words) |
| `risk/risk.ts` | `<span class="state warn">\n            Drawdown throttle at` | `<span class="state warn">\n            GDrawdown throttle at` |
| `system/providers-tab.ts` | `<span class="source-name">{{ sourceName(ds) }}</span>` | `<span class="source-name">@if (ds.breaker_open) {G}{{ sourceName(ds) }}</span>` |
| `system/providers-tab.ts` | `<p class="note warn">\n          Scans are running slower than usual` | `<p class="note warn">\n          GScans are running slower than usual` |
| `system/scan-tab.ts` | `<span class="state warn">Automatic scanning paused</span>` | `<span class="state warn">GAutomatic scanning paused</span>` |
| `system/scan-tab.ts` | `<span class="state warn">Scan queued</span>` | `<span class="state">Scan queued</span>` |
| `system/scan-tab.ts` | the content of `<span class="state" [class.warn]="!store.botAlive()">` | `@if (!store.botAlive()) {G}` inserted as its first child, before the words |
| `system/settings-tab.ts` | `<p class="stale-form" role="alert">\n        Settings changed elsewhere` | `<p class="stale-form" role="alert">\n        GSettings changed elsewhere` |
| `system/settings-tab.ts` | `<p class="stale-form" role="status">\n        No setting matches.` | `<p class="no-match" role="status">\n        No setting matches.` |
| `system/settings-tab.ts` | `<p class="restart-note">\n            Needs a bot restart to take effect:` | `<p class="restart-note">\n            GNeeds a bot restart to take effect:` |
| `system/system.ts` | `<span class="dirty" role="status">Unsaved settings</span>` | `<span class="dirty" role="status">GUnsaved settings</span>` |
| `trades/strategy-record-card.ts` | `<p class="decayed">Live results have decayed` | `<p class="decayed">GLive results have decayed` |
| `watchlist/ticker-detail.ts` | `<p class="table-error" role="status">{{ message }}</p>` | `<p class="table-error" role="status">G{{ message }}</p>` |

(`GScanning paused` means the glyph element immediately followed by the words: `<sb-icon class="glyph" name="risk" title="" />Scanning paused`.)

- [ ] **Step 4: Implement the mutes**

| File | From | To |
|---|---|---|
| `risk/risk.component.scss` | `.clock.stale {\n  color: var(--warn);\n}` | `.clock.stale {\n  color: var(--text-muted);\n}` |
| `system/settings-tab.component.scss` | in `.restart`: `background: color-mix(in srgb, var(--warn) 14%, transparent);` and `color: var(--warn);` | `background: var(--surface-raised);` and `color: var(--text-muted);` |
| `system/settings-tab.component.scss` | `.hot-reload {\n  color: var(--warn);\n}` | `.hot-reload {\n  color: var(--text-muted);\n}` |
| `system/settings-tab.component.scss` | after the `.stale-form { … }` rule | `.no-match {\n  padding: var(--space-8) var(--space-14);\n  color: var(--text-muted);\n  font-size: var(--text-table);\n}` |
| `watchlist/watchlist.component.scss` | in `.source-badge`: `border: 1px solid var(--warn);` and `color: var(--warn);` | `border: 1px solid var(--border-strong);` and `color: var(--text-muted);` |
| `styles.scss` | `.stale { color: var(--warn); font-size: var(--text-table); }` | `.stale { color: var(--text-muted); font-size: var(--text-table); }` |
| `styles/_motion.scss` | above `.att-expired, .att-stale { --att-color: var(--warn); }` | add `/* v277 §1.2: release 2 re-classifies these cues (spec §2.6); warn-readers.spec.ts exempts this file until then. */` |

In `styles.scss`, append one sentence to the comment block above `.stale`: "v277 §1.2: `.stale` is an age, so it is muted;
a failed refetch is announced by `sb-async`'s retry bar, which keeps the warning colour and glyph."

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/warn-readers.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/system/providers-tab.spec.ts --include src/app/workspaces/system/scan-tab.spec.ts --include src/app/workspaces/system/settings-tab.spec.ts --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/system/logs-tab.spec.ts --include src/app/workspaces/trades/strategy-record-card.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/primitives.spec.ts`
Expected: all pass (drop an `--include` whose file does not exist). `risk.spec.ts:1019-1024` still find the over-cap
note; `providers-tab.spec.ts:137,162` still find the `warn` classes; `motion-css.spec.ts:357,550` still pin `--warn`
in `_motion.scss` (release 2's).

Then confirm no reader is left unclassified and the pending name is gone:

```bash
git grep -n "PENDING_WARN" -- frontend/src
```

Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/warn-readers.spec.ts frontend/src/app/workspaces/risk frontend/src/app/workspaces/system \
  frontend/src/app/workspaces/trades/strategy-record-card.ts frontend/src/app/workspaces/watchlist \
  frontend/src/styles.scss frontend/src/styles/_motion.scss
git commit -m "feat(ui): v277 every --warn reader is kept with a glyph or exempt; the pending list is gone (V277-15b)"
```

# Phase 10 — Docs, mirrors and the release check

### Task V277-16: Docs and mirrors: ui-design rules, AGENTS.md, skills

**Model:** haiku — four quoted passages replaced in one doc, one line in its Codex mirror, and a search that finds no skill to change; every edit is given.

**Files:**
- Modify: `docs/claude/ui-design.md` (text floor, faces, case and weights, colour rule, audit themes, "graphite only")
- Modify: `AGENTS.md` (the `ui-design.md` row)
- Modify, only if Step 1's search finds one: a `.claude/skills/**` or `.claude/agents/**` file naming Jost, `graphite`, the
  11px floor or uppercase labels (then `python scripts/dev/sync_codex.py`)
- Test: `tests/hooks/test_codex_mirror.py` (run, unchanged)

**Interfaces:**
- Consumes: the shipped rules of V277-2..V277-15b: the 12.5px token floor (`type-gates.spec.ts`), Plex faces, normal
  case and weights 400/500/600, `warn-readers.spec.ts`, theme names `desk`/`navy`, the audit's `--theme desk` default.
- Produces: the written rules later work is reviewed against. The layout audit's `MIN_TEXT_PX` stays 11 (index
  decision 4); the doc says so, so nobody "fixes" the mismatch.

- [ ] **Step 1: Find every passage that states an old rule**

```bash
git grep -n -i -e "11px" -e "jost" -e "graphite" -e "uppercase" -e "sub-11" -- docs/claude AGENTS.md .claude/skills .claude/agents
```

Expected on `45d80b534`: `docs/claude/ui-design.md` lines 27, 28, 59, 96 and `AGENTS.md:219` only. A skill or agent hit
is edited in Step 4. `ui-design.md:59` ("sub-11px text") names the audit's check, which stays: it is not changed.

- [ ] **Step 2: Rewrite the type and colour rules in `docs/claude/ui-design.md`**

Replace the bullet

```markdown
- Text is never below 11px: size it with the text tokens (they carry the floor
  at every zoom step), never a literal `font-size` under 11px.
```

with

```markdown
- Text is never below 12.5px: size it with the text tokens. `--text-micro`,
  `--text-chip` and `--text-table` carry `max(12.5px, …)`, so no zoom step
  (90–125%) goes under it; `type-gates.spec.ts` fails a token that would. Never a
  literal `font-size`. The layout audit's "sub-11px text" check stays at 11px
  until releases 2–3 of v277 own the chart and SVG text (v277 decision 4).
- Words are IBM Plex Sans, figures IBM Plex Mono (`--font-sans`, `--font-num`),
  both self-hosted under `swingbot/admin/static/vendor/`; no font loads from a
  third party. Normal case everywhere: no `text-transform: uppercase`, no
  positive `letter-spacing`; an acronym is typed in capitals. Weights are 400,
  500 and 600 only. `type-gates.spec.ts` holds all three rules.
- Colour has one meaning each: `--pos` good, `--neg` bad, `--accent`
  interactive (and brand), `--info` neutral, and `--warn` only for a state that
  changes what the reader should do, always with the warning glyph
  (`<sb-icon class="glyph" name="risk" title="" />`) and words. An age,
  "all-time", a thin sample, a caveat or an estimate is `--text-muted`.
  `warn-readers.spec.ts` lists every `--warn` reader: a new one joins `KEEP`
  (with its glyph) or `EXEMPT` (with a reason) in the commit that adds it.
```

Then, in the next bullet, replace `Numbers use the numeric face (`.num`,
  `var(--font-num)`); labels stay in the UI font.` with `Numbers use the numeric face (`.num`,
  `var(--font-num)`, Plex Mono) with `tabular-nums`; labels stay in Plex Sans.`

- [ ] **Step 3: Rewrite the audit's theme rules in `docs/claude/ui-design.md`**

After the sentence ending `must exit 0 at 390, 768 and 1440.` insert:

```markdown
  It audits one theme per run: `--theme desk` (Trading desk, the default) and,
  for a change to colours, tokens or theme code, `--theme navy` (Dark blue) too.
```

In the motion bullet, `It runs
  in graphite only and never with `--prune`.` becomes `It runs
  in desk only and never with `--prune`.`

- [ ] **Step 4: Mirror it in `AGENTS.md` and any skill**

In `AGENTS.md`'s `ui-design.md` row, `text >= 11px, mixed sizes` becomes
`text >= 12.5px via tokens (the audit's check stays 11px), Plex Sans/Mono, normal case, weights 400/500/600, --warn only with the glyph and words (warn-readers.spec.ts), mixed sizes`,
and `` `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` must
  exit 0`` gains `` (`--theme desk`; `--theme navy` too for a colour change) `` after `must`.

If Step 1 found a skill or agent naming an old rule, change it to the rule above in the same words, then run
`python scripts/dev/sync_codex.py` so `.agents/` and `.codex/` follow.

- [ ] **Step 5: Verify**

```bash
git grep -n -i -e "never below 11px" -e "graphite only" -e "in graphite" -- docs/claude AGENTS.md .claude
python scripts/dev/doc_section.py docs/claude/ui-design.md "Checklist for every screen or control" > /dev/null && echo SECTION_OK
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
```

Expected: no output from the `git grep`; `SECTION_OK`; the mirror test passes (it fails if a skill changed and
`sync_codex.py` was not run).

- [ ] **Step 6: Commit**

```bash
git add docs/claude/ui-design.md AGENTS.md
git commit -m "docs(ui-design): v277 text floor 12.5px, Plex faces, normal case, the --warn rule, desk/navy audits (V277-16)"
```

(add `.claude/` and `.agents/` paths to `git add` only if Step 4 changed a skill.)

### Task V277-17: Release check: audits, Plex Mono clipping measurement, after screenshots, partner review

**Model:** sonnet — runs the documented tools in a fixed matrix, one short measurement script, and judges findings against stated limits; any finding goes back as a fix task.

**Files:**
- Create (git-ignored, not committed): `logs/v277-release/clip_measure.py`, `logs/v277-release/map_before.py`, and their
  outputs under `logs/v277-release/` and `logs/v252-shots/`
- No tracked file changes. A finding is fixed by a new task (one page per task, `docs/claude/ui-design.md` § UI tasks)
  that the controller adds, never inside this one.

**Interfaces:**
- Consumes: every earlier task merged on the worktree branch; V277-1's label `v277-before` (themes `graphite`, `navy`)
  and its HARs in `logs/v252-shots/har/`; V277-7's `--theme desk|navy` and `SSD.THEMES = ("desk", "navy")`;
  `ui_screenshot_diff._sign_in(ctx, base)` and `ui_screenshot_diff._guard(route)`.
- Produces: the release-1 evidence for the close-out: twelve audit exit codes, the clipping table, the compare report
  and the review page, and the partner's verdict on Dashboard, Trades and trade detail (the `row-actions` drawer).

- [ ] **Step 1: Serve the branch's build on the local replica**

Run `/replicate-prod-db` (the shared `swing-db` container; never a new one). In the worktree's git-ignored `.env`,
`DATABASE_URL` must point at that replica (`.env` wins over the process environment; read it, never print it). Then:

```bash
npm --prefix frontend run build
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Start `python admin_ui.py` in the background (`run_in_background`), then `node frontend/scripts/browse.mjs login --base http://localhost:1234`.
Confirm the served bundle is the new one: the `main-*.js` named in `swingbot/admin/static/app/index.html` must exist in
`frontend/dist/frontend/browser/`. A stale bundle makes every later step measure the old look.

- [ ] **Step 2: Layout audit, both themes, three sessions**

```bash
for theme in desk navy; do for session in admin viewer anonymous; do
  node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,768,1023,1024,1440 \
    --theme "$theme" --session "$session" > "logs/v277-release/audit-$theme-$session.txt" 2>&1
  echo "$theme $session exit=$?"
done; done
```

Expected: six lines, each `exit=0`. The viewer run needs `AUDIT_VIEWER_USERNAME`/`AUDIT_VIEWER_PASSWORD` in `.env`; if they
are absent it exits 2: report that as "viewer audit not run", never as a pass. For any `exit=1`, read only the findings
(`grep -n "FAIL\|^  " logs/v277-release/audit-<theme>-<session>.txt | head -40`) and list them by route and check. Pay
attention to two that release 1 can cause:

- `tap` or `clipped` on the profile menu's theme segment at 390: "Trading desk" is longer than "Black" (part 2 OPEN).
- `vcenter` on a row or chip that now leads with the 16px warning glyph (V277-14..V277-15b).

Releases 2 and 3 add `--open detail,dialog,fullscreen` and `--mid-transition`; release 1 does not run them.

- [ ] **Step 3: Measure Plex Mono clipping in tables**

Create `logs/v277-release/clip_measure.py` with the Write tool (a worktree session refuses a Bash command that
contains Playwright's page method name used below, so no heredoc):

```python
"""v277 V277-17: count table cells whose text no longer fits, per route and width (spec Risks: Plex Mono is wide)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "scripts" / "dev"))
import ui_screenshot_diff as usd  # noqa: E402  (also puts scripts/ops on the path for _sign_in)
from playwright.sync_api import sync_playwright  # noqa: E402

ROUTES = ("dashboard", "trades", "watchlist", "risk", "calendar", "insights/analytics", "insights/reports", "system")
WIDTHS = (390, 768, 1440)
MEASURE = """() => {
  const cells = [...document.querySelectorAll('td, th')].filter((c) => c.offsetParent !== null);
  const cut = cells.filter((c) => c.scrollWidth > c.clientWidth + 1);
  const isFigure = (c) => c.querySelector('.num') !== null || /^[\\s\\d$€£%R×:().,+\\-−]+$/.test(c.textContent ?? '');
  return { cells: cells.length, cut: cut.length,
           cutFigures: cut.filter(isFigure).map((c) => (c.textContent ?? '').trim().slice(0, 40)) };
}"""


def measure(base: str, theme: str) -> dict:
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width in WIDTHS:
            ctx = browser.new_context(viewport={"width": width, "height": 900}, service_workers="block")
            usd._sign_in(ctx, base)
            ctx.route("**/api/**", usd._guard)
            ctx.add_init_script(script=f"localStorage.setItem('ui.theme','{theme}');")
            page = ctx.new_page()
            for route in ROUTES:
                page.goto(f"{base}/{route}", wait_until="networkidle", timeout=60_000)
                page.locator("main").first.wait_for()
                page.wait_for_timeout(1500)
                result[f"{route}@{width}"] = page.evaluate(MEASURE)
            ctx.close()
        browser.close()
    return result


if __name__ == "__main__":
    base, theme, dest = sys.argv[1].rstrip("/"), sys.argv[2], Path(sys.argv[3])
    dest.write_text(json.dumps(measure(base, theme), indent=1), encoding="utf-8")
    worst = {k: v for k, v in json.loads(dest.read_text(encoding="utf-8")).items() if v["cutFigures"]}
    print(f"routes x widths: {len(ROUTES) * len(WIDTHS)}, with a clipped figure: {len(worst)}")
```

Run it (it signs in with `.env`'s credentials inside the process and blocks every non-GET API call after sign-in):

```bash
python logs/v277-release/clip_measure.py http://localhost:1234 desk logs/v277-release/clip-desk.json
```

Expected: `with a clipped figure: 0`. A clipped figure (a price, R or percentage cut off) is a release-1 finding: name
its route, width and text from the JSON. Clipped words in a cell that ellipsises by design (`text-overflow: ellipsis`
with a `title` or hint) are listed with their counts for the partner, not failed. Stop every Chromium this script
started before the next step (orphaned probes once overloaded production, and they hold the dev server too).

- [ ] **Step 4: Capture the after set**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v277-after --replay-har --base http://localhost:1234
```

Expected: exit 0. Exit 2 names what could not run (a HAR from V277-1 missing for a route): report it; do not record a
new HAR against the replica for this label (the before set used V277-1's HARs).

- [ ] **Step 5: Pair the before set with the new theme names**

V277-1 shot `graphite` and `navy`; the after set is `desk` and `navy`. Create `logs/v277-release/map_before.py`:

```python
"""Copy the v277-before shots to v277-before-desk, renaming each -graphite- folder to -desk- (index decision 5)."""
import shutil
from pathlib import Path

SHOTS = Path("logs/v252-shots")
src, dest = SHOTS / "v277-before", SHOTS / "v277-before-desk"
if dest.exists():
    raise SystemExit(f"{dest} exists: delete it by hand first, this script never removes shots")
for path in sorted(src.rglob("*")):
    if path.is_file():
        target = dest / Path(*(part.replace("-graphite-", "-desk-") for part in path.relative_to(src).parts))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
print(f"copied {sum(1 for p in dest.rglob('*.png'))} shots")
```

```bash
python logs/v277-release/map_before.py
python scripts/dev/ui_screenshot_diff.py compare --before v277-before-desk --after v277-after
python scripts/dev/ui_screenshot_diff.py review --before v277-before-desk --after v277-after
```

Expected: `map_before.py` copies as many shots as V277-1 took; `compare` exits 1 (every page changed, by design) and
writes its report under `logs/v252-shots/`; `review` writes `logs/v252-shots/review/index.html`. A shot present on one
side only is listed by `compare`: a route added since V277-1 is expected, a route missing from the after set is not.

- [ ] **Step 6: Hand the partner review to the controller**

From the review page, name the before/after pairs for `dashboard`, `trades` and the `row-actions` state (the trade
drawer), at 390 and 1440, in both themes, by their folder names. The controller shows them to the partner with
`AskUserQuestion` before any deploy; this task does not deploy and does not ask.

- [ ] **Step 7: Report**

The task report carries, for the close-out's Results: the six audit exit codes (and any findings by route and check);
the clipping line from Step 3 with any clipped figure; the `compare` summary (shots compared, one-sided shots); the
review page path and the six pairs from Step 6; and whether "Trading desk" fits its phone segment (Step 2's `tap` and
`clipped` on the profile menu). Then stop the `admin_ui.py` started in Step 1.

- [ ] **Step 8: Commit**

Nothing to commit: this task changes no tracked file. `git status --short` must print nothing (the build copy under
`swingbot/admin/static/app/` and everything under `logs/` are git-ignored). A finding becomes a fix task the
controller adds after this one, one page per task.
