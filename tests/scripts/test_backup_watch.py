"""scripts/ops/backup_watch.py (v265): the pure backup freshness decision that
heartbeat_watch.sh's backup step runs once an hour."""
import json
import pathlib
import sys
from datetime import datetime, timedelta, timezone

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
HELPER = REPO / "scripts" / "ops" / "backup_watch.py"
sys.path.insert(0, str(HELPER.parent))
import backup_watch as bw  # noqa: E402

NOW = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)   # a Monday
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
THRESHOLDS = {"pc_pull": 7 * DAY, "backup_db": 26 * HOUR, "pitr_backup": 26 * HOUR,
              "restic_hourly": 3 * HOUR, "pitr_verify": 35 * DAY, "pitr_drill": 35 * DAY}


def _iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _fresh(at=NOW, **override):
    """Every job ok 30 minutes before `at`, with per-job Status overrides."""
    out = {job: bw.Status(job, at - timedelta(minutes=30), "ok", "") for job in THRESHOLDS}
    out.update(override)
    return out


def _empty():
    return {"last_eval": None, "items": {}}


def _posts(decision):
    return [line[5:] for line in decision.lines if line.startswith("POST ")]


def _item(decision, job):
    return next(line for line in decision.lines if line.startswith(f"ITEM {job} "))


def _write(folder, job, finished, outcome="ok", detail=""):
    folder.mkdir(parents=True, exist_ok=True)
    body = {"job": job, "finished": _iso(finished), "outcome": outcome, "detail": detail}
    (folder / f"{job}.json").write_text(json.dumps(body) + "\n", encoding="utf-8")


def test_the_item_table_is_the_spec_table():
    assert {i.job: i.max_age for i in bw.ITEMS} == THRESHOLDS
    assert bw.ITEMS[0].job == "pc_pull"
    for item in bw.ITEMS:
        assert item.label.isascii() and '"' not in item.label and "\\" not in item.label


def test_a_status_file_is_parsed_and_its_detail_cleaned(tmp_path):
    _write(tmp_path, "pitr_verify", NOW - DAY, "fail", 'verdict FAIL:restic "x"\\')
    s = bw.read_status(tmp_path / "pitr_verify.json")
    assert (s.job, s.finished, s.outcome) == ("pitr_verify", NOW - DAY, "fail")
    assert s.detail == "verdict FAIL:restic -x--"


@pytest.mark.parametrize("body", [
    None, "{not json", "[]",
    '{"job": "other", "finished": "2026-12-07T11:00:00Z", "outcome": "ok", "detail": ""}',
    '{"job": "restic_hourly", "finished": "yesterday", "outcome": "ok", "detail": ""}',
    '{"job": "restic_hourly", "finished": "2026-12-07T11:00:00Z", "outcome": "maybe", "detail": ""}',
])
def test_a_missing_or_unreadable_status_is_unknown(tmp_path, body):
    path = tmp_path / "restic_hourly.json"
    if body is not None:
        path.write_text(body, encoding="utf-8")
    s = bw.read_status(path)
    assert (s.job, s.finished, s.outcome) == ("restic_hourly", None, "unknown")


@pytest.mark.parametrize("job", sorted(THRESHOLDS))
def test_thresholds_are_strictly_greater_than(job):
    at = bw.decide(_fresh(**{job: bw.Status(job, NOW - THRESHOLDS[job], "ok", "")}), _empty(), NOW)
    assert _item(at, job).startswith(f"ITEM {job} ok ") and _posts(at) == []
    past = THRESHOLDS[job] + timedelta(seconds=1)
    over = bw.decide(_fresh(**{job: bw.Status(job, NOW - past, "ok", "")}), _empty(), NOW)
    assert _item(over, job).startswith(f"ITEM {job} stale ")
    assert len(_posts(over)) == 1 and "Backup STALE:" in _posts(over)[0]
    assert f"EVENT {job} stale" in over.lines


def test_a_failed_run_is_bad_at_once_and_names_its_detail():
    d = bw.decide(_fresh(pitr_verify=bw.Status("pitr_verify", NOW - HOUR, "fail",
                                               "verdict FAIL:restic")), _empty(), NOW)
    assert _item(d, "pitr_verify") == "ITEM pitr_verify fail age_h=1"
    assert _posts(d) == ["[swingbot ops] Backup FAILED: monthly verify last run failed 1h ago "
                         "(verdict FAIL:restic)."]
    assert "EVENT pitr_verify fail" in d.lines


def test_one_notice_per_utc_day_while_bad():
    stale = _fresh(restic_hourly=bw.Status("restic_hourly", NOW - 5 * HOUR, "ok", ""))
    first = bw.decide(stale, _empty(), NOW)
    assert _posts(first) == ["[swingbot ops] Backup STALE: restic last succeeded 5h ago (threshold 3h)."]
    later = bw.decide(stale, first.state, NOW + 2 * HOUR)
    assert later.due and _posts(later) == [] and "ITEM restic_hourly stale age_h=7" in later.lines
    tomorrow = bw.decide(stale, later.state, NOW + DAY)
    assert sum("restic" in p for p in _posts(tomorrow)) == 1
    assert tomorrow.state["items"]["restic_hourly"]["notified_day"] == "2026-12-08"


