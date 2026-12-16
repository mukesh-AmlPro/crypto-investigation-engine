"""Privacy-minimal provenance for AMLPro outputs that consumed wallet labels.

Records an authenticated tenant/user and surface, not an address, email, query,
or transaction payload. A record proves AMLPro generated a result using a label;
it does not prove that an analyst relied on or accepted that result.
"""
from __future__ import annotations

from app.chains.base import now_iso

SURFACES = {
    "wallet_profile", "wallet_report", "transaction_investigation",
    "fund_flow", "trace", "case_assistant",
}


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS label_consumer_usage (
        label_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        surface TEXT NOT NULL CHECK(surface IN
            ('wallet_profile','wallet_report','transaction_investigation','fund_flow','trace','case_assistant')),
        resource_id TEXT NOT NULL DEFAULT '',
        first_used_at TEXT NOT NULL,
        last_used_at TEXT NOT NULL,
        usage_count INTEGER NOT NULL DEFAULT 1 CHECK(usage_count > 0),
        PRIMARY KEY(label_id, tenant_id, user_id, surface, resource_id)
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_label_consumer_usage_label_tenant "
               "ON label_consumer_usage(label_id,tenant_id,last_used_at DESC)")


def record_label_usage(db, label_ids, *, user: dict, surface: str, resource_id: str = "") -> int:
    """Upsert one privacy-minimal consumer relation per label/surface/resource."""
    if surface not in SURFACES:
        raise ValueError("Unsupported label usage surface")
    user_id = str((user or {}).get("id") or "").strip()
    tenant_id = str((user or {}).get("tenant_id") or "default").strip()
    resource_id = str(resource_id or "").strip()
    if not user_id or len(user_id) > 160 or not tenant_id or len(tenant_id) > 160:
        raise ValueError("Authenticated user and tenant identifiers are required")
    if len(resource_id) > 160:
        raise ValueError("Usage resource identifier is too long")
    ids = sorted({str(value).strip() for value in (label_ids or [])
                  if isinstance(value, str) and value.strip()})
    if not ids:
        return 0
    ensure_schema(db)
    timestamp = now_iso()
    db.executemany("""INSERT INTO label_consumer_usage
        (label_id,tenant_id,user_id,surface,resource_id,first_used_at,last_used_at,usage_count)
        VALUES (?,?,?,?,?,?,?,1)
        ON CONFLICT(label_id,tenant_id,user_id,surface,resource_id) DO UPDATE SET
            last_used_at=MAX(label_consumer_usage.last_used_at,excluded.last_used_at),
            usage_count=label_consumer_usage.usage_count+1""",
        [(label_id, tenant_id, user_id, surface, resource_id, timestamp, timestamp) for label_id in ids])
    return len(ids)


def profile_label_ids(profile: dict) -> set[str]:
    """Collect only label IDs included in the wallet profile output."""
    result: set[str] = set()
    if not isinstance(profile, dict):
        return result
    rows = list(profile.get("labels") or [])
    for counterparty in profile.get("counterparties") or []:
        if isinstance(counterparty, dict):
            rows.extend(counterparty.get("labels") or [])
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"].strip():
            result.add(row["id"].strip())
    return result


def label_ids_from_parties(parties) -> set[str]:
    result: set[str] = set()
    for party in parties or []:
        if not isinstance(party, dict):
            continue
        for label in party.get("labels") or []:
            if isinstance(label, dict) and isinstance(label.get("id"), str) and label["id"].strip():
                result.add(label["id"].strip())
    return result


def label_ids_from_nodes(nodes) -> set[str]:
    return label_ids_from_parties(nodes)
