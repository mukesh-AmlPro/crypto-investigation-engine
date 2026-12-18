"""S13.12 BitcoinHeist import: synthetic TEST FIXTURE rows in the published column layout."""
import io
import zipfile

import httpx
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import bitcoinheist
from app.main import app

A1, A2, A3 = "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy", "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
HEAD = "address,year,day,length,weight,count,looped,neighbors,income,label\n"


def _csv():
    rows = [f"{A1},2016,10,1,1,1,0,1,100,montrealCryptoLocker", f"{A1},2016,5,1,1,1,0,1,100,montrealCryptoLocker",
            f"{A2},2017,3,1,1,1,0,1,100,paduaCryptoWall", f"{A3},2018,1,1,1,1,0,1,100,princetonLocky",
            "not-an-address,2016,1,1,1,1,0,1,100,montrealCryptXXX"]
    rows += [f"{A1},2018,{d},1,1,1,0,1,100,white" for d in range(1, 1200)]
    return HEAD + "\n".join(rows) + "\n"


def _zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("BitcoinHeistData.csv", _csv())
    return buf.getvalue()


def test_parse_separates_studies_and_ignores_white():
    p = bitcoinheist.parse_rows(io.StringIO(_csv()), {"montreal"})
    assert set(p["addresses"]) == {A1} and p["addresses"][A1]["first"] == "2016-005"
    assert p["white_rows"] == 1199 and p["invalid"] == 1 and p["skipped_rows"] == {"padua": 1, "princeton": 1}


def test_import_route_montreal_default_and_opt_in(monkeypatch):
    data = _zip()
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=data))
    real = httpx.Client
    monkeypatch.setattr(bitcoinheist.httpx, "Client", lambda **kw: real(transport=transport, **kw))
    c = TestClient(app)
    r = c.post("/api/v1/admin/datasets/bitcoinheist/import", json={}).json()
    assert r["labelled_addresses"] == 1 and r["studies_imported"] == ["montreal"]
    r = c.post("/api/v1/admin/datasets/bitcoinheist/import", json={"include_padua": True, "include_princeton": True}).json()
    assert r["by_study"] == {"montreal": 1, "padua": 1, "princeton": 1}
    with connect() as db:
        rows = db.execute("SELECT evidence_reference FROM address_labels WHERE origin='bitcoinheist' AND active=1").fetchall()
    assert len(rows) == 3 and any("permission requested" in x[0] for x in rows)
    assert c.get("/api/v1/admin/datasets/bitcoinheist").json()["active_labels"] == 3


def test_observed_addresses_aggregate_and_never_label():
    import io as _io
    from app.db import connect as _connect
    from app.intel import bitcoinheist as bh
    csv_text = ("address,year,day,length,weight,count,looped,neighbors,income,label\n"
                "1BoatSLRHtKNngkdXEeobR76b53LETtpyT,2015,10,0,1,1,0,2,100000000,white\n"
                "1BoatSLRHtKNngkdXEeobR76b53LETtpyT,2014,300,0,1,1,0,5,50000000,white\n"
                "bad,2014,1,0,1,1,0,1,1,white\n")
    agg, stats = bh.parse_observed(_io.StringIO(csv_text))
    assert stats == {"rows": 3, "invalid": 1, "unique_addresses": 1}
    bh.store_observed(agg, stats, {"email": "t", "id": "t", "role": "super_admin"})
    with _connect() as db:
        o = bh.observed_for(db, "1BoatSLRHtKNngkdXEeobR76b53LETtpyT")
        assert (o["first_day"], o["last_day"], o["days_seen"], o["total_income_btc"], o["max_neighbors"]) == ("2014-300", "2015-010", 2, 1.5, 5)
        assert "not a label" in o["note"]
        bh.ensure_label_schema(db)
        assert db.execute("SELECT COUNT(*) FROM address_labels WHERE address='1BoatSLRHtKNngkdXEeobR76b53LETtpyT'").fetchone()[0] == 0
