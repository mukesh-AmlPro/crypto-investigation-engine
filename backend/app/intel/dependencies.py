"""What a protocol contract depends on: code, admins, timelocks, price feeds and tokens (roadmap S5.8.01). Read only.

Starting at one contract, four kinds of links are read from a node: proxy storage slots, getters from a fixed list, addresses written into the code,
and the asset lists of Aave V3 and Compound V3. Each linked address is asked what it is, up to MAX_DEPTH steps and MAX_NODES addresses.

An address is only given a type when it answers like one. What did not answer, or was not looked at, stays unknown. A contract can depend on more
than its getters show, so a short list is never a sign of safety.
"""
import asyncio
import time

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.chains.abi import function_selector
from app.chains.base import ChainError, now_iso
from app.chains.evm import _abi_string
from app.intel import governance, mev_proxy, smart_account
from app.intel.contract_control import _latest
from app.intel.contract_forensics import _word_address, scan_bytecode
from app.intel.governance import ADDRESS, NET, _ask, _ask_all, plain
from app.intel.oracle_check import _words

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
MAX_DEPTH, MAX_NODES, MAX_LIST, MAX_CODE, PARALLEL, SECONDS = 3, 40, 12, 12, 6, 60
GETTERS = {  # what the answer stands for -> getters without an argument that return one address
    "control": ("owner()", "getOwner()", "admin()", "getAdmin()", "governor()", "gov()", "governance()", "guardian()", "pauseGuardian()", "authority()", "controller()",
                "timelock()", "pendingOwner()", "pendingAdmin()", "getACLManager()", "getACLAdmin()", "getPoolAdmin()", "getAuthorizer()", "ACL_MANAGER()", "vetoer()"),
    "price source": ("oracle()", "priceOracle()", "getPriceOracle()", "priceFeed()", "baseTokenPriceFeed()", "aggregator()", "getFallbackOracle()", "getPriceOracleSentinel()"),
    "token": ("token()", "asset()", "underlying()", "UNDERLYING_ASSET_ADDRESS()", "baseToken()", "token0()", "token1()", "WETH()", "WETH9()", "rewardToken()", "stakingToken()",
              "stETH()", "comp()"),
    "contract": ("factory()", "comptroller()", "vault()", "getVault()", "pool()", "POOL()", "getPool()", "router()", "ADDRESSES_PROVIDER()", "getPoolConfigurator()",
                 "interestRateModel()", "extensionDelegate()", "configurator()", "registry()", "strategy()", "bridge()", "treasury()", "feeTo()", "feeToSetter()")}
RELATION = {name: kind for kind, names in GETTERS.items() for name in names}
TESTS = ("latestRoundData()", "getMinDelay()", "delay()", "getThreshold()", "votingPeriod()", "symbol()", "decimals()")
DISTANCE = {"control": 0, "price source": 1, "contract": 2, "token": 3, "code": 4}  # who is in control is looked at first when there are more than MAX_NODES
SELECTOR = {name: function_selector(name) for name in (*RELATION, *TESTS, "getReservesList()", "numAssets()", "getSourceOfAsset(address)")}
NOTES = (
    "Only what is listed here was found. A contract can depend on more: getters with other names, roles, mappings, and contracts that it only meets in a call.",
    "A link says that one contract names another. It does not say how it is used, whether it is in use now, or that one side is responsible for the other.",
    "A wallet is an address without code. Who holds its key is not known. A contract with that role can have its own owners, which are the next step here.",
    "A type is given only when the address answers like one. A contract can imitate such answers.")


def code_addresses(code) -> list[str]:
    """20-byte constants and address-sized immutables in runtime bytecode, in order. They may be other data, so each still has to be checked."""
    try:
        raw = bytes.fromhex(str(code or "").removeprefix("0x"))
    except ValueError:
        return []
    found, i = {}, 0
    while i < len(raw):
        size = raw[i] - 0x5F if 0x60 <= raw[i] <= 0x7F else 0
        data = raw[i + 1:i + 1 + size]
        word = data if size == 20 else data[12:] if size == 32 and not any(data[:12]) else b""
        if len(word) == 20 and any(word[:4]) and word != b"\xff" * 20 and len(set(word)) > 2:
            found["0x" + word.hex()] = True
        i += 1 + size
    return list(found)


def _slots(proxy: dict) -> list[tuple[str, str, str]]:
    names = (("implementation", "code", "proxy: the code it runs"), ("admin", "control", "proxy admin slot"), ("beacon", "code", "proxy beacon slot"))
    return [(proxy[key], kind, text) for key, kind, text in names if proxy.get(key)]


