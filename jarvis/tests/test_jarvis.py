import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from jarvis import core


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
    monkeypatch.setattr(core, "full_status", lambda client=None: {"roadmap": {"status": "ok", "overall": 55, "sections": [{"name": "Trace", "percent": 78}], "waiting_on_owner": ["S1.8 ClamAV"]},
                                                                  "github": {"status": "unknown"}, "production": {"status": "ok"}})


def client(host="127.0.0.1:8765"):
    from jarvis.app import app
    return TestClient(app, base_url=f"http://{host}")


def test_token_is_created_once_and_private(tmp_path):
    t1, t2 = core.access_token(), core.access_token()
    assert t1 == t2 and len(t1) >= 40
    assert core.token_ok(t1) and not core.token_ok("wrong") and not core.token_ok(None)


def test_api_needs_token_and_loopback_host():
    tok = core.access_token()
    assert client().get("/api/status").status_code == 401
    r = client().get("/api/status", headers={"X-Jarvis-Token": tok})
    assert r.status_code == 200 and "55 percent" in r.json()["summary"] and r.headers["cache-control"] == "no-store"
    # DNS rebinding: a page on evil.example resolving to 127.0.0.1 sends Host: evil.example:8765
    assert client("evil.example:8765").get("/api/status", headers={"X-Jarvis-Token": tok}).status_code == 421


def test_read_only():
    tok = core.access_token()
    assert client().post("/api/status", headers={"X-Jarvis-Token": tok}).status_code == 405


def test_page_has_strict_csp_and_no_token_in_html():
    r = client().get("/")
    assert "script-src 'self'" in r.headers["content-security-policy"] and core.access_token() not in r.text


def test_redaction():
    text = core.redact("token=ghp_" + "a" * 36 + " and github_pat_" + "b" * 40 + " ok")
    assert "ghp_" not in text and "github_pat_" not in text and text.endswith("ok")


def test_git_status_reports_unknown_on_failure():
    def failing(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "fatal")
    assert core.git_status(failing)["status"] == "unknown"


def test_git_commands_are_fixed_and_read_only():
    for cmd in core.GIT_COMMANDS.values():
        assert cmd[0] == "git" and cmd[1] in ("rev-parse", "log", "status")


def test_github_unknown_when_unreachable():
    c = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    assert core.github_status(c)["status"] == "unknown"


def test_roadmap_status_reads_the_real_roadmap():
    r = core.roadmap_status()
    assert r["status"] == "ok" and 0 <= r["overall"] <= 100 and r["sections"]


def test_summary_mentions_unknowns_honestly():
    s = core.spoken_summary({"roadmap": {"status": "unknown"}, "github": {"status": "unknown"}, "production": {"status": "unknown"}})
    assert "unknown" in s.lower()


def test_ask_answers_in_hindi_and_refuses_actions():
    tok = core.access_token()
    r = client().get("/api/ask", params={"q": "status kya hai"}, headers={"X-Jarvis-Token": tok}).json()
    assert r["intent"] == "status" and r["answer"].startswith("सर, AMLPro अभी 55 प्रतिशत")
    r = client().get("/api/ask", params={"q": "sab delete kar do"}, headers={"X-Jarvis-Token": tok}).json()
    assert r["intent"] == "action" and "मंज़ूरी" in r["answer"]
    assert client().get("/api/ask", params={"q": "status"}).status_code == 401
