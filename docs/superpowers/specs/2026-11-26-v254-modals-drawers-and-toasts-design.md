# v254 — Modals, drawers and toasts: split-view detail on wide screens, hold-to-confirm for destructive actions, typed toasts

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer

`Edge: none (integrity)`. `Bump: ui minor`: detail views, confirmations and
toasts behave differently on every device.

Panel choice: ux-designer for the three-device layouts, the hold-to-confirm
interaction and accessibility; senior-engineer for the overlay component
code. No figure or framing changes, so no financial-advisor; no new seams,
so no staff-engineer.

Third of four specs (v252 → v253 → **v254** → v255). **Depends on v252**
(SCSS, breakpoint mixins, layout audit) and **v253** (motion tokens,
`AttentionService`, reduced-motion block). Mockups:
`.superpowers/brainstorm/1313-1795703652/content/modals-v2.html`.

## Why

The partner asked for better modals. What exists (read 2026-11-26):

- **`ui/confirm-dialog.ts`**: a native `<dialog>`. Its inputs are
  `destructive` (default **true**), `dangerVariant` and `working` (which
  locks the button while the command runs). `confirmed` fires on click. 24
  uses in 14 files; `ui/controls.spec.ts` covers it.
- **`sb-drawer`** (`ui/layout.ts`): 85vw wide at 640–1023 and 480px at
  ≥1024. Below 640 it is already a **bottom sheet** (85dvh, drag handle,
  80px drag-to-close, `.body.scrollTop` guard, `ViewportService`). Motion is
  `sb-drawer-in/out`.
- **`dashboard/trade-drawer.ts`** owns its own `<sb-drawer>`, projects a
  `[drawer-header]`, and is mounted only while a trade is open.
- **`ui/data-table/data-table.ts`**: its row drawer is **phone-only**
  (`drawerRow() !== null && compact()`, a column dump). At ≥640px a row opens
  no detail. `testing/reachability.ts` selects `sb-drawer.row-drawer`.
- **`shell/toast.service.ts`** and `toast-host.ts`: kinds `info | warn |
  error`, `show(message, kind, ms)`. Errors persist until dismissed, and a
  click dismisses.
- The shell docks the rail and, at ≥1024, the **live column**
  (`aside.live-column`) on the right.

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | Detail by width: **≥1440 split view** with the live column folded to a strip while a detail is open; **≥1920 split view beside the live column**; **640–1439 the existing drawer**; **<640 the existing bottom sheet**. (Partner, after the ux-designer panel.) | A 55/45 split beside the live column at 1440 (list too narrow); split only at ≥1920; detail in the live column's slot |
| D2 | **Extend `sb-drawer`, don't fork it.** Widths, the phone sheet, drag-to-close and motion stay as today. | A new wrapper re-implementing the sheet |
| D3 | **Hold-to-confirm** for destructive actions, with an accessible **two-step** path for keyboard and assistive tech. | One click everywhere; hold with no alternative |
| D4 | Confirm keeps `destructive` and `dangerVariant` as styling and adds **`requireHold`** (explicit at every call site). | A `tier` input that duplicates `destructive` and flips its default |
| D5 | Toasts keep `info`/`warn`/`error` (errors still persist) and add the v253 attention kinds, fed by `AttentionService`. | Replacing the kinds |
| D6 | Blurred backdrop on fine-pointer devices only; a plain dim on touch and under `prefers-reduced-transparency`. | Blur everywhere (slow on low-end phones) |

## 1. Detail view

### 1.1 The shared pieces

- **`sb-drawer` gains:**
  - a sticky header slot, which already exists as `[drawer-header]` and is
    now formalised for every user
  - a `stepper` input (`{ hasPrev, hasNext }`) with `prev` and `next`
    outputs, which render **visible ‹ › buttons** in the header (44px on
    touch) and bind ←/→ while the drawer has focus
  - the blurred scrim (D6)
  - Widths, the phone sheet, drag-to-close and motion are unchanged.
