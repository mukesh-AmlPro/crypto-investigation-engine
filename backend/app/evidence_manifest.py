"""Evidence manifest and selective disclosure (roadmap S8.14).

An investigator picks which evidence files of a case to disclose. AMLPro produces a manifest listing only those
files: name (or a neutral placeholder when names are withheld), size, SHA-256, upload time and the result of a fresh
integrity check. The manifest has its own content SHA-256 and the same Ed25519 signature as case reports, so a
recipient can verify it at /verify-report and check each file they receive against its listed hash, offline.
Files not selected are not mentioned at all. Only intact files can be listed.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import release_gate
from app.auth import get_current_user
from app.entitlements import download_user
from app.db import connect
from app.intel.reports import canonical_hash

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])


class ManifestIn(BaseModel):
    model_config = {"extra": "forbid"}
    file_ids: list[str] = Field(min_length=1, max_length=200)
    withhold_names: bool = False
    purpose: str = Field(default="", max_length=300)


@router.post("/{case_id}/evidence/manifest")
def build_manifest(case_id: str, payload: ManifestIn, user=Depends(download_user)):
    from app.case_management import ensure_case, record_event
    from app.evidence_vault import _file_row, _read_and_verify, ensure_vault_schema
    from app.report_signing import content_hash_input, private_key, sign_report
    private_key(create=True)  # a first-use key is written on its own connection, before ours holds any lock
    with connect() as db:
        ensure_vault_schema(db)
        case = ensure_case(db, case_id, user)
        items = []
        for n, fid in enumerate(dict.fromkeys(payload.file_ids), start=1):
            row = _file_row(db, case_id, fid)
            _, check = _read_and_verify(row)
            if not check.get("intact"):
                raise HTTPException(status_code=409, detail=f"File {fid} failed its integrity check ({check['status']}); not listed")
            items.append({"item": n, "name": f"item-{n}" if payload.withhold_names else row["original_filename"],
                          "size_bytes": row["size_bytes"], "sha256": row["sha256"], "uploaded_at": row["uploaded_at"],
                          "integrity_checked_at": datetime.now(timezone.utc).isoformat(), "integrity": "intact"})
        release_gate.gate(db, user, "evidence_manifest", case_id, {"purpose": payload.purpose.strip(), "names_withheld": payload.withhold_names,
                          "files": [{k: i[k] for k in ("item", "name", "size_bytes", "sha256", "uploaded_at")} for i in items]}, title=case["title"], case_id=case_id)
        manifest = {"report_id": "MAN-" + uuid.uuid4().hex[:12].upper(), "type": "evidence_manifest", "case_id": case_id,
                    "generated_at": datetime.now(timezone.utc).isoformat(), "generated_by": user["email"],
                    "purpose": payload.purpose.strip(), "files": items,
                    "how_to_verify": "Check the signature at /verify-report, then compare each received file's SHA-256 with this list."}
        manifest["content_sha256"] = canonical_hash(content_hash_input(manifest))
        sign_report(db, manifest, case_id)
        record_event(db, case_id, "evidence_manifest_created", user["email"],
                     {"manifest_id": manifest["report_id"], "files": len(items), "withhold_names": payload.withhold_names,
                      "content_sha256": manifest["content_sha256"]}, user)
    return manifest
