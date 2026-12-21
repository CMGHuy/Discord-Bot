# v278 — Trading desk, page layouts — part 9: System, Versions, Research, Reports, Guide, Credit, gallery, release-2 check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (§3 System, Versions, Research, Reports, Guide, Credit, UI gallery; §1.1, §1.3, §1.4, §1.5, §1.6, §4)

Global constraints, the **v277 assumptions** table (gate commands A1–A17), parallelisation and the
task ledger live in the index: [2026-12-21-v278-trading-desk-page-layouts_0-index.md](2026-12-21-v278-trading-desk-page-layouts_0-index.md).
Release 2 starts only after release 1 (V278-1..V278-26) has merged and V278-27 has captured
`v278-r2-before`. Every task here runs on the release-2 worktree branch and builds on the frame from parts 1
and 2: V278-3 `sb-overflow-menu` (DOM `button.trigger`, `button.item[data-id]`), V278-4 `sb-page` toolbar
(`[page-toolbar]` → `div.toolbar-left`, `[page-actions]` → `div.toolbar-right .actions`, `div.primary.slot`,
`div.secondary.slot`, `wide`, `.sb-grid-12`, `.sb-span-*`, `.sb-prose`, one phone strip and fade on
`.toolbar-left`), V278-5 section tabs rendered first in `.toolbar-left`, V278-6 figure-row strip, V278-7 split
pane from 1280. Wherever a step says "as left by v277 R2/R3", read the file on the branch first: those
releases had no plan when this part was written, so their exact text is not quoted.

