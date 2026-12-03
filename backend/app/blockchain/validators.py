
from decimal import Decimal
from app.blockchain.models import (
    TransactionDetails,
    WalletBalance,
)


def validate_transaction(
    transaction: TransactionDetails,
) -> bool:
    """Validate normalized blockchain transaction data."""

    if not transaction.network.strip():
        raise ValueError("Network name is required")

    if not transaction.tx_hash.strip():
        raise ValueError("Transaction hash is required")

    if transaction.block_height is not None:
        if transaction.block_height < 0:
            raise ValueError("Block height cannot be negative")

    if transaction.fee is not None:
        if transaction.fee < Decimal("0"):
            raise ValueError("Transaction fee cannot be negative")

    for item in transaction.inputs + transaction.outputs:
        if item.amount is not None and item.amount < Decimal("0"):
            raise ValueError("Transaction amount cannot be negative")

    return True


def validate_wallet_balance(
    balance: WalletBalance,
) -> bool:
    """Validate normalized wallet balance data."""

    if not balance.network.strip():
        raise ValueError("Network name is required")

    if not balance.address.strip():
        raise ValueError("Wallet address is required")

    if not balance.asset.strip():
        raise ValueError("Asset name is required")

    if balance.balance < Decimal("0"):
        raise ValueError("Wallet balance cannot be negative")

    return True
