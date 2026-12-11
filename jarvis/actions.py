"""JARVIS approval-gated actions (roadmap J08): JARVIS proposes, the owner says yes, only then it runs.

Rules (docs/roadmap/JARVIS_PLAN.md):
* Only the fixed actions in ACTIONS exist. Each is a fixed command or a fixed URL; nothing the owner says or types
  is ever put into a command, so speech or text cannot be turned into a different action.
* Every proposal gets a random id and a random secret, and is bound to one action. The owner's yes must name the
  same id and the same action, arrive in time (2 minutes at the PC, 15 minutes on the phone), and is used once.
* A yes can come from the page's button, the owner's spoken or typed "हाँ" while the page or voice mode is open
  on this PC, or (only when the owner turns it on) the owner's own Telegram chat for actions marked remote_ok.
* Nothing destructive is offered: no deleting, pushing, merging, deploying, paying, or reading secrets.
* Every proposal, decision and result is written to the audit log in the JARVIS folder (secrets redacted).
"""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from jarvis import core

APPROVAL_SECONDS = 120          # at the PC
REMOTE_APPROVAL_SECONDS = 15 * 60  # on the phone, when the owner may be away
MAX_PROPOSALS_PER_10_MIN = 10

ACTIONS: dict[str, dict] = {
    "run_tests": {"title": "Run the JARVIS tests", "title_hi": "JARVIS टेस्ट रन",
                  "argv": [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "jarvis/tests"],
                  "timeout": 300, "remote_ok": True},
    "git_pull": {"title": "Get the latest code from GitHub (fast-forward only)", "title_hi": "GitHub से कोड अपडेट",
                 "argv": ["git", "pull", "--ff-only"], "timeout": 120, "remote_ok": True},
    "open_dashboard": {"title": "Open the AMLPro dashboard in the browser", "title_hi": "AMLPro डैशबोर्ड खोलने का काम",
                       "url": f"{core.PRODUCTION}/dashboard/", "remote_ok": False},
    "open_github": {"title": "Open the pull requests on GitHub", "title_hi": "GitHub पुल रिक्वेस्ट खोलने का काम",
                    "url": f"https://github.com/{core.REPO}/pulls", "remote_ok": False},
}


def audit_path() -> Path:
    return core.token_path().parent / "audit.log"


def audit(event: str, **fields) -> None:
    path = audit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"at": core.now(), "event": event, **{k: core.redact(str(v))[:500] for k, v in fields.items()}},
                      ensure_ascii=False)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


class Approvals:
    def __init__(self, runner=subprocess.run, opener=webbrowser.open, clock=time.time, background=True):
        self._lock = threading.Lock()
        self._items: dict[str, dict] = {}
        self._recent: list[float] = []
        self.runner, self.opener, self.clock, self.background = runner, opener, clock, background
        self.listeners = []  # callables(proposal) — e.g. the Telegram notifier

    # ---------------------------------------------------------------- proposing
    def propose(self, key: str, source: str = "page") -> dict:
        if key not in ACTIONS:
            raise ValueError("unknown action")
        now = self.clock()
        with self._lock:
            self._recent = [t for t in self._recent if now - t < 600]
            if len(self._recent) >= MAX_PROPOSALS_PER_10_MIN:
                raise PermissionError("too many proposals")
            self._recent.append(now)
            for item in self._items.values():  # one open proposal per action
                if item["action"] == key and item["state"] == "pending" and item["expires"] > now:
                    item["state"] = "replaced"
            pid = secrets.token_hex(8)
            item = {"id": pid, "secret": secrets.token_urlsafe(12), "action": key, "state": "pending",
                    "created": now,
                    "expires": now + (REMOTE_APPROVAL_SECONDS if source in ("telegram", "watcher") else APPROVAL_SECONDS), "source": source, "result": None}
            self._items[pid] = item
        audit("proposed", id=pid, action=key, source=source)
        for listener in list(self.listeners):
            try:
                listener(self.public(item))
            except Exception as exc:  # a broken notifier must never approve or block anything
                audit("notify_failed", id=pid, error=type(exc).__name__)
        return self.public(item)

    def public(self, item: dict) -> dict:
        a = ACTIONS[item["action"]]
        out = {k: item[k] for k in ("id", "action", "state", "source", "result")}
        out.update(title=a["title"], title_hi=a["title_hi"], remote_ok=a["remote_ok"],
                   seconds_left=max(0, int(item["expires"] - self.clock())))
        return out

    def secret_for(self, pid: str) -> str | None:
        """Only for the remote notifier, which puts it in the button it sends to the owner's own chat."""
        item = self._items.get(pid)
        return item["secret"] if item else None

    # ---------------------------------------------------------------- deciding
    def decide(self, pid: str, key: str, approve: bool, channel: str, secret: str | None = None) -> dict:
        with self._lock:
            item = self._items.get(pid)
            if not item or item["action"] != key:
                raise LookupError("no such proposal")
            if item["state"] != "pending":
                raise PermissionError(f"already {item['state']}")
            if self.clock() > item["expires"]:
                item["state"] = "expired"
                raise PermissionError("expired")
            if channel == "remote":
                if not ACTIONS[key]["remote_ok"]:
                    raise PermissionError("this action can only be approved on the PC")
                if not secret or not secrets.compare_digest(secret, item["secret"]):
                    raise PermissionError("bad approval")
            item["state"] = "approved" if approve else "declined"  # used once: set before running
        audit("approved" if approve else "declined", id=pid, action=key, channel=channel)
        if approve:
            if self.background:
                threading.Thread(target=self._run, args=(item,), daemon=True).start()
            else:
                self._run(item)
        return self.public(item)

    def _run(self, item: dict) -> None:
        a = ACTIONS[item["action"]]
        item["state"] = "running"
        try:
            if "url" in a:
                self.opener(a["url"])
                ok, tail = True, "opened"
            else:
                r = self.runner(a["argv"], cwd=core.ROOT, capture_output=True, text=True, timeout=a["timeout"],
                                check=False, shell=False)
                ok = r.returncode == 0
                lines = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
                tail = core.redact(lines[-1]) if lines else ""
        except (OSError, subprocess.SubprocessError) as exc:
            ok, tail = False, type(exc).__name__
        item["state"] = "done" if ok else "failed"
        item["result"] = tail[:300]
        audit(item["state"], id=item["id"], action=item["action"], result=tail)

    def listing(self) -> list[dict]:
        now = self.clock()
        with self._lock:
            for item in self._items.values():
                if item["state"] == "pending" and item["expires"] < now:
                    item["state"] = "expired"
            items = sorted(self._items.values(), key=lambda x: -x["created"])[:20]
        return [self.public(i) for i in items]

    def latest_pending(self) -> dict | None:
        items = [i for i in self.listing() if i["state"] == "pending"]
        return items[0] if items else None


APPROVALS = Approvals()
