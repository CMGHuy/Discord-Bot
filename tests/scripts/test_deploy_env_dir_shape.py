"""deploy.sh must not fail on a backups/env owned by the container user."""
import pathlib

DEPLOY = pathlib.Path(__file__).resolve().parents[2] / "deploy" / "deploy.sh"


def test_backups_env_is_chmodded_only_by_its_owner():
    lines = [line.strip() for line in DEPLOY.read_text(encoding="utf-8").splitlines()
             if "chmod" in line and "backups/env" in line and not line.strip().startswith("#")]
    assert lines == ["if [ -O backups/env ]; then chmod 700 backups/env; fi"]
