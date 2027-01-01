"""v276 spec Rollback: drain hand-offs before the dispatcher stops. The Python half runs
against a fake queue; the shell half runs under bash with docker and python3 replaced by
shell functions that log their arguments."""
import builtins
import importlib.util
import io
import os
import pathlib
import subprocess

import pytest

from tests._contracts.shell_script_fail_fast_contract import ShellScriptFailFastContract
from tests._contracts.shell_script_lf_contract import ShellScriptLfContract
from tests.scripts.conftest import _working_bash

OPS = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "ops"
LIB = OPS / "lib_dispatcher.sh"
spec = importlib.util.spec_from_file_location("drain_alert_handoffs", OPS / "drain_alert_handoffs.py")
drain_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drain_mod)


def _status(n):
    return {"handed_off": n, "in_flight": n, "held": 0, "oldest_due_s": None}


class FakeRepo:
    def __init__(self, counts, rows=()):
        self.counts, self.rows, self.calls = list(counts), list(rows), 0

    def handoff_status(self, *, now, conn=None):
        assert now.tzinfo is not None
        self.calls += 1
        return _status(self.counts.pop(0) if len(self.counts) > 1 else self.counts[0])

    def list_all(self, *, where=None, **_):
        return self.rows


class Clock:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def _drain(repo, clock, timeout=60):
    out = io.StringIO()
    rc = drain_mod.drain(repo, timeout_s=timeout, interval_s=2, clock=clock, sleep=clock.sleep, out=out)
    return rc, out.getvalue()


def test_one_zero_is_not_enough_the_settle_window_outlasts_the_relay():
    clock = Clock()
    assert _drain(FakeRepo([0]), clock)[0] == 0
    assert drain_mod.SETTLE_S >= 35 and clock.t >= drain_mod.SETTLE_S


def test_it_polls_until_the_last_hand_off_clears():
    clock = Clock()
    rc, out = _drain(FakeRepo([2, 1, 0]), clock)
    assert rc == 0 and set(clock.sleeps) == {2}
    assert clock.t >= 4 + drain_mod.SETTLE_S
    assert "no undelivered row is handed off" in out


def test_a_late_publish_resets_the_settle_window():
    clock = Clock()
    assert _drain(FakeRepo([0, 1, 0]), clock)[0] == 0
    assert clock.t >= 4 + drain_mod.SETTLE_S


def test_rows_clearing_at_the_bound_still_get_the_whole_settle_window():
    clock = Clock()
    assert _drain(FakeRepo([1] * 30 + [0]), clock)[0] == 0
    assert clock.t >= 60 + drain_mod.SETTLE_S


def test_hand_offs_that_keep_coming_back_exit_3():
    clock = Clock()
    rc, out = _drain(FakeRepo([0, 1] * 60 + [0]), clock)
    assert rc == 3 and "TIMED OUT" in out
    assert clock.t <= 60 + drain_mod.SETTLE_S + 2


def test_an_undelivered_direct_once_row_holds_the_drain():
    """Published, but the hand_off write failed: no handed_off_at, only the mark."""
    rows = [{"event_id": "ev-3", "kind": "alert", "lease_until": None, "payload": {"direct_once": True}}]
    clock = Clock()
    rc, out = _drain(FakeRepo([0], rows), clock, timeout=10)
    assert rc == 3
    assert "TIMED OUT with 1 row(s) still handed off" in out
    assert "ev-3 kind=alert" in out and "direct_once=True" in out


def test_a_row_still_handed_off_at_the_bound_is_reported_and_exits_3():
    rows = [
        {"event_id": "ev-1", "kind": "alert", "lease_until": "L",
         "payload": {"handed_off_at": "2026-12-17T14:00:00+00:00", "held_until": "2026-12-17T14:05:00+00:00"}},
        {"event_id": "ev-2", "kind": "trade_closed", "lease_until": None, "payload": {}},
    ]
    clock = Clock()
    rc, out = _drain(FakeRepo([1], rows), clock, timeout=10)
    assert rc == 3 and sum(clock.sleeps) >= 10
    assert "TIMED OUT with 1 row(s) still handed off" in out
    assert "ev-1 kind=alert handed_off_at=2026-12-17T14:00:00+00:00" in out
    assert "held_until=2026-12-17T14:05:00+00:00" in out
    assert "ev-2" not in out   # never handed off: not part of the drain


def test_an_image_without_v276_keys_has_nothing_to_drain(monkeypatch, capsys):
    monkeypatch.setattr(drain_mod, "_repo", lambda: None)
    assert drain_mod.main([]) == 0
    assert "no v276 hand-off keys" in capsys.readouterr().out


