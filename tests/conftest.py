"""Shared synthetic-OHLCV builders for backtest/entry-filter tests.

All series are deterministic (fixed seed where randomness is used) so
test failures are reproducible.
"""
import logging
import os
import sys

import numpy as np
import pandas as pd
import pytest

from tests.db.conftest import db_committed, db_conn, db_engine, db_engine_empty, store_db  # noqa: F401


@pytest.hookimpl(trylast=True)
def pytest_runtest_call(item):
    """Keep caplog assertions independent of prior tests' runtime settings.

    Admin and bot imports legitimately configure the process root logger from
    ``LOG_LEVEL``. In a shared pytest/xdist worker that setting otherwise
    survives into unrelated tests and suppresses warning/error records before
    ``caplog`` can observe them. Production keeps its configured level; only
    the test process receives this per-test baseline.
    """
    root = logging.getLogger()
    logging.disable(logging.NOTSET)
    root.setLevel(logging.WARNING)


def make_ohlcv(closes, spread_pct=1.0, volumes=None, start="2019-01-01"):
    """Build an OHLCV frame from a close series. High/Low straddle the close
    by spread_pct/2 each side; Open is the prior close."""
    closes = np.asarray(closes, dtype=float)
    n = len(closes)
    idx = pd.bdate_range(start, periods=n)
    half = closes * (spread_pct / 100) / 2
    open_ = np.concatenate([[closes[0]], closes[:-1]])
    vol = np.full(n, 1_000_000.0) if volumes is None else np.asarray(volumes, dtype=float)
    return pd.DataFrame(
        {"Open": open_, "High": closes + half, "Low": closes - half,
         "Close": closes, "Volume": vol},
        index=idx,
    )


def make_trend_df(n, daily_pct, start_price=100.0, spread_pct=2.0):
    closes = start_price * (1 + daily_pct / 100) ** np.arange(n)
    return make_ohlcv(closes, spread_pct=spread_pct)


def assert_rendered(path, min_colors=16):
    """Assert `path` is a real rendered chart, not a blank canvas or a stub.

    Replaces the `os.path.getsize(path) > N` proxy the chart tests used to
    share. That proxy conflated "big file" with "actually drew something": it
    passed for a large blank canvas, and it broke the moment render DPI
    changed (at dpi=30 a genuine treemap render came in at 3719 bytes against
    a 5000-byte threshold). Counting distinct colors is resolution-
    independent, so it survives any DPI and is a strictly stronger check.
    """
    from PIL import Image

    assert os.path.exists(path), f"no file at {path}"
    with Image.open(path) as img:
        img.load()
        assert img.width > 0 and img.height > 0, f"{path} has zero extent"
        colors = img.convert("RGB").getcolors(maxcolors=1 << 24)
    assert colors is not None, f"{path}: too many colors to count (unexpected)"
    assert len(colors) >= min_colors, (
        f"{path} looks blank: only {len(colors)} distinct colors "
        f"(expected >= {min_colors})"
    )


def assert_entry_invariants(bull, bear, df):
    """Every entry function must return clean, aligned, non-overlapping booleans."""
    for s in (bull, bear):
        assert s.dtype == bool, f"dtype is {s.dtype}, expected bool"
        assert s.index.equals(df.index)
        assert not s.isna().any()
    assert not (bull & bear).any(), "a bar fired bullish AND bearish"


TEST_DPI = 30


@pytest.fixture
def no_short_interest_queue(monkeypatch):
    """v183: building a SHORT plan with SHORT_RISK_NOTICE on (the default)
    queues every short-interest cache miss via ``request_refresh`` into
    ``config.DATA_DIR`` -- the checkout's real ``data/`` unless the test moved
    it. Files that build short plans on the real DATA_DIR opt in with
    ``pytestmark = pytest.mark.usefixtures("no_short_interest_queue")``; the
    notice itself still renders (a miss reads as not checked)."""
    from swingbot.core.market import short_interest
    monkeypatch.setattr(short_interest, "request_refresh", lambda ticker: None)


_DOTENV_PINNED_TO_DEFAULT = (
    "AVWAP_LEVELS_ENABLED", "DEFAULT_HISTORY_PERIOD", "MAX_POSITION_SIZE_PCT",
    "MAX_STOP_LOSS_PCT", "MIN_REWARD_PCT", "POSITION_SIZE_PCT_OF_ACCOUNT",
    "RISK_PER_TRADE_PCT",
)


