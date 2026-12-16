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
