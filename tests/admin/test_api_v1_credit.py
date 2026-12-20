"""v275 (spec v274 B5, B7): /api/v1/credit -- the Credit page's API."""
import hashlib
import io
from datetime import datetime

import pytest
from tests._contracts.v1_auth_door_contract import V1AuthDoorContract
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


@pytest.mark.parametrize("query", ["", "?download=1"])
def test_head_of_the_cv_answers_from_the_metadata_alone(client, fake, query):
    fake.put_cv(PDF)
    head = client.head(f"/api/v1/credit/cv{query}")
    assert head.status_code == 200 and head.data == b""
    assert fake.cv_reads == 0
    got = client.get(f"/api/v1/credit/cv{query}")
    for name in ("Content-Type", "Content-Length", "ETag", "Content-Disposition",
                 "Cache-Control", "X-Content-Type-Options"):
        assert head.headers.get(name) == got.headers.get(name), name
    assert head.headers["Content-Length"] == str(len(PDF))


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


# --- PUT /api/v1/credit (admin) -----------------------------------------------

WRITES = [("PUT", "/api/v1/credit"), ("POST", "/api/v1/credit/cv")]


class TestV1AuthDoorContract(V1AuthDoorContract):
    @pytest.fixture(params=WRITES, ids=[f"{m} {p}" for m, p in WRITES])
    def route(self, request):
        return request.param


def _put(client, auth, body):
    return client.put("/api/v1/credit", headers=auth, json=body)


def _assert_field_error(response, field):
    """assert_error's shape plus `field`, which only the credit writes carry."""
    assert response.status_code == 400, response.get_json()
    body = response.get_json()
    assert_shape(body, {"error": dict}, where="error body")
    assert_shape(body["error"], {"code": str, "message": str, "field": str}, where="error")
    assert body["error"]["code"] == "invalid" and body["error"]["field"] == field


def test_an_admin_save_replaces_the_profile_and_returns_the_read_shape(client, auth, fake):
    fake.put_cv(PDF)
    r = _put(client, auth, {"name": " Ada ", "email": "ada@example.com", "links": LINKS})
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert_shape(body, CREDIT_SHAPE)
    assert body["name"] == "Ada" and body["links"] == LINKS and body["headline"] is None
    assert body["cv"]["has_cv"] is True and body["updated_at"] is not None
    assert fake.get_profile()["name"] == "Ada"
    assert client.get("/api/v1/credit").get_json()["name"] == "Ada"


def test_a_second_save_is_a_full_replacement(client, auth, fake):
    _put(client, auth, {"name": "Ada", "headline": "Engineer"})
    body = _put(client, auth, {"name": "Ada"}).get_json()
    assert body["headline"] is None


@pytest.mark.parametrize("body,field", [
    ({"email": "not-an-email"}, "email"),
    ({"phone": "call me"}, "phone"),
    ({"links": [{"label": "Site", "url": "http://example.com"}]}, "links.0.url"),
    ({"links": [{"label": "Site", "url": "https://example.com"}] * 9}, "links"),
    ({"name": "Ada", "avatar": "x"}, "avatar"),
    ({"bio": "x" * 2001}, "bio"),
])
def test_a_bad_field_is_a_400_naming_it_and_nothing_is_written(client, auth, fake,
                                                               body, field):
    r = _put(client, auth, body)
    _assert_field_error(r, field)
    assert fake.profile is None


def test_a_non_object_body_is_a_400(client, auth, fake):
    r = client.put("/api/v1/credit", headers=auth, data="[1]", content_type="application/json")
    _assert_field_error(r, "body")


def test_a_viewer_save_is_refused_before_the_view(viewer_client, fake):
    client, _row = viewer_client
    r = client.put("/api/v1/credit", json={"name": "Mallory"})
    assert_error(r, "forbidden", 403)
    assert fake.profile is None


# --- POST /api/v1/credit/cv (admin) -------------------------------------------

def _upload(client, headers, data: bytes, filename="cv.pdf", content_type="application/pdf"):
    return client.post("/api/v1/credit/cv", headers=headers,
                       data={"file": (io.BytesIO(data), filename, content_type)},
                       content_type="multipart/form-data")


def test_an_admin_upload_stores_the_file_and_returns_its_metadata(client, auth, fake):
    r = _upload(client, auth, PDF)
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert_shape(body, CV_SHAPE)
    assert body["has_cv"] is True and body["size_bytes"] == len(PDF)
    assert body["uploaded_at"] is not None
    assert fake.cv == PDF
    assert client.get("/api/v1/credit/cv").data == PDF


def test_a_new_upload_replaces_the_cv_and_its_etag(client, auth, fake):
    _upload(client, auth, PDF)
    other = b"%PDF-1.7\n% replaced\n%%EOF\n"
    _upload(client, auth, other)
    r = client.get("/api/v1/credit/cv", headers={"If-None-Match": f'"{SHA}"'})
    assert r.status_code == 200 and r.data == other
    assert r.headers["ETag"] == f'"{hashlib.sha256(other).hexdigest()}"'


def test_the_declared_type_and_name_are_not_trusted(client, auth, fake):
    r = _upload(client, auth, PDF, filename="cv.exe", content_type="application/octet-stream")
    assert r.status_code == 200 and fake.cv == PDF
    r = _upload(client, auth, b"<html>not a pdf</html>", filename="cv.pdf")
    _assert_field_error(r, "file")


@pytest.mark.parametrize("data", [
    b"",
    b"PK\x03\x04 a zip renamed .pdf",
    b"%PDF-" + b"0" * 1992290,  # CV_MAX_BYTES + 1, still under the 2 MiB body cap
], ids=["empty", "not-a-pdf", "over-the-file-cap"])
def test_a_refused_file_is_a_400_naming_file_and_nothing_is_written(client, auth, fake, data):
    r = _upload(client, auth, data)
    _assert_field_error(r, "file")
    error = r.get_json()["error"]
    assert error["message"] == "CV must be a PDF of at most 1.9 MB"
    assert fake.cv is None


def test_no_file_part_is_a_400(client, auth, fake):
    r = client.post("/api/v1/credit/cv", headers=auth, data={"other": "x"},
                    content_type="multipart/form-data")
    _assert_field_error(r, "file")


def test_a_body_past_two_mib_is_the_json_413(client, auth, fake):
    r = _upload(client, auth, b"%PDF-" + b"0" * (2 * 1024 * 1024))
    assert_error(r, "too_large", 413)
    assert fake.cv is None


def test_a_viewer_upload_is_refused_before_the_view(viewer_client, fake):
    client, _row = viewer_client
    r = _upload(client, {}, PDF)
    assert_error(r, "forbidden", 403)
    assert fake.cv is None
