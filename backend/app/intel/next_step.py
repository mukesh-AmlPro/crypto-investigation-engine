"""What the reader of a screening can do next (S7.21.14; owner's orders of 2027-01-03): a heading and two to four steps.

They depend on what the person wants to do, on what was found, on whether a payment is planned or over, and on what is missing. They are fixed sentences,
so the same facts always give the same steps. None of them promises safety, recovery or clearance, none helps around a sanction, a freeze or a limit of an
exchange, and none tells anybody to stop a payment that is over.
"""

PURPOSES = {"general": "Checking an unknown wallet", "sending": "Sending cryptocurrency", "receiving": "Receiving cryptocurrency", "p2p_buy": "Buying cryptocurrency through P2P", "p2p_sell": "Selling cryptocurrency through P2P", "received": "Checking a completed transaction",
            "own_wallet": "Checking my own wallet", "exchange_deposit": "Reviewing an exchange deposit or withdrawal", "scam": "Investigating suspected fraud", "investigation": "Professional investigation"}
BEFORE = {"general": "Before any payment", "sending": "Before sending", "receiving": "Before receiving", "p2p_buy": "Before you buy", "p2p_sell": "Before you release crypto", "received": "Payment already made", "own_wallet": "Your own wallet", "exchange_deposit": "Exchange deposit or withdrawal",
          "scam": "Suspected fraud", "investigation": "For the investigation"}
NEAR = {"p2p_buy": "receiving", "p2p_sell": "sending", "exchange_deposit": "sending"}          # who has no steps of their own gets those of the nearest purpose
REPORT_IT = "Report it to the platform and to the cybercrime authority of your country."
OFFICIAL = "Compare the complete address with the official entry named in the evidence."

