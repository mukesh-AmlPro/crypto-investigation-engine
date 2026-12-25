"""Alert triage and victim guidance (roadmap S9.12).

Fixed, reviewed text: no AI, no network calls. Each monitoring alert type maps to a short triage checklist (what to
verify first, what not to do, what evidence to preserve, when to escalate). The guidance treats every alert as a
lead to check, never as proof, and never tells anyone to contact, threaten or "hack back" a counterparty.

Victim guidance (GET /api/v1/public/victim-guidance) is a safe-response checklist for people who think they were
scammed: preserve evidence, report to official channels, and avoid "recovery" offers. English only (owner decision
2026-12-17 removed the Hindi workspace text).
"""
from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/monitoring", tags=["Monitoring and alerts"])
public_router = APIRouter(prefix="/api/v1/public", tags=["Public website"])

COMMON_DO_NOT = ["Do not contact, warn or threaten the counterparty, and never send funds to 'test' an address.",
                 "Do not treat this alert as proof of wrongdoing; record what you verified and how."]
COMMON_PRESERVE = ["Keep the alert, the transaction hashes and the explorer links in the case.",
                   "Note the time you checked and which data source you used."]

FAMILIES = {
    "sanctions": {
        "types": {"sanctions_match", "safe_sanctions_counterparty", "counterparty_designated", "watched_address_flagged"},
        "why": "An address in this activity matches an official list or a trusted illicit-activity label.",
        "verify": ["Open the official list entry and confirm the exact address and network match.",
                   "Check the designation date against the transaction date.",
                   "Confirm the activity really involves the watched wallet (direction, amount, block)."],
        "escalate": "Escalate to your MLRO or compliance lead the same day; follow your sanctions and reporting procedures. "
                    "AMLPro never files a report for you.",
    },
    "exposure": {
        "types": {"high_risk_counterparty", "flagged_inflow", "flagged_inflow_indirect", "flagged_outflow", "counterparty_flagged_illicit",
                  "safe_pending_high_risk", "new_risky_approval", "risk_band_increased", "correlated_alerts"},
        "why": "The wallet interacted, directly or within a few hops, with an address carrying a risk indicator.",
        "verify": ["Read the label's source, classification and date; weak or old sources carry little weight.",
                   "Check whether exposure is direct or indirect and how much value was involved.",
                   "Look for a legitimate explanation (exchange hot wallet, payment processor, shared service)."],
        "escalate": "Escalate if the source is official or independently verified, the exposure is direct, or the value is material.",
    },
    "behaviour": {
        "types": {"large_transaction", "dormant_reactivated", "velocity_spike", "possible_structuring", "pending_transaction",
                  "rapid_pass_through", "circular_flow", "coordinated_wallets"},
        "why": "The wallet's activity changed pattern: size, speed, timing or splitting of amounts.",
        "verify": ["Compare with the customer's expected activity and any explanation already on file.",
                   "For pending transfers, wait for confirmation: they can be replaced or dropped.",
                   "Check whether several small transfers add up to one purpose (possible structuring is only a pattern)."],
        "escalate": "Escalate when the pattern has no business explanation or repeats.",
    },
    "custom": {
        "types": {"custom_rule"},
        "why": "A transfer matched a rule you wrote for this wallet.",
        "verify": ["Read which rule and conditions matched in the alert.",
                   "Check that the transfer is what the rule was meant to find; adjust the rule if it is not."],
        "escalate": "Escalate according to why you wrote the rule.",
    },
    "destination": {
        "types": {"exchange_deposit", "bridge_deposit"},
        "why": "Funds left the watched wallet for a labelled exchange or bridge, so the next step is off this chain's public trail.",
        "verify": ["Check the label's source and date; exchanges rotate deposit addresses.",
                   "For an exchange, note the deposit transaction, amount and time: the exchange can match them to an account.",
                   "For a bridge, look for the matching arrival on the destination chain with the cross-chain search."],
        "escalate": "If the funds are suspected proceeds of crime, act quickly: ask the exchange to preserve records through your "
                    "legal or law-enforcement channel. AMLPro never sends the request for you.",
    },
    "stablecoin": {
        "types": {"stablecoin_anomaly", "stablecoin_anomaly_serious"},
        "why": "The price of a stablecoin left one dollar, or its supply on this network jumped within about a day.",
        "verify": ["Compare the price on two exchanges and check the time of the quote.",
                   "Look for a notice from the issuer about minting, burning or a move between networks.",
                   "Check whether the watched wallet holds this coin at all."],
        "escalate": "Escalate if customer funds are held in the coin and the price stays away from one dollar.",
    },
    "control": {
        "types": {"safe_config_changed", "safe_execution_failed", "safe_pending_transaction", "safe_executed",
                  "stablecoin_frozen", "stablecoin_unfrozen", "delegation_changed", "delegation_risky",
                  "contract_control_changed", "contract_mint_spike"},
        "why": "Something changed in who controls the wallet or whether its funds can move.",
        "verify": ["Confirm the change on the chain explorer (owners, threshold, freeze status).",
                   "Ask the wallet's known owners through a channel you already trust, not one given in a message.",
                   "For a freeze, check the issuer's public notice if one exists."],
        "escalate": "Escalate at once if owners or threshold changed unexpectedly: it can mean a compromised wallet.",
    },
    "big_moves": {
        "types": {"bridge_large_transfer", "bridge_holdings_fell", "entity_large_transfer", "entity_holdings_fell", "entity_addresses_changed"},
        "why": "A watched bridge or a watched entity moved much more than it usually does, holds much less than at the last check, or its labelled addresses changed.",
        "verify": ["Open the transaction and see where the money went: to another address of the same operator, to a customer, or to an unknown address.",
                   "Look for a notice of the operator about maintenance, a move to new wallets or an incident.",
                   "Check the source and date of the labels that tie the addresses to the entity."],
        "escalate": "Escalate at once if the money left for an unknown address and the operator has not explained it: it can be an attack that is still going on.",
    },
    "governance": {
        "types": {"governance_proposal", "governance_proposal_flagged"},
        "why": "A new proposal was made in a watched Governor contract. The points to check are facts about its calls, not a verdict.",
        "verify": ["Read the calls and their targets; the description is written by the proposer and may not match them.",
                   "Compare the proposal with the project's own forum or website, not with a link in the description.",
                   "Check when voting ends and whether a timelock delays the calls."],
        "escalate": "Escalate before voting ends if the calls move treasury funds or change control and the project cannot explain them.",
    },
    "coverage": {
        "types": {"coverage_gap"},
        "why": "AMLPro could not read part of the wallet's history, so transfers may be missing from monitoring.",
        "verify": ["Use 'Read missed transfers' to fill the window.", "Check the wallet on an explorer for the missing period."],
        "escalate": "Escalate only if the gap persists or covers a period you must report on.",
    },
    "ended": {
        "types": {"monitoring_ended"},
        "why": "This watch had a last day and that day has passed, so AMLPro no longer checks the wallet.",
        "verify": ["Decide whether the incident still needs monitoring; if so, set a new last day or clear it in the wallet's rules.",
                   "Transfers made while checks were off are not in the alerts; check that period on the wallet page."],
        "escalate": "No escalation is needed for the end itself.",
    },
    "osint": {
        "types": {"domain_changed", "domain_disappeared"},
        "why": "Public registration, DNS or certificate data for a watched domain changed.",
        "verify": ["Compare the before and after values shown in the alert.",
                   "A new name server, host or certificate can mean the site moved, relaunched or changed operator.",
                   "Re-run the domain lookup and save the result to the case if it matters.",
                   "If the site no longer resolves, save the archived snapshot shown in the alert before it is lost."],
        "escalate": "Escalate when a scam domain reactivates or moves to new infrastructure.",
    },
    "info": {
        "types": {"new_counterparty", "activity"},
        "why": "New activity or a new counterparty was seen. On its own this is informational.",
        "verify": ["Glance at the counterparty and amount; resolve if expected."],
        "escalate": "No escalation unless other alerts point the same way.",
    },
}


