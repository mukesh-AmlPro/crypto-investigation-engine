"""KYT screening report export (roadmap S7.21.07).

An investigator downloads one of their own saved screenings (an address screening, a transaction screening, or a
deposit or withdrawal screening) as a report, in PDF, JSON or CSV. The report is built only from saved records: nothing is
screened again and no provider is called. It holds:

- the saved result exactly as it was at screening time, with its reasons, data gaps, methodology version, sanctions list
  snapshot and (for deposits and withdrawals) the review policy version;
- the analyst reviews (dispositions) of the same address or transaction that the investigator may see, each marked as
  recorded before or after the screening;
- the investigator's recorded decisions on this screening (S7.21.08/.09) with their four-eyes approval state;
- what the saved result covers (S7.21.05): a finding, a complete no direct match, a partial check, an unfinished check
  or an unrecognised value, stated first among the limits so that unknown never reads as low risk;
- the scope and limits: a screening result is a lead to review, not proof; no direct match does not mean low risk; an
  incomplete check says what was not read.

The report states a SHA-256 of its own content (computed with that field empty) so a recipient can check it was not
changed. Downloads need a plan that allows them (owner decision 2026-12-19) and every download is an audit record;
when the audit record cannot be written, nothing is downloaded.
"""
import csv
import io
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response

from app import audit
from app.chains.base import safe_cell
from app.db import connect
from app.entitlements import download_user, require_report
from app.intel import result_coverage, screening_queue, transaction_screenings, transfer_screenings

router = APIRouter(tags=["Address screening"])

REPORT_VERSION = "kyt-report-5"
TITLE = "AMLPro KYT screening report"
GENERAL_LIMITS = [
    "A screening result is a lead to review, not proof. It does not establish ownership, control or intent.",
    "No direct match does not mean low risk. It means no match was found in the data AMLPro held at screening time.",
    "The result is as saved at screening time. Sanctions lists and labelled intelligence may have changed since then.",
    "Analyst reviews are the investigator's own decisions; they do not change sanctions facts or the screening result.",
]
INCOMPLETE = "The address's transactions were not read in this screening, so exposure through its transfers is not covered."
TABLES = {"address": "screening_results", "transaction": "transaction_screenings",
          "deposit": "transfer_screenings", "withdrawal": "transfer_screenings"}


def _saved(db, kind: str, screening_id: str, user: dict):
    """The investigator's own saved record of this kind, or None. Other users' records answer like missing ones."""
    {"address": screening_queue, "transaction": transaction_screenings}.get(kind, transfer_screenings).ensure_schema(db)
    owner = (screening_id, str(user.get("tenant_id") or "default"), str(user["id"]))
    row = db.execute(f"SELECT * FROM {TABLES[kind]} WHERE id=? AND tenant_id=? AND user_id=?", owner).fetchone()
    if row is not None and kind in ("deposit", "withdrawal") and row["direction"] != kind:
        return None
    return row


