"""rollback_to.sh's step order (spec section rollback_to.sh). The real restore is
proven by the V116-10 drill; this pins the order an edit could break."""
import pathlib

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "ops" / "rollback_to.sh"


@pytest.fixture(scope="module")
def src():
    return SCRIPT.read_text(encoding="utf-8")


def test_the_steps_run_in_the_spec_order(src):
    markers = [
        "pitr_resolve.py",                                 # 1 + 3 refuse / resolve
        'if [ "$DRY_RUN" = 1 ]',                           # --dry-run stops here
        "if ! dispatcher_drain scripts/ops/drain_alert_handoffs.py; then",   # v276: drain first
        "--type=diff backup",                              # 2 checkpoint of now
        "scripts/ops/restic_hourly.sh",
        "\ndispatcher_stop || ",                           # v276: the dispatcher stack, then
        "docker compose stop bot admin refresher",                   # 4
        "restic restore",                                  # 5
        'cat "$env_file" > .env',                          # 6 (in place)
        "\ndispatcher_pin_python",                         # v276: never java after a restore
        "env_set.py SWING_BOT_IMAGE",
        "--type=time",                                     # 7
        "scan_paused",                                     # 8 pause before start
        "docker compose up -d --no-build --wait $SERVICES",  # 9
    ]
    positions = [src.index(marker) for marker in markers]
    assert positions == sorted(positions)


def test_the_dispatcher_library_is_sourced_from_the_tree_before_any_step(src):
    source = ". scripts/ops/lib_dispatcher.sh"
    assert source in src
    assert src.index("cd /opt/swing-bot") < src.index(source) < src.index("pitr_resolve.py")


def test_an_undrained_hand_off_stops_the_rollback_with_exit_3(src):
    start = src.index("if ! dispatcher_drain")
    block = src[start:src.index("\nfi\n", start)]
    assert "exit 3" in block and "DISPATCHER_DRAIN=skip" in block
    assert 'stopped: hand-offs not drained" >> "$LOG"' in block


@pytest.mark.parametrize("call", ["dispatcher_stop", "dispatcher_pin_python"])
def test_a_failing_dispatcher_step_stops_the_rollback_and_is_logged(src, call):
    start = src.index(f"\n{call} || {{")
    block = src[start:src.index("\n}\n", start)]
    assert "STOP:" in block and "exit 1" in block and '>> "$LOG"' in block


def test_a_failure_after_the_writers_stopped_names_the_skip(src):
    start = src.index("\non_exit() {")
    body = src[start:src.index("\n}\n", start)]
    assert 'rm -rf "$WORK"' in body and "DISPATCHER_DRAIN=skip" in body
    assert "trap on_exit EXIT" in src
    order = ["if ! dispatcher_drain", "\nSTOPPED=1", "docker compose stop bot admin refresher"]
    positions = [src.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "DISPATCHER_DRAIN=skip" in src[:src.index("set -euo pipefail")]


def test_the_broker_volume_survives_the_rollback(src):
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    assert "kafkadata" not in code   # named only in comments: nothing removes it
    assert "down" not in code and "volume rm" not in code


def test_the_restore_promotes_and_uses_delta(src):
    assert "--delta" in src and "--target-action=promote" in src


def test_images_must_still_be_on_ghcr_before_anything_stops(src):
    assert src.index("docker manifest inspect") < src.index("docker compose stop bot admin refresher")


def test_it_logs_every_rollback_and_never_sed(src):
    assert "logs/rollback.log" in src
    assert "sed -i" not in src
    assert "set -euo pipefail" in src
    assert b"\r" not in SCRIPT.read_bytes()


MONITOR_KEY_SQL = "UPDATE bot_heartbeat SET doc = doc - 'monitor' WHERE key = 'bot'"
DEPLOY_DOC = SCRIPT.parents[2] / "docs" / "deploy" / "DEPLOY_HETZNER.md"


def test_it_reminds_to_clear_the_v184_monitor_key_after_the_restart(src):
    """v184 spec section 3: a stale `monitor` key reads monitor_stale for good."""
    assert "REMINDER (v184)" in src and MONITOR_KEY_SQL in src
    start = src.index("docker compose up -d --no-build --wait $SERVICES")
    paused = src.index("Scanning is PAUSED")
    reminder = src.index("REMINDER (v184)")
    finished = src.index('rollback to $TARGET finished')
    assert start < paused < reminder < finished


def test_the_deploy_doc_names_the_key_removal_in_both_rollback_sections():
    doc = DEPLOY_DOC.read_text(encoding="utf-8")
    image = doc.split("\n## Rolling back\n", 1)[1].split("\n### After every deploy or rollback", 1)[0]
    pitr = doc.split("\n### Point-in-time rollback\n", 1)[1].split("\n**Backups.**", 1)[0]
    assert MONITOR_KEY_SQL in image
    assert "not_deployed" in image and "monitor_stale" in image
    assert "REMINDER (v184)" in pitr and "Rolling back" in pitr


def test_the_refresher_starts_only_if_the_target_image_has_it(src):
    probe = src.index('-c "import swingbot.refresher"')
    assert src.index("scan_paused") < probe < src.index(
        "docker compose up -d --no-build --wait $SERVICES")
    assert 'SERVICES="bot admin"' in src and 'SERVICES="bot admin refresher"' in src


def _paragraph(doc: str, opening: str) -> str:
    """The bold-led paragraph group under `## Rolling back` that starts with `opening`."""
    image = doc.split("\n## Rolling back\n", 1)[1].split("\n### After every deploy or rollback", 1)[0]
    return image.split(opening, 1)[1].split("\n**Rolling back past", 1)[0]


def test_the_deploy_doc_rolls_back_past_v275_by_dumping_the_credit_tables_first():
    """v275 (spec v274 B8): the downgrade drops the profile and CV, so dump, downgrade, restore."""
    doc = DEPLOY_DOC.read_text(encoding="utf-8")
    assert doc.index("**Rolling back past v275") < doc.index("**Rolling back past v255")
    text = _paragraph(doc, "**Rolling back past v275")
    dump = text.index("pg_dump -U swingbot -d swingbot -Fc -t credit_profile -t credit_cv")
    downgrade = text.index("alembic downgrade <that down_revision>")
    restore = text.index("pg_restore -U swingbot -d swingbot --data-only")
    assert dump < downgrade < restore
    assert "v275_001_credit.py" in text and "ROLLBACK_SAFE" in text
    assert "scans safe" in text and "unsafe" not in text   # /rollback crosses v275_001
    assert "scripts/ops/ssh-hetzner.sh" in text and "$(" not in text
