"""Checks that README.md stays accurate. Run: python3 -m unittest discover tests

Reads only tracked files; uses no data beyond the repository itself.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
README = (REPO / "README.md").read_text()
INSTALL_SH = (REPO / "linux/install.sh").read_text()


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


if __name__ == "__main__":
    unittest.main()
