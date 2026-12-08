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
   `reports.py:47` (`_envelope`) does the same for a whole 500. The `dims=`
   block failure is logged with its traceback; the reports failure is not
   logged at all (the `ApiError` handler does not log), so today its only
   record is the response text.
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
   pinned by a test (already true: `contrast.spec.ts`; § 5).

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

### 1. Composite `dims=` tag (`dims_param.py`, `prebuilt_read.py`, `analytics.py`)

- **One parser, one owner.** A new module `swingbot/admin/api_v1/dims_param.py`
  holds `parse_dims(args) -> list[str] | None | DimsInvalid`: names in
  request order, duplicates collapsed, `None` when `dims` is absent, and a
  non-raising invalid marker (with the message the route returns) for `dim`
  beside `dims`, an empty list, or an unknown name. `analytics._dims_param`
  becomes a thin wrapper that raises `ApiError(..., 400)` on the marker;
  `prebuilt_read` imports the module at top level (it imports neither
  `analytics` nor `prebuilt_read`, so no cycle). Messages and 400 behaviour
  are unchanged.
- **Where it resolves.** `_request_view` stays single-view. A new
  `_request_views(route_key, args) -> tuple[ViewSpec, ...] | None` in
  `prebuilt_read.py` handles `analytics.by_dimension` with `dims`: invalid →
  None (no tag, as the route then answers 400); `reject_unknown(args,
  ("dims",))`; scope parsed once; one `view_for(route_key, scope=scope,
  variant=dim)` per name. `etag_inputs` branches to it before
  `_request_view`.
- **The combined fingerprint** is the per-view fingerprints joined with `+`
  in `dims` order (a hex fingerprint never contains `+`).
  `fingerprints.combine` is **not** used: it treats its inputs as fingerprint
  names, sorts them and raises on unknown names. Each view's fingerprint
  comes from `fingerprint_or_none`; if any is None the request gets no tag
  (`()`), never an exception inside `compute_etag`. `etag_inputs` hashes the
  joined string as it does a single fingerprint (`META_ROUTES` does not
  include this route: no `as_of` part) and sets `g`'s tag fingerprint to it,
  so `single_flight.request_key` appends `#fp=<joined>` unchanged (docstring
  only).
- **Order is part of the tag.** `conditional.normalised_query` sorts the
  query's (key, value) pairs, but `dims=a,b` and `dims=b,a` are different
  values, so they hash to different ETags, matching their different block
  order. A test pins it.
- **A body with an error block is never tagged.** A partly failed `dims=`
  request is a 200 with an `{"error": …}` block; tagged, it would 304 on the
  panel's Retry until some view moved (anti-goal 1). `_multi_dimension_body`
  must mark the response so every request returning the body sees it,
  including a single-flight follower: `etagged` wraps above `flight`, and a
  follower gets the leader's frozen response, not its `g`. So the route sets
  a response header (e.g. `X-Swingbot-Partial: 1`) on a body with an error
  block; the frozen headers replay it to followers, and the tagging wrapper
  (`conditional.py`, where a 200 is tagged) skips the ETag when the response
  carries it. A test covers a follower. A single-`dim` failure is a 500 and is already never tagged.
- **`read_direct` (V250-17c).** `serve`'s miss path already calls it
  whenever `tag_fingerprint()` is set, so no `serve` change is needed. For
  this route only `serve`'s miss path
  (`prebuilt_read.py:294`) applies; `meta_as_of`'s call (`:163`) is for
  `META_ROUTES` and stays untouched. `read_direct` sets a request-wide flag
  (`store_snapshot.py:80-82`) and is idempotent: the first miss block makes
  the rest of the request, including the shared `_scoped_once` trade load,
  read past the snapshot; a hit block before it reads nothing from the store.
- **Blast radius and rollback.** Admin container only; the Attribution
  panel is the one reader. Rollback: `ADMIN_PREBUILT_VIEWS=off` via SIGHUP
  removes every prebuilt tag (`conditional.py` `_prebuilt_eligible`), or
  `scripts/ops/rollback_to.sh`; `build_identity.build_version()` in the tag
  inputs means a tag from another build never 304s.
