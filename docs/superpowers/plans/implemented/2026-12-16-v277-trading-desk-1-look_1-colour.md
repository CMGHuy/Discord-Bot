# v277 — Trading desk, release 1, part 1: baseline, colour tokens, PNG palette

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§1.1 Themes, §1.2 Colour, Testing and acceptance, Start gate)
**Index:** [2026-12-16-v277-trading-desk-1-look_0-index.md](2026-12-16-v277-trading-desk-1-look_0-index.md) — Global Constraints, Parallelisation, task ledger and Handoff bind every task here.

Tasks V277-1..V277-4. Line numbers are of `main` at `564ad81a7`; re-find a line by its quoted text if it moved.

Three facts measured while writing this part, which the index did not yet carry (see each task):

- **Dark blue needs its own `--on-accent`.** `--on-accent` is shared today, and `contrast.spec.ts` checks it on
  `--accent-fill` in both themes. The desk value `#0b0c0e` on Dark blue's `#0072b0` fill is 3.75:1, so V277-2
  re-points `--on-accent` to `--white` in the Navy block to keep Dark blue's v240 white ink. `NAVY_TOKENS` is
  22 after V277-2 and **24** after V277-3, not 23.
- **Dark blue gets a lighter control border.** v240's `#0072b0` is 2.85:1 on `--surface-raised` and 2.43:1 on
  `--surface-overlay`. The spec requires 3:1 control borders in both themes, so V277-3 re-points Dark blue's
  `--control-border` to a new `--doctena-blue-550: #2283c2`: the same OKLCH hue and chroma, lightened only far enough
  to measure 4.58 / 4.15 / 3.60 / 3.07 :1 on `--bg` / `--surface` / `--surface-raised` / `--surface-overlay`.
  `--control-border` is already a Navy override, so `NAVY_TOKENS` stays at 24.
- **The Keltner bands move to `text-secondary`.** The desk `text-muted` (`#8b939e`) is OKLab dE 9.7 from `chart-5`,
  which shares the price pane with it, so V277-2 sets `KC_COLOR = THEME["text-secondary"]` (`#b4bac3`, at least 13.4
  from every price-pane role, the V277-4 price line included). `THEME` gains `text-secondary`; its digest is
  `ac23590d3bbc24ef`.

---

# Phase 1 — Baseline

### Task V277-1: Baseline screenshots of every route before any style change

**Model:** haiku — runs existing tooling on an untouched tree, no code to write.

**Files:**
- None in the repo. Output: `logs/v252-shots/v277-before/` and `logs/v252-shots/v277-before-check/` (git-ignored by `.gitignore:115` `logs/`), and the recorded HARs under `logs/v252-shots/har/`.

**Interfaces:**
- Consumes: `scripts/dev/ui_screenshot_diff.py` as it is on `main` (`THEMES = ("graphite", "navy")`, `SHOT_WIDTHS = (390, 820, 1023, 1024, 1440)`, plan `scripts/dev/ui_screenshot_plan.json`: 12 routes, 12 states).
- Produces: the screenshot label `v277-before` (both themes, every route, width and variant), consumed by V277-17's `compare`/`review`. Shot folders are named `<route>@<width>-<theme>-<variant>[-<state>]`, so this set carries `-graphite-` names; V277-17 maps them to `-desk-` before comparing (index Handoff item 5). The HARs it records are what V277-17 replays: **no task between V277-1 and V277-17 re-records them** (`--record-har` overwrites `logs/v252-shots/har/*.har`, which ignore the label).

Why first: the before set must show the look as it is today. Every later task changes styles, so this runs on a worktree whose `frontend/src` still equals `main` at the start gate (v275 merged, `392a3a5ff` or later).

The spec's "trade detail" view in this release is the trade drawer: the plan's `row-actions` state clicks a position row on `dashboard` at 390 and 1440 and shoots the open `sb-trade-drawer`.

- [ ] **Step 1: Prove the tree is untouched**

Run (from the worktree root):

```bash
git merge-base --is-ancestor 392a3a5ff HEAD && echo "start gate met"
git diff --stat main -- frontend/src scripts/dev/ui_screenshot_diff.py scripts/dev/ui_screenshot_plan.json
```

Expected: `start gate met`, and the diff prints nothing. If the diff prints a file, stop: the baseline must come from untouched styles.

- [ ] **Step 2: Bring the local database up to date**

Run `/replicate-prod-db` (the shared `swing-db` container, port 56789). The admin reads `.env`'s `DATABASE_URL`, which points at that replica. Never print `.env` values.

- [ ] **Step 3: Build and serve the admin locally from `.env`**

```bash
npm --prefix frontend ci
npm --prefix frontend run build
rm -rf swingbot/admin/static/app
cp -r frontend/dist/frontend/browser swingbot/admin/static/app
```

Then start `python admin_ui.py` in the background (Bash `run_in_background: true`); it listens on port 1234 and logs in with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD`, never `admin`/`admin`. Wait until it answers:

```bash
python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:1234/', timeout=5).status == 200 else 1)"
```

Expected: exit 0. `swingbot/admin/static/app/` is git-ignored (`.gitignore:134`); the screenshot tool blocks the service worker, so no stale bundle is served.

- [ ] **Step 4: Record the HARs, then capture the before set in both themes**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v277-rec --record-har
python scripts/dev/ui_screenshot_diff.py capture --label v277-before --replay-har
```

Expected: each run ends on a `100% …` line and exits 0. `--record-har` signs in once per shot and shoots the first theme only (`ui_screenshot_diff.py:304`); `--replay-har` then shoots both themes from the recorded API answers, so the two themes see identical data. On exit 2 with `selector matched nothing`, read the message: a state whose selector no longer exists on `main` is a tooling defect for V277-7 to fix, not a reason to edit the plan JSON here. Record the state name in the task report and re-run with `--only <route>` for the routes that still work (finished shots are skipped).

