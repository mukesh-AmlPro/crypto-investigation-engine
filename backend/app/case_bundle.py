"""Offline forensic case bundle: one ZIP of a case that can be checked without AMLPro (roadmap S8.13.01, S8.16.01).

Built only from what the case already holds: the case report (JSON and PDF), evidence register, linked saved
investigations, decision log and cited chain transactions. Evidence files go in only when asked. manifest.json
lists every file with SHA-256 and size and is signed like a case report, so /verify-report accepts it as it is.
A blacked-out bundle (S1.14) has the ticked values of the report removed from every list and saved investigation too, and never holds evidence files.
The same case state gives the same files apart from the creation time (and the report ids and signatures that
contain it).
"""
import csv
import io
import json
import os
import re
import zipfile
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app import audit, release_gate
from app.case_exports import EXPORT_EVENTS
from app.case_management import ensure_case, record_event, utc_now
from app.case_report import BlackOut, build_report, report_pdf
from app.case_report_html import report_html
from app.config import settings
from app.db import connect
from app.entitlements import download_user
from app.evidence_vault import _read_and_verify, _record_verification, ensure_vault_schema, safe_filename
from app.intel.history_export import EXPLORER_TX
from app.intel.kyt_report import _cell
from app.interop_export import normalise
from app.redaction import NO_HASH, Cover, black_out, ticked
from app.report_signing import NOT_HASHED, private_key, recompute_content_hash, sign_report
from app.sensitive_scan import scan_report

router = APIRouter(prefix="/api/v1/cases", tags=["Case links and reports"])

# Data AMLPro may show but not pass on (dataset licences), and account ids inside saved snapshots.
_DROP_KEYS = {"mbal_labels", "research_observation", "tenant_id", "owner_user_id", "user_id"}
_DROP_SOURCES = ("bitcoinheist", "mbal")


def max_bytes() -> int:
    try:
        return max(1, int(os.getenv("AMLPRO_CASE_BUNDLE_MAX_BYTES", "").strip() or 50 * 1024 * 1024))
    except ValueError:
        return 50 * 1024 * 1024


def _too_large(size: int, with_files: bool):
    hint = " Download it without evidence files and get large files one at a time from the case." if with_files else ""
    raise HTTPException(413, f"This case is too large for one offline bundle: more than {max_bytes():,} bytes "
                             f"before compression (at least {size:,}).{hint}")


def _json(value) -> bytes:
    return (json.dumps(value, indent=2, default=str) + "\n").encode()


