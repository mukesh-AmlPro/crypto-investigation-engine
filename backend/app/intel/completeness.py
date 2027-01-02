"""Incomplete investigation detection (master prompt section 22).

Looks at a fund-flow trace and lists concrete gaps with the addresses
involved and a suggested next step. It deliberately gives NO completeness
percentage: there is no validated methodology for one, so each gap is
listed on its own and the investigator decides when the work is complete.
"""

EVM_FAMILY = "EVM"
WEAK_CLASSIFICATIONS = {"UNVERIFIED", "HEURISTIC", "COMMUNITY LABEL", "USER-ADDED NOTE"}
METHODOLOGY = "completeness-0.1"


def _gap(id_, title, detail, addresses, next_step, severity):
    return {"id": id_, "title": title, "detail": detail, "addresses": sorted(set(a for a in addresses if a))[:30],
            "suggested_next_step": next_step, "severity": severity}


def check(trace: dict, family: str = "") -> dict:
    nodes = trace.get("nodes", [])
    edges = trace.get("edges", [])
    direction = trace.get("direction")
    max_hops = trace.get("max_hops") or 0
    summary = trace.get("summary", {})
    seed = trace.get("seed")
    gaps, checked = [], []

    checked.append("missing_source")
    if direction == "forward":
        gaps.append(_gap("missing_source", "Source of funds not traced",
                         "Only outgoing transfers were followed, so where the seed wallet's funds came from is not examined.",
                         [seed], "Run a backward (incoming) trace from the seed wallet.", "important"))

    checked.append("missing_destination")
    if direction == "backward":
        gaps.append(_gap("missing_destination", "Destination of funds not traced",
                         "Only incoming transfers were followed, so where the funds went is not examined.",
                         [seed], "Run a forward (outgoing) trace from the seed wallet.", "important"))

    checked.append("unresolved_intermediate")
    stuck = [n["address"] for n in nodes if not n.get("expanded") and n.get("hop", 0) < max_hops and not n.get("stopped_at_service")]
    errored = [n["address"] for n in nodes if n.get("error")]
    if stuck or errored:
        gaps.append(_gap("unresolved_intermediate", "Intermediate wallets not examined",
                         f"{len(stuck)} wallet(s) inside the hop limit were not expanded (address limit reached) and "
                         f"{len(errored)} could not be retrieved.",
                         stuck + errored,
                         "Raise the address limit, exclude known service addresses, or open these wallets on the fund flow canvas.",
                         "important"))

    checked.append("insufficient_trace_depth")
    leaves = [n for n in nodes if n.get("hop") == max_hops and not n.get("labels") and n.get("address") != seed]
    if leaves and max_hops < 5:
        gaps.append(_gap("insufficient_trace_depth", "Trace ends at unidentified wallets",
                         f"{len(leaves)} wallet(s) at the final hop ({max_hops}) have no label, so the funds' end point is unknown.",
                         [n["address"] for n in leaves],
                         f"Trace further from these wallets (up to 5 hops) or check them against labels and exchanges.",
                         "advisory"))

    checked.append("unresolved_bridge")
    bridges = [n["address"] for n in nodes if any(l.get("category") == "bridge" for l in n.get("labels", []))]
    if bridges:
        gaps.append(_gap("unresolved_bridge", "Bridge transfers not followed to the other chain",
                         f"{len(bridges)} bridge-labelled address(es) appear in the trace; funds may continue on another network.",
                         bridges, "Use Cross-chain correlation (or the canvas bridge box) with the destination transaction.",
                         "important"))

    checked.append("missing_approval_investigation")
    token_edges = [e for e in edges if e.get("contract")]
    if family == EVM_FAMILY and token_edges:
        gaps.append(_gap("missing_approval_investigation", "Token approvals not reviewed",
                         "Token movements are present. If funds left without the owner signing a transfer, an earlier "
                         "token approval (allowance/permit) may explain it. AMLPro does not yet analyse approvals.",
                         [seed], "Check the seed wallet's token approvals and their spenders on a block explorer, and record "
                                 "the approval transaction as evidence.", "advisory"))

    checked.append("incomplete_attribution")
    weak = [n["address"] for n in nodes if n.get("flagged") and n.get("labels")
            and all(l.get("classification") in WEAK_CLASSIFICATIONS for l in n["labels"])
            and n.get("sanctions") not in ("Confirmed sanctions address match",)]
    if weak:
        gaps.append(_gap("incomplete_attribution", "Risk attribution rests on weak labels",
                         f"{len(weak)} flagged wallet(s) are flagged only through unverified, heuristic or community labels.",
                         weak, "Verify these labels against an official or independent source before relying on them.",
                         "important"))

    checked.append("provider_history_limitations")
    partial = [n["address"] for n in nodes if n.get("expanded") and n.get("history_complete") is not True]
    if partial:
        gaps.append(_gap("provider_history_limitations", "Only recent history examined",
                         f"For {len(partial)} expanded wallet(s) the trace used the most recent history page only "
                         "(up to 50 transfers), or the source reported incomplete history.",
                         partial, "Open the important wallets in Wallet intelligence and load more history pages.",
                         "advisory"))

    checked.append("indexing_gaps")
    if trace.get("errors"):
        gaps.append(_gap("indexing_gaps", "Data source errors during the trace",
                         f"{len(trace['errors'])} history request(s) failed (rate limit, missing key or outage).",
                         [e.get("address") for e in trace["errors"]],
                         "Retry later or add the free API key named in Network centre, then re-run the trace.", "important"))

    checked.append("missing_transaction_evidence")
    if trace.get("exposures"):
        gaps.append(_gap("missing_transaction_evidence", "Record the exposure evidence",
                         f"{len(trace['exposures'])} exposure path(s) were found. Exposure in a trace is not yet evidence in a case.",
                         [x.get("address") for x in trace["exposures"]],
                         "Save the investigation and add the key transactions and the PDF report to the case evidence.",
                         "advisory"))

    if summary.get("sanctions_dataset") is False:
        checked.append("sanctions_dataset")
        gaps.append(_gap("sanctions_dataset", "No sanctions data loaded",
                         "Sanctions screening could not run because no sanctions dataset has been ingested.",
                         [], "Ask the Super Admin to run Sanctions data → Update from OFAC, then re-run the trace.", "important"))

    checked.append("target_path")
    if trace.get("target") and trace.get("target_found") is False:
        gaps.append(_gap("target_path_not_found", "Target not reached within this trace",
                         "No observed path to the requested target was found within the current trace bounds. A missing path is not proof that no connection exists.",
                         [trace["target"]],
                         "Review per-address provider coverage, failed histories, and the hop/address limits. If appropriate, repeat with broader permitted bounds or another already configured public history source.",
                         "advisory"))

    return {"methodology_version": METHODOLOGY, "gaps": gaps, "gap_count": len(gaps), "checked": checked,
            "notice": "AMLPro lists gaps one by one and does not compute a completeness percentage; no validated "
                      "methodology exists for one. An empty list means none of these checks found a gap, not that "
                      "the investigation is complete."}
