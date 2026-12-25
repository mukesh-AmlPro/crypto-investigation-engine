"""S11.9.04: monthly statement from records only. TEST FIXTURE records."""
from datetime import datetime, timezone

from app import activity_statement, audit
from app.db import connect
from app.entitlements import ensure_schema as usage_schema
from app.intel import monitoring
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, be

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)
URL = "/api/v1/admin/monthly-statement"


def statement(month, tenant="default"):
    with connect() as db:
        return activity_statement.build(db, tenant, month, NOW)


def lines(d):
    return {i["name"]: i["count"] for i in d["lines"]}


def test_counts_come_from_the_month_and_the_organisation(client, monkeypatch):  # noqa: F811
    with connect() as db:
        usage_schema(db)
        monitoring.ensure_schema(db)

        def record(at, action, tenant="default", outcome="success", **details):
            monkeypatch.setattr(audit, "utc_now", lambda: at)
            audit.record(db, action, tenant_id=tenant, outcome=outcome, target_id="bitcoin:x", details=details)
        for at in ("2026-10-31T23:59:59+00:00", "2026-11-01T00:00:00+00:00", "2026-11-30T23:59:59+00:00", "2026-12-01T00:00:00+00:00"):
            record(at, "report.generated")
            record(at, "screening.run", counts={"High-Risk Exposure": 1, "Insufficient Data": 2, "No Direct Match Found": 3})
        record("2026-11-05T00:00:00+00:00", "report.generated", tenant="other")
        record("2026-11-05T00:00:00+00:00", "report.generated", outcome="denied")
        record("2026-11-05T00:00:00+00:00", "case.report_generated", format="offline-bundle")
        record("2026-11-05T00:00:00+00:00", "case.report_generated", format="pdf")
        for i, (metric, status, at) in enumerate((("wallet_searches", "consumed", "2026-11-02"), ("wallet_searches", "released", "2026-11-02"), ("transaction_searches", "consumed", "2026-11-02"), ("wallet_searches", "consumed", "2026-12-02"))):
            db.execute("INSERT INTO search_usage (user_id,tenant_id,period,metric,reservation_id,status,created_at) VALUES ('admin-1','default','x',?,?,?,?)", (metric, str(i), status, at))
        for i, (kind, details, resolved) in enumerate((("t", "{}", "2026-11-09"), ("t", '{"muted":{"muted_until":"2027"}}', "2026-11-09"), ("coverage_gap", "{}", "2026-11-09"), ("t", "{}", None))):
            db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,status,created_at,updated_at,resolved_at)
                          VALUES (?,'default','u','w','bitcoin','x',?,'high','t',?,?,?,'2026-11-08','x',?)""", (str(i), kind, details, str(i), "resolved" if resolved else "open", resolved))
        db.execute("INSERT INTO cases (id,title,status,created_at,updated_at,closed_at) VALUES ('c1','t','closed','2026-11-03','x','2026-12-03')")
    n = lines(statement("2026-11"))
    assert n["Case and wallet reports, previews included"] == 2 and n["Offline case bundles"] == 1
    assert (n["Wallet searches"], n["Transaction searches"]) == (1, 1)
    assert n["Results of address and transaction screenings"] == 12 and n["of these, flagged"] == 2 and n["of these, not enough data for a result"] == 4
    assert (n["Cases opened"], n["Cases closed"], n["Alerts raised"], n["Alerts handled"]) == (1, 0, 3, 1)
    assert lines(statement("2026-12"))["Cases closed"] == 1 and statement("2026-12")["unfinished"] and not statement("2026-11")["unfinished"]


def test_a_month_before_the_first_record_is_not_zero(client):  # noqa: F811
    d = statement("2026-01")
    assert d["available"] is False and d["lines"] == [] and d["first_record_at"]
    assert statement("2026-12", "nobody")["available"] is False
    assert activity_statement._next("2026-12") == "2027-01" and activity_statement._next("2026-09") == "2026-10"


def test_access_and_months(client):  # noqa: F811
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    be(OWNER)
    assert client.get(URL, params={"month": month}).status_code == 403
    be(ADMIN)
    r = client.get(URL, params={"month": month})
    assert r.json()["available"] and "@" not in r.text and "money" in r.json()["note"]
    for bad in ("2099-01", "2026-13", "x", ""):
        assert client.get(URL, params={"month": bad}).status_code == 422
    be(OUTSIDER)
    assert client.get(URL, params={"month": month}).json()["available"] is False
