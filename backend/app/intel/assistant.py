"""Investigation assistant (master prompt sections 20, 21 and the payout part of 23).

Rule-based findings over the retrieved transfer sample and the labels of its
counterparties. Each finding states why it was flagged, the supporting
transactions, the evidence, a confidence level with its basis, data gaps and
alternative explanations. Findings support the investigator; they never
declare criminality, ownership or theft.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from app.intel.poisoning import _identity, _key, _positive_transfer, is_unsettled

METHODOLOGY = "assistant-0.3"
NOTICE = ("Automated indicators to guide the investigation. They are not findings of fact: review the supporting "
          "transactions, consider the alternative explanations and record your own conclusion.")
ENGINE = {"type": "rules", "generative_ai": False,
          "description": "Deterministic, documented rules over retrieved public blockchain data. No language model is used."}


def explain_transaction(transaction: dict, *, max_transfers: int = 50) -> dict:
    """Describe only fields returned for one transaction, with stable evidence references.

    This is a factual retrieval summary, not a risk decision or ownership inference. The
    transfer cap bounds response size; omitted transfers are disclosed as a data gap.
    """
    network = transaction.get("network")
    tx_hash = transaction.get("tx_hash")
    source = transaction.get("source") or "unknown source"
    retrieved_at = transaction.get("retrieved_at")
    transfers = transaction.get("transfers")
    if not isinstance(transfers, list):
        transfers = []
    if not isinstance(max_transfers, int) or max_transfers < 1:
        raise ValueError("max_transfers must be a positive integer")

    result = {
        "methodology_version": METHODOLOGY,
        "notice": "Evidence-grounded transaction summary. Provider-returned facts only; no inference of ownership, intent, guilt, or risk.",
        "engine": ENGINE,
        "status": "ok" if network and tx_hash else "insufficient_evidence",
        "findings": [],
        "evidence": [],
        "data_gaps": [],
    }
    if not network or not tx_hash:
        result["data_gaps"].append("The transaction record is missing its network or transaction hash; no explanation was produced.")
        return result

    result["evidence"].append({
        "id": "E1", "type": "transaction_record", "network": network, "tx_hash": tx_hash,
        "block": transaction.get("block"), "timestamp": transaction.get("timestamp"),
        "source": source, "retrieved_at": retrieved_at,
    })
    facts = [f"The selected provider returned a transaction record on {network}."]
    for field, label in (("status", "status"), ("block", "block"), ("timestamp", "timestamp"),
                         ("fee", "fee"), ("fee_asset", "fee asset")):
        value = transaction.get(field)
        if value not in (None, ""):
            facts.append(f"Reported {label}: {value}.")
    facts.append(f"The provider returned {len(transfers)} transfer record(s).")
    result["findings"].append({"id": "transaction_record", "title": "Provider-returned transaction details",
                               "statement": " ".join(facts), "evidence_ids": ["E1"]})

    for index, transfer in enumerate(transfers[:max_transfers], start=1):
        if not isinstance(transfer, dict):
            result["data_gaps"].append(f"Transfer record {index} was not a structured object and was omitted.")
            continue
        evidence_id = f"E{len(result['evidence']) + 1}"
        result["evidence"].append({
            "id": evidence_id, "type": "provider_transfer_record", "network": transfer.get("network") or network,
            "tx_hash": transfer.get("tx_hash") or tx_hash, "transfer_index": index,
            "from_address": transfer.get("from_address"), "to_address": transfer.get("to_address"),
            "amount": transfer.get("amount"), "asset": transfer.get("asset"),
            **{k: transfer[k] for k in ("contract", "raw_amount", "decimals", "position", "block_hash") if transfer.get(k) is not None},
            "source": transfer.get("source") or source, "retrieved_at": retrieved_at,
        })
        result["findings"].append({
            "id": f"transfer_{index}", "title": f"Provider-returned transfer {index}",
            "statement": (f"Transfer record {index} reports "
                          f"{transfer.get('amount') if transfer.get('amount') is not None else 'an unspecified amount'} "
                          f"{transfer.get('asset') if transfer.get('asset') else 'of an unspecified asset'} from "
                          f"{transfer.get('from_address') if transfer.get('from_address') else 'an unspecified sender'} to "
                          f"{transfer.get('to_address') if transfer.get('to_address') else 'an unspecified recipient'}."),
            "evidence_ids": [evidence_id],
        })
    if len(transfers) > max_transfers:
        result["data_gaps"].append(f"Only the first {max_transfers} of {len(transfers)} returned transfer records are summarized.")
    if source == "unknown source":
        result["data_gaps"].append("The transaction record has unknown source provenance because the adapter did not identify a data source.")
    return result


def explain_selected_path(trace_result: dict, *, max_records_per_step: int = 20) -> dict:
    """Explain only provider-returned transfer edges on a trace's selected target path."""
    network = trace_result.get("network")
    path = trace_result.get("path_to_target")
    result = {
        "methodology_version": "assistant-path-0.1",
        "notice": "Observed transfer edges support the displayed path; they do not prove common ownership, control, intent, or criminality. Coverage remains limited to this bounded provider trace.",
        "status": "no_path_found", "findings": [], "evidence": [], "withheld": [], "data_gaps": [],
    }
    if not trace_result.get("target"):
        result["status"] = "insufficient_evidence"
        result["data_gaps"].append("No target was selected, so there is no selected path to explain.")
        return result
    if trace_result.get("target_found") is not True or not isinstance(path, list) or len(path) < 2:
        result["data_gaps"].append("No path to the requested target was returned within this trace's bounds. This does not establish that no path exists.")
        return result
    if not isinstance(max_records_per_step, int) or max_records_per_step < 1:
        raise ValueError("max_records_per_step must be a positive integer")

    edges = trace_result.get("edges") if isinstance(trace_result.get("edges"), list) else []
    for step, (source_address, destination_address) in enumerate(zip(path, path[1:]), start=1):
        matches = [edge for edge in edges if isinstance(edge, dict) and
                   ((edge.get("from") == source_address and edge.get("to") == destination_address) or
                    (edge.get("from") == destination_address and edge.get("to") == source_address))]
        selected = matches[:max_records_per_step]
        if not selected:
            result["withheld"].append({"id": f"path_step_{step}", "reason":
                                       "No returned provider transfer record supports this path step; the statement was withheld."})
            continue
        evidence_ids = []
        for edge in selected:
            evidence_id = f"E{len(result['evidence']) + 1}"
            evidence_ids.append(evidence_id)
            result["evidence"].append({
                "id": evidence_id, "type": "provider_trace_edge", "network": network,
                "tx_hash": edge.get("tx_hash"), "from_address": edge.get("from"),
                "to_address": edge.get("to"), "asset": edge.get("asset"), "amount": edge.get("amount"),
                "timestamp": edge.get("timestamp"), "block": edge.get("block"),
                "source": edge.get("source") or "unknown source", "retrieved_at": edge.get("retrieved_at"),
            })
        result["findings"].append({
            "id": f"path_step_{step}", "title": f"Observed path step {step}",
            "statement": (f"The bounded trace returned {len(matches)} transfer record(s) between "
                          f"{source_address} and {destination_address}. This describes returned value-movement records only."),
            "evidence_ids": evidence_ids,
        })
        if len(matches) > max_records_per_step:
            result["data_gaps"].append(f"Path step {step} shows {max_records_per_step} of {len(matches)} matching transfer records.")

    result["status"] = "ok" if result["findings"] and not result["withheld"] else (
        "partial" if result["findings"] else "insufficient_evidence")
    coverage = trace_result.get("data_coverage") or {}
    if coverage.get("status") != "COMPLETE" or trace_result.get("summary", {}).get("truncated") or trace_result.get("errors"):
        result["data_gaps"].append("Provider history coverage is partial, unknown, truncated, or errored; this path explanation covers only returned records.")
    return result

