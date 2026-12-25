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
    from app.intel.behaviour import ORDINARY, ORDINARY_NOTE, analyse
    measured = json.loads((Path(__file__).resolve().parents[2] / "docs/benchmarks/behaviour.json").read_text())
    assert ORDINARY == {rule: v["ordinary_percent"] for rule, v in measured["rules"].items()}
    assert set(ORDINARY) == {i["id"] for i in analyse([], "a")["indicators"]}
    ordinary = measured["groups"]["ordinary"]
    assert ordinary["wallets"] == 100 == len(ordinary["details"]) and f"{100 - ordinary['none_fired']} showed at least one" in ORDINARY_NOTE
