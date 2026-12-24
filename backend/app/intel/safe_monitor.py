"""Read-only Safe (multisig) monitoring (issue #142).

What this module does
* Reads a Safe's configuration (owners, threshold, nonce, version, modules, guard) and its
  multisig transaction queue/history from the Safe Transaction Service, a public read API.
* Classifies every transaction's lifecycle: proposed -> awaiting execution -> executed
  (success/failed), or replaced (an unexecuted proposal whose nonce was already used).
* Decodes calldata with AMLPro's own selector table (independent of the provider's decoding,
  which is shown separately and labelled as provider-supplied), including MultiSend batches.
* Flags review points with evidence: delegatecalls, owner/threshold/module/guard/fallback/
  singleton changes, token approvals, and recipients/spenders that match the sanctions dataset.
* Polls watched Safes and raises alerts into the existing monitoring alert lifecycle
  (acknowledge, assign, resolve, open case).

What it never does
* It never signs, confirms, proposes, executes, rejects or simulates a Safe transaction, and it
  holds no keys. Every request is an HTTP GET.
* It does not claim parity with any commercial Safe monitor; the coverage note says what is read.
"""
import json
import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainAdapter, ChainError, NotFound, now_iso
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/intel/safe", tags=["Safe multisig monitoring"])
METHODOLOGY = "safe-monitor-0.1"

# network id -> (legacy per-network host, EIP-3770 short name used by api.safe.global)
SAFE_NETWORKS = {
    "ethereum": ("https://safe-transaction-mainnet.safe.global", "eth"),
    "bnb-smart-chain": ("https://safe-transaction-bsc.safe.global", "bnb"),
    "polygon": ("https://safe-transaction-polygon.safe.global", "pol"),
    "arbitrum-one": ("https://safe-transaction-arbitrum.safe.global", "arb1"),
    "optimism": ("https://safe-transaction-optimism.safe.global", "oeth"),
    "avalanche-c": ("https://safe-transaction-avalanche.safe.global", "avax"),
    "base": ("https://safe-transaction-base.safe.global", "base"),
}

COVERAGE = ("Read-only. Data comes from the Safe Transaction Service, which only knows transactions that were proposed "
            "through it; proposals shared elsewhere (other UIs, direct signature collection) are not visible until executed. "
            "Monitoring is polling, not real-time. AMLPro never signs, proposes or executes Safe transactions.")

MAX_TX_PAGE = 50
MAX_MULTISEND_CALLS = 50
MAX_CALLDATA_BYTES = 128 * 1024
UNLIMITED_APPROVAL = 2 ** 255

# Functions AMLPro decodes itself. Selectors are computed from the canonical signatures.
_SIGNATURES = {
    "addOwnerWithThreshold(address,uint256)": ("owner_added", ["owner", "threshold"]),
    "removeOwner(address,address,uint256)": ("owner_removed", ["prevOwner", "owner", "threshold"]),
    "swapOwner(address,address,address)": ("owner_swapped", ["prevOwner", "oldOwner", "newOwner"]),
    "changeThreshold(uint256)": ("threshold_changed", ["threshold"]),
    "enableModule(address)": ("module_enabled", ["module"]),
    "disableModule(address,address)": ("module_disabled", ["prevModule", "module"]),
    "setGuard(address)": ("guard_changed", ["guard"]),
    "setFallbackHandler(address)": ("fallback_handler_changed", ["handler"]),
    "changeMasterCopy(address)": ("singleton_changed", ["masterCopy"]),
    "approve(address,uint256)": ("token_approval", ["spender", "amount"]),
    "setApprovalForAll(address,bool)": ("nft_approval_for_all", ["operator", "approved"]),
    "transfer(address,uint256)": ("token_transfer", ["to", "amount"]),
    "transferFrom(address,address,uint256)": ("token_transfer_from", ["from", "to", "amount"]),
    "multiSend(bytes)": ("multisend", ["transactions"]),
}
SELECTORS = {function_selector(sig): (sig, kind, names) for sig, (kind, names) in _SIGNATURES.items()}
GOVERNANCE_KINDS = {"owner_added", "owner_removed", "owner_swapped", "threshold_changed", "module_enabled",
                    "module_disabled", "guard_changed", "fallback_handler_changed", "singleton_changed"}


