
from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class TransactionInput(BaseModel):
    address: Optional[str] = None
    amount: Optional[Decimal] = None
    asset: Optional[str] = None


class TransactionOutput(BaseModel):
    address: Optional[str] = None
    amount: Optional[Decimal] = None
    asset: Optional[str] = None


class TransactionDetails(BaseModel):
    network: str
    tx_hash: str
    block_height: Optional[int] = None
    timestamp: Optional[datetime] = None
    status: str = "unknown"
    fee: Optional[Decimal] = None
    inputs: list[TransactionInput] = Field(default_factory=list)
    outputs: list[TransactionOutput] = Field(default_factory=list)


class WalletBalance(BaseModel):
    network: str
    address: str
    asset: str
    balance: Decimal
    last_updated: Optional[datetime] = None
