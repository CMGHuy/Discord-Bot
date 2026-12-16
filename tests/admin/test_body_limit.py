"""v275 (spec v274 B6, the reorder branch): a 2 MiB request-body cap with a JSON 413.

v275 ships ahead of v272. v272's V272-4 takes this cap over and deletes this
file together with the config line in app.py and the 413 handler in
api_v1.register() -- see the v272 index's Handoff.
"""
import io

from werkzeug.exceptions import RequestEntityTooLarge

from tests.admin.api_v1_contract import assert_error

LIMIT = 2 * 1024 * 1024
IMPORT = "/api/v1/system/settings/import"


def test_the_admin_app_caps_request_bodies_at_two_mib(admin_app):
    assert admin_app.config["MAX_CONTENT_LENGTH"] == LIMIT


def test_a_multipart_body_past_the_cap_is_a_json_413(client, auth):
    big = io.BytesIO(b"LOG_LEVEL=DEBUG\n" + b"#" * LIMIT)
    r = client.post(IMPORT, headers=auth, data={"file": (big, "big.env")},
                    content_type="multipart/form-data")
    assert_error(r, "too_large", 413)
    assert r.get_json()["error"]["message"] == "Request body is larger than 2 MB."


def test_a_json_body_past_the_cap_is_a_json_413(client, auth):
    r = client.post(IMPORT, headers=auth, data=b'{"text": "' + b"#" * LIMIT + b'"}',
                    content_type="application/json")
    assert_error(r, "too_large", 413)


def test_the_message_constant_is_the_one_the_handler_sends(admin_app):
    from swingbot.admin import api_v1

    assert api_v1.BODY_LIMIT_MESSAGE == "Request body is larger than 2 MB."


def test_a_413_outside_api_v1_keeps_werkzeugs_own_response(admin_app):
    exc = RequestEntityTooLarge()
    with admin_app.test_request_context("/not-the-api", method="POST"):
        assert admin_app.handle_user_exception(exc) is exc
