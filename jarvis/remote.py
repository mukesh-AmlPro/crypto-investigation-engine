"""Optional: ask the owner on the phone when the owner is away (Telegram, free). OFF unless the owner turns it on.

Turn on (on the PC, never commit these):
    set JARVIS_TELEGRAM_BOT_TOKEN=<token from @BotFather>
    set JARVIS_TELEGRAM_CHAT_ID=<your own numeric chat id>

How it stays safe:
* Outbound only: JARVIS polls api.telegram.org; no port is opened and nothing on the internet can reach the PC.
* Only messages and button presses from the one configured chat id are read; everything else is ignored.
* A phone "हाँ" button carries the proposal id and that proposal's random secret, works once, expires with the
  proposal (15 minutes), and is accepted only for actions marked remote_ok (tests, fast-forward pull). Opening
  things on the PC screen can only be approved at the PC.
* From the phone the owner can also ask read-only questions ("status", "बाकी काम") and answers come in Hindi.
* The bot token is a secret: it is read from the environment, never logged, never shown, and redacted in errors.
"""
from __future__ import annotations

import os
import threading
import time

import httpx

from jarvis import actions, core, hindi

API = "https://api.telegram.org"
WATCH_SECONDS = 15 * 60


def config() -> tuple[str, int] | None:
    token = os.getenv("JARVIS_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("JARVIS_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat.lstrip("-").isdigit():
        return None
    return token, int(chat)


class Remote:
    def __init__(self, token: str, chat_id: int, approvals: actions.Approvals, client: httpx.Client | None = None):
        self._token, self.chat_id, self.approvals = token, chat_id, approvals
        self.client = client or httpx.Client(timeout=40, follow_redirects=False)
        self.offset = 0
        self.last_proposed_commit = None

    def _call(self, method: str, **payload) -> dict:
        try:
            r = self.client.post(f"{API}/bot{self._token}/{method}", json=payload)
            return r.json() if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError) as exc:
            actions.audit("telegram_error", method=method, error=type(exc).__name__)
            return {}

    def send(self, text: str, buttons: list | None = None) -> None:
        payload = {"chat_id": self.chat_id, "text": text[:3500]}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": [buttons]}
        self._call("sendMessage", **payload)

    # ---------------------------------------------------------------- outgoing: ask for approval
    def on_proposal(self, p: dict) -> None:
        if p["state"] != "pending":
            return
        if not p["remote_ok"]:
            if p["source"] != "page":
                self.send(f"सर, '{p['title_hi']}' सिर्फ़ PC पर मंज़ूर हो सकता है।")
            return
        secret = self.approvals.secret_for(p["id"])
        self.send("🔔 " + hindi.ask_permission(p["title_hi"], p["seconds_left"]),
                  [{"text": "✔ हाँ, करो", "callback_data": f"a:{p['id']}:{secret}"},
                   {"text": "✖ नहीं", "callback_data": f"d:{p['id']}:{secret}"}])

    # ---------------------------------------------------------------- incoming
    def handle(self, update: dict) -> None:
        cb = update.get("callback_query")
        if cb:
            if (cb.get("from") or {}).get("id") != self.chat_id or ((cb.get("message") or {}).get("chat") or {}).get("id") != self.chat_id:
                return
            self._call("answerCallbackQuery", callback_query_id=cb.get("id"))
            parts = str(cb.get("data", "")).split(":")
            if len(parts) != 3 or parts[0] not in ("a", "d"):
                return
            item = next((i for i in self.approvals.listing() if i["id"] == parts[1]), None)
            try:
                if not item:
                    raise LookupError
                done = self.approvals.decide(parts[1], item["action"], parts[0] == "a", channel="remote", secret=parts[2])
                self.send(hindi.outcome(done["state"], done["title_hi"]))
                if done["state"] in ("approved", "running"):
                    threading.Thread(target=self._report, args=(done["id"],), daemon=True).start()
            except (LookupError, PermissionError):
                self.send("सर, यह मंज़ूरी अब मान्य नहीं है (समय निकल गया या पहले ही इस्तेमाल हो चुकी)।")
            return
        msg = update.get("message") or {}
        if (msg.get("chat") or {}).get("id") != self.chat_id or (msg.get("from") or {}).get("id") != self.chat_id:
            return
        text = str(msg.get("text", ""))[:300]
        kind = hindi.intent(text)
        key = hindi.action_key(text) if kind == "action" else None
        if key:
            try:
                self.approvals.propose(key, source="telegram")  # on_proposal sends the yes/no buttons
            except PermissionError:
                self.send("सर, अभी बहुत सारे अनुरोध आ चुके हैं। थोड़ी देर बाद कहिए।")
            return
        status = core.full_status() if kind not in ("action", "unknown", "help") else {}
        self.send(hindi.reply(kind, status))

    def _report(self, pid: str) -> None:
        for _ in range(120):
            time.sleep(3)
            item = next((i for i in self.approvals.listing() if i["id"] == pid), None)
            if item and item["state"] in ("done", "failed"):
                self.send(hindi.outcome(item["state"], item["title_hi"]) + (f" ({item['result']})" if item["result"] else ""))
                return

    # ---------------------------------------------------------------- proactive: new code on GitHub
    def watch_once(self) -> None:
        """If GitHub main has moved past this PC's copy and the copy is clean, ask the owner whether to update."""
        with httpx.Client(timeout=15, follow_redirects=False) as client:
            gh = core.github_status(client)
        repo = core.git_status()
        if gh.get("status") != "ok" or repo.get("status") != "ok" or repo.get("uncommitted_files"):
            return
        remote_commit = gh["main"]["commit"]
        if remote_commit == self.last_proposed_commit or repo.get("last_commit", "").startswith(remote_commit):
            return
        self.last_proposed_commit = remote_commit
        self.approvals.propose("git_pull", source="watcher")

    def loop(self) -> None:
        actions.audit("telegram_on", chat="configured")
        self.send("नमस्ते सर, JARVIS अब फ़ोन पर भी आपकी मंज़ूरी माँग सकता है। 'status' लिखकर देखिए।")
        next_watch = 0.0
        while True:
            data = self._call("getUpdates", offset=self.offset, timeout=30, allowed_updates=["message", "callback_query"])
            for update in data.get("result", []) if data.get("ok") else []:
                self.offset = max(self.offset, int(update.get("update_id", 0)) + 1)
                try:
                    self.handle(update)
                except Exception as exc:  # one bad message must not stop the loop
                    actions.audit("telegram_error", error=type(exc).__name__)
            if not data:
                time.sleep(10)
            if time.time() >= next_watch:
                next_watch = time.time() + WATCH_SECONDS
                try:
                    self.watch_once()
                except Exception as exc:
                    actions.audit("watch_error", error=type(exc).__name__)


def start(approvals: actions.Approvals = actions.APPROVALS) -> Remote | None:
    cfg = config()
    if not cfg:
        return None
    remote = Remote(cfg[0], cfg[1], approvals)
    approvals.listeners.append(remote.on_proposal)
    threading.Thread(target=remote.loop, daemon=True, name="jarvis-telegram").start()
    return remote
