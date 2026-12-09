"""V261-18: GET /api/v1/system/events/summary -- the events summary for the
System > Events tab. Admin only, read-only, files only."""
import json

import pytest

from swingbot.core.infra import events_summary
from swingbot.core.infra import swallowed as swallowed_mod
from tests.admin.api_v1_contract import NULLABLE_NUMBER, assert_error, assert_shape

_LOGIN = {"username": "admin", "password": "admin"}
URL = "/api/v1/system/events/summary"


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


@pytest.fixture
def events_dir(admin_app, tmp_path, monkeypatch):
    from swingbot import config

    folder = tmp_path / "events"
    folder.mkdir()
    monkeypatch.setattr(config, "EVENTS_DIR", str(folder))
    return folder


def write_day(folder, day, *events):
    lines = [json.dumps({"ts": f"{day}T14:30:00.000+00:00", "event": name, "container": "bot",
                         "pid": 1, "scan_id": None, **fields}) for name, fields in events]
    (folder / f"events-{day}.jsonl").write_text("".join(l + "\n" for l in lines), encoding="utf-8")


CALL = ("provider.call", {"provider": "alpaca", "kind": "bars", "symbols": 3,
                          "latency_ms": 210.0, "outcome": "ok", "http_status": None})
DAYS = ("2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01")


def test_requires_auth(client):
    assert_error(client.get(URL), "auth", 401)


def test_a_viewer_is_refused(viewer_client):
    client, _row = viewer_client
    assert client.get(URL).status_code == 403


def test_the_contract_shape(logged_in, events_dir):
    write_day(events_dir, "2026-12-01", CALL)
    r = logged_in.get(URL)
    assert r.status_code == 200
    body = r.get_json()
    assert_shape(body, {"files": list, "files_failed": list, "lines_skipped": int,
                        "providers": list, "ratelimits": list, "budget_failed_open": list,
                        "freshness": dict, "scan": dict, "latency": dict, "errors": list})
    assert_shape(body["providers"][0], {"provider": str, "kind": str, "calls": int,
                                        "latency_ms_p50": NULLABLE_NUMBER,
                                        "latency_ms_p95": NULLABLE_NUMBER, "outcomes": dict},
                 where="providers[0]")
    assert_shape(body["freshness"], {"scans": int, "age_s_p50": NULLABLE_NUMBER,
                                     "age_s_p95": NULLABLE_NUMBER, "by_source": dict,
                                     "missing": int}, where="freshness")
    assert body["latency"]["touch_to_detect_s"] == {"n": 0, "p50": None, "p90": None}


def test_no_days_means_one_day(logged_in, events_dir):
    for day in DAYS:
        write_day(events_dir, day, CALL)
    assert logged_in.get(URL).get_json()["files"] == ["2026-12-01"]


@pytest.mark.parametrize("days,expected", [("1", 1), ("5", 5), ("10", 6)])
def test_each_allowed_range_reads_that_many_newest_files(logged_in, events_dir, days, expected):
    for day in DAYS:
        write_day(events_dir, day, CALL)
    body = logged_in.get(f"{URL}?days={days}").get_json()
    assert len(body["files"]) == expected
    assert body["providers"][0]["calls"] == expected


@pytest.mark.parametrize("raw", ["0", "2", "11", "-1", "abc", "", "1.0", "true"])
def test_any_other_days_is_a_400(logged_in, events_dir, raw):
    r = logged_in.get(f"{URL}?days={raw}")
    assert_error(r, "invalid", 400)
    assert r.get_json()["error"]["message"] == "days must be one of [1, 5, 10]"


def test_an_empty_folder_is_a_200_with_empty_sections(logged_in, events_dir):
    body = logged_in.get(URL).get_json()
    assert body["files"] == [] and body["providers"] == [] and body["errors"] == []


def test_the_route_reads_the_configured_events_dir(logged_in, events_dir, monkeypatch):
    seen = []
    monkeypatch.setattr(events_summary, "summarize",
                        lambda folder, days=1, date=None: seen.append((folder, days, date)) or {})
    assert logged_in.get(f"{URL}?days=5").status_code == 200
    assert seen == [(str(events_dir), 5, None)]


def test_a_summariser_failure_is_a_500_and_a_counted_swallow(logged_in, events_dir, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("disk on fire")

    before = swallowed_mod.snapshot().get("infra.events_summary.route", {}).get("count", 0)
    monkeypatch.setattr(events_summary, "summarize", boom)
    r = logged_in.get(URL)
    assert_error(r, "unavailable", 500)
    assert r.get_json()["error"]["message"] == "Could not read the event files"
    after = swallowed_mod.snapshot()["infra.events_summary.route"]["count"]
    assert after == before + 1
