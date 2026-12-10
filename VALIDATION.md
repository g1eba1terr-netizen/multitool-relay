# R7.3 validation

The isolated HTTP tests cover nested types, numeric constraints, missing and extra fields, malformed request bodies, duplicate JSON keys, local schema references, and refusal of remote references.
Queue tests prove a queued disconnect is never dispatched, an active disconnect frees the client slot, and late or duplicate worker completions are refused. Four concurrent submissions under one explicit idempotency key yield one admission and three conflicts.
The archived suite is run against the actual package, separately from the live Windows installation.

## Live Windows, MultiTool + OpenCode
- deepseek-v4.1-flash: six diagnostic cases passed; only expected file changed: True; session: end_turn.
- gigachat-4-moa: six diagnostic cases passed; only expected file changed: True; session: end_turn.
- fault: terminal command executions: 1; resumed or next response OK: True.
- cancel: terminal command executions: 1; resumed or next response OK: True.

Dependency lock verified by pip from bundled wheels. Context settings remained unchanged.
Exactly-once terminal execution cannot be guaranteed across all clients and process restarts. Immediate provider-side cancellation and billing effects are not guaranteed.

## DeepSeek V4 Flash recovery, 2026-12-10

Tested with the signed-in MultiTool Desktop, the modified bridge loaded from a separate project, and OpenCode CLI 2.3.0 in a separate profile. The existing bridge installation was left in place.

- Normal reply: OpenCode completed one read of a synthetic fixture and returned the exact marker.
- Mixed reply with a valid schema: the bridge recorded one format retry and emitted one read. OpenCode completed that read and stopped normally. Its final text included the correct marker and the read output header.
- Invalid argument schema: the retry reached schema validation, returned HTTP 422, and yielded zero tool calls in OpenCode.
- The manually created test profile initially used the singular `provider` key and returned `provider.no-route`. The R7.3 installer already writes the OpenCode V2 key `providers`. Using that key in the test profile resolved the routing error.
- The installer-generated configuration passed a separate OpenCode CLI 2.3.0 smoke test. OpenCode resolved the local key reference and sent the expected model to a synthetic loopback endpoint. The same isolated profile passed reinstall, update, rollback, and uninstall checks.

A supported MultiTool SDK interface that returns structured calls for execution by an external client remains unconfirmed.

## OpenCode 2.3.0 tool integration, 2026-12-10

Live MultiTool Desktop and OpenCode CLI ran synthetic projects. Tool completion events, file contents, and shell output were checked independently of the model's final report.

- DeepSeek V4.1 Flash and GigaChat MoA loaded a project skill, obtained a marker from a local MCP server, read and edited a Python fixture, and ran a shell test that verified the edit.
- DeepSeek V4 Flash completed skill, MCP, and read in the combined scenario, then reported success prematurely. A separate focused run verified read, edit, and shell on the same model.
- Ordinary GigaChat 4 completed skill, MCP, and read, then exceeded the 200-second combined test window. A separate read/edit/shell run completed in 156 seconds.
- DeepSeek V4.1 Flash used one Code Mode `execute` call with `Promise.all` to invoke two OpenCode V2 plugin tools and returned both distinct markers.
- Local HTTP tests verify opt-in parallel call groups in JSON and SSE. An invalid member or a disabled group yields HTTP 422 before any call is emitted.
- Both DeepSeek Flash versions returned two indexed SSE calls with distinct IDs from the installed bridge and used both marker results in the next response.
- DeepSeek V4.1 Flash used a test OpenCode subagent and returned its marker. A separate read of a denied synthetic file failed with Permission denied and exposed no marker.
- The global OpenCode 2.3.0 profile timed out activating the registry entry for opencode-skill-creator. The official 0.3.8 package loaded through a local V2 wrapper. In the working profile all four bridge models were listed, and a separate skill plus local MCP workflow completed. The old profile file was backed up before replacing registration.
- An ACP v1 client started OpenCode, selected the bridge model, received a completed read tool event, and got the exact marker with an end_turn stop.

## Remaining compatibility checks, 2026-12-10

Verified on Windows with the installed bridge, MultiTool Desktop, and OpenCode 2.3.0. Attachments and marker strings were synthetic. No bridge runtime files were changed during the audit.

- All 14 advertised model/mode combinations returned the exact marker, including older DeepSeek V4 Flash Max. OpenCode's model selector with the #max suffix also produced a verified Max request. An unsupported MoA mode returned HTTP 400.
- All four models read a PNG marker. Ordinary GigaChat 4 also read the PNG in Low and High. DeepSeek V4.1 Flash read JPEG and WebP and returned two distinct markers from two images in one request.
- GigaChat 4 MoA returned the exact marker from both a text PDF and an image-only PDF through the HTTP bridge and through OpenCode file attachments. V4.1 Flash returned the exact marker from an OpenCode PNG attachment.
- The bridge rejected a PDF on DeepSeek, a remote URL, malformed image data, audio/video media types, five attachments, and an attachment over the local size limit.
- Live disconnect during streaming reached the worker's cancelled state, emitted no tool call, and allowed the next request to finish. OpenCode ACP also returned cancelled after a text chunk and then end_turn with the exact marker on a new prompt in the same session. Upstream generation and billing cutoff were outside the observed boundary.
- With the original timeout settings, a queued request timed out at 60.1 seconds with HTTP 503, an active request timed out at 180.0 seconds with HTTP 504, and the late worker result returned HTTP 410. All seven local regression scripts passed.
- DeepSeek V4.1 Flash reported 336 completion tokens with max_tokens=16 and 696 with max_completion_tokens=16. Those parameters do not enforce a generation limit.
- tool_choice=none prevented tool calls. tool_choice=required accepted a plain answer, and forcing alpha allowed the model to request beta. Forced selection is not enforced.
- Ordinary GigaChat 4 Low read the PNG marker in three consecutive probes. The combined audit still failed after 232 seconds, with 10 retries after HTTP 502, a worker session_prompt_failed status, and no tool calls. The separate short read/edit/shell workflow remains verified.
- Older DeepSeek V4 Flash again ended the combined workflow early after skill and MCP calls. No edit or test was recorded. The separate focused read/edit/shell workflow remains verified.

