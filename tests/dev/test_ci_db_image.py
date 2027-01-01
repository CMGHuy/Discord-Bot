"""CI builds the PITR db image, the deploy receives it, and GHCR keeps
every tag long enough for a 30-day rollback (v116 Phase 0)."""
import pathlib

import pytest

yaml = pytest.importorskip("yaml")
WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def test_a_job_builds_the_db_image_from_its_own_inputs():
    job = _load("deploy.yml")["jobs"]["db-image"]
    text = yaml.safe_dump(job)
    assert "Dockerfile.db" in text
    assert "deploy/db/pgbackrest.conf" in text
    assert "pgcfg-" in text
    # Immutable once pushed: an existing tag is never rebuilt over.
    assert "docker manifest inspect" in text


def test_the_deploy_waits_for_and_passes_the_db_image():
    deploy = _load("deploy.yml")["jobs"]["deploy"]
    assert "db-image" in deploy["needs"]
    step = deploy["steps"][0]
    assert "SWING_BOT_DB_IMAGE" in step["with"]["envs"]
    assert step["env"]["SWING_BOT_DB_IMAGE"] == "${{ needs.db-image.outputs.image }}"
    assert "hold" in deploy["needs"]
    assert step["name"] == "Deploy over SSH"   # the hold is a job of its own, not a step here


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


def test_the_db_image_is_linked_to_the_repo_so_ghcr_can_prune_it():
    text = (WORKFLOWS.parents[1] / "Dockerfile.db").read_text(encoding="utf-8")
    assert "org.opencontainers.image.source=" in text


def test_every_backend_suite_runs_the_test_database():
    # One matrix job covers every suite in tests/suites.toml, so one service block does.
    job = _load("deploy.yml")["jobs"]["backend-test"]
    assert job["services"]["db-test"]["image"] == "postgres:18-alpine"


def test_backend_tests_reach_the_db_test_service():
    """v260 B6: without this every DB test skipped in CI and the job stayed green."""
    job = _load("deploy.yml")["jobs"]["backend-test"]
    assert job["env"]["TEST_DATABASE_URL"] == (
        "postgresql+psycopg://swingbot:swingbot@127.0.0.1:55432/swingbot_test")
    assert job["services"]["db-test"]["ports"] == ["55432:5432"]


def test_backend_tests_write_junit_and_run_the_skip_guard():
    steps = _load("deploy.yml")["jobs"]["backend-test"]["steps"]
    by_name = {step.get("name", ""): step for step in steps}
    test_step = by_name["Test suite (${{ matrix.suite }})"]
    assert '--junitxml "junit-${{ matrix.suite }}.xml"' in test_step["run"]
    guard = by_name["DB skip guard (${{ matrix.suite }})"]
    assert guard["if"] == "success() || failure()"
    assert guard["run"] == ("python scripts/dev/ci_skip_guard.py "
                            "junit-${{ matrix.suite }}.xml --suite ${{ matrix.suite }}")
    assert steps.index(guard) == steps.index(test_step) + 1
