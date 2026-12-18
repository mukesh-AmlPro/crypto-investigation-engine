"""UK Sanctions List: wallet addresses written in designation text (roadmap S7.9).

Since 28 January 2026 the UK Sanctions List (FCDO) is the only source of UK designations; the OFSI Consolidated
List is closed. The list has no structured wallet-address field. Some designations name crypto wallet addresses in
their free text (for example "with the following crypto wallet addresses: ..."). This module takes an address only
when all of these hold:

  * the entry's "Other Information" or "UK Statement of Reasons" text mentions a wallet / crypto / digital currency
    address, and
  * the token passes AMLPro's per-network address validator.

Names, websites and emails are never converted to addresses. Each address keeps the Unique ID, the entity name, the
regime and the exact text it came from, so an analyst can check it against the official entry. Matches are labelled
OFFICIALLY CONFIRMED with the UK list as source. The download is all-or-nothing: a failed or empty file keeps the
previous version. Free public file, no key; URL configurable with AMLPRO_UK_SANCTIONS_URL.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import uuid

import httpx

from app.chains.base import USER_AGENT
from app.chains.validation import detect
from app.db import connect
from app.intel.labels import ensure_schema as ensure_label_schema, norm
from app.intel.sanctions import ensure_schema, key_for, now

UK_URL = os.getenv("AMLPRO_UK_SANCTIONS_URL", "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.txt")
SOURCE = "UK Sanctions List"
SOURCE_PAGE = "https://www.gov.uk/government/publications/the-uk-sanctions-list"
CONTEXT = re.compile(r"(wallet|crypto|digital currency|virtual currency|virtual asset)[^.]{0,40}address", re.I)
TOKEN = re.compile(r"\b(0x[0-9a-fA-F]{40}|[13][1-9A-HJ-NP-Za-km-z]{25,34}|bc1[02-9ac-hj-np-z]{11,71}|T[1-9A-HJ-NP-Za-km-z]{33}"
                   r"|[1-9A-HJ-NP-Za-km-z]{32,44})\b")
TEXT_FIELDS = ("Other Information", "UK Statement of Reasons")


def networks_for(token: str) -> list[str]:
    """One address family per token: EVM hex goes to EVM chains only, Bitcoin-style to Bitcoin, TRON to TRON. Other
    networks whose validators also accept the same string (for example NEAR or Litecoin) are not claimed."""
    from app.intel.sanctions import EVM
    found = detect(token)
    if token.lower().startswith("0x") and len(token) == 42:
        return [n for n in found if n in EVM]
    for family in ("bitcoin", "tron", "solana"):
        if family in found:
            return [family]
    return found[:1]


def _header_index(lines: list[str]) -> int:
    for i, line in enumerate(lines[:20]):
        if "Unique ID" in line and "Name 6" in line:
            return i
    raise ValueError("UK Sanctions List header row not found")


def parse(data: bytes) -> dict:
    text = data.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    start = _header_index(lines)
    header = lines[start]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])), delimiter=delimiter)
    entities: dict[str, dict] = {}
    for row in reader:
        uid = (row.get("Unique ID") or "").strip()
        if not uid:
            continue
        ent = entities.setdefault(uid, {"uid": uid, "name": "", "regime": (row.get("Regime Name") or "").strip(),
                                        "addresses": {}, "date_designated": (row.get("Date Designated") or "").strip()})
        if not ent["name"] or (row.get("Name type") or "").lower().startswith("primary name"):
            name = (row.get("Name 6") or "").strip() or " ".join((row.get(f"Name {i}") or "").strip() for i in range(1, 6)).strip()
            if name:
                ent["name"] = name
        for field in TEXT_FIELDS:
            value = row.get(field) or ""
            if not CONTEXT.search(value):
                continue
            before = len(ent["addresses"])
            for token in TOKEN.findall(value):
                networks = networks_for(token)
                if networks:
                    ent["addresses"].setdefault(token, {"networks": networks, "excerpt": value.strip()[:500], "field": field})
            if len(ent["addresses"]) == before:
                ent["review"] = value.strip()[:300]
    addresses = [{"address": a, "networks": v["networks"], "entity_uid": e["uid"], "entity_name": e["name"] or e["uid"],
                  "regime": e["regime"], "excerpt": v["excerpt"], "field": v["field"], "date_designated": e["date_designated"]}
                 for e in entities.values() for a, v in e["addresses"].items()]
    review = [{"entity_uid": e["uid"], "entity_name": e["name"] or e["uid"], "excerpt": e["review"]}
              for e in entities.values() if e.get("review")]
    return {"entities": len(entities), "addresses": addresses, "needs_review": review}


def _failure(url: str, error: str, digest: str | None = None) -> None:
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,sha256,status,error) VALUES (?,?,?,?,?,'failed',?)",
                   (str(uuid.uuid4()), SOURCE, url, now(), digest, error[:500]))


def ingest(data: bytes, url: str = UK_URL) -> dict:
    digest = hashlib.sha256(data).hexdigest()
    try:
        parsed = parse(data)
    except ValueError as exc:
        _failure(url, str(exc), digest)
        raise
    if parsed["entities"] == 0:
        _failure(url, "File contained no designations; previous version kept", digest)
        raise ValueError("UK Sanctions List file contained no designations")
    version_id = str(uuid.uuid4())
    current = {key_for(a["address"]): a for a in parsed["addresses"]}
    added = removed = 0
    with connect() as db:
        ensure_schema(db)
        ensure_label_schema(db)
        existing = {r["address_key"]: r for r in db.execute("SELECT * FROM sanctions_addresses WHERE source=?", (SOURCE,))}
        for k, a in current.items():
            programs = json.dumps([a["regime"]] if a["regime"] else [])
            row = existing.get(k)
            if row is None:
                db.execute("""INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_uid,entity_name,
                              entity_type,programs,first_version,last_version,active) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                           (str(uuid.uuid4()), SOURCE, a["address"], k, "UNSPECIFIED", json.dumps(a["networks"]), a["entity_uid"],
                            a["entity_name"], None, programs, version_id, version_id))
                db.execute("INSERT INTO sanctions_changes (version_id,change,address,currency_code,entity_name,detail) VALUES (?,?,?,?,?,?)",
                           (version_id, "added", a["address"], "UNSPECIFIED", a["entity_name"], json.dumps({"excerpt": a["excerpt"]})))
                added += 1
            else:
                db.execute("""UPDATE sanctions_addresses SET entity_name=?, entity_uid=?, programs=?, networks=?, last_version=?,
                              removed_version=NULL, active=1 WHERE id=?""",
                           (a["entity_name"], a["entity_uid"], programs, json.dumps(a["networks"]), version_id, row["id"]))
        for k, row in existing.items():
            if k not in current and row["active"]:
                db.execute("UPDATE sanctions_addresses SET active=0, removed_version=? WHERE id=?", (version_id, row["id"]))
                db.execute("INSERT INTO sanctions_changes (version_id,change,address,currency_code,entity_name) VALUES (?,?,?,?,?)",
                           (version_id, "removed", row["address"], row["currency_code"], row["entity_name"]))
                removed += 1
        db.execute("UPDATE address_labels SET active=0 WHERE origin='uk_sanctions'")
        for a in current.values():
            for net in a["networks"]:
                db.execute("""INSERT INTO address_labels (id,network,address,label,category,classification,source,source_url,
                              publication_date,retrieved_at,evidence_reference,confidence,last_reviewed,created_by,tenant_id,origin,active)
                              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,'uk_sanctions',1)""",
                           (str(uuid.uuid4()), net, norm(net, a["address"]), f"UK sanctions: {a['entity_name']}"[:200], "sanctioned",
                            "OFFICIALLY CONFIRMED", SOURCE, SOURCE_PAGE, a["date_designated"] or None, now(),
                            f"UK Unique ID {a['entity_uid']}; regime {a['regime']}; {a['field']}: {a['excerpt']}"[:1000],
                            "high", now(), "system:uk_sanctions"))
        db.execute("CREATE TABLE IF NOT EXISTS uk_sanctions_review (version_id TEXT NOT NULL, entity_uid TEXT, entity_name TEXT, excerpt TEXT)")
        db.execute("DELETE FROM uk_sanctions_review")
        db.executemany("INSERT INTO uk_sanctions_review VALUES (?,?,?,?)",
                       [(version_id, r["entity_uid"], r["entity_name"], r["excerpt"]) for r in parsed["needs_review"][:500]])
        db.execute("""INSERT INTO sanctions_versions (id,source,url,retrieved_at,sha256,record_count,address_count,status,added,removed,amended)
                      VALUES (?,?,?,?,?,?,?,'success',?,?,0)""",
                   (version_id, SOURCE, url, now(), digest, parsed["entities"], len(current), added, removed))
        from app import audit
        audit.record(db, "sanctions.uk_updated", actor={"email": "system:sanctions"}, target_type="dataset", target_id=version_id,
                     details={"entities": parsed["entities"], "addresses": len(current), "added": added, "removed": removed, "sha256": digest})
    result = {"version_id": version_id, "entities": parsed["entities"], "addresses": len(current), "added": added, "removed": removed,
              "needs_review": len(parsed["needs_review"])}
    if added:
        try:
            from app.intel.monitoring import rescreen_after_sanctions_update
            result["kyt_rescreen"] = rescreen_after_sanctions_update(version_id)
        except Exception as exc:  # the list update itself has already succeeded
            result["kyt_rescreen"] = {"error": type(exc).__name__}
    return result