class SafeDecodeError(ValueError):
    pass


# ------------------------------------------------------------------ address helpers

def to_checksum(address: str) -> str:
    """EIP-55 checksum encoding (the Safe Transaction Service expects checksummed addresses)."""
    a = address.lower().replace("0x", "")
    digest = keccak256(a.encode("ascii")).hex()
    return "0x" + "".join(c.upper() if c.isalpha() and int(digest[i], 16) >= 8 else c for i, c in enumerate(a))


def _norm(address: str | None) -> str | None:
    return to_checksum(address) if isinstance(address, str) and len(address) == 42 and address.startswith("0x") else address


def _check_network(network: str) -> str:
    if network not in SAFE_NETWORKS:
        raise HTTPException(status_code=404, detail=f"Safe monitoring is not available for {network}. "
                                                    f"Supported: {', '.join(SAFE_NETWORKS)}")
    return network


def _check_address(network: str, address: str) -> str:
    try:
        return to_checksum(validate(network, address))
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# ------------------------------------------------------------------ calldata decoding (provider-independent)

def _word(data: bytes, index: int) -> bytes:
    start = index * 32
    if start + 32 > len(data):
        raise SafeDecodeError("calldata is shorter than its ABI signature requires")
    return data[start:start + 32]


def _addr(word: bytes) -> str:
    if any(word[:12]):
        raise SafeDecodeError("address argument has non-zero high bytes")
    return to_checksum("0x" + word[12:].hex())


def _parse_hex(data: str | None) -> bytes:
    if data in (None, "", "0x"):
        return b""
    if not isinstance(data, str) or not data.startswith("0x") or len(data) % 2:
        raise SafeDecodeError("calldata is not 0x-prefixed even-length hex")
    if (len(data) - 2) // 2 > MAX_CALLDATA_BYTES:
        raise SafeDecodeError("calldata exceeds the decoding size limit")
    try:
        return bytes.fromhex(data[2:])
    except ValueError as exc:
        raise SafeDecodeError("calldata is not valid hex") from exc


def iter_multisend(payload: bytes):
    """MultiSend packs each call as operation(1) | to(20) | value(32) | dataLength(32) | data.
    Yields (operation, to, value, data); raises SafeDecodeError at the first entry that does not fit."""
    count, i = 0, 0
    while i < len(payload):
        if count >= MAX_MULTISEND_CALLS:
            raise SafeDecodeError(f"MultiSend batch has more than {MAX_MULTISEND_CALLS} calls")
        if i + 85 > len(payload):
            raise SafeDecodeError("MultiSend entry is truncated")
        operation = payload[i]
        if operation not in (0, 1):
            raise SafeDecodeError("MultiSend entry has an unknown operation byte")
        to = to_checksum("0x" + payload[i + 1:i + 21].hex())
        value = int.from_bytes(payload[i + 21:i + 53], "big")
        length = int.from_bytes(payload[i + 53:i + 85], "big")
        if i + 85 + length > len(payload):
            raise SafeDecodeError("MultiSend entry data length exceeds the batch")
        yield operation, to, value, payload[i + 85:i + 85 + length]
        count += 1
        i += 85 + length


def _unpack_multisend(payload: bytes, depth: int) -> list[dict]:
    return [decode_call(to, value, "0x" + data.hex(), operation, depth=depth + 1)
            for operation, to, value, data in iter_multisend(payload)]


