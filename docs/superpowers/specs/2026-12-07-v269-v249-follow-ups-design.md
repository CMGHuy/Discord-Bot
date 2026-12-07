# v269 — v249 follow-ups: `dims=` freshness tag, error hygiene, as-of mark accessibility

**Version:** ui 1.57.1 · bot 2.21.0
**Bump:** ui patch, bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, staff-engineer, senior-engineer

`Edge: none (integrity)`: no entry, exit, stop, sizing or alert rule changes.
`Bump: bot patch`: the `?dims=` Attribution request gains an ETag and the
v250 freshness guards, and two error messages stop carrying exception text —
no new behaviour a reader sees. `Bump: ui patch`: the as-of mark's failure is
announced at once, focus lands on the page title after its Retry, and its
colour is checked for contrast — accessibility fixes to an existing control.

## Why

The v249 pre-close-out panel
([v249 spec](implemented/2026-11-25-v249-admin-client-data-layer-design.md)
§ Panel review (pre-close-out)) left five ADVISORY findings open. v249 is
deployed (ui 1.56.0 / bot 2.20.7); these are the gaps it shipped with.

1. **`?dims=` is never tagged** (staff-engineer 1+2). `_request_view`
   (`swingbot/admin/api_v1/prebuilt_read.py:120-134`) only resolves a view
   from `dim`; with `dims=` it returns None, so `etag_inputs` returns `()`.
   The request therefore never answers 304, its single-flight key never gets
   the V250-17b `#fp=` part (`single_flight.py:request_key`), and a miss
   block skips the V250-17c `store_snapshot.read_direct()`
   (`prebuilt_read.py:163`, `:294`). The four single-`dim` requests it
   replaced had all three. v249's own spec (§ Ops) promised a background
   refresh "sends the browser's normal conditional request, so a 304 refresh
   costs the server almost nothing" — for Attribution it does not.
2. **Raw exception text reaches the browser** (staff-engineer 5,
   senior-engineer 1). A failed `dims=` block answers
   `f"{type(exc).__name__}: {exc}"` (`analytics.py:293`), which
   `analytics-breakdowns.ts` copies into the panel's error state, so a
   psycopg or SQL message can show on the Attribution panel.
   `reports.py:47` (`_envelope`) does the same for a whole 500. Both
   failures are already logged with the traceback.
3. **"refresh failed" is announced politely** (ux-designer 2). The mark is
   one `aria-live="polite"` paragraph (`frontend/src/app/ui/as-of-mark.ts`).
   Since `baf2a421c`, `sb-async` hides its own `role="alert"` retry bar while
   the mark shows a failure, so on a remembered page a screen-reader user
   now hears the failure later and less insistently than before v249.
4. **Focus is lost after the mark's Retry** (ux-designer 3). Retry sits
   inside the mark; when the refresh settles the button is removed and
   keyboard focus falls back to `<body>`.
5. **The failed colour's contrast is unmeasured** (ux-designer 4). The
   failed state is `color: var(--warn)` (`--amber-500`) at `--text-micro`
   (`as-of-mark.component.scss`), on `--surface` in both themes (Graphite,
   the bare `:root`, and Navy, `:root[data-theme="navy"]`). It is not
   colour-only (the words and the ⚠︎ glyph carry it), but no test shows the
   text is legible.

## Goals

1. `GET /api/v1/analytics/by-dimension?dims=…` answers 304 to a matching
   `If-None-Match` exactly when the single-`dim` form would for every named
   dim, and its single-flight key and miss-block reads keep the V250-17b and
   V250-17c guarantees.
2. No response body of the analytics `dims=` blocks or of
   `reports.py`'s `_envelope` carries exception type or text.
3. A failure of the mark is announced as an alert; "updating" and the clear
   stay polite.
4. After the mark's Retry, focus is on the page's `<h1>`.
5. The mark's failed text meets 4.5:1 against `--surface` in both themes,
   pinned by a test.

## Non-goals

- Tagging any other untagged route.
- The 300 ms removal condition and the after-run (v249 Goal 7, still owed
  in the v249 spec Results).
- Changing the KPI tile "Updating" spinners or any `sb-async` behaviour.
- Other `ApiError` messages built from exception text outside the two named
  sites.

## Anti-goals

- A `dims=` ETag that matches while any one block's view has moved on (a
  stale 304 is worse than no 304).
- Losing the server-side detail: the log keeps the type, message and
  traceback.
- An alert that fires on every routine refresh ("updating" must stay quiet).
- Recolouring `--warn` everywhere: other users of the token are not in scope.

## Approaches (item 1; the others had one sensible way)

- **Composite tag over all dims (chosen by the partner).** Resolve each named
  dim's prebuilt view; the ETag hashes every view's live fingerprint in
  `dims` order; `#fp=` carries the combined fingerprint; a miss block runs
  `read_direct()` as the single form does. One request keeps its 304 and
  both guards.
