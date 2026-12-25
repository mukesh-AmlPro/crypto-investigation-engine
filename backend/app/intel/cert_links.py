"""Websites that stand on one certificate with a searched site (roadmap S10.15.05).

The public certificate logs (crt.sh) are read; the website itself is never contacted. One certificate for several sites means that somebody who controlled
all of them, or the hosting company of all of them, asked for it. It does not name anyone, so the result is a lead and says why it can be a coincidence.
"""
import asyncio

import httpx
from cryptography import x509
from fastapi import APIRouter, Depends, HTTPException

from app import audit
from app.auth import get_current_user
from app.intel import open_lists, osint

router = APIRouter(prefix="/osint", tags=["OSINT"])
MAX_CERTIFICATES, MAX_NAMES, MANY_SITES, SECONDS, LIST_URL = 6, 200, 10, 40, "https://crt.sh/"
# Endings under which strangers register: the site is one label longer than usual. Not a complete public list, and the page says so.
SECOND_LEVEL = {"ac", "co", "com", "edu", "gob", "gov", "net", "or", "org"}
PLATFORMS = ("blogspot.com", "firebaseapp.com", "github.io", "herokuapp.com", "netlify.app", "onrender.com", "pages.dev", "vercel.app", "web.app", "workers.dev")
NOTES = ("The certificates come from public logs. AMLPro did not open any of these websites.",
         "One certificate shows that the sites were run together or by the same hosting company at that time. It does not show who that is.",
         "Site names are cut by a simple rule (example.co.uk counts as one site), so an unusual ending can be split wrongly.")


def site_of(name: str) -> str:
    labels = name.lower().strip(".").removeprefix("*.").split(".")
    long = any(name.lower().endswith("." + p) for p in PLATFORMS) or (len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in SECOND_LEVEL)
    return ".".join(labels[-3:] if long else labels[-2:])


def choose(rows: list) -> list[dict]:
    """One entry per certificate (a log lists the draft and the final one), the newest and the oldest first, because owners change."""
    seen = {}
    for r in sorted((r for r in rows or [] if isinstance(r, dict) and str(r.get("id", "")).isdigit()), key=lambda r: str(r.get("not_before")), reverse=True):
        seen.setdefault(str(r.get("serial_number") or r["id"]), r)
    all_rows = list(seen.values())
    if len(all_rows) <= MAX_CERTIFICATES:
        return all_rows
    step = (len(all_rows) - 1) / (MAX_CERTIFICATES - 1)
    return [all_rows[round(i * step)] for i in range(MAX_CERTIFICATES)]


def names_in(pem: bytes) -> list[str]:
    found = x509.load_pem_x509_certificate(pem).extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    return sorted({str(n).lower()[:253] for n in found})[:MAX_NAMES]


async def _get(client: httpx.AsyncClient, params: dict) -> httpx.Response:
    for attempt in (1, 2):  # the log answers 502 now and then
        r = await client.get(LIST_URL, params=params)
        if r.status_code < 500 or attempt == 2:
            break
        await asyncio.sleep(1)
    r.raise_for_status()
    return r


async def links(domain: str, client: httpx.AsyncClient | None = None) -> dict:
    own, client = client is None, client or httpx.AsyncClient(timeout=SECONDS, headers={"User-Agent": "AMLPro-OSINT/1"}, event_hooks={"request": [osint._guard_request]})
    try:
        rows = (await _get(client, {"q": domain, "output": "json"})).json()
        chosen, gate = choose(rows), asyncio.Semaphore(2)

        async def read(row):
            about = {"id": int(row["id"]), "issuer": str(row.get("issuer_name", ""))[:200], "from": str(row.get("not_before", ""))[:10], "to": str(row.get("not_after", ""))[:10],
                     "url": f"{LIST_URL}?id={int(row['id'])}", "names": None, "sites": None, "many_sites": None}
            async with gate:
                try:
                    names = names_in((await _get(client, {"d": str(row["id"])})).content)
                except (httpx.HTTPError, ValueError, x509.ExtensionNotFound):
                    return about
            sites = sorted({site_of(n) for n in names} - {site_of(domain)})
            return {**about, "names": len(names), "sites": sites, "many_sites": len(sites) >= MANY_SITES}
        read_certificates = await asyncio.gather(*(read(r) for r in chosen))
    finally:
        if own:
            await client.aclose()
    others = {}
    for c in read_certificates:
        for site in c["sites"] or []:
            entry = others.setdefault(site, {"site": site, "certificates": [], "only_with_many": True, "on_phishing_list": open_lists.check(site)["listed"]})
            entry["certificates"].append(c["id"])
            entry["only_with_many"] = entry["only_with_many"] and c["many_sites"]
    total = len({str(r.get("serial_number") or r.get("id")) for r in rows or [] if isinstance(r, dict)})
    return {"domain": domain, "site": site_of(domain), "certificates": read_certificates, "certificates_in_log": total, "certificates_read": sum(c["names"] is not None for c in read_certificates),
            "sites": sorted(others.values(), key=lambda s: (s["only_with_many"], not s["on_phishing_list"], -len(s["certificates"]), s["site"])), "many_sites_from": MANY_SITES,
            "source": "Certificate transparency (crt.sh)", "source_url": LIST_URL, "retrieved_at": osint.now(), "notes": list(NOTES)}


@router.get("/certificate-links")
async def certificate_links(q: str, user=Depends(get_current_user)):
    """Other websites on the certificates of this one. Public logs only; counts as one website lookup."""
    try:
        domain = osint.clean_domain(q)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if "crtsh" in osint.disabled_sources():
        raise HTTPException(status_code=409, detail="The certificate source is switched off here")
    osint._check_rate(user)
    try:
        result = await asyncio.wait_for(links(domain), 4 * SECONDS)
    except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
        raise HTTPException(status_code=502, detail="The certificate log did not answer. This says nothing about the website. Try again later.") from None
    audit.record_standalone("osint.certificate_links", actor=user, target_type="domain", target_id=domain,
                            details={"certificates_read": result["certificates_read"], "sites": len(result["sites"])})
    return result
