"""scripts/dev/credit_pdf_check.py: the v275 Playwright PDF-render check (V275-18/18b, spec v274 B6).

Only the Playwright loop goes without a unit test; every verdict the run prints comes
from the pure functions pinned here, and main() is driven through a fake runner (V275-18b).
"""
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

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


def test_an_unreachable_admin_exits_2_and_names_only_the_error_type(tmp_path, capsys, monkeypatch):
    class Error(Exception):
        """Stands in for playwright.sync_api.Error."""

    def goto(*_, **__):
        raise Error("net::ERR_CONNECTION_REFUSED request-text-3")

    closed = []
    page = SimpleNamespace(on=lambda *_: None, goto=goto)
    browser = SimpleNamespace(new_context=lambda **_: SimpleNamespace(new_page=lambda: page),
                              close=lambda: closed.append(True))
    chromium = SimpleNamespace(launch=lambda **_: browser)
    api = SimpleNamespace(Error=Error, sync_playwright=lambda: nullcontext(SimpleNamespace(chromium=chromium)))
    monkeypatch.setitem(sys.modules, "playwright", SimpleNamespace(sync_api=api))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)
    code = cpc.main(["--out", str(tmp_path)])
    err = capsys.readouterr().err
    assert code == 2 and closed == [True]
    assert "cannot run: the browser run failed (Error)" in err and "request-text-3" not in err


def test_upload_without_an_env_file_exits_2(tmp_path, capsys):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    code = cpc.main(["--upload", str(pdf)], env_path=tmp_path / "missing.env",
                    runner=lambda *_: pytest.fail("ran"))
    assert code == 2 and "credit pdf check: cannot run:" in capsys.readouterr().err
