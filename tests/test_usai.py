"""Tests for linux/usai.py migration and private-file writing. Run: python3 -m unittest discover tests

Scratch HOME directories live inside the work tree (.scratch/), never in /tmp.
All data is synthetic.
"""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import fixtures  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
USAI = REPO / "linux" / "usai.py"
SCRATCH = REPO / ".scratch" / "tests"
GOLDEN = json.loads((Path(__file__).parent / "golden" / "migration.json").read_text())


class ScratchHome(unittest.TestCase):
    def setUp(self):
        self.home = SCRATCH / self.id().split(".", 1)[1]
        shutil.rmtree(self.home, ignore_errors=True)
        self.home.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.home, True)

    def run_usai(self, *args, code=None):
        env = {**os.environ, "HOME": str(self.home)}
        if code is None:
            cmd = [sys.executable, str(USAI), *args]
        else:
            cmd = [sys.executable, "-c", code]
        return subprocess.run(cmd, env=env, capture_output=True, text=True)


class MigrateCommand(ScratchHome):
    def test_every_fixture_matches_the_pre_change_result(self):
        # GOLDEN was captured from the old bash migration, which matched the old Python one.
        for name, build in fixtures.FIXTURES.items():
            with self.subTest(fixture=name):
                home = self.home / name
                home.mkdir()
                build(home)
                result = subprocess.run([sys.executable, str(USAI), "migrate"],
                                        env={**os.environ, "HOME": str(home)}, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(fixtures.snapshot(home), GOLDEN[name])

    def test_migrate_twice_changes_nothing(self):
        fixtures.old_only(self.home)
        fixtures.rc_files(self.home)
        self.run_usai("migrate")
        first = fixtures.snapshot(self.home)
        self.assertEqual(self.run_usai("migrate").returncode, 0)
        self.assertEqual(fixtures.snapshot(self.home), first)

    def test_migrated_key_is_a_private_regular_file(self):
        fixtures.old_only(self.home)
        self.run_usai("migrate")
        key = self.home / ".config/pocket-engineer/usai-api-key"
        self.assertTrue(stat.S_ISREG(key.lstat().st_mode))
        self.assertEqual(stat.S_IMODE(key.lstat().st_mode), 0o600)

    def test_an_unreadable_rc_file_is_skipped_with_a_warning(self):
        fixtures.old_only(self.home)
        fixtures.rc_files(self.home)
        (self.home / ".bashrc").unlink()
        (self.home / ".bashrc").mkdir()   # a directory is not a file: skipped quietly
        broken = self.home / ".bash_aliases"
        broken.write_bytes(b"\xff\xfe .local/share/simple-engineer\n")
        broken.chmod(0)
        if os.access(broken, os.R_OK):
            self.skipTest("running as a user that ignores file modes")
        result = self.run_usai("migrate")
        broken.chmod(0o644)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(".bash_aliases", result.stderr)
        self.assertTrue((self.home / ".config/pocket-engineer/usai-api-key").is_file())
        self.assertIn(".local/share/pocket-engineer", (self.home / ".profile").read_text())


class NoMigrationOnRequests(ScratchHome):
    AUDIT = (
        "import sys, runpy\n"
        "opened = []\n"
        "sys.addaudithook(lambda e, a: opened.append(str(a[0])) if e == 'open' else None)\n"
        "sys.argv = ['usai.py'] + {args!r}\n"
        "try:\n"
        "    runpy.run_path({usai!r}, run_name='__main__')\n"
        "except SystemExit:\n"
        "    pass\n"
        "sys.stderr.write('OPENED ' + repr(opened))\n"
    )

    def audited(self, *args):
        return self.run_usai(code=self.AUDIT.format(args=list(args), usai=str(USAI)))

    def test_print_key_opens_no_rc_files(self):
        fixtures.new_only_already_migrated(self.home)
        fixtures.rc_files(self.home)
        result = self.audited("print-key")
        self.assertEqual(result.stdout.strip(), fixtures.KEY_A)
        opened = result.stderr.split("OPENED ", 1)[1]
        for rc in (".bashrc", ".profile", ".zshrc", ".bash_aliases", "config.fish", "models.json"):
            self.assertNotIn(rc, opened)
        self.assertIn("usai-api-key", opened)

    def test_print_key_does_not_rewrite_legacy_rc_files(self):
        fixtures.new_only_already_migrated(self.home)
        fixtures.rc_files(self.home)
        before = fixtures.snapshot(self.home)
        self.run_usai("print-key")
        self.assertEqual(fixtures.snapshot(self.home), before)


class WritePrivate(ScratchHome):
    def load(self):
        code = ("import sys; sys.path.insert(0, %r); import usai; "
                "from pathlib import Path\n" % str(USAI.parent))
        return code

    def write(self, rel, text, extra=""):
        code = self.load() + f"usai.write_private(Path({str(self.home / rel)!r}), {text!r}{extra})\n"
        return self.run_usai(code=code)

    def test_writes_a_private_regular_file(self):
        result = self.write("d/key", "secret\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.home / "d/key"
        self.assertEqual(path.read_text(), "secret\n")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)

    def test_a_loose_old_tmp_file_does_not_set_the_mode(self):
        fixtures.put(self.home, "d/key.tmp", "stale", 0o644)
        self.write("d/key", "secret\n")
        path = self.home / "d/key"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertFalse((self.home / "d/key.tmp").exists())

    def test_a_tmp_symlink_is_not_followed(self):
        victim = fixtures.put(self.home, "victim.txt", "keep me", 0o644)
        fixtures.link(self.home, "d/key.tmp", str(victim))
        self.write("d/key", "secret\n")
        path = self.home / "d/key"
        self.assertTrue(stat.S_ISREG(path.lstat().st_mode))
        self.assertEqual(stat.S_IMODE(path.lstat().st_mode), 0o600)
        self.assertEqual(victim.read_text(), "keep me")
        self.assertEqual(stat.S_IMODE(victim.stat().st_mode), 0o644)

    def test_a_failed_write_leaves_no_tmp_file(self):
        (self.home / "d").mkdir()
        (self.home / "d/key").mkdir()   # os.replace cannot put a file over a directory
        result = self.write("d/key", "secret\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / "d/key.tmp").exists())

    def test_errors_callback_receives_the_failure(self):
        (self.home / "d").mkdir()
        (self.home / "d/key").mkdir()
        code = self.load() + (
            "seen = []\n"
            f"usai.write_private(Path({str(self.home / 'd/key')!r}), 'x', errors=seen)\n"
            "print(len(seen), isinstance(seen[0], OSError))\n")
        result = self.run_usai(code=code)
        self.assertEqual(result.stdout.split(), ["1", "True"], result.stderr)
        self.assertFalse((self.home / "d/key.tmp").exists())


def fake_tool(home, rel):
    """Install a fake executable under the app dir that records its arguments in $HOME/<name>.args."""
    path = home / ".local/share/pocket-engineer" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'#!/bin/sh\necho "$@" > "$HOME/{path.name}.args"\n')
    path.chmod(0o755)
    return path


def save_key(home):
    fixtures.put(home, ".config/pocket-engineer/usai-api-key", fixtures.KEY_A + "\n", 0o600)


class MissingTool(ScratchHome):
    def test_pi_fails_before_writing_pi_config(self):
        save_key(self.home)
        result = self.run_usai("pi")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.count("not installed"), 1, result.stderr)
        self.assertNotIn("connected", result.stdout)
        self.assertFalse((self.home / ".pi").exists())

    def test_copilot_fails_before_writing_settings(self):
        save_key(self.home)
        result = self.run_usai("copilot")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.count("not installed"), 1, result.stderr)
        self.assertFalse((self.home / ".config/pocket-engineer/settings.json").exists())
        self.assertFalse((self.home / ".config/pocket-engineer/usai-models.json").exists())

    def test_a_missing_tool_is_reported_before_asking_for_a_key(self):
        result = self.run_usai("pi")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Pi is not installed", result.stderr)
        self.assertNotIn("No USAi key", result.stdout)


