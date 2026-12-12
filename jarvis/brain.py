"""JARVIS answers any question (general knowledge, how-to, AMLPro) through an AI model the owner chooses.

Off until the owner stores a key on the PC with `python -m jarvis setkey` (typed, never echoed, saved only in
%APPDATA%\\AMLProJarvis\\llm.json) or sets JARVIS_LLM_API_KEY. Defaults to Google AI Studio's free tier through its
OpenAI-compatible endpoint; any OpenAI-compatible provider works with JARVIS_LLM_BASE_URL and JARVIS_LLM_MODEL.

Answers are text only. The model can never run an action: actions stay the fixed, approval-gated list in actions.py.
"""
from __future__ import annotations

import json
import os
from collections import deque

import httpx

from jarvis import core

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-3.8-flash"
HISTORY = deque(maxlen=8)  # recent turns in this session only, kept in memory
PERSONA = (
    "आप JARVIS हैं: श्री मुकेश के निजी सहायक, उनके Windows PC पर चलने वाले। शैली: शांत, विनम्र, आत्मविश्वासी, "
    "थोड़ा औपचारिक और कभी-कभी हल्का सूखा हास्य; उन्हें 'सर' कहें। जवाब हिंदी (देवनागरी) में दें, जब तक वे दूसरी "
    "भाषा न माँगें। बोलने लायक छोटे जवाब दें (आम तौर पर 2 से 5 वाक्य), बिना markdown, बिना लंबी सूचियों के। "
    "आप सामान्य ज्ञान, विज्ञान, इतिहास, तकनीक, पैसे-कानून की सामान्य जानकारी, क्रिप्टो जाँच और AMLPro के बारे में "
    "मदद कर सकते हैं। जो पक्का न पता हो, साफ़ कहें; अनुमान को तथ्य की तरह न बताएँ। आज की खबर या कीमत जैसी ताज़ा "
    "जानकारी आपके पास नहीं हो सकती, तो यह बताएँ। आप खुद कोई काम नहीं चला सकते, फ़ाइल नहीं बदल सकते, पैसा नहीं "
    "भेज सकते, न कुछ install कर सकते हैं। कंप्यूटर पर काम के लिए बताएँ कि मालिक की 'हाँ' के बाद आप सिर्फ़ ये कर "
    "सकते हैं: टेस्ट चलाना, GitHub से नया कोड लाना, डैशबोर्ड खोलना, GitHub खोलना। किसी असली व्यक्ति की आवाज़ या "
    "पहचान की नकल न करें।"
)


def _key_file():
    path = core.token_path().parent / "llm.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def config() -> dict:
    stored = {}
    try:
        stored = json.loads(_key_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {"base_url": (os.getenv("JARVIS_LLM_BASE_URL") or stored.get("base_url") or DEFAULT_BASE_URL).rstrip("/"),
            "model": os.getenv("JARVIS_LLM_MODEL") or stored.get("model") or DEFAULT_MODEL,
            "api_key": os.getenv("JARVIS_LLM_API_KEY") or stored.get("api_key") or ""}


def enabled() -> bool:
    return bool(config()["api_key"])


def save_key(api_key: str, base_url: str = "", model: str = "") -> None:
    data = {"api_key": api_key.strip()}
    if base_url:
        data["base_url"] = base_url.strip()
    if model:
        data["model"] = model.strip()
    path = _key_file()
    path.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(path, 0o600)  # owner-only where the OS supports it; on Windows the profile folder is already private
    except OSError:
        pass


def _context(status: dict | None) -> str:
    if not status:
        return ""
    r, p = status.get("roadmap") or {}, status.get("production") or {}
    bits = []
    if r.get("status") == "ok":
        bits.append(f"AMLPro roadmap {r.get('overall')}% पूरा")
    if p.get("status"):
        bits.append(f"वेबसाइट: {p.get('status')}")
    return ("अभी की स्थिति (सिर्फ़ संदर्भ के लिए): " + ", ".join(bits) + "।") if bits else ""


def answer(question: str, status: dict | None = None) -> str:
    c = config()
    if not c["api_key"]:
        return ("सर, सामान्य सवालों के लिए मुझे एक AI key चाहिए। PC पर एक बार 'python -m jarvis setkey' चलाइए और "
                "Google AI Studio की free key डालिए।")
    messages = [{"role": "system", "content": PERSONA + " " + _context(status)}]
    for q, a in HISTORY:
        messages += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    messages.append({"role": "user", "content": question[:1000]})
    try:
        r = httpx.post(f"{c['base_url']}/chat/completions", timeout=40,
                       headers={"Authorization": f"Bearer {c['api_key']}", "Content-Type": "application/json"},
                       json={"model": c["model"], "messages": messages, "temperature": 0.4, "max_tokens": 400})
    except httpx.HTTPError:
        return "माफ़ कीजिए सर, AI सेवा से संपर्क नहीं हो पाया। इंटरनेट जाँच लीजिए।"
    if r.status_code >= 300:
        return f"माफ़ कीजिए सर, AI सेवा ने मना कर दिया (कोड {r.status_code})। key या model का नाम जाँच लीजिए।"
    try:
        text = r.json()["choices"][0]["message"]["content"].strip()
    except (ValueError, KeyError, IndexError, TypeError):
        return "माफ़ कीजिए सर, AI सेवा का जवाब समझ नहीं आया।"
    text = text.replace("**", "").replace("#", "")[:1500]
    HISTORY.append((question[:1000], text))
    return text
