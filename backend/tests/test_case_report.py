"""Case links, typed findings, final decision and case report (sections 25, 27). TEST FIXTURE data."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "inv-2", "email": "inv2@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}


def setup():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u


def make_case(client):
    return client.post("/api/v1/cases", json={"title": "TEST FIXTURE victim case", "subject_address": ADDR, "network": "bitcoin",
                                              "description": "Victim reported loss"}).json()["id"]


@pytest.mark.parametrize("actor", [INV, SUPER])
def test_external_release_requires_reviewed_content_and_records_authorization(actor):
    setup()
    as_user(INV)
    client = TestClient(app)
    route = f"/api/v1/cases/{make_case(client)}"
    as_user(actor)
    preview = client.get(route + "/report?format=json")
    assert preview.headers["X-AMLPro-Report-Audience"] == "internal"
    payload = {"content_sha256": preview.json()["content_sha256"]}
    assert client.post(route + "/report/release", json={}).status_code == 422
    pdf = client.post(route + "/report/release", json=payload)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["X-AMLPro-Report-Audience"] == "external"
    assert pdf.headers["X-Content-SHA256"] == payload["content_sha256"]
    events = client.get(route).json()["events"]
    assert sum(e["event_type"] == "report_release_authorized" for e in events) == 1


def test_external_release_denies_assignee_other_tenant_changed_and_sensitive_reports():
    from app.db import connect
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    route = f"/api/v1/cases/{cid}"
    with connect() as db:
        db.execute("UPDATE cases SET assigned_user_id=? WHERE id=?", (OTHER["id"], cid))
    as_user(OTHER)
    preview = client.get(route + "/report?format=json")
    assert preview.status_code == 200
    payload = {"content_sha256": preview.json()["content_sha256"]}
    assert client.post(route + "/report/release", json=payload).status_code == 403
    as_user(dict(SUPER, tenant_id="elsewhere"))
    assert client.post(route + "/report/release", json=payload).status_code == 404
    as_user(INV)
    payload["content_sha256"] = client.get(route + "/report?format=json").json()["content_sha256"]
    assert client.post(route + "/notes", json={"body": "New observation"}).status_code == 201
    assert client.post(route + "/report/release", json=payload).status_code == 409
    assert client.post(route + "/notes", json={"body": "password: synthetic-fixture"}).status_code == 201
    payload["content_sha256"] = client.get(route + "/report?format=json").json()["content_sha256"]
    denied = client.post(route + "/report/release", json=payload)
    assert denied.status_code == 409 and "high-severity" in denied.json()["detail"]
    assert all(e["event_type"] != "report_release_authorized" for e in client.get(route).json()["events"])


def test_links_findings_decision_and_report():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    inv = client.post("/api/v1/workspace/investigations", json={"title": "Trace", "network": "bitcoin", "address": ADDR,
        "snapshot": {"trace_summary": {"addresses": 2}, "exposures": [{"address": "bc1-bad", "exposure": "Direct exposure", "hop": 1, "sanctions": "x"}]},
        "graph": {"nodes": [{"address": ADDR}, {"address": "bc1-bad"}], "edges": [{"from": ADDR, "to": "bc1-bad", "tx_hash": "t1", "asset": "BTC", "amount": "1"}]}}).json()["id"]
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "wallet", "network": "bitcoin", "reference": "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "wallet", "network": "bitcoin", "reference": "not-valid"}).status_code == 422
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": "ab" * 32, "note": "theft"}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": inv}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": inv}).status_code == 409
    for kind, text in [("fact", "Victim sent 1 BTC on 2026-01-01 (tx ab..)"), ("automated", "Assistant flagged rapid movement"),
                       ("unverified", "News report links collector to group X"), ("hypothesis", "Collector may be an exchange deposit"),
                       ("conclusion", "Funds reached exchange; request KYC")]:
        assert client.post(f"/api/v1/cases/{cid}/findings", json={"kind": kind, "body": text}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "Made up", "rationale": "xxxxx"}).status_code == 422
    assert client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "Escalate internally", "rationale": "Exchange identified"}).status_code == 200
    j = client.get(f"/api/v1/cases/{cid}/report?format=json").json()
    assert j["case"]["id"] == cid and j["final_decision"]["decision"] == "Escalate internally"
    assert [w["address"] for w in j["wallets"]] == [ADDR, "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"]
    assert j["transactions"][0]["note"] == "theft" and j["investigations"][0]["exposures"][0]["address"] == "bc1-bad"
    assert j["findings"]["Verified fact"][0]["text"].startswith("Victim sent") and j["findings"]["Hypothesis"]
    assert j["findings"]["Investigator conclusion"] and j["findings"]["Automated finding"] and j["findings"]["Source-backed but unverified"]
    assert "Insufficient data" in j["wallets"][0]["sanctions"]  # no dataset loaded: never "no match"
    pdf = client.get(f"/api/v1/cases/{cid}/report")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["X-Content-SHA256"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}").json()["events"]]
    assert {"link_added", "finding_added", "decision_recorded", "report_generated"} <= set(events)
    # Plain notes still work after the schema change.
    assert client.post(f"/api/v1/cases/{cid}/notes", json={"body": "plain note"}).status_code == 201


def test_authorization_and_closed_cases():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    as_user(OTHER)
    assert client.get(f"/api/v1/cases/{cid}/report?format=json").status_code == 404
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": "ab" * 32}).status_code == 404
    other_inv = client.post("/api/v1/workspace/investigations", json={"title": "Not yours"}).json()["id"]
    as_user(INV)
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": other_inv}).status_code == 404
    client.patch(f"/api/v1/cases/{cid}", json={"status": "closed"})
    assert client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": "late"}).status_code == 409
    empty_report = client.get(f"/api/v1/cases/{cid}/report?format=json")
    assert empty_report.status_code == 200  # reports still available for closed cases
    assert empty_report.json()["decision_history"] == []
    empty_pdf = client.get(f"/api/v1/cases/{cid}/report")
    assert empty_pdf.status_code == 200 and empty_pdf.content.startswith(b"%PDF")


def test_trace_assistant_finding_context_survives_report_exports(monkeypatch):
    from reportlab import rl_config

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    finding = (
        "Rules-based lead from bitcoin\n"
        "E1 | tx-fixture-1 | Source fixture node | retrieved 2026-12-09T00:00:00Z\n"
        "Coverage: 1 transfer, partial history\n"
        "Data gap: next page unavailable"
    )
    route = f"/api/v1/cases/{cid}"
    saved = client.post(f"{route}/findings", json={"kind": "automated", "body": finding})
    assert saved.status_code == 201
    report = client.get(f"{route}/report?format=json").json()
    assert report["findings"]["Automated finding"][0]["text"] == finding
    assert report["findings"]["Verified fact"] == []
    pdf = client.get(f"{route}/report")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    for text in (b"Automated finding", b"tx-fixture-1", b"Source fixture node",
                 b"partial history", b"next page unavailable"):
        assert text in pdf.content


def test_report_includes_where_the_funds_went():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    dest = {"available": True, "categories": [{"category": "exchange", "entities": [
        {"entity": "Binance deposit", "received": [{"asset": "BTC", "amount": "0.8", "share_of_sent": 80.0}],
         "addresses": [{"address": "bc1qexchange000000000000000000000000000", "hop": 2, "deposits": []}]}]}]}
    inv = client.post("/api/v1/workspace/investigations", json={"title": "Forward trace", "network": "bitcoin", "address": ADDR,
                                                                "snapshot": {"destinations": dest}}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": inv})
    j = client.get(f"/api/v1/cases/{cid}/report?format=json").json()
    row = j["investigations"][0]["destinations"][0]
    assert row["entity"] == "Binance deposit" and row["received"] == "0.8 BTC (80.0%)"
    pdf = client.get(f"/api/v1/cases/{cid}/report")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    from app.case_report import destination_rows
    assert destination_rows({"available": False}) == [] and destination_rows(None) == []


def test_str_facts_draft_uses_only_case_facts():
    """S8.5: a draft facts sheet for the MLRO; never claims to be an official form; hypotheses kept apart."""
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": "ab" * 32, "note": "theft | <b>x</b>"})
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": "Victim sent 1 BTC on 2026-01-01"})
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "hypothesis", "body": "Collector may be an exchange deposit"})
    client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "File regulatory report", "rationale": "Funds reached a mixer"})
    r = client.get(f"/api/v1/cases/{cid}/report?format=str-facts")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert r.headers["content-disposition"].endswith('.str-facts.md"') and r.headers["X-Content-SHA256"]
    text = r.text
    assert "(DRAFT)" in text and "AMLPro does not file reports" in text and "not FIU-IND FINnet" in text
    assert "File regulatory report — Funds reached a mixer" in text and f"`{ADDR}`" in text
    assert "**Verified fact**" in text and "Victim sent 1 BTC" in text
    assert "Hypotheses (not established, do not report as fact):" in text and "Collector may be" in text
    assert "theft / &lt;b>x&lt;/b>" in text  # table-safe and no HTML
    assert [l[:5] for l in text.splitlines() if l.startswith("## ")] == [f"## {i}." for i in range(1, 9)]  # no gaps
    assert "## 8. To complete before filing" in text and "Customer identity and KYC" in text and "Case opened" in text
    as_user(OTHER)
    assert client.get(f"/api/v1/cases/{cid}/report?format=str-facts").status_code == 404


def test_decision_log_appends_and_designated_reviewer_signs_once():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    from app.db import connect

    with connect() as db:
        db.execute(
            "UPDATE cases SET reviewer_user_id=?, reviewer_email=? WHERE id=?",
            (OTHER["id"], OTHER["email"], cid),
        )

    route = f"/api/v1/cases/{cid}"
    assert client.post(
        f"{route}/decisions",
        json={"decision": "Monitor", "rationale": "     "},
    ).status_code == 422
    first = client.post(
        f"{route}/decisions",
        json={"decision": "Monitor", "rationale": "Continue observing verified flows"},
    )
    assert first.status_code == 201
    first_id = first.json()["id"]
    # The compatibility route also appends; it does not replace the prior record.
    second = client.post(
        f"{route}/decision",
        json={"decision": "Escalate internally", "rationale": "New source evidence warrants escalation"},
    )
    assert second.status_code == 200
    second_id = client.get(f"{route}/decisions").json()["current_decision_id"]
    assert second_id != first_id

    as_user(OTHER)
    history = client.get(f"{route}/decisions")
    assert history.status_code == 200
    items = history.json()["items"]
    assert [item["id"] for item in items] == [first_id, second_id]
    assert items[0]["actor_user_id"] == INV["id"]
    assert items[0]["actor_email"] == INV["email"]
    assert items[0]["created_at"]
    assert items[0]["review_status"] == "pending"
    assert client.post(
        f"{route}/decisions/{first_id}/review",
        json={"outcome": "approved", "rationale": "Old decision is not current"},
    ).status_code == 409

    assert client.post(
        f"{route}/decisions/{second_id}/review",
        json={"outcome": "approved", "rationale": "     "},
    ).status_code == 422
    approved = client.post(
        f"{route}/decisions/{second_id}/review",
        json={"outcome": "approved", "rationale": "Evidence and rationale reviewed"},
    )
    assert approved.status_code == 201
    assert approved.json()["review_status"] == "approved"
    assert approved.json()["review"]["reviewer_user_id"] == OTHER["id"]
    assert approved.json()["review"]["reviewer_email"] == OTHER["email"]
    assert approved.json()["review"]["reviewed_at"]
    assert client.post(
        f"{route}/decisions/{second_id}/review",
        json={"outcome": "returned", "rationale": "Cannot overwrite sign-off"},
    ).status_code == 409

    # The case owner cannot impersonate the designated reviewer.
    as_user(INV)
    assert client.post(
        f"{route}/decisions/{second_id}/review",
        json={"outcome": "approved", "rationale": "Self approval is not allowed"},
    ).status_code == 403
    report = client.get(f"{route}/report?format=json").json()
    assert [item["id"] for item in report["decision_history"]] == [first_id, second_id]
    assert report["decision_history"][1]["review"]["outcome"] == "approved"

    # SQLite constraints make the API's append-only promise enforceable.
    with pytest.raises(sqlite3.IntegrityError):
        with connect() as db:
            db.execute("UPDATE case_decisions SET rationale='rewritten' WHERE id=?", (first_id,))
    with pytest.raises(sqlite3.IntegrityError):
        with connect() as db:
            db.execute("DELETE FROM case_decisions WHERE id=?", (first_id,))
    with pytest.raises(sqlite3.IntegrityError):
        with connect() as db:
            db.execute("UPDATE case_decision_reviews SET rationale='rewritten' WHERE decision_id=?", (second_id,))


def test_decision_log_rejects_self_review_and_hides_other_tenant_cases():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    from app.db import connect

    with connect() as db:
        db.execute(
            "UPDATE cases SET reviewer_user_id=?, reviewer_email=? WHERE id=?",
            (INV["id"], INV["email"], cid),
        )
    route = f"/api/v1/cases/{cid}"
    decision = client.post(
        f"{route}/decisions",
        json={"decision": "Monitor", "rationale": "Continue checking the evidence"},
    ).json()

    # A designated reviewer who authored the decision cannot sign it off.
    assert client.post(
        f"{route}/decisions/{decision['id']}/review",
        json={"outcome": "approved", "rationale": "Cannot approve my own decision"},
    ).status_code == 403

    as_user(OTHER)
    assert client.get(f"{route}/decisions").status_code == 404

    other_tenant = {**OTHER, "id": "outside-tenant", "tenant_id": "other"}
    as_user(other_tenant)
    assert client.get(f"{route}/decisions").status_code == 404


def test_legacy_materialized_decision_is_explicitly_unreviewed_snapshot():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    from app.db import connect

    from app.case_report import ensure_schema

    with connect() as db:
        ensure_schema(db)
        db.execute(
            """UPDATE cases SET reviewer_user_id=?, reviewer_email=?, final_decision=?,
               decision_rationale=?, decision_by=?, decision_at=NULL WHERE id=?""",
            (OTHER["id"], OTHER["email"], "Monitor", "Legacy decision rationale",
             "legacy@example.test", cid),
        )

    route = f"/api/v1/cases/{cid}"
    history = client.get(f"{route}/decisions")
    assert history.status_code == 200
    assert client.patch(route, json={"status": "closed"}).status_code == 409
    legacy = history.json()["items"]
    assert len(legacy) == 1
    assert history.json()["current_decision_id"] == legacy[0]["id"]
    assert legacy[0]["origin"] == "legacy_snapshot"
    assert legacy[0]["review_status"] == "not_recorded"
    assert legacy[0]["review"] is None
    assert legacy[0]["actor_user_id"] is None
    assert legacy[0]["created_at"] is None
    legacy_report = client.get(f"{route}/report?format=json").json()
    assert legacy_report["decision_history"][0]["review_status"] == "not_recorded"
    legacy_pdf = client.get(f"{route}/report")
    assert legacy_pdf.status_code == 200 and legacy_pdf.content.startswith(b"%PDF")

    as_user(OTHER)
    blocked = client.post(
        f"{route}/decisions/{legacy[0]['id']}/review",
        json={"outcome": "approved", "rationale": "Legacy attribution is insufficient"},
    )
    assert blocked.status_code == 409

    as_user(INV)
    appended = client.post(
        f"{route}/decisions",
        json={"decision": "Escalate internally", "rationale": "New independently attributed record"},
    )
    assert appended.status_code == 201
    items = client.get(f"{route}/decisions").json()["items"]
    assert [item["origin"] for item in items] == ["legacy_snapshot", "analyst"]


def test_super_admin_can_edit_but_cannot_replace_designated_reviewer_signoff():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    from app.db import connect

    with connect() as db:
        db.execute(
            "UPDATE cases SET reviewer_user_id=?, reviewer_email=? WHERE id=?",
            (OTHER["id"], OTHER["email"], cid),
        )
    route = f"/api/v1/cases/{cid}"

    as_user(SUPER)
    assert client.get(f"{route}/decisions").status_code == 200
    decision = client.post(
        f"{route}/decisions",
        json={"decision": "Monitor", "rationale": "Admin recorded a same-tenant review decision"},
    )
    assert decision.status_code == 201
    assert client.post(
        f"{route}/decisions/{decision.json()['id']}/review",
        json={"outcome": "approved", "rationale": "Admin is not the designated reviewer"},
    ).status_code == 403

    as_user(OTHER)
    approved = client.post(
        f"{route}/decisions/{decision.json()['id']}/review",
        json={"outcome": "approved", "rationale": "Designated reviewer approved"},
    )
    assert approved.status_code == 201


def test_case_purge_cascade_removes_decision_and_review_rows():
    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    from app.db import connect

    with connect() as db:
        db.execute(
            "UPDATE cases SET reviewer_user_id=?, reviewer_email=? WHERE id=?",
            (OTHER["id"], OTHER["email"], cid),
        )
    route = f"/api/v1/cases/{cid}"
    decision = client.post(
        f"{route}/decisions",
        json={"decision": "Monitor", "rationale": "Stored before an authorized retention purge"},
    ).json()
    as_user(OTHER)
    assert client.post(
        f"{route}/decisions/{decision['id']}/review",
        json={"outcome": "returned", "rationale": "The record is returned for further review"},
    ).status_code == 201

    # Database-level cascade supports a future authorized purge transaction;
    # this fixture simulates only the storage deletion, not purge authorization.
    with connect() as db:
        # Other existing case tables are retained/deleted by their own purge
        # policy. Remove their fixture rows to isolate this ledger's cascade.
        for table in ("case_events", "case_notes", "case_evidence", "case_links"):
            db.execute(f"DELETE FROM {table} WHERE case_id=?", (cid,))
        db.execute("DELETE FROM cases WHERE id=?", (cid,))
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM case_decisions WHERE case_id=?", (cid,)).fetchone()[0] == 0
        assert db.execute(
            "SELECT COUNT(*) FROM case_decision_reviews WHERE decision_id=?",
            (decision["id"],),
        ).fetchone()[0] == 0


def test_decision_writes_hold_one_transaction_from_case_check_through_audit(monkeypatch):
    from app import case_report
    from app.db import connect

    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    with connect() as db:
        db.execute("UPDATE cases SET reviewer_user_id=?, reviewer_email=? WHERE id=?",
                   (OTHER["id"], OTHER["email"], cid))

    checked = []
    original = case_report.ensure_case

    def check_transaction(db, case_id, *args, **kwargs):
        checked.append(db.in_transaction)
        return original(db, case_id, *args, **kwargs)

    monkeypatch.setattr(case_report, "ensure_case", check_transaction)
    base = f"/api/v1/cases/{cid}"
    decision = {"decision": "Monitor", "rationale": "Synthetic follow-up review."}
    assert client.post(base + "/decision", json=decision).status_code == 200
    current = client.post(base + "/decisions", json=decision)
    assert current.status_code == 201
    as_user(OTHER)
    review = client.post(base + "/decisions/" + current.json()["id"] + "/review",
                         json={"outcome": "approved", "rationale": "Supporting records reviewed."})
    assert review.status_code == 201
    assert len(checked) >= 3 and all(checked)


def test_failed_audit_rolls_back_both_decision_and_current_case_snapshot(monkeypatch):
    from app import case_report
    from app.db import connect

    setup()
    as_user(INV)
    client = TestClient(app, raise_server_exceptions=False)
    cid = make_case(client)
    base = f"/api/v1/cases/{cid}/decisions"
    first = client.post(base, json={"decision": "Monitor", "rationale": "Original fixture rationale."})
    assert first.status_code == 201

    def fail_event(*args, **kwargs):
        raise RuntimeError("Synthetic audit failure")

    monkeypatch.setattr(case_report, "record_event", fail_event)
    failed = client.post(base, json={"decision": "Monitor", "rationale": "This change must roll back."})
    assert failed.status_code == 500
    history = client.get(base).json()
    assert [item["id"] for item in history["items"]] == [first.json()["id"]]
    with connect() as db:
        row = db.execute("SELECT decision_rationale FROM cases WHERE id=?", (cid,)).fetchone()
        assert row["decision_rationale"] == "Original fixture rationale."


def test_closure_requires_current_independent_approval():
    from app.db import connect

    setup()
    as_user(INV)
    client = TestClient(app)
    cid = make_case(client)
    route = f"/api/v1/cases/{cid}"
    close = {"status": "closed"}
    payload = {"decision": "Monitor", "rationale": "Synthetic follow-up review"}
    assert client.post(route + "/decision", json=payload).status_code == 200
    assert client.patch(route, json=close).status_code == 409
    with connect() as db:
        db.execute("UPDATE cases SET reviewer_user_id=?, reviewer_email=? WHERE id=?",
                   (OTHER["id"], OTHER["email"], cid))
    for outcome in ("returned", "approved", "approved"):
        decision = client.post(route + "/decisions", json=payload).json()
        assert client.patch(route, json=close).status_code == 409
        assert client.get(route).json()["closed_at"] is None
        as_user(OTHER)
        assert client.patch(route, json=close).status_code == 404
        review = client.post(f"{route}/decisions/{decision['id']}/review",
                             json={"outcome": outcome, "rationale": "Synthetic reviewer response"})
        assert review.status_code == 201
        as_user(INV)
        if outcome == "returned":
            assert client.patch(route, json=close).status_code == 409
    as_user(SUPER)
    assert client.patch(route, json={**close, "reviewer_email": ""}).status_code == 409
    as_user(INV)
    assert client.patch(route, json=close).json()["status"] == "closed"


def test_a_share_above_all_that_was_sent_is_not_given_as_a_percentage():
    from app.case_report import _share
    assert [_share(p) for p in (None, 62.5, 100)] == ["", " (62.5%)", " (100%)"]
    assert "other money" in _share(60320.7) and "%" not in _share(60320.7)
