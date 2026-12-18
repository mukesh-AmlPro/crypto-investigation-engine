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
