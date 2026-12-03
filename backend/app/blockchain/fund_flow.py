from collections import defaultdict, deque
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.blockchain.models import TransactionDetails


class FundFlowTraceRequest(BaseModel):
    seed_tx_hash: str = Field(min_length=1, max_length=128)
    transactions: list[TransactionDetails] = Field(min_length=1, max_length=5000)
    direction: Literal["forward", "backward"] = "forward"
    output_index: Optional[int] = Field(default=None, ge=0)
    max_hops: int = Field(default=3, ge=1, le=10)
    max_nodes: int = Field(default=100, ge=2, le=500)


class FundFlowNode(BaseModel):
    tx_hash: str
    network: str
    block_height: Optional[int] = None
    timestamp: Optional[str] = None
    status: str
    hop: int


class FundFlowEdge(BaseModel):
    from_tx_hash: str
    to_tx_hash: str
    output_index: int
    amount: Optional[Decimal] = None
    asset: str = "BTC"


class FundFlowTraceResult(BaseModel):
    seed_tx_hash: str
    direction: Literal["forward", "backward"]
    nodes: list[FundFlowNode]
    edges: list[FundFlowEdge]
    max_hops: int
    truncated: bool
    unresolved_spends: int


def trace_utxo_fund_flow(request: FundFlowTraceRequest) -> FundFlowTraceResult:
    """Trace exact Bitcoin outpoint spends in either direction.

    Only supplied transaction input references (previous txid and vout) are
    followed. No address clustering, common-input ownership, or heuristics
    are applied.
    """
    transactions: dict[str, TransactionDetails] = {}
    for tx in request.transactions:
        key = tx.tx_hash.lower()
        if key in transactions:
            raise ValueError(f"Duplicate transaction hash supplied: {key}")
        transactions[key] = tx

    seed = request.seed_tx_hash.lower()
    if seed not in transactions:
        raise ValueError("Seed transaction is not present in supplied transactions")
    if request.direction == "backward" and request.output_index is not None:
        raise ValueError("Seed output index can only be used for forward tracing")

    seed_tx = transactions[seed]
    if request.output_index is not None and not any(
        output.output_index == request.output_index for output in seed_tx.outputs
    ):
        raise ValueError("Seed output index is not present in seed transaction")

    outputs_by_outpoint = {
        (tx_hash, output.output_index): output
        for tx_hash, tx in transactions.items()
        for output in tx.outputs
        if output.output_index is not None
    }
    spenders: dict[tuple[str, int], list[tuple[str, Decimal | None]]] = defaultdict(list)
    unresolved_spends = 0
    for tx_hash, tx in transactions.items():
        for item in tx.inputs:
            if item.prev_tx_hash is None or item.output_index is None:
                unresolved_spends += 1
                continue
            outpoint = (item.prev_tx_hash.lower(), item.output_index)
            if outpoint not in outputs_by_outpoint:
                unresolved_spends += 1
            spenders[outpoint].append((tx_hash, item.amount))

    nodes_by_hash: dict[str, FundFlowNode] = {
        seed: FundFlowNode(
            tx_hash=seed,
            network=seed_tx.network,
            block_height=seed_tx.block_height,
            timestamp=seed_tx.timestamp.isoformat() if seed_tx.timestamp else None,
            status=seed_tx.status,
            hop=0,
        )
    }
    edges: dict[tuple[str, str, int], FundFlowEdge] = {}
    queue = deque([(seed, 0)])
    expanded: set[str] = set()
    truncated = False

    while queue:
        current_hash, current_hop = queue.popleft()
        if current_hash in expanded:
            continue
        expanded.add(current_hash)
        if current_hop >= request.max_hops:
            continue

        current_tx = transactions[current_hash]
        if request.direction == "forward":
            outputs = current_tx.outputs
            if request.output_index is not None and current_hash == seed:
                outputs = [
                    output for output in outputs
                    if output.output_index == request.output_index
                ]

            for output in outputs:
                if output.output_index is None:
                    continue
                outpoint = (current_hash, output.output_index)
                for child_hash, input_amount in spenders.get(outpoint, []):
                    if child_hash not in nodes_by_hash and len(nodes_by_hash) >= request.max_nodes:
                        truncated = True
                        continue
                    edge_key = (current_hash, child_hash, output.output_index)
                    if edge_key not in edges:
                        edges[edge_key] = FundFlowEdge(
                            from_tx_hash=current_hash,
                            to_tx_hash=child_hash,
                            output_index=output.output_index,
                            amount=output.amount if output.amount is not None else input_amount,
                            asset=output.asset or "BTC",
                        )
                    if child_hash in nodes_by_hash:
                        continue
                    child = transactions[child_hash]
                    next_hop = current_hop + 1
                    nodes_by_hash[child_hash] = FundFlowNode(
                        tx_hash=child_hash,
                        network=child.network,
                        block_height=child.block_height,
                        timestamp=child.timestamp.isoformat() if child.timestamp else None,
                        status=child.status,
                        hop=next_hop,
                    )
                    queue.append((child_hash, next_hop))
        else:
            for item in current_tx.inputs:
                if item.prev_tx_hash is None or item.output_index is None:
                    continue
                parent_hash = item.prev_tx_hash.lower()
                previous_output = outputs_by_outpoint.get((parent_hash, item.output_index))
                if previous_output is None or parent_hash not in transactions:
                    continue
                if parent_hash not in nodes_by_hash and len(nodes_by_hash) >= request.max_nodes:
                    truncated = True
                    continue
                edge_key = (parent_hash, current_hash, item.output_index)
                if edge_key not in edges:
                    edges[edge_key] = FundFlowEdge(
                        from_tx_hash=parent_hash,
                        to_tx_hash=current_hash,
                        output_index=item.output_index,
                        amount=previous_output.amount if previous_output.amount is not None else item.amount,
                        asset=previous_output.asset or item.asset or "BTC",
                    )
                if parent_hash in nodes_by_hash:
                    continue
                parent = transactions[parent_hash]
                next_hop = current_hop + 1
                nodes_by_hash[parent_hash] = FundFlowNode(
                    tx_hash=parent_hash,
                    network=parent.network,
                    block_height=parent.block_height,
                    timestamp=parent.timestamp.isoformat() if parent.timestamp else None,
                    status=parent.status,
                    hop=next_hop,
                )
                queue.append((parent_hash, next_hop))

    return FundFlowTraceResult(
        seed_tx_hash=seed,
        direction=request.direction,
        nodes=list(nodes_by_hash.values()),
        edges=list(edges.values()),
        max_hops=request.max_hops,
        truncated=truncated,
        unresolved_spends=unresolved_spends,
    )
