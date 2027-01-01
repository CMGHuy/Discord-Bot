# v277 — Trading desk, release 1, part 2: the `desk` theme, cold load, tooling

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§1.1 Themes, Testing and acceptance)
**Index:** [2026-12-16-v277-trading-desk-1-look_0-index.md](2026-12-16-v277-trading-desk-1-look_0-index.md) — Global Constraints, Parallelisation, task ledger and Handoff bind every task here.

Tasks V277-5..V277-7. Line numbers are of `main` at `d94391c1d`; V277-2 and V277-3 edit some of the same files first, so **re-find every line by its quoted text**, never by number alone.

What this part settles that the index did not spell out:

- **The theme value is `desk`.** `ThemeService` writes `data-theme="desk"` and stores `desk` on a user's choice. A stored
  `graphite` (the retired Black), a missing or junk value and a throwing storage all read as `desk`, and none is
  rewritten until the user chooses. Only the exact string `navy` is Dark blue.
- **The chart fallback flips direction.** `themedToken` used to fall back to Dark blue when the bare `:root` lacked a
  token. The bare `:root` is now Trading desk and the default, so only Dark blue can lack a token the other theme has:
  the fallback reads the desk value under Dark blue and returns empty everywhere else.
- **Labels.** The profile-menu Theme row reads `Trading desk | Dark blue`, the default first; the palette item's sub
  reads `Trading desk or Dark blue`; the bar toggle keeps `Dark blue theme` and `aria-pressed = theme === 'navy'`.
- **Cold load mirrors `readTheme`.** The pre-paint script defaults to `desk` and injects a scoped ground for Dark
  blue only; every default copy (meta, inline ground, manifest pair) is `#0b0c0e`.
- **A guard keeps the old value out.** V277-6 adds a `primitives.spec.ts` test that no non-spec source under
  `frontend/src` names `'graphite'` as a value or `data-theme="graphite"`.
- **Tooling speaks `desk`/`navy`** (V277-7). Until V277-5 is merged, `--theme desk` cannot apply (the old
  `readTheme` reads `desk` as Navy), so no audit or capture runs between V277-7 and V277-5; V277-17 runs them after
  both.

---

# Phase 3 — The `desk` theme

### Task V277-5: `Theme = 'desk' | 'navy'`, desk default, labels, every theme spec

**Model:** sonnet — one rename threaded through a service, two shell controls and eight specs, every edit given here.

**Files:**
- Modify: `frontend/src/app/ui/theme.service.ts` (header, `Theme`, `readTheme`, `toggle`)
- Modify: `frontend/src/app/shell/profile-menu.ts` (`THEME_OPTIONS`, `theme` input default, `onTheme`, class doc comment)
- Modify (comments only): `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.html`
- Modify (specs): `frontend/src/app/ui/theme.service.spec.ts`, `frontend/src/app/shell/profile-menu.spec.ts`, `frontend/src/app/shell/shell.spec.ts`, `frontend/src/app/shell/palette/command-palette.spec.ts`, `frontend/src/app/ui/chart/time-series.spec.ts`, `frontend/src/app/ui/chart/trade-chart.spec.ts`, `frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts`, `frontend/src/app/ui/chart/plan-lines.spec.ts` (one title), `frontend/src/app/ui/chart/primitives/legend-primitive.spec.ts` (one fixture name)

**Interfaces:**
- Consumes: V277-2's desk values on the bare `:root` (`resolveToken('--bg')` is `#0b0c0e`, the jsdom fixture follows).
- Produces: `export type Theme = 'desk' | 'navy'`; `readTheme(storage: ThemeStorage): Theme` (`=== 'navy' ? 'navy' : 'desk'`, throw → `'desk'`); `ThemeService.toggle()` desk ↔ navy; `data-theme="desk"` written for Trading desk. V277-5b renames `TokenTheme` and the chart fallback; V277-6 mirrors `readTheme` in `index.html`.

The split from V277-5b follows the compiler: `Theme` losing `'graphite'` breaks `theme.service.spec.ts` and the `flip()` helpers of `trade-chart.spec.ts` and `equity-candles.spec.ts`, so they move here; `TokenTheme` is a separate type and moves with its readers in V277-5b. Every spec is green after each of the two tasks.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/theme.service.spec.ts`, keep the imports, `MapStorage`, `refusing`, `serviceWith`, `beforeEach`/`afterEach` (their comment's `the flat Graphite fixture` → `the flat Trading desk fixture`) and the last describe, `the app boots the theme service`. Replace the three describes `readTheme (v225, v240: Navy is the default)`, `ThemeService (v225, v240)` and `the default storage is localStorage, guarded` with:

```ts
describe('readTheme (v225, v277: Trading desk is the default)', () => {
  it('defaults to desk when nothing is stored', () => {
    expect(readTheme(new MapStorage())).toBe('desk');
  });

  it('restores a stored navy choice', () => {
    const storage = new MapStorage();
    storage.set(THEME_PREF_KEY, 'navy');
    expect(readTheme(storage)).toBe('navy');
  });

  // 'graphite' is the retired Black (v195-v276): those browsers move to Trading desk.
  it.each(['desk', 'graphite', 'NAVY', 'navy ', ' navy', '', 'black', 'dark', '{"theme":"navy"}'])('reads %j as desk', (value) => {
    const storage = new MapStorage();
    storage.set(THEME_PREF_KEY, value);
    expect(readTheme(storage)).toBe('desk');
  });

  it('falls back to desk when the storage throws', () => {
    expect(readTheme(refusing)).toBe('desk');
  });

  it('stores under the per-browser key ui.theme', () => {
    expect(THEME_PREF_KEY).toBe('ui.theme');
  });
});

