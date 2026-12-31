# v277 — Trading desk, release 2, part 10: static dots, final timings and keyframe gate, audit, docs, release check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.6 Motion; Brief-time corrections, release 2, items 6, 7 and 11; Testing and acceptance; Risks)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md) — Global Constraints, Parallelisation, task ledger and Handoff bind every task here.

Tasks V277-49, V277-50, V277-50b, V277-51, V277-51b, V277-52, V277-53. Line numbers are of `main` at `c12e6f1c5`. Parts 6–9
edit the same files first (`_motion.scss`, `motion-css.spec.ts`, `tokens.spec.ts`, `_tokens.scss`, the audit scripts),
so **re-find every line by its quoted text**, never by number alone. Where an earlier task may have reworded a line, the
step replaces a whole named block or test with the text given here.

What this part settles that the index did not spell out:

- **The keyframe count reaches 17 in V277-49.** After V277-48d the declared keyframes are the 17 of §2.6 plus
  `sb-pulse-dim`, `sb-halo-blink`, `sb-ping` and `sb-row-blink`; V277-49 deletes those four with their readers.
  V277-50b then pins the list as a gate in two places: `motion-css.spec.ts` (`KEYFRAMES`, exactly the 17) and
  `motion-home.spec.ts` ("no keyframe outside the §2.6 list", declared or named by any `animation:`).
- **Live dots hold still; their colour and words carry the state.** The open-trade dot stays `--text` with the word
  "Open"; the bot halo stays green or red with its title ("Bot is live", "Bot is live (market closed)", "Bot is
  offline"); the voice chip's waves take `--accent` while speaking (its button already reads "Voice on").
  `.halo.resting` loses its rule: a static disc has nothing to stop, and the title says the market is closed.
- **The earnings-week label lives in the Next earnings cell**: "<date> · Earnings this week" (`EARNINGS_THIS_WEEK`),
  so it reaches the drawer and the phone card wherever that column shows. The `.blink` row class goes.
- **Split for the 20 KB cap:** V277-50 → V277-50b (the final keyframe gate and the popover's opening motion);
  V277-51 → V277-51b (the browser driver, the gallery toast hook). V277-50b owns `KEYFRAMES` = the 17 and the gate test
  the ledger gave V277-50.
- **The popover opens like the dialog.** V277-22's `[sbPopoverPanel]` has no opening motion, so nothing is there for
  the audit to hold. §2.6 keeps "something the user opened: drawer, sheet, popover, dialog, toast, 120 to 200ms", and
  correction 6 audits the popover: V277-50b gives the panel host the `sb-pop-in` class (200ms fade and 0.96 scale,
  a plain fade under reduced motion). Outside the ledger rows; reported.
- **`--mid-transition` keeps its route visits, without a cross-fade.** Each route is still entered in-app from another
  path and measured at once (sideways checks only); `midTransitionFindings(raw, paused)` no longer turns "nothing
  paused" into a finding. The five in-page cases hold the overlays' opening keyframes, each only at the widths where
  its overlay exists (`minWidth`/`maxWidth`), so a phone-only sheet is not a `transition` finding at 1440.
- **Phases continue from part 9:** Phase 23 (motion end state), Phase 24 (audit), Phase 25 (docs and release).

# Phase 23 — The motion end state

### Task V277-49: Live dots and labels static; press scale and earnings blink gone

**Model:** sonnet — deletions across eight stylesheets and their pins, plus one new cell label with its test; every rule named below.

**Files:**
- Modify: `frontend/src/app/ui/status-indicator.component.scss`, `frontend/src/app/ui/display.spec.ts` (the only spec that mounts `StatusIndicator`; there is no `status-indicator.spec.ts`)
- Modify: `frontend/src/app/shell/voice-chip.component.scss`, `frontend/src/app/shell/voice-chip.ts` (`pulsing` renamed `speaking`), `frontend/src/app/shell/voice-chip.spec.ts`
- Modify: `frontend/src/app/shell/profile-menu.component.scss`, `frontend/src/app/shell/profile-menu.ts` (one doc comment), `frontend/src/app/shell/profile-menu.spec.ts`
- Modify (outside the ledger row, reported: it pins the halo blink): `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/ui/data-table/data-table.component.scss` (`.blink`), `frontend/src/app/ui/data-table/data-table.spec.ts` (its sample row class `blink` becomes `lagging`)
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.ts`, `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`
- Modify: `frontend/src/app/ui/button.component.scss`, `frontend/src/app/ui/button.spec.ts`
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`
- Modify (outside the ledger row, reported): `tests/.audit-keep.toml` (three `[keep]` keys name tests this task replaces)

**Interfaces:**
- Consumes (V277-48d): `_motion.scss` without the halo; `KEYFRAMES` in `motion-css.spec.ts` holds the 17 §2.6 names plus
  `sb-pulse-dim`, `sb-halo-blink`, `sb-ping`, `sb-row-blink`. (V277-46b) no `.row-enter.blink` rule is left.
  (V277-35c) `sb-pulse-blink` is gone. (V277-20) `button.component.scss` without `chip`/`segment` variants.
- Produces: `export const EARNINGS_THIS_WEEK = 'Earnings this week';` and
  `export function earningsCell(isoDate: string | null): string | null` in `watchlist.ts`; no `@keyframes` for
  `sb-pulse-dim`, `sb-halo-blink`, `sb-ping`, `sb-row-blink`; no press `transform` on `sb-button`; `KEYFRAMES` = the 17.

Correction 7: live dots become static, colour and label carrying the state; the earnings-week `.blink` becomes a
static "Earnings this week" label; `sb-ping` (no reader) goes; the button press scale goes (colour only).

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/motion-css.spec.ts`:

- In `KEYFRAMES` delete `'sb-pulse-dim'`, `'sb-row-blink'`, `'sb-ping'` and `'sb-halo-blink'` from whichever lines hold
  them (leave every other name).
- Replace the whole test `it('merges the pulse copies by shape, …', …)` with:

```ts
  it('keeps no pulse or blink; the spinner keeps its shape (v277 §2.6, correction 7)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    for (const name of ['sb-pulse-soft', 'sb-pulse-dim', 'sb-pulse-blink', 'sb-halo-blink', 'sb-row-blink', 'sb-ping']) {
      expect(body[name], name).toBeUndefined();
    }
    expect(body['sb-spin']).toBe('to { transform: rotate(360deg); }');
  });
```

- In `describe('the one reduced-motion block (v253 §1)')`, the test `'stops the movement: press scale, tape, scan sweep,
  sidebar and bar widths'` is renamed `'stops the movement: tape, scan sweep, sidebar and bar widths'`, its line
  `expect(inBlock(':root button[sb-button]:not([disabled]):active')).toEqual(['transform: none;']);` becomes
  `expect(BLOCK).not.toContain('button[sb-button]');` and every other line stays.
- In `it('keeps fades and colour: …', …)` delete `'sb-profile-menu .halo'`, `'sb-data-table .blink'` and
  `'sb-status-indicator .open'` from `KEPT`, and rename the test
  `'keeps fades and colour: flash, backdrop, strip fade-in'`.
- At the end of the file add:

```ts
/* v277 §2.6, correction 7: live dots and labels hold still; colour and words carry the state. */
describe('static dots and labels (v277 §2.6)', () => {
  it.each([
    'src/app/ui/status-indicator.component.scss',
    'src/app/shell/voice-chip.component.scss',
    'src/app/shell/profile-menu.component.scss',
    'src/app/ui/button.component.scss',
  ])('%s animates nothing and scales nothing', (path) => {
    const css = uncomment(read(path));
    expect(css).not.toMatch(/animation(?:-name)?\s*:/);
    expect(css).not.toContain('scale(');
  });

  it('drops the earnings-week row blink from the table', () => {
    const css = uncomment(read('src/app/ui/data-table/data-table.component.scss'));
    expect(css).not.toMatch(/\.blink[\s{:]/);
    expect(css).not.toContain('sb-row-blink');
  });

  it('leaves no source naming a deleted pulse, blink or ping', () => {
    const GONE = /sb-(?:pulse-dim|halo-blink|ping|row-blink)(?![\w-])/;
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => GONE.test(stripComments(source)))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });
});
```

`frontend/src/app/ui/button.spec.ts`, in `describe('v168 #5: hover and press', …)`: the describe comment becomes
`/* Spec v168 §3 #5, v277 §2.6: hover brightens the primary fill with a filter; the press is colour only (no scale); on touch it tints. */`;
replace `it('presses every enabled button to .97', …)`, `it('transitions the press and the brightness, not the gradient', …)`
and `it('does not scale the press under OS reduced motion (v253 §1)', …)` with:

```ts
  it('presses by colour only: no scale, no transform transition (v277 §2.6, correction 7)', () => {
    expect(SOURCE_CSS).not.toMatch(/(?:^|[\s;{])transform\s*:/m); // text-transform is another property
    expect(SOURCE_CSS).not.toContain('scale(');
    expect(rule(':host')).not.toContain('transform var(');
    expect(rule(':host')).toContain('filter var(--dur-base) var(--ease-out)');
    expect(MOTION).not.toContain('button[sb-button]');
    expect(MOTION).not.toContain('data-motion');
  });
```

`frontend/src/app/ui/display.spec.ts`, in `describe('display components', …)` after the first test, add:

```ts
  it('names an open trade in words beside a still dot (v277 §2.6)', () => {
    expect(dot().className).toContain('open');
    expect(el().querySelector('sb-status-indicator .label')!.textContent!.trim()).toBe('open');
  });
```

`frontend/src/app/shell/voice-chip.spec.ts`: add `import { componentCss } from '../ui/testing/component-css';` and
replace `it('pulses only while live and speaking', …)` with:

```ts
  it('marks speaking by colour only, while live (v277 §2.6)', () => {
    const { fixture, el } = render('live');
    expect(button(el)!.classList).not.toContain('busy');
    speaker.busy.set(true);
    fixture.detectChanges();
    expect(button(el)!.classList).toContain('busy');
    const css = componentCss('app/shell/voice-chip.ts');
    expect(css).toMatch(/\.busy \.waves\s*\{\s*stroke: var\(--accent\);\s*\}/);
    expect(css).not.toMatch(/animation/);
  });
```

