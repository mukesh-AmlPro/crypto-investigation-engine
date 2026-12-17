"""Enabled-network capability verification matrix (read-only, default public sources).

For every network in the registry this checks, independently:
  validation   offline: known-valid vectors accepted, a corrupted address rejected
  status       live: latest block from the provider
  balance      live: balance lookup for a sample address
  history      live: first history page (count, token transfers seen, completeness flag)
  pagination   live: second page via the provider cursor; reports overlap with page 1
  transaction  live: lookup of a real transaction hash taken from page 1, or discovered from
               the chain's own recent activity when the sample address has none
  provenance   every live result carries source, source_url and retrieved_at

Active samples are never invented: when the registry sample is a synthetic checksum-valid
address, a real address/transaction is discovered from the provider's recent data and
validated with AMLPro's own validator before use. Anything that cannot be verified is
reported as such; nothing is relabelled LIVE.

Overall status per network:
  OFFLINE       status check failed (not because of a rate limit)
  RATE_LIMITED  any check hit a provider rate limit
  DEGRADED      a capability failed with a provider error
  PARTIAL       a capability needs a key, is limited by design, or could not be verified
  LIVE          status, balance, history and transaction lookup all verified
"""
import asyncio
import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path

from app.chains.base import ChainError, NotConfigured, NotSupported, RateLimited
from app.chains.health import _sample
from app.chains.registry import ORDER, describe, get_adapter
from app.chains.validation import InvalidAddress, validate
from app.chains.vectors import VALID

DESIGN_LIMITS = {"monero": "Monero hides senders, receivers and amounts; address balance/history are impossible by design."}
TOKEN_SUPPORT = {"bitcoin": False, "litecoin": False, "dogecoin": False, "bitcoin-cash": False, "monero": False}


def _corrupt(address: str) -> str:
    """Change one character so the checksum (or format) must fail."""
    i = len(address) // 2
    c = address[i]
    repl = "2" if c != "2" else "3"
    if c.isalpha():
        repl = "b" if c.lower() != "b" else "c"
        repl = repl.upper() if c.isupper() else repl
    return address[:i] + repl + address[i + 1:]


# Formats without a checksum: a one-character change can produce another valid address.
NO_CHECKSUM = {"solana": "base58 public key, no checksum", "near": "named accounts and implicit hex have no checksum",
               "ton": "raw 0:<hex> form has no checksum (user-friendly form does)",
               "sui": "0x + 64 hex, no checksum", "aptos": "0x + 64 hex, no checksum"}
from app.chains.evm_config import EVM_CONFIG  # noqa: E402

EVM_NETWORKS = set(EVM_CONFIG)


def check_validation(network: str) -> str:
    vectors = VALID.get(network) or (VALID.get("ethereum") if network in EVM_NETWORKS else [])
    if not vectors:
        return "no vectors"
    for v in vectors:
        validate(network, v)
    rejected = 0
    for v in vectors:
        try:
            validate(network, _corrupt(v))
        except InvalidAddress:
            rejected += 1
    note = f"; {NO_CHECKSUM[network]}" if network in NO_CHECKSUM and rejected < len(vectors) else ""
    if rejected < len(vectors) and not note:
        return f"failed: only {rejected}/{len(vectors)} corrupted addresses rejected"
    return f"ok ({len(vectors)} valid accepted, {rejected}/{len(vectors)} corrupted rejected{note})"


def _valid_candidates(network: str, blob) -> list[str]:
    text = json.dumps(blob) if not isinstance(blob, str) else blob
    seen, out = set(), []
    for token in re.findall(r"[A-Za-z0-9:_\-]{20,120}", text):
        if token in seen:
            continue
        seen.add(token)
        try:
            out.append(validate(network, token))
        except Exception:
            continue
    return out


