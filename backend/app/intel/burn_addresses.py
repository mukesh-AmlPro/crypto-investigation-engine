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
