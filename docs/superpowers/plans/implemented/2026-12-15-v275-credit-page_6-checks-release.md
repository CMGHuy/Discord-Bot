# v275 — Credit page (v274 Plan B): part 6 — PDF-render check, rollback paragraph, audit run, close-out

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B6 (the Playwright PDF-render check), B7 ("Layout audit at 390, 768, 1440 and 1023/1024"), B8 (rollout, rollback paragraph, close-out check) and "Widths and the layout gate".
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints, "What v272 must take over", `## Parallelisation`, the ledger and `## Handoff` apply to every task here.

This is the last part. V275-18 (the PDF-render script) and V275-19 (the DEPLOY_HETZNER paragraph)
depend on nothing and may run at any point. V275-20 runs the browser checks once every earlier task
is merged; V275-21 clears the panel, releases and closes the plan out.

### Task V275-18: PDF-render check — the verdicts

**Model:** sonnet — pure, table-driven verdict functions with full unit tests; the precedent (`guide_layout_check.py`) is close.

**Files:**
- Create: `scripts/dev/credit_pdf_check.py`
- Create: `tests/scripts/test_credit_pdf_check.py` (suite `tooling-a-d`, `tests/scripts/test_[a-d]*.py`: no `suites.toml` edit)

**Interfaces:**
- Consumes: nothing from earlier tasks at import time. The rules it encodes are V275-5's CV-path headers (`PDF_CSP = "frame-ancestors 'self'"`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: private, no-cache`, `nosniff` kept), V275-4's `ETag` / `inline` disposition, and the rule that the CV path's frame allowance stays on that path: the `/credit` page itself must not carry `X-Frame-Options: SAMEORIGIN` or a CSP with `frame-ancestors 'self'`. v275 ships ahead of v272 (spec B6 reorder branch), so today the page carries no framing header at all; v272's later `DENY` / `frame-ancestors 'none'` must pass the same verdict unchanged. The CSP is read under `Content-Security-Policy` or `Content-Security-Policy-Report-Only` (the latter only once v272 adds its report-only mode).
- Produces (V275-18b adds the browser loop and `main` to this module):
  - `frame_problems(headers: Mapping[str, str], console: Sequence[str]) -> list[str]` — the CV response's headers (any key case) and the page's console lines; `[]` when the frame exception is exactly as B6 specifies.
  - `page_header_problems(headers: Mapping[str, str]) -> list[str]`, `frame_url_problems(frame_url: str | None, is_pdf: bool | None) -> list[str]`, `revalidation_problems(status: int) -> list[str]`, `upload_problems(status: int) -> list[str]`.
  - Constants `CREDIT_PATH = "/credit"`, `CV_PATH = "/api/v1/credit/cv"`, `PREVIEW = 'iframe[title="CV preview"]'`, `WIDTH, HEIGHT = 1440, 900`, `CSP_NAMES`, `REFUSALS`, `HEADER_RULES`.

**Split note.** The ledger's V275-18 passed 20 KB as one task, so it is written as V275-18 (this
module's pure verdicts) and V275-18b (the Playwright loop, `parse_args` and `main`), in order.

Spec B6: "a Playwright check confirms the preview actually renders in Chromium with v272's full
header set live". v275 ships **ahead of v272** (partner decision 2026-12-16, spec B6's reorder
branch), so the check runs against the headers live today — the CV path's own set (V275-5) and a
`/credit` page with no framing header — and must pass unchanged once v272's global headers land; it
never asserts a v272 header. Unit tests elsewhere pin each header the server sets; this script
judges what Chromium actually received inside the same-origin iframe. Every verdict it prints is a pure
function of headers, console lines, the frame's URL and HTTP statuses, pinned here.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_credit_pdf_check.py`:

```python
"""scripts/dev/credit_pdf_check.py: the v275 Playwright PDF-render check (V275-18/18b, spec v274 B6).

Only the Playwright loop goes without a unit test; every verdict the run prints comes
from the pure functions pinned here, and main() is driven through a fake runner (V275-18b).
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import credit_pdf_check as cpc  # noqa: E402

GOOD_CV = {
    "Content-Type": "application/pdf",
    "Content-Disposition": 'inline; filename="CV.pdf"',
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-cache",
    "ETag": '"abc123"',
    "Content-Security-Policy": "frame-ancestors 'self'",
}
GOOD_PAGE = {"x-frame-options": "DENY", "content-security-policy": "default-src 'self'; frame-ancestors 'none'"}
LEAKED_PAGE = {"X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy": "frame-ancestors 'self'"}


def _with(**changes):
    """GOOD_CV with some headers replaced; a None value removes that header."""
    headers = {k: v for k, v in GOOD_CV.items() if changes.get(k, "") is not None}
    headers.update({k: v for k, v in changes.items() if v is not None})
    return headers


def test_the_exact_b6_header_set_passes_in_any_key_case():
    assert cpc.frame_problems(GOOD_CV, []) == []
    assert cpc.frame_problems({k.lower(): v for k, v in GOOD_CV.items()}, []) == []


def test_a_report_only_csp_counts_as_the_csp():
    headers = _with(**{"Content-Security-Policy": None,
                       "Content-Security-Policy-Report-Only": "frame-ancestors 'self'"})
    assert cpc.frame_problems(headers, []) == []


@pytest.mark.parametrize("name, value, expected", [
    ("Content-Type", "text/html", "Content-Type is not application/pdf"),
    ("X-Frame-Options", "DENY", "X-Frame-Options is not SAMEORIGIN"),
    ("X-Content-Type-Options", None, "X-Content-Type-Options nosniff is missing"),
    ("Cache-Control", "no-store", "Cache-Control is not 'private, no-cache'"),
    ("Cache-Control", "private, no-cache, no-store", "Cache-Control is not 'private, no-cache'"),
    ("ETag", None, "no ETag"),
    ("Content-Disposition", 'attachment; filename="CV.pdf"', "Content-Disposition is not inline"),
])
def test_each_header_rule_names_its_header(name, value, expected):
    problems = cpc.frame_problems(_with(**{name: value}), [])
    assert len(problems) == 1 and problems[0].startswith(f"CV response: {expected}")


@pytest.mark.parametrize("csp, expected", [
    (None, "CV response: no Content-Security-Policy header"),
    ("default-src 'self'; frame-ancestors 'none'", "CV response: CSP does not allow frame-ancestors 'self'"),
    ("frame-ancestors 'self'; object-src 'none'", "CV response: CSP restricts object-src (the PDF viewer needs it open)"),
])
def test_the_csp_must_allow_a_same_origin_frame_and_leave_object_src_alone(csp, expected):
    assert cpc.frame_problems(_with(**{"Content-Security-Policy": csp}), []) == [expected]


def test_a_framing_refusal_on_the_console_is_a_problem_and_other_lines_are_not():
    console = ["Angular is running in production mode.",
               "Refused to display 'http://x/api/v1/credit/cv' in a frame because it set 'X-Frame-Options' to 'deny'."]
    assert cpc.frame_problems(GOOD_CV, console) == [f"console: {console[1]}"]


def test_the_page_must_not_inherit_the_cv_frame_allowance():
    assert cpc.page_header_problems({}) == []                 # today: no framing header on the page
    assert cpc.page_header_problems(GOOD_PAGE) == []          # after v272: DENY / 'none' pass too
    assert cpc.page_header_problems(LEAKED_PAGE) == [
        "/credit page: X-Frame-Options is SAMEORIGIN (the CV path's frame allowance leaked to the page)",
        "/credit page: CSP allows frame-ancestors 'self' (the CV path's frame allowance leaked to the page)"]


@pytest.mark.parametrize("url, is_pdf, expected", [
    ("http://x/api/v1/credit/cv?v=2026-12-16T10:00:00Z", True, []),
    ("http://x/api/v1/credit/cv", None, []),
    (None, None, ["no CV preview iframe on /credit (no CV uploaded? run with --upload <pdf>)"]),
    ("chrome-error://chromewebdata/", None, ["the browser refused to show the CV in its frame"]),
    ("about:blank", None, ["the CV preview loaded about:blank, not /api/v1/credit/cv"]),
    ("http://x/api/v1/credit/cv", False, ["the CV preview frame holds no PDF viewer (try --headed)"]),
])
def test_the_frame_must_hold_the_cv(url, is_pdf, expected):
    assert cpc.frame_url_problems(url, is_pdf) == expected


def test_a_repeat_view_must_cost_a_304_and_an_upload_a_200():
    assert cpc.revalidation_problems(304) == []
    assert cpc.revalidation_problems(200) == ["a repeat CV request with its ETag got HTTP 200, not 304"]
    assert cpc.upload_problems(200) == []
    assert cpc.upload_problems(413) == ["the CV upload was refused: HTTP 413"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_credit_pdf_check.py`
