"""MBAL dataset staging and preview (owner request 2026-12-19).

MBAL ("A Dataset of 10 Million Annotated Crypto Addresses with Categories and Entities", Kaggle
yidongchaintoolai/mbal-10m-crypto-address-label-dataset) is brought onto the server in one of two ways, both Super Admin
only:
- the owner uploads the zip from the AMLPro Control centre in chunks; or
- the server downloads it with the owner's own free Kaggle API token, read from AMLPRO_KAGGLE_USERNAME and
  AMLPRO_KAGGLE_KEY (never stored in the database or shown).
The zip is kept in a staging folder on the volume. preview() reads it without importing anything: files in the zip,
any licence or readme text, the address file's columns, the first rows, the row count and the most common networks
and categories. Importing is a separate, later step after the owner has seen these numbers. The staged file can be
deleted at any time.
"""
import csv
import io
import os
import shutil
import zipfile
from collections import Counter

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app import audit
from app.auth import require_roles
from app.chains.base import USER_AGENT
from app.db import database_path
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/datasets/mbal", tags=["Address intelligence"])
KAGGLE_URL = "https://www.kaggle.com/api/v1/datasets/download/yidongchaintoolai/mbal-10m-crypto-address-label-dataset"
FILE_HOST = "storage.googleapis.com"  # Kaggle answers with a redirect to its file store here (https://storage.googleapis.com)
MAX_STAGED = 3 * 1024 ** 3          # 3 GB
MAX_CHUNK = 32 * 1024 * 1024
KEEP_FREE = 800 * 1024 * 1024       # never fill the volume past this


def staged_path():
    d = database_path().parent / "staging"
    d.mkdir(exist_ok=True)
    return d / "mbal.zip"


def _free() -> int:
    return shutil.disk_usage(database_path().parent).free


@router.post("/upload-chunk")
async def upload_chunk(request: Request, index: int = Query(ge=0, le=500), total: int = Query(ge=1, le=500),
                       user=Depends(require_roles(SUPER_ADMIN))):
    body = await request.body()
    if not body or len(body) > MAX_CHUNK:
        raise HTTPException(status_code=413, detail=f"Each chunk must be 1 byte to {MAX_CHUNK // 1048576} MB")
    p = staged_path()
    if index == 0 and p.exists():
        p.unlink()
    size = p.stat().st_size if p.exists() else 0
    if size + len(body) > MAX_STAGED or _free() - len(body) < KEEP_FREE:
        raise HTTPException(status_code=507, detail="Not enough space on the volume for this file")
    with open(p, "ab") as fh:
        fh.write(body)
    done = index + 1 == total
    if done:
        audit.record_standalone("dataset.mbal_uploaded", actor=user, target_type="dataset", target_id="mbal",
                                details={"bytes": p.stat().st_size})
    return {"received_chunk": index, "of": total, "staged_bytes": p.stat().st_size, "complete": done}


@router.post("/fetch-kaggle")
def fetch_kaggle(user=Depends(require_roles(SUPER_ADMIN))):
    name, key = os.getenv("AMLPRO_KAGGLE_USERNAME", "").strip(), os.getenv("AMLPRO_KAGGLE_KEY", "").strip()
    token = os.getenv("AMLPRO_KAGGLE_API_TOKEN", "").strip()
    if not token and key.startswith("KGAT_"):
        token = key
    if not token and not (name and key):
        raise HTTPException(status_code=409, detail="Kaggle is not configured: add AMLPRO_KAGGLE_API_TOKEN (new-style token) or "
                                                    "AMLPRO_KAGGLE_USERNAME and AMLPRO_KAGGLE_KEY (kaggle.json) as Railway variables, then try again")
    auth = None if token else (name, key)
    headers = {"User-Agent": USER_AGENT} | ({"Authorization": f"Bearer {token}"} if token else {})
    p = staged_path()
    tmp = p.with_suffix(".part")
    size = 0
    try:
        with httpx.Client(timeout=600, follow_redirects=False, auth=auth, headers=headers) as client:
            # Kaggle answers with redirects: hops on www.kaggle.com keep the token, the final signed file URL on Google Cloud
            # Storage (storage.googleapis.com or a <bucket>.storage.googleapis.com host) is fetched without it.
            url, first, target = KAGGLE_URL, None, None
            for _ in range(4):
                first = client.get(url)
                if first.status_code in (401, 403):
                    raise HTTPException(status_code=502, detail="Kaggle refused the token (check it, and accept the dataset's terms on "
                                                                "kaggle.com if it asks)")
                if not first.is_redirect:
                    break
                nxt = httpx.URL(url).join(first.headers.get("location", ""))
                if nxt.scheme == "https" and nxt.host == "www.kaggle.com":
                    url = str(nxt)
                    continue
                if nxt.scheme == "https" and (nxt.host == FILE_HOST or nxt.host.endswith("." + FILE_HOST)):
                    target = str(nxt)
                    break
                raise HTTPException(status_code=502, detail=f"Kaggle redirected to an unexpected host ({nxt.host}); nothing downloaded")
        with httpx.Client(timeout=600, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as fclient:
            with (fclient.stream("GET", target) if target else _replay(first)) as resp:
                if resp.status_code in (401, 403):
                    raise HTTPException(status_code=502, detail="Kaggle refused the token (check the username and key, and accept "
                                                                "the dataset's terms on kaggle.com if it asks)")
                resp.raise_for_status()
                with open(tmp, "wb") as fh:
                    for chunk in resp.iter_bytes(1 << 20):
                        size += len(chunk)
                        if size > MAX_STAGED or _free() < KEEP_FREE:
                            raise HTTPException(status_code=507, detail="The download is larger than the space allowed; stopped")
                        fh.write(chunk)
    except httpx.HTTPError as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status_code=502, detail=f"Kaggle download failed ({type(exc).__name__}); nothing staged")
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(p)
    audit.record_standalone("dataset.mbal_fetched", actor=user, target_type="dataset", target_id="mbal", details={"bytes": size})
    return {"staged_bytes": size, "source": "Kaggle API"}


