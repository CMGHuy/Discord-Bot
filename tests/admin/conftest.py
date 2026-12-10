"""Flask app/client fixtures for the admin UI test suite.

Every admin route test in tests/admin/*.py depends on `client` (a Flask
test client, no live server, no Discord, no yfinance) and `auth` (a Basic
Auth header matching the module's ADMIN_USERNAME/ADMIN_PASSWORD env-var
defaults, both "admin"). `admin_app` does the actual isolation: it points
swingbot.config.DATA_DIR at a fresh tmp_path and reloads every admin module
that bakes a data-dir-derived path into a module-level constant at import
time, so no test run ever touches the real project's data/ directory.
"""
import base64
import importlib
import json

import pytest
from tests.store_seed import seed_store

# Modules (in dependency order) that compute a path from config.DATA_DIR at
# import time and therefore must be reloaded AFTER config.DATA_DIR is
# monkeypatched, or their already-bound constants would still point at
# whatever DATA_DIR was when they were first imported (which may be the
# real project's data/ directory, from some earlier, unrelated test run).
# Tasks C4 (api.py), C5 (pages.py), and C29 (jobs.py) each append their new
# module's dotted path here as those modules are created.
_RELOAD_MODULES = [
    "swingbot.admin.helpers",
    "swingbot.admin.app",
    # `api` and `pages` were here until Release B deleted them. `queries`
    # takes pages.py's place: it holds the read-side helpers the v1 API kept
    # using, and it reads DATA_DIR the same way, so it needs the same reload.
    "swingbot.admin.queries",
    "swingbot.admin.jobs",
]

# swingbot.admin.api_v1.* is deliberately ABSENT from the list above, and must
# stay that way. app.py is reloaded near the top of it, and app.py's own body
# calls api_v1.register(app) -- so Flask captures the CURRENT ApiError class in
# its error handler at that moment. Reloading api_v1 afterwards would rebuild
# ApiError as a different class object, and the reloaded parse helpers would
# raise the new one while the app still dispatches on the old: every 400 would
# escape its handler and surface as a 500.
#
# api_v1 needs no reload anyway. It bakes no DATA_DIR path, its stores are
# constructed per request (so they read the patched config.DATA_DIR live), and
# its modules reach app.py through MODULE attribute access rather than binding
# names at import time, so a reloaded app.py is picked up automatically.
# An api_v1 module that ever does bake an import-time path is the one case that
# would need revisiting -- prefer making it read the value per request.

# TRAP for any test importing from a module in the list above: importlib.reload
# mutates the module's __dict__ IN PLACE. Functions that survive the reload
# resolve globals against that updated dict, so they raise the NEW ApiError --
# while a module-level `from swingbot.admin.api_v1 import ApiError` in a test
# still holds the OLD class object. pytest.raises() then silently stops
# matching, and only in files where some earlier test used `client` (which is
# what triggers the reload). Import the MODULE and use attribute access:
#     from swingbot.admin import api_v1 as v1   ->   v1.ApiError
# See tests/admin/test_api_v1_skeleton.py.


@pytest.fixture
def admin_app(tmp_path, monkeypatch):
    from swingbot import config

    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    # helpers.py does `ENV_PATH = config.ENV_PATH` at ITS OWN import time --
    # a module-level alias, not a live read of config.ENV_PATH on every
    # call. Patching config.ENV_PATH alone would do nothing once helpers.py
    # has already been imported once (e.g. by an earlier test); the reload
    # loop below re-executes that alias assignment against the patched
    # value. Without this, Settings-page tests (Tasks C38-C41) that save/
    # export/import would read and WRITE THE REAL PROJECT'S .env FILE --
    # caught by re-reading helpers.py closely rather than assuming
    # DATA_DIR alone was enough isolation.
    monkeypatch.setattr(config, "ENV_PATH", str(tmp_path / ".env"))
    # `config` loaded the checkout's real .env into os.environ at import, and
    # app.py reads ADMIN_* from os.environ when it is reloaded below, so a dev
    # machine with its own credentials would 401 every `admin:admin` fixture.
    # A test that wants other credentials sets them itself afterwards.
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    # Likewise production's MARKETDATA_LAYER=count would route the tape and
    # price tests to the shared layer instead of their mocks.
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    # app.py's before_request hook calls config.auto_reload_if_changed() on
    # every request (see its docstring), which -- if the tmp .env's mtime
    # signature differs from the cached config._ENV_MTIME, as it always
    # will the first time -- calls config.reload(), which reassigns the
    # MODULE GLOBAL config._ENV_MTIME to the CURRENT (tmp-path) signature.
    # That reassignment happens via a plain `global` statement in
    # production code, not through monkeypatch, so monkeypatch has no way
    # to know about it and won't undo it at teardown on its own. Left
    # alone, the tmp file's signature stays cached for the rest of this
    # xdist worker's life: the next test in the same worker that reads the
    # REAL .env sees a signature mismatch against that stale tmp-path
    # value, thinks the real file "changed", and silently overwrites that
    # test's own monkeypatched config with production .env values.
    #
    # Snapshot-and-restore trick: passing the attribute's OWN current value
    # back into monkeypatch.setattr is a no-op right now, but it registers
    # monkeypatch's teardown to restore exactly this value -- undoing
    # whatever auto_reload_if_changed() reassigns it to during the test,
    # the same way monkeypatch already protects ENV_PATH/DATA_DIR.
    monkeypatch.setattr(config, "_ENV_MTIME", config._ENV_MTIME)

    # Seed the account row every admin route touches at least indirectly
    # (load_account_config()) so a fresh empty database never seeds a
    # default one mid-request.
    seed_store("account", {
        "balance": 10000.0, "risk_pct": 1.0, "max_position_pct": 20.0,
        "sizing_mode": "risk_pct", "balance_history": [],
    })

    # The scan trigger/pause flags belong to the bot's runstate module, which
    # the admin calls into and which bakes its paths at import time. Patched,
    # not reloaded: a reload would leave this test's tmp_path in the module
    # for every later test in the worker.
    from swingbot.commands.scanning import runstate

    mod = None
    for name in _RELOAD_MODULES:
        mod = importlib.reload(importlib.import_module(name))

    # v194 B7: admin money converts to the account currency through
    # swingbot.core.marketdata.fx. Pinned to "every ticker quotes in the
    # account currency" -- identity, no rate, no network -- so each route's
    # existing figures stand. tests/admin/test_api_v1_money.py fakes real rates.
    from swingbot.core.marketdata import fx
    monkeypatch.setattr(fx, "quote_currency_code", lambda ticker, **_kw: fx.account_currency_code())

    app = mod.app if hasattr(mod, "app") else importlib.import_module("swingbot.admin.app").app
    app.config.update(TESTING=True)
    yield app


