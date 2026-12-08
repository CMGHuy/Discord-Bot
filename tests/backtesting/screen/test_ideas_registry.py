"""v140 idea registry: four frozen triggers, one parameter set each."""
import dataclasses
import sys
import types

import pytest

from swingbot.core.backtesting.screen import ideas
from swingbot.core.backtesting.screen.ideas import IDEAS, Idea
from swingbot.core.backtesting.screen.ideas import (fvg_overhead_aged, range_breakdown_close,
                                                    range_breakdown_stop,
                                                    shock_failed_bounce_short,
                                                    shock_support_break_short)


def test_registry_holds_the_first_batch_in_spec_order_then_later_ideas():
    assert ideas.IDEA_MODULES == ("high52w", "uptrend_pullback", "gap_volume",
                                  "turn_of_month", "turtle_soup", "quiet_pullback",
                                  "bond_spike_rebound", "dollar_drop",
                                  "sweep_reclaim_bos", "range_breakdown_close",
                                  "range_breakdown_stop", "vix_curve_calm",
                                  "shock_support_break_short", "shock_failed_bounce_short",
                                  "fvg_overhead_aged")
    assert list(IDEAS) == list(ideas.IDEA_MODULES)
    assert all(IDEAS[name].name == name for name in IDEAS)


def test_time_caps_are_the_spec_values():
    assert {n: i.time_cap_bars for n, i in IDEAS.items()} == {
        "high52w": 60, "uptrend_pullback": 10, "gap_volume": 20, "turn_of_month": 4,
        "turtle_soup": 10, "quiet_pullback": 10, "bond_spike_rebound": 10,
        "dollar_drop": 10, "sweep_reclaim_bos": 20, "range_breakdown_close": 20,
        "range_breakdown_stop": 20, "vix_curve_calm": 10,
        "shock_support_break_short": 10, "shock_failed_bounce_short": 10,
        "fvg_overhead_aged": 20}


def test_frozen_parameter_sets():
    assert dict(IDEAS["high52w"].params) == {
        "near_high": 0.95, "lookback": 252, "fast_sma": 50, "slow_sma": 200,
        "quiet_bars": 20}
    assert dict(IDEAS["uptrend_pullback"].params) == {
        "trend_sma": 200, "rsi_n": 2, "rsi_below": 10}
    assert dict(IDEAS["gap_volume"].params) == {
        "gap_atr": 1.0, "atr_n": 14, "volume_mult": 2.0, "volume_window": 50}
    assert dict(IDEAS["turn_of_month"].params) == {
        "day": "last trading day of the calendar month"}
    assert dict(IDEAS["turtle_soup"].params) == {"channel": 20, "min_age": 4}
    assert dict(IDEAS["quiet_pullback"].params) == {
        "trend_sma": 200, "rsi_n": 2, "rsi_below": 10, "quiet_bars": 3,
        "gap_atr": 1.0, "atr_n": 14, "volume_mult": 2.0, "volume_window": 50}

    assert dict(IDEAS["bond_spike_rebound"].params) == {
        "series": "TLT", "lookback": 5, "window": 252, "z": 2.0, "side": "long"}
    assert dict(IDEAS["dollar_drop"].params) == {
        "series": "UUP", "lookback": 5, "window": 252, "z": -2.0, "side": "long"}
    assert dict(IDEAS["sweep_reclaim_bos"].params) == {
        "pivot_k": 3, "min_age": 4, "reclaim_bars": 2, "bos_bars": 10}
    assert dict(IDEAS["range_breakdown_close"].params) == {
        "window": 30, "height_atr": 5.0, "touch_atr": 0.25, "touch_span": 5,
        "sma": 50, "sma_lag": 10, "warmup": 61, "trigger": "close[t] < S"}
    assert dict(IDEAS["range_breakdown_stop"].params) == {
        "window": 30, "height_atr": 5.0, "touch_atr": 0.25, "touch_span": 5,
        "sma": 50, "sma_lag": 10, "warmup": 61, "trigger": "low[t] < S", "level": "S"}
    assert dict(IDEAS["vix_curve_calm"].params) == {
        "near": "^VIX", "far": "^VIX3M", "stress_on_above": 1.0,
        "stress_off_below": 0.95, "events": "calm (not stressed)", "side": "long"}
    _assert_shock_params()
    assert dict(IDEAS["fvg_overhead_aged"].params) == {
        "side": "bearish", "anchor": "bottom", "min_age_bars": 5, "reach_atr": 3.0,
        "atr_n": 14, "lookback": 100, "max_per_side": 3, "fill": "any wick touch",
        "onset": "once per gap bar_index"}