def _address_member(zf: zipfile.ZipFile) -> str | None:
    csvs = [i for i in zf.infolist() if i.filename.lower().endswith(".csv")]
    named = [i for i in csvs if "10m" in i.filename.lower() or "ads" in i.filename.lower()]
    pick = named or sorted(csvs, key=lambda i: -i.file_size)
    return pick[0].filename if pick else None


def preview(path, sample_rows: int = 5, count_limit: int = 20_000_000) -> dict:
    with zipfile.ZipFile(path) as zf:
        files = [{"name": i.filename, "bytes": i.file_size} for i in zf.infolist() if not i.is_dir()]
        texts = {}
        for i in zf.infolist():
            low = i.filename.lower()
            if any(k in low for k in ("licen", "readme", "copying", "terms")) and i.file_size < 2_000_000:
                texts[i.filename] = zf.read(i).decode("utf-8", errors="replace")[:1500]
        member = _address_member(zf)
        out = {"files": files, "licence_or_readme": texts, "address_file": member}
        if not member:
            return out
        with zf.open(member) as fh:
            reader = csv.reader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace", newline=""))
            header = next(reader, [])
            low = [h.strip().lower() for h in header]
            chain_col = next((i for i, h in enumerate(low) if h in ("chain", "network", "blockchain", "chain_name")), None)
            cat_col = next((i for i, h in enumerate(low) if "categor" in h), None)
            ent_col = next((i for i, h in enumerate(low) if "entit" in h), None)
            chains, cats, rows, sample, with_entity = Counter(), Counter(), 0, [], 0
            for r in reader:
                rows += 1
                if len(sample) < sample_rows:
                    sample.append(r)
                if chain_col is not None and chain_col < len(r):
                    chains[r[chain_col].strip()] += 1
                if cat_col is not None and cat_col < len(r):
                    for c in r[cat_col].replace(";", ",").replace("|", ",").strip("[]").split(","):
                        c = c.strip().strip("'\"")
                        if c:
                            cats[c] += 1
                if ent_col is not None and ent_col < len(r) and r[ent_col].strip():
                    with_entity += 1
                if rows >= count_limit:
                    break
        out.update({"columns": header, "sample_rows": sample, "rows": rows, "rows_with_entity": with_entity,
                    "networks": chains.most_common(60), "categories": cats.most_common(80)})
    return out


@router.get("/preview")
def preview_staged(user=Depends(require_roles(SUPER_ADMIN))):
    p = staged_path()
    if not p.exists():
        raise HTTPException(status_code=404, detail="Nothing staged yet: upload the zip or fetch it from Kaggle first")
    try:
        result = preview(p)
    except zipfile.BadZipFile:
        raise HTTPException(status_code=422, detail="The staged file is not a complete zip (an upload may have been interrupted)")
    return result | {"staged_bytes": p.stat().st_size, "free_bytes": _free(),
                     "note": "Preview only: nothing has been imported. Labels would be research findings, leads not proof."}


