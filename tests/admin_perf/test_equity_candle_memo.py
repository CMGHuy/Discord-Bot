"""v250 V250-18: /equity/candles memoises its candle build (spec B5, B7.4; Testing B5).

The memo holds the built series before fill_flat; fill_flat(now), limit/before
paging and as_of run per request. mtm keys on the md5 of the samples rows the
timeframe reads; realized on the closed-book and account fingerprints plus the
trades version and NOTIFY generation (open trades' banked legs). A realized miss
reads its trades past the v218 store snapshot (partner 2026-12-01)."""
import copy
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.analytics import fingerprints
from swingbot.core.db.repositories.equity_samples import EquitySampleRepository
from swingbot.core.infra import store_generation, store_snapshot
from tests.store_seed import seed_store

URL = "/api/v1/equity/candles"
BASE = 10000.0


def _at(day, hour, minute=0):
    return datetime(2026, 10, day, hour, minute, tzinfo=timezone.utc)


def _row(at, value, *, source="live", kind="point"):
    return {"at": at, "realized_balance": Decimal(str(value)), "unrealized_pnl": Decimal("0"),
            "equity": Decimal(str(value)), "open_n": 0, "skipped_n": 0, "source": source,
            "kind": kind, "backfill_run": "r1@bars-asof-2026-10-13" if source == "backfill" else None}


def _live_days():
    """Wed 14 and Thu 15 Oct 2026, New York session hours (as tests/admin/test_api_v1_equity.py)."""
    EquitySampleRepository().upsert_many([
        _row(_at(14, 13, 35), 10000), _row(_at(14, 15), 10100), _row(_at(14, 19, 55), 10050),
        _row(_at(15, 13, 35), 10080), _row(_at(15, 19, 55), 10200),
    ])


def _trade(tid, pnl, closed_at, status=None):
    return {"id": tid, "ticker": "AAPL", "direction": "bullish",
            "status": status or ("win" if pnl > 0 else "loss"),
            "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + pnl / 10, "shares": 10.0,
            "opened_at": "2026-10-13T14:00:00+00:00", "closed_at": closed_at,
            "realized_pnl_amount": pnl, "ledger": "main", "horizon_key": "1m", "strategy": "RSI"}


def _account(base=BASE):
    seed_store("account", {"base_balance": base, "balance": base, "risk_pct": 1.0,
                           "max_position_pct": 20.0, "sizing_mode": "risk_pct",
                           "balance_history": []})


@pytest.fixture
def eq(admin_app, monkeypatch):
    """The equity module after admin_app's reloads, its memo empty, now pinned to Thu 15 Oct."""
    from swingbot.admin.api_v1 import equity
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    monkeypatch.setattr(equity, "_now", lambda: _at(15, 20, 30))
    equity.reset_candle_memo()
    _account()
    yield equity
    equity.reset_candle_memo()


@pytest.fixture
def builds(eq, monkeypatch):
    """Counts real builds: one entry per _mtm or _realized call."""
    calls = []
    real_mtm, real_realized = eq._mtm, eq._realized
    monkeypatch.setattr(eq, "_mtm", lambda tf: calls.append(("mtm", tf)) or real_mtm(tf))
    monkeypatch.setattr(eq, "_realized", lambda tf: calls.append(("realized", tf)) or real_realized(tf))
    return calls


def test_a_second_request_with_unchanged_samples_is_a_memo_hit(eq, builds, logged_in):
    _live_days()
    first = logged_in.get(URL).get_json()
    second = logged_in.get(URL).get_json()
    assert first == second
    assert builds == [("mtm", "1D")]


def test_an_empty_series_is_a_memo_hit_too(eq, builds, logged_in):
    first = logged_in.get(URL).get_json()                         # no samples recorded
    second = logged_in.get(URL).get_json()
    assert first["candles"] == second["candles"] == []
    assert builds == [("mtm", "1D")]


def test_a_memo_hit_with_a_later_now_changes_only_as_of_and_the_flat_fill(eq, builds, logged_in,
                                                                           monkeypatch):
    _live_days()
    before = logged_in.get(URL).get_json()
    monkeypatch.setattr(eq, "_now", lambda: _at(19, 20, 30))          # Mon 19 Oct, two weekdays later
    after = logged_in.get(URL).get_json()
    assert builds == [("mtm", "1D")]
    assert after["as_of"] != before["as_of"]
    assert after["candles"][:len(before["candles"])] == before["candles"]
    extra = after["candles"][len(before["candles"]):]
    close = before["candles"][-1]["c"]
    assert extra and all((c["o"], c["h"], c["l"], c["c"], c["change"], c["samples"])
                         == (close, close, close, close, 0.0, 0) for c in extra)
    rest = lambda body: {k: v for k, v in body.items() if k not in ("as_of", "candles")}  # noqa: E731
    assert rest(after) == rest(before)


