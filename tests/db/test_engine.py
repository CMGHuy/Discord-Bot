"""Engine construction is lazy, singleton-scoped, and validates its URL."""
import pytest

from swingbot import config
from swingbot.core.db import engine as dbengine

pytestmark = pytest.mark.real_engine


@pytest.fixture(autouse=True)
def _clean_engine():
    dbengine.reset_engine()
    yield
    dbengine.reset_engine()


@pytest.mark.parametrize("url, message", [
    pytest.param("", "DATABASE_URL", id="missing_url_fails_clearly"),
    pytest.param("postgresql://u:p@localhost/db", "postgresql\\+psycopg://",
                 id="url_must_select_the_installed_psycopg_driver"),
])
def test_bad_database_url_fails_clearly(monkeypatch, url, message):
    """Merged (v268) from test_missing_url_fails_clearly and
    test_url_must_select_the_installed_psycopg_driver."""
    monkeypatch.setattr(config, "DATABASE_URL", url)
    with pytest.raises(dbengine.DatabaseUnavailable, match=message):
        dbengine.get_engine()


def test_engine_is_a_singleton_and_reset_rebuilds_it(monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/db")
    first = dbengine.get_engine()
    assert dbengine.get_engine() is first
    dbengine.reset_engine()
    assert dbengine.get_engine() is not first


def test_database_fields_have_the_correct_safety_flags():
    fields = {field.key: field for field in config.FIELDS}
    assert fields["DATABASE_URL"].sensitive is True
    assert fields["DATABASE_URL"].hot_reloadable is False
    assert fields["POSTGRES_PASSWORD"].sensitive is True
    assert fields["POSTGRES_PASSWORD"].hot_reloadable is False


def test_transaction_reuses_an_existing_connection(db_conn):
    with dbengine.transaction(db_conn) as first:
        with dbengine.transaction(first) as second:
            assert second is first
