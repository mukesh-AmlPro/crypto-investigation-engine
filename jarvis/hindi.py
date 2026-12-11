"""JARVIS persona in Hindi: calm, polite, addresses the owner as "सर". Text only; speaking is done by the browser
(speechSynthesis, hi-IN voice) or by jarvis/voice.py (offline Windows voice).

Voice commands are mapped to read-only intents by keywords (Hindi, Hinglish and English). Nothing here runs an
action: an unknown or action-like request gets a polite refusal.
"""
from __future__ import annotations

import re

INTENTS = {
    "status": ["status", "स्टेटस", "progress", "प्रगति", "kitna", "कितना", "kahan tak", "कहाँ तक", "report", "रिपोर्ट", "हाल"],
    "pending": ["baaki", "बाकी", "pending", "पेंडिंग", "wait", "intezaar", "इंतज़ार", "mera kaam", "मेरा काम", "blocked"],
    "production": ["production", "प्रोडक्शन", "website", "वेबसाइट", "site", "साइट", "live", "लाइव"],
    "github": ["github", "गिटहब", "pr", "pull request", "पुल रिक्वेस्ट", "ci", "check", "चेक", "test", "टेस्ट"],
    "pc": ["computer", "कंप्यूटर", "laptop", "लैपटॉप", "pc", "ram", "रैम", "cpu", "memory", "मेमोरी", "disk", "डिस्क"],
    "next": ["next", "अगला", "agla", "aage", "आगे", "kya karun", "क्या करूँ"],
    "help": ["help", "मदद", "madad", "kya kar sakte", "क्या कर सकते"],
}
ACTION_WORDS = ["kholo", "खोलो", "karo", "करो", "kar do", "कर दो", "pull", "update", "अपडेट", "delete", "डिलीट", "hata", "हटा", "push", "पुश", "merge", "मर्ज", "deploy", "डिप्लॉय", "band karo", "बंद करो",
                "chalao", "चलाओ", "install", "इंस्टॉल", "bhejo", "भेजो", "send", "run", "रन"]


# Spoken or typed requests that map to one of the fixed, approval-gated actions in jarvis/actions.py.
ACTION_KEYS = {
    "run_tests": ["test chalao", "tests chalao", "टेस्ट चलाओ", "test run", "tests run", "run tests", "run the tests", "टेस्ट रन"],
    "git_pull": ["git pull", "code update", "कोड अपडेट", "naya code", "नया कोड", "update karo", "pull karo", "latest code"],
    "open_dashboard": ["dashboard kholo", "डैशबोर्ड खोलो", "website kholo", "वेबसाइट खोलो", "open dashboard", "open the dashboard", "site kholo"],
    "open_github": ["github kholo", "गिटहब खोलो", "open github", "pr kholo", "pull request kholo"],
}
YES = ["haan", "han", "ha", "haa", "हाँ", "हां", "हा", "yes", "ji", "जी", "ok", "okay", "theek hai", "ठीक है", "kar do", "कर दो", "confirm"]
NO = ["nahi", "nahin", "na", "नहीं", "नही", "no", "mat", "मत", "ruko", "रुको", "cancel", "रद्द"]


def _norm(text: str) -> str:
    return " " + re.sub(r"[?!.,।]", " ", (text or "").lower()).strip() + " "


def action_key(text: str) -> str | None:
    t = _norm(text)
    for key, phrases in ACTION_KEYS.items():
        if any(p in t for p in phrases):
            return key
    return None


def yes_no(text: str) -> bool | None:
    """True for a clear yes, False for a clear no, None otherwise. A no always wins over a yes ("haan, nahi")."""
    t = _norm(text)
    if len(t) > 60:  # a confirmation is short; a long sentence is a new request, not a yes
        return None
    if any(_has(t, w) for w in NO):
        return False
    if any(_has(t, w) for w in YES):
        return True
    return None


def ask_permission(title_hi: str, seconds: int) -> str:
    return f"सर, क्या मैं {title_hi} शुरू करूँ? हाँ या नहीं कहिए। यह मंज़ूरी {seconds // 60} मिनट तक ही मान्य है।"


def outcome(state: str, title_hi: str) -> str:
    return {"declined": f"ठीक है सर, {title_hi} नहीं करूँगा।",
            "approved": f"जी सर, {title_hi} शुरू कर रहा हूँ।", "running": f"जी सर, {title_hi} चल रहा है।",
            "done": f"सर, {title_hi} पूरा हो गया।", "failed": f"माफ़ कीजिए सर, {title_hi} सफल नहीं हुआ। विवरण लॉग में है।",
            "expired": "सर, उस मंज़ूरी का समय निकल गया। दोबारा कहिए।"}.get(state, f"सर, स्थिति: {state}।")


