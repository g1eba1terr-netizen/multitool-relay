# Relay: harness overview development

This feature extends the **existing Windows WPF widget**. The bridge dashboard,
chat history, approval flow, tray, quotas and controls for Relay remain the
existing ones. The separate Harnesses view is observational: it does not
approve, send prompts, launch harnesses, or change providers.

- **OpenCode:** ordinary and Relay sessions, with activity verified against
  OpenCode where available. Selected provider is not evidence of which
  provider generated a response.
- **Codex:** recent observed local session lifecycle metadata, no prompts, transcript or account details. Absence of a fresh event is not a running task.
- **T3 Code:** native and Relay sessions, using the installed T3 read-only
  projection. The existing linked Relay-to-OpenCode deduplication remains;
  native duplicates are collapsed only when an exact OpenCode ID is known.
- **Antigravity:** the app indicator separately distinguishes a known desktop
  process from an actual task. Corroborated local conversation metadata may
  supply timestamps and observed statuses. Idle is not successful completion.
  A stopped/unverified app cannot produce a live-task badge. No Antigravity
  quotas are asserted without a supported configured source.

Only session/source identifiers, model/provider identifiers, status and a
timestamp reach this view. It never returns transcript, project paths or
permission payloads. The old Relay adapter operation list still has its
previous behavior and remains the only feed for the existing chat controls.

## Open the view

In the expanded Relay widget, open **Settings > Harnesses**, or press
**Ctrl+H** from Home or Settings. The bridge and existing session views are
unchanged. This page polls only while visible. OpenCode rows may be expanded
to read metadata for the last confirmed answer; this is not inferred from
the session's selected model. Native approvals must still be answered in
the original application.

The Antigravity Desktop source is local session-summary metadata, not an
estimate from process activity. The app-running flag is separate from the
conversation rows. The [Antigravity CLI usage command](https://antigravity.google/docs/cli/commands/usage/)
is not invoked by this view.

## Harness quotas

Open **Harnesses > Quotas**. This is a separate on-demand query and does not
run on the normal Relay screen, when reading sessions, or when the quota page
is closed.

- **Codex:** official local Codex CLI account rate-limit RPC, no auth/cookie
  reads by Relay and no new model request. Shows provider-reported windows
  and reset times. A measured zero is different from no data.
- **Antigravity:** official CLI quota data only when a compatible, already
  configured CLI is available. No install, sign-in or synthetic percentage.
- **OpenCode Go:** uses OpenCode's local, read-only usage-limits endpoint
  for a linked Go plan. A null response means no confirmed plan, not zero
  or unlimited. Zen budgets and arbitrary provider quotas are not inferred.
- **T3:** quotas are provider-specific; Relay does not reuse another
  provider's percentage as a global T3 quota.
- **MultiTool:** its original quota indicator remains in the existing place.

## Live side-by-side preview

From this feature worktree, run the following on Windows:

    .\Start-Harness-Preview.ps1 -Quotas

The launcher uses a private temporary widget root, without the installed
singleton, tray, updater or bridge controls. It only permits reading the
overview, quotas and selected OpenCode response metadata. The **Live data**
label distinguishes this from the synthetic demo. Omit -Quotas to start on
the live session list. Close the preview with its close button or Alt+F4.

## Local verification

From the feature worktree, pipe the following to the widget's adapter entry
point. The result contains session identifiers, so avoid pasting raw output
elsewhere.

    '{"op":"harness_overview"}' | python -I -B .\relay_sessions.py

See RELAY-HARNESSES-QA.md for fixture and WPF checks. For the first release
with new helper modules, use the complete installer (after release approval),
not a hot copy of only widget.ps1 or relay_sessions.py. Do not install this
branch over a working stable copy for testing.
