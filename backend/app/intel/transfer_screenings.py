"""Deposit and withdrawal screening (roadmap S7.21.03 and S7.21.04, KYT for a customer's incoming and outgoing transfers).

Deposit screening: the investigator gives the transaction and the customer's own receiving (deposit) address. AMLPro
reads the transaction from the network's public source, confirms that the deposit address actually receives funds in it,
and screens the addresses that sent those funds (the source of funds), including each sender's recent counterparties.
At most ``MAX_SOURCES`` senders are screened; when there are more, the result can never read "No Direct Match Found".

Withdrawal screening: before funds are sent, the destination address is screened with its recent counterparties and,
when the history could be read, indirect exposure within two hops.

Both reuse the address screening methodology (no new score). The transfer result is the most serious result among the
screened addresses, in the screening queue's order. A review is asked for when that result is a finding, when the
check was incomplete, or when a screened address or its direct counterparties carry a category the workspace review
policy always reviews (S7.17.01). AMLPro never credits, blocks or releases funds: "no review required" is not clearance.

Every screening is saved as an append-only record that only the investigator who ran it can list, and the screened
addresses also enter the address screening queue, so a finding is listed for review.
"""
import json
import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import audit, travel_rule
from app.auth import get_current_user
from app.chains.base import ChainError, NotSupported
from app.chains.registry import ALL_NETWORKS
from app.chains.validation import InvalidAddress
from app.db import connect
from app.entitlements import finish as finish_search, reserve as reserve_search
from app.intel.labels import norm
from app.intel.screening_queue import NO_FINDING, PRIORITY

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Address screening"])

MAX_SOURCES = 5
DEPOSIT_SCOPE = ("The addresses that sent funds to the deposit address in this transaction were screened against the "
                 "sanctions data and labelled intelligence in AMLPro, together with their most recent ~50 transfers. "
                 "Earlier hops of the funds were not traced.")
WITHDRAWAL_SCOPE = ("The destination address was screened against the sanctions data and labelled intelligence in AMLPro, "
                    "together with its most recent ~50 transfers and, when they could be read, paths within two hops.")
NOTE = ("A deposit or withdrawal screening result is a lead to review, not proof, and no direct match does not mean low "
        "risk. AMLPro does not credit, block or release funds; your own procedure decides.")
ACTION = {"deposit": ("Review before crediting this deposit.", "No review required by these checks or your policy. "
                      "This is not clearance."),
          "withdrawal": ("Review before releasing this withdrawal.", "No review required by these checks or your policy. "
                         "This is not clearance.")}


class DepositIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    tx_hash: str = Field(min_length=8, max_length=160)
    deposit_address: str = Field(min_length=1, max_length=256)


class WithdrawalIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=1, max_length=256)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS transfer_screenings (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, direction TEXT NOT NULL,
        network TEXT NOT NULL, address TEXT NOT NULL, address_key TEXT NOT NULL, tx_hash TEXT, status TEXT NOT NULL,
        review_required INTEGER NOT NULL,
        reasons_json TEXT NOT NULL, screened_json TEXT NOT NULL, received_json TEXT NOT NULL, truncated INTEGER NOT NULL,
        policy_version INTEGER, methodology_version TEXT NOT NULL, sanctions_snapshot_id TEXT, created_at TEXT NOT NULL, check_json TEXT
    )""")
    if "check_json" not in {r[1] for r in db.execute("PRAGMA table_info(transfer_screenings)")}:
        db.execute("ALTER TABLE transfer_screenings ADD COLUMN check_json TEXT")     # NULL: saved before the score was kept with the screening
    db.execute("""CREATE INDEX IF NOT EXISTS idx_transfer_screenings_owner
                  ON transfer_screenings(tenant_id,user_id,network,address_key,created_at)""")
    for action in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS transfer_screenings_no_{action.lower()}
                       BEFORE {action} ON transfer_screenings
                       BEGIN SELECT RAISE(ABORT, 'transfer screenings are append-only'); END""")


