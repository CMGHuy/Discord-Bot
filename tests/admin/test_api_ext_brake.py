"""v267 Handoff 2: the admin reads and clears the extended-hours brake (killswitch row ext_brake).

The killswitch table is truncated after every test, so nothing here touches the real bot."""
import pytest

from swingbot import config
from swingbot.core.edge import ext_brake
from tests.admin.api_v1_contract import assert_error

URL = "/api/v1/risk/ext-brake"


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")
    monkeypatch.setattr(config, "EXT_LOSS_STREAK", 1)


def _trip():
    assert ext_brake.record_exit(outside_regular_stop=True)["tripped"] is True


def test_get_reports_a_clear_brake(client, auth):
    body = client.get(URL, headers=auth).get_json()
    assert body == {"ext_brake": {"on": False, "reason": None, "at": None, "streak": 0, "entries": "on"}}


def test_post_false_clears_a_tripped_brake(client, auth):
    _trip()
    assert ext_brake.ext_entries_effective() is False
    response = client.post(URL, json={"on": False}, headers=auth)
    assert response.status_code == 200
    block = response.get_json()["ext_brake"]
    assert (block["on"], block["streak"], block["reason"]) == (False, 0, None)
    assert ext_brake.ext_entries_effective() is True


@pytest.mark.parametrize("payload", [{"on": True}, {"on": "false"}, {"on": 0}, {}, ["on"],
                                     {"on": False, "extra": 1}])
def test_anything_but_on_false_is_refused_and_changes_nothing(client, auth, payload):
    _trip()
    assert_error(client.post(URL, json=payload, headers=auth), "invalid", 400)
    assert ext_brake.brake_state()["on"] is True


def test_a_write_failure_is_503(client, auth, monkeypatch):
    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "clear_brake", boom)
    assert_error(client.post(URL, json={"on": False}, headers=auth), "unavailable", 503)


def test_a_read_failure_reads_as_unknown(client, auth, monkeypatch):
    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "brake_state", boom)
    block = client.get(URL, headers=auth).get_json()["ext_brake"]
    assert block == {"on": None, "reason": None, "at": None, "streak": None, "entries": "on"}


def test_the_entries_switch_rides_along(client, auth, monkeypatch):
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    assert client.get(URL, headers=auth).get_json()["ext_brake"]["entries"] == "off"


def test_a_viewer_may_read_but_not_clear(viewer_client):
    client, _ = viewer_client
    assert client.get(URL).status_code == 200
    assert_error(client.post(URL, json={"on": False}), "forbidden", 403)


def test_requires_auth(client):
    assert_error(client.get(URL), "auth", 401)
