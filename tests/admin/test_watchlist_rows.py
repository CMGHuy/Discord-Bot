import json

import pandas as pd
import pytest

from swingbot.admin.watchlist_rows import build_market_rows, build_signals, clear_signal_cache


def _frame(closes: list[float], start: str = "2026-01-01") -> pd.DataFrame:
    idx = pd.bdate_range(start=start, periods=len(closes))
    return pd.DataFrame({"Close": closes}, index=idx)


@pytest.fixture
def bars(monkeypatch):
    """Install a canned batch so no test here touches the network."""
    store: dict[str, pd.DataFrame] = {}

    def fake_batch(tickers, period="2y"):
        return {t: store[t] for t in tickers if t in store}

    monkeypatch.setattr("swingbot.admin.watchlist_rows.get_daily_data_batch", fake_batch)
    monkeypatch.setattr("swingbot.admin.watchlist_rows.is_priced_session_active", lambda: False)
    return store


@pytest.mark.parametrize("closes, key, expected", [
    pytest.param([100.0] * 25 + [171.5], "price", 171.5,
                 id="price_is_the_last_close_when_the_market_is_shut"),
    pytest.param([100.0] * 25 + [110.0], "change_1d_pct", 10.0,
                 id="one_day_change_is_last_close_over_previous"),
])
def test_a_market_row_is_read_off_the_last_closes(bars, closes, key, expected):
    """Merged (v268) from test_price_is_the_last_close_when_the_market_is_shut and
    test_one_day_change_is_last_close_over_previous."""
    bars["AAPL"] = _frame(closes)
    assert build_market_rows(["AAPL"])["AAPL"][key] == pytest.approx(expected)


def test_as_of_is_the_bar_date_not_today(bars):
    bars["AAPL"] = _frame([100.0] * 26, start="2026-01-01")
    row = build_market_rows(["AAPL"])["AAPL"]
    assert row["as_of"].startswith("2026-02")  # the 26th business day, not today


def test_week_and_month_changes_use_five_and_twenty_one_bars(bars):
    bars["AAPL"] = _frame(list(range(100, 130)))  # 30 rising bars
    row = build_market_rows(["AAPL"])["AAPL"]
    assert row["change_1w_pct"] > 0
    assert row["change_1m_pct"] > row["change_1w_pct"]


def test_a_short_history_yields_null_for_the_windows_it_cannot_fill(bars):
    bars["NEW"] = _frame([100.0, 101.0, 102.0])
    row = build_market_rows(["NEW"])["NEW"]
    assert row["change_1d_pct"] is not None
    assert row["change_1w_pct"] is None
    assert row["change_1m_pct"] is None


def test_a_symbol_with_no_bars_yields_a_row_of_nulls_not_an_omission(bars):
    row = build_market_rows(["GHOST"])["GHOST"]
    assert row["price"] is None
    assert row["as_of"] is None
    assert row["spark"] == []


def test_one_bad_symbol_does_not_lose_the_others(bars):
    bars["AAPL"] = _frame([100.0] * 26)
    rows = build_market_rows(["AAPL", "GHOST"])
    assert rows["AAPL"]["price"] is not None
    assert rows["GHOST"]["price"] is None


def test_the_sparkline_is_the_last_thirty_closes(bars):
    bars["AAPL"] = _frame([float(i) for i in range(60)])
    spark = build_market_rows(["AAPL"])["AAPL"]["spark"]
    assert len(spark) == 30
    assert spark[-1] == pytest.approx(59.0)


def test_an_intraday_quote_overrides_the_close_while_the_market_is_open(bars, monkeypatch):
    bars["AAPL"] = _frame([100.0] * 26)
    monkeypatch.setattr("swingbot.admin.watchlist_rows.is_priced_session_active", lambda: True)
    monkeypatch.setattr(
        "swingbot.admin.watchlist_rows.peek_cached_batch_price", lambda t: {"AAPL": 173.25}
    )
    assert build_market_rows(["AAPL"])["AAPL"]["price"] == pytest.approx(173.25)


def test_as_of_names_today_when_the_price_is_the_live_overlay(bars, monkeypatch):
    """The price/as_of pair travels together (module docstring): once price
    is the live intraday quote rather than the cached close, as_of must say
    so too, or a mid-day tick reads as stamped with a stale prior close."""
    bars["AAPL"] = _frame([100.0] * 26, start="2026-01-01")  # last close: late Jan
    monkeypatch.setattr("swingbot.admin.watchlist_rows.is_priced_session_active", lambda: True)
    monkeypatch.setattr(
        "swingbot.admin.watchlist_rows.peek_cached_batch_price", lambda t: {"AAPL": 173.25}
    )
    monkeypatch.setattr("swingbot.admin.watchlist_rows.session_date", lambda: "2026-09-14")
    row = build_market_rows(["AAPL"])["AAPL"]
    assert row["as_of"] == "2026-09-14"


