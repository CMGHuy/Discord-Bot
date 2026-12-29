# v277 — Trading desk, release 3, part 6: "Open activity" replaces the dock

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.2 "Where each current element goes", and "Brief-time corrections, release 3", items 9 and 10)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-63, V277-63c, V277-63b. Part 5 is merged first: the status button sits in the bar and its menu's "Open activity" still calls `DockState.reveal()` (V277-62), the alarm and killswitch chips, the trend strip and the phone pills are gone (V277-62, V277-62b). This part gives the Live panel its one home: "Open activity" opens the existing `sb-live-dock` body inside `sb-drawer` at every width (a right drawer from 640px, a bottom sheet below, as `sb-drawer` already behaves), owned by the shell. The docked column, the strip under the tape, the edge tab, the fold strip, the sheet and `DockState` are deleted, so the column's 320px goes back to every page (V277-63). Then the words and preference helpers only they read leave `live-state.ts`, and the as-of mark check and the screenshot plan open "Open activity" instead of the strip (V277-63c). Last, split view stops folding a column that no longer exists (V277-63b). The stored `shell.dock` value stays on the server, unread (schema-evolution: no migration rewrites a key nobody reads).

The layout audit's `dock` check still looks for `aside.live-column` after this part; V277-66 replaces it with the `status` check, so no task here runs the audit.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Releases 1 and 2 and parts 1–5 edited several of the files below: find code by selector or symbol, never by a line number quoted here, and keep every edit those tasks made that this task does not name.

# Phase 34: "Open activity" replaces the dock

### Task V277-63: "Open activity" drawer replaces the strip, column, edge tab, fold strip and sheet

**Model:** sonnet — a shell-owned overlay replacing five surfaces and a root service, with close-on-navigation and gate rows pinned by DOM tests at five widths.

