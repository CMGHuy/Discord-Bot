"""v262: the async fetch switch, its concurrency and the quote-staleness knobs."""
import pathlib
import re

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (type, default, min, max, options)
V262_FIELDS = {
    "MARKETDATA_ASYNC": ("select", "off", None, None, ["off", "shadow", "on"]),
    "MARKETDATA_ASYNC_CONCURRENCY": ("number", "4", 1, 8, []),
    "QUOTE_STALE_SESSION_S": ("float", "60", 10, 600, []),
    "QUOTE_STALE_EXTENDED_S": ("float", "300", 30, 3600, []),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V262_FIELDS))
def test_field_is_a_hot_reloadable_excluded_data_sources_knob(attr):
    field = _field(attr)
    kind, default, lo, hi, options = V262_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", kind, default)
    assert (field.min, field.max) == (lo, hi)
    assert [value for value, _label in field.options] == options
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert "v262" in field.help


def test_fields_sit_together_after_the_yfinance_budget():
    attrs = [f.attr for f in config.FIELDS]
    at = attrs.index("YF_BUDGET_PER_MINUTE")
    assert attrs[at + 1:at + 5] == list(V262_FIELDS)


def test_async_mode_is_a_validated_mode_select():
    assert config._MODE_VALUES["MARKETDATA_ASYNC"] == ("off", "shadow", "on")
    field = _field("MARKETDATA_ASYNC")
    assert config._cast_mode(field, "SHADOW") == "shadow"
    assert config._cast_mode(field, "bogus") == "off"


def test_staleness_knobs_cast_to_float():
    assert config._CASTERS["float"](_field("QUOTE_STALE_SESSION_S").default) == 60.0
    assert config._CASTERS["float"](_field("QUOTE_STALE_EXTENDED_S").default) == 300.0


@pytest.mark.parametrize("attr", sorted(V262_FIELDS))
def test_env_example_documents_the_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert re.search(rf"^{attr}={re.escape(V262_FIELDS[attr][1])}$", text, re.MULTILINE)


def test_requirements_pin_httpx_with_http2_and_h2():
    lines = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "httpx[http2]==0.28.1" in lines
    assert any(re.fullmatch(r"h2==\d+\.\d+\.\d+", line) for line in lines)