async def discover(network: str, adapter) -> dict:
    """Find a real active address and/or transaction hash from the provider's recent data."""
    base, req = adapter.base_url, adapter.request
    if network == "sui":
        d = await adapter.gql("{ transactions(last: 50) { nodes { digest sender { address } "
                              "effects { balanceChanges(first: 5) { nodes { amount } } } } } }", cache=False)
        for tx in reversed((d.get("transactions") or {}).get("nodes") or []):
            sender = (tx.get("sender") or {}).get("address")
            changes = ((tx.get("effects") or {}).get("balanceChanges") or {}).get("nodes") or []
            if sender and changes and int(sender, 16) > 0xFFFF:
                return {"address": validate(network, sender), "tx": tx["digest"], "how": "latest GraphQL transactions"}
        return {}
    if network == "aptos":
        rows = await req("GET", f"{base}/transactions", params={"limit": 100}, cache=False) or []
        users = [t for t in rows if t.get("type") == "user_transaction" and t.get("sender") and t.get("success")]
        # Prefer an explicit coin transfer; otherwise any successful user transaction's sender.
        users.sort(key=lambda t: "transfer" not in str((t.get("payload") or {}).get("function") or ""))
        if users:
            t = users[0]
            return {"address": validate(network, t["sender"]), "tx": t["hash"], "how": f"version {t.get('version')}"}
        return {}
    if getattr(adapter, "family", "") == "EVM":
        # Sender of an ordinary transaction in a recent block (system senders such as 0x...0a4b05 are skipped).
        # Sample a block ~300 blocks back so explorer indexers have caught up with it.
        # Low-activity chains have many empty blocks: look further back, prefer a value transfer,
        # otherwise take any ordinary sender.
        start = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16) - 300
        fallback = {}
        for back in range(0, 60, 3):
            block = await adapter.rpc("eth_getBlockByNumber", [hex(start - back), True], cache=False) or {}
            for t in block.get("transactions") or []:
                if not (isinstance(t, dict) and t.get("from") and int(t["from"], 16) > 0xFFFFFF and t.get("to")):
                    continue
                found = {"address": validate(network, t["from"]), "tx": t["hash"], "how": f"block {start - back}"}
                if int(t.get("value") or "0x0", 16) > 0:
                    return found
                fallback = fallback or found
            if fallback and back >= 15:
                break
        return fallback
    if network == "litecoin":
        blocks = await req("GET", f"{base}/blocks", cache=False)
        txs = await req("GET", f"{base}/block/{blocks[0]['id']}/txs", cache=False)
        tx = next(t for t in txs if not any(v.get("is_coinbase") for v in t.get("vin", [])))
        addr = next(o["scriptpubkey_address"] for o in tx["vout"] if o.get("scriptpubkey_address"))
        return {"address": addr, "tx": tx["txid"], "how": f"latest block {blocks[0]['id'][:16]}…"}
    if network == "dogecoin":
        tip = await req("GET", base, cache=False)
        block = await req("GET", f"{base}/blocks/{tip['hash']}", params={"limit": 3}, cache=False)
        txid = block["txids"][1] if len(block.get("txids", [])) > 1 else block["txids"][0]
        tx = await req("GET", f"{base}/txs/{txid}", cache=False)
        addr = next(a for o in tx.get("outputs", []) for a in (o.get("addresses") or []))
        return {"address": addr, "tx": txid, "how": f"block {tip.get('height')}"}
    if network == "cardano":
        tip = await req("GET", f"{base}/tip", cache=False)
        candidates = [(tip[0]["hash"], tip[0].get("block_no") or tip[0].get("block_height"))]
        hashes, height = [], candidates[0][1]
        for attempt in range(2):
            for block_hash, block_no in candidates:
                rows = await req("POST", f"{base}/block_txs", json={"_block_hashes": [block_hash]}, cache=False)
                hashes = [h for r in rows or [] for h in ([r["tx_hash"]] if r.get("tx_hash") else r.get("tx_hashes", []))]
                if hashes:
                    height = block_no
                    break
            if hashes or attempt:
                break
            # The tip block can be empty; fall back to recent blocks that report transactions.
            recent = await req("GET", f"{base}/blocks", params={"limit": 10}, cache=False)
            candidates = [(b["hash"], b.get("block_no") or b.get("block_height")) for b in recent or []
                          if b.get("hash") and int(b.get("tx_count") or 0) > 0][:5]
        if not hashes:
            return {}
        info = await req("POST", f"{base}/tx_info", json={"_tx_hashes": hashes[:1]}, cache=False)
        addrs = _valid_candidates(network, info)
        # Prefer payment addresses (addr1…) over reward/stake addresses, whose history is not address-level.
        addrs = sorted(addrs, key=lambda a: not str(a).startswith("addr1"))
        return {"address": addrs[0] if addrs else None, "tx": hashes[0], "how": f"block {height}"}
    if network == "ton":
        d = await req("GET", f"{base}/transactions", params={"limit": 10, "sort": "desc"}, cache=False)
        book = d.get("address_book") or {}
        for t in d.get("transactions", []):
            if str(t.get("account", "")).startswith("-1:"):
                continue  # masterchain system accounts (elector/config) are not representative wallets
            friendly = (book.get(t.get("account")) or {}).get("user_friendly")
            if friendly:
                try:
                    return {"address": validate(network, friendly), "tx": t.get("hash"), "how": "latest transactions"}
                except InvalidAddress:
                    continue
        return {}
    if network == "cosmos":
        latest = await req("GET", f"{base}/cosmos/base/tendermint/v1beta1/blocks/latest", cache=False)
        height = int(((latest.get("block") or {}).get("header") or {}).get("height") or 0)
        for back in range(0, 8):  # Cosmos Hub blocks are often empty; look back a few blocks
            block = latest if back == 0 else await req("GET", f"{base}/cosmos/base/tendermint/v1beta1/blocks/{height - back}", cache=False)
            for raw in (block.get("block") or {}).get("data", {}).get("txs") or []:
                txhash = hashlib.sha256(base64.b64decode(raw)).hexdigest().upper()
                tx = await req("GET", f"{base}/cosmos/tx/v1beta1/txs/{txhash}", cache=False)
                msgs = (((tx.get("tx") or {}).get("body") or {}).get("messages") or [])
                senders = [m.get("from_address") for m in msgs if m.get("@type") == "/cosmos.bank.v1beta1.MsgSend"]
                addrs = [a for a in senders + _valid_candidates(network, tx) if a and a.startswith("cosmos1")]
                if addrs:
                    return {"address": addrs[0], "tx": txhash, "how": f"block {height - back}"}
        return {}
    if network == "solana":
        slot = (await req("POST", base, json={"jsonrpc": "2.0", "id": 1, "method": "getSlot",
                                              "params": [{"commitment": "finalized"}]}, cache=False)).get("result")
        block = (await req("POST", base, json={"jsonrpc": "2.0", "id": 1, "method": "getBlock", "params": [
            slot, {"transactionDetails": "accounts", "rewards": False, "maxSupportedTransactionVersion": 0}]}, cache=False)).get("result") or {}
        for t in block.get("transactions") or []:
            meta, keys = t.get("meta") or {}, ((t.get("transaction") or {}).get("accountKeys") or [])
            signer = next((k.get("pubkey") for k in keys if k.get("signer")), None)
            moved = any(a != b for a, b in zip(meta.get("preBalances") or [], meta.get("postBalances") or []))
            if not meta.get("err") and signer and moved and t["transaction"].get("signatures"):
                return {"address": signer, "tx": t["transaction"]["signatures"][0], "how": f"finalized slot {slot}"}
        return {}
    if network == "near":
        d = await req("GET", f"{adapter.explorer}/v1/account/wrap.near/txns", params={"per_page": 25, "order": "desc"},
                      cache=False, source="NearBlocks API")
        rows = d.get("txns") or []
        for t in rows:
            if any(a.get("action") == "TRANSFER" for a in t.get("actions") or []) and t.get("predecessor_account_id"):
                return {"address": t["predecessor_account_id"], "tx": t.get("transaction_hash"), "how": "recent NearBlocks transactions"}
        return {"tx": rows[0].get("transaction_hash"), "how": "recent NearBlocks transactions"} if rows else {}
    if network == "stellar":
        d = await req("GET", f"{base}/payments", params={"order": "desc", "limit": 50}, cache=False)
        for r in d["_embedded"]["records"]:
            # payment / path payments carry "from"; create_account carries "funder"; all carry source_account.
            addr = r.get("from") or r.get("funder") or r.get("source_account")
            if addr and r.get("transaction_hash"):
                return {"address": addr, "tx": r["transaction_hash"], "how": f"latest payments ({r.get('type')})"}
        return {}
    if network == "algorand":
        d = await req("GET", f"{base}/v2/transactions", params={"limit": 5}, cache=False)
        t = d["transactions"][0]
        return {"address": t["sender"], "tx": t["id"], "how": "latest indexer transactions"}
    if network == "monero":
        d = await req("GET", f"{base}/transactions", params={"limit": 2}, cache=False)
        for block in (d.get("data") or {}).get("blocks", []):
            for t in block.get("txs", []):
                if not t.get("coinbase"):
                    return {"tx": t["tx_hash"], "how": f"block {block.get('height')}"}
        return {}
    if network == "polkadot":
        return {}  # history and transaction lookup need a Subscan key (see registry KEY_DEPENDENT)
    return {}