def deposit_sources(adapter, network: str, tx: dict, deposit_address: str) -> tuple[list[dict], list[str], list[dict]]:
    """What the deposit address received in ``tx`` and the distinct addresses that sent it.

    Returns (received per asset, sender addresses in first-seen order, invalid sender values). UTXO transfers carry all
    input addresses, so every input is a sender. The deposit address itself and coinbase are never senders.
    """
    key = norm(network, deposit_address)
    received: dict = {}
    senders, seen, invalid = [], set(), []
    for item in tx.get("transfers") or []:
        if not isinstance(item, dict):
            continue
        to = item.get("to_address")
        if not isinstance(to, str) or norm(network, to) != key:
            continue
        candidates = item.get("input_addresses") or [item.get("from_address")]
        external = [c for c in candidates if isinstance(c, str) and c and c != "coinbase" and norm(network, c) != key]
        if not external and candidates and all(isinstance(c, str) and norm(network, c) == key for c in candidates):
            continue  # a transfer from the deposit address to itself is not a deposit
        asset = (item.get("asset") or "?", item.get("contract"))
        try:
            amount = Decimal(str(item.get("amount")))
        except (InvalidOperation, ValueError):
            amount = None
        current = received.get(asset, Decimal(0))
        received[asset] = None if amount is None or current is None else current + amount
        for raw in external:
            value = raw.strip()
            try:
                normalized = adapter.validate(value)
            except (InvalidAddress, ValueError) as exc:
                invalid.append({"address": value, "reason": str(exc)})
                continue
            if norm(network, normalized) not in seen:
                seen.add(norm(network, normalized))
                senders.append(normalized)
    rows = [{"asset": asset, "contract": contract, "amount": None if total is None else format(total.normalize(), "f")}
            for (asset, contract), total in received.items()]
    return rows, senders, invalid


def _categories(result: dict) -> set[str]:
    found = {label.get("category") for label in result.get("labels") or []}
    for item in result.get("direct_exposure") or []:
        found |= {label.get("category") for label in item.get("labels") or []}
        if item.get("sanctions") == "Confirmed sanctions address match":
            found.add("sanctioned")
    if (result.get("sanctions") or {}).get("classification") == "Confirmed sanctions address match":
        found.add("sanctioned")
    return {c for c in found if c}


def decide(direction: str, results: list[dict], truncated: bool, policy: dict) -> dict:
    """The transfer result and whether a person should review it. Never cleaner than the evidence allows."""
    from app.intel import transaction_screenings
    result = transaction_screenings.overall(results, truncated)
    if truncated:
        result["reasons"] = [r.replace("participant limit", "sender limit").replace("participants", "senders")
                             for r in result["reasons"]]
    rank = PRIORITY.get(result["status"], 4)
    review = []
    if rank < NO_FINDING:
        review.append(f"The result is '{result['status']}'." if result["status"] != "Insufficient Data"
                      else "The check was incomplete, so it cannot show that nothing was found.")
    always = set(policy.get("always_review") or [])
    hit = sorted(set().union(*(_categories(r) for r in results)) & always) if results else []
    if hit:
        review.append("Categories your review policy always reviews: " + ", ".join(hit) + ".")
    return {**result, "review_required": bool(review), "review_reasons": review,
            "action": ACTION[direction][0 if review else 1], "policy_version": policy.get("version"),
            "policy_jurisdiction": policy.get("jurisdiction")}


def _policy(user: dict) -> dict:
    from app import policy_templates
    with connect() as db:
        return policy_templates.current(db, user.get("tenant_id", "default"))


def leading_check(results: list[dict]) -> dict | None:
    """The score and exposure of the address that matters most: the most serious result first, then the higher score."""
    with_check = [r for r in results if r.get("check")]
    if not with_check:
        return None
    first = min(with_check, key=lambda r: (PRIORITY.get(r["status"], 4), -(r["check"]["score"] or 0)))
    return {"address": first["address"], "one_of": len(results), **first["check"]}


