"""S10.8.02. Local evidence packs and isolated cases only."""
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import directory
from app.main import app
from test_case_management import client  # noqa: F401

URL = "/api/v1/osint/wallet-mentions"


def query(pack="official_fbi_bybit_2025"):
    record = directory._pack(pack)["entries"][0]
    return {k: record[k] for k in ("network", "address")}


def find(client, payload):
    response = client.post(URL, json=payload)
    assert response.status_code == 200
    return response.json()


def test_local_pair_only_and_canonical_evidence(client, monkeypatch):
    import httpx

    async def offline(*args, **kwargs):
        raise AssertionError("unexpected provider call")

    monkeypatch.setattr(httpx.AsyncClient, "send", offline)
    q = query()
    result = find(client, {**q, "address": "0x" + q["address"][2:].upper()})
    assert result["status"] == "complete" and result["coverage"]["sources"] == 6
    assert result["address"] == q["address"].lower()
    assert result["exact_origins"] == 1 and result["retrieved_at"]
    evidence, = result["items"]
    assert evidence["source_class"] == "Official advisory" and evidence["match"] == "exact"
    assert evidence["published_on"] == "2025-02-26" and evidence["url"].startswith("https://www.ic3.gov/")
    assert evidence["scope"] and evidence["licence"] and evidence["review"] and evidence["source_id"]
    assert len(evidence["sha256"]) == 64 and evidence["address"] == result["address"]
    assert find(client, q)["items"] == result["items"]
    for other in ({**q, "network": "polygon"}, {**q, "address": "0x" + "a2" * 20}):
        miss = find(client, other)
        assert miss["items"] == [] and miss["exact_origins"] == 0 and "safe" in miss["note"]


def test_bad_query_or_anonymous_session_is_rejected(client, monkeypatch):
    from app.auth import get_current_user

    q = query()
    with monkeypatch.context() as real_auth:
        real_auth.delitem(app.dependency_overrides, get_current_user, raising=False)
        assert TestClient(app).post(URL, json=q).status_code in (401, 403)
    for invalid in ({}, {"address": q["address"]}, {**q, "network": "bitcoin"},
                    {**q, "address": "person@example.test"}, {**q, "network": "not-a-network"},
                    {**q, "address": q["address"] + "b"}, {**q, "name": "TEST FIXTURE"}):
        assert client.post(URL, json=invalid).status_code == 422


def test_community_sources_are_separate_from_government_claims(client):
    for pack in ("community_mew_darklist", "bitcoin_mining_pools"):
        q = query(pack)
        rows = find(client, q)["items"]
        match = next(r for r in rows if r["source_id"] == pack)
        assert match["source_class"] == "Community dataset" and "MIT" in match["licence"]
        assert match["scope"] and match["version"] and match["url"].startswith("https://github.com/")
    court = find(client, query("official_us_forfeiture"))["items"]
    assert any(r["source_class"] == "Civil filing" and "allegation" in r["scope"].lower() for r in court)


def test_ten_mirrors_only_count_once_and_a_correction_is_preserved(client):
    from app.intel import wallet_mentions as mentions

    hit = find(client, query())["items"][0]
    copies = [{**deepcopy(hit), "url": f"https://mirror-{i}.example/notice"} for i in range(10)]
    rows = mentions.group_records(copies)
    assert len(rows) == 1 and rows[0]["copies"] == 10 and len(rows[0]["urls"]) == 10
    correction = {**hit, "label": "TEST FIXTURE corrected scope", "review": "corrected"}
    corrected = mentions.group_records([hit, correction])
    assert len(corrected) == 2 and len({r["origin"] for r in corrected}) == 1
    assert len({r["sha256"] for r in corrected}) == 2
    rows = mentions.group_records([*copies, {**correction, "url": copies[-1]["url"]}])
    assert len(rows) == 2 and len({r["origin"] for r in rows}) == 1
    assert rows == mentions.group_records([{**correction, "url": copies[-1]["url"]}, *reversed(copies)])


def test_case_citation_is_reconstructed_and_bound_to_the_network(client):
    q = query()
    item, = find(client, q)["items"]
    case_id = client.post("/api/v1/cases", json={"title": "TEST FIXTURE local reference"}).json()["id"]
    path = f"/api/v1/cases/{case_id}/evidence"
    request = {"evidence_type": "osint wallet mention", "label": "forged", "description": "forged",
               "source_url": "https://example.test/forged", "reference": item["reference"]}
    for ref in (item["reference"].replace("ethereum:", "polygon:"), item["reference"][:-2] + "ff00"):
        assert client.post(path, json={**request, "reference": ref}).status_code in (409, 422)
    r = client.post(path, json=request)
    assert r.status_code == 201
    evidence = r.json()
    assert evidence["verification_status"] == "unverified" and evidence["source_url"] == item["url"]
    assert item["sha256"] in evidence["description"] and "2025-02-26" in evidence["description"]
    assert "forged" not in str(evidence) and evidence["retrieved_at"]
    assert evidence["captured_at"] is None and evidence["published_at"] is None
    assert len(client.get(path.rsplit("/", 1)[0]).json()["evidence"]) == 1
    with connect() as db:
        db.execute("UPDATE cases SET status='closed' WHERE id=?", (case_id,))
    assert client.post(path, json=request).status_code == 409
    with connect() as db:
        db.execute("UPDATE cases SET tenant_id='other' WHERE id=?", (case_id,))
    assert client.post(path, json=request).status_code == 404