- Tag only when every block hits: simpler, but still bypasses the guards on
  the cold case where they matter most.
- Drop `dims=` and return to four requests: undoes v249's one-request and
  trades-loaded-once savings.

## Design

### 1. Composite `dims=` tag (`prebuilt_read.py`, `single_flight.py`)

- A `dims=` request resolves to a tuple of views, one per dim, after the
  same parsing and collapse `analytics.py` applies (unknown dim → no tag,
  exactly as the route then answers 400; duplicates collapsed in first-seen
  order; scope parsed once and shared). The existing single-`dim` path is
  unchanged.
- The tag's fingerprint is the ordered combination of each view's
  `live_view_fingerprint`, joined so that a change in any one view changes
  it (reuse `fingerprints.combine` or join with a separator that cannot
  occur in a fingerprint — the builder's call, stated in a comment).
  `etag_inputs` hashes it as it does a single fingerprint; `META_ROUTES`
  does not include this route, so no `as_of` part.
- `setattr(g, _G_TAG_FP, combined)` as today, so `request_key` appends
  `#fp=<combined>` with no change to `single_flight.py` beyond its docstring
  naming the composite case.
- Because the tag is now set, the existing `tag_fingerprint() is None`
  check lets each miss block call `read_direct()` (V250-17c) as the single
  form does; confirm both call sites (`:163`, `:294`) see it per block.
- If any one view is unreadable (`fingerprint_or_none` → None), the request
  gets no tag at all (anti-goal 1), as an unreadable single view does today.

### 2. Fixed error messages (`analytics.py`, `reports.py`)

- A failed `dims=` block: `{"error": {"code": "dimension_failed", "message":
  "This breakdown could not be computed."}}`. The `swallowed(...)` call above
  it already logs type, message and traceback; unchanged.
- `reports.py` `_envelope`: `ApiError("report_unreadable", "The report could
  not be read.", 500) from exc`, and log the exception with its traceback
  before raising (the `ApiError` handler does not log the cause today —
  the builder confirms; if it already does, no extra log).
- Tests: `test_api_v1_analytics.py:462` asserts the fixed message and that
  neither the exception class name nor its text appears anywhere in the
  body; `test_api_v1_reports.py` the same for its 500.

### 3–4. Mark accessibility (`as-of-mark.ts`, `page.ts`)

- The mark keeps its reserved line and its polite paragraph for "as of HH:MM
  · updating" and the clear. The failed words move into an element with
  `role="alert"` inside the same line, rendered only in the failed state, so
  the failure is announced once, assertively, when it appears. Visible text,
  glyph and Retry are unchanged; the v249 three-width check and its exact-copy
  assertions must still pass unedited.
- Retry: on click, before `loader.retry()`, focus moves to the page's
  `<h1>` (`page.ts:45`), which gains `tabindex="-1"` (programmatic focus
  only, no tab stop, no visible focus ring change for mouse users — use
  `:focus-visible` rules as they stand). The mark reaches the `<h1>` through
  the `sb-page` it sits in; the builder picks the seam (an injected page
  handle or a DOM query scoped to the host's page), stated in the plan.
- Tests: the failed state renders one `[role=alert]` with the failure words
  and the updating state renders none; clicking Retry leaves
  `document.activeElement` on the page `<h1>`; the `<h1>` is not in the tab
  order.

### 5. Contrast (`as-of-mark.component.scss`, tokens)

- A spec computes the WCAG contrast ratio of the mark's failed colour on
  `--surface` for Graphite and Navy from the token sources (the way existing
  token specs read `_tokens.scss`), and requires ≥ 4.5:1.
- If `--warn` passes in both themes, the test is the whole change. If not,
  add a `--warn-text` token per theme (a lighter amber that passes, from the
  existing palette scale) and use it for `.as-of--failed` only.

## Testing

Unit tests as named above, in the existing files
(`tests/admin/test_api_v1_analytics.py`, `tests/admin_perf/test_prebuilt_read.py`,
`tests/admin/test_api_v1_reports.py`, `frontend/src/app/ui/as-of-mark.spec.ts`,
`frontend/src/app/ui/page.spec.ts`, a token spec). For item 1, mirror the
single-`dim` tests: a 304 on a repeat with the ETag; a 200 with a new ETag
after one named dim's view fingerprint changes; a follower with a newer
combined fingerprint does not join an older leader; a miss block reads past
the snapshot. Re-run `frontend/scripts/v249-as-of-mark-check.mjs` and
`layout-audit.mjs` at 390/768/1440 on a local instance. No full suite
locally; CI runs it. Every new or changed function stays under complexity 15.

## What follows

Nothing scheduled. The v249 after-run stays owed in the v249 spec.
