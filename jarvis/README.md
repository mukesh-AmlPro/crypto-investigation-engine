# AMLPro JARVIS

Local assistant for the owner's Windows PC. It shows AMLPro's roadmap %, GitHub pull requests and CI on main,
production health, this repository's state and the PC's CPU/RAM/disk, speaks Hindi, and runs a few fixed
actions only after your "हाँ".

## Install once (Windows)

1. Install Python 3.11+ from python.org (tick "Add to PATH") and Git, then clone the repository.
2. Double-click `jarvis\windows\install.bat`. It makes a private environment (`.venv-jarvis`), installs JARVIS,
   optionally installs the offline Hindi voice, and puts **JARVIS start** and **JARVIS stop** on the desktop.

## Daily use

- **JARVIS start** opens JARVIS in your browser (only on this PC, 127.0.0.1).
- **JARVIS stop** stops it. `jarvis\windows\voice.bat` starts Hindi push-to-talk.
- From a terminal: `python -m jarvis --open`, `python -m jarvis status`, `python -m jarvis stop`.

The link contains a private token. Do not share it. Stopping needs the same token.

## Daily report and alerts

While JARVIS runs it writes a daily report to `%APPDATA%\AMLProJarvis\reports\YYYY-MM-DD.md` at 21:00
(change with `set JARVIS_REPORT_TIME=20:30`), or now with `python -m jarvis report`. Every 10 minutes it checks
for important changes: the website going down or coming back, checks failing or passing on GitHub main, or a new
item waiting for your decision. With Telegram on, the Hindi summary and these alerts also reach your phone.
Reports are read-only. Turn them off with `set JARVIS_REPORTS=off`.

## Ask JARVIS anything (optional, free)
JARVIS answers its own questions (status, pending work, website, GitHub, PC) without any AI. For everything else
(general knowledge, how-to, explanations, AMLPro questions) it uses an AI model you choose:
1. Get a free key at https://aistudio.google.com/apikey (Create API key).
2. On the PC: `.venv-jarvis\Scripts\python.exe -m jarvis setkey`, paste the key (it is not shown) and press Enter.
   It is saved only in `%APPDATA%\AMLProJarvis\llm.json`, never in the repository.
3. Restart JARVIS and type or say any question in the पूछिए box.
Any OpenAI-compatible provider works: set `JARVIS_LLM_BASE_URL` and `JARVIS_LLM_MODEL`. The model only answers; it can
never run an action, and requests to do things on the PC still get the fixed, approval-gated list.

## Hindi voice

- On the status page: **🔊 हिंदी में सुनाओ** reads the briefing aloud with your browser's Hindi voice (Chrome: "Google हिन्दी"),
  and the **पूछिए** box answers questions such as "स्टेटस क्या है?", "मेरा क्या काम बाकी है?", "वेबसाइट ठीक है?".
- Offline push-to-talk on the PC: `pip install -r jarvis\requirements-voice.txt`, then `python -m jarvis.voice`
  (speech recognition stays on the PC; answers use the Windows Hindi voice "Microsoft Hemant" if installed:
  Settings → Time & language → Speech → Add voices → Hindi).
- Natural male Hindi voice: install.bat offers it (Microsoft neural voice "hi-IN-MadhurNeural" via the optional
  edge-tts package, LGPL-3.0; needs internet when speaking). JARVIS tunes it calm and measured, a little slower and
  lower, like a composed assistant. Without it the page uses the browser's Hindi voice.
- JARVIS has its own calm, polite Hindi persona; it does not imitate any real actor's or dubbing artist's voice.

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