- [ ] **Step 5: Prove the before set is deterministic**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v277-before-check --replay-har
python scripts/dev/ui_screenshot_diff.py compare --before v277-before --after v277-before-check
```

Expected: the compare exits 0 (no region differs by more than 0.1%). If it exits 1, open the compare report it names under `logs/v252-shots/`, record the moving regions in the task report and leave them for V277-17 to read as noise; never loosen `LIMIT`.

- [ ] **Step 6: Stop the server and report**

Stop the `python admin_ui.py` process you started (by its task id). Count the shots:

```bash
python -c "from pathlib import Path; p=Path('logs/v252-shots/v277-before'); print(sum(1 for d in p.iterdir() if (d/'done.json').exists()), 'shots')"
```

Expected: the shot count, which the report quotes beside any skipped state. Nothing is committed: no repo file changed.

# Phase 2 — Colour

### Task V277-2: Desk colour tokens on the bare `:root`, Discord `THEME` pinned to them

**Model:** sonnet — many coordinated value edits across SCSS, TS specs and Python pins, all specified here; no design judgement left.

**Files:**
- Modify: `frontend/src/styles/_palette.scss` (whole file below)
- Modify: `frontend/src/styles/_tokens.scss:7-31` (header), `:63-162` (tier-2 colour declarations), `:470-500` (Navy block gains `--on-accent`)
- Modify: `frontend/src/app/ui/testing/theme-tokens.ts:25-36` (`NAVY_TOKENS` gains `--on-accent`)
- Modify: `tests/charts/resolved_tokens.json` (regenerated, never hand-edited)
- Modify: `swingbot/core/charts/chart_style.py:53-77` (`THEME`, `STYLE_VERSION`), `:133-137` (`KC_COLOR`)
- Modify: `tests/charts/test_chart_theme.py:44-50` (`STYLE_PINS` row appended), `:74` (`KC_COLOR`)
- Modify: `tests/dev/test_dump_tokens.py:110-127`
- Modify: `frontend/src/app/ui/tokens.spec.ts:347-416` (palette block), `:425-545` (Navy block tests), `:646-650` (button fill)
- Modify: `frontend/src/app/ui/contrast.spec.ts:128-146` (`--control-border`)
- Modify: `frontend/src/app/ui/primitives.spec.ts:204`, `:338-345`, `:367`
- Modify: `frontend/src/index.html:36`, `:40`

**Interfaces:**
- Consumes: V277-1's baseline exists (taken on the untouched tree).
- Produces: tier-1 names `--desk-950 #0b0c0e`, `--desk-900 #121417`, `--desk-850 #1a1d21`, `--desk-800 #1f2328`, `--desk-700 #31363e`, `--desk-500 #656d7a`, `--desk-510 #666e79`, `--desk-400 #8b939e`, `--desk-300 #b4bac3`, `--desk-100 #e7e9ec`, `--desk-amber-400 #eabf3a`, `--desk-orange-500 #fd8706`, `--desk-green-500 #37b982`, `--desk-red-400 #ee5d5d` and the alpha entries `--desk-amber-400-a14`, `--desk-orange-500-a14`, `--desk-green-500-a14`, `--desk-red-400-a10`, `--desk-950-a72`, `--desk-950-a45`; the bare `:root` resolves to the desk values (theme name in code still `graphite`, index Handoff item 1); `chart_style.STYLE_VERSION == "v277"`, `THEME` with the desk values plus `text-secondary`; `NAVY_TOKENS` has 22 names (V277-3 makes it 24).

- [ ] **Step 1: Write the failing frontend tests**

In `frontend/src/app/ui/tokens.spec.ts`, replace the doc comment and `describe('v195 §1.1: the Graphite palette', …)` header plus its `EXPECTED` array (`:347-384`) with:

```ts
/**
 * v277 §1.2: the Trading desk palette (supersedes v195 §1.1's Graphite). Tier 2
 * holds no colour, it references a tier-1 palette entry in styles/_palette.scss.
 * Two assertions per token -- the reference as written (the tier contract) and
 * the value it resolves to (the spec's table) -- so a palette edit that keeps
 * the names but drifts a value fails here as well as in contrast.spec.ts.
 */
describe('v277 §1.2: the Trading desk palette', () => {
  const EXPECTED: [token: string, palette: string, value: string][] = [
    ['--bg', '--desk-950', '#0b0c0e'],
    ['--surface', '--desk-900', '#121417'],
    ['--surface-raised', '--desk-850', '#1a1d21'],
    ['--surface-overlay', '--desk-800', '#1f2328'],
    ['--overlay-dim', '--desk-950-a72', 'rgba(11, 12, 14, 0.72)'],
    ['--scrim-blur', '--desk-950-a45', 'rgba(11, 12, 14, 0.45)'],
    ['--border', '--desk-800', '#1f2328'],
    ['--border-strong', '--desk-700', '#31363e'],
    ['--control-border', '--desk-500', '#656d7a'],
    ['--text', '--desk-100', '#e7e9ec'],
    ['--text-secondary', '--desk-300', '#b4bac3'],
    ['--text-muted', '--desk-400', '#8b939e'],
    ['--text-faint', '--desk-510', '#666e79'],
    ['--accent', '--desk-amber-400', '#eabf3a'],
    ['--accent-fill', '--desk-100', '#e7e9ec'],
    ['--accent-fill-hi', '--white', '#ffffff'],
    ['--on-accent', '--desk-950', '#0b0c0e'],
    ['--pos', '--desk-green-500', '#37b982'],
    ['--neg', '--desk-red-400', '#ee5d5d'],
    ['--warn', '--desk-orange-500', '#fd8706'],
    ['--info', '--violet-400', '#c193ed'],
    ['--pos-soft', '--desk-green-500-a14', 'rgba(55, 185, 130, 0.14)'],
    ['--neg-soft', '--desk-red-400-a10', 'rgba(238, 93, 93, 0.10)'],
    ['--warn-soft', '--desk-orange-500-a14', 'rgba(253, 135, 6, 0.14)'],
    ['--accent-soft', '--desk-amber-400-a14', 'rgba(234, 191, 58, 0.14)'],
    ['--info-soft', '--violet-400-a14', 'rgba(193, 147, 237, 0.14)'],
  ];
```

Keep the loop and the `--quality-4`/chart-series, `--chart-2` and Arctic Navy tests that follow. Append inside the same `describe`, after the Arctic Navy test:

```ts
  it('deletes the Graphite, grey, steel and v195 valence entries: nothing reads them', () => {
    const PALETTE = readFileSync(join(process.cwd(), 'src/styles/_palette.scss'), 'utf8');
    const OLD = /--(?:graphite|grey|steel)-\d|--(?:green|red|amber)-500\b/;
    for (const source of [stripComments(CSS), stripComments(PALETTE)]) expect(source).not.toMatch(OLD);
    for (const { name, source } of allSources()) expect(stripComments(source), name).not.toMatch(OLD);
  });
```

In `describe('v240: the Navy block (doctena night)')`:
- In `NAVY`, insert `['--on-accent', '--white', '#ffffff'],` directly after the `--accent-soft` row.
- In `SHARED`, delete `'--on-accent', `.
- At `:472` change the anchor regex to `/^\s*--text-faint:\s*var\(--desk-510\);/m`.
- Replace the test at `:507-510` with:

```ts
  it('gives Trading desk a control border of its own, not the hairline (v277 §1.2)', () => {
    expect(CSS).toMatch(/^\s*--control-border:\s*var\(--desk-500\);/m);
    expect(resolveToken('--control-border')).not.toBe(resolveToken('--border-strong'));
  });
```

- In `'states the Navy rule in the _tokens.scss header'` change `/twenty-one tokens/i` to `/twenty-two tokens/i`.

Replace the button-fill test at `:646-650` with:

```ts
  /* v277 §1.2: the primary button is one flat light fill under dark ink. */
  it('resolves the flat button fill to the Trading desk light fill and its white hover', () => {
    expect(resolveToken('--btn-fill')).toBe('#e7e9ec');
    expect(resolveToken('--btn-fill-hover')).toBe('#ffffff');
  });
```

In `frontend/src/app/ui/contrast.spec.ts`, replace the doc comment and `describe('v240: --control-border clears 3:1 (navy)', …)` (`:128-146`) with:

