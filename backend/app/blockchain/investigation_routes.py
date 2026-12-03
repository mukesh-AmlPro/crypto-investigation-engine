from fastapi import APIRouter, HTTPException

from app.blockchain.token_flow import TokenFlowTraceRequest, trace_token_fund_flow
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