## MultiTool Relay 0.1.0-beta.1

- Installed both integrations in the regular Windows profiles. T3 Code read a synthetic file through native ACP and repeated its marker in the same chat. OpenCode completed one read through the Relay provider and returned the same exact marker.
- The local protocol, HTTP and installer suites passed, including scoped T3 provider registration, repeat installation and unregistration.

## T3 Code through the built-in OpenCode driver

- With T3 Code 0.1.13, OpenCode 2.3.0 and a signed-in MultiTool Desktop on Windows, DeepSeek V4.1 Flash returned markers from a workspace file, a project skill and a local MCP tool. A separate thread used OpenCode to edit a synthetic file and run an `echo` command. The edited marker was verified on disk.
- In T3 Desktop's Supervised mode, a rejected edit left the fixture unchanged. A new request asked for approval again, and a single approval applied the edit. The benign `echo` command ran without an approval prompt in this mode.
- A direct ACP write prototype changed a synthetic file without emitting the expected permission request. The direct adapter remains limited to text and optional workspace reads. The T3 coding workflow uses OpenCode's permission handling.
- After restarting MultiTool, the OpenCode bridge passed a live DeepSeek check, and the existing T3 thread recalled the exact previous shell marker on a follow-up.

## One-command T3 installation

- `install.ps1 -T3` created the MultiTool, OpenCode and T3 registrations on an isolated Windows profile with no OpenCode CLI. It downloaded the pinned Windows x64 release, verified both hashes, and the installed CLI reported `opencode v2.3.0`.
- Installer regression tests cover repeat install, rollback of all three configurations, uninstall and reinstall with custom model limits, provider ID collision, invalid binaries and ZIP hash mismatch.
- The Windows installation was unregistered and restored from a fresh GitHub clone of installer revision `6d80e2d`. The three registrations, all four custom model limits and other provider settings matched after reinstallation. A second run reported no changes. The live diagnostic found four models and received the expected DeepSeek reply.
- After reinstall, T3 ran a new DeepSeek V4.1 Flash thread that returned independent markers from a file, a project skill and local MCP. A follow-up edited the fixture and reported the expected shell output. The edit was verified on disk, and an earlier T3 thread was still available.
- `install.ps1 -Uninstall -Purge` removed the real, downloaded CLI and its Relay runtime in the isolated bootstrap profile. The T3 history fixture remained available. The regression suite also covers repeat cleanup and preservation of a CLI installed outside Relay's directory and a T3 provider sharing its managed CLI.
- The working installation passed `install.ps1 -T3 -Doctor -Live` from Windows PowerShell 5.1, including the four-model catalog and a live DeepSeek reply.
- Three installer targets were exercised with separate Windows profiles. OpenCode-only added the global OpenCode provider and completed a native read. T3-only left that profile's global OpenCode config absent and returned the marker through T3 using the dedicated config. Both added both registrations and returned the same marker in both clients. The first T3 attempt in Both returned a tool call as text, and the next turn completed the read.
- OpenCode Desktop's `client` fixture had a project-wide deny rule. With prompts enabled for unlisted tools, the Relay model used OpenCode Code Mode to open and inspect a local test page. T3 used its own preview browser and returned the same independent heading after discovering `preview_*`. A new T3 thread exposed a malformed DeepSeek reply with repeated DSML delimiters; the regression suite checks a fresh structured retry and verifies that the malformed output is not emitted.
- Live UI verification on Windows with MultiTool Desktop `1.0.20261208`, OpenCode Desktop `2.5.1` (`opencode v2.5.1`), T3 Code `0.1.13`, and `deepseek-v4.1-flash` (`e429d23`):
  - OpenCode Desktop opened a fresh local page in a new thread from an ordinary Russian prompt without mentioning Code Mode, logged an actual Chromium `GET /` on the local server, and returned `RELAY_OC_BROWSER_84219`.
  - In a separate project (`relay-verify-project`) with project-scoped `ask` rules for edits and shell, both OpenCode Desktop `2.5.1` and T3 Code `0.1.13` (Supervised mode) read `sample.txt` (`RELAY_FILE_READ_61042`), loaded project skill `relay-verify-skill` (`RELAY_SKILL_77415`), invoked local MCP tool `relay_ping` (`RELAY_MCP_90328:oc_check` / `RELAY_MCP_90328:t3_check`, logged by the MCP server), respected permission denial (leaving `sample.txt` unchanged on disk), applied the edit after approval (`status=beta_oc` / `status=beta_t3` verified on disk), and executed approved `echo` shell commands (`RELAY_SHELL_OC_55123` / `RELAY_SHELL_T3_55124`).
  - Isolated-profile PowerShell runs of `install.ps1` verified missing-dependency reporting (Python, MultiTool, T3, OpenCode CLI) and install plus `-Uninstall -Purge` (and reversible `-T3 -Uninstall`) across `-Target OpenCode`, `-Target T3`, and `-Target Both`, preserving apps, accounts, unrelated providers/plugins, projects, and chats.
