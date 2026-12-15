<p align="center">
  <img src="assets/cover.jpg" alt="MultiTool Relay and its mint-eyed desktop companion" width="100%">
</p>

<h1 align="center">MultiTool Relay</h1>
<p align="center"><strong>Use MultiTool models in OpenCode and T3 Code</strong><br>Windows 10 and 11 · x64</p>
<p align="center">
  <a href="#quick-start"><strong>Install on Windows</strong></a> ·
  <a href="#widget">Widget</a> ·
  <a href="docs/cli.md">Command line</a> ·
  <a href="README.md">Русский</a>
</p>

Open a project in your usual client and pick a MultiTool model. Relay routes requests through your signed-in **MultiTool Desktop** account. There is no separate DeepSeek or GigaChat key to enter and no project to set up in MultiTool.

The desktop companion shows which task needs approval, which is running and which has finished. For example, OpenCode can wait for permission to run tests while T3 works on an animation.

<p align="center">
  <img src="assets/guide/en/main.png" width="404" alt="OpenCode requests permission to run a test while T3 continues its task"><br>
  <sub>Real widget screens with sample tasks and quota values.</sub>
</p>

## Quick start

Install [MultiTool Desktop](https://multitool.works/) and sign in. Install [OpenCode 2](https://opencode.ai/download), [T3 Code](https://t3.codes/download), or both. Save your work and quit **MultiTool, OpenCode and T3 Code** fully, including any tray icons. Setup will not force-close your apps.

1. **Open `MultiTool-Relay-Setup.exe`.** If the file is missing from your version's [release assets](https://github.com/g1eba1terr-netizen/multitool-relay/releases), use the [source installer](docs/cli.md). You can [verify the EXE checksum](docs/cli.md#verify). The Windows EXE includes Python. You do not need a terminal or a separate Python installation to use it.
2. **Choose one or both apps** and click **Установить** (Install) or **Обновить** (Update). Setup is in Russian. OpenCode and dual-client setups require an existing OpenCode 2 CLI (2.0.18 or later in the 2.x series). T3-only setup uses a separate configuration and can download a SHA-256-verified CLI if needed. The desktop apps are not included.
3. **Once setup finishes**, start MultiTool Desktop, sign in and open your selected clients. Click **Открыть виджет** (Open widget). Keep MultiTool running. You can minimize it.

<p align="center">
  <img src="assets/guide/setup.png" width="750" alt="MultiTool Relay Setup with OpenCode, T3 Code and both-app options">
</p>

| In a new chat | Choose |
| :--- | :--- |
| **OpenCode** | **MultiTool Relay** → **MultiTool DeepSeek V4.1 Flash** |
| **T3 Code** | **OpenCode** (older profiles: **MultiTool Relay (OpenCode)**) → **MultiTool DeepSeek V4.1 Flash**. Select **Supervised** for permission prompts. |

Try **“Reply with only the number: 17 + 25. Do not use any tools.”** A reply of `42` in the original chat confirms the model answered. This is a real request against your MultiTool allowance. If you installed both integrations, test each one separately.

## Widget

<p align="center">
  <img src="assets/guide/en/quiet.png" width="58" alt="The companion on its own">
  <img src="assets/guide/en/compact.png" width="120" alt="The companion with OpenCode and T3 badges">
</p>

Open **MultiTool Relay** from Start. Its folder also contains **Руководство**, the offline illustrated guide in Russian. Click the companion to expand or collapse it. Drag the header to move it. Keep starting tasks and sending replies in your client.

- **New** counts active sessions, pending approvals and unread results, not open applications. By default, Relay runs up to **two requests at once** across both clients. Up to **four requests** are admitted in total, including those waiting in the queue. Sessions in the same folder share file changes.
- **Review** shows the project and action before you decide. Allow once or reject an OpenCode permission. A live T3 approval needs both choices and an action description. Relay checks that the request is still pending. Answer questions in the client.
- **Done** opens the result. The app shortcut opens the original chat when Windows has its protocol handler. File and line counts appear on T3 cards when a matching checkpoint supplies them.

<p align="center">
  <img src="assets/guide/en/approval.png" width="45%" alt="Review a test command before granting one-time permission">
  <img src="assets/guide/en/done.png" width="45%" alt="A completed task with changed files and a Mark read button">
</p>

**History** lists inactive sessions. Old results start out read on first connection. Successfully loading a result, explicitly marking it read or a later client visit can clear its notification. Hovering over the list does not. Marking results read never grants permission. Hiding a session does not cancel it. Restore it from **Hidden** or wait for an approval to bring it back.

<p align="center">
  <img src="assets/guide/en/history.png" width="45%" alt="History with three inactive conversations">
  <img src="assets/guide/en/idle.png" width="45%" alt="The empty New tab when no tasks need attention">
</p>

**Reasoning** can be expanded after the response when the provider supplies it and Relay can match it to this chat. It may arrive only after completion or be absent entirely. The reader shows up to 24 recent messages. The Relay log also includes unlinked requests.

<details>
<summary>See a response with reasoning collapsed and expanded</summary>
<p align="center">
  <img src="assets/guide/en/detail.png" width="45%" alt="A completed reply with its reasoning collapsed">
  <img src="assets/guide/en/reasoning.png" width="45%" alt="The same example with its reasoning panel open">
</p>
</details>

**Quota** shows remaining DeepSeek V4.1 Flash allowance. Hover over the ring to compare V4.1 and V4. Windows must be able to read the visible **Daily limits** dialog in MultiTool while the widget's session list is open. A dash means unavailable, not zero. GigaChat is not part of the ring. You can still send requests with this dialog closed.

| Shortcut | Action |
| :--- | :--- |
| **Ctrl + Shift + M** | Open or collapse the running widget |
| **Ctrl + F** / **Ctrl + K** | Search by title, project, client or model |
| **Ctrl + L** | Switch between sessions and the Relay log |
| **Esc** | Go back or collapse |

## Models

| Model | Reasoning levels | Try it for |
| :--- | :--- | :--- |
| **DeepSeek V4.1 Flash** | Low, Medium, High, Max | Code, file edits and tools |
| **DeepSeek V4 Flash** | Low, Medium, High, Max | Short tasks. Long tool chains may stop early. |
| **GigaChat 4** | Low, High | Short questions. Long tool chains can take more time. |
| **GigaChat 4 MoA** | Default only | PDFs without a text layer. Check the extracted content. |

Relay accepts PNG, JPEG and WebP images. It extracts text from ordinary PDFs and can pass PDFs directly to MoA. Scanned text recognition is not guaranteed. Direct audio and video inputs are unsupported. Tool-enabled responses may arrive as a block after validation. The client's configuration and permissions determine access to files, shell commands, browser features, skills and MCP servers.

## Chat context and compaction
The widget displays measured session context and per-response token usage separately from the account quota. Missing measurements are not estimated. The widget does not initiate compaction.
DeepSeek V4.1 Flash defaults to a 512,000-token window. Beta.12 opens the verified Windows Setup from the update notification. Setup migrates the old stock setting of 65,536 and preserves customized limits. Reopen OpenCode or T3 and send a new message to see the updated context. Other models keep their settings.
OpenCode owns compaction. In T3, send `/compact` by itself in the desired chat. A summary can omit details; receiving a request acknowledgment does not mean completion.
From beta.9 or earlier, run the new Setup EXE and choose **Update**. This migration cannot be applied by the old background updater. Do not uninstall first.

## Repair, update and remove

Starting in beta.11, verified update notices offer **Install** or **Later**. Install authorizes that version only. Compatible updates apply with supported clients closed; Relay never closes them automatically. Updates that require migration use the regular Setup. One-time installation leaves the automatic-update preference unchanged.


Open **Settings → Updates** to see the installed version, check manually, or manage notifications. Notifications are independent of automatic installation. To install compatible updates in the background, run the current EXE once, then enable automatic updates. Compatible signed releases install when MultiTool, OpenCode and T3 are closed. Updates to the bridge or its dependencies still need the regular installer. See the [publisher guide](docs/publishing-updates.md).

**No answer?** Check sign-in and connectivity. Open the Relay log with **Ctrl + L**. The [non-live check](docs/cli.md#checks) tests registration and connection without sending a model prompt.

Save your work and quit the widget, MultiTool, T3 and OpenCode, including tray icons, before changing a setup. Open **MultiTool Relay Setup** from Start to reach **Обслуживание** (Maintenance).

- **Models missing?** Choose **Назад** (Back), check your clients, then click **Обновить** (Update). Restart MultiTool and the clients. For a new release, use its installer.
- **Keep just one client?** Unchecking a previously connected app does not disable it. Disable Relay first, then install for the client you want to keep.
- **Undo a change.** **Отменить изменение** restores the last saved configuration change and refuses to overwrite later manual edits. It does not roll back the desktop apps.
- **Disable or uninstall.** **Отключить** keeps local settings. **Удалить полностью** permanently deletes Relay's registration and managed data, including its local key and bridge history. It does not remove projects or chats in your clients. For source installations, see [maintenance commands](docs/cli.md#maintenance).

Relay listens on loopback, but requests and included context go to MultiTool through your account. Never share local keys, private logs or authenticated monitor links. This independent project is not an official MultiTool, OpenCode or T3 Code client.

[Compatibility & verification](VALIDATION.md) · [Tests](docs/cli.md#tests) · [Direct ACP](ACP.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [MIT license](LICENSE)
