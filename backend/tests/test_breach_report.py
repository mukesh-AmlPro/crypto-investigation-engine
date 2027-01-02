"""S8.9.02 risk policy breach report. All addresses, screenings and alerts are TEST FIXTURE data."""
import csv
import io
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import policy_templates
from app.auth import get_current_user
from app.db import connect
from app.intel import breach_report, customers, kyt_report, monitoring, risk_history, risk_rules, screening_queue
from app.main import app
from tests.test_customer_risk import BTC, ETH, ETH2, ago, saved, transfer
from tests.test_screening_queue import become

client = TestClient(app)
URL = "/api/v1/breach-report"


@pytest.fixture(autouse=True)
def people():
    previous = app.dependency_overrides.get(get_current_user)
    for name, tenant, role in (("approver-b", "default", "investigator"), ("colleague-c", "default", "investigator"), ("boss", "default", "super_admin"),
                               ("other-tenant", "tenant-2", "super_admin"), ("analyst-a", "default", "investigator")):
        become(name, tenant, role)
    with connect() as db:
        for module in (monitoring, policy_templates, customers, screening_queue, risk_history):
            module.ensure_schema(db)
        risk_rules.ensure_history_schema(db)
    yield
    if previous is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous


def period(days=10, **extra):
    today = datetime.now(timezone.utc).date()
    return {"from": (today - timedelta(days=days)).isoformat(), "to": today.isoformat(), **extra}


def report(**kw):
    r = client.get(URL, params=period(**kw))
    assert r.status_code == 200, r.text
    return r.json()


def policy(score=60, days=30, categories=("mixer",)):
    with connect() as db:
        db.execute("INSERT INTO workspace_policies (tenant_id,policy,saved_by,saved_at) VALUES ('default',?,'boss@example.test',?)",
                   (json.dumps({"jurisdiction": "generic", "review_score": score, "always_review": list(categories)}), ago(days)))
        return db.execute("SELECT MAX(id) FROM workspace_policies").fetchone()[0]


def findings(sid, *items):
    with connect() as db:
        db.execute("DROP TRIGGER screening_results_no_update")
        db.execute("UPDATE screening_results SET findings_json=? WHERE id=?", (json.dumps(items), sid))
        screening_queue.ensure_schema(db)


