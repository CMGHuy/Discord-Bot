"""V263-5: the merge loop's per-ticker body, lifted out of `_sync_run_scan`
unchanged, plus the wall-clock stamp each analysed ticker now carries."""
import time
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.scanning import analyze, scan_run

FAILED_KEYS = ("min_reward", "min_stop_distance", "max_stop_distance", "min_risk_reward",
               "min_confluence", "min_confidence", "opex_close_window", "pullback_volume",
               "headroom")


class _Funnel:
    def __init__(self):
        self.merged, self.records = [], []

    def merge(self, events):
        self.merged.extend(events)

    def record_item(self, item, stage, reason=None):
        self.records.append((item.result.ticker, stage, reason))


class _State:
    def __init__(self, confirm):
        self.confirm, self.confirmed = confirm, []

    def confirmed_value(self, key):
        return "prev-" + key

    def confirm_or_update(self, key, value, required_confirmations):
        self.confirmed.append(key)
        return self.confirm


def _item(ticker="AAPL", *, ok=True):
    return SimpleNamespace(
        result=SimpleNamespace(ticker=ticker, horizon_key="4w", trend="bullish",
                               state_key=f"{ticker}:4w", state_value="bullish"),
        plan=SimpleNamespace(stop_distance_pct=3.0), all_requirements_met=ok,
        rs_combined=60.0, htf_info=None, plan_v2=None, plan_v2_rejected=None,
        scan_price=None)   # ScanItem's default; v271's merge attach reads it


def _stats(*items, **over):
    base = {"items": list(items), "newly_closed": [], "near_close_warnings": [],
            "checked": 1, "no_entry_point": 0, "scenarios_found": len(items),
            "fully_qualifying": len(items), "mtf_misaligned": 0, "failed_counts": {},
            "conf_level_counts": {}, "funnel_events": (), "analysed_at": 1000.0}
    return {**base, **over}


def _ctx(funnel, *, confirm=False):
    return scan_run._MergeCtx(
        require_confirmation=confirm, fresh_data={"AAPL": "df"}, spy_df=None, breadth=55.0,
        regimes="regimes", regime="regime", shock_state="SHOCK", regime_day="DAY",
        sector_of_ticker={}, etf_symbol_of_sector={}, sector_etf_frames={}, funnel=funnel)


@pytest.fixture
def merge_env(monkeypatch):
    seen = {"attach": [], "prices": [], "blocks": [], "skipped": [], "reject": None}
    monkeypatch.setattr(config, "RS_GATE", False)
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    monkeypatch.setattr(analyze, "_apply_sector_rs", lambda item, *a: None)

    def attach(item, scenario, df, regimes, regime, shock_state=None, regime_day=None,
               price=None):
        seen["prices"].append(price)
        seen["attach"].append((item.result.ticker, df, regimes, regime, shock_state, regime_day))
        item.plan_v2_rejected = seen["reject"]

    monkeypatch.setattr(scan_run, "_attach_item_plan", attach)
    monkeypatch.setattr(scan_run.rejection_recorder, "record_item_block",
                        lambda item, fd, stage, reason, source: seen["blocks"].append((stage, reason)))
    monkeypatch.setattr(scan_run, "_skip_rejected_plan",
                        lambda item, rc: seen["skipped"].append((item.result.ticker, rc)))
    return seen


def test_a_none_slot_contributes_nothing(merge_env):
    tally = scan_run._MergeTally()
    assert scan_run._merge_ticker(None, _ctx(_Funnel()), tally) == []
    assert tally == scan_run._MergeTally()


def test_a_fresh_tally_has_every_funnel_key_at_zero():
    assert scan_run._MergeTally().failed_counts == dict.fromkeys(FAILED_KEYS, 0)
    assert scan_run._MergeTally().failed_counts is not scan_run._MergeTally().failed_counts


def test_the_counters_fold_like_the_old_loop(merge_env):
    tally, funnel = scan_run._MergeTally(), _Funnel()
    ctx = _ctx(funnel)
    scan_run._merge_ticker(_stats(failed_counts={"min_reward": 2, "headroom": 1},
                                  conf_level_counts={3: 2}, newly_closed=["c1"],
                                  funnel_events=("e1",), data_quality_failed=True), ctx, tally)
    scan_run._merge_ticker(_stats(checked=3, mtf_misaligned=2, no_entry_point=1,
                                  failed_counts={"min_reward": 1}, conf_level_counts={3: 1, 4: 1},
                                  near_close_warnings=["w1"]), ctx, tally)
    assert (tally.checked, tally.no_entry_point, tally.mtf_misaligned) == (4, 1, 2)
    assert tally.data_quality_failed == 1
    assert tally.failed_counts["min_reward"] == 3 and tally.failed_counts["headroom"] == 1
    assert tally.conf_level_counts == {3: 3, 4: 1}
    assert (tally.newly_closed, tally.near_close_warnings) == (["c1"], ["w1"])
    assert funnel.merged == ["e1"]


