"""Integrity checks for S13.8.02 history-warning benchmark artifacts.

These checks recompute the published sample denominators and counts. They do
not establish whether a warning is true or a wallet is illicit.
"""
from collections import Counter

from app.intel.poisoning import _identity, _key, _positive_transfer


def validate_report(report: dict, flags) -> None:
    """Reject duplicate samples or inconsistent aggregates before publishing."""
    known = set(flags)
    groups = report["groups"]
    if set(groups) != {"ordinary", "sanctioned"}:
        raise ValueError("expected ordinary and sanctioned groups")
    minimum = report["minimum_transfers"]
    if type(minimum) is not int or minimum < 1:
        raise ValueError("invalid minimum_transfers")

    used = set()
    expected_shares = {flag: {} for flag in [*sorted(known), "value_to_lookalike"]}
    for name, group in groups.items():
        def require(condition, message):
            if not condition:
                raise ValueError(f"{name}: {message}")

        details = group["details"]
        require(group["wallets"] == len(details), "wallet count mismatch")
        for field in ("wallets", "too_few_transfers", "no_answer", "rows_read", "none_flagged"):
            require(type(group[field]) is int and group[field] >= 0, f"invalid {field}")
        wallet_counts, row_counts = Counter(), Counter()
        total_rows = clean = 0
        for wallet in details:
            address, rows, counts = wallet["address"], wallet["rows"], wallet["flags"]
            require(isinstance(address, str) and bool(address) and address not in used,
                    "empty or duplicate wallet across sample groups")
            used.add(address)
            require(type(rows) is int and rows >= minimum, "invalid row count")
            require(set(counts) <= known, "unknown warning type")
            require(all(type(n) is int and 0 < n <= rows for n in counts.values()),
                    "invalid warning row count")
            payments = wallet["value_to_lookalike"]
            require(isinstance(payments, list) and len(payments) <= counts.get("lookalike_address", 0),
                    "payment count exceeds lookalike warnings")
            for payment in payments:
                require(isinstance(payment, dict) and _positive_transfer(payment), "invalid payment amount or status")
                tx, to, twins = (payment.get(k) for k in ("tx_hash", "to", "looks_like"))
                require(isinstance(tx, str) and bool(tx.strip()), "missing payment hash")
                require(isinstance(to, str) and _key(to) and isinstance(twins, list) and twins
                        and all(isinstance(a, str) and _key(a) == _key(to) and _identity(a) != _identity(to)
                                for a in twins), "invalid lookalike evidence")
            wallet_counts.update(counts.keys())
            row_counts.update(counts)
            if payments:
                wallet_counts["value_to_lookalike"] += 1
            total_rows += rows
            clean += not counts
        require(group["rows_read"] == total_rows, "rows_read mismatch")
        require(group["none_flagged"] == clean, "none_flagged mismatch")
        require(group["wallets_with"] == dict(wallet_counts), "wallets_with mismatch")
        require(group["rows_with"] == dict(row_counts), "rows_with mismatch")
        for flag in expected_shares:
            expected_shares[flag][name] = round(100 * wallet_counts[flag] / len(details), 1) if details else None
    if report["percent_of_wallets"] != expected_shares:
        raise ValueError("percent_of_wallets mismatch")
