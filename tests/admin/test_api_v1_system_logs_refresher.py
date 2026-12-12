"""V261-19: the refresher log as a third Logs source -- read, raw, clear -- and
the two older sources keeping their exact messages through the helper refactor."""
import pytest

from tests.admin.api_v1_contract import assert_error


@pytest.fixture
def log_files(admin_app, tmp_path, monkeypatch):
    from swingbot import config

    paths = {name: tmp_path / f"{name}.log" for name in ("bot", "admin", "refresher")}
    monkeypatch.setattr(config, "LOG_FILE", str(paths["bot"]))
    monkeypatch.setattr(config, "ADMIN_LOG_FILE", str(paths["admin"]))
    monkeypatch.setattr(config, "REFRESHER_LOG_FILE", str(paths["refresher"]))
    return paths


def test_refresher_source_reads_the_refresher_log(logged_in, log_files):
    log_files["bot"].write_text("BOT LINE\n", encoding="utf-8")
    log_files["refresher"].write_text("REFRESHER LINE\n", encoding="utf-8")
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["source"] == "refresher"
    assert body["path"] == str(log_files["refresher"])
    assert "REFRESHER LINE" in body["content"] and "BOT LINE" not in body["content"]


@pytest.mark.parametrize(("query", "source"), [
    pytest.param("", "bot", id="raw_logs_stay_text_plain"),
    pytest.param("?source=refresher", "refresher", id="refresher_raw_stays_text_plain"),
])
def test_raw_stays_text_plain(logged_in, log_files, query, source):
    """Spec v11. The SPA streams this into a <pre>; JSON would mean escaping every line
    to un-escape it on arrival.

    Merged (v268) from test_system_scan::test_raw_logs_stay_text_plain (the bot log, the
    default source) and test_refresher_raw_stays_text_plain.
    """
    log_files[source].write_text(f"raw {source}\n", encoding="utf-8")
    r = logged_in.get(f"/api/v1/system/logs/raw{query}")
    assert r.mimetype == "text/plain"
    assert r.get_data(as_text=True) == f"raw {source}\n"


def test_delete_clears_only_the_refresher_log(logged_in, log_files):
    for name in log_files:
        log_files[name].write_text(f"{name}\n", encoding="utf-8")
    body = logged_in.delete("/api/v1/system/logs?source=refresher").get_json()
    assert body == {"source": "refresher", "ok": True, "message": "Refresher log file cleared."}
    assert log_files["refresher"].read_text() == ""
    assert log_files["bot"].read_text() == "bot\n" and log_files["admin"].read_text() == "admin\n"


def test_a_missing_refresher_log_is_a_message_not_an_error(logged_in, log_files):
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["content"] == "(no refresher log yet -- the refresher writes here from its next start)"
    r = logged_in.delete("/api/v1/system/logs?source=refresher")
    assert r.status_code == 200
    assert r.get_json()["ok"] is False
    assert r.get_json()["message"] == "Refresher log file doesn't exist yet."


def test_an_empty_refresher_log_says_so(logged_in, log_files):
    log_files["refresher"].write_text("", encoding="utf-8")
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["content"] == "(refresher log file is empty)"


def test_an_unreadable_refresher_log_reports_the_reason(logged_in, log_files, tmp_path, monkeypatch):
    from swingbot import config

    folder = tmp_path / "a-directory"
    folder.mkdir()
    monkeypatch.setattr(config, "REFRESHER_LOG_FILE", str(folder))   # open() raises an OSError
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["content"].startswith("(could not read refresher log file: ")
    cleared = logged_in.delete("/api/v1/system/logs?source=refresher").get_json()
    assert cleared["ok"] is False
    assert cleared["message"].startswith("Could not clear refresher log file: ")


def test_an_unknown_source_names_all_three(logged_in, log_files):
    r = logged_in.get("/api/v1/system/logs?source=nonsense")
    assert_error(r, "invalid", 400)
    assert r.get_json()["error"]["message"] == "source must be one of ['bot', 'admin', 'refresher']"


@pytest.mark.parametrize("source,content,cleared", [
    ("bot", "(no log file yet -- nothing has been logged since this file was created)",
     "Log file doesn't exist yet."),
    ("admin", "(no admin log yet — admin UI activity will appear here after the next page "
              "interaction)", "Admin log file doesn't exist yet."),
])
def test_the_older_sources_keep_their_exact_messages(logged_in, log_files, source, content, cleared):
    body = logged_in.get(f"/api/v1/system/logs?source={source}").get_json()
    assert body["content"] == content
    assert logged_in.delete(f"/api/v1/system/logs?source={source}").get_json()["message"] == cleared


@pytest.mark.parametrize("source,empty,done", [
    ("bot", "(log file is empty)", "Log file cleared."),
    ("admin", "(admin log file is empty)", "Admin log file cleared."),
])
def test_the_older_sources_keep_their_empty_and_cleared_messages(logged_in, log_files, source,
                                                                 empty, done):
    log_files[source].write_text("", encoding="utf-8")
    assert logged_in.get(f"/api/v1/system/logs?source={source}").get_json()["content"] == empty
    assert logged_in.delete(f"/api/v1/system/logs?source={source}").get_json()["message"] == done
