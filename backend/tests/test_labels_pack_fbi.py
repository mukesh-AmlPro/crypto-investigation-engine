import json
from pathlib import Path

from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for, load_official_packs
from app.intel.risk import HIGH_RISK_CATEGORIES

PACK = Path(__file__).resolve().parents[1] / "app" / "intel" / "label_packs" / "official_fbi_bybit_2025.json"


def test_fbi_pack_is_valid_and_sourced():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    assert len(pack["entries"]) == 51 and len({e["address"].lower() for e in pack["entries"]}) == 51
    assert "not a sanctions designation" in pack["analyst_notes"]
    for e in pack["entries"]:
        get_adapter("ethereum", include_disabled=True).validate(e["address"])
        assert e["category"] == "hack" and e["source_url"] == "https://www.ic3.gov/PSA/2025/PSA250226"


def test_fbi_address_is_a_confirmed_hack_label():
    from app.auth import initialize_auth_store
    initialize_auth_store()
    with connect() as db:
        load_official_packs(db)
        got = labels_for(db, "ethereum", ["0x51E9d833Ecae4E8D9D8Be17300AEE6D3398C135D"], "default")
    [label] = [l for ls in got.values() for l in ls if l.get("category") == "hack"]
    assert label["classification"] == "OFFICIALLY CONFIRMED" and HIGH_RISK_CATEGORIES["hack"] >= 80
