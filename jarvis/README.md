# AMLPro JARVIS (stage 1: read-only status)

Local assistant for the owner's Windows PC. It shows AMLPro's roadmap %, GitHub pull requests and CI on main,
production health, this repository's state and the PC's CPU/RAM/disk. It takes **no actions** yet.

## Start (Windows, inside the repository folder)

```powershell
py -m venv %USERPROFILE%\amlpro-jarvis-venv
%USERPROFILE%\amlpro-jarvis-venv\Scripts\pip install -r jarvis\requirements.txt
%USERPROFILE%\amlpro-jarvis-venv\Scripts\python -m jarvis
```

Open the printed `http://127.0.0.1:8765/#token=…` link. Keep it private.

## Security

- Listens on 127.0.0.1 only; Host header must be 127.0.0.1/localhost (blocks DNS rebinding).
- Every API call needs the access token (created on first run in `%APPDATA%\AMLProJarvis`, never logged).
- Read-only: any method other than GET returns 405. Git commands are a fixed allowlist.
- Optional `JARVIS_GITHUB_TOKEN` (fine-grained, read-only) only raises GitHub rate limits; it is never shown.
- Unreadable sources show UNKNOWN; nothing is guessed.

Plan and later stages (voice, approval-gated actions, installer): `docs/roadmap/JARVIS_PLAN.md`.
