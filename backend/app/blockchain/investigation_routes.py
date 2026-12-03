import sqlite3
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.blockchain.token_flow import TokenFlowTraceRequest, trace_token_fund_flow
from app.blockchain.adapters.tron import TronAdapter
from app.blockchain.models import TokenTransfer, TransactionDetails
from app.blockchain.tron_indexer import TronIndexStore
from app.blockchain.token_flow import TokenFlowTraceRequest

from app.blockchain.fund_flow import (
    FundFlowTraceRequest,
    trace_utxo_fund_flow,
)

router = APIRouter(
    prefix="/investigations",
    tags=["Investigations"],
)


@router.post("/bitcoin/fund-flow")
def trace_bitcoin_fund_flow(request: FundFlowTraceRequest):
    try:
        return trace_utxo_fund_flow(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))



@router.post("/token/fund-flow")
def trace_account_based_token_flow(request: TokenFlowTraceRequest):
    try:
        return trace_token_fund_flow(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))



class IndexedTronFundFlowRequest(BaseModel):
    seed_address: str = Field(min_length=1, max_length=64)
    contract_address: str = Field(min_length=1, max_length=64)
    direction: Literal["forward", "backward"] = "forward"
    max_hops: int = Field(default=3, ge=1, le=10)
    max_nodes: int = Field(default=100, ge=2, le=500)
    max_transactions: int = Field(default=5000, ge=1, le=5000)


@router.post("/tron/indexed-fund-flow")
def trace_indexed_tron_fund_flow(request: IndexedTronFundFlowRequest):
    """Trace a TRON token graph using locally indexed TRC-20 Transfer logs."""
    try:
        TronAdapter.validate_tron_address(request.seed_address)
        TronAdapter.validate_tron_address(request.contract_address)
        dataset = TronIndexStore().token_flow_dataset(
            request.contract_address, request.max_transactions
        )
        transactions = []
        for item in dataset["transactions"]:
            timestamp = (
                datetime.fromtimestamp(item["timestamp"] / 1000, tz=timezone.utc)
                if item["timestamp"] is not None else None
            )
            transfers = [TokenTransfer(**transfer) for transfer in item["token_transfers"]]
            transactions.append(TransactionDetails(
                network="tron",
                tx_hash=item["tx_hash"],
                block_height=item["block_height"],
                block_hash=item["block_hash"],
                timestamp=timestamp,
                status=item["status"],
                token_transfers=transfers,
            ))
        trace = trace_token_fund_flow(TokenFlowTraceRequest(
            network="tron",
            seed_address=request.seed_address,
            contract_address=request.contract_address,
            transactions=transactions,
            direction=request.direction,
            max_hops=request.max_hops,
            max_nodes=request.max_nodes,
        ))
        return {
            "trace": trace,
            "dataset": {
                "source": "local_tron_index",
                "contract_address": request.contract_address,
                "total_transactions": dataset["total_transactions"],
                "scanned_transactions": dataset["scanned_transactions"],
                "truncated": dataset["truncated"],
                "token_decimals_enriched": False,
                "coverage_note": (
                    "Trace uses only indexed standard TRC-20 Transfer event logs for this contract. "
                    "Token decimals and symbols are not inferred; raw amounts are preserved."
                ),
            },
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="TRON index storage is unavailable")
