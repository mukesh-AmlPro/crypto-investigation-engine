# Environment Audit

| Item | Owner PC (reported 2026-12-03) | Build/CI environment |
|---|---|---|
| OS | Windows (PowerShell) | Linux (GitHub Actions ubuntu-latest) |
| Docker | Docker Desktop, engine running | Docker CLI (no registry access in sandbox) |
| Git | Installed (Git for Windows) | Installed |
| Python | 3.14 via `py` launcher (`python` alias points to Microsoft Store) | 3.12 (CI), 3.13 (sandbox) |
| Node.js | not required | used only for `node --check` |
| GitHub Desktop / CLI / VS Code | not verified | `gh` CLI |

Verified on the owner PC: repository clone, `py start_amlpro.py` build, AMLPro running with a Cloudflare quick-tunnel link.
