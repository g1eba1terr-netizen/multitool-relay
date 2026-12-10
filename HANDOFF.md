# R7.3 handoff

Private Windows x64 beta. See README.md for installation and VALIDATION.md for the original checks.

## Known gaps

- V4.1 Flash and GigaChat MoA passed an actual OpenCode read/edit/test workflow. Older V4 Flash returned a tool object embedded in prose. Ordinary GigaChat 4 did not finish the same workflow within the test window.
- MoA accepted both PDF fixtures but did not read their exact markers. Ordinary GigaChat 4 read a PNG in Default mode but returned HTTP 502 in two Low-mode tests.
- A direct max_tokens=16 request reported 98 completion tokens, reasoning included. This is not a hard upstream cap. Provider-side cancellation and billing cutoff are unverified.
- Live validation was on one Windows machine. Rollback was exercised in an isolated profile.

Keep accounts, keys, sessions, logs and app data out of commits. The wheelhouse is for offline installation. Use a normal signed-in MultiTool Desktop session.
