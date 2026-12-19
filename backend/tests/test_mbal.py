"""MBAL staging and preview (TEST FIXTURE zip, no network)."""
import io
import zipfile

from app.intel import mbal
from test_case_management import client  # noqa: F401


def _zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("dataset_10m_ads.csv", "address,chain,categories,entity,source,note\n"
                    "0xabc,ethereum,\"scam,phishing\",TEST FIXTURE Ent,x,y\n1Boat,bitcoin,exchange,,x,y\n0xdef,ethereum,scam,E2,x,y\n")
        zf.writestr("exp1_bitcoin_sample.csv", "a,b\n1,2\n")
        zf.writestr("LICENSE.txt", "TEST FIXTURE licence text")
    return buf.getvalue()


def test_chunked_upload_preview_and_delete(client):
    z = _zip()
    half = len(z) // 2
    assert client.get("/api/v1/admin/datasets/mbal/preview").status_code in (404, 200)
    client.delete("/api/v1/admin/datasets/mbal/staged")
    assert client.get("/api/v1/admin/datasets/mbal/preview").status_code == 404
    r1 = client.post("/api/v1/admin/datasets/mbal/upload-chunk?index=0&total=2", content=z[:half])
    assert r1.status_code == 200 and not r1.json()["complete"]
    r2 = client.post("/api/v1/admin/datasets/mbal/upload-chunk?index=1&total=2", content=z[half:]).json()
    assert r2["complete"] and r2["staged_bytes"] == len(z)
    p = client.get("/api/v1/admin/datasets/mbal/preview").json()
    assert p["address_file"] == "dataset_10m_ads.csv" and p["rows"] == 3 and p["rows_with_entity"] == 2
    assert dict(p["networks"]) == {"ethereum": 2, "bitcoin": 1} and dict(p["categories"])["scam"] == 2
    assert "TEST FIXTURE licence" in p["licence_or_readme"]["LICENSE.txt"]
    assert client.delete("/api/v1/admin/datasets/mbal/staged").json()["deleted"] is True


def test_kaggle_needs_owner_token(client, monkeypatch):
    monkeypatch.delenv("AMLPRO_KAGGLE_USERNAME", raising=False)
    monkeypatch.delenv("AMLPRO_KAGGLE_API_TOKEN", raising=False)
    monkeypatch.delenv("AMLPRO_KAGGLE_KEY", raising=False)
    r = client.post("/api/v1/admin/datasets/mbal/fetch-kaggle")
    assert r.status_code == 409 and "AMLPRO_KAGGLE_KEY" in r.json()["detail"]


def test_kaggle_redirects_token_only_to_kaggle(client, monkeypatch, tmp_path):
    import httpx
    seen = []
    z = _zip()

    def handler(request):
        seen.append((request.url.host, request.headers.get("authorization")))
        if request.url.host == "www.kaggle.com" and request.url.path.endswith("label-dataset"):
            return httpx.Response(302, headers={"location": "/api/v1/datasets/download/x/y?v=1"})
        if request.url.host == "www.kaggle.com":
            return httpx.Response(302, headers={"location": "https://kaggle-data-sets.storage.googleapis.com/f.zip?sig=1"})
        return httpx.Response(200, content=z)
    real = httpx.Client
    monkeypatch.setattr(mbal.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("AMLPRO_KAGGLE_API_TOKEN", "KGAT_test")
    r = client.post("/api/v1/admin/datasets/mbal/fetch-kaggle")
    assert r.status_code == 200, r.text
    assert seen[0] == ("www.kaggle.com", "Bearer KGAT_test") and seen[1][1] == "Bearer KGAT_test"
    assert seen[2] == ("kaggle-data-sets.storage.googleapis.com", None)
    client.delete("/api/v1/admin/datasets/mbal/staged")


def test_import_lookup_lowercase_bitcoin_and_sanctioned_text(client, tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("dataset_10m_ads.csv", "chain,address,categories,entity,source\n"
                    "bitcoin_mainnet,1boatslrhtknngkdxeeobr76b53letpyt,cex,TEST FIXTURE Ex,external\n"
                    "ethereum_mainnet,0xABCDEF0000000000000000000000000000000001,\"sanctioned,mixer\",,external\n"
                    "solana_mainnet,abc,scam,,external\n")
    p = tmp_path / "m.zip"
    p.write_bytes(buf.getvalue())
    stats = mbal.run_import(p, {"id": "t", "email": "t", "role": "super_admin"})
    assert stats["stored"] == 2 and stats["skipped"] == 1 and stats["by_network"] == {"bitcoin": 1, "ethereum": 1}
    r = mbal.lookup("bitcoin", ["1BoatSLRHtKNngkdXEeobR76b53LETpyT"])
    assert r["1BoatSLRHtKNngkdXEeobR76b53LETpyT"]["entity"] == "TEST FIXTURE Ex"
    e = mbal.lookup("ethereum", ["0xabcdef0000000000000000000000000000000001"])["0xabcdef0000000000000000000000000000000001"]
    assert e["categories"] == ["mixer", "sanctioned"] and "not a sanctions-list match" in e["categories_text"][1]
    assert e["classification"] == "UNVERIFIED" and mbal.lookup("polygon", ["0xabc"]) == {}
    st = client.get("/api/v1/admin/datasets/mbal/import-status").json()
    assert st["installed"]["stored"] == "2"
    mbal.mbal_db_path().unlink()
