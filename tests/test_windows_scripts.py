"""Checks for the Windows scripts without Windows (no PowerShell here).

The Ubuntu-user setup snippet in windows/install.ps1 is a plain sh script: it is pulled out of the
file and run against a scratch wsl.conf with a stub usermod. The install command runs in Bash.
Scratch files live inside the work tree (.scratch/), never in /tmp.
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

    def test_a_failing_usermod_stops_before_writing_the_config(self):
        self.stub_usermod(exit_code=1)
        result = self.run_snippet()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.conf.exists())


def install_command(choices):
    """The sh command Install-Tools builds: the here-string joined onto one line, as the PowerShell does."""
    match = re.search(r"\$install = @'\r?\n(.*?)\r?\n'@", source("install.ps1"), re.S)
    assert match, "the Install-Tools snippet is missing from install.ps1"
    return f"set -- {' '.join(choices)}; " + re.sub(r"\r?\n", "; ", match.group(1).strip())


class InstallToolsCommand(unittest.TestCase):
    """Runs the Install-Tools command the way wsl.exe does: bash -c with POCKET_ENGINEER_SOURCE set
    (wsl.exe has already turned the Windows path into an Ubuntu path through WSLENV /p)."""

    def setUp(self):
        shutil.rmtree(SCRATCH, ignore_errors=True)
        self.src = SCRATCH / "O'Brien Downloads" / "linux"
        self.src.mkdir(parents=True)
        self.out = SCRATCH / "out.txt"
        self.other = SCRATCH / "elsewhere"
        self.other.mkdir()
        self.write_install(f'echo "$POCKET_ENGINEER_SOURCE|$*" > "{self.out}"\n')
        (self.src / "usai.py").write_text("")

    def tearDown(self):
        shutil.rmtree(SCRATCH, ignore_errors=True)

    def write_install(self, body):
        text = "#!/usr/bin/env bash\n" + body
        (self.src / "install.sh").write_bytes(text.replace("\n", "\r\n").encode())

    def run_command(self, source=None, cwd=None, choices=("copilot", "pi")):
        env = dict(os.environ)
        env.pop("POCKET_ENGINEER_SOURCE", None)
        if source is not None:
            env["POCKET_ENGINEER_SOURCE"] = str(source)
        return subprocess.run(["bash", "-c", install_command(choices)], env=env,
                              cwd=cwd or self.other, capture_output=True, text=True)

    def test_a_path_with_a_space_and_an_apostrophe_installs_from_a_crlf_script(self):
        result = self.run_command(self.src)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.out.read_text(), f"{self.src}|copilot pi\n")

    def test_the_working_directory_does_not_matter(self):
        for cwd in (self.other, self.src, Path.home()):
            self.out.unlink(missing_ok=True)
            self.assertEqual(self.run_command(self.src, cwd=cwd).returncode, 0)
            self.assertEqual(self.out.read_text(), f"{self.src}|copilot pi\n")

    def test_the_exit_status_of_install_sh_is_returned(self):
        self.write_install("exit 7\n")
        self.assertEqual(self.run_command(self.src).returncode, 7)

    def test_no_source_folder_is_an_error_not_a_silent_success(self):
        for source in (None, "", "relative/linux", self.src.parent / "missing"):
            result = self.run_command(source)
            self.assertNotEqual(result.returncode, 0, source)
            self.assertFalse(self.out.exists())

    def test_a_missing_or_empty_install_sh_is_an_error(self):
        (self.src / "install.sh").write_bytes(b"")
        self.assertNotEqual(self.run_command(self.src).returncode, 0)
        (self.src / "install.sh").unlink()
        self.assertNotEqual(self.run_command(self.src).returncode, 0)

    def test_a_missing_usai_py_is_an_error(self):
        (self.src / "usai.py").unlink()
        self.assertNotEqual(self.run_command(self.src).returncode, 0)
        self.assertFalse(self.out.exists())


def cert_snippet():
    match = re.search(r"\$trust = @'\r?\n(.*?)\r?\n'@", source("zscaler.ps1"), re.S)
    assert match, "the Install-UbuntuCert sh snippet is missing from zscaler.ps1"
    return match.group(1).strip()


# Synthetic stand-in for a certificate; the bytes are not a real certificate.
FAKE_BODY = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo=\n" * 3
FAKE_PEM = f"-----BEGIN CERTIFICATE-----\n{FAKE_BODY}-----END CERTIFICATE-----\n"


class InstallUbuntuCertCommand(unittest.TestCase):
    """Runs the Install-UbuntuCert sh snippet as wsl.exe does (sh -c <snippet> sh [target]) with a stub
    update-ca-certificates. PowerShell 5.1 sends the PEM with CRLF line endings, which the snippet strips."""

    def setUp(self):
        shutil.rmtree(SCRATCH, ignore_errors=True)
        (SCRATCH / "bin").mkdir(parents=True)
        (SCRATCH / "tmp").mkdir()
        self.target = SCRATCH / "zscaler-root.crt"
        self.log = SCRATCH / "update.log"
        self.stub_update(0)

    def tearDown(self):
        shutil.rmtree(SCRATCH, ignore_errors=True)

    def stub_update(self, exit_code):
        stub = SCRATCH / "bin" / "update-ca-certificates"
        stub.write_text(f'#!/bin/sh\necho run >> "{self.log}"\nexit {exit_code}\n')
        stub.chmod(0o755)

    def run_snippet(self, pem=FAKE_PEM.replace("\n", "\r\n")):
        env = dict(os.environ, PATH=f"{SCRATCH / 'bin'}:{os.environ['PATH']}", TMPDIR=str(SCRATCH / "tmp"))
        return subprocess.run(["sh", "-c", cert_snippet(), "sh", str(self.target)],
                              input=pem.encode(), env=env, capture_output=True)

    def updates(self):
        return self.log.read_text().count("run") if self.log.exists() else 0

    def test_a_new_certificate_is_saved_with_unix_endings_and_trusted(self):
        result = self.run_snippet()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.target.read_bytes(), FAKE_PEM.encode())
        self.assertEqual(self.updates(), 1)

    def test_an_unchanged_certificate_is_not_trusted_again(self):
        self.run_snippet()
        self.assertEqual(self.run_snippet().returncode, 0)
        self.assertEqual(self.updates(), 1)

    def test_a_changed_certificate_replaces_the_old_one(self):
        self.target.write_text("old\n")
        self.assertEqual(self.run_snippet().returncode, 0)
        self.assertEqual(self.target.read_bytes(), FAKE_PEM.encode())
        self.assertEqual(self.updates(), 1)

    def test_a_failing_update_is_an_error(self):
        self.stub_update(1)
        self.assertNotEqual(self.run_snippet().returncode, 0)

    def test_the_temporary_file_is_removed_on_success_and_failure_and_is_not_a_fixed_name(self):
        self.run_snippet()
        self.stub_update(1)
        self.target.unlink()
        self.run_snippet()
        self.assertEqual(list((SCRATCH / "tmp").iterdir()), [])
        self.assertNotIn("/tmp/zscaler-root.crt", source("zscaler.ps1"))


class ZscalerScripts(unittest.TestCase):
    def test_the_saved_copy_has_only_crlf_endings(self):
        # InsertLineBreaks already ends each base64 line with CRLF, so the saved copy must normalize
        # line endings rather than turn every "\n" into "\r\n" (which made "\r\r\n").
        line = next(l for l in source("zscaler.ps1").splitlines() if "WriteAllText" in l)
        self.assertNotIn('.Replace("`n"', line)
        match = re.search(r"-replace '([^']+)', \"`r`n\"", line)
        self.assertTrue(match, line)
        mixed = "-----BEGIN CERTIFICATE-----\n" + FAKE_BODY.replace("\n", "\r\n") + "-----END CERTIFICATE-----\n"
        saved = re.sub(match.group(1), "\r\n", mixed)
        self.assertEqual(saved, FAKE_PEM.replace("\n", "\r\n"))
        self.assertNotIn("\r\r", saved)
        self.assertNotRegex(saved, r"(?<!\r)\n")

    def test_the_certificate_error_stops_through_fail(self):
        text = source("zscaler.ps1")
        self.assertNotRegex(text, r"(?m)^\s*exit\b")
        self.assertNotIn("Pause-Window", text)
        self.assertRegex(text, r"(?s)\n\s*3 \{.*?\bFail \(")

    def test_the_step_3_heading_is_printed_by_the_installer(self):
        self.assertNotIn("Step 3", source("zscaler.ps1"))
        self.assertIn("Step 3: checking for Zscaler", source("install.ps1"))


if __name__ == "__main__":
    unittest.main()
