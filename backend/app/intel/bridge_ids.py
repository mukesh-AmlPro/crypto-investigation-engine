"""Bridge message identifiers read from EVM receipt logs: CCTP v1 and v2, Across, OP-stack deposits and withdrawals,
LayerZero v2 and the Wormhole Token Bridge.

Any contract can emit an event of the same shape, so a log counts only when the emitting address is the
one the bridge's operator documents for that network. Each address below was compared with the operator's
documentation page and checked read-only on chain (2026-12-24): it has code and has emitted the event
(World Chain's CCTP v2 contracts: code, version and domain only; no event was read there).
CCTP domain numbers were read from each contract's localDomain().

CCTP v2 has no identifier that both sides share: Circle assigns the nonce off chain, so the source event
does not carry it. Its two events can only be compared by contents ("same message contents"), which cannot
tell two identical burns apart.

An OP-stack deposit's L2 transaction hash is worked out from the L1 block hash, the log index and the event
itself, so finding that hash on L2 is an exact match.

A LayerZero v2 packet's GUID is keccak256(nonce, srcEid, sender, dstEid, receiver). The source event carries the
whole packet; the destination event carries only srcEid, sender, nonce and receiver, so the GUID is worked out
again there with that network's own endpoint ID. Each network below has code at the endpoint address and its
eid() returned the value recorded, and both events were read from it (2026-12-25). A delivery is of a message, not
proof that an asset moved.

A Wormhole message is named by emitter chain, emitter address and sequence. Only the Token Bridge redemption
(TransferRedeemed) is read on the destination, so only Token Bridge transfers can match; the source message's
payload also names the destination chain. Each chainId() below was read on the Core contract and the Token Bridge
(2026-12-25), and both events were read on every network listed.

Sources:
  LayerZero docs.layerzero.network/v2/deployments/deployed-contracts (could not be read by machine; the endpoint
            address is the one Etherscan labels "LayerZero: Endpoint V2", checked on chain as above)
  Wormhole  wormhole.com/docs/reference/contract-addresses
  CCTP v1   developers.circle.com/cctp/v1/evm-smart-contracts
            developers.circle.com/cctp/v1/message-format
  CCTP v2   developers.circle.com/cctp/evm-smart-contracts
            developers.circle.com/cctp/technical-guide
  Across    docs.across.to/developer-docs/developers/contract-addresses (one page per network)
            docs.across.to/introduction/tracking-deposits
  OP-stack  specs.optimism.io/protocol/deposits.html
            specs.optimism.io/protocol/withdrawals.html
            specs.optimism.io/protocol/predeploys.html
            portal addresses: label_packs/official_bridges.json

Circle switched deposits through CCTP v1 off on 1 December 2026 (except Noble), so v1 covers older transfers only.
Not read: Arbitrum deposits and withdrawals, LayerZero v1, other Wormhole applications. Hyperlane is in evm_bridge.py.
"""
from app.chains.abi import keccak256
from app.chains.evm_config import EVM_CONFIG

CCTP, ACROSS, OP = "Circle CCTP v1", "Across", "OP-stack withdrawal"
CCTP2, OP_DEPOSIT = "Circle CCTP v2", "OP-stack deposit"
LZ, WORMHOLE = "LayerZero v2", "Wormhole Token Bridge"
SAME_CONTENTS = "same message contents"

