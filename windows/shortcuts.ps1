# Desktop shortcut helpers shared by Pocket Engineer and Engineer (Windows PowerShell 5.1 compatible).
#
# Home: GSA/pocket-engineer, windows/shortcuts.ps1. GSA/the_engineer vendors a copy
# (windows/shortcuts.ps1) and a test checks it against a pinned hash. Change it here,
# then copy it over and update the pin there.
#
# Use it in two ways:
#   . .\shortcuts.ps1                            then call Sync-Shortcuts
#   powershell -File shortcuts.ps1 -Spec F.json  F holds {"add": [...], "remove": [...]}
# Each "add" item has a name and a target, and optionally arguments, workingDirectory and
# icon (a shell32.dll index). Add -Folder DIR to write somewhere other than the Windows desktop.
# Only the names you pass are touched. A name is just a file name (no path, colon or wildcard).
param(
    [string]$Spec,
    [string]$Folder
)

function Get-ShortcutFolder([string]$Folder) {
    if ($Folder) { return $Folder }
    return [Environment]::GetFolderPath('Desktop')
}

function Test-ShortcutName([string]$Name) {
    if ($Name -notmatch '^[^\\/:*?"<>|]+$' -or $Name -match '^\.+$') { throw "Not a usable shortcut name: '$Name'" }
}

function New-Shortcut([string]$Folder, [string]$Name, [string]$Target, [string]$Arguments = '',
                      [string]$WorkingDirectory = '', $Icon = $null) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut((Join-Path $Folder "$Name.lnk"))
    $link.TargetPath = [Environment]::ExpandEnvironmentVariables($Target)
    $link.Arguments = $Arguments
    if ($WorkingDirectory) { $link.WorkingDirectory = [Environment]::ExpandEnvironmentVariables($WorkingDirectory) }
    if ($null -ne $Icon -and "$Icon" -ne '') {
        $link.IconLocation = "$env:SystemRoot\System32\shell32.dll,$Icon"
    }
    $link.Save()
}

function Remove-Shortcut([string]$Folder, [string]$Name) {
    Remove-Item -Force (Join-Path $Folder "$Name.lnk") -ErrorAction SilentlyContinue
}

# Creates or refreshes every shortcut in $Add (safe to repeat), then removes the ones named in $Remove.
# A name in both lists is kept. Every name is checked before anything is written.
function Sync-Shortcuts([string]$Folder, [object[]]$Add = @(), [string[]]$Remove = @()) {
    $Folder = Get-ShortcutFolder $Folder
    foreach ($item in $Add) {
        Test-ShortcutName $item.name
        if (-not $item.target) { throw "Shortcut '$($item.name)' has no target" }
    }
    foreach ($name in $Remove) { Test-ShortcutName $name }
    New-Item -ItemType Directory -Force -Path $Folder | Out-Null
    foreach ($item in $Add) {
        New-Shortcut $Folder $item.name $item.target ([string]$item.arguments) ([string]$item.workingDirectory) $item.icon
    }
    $kept = @($Add | ForEach-Object { $_.name })
    foreach ($name in $Remove) {
        if ($kept -notcontains $name) { Remove-Shortcut $Folder $name }
    }
}

if ($Spec) {
    $ErrorActionPreference = 'Stop'
    $plan = Get-Content -Raw -Path $Spec | ConvertFrom-Json
    Sync-Shortcuts $Folder @($plan.add | Where-Object { $_ }) @($plan.remove | Where-Object { $_ })
}