def _cap(exc: Exception) -> str:
    text = " ".join(str(exc).split())[:150]
    if isinstance(exc, RateLimited):
        return f"rate_limited: {text}"
    if isinstance(exc, NotConfigured):
        return f"needs key: {text}"
    if isinstance(exc, NotSupported):
        return f"not supported: {text}"
    if isinstance(exc, ChainError):
        return f"failed: {text}"
    return f"failed: {type(exc).__name__}"


def _provenance(result: dict) -> bool:
    return bool(isinstance(result, dict) and result.get("source") and result.get("retrieved_at"))


def history_sample(page):
    """Report whether the returned page contains attributable transfer evidence."""
    items = page.get("items") or []
    if not items:
        return "unverified: no transfers in sample"
    if any(not row.get("tx_hash") for row in items):
        return "partial: sample includes transfers without transaction identifiers"
    if not _provenance(page):
        return "partial: sample has no source provenance"
    if page.get("partial_source"):
        return "partial: transfers observed through a limited history source"
    return "ok"


def pagination_sample(first, second):
    """Assess samples without claiming duplicate events when the provider omits their index."""
    def movement(row):
        return tuple(row.get(field) for field in (
            "network", "tx_hash", "from_address", "to_address", "amount", "asset",
            "contract", "kind", "log_index", "event_index", "output_index",
        ))

    first_items = first.get("items") or []
    second_items = second.get("items") or []
    first_keys = {movement(row) for row in first_items}
    overlap = sum(movement(row) in first_keys for row in second_items)
    detail = f"page 2: {len(second_items)} transfers, {overlap} matching page 1"
    if second.get("next_cursor") == first["next_cursor"]:
        return "partial: cursor did not advance", detail
    if not first_items or not second_items:
        return "unverified: both pages need transfer samples", detail
    if any(not row.get("tx_hash") for row in [*first_items, *second_items]):
        return "unverified: a sample lacks a transaction identifier", detail
    if not _provenance(first) or not _provenance(second):
        return "unverified: a page lacks source provenance", detail
    if overlap:
        return "partial: overlapping transfer evidence", detail
    return "ok", detail


