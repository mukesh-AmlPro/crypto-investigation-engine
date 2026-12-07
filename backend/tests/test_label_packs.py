"""Sourced community label packs preserve provenance and evidence limits."""
import json
from pathlib import Path

from app.db import connect
from app.intel.labels import PACK_DIR, labels_for, load_official_packs


POOL_ADDRESS = "122pN8zvqTxJaA8fRY1PDBu4QYodqE5m2X"
UPSTREAM_COMMIT = "0158b59ac47ac1b6f1df2704c98f2576f6d5391d"


def test_bitcoin_pool_pack_is_pinned_licensed_and_cautious():
    pack = json.loads((PACK_DIR / "bitcoin_mining_pools.json").read_text(encoding="utf-8"))
    assert pack["license"] == "MIT"
    assert (PACK_DIR / "LICENSE_bitcoin_mining_pools.txt").is_file()
    assert pack["source_commit"] == UPSTREAM_COMMIT
    assert len(pack["entries"]) == 201
    assert all(entry["network"] == "bitcoin" for entry in pack["entries"])
    assert all(entry["source_url"].endswith(f"/{UPSTREAM_COMMIT}/pools.json") for entry in pack["entries"])

    with connect() as db:
        first = load_official_packs(db)
        second = load_official_packs(db)
        assert first["loaded"] >= 201
        assert second["loaded"] == 0
        rows = labels_for(db, "bitcoin", [POOL_ADDRESS]).get(POOL_ADDRESS, [])
    label = next(row for row in rows if row["entity"] == "Binance Pool")
    assert label["classification"] == "COMMUNITY LABEL"
    assert label["confidence"] == "medium"
    assert label["relationship"] == "indirect"
    assert label["source"].startswith("bitcoin-data/mining-pools")
    assert label["source_url"].endswith(f"/{UPSTREAM_COMMIT}/pools.json")
    assert "not proof of ownership" in label["analyst_notes"]
