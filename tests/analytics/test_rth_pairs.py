"""v267 V267-26: live vs RTH pairs, the union population and the one-shot decisive CI."""
from datetime import date, datetime, timedelta, timezone

import pytest

from swingbot.core.analytics import rth_pairs as rp
from swingbot.core.planning.plan_types import PlanStatus
from tests.analytics.test_rth_counterfactual import _plan

UTC = timezone.utc
T0 = datetime(2026, 12, 9, 21, 30, tzinfo=UTC)
ACTIVE = {"status": "ACTIVE", "reason": "limit_fill", "at": "2026-12-08T07:14:00+00:00"}


def _closed(plan_id, net, *, fill="overnight", exit_="regular", at="2026-12-09T15:00:00+00:00", **kw):
    return _plan(plan_id=plan_id, status=PlanStatus.CLOSED, net_r_total=net, fill_session=fill,
                 exit_session=exit_, status_history=[ACTIVE, {"status": "CLOSED", "reason": "stop",
                                                              "at": at}], **kw)


def _row(plan_id, r, *, filled=True, at=T0):
    return {"plan_id": plan_id, "rth_cf_filled": filled, "rth_cf_outcome": "loss" if r < 0 else "win",
            "rth_cf_net_r": r, "terminated_at": at, "replay_version": "v267-1", "doc": {}}


def _pair(i, diff, **kw):
    base = dict(plan_id=f"p{i:03d}", ticker="T", entry_date=str(date(2026, 12, 7) + timedelta(weeks=i % 25)),
                live_terminal=True, live_filled=True, live_r=diff, cf_filled=True, cf_r=0.0,
                fill_session="overnight", exit_session="regular", sampled=False,
                decided_at=T0 + timedelta(hours=i))
    base.update(kw)
    return rp.Pair(**base)


def test_a_closed_plan_and_its_row_make_a_complete_pair():
    [pair] = rp.build_pairs([_closed("A", -1.6)], [_row("A", -1.07)])
    assert (pair.live_filled, pair.live_r, pair.cf_filled, pair.cf_r) == (True, -1.6, True, -1.07)
    assert pair.complete and pair.diff == pytest.approx(-0.53)
    assert pair.decided_at == T0 and pair.entry_date == "2024-01-02"
    assert rp.in_population(pair)                                  # live filled overnight


def test_an_unfilled_live_arm_scores_zero_and_a_fill_disagreement_is_in_the_population():
    cancelled = _plan(plan_id="B", status=PlanStatus.CANCELLED,
                      status_history=[{"status": "CANCELLED", "reason": "expired", "at": "2026-12-10T01:00:00+00:00"}])
    [pair] = rp.build_pairs([cancelled], [_row("B", 0.8)])
    assert (pair.live_filled, pair.live_r, pair.diff) == (False, 0.0, pytest.approx(-0.8))
    assert rp.in_population(pair)
    assert pair.decided_at == datetime(2026, 12, 10, 1, 0, tzinfo=UTC)   # the later stamp


def test_regular_hours_on_both_arms_with_both_filled_is_outside_the_population():
    [pair] = rp.build_pairs([_closed("C", 0.4, fill="regular", exit_="regular")], [_row("C", 0.5)])
    assert pair.complete and not rp.in_population(pair)


def test_a_counterfactual_still_open_when_the_live_plan_closed_is_pending_and_not_counted():
    [pair] = rp.build_pairs([_closed("D", -1.6)], [])
    assert not pair.complete and pair.diff is None and pair.decided_at is None
    assert rp.arm_summary([pair])["n"] == 0
    assert rp.decisive([pair])["eligible"] == 0


def test_live_still_open_pre_v267_plans_and_unpriced_closes():
    open_ = _plan(plan_id="E", status=PlanStatus.ACTIVE, status_history=[ACTIVE])
    old = _closed("F", 1.0, ext_eligible=None)
    unpriced = _closed("G", None)
    pairs = rp.build_pairs([open_, old, unpriced], [_row("E", 1.0), _row("G", 1.0)])
    assert sorted(p.plan_id for p in pairs) == ["E", "G"]
    assert not any(p.complete for p in pairs)
    assert rp.arm_summary(pairs)["unpriced"] == 1


def test_a_sampled_print_flags_the_pair():
    plan = _closed("H", -1.2, exit_print={"price": 94.1, "source": "poll", "sampled": True})
    [pair] = rp.build_pairs([plan], [_row("H", -1.0)])
    assert pair.sampled is True


def test_a_partial_booked_on_a_sampled_print_flags_the_pair():
    legs = [{"fraction": 0.5, "exit_price": 110.4, "r": 2.08, "reason": "tp1", "sampled": True},
            {"fraction": 0.5, "exit_price": 103.0, "r": 0.6, "reason": "stop"}]
    plan = _closed("H2", 1.2, legs_realized=legs)
    [pair] = rp.build_pairs([plan], [_row("H2", 1.0)])
    assert pair.sampled is True
    assert rp.decisive([pair], n_required=1)["eligible"] == 0


