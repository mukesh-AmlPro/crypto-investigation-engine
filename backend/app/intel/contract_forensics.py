"""Contract privilege, upgrade and ownership evidence (roadmap S4.15.02-.06, S4.7 diamonds). Read only, existing providers only.

Controls come from the verified ABI. Without one they come from known function selectors found in the bytecode,
which is weaker: the bytes being there does not prove the function can be called, and custom names are not
recognised. Nothing here says a contract is safe: what cannot be established is "unknown".
"""
import re

from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainError, NotFound, now_iso, scaled, ts_iso
from app.chains.evm import EVM_ADDRESS_RE, EVMChain
from app.intel.approvals import explorer_apis, fetch_logs
from app.intel.contract_signals import restriction_indicators, source_confidence
from app.intel.mev_proxy import detect_proxy

CATEGORIES = {"mint": "Mint new tokens", "pause": "Pause or stop trading", "blacklist": "Blacklist or freeze accounts",
              "upgrade": "Upgrade the code", "roles": "Change owner or roles"}
# Matched against the names of state-changing functions in a verified ABI.
NAME_RULES = {
    "mint": re.compile(r"^(safe|batch|admin|owner)?_?mint|^issue$|minter", re.I),
    "pause": re.compile(r"pause|^(enable|disable|open)trading$", re.I),
    "blacklist": re.compile(r"black_?list|deny_?list|block_?list|freeze|frozen|blackfunds|^(un)?ban(user|address)?$", re.I),
    "upgrade": re.compile(r"^upgrade|^(change|set)(proxy)?admin$|^setimplementation$|^diamondcut$", re.I),
    "roles": re.compile(r"ownership$|^(set|change|transfer|update)_?(owner|admin$|masterminter|pauser|blacklister|rescuer)"
                        r"|^(grant|revoke)role$", re.I),
}
# Event names that belong to a control; read only to avoid a wrong "not found" (S4.15.04).
EVENT_RULES = {
    "mint": re.compile(r"^(mint|minted|tokensminted|issue|issued)$", re.I),
    "pause": re.compile(r"^(paused|unpaused|pause|unpause|tradingenabled|tradingdisabled)$", re.I),
    "blacklist": re.compile(r"black_?list|deny_?list|block_?list|frozen|freeze|blackfunds", re.I),
    "upgrade": re.compile(r"^(upgraded|beaconupgraded|adminchanged|diamondcut|implementationchanged)$", re.I),
    "roles": re.compile(r"^(ownershiptransferred|rolegranted|rolerevoked|ownerchanged|adminchanged)$", re.I),
}
KNOWN_SIGNATURES = {
    "mint": ["mint(address,uint256)", "mint(uint256)", "mint(address)", "safeMint(address)", "safeMint(address,uint256)",
             "mintBatch(address,uint256[],uint256[],bytes)", "issue(uint256)", "configureMinter(address,uint256)",
             "setMinter(address)",
             "mintTo(address,uint256)", "ownerMint(address,uint256)", "mintBatch(address[],uint256[])", "batchMint(address[],uint256[])", "airdrop(address[],uint256[])"],
    "pause": ["pause()", "unpause()", "setPaused(bool)", "enableTrading()",
             "setPause(bool)", "pause(bool)", "setTradingEnabled(bool)", "setTrading(bool)", "openTrading()", "enableTrading(bool)", "setPaused(bool,bool)"],
    "blacklist": ["blacklist(address)", "unBlacklist(address)", "addBlackList(address)", "removeBlackList(address)",
                  "destroyBlackFunds(address)", "addToBlacklist(address)", "removeFromBlacklist(address)",
                  "setBlacklist(address,bool)", "freeze(address)", "unfreeze(address)", "wipeFrozenAddress(address)",
             "blacklistAddress(address,bool)", "setBlacklisted(address,bool)", "setBlackList(address,bool)", "addBlacklist(address)", "setBots(address[],bool)", "blockBots(address[])", "freezeAccount(address,bool)", "setIsBlacklisted(address,bool)", "excludeFromTrading(address,bool)", "setBlacklist(address[],bool)"],
    "upgrade": ["upgradeTo(address)", "upgradeToAndCall(address,bytes)", "upgrade(address)", "changeAdmin(address)",
                "changeProxyAdmin(address,address)", "diamondCut((address,uint8,bytes4[])[],address,bytes)",
             "upgradeToAndCall(address,bytes,bool)", "setImplementation(address)"],
    "roles": ["transferOwnership(address)", "renounceOwnership()", "acceptOwnership()", "grantRole(bytes32,address)",
              "revokeRole(bytes32,address)", "changeOwner(address)", "setOwner(address)", "updatePauser(address)",
              "updateBlacklister(address)", "updateMasterMinter(address)",
             "setOperator(address)", "setAdmin(address)", "transferAdmin(address)", "addMinter(address)", "setMinter(address,bool)"],
}
KNOWN_SELECTORS = {function_selector(s): (category, s) for category, sigs in KNOWN_SIGNATURES.items() for s in sigs}
EVENTS = {"0x" + keccak256(sig.encode()).hex(): sig.split("(")[0] for sig in
          ("OwnershipTransferred(address,address)", "Upgraded(address)", "AdminChanged(address,address)",
           "BeaconUpgraded(address)", "DiamondCut((address,uint8,bytes4[])[],address,bytes)")}
