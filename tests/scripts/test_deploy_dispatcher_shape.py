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


def test_a_dispatcher_failure_is_reported_only_after_the_app_deploy_is_recorded_and_verified(src):
    assert UP + " || DISPATCHER_UP_FAILED=1\n" in src
    assert src.index("DISPATCHER_UP_FAILED=0") < src.index(UP)
    end = src.index('if [ "$DISPATCHER_UP_FAILED" = 1 ]')
    assert src.index("==> Recording this deploy") < end
    assert src.index('if [ -z "$MISMATCH" ]; then') < end < src.index("==> Done.")
    assert "exit 1" in src[end:src.index("==> Done.")]


def test_no_other_dispatcher_command_can_abort_after_the_switch(src):
    assert ('env_set.py ALERT_DISPATCHER_IMAGE "$DISPATCHER_IMAGE" || DISPATCHER_PIN_FAILED=1\n') in src
    assert 'if [ "$DISPATCHER_PIN_FAILED" = 1 ]' in src[src.index('if [ -z "$MISMATCH" ]; then'):]
    assert 'if [ "$DISPATCHER_ON" = 1 ] && [ "$DISPATCHER_UP_FAILED" = 0 ]; then' in src
    start = src.index("DISPATCHER_WANT=$(")
    block = src[start:src.index('if [ -z "$MISMATCH" ]; then')]
    assert '|| DISPATCHER_WANT="unknown"' in block and '|| GOT="none"' in block


def test_the_script_parses(tmp_path):
    bash = _working_bash(SCRIPT, tmp_path)
    if bash is None:
        pytest.skip("no bash that can see the repo")
    assert subprocess.run([bash, "-n", SCRIPT.as_posix()], capture_output=True).returncode == 0
