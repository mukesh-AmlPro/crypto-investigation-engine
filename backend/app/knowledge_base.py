"""Financial-crime knowledge base (roadmap S13.1).

Short, versioned typology guides kept as Markdown files in app/knowledge (front matter: title, version, updated).
Each guide states the pattern, on-chain signs, investigation steps and cautions, kept separate from case data.
Served publicly read-only at /api/v1/public/guides and shown at /guides. Editing a guide means a reviewed change in
the repository, so every version is in git history.
"""
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/v1/public/guides", tags=["Public website"])
DIR = Path(__file__).parent / "knowledge"


def _load(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    meta, body = {}, text
    if text.startswith("---"):
        head, _, body = text[3:].partition("\n---")
        for line in head.strip().splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    return {"slug": path.stem, "title": meta.get("title", path.stem), "version": int(meta.get("version", 1)),
            "updated": meta.get("updated"), "body": body.strip()}


@router.get("")
def list_guides():
    items = [_load(p) for p in sorted(DIR.glob("*.md"))]
    return {"items": [{k: g[k] for k in ("slug", "title", "version", "updated")} for g in items],
            "note": "General typology guidance for investigators. Not legal advice; patterns are leads, not proof."}


@router.get("/{slug}")
def get_guide(slug: str):
    if not slug.replace("-", "").isalnum():
        raise HTTPException(status_code=404, detail="Guide not found")
    path = DIR / f"{slug}.md"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Guide not found")
    return _load(path)
