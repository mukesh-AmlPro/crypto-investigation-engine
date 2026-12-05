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
