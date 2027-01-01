"""OSINT engine, part 1: public intelligence about a domain or URL (for example a scam website).

Owner decision 2026-12-11: public sources only; no private data; no person identifiers until a lawyer approves.
Sources (all public, free, no account):
* RDAP (the successor of WHOIS) via rdap.org: registrar, registration / expiry dates, status, name servers.
  Contact entities (names, emails, phones) are deliberately NOT read or stored.
* DNS over HTTPS (Cloudflare 1.1.1.1): A, AAAA, MX and NS records.
* Certificate transparency (crt.sh): certificates issued for the domain and its subdomains.
* Internet Archive Wayback Machine: first and latest archived snapshot.
Each section carries its source, URL and retrieval time; a failed source is reported as unavailable, never
filled in. Flags such as "registered in the last 90 days" are leads, not proof.
"""
from __future__ import annotations

import ipaddress
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel import open_lists, wallet_mentions
from app.intel.company_dossier import router as company_dossier_router

router = APIRouter(prefix="/osint", tags=["OSINT"])
router.include_router(company_dossier_router)
TIMEOUT = 12.0
HOURLY_LIMIT = 30
LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
SOURCES = [
    {"id": "rdap", "name": "RDAP (registration data)", "url": "https://rdap.org/", "terms": "https://about.rdap.org/",
     "personal_data": "Not read: registrant and contact entities are skipped."},
    {"id": "dns", "name": "DNS over HTTPS (Cloudflare 1.1.1.1)", "url": "https://cloudflare-dns.com/dns-query",
     "terms": "https://developers.cloudflare.com/1.1.1.1/privacy/public-dns-resolver/", "personal_data": "None."},
    {"id": "crtsh", "name": "Certificate transparency (crt.sh)", "url": "https://crt.sh/", "terms": "https://crt.sh/",
     "personal_data": "None (certificates list domain names and issuers)."},
    {"id": "wayback", "name": "Internet Archive Wayback Machine", "url": "https://archive.org/wayback/available",
     "terms": "https://archive.org/about/terms.php", "personal_data": "None."},
    {"id": "safebrowsing", "name": "Google Safe Browsing (phishing and malware)", "url": "https://safebrowsing.googleapis.com/v4/threatMatches:find",
     "terms": "https://developers.google.com/safe-browsing/terms", "personal_data": "None (only the website address is sent).",
     "needs": "AMLPRO_GOOGLE_SAFE_BROWSING_KEY"},
    {"id": "urlhaus", "name": "URLhaus (abuse.ch): malware URLs on this host", "url": "https://urlhaus-api.abuse.ch/v1/host/",
     "terms": "https://abuse.ch/terms-of-use/", "personal_data": "None.", "needs": "AMLPRO_ABUSECH_AUTH_KEY"},
    {"id": "threatfox", "name": "ThreatFox (abuse.ch): indicators of compromise", "url": "https://threatfox-api.abuse.ch/api/v1/",
     "terms": "https://abuse.ch/terms-of-use/", "personal_data": "None.", "needs": "AMLPRO_ABUSECH_AUTH_KEY"},
    {"id": "openphishlist", "name": "Crypto phishing list (polkadot-js, Apache-2.0)", "url": "https://github.com/polkadot-js/phishing",
     "terms": "https://github.com/polkadot-js/phishing/blob/master/LICENSE", "personal_data": "None (checked inside AMLPro; nothing is sent)."},
    {"id": "gleif", "name": "GLEIF legal entity register", "url": "https://api.gleif.org/api/v1/lei-records",
     "terms": "https://www.gleif.org/en/meta/lei-data-terms-of-use", "personal_data": "None: sole proprietors are left out."},
    {"id": "wikidata", "name": "Wikidata", "url": "https://www.wikidata.org/w/api.php",
     "terms": "https://www.wikidata.org/wiki/Wikidata:Licensing", "personal_data": "None: people are left out."},
    {"id": "cfpb", "name": "US CFPB consumer complaint database", "url": "https://www.consumerfinance.gov/data-research/consumer-complaints/",
     "terms": "https://www.consumerfinance.gov/data-research/consumer-complaints/", "personal_data": "None: postcode and personal tags are not read."},
    {"id": "sec", "name": "US SEC: company filings and litigation releases", "url": "https://data.sec.gov/submissions/",
     "terms": "https://www.sec.gov/about/webmaster-frequently-asked-questions",
     "personal_data": "Releases can name people: only the release number, date and link are shown. Insider filings are left out."},
    {"id": "osv", "name": "OSV: known faults in public software libraries", "url": "https://api.osv.dev/v1/query",
     "terms": "https://osv.dev/", "personal_data": "None: only a library's name and version are sent."},
    {"id": "gdelt", "name": "GDELT Project (news links)", "url": "https://api.gdeltproject.org/api/v2/doc/doc",
     "terms": "https://www.gdeltproject.org/about.html", "personal_data": "Headlines can name people; only the title and link are shown."},
]
# Free only for non-commercial use, or commercial rights not confirmed: withheld once AMLPRO_COMMERCIAL_USE=1, unless the
# owner records that the rights were obtained.
RIGHTS_FLAGS = {"safebrowsing": "AMLPRO_SAFE_BROWSING_RIGHTS_VERIFIED", "urlhaus": "AMLPRO_ABUSECH_RIGHTS_VERIFIED",
                "threatfox": "AMLPRO_ABUSECH_RIGHTS_VERIFIED"}