OWNER_SELECTOR = function_selector("owner()")
FACET_ADDRESSES = function_selector("facetAddresses()")  # EIP-2535 diamond loupe
MAX_FACETS = 12
DELEGATECALL, ZERO = 0xF4, "0x" + "0" * 40
RPC_LOG_WINDOW = 9_999  # without an explorer: public nodes refuse wider log ranges (seen live: limit 10,000)

VERIFIED = "verified ABI"
BYTECODE = "bytecode selector (weaker evidence)"
NOT_FOUND_NOTE = "No matching function name in the verified ABI. This does not rule the control out."
UNKNOWN_NOTE = "Unknown: the evidence available cannot show whether this control exists."


def scan_bytecode(code) -> tuple[set, set]:
    """(pushed selectors, opcodes) from runtime bytecode. PUSH data is skipped, so it is not read as an opcode."""
    try:
        raw = bytes.fromhex(str(code or "").removeprefix("0x"))
    except ValueError:
        return set(), set()
    pushed, opcodes, i = set(), set(), 0
    while i < len(raw):
        op = raw[i]
        opcodes.add(op)
        size = op - 0x5F if 0x60 <= op <= 0x7F else 0
        if size in (3, 4) and i + size < len(raw):  # compilers shorten a selector that starts with a zero byte
            pushed.add("0x" + raw[i + 1:i + 1 + size].hex().rjust(8, "0"))
        i += 1 + size
    return pushed, opcodes


