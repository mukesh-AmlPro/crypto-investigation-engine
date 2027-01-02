"""Wallet history download (master prompt section 14). All chain data here is TEST FIXTURE data."""
import csv
import io
import threading

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth import get_current_user, require_recent_authentication
from app.chains.base import ChainAdapter, ChainError, transfer
from app.chains.validation import InvalidAddress
from app.intel import history_export
from app.main import app

GOOD = [f"tb1-wallet-{i}" for i in range(10)]
INVESTIGATOR = {"id": "inv-1", "email": "inv@example.test", "display_name": "Inv", "role": "investigator",
                "tenant_id": "default", "is_active": True, "created_at": "2026-01-01"}
OTHER_INVESTIGATOR = {**INVESTIGATOR, "id": "inv-2", "email": "inv2@example.test"}


class FakeChain(ChainAdapter):
    """TEST FIXTURE adapter: 3 pages of 2 transfers for most wallets."""
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test data"}]
    history_note = "test fixture coverage note"
    pages = 3
    calls = 0

    def validate(self, address):
        if not address.startswith("tb1-"):
            raise InvalidAddress(f"Not a valid {self.name} address")
        return address

    async def history(self, address, limit=50, cursor=None):
        FakeChain.calls += 1
        if address == "tb1-empty":
            return self.history_result(address, [], complete=True)
        if address == "tb1-broken":
            raise ChainError("TEST FIXTURE source unavailable")
        page = int(cursor or 0)
        items = [transfer("bitcoin", f"{address}-tx{page}-{n}", from_address=address if n else "tb1-peer",
                          to_address="tb1-peer" if n else address, amount=str(page + n + 1), asset="BTC",
                          timestamp=f"2026-0{page + 1}-1{n}T00:00:00+00:00", fee="0.0001", status="confirmed",
                          block=100 + page, source="TEST FIXTURE", address=address) for n in range(2)]
        nxt = str(page + 1) if page + 1 < self.pages else None
        return self.history_result(address, items, next_cursor=nxt, complete=True if not nxt else None)


@pytest.fixture(autouse=True)
def fake_chain(monkeypatch):
    monkeypatch.setattr(history_export, "get_adapter", lambda n: FakeChain())
    FakeChain.pages, FakeChain.calls = 3, 0
    yield


def as_user(user):
    app.dependency_overrides[get_current_user] = lambda: user


def body(addresses, fmt="csv", **extra):
    return {"network": "bitcoin", "addresses": "\n".join(addresses), "format": fmt, **extra}


