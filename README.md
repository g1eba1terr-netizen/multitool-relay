# MultiTool → OpenCode Bridge · R7.3 beta

Windows x64. Install Python with pip (bundled wheels for CPython 3.11–3.14; live-tested on 3.14), MultiTool and OpenCode Desktop. MultiTool must already be signed in through its normal UI.

From the extracted directory:

- Install/update: run install.ps1 from PowerShell, then start or restart MultiTool. Reopen OpenCode or run opencode reload if needed.
- Check: install.ps1 -Doctor. Add -Live for one short DeepSeek request.
- Roll back the last bridge file/config change: install.ps1 -Rollback. Restart MultiTool to load it.
- Unregister the bridge: install.ps1 -Uninstall.

The installer uses hash-pinned, bundled validator wheels and does not fetch packages from the internet. It keeps valid configured context limits when updating. Local validator files may remain after rollback or uninstallation; they are inert without this bridge. A fresh installation uses conservative defaults.

## R7.3

- Validates tool arguments against the supplied JSON Schema, including nested fields. Remote schema references are not retrieved. Uses the standard Draft2020-12 validator and its local registry. Invalid request/tool catalog returns 400; invalid tool response returns 422 and is not dispatched. OpenCode owns permissions and tool execution.
- Drops disconnected queued clients, releases disconnected active client slots, refuses late and repeated worker results, and attempts to abort the associated MultiTool session when its SDK supports it. The client queue and the upstream worker are separate. Immediate stop of generation or token billing is not guaranteed.
- Accepts an optional Idempotency-Key HTTP request header. An admitted key is not admitted again during the 10-minute in-memory window. This is not persisted and does not guess a key when a client omits it. The bridge cannot guarantee exactly-once shell execution across restarts or arbitrary client retries.
- Preserves the R7.2 MoA GCML/JSON recovery and DeepSeek token usage reporting.

See VALIDATION.md. Run node test_engine.mjs, node test_reliability.mjs, node test_moa_recovery.mjs, python test_bridge.py, python test_hardening.py, and python test_install.py to verify locally.

