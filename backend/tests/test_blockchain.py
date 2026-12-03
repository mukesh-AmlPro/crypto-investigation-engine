
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.blockchain.models import (
    TransactionDetails,
    TransactionInput,
    WalletBalance,
)
from app.blockchain.validators import (
    validate_transaction,
    validate_wallet_balance,
)
from app.blockchain.networks import (
    get_initial_networks,
    get_planned_networks,
)


def test_valid_transaction():
    transaction = TransactionDetails(
        network="bitcoin",
        tx_hash="test_transaction_123",
        fee=Decimal("0.0001"),
        inputs=[
            TransactionInput(
                address="test_sender",
                amount=Decimal("1.0"),
                asset="BTC",
            )
        ],
    )

    assert validate_transaction(transaction) is True


def test_negative_transaction_fee():
    transaction = TransactionDetails(
        network="bitcoin",
        tx_hash="test_transaction_123",
        fee=Decimal("-0.01"),
    )

    with pytest.raises(ValueError):
        validate_transaction(transaction)


def test_valid_wallet_balance():
    balance = WalletBalance(
        network="ethereum",
        address="test_wallet",
        asset="ETH",
        balance=Decimal("2.5"),
    )

    assert validate_wallet_balance(balance) is True


def test_negative_wallet_balance():
    balance = WalletBalance(
        network="ethereum",
        address="test_wallet",
        asset="ETH",
        balance=Decimal("-1"),
    )

    with pytest.raises(ValueError):
        validate_wallet_balance(balance)


def test_initial_network_configuration():
    networks = get_initial_networks()

    assert "bitcoin" in networks
    assert "ethereum" in networks
    assert "tron" in networks


def test_planned_networks_are_separate():
    planned = get_planned_networks()

    assert "Solana" in planned
    assert "Polygon" in planned



def test_initial_networks_mark_all_three_adapters_available():
    networks = get_initial_networks()
    assert networks["bitcoin"]["status"] == "adapter_available"
    assert networks["ethereum"]["status"] == "adapter_available"
    assert networks["tron"]["status"] == "adapter_available"


def test_default_registry_registers_only_configured_adapters():
    from app.blockchain.registry import create_default_registry

    env = {
        "BITCOIN_RPC_URL": "http://127.0.0.1:8332",
        "BITCOIN_RPC_USER": "test-user",
        "BITCOIN_RPC_PASSWORD": "test-password",
        "ETHEREUM_RPC_URL": "http://127.0.0.1:8545",
        "TRON_API_BASE_URL": "http://127.0.0.1:8090",
    }
    with patch.dict("os.environ", env, clear=True):
        registry = create_default_registry()

    assert registry.list_networks() == ["bitcoin", "ethereum", "tron"]


def test_default_registry_is_empty_without_provider_configuration():
    from app.blockchain.registry import create_default_registry

    with patch.dict("os.environ", {}, clear=True):
        registry = create_default_registry()

    assert registry.list_networks() == []
