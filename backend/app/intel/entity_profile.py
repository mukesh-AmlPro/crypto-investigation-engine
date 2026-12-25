"""Company, exchange or project profile from licensed public records and AMLPro's own data (roadmap S10.6, S10.15).

One name is looked up in:
  GLEIF        legal entity register (CC0)
  Wikidata     general facts about the organisation (CC0)
  CFPB         US consumer complaints: counts, issues and dates (CC0). The regulator stopped publishing complaint texts in 2026
  GDELT        links to recent news that mentions the name with a crime word (free with credit; links and titles only)
  SEC          US regulator: company filings, only through the SEC number Wikidata records, and recent court-action releases that
               name the organisation (US government data). Releases often name people, so only number, date and link are shown
  AMLPro       attributed wallets (counts only), sanctions entries and look-alike phishing domains

Virtual-currency complaint counts are also bundled with AMLPro, because the regulator's site does not always answer the server.
Searches are not stored: each one reads the other sources live, and answers are kept in memory for a few hours. People are out of scope
(owner decision, S10.3): emails, phone numbers and individuals are refused or left out. No score is computed.
"""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring as safe_fromstring
from fastapi import APIRouter, Depends, HTTPException, Query

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel import legal_stage, open_lists, osint
from app.intel.labels import CURRENT_LABEL, ensure_schema as ensure_label_schema
from app.intel.sanctions import ensure_schema as ensure_sanctions_schema

router = APIRouter(prefix="/osint", tags=["OSINT"])
HOURLY_LIMIT = 30
CACHE_SECONDS, CACHE_ITEMS = 6 * 3600, 200
GDELT_GAP = 5.5                      # GDELT asks for at most one request every five seconds
AGENT = "AMLPro-OSINT/1 (https://amlpro-intelligence.up.railway.app)"
CFPB = "https://www.consumerfinance.gov/data-research/consumer-complaints/search/api/v1/"
CFPB_PAGE = "https://www.consumerfinance.gov/data-research/consumer-complaints/"
SEC_RELEASES = "https://www.sec.gov/enforcement-litigation/litigation-releases"
CRIME_WORDS = "(fraud OR scam OR hack OR laundering OR sanctions OR lawsuit OR phishing)"
LEI = re.compile(r"[A-Z0-9]{18}[0-9]{2}")
HUMAN = "Q5"
ARTICLES = {"Q5707594", "Q191067", "Q13442814"}       # news, magazine and scholarly articles about the name
RETRY_AFTER = 600                      # do not make every search wait for a source that just failed
TIMEOUTS = {"complaints": 10.0}       # the regulator's site does not answer some hosting networks at all
NOTE = ("Public records and news leads about a name. Different organisations can share a name, so check each match. Complaint counts "
        "grow with a company's size and are not findings. AMLPro computes no score here, and people are out of scope.")
_cache: dict[tuple, tuple[float, dict]] = {}
_down_until: dict[str, float] = {}
_gdelt_lock = asyncio.Lock()
_gdelt_last = 0.0


class PersonSearch(ValueError):
    pass


def clean_name(value: str) -> str:
    name = " ".join((value or "").split())
    if not 3 <= len(name) <= 80 or not re.search(r"[^\W\d_]{2}", name):
        raise ValueError("Enter a company, exchange or project name (3 to 80 characters)")
    if "@" in name or len(re.sub(r"\D", "", name)) >= 7:
        raise ValueError("Emails, phone numbers and other personal identifiers are not supported")
    if re.search(r"[\"\\<>{}|]", name):
        raise ValueError("Remove quotes and symbols from the name")
    return name


def _date(value) -> str | None:
    m = re.match(r"[+]?(\d{4}-\d{2}-\d{2})", str(value or ""))
    return m.group(1).replace("-00", "-01") if m else None


