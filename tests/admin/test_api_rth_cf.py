"""v267 V267-27: GET /api/v1/analytics/rth-cf -- both arms, the decisive block, pending and sampled.

The decisive comparison is one shot: once the ledger holds its row, the route
reports that row instead of a recomputation."""
import pytest

from scripts.reports import rth_cf_verdict as script
from swingbot.core.backtesting.instrument import stats
from swingbot.core.db.repositories import plan_rth_cf
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.admin.api_v1_contract import assert_error
from tests.analytics.test_rth_pairs import _closed, _row
from tests.store_seed import seed_store

_LOGIN = {"username": "admin", "password": "admin"}
_URL = "/api/v1/analytics/rth-cf"


class FakeRows:
    def __init__(self, rows):
        self._rows = rows

    def rows(self, *, conn=None):
        return list(self._rows)


@pytest.fixture(autouse=True)
def ledger(tmp_path, monkeypatch):
    """An absent temporary ledger: the repo's own row must never reach a test."""
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(stats, "LEDGER_PATH", path)
    return path


@pytest.fixture
def seed(admin_app, monkeypatch):
    def _seed(plans=(), rows=()):
        seed_store("plans", [plan_to_dict(plan) for plan in plans])
        monkeypatch.setattr(plan_rth_cf, "plan_rth_cf_repo", lambda: FakeRows(rows))
    return _seed


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


def _result(verdict="off", mean_diff=-0.25, low=-0.4, high=-0.1):
    """A decided ``decisive`` block, as the verdict script hands it to the ledger."""
    return {"n": 100, "n_required": 100, "eligible": 117, "seed": 42, "resamples": 10000,
            "mean_diff": mean_diff, "ci_low": low, "ci_high": high, "weeks": 9,
            "window": {"first": "2026-12-07T15:00:00+00:00", "last": "2027-03-02T21:00:00+00:00"},
            "plan_ids": ["p001", "p002"], "verdict": verdict}


def _record(ledger, result):
    stats.append_ledger_row(script.ledger_row(result, today="2027-03-03"), path=ledger)


def test_requires_auth(client):
    assert_error(client.get(_URL), "auth", 401)


def test_an_empty_book_is_pending_with_null_figures(seed, logged_in):
    seed()
    body = logged_in.get(_URL).get_json()
    assert set(body) == {"summary", "decisive", "pending", "sampled"}
    assert set(body["summary"]) == {"n", "unpriced", "live", "cf", "population",
                                    "by_fill_session", "by_exit_session"}
    assert body["summary"]["n"] == 0 and body["summary"]["live"]["exp_r"] is None
    assert (body["decisive"]["verdict"], body["decisive"]["eligible"]) == ("pending", 0)
    assert (body["pending"], body["sampled"]) == (0, 0)


def test_one_complete_pair_and_one_still_open_counterfactual(seed, logged_in):
    seed(plans=[_closed("A", -1.6), _closed("D", 0.5), _closed("OLD", 2.0, ext_eligible=None)],
         rows=[_row("A", -1.07)])
    body = logged_in.get(_URL).get_json()
    assert body["summary"]["n"] == 1 and body["pending"] == 1
    assert body["summary"]["live"]["exp_r"] == pytest.approx(-1.6)
    assert body["summary"]["cf"]["exp_r"] == pytest.approx(-1.07)
    assert body["summary"]["by_fill_session"]["overnight"]["n"] == 1
    assert body["decisive"]["eligible"] == 1 and body["decisive"]["verdict"] == "pending"


def test_a_sampled_pair_is_counted_but_never_eligible(seed, logged_in):
    plan = _closed("S", -1.2, exit_print={"price": 94.1, "source": "poll", "sampled": True})
    seed(plans=[plan], rows=[_row("S", -1.0)])
    body = logged_in.get(_URL).get_json()
    assert (body["sampled"], body["summary"]["n"], body["decisive"]["eligible"]) == (1, 1, 0)


def test_the_recorded_verdict_wins_over_a_recomputation(seed, logged_in, ledger):
    """The book here would read "pending" (one pair), as after deleted plans."""
    seed(plans=[_closed("A", -1.6)], rows=[_row("A", -1.07)])
    _record(ledger, _result())
    body = logged_in.get(_URL).get_json()
    assert body["decisive"] == {**_result(), "eligible": 100}
    assert body["summary"]["n"] == 1          # the arms still describe today's book


@pytest.mark.parametrize("low, high", [(0.05, 0.4), (-0.2, 0.3)])
def test_a_recorded_pass_or_inconclusive_row_reads_stay(seed, logged_in, ledger, low, high):
    seed()
    _record(ledger, _result("stay", mean_diff=0.1, low=low, high=high))
    decisive = logged_in.get(_URL).get_json()["decisive"]
    assert (decisive["verdict"], decisive["ci_low"], decisive["ci_high"]) == ("stay", low, high)


def test_a_ledger_without_the_row_leaves_the_block_computed(seed, logged_in, ledger):
    other = {**script.ledger_row(_result(), today="2027-03-03"), "id": "some-other-study"}
    stats.append_ledger_row(other, path=ledger)
    seed(plans=[_closed("A", -1.6)], rows=[_row("A", -1.07)])
    decisive = logged_in.get(_URL).get_json()["decisive"]
    assert (decisive["verdict"], decisive["eligible"]) == ("pending", 1)


def test_an_absent_ledger_file_leaves_the_block_computed(seed, logged_in, ledger):
    seed()
    assert not ledger.exists()
    response = logged_in.get(_URL)
    assert response.status_code == 200
    assert response.get_json()["decisive"]["verdict"] == "pending"


def test_an_invalid_ledger_is_an_error_not_a_recomputation(seed, logged_in, ledger):
    seed()
    ledger.write_text("not json\n", encoding="utf-8")
    assert_error(logged_in.get(_URL), "ledger_invalid", 500)


@pytest.mark.parametrize("change", [{"hypothesis": "judged by hand, see the spec"},
                                    {"verdict": "WITHDRAWN"}],
                         ids=["free_text_hypothesis", "withdrawn_verdict"])
def test_a_verdict_row_not_in_the_scripts_format_is_an_error(seed, logged_in, ledger, change):
    seed()
    row = {**script.ledger_row(_result(), today="2027-03-03"), **change}
    stats.append_ledger_row(row, path=ledger)      # schema-valid, so only the reader objects
    assert_error(logged_in.get(_URL), "ledger_invalid", 500)


def test_a_viewer_may_read_it():
    from tests.admin import access_expectations
    assert "/analytics/rth-cf" in access_expectations._VIEWER_GET
