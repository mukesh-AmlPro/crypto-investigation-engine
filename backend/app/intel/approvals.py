"""Approval and token-permission investigation (master prompt section 19). EVM networks only.

Flow shown to the investigator:
    Victim wallet -> approval transaction -> spender -> transfer made by someone other than the victim -> destination

What is read (only from public sources, nothing inferred):
* ERC-20 `Approval(owner, spender, value)` events where the wallet is the owner
  (ERC-721 single-token approvals share the event signature and are reported separately);
* `ApprovalForAll(owner, operator, approved)` (NFT collections);
* Uniswap Permit2 `Approval` and `Permit` events (signature-based permits);
* the current ERC-20 allowance via `allowance(owner, spender)` on the public RPC;
* outgoing token transfers after an approval, with the transaction's real sender,
  to show which transfers were NOT sent by the wallet itself.
An approval is an authorisation, not a transfer: it never proves funds were taken.
"""
from fastapi import APIRouter, Depends, HTTPException, Path

from app import audit
from app.auth import get_current_user
from app.chains.base import ChainError, NotConfigured, SourceUnavailable, now_iso, scaled, ts_iso
from app.chains.evm import EVM_CONFIG, EVMChain
from app.chains.validation import InvalidAddress
from app.db import connect
from app.entitlements import reserve as reserve_search, finish as finish_search
from app.intel import profile
from app.intel.labels import labels_for

router = APIRouter(prefix="/intel/approvals", tags=["Approval investigation"])
METHODOLOGY = "approvals-0.1"

TOPIC_APPROVAL = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"          # Approval(address,address,uint256)
TOPIC_APPROVAL_FOR_ALL = "0x17307eab39ab6107e8899845ad3d59bd9653f200f220920489ca2b5937696c31"  # ApprovalForAll(address,address,bool)
TOPIC_PERMIT2_APPROVAL = "0xda9fa7c1b00402c17d0161b249b1ab8bbec047c5a52207b9c112deffd817036b"  # Approval(address,address,address,uint160,uint48)
TOPIC_PERMIT2_PERMIT = "0xc6a377bfc4eb120024a8ac08eef205be16b817020812c73223e81d1bdb9708ec"    # Permit(address,address,address,uint160,uint48,uint48)
PERMIT2 = "0x000000000022d473030f116ddee9f6b43ac78ba3"
# zkSync Era has a second, native deployment (code read on the chain 2026-12-24); both addresses hold a contract there.
PERMIT2_EXTRA = {"zksync-era": {"0x0000000000225e31d15943971f47ad3022f714fa"}}
UNLIMITED_ERC20 = 2 ** 255
UNLIMITED_PERMIT2 = 2 ** 159
RPC_WINDOW_BLOCKS = 50_000
NARROW_WINDOW_BLOCKS = 9_999
MAX_SENDER_LOOKUPS = 15
STATEMENT = ("An approval only authorises a spender. It does not prove that funds were taken. A transfer is linked to an "
             "approval only when an outgoing transfer of the same token was sent by an address other than the wallet "
             "after the approval.")


def permit2_contracts(network: str) -> set[str]:
    return {PERMIT2} | PERMIT2_EXTRA.get(network, set())


def _topic_addr(address: str) -> str:
    return "0x" + address.lower().replace("0x", "").rjust(64, "0")


def _addr(topic: str | None) -> str | None:
    return ("0x" + topic[-40:]).lower() if topic else None


def _int(hex_data: str | None, word: int = 0) -> int | None:
    h = (hex_data or "0x")[2:]
    chunk = h[word * 64:(word + 1) * 64]
    return int(chunk, 16) if chunk else None


def _block(v) -> int | None:
    if v in (None, ""):
        return None
    try:
        return int(v, 16) if isinstance(v, str) and v.startswith("0x") else int(v)
    except ValueError:
        return None


def explorer_apis(adapter: EVMChain) -> list[tuple[str, str, dict]]:
    """(name, url, extra params) of the Etherscan-style explorer APIs usable for this network."""
    candidates = []
    if adapter.etherscan_key:
        candidates.append(("Etherscan API V2", "https://api.etherscan.io/v2/api",
                           {"chainid": adapter.chain_id, "apikey": adapter.etherscan_key}))
    if adapter.history_kind == "etherscan" and "routescan" in adapter.history_url:
        candidates.append(("Routescan", adapter.history_url, {}))
    if adapter.history_kind == "blockscout":
        candidates.append(("Blockscout", f"{adapter.history_url}/api", {}))
    return candidates