```ts
/**
 * v240 §1, v277 §1.2: --control-border outlines inputs, selects and segmented
 * controls, a non-text UI component colour that needs 3:1 against its ground
 * (WCAG 1.4.11). Trading desk has its own grey (3.03:1 at worst, on the
 * overlay); Dark blue keeps v240's doctena blue, 3:1 on --bg and --surface.
 */
describe('--control-border clears 3:1 (v240, v277)', () => {
  for (const bg of SURFACES) {
    it(`graphite --control-border on ${bg} clears 3:1`, () => {
      expect(ratio(resolveTokenIn('graphite', '--control-border'), resolveTokenIn('graphite', bg))).toBeGreaterThanOrEqual(3);
    });
  }
  for (const bg of ['--bg', '--surface']) {
    it(`navy --control-border on ${bg} clears 3:1`, () => {
      expect(ratio(resolveTokenIn('navy', '--control-border'), resolveTokenIn('navy', bg))).toBeGreaterThanOrEqual(3);
    });
  }
});
```

In `frontend/src/app/ui/primitives.spec.ts`:
- `:204`: `['index.html', ['#00131f', '#00131f', '#0b0c0e', '#00131f']],`
- `:338` title: `'holds each ground once: NAVY_BG is --doctena-950, GRAPHITE_BG is --desk-950'`; `:343`: `expect(graphite).toBe(resolveToken('--desk-950').toLowerCase());`
- `:367`: `` `html[data-theme="graphite"], html[data-theme="graphite"] body { background: ${resolveToken('--desk-950')}; }`, ``

- [ ] **Step 2: Write the failing Python tests**

In `tests/charts/test_chart_theme.py`, append to `STYLE_PINS` (never edit a row):

```python
    ("ac23590d3bbc24ef", "v277"),  # v277 §1.2: Trading desk; THEME gains text-secondary
```

and change `"KC_COLOR": "text-muted",` to `"KC_COLOR": "text-secondary",`.

In `tests/dev/test_dump_tokens.py`, the last two lines of `test_navy_block_is_invisible_to_the_discord_fixture` become:

```python
    assert navy["bg"] == navy["desk-950"]
    assert navy["text"] == navy["desk-100"]
```

and its docstring's first sentence becomes `"""Spec v225, v277: the Discord PNGs draw the bare :root (Trading desk).`

- [ ] **Step 3: Run them to verify they fail**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/contrast.spec.ts --include src/app/ui/primitives.spec.ts
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py
```

Expected: FAIL — `--bg references --desk-950`, `graphite --control-border on --surface-overlay clears 3:1`, `test_style_version_is_pinned_to_the_theme_digest`, `test_each_colour_constant_is_its_token[KC_COLOR-text-secondary]` (KeyError `text-secondary`), `KeyError: 'desk-950'`.

- [ ] **Step 4: Rewrite `_palette.scss`**

Replace the header's first three lines with `/* Tier 1: the Trading desk palette -- spec v277 §1.2` / ` * (docs/superpowers/specs/2026-12-16-v277-trading-desk-design-system-design.md),` / ` * replacing v195's Graphite.`, replace the header paragraph "Two values differ from the v195 spec's first table …" (`:20-23`) with ` * --violet-400 is v195's info hue, kept unchanged by v277.`, and replace the whole `:root { … }` block with:

```scss
:root {
  /* Trading desk ground and structure, darkest first (v277 §1.2) */
  --desk-950: #0b0c0e;
  --desk-900: #121417;
  --desk-850: #1a1d21;
  --desk-800: #1f2328;
  --desk-700: #31363e;
  /* the control outline, 3.03:1 on the overlay at worst */
  --desk-500: #656d7a;
  /* rules, dividers and disabled glyphs only -- never text */
  --desk-510: #666e79;
  /* ink */
  --desk-400: #8b939e;
  --desk-300: #b4bac3;
  --desk-100: #e7e9ec;
  --white: #ffffff;
  /* amber is interactive and brand; orange is a warning that changes what
     the reader should do. 12.8 OKLab dE apart (v277 §1.2). */
  --desk-amber-400: #eabf3a;
  --desk-orange-500: #fd8706;
  --desk-green-500: #37b982;
  --desk-red-400: #ee5d5d;
  --violet-400: #c193ed;

  /* v240 doctena night, the Dark blue (Navy) look, darkest first.
     _tokens.scss's :root[data-theme="navy"] block re-points the ground, ink,
     accent, control border and P&L tokens to these. Hues from doctena.de,
     lifted where a contrast gate needed it (spec v240 §1). */
  --doctena-950: #00131f;
  --doctena-900: #001e30;
  --doctena-850: #032a42;
  --doctena-800: #073652;
  --doctena-750: #0d3d59;
  --doctena-700: #1d5373;
  /* rules, dividers and disabled glyphs only -- never text */
  --doctena-500: #6e94a8;
  --doctena-300: #8fb3c8;
  --doctena-200: #c8e1ef;
  --doctena-50: #fafdff;
  /* doctena blue: sky-400 is the text-safe accent (doctena's #328ec0 is
     4.1:1 on the raised surface); blue-600 and blue-700 are the fills
     under white ink (5.21:1 and 7.30:1) and blue-600 the control border. */
  --doctena-sky-400: #5aa9d6;
  --doctena-blue-600: #0072b0;
  --doctena-blue-700: #005b8c;
  /* doctena mint for gains; a coral lifted from doctena's error #c52020
     so a loss reads on a dark ground */
  --doctena-mint-400: #53ceb5;
  --doctena-coral-400: #f07a7a;

  /* alpha entries: tints and the overlay dim */
  --desk-950-a72: rgba(11, 12, 14, 0.72);
  --doctena-950-a72: rgba(0, 19, 31, 0.72);
  --desk-950-a45: rgba(11, 12, 14, 0.45);
  --doctena-950-a45: rgba(0, 19, 31, 0.45);
  --doctena-blue-500-a24: rgba(50, 142, 192, 0.24);
  --doctena-mint-400-a14: rgba(83, 206, 181, 0.14);
  --doctena-coral-400-a14: rgba(240, 122, 122, 0.14);
  --desk-amber-400-a14: rgba(234, 191, 58, 0.14);
  --desk-orange-500-a14: rgba(253, 135, 6, 0.14);
  --desk-green-500-a14: rgba(55, 185, 130, 0.14);
  --desk-red-400-a10: rgba(238, 93, 93, 0.10);
  --violet-400-a14: rgba(193, 147, 237, 0.14);
}
```

The Graphite, grey, steel, `--green-500`, `--red-500`, `--amber-500` entries and their alpha entries are gone: after Steps 5–7 nothing reads them (the new tokens.spec test proves it).

- [ ] **Step 5: Point tier 2 at the desk entries in `_tokens.scss`**

Change these declarations in the bare `:root` (`:69-162`), each in place:

```scss
  --bg: var(--desk-950);
  --surface: var(--desk-900);
  --surface-raised: var(--desk-850);
  --surface-overlay: var(--desk-800);
  --overlay-dim: var(--desk-950-a72);
  --border: var(--desk-800);
  --border-strong: var(--desk-700);
  --control-border: var(--desk-500);
  --scrim-blur: var(--desk-950-a45);
  --text: var(--desk-100);
  --text-secondary: var(--desk-300);
  --text-muted: var(--desk-400);
  --text-faint: var(--desk-510);
  --pos: var(--desk-green-500);
  --neg: var(--desk-red-400);
  --warn: var(--desk-orange-500);
  --accent: var(--desk-amber-400);
  --accent-fill: var(--desk-100);
  --accent-fill-hi: var(--white);
  --on-accent: var(--desk-950);
  --pos-soft: var(--desk-green-500-a14);
  --neg-soft: var(--desk-red-400-a10);
  --warn-soft: var(--desk-orange-500-a14);
  --accent-soft: var(--desk-amber-400-a14);
