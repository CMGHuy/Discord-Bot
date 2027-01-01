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
# The DLQ holds a maximum-size alerts.v1 record plus its failure headers, so its limit is higher.
EXPECTED = {
    "alerts.v1": ("3", {"retention.ms": str(7 * DAY_MS), "max.message.bytes": "2097152"}),
    "delivery-results.v1": ("3", {"retention.ms": str(7 * DAY_MS)}),
    "alerts.v1.dlq": ("1", {"retention.ms": str(30 * DAY_MS), "max.message.bytes": "2359296"}),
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
    assert "--add-config retention.ms=2592000000,max.message.bytes=2359296" in dlq


def test_it_waits_for_the_broker_before_creating(run):
    _, lines = run()
    assert "--list" in lines[0]


def test_a_broker_that_never_answers_fails_without_creating(run):
    proc, lines = run(FAKE_LIST_RC="1", KAFKA_INIT_WAIT_TRIES="2")
    assert proc.returncode == 1
    assert "never answered" in proc.stderr
    assert not [l for l in lines if "--create" in l]