def test_one_all_clear_when_it_heals():
    stale = _fresh(restic_hourly=bw.Status("restic_hourly", NOW - 5 * HOUR, "ok", ""))
    bad = bw.decide(stale, _empty(), NOW)
    assert bad.state["items"]["restic_hourly"]["bad"] is True
    healed = bw.decide(_fresh(restic_hourly=bw.Status("restic_hourly", NOW + timedelta(minutes=30), "ok", "")),
                       bad.state, NOW + HOUR)
    assert _posts(healed) == ["[swingbot ops] Backup RECOVERED: restic is fresh again (last success 0h ago)."]
    assert "EVENT restic_hourly ok" in healed.lines
    assert healed.state["items"]["restic_hourly"] == {
        "bad": False, "notified_day": None, "last_ok": _iso(NOW + timedelta(minutes=30)),
        "first_seen": _iso(NOW)}
    assert _posts(bw.decide(_fresh(at=NOW + 2 * HOUR), healed.state, NOW + 2 * HOUR)) == []


def test_within_the_hour_nothing_is_evaluated():
    first = bw.decide(_fresh(), _empty(), NOW)
    assert first.due and first.state["last_eval"] == "2026-12-07T12:00:00Z"
    soon = bw.decide(_fresh(), first.state, NOW + timedelta(minutes=59))
    assert soon.lines == ["SKIP not-due"] and soon.due is False and soon.state is first.state
    assert bw.decide(_fresh(), first.state, NOW + HOUR).due


def test_unknown_waits_its_threshold_from_first_sight_then_goes_stale():
    missing = _fresh(restic_hourly=bw.Status("restic_hourly", None, "unknown", ""))
    first = bw.decide(missing, _empty(), NOW)
    assert _item(first, "restic_hourly") == "ITEM restic_hourly unknown age_h=0" and _posts(first) == []
    assert first.state["items"]["restic_hourly"]["first_seen"] == "2026-12-07T12:00:00Z"
    late = bw.decide(missing, first.state, NOW + 3 * HOUR + timedelta(seconds=1))
    assert _posts(late) == ["[swingbot ops] Backup STALE: restic has no readable status file; "
                            "no success seen for 3h (threshold 3h)."]


def test_a_memory_skip_ages_from_the_last_ok_the_watch_saw():
    passed = _fresh(pitr_drill=bw.Status("pitr_drill", NOW - 30 * DAY, "ok", "verdict PASS"))
    seen = bw.decide(passed, _empty(), NOW)
    assert seen.state["items"]["pitr_drill"]["last_ok"] == _iso(NOW - 30 * DAY)
    skipped = bw.Status("pitr_drill", NOW + DAY, "skipped-memory", "avail_mb=600")
    quiet = bw.decide(_fresh(at=NOW + 4 * DAY, pitr_drill=skipped), seen.state, NOW + 4 * DAY)
    assert _item(quiet, "pitr_drill").startswith("ITEM pitr_drill skipped-memory ") and _posts(quiet) == []
    loud = bw.decide(_fresh(at=NOW + 6 * DAY, pitr_drill=skipped), quiet.state, NOW + 6 * DAY)
    assert _posts(loud) == ["[swingbot ops] Backup STALE: restore drill skipped for low memory; "
                            "no success seen for 36d 0h (threshold 35d 0h)."]


def test_a_vanished_file_is_not_a_recovery():
    failed = bw.decide(_fresh(backup_db=bw.Status("backup_db", NOW - HOUR, "fail", "dump empty")),
                       _empty(), NOW)
    gone = bw.decide(_fresh(backup_db=bw.Status("backup_db", None, "unknown", "")), failed.state, NOW + HOUR)
    assert _posts(gone) == [] and gone.state["items"]["backup_db"]["bad"] is True


def test_state_survives_a_restart_without_renotifying(tmp_path):
    old = bw.Status("pc_pull", NOW - 8 * DAY, "ok", "1 " + "a" * 64)
    first = bw.decide(_fresh(pc_pull=old), _empty(), NOW)
    assert len(_posts(first)) == 1
    state_file = tmp_path / "backup_watch.state"
    state_file.write_text(json.dumps(first.state), encoding="utf-8")
    again = bw.decide(_fresh(at=NOW + 3 * HOUR, pc_pull=old), bw.load_state(state_file), NOW + 3 * HOUR)
    assert again.due and _posts(again) == []


def test_a_garbled_state_file_starts_over(tmp_path):
    state_file = tmp_path / "backup_watch.state"
    state_file.write_text("ok\n", encoding="utf-8")
    assert bw.load_state(state_file) == _empty()
    state_file.write_text('{"last_eval": null, "items": {"pc_pull": 3}}', encoding="utf-8")
    assert bw.load_state(state_file) == _empty()
    assert bw.load_state(tmp_path / "absent.state") == _empty()


def test_a_stale_pc_pull_notice_carries_the_failure_reason():
    stale = _fresh(pc_pull=bw.Status("pc_pull", NOW - 8 * DAY, "ok", ""))
    d = bw.decide(stale, _empty(), NOW, pc_reason="stream:rc=255")
    assert _posts(d) == ["[swingbot ops] Backup STALE: PC pull last succeeded 8d 0h ago "
                         "(threshold 7d 0h). Last failed pull: stream:rc=255."]
    other = bw.decide(_fresh(restic_hourly=bw.Status("restic_hourly", NOW - 4 * HOUR, "ok", "")),
                      _empty(), NOW, pc_reason="stream:rc=255")
    assert "Last failed pull" not in _posts(other)[0]