Expected: FAIL — collection error `ModuleNotFoundError: No module named 'credit_pdf_check'`.

- [ ] **Step 3: Write the module's verdicts**

Create `scripts/dev/credit_pdf_check.py` (V275-18b appends the browser loop and `main` below the
verdicts section and extends the docstring's usage line; nothing here changes then):

```python
"""Credit page PDF-render check (v275 V275-18/18b; spec v274 B6, B7, B8).

Opens /credit in Chromium and checks that the browser's PDF viewer really renders the CV
inside the same-origin frame with the headers that are live: GET /api/v1/credit/cv alone
carries frame-ancestors 'self', X-Frame-Options SAMEORIGIN, Cache-Control "private, no-cache",
nosniff, an ETag and an inline disposition, and the /credit page around the frame never
inherits that allowance (no framing header today; v272's DENY / frame-ancestors 'none' once it
lands -- both pass). A repeat request with the ETag must answer 304.

This section holds the pure verdicts; the browser loop and the CLI follow it.
"""
from __future__ import annotations

from typing import Mapping, Sequence

CREDIT_PATH = "/credit"
CV_PATH = "/api/v1/credit/cv"
PREVIEW = 'iframe[title="CV preview"]'
WIDTH, HEIGHT = 1440, 900          # the iframe exists from 640 px (sm); 1440 is the desktop width
CSP_NAMES = ("content-security-policy", "content-security-policy-report-only")
REFUSALS = ("refused to display", "refused to frame", "frame-ancestors", "x-frame-options")
HEADER_RULES = (
    ("content-type", lambda v: v.lower().startswith("application/pdf"), "Content-Type is not application/pdf"),
    ("x-frame-options", lambda v: v.strip().upper() == "SAMEORIGIN", "X-Frame-Options is not SAMEORIGIN"),
    ("x-content-type-options", lambda v: v.strip().lower() == "nosniff", "X-Content-Type-Options nosniff is missing"),
    ("cache-control", lambda v: "private" in v and "no-cache" in v and "no-store" not in v,
     "Cache-Control is not 'private, no-cache'"),
    ("etag", bool, "no ETag"),
    ("content-disposition", lambda v: v.lower().startswith("inline"), "Content-Disposition is not inline"),
)


# --- verdicts (pure) ---------------------------------------------------------

def _lower(headers: Mapping[str, str]) -> dict[str, str]:
    return {str(k).lower(): str(v) for k, v in headers.items()}


def _csp(headers: dict[str, str]) -> str | None:
    return next((headers[name] for name in CSP_NAMES if name in headers), None)


def _csp_problems(csp: str | None) -> list[str]:
    if csp is None:
        return ["CV response: no Content-Security-Policy header"]
    problems = [] if "frame-ancestors 'self'" in csp else ["CV response: CSP does not allow frame-ancestors 'self'"]
    if "object-src" in csp:
        problems.append("CV response: CSP restricts object-src (the PDF viewer needs it open)")
    return problems


def frame_problems(headers: Mapping[str, str], console: Sequence[str]) -> list[str]:
    """The CV response's frame, cache and type headers, and any framing refusal on the console."""
    h = _lower(headers)
    problems = [f"CV response: {message} (got {h.get(name)!r})"
                for name, ok, message in HEADER_RULES if not ok(h.get(name, ""))]
    problems += _csp_problems(_csp(h))
    return problems + [f"console: {line}" for line in console if any(r in line.lower() for r in REFUSALS)]


def page_header_problems(headers: Mapping[str, str]) -> list[str]:
    """The CV path's frame allowance stays on that path: the /credit page never carries it.
    No framing header (today) and v272's DENY / frame-ancestors 'none' (later) both pass."""
    h = _lower(headers)
    leaked = "(the CV path's frame allowance leaked to the page)"
    problems = [f"/credit page: X-Frame-Options is SAMEORIGIN {leaked}"] if (
        h.get("x-frame-options", "").strip().upper() == "SAMEORIGIN") else []
    if "frame-ancestors 'self'" in (_csp(h) or ""):
        problems.append(f"/credit page: CSP allows frame-ancestors 'self' {leaked}")
    return problems


def frame_url_problems(frame_url: str | None, is_pdf: bool | None) -> list[str]:
    """None for is_pdf means the frame could not be inspected: the screenshot decides."""
    if frame_url is None:
        return ["no CV preview iframe on /credit (no CV uploaded? run with --upload <pdf>)"]
    if frame_url.startswith("chrome-error:"):
        return ["the browser refused to show the CV in its frame"]
    if CV_PATH not in frame_url:
        return [f"the CV preview loaded {frame_url}, not {CV_PATH}"]
    return ["the CV preview frame holds no PDF viewer (try --headed)"] if is_pdf is False else []


def revalidation_problems(status: int) -> list[str]:
    return [] if status == 304 else [f"a repeat CV request with its ETag got HTTP {status}, not 304"]


def upload_problems(status: int) -> list[str]:
    return [] if status == 200 else [f"the CV upload was refused: HTTP {status}"]
```

Why each rule: a Chromium frame blocked by `X-Frame-Options: DENY` or `frame-ancestors 'none'`
lands on `chrome-error://chromewebdata/` and logs "Refused to display … in a frame"; `no-store`
would make the ETag useless (spec B6 "Caching"); an `object-src` restriction can stop the PDF
viewer (spec B6 "Framing"); a `SAMEORIGIN` or `frame-ancestors 'self'` on the `/credit` page would
mean the CV path's exception leaked beyond its path (B6: "that path alone"). The page verdict never
demands a v272 header: v272 is not on `main` when this plan runs.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_credit_pdf_check.py`
Expected: PASS, `0 failed`, `0 xfailed`.

```bash
python -m py_compile scripts/dev/credit_pdf_check.py
python scripts/dev/complexity_gate.py
```

Expected: both exit 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/credit_pdf_check.py tests/scripts/test_credit_pdf_check.py
git commit -m "feat(v275): credit PDF-render check -- header, frame and 304 verdicts" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-18b: PDF-render check — the Playwright loop and the CLI

**Model:** sonnet — a lazy Playwright loop and an argparse CLI on top of tested verdicts; the precedent (`guide_layout_check.py`'s `run_browser` / `main(argv, *, runner, env_path)`) is close.

**Files:**
- Modify: `scripts/dev/credit_pdf_check.py`
- Modify: `tests/scripts/test_credit_pdf_check.py`

**Interfaces:**
- Consumes: V275-18's verdicts and constants in the same module; `scripts/ops/admin_browser_probe.py` — `LoginFailed(Exception)`, `_login(context, base: str, credentials: tuple[str, str]) -> int` (POST `/api/v1/session` on the Playwright context; raises `LoginFailed("HTTP <n>")` or `LoginFailed("request error: <type>")`), `default_env_path() -> Path`, `load_credentials(env_path: Path) -> tuple[str, str]` (`.env`'s `ADMIN_USERNAME` / `ADMIN_PASSWORD`, raises `LoginFailed("ADMIN_USERNAME or ADMIN_PASSWORD missing from .env")`). Live only: V275-8 (cold `/credit`), V275-11c (iframe from `sm`), V275-7 (`POST /api/v1/credit/cv`).
- Produces (V275-20 and V275-21 run it):
  - `class CannotRun(Exception)`; `parse_args(argv) -> argparse.Namespace`; `run_browser(args, credentials: tuple[str, str] | None) -> list[str]`; `main(argv: Sequence[str] | None = None, *, runner=None, env_path=None) -> int` — exit 0 clean, 1 problems, 2 cannot run.
  - CLI: `--base URL` (default `http://localhost:1234`), `--upload PATH` (signs in as the admin from `.env` inside the script, never printed; uploads the PDF; then also checks the signed-in page), `--out DIR` (screenshots, default `logs/v275-pdf-check`), `--headed` (fallback when headless Chromium has no PDF viewer).

**Ledger correction.** The ledger row gave `--base` a default of `http://127.0.0.1:5000`; the admin
listens on `ADMIN_PORT`, default **1234** (`admin_ui.py` docstring; `layout-audit-lib.mjs`
`DEFAULTS.base`), so the default is `http://localhost:1234`. No other task consumes the default.

The loop opens `/credit` logged out at 1440 px, records the CV response's headers (the iframe's own
navigation, URL containing `/api/v1/credit/cv`) and the console, inspects the iframe's document,
saves a full-page screenshot, and repeats the CV request with its ETag to prove the 304. Headless
Chromium must be the "new headless" build to carry the PDF viewer, hence `channel="chromium"`;
`--headed` is the fallback.

