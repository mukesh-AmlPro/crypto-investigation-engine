from fastapi import APIRouter, HTTPException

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
