# v275 — Credit page, part 4b: Credit at the rail foot

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B1 (the Rail bullet), B7 ("rail foot order for viewer and admin; More sheet and customise list include Credit") and "Brief-time corrections" (the rail foot assumed System was its only entry and is generalised).
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` bind the task below. Part 4 (`_4-public-app-nav.md`) holds V275-12..13b; this file exists because part 4 would pass 1500 lines with V275-14.

Task V275-14 puts Credit at the rail foot (before System for the admin, alone for a viewer), in the
More sheet, the tab-bar customise list and the command palette. It runs after V275-13: nav.spec
ties every rail label to its route's title, and the `credit` route (title `'Credit'`) is V275-13's.

**Shared facts for this part (read once).**

- **Plan A (v274, Guide in the navigation) is merged before this part starts** (index prerequisite 2).
  Every list below is written in its *post-Plan-A* form (Guide after Insights, a page of its own).
  Where a test's current text still differs (Plan A missed a line, or wording changed), set the
  assertion to the value given here — the values are the target, not a diff.
- Frontend tests are vitest through Angular's builder. Narrow run, from `frontend/`:
  `npx ng test --watch=false --include <spec path relative to frontend/>`. Never the whole suite.
- Every shell consumer derives its list from `NAV_ENTRIES` through `navEntriesFor(isAdmin)`; no
  production code besides `nav.ts`, the rail markup and two comments changes. `morePageGroups`,
  `pageItems`, `TabBarPrefs.underMore()` and the rail all follow array order, so placing Credit
  directly before System is what puts it there everywhere.

---

# Phase 4b — The rail

### Task V275-14: Credit at the rail foot, More sheet, customise list, palette

**Model:** sonnet — one nav-model row, a relabelled rail list and the shell specs that follow the model; values fixed by spec B1 and Plan A's post-merge lists.

**Files:**
- Modify: `frontend/src/app/shell/nav.ts` (header comment, one `NAV_ENTRIES` row)
- Modify: `frontend/src/app/shell/shell.html` (header comment; rail foot `aria-label`)
- Modify: `frontend/src/app/shell/shell.component.scss` (`.rail-foot` comment)
- Modify: `frontend/src/app/shell/more-sheet.ts` (doc comment of `morePageGroups`)
- Test: `frontend/src/app/shell/nav.spec.ts`
- Test: `frontend/src/app/shell/shell.spec.ts`
- Test: `frontend/src/app/shell/more-sheet.spec.ts`
- Test: `frontend/src/app/shell/tab-bar-editor.spec.ts`
- Test: `frontend/src/app/shell/tab-bar-prefs.spec.ts`
- Test: `frontend/src/app/shell/palette/palette-items.spec.ts`

**Interfaces:**
- Consumes: route `credit` with `title: 'Credit'` (V275-13 — nav.spec's "labels every destination with its first section's route title" reads it); icon name `'profile'` (`ui/icon.ts` `ICON_NAMES`, exists; no other `NAV_ENTRIES` row uses it); Plan A's `{ path: '/guide', label: 'Guide', icon: 'guide' }` row.
- Produces: `NAV_ENTRIES` row `{ path: '/credit', label: 'Credit', icon: 'profile', foot: true }` directly before System (nine entries); the rail foot `<ul class="nav rail-foot" aria-label="More">`, rendered whenever `railFoot()` is non-empty — now for every signed-in user. V275-15's shell test relies on the Credit rail entry.

**What changes and what does not.** The rail foot used to hold System alone, so a viewer had no
foot list and its `aria-label` was "System". With Credit (no `adminOnly`) a viewer's foot holds
Credit, the admin's holds Credit then System, and the list is labelled "More" — the foot is no
longer one destination's name. The `@if (railFoot().length)` guard and the `.rail-version` margin
rule stay: they are already written for "any foot entries", and the version hint now always
follows a foot list. `navEntryFor('/credit')` finds the new entry by its first segment, so the
rail lights Credit on `/credit` with no extra code; `SECTION_WORDS`, `ALIASES` and the override maps
are untouched (Credit is a single page labelled with its route title).

- [ ] **Step 1: Update the specs to the new model**

`frontend/src/app/shell/nav.spec.ts`:

The first test of `describe('NAV_ENTRIES (v202 §1)')` becomes:

```ts
  it('is nine destinations in rail order, Credit then System at the foot (v274, v275)', () => {
    expect(NAV_ENTRIES.map((entry) => [entry.path, entry.label])).toEqual([
      ['/dashboard', 'Dashboard'], ['/watchlist', 'Watchlist'], ['/trades', 'Trades'], ['/calendar', 'Calendar'],
      ['/risk', 'Risk'], ['/insights', 'Insights'], ['/guide', 'Guide'], ['/credit', 'Credit'], ['/system', 'System'],
    ]);
    expect(NAV_ENTRIES.find((entry) => entry.path === '/calendar')?.icon).toBe('calendar');
    expect(NAV_ENTRIES.find((entry) => entry.path === '/guide')).toEqual({ path: '/guide', label: 'Guide', icon: 'guide' });
    expect(NAV_ENTRIES.find((entry) => entry.path === '/credit'))
      .toEqual({ path: '/credit', label: 'Credit', icon: 'profile', foot: true });
    expect(paths(NAV_ENTRIES.filter((entry) => entry.foot))).toEqual(['/credit', '/system']);
  });
