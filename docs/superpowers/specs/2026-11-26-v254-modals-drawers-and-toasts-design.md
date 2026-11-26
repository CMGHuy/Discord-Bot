# v254 — Modals, drawers and toasts: split-view detail on wide screens, hold-to-confirm for destructive actions, typed toasts

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer

`Edge: none (integrity)`. `Bump: ui minor`: detail views, confirmations and
toasts behave differently on every device.

Panel choice: ux-designer for the three-device layouts and the
hold-to-confirm interaction; senior-engineer for the overlay component code.
No figure or framing changes, so no financial-advisor; no new seams, so no
staff-engineer.

Third of four specs (v252 → v253 → **v254** → v255). **Depends on v252**
(SCSS, breakpoint mixins) and **v253** (motion tokens, `sbAttention`).
Mockups: `.superpowers/brainstorm/1313-1795703652/content/modals-v2.html`.

## Why

The partner asked for better modals. Today's overlay family:

- `ui/confirm-dialog.ts`: 24 call sites (restart bot, clear log, risk
  confirm, …). Every action, destructive or not, confirms with one click.
- `sb-drawer` (`ui/layout.ts`): right-hand drawer for trade detail
  (`dashboard/trade-drawer.ts`), data-table rows, calendar, gallery,
  research, guide and the tab-bar editor.
- `shell/live/live-sheet.ts` and `shell/more-sheet.ts`: phone bottom sheets.
- `shell/toast-host.ts` and `toast.service.ts`: toasts.

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | Detail view by width: **≥1440px split view** (no overlay); **640–1439px refined right drawer**; **≤639px bottom sheet**. | A drawer at every width; a centred large modal (hides the list) |
| D2 | **Tiered confirm:** normal actions click to confirm; destructive actions **press and hold for 1.2s**. | One click everywhere |
| D3 | **Backdrop:** 6px blur plus dim; plain dim where `backdrop-filter` is unsupported. | Plain dim only |
| D4 | **Toasts:** stacked bottom-right, typed by colour, halo on new alerts, countdown that pauses on hover, click opens the detail; on a phone, toasts sit at the top and swipe away. | Unchanged toasts |

## 1. Detail view (`sb-detail`)

One new component, `sb-detail`, wraps today's `sb-drawer` uses that show a
**row's detail** (trade drawer, data-table row, calendar day, research
ticker). Uses that are tools rather than detail (tab-bar editor, guide)
stay on `sb-drawer` with the restyle only.

- **≥1440px (`@include wide`):** the page lays out as list | detail
  (55 / 45, the divider is draggable between 40% and 70% and remembered per
  page in `localStorage`, try/catch). No scrim; both panes stay live; ↑/↓
  in the list moves the selection and the detail follows. Esc closes the
  detail and the list takes the full width.
- **640–1439px:** right drawer, 480px wide (90vw max), with a blurred scrim,
  a sticky header (ticker, side chip, ✕), a mini chart of the plan (v255's
  trade chart in a compact mode; until v255 lands, today's chart), and
  ←/→ to step to the previous or next row without closing.
- **≤639px:** bottom sheet with a grab handle, opening to 90% height;
  drag down to close, and swipe left/right to step through rows.
- Focus moves into the detail on open and back to the row on close;
  `aria-modal` only in the overlay forms.

## 2. Confirm dialog

`confirm-dialog.ts` gains `tier: 'normal' | 'destructive'` (default
`normal`).

- **normal:** as today, restyled: blurred backdrop, v253 pop-in, Enter
  confirms.
- **destructive:** the confirm button becomes **Hold to <verb>**. Pressing
  (pointer or Space) fills a bar over 1.2s; releasing early cancels and
  empties it. Enter does nothing. Keyboard users hold Space. A screen-reader
  label states "press and hold".
- The plan classifies all 24 call sites. Destructive at minimum: restart
  bot, clear log, delete anything, close a trade, reset settings. Each
  call site's tier is listed in the plan with its reason.

## 3. Backdrop and overlay shape

- Scrim: `backdrop-filter: blur(6px)` plus `--scrim` (the existing 0.72
  navy or graphite tint lowered to 0.45 when blur applies), via an
  `@supports` fallback.
- Overlays use `--panel-radius` (v252) on their open edges, and
  `elevation(overlay)`.
- Motion: v253's pop-in (dialog), drawer-in (right) and sheet-in (bottom),
  with matching outs.

## 4. Toasts

- Position: bottom-right, stacked newest on top, max 4 visible (older ones
  collapse into a "+N more" chip). Phone: top, full width minus 12px
  gutters.
- Types and edge colour: `alert` (accent, with the v253 halo ×3), `target`
  (mint), `stop` (coral), `warn` (amber), `info` (muted).
- A countdown bar along the bottom (6s default, 10s for target and stop);
  hovering or focusing pauses it.
- A toast with a target (alert id, trade id) opens `sb-detail` on click.
- Phone: swipe right to dismiss.

## Tests

- `sb-detail`: the layout switches at 639/640 and 1439/1440; split divider
  limits and persistence (storage throws → default 55/45); ↑/↓ and ←/→
  stepping at the list ends; Esc and focus return; sheet drag-to-close
  threshold.
- Confirm: normal confirms with click and Enter; destructive ignores Enter,
  confirms only after 1.2s of holding, cancels on early release; Space-hold
  works; the label is announced. A spec lists every call site's tier and
  fails a new `sb-confirm-dialog` without an explicit `tier`.
- Backdrop: the `@supports` fallback rule exists (style gate).
- Toasts: stack cap and "+N more"; type colours; pause on hover and focus;
  click opens the detail; swipe dismiss on touch.
- v252's screenshot script at all three widths, with each overlay open.

## Out of scope

- Chart content inside the detail (v255).

## What follows

v255 provides the compact trade chart that `sb-detail` embeds.
