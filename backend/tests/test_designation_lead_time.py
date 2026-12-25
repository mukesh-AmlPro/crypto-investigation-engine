"""S6.17.03: days between the first own sign and an official listing. TEST FIXTURE lists and wallets."""
import json

from app.db import connect
from app.intel import designation_notices as dn, monitoring, risk_history, sanctions
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, be

W = ["0x" + str(i) * 40 for i in range(10)]


def world(db, signs, *, tenant="default", versions=(("v1", "2026-01-01"), ("v2", "2026-02-01")), source="LIST"):
    for m in (sanctions, risk_history, monitoring, dn):
        m.ensure_schema(db)
    for vid, at in versions:
        db.execute("INSERT OR IGNORE INTO sanctions_versions (id,source,url,retrieved_at,status) VALUES (?,?,'u',?,'success')", (vid, source, at + "T12:00:00+00:00"))
    for address, vid, own in signs:
        db.execute("INSERT INTO sanctions_designation_notices (id,tenant_id,network,address,version_id,entity_name,created_at) VALUES (?,?,'ethereum',?,?,'E','x')", (address + vid + tenant, tenant, address, vid))
        for band, at in own:
            db.execute("INSERT INTO wallet_risk_assessments (id,tenant_id,network,address,address_key,methodology_version,band,assessment_json,created_at) VALUES (?,?,'ethereum',?,?,'m',?,'{}',?)",
                       (address + band + at, tenant, address, address, band, at + "T12:00:00+00:00"))


def by(d):
    return {i["address"]: i for i in d["items"]}


def test_every_state(client):  # noqa: F811
    with connect() as db:
        world(db, [(W[1], "v2", [("High", "2025-12-22"), ("Critical", "2025-12-30")]), (W[2], "v2", [("Critical", "2026-01-10")]), (W[3], "v2", [("High", "2026-03-01")]),
                   (W[4], "v2", [("Low", "2025-01-01"), ("Insufficient data", "2025-01-01")]), (W[5], "v1", [("High", "2025-01-01")]), (W[6], "v2", [("High", "2025-01-01")])])
        db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,status) VALUES ('o1','OTHER','u','2025-06-01T00:00:00+00:00','success')")
        db.execute("INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,first_version,last_version) VALUES ('x','OTHER',?,?,'ETH','[]','o1','o1')", (W[6], sanctions.key_for(W[6])))
        d = dn.lead_times(db, "default")
        assert dn.lead_times(db, "other")["items"] == []
    items = by(d)
    assert {a: i["state"] for a, i in items.items()} == {W[1]: "earlier", W[2]: "same_interval", W[3]: "later", W[4]: "no_sign", W[5]: "not_measurable", W[6]: "not_measurable"}
    assert (items[W[1]]["days_at_least"], items[W[1]]["days_at_most"]) == (10, 41) and items[W[1]]["first_sign"] == "High assessment"
    assert all(i["days_at_least"] is None for a, i in items.items() if a != W[1]) and items[W[5]]["first_sign"] is None
    assert d["median_days_at_least"] is None and d["counts"]["earlier"] == 1 and sum(d["counts"].values()) == d["wallets"] == 6


def test_alerts_count_as_signs_but_sanctions_alerts_do_not(client):  # noqa: F811
    with connect() as db:
        world(db, [])
        for i, (address, kind, severity, details, at) in enumerate((
                (W[1], "sanctions_match", "critical", {"sanctions_version": "v2"}, "2026-02-01T12:01:00+00:00"), (W[1], "large_transfer", "high", {}, "2025-12-31T12:00:00+00:00"),
                (W[2], "sanctions_match", "critical", {"sanctions_version": "v2"}, "2025-01-01T00:00:00+00:00"), (W[2], "coverage_gap", "high", {}, "2025-01-01T00:00:00+00:00"), (W[2], "x", "low", {}, "2025-01-01T00:00:00+00:00"),
                (W[3], "sanctions_match", "critical", {}, "2025-01-01T00:00:00+00:00"))):
            db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,created_at,updated_at)
                          VALUES (?,'default','u','w','ethereum',?,?,?,'t',?,?,?,'x')""", (str(i), address, kind, severity, json.dumps(details), str(i), at))
        items = by(dn.lead_times(db, "default"))
    assert set(items) == {W[1], W[2]} and items[W[1]]["days_at_least"] == 1 and "large transfer" in items[W[1]]["first_sign"] and items[W[2]]["state"] == "no_sign"


def test_the_first_listing_counts_and_the_median_needs_five(client):  # noqa: F811
    with connect() as db:
        world(db, [(W[i], "v2", [("High", f"2025-12-{31 - i:02d}")]) for i in range(1, 6)] + [(W[1], "v3", [])], versions=(("v1", "2026-01-01"), ("v2", "2026-02-01"), ("v3", "2026-05-01")))
        d = dn.lead_times(db, "default")
    assert d["median_days_at_least"] == 4 and by(d)[W[1]]["days_at_most"] == 33


def test_access(client):  # noqa: F811
    url = "/api/v1/admin/designation-lead-times"
    be(OWNER)
    assert client.get(url).status_code == 403
    for user in (ADMIN, OUTSIDER):
        be(user)
        assert client.get(url).json()["wallets"] == 0
