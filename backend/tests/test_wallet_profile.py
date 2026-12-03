from datetime import datetime, timezone
from decimal import Decimal

from app.blockchain.models import (
    TransactionDetails,
    TransactionInput,
    TransactionOutput,
)
from app.blockchain.wallet_profile import build_bitcoin_address_profile


def test_wallet_profile_calculates_gross_incoming_outgoing_and_counterparties():
    target = "bc1qtarget"
    incoming = TransactionDetails(
        network="bitcoin",
        tx_hash="a" * 64,
        status="confirmed",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        inputs=[TransactionInput(address="bc1qsender", amount="1.2", asset="BTC")],
        outputs=[
            TransactionOutput(address=target, amount="1.0", output_index=0, asset="BTC"),
            TransactionOutput(address="bc1qchange", amount="0.2", output_index=1, asset="BTC"),
        ],
    )
    outgoing = TransactionDetails(
        network="bitcoin",
        tx_hash="b" * 64,
        status="confirmed",
        timestamp=datetime(2026, 2, 1, tzinfo=timezone.utc),
        inputs=[TransactionInput(address=target, amount="0.5", asset="BTC")],
        outputs=[
            TransactionOutput(address="bc1qrecipient", amount="0.49", output_index=0, asset="BTC")
        ],
    )

    result = build_bitcoin_address_profile(
        target, [incoming, outgoing], requested_limit=10
    )

    assert result.transaction_count == 2
    assert result.incoming_transaction_count == 1
    assert result.outgoing_transaction_count == 1
    assert result.incoming_total == Decimal("1.0")
    assert result.outgoing_total == Decimal("0.5")
    assert result.net_observed_flow == Decimal("0.5")
    assert result.counterparties == ["bc1qrecipient", "bc1qsender"]
    assert result.first_seen == datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert result.last_seen == datetime(2026, 2, 1, tzinfo=timezone.utc)
    assert result.history_may_be_incomplete is False


def test_wallet_profile_does_not_infer_missing_counterparties():
    tx = TransactionDetails(
        network="bitcoin",
        tx_hash="c" * 64,
        status="unconfirmed",
        inputs=[TransactionInput(address="bc1qtarget", amount="1.0")],
        outputs=[TransactionOutput(amount="0.9", output_index=0)],
    )
    result = build_bitcoin_address_profile(
        "bc1qtarget", [tx], requested_limit=1
    )

    assert result.unique_counterparty_count == 0
    assert result.transactions_without_counterparty_data == 1
    assert result.history_may_be_incomplete is True
