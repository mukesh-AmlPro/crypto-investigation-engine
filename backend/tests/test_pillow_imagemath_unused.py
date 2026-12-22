"""Guards the CVE-2026-137940 audit exception in .github/workflows/security.yml.

The flaw is only reachable through Pillow's ImageMath. Delete this file together with the exception.
"""
from importlib import metadata
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_application_code_does_not_use_imagemath():
    sources = [p for root in (BACKEND, BACKEND.parent / "scripts") for p in root.rglob("*.py")
               if p != Path(__file__).resolve() and "site-packages" not in p.parts]
    assert len(sources) > 50, "source discovery is broken"
    users = [str(p) for p in sources if "ImageMath" in p.read_text(encoding="utf-8", errors="replace")]
    assert users == [], f"ImageMath is affected by CVE-2026-137940: {users}"


def test_reportlab_does_not_use_imagemath():
    files = [f for f in metadata.files("reportlab") or [] if f.suffix == ".py"]
    assert files, "reportlab file list is unavailable"
    users = [str(f) for f in files if "ImageMath" in f.locate().read_text(encoding="utf-8", errors="replace")]
    assert users == [], f"ImageMath is affected by CVE-2026-137940: {users}"