def _save(direction: str, response: dict, user: dict, methodology_version: str) -> str:
    from app.intel import advanced
    results = response["results"]
    sample = (response.get("check") or {}).pop("_sample", None)
    from app.intel.transaction_screenings import participant_evidence
    screened, snapshot, mixed = participant_evidence(results, MAX_SOURCES)
    reasons = response["overall"]["reasons"] + response["overall"]["review_reasons"]
    if mixed:
        reasons.append("OFAC snapshot coverage varied across senders. Review each saved sender.")
    record_id = str(uuid.uuid4())
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO transfer_screenings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            record_id, str(user.get("tenant_id") or "default"), str(user["id"]), direction, response["network"],
            response["address"], norm(response["network"], response["address"]), response.get("tx_hash"), response["overall"]["status"],
            int(response["overall"]["review_required"]),
            json.dumps(reasons),
            json.dumps(screened),
            json.dumps(response.get("received") or []), int(bool(response.get("senders_truncated"))),
            response["overall"]["policy_version"], methodology_version, snapshot, _now(), json.dumps(response["check"]) if response.get("check") else None))
        advanced.keep(db, record_id, user, sample)
    return record_id


def _finish(direction: str, response: dict, user: dict) -> dict:
    """Save the screening and its addresses to the queue; a save failure never hides or fails the result."""
    from app.intel import advanced, screening, screening_queue
    try:
        response["saved"] = {"status": "saved", "id": _save(direction, response, user, screening.METHODOLOGY)}
        screening_queue.record(response["results"], user, screening.METHODOLOGY)
    except Exception:
        logger.exception("%s screening could not be saved", direction)
        response["saved"] = {"status": "unavailable",
                             "warning": f"This {direction} screening could not be saved to your screening history or queue."}
    advanced.detach([*response["results"], response])
    return response


