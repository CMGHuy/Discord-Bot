# v276 — Java 25 + Kafka alert dispatcher, part 5b: results, tick wiring

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Part 5's last task. Ledger row V276-18 split three ways at the 20 KB cap, and the third task would have pushed `_5-results.md` past the 1500-line file cap, so it sits here. It follows V276-18b directly. The conventions in part 5's header apply: unit tests with fakes in suite `discord`, `asyncio.run`, `ops.<name>` swallowed-error tags, `python scripts/dev/testrun.py file <test>` per task, no full suite, and commits made by the controller.

# Phase 5 — Results (continued)

### Task V276-18c: The delivery tick runs the consumer and claims by its health

**Model:** sonnet — wiring an existing health signal into the claim, pinned by fakes; no new state.

Third of three tasks for ledger row V276-18 (split at the 20 KB cap).

**Files:**
- Modify: `swingbot/commands/scanning/lifecycle_delivery.py` (imports; `_claim`; new `_ensure_results_consumer`, `_results_healthy`, `_results_label`; `deliver_lifecycle_tick`)
- Modify: every test fake `claim_one(self, owner, *, now)` that `git grep` finds under `tests/` (at least `tests/commands/test_lifecycle_delivery.py`, `tests/commands/test_alert_delivery.py`, `tests/commands/test_lifecycle_delivery_modes.py`; v273's `tests/commands/test_lifecycle_rehold.py` if its fake has that signature)
- Modify: `tests/commands/test_kafka_results_consumer.py` (append the wiring tests)

**Interfaces:**
- Consumes: `kafka_results.ensure_running(bot)`, `consumer_running()`, `consumer_health()`, `ConsumerHealth` (V276-18/V276-18b); `NotifyQueueRepository.claim_one(owner, *, now, results_healthy: bool = True)` (V276-6); `lifecycle_delivery._mode()` and the tick's summary line (V276-15b).
- Produces: `_claim(repo, owner, clock, results_healthy: bool = True)` passes `results_healthy=` to `claim_one` on every claim. The summary log line ends `mode=%s results=%s`, where `results` is `off`, `ok` or `unhealthy` (index Handoff decision 5: consumer health is printed in the tick's log line). Private `_results_healthy(bot, mode) -> bool`, `_results_label(mode, healthy) -> str`, `_ensure_results_consumer(bot) -> None`.

**Decisions this task pins:**
- **Outside `python` mode** (`shadow` and `java`) the tick calls `kafka_results.ensure_running(bot)` once per tick. The tick is the supervisor (V276-18b). `shadow` needs the consumer as well: its shadow results go to the parity log. An exception there is swallowed as `ops.lifecycle_results_consumer` at ERROR (`lifecycle delivery cause=results_consumer_start_failed`), and the tick goes on. Every claim of the tick then uses `consumer_health().healthy`, read once per tick.
- **In `python` mode** the tick never starts the consumer. If one is still running (the mode was flipped from `java`), its health still governs the claim, so a result already in the topic is applied before any held row is reclaimed (Review Focus, mode flipped with rows in flight). With no consumer running, the claim is `results_healthy=True`, today's statement. A held row is then reclaimed once its `lease_until` passes, and it posts with its nonces (V276-15b) and, past `ALERT_HELD_MAX_S`, the banner (V276-16).
- `_results_label(mode, healthy)` is `"off"` for `python` mode with no consumer running, else `"ok"` or `"unhealthy"`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/commands/test_kafka_results_consumer.py`:

```python
import logging
from datetime import datetime, timezone

from swingbot.commands.scanning import lifecycle_delivery as delivery


class ClaimRepo:
    def __init__(self):
        self.claims = []

    def prune_delivered(self, *, now, publish_since=None):
        return 0

    def claim_one(self, owner, *, now, results_healthy=True):
        self.claims.append(results_healthy)
        return None


@pytest.fixture
def wiring(monkeypatch):
    state = SimpleNamespace(ensured=[], running=False,
                            health=results.ConsumerHealth(True, 1.0, 0))
    monkeypatch.setattr(results, "ensure_running", lambda bot: state.ensured.append(bot))
    monkeypatch.setattr(results, "consumer_running", lambda: state.running)
    monkeypatch.setattr(results, "consumer_health", lambda now=None: state.health)
    return state


def _tick(monkeypatch, mode):
    monkeypatch.setattr(config, "ALERT_DELIVERY", mode)
    repo = ClaimRepo()
    asyncio.run(delivery.deliver_lifecycle_tick(
        "BOT", repo=repo, now=lambda: datetime(2026, 12, 16, 15, tzinfo=timezone.utc)))
    return repo.claims


@pytest.mark.parametrize("mode", ["java", "shadow"])
def test_outside_python_the_tick_supervises_and_claims_by_health(wiring, monkeypatch, caplog,
                                                                 mode):
    caplog.set_level(logging.INFO)
    wiring.health = results.ConsumerHealth(False, 40.0, 3)
    assert _tick(monkeypatch, mode) == [False]
    assert wiring.ensured == ["BOT"]
    assert f"mode={mode} results=unhealthy" in caplog.text


def test_a_healthy_consumer_lets_held_rows_wait_for_their_lease_only(wiring, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    assert _tick(monkeypatch, "java") == [True]
    assert "mode=java results=ok" in caplog.text


def test_python_mode_without_a_consumer_claims_as_today(wiring, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    wiring.health = results.ConsumerHealth(False, None, None)
    assert _tick(monkeypatch, "python") == [True]
    assert wiring.ensured == [] and "mode=python results=off" in caplog.text


def test_python_mode_after_a_flip_still_waits_for_a_lagging_consumer(wiring, monkeypatch):
    wiring.running, wiring.health = True, results.ConsumerHealth(False, 2.0, 1)
    assert _tick(monkeypatch, "python") == [False]
    assert wiring.ensured == []


def test_a_failing_supervisor_never_stops_the_tick(wiring, monkeypatch, caplog):
    def broken(bot):
        raise RuntimeError("no librdkafka")

    monkeypatch.setattr(results, "ensure_running", broken)
    assert _tick(monkeypatch, "java") == [True]
    assert "results_consumer_start_failed" in caplog.text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_consumer.py`
Expected: FAIL — the claims are `[True]` where `[False]` is expected, `wiring.ensured == []`, and the log lacks `results=`.

- [ ] **Step 3: Implement in `swingbot/commands/scanning/lifecycle_delivery.py`**

Imports: `from . import kafka_relay, kafka_results, prepared_posts`. `kafka_results` imports `lifecycle_delivery` only inside its functions (V276-17), so there is no cycle.

```python
def _claim(repo, owner, clock, results_healthy: bool = True):
    try:
        return repo.claim_one(owner, now=clock(), results_healthy=results_healthy)
    except Exception as exc:
        swallowed(log, "ops.lifecycle_claim", exc, "lifecycle delivery cause=claim_storage_failed",
                  level=logging.ERROR)
        return None


def _ensure_results_consumer(bot) -> None:
    try:
        kafka_results.ensure_running(bot)
    except Exception as exc:
        swallowed(log, "ops.lifecycle_results_consumer", exc,
                  "lifecycle delivery cause=results_consumer_start_failed", level=logging.ERROR)


def _results_healthy(bot, mode: str) -> bool:
    """v276 fencing rule 4: outside python mode the tick keeps the result consumer
    running; a held row is claimed only while that consumer is healthy. In python
    mode with no consumer running, nothing is held back (today's claim)."""
    if mode != "python":
        _ensure_results_consumer(bot)
    elif not kafka_results.consumer_running():
        return True
    return kafka_results.consumer_health().healthy


def _results_label(mode: str, healthy: bool) -> str:
    if mode == "python" and not kafka_results.consumer_running():
        return "off"
    return "ok" if healthy else "unhealthy"
```

In `deliver_lifecycle_tick`: after `mode = _mode()`, add `healthy = _results_healthy(bot, mode)`. The loop's claim becomes `_claim(queue, owner, clock, healthy)`. The `finally` log line gains ` results=%s` after `mode=%s`, with `_results_label(mode, healthy)` as the last argument. The rest of the line is unchanged, so V276-15b's substring assertion (`"reheld=0 handed_off=1 deferred=0 mode=java"`) still matches. Confirm the tag is new: `git grep -n "ops.lifecycle_results_consumer"` shows only this line.

- [ ] **Step 4: Let every test fake accept the new keyword**

```bash
git grep -l "def claim_one(self, owner, \*, now):" -- tests | xargs -r sed -i 's/def claim_one(self, owner, \*, now):/def claim_one(self, owner, *, now, results_healthy=True):/'
git grep -n "def claim_one" -- tests
```

Expected: every listed fake takes `results_healthy=True` or `**_` (V276-8's `CaptureRepo`).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_consumer.py`
Expected: PASS (28 passed, 1 skipped: V276-18/18b's 22, this task's 6, and the skipped `kafka` test).

Run, one at a time: `python scripts/dev/testrun.py file` on `tests/commands/test_lifecycle_delivery.py`, `tests/commands/test_alert_delivery.py`, `tests/commands/test_lifecycle_rehold.py`, `tests/commands/test_lifecycle_delivery_modes.py`, `tests/commands/test_lifecycle_delivery_held.py` and `tests/commands/test_delivery_characterisation.py`.
Expected: PASS each. The golden is unchanged, because `python` mode with no consumer claims as before.

Run (after `/replicate-prod-db`; it reaches Postgres): `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_integration.py`
Expected: PASS (the real `claim_one` takes `results_healthy` since V276-6).

Run: `python scripts/dev/complexity_gate.py`
Expected: nothing reported for `lifecycle_delivery.py` (`deliver_lifecycle_tick` gains no branch: the health logic lives in the helpers).

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/lifecycle_delivery.py tests/commands/test_kafka_results_consumer.py tests/commands/test_lifecycle_delivery.py tests/commands/test_alert_delivery.py tests/commands/test_lifecycle_delivery_modes.py tests/commands/test_lifecycle_rehold.py
git commit -m "feat(v276): the delivery tick supervises the results consumer and claims held rows by its health"
```