- **Complexity.** Split the resolver into parse (`dims_param`), per-view
  fingerprint, and join helpers; each under 15.

### 2. Fixed error messages (`analytics.py`, `reports.py`)

- A failed `dims=` block: `{"error": {"code": "dimension_failed", "message":
  "This breakdown could not be computed."}}`. The `swallowed(...)` call above
  it already logs type, message and traceback; unchanged.
- The all-failed 500 keeps `every dimension failed: <dims>`: the names are
  validated dimension names, never exception text.
- `reports.py` `_envelope`: log the exception with its traceback
  (`log.exception` or `swallowed(..., level=ERROR, exc_info=True)` with tag
  `ops.admin.reports.unreadable`) **then** raise
  `ApiError("report_unreadable", "The report could not be read.", 500) from
  exc`. The `ApiError` handler (`api_v1/__init__.py:223-227`) does not log,
  so without this line the failure would leave no server-side record.
- Tests assert the fixed message and that neither the exception class name
  nor its text appears in the body, for: one dim failing (others served),
  the shared trade load failing (every block, then the 500), and the
  reports 500; plus a log-record assertion for the reports failure.

### 3–4. Mark accessibility (`as-of-mark.ts`, `page.ts`)

- **Two sibling regions, never nested.** `.as-of` stays the reserved line
  and keeps its classes (`.as-of--failed` while failed) but is no longer a
  live region itself. Inside it, two siblings: a polite element
  (`aria-live="polite"`) that renders `as of HH:MM · updating` while
  updating and is empty otherwise, and an element with `role="alert"` that
  renders, only in the failed state, the glyph (aria-hidden), the words
  `as of HH:MM · refresh failed` (in `.as-of-text`) and Retry. Every
  selector the v249 check uses (`sb-as-of-mark .as-of`, `.as-of--failed`,
  `.as-of-text`, `.glyph`, `button.retry`) still resolves inside `.as-of`,
  whose box is still the reserved line; the existing unit assertion that
  `.as-of` is polite moves to the polite child. While failed the polite element is empty, so
  the failure is read once, as an alert. The visible text and layout are
  unchanged and the v249 three-width check's exact-copy assertions pass
  unedited.
- **A fresh alert per failure.** The alert element is created by an `@if`
  on the failed state, so fail → Retry (state goes to updating, the alert is
  destroyed) → fail again recreates it and it is announced again.
- **Focus after Retry.** On click, before `loader.retry()`, focus moves to
  the `<h1>` of the mark's own `sb-page` (`page.ts:45`), found by a query
  scoped to the mark host's closest `sb-page` — never a document-wide
  `.workspace h1`, which can hit another page during a route transition. It
  reuses `route-focus.ts`'s rule: set `tabindex="-1"` (programmatic focus,
  no tab stop) then `focus({ preventScroll: true })`; extract the shared
  step from `focusWorkspaceHeading` into a helper both call. No `<h1>` found
  (the mark outside `sb-page`, e.g. the gallery): do nothing, no throw.
- **Silence on success is intended.** After Retry, focus on the title reads
  the page name; a successful refresh then clears the line with no
  announcement (anti-goal 3: routine refreshes stay quiet); a repeated
  failure announces the new alert.
- Tests: updating renders no `[role=alert]` and failed renders exactly one,
  not inside any `[aria-live]`; fail → Retry → fail renders a new alert
  element; after Retry `h1.tabIndex === -1` and `h1.matches(':focus')`; a
  mark outside `sb-page` handles Retry without throwing and leaves focus.
- At 390 px the failed line (glyph, words, Retry) may wrap; it grows only
  inside the header and the content below must not move between states —
  the v249 check's reflow assertion covers it and must still pass.

### 5. Contrast (already covered: no change)

- Found while writing the plan: `frontend/src/app/ui/contrast.spec.ts`
  already requires >= 4.5:1 on `--surface` in Graphite and Navy for `--warn`
  (~line 100), `--accent` (~80) and `--text-muted` (~64), resolving tokens
  through `ui/testing/theme-tokens.ts`. The mark uses exactly these three
  tokens, so Goal 5 is already met and pinned: no new test, no new token.
  (Measured: `--warn` about 7:1 Graphite, 6.8:1 Navy.)