# ---------------------------------------------------------------- one address
async def _list_links(adapter, address: str, has, context: dict) -> tuple[list, list[str]]:
    """Assets and price feeds from the lists of Aave V3 pools and oracles and of Compound V3 markets."""
    links, notes = [], []
    if has("getReservesList()"):
        words = _words(raw := await _ask(adapter, address, "getReservesList()"), 2)
        count = int(words[1], 16) if words and int(words[0], 16) == 32 else 0
        items = _words(raw, 2 + min(count, MAX_LIST)) if count else None
        assets = [a for a in map(_word_address, (items or [])[2:]) if a]
        context.setdefault("assets", []).extend(a for a in assets if a not in context.get("assets", []))
        links += [(a, "token", "getReservesList()") for a in assets]
        if count > len(assets):
            notes.append(f"{count - len(assets)} of {count} assets in getReservesList() are not shown.")
    if has("numAssets()"):
        word = _words(await _ask(adapter, address, "numAssets()"), 1)
        count = int(word[0], 16) if word else 0
        count = count if count < 256 else 0
        for i in range(min(count, MAX_LIST)):
            info = _words(await _ask(adapter, address, "getAssetInfo(uint8)", i), 3)
            for part, kind in zip((info or [])[1:], ("token", "price source")):
                if (a := _word_address(part)) and int(a, 16):
                    links.append((a, kind, f"getAssetInfo({i})"))
        if count > MAX_LIST:
            notes.append(f"{count - MAX_LIST} of {count} assets in getAssetInfo() are not shown.")
    if has("getSourceOfAsset(address)") and context.get("assets"):
        for asset in context["assets"][:MAX_LIST]:
            source = _word_address(await _ask(adapter, address, "getSourceOfAsset(address)", int(asset, 16)))
            if source and int(source, 16):
                links.append((source, "price source", f"getSourceOfAsset({asset[:10]}…)"))
    return links, notes


def _type(code_state: str, answers: dict, failed: set) -> str:
    """The first type whose test was answered. A test that could not be asked makes the types after it uncertain."""
    if code_state == "none":
        return "wallet"
    if code_state == "delegated":
        return "wallet with delegated code"
    for kind, tests in (("price feed", ("latestRoundData()",)), ("timelock", ("getMinDelay()",)), ("Safe", ("getThreshold()",)), ("Governor", ("votingPeriod()",)),
                        ("token", ("symbol()", "decimals()")), ("timelock", ("delay()",))):
        if all(answers.get(t) for t in tests):
            return kind
        if failed & set(tests):
            return "unknown"
    return "contract, type not known"


async def _look(adapter, network: str, address: str, root: bool, context: dict, as_code: bool) -> tuple[dict, list]:
    """(what the address is, its links as (address, relation, how)). ChainError when the node did not answer."""
    code = await adapter.rpc("eth_getCode", [address, "latest"], cache=False)
    state, delegate = smart_account.parse_code(code)
    if state == "unknown":
        return {"type": "unknown", "detail": None, "notes": ["The node gave no readable code."]}, []
    if state != "contract":
        return {"type": _type(state, {}, set()), "detail": None, "notes": []}, [(delegate, "code", "EIP-7702 delegation")] if delegate else []
    if as_code:  # the code of a proxy has no state of its own that counts; what it names is read through the proxy
        return {"type": "code used by another contract", "detail": None, "notes": []}, []
    proxy, notes = await mev_proxy.detect_proxy(network, address, adapter), []
    links, body, known = _slots(proxy), code, True
    if proxy["is_proxy"]:
        target = await adapter.rpc("eth_getCode", [proxy["implementation"], "latest"], cache=False) if proxy["implementation"] else None
        known = smart_account.parse_code(target)[0] == "contract"
        body = target if known else code
        if not known:
            notes.append("The code behind this proxy could not be read, so its getters may be missing here.")
    pushed = scan_bytecode(body)[0] | scan_bytecode(code)[0]
    asked_all = root or not known or len(pushed) < 4  # some compilers keep the selectors where this scan does not see them
    has = lambda name: asked_all or SELECTOR[name] in pushed
    names = [n for n in (*TESTS, *RELATION) if has(n)]
    got, failed = await _ask_all(adapter, address, [(n,) for n in names])
    answers = dict(zip(names, got))
    if failed:
        notes.append(f"{len(failed)} question(s) could not be asked just now: {', '.join(failed[:8])}.")
    for name in names:
        value = _word_address(answers[name]) if name in RELATION and len(answers[name] or "") == 66 else None
        if value and int(value, 16) >> 32:  # small numbers are not addresses
            links.append((value, RELATION[name], name))
        elif value and not int(value, 16) and name in ("owner()", "admin()", "getOwner()"):
            notes.append(f"{name} is the zero address. Other admins or roles may still exist.")
    try:
        more, said = await _list_links(adapter, address, has, context)
        links, notes = links + more, notes + said
    except ChainError:
        notes.append("Its asset list could not be read, so assets and price feeds are missing here.")
    kind = _type(state, answers, set(failed))
    if proxy["proxy_type"] and proxy["proxy_type"].startswith("Safe") and kind == "unknown":
        kind = "Safe"
    seen, extra = {a for a, _, _ in links} | {address}, [a for a in dict.fromkeys(code_addresses(body) + code_addresses(code)) if a]
    extra = [a for a in extra if a not in seen]
    checked = await asyncio.gather(*(adapter.rpc("eth_getCode", [a, "latest"], cache=False) for a in extra[:MAX_CODE]), return_exceptions=True)
    for a, value in zip(extra, checked):
        if isinstance(value, BaseException) and not isinstance(value, ChainError):
            raise value
        if isinstance(value, str) and smart_account.parse_code(value)[0] == "contract":
            links.append((a, "contract", "written in the code"))
    unclear = sum(isinstance(v, ChainError) for v in checked) + max(0, len(extra) - MAX_CODE)
    if unclear:
        notes.append(f"{unclear} more value(s) in the code could be addresses and were not checked.")
    seconds = answers.get("getMinDelay()") or answers.get("delay()")
    text = lambda name: plain(_abi_string(answers.get(name) or "") or "", 40)
    detail = f"minimum wait {int(seconds, 16)} seconds" if kind == "timelock" and len(seconds) == 66 and int(seconds, 16) < 1 << 40 else \
        f"{int(answers['getThreshold()'], 16)} signature(s) needed" if kind == "Safe" and len(answers.get("getThreshold()") or "") == 66 else text("symbol()") if kind == "token" else None
    if kind == "price feed":
        try:
            detail = plain(_abi_string(await _ask(adapter, address, "description()") or "") or "", 80)
        except ChainError:
            detail = None
    return {"type": kind, "detail": detail or None, "proxy": proxy["proxy_type"], "notes": notes}, links


