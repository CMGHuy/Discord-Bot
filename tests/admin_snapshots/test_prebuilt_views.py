"""v250 V250-12: the prebuilt view registry, its keys and the build stamp (spec B2, B6, B7)."""
import datetime as dt

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics import aggregate, dashboard_ledger
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.analytics.scope import BookScope
from swingbot.core.db import engine
from swingbot.core.marketdata import fx, fx_convert, fx_daily
from swingbot.core.marketdata.shared import admin_refresh as ar

DAY = dt.date(2026, 11, 2)
LIVE = {**{n: f"{n}-1" for n in fp.FINGERPRINTS}, "berlin_date": DAY.isoformat()}


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on")
    monkeypatch.setattr(config, "ADMIN_REFRESHER", "on")
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: DAY)


def _expected_keys():
    ledgers = ("main", "weak", "both")
    keys = [f"dashboard.ledger:{m}" for m in ("active", "today", "all")]
    keys += ["analytics.heat_grid", *[f"analytics.by_dimension:{d}" for d in ("horizon", "direction", "dow")],
             "analytics.by_dimension:strategy", "analytics.exit_quality"]
    for route in ("analytics.equity_curve", "analytics.performance"):
        keys += [f"{route}:{l}" for l in ledgers]
        keys += [f"{route}:main:{p}" for p in ("30d", "90d", "ytd")]
    keys.append("analytics.variance_band")
    return keys + (["analytics.cancel_precision"] if pv.CANCEL_PRECISION_PREBUILT else [])


def test_registry_holds_exactly_the_spec_views_cheapest_first():
    specs = pv.views()
    assert [s.key for s in specs] == _expected_keys()
    assert [s.cost_rank for s in specs] == sorted(s.cost_rank for s in specs)
    assert all(ar.is_snapshot_key(s.key) and s.inputs <= set(fp.FINGERPRINTS) for s in specs)
    by_key = {s.key: s for s in specs}
    assert by_key["analytics.by_dimension:strategy"].inputs == {"trades", "fx", "plans", "berlin_date"}
    assert by_key["analytics.performance:main:30d"].inputs == {"trades", "open_trades", "account", "fx",
                                                               "berlin_date"}
    assert by_key["dashboard.ledger:today"].scope is None