`frontend/src/app/shell/profile-menu.spec.ts`: rename `describe('ProfileMenu bot-status halo', …)` to
`describe('ProfileMenu bot-status halo, still (v277 §2.6)', …)` and replace
`it('stops blinking while the market is closed', …)` with:

```ts
  it('tells a closed market by its title; the disc stays green', () => {
    const disc = halo('live', true, false);
    expect(disc.classList.contains('up')).toBe(true);
    expect(disc.closest('.avatar')!.getAttribute('title')).toBe('Bot is live (market closed)');
  });
```

`frontend/src/app/shell/shell.spec.ts`: replace
`it('blinks a halo behind the avatar, green when the bot is live and red when offline', …)` with:

```ts
  it('draws a still halo behind the avatar, green when the bot is live and red when offline (v277 §2.6)', () => {
    const profileCss = componentCss('app/shell/profile-menu.ts');
    expect(profileCss).toMatch(/\.halo\.up\s*\{[^}]*var\(--pos\)/s);
    expect(profileCss).toMatch(/\.halo\.down\s*\{[^}]*var\(--neg\)/s);
    expect(profileCss).not.toMatch(/animation|\.resting/);
  });
```

`frontend/src/app/ui/data-table/data-table.spec.ts`, in the row-class tests: both
`host.rowClass.set((row) => (row.ticker === 'MSFT' ? 'blink' : null));` become `… ? 'lagging' : null` and both
expected `['row', 'row blink', 'row']` become `['row', 'row lagging', 'row']`.

`frontend/src/app/workspaces/watchlist/watchlist.spec.ts`: add `EARNINGS_THIS_WEEK, earningsCell` to the
`./watchlist` import; after `describe('isWithinCurrentWeek', …)` add:

```ts
/** A local YYYY-MM-DD, the shape `next_earnings_date` carries. */
const isoDay = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

describe('earningsCell (v277 §2.6, correction 7)', () => {
  it('labels a date in the current week in words, and leaves other dates and none alone', () => {
    const today = isoDay(new Date());
    const far = isoDay(new Date(new Date().getFullYear() + 1, 0, 15));
    expect(EARNINGS_THIS_WEEK).toBe('Earnings this week');
    expect(earningsCell(today)).toBe(`${date(today)} · Earnings this week`);
    expect(earningsCell(far)).toBe(date(far));
    expect(earningsCell(null)).toBeNull();
  });
});
```

and in the describe holding `it('highlights a row with an open position', …)` add:

```ts
  it('never blinks an earnings-week row: the label is in its Next earnings cell', () => {
    const row = firstRow({ next_earnings_date: isoDay(new Date()) });
    expect(row.classList).not.toContain('blink');
    expect(row.textContent).toContain('Earnings this week');
  });
```

In `it('makes the watchlist table the primary panel', …)` the expected note becomes
`'A ticker that reports earnings this week says so in its Next earnings column.'`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/display.spec.ts --include src/app/shell/voice-chip.spec.ts --include src/app/shell/profile-menu.spec.ts --include src/app/shell/shell.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: FAIL — the four keyframes are declared and read, the button scales, the halo blinks, the voice waves pulse,
`earningsCell` is not exported. (`data-table.spec.ts` passes before and after: only its sample class changes.)

- [ ] **Step 3: Make the dots, the voice chip and the halo still**

`frontend/src/app/ui/status-indicator.component.scss`: the comment and rule
`/* The blink survives from the old UI (spec 3 keeps it); … */` / `.open { background: var(--text); animation: sb-pulse-dim 2.2s ease-in-out infinite; }` become

```scss
/* v277 §2.6: an open trade's dot is the body-text colour beside the word
   "open"; it holds still, the colour and the word carry the state. */
.open {
  background: var(--text);
}
```

`frontend/src/app/shell/voice-chip.component.scss`: `.busy .waves { animation: sb-pulse-dim 1.2s ease-in-out infinite; }` becomes

```scss
/* v277 §2.6: speaking is shown by colour, not a pulse; the label already reads "Voice on". */
.busy .waves {
  stroke: var(--accent);
}
```

`frontend/src/app/shell/voice-chip.ts`: `[class.busy]="pulsing()"` becomes `[class.busy]="speaking()"` and
`protected readonly pulsing = computed(…)` becomes `protected readonly speaking = computed(…)` (same body).

`frontend/src/app/shell/profile-menu.component.scss`: the comment above `.halo` and the rules `.halo.up`, `.halo.down`,
`.halo.resting` become

```scss
/* The bot's live status: a still disc behind the photo, green while the
   stream is live and the bot confirmed alive, red when it reported itself
   offline. The avatar's title says which, and whether the market is closed
   (v277 §2.6: colour and words carry the state). Idle draws nothing. */
.halo {
  position: absolute;
  inset: -2px;
  border-radius: 50%;
  pointer-events: none;
  opacity: 0;
}
.halo.up {
  background: var(--pos);
  opacity: 0.55;
}
.halo.down {
  background: var(--neg);
  opacity: 0.6;
}
```

`frontend/src/app/shell/profile-menu.ts`: the doc comment `/** \`false\` = market closed: the halo stays lit but stops blinking. */`
becomes `/** \`false\` = market closed: the halo stays green and its title says so. */` (the `'up resting'` key stays: it
selects that title).

- [ ] **Step 4: The earnings-week label replaces the row blink**

`frontend/src/app/ui/data-table/data-table.component.scss`: delete the comment
`/* A pulse, not a hard on/off flash: … so OS reduced motion keeps it. */` and the rules `.blink { … }` and
`.blink:hover { … }`.

`frontend/src/app/workspaces/watchlist/watchlist.ts`, right after `isWithinCurrentWeek`:

```ts
/** v277 §2.6 (correction 7): an earnings-week row no longer blinks; its Next earnings cell says so in words. */
export const EARNINGS_THIS_WEEK = 'Earnings this week';

/** The Next earnings cell: the date, plus the static label when it falls in the current week. */
export function earningsCell(isoDate: string | null): string | null {
  if (!isoDate) return null;
  return isWithinCurrentWeek(isoDate) ? `${date(isoDate)} · ${EARNINGS_THIS_WEEK}` : date(isoDate);
}
```

In `WATCHLIST_COLUMNS` the `next_earnings_date` column's `value` becomes `(row) => earningsCell(row.next_earnings_date)`
(sorting still reads the raw date through the sort-value switch). In `rowClassFn` delete
`if (isWithinCurrentWeek(row.next_earnings_date)) classes.push('blink');`. In the template, the comment
`<!-- A row blinks when its earnings date falls within the current week … -->` becomes
`<!-- v277 §2.6: an earnings-week ticker reads "Earnings this week" in its Next earnings cell (earningsCell). -->`
and the note `A row pulses when that ticker reports earnings this week.` becomes
`A ticker that reports earnings this week says so in its Next earnings column.`

- [ ] **Step 5: The press is colour only; the four keyframes go**

`frontend/src/app/ui/button.component.scss`: in the `:host` transition list delete
`transform var(--dur-instant) var(--ease-out),`; the comment `/* Press (v168 §3 #5), every device. … */` becomes
`/* Press (v168 §3 #5; v277 §2.6 removed the scale): colour only. On touch, where nothing hovers, the press tints; an inset shadow is a fill, not elevation, so G3 does not count it. */`;
delete the rule `:host(:not([disabled]):active) { transform: scale(0.97); }` (the `@include no-hover { … }` tint stays).

`frontend/src/styles/_motion.scss`:

- Delete the comment line(s) about `pulse` shapes and `@keyframes sb-pulse-dim { … }`; delete `@keyframes sb-row-blink { … }`
  (four lines), `@keyframes sb-halo-blink { … }` and `@keyframes sb-ping { … }`.
- Delete the comment block `/* -- press ---…` (it says the press scale stays).
- In the reduced-motion block delete `:root button[sb-button]:not([disabled]):active { transform: none; }`; in its
  header list delete ` *   button press             no scale`; the sentence starting `Kept on purpose:` becomes
  ` * Kept on purpose: the cell flash, the backdrop fade and the scan strip's fade-in -- opacity and colour, not movement.`
- In the file header, drop the words naming status pulses, blinks or the press scale wherever earlier tasks left them.

Then `git grep -n "sb-pulse-dim\|sb-halo-blink\|sb-ping\|sb-row-blink" -- frontend/src` prints only `motion-css.spec.ts`.

`tests/.audit-keep.toml`: delete the three `[keep]` lines whose keys end
`v168 #5: hover and press > transitions the press and the brightness, not the gradient"`,
`v168 #5: hover and press > presses every enabled button to .97"` and
`live cues (v168 §3 #10) > blinks a halo behind the avatar, green when the bot is live and red when offline"`
(the tests are replaced above; a key naming a missing test is dead).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/button.spec.ts --include src/app/ui/display.spec.ts --include src/app/shell/voice-chip.spec.ts --include src/app/shell/profile-menu.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Then: `python -m pytest tests/dev/test_audit_protect.py -q`
Expected: PASS, 0 failed.

- [ ] **Step 7: Commit**

```bash
git grep -nP "\x08" -- frontend/src frontend/scripts   # must print nothing
git add frontend/src/app/ui/status-indicator.component.scss frontend/src/app/ui/display.spec.ts \
  frontend/src/app/shell/voice-chip.component.scss frontend/src/app/shell/voice-chip.ts frontend/src/app/shell/voice-chip.spec.ts \
  frontend/src/app/shell/profile-menu.component.scss frontend/src/app/shell/profile-menu.ts frontend/src/app/shell/profile-menu.spec.ts \
  frontend/src/app/shell/shell.spec.ts frontend/src/app/ui/data-table/data-table.component.scss frontend/src/app/ui/data-table/data-table.spec.ts \
  frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts \
  frontend/src/app/ui/button.component.scss frontend/src/app/ui/button.spec.ts \
  frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts tests/.audit-keep.toml
git commit -m "feat(v277): live dots, halo and voice chip hold still; earnings week in words; press is colour only (V277-49)"
```

### Task V277-50: §2.6 timings on their own tokens; `--ease-spring` deleted

**Model:** sonnet — token and timing edits across SCSS, two TypeScript constants and their pins, with a regenerated Python fixture; no new behaviour.

