import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import alert_channels as ac, monitoring
from app.main import app

SLACK = "https://hooks.slack.com/services/T0000/B0000/" + "x" * 24
DISCORD = "https://discord.com/api/webhooks/123456789/" + "y" * 40
TOKEN = "123456789:" + "A" * 35
ALERT = {"id": "a1", "alert_type": "large_transfer", "severity": "high", "title": "Large transfer",
         "network": "ethereum", "address": "0xabc", "tx_hash": "0xdef", "created_at": "2026-12-11T00:00:00Z"}


def recorder(status=200):
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(status)
    return httpx.Client(transport=httpx.MockTransport(handler)), seen


@pytest.mark.parametrize("kind,target,chat", [
    ("slack", "https://evil.example/services/x", None), ("slack", SLACK.replace("https", "http"), None),
    ("discord", "https://discord.com/api/other/1/2", None), ("telegram", TOKEN, "not a chat"),
    ("telegram", "abc", "12345"), ("webhook", "http://example.com/hook", None),
    ("webhook", "https://127.0.0.1/hook", None), ("webhook", "https://169.254.169.254/latest", None),
    ("webhook", "https://user:pw@example.com/hook", None), ("webhook", "https://example.com:8443/hook", None),
    ("webhook", "https://localhost/hook", None),
])
def test_bad_targets_are_refused(kind, target, chat):
    with pytest.raises(ValueError):
        ac.build_config(kind, target, chat)


def test_hints_never_contain_the_secret():
    for kind, target, chat in [("slack", SLACK, None), ("discord", DISCORD, None), ("telegram", TOKEN, "-100123456")]:
        config, hint = ac.build_config(kind, target, chat)
        assert target not in hint and target[:-4] not in hint


def test_slack_discord_telegram_payloads():
    client, seen = recorder()
    assert ac.send("slack", {"url": SLACK}, ALERT, client) == "ok"
    assert ac.send("discord", {"url": DISCORD}, ALERT, client) == "ok"
    assert ac.send("telegram", {"token": TOKEN, "chat_id": "-1001"}, ALERT, client) == "ok"
    assert "Large transfer" in json.loads(seen[0].content)["text"]
    assert "content" in json.loads(seen[1].content)
    assert str(seen[2].url) == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert json.loads(seen[2].content)["chat_id"] == "-1001"


def test_webhook_is_signed_and_checks_dns(monkeypatch):
    client, seen = recorder()
    config = {"url": "https://hooks.example.com/amlpro", "signing_secret": "s3cret"}
    monkeypatch.setattr(ac, "resolves_public", lambda host: False)
    assert "public" in ac.send("webhook", config, ALERT, client)
    assert not seen
    monkeypatch.setattr(ac, "resolves_public", lambda host: True)
    assert ac.send("webhook", config, ALERT, client) == "ok"
    req = seen[0]
    ts = req.headers["X-AMLPro-Timestamp"]
    assert req.headers["X-AMLPro-Signature"] == ac.sign("s3cret", ts, req.content)
    assert json.loads(req.content)["event"] == "monitoring.alert"


def test_http_error_is_reported_without_target():
    client, _ = recorder(500)
    status = ac.send("slack", {"url": SLACK}, ALERT, client)
    assert status == "error: HTTP 500" and "slack" not in status


