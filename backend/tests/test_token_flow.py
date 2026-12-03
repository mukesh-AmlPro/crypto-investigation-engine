import pytest
from decimal import Decimal

from app.blockchain.models import TokenTransfer, TransactionDetails
from app.blockchain.token_flow import TokenFlowTraceRequest, trace_token_fund_flow


def tx(tx_hash, network, transfers):
    return TransactionDetails(
        network=network,
        tx_hash=tx_hash,
        status="confirmed",
        token_transfers=transfers,
    )


def transfer(sender, recipient, amount, contract="0x" + "d" * 40, index=0):
    return TokenTransfer(
        contract_address=contract,
        from_address=sender,
        to_address=recipient,
        raw_amount=str(amount),
        decimals=6,
        amount=Decimal(str(amount)) / Decimal("1000000"),
        symbol="USDC",
        event_index=index,
    )


def test_traces_erc20_transfers_forward():
    a, b, c = "0x" + "a" * 40, "0x" + "b" * 40, "0x" + "c" * 40
    transactions = [
        tx("0x" + "1" * 64, "ethereum", [transfer(a, b, 1_000_000)]),
        tx("0x" + "2" * 64, "ethereum", [transfer(b, c, 500_000, index=1)]),
    ]

    result = trace_token_fund_flow(TokenFlowTraceRequest(
        network="ethereum",
        seed_address=a.upper().replace("0X", "0x"),
        contract_address="0x" + "d" * 40,
        transactions=transactions,
        max_hops=2,
    ))

    assert [node.hop for node in result.nodes] == [0, 1, 2]
    assert len(result.edges) == 2
    assert result.edges[0].amount == 1
    assert result.edges[1].amount == 0.5


def test_traces_trc20_transfers_backward_case_sensitively():
    a, b, c = "TSourceAddress", "TMiddleAddress", "TSeedAddress"
    contract = "TTokenContract"
    transactions = [
        tx("a" * 64, "tron", [
            transfer(a, b, 1_000_000, contract=contract)
        ]),
        tx("b" * 64, "tron", [
            transfer(b, c, 500_000, contract=contract, index=1)
        ]),
    ]

    result = trace_token_fund_flow(TokenFlowTraceRequest(
        network="tron",
        seed_address=c,
        direction="backward",
        contract_address=contract,
        transactions=transactions,
        max_hops=2,
    ))

    assert result.direction == "backward"
    assert [node.hop for node in result.nodes] == [0, 1, 2]
    assert result.edges[0].from_address == b
    assert result.edges[1].from_address == a


def test_token_flow_rejects_unknown_seed():
    with pytest.raises(ValueError, match="not present"):
        trace_token_fund_flow(TokenFlowTraceRequest(
            network="ethereum",
            seed_address="0x" + "f" * 40,
            contract_address="0x" + "d" * 40,
            transactions=[
                tx("0x" + "1" * 64, "ethereum", [
                    transfer("0x" + "a" * 40, "0x" + "b" * 40, 1)
                ])
            ],
        ))


def test_token_flow_filters_by_contract_and_bounds_nodes():
    a, b, c = "0x" + "a" * 40, "0x" + "b" * 40, "0x" + "c" * 40
    transactions = [
        tx("0x" + "1" * 64, "ethereum", [transfer(a, b, 1_000_000)]),
        tx("0x" + "2" * 64, "ethereum", [
            transfer(b, c, 500_000, contract="0x" + "e" * 40)
        ]),
    ]
    result = trace_token_fund_flow(TokenFlowTraceRequest(
        network="ethereum",
        seed_address=a,
        contract_address="0x" + "d" * 40,
        transactions=transactions,
        max_nodes=2,
    ))

    assert len(result.nodes) == 2
    assert len(result.edges) == 1
    assert result.truncated is False



def test_token_flow_reports_truncation_when_node_cap_is_reached():
    a, b, c, d = [
        "0x" + char * 40 for char in ("a", "b", "c", "e")
    ]
    contract = "0x" + "d" * 40
    transactions = [
        tx("0x" + "1" * 64, "ethereum", [transfer(a, b, 1_000_000, contract)]),
        tx("0x" + "2" * 64, "ethereum", [transfer(b, c, 500_000, contract)]),
        tx("0x" + "3" * 64, "ethereum", [transfer(c, d, 250_000, contract)]),
    ]

    result = trace_token_fund_flow(TokenFlowTraceRequest(
        network="ethereum",
        seed_address=a,
        contract_address=contract,
        transactions=transactions,
        max_hops=5,
        max_nodes=2,
    ))

    assert len(result.nodes) == 2
    assert len(result.edges) == 1
    assert result.truncated is True