- [ ] **Step 1: Write the failing CLI tests**

Append to `tests/scripts/test_credit_pdf_check.py`:

```python
USER, PASSWORD = "user-secret-1", "pw-secret-2"


def test_parse_args_defaults():
    args = cpc.parse_args([])
    assert args.base == "http://localhost:1234"
    assert args.upload is None and args.headed is False
    assert args.out == ROOT / "logs" / "v275-pdf-check"


def test_main_passes_with_no_problems_and_never_imports_playwright(tmp_path, capsys):
    seen = []
    code = cpc.main(["--out", str(tmp_path)], runner=lambda args, creds: seen.append(creds) or [])
    assert code == 0 and seen == [None]
    assert "credit pdf check: PASS" in capsys.readouterr().out
    assert "playwright" not in sys.modules


def test_main_lists_problems_and_exits_1(tmp_path, capsys):
    code = cpc.main(["--out", str(tmp_path)], runner=lambda args, creds: ["one", "two"])
    out = capsys.readouterr().out
    assert code == 1 and "- one\n- two\n" in out and "FAIL, 2 problems" in out


def test_upload_loads_the_admin_from_env_and_never_prints_it(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text(f"ADMIN_USERNAME={USER}\nADMIN_PASSWORD={PASSWORD}\n", encoding="utf-8")
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    seen = []
    code = cpc.main(["--upload", str(pdf), "--out", str(tmp_path)], env_path=env,
                    runner=lambda args, creds: seen.append((args.upload, creds)) or ["bad"])
    captured = capsys.readouterr()
    assert code == 1 and seen == [(pdf, (USER, PASSWORD))]
    assert USER not in captured.out + captured.err and PASSWORD not in captured.out + captured.err


@pytest.mark.parametrize("env_text, make_pdf, message", [
    ("ADMIN_USERNAME=only\n", True, "ADMIN_USERNAME or ADMIN_PASSWORD missing"),
    (f"ADMIN_USERNAME={USER}\nADMIN_PASSWORD={PASSWORD}\n", False, "no such file"),
])
def test_main_cannot_run_without_credentials_or_the_file(tmp_path, capsys, env_text, make_pdf, message):
    env = tmp_path / ".env"
    env.write_text(env_text, encoding="utf-8")
    pdf = tmp_path / "cv.pdf"
    if make_pdf:
        pdf.write_bytes(b"%PDF-1.4")
    code = cpc.main(["--upload", str(pdf)], env_path=env, runner=lambda *_: pytest.fail("ran"))
    err = capsys.readouterr().err
    assert code == 2 and message in err and PASSWORD not in err


def test_a_runner_that_cannot_start_exits_2(capsys):
    def runner(args, creds):
        raise cpc.CannotRun("playwright is not installed")
    assert cpc.main([], runner=runner) == 2
    assert "cannot run: playwright is not installed" in capsys.readouterr().err
```