def parse_gleif(body: dict) -> list[dict]:
    out = []
    for row in (body or {}).get("data") or []:
        a = row.get("attributes") or {}
        e, reg = a.get("entity") or {}, a.get("registration") or {}
        if e.get("category") == "SOLE_PROPRIETOR":      # a person trading in their own name
            continue
        out.append({"lei": a.get("lei"), "legal_name": (e.get("legalName") or {}).get("name"), "status": e.get("status"),
                    "jurisdiction": e.get("jurisdiction"), "country": (e.get("legalAddress") or {}).get("country"),
                    "registry_number": e.get("registeredAs"), "created": _date(e.get("creationDate")),
                    "registration_status": reg.get("status"), "updated": _date(reg.get("lastUpdateDate")),
                    "url": f"https://search.gleif.org/#/record/{a.get('lei')}"})
    return out


def _claims(entity: dict, prop: str) -> list:
    out = []
    for c in (entity.get("claims") or {}).get(prop) or []:
        value = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if value is not None and c.get("rank") != "deprecated":
            out.append(value)
    return out


def parse_wikidata(entities: dict, order: list[str]) -> list[dict]:
    out = []
    for qid in order:
        e = entities.get(qid) or {}
        kinds = {v.get("id") for v in _claims(e, "P31") if isinstance(v, dict)}
        if not kinds or HUMAN in kinds or kinds & ARTICLES:
            continue
        site = next((str(v) for v in _claims(e, "P856") if str(v).startswith(("http://", "https://"))), None)
        lei = next((str(v) for v in _claims(e, "P1278") if LEI.fullmatch(str(v))), None)
        text = lambda field: ((e.get(field) or {}).get("en") or {}).get("value")  # noqa: E731
        out.append({"id": qid, "name": text("labels"), "description": text("descriptions"), "website": site, "lei": lei,
                    "founded": next((_date(v.get("time")) for v in _claims(e, "P571") if isinstance(v, dict)), None),
                    "sec_cik": next((str(v) for v in _claims(e, "P5531")), None), "url": f"https://www.wikidata.org/wiki/{qid}"})
    return out


def is_person(entities: dict, name: str) -> bool:
    """True when Wikidata knows this exact name as a person and not also as an organisation."""
    kinds = [{v.get("id") for v in _claims(e, "P31") if isinstance(v, dict)} for e in entities.values()
             if (((e.get("labels") or {}).get("en") or {}).get("value") or "").casefold() == name.casefold()]
    return any(HUMAN in k for k in kinds) and not any(k and HUMAN not in k for k in kinds)


def parse_cfpb(body: dict) -> dict:
    hits, meta = (body or {}).get("hits") or {}, (body or {}).get("_meta") or {}
    total = hits.get("total")
    keep = ("complaint_id", "product", "sub_product", "issue", "company_response")     # postcode and personal tags are not read
    return {"total": int(total.get("value") or 0) if isinstance(total, dict) else int(total or 0),
            "updated": _date(meta.get("last_updated")), "database_records": meta.get("total_record_count"),
            "recent": [{k: (h.get("_source") or {}).get(k) for k in keep} | {"received": _date((h.get("_source") or {}).get("date_received"))}
                       for h in hits.get("hits") or []]}


def parse_gdelt(body: dict) -> list[dict]:
    out, seen = [], set()
    for a in (body or {}).get("articles") or []:
        url, title = str(a.get("url") or ""), " ".join(str(a.get("title") or "").split())
        if not url.startswith(("https://", "http://")) or not title or title.lower() in seen:
            continue
        seen.add(title.lower())
        d = str(a.get("seendate") or "")
        out.append({"title": title[:300], "url": url, "site": a.get("domain"), "language": a.get("language"),
                    "seen": f"{d[:4]}-{d[4:6]}-{d[6:8]}" if re.match(r"\d{8}", d) else None, "stage": legal_stage.stage(title)})
    return out


async def _json(client: httpx.AsyncClient, url: str, params: dict | None = None):
    r = await client.get(url, params=params, headers={"Accept": "application/json"})
    r.raise_for_status()
    return r.json()


