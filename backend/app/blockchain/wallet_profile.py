from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.blockchain.models import TransactionDetails


class BitcoinAddressProfile(BaseModel):
    network: str = "bitcoin"
    address: str
    asset: str = "BTC"
    transaction_count: int
    incoming_transaction_count: int
    outgoing_transaction_count: int
    incoming_total: Decimal
    outgoing_total: Decimal
    net_observed_flow: Decimal
    unique_counterparty_count: int
    counterparties: list[str]
    transactions_without_counterparty_data: int
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    history_returned: int
    requested_limit: int
    history_may_be_incomplete: bool
    source: str = "configured_esplora_provider"


def build_bitcoin_address_profile(
    address: str,
    transactions: list[TransactionDetails],
    *,
    requested_limit: int,
) -> BitcoinAddressProfile:
    """Summarize address participation in a supplied Bitcoin transaction set.

    Flow totals are gross observed input/output amounts, not a historical
    balance and not a statement of legal or beneficial ownership.
    """
    target = address.strip()
    if not target:
        raise ValueError("Bitcoin address is required")
    if requested_limit < 1 or requested_limit > 500:
        raise ValueError("Requested history limit must be between 1 and 500")

    relevant = []
    incoming_total = Decimal("0")
    outgoing_total = Decimal("0")
    incoming_count = 0
    outgoing_count = 0
    counterparties: set[str] = set()
    without_counterparty = 0
    timestamps: list[datetime] = []

    for tx in transactions:
        incoming_outputs = [
            output for output in tx.outputs
            if output.address == target and output.amount is not None
        ]
        outgoing_inputs = [
            item for item in tx.inputs
            if item.address == target and item.amount is not None
        ]
        if not incoming_outputs and not outgoing_inputs:
            continue

        relevant.append(tx)
        incoming_total += sum(
            (output.amount for output in incoming_outputs),
            Decimal("0"),
        )
        outgoing_total += sum(
            (item.amount for item in outgoing_inputs),
            Decimal("0"),
        )

        if incoming_outputs:
            incoming_count += 1
        if outgoing_inputs:
            outgoing_count += 1

        transaction_counterparties: set[str] = set()
        if incoming_outputs:
            transaction_counterparties.update(
                item.address for item in tx.inputs
                if item.address and item.address != target
            )
        if outgoing_inputs:
            transaction_counterparties.update(
                output.address for output in tx.outputs
                if output.address and output.address != target
            )
        if incoming_outputs or outgoing_inputs:
            if transaction_counterparties:
                counterparties.update(transaction_counterparties)
            else:
                without_counterparty += 1

        if tx.timestamp:
            timestamps.append(tx.timestamp)

    return BitcoinAddressProfile(
        address=target,
        transaction_count=len(relevant),
        incoming_transaction_count=incoming_count,
        outgoing_transaction_count=outgoing_count,
        incoming_total=incoming_total,
        outgoing_total=outgoing_total,
        net_observed_flow=incoming_total - outgoing_total,
        unique_counterparty_count=len(counterparties),
        counterparties=sorted(counterparties),
        transactions_without_counterparty_data=without_counterparty,
        first_seen=min(timestamps) if timestamps else None,
        last_seen=max(timestamps) if timestamps else None,
        history_returned=len(transactions),
        requested_limit=requested_limit,
        history_may_be_incomplete=len(transactions) >= requested_limit,
    )
