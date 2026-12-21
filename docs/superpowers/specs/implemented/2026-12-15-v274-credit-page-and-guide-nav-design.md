# v274 — Credit page and Guide in the navigation

**Version:** ui 1.61.0 · bot 2.24.2
**Bump:** ui minor · bot minor — ui: Guide becomes its own rail destination and a new Credit page (author info, contact, CV) is reachable in-app and logged out. bot: the admin API gains two public read endpoints, two admin write endpoints and two tables (one Alembic revision); no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted or traded changes; it buys a site that presents its author to a visitor (the v272 interviewer audience), nothing on `ExpR`
**Screen:** exempt (integrity)
**Panel:** ux-designer, staff-engineer
**Status:** spec written 2026-12-15 on Opus; design approved section by section in the brainstorm; panel applied 2026-12-15 (see `## Panel review`). Two plans: **Plan A (Guide to the nav)** reuses v274 and ships independently; **Plan B (Credit page)** takes the next free number at its own creation (a spec with two plans, `document-conventions.md`) and is sequenced after v272 (security hardening) is merged, because it depends on v272's headers, body-size limit, request budget and database roles.

## Why

1. **Guide is buried.** The guidebook (v236, spec v215) is the fourth tab inside Insights
   (`frontend/src/app/shell/nav.ts`, `/insights/guide`). It is the page a new viewer most needs and
   the one they are least likely to find. The partner wants it on the navigation bar.
2. **The site has no author page.** bomeo-capital.com is shown to outsiders (v272 names a job
   interviewer). The partner wants a Credit page with their information, contact details and a
   downloadable CV, visible **both logged out (public) and in-app**, editable by the admin without a
   deploy.

## Decisions taken in the brainstorm (2026-12-15)

| Question | Decision |
|---|---|
| Who sees Credit | Both: a public view with no login, and an in-app page in the shell |
| How content is maintained | Editable in-app by the admin, stored in Postgres |
| CV | The admin uploads one PDF that replaces the previous one; everyone can view and download it |
| Contact fields | Email, phone and social links (each optional, hidden when empty) |
| Nav placement | Guide a main-rail destination after Insights; Credit at the rail's foot, visible to everyone |
| Approach | One Angular page component, rendered in the shell when signed in and in a public layout when not; Postgres storage (A; a Flask-rendered public page and a Docker-volume CV were rejected) |
| Sequencing | Credit adapts to v272 and ships after it; Guide-to-nav ships now |

## Widths and the layout gate (both parts)

Breakpoints are `frontend/src/app/ui/breakpoints.ts`: `sm` 640, `md` 1024, `lg` 1440. Every changed
or new screen is checked with `node frontend/scripts/layout-audit.mjs` at **390, 768 and 1440**, plus
the **1023 / 1024** rail transition (`ui-design.md`); "no sideways scroll" is judged at those widths.
The audited screens are named in each part.

## Part A — Guide in the navigation

**A1. Nav model.** `NAV_ENTRIES` gains `{ path: '/guide', label: 'Guide', icon: <guide icon> }` directly
after Insights; Insights' `sections` drop the Guide entry and keep Analytics, Research, Reports. The
icon is an existing book-like icon from `frontend/src/app/ui/icon*`; if none exists, the plan adds
one in the icon set's own style. Any destination-label override for Insights in `nav.ts` that
mentioned Guide is updated. The active-rail highlight covers every `/guide/**` chapter URL.

**A2. Routes, client and server.**
- Client: the lazy guide parent moves from `insights/guide` to `guide` (same `authGuard`, same
  `guideRoutes` children, title `Guide`). Redirects keep every old link working: `insights/guide` →
  `guide` and `insights/guide/**` → the same tail under `guide/` (a redirect function, so a chapter
  and anchor survive). The redirects sit above the `**` catch-all.
- Server: `guide` joins `WORKSPACES` in `swingbot/admin/spa.py` (`spa.py:53-55` warns that a route
  missing there 404s on reload or bookmark) and `SPA_WORKSPACES` in
  `tests/admin/access_expectations.py`, so a cold load of `/guide/...` reaches Angular.

