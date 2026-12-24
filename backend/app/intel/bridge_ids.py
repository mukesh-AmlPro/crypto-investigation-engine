"""Bridge message identifiers read from EVM receipt logs: CCTP v1, Across and OP-stack withdrawals.

Any contract can emit an event of the same shape, so a log counts only when the emitting address is the
one the bridge's operator documents for that network. Each address below was compared with the operator's
documentation page and checked read-only on chain (2026-12-24): it has code and has emitted the event.
CCTP domain numbers were read from each contract's localDomain().

Sources:
  CCTP v1   developers.circle.com/cctp/v1/evm-smart-contracts
            developers.circle.com/cctp/v1/message-format
  Across    docs.across.to/developer-docs/developers/contract-addresses (one page per network)
            docs.across.to/introduction/tracking-deposits
  OP-stack  specs.optimism.io/protocol/withdrawals.html
            specs.optimism.io/protocol/predeploys.html
            portal addresses: label_packs/official_bridges.json

Circle switched deposits through CCTP v1 off on 1 December 2026 (except Noble), so v1 covers older transfers only.
Not read: CCTP v2 (its nonce is not in the source log), OP-stack and Arbitrum deposits, Arbitrum
withdrawals, LayerZero, Wormhole. Hyperlane is in evm_bridge.py.
"""
from app.chains.abi import keccak256
from app.chains.evm_config import EVM_CONFIG

CCTP, ACROSS, OP = "Circle CCTP v1", "Across", "OP-stack withdrawal"

CCTP_V1 = {  # network: (MessageTransmitter, domain)
    "ethereum": ("0x0a992d191deec32afe36203ad87d7d289a738f81", 0),
    "avalanche-c": ("0x8186359af5f57fbb40c6b14a588d2a59c0c29880", 1),
    "optimism": ("0x4d41f22c5a0e5c74090899e5a8fb597a8842b3e8", 2),
    "arbitrum-one": ("0xc30362313fbba5cf9163f0bb16a0e01f01a896ca", 3),
    "base": ("0xad09780d193884d503182ad4588450c416d6f9d4", 6),
    "polygon": ("0xf3be9355363857f3e001be68856a2f96b4c39ba9", 7),
}
ACROSS_SPOKE = {
    "ethereum": "0x5c7bcd6e7de5423a257d81b442095a1a6ced35c5",
    "optimism": "0x6f26bf09b1c792e3228e5467807a900a503c0281",
    "arbitrum-one": "0xe35e9842fceaca96570b734083f4a58e8f7c5f2a",
    "base": "0x09aea4b2242abc8bb4bb78d537a67a245a7bec64",
    "polygon": "0x9295ee1d8c5b022be115a2ad3c30c72e34e7f096",
}
L2_MESSAGE_PASSER = "0x4200000000000000000000000000000000000016"
OP_PORTAL = {  # L2 network: its OptimismPortal on Ethereum
    "optimism": "0xbeb5fc579115071764c7423a4f12edde41f106ed",
    "base": "0x49048044d57e1c92a77f79988d21fa8faf74e97e",
}


