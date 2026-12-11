import json

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import hotspots, sanctions
from app.main import app
from app.public_site import ensure_schema


def seed(db):
    sanctions.ensure_schema(db)
    ensure_schema(db)
    db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,status) VALUES ('v1','OFAC','u','2026-01-01','ok')")
    db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,status) VALUES ('v2','OFAC','u','2026-12-10','ok')")
    rows = [("a1", "0x" + "1" * 40, ["ethereum"], "Old Entity", "v1", 1), ("a2", "0x" + "2" * 40, ["ethereum"], "New Entity", "v2", 1),
            ("a3", "0x" + "3" * 40, ["ethereum"], "New Entity", "v2", 1), ("a4", "T" + "x" * 33, ["tron"], "Tron Entity", "v2", 1),
            ("a5", "0x" + "5" * 40, ["ethereum"], "Delisted", "v2", 0), ("a6", "zzz", ["unknownchain"], "Odd", "v2", 1)]
    for rid, addr, nets, name, ver, active in rows:
        db.execute("""INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_name,
                      programs,first_version,last_version,active) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                   (rid, "OFAC", addr, addr.lower(), "ETH", json.dumps(nets), name, "CYBER2", ver, ver, active))
    db.execute("""INSERT INTO public_scam_reports (id,network,address,scam_type,description,client_hash,status,created_at,reviewed_at)
                  VALUES ('r1','bitcoin','bc1qreported00000000','pig_butchering','d','h','accepted','2026','2026')""")
    db.execute("""INSERT INTO public_scam_reports (id,network,address,scam_type,description,client_hash,status,created_at)
                  VALUES ('r2','bitcoin','bc1qunverified0000000','phishing','d','h','unverified','2026')""")


def test_hotspots_are_sourced_deduplicated_and_skip_inactive():
    with connect() as db:
        seed(db)
        items = hotspots.hotspots(db, 8)
    names = [i["name"] for i in items if i["category"] == "Sanctioned"]
    assert names[0] in ("New Entity", "Tron Entity") and names.count("New Entity") == 1
    assert "Delisted" not in names and "Odd" not in names and "Old Entity" in names
    reported = [i for i in items if i["source"] == "Reviewed incident report"]
    assert [r["address"] for r in reported] == ["bc1qreported00000000"]
    assert reported[0]["category"] == "Reported pig butchering"
    assert all(i["source"] for i in items)


def test_hotspots_route_and_empty_dataset():
    client = TestClient(app)
    r = client.get("/api/v1/intel/hotspots")
    assert r.status_code == 200 and isinstance(r.json()["items"], list)
    assert client.get("/api/v1/intel/hotspots?limit=50").status_code == 422