def test_observed_legs_leave_the_pair_unsampled():
    legs = [{"fraction": 1.0, "exit_price": 94.0, "r": -1.2, "reason": "stop", "sampled": False}]
    [pair] = rp.build_pairs([_closed("H3", -1.2, legs_realized=legs)], [_row("H3", -1.0)])
    assert pair.sampled is False


def test_arm_summary_reports_both_arms_and_the_session_splits():
    pairs = [_pair(1, -1.6, cf_r=-1.07), _pair(2, 0.0, live_filled=False, cf_r=0.8, fill_session=None,
                                                exit_session=None),
             _pair(3, 2.0, cf_r=1.0, fill_session="regular", exit_session="afterhours")]
    out = rp.arm_summary(pairs)
    assert (out["n"], out["population"]["n"], out["unpriced"]) == (3, 3, 0)
    live, cf = out["live"], out["cf"]
    assert (live["n"], live["filled"], live["win_rate"]) == (3, 2, 0.5)
    assert live["exp_r"] == pytest.approx(0.4 / 3) and live["dollars"] == pytest.approx(40.0)
    assert (live["worst_r"], live["max_dd_r"]) == (-1.6, pytest.approx(1.6))
    assert cf["exp_r"] == pytest.approx(0.73 / 3) and cf["win_rate"] == pytest.approx(2 / 3)
    assert (cf["worst_r"], cf["dollars"]) == (-1.07, pytest.approx(73.0))
    assert set(out["by_fill_session"]) == {"overnight", "unfilled", "regular"}
    assert out["by_exit_session"]["afterhours"]["n"] == 1


def test_an_empty_book_summarises_to_nothing_not_zeroes():
    out = rp.arm_summary([])
    assert out["n"] == 0 and out["by_fill_session"] == {}
    assert {k: out["live"][k] for k in ("exp_r", "win_rate", "worst_r", "max_dd_r")} == \
        dict.fromkeys(("exp_r", "win_rate", "worst_r", "max_dd_r"))


def test_decisive_is_pending_below_one_hundred_eligible_pairs():
    pairs = [_pair(i, -0.5) for i in range(99)] + [_pair(200, -0.5, sampled=True),
                                                    _pair(201, -0.5, fill_session="regular"),
                                                    _pair(202, -0.5, cf_r=None)]
    out = rp.decisive(pairs)
    assert (out["verdict"], out["eligible"], out["n_required"]) == ("pending", 99, 100)
    assert out["mean_diff"] is None and out["ci_low"] is None and out["ci_high"] is None


def test_a_clearly_negative_book_turns_extended_entries_off():
    pairs = [_pair(i, -0.5 + 0.02 * (i % 5)) for i in range(100)]
    out = rp.decisive(pairs)
    assert out["verdict"] == "off" and out["n"] == 100 and out["ci_high"] < 0
    assert out["mean_diff"] == pytest.approx(-0.46)
    assert (out["seed"], out["resamples"], out["weeks"]) == (42, 10_000, 25)
    assert out["window"] == {"first": (T0).isoformat(), "last": (T0 + timedelta(hours=99)).isoformat()}


def test_a_book_around_zero_keeps_23h():
    pairs = [_pair(i, 1.0 if i % 2 else -1.0) for i in range(100)]
    assert rp.decisive(pairs)["verdict"] == "stay"


def test_only_the_first_hundred_decide_and_the_run_is_reproducible():
    first = [_pair(i, -0.5 + 0.02 * (i % 5)) for i in range(100)]
    late = _pair(150, 50.0)                                   # decided after the hundredth
    core = lambda out: {k: v for k, v in out.items() if k != "eligible"}   # noqa: E731
    assert core(rp.decisive(list(reversed(first)) + [late])) == core(rp.decisive(first))
    assert rp.decisive(first) == rp.decisive(first)
    spread = [_pair(i, -0.5 + 0.0017 * ((i * i * 7) % 101)) for i in range(100)]
    assert rp.decisive(spread, seed=7)["ci_low"] != rp.decisive(spread)["ci_low"]


def test_decisive_names_the_judged_plans_in_decision_order():
    first = [_pair(i, -0.5 + 0.02 * (i % 5)) for i in range(100)]
    out = rp.decisive(list(reversed(first)))
    assert out["plan_ids"] == [f"p{i:03d}" for i in range(100)]
    later = [_pair(150 + i, 50.0) for i in range(30)] + [_pair(300, -0.5, sampled=True)]
    assert rp.decisive(first + later)["plan_ids"] == out["plan_ids"]


def test_a_pending_verdict_judges_no_plans():
    assert rp.decisive([_pair(i, -0.5) for i in range(99)])["plan_ids"] == []


@pytest.mark.parametrize("at", [None, "2024-01-02", "not a stamp"])
def test_an_unstamped_live_close_decides_at_the_counterfactual_termination(at):
    [pair] = rp.build_pairs([_closed("J", -1.6, at=at)], [_row("J", -1.07)])
    assert pair.complete and pair.decided_at == T0


def test_a_sampled_fill_print_flags_the_pair():
    plan = _closed("K", -1.2, fill_print={"sampled": True})
    [pair] = rp.build_pairs([plan], [_row("K", -1.0)])
    assert pair.sampled is True and rp.decisive([pair], n_required=1)["eligible"] == 0