describe('ThemeService (v225, v277)', () => {
  it('writes data-theme="desk" at construction when nothing is stored, and paints the meta in the desk --bg', () => {
    serviceWith(new MapStorage());
    expect(attribute()).toBe('desk');
    expect(meta.content).toBe(resolveToken('--bg'));
  });

  it('restores a stored navy choice onto <html> and the theme-color meta', () => {
    const storage = new MapStorage();
    storage.set(THEME_PREF_KEY, 'navy');
    const service = serviceWith(storage);
    expect([service.theme(), attribute()]).toEqual(['navy', 'navy']);
    expect(meta.content).toBe(resolveTokenIn('navy', '--bg'));
  });

  it('set() moves the signal, the attribute, the stored key and the meta together', () => {
    const storage = new MapStorage();
    const service = serviceWith(storage);
    service.set('navy');
    expect([service.theme(), attribute(), storage.map.get(THEME_PREF_KEY)]).toEqual(['navy', 'navy', 'navy']);
    expect(meta.content).toBe(resolveTokenIn('navy', '--bg'));
    service.set('desk');
    expect([service.theme(), attribute(), storage.map.get(THEME_PREF_KEY)]).toEqual(['desk', 'desk', 'desk']);
    expect(meta.content).toBe(resolveToken('--bg'));
  });

  it('toggle() flips between the two themes, starting from Trading desk', () => {
    const service = serviceWith(new MapStorage());
    service.toggle();
    expect(service.theme()).toBe('navy');
    service.toggle();
    expect(service.theme()).toBe('desk');
  });

  it.each(['graphite', 'GRAPHITE'])('does not rewrite a stored %j until the user chooses', (value) => {
    const storage = new MapStorage();
    storage.set(THEME_PREF_KEY, value);
    const service = serviceWith(storage);
    expect([service.theme(), attribute()]).toEqual(['desk', 'desk']);
    expect(storage.map.get(THEME_PREF_KEY)).toBe(value);
  });

  it('starts desk, and still switches for the page life, when storage refuses both calls', () => {
    const service = serviceWith(refusing);
    expect(service.theme()).toBe('desk');
    expect(() => service.set('navy')).not.toThrow();
    expect([service.theme(), attribute()]).toEqual(['navy', 'navy']);
  });

  it('switches without a theme-color meta in the document', () => {
    meta.remove();
    const service = serviceWith(new MapStorage());
    expect(() => service.set('navy')).not.toThrow();
    expect(attribute()).toBe('navy');
  });
});

describe('the default storage is localStorage, guarded', () => {
  it('reads and writes ui.theme through localStorage', () => {
    localStorage.setItem(THEME_PREF_KEY, 'navy');
    const service = serviceWith();
    expect(service.theme()).toBe('navy');
    service.set('desk');
    expect(localStorage.getItem(THEME_PREF_KEY)).toBe('desk');
  });

  it('falls back to desk and keeps working when localStorage throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new DOMException('denied', 'SecurityError'); });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('full', 'QuotaExceededError'); });
    const service = serviceWith();
    expect(service.theme()).toBe('desk');
    service.set('navy');
    expect(attribute()).toBe('navy');
  });
});
```

In `frontend/src/app/shell/profile-menu.spec.ts`, `describe('Theme control (v225)')`, replace the four tests that name a theme:

```ts
    it('offers Trading desk and Dark blue under the label "Theme", the default first', () => {
      openMenu();
      expect(control()!.querySelector('[role=group]')!.getAttribute('aria-label')).toBe('Theme');
      expect(el.querySelector('.theme-row .menu-label')!.textContent!.trim()).toBe('Theme');
      expect(segments().map((b) => b.textContent!.trim())).toEqual(['Trading desk', 'Dark blue']);
    });
```

```ts
    it('defaults to Trading desk and marks the theme it is given', () => {
      openMenu();
      expect(pressed()).toBe('Trading desk');
      fixture.componentRef.setInput('theme', 'navy');
      fixture.detectChanges();
      expect(pressed()).toBe('Dark blue');
    });

    it('emits the chosen theme and keeps the menu open', () => {
      const chosen: string[] = [];
      fixture.componentInstance.themeChanged.subscribe((theme) => chosen.push(theme));
      openMenu();
      segments()[1].click();
      fixture.detectChanges();
      segments()[0].click();
      fixture.detectChanges();
      expect(chosen).toEqual(['navy', 'desk']);
      expect(menu()).not.toBeNull();
    });

    it('reads anything but navy as desk: the segmented control hands back a string', () => {
      const chosen: string[] = [];
      fixture.componentInstance.themeChanged.subscribe((theme) => chosen.push(theme));
      for (const value of ['navy', 'NAVY', 'navy ', '', 'dark', 'graphite', 'desk']) fixture.componentInstance['onTheme'](value);
      expect(chosen).toEqual(['navy', 'desk', 'desk', 'desk', 'desk', 'desk', 'desk']);
    });
```

- [ ] **Step 2: Run them to verify they fail**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/theme.service.spec.ts --include src/app/shell/profile-menu.spec.ts
```

Expected: FAIL — a type error on `'desk'` (not assignable to `Theme`), or, if the build passes, `defaults to desk when nothing is stored` and `offers Trading desk and Dark blue …`.

- [ ] **Step 3: Rename the theme in the service**

In `frontend/src/app/ui/theme.service.ts`, replace the header comment, `Theme` and `readTheme` (the imports, `THEME_PREF_KEY`, `ThemeStorage`, `localStorageTheme` and `THEME_STORAGE` between them stay as they are):

```ts
/**
 * The two looks of the admin UI: Trading desk (the bare :root) and Dark blue
 * (Navy), specs v225 and v277. _tokens.scss owns what `data-theme="navy"`
 * means; this file only decides which one is on, and writes
 * `data-theme="desk"` for Trading desk.
 *
 * It is a per-BROWSER preference kept in localStorage, not `PreferencesStore`:
 * the partner chose per browser, and index.html's pre-paint script must read it
 * before the bundle parses (`PreferencesStore` loads over HTTP after the shell
 * boots). The plan v21 rule "shell preferences go through PreferencesStore" is
 * about account-level settings and does not cover this one.
 *
 * Trading desk is the default since v277 (spec
 * 2026-12-16-v277-trading-desk-design-system-design.md §1.1): only the exact
 * stored string `navy` is Dark blue. A stored `graphite` (the retired Black),
 * a missing, junk or unreadable value is Trading desk, and no stored value is
 * rewritten until the user chooses. index.html's pre-paint script applies the
 * same rule.
 */
export type Theme = 'desk' | 'navy';
```

```ts
/** Dark blue only for the exact stored string `navy`; everything else, a throwing storage included, is Trading desk (v277). */
export function readTheme(storage: ThemeStorage): Theme {
  try { return storage.get(THEME_PREF_KEY) === 'navy' ? 'navy' : 'desk'; } catch { return 'desk'; }
}
```

```ts
  toggle(): void {
    this.set(this.current() === 'navy' ? 'desk' : 'navy');
  }
```

- [ ] **Step 4: Labels and comments**

`frontend/src/app/shell/profile-menu.ts`:

