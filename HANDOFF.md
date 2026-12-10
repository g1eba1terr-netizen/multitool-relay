# MultiTool Relay handoff

Private Windows x64 beta. See [README.md](README.md) for installation and [VALIDATION.md](VALIDATION.md) for recorded live and automated checks.

## Current status

- Local OpenAI-compatible bridge (`127.0.0.1:37923`) powered by a signed-in MultiTool Desktop session, supporting OpenCode 2 (`2.3.0`–`2.5.1`) and T3 Code (`0.1.13`) through the built-in OpenCode driver.
- Three installer targets (`-Target OpenCode`, `-Target T3`, `-Target Both`), prerequisite checks, `-Doctor`/`-Live`, `-Rollback`, reversible `-T3 -Uninstall`, and full `-Uninstall -Purge`.
- Live Windows UI runs with `deepseek-v4.1-flash` verified browser access in both harnesses (OpenCode Code Mode browser without hints; T3 native `preview_*` browser with `-opencode.browser` disabled), file read/edit, permission prompt and denial, safe shell execution, project skills, and local MCP.

## Known gaps

- `deepseek-v4.1-flash` and `gigachat-4-moa` are the most reliable models for multi-step tool chains. Older `deepseek-v4-flash` and ordinary `gigachat-4` still have intermittent early-stop or timeout issues on longer chains.
- Neither `max_tokens` nor `max_completion_tokens` enforces an upstream generation limit. Forced `tool_choice` modes are not enforced. Provider-side cancellation and billing cutoff remain unverified.
- No supported MultiTool SDK interface for native per-request `tools` + `tool_calls` (without prompt-emulated tool envelopes) has been confirmed.
- T3 Code `0.1.13` may cosmetically label the custom provider model as unavailable in an active thread even while responses succeed; retest after upgrading T3 Code (e.g. `0.1.15`).
- Attachments (images/PDF) and audio/video rejection are verified in OpenCode and HTTP tests; T3 attachment handling and other models on OpenCode `2.5.1` remain to be rechecked.

Keep accounts, keys, sessions, logs and app data out of commits. The wheelhouse is for offline installation. Use a normal signed-in MultiTool Desktop session.
