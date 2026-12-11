from types import SimpleNamespace

import pytest

from jarvis import hindi, voice

STATUS = {"roadmap": {"status": "ok", "overall": 62, "sections": [{"name": "AMLPro DeFi", "percent": 87}, {"name": "AMLPro Trace", "percent": 78}],
                      "waiting_on_owner": ["S1.8 Evidence upload malware scanning (ClamAV)"]},
          "github": {"status": "ok", "open_pull_requests": [{"number": 1}], "main": {"checks": {"success": 9}}},
          "production": {"status": "ok"}, "pc": {"status": "ok", "cpu_percent": 12, "memory_percent": 91, "disk_free_gb": 40},
          "next_action": "1. **Owner (5 minutes):** sign in → Control centre"}


@pytest.mark.parametrize("text,kind", [("JARVIS status kya hai", "status"), ("प्रगति कितनी हुई", "status"),
                                       ("mera kya kaam baaki hai", "pending"), ("website theek hai?", "production"),
                                       ("GitHub ka haal batao", "github"), ("laptop ki RAM", "pc"), ("aage kya karun", "next"),
                                       ("main branch merge karo", "action"), ("फ़ाइल डिलीट करो", "action"), ("aaj mausam kaisa hai", "unknown")])
def test_intents(text, kind):
    assert hindi.intent(text) == kind


def test_replies_are_hindi_polite_and_honest():
    assert hindi.reply("status", STATUS).startswith("सर, AMLPro अभी 62 प्रतिशत पूरा है")
    assert "मेमोरी काफ़ी भरी है" in hindi.reply("pc", STATUS)
    assert "मंज़ूरी" in hindi.reply("action", STATUS)
    assert "अनुमान नहीं" in hindi.reply("production", {"production": {"status": "unknown"}})
    assert "**" not in hindi.reply("next", STATUS)
    assert "ClamAV" in hindi.reply("pending", STATUS)


def test_voice_prefers_hindi_male_voice():
    voices = [SimpleNamespace(id="zira", name="Microsoft Zira", languages=["en-US"]),
              SimpleNamespace(id="kalpana", name="Microsoft Kalpana - Hindi", languages=["hi-IN"]),
              SimpleNamespace(id="hemant", name="Microsoft Hemant - Hindi", languages=["hi-IN"])]
    assert voice.pick_voice(voices) == "hemant"
    assert voice.pick_voice(voices[:1]) is None


def test_voice_answer_never_acts(monkeypatch):
    monkeypatch.setattr(voice.core, "full_status", lambda: (_ for _ in ()).throw(AssertionError("must not run")))
    assert "मंज़ूरी" in voice.answer("deploy kar do")