def update_from_source(url: str = UK_URL) -> dict:
    try:
        with httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            response = client.get(url)
            response.raise_for_status()
            data = response.content
    except httpx.HTTPError as exc:
        _failure(url, f"Download failed: {type(exc).__name__}")
        raise
    return ingest(data, url)


# ------------------------------------------------------------------ status, manual update and scheduled refresh
from datetime import datetime, timedelta, timezone  # noqa: E402

from fastapi import APIRouter, Depends, HTTPException  # noqa: E402

from app.auth import require_roles  # noqa: E402
from app.roles import SUPER_ADMIN  # noqa: E402

router = APIRouter(prefix="/api/v1/admin/sanctions/uk", tags=["Sanctions"])


def last_success(db):
    ensure_schema(db)
    return db.execute("SELECT * FROM sanctions_versions WHERE source=? AND status='success' ORDER BY retrieved_at DESC LIMIT 1",
                      (SOURCE,)).fetchone()


def refresh_due(now_dt: datetime | None = None) -> bool:
    from app.intel.sanctions import refresh_hours
    hours = refresh_hours()
    if hours <= 0:
        return False
    with connect() as db:
        row = last_success(db)
    return row is None or (now_dt or datetime.now(timezone.utc)) - datetime.fromisoformat(row["retrieved_at"]) >= timedelta(hours=hours)


