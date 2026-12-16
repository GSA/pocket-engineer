# Installs Pocket Engineer for a Windows user: WSL, Ubuntu, Pi and/or Copilot on USAi, and desktop shortcuts.
# Started by "Install Engineer.cmd". Safe to run again; it picks up where it left off.

. (Join-Path $PSScriptRoot 'common.ps1')
. (Join-Path $PSScriptRoot 'zscaler.ps1')
. (Join-Path $PSScriptRoot 'shortcuts.ps1')

$Here = $PSScriptRoot
$InstallerFolder = Split-Path $Here -Parent
$LinuxSource = Join-Path $InstallerFolder 'linux'

function Copy-Scripts {
    New-Item -ItemType Directory -Force -Path $EngineerHome | Out-Null
    foreach ($name in 'common.ps1', 'Engineer.ps1') {
        Copy-Item -Force (Join-Path $Here $name) (Join-Path $EngineerHome $name)
    }
    Get-ChildItem $EngineerHome -File | Unblock-File
}

function Ensure-Wsl {
    if (Test-WslReady) { return }
    Say 'Step 1: turning on WSL (the part of Windows that runs Ubuntu).' 'Cyan'
    Say 'Windows will ask for permission. Choose "Yes".'
    try {
        Start-Process -FilePath 'wsl.exe' -ArgumentList '--install', '--no-distribution' -Verb RunAs -Wait
    } catch {
        Fail 'WSL was not turned on (permission was declined). Run "Install Engineer" again and choose "Yes".'
    }
    if (-not (Test-WslReady)) {
        Say ''
        Say 'WSL is installed. RESTART YOUR COMPUTER, then double-click "Install Engineer" again.' 'Yellow'
        Pause-Window
        exit 0
    }
}

function Test-GoodUbuntu([string]$Distro) {
    $info = Get-LinuxOutput $Distro '. /etc/os-release; echo $ID $VERSION_ID $(uname -r)'
    $parts = $info -split ' '
    if ($parts.Count -lt 3 -or $parts[0] -ne 'ubuntu') { return $false }
    if ($parts[2] -notmatch 'microsoft-standard') { return $false }   # WSL 2 only
    try { return [version]$parts[1] -ge [version]'24.04' } catch { return $false }
}

function Ensure-User([string]$Distro) {
    $user = Get-LinuxOutput $Distro 'whoami'
    if ($user -and $user -ne 'root') { return }
    Say ''
    Say 'Ubuntu needs a user name and password of its own (they do not have to match Windows).' 'Cyan'
    do { $name = (Read-Host 'Choose a user name (lowercase letters, e.g. jsmith)').Trim() }
    until ($name -match '^[a-z][a-z0-9_-]{0,31}$')
    if ((Invoke-Wsl "-d $Distro -u root --exec adduser --gecos , $name") -ne 0) {
        Fail 'Could not create the Ubuntu user. Run "Install Engineer" again.'
    }
    # One root call: $1 is the user name (already checked above). It adds the user to sudo and makes it the
    # default in /etc/wsl.conf: it replaces an existing default= under [user], or adds [user] when missing.
    # ($2 only lets tests point at another file.)
    $setup = @'
usermod -aG sudo $1; conf=${2:-/etc/wsl.conf}; if grep -q '^\[user\]' $conf 2>/dev/null; then sed -i -e '/^\[user\]/,/^\[/{/^[[:space:]]*default[[:space:]]*=/d}' -e '/^\[user\]/a default='$1 $conf; else printf '\n[user]\ndefault=%s\n' $1 >> $conf; fi
'@
    & wsl.exe -d $Distro -u root --exec sh -ec $setup.Trim() sh $name | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Fail 'Could not finish setting up the Ubuntu user (sudo access or the default user). Run "Install Engineer" again.'
    }
    & wsl.exe --terminate $Distro | Out-Null
}

function Ensure-Ubuntu {
    $distro = Get-SavedDistro
    if (-not $distro) {
        $distro = Get-Distros | Where-Object { $_ -like 'Ubuntu*' } |
            Where-Object { Test-GoodUbuntu $_ } | Select-Object -First 1
    }
    if (-not $distro) {
        $distro = $DefaultDistro
        Say "Step 2: installing $distro. This downloads about 1 GB." 'Cyan'
        if ((Invoke-Wsl "--install -d $distro --no-launch") -ne 0) { Fail "Could not install $distro. Check your network connection and try again." }
        Say 'If Ubuntu asks you to create a user name and password, do that now.' 'Yellow'
        Invoke-Wsl "-d $distro --exec true" | Out-Null
    }
    if (-not (Test-GoodUbuntu $distro)) { Fail "$distro is not Ubuntu 24.04 or newer on WSL 2." }
    Ensure-User $distro
    Set-Content -Path $DistroFile -Value $distro -Encoding ASCII
    return $distro
}