**A3. Internal links.** Every in-repo reference to `/insights/guide` moves to `/guide`: the
`docs/guide/*.md` chapters (cross-links), `guide-link.ts`, `guide-markdown.ts`, `guide.ts`,
`pipeline-diagram.ts`, `guide.store.ts`, `session.store.ts`, `breadcrumb.ts`, the palette items,
and the tooling the brief found: `frontend/scripts/layout-audit-lib.mjs` (ROUTES) and its test,
`scripts/dev/guide_layout_check.py` and its test, `scripts/dev/ui_screenshot_plan.json`, and the
link regex in `tests/admin/test_guide_chapter_text.py` (left alone, the dead-link check would pass
vacuously).
After the change `git grep -n "insights/guide"` returns only the redirect lines and their tests.

**A4. Phone: tab bar, More sheet, customise list.**
- The default phone tab bar is unchanged; Guide reaches phones through More.
- More sheet order follows `NAV_ENTRIES`: destinations not on the bar in rail order (Guide after
  Insights), then foot entries (Credit, then System for the admin). The phone has no "foot"; foot
  entries are simply last.
- The tab-bar customise list (`tab-bar-editor.ts`) offers Guide (and, after Plan B, Credit) like any
  other destination.
- Stored preferences: **no migration** (corrected at brief time, 2026-12-15). `tab-bar-prefs.ts`
  stores destination paths only and documents that reads never rewrite storage; `/insights/guide`
  was never a destination, so it was never a valid stored value and is already dropped on read.
  A test pins that `/guide` can now be chosen and survives a round-trip.

**A5. Tests (same work).** Update `nav.spec.ts`, `app.routes.spec.ts` (new path, both redirects,
chapter tail preserved), `breadcrumb.spec.ts`, `section-tabs.spec.ts` (Insights renders exactly
Analytics, Research, Reports; `/guide/**` shows no Insights tab strip), `more-sheet.spec.ts` (order
above), `tab-bar-editor.spec.ts`, `palette-items.spec.ts`, the guide specs that assert URLs,
`session.store.spec.ts`, a `tab-bar-prefs` case that `/guide` round-trips, and the server's SPA workspace contract
(`tests/admin/test_access_contract.py`). Layout audit: the rail with Guide at 1023/1024 and 1440, the
More sheet at 390, the Insights tab strip at 390 and 768, a guide chapter at all three widths.

**A6. Guide chapter.** The guide chapter that explains navigation (if any names Insights → Guide)
is updated and its `reviewed_for` bumped; otherwise the close-out records
`guide: no reader-visible change` per `/close-out` Step 5b.

## Part B — Credit page

### B1. Where the public view lives (the `App` seam)

The anonymous gate is in `App` (`frontend/src/app/app.ts`), not the shell or `authGuard`: with no
session `App` renders `<sb-login />` on every URL and mounts neither shell nor router outlet, and the
SPA has no login route. Plan B therefore changes `App`'s branch:

| Session | URL path is `/credit` | Renders |
|---|---|---|
| authenticated | any | `<sb-shell />` (Credit is a normal routed page inside it) |
| resolving | any | nothing (unchanged) |
| anonymous | yes, and the visitor has not pressed Sign in | `<sb-public-credit />`: a bare layout (site name, **Sign in** button) wrapping the same `CreditPage` component |
| anonymous | otherwise | `<sb-login />` (unchanged) |

- **Sign in** records `/credit` as the SR58 redirect (`SessionStore.takeRedirect`'s counterpart)
  and switches `App` to `<sb-login />`; after login the existing SR58 effect lands the user back on
  `/credit` inside the shell. The login view gains an "About the author" link that does the reverse
  (clears the redirect, shows the public view at `/credit`).
- **A signed-in user opening `/credit` in a new tab** has a cookie, resolves authenticated, and gets
  the shell; nothing special.
- **A session expiring while on `/credit`:** the store's existing 401 handling flips the session to
  anonymous; on `/credit` that shows the public view (same content, chrome gone), elsewhere the
  login view as today. No extra prompt.
- The public layout mounts none of the shell's live parts (tape, live dock, banners, chips, toasts,
  scan progress, palette), so no authenticated poll or SSE stream ever fires for an anonymous visitor.
