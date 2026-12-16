"""v275 (spec v274 B6): the CV path alone may be framed by the site and is cached
privately with revalidation; every other path keeps no-store and gains no
framing allowance. v275 ships ahead of v272, so the exception is the view's own
header set; when v272 adds its global headers it must keep this file green."""
import hashlib

import pytest
from tests.admin.credit_fake import install_fake

PDF = b"%PDF-1.4\n% v275 header test\n%%EOF\n"
SHA = hashlib.sha256(PDF).hexdigest()
EXPECTED = {
    "Cache-Control": "private, no-cache",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Content-Security-Policy": "frame-ancestors 'self'",
}


@pytest.fixture
def fake(admin_app, monkeypatch):
    fake = install_fake(monkeypatch)
    fake.put_cv(PDF)
    return fake


def test_the_exception_is_exactly_the_b6_header_set(admin_app):
    from swingbot.admin.api_v1 import credit as credit_api

    assert credit_api.PDF_CSP == "frame-ancestors 'self'"
    assert credit_api.CV_HEADERS == EXPECTED
    assert "object-src" not in credit_api.PDF_CSP


@pytest.mark.parametrize("headers", [{}, {"If-None-Match": f'"{SHA}"'}], ids=["200", "304"])
def test_the_cv_may_be_framed_by_the_site_and_revalidated(client, fake, headers):
    r = client.get("/api/v1/credit/cv", headers=headers)
    assert r.status_code == (304 if headers else 200)
    for name, value in EXPECTED.items():
        assert r.headers[name] == value, name
    assert "Content-Security-Policy-Report-Only" not in r.headers
    assert r.headers["ETag"] == f'"{SHA}"'


def test_a_download_carries_the_same_exception(client, fake):
    r = client.get("/api/v1/credit/cv?download=1")
    assert r.headers["Content-Disposition"] == 'attachment; filename="CV.pdf"'
    for name, value in EXPECTED.items():
        assert r.headers[name] == value, name


@pytest.mark.parametrize("path", ["/api/v1/credit", "/api/v1/session"])
def test_every_other_path_keeps_no_store_and_no_frame_allowance(client, fake, path):
    r = client.get(path)
    assert r.status_code == 200
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers.get("X-Frame-Options") != "SAMEORIGIN"
    assert "frame-ancestors 'self'" not in r.headers.get("Content-Security-Policy", "")


def test_no_cv_is_a_plain_404_without_the_exception(client, admin_app, monkeypatch):
    install_fake(monkeypatch)                      # empty: no CV uploaded
    r = client.get("/api/v1/credit/cv")
    assert r.status_code == 404
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers.get("X-Frame-Options") != "SAMEORIGIN"
