"""Saved transaction screenings and the transaction-level result (roadmap S7.21.02, transaction KYT).

Every transaction screening an investigator runs is saved as an append-only record that only that investigator can list.
The transaction-level result is the most serious participant result, in the screening queue's review order; it adds no
score of its own. Two rules keep it from reading as clean when it is not:

- when the participant cap was reached, some participants were not screened, so "No Direct Match Found" becomes
  "Insufficient Data";
- the participants' own transactions are not read (no exposure check), and every saved record says so.

The screened participant addresses are also saved to the address screening queue as incomplete screenings, so a
participant with a finding appears for review and a transaction screening can never clear an earlier address finding.
"""
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.chains.registry import ALL_NETWORKS
from app.db import connect
from app.intel.sanctions import match_sources
from app.intel.screening_queue import NO_FINDING, PRIORITY

router = APIRouter(tags=["Address screening"])

SCOPE = ("Each participant was checked against the sanctions data and labelled intelligence in AMLPro. The participants' "
         "own transactions were not read, so exposure through earlier or later transfers is not covered.")
NOTE = ("A transaction screening result is a lead to review, not proof, and no direct match does not mean low risk. "
        "It does not establish ownership or intent.")
MAX_PARTICIPANTS_STORED = 25
UNFINISHED = PRIORITY["Insufficient Data"]  # results ranked above this are findings


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def tx_key(tx_hash: str) -> str:
    """Hex hashes compare without case; other formats (for example base58 signatures) are case-sensitive."""
    value = tx_hash.strip()
    return value.lower() if value[:2].lower() == "0x" else value


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS transaction_screenings (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, network TEXT NOT NULL,
        tx_hash TEXT NOT NULL, tx_key TEXT NOT NULL, status TEXT NOT NULL, reasons_json TEXT NOT NULL,
        counts_json TEXT NOT NULL, participants_json TEXT NOT NULL, participants_truncated INTEGER NOT NULL,
        invalid_count INTEGER NOT NULL, methodology_version TEXT NOT NULL, sanctions_snapshot_id TEXT,
        transaction_source TEXT, created_at TEXT NOT NULL, check_json TEXT
    )""")
    if "check_json" not in {r[1] for r in db.execute("PRAGMA table_info(transaction_screenings)")}:
        db.execute("ALTER TABLE transaction_screenings ADD COLUMN check_json TEXT")     # NULL: saved before the score was kept with the screening
    db.execute("""CREATE INDEX IF NOT EXISTS idx_transaction_screenings_owner
                  ON transaction_screenings(tenant_id,user_id,network,tx_key,created_at)""")
    for action in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS transaction_screenings_no_{action.lower()}
                       BEFORE {action} ON transaction_screenings
                       BEGIN SELECT RAISE(ABORT, 'transaction screenings are append-only'); END""")


def overall(results: list[dict], participants_truncated: bool, transfers_unknown: bool = False,
            documented: dict | None = None) -> dict:
    """The transaction-level result: the most serious participant result, never cleaner than the evidence allows."""
    if not results:
        return {"status": "Insufficient Data", "reasons": ["No participant could be screened."]}
    worst = min(results, key=lambda r: PRIORITY.get(r.get("status"), 4))
    status = worst.get("status") if worst.get("status") in PRIORITY else "Suspicious / Under Review"
    flagged = sum(PRIORITY.get(r.get("status"), 4) < UNFINISHED for r in results)
    reasons = []
    if PRIORITY[status] < UNFINISHED:
        reasons.append(f"{flagged} of {len(results)} screened participant(s) have a finding; the most serious is "
                       f"'{status}'.")
    if participants_truncated:
        reasons.append("The participant limit was reached, so some participants were not screened.")
        if PRIORITY[status] >= NO_FINDING:
            status = "Insufficient Data"
    if documented:
        reasons.append(f"A public analysis by {documented['source']} describes this transaction as part of an attack: "
                       f"{documented['incident']} ({documented['date']}).")
        if PRIORITY[status] > PRIORITY["High-Risk Exposure"]:
            status = "High-Risk Exposure"
    if transfers_unknown:
        reasons.append("The transfers of this transaction could not be read, so some participants may be missing.")
        if PRIORITY[status] >= NO_FINDING:
            status = "Insufficient Data"
    if status == "Insufficient Data" and not participants_truncated and not transfers_unknown:
        reasons.append("Key data was unavailable for at least one participant, so a 'no match' result cannot be given.")
    if status == "No Direct Match Found":
        reasons.append(f"None of the {len(results)} screened participants matched.")
    return {"status": status, "reasons": reasons}