def test_limit_and_before_page_the_memoised_series(eq, builds, logged_in):
    _live_days()
    full = logged_in.get(URL).get_json()["candles"]
    (latest,) = logged_in.get(URL + "?limit=1").get_json()["candles"]
    older = logged_in.get(URL, query_string={"before": full[-1]["t"]}).get_json()["candles"]
    assert builds == [("mtm", "1D")]
    assert latest == full[-1] and older == full[:-1]


def test_an_updated_sample_with_the_same_count_rebuilds(eq, builds, logged_in):
    _live_days()
    first = logged_in.get(URL).get_json()["candles"]
    EquitySampleRepository().upsert_many([_row(_at(15, 19, 55), 10300)])   # same (at, source, kind)
    second = logged_in.get(URL).get_json()["candles"]
    assert len(builds) == 2
    assert second[-1]["c"] == 10300.0 and first[-1]["c"] == 10200.0


def test_backfill_rows_move_the_daily_key_but_never_the_intraday_one(eq, logged_in):
    _live_days()
    hourly, daily = eq._candle_memo_key("1H", "mtm"), eq._candle_memo_key("1D", "mtm")
    EquitySampleRepository().upsert_many([_row(_at(13, 20), 9920, source="backfill")])
    assert eq._candle_memo_key("1H", "mtm") == hourly
    assert eq._candle_memo_key("1D", "mtm") != daily
    assert hourly[:2] == ("mtm", "1H") and eq._sources("1H") == ("live",)
    assert eq._sources("1D") == ("live", "backfill")


def test_the_realized_key_moves_on_a_close(eq, logged_in):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    key = eq._candle_memo_key("1D", "realized")
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00"),
                          _trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    assert eq._candle_memo_key("1D", "realized") != key


def test_the_realized_key_moves_on_an_open_trades_edit_the_closed_book_ignores(eq, logged_in):
    closed = _trade("t1", 50.0, "2026-10-14T15:00:00+00:00")
    seed_store("trades", [closed, _trade("t9", 0.0, None, status="open")])
    key, book = eq._candle_memo_key("1D", "realized"), fingerprints.read_all()["trades"]
    seed_store("trades", [{**_trade("t9", 0.0, None, status="open"), "shares": 5.0}])   # the open row only
    assert fingerprints.read_all()["trades"] == book          # the closed book did not move ...
    assert eq._candle_memo_key("1D", "realized") != key        # ... the realized key still does


def test_the_realized_key_moves_on_a_base_balance_edit(eq, logged_in):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    key = eq._candle_memo_key("1D", "realized")
    _account(base=12000.0)
    assert eq._candle_memo_key("1D", "realized") != key


def _pin_version(eq, monkeypatch):
    """The trades version held still, so another key input has to move the key."""
    monkeypatch.setattr(eq, "trades_repo", lambda: SimpleNamespace(version=lambda: (1, "pinned")))


def test_the_realized_key_moves_on_the_notify_generation_alone(eq, logged_in, monkeypatch):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    _pin_version(eq, monkeypatch)
    generations = {"trades": 1}
    monkeypatch.setattr(eq.store_generation, "generation", generations.__getitem__)
    key = eq._candle_memo_key("1D", "realized")
    assert eq._candle_memo_key("1D", "realized") == key        # nothing moved yet
    generations["trades"] = 2                                   # a NOTIFY, rows unchanged
    assert eq._candle_memo_key("1D", "realized") != key


def test_the_realized_key_moves_on_a_close_the_version_and_generation_miss(eq, logged_in,
                                                                           monkeypatch):
    _pin_version(eq, monkeypatch)
    monkeypatch.setattr(eq.store_generation, "generation", lambda concern: 1)
    seed_store("trades", [_trade("t9", 0.0, None, status="open")])
    key = eq._candle_memo_key("1D", "realized")
    seed_store("trades", [_trade("t9", 50.0, "2026-10-14T15:00:00+00:00")])
    assert eq._candle_memo_key("1D", "realized") != key


def test_a_realized_hit_equals_the_unmemoised_body(eq, builds, logged_in, monkeypatch):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00"),
                          _trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    logged_in.get(URL + "?basis=realized")
    hit = logged_in.get(URL + "?basis=realized").get_json()
    assert builds == [("realized", "1D")]
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    assert logged_in.get(URL + "?basis=realized").get_json() == hit


