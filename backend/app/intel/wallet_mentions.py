"""Exact, local wallet mentions (S10.8.02). No crawler, provider call or personal lookup."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.intel import directory

# Only sources already reviewed for distribution with this repository. Do not scan
# the pack directory, analyst notes, private case files or imported research labels.
OFFICIAL = {
    "official_us_forfeiture": ("Civil filing", {"www.justice.gov", "www.secretservice.gov", "storage.courtlistener.com"}),
    "official_fbi_dprk_2023": ("Official advisory", {"www.fbi.gov"}),
    "official_fbi_bybit_2025": ("Official advisory", {"www.ic3.gov"}),
    "official_fbi_binance_2026": ("Official advisory", {"www.fbi.gov"}),
}
COMMUNITY = {
    "bitcoin_mining_pools": ("bitcoin-data/mining-pools", "LICENSE_bitcoin_mining_pools.txt",
                             "A reported pool payout address. It does not identify its controller."),
    "community_mew_darklist": ("MyEtherWallet/ethereum-lists", "LICENSE_ethereum_lists.txt",
                               "A community report, which may be outdated or disputed."),
}
SOURCES = (*OFFICIAL, *COMMUNITY)
NOTE = ("Only the listed local snapshots were searched. No match does not mean a wallet is safe. "
        "A mention does not prove ownership, guilt or a sanctions match. Check the original document and later corrections.")


class WalletQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    network: str = Field(min_length=1, max_length=40)
    address: str = Field(min_length=2, max_length=130)


def _pair(network: str, address: str) -> tuple[str, str]:
    if network not in ORDER:
        raise HTTPException(422, "Select an enabled network.")
    try:
        return network, validate(network, address)
    except InvalidAddress as exc:
        raise HTTPException(422, "Enter a valid wallet address for the selected network.") from exc


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _approved_url(url: str, allowed: set[str]) -> bool:
    try:
        p = urlsplit(url)
    except ValueError:
        return False
    return (p.scheme == "https" and p.netloc.lower() in allowed and not p.query and not p.fragment
            and not any(c.isspace() or c == "\\" for c in url))


def _official_records():
    # Share the campaign view's exact index and the directory's dates and qualification.
    from app.case_campaign import filing_index

    docs = {d["url"]: d for d in directory.official()}
    for (network, address), hits in filing_index().items():
        for hit in hits:
            key = hit["pack"]
            if key not in OFFICIAL:
                continue
            kind, hosts = OFFICIAL[key]
            doc = docs[hit["url"]]
            if not _approved_url(doc["url"], hosts):
                raise ValueError("Unapproved filing origin")
            yield {"source_id": key, "source_class": kind, "title": doc["title"], "url": doc["url"],
                   "published_on": doc["date"], "version": hit["version"], "checked_on": hit["checked_on"],
                   "network": network, "address": address, "label": hit["label"], "locator": hit["where"],
                   "licence": "US government publication, factual address references only",
                   "scope": doc["stage"], "reliability": hit["confidence"], "review": "Bundled official source"}


def _community_records(key):
    repository, notice, scope = COMMUNITY[key]
    pack = directory._pack(key)
    url = pack["source_url"]
    if (pack.get("license") != "MIT" or not (directory.PACK_DIR / notice).is_file()
            or not _approved_url(url, {"github.com"})
            or not url.startswith(f"https://github.com/{repository}/blob/{pack['source_commit']}/")):
        raise ValueError("Unapproved dataset or missing attribution")
    for entry in pack["entries"]:
        yield {"source_id": key, "source_class": "Community dataset", "title": pack["source"], "url": url,
               "published_on": entry.get("publication_date") or None, "version": pack["source_commit"],
               "checked_on": entry.get("last_verified") or pack.get("last_verified"), "network": entry.get("network"), "address": entry["address"],
               "label": entry["label"], "locator": entry.get("evidence_reference") or "",
               "licence": f"MIT, {repository} ({notice})", "scope": scope,
               "reliability": pack["confidence"], "review": "Community report, requires independent review"}


def _index(rows):
    index = defaultdict(list)
    for row in rows:
        network, address = row["network"], row["address"].strip()
        # A missing chain is never inferred from the bytes. Keep such rows under
        # the exact spelling and display them separately from confirmed network matches.
        if network:
            address = validate(network, address)
        elif not address:
            raise ValueError("Missing address")
        index[(network or None, address)].append({**row, "network": network or None, "address": address})
    if not index:
        raise ValueError("Empty source")
    return index, {row["source_id"] for hits in index.values() for row in hits}


@lru_cache(maxsize=3)
def _source_index(group):
    return _index(_official_records() if group == "filings" else _community_records(group))


def group_records(records: list[dict]) -> list[dict]:
    """Group identical claims and link all URLs shared by a correction or mirror."""
    groups = {}
    origins = {}
    for row in sorted(records, key=lambda r: (r["url"], r["source_id"], _digest(r))):
        claim = {k: row.get(k) for k in ("network", "address", "title", "published_on", "locator", "label", "scope", "review")}
        key = _digest(claim)
        if key not in groups:
            groups[key] = {**row, "urls": [], "copies": 0}
        item = groups[key]
        item["copies"] += 1
        if row["url"] not in item["urls"]:
            item["urls"].append(row["url"])
        origins.setdefault(row["url"], {row["url"]})
    # Claims shared by two URLs identify a single origin, including transitive
    # links. Keep conflicting statements from that origin as separate evidence.
    for item in groups.values():
        linked = set().union(*(origins[url] for url in item["urls"]))
        for url in linked:
            origins[url] = linked
    out = []
    for item in groups.values():
        item["origin"] = _digest(min(origins[item["url"]]))
        item["sha256"] = _digest({k: v for k, v in item.items() if k not in ("sha256", "reference")})
        out.append(item)
    return sorted(out, key=lambda r: (r["published_on"] or "", r["sha256"]), reverse=True)


def search(network: str, address: str, disabled: set[str]) -> dict:
    network, address = _pair(network, address)
    rows, searched, unavailable = [], [], []
    for group, keys in (("filings", tuple(OFFICIAL)), *((k, (k,)) for k in COMMUNITY)):
        enabled = [k for k in keys if k not in disabled]
        if not enabled:
            continue
        try:
            index, available = _source_index(group)
        except (OSError, KeyError, TypeError, ValueError, AttributeError):
            unavailable.extend(enabled)
            continue
        unavailable.extend(k for k in enabled if k not in available)
        searched.extend(k for k in enabled if k in available)
        for pair, match in (((network, address), "exact"), ((None, address), "ambiguous")):
            rows.extend({**row, "match": match} for row in index.get(pair, ()) if row["source_id"] in enabled)
    items = group_records(rows)
    for item in items:
        item["reference"] = f"{network}:{address}:{item['sha256']}"
    return {"network": network, "address": address, "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "status": "unavailable" if not searched else "complete" if len(searched) == len(SOURCES) else "partial",
            "coverage": {"sources": len(searched), "searched": searched, "unavailable": unavailable,
                         "disabled": [k for k in SOURCES if k in disabled]},
            "items": items, "exact_origins": len({i["origin"] for i in items if i["match"] == "exact"}), "note": NOTE}


def citation(reference: str, disabled: set[str]) -> dict:
    """Re-read the actual record. Never trust a title, source or conclusion supplied by the browser."""
    network, _, value = reference.partition(":")
    address, _, digest = value.rpartition(":")
    if len(digest) != 64:
        raise HTTPException(422, "Missing wallet mention reference.")
    result = search(network, address, disabled)
    row = next((entry for entry in result["items"] if entry["reference"] == reference), None)
    if not row:
        raise HTTPException(409, "This reference has changed or is unavailable. Search again before citing it.")
    # Publication dates in these packs have day precision only. Do not invent a time of day.
    return {"evidence_type": "osint wallet mention", "label": f"Wallet mention in {row['source_class'].lower()}",
            "reference": reference, "source": row["title"], "source_url": row["url"],
            "description": (f"Query: {network} {result['address']}\nSource network: {row['network'] or 'unstated'} "
                            f"({row['match']})\n{row['label']}\n{row['locator']}\nPublished: {row['published_on'] or 'unknown'}\n"
                            f"Source: {row['source_id']} / {row['version']}\nRecord SHA-256: {digest}\n"
                            f"Last checked: {row['checked_on'] or 'unknown'}. Records grouped: {row['copies']}.\n"
                            f"Review: {row['review']}. Source confidence: {row['reliability']}. {row['licence']}"),
            "limitations": f"{row['scope']} {NOTE}"}


DOCUMENT_NOTE = ("Only the address was compared. The document's network was not established. "
                 "A matching format does not prove ownership or wrongdoing. Check the original file and its context.")


async def compare_document(network: str, address: str, file, authorised: bool, user: dict) -> dict:
    """Return just the matching address locations from one explicitly authorised, in-memory upload."""
    from app.intel import document_addresses

    network, address = _pair(network, address)
    doc = await document_addresses.document_addresses(file=file, authorised=authorised, user=user)
    hits = [r for r in doc["addresses"] if r["address"] == address and network in r["networks"]]
    locations = []
    for hit in hits:
        for place in hit["locations"]:
            # A worksheet title can contain a person's name. Do not return or save it.
            if doc["kind"] == "xlsx":
                place = "cell " + place.rsplit("!", 1)[-1] + " (sheet name omitted)"
            if place not in locations:
                locations.append(place)
    return {**{k: doc[k] for k in ("kind", "sha256", "complete", "limits", "coverage")},
            "network": network, "address": address, "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "match": "ambiguous" if hits else "none", "locations": locations[:document_addresses.MAX_LOCATIONS],
            "occurrences": sum(h["occurrences"] for h in hits),
            "note": DOCUMENT_NOTE + (" The same text could be a transaction hash." if any(
                h["could_be_transaction_hash"] for h in hits) else "")}


def document_citation(result: dict, expected: str) -> dict:
    if result["match"] == "none" or expected != result["sha256"]:
        raise HTTPException(409, "The file or match has changed. Compare the document again.")
    return {"evidence_type": "osint wallet document", "label": "Address in an authorised document",
            "reference": f"{result['network']}:{result['address']}:{expected}",
            "source": f"Analyst-provided {result['kind']} document, authorisation confirmed by uploader",
            "description": (f"Query: {result['network']} {result['address']}\nDocument SHA-256: {expected}\n"
                            f"Occurrences: {result['occurrences']}. First locations: {', '.join(result['locations'])}.\n"
                            "Address only. Network unconfirmed. The file was not saved with this citation."),
            "limitations": " ".join([result["note"], result["coverage"], *result["limits"]])}