def test_preview_validates_dedupes_and_does_not_use_quota():
    as_user(INVESTIGATOR)
    client = TestClient(app)
    r = client.post("/api/v1/intel/history/preview",
                    json={"network": "bitcoin", "addresses": f"{GOOD[0]}\n{GOOD[0]}\n{GOOD[1]}, tb1-empty"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["meta"]["duplicates_removed"] == [GOOD[0]]
    assert [w["address"] for w in d["wallets"]] == [GOOD[0], GOOD[1], "tb1-empty"]
    assert d["wallets"][0]["transfers_retrieved"] == 2 and d["wallets"][0]["more_available"] is True
    assert d["wallets"][2]["status"] == "empty"
    assert d["wallets"][0]["preview_rows"][0]["usd_value"] is None
    assert d["quota"]["used"] == 0 and d["quota"]["remaining"] == 3


def test_invalid_and_wrong_network_addresses_are_rejected():
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export", json=body([GOOD[0], "0xNotBitcoin"]))
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "invalid_addresses"
    assert r.json()["detail"]["invalid"][0]["address"] == "0xNotBitcoin"
    assert history_export.quota_status(INVESTIGATOR)["used"] == 0


def test_unsupported_network_and_empty_input():
    as_user(INVESTIGATOR)
    client = TestClient(app)
    assert client.post("/api/v1/intel/history/export", json={**body([GOOD[0]]), "network": "dogwifcoin"}).status_code == 404
    assert client.post("/api/v1/intel/history/export", json=body([" ", ""])).status_code == 422
    bad_dates = client.post("/api/v1/intel/history/export", json=body([GOOD[0]], date_from="2026-05-01", date_to="2026-01-01"))
    assert bad_dates.status_code == 422


def test_address_limit_per_request():
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export", json=body(GOOD[:6]))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many_addresses"


def read(text: str):
    """The comment lines at the top of a wallet CSV, and its rows."""
    lines = text.splitlines(keepends=True)
    return [x.strip() for x in lines if x.startswith("# ")], list(csv.DictReader(io.StringIO("".join(x for x in lines if not x.startswith("# ")))))


def test_csv_export_fields_filters_and_provenance():
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export",
                             json=body([GOOD[0]], direction="out", date_from="2026-02-01", date_to="2026-12-31"))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    notes, rows = read(r.text)
    assert notes[1] == "# Filters: 2026-02-01 to 2026-12-31; direction out; assets all." and len(notes) == 3 and GOOD[0] in notes[2]
    assert list(rows[0].keys()) == history_export.FIELDS
    # Pages 2 and 3 only (date filter), outgoing only (direction filter).
    assert {row["tx_hash"] for row in rows} == {f"{GOOD[0]}-tx1-1", f"{GOOD[0]}-tx2-1"}
    assert all(row["direction"] == "out" and row["usd_value"] == "" for row in rows)
    assert rows[0]["explorer_url"].startswith("https://mempool.space/tx/")
    assert rows[0]["data_source"] == "TEST FIXTURE"
    import hashlib
    assert r.headers["X-Content-SHA256"] == hashlib.sha256(r.content).hexdigest()
    assert r.headers["X-AMLPro-Partial"] == "false"


def test_xlsx_has_summary_and_one_sheet_per_wallet():
    from openpyxl import load_workbook
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export", json=body([GOOD[0], GOOD[1], "tb1-empty"], "xlsx"))
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames[0] == "Summary" and len(wb.sheetnames) == 4
    summary = [[c.value for c in row] for row in wb["Summary"].iter_rows()]
    flat = " ".join(str(v) for row in summary for v in row if v)
    assert "Extracted at (UTC)" in flat and "TEST FIXTURE" in flat and "USD value not included" in flat
    wallet_sheet = wb[wb.sheetnames[1]]
    assert [c.value for c in wallet_sheet[1]] == history_export.FIELDS
    assert wallet_sheet.max_row == 1 + 6  # 3 pages x 2 transfers
    assert wb[wb.sheetnames[3]].max_row == 1  # empty wallet: header only


def test_pdf_summary_export():
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export", json=body([GOOD[0]], "pdf"))
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_partial_history_is_flagged(monkeypatch):
    from app import platform_settings
    monkeypatch.setitem(platform_settings.SETTINGS, "history_max_pages_per_address", (2, 1, 40, "test"))
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export", json=body([GOOD[0]]))
    assert r.status_code == 200
    assert r.headers["X-AMLPro-Partial"] == "true"
    notes, rows = read(r.text)
    assert len(rows) == 4 and "NOT COMPLETE: partial" in notes[2]  # said in the file itself, not only in a header of the download (S2.16)


def test_large_history_respects_page_cap():
    FakeChain.pages = 100
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export", json=body([GOOD[0]]))
    assert r.status_code == 200
    assert FakeChain.calls == 10  # default history_max_pages_per_address
    assert r.headers["X-AMLPro-Partial"] == "true"


def test_monthly_quota_is_enforced_and_shown():
    as_user(INVESTIGATOR)
    client = TestClient(app)
    for i in range(3):
        assert client.post("/api/v1/intel/history/export", json=body([GOOD[i]])).status_code == 200
    q = client.get("/api/v1/intel/history/quota").json()
    assert q["used"] == 3 and q["remaining"] == 0
    blocked = client.post("/api/v1/intel/history/export", json=body([GOOD[4]]))
    assert blocked.status_code == 429 and blocked.json()["detail"]["code"] == "quota_exceeded"
    # Quotas are per account: another Investigator is unaffected.
    as_user(OTHER_INVESTIGATOR)
    assert client.post("/api/v1/intel/history/export", json=body([GOOD[4]])).status_code == 200


def test_failed_download_does_not_use_quota():
    as_user(INVESTIGATOR)
    r = TestClient(app).post("/api/v1/intel/history/export", json=body(["tb1-broken"]))
    assert r.status_code == 502 and r.json()["detail"]["code"] == "history_unavailable"
    assert history_export.quota_status(INVESTIGATOR)["used"] == 0


def test_concurrent_requests_cannot_exceed_quota():
    req = history_export.ExportRequest(**body([GOOD[0]]))
    results = []

    def attempt(i):
        try:
            results.append(history_export._reserve(INVESTIGATOR, f"hash-{i}", req, 1))
        except HTTPException as exc:
            results.append(exc.status_code)

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(isinstance(r, str) for r in results) == 3
    assert results.count(429) == 5


def test_duplicate_in_flight_request_is_rejected():
    req = history_export.ExportRequest(**body([GOOD[0]]))
    history_export._reserve(INVESTIGATOR, "same", req, 1)
    with pytest.raises(HTTPException) as exc:
        history_export._reserve(INVESTIGATOR, "same", req, 1)
    assert exc.value.status_code == 409


def test_downloads_list_is_private_to_each_investigator():
    as_user(INVESTIGATOR)
    client = TestClient(app)
    client.post("/api/v1/intel/history/export", json=body([GOOD[0]]))
    assert len(client.get("/api/v1/intel/history/downloads").json()["items"]) == 1
    as_user(OTHER_INVESTIGATOR)
    assert client.get("/api/v1/intel/history/downloads").json()["items"] == []


def test_super_admin_changes_quotas_and_is_not_limited():
    client = TestClient(app)  # default test user is the Super Admin
    assert client.get("/api/v1/intel/history/quota").json()["unlimited"] is True
    r = client.put("/api/v1/admin/settings", json={"values": {"history_downloads_per_month": 1,
                                                               "history_max_addresses_per_request": 2}})
    assert r.status_code == 200, r.text
    assert client.put("/api/v1/admin/settings", json={"values": {"history_downloads_per_month": -1}}).status_code == 422
    assert client.put("/api/v1/admin/settings", json={"values": {"unknown_key": 1}}).status_code == 422
    as_user(INVESTIGATOR)
    assert client.get("/api/v1/intel/history/quota").json()["limit"] == 1
    assert client.post("/api/v1/intel/history/export", json=body(GOOD[:3])).status_code == 422
    assert client.post("/api/v1/intel/history/export", json=body(GOOD[:2])).status_code == 200
    assert client.post("/api/v1/intel/history/export", json=body(GOOD[2:3])).status_code == 429
    # Investigators cannot read or change settings.
    assert client.get("/api/v1/admin/settings").status_code == 403
    assert client.put("/api/v1/admin/settings", json={"values": {"history_downloads_per_month": 99}}).status_code == 403


def test_unauthenticated_access_is_rejected():
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_recent_authentication, None)
    client = TestClient(app)
    assert client.get("/api/v1/intel/history/quota").status_code == 401
    assert client.post("/api/v1/intel/history/export", json=body([GOOD[0]])).status_code in (401, 403)
    assert client.get("/api/v1/admin/settings").status_code == 401
