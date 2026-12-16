# Registers the Windows scheduled task "SwingBot backup pull" (v265): daily at
# 09:00 local, StartWhenAvailable (a missed run starts as soon as the PC is on),
# only with a network, only while the user is logged on (ssh-hetzner.sh needs
# `wsl ssh`, which needs the logon session). The task runs the main checkout's
# scripts/ops/pull_backups.sh through Git Bash, appending to backups/pull_task.log.
# The recorded exception to "scheduled work runs on the VM": a pull TO this PC
# can only run on this PC (docs/claude/working-conventions.md, Scheduling).
#   powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1             # install or update
#   powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -WhatIf     # print the XML only
#   powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -Uninstall  # remove the task
# Windows PowerShell 5.1 and pwsh 7: ASCII only, no CmdletBinding (so -WhatIf
# is this script's own switch, not the common parameter).
param(
    [switch]$Uninstall,
    [switch]$WhatIf,
    [string]$RepoRoot = "",
    [string]$BashPath = ""
)
$ErrorActionPreference = 'Stop'
$TaskName = 'SwingBot backup pull'

function Resolve-MainRoot {
    # The main worktree: the parent of git's common dir, so a worktree copy of
    # this script still schedules the checkout that owns backups/.
    $common = $null
    try {
        $common = & git -C $PSScriptRoot rev-parse --path-format=absolute --git-common-dir 2>$null
    } catch {
        $common = $null
    }
    if ($common) {
        $root = Split-Path -Parent ($common.Trim())
        if (Test-Path -LiteralPath $root -PathType Container) {
            return (Resolve-Path -LiteralPath $root).Path
        }
    }
    return (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
}

function Resolve-BashPath {
    # Git for Windows' bash only: WSL's bash.exe cannot run this repo's scripts.
    $candidates = @()
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles 'Git\bin\bash.exe') }
    $git = Get-Command git -ErrorAction SilentlyContinue
    if ($git) {
        $candidates += (Join-Path (Split-Path -Parent (Split-Path -Parent $git.Source)) 'bin\bash.exe')
    }
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c -PathType Leaf) { return $c }
    }
    throw 'Git Bash not found; pass -BashPath <path to Git\bin\bash.exe>'
}

function ConvertTo-BashQuoted([string]$Text) {
    # 'single-quoted' for bash, forward slashes (Git Bash reads E:/... paths).
    $posix = $Text -replace '\\', '/'
    return "'" + ($posix -replace "'", "'\''") + "'"
}

function New-PullTaskXml {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$BashPath
    )
    # One Windows argument after -lc: no inner double quote, and no percent
    # sign (Task Scheduler expands %VAR% in arguments), hence date -Iseconds.
    $inner = 'cd ' + (ConvertTo-BashQuoted $RepoRoot) +
        ' && mkdir -p backups && { echo === $(date -u -Iseconds) scheduled pull ===;' +
        ' PULL_REFUSE_RC=0 bash scripts/ops/pull_backups.sh; } >> backups/pull_task.log 2>&1'
    $arguments = '-lc "' + $inner + '"'
    $user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $xml = @'
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>v265: pulls the VM backups to this PC daily (scripts/ops/pull_backups.sh).</Description>
    <URI>\SwingBot backup pull</URI>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>2026-12-01T09:00:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>@USER@</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>@COMMAND@</Command>
      <Arguments>@ARGUMENTS@</Arguments>
      <WorkingDirectory>@WORKDIR@</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
'@
    $esc = [System.Security.SecurityElement]
    return $xml.Replace('@USER@', $esc::Escape($user)).Replace('@COMMAND@', $esc::Escape($BashPath)).Replace('@ARGUMENTS@', $esc::Escape($arguments)).Replace('@WORKDIR@', $esc::Escape($RepoRoot))
}

if ($Uninstall) {
    if ($WhatIf) {
        Write-Output "WhatIf: would unregister the scheduled task '$TaskName'"
        exit 0
    }
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Output "Removed the scheduled task '$TaskName'."
    } else {
        Write-Output "No scheduled task '$TaskName' to remove."
    }
    exit 0
}

if (-not $RepoRoot) { $RepoRoot = Resolve-MainRoot }
if (-not $BashPath) { $BashPath = Resolve-BashPath }
$xml = New-PullTaskXml -RepoRoot $RepoRoot -BashPath $BashPath
if ($WhatIf) { Write-Output $xml; exit 0 }
Register-ScheduledTask -TaskName $TaskName -Xml $xml -Force | Out-Null
Write-Output "Registered '$TaskName': daily 09:00 (StartWhenAvailable, network, logged-on user); runs $BashPath in $RepoRoot; log backups\pull_task.log"