SB_ADVISORY = "https://developers.google.com/safe-browsing/v4/advisory"
SB_NOTE = ("Advisory provided by Google. Safe Browsing is not perfect: a listed site is only suspected to be unsafe, "
           "and a site that is not listed may still be unsafe. AMLPro uses the free API for non-commercial purposes only.")
SB_TYPES = {"SOCIAL_ENGINEERING": "phishing or deceptive site (social engineering)", "MALWARE": "malware",
            "UNWANTED_SOFTWARE": "unwanted software", "POTENTIALLY_HARMFUL_APPLICATION": "potentially harmful application"}
ABUSECH_NOTE = ("abuse.ch community APIs are free under fair use; for-profit use may need their commercial API.")
NOTE = ("Public-source leads about a domain, each with its source and retrieval time. Registration and hosting data "
        "do not prove who runs a website. AMLPro does not read or store registrant contact details.")


def disabled_sources() -> set[str]:
    off = {s.strip() for s in os.getenv("AMLPRO_OSINT_DISABLED_SOURCES", "").split(",") if s.strip()}
    if os.getenv("AMLPRO_COMMERCIAL_USE") == "1":
        off |= {source for source, flag in RIGHTS_FLAGS.items() if os.getenv(flag) != "1"}
    return off


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_domain(value: str) -> str:
    """Accept a domain or an http(s) URL; return a lower-case registrable host name. Refuses IPs and local names."""
    raw = (value or "").strip()
    if not raw or len(raw) > 300 or any(c.isspace() for c in raw):
        raise ValueError("Enter a domain or URL")
    host = urlsplit(raw if "://" in raw else "http://" + raw).hostname or ""
    host = host.rstrip(".").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise ValueError("The domain is not valid")
    try:
        ipaddress.ip_address(host)
        raise ValueError("Enter a domain name, not an IP address")
    except ValueError as exc:
        if "not an IP" in str(exc):
            raise
    labels = host.split(".")
    if len(labels) < 2 or len(host) > 253 or not all(LABEL.match(x) for x in labels) or labels[-1].isdigit():
        raise ValueError("Enter a public domain such as example.com")
    if labels[-1] in ("local", "localhost", "internal", "lan", "home", "corp", "test", "invalid", "example"):
        raise ValueError("Enter a public domain")
    return host


def _event(events: list, action: str) -> str | None:
    for e in events or []:
        if e.get("eventAction") == action:
            return e.get("eventDate")
    return None


