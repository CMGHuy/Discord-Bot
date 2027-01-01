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


def test_the_deploy_waits_for_the_dispatcher_job_but_never_requires_it():
    deploy = _load("deploy.yml")["jobs"]["deploy"]
    assert "alert-dispatcher" in deploy["needs"]          # ordering: it runs after that job ends
    assert "needs.alert-dispatcher" not in deploy["if"]   # success, failure or skipped all deploy
    assert "always()" in deploy["if"] and "!cancelled()" in deploy["if"]


def test_the_deploy_passes_the_dispatcher_image_only_from_a_job_that_succeeded():
    # A job that failed after its tag step still has the output, so the result is checked too.
    step = _load("deploy.yml")["jobs"]["deploy"]["steps"][0]
    assert "ALERT_DISPATCHER_IMAGE" in step["with"]["envs"].split(",")
    assert step["env"]["ALERT_DISPATCHER_IMAGE"] == (
        "${{ needs.alert-dispatcher.result == 'success' && needs.alert-dispatcher.outputs.image || '' }}")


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