def screening_section(kind: str, row) -> tuple[dict, list[str], tuple[str, str]]:
    """The saved screening as report fields, its extra limits, and the review subject (subject_type, subject_id)."""
    base = {"kind": kind, "id": row["id"], "network": row["network"], "screened_at": row["created_at"],
            "result": row["status"], "reasons": json.loads(row["reasons_json"]),
            "methodology_version": row["methodology_version"],
            "sanctions_snapshot_id": row["sanctions_snapshot_id"] or (
                "no shared OFAC snapshot recorded" if kind in ("transaction", "deposit") else "none synced at screening time")}
    limits = []
    check = json.loads((row["check_json"] if "check_json" in row.keys() else None) or "null")
    if check:
        base["check"] = check
        limits.append("The score is a triage aid, not a probability. " + check["disclaimer"])
        if "exposure" in check:
            limits.append(check["exposure"]["basis_note"] + " " + check["exposure"]["note"])
    if kind == "address":
        complete = bool(row["complete"])
        base.update({"address": row["address"], "transactions_read": complete, "data_gaps": json.loads(row["gaps_json"]),
                     "coverage": result_coverage.coverage(row["status"], transactions_read=complete)})
        limits.append(base["coverage"]["statement"])
        if not complete:
            limits.append(INCOMPLETE)
        if base["data_gaps"]:
            limits.append("Data gaps at screening time are listed with the screening.")
        return base, limits, ("address", row["address"])
    if kind == "transaction":
        participants = json.loads(row["participants_json"])
        base.update({"tx_hash": row["tx_hash"], "participants": participants, "result_counts": json.loads(row["counts_json"]),
                     "participant_limit_reached": bool(row["participants_truncated"]),
                     "invalid_participants": row["invalid_count"], "transaction_source": row["transaction_source"],
                     "coverage": result_coverage.coverage(row["status"])})
        limits.append(base["coverage"]["statement"])
        limits.append(transaction_screenings.SCOPE)
        if row["participants_truncated"]:
            limits.append("The participant limit was reached, so some participants were not screened.")
        if row["invalid_count"]:
            limits.append(f"{row['invalid_count']} participant value(s) were not valid addresses and were not screened.")
        if len(participants) >= transaction_screenings.MAX_PARTICIPANTS_STORED:
            limits.append(f"Only the first {transaction_screenings.MAX_PARTICIPANTS_STORED} participant results were "
                          "saved with the screening.")
        return base, limits, ("transaction", row["tx_hash"])
    base.update({"address": row["address"], "tx_hash": row["tx_hash"], "review_required": bool(row["review_required"]),
                 "screened_addresses": json.loads(row["screened_json"]), "received": json.loads(row["received_json"]),
                 "policy_version": row["policy_version"], "coverage": result_coverage.coverage(row["status"])})
    limits.append(base["coverage"]["statement"])
    limits.append(transfer_screenings.DEPOSIT_SCOPE if kind == "deposit" else transfer_screenings.WITHDRAWAL_SCOPE)
    limits.append(transfer_screenings.NOTE)
    if kind == "deposit" and row["truncated"]:
        limits.append(f"More than {transfer_screenings.MAX_SOURCES} senders were found, so some senders were not screened.")
    if not base["review_required"]:
        limits.append("'No review required' is not clearance.")
    subject = ("transaction", row["tx_hash"]) if kind == "deposit" else ("address", row["address"])
    return base, limits, subject


def _reviews(network: str, subject: tuple[str, str], screened_at: str, user: dict) -> list[dict]:
    """Analyst reviews of the same address or transaction that this user may see (case-linked ones need case access)."""
    from app.intel.screening import list_screening_dispositions
    subject_type, subject_id = subject
    items = list_screening_dispositions(network=network, subject_type=subject_type, subject_id=subject_id, limit=100,
                                        user=user)["items"]
    return [{"decision": i["decision"], "rationale": i["rationale"], "analyst": i["analyst_email"],
             "recorded_at": i["created_at"], "case_id": i["case_id"],
             "recorded": "after this screening" if i["created_at"] >= screened_at else "before this screening"}
            for i in items]


def digest(report: dict) -> str:
    """SHA-256 of the report's content by the rule that every AMLPro report follows (report_signing.content_hash_input)."""
    from app.report_signing import recompute_content_hash
    return recompute_content_hash(report)


def factor_explanations(section: dict) -> list[dict]:
    """Explain the saved classification without re-screening or inferring missing evidence."""
    result = section["result"]
    explanations = {
        "Official Sanctions Match": "The screening recorded an exact network-specific sanctions match. Verify the listing and the party involved.",
        "Verified Illicit Attribution": "A verified or officially confirmed illicit-category label triggered this result. Check the attribution source.",
        "High-Risk Exposure": "A counterparty or traced path triggered an exposure finding. Exposure alone does not establish ownership or intent.",
        "Suspicious / Under Review": "The screening flagged evidence for analyst review. Consult the saved reasons before drawing a conclusion.",
    }
    refs = ["/screening/result", "/screening/coverage/statement"]
    refs.extend(f"/screening/reasons/{i}" for i in range(len(section["reasons"])))
    field = "participants" if section["kind"] == "transaction" else "screened_addresses"
    matches = [i for i, item in enumerate(section.get(field, [])) if item.get("status") == result]
    refs.extend(f"/screening/{field}/{i}" for i in matches)
    message = explanations.get(result, section["coverage"]["statement"])
    if section["kind"] != "address" and result in explanations and not matches:
        message = "The saved summary reports a finding. No retained address row confirms which address triggered it."
    factors = [{"factor": "screening_result", "explanation": message, "evidence": refs}]
    if section.get("data_gaps"):
        factors.append({"factor": "data_gaps", "explanation": "Review the recorded gaps before relying on this screening.",
                        "evidence": [f"/screening/data_gaps/{i}" for i in range(len(section["data_gaps"]))]})
    if section["kind"] == "transaction":
        gaps = [f"/screening/{key}" for key in ("participant_limit_reached", "invalid_participants")
                if section.get(key)]
        if gaps:
            factors.append({"factor": "data_gaps",
                            "explanation": "Some transaction participants could not be screened. "
                                           "The result covers only the addresses screened.",
                            "evidence": gaps})
    if "review_required" in section:
        factors.append({"factor": "review_policy",
                        "explanation": "The saved policy outcome requires human review." if section["review_required"]
                        else "The saved policy did not require review. This does not authorize a transfer.",
                        "evidence": ["/screening/review_required", "/screening/policy_version",
                                     *[f"/screening/reasons/{i}" for i in range(len(section["reasons"]))]]})
    return factors


