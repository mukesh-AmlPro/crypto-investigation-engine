"""S6.17.02: a repeat of an open alert campaign is stored but not emailed or chatted again. TEST FIXTURE data only."""
import json
import uuid

from fastapi.testclient import TestClient

from app import auth
from app.crypto_utils import encrypt_text
from app.db import connect
from app.intel import alert_campaigns, alert_channels, monitoring
from app.main import app

OUTSIDE = "0x" + "a7" * 20


def _owner():
    return "owner-" + uuid.uuid4().hex[:8]


def _watch(owner, wallet):
    return {"id": f"w-{owner}-{wallet}", "tenant_id": "default", "owner_user_id": owner, "network": "ethereum",
            "address": "0x" + wallet * 40}


def _capture(monkeypatch):
    sent = []
    monkeypatch.setattr(alert_channels, "deliver", lambda db, owner, alert, client=None, kinds=None: sent.append((alert["title"], kinds)))
    return sent


def _raise(db, owner, wallet, title, alert_type="large_transaction", tx=None, counterparty=OUTSIDE):
    details = {"counterparty": counterparty} if counterparty else {}
    assert monitoring._raise_alert(db, _watch(owner, wallet), alert_type, title, details, tx or "0x" + uuid.uuid4().hex * 2)
    row = db.execute("SELECT * FROM monitor_alerts WHERE title=? AND owner_user_id=?", (title, owner)).fetchone()
    return dict(row), json.loads(row["details_json"])


def test_same_outside_address_from_a_second_wallet_is_stored_but_not_sent_again(monkeypatch):
    sent, owner = _capture(monkeypatch), _owner()
    with connect() as db:
        monitoring.ensure_schema(db)
        first, first_details = _raise(db, owner, "1", "TEST FIXTURE first")
        second, details = _raise(db, owner, "2", "TEST FIXTURE second", counterparty=OUTSIDE.upper().replace("0X", "0x"))
        same_wallet, same_details = _raise(db, owner, "1", "TEST FIXTURE same wallet")
    assert "notification_grouped_with" not in first_details
    assert details["notification_grouped_with"] == {"id": first["id"], "kind": "address", "value": OUTSIDE}
    assert second["status"] == "open"  # the alert is kept and stays open
    # Wallet 1 again: the campaign already spans two wallets, so it points to the alert that was actually sent.
    assert same_details["notification_grouped_with"] == {"id": first["id"], "kind": "address", "value": OUTSIDE}
    assert sent == [("TEST FIXTURE first", None), ("TEST FIXTURE second", ("webhook",)), ("TEST FIXTURE same wallet", ("webhook",))]


def test_same_wallet_repeat_and_more_severe_alerts_are_still_sent(monkeypatch):
    sent, owner = _capture(monkeypatch), _owner()
    with connect() as db:
        monitoring.ensure_schema(db)
        _raise(db, owner, "1", "TEST FIXTURE low", alert_type="new_counterparty")
        _, same = _raise(db, owner, "1", "TEST FIXTURE same wallet")
        _, worse = _raise(db, owner, "2", "TEST FIXTURE more severe", alert_type="sanctions_match")
    assert "notification_grouped_with" not in same and "notification_grouped_with" not in worse
    assert [kinds for _, kinds in sent] == [None, None, None]


def test_same_transaction_across_rules_is_grouped_but_markers_are_not(monkeypatch):
    sent, owner = _capture(monkeypatch), _owner()
    tx = "0x" + "c3" * 32
    with connect() as db:
        monitoring.ensure_schema(db)
        first, _ = _raise(db, owner, "1", "TEST FIXTURE rule one", tx=tx, counterparty=None)
        _, repeat = _raise(db, owner, "1", "TEST FIXTURE rule two", alert_type="new_counterparty", tx=tx, counterparty=None)
        _, gap = _raise(db, owner, "2", "TEST FIXTURE gap", tx="gap:initial", counterparty=None)
        _, gap2 = _raise(db, owner, "3", "TEST FIXTURE gap two", tx="gap:initial", counterparty=None)
    assert repeat["notification_grouped_with"] == {"id": first["id"], "kind": "transaction", "value": tx}
    assert "notification_grouped_with" not in gap and "notification_grouped_with" not in gap2
    assert [kinds for _, kinds in sent] == [None, ("webhook",), None, None]


