"""v262: MARKETDATA_ASYNC refuses shadow/on unless the shared layer is on,
so the shared Postgres budget really limits the async path (spec, Market-data loop)."""
import logging

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    async_mode.reset_warned()
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "off")
    yield
    async_mode.reset_warned()


@pytest.mark.parametrize("mode", ["off", "shadow", "on"])
def test_layer_on_passes_the_mode_through(monkeypatch, mode):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", mode)
    assert async_mode.effective_mode() == mode


@pytest.mark.parametrize("layer", ["off", "count"])
@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_layer_not_on_refuses_with_one_error(monkeypatch, caplog, layer, mode):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", mode)
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        assert async_mode.effective_mode() == "off"
        assert async_mode.effective_mode() == "off"
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert mode in errors[0].getMessage() and layer in errors[0].getMessage()


def test_off_with_layer_off_logs_nothing(monkeypatch, caplog):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        assert async_mode.effective_mode() == "off"
    assert caplog.records == []


def test_unknown_value_is_off(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "turbo")
    assert async_mode.effective_mode() == "off"


def test_a_fixed_then_broken_layer_logs_again(monkeypatch, caplog):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "on")
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "count")
        async_mode.effective_mode()
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
        assert async_mode.effective_mode() == "on"
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "count")
        assert async_mode.effective_mode() == "off"
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 2


def test_mode_is_read_at_call_time(monkeypatch):
    assert async_mode.effective_mode() == "off"
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "shadow")     # what a SIGHUP reload does
    assert async_mode.effective_mode() == "shadow"
