# tests/charts/test_chart_theme.py
"""The Discord chart palette is the admin palette (spec v80 D5, spec v167 § 4).

`chart_style.THEME` copies the frontend tokens it names. This file resolves
them through scripts/dev/dump_tokens.py (_palette.scss then _tokens.scss, every
var() hop followed to a literal) and holds every chart colour to D5's rules:
it is a D1 token or a D2 series, it is not confusable with gain or loss, and
roles drawn together are distinct.
"""
import ast
import hashlib
import itertools
import json
import math
import re
import sys
from pathlib import Path

import pytest

from swingbot.core.charts import chart_style as cs
from tests.conftest import assert_rendered

# ~85% of suite runtime lives in nine files like this one; excluded from
# the fast tier (scripts/dev/testrun.py fast). See docs/claude/testing-cost.md.
pytestmark = pytest.mark.slow

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import dump_tokens  # noqa: E402  (scripts/dev is not a package)

D1_TOKENS = frozenset({
    "bg", "surface", "surface-raised", "surface-overlay", "border", "border-strong",
    "text", "text-secondary", "text-muted", "text-faint",
    "accent", "accent-fill", "info", "pos", "neg", "warn",
})
D2_SERIES = frozenset(f"chart-{i}" for i in range(1, 7))

# (sha256(THEME)[:16], STYLE_VERSION), oldest first (spec v167 § 4). When THEME
# changes, bump chart_style.STYLE_VERSION and APPEND a row; never edit a row.
# The last row must match the live pair, so a THEME edit without a version
# bump (or a bump without a THEME change) fails here.
STYLE_PINS: tuple[tuple[str, str], ...] = (
    ("fb0f840658155cd0", "v80"),
    ("96d64692ba7c2abf", "v167"),  # v167 §4: Arctic Navy
    ("4f15a0f1fb8a6d1e", "v181"),  # v181 §5: saturated teal/red valence pair
    ("05dcbfb119a03e02", "v195a"),  # v195 Phase 6: THEME gains accent, entry reads it
    ("f04168edd2b2e287", "v195"),  # v195 §1.1: Graphite
    ("ac23590d3bbc24ef", "v277"),  # v277 §1.2: Trading desk; THEME gains text-secondary
)

# constant -> the THEME key it must equal (the plan's D5 role table)
COLOUR_CONSTANTS = {
    "CHART_BG": "surface",
    "GRID_COLOR": "border",
    "SPINE_COLOR": "border-strong",
    "TEXT_COLOR": "text",
    "MUTED_TEXT_COLOR": "text-muted",
    "CHIP_BG": "surface-raised",
    "CHIP_EDGE": "border-strong",
    "UP_COLOR": "pos",
    "TARGET_COLOR": "pos",
    "DOWN_COLOR": "neg",
    "STOP_COLOR": "neg",
    "CURRENT_PRICE_COLOR": "text",
    "ENTRY_COLOR": "accent",
    "TARGET2_COLOR": "chart-3",
    "TARGET_STRATEGY_COLOR": "chart-2",
    "STOP_STRATEGY_COLOR": "chart-5",
    "TRENDLINE_RESISTANCE_COLOR": "chart-2",
    "TRENDLINE_SUPPORT_COLOR": "chart-5",
    "AVWAP_COLOR": "info",
    "VOLUME_PROFILE_COLOR": "info",
    "KC_COLOR": "text-secondary",
    "MACD_LINE_COLOR": "chart-1",
    "SIGNAL_LINE_COLOR": "chart-2",
    "RSI_LINE_COLOR": "chart-5",
    "PATH_COLOR": "text-faint",
    "TRAIL_COLOR": "warn",
    "DISCLAIMER_COLOR": "text-muted",
}

GAIN_LOSS = frozenset({"UP_COLOR", "DOWN_COLOR", "TARGET_COLOR", "STOP_COLOR"})

# Roles drawn at the same time. trade_chart.py draws plain trendlines only
# when no confirming source was passed and strategy overlays otherwise, so
# the two branches are separate sets; the stat chips above the price pane
# and the decision chart are sets of their own.
_PRICE_PANE = ("ENTRY_COLOR", "CURRENT_PRICE_COLOR", "TARGET2_COLOR", "KC_COLOR",
               "VOLUME_PROFILE_COLOR", "PATH_COLOR", "TRAIL_COLOR")
