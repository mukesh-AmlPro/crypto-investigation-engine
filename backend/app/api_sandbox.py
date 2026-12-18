"""API documentation page and safe integration sandbox (roadmap S12.12.02).

GET /api/v1/sandbox/wallet/{network}/{address} accepts a real scoped API token (wallet:read) but never calls a
blockchain provider, never reads customer data and never spends the monthly search allowance. It returns a
deterministic SYNTHETIC answer shaped like the live wallet response's main fields, so integrators can build and test
their code safely. Every answer says sandbox: true and synthetic: true; nothing in it is a finding about a real wallet.
"""
import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Path

from app.api_tokens import require_scope

router = APIRouter(prefix="/api/v1/sandbox", tags=["Scoped API tokens"])
BANDS = ("Low", "Medium", "High", "Critical")
INDICATORS = ("synthetic_high_velocity", "synthetic_new_counterparty", "synthetic_mixer_exposure", "synthetic_peel_chain")


def synthetic_wallet(network: str, address: str) -> dict:
    seed = hashlib.sha256(f"{network}:{address}".encode()).digest()
    score = seed[0] % 101
    band = BANDS[min(3, score // 26)]
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    txs = [{"tx_hash": "sandbox-" + hashlib.sha256(seed + bytes([i])).hexdigest()[:24],
            "direction": "in" if seed[i + 1] % 2 else "out",
            "amount": round(seed[i + 2] / 10, 1),
            "counterparty": "sandbox-counterparty-" + str(seed[i + 3] % 50),
            "timestamp": (base + timedelta(hours=seed[i + 4] * (i + 1))).isoformat()} for i in range(5)]
    return {"sandbox": True, "synthetic": True, "network": network, "address": address,
            "risk": {"score": score, "band": band,
                     "indicators": [INDICATORS[j] for j in range(4) if seed[10 + j] % 3 == 0],
                     "explanation": "Synthetic sandbox value. Live risk scores are investigative leads, never proof."},
            "transactions": txs,
            "note": "SANDBOX: synthetic data for integration testing. No provider was called and no search was counted."}


@router.get("/wallet/{network}/{address}")
def sandbox_wallet(network: str = Path(..., pattern=r"^[a-z0-9-]{2,40}$"),
                   address: str = Path(..., min_length=2, max_length=130),
                   user=Depends(require_scope("wallet:read"))):
    return synthetic_wallet(network, address)