```

The sections test: its title becomes `'gives Insights and System their sections; Trades, Calendar, Guide and Credit are single pages (v247, v274, v275)'`, and the expected map gains `'/credit': null` after `'/guide': null`:

```ts
    expect(sections).toEqual({
      '/dashboard': null, '/watchlist': null, '/trades': null, '/calendar': null, '/risk': null,
      '/insights': [['/insights/analytics', 'Analytics'], ['/insights/research', 'Research'], ['/insights/reports', 'Reports']],
      '/guide': null,
      '/credit': null,
      '/system': [['/system', 'Health'], ['/system/versions', 'Versions']],
    });
```

In the `places %s` table of `describe('navEntryFor ...')`, after the two `/guide` rows add:

```ts
    ['/credit', ['Credit', null]],
    ['/credit?ref=cv#contact', ['Credit', null]],
```

In `describe('destinationFor')`'s table, after `['/risk', '/risk'],` add `['/credit', '/credit'],`.

In `describe('isSectionUrl')`, the false list gains `'/credit'` (append it after `'/guide/glossary'`).

In `describe('breadcrumbFor (Destination / Section)')`'s table, after the two `/guide` rows add:

```ts
    ['/credit', null, ['Credit']],
```

In `describe('navEntriesFor (v207)')`, the viewer test becomes:

```ts
  it('drops System for a viewer and keeps the rest in rail order, Credit included (v275)', () => {
    expect(paths(navEntriesFor(false))).toEqual(
      ['/dashboard', '/watchlist', '/trades', '/calendar', '/risk', '/insights', '/guide', '/credit'],
    );
  });
```

(`marks System, and only System, admin-only` and `filters the entries it is given` stay as they are: Credit has no `adminOnly`, and `NAV_ENTRIES.slice(-1)` is still System.)

`frontend/src/app/shell/shell.spec.ts`:

The test `keeps the work destinations and System as two named lists` becomes:

```ts
  it('keeps the work destinations and the foot as two named lists (v275: the foot is "More")', () => {
    const f = createShell();
    f.detectChanges();
    const lists = (f.nativeElement as HTMLElement).querySelectorAll('nav.rail ul.nav[aria-label]');
    expect([...lists].map((ul) => ul.getAttribute('aria-label'))).toEqual(['Destinations', 'More']);
  });
```

In `describe('shell icon rail (v247, spec v240 §5)')`, the `shellProviders([...])` route list gains, after Plan A's `guide` stubs:

```ts
        { path: 'credit', component: Blank },
```

The rail test (Plan A's `draws eight labelled destinations ...`) becomes:

```ts
  it('draws nine labelled destinations, seven work entries then Credit and System at the foot (v274, v275)', async () => {
    const { el } = await mount();
    const rail = el.querySelector('nav.rail')!;
    expect(rail.getAttribute('aria-label')).toBe('Primary');
    expect(rail.firstElementChild!.matches('a.rail-brand')).toBe(true);
    const lists = [...rail.querySelectorAll(':scope > ul.nav')];
    expect(lists.map((ul) => ul.className)).toEqual(['nav rail-work', 'nav rail-foot']);
    expect(lists[1].getAttribute('aria-label')).toBe('More');
    const labels = (ul: Element) => [...ul.querySelectorAll(':scope > li > a.rail-link')].map(labelOf);
    expect(labels(lists[0])).toEqual(['Dashboard', 'Watchlist', 'Trades', 'Calendar', 'Risk', 'Insights', 'Guide']);
    expect(labels(lists[1])).toEqual(['Credit', 'System']);
    expect(lists[1].nextElementSibling!.matches('.rail-version')).toBe(true);
    expect(rail.querySelector('.rail-divider, sb-nav-indicator, .nav-group-label')).toBeNull();
  });
