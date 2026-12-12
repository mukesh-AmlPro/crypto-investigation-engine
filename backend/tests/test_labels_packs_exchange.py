"""S7.7: exchange wallets from the exchange's own proof-of-reserves list are labelled, sourced and not risky."""
import json
from pathlib import Path

from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for, load_official_packs
from app.intel.risk import HIGH_RISK_CATEGORIES

import pytest

PACKS = Path(__file__).resolve().parents[1] / "app" / "intel" / "label_packs"


@pytest.mark.parametrize("name,url", [("exchange_por_binance.json", "https://www.binance.com/"),
                                      ("exchange_por_bitfinex.json", "https://github.com/bitfinexcom/pub/blob/")])
def test_pack_addresses_are_valid_and_sourced(name, url):
    pack = json.loads((PACKS / name).read_text(encoding="utf-8"))
    assert "rotate" in pack["analyst_notes"] and len(pack["entries"]) >= 30
    for e in pack["entries"]:
        get_adapter(e["network"], include_disabled=True).validate(e["address"])
        assert e["category"] == "exchange" and e["source_url"].startswith(url)


def test_binance_hot_wallet_is_labelled_exchange_without_risk():
    from app.auth import initialize_auth_store
    initialize_auth_store()
    with connect() as db:
        load_official_packs(db)
        got = labels_for(db, "ethereum", ["0x28C6c06298d514Db089934071355E5743bf21d60"], "default")
        bfx = labels_for(db, "ethereum", ["0x742d35Cc6634C0532925a3b844Bc454e4438f44e"], "default")
    assert any("Bitfinex cold wallet" in l["label"] for ls in bfx.values() for l in ls)
    [label] = [l for ls in got.values() for l in ls if l.get("category") == "exchange"]
    assert label["classification"] == "OFFICIALLY CONFIRMED" and "Binance" in label["label"]
    assert "exchange" not in HIGH_RISK_CATEGORIES
