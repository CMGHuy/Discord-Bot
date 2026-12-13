"""v267: PlanRthCfRepository -- one write-once counterfactual row per plan, never rewritten."""
import math
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.core.db.repositories import plan_rth_cf as cf

T0 = datetime(2026, 12, 9, 21, 30, tzinfo=timezone.utc)


def _row(plan_id="P-1", **over):
    base = dict(plan_id=plan_id, rth_cf_filled=True, rth_cf_outcome="stop", rth_cf_net_r=-1.07,
                terminated_at=T0, replay_version="exit_sim_v2@v267", doc={"exit_index": 3})
    return {**base, **over}


@pytest.fixture
def repo():
    return cf.PlanRthCfRepository()


def test_the_singleton_is_reused():
    assert cf.plan_rth_cf_repo() is cf.plan_rth_cf_repo()
    assert cf.COLUMNS == ("plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r",
                          "terminated_at", "replay_version")


def test_an_empty_table_reads_as_nothing(repo, db_conn):
    assert repo.get("P-1", conn=db_conn) is None
    assert repo.rows(conn=db_conn) == [] and repo.plan_ids(conn=db_conn) == set()


def test_a_row_round_trips(repo, db_conn):
    assert repo.write_once(_row(), conn=db_conn) is True
    got = repo.get("P-1", conn=db_conn)
    assert {k: got[k] for k in cf.COLUMNS} == {k: _row()[k] for k in cf.COLUMNS}
    assert got["doc"] == {"exit_index": 3}


def test_an_iso_string_terminated_at_round_trips_as_an_instant(repo, db_conn):
    assert repo.write_once(_row(terminated_at="2026-12-09T21:30:00+00:00"), conn=db_conn) is True
    assert repo.get("P-1", conn=db_conn)["terminated_at"] == T0


def test_a_second_write_for_the_same_plan_is_refused_and_changes_nothing(repo, db_conn):
    assert repo.write_once(_row(), conn=db_conn) is True
    assert repo.write_once(_row(rth_cf_outcome="tp2", rth_cf_net_r=2.0), conn=db_conn) is False
    got = repo.get("P-1", conn=db_conn)
    assert (got["rth_cf_outcome"], got["rth_cf_net_r"]) == ("stop", -1.07)


def test_an_unfilled_arm_is_stored_as_zero_r(repo, db_conn):
    repo.write_once(_row("P-2", rth_cf_filled=False, rth_cf_outcome="expired", rth_cf_net_r=0.0),
                    conn=db_conn)
    got = repo.get("P-2", conn=db_conn)
    assert got["rth_cf_filled"] is False and got["rth_cf_net_r"] == 0.0


def test_rows_oldest_first_and_plan_ids(repo, db_conn):
    repo.write_once(_row("P-late", terminated_at=T0 + timedelta(days=1)), conn=db_conn)
    repo.write_once(_row("P-early"), conn=db_conn)
    assert [r["plan_id"] for r in repo.rows(conn=db_conn)] == ["P-early", "P-late"]
    assert repo.plan_ids(conn=db_conn) == {"P-early", "P-late"}


@pytest.mark.parametrize("over", [dict(plan_id=""), dict(rth_cf_filled="yes"),
                                  dict(rth_cf_outcome=""), dict(rth_cf_net_r=math.nan),
                                  dict(rth_cf_net_r=None), dict(terminated_at=datetime(2026, 12, 9)),
                                  dict(replay_version=""),
                                  dict(terminated_at="2026-12-09T21:30:00"),
                                  dict(rth_cf_net_r=True)])
def test_an_incomplete_row_is_refused_before_any_write(repo, over):
    with pytest.raises(ValueError):
        repo.write_once(_row(**over))


def test_upsert_and_insert_are_refused(repo):
    with pytest.raises(TypeError):
        repo.upsert(_row())
    with pytest.raises(TypeError):
        repo.insert(_row())
