"""v281: the strategy pass's dedup reads one ticker's plans through the real store
and answers exactly as it did over the whole table."""
import pytest

from swingbot.core.db.repositories.plans import PlanRepository
from swingbot.core.planning.plan_engine import PlanStatus
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.scanning import strategy_pass as sp
from tests.planning.test_plan_engine_model import _plan

CELL = ("AAPL", "MACD", "3m")


def _old_already_emitted(store, ticker, strategy, horizon_key, bar_date):
    """The predicate as it ran before v281, over every plan."""
    return any(getattr(plan, "source", None) == "strategy"
               and plan.ticker == ticker and plan.strategy == strategy
               and plan.horizon_key == horizon_key and plan.created_at == bar_date
               for plan in store.all())


@pytest.fixture
def store():
    store = PlanStore()
    base = dict(source="strategy", ticker="AAPL", strategy="MACD", horizon_key="3m",
                created_at="2026-09-16", status=PlanStatus.CLOSED)
    store.add(_plan(plan_id="HIT", **base))
    store.add(_plan(plan_id="CONFLUENCE", **{**base, "source": "confluence", "ticker": "NVDA"}))
    store.add(_plan(plan_id="OTHER", **{**base, "ticker": "MSFT", "strategy": "RSI"}))
    return store


def test_the_stored_bar_is_found_whatever_the_plans_status(store):
    stamp = store.get("HIT").created_at
    assert sp.already_emitted(store, *CELL, stamp)
    assert not sp.already_emitted(store, "NVDA", "MACD", "3m", stamp)      # not a strategy plan
    assert not sp.already_emitted(store, "GOOG", "MACD", "3m", stamp)      # no plans at all


@pytest.mark.parametrize("ticker", ["AAPL", "aapl", "MSFT", "NVDA"])
@pytest.mark.parametrize("strategy,horizon", [("MACD", "3m"), ("MACD", "4m"), ("RSI", "3m")])
@pytest.mark.parametrize("form", ["as stored", "bare date"])
def test_every_answer_equals_the_whole_table_read(store, ticker, strategy, horizon, form):
    bar_date = store.get("HIT").created_at if form == "as stored" else "2026-09-16"
    args = (store, ticker, strategy, horizon, bar_date)
    assert sp.already_emitted(*args) == _old_already_emitted(*args)


def test_the_dedup_never_loads_the_whole_table(store, monkeypatch):
    filtered, real = [], PlanRepository.list_all

    def spy(self, **kwargs):
        filtered.append(kwargs.get("where") is not None)
        return real(self, **kwargs)
    stamp = store.get("HIT").created_at
    monkeypatch.setattr(PlanRepository, "list_all", spy)
    assert sp.already_emitted(store, *CELL, stamp)
    assert filtered == [True]