**Files:**
- Modify: `frontend/src/styles/_tokens.scss`, `frontend/src/app/ui/tokens.spec.ts`
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`
- Modify: `frontend/src/app/ui/confirm-dialog.component.scss`, `frontend/src/app/ui/confirm-dialog.ts` (one comment), `frontend/src/app/ui/controls.spec.ts` (the hold test, `:1055` on `main`)
- Modify: `frontend/src/app/ui/motion/draw-in.ts`, `frontend/src/app/ui/motion/draw-in.spec.ts`, `frontend/src/app/ui/flash.ts` (one comment)
- Regenerate: `tests/charts/resolved_tokens.json` (by `python scripts/dev/dump_tokens.py`, never by hand: it reads every
  top-level `:root`, motion tokens included, and `tests/dev/test_dump_tokens.py::test_the_committed_fixture_is_current`
  fails a stale copy)

**Interfaces:**
- Consumes (V277-43): `.flash-up`, `.flash-down`, `.flash-change` at `1100ms`; (V277-43b, V277-45b, V277-48d) no
  `--dur-count`, `--dur-enter`, `--stagger`, `--dur-glow`; (V277-49) no press transform.
- Produces: tier-3 tokens `--dur-flash: 900ms`, `--dur-overlay: 200ms`, `--dur-draw: 700ms`, `--dur-hold: 1200ms`;
  `DRAW_IN_CANVAS_MS = 700`, `DRAW_FALLBACK_MS = 900`; no `--ease-spring` anywhere; every overlay open and close runs
  `var(--dur-overlay) var(--ease-out)`; `.sb-draw-in-canvas` runs `var(--dur-draw)`. V277-50b and V277-51 read these.

§2.6 and correction 7: flash 900ms, overlays 120–200ms without spring, chart draw 700ms; hold-to-confirm keeps 1200ms on
its own `--dur-hold`, no longer `--dur-draw` (the brief's trap: the two shared one token). `--ease-spring` goes with its pins.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/tokens.spec.ts`:

- In `REQUIRED` delete `'--ease-spring',`; beside `'--dur-draw',` in the tier-3 motion group add
  `'--dur-flash',`, `'--dur-overlay',` and `'--dur-hold',`.
- In `describe('v168 §1, v253 §1: motion tokens', …)`, `DURATIONS`: `'--dur-draw': '1200ms'` becomes `'--dur-draw': '700ms'`
  and three entries join it: `'--dur-flash': '900ms'`, `'--dur-overlay': '200ms'`, `'--dur-hold': '1200ms'`.
- Replace `it('keeps both easings exactly as they were', …)` with:

```ts
  it('keeps --ease-out and deletes --ease-spring: declared nowhere, read nowhere (v277 §2.6)', () => {
    expect(declared(CSS, '--ease-out')).toBe('cubic-bezier(0.2, 0.8, 0.3, 1)');
    expect(CSS).not.toMatch(/^\s*--ease-spring:/m);
    const readers = [...allSources(), ...allStyleSources()]
      .filter(({ source }) => stripComments(source).includes('--ease-spring'))
      .map(({ name }) => name);
    expect([...new Set(readers)]).toEqual([]);
  });

  it('times §2.6 in tier 3: flash 900ms, overlays 200ms, chart draw 700ms, hold 1200ms (v277, correction 7)', () => {
    const SECTION_2_6: Record<string, string> = {
      '--dur-flash': '900ms', '--dur-overlay': '200ms', '--dur-draw': '700ms', '--dur-hold': '1200ms',
    };
    for (const [name, ms] of Object.entries(SECTION_2_6)) expect(declared(TIER3, name), name).toBe(ms);
  });
```

`frontend/src/app/ui/motion-css.spec.ts`:

- Below the `STYLES` constant add
  `const TOKENS = read('src/styles/_tokens.scss');`.
- In the flash test (`it('refines the cell flash: …', …)` as V277-43 left it) every `1100ms` becomes `var(--dur-flash)`
  and the test is renamed `'refines the cell flash: --dur-flash, tint plus the tier-3 text colour (#8, v277 §2.6)'`;
  in the `.flash-change` test `1100ms` becomes `var(--dur-flash)`.
- In `it('reveals a canvas left to right in the time the directive waits for (v255 §4)', …)` the second assertion
  becomes:

```ts
    expect(bodiesFor(MOTION, '.sb-draw-in-canvas')[0])
      .toContain('animation: sb-canvas-reveal var(--dur-draw) var(--ease-out) backwards;');
    expect(TOKENS).toContain(`--dur-draw: ${DRAW_IN_CANVAS_MS}ms;`);
```

- In `it('fades the dialog backdrops in …', …)` the first expected body becomes
  `'animation: sb-fade-in var(--dur-overlay) var(--ease-out) backwards;'`.
- After `it('holds every exit at its last frame', …)` add:

```ts
  it('opens and closes every overlay over --dur-overlay on --ease-out, no spring (v277 §2.6)', () => {
    expect(bodiesFor(MOTION, '.sb-pop-in')).toEqual(['animation: sb-pop-in var(--dur-overlay) var(--ease-out) backwards;']);
    expect(bodiesFor(MOTION, '.sb-drawer-in')[0]).toContain('animation: sb-drawer-in var(--dur-overlay) var(--ease-out) backwards;');
    expect(bodiesFor(MOTION, '.sb-sheet-in')[0]).toContain('animation: sb-sheet-in var(--dur-overlay) var(--ease-out) backwards;');
    expect(bodiesFor(MOTION, '.sb-drawer-out')[0]).toContain('animation: sb-drawer-out var(--dur-overlay) var(--ease-out) forwards;');
    expect(bodiesFor(MOTION, '.sb-fade-out')).toEqual(['animation: sb-fade-out var(--dur-overlay) var(--ease-out) forwards;']);
    expect(MOTION).not.toMatch(/--ease-spring|450ms|1100ms|600ms/);
  });
```

`frontend/src/app/ui/controls.spec.ts`: replace
`it('runs the fill over --dur-draw, which is HOLD_MS, and adds no reduced-motion block', …)` with:

```ts
  it('runs the fill over --dur-hold, which is HOLD_MS, and adds no reduced-motion block (v277 §2.6)', () => {
    const css = componentCss('app/ui/confirm-dialog.ts').replace(/\s+/g, ' ');
    expect(HOLD_MS).toBe(1200);
    expect(compileScssFile('styles/_tokens.scss')).toContain(`--dur-hold: ${HOLD_MS}ms`);
    expect(css).toMatch(/\.hold-fill[^{]*\{[^}]*transform: scaleX\(var\(--hold, 0\)\)/);
    expect(css).toMatch(/\.holding[^{]*\.hold-fill[^{]*\{[^}]*transition: transform var\(--dur-hold\) linear/);
    expect(css).not.toContain('--dur-draw');
    expect(css).not.toContain('prefers-reduced-motion');
  });
```

`frontend/src/app/ui/motion/draw-in.spec.ts`: add `import { readFileSync } from 'node:fs';` and
`import { join } from 'node:path';` at the top; rename `'takes the canvas class off on its own, shorter fallback'` to
`'takes the canvas class off on its own fallback'`; after it add:

```ts
  it('draws over §2.6\'s 700ms, the same number as --dur-draw, with a 900ms fallback (v277 §2.6)', () => {
    expect(DRAW_IN_CANVAS_MS).toBe(700);
    expect(DRAW_FALLBACK_MS).toBe(900);
    const tokens = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');
    expect(tokens).toContain(`--dur-draw: ${DRAW_IN_CANVAS_MS}ms;`);
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/controls.spec.ts --include src/app/ui/motion/draw-in.spec.ts`
Expected: FAIL — `--ease-spring` declared and read, no `--dur-flash`/`--dur-overlay`/`--dur-hold`, `--dur-draw` 1200ms,
overlays on `450ms var(--ease-spring)`, the flash at `1100ms`, the hold on `--dur-draw`, `DRAW_IN_CANVAS_MS` 600.

- [ ] **Step 3: The tokens**

`frontend/src/styles/_tokens.scss`:

- In the tier-2 plain values delete `  --ease-spring: cubic-bezier(0.34, 1.4, 0.64, 1);`.
- In the tier-3 motion block, the comment and `--dur-draw` line become:

```scss
  /* -- motion (spec v168 §1, v253 §1, v277 §2.6): plain values, like tier 2's. */
  --dur-flash: 900ms;    /* a changed price's tint fades */
  --dur-overlay: 200ms;  /* drawer, sheet, popover, dialog and toast open; drawer and dialog close */
  --dur-draw: 700ms;     /* a chart draws once, on its first load (DRAW_IN_CANVAS_MS) */
  --dur-hold: 1200ms;    /* hold-to-confirm's fill (HOLD_MS) */
```

- In the tier-2 motion comment, the line naming the tier-3 durations (`*   --dur-count, --dur-draw (tier 3): …` or what
  V277-43b left of it) becomes
  `   *   --dur-flash, --dur-overlay, --dur-draw, --dur-hold (tier 3): flash, overlays, draw-in, hold`.

Then:

```bash
python scripts/dev/dump_tokens.py
git diff --stat tests/charts/resolved_tokens.json
```

Expected: the fixture loses `"ease-spring"`, gains `"dur-flash"`, `"dur-hold"`, `"dur-overlay"`, and `"dur-draw"` reads `"700ms"`.

- [ ] **Step 4: The timings**

`frontend/src/styles/_motion.scss`:

- `#8 cell value flash`: in `.flash-up`, `.flash-down` and `.flash-change` `1100ms` becomes `var(--dur-flash)`; in the
  block comment `The tint fades over 1.1s (was --dur-base)` becomes `The tint fades over --dur-flash (900ms, v277 §2.6)`.
- `#7 drawer, dialog, toast`: the comment's first sentence `In: 450ms on the spring; out: 200ms, held at the last frame …`
  becomes `In and out over --dur-overlay (200ms, v277 §2.6), on --ease-out; out is held at the last frame …` (the rest
  of the sentence stays). The rules become:

