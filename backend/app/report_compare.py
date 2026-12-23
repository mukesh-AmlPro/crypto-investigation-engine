"""Compare two exports of the same AMLPro report (roadmap S8.19.11).

Both files are checked first with the authenticity checker (S8.19.14): a file whose content no longer matches its own SHA-256 is
refused, so a difference is never the result of an edit after export. The comparison is structural: entries are matched by their own
identifier (id, transaction hash, address or file hash), and everything else is listed as added or removed. It says what changed, not
why, and not whether the change matters. Nothing is stored; the audit trail records who compared which report ids.
"""
from __future__ import annotations

import json
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app import audit
from app.auth import get_current_user
from app.report_signing import MAX_DOCUMENT_BYTES, content_hash_input, verify_document

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"])
MAX_CHANGES = 500
MAX_DEPTH = 25
MAX_TEXT = 300
# How to recognise the same entry in both files, most specific first. Used only when it is unique within each list.
KEYS = (("id",), ("tx_hash",), ("sha256",), ("network", "address"), ("address",), ("kind", "at"), ("type", "reference"), ("event_type", "created_at"))
NOTE = ("Differences between two exports. A change can come from new activity, a new data source answer, an updated label or list, or an "
        "analyst's edit. Read the reports before drawing a conclusion.")


def kind(doc: dict) -> str:
    if doc.get("type") == "evidence_manifest":
        return "evidence manifest"
    if doc.get("title") == "AMLPro forensic evidence report":
        return "forensic evidence report"
    return "case report" if isinstance(doc.get("case"), dict) else "report"


def subject(doc: dict) -> str:
    if isinstance(doc.get("case"), dict):
        return f"case {doc['case'].get('id')}"
    if doc.get("seed"):
        return f"{doc.get('network')} {doc['seed']}"
    return f"case {doc.get('case_id')}" if doc.get("case_id") else ""


def _show(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "…"


def _key(a: list, b: list) -> tuple | None:
    if not all(isinstance(x, dict) for x in a + b):
        return None
    for fields in KEYS:
        def values(items):
            return [tuple(x.get(f) for f in fields) for x in items]
        va, vb = values(a), values(b)
        if all(all(isinstance(v, (str, int)) and v != "" for v in t) for t in va + vb) and len(set(va)) == len(va) and len(set(vb)) == len(vb):
            return fields
    return None


class _Diff:
    def __init__(self):
        self.changes: list[dict] = []
        self.total = 0

    def add(self, path, what, before=None, after=None):
        self.total += 1
        if len(self.changes) < MAX_CHANGES:
            self.changes.append({"section": path[0] if path else "", "path": " › ".join(path[1:]), "change": what,
                                 "before": None if what == "added" else _show(before), "after": None if what == "removed" else _show(after)})

    def walk(self, a, b, path=(), depth=0):
        if not isinstance(a, (dict, list)) and a == b and type(a) is type(b):   # 1 and true are equal in Python, not in a report
            return
        if depth < MAX_DEPTH and isinstance(a, dict) and isinstance(b, dict):
            for k in list(a) + [k for k in b if k not in a]:
                if k not in b:
                    self.add((*path, str(k)), "removed", a[k])
                elif k not in a:
                    self.add((*path, str(k)), "added", after=b[k])
                else:
                    self.walk(a[k], b[k], (*path, str(k)), depth + 1)
        elif depth < MAX_DEPTH and isinstance(a, list) and isinstance(b, list):
            self._lists(a, b, path, depth)
        else:
            self.add(path, "changed", a, b)

    def _lists(self, a, b, path, depth):
        fields = _key(a, b) if a and b else None
        if fields:
            old = {tuple(x[f] for f in fields): x for x in a}
            new = {tuple(x[f] for f in fields): x for x in b}
            for k, x in old.items():
                name = " ".join(str(v) for v in k)
                if k in new:
                    self.walk(x, new[k], (*path, name), depth + 1)
                else:
                    self.add((*path, name), "removed", x)
            for k, x in new.items():
                if k not in old:
                    self.add((*path, " ".join(str(v) for v in k)), "added", after=x)
            return
        def tokens(items):
            return [json.dumps(x, sort_keys=True, default=str) for x in items]
        ta, tb = tokens(a), tokens(b)
        gone, came = Counter(ta) - Counter(tb), Counter(tb) - Counter(ta)
        if ta != tb and not gone and not came:
            self.add(path, "reordered", f"{len(a)} entries", f"{len(b)} entries in another order")
        for t in gone.elements():
            self.add(path, "removed", json.loads(t))
        for t in came.elements():
            self.add(path, "added", after=json.loads(t))


def compare(earlier, later) -> dict:
    checks = {}
    for name, doc in (("earlier", earlier), ("later", later)):
        try:
            c = verify_document(doc)
        except HTTPException as exc:
            raise HTTPException(status_code=422, detail=f"The {name} file: {exc.detail}")
        if c["verdict"] not in ("authentic", "unsigned_consistent"):
            raise HTTPException(status_code=422, detail=f"The {name} file cannot be compared: {c['note']}")
        checks[name] = {"report_id": c["report_id"], "generated_at": str(doc.get("generated_at") or "")[:40], "verdict": c["verdict"],
                        "content_sha256": c["recomputed_content_sha256"]}
    if kind(earlier) != kind(later):
        raise HTTPException(status_code=422, detail=f"These are different documents: a {kind(earlier)} and a {kind(later)}")
    diff, warnings = _Diff(), []
    diff.walk(content_hash_input(earlier), content_hash_input(later))
    if subject(earlier) != subject(later):
        warnings.append(f"The reports are about different subjects: {_show(subject(earlier))} and {_show(subject(later))}.")
    if checks["earlier"]["generated_at"] > checks["later"]["generated_at"]:
        warnings.append("The file given as earlier was generated after the other one. Swap them to read the changes in time order.")
    if "unsigned_consistent" in (checks["earlier"]["verdict"], checks["later"]["verdict"]):
        warnings.append("At least one file is not signed, so this comparison does not prove that AMLPro issued it.")
    return {"document_type": kind(later), "subject": _show(subject(later)), **checks, "identical": diff.total == 0, "total_changes": diff.total,
            "by_section": dict(Counter(c["section"] for c in diff.changes)), "changes": diff.changes, "truncated": diff.total > len(diff.changes),
            "warnings": warnings, "note": NOTE}


@router.post("/compare")
async def compare_reports(request: Request, user=Depends(get_current_user)):
    """Body: {"earlier": <JSON export>, "later": <JSON export>}, at most 5 MB each."""
    limit, body = 2 * MAX_DOCUMENT_BYTES, bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(status_code=413, detail="The two reports are larger than 10 MB together")
    try:
        data = json.loads(bytes(body))
    except (ValueError, RecursionError):
        raise HTTPException(status_code=422, detail="Send two AMLPro report JSON files")
    if not isinstance(data, dict) or set(data) != {"earlier", "later"}:
        raise HTTPException(status_code=422, detail="Send exactly two reports: earlier and later")
    try:
        result = await run_in_threadpool(compare, data["earlier"], data["later"])
    except RecursionError:
        raise HTTPException(status_code=422, detail="These files are nested too deeply to compare")
    audit.record_standalone("report.compared", actor=user, target_type="report", target_id=result["later"]["report_id"],
                            details={"earlier": result["earlier"]["report_id"], "total_changes": result["total_changes"]})
    return result
