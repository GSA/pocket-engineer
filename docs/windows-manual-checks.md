# Windows manual checks

The automated tests (`python3 -m unittest discover tests`) run the Ubuntu user
setup and install commands, but not PowerShell itself. After changing
`windows/*.ps1`, run these checks on a Windows host (a fresh VM is best).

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
3. **Shortcuts.** Check that the desktop has shortcuts for the installed tools and
   **Update USAi key**.
4. **Dashboard.** Click **AI usage dashboard**; the browser opens. Stop it
   (`wsl -d Ubuntu-24.04 pkill agentsview`), then break the install (rename the
   `agentsview` binary) and click again. The shortcut reports failure within seconds,
   not after 60 s.
5. **Zscaler certificate.** Use a test certificate, not a real GSA one. Put it next to
   **Install Engineer** as `zscaler-root.crt` (or import it into `Cert:\CurrentUser\Root` with
   a `Zscaler` subject) and run the installer. Check that:
   - Step 3 prints once, before the certificate message.
   - `%LOCALAPPDATA%\Engineer\zscaler-root.crt` has only CRLF endings: `Format-Hex` shows
     `0D 0A` and never `0D 0D 0A`. A teammate can import it (double-click, **Install Certificate**).
   - In Ubuntu, `cmp /usr/local/share/ca-certificates/zscaler-root.crt` against the PEM with
     CRs removed (`tr -d '\r' < zscaler-root.crt`) matches byte for byte, and `ls /tmp/tmp.*`
     shows no leftover from the installer.
   - With no certificate and no Zscaler, the step says "not needed on this network". With a
     certificate Ubuntu still rejects, the installer shows the fix steps, waits for Enter and
     exits with code 1 (`Fail`), as before.
   - PSScriptAnalyzer (`Invoke-ScriptAnalyzer windows\*.ps1`) reports nothing new.