class InstalledCommand(ScratchHome):
    def test_prints_nothing_with_no_tools(self):
        result = self.run_usai("installed")
        self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_prints_the_names_of_executables_that_exist(self):
        fake_tool(self.home, "npm/bin/pi")
        fake_tool(self.home, "bin/agentsview")
        result = self.run_usai("installed")
        self.assertEqual(result.stdout.split(), ["pi", "agentsview"])

    def test_ignores_files_that_are_not_executable(self):
        fake_tool(self.home, "npm/bin/copilot").chmod(0o644)
        self.assertEqual(self.run_usai("installed").stdout, "")


class DashboardCommand(ScratchHome):
    def args_seen(self):
        return (self.home / "agentsview.args").read_text().split()

    def test_default_port_is_18088(self):
        fake_tool(self.home, "bin/agentsview")
        self.run_usai("dashboard")
        self.assertEqual(self.args_seen()[self.args_seen().index("--port") + 1], "18088")

    def test_port_argument_is_passed_on(self):
        fake_tool(self.home, "bin/agentsview")
        self.run_usai("dashboard", "19001")
        self.assertEqual(self.args_seen()[self.args_seen().index("--port") + 1], "19001")

    def test_a_bad_port_is_refused(self):
        fake_tool(self.home, "bin/agentsview")
        result = self.run_usai("dashboard", "http")
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.home / "agentsview.args").exists())

    def test_missing_dashboard_is_reported(self):
        result = self.run_usai("dashboard")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not installed", result.stderr)


