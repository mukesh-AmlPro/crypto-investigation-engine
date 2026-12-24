"""OSINT monitoring: alert when a watched domain changes (roadmap S10.9).

An analyst watches a domain (for example a scam site under investigation). Once a day AMLPro repeats the public OSINT
lookup (RDAP, DNS, certificate transparency) and compares a small fingerprint: registrar, expiry, status, name
servers, DNS records and the newest certificate. A change raises a 'domain_changed' monitoring alert with the
before/after values, through the normal alert lifecycle and channels. Sections that could not be read are not
compared, so a provider outage never looks like a change. Free public sources only; at most MAX_PER_RUN domains
are checked per run.
"""
import asyncio
import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel import osint

router = APIRouter(prefix="/osint/domain-watches", tags=["OSINT"])
MAX_WATCHES_PER_USER = 50
MAX_PER_RUN = 20
CHECK_HOURS = 24
log = logging.getLogger("amlpro.domain_watch")


def _now():
    return datetime.now(timezone.utc)


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS domain_watches (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, domain TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, last_checked_at TEXT, fingerprint TEXT, active INTEGER NOT NULL DEFAULT 1,
        UNIQUE(tenant_id, owner_user_id, domain))""")
    # S10.15.02: every baseline and change, so a domain's history can be read back as a timeline.
    db.execute("""CREATE TABLE IF NOT EXISTS domain_watch_events (id INTEGER PRIMARY KEY AUTOINCREMENT, watch_id TEXT NOT NULL,
        at TEXT NOT NULL, kind TEXT NOT NULL, changes_json TEXT NOT NULL)""")


def fingerprint(result: dict) -> dict:
    fp = {}
    rdap = result.get("rdap") or {}
    if rdap.get("status") == "ok" and rdap.get("data"):
        d = rdap["data"]
        fp["registrar"], fp["expires"] = d.get("registrar"), d.get("expires")
        fp["status"], fp["nameservers"] = sorted(d.get("status") or []), sorted(d.get("nameservers") or [])
    dns = result.get("dns") or {}
    if dns.get("status") == "ok" and dns.get("data") is not None:
        fp["dns"] = json.loads(json.dumps(dns["data"], sort_keys=True, default=str))
    certs = result.get("certificates") or {}
    if certs.get("status") == "ok" and certs.get("data"):
        fp["newest_certificate"] = certs["data"].get("last_seen")
    return fp


def disappeared(old: dict | None, new: dict) -> bool:
    """S10.14.03: the site had address records and a successful DNS read now finds none. A failed read never counts."""
    had = (old or {}).get("dns") or {}
    now_dns = new.get("dns")
    return bool(had.get("A") or had.get("AAAA")) and now_dns is not None and not (now_dns.get("A") or now_dns.get("AAAA"))


def changes(old: dict, new: dict) -> list[dict]:
    return [{"field": k, "before": old[k], "after": new[k]} for k in sorted(set(old) & set(new)) if old[k] != new[k]]


class WatchIn(BaseModel):
    model_config = {"extra": "forbid"}
    domain: str = Field(min_length=3, max_length=300)
    note: str = Field(default="", max_length=500)


@router.get("")
def list_watches(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT id, domain, note, created_at, last_checked_at FROM domain_watches WHERE tenant_id=? AND owner_user_id=? "
                          "AND active=1 ORDER BY domain", (user.get("tenant_id", "default"), user["id"])).fetchall()
    return {"items": [dict(r) for r in rows], "check_hours": CHECK_HOURS}


@router.post("", status_code=201)
def add_watch(payload: WatchIn, user=Depends(get_current_user)):
    try:
        domain = osint.clean_domain(payload.domain)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        if db.execute("SELECT COUNT(*) FROM domain_watches WHERE tenant_id=? AND owner_user_id=? AND active=1",
                      (tenant, user["id"])).fetchone()[0] >= MAX_WATCHES_PER_USER:
            raise HTTPException(status_code=409, detail=f"At most {MAX_WATCHES_PER_USER} watched domains per user")
        wid = str(uuid.uuid4())
        db.execute("""INSERT INTO domain_watches (id,tenant_id,owner_user_id,domain,note,created_at) VALUES (?,?,?,?,?,?)
                      ON CONFLICT(tenant_id,owner_user_id,domain) DO UPDATE SET active=1, note=excluded.note""",
                   (wid, tenant, user["id"], domain, payload.note.strip(), _now().isoformat()))
        audit.record(db, "osint.domain_watch_added", actor=user, target_type="domain", target_id=domain)
    return {"domain": domain, "note": "The first check records a baseline; later changes raise an alert."}


FIELD_SOURCE = {"registrar": "rdap", "expires": "rdap", "status": "rdap", "nameservers": "rdap",
                "dns": "dns", "newest_certificate": "certificates"}


@router.get("/{watch_id}/timeline")
def watch_timeline(watch_id: str, user=Depends(get_current_user),
                   source: Literal["rdap", "dns", "certificates"] | None = None):
    with connect() as db:
        ensure_schema(db)
        w = db.execute("SELECT id, domain, created_at FROM domain_watches WHERE id=? AND tenant_id=? AND owner_user_id=?",
                       (watch_id, user.get("tenant_id", "default"), user["id"])).fetchone()
        if w is None:
            raise HTTPException(status_code=404, detail="Watched domain not found")
        ev = db.execute("SELECT at, kind, changes_json FROM domain_watch_events WHERE watch_id=? ORDER BY id", (watch_id,)).fetchall()
    events = []
    for event in ev:
        # Derive attribution for existing records without rewriting evidence.
        entries = []
        for entry in json.loads(event["changes_json"]):
            section = FIELD_SOURCE.get(entry["field"], "unknown")
            if source is None or source == section:
                entries.append({**entry, "source": section})
        if entries:
            events.append({"at": event["at"], "kind": event["kind"], "changes": entries})
    return {"domain": w["domain"], "watched_since": w["created_at"], "events": events,
            "note": "Public OSINT observations at the times shown. Sections a provider could not answer are not compared."}


@router.delete("/{watch_id}")
def remove_watch(watch_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        cur = db.execute("UPDATE domain_watches SET active=0 WHERE id=? AND tenant_id=? AND owner_user_id=?",
                         (watch_id, user.get("tenant_id", "default"), user["id"]))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Watched domain not found")
    return {"removed": watch_id}


async def check_due(lookup=osint.lookup, now: datetime | None = None) -> dict:
    from app.intel import monitoring
    now = now or _now()
    cutoff = (now - timedelta(hours=CHECK_HOURS)).isoformat()
    with connect() as db:
        ensure_schema(db)
        due = db.execute("SELECT * FROM domain_watches WHERE active=1 AND (last_checked_at IS NULL OR last_checked_at<?) "
                         "ORDER BY last_checked_at LIMIT ?", (cutoff, MAX_PER_RUN)).fetchall()
    checked = alerts = 0
    for w in due:
        try:
            res = await lookup(w["domain"])
            new = fingerprint(res)
        except Exception as exc:  # one domain never stops the run
            log.warning("domain check failed: %s", type(exc).__name__)
            continue
        old = json.loads(w["fingerprint"]) if w["fingerprint"] else None
        diff = changes(old, new) if old is not None else []
        merged = {**(old or {}), **new}
        with connect() as db:
            monitoring.ensure_schema(db)
            db.execute("UPDATE domain_watches SET last_checked_at=?, fingerprint=? WHERE id=?",
                       (now.isoformat(), json.dumps(merged, sort_keys=True), w["id"]))
            # A source may first respond days after the other sources. Its baseline is never an alert.
            baseline = [{"field": k, "before": None, "after": v} for k, v in sorted(new.items())
                        if k not in (old or {})]
            for kind, entries in (("baseline", baseline), ("changed", diff)):
                if not entries:
                    continue
                db.execute("INSERT INTO domain_watch_events (watch_id, at, kind, changes_json) VALUES (?,?,?,?)",
                           (w["id"], now.isoformat(), kind, json.dumps(entries, default=str)))
            if diff and disappeared(old, new):
                wb = ((res.get("wayback") or {}).get("data") or {}) if isinstance(res, dict) else {}
                db.execute("""INSERT OR IGNORE INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,
                              title,details_json,tx_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (str(uuid.uuid4()), w["tenant_id"], w["owner_user_id"], "domain:" + w["id"], "domain", w["domain"],
                            "domain_disappeared", monitoring.ALERT_TYPES["domain_disappeared"],
                            f"{w['domain']} no longer resolves"[:200],
                            json.dumps({"archived_snapshot": wb or None, "advice":
                                        "The site may have been taken down or moved. Preserve what you need now: save the archived "
                                        "snapshot and your earlier OSINT results to the case. A missing site is not proof of anything."},
                                       default=str),
                            "gone:" + now.date().isoformat(), now.isoformat(), now.isoformat()))
            if diff:
                key = hashlib.sha256(json.dumps(new, sort_keys=True).encode()).hexdigest()[:32]
                cur = db.execute("""INSERT OR IGNORE INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,
                                    title,details_json,tx_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                 (str(uuid.uuid4()), w["tenant_id"], w["owner_user_id"], "domain:" + w["id"], "domain", w["domain"],
                                  "domain_changed", monitoring.ALERT_TYPES["domain_changed"],
                                  f"{w['domain']} changed: {', '.join(c['field'] for c in diff)}"[:200],
                                  json.dumps({"changes": diff, "note": "Public OSINT change; check what it means before acting."}),
                                  key, now.isoformat(), now.isoformat()))
                alerts += cur.rowcount
        checked += 1
    return {"checked": checked, "alerts": alerts}


async def background_loop(first_delay: float = 300, tick_minutes: float = 60) -> None:
    if os.getenv("AMLPRO_DOMAIN_WATCH", "1") == "0":
        return
    await asyncio.sleep(first_delay)
    while True:
        try:
            await check_due()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("domain watch run failed: %s", type(exc).__name__)
        await asyncio.sleep(tick_minutes * 60)
