"""Crime early warning for watched wallets (roadmap S6.17).

When a scam, hack, ransomware, darknet, mixer, seizure or sanctions label becomes active (added as approved, or
approved after review) with a trustworthy classification, AMLPro checks its own monitoring records at once:

  counterparty_flagged_illicit  a watched wallet has already transacted with the newly labelled address
                                (destination or source), so earlier funds may belong to a victim cluster
  watched_address_flagged       the watched wallet itself received such a label

Labels classified as heuristic, unverified, community or user notes never trigger: they stay investigative context.
A global label (no organisation) reaches every organisation's watches; an organisation label only its own.
No provider is called and alerts are idempotent per label.
"""
from __future__ import annotations

from app.intel.burn_addresses import is_nobody

ILLICIT = {"sanctioned", "scam", "ransomware", "darknet", "hack", "mixer", "law-enforcement-seizure"}
TRUSTED = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED", "PUBLICLY REPORTED"}


def label_qualifies(label: dict) -> bool:
    return (label.get("category") in ILLICIT and label.get("classification") in TRUSTED
            and label.get("review_status", "approved") == "approved" and label.get("active", 1))


def on_label_active(db, label) -> int:
    """Raise early-warning alerts for a label that just became active. Never raises."""
    label = dict(label)
    if not label_qualifies(label) or is_nobody(label.get("address")):
        return 0
    try:
        from app.intel import monitoring
        from app.intel.labels import norm
        monitoring.ensure_schema(db)
        network, key = label["network"], norm(label["network"], label["address"])
        tenant_clause, params = ("", []) if not label.get("tenant_id") else (" AND w.tenant_id=?", [label["tenant_id"]])
        watches = db.execute(f"SELECT w.* FROM watchlist w WHERE w.kind='watch' AND w.network=?{tenant_clause}",
                             [network, *params]).fetchall()
        raised = 0
        summary = {"label": label.get("label"), "category": label.get("category"), "classification": label.get("classification"),
                   "source": label.get("source"), "source_url": label.get("source_url"), "label_id": label.get("id"),
                   "note": "A label is attribution evidence from its source; review the earlier transfers before acting."}
        for watch in watches:
            rules = monitoring._rules(db, watch["id"])
            if not rules["enabled"] or not rules["alert_high_risk"]:
                continue
            if norm(network, watch["address"]) == key:
                raised += monitoring._raise_alert(db, watch, "watched_address_flagged",
                                                  f"Watched wallet labelled {label.get('category')}: {label.get('label')}",
                                                  summary, f"label-self:{label.get('id')}")
                continue
            for (cp,) in db.execute("SELECT address FROM monitor_counterparties WHERE watch_id=?", (watch["id"],)):
                if norm(network, cp) == key:
                    raised += monitoring._raise_alert(
                        db, watch, "counterparty_flagged_illicit",
                        f"Past counterparty newly labelled {label.get('category')}: {label.get('label')}",
                        {**summary, "counterparty": cp}, f"label-cp:{label.get('id')}")
        return raised
    except Exception:  # noqa: BLE001  an alerting problem must never block recording or reviewing a label
        return 0
