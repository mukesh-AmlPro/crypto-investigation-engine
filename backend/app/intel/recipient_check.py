"""Recipient address-poisoning safety check before sending (roadmap S7.20.02).

Given the sender's wallet and the address they are about to send to, AMLPro reads the sender's recent history and
warns when the recipient:
- looks like a different address the sender really used (same first and last 4 characters): the classic poisoning trap;
- reached the sender's history only through zero-value or dust transfers (how poisoners plant their address);
- has never been paid before (not a warning by itself, but worth a second check);
- matches a sanctions list or a high-risk label.
"No known risk" never means safe. AMLPro does not sign, send or block anything.
"""
import re
from decimal import Decimal, InvalidOperation

from app.intel.poisoning import _is_zero, _key, is_noise


def _identity(address) -> str:
    # Preserve case for Base58 addresses (including TRON and Solana).
    value = str(address or "").strip()
    return value.lower() if re.fullmatch(r"0[xX][0-9a-fA-F]{40}", value) else value


def _past_payment(row: dict) -> bool:
    if row.get("direction") != "out" or is_noise(row):
        return False
    if str(row.get("status") or "").strip().lower() in {"error", "rejected", "failed", "failure", "reverted", "pending", "dropped", "cancelled", "canceled"}:
        return False
    try:
        amount = Decimal(str(row.get("amount")))
        return amount.is_finite() and amount > 0
    except InvalidOperation:
        return False


def assess(profile: dict, recipient: str, recipient_labels: list[dict], recipient_sanctions: str | None) -> dict:
    sender = str(profile.get("address") or "")
    items = profile.get("transfers") or []
    rkey, r = _key(recipient), _identity(recipient)
    paid = {_identity(t.get("to_address")) for t in items if _past_payment(t)}
    warnings, notes = [], []
    lookalikes = sorted({a for a in paid if a != r and rkey and _key(a) == rkey})
    if lookalikes:
        warnings.append({"code": "lookalike_of_past_recipient", "severity": "high",
                         "text": "This address shares its first and last 4 characters with an address you paid before but is a "
                                 "different address. Address-poisoning scams rely on exactly this.", "resembles": lookalikes[:3]})
    seen_in = [t for t in items if t.get("direction") == "in" and _identity(t.get("from_address")) == r]
    if r not in paid and seen_in and all(_is_zero(t.get("amount")) or "dust_token" in (t.get("flags") or []) for t in seen_in):
        warnings.append({"code": "only_zero_or_dust_contact", "severity": "high",
                         "text": "This address appears in your history only through zero-value or dust transfers sent to you, "
                                 "the way poisoned addresses are planted. Copy the address from a trusted source instead."})
    if r not in paid:
        notes.append("AMLPro found no prior positive payment to this address in the history it read. Check it character by character with the recipient.")
    if recipient_sanctions in ("Confirmed sanctions address match", "Potential match"):
        warnings.append({"code": "sanctions", "severity": "critical", "text": f"Sanctions screening: {recipient_sanctions}."})
    risky = sorted({str(l.get("category")) for l in recipient_labels if str(l.get("category")) in
                    ("ransomware", "darknet", "mixer", "scam", "hack")})
    if risky:
        warnings.append({"code": "high_risk_label", "severity": "high", "text": "Labelled: " + ", ".join(risky) + "."})
    return {"sender": sender, "recipient": recipient, "verdict": "warning" if warnings else "no known risk",
            "warnings": warnings, "notes": notes, "history_checked": len(items),
            "note": "No known risk does not mean safe. AMLPro only reads public data; it does not sign, send or block transfers."}


def token_safety(network: str, transfers: list[dict]) -> dict:
    """S7.20.01: token impersonation in one transaction. A token whose symbol mixes look-alike letters from other
    scripts or hides invisible characters, or that uses the symbol of an issuer-listed asset (for example USDT) from a
    contract the issuer does not list, is flagged. The check never says a token is genuine; it only reports conflicts."""
    from app.intel.poisoning import _fake_symbol, _listed_contracts, _unlisted_contract
    found, checked = [], 0
    for t in transfers:
        if t.get("kind") != "token" and not t.get("contract"):
            continue
        checked += 1
        row = {**t, "network": network, "kind": "token"}
        sym = t.get("asset")
        if _fake_symbol(sym):
            found.append({"code": "lookalike_symbol", "asset": sym, "contract": t.get("contract"),
                          "text": "The token symbol mixes look-alike letters from other alphabets or hides invisible characters."})
        elif _unlisted_contract(row):
            listed = sorted(_listed_contracts().get((network, str(sym).strip().upper()), set()))
            found.append({"code": "unlisted_contract_for_known_symbol", "asset": sym, "contract": t.get("contract"),
                          "issuer_listed": listed[:3],
                          "text": f"This token calls itself {sym}, but its contract is not one the issuer lists for this network."})
    return {"token_transfers_checked": checked, "warnings": found,
            "note": "No warning does not mean a token is genuine; compare the contract with the issuer's own list."}
