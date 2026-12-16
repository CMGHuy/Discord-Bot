"""v275 (spec v274 B5, B7): /api/v1/credit -- the Credit page's API."""
import hashlib
from datetime import datetime

import pytest
from tests.admin.api_v1_contract import NULLABLE_STR, assert_error, assert_shape
from tests.admin.credit_fake import install_fake

from swingbot.admin import api_v1 as v1  # noqa: F401  (reload-safe import idiom)

PDF = b"%PDF-1.4\n% v275 api test\n%%EOF\n"
SHA = hashlib.sha256(PDF).hexdigest()
LINKS = [{"label": "GitHub", "url": "https://github.com/example"}]
CV_SHAPE = {"has_cv": bool, "uploaded_at": NULLABLE_STR, "size_bytes": (int, type(None))}
CREDIT_SHAPE = {"name": NULLABLE_STR, "headline": NULLABLE_STR, "location": NULLABLE_STR,
                "bio": NULLABLE_STR, "email": NULLABLE_STR, "phone": NULLABLE_STR,
                "links": list, "updated_at": NULLABLE_STR, "cv": dict}
EMPTY = {"name": None, "headline": None, "location": None, "bio": None, "email": None,
         "phone": None, "links": [], "updated_at": None,
         "cv": {"has_cv": False, "uploaded_at": None, "size_bytes": None}}


@pytest.fixture
def fake(admin_app, monkeypatch):
    return install_fake(monkeypatch)


def test_the_views_read_through_the_real_repository_by_default(admin_app):
    from swingbot.admin.api_v1 import credit as credit_api
    from swingbot.core.db.repositories import credit as repo_module

    assert credit_api.credit_repo is repo_module.credit_repo
    assert credit_api.CV_FILENAME == "CV.pdf"


def test_empty_tables_read_as_not_filled_in(client, fake):
    """known-traps: an empty table is a measured answer, never an error."""
    r = client.get("/api/v1/credit")
    assert r.status_code == 200
    body = r.get_json()
    assert_shape(body, CREDIT_SHAPE)
    assert_shape(body["cv"], CV_SHAPE)
    assert body == EMPTY


def test_an_anonymous_read_returns_profile_and_cv_meta_never_the_bytes(client, fake):
    fake.save_profile({"name": "Ada Example", "email": "ada@example.com", "links": LINKS})
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit")
    assert r.status_code == 200
    body = r.get_json()
    assert body["name"] == "Ada Example" and body["email"] == "ada@example.com"
    assert body["headline"] is None and body["links"] == LINKS
    assert datetime.fromisoformat(body["updated_at"]).tzinfo is not None
    assert body["cv"]["has_cv"] is True and body["cv"]["size_bytes"] == len(PDF)
    assert datetime.fromisoformat(body["cv"]["uploaded_at"]).tzinfo is not None
    assert fake.cv_reads == 0 and SHA not in r.get_data(as_text=True)


def test_head_reaches_both_public_reads(client, fake):
    fake.put_cv(PDF)
    assert client.head("/api/v1/credit").status_code == 200
    assert client.head("/api/v1/credit/cv").status_code == 200


def test_a_missing_cv_is_a_json_404(client, fake):
    assert_error(client.get("/api/v1/credit/cv"), "not_found", 404)


def test_the_cv_is_served_inline_as_cv_pdf_with_its_hash_as_the_etag(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv")
    assert r.status_code == 200 and r.mimetype == "application/pdf"
    assert r.data == PDF
    assert r.headers["Content-Disposition"] == 'inline; filename="CV.pdf"'
    assert r.headers["ETag"] == f'"{SHA}"'


def test_download_1_serves_it_as_an_attachment(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv?download=1")
    assert r.status_code == 200 and r.data == PDF
    assert r.headers["Content-Disposition"] == 'attachment; filename="CV.pdf"'


def test_a_matching_etag_is_a_304_without_reading_the_bytes(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv", headers={"If-None-Match": f'"{SHA}"'})
    assert r.status_code == 304 and r.data == b""
    assert r.headers["ETag"] == f'"{SHA}"'
    assert fake.cv_reads == 0


def test_a_proxy_weakened_etag_is_still_a_304(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv", headers={"If-None-Match": f'W/"{SHA}"'})
    assert r.status_code == 304 and r.data == b""
    assert r.headers["ETag"] == f'"{SHA}"'
    assert fake.cv_reads == 0


def test_a_stale_etag_gets_the_current_file(client, fake):
    fake.put_cv(PDF)
    r = client.get("/api/v1/credit/cv", headers={"If-None-Match": '"0000"'})
    assert r.status_code == 200 and r.data == PDF and fake.cv_reads == 1


def test_a_viewer_reads_both(viewer_client, fake):
    client, _row = viewer_client
    fake.put_cv(PDF)
    assert client.get("/api/v1/credit").status_code == 200
    assert client.get("/api/v1/credit/cv").status_code == 200


def test_the_payload_builders_map_an_empty_and_a_full_row(admin_app):
    from swingbot.admin.api_v1 import credit as credit_api

    assert credit_api.cv_payload(None) == EMPTY["cv"]
    profile = {**{k: None for k in ("name", "headline", "location", "bio", "email", "phone")},
               "links": [], "updated_at": None}
    assert credit_api.credit_payload(profile, None) == EMPTY
