"""Recipient address-poisoning safety check before sending (roadmap S7.20.02).

Given the sender's wallet and the address they are about to send to, AMLPro reads the sender's recent history and
warns when the recipient:
- looks like a different address the sender really used (same first and last 4 characters): the classic poisoning trap;
- reached the sender's history only through zero-value or dust transfers (how poisoners plant their address);
- has never been paid before (not a warning by itself, but worth a second check);
- matches a sanctions list or a high-risk label.
"No known risk" never means safe. AMLPro does not sign, send or block anything.
"""
from app.intel.poisoning import _is_zero, _key


def assess(profile: dict, recipient: str, recipient_labels: list[dict], recipient_sanctions: str | None) -> dict:
    sender = str(profile.get("address") or "")
    items = profile.get("transfers") or []
    rkey, r = _key(recipient), recipient.lower()
    paid = {str(t.get("to_address") or "").lower() for t in items if t.get("direction") == "out"}
    warnings, notes = [], []
    lookalikes = sorted({a for a in paid if a != r and rkey and _key(a) == rkey})
    if lookalikes:
        warnings.append({"code": "lookalike_of_past_recipient", "severity": "high",
                         "text": "This address shares its first and last 4 characters with an address you paid before but is a "
                                 "different address. Address-poisoning scams rely on exactly this.", "resembles": lookalikes[:3]})
    seen_in = [t for t in items if t.get("direction") == "in" and str(t.get("from_address") or "").lower() == r]
    if seen_in and all(_is_zero(t.get("amount")) or "dust_token" in (t.get("flags") or []) for t in seen_in):
        warnings.append({"code": "only_zero_or_dust_contact", "severity": "high",
                         "text": "This address appears in your history only through zero-value or dust transfers sent to you, "
                                 "the way poisoned addresses are planted. Copy the address from a trusted source instead."})
    if r not in paid:
        notes.append("You have not paid this address in the history AMLPro read. Check it character by character with the recipient.")
    if recipient_sanctions in ("Confirmed sanctions address match", "Potential match"):
        warnings.append({"code": "sanctions", "severity": "critical", "text": f"Sanctions screening: {recipient_sanctions}."})
    risky = sorted({str(l.get("category")) for l in recipient_labels if str(l.get("category")) in
                    ("ransomware", "darknet", "mixer", "scam", "hack")})
    if risky:
        warnings.append({"code": "high_risk_label", "severity": "high", "text": "Labelled: " + ", ".join(risky) + "."})
    return {"sender": sender, "recipient": recipient, "verdict": "warning" if warnings else "no known risk",
            "warnings": warnings, "notes": notes, "history_checked": len(items),
            "note": "No known risk does not mean safe. AMLPro only reads public data; it does not sign, send or block transfers."}
