"""S7.18.02 the band's dependence on single factors. Pure function, synthetic factors."""
from app.intel.risk import sensitivity


def f(name, weight, score, available=True):
    return {"factor": name, "weight": weight, "score": score, "contribution": weight * score / 100, "available": available}


def test_a_band_resting_on_one_factor_is_named():
    fs = [f("exposure", 50, 60), f("behaviour", 50, 10)]                     # 35 = Medium
    r = sensitivity(fs, 35.0, "Medium", [])
    assert r["single_factors"] == [{"factor": "exposure", "score_without": 5.0, "band_without": "Low"}]
    assert "without exposure it would be Low (5.0)" in r["text"] and "25.0 points below High" in r["text"]


def test_a_band_carried_by_several_factors_and_unavailable_factors():
    fs = [f("a", 25, 40), f("b", 25, 40), f("c", 25, 40), f("missing", 25, 100, available=False)]
    r = sensitivity(fs, 40.0, "Medium", [])
    assert r["single_factors"] == [] and r["weighted_average"] == 40.0 and r["text"].startswith("No single factor")


def test_a_minimum_rule_is_reported_instead_of_factors():
    r = sensitivity([f("exposure", 50, 20), f("behaviour", 50, 0)], 90, "Critical", ["rule"])
    assert r["decided_by"] == "minimum_rule" and r["weighted_band"] == "Low" and "alone would average 10.0 (Low)" in r["text"]


def test_no_statement_without_a_score_and_no_higher_band_above_critical():
    assert sensitivity([f("a", 50, 10)], None, "Insufficient data", []) is None
    assert "below" not in sensitivity([f("a", 50, 95), f("b", 50, 95)], 95.0, "Critical", [])["text"]