def participant_evidence(results: list[dict], limit: int) -> tuple[list[dict], str | None, bool]:
    """Retain per-address sources and report a shared OFAC ID only if every result agrees."""
    participants = []
    snapshots = set()
    for result in results:
        evidence = result.get("sanctions") or {}
        version = (evidence.get("dataset_version") or {}).get("id")
        snapshots.add(version)
        if len(participants) < limit:
            participants.append({"address": result["address"], "status": result["status"],
                                 "ofac_snapshot_id": version, "match_sources": match_sources(evidence)})
    snapshot = next(iter(snapshots)) if len(snapshots) == 1 else None
    return participants, snapshot, len(snapshots) > 1


def record(response: dict, user: dict, methodology_version: str) -> str:
    """Save one transaction screening for the investigator who ran it. Returns the record id."""
    results = response["results"]
    participants, snapshot, mixed = participant_evidence(results, MAX_PARTICIPANTS_STORED)
    reasons = list(response["overall"]["reasons"])
    if mixed:
        reasons.append("OFAC snapshot coverage varied across participants. Review each saved participant.")
    record_id = str(uuid.uuid4())
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO transaction_screenings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            record_id, str(user.get("tenant_id") or "default"), str(user["id"]), response["network"],
            response["tx_hash"], tx_key(response["tx_hash"]), response["overall"]["status"],
            json.dumps(reasons), json.dumps({k: v for k, v in response["counts"].items() if v}),
            json.dumps(participants),
            int(bool(response["addresses_truncated"])), len(response["invalid_addresses"]), methodology_version,
            snapshot, (response.get("transaction") or {}).get("source"), _now(), json.dumps(response["check"]) if response.get("check") else None))
    return record_id


def _view(row) -> dict:
    return {"id": row["id"], "network": row["network"], "tx_hash": row["tx_hash"], "status": row["status"],
            "reasons": json.loads(row["reasons_json"]), "counts": json.loads(row["counts_json"]),
            "participants": json.loads(row["participants_json"]),
            "participants_truncated": bool(row["participants_truncated"]), "invalid_participants": row["invalid_count"],
            "methodology_version": row["methodology_version"], "sanctions_snapshot_id": row["sanctions_snapshot_id"],
            "transaction_source": row["transaction_source"], "screened_at": row["created_at"], "scope": SCOPE}


@router.get("/transaction/history")
def transaction_history(network: str | None = Query(default=None, min_length=2, max_length=40),
                        tx_hash: str | None = Query(default=None, min_length=8, max_length=160),
                        limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0, le=100_000),
                        user=Depends(get_current_user)):
    """This investigator's saved transaction screenings, newest first. Reads saved records only; no provider is called."""
    if network is not None and network not in ALL_NETWORKS:
        raise HTTPException(status_code=404, detail="Unsupported network")
    if tx_hash is not None and network is None:
        raise HTTPException(status_code=422, detail="Choose the network of the transaction")
    where, params = ["tenant_id=?", "user_id=?"], [str(user.get("tenant_id") or "default"), str(user["id"])]
    if network is not None:
        where.append("network=?")
        params.append(network)
    if tx_hash is not None:
        where.append("tx_key=?")
        params.append(tx_key(tx_hash))
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(f"""SELECT * FROM transaction_screenings WHERE {' AND '.join(where)}
                              ORDER BY created_at DESC,rowid DESC LIMIT ? OFFSET ?""",
                          (*params, limit + 1, offset)).fetchall()
    return {"items": [_view(r) for r in rows[:limit]], "truncated": len(rows) > limit, "offset": offset, "limit": limit,
            "scope": SCOPE, "note": NOTE}
