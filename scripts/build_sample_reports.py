#!/usr/bin/env python3
"""Build the public sample reports from invented data with the real report code (roadmap S12.17.06).

python scripts/build_sample_reports.py [FOLDER]        (default: frontend/samples)

The case is written to a temporary database through the same functions that the application uses, so a sample shows what a real report shows.
Nothing in it exists: addresses and transaction hashes spell the word SAMPLE in hexadecimal, names say that they are invented, and no
provider is asked. The files are committed; build them again when the report changes.
"""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = "SAMPLE, NOT A REAL CASE"
ME = {"id": "sample-investigator", "email": "investigator@sample.invalid", "display_name": "Sample investigator", "role": "investigator", "tenant_id": "default", "is_active": True}


def wallet(n: int) -> str:
    return "0x" + f"SAMPLE-WALLET-{n:04d}".encode().hex() + "0000"


def tx(n: int) -> str:
    return "0x" + f"SAMPLE-TRANSACTION-{n:013d}".encode().hex()


def _flow(edges, names):
    return {"kind": "trace", "nodes": [{"address": wallet(n), "network": "ethereum", "name": name} for n, name in names.items()],
            "edges": [{"from": wallet(a), "to": wallet(b), "tx_hash": tx(t), "asset": asset, "amount": amount, "timestamp": at} for a, b, t, asset, amount, at in edges]}


def _exchange(asset, amount, share, n):
    return {"available": True, "categories": [{"category": "exchange", "entities": [{"entity": "Sample Exchange (invented)", "received": [{"asset": asset, "amount": amount, "share_of_sent": share}], "addresses": [{"address": wallet(n)}]}]}]}


CASES = {
    "approval-phishing": {
        "title": "Approval phishing (invented sample)", "summary": "A person signs a token approval on a false website and loses 2.50 ETH.",
        "description": "Invented sample. A victim signed an approval on a false website and lost 2.50 ETH. The money was followed to a deposit address of an invented exchange. One branch could not be followed.",
        "facts": [("fact", "The client sent no payment. 2.50 ETH left the wallet four minutes after a token approval was signed."), ("fact", "1.80 ETH arrived at a deposit address that the invented exchange labels as its own."),
                  ("automated", "Money left the second wallet within minutes of arriving."), ("unverified", "The false website used the name of a known wallet program, says the client."),
                  ("hypothesis", "The same group may have made other false websites."), ("conclusion", "The pattern fits approval phishing. Who controls the wallets is not known.")],
        "losses": [{"occurred_on": "2026-01-15", "asset": "ETH", "basis": "confirmed", "amount": "2.5", "network": "ethereum", "tx_hash": tx(1)}],
        "flow": _flow([(1, 2, 1, "ETH", "2.50", "2026-01-15T14:02:00Z"), (2, 3, 2, "ETH", "2.38", "2026-01-15T14:09:00Z"), (3, 4, 3, "ETH", "1.80", "2026-01-15T14:31:00Z"), (3, 5, 4, "ETH", "0.56", "2026-01-15T14:33:00Z")],
                      {1: "Victim (invented)", 2: "First receiver (invented)", 3: "Second wallet (invented)", 4: "Sample Exchange deposit (invented)", 5: "Not followed further (invented)"}),
        "trace": {"addresses": 5, "transfers": 4, "truncated": True, "coverage_status": "PARTIAL"}, "destinations": _exchange("ETH", "1.80", 72, 4),
        "decision": ("Refer to law enforcement / authority", "The exchange deposit can lead to an account. The branch that was not followed is named in the report.")},
    "investment-scam": {
        "title": "Investment scam with missing records (invented sample)", "summary": "Payments over several weeks. Some amounts are estimated or unknown, and the report says so.",
        "description": "Invented sample. A person paid into a false investment site several times. Not every payment can be proved.",
        "facts": [("fact", "Two payments of 4,000 and 6,500 USDT went to the same wallet."), ("unverified", "The client reports a third payment and has no transaction for it."),
                  ("automated", "Four wallets sent money to this wallet in one day."), ("conclusion", "The records are not complete enough to say where all the money went.")],
        "losses": [{"occurred_on": "2026-02-02", "asset": "USDT", "basis": "confirmed", "amount": "4000", "network": "ethereum", "tx_hash": tx(11)}, {"occurred_on": "2026-02-10", "asset": "USDT", "basis": "confirmed", "amount": "6500", "network": "ethereum", "tx_hash": tx(12)},
                   {"occurred_on": "2026-02-20", "asset": "USDT", "basis": "estimated", "amount": "3000", "basis_note": "The client's own estimate"}, {"occurred_on": "2026-02-25", "asset": "USDT", "basis": "unknown", "basis_note": "Paid through another person"}],
        "flow": _flow([(11, 12, 11, "USDT", "4000", "2026-02-02T09:00:00Z"), (11, 12, 12, "USDT", "6500", "2026-02-10T09:00:00Z"), (12, 13, 13, "USDT", "10000", "2026-02-11T10:00:00Z")],
                      {11: "Client (invented)", 12: "Collecting wallet (invented)", 13: "Next wallet (invented)"}),
        "trace": {"addresses": 3, "transfers": 3, "truncated": False, "coverage_status": "PARTIAL"}, "destinations": {"available": False},
        "decision": ("Insufficient information", "Two payments are proved. The rest needs records from the client's bank.")},
}


