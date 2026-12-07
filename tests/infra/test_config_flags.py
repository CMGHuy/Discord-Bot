import pytest

from swingbot import config


def test_flags_default_to_fully_live():
    assert config.PLAN_ENGINE_V2 == "on"
    assert config.SCALE_OUT_ENABLED is True
    assert config.INTRADAY_MANAGER_V2 is True


def test_plan_engine_v2_choices():
    f = next(f for f in config.FIELDS if f.attr == "PLAN_ENGINE_V2")
    assert {v for v, _ in f.options} == {"off", "shadow", "on"}


def test_invalid_mode_falls_back_to_off():
    f = next(f for f in config.FIELDS if f.attr == "PLAN_ENGINE_V2")
    assert config._cast(f, "banana") == "off"
    assert config._cast(f, "SHADOW") == "shadow"


def test_v47_throughput_fields_exist_with_documented_defaults():
    """v47: the scan's cache-freshness bar and the offline-replay process-pool
    size are configurable, and their defaults match the spec. FETCH_WORKERS=0
    means auto -- a Field default is a string cast by int(), so a computed
    cpu_count default cannot live in the schema."""
    by_key = {f.key: f for f in config.FIELDS}

    assert by_key["SCAN_CACHE_MAX_AGE_HOURS"].default == "6"
    assert by_key["FETCH_WORKERS"].default == "0"

    # Both are integers on the module after parsing, not raw strings.
    assert isinstance(config.SCAN_CACHE_MAX_AGE_HOURS, int)
    assert isinstance(config.FETCH_WORKERS, int)

    # The scan's freshness bar must sit BELOW data_refresh's own 12h daily
    # window, or the scan would trust a frame the refresh loop already
    # considers due for replacement.
    from swingbot.core.marketdata.data_refresh import REFRESH_HOURS
    assert config.SCAN_CACHE_MAX_AGE_HOURS < REFRESH_HOURS["daily"]


def test_v55_batch_fetch_fields_exist_with_documented_defaults():
    """v55: the scan's batched cold-OHLCV and live-price fetches are all
    configurable, and their defaults match the spec."""
    by_key = {f.key: f for f in config.FIELDS}

    assert by_key["BATCH_FETCH_CHUNK_SIZE"].default == "100"
    assert by_key["COLD_FETCH_TIMEOUT_SECONDS"].default == "180"
    assert by_key["LIVE_PRICE_TIMEOUT_SECONDS"].default == "60"

    assert isinstance(config.BATCH_FETCH_CHUNK_SIZE, int)
    assert isinstance(config.COLD_FETCH_TIMEOUT_SECONDS, int)
    assert isinstance(config.LIVE_PRICE_TIMEOUT_SECONDS, int)


def test_intraday_rth_only_defaults_on():
    assert config.INTRADAY_RTH_ONLY is True


def test_v70_extended_hours_fields_exist_with_documented_defaults():
    """v70: the extended-hours exit check ships on, the quiet window is
    23:00-08:00 Berlin time (the operator's own clock, not the market's),
    and a breach needs two consecutive polls to confirm."""
    by_key = {f.key: f for f in config.FIELDS}

    assert by_key["EXTENDED_HOURS_EXIT_CHECK"].default == "true"
    assert by_key["QUIET_HOURS_START_BERLIN"].default == "23"
    assert by_key["QUIET_HOURS_END_BERLIN"].default == "8"
    assert by_key["EXTENDED_HOURS_DEBOUNCE_TICKS"].default == "2"

    assert isinstance(config.EXTENDED_HOURS_EXIT_CHECK, bool)
    assert isinstance(config.QUIET_HOURS_START_BERLIN, int)
    assert isinstance(config.QUIET_HOURS_END_BERLIN, int)
    assert isinstance(config.EXTENDED_HOURS_DEBOUNCE_TICKS, int)

    assert by_key["EXTENDED_HOURS_EXIT_CHECK"].section == "Plan Engine v2"


def test_health_config_fields_exist_with_documented_defaults():
    from swingbot import config

    assert config.HEALTH_ALERT_AFTER_FAILURES == 3
    assert hasattr(config, "DISCORD_CHANNEL_OPS_ID")

    # FIELDS (config.py:95) is the single source of truth for every
    # .env-driven setting; a field missing from it is invisible to the
    # admin UI and to SIGHUP hot-reload.
    keys = {f.key for f in config.FIELDS}
    assert "DISCORD_CHANNEL_OPS_ID" in keys
    assert "HEALTH_ALERT_AFTER_FAILURES" in keys


def test_v81_trail_notify_min_r_field_exists_with_documented_default():
    """v81: the execution feed pings MOVE STOP once the resting stop has moved
    this many R from the stop last delivered."""
    by_key = {f.key: f for f in config.FIELDS}
    field = by_key["TRAIL_NOTIFY_MIN_R"]

    assert field.default == "0.25"
    assert field.type == "float"
    assert (field.min, field.max) == (0.01, 1.0)
    assert field.section == "Plan Engine v2"
    assert isinstance(config.TRAIL_NOTIFY_MIN_R, float)


def test_v87_market_data_timeframes_default_archives_15m_and_5m():
    from swingbot.core.marketdata.data_store import timeframe_name

    by_key = {f.key: f for f in config.FIELDS}
    names = [t.strip() for t in by_key["MARKET_DATA_TIMEFRAMES"].default.split(",")]
    assert names == ["monthly", "weekly", "daily", "hourly", "15min", "5min"]
    assert [timeframe_name(n) for n in names] == names
    assert "1min" not in names


def test_v93_strategy_alert_fields():
    by_key = {f.key: f for f in config.FIELDS}
    mode = by_key["STRATEGY_ALERTS_MODE"]
    assert mode.default == "off"
    assert {v for v, _ in mode.options} == {"off", "shadow", "live"}
    assert config._cast(mode, "banana") == "off"
    assert config._cast(mode, "LIVE") == "live"
    assert config.STRATEGY_ALERTS_MODE == "off"
    allow = by_key["STRATEGY_ALERTS_LIVE_STRATEGIES"]
    assert allow.default == ""
    assert isinstance(config.STRATEGY_ALERTS_LIVE_STRATEGIES, str)


@pytest.mark.invariant
def test_v192_knobs_default_off():
    by_key = {f.key: f for f in config.FIELDS}
    assert by_key["MARKET_ENTRY_NEXT_OPEN"].default == "false"
    assert by_key["GAP_RECLAIM_ATR"].default == "0"
    assert isinstance(config.MARKET_ENTRY_NEXT_OPEN, bool)
    assert isinstance(config.GAP_RECLAIM_ATR, float)