async def _gleif(client, name: str) -> dict:
    d = await _json(client, "https://api.gleif.org/api/v1/lei-records", {"filter[entity.legalName]": name, "page[size]": 5})
    return {"matches": parse_gleif(d), "total": ((d.get("meta") or {}).get("pagination") or {}).get("total")}


async def _wikidata(client, name: str) -> dict:
    api = "https://www.wikidata.org/w/api.php"
    found = await _json(client, api, {"action": "wbsearchentities", "search": name, "language": "en", "limit": 5, "format": "json"})
    ids = [x["id"] for x in found.get("search") or [] if re.fullmatch(r"Q\d+", str(x.get("id")))]
    if not ids:
        return {"matches": []}
    d = await _json(client, api, {"action": "wbgetentities", "ids": "|".join(ids), "props": "claims|labels|descriptions",
                                  "languages": "en", "format": "json"})
    entities = d.get("entities") or {}
    return {"matches": parse_wikidata(entities, ids), "person": is_person(entities, name)}


async def _cfpb(client, name: str) -> dict:
    names = await _json(client, CFPB + "_suggest_company/", {"text": name})
    names = [n for n in names if isinstance(n, str)][:5] if isinstance(names, list) else []
    if not names:
        return {"company": None, "other_names": [], "total": 0, "fraud_or_scam": 0, "recent": []}
    query = {"company": names[0], "no_aggs": "true", "sort": "created_date_desc"}
    everything, fraud = await asyncio.gather(_json(client, CFPB, query | {"size": 5}),
                                             _json(client, CFPB, query | {"size": 1, "issue": "Fraud or scam"}))
    return {"company": names[0], "other_names": names[1:], **parse_cfpb(everything), "fraud_or_scam": parse_cfpb(fraud)["total"]}


async def _gdelt(client, name: str) -> dict:
    global _gdelt_last
    query = {"query": f'"{name}" {CRIME_WORDS}', "mode": "ArtList", "maxrecords": 25, "timespan": "3m", "sort": "DateDesc", "format": "json"}
    async with _gdelt_lock:
        for attempt in (1, 2):
            await asyncio.sleep(max(0.0, _gdelt_last + GDELT_GAP - time.monotonic()))
            try:
                d = await _json(client, "https://api.gdeltproject.org/api/v2/doc/doc", query)
                break
            except httpx.HTTPStatusError as exc:          # the free service is shared; a second try usually gets through
                if attempt == 2 or exc.response.status_code != 429:
                    raise
            finally:
                _gdelt_last = time.monotonic()
    return {"articles": parse_gdelt(d)[:15], "window": "last 3 months"}


def sec_agent() -> str:
    """The SEC asks automated readers to name themselves with a contact; the site's own published address is used when one is set."""
    from app.public_site import site_info
    contact = site_info().get("contact_email")
    return f"AMLPro {contact}" if contact else AGENT


def parse_submissions(body: dict) -> dict | None:
    if not (body or {}).get("name"):
        return None
    cik, recent = int(body["cik"]), (body.get("filings") or {}).get("recent") or {}
    rows = zip(recent.get("form") or [], recent.get("filingDate") or [], recent.get("accessionNumber") or [])
    return {"cik": cik, "name": body["name"], "industry": body.get("sicDescription") or None, "state": body.get("stateOfIncorporationDescription") or None,
            "tickers": [str(t) for t in body.get("tickers") or []][:5], "former_names": [f["name"] for f in body.get("formerNames") or [] if f.get("name")][:5],
            # Forms 3, 4, 5 and 144 are filed by people about their own shares.
            "filings": [{"form": f, "filed": _date(d), "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{a.replace('-', '')}/{a}-index.htm"}
                        for f, d, a in rows if f.split("/")[0] not in ("3", "4", "5", "144") and re.fullmatch(r"[0-9-]{20}", a)][:8],
            "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010d}"}


