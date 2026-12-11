# AMLPro JARVIS (stage 1: read-only status)

Local assistant for the owner's Windows PC. It shows AMLPro's roadmap %, GitHub pull requests and CI on main,
production health, this repository's state and the PC's CPU/RAM/disk. It takes **no actions** yet.

## Windows lifecycle runner

From the repository root in PowerShell (run as your normal user; no administrator rights are needed):

```powershell
.\jarvis\windows.ps1 install
.\jarvis\windows.ps1 start
.\jarvis\windows.ps1 stop
```

The installer creates a per-user virtual environment and installs only `jarvis/requirements.txt`. Start launches a hidden loopback-only process and prints the private access link to the current console; keep that link private. Use `-Quiet` to suppress the link in automation. The runner writes PID and sanitized process logs under `%LOCALAPPDATA%\AMLProJarvis`; token and audit data stay in the runtime home and are never copied into logs. Start checks an authenticated local endpoint before reporting readiness, and stop terminates only the process matching its recorded PID, executable and start time. Stale records are discarded without stopping unrelated processes.

To remove the owned virtual environment, use ` .\jarvis\windows.ps1 uninstall -RemoveEnvironment ` and approve the confirmation. The access token and audit history are preserved by default. Permanent data removal requires the separate `-PurgeUserData` option and confirmation. Uninstall never removes the repository or other Python installations. This runner does not configure automatic startup or a scheduled task.

## Manual Start (Windows, inside the repository folder)

```powershell
py -m venv %USERPROFILE%\amlpro-jarvis-venv
%USERPROFILE%\amlpro-jarvis-venv\Scripts\pip install -r jarvis\requirements.txt
%USERPROFILE%\amlpro-jarvis-venv\Scripts\python -m jarvis
```

Open the printed `http://127.0.0.1:8765/#token=…` link. Keep it private.

## Hindi voice

- On the status page: **🔊 हिंदी में सुनाओ** reads the briefing aloud with your browser's Hindi voice (Chrome: "Google हिन्दी"),
  and the **पूछिए** box answers questions such as "स्टेटस क्या है?", "मेरा क्या काम बाकी है?", "वेबसाइट ठीक है?".
- Offline push-to-talk on the PC: `pip install -r jarvis\requirements-voice.txt`, then `python -m jarvis.voice`
  (speech recognition stays on the PC; answers use the Windows Hindi voice "Microsoft Hemant" if installed:
  Settings → Time & language → Speech → Add voices → Hindi).
- JARVIS has its own calm, polite Hindi persona; it does not imitate any real voice actor.

## Actions, only after your "हाँ"

Say or type, for example, "टेस्ट चलाओ", "कोड अपडेट करो", "डैशबोर्ड खोलो" or "GitHub खोलो". JARVIS replies
"सर, क्या मैं … शुरू करूँ? हाँ या नहीं कहिए।" It runs only after you press **✔ हाँ, करो**, type "हाँ", or say "हाँ"
in voice mode, and then reports the result. Each yes is for that one action only, expires in 2 minutes and cannot be
reused. Nothing else can run (no delete, push, merge, deploy or payment). Everything is written to
`%APPDATA%\AMLProJarvis\audit.log`.

## Ask me on the phone when I am away (optional, free, Telegram)

1. In Telegram, open **@BotFather** → `/newbot` → copy the bot token. Keep it secret.
2. Send any message to your new bot, then open **@userinfobot** to see your numeric id.
3. On the PC, in the same window where you start JARVIS (do not save them in the repository):
   `set JARVIS_TELEGRAM_BOT_TOKEN=...` and `set JARVIS_TELEGRAM_CHAT_ID=...`, then `python -m jarvis`.

JARVIS greets you on Telegram. You can ask "status" or "बाकी काम" from anywhere. Send "टेस्ट चलाओ" to get ✔/✖
buttons. When new code lands on GitHub, JARVIS asks whether to update the PC copy. Phone buttons work once, expire
in 15 minutes, and only for tests and code update. JARVIS only messages out, so no port is opened on your PC.
A real phone call would need a paid service, so it is not used.

## Security

- Listens on 127.0.0.1 only; Host header must be 127.0.0.1/localhost (blocks DNS rebinding).
- Every API call needs the access token (created on first run in `%APPDATA%\AMLProJarvis`, never logged).
- Status is read-only (GET). The only POST routes are the approval-gated actions; cross-site POSTs are refused.
  Git status commands are a fixed allowlist.
- Optional `JARVIS_GITHUB_TOKEN` (fine-grained, read-only) only raises GitHub rate limits; it is never shown.
- Unreadable sources show UNKNOWN; nothing is guessed.

Plan and later stages (reports, installer): `docs/roadmap/JARVIS_PLAN.md`.
