"""Alerts that can be trusted later (final roadmap, stage 2: M01-03, M01-07, M01-10, M03-01, M03-03, M03-04, M03-06, M03-07, M03-09, M04-03, M04-04, M04-06, M04-09, M05-05,
M05-06, M05-09, S02-10, S04-05). Chain data and channels are TEST FIXTURE data; nothing is sent."""
import asyncio
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.chains import base
from app.chains.base import NotConfigured, RateLimited, SourceUnavailable
from app.db import connect
from app.intel import alert_channels as ac, alert_latency, alert_record, monitoring
from app.main import app
from test_monitoring import INV, FakeChain, W, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

SLACK = "https://hooks.slack.com/services/T0000/B0000/" + "x" * 24


def run(client):
    return client.post("/api/v1/monitoring/run").json()


def large(client, limit="2", **rules):
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": limit, "alert_new_counterparty": False, **rules}).status_code == 200
    run(client)
    FakeChain.rows.append(("big1", "tb1-old-peer", W, "5"))
    run(client)
    return wid, next(a for a in alerts(client) if a["alert_type"] == "large_transaction")


def channel(kind="slack", ident="ch1", brief=0, severity="low"):
    with connect() as db:
        ac.ensure_schema(db)
        db.execute("""INSERT INTO alert_channels (id,tenant_id,user_id,kind,label,config_enc,hint,min_severity,enabled,brief,created_at) VALUES (?,'default',?,?,'Team',?,'h',?,1,?,'now')""",
                   (ident, INV["id"], kind, ac.encrypt_text(json.dumps({"url": SLACK, "signing_secret": "s"})), severity, brief))


@pytest.fixture()
def client():
    as_user(INV)
    return TestClient(app)


# ------------------------------------------------------------------ the severity table and the version of the rules
def test_the_severity_table_is_pinned_and_every_type_has_a_reason():
    table = alert_record.canonical(dict(sorted(monitoring.ALERT_TYPES.items())))
    assert (alert_record.SEVERITY_TABLE, hashlib.sha256(table.encode()).hexdigest()[:16]) == ("severity-1", "fbbe7e1084eedace"), "a severity changed: raise SEVERITY_TABLE and pin the new table here"
    assert set(monitoring.ALERT_TYPES) == set(alert_record.WHY), sorted(set(monitoring.ALERT_TYPES) ^ set(alert_record.WHY))


def test_an_alert_names_the_rules_that_raised_it(client):
    wid, first = large(client)
    assert first["why_this_severity"].startswith("The amount reaches a limit") and first["severity_table"] == "severity-1" and "record_json" not in first
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": "3", "alert_new_counterparty": False})
    FakeChain.rows.append(("big2", "tb1-old-peer", W, "6"))
    run(client)
    second = next(a for a in alerts(client) if a["tx_hash"] == "big2")
    assert first["rule_version"] != second["rule_version"] and len(first["rule_version"]) == 16
    with connect() as db:
        saved = {r["version"]: json.loads(r["rules_json"]) for r in db.execute("SELECT * FROM monitor_rule_versions")}
    assert saved[first["rule_version"]]["rules"]["large_threshold"] == "2" and saved[second["rule_version"]]["rules"]["large_threshold"] == "3"


def test_the_decision_can_be_repeated_from_the_exported_record(client):
    _, alert = large(client)
    d = client.get(f"/api/v1/monitoring/alerts/{alert['id']}/record").json()
    assert d["decision_repeated"] == {"same": True, "reason": "5 BTC against a limit of 2."} and d["transfer"]["transfer"]["tx_hash"] == "big1"
    body = {k: v for k, v in d.items() if k not in ("sha256", "decision_repeated", "note")}
    assert hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == d["sha256"]
    row = {**d["alert"], "severity": "medium"}
    less = {**d["transfer"], "transfer": {**d["transfer"]["transfer"], "amount": "1.99999999"}}
    assert alert_record.repeat(row, d["rules"], less)["same"] is False and alert_record.repeat(row, None, None)["same"] is None
    assert alert_record.repeat({**row, "severity": "low"}, d["rules"], d["transfer"])["same"] is False
    assert alert_record.repeat({**row, "alert_type": "circular_flow"}, d["rules"], d["transfer"])["same"] is None
    out = {**d["transfer"], "transfer": {**d["transfer"]["transfer"], "direction": "out"}}
    assert alert_record.repeat(row, {**d["rules"], "rules": {**d["rules"]["rules"], "direction": "in"}}, out)["same"] is False


