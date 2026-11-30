"""v250 V250-6 (spec § A4, § B6): concurrent identical analytics requests share one build;
a failure reaches every waiter and is never cached; at most MAX_COLD_BUILDS builds run;
a request that cannot start or finish waiting within WAIT_S gets 503 busy + Retry-After."""
import threading
import time

import pytest

URL = "/api/v1/analytics/variance-band"


@pytest.fixture
def sf():
    from swingbot.admin.api_v1 import single_flight
    single_flight.reset()
    yield single_flight
    single_flight.reset()


def _until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition never held"
        time.sleep(0.01)


def _waiters(sf) -> int:
    return sum(flight.waiters for flight in list(sf._inflight.values()))


def _in_thread(fn, out, name):
    def target():
        try:
            out[name] = fn()
        except BaseException as exc:   # the test inspects it
            out[name] = exc
    thread = threading.Thread(target=target)
    thread.start()
    return thread


def _blocking(calls, entered, release, value=None, error=None):
    def compute():
        calls.append(1)
        entered.set()
        assert release.wait(5)
        if error is not None:
            raise error
        return value
    return compute


def test_concurrent_callers_share_one_build_and_get_copies(sf):
    calls, entered, release, out = [], threading.Event(), threading.Event(), {}
    compute = _blocking(calls, entered, release, value={"rows": [1, 2]})
    leader = _in_thread(lambda: sf.run("k", compute), out, "a")
    assert entered.wait(5)
    waiter = _in_thread(lambda: sf.run("k", compute), out, "b")
    _until(lambda: _waiters(sf) == 1)
    release.set()
    leader.join(5), waiter.join(5)
    assert calls == [1]
    assert out["a"] == out["b"] == {"rows": [1, 2]}
    assert out["a"] is not out["b"]
    assert sf._inflight == {}


def test_a_failure_reaches_every_waiter_and_is_never_cached(sf):
    calls, entered, release, out = [], threading.Event(), threading.Event(), {}
    compute = _blocking(calls, entered, release, error=RuntimeError("boom"))
    leader = _in_thread(lambda: sf.run("k", compute), out, "a")
    assert entered.wait(5)
    waiter = _in_thread(lambda: sf.run("k", compute), out, "b")
    _until(lambda: _waiters(sf) == 1)
    release.set()
    leader.join(5), waiter.join(5)
    assert isinstance(out["a"], RuntimeError) and isinstance(out["b"], RuntimeError)
    assert calls == [1]
    assert sf.run("k", lambda: 7) == 7


def test_different_keys_build_side_by_side(sf):
    entered = [threading.Event(), threading.Event()]
    release, out = threading.Event(), {}
    threads = [_in_thread(lambda i=i: sf.run(f"k{i}", _blocking([], entered[i], release, value=i)),
                          out, i) for i in range(2)]
    assert entered[0].wait(5) and entered[1].wait(5)
    release.set()
    for thread in threads:
        thread.join(5)
    assert out == {0: 0, 1: 1}


def test_a_third_cold_build_waits_for_a_slot_then_is_busy(sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.2)
    entered = [threading.Event() for _ in range(sf.MAX_COLD_BUILDS)]
    release, out = threading.Event(), {}
    threads = [_in_thread(lambda i=i: sf.run(f"k{i}", _blocking([], entered[i], release, value=i)),
                          out, i) for i in range(sf.MAX_COLD_BUILDS)]
    assert all(event.wait(5) for event in entered)
    with pytest.raises(sf.Busy) as caught:
        sf.run("k-third", lambda: "never")
    release.set()
    for thread in threads:
        thread.join(5)
    assert caught.value.status == 503 and caught.value.code == "busy"
    assert caught.value.headers == {"Retry-After": "5"}
    assert sf.run("k-third", lambda: "now") == "now"


def test_a_waiter_gives_up_after_wait_s(sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.1)
    entered, release, out = threading.Event(), threading.Event(), {}
    leader = _in_thread(lambda: sf.run("k", _blocking([], entered, release, value=1)), out, "a")
    assert entered.wait(5)
    with pytest.raises(sf.Busy):
        sf.run("k", lambda: 2)
    release.set()
    leader.join(5)
    assert out["a"] == 1


def test_request_key_is_endpoint_sorted_query_and_principal(admin_app, sf):
    def key(url):
        with admin_app.test_request_context(url):
            return sf.request_key()
    a = key("/api/v1/analytics/by-dimension?dim=strategy&from=2026-01-01")
    b = key("/api/v1/analytics/by-dimension?from=2026-01-01&dim=strategy")
    c = key("/api/v1/analytics/by-dimension?dim=horizon")
    assert a == b != c
    assert a.startswith("api_v1.analytics_by_dimension?") and "#" in a


def test_every_analytics_get_and_cancel_precision_is_single_flight(admin_app, sf):
    from tests.admin_perf.test_read_scope_routes import ANALYTICS_GETS, _WRITES, _api_rules
    marked = {rule.endpoint for rule, view in _api_rules()
              if getattr(view, sf.SINGLE_FLIGHT_ATTR, False)}
    assert marked == ANALYTICS_GETS | {"api_v1.cancel_precision"}
    for rule, _view in _api_rules():
        if rule.endpoint in marked:
            assert not (rule.methods & _WRITES), (rule.rule, rule.methods)


def _login(client):
    from swingbot.admin import app as admin_module
    response = client.post("/api/v1/session", json={"username": admin_module.ADMIN_USERNAME,
                                                   "password": admin_module.ADMIN_PASSWORD})
    assert response.status_code == 200
    return client


def test_two_concurrent_requests_build_once_and_answer_the_same_bytes(admin_app, logged_in,
                                                                      sf, monkeypatch):
    from swingbot.admin.api_v1 import analytics
    calls, entered, release, out = [], threading.Event(), threading.Event(), {}
    monkeypatch.setattr(analytics, "_closed_book", _blocking(calls, entered, release, value=[]))
    other = _login(admin_app.test_client())
    first = _in_thread(lambda: logged_in.get(URL), out, "a")
    assert entered.wait(5)
    second = _in_thread(lambda: other.get(URL), out, "b")
    _until(lambda: _waiters(sf) == 1)
    release.set()
    first.join(5), second.join(5)
    assert calls == [1]
    assert out["a"].status_code == out["b"].status_code == 200
    assert out["a"].get_data() == out["b"].get_data()
    assert out["b"].get_json()["status"] == "insufficient"


def test_no_free_build_slot_answers_503_with_retry_after(logged_in, sf, monkeypatch):
    monkeypatch.setattr(sf, "WAIT_S", 0.05)
    slots = sf._slots
    for _ in range(sf.MAX_COLD_BUILDS):
        assert slots.acquire(timeout=1)
    try:
        response = logged_in.get(URL)
    finally:
        for _ in range(sf.MAX_COLD_BUILDS):
            slots.release()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert response.get_json()["error"]["code"] == "busy"