def test_the_switch_off_bypasses_the_memo(eq, builds, logged_in, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    monkeypatch.setattr(eq, "_candle_memo_key", lambda tf, basis: pytest.fail("key read while off"))
    _live_days()
    logged_in.get(URL)
    logged_in.get(URL)
    assert builds == [("mtm", "1D"), ("mtm", "1D")] and not eq._CANDLE_MEMO


def test_no_request_writes_into_a_memoised_candle(eq, logged_in, monkeypatch):
    _live_days()
    logged_in.get(URL)
    (stored,) = eq._CANDLE_MEMO.values()
    snapshot = copy.deepcopy(stored)
    monkeypatch.setattr(eq, "_now", lambda: _at(19, 20, 30))
    logged_in.get(URL + "?limit=2")
    logged_in.get(URL, query_string={"before": stored[-1]["t"]})
    (after,) = eq._CANDLE_MEMO.values()
    assert after == snapshot


def test_the_memo_keeps_the_32_most_recently_used_entries(eq, monkeypatch):
    current = {"k": 0}
    monkeypatch.setattr(eq, "_candle_memo_key", lambda tf, basis: ("k", current["k"]))
    monkeypatch.setattr(eq, "_mtm", lambda tf: [{"t": f"c{current['k']}"}])
    for k in range(32):                                              # keys 0..31 fill the memo
        current["k"] = k
        eq._built_candles("1D", "mtm")
    current["k"] = 0
    assert eq._built_candles("1D", "mtm") == [{"t": "c0"}]          # a hit makes 0 the newest
    current["k"] = 32                                                # the 33rd key evicts 1
    eq._built_candles("1D", "mtm")
    assert len(eq._CANDLE_MEMO) == eq._CANDLE_MEMO_SIZE == 32
    assert ("k", 0) in eq._CANDLE_MEMO and ("k", 1) not in eq._CANDLE_MEMO


def test_reset_empties_the_memo(eq, logged_in):
    _live_days()
    logged_in.get(URL)
    assert eq._CANDLE_MEMO
    eq.reset_candle_memo()
    assert not eq._CANDLE_MEMO


@pytest.fixture
def stale_snapshot(eq, snapshot_on, monkeypatch):
    """As V250-17c's notify_late: the snapshot vouches for rows a V218-1 write replaced."""
    monkeypatch.setattr(store_generation, "token", lambda: (0, 0, 0))
    monkeypatch.setattr(store_snapshot, "_query_versions", lambda: ("v218-1", "unmoved"))
    store_snapshot.reset()
    return eq


def test_a_realized_miss_reads_past_a_snapshot_the_notify_has_not_reached(stale_snapshot, logged_in,
                                                                          monkeypatch):
    one = [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")]
    seed_store("trades", one)
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    stale = logged_in.get(URL + "?basis=realized").get_json()      # the snapshot holds one trade
    seed_store("trades", one + [_trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    miss = logged_in.get(URL + "?basis=realized")                  # new key: a memo miss
    assert "snap;desc=off" in miss.headers["Server-Timing"]
    monkeypatch.setattr(config, "ADMIN_STORE_SNAPSHOT", "off", raising=False)
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    truth = logged_in.get(URL + "?basis=realized").get_json()      # straight from the database
    assert truth["candles"] != stale["candles"]
    assert miss.get_json() == truth, "a stale snapshot book was filed under the new key"


def test_the_switch_off_never_reads_past_the_snapshot(eq, builds, logged_in, monkeypatch):
    direct = []
    monkeypatch.setattr(eq.store_snapshot, "read_direct", lambda: direct.append(1))
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    assert logged_in.get(URL + "?basis=realized").status_code == 200
    assert builds == [("realized", "1D")] and direct == [] and not eq._CANDLE_MEMO


def test_only_a_realized_miss_reads_past_the_snapshot(eq, builds, logged_in, monkeypatch):
    direct = []
    monkeypatch.setattr(eq.store_snapshot, "read_direct", lambda: direct.append(1))
    _live_days()
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    logged_in.get(URL)                                             # mtm miss
    logged_in.get(URL + "?basis=realized")                         # realized miss
    logged_in.get(URL + "?basis=realized")                         # realized hit: loads no trades
    assert builds == [("mtm", "1D"), ("realized", "1D")] and direct == [1]


# --- v250 final fix F5 ------------------------------------------------------------------------


def test_realized_legs_read_an_open_trade_field_the_open_trades_fingerprint_skips():
    """Why the realized key keeps the trades version and generation rather than keying on
    ``read_all()["open_trades"]``: a banked leg's amount reads ``shares``, which
    ``OPEN_TRADE_FIELDS`` leaves out (widening it would rebuild performance views too)."""
    from swingbot.core.tracking import equity as tracking_equity
    leg = {"fraction": 0.5, "exit_price": 110.0, "closed_at": "2026-10-14T15:00:00+00:00", "r": 2.0}
    trade = {**_trade("t9", 0.0, None, status="open"), "legs": [leg]}
    assert "shares" not in fingerprints.OPEN_TRADE_FIELDS
    assert (tracking_equity.realized_legs([trade])
            != tracking_equity.realized_legs([{**trade, "shares": 20.0}]))


@pytest.mark.parametrize("basis", ["mtm", "realized"])
def test_a_failing_key_read_bypasses_the_memo_and_serves_as_phase_a(eq, builds, logged_in,
                                                                     monkeypatch, basis):
    direct = []
    monkeypatch.setattr(eq.store_snapshot, "read_direct", lambda: direct.append(1))

    def boom(*_a, **_kw):
        raise RuntimeError("db down")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    monkeypatch.setattr(fingerprints, "equity_samples_fp", boom)
    _live_days()
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    for _ in range(2):
        assert logged_in.get(URL + f"?basis={basis}").status_code == 200
    assert builds == [(basis, "1D")] * 2 and not eq._CANDLE_MEMO and direct == []