def parse_releases(xml: bytes, name: str) -> dict:
    word = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.I)
    items, found = safe_fromstring(xml).findall(".//item"), []
    for item in items:
        text = {k: " ".join((item.findtext(k) or "").split()) for k in ("title", "description", "link", "pubDate")}
        if word.search(re.sub(r"<[^>]+>", " ", text["title"] + " " + text["description"])) and text["link"].startswith("https://www.sec.gov/"):
            number = re.search(r"\blr-?(\d{4,6})", text["link"], re.I)
            try:
                day = parsedate_to_datetime(text["pubDate"]).date().isoformat()
            except (TypeError, ValueError):
                day = None
            found.append({"number": f"LR-{number.group(1)}" if number else "Release", "published": day, "url": text["link"],
                          # the title names people, so only the stage that it reports is kept
                          "stage": legal_stage.stage(re.sub(r"<[^>]+>", " ", text["description"]) or text["title"])})
    return {"checked": len(items), "matches": found[:10]}


async def _sec(client, name: str, cik: str | None = None) -> dict:
    async def company():
        if not re.fullmatch(r"\d{1,10}", cik or ""):
            return None
        r = await client.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=headers)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return parse_submissions(r.json())

    async def releases():
        r = await client.get(SEC_RELEASES + "/rss", headers=headers)
        r.raise_for_status()
        return parse_releases(r.content, name)
    headers = {"User-Agent": sec_agent()}
    found = await asyncio.gather(company(), releases(), return_exceptions=True)
    failed = [x for x in found if isinstance(x, BaseException)]
    for exc in failed:
        if not isinstance(exc, (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, SyntaxError, DefusedXmlException)):
            raise exc
    if len(failed) == 2 or (failed and not cik):
        raise ValueError("SEC did not answer")
    company_, releases_ = (None if isinstance(x, BaseException) else x for x in found)
    return {"company": company_, "company_known": bool(cik), "company_failed": isinstance(found[0], BaseException), "releases": releases_,
            "releases_url": SEC_RELEASES, "partial": bool(failed)}


SECTIONS = {
    "registry": ("gleif", "GLEIF legal entity register (CC0)", "https://www.gleif.org/en/meta/lei-data-terms-of-use", _gleif),
    "facts": ("wikidata", "Wikidata (CC0)", "https://www.wikidata.org/wiki/Wikidata:Licensing", _wikidata),
    "complaints": ("cfpb", "US CFPB consumer complaint database (CC0)", CFPB_PAGE, _cfpb),
    "filings": ("sec", "US Securities and Exchange Commission", "https://www.sec.gov/about/webmaster-frequently-asked-questions", _sec),
    "news": ("gdelt", "GDELT Project, news links", "https://www.gdeltproject.org/", _gdelt),
}


async def _section(key: str, client, name: str, **extra) -> dict:
    source_id, source, url, fn = SECTIONS[key]
    meta = {"source": source, "url": url, "retrieved_at": osint.now()}
    if source_id in osint.disabled_sources():
        return meta | {"status": "disabled", "data": None}
    slot = (key, name.casefold(), *extra.values())
    hit = _cache.get(slot)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    if key == "complaints":
        meta["open_url"] = f"{CFPB_PAGE}search/?searchText={quote(name)}"
    if key == "filings":
        meta["open_url"] = "https://www.sec.gov/edgar/search/#/q=" + quote(f'"{name}"')
    if key in ("complaints", "filings"):
        if time.monotonic() < _down_until.get(key, 0.0):
            return meta | {"status": "unavailable", "data": None, "error": "RecentFailure"}
    try:
        out = meta | {"status": "ok", "data": await asyncio.wait_for(fn(client, name, **extra), TIMEOUTS.get(key, 40.0))}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, TimeoutError) as exc:
        _down_until[key] = time.monotonic() + RETRY_AFTER
        return meta | {"status": "unavailable", "data": None, "error": type(exc).__name__}
    if out["data"].get("partial"):          # part of the source failed: ask again next time
        return out
    if len(_cache) >= CACHE_ITEMS:
        _cache.pop(next(iter(_cache)))
    _cache[slot] = (time.monotonic(), out)
    return out