def decode_call(to: str | None, value, data: str | None, operation: int = 0, depth: int = 0) -> dict:
    """Decode one Safe call. Unknown selectors are reported as unknown, never guessed."""
    result = {"to": _norm(to), "value_wei": str(int(value or 0)), "operation": "delegatecall" if operation == 1 else "call",
              "selector": None, "method": None, "kind": "native_transfer", "args": {}, "decoded_by": "amlpro-selector-table"}
    try:
        raw = _parse_hex(data)
    except SafeDecodeError as exc:
        return {**result, "kind": "malformed", "error": str(exc)}
    if not raw:
        result["kind"] = "native_transfer" if int(value or 0) else "empty_call"
        return result
    if len(raw) < 4:
        return {**result, "kind": "malformed", "error": "calldata shorter than a function selector"}
    selector = "0x" + raw[:4].hex()
    result["selector"] = selector
    known = SELECTORS.get(selector)
    if not known:
        return {**result, "kind": "unknown_function"}
    signature, kind, names = known
    result.update(method=signature.split("(")[0], kind=kind)
    body = raw[4:]
    try:
        if kind == "multisend":
            if depth > 0:
                raise SafeDecodeError("nested MultiSend is not decoded")
            offset = int.from_bytes(_word(body, 0), "big")
            if offset % 32 or offset + 32 > len(body):
                raise SafeDecodeError("MultiSend bytes offset is invalid")
            length = int.from_bytes(body[offset:offset + 32], "big")
            payload = body[offset + 32:offset + 32 + length]
            if len(payload) != length:
                raise SafeDecodeError("MultiSend bytes length exceeds the calldata")
            result["calls"] = _unpack_multisend(payload, depth)
            return result
        args = {}
        types = signature[signature.index("(") + 1:-1].split(",")
        for index, (name, typ) in enumerate(zip(names, types)):
            word = _word(body, index)
            if typ == "address":
                args[name] = _addr(word)
            elif typ == "bool":
                n = int.from_bytes(word, "big")
                if n not in (0, 1):
                    raise SafeDecodeError("bool argument is not 0 or 1")
                args[name] = bool(n)
            else:
                args[name] = str(int.from_bytes(word, "big"))
        result["args"] = args
    except SafeDecodeError as exc:
        return {**result, "kind": "malformed", "error": str(exc)}
    return result


def _flatten(call: dict) -> list[dict]:
    return [call] + [c for sub in call.get("calls", []) for c in _flatten(sub)]


# ------------------------------------------------------------------ lifecycle + findings

UNKNOWN_STATES = {"execution_outcome_unknown", "status_unknown"}
EXECUTION_ALERTS = {"executed_success": "safe_executed", "executed_failed": "safe_execution_failed"}


def valid_confirmations(tx: dict, owners: list[str] | None) -> int:
    """Confirmations that can still count. Safe.checkNSignatures rejects a signer that is no longer an owner."""
    confirmations = [c for c in (tx.get("confirmations") or []) if isinstance(c, dict)]
    if owners is None:
        return len(confirmations)
    current = {o for o in owners if o}
    return len({_norm(c.get("owner")) for c in confirmations if _norm(c.get("owner")) in current})