def test_an_own_rule_is_repeated_too(client):
    wid = watch(client)
    client.put(f"/api/v1/monitoring/custom-rules/{wid}", json={"rules": [{"name": "From anyone new", "groups": [[{"field": "counterparty", "value": "new"}]]}]})
    run(client)
    FakeChain.rows.append(("n1", "tb1-new-peer", W, "1"))
    run(client)
    got = {a["alert_type"]: client.get(f"/api/v1/monitoring/alerts/{a['id']}/record").json()["decision_repeated"]["same"] for a in alerts(client)}
    assert got["new_counterparty"] is True and got.get("custom_rule", True) is True


# ------------------------------------------------------------------ status changes and outcomes
def test_only_allowed_status_changes_are_taken(client):
    _, alert = large(client)
    url, closed = f"/api/v1/monitoring/alerts/{alert['id']}", {"status": "resolved", "outcome": "false_positive", "reason": "own savings wallet"}
    refused = client.patch(url, json={"status": "resolved"})
    assert refused.status_code == 422 and "at least 5" in refused.text and client.patch(url, json={**closed, "reason": "ok"}).status_code == 422
    assert client.patch(url, json={"status": "open", "outcome": "confirmed", "reason": "long enough"}).status_code == 422
    assert client.patch(url, json=closed).status_code == 200
    wrong = client.patch(url, json={"status": "acknowledged"})
    assert wrong.status_code == 409 and "Possible: open" in wrong.text
    assert client.patch(url, json={"status": "open"}).json()["resolved_at"] is None
    assert client.patch(url, json={"status": "acknowledged"}).json()["acknowledged_at"]
    assert client.patch(url, json={**closed, "outcome": "confirmed", "reason": "second look: it was him"}).status_code == 200
    one = client.get(url).json()
    assert [(o["outcome"], o["set_by"]) for o in one["outcomes"]] == [("false_positive", INV["email"]), ("confirmed", INV["email"])]      # the earlier one is kept
    with connect() as db:
        notes = [json.loads(r[0]) for r in db.execute("SELECT details_json FROM audit_log WHERE action='monitoring.alert_updated' AND target_id=? ORDER BY seq", (alert["id"],))]
    assert [n.get("reopened", False) for n in notes] == [False, True, False, False]


def test_a_low_alert_closes_without_an_outcome_and_a_bulk_change_needs_one(client):
    _, alert = large(client, alert_activity=True)
    rows = alerts(client)
    low = next(a for a in rows if a["alert_type"] == "activity" and a["tx_hash"] == "big1")
    assert client.patch(f"/api/v1/monitoring/alerts/{low['id']}", json={"status": "resolved"}).status_code == 200
    pick = [{"id": alert["id"], "updated_at": alert["updated_at"]}]
    assert client.post("/api/v1/monitoring/alerts/bulk", json={"alerts": pick, "changes": {"status": "resolved"}}).status_code == 422
    assert client.post("/api/v1/monitoring/alerts/bulk", json={"alerts": pick, "changes": {"status": "resolved", "outcome": "undetermined", "reason": "no reply yet"}}).status_code == 200


# ------------------------------------------------------------------ messages leave after the commit
def test_nothing_is_sent_when_the_alert_is_not_saved(client, monkeypatch):
    sent = []
    monkeypatch.setattr(ac, "send", lambda *a: sent.append(a) or "ok")
    wid = watch(client)
    channel()
    with pytest.raises(RuntimeError), connect() as db:
        monitoring.ensure_schema(db)
        row = db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone()
        assert monitoring._raise_alert(db, row, "activity", "TEST FIXTURE", {}, "t")
        raise RuntimeError("the process ends before the commit")
    assert sent == [] and alerts(client) == [] and ac.send_due() == 0


def test_a_message_is_sent_outside_the_transaction_and_found_again_after_a_crash(client, monkeypatch):
    seen = []

    def send(kind, config, alert, client=None):
        with connect() as db:                                             # the alert is saved and the database is free while the message is on its way
            db.execute("BEGIN IMMEDIATE")
            state = db.execute("SELECT status, attempts FROM alert_deliveries").fetchone()
        seen.append((alert["title"], tuple(state), bool(alert.get("may_repeat"))))
        if len(seen) == 1:
            raise SystemExit("killed while sending")
        return "ok"
    monkeypatch.setattr(ac, "send", send)
    wid = watch(client)
    channel()
    with pytest.raises(SystemExit), connect() as db:
        monitoring.ensure_schema(db)
        monitoring._raise_alert(db, db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone(), "activity", "TEST FIXTURE", {}, "t")
    assert len(alerts(client)) == 1 and ac.send_due() == 0                 # another sender may still be at work
    assert ac.send_due(now=time.time() + ac.LEASE_SECONDS + 1) == 1
    assert seen == [("TEST FIXTURE", ("sending", 0), False), ("TEST FIXTURE", ("sending", 0), True)]
    assert ac.send_due(now=time.time() + 9999) == 0 and "can be a repeat" in ac.alert_text({"may_repeat": True})


