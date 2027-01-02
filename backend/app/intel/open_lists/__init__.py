"""Bundled open-licence off-chain lists: no key, no network call (roadmap S10.15).

* phishing_domains.txt.gz: crypto phishing domains from polkadot-js/phishing (Apache-2.0), built by
  scripts/build_open_scam_lists.py at a pinned commit.
* solana_liquidity_removed.tsv.gz: Solana tokens from the SolRPDS study (CC BY 4.0) whose pool liquidity was taken out and whose
  trading then stopped, built by scripts/build_solrpds_signals.py. A research signal, never a scam label or part of a score.
* crypto_complaints.json.gz: complaints about virtual currency per company from the US CFPB database (CC0), counts only, built by
  scripts/build_crypto_complaints.py.
* sec_company_cases.tsv.gz: US SEC litigation releases that name a company (US government data), built by scripts/build_sec_cases.py.
* company_names.json: legal names behind a few brands, each with the source that states the link.
* ofac_address_dates.json: since when an archive of OFAC's list holds each address (MIT, 0xB10C), built by scripts/build_ofac_address_dates.py and read by
  app/intel/listing_dates.py.
* source_register.json: which off-chain sources may be used, on what terms, and which may not.
"""
from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
NOTE = "A community list at a fixed date. Listed is a lead to check, not proof; not listed does not mean safe."


@lru_cache(maxsize=1)
def meta() -> dict:
    return json.loads((HERE / "phishing_domains.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def domains() -> frozenset[str]:
    return frozenset(gzip.decompress((HERE / "phishing_domains.txt.gz").read_bytes()).decode("ascii").split())


@lru_cache(maxsize=1)
def solana_meta() -> dict:
    return json.loads((HERE / "solana_liquidity_removed.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _solana_tokens() -> dict[str, tuple[int, str, str]]:
    rows = (line.split("\t") for line in gzip.decompress((HERE / "solana_liquidity_removed.tsv.gz").read_bytes()).decode("ascii").splitlines())
    return {mint: (int(pools), first, last) for mint, pools, first, last in rows}


def solana_token(mint: str) -> dict | None:
    """What the study observed about one token. Solana addresses are case-sensitive."""
    found = _solana_tokens().get(mint)
    if not found:
        return None
    m, (pools, first, last) = solana_meta(), found
    return {"dataset": "SolRPDS study", "pools": pools, "first_day": first, "last_day": last, "cutoff": m["cutoff"], "licence": m["licence"],
            "reference": m["url"], "credit": m["credit"],
            "text": (f"SolRPDS study: at least 95% of the liquidity added to {pools} pool{'' if pools == 1 else 's'} of this token was taken out "
                     f"(last pool activity {last}) and trading had stopped by {m['cutoff']}. This pattern occurs in rug pulls and also when a "
                     "project is abandoned. It is not proof.")}


@lru_cache(maxsize=1)
def complaints_meta() -> dict:
    return json.loads((HERE / "crypto_complaints_meta.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _complaints() -> dict[str, dict]:
    return json.loads(gzip.decompress((HERE / "crypto_complaints.json.gz").read_bytes()))


def _words(name: str) -> str:
    return " " + " ".join(re.findall(r"\w+", name.casefold())) + " "


def crypto_complaints(*names: str | None) -> dict:
    """Stored counts for companies whose recorded name contains one of these names as whole words."""
    wanted = [w for n in names if n and (w := _words(n)).strip()]
    found = sorted(((c, d) for c, d in _complaints().items() if any(w in _words(c) for w in wanted)), key=lambda x: -x[1]["total"])
    m = complaints_meta()
    return {"companies": [{"company": c, **d} for c, d in found[:5]], "matched": len(found), "updated": m["updated"], "licence": m["licence"], "url": m["url"],
            "covers": f"{m['complaints']:,} complaints about virtual currency, {m['first_year']} to {m['updated']}"}


@lru_cache(maxsize=1)
def _company_names() -> dict:
    return json.loads((HERE / "company_names.json").read_text(encoding="utf-8"))


def known_names(name: str) -> dict | None:
    """The legal names behind a brand, where a named source states the link. Only the full brand name matches."""
    wanted = _words(name)
    return next((n for n in _company_names()["names"] if wanted.strip() and any(_words(b) == wanted for b in n["brand"])), None)


@lru_cache(maxsize=1)
def sec_meta() -> dict:
    return json.loads((HERE / "sec_company_cases.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _sec_cases() -> tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...]:
    rows = (line.split("\t") for line in gzip.decompress((HERE / "sec_company_cases.tsv.gz").read_bytes()).decode("utf-8").splitlines())
    return tuple((path, day, tuple((n, _words(n)) for n in names)) for path, day, *names in rows)


def sec_cases(*names: str | None) -> dict:
    """Releases whose recorded company name contains one of these names as whole words, newest first."""
    wanted = {w for n in names if n and (w := _words(n)).strip()}
    found = []
    for path, day, companies in _sec_cases():
        hit = [n for n, words in companies if any(w in words for w in wanted)]
        if hit:
            number = re.search(r"lr-?(\d+(?:-\d+)?[a-z]?)", path, re.I)
            found.append({"number": f"LR-{number.group(1)}" if number else "Release", "published": day, "companies": hit[:3],
                          "url": "https://www.sec.gov/" + path.replace("~", "enforcement-litigation/litigation-releases/", 1)})
    m = sec_meta()
    return {"cases": found[:10], "matched": len(found), "updated": m["updated"], "since": m["since"], "releases": m["releases"], "url": m["url"]}


@lru_cache(maxsize=1)
def register() -> dict:
    return json.loads((HERE / "source_register.json").read_text(encoding="utf-8"))


def check(domain: str) -> dict:
    """Is this host, or a parent domain of it, on the list? Shared hosting domains are never on it (see the build script)."""
    parts, listed = domain.lower().rstrip(".").split("."), domains()
    match = next((h for h in (".".join(parts[i:]) for i in range(len(parts) - 1)) if h in listed), None)
    m = meta()
    return {"listed": match is not None, "matched": match, "list_date": m["date"], "domains_in_list": m["domains"],
            "licence": m["licence"], "reference": m["url"], "note": NOTE}
