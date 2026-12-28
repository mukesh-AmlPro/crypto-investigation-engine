"""Evidence-led account-model clustering for EVM wallets.

A shared externally owned account that sends native-asset transfers to two
wallets is a weak relationship signal, not proof of common ownership or control.
"""
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from app.chains.base import now_iso
from app.intel.burn_addresses import EVM_BURN

MAX_FUNDERS = 5
MAX_CANDIDATES = 100
MAX_EVIDENCE_PER_CANDIDATE = 10


CONFIRMED_STATUSES = ("success", "confirmed")  # EVM adapters report "success"; failed transfers moved nothing


def _confirmed(item: dict) -> bool:
    return isinstance(item, dict) and item.get("status") in CONFIRMED_STATUSES and not item.get("flags")


def confirmed_payment(item: dict) -> bool:
    """A successful call alone does not establish that any funds moved."""
    if not _confirmed(item):
        return False
    try:
        amount = Decimal(str(item.get("amount")))
    except InvalidOperation:
        return False
    return amount.is_finite() and amount > 0


def native_payment(item: dict, symbol: str) -> bool:
    return (
        confirmed_payment(item) and not item.get("contract")
        and item.get("asset") == symbol
        and item.get("kind") in (None, "native")
    )


def build_evm_account_cluster(
    network: str,
    address: str,
    symbol: str,
    seed_page: dict,
    funder_pages: dict[str, dict],
    *,
    truncated_funders: bool = False,
    errors: list[dict] | None = None,
) -> dict:
    """Link seed to other recipients of its confirmed native-asset EOA funders."""
    seed_key = address.lower()
    funding_by_funder: dict[str, dict[str, dict]] = defaultdict(dict)
    for item in seed_page.get("items", []):
        if not isinstance(item, dict) or not native_payment(item, symbol):
            continue
        if str(item.get("to_address") or "").lower() != seed_key:
            continue
        funder = str(item.get("from_address") or "").lower()
        tx_hash = str(item.get("tx_hash") or "").strip().lower()
        if not funder or funder in (seed_key, "0x" + "0" * 40) or not tx_hash:
            continue
        funding_by_funder[funder][tx_hash] = {
            "tx_hash": tx_hash,
            "timestamp": item.get("timestamp"),
            "block": item.get("block"),
            "source": item.get("source") or seed_page.get("source"),
            "source_url": item.get("source_url") or seed_page.get("source_url"),
        }

    evidence: dict[str, dict[str, dict]] = defaultdict(dict)
    for raw_funder, details in funder_pages.items():
        funder = raw_funder.lower()
        seed_funding = funding_by_funder.get(funder, {})
        if not seed_funding:
            continue
        page = details.get("page") or {}
        for item in page.get("items", []):
            if not isinstance(item, dict) or not native_payment(item, symbol):
                continue
            if str(item.get("from_address") or "").lower() != funder:
                continue
            peer = str(item.get("to_address") or "").lower()
            tx_hash = str(item.get("tx_hash") or "").strip().lower()
            if not peer or peer in (seed_key, funder, "0x" + "0" * 40) or not tx_hash:
                continue
            # Exclude records that merely repeat the seed's funding transfer.
            if tx_hash in seed_funding:
                continue
            for seed_tx, seed_row in seed_funding.items():
                evidence[peer][funder + ":" + seed_tx + ":" + tx_hash] = {
                    "funder": funder,
                    "seed_funding_tx_hash": seed_tx,
                    "peer_funding_tx_hash": tx_hash,
                    "seed_funding_timestamp": seed_row.get("timestamp"),
                    "peer_funding_timestamp": item.get("timestamp"),
                    "seed_funding_block": seed_row.get("block"),
                    "peer_funding_block": item.get("block"),
                    "source": item.get("source") or page.get("source") or seed_row.get("source"),
                    "source_url": item.get("source_url") or page.get("source_url") or seed_row.get("source_url"),
                }

    candidates = []
    for peer, rows_by_key in evidence.items():
        rows = list(rows_by_key.values())
        rows.sort(key=lambda row: (row.get("peer_funding_timestamp") or "", row["peer_funding_tx_hash"]), reverse=True)
        candidates.append({
            "address": peer,
            "relationship": "COMMON_EOA_NATIVE_FUNDER",
            "classification": "HEURISTIC",
            "confidence": "low",
            "shared_funder_count": len({row["funder"] for row in rows}),
            "evidence_count": len(rows),
            "evidence": rows[:MAX_EVIDENCE_PER_CANDIDATE],
            "evidence_truncated": len(rows) > MAX_EVIDENCE_PER_CANDIDATE,
            "warning": "A shared funder can be an exchange, faucet, service, or relay; this does not prove common ownership or control.",
        })
    candidates.sort(key=lambda row: (-row["shared_funder_count"], -row["evidence_count"], row["address"]))
    total = len(candidates)
    candidates = candidates[:MAX_CANDIDATES]

    coverage = {
        "seed_history": {
            "source": seed_page.get("source"),
            "source_url": seed_page.get("source_url"),
            "retrieved_at": seed_page.get("retrieved_at"),
            "complete_history": seed_page.get("complete_history"),
            "next_cursor": seed_page.get("next_cursor"),
            "returned_transfers": len(seed_page.get("items", [])),
        },
        "funder_histories": [
            {
                "address": funder.lower(),
                "source": (details.get("page") or {}).get("source"),
                "source_url": (details.get("page") or {}).get("source_url"),
                "retrieved_at": (details.get("page") or {}).get("retrieved_at"),
                "complete_history": (details.get("page") or {}).get("complete_history"),
                "next_cursor": (details.get("page") or {}).get("next_cursor"),
                "returned_transfers": len((details.get("page") or {}).get("items", [])),
            }
            for funder, details in funder_pages.items()
        ],
    }
    errors = errors or []
    partial = bool(
        errors or truncated_funders
        or seed_page.get("complete_history") is not True
        or seed_page.get("next_cursor")
        or any(
            (details.get("page") or {}).get("complete_history") is not True
            or (details.get("page") or {}).get("next_cursor")
            for details in funder_pages.values()
        )
    )
    return {
        "network": network,
        "address": address,
        "generated_at": now_iso(),
        "method": "BOUNDED_EVM_COMMON_EOA_NATIVE_FUNDER_HEURISTIC",
        "classification": "HEURISTIC",
        "confidence": "low",
        "candidate_count": total,
        "candidates_truncated": total > MAX_CANDIDATES,
        "candidate_limit": MAX_CANDIDATES,
        "funder_limit": MAX_FUNDERS,
        "funders_checked": len(funder_pages),
        "funders_truncated": truncated_funders,
        "coverage_status": "PARTIAL" if partial else "COMPLETE",
        "coverage": coverage,
        "errors": errors,
        "candidates": candidates,
        "limitations": [
            "A link means only that the same externally owned account sent confirmed native-asset transfers to both addresses.",
            "Exchanges, faucets, relays, services, shared treasuries, and other distributors can create false links; this is not proof of common ownership or control.",
            "Only the fetched history page is examined for the seed and each funder; cursors are reported but not automatically exhausted.",
            "The analysis is limited to EVM native-asset transfers. Token transfers and contract funders are excluded.",
            "The method checks at most five candidate funders and returns at most one hundred candidate addresses.",
        ],
    }