```

The viewer foot test (`drops the System foot list for a viewer ...`) becomes:

```ts
  it('gives a viewer a foot of Credit alone, System gone, the version hint after it (v207, v275)', async () => {
    asViewer();
    const { el } = await mount();
    const rail = el.querySelector('nav.rail')!;
    const lists = [...rail.querySelectorAll(':scope > ul.nav')];
    expect(lists.map((ul) => ul.className)).toEqual(['nav rail-work', 'nav rail-foot']);
    expect([...lists[0].querySelectorAll('a.rail-link')].map(labelOf))
      .toEqual(['Dashboard', 'Watchlist', 'Trades', 'Calendar', 'Risk', 'Insights', 'Guide']);
    expect([...lists[1].querySelectorAll('a.rail-link')].map(labelOf)).toEqual(['Credit']);
    expect(rail.querySelector('a[href="/system"]')).toBeNull();
    const version = lists[1].nextElementSibling as HTMLElement;
    expect(version.matches('.rail-version')).toBe(true);
    // The foot list's own `margin-top: auto` pushes it down; the hint needs none.
    expect(version.style.marginTop).toBe('');
  });
```

The viewer hint test (`gives a viewer a hint on every entry it sees and none naming System`): its expected link list becomes

```ts
    expect(links.map(labelOf)).toEqual(['Dashboard', 'Watchlist', 'Trades', 'Calendar', 'Risk', 'Insights', 'Guide', 'Credit']);
```

The `lights exactly one entry, aria-current, on %s` table gains, after Plan A's Guide rows:

```ts
    ['/credit', 'Credit'],
```

(`names each entry by aria-label alone ...` needs no edit: it compares the rail's hrefs with `NAV_ENTRIES` in order, and Credit sits between the last work entry and System in both.)

`frontend/src/app/shell/more-sheet.spec.ts`:

```ts
  // morePageGroups with the default bar:
  it('lists the destinations the tab bar does not hold, each with its sections, in rail order', () => {
    expect(shape(morePageGroups(NAV_ENTRIES, DEFAULT_TABS))).toEqual([
      ['more-risk', 'Risk', [['Risk', '/risk']]],
      ['more-insights', 'Insights', [['Analytics', '/insights/analytics'], ['Research', '/insights/research'], ['Reports', '/insights/reports']]],
      ['more-guide', 'Guide', [['Guide', '/guide']]],
      ['more-credit', 'Credit', [['Credit', '/credit']]],
      ['more-system', 'System', [['Health', '/system'], ['Versions', '/system/versions']]],
    ]);
  });
```

(the comment line above is not part of the file: replace the existing test of that title with the body shown.)

In `keeps every destination when no tab is given ...`: `expect(groups).toHaveLength(9);`.

In `follows the tab list it is given`:

```ts
      .toEqual(['Watchlist', 'Trades', 'Calendar', 'Insights', 'Guide', 'Credit', 'System']);
```

In `lists what the partner took off the bar, and drops what they put on it (v240 §6)`:

```ts
    expect(groupLabels()).toEqual(['Watchlist', 'Insights', 'Guide', 'Credit', 'System']);
    prefs.remove('/risk');
    fixture.detectChanges();
    expect(groupLabels()).toEqual(['Watchlist', 'Risk', 'Insights', 'Guide', 'Credit', 'System']);
```

In `reads the stored bar, ignoring a System tab for a viewer` (Plan A did not list this one):

```ts
    expect(groupLabels()).toEqual(['Watchlist', 'Trades', 'Calendar', 'Risk', 'Guide', 'Credit']);
