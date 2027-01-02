"""What kind of contract a piece of code is, read from the code alone (roadmap S13.12).

Every rule is a technical fact about the code: an exact program, a published pattern (EIP-1167, EIP-1967), or the function selectors that its
dispatcher compares. A kind never says who owns the contract, and a token or pool interface does not say that the token or pool is genuine.
"""
from __future__ import annotations

import re

# id, short name, what the code shows. The ids are stored in the index files: never reuse or renumber one.
KINDS = (
    (0, "contract", "Smart contract; its code matches none of the kinds below."),
    (1, "empty", "Created by a contract creation that left no code, or code of no use. It can receive assets that nobody can move."),
    (2, "gas-storage", "Stub that was made to store gas refunds (GasToken, CHI and copies). It holds no funds of a user."),
    (3, "clone", "Minimal proxy (EIP-1167 or a variant): it runs the code of one fixed other contract."),
    (4, "upgradeable-proxy", "Proxy whose code address is kept in storage, so the program behind it can be replaced."),
    (5, "safe-wallet", "Proxy of a Safe (Gnosis Safe) multi-signature wallet."),
    (6, "multisig-wallet", "Wallet that needs confirmations by several signers."),
    (7, "smart-account", "Smart account that validates ERC-4337 user operations."),
    (8, "deposit-forwarder", "Deposit contract with functions that sweep what it receives to a fixed parent or owner. Exchanges and payment services use this pattern."),
    (9, "fungible-token", "Has the functions of an ERC-20 token. That does not make the token genuine or valuable."),
    (10, "nft", "Has the functions of an ERC-721 or ERC-1155 collection."),
    (11, "liquidity-pool", "Has the functions of a trading pool (Uniswap v2, v3, Curve or Balancer style). The factory has to be checked before it is called official."),
    (12, "vault", "Has the functions of an ERC-4626 vault."),
    (13, "timelock", "Has the functions of a timelock that delays administrator actions."),
)
NAME = {i: n for i, n, _ in KINDS}
ID = {n: i for i, n, _ in KINDS}

CLONE = re.compile(rb"^\x36\x3d\x3d\x37\x3d\x3d\x3d\x36\x3d\x73(.{20})\x5a\xf4\x3d\x82\x80\x3e\x90\x3d\x91\x60\x2b\x57\xfd\x5b\xf3", re.S)
CLONE_VARIANTS = (
    re.compile(rb"^\x36\x60\x00\x60\x00\x37\x61\x10\x00\x60\x00\x36\x60\x00\x73(.{20})\x5a\xf4", re.S),                      # early clone factory
    re.compile(rb"^\x58\x36\x81\x80\x37\x80\x80\x36\x81\x73(.{20})\x5a\xf4\x3d\x91\x90\x82\x82\x80\x3e\x60\x2b\x57\xfd\x5b\xf3", re.S),
    re.compile(rb"^\x3d\x3d\x3d\x3d\x36\x3d\x3d\x37\x36\x3d\x73(.{20})\x5a\xf4\x3d\x3d\x93\x80\x3e\x60\x2a\x57\xfd\x5b\xf3", re.S),  # Vyper and Solady clone
    re.compile(rb"^\x36\x60\x00\x60\x00\x37\x60\x00\x60\x00\x36\x60\x00\x73(.{20})\x5a\xf4", re.S),
    re.compile(rb"^\x36\x3d\x3d\x37.{0,24}\x73(.{20})\x5a\xf4", re.S),                                                     # with arguments behind it
)
GAS_STUB = re.compile(rb"^[\x6a-\x73].{11,20}(?:\x33\x18\x58\x57\x33\xff|\x33\x18\x56\x5b\x33\xff|\x33\x03\x43\x57\x33\xff|\x33\x18\x58\x57\x33\xff)$", re.S)
SLOT_IMPLEMENTATION = bytes.fromhex("360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc")
SLOT_BEACON = bytes.fromhex("a3f0ad74e5423aebfd80d3ef4346578335a9a72aeaee59ff6cb3582b35133d50")
SLOT_OLD = bytes.fromhex("7050c9e0f4ca769c69bd3a8ef740bc37934f8e2c036e5a723fd8ee048ed3f8c3")     # org.zeppelinos.proxy.implementation
SLOT_1822 = bytes.fromhex("c5f16f0fcc639fa48a6947836d9850f504798523bf8c9a3a87d5876cf622bcf7")
SELECTORS = re.compile(rb"\x63(.{4})(?=\x14|\x81\x14|\x82\x14|\x90\x14|\x60\x00\x51\x14|\x81\x18|\x82\x18|\x18|\x1b\x60|\x11|\x81\x11)|\x62(.{3})(?=\x14|\x81\x14)", re.S)

