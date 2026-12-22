"""EVM addresses have one form in every transfer. Addresses and hashes are TEST FIXTURES."""
import asyncio
import json

import pytest

from app.chains.base import now_iso, one_form, one_form_text, transfer
from app.db import connect
from app.intel import monitoring as m
from app.intel import profile
from test_pending_checks import watch

WALLET, PEER, TOKEN = "0x" + "aB" * 20, "0x" + "Cd" * 20, "0x" + "eF" * 20
TX = "0x" + "1a" * 32


def test_transfer_uses_one_form_for_wallets_and_tokens():
    t = transfer("ethereum", TX, from_address=PEER, to_address=WALLET, contract=TOKEN, amount="1", asset="T", kind="token", address=WALLET.lower())
    assert (t["from_address"], t["to_address"], t["contract"], t["direction"]) == (PEER.lower(), WALLET.lower(), TOKEN.lower(), "in")
    assert t["tx_hash"] == TX


@pytest.mark.parametrize("value", [None, "coinbase", "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t", "149w62rY42aZBox8fGcmqNsXUzSStKeq8C",
                                   "0x" + "Ab" * 32, "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"])
def test_case_sensitive_formats_are_untouched(value):
    assert one_form(value) == value
    if value:
        assert one_form_text(f"{value}|x") == f"{value}|x"


def test_stored_text_is_converted_only_inside_whole_addresses():
    assert one_form_text(json.dumps([TX, PEER, "ETH"])) == json.dumps([TX, PEER.lower(), "ETH"])


def test_one_counterparty_from_two_sources_is_counted_once():
    rows = [transfer("ethereum", f"0x{i}", from_address=a, to_address=WALLET, amount="1", asset="ETH", address=WALLET,
                     timestamp=f"2026-01-0{i}T00:00:00+00:00") for i, a in ((1, PEER), (2, PEER.lower()))]
    cps = profile.summarise(rows, WALLET.lower())["counterparties"]
    assert [(c["address"], c["in_count"]) for c in cps] == [(PEER.lower(), 2)]


@pytest.mark.parametrize("legacy", [True, False])
def test_records_saved_in_checksum_form_do_not_replay_alerts(monkeypatch, legacy):
    wid = watch("ethereum", WALLET.lower(), pending=0)
    item = transfer("ethereum", TX, from_address=PEER, to_address=WALLET, amount="5", asset="ETH", address=WALLET, timestamp=now_iso(),
                    status="success", source="FIXTURE")

    class Chain:
        family = "EVM"

        async def history(self, address, limit=50, cursor=None):
            return {"items": [item]}

        async def status(self):
            return {"latest_block": 1}
    monkeypatch.setattr(m, "get_adapter", lambda _n: Chain())
    old_key = f"{TX}|{PEER}|{WALLET}|ETH" if legacy else json.dumps([TX, PEER, WALLET, "ETH", "native", None], separators=(",", ":"))
    with connect() as db:
        db.execute("DELETE FROM monitor_alerts WHERE watch_id=?", (wid,))
        db.execute("INSERT INTO monitor_seen VALUES (?,?)", (wid, old_key))
        db.execute("INSERT INTO monitor_counterparties VALUES (?,?)", (wid, PEER))
    asyncio.run(m.check_watch(wid))
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM monitor_alerts WHERE watch_id=?", (wid,)).fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM monitor_seen WHERE watch_id=?", (wid,)).fetchone()[0] == 1
        db.execute("DELETE FROM watchlist WHERE id=?", (wid,))
