"""v201: deploy.sh must not start or verify the refresher on an image without it."""
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def src():
    return (ROOT / "deploy" / "deploy.sh").read_text(encoding="utf-8")


def test_the_image_is_probed_for_the_refresher_module(src):
    assert 'import swingbot.refresher' in src and '"$IMAGE"' in src.split("import swingbot.refresher")[0][-200:]


@pytest.mark.parametrize(("present", "absent"), [
    pytest.param("docker compose up -d --no-build --wait $SERVICES", "docker compose up -d --no-build --wait\n",
                 id="up_starts_only_the_probed_services"),
    pytest.param("for svc in $SERVICES; do", "for svc in bot admin refresher",
                 id="verification_iterates_the_probed_services"),
])
def test_only_the_probed_services(src, present, absent):
    """Merged (v268) from test_up_starts_only_the_probed_services and
    test_verification_iterates_the_probed_services."""
    assert present in src
    assert absent not in src


def test_the_probe_runs_before_the_services_start(src):
    assert src.index("import swingbot.refresher") < src.index("up -d --no-build --wait $SERVICES")


def test_a_notice_is_printed_when_the_refresher_is_skipped(src):
    assert "rolling back past v201" in src.lower()
