"""v250 V250-11: the ADMIN_PREBUILT_VIEWS rollback switch and the derived field lists."""
import inspect
import pathlib
import re

from swingbot import config
from swingbot.core.analytics import fingerprints as fp

REPO = pathlib.Path(__file__).resolve().parents[2]
ATTR = "ADMIN_PREBUILT_VIEWS"


def _field():
    return next(f for f in config.FIELDS if f.attr == ATTR)


def test_is_a_hot_reloadable_admin_ui_on_off_select_after_the_store_snapshot():
    field = _field()
    assert (field.key, field.section, field.type, field.default) == (ATTR, "Admin UI", "select", "on")
    assert [o[0] if isinstance(o, (tuple, list)) else o for o in field.options] == ["on", "off"]
    assert field.hot_reloadable is True
    assert field.help.startswith("v250. ")
    attrs = [f.attr for f in config.FIELDS]
    assert attrs.index(ATTR) == attrs.index("ADMIN_STORE_SNAPSHOT") + 1


def test_a_typo_falls_back_to_on_and_off_is_case_blind():
    assert config._cast(_field(), "OFF") == "off"
    assert config._cast(_field(), "maybe") == "on"


def test_env_example_lists_it_with_its_default():
    assert f"\n{ATTR}=on\n" in (REPO / ".env.example").read_text(encoding="utf-8")


def test_prebuilt_on_reads_config_at_call_time(monkeypatch):
    monkeypatch.setattr(config, ATTR, "on")
    assert fp.prebuilt_on() is True
    monkeypatch.setattr(config, ATTR, "off")
    assert fp.prebuilt_on() is False


def test_config_keys_cover_every_setting_the_account_defaults_read():
    from swingbot.core.planning import account
    read = set(re.findall(r"app_config\.([A-Z_]+)", inspect.getsource(account.load_account_config)))
    assert read <= set(fp.CONFIG_KEYS)
    assert {"CURRENCY_SYMBOL", "ALPACA_ENABLED"} <= set(fp.CONFIG_KEYS)
    assert list(fp.CONFIG_KEYS) == sorted(fp.CONFIG_KEYS)
    assert all(hasattr(config, name) for name in fp.CONFIG_KEYS)


def _perturb(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    return f"{value}~"


def test_filled_plan_fields_cover_what_filled_rows_reads():
    """Perturb every field outside FILLED_PLAN_FIELDS on a filled plan: the rows never move."""
    from swingbot.core.analytics import cancel_rows
    from swingbot.core.planning.plan_engine import plan_to_dict
    from tests.analytics.test_cancel_rows import _filled, _frame, _loader
    base = plan_to_dict(_filled())
    loader = _loader(_frame())
    want = cancel_rows.filled_rows([base], loader)
    for key, value in base.items():
        if key in fp.FILLED_PLAN_FIELDS or value is None or isinstance(value, (list, dict)):
            continue
        try:
            got = cancel_rows.filled_rows([{**base, key: _perturb(value)}], loader)
        except Exception as exc:            # a crash means the field is read
            raise AssertionError(f"filled_rows reads {key!r}: {exc!r}") from exc
        assert got == want, f"filled_rows reads {key!r}; add it to FILLED_PLAN_FIELDS"


BODY_MODULES = ("swingbot/core/backtesting/instrument/stats.py", "swingbot/core/backtesting/registry.py",
                "swingbot/core/edge/strategy_soak.py", "swingbot/core/marketdata/daily_delta.py",
                "swingbot/core/marketdata/fx.py", "swingbot/core/marketdata/fx_convert.py",
                "swingbot/core/marketdata/fx_daily.py",
                # v250 final fix F4: HORIZONS/STRATEGY_GATES, NON_INFERIORITY_R, spot metals, plans
                "swingbot/core/market/strategy_types.py", "swingbot/core/backtesting/acceptance.py",
                "swingbot/core/marketdata/spot_metals.py", "swingbot/core/planning/plan_types.py",
                "swingbot/core/planning/account.py")


def test_code_token_hashes_the_modules_bodies_read_outside_the_code_dirs():
    paths = fp._code_paths(REPO)
    for rel in BODY_MODULES:
        assert (REPO / rel).is_file() and rel in paths, rel


def test_code_token_hashes_every_alembic_revision():
    """A DDL-only migration keeps every row's xmin, so only the code token re-keys the views."""
    paths = fp._code_paths(REPO)
    revisions = sorted((REPO / "swingbot/core/db/migrations/versions").glob("*.py"))
    assert revisions
    for path in revisions:
        assert path.relative_to(REPO).as_posix() in paths, path.name