# Amounts at or below these are treated as dust for the asset (documented, conservative thresholds).
DUST = {"BTC": "0.00001", "LTC": "0.0001", "BCH": "0.00001", "DOGE": "1", "ETH": "0.00001", "BNB": "0.00001",
        "POL": "0.001", "MATIC": "0.001", "AVAX": "0.0001", "S": "0.001", "TRX": "1", "SOL": "0.0001",
        "USDT": "0.01", "USDC": "0.01", "DAI": "0.01"}

# Official contracts of widely impersonated tokens, from the issuers' published contract lists
# (tether.to "Supported protocols", Circle "USDC contract addresses", MakerDAO, WETH9, BitGo WBTC).
OFFICIAL_TOKENS = {
    "ethereum": {"USDT": {"0xdac17f958d2ee523a2206206994597c13d831ec7"}, "USDC": {"0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"},
                 "DAI": {"0x6b175474e89094c44da98b954eedeac495271d0f"}, "WETH": {"0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"},
                 "WBTC": {"0x2260fac5e5542a773aa44fbcfedf7c193bc2c599"}},
    "tron": {"USDT": {"TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"}},
    "bnb-smart-chain": {"USDT": {"0x55d398326f99059ff775485246999027b3197955"}},
    "polygon": {"USDT": {"0xc2132d05d31c914a87c6611c10748aeb04b58e8f"}},
}


