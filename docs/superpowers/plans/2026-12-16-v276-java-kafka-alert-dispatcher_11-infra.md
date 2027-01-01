# v276 — Java 25 + Kafka alert dispatcher, part 11: compose, CI, deploy, rollback

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-39..V276-42 (V276-42b is in part file `_11b-rollback.md`, for the 1500-line cap). V276-39 adds the three compose services behind the `dispatcher` profile, and V276-39b the checked-in topic script. V276-40 adds the CI job that tests, builds and pushes the dispatcher image, the monthly rebuild and the third retained GHCR package. V276-41 teaches `deploy.sh` to pull, pin, start and verify that image. V276-42 builds the hand-off drain and the dispatcher shell functions, and V276-42b makes both rollback scripts drain before they stop anything.

**Contracts from other parts these tasks consume:**
- V276-1: `.env` keys `ALERT_DELIVERY` (`python`/`shadow`/`java`), `PLAN_EVENTS_PUBLISH` (`off`/`on`), `ALERT_SIGNING_SECRET`, `ALERT_SIGNING_SECRET_PREVIOUS`, `ALERT_SHADOW_DISCORD_TOKEN`, `ALERT_SHADOW_CHANNEL_ID`, `ALERT_HANDOFF_DEADLINE_S` (default `20`), `KAFKA_BOOTSTRAP` (default `kafka:9092`). All are hot-reloaded through SIGHUP except `ALERT_SHADOW_DISCORD_TOKEN`.
- V276-6: `NotifyQueueRepository.handoff_status(self, *, now, conn=None) -> dict` with keys `handed_off`, `in_flight`, `held` (ints) and `oldest_due_s` (float or None), counting undelivered rows only. `handed_off` counts the undelivered rows whose payload has `handed_off_at`. Payload key constants `HANDED_OFF_AT = "handed_off_at"` and `HELD_UNTIL = "held_until"`.
- V276-30 / V276-35: the dispatcher reads `DISCORD_TOKEN`, `ALERT_SHADOW_DISCORD_TOKEN`, `ALERT_SIGNING_SECRET`, `ALERT_SIGNING_SECRET_PREVIOUS` and `KAFKA_BOOTSTRAP`. `/actuator/health` is DOWN (503) when `ALERT_SIGNING_SECRET` is empty. A Discord outage reports UNKNOWN (200).
- V276-36: `docker build -f services/alert-dispatcher/Dockerfile -t <tag> .` from the repo root. `ENTRYPOINT ["/app/entrypoint.sh"]` with `run|train|healthcheck`, the JFR ring at `/app/logs/alert-dispatcher.jfr`, the image running as root. `smoke-test.sh <image>` honours `MVN` (V276-36b). V276-37: `ReplayDlq replay-shadow` reads `ALERT_SHADOW_CHANNEL_ID` and `ALERT_HANDOFF_DEADLINE_S` from the container environment.
- Part 8 (Handoff): the ITs pin `apache/kafka:4.1.1`. The DLQ topic needs `max.message.bytes=2097152`, like `alerts.v1`.

**Decisions this part pins (check in review):**
- **The dispatcher gets an explicit `environment:` list, not `env_file: .env`.** The Java service holds no database connection (Global Constraints), so it never receives `DATABASE_URL`, `POSTGRES_PASSWORD` or the admin credentials. `KAFKA_BOOTSTRAP` is fixed to `kafka:9092` inside the compose network, so a developer's `.env` value `localhost:29092` for the host-side bot never reaches the container.
- **Limit-only memory.** `kafka` (512m) and `alert-dispatcher` (320m) carry `mem_limit` with no `mem_reservation`, because the spec gives none. `tests/db/test_compose.py` gains a `CAP_ONLY` table beside `MEMORY`.
- **The broker's data path is `/var/lib/kafka/data`.** The `apache/kafka` image creates it writable for `appuser`, so the named volume `kafkadata` inherits that ownership on first mount. V276-39b Step 4 checks this on the real image.
- **`deploy.sh` refuses early (exit 1, nothing stopped) when the `dispatcher` profile is on and `ALERT_SIGNING_SECRET` is empty.** Without the secret the health wait fails only after bot, admin and refresher have been restarted. Rollout step 1 (V276-48) sets the secret in the same change that adds the profile.
- **The drain runs inside the bot container from a script piped on stdin** (`docker compose exec -T bot python - …`). The host has no Postgres client, and the running image may predate the script. An image without `handoff_status` has nothing to drain, so the script returns 0.
- **The drain refuses when the bot is not running.** It returns 3, because no row can drain. `DISPATCHER_DRAIN=skip` lets the partner proceed anyway, after reading the queue themselves.

Every task verifies with `python scripts/dev/testrun.py file <test>`. No task runs the full suite. The controller commits, and each commit step names only the files and the message.

# Phase 11 — Infra: compose, CI, deploy, rollback

### Task V276-39: Compose: `kafka`, `kafka-init`, `alert-dispatcher`, profile, `oom_score_adj`

> Changed 2027-01-01 (partner): `db`'s `oom_score_adj: -500` and its test are out of this task. They are rollout step 1a in `DEPLOY_HETZNER.md`.

**Model:** sonnet — compose services with every value pinned by the spec and the tests below.

First half of ledger row V276-39 (split at the 20 KB cap): the compose services. V276-39b adds `kafka_init_topics.sh`, which `kafka-init` mounts, and the live check of the broker image.

**Files:**
- Modify: `docker-compose.yml` (three services after `cloudflared`, `oom_score_adj: -500` on `db`, volume `kafkadata`)
- Modify: `tests/db/test_compose.py`

**Interfaces:**
- Consumes: V276-36's image layout and `entrypoint.sh healthcheck`; V276-1's `.env` keys (header).
- Produces (ledger, final):
  - Services `kafka` (`container_name: swing-kafka`), `kafka-init` (`swing-kafka-init`) and `alert-dispatcher` (`swing-alert-dispatcher`), each with `profiles: ["dispatcher"]`. The dispatcher's image is `${ALERT_DISPATCHER_IMAGE:-swing-alert-dispatcher:local}`. Volume `kafkadata`.
  - `kafka-init` runs `bash /scripts/kafka_init_topics.sh`, bind-mounted read-only from `./scripts/ops/kafka_init_topics.sh` (created by V276-39b).

- [ ] **Step 1: Write the failing compose tests**

Append to `tests/db/test_compose.py`, and replace its `test_every_memory_limit_covers_its_reservation` and the `test_helper_services_carry_no_memory_keys` parametrisation as shown:

