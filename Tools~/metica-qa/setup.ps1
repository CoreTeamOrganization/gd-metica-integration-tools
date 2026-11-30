# Sets up metica-qa on this Windows PC, once:
#   - the other GD tools next to this repo (gd-ad-sdk-validator, proxycatcher, gd-game-probe, gd-analytics-autopilot)
#   - Python packages (venv), the browser for the Metica dashboard, Game Probe's packages
#   - optional: the Logcat Camera in a Unity project that is open (or will be opened)
#
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -UnityProject "C:\path\to\KZ_FCG_Wedding-Rush-Draw-Puzzle-Game"
param([string]$UnityProject = "")
$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path      # ...\gd-metica-integration-tools\Tools~\metica-qa
$repo = (Resolve-Path (Join-Path $here "..\..")).Path
$root = Split-Path -Parent $repo                              # the folder that holds all the GD tools

function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Host "Missing: $cmd. $hint" -ForegroundColor Red
        exit 1
    }
}
Need git "Install Git: https://git-scm.com/download/win"
Need python "Install Python 3.10 or newer from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')"
Need node "Install Node.js 20 or newer from https://nodejs.org"
Need npm "It comes with Node.js"

foreach ($name in "gd-ad-sdk-validator", "proxycatcher", "gd-game-probe", "gd-analytics-autopilot") {
    $dir = Join-Path $root $name
    if (Test-Path (Join-Path $dir ".git")) {
        Write-Host "${name}: updating"
        git -C $dir pull --ff-only
    } else {
        Write-Host "${name}: cloning"
        git clone "https://github.com/CoreTeamOrganization/$name" $dir
    }
}

Push-Location $here
if (-not (Test-Path "venv")) { python -m venv venv }
& .\venv\Scripts\python -m pip install --upgrade pip
& .\venv\Scripts\pip install -e ".[test,dashboard]"
& .\venv\Scripts\pip install -e (Join-Path $root "proxycatcher")
& .\venv\Scripts\python -m playwright install chromium
Pop-Location

Push-Location (Join-Path $root "gd-game-probe")
npm install
Pop-Location

if ($UnityProject) {
    $editor = Join-Path $UnityProject "Assets\Editor"
    New-Item -ItemType Directory -Force -Path $editor | Out-Null
    Copy-Item -Recurse -Force (Join-Path $here "unity-logcat-camera\Assets\Editor\LogcatCamera") $editor
    Write-Host "Logcat Camera copied into $editor\LogcatCamera."
    Write-Host "Switch to Unity: its Console should say [LogcatCamera] Listening on http://127.0.0.1:8686/"
}

if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Write-Host "Claude Code not found. Install it: npm install -g @anthropic-ai/claude-code" -ForegroundColor Yellow
    Write-Host "then run 'claude' once and sign in (Game Probe plays through it)." -ForegroundColor Yellow
}
Write-Host ""
Write-Host "Ready. Start the tool:  $here\venv\Scripts\metica-qa ui" -ForegroundColor Green
