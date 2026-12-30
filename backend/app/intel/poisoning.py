"""Flag history rows that look like address-poisoning spam (S3.6 follow-up).

Address poisoning fills a wallet's history with tiny or zero-value transfers from addresses that copy the first and
last characters of a real counterparty, hoping the owner later copies the wrong address. These rows are noise for
an investigation: they create fake "relationships" and hide real deposits.

Three signals, all labelled "possible" because they are heuristics:
- zero_value: the transfer moved nothing (amount 0).
- lookalike_address: the counterparty shares its first 4 and last 4 characters with another counterparty in the same
  page. The one that this wallet paid is treated as the real one; then the one without empty token transfers, the one
  paid more often, and the one with the earlier real transfer. The others are flagged. A tie flags none. Counting rows
  alone is not safe: an imitator can write as many as it likes, and the real address was flagged (S13.8.03).
- lookalike_token: the token symbol hides invisible characters or mixes Latin letters with look-alike letters from
  other scripts (for example a Cyrillic "Р" inside "USDT"): a fake token made to look like a real one.
- dust_token: an incoming token transfer worth less than 0.000001 of a token. Spam tokens are airdropped in such
  amounts to appear in a wallet's history; real stablecoins cannot move less than 0.000001 (6 decimals).
- unlisted_token_contract (S2.16.03): the token's symbol (for example USDT) is listed by its issuer on this network
  in the asset registry, but the transfer comes from a different contract. Only checked where the registry lists
  that symbol on that network; elsewhere nothing is said.

- advert_token: an incoming token whose name is a web address or an offer ("Visit website ... to claim rewards").

Rows are only annotated (``flags``), never removed: the analyst still sees everything. Clustering ignores flagged rows.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation

FLAGS = {"zero_value": "Zero-value transfer (common in address-poisoning spam)",
         "lookalike_address": "Counterparty imitates another counterparty's address (possible address poisoning)",
         "lookalike_token": "Token symbol uses hidden or look-alike characters (possible fake token)",
         "dust_token": "Incoming token dust below 0.000001 (common in spam-token airdrops)",
         "unlisted_token_contract": "Token uses the symbol of an issuer-listed asset on this network but comes from a "
                                    "different contract (possible impostor token)",
         "advert_token": "Incoming token whose name is a web address or an offer (common in spam airdrops)"}
ADVERT = re.compile(r"://|www\.|t\.me/|[a-z0-9] ?\. ?(com|io|org|net|xyz|app|gift|site|us|network|games|top|vip|club|live|info|claims?)\b"
                    r"|\b(claim|airdrop|visit)\b", re.I)

DUST = Decimal("0.000001")


def _fake_symbol(symbol) -> bool:
    if not isinstance(symbol, str) or symbol.isascii():
        return False
    if any(unicodedata.category(c) == "Cf" for c in symbol):  # zero-width and other invisible format characters
        return True
    letters = [c for c in symbol if c.isalpha()]
    if any(not c.isascii() and unicodedata.normalize("NFKC", c).isascii() for c in letters):  # full-width or mathematical Latin letters
        return True
    return any(c.isascii() for c in letters) and any(not c.isascii() for c in letters)


def _key(address: str) -> str | None:
    a = address[2:] if address[:2].lower() == "0x" else address
    if len(a) < 16:
        return None
    hexlike = all(c in "0123456789abcdefABCDEF" for c in a)
    a = a.lower() if hexlike else a
    return a[:4] + "…" + a[-4:]


def _identity(address: str) -> str:
    return address.lower() if re.fullmatch(r"0[xX][0-9a-fA-F]{40}", address) else address


def is_unsettled(t: dict) -> bool:
    """Reject known non-settlements while supporting providers that omit status."""
    return t.get("direction") == "failed" or str(t.get("status") or "").strip().lower() in {
        "error", "failed", "failure", "reverted", "pending", "dropped", "cancelled", "canceled", "rejected",
    }


def _positive_transfer(t: dict) -> bool:
    if is_unsettled(t) or is_noise(t):
        return False
    try:
        amount = Decimal(str(t.get("amount")))
        return amount.is_finite() and amount > 0
    except InvalidOperation:
        return False


def _is_zero(amount) -> bool:
    try:
        return amount not in (None, "") and Decimal(str(amount)) == 0
    except InvalidOperation:
        return False


def _is_dust_token(t: dict) -> bool:
    if t.get("kind") != "token" or t.get("direction") != "in":
        return False
    try:
        a = Decimal(str(t.get("amount")))
    except (InvalidOperation, ValueError):
        return False
    return a.is_finite() and 0 < a < DUST


def _listed_contracts() -> dict[tuple[str, str], set[str]]:
    """(network, SYMBOL) -> issuer-listed contract identifiers, preserving case outside EVM hex addresses."""
    global _LISTED
    if _LISTED is None:
        try:
            from app.intel.asset_registry import issuer_asset_records
            listed: dict[tuple[str, str], set[str]] = defaultdict(set)
            for row in issuer_asset_records():
                listed[(row["network"], row["symbol"].upper())].add(_identity(row["identifier"]))
            _LISTED = dict(listed)
        except Exception:  # a registry problem must never break history; the check is simply skipped
            return {}
    return _LISTED


_LISTED: dict | None = None


def _unlisted_contract(t: dict) -> bool:
    if t.get("kind") != "token" or not isinstance(t.get("asset"), str) or not t.get("contract"):
        return False
    listed = _listed_contracts().get((t.get("network"), t["asset"].strip().upper()))
    return bool(listed) and _identity(str(t["contract"])) not in listed


def annotate(address: str, items: list[dict]) -> int:
    """Add ``flags`` to suspicious rows in place; return how many rows were flagged."""
    own = _identity(address or "")
    seen: dict[str, dict] = defaultdict(lambda: {"paid": 0, "bait": False, "first": "~", "rows": 0})
    for t in items:
        cp = t.get("to_address") if t.get("direction") == "out" else t.get("from_address")
        if not isinstance(cp, str) or _identity(cp) == own:
            continue
        s, zero = seen[_identity(cp)], _is_zero(t.get("amount"))
        if is_unsettled(t):
            continue
        s["rows"] += 1
        if zero:
            s["bait"] |= t.get("kind") != "native"  # a coin transfer of nothing is an ordinary contract call
        elif _positive_transfer(t) and not (_fake_symbol(t.get("asset")) or _is_dust_token(t)):
            s["paid"] += t.get("direction") == "out"
            s["first"] = min(s["first"], str(t.get("timestamp") or "~"))
    groups: dict[str, list[str]] = defaultdict(list)
    for cp in seen:
        k = _key(cp)
        if k:
            groups[k].append(cp)

    def rank(cp):
        s = seen[cp]
        return (not s["paid"], s["bait"], -s["paid"], s["first"], -s["rows"])
    fakes = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        ranked = sorted(members, key=rank)
        if rank(ranked[0]) == rank(ranked[1]):
            continue
        fakes.update(ranked[1:])
    flagged = 0
    for t in items:
        cp = t.get("to_address") if t.get("direction") == "out" else t.get("from_address")
        flags = []
        if _is_zero(t.get("amount")):
            flags.append("zero_value")
        if isinstance(cp, str) and _identity(cp) in fakes:
            flags.append("lookalike_address")
        if _fake_symbol(t.get("asset")):
            flags.append("lookalike_token")
        if _is_dust_token(t) and "zero_value" not in flags:
            flags.append("dust_token")
        if _unlisted_contract(t):
            flags.append("unlisted_token_contract")
        if t.get("kind") == "token" and t.get("direction") == "in" and ADVERT.search(str(t.get("asset") or "")):
            flags.append("advert_token")
        if flags:
            t["flags"] = flags
            flagged += 1
    return flagged


def is_flagged(item: dict) -> bool:
    return bool(item.get("flags"))


# Flags of rows in which nothing of value moved. A look-alike address alone is not one of them: when real money went to it, that payment is
# the theft itself. Neither is an unlisted contract: bridged versions of a stablecoin often use the same symbol.
NOISE_FLAGS = frozenset({"zero_value", "lookalike_token", "dust_token", "advert_token"})


def is_noise(item: dict) -> bool:
    """True for a row that strangers wrote into the history without moving value: left out of sums, traces and the canvas."""
    return bool(NOISE_FLAGS.intersection(item.get("flags") or ()))