```python
DISPATCHER_SERVICES = ("kafka", "kafka-init", "alert-dispatcher")
# v276: limit-only caps (spec Kafka broker; Global Constraints, Java footprint).
CAP_ONLY = {"kafka": "512m", "alert-dispatcher": "320m"}
SERVICES_DIR = COMPOSE.parent / "services" / "alert-dispatcher"


def test_every_memory_limit_covers_its_reservation(compose):
    # Per service only: the limits sum past physical RAM by design.
    capped = {name for name, service in compose["services"].items() if "mem_limit" in service}
    assert capped == set(MEMORY) | set(CAP_ONLY), capped
    for name in MEMORY:
        service = compose["services"][name]
        assert _size_bytes(service["mem_limit"]) >= _size_bytes(service["mem_reservation"]), name


@pytest.mark.parametrize("service,limit", sorted(CAP_ONLY.items()))
def test_the_new_services_are_capped_without_a_reservation(compose, service, limit):
    spec = compose["services"][service]
    assert str(spec["mem_limit"]) == limit and "mem_reservation" not in spec
    assert spec["oom_score_adj"] == 300   # killed before Postgres under memory pressure


@pytest.mark.parametrize("service", ["db-test", "cloudflared", "kafka-init"])
def test_helper_services_carry_no_memory_keys(compose, service):
    spec = compose["services"][service]
    assert "mem_limit" not in spec and "mem_reservation" not in spec


def test_postgres_is_the_last_thing_the_kernel_kills(compose):
    assert compose["services"]["db"]["oom_score_adj"] == -500


@pytest.mark.parametrize("service", DISPATCHER_SERVICES)
def test_the_dispatcher_stack_sits_behind_its_profile_and_publishes_nothing(compose, service):
    spec = compose["services"][service]
    assert spec["profiles"] == ["dispatcher"]
    assert "ports" not in spec   # internal network only; the host port lives in an untracked override


def test_the_broker_is_slim_single_node_kraft(compose):
    kafka = compose["services"]["kafka"]
    assert kafka["image"] == "apache/kafka:4.1.1"
    assert kafka["container_name"] == "swing-kafka" and kafka["cpus"] == "0.5"
    env = {key: str(value) for key, value in kafka["environment"].items()}
    assert env["KAFKA_HEAP_OPTS"] == "-Xmx256m -Xms256m"
    assert env["KAFKA_JVM_PERFORMANCE_OPTS"] == "-XX:+UseSerialGC -XX:MaxDirectMemorySize=64m"
    assert env["KAFKA_NUM_NETWORK_THREADS"] == "1" and env["KAFKA_NUM_IO_THREADS"] == "2"
    assert env["KAFKA_LOG_SEGMENT_BYTES"] == "67108864"
    assert env["KAFKA_AUTO_CREATE_TOPICS_ENABLE"] == "false"
    assert env["KAFKA_PROCESS_ROLES"] == "broker,controller"
    assert env["KAFKA_LOG_DIRS"] == "/var/lib/kafka/data"
    assert "kafkadata:/var/lib/kafka/data" in kafka["volumes"]
    assert "kafkadata" in compose["volumes"]


def test_the_broker_advertises_the_internal_and_the_host_listener(compose):
    env = compose["services"]["kafka"]["environment"]
    advertised = env["KAFKA_ADVERTISED_LISTENERS"].split(",")
    assert "INTERNAL://kafka:9092" in advertised     # the KAFKA_BOOTSTRAP default
    assert "HOST://localhost:29092" in advertised     # KAFKA_TEST_BOOTSTRAP, published by an override
    assert env["KAFKA_INTER_BROKER_LISTENER_NAME"] == "INTERNAL"


def test_kafka_init_runs_the_checked_in_script_once_the_broker_is_healthy(compose):
    init = compose["services"]["kafka-init"]
    assert init["image"] == compose["services"]["kafka"]["image"]
    assert init["entrypoint"] == ["bash", "/scripts/kafka_init_topics.sh"]
    assert "./scripts/ops/kafka_init_topics.sh:/scripts/kafka_init_topics.sh:ro" in init["volumes"]
    assert init["depends_on"] == {"kafka": {"condition": "service_healthy"}}
    assert init["restart"] == "no"
    assert init["environment"]["KAFKA_BOOTSTRAP"] == "kafka:9092"


def test_the_dispatcher_runs_its_own_image_with_only_the_keys_it_reads(compose):
    svc = compose["services"]["alert-dispatcher"]
    assert svc["image"] == "${ALERT_DISPATCHER_IMAGE:-swing-alert-dispatcher:local}"
    assert svc["build"] == {"context": ".", "dockerfile": "services/alert-dispatcher/Dockerfile"}
    assert svc["mem_limit"] == "320m" and svc["cpus"] == "0.25"
    assert svc["healthcheck"]["test"] == ["CMD", "/app/entrypoint.sh", "healthcheck"]
    assert svc["depends_on"] == {"kafka-init": {"condition": "service_completed_successfully"}}
    assert "env_file" not in svc   # no DATABASE_URL, no admin credentials
    assert set(svc["environment"]) == {
        "KAFKA_BOOTSTRAP", "DISCORD_TOKEN", "ALERT_SHADOW_DISCORD_TOKEN", "ALERT_SIGNING_SECRET",
        "ALERT_SIGNING_SECRET_PREVIOUS", "ALERT_SHADOW_CHANNEL_ID", "ALERT_HANDOFF_DEADLINE_S"}
    assert svc["environment"]["KAFKA_BOOTSTRAP"] == "kafka:9092"
    assert "./logs:/app/logs" in svc["volumes"]   # the JFR ring survives the container


def test_no_new_variable_is_required(compose):
    # compose-lint stubs .env from .env.example; a ${VAR:?} would fail it for everyone.
    text = COMPOSE.read_text(encoding="utf-8")
    block = text[text.index("\n  kafka:\n"):text.index("\nvolumes:\n")]
    assert ":?" not in block


def test_the_bot_never_waits_for_the_broker(compose):
    # ALERT_DELIVERY=python (the release default) must run with the profile off.
    for name in ("bot", "admin", "refresher"):
        assert "kafka" not in compose["services"][name].get("depends_on", {})


def test_the_compose_broker_matches_the_integration_tests():
    pins = set()
    for path in SERVICES_DIR.rglob("*"):
        if path.suffix in {".java", ".sh"} and "target" not in path.parts:
            pins.update(re.findall(r"apache/kafka:[0-9][0-9.]*[0-9]", path.read_text(encoding="utf-8")))
    assert pins == {"apache/kafka:4.1.1"}, pins
```

Add `import re` to the module's imports.

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: FAIL — `KeyError: 'kafka'`, `KeyError: 'oom_score_adj'`, and the memory set assertion.

- [ ] **Step 3: Implement**

`docker-compose.yml`, on `db` (after `mem_reservation: 200m`):

```yaml
    # v276: under memory pressure the kernel kills the dispatcher stack (300) first.
    oom_score_adj: -500
```

After the `cloudflared` service, before `volumes:`:

```yaml
  # ── v276: alert dispatcher (Java 25 + Kafka), profile `dispatcher` ─────────
  # Off by default: the release deploy ships with the profile off, and rollout step 1 adds
  # `dispatcher` to COMPOSE_PROFILES in .env (mirror-prod). The bot never depends on these:
  # ALERT_DELIVERY=python runs without them. Spec: 2026-12-16-v276 Kafka broker.
  kafka:
    profiles: ["dispatcher"]
    # Same tag as the Testcontainers ITs (tests/db/test_compose.py pins the match).
    image: apache/kafka:4.1.1
    container_name: swing-kafka
    restart: unless-stopped
    mem_limit: 512m
    cpus: "0.5"
    oom_score_adj: 300
    environment:
      KAFKA_NODE_ID: 1
      KAFKA_PROCESS_ROLES: broker,controller
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@kafka:9093
      # INTERNAL for the compose network (KAFKA_BOOTSTRAP=kafka:9092); HOST for a developer's
      # own docker-compose.override.yml, which publishes "127.0.0.1:29092:29092" (untracked).
      KAFKA_LISTENERS: INTERNAL://:9092,CONTROLLER://:9093,HOST://:29092
      KAFKA_ADVERTISED_LISTENERS: INTERNAL://kafka:9092,HOST://localhost:29092
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: INTERNAL:PLAINTEXT,CONTROLLER:PLAINTEXT,HOST:PLAINTEXT
      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
      KAFKA_INTER_BROKER_LISTENER_NAME: INTERNAL
      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
      KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS: 0
      KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"
      KAFKA_NUM_NETWORK_THREADS: 1
      KAFKA_NUM_IO_THREADS: 2
      KAFKA_LOG_SEGMENT_BYTES: 67108864
      KAFKA_LOG_DIRS: /var/lib/kafka/data
      KAFKA_HEAP_OPTS: -Xmx256m -Xms256m
      KAFKA_JVM_PERFORMANCE_OPTS: -XX:+UseSerialGC -XX:MaxDirectMemorySize=64m
    volumes:
      - kafkadata:/var/lib/kafka/data
    # A TCP probe, not kafka-broker-api-versions.sh: that starts a second JVM inside this
    # 512m cgroup every interval. kafka-init retries until the broker answers metadata.
    healthcheck:
      test: ["CMD", "bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/9092"]
      interval: 10s
      timeout: 5s
      retries: 12
      start_period: 30s

  kafka-init:
    profiles: ["dispatcher"]
    image: apache/kafka:4.1.1
    container_name: swing-kafka-init
    restart: "no"
    entrypoint: ["bash", "/scripts/kafka_init_topics.sh"]
    environment:
      KAFKA_BOOTSTRAP: kafka:9092
      KAFKA_HEAP_OPTS: -Xmx128m   # the CLI tools' JVMs
    volumes:
      - ./scripts/ops/kafka_init_topics.sh:/scripts/kafka_init_topics.sh:ro
    depends_on:
      kafka:
        condition: service_healthy

  alert-dispatcher:
    profiles: ["dispatcher"]
    # CI builds and pushes it (job alert-dispatcher); deploy.sh pins the tag in .env.
    image: ${ALERT_DISPATCHER_IMAGE:-swing-alert-dispatcher:local}
    build:
      context: .
      dockerfile: services/alert-dispatcher/Dockerfile
    container_name: swing-alert-dispatcher
    restart: unless-stopped
    mem_limit: 320m
    cpus: "0.25"
    oom_score_adj: 300
    # An explicit list, never env_file: the service holds no database connection, so it
    # never sees DATABASE_URL or the admin credentials. Port 8080 stays on this network.
    environment:
      KAFKA_BOOTSTRAP: kafka:9092
      DISCORD_TOKEN: ${DISCORD_TOKEN:-}
      ALERT_SHADOW_DISCORD_TOKEN: ${ALERT_SHADOW_DISCORD_TOKEN:-}
      ALERT_SIGNING_SECRET: ${ALERT_SIGNING_SECRET:-}
      ALERT_SIGNING_SECRET_PREVIOUS: ${ALERT_SIGNING_SECRET_PREVIOUS:-}
      ALERT_SHADOW_CHANNEL_ID: ${ALERT_SHADOW_CHANNEL_ID:-}
      ALERT_HANDOFF_DEADLINE_S: ${ALERT_HANDOFF_DEADLINE_S:-20}
    volumes:
      - ./logs:/app/logs   # the JFR ring, logs/alert-dispatcher.jfr
    # No curl in the image: the entrypoint probes /actuator/health over bash /dev/tcp. An
    # empty ALERT_SIGNING_SECRET reports DOWN, so the container is unhealthy without it.
    healthcheck:
      test: ["CMD", "/app/entrypoint.sh", "healthcheck"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 40s
    depends_on:
      kafka-init:
        condition: service_completed_successfully
```

