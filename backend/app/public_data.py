"""What AMLPro holds and what it only looks up, for the public website.

`GET /api/v1/public/data-coverage` separates four things that must never be added together: records stored in AMLPro, sources that are
asked live when an investigator searches, research-only observations, and data that is left out. Figures are counted from the database
or taken from the shipped snapshot's own metadata; a count that is not ready is null, never an estimate. Datasets whose reuse rights are
not confirmed are not counted, and no address, tenant or customer record is returned.
"""
from fastapi import APIRouter

from app import count_cache
from app.db import connect
from app.intel import licence_policy, open_lists, osint

router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
STORED_ELSEWHERE = {"cfpb", "openphishlist"}  # listed under "stored": the snapshot answers, not a live request
NOTES = ["Records from different sources can describe the same address, so the figures are not added together.",
         "Datasets whose reuse rights are not confirmed are left out of these figures.",
         "A record is a lead with a source, not a finding of wrongdoing. No match does not mean safe."]


def _counts() -> dict:
    with connect() as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        sanctions = db.execute("SELECT COUNT(DISTINCT address_key) FROM sanctions_addresses WHERE active=1").fetchone()[0] \
            if "sanctions_addresses" in tables else 0
        # Global labels only (never a customer's own), without the study whose permission is still pending.
        labels, addresses = db.execute("""SELECT COUNT(*), COUNT(DISTINCT network||':'||address) FROM address_labels
                                          WHERE active=1 AND tenant_id IS NULL AND source NOT LIKE 'BitcoinHeist%'""").fetchone() \
            if "address_labels" in tables else (0, 0)
    return {"sanctions": sanctions, "labels": labels, "labelled_addresses": addresses}


@router.get("/data-coverage")
def data_coverage():
    counts = count_cache.cached("public:data-coverage", 3600, _counts, wait=False) or {}
    with connect() as db:
        fresh = {r["dataset"]: r for r in licence_policy.freshness(db) if r["kind"] == "official list"}
    dates = [r["updated"] for r in fresh.values() if r["updated"]]
    phishing, complaints, sec, study = open_lists.meta(), open_lists.complaints_meta(), open_lists.sec_meta(), open_lists.solana_meta()
    stored = [
        {"id": "sanctions", "name": "Official sanctions lists (OFAC, UK)", "side": "on-chain", "records": counts.get("sanctions") if dates else None,
         "unit": "sanctioned blockchain addresses", "updated": min(dates) if dates else None, "licence": "Government data",
         "url": None},
        {"id": "labels", "name": "Address labels with a recorded source", "side": "on-chain", "records": counts.get("labels"),
         "unit": "label records", "unique_addresses": counts.get("labelled_addresses"), "updated": None, "licence": "Recorded per label", "url": None},
        {"id": "phishing", "name": "Crypto phishing domains", "side": "off-chain", "records": phishing["domains"], "unit": "domains",
         "updated": phishing["date"], "licence": phishing["licence"], "url": "https://github.com/polkadot-js/phishing"},
        {"id": "complaints", "name": "US CFPB complaints about virtual currency", "side": "off-chain", "records": complaints["complaints"],
         "unit": f"complaints, counted for {complaints['companies']} companies", "updated": complaints["updated"], "licence": complaints["licence"],
         "url": complaints["url"]},
        {"id": "sec", "name": "US SEC litigation releases naming a company", "side": "off-chain", "records": sec["releases"], "unit": "releases",
         "updated": sec["updated"], "licence": sec["licence"], "url": sec["url"]},
    ]
    off = osint.disabled_sources()
    live = [{"id": s["id"], "name": s["name"], "terms": s["terms"], "personal_data": s["personal_data"],
             "status": "off" if s["id"] in off else "needs a free key" if s.get("needs") and not osint.os.getenv(s["needs"]) else "asked live"}
            for s in osint.SOURCES if s["id"] not in STORED_ELSEWHERE]
    research = [{"id": "solrpds", "name": "SolRPDS study (Solana tokens whose liquidity was removed)", "records": study["tokens"], "unit": "tokens",
                 "updated": study["cutoff"], "licence": study["licence"], "url": study["url"],
                 "use": "Shown as a research signal. Never a scam label and never part of a risk score."}]
    return {"stored": stored, "live": live, "research": research, "notes": NOTES}
