"""One next step for the reader of a screening, chosen by what they want to do and by what was found (S7.21.14; owner's order of 2027-01-03).

One step, never a list: it stands beside the score and names what to verify, whom to ask or what to keep. It is a fixed sentence per situation, so the same
facts always give the same advice. It promises no safety, no recovery and no decision of a bank, a court or a platform, and it never tells anybody to stop a
payment that is over.
"""

PURPOSES = {"general": "General check", "sending": "Sending cryptocurrency", "receiving": "Receiving cryptocurrency", "p2p_buy": "Buying USDT through P2P", "p2p_sell": "Selling USDT through P2P", "received": "Funds already received",
            "own_wallet": "Checking my own wallet", "exchange_deposit": "Depositing on an exchange", "scam": "Suspected scam", "investigation": "Professional investigation"}
BEFORE = {"general": "Before any payment", "sending": "Before sending", "receiving": "Before receiving", "p2p_buy": "Before buying USDT", "p2p_sell": "Before selling USDT", "received": "Funds already received",
          "own_wallet": "Your own wallet", "exchange_deposit": "Before the deposit", "scam": "Suspected scam", "investigation": "For the investigation"}
NEAR = {"p2p_buy": "receiving", "p2p_sell": "sending", "exchange_deposit": "sending"}          # who has no sentence of their own gets the one of the nearest purpose
REPORT_IT = "Report the incident to the platform and to the cybercrime authority of your country"

# situation -> purpose -> (title, text). Every situation has "general" for the purposes that it does not name.
STEPS = {
    "match": {
        "general": ("Pause and verify", "If a payment to or from this address is planned, hold it. Compare the complete address with the official entry on page 2 and contact the platform through its official support channel."),
        "sending": ("Pause the transfer", "Compare the complete address with the official entry on page 2. If a trade is already open, save its reference and contact the platform through its official support channel before taking further action."),
        "receiving": ("Do not accept funds from this address for now", "Compare the complete address with the official entry on page 2. If an order is open, save its reference and report the counterparty through the platform's official support channel."),
        "received": ("Keep the funds apart and keep the record", "Save the transaction hash, order ID and messages. Do not forward the funds before the platform, or a lawyer who knows sanctions rules, has answered."),
        "own_wallet": ("Take advice before you move funds", "Compare the address with the official entry on page 2. If it is yours, keep proof of ownership and of the origin of the funds, and speak to a lawyer who knows sanctions rules."),
        "scam": ("Save the evidence and report it", f"Save the address, hashes, messages and payment receipts. {REPORT_IT}, and name the official entry on page 2."),
        "investigation": ("Confirm the entry, then escalate", "Confirm the match with the official entry on page 2, record the edition of the list, and hand the case to the person responsible for sanctions.")},
    "frozen": {
        "general": ("Do not use this address for {token}", "{token} that arrives here cannot be moved while the freeze is in force. Ask the other party for the reason before you agree to any payment."),
        "receiving": ("Ask why {token} is frozen here", "{token} cannot leave this address while the freeze is in force, so a payment would come from another wallet. Ask the sender for that wallet and screen it before you agree."),
        "received": ("Keep the payment record", "Save the transaction hash, order ID and messages, and compare the date of your payment with the freeze date on page 2. Ask the platform whether it needs these records."),
        "own_wallet": ("Contact the issuer", "Only {issuer} can lift this freeze. Collect the hashes and proof of the origin of the funds, and use the contact on the issuer's own website. Nobody else can release the funds for a fee."),
        "scam": ("Save the evidence and report it", f"Save the address, hashes, messages and receipts. {REPORT_IT}, and mention the freeze on page 2. A freeze is no promise that funds come back."),
        "investigation": ("Record the freeze event", "Record the freeze transaction and its date from page 2. Ask the issuer for the reason where you have a legal basis, and look for a link with the flagged transfers.")},
    "flagged": {
        "general": ("Clarify the finding first", "If a payment is planned, hold it until the other party has explained the finding above and shown where the funds come from."),
        "sending": ("Hold the payment until this is explained", "Ask the recipient how the wallet is connected with the finding above, or ask for another address. Past exposure does not show what a new payment will contain."),
        "receiving": ("Ask for the source of the funds", "Ask the sender which wallet will pay, and for proof of where the funds come from. Screen the transaction hash once the payment is on the chain."),
        "p2p_buy": ("Choose another seller or ask for proof", "USDT from this wallet can lead to questions from an exchange later. If you continue, trade only through the platform's escrow and keep the order, chat and bank receipt together."),
        "p2p_sell": ("Check the buyer before you release USDT", "This wallet has a flagged history. Release only through the platform, only after the money is in your account, and only if the account holder's name matches the verified buyer."),
        "received": ("Keep the payment record", "Save the transaction hash, order ID and messages, and ask the sender for the source of the funds. An exchange can ask you the same question when you deposit them."),
        "own_wallet": ("Keep proof of origin ready", "An exchange sees the same history. Keep records that explain the flagged transfers on page 2 before you deposit from this wallet."),
        "exchange_deposit": ("Ask the exchange before you deposit", "A deposit from this wallet can be held for a review. Ask the exchange's support which proof of origin it accepts, and have it ready."),
        "scam": ("Save the evidence and report it", f"Save the address, hashes, messages and receipts. {REPORT_IT} soon. Nobody can promise to get funds back; offers to do so for a fee are often a second scam."),
        "investigation": ("Review the flagged transfers", "Open the transactions behind the finding, confirm the label at its source, and decide whether a trace beyond direct counterparties is needed.")},
    "missing": {
        "general": ("Do not rely on this result yet", "Screen again when the missing data is available. Until then treat the address as not checked."),
        "scam": ("Save the evidence now", f"Do not wait for a second screening. Save the address, hashes, messages and receipts. {REPORT_IT}.")},
    "service": {
        "general": ("Verify the other party independently", "The {name} label comes from {source}. It does not tell which customer uses the address. Compare the complete address and the network with details from the other party."),
        "sending": ("Verify the recipient independently", "The {name} label comes from {source}. It cannot confirm which customer would receive your payment. Compare the full address and network with the recipient's deposit instructions."),
        "exchange_deposit": ("Compare with your own deposit page", "Copy the deposit address and the network only from your own exchange account. The {name} label does not show that this address belongs to your account.")},
    "clear": {
        "general": ("Verify the other party independently", "This result says nothing about who controls the address. Compare the complete address and the network with details that the other party confirms through a second channel."),
        "sending": ("Verify the recipient independently", "This result says nothing about who controls the address. Compare the complete address and the network with what the recipient confirms through a second channel; a sent payment cannot be called back."),
        "receiving": ("Screen the payment when it arrives", "This result covers past activity. Screen the transaction hash of the payment as well, because it can come from another wallet than the one you checked."),
        "p2p_buy": ("Trade only through the platform's escrow", "Pay only from your own bank account to the verified seller, and check the hash of the USDT that you receive. Keep order, chat and bank receipt together."),
        "p2p_sell": ("Release USDT only after the money has arrived", "A wallet check says nothing about the origin of the buyer's bank money. Accept it only from an account in the name of the verified buyer, and keep the order and the receipt."),
        "received": ("Keep the payment record", "Save the transaction hash, order ID, messages and this report. They answer most questions that a platform can ask later."),
        "own_wallet": ("Keep records of larger receipts", "Unlabelled does not mean clean. Note where larger amounts came from while you still know it, and screen again before a large deposit on an exchange."),
        "exchange_deposit": ("Keep proof of origin with the deposit", "An exchange uses its own data and can decide differently. Copy the deposit address and network only from your own account, and keep proof of where the funds came from."),
        "scam": ("Report it although nothing is flagged", f"New scam addresses often carry no label. Save the address, hashes, messages and receipts. {REPORT_IT}."),
        "investigation": ("Extend the review where data is missing", "Start with the largest unlabelled counterparties on page 2 and with the checks that were partial or skipped. Record why the review may end here.")}}