def guidance_for(alert_type: str) -> dict:
    for name, fam in FAMILIES.items():
        if alert_type in fam["types"]:
            return {"family": name, "why": fam["why"], "verify": fam["verify"], "do_not": COMMON_DO_NOT,
                    "preserve": COMMON_PRESERVE, "escalate": fam["escalate"]}
    return {"family": "general", "why": "This alert type has no specific checklist yet.",
            "verify": ["Open the transaction on an explorer and confirm the facts in the alert."],
            "do_not": COMMON_DO_NOT, "preserve": COMMON_PRESERVE, "escalate": "Follow your normal review procedure."}


@router.get("/alerts/{alert_id}/triage")
def alert_triage(alert_id: str, user=Depends(get_current_user)):
    from app.intel.monitoring import _get_alert, ensure_schema
    with connect() as db:
        ensure_schema(db)
        row = _get_alert(db, alert_id, user)
    return {"alert_id": alert_id, "alert_type": row["alert_type"], "severity": row["severity"],
            **guidance_for(row["alert_type"]),
            "note": "Fixed checklist reviewed by AMLPro. Alerts are investigative leads, not proof."}


VICTIM_GUIDANCE = {
    "title": "If you think you were scammed",
    "steps": [
        {"title": "Stop sending money", "text": "Do not send more funds, even if you are promised a refund, release fee or tax payment."},
        {"title": "Secure your accounts", "text": "Change passwords, turn on two-factor sign-in, and move remaining funds to a wallet "
                                                    "the scammer never saw. Never share a seed phrase or private key with anyone."},
        {"title": "Preserve evidence", "text": "Save transaction hashes, wallet addresses, website addresses, usernames, chat "
                                               "messages and screenshots with dates. Do not delete conversations."},
        {"title": "Report to official channels", "text": "Report to your local police or national cybercrime portal, and tell the "
                                                         "exchange or service you sent funds from as soon as possible."},
        {"title": "Beware of recovery scams", "text": "People who promise to recover crypto for an upfront fee are very often scammers "
                                                      "themselves. AMLPro does not recover funds and will never ask you for money or keys."},
    ],
    "limits": "AMLPro can help investigators trace public blockchain activity. It cannot reverse transactions or guarantee recovery.",
    "report_url": "/report",
}


def reporting_directory() -> dict:
    """S10.14: official reporting channels (reviewed list in app/knowledge/reporting_directory.json)."""
    import json
    from pathlib import Path
    return json.loads((Path(__file__).resolve().parent.parent / "knowledge" / "reporting_directory.json").read_text(encoding="utf-8"))


@public_router.get("/victim-guidance")
def victim_guidance():
    return VICTIM_GUIDANCE | {"official_reporting": reporting_directory()}
