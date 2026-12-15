# Changelog

## 0.1.0-beta.17

- Hide quota rings for providers without a supported CLI. In the quota panel, offer an optional official CLI guide only when the matching desktop app is installed. Keep transient read errors separate from missing CLI and zero remaining quota.
- Prevent restarted apps from keeping the update output open. Compic can finish the signed update and reopen even while the restored MultiTool is running.


## 0.1.0-beta.16

- On a fresh, explicit install request, offer to close the verified idle MultiTool window that owns the Relay listener. Cancel and automatic retries never close an application or show the dialog.
- Recheck work and ownership before requesting a graceful close, reserve the bridge port before writing, and reopen only the application the wizard closed.
- Upgrade from an earlier waiting version once using the signed Setup over the existing installation. Keep user profiles and history.


## 0.1.0-beta.15

- Bring the selected icon navigation and quota rings into the regular Compic widget, with native accessible labels and no synthetic quota values.
- Use real Codex and Antigravity icons for the five-hour meters; show the DeepSeek model and known percentage on hover or keyboard focus.
- Keep the existing compact-eye animation and signed beta updater. The bridge runtime and client profiles are unchanged.

## 0.1.0-beta.14

- Use the signed downloaded Setup once over beta.13 when its installed updater is blocked by a detached OpenCode service.
- Compatible widget updates leave OpenCode, T3 and MultiTool running, preserve profiles and restart Compic. A busy Relay port defers installation.
- Full installation gracefully closes only approved, verified desktop clients and reopens the ones it actually closed when it finishes or when an attempt must be stopped. Unknown background processes are never terminated automatically.


## 0.1.0-beta.13

- Add compact Compic eye expressions for task completion, waiting for input, and idle sleep. The case, expanded widget, and tray icon are unchanged.
- Keep the original left eye and match the original colour and glow during the right-eye wink.
- Keep Setup and widget versions aligned. If beta.12 offers a download link instead of automatic installation, run the verified beta.13 Setup once over the existing version.

## 0.1.0-beta.12

- Route the context upgrade through the verified Windows installer so the legacy stock V4.1 Flash limit is migrated to 512,000 tokens. A widget-only update does not edit client profiles.
- The installer preselects the existing recognized OpenCode/T3 integration, including a private T3 profile. Custom limits and the other models keep their settings.

## 0.1.0-beta.11 · 2026-12-15

- Keep context in the widget read-only. Compaction is controlled from native OpenCode or T3, not from Relay.
- Show measured token usage for each supported response separately from the session context window.
- Install a verified release once from the update notification, without enabling automatic updates for future releases. Relay waits for idle clients and falls back to the interactive installer for incompatible changes.
- Preserve the existing signed update channel and custom model limits.

## 0.1.0-beta.10 · 2026-12-15

- Extend the existing Windows widget with unified history and quotas for OpenCode, T3, Codex and Antigravity, wherever the application exposes real data.
- Show verified per-chat context separately from total token usage and account quotas. Relay does not invent context counts or rewrite chat history.
- Use OpenCode native compaction for supported sessions. For T3, use native `/compact` in the owning chat.
- Default DeepSeek V4.1 Flash to a 512,000-token window and migrate the exact legacy stock setting. Preserve customized limits and leave other models unchanged.

## 0.1.0-beta.9 · 2026-12-13

- Match the tray context menu to the widget and remove tray shortcut hints without disabling the shortcut.

## 0.1.0-beta.8 · 2026-12-13

- Select DeepSeek V4.1 or V4 for the main quota indicator. Relay remembers the choice.
- Remove hover tooltips, round the quota popover, and use separate hover styles for buttons and list rows. Use the Relay computer icon in the Windows tray.
- Keep reasoning before the matching answer; ambiguous entries stay in the Relay log. Move application icons to the OpenCode and T3 actions and add space before the mascot.

## 0.1.0-beta.7 · 2026-12-13

- Use the same mint-eyed desktop companion in the widget, Setup, Windows shortcuts and repository cover.
- Match Hidden sessions to History, clarify Settings back navigation, and replace the light right-click menu with the widget menu.
- The interactive installer can offer to close idle desktop clients gracefully after confirmation; automatic updates never close apps.

## 0.1.0-beta.6 · 2026-12-13

- Add an Updates section with the installed version, a manual check and a link to GitHub Releases.
- Add an independent once-per-release notification preference. Checking for new versions does not install updates unless automatic installation is explicitly enabled.

## 0.1.0-beta.5 · 2026-12-12

- Align widget Settings with the rest of the interface and show the model icon beside the main DeepSeek quota.
- Add optional signed updates for the Windows widget and Setup. Compatible updates wait for the desktop clients and the bridge to be idle. Updates that change the bridge or dependencies use the regular installer.
- Add release signing and publication commands.

## 0.1.0-beta.4 · 2026-12-12

- Smooth widget expansion and transitions between History, Search and Settings, including when the widget is docked at the bottom of the screen.
- Virtualize long history and search lists and keep a visible frame around History while scrolling.
- Add an explicit Exit action and show the tray icon only while the widget is hidden. Exiting the widget leaves Relay running.
- Add model icons to the MultiTool quota panel.

## 0.1.0-beta.3 · 2026-12-12

- Use the Relay icon for the Windows installer and shortcuts.

## 0.1.0-beta.2 · 2026-12-12

- Ship a Windows x64 graphical setup EXE with bundled Python, automatic client detection, maintenance, and an illustrated offline guide.
- Restore GigaChat 4 MoA on current MultiTool builds, improve model and session routing, and preserve queued requests and measured reasoning metadata.

- Add a Windows dashboard for OpenCode and T3 Code. Review pending permissions, track active tasks and read recent messages. Start tasks and reply in the client.
- Add a compact status bar, one- and two-column views, unread and hidden sessions, and offline app and model icons. Show T3 file and line counts when available.
- Read the active Relay stream and step history with independent scrolling and an option to return to the latest text.
- Flush pending output before completing a step. Avoid double counting streamed characters and reject ambiguous cancellation IDs.
- Discover hidden harness tools through Code Mode, use T3's browser in T3, and retry malformed DeepSeek tool proposals before returning any tool call or answer.

- Add an installer menu for OpenCode, T3 Code or both. T3-only uses a private CLI configuration. Report missing prerequisites before writing the registrations.

- Add one-command Windows installation for T3 Code and verified CLI setup when OpenCode is missing.
- Include T3 registration in rollback, diagnostics and uninstall. Preserve configured model limits across reinstall.
- Document first-run prerequisites and account requirements, locate supported Python through the Windows launcher, and add one-command cleanup of Relay registrations and local runtime files.

## 0.1.0-beta.1 · 2026-12-10

- Add direct MultiTool sessions in T3 Code through ACP v1, with model selection, continuation, cancellation and optional native project reads.
- Retain the OpenCode V2 provider and add opt-in parallel tool-call groups with validation before dispatch.
- Recover once when DeepSeek emits a mixed or incomplete tool reply. Validate the new reply before forwarding a call.
- Provide Windows registration commands, an offline validator wheelhouse and automated regression checks.
- Record live coverage and model-specific limitations in [VALIDATION](VALIDATION.md).