async def fetch_logs(adapter: EVMChain, topic0: str, owner: str | None = None, owner_topic_index: int = 1,
                     address: str | None = None, window: int = RPC_WINDOW_BLOCKS,
                     extra_topics: dict[int, str] | None = None) -> tuple[list, dict]:
    """Logs for one event, by owner topic[owner_topic_index] and/or emitting contract. Tries full-history explorer
    APIs, then falls back to the public RPC over a recent block window (disclosed as partial)."""
    topics = {"topic0": topic0}
    if owner:
        topics.update({f"topic{owner_topic_index}": _topic_addr(owner), f"topic0_{owner_topic_index}_opr": "and"})
    if address:
        topics["address"] = address
    for index, value in (extra_topics or {}).items():  # further indexed arguments, as ready 32-byte topics
        topics.update({f"topic{index}": value, f"topic0_{index}_opr": "and"})
    candidates = explorer_apis(adapter)
    errors = []
    for name, url, extra in candidates:
        try:
            d = await adapter.request("GET", url, params={"module": "logs", "action": "getLogs", "fromBlock": 0,
                                                          "toBlock": "latest", "page": 1, "offset": 1000, **topics, **extra},
                                      source=name)
        except (NotConfigured, SourceUnavailable, ChainError) as exc:
            errors.append(f"{name}: {exc}")
            continue
        result = d.get("result") if isinstance(d, dict) else None
        # An empty list with status 0 is an error answer unless the message says there was nothing to find.
        if isinstance(result, list) and (result or str(d.get("status")) != "0" or
                                         str(d.get("message") or "").lower().startswith("no ")):
            return result, {"source": name, "complete": len(result) < 1000, "window": "full history",
                            "note": None if len(result) < 1000 else "1,000 events returned; older events may be missing."}
        msg = str(result or (d.get("message") if isinstance(d, dict) else "") or "")
        if "no records" in msg.lower() or "no logs" in msg.lower():
            return [], {"source": name, "complete": True, "window": "full history", "note": None}
        errors.append(f"{name}: {msg[:120]}")
    # Public RPC fallback: recent blocks only.
    latest = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16)
    rpc_topics = [topic0] + ([None] * (owner_topic_index - 1) + [_topic_addr(owner)] if owner else [])
    for index, value in sorted((extra_topics or {}).items()):
        rpc_topics += [None] * (index + 1 - len(rpc_topics))
        rpc_topics[index] = value
    # Some public nodes refuse wide ranges (seen live: limit 10,000), so a refused search is repeated on a narrower one.
    for window in sorted({window, min(window, NARROW_WINDOW_BLOCKS)}, reverse=True):
        start = max(0, latest - window)
        query = {"fromBlock": hex(start), "toBlock": hex(latest), "topics": rpc_topics, **({"address": address} if address else {})}
        try:
            logs = await adapter.rpc("eth_getLogs", [query], cache=False)
            break
        except ChainError:
            if window <= NARROW_WINDOW_BLOCKS:
                raise
    return logs or [], {"source": f"{adapter.name} JSON-RPC", "complete": False, "window": f"blocks {start}–{latest}",
                        "note": f"Full-history log search unavailable ({'; '.join(errors) or 'no explorer API configured'}). "
                                f"Only the last {window:,} blocks were searched. Add a free AMLPRO_ETHERSCAN_API_KEY "
                                "for complete approval history."}