function Read-Choices {
    Say ''
    Say 'Which AI assistant do you want? Both use GSA''s USAi models.' 'Cyan'
    Say '  1. GitHub Copilot CLI'
    Say '  2. Pi (needs a bit more setup)'
    Say '  3. Both'
    do { $answer = (Read-Host 'Type 1, 2 or 3 (press Enter for 1)').Trim() }
    until ($answer -in '', '1', '2', '3')
    $choices = @(switch ($answer) { '2' { @('pi') } '3' { @('copilot', 'pi') } default { @('copilot') } })
    Say ''
    Say 'Optional: AI usage dashboard (AgentsView)' 'Cyan'
    Say 'Opens a local web page to view past Pi and Copilot sessions and token usage.'
    Say 'Runs only on this PC and is not needed to use Pi or Copilot.'
    if ((Read-Host 'Install the AI usage dashboard? [y/N]').Trim() -match '^(y|yes)$') { $choices += 'agentsview' }
    return $choices
}

function Install-Tools([string]$Distro, [string[]]$Choices) {
    Say ''
    Say 'Step 4: installing your choices inside Ubuntu. This takes a few minutes.' 'Cyan'
    Say 'Ubuntu may ask for your Ubuntu password.'
    if (-not (Test-Path (Join-Path $LinuxSource 'install.sh'))) {
        Fail 'Could not find the installer files. Unzip the whole download, then run "Install Engineer" again.'
    }
    # wsl.exe turns the Windows path in POCKET_ENGINEER_SOURCE into its Ubuntu path (the /p flag in WSLENV), so no
    # path is spliced into the script and no working directory is relied on (--cd can fall back to home, and a
    # login profile can change directory). The script below checks the files, strips the Windows line endings
    # into a temporary file (so a failed read or sed stops here, not inside bash <(...) as an empty script),
    # and returns the exit status of install.sh. It has no double quotes (they would break the wsl.exe command
    # line): IFS is emptied and globbing turned off so an unquoted path with spaces or apostrophes stays whole.
    $install = @'
set -f; IFS=; src=$POCKET_ENGINEER_SOURCE
case $src in /*) ;; *) echo 'Could not find the installer files (no source folder).' >&2; exit 1;; esac
[ -r $src/install.sh ] && [ -r $src/usai.py ] || { echo 'Could not read the installer files.' >&2; exit 1; }
tmp=$(mktemp) || exit 1
sed 's/\r$//' $src/install.sh > $tmp && [ -s $tmp ] || { rm -f $tmp; echo 'Could not read install.sh.' >&2; exit 1; }
bash $tmp $@; status=$?; rm -f $tmp; exit $status
'@
    $command = "set -- $($Choices -join ' '); " + ($install.Trim() -replace '\r?\n', '; ')
    $oldSource = $env:POCKET_ENGINEER_SOURCE
    $oldWslenv = $env:WSLENV
    $env:POCKET_ENGINEER_SOURCE = $LinuxSource
    $env:WSLENV = if ($oldWslenv) { "POCKET_ENGINEER_SOURCE/p:$oldWslenv" } else { 'POCKET_ENGINEER_SOURCE/p' }
    try { $code = Invoke-Linux $Distro $command $LinuxSource }
    finally { $env:POCKET_ENGINEER_SOURCE = $oldSource; $env:WSLENV = $oldWslenv }
    if ($code -ne 0) {
        Fail 'Pocket Engineer did not finish installing. Read the message above, then run "Install Engineer" again.'
    }
    Say ''
    Say 'Step 5: your USAi key.' 'Cyan'
    Say 'Copy your key from the USAi website. Right-click pastes in this window; the key stays hidden.'
    if ((Invoke-Linux $Distro "$Launcher ensure-key") -ne 0) {
        Say 'No key was saved. Double-click "Update USAi key" on your desktop to add it later.' 'Yellow'
    }
}

function Add-Shortcuts([string]$Distro) {
    $installed = (Get-LinuxOutput $Distro "$Launcher installed") -split "`n" |
        ForEach-Object { $_.Trim() }
    $rows = @(
        @{ action = 'pi'; icon = 12; tool = 'pi' },
        @{ action = 'copilot'; icon = 12; tool = 'copilot' },
        @{ action = 'key'; icon = 47; tool = $null },
        @{ action = 'usage'; icon = 13; tool = 'agentsview' }
    )
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $script = Join-Path $EngineerHome 'Engineer.ps1'
    $add = @($rows | Where-Object { -not $_.tool -or $installed -contains $_.tool } | ForEach-Object {
        @{
            name = $ActionTitles[$_.action]; target = $powershell; icon = $_.icon; workingDirectory = $EngineerHome
            arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Action $($_.action)"
        }
    })
    # Sync-Shortcuts keeps any name that is also in $add, so every managed name can go in $remove.
    Sync-Shortcuts '' $add ([string[]]@($ActionTitles.Values))
    Say 'Shortcuts added to your desktop.' 'Green'
}

Say 'Pocket Engineer installer' 'Green'
Say 'You can run this again at any time; it continues where it left off.'
Say ''
Copy-Scripts
Ensure-Wsl
$distro = Ensure-Ubuntu
Ensure-ZscalerCert $distro $InstallerFolder
$choices = Read-Choices
Install-Tools $distro $choices
Add-Shortcuts $distro
Say ''
Say 'Pocket Engineer is ready. Double-click your AI assistant''s shortcut on the desktop to begin.' 'Green'
Pause-Window
