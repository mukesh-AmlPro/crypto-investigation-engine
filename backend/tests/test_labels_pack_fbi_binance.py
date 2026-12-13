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
        rows = labels_for(db, "ethereum", [address], "default").get(address, [])
    [label] = [row for row in rows if row["source_url"] == SOURCE]
    assert label["classification"] == "OFFICIALLY CONFIRMED"
    assert label["source"] == "FBI Cyber Alert, 31 October 2026"
    assert "hack" in label["category"]
    assert "sanction" not in label["classification"].lower()
