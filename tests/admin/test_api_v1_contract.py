"""NG3 — self-tests for the contract assertions in api_v1_contract.py.

A contract helper that cannot fail is worse than no helper: every endpoint
test built on it would pass regardless of what the endpoint returned. Each
assertion here is exercised in both directions — once on conforming data,
once on the specific violation it exists to catch.

The bool/int case is the subtle one and the reason `_matches` exists at all:
`isinstance(True, int)` is True in Python, so a naive numeric check would
accept a boolean where a price is expected. That is exactly the float-to-
something-else drift spec v11 Decision 6 names as its residual risk.
"""
import pytest

from tests.admin.api_v1_contract import (
    NULLABLE_NUMBER,
    NUMBER,
    assert_collection,
    assert_error,
    assert_shape,
)


# --- assert_shape --------------------------------------------------------

def test_shape_accepts_conforming_body():
    assert_shape({"id": "abc", "pnl": 1.5}, {"id": str, "pnl": NUMBER})


def test_shape_rejects_missing_key():
    with pytest.raises(AssertionError, match="missing key"):
        assert_shape({"id": "abc"}, {"id": str, "pnl": NUMBER})


def test_shape_rejects_undeclared_key():
    """An endpoint growing a field nobody declared is a contract change."""
    with pytest.raises(AssertionError, match="undeclared key"):
        assert_shape({"id": "abc", "surprise": 1}, {"id": str})


def test_shape_rejects_wrong_type():
    with pytest.raises(AssertionError, match="expected int \\| float"):
        assert_shape({"pnl": "1.5"}, {"pnl": NUMBER})


def test_shape_rejects_bool_where_number_expected():
    """isinstance(True, int) is True -- the check has to exclude bool itself,
    or a boolean silently satisfies a numeric field."""
    with pytest.raises(AssertionError):
        assert_shape({"pnl": True}, {"pnl": NUMBER})


def test_shape_accepts_bool_where_bool_expected():
    assert_shape({"ok": True}, {"ok": bool})


def test_shape_accepts_none_only_where_declared_nullable():
    assert_shape({"pnl": None}, {"pnl": NULLABLE_NUMBER})
    with pytest.raises(AssertionError):
        assert_shape({"pnl": None}, {"pnl": NUMBER})


def test_shape_rejects_non_object():
    with pytest.raises(AssertionError, match="expected an object"):
        assert_shape(["not", "an", "object"], {"id": str})


# --- assert_error --------------------------------------------------------

def test_error_accepts_spec_shaped_failure(client):
    assert_error(client.get("/api/v1/nope"), "not_found", 404)


@pytest.mark.parametrize("path, code, status, match", [
    pytest.param("/api/v1/nope", "not_found", 400, "expected HTTP 400", id="wrong_status"),
    pytest.param("/api/v1/nope", "invalid", 404, "expected error code", id="wrong_code"),
    pytest.param("/no-such-page", "not_found", 404, "must be JSON", id="html_error_page"),
])
def test_error_rejects(client, path, code, status, match):
    """Merged (v268) from test_error_rejects_wrong_status, test_error_rejects_wrong_code
    and test_error_rejects_html_error_page (the regression that matters most: a
    non-JSON body a fetch() caller cannot parse; the Jinja UI's 404s are exactly that)."""
    with pytest.raises(AssertionError, match=match):
        assert_error(client.get(path), code, status)


# --- assert_collection ---------------------------------------------------

_ITEM = {"id": str}


@pytest.mark.parametrize("total", [
    pytest.param(1, id="accepts_conforming_envelope"),
    pytest.param(137, id="allows_total_greater_than_page_length"),
])
def test_collection_accepts_or_allows(total):
    """Merged (v268) from test_collection_accepts_conforming_envelope and
    test_collection_allows_total_greater_than_page_length (the normal paged case:
    25 rows on screen out of 137)."""
    assert_collection(
        {"items": [{"id": "a"}], "total": total, "page": 1, "per_page": 25}, _ITEM
    )


@pytest.mark.parametrize("items, total, match", [
    pytest.param([{"id": "a"}, {"id": "b"}], 1, "count after filtering",
                 id="rejects_total_smaller_than_items"),
    pytest.param([{"id": "a"}, {"id": 2}], 2, r"items\[1\]", id="checks_every_item"),
])
def test_collection_rejects(items, total, match):
    """Merged (v268) from test_collection_rejects_total_smaller_than_items (catches
    `total=len(items)` being passed for a sliced page -- the mistake that silently
    turns a 137-row result into a 1-page one) and test_collection_checks_every_item."""
    with pytest.raises(AssertionError, match=match):
        assert_collection(
            {"items": items, "total": total, "page": 1, "per_page": 25}, _ITEM,
        )


def test_collection_rejects_missing_envelope_key():
    with pytest.raises(AssertionError, match="missing key"):
        assert_collection({"items": [], "total": 0, "page": 1}, _ITEM)


