"""Monthly quota metering for legacy blockchain API routes."""
import re

from fastapi import Depends, Request, Response

from app.auth import get_current_user
from app.entitlements import finish, reserve


def metric_for_path(path: str, method: str) -> str | None:
    """Map provider-backed blockchain searches to the platform's two quota buckets."""
    if method.upper() == "GET" and ("/transaction/" in path or "/tx/" in path):
        return "transaction_searches"
    if method.upper() == "POST" and "/index/" in path and any(
        action in path for action in ("/blocks", "/native-transfers", "/next")
    ):
        return "transaction_searches"
    if method.upper() == "GET" and re.fullmatch(r"/api/v1/chains/[a-z0-9-]{2,40}/block/[0-9]+", path):
        # A direct block fetch is transaction-context evidence, like the metered
        # block-indexing routes above, and must consume the same transaction quota.
        return "transaction_searches"
    if method.upper() == "POST" and "/fund-flow" in path:
        return "wallet_searches"
    if method.upper() == "GET" and (
        "/balance/" in path
        or path.endswith("/balance")
        or any(part in path for part in (
            "/transactions", "/history", "/profile", "/token-transfers",
            "/native-transfers", "/indexed-activity", "/indexed-native-transfers",
        ))
    ):
        return "wallet_searches"
    return None


async def meter_blockchain_search(
    request: Request,
    response: Response,
    user=Depends(get_current_user),
):
    """Reserve before provider work; consume on success and release on any failure/cancellation."""
    metric = metric_for_path(request.url.path, request.method)
    if metric is None:
        yield
        return
    reservation = reserve(user, metric)
    try:
        yield
    except BaseException:
        finish(reservation, False)
        raise
    else:
        finish(reservation, response.status_code is None or response.status_code < 400)
