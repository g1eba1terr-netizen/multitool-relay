# Relay harness overview: Windows QA

Checked in an isolated Windows feature worktree, Python 3.14, with synthetic
data. No installed client was launched or reconfigured, no provider request
was sent and no desktop screenshots were taken by these checks.

## Reproducible checks

Run from the repository root:

    python -I -B -m unittest discover -s . -p "test_relay*.py"
    python -B -m unittest test_kompik_sessions test_job_lifecycle
    python -B -m unittest test_sse_wait test_monitor_history
    python -B test_bridge.py
    python -B test_widget.py

- The seven overview tests exercise the metadata allowlist, Windows paths,
  namespaced T3 IDs, simultaneous sessions, exact OpenCode and Antigravity
  links, source outages, and the difference between an open app and a task.
  One subprocess uses the widget's isolated Python flags with a temporary
  home and fake sibling adapters. No transcript or decision API is needed
  by this overview.
- Native adapter fixtures check activity evidence, partial results, stale
  records and read-only SQLite access. OpenCode response attribution is
  separate from provider selection.
- Local bridge tests passed, including queue cancellation, SSE delivery and
  errors, history after listener restart, and authenticated monitoring.
  HTTP fixtures use a temporary loopback listener and synthetic keys.
- Existing RU and EN WPF demo checks passed on the extended widget, including
  navigation, transitions, decisions, history and return paths. The local
  QA run made the temporary demo window transparent and non-topmost.
  The normal test command may show a temporary demo window.

## Additional isolated probes

A temporary dispatcher probe exercised the actual WPF controls in both
languages. It opened Harnesses from Home and Settings and returned to each
source, checked the app card apart from sessions, expanded an OpenCode
handoff, rejected a mismatched response ID, refreshed the same session
after a provider change and removed hidden or unavailable rows. A 43-row
fixture with long identifiers verified scrolling and the 20/40 row limits.

A separate isolated invocation used the real shipped Python modules with
temporary T3 and Antigravity SQLite databases, without OpenCode installed.
It retained native T3 and Relay rows, collapsed the exact linked Antigravity
UUID, kept the unrelated Antigravity conversation and reported the unavailable
OpenCode source. SHA-256 digests of both test databases were unchanged.

These are offline regression checks, not a live switch between paid models,
a visual sign-off at every DPI, or an installed-release upgrade test.
