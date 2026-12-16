"""v275: CreditRepository -- the Credit page's profile and CV rows (spec v274 B4, B7)."""
import hashlib
from datetime import datetime

import pytest
import sqlalchemy as sa

from swingbot.core.db import schema
from swingbot.core.db.repositories import credit
from swingbot.core.db.repositories.base import Repository

PDF = b"%PDF-1.4\n% v275 test CV\n%%EOF\n"
OTHER_PDF = b"%PDF-1.7\n% replaced\n%%EOF\n"
LINKS = [{"label": "GitHub", "url": "https://github.com/example"},
         {"label": "LinkedIn", "url": "https://www.linkedin.com/in/example"}]
FULL = {"name": "Ada Example", "headline": "Engineer", "location": "Berlin",
        "bio": "Line one\nLine two", "email": "ada@example.com", "phone": "+49 30 1234",
        "links": LINKS}


def _rows(conn, table: sa.Table) -> int:
    return conn.execute(sa.select(sa.func.count()).select_from(table)).scalar_one()


def _statements(conn) -> list[str]:
    seen: list[str] = []
    sa.event.listen(conn, "before_cursor_execute", lambda *a: seen.append(a[2]))
    return seen


def test_contract_names():
    assert credit.CREDIT_ROW_ID == 1
    assert credit.PROFILE_FIELDS == ("name", "headline", "location", "bio", "email",
                                     "phone", "links")
    assert issubclass(credit.CreditRepository, Repository)
    assert credit.credit_repo() is credit.credit_repo()


def test_empty_tables_read_as_not_filled_in(db_conn):
    repo = credit.CreditRepository()
    profile = repo.get_profile(conn=db_conn)
    assert profile == {"name": None, "headline": None, "location": None, "bio": None,
                       "email": None, "phone": None, "links": [], "updated_at": None}
    assert repo.get_cv_meta(conn=db_conn) is None
    assert repo.get_cv(conn=db_conn) is None


def test_save_profile_round_trips_every_field_and_links(db_conn):
    repo = credit.CreditRepository()
    saved = repo.save_profile(FULL, conn=db_conn)
    assert {k: saved[k] for k in credit.PROFILE_FIELDS} == FULL
    assert isinstance(saved["updated_at"], datetime) and saved["updated_at"].tzinfo is not None
    assert repo.get_profile(conn=db_conn) == saved


def test_saving_twice_keeps_one_row_and_the_second_save_replaces_the_whole_profile(db_conn):
    repo = credit.CreditRepository()
    first = repo.save_profile(FULL, conn=db_conn)
    second = repo.save_profile({"name": "Ada", "links": []}, conn=db_conn)
    assert _rows(db_conn, schema.credit_profile) == 1
    assert second["name"] == "Ada" and second["links"] == []
    assert second["bio"] is None and second["email"] is None      # a missing field is unset
    assert second["updated_at"] > first["updated_at"]
    row = db_conn.execute(sa.select(schema.credit_profile.c.id)).scalar_one()
    assert row == credit.CREDIT_ROW_ID


def test_save_profile_refuses_an_unknown_key_and_writes_nothing(db_conn):
    repo = credit.CreditRepository()
    with pytest.raises(ValueError, match="avatar"):
        repo.save_profile({**FULL, "avatar": "x"}, conn=db_conn)
    assert _rows(db_conn, schema.credit_profile) == 0


def test_put_cv_stores_bytes_size_and_hash(db_conn):
    repo = credit.CreditRepository()
    meta = repo.put_cv(PDF, conn=db_conn)
    assert meta["size_bytes"] == len(PDF)
    assert meta["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert isinstance(meta["uploaded_at"], datetime) and meta["uploaded_at"].tzinfo is not None
    assert set(meta) == {"size_bytes", "sha256", "uploaded_at"}
    assert repo.get_cv_meta(conn=db_conn) == meta
    content = repo.get_cv(conn=db_conn)
    assert type(content) is bytes and content == PDF


def test_replacing_the_cv_keeps_one_row_and_updates_hash_and_time(db_conn):
    repo = credit.CreditRepository()
    first = repo.put_cv(PDF, conn=db_conn)
    second = repo.put_cv(OTHER_PDF, conn=db_conn)
    assert _rows(db_conn, schema.credit_cv) == 1
    assert second["sha256"] == hashlib.sha256(OTHER_PDF).hexdigest() != first["sha256"]
    assert second["uploaded_at"] > first["uploaded_at"]
    assert repo.get_cv(conn=db_conn) == OTHER_PDF


def test_put_cv_refuses_empty_content(db_conn):
    repo = credit.CreditRepository()
    with pytest.raises(ValueError):
        repo.put_cv(b"", conn=db_conn)
    assert repo.get_cv_meta(conn=db_conn) is None


def test_cv_meta_never_selects_the_bytes(db_conn):
    """A 304 is answered from the meta read: the PDF must not cross the wire for it."""
    repo = credit.CreditRepository()
    repo.put_cv(PDF, conn=db_conn)
    seen = _statements(db_conn)
    repo.get_cv_meta(conn=db_conn)
    assert len(seen) == 1 and "content" not in seen[0].split("FROM")[0]


def test_profile_and_cv_are_independent(db_conn):
    repo = credit.CreditRepository()
    repo.put_cv(PDF, conn=db_conn)
    assert repo.get_profile(conn=db_conn)["updated_at"] is None
    repo.save_profile(FULL, conn=db_conn)
    assert repo.get_cv(conn=db_conn) == PDF


def test_without_a_connection_each_call_commits_its_own_transaction(store_db):
    repo = credit.CreditRepository()
    repo.save_profile({"name": "Ada"})
    meta = repo.put_cv(PDF)
    assert repo.get_profile()["name"] == "Ada"
    assert repo.get_cv_meta() == meta and repo.get_cv() == PDF
