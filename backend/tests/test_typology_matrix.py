"""S7.17 crime typology test matrix: each typology AMLPro claims to indicate is exercised on a synthetic TEST FIXTURE,
and the output is checked to be an indicator with stated limits, never a conviction. Typologies without a detector are
listed in docs/TYPOLOGY_COVERAGE.md and asserted here as not claimed."""
import re
from pathlib import Path

from app.db import connect
from app.intel import poisoning
from app.intel.behaviour import analyse
from app.intel.labels import add_label, labels_for

ROOT = Path(__file__).resolve().parents[2]
A = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"


def _t(h, d, amt, ts, frm, to):
    return {"network": "bitcoin", "tx_hash": h, "direction": d, "amount": str(amt), "asset": "BTC", "timestamp": ts, "from_address": frm, "to_address": to}


def test_mule_pass_through_shows_rapid_movement_and_layering():
    rows = []
    for i in range(2):   # pass-through: almost the whole amount leaves within minutes
        rows.append(_t(f"in{i}", "in", 1.0, f"2026-01-0{i+1}T10:00:00Z", f"src{i}", A))
        rows.append(_t(f"out{i}", "out", 0.95, f"2026-01-0{i+1}T10:05:00Z", A, f"next{i}"))
    rows.append(_t("in9", "in", 5.0, "2026-01-05T10:00:00Z", "src9", A))   # then split to many recipients
    rows += [_t(f"split{j}", "out", 0.9, f"2026-01-05T10:{10+j:02d}:00Z", A, f"dst{j}") for j in range(5)]
    r = analyse(rows, A)
    ind = {i["id"]: i for i in r["indicators"]}
    assert ind["rapid_movement"]["triggered"] and ind["splitting"]["triggered"] and ind["possible_layering"]["triggered"]
    assert all(i["limitations"] for i in r["indicators"])


def test_address_poisoning_flags_lookalike_and_zero_value():
    real, fake = "0x1234aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa5678", "0x1234bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb5678"
    me = "0x" + "c" * 40
    items = [{"direction": "out", "to_address": real, "amount": "10", "asset": "USDT"} for _ in range(3)]
    items.append({"direction": "in", "from_address": fake, "amount": "0", "asset": "USDT"})
    assert poisoning.annotate(me, items) >= 1
    assert {"zero_value", "lookalike_address"} <= set(items[-1].get("flags", []))


def test_scam_ransomware_and_mixer_come_only_from_sourced_labels():
    with connect() as db:
        for cat in ("scam", "ransomware", "mixer"):
            add_label(db, network="bitcoin", address=A, label=f"Fixture {cat}", category=cat, classification="PUBLICLY REPORTED",
                      source="TEST FIXTURE", source_url="https://example.test", created_by="t")
        got = labels_for(db, "bitcoin", [A])[A]
    assert {l["category"] for l in got} == {"scam", "ransomware", "mixer"}
    assert all(l["source"] and l["classification"] == "PUBLICLY REPORTED" for l in got)


def test_coverage_document_names_existing_tests_and_the_limits_that_remain():
    text = (ROOT / "docs" / "TYPOLOGY_COVERAGE.md").read_text()
    named = {n for line in text.splitlines() if line.startswith("| ") for n in re.findall(r"\btest_[a-z0-9_]+", line)}
    assert named and [n for n in named if not (ROOT / "backend/tests" / f"{n}.py").exists()] == []
    limits = text.split("## Limits that remain")[1].split("## ")[0]
    assert all(f"**{name}**" in limits for name in ("Wash trading", "Rug pull", "CoinJoin"))
    for name in ("Wash trading", "Rug pull", "CoinJoin"):
        assert name in text
    assert "not proof" in text.lower()