```scss
.sb-pop-in { animation: sb-pop-in var(--dur-overlay) var(--ease-out) backwards; }
.sb-drawer-in {
  animation: sb-drawer-in var(--dur-overlay) var(--ease-out) backwards;
  will-change: transform;
}
.sb-sheet-in {
  animation: sb-sheet-in var(--dur-overlay) var(--ease-out) backwards;
  will-change: transform;
}
.sb-drawer-out {
  animation: sb-drawer-out var(--dur-overlay) var(--ease-out) forwards;
  will-change: transform;
}
.sb-fade-out { animation: sb-fade-out var(--dur-overlay) var(--ease-out) forwards; }
```

  and the backdrop rule's `animation: sb-fade-in 200ms var(--ease-out) backwards;` becomes
  `animation: sb-fade-in var(--dur-overlay) var(--ease-out) backwards;`.
- `#9 chart draw-in`: `/* v255 §4: a lightweight-charts plot; as long as DRAW_IN_CANVAS_MS. */` becomes
  `/* v255 §4: a lightweight-charts plot, over --dur-draw like the SVG charts (DRAW_IN_CANVAS_MS mirrors it). */` and
  `animation: sb-canvas-reveal 600ms var(--ease-out) backwards;` becomes
  `animation: sb-canvas-reveal var(--dur-draw) var(--ease-out) backwards;`.

`frontend/src/app/ui/confirm-dialog.component.scss`: `.holding .hold-fill { @include transition-list(transform var(--dur-draw) linear); }`
becomes `.holding .hold-fill { @include transition-list(transform var(--dur-hold) linear); }`; in the `// v254 §2: the hold.`
comment `--dur-draw` becomes `--dur-hold`.
`frontend/src/app/ui/confirm-dialog.ts`: in the `holdProgress` doc comment `it over --dur-draw)` becomes `it over --dur-hold)`.

`frontend/src/app/ui/motion/draw-in.ts`:

```ts
/** `--dur-draw` (700ms, v277 §2.6) plus margin: the class never outlives a lost animationend by much. */
export const DRAW_FALLBACK_MS = 900;

/** The canvas reveal's length: `--dur-draw`, the same 700ms (motion-css.spec.ts and draw-in.spec.ts read the token). */
export const DRAW_IN_CANVAS_MS = 700;
```

`frontend/src/app/ui/flash.ts`: in the doc comment `fading over 1.1s` becomes `fading over --dur-flash (900ms)`.

Then `git grep -n "ease-spring\|1100ms\|450ms" -- frontend/src` prints only spec lines that assert their absence.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/controls.spec.ts --include src/app/ui/motion/draw-in.spec.ts --include src/app/ui/flash.spec.ts`
Then: `python -m pytest tests/dev/test_dump_tokens.py -q`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

```bash
git grep -nP "\x08" -- frontend/src frontend/scripts   # must print nothing
git add frontend/src/styles/_tokens.scss frontend/src/app/ui/tokens.spec.ts frontend/src/styles/_motion.scss \
  frontend/src/app/ui/motion-css.spec.ts frontend/src/app/ui/confirm-dialog.component.scss frontend/src/app/ui/confirm-dialog.ts \
  frontend/src/app/ui/controls.spec.ts frontend/src/app/ui/motion/draw-in.ts frontend/src/app/ui/motion/draw-in.spec.ts \
  frontend/src/app/ui/flash.ts tests/charts/resolved_tokens.json