- Server: `credit` joins `WORKSPACES` in `swingbot/admin/spa.py` and `SPA_WORKSPACES` in
  `tests/admin/access_expectations.py`, so a cold load of bomeo-capital.com/credit (the link an
  interviewer is sent) serves the SPA instead of a Flask 404.
- Rail: `{ path: '/credit', label: 'Credit', icon: <person icon>, foot: true }` placed **before**
  System (no `adminOnly`): a viewer's foot shows Credit; the admin's shows Credit then System.

### B2. Page layout

- **Below `md` (< 1024): one column;** identity, contact, CV in that order. **From `md`: two
  columns** — identity and contact on the left, CV on the right.
- **Identity card:** name (heading), headline, optional location, bio (plain text, line breaks kept
  via `white-space: pre-line`).
- **Contact card:** email as `mailto:`, phone as `tel:`, then links (label + URL) opened in a new tab
  with `rel="noopener noreferrer"` and "(opens in new tab)" visually hidden text. Empty fields are
  hidden; an entirely empty card is hidden.
- **CV card:**
  - From `sm` (≥ 640, so tablet at 768 included): an inline preview `<iframe title="CV preview">` of
    `/api/v1/credit/cv`, `width: 100%; max-width: 100%`, height `clamp(480px, 75vh, 1000px)`, inside
    its column — never wider than the card. Below the iframe sit the actions.
  - Below `sm` (phone): no iframe (mobile PDF embedding is unreliable and traps scrolling); actions
    only.
  - Actions are real links: **Download CV** `<a href="/api/v1/credit/cv?download=1" download>` and
    **Open in new tab** `<a target="_blank" rel="noopener">` with the same visually hidden suffix.
  - "Updated <date>" in the admin's existing date format (the shared date pipe).
  - No CV: "No CV uploaded yet" (the admin sees the upload control instead).
- **States, both layouts:** a skeleton while `GET /api/v1/credit` loads; on a network or server
  error, "Couldn't load this page" with a **Retry** button; on 429 (v272's anonymous budget), "Too
  many requests — try again in a minute" with Retry. **Empty profile:** public and viewer see "This
  page has not been filled in yet" (the public layout's Sign in stays the one next step); the admin
  sees an **Add your details** call to action that opens the edit form.
- Touch targets ≥ 44 px; long emails and URLs wrap (`overflow-wrap: anywhere`); no sideways scroll
  at any audited width.

### B3. Admin editing

- The admin sees **Edit** on the identity/contact area. The cards switch to a form: name, headline,
  location, bio, email, phone, up to 8 link rows with add/remove. **Save** and **Cancel**; Save
  disabled while saving; a success toast; the server's error shown inline per field with
  `aria-describedby` tying message to input; nothing typed is lost on failure.
- **Phone:** link rows stack (label above URL); inputs and buttons full-width, ≥ 44 px; the
  Save/Cancel bar is in the page flow at the form's end (not a fixed footer the on-screen keyboard
  covers).
- **Focus:** Edit moves focus to the first field; Save (success) and Cancel return it to the Edit
  button; a failed Save moves it to the first invalid field.
- **CV upload:** **Upload new CV** opens a file picker limited to `application/pdf`; the client
  checks type and size before sending; an inline confirmation (not a browser `confirm()`) says it
  replaces the current file; a progress bar; on success the "Updated" date changes, focus returns
  to the Upload button, and the preview reloads (phone: the actions simply point at the new file).
- Viewers and the public never see Edit or Upload; the server refuses their writes regardless.

### B4. Data (one Alembic revision, `schema-evolution.md`)

- `credit_profile` — a single row (`id smallint primary key check (id = 1)`): `name text`,
  `headline text`, `location text`, `bio text` (≤ 2000 chars), `email text`, `phone text`,
  `links jsonb not null default '[]'` (≤ 8 items of `{label, url}`), `updated_at timestamptz`.
