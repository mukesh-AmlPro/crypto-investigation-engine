"""S4.12 pre-signing preview. All addresses and requests are invented (TEST FIXTURE); no provider is contacted."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainAdapter
from app.db import connect
from app.intel import labels, sanctions
from app.intel import signing_preview as sp
from app.intel import signing_simulation as sim
from app.intel.safe_monitor import to_checksum
from app.main import app
from test_safe_monitor import calldata, multisend, pack, word

URL = "/api/v1/intel/signing-preview"
ME = to_checksum("0x" + "1a" * 20)
TOKEN = to_checksum("0x" + "70" * 20)
SPENDER = to_checksum("0x" + "e5" * 20)
RECIPIENT = to_checksum("0xabcd" + "d4" * 16 + "9876")
LOOKALIKE = to_checksum("0xabcd" + "33" * 16 + "9876")
CONTRACT = to_checksum("0x" + "c0" * 20)
MULTISIG = to_checksum("0x" + "5a" * 20)
PERMIT2 = to_checksum(sp.PERMIT2)
USDT = "0xdAC17F958D2ee523a2206206994597C13D831ec7"
MAX = 2 ** 256 - 1
NOW = 1_800_000_000


@pytest.fixture()
def client(monkeypatch):
    async def no_provider(*_a, **_k):
        raise AssertionError("the preview must not contact a provider")
    monkeypatch.setattr(ChainAdapter, "request", no_provider)
    return TestClient(app)


def preview(*, tx=None, typed=None, expected=None, network="ethereum", sender=None, tenant="default"):
    body = sp.PreviewIn(network=network, from_address=sender, transaction=tx, typed_data=json.dumps(typed) if typed else None, expected=expected)
    with connect() as db:
        out = sp.build(db, body, tenant, NOW)
    # Rule of the feature: never worded as cleared.
    prose = " ".join([out["summary"], *out["limits"], *(f["text"] for f in out["findings"]), *(e["text"] for e in out["effects"])]).lower()
    assert not any(w in prose for w in ("safe", "low risk", "no risk", "harmless", "trusted")), prose
    return out


def codes(out):
    return {f["code"] for f in out["findings"]}


def one(out, code):
    return next(f for f in out["findings"] if f["code"] == code)


def tx(data="0x", to=TOKEN, value="0"):
    return {"to": to, "value": value, "data": data}


def dyn_calls(signature, *datas, head=()):
    """ABI encoding of a function whose last argument is bytes[]."""
    items = [bytes.fromhex(d[2:]) for d in datas]
    offsets, tail, pos = "", "", 32 * len(items)
    for raw in items:
        offsets += word(pos)
        padded = raw.hex() + "0" * (-len(raw) % 32 * 2)
        tail += word(len(raw)) + padded
        pos += 32 + len(padded) // 2
    return sp.function_selector(signature) + "".join(word(h) for h in head) + word(32 * (len(head) + 1)) + word(len(items)) + offsets + tail


DOMAIN_TYPES = [{"name": "name", "type": "string"}, {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}]


def fields(spec):
    return [dict(zip(("type", "name"), part.split())) for part in spec.split(",")]


def typed(primary, message, contract, chain=1, **types):
    return {"types": {"EIP712Domain": DOMAIN_TYPES, **{k: fields(v) for k, v in types.items()}}, "primaryType": primary,
            "domain": {"name": "TEST FIXTURE", "chainId": chain, "verifyingContract": contract}, "message": message}


def permit(value=str(MAX), deadline=NOW + 3600, **kw):
    return typed("Permit", {"owner": ME, "spender": SPENDER, "value": value, "nonce": 0, "deadline": deadline}, TOKEN,
                 Permit="address owner,address spender,uint256 value,uint256 nonce,uint256 deadline", **kw)


DETAILS = "address token,uint160 amount,uint48 expiration,uint48 nonce"


def permit2(batch=False, contract=PERMIT2, amount=str(2 ** 160 - 1), expiration=NOW + 3600):
    item = {"token": TOKEN, "amount": amount, "expiration": expiration, "nonce": 0}
    name = "PermitBatch" if batch else "PermitSingle"
    return typed(name, {"details": [item, {**item, "token": USDT, "amount": "5"}] if batch else item, "spender": SPENDER, "sigDeadline": NOW + 60},
                 contract, **{name: f"PermitDetails{'[]' if batch else ''} details,address spender,uint256 sigDeadline", "PermitDetails": DETAILS})


# ------------------------------------------------------------------ approvals, Permit, Permit2 (.01)

def test_selectors_match_published_values():
    known = {"0x095ea7b3": "approve(address,uint256)", "0xa9059cbb": "transfer(address,uint256)", "0xd505accf":
             "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)", "0xac9650d8": "multicall(bytes[])",
             "0x8d80ff0a": "multiSend(bytes)", "0x42842e0e": "safeTransferFrom(address,address,uint256)"}
    assert {s: sp.SELECTORS[s][0] for s in known} == known
    assert len(sp.SELECTORS) == len(sp._FUNCTIONS)


def test_unlimited_and_limited_approval():
    out = preview(tx=tx(calldata("approve(address,uint256)", SPENDER, MAX)))
    f = one(out, "token_approval_unlimited")
    assert f["severity"] == "high" and f["evidence"]["selector"] == "0x095ea7b3" and f["evidence"]["spender"] == SPENDER
    assert "unlimited amount" in out["effects"][0]["text"] and out["decoding"] == "complete"
    assert one(preview(tx=tx(calldata("approve(address,uint256)", SPENDER, 500))), "token_approval")["severity"] == "medium"
    assert "allowance_increase_unlimited" in codes(preview(tx=tx(calldata("increaseAllowance(address,uint256)", SPENDER, 2 ** 200))))


def test_removing_an_approval_is_not_reported_as_giving_one():
    for data in (calldata("approve(address,uint256)", SPENDER, 0), calldata("setApprovalForAll(address,bool)", SPENDER, 0)):
        out = preview(tx=tx(data))
        assert codes(out) == set() and out["effects"][0]["text"].startswith("Removes the permission")
        assert out["summary"] == sp.NOTHING_FOUND


def test_nft_approval_for_all():
    out = preview(tx=tx(calldata("setApprovalForAll(address,bool)", SPENDER, 1)))
    assert one(out, "nft_approval_for_all")["severity"] == "high"


def test_eip2612_permit_message_and_expiry():
    out = preview(typed=permit(), sender=ME)
    f = one(out, "permit_unlimited")
    assert f["evidence"]["token"] == TOKEN and "signature" in f["text"] and codes(out) == {"permit_unlimited"}
    assert "long_validity" in codes(preview(typed=permit(deadline=str(MAX))))
    assert "already_expired" in codes(preview(typed=permit(deadline=NOW - 1)))
    assert "other_owner" in codes(preview(typed=permit(), sender=RECIPIENT))


def test_dai_style_permit():
    t = typed("Permit", {"holder": ME, "spender": SPENDER, "nonce": 0, "expiry": 0, "allowed": True}, TOKEN,
              Permit="address holder,address spender,uint256 nonce,uint256 expiry,bool allowed")
    assert {"permit_unlimited", "long_validity"} <= codes(preview(typed=t))
    t["message"]["allowed"] = False
    assert "permit_unlimited" not in codes(preview(typed=t))


def test_permit2_single_batch_and_wrong_contract():
    f = one(preview(typed=permit2()), "permit2_permit_unlimited")
    assert f["evidence"]["spender"] == SPENDER and f["evidence"]["valid_until"].startswith("2027-01-15")
    out = preview(typed=permit2(batch=True))
    assert {"permit2_permit_unlimited", "permit2_permit"} <= codes(out) and len(out["effects"]) == 2
    assert "USDT" in out["effects"][1]["text"]
    assert "not_known_permit2_contract" in codes(preview(typed=permit2(contract=CONTRACT)))
    assert "long_validity" in codes(preview(typed=permit2(expiration=2 ** 48 - 1)))


def test_permit2_signature_transfer_with_extra_order_data():
    t = typed("PermitWitnessTransferFrom", {"permitted": {"token": TOKEN, "amount": "7"}, "spender": SPENDER, "nonce": 1, "deadline": NOW + 9,
                                            "witness": {"note": "TEST FIXTURE"}}, PERMIT2,
              PermitWitnessTransferFrom="TokenPermissions permitted,address spender,uint256 nonce,uint256 deadline,Order witness",
              TokenPermissions="address token,uint256 amount", Order="string note")
    out = preview(typed=t)
    assert {"permit2_transfer", "extra_order_data"} <= codes(out) and out["decoding"] == "partial"


def test_permit2_calldata_forms():
    single = sp.function_selector(next(s for s, v in sp._FUNCTIONS.items() if v[0] == "permit2_permit"))
    # permit(address owner, ((token, amount, expiration, nonce), spender, sigDeadline), bytes signature): the struct is static
    data = single + word(ME) + "".join(word(x) for x in (TOKEN, 2 ** 160 - 1, NOW + 5, 0, SPENDER, NOW + 5)) + word(256) + word(0)
    f = one(preview(tx=tx(data, to=PERMIT2)), "permit2_permit_unlimited")
    assert f["evidence"]["token"] == TOKEN and f["evidence"]["spender"] == SPENDER
    data = calldata("approve(address,address,uint160,uint48)", TOKEN, SPENDER, 9, NOW + 5)
    assert one(preview(tx=tx(data, to=PERMIT2)), "permit2_approval")["evidence"]["amount"] == "9"


# ------------------------------------------------------------------ hidden permission changes (.03)

def test_nested_multicall_approval_is_found():
    inner = dyn_calls("multicall(bytes[])", calldata("approve(address,uint256)", SPENDER, MAX))
    out = preview(tx=tx(dyn_calls("multicall(uint256,bytes[])", calldata("transfer(address,uint256)", RECIPIENT, 1), inner, head=(NOW,)), to=CONTRACT))
    assert {"token_approval_unlimited", "permission_inside_batch"} <= codes(out)
    assert one(out, "token_approval_unlimited")["evidence"]["where"] == "request > 2 > 1"
    assert out["calls"][-1]["depth"] == 2


@pytest.mark.parametrize("data,code", [
    (calldata("transferOwnership(address)", SPENDER), "ownership_change"),
    (calldata("renounceOwnership()"), "ownership_renounced"),
    (calldata("upgradeTo(address)", SPENDER), "contract_upgrade"),
    (calldata("grantRole(bytes32,address)", 0, SPENDER), "role_granted"),
    (calldata("changeProxyAdmin(address,address)", TOKEN, SPENDER), "proxy_admin_change"),
    (calldata("addOwnerWithThreshold(address,uint256)", SPENDER, 1), "multisig_owner_added"),
    (calldata("enableModule(address)", SPENDER), "multisig_module_enabled"),
    (calldata("setGuard(address)", SPENDER), "multisig_guard_changed"),
])
def test_control_changes(data, code):
    out = preview(tx=tx(data, to=CONTRACT))
    assert one(out, code)["severity"] == "high" and out["summary"].startswith("Stop and check")


def test_multisend_and_multisig_message_with_delegatecall():
    batch = multisend(pack(0, TOKEN, 0, calldata("transfer(address,uint256)", RECIPIENT, 5)), pack(0, MULTISIG, 0, calldata("enableModule(address)", SPENDER)))
    message = {"to": CONTRACT, "value": "0", "data": batch, "operation": 1, "safeTxGas": 0, "baseGas": 0, "gasPrice": 3, "gasToken": sp.ZERO,
               "refundReceiver": SPENDER, "nonce": 1}
    t = typed("SafeTx", message, MULTISIG, SafeTx="address to,uint256 value,bytes data,uint8 operation,uint256 safeTxGas,uint256 baseGas,"
                                                  "uint256 gasPrice,address gasToken,address refundReceiver,uint256 nonce")
    assert {"delegatecall_batch", "multisig_module_enabled", "permission_inside_batch", "multisig_fee_refund"} <= codes(preview(typed=t))
    message.update(data=calldata("transfer(address,uint256)", RECIPIENT, 5))
    assert one(preview(typed=t), "delegatecall")["severity"] == "high"


# ------------------------------------------------------------------ unknown, malformed and incomplete

def test_unknown_function_is_said_to_be_undecoded():
    out = preview(tx=tx("0xdeadbeef" + word(1), to=CONTRACT))
    assert out["decoding"] == "partial" and "could not be decoded" in out["summary"] and codes(out) == {"unknown_function"}


def test_malformed_calldata():
    good = calldata("approve(address,uint256)", SPENDER, MAX)
    assert "malformed_calldata" in codes(preview(tx=tx(good[:-10])))
    assert "malformed_calldata" in codes(preview(tx=tx("0x1234")))
    # High bits in an address are ignored by some old contracts: the approval must still be shown.
    dirty = good[:10] + "ff" + good[12:]
    assert {"unusual_encoding", "token_approval_unlimited"} <= codes(preview(tx=tx(dirty)))
    assert "batch_not_fully_read" in codes(preview(tx=tx(multisend("00" * 10), to=CONTRACT)))
    assert "extra_data" in codes(preview(tx=tx(good + "00")))


def test_batches_are_bounded():
    leaf = calldata("approve(address,uint256)", SPENDER, 1)
    wide = dyn_calls("multicall(bytes[])", *[leaf] * 40)
    out = preview(tx=tx(dyn_calls("multicall(bytes[])", wide, wide, wide), to=CONTRACT))
    assert len(out["calls"]) == sp.MAX_CALLS and "batch_not_fully_read" in codes(out)
    deep = leaf
    for _ in range(sp.MAX_NESTING + 2):
        deep = dyn_calls("multicall(bytes[])", deep)
    assert "batch_not_fully_read" in codes(preview(tx=tx(deep, to=CONTRACT)))
    assert "malformed_calldata" in codes(preview(tx=tx(sp.function_selector("multicall(bytes[])") + word(32) + word(2 ** 255), to=CONTRACT)))


def test_contract_creation_and_plain_transfer():
    assert "contract_creation" in codes(preview(tx={"data": "0x6000"}))
    out = preview(tx=tx(to=RECIPIENT, value="0xde0b6b3a7640000"))
    assert out["effects"][0]["text"] == f"Sends 1 ETH from your wallet to {RECIPIENT}." and out["summary"] == sp.NOTHING_FOUND
    assert "sent_to_token_contract" in codes(preview(tx=tx(calldata("transfer(address,uint256)", TOKEN, 5))))


def test_typed_data_that_hides_or_lacks_fields():
    t = permit(value="5")
    t["message"]["note"] = "shown but never signed"
    assert "typed_data_problem" in codes(preview(typed=t))
    t = permit()
    del t["message"]["spender"]
    out = preview(typed=t)
    assert {"typed_data_problem", "unknown_message"} <= codes(out) and out["decoding"] == "partial"
    out = preview(typed=typed("Mail", {"to": SPENDER}, CONTRACT, Mail="address to"))
    assert codes(out) == {"unknown_message"} and SPENDER in {a["address"] for a in out["addresses"]}


def test_wrong_chain_and_missing_chain():
    f = one(preview(typed=permit(chain=56)), "wrong_chain")
    assert f["severity"] == "high" and f["evidence"]["expected_chain_id"] == 1 and "BNB Smart Chain" in f["text"]
    assert "wrong_chain" not in codes(preview(typed=permit(chain="0x38"), network="bnb-smart-chain"))
    t = permit()
    del t["domain"]["chainId"]
    assert "chain_not_fixed" in codes(preview(typed=t))
    t = permit()
    t["types"]["EIP712Domain"] = DOMAIN_TYPES[:1]
    assert {"chain_not_fixed", "contract_not_named", "domain_field_not_signed"} <= codes(preview(typed=t))


def test_signed_transfer_without_gas():
    t = typed("TransferWithAuthorization", {"from": ME, "to": RECIPIENT, "value": "9", "validAfter": 0, "validBefore": NOW + 60, "nonce": "0x" + "00" * 32},
              TOKEN, TransferWithAuthorization="address from,address to,uint256 value,uint256 validAfter,uint256 validBefore,bytes32 nonce")
    assert codes(preview(typed=t)) == {"signed_transfer"}


# ------------------------------------------------------------------ expectation (.04)

SEND = calldata("transfer(address,uint256)", RECIPIENT, 2_000_000)


@pytest.mark.parametrize("request_tx,expected,code", [
    (tx(calldata("approve(address,uint256)", SPENDER, 5)), {"action": "send"}, "intent_unexpected_approval"),
    (tx(calldata("approve(address,uint256)", SPENDER, 5)), {"action": "sign_in"}, "intent_not_sign_in"),
    (tx(calldata("approve(address,uint256)", SPENDER, 5)), {"action": "revoke"}, "intent_unexpected_approval"),
    (tx(calldata("transferOwnership(address)", SPENDER)), {"action": "swap"}, "intent_unexpected_permission"),
    (tx(SEND), {"action": "swap"}, "intent_plain_transfer"),
    (tx(SEND), {"action": "approve"}, "intent_unexpected_transfer"),
    (tx(SEND), {"action": "send", "recipient": SPENDER}, "intent_other_recipient"),
    (tx(SEND), {"token": "USDT"}, "intent_other_token"),
    (tx(SEND), {"token": "ETH"}, "intent_other_token"),
    (tx(SEND, to=USDT), {"token": "USDT", "max_amount": "1.99", "token_decimals": 6}, "intent_amount_higher"),
    (tx(to=RECIPIENT, value=str(2 * 10 ** 18)), {"action": "send", "max_amount": "1.5"}, "intent_amount_higher"),
    (tx(calldata("approve(address,uint256)", SPENDER, MAX)), {"action": "approve", "max_amount": "100"}, "intent_amount_higher"),
    (tx(to=RECIPIENT, value="1"), {"action": "revoke"}, "intent_action_missing"),
])
def test_intent_mismatch(request_tx, expected, code):
    assert code in codes(preview(tx=request_tx, expected=expected))


def test_matching_intent_gives_no_mismatch_and_no_clearance():
    out = preview(tx=tx(SEND, to=USDT), expected={"action": "send", "recipient": RECIPIENT, "token": "USDT", "max_amount": "2", "token_decimals": 6})
    assert codes(out) == set() and "not an approval to sign" in out["summary"]


def test_split_transfers_are_added_together():
    part = calldata("transfer(address,uint256)", RECIPIENT, 2_000_000)
    out = preview(tx=tx(dyn_calls("multicall(bytes[])", part, part), to=TOKEN), expected={"action": "send", "max_amount": "3", "token_decimals": 6})
    assert "2 parts" in one(out, "intent_amount_higher")["text"]


def test_what_cannot_be_compared_is_said():
    out = preview(tx=tx(SEND), expected={"action": "send", "max_amount": "1"})
    assert any("number of decimals" in n for n in out["not_checked"])
    out = preview(tx=tx("0xdeadbeef", to=CONTRACT), expected={"action": "swap"})
    assert any("could not be fully compared" in n for n in out["not_checked"])
    out = preview(tx=tx(SEND), expected={"token": "FIXTURETOKEN"})
    assert any("FIXTURETOKEN" in n for n in out["not_checked"])


# ------------------------------------------------------------------ labels, sanctions, look-alikes

def _label(address, category="scam", tenant_id=None, review_status="approved"):
    with connect() as db:
        labels.add_label(db, network="ethereum", address=address, label="TEST FIXTURE label", category=category, classification="HEURISTIC",
                         source="TEST FIXTURE", tenant_id=tenant_id, review_status=review_status)


def test_label_isolation_between_workspaces():
    _label(SPENDER, tenant_id="tenant-b")
    _label(LOOKALIKE, category="exchange", tenant_id="tenant-b")
    approve = tx(calldata("approve(address,uint256)", SPENDER, 5))
    assert "high_risk_label" not in codes(preview(tx=approve))
    assert one(preview(tx=approve, tenant="tenant-b"), "high_risk_label")["evidence"]["role"] == "spender"
    assert "lookalike_address" not in codes(preview(tx=tx(SEND)))
    assert one(preview(tx=tx(SEND), tenant="tenant-b"), "lookalike_address")["evidence"]["resembles"] == LOOKALIKE


def test_pending_labels_are_not_used():
    _label(SPENDER, review_status="pending")
    assert "high_risk_label" not in codes(preview(tx=tx(calldata("approve(address,uint256)", SPENDER, 5))))


def test_lookalike_of_the_expected_address():
    out = preview(tx=tx(SEND), expected={"action": "send", "recipient": LOOKALIKE})
    assert {"lookalike_address", "intent_other_recipient"} <= codes(out)


def test_sanctions_match_and_missing_list():
    out = preview(tx=tx(SEND))
    assert any("no list is loaded" in n for n in out["not_checked"])
    with connect() as db:
        sanctions.ensure_schema(db)
        cols = {r[1]: r[3] for r in db.execute("PRAGMA table_info(sanctions_addresses)")}
        row = {"address_key": sanctions.key_for(RECIPIENT), "address": RECIPIENT, "currency_code": "ETH", "networks": '["ethereum"]',
               "entity_uid": "0", "entity_name": "TEST FIXTURE ENTITY", "programs": "[]", "source": sanctions.SOURCE, "active": 1,
               "first_version": "t", "last_version": "t"}
        row = {k: v for k, v in row.items() if k in cols}
        db.execute(f"INSERT INTO sanctions_addresses ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
    f = one(preview(tx=tx(SEND)), "sanctions_match")
    assert f["severity"] == "critical" and f["evidence"]["role"] == "recipient"
    assert one(preview(tx=tx(SEND), network="base"), "sanctions_match")["severity"] == "high"


# ------------------------------------------------------------------ API

def test_route_answers_without_a_provider(client):
    r = client.post(URL, json={"network": "ethereum", "typed_data": json.dumps(permit())})
    assert r.status_code == 200 and r.json()["kind"] == "typed_data" and "does not sign" in r.json()["statement"]


def test_route_needs_a_session(client):
    app.dependency_overrides.pop(get_current_user, None)
    assert client.post(URL, json={"network": "ethereum", "transaction": tx(SEND)}).status_code == 401


def _nested(levels):
    t = permit()
    t["types"]["Permit"] = [{"name": "x", "type": "Permit"}]
    t["message"] = {}
    for _ in range(levels):
        t["message"] = {"x": t["message"]}
    return json.dumps(t)


@pytest.mark.parametrize("body", [
    {"network": "ethereum"},
    {"network": "ethereum", "transaction": tx(SEND), "typed_data": "{}"},
    {"network": "ethereum", "transaction": {**tx(SEND), "private_key": "x"}},
    {"network": "solana", "transaction": tx(SEND)},
    {"network": "ethereum", "transaction": tx("0xzz")},
    {"network": "ethereum", "transaction": tx("0x" + "00" * (sp.MAX_DATA_BYTES + 1))},
    {"network": "ethereum", "transaction": tx(SEND, to="0x" + "zz" * 20)},
    {"network": "ethereum", "transaction": tx(SEND, value=str(2 ** 256))},
    {"network": "ethereum", "transaction": {"to": None}},
    {"network": "ethereum", "typed_data": "not json"},
    {"network": "ethereum", "typed_data": "[" * 60000},
    {"network": "ethereum", "typed_data": '{"types": {}, "primaryType": "A", "domain": {}, "message": {}}'},
    {"network": "ethereum", "typed_data": json.dumps(permit()).replace('"nonce": 0', '"nonce": 0, "nonce": 1')},
    {"network": "ethereum", "typed_data": "x" * (sp.MAX_TYPED_CHARS + 1)},
    {"network": "ethereum", "typed_data": _nested(40)},
    {"network": "ethereum", "transaction": tx(SEND), "expected": {"action": "mint"}},
    {"network": "ethereum", "transaction": tx(SEND), "expected": {"max_amount": "-1"}},
])
def test_bad_input_is_refused(client, body):
    assert client.post(URL, json=body).status_code == 422


def test_module_switch_covers_the_route(client, monkeypatch):
    monkeypatch.setenv("AMLPRO_DISABLED_MODULES", "safe_monitor")
    assert client.post(URL, json={"network": "ethereum", "transaction": tx(SEND)}).status_code == 403


def test_the_zksync_permit2_contract_is_known_there_and_unknown_elsewhere():
    from app.intel.signing_preview import Preview
    for network, expected in (("zksync-era", 0), ("ethereum", 1)):
        p = Preview(network, None, NOW)
        p.permit2_contract({}, "0x0000000000225e31D15943971F47aD3022F714Fa")
        assert len(p.findings) == expected


# ------------------------------------------------------------------ S4.12.02: simulation by the node (answers are invented)

FEE_TOKEN = to_checksum("0x" + "fe" * 20)
SPARE = to_checksum("0x" + "77" * 20)


def W(x):
    return "0x" + (x[2:].lower() if isinstance(x, str) else hex(x)[2:]).rjust(64, "0")


def ev(contract, topic, *parties, data="0x"):
    return {"address": contract, "topics": [topic, *(W(p) for p in parties)], "data": data}


class Node:
    """Plays a node: balances per (token or None, holder), what the transaction does to them, and the logs it writes."""

    def __init__(self, logs=(), before=None, after=None, status="0x1", error=None, symbols=None, fail=None):
        self.logs, self.before, self.after = list(logs), before or {}, after or {}
        self.status, self.error, self.symbols, self.fail, self.sent = status, error, symbols or {}, fail, []

    def rpc_provenance(self):
        return {"rpc_provider": "Test node"}

    async def rpc(self, method, params, cache=True):
        assert method == "eth_simulateV1" and cache is False and params[1] == "latest"
        body = params[0]
        assert body["validation"] is False and "stateOverrides" not in body["blockStateCalls"][0]  # no invented balance
        self.sent.append(body)
        if self.fail:
            raise self.fail
        out, done = [], False
        for c in body["blockStateCalls"][0]["calls"]:
            if c["from"] == ME.lower():
                done = True
                out.append({"status": self.status, "gasUsed": "0x5208", "logs": self.logs if self.status == "0x1" else [], "returnData": "0x",
                            **({"error": self.error} if self.error else {})})
                continue
            selector, holder = c["data"][:10], "0x" + c["data"][-40:]
            if selector in (sim._BALANCE, sim._COIN_BALANCE):
                token = None if selector == sim._COIN_BALANCE else c["to"]
                book = {(k[0].lower() if k[0] else None, k[1].lower()): v for k, v in (self.after if done else self.before).items()}
                value = book.get((token, holder), 0)
                out.append({"status": "0x1", "returnData": W(value), "logs": []})
            elif selector == sim._DECIMALS:
                out.append({"status": "0x1", "returnData": W(18), "logs": []})
            else:
                name = self.symbols.get(c["to"], "TKN").encode()
                out.append({"status": "0x1", "returnData": "0x" + (32).to_bytes(32, "big").hex() + len(name).to_bytes(32, "big").hex() + name.ljust(32, b"\0").hex(), "logs": []})
        return [{"number": "0x65", "calls": out}]


def simulate(node, monkeypatch, *, transaction, expected=None, network="ethereum"):
    monkeypatch.setattr(sp, "get_adapter", lambda _n: node)
    body = sp.PreviewIn(network=network, from_address=ME, transaction=transaction, expected=expected)
    out = asyncio.run(sp.simulate(body, {"tenant_id": "default"}))
    prose = " ".join([out["summary"], *out["limits"], *(f["text"] for f in out["findings"]), out["statement"]]).lower()
    assert not any(w in prose for w in ("safe", "low risk", "no risk", "harmless", "trusted")), prose
    return out


def test_simulated_swap_shows_measured_changes_and_no_false_alarm(monkeypatch):
    coin = "0x" + "e" * 40
    node = Node([ev(coin, sim.TRANSFER, ME, CONTRACT, data=W(10 ** 18)), ev(USDT, sim.TRANSFER, SPARE, ME, data=W(1500_000000))],
                before={(None, ME): 5 * 10 ** 18}, after={(None, ME): 4 * 10 ** 18, (USDT, ME): 1500_000000, (None, CONTRACT): 0})
    out = simulate(node, monkeypatch, transaction=tx("0x12345678", CONTRACT, str(10 ** 18)), expected={"action": "swap"})
    s = out["simulation"]
    assert s["state"] == "would_succeed" and s["block"] == 100 and s["node"] == "Test node"
    assert [(c["direction"], c["amount"], c["asset"], c["measured"]) for c in s["changes"]] == [("out", "1", "ETH", True), ("in", "1500", "USDT", True)]
    assert not {c for c in codes(out) if c.startswith("simulation_")}   # the contract passes the coin on: that is no missing receipt
    assert "did not simulate" not in " ".join(out["limits"]) and "Nothing was signed or sent" in out["statement"]


def test_simulation_finds_what_the_request_does_not_show(monkeypatch):
    logs = [ev(USDT, sim.TRANSFER, ME, SPARE, data=W(900_000000)), ev(TOKEN, sim.APPROVAL, ME, SPENDER, data=W(MAX))]
    node = Node(logs, before={(USDT, ME): 1000_000000}, after={(USDT, ME): 100_000000})
    out = simulate(node, monkeypatch, transaction=tx("0x12345678", CONTRACT), expected={"action": "swap", "token": "USDT", "max_amount": "50"})
    assert {"simulation_unseen_loss", "simulation_unseen_approval", "simulation_nothing_back", "simulation_amount_higher"} <= codes(out)
    assert one(out, "simulation_unseen_approval")["severity"] == "high" and "900 USDT" in one(out, "simulation_amount_higher")["text"]
    roles = {a["address"]: a["roles"] for a in out["addresses"]}
    assert "receives your assets in the simulation" in roles[SPARE] and "gets a permission in the simulation" in roles[SPENDER]


def test_token_that_keeps_a_part_and_token_that_only_claims_a_payment(monkeypatch):
    sent = sim.function_selector("transfer(address,uint256)") + W(RECIPIENT)[2:] + W(100 * 10 ** 18)[2:]
    node = Node([ev(FEE_TOKEN, sim.TRANSFER, ME, RECIPIENT, data=W(100 * 10 ** 18))], before={(FEE_TOKEN, ME): 100 * 10 ** 18},
                after={(FEE_TOKEN, RECIPIENT): 90 * 10 ** 18}, symbols={FEE_TOKEN.lower(): "FEE"})
    out = simulate(node, monkeypatch, transaction=tx(sent, FEE_TOKEN), expected={"action": "send", "recipient": RECIPIENT})
    f = one(out, "simulation_less_received")
    assert f["severity"] == "medium" and "90 “FEE”" in f["text"] and "100 “FEE”" in f["text"]
    assert out["simulation"]["changes"][0]["asset"] == "“FEE”" and out["simulation"]["changes"][0]["named_by"] == "the token itself"
    fake = Node([ev(TOKEN, sim.TRANSFER, SPARE, ME, data=W(5 * 10 ** 18))])
    assert "simulation_token_claims_more" in codes(simulate(fake, monkeypatch, transaction=tx("0x12345678", CONTRACT)))


def test_failure_reason_and_missing_simulation_are_never_a_good_result(monkeypatch):
    from app.chains.base import SourceUnavailable
    text = b"not today"
    data = "0x08c379a0" + (32).to_bytes(32, "big").hex() + len(text).to_bytes(32, "big").hex() + text.ljust(32, b"\0").hex()
    out = simulate(Node(status="0x0", error={"code": 3, "message": "execution reverted", "data": data}), monkeypatch, transaction=tx("0x12345678", CONTRACT))
    assert out["simulation"]["state"] == "would_fail" and "not today" in one(out, "simulation_fails")["text"]
    poor = simulate(Node(fail=SourceUnavailable("RPC error: err: insufficient funds for gas * price + value")), monkeypatch, transaction=tx(to=CONTRACT, value="5"))
    assert "does not hold enough" in poor["simulation"]["reason"]
    for message, words in (("the method eth_simulateV1 does not exist", "does not simulate"), ("timed out", "did not answer")):
        out = simulate(Node(fail=SourceUnavailable(message)), monkeypatch, transaction=tx("0x12345678", CONTRACT))
        assert out["simulation"]["state"] == "not_simulated" and words in out["simulation"]["reason"]
        assert "did not simulate" in " ".join(out["limits"]) and one(out, "unknown_function")


def test_simulation_needs_a_transaction_and_both_addresses(client):
    app.dependency_overrides[get_current_user] = lambda: {"username": "a", "role": "Investigator", "tenant_id": "default"}
    try:
        for body in ({"network": "ethereum", "transaction": tx("0x12345678", CONTRACT)}, {"network": "ethereum", "from_address": ME, "transaction": {"data": "0x6001"}},
                     {"network": "ethereum", "from_address": ME, "typed_data": "{}"}, {"network": "tron", "from_address": ME, "transaction": tx("0x", CONTRACT, "1")}):
            assert client.post(URL + "/simulate", json=body).status_code == 422, body
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_nft_batches_and_permissions_are_read_from_the_record():
    ids = "0x" + "".join(W(x)[2:] for x in (64, 160, 2, 7, 8, 2, 1, 3))
    seen = sim.flows([ev(TOKEN, sim.BATCH, ME, ME, SPARE, data=ids), ev(TOKEN, sim.APPROVAL_ALL, ME, SPENDER, data=W(1)),
                      ev(TOKEN, sim.TRANSFER, ME, SPARE, W(42), data="0x"), {"address": "x", "topics": []}, ev(TOKEN, sim.TRANSFER, ME, SPARE, data="0x")], ME)
    assert [(n["id"], n["count"]) for n in seen["nfts"]] == [("7", 1), ("8", 3), ("42", 1)]
    assert seen["approvals"][0]["all_nfts"] and not seen["moves"]