@router.delete("/staged")
def delete_staged(user=Depends(require_roles(SUPER_ADMIN))):
    p = staged_path()
    existed = p.exists()
    p.unlink(missing_ok=True)
    return {"deleted": existed}


class _replay:
    """Context manager wrapping a response that already holds the file (no redirect)."""
    def __init__(self, resp):
        self.resp = resp

    def __enter__(self):
        return self.resp

    def __exit__(self, *exc):
        return False


# ---- Full import (owner order 2026-12-19 10:01) ----------------------------------------------------------------------
@router.post("/import")
def start_import(user=Depends(require_roles(SUPER_ADMIN))):
    """Start, or resume from the last checkpoint, the full MBAL import in the background."""
    from app.intel import mbal_import as mi
    p = staged_path()
    st = mi.state()
    if st["status"] in ("verified", "finalized"):
        return {"started": False, "state": st}
    if not p.exists():
        raise HTTPException(status_code=404, detail="Nothing staged: fetch from Kaggle or upload the zip first")
    started = mi.start_background(p)
    audit.record_standalone("dataset.mbal_import_started", actor=user, target_type="dataset", target_id="mbal",
                            details={"resume_from_row": st.get("rows_done", 0), "started": started})
    return {"started": started, "already_running": not started, "resume_from_row": st.get("rows_done", 0)}


@router.get("/import-status")
def import_status(user=Depends(require_roles(SUPER_ADMIN))):
    from app.intel import mbal_import as mi
    st = mi.state()
    st["thread_running"] = mi.running()
    st["staged_zip_present"] = staged_path().exists()
    st["free_bytes"] = _free()
    st["database_bytes"] = database_path().stat().st_size if database_path().exists() else None
    return st


@router.post("/verify")
def verify_import(user=Depends(require_roles(SUPER_ADMIN))):
    from app.intel import mbal_import as mi
    st = mi.state()
    if st["status"] not in ("imported", "verified"):
        raise HTTPException(status_code=409, detail=f"Import is '{st['status']}'; verify runs after the import finishes")
    return mi.verify()


@router.post("/finalize")
def finalize_import(user=Depends(require_roles(SUPER_ADMIN))):
    """Owner instruction 9: delete the zip only after verification passed and a backup restore drill passed."""
    import json as _json
    from app import backup_ops
    from app.db import connect
    from app.intel import mbal_import as mi
    st = mi.state()
    if st["status"] != "verified" or not (st.get("verification") or {}).get("passed"):
        raise HTTPException(status_code=409, detail="Verification has not passed; the zip is kept")
    from datetime import datetime as _dt
    ver = st.get("verification") or {}
    result = None
    try:
        since = _dt.fromisoformat(ver["checked_at"])
        result = backup_ops.drill_latest_since(since, "mbal_labels", int(ver["stored_records"]))
    except (KeyError, TypeError, ValueError):
        result = None
    try:
        if result is None:
            result = backup_ops.backup_and_drill()
    except backup_ops.BackupSpaceLimit as exc:
        raise HTTPException(status_code=507, detail=f"No backup could be written, so the zip is kept: {exc}")
    except Exception as exc:  # noqa: BLE001 - reported to the Super Admin; the zip is kept
        raise HTTPException(status_code=500, detail=f"The backup failed ({type(exc).__name__}: {str(exc)[:200]}); the zip is kept")
    stored = (st.get("verification") or {}).get("stored_records")
    if not result["drill"].get("passed") or (stored is not None and result["drill"].get("rows", {}).get("mbal_labels") != stored):
        raise HTTPException(status_code=500, detail="The backup restore drill did not pass or did not hold every verified MBAL record; the zip is kept")
    p = staged_path()
    p.unlink(missing_ok=True)
    fin = {"finalized_at": mi.now(), "backup": result["backup"], "drill_passed": True, "drill_rows": result["drill"].get("rows"),
           "zip_deleted": True, "backup_reused": bool(result.get("reused"))}
    with connect() as db:
        db.execute("UPDATE mbal_import_state SET status='finalized', finalized_json=?, updated_at=? WHERE id=1",
                   (_json.dumps(fin), mi.now()))
    audit.record_standalone("dataset.mbal_finalized", actor=user, target_type="dataset", target_id="mbal", details=fin)
    return fin


def resume_on_startup():
    """Continue an interrupted import after a restart or redeploy."""
    from app.intel import mbal_import as mi
    try:
        st = mi.state()
        if st["status"] in ("running", "paused") and staged_path().exists():
            mi.start_background(staged_path())
    except Exception:
        pass