def _assert_shock_params():
    assert dict(IDEAS["shock_support_break_short"].params) == {
        "breadth": "BREADTH_ATR1", "vix": "^VIX", "enter": 0.40, "release": 0.10,
        "low_window": 20, "side": "short"}
    assert dict(IDEAS["shock_failed_bounce_short"].params) == {
        "breadth": "BREADTH_ATR1", "vix": "^VIX", "enter": 0.40, "release": 0.10,
        "decline_atr": 1.0, "high_from": 10, "high_to": 2, "bounce_from": 5,
        "bounce_to": 1, "side": "short"}


def test_every_idea_cites_its_source():
    for idea in IDEAS.values():
        assert idea.summary.strip() and idea.source.strip()
        assert callable(idea.events)


def test_every_registered_idea_pins_its_direction_and_entry():
    """Direction and entry are frozen with the idea, like RACE (v182 Part A/B).
    Flipping either means a new idea with a new name, and editing this pin in
    the same diff."""
    assert ideas.DIRECTIONS == ("long", "short")
    assert ideas.ENTRY_MODES == ("next_open", "level")
    assert {n: i.direction for n, i in IDEAS.items()} == {
        "high52w": "long", "uptrend_pullback": "long", "gap_volume": "long",
        "turn_of_month": "long", "turtle_soup": "long", "quiet_pullback": "long",
        "bond_spike_rebound": "long", "dollar_drop": "long", "sweep_reclaim_bos": "long",
        "range_breakdown_close": "short", "range_breakdown_stop": "short",
        "vix_curve_calm": "long", "shock_support_break_short": "short",
        "shock_failed_bounce_short": "short", "fvg_overhead_aged": "long"}
    assert {n: i.entry for n, i in IDEAS.items()} == {
        "high52w": "next_open", "uptrend_pullback": "next_open", "gap_volume": "next_open",
        "turn_of_month": "next_open", "turtle_soup": "next_open",
        "quiet_pullback": "next_open", "bond_spike_rebound": "next_open",
        "dollar_drop": "next_open", "sweep_reclaim_bos": "next_open",
        "range_breakdown_close": "next_open", "range_breakdown_stop": "level",
        "vix_curve_calm": "next_open", "shock_support_break_short": "next_open",
        "shock_failed_bounce_short": "next_open", "fvg_overhead_aged": "next_open"}
    breakdown = ("range_breakdown_close", "range_breakdown_stop")
    special = (*breakdown, "shock_support_break_short", "shock_failed_bounce_short")
    older = {n: i for n, i in IDEAS.items() if n not in special}
    assert {n: (i.levels, i.control, i.family) for n, i in older.items()} == {
        n: (None, None, ()) for n in older}
    close = IDEAS["range_breakdown_close"]
    assert close.levels is None
    assert close.control is range_breakdown_close.control_events
    assert close.family == ("range_breakdown_close", "range_breakdown_stop")
    stop = IDEAS["range_breakdown_stop"]
    assert stop.levels is range_breakdown_stop.levels
    assert stop.control is range_breakdown_stop.control_events
    assert stop.family == close.family


