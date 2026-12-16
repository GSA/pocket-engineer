"""Checks that README.md stays accurate. Run: python3 -m unittest discover tests

Reads only tracked files; uses no data beyond the repository itself.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
README = (REPO / "README.md").read_text()
INSTALL_SH = (REPO / "linux/install.sh").read_text()
USAI_PY = (REPO / "linux/usai.py").read_text()


def technical_details():
    return README.split("## Technical details", 1)[1].split("\n## ", 1)[0]


class VerificationClaims(unittest.TestCase):
    def test_sha256_is_claimed_only_for_downloads_the_installer_hash_checks(self):
        hashed = sorted(re.findall(r"^(\w+)_SHA256=", INSTALL_SH, re.M))
        self.assertEqual(hashed, ["AGENTSVIEW", "NODE"])
        text = " ".join(technical_details().split())
        claim = next(s for s in re.split(r"(?<=[.;]) ", text) if "SHA-256" in s)
        self.assertIn("Node.js", claim)
        self.assertIn("AgentsView", claim)
        self.assertNotIn("Pi", claim)
        self.assertNotIn("Copilot", claim)

    def test_npm_packages_are_described_as_version_pinned_not_hash_checked(self):
        text = " ".join(technical_details().split())
        self.assertRegex(text, r"(?i)npm[^.]*pinned to a version[^.]*not hash-checked")

    def test_every_sha256_mention_is_in_technical_details(self):
        self.assertEqual(README.count("SHA-256"), technical_details().count("SHA-256"))


class NamedThingsExist(unittest.TestCase):
    def test_repository_paths_exist(self):
        paths = set(re.findall(r"`((?:linux|windows|tests)/[\w./-]+)`", README))
        self.assertIn("linux/install.sh", paths)
        for path in paths:
            self.assertTrue((REPO / path).exists(), path)

    def test_usai_commands_exist(self):
        commands = set(re.findall(r"usai\.py ([a-z-]+)", README))
        self.assertIn("migrate", commands)
        for command in commands:
            self.assertIn(f'"{command}":' , USAI_PY, command)

    def test_test_command_finds_tests(self):
        self.assertIn("python3 -m unittest discover tests", README)
        self.assertTrue(list((REPO / "tests").glob("test_*.py")))


class Brevity(unittest.TestCase):
    def test_technical_details_is_short(self):
        self.assertLessEqual(len(technical_details().strip().splitlines()), 5)

    def test_dashboard_port_is_not_documented(self):
        self.assertNotIn("18088", README)


if __name__ == "__main__":
    unittest.main()
