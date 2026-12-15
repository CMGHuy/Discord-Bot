# v274 — Credit page and Guide in the navigation

**Version:** ui 1.61.0 · bot 2.24.2
**Bump:** ui minor · bot minor — ui: Guide becomes its own rail destination and a new Credit page (author info, contact, CV) is reachable in-app and logged out. bot: the admin API gains two public read endpoints, two admin write endpoints and two tables (one Alembic revision); no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted or traded changes; it buys a site that presents its author to a visitor (the v272 interviewer audience), nothing on `ExpR`
**Screen:** exempt (integrity)
**Panel:** ux-designer, staff-engineer
**Status:** spec written 2026-12-15 on Opus; design approved section by section in the brainstorm. Two plans: **Plan A (Guide to the nav)** reuses v274 and ships independently; **Plan B (Credit page)** takes the next free number at its own creation (a spec with two plans, `document-conventions.md`) and is sequenced after v272 (security hardening) is merged, because it depends on v272's headers, body-size limit and request budget.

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
| Approach | One Angular page on an unguarded route, Postgres storage (A; Flask-rendered public page and a Docker-volume CV were rejected) |
| Sequencing | Credit adapts to v272 and ships after it; Guide-to-nav ships now |

## Part A — Guide in the navigation

**A1. Nav model.** `NAV_ENTRIES` gains `{ path: '/guide', label: 'Guide', icon: <guide icon> }` directly
after Insights; Insights' `sections` drop the Guide entry and keep Analytics, Research, Reports. The
icon is an existing book-like icon from `frontend/src/app/ui/icon*`; if none exists, the plan adds
one in the icon set's own style. Any destination-label override for Insights in `nav.ts` that
mentioned Guide is updated.

**A2. Routes.** The lazy guide parent moves from `insights/guide` to `guide` (same `authGuard`, same
`guideRoutes` children, title `Guide`). Redirects keep every old link working:
`insights/guide` → `guide` and `insights/guide/**` → the same tail under `guide/` (a redirect
function, so a chapter and anchor survive). The redirects sit above the `**` catch-all.

**A3. Internal links.** Every in-repo reference to `/insights/guide` moves to `/guide`: the
`docs/guide/*.md` chapters (cross-links), `guide-link.ts`, `guide-markdown.ts`, `guide.ts`,
`pipeline-diagram.ts`, `guide.store.ts`, `session.store.ts`, `breadcrumb.ts` and the palette items.
After the change `git grep -n "insights/guide"` returns only the redirect lines and their tests.

**A4. Phone tab-bar preferences.** `tab-bar-prefs.ts` stores the user's tab bar per browser in
`localStorage['ui.tabbar']`. A stored entry of `/insights/guide` (or anything under it) is rewritten
to `/guide` when read, and the rewritten value is saved back, so no customised bar loses its Guide tab or
shows a dead one. The default phone tab bar is unchanged; Guide reaches phones through More.

**A5. Tests (same work).** Update `nav.spec.ts`, `app.routes.spec.ts` (new path, both redirects,
chapter tail preserved), `breadcrumb.spec.ts`, `section-tabs.spec.ts`, `more-sheet.spec.ts`,
`palette-items.spec.ts`, the guide specs that assert URLs, `session.store.spec.ts`, and add
`tab-bar-prefs` cases for the migration (old value, old value with chapter tail, unrelated value
untouched, corrupt storage untouched). Checked at phone, tablet and desktop widths (`ui-design.md`).

**A6. Guide chapter.** The guide chapter that explains navigation (if any names Insights → Guide)
is updated and its `reviewed_for` bumped; otherwise the close-out records
`guide: no reader-visible change` per `/close-out` Step 5b.

## Part B — Credit page

### B1. Route and layouts

- `/credit` is the only SPA route besides login **without `authGuard`**. Title `Credit`.
- **Logged in:** the page renders inside the normal shell; rail entry `{ path: '/credit', label:
  'Credit', icon: <person icon>, foot: true }` placed **before** System (no `adminOnly`), so a
  viewer's foot shows Credit, the admin's shows Credit then System.
- **Logged out:** the shell sees no principal on `/credit` and renders a **bare public layout**: a
  header with the site name and a "Sign in" link to the login route, then the page. None of the
  shell's live parts mount — tape, live dock, banners, chips, toasts, scan progress, command palette,
  attention toasts — so no authenticated poll or SSE stream ever fires for an anonymous visitor.
  Any other route still redirects an anonymous visitor to login as today.