h = bytes.fromhex
ERC20 = {h("18160ddd"), h("70a08231"), h("a9059cbb"), h("23b872dd"), h("095ea7b3"), h("dd62ed3e")}
ERC721 = {h("6352211e"), h("42842e0e"), h("a22cb465")}
ERC1155 = {h("4e1273f4"), h("2eb2c2d6"), h("a22cb465")}
POOLS = ({h("0902f1ac"), h("0dfe1681"), h("d21220a7"), h("022c0d9f")},     # getReserves, token0, token1, swap
         {h("3850c7bd"), h("0dfe1681"), h("d21220a7"), h("128acb08")},     # slot0, token0, token1, swap
         {h("bb7b8b80"), h("c6610657"), h("3df02124")},                    # get_virtual_price, coins(uint256), exchange
         {h("38fff2d0"), h("8d928af8"), h("55c67628")})                    # getPoolId, getVault, getSwapFeePercentage
VAULT = {h("38d52e0f"), h("6e553f65"), h("ba087652"), h("07a2d13a")}       # asset, deposit, redeem, convertToAssets
ACCOUNT = (h("3a871cdd"), h("19822f7c"))                                   # validateUserOp, v0.6 and v0.7
MULTISIG = ({h("c6427474"), h("c01a8c84"), h("20ea8d86")},                 # submitTransaction, confirmTransaction, revokeConfirmation
            {h("39125215"), h("2da03409")},                                # sendMultiSig, flushForwarderTokens
            {h("6a761202"), h("e318b52b"), h("a0e67e2b")})                 # execTransaction, swapOwner, getOwners (a Safe itself)
FORWARDER = ({h("3ef13367"), h("6b9f96ea")}, {h("6ea056a9"), h("c0ee0b8a")})  # flushTokens and flush; sweep and tokenFallback
TIMELOCK = ({h("3a66f901"), h("0825f38f"), h("6a42b8f8")}, {h("01d5062a"), h("134008d3"), h("f27a0c92")})
UPGRADE = h("3659cfe6"), h("5c60da1b"), h("4f1ef286")


def selectors(code: bytes) -> set[bytes]:
    """Function selectors that the dispatcher compares. A selector that starts with a zero byte is pushed as three bytes."""
    return {a or b"\0" + b for a, b in SELECTORS.findall(code)}


def target_of(code: bytes) -> str | None:
    """The fixed address that a clone runs."""
    for rule in (CLONE, *CLONE_VARIANTS):
        if m := rule.match(code):
            return "0x" + m.group(1).hex()
    return None


def kind_of(code: bytes) -> tuple[int, str | None]:
    """(kind, address that it runs when it is a clone)."""
    if len(code) <= 2 or code in (h("6080604052600080fd00"), h("60806040525f80fdfe")) or (len(code) < 90 and code.startswith(h("6080604052600080fd00a2"))):
        return (ID["gas-storage"] if code == h("33ff") else ID["empty"]), None
    if GAS_STUB.match(code):
        return ID["gas-storage"], None
    if target := target_of(code):
        return ID["clone"], target
    if h("a619486e") in code[:90] and len(code) < 260:
        return ID["safe-wallet"], None
    found = selectors(code)
    if any(s in found for s in ACCOUNT):
        return ID["smart-account"], None
    if any(rule <= found for rule in POOLS):
        return ID["liquidity-pool"], None
    if VAULT <= found:
        return ID["vault"], None
    if ERC721 <= found or ERC1155 <= found:
        return ID["nft"], None
    if ERC20 <= found:
        return ID["fungible-token"], None
    if any(rule <= found for rule in MULTISIG):
        return ID["multisig-wallet"], None
    if any(rule <= found for rule in FORWARDER) and len(found) < 14:
        return ID["deposit-forwarder"], None
    if any(rule <= found for rule in TIMELOCK):
        return ID["timelock"], None
    if len(code) < 4000 and (any(slot in code for slot in (SLOT_IMPLEMENTATION, SLOT_BEACON, SLOT_OLD, SLOT_1822)) or sum(s in found for s in UPGRADE) >= 2):
        return ID["upgradeable-proxy"], None
    return ID["contract"], None
