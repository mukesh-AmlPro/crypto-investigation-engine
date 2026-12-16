"""Source and confidence boundaries for the selective FBI Binance incident pack."""
import json
from pathlib import Path

from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for, load_official_packs

PACK = Path(__file__).resolve().parents[1] / "app" / "intel" / "label_packs" / "official_fbi_binance_2026.json"
SOURCE = "https://www.fbi.gov/investigate/cyber/alerts/2026/north-korea-responsible-for-6-billion-binance-attack"


def test_fbi_binance_pack_has_valid_source_reported_eth_addresses():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    assert pack["source_url"] == SOURCE
    assert pack["publication_date"] == "2026-10-31"
    assert pack["last_verified"] == "2026-12-13"
    assert len(pack["entries"]) == 3
    assert len({entry["address"].lower() for entry in pack["entries"]}) == 3
    for entry in pack["entries"]:
        assert entry["network"] == "ethereum"
        assert entry["category"] == "hack"
        assert entry["source_url"] == SOURCE
        assert entry["publication_date"] == "2026-10-31"
        assert entry["last_verified"] == "2026-12-13"
        assert entry["evidence_reference"].startswith("ETH address list item ")
        get_adapter("ethereum", include_disabled=True).validate(entry["address"])


def test_fbi_binance_pack_clearly_limits_attribution_and_coverage():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    notes = pack["analyst_notes"].lower()
    assert pack["classification"] == "OFFICIALLY CONFIRMED"
    assert "source-reported attribution only" in notes
    assert "not an independent attribution" in notes
    assert "not a sanctions designation" in notes
    assert "non-exhaustive" in notes
    assert "absence from this pack does not indicate safety" in notes
    assert all("FBI-reported attribution" in entry["entity"] for entry in pack["entries"])


def test_fbi_binance_pack_load_preserves_source_and_does_not_add_sanctions():
    from app.auth import initialize_auth_store

    initialize_auth_store()
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    address = pack["entries"][0]["address"]
    with connect() as db:
        load_official_packs(db)
        db.execute("UPDATE address_labels SET source_last_verified=NULL WHERE origin=? AND address=?",
                   ("pack:" + pack["pack"], address.lower()))
        load_official_packs(db)  # existing pack records receive a review-logged metadata backfill
        rows = labels_for(db, "ethereum", [address], "default").get(address, [])
        refreshed = db.execute("""SELECT action,details_json FROM label_reviews
            WHERE label_id=? AND action='source_verification_refreshed' ORDER BY id DESC LIMIT 1""",
            (next(row["id"] for row in rows if row["source_url"] == SOURCE),)).fetchone()
    [label] = [row for row in rows if row["source_url"] == SOURCE]
    assert label["classification"] == "OFFICIALLY CONFIRMED"
    assert label["source"] == "FBI Cyber Alert, 31 October 2026"
    assert label["publication_date"] == "2026-10-31"
    assert label["source_last_verified"] == "2026-12-13"
    assert "hack" in label["category"]
    assert "sanction" not in label["classification"].lower()
    assert refreshed and json.loads(refreshed["details_json"])["current"] == "2026-12-13"


def test_legacy_label_schema_is_migrated_for_source_verification_date():
    import sqlite3
    from app.intel.labels import ensure_schema

    db = sqlite3.connect(":memory:")
    try:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE address_labels (
            id TEXT PRIMARY KEY, network TEXT NOT NULL, address TEXT NOT NULL, label TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'other', classification TEXT NOT NULL, source TEXT NOT NULL,
            source_url TEXT NOT NULL DEFAULT '', publication_date TEXT, retrieved_at TEXT NOT NULL,
            evidence_reference TEXT NOT NULL DEFAULT '', confidence TEXT NOT NULL DEFAULT 'low',
            last_reviewed TEXT, created_by TEXT NOT NULL DEFAULT 'system', tenant_id TEXT,
            origin TEXT NOT NULL DEFAULT 'manual', active INTEGER NOT NULL DEFAULT 1
        )""")
        ensure_schema(db)
        columns = {row[1] for row in db.execute("PRAGMA table_info(address_labels)")}
    finally:
        db.close()
    assert "source_last_verified" in columns
