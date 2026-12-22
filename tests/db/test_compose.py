"""Pins the database service's security and startup dependencies."""
import pathlib
import re

import pytest

yaml = pytest.importorskip("yaml")
COMPOSE = pathlib.Path(__file__).resolve().parents[2] / "docker-compose.yml"


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_db_service_runs_the_pgbackrest_image_with_a_named_volume(compose):
    db = compose["services"]["db"]
    assert db["image"] == "${SWING_BOT_DB_IMAGE:-swing-bot-db:local}"
    assert db["build"] == {"context": ".", "dockerfile": "Dockerfile.db"}
    assert "pgdata" in compose["volumes"]
    assert any(volume.startswith("pgdata:") for volume in db["volumes"])
    assert "ports" not in db


def test_db_archives_wal_into_the_host_pitr_repo(compose):
    db = compose["services"]["db"]
    assert "./backups/pitr:/var/lib/pgbackrest" in db["volumes"]
    command = " ".join(db["command"])
    # Off unless production's .env says on: a dev box or CI with no stanza
    # would otherwise pile WAL up on its own disk.
    assert "archive_mode=${PG_ARCHIVE_MODE:-off}" in command
    assert "archive_command=pgbackrest --stanza=swingbot archive-push %p" in command
    assert "archive_timeout=300" in command


def test_the_test_database_stays_plain_postgres(compose):
    assert compose["services"]["db-test"]["image"] == "postgres:18-alpine"


def test_db_healthcheck_uses_pg_isready(compose):
    assert any("pg_isready" in str(part) for part in compose["services"]["db"]["healthcheck"]["test"])


@pytest.mark.parametrize("service", ["bot", "admin"])
def test_application_services_wait_for_a_healthy_database(compose, service):
    assert compose["services"][service]["depends_on"]["db"] == {
        "condition": "service_healthy"
    }


def test_every_published_port_binds_to_loopback(compose):
    # Docker-published ports bypass UFW: anything not on 127.0.0.1 is public.
    published = [
        (name, port)
        for name, service in compose["services"].items()
        for port in service.get("ports", [])
    ]
    assert ("admin", "127.0.0.1:${ADMIN_PORT:-1234}:${ADMIN_PORT:-1234}") in published
    assert all(str(port).startswith("127.0.0.1:") for _, port in published), published


def test_admin_writes_env_versions_into_the_host_backups(compose):
    assert "./backups/env:/app/backups/env" in compose["services"]["admin"]["volumes"]


DEPLOY = COMPOSE.parent / "deploy" / "deploy.sh"


def test_refresher_runs_its_own_entry_point_off_the_bot_image(compose):
    bot, refresher = compose["services"]["bot"], compose["services"]["refresher"]
    assert refresher["image"] == bot["image"]
    assert refresher["command"] == ["python", "-m", "swingbot.refresher"]
    assert refresher["container_name"] == "swing-refresher"
    assert refresher["restart"] == "unless-stopped"
    assert refresher["env_file"] == bot["env_file"]
    assert refresher["healthcheck"]["test"] == bot["healthcheck"]["test"]


def test_refresher_mounts_exactly_the_bot_state(compose):
    # Same daily-cache volume as bot and admin (spec Operations): the FX pair
    # files it refreshes, and the bars v204's snapshot job will read.
    assert compose["services"]["refresher"]["volumes"] == compose["services"]["bot"]["volumes"]


def test_refresher_is_capped_and_never_built_or_published(compose):
    refresher = compose["services"]["refresher"]
    assert refresher["cpus"] == "0.5" and refresher["mem_limit"] == "1g"
    assert "build" not in refresher and "ports" not in refresher


def test_deploy_verifies_the_refresher_runs_the_pulled_image():
    src = DEPLOY.read_text(encoding="utf-8")
    # v201: the list is probed (refresher only when the image has the module)
    assert 'SERVICES="bot admin refresher"' in src
    assert "for svc in $SERVICES; do" in src
    assert "for svc in bot admin; do" not in src


_UNITS = {"b": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}

# v264 (spec "Soft memory limits"): ceilings, not reservations. db is 768m, not
# 512m: pgbackrest archive-push and the backups run inside its cgroup, and an
# OOM kill there halts every store write. V264-18 may raise it after measuring.
MEMORY = {
    "bot": ("1400m", "700m"),
    "admin": ("1100m", "750m"),
    "db": ("768m", "200m"),
    "refresher": ("1g", "400m"),
}


def _size_bytes(text: str) -> int:
    """Compose's byte notation ('1g', '1400m', '512k', '1024') as bytes."""
    value = str(text).strip().lower()
    if value[-1:] in _UNITS:
        return int(float(value[:-1]) * _UNITS[value[-1]])
    return int(value)


@pytest.mark.parametrize("text,expected", [
    ("1g", 1024 ** 3), ("1400m", 1400 * 1024 ** 2), ("512k", 512 * 1024),
    ("1024", 1024), ("700M", 700 * 1024 ** 2),
])
def test_size_bytes_reads_compose_notation(text, expected):
    assert _size_bytes(text) == expected


@pytest.mark.parametrize("service", sorted(MEMORY))
def test_every_long_running_service_has_its_memory_pair(compose, service):
    limit, reservation = MEMORY[service]
    spec = compose["services"][service]
    assert (str(spec["mem_limit"]), str(spec["mem_reservation"])) == (limit, reservation)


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


BROKER_ENV = {
    "KAFKA_HEAP_OPTS": "-Xmx256m -Xms256m",
    "KAFKA_JVM_PERFORMANCE_OPTS": "-XX:+UseSerialGC -XX:MaxDirectMemorySize=64m",
    "KAFKA_NUM_NETWORK_THREADS": "1",
    "KAFKA_NUM_IO_THREADS": "2",
    "KAFKA_LOG_SEGMENT_BYTES": "67108864",
    "KAFKA_AUTO_CREATE_TOPICS_ENABLE": "false",
    "KAFKA_PROCESS_ROLES": "broker,controller",
    "KAFKA_LOG_DIRS": "/var/lib/kafka/data",
}


def test_the_broker_is_slim_single_node_kraft(compose):
    kafka = compose["services"]["kafka"]
    assert kafka["image"] == "apache/kafka:4.1.1"
    assert kafka["container_name"] == "swing-kafka" and kafka["cpus"] == "0.5"
    env = {key: str(value) for key, value in kafka["environment"].items()}
    assert {key: env.get(key) for key in BROKER_ENV} == BROKER_ENV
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