def test_params_are_read_only_and_the_idea_is_frozen():
    idea = IDEAS["high52w"]
    with pytest.raises(TypeError):
        idea.params["near_high"] = 0.9
    with pytest.raises(dataclasses.FrozenInstanceError):
        idea.time_cap_bars = 5


def test_an_idea_refuses_an_unknown_direction_and_a_zero_cap():
    with pytest.raises(ValueError, match="direction"):
        Idea(name="x", events=_events, time_cap_bars=5, direction="sideways")
    with pytest.raises(ValueError):
        Idea(name="x", events=_events, time_cap_bars=0)


def test_an_idea_accepts_a_short_direction_and_defaults_to_long_next_open():
    short = Idea(name="x", events=_events, time_cap_bars=20, direction="short")
    assert short.direction == "short" and short.entry == "next_open"
    plain = Idea(name="x", events=_events, time_cap_bars=5)
    assert (plain.direction, plain.entry, plain.levels, plain.control, plain.family) == (
        "long", "next_open", None, None, ())


def test_every_registered_idea_is_raced_under_one_pinned_shape():
    """One shape per idea, frozen with the idea (v163 spec § One shape per
    idea). Flipping a shape means editing this pin in the same diff."""
    assert ideas.RACE_SHAPES == ("fixed", "trail")
    assert {n: i.race_shape for n, i in IDEAS.items()} == {
        "high52w": "fixed", "uptrend_pullback": "fixed", "gap_volume": "fixed",
        "turn_of_month": "fixed", "turtle_soup": "fixed", "quiet_pullback": "fixed",
        "bond_spike_rebound": "fixed", "dollar_drop": "fixed",
        "sweep_reclaim_bos": "fixed", "range_breakdown_close": "fixed",
        "range_breakdown_stop": "fixed", "vix_curve_calm": "fixed",
        "shock_support_break_short": "fixed", "shock_failed_bounce_short": "fixed",
        "fvg_overhead_aged": "fixed"}


MURPHY = ("Murphy (2004), Intermarket Analysis — shock proxy, "
          "see v174 § What the two shots can and cannot say")


def test_only_the_intermarket_and_shock_ideas_read_context_series():
    """v174 § 3: the six older ideas keep `events(df)`; the two new ones
    each name one context series and cite the scope section."""
    assert {n: i.context for n, i in IDEAS.items()} == {
        "high52w": (), "uptrend_pullback": (), "gap_volume": (), "turn_of_month": (),
        "turtle_soup": (), "quiet_pullback": (),
        "bond_spike_rebound": ("TLT",), "dollar_drop": ("UUP",),
        "sweep_reclaim_bos": (), "range_breakdown_close": (), "range_breakdown_stop": (),
        "vix_curve_calm": ("^VIX", "^VIX3M"),
        "shock_support_break_short": ("BREADTH_ATR1", "^VIX"),
        "shock_failed_bounce_short": ("BREADTH_ATR1", "^VIX"),
        "fvg_overhead_aged": ()}
    assert IDEAS["bond_spike_rebound"].source == MURPHY
    assert IDEAS["dollar_drop"].source == MURPHY


def _events(df):
    return df["Close"] > 0


def test_an_idea_defaults_to_the_fixed_shape():
    assert Idea(name="x", events=_events, time_cap_bars=5).race_shape == "fixed"


def test_an_unknown_race_shape_is_refused():
    with pytest.raises(ValueError, match="race shape"):
        Idea(name="x", events=_events, time_cap_bars=60, race_shape="donchian")


def test_a_trail_idea_needs_a_cap_of_at_least_sixty_bars():
    assert ideas.TRAIL_MIN_CAP == 60
    with pytest.raises(ValueError, match="at least 60"):
        Idea(name="x", events=_events, time_cap_bars=59, race_shape="trail")
    assert Idea(name="x", events=_events, time_cap_bars=60,
                race_shape="trail").race_shape == "trail"