def parse_rdap(data: dict) -> dict:
    """Keep registration facts only. Entities (contacts) are skipped on purpose."""
    registrar = None
    for ent in data.get("entities") or []:
        if "registrar" in (ent.get("roles") or []):
            vcard = (ent.get("vcardArray") or [None, []])[1]
            for field in vcard or []:
                if field and field[0] == "fn":
                    registrar = str(field[3])[:120]
    return {"registrar": registrar, "created": _event(data.get("events"), "registration"),
            "updated": _event(data.get("events"), "last changed"), "expires": _event(data.get("events"), "expiration"),
            "status": [str(s)[:60] for s in (data.get("status") or [])][:10],
            "nameservers": sorted({str(n.get("ldhName", "")).lower() for n in (data.get("nameservers") or []) if n.get("ldhName")})[:10]}


def parse_crtsh(rows: list, domain: str) -> dict:
    names, issuers, dates = set(), {}, []
    for r in rows or []:
        for n in str(r.get("name_value", "")).lower().split("\n"):
            n = n.strip().lstrip("*.")
            if n == domain or n.endswith("." + domain):
                names.add(n)
        issuer = str(r.get("issuer_name", ""))
        m = re.search(r"O=([^,]+)", issuer)
        key = (m.group(1) if m else issuer)[:80]
        if key:
            issuers[key] = issuers.get(key, 0) + 1
        if r.get("not_before"):
            dates.append(str(r["not_before"]))
    dates.sort()
    return {"certificates": len(rows or []), "first_seen": dates[0] if dates else None, "last_seen": dates[-1] if dates else None,
            "issuers": sorted(issuers, key=lambda k: -issuers[k])[:5], "subdomains": sorted(names - {domain})[:50]}


def parse_urlhaus(d: dict) -> dict:
    if (d or {}).get("query_status") != "ok":
        return {"listed": False, "urls": 0}
    urls = d.get("urls") or []
    return {"listed": True, "urls": int(d.get("url_count") or len(urls)), "first_seen": d.get("firstseen"),
            "blacklists": {k: str(v)[:40] for k, v in (d.get("blacklists") or {}).items()},
            "online_now": sum(1 for u in urls if u.get("url_status") == "online"),
            "threats": sorted({str(u.get("threat") or "")[:40] for u in urls if u.get("threat")})[:5],
            "reference": d.get("urlhaus_reference") if str(d.get("urlhaus_reference", "")).startswith("https://urlhaus.abuse.ch/") else None}


def parse_threatfox(d: dict) -> dict:
    if (d or {}).get("query_status") != "ok":
        return {"listed": False, "indicators": 0}
    rows = [r for r in d.get("data") or [] if isinstance(r, dict)]
    return {"listed": bool(rows), "indicators": len(rows),
            "malware": sorted({str(r.get("malware_printable") or "")[:60] for r in rows if r.get("malware_printable")})[:5],
            "threat_types": sorted({str(r.get("threat_type") or "")[:40] for r in rows if r.get("threat_type")})[:5],
            "first_seen": min((str(r.get("first_seen")) for r in rows if r.get("first_seen")), default=None)}


def parse_safebrowsing(d: dict) -> dict:
    matches = [m for m in (d or {}).get("matches") or [] if isinstance(m, dict)]
    types = sorted({str(m.get("threatType")) for m in matches if m.get("threatType")})
    return {"listed": bool(matches), "threat_types": types, "described": [SB_TYPES.get(t, t.lower()) for t in types],
            "advisory": SB_ADVISORY, "note": SB_NOTE}


def flags(result: dict) -> list[str]:
    out = []
    listed = ((result.get("phishing_list") or {}).get("data") or {})
    if listed.get("listed"):
        out.append(f"Reported as a crypto phishing site: {listed['matched']} is on the polkadot-js community list "
                   f"({listed['list_date']}). A lead to check, not proof.")
    sb = ((result.get("safebrowsing") or {}).get("data") or {})
    if sb.get("listed"):
        out.append("Google Safe Browsing: this site is suspected to be " + " and ".join(sb["described"]) +
                   ". Advisory provided by Google.")
    uh = ((result.get("urlhaus") or {}).get("data") or {})
    if uh.get("listed"):
        when = f"{uh['online_now']} still online" if uh.get("online_now") else "none online now; historical"
        out.append(f"URLhaus lists {uh['urls']} malware URL(s) on this host ({when}). "
                   "Legitimate sites are sometimes abused to host malware; check the listed URLs before concluding.")
    tf = ((result.get("threatfox") or {}).get("data") or {})
    if tf.get("listed"):
        out.append(f"ThreatFox lists {tf['indicators']} indicator(s) for this domain: {', '.join(tf.get('malware') or tf.get('threat_types') or [])}.")
    created = ((result.get("rdap") or {}).get("data") or {}).get("created")
    if created:
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(created.replace("Z", "+00:00"))
            if age < timedelta(days=90):
                out.append(f"Registered {age.days} day(s) ago: new domains are common in scams (a lead, not proof).")
        except ValueError:
            pass
    certs = (result.get("certificates") or {}).get("data") or {}
    if certs.get("certificates") == 0:
        out.append("No certificates found in public logs.")
    wb = (result.get("wayback") or {}).get("data") or {}
    if (result.get("wayback") or {}).get("status") == "ok" and not wb.get("latest_snapshot"):
        out.append("No archived snapshot in the Wayback Machine.")
    return out