def _csv(header: list[str], rows: list[list]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([_cell("" if v is None else v) for v in row] for row in rows)
    return out.getvalue().encode("utf-8")


def _shareable(value):
    if isinstance(value, dict):
        return {k: _shareable(v) for k, v in value.items() if k not in _DROP_KEYS}
    if isinstance(value, list):
        return [_shareable(v) for v in value
                if not (isinstance(v, dict) and str(v.get("source") or "").lower().startswith(_DROP_SOURCES))]
    return value


def _file_name(number: int, original: str) -> str:
    """A unique name that is safe on every system: numbered, ASCII, no folders, no trailing dot or space."""
    return f"{number:03d}-" + safe_filename(original)[-100:].rstrip(" .")


def _investigations(db, report: dict, user: dict, cover: Cover | None = None) -> tuple[dict[str, bytes], list[tuple]]:
    """Linked saved investigations as files, plus the transactions their graphs cite. Private notes stay out. Only the person who saved an
    investigation (or the Super Admin) can open it in AMLPro, so everyone else gets the summary that the case report already shows."""
    files, cited, tenant = {}, [], user.get("tenant_id", "default")
    for number, item in enumerate(report["investigations"], 1):
        row = db.execute("SELECT * FROM investigations WHERE id=? AND tenant_id=?", (item["id"], tenant)).fetchone() \
            if not item.get("missing") else None
        if row is None:
            continue
        if row["owner_user_id"] != user["id"] and user["role"] != "super_admin":
            files[f"investigations/{number:03d}.json"] = _json({**item, "summary_only": "The full snapshot belongs to the person who saved it."})
            cited += [(row["network"] or "", str(e["tx_hash"]), f"Transfer in saved investigation {number}: {row['title']}")
                      for e in item["graph"]["edges"] if e.get("tx_hash")]
            continue
        snapshot, graph = json.loads(row["snapshot_json"] or "{}"), json.loads(row["graph_json"] or "{}")
        shared = _shareable(snapshot)
        g = normalise({"graph": graph, "snapshot": snapshot})
        full = {
            "id": row["id"], "title": row["title"], "network": row["network"], "address": row["address"],
            "saved_at": row["updated_at"], "snapshot_sha256": row["snapshot_sha256"],
            "parts_left_out": shared != snapshot, "snapshot": shared, "graph": _shareable(g)}
        if cover and (clean := cover.walk(full)) != full:
            item["snapshot_sha256"] = NO_HASH  # in the report as well
            full = {**clean, "snapshot_sha256": NO_HASH, "blacked_out": True}
        files[f"investigations/{number:03d}.json"] = _json(full)
        for edge in g["edges"]:
            tx = edge.get("tx_hash") or edge.get("hash")
            if tx:
                cited.append((edge.get("network") or row["network"] or "", str(tx),
                              f"Transfer in saved investigation {number}: {row['title']}"))
    return files, cited


def _transactions(db, case_id: str, report: dict, from_graphs: list[tuple], cover: Cover | None = None) -> bytes:
    cited = [(t["network"], t["tx_hash"], "Linked to the case" + (f": {t['note']}" if t["note"] else ""))
             for t in report["transactions"]] + from_graphs
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='case_loss_entries'").fetchone():
        for r in db.execute("SELECT network, tx_hash, basis, occurred_on FROM case_loss_entries WHERE case_id=? "
                            "AND tx_hash<>'' AND withdrawn_at IS NULL ORDER BY occurred_on, created_at", (case_id,)):
            cited.append((r["network"], r["tx_hash"], f"Loss schedule entry ({r['basis']}) dated {r['occurred_on']}"))
    for ref in report["evidence_references"]:
        value = str(ref["reference"]).strip()
        if re.search(r"tx|transaction", ref["type"], re.I) and re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", value):
            cited.append(("", value, f"Evidence reference: {ref['label']}"))
    rows: dict[tuple[str, str], list[str]] = {}
    for network, tx, why in cited:
        reasons = rows.setdefault((network, tx), [])
        if why not in reasons:
            reasons.append(why)

    def link(network, tx):
        url = EXPLORER_TX.get(network)
        return url.replace("{}", quote(tx, safe="")) if url else ""

    return _csv(["network", "transaction_hash", "cited_for", "public_explorer"],
                [[n, tx, cover.text(" | ".join(why)) if cover else " | ".join(why), link(n, tx)] for (n, tx), why in sorted(rows.items())])


def _evidence(db, case_id: str, report: dict, include: bool, user: dict, cover: Cover | None = None) -> tuple[dict[str, bytes], bytes]:
    """The evidence register and, when asked, the files: each one integrity checked and audited like a download."""
    ensure_vault_schema(db)
    stored = db.execute("SELECT * FROM evidence_files WHERE case_id=? ORDER BY uploaded_at, id", (case_id,)).fetchall()
    size = sum(r["size_bytes"] for r in stored if include and not r["deleted_at"])
    if size > max_bytes():
        _too_large(size, include)
    files, rows, text = {}, [], cover.text if cover else str
    for number, row in enumerate(stored, 1):
        state, path = "no: deleted after retention" if row["deleted_at"] else "no: left out of a blacked-out copy" if cover else "no: not requested", ""
        if include and not row["deleted_at"]:
            data, result = _read_and_verify(row)
            _record_verification(db, row, result, user,
                                 "evidence.downloaded" if result["intact"] else "evidence.integrity_failure")
            if data is None:
                state = f"no: integrity check failed ({result['status']})"
            else:
                state, path = "yes", "evidence/files/" + _file_name(number, row["original_filename"])
                files[path] = data
                record_event(db, case_id, "evidence_file_downloaded", user["email"],
                             {"file_id": row["id"], "sha256": row["sha256"], "size_bytes": row["size_bytes"],
                              "via": "offline_bundle"}, user)
        rows.append(["file", text(row["original_filename"]), row["declared_content_type"], row["sha256"], row["size_bytes"],
                     "", row["uploaded_by"], row["uploaded_at"], "yes" if row["legal_hold"] else "no", state, path])
    of_files = {r["evidence_id"] for r in stored}
    for e in db.execute("SELECT * FROM case_evidence WHERE case_id=? ORDER BY created_at, rowid", (case_id,)):
        if e["id"] not in of_files:
            rows.append(["reference", text(e["label"] or ""), text(e["evidence_type"] or ""), "", "", text(e["reference"] or ""), e["created_by"],
                         e["created_at"], "", "no: a reference, not a stored file", ""])
    return files, _csv(["kind", "name", "type", "sha256", "size_bytes", "reference", "added_by", "added_at",
                        "legal_hold", "file_in_bundle", "path"], rows)


README = """AMLPro offline case bundle
Case: {case_id}
Created: {created_at} by {created_by} (AMLPro {version})
Evidence files included: {with_files}
{blacked_out}
WHAT EACH FILE IS
  report/case-report.json   The case report: case, wallets, screening, findings, decision, timeline, limits.
  report/case-report.pdf    The same report for reading and printing.
  report/case-report.html   The same report to search and sort in a browser; it loads nothing from the internet.
  evidence/register.csv     Every stored evidence file (name, type, SHA-256, size) and evidence reference.
  evidence/files/           The evidence files themselves, only if they were asked for. They can hold personal data.
  investigations/           Saved investigations linked to the case: the snapshot and graph as saved,
                            or a summary when someone else saved them.
  decision-log.json         Every recorded decision and reviewer sign-off.
  transactions.csv          Chain transactions cited in the case, what each is cited for, and an explorer link.
  manifest.json             Every file above and below with its SHA-256 and size. {signed}
  SHA256SUMS                The same hashes in the format sha256sum reads.
  verify.py                 A small script that checks the files against manifest.json.
  README.txt                This file.
  (A folder is present only when there is something to put in it.)

CHECK THE FILES WITHOUT AMLPRO
Unzip into a new, empty folder and keep its contents unchanged while verifying.
Use a trusted copy of verify.py when the bundle source is uncertain. The checker refuses
symbolic links, hard-linked files and Windows reparse points. Open a terminal in the folder.
  Python 3.11 or later:  python -I verify.py
  Linux:                 sha256sum -c SHA256SUMS          (macOS: shasum -a 256 -c SHA256SUMS)
  Windows PowerShell:    (Get-Content -Raw manifest.json | ConvertFrom-Json).files | ForEach-Object {{
                           $ok = (Get-FileHash -Algorithm SHA256 -LiteralPath $_.path).Hash -eq $_.sha256
                           "$(if ($ok) {{'OK     '}} else {{'DIFFERS'}}) $($_.path)" }}
sha256sum and PowerShell do not report files that were added; verify.py does.

THE SIGNATURE
{signature_help}

LOOK UP A TRANSACTION
Open transactions.csv. Paste the public_explorer link into a browser, or open any block explorer for that
network and search for the transaction hash. Compare sender, receiver, asset, amount and time with the report.
An empty network or link means AMLPro has no explorer page recorded for it.

WHAT THIS BUNDLE DOES NOT PROVE
- Matching hashes show the files are the ones listed, not that what they say is true or complete.
- Someone who changes a file can also change manifest.json, SHA256SUMS and verify.py. Only the signature,
  or a hash received from the sender by another route, shows that.
- It holds what the case held when it was made. No live blockchain lookups were made for it.
- Fund movement between addresses does not establish ownership or control. No sanctions or label match does
  not mean an address is safe.
- Transactions written only inside notes or findings are not listed in transactions.csv.
- The report's timeline here leaves out export and download records, so its content SHA-256 can differ from a
  report downloaded separately. AMLPro keeps those records in the case export history.
- Some dataset labels may not be passed on under their licences and are left out of saved snapshots.
- Check for secrets and personal data before passing this on (sensitive_information_check in the report).
"""

CHANGED = """
THIS IS A CHANGED COPY
Blacked out: {what}.
The sender ticked these values in the report. They were taken out of the report, the register, the transaction list, the
decision log and the saved investigations; each place says [BLACKED OUT: kind]. Evidence files are left out, because they
can hold the same values. The case and its evidence are unchanged in AMLPro. manifest.json and SHA256SUMS have the hashes
of the changed files; evidence/register.csv has the hashes of the original evidence.
{left}Values that nobody ticked are still here: read the copy before you pass it on.
"""
SIGNED_HELP = """manifest.json is signed with AMLPro's report signing key. To check who made it and that the list of files
was not changed, open the /verify-report page of the AMLPro site that made it and choose manifest.json.
verify.py does not check the signature."""
UNSIGNED_HELP = """NOT SIGNED. No report signing key is configured on the server that made this bundle. Ask the sender for the
content_sha256 in manifest.json by another route and compare it."""


def build_bundle(db, case_id: str, include: bool, user: dict, ticks: BlackOut | None = None) -> tuple[bytes, dict]:
    report = build_report(db, case_id, user)
    full_sha, cover = report["content_sha256"], None
    if ticks:
        if ticks.content_sha256 != full_sha:
            raise HTTPException(409, "Case content changed. Review the latest report before you make the copy.")
        try:
            cover = ticked(report, ticks.black_out, ticks.black_out_all)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        include = False  # an evidence file can hold the same values
    created = report["generated_at"]
    day = created[:10].replace("-", "")
    # Export records change with every download, this one included; without them the same case gives the same files.
    report["timeline"] = [e for e in report["timeline"] if e["event_type"] not in EXPORT_EVENTS]
    if cover:
        black_out(report, [], cover=cover)

    from app.intel.workspace import ensure_schema as workspace_schema
    workspace_schema(db)
    investigations, from_graphs = _investigations(db, report, user, cover)
    if cover:
        report["sensitive_information_check"] = scan_report(report)
    report["content_sha256"] = recompute_content_hash(report)
    report["report_id"] = f"RPT-{day}-{report['content_sha256'][:8].upper()}"
    sign_report(db, report, case_id)
    files = {"report/case-report.json": _json(report), "report/case-report.pdf": report_pdf(report),
             "report/case-report.html": report_html(report),
             "decision-log.json": _json(report["decision_history"]),
             "transactions.csv": _transactions(db, case_id, report, from_graphs, cover), **investigations}
    evidence, files["evidence/register.csv"] = _evidence(db, case_id, report, include, user, cover)
    files.update(evidence)
    # The hash that a release names leaves out what changes with every download: report number, times and signatures.
    parts = {n: sha256(v).hexdigest() for n, v in files.items() if not n.startswith("report/")}
    release_gate.gate(db, user, "case_bundle", case_id, {"evidence_files_included": include, "files": parts, "report": {k: v for k, v in report.items() if k not in NOT_HASHED},
                      "text": {n: v.decode() for n, v in files.items() if n in parts and not n.startswith("evidence/files/")}}, title=report["case"]["title"], case_id=case_id)
    files["verify.py"] = Path(__file__).with_name("case_bundle_verify.py").read_bytes()
    signed = report["signature"]["status"] == "signed"
    changed, note = {}, ""
    if cover:
        still = report["redaction"]["still_in_other_fields"] + sum(cover.left(v.decode()) for n, v in files.items() if n.startswith("investigations/") or n.endswith(".csv"))
        changed = {"blacked_out": {"removed": cover.removed(), "still_in_system_fields": still}}
        note = CHANGED.format(what=", ".join(f"{x['count']} x {x['kind']}" for x in cover.removed()), left=(
            f"The same value also stands {still} time(s) in fields that the system writes, such as names of users.\n" if still else ""))
    files["README.txt"] = README.format(
        case_id=case_id, created_at=created, created_by=report["generated_by"], version=settings.VERSION,
        blacked_out=note, with_files="yes" if include else "no (their SHA-256 hashes are in evidence/register.csv)",
        signed="Signed." if signed else "Not signed.",
        signature_help=SIGNED_HELP if signed else UNSIGNED_HELP).encode()
    files["SHA256SUMS"] = "".join(f"{sha256(files[n]).hexdigest()}  {n}\n" for n in sorted(files)).encode()

    manifest = {"type": "offline_bundle_manifest", "version": 1, "amlpro_version": settings.VERSION,
                "case_id": case_id, "created_by": report["generated_by"], "evidence_files_included": include, **changed,
                "files": [{"path": n, "sha256": sha256(files[n]).hexdigest(), "size": len(files[n])}
                          for n in sorted(files)]}
    digest = recompute_content_hash(manifest)
    manifest = {"report_id": f"BUNDLE-{day}-{digest[:8].upper()}", "generated_at": created,
                "content_sha256": digest, **manifest}
    sign_report(db, manifest, case_id)
    files["manifest.json"] = _json(manifest)

    total = sum(len(v) for v in files.values())
    if total > max_bytes():
        _too_large(total, include)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o600 << 16
            archive.writestr(info, files[name])
    removed = {"blacked_out": cover.removed(), "full_report_sha256": full_sha} if cover else {}
    record_event(db, case_id, "report_generated", user["email"],
                 {"report_id": manifest["report_id"], "format": "offline-bundle", "content_sha256": digest,
                  "signed": signed, "evidence_files_included": len(evidence), **removed}, user)
    if cover:
        audit.record(db, "report.generated", actor=user, target_type="case", target_id=case_id, details={"report_id": manifest["report_id"], "format": "offline-bundle", **removed})
    return buffer.getvalue(), manifest


class BlackedOutBundle(BlackOut):
    model_config = {"extra": "forbid"}  # asking for evidence files is refused, not ignored


@router.get("/{case_id}/bundle")
def case_bundle(case_id: str, files: bool = False, user=Depends(download_user)):
    return _bundle(case_id, files, user)


@router.post("/{case_id}/bundle/redacted")
def blacked_out_bundle(case_id: str, payload: BlackedOutBundle, user=Depends(download_user)):
    """The offline bundle with the ticked values of the report blacked out in every file. Evidence files are never in it."""
    if not (payload.black_out or payload.black_out_all):
        raise HTTPException(422, "Tick at least one value to black out")
    return _bundle(case_id, False, user, payload)


def _bundle(case_id, files, user, ticks=None):
    private_key(create=True)  # a first-use key is written on its own connection, before ours holds any lock
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        body, manifest = build_bundle(db, case_id, files, user, ticks)
    return Response(body, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="case-bundle-{safe_filename(case_id)}{"-blacked-out" if ticks else ""}.zip"',
        "X-Content-SHA256": manifest["content_sha256"], "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})