def test_services_other_owners_and_resolved_alerts_never_hold_back_a_message(monkeypatch):
    sent = _capture(monkeypatch)
    owner, stranger = _owner(), _owner()
    with connect() as db:
        monitoring.ensure_schema(db)
        _raise(db, stranger, "1", "TEST FIXTURE stranger")
        _, other_owner = _raise(db, owner, "2", "TEST FIXTURE other owner")  # a stranger's alert is not this owner's campaign
        db.execute("UPDATE monitor_alerts SET status='resolved' WHERE owner_user_id=?", (owner,))
        _, after_resolved = _raise(db, owner, "3", "TEST FIXTURE after resolved")
        monkeypatch.setattr(alert_campaigns, "labels_for", lambda db, n, addresses, t: {a: [{"category": "exchange"}] for a in addresses})
        _, service = _raise(db, owner, "4", "TEST FIXTURE service")
    for details in (other_owner, after_resolved, service):
        assert "notification_grouped_with" not in details
    assert all(kinds is None for _, kinds in sent)


def test_a_failing_campaign_check_still_sends(monkeypatch):
    sent, owner = _capture(monkeypatch), _owner()

    def boom(db, alert):
        raise RuntimeError("TEST FIXTURE failure")
    monkeypatch.setattr(alert_campaigns, "repeat_of", boom)
    with connect() as db:
        monitoring.ensure_schema(db)
        _raise(db, owner, "1", "TEST FIXTURE a")
        _, details = _raise(db, owner, "2", "TEST FIXTURE b")
    assert "notification_grouped_with" not in details and [k for _, k in sent] == [None, None]


def test_repeat_skips_email_and_chat_but_reaches_webhooks(monkeypatch):
    owner = _owner()
    with connect() as db:
        alert_channels.ensure_schema(db)
        monitoring.ensure_schema(db)
        for kind in ("slack", "webhook"):
            db.execute("INSERT INTO alert_channels (id,tenant_id,user_id,kind,label,config_enc,hint,min_severity,enabled,created_at) "
                       "VALUES (?,?,?,?,?,?,?,?,1,?)", (str(uuid.uuid4()), "default", owner, kind, kind,
                                                        encrypt_text(json.dumps({"url": "https://hooks.example.test/x"})), "x", "low",
                                                        "2026-12-31T00:00:00+00:00"))
        db.execute("INSERT OR REPLACE INTO notification_prefs (user_id,email_enabled,min_severity,updated_at) VALUES (?,1,'low',?)",
                   (owner, "2026-12-31T00:00:00+00:00"))
    channel_sends, emails = [], []
    monkeypatch.setattr(alert_channels, "send", lambda kind, config, alert, client=None: channel_sends.append((alert["title"], kind)) or "ok")
    monkeypatch.setattr(auth, "smtp_configured", lambda: True)
    monkeypatch.setattr(auth, "_send_email", lambda to, subject, body: emails.append(subject))
    with connect() as db:
        db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES (?,?,?,?,?,?,1,?,?)", (owner, owner + "@example.test", "TEST FIXTURE", "x", "x", "investigator",
                                                  "2026-12-31T00:00:00+00:00", "2026-12-31T00:00:00+00:00"))
        _raise(db, owner, "1", "TEST FIXTURE notified")
        repeat, _ = _raise(db, owner, "2", "TEST FIXTURE repeat")
    assert sorted(channel_sends) == [("TEST FIXTURE notified", "slack"), ("TEST FIXTURE notified", "webhook"),
                                     ("TEST FIXTURE repeat", "webhook")]
    assert len(emails) == 1 and "TEST FIXTURE notified" in emails[0]


def test_delivery_view_explains_the_held_back_message(monkeypatch):
    _capture(monkeypatch)
    client = TestClient(app)
    with connect() as db:
        monitoring.ensure_schema(db)
        first, _ = _raise(db, "admin-1", "8", "TEST FIXTURE shown first", counterparty="0x" + "b8" * 20)
        repeat, _ = _raise(db, "admin-1", "9", "TEST FIXTURE shown repeat", counterparty="0x" + "b8" * 20)
    d = client.get(f"/api/v1/monitoring/alerts/{repeat['id']}/deliveries").json()
    assert d["grouped_with"] == {"id": first["id"], "kind": "address", "value": "0x" + "b8" * 20}
    assert client.get(f"/api/v1/monitoring/alerts/{first['id']}/deliveries").json()["grouped_with"] is None