CO_OCCURRING = {
    "price pane, confirming source": _PRICE_PANE + ("TARGET_STRATEGY_COLOR", "STOP_STRATEGY_COLOR"),
    "price pane, plain trendlines": _PRICE_PANE + ("TRENDLINE_RESISTANCE_COLOR", "TRENDLINE_SUPPORT_COLOR"),
    "stat-chip row": ("CURRENT_PRICE_COLOR", "TARGET2_COLOR", "RSI_LINE_COLOR",
                      "SIGNAL_LINE_COLOR", "MACD_LINE_COLOR"),
    "MACD pane": ("MACD_LINE_COLOR", "SIGNAL_LINE_COLOR"),
    "decision chart": ("ENTRY_COLOR", "AVWAP_COLOR"),
}


def _resolve() -> dict[str, str]:
    """Every admin token with its var() hops followed to a literal (spec v167 § 1).

    Not a private regexp over _tokens.scss: once tier 2 is var(--palette-name),
    a hex-only match finds nothing. One resolver per language, both held to
    tests/charts/resolved_tokens.json."""
    return {name: value.lower() for name, value in dump_tokens.resolve_tokens().items()}


def _oklab(hex_colour: str) -> tuple[float, float, float]:
    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(int(hex_colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def delta_e(a: str, b: str) -> float:
    """OKLab distance x100 -- the normal-vision dE the dataviz validator
    reports. Not CIE76: the old pink resistance line is 15.4 CIE76 from loss
    and only 5.9 here, and it read as a loss."""
    return 100 * math.dist(_oklab(a), _oklab(b))


def test_delta_e_matches_the_validator_on_a_known_pair():
    assert delta_e("#ec407a", "#ff5470") == pytest.approx(5.9, abs=0.1)
    assert delta_e("#c97a22", "#ff5470") == pytest.approx(15.6, abs=0.1)


def test_theme_names_only_d1_tokens_and_d2_series():
    assert set(cs.THEME) <= D1_TOKENS | D2_SERIES


def test_theme_matches_the_admin_tokens_byte_for_byte():
    tokens = _resolve()
    for name, value in cs.THEME.items():
        assert tokens[name] == value.lower(), name


def test_resolver_reproduces_the_committed_fixture():
    """frontend/src/app/ui/resolve-token.spec.ts holds the TypeScript resolver
    to the same file, so the two resolvers cannot drift apart unnoticed and a
    token edit without regenerating fails here (spec v167 § 1)."""
    fixture = json.loads(dump_tokens.FIXTURE.read_text(encoding="utf-8"))
    assert dump_tokens.resolve_tokens() == fixture


@pytest.mark.parametrize("constant, token", sorted(COLOUR_CONSTANTS.items()))
def test_each_colour_constant_is_its_token(constant, token):
    assert getattr(cs, constant) == cs.THEME[token]


def test_the_entry_line_is_the_app_accent():
    """v195 Phase 6: the alert image's entry line is the app's entry line.

    frontend/src/app/ui/chart/plan-lines.ts draws entry in --accent, so the
    PNG reads the same token instead of a chart series (it read chart-1)."""
    assert cs.THEME["accent"] == _resolve()["accent"]
    assert cs.ENTRY_COLOR == cs.THEME["accent"]


def test_orange_means_stop_and_levels_differ_by_dash():
    """v277 §1.2: price is ink, the trail (a stop) keeps the warning orange,
    and entry, stop and price lines differ by dash pattern, not only colour."""
    assert cs.CURRENT_PRICE_COLOR == cs.THEME["text"] != cs.TRAIL_COLOR
    assert set(cs.LEVEL_DASHES) == {"entry", "stop", "target", "price"}
    assert len({cs.level_linestyle(role) for role in ("entry", "stop", "price")}) == 3
    # mplfinance's hlines accept named styles only (never a dash tuple)
    assert set(cs.LEVEL_DASHES.values()) <= {"-", "--", "-.", ":"}
    with pytest.raises(KeyError):
        cs.level_linestyle("trail")


def test_every_colour_constant_is_accounted_for():
    """A new colour constant has to join COLOUR_CONSTANTS, which is what puts
    it through the token and gain/loss checks."""
    declared = {name for name in vars(cs)
                if name.endswith("_COLOR")
                or name in {"CHART_BG", "CHIP_BG", "CHIP_EDGE"}}
    assert declared == set(COLOUR_CONSTANTS)


_HEX = re.compile(r"^#[0-9a-fA-F]{3,8}$")


def _colour_literals(path: Path) -> list[str]:
    import matplotlib.colors as mcolors

    names = set(mcolors.CSS4_COLORS)
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value.strip()
            if _HEX.match(value) or value.lower() in names:
                found.append(f"{path.name}:{node.lineno}: {value!r}")
    return found


def test_no_colour_literal_outside_chart_style():
    """Every chart colour goes through THEME, so a colour cannot escape the
    token and dE checks by being typed straight into a drawing module."""
    charts = Path(cs.__file__).parent
    offenders = [hit for path in sorted(charts.glob("*.py")) if path.name != "chart_style.py"
                 for hit in _colour_literals(path)]
    assert offenders == []


def test_the_old_admin_palette_mirror_is_gone():
    """swingbot/admin/static/tokens.css outlived the Jinja pages it styled and
    survived only as the other side of this file's old sync test."""
    assert not (REPO / "swingbot" / "admin" / "static" / "tokens.css").exists()


@pytest.mark.parametrize("constant", sorted(set(COLOUR_CONSTANTS) - GAIN_LOSS))
def test_no_colour_reads_as_gain_or_loss(constant):
    colour = getattr(cs, constant)
    assert delta_e(colour, cs.UP_COLOR) >= 10, f"{constant} vs gain"
    assert delta_e(colour, cs.DOWN_COLOR) >= 10, f"{constant} vs loss"


@pytest.mark.parametrize("group", sorted(CO_OCCURRING))
def test_roles_drawn_together_are_distinct(group):
    for a, b in itertools.combinations(CO_OCCURRING[group], 2):
        assert delta_e(getattr(cs, a), getattr(cs, b)) >= 10, f"{group}: {a} vs {b}"


def test_generate_trade_chart_smoke(tmp_path, monkeypatch):
    """End-to-end render on synthetic OHLCV: produces a non-trivial PNG.
    No golden pixels (brittle) — existence + size only."""
    import numpy as np
    import pandas as pd
    from swingbot.core.charts.trade_chart import generate_trade_chart

    idx = pd.bdate_range("2025-01-01", periods=120)
    close = pd.Series(100 + np.cumsum(np.random.default_rng(7).normal(0, 1, 120)), index=idx)
    df = pd.DataFrame({"Open": close.shift(1).fillna(close), "High": close + 1,
                       "Low": close - 1, "Close": close, "Volume": 1_000_000}, index=idx)
    out = generate_trade_chart(
        ticker="TEST", df=df, entry=float(close.iloc[-1]),
        stop_loss=float(close.iloc[-1]) * 0.95, take_profit=float(close.iloc[-1]) * 1.08,
        direction="bullish", strategy="RSI", horizon_label="2w", out_dir=str(tmp_path),
    )
    assert out is not None
    assert_rendered(out)


def _theme_digest() -> str:
    return hashlib.sha256(json.dumps(cs.THEME, sort_keys=True).encode()).hexdigest()[:16]


def test_style_version_is_pinned_to_the_theme_digest():
    """The chart cache keys on STYLE_VERSION (swingbot/core/charts/cache.py), so
    a THEME change that keeps the old version would keep serving old PNGs."""
    assert (_theme_digest(), cs.STYLE_VERSION) == STYLE_PINS[-1]


def test_style_pins_never_reuse_a_version_or_digest():
    digests = [digest for digest, _ in STYLE_PINS]
    versions = [version for _, version in STYLE_PINS]
    assert len(set(digests)) == len(digests)
    assert len(set(versions)) == len(versions)
