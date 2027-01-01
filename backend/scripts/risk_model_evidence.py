"""Collect what was measured about the risk models for the model card (roadmap S7.23).

docs/ is not part of the production image, so the figures of docs/benchmarks and of the golden cases are copied into app/intel/risk_model_evidence.json.
Nothing is typed in: `cd backend && PYTHONPATH=. python scripts/risk_model_evidence.py` writes the file, and tests/test_risk_models.py fails when it is old.
"""
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BENCHMARKS = BACKEND.parent / "docs" / "benchmarks"
TARGET = BACKEND / "app" / "intel" / "risk_model_evidence.json"
CHANGES = (-50, -20, 20, 50)  # per cent of one weight; the other weights stay as they are
SENSITIVITY_NOTE = ("Each wallet weight is changed on its own and the golden cases are scored again. It shows how much the bands rest on "
                    "weights that are design assumptions. The golden cases test whether the method agrees with itself, not real outcomes; "
                    "minimum-score rules do not depend on the weights.")


def weight_sensitivity(cases, run) -> dict:
    """S7.23 (R14): change one weight of the wallet model at a time and count the golden cases whose band moves. The running weights are put back."""
    from app.intel import risk
    running = risk.WEIGHTS
    first = {c["id"]: run(c) for c in cases}
    base = {i: r["band"] for i, r in first.items()}
    factors = []
    try:
        for name, weight in running.items():
            variants = []
            for change in CHANGES:
                risk.WEIGHTS = {**running, name: weight * (100 + change) / 100}
                again = {c["id"]: run(c) for c in cases}
                bands = {i: r["band"] for i, r in again.items()}
                shift = max((abs(again[i]["score"] - first[i]["score"]) for i in again if again[i]["score"] is not None and first[i]["score"] is not None), default=0)
                moved = sorted(i for i in bands if bands[i] != base[i])
                outside = sorted(c["id"] for c in cases if bands[c["id"]] not in c["expect"])
                variants.append({"change_percent": change, "weight": risk.WEIGHTS[name], "band_changed": moved, "outside_expected": outside,
                                 "largest_score_change": round(shift, 1)})
            factors.append({"factor": name, "weight": weight, "variants": variants})
    finally:
        risk.WEIGHTS = running
    return {"cases": len(cases), "set_by_minimum_rule": sorted(i for i, r in first.items() if r["overrides"]),
            "insufficient_data": sorted(i for i, r in first.items() if r["band"] == "Insufficient data"), "changes_percent": list(CHANGES), "factors": factors, "note": SENSITIVITY_NOTE, "source": "backend/tests/golden/risk_cases.json"}


def collect() -> dict:
    sys.path.insert(0, str(BACKEND / "tests" / "golden"))
    from risk_harness import CASES, run

    from app.intel import risk
    read = {name: json.loads((BENCHMARKS / f"{name}.json").read_text(encoding="utf-8")) for name in ("latest", "behaviour", "behaviour_tron", "theft_signals")}
    synthetic = read["latest"]
    theft = [g for half in read["theft_signals"]["halves"].values() for g in half["groups"].values()]
    return {
        "wallet_version": risk.METHODOLOGY_VERSION, "transaction_version": risk.TX_METHODOLOGY_VERSION,
        "golden": {"cases": len(CASES), "in_expected_band": sum(run(c)["band"] in c["expect"] for c in CASES), "source": "backend/tests/golden/risk_cases.json"},
        "synthetic": {"run_at": synthetic["run_at"], "note": synthetic["note"], "source": "docs/benchmarks/latest.json",
                      "results": {k: {x: v[x] for x in ("true_positive", "false_positive", "false_negative", "true_negative")} for k, v in synthetic["results"].items()},
                      "tricks": [{"trick": k, "tries": v["tries"], "caught": v["caught"]} for k, v in synthetic["adversarial"].items() if isinstance(v, dict) and "tries" in v]},
        "behaviour": [{"network": d["network"], "run_at": d["run_at"], "block_height": d["block_height"], "note": d["note"], "source": f"docs/benchmarks/{name}.json",
                       "wallets": {g: v["wallets"] for g, v in d["groups"].items()}, "rules": d["rules"]} for name, d in (("behaviour", read["behaviour"]), ("behaviour_tron", read["behaviour_tron"]))],
        "weight_sensitivity": weight_sensitivity(CASES, run),
        "theft_signals": {"wallets_read": sum(g["wallets"] for g in theft), "wallets_without_answer": sum(g["no_answer"] for g in theft), "source": "docs/benchmarks/theft_signals.json"},
    }


def text() -> str:
    return json.dumps(collect(), ensure_ascii=False, indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    TARGET.write_text(text(), encoding="utf-8")
    print(f"{TARGET} written")