- The login page gains a small "About the author" link to `/credit`.

### B2. Page layout (phone, tablet, desktop together)

One column on phone; two columns from the tablet breakpoint (`ui-design.md`).

- **Identity card:** name (heading), headline, optional location, bio (plain text, line breaks
  kept via `white-space: pre-line`).
- **Contact card:** email as `mailto:`, phone as `tel:`, then links (label + URL) opened in a new tab
  with `rel="noopener noreferrer"`. Empty fields are hidden; an entirely empty card is hidden.
- **CV card:**
  - Tablet and desktop: an inline preview, an `<iframe>` of `/api/v1/credit/cv` with a fixed
    aspect, plus **Download CV** and **Open in new tab** buttons.
  - Phone: no iframe (mobile PDF embedding is unreliable); the two buttons only.
  - Shows "Updated <date>" from the upload time.
  - With no CV: "No CV uploaded yet" (the admin sees an upload prompt instead).
- **First visit, empty profile:** the public and viewer page shows one neutral empty state ("This
  page has not been filled in yet"); the admin sees the Edit form's call to action.
- Touch targets ≥ 44 px; long emails and URLs wrap (`overflow-wrap: anywhere`); nothing scrolls
  sideways at 360 px.

### B3. Admin editing

- The admin sees **Edit** on the identity/contact area: the cards switch to a form (name, headline,
  location, bio, email, phone, up to 8 link rows with add/remove), **Save** and **Cancel**, a
  per-field validation message mirrored from the server's, a disabled Save while saving, a success
  toast, and the server's error shown inline on failure (nothing is lost from the form).
- The CV card has **Upload new CV**: a file picker limited to `application/pdf`, a client-side
  check of type and size before sending, a confirmation that it replaces the current file (inline,
  not a browser `confirm()`), upload progress, then the new "Updated" date.
- Viewers and the public never see Edit or Upload; the server refuses their writes regardless.

### B4. Data (one Alembic revision, `schema-evolution.md`)

- `credit_profile` — a single row (`id smallint primary key check (id = 1)`): `name text`,
  `headline text`, `location text`, `bio text` (≤ 2000 chars), `email text`, `phone text`,
  `links jsonb not null default '[]'` (≤ 8 items of `{label, url}`), `updated_at timestamptz`.
- `credit_cv` — a single row (`id = 1`): `content bytea not null`, `size_bytes int not null`,
  `sha256 text not null`, `uploaded_at timestamptz not null`. The client's filename is not stored;
  the file is always served as `CV.pdf`.
- Both tables start empty; an empty table is a measured answer ("not filled in"), rendered as the
  empty states above, never an error.
- A store module in the package that owns admin-only stores (the plan names it after checking the
  `swingbot/core` map in `architecture.md`): `get_profile`, `save_profile`, `get_cv_meta`,
  `get_cv`, `put_cv`. Postgres-only, upsert on `id = 1`. CV bytes live in Postgres so PITR backups
  cover them; there is no new volume and no VM change.

### B5. API (`swingbot/admin/api_v1/credit.py`)

| Method, path | Who | Behaviour |
|---|---|---|
| `GET /api/v1/credit` | **public** | Profile plus CV metadata `{has_cv, uploaded_at, size_bytes}`; never the bytes. Empty profile → all fields null, `links: []`. |
| `GET /api/v1/credit/cv` | **public** | `application/pdf`, `Content-Disposition: inline; filename="CV.pdf"` (`attachment` with `?download=1`), `ETag` = sha256, honours `If-None-Match` (304). No CV → 404 JSON error. |
| `PUT /api/v1/credit` | admin | Full replacement of the profile from JSON. Unknown keys → 400. Validation: lengths capped; email a sane `local@domain`; phone digits, spaces, `+()-` only, ≤ 32 chars; each link label ≤ 40 chars and URL `https://` only, ≤ 300 chars; ≤ 8 links. Error body names the field. |
| `POST /api/v1/credit/cv` | admin | Multipart, one field `file`. Refused with 400 unless the body starts with `%PDF-`, is non-empty, and fits the size cap (below); the declared content type is not trusted. Returns the new metadata. |

**Public access is an explicit allow-list.** The two GETs carry no `require_auth`; the access check
(`swingbot/admin/access.py`, `check_access`) gets a `PUBLIC_READ_PATHS` set holding exactly those
two paths for `GET`/`HEAD` with no principal. A test enumerates every `/api/v1` rule in the Flask
URL map and asserts each one except those two returns 401 for an anonymous request, so a future
route cannot become public by accident.

### B6. Fitting v272 (security hardening)

v272 is specified but not implemented; Plan B is sequenced after it and adopts its rules:

- **Size cap 2 MB.** v272 sets `MAX_CONTENT_LENGTH` to 2 MB globally (413 as JSON). The CV cap is
  therefore 2 MB, the same number, enforced by that global limit plus an explicit check in the upload
  view (so the error says "CV must be a PDF of at most 2 MB"). The client checks the same limit.
- **Framing.** v272 sends `X-Frame-Options: DENY` and CSP `frame-ancestors 'none'` everywhere; DENY
  also blocks a same-origin frame, which would break the preview. Exception, on
  `GET /api/v1/credit/cv` **only**: `X-Frame-Options: SAMEORIGIN` and `frame-ancestors 'self'`. The
  SPA's CSP gains `frame-src 'self'`. A test asserts the exception applies to that path alone.
- **Caching.** v272 sends `Cache-Control: no-store` on `/api/`; the CV keeps it (the ETag still
  saves the transfer on a repeat view via 304).
- **Request budget.** The anonymous per-IP budget of v272 A5 covers both public GETs; no second
  limiter is added.
- **Audit.** The two admin writes emit v272's security-event log entries (`credit_profile_saved`,
  `credit_cv_uploaded`) with the principal and size, never the content.