CCTP_V1 = {  # network: (MessageTransmitter, domain)
    "ethereum": ("0x0a992d191deec32afe36203ad87d7d289a738f81", 0),
    "avalanche-c": ("0x8186359af5f57fbb40c6b14a588d2a59c0c29880", 1),
    "optimism": ("0x4d41f22c5a0e5c74090899e5a8fb597a8842b3e8", 2),
    "arbitrum-one": ("0xc30362313fbba5cf9163f0bb16a0e01f01a896ca", 3),
    "base": ("0xad09780d193884d503182ad4588450c416d6f9d4", 6),
    "polygon": ("0xf3be9355363857f3e001be68856a2f96b4c39ba9", 7),
}
CCTP_V2_MESSENGER = "0x28b5a0e9c621a5badaa536219b3a228c8168cf5d"  # TokenMessengerV2, the sender of a burn
CCTP_V2_TRANSMITTER = "0x81d40f21f12a8f0e3252bccb954d722d4c464b64"  # MessageTransmitterV2, emits both events
CCTP_V2 = {"ethereum": 0, "avalanche-c": 1, "optimism": 2, "arbitrum-one": 3, "base": 6, "polygon": 7,
           "unichain": 10, "sonic": 13, "worldchain": 14}  # network: domain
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
LZ_ENDPOINT = "0x1a44076050125825900e736c501f859c50fe728c"  # EndpointV2, the same address on every network listed
LZ_EID = {"ethereum": 30101, "bnb-smart-chain": 30102, "avalanche-c": 30106, "polygon": 30109, "arbitrum-one": 30110,
          "optimism": 30111, "celo": 30125, "fuse": 30138, "metis": 30151, "mantle": 30181, "base": 30184,
          "scroll": 30214, "manta-pacific": 30217, "flare": 30295}  # network: endpoint ID
WORMHOLE_NETWORKS = {  # network: (Core contract, Token Bridge, Wormhole chain ID)
    "ethereum": ("0x98f3c9e6e3face36baad05fe09d375ef1464288b", "0x3ee18b2214aff97000d974cf647e7c347e8fa585", 2),
    "bnb-smart-chain": ("0x98f3c9e6e3face36baad05fe09d375ef1464288b", "0xb6f6d86a8f9879a9c87f643768d9efc38c1da6e7", 4),
    "polygon": ("0x7a4b5a56256163f07b2c80a7ca55abe66c4ec4d7", "0x5a58505a96d1dbf8df91cb21b54419fc36e93fde", 5),
    "avalanche-c": ("0x54a8e5f9c4cba08f9943965859f6c34eaf03e26c", "0x0e082f06ff657d94310cb8ce8b0d9a04541d8052", 6),
    "celo": ("0xa321448d90d4e5b0a732867c18ea198e75cac48e", "0x796dff6d74f3e27060b71255fe517bfb23c93eed", 14),
    "arbitrum-one": ("0xa5f208e072434bc67592e4c49c1b991ba79bca46", "0x0b2402144bb366a632d14b83f244d2e0e21bd39c", 23),
    "optimism": ("0xee91c335eab126df5fdb3797ea9d6ad93aec9722", "0x1d68124e65fafc907325e3edbf8c4d84499daa8b", 24),
    "base": ("0xbebdb6c8ddc678ffa9f8748f85c815c556dd8ac6", "0x8d2de8d2f73f1f4cab472ac9a881c9b123c79627", 30),
}