And under `volumes:`:

```yaml
  # v276: the broker's log dirs. Kept by a rollback (spec Rollback); `down -v` destroys it.
  kafkadata:
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: PASS (every earlier test unchanged, including `test_every_published_port_binds_to_loopback`).

- [ ] **Step 5: Commit**

```bash
git add docker-compose.yml tests/db/test_compose.py
git commit -m "feat(v276): compose kafka, kafka-init and alert-dispatcher behind the dispatcher profile"
```

### Task V276-39b: The topic script `kafka_init_topics.sh` and the live broker check

**Model:** sonnet — a table-driven shell script with every topic value pinned by the spec; the only judgement is the `apache/kafka` image's environment mapping, which Step 4 checks on the real image.

Second half of ledger row V276-39 (split at the 20 KB cap). V276-39 added the compose services; this task adds the script `kafka-init` mounts and runs the stack once locally.

**Files:**
- Create: `scripts/ops/kafka_init_topics.sh`
- Create: `tests/scripts/test_kafka_init_topics.py`

**Interfaces:**
- Consumes: V276-39's `kafka-init` service (`entrypoint: ["bash", "/scripts/kafka_init_topics.sh"]`, `KAFKA_BOOTSTRAP: kafka:9092`).
- Produces: `scripts/ops/kafka_init_topics.sh`, reading `KAFKA_BOOTSTRAP` (default `kafka:9092`), `KAFKA_BIN` (default `/opt/kafka/bin`), `KAFKA_INIT_WAIT_TRIES` (default `30`) and `KAFKA_INIT_WAIT_S` (default `2`). It creates the six topics with `--if-not-exists`, re-applies each topic's configs with `kafka-configs.sh --alter` so a changed retention converges, and exits 1 when the broker never answers.

- [ ] **Step 1: Write the failing topic-script test**

`tests/scripts/test_kafka_init_topics.py`:

```python
"""v276: kafka_init_topics.sh creates the six topics of spec Kafka topology. Run under bash
with fake kafka-topics.sh / kafka-configs.sh that log their arguments."""
import os
import pathlib
import subprocess

import pytest

from tests._contracts.shell_script_fail_fast_contract import ShellScriptFailFastContract
from tests._contracts.shell_script_lf_contract import ShellScriptLfContract
from tests.scripts.conftest import _working_bash

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "kafka_init_topics.sh"
DAY_MS = 86_400_000
EXPECTED = {
    "alerts.v1": ("3", {"retention.ms": str(7 * DAY_MS), "max.message.bytes": "2097152"}),
    "delivery-results.v1": ("3", {"retention.ms": str(7 * DAY_MS)}),
    "alerts.v1.dlq": ("1", {"retention.ms": str(30 * DAY_MS), "max.message.bytes": "2097152"}),
    "plan-events.v1": ("3", {"retention.ms": str(30 * DAY_MS)}),
    "plan-state.v1": ("3", {"cleanup.policy": "compact"}),
    "delivery-stats.v1": ("1", {"retention.ms": str(7 * DAY_MS)}),
}
FAKE = '#!/usr/bin/env bash\necho "$(basename "$0") $*" >> "$FAKE_LOG"\n' \
       'if [[ " $* " == *" --list "* ]]; then exit "${FAKE_LIST_RC:-0}"; fi\n'


@pytest.fixture(scope="module")
def source():
    return SCRIPT.read_text(encoding="utf-8")


class TestShellScriptFailFastContract(ShellScriptFailFastContract):
    @pytest.fixture
    def script_source(self, source):
        return source


class TestShellScriptLfContract(ShellScriptLfContract):
    @pytest.fixture
    def script_path(self):
        return SCRIPT


@pytest.fixture
def run(tmp_path):
    bash = _working_bash(SCRIPT, tmp_path)
    if bash is None:
        pytest.skip("no bash that can see both the repo and the tmp dir")
    for name in ("kafka-topics.sh", "kafka-configs.sh"):
        fake = tmp_path / name
        fake.write_bytes(FAKE.encode())
        fake.chmod(0o755)
    log = tmp_path / "calls.log"

    def _run(**extra):
        env = {**os.environ, "KAFKA_BIN": tmp_path.as_posix(), "FAKE_LOG": log.as_posix(),
               "KAFKA_BOOTSTRAP": "broker:9092", "KAFKA_INIT_WAIT_S": "0", **extra}
        proc = subprocess.run([bash, SCRIPT.as_posix()], env=env, capture_output=True,
                              text=True, timeout=60)
        lines = log.read_text().splitlines() if log.exists() else []
        return proc, lines
    return _run


def _flags(line: str) -> tuple[str, dict]:
    words = line.split()
    configs = dict(words[i + 1].split("=", 1) for i, w in enumerate(words) if w == "--config")
    return words[words.index("--partitions") + 1], configs


def test_it_creates_exactly_the_six_topics_with_their_configs(run):
    proc, lines = run()
    assert proc.returncode == 0, proc.stderr
    creates = {l.split("--topic ")[1].split()[0]: l for l in lines if " --create " in f" {l} "}
    assert set(creates) == set(EXPECTED)
    for topic, line in creates.items():
        assert "--if-not-exists" in line and "--replication-factor 1" in line
        assert "--bootstrap-server broker:9092" in line
        assert _flags(line) == EXPECTED[topic], topic


def test_it_reapplies_each_topics_configs_so_a_changed_retention_converges(run):
    _, lines = run()
    alters = [l for l in lines if l.startswith("kafka-configs.sh") and "--alter" in l]
    assert len(alters) == 6
    dlq = next(l for l in alters if "--entity-name alerts.v1.dlq " in f"{l} ")
    assert "--add-config retention.ms=2592000000,max.message.bytes=2097152" in dlq


def test_it_waits_for_the_broker_before_creating(run):
    _, lines = run()
    assert "--list" in lines[0]


def test_a_broker_that_never_answers_fails_without_creating(run):
    proc, lines = run(FAKE_LIST_RC="1", KAFKA_INIT_WAIT_TRIES="2")
    assert proc.returncode == 1
    assert "never answered" in proc.stderr
    assert not [l for l in lines if "--create" in l]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scripts/test_kafka_init_topics.py`
Expected: FAIL — `FileNotFoundError` for `kafka_init_topics.sh` (the bash runs skip only when no bash can see both paths).

- [ ] **Step 3: Implement**

`scripts/ops/kafka_init_topics.sh` (LF):

```bash
#!/usr/bin/env bash
# v276: creates the alert-dispatcher topics (spec Kafka topology). Run once by the compose
# service kafka-init after the broker is healthy; idempotent, so every `up` may run it.
# auto.create.topics.enable=false on the broker: nothing else creates these. Streams' own
# changelog and repartition topics are created by the Streams app through the admin API.
set -euo pipefail

BOOTSTRAP="${KAFKA_BOOTSTRAP:-kafka:9092}"
KAFKA_BIN="${KAFKA_BIN:-/opt/kafka/bin}"
WAIT_TRIES="${KAFKA_INIT_WAIT_TRIES:-30}"
WAIT_S="${KAFKA_INIT_WAIT_S:-2}"

# name|partitions|configs. 7 d = 604800000 ms, 30 d = 2592000000 ms. Replication factor 1:
# the durable copy of every event is notify_queue (spec Kafka broker).
TOPICS=(
  "alerts.v1|3|retention.ms=604800000,max.message.bytes=2097152"
  "delivery-results.v1|3|retention.ms=604800000"
  "alerts.v1.dlq|1|retention.ms=2592000000,max.message.bytes=2097152"
  "plan-events.v1|3|retention.ms=2592000000"
  "plan-state.v1|3|cleanup.policy=compact"
  "delivery-stats.v1|1|retention.ms=604800000"
)

topics() { "$KAFKA_BIN/kafka-topics.sh" --bootstrap-server "$BOOTSTRAP" "$@"; }
configs() { "$KAFKA_BIN/kafka-configs.sh" --bootstrap-server "$BOOTSTRAP" "$@"; }

wait_for_broker() {
  local try
  for ((try = 1; try <= WAIT_TRIES; try++)); do
    if topics --list >/dev/null 2>&1; then return 0; fi
    sleep "$WAIT_S"
  done
  echo "kafka-init: broker $BOOTSTRAP never answered after $WAIT_TRIES tries" >&2
  return 1
}

create_topic() {   # <name> <partitions> <configs>
  local name="$1" partitions="$2" cfg="$3" flags=() kv
  IFS=, read -ra pairs <<< "$cfg"
  for kv in "${pairs[@]}"; do flags+=(--config "$kv"); done
  topics --create --if-not-exists --topic "$name" --partitions "$partitions" \
    --replication-factor 1 "${flags[@]}"
  configs --alter --entity-type topics --entity-name "$name" --add-config "$cfg"
  echo "kafka-init: $name partitions=$partitions $cfg"
}

