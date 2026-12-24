"""Source confidence (S4.7.01) and transfer restriction indicators (S4.11.01).

Both only re-read what contract_forensics already collected. Neither calls a provider or simulates a trade.
"""
import re

from app.intel.asset_registry import issuer_asset_records

# Weakest last, so the overall level of a proxy and its implementation is the later one.
LEVELS = ("verified_full", "verified_partial", "verified_unspecified", "bytecode_only", "unknown")
LEVEL_LABELS = {"verified_full": "Verified source, full match", "verified_partial": "Verified source, partial match",
                "verified_unspecified": "Verified source, match type not reported", "bytecode_only": "Bytecode only",
                "unknown": "Unknown"}
CONFIDENCE_LIMITS = ("This is what the block explorer reports; AMLPro did not recompile the code. A verified match is not "
                     "an audit and does not show what the code does or who controls it. A proxy's code can be replaced later.")

INDICATORS = {"blacklist": "Accounts can be blacklisted or frozen", "pause": "Transfers can be paused",
              "fees_limits": "Fees or transfer limits can be changed", "trading_switch": "Trading can be switched on or off",
              "transfer_rules": "Rules on who may transfer can be changed"}
# Names of state-changing functions in a verified ABI. The first matching rule wins.
NAME_RULES = (
    ("trading_switch", re.compile(r"^(enable|disable|open|start|stop|pause|resume|set)\w*(trading|swapenabled|transfersenabled)", re.I)),
    ("fees_limits", re.compile(r"^(set|update|change|reduce|remove|enable|disable|exclude|include)\w*"
                               r"(fee|tax|maxtx|maxwallet|maxtransaction|limit|cooldown)|^setparams$", re.I)),
    ("transfer_rules", re.compile(r"^(set|add|remove|del|update|exclude|include)\w*"
                                  r"(whitelist|allowlist|bots?$|snipers?$|transferrestriction|restricted|transferable)", re.I)),
)
NO_SIMULATION = ("No buy, sell or transfer was simulated: no free source for that is connected, so whether this token can "
                 "be sold right now is unknown.")


def _grade(target: dict) -> tuple[str, str]:
    where = f"{target['role'].capitalize()} {target['address']}"
    flags = target.get("match_flags") or {}
    if target["basis"] == "verified ABI" and flags.get("is_changed_bytecode") is not True:
        if flags.get("is_partially_verified") is True:
            return "verified_partial", f"{where}: the explorer reports a partial source match."
        if flags.get("is_fully_verified") is True or flags.get("is_partially_verified") is False:
            return "verified_full", f"{where}: the explorer reports a full source match."
        return "verified_unspecified", f"{where}: the explorer reports it as verified without saying full or partial."
    if target.get("code_read"):
        why = ("the explorer reports the code changed after verification." if flags.get("is_changed_bytecode") is True
               else target.get("note") or "no verified source was returned.")
        return "bytecode_only", f"{where}: bytecode only, {why}"
    return "unknown", f"{where}: neither verified source nor bytecode could be read."


def source_confidence(targets: list[dict], proxy_known: bool) -> dict:
    graded = [_grade(t) for t in targets]
    levels = [level for level, _ in graded] + ([] if proxy_known else ["unknown"])
    reasons = [reason for _, reason in graded]
    if not proxy_known:
        reasons.append("Which code actually runs could not be established (proxy check or implementation missing).")
    level = max(levels, key=LEVELS.index) if levels else "unknown"
    return {"level": level, "label": LEVEL_LABELS[level], "reasons": reasons, "limits": CONFIDENCE_LIMITS}


def _issuer_note(network: str, address: str) -> str | None:
    try:
        record = next((r for r in issuer_asset_records()
                       if r["network"] == network and r["identifier"].lower() == address.lower()), None)
    except (OSError, ValueError, KeyError, TypeError):
        return "The list of issuer-listed tokens could not be read, so it was not checked."
    if not record:
        return None
    return (f"Issuer-listed token: {record['symbol']} by {record['issuer']}. Issuers keep controls like these for legal and "
            "security reasons, so they are expected here and do not by themselves point to a honeypot. The issuer can still "
            "use them.")


def restriction_indicators(network: str, address: str, controls: list[dict], targets: list[dict],
                           proxy_known: bool) -> dict:
    exhaustive = proxy_known and bool(targets) and all(t["basis"] == "verified ABI" and t["complete"] for t in targets)
    found = {key: [] for key in INDICATORS}
    for row in controls:  # blacklist and pause also come from bytecode selectors, as in the controls above
        if row["control"] in ("blacklist", "pause"):
            for f in row["functions"]:
                name = f["signature"].split("(")[0]
                key = "trading_switch" if row["control"] == "pause" and NAME_RULES[0][1].search(name) else row["control"]
                found[key].append(f["signature"])
    for target in targets:
        for signature in target.get("state_changing", ()):
            name = signature.split("(")[0]
            key = next((k for k, rule in NAME_RULES if rule.search(name)), None)
            if key and signature not in found[key]:
                found[key].append(signature)
    status_of = {row["control"]: row["status"] for row in controls}
    rows = []
    for key, label in INDICATORS.items():
        ruled = exhaustive and status_of.get(key) != "unknown"  # a read-only getter hint keeps a control unknown
        status = "found" if found[key] else "not_found" if ruled else "unknown"
        rows.append({"indicator": key, "label": label, "status": status, "functions": found[key][:8]})
    statuses = {r["status"] for r in rows}
    return {"state": "found" if "found" in statuses else "none_found" if statuses == {"not_found"} else "unknown",
            "rows": rows, "issuer_note": _issuer_note(network, address), "simulation": NO_SIMULATION,
            "note": "These are indicators, not proof of a honeypot. They apply if this contract is a token. Function names "
                    "do not show who may call them or whether they are in use. No indicator found is not a clearance."}