def _has(t: str, w: str) -> bool:
    """Short words must match as whole words ("run" must not match "karun"); longer ones may be part of a word."""
    return f" {w} " in t if len(w) <= 4 else w in t


def intent(text: str) -> str:
    t = " " + re.sub(r"[?!.,।]", " ", (text or "").lower()).strip() + " "
    if any(_has(t, w) for w in ACTION_WORDS):
        return "action"
    for name, words in INTENTS.items():
        if any(_has(t, w) for w in words):
            return name
    return "unknown"


def _pct(n) -> str:
    return f"{n} प्रतिशत"


def reply(kind: str, s: dict) -> str:
    r, g, p, pc = s.get("roadmap") or {}, s.get("github") or {}, s.get("production") or {}, s.get("pc") or {}
    if kind == "action":
        return ("माफ़ कीजिए सर, यह काम मेरी सूची में नहीं है। मैं ये कर सकता हूँ, आपकी मंज़ूरी के बाद: टेस्ट चलाना, "
                "GitHub से नया कोड लाना, डैशबोर्ड खोलना, GitHub खोलना।")
    if kind == "status":
        if r.get("status") != "ok":
            return "सर, रोडमैप की जानकारी अभी उपलब्ध नहीं है।"
        best = sorted(r.get("sections") or [], key=lambda x: -x["percent"])[:2]
        top = " और ".join(f"{x['name']} {_pct(x['percent'])}" for x in best)
        return f"सर, AMLPro अभी {_pct(r['overall'])} पूरा है। सबसे आगे: {top}।"
    if kind == "pending":
        waiting = r.get("waiting_on_owner") or []
        if not waiting:
            return "सर, इस समय कोई काम आपकी प्रतीक्षा में नहीं है।"
        return f"सर, {len(waiting)} काम आपकी प्रतीक्षा में हैं। पहला: {_strip(waiting[0])}।"
    if kind == "production":
        if p.get("status") == "ok":
            return "सर, वेबसाइट ठीक चल रही है।"
        if p.get("status") == "degraded":
            return f"सर, वेबसाइट जवाब दे रही है पर स्थिति ठीक नहीं है, कोड {p.get('http')}।"
        return "सर, वेबसाइट की स्थिति अभी पता नहीं चल पाई। मैं अनुमान नहीं लगाऊँगा।"
    if kind == "github":
        if g.get("status") != "ok":
            return "सर, GitHub की जानकारी अभी उपलब्ध नहीं है।"
        failed = (g.get("main") or {}).get("checks", {}).get("failure", 0)
        state = "सभी चेक ठीक हैं" if not failed else f"{failed} चेक फ़ेल हैं"
        return f"सर, {len(g.get('open_pull_requests') or [])} पुल रिक्वेस्ट खुली हैं, और main पर {state}।"
    if kind == "pc":
        if pc.get("status") != "ok":
            return "सर, कंप्यूटर की जानकारी नहीं मिल पाई।"
        warn = " मेमोरी काफ़ी भरी है, सर। कुछ ऐप बंद करना ठीक रहेगा।" if (pc.get("memory_percent") or 0) > 85 else ""
        return f"सर, CPU {_pct(round(pc.get('cpu_percent') or 0))}, मेमोरी {_pct(round(pc.get('memory_percent') or 0))}, " \
               f"और डिस्क में {pc.get('disk_free_gb')} GB खाली है।{warn}"
    if kind == "next":
        nxt = _strip(s.get("next_action") or "")
        return f"सर, अगला कदम: {nxt}" if nxt and nxt != "UNKNOWN" else "सर, अगला कदम अभी तय नहीं है।"
    if kind == "help":
        return ("सर, आप पूछ सकते हैं: स्टेटस क्या है, मेरा क्या काम बाकी है, वेबसाइट ठीक है, GitHub का हाल, "
                "कंप्यूटर कैसा है, या आगे क्या करना है। और आपकी मंज़ूरी के बाद: टेस्ट चलाओ, कोड अपडेट करो, डैशबोर्ड खोलो।")
    return "माफ़ कीजिए सर, मैं समझ नहीं पाया। आप स्टेटस, बाकी काम, वेबसाइट, GitHub या कंप्यूटर के बारे में पूछ सकते हैं।"


def _strip(text: str) -> str:
    """Remove markdown and long code spans so speech stays natural."""
    text = re.sub(r"\*\*|`|\[|\]\([^)]*\)", "", str(text))
    text = re.sub(r"^\d+\.\s*", "", text.strip())
    return text[:220]


def greeting(s: dict) -> str:
    """The full spoken briefing used by the page's speak button."""
    return " ".join(reply(k, s) for k in ("status", "production", "github", "pending"))