wait_for_broker || exit 1
for row in "${TOPICS[@]}"; do
  IFS='|' read -r name partitions cfg <<< "$row"
  create_topic "$name" "$partitions" "$cfg"
done
echo "kafka-init: ${#TOPICS[@]} topics ready on $BOOTSTRAP"
```

- [ ] **Step 4: Check the broker image, the topics and the profile locally (Docker Desktop)**

Run, from the repo root, in Git Bash:

```bash
export MSYS_NO_PATHCONV=1   # Git Bash would rewrite /var/... and /proc/... arguments
docker run --rm --entrypoint ls apache/kafka:4.1.1 -ld /var/lib/kafka/data
COMPOSE_PROFILES=dispatcher docker compose --env-file .env.example config --quiet
COMPOSE_PROFILES=dispatcher docker compose up -d kafka kafka-init
docker compose logs kafka-init | tail -3
docker compose exec -T kafka bash -c 'for p in /proc/[0-9]*; do tr "\0" " " < "$p/cmdline"; echo; done' | grep kafka.Kafka | grep -o -- '-Xmx256m\|-XX:+UseSerialGC\|-XX:MaxDirectMemorySize=64m'
COMPOSE_PROFILES=dispatcher docker compose rm -sf kafka kafka-init
```

Expected: the directory is listed as writable by `appuser`. `config --quiet` prints nothing. The `kafka-init` log ends with `kafka-init: 6 topics ready on kafka:9092`. The `grep` prints all three JVM flags. If `/var/lib/kafka/data` is missing or not owned by `appuser`, or a flag is missing (the image's configure script turned the variable into a broker property instead of a JVM option), report it rather than work around it: the paths and variable names are pinned by V276-39's tests.

- [ ] **Step 5: Run the test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/scripts/test_kafka_init_topics.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/kafka_init_topics.sh tests/scripts/test_kafka_init_topics.py
git commit -m "feat(v276): kafka-init topic script for the six dispatcher topics"
```

### Task V276-40: CI: the `alert-dispatcher` job, the second GHCR image, the monthly rebuild, retention

**Model:** sonnet — workflow YAML with every job, step and condition pinned by the tests below; it follows the `db-image` job's shape.