def _decode(log: dict, kind: str) -> dict:
    topics = log.get("topics") or []
    base = {"tx_hash": log.get("transactionHash"), "block": _block(log.get("blockNumber")),
            "timestamp": ts_iso(_block(log.get("timeStamp"))) if log.get("timeStamp") else None,
            "emitter": (log.get("address") or "").lower(), "kind": kind}
    if kind == "erc20" and len(topics) >= 4:  # ERC-721 single token approval: tokenId is indexed
        return {**base, "kind": "erc721", "token": base["emitter"], "spender": _addr(topics[2]),
                "token_id": str(int(topics[3], 16)), "amount_raw": None, "unlimited": False, "revocation": _addr(topics[2]) == "0x" + "0" * 40}
    if kind == "erc20":
        amount = _int(log.get("data"))
        return {**base, "token": base["emitter"], "spender": _addr(topics[2] if len(topics) > 2 else None), "amount_raw": amount,
                "unlimited": amount is not None and amount >= UNLIMITED_ERC20, "revocation": amount == 0}
    if kind == "approval_for_all":
        approved = bool(_int(log.get("data")))
        return {**base, "token": base["emitter"], "spender": _addr(topics[2] if len(topics) > 2 else None), "amount_raw": None,
                "unlimited": approved, "revocation": not approved, "approved_for_all": approved}
    # Permit2 Approval / Permit: owner, token, spender indexed; amount (uint160), expiration (uint48) in data
    amount, expiration = _int(log.get("data"), 0), _int(log.get("data"), 1)
    return {**base, "token": _addr(topics[2] if len(topics) > 2 else None), "spender": _addr(topics[3] if len(topics) > 3 else None),
            "amount_raw": amount, "unlimited": amount is not None and amount >= UNLIMITED_PERMIT2, "revocation": amount == 0,
            "permit2_expiration": expiration, "via": "Permit2 " + ("signature permit" if kind == "permit2_permit" else "approval")}


async def _allowance(adapter: EVMChain, token: str, owner: str, spender: str) -> int | None:
    data = "0xdd62ed3e" + owner.lower().replace("0x", "").rjust(64, "0") + spender.lower().replace("0x", "").rjust(64, "0")
    try:
        r = await adapter.rpc("eth_call", [{"to": token, "data": data}, "latest"])
        return int(r, 16) if r and r != "0x" else None
    except (ChainError, ValueError):
        return None


