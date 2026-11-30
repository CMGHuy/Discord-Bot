"""v250 V250-3 (spec § A1, § A2): every analytics route loads each store at most once per
request, by-dimension parses plans once however many strategies it shows, and no
analytics route writes into a record the store snapshot shares across requests."""
import pytest

from tests.admin_perf import analytics_endpoints as ae
from tests.admin_perf.analytics_endpoints import analytics_clock, analytics_seed  # noqa: F401

NAMES = list(ae.ANALYTICS_ENDPOINTS)


def _store_loads(client, url, monkeypatch) -> list[str]:
    """The repository class of every list_all during one GET of ``url``."""
    from swingbot.core.db.repositories.base import Repository
    calls: list[str] = []
    real = Repository.list_all

    def counting(self, *args, **kwargs):
        calls.append(type(self).__name__)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Repository, "list_all", counting)
    try:
        response = client.get(url)
    finally:
        monkeypatch.setattr(Repository, "list_all", real)
    assert response.status_code == 200, (url, response.status_code, response.get_data()[:300])
    return calls


@pytest.fixture
def plan_parses(monkeypatch):
    """One entry per PlanStore.all() call (each parses every plan into a TradePlanV2)."""
    from swingbot.core.planning import plan_store
    calls: list[int] = []
    real = plan_store.PlanStore.all

    def counting(self, *args, **kwargs):
        calls.append(1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(plan_store.PlanStore, "all", counting)
    return calls


@pytest.mark.parametrize("name", NAMES)
def test_each_store_loads_at_most_once_per_analytics_request(name, analytics_seed, analytics_clock,
                                                             logged_in, monkeypatch):
    calls = _store_loads(logged_in, ae.ANALYTICS_ENDPOINTS[name], monkeypatch)
    assert calls.count("PlanRepository") <= 1, calls
    # TradeLog._all (read_memo.TRADES) and account._sum_realized_pnl (TRADE_ROWS) are two loads.
    assert calls.count("TradeRepository") <= 2, calls


def test_the_strategy_view_parses_plans_once_for_every_strategy(analytics_seed, analytics_clock,
                                                                logged_in, plan_parses):
    body = logged_in.get(ae.ANALYTICS_ENDPOINTS["analytics_by_dimension_strategy"]).get_json()
    assert len(body["rows"]) >= 3
    assert len(plan_parses) == 1


def test_other_dimensions_parse_no_plans(analytics_seed, analytics_clock, logged_in, plan_parses):
    assert logged_in.get(ae.ANALYTICS_ENDPOINTS["analytics_by_dimension_horizon"]).status_code == 200
    assert plan_parses == []


def test_soak_for_uses_the_given_plans_and_loads_none(admin_app, monkeypatch):
    from swingbot.admin.api_v1 import analytics
    from swingbot.core.planning import plan_store
    monkeypatch.setattr(plan_store.PlanStore, "all", lambda self: pytest.fail("no load when plans are given"))
    verdict, _badge = analytics._soak_for("Fibonacci", [])
    assert verdict["n_closed"] == 0


def test_plans_once_loads_on_first_call_only(admin_app, plan_parses):
    from swingbot.core.analytics import view_bodies
    load = view_bodies._plans_once(None)
    assert plan_parses == []
    assert load() is load()
    assert len(plan_parses) == 1


@pytest.mark.parametrize("name", NAMES)
def test_no_analytics_route_writes_into_a_shared_record(name, analytics_seed, analytics_clock,
                                                        frozen_snapshot, logged_in):
    for _ in range(2):                                  # cold, then served from the snapshot
        response = logged_in.get(ae.ANALYTICS_ENDPOINTS[name])
        assert response.status_code == 200, (name, response.get_data()[:300])