@pytest.fixture(autouse=True, scope="session")
def _no_provider_settings_from_dotenv():
    """``config`` loads the checkout's ``.env`` at import, so a dev machine
    with real Alpaca keys, or production's ``MARKETDATA_LAYER=count``, would
    route every price/history test to a live path instead of its mock. Pin
    both to the shipped defaults for the whole session (session-scoped so
    module-scoped fixtures see them too); a test that wants another value
    sets it itself with ``monkeypatch.setattr``."""
    from swingbot import config
    with pytest.MonkeyPatch.context() as monkeypatch:
        _pin_dotenv_settings(config, monkeypatch)
        yield


@pytest.fixture(autouse=True)
def _yf_fallback_session_open(monkeypatch):
    """v260 B5: the 1m yfinance fallback is skipped outside the US extended
    session. Tests fake the download and must not depend on the wall clock,
    so the gate reads open unless a test patches it itself."""
    data = sys.modules.get("swingbot.core.marketdata.data")
    if data is not None and hasattr(data, "is_extended_session_open"):
        monkeypatch.setattr(data, "is_extended_session_open", lambda now=None: True)


@pytest.fixture(autouse=True)
def _repin_dotenv_settings(monkeypatch):
    """A test that calls ``config.reload()`` re-reads ``.env`` into the module
    globals and undoes the session pin for everything after it; re-pin per
    test so order never matters."""
    from swingbot import config
    _pin_dotenv_settings(config, monkeypatch)


def _pin_dotenv_settings(config, monkeypatch):
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "")
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    # v227: the feed-post recorder writes through the side engine, which reads
    # config.DATABASE_URL (the .env database), not the per-worker test engine.
    # Off for every test; recorder tests switch it on with their own database.
    monkeypatch.setattr(config, "FEED_POSTS_ENABLED", False)
    # v239: the bear-regime pass fetches SPY/^VIX and writes market_regime_days;
    # off for every test, the regime tests switch it on with their own fakes.
    monkeypatch.setattr(config, "BEAR_REGIME_MODE", "off")
    # v259: the intraday trend pass fetches SPY 15-minute bars and writes
    # intraday_trend_flips / _holds; off for every test, the intraday tests
    # switch it on with their own fakes.
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "off")
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", False)
    monkeypatch.setattr(config, "INTRADAY_TREND_SHORT", False)
    # v271: about 39 test files drive the live scan lane with old-dated
    # make_ohlcv frames, and the live lane passes `now`, so the stale-frame
    # guard would skip every ticker. The refresher's date rule would likewise
    # re-mark fixture files stale. Off for every test; the v271 guard and
    # refresher tests switch them on themselves.
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "off")
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "off")
    # v276: a developer .env may run shadow/java delivery or publish plan events
    # against a local broker; every test starts in python mode with publishing off,
    # and the v276 tests switch them on themselves.
    monkeypatch.setattr(config, "ALERT_DELIVERY", "python")
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", "off")
    # Strategy/plan knobs a deployment tunes in .env; the goldens and witnesses
    # replay the shipped defaults.
    by_key = {f.key: f for f in config.FIELDS}
    for key in _DOTENV_PINNED_TO_DEFAULT:
        f = by_key[key]
        monkeypatch.setattr(config, f.attr, config._cast(f, f.default))


#: v276: the skip reason of every @pytest.mark.kafka test. It must not contain
#: scripts/dev/ci_skip_guard.py's DB_SKIP_MARKER: CI has no broker, and a
#: skipped broker test is expected there, not a broken database service.
KAFKA_SKIP_REASON = "KAFKA_TEST_BOOTSTRAP not set: local-only broker test"


@pytest.fixture
def kafka_bootstrap():
    """v276: the local broker for @pytest.mark.kafka tests -- the
    KAFKA_TEST_BOOTSTRAP environment variable, else config.KAFKA_TEST_BOOTSTRAP;
    skips the test when neither is set."""
    from swingbot import config
    bootstrap = (os.getenv("KAFKA_TEST_BOOTSTRAP")
                 or getattr(config, "KAFKA_TEST_BOOTSTRAP", "") or "").strip()
    if not bootstrap:
        pytest.skip(KAFKA_SKIP_REASON)
    return bootstrap


