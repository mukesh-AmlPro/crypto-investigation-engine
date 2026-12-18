"""S13.8 benchmark: reproducible synthetic fixtures with known answers; every detector must score perfectly on them."""
from app import benchmark


def test_benchmark_is_reproducible_and_perfect_on_fixtures():
    a, b = benchmark.run(), benchmark.run()
    assert a["fixture_sha256"] == b["fixture_sha256"]
    for name, r in a["results"].items():
        assert r["false_positive"] == 0 and r["false_negative"] == 0, (name, r)
        assert r["precision"] == 1.0 and r["recall"] == 1.0