**Files:**
- Changed 2027-01-01 (partner): the bot's `deploy` job waits for `alert-dispatcher` but no longer requires its success, and passes the image only when it succeeded.
- Modify: `.github/workflows/deploy.yml` (job `alert-dispatcher` after `db-image`; a `dispatcher` step in `compose-lint`; the `deploy` job's `needs`, `if`, `envs` and `env`)
- Create: `.github/workflows/alert-dispatcher-monthly.yml`
- Modify: `.github/workflows/registry-retention.yml` (third package name)
- Create: `tests/dev/test_alert_dispatcher_ci.py`
- Modify: `tests/dev/test_ci_db_image.py` (`test_ghcr_retention_covers_the_rollback_window_for_both_images` → three images)
- Read only: `tests/dev/test_testrun_ci_invocations.py`, `tests/dev/test_deploy_hold_job.py`, `tests/dev/test_suites.py` (they pin the `deploy` job and must stay green)

**Interfaces:**
- Consumes: V276-24's `mvn -B verify` (tests + PMD) in `services/alert-dispatcher/`; V276-36's Dockerfile and `smoke-test.sh <image>` (with `MVN=mvn`, the burst of V276-36b); V276-39's compose profile `dispatcher`.
- Produces (ledger, final): job `alert-dispatcher` with output `image` = `ghcr.io/<lowercased owner/repo>-alert-dispatcher:ad-<12 hex>`; the `deploy` job forwards it as `ALERT_DISPATCHER_IMAGE` (V276-41 reads it).

**Decisions this task pins (Handoff, controller and plan-writer decision 10):**
- **Tag = content hash.** `ad-` plus the first 12 hex of `sha256` over the sorted `sha256sum` lines of every tracked file under `services/alert-dispatcher/` and `contracts/` (`git ls-files`, so build output and local `target/` never count). A tag that already exists in GHCR is not rebuilt, tested or pushed again, exactly as `db-image` does. Its bytes passed this job when it was pushed.
- **Order inside the job:** `mvn -B verify`, then `docker build`, then the smoke test, then the push. The push runs only on `main` outside pull requests.
- **The image is linked to the repo with `--label org.opencontainers.image.source=…`** on `docker build`, so GHCR retention can manage the package. V276-36's Dockerfile does not carry the label.
- **The monthly rebuild is its own workflow file.** A `schedule:` on `deploy.yml` would run its `deploy` job on `main` (brief, Traps). It runs `mvn -B -U verify` and `docker build --pull --no-cache` and pushes nothing. It reports a broken base image or JDK patch before the next real change hits it.

- [ ] **Step 1: Write the failing tests**

`tests/dev/test_alert_dispatcher_ci.py`:

```python
"""v276: CI tests, builds, smoke-tests and pushes the alert-dispatcher image, and the deploy
receives it (spec Testing, CI). The monthly rebuild lives in its own workflow."""
import pathlib

import pytest

yaml = pytest.importorskip("yaml")
WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"
MAIN_ONLY = "github.ref == 'refs/heads/main' && github.event_name != 'pull_request'"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _on(workflow: dict) -> dict:
    return workflow.get("on", workflow.get(True))   # PyYAML reads a bare `on` as True


def _job() -> dict:
    return _load("deploy.yml")["jobs"]["alert-dispatcher"]


def _step(job: dict, needle: str) -> dict:
    return next(s for s in job["steps"] if needle in s.get("run", "") + s.get("uses", ""))


def test_the_job_tags_the_image_by_the_hash_of_its_inputs():
    job = _job()
    assert job["outputs"]["image"] == "${{ steps.adtag.outputs.image }}"
    run = next(s for s in job["steps"] if s.get("id") == "adtag")["run"]
    assert "-alert-dispatcher" in run and "tr '[:upper:]' '[:lower:]'" in run
    assert "git ls-files -z services/alert-dispatcher contracts" in run
    assert 'TAG="ad-$(' in run and "cut -c1-12" in run


def test_a_published_tag_is_never_rebuilt():
    job = _job()
    probe = next(s for s in job["steps"] if s.get("id") == "exists")
    assert "docker manifest inspect" in probe["run"] and "published=true" in probe["run"]
    for needle in ("mvn -B verify", "docker build", "smoke-test.sh", "docker push"):
        assert "steps.exists.outputs.published != 'true'" in _step(job, needle)["if"], needle


def test_it_verifies_then_builds_then_smoke_tests_then_pushes():
    job = _job()
    order = [job["steps"].index(_step(job, n))
             for n in ("actions/setup-java", "mvn -B verify", "docker build", "smoke-test.sh", "docker push")]
    assert order == sorted(order)
    java = _step(job, "actions/setup-java")["with"]
    assert java["distribution"] == "temurin" and str(java["java-version"]) == "25"
    assert _step(job, "mvn -B verify")["working-directory"] == "services/alert-dispatcher"
    smoke = _step(job, "smoke-test.sh")["run"]
    assert 'MVN=mvn bash services/alert-dispatcher/smoke-test.sh "${{ steps.adtag.outputs.image }}"' in smoke


def test_the_image_builds_from_the_repo_root_and_links_to_the_repo():
    run = _step(_job(), "docker build")["run"]
    assert "-f services/alert-dispatcher/Dockerfile" in run and run.rstrip().endswith(" .")
    assert "org.opencontainers.image.source=https://github.com/${{ github.repository }}" in run


def test_only_main_pushes():
    job = _job()
    assert MAIN_ONLY in _step(job, "docker push")["if"]
    login = _step(job, "docker/login-action")
    assert login["if"] == MAIN_ONLY
    assert job["permissions"]["packages"] == "write"


def test_the_deploy_waits_for_and_passes_the_dispatcher_image():
    deploy = _load("deploy.yml")["jobs"]["deploy"]
    assert "alert-dispatcher" in deploy["needs"]
    assert "needs.alert-dispatcher.result == 'success'" in deploy["if"]
    step = deploy["steps"][0]
    assert "ALERT_DISPATCHER_IMAGE" in step["with"]["envs"].split(",")
    assert step["env"]["ALERT_DISPATCHER_IMAGE"] == "${{ needs.alert-dispatcher.outputs.image }}"


def test_compose_lint_validates_the_dispatcher_profile():
    runs = [s.get("run", "") for s in _load("deploy.yml")["jobs"]["compose-lint"]["steps"]]
    assert any("COMPOSE_PROFILES=dispatcher" in r and "docker compose config --quiet" in r for r in runs)


def test_deploy_yml_has_no_schedule():
    # A schedule here would run the deploy job on main (brief, Traps): the rebuild is its own file.
    assert "schedule" not in _on(_load("deploy.yml"))


def test_the_monthly_rebuild_verifies_and_builds_and_never_pushes():
    wf = _load("alert-dispatcher-monthly.yml")
    on = _on(wf)
    assert on["schedule"][0]["cron"].split()[2:] == ["2", "*", "*"] and "workflow_dispatch" in on
    assert wf["permissions"] == {"contents": "read"}
    assert set(wf["jobs"]) == {"rebuild"}
    text = (WORKFLOWS / "alert-dispatcher-monthly.yml").read_text(encoding="utf-8")
    assert "mvn -B -U verify" in text
    assert "docker build --pull --no-cache -f services/alert-dispatcher/Dockerfile" in text
    for banned in ("docker push", "packages: write", "deploy.sh", "appleboy/ssh-action"):
        assert banned not in text, banned
```

In `tests/dev/test_ci_db_image.py`, replace the retention test with:

```python
def test_ghcr_retention_covers_the_rollback_window_for_all_three_images():
    steps = _load("registry-retention.yml")["jobs"]["prune"]["steps"]
    step = next(s for s in steps if "container-retention-policy" in s.get("uses", ""))
    cut = step["with"]["cut-off"]
    assert cut.endswith("d") and int(cut[:-1]) >= 30
    raw = step["with"]["image-names"].replace(",", chr(10))
    names = [n.strip() for n in raw.splitlines() if n.strip()]
    assert names == ["${{ steps.names.outputs.bot }}", "${{ steps.names.outputs.db }}",
                     "${{ steps.names.outputs.dispatcher }}"]
    run = next(s for s in steps if s.get("id") == "names")["run"]
    assert 'echo "dispatcher=$NAME-alert-dispatcher" >> "$GITHUB_OUTPUT"' in run
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_alert_dispatcher_ci.py`
Expected: FAIL — `KeyError: 'alert-dispatcher'` and `FileNotFoundError` for the monthly workflow.

Run: `python scripts/dev/testrun.py file tests/dev/test_ci_db_image.py`
Expected: FAIL in `test_ghcr_retention_covers_the_rollback_window_for_all_three_images` only.

- [ ] **Step 3: Implement**

`.github/workflows/deploy.yml`. Add the job after `db-image` (before the `# ── 3b. Container health` comment). Check the newest `actions/setup-java` major on its releases page before pinning; `v5` is the floor.

```yaml
  # ── 3a''. Alert dispatcher image (v276) ─────────────────────────────────────
  # services/alert-dispatcher (Java 25, Spring Boot 4). Tagged, like db-image, by the
  # content hash of its build inputs: the service and the shared contracts/. A tag that
  # already exists passed this job when it was pushed, so it is neither rebuilt nor
  # re-tested. Otherwise: mvn verify (JUnit, Testcontainers, PMD), image build, the
  # smoke test (AOT cache, JVM flags, JFR, RSS, burst), and on main the push.
  alert-dispatcher:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions:
      contents: read
      packages: write
    outputs:
      image: ${{ steps.adtag.outputs.image }}
    steps:
      - uses: actions/checkout@v7

      - name: Resolve the dispatcher image tag from its build inputs
        id: adtag
        run: |
          IMAGE="ghcr.io/$(echo '${{ github.repository }}' | tr '[:upper:]' '[:lower:]')-alert-dispatcher"
          TAG="ad-$(git ls-files -z services/alert-dispatcher contracts | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)"
          echo "image=$IMAGE:$TAG" >> "$GITHUB_OUTPUT"
          echo "Resolved $IMAGE:$TAG"

      - name: Log in to GHCR
        if: github.ref == 'refs/heads/main' && github.event_name != 'pull_request'
        uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Skip a tag that is already published
        id: exists
        run: |
          if docker manifest inspect "${{ steps.adtag.outputs.image }}" >/dev/null 2>&1; then
            echo "published=true" >> "$GITHUB_OUTPUT"
            echo "Already published: ${{ steps.adtag.outputs.image }} -- not rebuilt"
          else
            echo "published=false" >> "$GITHUB_OUTPUT"
          fi

      - uses: actions/setup-java@v5
        if: steps.exists.outputs.published != 'true'
        with:
          distribution: temurin
          java-version: "25"
          cache: maven
          cache-dependency-path: services/alert-dispatcher/**/pom.xml

      - name: Test and lint (mvn -B verify)
        if: steps.exists.outputs.published != 'true'
        working-directory: services/alert-dispatcher
        run: mvn -B verify

      - name: Build the image (repo root context, for contracts/)
        if: steps.exists.outputs.published != 'true'
        run: >-
          docker build -f services/alert-dispatcher/Dockerfile
          --label org.opencontainers.image.source=https://github.com/${{ github.repository }}
          -t "${{ steps.adtag.outputs.image }}" .

      - name: Smoke test the image
        if: steps.exists.outputs.published != 'true'
        run: MVN=mvn bash services/alert-dispatcher/smoke-test.sh "${{ steps.adtag.outputs.image }}"

      - name: Push the image
        if: steps.exists.outputs.published != 'true' && github.ref == 'refs/heads/main' && github.event_name != 'pull_request'
        run: |
          docker push "${{ steps.adtag.outputs.image }}"
          echo "Pushed ${{ steps.adtag.outputs.image }}"
```

In `compose-lint`, after the tunnel step:

```yaml
      - name: Validate docker-compose.yml (dispatcher profile)
        run: COMPOSE_PROFILES=dispatcher docker compose config --quiet
```

In the `deploy` job: append `alert-dispatcher` to `needs` (`[hold, docker-build, db-image, alert-dispatcher, publish-image, cleanup, compose-lint]`); add `&& needs.alert-dispatcher.result == 'success'` to the `if` after the `db-image` condition; set `envs: SWING_BOT_IMAGE,SWING_BOT_DB_IMAGE,ALERT_DISPATCHER_IMAGE,APP_DIR`; and under `env:` after `SWING_BOT_DB_IMAGE`:

```yaml
          # v276: the alert-dispatcher image this run resolved. deploy.sh pins it in .env and
          # starts it only where COMPOSE_PROFILES names `dispatcher`.
          ALERT_DISPATCHER_IMAGE: ${{ needs.alert-dispatcher.outputs.image }}
```

`.github/workflows/registry-retention.yml`: in the `names` step add `echo "dispatcher=$NAME-alert-dispatcher" >> "$GITHUB_OUTPUT"` after the `db` line, and a third `image-names` line `${{ steps.names.outputs.dispatcher }}`.

`.github/workflows/alert-dispatcher-monthly.yml` (new):

```yaml
name: Alert dispatcher monthly rebuild

# v276: rebuilds services/alert-dispatcher against today's base image and JDK patch and runs
# its tests, so a broken upstream shows up here and not in the next real change. It pushes
# nothing: a deployable image comes only from deploy.yml's alert-dispatcher job, tagged by
# its inputs. A separate file because a schedule on deploy.yml would run its deploy job.
on:
  schedule:
    - cron: "41 5 2 * *"   # the 2nd of each month, 05:41 UTC
  workflow_dispatch: {}

permissions:
  contents: read

jobs:
  rebuild:
    runs-on: ubuntu-latest
    timeout-minutes: 40
    steps:
      - uses: actions/checkout@v7

      - uses: actions/setup-java@v5
        with:
          distribution: temurin
          java-version: "25"
          cache: maven
          cache-dependency-path: services/alert-dispatcher/**/pom.xml

      - name: Test and lint (mvn -B -U verify)
        working-directory: services/alert-dispatcher
        run: mvn -B -U verify

      - name: Rebuild the image from fresh base layers (no push)
        run: docker build --pull --no-cache -f services/alert-dispatcher/Dockerfile -t alert-dispatcher:monthly .
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_alert_dispatcher_ci.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/dev/test_ci_db_image.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/dev/test_deploy_hold_job.py`
Expected: PASS (the `deploy` job keeps every need and condition it pins).

Run: `python scripts/dev/testrun.py file tests/dev/test_suites.py`
Expected: PASS (no hand-listed `backend-test-*` job).

Run: `python scripts/dev/testrun.py file tests/dev/test_testrun_ci_invocations.py`
Expected: PASS (the new job calls no `testrun.py`).

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/deploy.yml .github/workflows/alert-dispatcher-monthly.yml .github/workflows/registry-retention.yml tests/dev/test_alert_dispatcher_ci.py tests/dev/test_ci_db_image.py
git commit -m "ci(v276): alert-dispatcher job, monthly rebuild and third retained image"
```

### Task V276-41: `deploy.sh`: pull, pin, start and verify the dispatcher image

**Model:** sonnet — five pinned shell blocks in an existing script, each located by its marker; the tests pin text and order, because the script runs only on the VM.

**Files:**
- Modify: `deploy/deploy.sh`
- Create: `tests/scripts/test_deploy_dispatcher_shape.py`
- Read only: `scripts/ops/env_set.py` (writes the pin in place), `tests/scripts/test_deploy_refresher_guard_shape.py` (its pins on `up … --wait $SERVICES` and `for svc in $SERVICES; do` must stay green)

**Interfaces:**
- Consumes: V276-40's `ALERT_DISPATCHER_IMAGE` (exported by the CI `deploy` step); V276-39's services `kafka`, `kafka-init`, `alert-dispatcher` and profile `dispatcher`; V276-35's health (DOWN without `ALERT_SIGNING_SECRET`).
- Produces (ledger, final): `.env` key `ALERT_DISPATCHER_IMAGE`, pinned by `env_set.py` on every deploy that has an image; `deploy.sh` variables `DISPATCHER_IMAGE`, `DISPATCHER_ON` (`0`/`1`) and `DISPATCHER_WANT` (the dispatcher's own image-ID check).

**Decisions this task pins (Handoff: controller items, part 9 note):**
- **Profile on means `dispatcher` is one of the comma-separated names in `COMPOSE_PROFILES`.** The value comes from the environment first, then `.env`, the same precedence compose uses. With the profile off (the release deploy), the image is still pulled (best effort) and pinned, so rollout step 1 needs only the `.env` change and one `deploy.sh` run.
- **With the profile on, a missing image or an empty `ALERT_SIGNING_SECRET` exits 1 before the first pull, so nothing is stopped.** The secret is only tested for emptiness, never printed.
- **The dispatcher starts after bot, admin and refresher**, with `up -d --no-build --wait kafka alert-dispatcher`. Compose starts `kafka-init` as a `service_completed_successfully` dependency. It stays out of the `--wait` list, which would read its exit as a failure (brief, Traps).
- **Its verification uses its own `DISPATCHER_WANT`.** The bot image's `WANT` would flag it as a MISMATCH. `kafka` is a stock image pinned in compose, like `cloudflared`, and is not verified.

- [ ] **Step 1: Write the failing shape test**

`tests/scripts/test_deploy_dispatcher_shape.py`:

```python
"""v276: deploy.sh pulls, pins, starts and verifies the alert-dispatcher image. The script
runs only on the VM, so the order and the refusals are pinned as text."""
import pathlib
import subprocess

import pytest

from tests.scripts.conftest import _working_bash

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "deploy.sh"
UP = "docker compose up -d --no-build --wait kafka alert-dispatcher"


@pytest.fixture(scope="module")
def src():
    return SCRIPT.read_text(encoding="utf-8")


def test_the_image_comes_from_ci_or_the_env_pin(src):
    assert 'DISPATCHER_IMAGE="${ALERT_DISPATCHER_IMAGE:-$(env_value ALERT_DISPATCHER_IMAGE)}"' in src
    assert 'export ALERT_DISPATCHER_IMAGE="$DISPATCHER_IMAGE"' in src


def test_the_profile_is_read_like_compose_reads_it(src):
    assert 'PROFILES="${COMPOSE_PROFILES:-$(env_value COMPOSE_PROFILES)}"' in src
    assert 'case ",${PROFILES// /}," in' in src and "*,dispatcher,*) DISPATCHER_ON=1 ;;" in src


@pytest.mark.parametrize("message", ["No alert-dispatcher image", "ALERT_SIGNING_SECRET is empty"])
def test_a_profile_without_image_or_secret_refuses_before_anything_is_touched(src, message):
    at = src.index(message)
    assert at < src.index('docker pull "$IMAGE"')
    assert at < src.index("docker compose stop bot admin refresher")
    assert "exit 1" in src[at:at + 400]


def test_the_secret_is_tested_and_never_printed(src):
    assert 'if [ -z "$(env_value ALERT_SIGNING_SECRET)" ]; then' in src
    echoes = [l for l in src.splitlines() if l.lstrip().startswith(("echo", "printf"))]
    assert not [l for l in echoes if "env_value ALERT_SIGNING_SECRET" in l]


def test_the_pull_is_strict_only_with_the_profile_on(src):
    block = src[src.index('echo "==> Pulling $DISPATCHER_IMAGE"'):src.index("==> Pulling cloudflared")]
    on, off = block.split("else", 1)
    assert 'docker pull "$DISPATCHER_IMAGE"\n' in on and "docker compose pull kafka" in on
    assert 'docker pull "$DISPATCHER_IMAGE" || echo "WARNING' in off


def test_the_dispatcher_starts_after_the_app_services_without_waiting_on_kafka_init(src):
    assert UP in src
    assert src.index("docker compose up -d --no-build --wait $SERVICES") < src.index(UP)
    assert 'if [ "$DISPATCHER_ON" = 1 ]; then' in src[src.index(UP) - 200:src.index(UP)]
    assert "kafka-init" not in [w for l in src.splitlines() if "--wait" in l for w in l.split()]


def test_the_pin_follows_the_db_pin(src):
    pin = 'python3 scripts/ops/env_set.py ALERT_DISPATCHER_IMAGE "$DISPATCHER_IMAGE"'
    assert pin in src
    assert src.index("env_set.py SWING_BOT_DB_IMAGE") < src.index(pin) < src.index("==> Recording this deploy")


def test_the_dispatcher_is_verified_against_its_own_want(src):
    start = src.index("DISPATCHER_WANT=$(docker image inspect --format '{{.Id}}' \"$DISPATCHER_IMAGE\")")
    block = src[start:src.index('if [ -z "$MISMATCH" ]; then')]
    assert '"$(docker compose ps -q alert-dispatcher)"' in block
    assert '[ "$GOT" != "$DISPATCHER_WANT" ]' in block
    assert 'MISMATCH="$MISMATCH alert-dispatcher"' in block
    assert src.index("for svc in $SERVICES; do") < start   # the bot's WANT loop is unchanged


def test_the_script_parses(tmp_path):
    bash = _working_bash(SCRIPT, tmp_path)
    if bash is None:
        pytest.skip("no bash that can see the repo")
    assert subprocess.run([bash, "-n", SCRIPT.as_posix()], capture_output=True).returncode == 0
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scripts/test_deploy_dispatcher_shape.py`
Expected: FAIL — `ValueError: substring not found` on the first marker of each test (only `test_the_script_parses` passes).

- [ ] **Step 3: Implement in `deploy/deploy.sh`**

(a) After `export SWING_BOT_DB_IMAGE="$DB_IMAGE"`:

```bash
# v276: the alert dispatcher (services/alert-dispatcher). CI passes its image; a manual
# deploy falls back to the pin in .env. Its services sit behind the compose profile
# `dispatcher` and start only where COMPOSE_PROFILES names it (rollout step 1, mirror-prod),
# read here with the precedence compose uses: the environment first, then .env.
# Checked before anything is stopped: without ALERT_SIGNING_SECRET the dispatcher reports
# DOWN, and the health wait would fail only after bot, admin and refresher had restarted.
DISPATCHER_IMAGE="${ALERT_DISPATCHER_IMAGE:-$(env_value ALERT_DISPATCHER_IMAGE)}"
PROFILES="${COMPOSE_PROFILES:-$(env_value COMPOSE_PROFILES)}"
DISPATCHER_ON=0
case ",${PROFILES// /}," in
  *,dispatcher,*) DISPATCHER_ON=1 ;;
