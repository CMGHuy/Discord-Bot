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