async def _analyse(adapter: EVMChain, address: str, role: str) -> dict:
    """Functions of one contract (the address itself, or the implementation behind a proxy)."""
    out = {"role": role, "address": address, "basis": None, "functions": [], "related_read_only": [], "related_events": [],
           "complete": False, "note": None, "abi_record": None, "match_flags": {}, "code_read": False,
           "state_changing": []}
    reason = "No verified ABI was returned."
    try:
        meta = await adapter.inspect_contract(address)
    except NotFound:
        meta = None
    except ChainError as exc:
        meta, reason = None, f"The verified ABI could not be read ({str(exc)[:200]})."
    code = None
    try:
        code = await adapter.rpc("eth_getCode", [address, "latest"])
    except ChainError:
        pass
    pushed, opcodes = scan_bytecode(code)
    out["code_read"] = code not in (None, "", "0x", "0x0")
    if meta and meta.get("provider_verified") is True:
        out.update(basis=VERIFIED, complete=not meta.get("abi_truncated"), match_flags=meta.get("match_flags") or {},
                   abi_record={k: meta.get(k) for k in ("address", "abi", "abi_truncated", "contract_name",
                                                        "verification_source", "source_url", "retrieved_at")})
        for item in meta["abi"]:
            name = item.get("name")
            if item.get("type") == "fallback" and DELEGATECALL in opcodes and role not in ("proxy", "diamond"):
                out.update(complete=False, note="This contract can forward calls to other code that was not analysed.")
            if item.get("type") == "event" and isinstance(name, str):
                # S4.15.04: an event of the control can show it exists under a function name the rules do not know.
                for category, rule in EVENT_RULES.items():
                    if rule.search(name):
                        out["related_events"].append({"category": category, "event": name[:80]})
                continue
            if item.get("type") != "function" or not isinstance(name, str):
                continue
            read_only = item.get("stateMutability") in ("view", "pure") or item.get("constant") is True
            if not read_only:
                out["state_changing"].append(str(item.get("signature") or name)[:200])
            for category, rule in NAME_RULES.items():
                if rule.search(name):
                    (out["related_read_only"] if read_only else out["functions"]).append(
                        {"category": category, "signature": str(item.get("signature") or name)[:200],
                         "selector": item.get("selector")})
        if code is None:
            out.update(complete=False, note="The bytecode could not be read, so hidden call forwarding was not checked.")
    elif pushed:
        out.update(basis=BYTECODE, note=reason + " Only known selectors were searched for.")
        out["functions"] = [{"category": c, "signature": sig, "selector": sel}
                            for sel, (c, sig) in sorted(KNOWN_SELECTORS.items()) if sel in pushed]
    else:
        out["note"] = reason + " No bytecode could be analysed."
    return out


def summarise_controls(targets: list[dict], proxy_known: bool) -> list[dict]:
    """found / not_found / unknown per control. not_found needs every contract involved to have a complete verified ABI."""
    exhaustive = proxy_known and bool(targets) and all(t["basis"] == VERIFIED and t["complete"] for t in targets)
    rows = []
    for category, label in CATEGORIES.items():
        found = [{**{k: f[k] for k in ("signature", "selector")}, "contract": t["address"], "role": t["role"],
                  "basis": t["basis"]} for t in targets for f in t["functions"] if f["category"] == category]
        hinted = any(f["category"] == category for t in targets for f in t["related_read_only"])
        events = sorted({f["event"] for t in targets for f in t.get("related_events", []) if f["category"] == category})
        hinted = hinted or bool(events)
        status = "found" if found else "not_found" if exhaustive and not hinted else "unknown"
        rows.append({"control": category, "label": label, "status": status, "functions": found[:40],
                     "note": "The function exists. Who can call it was not checked, and this is not proof of misuse." if found
                     else NOT_FOUND_NOTE if status == "not_found" else
                     (f"No matching function name, but the ABI declares the event {', '.join(events[:3])}, so this control may exist "
                      "under another function name." if events else UNKNOWN_NOTE),
                     **({"events": events[:10]} if events and not found else {})})
    return rows


def _number(value) -> int | None:
    try:
        text = str(value)
        return int(text[2:] or "0", 16) if text.startswith("0x") else int(text)
    except ValueError:
        return None


def _word_address(word) -> str | None:
    return "0x" + word[-40:].lower() if isinstance(word, str) and re.fullmatch(r"(0x)?0{24}[0-9a-fA-F]{40}", word) else None


