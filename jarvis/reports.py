"""JARVIS reports (roadmap J07): a daily report, and alerts when something important changes.

* Daily report: written to <JARVIS folder>/reports/YYYY-MM-DD.md at JARVIS_REPORT_TIME (local, default 21:00)
  while JARVIS runs, or at any time with `python -m jarvis report`. If phone approvals (Telegram) are on, a short
  Hindi version is also sent to the owner's chat.
* Event alerts (checked every 10 minutes while JARVIS runs): the production site stops answering or recovers,
  a check fails on GitHub main or recovers, or a roadmap item becomes BLOCKED. Each change is sent once.
Read-only: reports never change anything. Secrets are redacted in everything written or sent.
"""
from __future__ import annotations

import datetime as dt
import os
import threading
import time
from pathlib import Path

from jarvis import actions, core

CHECK_SECONDS = 10 * 60
FAILED = ("failure", "timed_out", "cancelled", "action_required", "startup_failure")


def reports_dir() -> Path:
    return core.token_path().parent / "reports"


def _line(ok: bool, text: str) -> str:
    return f"- {'✅' if ok else '⚠️'} {text}"


def render(s: dict) -> str:
    r, g, p, repo, pc = s.get("roadmap", {}), s.get("github", {}), s.get("production", {}), s.get("repository", {}), s.get("pc", {})
    out = [f"# AMLPro daily report — {s.get('generated_at', core.now())[:10]}", ""]
    if r.get("status") == "ok":
        out += [f"**Overall: {r['overall']}%** (roadmap updated {r['updated']})", "", "| Section | % |", "|---|---|"]
        out += [f"| {x['id']} {x['name']} | {x['percent']}% |" for x in r["sections"]]
        out += ["", "## Waiting on you"] + ([f"- {w}" for w in r["waiting_on_owner"]] or ["- Nothing"])
    else:
        out.append("Roadmap: UNKNOWN")
    out += ["", "## Health",
            _line(p.get("status") == "ok", f"Production: {p.get('status', 'unknown')} (HTTP {p.get('http', '—')})")]
    if g.get("status") == "ok":
        checks = g["main"]["checks"]
        bad = sum(v for k, v in checks.items() if k in FAILED)
        out.append(_line(bad == 0, f"GitHub main {g['main']['commit']}: {g['main']['message']} — checks {checks}"))
        out.append(f"- Open pull requests: {len(g['open_pull_requests'])}")
    else:
        out.append(_line(False, "GitHub: UNKNOWN"))
    if repo.get("status") == "ok":
        out.append(f"- This PC: branch {repo['branch']}, last commit {repo['last_commit']}, {repo['uncommitted_files']} uncommitted file(s)")
    if pc.get("status") == "ok":
        out.append(f"- PC: CPU {pc['cpu_percent']}%, memory {pc['memory_percent']}%, free disk {pc['disk_free_gb']} GB")
    out += ["", "## Next action", s.get("next_action", "UNKNOWN"), ""]
    return core.redact("\n".join(out))


def hindi_summary(s: dict) -> str:
    from jarvis import hindi
    return "📋 आज की रिपोर्ट: " + hindi.greeting(s)


def write(s: dict) -> Path:
    path = reports_dir() / f"{s.get('generated_at', core.now())[:10]}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(s), encoding="utf-8")
    actions.audit("report_written", file=path.name)
    return path


def events(prev: dict | None, s: dict) -> list[str]:
    """Hindi alerts for important changes between two status snapshots. The first snapshot raises nothing."""
    if not prev:
        return []
    out = []
    was, now_ = prev.get("production", {}).get("status"), s.get("production", {}).get("status")
    if was == "ok" and now_ in ("degraded", "unknown"):
        out.append("⚠️ सर, AMLPro वेबसाइट अभी ठीक से जवाब नहीं दे रही। कृपया देखिए।")
    if was in ("degraded", "unknown") and now_ == "ok":
        out.append("✅ सर, AMLPro वेबसाइट फिर से ठीक चल रही है।")

    def bad(x):
        g = x.get("github", {})
        return None if g.get("status") != "ok" else sum(v for k, v in g["main"]["checks"].items() if k in FAILED)
    b0, b1 = bad(prev), bad(s)
    if b0 == 0 and b1:
        out.append(f"⚠️ सर, GitHub main पर {b1} चेक फ़ेल हुए हैं। मैं कुछ नहीं बदलूँगा; आप या Claude देख लें।")
    if b0 and b1 == 0:
        out.append("✅ सर, GitHub main के सारे चेक फिर से पास हैं।")
    w0 = set(prev.get("roadmap", {}).get("waiting_on_owner", []))
    for item in sorted(set(s.get("roadmap", {}).get("waiting_on_owner", [])) - w0):
        out.append(f"🔔 सर, एक नया काम आपके फ़ैसले का इंतज़ार कर रहा है: {item}")
    return [core.redact(x) for x in out]


def report_time() -> tuple[int, int]:
    raw = os.getenv("JARVIS_REPORT_TIME", "21:00")
    try:
        h, m = (int(x) for x in raw.split(":", 1))
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except ValueError:
        pass
    return 21, 0


class Reporter:
    def __init__(self, send=None, status=core.full_status, clock=dt.datetime.now):
        self.send, self.status, self.clock = send, status, clock
        self.prev = None
        self.last_report_day = None

    def tick(self) -> list[str]:
        s = self.status()
        alerts = events(self.prev, s)
        self.prev = s
        for a in alerts:
            actions.audit("alert", text=a)
            if self.send:
                self.send(a)
        now = self.clock()
        h, m = report_time()
        if (now.hour, now.minute) >= (h, m) and self.last_report_day != now.date():
            self.last_report_day = now.date()
            write(s)
            if self.send:
                self.send(hindi_summary(s))
        return alerts

    def loop(self) -> None:
        while True:
            try:
                self.tick()
            except Exception as exc:  # a failed check must never stop JARVIS
                actions.audit("report_error", error=type(exc).__name__)
            time.sleep(CHECK_SECONDS)


def start(send=None) -> Reporter:
    r = Reporter(send=send)
    threading.Thread(target=r.loop, daemon=True, name="jarvis-reports").start()
    return r
