import sqlite3

from app.public_site import ensure_schema
from app.intel.incidents import (
    _evidence_urls,
    accepted_for_address,
    accepted_for_addresses,
    accepted_for_tx_hash,
)


def _db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    ensure_schema(db)
    return db


def _insert(db, report_id, status, address, tx_hash):
    db.execute(
        """INSERT INTO public_scam_reports
           (id,network,address,tx_hash,scam_type,description,evidence_urls,amount_lost,contact,client_hash,status,created_at,reviewed_by,reviewed_at,review_note,label_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (report_id, "ethereum", address, tx_hash, "phishing / wallet drainer",
         "Reporter narrative must not be exposed by the incident library.",
         "https://example.org/report\njavascript:alert(1)\nhttps://example.org/tx",
         "1000", "private@example.org", "hashed-client", status, "2026-12-05T00:00:00Z",
         "reviewer@example.org" if status != "unverified" else None,
         "2026-12-05T01:00:00Z" if status != "unverified" else None,
         "private review note", "label-1" if status == "accepted" else None),
    )
    db.commit()


def test_incident_library_returns_only_accepted_reports_and_excludes_private_fields():
    db = _db()
    address = "0x" + "11" * 20
    tx_hash = "0x" + "ab" * 32
    _insert(db, "accepted-1", "accepted", address, tx_hash)
    _insert(db, "pending-1", "unverified", address, "0x" + "cd" * 32)
    _insert(db, "rejected-1", "rejected", address, "0x" + "ef" * 32)

    rows = accepted_for_address(db, "ethereum", address)

    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == "accepted-1"
    assert row["status"] == "accepted"
    assert row["source_type"] == "analyst_reviewed_community_report"
    assert "description" not in row and "contact" not in row and "amount_lost" not in row
    assert "reviewed_by" not in row and "review_note" not in row
    assert row["evidence_urls"] == ["https://example.org/report", "https://example.org/tx"]
    db.close()


def test_incident_library_supports_exact_transaction_and_batched_counterparty_lookups():
    db = _db()
    a1, a2 = "0x" + "11" * 20, "0x" + "22" * 20
    tx1, tx2 = "0x" + "ab" * 32, "0x" + "cd" * 32
    _insert(db, "r1", "accepted", a1, tx1)
    _insert(db, "r2", "accepted", a2, tx2)

    by_tx = accepted_for_tx_hash(db, "ethereum", tx1)
    by_addresses = accepted_for_addresses(db, "ethereum", [a1, a2, a1])

    assert [row["id"] for row in by_tx] == ["r1"]
    assert {row["id"] for row in by_addresses} == {"r1", "r2"}
    assert all(row["match_type"] == "address" for row in by_addresses)
    db.close()


def test_evidence_url_parser_rejects_non_http_schemes_and_malformed_values():
    assert _evidence_urls("https://example.org/a, javascript:alert(1)\nftp://example.org/x\nhttps://example.org/b") == [
        "https://example.org/a", "https://example.org/b"
    ]


# --- route tests (TEST DATA; shared test database) -------------------------------------------------
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.main import app

ANALYST = {"id": "inc-analyst", "email": "inc@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
ADDR = "0x" + "77" * 20
TX = "0x" + "99" * 32


@pytest.fixture()
def client():
    with connect() as db:
        ensure_schema(db)
        db.execute("DELETE FROM public_scam_reports WHERE id LIKE 'route-%'")
        for rid, status, tx, kind in (("route-acc", "accepted", TX, "investment fraud"), ("route-unv", "unverified", "", "investment fraud"),
                                      ("route-rej", "rejected", "", "investment fraud"), ("route-other", "accepted", "", "romance scam")):
            _insert(db, rid, status, ADDR, tx)
            db.execute("UPDATE public_scam_reports SET scam_type=? WHERE id=?", (kind, rid))
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: ANALYST
    try:
        yield TestClient(app)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


def test_search_route_filters_accepted_only_and_hides_private_fields(client):
    r = client.get("/api/v1/intel/incidents", params={"network": "ethereum", "address": ADDR.upper().replace("0X", "0x")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert {i["id"] for i in body["items"]} == {"route-acc", "route-other"} and body["only_accepted_reports"] is True
    text = r.text
    for private in ("private@example.org", "Reporter narrative", "private review note", "reviewer@example.org", "1000", "javascript"):
        assert private not in text
    typed = client.get("/api/v1/intel/incidents", params={"scam_type": "romance scam"}).json()
    assert [i["id"] for i in typed["items"] if i["id"].startswith("route-")] == ["route-other"]
    by_tx = client.get("/api/v1/intel/incidents", params={"network": "ethereum", "tx_hash": TX.upper().replace("0X", "0x")}).json()
    assert [i["id"] for i in by_tx["items"]] == ["route-acc"]
    page = client.get("/api/v1/intel/incidents", params={"network": "ethereum", "address": ADDR, "limit": 1, "offset": 1}).json()
    assert page["total"] == 2 and len(page["items"]) == 1


@pytest.mark.parametrize("params", [{}, {"network": "notachain"}, {"address": ADDR}, {"network": "ethereum", "address": "0x123456789z"},
                                    {"network": "ethereum", "limit": 500}])
def test_search_route_rejects_unbounded_or_invalid_queries(client, params):
    assert client.get("/api/v1/intel/incidents", params=params).status_code == 422


def test_search_route_requires_authentication():
    previous = app.dependency_overrides.pop(get_current_user, None)
    try:
        assert TestClient(app).get("/api/v1/intel/incidents", params={"network": "ethereum"}).status_code == 401
    finally:
        if previous is not None:
            app.dependency_overrides[get_current_user] = previous