## Testing

For item 1, besides the single-`dim` mirrors below: a two-dim request where
one block hits and one misses (the miss reads direct, the hit is served);
`dims=a,b` vs `dims=b,a` give different ETags; one unreadable view gives no
ETag; a body with an error block carries no ETag and never 304s.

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

## Panel review

Spec review, 2026-12-07, on 3b035c80b. All findings applied above unless noted.

- senior-engineer 1 (BLOCKING): no home for the dims-to-views resolution, parser would be copied -- applied (`dims_param.py`, `_request_views`)
- senior-engineer 2 (BLOCKING): `read_direct` per-block behaviour and the mixed hit/miss case unspecified -- applied (request-wide idempotent flag; mixed test)
- senior-engineer 3 (BLOCKING): `dims=a,b` vs `b,a` ETag vs body order -- applied (the sorted pairs keep the value, so the ETags differ; pinned by test)
- senior-engineer 4: `etag_inputs` calls `live_view_fingerprint` directly, so "as today" was wrong -- applied (`fingerprint_or_none`, no tag on None; test)
- senior-engineer 5: the all-failed 500 text is safe -- applied (stated)
- senior-engineer 6: shared-load and partial failure cases -- applied (tests)
- senior-engineer 7: second failure must re-announce -- applied (`@if`, fail-Retry-fail test)
- senior-engineer 8: concrete focus assertions and the no-`<h1>` case -- applied
- senior-engineer 9: contrast test must not pass vacuously -- applied
- senior-engineer 10: split the resolver for complexity -- applied
- staff-engineer 1: a partly failed 200 would be tagged and 304 on Retry -- applied (no ETag on a body with an error block)
- staff-engineer 2: `fingerprints.combine` cannot join view fingerprints -- applied (`+` join)
- staff-engineer 3: `:163` is `META_ROUTES` only -- applied
- staff-engineer 4: one shared non-raising parser -- applied (`dims_param.py`)
- staff-engineer 5: reports failure is not logged today -- applied (mandatory log + test; Why corrected)
- staff-engineer 6: blast radius and rollback -- applied
- ux-designer 1: alert nested in a polite region -- applied (siblings)
- ux-designer 2: pin the alert text -- applied
- ux-designer 3: `--warn` already ~7:1, fallback likely dead -- applied (stated; resolved-token test)
- ux-designer 4: also check Retry and muted text -- applied
- ux-designer 5: reuse `route-focus.ts`, scoped query -- applied
- ux-designer 6: silence on success -- applied (stated as intended)
- ux-designer 7: 390 px wrap must not shift content -- applied (v249 reflow assertion)
- plan brief (2026-12-07): contrast already pinned by `contrast.spec.ts` -- § 5 reduced to no change; `.as-of` keeps the v249 check's selectors; the partial-failure mark rides a response header so a flight follower is not tagged; item-1 tests mirror `tests/admin_perf/test_prebuilt_etag.py`

## Results

Implemented and merged 2026-12-08 (merge 8521b5a4f). Tasks V269-1..7 passed their reviews.

- `v249-as-of-mark-check.mjs` on a local instance: 27/27 at 390/768/1440, script unedited.
- `layout-audit.mjs`: 0 findings at 390/768/1440, run one width at a time. Earlier runs under CPU load timed out; one 390 run flagged an 11 px `vcenter` on `th.pin "Giveback (any ending)"` at `/insights/analytics?tab=partials` (not touched by this plan, seen once, unexplained).
- About 79 hint controls timed out on open/tap in the passing 390 audit, so they went unprobed.
- Neither browser script clicks Retry; the alert and focus behaviour rest on `as-of-mark.spec.ts` and `page.spec.ts`.
- Close-out panel (ux-designer, staff-engineer, senior-engineer): 0 blocking; advisories applied in c1ba7018b and 3ef11627b.