def test_the_switch_off_empties_the_registry(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")
    assert pv.views() == []


@pytest.mark.parametrize("attr", ["ADMIN_REFRESHER", "MARKETDATA_LAYER"])
def test_with_the_refresher_off_no_view_reads_bars(monkeypatch, attr):
    """Final fix F7b: nothing writes the bars row then, so a bars view would serve old bars."""
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", True)
    monkeypatch.setattr(config, attr, "off")
    assert pv.bars_kept() is False
    assert [s.key for s in pv.views()] == [k for k in _expected_keys() if k != "analytics.cancel_precision"]
    assert pv.view_for("analytics.cancel_precision") is None


def test_preset_scopes_resolve_on_the_berlin_date():
    assert pv.preset_scope("main", "30d", DAY) == BookScope(start="2026-10-04", end="2026-11-02")
    assert pv.preset_scope("weak", "90d", DAY) == BookScope(start="2026-08-05", end="2026-11-02", ledger="weak")
    assert pv.preset_scope("both", "ytd", DAY) == BookScope(start="2026-01-01", end="2026-11-02", ledger="both")


@pytest.mark.parametrize("route", ["analytics.equity_curve", "analytics.performance"])
@pytest.mark.parametrize("ledger", ["weak", "both"])
@pytest.mark.parametrize("preset", ["30d", "90d", "ytd"])
def test_non_main_ledger_presets_are_not_prebuilt(route, ledger, preset):
    """Spec B6: the full pass exceeded 120 s (V250-19), so these compute on request."""
    assert pv.view_for(route, scope=pv.preset_scope(ledger, preset, DAY)) is None
    assert pv.view_for(route, scope=BookScope(ledger=ledger)).key == f"{route}:{ledger}"


def test_view_for_matches_route_scope_and_variant():
    assert pv.view_for("analytics.performance", scope=BookScope(ledger="weak")).key == "analytics.performance:weak"
    dated = BookScope(start="2026-10-04", end="2026-11-02")
    assert pv.view_for("analytics.equity_curve", scope=dated).key == "analytics.equity_curve:main:30d"
    assert pv.view_for("analytics.by_dimension", scope=BookScope(), variant="dow").key == "analytics.by_dimension:dow"
    assert pv.view_for("dashboard.ledger", variant="all").key == "dashboard.ledger:all"
    assert pv.view_for("analytics.performance", scope=BookScope(strategy="RSI")) is None
    assert pv.view_for("analytics.partials", scope=BookScope()) is None


def _spec(inputs, doc):
    return pv.ViewSpec(key="analytics.heat_grid", route="analytics.heat_grid", variant="",
                       inputs=frozenset(inputs), build=lambda: dict(doc), cost_rank=1, scope=None)


def _reads(*seq):
    it = iter(seq)
    return lambda: next(it)


def test_build_view_stamps_the_fingerprint_and_the_build_time():
    spec = _spec({"journal", "bars"}, {"generated_at": "clock", "v": 1})
    res = pv.build_view(spec, read=_reads(LIVE, LIVE))
    assert res.inputs["fingerprint"] == fp.combine(spec.inputs, LIVE, "")
    assert res.inputs["fingerprints"] == {"bars": "bars-1", "journal": "journal-1"}
    assert res.inputs["tickers"] == [] and res.inputs["view"] == "analytics.heat_grid"
    assert res.doc == {"generated_at": res.inputs["computed_at"], "v": 1}
    assert res.stale_inputs is False


def test_a_scoped_build_folds_its_dated_scope_into_the_fingerprint():
    dated = BookScope(start="2026-10-04", end="2026-11-02", ledger="weak")
    spec = pv.ViewSpec(key="analytics.performance:weak:30d", route="analytics.performance",
                       variant="weak:30d", inputs=frozenset({"journal"}), build=lambda: {"v": 1},
                       cost_rank=1, scope=dated)
    res = pv.build_view(spec, read=_reads(LIVE, LIVE))
    token = fp.scope_token(dated, berlin_date=LIVE["berlin_date"])
    assert token and res.inputs["fingerprint"] == fp.combine(spec.inputs, LIVE, token)
    assert res.inputs["fingerprint"] != fp.combine(spec.inputs, LIVE, "")


def test_a_build_whose_declared_input_moved_is_discarded_and_an_undeclared_one_is_ignored():
    spec = _spec({"journal"}, {"v": 1})
    with pytest.raises(pv.StaleBuild) as caught:
        pv.build_view(spec, read=_reads(LIVE, {**LIVE, "journal": "journal-2"}))
    assert (caught.value.key, caught.value.moved) == ("analytics.heat_grid", ("journal",))
    assert pv.build_view(spec, read=_reads(LIVE, {**LIVE, "plans": "plans-2"})).doc == {"v": 1}


def test_keys_and_restated_vocabularies():
    assert ar.SIG_DAILY_BARS == fp.BARS_ROW_KEY and ar.is_snapshot_key(ar.SIG_DAILY_BARS)
    assert set(ar._DIMS) <= set(aggregate.DIMENSIONS)
    assert ar._MODES == dashboard_ledger.LEDGER_MODES and ar.PRESETS == ("30d", "90d", "ytd")
    assert ar.view_key("analytics.performance", "main:ytd") == "analytics.performance:main:ytd"
    assert ar.view_key("analytics.variance_band") == "analytics.variance_band"
    for bad in (("analytics.by_dimension", "tier"), ("dashboard.ledger", "range"),
                ("analytics.performance", "main:7d"), ("analytics.partials", "")):
        with pytest.raises(ValueError):
            ar.view_key(*bad)


def _sql(statement):
    with engine.get_engine().begin() as conn:
        conn.execute(sa.text(statement))


@pytest.fixture
def fresh_memos():
    fx_daily.reset_memo()
    fx.reset_quote_memo()
    yield
    fx_daily.reset_memo()
    fx.reset_quote_memo()


def test_build_view_forgets_the_fx_memos_before_it_reads_the_fingerprints(monkeypatch):
    calls = []
    monkeypatch.setattr(fx_daily, "reset_memo", lambda: calls.append("fx_daily"))
    monkeypatch.setattr(fx, "reset_quote_memo", lambda: calls.append("fx"))

    def read():
        calls.append("read")
        return LIVE
    pv.build_view(_spec({"fx"}, {"v": 1}), read=read)
    assert calls == ["fx_daily", "fx", "read", "read"]


def test_a_build_reads_fx_rows_newer_than_the_memos(fresh_memos):
    def body():
        return {"rate": fx_daily.lookup("EUR", "USD", DAY), "code": fx.stored_codes(["SAP.DE"])["SAP.DE"]}
    assert body() == {"rate": None, "code": None}           # both memos now hold the empty state
    _sql("INSERT INTO fx_daily_rates (base, account, day, rate, bar_date, snapped_at, source) "
         "VALUES ('EUR', 'USD', '2026-11-02', 1.1, '2026-10-30', now(), 'test')")
    _sql("INSERT INTO quote_currencies (symbol, code, outcome, checked_at) VALUES ('SAP.DE', 'EUR', 'known', now())")
    assert body() == {"rate": None, "code": None}           # inside 60 s / 300 s the memos still answer
    spec = pv.ViewSpec(key="analytics.heat_grid", route="analytics.heat_grid", variant="",
                       inputs=frozenset({"fx"}), build=body, cost_rank=1, scope=None)
    assert pv.build_view(spec).doc == {"rate": 1.1, "code": "EUR"}


def test_only_performance_declares_open_trades_and_cancel_precision_declares_account():
    specs = pv.views()
    assert {s.route for s in specs if "open_trades" in s.inputs} == {"analytics.performance"}
    assert all("open_trades" in s.inputs for s in specs if s.route == "analytics.performance")
    assert all(s.inputs == {"plans", "bars", "account"} for s in specs
               if s.route == "analytics.cancel_precision")


def _failing_fx_spec(inputs):
    def body():
        fx_daily._note_read_failure()               # what a failed table read inside the build does
        return {"v": 1}
    return pv.ViewSpec(key="analytics.heat_grid", route="analytics.heat_grid", variant="",
                       inputs=frozenset(inputs), build=body, cost_rank=1, scope=None)


def test_a_build_whose_fx_rate_read_failed_discards_itself():
    with pytest.raises(pv.StaleBuild) as caught:
        pv.build_view(_failing_fx_spec({"fx"}), read=lambda: LIVE)
    assert caught.value.moved == ("fx",)


def test_a_build_whose_quote_code_read_failed_discards_itself(monkeypatch):
    class Down:
        def get_many(self, keys):
            raise RuntimeError("store down")
    monkeypatch.setattr(fx, "quote_currency_repo", lambda: Down())
    spec = pv.ViewSpec(key="analytics.heat_grid", route="analytics.heat_grid", variant="",
                       inputs=frozenset({"fx"}), build=lambda: {"code": fx.stored_codes(["SAP.DE"])["SAP.DE"]},
                       cost_rank=1, scope=None)
    with pytest.raises(pv.StaleBuild) as caught:
        pv.build_view(spec, read=lambda: LIVE)
    assert caught.value.moved == ("fx",)


def test_an_fx_read_failure_leaves_a_view_without_fx_inputs_alone():
    assert pv.build_view(_failing_fx_spec({"plans"}), read=lambda: LIVE).doc == {"v": 1}


def test_an_fx_read_failure_while_stamping_the_inputs_discards_the_build(monkeypatch):
    stamp = pv._inputs

    def failing_stamp(spec, raw):                   # _ledger_inputs -> _fx_inputs reads the FX store
        fx_daily._note_read_failure()
        return stamp(spec, raw)
    monkeypatch.setattr(pv, "_inputs", failing_stamp)
    with pytest.raises(pv.StaleBuild) as caught:
        pv.build_view(_spec({"fx"}, {"v": 1}), read=lambda: LIVE)
    assert caught.value.moved == ("fx",)
