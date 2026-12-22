"""v276: the local-only Kafka test lane (spec § Testing, Suites)."""
import configparser
import pathlib
import re

import pytest

from scripts.dev import ci_skip_guard
from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[2]
REASON = "KAFKA_TEST_BOOTSTRAP not set: local-only broker test"


def test_kafka_marker_is_registered():
    ini = configparser.ConfigParser(interpolation=None)  # pytest.ini holds a bare %
    ini.read(REPO / "pytest.ini", encoding="utf-8")
    markers = [line.split(":")[0].strip() for line in ini["pytest"]["markers"].splitlines()]
    assert "kafka" in markers


@pytest.mark.parametrize("package", ["confluent-kafka", "jsonschema"])
def test_dependency_is_pinned_exactly(package):
    text = (REPO / "requirements.txt").read_text(encoding="utf-8")
    assert re.search(rf"^{re.escape(package)}==\d+\.\d+(\.\d+)?$", text, re.MULTILINE)


def test_dependencies_import_with_the_api_the_plan_uses():
    import confluent_kafka
    import jsonschema
    assert hasattr(confluent_kafka, "Producer") and hasattr(confluent_kafka, "Consumer")
    assert hasattr(jsonschema, "Draft202012Validator")


def test_fixture_skips_without_a_bootstrap(monkeypatch, request):
    monkeypatch.delenv("KAFKA_TEST_BOOTSTRAP", raising=False)
    monkeypatch.setattr(config, "KAFKA_TEST_BOOTSTRAP", "", raising=False)
    with pytest.raises(pytest.skip.Exception, match=re.escape(REASON)):
        request.getfixturevalue("kafka_bootstrap")


def test_fixture_returns_the_environment_bootstrap(monkeypatch, request):
    monkeypatch.setenv("KAFKA_TEST_BOOTSTRAP", " localhost:29092 ")
    assert request.getfixturevalue("kafka_bootstrap") == "localhost:29092"


def test_fixture_falls_back_to_the_config_value(monkeypatch, request):
    monkeypatch.delenv("KAFKA_TEST_BOOTSTRAP", raising=False)
    monkeypatch.setattr(config, "KAFKA_TEST_BOOTSTRAP", "localhost:29092", raising=False)
    assert request.getfixturevalue("kafka_bootstrap") == "localhost:29092"


def test_a_kafka_skip_is_not_counted_as_a_database_skip(tmp_path):
    assert ci_skip_guard.DB_SKIP_MARKER not in REASON
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite><testcase name="t">'
        f'<skipped message="{REASON}"/></testcase></testsuite>', encoding="utf-8")
    assert ci_skip_guard.db_skip_counts(str(junit)) == (0, 1)


def test_testing_cost_documents_the_lane():
    text = (REPO / "docs/claude/testing-cost.md").read_text(encoding="utf-8")
    assert "## Local-only broker tests (`kafka` marker, v276)" in text
    assert "KAFKA_TEST_BOOTSTRAP=localhost:29092" in text
    assert "127.0.0.1:29092:29092" in text
