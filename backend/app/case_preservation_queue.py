"""Which services to ask first to preserve records (roadmap S8.19.15).

Lists the case's linked wallets that carry an exchange or custodian label in an order of
work: wallets no preservation request cites yet come first, then the ones with the most recent monitored activity, then the ones
linked longest ago, because services keep some records only for a limited time. Every row states why it is where it is. It uses only
records AMLPro already holds, contacts nobody, and a label is a lead: the case team decides which service holds the address.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
KINDS = {"exchange": "exchange", "custodian": "custodian"}
NOTE = ("An order of work, not a finding. The service comes from an address label and must be confirmed. AMLPro does not contact the service; "
        "wallets without a service label are not listed.")


def order(rows: list[dict]) -> list[dict]:
    """Pure ordering: not yet requested, latest activity first, then oldest link first."""
    rows = sorted(rows, key=lambda r: (r["linked_at"], r["reference"]))
    rows.sort(key=lambda r: r["last_alert_at"] or "", reverse=True)
    rows.sort(key=lambda r: bool(r["packets"]))
    for i, r in enumerate(rows, 1):
        why = [f"already cited in request v{', v'.join(str(v) for v in r['packets'])}" if r["packets"] else "no preservation request cites it yet"]
        why.append(f"last monitored activity {r['last_alert_at'][:10]}" if r["last_alert_at"] else "no monitored activity recorded")
        r["position"], r["reasons"] = i, [*why, f"linked to the case on {r['linked_at'][:10]}"]
        r["next_step"] = ("Follow up on the request" if r["packets"] else
                          "Draft a preservation request" if r["exhibit"] else "Register the wallet as an exhibit, then draft a request")
    return rows


@router.get("/{case_id}/preservation-queue")
def queue(case_id: str, user=Depends(get_current_user)):
    from app import case_exhibits, case_preservation
    from app.case_management import ensure_case
    from app.case_report import ensure_schema as ensure_links
    from app.intel import monitoring
    from app.intel.labels import labels_for
    with connect() as db:
        ensure_links(db)
        case_exhibits.ensure_schema(db)
        case_preservation.ensure_schema(db)
        monitoring.ensure_schema(db)
        case = ensure_case(db, case_id, user, allow_reviewer=True)
        links = [dict(r) for r in db.execute("SELECT id, network, reference, added_at FROM case_links WHERE case_id=? AND kind='wallet'", (case_id,))]
        exhibits = {r["target_id"]: dict(r) for r in db.execute(
            "SELECT id, number, target_id FROM case_exhibits WHERE case_id=? AND kind='wallet' AND withdrawn_at IS NULL", (case_id,))}
        packets = [(r["version"], set(json.loads(r["exhibit_ids"]))) for r in db.execute(
            "SELECT version, exhibit_ids FROM case_preservation_packets WHERE case_id=? ORDER BY version", (case_id,))]
        labels: dict[tuple, list[dict]] = {}
        for network in {x["network"] for x in links}:
            for address, found in labels_for(db, network, [x["reference"] for x in links if x["network"] == network], case["tenant_id"]).items():
                labels[(network, address)] = found
        rows, unlabelled = [], 0
        for x in links:
            label = next((l for l in labels.get((x["network"], x["reference"]), []) if l.get("category") in KINDS), None)
            if label is None:
                unlabelled += 1
                continue
            exhibit = exhibits.get(x["id"])
            # Only the caller's own alerts: another investigator's monitoring stays private.
            last = db.execute("""SELECT MAX(created_at) FROM monitor_alerts WHERE tenant_id=? AND network=? AND address=? AND (owner_user_id=? OR assigned_user_id=?)
                                 AND alert_type NOT IN ('coverage_gap','monitoring_ended')""", (case["tenant_id"], x["network"], x["reference"], user["id"], user["id"])).fetchone()[0]
            rows.append({"network": x["network"], "reference": x["reference"], "linked_at": x["added_at"], "service": label.get("entity") or label["label"],
                         "kind": KINDS[label["category"]], "label_classification": label["classification"], "label_source": label.get("source"),
                         "exhibit": case_exhibits.label(exhibit["number"]) if exhibit else None,
                         "packets": [v for v, cited in packets if exhibit and exhibit["id"] in cited], "last_alert_at": last})
    return {"items": order(rows), "wallets_without_service_label": unlabelled, "note": NOTE}
