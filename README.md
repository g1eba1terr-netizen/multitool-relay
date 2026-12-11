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

**MultiTool Relay** lets you use models from your signed-in **MultiTool Desktop** app (DeepSeek V4.1 Flash, GigaChat 4 MoA, and more) directly inside **OpenCode 2** and **T3 Code** on Windows.

You don't need to configure projects inside MultiTool — just keep MultiTool Desktop running and signed in. Your projects, file edits, terminal commands, Git workflows, approval prompts, skills, MCP servers, and built-in browsers work inside OpenCode and T3 Code just like built-in models.

> [!NOTE]
> MultiTool, OpenCode, and T3 Code are independent products. MultiTool Relay is a local bridge (`127.0.0.1`) that runs exclusively on your machine using your active MultiTool Desktop session.

---

## What works

Both **OpenCode 2** and **T3 Code** get the full coding workflow with MultiTool models:

- **Files & code:** reading, searching, editing, and patching files in your workspace.
- **Terminal:** running shell commands, tests, and build scripts.
- **Safety & approvals:** interactive approve/deny prompts for edits and commands (choose **Supervised** mode in T3 Code).
- **Extensions:** project skills (`SKILL.md`), MCP servers, Git integration, and each app's built-in browser.
- **Attachments:** images (PNG, JPEG, WebP) and text PDFs on all models; scanned/image PDFs natively on GigaChat 4 MoA.
- **Other clients:** the local bridge at `http://127.0.0.1:37923` exposes both OpenAI API (`/v1/chat/completions`) and Anthropic API (`/v1/messages`, e.g. for Claude Code), plus `/health` diagnostics.

```mermaid
flowchart LR
    OC["OpenCode 2"] --> Relay["MultiTool Relay\n127.0.0.1:37923"]
    T3["T3 Code"] --> Relay
    Other["OpenAI / Anthropic\nclients"] --> Relay
    Relay --> MT["MultiTool Desktop\n(signed-in session)"]
    MT --> Models["DeepSeek V4.1 Flash\nGigaChat 4 MoA\nDeepSeek V4 Flash · GigaChat 4"]
```

---

## Requirements

| Requirement | Notes |
| --- | --- |
| **Windows 10 or 11 (64-bit)** | Installs into your user profile — no administrator rights required. |
| **[MultiTool Desktop](https://multitool.works/)** | Sign in to your account and keep the app running while using Relay. |
| **[Python 3.11–3.14 (64-bit)](https://www.python.org/downloads/windows/)** | Standard CPython with `pip`. Detected automatically via `PATH` or `py.exe`. |
| **[OpenCode 2](https://opencode.ai/download)** and/or **[T3 Code](https://t3.codes/download)** | In T3-only mode, the installer can automatically download and verify the required OpenCode CLI if missing. |

Tested with **OpenCode 2.3.0–2.5.1** and **T3 Code 0.1.13**.

---

## 1-minute setup

1. Download and extract the repository ZIP (or clone with Git).
2. Close **T3 Code** if it is currently running.
3. Double-click **`install.cmd`** or run it from PowerShell in the repository folder:

```powershell
.\install.cmd
```

Pick an option from the menu (or pass it directly):

| Menu option | Best for | Non-interactive command |
| --- | --- | --- |
| `1. OpenCode only` | Using Relay in OpenCode 2 only | `.\install.cmd -Target OpenCode` |
| `2. T3 Code only` | Using Relay in T3 Code only | `.\install.cmd -Target T3` |
| `3. OpenCode and T3 Code` | Using Relay in both apps | `.\install.cmd -Target Both` |

4. **Restart MultiTool Desktop**, then open your client:
   - In **OpenCode**, select a model under **MultiTool Relay**.
   - In **T3 Code**, select **MultiTool Relay (OpenCode) → MultiTool DeepSeek V4.1 Flash** (select **Supervised** for approval prompts).

Use `-OpenCodeBinary <path>` if your OpenCode 2 CLI is in a custom location.

---

## Which model to choose

| Model | Tools, MCP & browser | Images | PDF | Recommendation |
| --- | --- | --- | --- | --- |
| **MultiTool DeepSeek V4.1 Flash** | Excellent | Yes | Text PDF | **Default choice** for coding, shell, MCP, skills, and browser tasks. |
| **MultiTool GigaChat 4 MoA** | Excellent | Yes | Text & scans | Best choice for scanned/image PDFs and multi-step tasks. |
| **MultiTool DeepSeek V4 Flash** | Basic | Yes | Text PDF | Good for short tasks; may stop early on long multi-step chains. |
| **MultiTool GigaChat 4** | Basic | Yes | Text PDF | Good for simple queries; slower on multi-step workflows. |

### Good to know
- **Keep MultiTool Desktop running** in the background (you can minimize it).
- **Responses appear all at once** after each tool-enabled step rather than streaming word-by-word — this is expected.
- **Audio and video** attachments are not supported.

---

## Verify, upgrade & uninstall

### Run a live health check

```powershell
.\install.cmd -Monitor              # open Live Monitor in browser (thinking, output, tool history)
.\install.cmd -Status               # quick status line in terminal
.\install.cmd -Doctor -Live         # OpenCode-only setup
.\install.cmd -T3 -Doctor -Live     # T3 Code or Both setup
```

### Upgrade to a newer version

Close T3 Code, download the latest version, re-run `.\install.cmd -Target <OpenCode|T3|Both>`, and restart MultiTool. Your projects, chats, local key, and custom model limits are preserved.

### Rollback or completely remove

- **Undo the last installer change:** `.\install.cmd -Rollback`
- **Temporary disable** (keeps saved model limits): `.\install.cmd -T3 -Uninstall`
- **Complete removal** (close MultiTool, T3 Code, and OpenCode first):

```powershell
.\install.cmd -Uninstall -Purge
```

Removal only unregisters Relay and deletes its own data folder — your apps, accounts, projects, chats, and other providers remain untouched.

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

---

[Compatibility & Verification](VALIDATION.md) · [Direct ACP Setup](ACP.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md) · [License](LICENSE)
