"""Exchange and protocol directory, and dated regulatory references, from data that ships with AMLPro (roadmap S7.22.02, S7.22.05).

No request to another service and no change. A name is listed when a bundled, licensed or official list names it. Wallets are counted, never listed:
an investigator sees a wallet by searching its exact address. No list here holds licences, so the licence status is always "not known"; what an
investigator reads in an official register belongs in the licence records of a case. A regulator's text is tied to a name only by the legal names in
company_names.json, each with the source that states the link, never because two names look alike.
"""
import json
import re
from functools import lru_cache

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.intel import open_lists
from app.intel.labels import PACK_DIR

router = APIRouter(prefix="/api/v1/intel", tags=["Entity directory"])
KINDS = {"exchange": "Exchange", "defi": "DeFi protocol", "bridge": "Bridge", "mixer": "Mixer", "mining_pool": "Mining pool", "company": "Company behind a brand"}
PACKS = {"exchange_por_binance": "exchange", "exchange_por_bitfinex": "exchange", "official_defi": "defi", "official_bridges": "bridge", "official_mixers": "mixer", "bitcoin_mining_pools": "mining_pool"}
LICENCE = "Not known. None of these lists holds licences. Check the official register of the country and record it in the case."
NOTE = ("Only names in lists that ship with AMLPro. A name that is missing here says nothing about it, and a name that is here is not approved or safe. "
        "Wallet counts are what the lists hold, not all wallets of the name.")
REF_NOTE = ("Official texts that ship with AMLPro, each with its date. They report what an authority said on that day; what followed is not recorded here. "
            "No entry for a name does not mean that there is no case.")
SEC_STAGE = "Court case reported. The stored list does not say whether it was charged, settled or decided: read the release."
FORFEITURE = "Allegation by the US government in a civil court filing. Not a finding of guilt."
FBI = "Statement of the FBI. Not a court decision and not a sanctions listing."


