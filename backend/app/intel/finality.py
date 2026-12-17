"""Conservative confirmation-depth evidence for wallet monitoring.

Depth is an observed block-height delta, not a network finality guarantee or
risk threshold. Unknown/non-monotonic height models remain explicitly unknown.
"""

import re

from app.chains.evm import EVM_CONFIG

UTXO_HEIGHT_NETWORKS = frozenset({"bitcoin", "litecoin", "dogecoin", "bitcoin-cash", "cardano"})


def _height(value):
    """Parse only exact, nonnegative integer height forms emitted by supported adapters.

    Accepted forms are nonnegative Python integers, canonical decimal strings,
    and canonical 0x-prefixed hexadecimal quantity strings. Booleans and floats
    are rejected rather than being coerced into a block number.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value and value.bit_length() <= 256 else None
    if not isinstance(value, str):
        return None
    # Bound conversion work before regex matching or int(), even for hostile
    # provider metadata. 78 decimal digits cover uint256; 64 hex nibbles cover
    # its canonical quantity representation.
    if len(value) > 78 and not value.startswith("0x"):
        return None
    if value.startswith("0x") and len(value) > 66:
        return None
    if re.fullmatch(r"(?:0|[1-9][0-9]*)", value):
        parsed = int(value, 10)
        return parsed if parsed.bit_length() <= 256 else None
    if re.fullmatch(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)", value):
        return int(value[2:], 16)
    return None


def supports_height_depth(network: str, family: str | None) -> bool:
    """Only registered network/family pairs with a numeric monotonic height are supported."""
    if network in EVM_CONFIG:
        return family == "EVM"
    if network in UTXO_HEIGHT_NETWORKS:
        return family == "UTXO"
    return network == "tron" and family == "Account"


def confirmation_evidence(network: str, family: str | None, transfer: dict, latest_block=None) -> dict:
    if not supports_height_depth(network, family):
        return {"status": "not_available", "confirmations": None,
                "note": "This network's confirmation-height model has not been verified."}
    status = str(transfer.get("status") or "").lower()
    if status in {"pending", "unconfirmed", "mempool"}:
        return {"status": "pending", "confirmations": 0, "note": "Provider reports an unconfirmed transfer."}
    if status not in {"confirmed", "success", "finalized"}:
        return {"status": "unknown", "confirmations": None,
                "note": "Provider did not report a confirmed transfer status."}
    inclusion, head = _height(transfer.get("block")), _height(latest_block)
    if inclusion is None or head is None:
        return {"status": "unknown", "confirmations": None,
                "note": "A numeric inclusion block and latest block were unavailable."}
    if inclusion > head:
        return {"status": "height_mismatch", "confirmations": None, "inclusion_block": inclusion,
                "latest_block": head,
                "note": "Inclusion block is above the observed head; provider lag or a chain reorganization may explain the mismatch."}
    return {"status": "observed", "confirmations": head - inclusion + 1, "inclusion_block": inclusion,
            "latest_block": head, "basis": "latest block height minus inclusion height plus one",
            "note": "Observed confirmation depth only; this does not establish protocol finality."}
