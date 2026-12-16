# Windows manual checks

The automated tests (`python3 -m unittest discover tests`) cover the Ubuntu-user
setup snippet and the PowerShell wiring, but not PowerShell itself. After changing
`windows/*.ps1`, run these on a Windows host (a fresh VM is best) and run
PSScriptAnalyzer over `windows/`.

1. **Odd install path.** Unzip into a folder such as `C:\Users\<you>\Down loads\o'brien`
   (a space and an apostrophe). Run **Install Engineer**. The install finishes. Also
   check that `wsl.exe` passes the folder through `WSLENV` (`POCKET_ENGINEER_SOURCE/p`):
   from the install window, `wsl -d Ubuntu-24.04 --exec bash -lc 'echo $POCKET_ENGINEER_SOURCE'`
   with the variable set prints an `/mnt/c/...` path. Then move the folder, or add a
   `cd ~` to `~/.profile`, and confirm the install still uses the unzipped folder, and that
   deleting `linux\install.sh` stops with "Could not find the installer files".
2. **Ubuntu user.** On a new distro, create the user. If `/etc/wsl.conf` has a `[user]`
   section without `default=`, the first run adds `default=<user>`. If `usermod` fails,
   the installer stops with "Could not finish setting up the Ubuntu user".
3. **Shortcuts.** Re-run choosing Pi only, then both tools. The desktop shows only the
   shortcuts for installed tools, plus **Update USAi key**; the others are removed.
4. **Dashboard.** Click **AI usage dashboard**; the browser opens. Stop it
   (`wsl -d Ubuntu-24.04 pkill agentsview`), then break the install (rename the
   `agentsview` binary) and click again. The shortcut reports failure within seconds,
   not after 60 s.
