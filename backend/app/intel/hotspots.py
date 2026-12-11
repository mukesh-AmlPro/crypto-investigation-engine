"""Compliance hotspots for the overview: a short list of addresses worth knowing about right now.

Only two sources are used, and each item says which:
* OFAC SDN addresses in the loaded dataset (newest listings first, one per entity, networks AMLPro supports);
* incident reports a Super Admin accepted (newest review first).
Nothing is invented; an empty dataset gives an empty list.
"""
from __future__ import annotations

import json

from app.public_site import ensure_schema as ensure_reports_schema
from app.intel import sanctions

PREFERRED = ("ethereum", "tron", "bitcoin", "bnb-smart-chain", "arbitrum", "polygon", "litecoin", "solana")


def _pick_network(networks: list[str]) -> str | None:
    for n in PREFERRED:
        if n in networks:
            return n
    return networks[0] if networks else None


def sanctioned(db, limit: int) -> list[dict]:
    sanctions.ensure_schema(db)
    rows = db.execute("""SELECT a.address, a.networks, a.entity_name, a.programs FROM sanctions_addresses a
                         LEFT JOIN sanctions_versions v ON v.id=a.first_version
                         WHERE a.active=1 ORDER BY v.retrieved_at DESC, a.rowid DESC LIMIT 400""").fetchall()
    out, seen = [], set()
    for r in rows:
        name = (r["entity_name"] or "").strip()
        if not name or name in seen:
            continue
        nets = json.loads(r["networks"] or "[]")
        net = _pick_network([n for n in nets if n in PREFERRED])
        if not net:
            continue
        seen.add(name)
        out.append({"category": "Sanctioned", "name": name, "network": net, "address": r["address"],
                    "source": "OFAC SDN", "programs": r["programs"] or ""})
        if len(out) >= limit:
            break
    return out


def incidents(db, limit: int) -> list[dict]:
    ensure_reports_schema(db)
    rows = db.execute("""SELECT network, address, scam_type FROM public_scam_reports
                         WHERE status='accepted' AND address IS NOT NULL AND address<>''
                         ORDER BY reviewed_at DESC, created_at DESC LIMIT ?""", (limit,)).fetchall()
    return [{"category": "Reported " + (r["scam_type"] or "scam").replace("_", " "), "name": r["address"][:10] + "…",
             "network": r["network"], "address": r["address"], "source": "Reviewed incident report"} for r in rows]


def hotspots(db, limit: int = 8) -> list[dict]:
    reported = incidents(db, max(1, limit // 4))
    return (sanctioned(db, limit - len(reported)) + reported)[:limit]
