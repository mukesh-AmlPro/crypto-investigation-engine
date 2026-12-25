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
        "theft_signals": {"wallets_read": sum(g["wallets"] for g in theft), "wallets_without_answer": sum(g["no_answer"] for g in theft), "source": "docs/benchmarks/theft_signals.json"},
    }


def text() -> str:
    return json.dumps(collect(), ensure_ascii=False, indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    TARGET.write_text(text(), encoding="utf-8")
    print(f"{TARGET} written")
