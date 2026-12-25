"""S7.18.03 / S13.8.02: the measured theft signals do what their rule text says, and what is published equals the file."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("theft_signals", ROOT / "backend/scripts/theft_signals.py")
ts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ts)
T0 = datetime(2025, 2, 21, tzinfo=timezone.utc)


def row(n, hours, direction, amount, other, asset="ETH", contract=None, flags=None):
    ends = {"from_address": other, "to_address": "0xme"} if direction == "in" else {"from_address": "0xme", "to_address": other}
    return {"tx_hash": f"0x{n}", "timestamp": (T0 + timedelta(hours=hours)).isoformat(), "direction": direction, "amount": str(amount), "asset": asset,
            "contract": contract, "kind": "token" if contract else "native", "flags": flags or [], **ends}


def fired(items, complete=True):
    rows = ts.rows_of(items)
    return {n for n, f in ts.SIGNALS.items() if f(rows, complete)}


def test_split_wallet_fires_and_partial_history_silences_the_rules_that_need_the_beginning():
    items = [row(1, 0, "in", "0.2", "0xgas"), row(2, 2, "in", 900, "0xthief"), *(row(i, 3 + i / 10, "out", 300, f"0xnew{i}") for i in range(3, 6))]
    assert fired(items) == {"one_large_source", "near_equal_parts", "young_and_large", "small_then_large", "quick_exit", "single_use"}
    assert fired(items, complete=False) == {"near_equal_parts", "quick_exit"}


def test_token_batch_that_is_swapped_at_once():
    items = [row(i, i / 100, "in", 50, "0xvictim", f"T{i}", f"0xc{i}") for i in range(3)] + [row(8 + i, 1 + i, "out", 50, "0xdex", f"T{i}", f"0xc{i}") for i in range(2)]
    assert fired(items) == {"many_tokens_swapped"}


def test_ordinary_use_spam_and_look_alike_coins_do_not_fire():
    assert fired([row(1, 0, "in", 1, "0xshop"), row(2, 900, "out", "0.3", "0xfriend"), row(3, 5000, "in", 2, "0xshop")]) == set()
    fake = [row(1, 0, "in", 90000, "0xs", "USDT", "0xfake", ["unlisted_token_contract"]), row(2, 1, "in", 500, "0xs", "ETH", "0xfake2"), row(3, 1, "in", "0.0001", "0xdust")]
    assert ts.rows_of(fake) == []


def test_halves_never_share_a_wallet_and_order_is_by_hash():
    listed = ts.order(["0xB", "0xa", "0xb", "0xC"])
    assert len(listed) == 3 and not set(listed[0::2]) & set(listed[1::2])


def test_a_signal_holds_only_with_enough_wallets_in_every_group(tmp_path):
    theft = [row(1, 0, "in", "0.2", "0xgas"), row(2, 2, "in", 900, "0xthief"), row(3, 3, "out", 900, "0xnew")]
    picked = {"wallets": {g: {"final": [{"address": f"0x{g}{i}", "sent": 1, "pack": "official_fbi_bybit_2025"} for i in range(ts.MIN_WALLETS + 1)]}
                          for g in ("positives", "ordinary", "busy")}}
    (tmp_path / "final").mkdir()
    for g, halves in picked["wallets"].items():
        for wallet in halves["final"][:-1]:
            (tmp_path / "final" / f"{wallet['address']}.json").write_text(json.dumps({"complete": True, "items": theft if g == "positives" else theft[:1]}))
    result = ts.measure(picked, "final", tmp_path)
    assert result["groups"]["busy"]["no_answer"] == 1 and result["signals"]["single_use"]["positives"] == {"fired": 20, "of": 20, "percent": 100.0}
    assert result["signals"]["single_use"]["holds"] and not result["signals"]["near_equal_parts"]["holds"]
    next((tmp_path / "final").glob("0xbusy*")).unlink()
    assert not ts.measure(picked, "final", tmp_path)["signals"]["single_use"]["holds"]


def test_the_published_result_names_what_was_read_and_the_product_shows_no_unproven_signal():
    file = json.loads((ROOT / "docs/benchmarks/theft_signals.json").read_text(encoding="utf-8"))
    halves = file["halves"]
    listed = [w["address"] for g in file["wallets"].values() for h in ts.HALVES for w in g[h]]
    assert len(listed) == len(set(listed)) and halves["design"]["rules_sha256"] == ts.rules_hash()
    text = (ROOT / "docs/benchmarks/README.md").read_text(encoding="utf-8")
    for group, name in (("positives", "Theft and scam wallets"), ("ordinary", "Ordinary wallets"), ("busy", "Busy ordinary wallets")):
        read = [halves[h]["groups"][group]["wallets"] if h in halves else 0 for h in ts.HALVES]
        picked = [len(file["wallets"][group][h]) for h in ts.HALVES]
        assert f"| {name} | {file['available'][group]} | {picked[0]} | {picked[1]} | {read[0]} | {read[1]} |" in text
    if not any(s["holds"] for s in halves.get("final", {}).get("signals", {}).values()):
        pages = [*(ROOT / "frontend").glob("*.js"), *(ROOT / "backend/app").rglob("*.py")]
        assert not any("Pattern seen on known theft wallets" in p.read_text(encoding="utf-8") for p in pages)
