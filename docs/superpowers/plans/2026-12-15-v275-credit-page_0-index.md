# v275 — Credit page (v274 Plan B): index

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor · bot minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — **Part B (Credit page)**, "Widths and the layout gate", and "Brief-time corrections" (which wins wherever it disagrees with B1-B8). Part A is plan `2026-12-15-v274-guide-nav.md`.
**Brief:** `.superpowers/briefs/2026-12-15-v275-credit-page.md` (line numbers at `0608839fd`; its section 6 "Traps" is binding)

> **Prerequisites — do not start V275-1 until both hold.**
> 1. **v272 (security hardening) is merged to `main`.** Plan B adopts its body limit, headers, request
>    budget, security-event log and database roles. Every v272 name this plan uses is listed in
>    § v272 contract below; **V275-1 verifies each one exists and stops (`BLOCKED:`) otherwise.**
>    Plan B carries no fallback copy of `MAX_CONTENT_LENGTH` or the CV headers: the spec's "if v272
>    is reordered" branch (B6, last bullet) is not taken; V275-1 records that v272 owns the limit.
> 2. **v274 Plan A (Guide in the navigation) is merged to `main`.** Plan B's rail entry, route,
>    workspace row and spec counts sit beside Plan A's (`NAV_ENTRIES` has `/guide`,
>    `spa.WORKSPACES` and `SPA_WORKSPACES` have `"guide"`, ROUTES has 37 entries).

**Bump reasoning.** `ui` minor: a new page, reachable from the rail foot for every signed-in
user and logged out at `/credit`, plus the login view's "About the author" link. `bot` minor: the
admin API gains two public reads and two admin writes and the database gains two tables through
one Alembic revision (spec header). No alert, plan or trade changes. The close-out task resolves
the numbers from `VERSION.json` at close-out, never from this header.

## Goal

**Why.** bomeo-capital.com is shown to people outside the project — v272 names a job interviewer
as the audience — and today it has nothing that says who built it or how to reach them. A visitor
with no account sees only a login form. The partner wants a Credit page with their details,
contact links and a downloadable CV, visible to anyone with the link and inside the app, and
editable from the admin account without a deploy.

**What changes.** `bomeo-capital.com/credit` opens, logged out, a bare page (site name and a
**Sign in** button) holding the author's identity, contact details and CV, with an inline PDF
preview from tablet width up and download/open links everywhere. Signed in, the same page sits in
the shell, reached from a new **Credit** entry at the foot of the rail (before System for the
admin; alone for a viewer), in the More sheet and the tab-bar customise list. The admin sees
**Edit** (name, headline, location, bio, email, phone, up to eight links) and **Upload new CV**.
The login view gains an "About the author" link back to the public page.

**How it works.** Two single-row tables (`credit_profile`, `credit_cv`) under the repo's hybrid
schema contract, one Alembic revision granting `swingbot_admin` through v272's guarded helper,
and one `Repository` subclass. `api_v1/credit.py` has four separate views: two public GETs that
`access.PUBLIC_READS` names method-aware, and two writes behind `@require_auth` that the access
hook already limits to the admin; the CV path alone relaxes v272's framing and caching headers
so the browser's PDF viewer can render it in a same-origin iframe and repeat views cost a 304.
On the client, `App`'s anonymous branch gains a fourth case — path `/credit` and the visitor has
not pressed Sign in — that renders `sb-public-credit`, which mounts the same `CreditPage` as the
unguarded `credit` route inside the shell; none of the shell's live parts (tape, dock, SSE,
palette) mount for an anonymous visitor.

**What it leaves alone.** Every other page stays login-only; no scan, alert, plan, trade or
sizing code changes; no `.env` key, no VM change by hand, no Docker volume. One CV only (no
history), no contact form, no avatar.

**How success is measured.** The narrow backend, storage and frontend tests named per task are
green (`0 failed`, `0 xfailed`, DB tests confirmed **run**, not skipped); the layout audit exits 0
at 390, 768, 1440 and 1023/1024 for `/credit` logged out, as viewer and as admin (view and edit
form); the Playwright PDF-render check reports the preview rendering in Chromium with v272's full
header set; after deploy the partner fills the profile and uploads a CV, and the close-out
checks `/credit` logged out at the three widths.

## Architecture

```
Postgres (one revision v275_001, grants via v272 grants.grant_if_role -> swingbot_admin)
  credit_profile  id smallint PK CHECK (id = 1) | doc JSONB (profile fields) | updated_at
  credit_cv       id smallint PK CHECK (id = 1) | content bytea | size_bytes int | sha256 text | doc | updated_at (= uploaded_at)
        |
swingbot/core/db/repositories/credit.py  CreditRepository(Repository): get_profile / save_profile / get_cv_meta / get_cv / put_cv
        |
swingbot/admin/api_v1/credit.py
  GET  /api/v1/credit      public  (access.PUBLIC_READS, GET/HEAD only)   -> profile + {cv: has_cv, uploaded_at, size_bytes}
  GET  /api/v1/credit/cv   public  ETag=sha256, 304 from meta only, inline|attachment CV.pdf
  PUT  /api/v1/credit      @require_auth (+ access hook: viewer 403) -> credit_rules.validate_profile -> security_log
  POST /api/v1/credit/cv   @require_auth (+ access hook)             -> credit_rules.check_cv      -> security_log
  security_headers.apply: on PDF_FRAME_PATHS only -> CSP "frame-ancestors 'self'", X-Frame-Options SAMEORIGIN, Cache-Control private, no-cache
        |
frontend
  App (app.ts)  authenticated -> <sb-shell/> (route 'credit', no guard -> CreditPage)
                resolving     -> nothing
                anonymous & isCreditPath(path) & !signInRequested -> <sb-public-credit/> (site name, Sign in, CreditPage mode='public')
                anonymous otherwise -> <sb-login/> (+ "About the author" -> showPublicCredit() + navigate /credit)
  CreditPage (workspaces/credit/credit.ts) + CreditStore (stores/credit.store.ts, component-provided)
     identity | contact | CV card (iframe >= sm, links always) ; admin: CreditEditForm, CvUpload
  NAV_ENTRIES: ..., Guide, Credit (foot, icon 'profile'), System (foot, adminOnly)
  spa.WORKSPACES + "credit"   layout-audit --session admin|viewer|anonymous   scripts/dev/credit_pdf_check.py
```