```

The viewer test becomes:

```ts
  it('lists only Risk, Insights, Guide and Credit for a viewer (v207, v274, v275)', () => {
    patchState(unprotected(TestBed.inject(SessionStore)), { role: 'viewer' });
    open();
    expect([...el.querySelectorAll('.group-label')].map((n) => n.textContent!.trim()))
      .toEqual(['Risk', 'Insights', 'Guide', 'Credit']);
    expect([...el.querySelectorAll('a.page')].map((a) => a.getAttribute('href')))
      .toEqual(['/risk', '/insights/analytics', '/insights/research', '/insights/reports', '/guide', '/credit']);
  });
```

In `lists the remaining destinations under their names, linking to each section`:

```ts
    expect([...el.querySelectorAll('.group-label')].map((n) => n.textContent!.trim()))
      .toEqual(['Risk', 'Insights', 'Guide', 'Credit', 'System']);
    expect([...el.querySelectorAll('a.page')].map((a) => [a.textContent!.trim(), a.getAttribute('href')])).toEqual([
      ['Risk', '/risk'],
      ['Analytics', '/insights/analytics'], ['Research', '/insights/research'], ['Reports', '/insights/reports'],
      ['Guide', '/guide'],
      ['Credit', '/credit'],
      ['Health', '/system'], ['Versions', '/system/versions'],
    ]);
```

`frontend/src/app/shell/tab-bar-editor.spec.ts` — Credit joins every "under More" list after Guide:

```ts
    expect(labels(el, 'under-more')).toEqual(['Risk', 'Insights', 'Guide', 'Credit', 'System']);
    expect(rowPaths(el, 'under-more')).toEqual(['/risk', '/insights', '/guide', '/credit', '/system']);
    // removes a page to More:
    expect(labels(el, 'under-more')).toEqual(['Watchlist', 'Risk', 'Insights', 'Guide', 'Credit', 'System']);
    // the minimum bar:
    expect(labels(el, 'under-more')).toEqual(['Watchlist', 'Trades', 'Calendar', 'Risk', 'Insights', 'Guide', 'Credit', 'System']);
    // a viewer:
    expect(labels(el, 'under-more')).toEqual(['Watchlist', 'Trades', 'Calendar', 'Risk', 'Insights', 'Guide', 'Credit']);
```

(each line replaces the matching assertion in, in order: `lists every other page under More ...` (two lines), `removes a page to More in rail order ...`, `holds the minimum bar ...`, `never shows a viewer System ...`; the `//` lines only say where.) After Plan A's Guide add-button test, add:

```ts
  it('offers Credit under More with an add button, like any destination (v275)', () => {
    const { el } = mount();
    expect(button(el, '/credit', 'add').getAttribute('aria-label')).toBe('Add Credit to the tab bar');
  });
```

`frontend/src/app/shell/tab-bar-prefs.spec.ts`:

The default test's title becomes `'defaults to Home, Watchlist, Trades and Calendar, with Risk, Insights, Guide, Credit and System under More'` and its More line:

```ts
    expect(prefs.underMore().map((entry) => entry.label)).toEqual(['Risk', 'Insights', 'Guide', 'Credit', 'System']);
```

`lists More in rail order under rail labels`:

```ts
    expect(prefs.underMore().map((entry) => entry.label))
      .toEqual(['Watchlist', 'Trades', 'Calendar', 'Risk', 'Guide', 'Credit', 'System']);
```

In `describe('sanitizeTabPaths (v240 §6, §8)')`, after Plan A's `/guide` test, add:

```ts
  it('keeps /credit for an admin and a viewer alike (v275: no adminOnly)', () => {
    expect(sanitizeTabPaths(['/dashboard', '/credit'], ADMIN)).toEqual(['/dashboard', '/credit']);
    expect(sanitizeTabPaths(['/dashboard', '/credit'], VIEWER)).toEqual(['/dashboard', '/credit']);
  });
```

(The `partitions every page a %s may see` table needs no edit: it derives the visible set from `navEntriesFor`.)

`frontend/src/app/shell/palette/palette-items.spec.ts`:

```ts
const RAIL = ['Dashboard', 'Watchlist', 'Trades', 'Calendar', 'Risk',
  'Analytics', 'Research', 'Reports', 'Guide', 'Credit', 'Health', 'Versions'];
```

The route list in `routes every page to a path of the nav model, never a pre-v202 one`:

