# Verification & Compatibility

This document summarizes what has been verified with automated tests and live Windows runs for MultiTool Relay.

## Tested environment

- **OS:** Windows 10 / 11 x64
- **Clients:** OpenCode 2 (`2.3.0`–`2.5.1`) and T3 Code Desktop (`0.1.13`)
- **Backend:** Signed-in MultiTool Desktop session
- **Runtime:** 64-bit CPython 3.11–3.14, Node.js 22+

## Live workflow verification

All checks below were executed end-to-end through the real desktop apps, with independent verification of file contents on disk, MCP server call logs, local HTTP server hits, and permission dialogs.

| Capability | OpenCode Desktop 2.5.1 | T3 Code 0.1.13 (Supervised) | Notes |
| --- | --- | --- | --- |
| File read & edit | Verified | Verified | Disk changes verified independently |
| Permission prompt & denial | Verified (`Deny` / `Allow once`) | Verified (`Decline` / `Approve`) | Denied edits leave files untouched |
| Shell command execution | Verified | Verified | Executed through the active harness |
| Project skills (`SKILL.md`) | Verified | Verified | Loaded from `.opencode/skills/` |
| Local MCP tools | Verified | Verified | Verified via stdio MCP server logs |
| Built-in browser | Verified (OpenCode browser) | Verified (T3 `preview_*` browser) | No Code Mode hint required; `-opencode.browser` disabled in T3 |
| Plugins & subagents | Verified | — | Verified with `deepseek-v4.1-flash` |

## Model matrix

| Model | Agentic tool chains | Reasoning variants | Vision (PNG/JPEG/WebP) | PDF |
| --- | --- | --- | --- | --- |
| `deepseek-v4.1-flash` | **Recommended** | `low`, `medium`, `high`, `max` | Yes | Text PDF (extracted) |
| `gigachat-4-moa` | **Recommended** | Default | Yes | Yes (text & raster native) |
| `deepseek-v4-flash` | Short chains (intermittent early stop on long chains) | `low`, `medium`, `high`, `max` | Yes | Text PDF (extracted) |
| `gigachat-4` | Short chains (slower / timeouts on long chains) | `low`, `high` | Yes | Text PDF (extracted) |

Unsupported inputs (audio, video, remote attachment URLs, oversized files, and scanned PDFs without text on non-MoA models) are explicitly rejected by the local bridge.

## Installer & cleanup verification

Verified in isolated Windows profiles and CI (`windows-latest`):

- **Missing prerequisites:** clearly reports missing Python, MultiTool Desktop, T3 Code Desktop, or OpenCode 2 CLI without modifying any config files.
- **Install targets (`OpenCode`, `T3`, `Both`):**
  - `OpenCode` updates only the global OpenCode config and MultiTool plugin registration.
  - `T3` uses a dedicated `t3-opencode.json` without creating a global OpenCode config, and can download & SHA-256 verify the pinned OpenCode CLI when missing.
  - `Both` configures OpenCode and T3 together and cleans up any stale `t3-opencode.json`.
- **Upgrades, rollback, and uninstall:**
  - Re-running the installer is idempotent and preserves `local.key`, custom model limits, and unrelated providers/plugins.
  - `-Rollback` restores previous files byte-for-byte and refuses to overwrite later manual edits.
  - `-T3 -Uninstall` (reversible) preserves model limits and cached CLI; `-Uninstall -Purge` removes Relay registrations and managed files while leaving apps, accounts, projects, and chats untouched.

## Automated test suite

- **Protocol & recovery (`node`):** `test_engine.mjs`, `test_reliability.mjs`, `test_moa_recovery.mjs`, `test_deepseek_recovery.mjs`, `test_acp.mjs` — strict JSON/DSML/GCML parsing, one-shot malformed-tool retry, usage accounting, and direct ACP behavior.
- **HTTP bridge & hardening (`python`):** `test_bridge.py`, `test_hardening.py` — OpenAI `/v1/chat/completions`, Anthropic `/v1/messages` (`tool_use`/`tool_result` + SSE), `/health`, `/status-data`, Bearer-authenticated `/monitor-data`, `/cancel`, `/config`, JSON Schema validation, opt-in parallel tool-call groups, queue disconnect/cancellation, and idempotency keys.
- **Installer (`python`):** `test_install.py` — all three targets, interactive menu, `install.cmd`, widget script, session adapter and icon bundle deployment, rollback, uninstall/purge safety checks, and archive SHA-256 verification.
- **Session adapter** — Run `python -B test_relay_sessions.py` to check permission freshness, rejection of prompt submission, activity, timestamps, transcript ordering and T3 checkpoint data against fixtures.
- **Windows widget** — Run `python -B test_widget.py` for the demo checks. For a visual review, run `powershell.exe -STA -File .\widget.ps1 -Demo -Expanded`. Inspect the permission card, switch column layouts, open a conversation, mark a result read and hide and restore a session. In the stream view, scroll up, select text and open a history entry.

## Known limitations

- The widget reads the local OpenCode 2 API and T3 database projection. Client updates may affect these integrations. The live permission checks above cover the desktop clients. Individual OpenCode and live T3 permissions support one-time approval or rejection. Questions require the client.
- Opening a session requires the registered t3code or opencode protocol handler.
- The reader shows up to 24 recent messages and retains the last 40,000 characters of an oversized message. Relay step history keeps up to 8,192 characters per output and reasoning field, with a marker between preserved head and tail when clipped.
- When tools are enabled, responses are buffered before delivery so tool calls can be validated cleanly (no token-by-token streaming during tool-enabled turns).
- `max_tokens`, `max_completion_tokens`, and forced `tool_choice` are not enforced upstream.
- Upstream provider-side cancellation and billing cutoff are outside the local bridge's control.
- Direct ACP (`ACP.md`) is intentionally limited to text and optional workspace reads; full coding workflows in T3 use the OpenCode driver.