def build(folder: Path) -> dict:
    """Write all samples to the folder. Uses the database named by AMLPRO_CASES_DB_PATH, which must be a throwaway one."""
    from app import case_client_explanation, case_losses, case_management as cm, case_report
    from app.case_report_html import report_html
    from app.db import connect
    from app.intel import workspace
    from app.report_signing import recompute_content_hash
    cm.initialize_case_store()
    folder.mkdir(parents=True, exist_ok=True)
    index = []
    for number, (name, c) in enumerate(CASES.items(), 1):
        first = c["flow"]["edges"][0]
        cid = cm.create_case(cm.CaseCreate(title=c["title"], description=c["description"], network="ethereum", subject_address=first["to"], priority="high"), ME)["id"]
        for kind, body in c["facts"]:
            case_report.add_finding(cid, case_report.FindingIn(kind=kind, body=body), ME)
        for loss in c["losses"]:
            case_losses.add_loss(cid, case_losses.LossIn(**loss), ME)
        for edge in c["flow"]["edges"]:
            case_report.add_link(cid, case_report.LinkIn(kind="transaction", network="ethereum", reference=edge["tx_hash"], note=f"{edge['amount']} {edge['asset']} (invented)"), ME)
        inv = workspace.save_investigation(workspace.InvestigationIn(title="Trace of the money (invented)", network="ethereum", address=first["to"], graph=c["flow"],
                                                                      snapshot={"trace_summary": c["trace"], "destinations": c["destinations"]}), ME)
        case_report.add_link(cid, case_report.LinkIn(kind="investigation", reference=inv["id"]), ME)
        case_report.append_decision(cid, case_report.DecisionIn(decision=c["decision"][0], rationale=c["decision"][1]), ME)
        with connect() as db:
            report = case_report.build_report(db, cid, ME)
            client = case_client_explanation.build(db, cid, ME)["draft"]
        say = lambda text: text.replace(cid, f"SAMPLE-CASE-{number}").replace(inv["id"], f"SAMPLE-INVESTIGATION-{number}")  # noqa: E731
        report = json.loads(say(json.dumps(report, default=str))) | {"sample": SAMPLE, "report_id": f"SAMPLE-REPORT-{number}"}
        report["content_sha256"] = recompute_content_hash(report)
        report["signature"] = {"status": "unsigned", "note": "Samples are not signed."}
        files = {"pdf": case_report.report_pdf(report), "html": report_html(report), "json": (json.dumps(report, indent=2) + "\n").encode(),
                 "txt": (SAMPLE + "\n\n" + say(client).split("\n", 2)[2] + "\n\n" + SAMPLE + "\n").encode()}
        for kind, data in files.items():
            (folder / f"{name}.{kind}").write_bytes(data)
        index.append({"name": name, "title": c["title"], "summary": c["summary"], "files": [{"file": f"{name}.{k}", "kind": k, "bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()} for k, v in files.items()]})
    out = {"notice": SAMPLE, "built_on": cm.utc_now()[:10], "samples": index}
    (folder / "index.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(AMLPRO_CASES_DB_PATH=str(Path(tmp) / "sample.sqlite3"), ENVIRONMENT="development")
        sys.path.insert(0, str(ROOT / "backend"))
        done = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "frontend" / "samples")
        print("\n".join(f"{f['file']}: {f['bytes']:,} bytes" for s in done["samples"] for f in s["files"]))