# situation -> purpose -> (heading, steps). Every situation has "general" for the purposes that it does not name.
STEPS = {
    "match": {
        "general": ("Pause and verify", ["Hold any payment to or from this address that is still planned.", OFFICIAL, "Contact the platform through its official support channel before you go on."]),
        "sending": ("Pause and verify", ["Hold the transfer.", OFFICIAL, "If a trade is open, save its reference and contact the platform through its official support channel."]),
        "receiving": ("Pause and verify", ["Do not agree to receive funds from this address for now.", OFFICIAL, "If an order is open, save its reference and report the counterparty to the platform."]),
        "received": ("Preserve transaction evidence", ["Save the transaction hash, order ID and messages.", "Keep the received funds apart and do not forward them yet.", "Contact your exchange through official channels, or a lawyer who knows sanctions rules."]),
        "own_wallet": ("Take advice before you move funds", [OFFICIAL, "Keep proof that the wallet is yours and of where the funds came from.", "Speak to a lawyer who knows sanctions rules."]),
        "scam": ("Preserve evidence and report it", ["Save the address, hashes, messages and payment receipts unchanged.", REPORT_IT, "Name the official entry of this report in your complaint."]),
        "investigation": ("Confirm the entry, then escalate", [OFFICIAL, "Record the edition of the list and the time of this screening.", "Hand the case to the person responsible for sanctions."])},
    "frozen": {
        "general": ("Review before proceeding", ["Do not use this address for {token}: what arrives here cannot be moved while the freeze is in force.", "Ask the other party for the reason of the freeze.", "Agree to a payment only after you have checked another address."]),
        "receiving": ("Review before proceeding", ["Ask why {token} is frozen at this address.", "Expect the payment to come from another wallet, because {token} cannot leave this one. Ask for that address.", "Screen that wallet before you agree."]),
        "p2p_buy": ("Choose another seller, or verify first", ["The seller cannot send you {token} from this wallet while the freeze is in force. Ask which wallet will pay.", "Screen that wallet, and the transaction hash once the payment is made.", "Trade only through the platform's escrow, and do not pay outside it."]),
        "p2p_sell": ("Do not send {token} to this address", ["{token} sent here would be stuck. Ask the buyer for another address and for the reason of the freeze.", "Report the counterparty to the platform if there is no clear answer.", "Release crypto only after the money is in your account under the verified buyer's name."]),
        "received": ("Preserve transaction evidence", ["Save the transaction hash, order ID and messages.", "Compare the day of your payment with the day of the freeze in this report.", "Ask the platform whether it needs these records."]),
        "own_wallet": ("Contact the issuer", ["Only {issuer} can lift this freeze. Use the contact on the issuer's own website.", "Collect the transaction hashes and proof of where the funds came from.", "Pay nobody who offers to release the funds for a fee."]),
        "scam": ("Preserve evidence and report it", ["Save the address, hashes, messages and receipts unchanged.", f"{REPORT_IT} Mention the freeze.", "A freeze is no promise that funds come back."]),
        "investigation": ("Record the freeze event", ["Record the freeze transaction and its date.", "Ask {issuer} for the reason where you have a legal basis.", "Look for a link between the freeze and the flagged transfers."])},
    "flagged": {
        "general": ("Review before proceeding", ["Hold a planned payment until the other party has explained the finding.", "Ask for proof of where the funds come from.", "Screen the transaction hash as well once a payment is made."]),
        "sending": ("Review before proceeding", ["Ask the recipient how the wallet is connected with the finding, or ask for another address.", "Hold the payment until the answer is plausible and documented.", "Past exposure does not show what a new payment will contain, so keep your own record of its purpose."]),
        "receiving": ("Additional verification recommended", ["Ask the sender which wallet will pay and where the funds come from.", "Screen the transaction hash once the payment is on the chain.", "Keep the answer together with the order."]),
        "p2p_buy": ("Choose another seller, or ask for proof", ["An exchange can ask you about crypto from this wallet later. Another seller avoids the question.", "If you continue, trade only through the platform's escrow.", "Keep order, chat and bank receipt together."]),
        "p2p_sell": ("Check the buyer before you release crypto", ["Release only through the platform, and only after the money is in your account.", "Make sure that the account holder's name is the one of the verified buyer.", "Keep order, chat and bank receipt together."]),
        "received": ("Preserve transaction evidence", ["Save the transaction hash, order ID and messages.", "Ask the sender for the source of the funds.", "Have this ready before you deposit the funds on an exchange."]),
        "own_wallet": ("Keep proof of origin ready", ["Write down what the flagged transfers were and who was behind them.", "Keep invoices, orders or statements that show it.", "Have them ready before you deposit from this wallet on an exchange."]),
        "exchange_deposit": ("Contact your exchange through official channels", ["A transfer with this wallet can be held for a review. Ask support which proof of origin it accepts.", "Prepare that proof before you move the funds.", "Keep the transaction hash and this report."]),
        "scam": ("Preserve evidence and report it", ["Save the address, hashes, messages and receipts unchanged.", f"{REPORT_IT} Do it soon.", "Pay nobody who promises to get funds back; such an offer is often a second fraud."]),
        "investigation": ("Request further investigation", ["Open the transactions behind the finding and confirm the label at its source.", "Decide whether a trace beyond the direct counterparties is needed.", "Ask the customer for the purpose and the source of the funds."])},
    "missing": {
        "general": ("Insufficient information for a reliable conclusion", ["Screen again when the missing data is available.", "Until then treat the address as not checked.", "Do not read the missing score as low risk."]),
        "scam": ("Preserve evidence now", ["Do not wait for a second screening. Save the address, hashes, messages and receipts.", REPORT_IT])},
    "service": {
        "general": ("Additional verification recommended", ["The {name} label comes from {source}. It does not tell which customer uses the address.", "Compare the complete address and the network with details that the other party confirms.", "Screen the transaction hash once a payment is made."]),
        "sending": ("Verify the recipient independently", ["The {name} label comes from {source}. It cannot confirm which customer would receive your payment.", "Compare the full address and the network with the recipient's deposit instructions.", "A sent payment cannot be called back, so check before you send."]),
        "exchange_deposit": ("Compare with your own exchange account", ["Copy the deposit address and the network only from your own account.", "The {name} label does not show that this address belongs to your account.", "Keep proof of where the funds came from."])},
    "clear": {
        "general": ("Additional verification recommended", ["This result says nothing about who controls the address. Confirm it with the other party through a second channel.", "Compare the complete address and the network.", "Screen the transaction hash once a payment is made."]),
        "sending": ("Verify the recipient independently", ["Confirm the complete address and the network with the recipient through a second channel.", "A sent payment cannot be called back, so check before you send.", "Keep the record of who gave you the address."]),
        "receiving": ("Screen the payment when it arrives", ["The payment can come from another wallet than the one you checked. Screen its transaction hash.", "Hand over goods or money only after the payment is confirmed.", "Keep the order and the hash together."]),
        "p2p_buy": ("Trade only through the platform's escrow", ["Pay only from your own bank account to the verified seller.", "Check the hash of the crypto that you receive.", "Keep order, chat and bank receipt together."]),
        "p2p_sell": ("Release crypto only after the money has arrived", ["A wallet check says nothing about where the buyer's bank money comes from.", "Accept it only from an account in the name of the verified buyer.", "Keep the order and the receipt."]),
        "received": ("Keep the payment record", ["Save the transaction hash, order ID and messages.", "Keep this report with them."]),
        "own_wallet": ("Keep records of larger receipts", ["Unidentified does not mean clean. Note where larger amounts came from while you still know it.", "Screen again before a large deposit on an exchange."]),
        "exchange_deposit": ("Keep proof of origin with the transfer", ["An exchange uses its own data and can decide differently.", "Copy the deposit address and the network only from your own account.", "Keep proof of where the funds came from."]),
        "scam": ("Report it although nothing is flagged", ["New fraud addresses often carry no label.", "Save the address, hashes, messages and receipts unchanged.", REPORT_IT]),
        "investigation": ("Request further investigation", ["Start with the largest unidentified counterparties.", "Complete the checks that were partial or not assessed.", "Record why the review may end here."])}}