- **`SelectionModel`** (new, `ui/selection.ts`): one class holding
  `ids: Signal<string[]>` and `selected: WritableSignal<string | null>`,
  with `next()`, `prev()` and `clear()`. It also reports whether the
  selected id has dropped out of `ids` (§1.4). Each page that opens a
  detail creates one, so the list and its detail share the selection.
- **`sb-split-host`** (new): a layout host. Below the split threshold it
  renders the list plus an `sb-drawer` with the detail. At or above it,
  it renders the list and the detail side by side as a **non-modal
  region**: not a `<dialog>`, `role="region"`, labelled by the detail's
  title, with no focus trap, so both panes stay live.

### 1.2 Split view (≥1440)

- **1440–1919:** opening a detail folds the live column into a 56px strip
  showing icons and counts. Tapping the strip opens the live column as an
  overlay sheet from the right; closing the detail restores it. The split
  is list 60% / detail 40%, and the **list never goes below 720px**. If the
  viewport can't give it 720px (window resized), the detail falls back to
  the drawer.
- **≥1920:** list, detail and live column side by side; nothing folds.
- **Divider:** `role="separator"`, `aria-valuenow` (the list's percentage),
  ←/→ moves it 5% when focused, a 44px hit area, and limits of 40–70%.
  Fine pointer only; on coarse-pointer devices there is no divider and the
  split is fixed at 60/40. The position is remembered per page in
  `localStorage` (try/catch; default 60).
- **Keyboard:** the list is a grid with `aria-activedescendant`; ↑/↓ moves
  the selection and the detail follows. ←/→ are not used in split view, so
  they don't collide with a row's own handlers. Esc closes the detail.

### 1.3 Pages

| Page | Today | Change |
|---|---|---|
| Dashboard trades + `trade-drawer.ts` | parent-owned drawer, mounted while open | the page wraps its list in `sb-split-host`; `trade-drawer.ts` becomes the detail content (keeps `[drawer-header]`) |
| `sb-data-table` rows | phone-only drawer with a column dump | **new feature:** a `rowDetail` template input plus a `selection` input. When set, rows open the detail at every width through `sb-split-host`. `phoneTap='drawer'` and the `.row-drawer` class stay, so `reachability.ts` still finds it. Tables without `rowDetail` keep today's phone-only behaviour |
| Calendar day, Research ticker | parent-owned drawer | wrap in `sb-split-host` |
| Tab-bar editor, Guide, Gallery | tool drawers, not row detail | restyle only (blur scrim); no split |

### 1.4 Edge states

- When the selected row disappears while open (closed trade filtered out,
  refresh), the detail shows "This item is no longer in the list" with a
  Close button, and the stepper skips over it.
- On first open, the detail shows the v253 shaped skeleton while it loads.
  An error inside the detail uses v253's error state with Retry.
- **Phone:** stepping uses the visible ‹ › buttons only. There is **no
  swipe-to-step**, because it conflicts with horizontal scroll inside the
  detail and with the OS back-swipe. Drag-down-to-close stays as today.

### 1.5 Overlay accessibility

The drawer and the sheet stay on today's path: `FocusTrap`, modal
semantics, focus returned to the opening row, and the
`DIALOG_CLOSING_EVENT` handling for hints. The split pane is the only
non-modal path, described in §1.1.

## 2. Confirm dialog

- **Inputs:** `destructive` and `dangerVariant` keep their meaning (copy
  and styling). New: **`requireHold: boolean`**. A source-scan spec fails
  any `<sb-confirm-dialog` without an explicit `[requireHold]`, so every
  call site decides. The plan lists all 24 sites with their value and the
  reason. `true` at minimum for: restart bot, clear log, delete anything,
  close a trade, reset settings, killswitch.
- **Focus:** on open, focus goes to **Cancel**. Enter activates whichever
  button is focused, so Enter on Cancel cancels.
- **`requireHold: false`:** as today, restyled. The confirm button
  confirms on click, or on Enter when focused.
- **`requireHold: true`:**
  - **Pointer:** pressing fills a bar on the confirm button over 1.2s;
    `pointerup`, `pointercancel` or `pointerleave` before the end cancels
    and empties it.
  - **Keyboard and assistive tech (two-step):** activating the button
    (Enter, Space, or a screen-reader click) **arms** it. Its label becomes
    "Confirm restart — press again" for 5s, announced via `aria-live`. A
    second activation within 5s confirms; otherwise it disarms.
  - Under reduced motion the fill bar is replaced by a stepped label (33%,
    66%, done).
  - Every timer is cleared on close (`onClosed`), so a closed dialog can
    never emit `confirmed`. After confirming, `working` locks the button as
    today.
- Hit area ≥44px on touch for both buttons.

## 3. Backdrop and overlay shape

- **Fine pointer (`@media (pointer: fine)`):** `backdrop-filter:
  blur(6px)` plus the scrim lowered to 0.45 opacity.
- **Touch, `prefers-reduced-transparency`, or no `backdrop-filter`
  support:** plain dim at today's 0.72.
- Overlays use v252's `--panel-radius` on their open edges and
  `elevation(overlay)`. Motion is v253's tokens; reduced motion fades only.

## 4. Toasts

- **Kinds:**
  - kept: `info`, `warn`, `error`; **errors still persist until
    dismissed**
  - added: `alert`, `fill`, `target`, `stop`, `gap`, `expired`, raised by
    `AttentionService` (v253) whenever it records one of those events
- `show(message, kind, ms?, target?)`. The new `target: { kind, id }` makes
  the toast body open the detail; a visible **✕** dismisses. With no
  target, a click on the body dismisses, as today.
- **Every type has an icon and a text label** besides its edge colour. Each
  edge colour meets 3:1 against the toast surface; the plan checks this with
  the contrast gate.
- **Timing:** `info` 8s; `alert`, `fill` and `expired` 12s; `target`,
  `stop` and `gap` 15s. The row cue (v253) persists anyway. The countdown
  bar pauses on hover, on focus, and while touched (resuming 2s after
  release).
- **Stacking:** at most 4 visible, newest on top. Older ones collapse into a
  `+N more` **button** that expands the stack; it is reachable by keyboard
  and touch.
- **Position:** bottom-right on ≥640px. On a phone, full width minus 12px
  gutters, 12px below the top bar (`--topbar-h`), so the account avatar stays
  tappable (partner, 2026-12-04; replaces the very-top placement), and hidden
  while a bottom sheet is being dragged. Swipe right dismisses, besides the ✕.
- **Announcement:**
  - `info`, `warn` and `error` toasts use `role="status"` (error:
    `role="alert"`)
  - attention kinds don't announce themselves, because v253's live region
    already did; no double announcement

## Tests

- `sb-split-host`:
  - drawer below 1440, split at 1440 with the live column folded, split
    beside the live column at 1920
  - falls back to the drawer when the list would go under 720px
  - non-modal: no `<dialog>`, no focus trap
- `SelectionModel`: next and prev at the ends, a vanished selection, clear.
- Divider: separator role and value, keyboard 5% steps, limits,
  persistence (storage throws → 60), absent on coarse pointer.
- `sb-drawer` stepper: ‹ › buttons and ←/→, 44px on touch. The existing
  drawer and sheet specs (widths, 85dvh, 80px drag) pass unchanged.
- `sb-data-table`: a `rowDetail` table opens the detail at every width; one
  without it keeps phone-only behaviour; `reachability.ts` still finds
  `.row-drawer`.
- Confirm:
  - initial focus on Cancel
  - `requireHold=false` confirms on click and Enter on the button
  - hold: confirms only after 1.2s; cancels on pointerup, pointercancel
    and pointerleave
  - two-step: arm, confirm within 5s, disarm after 5s
  - no `confirmed` after close mid-hold
  - the source-scan spec fails a missing `[requireHold]`
  - the existing specs that click `confirmed` on a hold site (dashboard,
    risk, trades, trade-detail, tuning, system; the plan lists them) move
    to the two-step helper
- Toasts:
  - error still persists
  - timings per kind
  - pause on hover, focus and touch
  - `+N more` reachable by keyboard
  - body opens the target; ✕ dismisses
  - safe-area top on phone
  - no double announcement for attention kinds
- Backdrop: blur only on fine pointer (style gate on the `@media` and
  `@supports` rules).
- **Layout audit** (`frontend/scripts/layout-audit.mjs`) at 390, 768, 1023,
  1024, 1440 and 1920, each with a detail open and a dialog open. It checks
  for no sideways scroll and for ≥44px targets on touch: hold button, ‹ ›,
  ✕, divider and grab handle. The v252 screenshot script runs at the same
  widths.

## Out of scope

- Chart content inside the detail: v255 provides the compact trade chart.

## What follows

v255 provides the compact trade chart the detail embeds.

## Panel review

Run 2026-11-26 on the spec as committed (560acd19).

- ux-designer 1 (BLOCKING): split at 1440 beside rail + live column too narrow -- applied after partner decision (D1, §1.2: live column folds; ≥1920 side by side; 720px list floor)
- ux-designer 2 (BLOCKING): hold-to-confirm has no accessible path -- applied (D3, §2 two-step, reduced-motion label)
- ux-designer 3: swipe stepping conflicts; no visible controls -- applied (‹ › buttons, no swipe-to-step, toast ✕)
- ux-designer 4: tablet drawer width and the 768/1024 states -- applied (existing 85vw/480 kept; audit widths)
- ux-designer 5: focus trap, inert, roles, list semantics, key collisions -- applied (§1.2 keyboard, §1.5)
- ux-designer 6: divider keyboard, hit area, touch -- applied (§1.2 divider)
- ux-designer 7: toast stack, announcements, touch pause, timing, safe area -- applied (§4)
- ux-designer 8: colour-only toast types; blur cost on phones -- applied (icons and labels, 3:1 check, D6)
- ux-designer 9: layout audit and target sizes missing -- applied (Tests)
- senior-engineer 1 (BLOCKING): `tier` duplicates `destructive` and flips its default -- applied (D4 `requireHold`, explicit everywhere)
- senior-engineer 2 (BLOCKING): Enter/focus undefined; stale hold timer -- applied (§2 focus on Cancel, timers cleared on close, tests)
- senior-engineer 3 (BLOCKING): drawer already is the phone sheet with its own widths -- applied (D2, extend `sb-drawer`; the spec's 90vw/90% values dropped)
- senior-engineer 4 (BLOCKING): data-table detail is phone-only; reachability selector -- applied (§1.3 `rowDetail` as a new feature, `.row-drawer` kept)
- senior-engineer 5: split needs a shared host and selection -- applied (`SelectionModel`, `sb-split-host`, §1.3)
- senior-engineer 6: toast kinds, persistent errors, no target, click conflict -- applied (D5, §4)
- senior-engineer 7: hold tests and the existing confirm specs -- applied (Tests)
- senior-engineer 8: split pane must not be a `<dialog>`; second focus path -- applied (§1.1, §1.5)

## Results

### V254-1 start gate (2026-12-02, 9abb3974)

- **Dependencies:** **BLOCKED** -- v252 markers present; v253 not merged
  (`attention.service.ts`, `MotionService.animate`, `DataTable.rowAttention`,
  `AttentionService.announce` missing). V253-19: not merged. The partner asked
  for the v254 tasks that do not depend on v253: V254-1, V254-2, V254-8 and
  V254-11 only. Re-run the gate before any other task.
- **Confirm sites:** 17 production sites in 9 files, equal to the plan's
  Handoff 6.

  | Site (file:line at this HEAD) | Title | `requireHold` |
  |---|---|---|
  | workspaces/analytics/tabs/tuning.ts:234 | Delete this proposal? | true |
  | workspaces/analytics/tabs/tuning.ts:247 | Stage these parameters? | false |
  | workspaces/dashboard/dashboard.ts:375 | closeAllTitle() | true |
  | workspaces/gallery/gallery.ts:423 | Delete this? | true |
  | workspaces/gallery/gallery.ts:952 | Clear the demo log? | true |
  | workspaces/gallery/gallery.ts:960 | Halt trading? | true |
  | workspaces/gallery/gallery.ts:969 | Delete this demo row? | true |
  | workspaces/risk/risk.ts:630 | dialogTitle() | true |
  | workspaces/system/system.ts:158 | Restart the bot | true |
  | workspaces/system/system.ts:168 | Clear the log | true |
  | workspaces/system/system.ts:177 | Discard unsaved settings? | false |
  | workspaces/system/users-tab.ts:191 | 'Delete ' + (deleting()?.username ?? '') | true |
  | workspaces/trades/trade-detail.ts:455 | confirmTitle() | true |
  | workspaces/trades/trades.ts:610 | confirmTitle() | true |
  | workspaces/trades/trades.ts:624 | bulkTitle() | true |
  | workspaces/trades/trades.ts:633 | Reset while the kill switch is tripped | true |
  | workspaces/watchlist/watchlist.ts:434 | Remove from the watchlist | false |

### V254-1 start gate re-run (2026-12-03, 45f547fe)

- **Dependencies:** PASS -- v252/v253 merged into the branch; V253-19 merged.
- **Confirm sites:** 17 production sites in 9 files, census matches Handoff 6;
  titles and `requireHold` values unchanged, line numbers shifted with v253.

### V254-18 (2026-12-04)

Local build of the branch against `swingbot_prod_replica` (full rebuild,
MATCH, alembic `v239_001`), graphite, one width per run with
`--open detail,dialog`. Commits `c18ab155` (audit probes), `390271ec`
(`capture --widths`), `cbcb8109` (audit toast fix). No allow-list entry added.

| Width | Verdict |
|---|---|
| 390 | 1 unallowed, 0 allowed (the `vcenter` finding below) |
| 768 | 0 unallowed, 0 allowed |
| 1023 | 0 unallowed, 0 allowed |
| 1024 | 0 unallowed, 0 allowed |
| 1440 | 0 unallowed, 0 allowed |
| 1920 | 0 unallowed, 0 allowed |

- **Open, outside v254's files:** `/insights/analytics?tab=partials` @390,
  `vcenter`, `sb-runner-endings > th.pin "Giveback (any ending)"`, content high
  by 11px (v219/v253 component; not fixed, not allowed).
- **Audit fix:** the first 390 run failed the dock and profile-menu taps
  because attention toasts (phone, very top at the time) covered the live strip
  and the account avatar; `cbcb8109` hid `sb-toast-host` for every tap-driven
  check. Superseded by the follow-up below.
- **Toast placement follow-up (partner, 2026-12-04):** phone toasts now start
  12px below the top bar; `--topbar-h` carries no safe-area inset and the bar
  adds none, so the rule no longer reads `env(safe-area-inset-top)`. A 390 run
  with no mask passed hint, profile-menu and open, and failed only the dock
  taps (`/dashboard`, `/trades`: "live strip: cannot tap"). The mask now wraps
  the dock check alone. **Still covered while phone toasts show:** the live
  strip and the page content under the stack (about two toasts reach y≈180 on
  `/dashboard`; up to four plus `+N more` reach further). The top bar and the
  avatar stay free; errors persist, so they cover the strip until dismissed
  (✕ or swipe). Confirm run with the narrowed mask: 390, 0 unallowed, 0
  allowed; the partials `vcenter` finding below did not reproduce in it (that
  tab's "Other definition" hint also failed to open, so treat it as open).
- **Owed browser checks (V254-16, V254-17), `/dashboard`, `/trades`,
  `/calendar`, `/insights/research`:** 390 a bottom sheet (on `/trades` it is
  the table's row drawer, without a stepper, by design); 768, 1023 and 1024 the
  drawer with previous/next (44px up to 1023, 28px at 1024); Next and the arrow
  keys step both ways in the drawer; 1440 list and pane with the live column
  folded to 56px and no horizontal scroll box in it; 1920 list, pane and live
  column side by side (the column in its 40px collapsed state), arrows unused
  in split view per §1.2. No page scrolled sideways with a detail open. The
  audit reported no "nothing to open", `/dashboard` included. The confirm
  dialog is centred (contact sheets).
- **Observations, not changed:** opening the position drawer (below 1440) puts
  focus on "About paper trades", so its hint opens with the drawer; the
  collapsed 40px live column (1024, 1920) overflows its own box by 1px
  (`40>39`); while a scan strip shows, `sb-scan-progress` (y 39..80,
  `pointer-events: none`) overlays the top of a stuck split-pane header
  (`/insights/research`, buttons stay clickable).
- **V254-5 browser hold check:** PASSED at 390, 768 and 1440.
- **Screenshots:** `capture --widths 390,768,1023,1024,1440,1920`; label
  `v254-rec` (`--record-har`, 116 shots) and `v254` (`--replay-har`, both
  themes, 232 shots), all with `done.json`, exit 0. The replay was stopped once
  by a low-memory reap of the background shell and resumed where it stopped.
  The shots live in the worktree's gitignored `logs/v252-shots/`.

### Final-review fix wave (2026-12-04)

- **Hold for both row-menu commands (partner ruling, 2026-12-04):**
  `sb-row-actions` "Close position" and "Cancel plan" no longer send on one
  click. Both open `sb-confirm-dialog` with `[requireHold]="true"`, titled and
  worded by `trade-actions.ts`, bound to the trade chosen. A row that becomes
  another trade, a status that no longer allows the command, or a destroyed
  menu drops the dialog with nothing sent. Escape on the open menu closes the
  menu alone; left/right on a menu item do not step trades.
- **A link to the trade already in `?trade=`:** after stepping to another trade,
  following a toast or link to the URL on screen shows the linked trade again.
  A reload of the data still keeps the stepped one.
- The V254-1 gate test that pinned the live tree to 17 confirm sites is gone
  (this adds a site); `confirm-usage.spec.ts` enforces `[requireHold]`.

### Pre-merge verification (2026-12-04)

- AOT production build exit 0, no budget error (budget warnings only).
- Local instance on the replica, Playwright at 390/768/1440: Dashboard trade
  detail (sheet/drawer/pane), and the Trades drawer/pane at 768/1440: row menu,
  Escape on menu and on confirm each close only their own layer, Cancel closes
  only the confirm, confirm on top with focus on Cancel, buttons and menu items
  44px at 390/768, no sideways scroll; gallery split panels fit at 390. No
  mutating request was attempted; no hold was completed.
- Not reachable in a browser: a table row's menu or inline row action. Neither
  table shows the `actions` column (it is in no baseline column set, files this
  branch does not change), so the Trades phone drawer has no row menu either.
  The row-isolation case is covered by `row-actions.spec.ts` (20 passed).

### Last fixes before merge (2026-12-04)

- **`DataTable.rowDetail` (§1.3):** shipped and covered by `data-table.spec.ts`,
  but no production page sets it yet; the pages with a detail view host their
  own `sb-split-host`. The `selection` input beside it is passed on its own by
  the Dashboard positions table, Trades and Research.
- **Background refresh keeps the stepped trade:** the "link to the URL on
  screen re-selects" rule above also fired on `RouteRefreshService`'s
  same-URL refresh after a mutation, jumping the Dashboard detail back to the
  `?trade=` one. A navigation carrying `BACKGROUND_REFRESH_INFO` is now skipped.
- `scripts/dev/v254_start_gate.py` and its test are removed: a one-off gate
  whose expected confirm sites were stale. The plan's mentions are history.
