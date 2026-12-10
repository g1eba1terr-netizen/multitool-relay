<p align="center">
  <img src="assets/cover.jpg" alt="MultiTool Relay — Local model bridge for OpenCode & T3 Code on Windows" width="100%">
</p>

<p align="center">
  <a href="https://github.com/g1eba1terr-netizen/multitool-relay/actions/workflows/test.yml"><img src="https://github.com/g1eba1terr-netizen/multitool-relay/actions/workflows/test.yml/badge.svg" alt="Windows CI"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6?logo=windows&logoColor=white" alt="Windows x64">
  <img src="https://img.shields.io/badge/python-3.11%E2%80%933.14-3776AB?logo=python&logoColor=white" alt="Python 3.11-3.14">
  <img src="https://img.shields.io/badge/license-MIT-22C55E" alt="MIT License">
</p>

<p align="center">
  <strong>English</strong> · <a href="README.ru.md">Русский</a>
</p>

---

**MultiTool Relay** connects models from your signed-in **MultiTool Desktop** session to **OpenCode 2** and **T3 Code** on Windows — while keeping full native control of sessions, tools, approvals, skills, MCP servers, and built-in browsers inside whichever client you launch.

> [!NOTE]
> MultiTool, OpenCode, and T3 Code are separate products. MultiTool Relay is an independent, community-maintained local bridge that connects only to the desktop session already signed in on your machine (`127.0.0.1`).

---

## How it works

MultiTool handles **model generation only**. The active client harness owns everything else:

```mermaid
flowchart LR
    OC["OpenCode 2 Desktop / CLI"] --> Relay["MultiTool Relay\n127.0.0.1:37923"]
    T3["T3 Code Desktop\n(OpenCode driver)"] --> Relay
    Relay --> MT["MultiTool Desktop\n(signed-in session)"]
    MT --> Models["DeepSeek V4.1 Flash\nGigaChat 4 MoA\nDeepSeek V4 Flash · GigaChat 4"]
```

| Client | Connection | What runs where |
| --- | --- | --- |
| **OpenCode 2** | Local OpenAI-compatible provider | MultiTool generates replies. OpenCode handles files, shell, approvals, skills, MCP, plugins, subagents, and its built-in browser. |
| **T3 Code** | Built-in OpenCode driver | T3 presents the chat, approval prompts (**Supervised**), and its native `preview_*` browser. OpenCode runs workspace tools, skills, and MCP using Relay models. |
| **T3 Code** *(optional)* | Direct ACP v1 agent | MultiTool owns the session directly (text + optional workspace reads). See [ACP.md](ACP.md). |
| **Claude Code / Anthropic SDK** | Local `/v1/messages` endpoint | Point `ANTHROPIC_BASE_URL` to `http://127.0.0.1:37923` with your local Relay key (`x-api-key` or `Bearer`) to use Relay models in Anthropic-compatible clients. |

---

## Requirements

