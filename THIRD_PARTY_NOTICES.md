# Bundled dependencies

The Windows offline installer uses the wheels listed in `requirements-lock.txt`. The original license notices are retained in the `*.dist-info/licenses/` directory inside each wheel.

| Distribution | Version | License | Notice within the wheel |
| --- | --- | --- | --- |
| attrs | 25.4.0 | MIT | `LICENSE` |
| jsonschema | 4.25.1 | MIT | `COPYING` |
| jsonschema-specifications | 2025.9.1 | MIT | `COPYING` |
| referencing | 0.36.2 | MIT | `COPYING` |
| rpds-py | 0.30.0 | MIT | `LICENSE` |
| typing-extensions | 4.15.0 | PSF-2.0 | `LICENSE` |
| pypdf | 7.3.1 | BSD-3-Clause | `LICENSE` |

MultiTool Desktop, T3 Code, OpenCode, Codex and Antigravity are installed separately and retain their own terms and licenses.

## Windows widget icons

`widget-icons.json` contains PNG copies of these icons for local display. The widget reads this file from disk and makes no requests for artwork.

| Product | Icon source |
| --- | --- |
| OpenCode | Windows application icon, version 2.5.1 |
| T3 Code | Windows application icon, beta 0.1.13 |
| Codex | OpenAI, Codex app logo (`codex-app-ga-logo.dfddfb85d7.png`) from the Windows Store package `OpenAI.Codex` 26.1209.2770.0 |
| Antigravity | Google LLC, Antigravity for Windows 2.40.0.0, 96 px image from the bundled `icon.ico` |
| MultiTool | Windows application icon, version 1.0.20261208 |
| DeepSeek | [DeepSeek site icon](https://www.deepseek.com/favicon.ico) |
| GigaChat | [GigaChat site icon](https://giga.chat/favicon.ico) |

The names and logos identify the associated apps and models. They remain the property of their respective owners. Their inclusion does not imply endorsement or grant trademark rights.

## Tabler Icons

The service glyphs in "widget.ps1" are based on the official [Tabler Icons v3.35.0 outline SVG collection](https://github.com/tabler/tabler-icons/tree/v3.35.0/icons/outline). The original MIT license is included in the widget script so it is retained in the Windows distribution.
