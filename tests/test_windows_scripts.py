"""Checks for the Windows scripts without Windows (no PowerShell here).

The Ubuntu-user setup snippet in windows/install.ps1 is a plain sh script: it is pulled out of the
file and run against a scratch wsl.conf with a stub usermod. The PowerShell wiring is checked by
reading the source. Scratch files live inside the work tree (.scratch/), never in /tmp.
All data is synthetic.
"""

import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WINDOWS = REPO / "windows"
SCRATCH = REPO / ".scratch" / "windows-tests"


def source(name):
    return (WINDOWS / name).read_text()


def setup_snippet():
    match = re.search(r"\$setup = @'\r?\n(.*?)\r?\n'@", source("install.ps1"), re.S)
    assert match, "the Ensure-User sh snippet is missing from install.ps1"
    return match.group(1)


class EnsureUserSnippet(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(SCRATCH, ignore_errors=True)
        (SCRATCH / "bin").mkdir(parents=True)
        self.conf = SCRATCH / "wsl.conf"
        self.log = SCRATCH / "usermod.log"

    def tearDown(self):
        shutil.rmtree(SCRATCH, ignore_errors=True)

    def stub_usermod(self, exit_code=0):
        stub = SCRATCH / "bin" / "usermod"
        stub.write_text(f'#!/bin/sh\necho "$@" >> "{self.log}"\nexit {exit_code}\n')
        stub.chmod(0o755)

    def run_snippet(self, name="jsmith"):
        env = dict(os.environ, PATH=f"{SCRATCH / 'bin'}:{os.environ['PATH']}")
        return subprocess.run(["sh", "-ec", setup_snippet(), "sh", name, str(self.conf)],
                              env=env, capture_output=True, text=True)

    def test_a_missing_file_gets_a_user_section(self):
        self.stub_usermod()
        self.assertEqual(self.run_snippet().returncode, 0)
        self.assertEqual(self.conf.read_text(), "\n[user]\ndefault=jsmith\n")
        self.assertEqual(self.log.read_text(), "-aG sudo jsmith\n")

    def test_a_user_section_without_default_gets_one(self):
        self.stub_usermod()
        self.conf.write_text("[boot]\nsystemd=true\n[user]\n[interop]\nenabled=true\n")
        self.assertEqual(self.run_snippet().returncode, 0)
        self.assertEqual(self.conf.read_text(),
                         "[boot]\nsystemd=true\n[user]\ndefault=jsmith\n[interop]\nenabled=true\n")

    def test_an_existing_default_is_replaced_only_in_the_user_section(self):
        self.stub_usermod()
        self.conf.write_text("[automount]\ndefault=keep\n[user]\ndefault = root\n[x]\ndefault=keep\n")
        self.assertEqual(self.run_snippet().returncode, 0)
        self.assertEqual(self.conf.read_text(),
                         "[automount]\ndefault=keep\n[user]\ndefault=jsmith\n[x]\ndefault=keep\n")

    def test_an_indented_or_tab_separated_default_is_replaced(self):
        self.stub_usermod()
        self.conf.write_text("[user]\n  default=root\n\tdefault\t=other\n[x]\n default=keep\n")
        self.assertEqual(self.run_snippet().returncode, 0)
        self.assertEqual(self.conf.read_text(), "[user]\ndefault=jsmith\n[x]\n default=keep\n")

    def test_running_twice_changes_nothing_more(self):
        self.stub_usermod()
        self.conf.write_text("[user]\n")
        self.run_snippet()
        first = self.conf.read_text()
        self.run_snippet()
        self.assertEqual(self.conf.read_text(), first)

    def test_a_failing_usermod_stops_before_writing_the_config(self):
        self.stub_usermod(exit_code=1)
        result = self.run_snippet()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.conf.exists())

    def test_the_snippet_has_no_double_quotes_that_windows_would_mangle(self):
        self.assertNotIn('"', setup_snippet())

    def test_the_powershell_checks_the_exit_code(self):
        text = source("install.ps1")
        call = text.index("--exec sh -ec $setup")
        self.assertIn("$LASTEXITCODE -ne 0", text[call:call + 200])


class PowerShellWiring(unittest.TestCase):
    def test_no_wslpath_and_no_path_inside_single_quotes(self):
        text = source("install.ps1")
        self.assertNotIn("wslpath", text)
        self.assertNotIn("'$LinuxSource'", text)
        self.assertNotIn("'$source", text)
        self.assertIn("POCKET_ENGINEER_SOURCE=`$PWD", text)
        self.assertIn("bash <(sed", text)  # never `install.sh | bash -s`
        self.assertNotIn("| bash", text)

    def test_the_folder_is_passed_to_wsl_with_cd_and_double_quotes(self):
        common = source("common.ps1")
        self.assertIn('--cd $folder --exec bash -lc', common)
        self.assertIn('"`"$Directory`""', common)

    def test_the_dashboard_start_shares_the_argument_builder_and_notices_an_exit(self):
        text = source("Engineer.ps1")
        self.assertIn("-PassThru", text)
        self.assertIn("$dashboard.HasExited", text)
        self.assertIn("Get-WslArguments", text)
        self.assertEqual(source("common.ps1").count("--exec bash -lc"), 1)

    def test_every_managed_shortcut_name_comes_from_one_map(self):
        common, install, engineer = source("common.ps1"), source("install.ps1"), source("Engineer.ps1")
        titles = re.findall(r"^\s+(\w+) = '([^']+)'\r?$", common.split("$ActionTitles = @{")[1].split("}")[0], re.M)
        self.assertEqual([key for key, _ in titles], ["pi", "copilot", "key", "usage"])
        for _, title in titles:
            self.assertNotIn(f"'{title}'", install + engineer)
        self.assertIn("$ActionTitles.Values", install)

    def test_the_upfront_zscaler_banner_is_gone(self):
        self.assertNotIn("On Zscaler?", source("install.ps1"))


if __name__ == "__main__":
    unittest.main()
