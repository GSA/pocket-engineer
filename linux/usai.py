#!/usr/bin/env python3
"""Connect Pi and GitHub Copilot CLI to USAi.

Commands:
  usai.py migrate     move an old simple-engineer install to the current name (the installer runs this)
  usai.py key         save a new USAi key (checked with USAi first)
  usai.py ensure-key  ask for a key only if none is saved yet
  usai.py print-key   print the saved key (Pi and Copilot run this for each request)
  usai.py pi          refresh the USAi model list, then open Pi
  usai.py copilot     refresh the USAi model list, choose a model, then open Copilot
  usai.py dashboard [PORT]  run the AgentsView usage dashboard on PORT (default 18088; if installed)
  usai.py installed   print the names of the installed tools (pi, copilot, agentsview), one per line

pi, copilot and dashboard check that their tool is installed before they change any settings.

The key is kept in one private file and never placed in settings, arguments or
environment variables.
"""

import filecmp
import getpass
import json
import os
import shlex
import shutil
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path

APP_NAME = "pocket-engineer"
RERUN = 'Run "Install Engineer" again'

BASE_URL = "https://api.gsa.usai.gov/api/v1"
HOME = Path.home()
APP = HOME / ".local/share" / APP_NAME
CONFIG = HOME / ".config" / APP_NAME
KEY_FILE = CONFIG / "usai-api-key"
MODELS_FILE = CONFIG / "usai-models.json"
SETTINGS_FILE = CONFIG / "settings.json"
PI_DIR = HOME / ".pi/agent"
# Installed tools: name -> (path under APP, label used in messages).
TOOLS = {"pi": ("npm/bin/pi", "Pi"), "copilot": ("npm/bin/copilot", "Copilot"),
         "agentsview": ("bin/agentsview", "The AI usage dashboard")}
CA_BUNDLE = "/etc/ssl/certs/ca-certificates.crt"

# --- Legacy migration from simple-engineer (remove once all installs have migrated) ---
# Error policy: the migration is best effort. A step that fails prints one warning on
# stderr, and the next step still runs. The command exits 0, so an old install never
# blocks a new one. The installer runs it once (`usai.py migrate`); no other command does.
LEGACY_APP_NAME = "simple-engineer"


def _warn(what, error):
    print(f"warning: migration skipped {what}: {error}", file=sys.stderr)


def _migrate_dir(parent):
    old = parent / LEGACY_APP_NAME
    new = parent / APP_NAME
    if old.is_symlink() or not old.is_dir():
        return
    if new.is_symlink():
        new.unlink()
    if not new.exists():
        new.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
        old.symlink_to(APP_NAME)
        return
    if new.is_dir():
        for item in list(old.iterdir()):
            target = new / item.name
            if not target.exists() and not target.is_symlink():
                shutil.move(str(item), str(target))
            elif item.name == KEY_FILE.name and target.is_file() and target.stat().st_size == 0:
                shutil.move(str(item), str(target))
            elif item.name != KEY_FILE.name or (
                item.is_file() and target.is_file() and filecmp.cmp(str(item), str(target), shallow=False)
            ):
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item)
                else:
                    item.unlink()
        try:
            old.rmdir()
            old.symlink_to(APP_NAME)
        except OSError:
            pass


def _rewrite_legacy_paths(path):
    if not path.is_file() or path.is_symlink():
        return
    original = path.read_text(encoding="utf-8", errors="surrogateescape")
    updated = (
        original
        .replace(f".local/share/{LEGACY_APP_NAME}", f".local/share/{APP_NAME}")
        .replace(f".config/{LEGACY_APP_NAME}", f".config/{APP_NAME}")
    )
    if updated != original:
        write_private(path, updated, mode=stat.S_IMODE(path.stat().st_mode))


def _repoint_link(entry):
    target = os.readlink(entry)
    old_part, new_part = f".local/share/{LEGACY_APP_NAME}", f".local/share/{APP_NAME}"
    if old_part in target:
        tmp_link = entry.with_name(entry.name + ".tmp")
        tmp_link.unlink(missing_ok=True)
        tmp_link.symlink_to(target.replace(old_part, new_part))
        os.replace(tmp_link, entry)


