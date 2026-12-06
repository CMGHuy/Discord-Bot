# v254 — Modals, drawers and toasts: split-view detail on wide screens, hold-to-confirm for destructive actions, typed toasts (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md)
**Brief:** `.superpowers/briefs/2026-11-26-v254-modals-drawers-and-toasts.md` — its §0 marks what v252/v253 produce (not on main when this index was written); its path and count corrections override the spec where they disagree (resolutions in the Handoff). The spec's `**Version:**` line is a forecast; V254-18 reads `VERSION.json` again.
**Depends on:** v252 Part 1 (V252-1..V252-15) merged, and v253 merged through **V253-4** and **V253-14** (v253 runs strictly in id order, so V253-5..V253-13 come with it). V254-1 stops with `BLOCKED` otherwise. V254-18 additionally waits for V253-19 (same audit files).

## Goal

The admin SPA's overlays are the last part of the Graphite redesign that
still behaves the same on every screen. A trade row on a 2560px monitor
opens the same 480px drawer that covers half the list; a table row at
tablet or desktop width opens nothing at all (its drawer is phone-only);
"Restart the bot", "Close all trades" and "Delete user" each fire on a
single click with focus wherever the browser left it; and a toast is a grey
4-second pill that cannot say "stop hit on AAPL" or take you to the trade.
The partner asked for better modals; the ux-designer and senior-engineer
panels turned that into this spec.

Once this ships, a detail opens by width: a bottom sheet on a phone, the
existing drawer from 640 to 1439px, and from 1440px a **split view** — list
on the left, detail on the right, both live, a draggable divider on mouse
devices, ↑/↓ moving the selection while the detail follows. Between 1440
and 1919 the live column folds to a 56px strip while a detail is open (a
tap opens it as a sheet); from 1920 it stays beside. Drawers gain visible
‹ › stepping. Every confirm dialog states at its call site whether it needs
a **1.2s hold** (destructive actions), with an accessible two-step path for
keyboard and screen readers, and focus starts on Cancel. Toasts gain typed
kinds for real-money events (alert, fill, target, stop, gap, expired) fed
by v253's attention service, each with an icon, a label, a timing, a ✕ and
a link to the trade; a stack shows four and folds the rest behind
`+N more`. Mouse devices get a 6px blurred backdrop; touch devices and
`prefers-reduced-transparency` get a plain dim.

The idea: extend what exists rather than fork it. `sb-drawer` keeps its
widths, phone sheet, drag-to-close and motion; a new `sb-split-host`
chooses drawer or split from the viewport and the list's measured width; a
`SelectionModel` shared by list and detail carries the selection, stepping
and the "no longer in the list" state. `ConfirmDialog` keeps `destructive`
and `dangerVariant` and adds `requireHold`, made mandatory by a source
gate. `ToastService` keeps `info`/`warn`/`error` (errors still persist).

What it leaves alone: trading, exits, sizing and every server payload (no
bot change); chart content inside the detail (v255); the tool drawers
(tab-bar editor, Guide, Gallery) beyond the shared backdrop; v253's
announcements (attention toasts never announce themselves).

Success: every task's narrow spec run is green; the source gate finds an
explicit `[requireHold]` on all 17 production confirm sites; the layout
audit passes at 390, 768, 1023, 1024, 1440 and 1920 with a detail open and
a dialog open (no sideways scroll, ≥44px touch targets on the hold button,
‹ ›, ✕, divider and grab handle, the live column folded at 1440 and beside
at 1920); the screenshot tool captures the same six widths.

## Architecture

- **Start gate (V254-1).** `scripts/dev/v254_start_gate.py` checks the
  v252/v253 markers, reports whether V253-19 has merged, and re-derives the
  production confirm-site census into `logs/v254/confirm-sites.txt` and the
  spec's `## Results`; a census that differs from Handoff 6 is `BLOCKED`.
- **Foundations (V254-2).** `ViewportService.finePointer` (OS
  `(pointer: fine)` query); `viewportStub()` test helper; named mixins
  `fine-pointer`, `coarse-pointer`, `reduced-transparency` (in
  `_breakpoints.scss`) and `supports-backdrop-blur` (in `_mixins.scss`);
  the `--scrim-blur` token at 0.45 opacity in both themes.
- **Backdrop and overlay shape (V254-3).** The one backdrop rule in
  `_motion.scss` drops today's blanket `blur(2px)`; fine pointer +
  `@supports` gets `blur(6px)` over `--scrim-blur`, and
  `reduced-transparency` reverts to the plain `--scrim` (0.72). Drawer and
  confirm dialog take `--panel-radius` on their open edges and
  `elevation(overlay)`. Tool drawers inherit it with no edit.
- **Confirm (V254-4..V254-7).** `ConfirmDialog.requireHold` (required at
  every call site by a source gate), initial focus on Cancel, two-step arm
  (5s, `aria-live`), pointer hold (1.2s fill), TS-driven stepped label
  under reduced motion, every timer cleared on close and destroy. A test
  helper `confirmTwoStep()` replaces direct clicks in the specs of hold
  sites.