async def investigate(network: str, address: str, tenant_id: str = "default") -> dict:
    if network not in EVM_CONFIG:
        raise HTTPException(status_code=422, detail="Approval analysis is available for EVM networks (Ethereum, BNB Smart Chain, "
                                                    "Polygon, Arbitrum, Optimism, Avalanche C-Chain, Base, Sonic). TRON TRC-20 "
                                                    "approvals are not supported yet.")
    adapter = EVMChain(network)
    try:
        owner = adapter.validate(address).lower()
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    events, coverage = [], []
    for kind, topic in (("erc20", TOPIC_APPROVAL), ("approval_for_all", TOPIC_APPROVAL_FOR_ALL),
                        ("permit2_approval", TOPIC_PERMIT2_APPROVAL), ("permit2_permit", TOPIC_PERMIT2_PERMIT)):
        try:
            logs, cov = await fetch_logs(adapter, topic, owner)
        except ChainError as exc:
            coverage.append({"event": kind, "error": str(exc)})
            continue
        coverage.append({"event": kind, **cov})
        for log in logs:
            if kind.startswith("permit2") and (log.get("address") or "").lower() not in permit2_contracts(network):
                continue
            events.append(_decode(log, kind))
    events.sort(key=lambda e: (e["block"] or 0, e["tx_hash"] or ""))

    # Latest observed state per (kind, token, spender)
    latest = {}
    for e in events:
        latest[(e["kind"] if e["kind"] != "permit2_permit" else "permit2_approval", e["token"], e["spender"])] = e
    tokens = {e["token"] for e in events if e["token"]}
    with connect() as db:
        spender_labels = labels_for(db, network, list({e["spender"] for e in events if e["spender"]}), tenant_id)
    meta = {}
    for t in list(tokens)[:30]:
        try:
            meta[t] = await adapter._token_meta(t)
        except ChainError:
            meta[t] = (None, None)

    approvals = []
    for (kind, token, spender), e in latest.items():
        symbol, decimals = meta.get(token, (None, None))
        current = None
        if kind == "erc20" and spender and len(approvals) < 25:
            current = await _allowance(adapter, token, owner, spender)
        approvals.append({
            "type": {"erc20": "ERC-20 allowance", "erc721": "NFT single-token approval", "approval_for_all": "NFT collection operator (ApprovalForAll)",
                     "permit2_approval": "Permit2 allowance"}[kind],
            "token": token, "token_symbol": symbol, "spender": spender,
            "spender_labels": [{"label": l["label"], "category": l["category"], "classification": l["classification"],
                                "source": l.get("source")} for l in spender_labels.get(spender, [])],
            "last_change_tx": e["tx_hash"], "last_change_block": e["block"], "last_change_time": e["timestamp"],
            "approved_amount": "unlimited" if e["unlimited"] and kind != "approval_for_all" else
                               (scaled(e["amount_raw"], decimals) if e["amount_raw"] is not None and decimals is not None else
                                (str(e["amount_raw"]) if e["amount_raw"] is not None else None)),
            "unlimited": e["unlimited"],
            "state_from_events": "revoked" if e["revocation"] else "active",
            "current_allowance": ("unlimited" if current is not None and current >= UNLIMITED_ERC20 else
                                  scaled(current, decimals) if current is not None and decimals is not None else
                                  (str(current) if current is not None else None)),
            "current_allowance_checked": current is not None,
            "permit2_expiration": e.get("permit2_expiration"), "via": e.get("via"),
            "history": [x["tx_hash"] for x in events if (x["token"], x["spender"]) == (token, spender)][:20],
        })

    # Transfers out of the wallet in approved tokens that the wallet did not send itself.
    items, hist_cov = await profile.collect_history(adapter, owner, 2)
    approved_tokens = {}
    for e in events:
        if e["kind"] in ("erc20", "permit2_approval", "permit2_permit") and e["token"] and not e["revocation"]:
            approved_tokens.setdefault(e["token"], []).append(e)
    candidates = [t for t in items if t.get("direction") == "out" and t.get("kind") == "token"
                  and (t.get("contract") or "").lower() in approved_tokens]
    flows, checked = [], 0
    for t in candidates:
        if checked >= MAX_SENDER_LOOKUPS:
            break
        checked += 1
        try:
            tx = await adapter.transaction(t["tx_hash"])
        except ChainError:
            continue
        sender = (tx.get("from") or "").lower()
        called = (tx.get("to") or "").lower()
        if sender and sender != owner:
            prior = [a for a in approved_tokens[(t.get("contract") or "").lower()]
                     if a["block"] is None or t.get("block") is None or a["block"] <= t["block"]]
            match = next((a for a in reversed(prior) if a["spender"] in (sender, called)), None)
            flows.append({
                "victim": owner, "approval_tx": match["tx_hash"] if match else None,
                "spender": match["spender"] if match else None, "transfer_tx": t["tx_hash"],
                "transaction_sender": sender, "contract_called": called, "token": t.get("contract"), "asset": t.get("asset"),
                "amount": t.get("amount"), "destination": t.get("to_address"), "time": t.get("timestamp"),
                "link": ("Sent by the approved spender (or through the spender contract) after the approval."
                         if match else "Sent by another address; no matching earlier approval was found in the retrieved events."),
            })
    unlimited_active = [a for a in approvals if a["unlimited"] and a["state_from_events"] == "active"]
    return {
        "methodology_version": METHODOLOGY, "network": network, "network_name": adapter.name, "address": owner,
        "generated_at": now_iso(), "approvals": approvals,
        "summary": {"approval_events": len(events), "active_approvals": sum(a["state_from_events"] == "active" for a in approvals),
                    "unlimited_active": len(unlimited_active), "revoked": sum(a["state_from_events"] == "revoked" for a in approvals),
                    "transfers_not_sent_by_wallet": len(flows)},
        "spent_via_approval": flows,
        "coverage": {"events": coverage, "history": {k: hist_cov[k] for k in ("pages_fetched", "more_available", "history_error")},
                     "sender_lookups": f"{checked} of {len(candidates)} candidate transfers checked (limit {MAX_SENDER_LOOKUPS})"},
        "statement": STATEMENT,
        "revocation_note": "AMLPro is read-only and cannot revoke approvals. The wallet owner can revoke them with their own "
                           "wallet or a revocation tool; never share a seed phrase or private key with anyone.",
    }


@router.get("/{network}/{address}")
async def approvals_route(network: str = Path(..., pattern=r"^[a-z0-9-]{2,40}$"),
                          address: str = Path(..., min_length=10, max_length=80), user=Depends(get_current_user)):
    if network not in EVM_CONFIG:
        raise HTTPException(status_code=422, detail="Approval analysis is available for EVM networks only.")
    try:
        EVMChain(network).validate(address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    reservation = reserve_search(user, "wallet_searches")
    try:
        try:
            result = await investigate(network, address, user.get("tenant_id", "default"))
        except ChainError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    audit.record_standalone("approvals.investigated", actor=user, target_type="address", target_id=f"{network}:{result['address']}",
                            details=result["summary"])
    return result