class Usage(ScratchHome):
    def test_no_arguments_print_usage_and_exit_2(self):
        result = self.run_usai()
        self.assertEqual(result.returncode, 2)
        self.assertIn("usai.py installed", result.stderr)

    def test_unknown_command_prints_usage_and_exit_2(self):
        self.assertEqual(self.run_usai("nonsense").returncode, 2)

    def test_print_key_without_a_key_exits_1(self):
        result = self.run_usai("print-key")
        self.assertEqual((result.returncode, result.stdout), (1, ""))


class UsaiServer(ScratchHome):
    """A local stand-in for USAi that answers every request with one status."""

    def serve(self, status, body=b"{}"):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}/api/v1"

    def run_main(self, url, *args):
        code = ("import sys; sys.path.insert(0, %r); import usai\n"
                "usai.BASE_URL = %r\n"
                "sys.exit(usai.main(%r))\n" % (str(USAI.parent), url, list(args)))
        return self.run_usai(code=code)


class RejectedKey(UsaiServer):
    def test_fetch_models_raises_key_rejected_on_401_and_403(self):
        for status in (401, 403):
            with self.subTest(status=status):
                url = self.serve(status)
                code = ("import sys; sys.path.insert(0, %r); import usai\n"
                        "usai.BASE_URL = %r\n"
                        "try:\n    usai.fetch_models('k')\nexcept usai.KeyRejected:\n    print('rejected')\n"
                        % (str(USAI.parent), url))
                self.assertEqual(self.run_usai(code=code).stdout.strip(), "rejected")

    def test_pi_stops_when_the_saved_key_is_rejected(self):
        save_key(self.home)
        fake_tool(self.home, "npm/bin/pi")
        result = self.run_main(self.serve(401), "pi")
        self.assertEqual(result.returncode, 1)
        self.assertIn("rejected your saved key", result.stderr)
        self.assertFalse((self.home / ".pi").exists())
        self.assertFalse((self.home / "pi.args").exists())


class ToolLaunch(UsaiServer):
    def test_pi_writes_config_then_starts_pi_with_the_arguments(self):
        save_key(self.home)
        fake_tool(self.home, "npm/bin/pi")
        models = json.dumps({"data": [{"id": "claude-sonnet-5.5"}, {"id": "text-embedding-005"}]}).encode()
        result = self.run_main(self.serve(200, models), "pi", "--hello")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / "pi.args").read_text().split(), ["--hello"])
        config = json.loads((self.home / ".pi/agent/models.json").read_text())
        self.assertEqual([m["id"] for m in config["providers"]["usai"]["models"]], ["claude-sonnet-5.5"])

    def test_copilot_saves_its_model_then_starts_copilot(self):
        save_key(self.home)
        fake_tool(self.home, "npm/bin/copilot")
        models = json.dumps({"data": [{"id": "claude-sonnet-5.5"}, {"id": "gpt-6.1-x"}]}).encode()
        result = self.run_main(self.serve(200, models), "copilot", "--hello")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / "copilot.args").read_text().split(), ["--hello"])
        settings = json.loads((self.home / ".config/pocket-engineer/settings.json").read_text())
        self.assertEqual(settings["copilot_model"], "claude-sonnet-5.5")


class LauncherCallers(unittest.TestCase):
    def text(self, rel):
        return (REPO / rel).read_text()

    def test_install_sh_lists_tools_through_usai_py(self):
        text = self.text("linux/install.sh")
        self.assertIn('usai.py" installed', text)
        self.assertNotIn("-x \"$app/npm/bin/pi\"", text)

    def test_install_ps1_lists_tools_through_usai_py(self):
        text = self.text("windows/install.ps1")
        self.assertIn("$Launcher installed", text)
        self.assertNotIn("basename", text)

    def test_the_windows_dashboard_passes_its_port_to_usai_py(self):
        self.assertIn("dashboard $DashboardPort", self.text("windows/Engineer.ps1"))

    def test_common_ps1_inlines_the_app_directory(self):
        self.assertNotIn("$AppDir", self.text("windows/common.ps1") + self.text("windows/install.ps1"))


