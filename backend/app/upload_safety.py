"""Evidence file type allowlist (roadmap S1.8, owner decision 2026-12-11: accept uploads without a ClamAV daemon).

Without a virus scanner, the safest free control is to accept only file types investigators need and that cannot
run code when opened, and to check the file's actual bytes rather than its name or declared type:

* PDF (rejected if it contains JavaScript, launch actions or embedded files);
* images: PNG, JPEG, GIF, WebP;
* plain text: TXT, CSV, TSV, JSON, Markdown, log (UTF-8, no binary bytes);
* Word and Excel (DOCX, XLSX), rejected if they contain macros (vbaProject.bin) or embedded objects.

Everything else (executables, scripts, archives, macro documents, HTML, SVG and unknown formats) is refused with a
plain reason. A configured ClamAV scan (app.malware) still runs in addition. Turn the check off only with
AMLPRO_EVIDENCE_TYPE_CHECK=off.
"""
from __future__ import annotations

import io
import os
import zipfile

TEXT_EXT = {".txt", ".csv", ".tsv", ".json", ".md", ".log"}
BLOCKED_EXT = {".exe", ".dll", ".com", ".scr", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
               ".hta", ".lnk", ".jar", ".apk", ".sh", ".py", ".html", ".htm", ".svg", ".docm", ".xlsm", ".pptm", ".iso",
               ".zip", ".rar", ".7z", ".gz", ".tar"}
PDF_DANGER = (b"/JavaScript", b"/JS", b"/Launch", b"/EmbeddedFile", b"/OpenAction /JavaScript")
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_UNCOMPRESSED = 200 * 1024 * 1024


class Refused(ValueError):
    pass


def enabled() -> bool:
    return os.getenv("AMLPRO_EVIDENCE_TYPE_CHECK", "on").strip().lower() not in {"0", "off", "false", "no"}


def _ext(name: str) -> str:
    name = (name or "").lower()
    return name[name.rfind("."):] if "." in name else ""


def _office(data: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
    except zipfile.BadZipFile:
        raise Refused("The file looks like an Office document but could not be read.") from None
    if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED:
        raise Refused("The document expands to too many files or too much data.")
    names = [i.filename.lower() for i in infos]
    if "[content_types].xml" not in names:
        raise Refused("ZIP archives are not accepted; upload the files inside it one by one.")
    if any(n.endswith("vbaproject.bin") for n in names):
        raise Refused("Documents with macros are not accepted. Save it as a normal .docx or .xlsx (or PDF) and upload again.")
    if any("/embeddings/" in n or n.endswith(".bin") and "activex" in n for n in names):
        raise Refused("Documents with embedded objects are not accepted. Save it as PDF and upload again.")
    if any(n.startswith("word/") for n in names):
        return "docx"
    if any(n.startswith("xl/") for n in names):
        return "xlsx"
    raise Refused("Only Word (.docx) and Excel (.xlsx) documents are accepted.")


def classify(data: bytes, filename: str) -> str:
    """Return the detected kind, or raise Refused with a reason the investigator can act on."""
    ext = _ext(filename)
    if ext in BLOCKED_EXT:
        raise Refused(f"{ext} files are not accepted as evidence because they can contain code. "
                      "Upload a PDF, image, text/CSV, .docx or .xlsx instead.")
    head = data[:16]
    if head.startswith(b"MZ") or head.startswith(b"\x7fELF") or head[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
        raise Refused("Programs are not accepted as evidence.")
    if head.startswith(b"%PDF-"):
        if any(marker in data for marker in PDF_DANGER):
            raise Refused("This PDF contains scripts, launch actions or attached files. Print it to a new PDF and upload that.")
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if head.startswith(b"PK\x03\x04"):
        return _office(data)
    if ext in TEXT_EXT or not ext:
        if b"\x00" in data:
            raise Refused("The file is not plain text.")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise Refused("Text files must be UTF-8.") from None
        lowered = data[:4096].lower()
        if b"<script" in lowered or b"<html" in lowered or b"<svg" in lowered:
            raise Refused("HTML and SVG are not accepted. Save the page as PDF and upload that.")
        return "text"
    raise Refused("This file type is not accepted as evidence. Upload a PDF, image (PNG, JPEG, GIF, WebP), "
                  "text/CSV/JSON, .docx or .xlsx.")