def test_a_fixed_idea_keeps_any_cap_of_one_bar_or_more():
    assert Idea(name="x", events=_events, time_cap_bars=4).time_cap_bars == 4


def _fake_module(monkeypatch, name, **attrs):
    module = types.ModuleType(f"{ideas.__name__}.{name}")
    module.CAP, module.PARAMS = attrs.pop("CAP"), {"k": 1}
    module.SUMMARY, module.SOURCE, module.events = "s", "src", _events
    for key, value in attrs.items():
        setattr(module, key, value)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return name


def test_load_reads_the_race_constant_and_defaults_to_fixed(monkeypatch):
    plain = _fake_module(monkeypatch, "fake_plain", CAP=10)
    trail = _fake_module(monkeypatch, "fake_trail", CAP=60, RACE="trail")
    assert ideas._load(plain).race_shape == "fixed"
    assert ideas._load(trail).race_shape == "trail"


def test_load_refuses_a_trail_module_with_a_short_cap(monkeypatch):
    short = _fake_module(monkeypatch, "fake_short_trail", CAP=20, RACE="trail")
    with pytest.raises(ValueError, match="at least 60"):
        ideas._load(short)


def test_the_six_v140_ideas_read_no_context():
    for name in ("high52w", "uptrend_pullback", "gap_volume", "turn_of_month",
                 "turtle_soup", "quiet_pullback"):
        assert IDEAS[name].context == ()


def test_load_reads_the_context_constant_and_defaults_to_empty(monkeypatch):
    plain = _fake_module(monkeypatch, "fake_no_context", CAP=10)
    reads = _fake_module(monkeypatch, "fake_context", CAP=10, CONTEXT=["TLT"])
    assert ideas._load(plain).context == ()
    assert ideas._load(reads).context == ("TLT",)


def test_context_is_stored_as_a_tuple():
    idea = Idea(name="x", events=lambda df, context: df["Close"] > 0,
                time_cap_bars=5, context=["TLT", "UUP"])
    assert idea.context == ("TLT", "UUP")


def _levels(df):
    return df["Low"].shift(1)


def test_an_unknown_entry_mode_is_refused():
    with pytest.raises(ValueError, match="entry"):
        Idea(name="x", events=_events, time_cap_bars=20, entry="limit")


def test_a_level_idea_needs_levels_and_a_next_open_idea_refuses_them():
    with pytest.raises(ValueError, match="levels"):
        Idea(name="x", events=_events, time_cap_bars=20, entry="level")
    with pytest.raises(ValueError, match="levels"):
        Idea(name="x", events=_events, time_cap_bars=20, levels=_levels)
    idea = Idea(name="x", events=_events, time_cap_bars=20, direction="short",
                entry="level", levels=_levels)
    assert idea.entry == "level" and idea.levels is _levels


def test_level_entry_is_fixed_shape_only():
    with pytest.raises(ValueError, match="fixed"):
        Idea(name="x", events=_events, time_cap_bars=60, entry="level",
             levels=_levels, race_shape="trail")


def test_family_is_stored_as_a_tuple():
    idea = Idea(name="x", events=_events, time_cap_bars=5, family=["x", "y"])
    assert idea.family == ("x", "y")


def test_load_reads_direction_entry_levels_control_and_family(monkeypatch):
    plain = _fake_module(monkeypatch, "fake_long_default", CAP=10)
    short = _fake_module(monkeypatch, "fake_short_level", CAP=20, DIRECTION="short",
                         ENTRY="level", levels=_levels, control_events=_events,
                         FAMILY=["fake_short_level", "fake_other"])
    loaded = ideas._load(plain)
    assert (loaded.direction, loaded.entry, loaded.levels, loaded.control, loaded.family) == (
        "long", "next_open", None, None, ())
    loaded = ideas._load(short)
    assert loaded.direction == "short" and loaded.entry == "level"
    assert loaded.levels is _levels and loaded.control is _events
    assert loaded.family == ("fake_short_level", "fake_other")