Narrow runs used in this part (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Three widths: `node frontend/scripts/layout-audit.mjs --only <route path>` (V278-2's `--only`; 390, 768, 1440 plus widths a task names; `--measure primary-top` for the budget)

Author's calls in this part (the spec leaves them open; each is named again in its task's report):

1. **System's Restart is the visible button on every tab.** Spec §3 makes it "the one visible button";
   §1.1 forbids a destructive visible button. Restart loses no data (the container comes back; Clear log and
   Discard do lose data), so it is read as disruptive, not destructive, and keeps its hold-to-confirm and
   `danger-quiet` look. It shows wherever `restartAvailable()` holds, not only on Scan. Clear log (Logs tab)
   and Discard (while there is a draft) keep their old conditions as `⋯` rows. All three are admin-only even
   though the route is admin-guarded (§1.6: hide, the server guards).
2. **System's own tabs are the page's view switch**, after the Health · Versions section tabs V278-5 draws
   (index Handoff 7: one row, section tabs first; on a phone one scrolling strip).
3. **Research's ledger is drawn once the data has arrived.** The registry keeps the page's load, error and
   empty states in the primary slot; the secondary slot holds the split host around the ledger only, inside
   `@if (ledgerShown())`, so a failed first load shows one error, not two.
4. **Reports keeps one tab component per tab.** The §3 primary/secondary rows are drawn as a 12-column grid
   inside `sb-expectancy-attribution-tab` (Verdict of record at prose width, the latest-reading pair across 12,
   Factors and the per-dimension panels and splits in pairs of 6), not by splitting the component across two
   page slots. The gate counterfactual tab is one table and keeps its layout.
5. **Guide search:** from 640 the field (and its results, as a dropdown under it) sits in `[page-toolbar]`;
   below 640 a search icon button in `[page-actions]` opens the field under the chapter picker. The tablet
   Contents button stays in the page body (a second button in `[page-actions]` would break the one-button pin).
   The rail keeps v274's `minmax(14rem, 18rem)` column; the article keeps its 72ch cap.
6. **The gallery demos the new frame:** a view switch in `[page-toolbar]`, one non-destructive visible button
   (opens the demo drawer), "Clear demo log" as a destructive `⋯` row, the figure-row strip, a secondary pair.

# Phase 9 — Release 2: the other views, then the release-2 check


### Task V278-31: System: section tabs, Restart, `⋯`

**Model:** sonnet — one workspace template recomposed onto an exact frame contract, a small pure menu builder, and a spec rewrite of known selectors; no shared component changes.

**Files:**
- Modify: `frontend/src/app/workspaces/system/system.ts`
- Modify: `frontend/src/app/workspaces/system/system.component.scss`
- Modify: `frontend/src/app/workspaces/system/system.spec.ts`
- Read only: `frontend/src/app/workspaces/system/system.memory.spec.ts` (run, not edited, unless it pins `[page-scope]`)

**Interfaces:**
- Consumes: V278-3 (`OverflowMenu`, `OverflowItem`; the menu hides `adminOnly` rows from a viewer and draws no trigger without a row; DOM `button.trigger`, `button.item[data-id]`); V278-4 (`[page-toolbar]` → `div.toolbar-left`, `[page-actions]` → `div.toolbar-right .actions`, page `⋯` shape `<sb-overflow-menu [asOf]="true" …/>`); V278-5 (section tabs Health · Versions drawn first in `.toolbar-left`); `IfAdminDirective` (`*sbIfAdmin`, `auth/if-admin.directive.ts`); `SystemStore.restartAvailable()`, `restarting()`, `dirty()`, `saving()`; `SystemTab` (`stores/system.store.ts:38`); `Icon` name `'system'` (no restart glyph exists in `ICON_NAMES`); v277 A14 (no `sbTabSlide`).
- Produces (in `system.ts`): `export type SystemMenuAction = 'clear-log' | 'discard'`; `export function systemMenu(tab: SystemTab, dirty: boolean, saving: boolean): OverflowItem[]` (Logs → `{ id: 'clear-log', label: 'Clear log…', destructive: true, adminOnly: true }`; Settings while dirty → `{ id: 'discard', label: 'Discard changes…', destructive: true, adminOnly: true, disabled: saving }`; otherwise `[]`). `TAB_ACTION` is deleted (no reader outside `system.ts`); `SystemAction` and `clearLogConsequence` keep their names and shapes.

Spec §3 System: Scan / Providers / Events / Settings / Logs / Users (and v272's Security if present) as the
toolbar's tabs; Restart is the one visible button; Clear log and Discard in `⋯`; the unsaved marker stays
beside them; no figures; primary the active tab. §1.5: on a phone Restart is an icon button named by its
label. §1.6: a viewer gets no Restart and no `⋯` (index Review Focus). Author's calls 1 and 2 of this part.

- [ ] **Step 1: Gate**

```bash
git grep -n "sbTabSlide" frontend/src/app/ui                                  # A14: empty
git grep -n "TabSlide\|sbTabSlide" frontend/src/app/workspaces/system/system.ts # read: what R2 left
git grep -n "page-toolbar" frontend/src/app/ui/page.ts                         # V278-4: non-empty
git grep -n "sb-section-tabs" frontend/src/app/ui/page.ts                      # V278-5: non-empty
git grep -n "security" frontend/src/app/workspaces/system                      # index Handoff 15
grep -n "system/" -A 0 .superpowers/sdd/progress.md | grep -i "V278-31"        # V278-27 inventory rows for this task
```

Expected: as commented. If R2 left a `TabSlide` import or `[sbTabSlide]` binding in `system.ts`, this task
removes both (A14 says the directive is gone). If the `security` grep finds a v272 Security tab, it joins
`TABS` in the position v272 gave it and every list assertion below gains it; with no hit, nothing to do (say
so in the report). Read `system.ts` and `system.spec.ts` as left by V278-4 (selectors) and v277 R2/R3.

- [ ] **Step 2: Rewrite `system.spec.ts` to the v278 frame (failing)**

Add imports: `patchState` from `@ngrx/signals`, `unprotected` from `@ngrx/signals/testing`, `Role` from
`../../api/models`, `SessionStore` from `../../stores/session.store`, `beforeEach` from `vitest`,
`systemMenu` from `./system`. Add the role helper and call it in `mount()` right after
`configureTestingModule` (before `createComponent`):

```ts
let role: Role = 'admin';
beforeEach(() => { role = 'admin'; });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: as === 'admin' ? 'admin' : 'viewer1', role: as,
  });
}
```

Replace the selector helpers (`actions` and every inline `sb-page header.bar .actions …` or
`.toolbar-right .actions` read V278-4 left) with:

```ts
const pageActions = (el: HTMLElement) => el.querySelector('sb-page .toolbar-right .actions')!;
const actions = (el: HTMLElement) =>
  [...pageActions(el).querySelectorAll<HTMLButtonElement>('button[data-action]')];
const menuIds = (el: HTMLElement) =>
  [...pageActions(el).querySelectorAll('sb-overflow-menu button.item')].map((b) => b.getAttribute('data-id'));
async function pick(fixture: ComponentFixture<System>, id: string): Promise<void> {
  const el = fixture.nativeElement as HTMLElement;
  pageActions(el).querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger')!.click();
  fixture.detectChanges();
  pageActions(el).querySelector<HTMLButtonElement>(`button.item[data-id="${id}"]`)!.click();
  await settle(fixture);
}
```

New describe, after `describe('System tabs …')`:

```ts
describe('System on the v278 frame (§3)', () => {
  beforeAll(() => installDialogPolyfill());

  it('draws the six tabs in the toolbar after the section tabs, no scope row and no figures', async () => {
    const { el } = await mount();
    const left = el.querySelector('sb-page .toolbar-left')!;
    const bar = left.querySelector('[page-toolbar]')!;
    expect(bar.tagName.toLowerCase()).toBe('sb-tab-bar');
    expect([...bar.querySelectorAll('[role="tab"]')].map((t) => t.textContent!.trim()))
      .toEqual(['Scan', 'Providers', 'Events', 'Settings', 'Logs', 'Users']);
    const tabsHost = left.querySelector('sb-section-tabs');
    if (tabsHost) expect(tabsHost.compareDocumentPosition(bar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(el.querySelector('[page-scope]')).toBeNull();
    expect(el.querySelector('[page-kpis]')).toBeNull();
    expect(el.querySelector('sb-page div.primary.slot > .tab-body sb-settings-tab')).not.toBeNull();
  });

  it('shows Restart as the one visible button on every tab where the deployment can restart', async () => {
    for (const tab of ['scan', 'providers', 'events', 'settings', 'logs', 'users']) {
      const { fixture, el } = await mount(tab);
      TestBed.inject(SystemStore).loadSettings();
      TestBed.inject(HttpTestingController).expectOne('/api/v1/system/settings').flush(settingsPayload(true));
      await settle(fixture);
      const buttons = actions(el);
      expect(buttons.map((b) => b.dataset['action']), tab).toEqual(['restart']);
      expect(buttons[0].getAttribute('aria-label')).toBe('Restart bot');
      expect(buttons[0].querySelector('sb-icon')).not.toBeNull();
      expect(buttons[0].querySelector('.action-label')!.textContent!.trim()).toBe('Restart bot');
      expect(buttons[0].classList).toContain('danger-quiet');
    }
    expect(componentCss('app/workspaces/system/system.ts'))
      .toMatch(/@media \(max-width: 639px\) \{[^@]*\.action-label \{\s*display: none;/);
  });

  it('puts Clear log in the ⋯ on Logs, and Discard there on Settings while a draft exists', async () => {
    expect(menuIds((await mount('logs')).el)).toEqual(['clear-log']);
    expect(menuIds((await mount('scan')).el)).toEqual([]);
    const { fixture, el } = await mount();
    const store = TestBed.inject(SystemStore);
    store.loadSettings();
    TestBed.inject(HttpTestingController).expectOne('/api/v1/system/settings').flush(settingsPayload(false));
    await settle(fixture);
    expect(pageActions(el).querySelector('sb-overflow-menu button.trigger')).toBeNull();
    store.edit(store.fields()[0], 'changed');
    await settle(fixture);
    expect(menuIds(el)).toEqual(['discard']);
    const dirty = pageActions(el).querySelector('.dirty')!;
    expect(dirty.textContent!.trim()).toBe('Unsaved settings');
    expect(dirty.compareDocumentPosition(pageActions(el).querySelector('sb-overflow-menu')!)
      & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('gives a viewer no Restart and no menu trigger', async () => {
    role = 'viewer';
    const { fixture, el } = await mount('logs');
    TestBed.inject(SystemStore).loadSettings();
    TestBed.inject(HttpTestingController).expectOne('/api/v1/system/settings').flush(settingsPayload(true));
    await settle(fixture);
    expect(actions(el)).toHaveLength(0);
    expect(pageActions(el).querySelector('sb-overflow-menu button.trigger')).toBeNull();
  });
});

describe('systemMenu (v278 §3)', () => {
  it('offers Clear log on Logs and Discard on Settings while dirty, destructive and admin-only', () => {
    expect(systemMenu('logs', false, false)).toEqual([
      { id: 'clear-log', label: 'Clear log…', destructive: true, adminOnly: true },
    ]);
    expect(systemMenu('settings', true, true)).toEqual([
      { id: 'discard', label: 'Discard changes…', destructive: true, adminOnly: true, disabled: true },
    ]);
    expect(systemMenu('settings', false, false)).toEqual([]);
    for (const tab of ['scan', 'providers', 'events', 'users'] as const) expect(systemMenu(tab, true, false)).toEqual([]);
  });
});
```

`mount()` calls `signInAs(role)` after `configureTestingModule`.

Rewrite the old-position pins in `describe('System on sb-page (v195 Phase 4, §5.2)')` (V278-27 inventory rows):
- 'renders the page title … scope bar …': delete (replaced by the toolbar test above; any `h1` assertion
  R3 left goes with it).
- 'puts Clear log in the header on Logs …' → 'puts Clear log in the ⋯ on Logs …': replace the
  `const [clear] = actions(el)` block and `clear.click()` with `await pick(fixture, 'clear-log');`; the dialog,
  `confirmTwoStep`, DELETE request and close assertions stay.
- 'puts Restart bot in the header on Scan …' → '… in the toolbar …': `restart.textContent` becomes
  `restart.querySelector('.action-label')!.textContent!.trim()`; the rest stays.
- 'offers no restart where the deployment cannot …': unchanged (`actions(el)` is now the visible buttons).
- 'puts Discard in the header only while …' → '… in the ⋯ only while …': before the edit expect
  `menuIds(el)` `[]`; after it read the marker from `pageActions(el).querySelector('.dirty')`, replace
  `discard.click()` with `await pick(fixture, 'discard')`; the dialog and `store.dirty()` checks stay; the final
  line becomes `expect(menuIds(el)).toEqual([])` (no trigger, so `[]`).
- 'cancelling a dialog runs nothing': `actions(el)[0].click()` becomes `await pick(fixture, 'clear-log')`.
- 'puts no command in the header on Providers' → 'puts no command in the ⋯ on Providers':
  `expect(menuIds(el)).toEqual([])`.
- In `describe('System tabs …')` the two `sb-page header.bar .actions button` reads become
  `expect(menuIds(el)).toEqual([])` (Users and Events have no menu row; Restart needs settings, not loaded).
- `describe('System tab body slides (v256 §1)')`: delete it if R2 left it (A14); keep only its last case,
  renamed 'keeps the tab body a one-column grid', since `.tab-body` stays a grid.
- 'keeps every destructive control and its dialog out of the tab bodies': unchanged.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/system/system.spec.ts`
Expected: FAIL — `systemMenu` is not exported; the tab bar is still in `[page-scope]`.

- [ ] **Step 3: Implement (`system.ts`)**

- Imports: add `Icon` (`../../ui/icon`), `IfAdminDirective` (`../../auth/if-admin.directive`), `OverflowItem`,
  `OverflowMenu` (`../../ui/overflow-menu`); drop `TabSlide` if R2 left it. Add `Icon`, `IfAdminDirective`,
  `OverflowMenu` to `imports`.
- Delete `TAB_ACTION` and its comment; add `SystemMenuAction` and `systemMenu` above `@Component` with a doc
  comment citing v278 §3 (the old per-tab conditions kept as menu rows).
- Template, in this order inside `<sb-page>`:

```html
<sb-tab-bar page-toolbar [tabs]="tabs" [active]="activeTab()" (activeChange)="goToTab($event)" />

<div page-actions class="page-actions">
  @if (store.dirty()) {
    <span class="dirty" role="status">Unsaved settings</span>
  }
  @if (store.restartAvailable()) {
    <button *sbIfAdmin sb-button variant="danger-quiet" type="button" data-action="restart" class="restart sb-hit"
            aria-label="Restart bot" [loading]="store.restarting()" (click)="asking.set('restart')">
      <sb-icon name="system" /><span class="action-label">Restart bot</span>
    </button>
  }
  <sb-overflow-menu [asOf]="true" [items]="pageMenu()" (picked)="ask($event)" />
</div>

<div page-primary class="tab-body"> … the existing @switch, unchanged … </div>
```

  Keep the `.dirty` comment; keep the three `sb-confirm-dialog`s unchanged (titles, holds, consequences).
- Members: delete `action`; add
  `protected readonly pageMenu = computed(() => systemMenu(this.activeTab(), this.store.dirty(), this.store.saving()));`
  `picked` emits `string` and `asking` stays `signal<SystemAction | null>`, so the menu goes through
  `protected ask(id: string): void { if (id === 'clear-log' || id === 'discard') this.asking.set(id); }`.
- Rewrite the class doc comment's `sb-page` paragraph: the tab bar is the toolbar's view switch after the
  Health · Versions section tabs; Restart is the one visible button wherever the deployment can restart;
  Clear log (Logs) and Discard (Settings, while a draft exists) are `⋯` rows; every command keeps its confirm.

- [ ] **Step 4: Stylesheet (`system.component.scss`)**

- Keep `:host`, `.page-actions { display: contents; }`, `.dirty`, `.tab-body` (rewrite the first comment:
  "sb-page lays out the toolbar and the primary slot").
- Add `.restart { display: inline-flex; align-items: center; gap: var(--space-6); }`.
- Add `@include phone { .action-label { display: none; } }` (add `@use 'sb' as *;` at the top if absent).

Run the Step 2 command, then:

```bash
for s in src/app/workspaces/system/system.memory.spec.ts src/app/workspaces/workspace-consistency.spec.ts src/app/ui/async-coverage.spec.ts; do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "$s" || break
done
```

Expected: PASS, `0 failed`. If `system.memory.spec.ts` pins `[page-scope]`, move it to `[page-toolbar]` and
add the file to the commit.

- [ ] **Step 5: Three widths and the budget**

Run: `node frontend/scripts/layout-audit.mjs --only /system --measure primary-top`
Expected: exit 0 for `/system` and its `?tab=` entries. At 1440 one toolbar row: Health · Versions, then the
six tabs, then (right) the as-of mark, Restart, `⋯`; the active tab's body starts within
`PRIMARY_TOP_BUDGET.plain`. At 768 the same row wraps only if it must, never a sideways page scroll. At 390
row 1 the icon-only Restart and `⋯`, row 2 the section tabs and the six tabs as one scrolling, faded strip.
For the report, list which tab bodies draw their own grids (`git grep -n "grid-template-columns" frontend/src/app/workspaces/system/*-tab*.scss`):
they keep them (spec "per tab"); this task does not recompose a tab body.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/system/system.ts frontend/src/app/workspaces/system/system.component.scss frontend/src/app/workspaces/system/system.spec.ts
git commit -m "feat(system): tabs in the page toolbar, Restart as the one button, Clear log and Discard in the page menu"
```

### Task V278-32: Versions and Research

**Model:** sonnet — two read-only pages re-slotted onto the frame (toolbar, primary, wide secondary) with their load states kept; template moves and spec rewrites against named selectors, no new logic.

**Files:**
- Modify: `frontend/src/app/workspaces/versions/versions.ts`, `frontend/src/app/workspaces/versions/versions.component.scss`, `frontend/src/app/workspaces/versions/versions.spec.ts`
- Modify: `frontend/src/app/workspaces/research/research.ts`, `frontend/src/app/workspaces/research/research.component.scss`, `frontend/src/app/workspaces/research/research.spec.ts`
- Read only (run): `versions.memory.spec.ts`, `research.memory.spec.ts`

**Interfaces:**
- Consumes: V278-4 (`[page-toolbar]` → `div.toolbar-left`, `div.primary.slot`, `div.secondary.slot`, a secondary child with the plain attribute `wide` spans 12, `.sb-prose` = 72ch); V278-5 (section tabs first in `.toolbar-left`: Health · Versions on `/system/versions`, Analytics · Research · Reports on `/insights/research`); V278-7 (`sb-split-host` opens its side pane from `SPLIT_FROM_PX` 1280 at 480px, a drawer below, a bottom sheet below 640 — no change here); `asyncInputs` (`ui/async.ts:271`: once `data()` is non-null, `loading` and `error` are false/null); `VersionsStore.data()`, `components()`, `current()`, `filter()`, `visible()`; `ResearchStore.data()`; v277 A8 (the `chip` button variant is gone: the Running-now buttons and Research's verdict toggles are whatever R2 made them).
- Produces: `Versions.releasesShown: Signal<boolean>`; `Research.ledgerShown: Signal<boolean>` (both `data() !== null && !async().empty`). Nothing consumed later.

Spec §3: **Versions** — toolbar: the component chips as the view switch; primary: the lane strip (wide);
secondary: the release timeline at prose width. **Research** — no toolbar, no figures; primary: Strategy
registry (wide); secondary: Pre-registration ledger (wide), its detail in the §1.4 pane from 1280, a drawer
below. §1.3: prose blocks cap at 72ch. Author's call 3 of this part (the ledger draws once data arrived).

- [ ] **Step 1: Gate**

```bash
git grep -n "sb-filter-chips" frontend/src/app                       # A8: empty
git grep -n "variant=\"chip\"" frontend/src/app/workspaces/versions frontend/src/app/workspaces/research   # read: what R2 left
git grep -n "export const SPLIT_FROM_PX = 1280" frontend/src/app/ui/split-host.ts   # V278-7
git grep -n "sb-prose" frontend/src/styles.scss                        # V278-4
grep -n "versions/\|research/" .superpowers/sdd/progress.md            # V278-27 inventory rows for this task
```

Expected: as commented. Read `versions.ts`, `research.ts` and both specs as left by v277 R2/R3 (R3 removed the
`h1` assertions with A1; R2 replaced the chip variant). Keep whatever button markup R2 gave the Running-now row
and the verdict toggles: this task moves them, it does not restyle them.

- [ ] **Step 2: Rewrite the Versions spec (failing)**

In `versions.spec.ts` add:

```ts
describe('Versions on the v278 frame (§3)', () => {
  async function loaded(payload: VersionHistory = SIX): Promise<HTMLElement> {
    const fixture = seed(payload);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('puts the Running-now components in the toolbar, label first, one button per component', async () => {
    const el = await loaded();
    const bar = el.querySelector('sb-page .toolbar-left [page-toolbar]')!;
    const row = bar.querySelector('sb-control-row.headline .row')!;
    expect(row.firstElementChild!.textContent!.trim()).toBe('Running now');
    expect(row.querySelectorAll('button')).toHaveLength(SIX.components.length);
    expect(el.querySelector('sb-page div.primary.slot sb-control-row.headline')).toBeNull();
  });

  it('draws the lane strip in the primary slot and the timeline and pager in one wide prose secondary', async () => {
    const el = await loaded();
    const primary = el.querySelector('sb-page div.primary.slot > [page-primary]')!;
    expect(primary.tagName.toLowerCase()).toBe('sb-async');
    expect(primary.querySelector('.strip .lane')).not.toBeNull();
    expect(primary.querySelector('sb-timeline, sb-pagination')).toBeNull();
    const secondary = el.querySelectorAll('sb-page div.secondary.slot > [page-secondary]');
    expect(secondary).toHaveLength(1);
    expect(secondary[0].hasAttribute('wide')).toBe(true);
    expect(secondary[0].classList).toContain('sb-prose');
    expect(secondary[0].querySelector('sb-timeline')).not.toBeNull();
    expect(secondary[0].lastElementChild!.tagName.toLowerCase()).toBe('sb-pagination');
    expect(el.querySelector('[page-scope], [page-kpis]')).toBeNull();
  });

  it('draws no timeline, pager or Running-now row before the history arrives or when it is empty', async () => {
    const { fixture } = seedUnflushed();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-timeline, sb-pagination, sb-control-row.headline')).toBeNull();
    const empty = await loaded({ ...SIX, components: [], current: {}, live: {}, releases: [] });
    expect(empty.querySelector('sb-timeline, sb-pagination, sb-control-row.headline')).toBeNull();
    expect(empty.textContent).toContain('No version history');
  });
});
```

Rewrite the old-position pins (V278-27 inventory rows): 'puts "Running now" in the chip row …' keeps its
baseline and source assertions but reads the row from `sb-page [page-toolbar] sb-control-row.headline .row`
and counts `button` (not `button.chip`, which R2 may have renamed); 'keeps the timeline and its pager in one
primary element, with no scope bar' is deleted (replaced above); 'puts the stale-history notice at the header
right …' only renames "header right" to "toolbar right" (its selectors already read `[page-actions]`).

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/versions/versions.spec.ts`
Expected: FAIL — the Running-now row and the timeline are still inside the primary `sb-async`.

- [ ] **Step 3: Implement Versions (`versions.ts`, `versions.component.scss`)**

- Template order inside `<sb-page>`:
  1. `<div page-toolbar class="running">` holding `@if (store.components().length) { <sb-control-row class="headline">…the existing label and @for, unchanged… </sb-control-row> }`.
  2. The existing `<div page-actions class="head-status">` (stale notice), unchanged.
  3. The existing `<sb-async page-primary …>` with every input, empty reason and hint unchanged, now holding
     only: `.basis`, `.strip` (with `#strip`), the hover tooltip, `.legend`, `.ticks`, the density note.
  4. `<div page-secondary wide class="releases sb-prose">` holding `@if (releasesShown()) { … }` around the
     filter notice (`p.filtered`), the "No releases carry that version" line, `sb-timeline` (its
     `#releaseBody` template unchanged) and `sb-pagination`, in that order.
- Member: `protected readonly releasesShown = computed(() => this.store.data() !== null && !this.async().empty);`
- Rewrite the template's leading comment (toolbar: the components; primary: the strip; secondary: the
  releases at prose width) and keep every other comment with the element it describes.
- SCSS: `.running { display: contents; }` (the control row is the toolbar's item, so it wraps inside the
  toolbar rather than widening the page: keep the "Chips WRAP and lanes STACK" comment and point it at the
  toolbar); `.releases { display: grid; gap: var(--space-14); min-width: 0; }`.

Run the Step 2 command, then `… --include src/app/workspaces/versions/versions.memory.spec.ts`.
Expected: PASS, `0 failed` (the first-load contract and 'does not widen when components are added' included).

- [ ] **Step 4: Rewrite the Research spec (failing)**

In `research.spec.ts` add:

```ts
describe('Research on the v278 frame (§3)', () => {
  it('puts the registry alone in the primary slot and the ledger with its split pane in one wide secondary', () => {
    const { fixture } = create();
    const el = fixture.nativeElement as HTMLElement;
    const primary = el.querySelector('sb-page div.primary.slot > [page-primary]')!;
    expect(primary.querySelector('sb-panel[heading="Strategy registry"]')).not.toBeNull();
    expect(primary.querySelector('sb-panel[heading="Pre-registration ledger"], sb-split-host')).toBeNull();
    const secondary = el.querySelectorAll('sb-page div.secondary.slot > [page-secondary]');
    expect(secondary).toHaveLength(1);
    expect(secondary[0].hasAttribute('wide')).toBe(true);
    const list = secondary[0].querySelector('sb-split-host.research-split .research-body')!;
    expect(list.querySelector('sb-panel[heading="Pre-registration ledger"]')).not.toBeNull();
    expect(list.querySelector('sb-panel[heading="Strategy registry"]')).toBeNull();
    expect(list.lastElementChild!.classList).toContain('disclaimer');
    expect(el.querySelector('[page-toolbar], [page-actions], [page-scope], [page-kpis]')).toBeNull();
  });

  it('caps the ledger detail at prose width', () => {
    expect(componentCss('app/workspaces/research/research.ts')).toMatch(/\.detail\s*\{[^}]*max-width:\s*72ch/);
  });

  it('shows one error on a failed first load, and no ledger or split pane', async () => {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(), provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(), ResearchStore,
    ] });
    const fixture = TestBed.createComponent(Research);
    const http = TestBed.inject(HttpTestingController);
    TestBed.inject(ResearchStore).load();
    http.expectOne('/api/v1/research/ledger').flush(
      { error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
    http.match('/api/v1/analytics/registry').forEach((r) => r.flush({ registry: [] }));
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-split-host')).toBeNull();
    expect(el.querySelector('sb-page div.secondary.slot [page-secondary]')!.children).toHaveLength(0);
  });
});
```

Imports to add: `componentCss` from `../../ui/testing/component-css`.

Rewrite the old-position pins: 'keeps the registry above the ledger and the footer last, in one primary
element' is deleted (replaced above); 'keeps the row drawer in the split host, with no header action or scope
bar' keeps its three assertions unchanged (the split host still holds the drawer). Every
`sb-split-host.research-split …` read in `describe('Research ledger detail in sb-split-host …')` stays.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/research/research.spec.ts`
Expected: FAIL — the registry is still inside the split host.

- [ ] **Step 5: Implement Research (`research.ts`, `research.component.scss`)**

- Template inside `<sb-page>`:
  1. `<sb-async page-primary …>` — the outer `sb-async` with every input, `emptyReason="no-data-yet"`, titles,
     `shape` and `(retry)` unchanged, holding only the Strategy registry `sb-panel` (its inner
     `measured-zero` `sb-async` and table unchanged).
  2. `<div page-secondary wide class="ledger">` holding `@if (ledgerShown()) { <sb-split-host class="research-split" pageKey="research" [selection]="selection" [heading]="store.selected()?.id ?? ''"> … </sb-split-host> }`.
     Its `split-list` is `<div split-list class="research-body">` with the Pre-registration ledger `sb-panel`
     (toolbar, table, caption, unchanged) then `<p class="disclaimer">`. The `<ng-template sbSplitDetail>`
     and its `sb-async` are unchanged.
  3. The three cell templates (`#tierCell`, `#verdictCell`, `#hypothesisCell`) stay at the end, outside every
     slot, so `viewChild.required` resolves them whether or not the ledger is drawn.
- Member: `protected readonly ledgerShown = computed(() => this.store.data() !== null && !this.async().empty);`
- Rewrite the template's leading comment and the class doc comment's "Two stacked sections" paragraph:
  the registry is the primary block, the ledger the wide secondary panel; its detail opens beside it from
  1280 (`sb-split-host`), a drawer below.
- SCSS: `.detail` gains `max-width: 72ch;`; add `.ledger { min-width: 0; }`.

Run the Step 4 command, then `… --include src/app/workspaces/research/research.memory.spec.ts` and
`… --include src/app/ui/async-coverage.spec.ts`.
Expected: PASS, `0 failed`.

- [ ] **Step 6: Three widths and the budget**

```bash
node frontend/scripts/layout-audit.mjs --only /system/versions --measure primary-top
node frontend/scripts/layout-audit.mjs --only /insights/research --measure primary-top --widths 390,768,1279,1280,1440 --open detail
```

Expected: exit 0. Versions at 1440: one toolbar row (Health · Versions, Running now and its buttons; they wrap
inside the toolbar if there are many, never a sideways scroll), the strip across 12 columns, the timeline at
72ch under it. Research at 1280 and 1440: the registry across 12, the ledger across 12, a ledger row opens the
480px side pane; at 1279 and 768 the drawer; at 390 the bottom sheet. The registry's top within
`PRIMARY_TOP_BUDGET.plain`.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/versions/versions.ts frontend/src/app/workspaces/versions/versions.component.scss frontend/src/app/workspaces/versions/versions.spec.ts
git commit -m "feat(versions): components in the toolbar, lane strip primary, timeline at prose width"
git add frontend/src/app/workspaces/research/research.ts frontend/src/app/workspaces/research/research.component.scss frontend/src/app/workspaces/research/research.spec.ts
git commit -m "feat(research): registry primary, ledger and its split pane as the wide secondary"
```

### Task V278-33: Reports and Guide

**Model:** sonnet — two pages re-slotted onto the frame: a tab bar moved into the toolbar with a grid laid inside one tab component, and the Guide search moved per width with a phone toggle; bounded template and SCSS work against named selectors.

**Files:**
- Modify: `frontend/src/app/workspaces/reports/reports.ts`, `frontend/src/app/workspaces/reports/reports.component.scss`, `frontend/src/app/workspaces/reports/reports.spec.ts`
- Modify: `frontend/src/app/workspaces/reports/attribution-tab.ts`, `frontend/src/app/workspaces/reports/attribution-tab.component.scss` (the grid lives in the tab; author's call 4)
- Modify: `frontend/src/app/workspaces/guide/guide.ts`, `frontend/src/app/workspaces/guide/guide.component.scss`, `frontend/src/app/workspaces/guide/guide.spec.ts`
- Read only (run): `reports.memory.spec.ts`, `attribution-tab.spec.ts`, `guide.memory.spec.ts`

**Interfaces:**
- Consumes: V278-4 (`[page-toolbar]` → `div.toolbar-left`, `[page-actions]` → `div.toolbar-right .actions`, `div.primary.slot`, global `.sb-grid-12`, `.sb-span-6`, `.sb-span-12`, `.sb-prose`); V278-5 (Analytics · Research · Reports section tabs first in `.toolbar-left` on `/insights/reports`; Guide has no sections); `TabBar` (`sb-tab-bar`); `Icon` name `'search'`; `ViewportService.isPhone()`/`isNarrow()` (Guide's `tocMode`); v277 A1 (no `heading`/`description` inputs on `sb-page`), A14 (no `sbTabSlide`).
- Produces: `Guide.searchOpen: WritableSignal<boolean>` (phone only); DOM `button.guide-search-toggle` (phone, in `[page-actions]`), `div.guide-tools[page-toolbar]`; `sb-expectancy-attribution-tab` host class `sb-grid-12`. Nothing consumed later except by V278-34's checks.

Spec §3: **Reports** — toolbar: Expectancy attribution / Gate counterfactual; no figures; primary: Verdict of
record at prose width, then the latest-reading pair; secondary: Factors and splits in pairs. **Guide** — the
search field in the toolbar from 640, an icon below; primary: the contents rail beside the article capped at
72ch, the v274 rail widths kept. Author's calls 4 and 5 of this part.

- [ ] **Step 1: Gate**

```bash
git grep -n "sbTabSlide" frontend/src/app/ui                                       # A14: empty
git grep -n "TabSlide" frontend/src/app/workspaces/reports/reports.ts              # read: what R2 left
git grep -n "heading\]\|description\]" frontend/src/app/workspaces/guide/guide.ts   # read: A1 removed sb-page's inputs
git grep -n "'search'" frontend/src/app/ui/icon.ts                                  # non-empty
grep -n "reports/\|guide/" .superpowers/sdd/progress.md                             # V278-27 inventory rows
```

Expected: as commented. Remove any `TabSlide` import or `[sbTabSlide]`/`[slideOrder]` binding R2 left in
`reports.ts`, with `tabOrder`. If `guide.ts` still binds `[heading]` on `sb-page` and the input still exists,
leave it (R3 owns titles); if the input is gone, R3 already removed the binding.

- [ ] **Step 2: Reports spec (failing)**

In `reports.spec.ts`, inside `describe('Reports on sb-page (v195 Phase 4)')` (rename it
`'Reports on the v278 frame (§3)'`), replace 'puts the generated-at marker at the header right and the tabs
in the scope bar' with:

```ts
it('puts the two report tabs in the toolbar after the section tabs, the marker at its right, no scope row', () => {
  const { fixture } = loaded();
  const bar = host(fixture).querySelector('sb-page .toolbar-left [page-toolbar]')!;
  expect(bar.tagName.toLowerCase()).toBe('sb-tab-bar');
  expect([...bar.querySelectorAll('[role="tab"]')].map((t) => t.textContent!.trim()))
    .toEqual(['Expectancy attribution', 'Gate counterfactual']);
  const sections = host(fixture).querySelector('sb-page .toolbar-left sb-section-tabs');
  if (sections) expect(sections.compareDocumentPosition(bar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(host(fixture).querySelector('sb-page .toolbar-right .actions sb-freshness')).not.toBeNull();
  expect(host(fixture).querySelector('[page-scope], [page-kpis]')).toBeNull();
  expect(host(fixture).querySelector('sb-page .danger, sb-page .danger-quiet')).toBeNull();
});

it('lays the attribution report on the 12-column grid: verdict at prose width, latest across, the rest in pairs', () => {
  const { fixture } = loaded();
  const tab = host(fixture).querySelector('sb-page div.primary.slot sb-expectancy-attribution-tab')!;
  expect(tab.classList).toContain('sb-grid-12');
  const blocks = [...tab.children].filter((c) => c.matches('sb-panel, p.footer'));
  const [verdict, latest, ...rest] = blocks;
  const footer = rest.pop()!;
  expect(verdict.getAttribute('heading')).toBe('Verdict of record');
  expect([...verdict.classList]).toEqual(expect.arrayContaining(['sb-span-12', 'sb-prose']));
  expect(latest.classList).toContain('sb-span-12');
  expect(rest.length).toBeGreaterThan(0);
  for (const panel of rest) expect(panel.classList, panel.getAttribute('heading') ?? '').toContain('sb-span-6');
  expect(footer.matches('p.footer.sb-span-12.sb-prose')).toBe(true);
  expect(componentCss('app/workspaces/reports/attribution-tab.ts')).not.toMatch(/:host\s*\{[^}]*gap:/);
});
```

Keep 'keeps the report and the footer in one primary element' (the `.report-body` is still the one primary
element, disclaimer last) and 'imports Page and no SectionHead'. Delete `describe('Reports tab body slides
(v256 §1)')` if R2 left it, keeping only its last case, renamed 'keeps the report body a grid'. The tab-click
test 'writes a tab switch to the URL …' is unchanged (it reads `sb-tab-bar [role="tab"]`).

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/reports/reports.spec.ts`
Expected: FAIL — the tab bar is in `[page-scope]`; the attribution host has no `sb-grid-12`.

- [ ] **Step 3: Implement Reports**

- `reports.ts`: `<sb-tab-bar page-toolbar [tabs]="tabs" [active]="store.tab()" (activeChange)="goToTab($event)" />`
  (was `page-scope`); `sb-freshness page-actions` and the `.report-body` primary (async, then disclaimer)
  unchanged. Rewrite the class doc comment's first paragraph: "the freshness marker at the toolbar's right,
  the tab strip as the toolbar's view switch after the Insights section tabs".
- `attribution-tab.ts`: add `host: { class: 'sb-grid-12' }`. Classes, in template order: Verdict of record
  panel `class="sb-span-12 sb-prose"`; the latest-reading panel `class="sb-span-12"`; Factors, every
  per-dimension panel and Direction and horizon splits `class="sb-span-6"`; `p.footer` gains
  `sb-span-12 sb-prose`. Add one comment above the first panel: v278 §3 — the verdict reads first at prose
  width, the latest reading across, the rest in pairs from 1024 (one column below).
- `attribution-tab.component.scss`: replace `:host { display: grid; gap: var(--space-14); }` with
  `:host { min-width: 0; }` (the global grid gives the layout and the gutter). Every other rule stays.
- `gates-tab.ts` is not touched: one Verdicts table across the page.

Run the Step 2 command, then
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/reports/attribution-tab.spec.ts`
and the same for `src/app/workspaces/reports/reports.memory.spec.ts`.
Expected: PASS, `0 failed` (the one-verdict-chip rule in `attribution-tab.spec.ts` holds: no panel moved).

- [ ] **Step 4: Guide spec (failing)**

In `guide.spec.ts` replace 'places the field in the rail, the drawer or under the picker by width' with:

```ts
it('puts the field in the page toolbar from 640, and nowhere in the rail or the drawer', async () => {
  const { el } = await openGuide('what-it-is');
  expect(el.querySelectorAll('.guide-search')).toHaveLength(1);
  expect(el.querySelector('sb-page .toolbar-left [page-toolbar].guide-tools .guide-search input')).not.toBeNull();
  expect(el.querySelector('nav.guide-rail .guide-search')).toBeNull();
  expect(el.querySelector('button.guide-search-toggle')).toBeNull();

  installDialogPolyfill();
  const tablet = await openGuide('what-it-is', { width: 'tablet' });
  expect(tablet.el.querySelector('sb-page [page-toolbar] .guide-search')).not.toBeNull();
  tablet.el.querySelector<HTMLButtonElement>('.guide-bar button.guide-contents')!.click();
  await settle(tablet.fixture);
  expect(tablet.el.querySelector('sb-drawer .guide-search')).toBeNull();
  expect(tablet.el.querySelector('sb-page .toolbar-right .actions button')).toBeNull();
});

it('phone: a search icon in the toolbar opens the field under the picker, and a followed result closes it', async () => {
  const { el, fixture, http } = await openGuide('what-it-is', { width: 'phone' });
  expect(el.querySelector('.guide-search')).toBeNull();
  const toggle = el.querySelector<HTMLButtonElement>('sb-page .toolbar-right .actions button.guide-search-toggle')!;
  expect(toggle.getAttribute('aria-label')).toBe('Search the guide');
  expect(toggle.getAttribute('aria-expanded')).toBe('false');
  expect(toggle.querySelector('sb-icon')).not.toBeNull();
  toggle.click();
  await settle(fixture);
  expect(toggle.getAttribute('aria-expanded')).toBe('true');
  expect(el.querySelector('.guide-bar sb-select.guide-picker + .guide-search')).not.toBeNull();
  typeQuery(el, 'Glossary');
  await settle(fixture);
  http.match((r) => r.url.startsWith('/api/v1/guide/')).forEach((r) => r.flush(GLOSSARY));
  await settle(fixture);
  vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
  el.querySelector<HTMLAnchorElement>('a.guide-result')!.click();
  await settle(fixture);
  expect(el.querySelector('.guide-search')).toBeNull();
  expect(toggle.getAttribute('aria-expanded')).toBe('false');
});
```

Add to `describe('Guide page styles (source)')`:

```ts
it('keeps the v274 rail column and the 72ch article, and drops the toolbar results under the field', () => {
  const css = componentCss('app/workspaces/guide/guide.ts');
  expect(css).toMatch(/grid-template-columns:\s*minmax\(14rem, 18rem\) minmax\(0, 1fr\)/);
  expect(css).toMatch(/sb-guide \.guide-chapter\s*\{[^}]*max-width:\s*72ch/);
  expect(css).toMatch(/sb-guide \.guide-tools \.guide-results\s*\{[^}]*position:\s*absolute/);
});
```

The other search tests type through `.guide-search input`, which is now in the toolbar from 640: they stay.
The phone test 'phone: a labelled chapter picker …' stays; the tablet Contents tests read
`button.guide-contents` and stay. If the 'loads nothing more until the reader searches' or later search tests
mount with `width: 'phone'`, click `button.guide-search-toggle` first.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/guide/guide.spec.ts`
Expected: FAIL — the field is still in the rail; no toggle.

- [ ] **Step 5: Implement Guide (`guide.ts`, `guide.component.scss`)**

- Imports: add `Icon` (`../../ui/icon`) to the file and to `imports`.
- Template inside `<sb-page>`, before the primary:

```html
<div page-toolbar class="guide-tools">
  @if (tocMode() !== 'picker') {
    <ng-container *ngTemplateOutlet="search" />
  }
</div>
<div page-actions class="guide-actions">
  @if (tocMode() === 'picker') {
    <button sb-button type="button" class="guide-search-toggle sb-hit" aria-label="Search the guide"
            [attr.aria-expanded]="searchOpen()" (click)="toggleSearch()">
      <sb-icon name="search" />
    </button>
  }
</div>
```

- Primary: the picker bar keeps `sb-select.guide-picker`, then `@if (searchOpen()) { <ng-container *ngTemplateOutlet="search" /> }`;
  the drawer holds only `contents` (search removed); the rail holds only `contents` (search removed).
- Members: `protected readonly searchOpen = signal(false);`
  `protected toggleSearch(): void` — flips `searchOpen`; when it closes, `query.set('')`.
  `picked()` also sets `searchOpen` to `false`.
- SCSS (all selectors under `sb-guide`, encapsulation None): `sb-guide .guide-tools, sb-guide .guide-actions { display: contents; }`;
  `sb-guide .guide-tools .guide-search { position: relative; width: min(24rem, 100%); }`;
  `sb-guide .guide-tools .guide-results { position: absolute; top: 100%; left: 0; z-index: var(--z-popover, 20); width: min(32rem, calc(100vw - 2 * var(--space-14))); max-height: 60vh; overflow-y: auto; background: var(--surface-raised); border: 1px solid var(--border); border-radius: var(--panel-inner-radius); }`
  (use the z-index token the repo defines for popovers: `git grep -n "\-\-z-" frontend/src/styles/_tokens.scss`; the literal fallback goes if a token exists).
  Keep `.guide-body`'s `minmax(14rem, 18rem) minmax(0, 1fr)` and `.guide-chapter { max-width: 72ch }` as they are;
  delete rules that styled the field inside the rail only (`.guide-rail .guide-search` if present).
- Rewrite the class doc comment: the search field is the toolbar's left side from 640, an icon below.

Run the Step 4 command, then `… --include src/app/workspaces/guide/guide.memory.spec.ts`.
Expected: PASS, `0 failed`.

- [ ] **Step 6: Three widths and the budget**

```bash
node frontend/scripts/layout-audit.mjs --only /insights/reports --measure primary-top --widths 390,768,1023,1024,1440
node frontend/scripts/layout-audit.mjs --only /guide --measure primary-top --widths 390,768,1023,1024,1440
```

Expected: exit 0. Reports at 1440: one toolbar row (Analytics · Research · Reports, the two report tabs, the
generated-at marker); the verdict block no wider than 72ch; the latest-reading pair across; Factors and the
dimension panels two by two; at 1023 and below one column. Guide at 1440: the search field on the toolbar
row, its results dropping over the page; rail beside the 72ch article; at 768 the field in the toolbar, the
Contents button above the article; at 390 the search icon on row 1, the picker above the article, no sideways
scroll. The first block's top within `PRIMARY_TOP_BUDGET.plain` on both routes.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/reports/reports.ts frontend/src/app/workspaces/reports/reports.component.scss frontend/src/app/workspaces/reports/reports.spec.ts frontend/src/app/workspaces/reports/attribution-tab.ts frontend/src/app/workspaces/reports/attribution-tab.component.scss
git commit -m "feat(reports): report tabs in the toolbar, attribution on the 12-column grid with the verdict at prose width"
git add frontend/src/app/workspaces/guide/guide.ts frontend/src/app/workspaces/guide/guide.component.scss frontend/src/app/workspaces/guide/guide.spec.ts
git commit -m "feat(guide): search in the page toolbar from 640, a search icon below"
```

### Task V278-33b: Credit and the UI gallery on the frame

**Model:** haiku — Credit gains one prose cap and a frame pin; the gallery's existing sb-page demo is rewired to the new slots with every value given here; no logic beyond opening an existing dialog and drawer.

**Files:**
- Modify: `frontend/src/app/workspaces/credit/credit.component.scss`, `frontend/src/app/workspaces/credit/credit.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts`, `frontend/src/app/workspaces/gallery/gallery.component.scss` (only if a demo rule names the old header), `frontend/src/app/workspaces/gallery/gallery.spec.ts`

**Interfaces:**
- Consumes: V278-3 (`OverflowMenu`, `OverflowItem`; DOM `button.trigger`, `button.item[data-id]`, `.item.destructive`); V278-4 (`[page-toolbar]` → `div.toolbar-left`, `[page-actions]` → `div.toolbar-right .actions`, `div.secondary.slot`, `wide`); V278-6 (`StatStrip.figures`, host class `figure-row`); the gallery's existing `drawerOpen`, `headerConfirmOpen`, `scopeOptions`, `scopeValue` members; v277 A1 (no `heading`/`description` inputs on `sb-page`).
- Produces: gallery member `protected readonly pageMenu: readonly OverflowItem[]` (`[{ id: 'demo-clear', label: 'Clear demo log…', destructive: true }]`), `viewOptions`/`viewValue` (a two-option demo view switch). Nothing consumed later except V278-34's one-button pin.

Spec §3: **Credit** — no toolbar, no figures; v274 B2 layout unchanged, the frame only. §1.3: the Credit bio is a
prose block capped at 72ch. **UI gallery** — the frame only; its content unchanged. The gallery is the
`sb-page` reference page, so its demo slots move to the v278 frame (author's call 6) and it must pass the
one-button pin V278-34 extends to every route: today its one visible button is the destructive "Clear demo
log", which §1.1 forbids.

- [ ] **Step 1: Gate**

```bash
git grep -n "page-toolbar" frontend/src/app/ui/page.ts                       # V278-4: non-empty
git grep -n "figures = input" frontend/src/app/ui/stat-strip.ts               # V278-6: non-empty
git grep -n "heading\]\|description\]" frontend/src/app/workspaces/credit/credit.ts   # read: what R3 left on <sb-page>
grep -n "credit/\|gallery/" .superpowers/sdd/progress.md                     # V278-27 inventory rows
```

Expected: as commented. Read `credit.ts` and `gallery.ts`'s `sb-page` block (lines ~300–330 and ~1110–1155)
and both specs as left by V278-4 and v277 R3.

- [ ] **Step 2: Credit spec (failing)**

Add to `credit.spec.ts`:

```ts
describe('CreditPage: on the v278 frame (§3)', () => {
  it('draws no toolbar row, no figures and no secondary: the v274 page is the primary block', async () => {
    await mount(FILLED);
    expect(q('sb-page div.primary.slot > .credit')).not.toBeNull();
    expect(q('[page-toolbar], [page-actions], [page-scope], [page-kpis], [page-secondary]')).toBeNull();
  });

  it('caps the bio at prose width', () => {
    const css = componentCss('app/workspaces/credit/credit.ts', 'sb-credit-page');
    expect(ruleBody(css, '.credit-bio')).toContain('max-width: 72ch;');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/credit/credit.spec.ts`
Expected: FAIL — `.credit-bio` has no `max-width`. (The first case passes already; it pins the frame.)

- [ ] **Step 3: Credit stylesheet**

In `credit.component.scss` add `max-width: 72ch;` to `.credit-bio` with the comment
`/* v278 §1.3: a prose block is capped at 72ch. */`. Nothing else in Credit changes.

Run the Step 2 command, then `… --include src/app/workspaces/credit/public-credit.spec.ts`.
Expected: PASS, `0 failed`.

- [ ] **Step 4: Gallery spec (failing)**

In `gallery.spec.ts`, in `describe('the gallery is the sb-page reference …')`, replace 'fills every slot …' and
'demos the header action as danger-quiet, behind its confirm' with:

```ts
it('fills every v278 slot: view switch, one button and ⋯, scope, figure row, primary, a secondary pair and a wide panel', () => {
  const { el } = mount();
  for (const slot of ['[page-toolbar]', '[page-actions]', '[page-scope]', '[page-kpis]', '[page-primary]']) {
    expect(el.querySelectorAll(`sb-page ${slot}`), slot).toHaveLength(1);
  }
  expect(el.querySelector('sb-page .toolbar-left [page-toolbar]')!.tagName.toLowerCase()).toBe('sb-segmented');
  expect(el.querySelector('sb-page [page-kpis]')!.matches('sb-stat-strip.figure-row')).toBe(true);
  const secondary = [...el.querySelectorAll('sb-page div.secondary.slot > [page-secondary]')];
  expect(secondary.map((p) => p.hasAttribute('wide'))).toEqual([false, false, true]);
  expect(el.querySelector('sb-page [page-primary] sb-stat-tile .thin')).not.toBeNull();
});

it('demos one non-destructive visible button and the destructive action as a ⋯ row behind its confirm', () => {
  const { fixture, el } = mount();
  const actions = el.querySelector('sb-page .toolbar-right .actions')!;
  const buttons = [...actions.querySelectorAll<HTMLButtonElement>('button[data-action]')];
  expect(buttons.map((b) => b.dataset['action'])).toEqual(['demo-primary']);
  expect(buttons[0].className).not.toMatch(/danger/);
  buttons[0].click();
  fixture.detectChanges();
  expect(el.querySelector('sb-drawer dialog[open]')).not.toBeNull();

  actions.querySelector<HTMLButtonElement>('sb-overflow-menu button.trigger')!.click();
  fixture.detectChanges();
  const row = actions.querySelector<HTMLButtonElement>('button.item[data-id="demo-clear"]')!;
  expect(row.classList).toContain('destructive');
  row.click();
  fixture.detectChanges();
  expect(el.querySelector('dialog[open]')!.textContent).toContain('Clear the demo log?');
});
```

If the as-of test ('shows both as-of mark states …') still reads an old header selector after V278-4, point it
at `sb-page .toolbar-right sb-as-of-mark` and expect `''` as before. 'demos every destructive confirm with a
hold' and the KPI-order test stay unchanged.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: FAIL — no `[page-toolbar]`; the visible button is still `demo-clear`.

- [ ] **Step 5: Gallery (`gallery.ts`)**

- Imports: add `OverflowItem`, `OverflowMenu` (`../../ui/overflow-menu`); add `OverflowMenu` to `imports`.
- `sb-page` block, in this order (replace the old actions demo and its comment):

```html
<!-- v278 §1.1: the toolbar. Left, the page's view switch (after any section tabs);
     right, the as-of mark, ONE visible button (never a destructive one) and the page ⋯,
     where a destructive action lives behind its confirm. -->
<sb-segmented page-toolbar label="View (demo)" [options]="viewOptions" [(value)]="viewValue" />
<div page-actions class="page-actions">
  <button sb-button type="button" data-action="demo-primary" (click)="drawerOpen.set(true)">Open demo drawer</button>
  <sb-overflow-menu [asOf]="true" [items]="pageMenu" (picked)="headerConfirmOpen.set(true)" />
</div>
```

  The scope demo stays `page-scope` (comment: "the filters row"). The KPI strip gains `[figures]="true"`
  (comment: "the figure row, at most 6, at most 4 on a phone"). Secondary: keep the two panels, rewrite their
  help text to "Two columns of 6 from 1024px, one column below." and "An empty slot takes no space, so a page
  without secondary panels shows no gap."; add a third
  `<sb-panel page-secondary wide heading="Wide secondary panel"><p class="sb-help">A panel marked wide spans all 12 columns.</p></sb-panel>`.
  Rewrite the comment above the secondary panels to match.
- Members: `protected readonly pageMenu: readonly OverflowItem[] = [{ id: 'demo-clear', label: 'Clear demo log…', destructive: true }];`
  `protected readonly viewOptions: SegmentOption[] = [{ value: 'table', label: 'Table' }, { value: 'cards', label: 'Cards' }];`
  `protected readonly viewValue = signal('table');`
  Update the `headerConfirmOpen` comment ("the page ⋯'s destructive row") and the confirm's consequence text
  to "Nothing is cleared: this is the gallery's demo of a page-menu action."
- The killswitch and housekeeping demos in the reference body are unchanged.

Run the Step 4 command. Expected: PASS, `0 failed`.

- [ ] **Step 6: Three widths**

```bash
node frontend/scripts/layout-audit.mjs --only /credit --measure primary-top
node frontend/scripts/layout-audit.mjs --only /ui --measure primary-top --open dialog
```

Expected: exit 0. Credit unchanged at every width except a bio no wider than 72ch; no toolbar row drawn. The
gallery at 1440: one toolbar row (View demo, Open demo drawer, `⋯`), four figures in one row, two secondary
panels side by side and the wide one under them; at 390 row 1 the button and `⋯`, row 2 the view switch.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/credit/credit.component.scss frontend/src/app/workspaces/credit/credit.spec.ts
git commit -m "feat(credit): bio capped at prose width; frame pinned"
git add frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.component.scss frontend/src/app/workspaces/gallery/gallery.spec.ts
git commit -m "feat(gallery): demo the v278 frame: view switch, one button and the page menu, figure row, wide panel"
```

### Task V278-34: Release-2 docs and check

**Model:** sonnet — closes the release-2 inventory, widens one static pin to every route, writes two decided doc lines, then runs the release gate across every route, width, theme and session and judges each finding against its owning task.

**Files:**
- Modify: `frontend/src/app/workspaces/workspace-consistency.spec.ts` (`ONE_BUTTON_PAGES` → every route; V278-25 promised it, controller note on part 7)
- Modify: `docs/claude/ui-design.md` § Page frame (v278) and `AGENTS.md` (one rule clarified: a restart is not a destructive action; the Guide search icon is the phone form of a toolbar field)
- Modify: `frontend/scripts/layout-audit.allow.json` (release-1 entries removed; an entry is added back only for a canvas, third-party chart or browser-native finding, with reason and date)
- Modify: the guide chapters `python scripts/dev/guide_sources.py` names, if any (none expected)
- Output (git-ignored): `logs/v252-shots/v278-r2-after/`, `logs/v252-shots/compare-v278-r2-before-v278-r2-after.md`, `logs/v252-shots/review/index.html`; results in the task report and `.superpowers/sdd/progress.md`

**Interfaces:**
- Consumes: V278-25 (`ONE_BUTTON_PAGES`, `visibleButtons`, `PAGE_ROUTES`, § Page frame (v278)); V278-26 (release-1 audit and allow-list state, `ROUTES` = 40); V278-27 (`v278-r2-before` for the ten release-2 routes, the `v278 release-2 spec inventory`); V278-2 (`--only`, `--measure primary-top,chrome`, `PRIMARY_TOP_BUDGET`, `PRUNE_WIDTHS`); v277 A17 (`THEMES`); `ui_screenshot_diff.py` `capture --label … --replay-har|--record-har [--only ROUTE]`, `compare --before … --after …`, `review --before … --after …`.
- Produces: `ONE_BUTTON_PAGES` equal to `PAGE_ROUTES`; the release-2 verdict (audit exit codes per theme and session, the `chrome` line, allow-list changes, the compare table, the review page path) for the controller, who shows the partner Calendar and Risk before release 2 merges.

Spec §4: release 2 merges on its own, only when its pages' specs pin their slots and every old-position spec
is rewritten or deleted; the audit exits 0 at 390, 768, 1023, 1024, 1280, 1440 and 1920 in both themes with
`--open detail,dialog,fullscreen` and the budget per route; screenshots before and after every route; the
partner sees Calendar and Risk before deploy; guide chapters describing a page's layout are updated in the
release that changes it. This task fixes no page: a finding goes back to its owner.

| Route | Owning tasks |
|---|---|
| `/calendar` | V278-28 |
| `/calendar/:date` | V278-29 |
| `/risk` | V278-30 |
| `/system` and its tabs | V278-31 |
| `/system/versions`, `/insights/research` | V278-32 |
| `/insights/reports`, `/guide` | V278-33 |
| `/credit`, `/ui` | V278-33b |
| a release-1 route | its release-1 task (V278-26's owners table): a question for the controller |
| any route, toolbar / figures / grid / split pane / menu | V278-3, V278-4, V278-5, V278-6, V278-7 |

- [ ] **Step 1: Gate — every release-2 page task is on the branch**

```bash
for id in 27 28 29 30 31 32 33 33b; do
  grep -qw "V278-$id" .superpowers/sdd/progress.md || echo "missing V278-$id"
done
git grep -n "export function systemMenu" frontend/src/app/workspaces/system/system.ts          # V278-31
git grep -n "ledgerShown" frontend/src/app/workspaces/research/research.ts                      # V278-32
git grep -n "guide-search-toggle" frontend/src/app/workspaces/guide/guide.ts                    # V278-33
git grep -n "demo-primary" frontend/src/app/workspaces/gallery/gallery.ts                       # V278-33b
git grep -n "const ONE_BUTTON_PAGES" frontend/src/app/workspaces/workspace-consistency.spec.ts  # V278-25
git grep -n "export const THEMES" frontend/scripts/layout-audit-lib.mjs                         # A17
```

Expected: the loop prints nothing; every grep prints a line. Otherwise stop `BLOCKED:` with the output. Use
the two names `THEMES` holds wherever this task says `<theme 1>` / `<theme 2>`.

- [ ] **Step 2: Close the release-2 inventory**

```bash
grep -n "v278 release-2 spec inventory" -A 40 .superpowers/sdd/progress.md
git diff --name-only "$(git merge-base main HEAD)"..HEAD -- 'frontend/src/**/*.spec.ts'
```

Every spec file in the inventory appears in the diff (modified or deleted), or its row names a reason it
needed no change. A file that does neither stops the task `BLOCKED:` naming it and its owning task. Then append
under the inventory heading: `- closed by V278-34 on <date>: every entry rewritten or deleted.`

- [ ] **Step 3: One visible button on every route (failing first)**

In `workspace-consistency.spec.ts`, inside `describe('one visible button per page (v278 §1.1)')`, add before the
existing cases:

```ts
it('covers every routed page (release 2 closed the list)', () => {
  expect([...ONE_BUTTON_PAGES]).toEqual([...PAGE_ROUTES]);
});
```

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: FAIL — `ONE_BUTTON_PAGES` lists the seven release-1 routes.

Replace the `ONE_BUTTON_PAGES` declaration and its doc comment with:

```ts
/** v278 §1.1: every routed page holds at most one button of its own in
 *  [page-actions]; every other page action is a row of the page ⋯
 *  (sb-overflow-menu, whose buttons live in its own template). Risk's one
 *  button is the killswitch, the one destructive action §1.1 lets be the
 *  visible one; it still counts as the page's one. */
const ONE_BUTTON_PAGES = PAGE_ROUTES;
```

Run the same command. Expected: PASS, `0 failed`. A page over one button is not edited here: stop `BLOCKED:`
naming it, its count and its owning task (table above).

- [ ] **Step 4: `docs/claude/ui-design.md` and `AGENTS.md`**

In § Page frame (v278), at the end of the **One visible button.** bullet add: "A restart that loses no data
(System's Restart bot) may be the visible button, still behind its hold-to-confirm; clearing or discarding data
never is." At the end of the **Phones.** bullet add: "A toolbar field (the Guide search) becomes an icon button
that opens the field in the page body." In the bullet's `Pinned by` paragraph nothing changes.

In `AGENTS.md`, extend the v278 sentence V278-25 added to the `ui-design.md` bullet with: "a data-safe restart
may be the visible button; clearing data never is."

```bash
python scripts/dev/sync_codex.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
```

Expected: no skill or agent changes; the mirror test passes, `0 failed`.

- [ ] **Step 5: Guide chapters**

```bash
python scripts/dev/guide_sources.py "$(git merge-base main HEAD)"..HEAD
```

Expected: exit 0. Update each chapter named (the sentence describing that page's layout, and its
`reviewed_for`); with none named, record `guide: no reader-visible change` in the report and under the
inventory, for the release-2 close-out commit.

- [ ] **Step 6: Remove the release-1 allow entries**

```bash
git log --format='%h %ad %s' --date=short -- frontend/scripts/layout-audit.allow.json | grep -i "v278"
```

For each commit listed, `git show <h> -- frontend/scripts/layout-audit.allow.json` names the entries it added.
Delete every one of them from `entries` (release 1 allowed them before release 2 recomposed the pages; spec §4
and `ui-design.md` take only canvas, third-party chart and browser-native findings). No commit listed means
nothing to remove; say so.

- [ ] **Step 7: The audit, both themes, every width, with the budget**

Local instance up and signed in as in V278-1 Step 5 (`.env` credentials loaded in the script, never printed).
Run one at a time (40 routes × 7 widths each), in the background if needed, keeping each `audit.json`:

```bash
for theme in "<theme 1>" "<theme 2>"; do
  node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "$theme" \
    --open detail,dialog,fullscreen --measure primary-top,chrome || echo "exit $? ($theme)"
done
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "<theme 1>" --session viewer --measure primary-top
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "<theme 1>" --session anonymous
```

Expected: every run exits 0. If the `chrome @1440 … budget …` line derives a budget other than
`PRIMARY_TOP_BUDGET`, stop `BLOCKED:` with the line (re-deriving it is V278-2's step).

For each finding, in this order, record it in the report:
1. On a release-2 route (table above): not fixed here; stop `BLOCKED:` with route, width, theme, check,
   selector and the owning task.
2. A finding that one of Step 6's removed entries used to cover, inside a canvas, a third-party chart or a
   browser-native part: add it back as a new entry with `reason` naming why release 2 left it and `date` today.
3. On a release-1 route: stop `BLOCKED:` as in 1, naming the release-1 task.
4. A `primary-top` finding anywhere: never allow-listed; `BLOCKED:` as in 1.

Then prune: `node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --theme "<theme 1>" --widths 390,768,1440 --prune`.
Expected: exit 0; entries it prints as `STALE` are gone from the file.

- [ ] **Step 8: `v278-r2-after` screenshots and the review page**

```bash
DAY=$(python -c "import json;print(next(r for r in json.load(open('scripts/dev/ui_screenshot_plan.json'))['routes'] if r.startswith('calendar/')))")
for r in calendar "$DAY" risk system system/versions insights/research insights/reports guide credit ui; do
  python scripts/dev/ui_screenshot_diff.py capture --label v278-r2-after --replay-har --only "$r" || break
done
python scripts/dev/ui_screenshot_diff.py compare --before v278-r2-before --after v278-r2-after
python scripts/dev/ui_screenshot_diff.py review --before v278-r2-before --after v278-r2-after
```

Expected: each capture ends on a `100% …` line and exits 0 (same ten routes as V278-27, both themes). On a
`not_found` HAR abort, record that route (`capture --label v278-r2-after --record-har --only "<route>"`) and
re-run the loop; name it in the report. `compare` exits 1 (layouts changed on purpose) and writes
`compare-v278-r2-before-v278-r2-after.md`; `review` prints `wrote …/review/index.html`. Open no more than 4 images
yourself; for Calendar and Risk at 390 and 1440 list the changed region names from the compare table.

- [ ] **Step 9: Hand the review to the controller**

Do not ask the partner and do not merge. The report ends with: the inventory closed, the one-button pin, the
doc lines, the guide result, allow-list entries removed and any added back (with reasons), STALE entries pruned,
audit exit codes per theme and session, the `chrome` line, and the review page path. Append the same summary to
`.superpowers/sdd/progress.md` under `## v278 release-2 check (<date>)`. The controller shows the partner the
review page (Calendar and Risk; spec §4) and merges release 2 only on the partner's answer.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/workspaces/workspace-consistency.spec.ts
git commit -m "test(v278): one visible button on every routed page"
git add docs/claude/ui-design.md AGENTS.md
git add docs/guide/ 2>/dev/null || true
git commit -m "docs(v278): release-2 rules: a data-safe restart may be the visible button; toolbar fields on a phone"
git add frontend/scripts/layout-audit.allow.json
git commit -m "chore(v278): release-1 layout-audit allow entries removed after release 2"
```

(A commit with nothing staged is skipped; `.superpowers/sdd/progress.md` is not committed.)
