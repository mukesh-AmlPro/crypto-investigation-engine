import pytest
from decimal import Decimal

from app.blockchain.fund_flow import (
    FundFlowTraceRequest,
    trace_utxo_fund_flow,
)
from app.blockchain.models import (
    TransactionDetails,
    TransactionInput,
    TransactionOutput,
)


def tx(tx_hash, inputs=None, outputs=None):
    return TransactionDetails(
        network="bitcoin",
        tx_hash=tx_hash,
        status="confirmed",
        inputs=inputs or [],
        outputs=outputs or [],
    )


def test_traces_exact_utxo_spends_across_multiple_hops():
    first = tx(
        "a" * 64,
        outputs=[TransactionOutput(output_index=0, amount="1.0", asset="BTC")],
    )
    second = tx(
        "b" * 64,
        inputs=[TransactionInput(prev_tx_hash="a" * 64, output_index=0, amount="1.0")],
        outputs=[TransactionOutput(output_index=1, amount="0.8", asset="BTC")],
    )
    third = tx(
        "c" * 64,
        inputs=[TransactionInput(prev_tx_hash="b" * 64, output_index=1, amount="0.8")],
        outputs=[TransactionOutput(output_index=0, amount="0.7", asset="BTC")],
    )

    result = trace_utxo_fund_flow(FundFlowTraceRequest(
        seed_tx_hash="a" * 64,
        transactions=[first, second, third],
        max_hops=2,
    ))

    assert [node.hop for node in result.nodes] == [0, 1, 2]
    assert len(result.edges) == 2
    assert result.edges[0].amount == Decimal('1')
    assert result.edges[1].amount == Decimal('0.8')
    assert result.truncated is False


def test_output_index_limits_seed_outpoints():
    first = tx(
        "a" * 64,
        outputs=[
            TransactionOutput(output_index=0, amount="1"),
            TransactionOutput(output_index=1, amount="2"),
        ],
    )
    spend_zero = tx(
        "b" * 64,
        inputs=[TransactionInput(prev_tx_hash="a" * 64, output_index=0)],
        outputs=[TransactionOutput(output_index=0, amount="0.9")],
    )
    spend_one = tx(
        "c" * 64,
        inputs=[TransactionInput(prev_tx_hash="a" * 64, output_index=1)],
        outputs=[TransactionOutput(output_index=0, amount="1.9")],
    )

    result = trace_utxo_fund_flow(FundFlowTraceRequest(
        seed_tx_hash="a" * 64,
        output_index=1,
        transactions=[first, spend_zero, spend_one],
    ))

    assert {node.tx_hash for node in result.nodes} == {"a" * 64, "c" * 64}
    assert len(result.edges) == 1


def test_missing_seed_transaction_is_rejected():
    with pytest.raises(ValueError, match="not present"):
        trace_utxo_fund_flow(FundFlowTraceRequest(
            seed_tx_hash="f" * 64,
            transactions=[tx("a" * 64)],
        ))


def test_duplicate_transactions_are_rejected():
    duplicate = tx("a" * 64)
    with pytest.raises(ValueError, match="Duplicate"):
        trace_utxo_fund_flow(FundFlowTraceRequest(
            seed_tx_hash="a" * 64,
            transactions=[duplicate, duplicate],
        ))


def test_node_limit_marks_trace_as_truncated():
    first = tx(
        "a" * 64,
        outputs=[TransactionOutput(output_index=0, amount="1")],
    )
    children = [
        tx(
            f"{i:064x}",
            inputs=[TransactionInput(prev_tx_hash="a" * 64, output_index=0)],
        )
        for i in range(1, 5)
    ]
    result = trace_utxo_fund_flow(FundFlowTraceRequest(
        seed_tx_hash="a" * 64,
        transactions=[first, *children],
        max_nodes=2,
    ))

    assert len(result.nodes) == 2
    assert result.truncated is True