def own_records(name: str, tenant_id: str) -> dict:
    """Counts only: an investigator sees a wallet by searching its exact address, not by listing a name's wallets."""
    like = "%" + re.sub(r"([\\%_])", r"\\\1", name) + "%"
    with connect() as db:
        ensure_label_schema(db)
        ensure_sanctions_schema(db)
        wallets = [dict(r) for r in db.execute(
            f"""SELECT network, category, source, classification, COUNT(DISTINCT address) AS wallets FROM address_labels
                WHERE {CURRENT_LABEL} AND review_status='approved' AND (tenant_id IS NULL OR tenant_id=?)
                AND (entity LIKE ? ESCAPE '\\' OR label LIKE ? ESCAPE '\\')
                GROUP BY network, category, source, classification ORDER BY wallets DESC LIMIT 30""", (tenant_id, like, like))]
        sanctioned = [dict(r) for r in db.execute(
            """SELECT source, entity_name AS name, programs, COUNT(DISTINCT address_key) AS wallets FROM sanctions_addresses
               WHERE active=1 AND entity_name LIKE ? ESCAPE '\\' AND lower(COALESCE(entity_type,''))='entity'
               GROUP BY source, entity_name, programs ORDER BY wallets DESC LIMIT 10""", (like,))]
        untyped = db.execute("""SELECT COUNT(DISTINCT source || ':' || address_key) FROM sanctions_addresses WHERE active=1
                                AND entity_name LIKE ? ESCAPE '\\' AND COALESCE(entity_type,'')=''""", (like,)).fetchone()[0]
    token = re.sub(r"[^a-z0-9]", "", name.casefold())
    alike = sorted(d for d in open_lists.domains() if token in d.replace("-", "")) if len(token) >= 5 else []
    return {"wallets": wallets, "sanctions": sanctioned, "sanctions_type_not_recorded": untyped,
            "phishing_domains": {"count": len(alike), "examples": alike[:10], "list_date": open_lists.meta()["date"],
                                 "note": "Reported phishing domains that contain this name. They usually imitate the real company."}}


def connections(result: dict) -> list[dict]:
    """Links between sources that rest on a shared identifier or a source that states the link, never on a similar name alone."""
    out = []
    if known := open_lists.known_names(result["name"]):
        out.append({"kind": "known_name", "confidence": "high", "url": known["url"],
                    "text": f"The stored US records also use {'; '.join(known['legal'])} ({known['relation']}). Source: {known['source']}."})
    company = (result["filings"].get("data") or {}).get("company")
    if company:
        fact = next(m for m in result["facts"]["data"]["matches"] if m.get("sec_cik"))
        out.append({"kind": "same_cik", "confidence": "high", "text": f"{fact['name']} (Wikidata) is recorded with the SEC number of {company['name']}."})
    registry = {m["lei"]: m for m in ((result["registry"].get("data") or {}).get("matches") or []) if m.get("lei")}
    for fact in (result["facts"].get("data") or {}).get("matches") or []:
        if fact.get("lei") in registry:
            out.append({"kind": "same_lei", "confidence": "high",
                        "text": f"{fact['name']} (Wikidata) and {registry[fact['lei']]['legal_name']} (GLEIF) share the identifier {fact['lei']}."})
        host = httpx.URL(fact["website"]).host.removeprefix("www.") if fact.get("website") else ""
        if host and open_lists.check(host)["listed"]:
            out.append({"kind": "listed_website", "confidence": "medium",
                        "text": f"The website recorded for {fact['name']}, {host}, is on the phishing list. Check both records before relying on this."})
    return out


PERSON_TEXT = "This name belongs to a person. Company profiles cover organisations and projects only."


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, follow_redirects=True, max_redirects=3, headers={"User-Agent": AGENT}, event_hooks={"request": [osint._guard_request]})


