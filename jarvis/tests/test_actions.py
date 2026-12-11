"""J08: JARVIS acts only after the owner's yes, bound to one action, once, in time; phone approvals are opt-in."""
import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from jarvis import actions, core, hindi, remote


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
    monkeypatch.delenv("JARVIS_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("JARVIS_TELEGRAM_CHAT_ID", raising=False)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(clock=None):
    ran, opened = [], []

    def runner(argv, **kw):
        ran.append((argv, kw))
        return subprocess.CompletedProcess(argv, 0, "3 passed\n", "")
    a = actions.Approvals(runner=runner, opener=opened.append, clock=clock or Clock(), background=False)
    return a, ran, opened


def test_nothing_runs_without_yes_and_no_declines():
    a, ran, _ = make()
    p = a.propose("run_tests")
    assert p["state"] == "pending" and not ran
    assert a.decide(p["id"], "run_tests", False, "local")["state"] == "declined" and not ran


def test_yes_runs_the_fixed_command_once():
    a, ran, _ = make()
    p = a.propose("run_tests")
    done = a.decide(p["id"], "run_tests", True, "local")
    assert done["state"] == "done" and done["result"] == "3 passed"
    argv, kw = ran[0]
    assert argv == actions.ACTIONS["run_tests"]["argv"] and kw["shell"] is False and kw["cwd"] == core.ROOT
    with pytest.raises(PermissionError):  # no replay
        a.decide(p["id"], "run_tests", True, "local")
    assert len(ran) == 1


def test_yes_is_bound_to_the_proposed_action():
    a, ran, _ = make()
    p = a.propose("open_github")
    with pytest.raises(LookupError):
        a.decide(p["id"], "git_pull", True, "local")
    assert not ran


def test_approval_expires():
    clock = Clock()
    a, ran, _ = make(clock)
    p = a.propose("git_pull")
    clock.t += actions.APPROVAL_SECONDS + 1
    with pytest.raises(PermissionError):
        a.decide(p["id"], "git_pull", True, "local")
    assert not ran


def test_unknown_actions_and_flooding_are_refused():
    a, _, _ = make()
    with pytest.raises(ValueError):
        a.propose("rm -rf /")
    for _ in range(actions.MAX_PROPOSALS_PER_10_MIN):
        a.propose("open_github")
    with pytest.raises(PermissionError):
        a.propose("open_github")


def test_actions_are_fixed_and_not_destructive():
    for a in actions.ACTIONS.values():
        if "argv" in a:
            joined = " ".join(a["argv"])
            assert not any(w in joined for w in ("push", "reset", "rm ", "del ", "merge", "deploy", "--force"))
        else:
            assert a["url"].startswith("https://") and not a["remote_ok"]


def test_remote_needs_secret_and_remote_ok():
    a, ran, opened = make()
    p = a.propose("open_dashboard", source="telegram")
    with pytest.raises(PermissionError):  # opening things on the PC screen is approved only at the PC
        a.decide(p["id"], "open_dashboard", True, "remote", secret=a.secret_for(p["id"]))
    q = a.propose("run_tests", source="telegram")
    with pytest.raises(PermissionError):
        a.decide(q["id"], "run_tests", True, "remote", secret="guess")
    assert a.decide(q["id"], "run_tests", True, "remote", secret=a.secret_for(q["id"]))["state"] == "done"
    assert not opened and len(ran) == 1


def test_audit_log_records_everything_without_secrets(tmp_path):
    a, _, _ = make()
    p = a.propose("run_tests")
    a.decide(p["id"], "run_tests", True, "local")
    events = [json.loads(line)["event"] for line in (tmp_path / "audit.log").read_text(encoding="utf-8").splitlines()]
    assert events == ["proposed", "approved", "done"]
    assert a.secret_for(p["id"]) not in (tmp_path / "audit.log").read_text(encoding="utf-8")


def test_hindi_yes_no_and_action_words():
    assert hindi.action_key("tests chalao") == "run_tests" and hindi.action_key("dashboard kholo") == "open_dashboard"
    assert hindi.action_key("server delete karo") is None and hindi.intent("server delete karo") == "action"
    assert hindi.yes_no("हाँ") is True and hindi.yes_no("ji haan") is True
    assert hindi.yes_no("haan nahi") is False and hindi.yes_no("status batao") is None
    assert hindi.ask_permission("टेस्ट रन", 120).startswith("सर, क्या मैं टेस्ट रन शुरू करूँ?")


# ------------------------------------------------------------------ web API

def client():
    from jarvis.app import app
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_api_flow_and_csrf(monkeypatch):
    a, ran, _ = make()
    monkeypatch.setattr(actions, "APPROVALS", a)
    tok = {"X-Jarvis-Token": core.access_token()}
    c = client()
    assert c.post("/api/actions/propose", json={"action": "run_tests"}).status_code == 401
    assert c.post("/api/actions/propose", json={"action": "run_tests"}, headers={**tok, "Origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/actions/propose", json={"action": "format_disk"}, headers=tok).status_code == 400
    ask = c.get("/api/ask", params={"q": "tests chalao"}, headers=tok).json()
    assert ask["action"] == "run_tests" and "हाँ या नहीं" in ask["answer"] and not ran
    p = c.post("/api/actions/propose", json={"action": "run_tests"}, headers={**tok, "Origin": "http://127.0.0.1:8765"}).json()
    assert p["state"] == "pending" and "secret" not in p and not ran
    d = c.post(f"/api/actions/{p['id']}/decide", json={"action": "run_tests", "approve": True}, headers=tok)
    assert d.status_code == 200 and d.json()["state"] == "done" and len(ran) == 1
    assert c.post(f"/api/actions/{p['id']}/decide", json={"action": "run_tests", "approve": True}, headers=tok).status_code == 409
    assert c.post("/api/status", headers=tok).status_code == 405


# ------------------------------------------------------------------ phone approvals (Telegram)

class FakeTelegram:
    def __init__(self):
        self.sent = []

    def post(self, url, json=None):
        self.sent.append((url.rsplit("/", 1)[-1], json))

        class R:
            status_code = 200

            def json(self):
                return {"ok": True, "result": []}
        return R()


def test_phone_approvals_are_off_by_default():
    assert remote.config() is None and remote.start(make()[0]) is None


def test_phone_only_trusts_the_owner_chat(monkeypatch):
    a, ran, _ = make()
    tg = FakeTelegram()
    r = remote.Remote("123456:" + "x" * 35, 42, a, client=tg)
    a.listeners.append(r.on_proposal)
    monkeypatch.setattr(core, "full_status", lambda client=None: {"roadmap": {"status": "ok", "overall": 62, "sections": []}})
    # a stranger cannot propose or ask
    r.handle({"message": {"chat": {"id": 7}, "from": {"id": 7}, "text": "tests chalao"}})
    assert not tg.sent and not a.listing()
    # the owner asks; JARVIS sends yes/no buttons
    r.handle({"message": {"chat": {"id": 42}, "from": {"id": 42}, "text": "tests chalao"}})
    method, body = tg.sent[-1]
    assert method == "sendMessage" and "क्या मैं" in body["text"]
    yes = body["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    # a stranger pressing a forwarded button does nothing
    r.handle({"callback_query": {"id": "1", "from": {"id": 7}, "message": {"chat": {"id": 42}}, "data": yes}})
    assert not ran
    # a forged button without the secret does nothing
    pid = yes.split(":")[1]
    r.handle({"callback_query": {"id": "2", "from": {"id": 42}, "message": {"chat": {"id": 42}}, "data": f"a:{pid}:guess"}})
    assert not ran and "मान्य नहीं" in tg.sent[-1][1]["text"]
    r.handle({"callback_query": {"id": "3", "from": {"id": 42}, "message": {"chat": {"id": 42}}, "data": yes}})
    assert len(ran) == 1
    r.handle({"callback_query": {"id": "4", "from": {"id": 42}, "message": {"chat": {"id": 42}}, "data": yes}})
    assert len(ran) == 1  # used once
    r.handle({"message": {"chat": {"id": 42}, "from": {"id": 42}, "text": "status kya hai"}})
    assert "62 प्रतिशत" in tg.sent[-1][1]["text"]


def test_telegram_token_is_redacted():
    assert "x" * 35 not in core.redact("https://api.telegram.org/bot123456789:" + "x" * 35 + "/getUpdates")