TRANSACTION = {
    "failed": ("No payment was made", ["Nothing moved in this transaction. Do not release goods or money for it.", "Ask for the hash of a transaction that went through."]),
    "pending": ("Wait for the confirmation", ["The transaction is not in a block yet and can still fail.", "Screen it again when it is confirmed."]),
    "missing": ("Insufficient information for a reliable conclusion", ["Keep the hash and screen it again when the missing data is available.", "Until then treat the payment as not checked."]),
    "flagged": ("Preserve transaction evidence", ["Save the transaction hash, order ID and communications.", "If this was your trade, ask the platform to review the counterparty and the dates.", "Screen the other wallet before any further payment."]),
    "flagged.scam": ("Preserve evidence and report it", ["Save the hash, both addresses, messages and receipts unchanged.", f"{REPORT_IT} Do it soon.", "Pay nobody who promises to get funds back."]),
    "flagged.investigation": ("Request further investigation", ["Confirm the finding at its source and compare its date with the payment date.", "Trace the origin and the later destinations; this check does not cover them.", "Ask the customer for the order and the purpose of the payment."]),
    "clear": ("Keep the payment record", ["Save the hash, order ID and this report.", "This check does not cover the other activity of the two wallets. Screen a wallet before you deal with it again."]),
    "clear.scam": ("Report it although nothing is flagged", ["New fraud addresses often carry no label.", "Save the hash, both addresses, messages and receipts unchanged.", REPORT_IT])}
ESCALATION = {
    "match": "Analyst path: confirm identity of the address and the entry, stop further dealings until the sanctions officer has decided, and record the edition, the time and the decision. Blocking and reporting duties depend on your jurisdiction.",
    "frozen": "Analyst path: record the freeze event, compare its date with the customer's transfers, and ask the customer for the issuer's notice and proof of origin.",
    "flagged": "Analyst path: open the supporting transactions, verify the label at its source, ask the customer for the purpose and the source of funds, and decide on enhanced due diligence.",
    "missing": "Analyst path: mark the case as not assessed, name the missing source, and repeat the screening before a decision.",
    "service": "Analyst path: ask for the customer's account at the service, because the label does not identify the user.",
    "clear": "Analyst path: document the coverage and the unidentified share; no finding is no clearance."}


def _filled(text: str, facts: dict) -> str:
    for name, value in facts.items():
        text = text.replace(f"{{{name}}}", str(value))
    return text


def _answer(when: str, step: tuple[str, list[str]], facts: dict, situation: str, escalation: str) -> dict:
    return {"when": when, "title": _filled(step[0], facts), "text": " ".join(_filled(a, facts) for a in step[1]), "actions": [_filled(a, facts) for a in step[1]], "situation": situation, "escalation": ESCALATION[escalation]}


def wallet(situation: str, purpose: str, **facts) -> dict:
    """``situation``: a key of STEPS. ``facts``: what the sentences name (token, issuer, name, source)."""
    rows = {**STEPS["clear"], **STEPS["service"]} if situation == "service" else STEPS[situation]
    step = rows.get(purpose) or rows.get(NEAR.get(purpose, "")) or rows["general"]
    return _answer(BEFORE[purpose], step, facts, situation, situation)


def transaction(situation: str, purpose: str, pending: bool = False) -> dict:
    """A payment that is on the chain is over: nothing here says to stop it, or who received it."""
    step = TRANSACTION.get(f"{situation}.{purpose}") or TRANSACTION[situation]
    return _answer("Failed transaction" if situation == "failed" else "Unconfirmed transaction" if pending else "Completed payment", step, {}, situation, "missing" if situation in ("failed", "pending") else situation)
