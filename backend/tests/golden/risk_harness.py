"""Turn a golden risk case into wallet_risk inputs and run it. Shared by the test and the calibration report."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.intel.risk import wallet_risk

CASES = json.loads((Path(__file__).parent / "risk_cases.json").read_text(encoding="utf-8"))["cases"]


def run(case: dict) -> dict:
    s = {"classification": "No match found", "confirmed": [], "potential": [], "dataset_available": True, **case.get("sanctions", {})}
    cps = [f"cp{i}" for i in range(case.get("counterparties", 0))]
    direct = [{"address": f"sanctioned{i}"} for i in range(case.get("direct_sanctioned", 0))]
    risky = [{"address": f"risky{i}"} for i in range(case.get("direct_high_risk", 0))]
    cp_labels = {}
    for i, (cat, cls) in enumerate(case.get("cp_labels", [])):
        cp_labels[cps[i]] = [{"category": cat, "classification": cls, "label": cat, "source": "fixture"}]
    for i in range(case.get("high_risk_counterparties", 0)):
        cp_labels[cps[i]] = [{"category": "scam", "classification": "PUBLICLY REPORTED", "label": "scam", "source": "fixture"}]
    labels = [{"category": cat, "classification": cls, "label": cat, "source": "fixture"} for cat, cls in case.get("labels", [])]
    trig = case.get("behaviour", [])
    behaviour = {"sample_transfers": case.get("transfers", 0), "triggered": trig}
    last = (datetime.now(timezone.utc) - timedelta(days=case.get("days_since", 0))).isoformat() if case.get("transfers") else None
    return wallet_risk(sanctions=s, exposure={"direct_sanctioned": direct, "direct_high_risk": risky}, behaviour=behaviour,
                       labels=labels, counterparty_labels=cp_labels,
                       coverage={"transfers": case.get("transfers", 0), "complete_history": case.get("complete")},
                       counterparties=cps, last_seen=last)