def test_an_email_waits_in_the_same_queue(client, monkeypatch):
    monkeypatch.setenv("AMLPRO_SMTP_FROM", "sender@example.test")
    monkeypatch.setenv("AMLPRO_BREVO_API_KEY", "test-not-real")
    monkeypatch.setattr(auth, "_send_email", lambda *a: (_ for _ in ()).throw(httpx.ConnectError("down")))
    client.put("/api/v1/monitoring/preferences", json={"email_enabled": True, "min_severity": "low"})
    _, alert = large(client)
    d = client.get(f"/api/v1/monitoring/alerts/{alert['id']}/deliveries").json()["deliveries"]
    assert [(x["kind"], x["attempts"], bool(x["next_retry_at"])) for x in d] == [("email", 1, True)]
    sent = []
    monkeypatch.setattr(auth, "_send_email", lambda *a: sent.append(a))
    assert ac.send_due(now=time.time() + 61) == 1 and sent[0][0] == INV["email"]


def test_messages_that_failed_for_good_are_listed_for_the_super_admin(client, monkeypatch):
    monkeypatch.setattr(ac, "send", lambda *a: "error: HTTP 404")
    channel()
    _, alert = large(client)
    with connect() as db:
        got, other = ac.failed(db, "default"), ac.failed(db, "another-organisation")
    assert got["failed"] == 1 and got["items"][0]["status"] == "error: HTTP 404" and got["items"][0]["owner"] == INV["email"] and SLACK not in json.dumps(got)
    assert other["failed"] == 0 == other["waiting"]


@pytest.mark.parametrize("brief", [0, 1])
def test_a_message_never_holds_details_labels_or_notes(client, monkeypatch, brief):
    monkeypatch.setenv("AMLPRO_PUBLIC_URL", "https://amlpro.example.test")
    texts = []
    monkeypatch.setattr(ac.httpx, "Client", lambda **k: httpx.Client.__new__(httpx.Client))
    monkeypatch.setattr(ac, "send", lambda kind, config, alert, client=None: texts.extend([ac.alert_text(alert), json.dumps(ac.teams_card(alert)), json.dumps(ac.alert_payload(alert))]) or "ok")
    wid = watch(client)
    channel(brief=brief)
    with connect() as db:
        monitoring.ensure_schema(db)
        monitoring._raise_alert(db, db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone(), "high_risk_counterparty", "Transfer with a high-risk labelled address",
                                {"labels": [{"label": "SECRET-LABEL"}], "note": "SECRET-NOTE", "counterparty": "SECRET-PEER"}, "tx-abc")
    assert texts and "SECRET" not in " ".join(texts)
    assert (W in " ".join(texts), "tx-abc" in " ".join(texts)) == (not brief, not brief)
    if brief:
        assert texts[0].startswith("AMLPro: a new alert (HIGH).\nhttps://amlpro.example.test/dashboard/?alert=")


# ------------------------------------------------------------------ one check at a time, errors with advice, a pause with a reason
def test_two_checks_of_one_wallet_never_run_together(client):
    wid = watch(client)
    with connect() as db:
        monitoring.ensure_schema(db)
    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(lambda i: monitoring.claim(wid, f"h{i}"), range(8))) == [False] * 7 + [True]
    assert asyncio.run(monitoring.check_watch(wid))["status"] == "busy"
    later = datetime.now(timezone.utc) + monitoring.LEASE + timedelta(seconds=1)
    assert monitoring.claim(wid, "next", now=later) and not monitoring.claim(wid, "other", now=later)     # a check that died frees the wallet
    monitoring.release(wid, "not-the-holder")
    assert not monitoring.claim(wid, "other", now=later)
    monitoring.release(wid, "next")
    assert asyncio.run(monitoring.check_watch(wid))["status"] == "baseline" and asyncio.run(monitoring.check_watch(wid))["status"] == "checked"


@pytest.mark.parametrize("error,code,word", [(RateLimited("x"), "provider_rate_limited", "next check"), (NotConfigured("x"), "provider_refused", "Control centre"), (SourceUnavailable("secret detail"), "provider_unavailable", "network page")])
def test_a_failed_check_says_what_to_do(client, monkeypatch, error, code, word):
    wid = watch(client)

    async def fail(self, *a, **k):
        raise error
    monkeypatch.setattr(FakeChain, "history", fail)
    run(client)
    failure = client.get(f"/api/v1/monitoring/health/{wid}").json()["failure"]
    assert failure["code"] == code and word in failure["advice"] and "secret" not in json.dumps(failure)