def test_main_passes_the_bound_and_the_interval(monkeypatch):
    seen = {}
    monkeypatch.setattr(drain_mod, "_repo", lambda: "repo")
    monkeypatch.setattr(drain_mod, "drain", lambda repo, **kw: seen.update(kw, repo=repo) or 3)
    assert drain_mod.main(["--timeout", "5", "--interval", "0.5"]) == 3
    assert seen == {"repo": "repo", "timeout_s": 5.0, "interval_s": 0.5}
    assert drain_mod.main.__defaults__ == (None,)


QUEUE_MODULE = "swingbot.core.db.repositories.notify_queue"


def _fail_queue_import(monkeypatch, error):
    real = builtins.__import__

    def fake(name, *args, **kwargs):
        if name == QUEUE_MODULE:
            raise error
        return real(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", fake)


def test_a_missing_queue_module_means_an_old_image(monkeypatch):
    _fail_queue_import(monkeypatch, ModuleNotFoundError("gone", name=QUEUE_MODULE))
    assert drain_mod._repo() is None


@pytest.mark.parametrize("error", [ModuleNotFoundError("no driver", name="psycopg"),
                                   ImportError("cannot import name", name=QUEUE_MODULE)])
def test_any_other_import_error_is_not_an_old_image(monkeypatch, error):
    _fail_queue_import(monkeypatch, error)
    with pytest.raises(type(error)):   # uncaught in the piped script: non-zero exit
        drain_mod.main([])


def test_this_tree_has_the_v276_repository():
    assert hasattr(drain_mod._repo(), "handoff_status")


class TestShellScriptFailFastContract(ShellScriptFailFastContract):
    @pytest.fixture
    def script_source(self):
        return LIB.read_text(encoding="utf-8")


class TestShellScriptLfContract(ShellScriptLfContract):
    @pytest.fixture
    def script_path(self):
        return LIB


FAKES = r'''
docker() {
  echo "docker $*" >> "$LOG"
  case "$*" in
    "ps -a"*) [ -z "${FAKE_PS_RC:-}" ] || return "$FAKE_PS_RC"
      printf '%s\n' swing-bot ${FAKE_CONTAINERS:-} ;;
    "compose ps -q --status running bot") echo "${FAKE_BOT_ID:-}" ;;
    "compose kill"*) return "${FAKE_HUP_RC:-0}" ;;
    *"config --services"*) [ -z "${FAKE_CONFIG_RC:-}" ] || return "$FAKE_CONFIG_RC"
      if [ "${FAKE_HAS_DISPATCHER:-0}" = 1 ]; then printf 'kafka\nalert-dispatcher\n'; fi ;;
    "compose exec"*) cat > /dev/null; return "${FAKE_DRAIN_RC:-0}" ;;
  esac
}
python3() {
  if [ "$2" = --get ]; then v="FAKE_ENV_$3"; echo "${!v:-}"; return "${FAKE_GET_RC:-0}"
  else echo "python3 $*" >> "$LOG"; return "${FAKE_SET_RC:-0}"; fi
}
'''


@pytest.fixture
def shell(tmp_path):
    bash = _working_bash(LIB, tmp_path)
    if bash is None:
        pytest.skip("no bash that can see both the repo and the tmp dir")
    (tmp_path / "drain.py").write_text("print('drain')\n")
    log = tmp_path / "calls.log"
    base_env = {k: v for k, v in os.environ.items()
                if k != "DISPATCHER_DRAIN" and not k.startswith("FAKE_")}

    def _run(call, **env):
        script = (f'. "{LIB.as_posix()}"\n{FAKES}\nrc=0\n{call} || rc=$?\necho "rc=$rc"\n')
        proc = subprocess.run([bash, "-c", script], cwd=tmp_path, capture_output=True, text=True,
                              env={**base_env, "LOG": log.as_posix(), **env}, timeout=30)
        calls = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return proc.stdout.strip().splitlines()[-1], calls, proc.stderr
    return _run


V276_ENV = {"FAKE_ENV_ALERT_DELIVERY": "java", "FAKE_ENV_PLAN_EVENTS_PUBLISH": "on", "FAKE_BOT_ID": "abc"}


def test_drain_pins_python_then_sighups_then_waits(shell):
    rc, calls, _ = shell("dispatcher_drain drain.py", **V276_ENV)
    assert rc == "rc=0"
    assert calls == [
        "python3 scripts/ops/env_set.py ALERT_DELIVERY python",
        "python3 scripts/ops/env_set.py PLAN_EVENTS_PUBLISH off",
        "docker compose ps -q --status running bot",
        "docker compose kill -s HUP bot",
        "docker compose exec -T bot python - --timeout 60",
    ]


def test_a_timed_out_drain_returns_3(shell):
    assert shell("dispatcher_drain drain.py", FAKE_DRAIN_RC="3", **V276_ENV)[0] == "rc=3"


def test_keys_the_env_does_not_carry_are_left_alone(shell):
    _, calls, _ = shell("dispatcher_drain drain.py", FAKE_BOT_ID="abc")
    assert not [c for c in calls if c.startswith("python3")]


def test_a_stopped_bot_cannot_drain_and_stops_the_rollback(shell):
    rc, calls, err = shell("dispatcher_drain drain.py", FAKE_ENV_ALERT_DELIVERY="java")
    assert rc == "rc=3" and "the bot is not running" in err
    assert not [c for c in calls if "exec" in c or "kill" in c]


def test_skip_still_pins_python_but_does_not_wait(shell):
    rc, calls, _ = shell("dispatcher_drain drain.py", DISPATCHER_DRAIN="skip", **V276_ENV)
    assert rc == "rc=0"
    assert "python3 scripts/ops/env_set.py ALERT_DELIVERY python" in calls
    assert not [c for c in calls if c.startswith("docker")]


@pytest.mark.parametrize("failure", ["FAKE_GET_RC", "FAKE_SET_RC"])
@pytest.mark.parametrize("drain_env", ["", "skip"])
def test_a_failed_env_pin_stops_the_drain(shell, failure, drain_env):
    """Callers use `dispatcher_drain ... || ...`, where bash ignores set -e inside the function."""
    rc, calls, _ = shell("dispatcher_drain drain.py", DISPATCHER_DRAIN=drain_env,
                         **{failure: "1"}, **V276_ENV)
    assert rc == "rc=1"
    assert not [c for c in calls if c.startswith("docker")]


def test_a_failed_sighup_stops_the_drain(shell):
    rc, calls, _ = shell("dispatcher_drain drain.py", FAKE_HUP_RC="1", **V276_ENV)
    assert rc == "rc=1"
    assert not [c for c in calls if "exec" in c]


def test_an_unreadable_compose_config_is_not_an_absent_dispatcher(shell):
    rc, calls, _ = shell("dispatcher_stop", FAKE_CONFIG_RC="15")
    assert rc == "rc=15"
    assert not [c for c in calls if " stop " in c]


@pytest.mark.parametrize("defined,stopped", [("1", True), ("0", False)])
def test_stop_only_where_compose_defines_the_dispatcher(shell, defined, stopped):
    _, calls, _ = shell("dispatcher_stop", FAKE_HAS_DISPATCHER=defined)
    assert ("docker compose --profile dispatcher stop alert-dispatcher kafka" in calls) is stopped


NEVER_ENABLED = ["", "python", "shadow"]   # shadow hands nothing off: the bot still posts


@pytest.mark.parametrize("delivery", NEVER_ENABLED)
def test_a_never_enabled_dispatcher_needs_no_bot_and_no_wait(shell, delivery):
    rc, calls, err = shell("dispatcher_drain drain.py", FAKE_ENV_ALERT_DELIVERY=delivery,
                           FAKE_CONTAINERS="swing-alert-dispatcher-old")
    assert rc == "rc=0" and "never enabled" in err
    assert [c for c in calls if c.startswith("docker")] == ["docker ps -a --format {{.Names}}"]
    assert ("python3 scripts/ops/env_set.py ALERT_DELIVERY python" in calls) is bool(delivery)


def test_a_dispatcher_container_means_drain_even_in_python_mode(shell):
    """A first attempt pins python; the second must still see that Java ran."""
    rc, _, err = shell("dispatcher_drain drain.py", FAKE_ENV_ALERT_DELIVERY="python",
                       FAKE_CONTAINERS="swing-alert-dispatcher")
    assert rc == "rc=3" and "the bot is not running" in err


@pytest.mark.parametrize("delivery", ["java", "JAVA"])
def test_java_delivery_drains_without_a_container(shell, delivery):
    assert shell("dispatcher_drain drain.py", FAKE_ENV_ALERT_DELIVERY=delivery)[0] == "rc=3"


def test_a_failed_container_listing_does_not_skip_the_drain(shell):
    rc, _, err = shell("dispatcher_drain drain.py", FAKE_PS_RC="1",
                       FAKE_ENV_ALERT_DELIVERY="python")
    assert rc == "rc=3" and "never enabled" not in err


def test_the_broker_volume_is_never_removed():
    code = "\n".join(l for l in LIB.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#"))
    for banned in ("down", " rm ", "volume", "-v "):
        assert banned not in code, banned