(The "never imports playwright" assertion rides inside a `main` test on purpose: a stand-alone copy
of `test_importing_..._does_not_import_playwright` would be a third member of the pair
`tests/.audit-keep.toml` already lists.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_credit_pdf_check.py`
Expected: FAIL — `AttributeError: module 'credit_pdf_check' has no attribute 'parse_args'` (and `main`, `CannotRun`); V275-18's tests still pass.

- [ ] **Step 3: Add the loop and the CLI**

In `scripts/dev/credit_pdf_check.py`:

1. In the docstring, replace the line `This section holds the pure verdicts; the browser loop and the CLI follow it.` with:

```text
    python scripts/dev/credit_pdf_check.py [--base http://localhost:1234]
        [--upload path/to/cv.pdf] [--out logs/v275-pdf-check] [--headed]

It opens /credit logged out at 1440 px (the CV preview iframe exists from 640 px) and saves a
full-page screenshot per view in --out for a human look. --upload signs in as the admin
(.env ADMIN_USERNAME / ADMIN_PASSWORD, loaded in this process and never printed;
admin_browser_probe.load_credentials), uploads the file, and checks the signed-in page too.
Playwright is imported lazily, so the verdicts import and test without it.
Exit 0 clean, 1 problems found, 2 cannot run.
```

2. Replace the line `from typing import Mapping, Sequence` with:

```python
import argparse
import sys
from pathlib import Path
from typing import Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

from admin_browser_probe import LoginFailed, _login, default_env_path, load_credentials  # noqa: E402

DEFAULT_BASE = "http://localhost:1234"
DEFAULT_OUT = ROOT / "logs" / "v275-pdf-check"
RENDER_WAIT_MS = 3000
_IS_PDF_JS = ("() => document.contentType === 'application/pdf'"
              " || !!document.querySelector('embed[type=\"application/pdf\"]')")


class CannotRun(Exception):
    """The check could not start (Playwright or Chromium missing, a missing file)."""
```

3. Append to the end of the file:

```python


# --- browser loop ------------------------------------------------------------

def _launch(playwright, headed: bool):
    try:  # the "chromium" channel is the new headless build, which carries the PDF viewer
        return playwright.chromium.launch(headless=not headed, channel="chromium")
    except Exception as exc:  # noqa: BLE001 -- Playwright's Error: reported, not a crash
        raise CannotRun(f"cannot start Chromium ({type(exc).__name__}); "
                        "run: python -m playwright install chromium") from None


def _new_context(browser):
    return browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, service_workers="block")


def _upload(context, base: str, path: Path) -> list[str]:
    response = context.request.post(f"{base}{CV_PATH}", multipart={
        "file": {"name": path.name, "mimeType": "application/pdf", "buffer": path.read_bytes()}})
    return upload_problems(response.status)


def _preview(page) -> tuple[str | None, bool | None]:
    frame_box = page.locator(PREVIEW).first
    try:
        frame_box.wait_for(state="attached", timeout=15_000)
    except Exception:  # noqa: BLE001 -- Playwright's TimeoutError: no iframe on the page
        return None, None
    page.wait_for_timeout(RENDER_WAIT_MS)
    frame = frame_box.element_handle().content_frame()
    if frame is None:
        return None, None
    try:
        return frame.url, bool(frame.evaluate(_IS_PDF_JS))
    except Exception:  # noqa: BLE001 -- the viewer's document may refuse inspection
        return frame.url, None


def _view(page, base: str, out: Path, label: str) -> tuple[list[str], str | None]:
    """Problems seen on /credit, and the CV's ETag for the revalidation check."""
    console: list[str] = []
    seen: dict = {}
    page.on("console", lambda message: console.append(message.text))
    page.on("response", lambda r: seen.setdefault("cv", r) if CV_PATH in r.url else None)
    document = page.goto(f"{base}{CREDIT_PATH}", wait_until="load")
    problems = page_header_problems(document.all_headers() if document else {})
    frame_url, is_pdf = _preview(page)
    page.screenshot(path=str(out / f"credit-pdf-{label}@{WIDTH}.png"), full_page=True)
    if "cv" not in seen:
        return problems + frame_url_problems(frame_url, is_pdf), None
    headers = seen["cv"].all_headers()
    return problems + frame_problems(headers, console) + frame_url_problems(frame_url, is_pdf), headers.get("etag")


def _check(browser, base: str, args, credentials: tuple[str, str] | None) -> list[str]:
    problems: list[str] = []
    if args.upload:
        admin = _new_context(browser)
        _login(admin, base, credentials)
        problems += _upload(admin, base, args.upload)
        problems += [f"signed in: {p}" for p in _view(admin.new_page(), base, args.out, "admin")[0]]
    anonymous = _new_context(browser)
    found, etag = _view(anonymous.new_page(), base, args.out, "anonymous")
    problems += [f"logged out: {p}" for p in found]
    if etag:
        again = anonymous.request.get(f"{base}{CV_PATH}", headers={"If-None-Match": etag})
        problems += revalidation_problems(again.status)
    return problems


def run_browser(args, credentials: tuple[str, str] | None) -> list[str]:
    try:
        from playwright.sync_api import sync_playwright  # lazy: not a declared dependency
    except ImportError:
        raise CannotRun("playwright is not installed") from None
    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = _launch(playwright, args.headed)
        try:
            return _check(browser, args.base.rstrip("/"), args, credentials)
        finally:
            browser.close()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Credit page PDF-render check (v275, spec v274 B6).")
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--upload", type=Path, default=None, help="PDF to upload as the admin first")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="screenshot directory")
    parser.add_argument("--headed", action="store_true", help="show the browser (headless lacks a PDF viewer)")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None, *, runner=None, env_path=None) -> int:
    args = parse_args(argv)
    try:
        if args.upload and not args.upload.is_file():
            raise CannotRun(f"no such file: {args.upload}")
        credentials = load_credentials(env_path or default_env_path()) if args.upload else None
        problems = (runner or run_browser)(args, credentials)
    except (LoginFailed, CannotRun) as exc:
        print(f"credit pdf check: cannot run: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"- {problem}")
    verdict = "PASS" if not problems else f"FAIL, {len(problems)} problems"
    print(f"credit pdf check: {verdict} -> screenshots in {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
```

`--upload` checks the file before loading credentials, so a mistyped path never touches `.env`;
`LoginFailed` messages are an HTTP status, a type name or the missing-key line, never a credential.
The page's `response` listener keeps the **first** CV response (the iframe's navigation; the PDF
viewer may issue range requests after it). With no iframe (no CV uploaded) the header rules are
skipped and the single "no CV preview iframe" verdict names the fix.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_credit_pdf_check.py`
Expected: PASS, `0 failed`, `0 xfailed`.

```bash
python -m py_compile scripts/dev/credit_pdf_check.py
python scripts/dev/complexity_gate.py
python scripts/dev/credit_pdf_check.py --help
```

Expected: exit 0 for all three; `--help` lists `--base`, `--upload`, `--out`, `--headed`. The live
run is V275-20's (it needs the merged app and a running admin).

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/credit_pdf_check.py tests/scripts/test_credit_pdf_check.py
git commit -m "feat(v275): credit PDF-render check -- Playwright loop and CLI" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-19: DEPLOY_HETZNER "Rolling back past v275" paragraph

**Model:** haiku — one runbook paragraph with its exact text given here, plus a pinning test.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (`## Rolling back`, a new paragraph directly above `**Rolling back past v255: downgrade first, from the new image.**`)
- Modify: `tests/rollback/test_rollback_to_shape.py` (suite `rollback`; one new test)

**Interfaces:**
- Consumes: V275-2's revision file `swingbot/core/db/migrations/versions/v275_001_credit.py` (its `down_revision` is decided at implementation, so the paragraph reads it from the file instead of naming it) and tables `credit_profile`, `credit_cv`; no `ROLLBACK_SAFE` (Global Constraints).
- Produces: the runbook paragraph V275-21's close-out and any later rollback rely on. Headings `## Rolling back` and `### After every deploy or rollback` stay untouched (`test_rollback_to_shape.py` splits on them).

Spec B8 and "Brief-time corrections": an image built before v275 does not know `v275_001`, so
`deploy.sh` aborts before `up`; the downgrade drops the partner's profile and CV bytes, which exist
nowhere else. The code-only `/rollback` is not that path: `create_table` scans safe (no `ROLLBACK_SAFE`
needed), so it crosses the revision and leaves both tables for older code to ignore. A manual
`alembic downgrade` is what drops them, so the way back that downgrades is:
dump both tables on the VM, downgrade from the new image, deploy the old image; and after a later
re-upgrade, `pg_restore --data-only`. The dump is custom format (`-Fc`) because `pg_restore` does not
read plain SQL. Commands go through `scripts/ops/ssh-hetzner.sh` (CLAUDE.md) and carry a `<date>`
placeholder, never `$(date)`: the wrapper expands `$()` locally.

- [ ] **Step 1: Write the failing test**

Append to `tests/rollback/test_rollback_to_shape.py`:

```python
def _paragraph(doc: str, opening: str) -> str:
    """The bold-led paragraph group under `## Rolling back` that starts with `opening`."""
    image = doc.split("\n## Rolling back\n", 1)[1].split("\n### After every deploy or rollback", 1)[0]
    return image.split(opening, 1)[1].split("\n**Rolling back past", 1)[0]


def test_the_deploy_doc_rolls_back_past_v275_by_dumping_the_credit_tables_first():
    """v275 (spec v274 B8): the downgrade drops the profile and CV, so dump, downgrade, restore."""
    doc = DEPLOY_DOC.read_text(encoding="utf-8")
    assert doc.index("**Rolling back past v275") < doc.index("**Rolling back past v255")
    text = _paragraph(doc, "**Rolling back past v275")
    dump = text.index("pg_dump -U swingbot -d swingbot -Fc -t credit_profile -t credit_cv")
    downgrade = text.index("alembic downgrade <that down_revision>")
    restore = text.index("pg_restore -U swingbot -d swingbot --data-only")
    assert dump < downgrade < restore
    assert "v275_001_credit.py" in text and "ROLLBACK_SAFE" in text
    assert "scans safe" in text and "unsafe" not in text   # /rollback crosses v275_001
    assert "scripts/ops/ssh-hetzner.sh" in text and "$(" not in text
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_to_shape.py`
Expected: FAIL — `ValueError: substring not found` (no v275 paragraph yet); every existing test in the file passes.

- [ ] **Step 3: Add the paragraph**

In `docs/deploy/DEPLOY_HETZNER.md`, under `## Rolling back`, insert directly above the line
`**Rolling back past v255: downgrade first, from the new image.** The newest` (that is, after the
"Find the tag under **your profile → Packages …**" paragraph and its blank line):

```markdown
**Rolling back past v275: dump the Credit page, then downgrade from the new image.**
An image older than v275 does not know `v275_001` (the `credit_profile` and
`credit_cv` tables), so the image-only path above aborts before `up`. The
code-only `/rollback` needs none of this: the revision is `create_table` only,
scans safe and declares no `ROLLBACK_SAFE`, so `/rollback` crosses it and
leaves both tables in place for older code to ignore. A manual `alembic
downgrade` drops the partner's profile and uploaded CV, which exist nowhere
else, so dump them first. From the image that is still running, dump both
tables to a file on the VM, read the revision's parent, then downgrade:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db pg_dump -U swingbot -d swingbot -Fc -t credit_profile -t credit_cv > backups/credit-<date>.dump"
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -n '^down_revision' swingbot/core/db/migrations/versions/v275_001_credit.py"
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade <that down_revision>"

Check `alembic history` first: a revision stacked on `v275_001` later is rolled
back too. Then deploy the older tag as above. After rolling forward again (the
next v275-or-later deploy re-creates both tables empty), put the profile and CV
back:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db pg_restore -U swingbot -d swingbot --data-only < backups/credit-<date>.dump"

The restore needs empty tables: if the profile was saved or a CV uploaded after
the roll forward, the single `id = 1` row makes it fail; keep the newer row or
delete it first. Nothing else reads these tables, so no other step applies, and
`scripts/ops/rollback_to.sh` needs none (PITR restores the database at the
target's own revision).
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_to_shape.py`
Expected: PASS, `0 failed`, `0 xfailed` (the existing `test_the_deploy_doc_names_the_key_removal_in_both_rollback_sections` still passes: both headings it splits on are unchanged).

- [ ] **Step 5: Commit**

```bash
git add docs/deploy/DEPLOY_HETZNER.md tests/rollback/test_rollback_to_shape.py
git commit -m "docs(v275): rolling back past v275 -- dump the credit tables, downgrade, restore" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-20: Layout audit and PDF-render check at 390/768/1440 and 1023/1024

**Model:** sonnet — a browser verification run with judgement on findings; any fix goes back into the owning task's files.

**Files:**
- No planned file changes. A finding is fixed in the file that causes it — `workspaces/credit/credit.component.scss` / `credit.ts` for the page and CV card (V275-11b/11c/15d/16c), `credit-edit-form.*` for the form (V275-15b/15c), `cv-upload.*` (V275-16b), `public-credit.*` (V275-12b), `shell/shell.html` / `shell.component.scss` for the rail foot (V275-14), `shell/login/login.*` (V275-13b), `swingbot/admin/api_v1/credit.py` (`CV_HEADERS`) for the CV headers (V275-5) — with that task's tests updated in the same commit. Never add a `/credit` finding to `frontend/scripts/layout-audit.allow.json` (it takes only canvas/third-party chart internals and browser-native parts).
- Run outputs go to `logs/v275-audit/` (ignored by git: `.gitignore` `logs/`).

**Interfaces:**
- Consumes: everything V275-1..19 produced, in particular V275-17b's CLI (`--session admin|viewer|anonymous`; finding keys `/credit`, `Credit — edit`, `/credit [viewer]`, `/credit [anonymous]`; the viewer run reads `AUDIT_VIEWER_USERNAME` / `AUDIT_VIEWER_PASSWORD` from the process environment, else `.env`, and never prints them; the anonymous run uses a fresh profile per width and exits 2 if it finds a session; `CREDIT_EDIT_CLICK = '[data-testid="credit-edit"], [data-testid="credit-add-details"]'`), V275-18b's `scripts/dev/credit_pdf_check.py` (`--base`, `--upload`, `--out`, `--headed`), V275-11c's test ids `credit-cv`, `cv-preview`.
- Produces: the audit verdict the panel and the close-out (V275-21) rely on.

Spec B7 and "Widths and the layout gate": `/credit` logged out, as viewer and as admin (view **and**
edit form) at 390, 768, 1440 and the 1023/1024 rail transition, plus the Playwright PDF-render
check against the headers live today (B6; v275 ships ahead of v272, so the page carries no framing
header and the CV path carries its own set). The admin run visits every route (the rail foot changed on all
of them: V275-14); the viewer and anonymous runs visit `/credit` only (`routesFor(session)`). A
viewer account must exist before the viewer run (index `## Handoff`, part 5): Step 3 creates a
throwaway one on the local replica and Step 9 deletes it.

- [ ] **Step 1: Build and serve the merged branch locally**

1. Run `/replicate-prod-db` (the shared `swing-db` container, port 56789; never a per-task database).
2. `python -m alembic upgrade head` — the replica is at `v275_001` afterwards (`python -m alembic current` prints it).
3. Build and put the bundle where `admin_ui.py` serves it (the stale-bundle trap: `npm run build` writes `dist/`, the server reads `swingbot/admin/static/app`):

```bash
cd frontend && npm run build && cd ..
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

4. In a worktree, check `.env`'s `DATABASE_URL` points at the local replica (`.env` wins over the process environment); never print its value.
5. Start the admin in the background: `python admin_ui.py` (port 1234). Note its process id; Step 9 stops only that one.
6. Confirm the served bundle is the new one: the `main-*.js` name in `curl -s http://localhost:1234/ | grep -o 'main-[A-Z0-9]*\.js'` equals the file in `frontend/dist/frontend/browser/`.
7. Sign the audit's admin profile in once (credentials loaded from `.env` inside the script, never echoed): `node frontend/scripts/browse.mjs login --base http://localhost:1234`.

- [ ] **Step 2: Cold loads and the public reads (spec B1, B5)**

```bash
for p in /credit /credit/ /api/v1/credit /api/v1/credit/cv; do
  printf '%s %s\n' "$p" "$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:1234$p")"
done
curl -s -o /dev/null -w '%{http_code}\n' -X PUT -H 'Content-Type: application/json' -d '{}' http://localhost:1234/api/v1/credit
```

Expected: `/credit` and `/credit/` `200` (index.html, V275-8); `/api/v1/credit` `200` anonymously;
`/api/v1/credit/cv` `404` while no CV is stored (`200` if one is); the anonymous `PUT` `401`.

**Empty state (only if the replica's tables are empty, i.e. `curl -s http://localhost:1234/api/v1/credit` shows `"name": null` and `"has_cv": false`):** audit the logged-out empty page before seeding it:

```bash
node frontend/scripts/layout-audit.mjs --session anonymous --base http://localhost:1234 --widths 390,768,1440 --out logs/v275-audit/anonymous-empty
```

Expected: exit 0 ("This page has not been filled in yet", Sign in, no sideways scroll).

- [ ] **Step 3: Seed a worst-case profile and a throwaway viewer**

Long unbroken email and URLs, eight links and a multi-line bio exercise `overflow-wrap: anywhere`
and the 44 px targets. Run from the worktree root; the admin is signed in over a session cookie
(`.env` credentials loaded inside the script, never printed); the viewer's random password goes
only to `logs/v275-audit/viewer.env` (git-ignored, deleted in Step 9):

```bash
mkdir -p logs/v275-audit
python - <<'PY'
import http.cookiejar, json, secrets, sys, urllib.request
sys.path.insert(0, "scripts/ops")
from admin_browser_probe import default_env_path, load_credentials

BASE = "http://localhost:1234/api/v1"
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def call(method, path, body):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with opener.open(req) as response:
        return response.status, json.loads(response.read() or b"{}")

user, password = load_credentials(default_env_path())
print("admin session", call("POST", "/session", {"username": user, "password": password})[0])
url = "https://github.com/an-unusually-long-organisation-name/an-even-longer-repository-name-without-breaks"
profile = {
    "name": "Alexandria Montgomery-Fitzgerald",
    "headline": "Software engineer building trading tools, data pipelines and the screens people read them on",
    "location": "Berlin, Germany",
    "bio": "First paragraph of a longer biography.\n\nSecond paragraph, after a blank line.\nA third line.",
    "email": "a.very.long.mailbox.name.without.any.breaks@an-unusually-long-subdomain.example-company.com",
    "phone": "+49 (0) 30 1234 5678",
    "links": [{"label": f"A forty-character link label number {i}", "url": f"{url}-{i}"} for i in range(8)],
}
print("profile", call("PUT", "/credit", profile)[0])
viewer_password = secrets.token_urlsafe(18)
status, row = call("POST", "/users", {"username": "v275-audit-viewer", "password": viewer_password})
with open("logs/v275-audit/viewer.env", "w", encoding="utf-8") as fh:
    fh.write(f"AUDIT_VIEWER_USERNAME=v275-audit-viewer\nAUDIT_VIEWER_PASSWORD={viewer_password}\n"
             f"V275_VIEWER_ID={row['id']}\n")
print("viewer", status)
PY
python -c "import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt; f = plt.figure(figsize=(8.27, 11.69)); f.text(0.1, 0.9, 'v275 test CV', fontsize=24); f.text(0.1, 0.8, 'Layout audit fixture, not a real CV.'); f.savefig('logs/v275-audit/test-cv.pdf')"
```

Expected: `admin session 200`, `profile 200`, `viewer 201`; `logs/v275-audit/test-cv.pdf` starts
with `%PDF-`. A `409` on the viewer means a run before this one left it: delete it as in Step 9,
then rerun this step.

- [ ] **Step 4: PDF-render check (spec B6)**

```bash
python scripts/dev/credit_pdf_check.py --base http://localhost:1234 --upload logs/v275-audit/test-cv.pdf --out logs/v275-audit/pdf
```

Expected: exit 0, `credit pdf check: PASS`. Then look at `logs/v275-audit/pdf/credit-pdf-anonymous@1440.png`
and `credit-pdf-admin@1440.png` with the Read tool: the CV card shows the PDF viewer with the test
page, not a grey "refused to connect" box. If the only problem is
`the CV preview frame holds no PDF viewer`, rerun with `--headed`; a pass there means headless
Chromium lacks the viewer, not that the page is wrong — record which mode passed. Any header problem
is a V275-5 defect: fix it there with its test.

- [ ] **Step 5: Admin audit — every route, `/credit` and `Credit — edit`, at the three widths**

```bash
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,768,1440 --out logs/v275-audit/admin
```

Expected: exit 0, no finding on any route (39 entries). It takes several minutes: run it in the
background and wait for it to exit. Pay particular attention to `/credit` and `Credit — edit` (the
form opened by Edit, eight link rows) and to the `rail-label` check (Credit at the rail foot before
System, at 768 and 1440).

- [ ] **Step 6: Admin audit — the 1023/1024 rail transition**

```bash
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 1023,1024 --out logs/v275-audit/admin-transition
```

Expected: exit 0. At 1024 the two-column Credit layout starts (identity + contact left, CV right);
at 1023 it is one column. Then look at the page and the rail foot yourself:

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v275-audit/rail --path /credit --widths 1024,1440 --clip "nav.rail"
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v275-audit/cv --path /credit --widths 390,768,1023,1024 --clip '[data-testid="credit-cv"]'
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v275-audit/more --path /credit --widths 390 --click 'sb-phone-tab-bar button[aria-haspopup="dialog"]' --clip '[role="dialog"][aria-label="More"]'
```

Expected: the rail foot shows Credit (person icon, lit on `/credit`) then System, the version hint
below, nothing overlapping; the CV card has **no** iframe at 390 (Download CV and Open in new tab
only) and the iframe from 768 up, never wider than the card; the More sheet lists Credit before
System, each row at least 44 px tall. Every `.txt` beside the shots reads `page-scroll-x: 0`.

- [ ] **Step 7: Viewer audit — `/credit [viewer]`**

```bash
set -a; . logs/v275-audit/viewer.env; set +a
node frontend/scripts/layout-audit.mjs --session viewer --base http://localhost:1234 --widths 390,768,1440 --out logs/v275-audit/viewer
node frontend/scripts/layout-audit.mjs --session viewer --base http://localhost:1234 --widths 1023,1024 --out logs/v275-audit/viewer-transition
```

(Both lines in one Bash call: shell state does not persist between calls.) Expected: exit 0 for both;
no Edit, no upload control; the viewer's rail foot holds Credit alone (the `rail-label` check
passes on it).

- [ ] **Step 8: Logged-out audit — `/credit [anonymous]`**

```bash
node frontend/scripts/layout-audit.mjs --session anonymous --base http://localhost:1234 --widths 390,768,1440 --out logs/v275-audit/anonymous
node frontend/scripts/layout-audit.mjs --session anonymous --base http://localhost:1234 --widths 1023,1024 --out logs/v275-audit/anonymous-transition
```

Expected: exit 0 for both: the bare layout (site name, **Sign in**), the filled profile, the CV
card, no shell (no rail, no tape, no dock), no sideways scroll, every target at least 44 px up to 1023.

- [ ] **Step 9: Clean up what this task created, then record the verdict**

Delete the throwaway viewer and clear the seeded rows **on the local replica only** (a seeded
`id = 1` row would otherwise shadow production's row at the next `/replicate-prod-db` top-up):

```bash
python - <<'PY'
import http.cookiejar, json, sys, urllib.request
sys.path.insert(0, "scripts/ops")
from admin_browser_probe import default_env_path, load_credentials
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from swingbot import config

viewer_id = dict(line.split("=", 1) for line in open("logs/v275-audit/viewer.env", encoding="utf-8").read().split())["V275_VIEWER_ID"]
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
user, password = load_credentials(default_env_path())
login = urllib.request.Request("http://localhost:1234/api/v1/session", method="POST", headers={"Content-Type": "application/json"},
                               data=json.dumps({"username": user, "password": password}).encode())
opener.open(login).close()
print("viewer deleted", opener.open(urllib.request.Request(f"http://localhost:1234/api/v1/users/{viewer_id}", method="DELETE")).status)
url = make_url(config.DATABASE_URL)
if url.host not in ("localhost", "127.0.0.1") or url.port != 56789:
    sys.exit("DATABASE_URL is not the local replica: credit rows left alone")
with create_engine(url).begin() as conn:
    conn.execute(text("DELETE FROM credit_profile"))
    conn.execute(text("DELETE FROM credit_cv"))
print("credit tables cleared on the local replica")
PY
rm -f logs/v275-audit/viewer.env
```

Stop only the `admin_ui.py` process Step 1 started (by its id), and confirm no Chromium the runs
started is left behind (memory: orphaned probe browsers once overloaded production; on Windows check
with PowerShell `Get-Process chrome, chromium -ErrorAction SilentlyContinue` and stop only those
this task launched).

No commit unless a finding was fixed; a fix is committed with the owning task's tests:

```bash
git add <the fixed file> <its spec or test>
git commit -m "fix(v275): <what the audit found> at <width>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

After any fix, rerun only the audit step that found it. Report to the controller for V275-21: the
exit codes of Steps 4–8 (and the empty-state run if it ran), whether the PDF check passed headless
or only `--headed`, and what the Step 6 shots showed.

### Task V275-21: Panel and close-out

**Model:** sonnet — the `/panel` and `/close-out` rituals plus a read-only production check, with every decision stated here.

**Files:**
- Modify: `VERSION.json` (the `ui` and `bot` lines and both `*_updated` stamps)
- Regenerate: `swingbot/admin/version_history.json` (`python scripts/dev/build_version_matrix.py`)
- Modify: `docs/superpowers/specs/2026-12-15-v274-credit-page-and-guide-nav-design.md` (a `## Results (Plan B)` section)
- Move: every `docs/superpowers/plans/2026-12-15-v275-credit-page_*.md` into `docs/superpowers/plans/implemented/`; the spec into `docs/superpowers/specs/implemented/` **only if** Plan A has closed (Step 7)
- Delete: `.superpowers/ctx/2026-12-15-v275-credit-page/` in the main checkout (untracked)

**Interfaces:**
- Consumes: V275-1..20 merged to `main`; V275-20's verdict (exit 0 for every audit and the PDF check); V275-18b's `scripts/dev/credit_pdf_check.py`; V275-17b's `--session anonymous`; V275-19's runbook paragraph.
- Produces: the release (`ui` minor, `bot` minor) and the closed plan.

- [ ] **Step 1: Gate**

Every task V275-1..20 is merged to `main` (`git log --oneline main | grep "v275"` shows each task's
commit; derive it from git, never from checkboxes). The CI run for the last push is green
(`0 failed`, `0 xfailed`) — watch it and fix failing tests until green (`working-conventions.md`
§ Pipeline watch). CI skips DB tests (memory: no `TEST_DATABASE_URL` there), so confirm the storage
tests ran locally green in V275-2/-3 (`python scripts/dev/testrun.py file tests/db/test_v275_credit_schema.py`
and `... tests/db/test_v275_credit_repository.py` after `/replicate-prod-db`, reported as **passed**,
not skipped). V275-20 reported exit 0 for Steps 4–8.

- [ ] **Step 2: Panel (`/close-out` Step 2)**

The spec carries `**Panel:** ux-designer, staff-engineer`. Run:

```text
/panel ux-designer,staff-engineer <the plan's full diff: git diff <merge-base of the v275 branch>..main> plus V275-20's verdict
```

(`<merge-base>` = `git merge-base main <the v275 branch>` before its merge, or the first v275 merge's
first parent.) Point the ux-designer at the screenshots under `logs/v275-audit/` and the staff-engineer
at `swingbot/admin/access.py` (`PUBLIC_READS`), `api_v1/credit.py` (`CV_HEADERS`), the
revision `v275_001_credit.py` and the DEPLOY_HETZNER paragraph. Fix each BLOCKING finding in the
owning task's files (with tests) and rerun only the check it touches; an unresolved BLOCKING finding
stops the close-out here. Record ADVISORY findings in Step 5's Results.

- [ ] **Step 3: Resolve the bump from disk and release (`/close-out` Steps 3–4)**

Read `VERSION.json` now — never this plan's header, never memory. The plan's `Bump:` is **ui minor ·
bot minor**: increment each line's middle part and zero its patch, applied to what is on disk (at
writing it read `ui 1.61.0`, `bot 2.24.2`; Plan A released before this plan (v272 ships after it), so
expect both to have moved). Set `ui_updated` and `bot_updated` to now in the file's format (`YYYY-MM-DD HH-MM-SS`,
Berlin time; Git Bash has no timezone data, so compute it from `date -u` plus the current Berlin
offset, +1 h in winter).

Why both: `ui` gains a page reachable from the rail foot and logged out, plus the login view's link;
`bot` gains two public reads, two admin writes and two tables through one revision. No alert, plan,
trade or sizing change, so neither is a major.

```bash
git add VERSION.json
git commit -m "release(ui,bot): ui <new ui>, bot <new bot> -- Credit page: author details, contact and CV, public at /credit (v275)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui,bot): ui <new ui>, bot <new bot> -- Credit page: author details, contact and CV, public at /credit (v275)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Two commits, bump then regenerate, in that order. If the work delivered a different level than
predicted, amend the plan header's `Bump:` in the release commit and say why in one clause
(`/close-out` Step 5).

- [ ] **Step 4: Push, deploy and check production (spec B8)**

Push `main` and watch the CI run through its deploy job until green; fix failing tests until green.
Nothing on the VM changes by hand and no `.env` key is added (B8). Then, read-only (standing
permission; through `scripts/ops/ssh-hetzner.sh` only):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic current"
curl -s -o /dev/null -w '%{http_code}\n' https://bomeo-capital.com/credit
curl -s https://bomeo-capital.com/api/v1/credit
```

Expected: `alembic current` names `v275_001` (head); `/credit` `200`; the API answers the empty
shape (`"name": null`, `"links": []`, `"has_cv": false`) — an empty table is a measured answer.

Ask the partner with `AskUserQuestion` (one question; recommended option first): "Production is on
v275. Fill the Credit profile and upload your CV from the admin account (bomeo-capital.com/credit →
Add your details, Upload new CV), then tell me" — options **Done, both are in** / **Later — keep the
plan open**. On **Later**, add a dated line to the index's `## Handoff` ("V275-21 waits at Step 4:
profile/CV not yet on production"), commit it, and stop; resume from this step.

Once both are in, the logged-out check at the three widths (B8):

```bash
python scripts/dev/credit_pdf_check.py --base https://bomeo-capital.com --out logs/v275-prod/pdf
node frontend/scripts/layout-audit.mjs --session anonymous --base https://bomeo-capital.com --widths 390,768,1440 --out logs/v275-prod/anonymous
```

Expected: both exit 0 (the PDF check runs logged out, no `--upload`: it never writes to production;
the anonymous audit visits `/credit` only). Look at `logs/v275-prod/pdf/credit-pdf-anonymous@1440.png`
and the audit's `credit-anonymous@390.png` / `@768` / `@1440` shots with the Read tool. Afterwards
confirm no Chromium these runs started is left running. A failure here is a production incident:
run the `prod-incident` skill first.

- [ ] **Step 5: Record the results in the spec**

Append to `docs/superpowers/specs/2026-12-15-v274-credit-page-and-guide-nav-design.md`:

```markdown
## Results (Plan B, v275)

- Released as ui <new ui> · bot <new bot> on <YYYY-MM-DD>; revision `v275_001` live on production.
- Local layout audit (V275-20): admin 390/768/1440 and 1023/1024 exit <code>; viewer exit <code>;
  logged out exit <code>; PDF-render check <PASS headless | PASS only --headed>.
- Production (V275-21): `credit_pdf_check.py` logged out exit <code>; `layout-audit --session anonymous`
  at 390/768/1440 exit <code>; profile and CV filled by the partner on <YYYY-MM-DD>.
- Panel (ux-designer, staff-engineer): <BLOCKING findings and their fixes, or "none">; advisories:
  <one line each, or "none">.
```

Fill every `<…>` from the runs above; nothing is left as a placeholder.

- [ ] **Step 6: Skills, docs and guide alignment (`/close-out` Step 5b)**

```bash
git grep -n -E "authGuard|EXEMPT_PATHS|PUBLIC_READS|frame-ancestors|layout-audit|every route|NAV_ENTRIES|ROUTES" -- .claude/skills .claude/agents AGENTS.md docs/claude
python scripts/dev/guide_sources.py <merge-base>..HEAD
```

Judge each hit against what v275 changed: `/credit` is the one unguarded route (every other route
keeps `canMatch: [authGuard]`); `access.PUBLIC_READS` (GET/HEAD on two paths) sits beside
`EXEMPT_PATHS`; only `GET /api/v1/credit/cv` sets its own framing and caching headers (`CV_HEADERS`; every other `/api/` response keeps `no-store`); the layout
audit takes `--session admin|viewer|anonymous` and ROUTES holds 39 entries; `NAV_ENTRIES` has nine
entries with Credit at the foot before System. Fix each stale skill or agent in a
`docs(skills): align <skill> with v275` commit, run `python scripts/dev/sync_codex.py` for
`.claude/skills|agents` edits, and mirror any `docs/claude/` change into `AGENTS.md` (condensed) in
the same commit. If `docs/claude/ui-design.md` names the layout-audit command for page checks, add
one line there: a public page is also audited with `--session anonymous` (and `--session viewer`
when the viewer sees it differently; viewer credentials in `AUDIT_VIEWER_USERNAME` /
`AUDIT_VIEWER_PASSWORD`). Then:

```bash
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
```

Expected: PASS. For each chapter `guide_sources.py` names, update it where reader-visible behaviour
changed and set `reviewed_for` to the new bot version (re-run `python scripts/dev/guide_anchors.py`
if a heading moved), or record `guide: no reader-visible change`. With no skill affected, record
`skills: none affected`.

- [ ] **Step 7: Move the documents (`/close-out` Step 6)**

```bash
git mv docs/superpowers/plans/2026-12-15-v275-credit-page_*.md docs/superpowers/plans/implemented/
ls docs/superpowers/plans/implemented/ | grep "2026-12-15-v274-guide-nav"
```

If the second command prints Plan A's file, nothing live builds from the spec any more: move it too
and re-point its references in the same commit (`document-lifecycle.md` § Fix the references):

```bash
git mv docs/superpowers/specs/2026-12-15-v274-credit-page-and-guide-nav-design.md docs/superpowers/specs/implemented/
git grep -n "2026-12-15-v274-credit-page-and-guide-nav-design" -- docs .claude swingbot tests
```

Update every hit that still points at `specs/` to the `specs/implemented/` path. If Plan A is still
live, leave the spec in place. Then:

```bash
python scripts/dev/plan_lint.py docs/superpowers/plans/implemented/2026-12-15-v275-credit-page_0-index.md
git commit -m "docs(v275): close out Plan B (Credit page)" -m "guide: <no reader-visible change | chapters updated>
skills: <none affected | aligned in their own commits>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Fill both lines from Step 6. Push and watch the run until green.

- [ ] **Step 8: Remove the worktree and the context packs (`/close-out` Step 7)**

Remove this plan's worktree and branch per `document-lifecycle.md` § Worktrees are named after the
plan, once its branch is merged: first `git rev-list --count main..<branch>` must print `0`; never
touch a branch whose name contains `backup` or starts with `stable-`. Then delete the untracked
context folder in the main checkout:

```bash
rm -rf .superpowers/ctx/2026-12-15-v275-credit-page
```

The gate (`/close-out`): no unresolved BLOCKING panel finding; skills and guide aligned or recorded;
`VERSION.json`, the regenerated history and the moved plan are all in the log; the worktree is gone;
no full-suite run after the clean merge (CI ran it).