def _review() -> list[dict]:
    with connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='uk_sanctions_review'").fetchone():
            return []
        return [dict(r) for r in db.execute("SELECT entity_uid, entity_name, excerpt FROM uk_sanctions_review ORDER BY entity_name")]


@router.get("")
def uk_status(user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        row = last_success(db)
        failed = db.execute("SELECT retrieved_at, error FROM sanctions_versions WHERE source=? AND status='failed' "
                            "ORDER BY retrieved_at DESC LIMIT 1", (SOURCE,)).fetchone()
        active = db.execute("SELECT address, networks, entity_name, entity_uid FROM sanctions_addresses WHERE source=? AND active=1 "
                            "ORDER BY entity_name", (SOURCE,)).fetchall()
    return {"source": SOURCE, "source_url": SOURCE_PAGE, "download_url": UK_URL,
            "last_success": dict(row) if row else None, "last_failure": dict(failed) if failed else None,
            "addresses": [{**dict(r), "networks": json.loads(r["networks"])} for r in active],
            "needs_review": _review(),
            "method": "Addresses are taken only from entry text that mentions a wallet or crypto address, and only when they pass "
                      "AMLPro's address validator. Check each one against the official entry."}


@router.post("/update")
def uk_update(user=Depends(require_roles(SUPER_ADMIN))):
    from app import audit
    try:
        result = update_from_source()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"UK Sanctions List update failed; previous version kept. {type(exc).__name__}")
    audit.record_standalone("sanctions.uk_update_requested", actor=user, details={k: result[k] for k in ("addresses", "added", "removed")})
    return result
