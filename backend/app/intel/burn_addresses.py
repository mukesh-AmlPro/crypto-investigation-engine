"""Addresses that nobody uses: the chain or token contracts write them when tokens are created or destroyed.

Explorers record "mint" as a transfer from such an address and "burn" (also unwrapping WETH) as a transfer to it. The transfer is real,
but the address is no wallet: following it joins complete strangers. A trace may end there, never go through.
"""
from app.chains.evm_config import EVM_CONFIG

EVM_BURN = {"0x" + "0" * 40, "0x000000000000000000000000000000000000dead"}
BURN = {"tron": {"T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb"}, "solana": {"1nc1nerator11111111111111111111111111111111"}}


def is_burn(network: str, address) -> bool:
    if not isinstance(address, str):
        return False
    return address.lower() in EVM_BURN if network in EVM_CONFIG else address in BURN.get(network, ())


def is_nobody(address) -> bool:
    """The same without a network, for code that only has transfer rows. The addresses are too special to be anyone's on another network."""
    return isinstance(address, str) and (address.lower() in EVM_BURN or any(address in b for b in BURN.values()))


def built_in_label(network: str, address: str) -> dict:
    """What AMLPro says about such an address, in place of any dataset's label (GraphSense calls the zero address "maker_FAUCET")."""
    return {"id": None, "network": network, "address": address, "label": "Zero or burn address: tokens are created or destroyed here, nobody uses it",
            "category": "other", "classification": "INDEPENDENTLY VERIFIED", "source": "AMLPro: token standards", "source_url": "", "publication_date": None,
            "retrieved_at": None, "evidence_reference": "", "confidence": "high", "last_reviewed": None, "created_by": "system", "tenant_id": None, "origin": "built-in",
            "active": 1, "review_status": "approved", "entity": "", "first_identified": None, "effective_date": None, "relationship": "direct", "analyst_notes": "",
            "reviewed_by": None, "source_last_verified": None, "expires_at": None, "removal_date": None}
