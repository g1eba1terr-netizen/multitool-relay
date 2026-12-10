# MultiTool Relay

[Русский](README.ru.md)

Use models from your signed-in **MultiTool Desktop** in **OpenCode** or connect **MultiTool as an ACP agent** in **T3 Code**.

Windows x64 · Beta · MIT · Community-maintained

| Client | Connection | What runs where |
| --- | --- | --- |
| OpenCode 2 | Local OpenAI-compatible provider | MultiTool generates responses. OpenCode handles tools, approvals, skills and MCP. |
| T3 Code | Built-in OpenCode provider | T3 presents the chat and approval prompts. OpenCode runs the workspace tools, skills and MCP with MultiTool Relay models. |
| T3 Code | Optional direct ACP v1 agent | MultiTool owns the session and can read files in the registered project. |

Relay connects to the desktop session already signed in on this machine. MultiTool, OpenCode and T3 Code are separate products. This is an independent project.

## Requirements

- Windows 10 or 11 x64 and PowerShell.
- [MultiTool Desktop](https://multitool.works/) with a signed-in account and access to the models you want to use. Keep MultiTool running while using Relay.
- [64-bit CPython 3.11–3.14](https://www.python.org/downloads/windows/) with pip. The installer looks for `python.exe` on `PATH` and can use the Windows `py.exe` launcher.
- [T3 Code Desktop](https://t3.codes/download) for the T3 workflow, or [OpenCode 2](https://opencode.ai/download) to use Relay from OpenCode directly. The T3 installer provisions OpenCode CLI when needed. Node.js 22 or later is required for the optional direct ACP adapter.
- Live-tested with OpenCode 2.3.0–2.5.1 and T3 Code 0.1.13.

MultiTool is the only account required for Relay models. The installer generates the local Relay key. Use `opencode auth login` for other model providers and T3 Connect for remote access. Internet access is needed for MultiTool and for first-time CLI setup when OpenCode 2 is missing.

## Quick start

Clone the repository or download and extract its ZIP. A private repository requires GitHub access. Run the commands in PowerShell from the folder containing `install.ps1`.

```powershell
.\install.ps1
```

| Menu | Configuration | Without the menu |
| --- | --- | --- |
| 1. OpenCode only | Adds Relay to an installed OpenCode 2. | `.\install.ps1 -Target OpenCode` |
| 2. T3 Code only | Adds Relay to T3 with a dedicated OpenCode CLI config. | `.\install.ps1 -Target T3` |
| 3. OpenCode and T3 Code | Adds Relay to both installed clients. | `.\install.ps1 -Target Both` |

The installer checks the required apps. T3-only can download and verify the pinned OpenCode 2.3.0 CLI. Pass `-OpenCodeBinary` for a custom CLI location. Restart MultiTool and reopen your selected client. In OpenCode choose **MultiTool Relay**. In T3 choose a model in **MultiTool Relay (OpenCode)** and use **Supervised** for approval prompts.

```powershell
.\install.ps1 -Doctor
.\install.ps1 -Doctor -Live
```

Use `-Rollback` to restore the most recent installer change or `-Uninstall` to unregister the provider. Restart MultiTool after either operation.

Close T3 Code before installing or upgrading its provider. Run `.\install.ps1 -T3 -Doctor -Live` to check the T3 registration, model catalog and a live reply. If PowerShell policy prevents running scripts, run `.\install.cmd` (or `powershell -ExecutionPolicy Bypass -File .\install.ps1`) or `python -B setup_global.py --target t3` with `t3`, `opencode` or `both` as appropriate. To upgrade to a newer Relay version, close T3 Code, rerun the installer with your target, and restart MultiTool; your local key, model limits, projects and chats are preserved.

The T3 installer disables the older default direct ACP registration once. If an existing thread reports an `acpRegistry` session error, switch its model to a MultiTool model under **MultiTool Relay (OpenCode)**. T3 can [carry conversation context when switching providers](https://t3.codes/docs/portable-handoffs).

### Remove Relay

Close MultiTool, T3 Code and OpenCode sessions using Relay. Run one command to unregister the integration from all three applications in the current profile and remove Relay's managed files, including the downloaded CLI, local key and installer backups in its data directory.

```powershell
.\install.ps1 -Uninstall -Purge
```

The operation is scoped to Relay. For a reversible uninstall that keeps the CLI and model limits, use `.\install.ps1 -T3 -Uninstall`. Follow the [direct ACP instructions](ACP.md) for a separately installed ACP adapter.

## Compatibility

- The active harness supplies instructions, tools and approvals. Relay guides the model to discover nested tools through Code Mode. In T3 the provider uses T3's `preview_*` tools when agent browser access is enabled. In standalone OpenCode Desktop the browser belongs to OpenCode. [T3 browser documentation](https://t3.codes/docs/browser)

- OpenCode tools, skills, local MCP, plugins and subagents were tested with DeepSeek V4.1 Flash. GigaChat 4 MoA passed a combined read/edit/test workflow. Older V4 Flash and ordinary GigaChat 4 have intermittent failures on longer chains.
- Clients can request parallel tool-call groups explicitly. The bridge validates each call before it returns the group. Tool-format recovery is limited to one retry.
- PNG, JPEG and WebP inputs are supported. PDF is available with GigaChat 4 MoA. Audio, video and remote attachment URLs are rejected.
- Direct ACP supports one active prompt per session, live cancellation, model selection, text and optional workspace reads. Writes, shell, client-supplied MCP, attachments and session loading are outside the direct adapter's scope.
- `max_tokens` and `max_completion_tokens` do not enforce a hard upstream limit. Forced tool selection and provider-side billing cutoff are unverified or unsupported. See [validation](VALIDATION.md) for measured results.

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

Pass the OpenCode V2 CLI executable to `python -B test_install.py` for a routing and local-key check in an isolated profile.

[ACP setup](ACP.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