TRANSACTION = {
    "failed": ("No payment was made", "Nothing moved in this transaction. Do not release goods or money for it; ask for the hash of a transaction that went through."),
    "pending": ("Wait for the confirmation", "The transaction is not in a block yet and can still fail. Do not treat it as a payment; screen it again when it is confirmed."),
    "missing": ("Do not rely on this result yet", "Keep the hash and screen it again when the missing data is available. Until then treat the payment as not checked."),
    "flagged": ("Preserve the payment record", "Save the transaction hash, order ID and communications. If this was your trade, ask the platform to review the counterparty and the dates before any further payment."),
    "flagged.scam": ("Save the evidence and report it", f"Save the hash, both addresses, messages and receipts. {REPORT_IT} soon. Nobody can promise to get funds back."),
    "flagged.investigation": ("Trace the funds before and after", "Confirm the finding at its source and compare its date with the payment date. Then trace the origin and the later destinations, which this check does not cover."),
    "clear": ("Keep the payment record", "Save the hash, order ID and this report. This check covers the payment and its parties, not the other activity of their wallets; screen a wallet before you deal with it again."),
    "clear.scam": ("Save the evidence and report it", f"Save the hash, both addresses, messages and receipts although nothing is flagged: new scam addresses often carry no label. {REPORT_IT}.")}
ESCALATION = {
    "match": "Analyst path: confirm identity of the address and the entry, stop further dealings until the sanctions officer has decided, and record the edition, the time and the decision. Blocking and reporting duties depend on your jurisdiction.",
    "frozen": "Analyst path: record the freeze event, compare its date with the customer's transfers, and ask the customer for the issuer's notice and proof of origin.",
    "flagged": "Analyst path: open the supporting transactions, verify the label at its source, ask the customer for the purpose and the source of funds, and decide on enhanced due diligence.",
    "missing": "Analyst path: mark the case as not assessed, name the missing source, and repeat the screening before a decision.",
    "service": "Analyst path: ask for the customer's account at the service, because the label does not identify the user.",
    "clear": "Analyst path: document the coverage and the unlabelled share; no finding is no clearance."}


def _filled(step: tuple[str, str], facts: dict) -> tuple[str, str]:
    title, text = step
    for name, value in facts.items():
        title, text = title.replace(f"{{{name}}}", str(value)), text.replace(f"{{{name}}}", str(value))
    return title, text


def wallet(situation: str, purpose: str, **facts) -> dict:
    """``situation``: a key of STEPS. ``facts``: what the sentence names (token, issuer, name, source)."""
    rows = {**STEPS["clear"], **STEPS["service"]} if situation == "service" else STEPS[situation]
    step = rows.get(purpose) or rows.get(NEAR.get(purpose, "")) or rows["general"]
    title, text = _filled(step, facts)
    return {"when": BEFORE[purpose], "title": title, "text": text, "situation": situation, "escalation": ESCALATION[situation]}


def transaction(situation: str, purpose: str, pending: bool = False) -> dict:
    """A payment that is on the chain is over: nothing here says to stop it, or who received it."""
    title, text = TRANSACTION.get(f"{situation}.{purpose}") or TRANSACTION[situation]
    return {"when": "Failed transaction" if situation == "failed" else "Unconfirmed transaction" if pending else "Completed transfer", "title": title, "text": text, "situation": situation, "escalation": ESCALATION["missing" if situation in ("failed", "pending") else situation]}