def test_load_refuses_a_module_with_an_unknown_direction(monkeypatch):
    bad = _fake_module(monkeypatch, "fake_bad_direction", CAP=10, DIRECTION="both")
    with pytest.raises(ValueError, match="direction"):
        ideas._load(bad)


def test_the_shock_support_idea_pins_level_context_control_and_family():
    idea = IDEAS["shock_support_break_short"]
    assert idea.context_kind == "level"
    assert idea.control is shock_support_break_short.control_events
    assert idea.family == ("shock_support_break_short", "shock_failed_bounce_short")
    assert idea.levels is None and idea.entry == "next_open"
    assert {n for n, i in IDEAS.items() if i.context_kind != "z"} == {"shock_support_break_short",
                                                                              "shock_failed_bounce_short"}


def test_the_shock_failed_bounce_idea_pins_level_context_control_and_family():
    idea = IDEAS["shock_failed_bounce_short"]
    assert idea.context_kind == "level" and idea.context == ("BREADTH_ATR1", "^VIX")
    assert idea.control is shock_failed_bounce_short.control_events
    assert idea.family == IDEAS["shock_support_break_short"].family
    assert idea.levels is None and idea.entry == "next_open"


def _states(df):
    return df


def test_modes_and_the_defaults():
    """v214 G1: MODE is part of the frozen definition, like RACE/DIRECTION/ENTRY."""
    assert ideas.MODES == ("edge", "avoid")
    idea = Idea(name="x", events=_events, time_cap_bars=5)
    assert (idea.mode, idea.states) == ("edge", None)


@pytest.mark.invariant
def test_every_registered_idea_reads_edge_mode_with_no_states():
    """v214 witness: every idea frozen before v214 reads MODE = "edge" and no
    states(df), so its verdict, results doc and hypothesis stay byte-identical."""
    edge = {n: i for n, i in IDEAS.items() if n != "fvg_overhead_aged"}
    assert {n: (i.mode, i.states) for n, i in edge.items()} == {n: ("edge", None) for n in edge}


def test_the_overhead_gap_idea_is_the_only_avoid_idea():
    aged = IDEAS["fvg_overhead_aged"]
    assert {n for n, i in IDEAS.items() if i.mode == "avoid"} == {"fvg_overhead_aged"}
    assert aged.states is fvg_overhead_aged.states and aged.events is fvg_overhead_aged.events
    assert (aged.context, aged.context_kind, aged.levels, aged.control, aged.family) == (
        (), "z", None, None, ())


def test_mode_and_states_sit_directly_after_context_kind():
    names = [f.name for f in dataclasses.fields(Idea)]
    at = names.index("context_kind")
    assert names[at + 1: at + 3] == ["mode", "states"]


def test_load_reads_mode_and_states_and_defaults_to_edge(monkeypatch):
    plain = _fake_module(monkeypatch, "fake_edge_default", CAP=10)
    avoid = _fake_module(monkeypatch, "fake_avoid", CAP=20, MODE="avoid", states=_states)
    assert (ideas._load(plain).mode, ideas._load(plain).states) == ("edge", None)
    loaded = ideas._load(avoid)
    assert loaded.mode == "avoid" and loaded.states is _states


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError, match="mode 'veto'"):
        Idea(name="x", events=_events, time_cap_bars=20, mode="veto")


def test_an_avoid_idea_needs_states_and_an_edge_idea_refuses_them():
    with pytest.raises(ValueError, match="avoid idea needs states"):
        Idea(name="x", events=_events, time_cap_bars=20, mode="avoid")
    with pytest.raises(ValueError, match="edge idea takes no states"):
        Idea(name="x", events=_events, time_cap_bars=20, states=_states)
    idea = Idea(name="x", events=_events, time_cap_bars=20, mode="avoid", states=_states)
    assert idea.mode == "avoid" and idea.states is _states