# ---------------------------------------------------------------- the graph
async def graph(network: str, address: str, tenant_id: str = "default", depth: int = 2, adapter=None) -> dict:
    adapter, address, first_block = await governance._contract(network, address, adapter)
    depth, deadline, gate = max(1, min(depth, MAX_DEPTH)), time.monotonic() + SECONDS, asyncio.Semaphore(PARALLEL)
    nodes, edges, context = {address: {"address": address, "step": 0}}, {}, {}
    codes, level, far = set(), [address], {address: 0}

    async def look(a):
        async with gate:
            left = deadline - time.monotonic()
            if left <= 0:
                return {"type": "unknown", "detail": None, "notes": [], "not_read": "the time limit was reached"}, []
            try:
                return await asyncio.wait_for(_look(adapter, network, a, a == address, context, a in codes), left)
            except (ChainError, asyncio.TimeoutError, ValueError, TypeError, IndexError, OverflowError) as exc:
                return {"type": "unknown", "detail": None, "notes": [], "not_read": "the time limit was reached" if isinstance(exc, asyncio.TimeoutError) else
                        "the node did not answer" if isinstance(exc, ChainError) else "an answer could not be read"}, []
    for step in range(depth + 1):
        found = await asyncio.gather(*(look(a) for a in level))
        after = []
        for a, (about, links) in zip(level, found):
            nodes[a].update(about)
            if step == depth:  # the last step says what an address is; its own links are not followed
                nodes[a]["links_not_followed"] = len({to for to, _, _ in links if to not in nodes})
                links = [link for link in links if link[0] in nodes]
            for to, relation, how in links:
                if to == a:
                    continue
                edge = edges.setdefault((a, to, relation), {"from": a, "to": to, "relation": relation, "how": []})
                if how not in edge["how"]:
                    edge["how"].append(how)
                far[to] = min(far.get(to, 99), far[a] + DISTANCE[relation])
                if to not in nodes:
                    nodes[to] = {"address": to, "step": step + 1}
                    after.append(to)
                    if relation == "code":
                        codes.add(to)
        room = max(0, MAX_NODES - (len(nodes) - len(after)))
        after.sort(key=far.get)
        for a in after[room:]:
            nodes[a].update(type="unknown", detail=None, notes=[], not_read=f"only {MAX_NODES} addresses are looked at")
        level = after[:room]
        if not level:
            break
    facts, loaded = governance._facts(network, list(nodes), tenant_id)
    try:
        last_block = await _latest(adapter)
    except (ChainError, ValueError):
        last_block = None
    rows = [{**n, "facts": facts.get(a)} for a, n in nodes.items()]
    unread = sum(bool(n.get("not_read")) for n in rows)
    count = {}
    for n in rows[1:]:
        count[n["type"]] = count.get(n["type"], 0) + 1
    notes = [f"{unread} address(es) were found but not looked at, so their type and what they depend on are unknown."] if unread else []
    if beyond := sum(n.get("links_not_followed", 0) for n in rows):
        notes.append(f"The addresses of the last step name {beyond} more. Start there, or ask for more steps, to see them.")
    if not loaded:
        notes.append("No sanctions list is loaded, so the addresses were not checked against one.")
    return {"network": network, "address": address, "depth": depth, "nodes": rows, "edges": list(edges.values()), "types": count, "unknown_total": count.get("unknown", 0),
            "complete": False, "sanctions_checked": loaded, "read": {"from_block": first_block, "to_block": last_block}, "notes": notes + list(NOTES),
            "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/dependencies/{address}")
async def protocol_dependencies(network: str = NET, address: str = ADDRESS, depth: int = Query(2, ge=1, le=MAX_DEPTH), user=Depends(get_current_user)):
    return await governance._metered(user, lambda: graph(network, address, user.get("tenant_id", "default"), depth))