@pytest.fixture
def client(admin_app):
    return admin_app.test_client()


@pytest.fixture
def auth():
    token = base64.b64encode(b"admin:admin").decode("ascii")
    return {"Authorization": f"Basic {token}"}


@pytest.fixture(autouse=True)
def _pin_admin_refresher_off(monkeypatch):
    """v201: the admin suite keeps covering today's request-time paths; the
    refresher-on paths are tested in tests/admin_market/."""
    from swingbot import config
    monkeypatch.setattr(config, "ADMIN_REFRESHER", "off")


@pytest.fixture(autouse=True)
def _clear_login_limiter():
    """v148: login_limiter is NOT in _RELOAD_MODULES (nothing in it bakes a
    path), so its module-level LIMITER would carry one test's failed sign-ins
    into the next and lock it out. Cleared before and after every admin test."""
    from swingbot.admin import login_limiter

    login_limiter.LIMITER.reset()
    yield
    login_limiter.LIMITER.reset()


@pytest.fixture(autouse=True)
def _fast_password_hash(monkeypatch):
    """v207: scrypt costs tens of milliseconds per hash. Viewer tests hash and
    check passwords constantly, so the suite uses a one-iteration PBKDF2;
    production keeps principals.HASH_METHOD = "scrypt". A stored hash names its
    own method, so checks keep working whichever method made it."""
    from swingbot.admin import principals

    monkeypatch.setattr(principals, "HASH_METHOD", "pbkdf2:sha256:1")


@pytest.fixture
def admin_users_table_missing(monkeypatch):
    """v207: the deploy window before `alembic upgrade head` -- the admin_users
    repository points at a table Postgres has never seen, so every lookup
    raises a real UndefinedTable (the shared test table is left alone)."""
    import sqlalchemy as sa

    from swingbot.core.db import schema
    from swingbot.core.db.repositories import admin_users as au

    ghost = sa.Table("admin_users_not_migrated", sa.MetaData(),
                     *[sa.Column(c.name, c.type, primary_key=c.primary_key)
                       for c in schema.admin_users.columns])
    repo = au.AdminUsersRepository()
    repo.table, repo.key_col = ghost, ghost.c.id
    monkeypatch.setattr(au, "_repo", repo)
    monkeypatch.setattr(au, "_warned_missing", False)
    return repo


VIEWER_USERNAME = "viewer1"
VIEWER_PASSWORD = "viewer-password-1"


@pytest.fixture
def viewer_client(client):
    """v207: `client` signed in through POST /api/v1/session as a viewer.

    Returns (client, row); `row` is the repository row as created (id,
    credential_version 1). An admin Basic header (`auth`) still works on the
    same client for setup calls."""
    from swingbot.admin import principals
    from swingbot.core.db.repositories.admin_users import admin_users_repo

    row = admin_users_repo().create_user(VIEWER_USERNAME,
                                         principals.hash_password(VIEWER_PASSWORD))
    response = client.post("/api/v1/session",
                           json={"username": VIEWER_USERNAME, "password": VIEWER_PASSWORD})
    assert response.status_code == 200, response.get_json()
    return client, row


@pytest.fixture
def layer_quotes(monkeypatch):
    """v171: MARKETDATA_LAYER=on with data.get_quote_batch answered from
    `state["quotes"]`; records (tickers, asker, fresh-marked) per call."""
    from swingbot import config
    from swingbot.core.marketdata import data
    from swingbot.core.marketdata.shared import kinds

    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    state = {"quotes": {}, "calls": []}

    def fake(tickers, *, asker, max_age_s=None, fresh_only=False):
        state["calls"].append((list(tickers), asker, kinds.is_fresh_request()))
        wanted = {t.upper() for t in tickers}
        return {t: q for t, q in state["quotes"].items() if t in wanted}
    monkeypatch.setattr(data, "get_quote_batch", fake)
    return state


@pytest.fixture
def logged_in(client):
    """The test client after a /api/v1/session login as admin/admin
    (v268: moved from 34 test files)."""
    client.post("/api/v1/session", json={"username": "admin", "password": "admin"})
    return client


@pytest.fixture
def seed(admin_app, tmp_path):
    """Write plans/trades straight into the stores; they read them fresh on
    construction (v268: moved from 3 test files)."""
    def _seed(plans=(), trades=()):
        seed_store("plans", list(plans))
        seed_store("trades", list(trades))
    return _seed


@pytest.fixture
def seed_trades(admin_app, tmp_path):
    """Write trades straight into the store (v268: moved from 3 test files)."""
    def _seed(trades=()):
        seed_store("trades", list(trades))
    return _seed