async def _guard_request(request: httpx.Request) -> None:
    """Redirects (rdap.org sends you to the registry's RDAP server) must stay on public https hosts."""
    from app.provider_config import private_url_host
    if request.url.scheme != "https" or private_url_host(request.url.host):
        raise httpx.UnsupportedProtocol(f"Refused non-public or non-https request to {request.url.host}")


async def _fetch(client: httpx.AsyncClient, source_id: str, url: str, params: dict | None = None, headers: dict | None = None):
    r = await client.get(url, params=params, headers=headers or {})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


async def lookup(domain: str, client: httpx.AsyncClient | None = None) -> dict:
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, max_redirects=3,
                                         headers={"User-Agent": "AMLPro-OSINT/1"}, event_hooks={"request": [_guard_request]})
    off = disabled_sources()
    result: dict = {"domain": domain, "retrieved_at": now(), "note": NOTE}
    result["phishing_list"] = {"source": "Crypto phishing list (polkadot-js, Apache-2.0)", "url": "https://github.com/polkadot-js/phishing",
                               "retrieved_at": now()} | ({"status": "disabled", "data": None} if "openphishlist" in off
                                                         else {"status": "ok", "data": open_lists.check(domain)})

    async def section(source_id: str, url: str, fn, params=None, headers=None):
        meta = {"source": next(s["name"] for s in SOURCES if s["id"] == source_id), "url": url, "retrieved_at": now()}
        if source_id in off:
            return meta | {"status": "disabled", "data": None}
        try:
            data = await _fetch(client, source_id, url, params, headers)
            return meta | {"status": "ok", "data": fn(data)}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            return meta | {"status": "unavailable", "data": None, "error": type(exc).__name__}

    try:
        result["rdap"] = await section("rdap", f"https://rdap.org/domain/{domain}",
                                       lambda d: parse_rdap(d) if d else {"note": "No RDAP record (the registry may not publish RDAP)."})

        async def dns_all(_):
            out = {}
            for rtype in ("A", "AAAA", "MX", "NS"):
                d = await _fetch(client, "dns", "https://cloudflare-dns.com/dns-query", {"name": domain, "type": rtype},
                                 {"Accept": "application/dns-json"})
                out[rtype] = sorted({str(a.get("data", ""))[:120] for a in (d or {}).get("Answer") or []})[:10]
            return out
        if "dns" in off:
            result["dns"] = {"source": "DNS over HTTPS (Cloudflare 1.1.1.1)", "url": "https://cloudflare-dns.com/dns-query",
                             "retrieved_at": now(), "status": "disabled", "data": None}
        else:
            result["dns"] = await _dns_section(dns_all)
        result["certificates"] = await section("crtsh", "https://crt.sh/", lambda d: parse_crtsh(d or [], domain),
                                               {"q": f"%.{domain}", "output": "json"})
        result["wayback"] = await section("wayback", "https://archive.org/wayback/available",
                                          lambda d: _wayback(d), {"url": domain})
        sb_key = os.getenv("AMLPRO_GOOGLE_SAFE_BROWSING_KEY", "").strip()
        sb_meta = {"source": "Google Safe Browsing (phishing and malware)", "url": "https://safebrowsing.googleapis.com/v4/threatMatches:find",
                   "retrieved_at": now(), "terms_note": SB_NOTE, "advisory": SB_ADVISORY}
        if "safebrowsing" in off:
            result["safebrowsing"] = sb_meta | {"status": "disabled", "data": None}
        elif not sb_key:
            result["safebrowsing"] = sb_meta | {"status": "not_configured", "data": None,
                                                "hint": "The Super Admin can add a free Google Safe Browsing key in Control centre → Data providers."}
        else:
            body = {"client": {"clientId": "amlpro", "clientVersion": "1"},
                    "threatInfo": {"threatTypes": sorted(SB_TYPES), "platformTypes": ["ANY_PLATFORM"], "threatEntryTypes": ["URL"],
                                   "threatEntries": [{"url": f"{scheme}://{domain}/"} for scheme in ("http", "https")]}}
            try:
                r = await client.post("https://safebrowsing.googleapis.com/v4/threatMatches:find", params={"key": sb_key}, json=body)
                r.raise_for_status()
                result["safebrowsing"] = sb_meta | {"status": "ok", "data": parse_safebrowsing(r.json())}
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:  # only the type: the URL carries the key
                result["safebrowsing"] = sb_meta | {"status": "unavailable", "data": None, "error": type(exc).__name__}
        key = os.getenv("AMLPRO_ABUSECH_AUTH_KEY", "").strip()
        for sid, url, parse, send in (
                ("urlhaus", "https://urlhaus-api.abuse.ch/v1/host/", parse_urlhaus,
                 lambda: client.post("https://urlhaus-api.abuse.ch/v1/host/", data={"host": domain}, headers={"Auth-Key": key})),
                ("threatfox", "https://threatfox-api.abuse.ch/api/v1/", parse_threatfox,
                 lambda: client.post("https://threatfox-api.abuse.ch/api/v1/", json={"query": "search_ioc", "search_term": domain},
                                     headers={"Auth-Key": key}))):
            meta = {"source": next(x["name"] for x in SOURCES if x["id"] == sid), "url": url, "retrieved_at": now(), "terms_note": ABUSECH_NOTE}
            if sid in off:
                result[sid] = meta | {"status": "disabled", "data": None}
            elif not key:
                result[sid] = meta | {"status": "not_configured", "data": None,
                                      "hint": "The Super Admin can add a free abuse.ch Auth-Key in Control centre → Data providers."}
            else:
                try:
                    r = await send()
                    r.raise_for_status()
                    result[sid] = meta | {"status": "ok", "data": parse(r.json())}
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    result[sid] = meta | {"status": "unavailable", "data": None, "error": type(exc).__name__}
    finally:
        if own:
            await client.aclose()
    result["flags"] = flags(result)
    return result


