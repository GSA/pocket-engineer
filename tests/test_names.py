"""A rename touches one line per language: the product slug and the installer name are defined once.

windows/shortcuts.ps1 is left out because GSA/the_engineer pins a copy of it by hash.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SOURCES = {
    "PowerShell": [p for p in sorted((REPO / "windows").glob("*.ps1")) if p.name != "shortcuts.ps1"],
    "bash": [REPO / "linux" / "install.sh"],
    "Python": [REPO / "linux" / "usai.py"],
}


def count(language, name):
    return sum(len(re.findall(re.escape(name), f.read_text())) for f in SOURCES[language])


class NamesAreDefinedOnce(unittest.TestCase):
    def test_the_installer_name_has_one_definition_where_it_is_used(self):
        for language in ("PowerShell", "Python"):
            self.assertEqual(count(language, "Install Engineer"), 1, language)

    def test_the_product_slug_has_one_definition_per_language(self):
        for language in SOURCES:
            self.assertEqual(count(language, "pocket-engineer"), 1, language)


if __name__ == "__main__":
    unittest.main()