Spec §3.2 and correction 9: "Open activity" shows the Live panel in an `sb-drawer` at every width; the docked column, the strip, the edge tab and the fold strip go and the column's width goes back to the page. The drawer's body is the existing `sb-live-dock` (its four sections unchanged); the drawer draws the heading "Activity" and the close control, so the dock loses its own head, `variant` and `close`. The shell owns `activityOpen`: the status menu asks (V277-60d closes the menu first), the drawer reports its close (×, Escape, backdrop, the phone sheet's swipe), and leaving the page closes it. A query change or `RouteRefreshService`'s same-URL refresh keeps it open — the rule `DockState` kept for its sheet (layout audit 2026-11-06). Nothing is stored. `liveWarnings` and the dock preference helpers lose their last reader here; V277-63c deletes them (split at the 20 KB cap).

**Files:**
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/shell/live/live-dock.ts`, `frontend/src/app/shell/live/live-dock.component.scss`, `frontend/src/app/shell/live/live-dock.spec.ts`
- Modify: `frontend/src/app/ui/primitives.spec.ts`, `frontend/src/app/ui/layout.spec.ts`, `tests/.audit-keep.toml`
- Modify (created by release 1, V277-14; on `main` once the start gate holds): `frontend/src/app/ui/warn-readers.spec.ts`
- Delete (all under `frontend/src/app/shell/live/`): `live-strip.ts`, `live-strip.component.scss`, `live-strip.spec.ts`, `live-edge-tab.ts`, `live-edge-tab.component.scss`, `live-edge-tab.spec.ts`, `live-fold-strip.ts`, `live-fold-strip.component.scss`, `live-fold-strip.spec.ts`, `live-sheet.ts`, `live-sheet.component.scss`, `live-sheet.spec.ts`, `dock-state.ts`, `dock-state.spec.ts`

**Interfaces:**
- Consumes: V277-62's `sb-status-button` in the bar (`(activityRequested)`, `button.status-trigger`) and `Shell.statusEntries` (reads `this.live.heat()`, `this.clock()`); V277-60c/60d's `sb-status-menu button.status-activity`; `Drawer` (`sb-drawer`, `ui/layout.ts`: inputs `open`, `heading`, output `closed`; a `<dialog>` with `header h2`, `button.close`); `installDialogPolyfill` (`testing/dialog-polyfill.ts`); `provideMotion`; the shell's private `url` signal.
- Produces (ledger contract): `Shell.activityOpen: WritableSignal<boolean>` (public, starts `false`), `Shell.openActivity(): void`, `Shell.closeActivity(): void`; `<sb-drawer class="activity-drawer" heading="Activity">`, a child of `div.shell` at every width, holding `<sb-live-dock />` only while open; `LiveDock` without `variant`, `close` or `.dock-head` (`div.dock` > the four sections). `div.workspace-row` stays and holds only `main.workspace`. Deleted: `DockState`, dock-state's `pathOf`, `LiveStrip`, `LiveEdgeTab`, `liveSummaryLabel`, `LiveFoldStrip`, `LiveSheet`, `Shell.dock`, `.liveNow`, `.dockWarnings`, `.heatText`, `.awaitingCount`. V277-66's audit opens `header.topbar button.status-trigger`, then `button.status-activity`, then reads `sb-drawer.activity-drawer dialog`.

- [ ] **Step 1: Write the failing tests**

**`shell.spec.ts`.**

(a) Imports: delete `import { FOLDED_LIVE_PX } from '../ui/split-host';` and `import { SplitLayoutService } from '../ui/split-layout.service';` (only the folded describe read them); add `computed` to the `@angular/core` import.

(b) In 'runs the tape as a strip under the top bar, not inside it (v195 Phase 3)', the comment `// v203 Moved: the workspace now sits in .workspace-row beside the Live column.` becomes `// v277: .workspace-row holds the workspace alone; the Live panel opens in the activity drawer.`

(c) Replace the whole `describe('shell live dock (v203)', …)` block (to its closing `});`, with the nested folded describe and V277-62's `openActivity` helper) with:

```ts
describe('shell activity drawer (v277 §3.2, correction 9)', () => {
  const NOW = Date.parse('2026-10-29T13:00:00Z');
  const viewport = signal<Viewport>('lg');
  const at = '2026-10-29T12:59:00Z';
  const SNAPSHOT = {
    heat: { availability: 'ok', as_of: at, reason: null, open_pct: 5.1, cap_pct: 6, utilisation_pct: 85, open_amount: 2459,
            cap_amount: 2893, headroom_pct: 0.9, headroom_amount: 434, balance: 48210, includes_resting: true },
    awaiting: { availability: 'ok', as_of: at, reason: null, count: 3, next_expiry: null },
    killswitch: { availability: 'ok', as_of: at, reason: null, engaged: false, since: null, detail: null },
    events: [], events_meta: { availability: 'ok', as_of: at, missing: [] },
  };

  beforeEach(() => {
    installDialogPolyfill();
    viewport.set('lg');
    TestBed.configureTestingModule({
      providers: [...shellProviders(['dashboard', 'trades', 'risk'].map((path) => ({ path, component: Blank }))), provideMotion(false)],
    });
    TestBed.overrideProvider(CLOCK, { useValue: signal(NOW) });
    TestBed.overrideProvider(ViewportService, { useValue: {
      viewport,
      isPhone: computed(() => viewport() === 'xs'),
      isNarrow: computed(() => viewport() === 'xs' || viewport() === 'sm'),
      finePointer: signal(false),
      listboxSelect: signal(false),
    } });
  });

  async function settle(fixture: { detectChanges(): void; whenStable(): Promise<unknown> }): Promise<void> {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  async function mount(url: string) {
    await TestBed.inject(Router).navigateByUrl(url);
    const fixture = createShell();
    await settle(fixture);
    const backend = TestBed.inject(HttpTestingController);
    for (const request of backend.match((r) => r.url.endsWith('/system/preferences'))) request.flush({ preferences: {} });
    for (const request of backend.match((r) => r.url.endsWith('/live'))) request.flush(SNAPSHOT);
    await settle(fixture);
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }

  /** The status menu's "Open activity": the menu closes, then the shell opens the drawer. */
  async function openActivity(fixture: ComponentFixture<Shell>, el: HTMLElement): Promise<void> {
    el.querySelector<HTMLButtonElement>('header.topbar button.status-trigger')!.click();
    await settle(fixture);
    el.querySelector<HTMLButtonElement>('sb-status-menu button.status-activity')!.click();
    await settle(fixture);
  }

  const drawer = (el: HTMLElement) => el.querySelector<HTMLDialogElement>('sb-drawer.activity-drawer dialog')!;

  it.each<Viewport>(['xs', 'sm', 'md', 'lg', 'xl'])('draws no live column, strip, edge tab, fold strip or sheet at %s', async (width) => {
    viewport.set(width);
    const { el } = await mount('/dashboard');
    expect(el.querySelector('aside.live-column, sb-live-strip, sb-live-edge-tab, sb-live-fold-strip, sb-live-sheet')).toBeNull();
    expect(el.querySelector('sb-live-dock')).toBeNull();
    const row = el.querySelector('.main > .workspace-row')!;
    expect(row.className).toBe('workspace-row');
    expect([...row.children].map((child) => child.tagName.toLowerCase())).toEqual(['main']);
    expect(drawer(el).open).toBe(false);
  });

  it.each<Viewport>(['xs', 'sm', 'md', 'lg'])('opens Open activity as a drawer headed Activity, holding the Live panel, at %s', async (width) => {
    viewport.set(width);
    const { fixture, el } = await mount('/trades');
    await openActivity(fixture, el);
    expect(fixture.componentInstance.activityOpen()).toBe(true);
    expect(drawer(el).open).toBe(true);
    expect(drawer(el).querySelector('header h2')!.textContent!.trim()).toBe('Activity');
    expect([...drawer(el).querySelectorAll('sb-live-dock .dock > *')].map((node) => node.tagName.toLowerCase()))
      .toEqual(['sb-live-bot', 'sb-live-awaiting', 'sb-live-heat', 'sb-live-activity']);
    expect(el.querySelector('header.topbar button.status-trigger')!.getAttribute('aria-expanded')).toBe('false');
  });

  it('closes from its close button, drops the panel and stores nothing', async () => {
    const { fixture, el } = await mount('/trades');
    await openActivity(fixture, el);
    drawer(el).querySelector<HTMLButtonElement>('header button.close')!.click();
    await settle(fixture);
    expect(fixture.componentInstance.activityOpen()).toBe(false);
    expect(drawer(el).open).toBe(false);
    expect(el.querySelector('sb-live-dock')).toBeNull();
    expect(TestBed.inject(PreferencesStore).values()['shell.dock']).toBeUndefined();
  });

  it('stays open on a query change of the same page and closes on leaving it', async () => {
    const { fixture, el } = await mount('/trades');
    await openActivity(fixture, el);
    await TestBed.inject(Router).navigateByUrl('/trades?status=OPEN');
    await settle(fixture);
    expect(drawer(el).open).toBe(true);
    await TestBed.inject(Router).navigateByUrl('/risk');
    await settle(fixture);
    expect(drawer(el).open).toBe(false);
    expect(el.querySelector('sb-live-dock')).toBeNull();
  });

  it('keeps the docked column out of the stylesheet', () => {
    const css = SHELL_CSS.replace(/\/\*[\s\S]*?\*\//g, '');
    expect(css).not.toMatch(/live-column|--dock-width|dock-open|dock-collapsed|dock-folded/);
  });
});
```

**`live/live-dock.spec.ts`.** `mount` loses its parameter (`function mount() { const fixture = TestBed.createComponent(LiveDock); fixture.detectChanges(); return { fixture, el: fixture.nativeElement as HTMLElement }; }`) and every `mount('docked')` becomes `mount()`. Replace 'holds the four sections in order under a Live head' and 'collapses from an icon button when docked, and closes from a text button in the sheet' with:

```ts
  it('holds the four sections in order and no head of its own: the activity drawer heads and closes it', () => {
    const { fixture, el } = mount();
    expect([...el.querySelectorAll('.dock > *')].map((node) => node.tagName.toLowerCase()))
      .toEqual(['sb-live-bot', 'sb-live-awaiting', 'sb-live-heat', 'sb-live-activity']);
    expect(el.querySelector('.dock-head, .dock-title, .dock-close')).toBeNull();
    expect('variant' in fixture.componentInstance).toBe(false);
    expect('close' in fixture.componentInstance).toBe(false);
  });
```

Keep the other three tests ('never touches RiskStore …' still finds six `.ts` sources in `shell/live/`, more than five).

`public-credit.spec.ts`'s `LIVE_PARTS` is V277-63c's (it only lists parts that must not exist, so stale names pass).

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/live/live-dock.spec.ts`
Expected: FAIL — the shell still draws `aside.live-column` from 1024px and `sb-live-strip` below; no `sb-drawer.activity-drawer`; `LiveDock` still has `variant`, `close` and `.dock-head`.

- [ ] **Step 3: Implement**

**`live/live-dock.ts`.** In the template delete the whole `<div class="dock-head"> … </div>` block (the "Live" title and the `@if (variant() === 'docked') { … } @else { … }` close buttons); the four sections stay exactly as they are. In the class delete `variant`, the eslint comment and `close`. Delete the `Button` and `Icon` imports and their names in `imports: [...]`; the `@angular/core` import becomes `import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';`. The doc comment becomes:

```ts
/**
 * The Live panel -- v203 (spec v202 §4); v277 §3.2: the body of the shell's
 * activity drawer ("Open activity" in the status menu), at every width. Four
 * sections: Bot, Plans awaiting order, Portfolio heat, Activity. It reads
 * LiveStore (/live) and the root ConnectionStore and nothing else: never the
 * risk workspace store, never /risk. The drawer draws the heading and the close.
 */
```

**`live/live-dock.component.scss`.** Replace the whole file with:

```scss
:host {
  display: block;
  min-width: 0;
}
/* v277: the body of the activity drawer, whose .body pads it and whose header names it. */
.dock {
  display: flex;
  flex-direction: column;
  gap: var(--space-14);
}
.dock > * + * {
  padding-top: var(--space-14);
  border-top: 1px solid var(--border);
}
```

**`shell.ts`.**
1. Delete the imports of `DockState`, `LiveEdgeTab`, `LiveFoldStrip`, `LiveSheet` and `LiveStrip`; the `live-state` import becomes `import { KillswitchState, phaseOf, statusEntries as rankedStatus } from './live/live-state';`; add `import { Drawer } from '../ui/layout';`. In `imports: [...]` delete `LiveEdgeTab, LiveFoldStrip, LiveStrip, LiveSheet` and add `Drawer`.
2. Replace the block from `/* -- v203: the Live dock (spec v202 §4) ---` through the `awaitingCount` line (`dock`, `live`, `liveNow`, `dockWarnings`, `heatText`, `awaitingCount`) with:

```ts
  /* -- v277 §3.2: "Open activity" -- the Live panel in a drawer ---------- */

  /** /live: the heat the status ranks (rank 7); the Live panel reads the store itself. */
  protected readonly live = inject(LiveStore);

  /** The activity drawer's open state. The shell owns it: the status menu's
   *  "Open activity" asks, the drawer reports its close, leaving the page closes it. */
  readonly activityOpen = signal(false);
  /** The page, without query or fragment: a filter change or RouteRefreshService's
   *  same-URL refresh must not shut a drawer the trader has just opened. */
  private readonly pagePath = computed(() => this.url().split(/[?#]/, 1)[0]);
  private readonly closeActivityOffPage = effect(() => {
    this.pagePath();
    untracked(() => this.activityOpen.set(false));
  });

  openActivity(): void {
    this.activityOpen.set(true);
  }

  closeActivity(): void {
    this.activityOpen.set(false);
  }
```

V277-62's status block (`liveValues`, `regime`, `killswitchState`, `statusEntries`) stays after it.

**`shell.html`.**
1. In the status button: `(activityRequested)="dock.reveal()"` → `(activityRequested)="openActivity()"`.
2. Delete the v203 comment about the 40px strip under the tape and the `@if (!dock.docked()) { <sb-live-strip … /> }` block.
3. Replace the v203 comment above the workspace row and the row's opening tag (with its three `[class.dock-…]` bindings) with:

```html
    <!-- The workspace takes the full width at every size: the Live panel opens in the
         activity drawer from the status menu (v277 §3.2). -->
    <div class="workspace-row">
```

4. Delete the `@if (dock.docked()) { … <aside class="live-column" …> … </aside> }` block after `</main>`, with its v254 comment.
5. Replace the v203 comment about the Live dock as a sheet and the `<sb-live-sheet … />` element with:

```html
  <!-- v277 §3.2 (correction 9): "Open activity" shows the Live panel in a drawer at every width,
       from the right from 640px and as a bottom sheet below. The shell owns it; leaving the
       page closes it. The panel exists only while the drawer is open. -->
  <sb-drawer class="activity-drawer" heading="Activity" [open]="activityOpen()" (closed)="closeActivity()">
    @if (activityOpen()) {
      <sb-live-dock />
    }
  </sb-drawer>
```

**`shell.component.scss`.** The v203 comment above `.workspace-row` becomes `/* The workspace row: the page alone at every width (v277 §3.2: the Live panel opens in the activity drawer). */`. Delete `.dock-open { … }`, `.dock-collapsed { … }`, the v254 comment with `.dock-folded { … }`, `.live-column.folded { … }` and `.live-column { … }`; `.workspace-row` and `.workspace-row > .workspace` stay.

**Gates.**
- `ui/layout.spec.ts`, `'leaves every sticky element on its current offset; …'`: delete the pin `'app/shell/shell top=var(--topbar-h)',` (its only rule was `.live-column`); `'app/shell/shell top=0'` and `'app/ui/split-host top=var(--topbar-h)'` stay.
- `ui/primitives.spec.ts` `RAW_BUTTON_ALLOWLIST`: delete the rows for `shell/live/live-edge-tab.ts`, `shell/live/live-strip.ts` and `shell/live/live-fold-strip.ts` and the v254 comment line above the last. In the v203 comment above them, "a chip, the status button, an edge tab or a full-width strip" (as V277-62 left it) becomes "a chip or the status button", and "(dot + words, a rotated 40px tab, a state line)" becomes "(dot + words, a label and a count)".
- `ui/warn-readers.spec.ts`: delete every `KEEP`, `EXEMPT` or `PENDING_WARN` row naming `app/shell/live/live-edge-tab`, `app/shell/live/live-strip`, `app/shell/live/live-fold-strip` or `app/shell/live/live-sheet`; the `live-*-section` rows stay.
- `tests/.audit-keep.toml`: delete the lines whose keys are

```text
"frontend/src/app/shell/live/live-edge-tab.spec.ts::LiveEdgeTab > takes the warning tone and names it for %s"
"frontend/src/app/shell/live/live-strip.spec.ts::LiveStrip (v203) > takes the edge tab warning tone and names %s"
"frontend/src/app/shell/shell.spec.ts::shell live dock (v203) > folded while a split detail is open (spec v254 §1.2) > clips the folded column on both axes: the 1px border leaves 55px for the 56px strip"
```

  and any further line `git grep -n "live-edge-tab\|live-strip\|live-fold-strip\|live-sheet\|dock-state\|shell live dock" -- tests/.audit-keep.toml` prints.

- [ ] **Step 4: Run the specs, the gates and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/live/live-dock.spec.ts --include src/app/shell/live/live-state.spec.ts --include src/app/shell/status/status-button.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/layout.spec.ts --include src/app/ui/split-host.spec.ts`
Expected: PASS, 0 failed (`split-host.spec.ts` builds its own `aside.live-column` until V277-63b).

Run: `git grep -nE "sb-live-strip|LiveStrip|sb-live-edge-tab|LiveEdgeTab|liveSummaryLabel|sb-live-fold-strip|LiveFoldStrip|sb-live-sheet|LiveSheet|DockState|dock-state|dockWarnings|liveNow|live-column|dock\.reveal" -- frontend/src tests/.audit-keep.toml`
Expected: only `ui/split-host.ts` and its spec (V277-63b), the new shell describe's absence checks, and `LIVE_PARTS` (V277-63c).

Run: `git grep -n "live-column" -- frontend/src/app/shell/shell.html` — Expected: no output (v278 gate A3). Run: `git grep -n "Killswitch unknown" -- frontend/src/app/shell` — Expected: at least `live/live-state.ts` (A4). Run: `git grep -nP "\x08" -- frontend/src frontend/scripts` — Expected: no output.

- [ ] **Step 5: Commit**

```bash
git rm -q frontend/src/app/shell/live/live-strip.ts frontend/src/app/shell/live/live-strip.component.scss frontend/src/app/shell/live/live-strip.spec.ts frontend/src/app/shell/live/live-edge-tab.ts frontend/src/app/shell/live/live-edge-tab.component.scss frontend/src/app/shell/live/live-edge-tab.spec.ts frontend/src/app/shell/live/live-fold-strip.ts frontend/src/app/shell/live/live-fold-strip.component.scss frontend/src/app/shell/live/live-fold-strip.spec.ts frontend/src/app/shell/live/live-sheet.ts frontend/src/app/shell/live/live-sheet.component.scss frontend/src/app/shell/live/live-sheet.spec.ts frontend/src/app/shell/live/dock-state.ts frontend/src/app/shell/live/dock-state.spec.ts
git add frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/app/shell/live/live-dock.ts frontend/src/app/shell/live/live-dock.component.scss frontend/src/app/shell/live/live-dock.spec.ts frontend/src/app/ui/primitives.spec.ts frontend/src/app/ui/layout.spec.ts frontend/src/app/ui/warn-readers.spec.ts tests/.audit-keep.toml
git commit -m "feat(v277): Open activity shows the Live panel in a drawer; the docked column, strip, edge tab, fold strip and sheet deleted (V277-63)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-63c: The dock's words and preference helpers deleted; the as-of check and the screenshot plan open "Open activity"

**Model:** sonnet — deletions in the one wording module plus a browser check re-pointed at the new drawer, each pinned by a unit test that fails while the old names remain.

Split from V277-63 at the 20 KB cap. After V277-63 nothing reads `liveWarnings`, `warningLabel`, `LiveWarning`/`LiveWarningInput` or the dock preference helpers (`DOCK_PREF_KEY`, `DOCK_DEFAULT_OPEN`, `dockDefaultOpen`, `readDockOpen`, `writeDockOpen`): the status (V277-59/59b) words every state now. They go from `live-state.ts` with their specs; their staleness cases (out of session, unknown session, before `/health` answers) are already pinned through `statusEntries` by V277-59's tests. The stored `shell.dock` value stays on the server, unread: no migration rewrites a key nobody reads (`docs/claude/schema-evolution.md`). Three readers outside the shell still reach for the strip or the sheet: the v249 as-of mark check's `checkDegraded` (part 2 handoff: V277-58b left it), the screenshot plan's `live-sheet` state, and `public-credit.spec.ts`'s `LIVE_PARTS`; each opens or names "Open activity" instead. `heatStripText`, `liveTime`, `isStale`, `heatTone`, `scanStale` stay: the status menu and the Live panel read them.

**Files:**
- Modify: `frontend/src/app/shell/live/live-state.ts`, `frontend/src/app/shell/live/live-state.spec.ts`
- Modify: `frontend/src/app/ui/freshness.ts` (doc comment), `frontend/src/app/stores/live.store.ts` (doc comment), `frontend/src/app/workspaces/credit/public-credit.spec.ts`
- Modify: `frontend/scripts/v249-as-of-mark-check.mjs`, `frontend/scripts/v249-as-of-mark-check-lib.mjs`, `frontend/scripts/v249-as-of-mark-check-lib.test.mjs`
- Modify: `scripts/dev/ui_screenshot_plan.json`

**Interfaces:**
- Consumes: V277-63's `sb-drawer.activity-drawer` and the status menu's `button.status-activity` (V277-60c); V277-62's `button.status-trigger`; V277-58b's edits to the v249 check (find code by symbol: `checkDegraded`, `withoutDockChoice`, `degradedVerdict`, `DEGRADED_WORDS`).
- Produces: `ACTIVITY_SELECTORS = Object.freeze({ trigger: 'header.topbar button.status-trigger', activity: 'button.status-activity', panel: 'sb-drawer.activity-drawer dialog' })` in `v249-as-of-mark-check-lib.mjs` (the same strings V277-66's `STATUS_SELECTORS` uses). Deleted from `live-state.ts`: `LiveWarning`, `LiveWarningInput`, `disconnected`, `WARNING_RULES`, `WARNING_LABELS`, `liveWarnings`, `warningLabel`, `DOCK_PREF_KEY`, `DOCK_DEFAULT_OPEN`, `dockDefaultOpen`, `dockMap`, `readDockOpen`, `writeDockOpen`; from the v249 lib: `withoutDockChoice`. The screenshot plan's `live-sheet` state becomes `activity`.

- [ ] **Step 1: Write the failing tests**

**`live/live-state.spec.ts`.**
1. In the `'./live-state'` import block delete the names `DOCK_DEFAULT_OPEN`, `DOCK_PREF_KEY`, `LiveWarning`, `LiveWarningInput`, `dockDefaultOpen`, `liveWarnings`, `readDockOpen`, `warningLabel` and `writeDockOpen`; keep every other name. Under that block add `import * as liveState from './live-state';`.
2. Delete the `calm` constant (typed `LiveWarningInput`), `describe('liveWarnings', …)` and `describe('the dock preference (shell.dock, keyed by destination)', …)`.
3. Append:

```ts
describe('the dock and the old warning list are gone (v277 §3.2)', () => {
  it.each(['liveWarnings', 'warningLabel', 'DOCK_PREF_KEY', 'DOCK_DEFAULT_OPEN', 'dockDefaultOpen', 'readDockOpen', 'writeDockOpen'])(
    'exports no %s: the status words every state, and the activity drawer stores nothing', (name) => {
      expect(Object.keys(liveState)).not.toContain(name);
    });

  it('never names the stored dock key, so the left-over shell.dock value stays unread', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/shell/live/live-state.ts'), 'utf8');
    expect(source).not.toContain('shell.dock');
    expect(source).not.toMatch(/\bPreferences\b/);
  });
});
```

(`readFileSync` and `join` are already imported at the top of this spec.)

**`frontend/scripts/v249-as-of-mark-check-lib.test.mjs`.** In the import from `'./v249-as-of-mark-check-lib.mjs'` replace `withoutDockChoice` with `ACTIVITY_SELECTORS`; add `import { readFileSync } from 'node:fs';` under the `node:test` import. Replace the test 'withoutDockChoice drops only the stored dock choice, so the Dashboard dock takes its open default' with:

```js
test('ACTIVITY_SELECTORS opens the Live panel through the status menu, at every width', () => {
  assert.deepEqual(ACTIVITY_SELECTORS, {
    trigger: 'header.topbar button.status-trigger',
    activity: 'button.status-activity',
    panel: 'sb-drawer.activity-drawer dialog',
  });
  assert.ok(Object.isFrozen(ACTIVITY_SELECTORS));
});

test('the degraded check reads the activity drawer, never the deleted column, strip or sheet', () => {
  const source = readFileSync(new URL('./v249-as-of-mark-check.mjs', import.meta.url), 'utf8');
  for (const gone of ['aside.live-column', 'sb-live-strip', 'sb-live-sheet', 'withoutDockChoice', 'shell.dock']) {
    assert.equal(source.includes(gone), false, gone);
  }
  assert.match(source, /ACTIVITY_SELECTORS/);
});
```

**`workspaces/credit/public-credit.spec.ts`.** In `LIVE_PARTS` delete `'sb-live-strip'`, `'sb-live-sheet'`, `'sb-live-fold-strip'`, `'sb-live-edge-tab'` and `'aside.live-column'`; keep `'sb-live-dock'` and add `'sb-drawer.activity-drawer'` after it.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/live/live-state.spec.ts`
Expected: FAIL — `live-state.ts` still exports `liveWarnings`, `warningLabel` and the five dock helpers, and names `shell.dock` and `Preferences`.

Run: `node --test frontend/scripts/v249-as-of-mark-check-lib.test.mjs`
Expected: FAIL — `ACTIVITY_SELECTORS` is not exported (`undefined`), and the check still names `aside.live-column`, `sb-live-strip`, `sb-live-sheet` and `withoutDockChoice`.

- [ ] **Step 3: Implement**

**`live/live-state.ts`.**
1. Delete `export type LiveWarning = …`, `export interface LiveWarningInput { … }`, `const disconnected = …`, `const WARNING_RULES …`, `const WARNING_LABELS …`, `liveWarnings` and `warningLabel`, each with its doc comment.
2. Delete the section from the comment `/* -- the dock's open/collapsed preference (spec v202 §4, D4) ----- */` to the end of `writeDockOpen` (`DOCK_PREF_KEY`, `DOCK_DEFAULT_OPEN`, `dockDefaultOpen`, `dockMap`, `readDockOpen`, `writeDockOpen`). If V277-59 inserted its status block directly above that comment, the status block stays.
3. Remove `Preferences` from the `../../api/models` import (keep `LiveHeat`, `MarketPhase`, `TapeShock` and any other name still read).
4. The file's top doc comment sentence "The edge tab, the strip, the alarm chip and the dock sections all read these, so a state never reads two ways on two surfaces." (as V277-62 left it, "… the status button …") becomes "The status button, its menu and banners, and the Live panel's sections all read these, so a state never reads two ways on two surfaces."

**`ui/freshness.ts`.** The `STALE_AFTER_SEC` doc comment's second sentence becomes ` *  The status button's "Data stale", the Live panel's bot section and "No scan since" read` / ` *  it through shell/live/live-state.ts. */` (two lines, same indentation).

**`stores/live.store.ts`.** In the `LiveStore` doc comment, "The Live dock data -- v203 (spec v202 §4 "Data source"). Root-scoped, read only by the shell dock, edge tab and strip." becomes "The Live panel data -- v203 (spec v202 §4 "Data source"). Root-scoped, read by the Live panel in the activity drawer, the status (heat) and the status menu (v277 §3.2)."

**`frontend/scripts/v249-as-of-mark-check-lib.mjs`.** Delete `withoutDockChoice` with its doc comment. Above `degradedVerdict` add:

```js
/** v277 §3.2: the Live panel opens from the status menu's "Open activity" at every width. */
export const ACTIVITY_SELECTORS = Object.freeze({
  trigger: 'header.topbar button.status-trigger',
  activity: 'button.status-activity',
  panel: 'sb-drawer.activity-drawer dialog',
});
```

**`frontend/scripts/v249-as-of-mark-check.mjs`.** In the import from `'./v249-as-of-mark-check-lib.mjs'` replace `withoutDockChoice` with `ACTIVITY_SELECTORS`. Replace `checkDegraded` with:

```js
/** The degraded indicator in the Live panel, opened through "Open activity" (v277 §3.2) at every width. */
async function checkDegraded(page, viewport, base, out) {
  const { trigger, activity, panel } = ACTIVITY_SELECTORS;
  await page.route((url) => url.pathname === '/api/v1/events', (route) => route.abort());
  await page.goto(`${base}/dashboard`, { waitUntil: 'domcontentloaded' });
  await settled(page);
  await page.locator(trigger).click();
  await page.locator(activity).click();
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent?.includes('Live updates paused'),
    panel, { timeout: 90000 }).catch(() => undefined);
  check(`degraded@${viewport.width}`, degradedVerdict(await page.locator(panel).first().innerText().catch(() => '')));
  await page.locator(panel).first().screenshot({ path: join(out, `degraded@${viewport.width}.png`) }).catch(() => undefined);
}
```

The preferences route that stripped `shell.dock` goes with it: the drawer opens the same whatever is stored.

**`scripts/dev/ui_screenshot_plan.json`.** Replace the `live-sheet` state line with:

```json
    {"name": "activity", "routes": ["dashboard"], "widths": [390, 1440], "steps": [
      {"click": "header.topbar button.status-trigger"}, {"click": "button.status-activity"}]},
```

- [ ] **Step 4: Run the specs, the scripts and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/live/live-state.spec.ts --include src/app/shell/status/status-menu.spec.ts --include src/app/shell/status/status-button.spec.ts --include src/app/shell/live/live-bot-section.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/shell/shell.spec.ts`
Expected: PASS, 0 failed.

Run: `node --test frontend/scripts/v249-as-of-mark-check-lib.test.mjs` then `node --check frontend/scripts/v249-as-of-mark-check.mjs`
Expected: all tests pass; the check parses. (A run against a local instance belongs to V277-74's release check.)

Run: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`
Expected: PASS (`test_the_plan_covers_every_width_theme_and_variant` reads the edited plan).

Run: `git grep -nE "liveWarnings|warningLabel|LiveWarning|WARNING_LABELS|WARNING_RULES|DOCK_PREF_KEY|DOCK_DEFAULT_OPEN|dockDefaultOpen|readDockOpen|writeDockOpen|withoutDockChoice|shell\.dock|sb-live-strip|live-sheet" -- frontend/src frontend/scripts scripts/dev`
Expected: only `frontend/scripts/layout-audit*.mjs` (`sb-live-strip`, `sb-live-sheet` in the `dock` check, which V277-66 replaces) the `live-state.spec.ts` names inside the new describe's `it.each` list and its `'shell.dock'` assertion, and V277-63's `shell.spec.ts` absence checks (`sb-live-strip`, `sb-live-sheet`, `'shell.dock'` unwritten).

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/live/live-state.ts frontend/src/app/shell/live/live-state.spec.ts frontend/src/app/ui/freshness.ts frontend/src/app/stores/live.store.ts frontend/src/app/workspaces/credit/public-credit.spec.ts
git commit -m "refactor(v277): the dock's warning list and preference helpers deleted from live-state (V277-63c)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add frontend/scripts/v249-as-of-mark-check.mjs frontend/scripts/v249-as-of-mark-check-lib.mjs frontend/scripts/v249-as-of-mark-check-lib.test.mjs scripts/dev/ui_screenshot_plan.json
git commit -m "test(v277): the as-of check and the screenshot plan open the Live panel through Open activity (V277-63c)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase 35: split view without the fold

### Task V277-63b: Split view loses the live-column fold

**Model:** sonnet — removes a cross-component width contract from a layout host whose split/drawer decision and focus return are pinned by an existing spec that must keep passing.

Correction 10: split view's fold exists only for the docked column. At 1440–1919 an open split detail used to fold the column to a 56px strip (`SplitLayoutService.claim`, read by `DockState.folded`), and `SplitHost` counted the width that fold would free (`liveFoldGain`) when deciding split or drawer. V277-63 deleted the column and `DockState`, so the claim has no reader and the gain always reads 0. This task deletes the fold: `FOLDED_LIVE_PX`, `LIVE_COLUMN_SELECTOR`, `liveFoldGain`, the claim/release calls and `SplitLayoutService` itself (`foldLive` was its only purpose; `SplitHost` was its last caller). Split or drawer is then decided by the host's own measured width alone, which is what it already measured once the column was gone: no page changes mode. `listFits`, `splitMode`, `LIST_MIN_PX`, the divider and the remembered share are unchanged.

**Files:**
- Modify: `frontend/src/app/ui/split-host.ts`, `frontend/src/app/ui/split-host.spec.ts`
- Delete: `frontend/src/app/ui/split-layout.service.ts`, `frontend/src/app/ui/split-layout.service.spec.ts`

**Interfaces:**
- Consumes: V277-63 (no `aside.live-column`, no `DockState`; `shell.spec.ts` no longer imports `FOLDED_LIVE_PX` or `SplitLayoutService`).
- Produces: `SplitHost` decides `mode()` from `splitMode(viewport, hostWidth, share)` with the host's ResizeObserver width alone. Deleted: `FOLDED_LIVE_PX`, `LIVE_COLUMN_SELECTOR`, `liveFoldGain`, `SplitLayoutService` (`foldLive`, `claim`, `release`), `SplitHost`'s `gain` and `totalWidth`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/split-host.spec.ts`:

1. Imports: add at the top `import { existsSync, readFileSync } from 'node:fs';` and `import { join } from 'node:path';`; the split-host import becomes `import { SplitDetail, SplitHeader, SplitHost, listFits, splitMode } from './split-host';`; delete `import { SplitLayoutService } from './split-layout.service';`.
2. Delete the `live` helper above the describe and `const layout = () => TestBed.inject(SplitLayoutService);`. `resize` loses its second parameter:

```ts
  function resize(width: number): void {
    observed!([{ contentRect: { width } } as ResizeObserverEntry], {} as ResizeObserver);
    fixture.detectChanges();
  }
```

3. In `afterEach` delete `document.querySelector('aside.live-column')?.remove();`.
4. Delete the tests 'counts the width a folded live column frees', 'splits beside the live column at 1920 without folding it' (1920 splitting is covered by the ‹ › tests at `resize(1500)` on `xl`) and 'releases the fold when destroyed with a detail open'.
5. 'splits at 1440 as a non-modal region and folds the live column' becomes 'splits at 1440 as a non-modal region': `resize(1016, 320)` → `resize(1280)`, and delete `expect(layout().foldLive()).toBe(true);`.
6. 'hands a split detail over to the drawer on resize and releases the fold' becomes 'hands a split detail over to the drawer on resize, and back': delete its three `expect(layout().foldLive())…` lines.
7. In 'falls back to the drawer when the list would go under 720px' and 'closes on Esc in split mode and returns focus to where it was', delete the `expect(layout().foldLive()).toBe(false);` line.
8. Replace 'holds the mode and the lifted share across the live column fold' with:

```ts
  it('decides split or drawer by its own width alone: nothing beside it lends width (v277)', () => {
    mount('lg');
    resize(1016);
    open('a');
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    resize(1200);
    expect(q('section.pane .detail')!.textContent).toBe('a');
  });

  it('reads no live column and claims no fold: the docked column is gone (v277 §3.2)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/split-host.ts'), 'utf8');
    expect(source).not.toMatch(/live-column|liveFoldGain|FOLDED_LIVE_PX|SplitLayoutService|\.claim\(|\.release\(/);
    expect(existsSync(join(process.cwd(), 'src/app/ui/split-layout.service.ts'))).toBe(false);
  });
```

At 1016px a 60 % list is 609px, under the 720px floor, so the drawer; at 1200px it is exactly 720px, so the pane (`listFits(1200, 60)` is already pinned true).

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/split-host.spec.ts`
Expected: FAIL — 'reads no live column and claims no fold' finds `LIVE_COLUMN_SELECTOR`, `liveFoldGain` and `SplitLayoutService` in `split-host.ts`, and `split-layout.service.ts` still exists. The other tests pass (with no column in the DOM the gain already reads 0).

- [ ] **Step 3: Implement**

In `frontend/src/app/ui/split-host.ts`:

1. Delete `import { SplitLayoutService } from './split-layout.service';`.
2. Delete `/** The live column's folded strip (V254-14). */`, `export const FOLDED_LIVE_PX = 56;`, `export const LIVE_COLUMN_SELECTOR = 'aside.live-column';` and `liveFoldGain` with its doc comment.
3. In `SplitHost`: delete `private readonly layout = inject(SplitLayoutService);` and `private readonly gain = signal(0);`; delete the `totalWidth` computed and read `this.width()` where `dividerMin` and `mode` read `this.totalWidth()`:

```ts
  /** The divider never takes the list under its 720px floor. */
  protected readonly dividerMin = computed(() =>
    Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, Math.ceil((LIST_MIN_PX * 100) / Math.max(1, this.width())))));
```

```ts
  /** Split or drawer from the host's own width: nothing beside it lends width (v277: the docked Live column is gone). */
  readonly mode = computed<SplitMode>(() => splitMode(this.viewport.viewport(), this.width(), this.share()));
```

4. In the constructor delete the first `effect(() => { const fold = …; untracked(() => (fold ? this.layout.claim(this) : this.layout.release(this))); });` and the line `this.destroyRef.onDestroy(() => this.layout.release(this));`. The opener effect and the `afterRenderEffect` stay.
5. In `close()` delete `this.layout.release(this);`.
6. In `observeWidth()` delete `this.gain.set(liveFoldGain(document));`.

`DestroyRef`, `effect`, `signal` and `untracked` are still read (the observer, the opener effect, `width`, `afterRenderEffect`); remove any `@angular/core` name the compiler or ESLint reports unused.

- [ ] **Step 4: Run the specs and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/split-host.spec.ts --include src/app/ui/layout.spec.ts --include src/app/shell/shell.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: PASS, 0 failed (`layout.spec.ts` keeps its `app/ui/split-host top=var(--topbar-h)` pin; Trades and the Dashboard host `sb-split-host`).

Run: `git grep -nE "SplitLayoutService|split-layout\.service|foldLive|liveFoldGain|FOLDED_LIVE_PX|LIVE_COLUMN_SELECTOR|live-column" -- frontend/src`
Expected: only the source-pin regex in `frontend/src/app/ui/split-host.spec.ts` and V277-63's `shell.spec.ts` assertions that no `aside.live-column` or `live-column` rule exists. (`frontend/scripts/layout-audit*.mjs` still names `aside.live-column` in the `dock` check: V277-66 replaces it.)

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git rm -q frontend/src/app/ui/split-layout.service.ts frontend/src/app/ui/split-layout.service.spec.ts
git add frontend/src/app/ui/split-host.ts frontend/src/app/ui/split-host.spec.ts
git commit -m "refactor(v277): split view decides by its own width; the live-column fold and SplitLayoutService deleted (V277-63b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

