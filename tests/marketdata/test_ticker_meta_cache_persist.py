"""v268 V268-50: the persisted ticker-metadata file and the yfinance currency lookup, which only ran
incidentally (through unmocked admin/embed tests) before the consolidation isolated those tests."""
import json
import logging
from types import SimpleNamespace

import pytest

from swingbot.core.marketdata import data


def test_save_writes_both_caches_to_the_meta_file(tmp_path, monkeypatch):
    path = tmp_path / "ticker_meta_cache.json"
    monkeypatch.setattr(data, "_ticker_meta_cache_path", lambda: str(path))
    monkeypatch.setattr(data, "_currency_cache", {"ASML.AS": "EUR"})
    monkeypatch.setattr(data, "_company_name_cache", {"ASML.AS": "ASML Holding N.V."})
    data._save_ticker_meta_cache()
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "currency_symbols": {"ASML.AS": "EUR"}, "company_names": {"ASML.AS": "ASML Holding N.V."}}


def test_a_failed_save_is_swallowed_and_leaves_the_caches_alone(monkeypatch, caplog):
    monkeypatch.setattr(data, "_ticker_meta_cache_path", lambda: "unused")
    monkeypatch.setattr(data, "_company_name_cache", {"A": "Alpha"})
    monkeypatch.setattr(data, "atomic_write_json", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with caplog.at_level(logging.DEBUG):
        data._save_ticker_meta_cache()  # must not raise
    assert data._company_name_cache == {"A": "Alpha"}


@pytest.mark.parametrize("candidates, fast_infos, expected", [
    (["X"], [RuntimeError("yf down")], None),                                  # the only candidate fails
    (["X", "X.AS"], [RuntimeError("yf down"), {"currency": "eur"}], "EUR"),   # a failure moves on to the next
    (["X", "X.AS"], [{"currency": ""}, {"currency": "usd"}], "USD"),           # an empty code is skipped
    (["X"], [{}], None),                                                       # no currency at all
])
def test_currency_lookup_moves_past_failures_and_empty_codes(monkeypatch, candidates, fast_infos, expected):
    monkeypatch.setattr(data, "candidate_symbols", lambda t: list(candidates))
    queue = list(fast_infos)

    def fake_ticker(symbol):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(fast_info=item)
    monkeypatch.setattr(data.yf, "Ticker", fake_ticker)
    assert data._resolve_currency_code("X") == expected