def test_a_pause_needs_a_reason_and_the_gap_is_read_after_it(client):
    wid, _ = large(client)
    url, rules = f"/api/v1/monitoring/rules/{wid}", {"large_threshold": "2", "alert_new_counterparty": False}
    assert client.put(url, json={**rules, "enabled": False}).status_code == 422
    assert client.put(url, json={**rules, "enabled": False, "pause_reason": "customer on holiday"}).json()["pause_reason"] == "customer on holiday"
    FakeChain.rows.append(("while-paused", "tb1-old-peer", W, "9"))
    assert run(client)["checked"] == 0 and "while-paused" not in {a["tx_hash"] for a in alerts(client)}
    assert client.put(url, json=rules).json()["pause_reason"] is None
    run(client)
    assert "while-paused" in {a["tx_hash"] for a in alerts(client)}


# ------------------------------------------------------------------ figures
def test_steps_after_the_alert_and_the_proposed_target(client, monkeypatch):
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    now = datetime.now(timezone.utc)
    with connect() as db:
        monitoring.ensure_schema(db)
        ac._ensure_delivery_schema(db)
        for i, delay in enumerate([10, 20, 30, 40, 2000]):
            at = now - timedelta(hours=i + 1)
            db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,status,created_at,updated_at,acknowledged_at)
                          VALUES (?,'default','u','w','bitcoin','a','activity','low','t',?,?,'open',?,?,?)""",
                       (f"a{i}", json.dumps({"alert_delay_seconds": delay, "source": "Fixture" if i else None}), f"t{i}", at.isoformat(), at.isoformat(), (at + timedelta(minutes=10)).isoformat() if i < 2 else None))
        db.execute("INSERT INTO alert_deliveries (alert_id,channel_id,attempts,status,last_attempt_at,delivered_at) VALUES ('a0','c',1,'ok','x',?)", ((now - timedelta(hours=1) + timedelta(seconds=5)).isoformat(),))
        s = alert_latency.summary(db, "default", now=now)
    b = s["networks"][0]
    assert (b["median_seconds"], b["p95_seconds"], b["p99_seconds"], b["target_seconds"], b["within_target_percent"]) == (30.0, 1608.0, 1921.6, 1200, 80.0)
    assert [(x["source"], x["measured"]) for x in s["sources"]] == [("Fixture", 4), ("source not stored", 1)]
    assert s["steps"]["alert_to_first_message"]["median_seconds"] == 5.0 and s["steps"]["alert_to_acknowledged"]["measured"] == 2 and s["steps"]["alert_to_resolved"]["median_seconds"] is None
    assert s["workload"]["open_alert_age_hours"] == {"open": 5, "median": 3.0, "p95": 4.8} and "not a promise" in s["target_note"]


# ------------------------------------------------------------------ waiting for a provider
class Node(base.ChainAdapter):
    id, name, symbol, decimals, family = "ethereum", "Node", "ETH", 18, "EVM"


def _answers(monkeypatch, *answers):
    calls = []

    def handler(request):
        calls.append(time.monotonic())
        return answers[min(len(calls), len(answers)) - 1]
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    return calls


def test_a_long_waiting_time_is_kept_in_full(monkeypatch):
    calls = _answers(monkeypatch, httpx.Response(429, headers={"retry-after": "120"}), httpx.Response(200, json={"ok": 1}))
    with pytest.raises(RateLimited, match="120 seconds"):
        asyncio.run(Node().request("GET", "https://slow.example/x", cache=False))
    with pytest.raises(RateLimited, match="asked for a pause"):
        asyncio.run(Node().request("GET", "https://slow.example/y", cache=False))
    assert len(calls) == 1 and 115 < base.resting("slow.example") <= 120 and base.resting("other.example") == 0
    base._RESTING["slow.example"] = time.monotonic() - 1
    assert asyncio.run(Node().request("GET", "https://slow.example/y", cache=False)) == {"ok": 1}


def test_waiting_grows_and_differs():
    for attempt, middle in ((0, 0.5), (1, 1.0), (2, 2.0)):
        seen = {base.backoff(attempt) for _ in range(200)}
        assert len(seen) > 100 and 0.75 * middle <= min(seen) < max(seen) <= 1.25 * middle
    at = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
    assert [base.asked_wait(x, at) for x in ("7", "1.5", "Sat, 02 Jan 2027 12:01:00 GMT", "Sat, 02 Jan 2027 11:00:00 GMT", "999999999", "soon", "", None)] == [7, 1.5, 60, 0, 3600, None, None, None]


def test_an_answer_that_is_far_too_large_is_dropped(monkeypatch):
    monkeypatch.setattr(base, "MAX_RESPONSE", 1000)
    _answers(monkeypatch, httpx.Response(200, content=b'"' + b"x" * 5000 + b'"'))
    with pytest.raises(SourceUnavailable, match="does not read"):
        asyncio.run(Node().request("GET", "https://big.example/x", cache=False))