# ---------------------------------------------------------------------------------------------------------------
# Shared exchange deposit address (roadmap S3.6). Exchanges give each customer account its own deposit address and
# sweep it to a hot wallet. If the seed and another wallet both paid into the same such address, they likely belong
# to the same exchange customer. Stronger than a shared funder, still a lead and not proof.
MAX_DEPOSITS = 5
DEPOSIT_SHARE = 0.8   # at least this share of the address's outgoing transfers go to one exchange-labelled wallet
SERVICE_CATEGORIES = {"exchange", "bridge", "defi", "custodian"}
HOT_WALLET_COUNTERPARTIES = 15  # distinct counterparties within one recent page: a withdrawal (hot) wallet, not a person
HOT_WALLET_PAGE = 25


def service_wallet_reason(labels: list, page: dict | None, address: str = "") -> str | None:
    """Why a sender into a deposit address is a service wallet (another exchange's withdrawals), not the account owner.

    Production check 2026-12-12: users withdrawing from Coinbase and Binance into a Bitfinex deposit address made those
    exchanges' hot wallets look like the depositor's own wallets."""
    for l in labels or []:
        if l.get("category") in SERVICE_CATEGORIES:
            return f"labelled {l.get('category')}: {l.get('label')}"
    if page:
        own = address.lower()
        rows = [i for i in page.get("items", []) if confirmed_payment(i)]  # Only settled, unflagged interactions count.
        cps = {str(p or "").lower() for i in rows for p in (i.get("from_address"), i.get("to_address"))}
        cps -= {"", own, *EVM_BURN}
        if len(cps) >= HOT_WALLET_COUNTERPARTIES:
            return f"{len(cps)} different counterparties in its latest {len(rows)} transfers (a withdrawal wallet)"
    return None