esac
if [ "$DISPATCHER_ON" = 1 ]; then
  if [ -z "$DISPATCHER_IMAGE" ]; then
    echo "No alert-dispatcher image, and COMPOSE_PROFILES includes dispatcher. CI passes" >&2
    echo "ALERT_DISPATCHER_IMAGE; for a manual deploy, take the last ad- tag CI resolved." >&2
    exit 1
  fi
  if [ -z "$(env_value ALERT_SIGNING_SECRET)" ]; then
    echo "COMPOSE_PROFILES includes dispatcher but ALERT_SIGNING_SECRET is empty: the" >&2
    echo "dispatcher would report DOWN and fail the health wait. Set the secret in the" >&2
    echo "same change that enables the profile, then deploy again. Nothing was stopped." >&2
    exit 1
  fi
fi
if [ -n "$DISPATCHER_IMAGE" ]; then
  export ALERT_DISPATCHER_IMAGE="$DISPATCHER_IMAGE"
fi
```

(b) After the `docker pull "$DB_IMAGE"` line:

```bash
# v276: strict only where the dispatcher runs. With the profile off the pull just pre-warms
# the image for rollout step 1, and a registry hiccup must not block the bot's deploy.
if [ -n "$DISPATCHER_IMAGE" ]; then
  echo "==> Pulling $DISPATCHER_IMAGE"
  if [ "$DISPATCHER_ON" = 1 ]; then
    docker pull "$DISPATCHER_IMAGE"
    docker compose pull kafka
  else
    docker pull "$DISPATCHER_IMAGE" || echo "WARNING: could not pull $DISPATCHER_IMAGE (dispatcher profile off) -- continuing" >&2
  fi
fi
```

(c) Directly after `docker compose up -d --no-build --wait $SERVICES`:

```bash

# v276: the dispatcher stack, only where the profile is on. kafka-init is a one-shot that
# alert-dispatcher depends on (service_completed_successfully): compose starts it, and it
# stays out of the --wait list, which would read its exit as a failure.
if [ "$DISPATCHER_ON" = 1 ]; then
  echo "==> Starting the alert dispatcher (profile dispatcher)"
  docker compose up -d --no-build --wait kafka alert-dispatcher
fi
```

(d) After `python3 scripts/ops/env_set.py SWING_BOT_DB_IMAGE "$DB_IMAGE"`:

```bash
if [ -n "$DISPATCHER_IMAGE" ]; then
  python3 scripts/ops/env_set.py ALERT_DISPATCHER_IMAGE "$DISPATCHER_IMAGE"