- **Windows 10 or 11 (x64)**
- **[MultiTool Desktop](https://multitool.works/)** signed in to your account (keep it running while using Relay)
- **[64-bit CPython 3.11–3.14](https://www.python.org/downloads/windows/)** with `pip` (`python.exe` on `PATH` or Windows `py.exe` launcher)
- **[OpenCode 2](https://opencode.ai/download)** and/or **[T3 Code Desktop](https://t3.codes/download)**
  - In **T3-only** mode, Relay can automatically download and SHA-256 verify the pinned OpenCode CLI if OpenCode is not installed.
  - Node.js 22+ is only needed for the optional direct ACP adapter.

Live-tested with **OpenCode 2.3.0–2.5.1** and **T3 Code 0.1.13**.

---

## Quick start

1. Clone this repository or download and extract the ZIP.
2. Close **T3 Code** before installing or upgrading its provider.
3. Run the installer from the repository folder (double-click `install.cmd` or run in PowerShell):

```powershell
.\install.cmd
```

*(or `.\install.ps1` directly if PowerShell script execution is enabled)*

### Installation modes

| Interactive menu | What gets configured | Non-interactive command |
| --- | --- | --- |
| `1. OpenCode only` | Adds Relay to an installed OpenCode 2. | `.\install.cmd -Target OpenCode` |
| `2. T3 Code only` | Adds Relay to T3 with a dedicated CLI config (downloads OpenCode CLI if needed). | `.\install.cmd -Target T3` |
| `3. OpenCode and T3 Code` | Adds Relay to both installed clients. | `.\install.cmd -Target Both` |

4. **Restart MultiTool Desktop**, then open your client:
   - **OpenCode:** select a model under **MultiTool Relay**.
   - **T3 Code:** select a model under **MultiTool Relay (OpenCode)** and choose **Supervised** for approval prompts.

Pass `-OpenCodeBinary <path>` to point to a custom OpenCode 2 CLI executable. You can also run `python -B setup_global.py --target opencode|t3|both` directly.

---

## Diagnostics, upgrades & removal

### Verify installation

```powershell
.\install.cmd -Doctor -Live         # OpenCode mode
.\install.cmd -T3 -Doctor -Live     # T3 or Both mode
```

### Upgrade

Close T3 Code, download the new version, re-run `.\install.cmd -Target <OpenCode|T3|Both>`, and restart MultiTool. Your local key, custom model limits, projects, and chat history are preserved.

### Rollback or uninstall

- **Undo the last installer change:** `.\install.cmd -Rollback`
- **Reversible uninstall** (keeps cached CLI & saved model limits): `.\install.cmd -T3 -Uninstall`
- **Complete cleanup** (close MultiTool, T3, and OpenCode first):

```powershell
.\install.cmd -Uninstall -Purge
```

`-Uninstall -Purge` unregisters Relay from MultiTool, OpenCode, and T3 and removes Relay's own data directory, local key, cached CLI, and backups. Your apps, accounts, projects, unrelated providers, and chats remain untouched.

---

## Models & compatibility

| Model | Agentic tools & MCP | Vision (PNG/JPEG/WebP) | PDF | Notes |
| --- | --- | --- | --- | --- |
| **MultiTool DeepSeek V4.1 Flash** | Recommended | Yes | No | Best all-around model for multi-step coding, skills, MCP, and browser workflows. |
| **MultiTool GigaChat 4 MoA** | Recommended | Yes | Yes | Supports text and raster PDFs; verified on read/edit/test chains. |
| **MultiTool DeepSeek V4 Flash** | Short chains | Yes | No | Occasional early stops on long multi-tool chains. |
| **MultiTool GigaChat 4** | Short chains | Yes | No | Slower on multi-step workflows. |

### Good to know

- **Browser access:** In OpenCode Desktop, Relay uses OpenCode's built-in browser via Code Mode. In T3 Code, the OpenCode browser plugin is disabled automatically so T3 uses its own `preview_*` tools when agent browser access is enabled ([T3 browser docs](https://t3.codes/docs/browser)).
- **Tool validation & safety:** Every tool call is validated against the harness's JSON Schema before dispatch. Malformed model proposals are retried at most once and never executed outside the harness's permission rules.
- **Tool-turn buffering:** When tools are enabled, responses are buffered until the step finishes so malformed tool syntax never leaks into the chat UI.
- **Attachments:** PNG, JPEG, WebP (all models) and PDF (GigaChat 4 MoA) are supported. Audio, video, and remote attachment URLs are rejected.
- **Limits:** `max_tokens`, `max_completion_tokens`, and forced `tool_choice` are not enforced upstream. See [VALIDATION.md](VALIDATION.md) for the full compatibility matrix.

---

## Tests

```powershell
node test_engine.mjs
node test_reliability.mjs
node test_moa_recovery.mjs
node test_deepseek_recovery.mjs
node test_acp.mjs
python -B test_bridge.py
python -B test_hardening.py
python -B test_install.py
```

Pass an OpenCode 2 CLI path to `python -B test_install.py <path-to-opencode>` to include an end-to-end routing and local-key check in an isolated profile.

---

[Verification & Compatibility](VALIDATION.md) · [Direct ACP Setup](ACP.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md) · [License](LICENSE)