def decode_event(log, emitter: str) -> dict | None:
    """One ownership or upgrade event, or None when the record is malformed or from another contract."""
    if not isinstance(log, dict) or str(log.get("address") or "").lower() != emitter:
        return None
    topics = [t for t in (log.get("topics") or []) if isinstance(t, str)]
    name = EVENTS.get(topics[0].lower()) if topics else None
    if not name:
        return None
    # Indexed arguments are topics; older contracts put the same arguments in data.
    data = str(log.get("data") or "0x")[2:]
    values = [_word_address(w) for w in topics[1:] + [data[i:i + 64] for i in range(0, len(data) - 63, 64)]]
    two = name in ("OwnershipTransferred", "AdminChanged")
    block, tx = _number(log.get("blockNumber")), str(log.get("transactionHash") or "")
    if len(values) < (2 if two else 1) or None in values[:2 if two else 1] or block is None \
            or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx):
        return None
    stamp = _number(log.get("timeStamp")) if log.get("timeStamp") else None
    return {"event": name, "contract": emitter, "from": values[0] if two else None, "to": values[1 if two else 0],
            "block": block, "log_index": _number(log.get("logIndex")) or 0, "tx_hash": tx.lower(),
            "timestamp": ts_iso(stamp) if stamp else None}


async def event_history(adapter: EVMChain, emitters: list[str]) -> dict:
    events, coverage = [], []
    for emitter in emitters:
        for topic0, name in EVENTS.items():
            row = {"event": name, "contract": emitter}
            try:
                logs, found = await fetch_logs(adapter, topic0, address=emitter, window=RPC_LOG_WINDOW)
            except ChainError as exc:
                coverage.append({**row, "state": "unavailable", "note": str(exc)[:200]})
                continue
            decoded = [decode_event(log, emitter) for log in logs]
            events += [d for d in decoded if d and d["event"] == name]
            complete, note = found["complete"], None
            if not complete:
                note = f"Only {found['window']} was searched." if found["window"] != "full history" else \
                    "The provider returned its maximum number of events; some are missing."
            if None in decoded:
                complete, note = False, "Some records from the provider were malformed and are not shown."
            coverage.append({**row, "state": "complete" if complete else "incomplete", "source": found["source"],
                             "window": found["window"], "note": note})
    states = {c["state"] for c in coverage}
    state = "complete" if states == {"complete"} else "unavailable" if states == {"unavailable"} else "incomplete"
    events.sort(key=lambda e: (e["block"], e["log_index"]))
    return {"state": state, "events": events[-200:], "events_omitted": max(0, len(events) - 200), "coverage": coverage,
            "note": "Events are what contracts chose to record. Owner, admin or code can change without one, so an empty "
                    "list does not mean nothing changed."}


async def current_owner(adapter: EVMChain, address: str) -> dict:
    try:
        owner = _word_address(await adapter.rpc("eth_call", [{"to": address, "data": OWNER_SELECTOR}, "latest"], cache=False))
    except ChainError:
        owner = None
    if owner is None:
        return {"status": "unknown", "address": None, "note": "owner() did not return an address. Other admins or roles may exist."}
    return {"status": "available", "address": owner,
            "note": "owner() returns the zero address. Other admins or roles may still exist." if owner == ZERO
            else "Value of owner() at the latest block. Other admins or roles may exist."}


