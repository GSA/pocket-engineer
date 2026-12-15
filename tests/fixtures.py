"""Synthetic legacy-install fixtures and a tree snapshot, shared by the migration tests.

Every value here is made up. Fixtures are built inside a scratch HOME.
"""

import json
import os
import stat
from pathlib import Path

OLD = "simple-engineer"
NEW = "pocket-engineer"
KEY_A = "synthetic-key-AAAA"
KEY_B = "synthetic-key-BBBB"


def put(home, rel, text="", mode=0o644):
    path = Path(home) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    return path


def link(home, rel, target):
    path = Path(home) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(target)


def _old_install(home):
    put(home, f".local/share/{OLD}/usai.py", "# old launcher\n", 0o700)
    put(home, f".local/share/{OLD}/bin/tool", "tool\n", 0o755)
    put(home, f".config/{OLD}/usai-api-key", KEY_A + "\n", 0o644)
    put(home, f".config/{OLD}/usai-models.json", json.dumps({"models": ["m1"]}), 0o644)
    put(home, f".config/{OLD}/settings.json", "{}", 0o644)


def old_only(home):
    _old_install(home)


def mixed(home):
    _old_install(home)
    put(home, f".local/share/{NEW}/usai.py", "# new launcher\n", 0o700)
    put(home, f".local/share/{NEW}/bin/tool", "same name, new wins\n", 0o755)
    put(home, f".config/{NEW}/settings.json", '{"copilot_model": "m2"}', 0o600)
    put(home, f".config/{OLD}/extra.txt", "only in old\n")


def conflicting_key(home):
    _old_install(home)
    put(home, f".config/{NEW}/usai-api-key", KEY_B + "\n", 0o600)


def same_key(home):
    _old_install(home)
    put(home, f".config/{NEW}/usai-api-key", KEY_A + "\n", 0o644)


def empty_new_key(home):
    _old_install(home)
    put(home, f".config/{NEW}/usai-api-key", "", 0o600)


def symlinked_dirs(home):
    put(home, "elsewhere/app/usai.py", "# kept elsewhere\n", 0o700)
    put(home, f"elsewhere/cfg/usai-api-key", KEY_A + "\n", 0o644)
    link(home, f".local/share/{NEW}", "../../elsewhere/app")
    link(home, f".local/share/{OLD}", NEW)
    link(home, f".config/{OLD}", "../elsewhere/cfg")


def new_only_already_migrated(home):
    put(home, f".config/{NEW}/usai-api-key", KEY_A + "\n", 0o644)
    put(home, f".local/share/{NEW}/usai.py", "# new launcher\n", 0o755)
    link(home, f".config/{OLD}", NEW)


def rc_files(home):
    legacy = f'export PATH="$HOME/.local/share/{OLD}/bin:$PATH"\nsource ~/.config/{OLD}/env\n'
    put(home, ".bashrc", legacy, 0o644)
    put(home, ".profile", legacy, 0o600)
    put(home, ".zshrc", "# nothing legacy here\n", 0o644)
    put(home, ".config/fish/config.fish", f"set -x P $HOME/.local/share/{OLD}/bin\n", 0o644)
    put(home, ".pi/agent/models.json",
        json.dumps({"providers": {"usai": {"apiKey": f"!python3 /h/.local/share/{OLD}/usai.py print-key"}}}), 0o600)
    put(home, ".bash_aliases", legacy, 0o644)
    link(home, ".zprofile", ".bashrc")   # a symlinked rc file must be left alone


def local_bin_links(home):
    put(home, f".local/share/{OLD}/npm/bin/pi", "pi\n", 0o755)
    link(home, ".local/bin/pi", f"../share/{OLD}/npm/bin/pi")
    link(home, ".local/bin/other", "/usr/bin/env")
    put(home, ".local/bin/plain", "plain\n", 0o755)


FIXTURES = {f.__name__: f for f in (
    old_only, mixed, conflicting_key, same_key, empty_new_key, symlinked_dirs,
    new_only_already_migrated, rc_files, local_bin_links)}


def snapshot(home):
    """Return {relative path: description} for everything under home (links are not followed)."""
    home = Path(home)
    result = {}
    for root, dirs, files in os.walk(home):
        for name in sorted(dirs + files):
            path = Path(root) / name
            rel = str(path.relative_to(home))
            info = path.lstat()
            mode = stat.S_IMODE(info.st_mode)
            if stat.S_ISLNK(info.st_mode):
                result[rel] = f"link -> {os.readlink(path)}"
            elif stat.S_ISDIR(info.st_mode):
                result[rel] = f"dir {mode:04o}"
            else:
                result[rel] = f"file {mode:04o} {path.read_text()!r}"
    return dict(sorted(result.items()))