def alert(aid, kind="large_transaction", owner="analyst-a", tenant="default", status="open", **details):
    with connect() as db:
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,status,created_at,updated_at)
                      VALUES (?,?,?,'w','bitcoin',?,?,'medium','T',?,?,?,?,?)""", (aid, tenant, owner, BTC, kind, json.dumps(details), "tx-" + aid, status, ago(1), ago(0)))


def decide(sid, decision, **kw):
    if decision == "accept_risk":
        kw.setdefault("valid_until", (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat())
    r = client.post("/api/v1/intel/screen/decisions", json={"kind": "address", "screening_id": sid, "decision": decision, "rationale": "Checked", **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_an_empty_period_is_not_called_clean_and_no_breach_names_what_was_looked_at():
    empty = report()
    assert empty["total"] == 0 and empty["statement"].startswith("There was nothing to test")
    policy()
    saved("bitcoin", BTC, "No Direct Match Found")
    saved("ethereum", ETH, "Insufficient Data", complete=False)
    d = report()
    assert d["total"] == 0 and d["statement"].startswith("No breach found in what was looked at: 2 address screenings you ran;") and "not clearance" in d["statement"]
    assert any("did not read the address's transactions" in m for m in d["missing"])
    assert saved("bitcoin", BTC, "No Direct Match Found", days=20) and report()["looked_at"][0]["count"] == 2


def test_a_rule_match_is_saved_with_its_version_and_shown_with_its_evidence():
    with connect() as db:
        for version, change in ((1, "added"), (2, "updated")):
            db.execute("INSERT INTO risk_rule_versions VALUES ('r1','default',?,?,?,'boss',?)", (version, change, json.dumps({"name": "Mixer: in"}), ago(5 - version)))
    hit = {"rule_id": "r1", "rule": "Mixer: in", "severity": "high", "counterparty": ETH2, "direction": "received from", "amount": "5", "asset": "ETH", "categories": ["mixer"], "transactions": ["0xabc"]}
    result = {"network": "ethereum", "address": ETH, "status": "Suspicious / Under Review", "reasons": ["Matched"], "data_gaps": [], "rule_hits": [hit],
              "sanctions": {}, "freshness": {"transactions_retrieved_at": ago()}}
    user = {"id": "analyst-a", "email": "analyst-a@example.test", "tenant_id": "default"}
    assert screening_queue.record([result], user, "test") == 1
    b = report()["breaches"][0]
    assert (b["kind"], b["rule"], b["rule_version"], b["open_reason"]) == ("screening_rule", "Mixer: in", 2, "no decision recorded")
    assert b["evidence"] == [f"received from {ETH2}: 5 ETH (mixer); transactions 0xabc"]


def test_older_matches_use_the_rule_history_and_unknown_versions_are_named():
    with connect() as db:
        db.execute("INSERT INTO risk_rule_versions VALUES ('r1','default',1,'added',?,'boss',?)", (json.dumps({"name": "Mixer"}), ago(5)))
        db.execute("INSERT INTO risk_rule_versions VALUES ('r1','default',2,'updated',?,'boss',?)", (json.dumps({"name": "Mixer"}), ago(1)))
    findings(saved("ethereum", ETH, "Suspicious / Under Review", days=3), f"rule:Mixer:{ETH2}", f"rule:Gone:{ETH2}", f"blacklist_interactions:{ETH2}")
    d = report()
    by = {b["rule"]: b for b in d["breaches"]}
    assert by["Mixer"]["rule_version"] == 1 and by["Mixer"]["version_note"] == "worked out from the rule's history"
    assert by["Gone"]["rule_version"] is None and by["Organisation blacklist"]["kind"] == "blacklist"
    assert any("1 older rule match(es) do not say which version" in m for m in d["missing"])


def test_the_review_policy_in_force_at_the_time_is_used():
    before = saved("bitcoin", BTC, "Suspicious / Under Review", days=9)
    findings(before, "label:mixer:M:x:y")
    first = policy(score=60, days=8)
    findings(saved("ethereum", ETH, "Verified Illicit Attribution", days=6), "label:mixer:M:x:y")
    second = policy(score=90, days=4, categories=())
    findings(saved("ethereum", ETH2, "Verified Illicit Attribution", days=2), "label:mixer:M:x:y")
    d = report()
    assert [(b["address"], b["rule_version"]) for b in d["breaches"]] == [(ETH, first)] and second > first
    assert any("1 record(s) were made while no review policy was saved" in m for m in d["missing"])


def test_risk_scores_are_listed_only_for_wallets_the_person_works_with():
    version = policy(score=60)
    for address, score in ((ETH, 80.0), (ETH2, 90.0), (BTC, None)):
        risk_history.record_assessment("ethereum", address, "default", {"score": score, "band": "High", "methodology_version": "m1"})
    saved("ethereum", ETH, "No Direct Match Found")
    d = report()
    assert [(b["address"], b["rule_version"]) for b in d["breaches"]] == [(ETH, version)] and "80" in d["breaches"][0]["evidence"][0]
    become("boss", role="super_admin")
    assert {b["address"] for b in report()["breaches"]} == {ETH, ETH2}


def test_transfer_screenings_count_only_under_a_saved_policy():
    transfer("withdrawal", "bitcoin", BTC, "High-Risk Exposure", True)      # saved with no policy version
    transfer("withdrawal", "bitcoin", BTC, "Insufficient Data", True)
    tid = transfer("deposit", "bitcoin", BTC, "High-Risk Exposure", True)
    with connect() as db:
        db.execute("DROP TRIGGER transfer_screenings_no_update")
        db.execute("UPDATE transfer_screenings SET policy_version=7 WHERE id=?", (tid,))
    d = report()
    assert [(b["rule_version"], b["record"]) for b in d["breaches"]] == [(7, f"deposit screening {tid}")]
    assert sum("unfinished" in m or "no review policy" in m for m in d["missing"]) == 2


def test_customer_policy_findings_and_overdue_rescreening():
    cid = client.post("/api/v1/customers", json={"name": "Acme"}).json()["id"]
    for net, address in (("bitcoin", BTC), ("ethereum", ETH), ("ethereum", ETH2)):
        assert client.post(f"/api/v1/customers/{cid}/addresses", json={"network": net, "address": address}).status_code == 201
    with connect() as db:
        from app.intel import customer_policy
        customer_policy.ensure_schema(db)
        db.execute("INSERT INTO customer_risk_policies VALUES ('p',?,'default',1,5,'High-Risk Exposure','review','r','x',?)", (cid, ago(20)))
    saved("bitcoin", BTC, "High-Risk Exposure", days=1)
    saved("ethereum", ETH, "No Direct Match Found", days=9)
    d = report()
    got = {b["kind"]: b for b in d["breaches"]}
    assert set(got) == {"customer_policy", "customer_rescreen"} and d["total"] == 2
    assert got["customer_policy"]["rule_version"] == 1 and any("asks for: hold" in e for e in got["customer_policy"]["evidence"])
    assert got["customer_rescreen"]["address"] == ETH and got["customer_rescreen"]["open"]
    assert any(m.startswith("1 customer address(es) have no screening") for m in d["missing"])
    saved("ethereum", ETH, "No Direct Match Found")
    assert [b["kind"] for b in report()["breaches"]] == ["customer_policy"]


def test_wallet_limits_and_rules_with_decisions():
    alert("a", amount="10", asset="BTC", direction="in", threshold="5", limit={"source": "customer", "customer": "Acme", "customer_id": "CUS-1", "version": 3})
    alert("b", kind="custom_rule", rules=[{"name": "Big out", "matched": ["amount at least 5"]}])
    alert("c", threshold="1")
    alert("d", status="resolved", threshold="1", muted={"reason": "payroll", "created_by": "analyst-a@example.test", "muted_until": "x"})
    client.patch("/api/v1/monitoring/alerts/b", json={"status": "acknowledged"})
    assert client.patch("/api/v1/monitoring/alerts/c", json={"status": "resolved"}).status_code == 422          # M03-09: an outcome with a reason comes first
    client.patch("/api/v1/monitoring/alerts/c", json={"status": "resolved", "outcome": "false_positive", "reason": "own wallet of the customer"})
    by = {b["record"]: b for b in report()["breaches"]}
    a, b, c, d = (by[f"alert {x}"] for x in "abcd")
    assert (a["rule"], a["rule_version"], a["open_reason"]) == ("Monitoring limit of customer Acme", 3, "no decision recorded") and "Limit: 5" in a["evidence"]
    assert b["rule"] == "Big out" and b["open"] and b["decision"]["by"] == "analyst-a@example.test" and b["open_reason"] == "alert acknowledged"
    assert not c["open"] and c["decision"]["decision"] == "False positive" and d["decision"]["decision"] == "Closed by a mute" and d["decision"]["reason"] == "payroll"
    client.put("/api/v1/monitoring/alerts/a/outcome", json={"outcome": "confirmed"})
    a = next(x for x in report()["breaches"] if x["record"] == "alert a")
    assert a["decision"]["decision"] == "Confirmed" and a["open"]


def test_screening_decisions_close_a_breach_only_when_nothing_is_waiting():
    policy()
    sid = saved("bitcoin", BTC, "Verified Illicit Attribution")
    findings(sid, "label:mixer:M:x:y")
    state = lambda: (lambda b: (b["open"], b["open_reason"], b["decision"] and b["decision"]["decision"]))(report()["breaches"][0])  # noqa: E731
    assert state() == (True, "no decision recorded", None)
    decide(sid, "hold")
    assert state()[:2] == (True, "on hold")
    did = decide(sid, "accept_risk", approver_email="approver-b@example.test")
    assert state()[:2] == (True, "waiting for approval by approver-b@example.test")
    become("approver-b")
    assert client.post(f"/api/v1/intel/screen/decisions/{did}/approval", json={"outcome": "approved", "comment": "ok"}).status_code == 201
    become("analyst-a")
    assert state()[0] is False and "approved by approver-b@example.test" in state()[2]


def test_other_people_and_organisations_get_nothing():
    policy()
    findings(saved("bitcoin", BTC, "Verified Illicit Attribution"), "label:mixer:M:x:y")
    alert("a", threshold="1")
    assert report()["total"] == 2
    become("colleague-c")
    assert report()["total"] == 0 and BTC not in json.dumps(report())
    become("boss", role="super_admin")          # owner decision 2026-12-25: a Super Admin sees the organisation's screenings, and whose they are
    d = report()
    assert d["total"] == 2 and d["scope"] == "organisation" and "by everyone in the organisation" in d["statement"]
    ran = next(b for b in d["breaches"] if b["record"].startswith("address screening"))
    assert ran["evidence"][0].startswith("Screened by analyst-a")
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='screening.breach_report_viewed'").fetchone()[0] == 1
    become("other-tenant", "tenant-2", "super_admin")
    d = report()
    assert d["total"] == 0 and all(x["count"] == 0 for x in d["looked_at"])
    app.dependency_overrides.clear()
    assert client.get(URL, params=period()).status_code == 401 and client.get(URL + "/export", params=period()).status_code == 401


def test_files_match_the_screen_carry_a_hash_and_are_audited():
    policy()
    findings(saved("bitcoin", BTC, "Verified Illicit Attribution"), "label:mixer:M:x:y")
    alert("a", kind="custom_rule", rules=[{"name": "=cmd()", "matched": ["<b>x"]}], counterparty="p" * 900)
    files = {f: client.get(URL + "/export", params=period(format=f)) for f in ("json", "csv", "pdf")}
    assert all(r.status_code == 200 and r.headers["cache-control"] == "no-store" for r in files.values())
    d = files["json"].json()
    assert d["total"] == 2 and d["content_sha256"] == kyt_report.digest(d) and d["breaches"] == report()["breaches"]
    rows = list(csv.reader(io.StringIO(files["csv"].text)))
    assert ["breach", "1.rule", "'=cmd()"] in rows or ["breach", "2.rule", "'=cmd()"] in rows
    assert files["pdf"].content.startswith(b"%PDF")
    with connect() as db:
        logged = [json.loads(r[0]) for r in db.execute("SELECT details_json FROM audit_log WHERE action='screening.breach_report_exported' ORDER BY seq")]
    assert [x["format"] for x in logged] == ["json", "csv", "pdf"] and logged[0]["file_sha256"] == files["json"].headers["x-content-sha256"]


def test_downloads_need_the_plan_and_an_audit_record(monkeypatch):
    monkeypatch.setattr(breach_report.audit, "record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("audit down")))
    assert TestClient(app, raise_server_exceptions=False).get(URL + "/export", params=period()).status_code == 500
    monkeypatch.delenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS")
    assert client.get(URL + "/export", params=period()).status_code == 402
    assert client.get(URL, params=period()).status_code == 200


def test_a_read_limit_is_reported(monkeypatch):
    monkeypatch.setattr(breach_report, "MAX_RECORDS", 1)
    saved("bitcoin", BTC, "No Direct Match Found")
    saved("ethereum", ETH, "No Direct Match Found")
    assert any("only the newest 1 were read" in m for m in report()["missing"])


@pytest.mark.parametrize("params", [{"from": "2026-02-01", "to": "2026-01-01"}, {"from": "2024-01-01", "to": "2026-01-01"}, {"from": "x", "to": "2026-01-01"}, {},
                                    {"from": "9999-12-31", "to": "9999-12-31"}])
def test_unusable_periods_are_refused(params):
    assert client.get(URL, params=params).status_code == 422