fi
```

(e) After the `done` that closes `for svc in $SERVICES; do`, before `if [ -z "$MISMATCH" ]; then`:

```bash

# v276: the dispatcher runs its own image, so it is checked against its own WANT. kafka is
# a stock image pinned in docker-compose.yml, like cloudflared, and has nothing to verify.
if [ "$DISPATCHER_ON" = 1 ]; then
  DISPATCHER_WANT=$(docker image inspect --format '{{.Id}}' "$DISPATCHER_IMAGE")
  GOT=$(docker inspect --format '{{.Image}}' "$(docker compose ps -q alert-dispatcher)")
  if [ "$GOT" != "$DISPATCHER_WANT" ]; then
    echo "  FAIL alert-dispatcher is running $GOT (wanted $DISPATCHER_WANT, $DISPATCHER_IMAGE)" >&2
    MISMATCH="$MISMATCH alert-dispatcher"
  else
    echo "  OK   alert-dispatcher -> ${GOT:0:19}"
  fi
fi
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_deploy_dispatcher_shape.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/scripts/test_deploy_refresher_guard_shape.py`
Expected: PASS (unchanged pins: the probe, `up … --wait $SERVICES`, `for svc in $SERVICES; do`).

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: PASS (`test_deploy_verifies_the_refresher_runs_the_pulled_image` reads this script).

- [ ] **Step 5: Commit**

```bash
git add deploy/deploy.sh tests/scripts/test_deploy_dispatcher_shape.py
git commit -m "feat(v276): deploy.sh pulls, pins, starts and verifies the dispatcher image"
```

### Task V276-42: Rollback drain: `drain_alert_handoffs.py` and `lib_dispatcher.sh`

**Model:** sonnet — a bounded polling script over an existing repository method and three small shell functions, all behaviour pinned by fake-driven tests.

First half of ledger row V276-42 (split at the 20 KB cap): the drain and the shell functions. V276-42b calls them from `rollback_to.sh` and `rollback_code.sh` and updates both shape tests.

**Files:**
- Create: `scripts/ops/drain_alert_handoffs.py`
- Create: `scripts/ops/lib_dispatcher.sh`
- Create: `tests/rollback/test_rollback_dispatcher_drain.py`
- Read only: `swingbot/core/db/repositories/notify_queue.py` (`handoff_status`, `list_all`), `scripts/ops/env_set.py` (`--get KEY` prints `""` for a missing key)

**Interfaces:**
- Consumes: V276-6's `NotifyQueueRepository.handoff_status(*, now, conn=None) -> dict` (`handed_off`, `in_flight`, `held`, `oldest_due_s`); `Repository.list_all(*, conn=None, where=None, order_by=None, limit=None) -> list[dict]`; table `swingbot.core.db.schema.manual_close_notify` (column `delivered_at`); payload keys `handed_off_at`, `held_until`.
- Produces (ledger, final):
  - `drain_alert_handoffs.main(argv: list[str] | None = None) -> int`: `--timeout` (seconds, default 60), `--interval` (default 2). It returns 0 when drained, 3 when rows are still handed off at the bound (each printed), and 0 when the image has no `handoff_status` (no v276 keys). Also `drain(repo, *, timeout_s: float, interval_s: float, clock=time.monotonic, sleep=time.sleep, out=sys.stdout) -> int` and `still_handed_off(repo) -> list[dict]`.
  - `scripts/ops/lib_dispatcher.sh`, sourced from the app directory:
    - `dispatcher_drain <drain script path>` sets `ALERT_DELIVERY=python` and `PLAN_EVENTS_PUBLISH=off`, but only for keys `.env` already carries. It SIGHUPs the bot, pipes the script into `docker compose exec -T bot python - --timeout "$DISPATCHER_DRAIN_TIMEOUT_S"` (default 60) and returns its exit code. It returns 3 when the bot is not running. With `DISPATCHER_DRAIN=skip` it pins python and returns 0.
    - `dispatcher_pin_python` re-applies the two keys after a restored `.env`.
    - `dispatcher_stop` runs `docker compose --profile dispatcher stop alert-dispatcher kafka` when this checkout's compose defines the service. `kafkadata` is never removed.

**Decisions this task pins (spec § Rollback; part header):**
- The drain condition is `handoff_status(now)["handed_off"] == 0`: no **undelivered** row has `handed_off_at`. The key stays on delivered rows ("ever handed off"), so a delivered row never blocks the drain.
- Rows reported at the bound come from `list_all(where=delivered_at IS NULL)`, filtered on `payload.handed_off_at` in Python. The undelivered set is small, and no JSON SQL is needed.
- A key `.env` does not carry is left alone. Its code default is already `python` / `off`, and adding keys to a pre-v276 `.env` would leave lines that no config reads.

- [ ] **Step 1: Write the failing tests**

`tests/rollback/test_rollback_dispatcher_drain.py`:

```python
"""v276 spec Rollback: drain hand-offs before the dispatcher stops. The Python half runs
against a fake queue; the shell half runs under bash with docker and python3 replaced by
shell functions that log their arguments."""
import importlib.util
import io
import os
import pathlib
import subprocess

import pytest

from tests._contracts.shell_script_fail_fast_contract import ShellScriptFailFastContract
from tests._contracts.shell_script_lf_contract import ShellScriptLfContract
from tests.scripts.conftest import _working_bash

OPS = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "ops"
LIB = OPS / "lib_dispatcher.sh"
spec = importlib.util.spec_from_file_location("drain_alert_handoffs", OPS / "drain_alert_handoffs.py")
drain_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drain_mod)


def _status(n):
    return {"handed_off": n, "in_flight": n, "held": 0, "oldest_due_s": None}


class FakeRepo:
    def __init__(self, counts, rows=()):
        self.counts, self.rows, self.calls = list(counts), list(rows), 0

    def handoff_status(self, *, now, conn=None):
        assert now.tzinfo is not None
        self.calls += 1
        return _status(self.counts.pop(0) if len(self.counts) > 1 else self.counts[0])

    def list_all(self, *, where=None, **_):
        return self.rows


class Clock:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def _drain(repo, clock, timeout=60):
    out = io.StringIO()
    rc = drain_mod.drain(repo, timeout_s=timeout, interval_s=2, clock=clock, sleep=clock.sleep, out=out)
    return rc, out.getvalue()


def test_nothing_handed_off_drains_at_once():
    clock = Clock()
    assert _drain(FakeRepo([0]), clock)[0] == 0 and clock.sleeps == []


def test_it_polls_until_the_last_hand_off_clears():
    clock = Clock()
    rc, out = _drain(FakeRepo([2, 1, 0]), clock)
    assert rc == 0 and clock.sleeps == [2, 2]
    assert "no undelivered row is handed off" in out


def test_a_row_still_handed_off_at_the_bound_is_reported_and_exits_3():
    rows = [
        {"event_id": "ev-1", "kind": "alert", "lease_until": "L",
         "payload": {"handed_off_at": "2026-12-17T14:00:00+00:00", "held_until": "2026-12-17T14:05:00+00:00"}},
        {"event_id": "ev-2", "kind": "trade_closed", "lease_until": None, "payload": {}},
    ]
    clock = Clock()
    rc, out = _drain(FakeRepo([1], rows), clock, timeout=10)
    assert rc == 3 and sum(clock.sleeps) >= 10
    assert "TIMED OUT with 1 row(s) still handed off" in out
    assert "ev-1 kind=alert handed_off_at=2026-12-17T14:00:00+00:00" in out
    assert "held_until=2026-12-17T14:05:00+00:00" in out
    assert "ev-2" not in out   # never handed off: not part of the drain


def test_an_image_without_v276_keys_has_nothing_to_drain(monkeypatch, capsys):
    monkeypatch.setattr(drain_mod, "_repo", lambda: None)
    assert drain_mod.main([]) == 0
    assert "no v276 hand-off keys" in capsys.readouterr().out


def test_main_passes_the_bound_and_the_interval(monkeypatch):
    seen = {}
    monkeypatch.setattr(drain_mod, "_repo", lambda: "repo")
    monkeypatch.setattr(drain_mod, "drain", lambda repo, **kw: seen.update(kw, repo=repo) or 3)
    assert drain_mod.main(["--timeout", "5", "--interval", "0.5"]) == 3
    assert seen == {"repo": "repo", "timeout_s": 5.0, "interval_s": 0.5}
    assert drain_mod.main.__defaults__ == (None,)


def test_this_tree_has_the_v276_repository():
    assert hasattr(drain_mod._repo(), "handoff_status")


class TestShellScriptFailFastContract(ShellScriptFailFastContract):
    @pytest.fixture
    def script_source(self):
        return LIB.read_text(encoding="utf-8")


class TestShellScriptLfContract(ShellScriptLfContract):
    @pytest.fixture
    def script_path(self):
        return LIB


