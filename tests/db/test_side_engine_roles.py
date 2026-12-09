"""v260 B4: the side pool is sized per container role, waits on its own
pool timeout, and a pool wait never trips the database-down back-off."""
import multiprocessing
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.db import side_engine

SIZES = {"BOT": (2, 3), "ADMIN": (1, 3), "REFRESHER": (1, 1), "WORKER": (1, 1)}


@pytest.fixture
def pool_keys(monkeypatch):
    for key, (size, overflow) in SIZES.items():
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_SIZE", size)
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_OVERFLOW", overflow)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_TIMEOUT_MS", 1000)
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: None)


@pytest.fixture
def side_db(db_committed, db_engine, monkeypatch, pool_keys):
    monkeypatch.setattr(config, "DATABASE_URL", db_engine.url.render_as_string(hide_password=False))
    monkeypatch.setattr(config, "MARKETDATA_PG_TIMEOUT_MS", 250)
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    side_engine.reset()
    yield db_committed
    side_engine.reset()


class _FakeEngine:
    def __init__(self, **kw):
        self.kw = kw
        self.disposed = False

    def dispose(self):
        self.disposed = True


@pytest.fixture
def built(monkeypatch, pool_keys):
    """Every create_engine call the side engine makes, without a database."""
    calls = []

    def fake_create_engine(url, **kw):
        calls.append(_FakeEngine(url=url, **kw))
        return calls[-1]
    monkeypatch.setattr(side_engine, "create_engine", fake_create_engine)
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:1/none")
    monkeypatch.setattr(config, "MARKETDATA_PG_TIMEOUT_MS", 250)
    side_engine.reset()
    yield calls
    side_engine.reset()


def test_role_keys_name_the_four_roles():
    assert side_engine.ROLE_KEYS == {"bot": "BOT", "admin": "ADMIN",
                                     "refresher": "REFRESHER", "worker": "WORKER"}


@pytest.mark.parametrize("role,expected", [
    ("bot", (2, 3)), ("admin", (1, 3)), ("refresher", (1, 1)), ("worker", (1, 1)),
    ("local", (2, 3)), ("nonsense", (2, 3)), ("", (2, 3))])
def test_role_limits_reads_the_role_keys_and_sizes_unknown_like_bot(pool_keys, role, expected):
    assert side_engine.role_limits(role) == expected


def test_role_limits_follow_the_config_keys(pool_keys, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_ADMIN_SIZE", 4)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_ADMIN_OVERFLOW", 0)
    assert side_engine.role_limits("admin") == (4, 0)


@pytest.mark.parametrize("role,expected", [("bot", (2, 3)), ("admin", (1, 3)), ("refresher", (1, 1))])
def test_pool_limits_follow_the_process_role(pool_keys, monkeypatch, role, expected):
    monkeypatch.setattr(config, "PROCESS_ROLE", role, raising=False)
    assert side_engine.pool_limits() == expected


def test_an_unset_role_sizes_like_bot(pool_keys, monkeypatch):
    monkeypatch.delattr(config, "PROCESS_ROLE", raising=False)
    assert side_engine.pool_limits() == (2, 3)


def test_a_spawned_worker_uses_the_worker_sizes_whatever_the_role(pool_keys, monkeypatch):
    monkeypatch.setattr(config, "PROCESS_ROLE", "admin", raising=False)
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: object())
    assert side_engine.pool_limits() == (1, 1)


@pytest.mark.parametrize("role,size,overflow", [("bot", 2, 3), ("admin", 1, 3), ("refresher", 1, 1)])
def test_each_role_builds_its_engine_with_its_own_sizes(built, monkeypatch, role, size, overflow):
    monkeypatch.setattr(config, "PROCESS_ROLE", role, raising=False)
    side_engine._get()
    assert (built[0].kw["pool_size"], built[0].kw["max_overflow"]) == (size, overflow)


def test_pool_wait_is_its_own_key_and_statements_keep_theirs(built):
    side_engine._get()
    kw = built[0].kw
    assert kw["pool_timeout"] == 1.0
    assert "statement_timeout=250" in kw["connect_args"]["options"]
    assert "lock_timeout=250" in kw["connect_args"]["options"]


def test_pool_keys_are_restart_only(built, monkeypatch):
    first = side_engine._get()
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_BOT_SIZE", 5)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_TIMEOUT_MS", 3000)
    assert side_engine._get() is first and len(built) == 1


def test_a_new_statement_timeout_still_rebuilds(built, monkeypatch):
    first = side_engine._get()
    monkeypatch.setattr(config, "MARKETDATA_PG_TIMEOUT_MS", 300)
    second = side_engine._get()
    assert second is not first and first.disposed and len(built) == 2


def test_ten_threads_share_the_bot_pool_without_failing_open(side_db):
    def read(_):
        with side_engine.side_connection() as conn:
            return conn.execute(sa.text("select 1 from pg_sleep(0.05)")).scalar_one()

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(read, range(10)))
    assert results == [1] * 10
    assert side_engine._down_until == 0.0


def test_a_pool_wait_timeout_raises_without_the_down_back_off(side_db, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_BOT_SIZE", 1)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_BOT_OVERFLOW", 0)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_TIMEOUT_MS", 100)
    with side_engine.side_connection():
        started = time.monotonic()
        with pytest.raises(sa.exc.TimeoutError):
            with side_engine.side_connection():
                pass
        waited = time.monotonic() - started
    assert 0.08 <= waited < 0.8
    assert side_engine._down_until == 0.0
    with side_engine.side_connection() as conn:
        assert conn.execute(sa.text("select 1")).scalar_one() == 1