def _amt(v):
    try:
        amount = Decimal(str(v))
        return amount if amount.is_finite() and amount >= 0 and -255 <= amount.adjusted() <= 255 else None
    except InvalidOperation:
        return None


def _dt(v):
    try:
        dt = datetime.fromisoformat(v)
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _instrument(t):
    token_id = t.get("token_id")
    return t.get("asset"), _identity(t.get("contract") or ""), str(token_id) if token_id is not None else ""


def _cp(t):
    return t.get("to_address") if t.get("direction") == "out" else t.get("from_address")


def _finding(id_, title, category, why, rule, txs, evidence, confidence, basis, alternatives, gaps):
    return {"id": id_, "title": title, "category": category, "why": why, "rule": rule,
            "supporting_transactions": list(dict.fromkeys(txs))[:25], "evidence": evidence[:25],
            "confidence": confidence, "confidence_basis": basis, "alternative_explanations": alternatives,
            "data_gaps": gaps}


def _history_complete(coverage: dict) -> bool | None:
    """A continuation or retrieval failure overrides a provider completeness flag."""
    if coverage.get("more_available") or coverage.get("next_cursor") or coverage.get("history_error"):
        return False
    value = coverage.get("complete_history")
    return value if isinstance(value, bool) else None


def analyse(transfers: list[dict], address: str, network: str, counterparty_labels: dict | None = None,
            coverage: dict | None = None, behaviour: dict | None = None, retrieved_at: str | None = None) -> dict:
    labels = counterparty_labels or {}
    coverage = coverage or {}
    rows = [t for t in transfers if t.get("direction") in ("in", "out", "self")
            and (t.get("network") or network) == network and t.get("tx_hash") and not is_unsettled(t)]
    gaps = []
    if _history_complete(coverage) is False and rows:
        gaps.append("Only part of the wallet's history was retrieved; earlier or later activity may change this finding.")
    if coverage.get("history_error"):
        gaps.append("History retrieval reported an error: " + str(coverage["history_error"]))
    if len(rows) < 10:
        gaps.append(f"Small sample ({len(rows)} transfers).")
    findings, checked = [], []

    def add(f):
        findings.append(f)

    # ---------------------------------------------------------------- section 20: tokens, dust, phishing
    checked.append("zero_value_transfers")
    zero = [t for t in rows if t.get("kind") == "token" and _amt(t.get("amount")) == 0]
    if zero:
        add(_finding("zero_value_transfers", "Zero-value token transfers", "token_phishing",
                     f"{len(zero)} token transfer(s) of exactly 0 involve this wallet. Zero-value transferFrom calls can be "
                     "made by anyone and are used to plant look-alike addresses in a victim's history.",
                     "Token transfer with amount = 0.", [t["tx_hash"] for t in zero],
                     [{"tx": t["tx_hash"], "direction": t["direction"], "counterparty": _cp(t), "asset": t.get("asset"),
                       "contract": t.get("contract"), "time": t.get("timestamp")} for t in zero],
                     "Medium", "The transfer amounts are exact on-chain values; intent cannot be determined from them.",
                     ["Some contracts emit zero-value transfer events during normal operation (e.g. approvals or claims)."], gaps))

    checked.append("address_poisoning")
    out = [t for t in rows if t.get("direction") == "out" and _positive_transfer(t) and _amt(t.get("amount"))]
    paid_to = {_identity(t["to_address"]) for t in out if t.get("to_address")}
    examples = {}
    for t in out:
        real = t.get("to_address")
        if real and (key := _key(real)):
            examples.setdefault(key, t)
    poison = []
    for t in rows:
        cp = _cp(t)
        if not cp or _identity(cp) in paid_to:
            continue
        payment = examples.get(_key(cp))
        if payment:
            poison.append({"tx": t["tx_hash"], "payment_tx": payment["tx_hash"], "lookalike": cp,
                           "resembles": payment["to_address"], "amount": t.get("amount"),
                           "asset": t.get("asset"), "direction": t.get("direction"), "time": t.get("timestamp")})
    if poison:
        small = any(_amt(p["amount"]) == 0 for p in poison)
        add(_finding("address_poisoning", "Look-alike (poisoning) addresses", "token_phishing",
                     f"{len({p['lookalike'] for p in poison})} counterparty address(es) share the first and last 4 characters "
                     "with another recipient of a positive outgoing transfer in this sample.",
                     "Counterparty with the same first 4 and last 4 characters as a different payment recipient in the retrieved sample.",
                     [p["tx"] for p in poison], poison, "High" if small else "Medium",
                     "Character similarity is observable. Payment order, motive and control are unproven.",
                     ["A shared address prefix or suffix may occur by chance or reflect a network format."],
                     gaps))

    checked.append("dust_transfers")
    dust = []
    for t in rows:
        limit = _amt(DUST.get((t.get("asset") or "").upper()))
        amount = _amt(t.get("amount"))
        if t.get("direction") == "in" and limit is not None and amount is not None and 0 < amount <= limit:
            dust.append({"tx": t["tx_hash"], "from": t.get("from_address"), "amount": t.get("amount"),
                         "asset": t.get("asset"), "time": t.get("timestamp")})
    dust = list({d["tx"]: d for d in dust}.values())
    if len(dust) >= 3:
        add(_finding("dust_transfers", "Repeated dust deposits", "token_phishing",
                     f"{len(dust)} incoming transfers at or below the dust threshold for their asset.",
                     "At least 3 incoming transfers with 0 < amount <= the asset's dust threshold "
                     f"({', '.join(f'{k} {v}' for k, v in sorted(DUST.items()))}).",
                     [d["tx"] for d in dust], dust, "Low",
                     "Small amounts alone are weak evidence; dusting is used for tracking, spam and phishing.",
                     ["Exchange sweeps, faucets, airdrops and UTXO change can produce tiny amounts."], gaps))

    checked.append("token_spoofing")
    official = OFFICIAL_TOKENS.get(network, {})
    spoof = []
    for t in rows:
        sym = (t.get("asset") or "").upper()
        contract = t.get("contract") or ""
        known = official.get(sym)
        if t.get("kind") == "token" and known and contract and _identity(contract) not in {_identity(k) for k in known}:
            spoof.append({"tx": t["tx_hash"], "symbol": sym, "contract": contract, "official_contract": sorted(known)[0],
                          "direction": t.get("direction"), "amount": t.get("amount")})
    if spoof:
        add(_finding("token_spoofing", "Token symbol does not match the official contract", "token_phishing",
                     f"{len(spoof)} transfer(s) use a well-known symbol ({', '.join(sorted({s['symbol'] for s in spoof}))}) "
                     "from a contract that is not the issuer's official contract on this network.",
                     "Token symbol equals a listed stablecoin/wrapped asset but the contract differs from the issuer's published contract.",
                     [s["tx"] for s in spoof], spoof, "Medium",
                     "Contract comparison against the issuer's published list for this network.",
                     ["Bridged or legacy versions of a token can legitimately use the same symbol with another contract."], gaps))

    checked.append("unsolicited_tokens")
    sent_contracts = {_identity(t.get("contract") or "") for t in rows if t.get("direction") == "out" and t.get("kind") == "token"}
    official_all = {_identity(c) for cs in official.values() for c in cs}
    unsolicited = defaultdict(list)
    for t in rows:
        c = _identity(t.get("contract") or "")
        if t.get("kind") == "token" and t.get("direction") == "in" and c and c not in sent_contracts and c not in official_all:
            unsolicited[c].append(t)
    if len(unsolicited) >= 3:
        ev = [{"contract": c, "symbol": ts[0].get("asset"), "transfers": len(ts), "first_tx": ts[0]["tx_hash"]}
              for c, ts in list(unsolicited.items())[:25]]
        add(_finding("unsolicited_tokens", "Unknown tokens received and never moved", "token_phishing",
                     f"The wallet received {len(unsolicited)} different unknown tokens it never sent onward.",
                     "At least 3 distinct non-official token contracts received and never sent by the wallet.",
                     [e["first_tx"] for e in ev], ev, "Low",
                     "Unknown does not mean malicious; this lists tokens worth checking before anyone interacts with them.",
                     ["Airdrops, rewards and promotional tokens are common and often harmless."], gaps))

    # ---------------------------------------------------------------- section 21: investigation assistant

    checked.append("exchange_deposits")
    ex = [{"tx": t["tx_hash"], "exchange_address": t.get("to_address"), "labels": [l["label"] for l in labels.get(t.get("to_address"), [])],
           "amount": t.get("amount"), "asset": t.get("asset"), "time": t.get("timestamp")}
          for t in out if any(l.get("category") == "exchange" for l in labels.get(t.get("to_address"), []))]
    if ex:
        add(_finding("exchange_deposits", "Funds sent to labelled exchange addresses", "assistant",
                     f"{len(ex)} outgoing transfer(s) went to addresses labelled as exchanges. Exchanges may hold KYC records "
                     "for the depositing account.", "Outgoing transfer to a counterparty with an 'exchange' label.",
                     [e["tx"] for e in ex], ex, "Medium",
                     "Depends on the label's source and classification (shown in Address labels).",
                     ["Normal exchange use.", "The label may identify an exchange hot wallet rather than a deposit address."], gaps))

    checked.append("mixer_interaction")
    mix = [{"tx": t["tx_hash"], "counterparty": _cp(t), "direction": t.get("direction"),
            "labels": [l["label"] for l in labels.get(_cp(t), [])], "amount": t.get("amount"), "asset": t.get("asset")}
           for t in rows if _positive_transfer(t) and any(l.get("category") == "mixer" for l in labels.get(_cp(t), []))]
    if mix:
        add(_finding("mixer_interaction", "Interaction with labelled mixer addresses", "assistant",
                     f"{len(mix)} transfer(s) with addresses labelled as mixers.", "Counterparty with a 'mixer' label.",
                     [m["tx"] for m in mix], mix, "Medium",
                     "Depends on the label's source and classification.",
                     ["Privacy use without illicit purpose.", "Mislabelled or shared contract address."], gaps))

    checked.append("repeated_transfers")
    rep = defaultdict(dict)
    for t in out:
        if t.get("to_address") and t.get("asset"):
            rep[(_identity(t["to_address"]), _instrument(t), _amt(t["amount"]))][t["tx_hash"]] = None
    repeated = [{"to": to, "asset": asset, "contract": contract or None, "token_id": token_id or None,
                 "amount": str(amount), "times": len(hashes), "txs": list(hashes)[:10]}
                for (to, (asset, contract, token_id), amount), hashes in
                sorted(rep.items(), key=lambda pair: -len(pair[1]))[:10] if len(hashes) >= 3]
    if repeated:
        add(_finding("repeated_transfers", "Identical amounts sent repeatedly to the same address", "assistant",
                     f"{len(repeated)} recipient(s) received the same amount at least 3 times.",
                     "Same recipient, asset and exact amount in at least 3 outgoing transfers.",
                     [h for r in repeated for h in r["txs"]], repeated, "Low",
                     "Exact amount matching on retrieved transfers.",
                     ["Salaries, subscriptions, loan repayments or automated payouts."], gaps))

    checked.append("repeated_payout_ratio")
    groups = defaultdict(list)
    for t in out:
        if _amt(t.get("amount")):
            groups[t["tx_hash"]].append(t)
    # Also group single-recipient transfers sent within 10 minutes of each other.
    dated = sorted((t for t in out if _dt(t.get("timestamp"))), key=lambda t: _dt(t["timestamp"]))
    window, start = [], None
    for t in dated + [None]:
        ts = _dt(t["timestamp"]) if t else None
        if t and start and ts - start <= timedelta(minutes=10) and _instrument(t) == _instrument(window[0]):
            window.append(t)
            continue
        if len(window) == 2 and window[0]["tx_hash"] != window[1]["tx_hash"]:
            groups["window:" + window[0]["tx_hash"]] = list(window)
        window, start = ([t], ts) if t else ([], None)
    ratios = defaultdict(list)
    for key, g in groups.items():
        if len(g) != 2 or not all(t.get("asset") and t.get("to_address") for t in g):
            continue
        if _instrument(g[0]) != _instrument(g[1]) or _identity(g[0]["to_address"]) == _identity(g[1]["to_address"]):
            continue
        a, b = sorted(g, key=lambda t: -_amt(t["amount"]))
        total = _amt(a["amount"]) + _amt(b["amount"])
        share = round(_amt(a["amount"]) / total * 100)
        ratios[share, _instrument(a)].append({"txs": [a["tx_hash"], b["tx_hash"]], "larger_to": a.get("to_address"),
                              "smaller_to": b.get("to_address"), "split": f"{share}/{100 - share}", "asset": a.get("asset")})
    payout = [x for (share, _), xs in ratios.items() if len(xs) >= 3 and share < 100 for x in xs]
    if payout:
        splits = sorted({p["split"] for p in payout})
        add(_finding("repeated_payout_ratio", "Repeated payout split ratio", "assistant",
                     f"Outgoing funds were split two ways in the same proportion ({', '.join(splits)}) at least 3 times. "
                     "Fixed splits are typical of profit-sharing between operators and collaborators (e.g. drainer kits).",
                     "Two-recipient splits (same transaction, or two transfers within 10 minutes) with the same rounded percentage "
                     "share, at least 3 times.", [h for p in payout for h in p["txs"]], payout, "Medium",
                     "Exact amounts; the percentage is rounded to whole numbers.",
                     ["Fee splitting by a legitimate service or payment processor.", "Coincidental rounding."], gaps))

    checked.append("possible_laundering_path")
    triggered = set((behaviour or {}).get("triggered", []))
    outward_mix = [m for m in mix if m["direction"] == "out"]
    if "possible_layering" in triggered and (ex or outward_mix):
        add(_finding("possible_laundering_path", "Possible laundering path", "assistant",
                     "Rapid movement and splitting were both observed, and funds reached labelled exchange or mixer addresses.",
                     "Behaviour indicator 'possible_layering' triggered AND an outgoing payment to an exchange or mixer counterparty.",
                     [e["tx"] for e in ex][:10] + [m["tx"] for m in outward_mix][:10], (ex[:10] + outward_mix[:10]), "Low",
                     "Combination of patterns; each can have a legitimate explanation.",
                     ["Active trading, market making or treasury management."], gaps))

    return attach_evidence({"methodology_version": METHODOLOGY, "notice": NOTICE, "engine": ENGINE, "findings": findings,
                            "checked": checked, "finding_count": len(findings)}, rows, network, coverage, retrieved_at)