```

`--info`, `--info-soft`, `--quality-*` and `--chart-*` stay. Rewrite the comments that state old values:
- `:63-68` → `/* v277 §1.2, Trading desk (supersedes v195 §1.1's Graphite): a neutral near-black ground stepping 0b0c0e -> 121417 -> 1a1d21 -> 1f2328; depth comes from these steps and 1px borders only. Every colour in this tier is a var() into styles/_palette.scss (tier 1). --surface is still the Discord chart ground (chart_style.CHART_BG). */`
- `:76-80` → `/* v240 §1, v277 §1.2 -- the outline of inputs, selects and segmented controls, a UI component WCAG 1.4.11 wants at 3:1: Trading desk's own grey (3.03:1 on the overlay), Navy's doctena blue (3.28:1 on --surface). --border stays the decorative panel and rule colour. */`
- the `--text-muted` comment's `v195 §1.1: --grey-400, worst case 6.19:1` → `v277 §1.2: worst case 5.09:1`; the `--text-faint` comment's `~3.7:1` → `3.06:1` (keep the words "RULE AND DIVIDER" and "no-text-uses-text-faint": contrast.spec checks them).
- the accent comment's v195 sentences (`:139-142`) → `v277 §1.2: --accent is amber, interactive and brand at once; the filled button is the light ink (--accent-fill) under dark --on-accent, white on hover (--accent-fill-hi). contrast.spec.ts checks both fills by name.`
- the tints comment's first line → `/* 14% tints (10% for --neg-soft, so red text on it keeps 4.5:1 on --surface and --surface-raised; on --surface-overlay red text is drawn without the tint),` and keep the rest.

In the file header (`:7-31`) make these changes and no others: `Black (Graphite, the bare :root below)` → `Trading desk (the bare :root below; its theme name in code is still "graphite")`; `In CSS, no attribute or any other value is Graphite` → `… is Trading desk`; `The Navy list is named, twenty-one tokens` → `twenty-two tokens`; `then the accent (--accent, --accent-fill, --accent-fill-hi, --accent-soft)` → `then the accent (--accent, --accent-fill, --accent-fill-hi, --accent-soft, --on-accent)`; `The PNGs are always Graphite` → `The PNGs always draw the bare :root`.

In the Navy block (`:470-500`): `twenty-one tokens` → `twenty-two tokens`, `stay Graphite` → `stay on the bare :root`, and insert after `--accent-soft: var(--doctena-blue-500-a24);`:

```scss
  --on-accent: var(--white);
```

- [ ] **Step 6: Add `--on-accent` to `NAVY_TOKENS`**

In `frontend/src/app/ui/testing/theme-tokens.ts`, the third row of `NAVY_TOKENS` becomes `'--accent', '--accent-fill', '--accent-fill-hi', '--accent-soft', '--on-accent',` and the doc comment above it gains `v277 keeps Navy's white ink on its blue fills (--on-accent).`

- [ ] **Step 7: Move the cold-load Black copy to the desk ground**

In `frontend/src/index.html`: `:40` → `var GRAPHITE_BG = '#0b0c0e';`; `:36` → `GRAPHITE_BG of --desk-950; primitives.spec.ts pins both. -->`.

- [ ] **Step 8: Pin the Discord `THEME` to the desk tokens**

In `swingbot/core/charts/chart_style.py` replace `THEME` and `STYLE_VERSION` (`:53-77`) with:

```python
# v277 §1.2: Trading desk. text-secondary joins for the Keltner bands below.
THEME = {
    "bg": "#0b0c0e",
    "surface": "#121417",
    "surface-raised": "#1a1d21",
    "border": "#1f2328",
    "border-strong": "#31363e",
    "text": "#e7e9ec",
    "text-secondary": "#b4bac3",
    "text-muted": "#8b939e",
    "text-faint": "#666e79",
    "accent": "#eabf3a",
    "pos": "#37b982",
    "neg": "#ee5d5d",
    "warn": "#fd8706",
    "info": "#c193ed",
    "chart-1": "#4c8dff",
    "chart-2": "#bd6c18",
    "chart-3": "#a868e0",
    "chart-5": "#1a9db3",
}

# Folded into every chart-cache key (swingbot/core/charts/cache.py:_key_hash),
# so a THEME change, or a rollback across one, never serves a PNG drawn in the
# other palette from ./exports/chart_cache (spec v167 § 4). Bump it in the same
# commit as THEME; tests/charts/test_chart_theme.py pins the pair (STYLE_PINS).
STYLE_VERSION = "v277"
```

and replace the Keltner comment and constant (`:133-137`) with:

```python
# Keltner bands are background context on the price pane, dashed at 55%
# alpha, so they take a neutral grey rather than a hue. v277: text-secondary,
# because the desk text-muted sits OKLab dE 9.7 from chart-5 (the stop-side
# strategy and support line it shares the pane with).
KC_COLOR = THEME["text-secondary"]
```

- [ ] **Step 9: Regenerate the fixture**

```bash
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
```

Expected: the second prints `resolved_tokens.json is current (… tokens)` and exits 0.

- [ ] **Step 10: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/contrast.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/chart-palette.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/ui/svg-colour.spec.ts
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py
git grep -n -E -- "--(graphite|grey|steel)-[0-9]|--(green|red|amber)-500" -- frontend/src swingbot tests scripts
```

Expected: all PASS; the grep prints nothing. If `test_style_version_is_pinned_to_the_theme_digest` reports a digest other than `ac23590d3bbc24ef`, `THEME` differs from Step 8 (a value typed in upper case, or a key missing): fix `THEME`, never the pin. A 60 s "Timeout waiting for worker" is a load flake: re-run.

- [ ] **Step 11: Commit**

```bash
git add frontend/src/styles/_palette.scss frontend/src/styles/_tokens.scss frontend/src/app/ui/testing/theme-tokens.ts frontend/src/index.html frontend/src/app/ui/tokens.spec.ts frontend/src/app/ui/contrast.spec.ts frontend/src/app/ui/primitives.spec.ts tests/charts/resolved_tokens.json tests/dev/test_dump_tokens.py swingbot/core/charts/chart_style.py tests/charts/test_chart_theme.py
git commit -m "feat(v277): Trading desk colour tokens on the bare :root; Discord THEME follows, STYLE_VERSION v277 (V277-2)"
```

One commit on purpose: the fixture, `THEME`, `STYLE_VERSION` and its pin move together (`chart_style.py` header), and a commit holding only one side fails both test suites.

### Task V277-3: Dark blue `--warn`, both-theme contrast and distance gates

**Model:** sonnet — a shared test helper extracted plus token and gate edits, fully specified; one spec file restructured inside its theme loop.

**Files:**
- Create: `frontend/src/app/ui/testing/colour-distance.ts`
- Modify: `frontend/src/styles/_palette.scss` (three Dark blue entries, doctena-blue comment)
- Modify: `frontend/src/styles/_tokens.scss` (header count and list, Navy block +2, Navy `--control-border` re-pointed, tier-2 control-border comment)
- Modify: `frontend/src/app/ui/testing/theme-tokens.ts` (`NAVY_TOKENS` 22 → 24)
- Modify: `frontend/src/app/ui/chart-palette.spec.ts:1-35` (imports the helper)
- Modify: `frontend/src/app/ui/contrast.spec.ts` (warn tint, control border per theme, distance gate)
- Modify: `frontend/src/app/ui/tokens.spec.ts` (Navy block tests)
- Modify: `tests/charts/resolved_tokens.json` (regenerated: the fixture lists every bare-`:root` palette entry, and two are new)

**Interfaces:**
- Consumes: V277-2's desk tokens, its `contrast.spec.ts` `describe('--control-border clears 3:1 (v240, v277)')`, and `NAVY_TOKENS` with `--on-accent` (22 names).
- Produces: `frontend/src/app/ui/testing/colour-distance.ts` exporting `oklab(hex: string): [number, number, number]` and `deltaE(a: string, b: string): number` (OKLab Euclidean × 100, the dataviz validator's scale; `#rrggbb` input); `NAVY_TOKENS` with 24 names ending `'--warn', '--warn-soft'`; palette entries `--doctena-orange-400 #fe9d4a`, `--doctena-orange-400-a14` and `--doctena-blue-550 #2283c2` (Dark blue's `--control-border`).

Measured for this task: Dark blue's five valence hues sit at least 11.5 apart (warn–neg), Trading desk's at least 12.6 (warn–neg); the warn text over its 14% tint is 5.18:1 or more on the desk grounds and 4.96:1 or more on the Navy ones. Navy's `--control-border` was v240's `#0072b0` (3.28:1 on `--surface`, 2.85:1 on `--surface-raised`, 2.43:1 on `--surface-overlay`); this task moves it to `#2283c2`, the same OKLCH hue (−116.7°) and chroma (0.129) as `#0072b0`, lightened by the smallest step that clears 3:1 on all four grounds: **4.58:1 on `--bg`, 4.15:1 on `--surface`, 3.60:1 on `--surface-raised`, 3.07:1 on `--surface-overlay`** (OKLab dE 5.6 from `#0072b0`, 12.0 from the sky-blue accent, so an outline still reads apart from interactive text). Doctena's own `#328ec0` would also clear (3.48:1 on the overlay) but is a larger step from v240's colour. `--control-border` is already in `NAVY_TOKENS`, so the count stays 24.

- [ ] **Step 1: Create the distance helper**

`frontend/src/app/ui/testing/colour-distance.ts`:

```ts
/**
 * OKLab colour distance, the metric of every colour gate in this repo
 * (spec v80 D2; v277 §1.2). Test-only. One formula, shared by the chart
 * series gate (chart-palette.spec.ts) and the valence gate
 * (contrast.spec.ts), and the TypeScript twin of
 * tests/charts/test_chart_theme.py's `delta_e`: both report the dataviz
 * validator's normal-vision dE (OKLab Euclidean x 100), not CIE76.
 */