def build(kind: str, row, reviews: list[dict], user: dict, generated_at: str, decisions: list[dict] | None = None) -> dict:
    """The report for one saved screening. Pure apart from its inputs: used by the endpoint and the tests."""
    section, limits, _ = screening_section(kind, row)
    report = {"title": TITLE, "report_version": REPORT_VERSION, "generated_at": generated_at,
              "generated_by": str(user.get("email") or ""), "screening": section, "analyst_reviews": reviews,
              "factor_explanations": factor_explanations(section),
              "risk_decisions": decisions or [],
              "limitations": GENERAL_LIMITS + limits,
              "verification": "content_sha256 is the SHA-256 of this report as JSON with sorted keys, without report_id, generated_at, "
                              "content_sha256 and signature. Check the report at /verify-report.",
              "content_sha256": ""}
    report["content_sha256"] = digest(report)
    return report


def _cell(value) -> str:
    """A CSV cell that a spreadsheet will not run as a formula."""
    return safe_cell(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))


def _csv_evidence(pointer: str) -> str:
    """Map a screening JSON pointer to the CSV's one-based field names."""
    field, *parts = pointer.removeprefix("/screening/").split("/")
    for part in parts:
        field += f"[{int(part) + 1}]" if part.isdigit() else f".{part}"
    return field