- `credit_cv` — a single row (`id = 1`): `content bytea not null`, `size_bytes int not null`,
  `sha256 text not null`, `uploaded_at timestamptz not null`. The client's filename is not stored;
  the file is always served as `CV.pdf`.
- **Grants (v272 A3):** the revision grants `SELECT, INSERT, UPDATE, DELETE` on both tables to
  `swingbot_admin`, each guarded by the role's existence (as v272's own revisions do), so it works
  on a database with or without v272's roles. The bot and refresher roles get nothing.
- Both tables start empty; an empty table is a measured answer ("not filled in"), rendered as the
  empty states above, never an error.
- **Store:** `swingbot/admin/credit_store.py`, beside the precedent for an admin-only Postgres store
  (`swingbot/admin/principals.py`) — not `swingbot/core`, which the bot and refresher load.
  `get_profile`, `save_profile`, `get_cv_meta`, `get_cv`, `put_cv`; upsert on `id = 1`. CV bytes
  live in Postgres so PITR backups cover them; no volume, no VM change.

### B5. API (`swingbot/admin/api_v1/credit.py`)

| Method, path | Who | Behaviour |
|---|---|---|
| `GET /api/v1/credit` | **public** | Profile plus CV metadata `{has_cv, uploaded_at, size_bytes}`; never the bytes. Empty profile → all fields null, `links: []`. |
| `GET /api/v1/credit/cv` | **public** | `application/pdf`, `Content-Disposition: inline; filename="CV.pdf"` (`attachment` with `?download=1`), `ETag` = sha256. The view reads `get_cv_meta()` first and answers 304 on a matching `If-None-Match` **without loading the bytes**. No CV → 404 JSON error. |
| `PUT /api/v1/credit` | admin | Full replacement of the profile from JSON. Unknown keys → 400. Validation: lengths capped; email a sane `local@domain`; phone digits, spaces, `+()-` only, ≤ 32 chars; each link label ≤ 40 chars and URL `https://` only, ≤ 300 chars; ≤ 8 links. Error body names the field. |
| `POST /api/v1/credit/cv` | admin | Multipart, one field `file`. 400 unless the body starts with `%PDF-`, is non-empty and is within the file cap (B6); the declared content type is not trusted. Returns the new metadata. |

**Separate views per method.** The public GETs and the admin writes are **different view functions**
(never one view with `methods=["GET","PUT"]`): the GETs carry no `require_auth`, the writes carry
`@require_auth` plus the admin check. `check_access` already lets a principal-less request through
to the view (`swingbot/admin/access.py:69`), so the public reads need no change there.

**Public surface: a method-aware allow-list** (corrected at brief time). `access.EXEMPT_PATHS`
ignores the method, so putting the two paths there would let a viewer `PUT` the profile, and adding
them to `_PUBLIC` alone fails `test_check_access_agrees_with_the_table`. `access.py` therefore gains a
`PUBLIC_READS` set (path, `GET`/`HEAD` only) that `check_access` honours for any principal, and the
two rows join `_PUBLIC` with the contract test taught the method. Anonymous refusal of every other
route is asserted by the per-route 401 tests, not by the contract test; Plan B adds 401/403 tests
for both credit writes.

### B6. Fitting v272 (security hardening)

v272 is specified but not implemented; Plan B is sequenced after it and adopts its rules:

- **Size.** v272 sets `MAX_CONTENT_LENGTH` to 2 MB for the whole request body (multipart boundary
  and headers included; 413 as JSON). The **CV file cap is 1.9 MiB**, leaving ~100 KiB for the
  multipart envelope, so a borderline file reaches the view's own message ("CV must be a PDF of at
  most 1.9 MB") rather than the generic 413. The client checks the same 1.9 MiB.
