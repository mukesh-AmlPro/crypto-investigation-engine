"""Addresses from a document (S7.21.12). Documents are built here; addresses are public format examples or derived ones."""
import io
import json
import zipfile

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.chains.validation import crc16_xmodem, v_evm
from app.db import connect
from app.intel import document_addresses as da
from app.main import app

client = TestClient(app)
URL = "/api/v1/intel/screen/document"
BTC = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"           # BIP-173 test vector
EVM = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"           # EIP-55 test vector
BAD_EVM = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD"       # last letter's case changed


def ton_address():
    import base64
    body = b"\x11\x00" + b"\xfb\xef\xbe" * 10 + b"\xff\xff"
    return base64.urlsafe_b64encode(body + crc16_xmodem(body).to_bytes(2, "big")).decode()


def docx(document, **parts):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{document}</w:body></w:document>")
        for name, body in parts.items():
            z.writestr(f"word/{name}.xml", f"<w:ftr {ns}>{body}</w:ftr>")
    return buf.getvalue()


def xlsx(fill):
    book, buf = openpyxl.Workbook(), io.BytesIO()
    fill(book)
    book.save(buf)
    return buf.getvalue()


def upload(data, name="list.txt", authorised="true"):
    return client.post(URL, files={"file": (name, data, "application/octet-stream")}, data={"authorised": authorised})


def test_text_lists_each_address_once_with_networks_and_places():
    text = f"Client: Test Person\npaid {EVM}, then {BTC}.\nagain {EVM.lower()}\nalice.near"
    d = upload(text.encode()).json()
    assert [a["address"] for a in d["addresses"]] == [EVM.lower(), BTC]
    evm, btc = d["addresses"]
    assert evm["occurrences"] == 2 and evm["locations"] == ["line 2", "line 3"]
    assert "ethereum" in evm["networks"] and "polygon" in evm["networks"] and "aptos" not in evm["networks"]
    assert btc["networks"] == ["bitcoin"]
    assert d["complete"] is True and d["rejected"] == []
    assert "Test Person" not in json.dumps(d)
    assert "nothing has been screened" in d["note"] and "alice.near" in d["coverage"]


def test_failed_checksum_is_reported_and_not_listed():
    d = upload(f"{BAD_EVM}\n{BTC[:-1]}5\nplain words only".encode()).json()
    assert d["addresses"] == [] and d["rejected_total"] == 2
    assert [r["location"] for r in d["rejected"]] == ["line 1", "line 2"]


def test_hash_shaped_values_are_flagged_and_ton_punctuation_is_kept():
    ton = ton_address()
    assert "-" in ton or "_" in ton
    d = upload(f"{'0x' + 'ab' * 32} {ton}".encode()).json()
    items = {a["address"]: a for a in d["addresses"]}
    assert items["0x" + "ab" * 32]["could_be_transaction_hash"] is True
    assert items[ton]["networks"] == ["ton"] and items[ton]["could_be_transaction_hash"] is False


def test_word_joins_split_runs_and_reads_tables_and_footers_but_not_deleted_text():
    body = (f"<w:p><w:r><w:t>{BTC[:10]}</w:t></w:r><w:r><w:t>{BTC[10:]}</w:t></w:r></w:p>"
            f"<w:p><w:del><w:r><w:delText>{EVM}</w:delText></w:r></w:del></w:p>")
    footer = f"<w:tbl><w:tr><w:tc><w:p><w:r><w:t>{v_evm('0x' + '12' * 20)}</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    d = upload(docx(body, footer1=footer), "memo.docx").json()
    assert [(a["address"], a["locations"]) for a in d["addresses"]] == [
        (BTC, ["paragraph 1"]), ("0x" + "12" * 20, ["footer1, paragraph 1"])]


def test_excel_reports_the_cell_on_every_sheet_including_hidden():
    def fill(book):
        book.active.title = "Payments"
        book.active["C5"] = f"sent to {EVM}"
        book.active["A1"] = 12345
        hidden = book.create_sheet("Old")
        hidden.sheet_state = "hidden"
        hidden["B2"] = BTC
    d = upload(xlsx(fill), "book.xlsx").json()
    assert [a["locations"] for a in d["addresses"]] == [["Payments!C5"], ["Old!B2"]]


def test_limits_are_reported_as_incomplete(monkeypatch):
    lines = "\n".join("0x" + f"{i:040x}" for i in range(1, 6)).encode()
    monkeypatch.setattr(da, "MAX_ADDRESSES", 3)
    d = upload(lines).json()
    assert len(d["addresses"]) == 3 and d["complete"] is False and "first 3 addresses" in d["limits"][0]
    monkeypatch.setattr(da, "MAX_TOKENS", 2)
    d = upload(lines).json()
    assert len(d["addresses"]) == 2 and "address-shaped strings" in d["limits"][0]
    monkeypatch.setattr(da, "MAX_CELLS", 2)
    d = upload(xlsx(lambda b: b.active.append(["x", "y", BTC])), "b.xlsx").json()
    assert d["addresses"] == [] and d["complete"] is False


@pytest.mark.parametrize("data,name,status", [
    (b"", "a.txt", 400), (b"%PDF-1.7\n1 0 obj", "a.pdf", 415), (b"\x89PNG\r\n\x1a\n", "a.png", 415),
    (b"MZ\x90", "a.txt", 415), (b"PK\x03\x04broken", "a.docx", 415), (b"x" * (da.MAX_BYTES + 1), "a.txt", 413),
])
def test_unsupported_files_are_refused(data, name, status):
    assert upload(data, name).status_code == status


def test_damaged_hostile_or_oversized_office_files_are_refused(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", '<!DOCTYPE d [<!ENTITY a "aaaa">]><d>&a;</d>')
    assert upload(buf.getvalue(), "entity.docx").status_code == 422
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "not xml")
    assert upload(buf.getvalue(), "broken.xlsx").status_code == 422
    monkeypatch.setattr(da, "MAX_UNCOMPRESSED", 100)
    assert upload(docx("<w:p/>" * 50), "big.docx").status_code == 422


def test_authorisation_must_be_confirmed_and_the_audit_holds_no_document_text():
    assert upload(BTC.encode(), authorised="false").status_code == 422
    assert upload(f"Test Person {BTC}".encode(), "Test Person.txt").status_code == 200
    with connect() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM audit_log WHERE action='screening.document_read'")]
        usage = db.execute("SELECT name FROM sqlite_master WHERE name='search_usage'").fetchone()
        used = db.execute("SELECT COUNT(*) FROM search_usage").fetchone()[0] if usage else 0
    assert len(rows) == 1 and used == 0  # reading a document uses no search allowance
    assert "Test Person" not in json.dumps(rows, default=str) and BTC not in json.dumps(rows, default=str)


def test_sign_in_is_required():
    from app.auth import get_current_user
    app.dependency_overrides.pop(get_current_user, None)
    assert upload(BTC.encode()).status_code == 401