async def _dns_section(fn) -> dict:
    meta = {"source": "DNS over HTTPS (Cloudflare 1.1.1.1)", "url": "https://cloudflare-dns.com/dns-query", "retrieved_at": now()}
    try:
        return meta | {"status": "ok", "data": await fn(None)}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        return meta | {"status": "unavailable", "data": None, "error": type(exc).__name__}


def _wayback(d: dict | None) -> dict:
    snap = ((d or {}).get("archived_snapshots") or {}).get("closest") or {}
    return {"latest_snapshot": snap.get("timestamp"), "snapshot_url": snap.get("url") if str(snap.get("url", "")).startswith(("http://web.archive.org", "https://web.archive.org")) else None}


def _check_rate(user) -> None:
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with connect() as db:
        audit.ensure_audit_schema(db)
        n = db.execute("""SELECT COUNT(*) FROM audit_log WHERE actor_user_id=? AND created_at>=?
                          AND action IN ('osint.domain_lookup','osint.certificate_links','osint.ip_lookup',
                                         'osint.wallet_ioc_lookup','osint.wallet_mentions')""",
                       (user["id"], since)).fetchone()[0]
    if n >= HOURLY_LIMIT:
        raise HTTPException(status_code=429, detail=f"At most {HOURLY_LIMIT} public-source lookups per hour")


@router.get("/sources")
def osint_sources(user=Depends(get_current_user)):
    off = disabled_sources()
    return {"items": [s | {"enabled": s["id"] not in off} for s in SOURCES], "note": NOTE,
            "scope": "Domain and URL lookups, plus analyst-supplied public corporate dossiers. Person identifiers (names, emails, phones) are not supported."}


