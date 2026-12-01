"""v250 V250-1: characterization goldens for every route v250 touches, recorded from
the unchanged tree. Later tasks pass these unchanged (band-edge and clock pointers masked)."""
import json
import os

import pytest

from tests.admin_perf import analytics_endpoints as ae
from tests.admin_perf import golden_book as gb
from tests.admin_perf import record_golden
from tests.admin_perf.analytics_endpoints import (  # noqa: F401
    analytics_clock, analytics_probe_clock, analytics_seed)

NAMES = list(ae.ANALYTICS_ENDPOINTS)


def _get(client, name):
    response = client.get(ae.ANALYTICS_ENDPOINTS[name])
    assert response.status_code == 200, (name, response.status_code, response.get_data()[:300])
    return response.get_json()


def test_expand_walks_dicts_and_lists_and_skips_what_is_missing():
    payload = {"h": [{"run": {"lo": 1}}, {"run": {"lo": 2}}], "x": {"a": {"ci": 1}, "b": {"ci": None}}}
    assert ae.expand(payload, "/h/*/run/lo") == ["/h/0/run/lo", "/h/1/run/lo"]
    assert ae.expand(payload, "/x/*/ci") == ["/x/a/ci", "/x/b/ci"]
    assert ae.expand(payload, "/h/1/run/lo") == ["/h/1/run/lo"]
    assert ae.expand(payload, "/x/a/missing") == [] and ae.expand(payload, "/h/5/run") == []


def test_masked_hides_band_edges_and_clock_fields_only():
    payload = {"generated_at": "t0", "baseline": {"precision": 0.5, "precision_ci": [0.1, 0.9],
                                                  "net_r_ci": None, "n": 4}}
    out = ae.masked("cancel_precision", payload)
    assert out == {"generated_at": gb.MASK, "baseline": {"precision": 0.5, "precision_ci": gb.MASK,
                                                         "net_r_ci": gb.MASK, "n": 4}}
    assert payload["generated_at"] == "t0"                     # the caller's payload is untouched
    assert ae.masked("analytics_heat_grid", payload) == payload


def test_every_masked_name_is_an_endpoint():
    assert set(ae.BAND_EDGE_POINTERS) | set(ae.CLOCK_POINTERS) <= set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_clock_modules_cover_every_clock_read(name, analytics_seed, analytics_probe_clock, logged_in):
    gb.CALLERS.clear()                                  # the login read the clock too
    _get(logged_in, name)
    readers = {caller for caller in gb.CALLERS if caller.startswith("swingbot.")}
    assert readers <= set(ae.ANALYTICS_CLOCK_MODULES), sorted(readers - set(ae.ANALYTICS_CLOCK_MODULES))


@pytest.mark.parametrize("name", NAMES)
def test_every_mask_pattern_names_a_field(name, analytics_seed, analytics_clock, logged_in):
    live = _get(logged_in, name)
    for pattern in ae.BAND_EDGE_POINTERS.get(name, ()) + ae.CLOCK_POINTERS.get(name, ()):
        assert ae.expand(live, pattern), (name, pattern)


def test_both_band_routes_really_draw_their_bootstraps(analytics_seed, analytics_clock, logged_in):
    band = _get(logged_in, "analytics_variance_band")
    assert band["status"] == "ok" and band["expr"]["ci"] is not None
    assert all(h["run"]["p95_lo"] is not None for h in band["horizons"])
    precision = _get(logged_in, "cancel_precision")
    assert precision["headline"]["all"]["n"] > 0
    assert precision["headline"]["all"]["precision_ci"] is not None
    assert precision["baseline"]["n"] > 0


def test_the_strategy_view_has_more_than_one_row(analytics_seed, analytics_clock, logged_in):
    rows = _get(logged_in, "analytics_by_dimension_strategy")["rows"]
    assert len(rows) >= 3, [r["key"] for r in rows]


@pytest.mark.parametrize("name", ["analytics_variance_band", "cancel_precision"])
def test_band_bodies_repeat_exactly(name, analytics_seed, analytics_clock, logged_in):
    from swingbot.admin.api_v1 import cancel_precision
    first = _get(logged_in, name)
    cancel_precision.reset_memo()
    assert _get(logged_in, name) == first


@pytest.mark.parametrize("name", NAMES)
def test_route_matches_its_characterization_golden(name, analytics_seed, analytics_clock, logged_in):
    live = _get(logged_in, name)
    if os.environ.get("ADMIN_PERF_RECORD") == "1":
        record_golden.write_golden(name, live)
    golden = json.loads(gb.golden_path(name).read_text(encoding="utf-8"))
    assert ae.masked(name, live) == ae.masked(name, golden)