def _evidence_gap_guidance(coverage: dict, transfer_count: int) -> tuple[list[dict], list[dict]]:
    """Return deterministic follow-up actions, each linked to a concrete evidence gap.

    Provider error text and opaque cursors are deliberately not copied into this public response.
    """
    gaps, steps = [], []

    def add(gap_id: str, missing: str, observed: str, step_id: str, action: str):
        gaps.append({"id": gap_id, "missing": missing, "observed": observed})
        steps.append({"id": step_id, "action": action, "evidence_gap_ids": [gap_id]})

    if coverage.get("history_error"):
        add(
            "history_retrieval_error",
            "A successful, source-attributed address-history response.",
            "The provider reported a history retrieval error.",
            "retry_history_with_configured_source",
            "Retry the history request or select another already configured provider; preserve the source and retrieval time for any returned records.",
        )

    if (coverage.get("more_available") or coverage.get("next_cursor")
            or (coverage.get("complete_history") is False and not coverage.get("history_error"))):
        add(
            "history_coverage_incomplete",
            "Remaining address-history pages or independent evidence that the chosen time window is complete.",
            "The provider marked history incomplete or indicated additional pages.",
            "retrieve_remaining_history",
            "Retrieve the remaining history pages with the provider cursor and retain their source and retrieval provenance.",
        )
    elif coverage.get("complete_history") is None and not coverage.get("history_error"):
        add(
            "history_coverage_unverified",
            "Provider evidence describing the history boundary or an independently verified time window.",
            "The response did not verify whether the retrieved history is complete.",
            "verify_history_boundary",
            "Check the provider's history boundary or define and record a bounded time window before drawing completeness conclusions.",
        )

    if transfer_count == 0 and not coverage.get("history_error"):
        add(
            "no_transfer_records",
            "A provider-verified query for the selected network, address, and investigation time window.",
            "No transfer records were returned; this alone does not establish that the address had no activity.",
            "verify_empty_history_scope",
            "Verify the network and address, then repeat the provider-backed history query for the intended time window.",
        )
    elif 0 < transfer_count < 10:
        add(
            "limited_transfer_sample",
            "A broader, investigation-relevant transfer sample for temporal or repeated-pattern assessment.",
            f"Only {transfer_count} transfer record(s) were analyzed.",
            "broaden_transfer_sample",
            "Retrieve a broader relevant history sample before interpreting the prevalence or persistence of observed patterns.",
        )

    return gaps, steps


