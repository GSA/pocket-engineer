# Shared helpers for the Pocket Engineer Windows scripts (Windows PowerShell 5.1 compatible).

$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'   # make wsl.exe print UTF-8 instead of UTF-16

# The names used in messages and paths. Change them here only.
$ProductSlug = 'pocket-engineer'
$InstallerName = 'Install Engineer'

$EngineerHome = Join-Path $env:LOCALAPPDATA 'Engineer'
$DistroFile = Join-Path $EngineerHome 'distro.txt'
$DefaultDistro = 'Ubuntu-24.04'
$Launcher = "python3 ~/.local/share/$ProductSlug/usai.py"
$DashboardPort = 18088

# One title per desktop shortcut. The shortcuts and the window titles both use these names.
$ActionTitles = @{
    pi = 'Pi (AI assistant)'
    copilot = 'Copilot (AI assistant)'
    key = 'Update USAi key'
    usage = 'AI usage dashboard'
}

function Say([string]$Text, [string]$Color = 'White') {
    Write-Host $Text -ForegroundColor $Color
}

function Fail([string]$Text) {
    Say ''
    Say $Text 'Red'
    Pause-Window
    exit 1
}

# Fail with the message, then tell the user to run the installer again ($Suffix goes before the final period).
function Fail-Rerun([string]$Text, [string]$Suffix = '') {
    Fail "$Text Run ""$InstallerName"" again$Suffix."
}

function Pause-Window {
    Say ''
    Read-Host 'Press Enter to close this window' | Out-Null
}

function Test-WslReady {
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return $false }
    & wsl.exe --version *> $null
    return $LASTEXITCODE -eq 0
}

function Get-Distros {
    $names = & wsl.exe --list --quiet 2>$null
    if ($LASTEXITCODE -ne 0) { return @() }
    return @($names | ForEach-Object { $_.Trim([char]0, ' ') } | Where-Object { $_ })
}

# Runs wsl.exe attached to this console window (so prompts and full-screen programs work)
# and returns its exit code. Distro names have no spaces, so they are not quoted
# (wsl.exe would keep the quotes as part of the name).
function Invoke-Wsl([string]$Arguments) {
    $process = Start-Process -FilePath 'wsl.exe' -ArgumentList $Arguments -NoNewWindow -Wait -PassThru
    return $process.ExitCode
}

# The wsl.exe arguments that run a bash login command in a folder (a Windows path, or ~ for home).
# The command must not contain double quotes. The folder is quoted, so spaces and apostrophes are fine.
function Get-WslArguments([string]$Distro, [string]$Command, [string]$Directory = '~') {
    $folder = if ($Directory -eq '~') { '~' } else { "`"$Directory`"" }
    return "-d $Distro --cd $folder --exec bash -lc `"$Command`""
}

function Invoke-Linux([string]$Distro, [string]$Command, [string]$Directory = '~') {
    return Invoke-Wsl (Get-WslArguments $Distro $Command $Directory)
}

function Get-LinuxOutput([string]$Distro, [string]$Command) {
    $out = & wsl.exe -d $Distro --exec bash -c $Command 2>$null
    if ($LASTEXITCODE -ne 0) { return '' }
    return (($out | Out-String).Trim())
}

function Get-SavedDistro {
    if (Test-Path $DistroFile) {
        $name = (Get-Content $DistroFile -Raw).Trim()
        if ($name -and ((Get-Distros) -contains $name)) { return $name }
    }
    return $null
}

function Require-Installed {
    $distro = Get-SavedDistro
    if (-not $distro) { Fail "Pocket Engineer is not installed yet. Run ""$InstallerName"" first." }
    return $distro
}
