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
- A voice transcript is never an approval by itself: approval is a click (or typed code) on the approval card.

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
3. **Allowlist**: `jarvis/actions.toml` lists each action with an exact command, arguments and folder. Nothing
   else can run. Arguments come from fixed choices, never from free text.
4. **Approval gateway**: each action creates a card showing command, folder and effect. Approval is valid for
   one use and 2 minutes, bound to a hash of the exact action. Replays are refused.
5. **Redaction**: tokens and anything that looks like a secret are removed before logging or speaking.
6. **Updates**: JARVIS lives in this repo (`jarvis/`) and ships through the same reviewed PRs and CI.
7. **Install**: a PowerShell script installs into a virtualenv in the user profile; no admin rights, no
   startup service unless the owner turns it on.

## Delivery stages and status

Tracked as J00–J10 in [`ROADMAP.md`](../../ROADMAP.md#s13). Build order: J00 → J01 → J03 → J04 → J06 (useful
status without voice) → J02 → J05 → J07 → J08 → J09 → J10. Each stage needs its acceptance test from the
blueprint before it is marked ACCEPTED, and installation on the PC is done by the owner.
