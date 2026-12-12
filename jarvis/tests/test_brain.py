import json

import httpx
import pytest
from fastapi.testclient import TestClient

from jarvis import brain, core


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
    for k in ("JARVIS_LLM_API_KEY", "JARVIS_LLM_BASE_URL", "JARVIS_LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(core, "full_status", lambda client=None: {"roadmap": {"status": "ok", "overall": 95}, "production": {"status": "ok"}})
    brain.HISTORY.clear()


def client():
    from jarvis.app import app
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_off_without_key_and_key_saved_only_on_this_pc(tmp_path):
    assert not brain.enabled()
    brain.save_key("AIza-test-key")
    assert brain.enabled() and json.loads((tmp_path / "llm.json").read_text())["api_key"] == "AIza-test-key"
    assert brain.config()["base_url"].startswith("https://generativelanguage.googleapis.com")


def test_unknown_question_goes_to_the_model_with_persona(monkeypatch):
    brain.save_key("AIza-test-key")
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, auth=headers["Authorization"], body=json)
        return httpx.Response(200, json={"choices": [{"message": {"content": "सर, **भारत** की राजधानी नई दिल्ली है।"}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(brain.httpx, "post", fake_post)
    tok = core.access_token()
    r = client().get("/api/ask", params={"q": "bharat ki rajdhani kya hai"}, headers={"X-Jarvis-Token": tok}).json()
    assert r["intent"] == "chat" and r["answer"] == "सर, भारत की राजधानी नई दिल्ली है।"  # markdown removed for speech
    assert seen["url"].endswith("/chat/completions") and seen["auth"] == "Bearer AIza-test-key"
    system = seen["body"]["messages"][0]["content"]
    assert "JARVIS" in system and "सर" in system and "नकल न करें" in system and "95%" in system


def test_actions_never_go_to_the_model(monkeypatch):
    brain.save_key("AIza-test-key")
    monkeypatch.setattr(brain.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("model must not be asked")))
    tok = core.access_token()
    r = client().get("/api/ask", params={"q": "sab delete kar do"}, headers={"X-Jarvis-Token": tok}).json()
    assert r["intent"] == "action" and "मंज़ूरी" in r["answer"]


def test_provider_errors_are_spoken_politely_without_the_key(monkeypatch):
    brain.save_key("AIza-secret-123")
    monkeypatch.setattr(brain.httpx, "post", lambda url, **k: httpx.Response(403, json={}, request=httpx.Request("POST", url)))
    text = brain.answer("kuch bhi")
    assert "403" in text and "secret" not in text


def test_neural_voice_is_optional():
    tok = core.access_token()
    from jarvis import tts
    if not tts.available():
        assert client().get("/api/tts", params={"text": "नमस्ते सर"}, headers={"X-Jarvis-Token": tok}).status_code == 404
    assert client().get("/api/tts", params={"text": "x"}).status_code == 401
