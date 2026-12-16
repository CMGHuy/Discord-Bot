"""scripts/ops/install_pull_task.ps1 (v265): the Windows task that pulls the VM
backups to this PC daily. -WhatIf prints the task XML; these tests read it and
never register anything."""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "install_pull_task.ps1"
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
SHELLS = [s for s in (shutil.which("pwsh"), shutil.which("powershell")) if s]
on_windows = pytest.mark.skipif(sys.platform != "win32" or not SHELLS,
                                reason="needs Windows PowerShell or pwsh on Windows")

def _run(shell, *args):
    return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=120, cwd=REPO)

def _xml(shell, *args):
    r = _run(shell, "-WhatIf", *args)
    assert r.returncode == 0, r.stdout + r.stderr
    return ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", r.stdout.strip()))

def _one(root, path):
    found = root.findall(path, NS)
    assert len(found) == 1, path
    return found[0].text

def _norm(path):
    return os.path.normcase(os.path.realpath(path))

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_whatif_prints_a_daily_0900_task_that_catches_up_and_needs_a_logon(shell, tmp_path):
    root = _xml(shell, "-RepoRoot", str(tmp_path), "-BashPath", r"C:\Program Files\Git\bin\bash.exe")
    assert _one(root, "t:RegistrationInfo/t:URI") == "\\SwingBot backup pull"
    assert _one(root, "t:Settings/t:StartWhenAvailable") == "true"
    assert _one(root, "t:Settings/t:RunOnlyIfNetworkAvailable") == "true"
    assert _one(root, "t:Settings/t:Enabled") == "true"
    start = _one(root, "t:Triggers/t:CalendarTrigger/t:StartBoundary")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T09:00:00", start), start  # local time: no Z, no offset
    assert _one(root, "t:Triggers/t:CalendarTrigger/t:ScheduleByDay/t:DaysInterval") == "1"
    assert _one(root, "t:Principals/t:Principal/t:LogonType") == "InteractiveToken"
    assert _one(root, "t:Principals/t:Principal/t:UserId")

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_the_action_runs_pull_backups_through_git_bash_from_the_repo(shell, tmp_path):
    repo = tmp_path / "it's here"  # a quote in the path must survive bash quoting
    repo.mkdir()
    bash = r"D:\Tools\Git\bin\bash.exe"
    root = _xml(shell, "-RepoRoot", str(repo), "-BashPath", bash)
    assert _one(root, "t:Actions/t:Exec/t:Command") == bash
    assert _one(root, "t:Actions/t:Exec/t:WorkingDirectory") == str(repo)
    args = _one(root, "t:Actions/t:Exec/t:Arguments")
    quoted = "'" + repo.as_posix().replace("'", "'\\''") + "'"
    assert args.startswith('-lc "cd ' + quoted + " && "), args
    assert args.endswith('"')
    assert "PULL_REFUSE_RC=0 bash scripts/ops/pull_backups.sh;" in args
    assert ">> backups/pull_task.log 2>&1" in args
    assert '"' not in args[len('-lc "'):-1]  # one Windows argument
    assert "%" not in args  # Task Scheduler expands %VAR% in arguments

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_default_repo_root_is_the_main_checkout(shell):
    common = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    root = _xml(shell, "-BashPath", r"C:\x\bash.exe")
    workdir = _one(root, "t:Actions/t:Exec/t:WorkingDirectory")
    assert _norm(workdir) == _norm(pathlib.Path(common).parent)

@on_windows
@pytest.mark.parametrize("shell", SHELLS)
def test_uninstall_whatif_changes_nothing(shell):
    r = _run(shell, "-Uninstall", "-WhatIf")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "would unregister the scheduled task 'SwingBot backup pull'" in r.stdout

def test_whatif_returns_before_anything_is_registered_and_the_file_is_ascii():
    raw = SCRIPT.read_bytes()
    assert raw.isascii() and b"\r" not in raw
    text = raw.decode("ascii")
    assert text.index("if ($WhatIf) { Write-Output $xml; exit 0 }") < text.index("Register-ScheduledTask -TaskName")
    assert text.index("would unregister") < text.index("Unregister-ScheduledTask")
    assert "[CmdletBinding" not in text  # -WhatIf is the script's own switch
    assert "function New-PullTaskXml" in text