FAKES = r'''
docker() {
  echo "docker $*" >> "$LOG"
  case "$*" in
    "compose ps -q --status running bot") echo "${FAKE_BOT_ID:-}" ;;
    *"config --services"*) if [ "${FAKE_HAS_DISPATCHER:-0}" = 1 ]; then printf 'kafka\nalert-dispatcher\n'; fi ;;
    "compose exec"*) cat > /dev/null; return "${FAKE_DRAIN_RC:-0}" ;;
  esac
}
python3() {
  if [ "$2" = --get ]; then v="FAKE_ENV_$3"; echo "${!v:-}"; else echo "python3 $*" >> "$LOG"; fi
}
'''


@pytest.fixture
def shell(tmp_path):
    bash = _working_bash(LIB, tmp_path)
    if bash is None:
        pytest.skip("no bash that can see both the repo and the tmp dir")
    (tmp_path / "drain.py").write_text("print('drain')\n")
    log = tmp_path / "calls.log"
    base_env = {k: v for k, v in os.environ.items()
                if k != "DISPATCHER_DRAIN" and not k.startswith("FAKE_")}

    def _run(call, **env):
        script = (f'. "{LIB.as_posix()}"\n{FAKES}\nrc=0\n{call} || rc=$?\necho "rc=$rc"\n')
        proc = subprocess.run([bash, "-c", script], cwd=tmp_path, capture_output=True, text=True,
                              env={**base_env, "LOG": log.as_posix(), **env}, timeout=30)
        calls = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return proc.stdout.strip().splitlines()[-1], calls, proc.stderr
    return _run


V276_ENV = {"FAKE_ENV_ALERT_DELIVERY": "java", "FAKE_ENV_PLAN_EVENTS_PUBLISH": "on", "FAKE_BOT_ID": "abc"}


def test_drain_pins_python_then_sighups_then_waits(shell):
    rc, calls, _ = shell("dispatcher_drain drain.py", **V276_ENV)
    assert rc == "rc=0"
    assert calls == [
        "python3 scripts/ops/env_set.py ALERT_DELIVERY python",
        "python3 scripts/ops/env_set.py PLAN_EVENTS_PUBLISH off",
        "docker compose ps -q --status running bot",
        "docker compose kill -s HUP bot",
        "docker compose exec -T bot python - --timeout 60",
    ]


def test_a_timed_out_drain_returns_3(shell):
    assert shell("dispatcher_drain drain.py", FAKE_DRAIN_RC="3", **V276_ENV)[0] == "rc=3"


def test_keys_the_env_does_not_carry_are_left_alone(shell):
    _, calls, _ = shell("dispatcher_drain drain.py", FAKE_BOT_ID="abc")
    assert not [c for c in calls if c.startswith("python3")]


def test_a_stopped_bot_cannot_drain_and_stops_the_rollback(shell):
    rc, calls, err = shell("dispatcher_drain drain.py", FAKE_ENV_ALERT_DELIVERY="java")
    assert rc == "rc=3" and "the bot is not running" in err
    assert not [c for c in calls if "exec" in c or "kill" in c]


def test_skip_still_pins_python_but_does_not_wait(shell):
    rc, calls, _ = shell("dispatcher_drain drain.py", DISPATCHER_DRAIN="skip", **V276_ENV)
    assert rc == "rc=0"
    assert "python3 scripts/ops/env_set.py ALERT_DELIVERY python" in calls
    assert not [c for c in calls if c.startswith("docker")]


@pytest.mark.parametrize("defined,stopped", [("1", True), ("0", False)])
def test_stop_only_where_compose_defines_the_dispatcher(shell, defined, stopped):
    _, calls, _ = shell("dispatcher_stop", FAKE_HAS_DISPATCHER=defined)
    assert ("docker compose --profile dispatcher stop alert-dispatcher kafka" in calls) is stopped


def test_the_broker_volume_is_never_removed():
    code = "\n".join(l for l in LIB.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#"))
    for banned in ("down", " rm ", "volume", "-v "):
        assert banned not in code, banned
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_dispatcher_drain.py`
Expected: FAIL at collection — `FileNotFoundError` for `drain_alert_handoffs.py`.

- [ ] **Step 3: Implement `scripts/ops/drain_alert_handoffs.py`**

Module docstring (first line is the argparse description):

```python
"""Wait until no undelivered notify_queue row is handed off to the alert dispatcher (v276).

Runs INSIDE the bot container, piped on stdin, so it works whatever image is running:

    docker compose exec -T bot python - --timeout 60 < scripts/ops/drain_alert_handoffs.py

Exit 0: drained, or the image predates v276 (no handoff_status: nothing can be handed off).
Exit 3: rows still handed off at the bound; they are printed and the caller stops for the
partner. Called by scripts/ops/lib_dispatcher.sh (rollback_to.sh, rollback_code.sh).
"""
```

Constants `DRAINED = 0`, `TIMED_OUT = 3`. Functions, in this order:
- `_repo()`: imports `NotifyQueueRepository` inside the function, and returns `None` on `ImportError` or when the instance has no `handoff_status`.
- `still_handed_off(repo) -> list[dict]`: `repo.list_all(where=queue.c.delivered_at.is_(None))`, importing `manual_close_notify as queue` inside the function, then keeps rows whose `(row.get("payload") or {}).get("handed_off_at")` is truthy.
- `_report(repo, status, out)` prints the header line, `drain: TIMED OUT with {handed_off} row(s) still handed off (in_flight=… held=… oldest_due_s=…)`. It then prints one line per row: `  {event_id} kind={kind} handed_off_at={…} held_until={…} lease_until={…}`.
- `drain(...)` loops. It calls `handoff_status(now=datetime.now(timezone.utc))`. On `handed_off == 0` it prints `drain: no undelivered row is handed off` and returns `DRAINED`. On `clock() >= deadline` (deadline = `clock() + timeout_s`, taken once before the loop) it runs `_report` and returns `TIMED_OUT`. Otherwise it prints `drain: waiting on N handed-off row(s)` and sleeps `interval_s`.
- `main(argv=None)` parses the two float options, prints `drain: this image has no v276 hand-off keys; nothing to drain` and returns `DRAINED` when `_repo()` is None, and otherwise returns `drain(repo, timeout_s=…, interval_s=…)`. It ends with `if __name__ == "__main__": sys.exit(main())`. A script read from stdin runs as `__main__`.

- [ ] **Step 4: Implement `scripts/ops/lib_dispatcher.sh`** (LF)

```bash
#!/usr/bin/env bash
# v276 spec Rollback: drain hand-offs, then stop the dispatcher stack. Sourced from the app
# directory by scripts/ops/rollback_to.sh and scripts/ops/rollback_code.sh:
#   dispatcher_drain <drain_alert_handoffs.py path>  0 drained, 3 still handed off / no bot
#   dispatcher_pin_python                            re-pin the two keys after a restored .env
#   dispatcher_stop                                  stop alert-dispatcher and kafka
# An image older than v276 knows neither handed_off_at nor the nonces, so no row may still
# be handed off when it starts. kafkadata is kept, never removed. DISPATCHER_DRAIN=skip skips
# the wait: a dead bot cannot drain, and the partner then reads notify_queue themselves.
set -euo pipefail

DISPATCHER_DRAIN_TIMEOUT_S="${DISPATCHER_DRAIN_TIMEOUT_S:-60}"

_dispatcher_set_if_present() {   # <key> <value>; a key .env lacks already has this default
  if [ -n "$(python3 scripts/ops/env_set.py --get "$1")" ]; then
    python3 scripts/ops/env_set.py "$1" "$2" >/dev/null
  fi
}

dispatcher_pin_python() {
  _dispatcher_set_if_present ALERT_DELIVERY python
  _dispatcher_set_if_present PLAN_EVENTS_PUBLISH off
}

dispatcher_drain() {
  local rc=0
  dispatcher_pin_python
  if [ "${DISPATCHER_DRAIN:-}" = skip ]; then
    echo "dispatcher_drain: wait skipped (DISPATCHER_DRAIN=skip)" >&2
    return 0
  fi
  if [ -z "$(docker compose ps -q --status running bot 2>/dev/null)" ]; then
    echo "dispatcher_drain: the bot is not running, so no hand-off can drain. Read notify_queue" >&2
    echo "  for undelivered rows whose payload has handed_off_at, then re-run with DISPATCHER_DRAIN=skip." >&2
    return 3
  fi
  docker compose kill -s HUP bot >/dev/null
  docker compose exec -T bot python - --timeout "$DISPATCHER_DRAIN_TIMEOUT_S" < "$1" || rc=$?
  return "$rc"
}

dispatcher_stop() {
  # grep without -q: under pipefail an early exit would fail the writer (SIGPIPE).
  if docker compose --profile dispatcher config --services 2>/dev/null | grep -x alert-dispatcher >/dev/null; then
    docker compose --profile dispatcher stop alert-dispatcher kafka
  fi
}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_dispatcher_drain.py`
Expected: PASS (the shell cases skip only when no bash can see both the repo and the tmp dir).

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/drain_alert_handoffs.py scripts/ops/lib_dispatcher.sh tests/rollback/test_rollback_dispatcher_drain.py
git commit -m "feat(v276): rollback drain for dispatcher hand-offs and the dispatcher shell library"
```