```ts
/** The two grounds, in the order the control shows them: Trading desk first,
 *  since it is the default (spec v277 §1.1). The stored values are
 *  `desk` | `navy`; the labels are what a user reads. */
const THEME_OPTIONS: SegmentOption[] = [
  { value: 'desk', label: 'Trading desk' },
  { value: 'navy', label: 'Dark blue' },
];
```

```ts
  /** The current ground, owned by the shell's ThemeService (spec v225); Trading desk by default (v277). */
  readonly theme = input<Theme>('desk');
```

```ts
  /** Validated, not trusted: anything but exactly 'navy' is the default, Trading desk (v277). */
  protected onTheme(value: string): void {
    this.themeChanged.emit(value === 'navy' ? 'navy' : 'desk');
  }
```

and in the class doc comment `Theme (spec v225) sits under Density: Black (Graphite) or Dark blue (Navy),` → `Theme (specs v225, v277) sits under Density: Trading desk or Dark blue (Navy),`.

`frontend/src/app/shell/shell.ts`: `/** Black or Dark blue for this browser (spec v225): the bar button and the` → `/** Trading desk or Dark blue for this browser (specs v225, v277): the bar button and the`. `frontend/src/app/shell/shell.html`: `<!-- v225: Black / Dark blue, tablet and desktop only;` → `<!-- v225, v277: Trading desk / Dark blue, tablet and desktop only;`.

- [ ] **Step 5: Rewrite the other theme users**

`frontend/src/app/shell/shell.spec.ts`, the bar describe: replace `'toggles Dark blue from the bar: …'` and the `it.each` after it with:

```ts
  it('toggles Dark blue from the bar: aria-pressed, data-theme and ui.theme move together', async () => {
    const { fixture, el } = await mount();
    const button = themeButton(el);
    expect(button.getAttribute('aria-label')).toBe('Dark blue theme');
    // v277: Trading desk is the default, so the bar starts unpressed.
    expect(button.getAttribute('aria-pressed')).toBe('false');
    expect(html.dataset['theme']).toBe('desk');

    button.click();
    await settle(fixture);
    expect(button.getAttribute('aria-pressed')).toBe('true');
    expect(html.dataset['theme']).toBe('navy');
    expect(stored.get('ui.theme')).toBe('navy');
    expect(button.getAttribute('aria-label')).toBe('Dark blue theme');

    button.click();
    await settle(fixture);
    expect(button.getAttribute('aria-pressed')).toBe('false');
    expect(html.dataset['theme']).toBe('desk');
    expect(stored.get('ui.theme')).toBe('desk');
  });

  it.each([
    { case: 'pressed when this browser stored Dark blue', theme: 'navy', pressed: 'true', applied: 'navy' },
    { case: 'unpressed when this browser stored Trading desk', theme: 'desk', pressed: 'false', applied: 'desk' },
    { case: 'unpressed on Trading desk when this browser stored the retired Black', theme: 'graphite', pressed: 'false', applied: 'desk' },
  ])('starts $case', async ({ theme, pressed, applied }) => {
    stored.set('ui.theme', theme);
    const { el } = await mount();
    expect(themeButton(el).getAttribute('aria-pressed')).toBe(pressed);
    expect(html.dataset['theme']).toBe(applied);
    expect(stored.get('ui.theme')).toBe(theme);
  });
```

In `describe('v225: one theme across the bar button and the profile menu')` the `segment` helper's parameter becomes `label: 'Trading desk' | 'Dark blue'`. In its three tests:
- `'writes ui.theme and data-theme from the menu row, …'`: the first expectation `toBe('desk')`; click `segment(el, 'Dark blue')`; then `data-theme` and `ui.theme` `toBe('navy')`, `pressedSegment(el)` `toBe('Dark blue')`, the bar's `aria-pressed` `toBe('true')`.
- `'moves the pressed segment when the bar button is clicked, …'`: first `pressedSegment(el)` `toBe('Trading desk')`; after the bar click `data-theme` `toBe('navy')` and `pressedSegment(el)` `toBe('Dark blue')`; click `segment(el, 'Trading desk')`; then the bar's `aria-pressed` `toBe('false')` and `ui.theme` `toBe('desk')`.
- `'keeps the Theme row on a phone, …'`: click `segment(el, 'Dark blue')`; `data-theme` and `ui.theme` `toBe('navy')`.

`frontend/src/app/shell/palette/command-palette.spec.ts`, `'switches the theme in place, without navigating, and back again'`: the comment becomes `// v277: Trading desk is the default, so the first switch goes to Dark blue.`; the first pair of expectations (attribute and `stored.get('ui.theme')`) `toBe('navy')`; the pair after `type(fixture, el, 'switch')` `toBe('desk')`.

The chart specs take one mechanical rename. Save this as `<scratchpad>/v277_5_rename.py` and run `python <scratchpad>/v277_5_rename.py` from the worktree root; it stops when a string is not found exactly as often as listed:

```python
from pathlib import Path

B = "frontend/src/app/"
STORE = ("get: () => 'graphite', set: () => {} }", "get: () => 'desk', set: () => {} }")
START = ("Start in Black: Navy is the default since v240, and these specs flip to Navy.",
         "Start in Trading desk, the default since v277; these specs flip to Navy.")
FIXTURE = ("against the flat Graphite fixture", "against the flat Trading desk fixture")
FLIP = ("theme: 'graphite' | 'navy'", "theme: 'desk' | 'navy'")
BACK = ("await flip(fixture, 'graphite');", "await flip(fixture, 'desk');")
EDITS = {
    "ui/chart/time-series.spec.ts": [
        ("// Black first: Navy is the default since v240, and V246-13b's theme test flips to Navy.",
         "// Trading desk first, the default since v277; V246-13b's theme test flips to Navy.", 1),
        (*STORE, 4), ("attribute flips still answers Graphite", "attribute flips still answers Trading desk", 1)],
    "ui/chart/trade-chart.spec.ts": [
        (*START, 2), (*STORE, 5), (*FIXTURE, 1), (*FLIP, 1), (*BACK, 1), ("graphiteSurface", "deskSurface", 3),
        ("returns to the Graphite ground when flipped back", "returns to the Trading desk ground when flipped back", 1)],
    "workspaces/dashboard/panels/equity-candles.spec.ts": [
        (*START, 1), (*STORE, 1), (*FIXTURE, 1), (*FLIP, 1), (*BACK, 1), ("graphiteFaint", "deskFaint", 3),
        ("returns to the Graphite inks when flipped back", "returns to the Trading desk inks when flipped back", 1)],
    "ui/chart/plan-lines.spec.ts": [
        ("from the Graphite tokens through chartPalette()", "from the bare :root tokens through chartPalette()", 1)],
    "ui/chart/primitives/legend-primitive.spec.ts": [("GRAPHITE", "DARK", 4)],
}
for name, edits in EDITS.items():
    path = Path(B + name)
    text = path.read_text(encoding="utf-8")
    for old, new, count in edits:
        assert text.count(old) == count, (name, old, text.count(old))
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")
print("renamed")
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/theme.service.spec.ts --include src/app/shell/profile-menu.spec.ts --include src/app/shell/palette/command-palette.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/chart/time-series.spec.ts --include src/app/ui/chart/trade-chart.spec.ts --include src/app/ui/chart/plan-lines.spec.ts --include src/app/ui/chart/primitives/legend-primitive.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/tokens.spec.ts
```

