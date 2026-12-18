"""What a transaction does and does not show (roadmap S3.15.03).

Every network AMLPro supports is a public ledger: sender, receiver, amount and time of a transfer are visible.
Visibility ends where funds enter a privacy tool. For a transaction this states, from the data and labels only:
- whether any party is labelled as a mixer (deposit-to-withdrawal links are not visible on chain);
- whether any party is labelled as a bridge (the continuation is on another network);
- which details of each transfer the network itself publishes.
Shielded or privacy-coin networks (for example Monero or shielded Zcash) are not supported, so AMLPro shows nothing
for them rather than guessing. This is a visibility statement, not a judgement about intent: privacy tools have
lawful uses.
"""
PUBLIC = ["sender", "receiver", "amount", "asset", "time"]


def assess(tx: dict) -> dict:
    parties = tx.get("parties") or []
    cats = {p["address"]: {str(l.get("category")) for l in p.get("labels") or []} for p in parties}
    mixers = sorted(a for a, c in cats.items() if "mixer" in c)
    bridges = sorted(a for a, c in cats.items() if "bridge" in c)
    limits = []
    if mixers:
        limits.append({"code": "mixer", "addresses": mixers,
                       "text": "A party is labelled as a mixer. Which deposit matches which withdrawal is not visible on chain; "
                               "any link across it is an inference from timing and amounts, not an observation."})
    if bridges:
        limits.append({"code": "bridge", "addresses": bridges,
                       "text": "A party is labelled as a bridge. The funds continue on another network; follow the bridge's "
                               "deposit or message identifier there."})
    missing = sorted({k for t in tx.get("transfers") or [] for k, f in (("amount", "amount"), ("time", "timestamp"),
                                                                       ("sender", "from_address"), ("receiver", "to_address"))
                      if not t.get(f)})
    if missing:
        limits.append({"code": "missing_fields", "fields": missing,
                       "text": "The data source did not return " + ", ".join(missing) + " for some transfers."})
    return {"network_publishes": PUBLIC, "limits": limits,
            "visibility": "reduced" if mixers or bridges or missing else "full on this public ledger",
            "note": "A visibility statement, not a judgement: privacy tools have lawful uses. Shielded and privacy-coin "
                    "networks are not supported, so nothing is shown for them."}