@pytest.fixture(autouse=True)
def _low_dpi_renders(monkeypatch):
    """Render test charts at a low DPI -- the tier's dominant cost is raster
    resolution, which nothing asserts on.

    The chart tests draw 16x9 figures at dpi=110-150; forcing dpi=30 measured
    the 5 core chart files down from 84s to 44s. Safe because the render
    assertions are `assert_rendered`, which counts colors rather than bytes
    (see T9/T10) -- the byte-threshold proxies this would have broken are gone.

    Set SWINGBOT_TEST_FULL_DPI=1 to render at production fidelity when you
    need to actually look at a test-generated PNG.
    """
    if os.environ.get("SWINGBOT_TEST_FULL_DPI"):
        return

    # Only patch when matplotlib is already loaded. A chart test imports it at
    # module scope, so it is present by the time this runs; a non-chart test
    # never triggers the import. This keeps the fast tier free of matplotlib's
    # 3.8s-per-process import, which is much of why that tier is fast at all.
    if "matplotlib" not in sys.modules:
        return

    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure

    def _forced(fn):
        def wrapper(*args, **kwargs):
            kwargs["dpi"] = TEST_DPI
            return fn(*args, **kwargs)
        return wrapper

    monkeypatch.setattr(Figure, "savefig", _forced(Figure.savefig))
    monkeypatch.setattr(plt, "figure", _forced(plt.figure))
    monkeypatch.setattr(plt, "subplots", _forced(plt.subplots))


@pytest.fixture
def uptrend_df():
    return make_trend_df(500, +0.20)


@pytest.fixture
def downtrend_df():
    return make_trend_df(500, -0.20)


@pytest.fixture
def flat_df():
    return make_ohlcv(np.full(500, 100.0), spread_pct=0.1)


@pytest.fixture
def market_df():
    """1500 bars of seeded random walk with drift + volatility clustering --
    realistic enough for smoke/invariant tests across strategies."""
    rng = np.random.default_rng(42)
    rets = rng.normal(0.0005, 0.015, 1500)
    closes = 100 * np.cumprod(1 + rets)
    vols = rng.integers(500_000, 3_000_000, 1500).astype(float)
    return make_ohlcv(closes, spread_pct=2.0, volumes=vols)


@pytest.fixture
def restore_root_logging():
    """Snapshot the root logger's handlers and level; restore both afterwards.

    configure_logging() (swingbot/core/infra/logsetup.py) replaces the root
    handlers it owns. A test calling it without this fixture would leave its
    tmp-file handler on the process root for every later test in the worker.
    """
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    yield root
    for handler in root.handlers[:]:
        if handler not in saved_handlers:
            root.removeHandler(handler)
            handler.close()
    for handler in saved_handlers:
        if handler not in root.handlers:
            root.addHandler(handler)
    root.setLevel(saved_level)
    # v261: configure_bot_logging / setup_logging also install event handlers,
    # one of them on the discord.http logger, which the root snapshot above misses.
    from swingbot.core.infra.event_handlers import uninstall_event_handlers
    uninstall_event_handlers()


@pytest.fixture(scope="session")
def _events_session_dir(tmp_path_factory):
    """One scratch events directory per test worker (v261)."""
    return str(tmp_path_factory.mktemp("events"))


@pytest.fixture(autouse=True)
def _events_strict_sandbox(_events_session_dir, monkeypatch):
    """v261: an uncatalogued or incomplete event fails the test that emits it, and no
    test ever writes the repo's logs/events/. Never relax this to pass a test: fix
    the emit site's fields (plan index § Global Constraints)."""
    from swingbot import config
    from swingbot.core.infra import events

    monkeypatch.setattr(config, "EVENTS_DIR", _events_session_dir, raising=False)
    events.set_strict(True)
    yield
    events.set_strict(False)


@pytest.fixture(autouse=True)
def _store_database(request, monkeypatch):
    """v116 Phase 4: every store is Postgres. A test that reaches get_engine()
    gets this worker's test database -- lazily, so a test that never touches
    a store opens nothing -- and the tables it touched are truncated after it.
    With db-test down, such a test skips with the start command."""
    import sqlalchemy as sa

    from swingbot.core.db import engine as engine_module
    from swingbot.core.db.repositories import base as base_module
    from swingbot.core.db.schema import METADATA
    used = {}
    if request.node.get_closest_marker("real_engine"):
        yield
        return

    def lazy():
        if "engine" not in used:
            used["engine"] = request.getfixturevalue("db_engine")
        return used["engine"]

    monkeypatch.setattr(engine_module, "get_engine", lazy)
    monkeypatch.setattr(base_module, "get_engine", lazy)
    # scripts/db/import_settings_audit.py binds the name at import time, so the two
    # patches above do not reach it; without this it talks to the shared base database.
    import importlib
    try:
        monkeypatch.setattr(importlib.import_module("scripts.db.import_settings_audit"), "get_engine", lazy)
    except ImportError:
        pass
    yield
    if used:
        names = ", ".join(table.name for table in METADATA.sorted_tables)
        with used["engine"].begin() as conn:
            conn.execute(sa.text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