def test_an_avoid_idea_races_the_fixed_shape_from_the_next_open():
    with pytest.raises(ValueError, match="fixed shape from the next open"):
        Idea(name="x", events=_events, time_cap_bars=60, race_shape="trail",
             mode="avoid", states=_states)
    with pytest.raises(ValueError, match="fixed shape from the next open"):
        Idea(name="x", events=_events, time_cap_bars=20, direction="short",
             entry="level", levels=_levels, mode="avoid", states=_states)


def test_load_refuses_an_avoid_module_without_states(monkeypatch):
    bad = _fake_module(monkeypatch, "fake_avoid_no_states", CAP=20, MODE="avoid")
    with pytest.raises(ValueError, match="states"):
        ideas._load(bad)


MARKET_SCOPE = {"turn_of_month", "bond_spike_rebound", "dollar_drop"}


def test_scopes_and_the_default():
    """v230 A2: SCOPE is part of the frozen definition, default "ticker"."""
    assert ideas.SCOPES == ("ticker", "market")
    assert Idea(name="x", events=_events, time_cap_bars=5).scope == "ticker"


def test_every_registered_idea_pins_its_scope():
    """v230 A2: exactly the three market-wide triggers named by the spec read
    SCOPE = "market"; every other idea (the shock ideas included) is "ticker"."""
    assert {n: i.scope for n, i in IDEAS.items()} == {
        n: ("market" if n in MARKET_SCOPE else "ticker") for n in IDEAS}


def test_scope_is_the_last_field():
    names = [f.name for f in dataclasses.fields(Idea)]
    assert names[-1] == "scope"
    assert names[-3:-1] == ["mode", "states"]


def test_an_unknown_scope_is_refused():
    with pytest.raises(ValueError, match="x: scope 'sector' is not one of"):
        Idea(name="x", events=_events, time_cap_bars=5, scope="sector")


def test_a_market_scope_avoid_idea_is_refused():
    with pytest.raises(ValueError, match="market-scope idea in avoid mode is not built in v230"):
        Idea(name="x", events=_events, time_cap_bars=20, mode="avoid", states=_states,
             scope="market")


def test_a_market_scope_level_idea_is_refused():
    with pytest.raises(ValueError,
                       match="market-scope idea with a level entry is not built in v230"):
        Idea(name="x", events=_events, time_cap_bars=20, direction="short",
             entry="level", levels=_levels, scope="market")


def test_a_market_scope_edge_idea_on_the_next_open_is_accepted():
    idea = Idea(name="x", events=_events, time_cap_bars=4, scope="market")
    assert (idea.scope, idea.mode, idea.entry) == ("market", "edge", "next_open")


@pytest.mark.parametrize("scope, mode, entry, expected", [
    ("ticker", "edge", "next_open", None),
    ("ticker", "avoid", "next_open", None),
    ("ticker", "edge", "level", None),
    ("market", "edge", "next_open", None),
    ("market", "avoid", "next_open", "a market-scope idea in avoid mode is not built in v230"),
    ("market", "edge", "level", "a market-scope idea with a level entry is not built in v230"),
    ("both", "edge", "next_open", "scope 'both' is not one of ('ticker', 'market')"),
])
def test_scope_problem_table(scope, mode, entry, expected):
    assert ideas._scope_problem(scope, mode, entry) == expected


def test_load_reads_scope_and_defaults_to_ticker(monkeypatch):
    plain = _fake_module(monkeypatch, "fake_scope_default", CAP=10)
    market = _fake_module(monkeypatch, "fake_scope_market", CAP=4, SCOPE="market")
    assert ideas._load(plain).scope == "ticker"
    assert ideas._load(market).scope == "market"


def test_load_refuses_an_unknown_scope(monkeypatch):
    bad = _fake_module(monkeypatch, "fake_scope_bad", CAP=4, SCOPE="world")
    with pytest.raises(ValueError, match="scope 'world'"):
        ideas._load(bad)
