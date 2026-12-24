"""Sourced community label packs preserve provenance and evidence limits."""
import json

from app.db import connect
from app.intel.labels import PACK_DIR, labels_for, load_official_packs


POOL_ADDRESS = "122pN8zvqTxJaA8fRY1PDBu4QYodqE5m2X"
UPSTREAM_COMMIT = "c4fb3c1b7f04640fc26b0096cb4b6e983500877e"


def test_bitcoin_pool_pack_is_pinned_licensed_and_cautious():
    pack = json.loads((PACK_DIR / "bitcoin_mining_pools.json").read_text(encoding="utf-8"))
    assert pack["license"] == "MIT"
    assert (PACK_DIR / "LICENSE_bitcoin_mining_pools.txt").is_file()
    assert pack["source_commit"] == UPSTREAM_COMMIT
    assert len(pack["entries"]) == 221
    assert all(entry["network"] == "bitcoin" for entry in pack["entries"])
    assert all(entry.get("source_url", pack["source_url"]).endswith(f"/{UPSTREAM_COMMIT}/pools.json") for entry in pack["entries"])

    with connect() as db:
        first = load_official_packs(db)
        second = load_official_packs(db)
        assert first["loaded"] >= 221
        assert second["loaded"] == 0
        rows = labels_for(db, "bitcoin", [POOL_ADDRESS]).get(POOL_ADDRESS, [])
    label = next(row for row in rows if row["entity"] == "Binance Pool")
    assert label["classification"] == "COMMUNITY LABEL"
    assert label["confidence"] == "medium"
    assert label["relationship"] == "indirect"
    assert label["source"].startswith("bitcoin-data/mining-pools")
    assert label["source_url"].endswith(f"/{UPSTREAM_COMMIT}/pools.json")
    assert "not proof of ownership" in label["analyst_notes"]


def test_a_renamed_pack_entry_updates_the_existing_label_instead_of_adding_one():
    pack = json.loads((PACK_DIR / "bitcoin_mining_pools.json").read_text(encoding="utf-8"))
    entry = next(e for e in pack["entries"] if e.get("previous_label"))
    with connect() as db:
        load_official_packs(db)
        db.execute("UPDATE address_labels SET label=?, entity='BTC.com' WHERE address=? AND label=?",
                   (entry["previous_label"], entry["address"], entry["label"]))
        assert load_official_packs(db)["loaded"] == 0
        rows = labels_for(db, "bitcoin", [entry["address"]])[entry["address"]]
        assert load_official_packs(db)["loaded"] == 0
    assert [(r["label"], r["entity"]) for r in rows if r["origin"].endswith("payout-addresses")] == [(entry["label"], "CloverPool")]
