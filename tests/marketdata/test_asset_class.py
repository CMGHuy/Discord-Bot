import pytest
from swingbot.core.marketdata.asset_class import classify, is_rs_eligible


@pytest.mark.parametrize("symbol,expected", [
    pytest.param("AAPL", "equity", id="classify_by_resolved_symbol_shape-AAPL"),
    pytest.param("NVDA", "equity", id="classify_by_resolved_symbol_shape-NVDA"),
    pytest.param("EURUSD=X", "fx", id="classify_by_resolved_symbol_shape-EURUSD=X"),
    pytest.param("JPY=X", "fx", id="classify_by_resolved_symbol_shape-JPY=X"),
    pytest.param("GC=F", "future", id="classify_by_resolved_symbol_shape-GC=F"),
    pytest.param("CL=F", "future", id="classify_by_resolved_symbol_shape-CL=F"),
    pytest.param("^GSPC", "index", id="classify_by_resolved_symbol_shape-^GSPC"),
    pytest.param("^VIX", "index", id="classify_by_resolved_symbol_shape-^VIX"),
    pytest.param("BTC-USD", "crypto", id="resolved_crypto_forms_classify_as_crypto-BTC-USD"),
    pytest.param("ETH-USD", "crypto", id="resolved_crypto_forms_classify_as_crypto-ETH-USD"),
    # Final-review Finding 1: the real gate call site (engine.py) passes
    # the RAW watchlist string into rs_verdict() -> classify(), never a
    # pre-resolved symbol. classify() must handle these unresolved forms
    # itself, not merely a hand-resolved symbol handed to it by a test.
    pytest.param("XAUUSD", "spot_metal", id="classify_handles_unresolved_watchlist_aliases-XAUUSD"),
    pytest.param("XAGUSD", "spot_metal", id="classify_handles_unresolved_watchlist_aliases-XAGUSD"),
    pytest.param("SPX", "index", id="classify_handles_unresolved_watchlist_aliases-SPX"),
    pytest.param("BTC", "crypto", id="classify_handles_unresolved_watchlist_aliases-BTC"),
    pytest.param("BTCUSD", "crypto", id="classify_handles_unresolved_watchlist_aliases-BTCUSD"),
    # classify() vs data.py fetch-semantics finding: GOLD and OIL are
    # ALIASES keys (ticker_utils.py) that are ALSO real, fetchable Yahoo
    # tickers. data.py's get_daily_data() tries the bare symbol first and
    # only falls back to the ALIASES mapping if that fetch fails, so these
    # must classify as what actually gets fetched (equity/etf), not as
    # what their alias implies (future) -- the walk-all-candidates default
    # would otherwise wrongly exempt them from the RS gate.
    pytest.param("GOLD", "equity", id="aliases_keys_that_are_also_real_tickers_classify_by_the_bare_symbol-GOLD"),
    pytest.param("OIL", "etf", id="aliases_keys_that_are_also_real_tickers_classify_by_the_bare_symbol-OIL"),
    pytest.param("GC=F", "future", id="futures_and_other_aliases_are_unchanged-GC=F"),
    pytest.param("SI=F", "future", id="futures_and_other_aliases_are_unchanged-SI=F"),
    pytest.param("XAU", "future", id="futures_and_other_aliases_are_unchanged-XAU"),
    pytest.param("GOLD", "equity", id="futures_and_other_aliases_are_unchanged-GOLD"),
])
def test_classify_by_symbol(symbol, expected):
    """Merged (v268) from test_classify_by_resolved_symbol_shape,
    test_resolved_crypto_forms_classify_as_crypto,
    test_classify_handles_unresolved_watchlist_aliases,
    test_aliases_keys_that_are_also_real_tickers_classify_by_the_bare_symbol
    and test_futures_and_other_aliases_are_unchanged."""
    assert classify(symbol) == expected


def test_etfs_classify_as_etf_via_the_universe_table():
    assert classify("SPY") == "etf"
    assert classify("XLK") == "etf"


@pytest.mark.parametrize("symbol,eligible", [
    pytest.param("EURUSD=X", False, id="non_equities_are_not_rs_eligible-EURUSD=X"),
    pytest.param("GC=F", False, id="non_equities_are_not_rs_eligible-GC=F"),
    pytest.param("^GSPC", False, id="non_equities_are_not_rs_eligible-^GSPC"),
    pytest.param("AAPL", True, id="equities_and_etfs_are_rs_eligible-AAPL"),
    pytest.param("SPY", True, id="equities_and_etfs_are_rs_eligible-SPY"),
    pytest.param("XAUUSD", False, id="unresolved_and_resolved_non_equity_forms_are_not_rs_eligible-XAUUSD"),
    pytest.param("SPX", False, id="unresolved_and_resolved_non_equity_forms_are_not_rs_eligible-SPX"),
    pytest.param("BTC", False, id="unresolved_and_resolved_non_equity_forms_are_not_rs_eligible-BTC"),
    pytest.param("BTCUSD", False, id="unresolved_and_resolved_non_equity_forms_are_not_rs_eligible-BTCUSD"),
    pytest.param("BTC-USD", False, id="unresolved_and_resolved_non_equity_forms_are_not_rs_eligible-BTC-USD"),
    pytest.param("GOLD", True, id="aliases_keys_that_are_also_real_tickers_are_rs_eligible-GOLD"),
    pytest.param("OIL", True, id="aliases_keys_that_are_also_real_tickers_are_rs_eligible-OIL"),
])
def test_rs_eligibility_by_symbol(symbol, eligible):
    """Merged (v268) from test_non_equities_are_not_rs_eligible (RS-vs-SPY is
    meaningless for FX, futures and indices), test_equities_and_etfs_are_rs_eligible,
    test_unresolved_and_resolved_non_equity_forms_are_not_rs_eligible (the gate must
    never fire on an unresolved alias) and
    test_aliases_keys_that_are_also_real_tickers_are_rs_eligible (GOLD and OIL fetch
    ordinary equity/ETF data, so they must NOT be exempted)."""
    assert is_rs_eligible(symbol) is eligible


def test_classification_uses_the_resolved_symbol_not_the_alias():
    """XAUUSD resolves to GC=F. The gate must classify what was actually
    fetched, not the alias the user typed.

    ticker_utils exposes candidate_symbols(ticker) -> list[str] (there is no
    resolve_ticker); candidate_symbols("XAUUSD")[0] is "XAUUSD" (not valid in
    Yahoo), so [1] is "GC=F" (the actual resolved symbol).
    """
    from swingbot.core.marketdata.ticker_utils import candidate_symbols
    assert classify(candidate_symbols("XAUUSD")[1]) == "future"


def test_crypto_is_not_rs_eligible():
    assert is_rs_eligible("BTC-USD") is False


@pytest.mark.parametrize("symbol", ["XAUUSD", "XAGUSD", " xauusd "])
def test_spot_metals_classify_before_the_alias_walk(symbol):
    """v109: XAUUSD is spot-priced now, not an alias of GC=F."""
    assert classify(symbol) == "spot_metal"
    assert is_rs_eligible(symbol) is False