```ts
      '/dashboard', '/watchlist', '/trades', '/calendar', '/risk',
      '/insights/analytics', '/insights/research', '/insights/reports', '/guide', '/credit', '/system', '/system/versions',
```

After Plan A's `opens the Guide as a page of its own (v274)` test, add:

```ts
  it('opens Credit as a page of its own (v275)', () => {
    expect(pageItems().find((item) => item.label === 'Credit'))
      .toEqual({ key: 'page:/credit', group: 'pages', label: 'Credit', route: '/credit' });
  });
```

In `describe('pageItemsFor (v207)')`'s viewer test, after `expect(routes).toContain('/calendar');` add:

```ts
    expect(routes).toContain('/credit');
```

- [ ] **Step 2: Run the specs to verify they fail**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/shell/nav.spec.ts --include src/app/shell/shell.spec.ts --include src/app/shell/more-sheet.spec.ts --include src/app/shell/tab-bar-editor.spec.ts --include src/app/shell/tab-bar-prefs.spec.ts --include src/app/shell/palette/palette-items.spec.ts`
Expected: FAIL — `NAV_ENTRIES` has eight rows, the foot list is labelled "System", a viewer has no foot list, no More group / palette item / tab-bar row for Credit.

- [ ] **Step 3: Add Credit to the nav model**

`frontend/src/app/shell/nav.ts`, the header comment's first sentence (Plan A's `Eight destinations`):

```ts
 * The nav model -- v202 §1, v247, v274, v275. Nine destinations, with sub-pages as their
```

Directly before the System entry (`path: '/system', ...`), add:

```ts
  // v275 (spec v274 B1): who built the site and how to reach them. At the
  // foot before System, and for viewers too (no adminOnly): a viewer's foot
  // is Credit alone, the admin's Credit then System.
  { path: '/credit', label: 'Credit', icon: 'profile', foot: true },
```

- [ ] **Step 4: Relabel the rail foot**

`frontend/src/app/shell/shell.html`, the header comment's lines 2-3 (Plan A's wording) become:

```html
  <!-- v247 (spec v240 §5), v274, v275: a 64px icon rail. The diamond mark heads it,
       the seven work destinations follow, Credit and (for the admin) System sit at the foot. Each entry is a
```

and the foot list's opening tag:

```html
      <ul class="nav rail-foot" aria-label="More">
```

`frontend/src/app/shell/shell.component.scss`, the comment above `.rail-foot`:

```scss
/* The foot, apart from the work destinations: Credit for everyone, then
   System for the admin (v275; it held System alone before). */
```

`frontend/src/app/shell/more-sheet.ts`, the `morePageGroups` doc comment's sentence about the default bar (Plan A's wording) becomes:

```ts
 * With the default bar: Risk, Insights (Analytics, Research, Reports),
 * Guide, Credit and, for the admin only, System (Health, Versions). The bar is
```

(the remaining lines of the comment stay as they are).

- [ ] **Step 5: Run the specs to verify they pass**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/shell/nav.spec.ts --include src/app/shell/shell.spec.ts --include src/app/shell/more-sheet.spec.ts --include src/app/shell/tab-bar-editor.spec.ts --include src/app/shell/tab-bar-prefs.spec.ts --include src/app/shell/palette/palette-items.spec.ts --include src/app/shell/phone-tab-bar.spec.ts --include src/app/shell/breadcrumb.spec.ts --include src/app/shell/section-tabs.spec.ts`
Expected: PASS, 0 failed. `phone-tab-bar.spec.ts`, `breadcrumb.spec.ts` and `section-tabs.spec.ts` are included unchanged: the default bar does not move, and a single page has no section tabs and a one-crumb trail.

Run: `npx tsc --noEmit -p tsconfig.app.json` and `npm run lint`
Expected: both exit 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/shell/nav.ts frontend/src/app/shell/nav.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts
git commit -m "feat(v275): Credit at the rail foot, before System; the foot list is More

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add frontend/src/app/shell/more-sheet.ts frontend/src/app/shell/more-sheet.spec.ts frontend/src/app/shell/tab-bar-editor.spec.ts frontend/src/app/shell/tab-bar-prefs.spec.ts frontend/src/app/shell/palette/palette-items.spec.ts
git commit -m "test(v275): More sheet, tab-bar editor, prefs and palette carry Credit

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