def lifecycle(tx: dict, safe_nonce: int | None, safe_threshold: int | None = None,
              owners: list[str] | None = None) -> str:
    """Safe.execTransaction checks signatures against the threshold and owners at execution time, so a pending
    transaction is measured against the Safe's current threshold and owners when they are known, not against the
    threshold recorded when it was proposed."""
    executed = tx.get("isExecuted")
    if executed is True:
        success = tx.get("isSuccessful")
        if not isinstance(success, bool):
            return "execution_outcome_unknown"
        return "executed_success" if success else "executed_failed"
    if executed is not False:
        return "status_unknown"
    nonce = _int(tx.get("nonce"))
    if safe_nonce is not None and nonce is not None and nonce < safe_nonce:
        return "replaced"   # another transaction with this nonce was executed; this one can no longer run
    confirmations = valid_confirmations(tx, owners)
    required = safe_threshold if safe_threshold is not None else _int(tx.get("confirmationsRequired"))
    if required is not None and confirmations >= required:
        return "awaiting_execution"
    return "proposed"


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def findings_for(safe_address: str, call: dict, screen=None) -> list[dict]:
    """Review points with the evidence that triggered each one. ``screen(address)`` returns a sanctions result."""
    out = []
    safe_cs = to_checksum(safe_address)
    for c in _flatten(call):
        where = {"to": c["to"], "selector": c["selector"], "method": c["method"]}
        if c["kind"] == "malformed":
            out.append({"code": "malformed_calldata", "severity": "high", "evidence": {**where, "error": c.get("error")},
                        "explanation": "Calldata could not be decoded against its own signature; review the raw data."})
        if c["operation"] == "delegatecall":
            if c["kind"] == "multisend":
                out.append({"code": "delegatecall_multisend", "severity": "medium", "evidence": where,
                            "explanation": "Delegatecall into a MultiSend-shaped contract. Normal for batches, but confirm "
                                           "the target is an official Safe MultiSend deployment for this chain."})
            else:
                out.append({"code": "delegatecall", "severity": "high", "evidence": where,
                            "explanation": "Delegatecall runs foreign code with the Safe's own storage and funds."})
        if c["kind"] in GOVERNANCE_KINDS:
            severity = "high" if c["to"] == safe_cs else "medium"
            out.append({"code": f"governance_{c['kind']}", "severity": severity, "evidence": {**where, "args": c["args"]},
                        "explanation": "Changes who controls the Safe or how it executes." if c["to"] == safe_cs else
                                       "Governance-style call sent to a contract other than this Safe."})
        if c["kind"] == "token_approval":
            unlimited = int(c["args"].get("amount", "0")) >= UNLIMITED_APPROVAL
            out.append({"code": "token_approval_unlimited" if unlimited else "token_approval",
                        "severity": "high" if unlimited else "medium", "evidence": {**where, "args": c["args"]},
                        "explanation": "Authorises a spender to move this token from the Safe."})
        if c["kind"] == "nft_approval_for_all" and c["args"].get("approved"):
            out.append({"code": "nft_approval_for_all", "severity": "high", "evidence": {**where, "args": c["args"]},
                        "explanation": "Authorises an operator to move every NFT of this collection held by the Safe."})
        if screen:
            for role, addr in _counterparties(c):
                result = screen(addr)
                if result and result.get("classification") in ("Confirmed sanctions address match", "Potential match"):
                    out.append({"code": "sanctions_counterparty", "severity": "critical" if result["confirmed"] else "high",
                                "evidence": {**where, "role": role, "address": addr,
                                             "classification": result["classification"]},
                                "explanation": "A recipient, spender or operator matches the sanctions dataset."})
    return out


def _counterparties(call: dict) -> list[tuple[str, str]]:
    parties = []
    if call["to"] and call["kind"] in ("native_transfer", "unknown_function", "empty_call"):
        parties.append(("call_target", call["to"]))
    for role in ("to", "spender", "operator", "owner", "newOwner"):
        if isinstance(call["args"].get(role), str):
            parties.append((role, call["args"][role]))
    return parties


# ------------------------------------------------------------------ Safe Transaction Service client

class SafeService(ChainAdapter):
    """Thin read-only client. Reuses the shared HTTP layer (pacing, retries, typed errors)."""
    family = "EVM"
    min_interval = 0.35

    def __init__(self, network: str):
        self.network = network
        legacy, short = SAFE_NETWORKS[network]
        self.env_url = "AMLPRO_SAFE_TX_SERVICE_URL_" + network.upper().replace("-", "_")
        self.api_key_env = "AMLPRO_SAFE_API_KEY"
        super().__init__()
        if not os.getenv(self.env_url, "").strip():
            self.base_url = f"https://api.safe.global/tx-service/{short}" if self.api_key else legacy
        self.id = network
        self.sources = [{"name": "Safe Transaction Service", "url": self.base_url, "type": "public API",
                         "notes": "Optional AMLPRO_SAFE_API_KEY for the api.safe.global gateway"}]

    def headers(self) -> dict:
        h = super().headers()
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    async def about(self) -> dict:
        return await self.request("GET", f"{self.base_url}/api/v1/about/", cache=False)

    async def safe_info(self, safe: str) -> dict:
        return await self.request("GET", f"{self.base_url}/api/v1/safes/{safe}/", cache=False)

    async def creation(self, safe: str) -> dict:
        return await self.request("GET", f"{self.base_url}/api/v1/safes/{safe}/creation/")

    async def transactions(self, safe: str, limit: int, offset: int = 0) -> dict:
        return await self.request("GET", f"{self.base_url}/api/v1/safes/{safe}/multisig-transactions/",
                                  params={"limit": limit, "offset": offset, "ordering": "-nonce"}, cache=False)