def test_ambiguous_address_is_not_an_exact_match_and_missing_sources_are_reported(monkeypatch):
    from app.intel import wallet_mentions as m

    q = query()
    hit, = m.search(**q, disabled=set())["items"]
    unknown = {**hit, "network": None, "match": "ambiguous"}
    records = m._index([unknown, {**unknown, "address": hit["address"][:-1] + "X"}])

    def one_source(key):
        if key != "filings":
            raise OSError("unavailable")
        return records

    monkeypatch.setattr(m, "_source_index", one_source)
    result = m.search(**q, disabled=set())
    assert result["status"] == "partial" and set(result["coverage"]["unavailable"]) >= set(m.COMMUNITY)
    assert result["exact_origins"] == 0
    item, = result["items"]
    assert item["match"] == "ambiguous" and not item["network"]
    assert item["address"] == hit["address"]
    disabled = m.search(**q, disabled=set(m.OFFICIAL))
    assert disabled["status"] == "unavailable" and disabled["items"] == []
    assert disabled["coverage"]["sources"] == 0 and set(disabled["coverage"]["disabled"]) == set(m.OFFICIAL)


def test_missing_attribution_and_unapproved_links_are_rejected(monkeypatch, tmp_path):
    from app.intel import wallet_mentions as m

    for bad in ("http://github.com/org", "https://github.com.example.test/", "https://user@github.com/",
                "https://github.com/path?secret=anything", "https://github.com/a#b", "https://github.com/a\\b"):
        assert not m._approved_url(bad, {"github.com"})
    pack = directory._pack("bitcoin_mining_pools")
    monkeypatch.setattr(directory, "_pack", lambda key: pack)
    monkeypatch.setattr(directory, "PACK_DIR", tmp_path)
    with pytest.raises(ValueError, match="attribution"):
        list(m._community_records("bitcoin_mining_pools"))


def test_disabled_source_and_module_also_prevent_case_citation(client, monkeypatch):
    q = query()
    item, = find(client, q)["items"]
    case_id = client.post("/api/v1/cases", json={"title": "TEST FIXTURE access"}).json()["id"]
    path = f"/api/v1/cases/{case_id}/evidence"
    request = {"evidence_type": "osint wallet mention", "label": "test", "reference": item["reference"]}
    monkeypatch.setenv("AMLPRO_OSINT_DISABLED_SOURCES", item["source_id"])
    partial = find(client, q)
    assert partial["status"] == "partial" and not partial["items"]
    assert client.post(path, json=request).status_code == 409
    monkeypatch.delenv("AMLPRO_OSINT_DISABLED_SOURCES")
    monkeypatch.setenv("AMLPRO_DISABLED_MODULES", "osint")
    assert client.post(URL, json=q).status_code == 403
    assert client.post(path, json=request).status_code == 403


def test_rate_limit_applies_and_the_audit_omits_addresses(client, monkeypatch):
    from app.intel import osint

    monkeypatch.setattr(osint, "HOURLY_LIMIT", 1)
    q = query()
    find(client, q)
    assert client.post(URL, json=q).status_code == 429
    with connect() as db:
        rows = db.execute("SELECT * FROM audit_log WHERE action='osint.wallet_mentions'").fetchall()
    assert len(rows) == 1 and q["address"].lower() not in str(dict(rows[0])).lower()


def test_all_bundled_mentions_point_to_a_valid_original_and_cite_without_guessing_dates():
    from app.case_management import EvidenceCreate
    from app.intel import wallet_mentions as m

    for key in m.SOURCES:
        pack = directory._pack(key)
        assert pack["entries"]
        for entry in pack["entries"]:
            address, network = entry["address"], entry["network"]
            if network not in m.ORDER:
                continue
            result = m.search(network, address, set())
            assert result["status"] == "complete"
            records = [r for r in result["items"] if r["source_id"] == key]
            assert records, key
            for r in records:
                assert r["match"] == "exact" and r["address"] == result["address"] and r["network"] == network
                assert r["checked_on"] == (entry.get("last_verified") or pack.get("last_verified"))
                if key in m.COMMUNITY:
                    assert r["published_on"] == (entry.get("publication_date") or None)
                assert r["url"] == (entry.get("source_url") or pack["source_url"])
                proof = EvidenceCreate(**m.citation(r["reference"], set()))
                assert proof.source_url == r["url"] and r["sha256"] in proof.description
                assert r["scope"] in proof.limitations and r["licence"] in proof.description


