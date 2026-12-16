"""Credit page PDF-render check (v275 V275-18/18b; spec v274 B6, B7, B8).

Opens /credit in Chromium and checks that the browser's PDF viewer really renders the CV
inside the same-origin frame with the headers that are live: GET /api/v1/credit/cv alone
carries frame-ancestors 'self', X-Frame-Options SAMEORIGIN, Cache-Control "private, no-cache",
nosniff, an ETag and an inline disposition, and the /credit page around the frame never
inherits that allowance (no framing header today; v272's DENY / frame-ancestors 'none' once it
lands -- both pass). A repeat request with the ETag must answer 304.

    python scripts/dev/credit_pdf_check.py [--base http://localhost:1234]
        [--upload path/to/cv.pdf] [--out logs/v275-pdf-check] [--headed]

It opens /credit logged out at 1440 px (the CV preview iframe exists from 640 px) and saves a
full-page screenshot per view in --out for a human look. --upload signs in as the admin
(.env ADMIN_USERNAME / ADMIN_PASSWORD, loaded in this process and never printed;
admin_browser_probe.load_credentials), uploads the file, and checks the signed-in page too.
Playwright is imported lazily, so the verdicts import and test without it.
Exit 0 clean, 1 problems found, 2 cannot run.
"""
from __future__ import annotations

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
        from playwright.sync_api import Error, sync_playwright  # lazy: not a declared dependency
    except ImportError:
        raise CannotRun("playwright is not installed") from None
    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = _launch(playwright, args.headed)
        try:
            return _check(browser, args.base.rstrip("/"), args, credentials)
        except Error as exc:  # admin unreachable or a page that never loads; its text echoes the request
            raise CannotRun(f"the browser run failed ({type(exc).__name__})") from None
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
    except (LoginFailed, CannotRun, OSError) as exc:  # OSError: no .env to sign in from
        print(f"credit pdf check: cannot run: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"- {problem}")
    verdict = "PASS" if not problems else f"FAIL, {len(problems)} problems"
    print(f"credit pdf check: {verdict} -> screenshots in {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