- **Framing.** v272 sends `X-Frame-Options: DENY` and CSP `frame-ancestors 'none'` everywhere; DENY
  also blocks a same-origin frame. On `GET /api/v1/credit/cv` **only**, the response replaces the
  global CSP with one that allows the browser's PDF viewer — `frame-ancestors 'self'` plus no
  `object-src` restriction — and sends `X-Frame-Options: SAMEORIGIN`. (`default-src 'self'` already
  covers `frame-src` on the page, so the SPA's CSP needs no change.) Tests assert the exception
  applies to that path alone **and** a Playwright check confirms the preview actually renders in
  Chromium with v272's full header set live.
- **Caching.** The CV response sends `Cache-Control: private, no-cache` (overriding v272's `no-store`
  on this path only) with the ETag, so a repeat view costs a 304 and a metadata read, not up to
  1.9 MiB of `bytea` through the admin's one worker (`deploy/gunicorn.conf.py`). Other `/api/`
  responses keep `no-store`.
- **Request budget.** v272 A5's anonymous per-IP budget covers both public GETs; no second limiter.
- **Audit.** The two admin writes emit v272's security-event log entries (`credit_profile_saved`,
  `credit_cv_uploaded`) with the principal and size, never the content.
- **Other headers.** The CV response keeps `X-Content-Type-Options: nosniff`. Profile text is
  rendered only through Angular interpolation, never `innerHTML`; link `href`s are bound only after
  the server's `https://` check and re-checked in the component.
- **If v272 is reordered behind this plan,** Plan B's first task adds `MAX_CONTENT_LENGTH` = 2 MB
  and the CV path's headers itself. That limit is app-wide: today it also caps the only other upload,
  the `.env` import (`swingbot/admin/api_v1/system.py:300-318`), which is far smaller. **Owner:**
  v272 takes the limit over when it lands and Plan B's copy is deleted in that same v272 task; the
  plan records which happened.

### B7. Tests (same work)

- **Store** (`tests/db/`, after `/replicate-prod-db`, shared `swing-db`): empty reads, upsert twice
  keeps one row, CV replace updates sha and time, `links` round-trip.
- **Alembic:** upgrade and downgrade of the revision; the grants exist when `swingbot_admin` exists
  and the revision still applies when it does not.
- **API:** anonymous GETs 200 (404 for a missing CV); `?download=1` sets `attachment`; 304 on a
  matching `If-None-Match` without reading the bytes; anonymous and viewer writes 401/403; non-PDF,
  empty and over-cap uploads 400, an over-body upload 413; bad email, phone, non-https URL, 9 links,
  unknown key → 400 naming the field; the access contract with the two new `_PUBLIC` rows; the SPA
  workspace contract with `credit`; frame and cache headers on the CV path only.
- **Frontend:** `App`'s four-way branch (table in B1), Sign in → login → back to `/credit` in the
  shell, the login view's "About the author" link, session expiry on `/credit`; the public layout
  mounts none of the live shell components and issues no request besides `GET /api/v1/credit` (and
  the CV); rail foot order for viewer and admin; More sheet and customise list include Credit;
  loading, error, 429 and empty states; edit → save, cancel restores, server error inline with focus
  rules; upload type/size refusal client-side, progress, success; no iframe below `sm`; iframe
  `title` and link labels.
- **Layout audit** at 390, 768, 1440 and 1023/1024: `/credit` logged out, as viewer, as admin (view
  and edit form); plus the Playwright PDF-render check (B6). New test directories join exactly one
  suite in `tests/suites.toml`.

### B8. Rollout and rollback

- Deploy runs the Alembic revision through the normal path. Nothing on the VM changes by hand; no
  `.env` key is added.
- After deploy the partner fills the profile and uploads the CV from the admin account; the
  close-out checks `/credit` logged out at the three widths.
