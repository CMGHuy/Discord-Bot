"""v263 V263-9: a Requote per ticker, reusable across the early and end passes,
and the summed `rebuild` telemetry block."""
from swingbot.core.scanning import scan_run
from swingbot.core.scanning.requote import Requote, sum_stats
from tests.scanning.test_requote import NOW, Clock, Quotes, _item, _keep, on  # noqa: F401
from tests.scanning.test_scan_rebuild_wiring import _FakeRequote


def test_sum_stats_adds_key_wise_over_the_union():
    got = sum_stats([{"kept": 1, "dropped": 0, "misses": 0},
                     {"kept": 2, "misses": 1, "stale_refetches": 1, "stale_after": 0}])
    assert got == {"kept": 3, "dropped": 0, "misses": 1, "stale_refetches": 1, "stale_after": 0}
    assert list(got) == ["kept", "dropped", "misses", "stale_refetches", "stale_after"]


def test_sum_stats_of_nothing_is_empty_and_skips_non_numbers():
    assert sum_stats([]) == {}
    assert sum_stats(iter([{"kept": 1, "note": "x", "flag": True}])) == {"kept": 1}


def test_a_per_ticker_requote_fetches_only_its_ticker(on):
    item = _item("AAPL")
    quotes, seen = Quotes(), []
    rq = Requote([item], quote_fn=quotes, clock=Clock(), now_fn=lambda: NOW)
    assert list(rq.iter_fresh([item], rebuild=_keep(seen))) == [item]
    assert quotes.calls == [["AAPL"]]


def test_a_held_item_is_not_requoted_at_the_end_pass_while_fresh(on):
    item, clock, quotes, seen = _item("AAPL"), Clock(), Quotes(), []
    rq = Requote([item], quote_fn=quotes, clock=clock, now_fn=lambda: NOW)
    list(rq.iter_fresh([item], rebuild=_keep(seen)))         # early pass: held after this
    clock.t += 4.0                                           # under the 5 s limit
    assert list(rq.iter_fresh([item], rebuild=_keep(seen))) == [item]
    assert quotes.calls == [["AAPL"]]


def test_a_held_item_is_requoted_once_at_the_end_pass_when_stale(on):
    items = [_item("AAPL"), _item("AAPL", horizon="2w")]
    clock, quotes, seen = Clock(), Quotes(), []
    rq = Requote(items, quote_fn=quotes, clock=clock, now_fn=lambda: NOW)
    it = rq.iter_fresh(items, rebuild=_keep(seen))
    next(it)
    clock.t += 6.0
    next(it)                                                 # re-quoted once in the early pass
    clock.t += 120.0                                         # the scan ends two minutes later
    list(rq.iter_fresh(items, rebuild=_keep(seen)))
    assert quotes.calls == [["AAPL"], ["AAPL"], ["AAPL"]]    # once more at the end pass, not twice
    assert rq.stats()["kept"] == 4                           # rebuilds, both passes


def test_rebuild_stats_sums_a_list_and_keeps_the_single_shape():
    one = _FakeRequote()
    off = _FakeRequote()
    off.enabled = False
    assert scan_run._rebuild_stats(one) == {"rebuild": {"kept": 1, "dropped": 0, "misses": 0}}
    assert scan_run._rebuild_stats([one, _FakeRequote(), off]) == {
        "rebuild": {"kept": 2, "dropped": 0, "misses": 0}}
    assert scan_run._rebuild_stats([off]) == {}
    assert scan_run._rebuild_stats([]) == {}
