"""S7.7: exchange wallets from the exchange's own proof-of-reserves list are labelled, sourced and not risky."""
import json
from pathlib import Path

from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for, load_official_packs
from app.intel.risk import HIGH_RISK_CATEGORIES

PACK = Path(__file__).resolve().parents[1] / "app" / "intel" / "label_packs" / "exchange_por_binance.json"


def test_pack_addresses_are_valid_and_sourced():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    assert "rotate" in pack["analyst_notes"] and len(pack["entries"]) >= 30
    for e in pack["entries"]:
        get_adapter(e["network"], include_disabled=True).validate(e["address"])
        assert e["category"] == "exchange" and e["source_url"].startswith("https://www.binance.com/")


def test_binance_hot_wallet_is_labelled_exchange_without_risk():
    from app.auth import initialize_auth_store
    initialize_auth_store()
    with connect() as db:
        load_official_packs(db)
        got = labels_for(db, "ethereum", ["0x28C6c06298d514Db089934071355E5743bf21d60"], "default")
    [label] = [l for ls in got.values() for l in ls if l.get("category") == "exchange"]
    assert label["classification"] == "OFFICIALLY CONFIRMED" and "Binance" in label["label"]
    assert "exchange" not in HIGH_RISK_CATEGORIES
