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

- Windows x64 and a signed-in MultiTool Desktop.
- CPython 3.11–3.14 with pip. The OpenCode installer ships hash-pinned validator wheels for offline installation.
- OpenCode 2 for the standalone OpenCode workflow. The T3 installer can provision OpenCode CLI automatically. Use Node.js 22 or later for the optional direct ACP adapter.
- Live-tested with OpenCode 2.3.0 and T3 Code 0.1.13.

## Quick start

Run commands from this repository in PowerShell.

### OpenCode

```powershell
.\install.ps1
```

Restart MultiTool and reopen OpenCode. Select a model under **MultiTool Relay**. The provider ID is `multitool-local`, which keeps existing model selections routable.

```powershell
.\install.ps1 -Doctor
.\install.ps1 -Doctor -Live
```

Use `-Rollback` to restore the most recent installer change or `-Uninstall` to unregister the provider. Restart MultiTool after either operation.

### T3 Code

Close T3 Code and run this command from the repository.

```powershell
.\install.ps1 -T3
```

The installer registers Relay in MultiTool, configures the OpenCode provider and adds it to T3. It uses an existing supported OpenCode 2 CLI or downloads the pinned Windows x64 OpenCode 2.3.0 CLI and verifies its SHA-256. Use `-OpenCodeBinary` with an absolute path for a custom installation. T3 runs the CLI in the background. The OpenCode desktop app is optional.

Restart MultiTool, open T3 Code and select a model under **MultiTool Relay (OpenCode)**. Use **Supervised** in the composer for OpenCode's approval prompts. T3 uses the project's OpenCode configuration, skills and MCP servers.

Run `.\install.ps1 -T3 -Doctor -Live` to check the registration, model catalog and a live reply. Close T3 Code before `.\install.ps1 -T3 -Uninstall`. It unregisters the integration and caches the CLI and model limits for reinstalls. For sessions owned directly by MultiTool, see the [optional ACP setup](ACP.md).

## Compatibility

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