def test_a_cold_price_cache_falls_back_to_the_close_without_blocking(bars, monkeypatch):
    """The whole point of the fix: a not-yet-cached live price must never
    make build_market_rows wait on a live Yahoo call -- it reads the close
    for THIS response and warms the cache in the background for next time."""
    bars["AAPL"] = _frame([100.0] * 25 + [171.5])
    monkeypatch.setattr("swingbot.admin.watchlist_rows.is_priced_session_active", lambda: True)
    monkeypatch.setattr("swingbot.admin.watchlist_rows.peek_cached_batch_price", lambda t: {})

    warmed = []
    monkeypatch.setattr(
        "swingbot.admin.watchlist_rows.warm_batch_price_cache_background",
        lambda t: warmed.extend(t),
    )

    assert build_market_rows(["AAPL"])["AAPL"]["price"] == pytest.approx(171.5)
    assert warmed == ["AAPL"]


def test_a_warm_price_cache_does_not_trigger_another_background_warm(bars, monkeypatch):
    bars["AAPL"] = _frame([100.0] * 26)
    monkeypatch.setattr("swingbot.admin.watchlist_rows.is_priced_session_active", lambda: True)
    monkeypatch.setattr(
        "swingbot.admin.watchlist_rows.peek_cached_batch_price", lambda t: {"AAPL": 173.25}
    )

    def boom(t):
        raise AssertionError("an already-warm ticker must not be re-warmed")
    monkeypatch.setattr("swingbot.admin.watchlist_rows.warm_batch_price_cache_background", boom)

    build_market_rows(["AAPL"])


def test_an_empty_watchlist_makes_no_batch_call(bars, monkeypatch):
    called = []
    monkeypatch.setattr(
        "swingbot.admin.watchlist_rows.get_daily_data_batch",
        lambda tickers, period="2y": called.append(tickers) or {},
    )
    assert build_market_rows([]) == {}
    assert called == []


class _FakePlan:
    """Carries only the fields build_signals reads off a TradePlanV2."""

    def __init__(self, ticker, status, score, horizon, strategy):
        self.ticker = ticker
        self.status = status
        self.quality_score = score
        self.horizon_key = horizon
        self.strategy = strategy


@pytest.fixture
def plans(monkeypatch):
    """Install a canned plan set, in the wire vocabulary (`score`, `horizon`)
    build_signals's own tests use -- translated to the TradePlanV2 field
    names (`quality_score`, `horizon_key`) here, once, rather than in every
    test. Patches PlanStore where watchlist_rows imported it, the same
    origin-module trick test_api_v1_analytics.py's FakeStore uses.

    Also clears the module's `_signal_cache`: it's keyed on the *real*
    `data/plans.json`'s (mtime, size, ctime), which this fixture never
    touches, so whenever that file happens to exist on disk (any checkout
    that has ever run `admin_ui.py`), every test here shares one signature
    and the first test's result silently leaks into every test after it."""

    def _install(records):
        installed = [_FakePlan(**r) for r in records]

        class FakeStore:
            def all(self):
                return installed

        monkeypatch.setattr("swingbot.admin.watchlist_rows.PlanStore", FakeStore)
        clear_signal_cache()

    return _install


def test_a_pending_plan_reads_as_a_waiting_setup(plans):
    plans([{"ticker": "AAPL", "status": "PENDING", "score": 78, "horizon": "6w",
            "strategy": "RSI"}])
    sig = build_signals(["AAPL"])["AAPL"]
    assert sig["state"] == "pending"
    assert sig["score"] == 78
    assert sig["horizon"] == "6w"


@pytest.mark.parametrize("plan_row, expected", [
    pytest.param({"ticker": "AAPL", "status": "ACTIVE", "score": 78, "horizon": "6w",
                  "strategy": "RSI"}, "active", id="an_active_plan_reads_as_in_position"),
    pytest.param({"ticker": "AAPL", "status": "CLOSED", "score": 78, "horizon": "6w",
                  "strategy": "RSI"}, "none", id="a_closed_plan_does_not_count_as_a_live_setup"),
    pytest.param({"ticker": "MSFT", "status": "ACTIVE", "score": 90, "horizon": "2w",
                  "strategy": "RSI"}, "none",
                 id="a_plan_for_a_different_ticker_does_not_leak_onto_this_one"),
])
def test_a_single_plan_sets_the_signal_state(plans, plan_row, expected):
    """Merged (v268) from test_an_active_plan_reads_as_in_position,
    test_a_closed_plan_does_not_count_as_a_live_setup and
    test_a_plan_for_a_different_ticker_does_not_leak_onto_this_one."""
    plans([plan_row])
    assert build_signals(["AAPL"])["AAPL"]["state"] == expected


def test_a_symbol_with_no_plan_reads_as_no_setup_not_as_zero(plans):
    plans([])
    sig = build_signals(["AAPL"])["AAPL"]
    assert sig["state"] == "none"
    assert sig["score"] is None