async def build(name: str, tenant_id: str, client: httpx.AsyncClient | None = None, *, with_news: bool = True) -> dict:
    own = client is None
    client = client or _client()
    try:
        facts = await _section("facts", client, name)
        if (facts.get("data") or {}).get("person"):          # checked before anything else is searched
            raise PersonSearch(PERSON_TEXT)
        cik = next((m["sec_cik"] for m in (facts.get("data") or {}).get("matches") or [] if m.get("sec_cik")), None)
        others = [k for k in SECTIONS if k != "facts" and (with_news or k != "news")]
        found = {"facts": facts} | dict(zip(others, await asyncio.gather(*(_section(k, client, name, **({"cik": cik} if k == "filings" else {})) for k in others))))
        if not with_news:
            found["news"] = {"source": SECTIONS["news"][1], "url": SECTIONS["news"][2], "retrieved_at": osint.now(), "status": "loading", "data": None}
        # Wikidata may name the exact register entry; read it when the name search did not already return it.
        matches = (found["registry"].get("data") or {}).get("matches")
        lei = next((m["lei"] for m in (found["facts"].get("data") or {}).get("matches") or [] if m.get("lei")), None)
        if matches is not None and lei and lei not in {m["lei"] for m in matches}:
            try:
                extra = parse_gleif({"data": [(await _json(client, f"https://api.gleif.org/api/v1/lei-records/{lei}")).get("data") or {}]})
                found["registry"] = found["registry"] | {"data": found["registry"]["data"] | {"matches": extra + matches}}
            except (httpx.HTTPError, ValueError, AttributeError):
                pass
    finally:
        if own:
            await client.aclose()
    result = {"name": name, "retrieved_at": osint.now(), "stages": legal_stage.STAGES, "stage_rule": legal_stage.RULE, **found, "amlpro": await asyncio.to_thread(own_records, name, tenant_id), "note": NOTE}
    legal = (open_lists.known_names(name) or {}).get("legal", ())
    # The regulator may know the company under its legal name, so that name is looked up as well.
    result["crypto_complaints"] = open_lists.crypto_complaints(name, (result["complaints"].get("data") or {}).get("company"), *legal)
    company = (result["filings"].get("data") or {}).get("company") or {}
    result["sec_cases"] = open_lists.sec_cases(name, company.get("name"), *legal)
    result["connections"] = connections(result)
    return result


def _claim_search(user: dict, action: str) -> None:
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with connect() as db:
        audit.ensure_audit_schema(db)
        used = db.execute("SELECT COUNT(*) FROM audit_log WHERE actor_user_id=? AND action=? AND created_at>=?", (user["id"], action, since)).fetchone()[0]
    if used >= HOURLY_LIMIT:
        raise HTTPException(status_code=429, detail=f"At most {HOURLY_LIMIT} company searches per hour")


def _name_or_422(q: str) -> str:
    try:
        return clean_name(q)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/entity-profile")
async def entity_profile(q: str = Query(max_length=200), user=Depends(get_current_user)):
    """Everything except the news links, which the page asks for separately because their free source is slow."""
    name = _name_or_422(q)
    _claim_search(user, "osint.entity_profile")
    try:
        result = await build(name, user.get("tenant_id", "default"), with_news=False)
    except PersonSearch as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    audit.record_standalone("osint.entity_profile", actor=user, target_type="entity", target_id=name,
                            details={k: result[k]["status"] for k in SECTIONS})
    return result


@router.get("/entity-profile/news")
async def entity_news(q: str = Query(max_length=200), user=Depends(get_current_user)):
    name = _name_or_422(q)
    _claim_search(user, "osint.entity_news")
    async with _client() as client:
        # Answered from memory after a profile search; people are refused here as well.
        if ((await _section("facts", client, name)).get("data") or {}).get("person"):
            raise HTTPException(status_code=422, detail=PERSON_TEXT)
        news = await _section("news", client, name)
    audit.record_standalone("osint.entity_news", actor=user, target_type="entity", target_id=name, details={"news": news["status"]})
    return news