@router.post("/deposit")
async def screen_deposit(payload: DepositIn, user=Depends(get_current_user)):
    """Screen the senders of one deposit to the customer's deposit address (source of funds)."""
    from app.intel import screening
    if payload.network not in screening.ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    adapter = screening.get_adapter(payload.network)
    try:
        deposit_address = adapter.validate(payload.deposit_address.strip())
    except (InvalidAddress, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Deposit address: {exc}") from exc
    reservation = reserve_search(user, "transaction_searches")
    try:
        try:
            tx = await adapter.transaction(payload.tx_hash.strip())
        except NotSupported as exc:
            raise HTTPException(status_code=501, detail={"code": "not_supported", "message": str(exc)}) from exc
        except ChainError as exc:
            raise HTTPException(status_code=502, detail={"code": "provider_error",
                                "message": "The configured transaction provider could not retrieve this transaction."}) from exc
        except (InvalidAddress, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        received, senders, invalid = deposit_sources(adapter, payload.network, tx, deposit_address)
        if not received:
            raise HTTPException(status_code=422, detail="The deposit address does not receive funds in this transaction "
                                "according to the transaction source. Check the network, hash and address.")
        truncated = len(senders) > MAX_SOURCES
        results = []
        for address in senders[:MAX_SOURCES]:
            results.append(await screening.screen_one(payload.network, address, adapter, check_exposure=True, include_indirect=False, tenant_id=user.get("tenant_id", "default"),
                                                      pages=2 if len(senders) == 1 else 1, with_check=True, purpose="received"))
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    overall = decide("deposit", results, truncated, _policy(user))
    if not senders:
        overall["reasons"].append("No sending address could be identified (for example a newly minted coin or a "
                                  "transfer the source does not attribute).")
    audit.record_standalone("screening.deposit_run", actor=user, target_type="transaction",
                            target_id=f"{payload.network}:{payload.tx_hash}"[:180],
                            details={"senders_screened": len(results), "status": overall["status"],
                                     "review_required": overall["review_required"]})
    response = {"direction": "deposit", "network": payload.network, "address": deposit_address,
                "tx_hash": tx.get("tx_hash") or payload.tx_hash.strip(),
                "transaction": {k: tx.get(k) for k in ("timestamp", "block", "status", "source", "source_url")},
                "received": received, "senders_found": len(senders), "senders_truncated": truncated,
                "invalid_senders": invalid, "results": results, "check": leading_check(results), "overall": overall, "scope": DEPOSIT_SCOPE, "note": NOTE,
                "travel_rule": travel_rule.reference(overall.get("policy_jurisdiction"))}
    return _finish("deposit", response, user)


@router.post("/withdrawal")
async def screen_withdrawal(payload: WithdrawalIn, user=Depends(get_current_user)):
    """Screen the destination of a withdrawal before funds are sent."""
    from app.intel import screening
    if payload.network not in screening.ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    adapter = screening.get_adapter(payload.network)
    try:
        address = adapter.validate(payload.address.strip())
    except (InvalidAddress, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Destination address: {exc}") from exc
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await screening.screen_one(payload.network, address, adapter, check_exposure=True,
                                            include_indirect=True, tenant_id=user.get("tenant_id", "default"), pages=2, with_check=True, purpose="sending")
    except BaseException:
        finish_search(reservation, False)
        raise
    # A provider-history outage gives an explicit Insufficient Data result; do not charge for it.
    finish_search(reservation, result["freshness"]["transactions_retrieved_at"] is not None)
    overall = decide("withdrawal", [result], False, _policy(user))
    audit.record_standalone("screening.withdrawal_run", actor=user, target_type="network", target_id=payload.network,
                            details={"status": overall["status"], "review_required": overall["review_required"]})
    response = {"direction": "withdrawal", "network": payload.network, "address": address, "tx_hash": None,
                "results": [result], "check": leading_check([result]), "overall": overall, "scope": WITHDRAWAL_SCOPE, "note": NOTE,
                "travel_rule": travel_rule.reference(overall.get("policy_jurisdiction"))}
    return _finish("withdrawal", response, user)


@router.get("/transfer/history")
def transfer_history(direction: Literal["deposit", "withdrawal"] | None = None,
                     network: str | None = Query(default=None, min_length=2, max_length=40),
                     address: str | None = Query(default=None, min_length=1, max_length=256),
                     limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0, le=100_000),
                     user=Depends(get_current_user)):
    """This investigator's saved deposit and withdrawal screenings, newest first. No provider is called."""
    if network is not None and network not in ALL_NETWORKS:
        raise HTTPException(status_code=404, detail="Unsupported network")
    if address is not None and network is None:
        raise HTTPException(status_code=422, detail="Choose the network of the address")
    where, params = ["tenant_id=?", "user_id=?"], [str(user.get("tenant_id") or "default"), str(user["id"])]
    key = norm(network, address) if address is not None else None
    for column, value in (("direction", direction), ("network", network), ("address_key", key)):
        if value is not None:
            where.append(f"{column}=?")
            params.append(value)
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(f"""SELECT * FROM transfer_screenings WHERE {' AND '.join(where)}
                              ORDER BY created_at DESC,rowid DESC LIMIT ? OFFSET ?""", (*params, limit + 1, offset)).fetchall()
    page = rows[:limit]
    items = [{"id": r["id"], "direction": r["direction"], "network": r["network"], "address": r["address"],
              "tx_hash": r["tx_hash"], "status": r["status"], "review_required": bool(r["review_required"]),
              "reasons": json.loads(r["reasons_json"]), "screened": json.loads(r["screened_json"]),
              "received": json.loads(r["received_json"]), "senders_truncated": bool(r["truncated"]),
              "policy_version": r["policy_version"], "methodology_version": r["methodology_version"],
              "sanctions_snapshot_id": r["sanctions_snapshot_id"], "screened_at": r["created_at"]} for r in page]
    return {"items": items, "truncated": len(rows) > limit, "offset": offset, "limit": limit, "note": NOTE}