def _tighten_modes():
    if CONFIG.is_dir() and not CONFIG.is_symlink():
        os.chmod(CONFIG, 0o700)
        for path in (KEY_FILE, MODELS_FILE, SETTINGS_FILE):
            if path.is_file() and not path.is_symlink():
                os.chmod(path, 0o600)
    if APP.is_dir() and not APP.is_symlink():
        os.chmod(APP, 0o700)


def migrate_legacy_install():
    steps = [(str(parent), _migrate_dir, parent) for parent in (HOME / ".local/share", HOME / ".config")]
    steps.append(("permissions", _tighten_modes))
    steps += [(str(rc), _rewrite_legacy_paths, rc) for rc in (
        HOME / ".bashrc", HOME / ".bash_profile", HOME / ".bash_aliases", HOME / ".profile",
        HOME / ".zshrc", HOME / ".zprofile", HOME / ".zshenv",
        HOME / ".config/fish/config.fish", PI_DIR / "models.json")]
    local_bin = HOME / ".local/bin"
    try:
        entries = [entry for entry in local_bin.iterdir() if entry.is_symlink()] if local_bin.is_dir() else []
    except OSError as error:
        _warn(str(local_bin), error)
        entries = []
    steps += [(str(entry), _repoint_link, entry) for entry in entries]
    for what, step, *args in steps:
        try:
            step(*args)
        except (OSError, shutil.Error) as error:
            _warn(what, error)
# --- End legacy migration ---

DEFAULT_MODEL = "claude-sonnet-5.5"
# Copilot completes tool calls on USAi only with Claude models (checked with Copilot CLI 1.0.111).
CLAUDE_PREFIXES = ("claude-", "claude_")
CHAT_PREFIXES = CLAUDE_PREFIXES + ("gpt-", "gpt_", "gemini-")
FALLBACK_MODELS = ["claude-haiku-5.5", "claude-opus-5.5", DEFAULT_MODEL, "gemini-4-argon",
                   "gpt-6.1-sol-latest-guardrails-defaultv2"]
# Below the providers' ~1M windows; models not listed keep each tool's defaults.
MODEL_LIMITS = {
    **{model: {"contextWindow": 400_000, "maxTokens": 32_000} for model in (
        "claude-haiku-5.5", "claude-opus-5", "claude-opus-5.5", "claude-sonnet-5.5", "gemini-4-argon")},
    **{model: {"contextWindow": 272_000, "maxTokens": 32_000} for model in (
        "gpt-5.6-sol-latest-guardrails-defaultv2", "gpt-6.1-sol-latest-guardrails-defaultv2")},
}
INHERITED_SECRETS = ("USAI_API_KEY", "COPILOT_PROVIDER_API_KEY", "COPILOT_PROVIDER_BEARER_TOKEN",
                     "COPILOT_PROVIDER_HEADERS", "COPILOT_PROVIDERS_CONFIG")


class Problem(Exception):
    pass


class KeyRejected(Problem):
    """USAi answered 401 or 403 for the key."""