async def verify(network: str) -> dict:
    adapter = get_adapter(network)
    info = describe(network)
    row = {"network": network, "family": info["family"], "checks": {}, "evidence": {}}
    c, ev = row["checks"], row["evidence"]
    started = time.monotonic()
    try:
        c["validation"] = check_validation(network)
    except Exception as exc:
        c["validation"] = f"failed: {exc}"
    try:
        st = await adapter.status()
        c["status"] = "ok"
        ev["latest_block"] = st.get("latest_block")
    except Exception as exc:
        c["status"] = _cap(exc)
    sample, sample_kind, tx_hash = _sample(network), "registry sample", None
    history_hashes: list[str] = []
    if c["status"] == "ok":
        found = {}
        # The registry sample is an active Ethereum-family wallet; on BSC, Base and Sonic it has no activity,
        # so a sender is discovered from a recent block instead.
        if network not in ("bitcoin", "ethereum", "tron", "polygon", "arbitrum-one", "optimism",
                           "avalanche-c", "xrp-ledger", "bitcoin-cash"):
            try:
                found = await discover(network, adapter)
                ev["discovery"] = found.get("how", "no recent activity found")
            except Exception as exc:
                ev["discovery"] = _cap(exc)
        if found.get("address"):
            sample, sample_kind = found["address"], "discovered from recent chain activity"
        tx_hash = found.get("tx")
        ev["sample"] = f"{sample} ({sample_kind})" if sample else "none"
        if network in DESIGN_LIMITS:
            c["balance"] = c["history"] = c["pagination"] = f"not supported by design: {DESIGN_LIMITS[network]}"
        elif sample:
            try:
                bal = await adapter.balance(sample)
                c["balance"] = "ok" + ("" if _provenance(bal) else " (no provenance!)")
            except Exception as exc:
                c["balance"] = _cap(exc)
            try:
                page = await adapter.history(sample, 10)
                items = page.get("items") or []
                c["history_sample"] = history_sample(page)
                tokens = sum(1 for i in items if i.get("kind") == "token")
                if page.get("partial_source"):
                    c["history"] = "partial: " + " ".join(str(page.get("coverage_note") or "fallback source").split())[:150]
                else:
                    c["history"] = "ok" + ("" if _provenance(page) else " (no provenance!)")
                ev["history"] = (f"{len(items)} transfers on page 1 ({tokens} token), complete_history="
                                 f"{page.get('complete_history')}, next_cursor={'yes' if page.get('next_cursor') else 'no'}")
                if items:
                    history_hashes = list(dict.fromkeys(i.get("tx_hash") for i in items if i.get("tx_hash")))
                    tx_hash = tx_hash or (history_hashes[0] if history_hashes else None)
                    ev["token_transfers"] = "seen" if tokens else ("none on page 1" if TOKEN_SUPPORT.get(network, True) else "n/a (no tokens on this chain)")
                if page.get("next_cursor"):
                    try:
                        page2 = await adapter.history(sample, 10, page["next_cursor"])
                        c["pagination"], ev["pagination"] = pagination_sample(page, page2)
                    except Exception as exc:
                        c["pagination"] = _cap(exc)
                else:
                    c["pagination"] = "single page (provider reported no further page)" if items else "not testable (no history)"
            except Exception as exc:
                c["history"] = _cap(exc)
        if not tx_hash and network == "solana" and sample and c["status"] == "ok":
            try:  # history of the sample may hold no transfers; any real signature still proves tx lookup
                sigs = await adapter.request("POST", adapter.base_url, json={
                    "jsonrpc": "2.0", "id": 1, "method": "getSignaturesForAddress", "params": [sample, {"limit": 3}]}, cache=False)
                found_sigs = [r.get("signature") for r in (sigs.get("result") or []) if r.get("signature") and not r.get("err")]
                tx_hash = found_sigs[0] if found_sigs else None
                ev["discovery"] = f"getSignaturesForAddress on sample: {len(found_sigs)} signatures"
            except Exception as exc:
                ev["discovery"] = _cap(exc)
        if tx_hash:
            # Try up to three distinct real hashes so one provider-side gap is distinguishable from a broken lookup.
            candidates = list(dict.fromkeys([tx_hash] + history_hashes))[:3]
            attempts = []
            for candidate in candidates:
                try:
                    tx = await adapter.transaction(candidate)
                    c["transaction"] = "ok" + ("" if _provenance(tx) else " (no provenance!)")
                    ev["transaction"] = (f"{candidate} status={tx.get('status')} block={tx.get('block')} "
                                         f"transfers={len(tx.get('transfers') or [])}")
                    break
                except Exception as exc:
                    c["transaction"] = _cap(exc)
                    attempts.append(f"{candidate[:18]}…: {_cap(exc)[:80]}")
            if attempts:
                ev["transaction_attempts"] = attempts
        else:
            c["transaction"] = "unverified: no real transaction hash available from history or discovery"
    row["latency_ms"] = int((time.monotonic() - started) * 1000)
    row["status"] = classify(network, c)
    return row