def _service(network: str) -> SafeService:
    return SafeService(network)


def _screener(db, network: str):
    from app.intel import sanctions
    if not sanctions.dataset_available(db):
        return None, "Sanctions dataset not loaded; counterparties were not screened."
    cache = {}

    def screen(address: str):
        if address not in cache:
            cache[address] = sanctions.screen_address(db, network, address)
        return cache[address]
    return screen, None


async def inspect(network: str, safe: str, limit: int = 20, offset: int = 0, db=None) -> dict:
    service = _service(network)
    try:
        info = await service.safe_info(safe)
    except NotFound:
        raise HTTPException(status_code=404, detail="No Safe found at this address on this network "
                                                    "(the Safe Transaction Service does not index it).")
    page = await service.transactions(safe, limit, offset)
    if not isinstance(info, dict) or not isinstance(page, dict) or not isinstance(page.get("results"), list):
        raise HTTPException(status_code=502, detail="Safe Transaction Service returned an unexpected response shape")
    safe_nonce = _int(info.get("nonce"))
    owners = [_norm(o) for o in info.get("owners") or []]
    threshold = _int(info.get("threshold"))
    screen, screening_note = (None, "Sanctions screening skipped.")
    if db is not None:
        screen, screening_note = _screener(db, network)
    txs = []
    for tx in page["results"]:
        if not isinstance(tx, dict):
            continue
        call = decode_call(tx.get("to"), tx.get("value"), tx.get("data"), _int(tx.get("operation")) or 0)
        state = lifecycle(tx, safe_nonce, threshold, owners if info.get("owners") is not None else None)
        recorded = _int(tx.get("confirmationsRequired"))
        signer_note = None
        if state in ("proposed", "awaiting_execution"):
            valid = valid_confirmations(tx, owners if info.get("owners") is not None else None)
            stale = len([c for c in (tx.get("confirmations") or []) if isinstance(c, dict)]) - valid
            notes = []
            if threshold is not None and recorded is not None and recorded != threshold:
                notes.append(f"The Safe threshold is now {threshold}; this proposal recorded {recorded}. "
                             f"Execution needs {threshold} valid owner signatures.")
            if stale > 0:
                notes.append(f"{stale} confirmation(s) came from addresses that are no longer owners and cannot count.")
            signer_note = " ".join(notes) or None
        txs.append({
            "safe_tx_hash": tx.get("safeTxHash"), "nonce": _int(tx.get("nonce")), "state": state,
            "threshold_note": signer_note,
            "to": _norm(tx.get("to")), "value_wei": str(_int(tx.get("value")) or 0),
            "operation": call["operation"], "confirmations": [
                {"owner": _norm(c.get("owner")), "submitted_at": c.get("submissionDate")}
                for c in (tx.get("confirmations") or []) if isinstance(c, dict)],
            "confirmations_required": _int(tx.get("confirmationsRequired")),
            "proposer": _norm(tx.get("proposer")), "submitted_at": tx.get("submissionDate"),
            "executed_at": tx.get("executionDate"), "execution_tx_hash": tx.get("transactionHash"),
            "decoded": call, "provider_decoded": tx.get("dataDecoded"),
            "findings": findings_for(safe, call, screen),
        })
    config_findings = []
    if threshold == 1 and len(owners) > 1:
        config_findings.append({"code": "single_signer_threshold", "severity": "medium",
                                "evidence": {"threshold": 1, "owners": len(owners)},
                                "explanation": "Any one owner can execute transactions alone."})
    if info.get("guard") and int(info["guard"], 16) != 0:
        config_findings.append({"code": "guard_set", "severity": "info", "evidence": {"guard": _norm(info["guard"])},
                                "explanation": "A transaction guard contract checks every execution."})
    if info.get("modules"):
        config_findings.append({"code": "modules_enabled", "severity": "medium", "evidence": {"modules": [_norm(m) for m in info["modules"]]},
                                "explanation": "Enabled modules can execute transactions without owner signatures."})
    prov = service.provenance(f"{service.base_url}/api/v1/safes/{safe}/")
    return {
        "network": network, "safe": safe, "methodology": METHODOLOGY,
        "config": {"owners": owners, "threshold": threshold, "nonce": safe_nonce, "version": info.get("version"),
                   "singleton": _norm(info.get("masterCopy")), "modules": [_norm(m) for m in info.get("modules") or []],
                   "guard": _norm(info.get("guard")), "fallback_handler": _norm(info.get("fallbackHandler"))},
        "config_findings": config_findings,
        "transactions": txs,
        "pagination": {"limit": limit, "offset": offset, "total": _int(page.get("count")),
                       "next_offset": offset + limit if page.get("next") else None},
        "pending_count": sum(t["state"] in ("proposed", "awaiting_execution") for t in txs),
        "unknown_count": sum(t["state"] in UNKNOWN_STATES for t in txs),
        "screening_note": screening_note, "coverage": COVERAGE, **prov,
    }