def compare_document(client, payload, data, suffix="", filename="TEST PRIVATE NAME.txt"):
    return client.post(URL + "/document" + suffix, data=payload,
                       files={"file": (filename, data, "application/octet-stream")})


def test_document_match_needs_consent_and_hides_other_content(client):
    import hashlib

    q = query()
    unrelated = "0x" + "ac" * 20
    content = f"TEST PRIVATE DATA\n{unrelated}\n{q['address']}\n{q['address']}".encode()
    assert compare_document(client, q, content).status_code == 422
    params = {**q, "authorised": "true"}
    result = compare_document(client, params, content)
    assert result.status_code == 200
    r = result.json()
    assert r["match"] == "ambiguous" and r["occurrences"] == 2 and r["locations"] == ["line 3", "line 4"]
    assert r["sha256"] == hashlib.sha256(content).hexdigest() and r["complete"] and r["retrieved_at"]
    assert r["address"] == q["address"].lower() and r["coverage"] and r["note"]
    assert "TEST PRIVATE" not in result.text and unrelated not in result.text
    with connect() as db:
        audit = str([dict(r) for r in db.execute("SELECT * FROM audit_log")])
        assert "TEST PRIVATE" not in audit and unrelated not in audit and q["address"].lower() not in audit.lower()
    assert compare_document(client, {**params, "network": "bitcoin"}, content).status_code == 422
    miss = compare_document(client, params, (q["address"] + "1").encode()).json()
    assert miss["match"] == "none" and not miss["locations"]
    assert compare_document(client, params, b"\x89PNG\r\n\x1a\n", filename="bad.png").status_code == 415
    assert compare_document(client, params, b"A" * (2 * 1024 * 1024 + 1)).status_code == 413


def test_document_coverage_and_file_identity_are_bound_to_citation(client, monkeypatch):
    from app.intel import document_addresses

    q = query()
    params = {**q, "authorised": "true"}
    content = f"TEST PRIVATE\n{q['address']}\n0x{'bc' * 20}".encode()
    monkeypatch.setattr(document_addresses, "MAX_ADDRESSES", 1)
    result = compare_document(client, params, content).json()
    assert result["limits"] and result["complete"] is False
    case_id = client.post("/api/v1/cases", json={"title": "TEST FIXTURE private location"}).json()["id"]
    path = f"/api/v1/cases/{case_id}"
    request = {**params, "case_id": case_id, "sha256": result["sha256"]}
    assert compare_document(client, request, content + b"\n", "/cite").status_code == 409
    miss = {**request, "address": "0x" + "cd" * 20}
    assert compare_document(client, miss, content, "/cite").status_code == 409
    assert not client.get(path).json()["evidence"]
    response = compare_document(client, request, content, "/cite")
    assert response.status_code == 201
    saved = response.json()
    assert saved["verification_status"] == "unverified" and "TEST PRIVATE" not in response.text
    assert saved["retrieved_at"] and not saved["captured_at"] and not saved["published_at"]
    assert result["sha256"] in saved["description"] and "line 2" in saved["description"]
    assert result["limits"][0] in saved["limitations"] and "network" in saved["limitations"]
    forged = {"label": "forged", "evidence_type": saved["evidence_type"], "reference": saved["reference"]}
    assert client.post(path + "/evidence", json=forged).status_code == 422
    with connect() as db:
        db.execute("UPDATE cases SET status='closed' WHERE id=?", (case_id,))
    assert compare_document(client, request, content, "/cite").status_code == 409
    with connect() as db:
        db.execute("UPDATE cases SET tenant_id='other' WHERE id=?", (case_id,))
    assert compare_document(client, request, content, "/cite").status_code == 404
    monkeypatch.setenv("AMLPRO_DISABLED_MODULES", "osint")
    assert compare_document(client, params, content).status_code == 403
    assert compare_document(client, request, content, "/cite").status_code == 403


def test_spreadsheet_locations_do_not_copy_private_sheet_titles(client):
    import io
    import openpyxl

    q = query()
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "TEST PRIVATE NAME"
    sheet["C2"] = q["address"]
    buf = io.BytesIO()
    workbook.save(buf)
    result = compare_document(client, {**q, "authorised": "true"}, buf.getvalue(), filename="TEST PRIVATE.xlsx")
    assert result.status_code == 200
    assert result.json()["locations"] == ["cell C2 (sheet name omitted)"]
    assert "TEST PRIVATE" not in result.text


@pytest.mark.parametrize("prior", ["osint.ip_lookup", "osint.wallet_ioc_lookup",
                                   "osint.certificate_links", "osint.domain_lookup"])
def test_shared_limit_counts_other_public_source_lookups(client, monkeypatch, prior):
    from app import audit
    from app.auth import get_current_user
    from app.intel import osint

    monkeypatch.setattr(osint, "HOURLY_LIMIT", 2)
    q = query()
    find(client, q)
    audit.record_standalone(prior, actor=app.dependency_overrides[get_current_user](),
                            target_type="fixture", target_id="TEST FIXTURE")
    assert client.post(URL, json=q).status_code == 429