def _topic(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


T_CCTP_SENT = _topic("MessageSent(bytes)")
T_CCTP_RECEIVED = _topic("MessageReceived(address,uint32,uint64,bytes32,bytes)")
T_CCTP2_RECEIVED = _topic("MessageReceived(address,uint32,bytes32,bytes32,uint32,bytes)")
T_L2_DEPOSIT = _topic("TransactionDeposited(address,address,uint256,bytes)")
T_DEPOSITED = _topic("FundsDeposited(bytes32,bytes32,uint256,uint256,uint256,uint256,uint32,uint32,uint32,bytes32,bytes32,bytes32,bytes)")
T_FILLED = _topic("FilledRelay(bytes32,bytes32,uint256,uint256,uint256,uint256,uint256,uint32,uint32,bytes32,bytes32,bytes32,bytes32,bytes32,(bytes32,bytes32,uint256,uint8))")
T_PASSED = _topic("MessagePassed(uint256,address,address,uint256,uint256,bytes,bytes32)")
T_PROVEN = _topic("WithdrawalProven(bytes32,address,address)")
T_FINALIZED = _topic("WithdrawalFinalized(bytes32,bool)")
T_LZ_SENT = _topic("PacketSent(bytes,bytes,address)")
T_LZ_DELIVERED = _topic("PacketDelivered((uint32,bytes32,uint64),address)")
T_WH_PUBLISHED = _topic("LogMessagePublished(address,uint64,uint32,bytes,uint8)")
T_WH_REDEEMED = _topic("TransferRedeemed(uint16,bytes32,uint64)")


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


def _rlp(item) -> bytes:
    if isinstance(item, list):
        payload, base = b"".join(map(_rlp, item)), 0xc0
    elif len(item) == 1 and item[0] < 0x80:
        return item
    else:
        payload, base = item, 0x80
    if len(payload) < 56:
        return bytes([base + len(payload)]) + payload
    size = len(payload).to_bytes((len(payload).bit_length() + 7) // 8, "big")
    return bytes([base + 55 + len(size)]) + size + payload


def _deposit_tx_hash(log: dict, topics: list[bytes], data: bytes) -> str:
    """The L2 hash of a user deposit (type 0x7E), from its L1 TransactionDeposited log."""
    block, index = _hex(log.get("blockHash")), log.get("logIndex")
    opaque = _dynamic(data, 0)
    if len(block) != 32 or not isinstance(index, str) or len(opaque) < 73 or _int(topics[3]) != 0 or opaque[72] > 1:
        raise ValueError("not a version 0 deposit")
    source_hash = keccak256(bytes(32) + keccak256(block + int(index, 16).to_bytes(32, "big")))
    number = lambda raw: raw.lstrip(b"\0")  # RLP integers carry no leading zeros
    fields = [source_hash, topics[1][12:], b"" if opaque[72] else topics[2][12:], number(opaque[:32]),
              number(opaque[32:64]), number(opaque[64:72]), b"", opaque[73:]]  # mint, value, gas, not a system tx, input
    return "0x" + keccak256(b"\x7e" + _rlp(fields)).hex()


def _cctp2_contents(sender: bytes, body: bytes) -> tuple[bytes, int | None]:
    """The parts of a v2 message body that are the same on both sides, and the fee taken on the destination.

    For a burn, feeExecuted and expirationBlock (bytes 164 to 228) are filled in after the source event."""
    if sender != bytes.fromhex(CCTP_V2_MESSENGER[2:]).rjust(32, b"\0"):
        return body, None
    if len(body) < 228 or _int(body[:4]) != 1:
        raise ValueError("not a v2 burn message")
    return body[:164] + body[228:], _int(body[164:196])


def _decode_cctp2(network: str, topic: str, topics: list[bytes], data: bytes) -> dict:
    domain = CCTP_V2[network]
    if topic == T_CCTP_SENT:
        message = _dynamic(data, 0)
        if len(message) < 148 or _int(message[:4]) != 1 or _int(message[4:8]) != domain:
            raise ValueError("not a v2 message from this domain")
        contents, _ = _cctp2_contents(message[44:76], message[148:])
        return {"protocol": CCTP2, "kind": "sent", "id": None, "from_domain": domain, "to_domain": _int(message[8:12]),
                "match": (message[44:76], contents)}
    words = _words(data, 4)
    contents, fee = _cctp2_contents(words[1], _dynamic(data, 2))
    return {"protocol": CCTP2, "kind": "done", "id": f"domain {_int(words[0])} nonce 0x{topics[2].hex()}",
            "from_domain": _int(words[0]), "fee": fee, "match": (words[1], contents)}


def _lz_guid(nonce: int, src_eid: int, sender: bytes, dst_eid: int, receiver: bytes) -> str:
    return "0x" + keccak256(nonce.to_bytes(8, "big") + src_eid.to_bytes(4, "big") + sender
                            + dst_eid.to_bytes(4, "big") + receiver).hex()


def _decode_lz(network: str, topic: str, data: bytes) -> dict:
    eid = LZ_EID[network]
    if topic == T_LZ_SENT:
        packet = _dynamic(data, 0)  # version 1, nonce 8, srcEid 4, sender 32, dstEid 4, receiver 32, guid 32, message
        if len(packet) < 113 or packet[0] != 1 or _int(packet[9:13]) != eid:
            raise ValueError("not a version 1 packet from this endpoint")
        to_eid = _int(packet[45:49])
        guid = _lz_guid(_int(packet[1:9]), eid, packet[13:45], to_eid, packet[49:81])
        if guid != "0x" + packet[81:113].hex():
            raise ValueError("GUID does not belong to this packet")
        return {"protocol": LZ, "kind": "sent", "id": f"guid {guid}", "to_domain": to_eid}
    words = _words(data, 4)  # origin (srcEid, sender, nonce), receiver
    guid = _lz_guid(_int(words[2]), _int(words[0]), words[1], eid, words[3])
    return {"protocol": LZ, "kind": "done", "id": f"guid {guid}"}


def _wormhole_id(chain: int, emitter: bytes, sequence: int) -> str:
    return f"chain {chain} emitter 0x{emitter.hex()} sequence {sequence}"


def _decode_wormhole(network: str, topic: str, topics: list[bytes], data: bytes) -> dict:
    _, bridge, chain = WORMHOLE_NETWORKS[network]
    if topic == T_WH_REDEEMED:
        return {"protocol": WORMHOLE, "kind": "done", "id": _wormhole_id(_int(topics[1]), topics[2], _int(topics[3]))}
    words = _words(data, 4)  # sequence, nonce, payload offset, consistency level
    payload = _dynamic(data, 2)
    to_chain = None  # only a Token Bridge transfer (payload 1 or 3) names a destination chain
    if topics[1] == bytes.fromhex(bridge[2:]).rjust(32, b"\0") and payload[:1] in (b"\x01", b"\x03"):
        if len(payload) < 133:
            raise ValueError("short transfer payload")
        to_chain = _int(payload[99:101])
    return {"protocol": WORMHOLE, "kind": "sent", "id": _wormhole_id(chain, topics[1], _int(words[0])), "to_domain": to_chain}


def _decode(network: str, topic: str, emitter: str, topics: list[bytes], data: bytes, log: dict) -> dict | None:
    """One event, None when the emitter is not the documented contract, ValueError when malformed."""
    if topic in (T_CCTP_SENT, T_CCTP2_RECEIVED) and emitter == CCTP_V2_TRANSMITTER and network in CCTP_V2:
        return _decode_cctp2(network, topic, topics, data)
    if topic == T_CCTP2_RECEIVED:
        return None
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
    if topic in (T_LZ_SENT, T_LZ_DELIVERED):
        return _decode_lz(network, topic, data) if network in LZ_EID and emitter == LZ_ENDPOINT else None
    if topic in (T_WH_PUBLISHED, T_WH_REDEEMED):
        core, bridge, _ = WORMHOLE_NETWORKS.get(network, (None, None, None))
        if emitter != (core if topic == T_WH_PUBLISHED else bridge):
            return None
        return _decode_wormhole(network, topic, topics, data)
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
    if network != "ethereum" or not l2:
        return None
    if topic == T_L2_DEPOSIT:
        return {"protocol": OP_DEPOSIT, "kind": "sent", "id": _deposit_tx_hash(log, topics, data), "l2": l2}
    if topic == T_PROVEN:
        return {"protocol": OP, "kind": "proven", "id": "0x" + topics[1].hex(), "l2": l2}
    return {"protocol": OP, "kind": "done", "id": "0x" + topics[1].hex(), "l2": l2, "success": _int(_words(data, 1)[0]) == 1}


def decode_receipt(network: str, receipt, max_logs: int = 500) -> dict:
    """Identifiers in one receipt. A missing receipt is unknown; a failed transaction moved nothing."""
    out = {"receipt": "ok", "events": [], "other_contract": 0, "malformed": 0, "truncated": False}
    if not isinstance(receipt, dict) or not isinstance(receipt.get("logs"), list) or receipt.get("status") not in ("0x0", "0x1"):
        out["receipt"] = "unavailable"
        return out
    tx_hash = receipt.get("transactionHash")
    if network in OP_PORTAL and receipt.get("type") == "0x7e" and isinstance(tx_hash, str) and len(tx_hash) == 66:
        # a deposit transaction is on L2 even when its call failed there
        out["events"].append({"protocol": OP_DEPOSIT, "kind": "done", "id": tx_hash.lower(), "l2": network,
                              "success": receipt["status"] == "0x1"})
    if receipt["status"] != "0x1":
        out["receipt"] = "failed"
        return out
    logs = receipt["logs"]
    out["truncated"] = len(logs) > max_logs
    known = {T_CCTP_SENT, T_CCTP_RECEIVED, T_DEPOSITED, T_FILLED, T_PASSED, T_PROVEN, T_FINALIZED,
             T_CCTP2_RECEIVED, T_L2_DEPOSIT, T_LZ_SENT, T_LZ_DELIVERED, T_WH_PUBLISHED, T_WH_REDEEMED}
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
            event = _decode(network, raw[0].lower(), str(log.get("address") or "").lower(), topics, _hex(log.get("data")), log)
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
    for protocol in (CCTP, CCTP2, ACROSS, OP, OP_DEPOSIT, LZ, WORMHOLE):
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
    if protocol == CCTP2:
        return _compare_contents(sent, done, dest_network, truncated)
    if protocol == OP_DEPOSIT:
        return _compare_deposit(sent, done, source_network, dest_network, truncated)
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
        elif protocol == LZ:
            return s["to_domain"] == LZ_EID.get(dest_network)  # the GUID itself covers the packet's route
        elif protocol == WORMHOLE:
            return s["to_domain"] is not None and s["to_domain"] == WORMHOLE_NETWORKS.get(dest_network, (None,) * 3)[2]
        else:
            right_way = dest_network in EVM_CONFIG and s["to_chain"] == _chain_id(dest_network)
        return right_way and s["match"] == d["match"]

    good = [s for s, (d,) in hits if same_transfer(s, d)]
    if not good:
        return row("different", "The identifier repeats, but the destination or the message contents differ.", hits[0][0]["id"])
    s = good[0]
    if truncated:
        return row("unknown", "Only part of a receipt was read, so uniqueness is not established.", s["id"])
    details = {
        LZ: "The GUID in the source packet equals the GUID worked out from the destination endpoint's delivery event. "
            "This shows the message was delivered, not what it moved.",
        WORMHOLE: "The destination Token Bridge redeemed the emitter chain, emitter address and sequence of this "
                  "source Token Bridge message, which names this destination chain.",
    }
    return row("matched", details.get(protocol, "The documented contract on each network recorded the same identifier "
                                                "and contents."), s["id"])


def _compare_contents(sent, done, dest_network, truncated) -> dict:
    def row(result, detail, identifier=None):
        return {"protocol": CCTP2, "result": result, "id": identifier, "detail": detail}

    if not done:
        return row("not matched", "The destination transaction has no message from the documented contract.")
    domain = CCTP_V2.get(dest_network)
    hits = [(s, i) for s in sent for i, d in enumerate(done)
            if s["to_domain"] == domain and s["from_domain"] == d["from_domain"] and s["match"] == d["match"]]
    if not hits:
        return row("different", "The domains or the message contents differ.", done[0]["id"])
    if len({i for _, i in hits}) != len(hits) or len({id(s) for s, _ in hits}) != len(hits):
        return row("ambiguous", "More than one message in these receipts has the same contents, so none can be paired.")
    if truncated:
        return row("unknown", "Only part of a receipt was read, so uniqueness is not established.")
    first = done[hits[0][1]]
    fees = [str(done[i]["fee"]) for _, i in hits if done[i]["fee"] is not None]
    compared = ("Domains, sender, burned token, recipient, amount, burning account, maximum fee and hook data are the same"
                if fees else "Domains, sender and message body are the same")
    fee = f" Fee taken on the destination: {', '.join(fees)} (smallest token units)." if fees else ""
    return row(SAME_CONTENTS, f"{compared}. CCTP v2 puts no shared ID in the source event, so two identical "
                              f"messages cannot be told apart.{fee}", first["id"])


def _compare_deposit(sent, done, source_network, dest_network, truncated) -> dict:
    def row(result, detail, identifier):
        return {"protocol": OP_DEPOSIT, "result": result, "id": identifier, "detail": detail}

    wanted = {s["id"] for s in sent if source_network == "ethereum" and s["l2"] == dest_network}
    found = next((d for d in done if d["id"] in wanted), None)
    if found and not found["success"]:
        return row("included, call failed", "This is the deposit's own L2 transaction, but its call failed there.", found["id"])
    if found:
        return row("matched", "The L2 transaction hash worked out from the L1 deposit log is this destination transaction.",
                   found["id"])
    if truncated:
        return row("unknown", "Only part of a receipt was read.", sent[0]["id"])
    if done and wanted:
        return row("different", f"Source deposit becomes {sent[0]['id']}; destination is {done[0]['id']}.", sent[0]["id"])
    return row("not matched", "The destination transaction is not the L2 transaction of this deposit.", sent[0]["id"])