# ------------------------------------------------------------------ watches + polling

def ensure_schema(db):
    from app.intel import monitoring
    monitoring.ensure_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS safe_watches (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, network TEXT NOT NULL,
        address TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', config_json TEXT, baseline_done INTEGER NOT NULL DEFAULT 0,
        last_checked_at TEXT, last_error TEXT, created_at TEXT NOT NULL,
        UNIQUE(owner_user_id, network, address))""")
    db.execute("""CREATE TABLE IF NOT EXISTS safe_tx_state (
        watch_id TEXT NOT NULL, safe_tx_hash TEXT NOT NULL, state TEXT NOT NULL, updated_at TEXT NOT NULL,
        PRIMARY KEY (watch_id, safe_tx_hash))""")


SAFE_ALERTS = {
    "safe_pending_high_risk": "high", "safe_pending_transaction": "medium", "safe_executed": "low",
    "safe_execution_failed": "medium", "safe_config_changed": "high", "safe_sanctions_counterparty": "critical",
}


def _raise(db, watch, alert_type: str, title: str, details: dict, key: str) -> bool:
    from app.intel import monitoring
    return monitoring._raise_alert(db, watch, alert_type, title, details, key)


async def check_safe_watch(watch_id: str) -> dict:
    with connect() as db:
        ensure_schema(db)
        watch = db.execute("SELECT * FROM safe_watches WHERE id=?", (watch_id,)).fetchone()
        if watch is None:
            raise HTTPException(status_code=404, detail="Safe watch not found")
        watch = dict(watch)
    try:
        with connect() as db:
            report = await inspect(watch["network"], watch["address"], MAX_TX_PAGE, 0, db=db)
    except (ChainError, HTTPException) as exc:
        message = exc.detail if isinstance(exc, HTTPException) else str(exc)
        with connect() as db:
            db.execute("UPDATE safe_watches SET last_checked_at=?, last_error=? WHERE id=?",
                       (now_iso(), str(message)[:500], watch_id))
        return {"watch_id": watch_id, "status": "error", "error": str(message)[:500], "alerts": 0}

    alerts = 0
    baseline = not watch["baseline_done"]
    with connect() as db:
        ensure_schema(db)
        previous = dict(db.execute("SELECT safe_tx_hash, state FROM safe_tx_state WHERE watch_id=?", (watch_id,)).fetchall())
        config = {k: report["config"][k] for k in ("owners", "threshold", "modules", "guard", "fallback_handler", "singleton")}
        old_config = json.loads(watch["config_json"]) if watch["config_json"] else None
        if not baseline and old_config is not None and old_config != config:
            changed = {k: {"before": old_config.get(k), "after": config[k]} for k in config if old_config.get(k) != config[k]}
            key = "config:" + keccak256(json.dumps(config, sort_keys=True).encode()).hex()[:32]
            alerts += _raise(db, watch, "safe_config_changed", "Safe owners/threshold/modules changed", {"changes": changed}, key)
        for tx in report["transactions"]:
            h = tx["safe_tx_hash"]
            if not isinstance(h, str) or not h:
                continue
            state, before = tx["state"], previous.get(h)
            if state in UNKNOWN_STATES:
                continue  # retain the last definite observation until the service resolves the transaction
            if before != state:
                db.execute("INSERT INTO safe_tx_state (watch_id, safe_tx_hash, state, updated_at) VALUES (?,?,?,?) "
                           "ON CONFLICT(watch_id, safe_tx_hash) DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at",
                           (watch_id, h, state, now_iso()))
            if baseline:
                continue   # first check records the current queue; it does not alert on older activity
            details = {"nonce": tx["nonce"], "state": state, "previous_state": before, "to": tx["to"],
                       "method": tx["decoded"].get("method"), "findings": tx["findings"]}
            sanctioned = [f for f in tx["findings"] if f["code"] == "sanctions_counterparty"]
            if sanctioned and state in ("proposed", "awaiting_execution"):
                alerts += _raise(db, watch, "safe_sanctions_counterparty",
                                 f"Pending Safe transaction #{tx['nonce']} involves a sanctions-listed address", details, h)
            if before is None and state in ("proposed", "awaiting_execution"):
                risky = [f for f in tx["findings"] if f["severity"] in ("high", "critical")]
                kind = "safe_pending_high_risk" if risky else "safe_pending_transaction"
                alerts += _raise(db, watch, kind, f"New Safe proposal #{tx['nonce']}"
                                 + (" with high-risk review points" if risky else ""), details, h)
            if before in (None, "proposed", "awaiting_execution") and state in EXECUTION_ALERTS:
                kind = EXECUTION_ALERTS[state]
                alerts += _raise(db, watch, kind, f"Safe transaction #{tx['nonce']} {state.replace('_', ' ')}",
                                 {**details, "execution_tx_hash": tx["execution_tx_hash"]}, h)
        db.execute("UPDATE safe_watches SET config_json=?, baseline_done=1, last_checked_at=?, last_error=NULL WHERE id=?",
                   (json.dumps(config), now_iso(), watch_id))
    return {"watch_id": watch_id, "status": "ok", "baseline": baseline, "alerts": alerts,
            "pending": report["pending_count"], "unknown": report["unknown_count"], "checked_at": now_iso()}


async def run_safe_monitoring(owner_user_id: str | None = None) -> dict:
    with connect() as db:
        ensure_schema(db)
        sql = "SELECT id FROM safe_watches" + (" WHERE owner_user_id=?" if owner_user_id else "")
        ids = [r[0] for r in db.execute(sql, (owner_user_id,) if owner_user_id else ()).fetchall()]
    results = []
    for watch_id in ids:
        try:
            results.append(await check_safe_watch(watch_id))
        except Exception as exc:  # one Safe must not stop the others
            results.append({"watch_id": watch_id, "status": "error", "error": type(exc).__name__, "alerts": 0})
    return {"checked": len(results), "alerts": sum(r.get("alerts", 0) for r in results),
            "errors": sum(r.get("status") == "error" for r in results), "results": results}


# ------------------------------------------------------------------ API

NETWORK = Path(..., pattern=r"^[a-z0-9-]{2,40}$")


@router.get("/networks")
def networks(user=Depends(get_current_user)):
    return {"networks": [{"id": n, "service_url": _service(n).base_url} for n in SAFE_NETWORKS], "coverage": COVERAGE}


@router.get("/{network}/{address}")
async def inspect_safe(network: str = NETWORK, address: str = Path(..., min_length=42, max_length=42),
                       limit: int = Query(default=20, ge=1, le=MAX_TX_PAGE), offset: int = Query(default=0, ge=0, le=100000),
                       user=Depends(get_current_user)):
    _check_network(network)
    safe = _check_address(network, address)
    try:
        with connect() as db:
            report = await inspect(network, safe, limit, offset, db=db)
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    audit.record_standalone("safe.inspected", actor=user, details={"network": network, "safe": safe})
    return report


@router.get("/{network}/{address}/signers")
async def signer_history(network: str = NETWORK, address: str = Path(..., min_length=42, max_length=42),
                         user=Depends(get_current_user)):
    """Owners and threshold over time, from the Safe's own events. Blocks that were not read are listed as unknown."""
    from app.chains.registry import UnknownNetwork, get_adapter
    from app.intel import safe_signers
    _check_network(network)
    safe = _check_address(network, address)
    try:
        report = await safe_signers.history(get_adapter(network), _service(network), safe)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail=f"{network} is switched off here, so its events cannot be read.")
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    if report is None:
        raise HTTPException(status_code=404, detail="There is no contract at this address on this network, so it is not a Safe.")
    audit.record_standalone("safe.signer_history_read", actor=user, details={"network": network, "safe": safe, "state": report["state"]})
    return report