def attach_evidence(result: dict, rows: list[dict], network: str, coverage: dict, retrieved_at: str | None) -> dict:
    """Map every statement to evidence records (ID, chain, transaction, provider/source, retrieval time, coverage).

    A finding whose supporting transactions are not in the retrieved data is withheld rather than shown: the
    assistant never states anything it cannot point to.
    """
    from app.chains.base import now_iso

    if retrieved_at:
        when, basis = retrieved_at, "time the history was retrieved"
    else:
        when, basis = now_iso(), "analysis time, in the same request as the history retrieval"
    register, by_tx = [], {}
    for t in rows:
        h = t.get("tx_hash")
        if not h or h in by_tx or (t.get("network") or network) != network:
            continue
        by_tx[h] = f"E{len(register) + 1}"
        register.append({"id": by_tx[h], "network": t.get("network") or network, "tx_hash": h,
                         "block": t.get("block"), "timestamp": t.get("timestamp"),
                         "source": t.get("source") or "unknown source", "retrieved_at": when})
    cov = {"transfers_analysed": len(rows), "complete_history": _history_complete(coverage),
           "more_available": bool(coverage.get("more_available") or coverage.get("next_cursor")),
           "history_error": coverage.get("history_error"), "sources": coverage.get("sources") or
           sorted({e["source"] for e in register})}
    supported, withheld = [], []
    for f in result["findings"]:
        references = dict.fromkeys(f.get("supporting_transactions", []))
        for item in f.get("evidence", []):
            for field in ("tx", "first_tx", "payment_tx"):
                if field in item:
                    references[item[field]] = None
            references.update(dict.fromkeys(item.get("txs", [])))
        if not references or any(h not in by_tx for h in references):
            withheld.append({"id": f["id"], "title": f["title"],
                             "reason": "The statement is withheld because its transaction references are missing or incomplete."})
            continue
        ids = [by_tx[h] for h in references]
        f["supporting_transactions"] = list(references)
        f["evidence_ids"] = ids
        f["provenance"] = {"network": network, "sources": sorted({register[int(i[1:]) - 1]["source"] for i in ids}),
                           "retrieved_at": when, "coverage": cov}
        supported.append(f)
    if not rows and coverage.get("history_error"):
        status = "provider_failure"
        status_note = "The data source failed, so no statement can be made. This is not a clean result."
    elif not rows:
        status, status_note = "no_evidence", "No transfers were retrieved, so no statement can be made."
    else:
        status, status_note = "ok", ""
    used = {i for f in supported for i in f["evidence_ids"]}
    evidence_gaps, next_steps = _evidence_gap_guidance(cov, len(rows))
    result.update(findings=supported, finding_count=len(supported), withheld=withheld, status=status,
                  status_note=status_note, coverage=cov, retrieved_at=when, retrieved_at_basis=basis,
                  evidence=[e for e in register if e["id"] in used], evidence_gaps=evidence_gaps,
                  next_steps=next_steps)
    return result
