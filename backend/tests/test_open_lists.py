"""Bundled open-licence lists: provenance, matching, commercial-use gate and the source register."""
import asyncio
import gzip
import hashlib
import json

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import open_lists, osint
from app.intel.labels import PACK_DIR, labels_for, load_official_packs
from app.main import app
from test_osint import transport

USER = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def test_the_domain_list_matches_its_recorded_provenance():
    raw = gzip.decompress((open_lists.HERE / "phishing_domains.txt.gz").read_bytes())
    m = open_lists.meta()
    assert hashlib.sha256(raw).hexdigest() == m["sha256"] and len(open_lists.domains()) == m["domains"] == 54023
    assert m["commit"] in m["url"] and m["licence"] == "Apache-2.0"
    assert (open_lists.HERE / "LICENSE_polkadot_js_phishing.txt").is_file()


def test_exact_and_parent_domains_match_but_shared_hosting_and_known_sites_do_not():
    assert open_lists.check("metamask.baby")["matched"] == "metamask.baby"
    assert open_lists.check("login.metamask.baby")["matched"] == "metamask.baby"
    assert not open_lists.check("notmetamask.baby")["listed"]
    assert not open_lists.domains() & set(open_lists.meta()["shared_hosts"])
    for site in ("my-shop.pages.dev", "metamask.io", "myetherwallet.com", "polkadot.network", "github.com", "binance.com"):
        assert not open_lists.check(site)["listed"], site


def test_a_listed_domain_is_flagged_as_a_lead_and_the_source_can_be_switched_off(monkeypatch):
    r = asyncio.run(osint.lookup("metamask.baby", transport()))
    assert r["phishing_list"]["data"]["listed"]
    assert any("crypto phishing site" in f and "not proof" in f for f in r["flags"])
    monkeypatch.setenv("AMLPRO_OSINT_DISABLED_SOURCES", "openphishlist")
    r = asyncio.run(osint.lookup("metamask.baby", transport()))
    assert r["phishing_list"]["status"] == "disabled" and not any("phishing" in f for f in r["flags"])


def test_commercial_use_withholds_sources_without_confirmed_rights(monkeypatch):
    assert not {"safebrowsing", "urlhaus", "threatfox"} & osint.disabled_sources()
    monkeypatch.setenv("AMLPRO_COMMERCIAL_USE", "1")
    assert {"safebrowsing", "urlhaus", "threatfox"} <= osint.disabled_sources()
    assert "openphishlist" not in osint.disabled_sources()
    monkeypatch.setenv("AMLPRO_ABUSECH_RIGHTS_VERIFIED", "1")
    assert osint.disabled_sources() == {"safebrowsing"}


def test_the_ethereum_pack_is_licensed_cautious_and_loaded_once():
    pack = json.loads((PACK_DIR / "community_mew_darklist.json").read_text(encoding="utf-8"))
    assert pack["license"] == "MIT" and (PACK_DIR / "LICENSE_ethereum_lists.txt").is_file()
    assert pack["source_commit"] in pack["source_url"] and len(pack["entries"]) == 443
    assert len({e["address"] for e in pack["entries"]}) == 443
    assert all(len(e["evidence_reference"]) > len("List comment: ") + 3 and "@" not in e["evidence_reference"] for e in pack["entries"])
    address = pack["entries"][0]["address"]
    with connect() as db:
        load_official_packs(db)
        assert load_official_packs(db)["loaded"] == 0
        [label] = [x for x in labels_for(db, "ethereum", [address])[address] if x["origin"] == "pack:community-mew-darklist"]
    assert (label["classification"], label["confidence"], label["category"]) == ("COMMUNITY LABEL", "low", "scam")


def test_the_register_is_complete_and_needs_a_signed_in_user():
    client = TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)
    assert client.get("/api/v1/osint/source-register").status_code == 401
    app.dependency_overrides[get_current_user] = lambda: USER
    r = client.get("/api/v1/osint/source-register").json()
    used = {s["state"] for s in r["sources"]}
    assert used <= set(r["states"]) and {"in_use", "ask_first", "blocked"} <= used      # "ready" is empty once every free source is in use
    assert all(s["name"] and s["gives"] and s["terms"] for s in r["sources"])
    assert all(s["url"].startswith("https://") for s in r["sources"] if s["state"] != "blocked")