Expected: all PASS; `chart-theme.spec.ts` and `tokens.spec.ts` still pass unchanged (their `'graphite'` is `TokenTheme`'s, V277-5b's). A 60 s "Timeout waiting for worker" is a load flake: re-run.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/theme.service.ts frontend/src/app/shell/profile-menu.ts frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.html frontend/src/app/ui/theme.service.spec.ts frontend/src/app/shell/profile-menu.spec.ts frontend/src/app/shell/shell.spec.ts frontend/src/app/shell/palette/command-palette.spec.ts frontend/src/app/ui/chart/time-series.spec.ts frontend/src/app/ui/chart/trade-chart.spec.ts frontend/src/app/ui/chart/plan-lines.spec.ts frontend/src/app/ui/chart/primitives/legend-primitive.spec.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts
git commit -m "feat(v277): Trading desk is the default theme, stored as desk; Dark blue only for navy (V277-5)"
```

One commit: `Theme` loses `'graphite'`, so a spec still passing it no longer compiles.

### Task V277-5b: `TokenTheme = 'desk' | 'navy'`, the chart fallback reads Trading desk

**Model:** sonnet — a test-helper rename, the palette label and a small fallback inversion with its edge cases, all given here.

**Files:**
- Modify: `frontend/src/app/ui/testing/theme-tokens.ts` (`TokenTheme`, `TOKEN_THEMES`, `resolveTokenIn`, doc comment)
- Modify: `frontend/src/app/ui/chart/chart-theme.ts` (`themedToken`, `navyValue` → `deskValue`, one line comment)
- Modify: `frontend/src/app/shell/palette/palette-items.ts` (`PREFERENCE_ITEMS` theme row's `sub`)
- Modify (comments only): `frontend/src/styles/_tokens.scss` header
- Modify (specs): `frontend/src/app/shell/palette/palette-items.spec.ts`, `frontend/src/app/ui/chart/chart-theme.spec.ts`, `frontend/src/app/ui/tokens.spec.ts`, `frontend/src/app/ui/contrast.spec.ts` (two comments)

**Interfaces:**
- Consumes: V277-5's `Theme = 'desk' | 'navy'` and `data-theme="desk"`; V277-2's `_tokens.scss` header text `its theme name in code is still "graphite"`; V277-3's `contrast.spec.ts`, whose code loops over `TOKEN_THEMES` with no `'graphite'` key (its titles read `(desk)` after this task).
- Produces: `export type TokenTheme = 'desk' | 'navy'`; `TOKEN_THEMES = ['desk', 'navy']`; `resolveTokenIn('desk', name)` (= `resolveToken(name)`); `themedToken(name)` falls back to the desk value under `data-theme="navy"` only. V277-14 edits `chart-theme.ts` after this task.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/shell/palette/palette-items.spec.ts`: `sub: 'Black or Dark blue'` → `sub: 'Trading desk or Dark blue'`; replace the search test with this one (not `desk` alone: the Density item's sub says "desktop"):

```ts
  it('finds the theme switch by "theme", "switch", "dark blue", "trading desk" and "trading"', () => {
    for (const query of ['theme', 'switch', 'dark blue', 'trading desk', 'trading']) {
      expect(rankPaletteItems(query, PREFERENCE_ITEMS).map((item) => item.label), query).toEqual(['Switch theme']);
    }
  });
```

In `frontend/src/app/ui/chart/chart-theme.spec.ts`, change the section banner's `SVG tokens, Navy fallback` to `SVG tokens, desk fallback`, and replace `describe('themedToken: the Navy fallback (v246 edge states)', …)` up to (not including) its last test, `'reads every palette entry through it'`, with the block below; keep that last test and the closing `});`:

```ts
describe('themedToken: the Trading desk fallback (v246 edge states, v277)', () => {
  afterEach(() => vi.restoreAllMocks());

  /** Sets data-theme (null removes it) for one test; returns the undo. */
  function rootTheme(theme: string | null): () => void {
    const root = document.documentElement;
    const previous = root.getAttribute('data-theme');
    if (theme === null) root.removeAttribute('data-theme');
    else root.setAttribute('data-theme', theme);
    return () => {
      if (previous === null) root.removeAttribute('data-theme');
      else root.setAttribute('data-theme', previous);
    };
  }

  it('returns a resolving token as is, without a warning', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    expect(themedToken('--accent')).toBe(resolveToken('--accent'));
    expect(warn).not.toHaveBeenCalled();
  });

  it('falls back to the Trading desk value for a token Dark blue lacks, and warns once', () => {
    const desk = resolveToken('--surface');
    const style = document.createElement('style');
    style.textContent = `:root:not([data-theme="navy"]){--v277-desk-only:${desk}}`;
    document.head.appendChild(style);
    const undo = rootTheme('navy');
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    try {
      expect(themedToken('--v277-desk-only')).toBe(desk);
      expect(themedToken('--v277-desk-only')).toBe(desk);
      expect(warn).toHaveBeenCalledTimes(1);
      expect(String(warn.mock.calls[0][0])).toContain('--v277-desk-only');
      expect(document.documentElement.getAttribute('data-theme')).toBe('navy');
    } finally {
      style.remove();
      undo();
    }
  });

  it.each([
    { theme: null, name: '--v277-nowhere-bare' },
    { theme: 'desk', name: '--v277-nowhere-desk' },
    { theme: 'navy', name: '--v277-nowhere-navy' },
  ])('returns empty for a token missing everywhere (data-theme $theme), keeps the root, warns once', ({ theme, name }) => {
    const undo = rootTheme(theme);
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    try {
      expect(themedToken(name)).toBe('');
      expect(themedToken(name)).toBe('');
      expect(warn).toHaveBeenCalledTimes(1);
      expect(document.documentElement.getAttribute('data-theme')).toBe(theme);
    } finally {
      undo();
    }
  });
```

In `frontend/src/app/ui/tokens.spec.ts`, `'states the Navy rule in the _tokens.scss header'`, add after `expect(header).toContain('v240');`:

```ts
    expect(header).toContain('data-theme="desk"');
    expect(header).toMatch(/v277 makes Trading desk the default look/);
    expect(header).not.toMatch(/"graphite"|Navy the default/);
```

- [ ] **Step 2: Run them to verify they fail**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/palette/palette-items.spec.ts --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/tokens.spec.ts
```

Expected: FAIL — the palette sub and search tests, `falls back to the Trading desk value for a token Dark blue lacks …` (today's fallback reads Navy, which lacks it, and returns empty) and `states the Navy rule in the _tokens.scss header`. The three missing-everywhere cases pass already; they pin the edges the new code must keep.

- [ ] **Step 3: Rename `TokenTheme`, relabel the palette item, invert the fallback**

In `frontend/src/app/ui/testing/theme-tokens.ts`: `export type TokenTheme = 'desk' | 'navy';`, `export const TOKEN_THEMES: readonly TokenTheme[] = ['desk', 'navy'];`, in `resolveTokenIn` `if (theme === 'desk') return resolveToken(name);`, and in the doc comment `so they always answer Graphite` → `so they always answer Trading desk`.

`frontend/src/app/shell/palette/palette-items.ts`, the theme row: `sub: 'Black or Dark blue'` → `sub: 'Trading desk or Dark blue'`.

`frontend/src/app/ui/chart/chart-theme.ts`: the line comment `themedToken reads Navy when a token is missing.` → `themedToken reads Trading desk when a token is missing.`; replace `themedToken`'s doc comment, `themedToken` and `navyValue` with:

```ts
/**
 * `token(name)`, falling back to the value `name` takes under Trading desk --
 * the bare `:root` and the default theme since v277 -- when the current theme
 * resolves it empty, and saying so once per name. Only Dark blue can lack a
 * token the bare `:root` has, so the fallback runs under `navy` alone: it
 * switches the root attribute to `desk` for one synchronous read and restores
 * it; no frame paints in between. A token Trading desk lacks too stays empty,
 * which lightweight-charts draws as nothing rather than crashing.
 */
export function themedToken(name: string): string {
  const value = token(name);
  if (value) return value;
  const desk = deskValue(name);
  if (!warnedTokens.has(name)) {
    warnedTokens.add(name);
    console.warn(`chart-theme: ${name} did not resolve; ${desk ? 'using its Trading desk value' : 'it is missing under Trading desk too'}`);
  }
  return desk;
}

function deskValue(name: string): string {
  const root = document.documentElement;
  if (root.getAttribute('data-theme') !== 'navy') return '';
  root.setAttribute('data-theme', 'desk');
  try {
    return token(name);
  } finally {
    root.setAttribute('data-theme', 'navy');
  }
}
```

`frontend/src/styles/_tokens.scss` header (V277-2's text): `; its theme name in code is still "graphite")` → `; ui/theme.service.ts writes data-theme="desk" for it)`, and `and spec v240 makes Navy the default look` → `and spec v277 makes Trading desk the default look`. The spec list above keeps naming v240.

- [ ] **Step 4: Rename the spec readers**

`frontend/src/app/ui/chart/chart-theme.spec.ts`: `the canvas chart on the Graphite tokens` → `the canvas chart on the bare :root tokens`; `describe('chart theme on the Graphite tokens (v195 Phase 6)'` → `describe('chart theme on the bare :root tokens (v195 Phase 6)'`; in `'follows a theme switch: the next call reads the Navy inks'` rename `const graphite = {` to `const desk = {` and its two readers `graphite.surface`, `graphite.text` to `desk.surface`, `desk.text`.

`frontend/src/app/ui/tokens.spec.ts`: `* v225, v240: Dark blue (Navy) beside Graphite.` → `* v225, v240, v277: Dark blue (Navy) beside Trading desk.`; `` it(`${name} stays Graphite outside the Navy block` `` → `` it(`${name} stays Trading desk outside the Navy block` `` with `resolveTokenIn('desk', name)` in its body; `'re-derives --chart-2 off the amber warn for the Graphite ground'` → `'keeps --chart-2 re-derived off the v195 amber warn'`; the tier-3 doc comment's `reaches the Graphite fill blues through tier 2` → `reaches the Trading desk fill through tier 2`.

`frontend/src/app/ui/contrast.spec.ts` (comments only): `` `--text-faint` measures ~3.7:1 on --surface (v195 Graphite). `` → `` `--text-faint` measures about 3:1 on --surface under Trading desk (v277). ``; in the merged `--on-accent` comment, the text from `--accent-fill-hi is the hover fill` to `than assumed from --accent-fill.` becomes `--accent-fill-hi is the hover fill of the primary button (dark ink on white under Trading desk, white ink on a lighter blue under Dark blue), so it is checked by name rather than assumed from --accent-fill.`

- [ ] **Step 5: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/palette/palette-items.spec.ts --include src/app/shell/palette/command-palette.spec.ts --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/contrast.spec.ts --include src/app/ui/chart-palette.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/chart/trade-chart.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts
git grep -n -E "'graphite'|\"graphite\"|Graphite|\bBlack\b" -- frontend/src/app ':!frontend/src/app/ui/primitives.spec.ts'
```

Expected: all PASS. The grep prints only the legacy-value cases V277-5 wrote (`theme.service.spec.ts`, `shell.spec.ts`'s retired-Black case, `profile-menu.spec.ts`'s `'graphite'` input) and historical `v195 … Graphite` comments (`chart-palette.spec.ts`); anything else is a missed rename. `primitives.spec.ts` and `index.html` are V277-6's. A 60 s "Timeout waiting for worker" is a load flake: re-run.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/testing/theme-tokens.ts frontend/src/app/shell/palette/palette-items.ts frontend/src/app/shell/palette/palette-items.spec.ts frontend/src/app/ui/chart/chart-theme.ts frontend/src/styles/_tokens.scss frontend/src/app/ui/chart/chart-theme.spec.ts frontend/src/app/ui/tokens.spec.ts frontend/src/app/ui/contrast.spec.ts
git commit -m "feat(v277): TokenTheme desk/navy, palette label, chart tokens fall back to Trading desk (V277-5b)"
```

### Task V277-6: Cold load: pre-paint rule, meta, inline ground, manifest

**Model:** sonnet — an inline script that must mirror `readTheme` exactly, with the colour gate's pinned copies and a new guard, all given here.

**Files:**
- Modify: `frontend/src/index.html` (the theme-color comment and meta, the pre-paint comment and script, the inline-ground comment and `<style>`)
- Modify: `frontend/public/manifest.webmanifest` (`theme_color`, `background_color`)
- Modify: `frontend/src/app/ui/primitives.spec.ts` (`HEX_ALLOWLIST` `index.html` row and comment; the cold-load describe; the pre-paint describe; one new guard describe)

**Interfaces:**
- Consumes: V277-5's `readTheme` rule (`'navy'` exactly is Dark blue, everything else Trading desk, `data-theme="desk"`); V277-5b's `TokenTheme` without `'graphite'` (the new guard reads `testing/theme-tokens.ts`); V277-2's `--desk-950 #0b0c0e` and `index.html` literal `var GRAPHITE_BG = '#0b0c0e';`.
- Produces: pre-paint constants `DESK_BG = '#0b0c0e'`, `NAVY_BG = '#00131f'`; the script selects Dark blue only for `localStorage.getItem('ui.theme') === 'navy'`; every default cold-load copy is `#0b0c0e`; guard test `'no source names the retired graphite theme'`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/primitives.spec.ts`, replace the `HEX_ALLOWLIST` comment and its `index.html` row with:

```ts
  // The four cold-load copies, in file order: the theme-color meta (Trading
  // desk, the default look since v277), DESK_BG and NAVY_BG in index.html's
  // pre-paint script, and the inline html/body ground (Trading desk). They
  // paint before any stylesheet has loaded, so they cannot read var(--bg); the
  // cold-load describes below fail the moment one drifts from _palette.scss.
  ['index.html', ['#0b0c0e', '#0b0c0e', '#00131f', '#0b0c0e']],
```

Replace `describe('the cold-load copies equal the resolved Navy --bg (v167 §7, v240)', …)` (keep its doc comment above) with:

```ts
describe('the cold-load copies equal the resolved Trading desk --bg (v167 §7, v277)', () => {
  const bg = resolveToken('--bg').toLowerCase();
  const read = (file: string) => readFileSync(join(process.cwd(), file), 'utf8');

  it('reads the desk ground, not the Navy one', () => {
    expect(bg).toBe(resolveToken('--desk-950').toLowerCase());
    expect(bg).not.toBe(resolveTokenIn('navy', '--bg').toLowerCase());
  });

  it.each([
    { case: 'the theme-color meta', pattern: /<meta name="theme-color" content="([^"]+)">/ },
    { case: 'the inline cold-load ground', pattern: /<style>html, body \{ background: ([^;]+); \}<\/style>/ },
  ])('index.html paints $case in the desk --bg', ({ pattern }) => {
    const found = read('src/index.html').match(pattern);
    expect(found?.[1].toLowerCase()).toBe(bg);
  });

  it("the manifest's theme_color and background_color are the desk --bg", () => {
    const manifest = JSON.parse(read('public/manifest.webmanifest'));
    expect(manifest.theme_color.toLowerCase()).toBe(bg);
    expect(manifest.background_color.toLowerCase()).toBe(bg);
  });
});
```

Replace the pre-paint doc comment and `describe('the pre-paint theme script (v225, v240)', …)` with:

```ts
/**
 * v225, v277: the chosen look paints from the first frame. index.html's
 * inline script reads ui.theme before the bundle parses and mirrors
 * ui/theme.service.ts readTheme: Dark blue only for exactly 'navy', Trading
 * desk otherwise (a stored 'graphite', missing, junk, or a throwing
 * localStorage). It always sets data-theme. For Dark blue it also swaps the
 * theme-color meta and adds a Navy ground scoped to html[data-theme="navy"],
 * so a later switch to Trading desk drops it. The manifest carries the desk
 * ground, the default.
 */
describe('the pre-paint theme script (v225, v277)', () => {
  const INDEX = readFileSync(join(process.cwd(), 'src/index.html'), 'utf8');
  const script = INDEX.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? '';
  const html = document.documentElement;
  const DESK = resolveToken('--bg').toLowerCase();
  const NAVY = resolveTokenIn('navy', '--bg').toLowerCase();
  let meta: HTMLMetaElement;

  const run = () => new Function(script)();
  const injected = () =>
    [...document.head.querySelectorAll('style')].filter((s) => s.textContent!.includes('html[data-theme="navy"]'));

  beforeEach(() => {
    meta = document.createElement('meta');
    meta.name = 'theme-color';
    meta.content = '';
    document.head.appendChild(meta);
  });

  afterEach(() => {
    meta.remove();
    injected().forEach((s) => s.remove());
    delete html.dataset['theme'];
    localStorage.removeItem(THEME_PREF_KEY);
    vi.restoreAllMocks();
  });

  it('holds each ground once: DESK_BG is --desk-950, NAVY_BG is --doctena-950', () => {
    const desk = script.match(/var DESK_BG = '([^']+)';/)?.[1].toLowerCase();
    const navy = script.match(/var NAVY_BG = '([^']+)';/)?.[1].toLowerCase();
    expect(desk).toBe(resolveToken('--desk-950').toLowerCase());
    expect(desk).toBe(DESK);
    expect(navy).toBe(resolveToken('--doctena-950').toLowerCase());
    expect(navy).toBe(NAVY);
    expect(script.match(/#[0-9a-f]{6}/gi)).toHaveLength(2);
  });

  it('sits after the theme-color meta and before the inline ground style', () => {
    const at = INDEX.indexOf('<script>');
    expect(at).toBeGreaterThan(INDEX.indexOf('<meta name="theme-color"'));
    expect(at).toBeLessThan(INDEX.indexOf('<style>html, body {'));
  });

  it(`turns Dark blue only on exactly 'navy' under ${THEME_PREF_KEY}, reading storage inside try/catch`, () => {
    expect(script).toContain(`localStorage.getItem('${THEME_PREF_KEY}') === 'navy'`);
    expect(script).toMatch(/try \{[\s\S]*\} catch \(e\) \{/);
    expect(script).not.toMatch(/graphite/i);
  });

  it('paints Dark blue when ui.theme is navy: attribute, meta and a scoped ground', () => {
    localStorage.setItem(THEME_PREF_KEY, 'navy');
    run();
    expect(html.dataset['theme']).toBe('navy');
    expect(meta.content.toLowerCase()).toBe(NAVY);
    const rules = injected();
    expect(rules).toHaveLength(1);
    expect(rules[0].textContent).toBe(
      `html[data-theme="navy"], html[data-theme="navy"] body { background: ${resolveToken('--doctena-950')}; }`,
    );
  });

  it.each([null, 'desk', 'graphite', 'NAVY', 'navy ', '', 'black'])('paints Trading desk for %j: attribute and meta, no injected ground', (stored) => {
    if (stored !== null) localStorage.setItem(THEME_PREF_KEY, stored);
    run();
    expect(html.dataset['theme']).toBe('desk');
    expect(meta.content.toLowerCase()).toBe(DESK);
    expect(injected()).toHaveLength(0);
  });

  it('swallows a throwing localStorage and paints Trading desk, the default', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new DOMException('denied', 'SecurityError'); });
    expect(run).not.toThrow();
    expect(html.dataset['theme']).toBe('desk');
    expect(meta.content.toLowerCase()).toBe(DESK);
  });

  it('runs without a theme-color meta in the document', () => {
    meta.remove();
    localStorage.setItem(THEME_PREF_KEY, 'navy');
    expect(run).not.toThrow();
    expect(html.dataset['theme']).toBe('navy');
  });

  it('says beside the cold-load copies that the manifest takes the Trading desk ground', () => {
    expect(INDEX).toMatch(/manifest\.webmanifest takes the Trading desk ground/);
    expect(INDEX).not.toMatch(/manifest\.webmanifest takes the Navy ground/);
    const manifest = JSON.parse(readFileSync(join(process.cwd(), 'public/manifest.webmanifest'), 'utf8'));
    expect(manifest.theme_color.toLowerCase()).toBe(DESK);
  });
});

/**
 * v277 §1.1: 'graphite' (the retired Black) survives only as a stored value
 * readTheme reads as Trading desk. No source writes it, compares against it
 * or styles it; specs may still name it as a legacy input.
 */
describe('no source names the retired graphite theme (v277)', () => {
  const RETIRED = /(['"`])graphite\1|data-theme="graphite"/;
  for (const { name, source } of allSources()) {
    it(`${name} names no graphite theme value`, () => {
      expect(stripComments(source)).not.toMatch(RETIRED);
    });
  }
});
```

- [ ] **Step 2: Run them to verify they fail**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/primitives.spec.ts
```

Expected: FAIL — `index.html declares no colour literal` (allow-list order), the two `index.html paints … in the desk --bg` cases, the manifest case, `holds each ground once …`, `turns Dark blue only on exactly 'navy' …`, `paints Dark blue when ui.theme is navy …`, every `paints Trading desk for …` case, the throwing-storage case, the manifest-comment case, and `index.html names no graphite theme value`. Every other file's guard case passes already (V277-5 and V277-5b removed the value from code).

- [ ] **Step 3: Rewrite the cold-load copies in `index.html`**

In `frontend/src/index.html`, replace the comment above the theme-color meta, the meta, the pre-paint comment and the `<script>` (today's `:21-56`) with:

```html
  <!-- A copy of the Trading desk --bg (_palette.scss --desk-950): the browser
       reads the theme-color before any stylesheet loads, so it cannot be
       var(--bg). Trading desk is the default look since v277; the pre-paint
       script below swaps it to NAVY_BG when this browser chose Dark blue.
       primitives.spec.ts allow-lists it and asserts it equals the resolved
       desk --bg (spec v167 §7). -->
  <meta name="theme-color" content="#0b0c0e">
  <!-- v225, v277: paints the chosen look from the first frame. Runs before
       the bundle parses and mirrors ui/theme.service.ts readTheme: Dark blue
       only for exactly ui.theme = 'navy', Trading desk otherwise (any other
       stored value, missing, or a blocked localStorage). It always sets
       data-theme. For Dark blue it also swaps the theme-color meta above to
       NAVY_BG and adds a Navy ground scoped to html[data-theme="navy"], so a
       later switch to Trading desk drops it. ThemeService applies the same
       theme on bootstrap. DESK_BG is a copy of _palette.scss --desk-950 and
       NAVY_BG of --doctena-950; primitives.spec.ts pins both. -->
  <script>
    (function () {
      var DESK_BG = '#0b0c0e';
      var NAVY_BG = '#00131f';
      var theme = 'desk';
      try {
        if (localStorage.getItem('ui.theme') === 'navy') theme = 'navy';
      } catch (e) {
        /* Blocked storage: Trading desk, the default. */
      }
      document.documentElement.setAttribute('data-theme', theme);
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute('content', theme === 'navy' ? NAVY_BG : DESK_BG);
      if (theme === 'navy') {
        var ground = document.createElement('style');
        ground.textContent = 'html[data-theme="navy"], html[data-theme="navy"] body { background: ' + NAVY_BG + '; }';
        document.head.appendChild(ground);
      }
    })();
  </script>
```

and replace the comment above the inline ground and the `<style>` (today's `:67-89`) with:

```html
  <!-- Painted before the bundle parses, so a slow load shows the app's own
       ground colour rather than a white flash on a UI that is dark by
       definition. It is the Trading desk ground, the default look since v277;
       a browser that chose Dark blue gets the scoped Navy ground the
       pre-paint script adds above, which outranks this rule.

       This hex is one of the four colour literals the colour gate
       deliberately leaves in place (the theme-color meta, DESK_BG and
       NAVY_BG in the pre-paint script, and this one): it has to be
       inline and it has to work before any stylesheet loads, so it cannot
       read `--bg`. It is therefore a copy, and copies drift -- so
       primitives.spec.ts ('the cold-load copies equal the resolved Trading
       desk --bg', spec v167 §7, v277) fails when it differs from the desk
       --bg in styles/_palette.scss, as does the manifest's pair. The symptom
       it prevents is a one-frame flash of the old colour on a cold load,
       which is easy to miss and easy to explain once seen.

       manifest.webmanifest takes the Trading desk ground (spec v277): a
       manifest is static and installed once, so it cannot follow a
       per-browser choice and carries the default. A Dark blue user's
       home-screen splash is near-black for an instant, accepted. The
       manifest is JSON and cannot carry this note itself. -->
  <style>html, body { background: #0b0c0e; }</style>
```

In `frontend/public/manifest.webmanifest`: `"theme_color": "#0b0c0e",` and `"background_color": "#0b0c0e",`; nothing else changes.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/primitives.spec.ts --include src/app/ui/theme.service.spec.ts
git grep -n -i "graphite" -- frontend/src/index.html frontend/public/manifest.webmanifest
```

Expected: all PASS; the grep prints nothing. A 60 s "Timeout waiting for worker" is a load flake: re-run.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/index.html frontend/public/manifest.webmanifest frontend/src/app/ui/primitives.spec.ts
git commit -m "feat(v277): cold load paints Trading desk; Dark blue only for a stored navy; guard against the retired graphite value (V277-6)"
```

# Phase 4 — Tooling

### Task V277-7: Audit and screenshot tooling speak `desk`/`navy`

**Model:** haiku — a two-value rename in two scripts and their tests, every line given here.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` (`THEMES` and its comment, `DEFAULTS.theme`)
- Modify: `frontend/scripts/layout-audit.mjs` (usage line `[--theme graphite|navy]`, the `--theme navy` paragraph)
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (the `'graphite'` asserts; one new rejection)
- Modify: `scripts/dev/ui_screenshot_diff.py` (`THEMES`)
- Modify: `tests/dev/test_ui_screenshot_diff.py` (two new tests)

**Interfaces:**
- Consumes: nothing from earlier tasks in code. At run time `--theme desk` applies only once V277-5 is merged (the old `readTheme` reads a stored `desk` as Navy, and the audit then exits 2 with `--theme desk did not apply`), so no audit or capture runs between this task and V277-5; V277-17 runs both after every task.
- Produces: `layout-audit.mjs --theme desk|navy` (default `desk`; `graphite` rejected as `unknown theme graphite`); `layout-audit-lib.mjs` `THEMES = ['desk', 'navy']`; `ui_screenshot_diff.THEMES = ("desk", "navy")`, so shot folders read `<route>@<width>-desk-<variant>` and `--record-har` shoots `desk` (`THEMES[0]`). V277-17 maps V277-1's `-graphite-` folders to `-desk-` before `compare`.

- [ ] **Step 1: Write the failing tests**

In `frontend/scripts/layout-audit-lib.test.mjs`:
- `'parseArgs: defaults are the local replica at the three widths'`: `assert.equal(opts.theme, 'graphite');` → `assert.equal(opts.theme, 'desk');`
- `'parseArgs: unknown flags, missing values and bad widths throw'`: add after the `NAVY` line `assert.throws(() => parseArgs(['--theme', 'graphite']), /unknown theme graphite/);`
- `'the theme is seeded under the SPA key, …'`: `assert.deepEqual([...THEMES], ['desk', 'navy']);` and `assert.equal(themeSuffix('desk'), '');`
- `'validateAllow accepts a transition entry; defaultOutName keeps the runs apart'`: the four `defaultOutName('graphite', …)` calls become `defaultOutName('desk', …)`, expected names unchanged.
- `'motionCaseShot names one viewport shot per case, width and theme'`: `motionCaseShot('row-insert', 390, 'desk')`, expected name unchanged.

In `tests/dev/test_ui_screenshot_diff.py`, add after `test_the_plan_covers_every_width_theme_and_variant`:

```python
def test_the_themes_are_trading_desk_then_dark_blue():
    # v277 §1.1: the SPA stores desk or navy; --record-har shoots THEMES[0] only.
    assert sh.THEMES == ("desk", "navy")
    shots = sh.shot_matrix(sh.load_plan())
    assert {s.theme for s in shots} == {"desk", "navy"}
    assert all("-graphite-" not in sh.shot_name(s) for s in shots)


def test_prepare_seeds_the_shot_theme_and_density_before_any_page_script():
    scripts = []
    ctx = SimpleNamespace(route_from_har=lambda *a, **k: None, route=lambda *a, **k: None,
                          add_init_script=lambda script: scripts.append(script))
    sh._prepare(ctx, sh.Shot("/dashboard", 390, "desk", "comfortable", None), {}, "http://localhost:1234", False)
    assert scripts == ["localStorage.setItem('ui.theme','desk');localStorage.setItem('ui.density','comfortable');"]
```

- [ ] **Step 2: Run them to verify they fail**

```bash
node --test frontend/scripts/layout-audit-lib.test.mjs
python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py
```

Expected: FAIL — the defaults test (`'graphite' !== 'desk'`), the rejection test (`graphite` is accepted today), the theme-key test; `test_the_themes_are_trading_desk_then_dark_blue`. `test_prepare_seeds_…` passes already (it pins the seed format this task keeps). `defaultOutName` and `motionCaseShot` pass with either name (only `navy` adds a suffix).

- [ ] **Step 3: Rename the themes**

`frontend/scripts/layout-audit-lib.mjs`:

```js
/** The two SPA grounds (specs v225, v277): Trading desk, the default, and Dark blue. The audit seeds one into localStorage before load. */
export const THEMES = Object.freeze(['desk', 'navy']);
```

and in `DEFAULTS`, `theme: 'graphite'` → `theme: 'desk'`.

`frontend/scripts/layout-audit.mjs` (doc comment only): `[--theme graphite|navy]` → `[--theme desk|navy]`; `` `--theme navy` seeds `ui.theme` before every page load (default graphite) `` → `` `--theme navy` seeds `ui.theme` before every page load (default desk, Trading desk) ``.

`scripts/dev/ui_screenshot_diff.py`:

```python
THEMES = ("desk", "navy")   # v277 §1.1: Trading desk (the default) and Dark blue, as ui.theme stores them
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
node --test frontend/scripts/layout-audit-lib.test.mjs
python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py
git grep -n "graphite" -- frontend/scripts scripts/dev/ui_screenshot_diff.py tests/dev/test_ui_screenshot_diff.py
```

Expected: all PASS; the grep prints only the new rejection test's `'graphite'` and the screenshot test's `"-graphite-"` check.

- [ ] **Step 5: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs scripts/dev/ui_screenshot_diff.py tests/dev/test_ui_screenshot_diff.py
git commit -m "chore(v277): layout audit and screenshot diff use the desk and navy theme names (V277-7)"
```