class InstallerScript(unittest.TestCase):
    def test_install_sh_has_no_bash_migration(self):
        text = (REPO / "linux/install.sh").read_text()
        self.assertNotIn("migrate_legacy", text)
        self.assertNotIn("SIMPLE_ENGINEER_SOURCE", text)
        self.assertIn("\"$here/usai.py\" migrate", text)

    def test_install_sh_migrates_after_installing_apt_packages_and_before_creating_dirs(self):
        text = (REPO / "linux/install.sh").read_text()
        self.assertLess(text.index("apt-get install"), text.index("\"$here/usai.py\" migrate"))
        self.assertLess(text.index("\"$here/usai.py\" migrate"), text.index('mkdir -p "$app/bin"'))

    def test_install_sh_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", str(REPO / "linux/install.sh")]).returncode, 0)


class InstallerDownloads(unittest.TestCase):
    """Run the real install.sh with fake curl/dpkg-query and synthetic archives."""

    NODE_VERSION = "24.11.1"
    AGENTSVIEW_VERSION = "0.48.0"

    def setUp(self):
        self.root = SCRATCH / self.id().split(".", 1)[1]
        shutil.rmtree(self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home, self.web, self.fakebin = (self.root / n for n in ("home", "web", "bin"))
        for d in (self.home, self.web, self.fakebin):
            d.mkdir(parents=True)
        self.calls = self.root / "curl-calls"
        self.calls.touch()
        self.node_archive = self.make_archive(
            f"node-v{self.NODE_VERSION}-linux-x64.tar.xz", "J",
            f"node-v{self.NODE_VERSION}-linux-x64/bin/node",
            f'#!/bin/sh\nif [ "$1" = --version ]; then echo v{self.NODE_VERSION}; else echo 1.5.2; fi\n')
        self.agentsview_archive = self.make_archive(
            f"agentsview_{self.AGENTSVIEW_VERSION}_linux_amd64.tar.gz", "z", "agentsview",
            f'#!/bin/sh\necho "agentsview v{self.AGENTSVIEW_VERSION} synthetic"\n')
        self.write_fake("dpkg-query", "echo ok installed")
        self.write_fake("curl", (
            'while [ $# -gt 0 ]; do case "$1" in -o) out=$2; shift 2;; http*) url=$1; shift;; *) shift;; esac; done\n'
            f'echo "$url" >> "{self.calls}"\n'
            f'cp "{self.web}/$(basename "$url")" "$out"\n'))
        pins = {"NODE_SHA256": self.node_archive, "AGENTSVIEW_SHA256": self.agentsview_archive}
        script = (REPO / "linux/install.sh").read_text()
        for name, archive in pins.items():
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            script = re.sub(rf"^{name}=\w+$", f"{name}={digest}", script, flags=re.M)
        (self.root / "install.sh").write_text(script)
        shutil.copy(USAI, self.root / "usai.py")

    def make_archive(self, name, flag, member, content):
        staging = self.root / f"staging-{name}"
        path = staging / member
        path.parent.mkdir(parents=True)
        path.write_text(content)
        path.chmod(0o755)
        archive = self.web / name
        top = member.split("/")[0]
        subprocess.run(["tar", f"-c{flag}f", str(archive), "-C", str(staging), top], check=True)
        return archive

    def write_fake(self, name, body):
        path = self.fakebin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def install(self):
        env = {**os.environ, "HOME": str(self.home), "PATH": f"{self.fakebin}:{os.environ['PATH']}"}
        return subprocess.run(["bash", str(self.root / "install.sh"), "pi", "agentsview"],
                              env=env, capture_output=True, text=True)

    @property
    def app(self):
        return self.home / ".local/share/pocket-engineer"

    def test_fresh_install_unpacks_node_and_agentsview_and_leaves_no_download_files(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.app / "node/bin/node").exists())
        self.assertTrue((self.app / "bin/agentsview").exists())
        self.assertEqual(sorted(p.name for p in self.app.iterdir()), ["bin", "node", "usai.py"])

    def test_rerun_does_not_download_again(self):
        self.assertEqual(self.install().returncode, 0)
        downloads = self.calls.read_text().splitlines()
        self.assertEqual(len(downloads), 2)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls.read_text().splitlines(), downloads)

    def test_corrupted_download_fails_and_leaves_no_partial_files(self):
        self.node_archive.write_bytes(b"corrupted")
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("did NOT match", result.stderr)
        self.assertEqual([p.name for p in self.app.iterdir()], ["bin"])
        self.assertEqual(list((self.app / "bin").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
