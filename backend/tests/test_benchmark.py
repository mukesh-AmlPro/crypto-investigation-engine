"""S13.8 benchmark: reproducible synthetic fixtures with known answers; every detector must score perfectly on them."""
from app import benchmark


def test_benchmark_is_reproducible_and_perfect_on_fixtures():
    a, b = benchmark.run(), benchmark.run()
    assert a["fixture_sha256"] == b["fixture_sha256"]
    for name, r in a["results"].items():
        assert r["false_positive"] == 0 and r["false_negative"] == 0, (name, r)
        assert r["precision"] == 1.0 and r["recall"] == 1.0


def test_tricks_are_caught_no_less_often_than_published():
    """S13.8.04: a change may not lower a published figure. After a real improvement, write docs/benchmarks/latest.json again."""
    import json
    from pathlib import Path
    published = json.loads((Path(__file__).resolve().parents[2] / "docs/benchmarks/latest.json").read_text())
    now = benchmark.run()
    assert now["fixture_sha256"] == published["fixture_sha256"] and now["results"] == published["results"]
    assert now["adversarial"] == published["adversarial"]
    assert all(not r.get("real_address_accused") for r in now["adversarial"].values())
    assert any(r["caught"] < r["tries"] for r in now["adversarial"].values())  # known gaps stay on the list


def test_figures_shown_on_the_wallet_page_are_the_measured_ones():
    import json
    from pathlib import Path
    from app.intel.behaviour import ORDINARY, analyse, ordinary
    docs = Path(__file__).resolve().parents[2] / "docs/benchmarks"
    for network, name in (("bitcoin", "behaviour.json"), ("tron", "behaviour_tron.json")):
        measured = json.loads((docs / name).read_text())
        assert ORDINARY[network] == {rule: v["ordinary_percent"] for rule, v in measured["rules"].items()}
        assert set(ORDINARY[network]) == {i["id"] for i in analyse([], "a")["indicators"]}
        group = measured["groups"]["ordinary"]
        assert group["wallets"] == 100 == len(group["details"]) and f"{100 - group['none_fired']} showed at least one" in ordinary(network)[1]
        assert "Only Bitcoin" not in ordinary(network)[1]
    assert ordinary("ethereum")[0] == ORDINARY["bitcoin"] and "Only Bitcoin and TRON were measured" in ordinary("ethereum")[1]


def test_history_warning_count_names_payments_to_an_imitator_with_the_address_it_imitates():
    """S13.8.02: the history warnings measurement (scripts/flag_benchmark.py) on invented rows."""
    from app.intel.poisoning import annotate
    from scripts.flag_benchmark import summarise
    me, real = "0x" + "1" * 40, "0xabcd" + "2" * 32 + "ef01"
    fake = "0xabcd" + "3" * 32 + "ef01"
    items = [{"tx_hash": "a", "direction": "out", "to_address": real, "amount": "100", "asset": "USDT", "kind": "token", "timestamp": "2026-01-01T00:00:00Z"},
             {"tx_hash": "b", "direction": "in", "from_address": fake, "amount": "0", "asset": "USDT", "kind": "token", "timestamp": "2026-01-02T00:00:00Z"},
             {"tx_hash": "c", "direction": "out", "to_address": fake, "amount": "0", "asset": "USDT", "kind": "token", "timestamp": "2026-01-03T00:00:00Z"},
             {"tx_hash": "d", "direction": "out", "to_address": fake, "amount": "250", "asset": "USDT", "kind": "token", "timestamp": "2026-01-04T00:00:00Z"}]
    annotate(me, items)
    s = summarise(me, items)
    assert s["rows"] == 4 and s["flags"]["zero_value"] == 2 and s["flags"]["lookalike_address"] == 3
    assert [(p["tx_hash"], p["to"], p["looks_like"]) for p in s["value_to_lookalike"]] == [("d", fake, [real])]  # the empty payment c is not counted
    clean = [{"tx_hash": "e", "direction": "out", "to_address": real, "amount": "5", "asset": "USDT", "kind": "token"}]
    annotate(me, clean)
    assert summarise(me, clean) == {"rows": 1, "flags": {}, "value_to_lookalike": []}


def test_published_history_warning_shares_follow_from_the_wallets_listed():
    import json
    from pathlib import Path
    from app.intel.poisoning import FLAGS
    from scripts.flag_benchmark import shares
    docs = Path(__file__).resolve().parents[2] / "docs/benchmarks"
    for name in ("flags.json", "flags_tron.json"):
        measured = json.loads((docs / name).read_text())
        groups = measured["groups"]
        for g in groups.values():
            assert g["wallets"] == len(g["details"]) > 0 and g["none_flagged"] == sum(not d["flags"] for d in g["details"])
            for flag in FLAGS:
                assert g["wallets_with"].get(flag, 0) == sum(flag in d["flags"] for d in g["details"])
            assert g["wallets_with"].get("value_to_lookalike", 0) == sum(bool(d["value_to_lookalike"]) for d in g["details"])
        assert measured["percent_of_wallets"] == shares(groups)


def test_warning_benchmark_keeps_base58_twins_and_excludes_non_payments():
    from scripts.flag_benchmark import summarise
    real, other = ("TAbC" + c * 26 + "xYzQ" for c in ("D", "d"))
    paid = {"direction": "out", "to_address": other, "flags": ["lookalike_address"], "amount": "1", "tx_hash": "ok"}
    rows = [{"direction": "out", "to_address": real, "amount": "10"}, paid,
            dict(paid, status="pending"), dict(paid, status="error"), dict(paid, amount="NaN"),
            dict(paid, amount="-1"), dict(paid, flags=["lookalike_address", "lookalike_token"])]
    report = summarise("sender", rows)
    assert report["flags"]["lookalike_address"] == 6
    assert [(p["to"], p["looks_like"]) for p in report["value_to_lookalike"]] == [(other, [real])]
