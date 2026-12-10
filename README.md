# MultiTool Relay

[Русский](README.ru.md)

Use models from your signed-in **MultiTool Desktop** in **OpenCode** or connect **MultiTool as an ACP agent** in **T3 Code**.

Windows x64 · Beta · MIT · Community-maintained

| Client | Connection | What runs where |
| --- | --- | --- |
| OpenCode 2 | Local OpenAI-compatible provider | MultiTool generates responses. OpenCode handles tools, approvals, skills and MCP. |
| T3 Code | Local ACP v1 agent | MultiTool keeps its own session and can read files in the registered project with the optional read-only mode. |

Relay connects to the desktop session already signed in on this machine. MultiTool, OpenCode and T3 Code are separate products. This is an independent project.

## Requirements

- Windows x64 and a signed-in MultiTool Desktop.
- CPython 3.11–3.14 with pip. The OpenCode installer ships hash-pinned validator wheels for offline installation.
- OpenCode 2 or T3 Code with local ACP providers as applicable. Use Node.js 22 or later for ACP.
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

Close T3 Code. Register the intended project and add the local ACP provider:

```powershell
python -B setup_acp.py 'C:\path\to\project' --global-worker --read-only
python -B setup_t3.py
```

Open the registered folder in MultiTool and restart it if it was already running during setup. In T3 Code, add that same folder as a project and choose **MultiTool Relay**. Omit `--read-only` for a text-only agent. See [ACP setup](ACP.md) for manual registration, multiple projects and removal.

## Compatibility

- OpenCode tools, skills, local MCP, plugins and subagents were tested with DeepSeek V4.1 Flash. GigaChat 4 MoA passed a combined read/edit/test workflow. Older V4 Flash and ordinary GigaChat 4 have intermittent failures on longer chains.
- Clients can request parallel tool-call groups explicitly. The bridge validates each call before it returns the group. Tool-format recovery is limited to one retry.
- PNG, JPEG and WebP inputs are supported. PDF is available with GigaChat 4 MoA. Audio, video and remote attachment URLs are rejected.
- ACP supports one active prompt per session, live cancellation and model selection. The T3 connection currently covers text and optional read-only access. Shell, file writes, client-supplied MCP, attachments and loading sessions after reconnecting remain outside the current ACP scope.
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
