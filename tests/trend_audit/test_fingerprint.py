"""v270 V270-15 fix: the code fingerprint stamped on checkpointed raw labels."""
from __future__ import annotations

from swingbot.core.backtesting.trend_audit import fingerprint as fp
from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import states


def test_code_fingerprint_is_stable_and_order_free():
    one = fp.code_fingerprint([gd, states])
    assert one == fp.code_fingerprint([states, gd])
    assert len(one) == 64 and int(one, 16) >= 0


def test_code_fingerprint_changes_with_the_module_set():
    assert fp.code_fingerprint([gd]) != fp.code_fingerprint([gd, states])


def test_code_fingerprint_changes_with_the_source(monkeypatch):
    before = fp.code_fingerprint([states])
    monkeypatch.setattr(fp, "_source", lambda module: "UNKNOWN = 'changed'\n")
    assert fp.code_fingerprint([states]) != before


def test_code_fingerprint_reads_the_module_source():
    assert "UNKNOWN =" in fp._source(states)