def test_api_never_returns_target_and_owner_only(monkeypatch):
    client = TestClient(app)
    r = client.post("/api/v1/monitoring/channels", json={"kind": "slack", "target": SLACK, "min_severity": "medium"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert SLACK not in r.text and body["hint"].startswith("hooks.slack.com/")
    listed = client.get("/api/v1/monitoring/channels").json()
    assert SLACK not in json.dumps(listed)
    with connect() as db:
        stored = db.execute("SELECT config_enc FROM alert_channels WHERE id=?", (body["id"],)).fetchone()[0]
    assert SLACK not in stored
    sent = []
    monkeypatch.setattr(ac, "send", lambda kind, config, alert, client=None: sent.append(config) or "ok")
    assert client.post(f"/api/v1/monitoring/channels/{body['id']}/test").json()["ok"] is True
    assert sent[0]["url"] == SLACK
    r = client.patch(f"/api/v1/monitoring/channels/{body['id']}", json={"enabled": False})
    assert r.json()["enabled"] is False
    assert client.delete(f"/api/v1/monitoring/channels/{body['id']}").status_code == 204
    assert client.delete(f"/api/v1/monitoring/channels/{body['id']}").status_code == 404


def test_webhook_signing_secret_shown_once(monkeypatch):
    client = TestClient(app)
    r = client.post("/api/v1/monitoring/channels", json={"kind": "webhook", "target": "https://hooks.example.com/x"})
    assert r.status_code == 201, r.text
    assert len(r.json()["signing_secret"]) > 30
    assert "signing_secret" not in json.dumps(client.get("/api/v1/monitoring/channels").json())


def test_deliver_respects_severity_and_enabled(monkeypatch):
    calls = []
    monkeypatch.setattr(ac, "send", lambda kind, config, alert, client=None: calls.append(alert["severity"]) or "ok")
    with connect() as db:
        ac.ensure_schema(db)
        for i, (sev, enabled) in enumerate([("high", 1), ("critical", 1), ("low", 0)]):
            db.execute("""INSERT INTO alert_channels (id,tenant_id,user_id,kind,label,config_enc,hint,min_severity,enabled,created_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?)""", (f"d{i}", "default", "deliver-user", "slack", "s",
                       ac.encrypt_text(json.dumps({"url": SLACK})), "h", sev, enabled, "now"))
        monitoring.ensure_schema(db)
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,tx_hash,created_at,updated_at)
                      VALUES (:id,'default','deliver-user','w',:network,:address,:alert_type,:severity,:title,:tx_hash,:created_at,:created_at)""", ALERT)
        assert ac.deliver(db, "deliver-user", ALERT) == 1 and calls == []            # queued; nothing leaves before the commit
    assert calls == ["high"]
    with connect() as db:
        assert [r[0] for r in db.execute("SELECT last_status FROM alert_channels WHERE id IN ('d0','d1') ORDER BY id")] == ["ok", None]


TEAMS = "https://default1a2b.55.environment.api.powerplatform.com:443/powerautomate/automations/direct/workflows/" + "a" * 32 + "/triggers/manual/paths/invoke?api-version=1&sp=%2Ftriggers&sv=1.0&sig=" + "K" * 43


def test_teams_link_and_card(monkeypatch):
    """S6.18.03"""
    config, hint = ac.build_config("teams", TEAMS, None)
    assert config == {"url": TEAMS} and "sig" not in hint and "default1a2b" not in hint
    for bad in ("https://contoso.webhook.office.com/webhookb2/x/IncomingWebhook/y/z", "https://api.powerplatform.com.evil.example/workflows/1?sig=x", "https://evil.example/workflows/1?sig=x&h=.logic.azure.com",
                "https://a.logic.azure.com/workflows/1", TEAMS.replace("https", "http"), TEAMS + "x" * 1500):
        with pytest.raises(ValueError):
            ac.build_config("teams", bad, None)
    client, seen = recorder()
    monkeypatch.setattr(ac, "resolves_public", lambda host: False)
    assert "public" in ac.send("teams", config, ALERT, client) and not seen
    monkeypatch.setattr(ac, "resolves_public", lambda host: True)
    assert ac.send("teams", config, {**ALERT, "title": "[click](https://evil.example)"}, client) == "ok"
    sent = json.loads(seen[0].content)
    card = sent["attachments"][0]
    assert sent["type"] == "message" and card["contentType"] == "application/vnd.microsoft.card.adaptive" and card["content"]["type"] == "AdaptiveCard"
    assert "](" not in seen[0].content.decode() and len(card["content"]["body"]) == 5
