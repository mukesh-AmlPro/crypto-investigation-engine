from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class TransactionInput(BaseModel):
    address: Optional[str] = None
    amount: Optional[Decimal] = None
    asset: Optional[str] = None
    prev_tx_hash: Optional[str] = None
    output_index: Optional[int] = None
    coinbase: bool = False


class TransactionOutput(BaseModel):
    address: Optional[str] = None
    amount: Optional[Decimal] = None
    asset: Optional[str] = None
    output_index: Optional[int] = None
    script_type: Optional[str] = None


class TokenTransfer(BaseModel):
    contract_address: str
    from_address: Optional[str] = None
    to_address: Optional[str] = None
    raw_amount: str
    event_index: Optional[int] = None
    decimals: Optional[int] = Field(default=None, ge=0, le=36)
    amount: Optional[Decimal] = None
    symbol: Optional[str] = None


class TransactionDetails(BaseModel):
    network: str
    tx_hash: str
    block_height: Optional[int] = None
    block_hash: Optional[str] = None
    timestamp: Optional[datetime] = None
    status: str = "unknown"
    confirmations: Optional[int] = None
    fee: Optional[Decimal] = None
    size: Optional[int] = None
    virtual_size: Optional[int] = None
    weight: Optional[int] = None
    inputs: list[TransactionInput] = Field(default_factory=list)
    outputs: list[TransactionOutput] = Field(default_factory=list)
    token_transfers: list[TokenTransfer] = Field(default_factory=list)
    token_transfers_truncated: bool = False


class WalletBalance(BaseModel):
    network: str
    address: str
    asset: str
    balance: Decimal
    last_updated: Optional[datetime] = None