def _pack(name: str) -> dict:
    return json.loads((PACK_DIR / f"{name}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def entries() -> tuple[dict, ...]:
    found: dict[tuple, dict] = {}
    for file, kind in PACKS.items():
        pack = _pack(file)
        for e in pack["entries"]:
            item = found.setdefault((kind, e["entity"]), {"name": e["entity"], "kind": kind, "networks": set(), "wallets": set(), "sources": {}})
            item["networks"].add(e["network"])
            item["wallets"].add((e["network"], e["address"].lower() if e["address"].startswith("0x") else e["address"]))
            source, url = e.get("source") or pack["source"], e.get("source_url") or pack["source_url"]
            same = item["sources"].get(url)
            if same and same["name"] != source:            # one document, quoted once for each group of wallets
                same["name"] = source.split(" (")[0]
            item["sources"].setdefault(url, {"name": source, "url": url, "date": pack["version"], "date_means": "list version in AMLPro", "licence": pack.get("license")})
    names = open_lists._company_names()
    for n in names["names"]:
        source = {"name": n["source"], "url": n["url"], "date": names["reviewed"], "date_means": "link checked", "licence": None}
        hits = [i for i in found.values() if i["kind"] == "exchange" and i["name"] in n["brand"]] or [found.setdefault(("company", n["brand"][0]), {"name": n["brand"][0], "kind": "company", "networks": set(), "wallets": set(), "sources": {}})]
        for i in hits:
            i["sources"][n["url"]] = source
            i["legal"] = {"names": n["legal"], "relation": n["relation"], "also": [b for b in n["brand"] if b != i["name"]]}
    out = []
    for i in found.values():
        legal = i.get("legal")
        cases, complaints = (open_lists.sec_cases(*legal["names"]), open_lists.crypto_complaints(*legal["names"])) if legal else (None, None)
        out.append({"name": i["name"], "kind": i["kind"], "kind_name": KINDS[i["kind"]], "networks": sorted(i["networks"]), "wallet_count": len(i["wallets"]), "legal": legal,
                    "sources": list(i["sources"].values()), "licence_status": "not known", "licence_note": LICENCE,
                    "court_releases": [{"number": c["number"], "date": c["published"], "url": c["url"], "companies": c["companies"], "stage": SEC_STAGE} for c in cases["cases"]] if legal else [],
                    # None: not looked up, because no source states the legal name. 0: looked up, nothing stored.
                    "court_release_count": cases["matched"] if legal else None, "complaint_count": sum(c["total"] for c in complaints["companies"]) if legal else None,
                    "complaints_updated": complaints["updated"] if legal else None, "complaints_url": complaints["url"] if legal else None})
    order = list(KINDS)
    return tuple(sorted(out, key=lambda x: (order.index(x["kind"]), x["name"].casefold())))


@lru_cache(maxsize=1)
def official() -> tuple[dict, ...]:
    """The official texts behind the bundled wallets, one entry for each document."""
    found: dict[str, dict] = {}
    for file, authority, stage in (("official_us_forfeiture", "US government, civil court filing", FORFEITURE), ("official_fbi_dprk_2023", "FBI", FBI), ("official_fbi_bybit_2025", "FBI", FBI), ("official_fbi_binance_2026", "FBI", FBI)):
        pack = _pack(file)
        for e in pack["entries"]:
            title, url = e.get("source") or pack["source"], e.get("source_url") or pack["source_url"]
            written = e.get("publication_date") or pack.get("publication_date")
            named = re.search(r"(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* (\d{4})", title)
            if not written and named:
                written = f"{named[3]}-{['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'].index(named[2]) + 1:02d}-{int(named[1]):02d}"
            item = found.setdefault(url, {"title": title, "authority": authority, "date": written, "url": url, "stage": stage, "networks": set(), "wallet_count": 0, "checked": pack.get("last_verified") or pack["version"]})
            item["networks"].add(e["network"])
            item["wallet_count"] += 1
    return tuple(sorted(({**i, "networks": sorted(i["networks"])} for i in found.values()), key=lambda i: i["date"] or "", reverse=True))


@router.get("/directory")
def directory(q: str = Query(default="", max_length=80), kind: str = Query(default="", pattern="^(|exchange|defi|bridge|mixer|mining_pool|company)$"), limit: int = Query(default=50, ge=1, le=200), user=Depends(get_current_user)):
    word = q.strip().casefold()
    names = lambda i: [i["name"], *((i["legal"]["names"] + i["legal"]["also"]) if i["legal"] else [])]  # noqa: E731
    found = [i for i in entries() if (not kind or i["kind"] == kind) and (not word or any(word in n.casefold() for n in names(i)))]
    return {"items": found[:limit], "matched": len(found), "total": len(entries()), "kinds": KINDS, "note": NOTE}


@router.get("/regulatory-references")
def regulatory_references(q: str = Query(default="", max_length=80), user=Depends(get_current_user)):
    """Official texts in the bundled lists; with a name, also the stored SEC releases whose company name holds it as whole words."""
    word, sec = q.strip(), open_lists.sec_meta()
    items = [i for i in official() if not word or word.casefold() in (i["title"] + " " + i["authority"]).casefold()]
    legal = (open_lists.known_names(word) or {}).get("legal", ()) if word else ()
    cases = open_lists.sec_cases(word, *legal) if len(re.sub(r"\W", "", word)) >= 3 else None
    return {"items": items, "sec": None if cases is None else {"cases": [{**c, "stage": SEC_STAGE} for c in cases["cases"]], "matched": cases["matched"], "legal_names_used": list(legal),
                                                                "warning": "Matched by words in the company name. A different company can have a similar name."},
            "sec_list": {"releases": sec["releases"], "since": sec["since"], "updated": sec["updated"], "url": sec["url"], "licence": sec["licence"]}, "note": REF_NOTE}
