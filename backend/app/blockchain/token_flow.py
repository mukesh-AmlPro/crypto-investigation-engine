from collections import defaultdict, deque
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.blockchain.models import TransactionDetails


class TokenFlowTraceRequest(BaseModel):
    network: Literal["ethereum", "tron"]
    seed_address: str = Field(min_length=1, max_length=128)
    transactions: list[TransactionDetails] = Field(min_length=1, max_length=5000)
    direction: Literal["forward", "backward"] = "forward"
    contract_address: Optional[str] = Field(default=None, max_length=128)
    max_hops: int = Field(default=3, ge=1, le=10)
    max_nodes: int = Field(default=100, ge=2, le=500)


class TokenFlowNode(BaseModel):
    network: str
    address: str
    hop: int


class TokenFlowEdge(BaseModel):
    network: str
    tx_hash: str
    timestamp: Optional[datetime] = None
    from_address: str
    to_address: str
    contract_address: str
    raw_amount: str
    decimals: Optional[int] = None
    amount: Optional[Decimal] = None
    symbol: Optional[str] = None
    event_index: Optional[int] = None


class TokenFlowTraceResult(BaseModel):
    network: str
    seed_address: str
    direction: Literal["forward", "backward"]
    nodes: list[TokenFlowNode]
    edges: list[TokenFlowEdge]
    max_hops: int
    truncated: bool


def _normalize_address(network: str, address: str) -> str:
    return address.lower() if network == "ethereum" else address


def trace_token_fund_flow(request: TokenFlowTraceRequest) -> TokenFlowTraceResult:
    """Trace supplied ERC-20/TRC-20 transfer records by exact token transfer endpoints.

    This graph follows explicit transfer events/calls only. It does not infer
    common ownership, native-asset flows, or real-world identity.
    """
    network = request.network
    seed_key = _normalize_address(network, request.seed_address)
    contract_filter = (
        _normalize_address(network, request.contract_address)
        if request.contract_address else None
    )

    outgoing: dict[str, list[tuple[str, datetime | None, object]]] = defaultdict(list)
    incoming: dict[str, list[tuple[str, datetime | None, object]]] = defaultdict(list)
    address_labels: dict[str, str] = {}

    for tx in request.transactions:
        if tx.network.lower() != network:
            continue
        for transfer in tx.token_transfers:
            if not transfer.from_address or not transfer.to_address:
                continue
            contract_key = _normalize_address(network, transfer.contract_address)
            if contract_filter and contract_key != contract_filter:
                continue
            from_key = _normalize_address(network, transfer.from_address)
            to_key = _normalize_address(network, transfer.to_address)
            address_labels.setdefault(from_key, transfer.from_address)
            address_labels.setdefault(to_key, transfer.to_address)
            record = (tx.tx_hash, tx.timestamp, transfer)
            outgoing[from_key].append(record)
            incoming[to_key].append(record)

    if seed_key not in address_labels:
        raise ValueError("Seed address is not present in supplied token transfers")

    nodes: dict[str, TokenFlowNode] = {
        seed_key: TokenFlowNode(
            network=network,
            address=address_labels[seed_key],
            hop=0,
        )
    }
    edges: dict[tuple[str, int | None, str, str, str], TokenFlowEdge] = {}
    queue = deque([(seed_key, 0)])
    expanded: set[str] = set()
    truncated = False

    while queue:
        current, hop = queue.popleft()
        if current in expanded:
            continue
        expanded.add(current)
        if hop >= request.max_hops:
            continue

        records = outgoing.get(current, []) if request.direction == "forward" else incoming.get(current, [])
        for tx_hash, timestamp, transfer in records:
            from_key = _normalize_address(network, transfer.from_address)
            to_key = _normalize_address(network, transfer.to_address)
            next_key = to_key if request.direction == "forward" else from_key

            if next_key not in nodes and len(nodes) >= request.max_nodes:
                truncated = True
                continue

            edge_key = (
                tx_hash,
                transfer.event_index,
                from_key,
                to_key,
                _normalize_address(network, transfer.contract_address),
            )
            if edge_key not in edges:
                edges[edge_key] = TokenFlowEdge(
                    network=network,
                    tx_hash=tx_hash,
                    timestamp=timestamp,
                    from_address=transfer.from_address,
                    to_address=transfer.to_address,
                    contract_address=transfer.contract_address,
                    raw_amount=transfer.raw_amount,
                    decimals=transfer.decimals,
                    amount=transfer.amount,
                    symbol=transfer.symbol,
                    event_index=transfer.event_index,
                )

            if next_key in nodes:
                continue
            nodes[next_key] = TokenFlowNode(
                network=network,
                address=address_labels[next_key],
                hop=hop + 1,
            )
            queue.append((next_key, hop + 1))

    return TokenFlowTraceResult(
        network=network,
        seed_address=request.seed_address,
        direction=request.direction,
        nodes=list(nodes.values()),
        edges=list(edges.values()),
        max_hops=request.max_hops,
        truncated=truncated,
    )