- **Other headers.** The CV response keeps `X-Content-Type-Options: nosniff`. Profile text is
  rendered only through Angular interpolation, never `innerHTML`; link `href`s are bound only after
  the server's `https://` check and re-checked in the component.

If v272 is reordered behind this plan, Plan B's first task adds a `MAX_CONTENT_LENGTH` of 2 MB and
the per-path frame headers itself, and v272 then absorbs them; the plan records which happened.

### B7. Tests (same work)

- **Store** (`tests/db/`, after `/replicate-prod-db`, shared `swing-db`): empty reads, upsert
  twice keeps one row, CV replace updates sha and time, `links` round-trip.
- **API:** anonymous GETs 200 (and 404 for a missing CV); `?download=1` sets `attachment`; 304 on
  a matching `If-None-Match`; anonymous and viewer writes 401/403; non-PDF, empty and > 2 MB
  uploads 400/413; bad email, phone, non-https URL, 9 links, unknown key → 400 naming the field;
  the URL-map sweep (B5); frame headers on the CV path only (B6).
- **Alembic:** upgrade and downgrade of the revision.
- **Frontend:** the public layout mounts none of the live shell components and issues no request
  besides `GET /api/v1/credit` (and the CV iframe); logged-in layout renders inside the shell; rail
  foot order for viewer and admin; edit → save, cancel restores, server error shown inline; upload
  type/size refusal client-side, progress, success; empty states (no profile, no CV, empty contact
  card hidden); phone renders no iframe; the login page link.
- New test directories join exactly one suite in `tests/suites.toml`. Checked at phone, tablet and
  desktop widths with Playwright, logged out and logged in.

### B8. Rollout

- Plan B's deploy runs the Alembic revision (the normal deploy path). Nothing on the VM changes by
  hand; no `.env` key is added.
- After deploy the partner fills the profile and uploads the CV from the admin account; the
  close-out checks `/credit` logged out at three widths.

## Not in this spec

- Version history or rollback of earlier CVs (one current file only).
- A contact form or any visitor-to-partner messaging.
- Visitors uploading files.
- A photo/avatar upload (can follow as its own spec, reusing B4/B5's upload path).
- Making any other page public.

## Parallelisation

- **Plan A** and **Plan B** are independent in code paths except `nav.ts`, `nav.spec.ts` and
  `app.routes*.ts`; Plan B is written against Plan A's result, so **A merges first** (B's rail
  entry and route sit beside A's).
- **Plan B waits for v272** (B6): its headers, body limit and request budget are what B adapts to.
- Inside Plan B: schema + store → API → frontend is a chain (each consumes the previous one's
  interface); the frontend public-layout work and the admin-edit work can run in parallel once the
  API is merged.
