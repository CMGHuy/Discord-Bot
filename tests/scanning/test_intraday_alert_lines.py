"""v259 V259-16: the intraday line (and the held-back line) on every alert builder.

Read from the plan's OWN entry_context["intraday_trend"] stamp; a plan without
it renders byte-identical to pre-v259 (spec § 3, Global Constraints)."""
import itertools
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.presentation import ansi
from swingbot.core.scanning import alert_embeds, snapshots
from swingbot.core.scanning.alert_embeds import (INTRADAY_FIELD, REGIME_FIELD, build_embed,
                                                 build_simple_alert, build_strategy_alert_embed,
                                                 build_strategy_simple_embed, intraday_fields)
from tests.scanning.test_embeds_v3 import PERF_STATS_EMPTY, make_item, make_plan_v2

UP = {"state": "UP", "since": "2026-12-01T10:45:00", "would_hold": False,
      "vwap": 650.25, "ema_fast": 651.5, "ema_slow": 650.75}
DOWN_SHADOW = {**UP, "state": "DOWN", "since": "2026-12-01T11:15:00", "would_hold": True}
RELEASED = {**UP, "state": "NEUTRAL", "since": "2026-12-01T14:30:00",
            "first_held_at": "2026-12-01T16:20:00+00:00", "first_entry": 142.1,
            "first_stop": 139.5, "released_at": "2026-12-01T19:35:00+00:00"}
UNKNOWN = {"state": "UNKNOWN", "since": None, "would_hold": False, "vwap": None,
           "ema_fast": None, "ema_slow": None}
HELD_LONG = ("held back 11:20–14:35 while the market trend was down · first qualified at 142.10"
             " · expiry counts from now")
CASES = [  # (stamp, plan direction, the field's value)
    (UP, "bullish", "Intraday market: Up since 10:45 ET"),
    (DOWN_SHADOW, "bullish", "Intraday market: Down since 11:15 ET"),
    (UNKNOWN, "bearish", "Intraday market: No data"),
    (RELEASED, "bullish", f"Intraday market: Neutral since 14:30 ET\n{HELD_LONG}"),
    (RELEASED, "bearish", "Intraday market: Neutral since 14:30 ET\n"
                          + HELD_LONG.replace("was down", "was up")),
]
_paths = itertools.count()


def _v2(stamp=None, direction="bullish", regime=False):
    plan = make_plan_v2(direction=direction)
    plan.entry_context = {"atr_pct": 3.1}
    if regime:
        plan.entry_context.update(bear_regime="BEAR", regime_action="would_veto")
    if stamp is not None:
        plan.entry_context["intraday_trend"] = dict(stamp)
    return plan


def _strategy_plan(ctx=None, direction="bullish"):
    plan = SimpleNamespace(plan_id="0123456789ab", ticker="AAPL", strategy="Fibonacci",
                           direction=direction, horizon_key="4w", trigger_price=100.0,
                           stop_loss=94.0, tp1=110.0, tp2=None, badge="WEAK", ledger="weak",
                           confidence_level=4)
    if ctx is not None:
        plan.entry_context = ctx
    return plan


def _full(plan, monkeypatch, tmp_path):
    # a fresh snapshot file per build, so no "what changed" field appears
    monkeypatch.setattr(snapshots, "_SNAPSHOT_PATH", str(tmp_path / f"s{next(_paths)}.json"))
    return build_embed(make_item(plan_v2=plan), "why", PERF_STATS_EMPTY, None, None)


def _fields(embed):
    return [(f.name, f.value) for f in embed.fields]


def _bytes(embed):
    doc = embed.to_dict()
    doc.pop("timestamp", None)     # apply_chrome stamps the wall clock
    return doc


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_field_reads_the_plans_own_stamp(stamp, direction, value):
    assert intraday_fields(_v2(stamp, direction)) == [(INTRADAY_FIELD, value, False)]
    assert INTRADAY_FIELD == "Intraday"


@pytest.mark.parametrize("ctx", [None, {}, {"atr_pct": 3.1}, {"intraday_trend": None},
                                 {"intraday_trend": "UP"}, {"intraday_trend": {"state": "bogus"}},
                                 {"intraday_trend": {}}])
def test_no_field_without_a_readable_stamp(ctx):
    plan = make_plan_v2()
    plan.entry_context = ctx
    assert intraday_fields(plan) == []