def write_private(path, text, mode=0o600, errors=None):
    """Write text to path through a fresh temporary file, so the result is a regular file with this mode.

    A leftover or symlinked path.tmp is removed first, never followed or reused. The temporary
    file is removed if the write fails. A failure is raised, or added to the list `errors` if given.
    """
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.unlink(missing_ok=True)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as stream:
            stream.write(text)
        os.chmod(temporary, mode)   # the umask may have removed bits at creation
        os.replace(temporary, path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        if errors is None:
            raise
        errors.append(error)


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return default


def write_json(path, value):
    write_private(path, json.dumps(value, indent=2) + "\n")


def clean_key(key):
    key = key.strip()
    if not key or len(key) > 8192 or any(not 33 <= ord(c) <= 126 for c in key):
        raise Problem("That does not look like a USAi key (it must be one piece of text with no spaces).")
    return key


def load_key():
    try:
        return clean_key(KEY_FILE.read_text())
    except FileNotFoundError:
        return None


def fetch_models(key, timeout=30):
    """Return the model IDs USAi offers for this key."""
    request = urllib.request.Request(BASE_URL + "/models", headers={
        "Authorization": "Bearer " + key, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise KeyRejected from None
        raise
    ids = sorted({entry["id"] for entry in payload.get("data", [])
                  if isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"].strip()})
    if not ids:
        raise Problem("USAi returned an empty model list.")
    return ids


def key_command():
    if not sys.stdin.isatty():
        raise Problem("Run this in a terminal window; the key is never accepted any other way.")
    print("Paste your USAi API key. It stays hidden while you paste and is never shown.")
    key = clean_key(getpass.getpass("USAi API key: "))
    try:
        write_json(MODELS_FILE, {"models": fetch_models(key)})
    except KeyRejected:
        raise Problem("USAi rejected this key. Check that you copied all of it, then try again. "
                      "Nothing was changed.") from None
    except urllib.error.HTTPError as error:
        raise Problem(f"USAi could not check the key (HTTP {error.code}). Nothing was changed.") from None
    except (OSError, ValueError):
        print("Could not reach USAi to check the key (are you on the GSA network or VPN?).")
        if input("Save the key anyway? [y/N] ").strip().lower() not in ("y", "yes"):
            raise Problem("Nothing was changed.") from None
    write_private(KEY_FILE, key + "\n")
    print("Your USAi key is saved. Pi and Copilot use it from their next request.")


def require_key():
    if load_key():
        return
    print("No USAi key is saved yet.")
    key_command()


def refresh_models():
    """Return the current USAi model list, falling back to the last saved list when offline."""
    try:
        ids = fetch_models(load_key(), timeout=10)
        write_json(MODELS_FILE, {"models": ids})
        return ids
    except KeyRejected:
        raise Problem("USAi rejected your saved key. Double-click \"Update USAi key\" "
                      "and paste a new one.") from None
    except urllib.error.HTTPError as error:
        reason = f"HTTP {error.code}"
    except (OSError, ValueError, Problem) as error:
        reason = str(error) or type(error).__name__
    ids = read_json(MODELS_FILE, {}).get("models") or FALLBACK_MODELS
    print(f"Could not refresh the model list from USAi ({reason}); using the last saved list.")
    return ids


def chat_models(ids, prefixes=CHAT_PREFIXES):
    return [model for model in ids if model.startswith(prefixes)]


def preferred(models, current):
    for model in (current, DEFAULT_MODEL):
        if model in models:
            return model
    return models[0]


def key_command_line():
    return shlex.join([sys.executable, str(Path(__file__).resolve()), "print-key"])


def tool_env():
    env = {name: value for name, value in os.environ.items() if name not in INHERITED_SECRETS}
    env["PATH"] = os.pathsep.join([str(APP / "npm/bin"), str(APP / "node/bin"), env.get("PATH", "")])
    if Path(CA_BUNDLE).is_file():
        env.setdefault("NODE_EXTRA_CA_CERTS", CA_BUNDLE)
    return env


def tool_binary(name):
    """Return the path of an installed tool, or raise Problem. Call this before changing any settings."""
    path, label = TOOLS[name]
    binary = APP / path
    if not os.access(binary, os.X_OK):
        raise Problem(f"{label} is not installed. {RERUN} to add it.")
    return str(binary)


def run_tool(binary, args, env):
    os.execve(binary, [binary, *args], env)


def configure_pi(ids):
    """Point Pi's "usai" provider at USAi with the current model list; other providers are kept."""
    models = chat_models(ids)
    if not models:
        raise Problem("USAi offers no chat models for Pi right now.")
    path = PI_DIR / "models.json"
    config = read_json(path, {})
    config.setdefault("providers", {})["usai"] = {
        "baseUrl": BASE_URL,
        "api": "openai-completions",
        "apiKey": "!" + key_command_line(),
        "models": [{"id": model, "compat": {"supportsDeveloperRole": False}, **MODEL_LIMITS.get(model, {})}
                   for model in models],
    }
    write_json(path, config)
    settings_path = PI_DIR / "settings.json"
    settings = read_json(settings_path, {})
    current = settings.get("defaultModel") if settings.get("defaultProvider") == "usai" else None
    settings.update({"defaultProvider": "usai", "defaultModel": preferred(models, current)})
    write_json(settings_path, settings)
    print(f"Pi is connected to USAi ({len(models)} models; type /model in Pi to switch).")


def pi_command(args):
    binary = tool_binary("pi")
    require_key()
    configure_pi(refresh_models())
    env = tool_env()
    env["PI_OFFLINE"] = "1"   # no update checks; the USAi model list is refreshed above
    run_tool(binary, args, env)


def choose(models, current):
    if not sys.stdin.isatty() or len(models) == 1:
        return current
    print("\nUSAi models that work with Copilot:")
    for number, model in enumerate(models, 1):
        print(f"  {number:>2}. {model}{'   (last used)' if model == current else ''}")
    while True:
        answer = input(f"Press Enter for {current}, or type a number: ").strip()
        if not answer:
            return current
        if answer.isdigit() and 1 <= int(answer) <= len(models):
            return models[int(answer) - 1]
        if answer in models:
            return answer
        print("That is not one of the listed models.")


def copilot_command(args):
    binary = tool_binary("copilot")
    require_key()
    models = chat_models(refresh_models(), CLAUDE_PREFIXES)
    if not models:
        raise Problem("USAi offers no Claude models right now, and Copilot needs one.")
    settings = read_json(SETTINGS_FILE, {})
    model = choose(models, preferred(models, settings.get("copilot_model")))
    write_json(SETTINGS_FILE, {**settings, "copilot_model": model})
    env = tool_env()
    env.update({
        "COPILOT_PROVIDER_BASE_URL": BASE_URL,
        "COPILOT_PROVIDER_TYPE": "openai",
        "COPILOT_PROVIDER_API_KEY_COMMAND": key_command_line(),
        "COPILOT_MODEL": model,
        "COPILOT_AUTO_UPDATE": "false",
        # A providers file that does not exist, so a saved ~/.copilot/providers.json cannot replace USAi.
        "COPILOT_PROVIDERS_CONFIG": str(CONFIG / "copilot-providers.json"),
    })
    limits = MODEL_LIMITS.get(model)
    if limits:
        env["COPILOT_PROVIDER_MAX_PROMPT_TOKENS"] = str(limits["contextWindow"] - limits["maxTokens"])
        env["COPILOT_PROVIDER_MAX_OUTPUT_TOKENS"] = str(limits["maxTokens"])
    print(f"Copilot is connected to USAi model {model}.")
    run_tool(binary, args, env)


def dashboard_command(args):
    binary = tool_binary("agentsview")
    port = args[0] if args else "18088"
    if not (port.isdigit() and 1 <= int(port) <= 65535):
        raise Problem(f"{port!r} is not a port number (1 to 65535).")
    env = tool_env()
    env["AGENTSVIEW_TELEMETRY_ENABLED"] = "0"
    run_tool(binary, ["serve", "--host", "127.0.0.1", "--port", port, "--no-browser", "--no-update-check"], env)


def print_key_command():
    key = load_key()
    if not key:
        raise Problem("No USAi key is saved; double-click \"Update USAi key\".")
    print(key)


def installed_command():
    for name in TOOLS:
        if os.access(APP / TOOLS[name][0], os.X_OK):
            print(name)


COMMANDS = {
    "print-key": lambda args: print_key_command(),
    "migrate": lambda args: migrate_legacy_install(),
    "key": lambda args: key_command(),
    "ensure-key": lambda args: require_key(),
    "installed": lambda args: installed_command(),
    "pi": pi_command,
    "copilot": copilot_command,
    "dashboard": dashboard_command,
}


def main(argv):
    os.umask(0o077)
    handler = COMMANDS.get(argv[0] if argv else "")
    if handler is None:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        handler(argv[1:])
    except Problem as error:
        print(f"\n{error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