/** sRGB `#rrggbb` -> OKLab `[L, a, b]`. */
export function oklab(hex: string): [number, number, number] {
  const to = (v: number) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  const r = to(parseInt(hex.slice(1, 3), 16) / 255);
  const g = to(parseInt(hex.slice(3, 5), 16) / 255);
  const b = to(parseInt(hex.slice(5, 7), 16) / 255);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

/** OKLab distance x100, the validator's scale. */
export function deltaE(a: string, b: string): number {
  const [l1, a1, b1] = oklab(a);
  const [l2, a2, b2] = oklab(b);
  return 100 * Math.hypot(l1 - l2, a1 - a2, b1 - b2);
}
```

- [ ] **Step 2: Point `chart-palette.spec.ts` at it, with a known-pair test**

In `frontend/src/app/ui/chart-palette.spec.ts`, delete the local `oklab` and `deltaE` functions and their doc comments (`:5-29`), keep `oklch`, and add below the `resolveToken` import:

```ts
import { deltaE, oklab } from './testing/colour-distance';
```

Inside `describe('the chart series namespace', …)`, first:

```ts
  // The same pair test_chart_theme.py pins: the old pink resistance line was
  // 5.9 from loss in OKLab (15.4 under CIE76) and read as a loss.
  it('measures OKLab distance on the validator scale', () => {
    expect(Math.abs(deltaE('#ec407a', '#ff5470') - 5.9)).toBeLessThan(0.1);
    expect(Math.abs(deltaE('#c97a22', '#ff5470') - 15.6)).toBeLessThan(0.1);
  });
```

- [ ] **Step 3: Write the failing gate and token tests**

In `frontend/src/app/ui/contrast.spec.ts`:

1. Add `import { deltaE } from './testing/colour-distance';` below the `theme-tokens` import.
2. Delete V277-2's `describe('--control-border clears 3:1 (v240, v277)', …)` and its doc comment, and add above the `for (const theme of TOKEN_THEMES)` loop:

```ts
/** v277 §1.2: the five meaning hues, which charts and cues draw side by side. */
const VALENCE = ['--accent', '--warn', '--pos', '--neg', '--info'];
```

3. Inside the loop, in the `v181` describe, change the tint pairs to `[['--pos', '--pos-soft'], ['--neg', '--neg-soft'], ['--warn', '--warn-soft']]` and its comment to `// Red on its tint over --surface-overlay falls below 4.5:1 in both themes; red text there is drawn without the tint (v277 §1.2).`
4. Inside the loop, after the `--text-faint` describe, add:

```ts
  /** v240 §1, v277 §1.2: control outlines are non-text UI (WCAG 1.4.11), on
   *  every ground in both themes (desk 3.03:1 and navy 3.07:1 at worst, on the overlay). */
  describe(`--control-border clears 3:1 (${theme})`, () => {
    for (const bg of SURFACES) {
      it(`--control-border on ${bg} clears 3:1`, () => {
        expect(ratio(tok('--control-border'), tok(bg))).toBeGreaterThanOrEqual(3);
      });
    }
  });

  /** v277 §1.2: the meaning hues never blur into each other, in either theme. */
  describe(`valence hues sit OKLab dE 10 or more apart (${theme})`, () => {
    VALENCE.forEach((a, i) => {
      for (const b of VALENCE.slice(i + 1)) {
        it(`${a} vs ${b}`, () => {
          expect(deltaE(tok(a), tok(b))).toBeGreaterThanOrEqual(10);
        });
      }
    });
  });
```

In `frontend/src/app/ui/tokens.spec.ts`, `describe('v240: the Navy block (doctena night)')`:
- In `NAVY`, the `--control-border` row becomes `['--control-border', '--doctena-blue-550', '#2283c2'],`.
- Append to `NAVY`, after the `--neg-soft` row:

```ts
    ['--warn', '--doctena-orange-400', '#fe9d4a'],
    ['--warn-soft', '--doctena-orange-400-a14', 'rgba(254, 157, 74, 0.14)'],
```

- `SHARED` becomes:

```ts
  const SHARED = [
    '--info', '--info-soft', '--quality-4',
    '--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5', '--chart-6',
    '--scrim-soft', '--shadow-overlay',
  ];
```

- Add `['--quality-2', '--warn'],` as the first `FOLLOWERS` row.
- The describe's doc comment sentence `Every other colour is shared, so a warning, an info chip or a chart series reads the same in both themes.` becomes `A warning takes each theme's own orange (v277 §1.2); every other colour is shared, so an info chip or a chart series reads the same in both themes.`
- In `'states the Navy rule in the _tokens.scss header'` change `/twenty-two tokens/i` to `/twenty-four tokens/i`.

- [ ] **Step 4: Run them to verify they fail**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/contrast.spec.ts --include src/app/ui/chart-palette.spec.ts
```

Expected: FAIL — `re-points exactly NAVY_TOKENS, in that order, and every one of them`, `--warn re-points to --doctena-orange-400, which is #fe9d4a` (`--doctena-orange-400 is not a token`), `--quality-2 follows --warn into Navy`, `--control-border re-points to --doctena-blue-550, which is #2283c2`, `--control-border on --surface-raised clears 3:1` and `… on --surface-overlay …` under `(navy)`, the header test. The valence gate and the known-pair test pass already: they hold today's values.

- [ ] **Step 5: Give Dark blue its own warning**

In `frontend/src/styles/_palette.scss`, after `--doctena-coral-400: #f07a7a;` add:

```scss
  /* v277 §1.2: Dark blue's warning orange, 11.5 OKLab dE from its coral loss
     and 6.11:1 on its overlay */
  --doctena-orange-400: #fe9d4a;
```

and after `--doctena-coral-400-a14: …;` add `  --doctena-orange-400-a14: rgba(254, 157, 74, 0.14);`. After `--doctena-blue-600: #0072b0;` add:

```scss
  /* v277 §1.2: Dark blue's control outline -- blue-600's hue and chroma,
     lightened to 3:1 on all four Navy grounds (4.58, 4.15, 3.60, 3.07) */
  --doctena-blue-550: #2283c2;
```

and in the doctena-blue comment above it change `and blue-600 the control border.` to `(blue-550 is the control border).`

In `frontend/src/styles/_tokens.scss`:
- Navy block: `--control-border: var(--doctena-blue-600);` becomes `--control-border: var(--doctena-blue-550);`.
- Tier-2 `--control-border` comment (V277-2's text): `Navy's doctena blue (3.28:1 on --surface)` → `Navy's lighter doctena blue (3.07:1 on the overlay)`.
- Navy block: after `--neg-soft: var(--doctena-coral-400-a14);` add

```scss
  --warn: var(--doctena-orange-400);
  --warn-soft: var(--doctena-orange-400-a14);
```

- Navy block comment: `twenty-two tokens` → `twenty-four tokens`.
- File header: `twenty-two tokens` → `twenty-four tokens`, and `--neg-soft). Every token on that list` → `--neg-soft), then caution (--warn, --warn-soft; v277 §1.2). Every token on that list`.

In `frontend/src/app/ui/testing/theme-tokens.ts`, the last row of `NAVY_TOKENS` becomes `'--control-border', '--pos', '--neg', '--pos-soft', '--neg-soft', '--warn', '--warn-soft',` and the doc comment gains `then its own caution orange (v277 §1.2).`

- [ ] **Step 6: Regenerate the fixture**

```bash
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
```

Expected: `resolved_tokens.json is current (… tokens)`; the diff of the JSON adds only `doctena-blue-550`, `doctena-orange-400` and `doctena-orange-400-a14` (the bare-`:root` values, and so the Discord `THEME`, do not change).

- [ ] **Step 7: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/tokens.spec.ts --include src/app/ui/contrast.spec.ts --include src/app/ui/chart-palette.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/ui/primitives.spec.ts
python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
```

Expected: all PASS. `test_style_version_is_pinned_to_the_theme_digest` still passes on the V277-2 pin: no new `STYLE_PINS` row.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/testing/colour-distance.ts frontend/src/app/ui/chart-palette.spec.ts
git commit -m "test(v277): one OKLab distance helper for the colour gates (V277-3)"
git add frontend/src/styles/_palette.scss frontend/src/styles/_tokens.scss frontend/src/app/ui/testing/theme-tokens.ts frontend/src/app/ui/contrast.spec.ts frontend/src/app/ui/tokens.spec.ts tests/charts/resolved_tokens.json
git commit -m "feat(v277): Dark blue warns in its own orange and outlines controls at 3:1; contrast and valence-distance gates in both themes (V277-3)"
```

### Task V277-4: PNG roles: price in `text`, disclaimer muted, own trail colour, dash patterns

**Model:** opus — edits the legacy `generate_trade_chart` (radon F, 190) where a careless line grows it past its baseline, and the role split has to hold the distinctness rules on every co-drawn set.

**Files:**
- Modify: `swingbot/core/charts/chart_style.py:105` (`CURRENT_PRICE_COLOR`), `:156-159` (`DISCLAIMER_COLOR`); create `TRAIL_COLOR`, `LEVEL_DASHES`, `level_linestyle` beside them
- Modify: `swingbot/core/charts/trade_chart.py:82-92` (imports), `:187-198` (`_draw_last_price_pill`), `:322-337` (hlines → new helper `_level_hlines`), `:998-1001` (trail line and label)
- Modify: `swingbot/core/charts/decision_chart.py:17-20` (import), `:48-58` (`_draw_main_panel` level lines)
- Modify: `tests/charts/test_chart_theme.py` (`COLOUR_CONSTANTS`, `_PRICE_PANE`, one new test)
- Modify: `tests/charts/test_trade_chart_v2.py`, `tests/charts/test_decision_chart.py`
- Modify (only if the gate reports a gain): `scripts/dev/complexity_baseline.json`

**Interfaces:**
- Consumes: V277-2's `THEME` (desk values, `text-secondary`) and `STYLE_VERSION = "v277"`; no new pin here (index Handoff item 2: `THEME` itself does not change).
- Produces: `chart_style.TRAIL_COLOR = THEME["warn"]`; `chart_style.LEVEL_DASHES: dict[str, str | tuple]` with keys `entry`, `stop`, `target`, `price`; `chart_style.level_linestyle(role: str) -> str | tuple` (`KeyError` on an unknown role); `CURRENT_PRICE_COLOR = THEME["text"]`; `DISCLAIMER_COLOR = THEME["text-muted"]`; private `trade_chart._level_hlines(entry, stop_loss, take_profit, target2, market_price, entry_is_market_price) -> tuple[list[float], dict]`.

Why: an orange line must mean "stop" on every surface (spec §1.2). Today `CURRENT_PRICE_COLOR` is `warn` and drives the price hline, the "Last" label, the last-price pill, the R:R stat chip and the trail line. After this task the first four are ink (`text`), the trail, which is a stop, stays orange through `TRAIL_COLOR`, and the disclaimer is muted. Entry, stop and price lines also differ by dash pattern. mplfinance 0.12.10b0 accepts only named styles in `hlines` (`'-'`, `'--'`, `'-.'`, `':'`; `_utils.py:525`), never a dash tuple, so `LEVEL_DASHES` holds those strings.

Measured: with price in `text` and the trail in `warn` added to the price pane, every co-drawn pair stays at OKLab dE 10 or more (closest: `chart-3`/`info` 11.2, unchanged); `warn` is 12.6 from `neg` and 25.6 from `pos`.

- [ ] **Step 1: Write the failing tests**

In `tests/charts/test_chart_theme.py`, in `COLOUR_CONSTANTS` change `"CURRENT_PRICE_COLOR": "warn",` to `"CURRENT_PRICE_COLOR": "text",` and `"DISCLAIMER_COLOR": "warn",` to `"DISCLAIMER_COLOR": "text-muted",`, and add `"TRAIL_COLOR": "warn",` after `"PATH_COLOR"`. Change `_PRICE_PANE` to:

```python
_PRICE_PANE = ("ENTRY_COLOR", "CURRENT_PRICE_COLOR", "TARGET2_COLOR", "KC_COLOR",
               "VOLUME_PROFILE_COLOR", "PATH_COLOR", "TRAIL_COLOR")
```

and add after `test_the_entry_line_is_the_app_accent`:

```python
def test_orange_means_stop_and_levels_differ_by_dash():
    """v277 §1.2: price is ink, the trail (a stop) keeps the warning orange,
    and entry, stop and price lines differ by dash pattern, not only colour."""
    assert cs.CURRENT_PRICE_COLOR == cs.THEME["text"] != cs.TRAIL_COLOR
    assert set(cs.LEVEL_DASHES) == {"entry", "stop", "target", "price"}
    assert len({cs.level_linestyle(role) for role in ("entry", "stop", "price")}) == 3
    # mplfinance's hlines accept named styles only (never a dash tuple)
    assert set(cs.LEVEL_DASHES.values()) <= {"-", "--", "-.", ":"}
    with pytest.raises(KeyError):
        cs.level_linestyle("trail")
```

In `tests/charts/test_trade_chart_v2.py`, replace `test_partial_plan_renders_trail_and_banked_annotation` with a shared helper, that test, and three new ones:

```python
def _partial_plan_chart(tmp_path):
    from swingbot.core.planning.plan_engine import PlanStatus, record_transition
    df = make_ohlcv([100 + i * 0.3 for i in range(120)])
    plan = _plan(entry_price=100.0, stop_loss=95.0, tp1=110.0,
                working_stop=112.0, runner_high_close=float(df["Close"].max()))
    record_transition(plan, PlanStatus.ACTIVE, at="t")
    record_transition(plan, PlanStatus.PARTIAL, at="t")
    return generate_trade_chart("AAPL", df, entry=100.0, stop_loss=95.0,
                                take_profit=110.0, direction="bullish",
                                strategy="Fibonacci", horizon_label="4-Week Swing",
                                out_dir=str(tmp_path), plan_v2=plan)


def test_partial_plan_renders_trail_and_banked_annotation(tmp_path):
    path = _partial_plan_chart(tmp_path)
    assert path
    assert_rendered(path)


def test_trail_is_drawn_in_the_warning_colour(tmp_path, monkeypatch):
    """v277 §1.2: the trail is a stop, so it keeps orange; price does not."""
    import matplotlib.axes
    from swingbot.core.charts.chart_style import TRAIL_COLOR
    seen = []
    real = matplotlib.axes.Axes.text

    def spy(self, x, y, s, *args, **kwargs):
        seen.append((s, kwargs.get("color")))
        return real(self, x, y, s, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "text", spy)
    _partial_plan_chart(tmp_path)
    assert (" trail", TRAIL_COLOR) in seen


def test_level_lines_carry_their_role_dash(tmp_path, monkeypatch):
    from swingbot.core.charts import trade_chart as tc
    from swingbot.core.charts.chart_style import (
        CURRENT_PRICE_COLOR, ENTRY_COLOR, STOP_COLOR, level_linestyle)
    seen = {}
    real = tc.mpf.plot

    def spy(*args, **kwargs):
        seen.update(kwargs.get("hlines") or {})
        return real(*args, **kwargs)

    monkeypatch.setattr(tc.mpf, "plot", spy)
    df = make_ohlcv([100 + i * 0.2 for i in range(120)])
    generate_trade_chart("AAPL", df, entry=102.5, stop_loss=98.0, take_profit=103.5,
                         direction="bullish", strategy="Fibonacci",
                         horizon_label="4-Week Swing", out_dir=str(tmp_path),
                         market_price=float(df["Close"].iloc[-1]))
    styles = dict(zip(seen["colors"], seen["linestyle"]))
    assert styles[ENTRY_COLOR] == level_linestyle("entry")
    assert styles[STOP_COLOR] == level_linestyle("stop")
    assert styles[CURRENT_PRICE_COLOR] == level_linestyle("price")


@pytest.mark.parametrize("target2, at_market, roles", [
    (None, True, ["entry", "stop", "target"]),
    (104.0, False, ["entry", "stop", "target", "target", "price"]),
])
def test_level_hlines_lists_each_level_once_with_its_dash(target2, at_market, roles):
    from swingbot.core.charts.chart_style import level_linestyle
    from swingbot.core.charts.trade_chart import _level_hlines
    prices, cfg = _level_hlines(100.0, 95.0, 103.0, target2, 101.0, at_market)
    assert prices == cfg["hlines"] and len(prices) == len(roles)
    assert cfg["linestyle"] == [level_linestyle(role) for role in roles]
    assert (cfg["linewidths"], cfg["alpha"]) == (1.4, 0.9)
```

In `tests/charts/test_decision_chart.py`, add after `test_skeleton_renders_with_empty_context`:

```python
def test_level_lines_differ_by_dash_pattern(tmp_path, daily_df, monkeypatch):
    """v277 §1.2: entry, stop and target lines carry their role's dash."""
    import matplotlib.axes
    from swingbot.core.charts.chart_style import level_linestyle
    from swingbot.core.charts.decision_chart import render_decision_chart
    seen = {}
    real = matplotlib.axes.Axes.axhline

    def spy(self, y=0, *args, **kwargs):
        seen[round(float(y), 4)] = kwargs.get("ls", kwargs.get("linestyle"))
        return real(self, y, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "axhline", spy)
    render_decision_chart("TEST", daily_df, FakePlan(), {}, str(tmp_path))
    assert seen[108.0] == level_linestyle("entry")
    assert seen[104.0] == level_linestyle("stop")
    assert seen[111.0] == seen[114.0] == level_linestyle("target")
```

- [ ] **Step 2: Run them to verify they fail**

```bash
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
python scripts/dev/testrun.py file tests/charts/test_trade_chart_v2.py
python scripts/dev/testrun.py file tests/charts/test_decision_chart.py
```

Expected: FAIL — `test_each_colour_constant_is_its_token[CURRENT_PRICE_COLOR-text]`, `AttributeError: … has no attribute 'TRAIL_COLOR'` / `'LEVEL_DASHES'`, `ImportError: cannot import name '_level_hlines'`, `cannot import name 'level_linestyle'`.

- [ ] **Step 3: Add the roles and dashes to `chart_style.py`**

Replace `CURRENT_PRICE_COLOR = THEME["warn"]  # …` (`:105`) with:

```python
# v277 §1.2: where price IS, in ink. Orange means a stop on every surface, so
# the price line, its "Last" label, the last-price pill and the R:R chip read
# THEME["text"]; the trail below, which is a stop, keeps the warning colour.
CURRENT_PRICE_COLOR = THEME["text"]
TRAIL_COLOR = THEME["warn"]

# v277 §1.2: entry, stop and price lines differ by dash pattern as well as by
# colour and text label, so a level reads without colour. Values are the
# named styles mplfinance's hlines accept (never a dash tuple there).
LEVEL_DASHES: dict[str, str | tuple] = {
    "entry": "-.",
    "stop": "--",
    "target": "--",
    "price": ":",
}


def level_linestyle(role: str) -> str | tuple:
    """The dash pattern of one level line; KeyError on an unknown role."""
    return LEVEL_DASHES[role]
```

Replace the disclaimer comment and constant (`:156-159`) with:

```python
# The fine print's colour on a trade chart: muted ink (v277 §1.2). It was the
# caution colour, which now means only a state that changes what to do.
DISCLAIMER_COLOR = THEME["text-muted"]
```

- [ ] **Step 4: Draw the trade chart's levels through a helper**

In `swingbot/core/charts/trade_chart.py`, add `TRAIL_COLOR` and `level_linestyle` to the `from .chart_style import (…)` list (alphabetical places: `TRAIL_COLOR` after `TEXT_COLOR`, `level_linestyle` after `_label_bbox`). Add this function directly above `def generate_trade_chart(`:

```python
def _level_hlines(entry, stop_loss, take_profit, target2, market_price, entry_is_market_price):
    """The plan's horizontal level lines for mplfinance: (prices, hlines config).

    v277 §1.2: each line's dash comes from its role (chart_style.level_linestyle),
    so entry, stop and price differ without colour. The price line is drawn only
    when price is away from entry; at entry the two collapse into one line."""
    levels = [(entry, ENTRY_COLOR, "entry"), (stop_loss, STOP_COLOR, "stop"),
              (take_profit, TARGET_COLOR, "target")]
    if target2 is not None:
        levels.append((target2, TARGET2_COLOR, "target"))
    if not entry_is_market_price:
        levels.append((market_price, CURRENT_PRICE_COLOR, "price"))
    prices = [price for price, _, _ in levels]
    cfg = dict(hlines=prices, colors=[color for _, color, _ in levels],
               linestyle=[level_linestyle(role) for _, _, role in levels],
               linewidths=1.4, alpha=0.9)
    return prices, cfg
```

Replace the block from `hlines_prices = [entry, stop_loss, take_profit]` through the closing `)` of `hlines_cfg = dict(…)` (`:322-337`) with:

```python
    hlines_prices, hlines_cfg = _level_hlines(entry, stop_loss, take_profit, target2,
                                              market_price, entry_is_market_price)
```

`hlines_prices` keeps its later reader (`all_prices = … + hlines_prices + …`, `:716`). In the trail block (`:998-1001`), the two `color=CURRENT_PRICE_COLOR` arguments of `ax.plot(trail_xs, …)` and `ax.text(…, " trail", …)` become `color=TRAIL_COLOR`; the trail keeps its `linestyle=":"`. In `_draw_last_price_pill` (`:187-198`), `linestyle=(0, (4, 3))` becomes `linestyle=level_linestyle("price")` and the docstring's "dashed horizontal ray" becomes "dotted horizontal ray". Nothing else in `generate_trade_chart` changes: the "Last" label (`:889`) and the R:R chip (`:413`) already read `CURRENT_PRICE_COLOR`, now ink.

- [ ] **Step 5: Dash the decision chart's levels by role**

In `swingbot/core/charts/decision_chart.py`, add `level_linestyle` to the `chart_style` import, and in `_draw_main_panel` replace the `levels` list, the `tp2` append and the drawing loop (`:48-58`) with:

```python
    levels = [(plan.trigger_price or plan.entry_price, ENTRY_COLOR, "entry", "entry"),
              (plan.stop_loss, STOP_COLOR, "stop", "stop"),
              (plan.tp1, TARGET_COLOR, "TP1", "target")]
    if getattr(plan, "tp2", None):
        levels.append((plan.tp2, TARGET_COLOR, "TP2", "target"))
    price_labels = []  # (price, color, text) -- spread via _spread_labels once every
                        # right-edge label (entry/stop/TP + AVWAP) is known, so labels
                        # sitting at nearly the same price don't render on top of each other
    for price, color, label, role in levels:
        if price:
            ax.axhline(price, color=color, lw=1.1, ls=level_linestyle(role), alpha=0.9)
            price_labels.append((price, color, f"{label} {price:.2f}"))
```

No branch is added: `_draw_main_panel` stays at its baseline (28).

- [ ] **Step 6: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/charts/test_chart_theme.py
python scripts/dev/testrun.py file tests/charts/test_trade_chart_v2.py
python scripts/dev/testrun.py file tests/charts/test_decision_chart.py
python scripts/dev/testrun.py file tests/charts/test_chart_cache.py
python scripts/dev/complexity_gate.py
```

Expected: all PASS; the gate exits 0. `generate_trade_chart` loses the two `if`s that moved into `_level_hlines` (190 → 188). If the gate reports that gain, lock it in with `python scripts/dev/complexity_gate.py --update` (it only shrinks) and commit `scripts/dev/complexity_baseline.json` with the code. `test_style_version_is_pinned_to_the_theme_digest` passes on V277-2's pin.

- [ ] **Step 7: Render one chart and look at it**

```bash
python -c "import tempfile; from tests.charts.test_trade_chart_v2 import _partial_plan_chart; from pathlib import Path; print(_partial_plan_chart(Path(tempfile.mkdtemp())))"
```

Open the printed PNG with the Read tool. Expected: the entry line dash-dot in amber, the stop dashed red, the target dashed green, the trail dotted orange with its " trail" label, the last-price ray dotted and its pill light grey with dark figures, the disclaimer muted grey. Describe what you see in the task report.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/charts/chart_style.py swingbot/core/charts/trade_chart.py swingbot/core/charts/decision_chart.py tests/charts/test_chart_theme.py tests/charts/test_trade_chart_v2.py tests/charts/test_decision_chart.py
git add scripts/dev/complexity_baseline.json   # only if Step 6 updated it
git commit -m "feat(v277): Discord PNG price in ink, trail keeps orange, level lines differ by dash (V277-4)"
```