async def deployer_funding(adapter: EVMChain, address: str) -> dict:
    """First transfers into the deployer, up to the deployment block: direct, inside contract calls, and tokens (S4.15.05)."""
    creation = await adapter.creation_evidence(address)
    creator = creation["creator_address"]
    out = {"status": "unknown", "deployer": creator, "creation_transaction_hash": creation["creation_transaction_hash"],
           "deployment_block": None, "transfers": [], "source": None, "not_read": [],
           "note": "The deployer is unknown, so its funding was not searched."}
    if not creator:
        return out
    if creation["creation_transaction_hash"]:
        try:
            tx = await adapter.rpc("eth_getTransactionByHash", [creation["creation_transaction_hash"]])
            out["deployment_block"] = _number((tx or {}).get("blockNumber"))
        except ChainError:
            pass

    async def listed(name, url, extra, action):
        try:
            data = await adapter.request("GET", url, source=name, params={
                "module": "account", "action": action, "address": creator, "startblock": 0, "endblock": 99999999,
                "page": 1, "offset": 100, "sort": "asc", **extra})
        except ChainError:
            return None
        if not isinstance(data, dict):
            return None
        result = data.get("result")
        if isinstance(result, list):
            return result
        message = str(data.get("message") or result or "").lower()
        return [] if "no transactions" in message or "no records" in message else None

    rows, chosen = None, None
    for name, url, extra in explorer_apis(adapter):
        rows = await listed(name, url, extra, "txlist")
        if rows is not None:
            chosen, out["source"] = (name, url, extra), name
            break
    if rows is None:
        out["note"] = "No explorer source returned the deployer's transactions."
        return out
    internal = await listed(*chosen, "txlistinternal")
    tokens = await listed(*chosen, "tokentx")
    out["not_read"] = [label for label, got in (("transfers inside contract calls", internal), ("token transfers", tokens)) if got is None]
    last = out["deployment_block"]
    found = []
    for kind, batch in (("direct", rows), ("internal", internal or []), ("token", tokens or [])):
        for row in batch:
            if not isinstance(row, dict):
                continue
            sender, block, value = str(row.get("from") or ""), _number(row.get("blockNumber")), _number(row.get("value"))
            tx_hash = str(row.get("hash") or row.get("transactionHash") or "")
            if str(row.get("to") or "").lower() != creator or not EVM_ADDRESS_RE.fullmatch(sender) or not value \
                    or block is None or str(row.get("isError")) == "1" or (last is not None and block > last) \
                    or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx_hash):
                continue
            stamp = _number(row.get("timeStamp"))
            item = {"kind": kind, "from": sender.lower(), "value_wei": str(value), "block": block,
                    "timestamp": ts_iso(stamp) if stamp else None, "tx_hash": tx_hash.lower()}
            if kind == "token":
                contract = str(row.get("contractAddress") or "").lower()
                if not EVM_ADDRESS_RE.fullmatch(contract):
                    continue
                decimals = _number(row.get("tokenDecimal"))
                item.update(value_wei=None, raw_amount=str(value), token_contract=contract,
                            token_symbol=str(row.get("tokenSymbol") or "")[:20] or None,
                            amount=str(scaled(value, decimals)) if decimals is not None and decimals <= 77 else None)
            found.append(item)
    found.sort(key=lambda t: (t["block"], {"direct": 0, "internal": 1, "token": 2}[t["kind"]]))
    out["transfers"] = found[:5]
    scope = ("before or in the deployment block" if last is not None
             else "at any time (the deployment block is unknown)")
    missing = f" Not read: {', '.join(out['not_read'])}." if out["not_read"] else ""
    if out["transfers"]:
        out.update(status="found", note=f"Earliest transfers received {scope}, among the first 100 of each list. Direct, inside "
                   f"contract calls and token transfers are marked. Token symbols are what each contract says.{missing} A sender is "
                   "not proof of who controls the deployer.")
    else:
        out["note"] = (f"No incoming transfer {scope} among the first 100 of each list read.{missing} "
                       "So the funding source is unknown.")
    return out


def decode_address_array(result) -> list[str] | None:
    """An ABI-encoded address[] return value, or None when it is anything else."""
    raw = str(result or "")
    if not re.fullmatch(r"0x(?:[0-9a-fA-F]{64}){2,}", raw):
        return None
    words = [raw[2 + i:66 + i] for i in range(0, len(raw) - 2, 64)]
    if int(words[0], 16) != 32 or int(words[1], 16) != len(words) - 2:
        return None
    if any(w[:24] != "0" * 24 for w in words[2:]):
        return None
    return ["0x" + w[24:].lower() for w in words[2:]]


async def diamond_facets(adapter: EVMChain, address: str) -> dict | None:
    """EIP-2535: the facet contracts a diamond forwards calls to, read with facetAddresses(). None when not a diamond."""
    try:
        result = await adapter.rpc("eth_call", [{"to": address, "data": FACET_ADDRESSES}, "latest"], cache=False)
    except ChainError:
        return None
    facets = decode_address_array(result)
    if not facets:
        return None
    unique = list(dict.fromkeys(f for f in facets if f != ZERO and f != address))
    return {"facets": unique[:MAX_FACETS], "facet_count": len(unique), "complete": len(unique) <= MAX_FACETS}


