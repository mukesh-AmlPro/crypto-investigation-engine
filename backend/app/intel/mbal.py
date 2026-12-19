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


# ---- Import (owner decision 2026-12-19 09:56: import all 10 million addresses) ----
# Stored in a separate SQLite file next to the main database (mbal.sqlite3), so backups of the main database stay
# small; the dataset can always be fetched again from Kaggle. Addresses are kept lowercased exactly as the dataset
# ships them: MBAL lowercases legacy Bitcoin addresses, so every lookup also lowercases. A Base58 address's checksum
# makes a collision between two real addresses that differ only in case practically impossible.
# The dataset's "sanctioned" category is NOT a sanctions-list match (MBAL tags about 10.5 lakh addresses with it,
# while official lists name a few hundred crypto addresses); it is shown as "linked to a sanctioned service
# (unverified)". MBAL labels are research leads with no stated licence or per-row source: they are shown as
# UNVERIFIED context and are not used in risk scores.
import sqlite3
import threading
from datetime import datetime, timezone

NETWORKS = {"ethereum_mainnet": "ethereum", "bitcoin_mainnet": "bitcoin", "bnb_chain_mainnet": "bnb-smart-chain",
            "polygon_mainnet": "polygon", "avalanche_c_chain": "avalanche-c"}
SOURCE = "MBAL (Kaggle yidongchaintoolai/mbal-10m-crypto-address-label-dataset)"
SOURCE_URL = "https://www.kaggle.com/datasets/yidongchaintoolai/mbal-10m-crypto-address-label-dataset"
CATEGORY_TEXT = {"sanctioned": "linked to a sanctioned service (unverified, not a sanctions-list match)"}
STATUS: dict = {"state": "idle"}
_LOCK = threading.Lock()


def mbal_db_path():
    return database_path().parent / "mbal.sqlite3"


def _connect_mbal(readonly: bool = False):
    p = mbal_db_path()
    if readonly:
        if not p.exists():
            return None
        db = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    else:
        db = sqlite3.connect(p, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def run_import(path, actor: dict) -> dict:
    started = datetime.now(timezone.utc)
    tmp = mbal_db_path().with_suffix(".building")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.execute("PRAGMA journal_mode=OFF")
    db.execute("PRAGMA synchronous=OFF")
    db.execute("""CREATE TABLE mbal (address TEXT NOT NULL, network TEXT NOT NULL, categories TEXT NOT NULL, entity TEXT NOT NULL,
                  PRIMARY KEY (address, network)) WITHOUT ROWID""")
    rows = skipped = 0
    by_net: Counter = Counter()
    batch = []
    with zipfile.ZipFile(path) as zf:
        member = _address_member(zf)
        if not member:
            raise ValueError("No address file in the zip")
        with zf.open(member) as fh:
            reader = csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace", newline=""))
            for r in reader:
                rows += 1
                net = NETWORKS.get((r.get("chain") or "").strip())
                addr = (r.get("address") or "").strip().lower()
                if not net or not addr or len(addr) > 100:
                    skipped += 1
                    continue
                cats = ",".join(sorted({c.strip().strip("'\"") for c in (r.get("categories") or "").strip("[]").split(",") if c.strip()}))[:200]
                batch.append((addr, net, cats, (r.get("entity") or "").strip()[:120]))
                by_net[net] += 1
                if len(batch) >= 100_000:
                    db.executemany("INSERT OR REPLACE INTO mbal VALUES (?,?,?,?)", batch)
                    db.commit()
                    batch = []
                    STATUS.update(rows_read=rows)
                    if _free() < 400 * 1024 * 1024:
                        db.close()
                        tmp.unlink(missing_ok=True)
                        raise OSError("The volume is nearly full; import stopped and the partial file removed")
    if batch:
        db.executemany("INSERT OR REPLACE INTO mbal VALUES (?,?,?,?)", batch)
    db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    stored = db.execute("SELECT COUNT(*) FROM mbal").fetchone()[0]
    db.executemany("INSERT INTO meta VALUES (?,?)", [("imported_at", started.isoformat()), ("rows_read", str(rows)),
                                                     ("stored", str(stored)), ("source", SOURCE)])
    db.commit()
    db.close()
    tmp.replace(mbal_db_path())
    stats = {"rows_read": rows, "stored": stored, "skipped": skipped, "by_network": dict(by_net),
             "bytes": mbal_db_path().stat().st_size, "seconds": int((datetime.now(timezone.utc) - started).total_seconds())}
    audit.record_standalone("dataset.mbal_imported", actor=actor, target_type="dataset", target_id="mbal", details=stats)
    return stats


def _worker(path, actor):
    try:
        STATUS.update(state="done", **run_import(path, actor))
    except Exception as exc:  # reported to the Super Admin through /import-status
        STATUS.update(state="failed", error=f"{type(exc).__name__}: {str(exc)[:200]}")


@router.post("/import", status_code=202)
def start_import(user=Depends(require_roles(SUPER_ADMIN))):
    p = staged_path()
    if not p.exists():
        raise HTTPException(status_code=404, detail="Nothing staged: fetch or upload the zip first")
    if _free() < 1800 * 1024 * 1024:
        raise HTTPException(status_code=507, detail="Less than 1.8 GB free on the volume; nothing imported")
    with _LOCK:
        if STATUS.get("state") == "running":
            raise HTTPException(status_code=409, detail="An import is already running")
        STATUS.clear()
        STATUS.update(state="running", started_at=datetime.now(timezone.utc).isoformat(), rows_read=0)
    threading.Thread(target=_worker, args=(p, {k: user.get(k) for k in ("id", "email", "role", "tenant_id")}), daemon=True).start()
    return {"state": "running", "note": "Import runs on the server; check /import-status. The site keeps working meanwhile."}


@router.get("/import-status")
def import_status(user=Depends(require_roles(SUPER_ADMIN))):
    out = dict(STATUS)
    db = _connect_mbal(readonly=True)
    if db is not None:
        with db:
            out["installed"] = {r["key"]: r["value"] for r in db.execute("SELECT key, value FROM meta")}
        db.close()
    return out


def lookup(network: str, addresses: list[str]) -> dict[str, dict]:
    """MBAL facts for addresses on one network, keyed by the address as given. Empty if MBAL is not installed."""
    if not addresses:
        return {}
    db = _connect_mbal(readonly=True)
    if db is None:
        return {}
    keys = {a.lower(): a for a in addresses if a}
    out = {}
    try:
        keyl = list(keys)
        for i in range(0, len(keyl), 500):
            part = keyl[i:i + 500]
            for r in db.execute(f"SELECT * FROM mbal WHERE network=? AND address IN ({','.join('?' * len(part))})", (network, *part)):
                cats = [c for c in r["categories"].split(",") if c]
                out[keys[r["address"]]] = {"categories": cats, "categories_text": [CATEGORY_TEXT.get(c, c.replace("_", " ")) for c in cats],
                                           "entity": r["entity"] or None, "classification": "UNVERIFIED", "source": SOURCE,
                                           "source_url": SOURCE_URL}
    except sqlite3.Error:
        return {}
    finally:
        db.close()
    return out
