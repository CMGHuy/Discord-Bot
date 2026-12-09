"""v261 V261-1: the process role, the event-log switch and the compose identity."""
import os
import re
from pathlib import Path

import yaml

from swingbot import config

REPO = Path(__file__).resolve().parents[2]

def _field(key):
    [f] = [f for f in config.FIELDS if f.key == key]
    return f

def test_process_role_is_the_stripped_lowercased_compose_value():
    assert config._process_role({"SWINGBOT_CONTAINER": "  Refresher "}) == "refresher"
    assert config._process_role({"SWINGBOT_CONTAINER": "bot"}) == "bot"

def test_process_role_is_local_when_unset_or_blank():
    assert config._process_role({}) == "local"
    assert config._process_role({"SWINGBOT_CONTAINER": "   "}) == "local"

def test_the_module_value_is_read_from_the_process_environment():
    assert config.PROCESS_ROLE == config._process_role(os.environ)

def test_process_role_is_not_a_setting():
    assert all(f.key != "SWINGBOT_CONTAINER" and f.attr != "PROCESS_ROLE" for f in config.FIELDS)
    example = (REPO / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"^SWINGBOT_CONTAINER=", example, re.MULTILINE)

def test_event_paths_sit_under_the_shared_logs_dir(monkeypatch):
    # the autouse sandbox repoints EVENTS_DIR; recompute the real default here
    monkeypatch.undo()
    assert config.EVENTS_DIR == os.path.join(config.LOG_DIR, "events")
    assert config.REFRESHER_LOG_FILE == os.path.join(config.LOG_DIR, "refresher.log")

def test_events_enabled_is_a_hot_checkbox_defaulting_on():
    f = _field("EVENTS_ENABLED")
    assert (f.attr, f.section, f.label) == ("EVENTS_ENABLED", "Scanning & Session", "Event log (logs/events)")
    assert (f.type, f.default, f.hot_reloadable) == ("checkbox", "true", True)
    assert "logs/events" in f.help
    assert isinstance(config.EVENTS_ENABLED, bool)

def test_events_enabled_is_in_env_example_switched_on():
    example = (REPO / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^EVENTS_ENABLED=true$", example, re.MULTILINE)

def test_every_app_service_names_its_container_role():
    services = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    for name in ("bot", "admin", "refresher"):
        assert services[name]["environment"]["SWINGBOT_CONTAINER"] == name
