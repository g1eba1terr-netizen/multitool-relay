# R7.3 handoff

Private Windows x64 beta. See README.md for installation and VALIDATION.md for the original checks.

## Known gaps

- V4.1 Flash and GigaChat MoA passed an actual OpenCode read/edit/test workflow. Older V4 Flash returned a tool object embedded in prose. The format retry passed a live Windows test with OpenCode 2.3.0. See VALIDATION.md for the live results and the isolated installer check. Ordinary GigaChat 4 did not finish the same workflow within the test window.
- Current OpenCode 2.3.0 retest passed on text and raster PDFs with MoA and PNG with ordinary GigaChat 4 in Default, Low, and High. See VALIDATION.md for the fixtures and unsupported attachment types.
- Neither max_tokens nor max_completion_tokens enforces a generation limit. Forced tool_choice modes are not enforced. Local cancellation and ACP recovery passed. Provider-side cancellation and billing cutoff remain unverified.
- Live validation was on one Windows machine. Rollback was exercised in an isolated profile.

Keep accounts, keys, sessions, logs and app data out of commits. The wheelhouse is for offline installation. Use a normal signed-in MultiTool Desktop session.
