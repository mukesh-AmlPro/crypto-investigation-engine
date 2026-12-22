"""S10.10.01 offline expiry regression tests."""
import json
from datetime import datetime, timezone

from app.db import connect
from app.intel.attribution_packs import publish
from app.intel.labels import add_label, labels_for
from app.intel.threat_sharing import build_bundle, pattern
from test_case_management import client  # noqa: F401

ADDRESS = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"
PAST = datetime(2000, 1, 1, tzinfo=timezone.utc)
FUTURE = datetime(2099, 1, 1, tzinfo=timezone.utc)


def test_expiry_filters_current_intelligence_preserves_history(client):
    with connect() as db:
        def add(name, tenant, expiry):
            return add_label(db, network="bitcoin", address=ADDRESS, label=name, category="scam",
                             classification="PUBLICLY REPORTED", source="TEST FIXTURE", tenant_id=tenant,
                             expires_at=expiry)

        expired = add("expired", None, PAST)
        add("legacy", None, None)
        add("private", "default", FUTURE)
        add("old private", "default", PAST)
        add("other workspace", "other", FUTURE)
        assert {r["label"] for r in labels_for(db, "bitcoin", [ADDRESS])[ADDRESS]} == {"legacy", "private"}
        assert publish(db, "TEST FIXTURE", "tester")["rows"] == 1
        bundle = build_bundle(db, "default", "fixture", "red", {"name": "group"})
        assert [(o["name"], o.get("valid_until")) for o in bundle["objects"] if o["type"] == "indicator"] == [
            ("private", "2099-01-01T00:00:00Z")]
        snapshot = db.execute("SELECT snapshot_json FROM address_label_versions WHERE label_id=?", (expired["id"],)).fetchone()
        assert json.loads(snapshot[0])["expires_at"] == PAST.isoformat()
    items = client.get("/api/v1/labels", params={"q": ADDRESS}).json()["items"]
    assert {r["label"] for r in items} == {"legacy", "private"}


def test_stix_expiry_skips_invalid_and_expires_while_pending(client):
    dates = ["2000-01-01T00:00:00Z", "bad", "2099-01-01T00:00:00", "2099-01-01T02:00:00+02:00"]
    bundle = {"type": "bundle", "objects": [
        {"type": "indicator", "id": str(i), "pattern": pattern("bitcoin", ADDRESS), "valid_until": date}
        for i, date in enumerate(dates)]}
    result = client.post("/api/v1/intel/sharing/import", files={"file": ("fixture.json", json.dumps(bundle))}).json()
    assert result["pending_review"] == 1
    assert [s["reason"] for s in result["skipped"]] == ["expired indicator", "invalid valid_until", "invalid valid_until"]
    with connect() as db:
        assert not labels_for(db, "bitcoin", [ADDRESS])
        row, = labels_for(db, "bitcoin", [ADDRESS], include_pending=True)[ADDRESS]
        assert row["expires_at"] == FUTURE.isoformat()
        db.execute("UPDATE address_labels SET expires_at=? WHERE id=?", (PAST.isoformat(), row["id"]))
        assert not labels_for(db, "bitcoin", [ADDRESS], include_pending=True)
    assert client.post(f"/api/v1/labels/records/{row['id']}/review", json={"decision": "approve"}).status_code == 404
