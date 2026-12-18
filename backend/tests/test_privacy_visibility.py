"""S3.15.03 visibility statement (TEST FIXTURE transaction)."""
from app.intel.privacy_visibility import assess


def test_mixer_bridge_and_missing_fields():
    tx = {"parties": [{"address": "m", "labels": [{"category": "mixer"}]}, {"address": "b", "labels": [{"category": "bridge"}]},
                      {"address": "x", "labels": []}],
          "transfers": [{"from_address": "x", "to_address": "m", "amount": "1", "timestamp": None}]}
    r = assess(tx)
    assert [l["code"] for l in r["limits"]] == ["mixer", "bridge", "missing_fields"] and r["limits"][2]["fields"] == ["time"]
    assert r["visibility"] == "reduced" and "lawful uses" in r["note"]
    clean = assess({"parties": [{"address": "x", "labels": []}],
                    "transfers": [{"from_address": "x", "to_address": "y", "amount": "1", "timestamp": "t"}]})
    assert clean["limits"] == [] and clean["visibility"].startswith("full")