@router.get("/source-register")
def source_register(user=Depends(get_current_user)):
    """Off-chain sources reviewed for AMLPro: what each gives, its terms and whether it may be used."""
    return open_lists.register()


@router.get("/domain")
async def osint_domain(q: str, user=Depends(get_current_user)):
    try:
        domain = clean_domain(q)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    _check_rate(user)
    result = await lookup(domain)
    audit.record_standalone("osint.domain_lookup", actor=user, target_type="domain", target_id=domain,
                            details={k: (result.get(k) or {}).get("status") for k in ("rdap", "dns", "certificates", "wayback", "safebrowsing", "urlhaus", "threatfox", "phishing_list")})
    return result


# ------------------------------------------------------------------ S10.5 IP and network context (RDAP)
IP_NOTE = ("Network registration context from public RDAP. An IP address identifies a network operator (often a hosting, "
           "cloud or VPN provider), never a person; shared and changing IPs are common. Treat as context only.")


def clean_ip(value: str) -> str:
    import ipaddress
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError:
        raise ValueError("Enter a valid IPv4 or IPv6 address")
    if not ip.is_global:
        raise ValueError("Private, local and reserved addresses have no public registration data")
    return str(ip)


def parse_rdap_ip(d: dict) -> dict:
    def org(entity):
        for item in (entity.get("vcardArray") or [None, []])[1]:
            if item and item[0] == "fn":
                return item[3]
        return None
    registrant = next((org(e) for e in d.get("entities") or [] if "registrant" in (e.get("roles") or [])), None)
    abuse = None
    for e in d.get("entities") or []:
        if "abuse" in (e.get("roles") or []):
            for item in (e.get("vcardArray") or [None, []])[1]:
                if item and item[0] == "email":
                    abuse = item[3]
    cidr = [f"{c.get('v4prefix') or c.get('v6prefix')}/{c.get('length')}" for c in d.get("cidr0_cidrs") or [] if c.get("length") is not None]
    return {"network_name": d.get("name"), "handle": d.get("handle"), "range": [d.get("startAddress"), d.get("endAddress")],
            "cidr": cidr, "country": d.get("country"), "type": d.get("type"), "network_operator": registrant,
            "abuse_contact": abuse, "registered": _event(d.get("events") or [], "registration"),
            "last_changed": _event(d.get("events") or [], "last changed")}


@router.get("/ip")
async def osint_ip(q: str, user=Depends(get_current_user)):
    try:
        ip = clean_ip(q)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    _check_rate(user)
    url = f"https://rdap.org/ip/{ip}"
    meta = {"source": "RDAP (registration data)", "url": url, "retrieved_at": now()}
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, max_redirects=3, headers={"User-Agent": "AMLPro-OSINT/1"},
                                 event_hooks={"request": [_guard_request]}) as client:
        try:
            data = await _fetch(client, "rdap", url)
            section = meta | ({"status": "ok", "data": parse_rdap_ip(data)} if data else {"status": "ok", "data": None,
                                                                                          "note": "No RDAP record"})
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            section = meta | {"status": "unavailable", "data": None, "error": type(exc).__name__}
    audit.record_standalone("osint.ip_lookup", actor=user, target_type="ip", target_id=ip, details={"status": section["status"]})
    return {"ip": ip, "rdap": section, "note": IP_NOTE}


# ------------------------------------------------------------------ S10.8 IOC-to-wallet pivot (source-stated links only)
IOC_NOTE = ("Threat-intelligence evidence, kept separate from blockchain attribution: shown only where ThreatFox itself lists "
            "this exact address as an indicator. It links the address to the reported malware campaign, not to a person.")