def _topic(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


T_CCTP_SENT = _topic("MessageSent(bytes)")
T_CCTP_RECEIVED = _topic("MessageReceived(address,uint32,uint64,bytes32,bytes)")
T_DEPOSITED = _topic("FundsDeposited(bytes32,bytes32,uint256,uint256,uint256,uint256,uint32,uint32,uint32,bytes32,bytes32,bytes32,bytes)")
T_FILLED = _topic("FilledRelay(bytes32,bytes32,uint256,uint256,uint256,uint256,uint256,uint32,uint32,bytes32,bytes32,bytes32,bytes32,bytes32,(bytes32,bytes32,uint256,uint8))")
T_PASSED = _topic("MessagePassed(uint256,address,address,uint256,uint256,bytes,bytes32)")
T_PROVEN = _topic("WithdrawalProven(bytes32,address,address)")
T_FINALIZED = _topic("WithdrawalFinalized(bytes32,bool)")


def _hex(value) -> bytes:
    if not isinstance(value, str) or not value.startswith("0x") or len(value) > 200_000:
        raise ValueError("not hex")
    return bytes.fromhex(value[2:])


def _words(data: bytes, minimum: int) -> list[bytes]:
    if len(data) % 32 or len(data) < 32 * minimum:
        raise ValueError("short data")
    return [data[i:i + 32] for i in range(0, len(data), 32)]


def _int(word: bytes) -> int:
    return int.from_bytes(word, "big")


def _dynamic(data: bytes, head_index: int) -> bytes:
    offset = _int(data[32 * head_index:32 * head_index + 32])
    length = _int(data[offset:offset + 32])
    out = data[offset + 32:offset + 32 + length]
    if offset + 32 > len(data) or len(out) != length:
        raise ValueError("bad offset")
    return out


def _chain_id(network: str) -> int:
    return EVM_CONFIG[network][2]


def _decode(network: str, topic: str, emitter: str, topics: list[bytes], data: bytes) -> dict | None:
    """One event, None when the emitter is not the documented contract, ValueError when malformed."""
    if topic in (T_CCTP_SENT, T_CCTP_RECEIVED):
        transmitter, domain = CCTP_V1.get(network, (None, None))
        if emitter != transmitter:
            return None
        if topic == T_CCTP_SENT:
            message = _dynamic(data, 0)
            if len(message) < 116 or _int(message[:4]) != 0 or _int(message[4:8]) != domain:
                raise ValueError("not a v1 message from this domain")
            return {"protocol": CCTP, "kind": "sent", "id": f"domain {domain} nonce {_int(message[12:20])}",
                    "to_domain": _int(message[8:12]), "match": (message[20:52], message[116:])}
        words = _words(data, 4)
        return {"protocol": CCTP, "kind": "done", "id": f"domain {_int(words[0])} nonce {_int(topics[2])}",
                "match": (words[1], _dynamic(data, 2))}
    if topic in (T_DEPOSITED, T_FILLED):
        if emitter != ACROSS_SPOKE.get(network):
            return None
        if topic == T_DEPOSITED:
            w = _words(data, 10)
            return {"protocol": ACROSS, "kind": "sent", "id": f"origin chain {_chain_id(network)} deposit {_int(topics[2])}",
                    "to_chain": _int(topics[1]), "match": (w[0], w[1], w[2], w[3], topics[3], w[7])}
        w = _words(data, 15)
        return {"protocol": ACROSS, "kind": "done", "id": f"origin chain {_int(topics[1])} deposit {_int(topics[2])}",
                "match": (w[0], w[1], w[2], w[3], w[8], w[9])}
    if topic == T_PASSED:
        if network not in OP_PORTAL or emitter != L2_MESSAGE_PASSER:
            return None
        return {"protocol": OP, "kind": "sent", "id": "0x" + _words(data, 4)[3].hex(), "l2": network}
    l2 = next((name for name, portal in OP_PORTAL.items() if portal == emitter), None)
    if network != "ethereum" or not l2 or len(topics[1]) != 32:
        return None
    if topic == T_PROVEN:
        return {"protocol": OP, "kind": "proven", "id": "0x" + topics[1].hex(), "l2": l2}
    return {"protocol": OP, "kind": "done", "id": "0x" + topics[1].hex(), "l2": l2, "success": _int(_words(data, 1)[0]) == 1}


def decode_receipt(network: str, receipt, max_logs: int = 500) -> dict:
    """Identifiers in one receipt. A missing receipt is unknown; a failed transaction moved nothing."""
    out = {"receipt": "ok", "events": [], "other_contract": 0, "malformed": 0, "truncated": False}
    if not isinstance(receipt, dict) or not isinstance(receipt.get("logs"), list) or receipt.get("status") not in ("0x0", "0x1"):
        out["receipt"] = "unavailable"
        return out
    if receipt["status"] != "0x1":
        out["receipt"] = "failed"
        return out
    logs = receipt["logs"]
    out["truncated"] = len(logs) > max_logs
    known = {T_CCTP_SENT, T_CCTP_RECEIVED, T_DEPOSITED, T_FILLED, T_PASSED, T_PROVEN, T_FINALIZED}
    for log in logs[:max_logs]:
        if not isinstance(log, dict) or log.get("removed"):
            continue
        raw = log.get("topics")
        if not isinstance(raw, list) or not raw or not isinstance(raw[0], str) or raw[0].lower() not in known:
            continue
        try:
            topics = [_hex(t) for t in raw[:4]]
            if any(len(t) != 32 for t in topics):
                raise ValueError("bad topic")
            event = _decode(network, raw[0].lower(), str(log.get("address") or "").lower(), topics, _hex(log.get("data")))
        except (ValueError, IndexError):
            out["malformed"] += 1
            continue
        if event is None:
            out["other_contract"] += 1
        else:
            out["events"].append(event)
    return out


def match_ids(source: dict | None, dest: dict | None, source_network: str, dest_network: str) -> list[dict]:
    """Compare the identifiers of a source and a destination receipt. One row per protocol seen."""
    if source is None or dest is None:
        return []  # not an EVM pair: nothing here can be read
    missing = [side for side, r in (("source", source), ("destination", dest)) if r["receipt"] == "unavailable"]
    if missing:
        return [{"protocol": "Bridge", "result": "unknown", "id": None,
                 "detail": f"The {' and '.join(missing)} receipt could not be read, so no message ID was compared."}]
    rows = []
    for protocol in (CCTP, ACROSS, OP):
        sent = [e for e in source["events"] if e["protocol"] == protocol and e["kind"] == "sent"]
        done = [e for e in dest["events"] if e["protocol"] == protocol and e["kind"] in ("done", "proven")]
        if not sent and not done:
            continue
        rows.append(_compare(protocol, sent, done, source_network, dest_network,
                             source["truncated"] or dest["truncated"]))
    ignored = source["other_contract"] + dest["other_contract"]
    bad = source["malformed"] + dest["malformed"]
    if not rows and (ignored or bad):
        rows.append({"protocol": "Bridge", "result": "not verified", "id": None,
                     "detail": f"{ignored} bridge-like event(s) came from a contract that is not the documented one and "
                               f"{bad} were malformed. They prove nothing."})
    return rows


def _compare(protocol, sent, done, source_network, dest_network, truncated) -> dict:
    def row(result, detail, identifier=None):
        return {"protocol": protocol, "result": result, "id": identifier, "detail": detail}

    if not sent:
        return row("not matched", "The source transaction has no identifier from the documented contract.")
    if protocol == OP:
        sent_to_l1 = dest_network == "ethereum"
        pairs = [(s, [d for d in done if d["id"] == s["id"] and d["l2"] == source_network]) for s in sent] if sent_to_l1 else []
    else:
        pairs = [(s, [d for d in done if d["id"] == s["id"]]) for s in sent]
    hits = [(s, d) for s, d in pairs if d]
    if protocol == OP:
        final = [(s, e) for s, found in hits for e in found if e["kind"] == "done"]
        if len(final) == 1:
            s, event = final[0]
            if not event["success"]:
                return row("finalised, call failed", "Finalised on Ethereum with the same withdrawal hash, but the call there failed.", s["id"])
            return row("matched", "The same withdrawal hash was started on L2 and finalised by its portal on Ethereum.", s["id"])
        if not final:
            proven = " It is proven on Ethereum." if hits else ""
            return row("started, not finalised",
                       "The destination transaction does not finalise this withdrawal. That is not a failure." + proven, sent[0]["id"])
    if len(hits) > 1 and len({s["id"] for s, _ in hits}) != len(hits) or any(len(d) > 1 for _, d in hits):
        return row("ambiguous", "The same identifier appears more than once, so it names no single transfer.")
    if not hits:
        if not done:
            return row("not matched", "The destination transaction has no identifier from the documented contract.", sent[0]["id"])
        return row("different", f"Source {sent[0]['id']}; destination {done[0]['id']}.", sent[0]["id"])
    def same_transfer(s, d):
        if protocol == CCTP:
            right_way = s["to_domain"] == CCTP_V1.get(dest_network, (None, None))[1]
        else:
            right_way = dest_network in EVM_CONFIG and s["to_chain"] == _chain_id(dest_network)
        return right_way and s["match"] == d["match"]

    good = [s for s, (d,) in hits if same_transfer(s, d)]
    if not good:
        return row("different", "The identifier repeats, but the destination or the message contents differ.", hits[0][0]["id"])
    s = good[0]
    if truncated:
        return row("unknown", "Only part of a receipt was read, so uniqueness is not established.", s["id"])
    return row("matched", "The documented contract on each network recorded the same identifier and contents.", s["id"])