@pytest.mark.parametrize("plan_rows, key, expected", [
    pytest.param([
        {"ticker": "AAPL", "status": "PENDING", "score": 61, "horizon": "2w", "strategy": "RSI"},
        {"ticker": "AAPL", "status": "PENDING", "score": 84, "horizon": "3m", "strategy": "Fib"},
    ], "score", 84, id="the_best_scoring_plan_wins_when_a_symbol_has_several"),
    pytest.param([
        {"ticker": "AAPL", "status": "PENDING", "score": 90, "horizon": "2w", "strategy": "RSI"},
        {"ticker": "AAPL", "status": "ACTIVE", "score": 60, "horizon": "3m", "strategy": "Fib"},
    ], "state", "active", id="an_active_plan_outranks_a_better_scoring_pending_one"),
])
def test_the_winning_plan_of_several_sets_the_signal(plans, plan_rows, key, expected):
    """Merged (v268) from test_the_best_scoring_plan_wins_when_a_symbol_has_several and
    test_an_active_plan_outranks_a_better_scoring_pending_one."""
    plans(plan_rows)
    assert build_signals(["AAPL"])["AAPL"][key] == expected


def test_an_empty_ticker_list_makes_no_plan_store_call(monkeypatch):
    called = []
    monkeypatch.setattr(
        "swingbot.admin.watchlist_rows.PlanStore",
        lambda: called.append("constructed"),
    )
    assert build_signals([]) == {}
    assert called == []


def test_signal_projection_cache_reuses_a_plans_table_version_and_returns_copies(monkeypatch):
    """A refresh with unchanged plans must not rebuild the same projection."""
    from swingbot.admin import watchlist_rows

    version = [("db", 1, 1)]
    monkeypatch.setattr(watchlist_rows, "_plans_signature", lambda: version[0])
    watchlist_rows.clear_signal_cache()
    calls = []

    class FakeStore:
        def all(self):
            calls.append("read")
            return [_FakePlan("AAPL", "ACTIVE", 78, "6w", "RSI")]

    monkeypatch.setattr(watchlist_rows, "PlanStore", FakeStore)
    first = build_signals(["AAPL"])
    first["AAPL"]["score"] = 0
    second = build_signals(["AAPL"])

    assert calls == ["read"]
    assert second["AAPL"]["score"] == 78

    # A new plans-table version invalidates the projection, even though the
    # fake store is unchanged; the real bot creates exactly this condition by
    # writing a plan row after a lifecycle transition.
    version[0] = ("db", 2, 2)
    build_signals(["AAPL"])
    assert calls == ["read", "read"]


def test_the_plans_signature_moves_with_the_trades_generation(monkeypatch):
    """v218 V218-6: same plans version, new trades generation -> a new signature."""
    from swingbot.admin import watchlist_rows
    from swingbot.core.infra import store_generation
    from tests.planning.test_plan_store_records import FakePlansRepo

    fake = FakePlansRepo()
    monkeypatch.setattr("swingbot.core.db.repositories.plans.plans_repo", lambda: fake)
    store_generation.reset()
    try:
        first = watchlist_rows._plans_signature()
        assert first == ("db", *fake.version(), 0)
        assert watchlist_rows._plans_signature() == first
        store_generation.bump("trades")
        second = watchlist_rows._plans_signature()
        assert second != first and second[:-1] == first[:-1]
        store_generation.bump("journal")
        assert watchlist_rows._plans_signature() == second
    finally:
        store_generation.reset()


def test_the_plans_signature_is_none_when_the_database_is_unreachable(monkeypatch):
    from swingbot.admin import watchlist_rows

    def boom():
        raise OSError("no database")

    monkeypatch.setattr("swingbot.core.db.repositories.plans.plans_repo", boom)
    assert watchlist_rows._plans_signature() is None


def test_a_live_price_carries_the_provider_it_came_from(bars, monkeypatch):
    """v106: the row names which provider served its live quote."""
    bars["AAPL"] = _frame([100.0] * 26)
    monkeypatch.setattr("swingbot.admin.watchlist_rows.is_priced_session_active", lambda: True)
    monkeypatch.setattr(
        "swingbot.admin.watchlist_rows.peek_cached_batch_price", lambda t: {"AAPL": 173.25}
    )
    monkeypatch.setattr("swingbot.admin.watchlist_rows.router.last_source", lambda t: "alpaca")
    assert build_market_rows(["AAPL"])["AAPL"]["price_source"] == "alpaca"


def test_a_close_price_has_no_provider_source(bars, monkeypatch):
    bars["AAPL"] = _frame([100.0] * 26)
    monkeypatch.setattr("swingbot.admin.watchlist_rows.router.last_source", lambda t: "alpaca")
    assert build_market_rows(["AAPL"])["AAPL"]["price_source"] is None
    assert build_market_rows(["ZZZZ"])["ZZZZ"]["price_source"] is None



@pytest.mark.parametrize("price, quote_price, expected_source", [
    (None, 173.25, None),
    (173.25, None, None),
    (173.25, 173.25, "alpaca"),
])
def test_a_door_quote_names_its_provider_only_beside_a_live_price(price, quote_price, expected_source):
    from swingbot.admin import market_values
    from swingbot.admin.watchlist_rows import _stamp_door

    quote = market_values.MarketQuote("AAPL", quote_price, None, None, False, None, source="alpaca")
    row = {"price": price, "price_source": None}

    assert _stamp_door(row, quote)["price_source"] == expected_source