@pytest.mark.parametrize("plan", [None, SimpleNamespace(), SimpleNamespace(entry_context="x")])
def test_no_field_for_an_absent_or_odd_plan(plan):
    assert intraday_fields(plan) == []


def test_a_held_line_without_a_readable_state_is_not_shown():
    assert intraday_fields(_v2({**RELEASED, "state": "bogus"})) == []


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_full_embed_puts_the_field_right_after_the_trend_line(
        monkeypatch, tmp_path, stamp, direction, value):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    plain = _full(_v2(direction=direction, regime=True), monkeypatch, tmp_path)
    stamped = _full(_v2(stamp, direction, regime=True), monkeypatch, tmp_path)
    names = [name for name, _ in _fields(stamped)]
    assert names.index(INTRADAY_FIELD) == names.index(REGIME_FIELD) + 1
    assert [f for f in _fields(stamped) if f[0] != INTRADAY_FIELD] == _fields(plain)
    assert (INTRADAY_FIELD, value) in _fields(stamped)
    assert stamped.description == plain.description and stamped.footer.text == plain.footer.text


def test_a_short_alert_carries_the_field_too(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    embed = _full(_v2(DOWN_SHADOW, "bearish"), monkeypatch, tmp_path)
    assert (INTRADAY_FIELD, "Intraday market: Down since 11:15 ET") in _fields(embed)


@pytest.mark.parametrize("engine", ["on", "shadow"])          # the v2 ticket, the legacy mirror
@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_simple_alert_ends_with_the_field_on_both_branches(
        monkeypatch, engine, stamp, direction, value):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", engine)
    plain = build_simple_alert(make_item(plan_v2=_v2(direction=direction, regime=True)))
    stamped = build_simple_alert(make_item(plan_v2=_v2(stamp, direction, regime=True)))
    assert _fields(stamped) == [*_fields(plain), (INTRADAY_FIELD, value)]
    assert _fields(plain)[-1][0] == REGIME_FIELD
    assert stamped.description == plain.description


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_strategy_embed_puts_the_field_after_the_trend_line(stamp, direction, value):
    ctx = {"bear_regime": "BEAR", "regime_action": "would_veto", "intraday_trend": dict(stamp)}
    embed = build_strategy_alert_embed(_strategy_plan(ctx, direction))
    assert [name for name, _ in _fields(embed)][-3:] == ["Ledger", REGIME_FIELD, INTRADAY_FIELD]
    assert _fields(embed)[-1] == (INTRADAY_FIELD, value)


def test_the_strategy_embed_without_a_regime_line_ends_with_the_field():
    embed = build_strategy_alert_embed(_strategy_plan({"intraday_trend": dict(UP)}))
    assert [name for name, _ in _fields(embed)][-2:] == ["Ledger", INTRADAY_FIELD]


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_strategy_simple_embed_ends_its_description_with_the_lines(stamp, direction, value):
    plain = build_strategy_simple_embed(_strategy_plan(direction=direction))
    embed = build_strategy_simple_embed(_strategy_plan({"intraday_trend": dict(stamp)}, direction))
    assert embed.description == f"{plain.description}\n{value}"
    lines = value.splitlines()
    assert ansi._ESCAPE_RE.sub("", embed.description).splitlines()[-len(lines):] == lines
    assert not embed.fields


@pytest.mark.invariant
@pytest.mark.parametrize("engine", ["on", "shadow"])
@pytest.mark.parametrize("ctx", [None, {}, {"atr_pct": 3.1},
                                 {"bear_regime": "BEAR", "regime_action": "would_veto"}])
def test_without_a_stamp_every_builder_is_byte_identical_to_pre_v259(monkeypatch, tmp_path, engine, ctx):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", engine)

    def build_all():
        v2 = make_plan_v2()
        if ctx is not None:
            v2.entry_context = dict(ctx)
        strategy = _strategy_plan(None if ctx is None else dict(ctx))
        return [_bytes(_full(v2, monkeypatch, tmp_path)), _bytes(build_simple_alert(make_item(plan_v2=v2))),
                _bytes(build_strategy_alert_embed(strategy)), _bytes(build_strategy_simple_embed(strategy))]

    now = build_all()
    monkeypatch.setattr(alert_embeds, "intraday_fields", lambda plan: [])     # the pre-v259 builders
    assert now == build_all()