async def control_evidence(network: str, address: str, adapter: EVMChain) -> dict:
    """Proxy check and controls of a contract (and of the implementation behind a proxy, or the facets of a diamond)."""
    try:
        proxy = await detect_proxy(network, address, adapter)
    except ChainError:
        proxy = None
    implementation = (proxy or {}).get("implementation")
    is_proxy = bool((proxy or {}).get("is_proxy"))
    diamond = None if is_proxy or proxy is None else await diamond_facets(adapter, address)
    targets = [await _analyse(adapter, address, "diamond" if diamond else "proxy" if is_proxy else "contract")]
    if implementation:
        targets.append(await _analyse(adapter, implementation, "implementation"))
    for facet in (diamond or {}).get("facets", []):
        targets.append(await _analyse(adapter, facet, "facet"))
    proxy_known = proxy is not None and not (is_proxy and not implementation) and (diamond is None or diamond["complete"])
    return {"proxy": proxy, "diamond": diamond, "targets": targets, "proxy_known": proxy_known,
            "controls": summarise_controls(targets, proxy_known)}


async def _role_holders(adapter: EVMChain, address: str) -> dict:
    from app.intel.role_holders import role_holders  # S4.7: holders of AccessControl roles
    return await role_holders(adapter, address)


async def forensics(network: str, address: str, adapter: EVMChain) -> dict:
    address = adapter.validate(address).lower()
    code = await adapter.rpc("eth_getCode", [address, "latest"])
    base = {"network": network, "address": address, "retrieved_at": now_iso()}
    if code in (None, "", "0x", "0x0"):
        return {**base, "is_contract": False if code else None,
                "note": "No contract code was returned for this address, so controls and history are unknown."}
    found = await control_evidence(network, address, adapter)
    proxy, targets, proxy_known, controls, diamond = (found[k] for k in ("proxy", "targets", "proxy_known", "controls", "diamond"))
    implementation, is_proxy = (proxy or {}).get("implementation"), bool((proxy or {}).get("is_proxy"))
    emitters = [address] + ([proxy["beacon"]] if proxy and proxy.get("beacon") else [])
    from app.intel import contract_control  # imports this module
    symbol = contract_control.issuer_symbol(network, address)
    issuer = {"issuer_events": await contract_control.issuer_events(adapter, address, symbol)} if symbol else {}
    return {**base, **issuer, "is_contract": True,
            "proxy": {"status": "unknown" if proxy is None else "standard proxy" if is_proxy else "diamond" if diamond
                      else "no standard pattern",
                      "type": "EIP-2535 diamond" if diamond else (proxy or {}).get("proxy_type"), "implementation": implementation,
                      "admin": (proxy or {}).get("admin"), "beacon": (proxy or {}).get("beacon"),
                      "facets": diamond["facets"] if diamond else None,
                      "facet_count": diamond["facet_count"] if diamond else None,
                      "facets_note": None if not diamond else
                      ("Every facet was analysed." if diamond["complete"] else
                       f"Only the first {MAX_FACETS} of {diamond['facet_count']} facets were analysed; controls not found are unknown.")},
            "controls": controls,
            "source_confidence": source_confidence(targets, proxy_known),
            "restrictions": restriction_indicators(network, address, controls, targets, proxy_known),
            "analysed": [{k: t[k] for k in ("role", "address", "basis", "complete", "note")} for t in targets],
            "implementation_abi": targets[1]["abi_record"] if implementation else None,
            "owner": await current_owner(adapter, address),
            "role_holders": await _role_holders(adapter, address),
            "history": await event_history(adapter, emitters),
            "deployer_funding": await deployer_funding(adapter, address),
            "source": adapter.source_name(),
            "disclaimer": "A control is a capability, not proof of misuse. Nothing here shows that a contract is safe."}