- **Toasts (V254-8..V254-10).** `ToastService` adds kinds, per-kind
  timings, `target`, pause/resume and the 4-visible stack; `ToastHost`
  renders icon + label + ✕ + countdown, `+N more`, phone top placement,
  swipe dismiss and per-toast roles; `AttentionService.onEvent()` (a small
  v254 hook on v253's service) feeds `AttentionToasts`, which maps
  attention kinds to toast kinds.
- **Detail core (V254-11..V254-13).** `SelectionModel` (`ui/selection.ts`);
  `sb-drawer` stepper, ←/→, 44px grab handle; `sb-split-host`
  (`ui/split-host.ts`) renders detail through `ng-template` directives
  (`sbSplitDetail`, `sbSplitHeader`) into either an `sb-drawer` or a
  non-modal `role="region"` pane, and tells `SplitLayoutService` when the
  live column must fold; `sb-split-divider` (`ui/split-divider.ts`).
- **Shell fold and tables (V254-14, V254-15).** `DockState.folded` and the
  56px `sb-live-fold-strip`; `DataTable.rowDetail` + `selection`, grid
  keyboard with `aria-activedescendant`, the vanished-row message.
- **Pages and release (V254-16..V254-18).** Dashboard and Trades host
  `sb-trade-drawer` as split detail content; Calendar day and Research
  ticker wrap in `sb-split-host`; layout audit learns 1920, open-state
  probes, the folded dock and the named 44px targets; the screenshot tool
  takes `--widths`; ui minor release.

## Global Constraints

- Angular `~21.2.21`, vitest `^4.0.8`, `sass` `1.97.3` (v252); Node 22; Python 3.11+. No `@angular/animations`.
- Post-v252 paths only: component styles in sibling `<base>.component.scss` via `styleUrl` (multi-component files: `<base>.<selector minus sb->.component.scss`, e.g. `ui/layout.drawer.component.scss`); never inline `styles:`; specs read styles through `componentCss(tsSrcRelPath, selector?)`, `compileScssFile(rel)`, `compileScss(src)`, `allStyleSources()`.
- Breakpoints only through the `_breakpoints.scss` mixins (`phone`, `tablet-up`, `tablet-down`, `desktop-up`, `touch`, `fine-desktop`, `below-wide`, `wide`, `below-xl`, `xl`, `no-hover`, `tablet-only`, plus V254-2's `fine-pointer`, `coarse-pointer`, `reduced-transparency`); `@supports (backdrop-filter …)` only through `supports-backdrop-blur`. Transitions through `transition(...)`/`transition-list(...)`; shadows through `elevation(...)`. `@use 'sb' as *;` in every scss.
- Exactly **one** `@media (prefers-reduced-motion: reduce)` block exists (v253, `_motion.scss`). v254 adds no second block: the hold fill's reduced variant is TS-driven via `MotionService.animate()`.
- `anyComponentStyle` budget 5kB warn / 8kB error is never raised. New CSS goes in the new component's own scss; measure `ui/layout.drawer.component.scss` before adding the stepper CSS.
- Thresholds (spec): split from **1440**; fold the live column at **1440–1919** to **56px**; beside from **1920**; list **60% / detail 40%**; list floor **720px**; divider limits **40–70%**, step **5%**, default **60**, 44px hit area, fine pointer only, `localStorage` key `sb.split.<pageKey>` in try/catch.
- Confirm (spec §2): `HOLD_MS = 1200`; `ARM_MS = 5000`; armed label `Confirm <confirmLabel, lower-cased> — press again` (em dash U+2014), announced via `aria-live` text outside the buttons; reduced-motion steps `33%`, `66%`, `done`; focus on Cancel at open; ≥44px both buttons on touch; `confirmed` never emits after close, destroy or while `closing()`.
- Toasts (spec §4): kinds `info | warn | error | alert | fill | target | stop | gap | expired`; default ms `info` 8000, `warn` 8000 (Handoff 15), `alert`/`fill`/`expired` 12000, `target`/`stop`/`gap` 15000, `error` persists; at most **4** visible, newest on top; resume **2000ms** after touch release; swipe right **80px** dismisses; phone placement top, `12px` gutters, below `env(safe-area-inset-top)`; edge colours ≥3:1 against `--surface-overlay` (checked in `ui/contrast.spec.ts`).
- Backdrop (spec §3): fine pointer + `@supports` → `backdrop-filter: blur(6px)` over `--scrim-blur` (0.45); touch, `prefers-reduced-transparency` or no support → plain `--scrim` (0.72), no blur.
- Existing drawer and sheet behaviour is untouched: `min(480px,100vw)` ≥1024, `85vw` 640–1023, phone sheet `85dvh`, 80px drag-to-close, `.body.scrollTop` guard; the existing `layout.spec.ts` geometry tests pass unchanged. No swipe-to-step anywhere.
- Every task updates the unit tests it affects and adds new ones (edge and empty cases included) in the same commit set. Every UI change is checked at 390, 768, 1023, 1024, 1440 and 1920.
- Per task: `node frontend/scripts/ng-test.mjs frontend --include <spec>` (repeatable); Python `python scripts/dev/testrun.py file <test>`. **No task runs the full suite or the whole frontend run; CI does.**
- Browser work: Playwright only; `.env` `ADMIN_USERNAME`/`ADMIN_PASSWORD` loaded inside the script, never printed, echoed, logged or passed on a command line; never `admin/admin`.
- Functions stay under cyclomatic complexity 15; table-drive the kind maps.
- Do not touch: `swingbot/**`, any server payload, the plan files of v249, v252 and v253, v253's live regions and announcement rules, `DrawIn` (v255). `AttentionService` gains only the `onEvent` hook (V254-10).
- Commit in scoped commits on the plan's worktree branch; the controller reviews and merges.

## Review Focus

1. A confirm dialog destroyed mid-hold or mid-arm (route change, parent `@if` drops it) must never emit `confirmed` — V254-5 adds `it('emits nothing when destroyed mid-hold or while armed')`.
2. A selected row that vanishes and then comes back on the next refresh (price flicker, filter toggled back) returns the detail to its content, not the "no longer in the list" message — V254-11 `SelectionModel` test `'recovers when the vanished id returns'`.
3. Resizing across 1440 (or under the 720px floor) while a detail is open keeps the selection, swaps split ↔ drawer, and releases the live-column fold — V254-12 test `'hands a split detail over to the drawer on resize and releases the fold'`.
4. A burst of attention events (10 at once after a reload) shows 4 toasts and `+6 more`; dismissing the newest reveals the next; the button is keyboard reachable — V254-9 test `'stacks a burst of ten as four plus +6 more'`.
5. ←/→ pressed inside an input, select or horizontally scrolling region in the drawer never steps the drawer — V254-11 test `'ignores arrow keys from form fields and scrollers'`.

## Parallelisation

Run strictly in id order, one task at a time (partner's standing rule: one
implementer at a time). Sequential edges:

- V254-1 → everything: the start gate must pass before any edit.
- V254-2 → V254-3, V254-12, V254-13: mixins, `--scrim-blur`, `finePointer`, `viewportStub`.
- V254-3 → V254-11b: both edit `ui/layout.drawer.component.scss`, `ui/elevation.spec.ts`, `ui/layout.spec.ts`.
- V254-3 → V254-4 → V254-5: all edit `ui/confirm-dialog.ts` + `confirm-dialog.component.scss` + `ui/controls.spec.ts`; V254-5 consumes V254-4's arm state and `confirmTwoStep`.
- V254-4 → V254-6 → V254-7: the sites need `requireHold` and `confirmTwoStep`; V254-7's source gate needs every site explicit, so it lands last; V254-6 and V254-7 split the site files disjointly.
- V254-8 → V254-9 → V254-9b → V254-10 (9b extends 9's host files): host renders the service's new fields; the attention bridge calls `show(…, target)`.
- V254-9 → V254-11: V254-9 wires `OverlayStateService.sheetDragging` into the Drawer's touch handlers in `ui/layout.ts`; V254-11b edits the same class.
- V254-11 → V254-11b → V254-12 → V254-13: split-host renders `sb-drawer` with `stepper`, consumes `SelectionModel`; the divider plugs into split-host.
- V254-12 → V254-14: the shell reads `SplitLayoutService.foldLive`.
- V254-12 → V254-15 → V254-16: data-table embeds split-host; Dashboard passes `selection` to its positions table.
- V254-16 → V254-17: same split-host page pattern; V254-17 copies the wiring.
- V254-14..V254-17 → V254-18: the audit measures the final tree; V254-18 also waits for V253-19 (both edit `layout-audit.mjs`, `layout-audit-lib.mjs`, `layout-audit-lib.test.mjs`).
- File overlaps outside the chain: `workspaces/dashboard/dashboard.ts` (V254-7, V254-16), `workspaces/trades/trades.ts` (V254-7, V254-16), `ui/data-table/data-table.ts` (V254-15 only), `shell/shell.*` (V254-9, V254-10, V254-14).

## Task ledger

| ID | Title | Part | Model | Files (C create, M modify) | Symbols for later tasks |
|---|---|---|---|---|---|
| V254-1 | Start gate: v252/v253 markers, V253-19 state, confirm-site census | 1 | sonnet | C `scripts/dev/v254_start_gate.py`, C `tests/dev/test_v254_start_gate.py`, M spec (`## Results`) | `missing_dependencies(root: Path) -> list[str]`; `class ConfirmSite(NamedTuple): file: str; line: int; title: str`; `confirm_sites(root: Path) -> list[ConfirmSite]` (non-spec `.ts` under `frontend/src/app`); `v253_19_merged(root: Path) -> bool`; CLI exit 0 pass / 1 blocked; artefact `logs/v254/confirm-sites.txt` |
| V254-2 | Pointer signal, named overlay mixins, `--scrim-blur` token | 1 | sonnet | M `frontend/src/app/ui/breakpoints.ts` + `breakpoints.spec.ts`, C `ui/testing/viewport-stub.ts` + `viewport-stub.spec.ts`, M `ui/data-table/testing/reachability.ts`, M `frontend/src/styles/_breakpoints.scss`, M `styles/_mixins.scss`, M `ui/scss-foundation.spec.ts`, M `ui/testing/theme-tokens.ts` (`NAVY_TOKENS` gains `--scrim-blur`), M `styles/_palette.scss`, M `styles/_tokens.scss`, M `ui/tokens.spec.ts`, M `tests/charts/resolved_tokens.json` (regenerated by `python scripts/dev/dump_tokens.py`) | `ViewportService.finePointer: Signal<boolean>`; `FINE_POINTER_QUERY = '(pointer: fine)'`; `viewportStub(viewport: Viewport, opts?: { finePointer?: boolean }): Partial<ViewportService>` (`phoneViewport()` = `viewportStub('xs')`); mixins `fine-pointer`, `coarse-pointer`, `reduced-transparency`, `supports-backdrop-blur`; tokens `--scrim-blur`, palette `--graphite-950-a45`, `--doctena-950-a45` |
| V254-3 | Backdrop by pointer and overlay shape | 1 | sonnet | M `frontend/src/styles/_motion.scss`, M `ui/motion-css.spec.ts`, M `ui/layout.drawer.component.scss`, M `ui/confirm-dialog.component.scss`, M `ui/elevation.spec.ts`, M `ui/layout.spec.ts` (new radius tests only; geometry tests untouched) | backdrop selector list `sb-drawer dialog[open]::backdrop, sb-confirm-dialog dialog[open]::backdrop` (the only `backdrop-filter` in `src/`) |
| V254-4 | Confirm: `requireHold`, focus on Cancel, two-step arm, timer hygiene | 2 | sonnet | M `frontend/src/app/ui/confirm-dialog.ts` + `confirm-dialog.component.scss`, M `ui/controls.spec.ts`, C `ui/testing/confirm.ts` + `confirm.spec.ts` | `ConfirmDialog.requireHold = input.required<boolean>()`; `HOLD_MS = 1200`, `ARM_MS = 5000` (exported); `ConfirmDialog.armed: Signal<boolean>`; `armedLabel(confirmLabel: string): string`; confirm button class `confirm`, cancel class `cancel`; live text `span.arm-status[aria-live=polite]`; `confirmTwoStep(root: ParentNode, fixture: ComponentFixture<unknown>): void` and `confirmButton(root: ParentNode): HTMLButtonElement` in `ui/testing/confirm.ts` |
| V254-5 | Confirm: pointer hold fill, reduced-motion steps, destroy safety | 2 | sonnet | M `ui/confirm-dialog.ts` + `confirm-dialog.component.scss`, M `ui/controls.spec.ts` | `HOLD_STEPS = ['33%', '66%', 'done'] as const`; `ConfirmDialog.holdProgress: Signal<number>` (0..1); element `span.hold-fill` (aria-hidden) and `span.hold-step` (aria-hidden, reduced motion only) |
| V254-6 | `[requireHold]` at the system, users, risk, tuning, watchlist and gallery sites | 2 | sonnet | M `workspaces/system/system.ts` + `system.spec.ts`, M `workspaces/system/users-tab.ts` + `users-tab.spec.ts`, M `workspaces/risk/risk.ts` + `risk.spec.ts`, M `workspaces/analytics/tabs/tuning.ts` + `tuning.spec.ts`, M `workspaces/watchlist/watchlist.ts` (+ spec if it clicks Remove), M `workspaces/gallery/gallery.ts` (+ `gallery.spec.ts` if it clicks a demo confirm) | none new (values per Handoff 6) |
| V254-7 | `[requireHold]` at dashboard and trades, spec fixtures, the source gate | 2 | sonnet | M `workspaces/dashboard/dashboard.ts` + `dashboard.spec.ts`, M `workspaces/trades/trades.ts` + `trades.spec.ts`, M `workspaces/trades/trade-detail.ts` + `trade-detail.spec.ts`, M `ui/controls.spec.ts`, `ui/hint.spec.ts`, `ui/page.spec.ts` (fixtures), M `ui/testing/confirm.ts` + `confirm.spec.ts`, C `ui/confirm-usage.spec.ts` | `confirmTagsMissingHold(name: string, source: string): string[]` in `ui/testing/confirm.ts` (`"<name>:<line>"` per `<sb-confirm-dialog` without `[requireHold]`); the gate walks `allSources()` non-spec `.ts` with a minimum file count |
| V254-8 | Toast service: kinds, timings, target, pause/resume, stack | 3 | sonnet | M `frontend/src/app/shell/toast.service.ts`, C `shell/toast.service.spec.ts` | `type ToastKind = 'info' \| 'warn' \| 'error' \| AttentionToastKind`; `type AttentionToastKind = 'alert' \| 'fill' \| 'target' \| 'stop' \| 'gap' \| 'expired'`; `interface ToastTarget { kind: 'trade'; id: string }`; `interface Toast { id: number; kind: ToastKind; message: string; target: ToastTarget \| null; ms: number \| null; paused: boolean }`; `TOAST_MS: Readonly<Record<ToastKind, number \| null>>`; `TOAST_VISIBLE = 4`; `TOAST_TOUCH_RESUME_MS = 2000`; `show(message: string, kind?: ToastKind, ms?: number, target?: ToastTarget): number`; `dismiss(id)`; `pause(id)`; `resume(id, delayMs?: number)`; `visible: Signal<Toast[]>` (newest first, ≤4); `hiddenCount: Signal<number>`; `expanded: WritableSignal<boolean>`; `isAttentionKind(kind): kind is AttentionToastKind` |
| V254-9 | Toast host: icon and label, ✕, `+N more`, phone top, roles | 3 | sonnet | M `shell/toast-host.ts` + `toast-host.component.scss` + `toast-host.spec.ts`, M `ui/elevation.spec.ts` (toast pin), M `ui/contrast.spec.ts` (edge colours), C `ui/overlay-state.ts` + `overlay-state.spec.ts`, M `ui/layout.ts` (Drawer touch handlers set `sheetDragging`) + `ui/layout.spec.ts` (one swipe test) | `TOAST_META: Readonly<Record<ToastKind, { icon: IconName; label: string; edge: string }>>` (edge = CSS token name); `toastTargetLink(target: ToastTarget): { commands: unknown[]; queryParams: Record<string, string> }`; `OverlayStateService { sheetDragging: WritableSignal<boolean> }` (providedIn root) |
| V254-9b | Toast host: pause on hover, focus and touch; swipe to dismiss; countdown bar | 3 | sonnet | M `shell/toast-host.ts` + `toast-host.component.scss` + `toast-host.spec.ts` | `TOAST_SWIPE_PX = 80`; `span.toast-countdown[aria-hidden]` |
| V254-10 | Attention events raise toasts | 3 | sonnet | M `frontend/src/app/ui/attention/attention.service.ts` + `attention.service.spec.ts` (hook only), C `shell/attention-toasts.ts` + `attention-toasts.spec.ts`, M `shell/shell.ts` + `shell.spec.ts` (start the bridge) | `AttentionService.onEvent(listener: (cue: AttentionCue) => void): () => void` (fires once per cue, at the moment `announce(cue)` announces it); `ATTENTION_TOAST_KIND: Readonly<Record<AttentionKind, AttentionToastKind \| null>>`; `class AttentionToasts { start(): void }` (providedIn root) |
| V254-11 | `SelectionModel`, the step-key rule, the fold claim | 4 | sonnet | C `frontend/src/app/ui/selection.ts` + `selection.spec.ts`, M `ui/layout.ts` (module level only) + `ui/layout.spec.ts`, C `ui/split-layout.service.ts` + `split-layout.service.spec.ts` | `class SelectionModel { constructor(ids: Signal<readonly string[]>); ids; selected: WritableSignal<string \| null>; vanished: Signal<boolean>; hasPrev: Signal<boolean>; hasNext: Signal<boolean>; stepper: Signal<DrawerStepper>; select(id: string): void; next(): void; prev(): void; clear(): void }`; `interface DrawerStepper { hasPrev: boolean; hasNext: boolean }` (exported from `ui/layout.ts`); `isStepKeyTarget(target: EventTarget \| null): boolean`; `SplitLayoutService { foldLive: Signal<boolean>; claim(owner: object): void; release(owner: object): void }` |
| V254-11b | The drawer stepper: ‹ ›, ←/→, the 44px grab area | 4 | sonnet | M `ui/layout.ts` (Drawer) + `ui/layout.drawer.component.scss`, M `ui/layout.spec.ts`, M `ui/controls.spec.ts` (Drawer stepper host) | `Drawer.stepper = input<DrawerStepper \| null>(null)`, `Drawer.prev`/`Drawer.next = output<void>()`; buttons `button.step-prev` (`aria-label="Previous"`), `button.step-next` (`aria-label="Next"`); `div.grab` around `div.drag-handle` |
| V254-12 | `sb-split-host`: drawer or split by width, list floor, fold claim, vanished state | 4 | sonnet | C `frontend/src/app/ui/split-host.ts` + `split-host.component.scss` + `split-host.spec.ts` | `SplitHost` (`sb-split-host`): inputs `selection = input.required<SelectionModel>()`, `heading = input('')`, `pageKey = input.required<string>()`, `drawerClass = input('')`; output `closed = output<void>()`; projection `[split-list]`; directives `SplitDetail` (`ng-template[sbSplitDetail]`, context `{ $implicit: string }`) and `SplitHeader` (`ng-template[sbSplitHeader]`, same context); `mode: Signal<SplitMode>`; `type SplitMode = 'drawer' \| 'split'`; `splitMode(viewport: Viewport, hostWidth: number, listPct: number): SplitMode`; `listFits(hostWidth: number, listPct: number): boolean`; `LIST_MIN_PX = 720`; `SPLIT_DEFAULT = 60` (V254-13 moves it, re-exported); `FOLDED_LIVE_PX = 56`, `LIVE_COLUMN_SELECTOR = 'aside.live-column'`, `liveFoldGain(doc: Document): number`; vanished copy `This item is no longer in the list` + `button.vanished-close` |
| V254-13 | Split divider: separator, keyboard, limits, persistence, fine pointer only | 4 | sonnet | C `ui/split-divider.ts` + `split-divider.component.scss` + `split-divider.spec.ts`, M `ui/split-host.ts` + `split-host.component.scss` + `split-host.spec.ts` | `SplitDivider` (`sb-split-divider`): `value = model<number>(SPLIT_DEFAULT)`, `label = input('Resize list and detail')`, `min = input(SPLIT_MIN)`; `SPLIT_DEFAULT = 60` (defined here, re-exported by `split-host.ts`); split layout CSS and Esc/focus return; `SPLIT_MIN = 40`, `SPLIT_MAX = 70`, `SPLIT_STEP = 5`; `readSplit(pageKey: string): number`; `writeSplit(pageKey: string, value: number): void`; `clampSplit(value: number): number`; storage key `sb.split.<pageKey>` |
| V254-14 | Shell: fold the live column to a 56px strip while a split detail is open | 5 | sonnet | M `shell/live/dock-state.ts` (+ `dock-state.spec.ts`, create if absent), C `shell/live/live-fold-strip.ts` + `live-fold-strip.component.scss` + `live-fold-strip.spec.ts`, M `shell/shell.html` + `shell.ts` + `shell.component.scss` + `shell.spec.ts` | `DockState.folded: Signal<boolean>` (docked && `SplitLayoutService.foldLive()` && viewport `lg`); `DockState.foldSheetOpen: WritableSignal<boolean>`; `LiveFoldStrip` (`sb-live-fold-strip`; inputs `warnings`, `heatText`, `awaitingCount` as `sb-live-edge-tab`; output `expand`); `aside.live-column.folded` at `--dock-width: 56px` |
| V254-15 | Data table: `rowDetail` at every width, `selection`, grid keyboard | 5 | sonnet | M `ui/data-table/data-table.ts` + `data-table.component.scss` + `data-table.spec.ts`, M `ui/data-table/testing/reachability.ts` (only if a selector moves) | `DataTable.rowDetail = input<TemplateRef<{ $implicit: T }> \| null>(null)`; `DataTable.selection = input<SelectionModel \| null>(null)`; row element ids `row-<rowKey>`; `role="grid"` + `aria-activedescendant` when `selection` is set |
| V254-16 | Dashboard and Trades: the trade drawer becomes split detail content | 6 | sonnet | M `workspaces/dashboard/trade-drawer.ts` + `trade-drawer.component.scss` + `trade-drawer.spec.ts`, M `workspaces/dashboard/dashboard.ts` + `dashboard.spec.ts`, M `workspaces/dashboard/positions-table.ts` + `positions-table.spec.ts`, M `workspaces/trades/trades.ts` + `trades.spec.ts` | `TradeDrawer` (`sb-trade-drawer`: input `row`, output `actionDone`; no own `sb-drawer`, no `closed`); `TradeDrawerHeader` (`sb-trade-drawer-header`, input `row`: the paper-marker row); `PositionsTable.selection = input<SelectionModel \| null>(null)` |
| V254-17 | Calendar day and Research ticker in `sb-split-host` | 6 | sonnet | M `workspaces/calendar/calendar.ts` + `calendar.component.scss` + `calendar.spec.ts`, M `workspaces/research/research.ts` + `research.component.scss` + `research.spec.ts` | none new |
| V254-18 | Layout audit at six widths with open states, screenshot widths, release | 6 | sonnet | M `frontend/scripts/layout-audit.mjs` + `layout-audit-lib.mjs` + `layout-audit-lib.test.mjs`, M `frontend/scripts/layout-audit.allow.json` only if justified, M `scripts/dev/ui_screenshot_diff.py` + `tests/dev/test_ui_screenshot_diff.py` (`--widths`), M spec (`## Results`), M `VERSION.json`, M `swingbot/admin/version_history.json` | CLI `node frontend/scripts/layout-audit.mjs --widths 390,768,1023,1024,1440,1920 --open detail,dialog`; `OPEN_PROBES`; `TARGET_SELECTORS`; dock facts `detailOpen`, `folded`; `capture … --widths 390,768,1023,1024,1440,1920` |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-26-v254-modals-drawers-and-toasts_1-gate-and-overlay.md` | V254-1, V254-2, V254-3 | Start gate and site census, pointer signal and mixins, backdrop by pointer and overlay shape |
| 2 | `2026-11-26-v254-modals-drawers-and-toasts_2-confirm.md` | V254-4, V254-5, V254-6, V254-7 | `requireHold`, focus, two-step, hold fill, every call site explicit, source gate |
| 3 | `2026-11-26-v254-modals-drawers-and-toasts_3-toasts.md` | V254-8, V254-9, V254-9b, V254-10 | Toast kinds and timings, host UI, attention bridge |
| 4 | `2026-11-26-v254-modals-drawers-and-toasts_4-detail-core.md` | V254-11, V254-11b, V254-12 | `SelectionModel`, fold claim, drawer stepper, split host |
| 4 | `2026-11-26-v254-modals-drawers-and-toasts_4b-split-divider.md` | V254-13 | Split divider, split layout, Esc and focus return |
| 5 | `2026-11-26-v254-modals-drawers-and-toasts_5-fold-and-table.md` | V254-14, V254-15 | Live column fold strip, data-table row detail and grid keyboard |
| 6 | `2026-11-26-v254-modals-drawers-and-toasts_6-pages-and-release.md` | V254-16, V254-17, V254-18 | Dashboard/Trades, Calendar/Research, audit, screenshots, release |

## Handoff

Partner decisions (1), controller-given corrections (2-8) and the index
writer's resolutions (9-22); every part honours them.

1. **Partner, 2026-11-27 — attention toasts.** v254 adds a small toast hook on v253's `AttentionService` (`onEvent`, V254-10) and maps its kinds: `new`→`alert`, `filled`→`fill`, `tp1`/`tp2`→`target`, `stop`→`stop`, `gap`→`gap`, `expired`→`expired`; `near` and `stale` raise no toast. v253's plan is not changed. Attention-kind toasts carry no `role` and no live region (v253's live region already announced the event; spec §4). The toast fires when `announce(cue)` announces — i.e. once per cue per page load, under v253's own rules — with message `cue.announce ?? cue.chip` and target `{ kind: 'trade', id: cue.id }`.
2. **Path corrections.** The trade drawer is `workspaces/dashboard/trade-drawer.ts` (not `dashboard/…`); the reachability helper is `ui/data-table/testing/reachability.ts`. `workspaces/trades/trades.ts:646` also mounts `<sb-trade-drawer>`: V254-16 converts Trades to `sb-split-host` together with Dashboard, since the drawer stops owning its `sb-drawer`.
3. **Backdrop blur already exists** (`styles/motion.css:127-130` on main → `_motion.scss` after v252, pinned by `ui/motion-css.spec.ts` "fades and blurs the dialog backdrops in (#7)"). D6 therefore means: remove the blanket `blur(2px)`, add `blur(6px)` over `--scrim-blur` under `fine-pointer` + `supports-backdrop-blur`, and revert under `reduced-transparency` (V254-3). The fade-in animation on the backdrop stays.
4. **Mixins and pointer.** v252's `rawMediaPx` rejects only px values inside `@media`, so `(pointer: fine)`, `prefers-reduced-transparency` and `@supports` would pass raw — v254 still names them (`fine-pointer`, `coarse-pointer`, `reduced-transparency` in `_breakpoints.scss` beside the other media mixins; `supports-backdrop-blur` in `_mixins.scss`) and pins their output in `scss-foundation.spec.ts`'s `QUERIES` table (V254-2). `reduced-transparency` is an override (`(prefers-reduced-transparency: reduce)`), never a `no-preference` gate, so browsers without the feature still blur. `ViewportService` gains `finePointer` (V254-2); jsdom's missing `matchMedia` yields `false`.
5. **Reduced-motion hold.** v253 allows one `prefers-reduced-motion` block. The stepped label is TS-driven: when `MotionService.animate()` is false, `span.hold-step` shows `33%` → `66%` → `done` at `HOLD_MS / 3` intervals and `span.hold-fill` is not rendered (V254-5). No CSS media block is added.
6. **Confirm sites (17 production, 9 files; brief §3; V254-1 re-derives and must match).** Rule applied: spec §2 minimum list, then "destructive" = the action loses data or state the partner cannot restore from the UI.

    | # | Site | Title | `requireHold` | Reason | Task |
    |---|---|---|---|---|---|
    | 1 | `analytics/tabs/tuning.ts:234` | Delete this proposal? | true | delete | V254-6 |
    | 2 | `tuning.ts:247` | Stage these parameters? | false | creates a proposal; reversible (delete it) | V254-6 |
    | 3 | `dashboard/dashboard.ts:374` | `closeAllTitle()` | true | closes trades | V254-7 |
    | 4 | `gallery/gallery.ts:420` | Delete this? | true | demo of a delete | V254-6 |
    | 5 | `gallery.ts:939` | Clear the demo log? | true | demo of clear log | V254-6 |
    | 6 | `gallery.ts:947` | Halt trading? | true | demo of the killswitch | V254-6 |
    | 7 | `gallery.ts:956` | Delete this demo row? | true | demo of a delete | V254-6 |
    | 8 | `risk/risk.ts:630` | `dialogTitle()` | true | killswitch (trip and reset) | V254-6 |
    | 9 | `system/system.ts:158` | Restart the bot | true | restart bot | V254-6 |
    | 10 | `system.ts:168` | Clear the log | true | clear log | V254-6 |
    | 11 | `system.ts:177` | Discard unsaved settings? | false | navigation guard (partner, Q1) | V254-6 |
    | 12 | `system/users-tab.ts:219` | `'Delete ' + username` | true | delete | V254-6 |
    | 13 | `trades/trade-detail.ts:455` | `confirmTitle()` | true | close/delete a trade | V254-7 |
    | 14 | `trades/trades.ts:610` | `confirmTitle()` | true | close/delete a trade | V254-7 |
    | 15 | `trades.ts:624` | `bulkTitle()` | true | bulk clear | V254-7 |
    | 16 | `trades.ts:633` | Reset while the kill switch is tripped | true | killswitch reset | V254-7 |
    | 17 | `watchlist/watchlist.ts:434` | Remove from the watchlist | false | membership only (Q2) | V254-6 |

    Line numbers are main's; they shift after v252/v253 — find by title. The gallery demos are true by the rule (they demonstrate the destructive dialogs they mimic). Spec "24 uses in 14 files" = these 17 + 5 spec-fixture templates (`ui/controls.spec.ts` ×2, `hint.spec.ts`, `page.spec.ts`, `title-usage.spec.ts` string) + 2 negative scans (`system/scan-tab.spec.ts`, `system.spec.ts`), close enough; the census is the source of truth.

    **Resolved 2026-11-27:**
    - **Q1 — System "Discard unsaved settings?"**: it throws away unsaved edits (lost work, not restorable) but is a navigation guard hit routinely, and "reset settings" in the spec's minimum list means resetting saved settings. Proposed: `false` (not in the minimum list; nothing saved is lost). **Ruled by the partner (2026-11-27): `false`** -- no hold, plain click.
    - **Q2 — Watchlist "Remove from the watchlist"**: re-adding restores the ticker, but whether its notes/earnings settings survive is not established; if removal deletes stored per-ticker data it counts as "delete anything". Proposed: V254-6 checks the remove endpoint first (`git grep -n "def .*remove" swingbot/admin/api_v1/watchlist*.py`); `true` if it deletes stored data beyond list membership, else `false`. **Resolved by the controller (2026-11-27): `false`** -- `remove_ticker_route` calls `watchlist_repo().remove(ticker)`, membership only; no per-ticker data is deleted.
7. **Specs that click a confirm on a hold site** move to `confirmTwoStep()` in the same task as their site: `tuning.spec.ts` (Delete; Propose stays a click if row 2 is false), `system.spec.ts` (`confirmButton(el, label)` helper; Restart, Clear; Discard per Q1), `users-tab.spec.ts` (`dialogButton('Delete')` at its three clicks — omitted by the spec, required), `risk.spec.ts`, `dashboard.spec.ts` (the helper near 546-552), `trades.spec.ts`/`trade-detail.spec.ts` (grep the click paths first), `ui/controls.spec.ts` (fixtures get `[requireHold]="false"` except one new `true` host). Cancel clicks stay plain.
8. **Layout audit and screenshots.** The `dock` check keeps `aside.live-column` in the DOM when folded (class `folded`, 56px), so its current rules pass; V254-18 adds facts `detailOpen`/`folded` and two rules: `not-folded` (1440–1919, detail open in split mode, column wider than 56 + slack) and `folded-at-xl` (≥1920 and folded). `TARGET_SELECTORS` includes `sb-drawer .grab` (V254-11b); `layout-audit-lib.mjs` accepts 1920 and an `--open detail,dialog` flag driving `OPEN_PROBES`; `FULL_WIDTHS` stays `[390, 768, 1440]` (the default run is unchanged). The screenshot tool gains `capture --widths` (default `SHOT_WIDTHS` unchanged, so v252's baselines stay comparable).
9. **Ordering.** v254 starts only after V253-4 and V253-14 are merged (and v252 Part 1). V254-1 checks markers: `frontend/src/app/ui/testing/component-css.ts` and `frontend/src/styles/_mixins.scss` exist and no `styles:` key in `ui/confirm-dialog.ts` (v252 Part 1); `animate` and no `active(` in `ui/motion/motion.service.ts` (V253-4); `rowAttention` in `ui/data-table/data-table.ts` and `announce(` in `ui/attention/attention.service.ts` (V253-14/13). If V253-16..V253-18 have not merged, tasks touching `_motion.scss`, `ui/layout.ts` styles or `data-table.ts` rebase on them before review; V254-18 does not start before V253-19.
10. **Split detail renders through templates, not re-projection.** `ng-content` cannot be re-projected conditionally into either `sb-drawer` or a pane, so pages write `<div split-list>…</div>`, `<ng-template sbSplitDetail let-id>…</ng-template>` and optionally `<ng-template sbSplitHeader let-id>…</ng-template>`. In drawer mode split-host renders `<sb-drawer [class]="drawerClass()" [stepper]="selection().stepper()">` with the header template inside a `<span drawer-header>` (so `[drawer-header]` stays the formal slot) and the detail in the body; in split mode it renders `<section role="region" aria-labelledby="<id>">` with its own header (h2, ‹ ›, ✕) and no `<dialog>`, no `sbFocusTrap`.
11. **Mode rule.** `splitMode(viewport, hostWidth, listPct)` is `'split'` when `viewport` is `lg` or `xl` and `listFits(hostWidth, listPct)` (`hostWidth * listPct / 100 >= 720`), else `'drawer'`. `hostWidth` comes from a `ResizeObserver` on the host (fallback `window.innerWidth`), plus at `lg` the width the fold frees (`aside.live-column` width minus 56, from the DOM; without it split is unreachable at 1440). `mode` never reads `foldLive()`, so it cannot oscillate; **V254-14 keeps the folded column as `aside.live-column` at 56px**. When the mode is split and the viewport is `lg`, split-host calls `SplitLayoutService.claim(this)`; it releases on close, on mode change and on destroy. Coarse pointer: no divider, `listPct` fixed at 60.
12. **Keyboard.** In split mode ↑/↓ move the selection (the table's grid handler, V254-15) and the detail follows; ←/→ are unused in split view; Esc on the host closes the detail and returns focus to the selected row. In drawer mode ←/→ step through the drawer (V254-11) unless `isStepKeyTarget` says the key came from an `input`, `textarea`, `select`, `[contenteditable]`, an element that scrolls horizontally, or an arrow-owning ARIA widget (`slider`, `tab`, `radio`, `option`, `gridcell`, `separator`; added by part 4).
13. **Vanished selection.** `SelectionModel.vanished` is `selected !== null && !ids().includes(selected)`. Stepping from a vanished id uses its last known index: `next()` selects `ids()[lastIndex]` (the row that took its place), `prev()` `ids()[lastIndex - 1]`; at the ends `hasNext`/`hasPrev` are false. If the id returns, `vanished` clears and the detail shows its content again. Split-host shows the vanished copy instead of the detail template. `DataTable` keeps its v207 close-on-leave for tables **without** `rowDetail`.
14. **Row detail on phone keeps reachability.** For a `rowDetail` table, the drawer form (below 1440 or under the floor) carries class `row-drawer`; on phone (`compact()`) it renders the `rowDetail` template followed by today's `dl.drawer-fields` dump, so `reachability.ts` keeps finding every column; at 640–1439 it renders the template only. Tables without `rowDetail` are byte-for-byte today's behaviour. `phoneTap='emit'` tables never open a detail themselves.
15. **`warn` timing is not in the spec.** Today every non-error toast defaults to 4000ms; the spec sets `info` to 8s and is silent on `warn`. Index decision: `warn` = 8000 (same class as `info`); controller may override before V254-8.
16. **Toast edge colours.** `info` `--text-muted`, `warn` `--warn`, `error` `--neg`, `alert` `--accent`, `fill` `--pos`, `target` `--pos`, `stop` `--neg`, `gap` `--neg`, `expired` `--text-muted`. Labels: `Info`, `Warning`, `Error`, `New alert`, `Filled`, `Target hit`, `Stop hit`, `Gap`, `Expired`. Icons from `ui/icon.ts` `IconName` (V254-9 picks existing names; adds none unless one is missing, then adds it to `ICON_NAMES` with its spec). `ui/contrast.spec.ts` asserts each edge ≥3:1 against `--surface-overlay` in both themes; a failing token is swapped for the next semantic token that passes and the swap recorded in the spec's `## Results`.
17. **Toast structure.** One `div.toast.elev-overlay` per toast (role `alert` for error, `status` for info/warn, none for attention kinds) holding `button.toast-body` (icon, label, message; opens the target via `toastTargetLink` → `['/dashboard']` + `{ trade: id }`, the dashboard's existing `?trade=` cold-open, and dismisses; without a target it only dismisses), `button.toast-dismiss` (`aria-label="Dismiss"`, ✕, 44px on touch) and `span.toast-countdown` (aria-hidden; absent for persistent toasts). The host's outer `role="status"` live region goes. `+N more` is `button.toast-more` after the visible four. Phone (`phone` mixin): top, `left/right: 12px`, `top: calc(env(safe-area-inset-top) + 12px)`; hidden while `OverlayStateService.sheetDragging()`.
18. **Hold vs two-step.** `pointerdown` (primary button) starts the hold; the click that follows a pointer press (`event.detail > 0`) is ignored by the confirm logic. A click with `detail === 0` (Enter, Space, assistive-tech activation) arms; a second within `ARM_MS` confirms. `requireHold=false`: any click confirms. Enter on the focused Cancel cancels (native button behaviour; focus is set to `button.cancel` after `showModal()`).
19. **Trade drawer as content.** `trade-drawer.ts` keeps its exports (`PAPER_HINT`, `PAPER_MARKER`, `TradeDrawerField`, `drawerPnl`, `tradeDrawerFields`), drops its own `<sb-drawer>` and `closed` output, and adds `TradeDrawerHeader` for the paper-marker row. Dashboard and Trades build a `SelectionModel` over their rows' ids; `openTrade(row)` calls `selection.select(row.id)` and keeps the `?trade=` URL param; closing clears both. `drawerTrade()` becomes a computed over the selection.
20. **Detail loading and errors (spec §1.4).** The trade detail is synchronous (row data); Calendar day and Research ticker wrap their detail body in v253's `sb-async` (`shape` from v253's shape map for that panel, `retry` wired to the page's reload), so first open shows the shaped skeleton and an error shows the Retry bar.
21. **Tool drawers** (`shell/tab-bar-editor.ts`, `workspaces/guide/guide.ts`, `workspaces/gallery/gallery.ts` ×2) get the new backdrop and radius through `sb-drawer`'s CSS (V254-3); no edit to those files, no split, no stepper.
22. **Release.** V254-18 bumps `VERSION.json` ui minor (reading current values at task time; v252/v253 bump first) and regenerates `swingbot/admin/version_history.json` with `python scripts/dev/build_version_matrix.py`. No bot bump (no server change).
20. **Part 1 choices (V254-1..3, 2026-11-27).** V254-2 also edits `ui/testing/theme-tokens.ts` (`NAVY_TOKENS` gains `--scrim-blur`; the tokens header and its spec regex go from twenty to twenty-one tokens; ledger row updated). V254-3 adds `@use 'sb' as *;` to `_motion.scss`; `motion-css.spec.ts`'s `MOTION` constant strips `@use` lines and every other spec reading `_motion.scss` is re-run. The only `backdrop-filter` in `src/` stays in `_motion.scss`; the `--scrim-blur` background swap lives in each component's own `::backdrop` rule (the drawer's encapsulated selector outranks the global one). The side drawer rounds its two left corners with `--panel-radius`.
21. **Part 2 choices (V254-4..7, 2026-11-27).** `requireHold` is `input.required`, so the branch is knowingly broken (AOT build fails; unconverted sites' specs throw NG0950 on open) from V254-4 until V254-7, which runs the build and every confirm spec. **The controller neither pushes nor merges the branch between V254-4 and V254-7** (CI would go red); no task adds a default to dodge it. V254-4 already adds `[requireHold]` to the `controls.spec.ts` fixtures; V254-6 adds pin tests to `watchlist.spec.ts` and `gallery.spec.ts`; `trades.spec.ts`/`trade-detail.spec.ts` get pin tests, not converted clicks (they click no confirm today). `armedLabel('Confirm')` and a blank label give `Confirm — press again`. `holdProgress` is the fill target (jumps to 1; CSS animates over `--dur-draw` = `HOLD_MS` = 1200ms).
22. **WIP stop (2026-11-27, partner said stop).** Part 3 writer was stopped mid-part. On disk: V254-8, V254-9 and an unannounced split **V254-9b** (pause on hover/focus/touch, swipe to dismiss, countdown bar) whose text may be cut off; V254-10 is missing. Resume: re-dispatch `plan-writer mode=part 3` -- it checks V254-9b is complete (finish or rewrite it), adds the V254-9b ledger row below V254-9 via a `SPLIT:` return, then writes V254-10. Parts 4-6 (V254-11..18) not started. **Done 2026-11-27:** part 3 complete (V254-8..V254-10, 9b row added); the ledger holds 19 rows, so one split of headroom remains. Part 4 done too (V254-11, V254-11b, V254-12 in `_4`, V254-13 in `_4b`): **20 rows, the cap; parts 5 and 6 cannot split a task.** **Plan complete 2026-11-27:** parts 5 and 6 written; `plan_lint.py` PASS on all 8 files, 20/20 tasks.
23. **Part 5 choices (V254-14, V254-15, 2026-11-27).** The grid's ↑/↓ handler does not call `isStepKeyTarget` (it is true inside any sideways-scrolling `.scroller`, which would swallow ↑/↓ on wide tables); it acts only when the table itself has focus (`event.target === event.currentTarget`). `DataTable` has no `pageKey`: a `rowDetail` table passes `table.<clientPaging ?? 'rows'>` to split-host, so tables without `clientPaging` share `sb.split.table.rows` (no production table uses `rowDetail` in v254). `DockState.reveal()` opens the fold sheet while folded; `closeSheet()` also clears `foldSheetOpen`. `reachability.ts` is untouched.
24. **Part 6 choices (V254-16..V254-18, 2026-11-27).** Dashboard and Trades select by row key `${id}:${leg_index}`, overriding item 19's `row.id` (two legs share a trade id; V254-15 matches on `rowKey`); `?trade=` still carries the trade id. `TradeDrawerHeader` has its own stylesheet `trade-drawer.trade-drawer-header.component.scss`. V254-16 relies on `DataTable.selection` not selecting on a phone compact tap when the table has no `rowDetail` (a Trades test fails if both drawers open: report it, do not patch around it). Calendar day's store turns a failed fetch into an empty day, so its `sb-async` has no error state and item 20's Retry cannot fire there (Research ticker's can). V254-18 keeps V253-19's audit-file edits and `CHECKS` entries, which were not on disk when it was written.

## Status (2026-12-02)

Done on branch `2026-11-26-v254-modals-drawers-and-toasts`, not merged: V254-1 (gate script; it reports BLOCKED on the four v253 markers), V254-2, V254-8, V254-11. Everything else waits for v253 (V254-3 included: it edits `_motion.scss` after V253-5b). Once v253 is merged: merge main in, re-run `scripts/dev/v254_start_gate.py`, record the PASS in the spec `## Results`, resume at V254-3. Not yet run: reviewer pass, three-width visual check (no new UI is mounted yet).