## Global Constraints

- **Spec precedence:** "Brief-time corrections" wins over B1-B8; the brief's section 6 traps are binding.
- **Breakpoints** `frontend/src/app/ui/breakpoints.ts`: `sm` 640, `md` 1024, `lg` 1440. Below `md` one column (identity, contact, CV); from `md` two columns (identity + contact left, CV right). Iframe only from `sm` (`ViewportService.isPhone()` false), `width: 100%; max-width: 100%`, height `clamp(480px, 75vh, 1000px)`. Layout audit at **390, 768, 1440** and the **1023 / 1024** rail transition; no sideways scroll at any of them. Touch targets ≥ 44 px; long emails/URLs `overflow-wrap: anywhere`.
- **Tables (corrections win over B4):** both tables carry `*standard_columns()` (`doc JSONB NOT NULL DEFAULT '{}'`, `updated_at TIMESTAMPTZ NOT NULL`) and `sa.CheckConstraint("id = 1")`. `id` is a reserved key (`codec.RESERVED_KEYS`), never promoted: `credit_profile` promotes nothing (`register(credit_profile, ())`, empty `PROMOTION_REASONS`), the profile fields live in `doc`, writes are explicit `pg_insert(...).values(id=1)` + `ON CONFLICT (id)` (the `market_shock_state` precedent). `credit_cv` promotes `content` (`LargeBinary`), `size_bytes` (`Integer`), `sha256` (`Text`), each with a `PROMOTION_REASONS` line ("serving without parsing doc"); its `updated_at` **is** the upload time (API field `uploaded_at`). Revision id `v275_001`, file `v275_001_credit.py`; `down_revision` = the single head printed by `python -m alembic heads` **at implementation time** (it was `v267_001` at writing; v272 adds revisions). **No `ROLLBACK_SAFE`** constant; **no `INCOMPATIBLE_BOUNDARIES` row**.
- **Profile fields and limits** (all optional; empty string stored as `None`): `name` ≤ 80, `headline` ≤ 120, `location` ≤ 80, `bio` ≤ 2000 chars; `email` ≤ 254 and matches `^[^@\s]+@[^@\s]+\.[^@\s]+$`; `phone` matches `^[0-9 +()\-]{1,32}$`; `links` a list of ≤ 8 `{label, url}`: label 1-40 chars, url starts `https://`, ≤ 300 chars. Unknown key → 400. Error body `{"error": {"code": "invalid", "message": <text>, "field": <key>}}` where key is `name|headline|location|bio|email|phone|links|links.<i>.label|links.<i>.url` or the unknown key itself.
- **CV:** file cap `CV_MAX_BYTES = 1992294` (1.9 MiB, under v272's 2 MB body cap); body must start with `b"%PDF-"` and be non-empty; declared content type ignored; message `"CV must be a PDF of at most 1.9 MB"` with `field: "file"`. Served always as `CV.pdf`: `inline` by default, `attachment` with `?download=1`; `ETag: "<sha256>"`; `Cache-Control: private, no-cache`; 304 on matching `If-None-Match` answered from `get_cv_meta()` without loading bytes; no CV → 404 `not_found`.
- **Response shape** of `GET`/`PUT /api/v1/credit`: `{name, headline, location, bio, email, phone, links: [{label, url}], updated_at: iso|null, cv: {has_cv: bool, uploaded_at: iso|null, size_bytes: int|null}}`; empty tables → all fields null, `links: []`, `has_cv: false` (an empty table is a measured answer, never an error).
- **Access:** public GETs are separate view functions with no `require_auth`; writes carry `@require_auth` and rely on `access_hook.enforce_access` for the viewer's 403 (there is no admin decorator). `access.PUBLIC_READS = frozenset({"/api/v1/credit", "/api/v1/credit/cv"})`, honoured for `GET`/`HEAD` only; never add credit paths to `EXEMPT_PATHS`.
- **Audit:** `security_log.record("credit_profile_saved" | "credit_cv_uploaded", "ok", principal=<username or None>, detail={"bytes": n})` — size only, never content. Principal from `swingbot.admin.app.resolve_principal()`.
- **Frontend copy (exact):** "This page has not been filled in yet" (public/viewer empty), "Add your details" (admin empty CTA), "Couldn't load this page" + **Retry**, "Too many requests — try again in a minute" + **Retry** (429 / `rate_limited`), "No CV uploaded yet", **Download CV**, **Open in new tab**, "(opens in new tab)" visually hidden, "Updated <date>" via `date()` from `ui/format.ts` (no Angular pipe), iframe `title="CV preview"`, **Sign in**, **About the author**, **Edit**, **Save**, **Cancel**, **Upload new CV**. Profile text only through interpolation, never `innerHTML`; bio `white-space: pre-line`; link `href` bound only through `safeHttpsUrl()`.
- **Client writes** use `skipRouteRefresh` (trap T8). Toasts only in the shell (edits happen there).
- **Tests:** every task updates the tests its change affects and creates tests for what is new, in the same commit, and leaves its suites green. Narrow runs only — `python scripts/dev/testrun.py file <test>`, `cd frontend && npx ng test --watch=false --include <spec>`, `node --test <file>`; **no task runs the full suite** (CI does). **Run `/replicate-prod-db` (shared `swing-db`, port 56789) before the first DB test run (V275-2)** and confirm DB tests ran, not skipped. New test directories: none planned; if one appears it joins exactly one suite in `tests/suites.toml` in the same commit.
- **Complexity:** every Python function written or changed ends < 15 (`scripts/dev/complexity_gate.py`); validators are table-driven.
- **Files v272 creates** are listed in task Files blocks as `- Modify (v272):` because they are not on disk at plan writing (plan_lint checks plain `Modify:` paths); V275-1 proves they exist before any other task starts.
- **Commits:** on the plan's worktree branch, author and committer `caominhgiahuy@gmail.com`, trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; several scoped commits, never one big one.

### v272 contract (verified by V275-1)

| Name | Module | Used by |
|---|---|---|
| `app.config["MAX_CONTENT_LENGTH"] == 2 * 1024 * 1024`, 413 → `{"error": {"code": "too_large"}}` | `swingbot/admin/app.py` | V275-7, V275-16 |
| `CSP`, `STATIC_HEADERS`, `apply(response)`, `register(app)`; `Cache-Control: no-store` on `/api/` | `swingbot/admin/security_headers.py` | V275-5 |
| `EVENT_KINDS: tuple[str, ...]`, `record(kind, outcome, *, principal=None, detail=None)` | `swingbot/admin/security_log.py` | V275-1, V275-6, V275-7 |
| `WRITERS: dict[str, frozenset[str]]`, `grant_if_role(role, table, privileges) -> str` | `swingbot/core/db/grants.py` | V275-2 |
| `enforce_budget()` in `api_v1.before_request` after `enforce_access`; `reset_all()` autouse | `swingbot/admin/request_budget.py` | V275-4 (429 reaches public GETs) |
| suite `admin-security` = `tests/admin_security/` | `tests/suites.toml` | V275-1, V275-5 |

## Parallelisation

- **V275-1** is the gate: nothing starts before it reports both prerequisites hold.
- **Backend chain:** V275-2 (tables) → V275-3 (repository) → V275-4 (public reads) → V275-5 (CV headers) and V275-6 (PUT) → V275-7 (POST). Contract edges: tables → `CreditRepository` → `credit_payload`/`cv_payload` → `credit_rules`. V275-5 and V275-6 touch disjoint files and may run in parallel after V275-4.
- **`tests/admin/access_expectations.py` is shared** by V275-4, -6, -7 and -8: never run two of them at once (sequential edge: same file). V275-8 (SPA workspace) has no contract dependency and may run in parallel with V275-2/-3.
- **Frontend chain:** V275-9 (API client) and V275-10 (form controls) are disjoint and may run in parallel with each other and with the backend (contracts are fixed in the ledger). V275-11 (page) needs V275-9. V275-12 (session switch, path helper) needs V275-11; V275-12b (public layout) needs V275-11c and V275-12. V275-13 (App seam, route) needs V275-8 (`test_every_angular_route_is_served_on_reload` reads `app.routes.ts`), V275-11 and V275-12b; V275-13b (login link) needs V275-12 and V275-13. V275-14 (rail) needs V275-13 (nav.spec ties the label to the route title).
- **V275-15** (edit) needs V275-10, V275-11c and V275-14 (rail entry present for its shell test); **V275-16** (upload) needs V275-15 (sequential edge: both edit `workspaces/credit/credit.ts` and `stores/credit.store.ts`).
- **V275-17** (audit modes) needs only V275-13 for its live use; its unit tests are independent — may run in parallel with V275-15/-16. **V275-18** (PDF check script) and **V275-19** (rollback paragraph) are independent of everything and may run at any point.
- **V275-20** (layout audit + PDF check run) needs V275-1..19 merged. **V275-21** (panel + close-out) is last.
- At most 2 implementers at once (`feedback-no-parallel-subagents` may lower it to 1: follow the session's rule).

## Task ledger

Paths: `CR` = `swingbot/admin/api_v1/credit.py`, `RULES` = `swingbot/admin/credit_rules.py`, `REPO` = `swingbot/core/db/repositories/credit.py`, `REV` = `swingbot/core/db/migrations/versions/v275_001_credit.py`, `AE` = `tests/admin/access_expectations.py`, `TCR` = `tests/admin/test_api_v1_credit.py`, `API` = `frontend/src/app/api/`, `UI` = `frontend/src/app/ui/`, `CW` = `frontend/src/app/workspaces/credit/`, `SH` = `frontend/src/app/shell/`, `ST` = `frontend/src/app/stores/`, `LA` = `frontend/scripts/layout-audit`. `(v272)` = file created by v272.

| Id | Title | Part | Model | Files created / modified | Produces for later tasks |
|---|---|---|---|---|---|
| V275-1 | Prerequisite gate and the credit security-event kinds | 1 | sonnet | M (v272) `swingbot/admin/security_log.py`, M (v272) `tests/admin_security/test_security_events.py` | `security_log.EVENT_KINDS` contains `"credit_profile_saved"`, `"credit_cv_uploaded"`; a `## Handoff` line in this index recording "v272 owns MAX_CONTENT_LENGTH" |
| V275-2 | Tables `credit_profile` and `credit_cv`, revision `v275_001`, grants | 1 | opus | M `swingbot/core/db/schema.py`, C `REV`, M (v272) `swingbot/core/db/grants.py`, C `tests/db/test_v275_credit_schema.py` | `schema.credit_profile`, `schema.credit_cv` (shape in Global Constraints); `PROMOTION_REASONS["credit_profile"]`, `["credit_cv"]`; `grants.WRITERS["credit_profile"] == grants.WRITERS["credit_cv"] == frozenset({"swingbot_admin"})`; revision `v275_001` |
| V275-3 | `CreditRepository` | 1 | sonnet | C `REPO`, C `tests/db/test_v275_credit_repository.py` | `CREDIT_ROW_ID = 1`; `PROFILE_FIELDS = ("name", "headline", "location", "bio", "email", "phone", "links")`; `class CreditRepository(Repository)`: `get_profile(*, conn=None) -> dict` (every PROFILE_FIELDS key, `None`/`[]` when empty, plus `updated_at: datetime \| None`), `save_profile(profile: Mapping[str, Any], *, conn=None) -> dict` (same shape), `get_cv_meta(*, conn=None) -> dict \| None` (`{"size_bytes": int, "sha256": str, "uploaded_at": datetime}`, never reads `content`), `get_cv(*, conn=None) -> bytes \| None` (always `bytes`, never `memoryview`), `put_cv(content: bytes, *, conn=None) -> dict` (meta shape); `credit_repo() -> CreditRepository` |
| V275-4 | Public reads: `GET /api/v1/credit`, `GET /api/v1/credit/cv`, `access.PUBLIC_READS` | 2 | sonnet | C `CR`, M `swingbot/admin/api_v1/__init__.py`, M `swingbot/admin/access.py`, M `tests/admin/test_access.py`, M `AE`, M `tests/admin/test_access_contract.py`, C `tests/admin/credit_fake.py`, C `TCR` | `access.PUBLIC_READS: frozenset[str]`; `access.is_public_read(method: str, path: str) -> bool`; `CR`: `CV_FILENAME = "CV.pdf"`, `cv_payload(meta: dict \| None) -> dict`, `credit_payload(profile: dict, meta: dict \| None) -> dict`, views `credit_read`, `credit_cv`; module-level `credit_repo` imported from `REPO` (monkeypatch target `swingbot.admin.api_v1.credit.credit_repo`); `tests/admin/credit_fake.py`: `FakeCreditRepo` (REPO's five methods, in memory, counts `get_cv` calls in `.cv_reads`), `install_fake(monkeypatch) -> FakeCreditRepo`; `AE._PUBLIC` rows `(f"{V1}/credit", "GET")`, `(f"{V1}/credit/cv", "GET")` |
| V275-5 | CV path: frame, CSP and cache headers | 2 | sonnet | M (v272) `swingbot/admin/security_headers.py`, C `tests/admin_security/test_credit_cv_headers.py` | `security_headers.PDF_FRAME_PATHS: frozenset[str] = frozenset({"/api/v1/credit/cv"})`; `security_headers.PDF_CSP = "frame-ancestors 'self'"`; on those paths only: CSP (under the mode's header name) = `PDF_CSP`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: private, no-cache`, `X-Content-Type-Options: nosniff` kept |
| V275-6 | `PUT /api/v1/credit` with field validation and audit | 2 | sonnet | C `RULES`, C `tests/admin/test_credit_rules.py`, M `CR`, M `TCR`, M `AE` | `RULES`: `MAX_LINKS = 8`, `TEXT_LIMITS: dict[str, int]`, `class FieldError(ValueError)` with `.field: str`, `.message: str`; `validate_profile(body: object) -> dict` (clean profile, raises `FieldError`); `CR`: `field_error(field: str, message: str, status: int = 400)` → `(Response, status)` with body `{"error": {"code": "invalid", "message", "field"}}`; view `credit_save`; `AE._ADMIN_WRITES` row `("/credit", "PUT")` |
| V275-7 | `POST /api/v1/credit/cv` upload with caps and audit | 2 | sonnet | M `RULES`, M `tests/admin/test_credit_rules.py`, M `CR`, M `TCR`, M `AE` | `RULES`: `CV_MAX_BYTES = 1992294`, `PDF_MAGIC = b"%PDF-"`, `CV_MESSAGE = "CV must be a PDF of at most 1.9 MB"`, `check_cv(data: bytes) -> str \| None`; view `credit_cv_upload` returning `cv_payload(meta)`; `AE._ADMIN_WRITES` row `("/credit/cv", "POST")` |
| V275-8 | Serve `/credit` cold loads | 2 | haiku | M `swingbot/admin/spa.py`, M `scripts/dev/smoke_spa.py`, M `AE`, M `tests/admin/test_spa_serving.py` | `"credit"` in `spa.WORKSPACES` (destinations row, before `"analytics"`) and in `SPA_WORKSPACES` (between `"cockpit"` and `"dashboard"`) |
| V275-9 | Client: credit models, calls, field-aware errors, upload progress | 3 | sonnet | M `API/models.ts`, M `API/api-client.ts`, M `API/api-client.spec.ts`, M `API/api-error.ts`, M `API/interceptors.ts`, M `API/interceptors.spec.ts` | models `CreditLink {label: string; url: string}`, `CreditCvMeta {has_cv: boolean; uploaded_at: string \| null; size_bytes: number \| null}`, `CreditProfileInput {name, headline, location, bio, email, phone: string \| null; links: CreditLink[]}`, `Credit = CreditProfileInput & { updated_at: string \| null; cv: CreditCvMeta }`, `CvUploadEvent = { kind: 'progress'; percent: number } \| { kind: 'done'; cv: CreditCvMeta }`; constants `CREDIT_CV_URL = '/api/v1/credit/cv'`, `CREDIT_CV_DOWNLOAD_URL = '/api/v1/credit/cv?download=1'`, `CV_MAX_BYTES = 1992294`; `ApiClient.credit(): Observable<Credit>`, `saveCredit(body: CreditProfileInput): Observable<Credit>`, `uploadCv(file: File): Observable<CvUploadEvent>` (both writes `skipRouteRefresh`); `ApiError.field: string \| null` (4th constructor arg, default `null`), filled by `errorInterceptor` from `error.field` |
| V275-10 | Form controls: inline error with `aria-describedby`, `sb-textarea` | 3 | sonnet | M `UI/form-controls.ts`, M `UI/form-controls.spec.ts`, M `UI/form-controls.text-input.component.scss`, C `UI/form-controls.textarea.component.scss` | `TextInput.error = input<string \| null>(null)`, `TextInput.focus(): void`; `TextArea` (selector `sb-textarea`): `value = model<string>('')`, `label`, `name`, `rows = input(4)`, `maxlength = input<number \| null>(null)`, `error`, `focus()`; error element id `<control id>-error`, `aria-describedby` + `aria-invalid="true"` only while `error()` is non-null |
| V275-11 | `CreditStore` and contact-link helpers | 3 | sonnet | C `ST/credit.store.ts`, C `ST/credit.store.spec.ts`, C `CW/credit-links.ts`, C `CW/credit-links.spec.ts` | `CreditStore` (signalStore, provided by `CreditPage`): state `credit: Credit \| null`, `loading: boolean`, `error: ApiError \| null`; computed `isEmpty`, `cvSrc` (`CREDIT_CV_URL` + `?v=<uploaded_at>`); `load(): void`; `credit-links.ts`: `safeHttpsUrl(url: string): string \| null`, `mailtoHref(email: string): string`, `telHref(phone: string): string`, `loadErrorMessage(error: ApiError \| null): string \| null`; constants `CREDIT_CV_URL`, `CREDIT_CV_DOWNLOAD_URL`, `CV_MAX_BYTES` in `API/models.ts` |
| V275-11b | `CreditPage` read view: states, identity and contact cards, two-column grid | 3b | sonnet | C `CW/credit.ts`, C `CW/credit.component.scss`, C `CW/credit.spec.ts` | `CreditPage` (selector `sb-credit-page`, input `mode = input<'app' \| 'public'>('app')`, public `isAdmin` = `mode() === 'app' && session.isAdmin()`); exports `CREDIT_TITLE`, `CREDIT_DESCRIPTION`, `EMPTY_TITLE`; hooks `.credit-about`, `.cv-actions`; test ids `credit-identity`, `credit-contact` |
| V275-11c | CV card: iframe from `sm`, Download and Open links, "Updated <date>" | 3b | sonnet | M `CW/credit.ts`, M `CW/credit.component.scss`, M `CW/credit.spec.ts` | test ids `credit-cv`, `cv-preview`, `cv-download`, `cv-open` |
| V275-12 | Session sign-in switch and the `/credit` path helper | 4 | sonnet | M `ST/session.store.ts`, M `ST/session.store.spec.ts`, C `CW/credit-path.ts`, C `CW/credit-path.spec.ts` | `SessionStore.signInRequested: Signal<boolean>` (state, reset to `false` by a successful `login` and by `expire()` **of an authenticated session** -- a rejected password's 401 also runs `expire()` and must keep it); `beginSignIn(target: string): void` (`redirectTo = target`, `signInRequested = true`); `showPublicCredit(): void` (`redirectTo = null`, `signInRequested = false`, `error = null`); `CREDIT_PATH = '/credit'`, `isCreditPath(url: string): boolean` (path part only, trailing slash tolerated) |
| V275-12b | The `sb-public-credit` layout | 4 | sonnet | C `CW/public-credit.ts`, C `CW/public-credit.component.scss`, C `CW/public-credit.spec.ts` | `PublicCredit` (selector `sb-public-credit`, no inputs); test id `public-sign-in` |
| V275-13 | `App`'s four-way branch and the unguarded `credit` route | 4 | opus | M `frontend/src/app/app.ts`, C `frontend/src/app/app.spec.ts`, M `frontend/src/app/workspaces/workspace-consistency.spec.ts` (PAGE_ROUTES gains `'credit/credit.ts'`), M `frontend/src/app/app.routes.ts`, M `frontend/src/app/app.routes.spec.ts`, M `SH/auth.guard.ts` (comment) | route `{ path: 'credit', title: 'Credit', data: { subtitle: 'Who built this site, and how to reach them' }, loadComponent: CreditPage }` with **no `canMatch`**, directly above `ui` (so above `**`); `App.onCredit: Signal<boolean>` (`Location.path()` at construction, then after every settled navigation: `NavigationEnd`/`Cancel`/`Error`) |
| V275-13b | "About the author" on the login form | 4 | sonnet | M `SH/login/login.ts`, M `SH/login/login.html`, M `SH/login/login.component.scss`, C `SH/login/login.spec.ts` | `a.about` (`routerLink="/credit"`, plain click calls `showPublicCredit()`) |
| V275-14 | Credit at the rail foot, More sheet, customise list, palette | 4b | sonnet | M `SH/nav.ts`, M `SH/nav.spec.ts`, M `SH/shell.html`, M `SH/shell.component.scss`, M `SH/shell.spec.ts`, M `SH/more-sheet.ts` (comment), M `SH/more-sheet.spec.ts`, M `SH/tab-bar-editor.spec.ts`, M `SH/tab-bar-prefs.spec.ts`, M `SH/palette/palette-items.spec.ts` | `NAV_ENTRIES` entry `{ path: '/credit', label: 'Credit', icon: 'profile', foot: true }` directly before System (nine entries); rail foot `<ul>` labelled `"More"`, rendered whenever `railFoot()` is non-empty |
| V275-15 | Admin edit form (identity and contact) | 5 | sonnet | C `CW/credit-edit-form.ts`, C `CW/credit-edit-form.component.scss`, C `CW/credit-edit-form.spec.ts`, M `ST/credit.store.ts`, M `ST/credit.store.spec.ts`, M `CW/credit.ts`, M `CW/credit.spec.ts` | `CreditStore`: state `saving: boolean`, `fieldError: { field: string; message: string } \| null`; `save(input: CreditProfileInput): Promise<boolean>`; `CreditEditForm` (selector `sb-credit-edit-form`, input `credit: Credit`, outputs `saved`, `cancelled`); test ids `credit-edit`, `credit-add-details` |
| V275-16 | CV upload with confirmation and progress | 5 | sonnet | C `CW/cv-upload.ts`, C `CW/cv-upload.component.scss`, C `CW/cv-upload.spec.ts`, M `UI/primitives.spec.ts` (`RAW_CONTROL_ALLOWLIST` row `['workspaces/credit/cv-upload.ts', 'type="file"']`), M `ST/credit.store.ts`, M `ST/credit.store.spec.ts`, M `CW/credit.ts`, M `CW/credit.spec.ts` | `CreditStore`: state `uploadPercent: number \| null`, `uploadError: string \| null`; `upload(file: File): Promise<boolean>`; `checkCvFile(file: Pick<File, 'type' \| 'size'>): string \| null`; `CvUpload` (selector `sb-cv-upload`, output `uploaded`); test id `cv-upload` |
| V275-17 | Layout audit: anonymous and viewer sessions, `/credit` routes | 5 | sonnet | M `LA.mjs`, M `LA-lib.mjs`, M `LA-lib.test.mjs` | CLI `--session admin\|viewer\|anonymous` (default `admin`); viewer credentials from env `AUDIT_VIEWER_USERNAME` / `AUDIT_VIEWER_PASSWORD` (never printed); ROUTES entries may carry `sessions: string[]` (default `['admin']`) and `click: <selector>`; ROUTES gains `/credit` (`sessions: ['admin', 'viewer', 'anonymous']`) and `/credit` edit form (`label: 'Credit — edit', click: '[data-testid="credit-edit"]'`, `sessions: ['admin']`): 37 → 39 |
| V275-18 | Playwright PDF-render check script | 6 | sonnet | C `scripts/dev/credit_pdf_check.py`, C `tests/scripts/test_credit_pdf_check.py` | `frame_problems(headers: Mapping[str, str], console: Sequence[str]) -> list[str]`; `main(argv: Sequence[str] \| None = None) -> int`; CLI `--base URL` (default `http://127.0.0.1:5000`), `--upload PATH` (admin login from `.env` inside the script, never printed), `--out DIR` (screenshots) |
| V275-19 | DEPLOY_HETZNER "Rolling back past v275" paragraph | 6 | haiku | M `docs/deploy/DEPLOY_HETZNER.md` | — |
| V275-20 | Layout audit and PDF-render check at 390/768/1440 and 1023/1024 | 6 | sonnet | none (verification; fixes go back to the owning task's files) | — |
| V275-21 | Panel and close-out | 6 | sonnet | `VERSION.json`, `swingbot/admin/version_history.json`, plan + spec moved to `implemented/` | — |

## Context refs

```text
V275-1 | part: 1 | code: docs/superpowers/plans/2026-12-11-v272-security-hardening_0-index.md, swingbot/admin/app.py, swingbot/admin/spa.py, frontend/src/app/shell/nav.ts | spec: B6. Fitting v272 (security hardening); Brief-time corrections (2026-12-15, Plan B brief) | needs: -
V275-2 | part: 1 | code: swingbot/core/db/schema.py::standard_columns, swingbot/core/db/schema.py::register, swingbot/core/db/schema.py::admin_snapshots, swingbot/core/db/schema.py::PROMOTION_REASONS, swingbot/core/db/migrations/versions/v204_001_admin_snapshots.py, swingbot/core/db/migrations/versions/v227_001_feed_posts.py, +swingbot/core/db/migrations/versions/v275_001_credit.py, tests/db/test_v204_admin_snapshots.py, tests/db/conftest.py, +tests/db/test_v275_credit_schema.py, docs/claude/schema-evolution.md | spec: B4. Data (one Alembic revision, `schema-evolution.md`); B8. Rollout and rollback; Brief-time corrections (2026-12-15, Plan B brief) | needs: V275-1
V275-3 | part: 1 | code: swingbot/core/db/repositories/base.py::Repository, swingbot/core/db/repositories/admin_snapshots.py::AdminSnapshotRepository, swingbot/core/db/repositories/admin_snapshots.py::admin_snapshot_repo, swingbot/core/db/codec.py, +swingbot/core/db/repositories/credit.py, tests/db/conftest.py, +tests/db/test_v275_credit_repository.py | spec: B4. Data (one Alembic revision, `schema-evolution.md`); Brief-time corrections (2026-12-15, Plan B brief) | needs: V275-2
V275-4 | part: 2 | code: swingbot/admin/api_v1/__init__.py::error, swingbot/admin/api_v1/__init__.py::register, swingbot/admin/api_v1/__init__.py::_no_store, swingbot/admin/access.py, swingbot/admin/api_v1/access_hook.py::enforce_access, +swingbot/admin/api_v1/credit.py, tests/admin/test_access.py, tests/admin/access_expectations.py, tests/admin/test_access_contract.py::test_check_access_agrees_with_the_table, tests/admin/conftest.py, tests/admin/api_v1_contract.py, tests/admin/test_api_v1_users.py, +tests/admin/credit_fake.py, +tests/admin/test_api_v1_credit.py | spec: B5. API (`swingbot/admin/api_v1/credit.py`); B7. Tests (same work); Brief-time corrections (2026-12-15, Plan B brief) | needs: V275-3
V275-5 | part: 2 | code: swingbot/admin/app.py::_gzip_response, swingbot/admin/api_v1/credit.py::credit_cv | spec: B6. Fitting v272 (security hardening); B7. Tests (same work) | needs: V275-4
V275-6 | part: 2 | code: swingbot/admin/api_v1/credit.py, swingbot/admin/api_v1/auth.py::require_auth, swingbot/admin/app.py::resolve_principal, +swingbot/admin/credit_rules.py, +tests/admin/test_credit_rules.py, tests/admin/test_api_v1_credit.py, tests/admin/access_expectations.py, tests/_contracts/v1_auth_door_contract.py | spec: B3. Admin editing; B5. API (`swingbot/admin/api_v1/credit.py`); B6. Fitting v272 (security hardening); B7. Tests (same work) | needs: V275-4
V275-7 | part: 2 | code: swingbot/admin/api_v1/system.py::import_settings, swingbot/admin/credit_rules.py, swingbot/admin/api_v1/credit.py, tests/admin/test_api_v1_credit.py, tests/admin/test_credit_rules.py, tests/admin/test_api_v1_system_settings.py, tests/admin/access_expectations.py | spec: B5. API (`swingbot/admin/api_v1/credit.py`); B6. Fitting v272 (security hardening); B7. Tests (same work) | needs: V275-6
V275-8 | part: 2 | code: swingbot/admin/spa.py, scripts/dev/smoke_spa.py, tests/admin/access_expectations.py, tests/admin/test_spa_serving.py::test_every_angular_route_is_served_on_reload, tests/admin/test_spa_serving.py::+test_credit_is_a_served_destination_not_an_old_name | spec: B1. Where the public view lives (the `App` seam) | needs: V275-1
V275-9 | part: 3 | code: frontend/src/app/api/models.ts, frontend/src/app/api/api-client.ts, frontend/src/app/api/api-client.spec.ts, frontend/src/app/api/api-error.ts, frontend/src/app/api/interceptors.ts, frontend/src/app/api/interceptors.spec.ts | spec: B3. Admin editing; B5. API (`swingbot/admin/api_v1/credit.py`); Brief-time corrections (2026-12-15, Plan B brief) | needs: V275-1
V275-10 | part: 3 | code: frontend/src/app/ui/form-controls.ts, frontend/src/app/ui/form-controls.spec.ts, frontend/src/app/ui/form-controls.text-input.component.scss, +frontend/src/app/ui/form-controls.textarea.component.scss, frontend/src/app/ui/all-sources.spec.ts | spec: B3. Admin editing; Brief-time corrections (2026-12-15, Plan B brief) | needs: V275-1
V275-11 | part: 3 | code: frontend/src/app/ui/async.ts, frontend/src/app/stores/guide.store.ts, frontend/src/app/ui/async-coverage.spec.ts, frontend/src/app/api/models.ts, +frontend/src/app/stores/credit.store.ts, +frontend/src/app/stores/credit.store.spec.ts, +frontend/src/app/workspaces/credit/credit-links.ts, +frontend/src/app/workspaces/credit/credit-links.spec.ts | spec: B2. Page layout | needs: V275-9
V275-11b | part: 3b | code: frontend/src/app/ui/format.ts, frontend/src/app/ui/breakpoints.ts, frontend/src/app/workspaces/system/users-tab.spec.ts, frontend/src/app/workspaces/workspace-consistency.spec.ts, +frontend/src/app/workspaces/credit/credit.ts, +frontend/src/app/workspaces/credit/credit.component.scss, +frontend/src/app/workspaces/credit/credit.spec.ts | spec: B2. Page layout; Widths and the layout gate (both parts) | needs: V275-11
V275-11c | part: 3b | code: frontend/src/app/ui/format.ts, frontend/src/app/ui/breakpoints.ts | spec: B2. Page layout; B6. Fitting v272 (security hardening) | needs: V275-11b
V275-12 | part: 4 | code: frontend/src/app/stores/session.store.ts, frontend/src/app/stores/session.store.spec.ts, frontend/src/app/api/interceptors.ts::authInterceptor, +frontend/src/app/workspaces/credit/credit-path.ts, +frontend/src/app/workspaces/credit/credit-path.spec.ts | spec: B1. Where the public view lives (the `App` seam) | needs: V275-11
V275-12b | part: 4 | code: frontend/src/app/workspaces/credit/credit.ts, frontend/src/app/shell/shell.html, frontend/src/app/ui/testing/viewport-stub.ts, +frontend/src/app/workspaces/credit/public-credit.ts, +frontend/src/app/workspaces/credit/public-credit.component.scss, +frontend/src/app/workspaces/credit/public-credit.spec.ts | spec: B1. Where the public view lives (the `App` seam); B2. Page layout | needs: V275-11c, V275-12
V275-13 | part: 4 | code: frontend/src/app/app.ts, +frontend/src/app/app.spec.ts, frontend/src/app/app.routes.ts, frontend/src/app/workspaces/workspace-consistency.spec.ts, frontend/src/app/app.routes.spec.ts, frontend/src/app/shell/auth.guard.ts, frontend/src/app/app.config.ts | spec: B1. Where the public view lives (the `App` seam); B7. Tests (same work); Brief-time corrections (2026-12-15, Plan B brief) | needs: V275-8, V275-11, V275-12b
V275-13b | part: 4 | code: frontend/src/app/shell/login/login.ts, frontend/src/app/shell/login/login.html, frontend/src/app/shell/login/login.component.scss, +frontend/src/app/shell/login/login.spec.ts | spec: B1. Where the public view lives (the `App` seam); B7. Tests (same work) | needs: V275-12, V275-13
V275-14 | part: 4b | code: frontend/src/app/shell/nav.ts, frontend/src/app/shell/nav.spec.ts, frontend/src/app/shell/shell.html, frontend/src/app/shell/shell.component.scss, frontend/src/app/shell/shell.ts, frontend/src/app/shell/shell.spec.ts, frontend/src/app/shell/more-sheet.ts, frontend/src/app/shell/more-sheet.spec.ts, frontend/src/app/shell/tab-bar-editor.spec.ts, frontend/src/app/shell/tab-bar-prefs.spec.ts, frontend/src/app/shell/palette/palette-items.spec.ts | spec: B1. Where the public view lives (the `App` seam); Brief-time corrections (2026-12-15, Plan B brief) | needs: V275-13
V275-15 | part: 5 | code: frontend/src/app/stores/credit.store.ts, frontend/src/app/workspaces/credit/credit.ts, frontend/src/app/workspaces/credit/credit.spec.ts, frontend/src/app/shell/toast.service.ts, frontend/src/app/workspaces/system/users-tab.ts, +frontend/src/app/workspaces/credit/credit-edit-form.ts, +frontend/src/app/workspaces/credit/credit-edit-form.component.scss, +frontend/src/app/workspaces/credit/credit-edit-form.spec.ts | spec: B3. Admin editing; B2. Page layout | needs: V275-10, V275-11, V275-14
V275-16 | part: 5 | code: frontend/src/app/stores/credit.store.ts, frontend/src/app/workspaces/credit/credit.ts, frontend/src/app/workspaces/system/settings-tab.ts, frontend/src/app/ui/confirm-dialog.ts, frontend/src/app/ui/primitives.spec.ts, +frontend/src/app/workspaces/credit/cv-upload.ts, +frontend/src/app/workspaces/credit/cv-upload.component.scss, +frontend/src/app/workspaces/credit/cv-upload.spec.ts | spec: B3. Admin editing; B6. Fitting v272 (security hardening) | needs: V275-15
V275-17 | part: 5 | code: frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit-lib.mjs, frontend/scripts/layout-audit-lib.test.mjs, frontend/scripts/browse.mjs | spec: Widths and the layout gate (both parts); B7. Tests (same work) | needs: V275-13
V275-18 | part: 6 | code: scripts/dev/guide_layout_check.py, scripts/ops/admin_browser_probe.py, +scripts/dev/credit_pdf_check.py, +tests/scripts/test_credit_pdf_check.py | spec: B6. Fitting v272 (security hardening); B7. Tests (same work) | needs: -
V275-19 | part: 6 | code: docs/deploy/DEPLOY_HETZNER.md, tests/rollback/test_rollback_to_shape.py | spec: B8. Rollout and rollback; Brief-time corrections (2026-12-15, Plan B brief) | needs: -
V275-20 | part: 6 | code: frontend/scripts/layout-audit.mjs, scripts/dev/credit_pdf_check.py | spec: Widths and the layout gate (both parts); B7. Tests (same work) | needs: V275-1, V275-2, V275-3, V275-4, V275-5, V275-6, V275-7, V275-8, V275-9, V275-10, V275-11, V275-12, V275-12b, V275-13, V275-13b, V275-14, V275-15, V275-16, V275-17, V275-18, V275-19
V275-21 | part: 6 | code: VERSION.json, scripts/dev/guide_sources.py | spec: B8. Rollout and rollback; Panel review | needs: V275-20
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-15-v275-credit-page_1-schema-store.md` | V275-1..3 | prerequisite gate, event kinds, tables + revision + grants, repository |
| 2 | `2026-12-15-v275-credit-page_2-api.md` | V275-4..8 | public reads + access, CV headers, PUT, POST, SPA workspace |
| 3 | `2026-12-15-v275-credit-page_3-client-page.md` | V275-9..11 | API client, form controls, store + link helpers |
| 3b | `2026-12-15-v275-credit-page_3b-page-view.md` | V275-11b..11c | page read view, CV card |
| 4 | `2026-12-15-v275-credit-page_4-public-app-nav.md` | V275-12..13b | session switch + path helper, public layout, `App` seam + route, login link |
| 4b | `2026-12-15-v275-credit-page_4b-rail.md` | V275-14 | rail foot, More sheet, customise list, palette |
| 5 | `2026-12-15-v275-credit-page_5-edit-upload-audit.md` | V275-15..17 | edit form, CV upload, layout-audit session modes |
| 6 | `2026-12-15-v275-credit-page_6-checks-release.md` | V275-18..21 | PDF-render script, rollback paragraph, audit run, panel + close-out |

## Handoff

- 2026-12-15 (index written): v275 was free at writing; recompute with `/new-doc` before each commit. The `down_revision` of `v275_001` is decided at implementation (`python -m alembic heads`), not here.
- 2026-12-16 (part 4 written): V275-12 and V275-13 were each split (`V275-12b` public layout, `V275-13b` login link) to stay under 20 KB, and V275-14 moved to part 4b (`_4b-rail.md`) because part 4 would pass 1500 lines. `expire()` clears `signInRequested` only for an **authenticated** session: `authInterceptor` reports the 401 of a rejected password too, and an unconditional reset would bounce a mistyped sign-in back to the public page. `App` reads the path through `@angular/common` `Location` and re-reads it after `NavigationEnd`/`Cancel`/`Error` (a refused navigation restores the URL). Files the original rows missed, now listed: `SH/auth.guard.ts` (comment, V275-13), `SH/login/login.component.scss` (V275-13b: `.login` grid needs `align-content: center` with two children), `SH/more-sheet.ts` (comment) and `SH/tab-bar-prefs.spec.ts` (V275-14). `more-sheet.spec.ts` "reads the stored bar, ignoring a System tab for a viewer" is not in Plan A's edit list; V275-14 gives its post-merge value.
