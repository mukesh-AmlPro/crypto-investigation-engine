# JARVIS plan (local assistant on the owner's Windows PC)

From the Master Development Blueprint §12 and the owner's choices (10 Dec 2026): Windows laptop with 8 GB RAM,
voice plus text, GitHub read access, automatic status reports plus manual commands, **no remote access**, and
approval required before any consequential action.

## What JARVIS does

- Tells the owner, by voice or on screen, what changed in AMLPro: roadmap %, open PRs, CI results, production
  health, blocked items and the next step (reads `docs/roadmap/roadmap.json`, GitHub and `/health`).
- Watches the PC: CPU, RAM, disk, running processes.
- Runs only allowlisted actions on the PC (for example "open the AMLPro repo", "run the tests", "pull main"),
  each after the owner approves that exact action.

## What JARVIS never does

- No listening port reachable from outside the PC (binds to 127.0.0.1 only), no tunnel, no remote control.
- No arbitrary shell: only commands on an allowlist, with fixed arguments and working folder.
- Never reads passwords, browser cookies, password stores, `.env` files or private keys.
- Never pushes, merges, deploys, deletes or sends messages without an approval for that exact action.
- Voice or text can never create a new kind of action: speech only picks one of the fixed actions, and a "हाँ"
  approves only the one proposal JARVIS just read out (owner decision, 11 Dec 2026: "action bhi le but mujse
  puche or jab mai ha bolu… tab kare"). Every action on the list is low-risk and reversible.

## Owner decision, 11 Dec 2026: ask on the phone when the owner is away

The owner asked for a "call" when away so JARVIS can ask permission for the next task. A real phone call needs a
paid service, so JARVIS uses a free, opt-in Telegram bot instead (`jarvis/remote.py`):

- Off unless the owner sets `JARVIS_TELEGRAM_BOT_TOKEN` and `JARVIS_TELEGRAM_CHAT_ID` on the PC.
- Outbound only (JARVIS polls api.telegram.org). No port is opened, so this is not remote access to the PC.
- Only the owner's own chat id is read. Buttons carry the proposal id and its random secret, work once, and
  expire after 15 minutes.
- From the phone, only actions marked `remote_ok` can be approved (tests, fast-forward pull). Opening things on
  the PC screen needs the owner at the PC.
- When GitHub main moves ahead of a clean copy on the PC, JARVIS asks on the phone whether to update.

## Free components (all run offline on 8 GB RAM)

| Need | Tool | Licence | Notes |
|---|---|---|---|
| Service and local web UI | Python 3.12 + FastAPI + uvicorn on 127.0.0.1 | MIT/BSD | Same stack as AMLPro |
| PC health | psutil | BSD | Read-only |
| GitHub status | GitHub REST API with a fine-grained **read-only** token | — | Token stored in Windows Credential Manager via `keyring`, never in files |
| Speech to text | faster-whisper (`tiny`/`base` model, CPU) | MIT | Push-to-talk only |
| Text to speech | pyttsx3 (Windows SAPI voices) | MPL-2.0 | Offline |
| Approvals and audit | SQLite | Public domain | Every request, approval and result logged, secrets redacted |
| Optional LLM for chatting | Ollama with a 3B model (e.g. Llama 3.2 3B, Qwen 2.5 3B) | MIT / model licences | Optional; JARVIS works without it |

## Security design

1. **Network**: bind `127.0.0.1:8765`; refuse start if configured otherwise; test asserts no `0.0.0.0` listener.
2. **Local auth**: random session secret created on first run, stored with `keyring`; the local UI needs it.
3. **Allowlist**: `ACTIONS` in `jarvis/actions.py` lists each action with an exact command or URL. Nothing
   else can run. Arguments are fixed, never taken from free text; commands run without a shell.
4. **Approval gateway**: each proposal gets a random id and secret and is bound to one action. Approval is valid
   for one use and 2 minutes at the PC (15 minutes on the phone). Replays, other actions and late answers are
   refused. Proposals are rate-limited, and every proposal, decision and result goes to `audit.log` with secrets
   redacted. Browser POSTs from other origins are refused.
5. **Redaction**: tokens and anything that looks like a secret are removed before logging or speaking.
6. **Updates**: JARVIS lives in this repo (`jarvis/`) and ships through the same reviewed PRs and CI.
7. **Install**: a PowerShell script installs into a virtualenv in the user profile; no admin rights, no
   startup service unless the owner turns it on.

## Delivery stages and status

Tracked as J00–J10 in [`ROADMAP.md`](../../ROADMAP.md#s13). Build order: J00 → J01 → J03 → J04 → J06 (useful
status without voice) → J02 → J05 → J07 → J08 → J09 → J10. Each stage needs its acceptance test from the
blueprint before it is marked ACCEPTED, and installation on the PC is done by the owner.


## Windows lifecycle (J10)

`jarvis/windows.ps1` provides per-user `install`, `start`, `stop`, and `uninstall` actions. It uses a dedicated virtual environment, loopback-only authenticated readiness checks, a PID/executable/start-time ownership record, hidden background execution, and sanitized logs. It never configures auto-start. Uninstall preserves user token/audit data unless the separate confirmed purge option is selected; virtual-environment deletion requires the install marker and matching repository path. The Windows CI lifecycle test installs into an isolated temporary runtime, authenticates a loopback request, rejects a missing token, checks logs for token leakage, stops the owned process, and removes the temporary environment.