class DecodeIn(BaseModel):
    model_config = {"extra": "forbid"}
    safe: str = Field(..., min_length=42, max_length=42)
    to: str = Field(..., min_length=42, max_length=42)
    value: str = Field(default="0", pattern=r"^[0-9]{1,78}$")
    data: str = Field(default="0x", max_length=2 * MAX_CALLDATA_BYTES + 2)
    operation: int = Field(default=0, ge=0, le=1)


@router.post("/{network}/decode")
def decode_proposal(payload: DecodeIn, network: str = NETWORK, user=Depends(get_current_user)):
    """Review a proposal before anyone signs it: decode + review points. Nothing is sent anywhere."""
    _check_network(network)
    safe = _check_address(network, payload.safe)
    to = _check_address(network, payload.to)
    call = decode_call(to, int(payload.value), payload.data, payload.operation)
    with connect() as db:
        screen, note = _screener(db, network)
        found = findings_for(safe, call, screen)
    return {"network": network, "safe": safe, "decoded": call, "findings": found, "screening_note": note,
            "methodology": METHODOLOGY, "statement": "Decoding only. AMLPro does not sign or submit transactions."}


class WatchIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(..., pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(..., min_length=42, max_length=42)
    note: str = Field(default="", max_length=500)


def _scope(user):
    if user["role"] == SUPER_ADMIN:
        return "tenant_id=?", [user.get("tenant_id", "default")]
    return "owner_user_id=?", [user["id"]]


@router.get("/watches")
def list_watches(user=Depends(get_current_user)):
    where, params = _scope(user)
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(f"SELECT * FROM safe_watches WHERE {where} ORDER BY created_at DESC", params).fetchall()
    return {"items": [{k: r[k] for k in r.keys() if k != "config_json"} | {"config": json.loads(r["config_json"] or "null")}
                      for r in rows], "coverage": COVERAGE}


@router.post("/watches", status_code=201)
def add_watch(payload: WatchIn, user=Depends(get_current_user)):
    _check_network(payload.network)
    safe = _check_address(payload.network, payload.address)
    watch = {"id": str(uuid.uuid4()), "tenant_id": user.get("tenant_id", "default"), "owner_user_id": user["id"],
             "network": payload.network, "address": safe, "note": payload.note, "created_at": now_iso()}
    with connect() as db:
        ensure_schema(db)
        cur = db.execute("""INSERT OR IGNORE INTO safe_watches (id,tenant_id,owner_user_id,network,address,note,created_at)
                            VALUES (:id,:tenant_id,:owner_user_id,:network,:address,:note,:created_at)""", watch)
        if not cur.rowcount:
            raise HTTPException(status_code=409, detail="This Safe is already being monitored")
        audit.record(db, "safe.watch_added", actor=user, target_type="safe_watch", target_id=watch["id"],
                     details={"network": payload.network, "safe": safe})
    return watch


def _own(db, watch_id, user):
    where, params = _scope(user)
    row = db.execute(f"SELECT * FROM safe_watches WHERE id=? AND {where}", (watch_id, *params)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Safe watch not found")
    return row


@router.delete("/watches/{watch_id}", status_code=204)
def delete_watch(watch_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _own(db, watch_id, user)
        db.execute("DELETE FROM safe_tx_state WHERE watch_id=?", (watch_id,))
        db.execute("DELETE FROM safe_watches WHERE id=?", (watch_id,))
        audit.record(db, "safe.watch_removed", actor=user, target_type="safe_watch", target_id=watch_id, details={})


@router.post("/watches/{watch_id}/check")
async def check_now(watch_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _own(db, watch_id, user)
    return await check_safe_watch(watch_id)