def test_the_confirmation_gate_drops_unmet_and_debouncing_items(merge_env, monkeypatch):
    waiting = _State(confirm=False)
    monkeypatch.setattr(scan_run, "state", waiting)
    tally = scan_run._MergeTally()
    unmet, met = _item("AAPL", ok=False), _item("MSFT")
    assert scan_run._merge_ticker(_stats(unmet, met), _ctx(_Funnel(), confirm=True), tally) == []
    assert waiting.confirmed == ["MSFT:4w"]            # an unmet item never reaches the debounce
    assert tally.filtered_by_confirmation == 1

    monkeypatch.setattr(scan_run, "state", _State(confirm=True))
    kept = scan_run._merge_ticker(_stats(met), _ctx(_Funnel(), confirm=True), tally)
    assert kept == [met] and met.previous_confirmed == "prev-MSFT:4w"


def test_the_rs_gate_drops_a_blocked_item(merge_env, monkeypatch):
    monkeypatch.setattr(config, "RS_GATE", True)
    monkeypatch.setattr(scan_run, "rs_verdict",
                        lambda t, trend, rs, rs_available: {"status": "block", "reason": "laggard"})
    tally, funnel = scan_run._MergeTally(), _Funnel()
    assert scan_run._merge_ticker(_stats(_item()), _ctx(funnel), tally) == []
    assert tally.rs_blocked == 1
    assert funnel.records == [("AAPL", "rs", "rs_blocked")]
    assert merge_env["blocks"] == [("rs", "rs_blocked")] and merge_env["attach"] == []


def test_a_rejected_plan_is_counted_revoked_and_dropped(merge_env):
    merge_env["reject"] = "risk_cap"
    tally, funnel = scan_run._MergeTally(), _Funnel()
    assert scan_run._merge_ticker(_stats(_item()), _ctx(funnel), tally) == []
    assert tally.filtered_by_rr == 1
    assert merge_env["skipped"] == [("AAPL", False)]
    assert merge_env["blocks"] == [("plan_rejected", "risk_cap")]
    assert funnel.records == [("AAPL", "rs", None), ("AAPL", "plan", "risk_cap")]


def test_a_kept_item_carries_the_pass_labels_and_its_analysed_at(merge_env):
    item, funnel = _item(), _Funnel()
    kept = scan_run._merge_ticker(_stats(item), _ctx(funnel), scan_run._MergeTally())
    assert kept == [item]
    assert merge_env["attach"] == [("AAPL", "df", "regimes", "regime", "SHOCK", "DAY")]
    assert item.breadth == 55.0 and item.analysed_at == 1000.0
    assert funnel.records == [("AAPL", "rs", None), ("AAPL", "plan", None)]


def test_an_unmet_item_on_a_manual_check_is_kept_without_a_plan(merge_env):
    item = _item(ok=False)
    assert scan_run._merge_ticker(_stats(item), _ctx(_Funnel()), scan_run._MergeTally()) == [item]
    assert merge_env["attach"] == []


def test_the_merged_plan_is_built_at_the_items_own_scan_price(merge_env):
    """v271 § 3 on the v263 merge body: the price the item was scanned at."""
    item = _item()
    item.scan_price = 123.45
    scan_run._merge_ticker(_stats(item), _ctx(_Funnel()), scan_run._MergeTally())
    assert merge_env["prices"] == [123.45]


def test_a_result_without_a_stamp_leaves_analysed_at_none(merge_env):
    item = _item()
    stats = _stats(item)
    del stats["analysed_at"]
    scan_run._merge_ticker(stats, _ctx(_Funnel()), scan_run._MergeTally())
    assert item.analysed_at is None


def test_scan_ticker_stamps_the_wall_clock_on_a_new_dict(monkeypatch):
    raw = {"items": []}
    monkeypatch.setattr(analyze, "_scan_one", lambda ticker, df, **kw: raw)
    before = time.time()
    out = scan_run._scan_ticker("AAPL", None, {}, SimpleNamespace(cache=None, scan_now=None))
    assert before <= out["analysed_at"] <= time.time()
    assert "analysed_at" not in raw and out["items"] is raw["items"]