def parse_wallet_ioc(d: dict, address: str) -> list[dict]:
    if not isinstance(d, dict):
        raise ValueError("Invalid ThreatFox response")
    if d.get("query_status") in ("no_result", "no_results"):
        return []
    if d.get("query_status") != "ok" or not isinstance(d.get("data"), list):
        raise ValueError("ThreatFox search unavailable")
    out = []
    for r in d["data"]:
        # A reference or comment mentioning the wallet cannot establish a match.
        if isinstance(r, dict) and isinstance(r.get("ioc"), str) and r["ioc"].strip() == address:
            out.append({"ioc_type": str(r.get("ioc_type") or "")[:40], "threat_type": str(r.get("threat_type") or "")[:40],
                        "malware": str(r.get("malware_printable") or "")[:80], "confidence": r.get("confidence_level"),
                        "first_seen": r.get("first_seen"), "last_seen": r.get("last_seen"),
                        "reference": str(r.get("reference") or "")[:300] or None,
                        "threatfox_id": r.get("id"), "tags": [str(t)[:30] for t in (r.get("tags") or [])][:10]})
    return out


@router.post("/wallet-mentions")
def local_wallet_mentions(query: wallet_mentions.WalletQuery, user=Depends(get_current_user)):
    _check_rate(user)
    result = wallet_mentions.search(query.network, query.address, disabled_sources())
    audit.record_standalone("osint.wallet_mentions", actor=user, target_type="network", target_id=result["network"],
                            details={"status": result["status"], "matches": len(result["items"])})
    return result


async def _compare_file(network, address, file, authorised, user):
    _check_rate(user)
    result = await wallet_mentions.compare_document(network, address, file, authorised, user)
    audit.record_standalone("osint.wallet_mentions", actor=user, target_type="network", target_id=result["network"],
                            details={"status": "document", "matches": result["occurrences"]})
    return result


@router.post("/wallet-mentions/document")
async def compare_wallet_document(network: str = Form(..., max_length=40), address: str = Form(..., max_length=130),
                                  file: UploadFile = File(...), authorised: bool = Form(False),
                                  user=Depends(get_current_user)):
    return await _compare_file(network, address, file, authorised, user)


@router.post("/wallet-mentions/document/cite", status_code=201)
async def cite_wallet_document(network: str = Form(..., max_length=40), address: str = Form(..., max_length=130),
                               file: UploadFile = File(...), authorised: bool = Form(False),
                               sha256: str = Form(..., pattern="^[0-9a-f]{64}$"), case_id: str = Form(..., max_length=128),
                               user=Depends(get_current_user)):
    from app import case_management

    # Verify case access before parsing and again in the evidence write transaction.
    with connect() as db:
        case_management.ensure_case(db, case_id, user)
    result = await _compare_file(network, address, file, authorised, user)
    return case_management.add_wallet_document(case_id, result, sha256, user)


@router.get("/wallet-ioc")
async def osint_wallet_ioc(address: str, user=Depends(get_current_user)):
    address = address.strip()
    if not (20 <= len(address) <= 130) or not re.fullmatch(r"[A-Za-z0-9:]+", address):
        raise HTTPException(status_code=422, detail="Enter a wallet address")
    _check_rate(user)
    meta = {"source": "ThreatFox (abuse.ch): indicators of compromise", "url": "https://threatfox-api.abuse.ch/api/v1/",
            "retrieved_at": now(), "terms_note": ABUSECH_NOTE}
    key = os.getenv("AMLPRO_ABUSECH_AUTH_KEY", "").strip()
    if "threatfox" in disabled_sources():
        section = meta | {"status": "disabled", "data": None}
    elif not key:
        section = meta | {"status": "not_configured", "data": None,
                          "hint": "The Super Admin can add a free abuse.ch Auth-Key in Control centre → Data providers."}
    else:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": "AMLPro-OSINT/1"}) as client:
                r = await client.post("https://threatfox-api.abuse.ch/api/v1/", json={"query": "search_ioc", "search_term": address},
                                      headers={"Auth-Key": key})
                r.raise_for_status()
                section = meta | {"status": "ok", "data": parse_wallet_ioc(r.json(), address)}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            section = meta | {"status": "unavailable", "data": None, "error": type(exc).__name__}
    audit.record_standalone("osint.wallet_ioc_lookup", actor=user, target_type="address", target_id=address[:130],
                            details={"status": section["status"], "matches": len(section.get("data") or [])})
    return {"address": address, "threatfox": section, "note": IOC_NOTE}
