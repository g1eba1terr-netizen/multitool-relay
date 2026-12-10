# MultiTool Relay for T3 Code

The optional adapter talks to MultiTool Desktop's in-process session SDK. It runs ACP v1 over standard input and output and uses a separate authenticated loopback connection to the MultiTool project worker. The OpenCode provider installation is independent of this adapter.

For the full coding workflow in T3 Code, use its [built-in OpenCode driver with Relay models](README.md#quick-start). Use direct ACP for sessions owned by MultiTool.

## Register a project

With MultiTool Desktop signed in and Node.js 22 or later available, run from the repository:

```powershell
python -B setup_acp.py 'C:\path\to\project' --global-worker --read-only
python -B setup_t3.py
```

Close T3 Code before running the registration commands. Open that folder as a project in MultiTool, then select the same project and **MultiTool Relay (ACP)** in T3 Code. If MultiTool was already running during setup, restart it. The default runtime is `%LOCALAPPDATA%\MultiToolAcp`, and the default worker port is `37933`.

`--global-worker` registers the plugin in MultiTool's own configuration and leaves the project's OpenCode configuration available for OpenCode. The ACP worker still binds its sessions to the chosen project. Omit `--read-only` for a text-only session.

For manual registration, go to **Settings → Providers → Add provider → Show more → Local ACP command**. Use the executable and two literal arguments printed by `setup_acp.py`. For a second project, pass a separate `--runtime` path and `--port`, then add that provider manually with a distinct name.

## Scope

- Text mode streams assistant text, supports switching connected models between turns, and keeps conversation context in the native MultiTool session. Cancel stops the active turn through the native session SDK. Provider-side billing cutoff is outside this interface.
- `--read-only` enables the native `read` tool under the registered workspace. ACP reports read tool status as it changes and emits the answer when MultiTool completes it. Tests verified a project-file read and denied reads outside the workspace, including through a Windows junction.
- The adapter currently supports one active prompt per session. Attachment prompts, client-supplied MCP servers, filesystem writes, shell execution, and ACP session loading are outside the current implementation. T3 Code's automatically supplied `t3-code` MCP server is ignored, so T3 can still create a session with the native tools available in this adapter.
- To unregister, close T3 Code and run `python -B setup_t3.py --unregister`. Run `setup_acp.py` with the same workspace, runtime and registration scope plus `--unregister`. Restart MultiTool to close the worker.

## Verification

Run `node test_acp.mjs` for a protocol test with a loopback SDK fixture.

The live Windows test used a signed-in MultiTool Desktop. It verified session context across prompts, a streamed answer, `cancelled` followed by a successful prompt in the same session, rejection of a different workspace, and read tool status updates. OpenCode did not forward these requests.

T3 Code v0.1.13 started the adapter as a local ACP command in an isolated profile. A T3 chat obtained the exact marker from a native MultiTool read and returned it again on a follow-up in the same chat.
