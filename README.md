# Pocket Engineer

Pocket Engineer installs an AI assistant powered by GSA's **USAi** models on
your Windows PC with one double-click. No Linux or command-line setup is
required.

You choose what to install:

- **GitHub Copilot CLI** (default), **Pi**, or both
- **AI usage dashboard** (optional): a private browser view of your past AI
  sessions and token usage

Everything runs locally on your PC inside Ubuntu on Windows Subsystem for Linux
(WSL). Your USAi key stays in one private file on your machine.

> **Want full developer tools?** If you work in Git repositories and want
> isolated agent workspaces (Forge), task tracking (Kata), and automated
> second-model code review (roborev), use
> [Engineer](https://github.com/GSA/the_engineer) instead.

## What you need

- Windows 10 or 11 with local administrator rights
- The GSA network or VPN
- A **USAi API key** (from the USAi portal)
- 3 GB of free disk space and about 15 minutes

## Install

Follow these steps in order:

1. On this GitHub page, click the green **Code** button, then click **Download ZIP**.
2. Unzip the downloaded file, open the folder, and double-click **Install Engineer**.
   If Windows shows "Windows protected your PC", click **More info**, then click **Run anyway**.
3. If Windows asks to turn on WSL, click **Yes**. If Windows asks to restart,
   restart your PC and double-click **Install Engineer** again.
4. Create an Ubuntu username and password when prompted. They are separate from
   your Windows login. **Remember this password** — the installer asks for it
   when installing Linux packages.
5. The installer checks for Zscaler (GSA's web filter) and copies its root
   certificate from Windows into Ubuntu. If it cannot find the certificate,
   follow [Zscaler certificate](#zscaler-certificate) below.
6. Choose **Copilot** (press Enter), **Pi**, or **both**, then choose whether
   to add the **AI usage dashboard**.
7. Right-click to paste your USAi key when prompted (the key stays hidden),
   then press **Enter**.

If setup stops, fix what the message describes and double-click
**Install Engineer** again. It continues where it left off. You can re-run it
any time to add Pi, Copilot, or the usage dashboard.

## Desktop shortcuts

| Shortcut | What it opens |
| --- | --- |
| **Copilot (AI assistant)** | Refreshes the USAi model list, lets you pick a model (press Enter to keep your last choice), and opens Copilot |
| **Pi (AI assistant)** | Refreshes the USAi model list and opens Pi (type `/model` inside Pi to switch models) |
| **Update USAi key** | Validates and saves a replacement USAi API key |
| **AI usage dashboard** | Opens AgentsView in your browser to search past sessions and track usage |

*Note: On USAi, Copilot CLI works with Claude models only, so its menu lists
only Claude models. Pi supports Claude, OpenAI, and Gemini models.*

<p align="center">
  <img src="https://raw.githubusercontent.com/kenn-io/agentsview/docs-generated-assets/screenshots/dashboard.png" alt="AI usage dashboard (AgentsView) showing session history and usage" width="720">
</p>

*Optional AI usage dashboard (AgentsView), served locally on your PC.*

## Getting started with AI work

AI assistants work best when you guide them like a fast, capable junior
colleague:

- **Great first tasks:** summarizing documents or spreadsheets, drafting memos
  or emails, cleaning up CSV data, writing scripts, and explaining unfamiliar
  code step by step.
- **Work in one folder per task:** Put the files for a task in a dedicated
  folder and start the assistant in that folder so it sees the right context.
- **Ask for a plan before big changes:** Start with: *"Read the files in this
  folder, ask me any clarifying questions, and give me a short step-by-step
  plan before you edit anything."*
- **Keep steps small:** Ask for one clear outcome at a time. Long chats lose
  earlier details; start a fresh session when you switch topics.
- **Verify every result:** AI models sound confident even when they make
  mistakes. Check numbers, dates, citations, and file edits before sharing them.
- **Keep secrets out of prompts:** Never paste API keys, passwords, or
  restricted credentials into chat.

## Update your USAi key

Run this whenever you rotate your key or an old key expires:

1. Copy your new key from the USAi portal.
2. Double-click **Update USAi key** on your desktop.
3. Right-click to paste the key (input stays hidden) and press **Enter**.

Pocket Engineer checks the key with USAi before saving it. If USAi rejects the
key, your existing key stays unchanged. Running Pi and Copilot windows use the
new key on their next request.

## Zscaler certificate

On Zscaler networks, Ubuntu needs Zscaler's root certificate to download updates.
The installer checks two places automatically:

1. A file named `zscaler-root.crt` (or `.cer` / `.pem`) next to **Install Engineer**.
2. Your Windows certificate store (the same store Microsoft Edge uses).

If neither has it, the installer stops with instructions:

1. Ask a teammate who already installed Pocket Engineer for their
   `zscaler-root.crt` (saved at `%LOCALAPPDATA%\Engineer\zscaler-root.crt`).
2. Copy that file into your unzipped folder next to **Install Engineer**.
3. Double-click **Install Engineer** again.

The root certificate is public (not a secret), so sharing it with teammates is
safe, though it should not be committed to this repository.

## Troubleshooting

1. Double-click **Install Engineer** again — re-running repairs common setup
   issues.
2. Still stuck? Send a screenshot of the message to your team channel.
   **Never include your USAi key in a screenshot or message.**

## Technical details

Inside Ubuntu (24.04+ on WSL2), `linux/install.sh` installs pinned,
SHA-256-verified copies of Node.js, Pi (`@earendil-works/pi-coding-agent`),
Copilot CLI (`@github/copilot`), and AgentsView under
`~/.local/share/pocket-engineer`. Outside that folder, it installs only missing
base packages (`curl`, `python3`, `xz-utils`, `ca-certificates`) and, on
Zscaler networks, registers `/usr/local/share/ca-certificates/zscaler-root.crt`.

`~/.local/share/pocket-engineer/usai.py` connects each tool to USAi
(`https://api.gsa.usai.gov/api/v1`):

- `usai.py pi` — updates the `usai` provider in `~/.pi/agent/models.json`
  (preserving other providers) and launches Pi.
- `usai.py copilot` — launches Copilot CLI with `COPILOT_PROVIDER_*` variables
  for USAi while keeping your `~/.copilot` settings intact.
- `usai.py key` — writes your key to `~/.config/pocket-engineer/usai-api-key`
  (`0600`). Pi and Copilot call `usai.py print-key` per request, so the key
  never enters config files, CLI arguments, or environment variables.
- `usai.py dashboard [PORT]` — serves AgentsView at `http://127.0.0.1:18088/`
  (or another `PORT`) over your local Pi and Copilot session directories.
- `usai.py installed` — prints which of `pi`, `copilot` and `agentsview` are
  installed. `pi`, `copilot` and `dashboard` check their tool first, so a
  missing tool fails before any USAi call or config write.
- `usai.py migrate` — moves an earlier `simple-engineer` installation
  (`~/.local/share/simple-engineer` and `~/.config/simple-engineer`, including
  your saved key) to `pocket-engineer`. The installer runs it once, after it
  installs the base packages and before it creates the install folder, so
  re-running the installer migrates old installs. No other
  command migrates, so `print-key` (run for every model request) never reads
  your shell rc files. Migration is best effort: a step that fails prints one
  warning, and the other steps still run. The key stays a regular file with mode `0600`.

## Tests

`python3 -m unittest discover tests` runs the migration and private-file tests.
They use synthetic data and a scratch `HOME` under `.scratch/` (git-ignored).
