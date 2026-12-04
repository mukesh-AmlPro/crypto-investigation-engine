"""Investigation playbooks (master prompt section 24).

Reusable, step-by-step guides that map each investigation type to the AMLPro
tools that exist today, an evidence checklist, known limitations and a
findings template. A playbook can be added to a case as an attributed,
audited case note so the checklist travels with the case.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.case_management import ensure_case, record_event, utc_now
from app.db import connect

router = APIRouter(prefix="/intel/playbooks", tags=["Investigation playbooks"])

FINDINGS = ["Summary of what happened (facts only)", "Wallets involved and their role (victim / intermediary / destination)",
            "Key transactions with hashes and times", "Exposure and labels, with each label's source",
            "Gaps and limitations still open", "Investigator conclusion and confidence (your judgement)"]
COMMON_LIMITS = ["Public data sources return recent history first; load more pages for older activity.",
                 "Movement between addresses does not prove ownership or control.",
                 "Labels are only as reliable as their source and classification."]

PLAYBOOKS = [
    {"id": "approval-phishing", "title": "Approval phishing",
     "objective": "Establish how tokens left a victim wallet after a malicious token approval, and where they went.",
     "required_information": ["Victim wallet address and network", "Approximate time of loss", "Assets and amounts lost",
                              "Any website or message the victim interacted with"],
     "workflow": ["Open the victim wallet in Wallet intelligence; filter outgoing token transfers around the time of loss.",
                  "Check the Investigation assistant for zero-value transfers, look-alike addresses and spoofed tokens.",
                  "Identify the approval transaction and the spender on a block explorer (AMLPro does not yet analyse approvals).",
                  "Open the theft transaction in Transaction investigation to see the transferFrom and the receiving wallet.",
                  "Trace forward from the receiving wallet (Auto trace or Fund flow canvas) to exchanges, bridges or mixers.",
                  "Review Incomplete-investigation gaps and save the investigation to the case."],
     "relevant_tools": ["Wallet intelligence", "Investigation assistant", "Transaction investigation", "Fund flow canvas", "Auto trace"],
     "evidence_checklist": ["Approval transaction hash and spender address", "Theft (transferFrom) transaction hashes",
                            "Forward trace saved with its PDF report", "Exchange deposit addresses reached, with label sources"],
     "known_limitations": ["An approval alone does not prove theft: show the transferFrom that used it."] + COMMON_LIMITS},
    {"id": "rug-pull", "title": "Rug pull",
     "objective": "Show how project or liquidity funds were withdrawn and where they were moved.",
     "required_information": ["Token contract and network", "Deployer / owner wallets", "Liquidity pool address if known", "Date range"],
     "workflow": ["Profile the deployer and owner wallets in Wallet intelligence.",
                  "Find large outgoing movements from the pool or treasury (High-value movement indicator).",
                  "Trace forward from the withdrawal transactions; look for splitting and rapid movement.",
                  "Check for exchange deposits and bridges; follow bridges with Cross-chain correlation.",
                  "Record the timeline on the Fund flow canvas (Timeline view)."],
     "relevant_tools": ["Wallet intelligence", "Behavioural indicators", "Auto trace", "Fund flow canvas", "Cross-chain correlation"],
     "evidence_checklist": ["Withdrawal transactions", "Deployer/owner wallet profiles", "Forward trace and canvas export",
                            "Exchange or bridge endpoints with label sources"],
     "known_limitations": ["Contract-internal transfers may be missing from public history sources."] + COMMON_LIMITS},
    {"id": "exchange-hack", "title": "Exchange hack",
     "objective": "Map the outflows from compromised exchange wallets to the attacker's consolidation and cash-out points.",
     "required_information": ["Compromised hot-wallet addresses per network", "Time window of the incident", "Assets affected"],
     "workflow": ["Profile each compromised wallet; filter outgoing transfers in the incident window.",
                  "Trace forward 2–3 hops; note consolidation wallets (Consolidation indicator).",
                  "Follow bridges to other networks and check mixers.",
                  "Add discovered attacker wallets to the Watchlist for re-screening.",
                  "Save each trace and attach reports to the case."],
     "relevant_tools": ["Wallet intelligence", "Auto trace", "Fund flow canvas", "Cross-chain correlation", "Watchlist"],
     "evidence_checklist": ["Outgoing incident transactions", "Attacker consolidation wallets", "Cross-chain links with evidence",
                            "Watchlist entries"],
     "known_limitations": ["High-volume wallets need many history pages; recent pages may not cover the incident."] + COMMON_LIMITS},
    {"id": "bridge-laundering", "title": "Bridge laundering",
     "objective": "Follow funds across networks through bridges with documented evidence for each hop.",
     "required_information": ["Source network, wallet and bridge deposit transaction", "Suspected destination network"],
     "workflow": ["Confirm the bridge contract via its label (official bridge label pack) in Wallet intelligence.",
                  "Find the destination transaction on the other network (bridge explorer or recipient history).",
                  "Run Cross-chain correlation; accept the link only when bridge evidence is present.",
                  "Continue tracing on the destination network; repeat for each bridge hop."],
     "relevant_tools": ["Address labels", "Cross-chain correlation", "Fund flow canvas (bridge box)", "Auto trace"],
     "evidence_checklist": ["Source and destination transactions for every bridge hop", "Correlation result with its checks",
                            "Traces on each network"],
     "known_limitations": ["AMLPro never links chains by similar amounts alone; without bridge evidence the link stays unproven."]
     + COMMON_LIMITS},
    {"id": "mixer-exposure", "title": "Mixer exposure",
     "objective": "Measure and document a wallet's direct and indirect exposure to mixing services.",
     "required_information": ["Wallet address and network", "Period of interest"],
     "workflow": ["Check the Investigation assistant for mixer interaction (requires mixer labels with sources).",
                  "Run a backward and a forward trace (2–3 hops) and review exposures.",
                  "Note the hop distance and amounts for each mixer path.",
                  "Record alternative explanations (privacy use) in the findings."],
     "relevant_tools": ["Investigation assistant", "Auto trace", "Address labels", "Reports"],
     "evidence_checklist": ["Mixer label sources", "Exposure paths with hop counts", "Trace reports"],
     "known_limitations": ["Mixers break the on-chain link; AMLPro does not de-mix or guess outputs."] + COMMON_LIMITS},
    {"id": "dust-zero-transfer", "title": "Dust and zero-transfer scams",
     "objective": "Identify address-poisoning attempts and whether the victim paid a look-alike address.",
     "required_information": ["Victim wallet and network", "Intended recipient address", "Transaction that went to the wrong address"],
     "workflow": ["Open the victim wallet; review Investigation assistant leads (zero-value, look-alike, dust).",
                  "Compare the intended and actual recipient addresses character by character.",
                  "Find the poisoning transaction that planted the look-alike address before the loss.",
                  "Trace forward from the look-alike address."],
     "relevant_tools": ["Investigation assistant", "Wallet intelligence", "Transaction investigation", "Auto trace"],
     "evidence_checklist": ["Poisoning transaction", "Mistaken payment transaction", "Look-alike vs real address comparison",
                            "Forward trace from the look-alike"],
     "known_limitations": ["Zero-value transfers can be emitted by legitimate contracts."] + COMMON_LIMITS},
    {"id": "ransomware", "title": "Ransomware",
     "objective": "Follow a ransom payment to consolidation and cash-out points and check sanctions exposure.",
     "required_information": ["Ransom payment transaction and address", "Ransom note wallet addresses", "Payment date"],
     "workflow": ["Screen the ransom addresses against sanctions data.",
                  "Trace forward from the payment (2–4 hops); watch for peel chains and consolidation.",
                  "Identify exchange deposits and mixers; follow bridges.",
                  "Add ransomware wallets to the Watchlist."],
     "relevant_tools": ["Sanctions screening", "Auto trace", "Behavioural indicators", "Watchlist", "Reports"],
     "evidence_checklist": ["Payment transaction", "Sanctions screening result with dataset version", "Forward trace report"],
     "known_limitations": ["A sanctions match must be an exact address match from the official list."] + COMMON_LIMITS},
    {"id": "scam-network", "title": "Scam networks",
     "objective": "Link multiple victim wallets to shared destination, operator and collaborator wallets with evidence.",
     "required_information": ["List of victim wallets and network", "Loss transactions per victim"],
     "workflow": ["Trace forward from each victim wallet and save each trace.",
                  "Look for common destination wallets across traces.",
                  "Check destination wallets for repeated payout split ratios (operator/collaborator profit sharing).",
                  "Profile operator and collaborator wallets; follow cash-out points."],
     "relevant_tools": ["Auto trace", "Saved investigations", "Investigation assistant", "Fund flow canvas"],
     "evidence_checklist": ["Victim loss transactions", "Common destination wallets with the victim paths reaching them",
                            "Payout split evidence"],
     "known_limitations": ["Similar behaviour does not prove common ownership."] + COMMON_LIMITS},
    {"id": "stolen-funds", "title": "Stolen funds",
     "objective": "Reconstruct the path of stolen funds from the victim to identifiable endpoints.",
     "required_information": ["Victim wallet", "Theft transaction(s)", "Assets and amounts"],
     "workflow": ["Open the theft transaction to confirm sender, receiver and assets.",
                  "Trace forward from the receiving wallet; use the canvas to pick relevant transfers only.",
                  "Identify exchanges (possible freeze requests) and bridges.",
                  "Review Incomplete-investigation gaps before reporting."],
     "relevant_tools": ["Transaction investigation", "Fund flow canvas", "Auto trace", "Reports"],
     "evidence_checklist": ["Theft transaction", "Canvas or trace export", "Exchange endpoints with label sources", "PDF report hash"],
     "known_limitations": COMMON_LIMITS},
    {"id": "suspicious-exchange-withdrawal", "title": "Suspicious exchange withdrawals",
     "objective": "Understand where funds withdrawn from an exchange went and whether they reached high-risk services.",
     "required_information": ["Withdrawal transaction(s)", "Receiving wallet", "Customer context from the exchange"],
     "workflow": ["Open the withdrawal transaction and the receiving wallet profile.",
                  "Check behaviour indicators and assistant leads on the receiving wallet.",
                  "Trace forward 2 hops; review exposures and sanctions.",
                  "Document legitimate explanations considered."],
     "relevant_tools": ["Transaction investigation", "Wallet intelligence", "Auto trace", "Reports"],
     "evidence_checklist": ["Withdrawal transaction", "Receiving wallet profile", "Forward trace and exposures"],
     "known_limitations": COMMON_LIMITS},
]
BY_ID = {p["id"]: p for p in PLAYBOOKS}
for _p in PLAYBOOKS:
    _p["findings_template"] = FINDINGS


def as_note(p: dict) -> str:
    lines = [f"PLAYBOOK: {p['title']}", "", f"Objective: {p['objective']}", "", "Required information:"]
    lines += [f"[ ] {x}" for x in p["required_information"]] + ["", "Workflow:"]
    lines += [f"{i}. {x}" for i, x in enumerate(p["workflow"], 1)] + ["", "Evidence checklist:"]
    lines += [f"[ ] {x}" for x in p["evidence_checklist"]] + ["", "Known limitations:"]
    lines += [f"- {x}" for x in p["known_limitations"]] + ["", "Final findings:"]
    lines += [f"- {x}:" for x in p["findings_template"]]
    return "\n".join(lines)


@router.get("")
def list_playbooks(user=Depends(get_current_user)):
    return {"items": [{"id": p["id"], "title": p["title"], "objective": p["objective"]} for p in PLAYBOOKS]}


@router.get("/{playbook_id}")
def get_playbook(playbook_id: str, user=Depends(get_current_user)):
    p = BY_ID.get(playbook_id)
    if not p:
        raise HTTPException(status_code=404, detail="Playbook not found")
    return p


@router.post("/{playbook_id}/cases/{case_id}", status_code=201)
def add_to_case(playbook_id: str, case_id: str, user=Depends(get_current_user)):
    p = BY_ID.get(playbook_id)
    if not p:
        raise HTTPException(status_code=404, detail="Playbook not found")
    with connect() as db:
        case = ensure_case(db, case_id, user)  # enforces tenant and ownership rules
        if case["status"] == "closed":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before adding a playbook")
        note_id = str(uuid.uuid4())
        db.execute("INSERT INTO case_notes (id, case_id, author, body, created_at) VALUES (?,?,?,?,?)",
                   (note_id, case_id, user["email"], as_note(p), utc_now()))
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (utc_now(), case_id))
        record_event(db, case_id, "playbook_added", user["email"], {"playbook": playbook_id, "note_id": note_id}, user=user)
    return {"status": "added", "case_id": case_id, "playbook": playbook_id, "note_id": note_id}
