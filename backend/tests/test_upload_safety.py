"""S1.8: without a virus scanner, evidence uploads accept only safe types, checked by their bytes."""
import io
import zipfile

import pytest

from app import upload_safety as us


def office(names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, "x")
    return buf.getvalue()


@pytest.mark.parametrize("data,name,kind", [
    (b"%PDF-1.7\n1 0 obj<<>>endobj", "report.pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n" + b"\0" * 20, "shot.png", "png"),
    (b"\xff\xd8\xff\xe0" + b"\0" * 20, "photo.jpg", "jpeg"),
    (b"GIF89a" + b"\0" * 10, "a.gif", "gif"),
    (b"RIFF\0\0\0\0WEBPVP8 ", "a.webp", "webp"),
    ("tx,amount\n0xabc,1.5\nनमस्ते,2\n".encode(), "export.csv", "text"),
    (b'{"a": 1}', "data.json", "text"),
    (office(["[Content_Types].xml", "word/document.xml"]), "memo.docx", "docx"),
    (office(["[Content_Types].xml", "xl/workbook.xml"]), "sheet.xlsx", "xlsx"),
])
def test_safe_types_are_accepted(data, name, kind):
    assert us.classify(data, name) == kind


@pytest.mark.parametrize("data,name,why", [
    (b"MZ\x90\x00" + b"\0" * 60, "invoice.pdf", "Programs"),
    (b"\x7fELF\x02\x01", "x", "Programs"),
    (b"echo hi", "run.bat", ".bat"),
    (b"alert(1)", "a.js", ".js"),
    (b"%PDF-1.4 /OpenAction << /S /JavaScript /JS (app.alert(1)) >>", "bad.pdf", "scripts"),
    (b"%PDF-1.4 /Launch /F (cmd.exe)", "launch.pdf", "launch"),
    (office(["[Content_Types].xml", "word/document.xml", "word/vbaProject.bin"]), "macro.docx", "macros"),
    (office(["a.txt"]), "bundle.docx", "ZIP archives"),
    (office(["a.txt"]), "bundle.zip", ".zip"),
    (b"<html><script>x</script></html>", "page.txt", "HTML"),
    (b"bin\x00ary", "notes.txt", "plain text"),
    (b"\xff\xfe\x00\x00", "u16.txt", "plain text"),
    (b"\x00\x01\x02", "blob.dat", "not accepted"),
])
def test_risky_types_are_refused(data, name, why):
    with pytest.raises(us.Refused) as exc:
        us.classify(data, name)
    assert why.lower() in str(exc.value).lower()


def test_check_can_be_switched_off_explicitly(monkeypatch):
    assert us.enabled() is True
    monkeypatch.setenv("AMLPRO_EVIDENCE_TYPE_CHECK", "off")
    assert us.enabled() is False