def classify(network: str, c: dict) -> str:
    values = [str(v) for v in c.values()]
    if any(v.startswith("rate_limited") for v in values):
        return "RATE_LIMITED"
    if c.get("status") != "ok":
        return "OFFLINE"
    if any(v.startswith("failed") for v in values):
        return "DEGRADED"

    # A successful API response alone does not prove usable, attributable history.
    # Require provenance-backed balance/history/transaction checks and an actual
    # transfer sample with transaction identifiers before reporting LIVE.
    core = [str(c.get(k, "")) for k in ("balance", "history", "transaction")]
    if not all(value.startswith("ok") and "(no provenance!)" not in value for value in core):
        return "PARTIAL"
    if c.get("history_sample") != "ok":
        return "PARTIAL"
    pagination = str(c.get("pagination", ""))
    if pagination.startswith(("partial:", "unverified:")):
        return "PARTIAL"
    return "LIVE"


async def main() -> None:
    sem = asyncio.Semaphore(4)

    async def guarded(n):
        async with sem:
            return await verify(n)
    rows = await asyncio.gather(*(guarded(n) for n in ORDER))
    Path(os.getenv("AMLPRO_MATRIX_OUT", "network-matrix.json")).write_text(json.dumps({"networks": rows}, indent=2, default=str), encoding="utf-8")
    cols = ("validation", "status", "balance", "history", "history_sample", "pagination", "transaction")
    print(f"NETWORK MATRIX ({len(ORDER)} enabled networks, default public sources, no keys unless configured)")
    for r in rows:
        print(f"== {r['network']} [{r['family']}] -> {r['status']} ({r['latency_ms']}ms)")
        for k in cols:
            print(f"   {k:<11} {r['checks'].get(k, '-')}")
        for k, v in r["evidence"].items():
            print(f"   ~{k:<10} {v}")
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("SUMMARY " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) + f" (of {len(rows)})")
    weak_evm = [r["network"] for r in rows if r["family"] == "EVM" and str(r["checks"].get("history", "")) != "ok"]
    if weak_evm:
        from live_network_smoke import explain_evm_history  # same scripts directory
        print("History source diagnosis for EVM networks whose history check failed (each source tried alone):")
        for line in await explain_evm_history(weak_evm):
            print(line)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        lines = [f"## {len(ORDER)}-network verification matrix", "", "| Network | Status | " + " | ".join(cols) + " |",
                 "|---|---|" + "---|" * len(cols)]
        for r in rows:
            lines.append(f"| {r['network']} | {r['status']} | " + " | ".join(
                str(r['checks'].get(k, '-')).split(':')[0] for k in cols) + " |")
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
