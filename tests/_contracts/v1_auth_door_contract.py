"""Shared contract: every /api/v1 route refuses an anonymous call (v268 CONTRACT bucket)."""
from __future__ import annotations

from tests.admin.api_v1_contract import assert_error


class V1AuthDoorContract:
    """Run by a ``Test*`` subclass that provides the ``route`` fixture: ``(method, path)``.

    An anonymous call answers the spec-shaped 401 (``auth`` code, JSON body).

    Merged (v268) from these ``test_requires_auth``-style tests (none carried a docstring):
    tests/admin/test_api_v1_analytics.py::test_dims_requires_auth,
    tests/admin/test_api_v1_analytics_cohort.py::test_requires_auth,
    tests/admin/test_api_v1_calendar.py::test_day_requires_auth,
    tests/admin/test_api_v1_calendar.py::test_requires_auth,
    tests/admin/test_api_v1_calendar.py::test_sparklines_require_auth,
    tests/admin/test_api_v1_dashboard.py::test_requires_auth,
    tests/admin/test_api_v1_jobs.py::test_job_result_requires_auth,
    tests/admin/test_api_v1_jobs.py::test_jobs_require_auth,
    tests/admin/test_api_v1_ops_health.py::test_requires_auth,
    tests/admin/test_api_v1_risk.py::test_requires_auth,
    tests/admin/test_api_v1_session.py::test_health_requires_auth_and_returns_json_401,
    tests/admin/test_api_v1_system_scan.py::test_logs_require_auth,
    tests/admin/test_api_v1_system_scan.py::test_scan_requires_auth,
    tests/admin/test_api_v1_system_settings.py::test_requires_auth,
    tests/admin/test_api_v1_trade_export.py::test_requires_auth,
    tests/admin/test_api_v1_trades.py::test_requires_auth,
    tests/admin/test_api_v1_watchlist.py::test_requires_auth,
    tests/admin/test_api_analytics.py::test_by_dimension_requires_auth_like_every_other_analytics_route,
    tests/admin/test_api_analytics.py::test_equity_curve_requires_auth_like_every_other_analytics_route,
    tests/admin/test_api_analytics.py::test_range_requires_auth_like_every_other_analytics_route
    ("like every other analytics route"),
    tests/admin/test_api_v1_risk.py::test_killswitch_read_requires_auth,
    tests/admin/test_api_v1_versions.py::test_requires_auth,
    tests/admin/test_api_v1_benchmark.py::test_the_route_requires_auth,
    tests/admin/test_api_v1_equity.py::test_requires_auth,
    tests/admin/test_api_v1_intraday_trend.py::test_the_endpoint_requires_auth,
    tests/admin/test_api_v1_market_regime.py::test_the_endpoint_requires_auth,
    tests/admin/test_api_v1_system_events.py::test_requires_auth,
    tests/admin/test_api_v1_analytics_override_fidelity.py::test_requires_auth,
    tests/admin/test_api_v1_analytics_partials.py::test_requires_auth,
    tests/admin/test_api_v1_analytics_variance_band.py::test_requires_auth,
    tests/admin/test_api_v1_trade_detail.py::test_requires_auth,
    tests/admin/test_api_v1_trade_note.py::test_requires_auth,
    tests/admin/test_api_v1_users.py::test_without_a_principal_every_route_is_401.
    """

    def test_requires_login(self, client, route):
        method, path = route
        assert_error(client.open(path, method=method), "auth", 401)
