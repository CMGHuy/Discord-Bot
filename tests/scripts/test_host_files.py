"""v264: host files kept in the repo, installed by hetzner-setup.sh and
documented in DEPLOY_HETZNER.md (spec "Host files, installed and documented")."""
import configparser
import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
HOST = REPO / "deploy" / "host"
LOGROTATE = HOST / "logrotate-swing-bot"
JOURNALD = HOST / "journald-swing-bot.conf"
SETUP = REPO / "deploy" / "hetzner-setup.sh"
DEPLOY = REPO / "deploy" / "deploy.sh"
DOC = REPO / "docs" / "deploy" / "DEPLOY_HETZNER.md"
LOGS = ("restic.log", "pitr_backup.log", "pitr_verify.log", "backup.log",
        "*_cron.log", "heartbeat_watch.log")


def _code_lines(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]


def _paths_and_directives():
    lines = _code_lines(LOGROTATE)
    brace = lines.index("{")
    assert lines[-1] == "}"
    return lines[:brace], lines[brace + 1:-1]


@pytest.mark.parametrize("path", [LOGROTATE, JOURNALD])
def test_host_files_are_lf(path):
    assert b"\r" not in path.read_bytes()


def test_logrotate_names_exactly_the_spec_logs():
    paths, _ = _paths_and_directives()
    assert paths == [f"/opt/swing-bot/logs/{name}" for name in LOGS]


def test_logrotate_policy_is_weekly_keep_8_compressed_copytruncate():
    _, directives = _paths_and_directives()
    assert {"weekly", "rotate 8", "compress", "copytruncate"} <= set(directives)
    assert {"missingok", "notifempty", "su root root"} <= set(directives)
    # copytruncate keeps every writer's open path valid: no create, no signal.
    assert not any(d.startswith(("create", "postrotate", "daily", "monthly")) for d in directives)


def test_journald_drop_in_caps_the_journal_at_200m():
    parser = configparser.ConfigParser()
    parser.optionxform = str
    parser.read_string(JOURNALD.read_text(encoding="utf-8"))
    assert parser.sections() == ["Journal"]
    assert dict(parser["Journal"]) == {"SystemMaxUse": "200M"}


def test_setup_installs_both_files_after_the_clone():
    text = SETUP.read_text(encoding="utf-8")
    lines = [
        'install -m 0644 "$APP_DIR/deploy/host/logrotate-swing-bot" /etc/logrotate.d/swing-bot',
        "install -d -m 0755 /etc/systemd/journald.conf.d",
        'install -m 0644 "$APP_DIR/deploy/host/journald-swing-bot.conf" '
        "/etc/systemd/journald.conf.d/swing-bot.conf",
        "systemctl restart systemd-journald",
    ]
    for line in lines:
        assert line in text, line
    assert text.index('git clone "$REPO_URL" "$APP_DIR"') < text.index(lines[0])


def test_deploy_prunes_the_build_cache_beside_the_image_prune():
    text = DEPLOY.read_text(encoding="utf-8")
    image = text.index("\ndocker image prune -f\n")
    builder = next(l for l in text.splitlines() if l.startswith("docker builder prune"))
    assert builder.startswith("docker builder prune --keep-storage 1GB -f ||")
    assert "WARNING" in builder and builder.rstrip().endswith(">&2")
    assert text.index(builder) > image


def test_the_doc_records_install_resource_watch_and_undo():
    text = DOC.read_text(encoding="utf-8")
    for needle in ("/etc/logrotate.d/swing-bot", "/etc/systemd/journald.conf.d/swing-bot.conf",
                   "logrotate -d /etc/logrotate.d/swing-bot", "docker builder prune --keep-storage 1GB -f",
                   "logs/resource_watch.state", "scripts/ops/resource_watch.py",
                   "legacy-data-2026-12.tar.gz", "**Resource watch (v264).**", "**Host files (v264).**"):
        assert needle in text, needle


def test_the_undo_steps_sit_in_the_rolling_back_section():
    text = DOC.read_text(encoding="utf-8")
    start = text.index("\n## Rolling back\n")
    undo = text.index("\n### Undoing the v264 host guardrails\n")
    end = text.index("\n### After every deploy or rollback: check the slash-command sync\n")
    assert start < undo < end
    section = text[undo:end]
    assert "rm /etc/logrotate.d/swing-bot" in section
    assert "rm /etc/systemd/journald.conf.d/swing-bot.conf" in section
    assert "rollback_to.sh" in section
