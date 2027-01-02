"""S10.14 scam directory: public reports connected by the same wallet, transaction or cited website. SYNTHETIC TEST FIXTURE data only."""
import uuid

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.main import app
from app.public_site import cited_sites, ensure_schema, report_connections

SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def _addr():
    return "0x" + uuid.uuid4().hex + uuid.uuid4().hex[:8]


def _row(rid, address, status="unverified", tx="", urls="", network="ethereum", created="2027-01-01T00:00:00+00:00", label=None):
    return {"id": rid, "network": network, "address": address, "tx_hash": tx, "scam_type": "phishing / wallet drainer", "evidence_urls": urls,
            "status": status, "created_at": created, "label_id": label}


def _insert(db, row, **private):
    db.execute("""INSERT INTO public_scam_reports (id,network,address,tx_hash,scam_type,description,evidence_urls,amount_lost,contact,client_hash,
                  status,created_at,label_id,credit_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (row["id"], row["network"], row["address"], row["tx_hash"], row["scam_type"], private.get("description", "TEST FIXTURE description text"),
                row["evidence_urls"], private.get("amount", ""), private.get("contact", ""), "fixture-hash", row["status"], row["created_at"],
                row["label_id"], private.get("credit", "")))


def test_cited_sites_reads_hosts_only():
    urls = "see https://www.Fake-Exchange.example/login?id=1, and http://user:pw@fake-exchange.example:8443/x). bad http://[::1 https://localhost/ x"
    assert cited_sites(urls) == {"fake-exchange.example"}
    assert cited_sites("") == set() and cited_sites("no links here") == set()


def test_reports_join_by_wallet_transaction_and_site_and_transitively():
    a, b, c = _addr(), _addr(), _addr()
    rows = [_row("R1", a, "accepted", created="2027-01-01T01:00:00+00:00"),
            _row("R2", a.upper().replace("0X", "0x"), created="2027-01-01T02:00:00+00:00", tx="0xABC"),   # same wallet, other letter case
            _row("R3", b, tx="0xabc", created="2027-01-01T03:00:00+00:00"),                             # same transaction as R2
            _row("R4", c, urls="https://drainer.example/a", created="2027-01-01T04:00:00+00:00"),
            _row("R5", _addr(), urls="https://www.drainer.example/b", created="2027-01-01T05:00:00+00:00"),
            _row("R6", _addr(), created="2027-01-01T06:00:00+00:00")]                                     # alone: not shown
    groups = report_connections(rows)
    assert len(groups) == 2
    first = groups[0]
    assert [r["id"] for r in first["reports"]] == ["R1", "R2", "R3"]
    assert first["accepted"] == 1 and first["unverified"] == 2 and first["checked_only"] is False
    assert {(link["kind"], tuple(link["reports"])) for link in first["links"]} == {("wallet", ("R1", "R2")), ("transaction", ("R2", "R3"))}
    site = groups[1]
    assert site["links"] == [{"kind": "website", "network": None, "value": "drainer.example", "reports": ["R4", "R5"]}]
    assert site["first_reported"] < site["last_reported"]


def test_same_address_on_other_network_is_not_a_link():
    a = _addr()
    assert report_connections([_row("R1", a), _row("R2", a, network="polygon")]) == []


def test_fully_checked_group_is_marked():
    a = _addr()
    g = report_connections([_row("R1", a, "accepted", label="lab-1"), _row("R2", a, "accepted")])[0]
    assert g["checked_only"] is True and g["unverified"] == 0 and g["reports"][0]["label_id"] == "lab-1"


def test_endpoint_is_super_admin_only_hides_victim_details_and_refused_reports():
    a, site = _addr(), f"t{uuid.uuid4().hex[:10]}.example"
    tag = uuid.uuid4().hex[:6].upper()
    with connect() as db:
        ensure_schema(db)
        _insert(db, _row(f"RPT-CON-{tag}-1", a, "accepted", urls=f"https://{site}/p"), contact="victim@example.test", amount="5 ETH", credit="Fixture Name",
                description="TEST FIXTURE private story of the victim")
        _insert(db, _row(f"RPT-CON-{tag}-2", a, urls=f"https://{site}/q"), contact="other@example.test")
        _insert(db, _row(f"RPT-CON-{tag}-3", a, "rejected"))
    c = TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)
    assert c.get("/api/v1/admin/scam-reports/connections").status_code == 401
    app.dependency_overrides[get_current_user] = lambda: INV
    assert c.get("/api/v1/admin/scam-reports/connections").status_code == 403
    app.dependency_overrides[get_current_user] = lambda: SUPER
    try:
        d = c.get("/api/v1/admin/scam-reports/connections").json()
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    mine = [g for g in d["groups"] if any(r["id"].startswith(f"RPT-CON-{tag}") for r in g["reports"])]
    assert len(mine) == 1
    g = mine[0]
    assert [r["id"] for r in g["reports"]] == [f"RPT-CON-{tag}-1", f"RPT-CON-{tag}-2"]   # the refused report is left out
    assert {link["kind"] for link in g["links"]} == {"wallet", "website"}
    text = str(g)
    for private in ("victim@example.test", "other@example.test", "5 ETH", "Fixture Name", "private story", "fixture-hash", "evidence_urls"):
        assert private not in text
    assert d["reports_read"] <= d["reports_total"] and d["complete"] is (d["reports_read"] == d["reports_total"])
    assert "connects reports, not people" in d["note"] and "UNVERIFIED" in d["note"]
