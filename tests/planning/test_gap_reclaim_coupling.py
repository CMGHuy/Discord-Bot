"""From the v192 no-lift witness: GAP_RECLAIM_ATR > 0 is zeroed with an ERROR log
at load and reload while MARKET_ENTRY_NEXT_OPEN is off, and left alone when coupled."""
import logging

import pytest

from swingbot import config

KNOBS = ("MARKET_ENTRY_NEXT_OPEN", "GAP_RECLAIM_ATR")


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.fixture
def restore_config():
    """_apply_env() rewrites every FIELDS global; put them all back afterwards."""
    saved = {f.attr: getattr(config, f.attr) for f in config.FIELDS}
    yield
    for attr, value in saved.items():
        setattr(config, attr, value)


def test_gap_without_next_open_is_zeroed_at_load_with_an_error(monkeypatch, caplog, restore_config):
    monkeypatch.setenv("MARKET_ENTRY_NEXT_OPEN", "false")
    monkeypatch.setenv("GAP_RECLAIM_ATR", "0.25")
    with caplog.at_level(logging.ERROR, logger=config.log.name):
        changed = config._apply_env()
    assert config.GAP_RECLAIM_ATR == 0.0
    assert "GAP_RECLAIM_ATR" not in changed or changed["GAP_RECLAIM_ATR"][1] == 0.0
    assert any("MARKET_ENTRY_NEXT_OPEN" in rec.getMessage() for rec in caplog.records
               if rec.levelno == logging.ERROR)


def test_reload_turning_next_open_off_zeroes_a_live_gap(monkeypatch, restore_config):
    """A SIGHUP that switches MARKET_ENTRY_NEXT_OPEN off while GAP_RECLAIM_ATR stays
    0.25 in .env: the change log reports the zeroing, not a silent stale 0.25."""
    monkeypatch.setenv("MARKET_ENTRY_NEXT_OPEN", "true")
    monkeypatch.setenv("GAP_RECLAIM_ATR", "0.25")
    config._apply_env()
    monkeypatch.setenv("MARKET_ENTRY_NEXT_OPEN", "false")
    changed = config._apply_env()
    assert config.GAP_RECLAIM_ATR == 0.0
    assert changed["GAP_RECLAIM_ATR"] == (0.25, 0.0)
    assert changed["MARKET_ENTRY_NEXT_OPEN"] == (True, False)


def test_enforce_is_a_no_op_when_coupled(monkeypatch):
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", False)
    monkeypatch.setattr(config, "GAP_RECLAIM_ATR", 0.0)
    assert config.enforce_gap_reclaim_coupling() is False
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", True)
    monkeypatch.setattr(config, "GAP_RECLAIM_ATR", 0.5)
    assert config.enforce_gap_reclaim_coupling() is False
    assert config.GAP_RECLAIM_ATR == 0.5
    monkeypatch.setattr(config, "MARKET_ENTRY_NEXT_OPEN", False)
    assert config.enforce_gap_reclaim_coupling() is True
    assert config.GAP_RECLAIM_ATR == 0.0
