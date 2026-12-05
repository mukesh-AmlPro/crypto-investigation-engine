"""Run bounded read-only checks against AMLPro's default public chain sources."""
import asyncio
import json
import os
from pathlib import Path

from app.chains.health import check_all

# The 12 networks in AMLPro's core target architecture (master execution plan).
CORE_NETWORKS = (
    "ethereum", "bitcoin", "tron", "bnb-smart-chain", "polygon", "solana",
    "arbitrum-one", "base", "optimism", "avalanche-c", "xrp-ledger", "litecoin",
)


def _detail(item: dict) -> str:
    checks = item.get("checks") or {}
    failing = {k: v for k, v in checks.items() if v != "ok"}
    text = ", ".join(f"{k}={v}" for k, v in failing.items())
    if item.get("error") and str(item["error"]) not in text:
        text = f"{text}; error={item['error']}" if text else f"error={item['error']}"
    return " ".join(str(text).split())[:220]


def main() -> None:
    results = asyncio.run(check_all(deep=True))
    payload = {
        "scope": "read-only checks against default public sources; no owner API keys or private provider configuration",
        "networks_checked": len(results),
        "networks": results,
    }
    Path("network-health.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "| Network | Status | Latest block | Balance | History |",
        "|---|---|---:|---|---|",
    ]
    for item in results:
        checks = item.get("checks") or {}
        lines.append(
            f"| {item['network']} | {item['status']} | {item.get('latest_block') or '—'} "
            f"| {checks.get('balance', 'not checked')} | {checks.get('history', 'not checked')} |"
        )
    summary = "\n".join([
        "## AMLPro live network verification",
        "",
        f"Checked {len(results)} networks against default public sources.",
        "",
        "This is an informational connectivity/capability snapshot, not proof of complete historical coverage.",
        "PARTIAL, DEGRADED and OFFLINE results are retained as evidence; the workflow does not relabel them as LIVE.",
        "",
        *lines,
        "",
    ])
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as output:
            output.write(summary)

    # Also print the evidence to the job log: artifacts and step summaries are not
    # reachable from every review environment, the log is.
    by_network = {item["network"]: item for item in results}
    print("NETWORK              CORE  STATUS       LATEST BLOCK    LATENCY  NON-OK CHECKS")
    for item in results:
        core = "yes" if item["network"] in CORE_NETWORKS else "-"
        latency = f"{item.get('latency_ms')}ms" if item.get("latency_ms") is not None else "-"
        print(f"{item['network']:<20} {core:<5} {item['status']:<12} {str(item.get('latest_block') or '-'):<15} "
              f"{latency:<8} {_detail(item) or '-'}")
    core_live = [n for n in CORE_NETWORKS if (by_network.get(n) or {}).get("status") == "LIVE"]
    print(f"{len(core_live)}/{len(CORE_NETWORKS)} core target networks reported LIVE: {', '.join(core_live) or 'none'}.")
    not_live = [f"{n}={(by_network.get(n) or {}).get('status', 'NOT CHECKED')}" for n in CORE_NETWORKS if n not in core_live]
    if not_live:
        print("Core networks not LIVE: " + ", ".join(not_live))

    live = sum(item["status"] == "LIVE" for item in results)
    print(f"{live}/{len(results)} networks reported LIVE against default public sources.")
    print("Detailed per-network evidence saved to network-health.json.")


if __name__ == "__main__":
    main()