- **Rollback.** An image built before Plan B does not know the revision, so `deploy.sh` aborts
  before `up` (`docs/deploy/DEPLOY_HETZNER.md`, the "Rolling back past vN" paragraphs). Rolling back
  therefore means: first `pg_dump -t credit_profile -t credit_cv` to a file on the VM (the downgrade
  drops the partner's CV bytes and profile), then downgrade the revision **from the new image**,
  then deploy the old image. Plan B adds this as a "Rolling back past <B's number>" paragraph to
  `DEPLOY_HETZNER.md`, with the restore command (`pg_restore --data-only`) for a later re-upgrade.

## Brief-time corrections (2026-12-15, Plan B brief)

The code contradicts these points of B1-B8; where they disagree, this section wins.

- **Schema contract (B4).** Every table in `METADATA` carries `doc JSONB` and `updated_at`, each
  promoted column has a `PROMOTED` entry and a `PROMOTION_REASONS` line, and the revision matches
  `schema.py`. `credit_profile` and `credit_cv` follow that shape: `doc` holds the profile fields,
  and columns are promoted only with a stated reason (`credit_cv.content`/`sha256`/`size_bytes` for
  serving without parsing `doc`). Both tables gain `updated_at`.
- **Store location (B4).** `principals.py` delegates to `swingbot/core/db/repositories/admin_users.py`;
  the real precedents are the `Repository` subclasses there (`admin_users.py`, `admin_snapshots.py`).
  The credit store is `swingbot/core/db/repositories/credit.py`, a `Repository` subclass. That package
  already holds admin-only repositories, so the bot/refresher seam is unchanged.
- **Admin gate (B5).** There is no admin decorator: writes carry `@require_auth`, and the viewer's
  403 comes from `access.check_access` through `api_v1/access_hook.py:enforce_access`.
- **Rollback (B8).** The revision is `create_table` only, so `rollback_migrations.py:scan_upgrade`
  classifies it safe and it declares **no** `ROLLBACK_SAFE` (nothing to override): the code-only
  `/rollback` crosses it and leaves both tables in place for older code to ignore. Only a manual
  `alembic downgrade` drops the partner's profile and CV, so that path takes the pg_dump in B8 first.
- **Routing (B1).** Every route today is `canMatch: [authGuard]`; `/credit` is the first unguarded
  route, and the specs that assume "every route is guarded" are rewritten to name it as the one
  exception. There is no `app.spec.ts` or login spec; Plan B creates both. `SessionStore` gains the
  redirect setter B1 uses.
- **Shared UI gaps.** No Angular date pipe exists: use `date()`/`dateTime()` from `ui/format.ts`.
  `ToastService` hosts only inside the shell (fine: edits happen in the shell). The rail foot
  assumed System was its only entry (a viewer's foot is empty today) and is generalised. Plan B adds
  upload progress to `api-client.ts`, an error/`aria-describedby` input and a textarea to the form
  controls, a logged-out and viewer mode to the layout audit, and the Playwright PDF-render script.
- **v272 names.** `EVENT_KINDS` gains `credit_profile_saved` and `credit_cv_uploaded`; the grants use
  v272's `grants.py` (`WRITERS`, `grant_if_role`). Every v272 name is unimplemented today; Plan B
  starts only once v272 has merged, and its first task verifies they exist.

## Not in this spec

- Version history or rollback of earlier CVs (one current file only).
- A contact form or any visitor-to-partner messaging.
- Visitors uploading files.
- A photo/avatar upload (can follow as its own spec, reusing B4/B5's upload path).
- Making any other page public.

## Parallelisation

- **Plan A** and **Plan B** are independent in code paths except `nav.ts`, `nav.spec.ts`,
  `app.routes*.ts`, `spa.py` and `access_expectations.py`; Plan B is written against Plan A's
  result, so **A merges first** (B's rail entry, route and workspace sit beside A's).
- **Plan B waits for v272** (B6): its headers, body limit, request budget and roles are what B
  adapts to.
- Inside Plan B: schema + store → API → frontend is a chain (each consumes the previous one's
  interface). The `App`-branch/public-layout work and the admin-edit work can run in parallel once
  the API is merged; the rollback paragraph can be written at any point.

## Panel review

ux-designer:
1. BLOCKING — audit widths unnamed (390/768/1440, 1023/1024) and the logged-out layout not audited -- applied (new "Widths and the layout gate" section; A5 and B7 name the audited screens).
2. BLOCKING — the column switch and the iframe's behaviour at 768/1023 were undefined, so it could overflow -- applied (B2: one column below `md`, two from `md`; iframe from `sm` at `width:100%`, clamped height; none on phone).
3. ADVISORY — More sheet order, customise list and phone presentation of foot entries -- applied (A4).
4. ADVISORY — Sign-in return path, new-tab and session-expiry behaviour -- applied (B1 table and bullets).
5. ADVISORY — loading, error, 429 and empty-state next steps -- applied (B2 States).
6. ADVISORY — phone form layout, keyboard-safe actions, focus order, `aria-describedby` -- applied (B3).
7. ADVISORY — iframe `title`, real links, new-tab label, date format -- applied (B2 CV card).
8. ADVISORY — Insights tab strip at 390 and `/guide/**` highlight -- applied (A1, A5).

staff-engineer:
1. BLOCKING — no rollback step for the revision that drops the uploaded CV -- applied (B8 Rollback; Plan B writes the DEPLOY_HETZNER paragraph).
2. ADVISORY — the anonymous gate is in `App` (`app.ts:34-40`), not the shell, and there is no login route -- applied (B1 rewritten around `App`'s branch and the SR58 redirect).
3. ADVISORY — `spa.py` `WORKSPACES` lacks `guide`/`credit`, so cold loads 404 -- applied (A2, B1, plus `SPA_WORKSPACES`).
4. ADVISORY — `check_access` already passes anonymous callers through; a combined GET/PUT view would open PUT; reuse `_PUBLIC` -- applied (B5: separate views, `_PUBLIC` rows, no second allow-list).
5. ADVISORY — v272 A3 least-privilege roles need grants in the revision -- applied (B4 Grants, B7 Alembic test).
6. ADVISORY — `no-store` makes the ETag useless and re-reads bytea every view -- applied (B5/B6: `private, no-cache`, metadata-first 304).
7. ADVISORY — a 2 MB file plus the multipart envelope hits the generic 413 -- applied (file cap 1.9 MiB under the 2 MB body cap).
8. ADVISORY — store package unnamed; `swingbot/core` would be the wrong place -- applied (`swingbot/admin/credit_store.py`).
9. ADVISORY — `frame-src` redundant; the global CSP may stop the PDF viewer -- applied (CV path carries its own CSP; Playwright render check).
10. ADVISORY — the fallback global limit needs a named owner and blast radius -- applied (B6 last bullet).

## Results (Plan B, v275)

- Released as ui 1.63.0 · bot 2.25.0 on 2026-12-21; revision `v275_001` live on production (CI run 50777291637 green through deploy; the first push's run was red on v267 close-out tests and v275 guard specs, none of it deployed, fixed in the next push).
- Local layout audit (V275-20): admin 390/768/1440 and 1023/1024 exit 0; viewer exit 0; logged out exit 0; PDF-render check PASS headless. The edit-form width fix (panel advisory) was confirmed by shots at 390/768/1440 (`page-scroll-x: 0`); the admin audit re-run after it was cut short by system memory pressure, not by a finding.
- Production (V275-21): `credit_pdf_check.py` logged out exit 0; `layout-audit --session anonymous` at 390/768/1440 exit 0 (0 unallowed); profile filled by the partner on 2026-12-21, CV uploaded on the second attempt the same day (first upload left `has_cv` false; cause not found).
- Found by looking, not by the audit: the Angular service worker answered `/api/v1/credit/cv` navigations with `index.html`, so the CV preview showed the Dashboard for any browser with the worker installed; fixed by `!/api/**` in `ngsw-config.json` (`f667bb767`). Layout audits do not see frame contents.
- Panel (ux-designer, staff-engineer): no BLOCKING. Advisories fixed: edit-form fields full width on phone, link-row and CV-confirmation focus, HEAD on the CV answered from metadata, rollback-past-v267 sentence. Carried to v272/v273: their Alembic revisions restack on `v275_001`; the public CV download has no rate limit until v272 (V272-6); `Server-Timing` on public reads (v272 header work).
- Deferred minors from task reviews were all closed in the fix wave (`\x00` refusal, alt-click test, profile-menu per session, link Remove while saving).