def _check_rows(check: dict):
    """The result as plain rows, one figure in each. What the PDF shortens (amounts, further parties and assets) stands here in full."""
    for key in ("address", "purpose", "score", "band", "headline", "score_method", "methodology", "firmness", "inputs_sha256"):
        if key in check:
            yield key, "" if check[key] is None else str(check[key])
    r = check["rating"]
    yield "rating", f"{r['state']}; base {r['base']}" + (f"; minimum {r['minimum']['points']} ({r['minimum']['rule']})" if r["minimum"] else "")
    yield "next_step", f"{check['next_step']['when']}: {check['next_step']['title']}. {check['next_step']['text']}"
    for i, x in enumerate(check["primary"], 1):
        yield f"main_finding[{i}]", f"{x['title']}. {x['text']}"
    for x in check["statuses"]:
        yield f"status.{x['name']}", f"{x['status']}; {x['detail']}"
    for x in check["cards"]:
        yield f"figure.{x['name']}", f"{x['value']} ({x['note']})"
    for key in ("name", "category", "classification", "source", "contract_type"):
        if "entity" in check:
            yield f"entity.{key}", check["entity"].get(key) or ""
    listed = check["sanctions"]["list"]
    yield "sanctions", f"{check['sanctions']['classification']}; edition {listed['published'] or 'none'}; received {listed['retrieved_at'] or 'never'}; {listed['text']}"
    for i, m in enumerate(check["sanctions"]["matches"], 1):
        yield f"sanctions.match[{i}]", f"{m['result']}: {m['name'] or 'no name'}; {', '.join(m['programs']) or 'no programme'}; entry {m['uid'] or 'not known'}; first archived edition {(m['since'] or {}).get('first') or 'not known'}"
    for i, f in enumerate(check["findings"], 1):
        yield f"finding[{i}]", f"{f['title']}. {f['text']} ({f['source']})"
    for i, f in enumerate(check.get("factors") or [], 1):
        yield f"factor[{i}]", f"{f['factor'].replace('_', ' ')}: {f['points']} points. {f['explanation']}"
    for i, x in enumerate(check.get("signals") or [], 1):
        yield f"signal[{i}]", f"{x['points']} points: {x['title']}. {x['text']} ({x['source']}). {x['effect']}"
    if "exposure" in check:
        x, c = check["exposure"], check["reconciliation"]
        yield "exposure.basis", x["basis"]
        for side in ("all", "incoming", "outgoing"):
            for row in x[side]:
                yield f"exposure.{side}.{row['category']}", ("no price" if row["share_pct"] is None else f"{row['share_pct']}%") + f"; {row['transfers']} transfers; {row['counterparties']} counterparties" + ("" if row["usd"] is None else f"; USD {row['usd']:.2f}")
        for i, a in enumerate(x["assets"], 1):
            yield f"asset[{i}]", f"{a['asset']}; contract {a['contract'] or 'none'} ({a['identity']}); received {a['received']}; sent {a['sent']}; {a['transfers']} transfers, {a['without_price']} without a price" + ("" if a["usd"] is None else f"; USD {a['usd']:.2f}")
        yield "reconciliation", "; ".join(f"{k.replace('_', ' ')} {v}" for k, v in c.items() if k != "unpriced_assets")
        for t in check["safety"]["freeze"]["tokens"]:
            yield f"freeze.{t['token']}", f"{t['now'].replace('_', ' ')} at screening; issuer {t['issuer']}; frozen on {t['frozen_on'] or 'no event known'}; transaction {t['frozen_tx'] or 'none'}; released on {t['released_on'] or 'no'}"
        for i, q in enumerate(check["p2p"], 1):
            yield f"p2p[{i}]", f"{q['question']} {q['answer']}. {q['detail']}"
    for i, e in enumerate(check["dates"], 1):
        yield f"date[{i}]", f"{e['at']}: {e['text']}"
    for i, x in enumerate(check.get("parties") or [], 1):
        yield f"party[{i}]", f"{x['address']}; {', '.join(x['roles']) or 'role not known'}; {x['name'] or x['category']}; on the payment date: {', '.join(x['then'])}; at screening: {', '.join(x['now'])}"
    for i, t in enumerate(check.get("transfers") or [], 1):
        yield f"transfer[{i}]", f"{t['amount']} {t['asset']} from {t['from']} to {t['to']}" + ("" if t["usd"] is None else f"; USD {t['usd']:.2f} then")
    for c in check["checked"]:
        yield f"checked.{c['name']}", f"{c['state']}. {c['detail']}"


def to_csv(report: dict) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["section", "field", "value"])
    for key in ("title", "report_id", "report_version", "generated_at", "generated_by", "content_sha256", "verification"):
        w.writerow(["report", key, _cell(report.get(key, ""))])
    if "advanced" in report:
        col = report["advanced"]["collection"]
        w.writerow(["collection", "version", _cell(str(col["version"]))])
        w.writerow(["collection", "collected_at", _cell(col["collected_at"])])
        for name, part in col["parts"].items():
            w.writerow(["collection", name, _cell(f"{part['state']}; {part.get('reason') or ''}".rstrip("; "))])
        if col["reassessment"]:
            w.writerow(["collection", "reassessed_score", _cell(f"{col['reassessment']['score']} ({col['reassessment']['band']})")])
    for key, value in report["screening"].items():
        if key == "check":
            for field, item in _check_rows(value) if value and "primary" in value else []:
                w.writerow(["screening", f"check.{field}", _cell(item)])
        elif isinstance(value, list):
            for i, item in enumerate(value, 1):
                w.writerow(["screening", f"{key}[{i}]", _cell(item)])
        elif isinstance(value, dict):
            for sub, item in value.items():
                w.writerow(["screening", f"{key}.{sub}", _cell("" if item is None else item)])
        else:
            w.writerow(["screening", key, _cell("" if value is None else value)])
    for i, factor in enumerate(report.get("factor_explanations", []), 1):
        for key, value in factor.items():
            if key == "evidence":
                value = [_csv_evidence(pointer) for pointer in value]
            w.writerow(["factor_explanation", f"{i}.{key}", _cell(value)])
    for i, review in enumerate(report["analyst_reviews"], 1):
        for key, value in review.items():
            w.writerow(["analyst_review", f"{i}.{key}", _cell("" if value is None else value)])
    for i, decision in enumerate(report.get("risk_decisions") or [], 1):
        for key, value in decision.items():
            w.writerow(["risk_decision", f"{i}.{key}", _cell("" if value is None else value)])
    for i, text in enumerate(report["limitations"], 1):
        w.writerow(["limitation", str(i), _cell(text)])
    return out.getvalue()


