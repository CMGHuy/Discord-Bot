"""A spawned fetch worker must not load the bot's commands (v245 follow-up).

``fetch._run_bounded`` uses the spawn start method, so every child re-runs the
parent's main module -- ``bot.py`` -- as ``__mp_main__``. With the command
imports unguarded each stop-monitor quote fetch loaded the whole bot first.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROBE = """
import runpy, sys
runpy.run_path("bot.py", run_name=sys.argv[1])
print(sum(name.startswith("swingbot.commands") for name in sys.modules))
"""


def _command_modules_loaded(run_name: str) -> int:
    result = subprocess.run(
        [sys.executable, "-c", PROBE, run_name], cwd=ROOT, capture_output=True,
        text=True, timeout=120, env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert result.returncode == 0, result.stderr[-2000:]
    return int(result.stdout.strip().splitlines()[-1])


def test_a_spawned_worker_loads_no_command_module():
    assert _command_modules_loaded("__mp_main__") == 0


@pytest.mark.parametrize("run_name", ["bot", "bot_import_check"])
def test_importing_the_bot_still_registers_its_commands(run_name):
    assert _command_modules_loaded(run_name) > 10