DEPOSIT_MIN_SWEEPS = 2


def deposit_profile(address: str, page: dict, exchange_labels: dict[str, list]) -> dict | None:
    """Return {"sweeps_to", "label", "share", "sweeps"} when the address behaves like an exchange deposit address."""
    key = address.lower()
    outs = [i for i in page.get("items", []) if confirmed_payment(i) and str(i.get("from_address") or "").lower() == key
            and i.get("to_address")]
    # A page can repeat a transaction or include multiple logs from a batch.
    # Only distinct transactions with one destination can evidence a sweep.
    destinations = defaultdict(set)
    for i in outs:
        tx = str(i.get("tx_hash") or "").strip().lower()
        if not tx:
            return None  # cannot verify independence or the denominator
        destinations[tx].add(str(i["to_address"]).lower())
    counts: dict[str, int] = defaultdict(int)
    for targets in destinations.values():
        if len(targets) == 1:
            counts[next(iter(targets))] += 1
    if not counts:
        return None
    target, n = max(counts.items(), key=lambda kv: kv[1])
    labels = exchange_labels.get(target) or []
    if n < DEPOSIT_MIN_SWEEPS or n / len(destinations) < DEPOSIT_SHARE or not labels:
        return None
    return {"sweeps_to": target, "label": labels[0].get("label") or "exchange", "share": round(n / len(destinations), 2), "sweeps": n}


def deposit_candidates(address: str, seed_page: dict, deposit_pages: dict[str, dict]) -> list[dict]:
    """deposit_pages: deposit address -> {"page": history page, "profile": deposit_profile(...)} (only qualifying ones)."""
    seed_key = address.lower()
    seed_pays = defaultdict(list)
    for i in seed_page.get("items", []):
        if confirmed_payment(i) and str(i.get("from_address") or "").lower() == seed_key and i.get("to_address") and str(i.get("tx_hash") or "").strip():
            seed_pays[str(i["to_address"]).lower()].append(i)
    evidence: dict[str, list] = defaultdict(list)
    for dep, details in deposit_pages.items():
        if not seed_pays.get(dep):
            continue
        seen_payments = set()
        prof, page = details["profile"], details.get("page") or {}
        for i in page.get("items", []):
            if not confirmed_payment(i):
                continue
            peer = str(i.get("from_address") or "").lower()
            if (str(i.get("to_address") or "").lower() != dep or not i.get("tx_hash")
                    or peer in ("", seed_key, dep, prof["sweeps_to"], "0x" + "0" * 40)):
                continue
            payment = (peer, str(i["tx_hash"]).strip().lower())
            if not payment[1] or payment in seen_payments:
                continue
            seed_row = next((s for s in seed_pays[dep] if str(s["tx_hash"]).strip().lower() != payment[1]), None)
            if not seed_row:
                continue
            seen_payments.add(payment)
            evidence[peer].append({"deposit_address": dep, "exchange_wallet": prof["sweeps_to"], "exchange_label": prof["label"],
                                   "sweep_share": prof["share"], "seed_deposit_tx_hash": seed_row.get("tx_hash"),
                                   "peer_deposit_tx_hash": i["tx_hash"], "peer_deposit_timestamp": i.get("timestamp"),
                                   "source": i.get("source") or page.get("source")})
    out = []
    for peer, rows in evidence.items():
        rows.sort(key=lambda r: (r.get("peer_deposit_timestamp") or "", r["peer_deposit_tx_hash"]), reverse=True)
        out.append({"address": peer, "relationship": "SHARED_EXCHANGE_DEPOSIT_ADDRESS", "classification": "HEURISTIC",
                    "confidence": "medium", "shared_deposit_count": len({r["deposit_address"] for r in rows}),
                    "evidence_count": len(rows), "evidence": rows[:MAX_EVIDENCE_PER_CANDIDATE],
                    "evidence_truncated": len(rows) > MAX_EVIDENCE_PER_CANDIDATE,
                    "warning": "Paying into the same exchange deposit address suggests the same exchange account; "
                               "the address may also be reused or misidentified. Confirm with the exchange before acting."})
    out.sort(key=lambda r: (-r["shared_deposit_count"], -r["evidence_count"], r["address"]))
    return out