git commit -m "feat(v277): §2.6 timings on --dur-flash, --dur-overlay, --dur-draw and --dur-hold; --ease-spring deleted (V277-50)"
```

### Task V277-50b: The final keyframe gate: the seventeen §2.6 names; the popover opens like the dialog

**Model:** sonnet — two source gates over every stylesheet and template, one constant block rewritten, and a one-class change to the shared popover with its test.

**Files:**
- Modify: `frontend/src/app/ui/motion-css.spec.ts` (the `KEYFRAMES` block and its derived lists)
- Modify: `frontend/src/app/ui/motion-home.spec.ts` (the gate "no keyframe outside the §2.6 list")
- Modify (outside the ledger rows, reported: V277-51's popover case needs an opening keyframe to hold):
  `frontend/src/app/ui/popover-panel.ts` (created by V277-22), `frontend/src/app/ui/popover-panel.spec.ts` (created by V277-22)

**Interfaces:**
- Consumes (V277-49): exactly the 17 §2.6 keyframes are declared; (V277-50) `.sb-pop-in` runs
  `sb-pop-in var(--dur-overlay) var(--ease-out) backwards`, a plain fade under reduced motion; (V277-22)
  `PopoverPanel`'s `host: { class: 'elev-overlay', … }` and the spec test
  `'is a manual popover on the overlay surface, closed at rest'`.
- Produces: `KEYFRAMES` in `motion-css.spec.ts` = the 17 names; `motion-home.spec.ts` `describe('no keyframe outside the
  §2.6 list (v277)')` with its `SECTION_2_6` set; every `[sbPopoverPanel]` host carries `sb-pop-in`, so it fades and
  scales in over `--dur-overlay` each time it opens. V277-51 holds that keyframe in its `popover` case.

(Split from V277-50 for the 20 KB cap; the ledger gave the gate to V277-50.) §2.6 keeps "something the user opened:
drawer, sheet, popover, dialog, toast" at 120–200ms, and correction 6 audits the popover mid-open; V277-22 gave it no
opening motion, so it takes the dialog's (`sb-pop-in`), already a §2.6 keyframe. A shown popover leaves `display: none`
each time it opens, which restarts a CSS animation, so a static class is enough.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/motion-home.spec.ts`: at the end of the file add:

```ts
/* Spec v277 §2.6 (corrections 6, 7, 10): the seventeen motions that carry information. A keyframe outside this list
 * needs the spec changed first, then this set and motion-css.spec.ts's KEYFRAMES. */
const SECTION_2_6 = new Set([
  'sb-flash-up', 'sb-flash-down',
  'sb-fade-in', 'sb-fade-out', 'sb-pop-in', 'sb-drawer-in', 'sb-drawer-out', 'sb-sheet-in', 'sb-sheet-out',
  'sb-draw-inset', 'sb-draw-circle', 'sb-canvas-reveal',
  'sb-spin', 'sb-load-bar', 'sb-scan-sweep', 'sb-scan-strip-in',
  'sb-tape-slide',
]);
/** Angular's `animate.enter="…"` / `animate.leave="…"` name a class that runs the keyframe of the same name. */
const ANIMATE_CLASS = /animate\.(?:enter|leave)="([\w-]+)"/g;

describe('no keyframe outside the §2.6 list (v277)', () => {
  const files = sourceFiles();

  it('declares exactly the seventeen, each once', () => {
    const home = files.find(({ name }) => name === KEYFRAME_HOME)!;
    const declared = [...uncomment(home.source).matchAll(KEYFRAME_DECL)].map(([, name]) => name);
    expect(SECTION_2_6.size).toBe(17);
    expect(declared).toHaveLength(17);
    expect([...declared].sort()).toEqual([...SECTION_2_6].sort());
  });

  it('runs no animation outside the list, in any stylesheet or template', () => {
    const outside = files.flatMap(({ name, source }) =>
      [...uncomment(source).matchAll(ANIMATION_REF)]
        .map(([, ref]) => ref)
        .filter((ref) => !NOT_A_NAME.has(ref) && !SECTION_2_6.has(ref))
        .map((ref) => `${name}: ${ref}`),
    );
    expect(outside).toEqual([]);
  });

  it('enters and leaves with §2.6 keyframes only', () => {
    const used = files.flatMap(({ name, source }) => [...source.matchAll(ANIMATE_CLASS)].map(([, cls]) => `${name}: ${cls}`));
    expect(used.length).toBeGreaterThan(0);
    expect(used.filter((entry) => !SECTION_2_6.has(entry.split(': ')[1]))).toEqual([]);
  });
});
```

`frontend/src/app/ui/motion-css.spec.ts`: replace everything from `const KEYFRAMES = [` through the line that declares
`NEW_KEYFRAMES` (with whatever `GLOW_KEYFRAMES` / `COLLAPSE_KEYFRAMES` lines earlier tasks left between them) with:

```ts
/** Spec v277 §2.6: the seventeen keyframes left, grouped by the motion they serve (motion-home.spec.ts gates the same set). */
const KEYFRAMES = [
  // a changed price
  'sb-flash-up', 'sb-flash-down',
  // something the user opened: drawer, sheet, popover, dialog, toast
  'sb-fade-in', 'sb-fade-out', 'sb-pop-in', 'sb-drawer-in', 'sb-drawer-out', 'sb-sheet-in', 'sb-sheet-out',
  // a chart draws once
  'sb-draw-inset', 'sb-draw-circle', 'sb-canvas-reveal',
  // work in progress: spinner, route load bar, scan bar
  'sb-spin', 'sb-load-bar', 'sb-scan-sweep', 'sb-scan-strip-in',
  // the Dashboard tape
  'sb-tape-slide',
];
/** Moved as they were (v168 §2): the flash paints background and colour, the scan sweep moves margin-left. */
const PAINTING = ['sb-flash-up', 'sb-flash-down', 'sb-scan-sweep'];
const COMPOSITED_KEYFRAMES = KEYFRAMES.filter((name) => !PAINTING.includes(name));
```

- `it('animates only compositor-friendly properties in the new keyframes', …)` is renamed
  `'animates only compositor-friendly properties in every keyframe but the flash and the scan sweep'` and loops over
  `COMPOSITED_KEYFRAMES` (was `NEW_KEYFRAMES`).
- `it('defines every keyframe exactly once, and no others', …)` becomes:

```ts
  it('defines exactly the seventeen §2.6 keyframes, each once (v277)', () => {
    const names = keyframeList(MOTION).map(([name]) => name);
    expect(KEYFRAMES).toHaveLength(17);
    expect(new Set(names).size).toBe(names.length);
    expect([...names].sort()).toEqual([...KEYFRAMES].sort());
  });
```

- Any test that still names `GLOW_KEYFRAMES` or `COLLAPSE_KEYFRAMES` asserts the literal instead:
  `expect(animating('box-shadow')).toEqual([]);` and `expect(animating('grid-template-rows')).toEqual([]);`.

`frontend/src/app/ui/popover-panel.spec.ts`, in `describe('PopoverPanel (v277 §2.2)', …)` after
`it('is a manual popover on the overlay surface, closed at rest', …)` add:

```ts
  it('opens like the dialog: sb-pop-in, a §2.6 keyframe over --dur-overlay (v277 §2.6)', () => {
    expect(panel().classList).toContain('sb-pop-in');
    expect(panel().classList).toContain('elev-overlay');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-home.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/popover-panel.spec.ts`
Expected: FAIL in `popover-panel.spec.ts` only (no `sb-pop-in` on the panel). The two gates pass at once if V277-49 left
exactly the 17; a failure there names a keyframe or an `animation:` an earlier task missed: delete it with its reader
(and its test) in this commit, never by adding it to the list.

- [ ] **Step 3: The popover's opening class**

`frontend/src/app/ui/popover-panel.ts`: in the `@Directive` `host`, `class: 'elev-overlay',` becomes
`class: 'elev-overlay sb-pop-in',`. In the class doc comment, after the sentence ending `as sb-hint's fallback is.` add:
` * It opens like the dialog (\`sb-pop-in\`, v277 §2.6): each show leaves \`display: none\`, which restarts the`
` * animation; under OS reduced motion _motion.scss turns it into a plain fade.`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-home.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/popover-panel.spec.ts --include src/app/ui/form-controls.spec.ts --include src/app/ui/date-range.spec.ts --include src/app/ui/toolbar.spec.ts`
Expected: PASS, 0 failed (the three popover owners still pass with the extra class).

- [ ] **Step 5: Commit**

```bash
git grep -nP "\x08" -- frontend/src frontend/scripts   # must print nothing
git add frontend/src/app/ui/motion-home.spec.ts frontend/src/app/ui/motion-css.spec.ts \
  frontend/src/app/ui/popover-panel.ts frontend/src/app/ui/popover-panel.spec.ts
git commit -m "test(v277): no keyframe outside the seventeen §2.6 names; the popover opens like the dialog (V277-50b)"
```

# Phase 24 — The layout audit's `--mid-transition`, re-pointed

### Task V277-51: Layout audit `--mid-transition` re-pointed at the overlays that open

**Model:** sonnet — a pure case list with a width filter and its tests, plus a browser driver that loses its view-transition plumbing and gains one generic opener; no app code.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` (`MID_TRANSITION_CHECKS` comment, `midTransitionFindings`, `MID_MOTION_CASES`, new `motionCasesAt`)
- Modify: `frontend/scripts/layout-audit.mjs` (header comment, `withContext`, the view-transition helpers, `auditMid`, `MOTION_STARTS`, `auditMotionCases`)
- Modify: `frontend/scripts/layout-audit-lib.test.mjs`

**Interfaces:**
- Consumes (V277-46b): `MID_MOTION_CASES = Object.freeze([])`, `MOTION_STARTS = Object.freeze({})`, the describe
  `'v256 mid-motion cases (spec v256 Tests, Layout)'` with `'MID_MOTION_CASES: empty and frozen …'`. (V277-45) no route
  cross-fade, so `pauseViewTransition` always returns 0. (V277-50, V277-50b) drawer, sheet, dialog, toast and popover open
  on `sb-drawer-in` / `sb-sheet-in` / `sb-pop-in` over `--dur-overlay`. (V277-23) the listbox trigger
  `button.select-trigger` inside `sb-select`, from 1024 on a fine pointer.
- Produces:
  - `MID_MOTION_CASES`: five frozen cases `{ id, route, open, animations, minWidth, maxWidth }`, ids in order
    `drawer`, `sheet`, `popover`, `dialog`, `toast`.
  - `export const motionCasesAt = (width) => MID_MOTION_CASES.filter((kase) => width >= kase.minWidth && width <= kase.maxWidth);`
  - `midTransitionFindings(raw, paused)`: the sideways checks only; a zero `paused` is no longer a finding.
  - The driver opens `button[data-demo="drawer"]` and `button[data-demo="toast"]` on `/ui`: V277-51b adds both hooks.

Correction 6: `--mid-transition` is re-pointed at the motions that survive (drawer, sheet, popover, dialog, toast).
Since V277-45 every route visit reported `transition` (nothing to pause). Each route is still entered in-app from
another path and measured as it lands; each overlay is then opened and held half-way, at the widths where it exists:
the More sheet is the phone tab bar's (below 640), the listbox popover needs a fine pointer from 1024, the drawer rises
as a sheet below 640 (its animation name switches, so the case accepts both).

- [ ] **Step 1: Write the failing tests**

`frontend/scripts/layout-audit-lib.test.mjs`:

- Add `motionCasesAt` to the import from `./layout-audit-lib.mjs` (beside `MID_MOTION_CASES`).
- Replace `test('midTransitionFindings: no paused animation is a transition finding; …', …)` with:

```js
test('midTransitionFindings: only the sideways checks stay; nothing paused is no finding by itself (v277 §2.6)', () => {
  const raw = [finding({ check: 'overflow', selector: 'document' }), finding({ check: 'tap' }), finding({ check: 'offscreen' }), finding({ check: 'clipped' })];
  assert.deepEqual(midTransitionFindings(raw, 3).map((f) => f.check), ['overflow', 'offscreen']);
  assert.deepEqual(midTransitionFindings(raw, 0).map((f) => f.check), ['overflow', 'offscreen']);
  assert.deepEqual(midTransitionFindings([], 2), []);
});
```

- In `test('inScope: a run judges only …', …)` and `test('validateAllow accepts a transition entry; …', …)` the sample
  selector `'::view-transition'` becomes `'in-page animation'` (no view transition exists any more).
- Rename `describe('v256 mid-motion cases (spec v256 Tests, Layout)', …)` to
  `describe('mid-motion cases: the overlays that open (spec v277 §2.6, correction 6)', …)` and its comment line to
  `// v277 §2.6 correction 6: drawer, sheet, popover, dialog and toast, each held half-way open where it exists.`
  Inside it, replace `'MID_MOTION_CASES: empty and frozen …'`, `'each case holds the keyframe its motion runs'` and
  `'every case is measured on a distinct ROUTES path, so allow-list entries validate'` with:

```js
  test('MID_MOTION_CASES: drawer, sheet, popover, dialog, toast, in that order, all frozen', () => {
    assert.deepEqual(MID_MOTION_CASES.map((kase) => kase.id), ['drawer', 'sheet', 'popover', 'dialog', 'toast']);
    assert.ok(Object.isFrozen(MID_MOTION_CASES));
    for (const kase of MID_MOTION_CASES) {
      assert.ok(Object.isFrozen(kase), kase.id);
      assert.ok(Object.isFrozen(kase.animations), kase.id);
      assert.equal(typeof kase.open, 'string', kase.id);
      assert.ok(kase.minWidth <= kase.maxWidth, kase.id);
    }
  });

  test('each case holds its overlay\'s opening keyframe; the drawer rises as a sheet below 640', () => {
    assert.deepEqual(Object.fromEntries(MID_MOTION_CASES.map((kase) => [kase.id, [...kase.animations]])), {
      drawer: ['sb-drawer-in', 'sb-sheet-in'],
      sheet: ['sb-sheet-in'],
      popover: ['sb-pop-in'],
      dialog: ['sb-pop-in'],
      toast: ['sb-pop-in'],
    });
  });

  test('every case is measured on a ROUTES path, so allow-list entries validate', () => {
    for (const kase of MID_MOTION_CASES) assert.ok(ROUTES.includes(kase.route), kase.route);
    assert.deepEqual(Object.fromEntries(MID_MOTION_CASES.map((kase) => [kase.id, kase.route])), {
      drawer: '/ui', sheet: '/dashboard', popover: '/trades', dialog: '/ui', toast: '/ui',
    });
  });

  test('motionCasesAt: the sheet below 640, the popover from 1024, the rest at every audited width', () => {
    const at = (width) => motionCasesAt(width).map((kase) => kase.id);
    assert.deepEqual(at(390), ['drawer', 'sheet', 'dialog', 'toast']);
    assert.deepEqual(at(639), ['drawer', 'sheet', 'dialog', 'toast']);
    assert.deepEqual(at(768), ['drawer', 'dialog', 'toast']);
    assert.deepEqual(at(1023), ['drawer', 'dialog', 'toast']);
    assert.deepEqual(at(1024), ['drawer', 'popover', 'dialog', 'toast']);
    assert.deepEqual(at(1440), ['drawer', 'popover', 'dialog', 'toast']);
  });

  test('the driver opens every case, and no view transition is left to catch', () => {
    const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
    assert.doesNotMatch(src, /startViewTransition|__sbAuditVt|view-transition/);
    assert.match(src, /MOTION_STARTS = Object\.freeze\(Object\.fromEntries\(MID_MOTION_CASES\.map/);
    assert.match(src, /for \(const kase of motionCasesAt\(width\)\)/);
  });
```

  `'every held animation is a keyframe defined in styles/_motion.scss'`, `'motionCaseShot names …'`,
  `'motionMidFindings: nothing held is one transition finding; …'` and `'every check a motion case can report is one the
  mid-transition run judges'` stay as they are.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `motionCasesAt` is not exported, `MID_MOTION_CASES` is empty, `midTransitionFindings(raw, 0)` returns
the `transition` finding, `layout-audit.mjs` still catches view transitions.

- [ ] **Step 3: The pure half**

`frontend/scripts/layout-audit-lib.mjs`:

- The doc comment above `MID_TRANSITION_CHECKS` becomes
  `/** \`--mid-transition\` re-measures only sideways overflow: each route entered in-app and measured as it lands (no`
  ` *  route cross-fade since v277 §2.6), then each MID_MOTION_CASES overlay held half-way open; \`transition\` is a case`
  ` *  whose opening animation never started. */`
  and the one above `MID_TRANSITION_FRACTION` becomes `/** Where the run holds each case's opening animation: this share of its end time. */`.
- `midTransitionFindings` becomes:

```js
/** A mid-transition visit's findings: the sideways checks. `paused` is how many animations the visit held; since
 *  v277 §2.6 removed the route cross-fade, zero is no finding by itself (motionMidFindings judges the overlay cases). */
export function midTransitionFindings(raw, paused) {
  return paused >= 0 ? raw.filter((f) => f.check === 'overflow' || f.check === 'offscreen') : [];
}
```

- `MID_MOTION_CASES`, with its doc comment, becomes:

```js
/** Spec v277 §2.6 (correction 6): the overlays `--mid-transition` holds half-way open, each only at the widths where
 *  it exists. `route` is where the held frame is measured (a ROUTES path, so an allow-list entry validates; cases may
 *  share one), `open` the selector the driver clicks (its first visible match), `animations` the CSS animation names
 *  held (any one counts: the drawer rises as a sheet below 640), `minWidth`/`maxWidth` the inclusive width range. */
export const MID_MOTION_CASES = Object.freeze([
  Object.freeze({ id: 'drawer', route: '/ui', open: 'button[data-demo="drawer"]', animations: Object.freeze(['sb-drawer-in', 'sb-sheet-in']), minWidth: 0, maxWidth: Infinity }),
  Object.freeze({ id: 'sheet', route: '/dashboard', open: 'sb-phone-tab-bar button.tab.more', animations: Object.freeze(['sb-sheet-in']), minWidth: 0, maxWidth: 639 }),
  Object.freeze({ id: 'popover', route: '/trades', open: 'sb-toolbar sb-select button.select-trigger', animations: Object.freeze(['sb-pop-in']), minWidth: 1024, maxWidth: Infinity }),
  Object.freeze({ id: 'dialog', route: '/ui', open: 'button[data-demo="killswitch"]', animations: Object.freeze(['sb-pop-in']), minWidth: 0, maxWidth: Infinity }),
  Object.freeze({ id: 'toast', route: '/ui', open: 'button[data-demo="toast"]', animations: Object.freeze(['sb-pop-in']), minWidth: 0, maxWidth: Infinity }),
]);

/** The cases that run at `width`: the More sheet exists only on a phone, the listbox popover only from 1024. */
export const motionCasesAt = (width) => MID_MOTION_CASES.filter((kase) => width >= kase.minWidth && width <= kase.maxWidth);
```

(The `paused >= 0` guard keeps the parameter honest: a negative count is a driver bug and reports nothing rather than
inventing findings.)

- [ ] **Step 4: The browser half**

`frontend/scripts/layout-audit.mjs`:

- Import `motionCasesAt` beside `MID_MOTION_CASES`.
- Header comment: the `transition` check's description becomes
  ` *   transition  (--mid-transition only) an overlay case whose opening animation never started (spec v277 §2.6).`;
  the sentence from `--mid-transition enters every route in-app from transitionFrom(route),` to the end of the
  `MID_MOTION_CASES` paragraph (`… reports \`transition\`.`, or the shorter text V277-46b left) becomes:

```js
 * cancelled) before measuring. --mid-transition enters every route in-app from transitionFrom(route) and measures
 * overflow and offscreen as it lands (no route cross-fade since v277 §2.6), writes <slug>@<width>[-navy]-mid.png
 * viewport shots, never prunes, and judges only allow-list entries for its three checks. It then opens each overlay
 * MID_MOTION_CASES lists for that width (layout-audit-lib motionCasesAt: the drawer and the confirm dialog from the
 * /ui gallery, the phone More sheet below 640, the Trades listbox popover from 1024, a gallery toast), swaps its
 * opening animation for a paused copy at MID_TRANSITION_FRACTION of its end time, re-measures overflow and offscreen,
 * writes <case>@<width>[-navy]-motion.png, and reports `transition` when the animation never started.
```

- In `withContext`, delete `if (opts.midTransition) await context.addInitScript(catchViewTransitions);` and change the
  `reducedMotion` comment to `// --mid-transition holds the overlays' opening motion; reduced motion would make it a fade`.
- Delete `catchViewTransitions`, `pauseViewTransition` and `resumeViewTransition` with their doc comments. In
  `navigateInApp` delete `window.__sbAuditVt = null;` and change its comment to
  `/** Angular's router follows popstate, so this is an in-app navigation (no full page load). */`.
- `auditMid` becomes:

```js
/** --mid-transition run: enter `route` in-app from another path and measure as it lands (v277 §2.6: no cross-fade). */
async function auditMid(page, entry, width, opts, limits) {
  const route = routeOf(entry);
  const from = transitionFrom(route);
  await gotoReady(page, `${opts.base}${from}`, `${from} @${width}`);
  const prefix = appPrefix(new URL(page.url()).pathname, from);
  await page.evaluate(navigateInApp, `${prefix}${resolveRoute(route, opts.ids)}`);
  await page.waitForFunction(ready, null, { timeout: 30_000 })
    .catch(() => console.error(`still loading after 30s: ${route} @${width}`));
  const raw = await page.evaluate(auditPage, { ...limits, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() });
  await page.screenshot({ path: join(opts.out, `${slug(route)}@${width}${themeSuffix(opts.theme)}-mid.png`) });
  console.error(`${route} @${width}: landed in-app, ${raw.length} raw finding(s)`);
  return midTransitionFindings(raw, 0);
}
```

- `MOTION_STARTS` (the empty object V277-46b left, with its doc comment) becomes:

```js
/** Opens one overlay case: load its route, let it settle, press the first visible match of its opener. */
async function openOverlay(page, kase, opts, width) {
  await gotoReady(page, `${opts.base}${kase.route}`, `${kase.route} @${width}`);
  await page.waitForTimeout(opts.settle);
  await page.locator(`${kase.open} >> visible=true`).first().click();
}

/** How each case sets its motion going (v277 §2.6): every overlay opens the same way. */
const MOTION_STARTS = Object.freeze(Object.fromEntries(MID_MOTION_CASES.map((kase) => [kase.id, openOverlay])));
```

- In `auditMotionCases`, `for (const kase of MID_MOTION_CASES) {` becomes `for (const kase of motionCasesAt(width)) {`.
- Doc comments still saying "v256 case" for `holdCssAnimations`, `MOTION_WAIT_FRAMES` and `auditMotionMid` say "overlay case".

Then `git grep -n "view-transition\|__sbAuditVt\|startViewTransition" -- frontend/scripts` prints only the test line
that asserts their absence.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, 0 failed. A real `--mid-transition` run needs V277-51b's gallery hooks; V277-53 runs it.

- [ ] **Step 6: Commit**

```bash
git grep -nP "\x08" -- frontend/src frontend/scripts   # must print nothing
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(v277): --mid-transition holds the drawer, sheet, popover, dialog and toast half-way open (V277-51)"
```

### Task V277-51b: The gallery hooks the audit's drawer and toast cases press

**Model:** haiku — one data attribute, one demo button with a one-line handler, and two tests; every line given.

**Files:**
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts`, `frontend/src/app/workspaces/gallery/gallery.spec.ts`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (the hooks test)

**Interfaces:**
- Consumes (V277-51): `MID_MOTION_CASES` opens `button[data-demo="drawer"]` and `button[data-demo="toast"]` on `/ui`,
  `sb-phone-tab-bar button.tab.more` on `/dashboard`, `sb-toolbar sb-select button.select-trigger` on `/trades` and
  `button[data-demo="killswitch"]` on `/ui`; (V277-50b) `PopoverPanel`'s host class `elev-overlay sb-pop-in`.
  `ToastService.show(message: string, kind: ToastKind = 'info', ms?: number, target?: ToastTarget): number`
  (`frontend/src/app/shell/toast.service.ts`, `providedIn: 'root'`).
- Produces: the gallery's "Open drawer" button carries `data-demo="drawer"`; a new gallery panel
  `sb-panel heading="sb-toast"` with `button[data-demo="toast"]` that shows one info toast
  (`GALLERY_TOAST = 'A demo toast: it opens, counts down and leaves.'`).

(Split from V277-51 for the 20 KB cap.) The audit's toast case needs a toast it can raise without writing anything;
the gallery (`/ui`, admin only) is where every primitive is demoed, so it gains one. The drawer's opener gets a stable
hook instead of a text match.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/workspaces/gallery/gallery.spec.ts`: add
`import { ToastService } from '../../shell/toast.service';` and change the gallery import to
`import { GALLERY_TOAST, Gallery } from './gallery';`. In
`describe('the gallery is the sb-page reference (v195 §5.1, Phase 4)', …)` after
`it('shows danger for the killswitch alone and danger-quiet for housekeeping, each confirming', …)` add:

```ts
  it('raises one info toast from its demo button, the layout audit\'s toast case (v277 §2.6)', () => {
    const { fixture, el } = mount();
    const toasts = TestBed.inject(ToastService);
    const before = toasts.toasts().length;
    el.querySelector<HTMLButtonElement>('button[data-demo="toast"]')!.click();
    fixture.detectChanges();
    expect(toasts.toasts()).toHaveLength(before + 1);
    expect(toasts.toasts().at(-1)).toMatchObject({ kind: 'info', message: GALLERY_TOAST });
  });

  it('opens the drawer demo from a stable hook (v277 §2.6)', () => {
    const { fixture, el } = mount();
    el.querySelector<HTMLButtonElement>('button[data-demo="drawer"]')!.click();
    fixture.detectChanges();
    expect(el.querySelector('sb-drawer dialog[open]')).not.toBeNull();
  });
```

`frontend/scripts/layout-audit-lib.test.mjs`, in `describe('mid-motion cases: the overlays that open …')`: replace
`test('the hooks the driver clicks exist: …', …)` (if V277-46b left one) or add:

```js
  test('every opener and opening class the cases rely on exists in the app', () => {
    const read = (...parts) => readFileSync(join(appDir, 'app', ...parts), 'utf8');
    const gallery = read('workspaces', 'gallery', 'gallery.ts');
    for (const hook of ['drawer', 'killswitch', 'toast']) assert.match(gallery, new RegExp(`data-demo="${hook}"`), hook);
    assert.match(read('shell', 'phone-tab-bar.ts'), /class="tab more"/);
    assert.match(read('shell', 'more-sheet.ts'), /sb-sheet-in/);
    assert.match(read('ui', 'layout.ts'), /\[class\.sb-drawer-in\]/);
    assert.match(read('ui', 'confirm-dialog.ts'), /\[class\.sb-pop-in\]/);
    assert.match(read('shell', 'toast-host.ts'), /animate\.enter="sb-pop-in"/);
    assert.match(read('ui', 'popover-panel.ts'), /class: 'elev-overlay sb-pop-in'/);
    assert.match(read('ui', 'form-controls.ts'), /class="select-trigger"/);
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/gallery/gallery.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `GALLERY_TOAST` is not exported, no `data-demo="toast"` or `data-demo="drawer"`.

- [ ] **Step 3: The hooks**

`frontend/src/app/workspaces/gallery/gallery.ts`:

- Add `import { ToastService } from '../../shell/toast.service';` with the other imports, and above `@Component` of
  `Gallery`:

```ts
/** v277 §2.6: the gallery's toast, raised by its demo button (the layout audit's `toast` case presses it). */
export const GALLERY_TOAST = 'A demo toast: it opens, counts down and leaves.';
```

- In the `sb-panel heading="sb-drawer"` demo, the button `<button sb-button variant="secondary" type="button" (click)="drawerOpen.set(true)">`
  gains `data-demo="drawer"`.
- Right after that panel's closing `</sb-panel>` add:

```html
    <sb-panel heading="sb-toast">
      <button sb-button variant="secondary" type="button" data-demo="toast" (click)="showDemoToast()">
        Show a toast
      </button>
    </sb-panel>
```

- In `export class Gallery`, beside `protected readonly haltConfirmOpen = signal(false);` add:

```ts
  private readonly toasts = inject(ToastService);

  /** One info toast, nothing written: the layout audit holds its opening half-way (v277 §2.6). */
  protected showDemoToast(): void {
    this.toasts.show(GALLERY_TOAST, 'info');
  }
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/button.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, 0 failed (`button.spec.ts` gates every gallery button's variant; the new one is `secondary`). If a gallery
test pins the number of `sb-panel`s or a page-memory golden lists the gallery's panels, add the `sb-toast` panel to it
in this commit.

- [ ] **Step 5: Commit**

```bash
git grep -nP "\x08" -- frontend/src frontend/scripts   # must print nothing
git add frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(v277): gallery drawer and toast hooks for the --mid-transition overlay cases (V277-51b)"
```

# Phase 25 — Docs, mirrors and the release check

### Task V277-52: Docs and mirrors: ui-design, AGENTS.md, guide chapter 7

**Model:** haiku — prose replacements given word for word, one regex alternative dropped, two comments reworded, and a search that is expected to find nothing.

**Files:**
- Modify: `docs/claude/ui-design.md` (the motion bullet, plus two new bullets), `AGENTS.md` (the `ui-design.md` line)
- Modify: `docs/guide/07-trade-plan.md` (the cue-and-motion paragraph, `reviewed_for`)
- Modify (index Handoff, part 4 writer): `frontend/src/app/ui/tokens.spec.ts` (`CONTROLS`), `frontend/src/app/ui/control-bar.component.scss`, `frontend/src/app/ui/control-bar.spec.ts` (comments naming `sb-filter-bar`)
- Modify only if Step 1 finds a hit: `.claude/skills/**`, `.claude/agents/**` (then `python scripts/dev/sync_codex.py`)

**Interfaces:**
- Consumes: every behaviour task of release 2 (V277-18..V277-51b): the 17 keyframes and their tokens (V277-50,
  V277-50b), `MID_MOTION_CASES` / `motionCasesAt` (V277-51), the cue labels and edge (V277-47, V277-48c),
  `isOldPrice` and the old-price words (V277-32, V277-33), `FilterBar` deleted (V277-29b).
- Produces: documentation only; no code contract.

Testing and acceptance: "`docs/claude/ui-design.md` gets … the cue, warning and motion rules in the release that
changes them." Correction 11: search `.claude/` and `AGENTS.md` for `sbCountUp`, `att-halo`, `MID_MOTION_CASES`, and
update `docs/guide/07-trade-plan.md:181` in release 2. Every Claude setup change ships its Codex mirror in the same commit.

- [ ] **Step 1: Search for stale names**

```bash
git grep -n "sbCountUp\|att-halo\|MID_MOTION_CASES\|sb-filter-bar\|route cross-fade" -- .claude AGENTS.md .agents docs/claude frontend/src
```

Expected before this task's edits: `docs/claude/ui-design.md` (the motion bullet), `AGENTS.md` (the `--mid-transition`
line), `frontend/src/app/ui/tokens.spec.ts` (`CONTROLS`), `control-bar.component.scss`, `control-bar.spec.ts`, and test
lines in `frontend/src` that assert a name's absence (those stay). Any other hit under `.claude/skills` or
`.claude/agents` is rewritten to the §2.6 wording in this task, and then `python scripts/dev/sync_codex.py` regenerates
`.agents/`.

- [ ] **Step 2: `docs/claude/ui-design.md`**

Replace the whole bullet that starts `- **Motion is audited while it moves (v253, v256).**` (through
`… adds its case to \`MID_MOTION_CASES\` in the same commit.`) with:

```markdown
- **Motion is the §2.6 list, audited while it moves (v253, v277).** Seventeen keyframes exist and no others
  (`motion-home.spec.ts` "no keyframe outside the §2.6 list", `KEYFRAMES` in `motion-css.spec.ts`): a changed
  price's tint (`--dur-flash`, 900ms); something the user opened, drawer, sheet, popover, dialog or toast
  (`--dur-overlay`, 200ms, `--ease-out`, no spring); a chart drawing once on its first load (`--dur-draw`, 700ms);
  hover and press colour (`--dur-ui`, 120ms); work in progress (spinner, route load bar, scan bar); the Dashboard
  tape. Nothing counts up, slides, staggers, shimmers, pulses, blinks or scales on press, and a route change swaps
  the page at once. A live state is told by colour and words, never by a blink. Hold-to-confirm reads `--dur-hold`
  (1200ms). A new motion changes the spec first, then both lists. The default audit run freezes every animation at
  its end state before it measures. A change that adds or changes motion also runs
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,768,1023,1024,1440 --mid-transition`
  in both themes (`--theme desk|navy`): it enters every route in-app and measures it as it lands, then holds each
  overlay half-way open (`MID_MOTION_CASES` in `layout-audit-lib.mjs`, filtered by `motionCasesAt(width)`: the `/ui`
  drawer, confirm dialog and toast, the phone More sheet below 640, the Trades listbox popover from 1024) and judges
  only `overflow`, `offscreen` and `transition` (an overlay whose opening never started). It never runs with
  `--prune`. A new overlay adds its case to `MID_MOTION_CASES` in the same commit.
- **Row cues are a steady edge plus words (v277 §2.6, correction 8).** A cued row draws a 3px inset edge on its
  first cell (`--neg` for stop and gap, `--warn` for near and stale, `--accent` for the rest) and a worded label in
  its ticker cell (`data-att-chip`): New, Filled, Target 1 hit, Target 2 hit, Stop hit, Gapped past stop (with its
  R), Expired, Near stop, Old price (with its age). The label is never hidden; on a phone card it is its own line.
  A selected row is an accent tint only, so a row can be selected and cued at once. Nothing dims, rings or haloes.
- **An old price says so in words (v277 §2.4, correction 4).** One rule, `isOldPrice(ageS, staleS)` (`>=`, in
  `ui/attention/attention.ts`), serves the price cell and the stale cue: an old price in any session shows the
  warning glyph and "Old price, <age>"; a fresh price outside the regular session shows a muted age; a closed market
  or pause keeps "… · last trade <age>"; only a `prev_close` price reads "prev close". A new `--warn` reader joins
  `warn-readers.spec.ts` `KEEP` with its glyph and words in the same commit.
```

- [ ] **Step 3: `AGENTS.md`**

In the `ui-design.md` entry, `` `--mid-transition` (route cross-fade and in-page motion held half-way). `` becomes
`` `--mid-transition` (each route as it lands, each overlay held half-way open). Motion: only the 17 §2.6 keyframes;
row cues are a 3px edge plus words; an old price reads "Old price, <age>" with the warning glyph. `` (one wrapped
sentence, same indentation as the lines around it).

- [ ] **Step 4: `docs/guide/07-trade-plan.md`**

Replace the paragraph that starts `On the admin pages a plan that fills, reaches a target,` (line 181 on `main`) with:

```markdown
On the admin pages a plan that fills, reaches a target, hits its stop, gaps through it or expires keeps a short label in words beside its ticker (Filled, Target 1 hit, Target 2 hit, Stop hit, Gapped past stop with the R it closed at, Expired) and a coloured edge on its row until you open the plan; a stop or a gap is also read out at once to a screen reader. An open position within a quarter of its risk of the stop shows Near stop while that holds, and a price that has stopped updating shows Old price with its age. Which plans you have opened is remembered by this browser only, so a phone and a desktop each keep their own list. The pages move only where movement tells you something: a changed price tints for under a second, a panel you open fades or slides in, a chart draws once when it first loads, and progress bars run while work is under way. Nothing blinks or pulses; a live state is shown by its colour and its words. With the device's reduce-motion setting on, the movement stops and the colour changes stay.
```

In the front matter set `reviewed_for:` to the `bot` value in `VERSION.json` at the time of this commit (`2.26.0` on
`main`; release 2 bumps only `ui`). If the value is unchanged, the close-out notes "guide 07: cue and motion text
updated" (no `sources:` path reaches it, so `guide_sources.py` will not flag it).

- [ ] **Step 5: The last `sb-filter-bar` mentions**

`frontend/src/app/ui/tokens.spec.ts`: `const CONTROLS = /sb-button|sb-select|sb-text-input|sb-checkbox|sb-filter-bar/;`
becomes `const CONTROLS = /sb-button|sb-select|sb-text-input|sb-checkbox/;` (`FilterBar` was deleted in V277-29b).
`frontend/src/app/ui/control-bar.component.scss`: in the comment `/* v195 Phase 2: the same quiet control as sb-filter-bar's ghost`
`"Clear all" -- …`, `sb-filter-bar's ghost "Clear all"` becomes `the toolbar summary's ghost "Clear all" (v277 §2.3)`.
`frontend/src/app/ui/control-bar.spec.ts`: in the comment `/* v195 Phase 2: Clear is the same quiet control as sb-filter-bar's ghost`
the same words change the same way.

- [ ] **Step 6: Verify**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/control-bar.spec.ts`
Then: `python -m pytest tests/hooks/test_codex_mirror.py tests/admin/test_api_v1_guide.py -q`
Then: `git grep -n "sbCountUp\|att-halo\|sb-filter-bar\|route cross-fade" -- .claude AGENTS.md .agents docs/claude docs/guide`
Expected: PASS, 0 failed; the last command prints nothing.

- [ ] **Step 7: Commit**

```bash
git grep -nP "\x08" -- frontend/src frontend/scripts   # must print nothing
git add docs/claude/ui-design.md AGENTS.md docs/guide/07-trade-plan.md frontend/src/app/ui/tokens.spec.ts \
  frontend/src/app/ui/control-bar.component.scss frontend/src/app/ui/control-bar.spec.ts
# plus .claude/ and .agents/ files only if Step 1 found a hit
git commit -m "docs(v277): motion, cue and old-price rules in ui-design and AGENTS.md; guide 7 cue labels (V277-52)"
```

### Task V277-53: Release check: audits, clipping at 1440, before/after screenshots, partner review

**Model:** sonnet — runs the documented tools in a fixed matrix, one short measurement script, and judges findings against stated limits; any finding goes back as a fix task.

**Files:**
- Create (git-ignored, not committed): `logs/v277-r2/clip_1440.py` and every output under `logs/v277-r2/` and
  `logs/v252-shots/`, in the worktree; the before set and its HARs first under the main checkout's `logs/v252-shots/`
- No tracked file changes. A finding is fixed by a new task the controller adds (one page per task,
  `docs/claude/ui-design.md` § UI tasks), never inside this one.

**Interfaces:**
- Consumes: every earlier release-2 task merged on the worktree branch; release 1 merged on `main` (V277-7's
  `--theme desk|navy` and `ui_screenshot_diff.THEMES = ("desk", "navy")`); `ui_screenshot_diff._sign_in(ctx, base)`
  and `ui_screenshot_diff._guard(route)` (`scripts/dev/ui_screenshot_diff.py:130,137`); V277-51's `MID_MOTION_CASES`
  and V277-51b's gallery hooks; the audit's `--open detail,dialog,fullscreen` and `--session admin|viewer|anonymous`.
- Produces: the release-2 evidence for the close-out: twelve audit exit codes, the 1440 clipping table, the compare
  report and review page, and the partner's verdict on Dashboard, Trades and the trade drawer (index Handoff item 8:
  the before set comes from the untouched `main` checkout, label `v277-r2-before`).

Testing and acceptance, release 2: the layout audit exits 0 at 390, 768, 1023, 1024 and 1440 in both themes with
`--open detail,dialog,fullscreen` and with `--mid-transition`; no default column is clipped at 1440 (§2.4);
`ui_screenshot_diff.py` captures before and after for every route; the partner sees Dashboard, Trades and trade
detail before the deploy.

- [ ] **Step 1: The before set, from `main` as it stands**

In the **main checkout** (no edits there; everything written is git-ignored): run `/replicate-prod-db` (the shared
`swing-db` container, never a new one), check that `.env`'s `DATABASE_URL` points at it (read it, never print it), then:

```bash
npm --prefix frontend run build
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Start `python admin_ui.py` in the background (`run_in_background`). Confirm the served bundle is the fresh one: the
`main-*.js` named in `swingbot/admin/static/app/index.html` exists in `frontend/dist/frontend/browser/`. Then:

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v277-r2-before --record-har --base http://localhost:1234
```

Expected: exit 0. Stop that `admin_ui.py` (by its task id) and every Chromium the capture started. Copy
`logs/v252-shots/har/` and `logs/v252-shots/v277-r2-before/` from the main checkout into the worktree's
`logs/v252-shots/` (both git-ignored), so the after set replays the same API answers.

- [ ] **Step 2: Serve the branch's build**

In the **worktree**: `.env` (git-ignored) must point `DATABASE_URL` at the same replica. Then:

```bash
npm --prefix frontend run build
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Start `python admin_ui.py` in the background, then `node frontend/scripts/browse.mjs login --base http://localhost:1234`.
Check the served `main-*.js` exists in this worktree's `frontend/dist/frontend/browser/` (a stale bundle makes every
later step measure `main`).

- [ ] **Step 3: Layout audits, both themes**

```bash
mkdir -p logs/v277-r2
for theme in desk navy; do
  for mode in "--open detail,dialog,fullscreen" "--mid-transition" "--session viewer" "--session anonymous"; do
    tag=$(echo "$mode" | tr -cd 'a-z')
    node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,768,1023,1024,1440 \
      --theme "$theme" $mode > "logs/v277-r2/audit-$theme-$tag.txt" 2>&1
    echo "$theme $tag exit=$?"
  done
done
```

Expected: eight lines, each `exit=0`. The viewer run needs `AUDIT_VIEWER_USERNAME`/`AUDIT_VIEWER_PASSWORD` in `.env`;
if absent it exits 2: report "viewer audit not run", never a pass. For any `exit=1` read only the findings
(`grep -n "FAIL" logs/v277-r2/audit-<theme>-<tag>.txt | head -40`) and list them by route, width and check. Release 2
can cause these in particular:

- `transition` on an overlay case (`drawer`, `sheet`, `popover`, `dialog`, `toast`): its opener did not open it, or
  its animation never started. Check the case's `open` selector at that width before calling it a product bug.
- `overflow` or `offscreen` with a popover half-way open at 1024 (the listbox near the right edge) or the drawer at 768.
- `tap` on a More filters button, a chip's remove button or a listbox option below 1024.
- `clipped` on the Next earnings cell ("<date> · Earnings this week") or a cue label in a ticker cell.

A run with an `exit=1` is listed with its findings; this task does not edit the allow-list. An entry the partner
accepts is added by the controller with a reason and today's date.

- [ ] **Step 4: Measure clipping at 1440**

Create `logs/v277-r2/clip_1440.py` with the Write tool (a worktree session refuses a Bash command containing the
Playwright method name used below, so no heredoc):

```python
"""v277 V277-53: at 1440, does any table clip a default column or cut a figure? (spec §2.4)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "scripts" / "dev"))
import ui_screenshot_diff as usd  # noqa: E402  (also puts scripts/ops on the path for _sign_in)
from playwright.sync_api import sync_playwright  # noqa: E402

ROUTES = ("dashboard", "trades", "watchlist", "risk", "calendar", "insights/research", "insights/reports", "system")
MEASURE = """() => [...document.querySelectorAll('sb-data-table')].filter((t) => t.offsetParent !== null).map((t) => {
  const box = t.querySelector('.scroller') ?? t;
  const cells = [...t.querySelectorAll('td, th')].filter((c) => c.offsetParent !== null);
  const isFigure = (c) => /^[\\s\\d$€£%R×:().,+\\-−]+$/.test(c.textContent ?? '');
  return { scrolls: box.scrollWidth > box.clientWidth + 1, overflowPx: box.scrollWidth - box.clientWidth,
           cutFigures: cells.filter((c) => c.scrollWidth > c.clientWidth + 1 && isFigure(c))
             .map((c) => (c.textContent ?? '').trim().slice(0, 40)) };
})"""


def measure(base: str, theme: str) -> dict:
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
        usd._sign_in(ctx, base)
        ctx.route("**/api/**", usd._guard)
        ctx.add_init_script(script=f"localStorage.setItem('ui.theme','{theme}');")
        page = ctx.new_page()
        for route in ROUTES:
            page.goto(f"{base}/{route}", wait_until="networkidle", timeout=60_000)
            page.locator("main").first.wait_for()
            page.wait_for_timeout(1500)
            result[route] = page.evaluate(MEASURE)
        ctx.close()
        browser.close()
    return result


if __name__ == "__main__":
    base, theme, dest = sys.argv[1].rstrip("/"), sys.argv[2], Path(sys.argv[3])
    found = measure(base, theme)
    dest.write_text(json.dumps(found, indent=1), encoding="utf-8")
    bad = {route: tables for route, tables in found.items() if any(t["scrolls"] or t["cutFigures"] for t in tables)}
    print(f"routes: {len(found)}, with a scrolling table or a cut figure: {len(bad)}")
```

A fresh browser context holds no saved column set (`ui/table-prefs.ts`), so every table shows its default columns.

```bash
python logs/v277-r2/clip_1440.py http://localhost:1234 desk logs/v277-r2/clip-desk.json
python logs/v277-r2/clip_1440.py http://localhost:1234 navy logs/v277-r2/clip-navy.json
```

Expected: `with a scrolling table or a cut figure: 0` for both themes. A table that scrolls at 1440 with its default
columns, or a cut price, R or percentage, is a §2.4 finding: name the route, the table and `overflowPx` from the JSON.
Stop every Chromium this script started before the next step (orphaned probes once overloaded production).

- [ ] **Step 5: The after set, compared**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v277-r2-after --replay-har --base http://localhost:1234
python scripts/dev/ui_screenshot_diff.py compare --before v277-r2-before --after v277-r2-after
python scripts/dev/ui_screenshot_diff.py review --before v277-r2-before --after v277-r2-after
```

Expected: capture exits 0 (exit 2 names a route whose HAR is missing: report it, do not record a new HAR for the after
label); `compare` exits 1 (pages changed, by design) and writes its report under `logs/v252-shots/`; `review` writes
`logs/v252-shots/review/index.html`. A shot on one side only is listed: a route added since `main` is expected, one
missing from the after set is not.

- [ ] **Step 6: Hand the partner review to the controller**

From the review page, name the before/after pairs for `dashboard`, `trades` and the `row-actions` state (the trade
drawer, the trade detail the spec names) at 390 and 1440, in both themes, by their folder names. The controller shows
them to the partner with `AskUserQuestion` before any deploy; this task neither deploys nor asks.

- [ ] **Step 7: Report**

The task report carries, for the close-out's Results: the eight audit exit codes from Step 3 (and any findings by route,
width and check); the two clipping lines from Step 4 with any table or figure named; the `compare` summary (shots
compared, one-sided shots); the review page path and the twelve pairs from Step 6. Then stop the worktree's
`admin_ui.py` (by its task id) and confirm no Chromium from Steps 1–5 is still running.

- [ ] **Step 8: Commit**

Nothing to commit: this task changes no tracked file. `git status --short` prints nothing in the worktree and in the
main checkout (the build copies under `swingbot/admin/static/app/` and everything under `logs/` are git-ignored). A
finding becomes a fix task the controller adds after this one, one page per task.