@router.get("/report/{kind}/{screening_id}")
def kyt_report(kind: Literal["address", "transaction", "deposit", "withdrawal"],
               screening_id: str = Path(min_length=36, max_length=36, pattern=r"^[0-9a-f-]{36}$"),
               format: Literal["json", "csv", "pdf", "transactions", "counterparties", "evidence", "graphml", "svg", "package"] = Query(default="json"), product: Literal["quick", "advanced"] = "quick", user=Depends(download_user)):
    """Download one of this investigator's saved screenings as a report. Reads saved records only. ``product``: the Quick report, or the Advanced one with what
    was collected for it (POST /advanced/...). Both hold the same score, shares and findings."""
    from app.intel import advanced, advanced_export, advanced_report, issued_reports, kyt_decisions, quick_report
    require_report(user, product)
    if product == "quick" and format not in ("json", "csv", "pdf"):
        raise HTTPException(status_code=422, detail="This file belongs to the Advanced report.")
    generated_at, tenant = datetime.now(timezone.utc).isoformat(timespec="seconds"), str(user.get("tenant_id") or "default")
    with connect() as db:
        row = _saved(db, kind, screening_id, user)
        kept, collected = (advanced.sample_of(db, screening_id, user), advanced.collection_of(db, screening_id, user)) if product == "advanced" and row is not None else (None, None)
        scores = advanced.earlier_scores(db, row, user) if product == "advanced" and row is not None and kind == "address" else []
    if row is None:
        raise HTTPException(status_code=404, detail="Saved screening not found")
    _, _, subject = screening_section(kind, row)
    report = build(kind, row, _reviews(row["network"], subject, row["created_at"], user), user, generated_at, kyt_decisions.for_screening(kind, row["id"], user))
    if (format == "pdf" or product == "advanced") and not report["screening"].get("check"):
        raise HTTPException(status_code=409, detail="This screening was saved before AMLPro kept a score with it, so it has no PDF report. Screen again, or download the CSV or JSON report.")
    if (format == "pdf" or product == "advanced") and "primary" not in report["screening"]["check"]:
        raise HTTPException(status_code=409, detail="This screening was saved with an earlier form of the result, which the present report cannot show. Screen again, or download the CSV or JSON report.")
    if product == "advanced":
        if not collected:
            raise HTTPException(status_code=409, detail="The evidence for the Advanced report has not been collected yet.")
        advanced.attach(report, kept, collected, scores)
        report["title"] = "AMLPro Advanced Investigation Report"
    media = {"json": "application/json", "csv": "text/csv; charset=utf-8", "pdf": "application/pdf"}.get(format)
    extension = format
    with connect() as db:  # fail closed: no number, no record of the file or no audit record means no download
        issued_reports.issue(db, report, "QSR" if product == "quick" else "AIR", row["id"])
        draw = quick_report.render if product == "quick" else advanced_report.render
        if format in advanced_export.WRITERS:
            write, extension, media = advanced_export.WRITERS[format]
            if format == "svg" and not (kept or {}).get("moves"):
                raise HTTPException(status_code=404, detail="This report has no transfers of a wallet to draw.")
            body = write(report, draw(report)) if format == "package" else write(report)
        else:
            body = draw(report) if format == "pdf" else (json.dumps(report, indent=2, ensure_ascii=False, default=str) if format == "json" else to_csv(report)).encode()
        file_sha256 = issued_reports.record_file(db, report, format, body, tenant, row["id"])
        audit.record(db, "screening.report_exported", actor=user, target_type=f"{kind}_screening", target_id=row["id"], tenant_id=tenant,
                     details={"product": product, "format": format, "report_id": report["report_id"], "result": row["status"], "network": row["network"], "content_sha256": report["content_sha256"], "file_sha256": file_sha256,
                              "analyst_reviews": len(report["analyst_reviews"]), "risk_decisions": len(report["risk_decisions"])})
    name = f"amlpro-{product}-{kind}-{row['id'][:8]}" + (f"-{format}" if format in ("transactions", "counterparties", "evidence") else "")
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}.{extension}"', "X-Content-SHA256": file_sha256, "Cache-Control": "no-store"})
