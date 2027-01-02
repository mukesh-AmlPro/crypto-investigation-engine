"""Find a transaction from partial details, and compare two transactions (roadmap S4.10, S4.10.02).

Victims and investigators often remember only part of a transaction: the last characters of a hash, roughly how much,
which token, around what date, part of the other address or the fee. fingerprint() searches the wallet history that
AMLPro read and ranks the matches by how many of the given details agree. compare() lines up two transactions field
by field. Both only report what the public data says; a match is a candidate to confirm, not an identification.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


def _dec(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def fingerprint(items: list[dict], *, hash_part: str = "", counterparty_part: str = "", asset: str = "", amount: str = "",
                tolerance_pct: float = 1.0, fee: str = "", date_from: str = "", date_to: str = "", direction: str = "",
                limit: int = 25) -> dict:
    hp, cp, ast = hash_part.strip().lower(), counterparty_part.strip().lower(), asset.strip().upper()
    want, want_fee = _dec(amount) if amount else None, _dec(fee) if fee else None
    lo, hi = _ts(date_from) if date_from else None, _ts(date_to) if date_to else None
    given = [k for k, v in (("hash", hp), ("counterparty", cp), ("asset", ast), ("amount", want), ("fee", want_fee),
                            ("date", lo or hi), ("direction", direction)) if v]
    if not given:
        raise ValueError("Give at least one detail to search by")
    results = []
    for t in items:
        agree, miss = [], []
        h = str(t.get("tx_hash") or "").lower()
        if hp:
            (agree if hp in h else miss).append("hash")
        if cp:
            other = str((t.get("to_address") if t.get("direction") == "out" else t.get("from_address")) or "").lower()
            (agree if cp in other else miss).append("counterparty")
        if ast:
            (agree if str(t.get("asset") or "").upper() == ast else miss).append("asset")
        if want is not None:
            got = _dec(t.get("amount"))
            ok = got is not None and abs(got - want) <= abs(want) * Decimal(str(tolerance_pct)) / 100
            (agree if ok else miss).append("amount")
        if want_fee is not None:
            got = _dec(t.get("fee"))
            (agree if got is not None and abs(got - want_fee) <= abs(want_fee) * Decimal("0.01") else miss).append("fee")
        if lo or hi:
            ts = _ts(t.get("timestamp"))
            (agree if ts and (not lo or ts >= lo) and (not hi or ts <= hi) else miss).append("date")
        if direction:
            (agree if t.get("direction") == direction else miss).append("direction")
        if agree:
            results.append({"tx_hash": t.get("tx_hash"), "timestamp": t.get("timestamp"), "direction": t.get("direction"),
                            "asset": t.get("asset"), "amount": t.get("amount"), "fee": t.get("fee"),
                            "counterparty": t.get("to_address") if t.get("direction") == "out" else t.get("from_address"),
                            "matched": agree, "not_matched": miss, "score": f"{len(agree)}/{len(given)}"})
    results.sort(key=lambda r: (-len(r["matched"]), str(r["timestamp"] or "")), reverse=False)
    return {"searched": len(items), "details_given": given, "matches": results[:limit], "exact": sum(1 for r in results if not r["not_matched"]),
            "note": "Searched only the history AMLPro read. A match is a candidate to confirm on the transaction page, not an identification."}


FIELDS = ("network", "hash", "status", "timestamp", "block", "from", "to", "fee", "fee_asset")


def compare(a: dict, b: dict) -> dict:
    # Adapters return the hash as tx_hash; a field neither side returned is unknown, not "the same" (seen on production 2027-01-01).
    def value(tx, f):
        return tx.get(f) if f != "hash" else tx.get("hash") or tx.get("tx_hash")
    rows = [{"field": f, "a": value(a, f), "b": value(b, f),
             "same": None if value(a, f) is None and value(b, f) is None else value(a, f) == value(b, f)} for f in FIELDS]
    def parties(tx):  # the sender and called address of the transaction take part too, not only the token and coin movements
        found = {p for t in tx.get("transfers") or [] for p in (t.get("from_address"), t.get("to_address")) if p}
        return {str(p).lower() for p in found | {tx.get("from"), tx.get("to")} if p}
    def moves(tx):
        return sorted(f"{t.get('amount')} {t.get('asset')}" for t in tx.get("transfers") or [])
    ta, tb = _ts(a.get("timestamp")), _ts(b.get("timestamp"))
    return {"fields": rows, "shared_addresses": sorted(parties(a) & parties(b)),
            "transfers_a": moves(a), "transfers_b": moves(b),
            "seconds_apart": abs(int((tb - ta).total_seconds())) if ta and tb else None,
            "note": "Shared addresses or similar amounts do not by themselves show the same person or a link between the transactions."}
