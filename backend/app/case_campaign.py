"""Cases that record the same wallet, transaction or website, so that victims of one campaign can be handled together (roadmap S8.11.01, S7.15.03, S7.15.07).

The campaign view also says which official filings that ship with AMLPro name a wallet of these cases, and which of their websites are on the
bundled phishing list (S10.15): filings, websites and wallets on one page. A filing is an allegation or a statement, not a finding of guilt.

Only cases that the person may open are read; nothing says that other cases exist. Two cases are connected when both hold the same reference.
Addresses labelled as services, and burn addresses, are listed apart and never connect cases, because strangers use them. A connection is a
record in common. It does not show one offender.
"""
import json
import re
from collections import defaultdict, deque
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends

from app.auth import SUPER_ADMIN, get_current_user
from app.case_management import ensure_case
from app.db import connect
from app.intel import directory, open_lists
from app.intel.burn_addresses import is_burn
from app.intel.labels import labels_for, norm
from app.intel.risk import SERVICE_CATEGORIES

router = APIRouter(prefix="/api/v1/cases", tags=["Case links and reports"])
MAX_CASES, MAX_GROUP, MAX_REFERENCES, MAX_GRAPH = 1000, 50, 100, 400
# Sites with pages of many people: the host alone says nothing about one campaign.
PLATFORMS = ("facebook.com", "instagram.com", "whatsapp.com", "wa.me", "telegram.org", "telegram.me", "t.me", "twitter.com", "x.com", "youtube.com", "youtu.be", "tiktok.com",
             "linkedin.com", "reddit.com", "discord.com", "discord.gg", "google.com", "goo.gl", "bit.ly", "tinyurl.com", "github.com", "github.io", "medium.com", "blogspot.com",
             "wordpress.com", "wixsite.com", "weebly.com", "pages.dev", "vercel.app", "netlify.app", "web.app", "apple.com", "etherscan.io", "tronscan.org", "blockchain.com",
             "blockstream.info", "mempool.space", "archive.org")
OWN_PAGES = {"github.io", "blogspot.com", "wordpress.com", "wixsite.com", "weebly.com", "pages.dev", "vercel.app", "netlify.app", "web.app", "medium.com"}
POOLS = SERVICE_CATEGORIES | {"mixer", "gambling", "merchant"}
NOTE = ("Connected means that both cases record the same wallet, transaction or website. It does not show that one person is behind them. Services that "
        "many people use never connect cases. Totals add what clients reported or investigators entered; a loss with the same transaction in two cases counts once.")


def _visible(db, user: dict) -> list[dict]:
    from app.case_members import ensure_schema as ensure_members
    ensure_members(db)
    where, params = "tenant_id=?", [user.get("tenant_id", "default")]
    if user["role"] != SUPER_ADMIN:
        where += " AND (owner_user_id=? OR assigned_user_id=? OR reviewer_user_id=? OR id IN (SELECT case_id FROM case_members WHERE user_id=?))"
        params += [user["id"]] * 4
    return [dict(r) for r in db.execute(f"SELECT id, title, status, network, subject_address, created_at FROM cases WHERE {where} ORDER BY updated_at DESC LIMIT ?",
                                        (*params, MAX_CASES + 1))]


def _host(text: str) -> str | None:
    text = str(text or "").strip()
    try:
        host = urlsplit(text if "://" in text else "//" + text).hostname or ""
    except ValueError:
        return None
    host = host.lower().removeprefix("www.").rstrip(".")
    return host if re.fullmatch(r"(?:[a-z0-9-]{1,63}\.)+[a-z][a-z0-9-]{1,62}", host) else None


def _references(db, cases: list[dict]) -> dict[str, dict[tuple, set]]:
    """case id -> {(kind, network, value): how the case records it}"""
    found: dict[str, dict[tuple, set]] = {c["id"]: defaultdict(set) for c in cases}
    have = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    marks = ",".join("?" * len(found))
    rows = lambda table, sql: db.execute(sql.format(marks), list(found)) if table in have and found else ()

    def add(case, kind, network, value, how):
        if value:
            found[case][(kind, network or "", value)].add(how)
    tx = lambda value: str(value or "").strip().lower() if re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", str(value or "").strip()) else str(value or "").strip()
    for c in cases:
        if c["subject_address"]:
            add(c["id"], "wallet", c["network"], norm(c["network"] or "", c["subject_address"]), "subject wallet")
    investigations = []
    for r in rows("case_links", "SELECT case_id, kind, network, reference FROM case_links WHERE case_id IN ({})"):
        if r["kind"] == "wallet":
            add(r["case_id"], "wallet", r["network"], norm(r["network"], r["reference"]), "linked wallet")
        elif r["kind"] == "transaction":
            add(r["case_id"], "transaction", r["network"], tx(r["reference"]), "linked transaction")
        else:
            investigations.append((r["case_id"], r["reference"]))
    for r in rows("case_loss_entries", "SELECT case_id, network, tx_hash FROM case_loss_entries WHERE withdrawn_at IS NULL AND tx_hash<>'' AND case_id IN ({})"):
        add(r["case_id"], "transaction", r["network"], tx(r["tx_hash"]), "loss")
    for r in rows("case_evidence", "SELECT case_id, evidence_type, reference FROM case_evidence WHERE case_id IN ({})"):
        if re.search(r"url|domain|web|site", r["evidence_type"], re.I) and (host := _host(r["reference"])):
            add(r["case_id"], "website", "", host, "evidence reference")
    if "investigations" in have:
        for case, ref in investigations:
            row = db.execute("SELECT network, address, graph_json FROM investigations WHERE id=?", (ref,)).fetchone()
            if row is None:
                continue
            add(case, "wallet", row["network"], norm(row["network"], row["address"] or ""), "saved investigation")
            graph = json.loads(row["graph_json"] or "{}")
            for n in (graph.get("nodes") or [])[:MAX_GRAPH] if isinstance(graph, dict) else ():
                if isinstance(n, dict) and isinstance(n.get("address"), str):
                    network = str(n.get("net") or row["network"])
                    add(case, "wallet", network, norm(network, n["address"]), "saved investigation")
    return found


def _losses(db, ids: set[str]) -> list[dict]:
    if not ids or not db.execute("SELECT 1 FROM sqlite_master WHERE name='case_loss_entries'").fetchone():
        return []
    totals, seen = {}, set()
    for r in db.execute(f"SELECT * FROM case_loss_entries WHERE withdrawn_at IS NULL AND case_id IN ({','.join('?' * len(ids))}) ORDER BY created_at, id", sorted(ids)):
        if r["tx_hash"]:
            mark = (r["network"], r["tx_hash"].lower(), r["asset"].upper(), r["amount"])
            if mark in seen:
                continue
            seen.add(mark)
        row = totals.setdefault(r["asset"].upper(), {"asset": r["asset"].upper(), "confirmed": Decimal(0), "estimated": Decimal(0), "entries": 0, "without_amount": 0, "cases": set()})
        row["entries"] += 1
        row["cases"].add(r["case_id"])
        try:
            row[r["basis"]] += Decimal(r["amount"])
        except (InvalidOperation, TypeError, KeyError):
            row["without_amount"] += 1
    return [{**t, "confirmed": format(t["confirmed"], "f"), "estimated": format(t["estimated"], "f"), "cases": len(t["cases"])} for _, t in sorted(totals.items())]


FACTS = ("network", "asset", "website", "kind of incident")


def compare_facts(db, cases: list[dict], refs: dict) -> dict:
    """What connected cases have in common and how they differ (S7.15.07). Recorded facts only: no score and no conclusion about offenders.

    In common: the same value in at least two cases. A case without any value of a kind is listed as "not recorded", never as different."""
    ids = [c["id"] for c in cases]
    marks, have = ",".join("?" * len(ids)), {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    values = {c: {k: set() for k in FACTS} for c in ids}
    amounts, dates, blank = {c: defaultdict(list) for c in ids}, {c: [] for c in ids}, dict.fromkeys(ids, 0)
    for c in cases:
        if c["network"]:
            values[c["id"]]["network"].add(c["network"])
        for kind, network, value in refs.get(c["id"], ()):
            if network:
                values[c["id"]]["network"].add(network)
            if kind == "website" and not _platform(value):
                values[c["id"]]["website"].add(value)
    if "case_loss_entries" in have:
        for r in db.execute(f"SELECT * FROM case_loss_entries WHERE withdrawn_at IS NULL AND case_id IN ({marks})", ids):
            cid, asset = r["case_id"], r["asset"].upper()
            values[cid]["asset"].add(asset)
            if r["network"]:
                values[cid]["network"].add(r["network"])
            dates[cid].append(r["occurred_on"])
            try:
                amount = Decimal(r["amount"])
            except (InvalidOperation, TypeError):
                blank[cid] += 1
            else:
                amounts[cid][asset].append(amount)
    if "case_client_intake_versions" in have:
        for r in db.execute(f"""SELECT case_id, record FROM case_client_intake_versions v WHERE case_id IN ({marks})
                                AND version=(SELECT MAX(version) FROM case_client_intake_versions x WHERE x.case_id=v.case_id)""", ids):
            if kind := json.loads(r["record"]).get("incident_type"):
                values[r["case_id"]]["kind of incident"].add(str(kind).replace("_", " "))
    holders = defaultdict(set)
    for cid in ids:
        for kind in FACTS:
            for value in values[cid][kind]:
                holders[(kind, value)].add(cid)
    known = {kind: sum(bool(values[c][kind]) for c in ids) for kind in FACTS}
    rows = [{"kind": k, "value": v, "cases": len(c), "recorded_in": known[k]} for (k, v), c in sorted(holders.items(), key=lambda x: (FACTS.index(x[0][0]), -len(x[1]), x[0][1]))]
    plain = lambda d: format(d, "f")  # noqa: E731
    return {"cases_compared": len(ids), "common": [r for r in rows if r["cases"] > 1][:MAX_REFERENCES], "common_count": sum(r["cases"] > 1 for r in rows),
            "cases": [{"id": c, **{k.replace(" ", "_"): sorted(values[c][k]) for k in FACTS}, "first_loss_on": min(dates[c], default=None), "last_loss_on": max(dates[c], default=None),
                       "amounts": [{"asset": a, "entries": len(v), "lowest": plain(min(v)), "highest": plain(max(v))} for a, v in sorted(amounts[c].items())], "losses_without_amount": blank[c],
                       "not_recorded": [k for k in FACTS if not values[c][k]] + ([] if dates[c] else ["loss"])} for c in ids],
            "rule": "In common means that at least two of these cases record the same value. A network or an asset that many people use says little. The kind of incident is what the team wrote in "
                    "the latest client intake. Nothing here is a score."}


def _platform(host: str) -> bool:
    # github.io itself is a platform; name.github.io is one person's page
    return host in PLATFORMS or any(host.endswith("." + p) for p in PLATFORMS if p not in OWN_PAGES)


FILING_PACKS = ("official_us_forfeiture", "official_fbi_dprk_2023", "official_fbi_bybit_2025", "official_fbi_binance_2026")
RECORDS_NOTE = ("Official texts and one community list that ship with AMLPro, at their own dates. A filing reports what an authority alleged or stated, not a "
                "finding of guilt, and it may not say who controls a wallet. A website on the phishing list is a lead to check. A wallet or website that is on "
                "nothing here is not shown to be safe.")


@lru_cache(maxsize=1)
def filing_index() -> dict[tuple[str, str], tuple[dict, ...]]:
    """(network, address) -> the bundled official filings that name it, with the place in the filing."""
    found = defaultdict(list)
    for name in FILING_PACKS:
        pack = directory._pack(name)
        for e in pack["entries"]:
            url = e.get("source_url") or pack["source_url"]
            found[(e["network"], norm(e["network"], e["address"]))].append({
                "url": url, "where": e.get("evidence_reference") or "", "label": e.get("label") or "",
                "pack": name, "version": pack["version"], "confidence": e.get("confidence") or pack.get("confidence", "unknown"),
                "checked_on": e.get("last_verified") or pack.get("last_verified"),
            })
    return {k: tuple(v) for k, v in found.items()}


def _documents() -> dict[str, dict]:
    return {d["url"]: d for d in directory.official()}


def listed_site(host: str) -> dict:
    return open_lists.check(host)


def public_records(refs: dict, ids: list[str]) -> dict:
    """Filings that name a wallet of these cases and websites of these cases on the phishing list. Lookups in bundled files only."""
    index, docs = filing_index(), _documents()
    holders: dict[tuple, dict[str, set]] = defaultdict(dict)
    for cid in ids:
        for key, how in refs.get(cid, {}).items():
            if key[0] in ("wallet", "website"):
                holders[key][cid] = how
    filings, sites = {}, []
    wallets = sorted(k for k in holders if k[0] == "wallet")
    for key in wallets:
        for hit in index.get((key[1], key[2]), ()):
            doc = docs.get(hit["url"], {"title": hit["url"], "authority": "", "date": None, "url": hit["url"], "stage": "", "wallet_count": 0})
            item = filings.setdefault(hit["url"], {k: doc.get(k) for k in ("title", "authority", "date", "url", "stage")} | {"wallets_in_filing": doc.get("wallet_count", 0), "wallets": []})
            item["wallets"].append({"network": key[1], "address": key[2], "where": hit["where"], "label": hit["label"],
                                    "cases": [{"id": c, "recorded_as": sorted(holders[key][c])} for c in sorted(holders[key])]})
    websites = sorted(k for k in holders if k[0] == "website")
    for key in websites:
        if _platform(key[2]):
            continue
        hit = listed_site(key[2])
        if hit["listed"]:
            sites.append({"host": key[2], "matched": hit["matched"], "cases": [{"id": c, "recorded_as": sorted(holders[key][c])} for c in sorted(holders[key])]})
    m = open_lists.meta()
    ordered = sorted(filings.values(), key=lambda f: (-len({c["id"] for w in f["wallets"] for c in w["cases"]}), f["date"] or "", f["title"]))
    return {"filings": ordered[:MAX_REFERENCES], "filing_count": len(ordered), "phishing_sites": sites[:MAX_REFERENCES], "phishing_site_count": len(sites),
            "checked": {"wallets": len(wallets), "websites": len(websites)},
            "phishing_list": {"name": m["name"], "date": m["date"], "licence": m["licence"], "url": m["url"]}, "note": RECORDS_NOTE}


def campaign(db, case_id: str, user: dict) -> dict:
    cases = _visible(db, user)
    partial, cases = len(cases) > MAX_CASES, cases[:MAX_CASES]
    if all(c["id"] != case_id for c in cases):  # an old case beyond the limit is still read
        cases.append(dict(db.execute("SELECT id, title, status, network, subject_address, created_at FROM cases WHERE id=?", (case_id,)).fetchone()))
    refs, by_id = _references(db, cases), {c["id"]: c for c in cases}
    holders = defaultdict(set)
    for cid, items in refs.items():
        for key in items:
            holders[key].add(cid)
    shared = {k: v for k, v in holders.items() if len(v) > 1}
    services, wallets = {}, defaultdict(set)
    for kind, network, value in shared:
        if kind == "wallet":
            wallets[network].add(value)
    for network, addresses in wallets.items():
        labels = labels_for(db, network, sorted(addresses), user.get("tenant_id", "default"))
        for a in addresses:
            named = next((x for x in labels.get(a, []) if x.get("category") in POOLS), None)
            if named or is_burn(network, a):
                services[("wallet", network, a)] = named["label"] if named else "burn address"
    for key in shared:
        if key[0] == "website" and _platform(key[2]):
            services[key] = "a site with pages of many people"
    near = defaultdict(set)
    for key, ids in shared.items():
        if key not in services:
            for cid in ids:
                near[cid] |= ids - {cid}
    steps, queue = {case_id: 0}, deque([case_id])
    while queue:
        here = queue.popleft()
        for other in sorted(near[here], key=lambda c: by_id[c]["created_at"], reverse=True):
            if other not in steps:
                steps[other] = steps[here] + 1
                queue.append(other)
    group = sorted(steps, key=lambda c: (steps[c], by_id[c]["created_at"]))
    listed = lambda keys, ids: [{"kind": k[0], "network": k[1] or None, "value": k[2], "service": services.get(k),
                                 "cases": [{"id": c, "recorded_as": sorted(refs[c][k])} for c in sorted(shared[k] & ids)]} for k in keys]
    inside = set(group)
    keys = sorted((k for k in shared if k not in services and shared[k] & inside), key=lambda k: (-len(shared[k]), k))
    pooled = sorted((k for k in services if case_id in shared[k]), key=lambda k: (-len(shared[k]), k))
    return {"case_id": case_id, "cases_compared": len(cases), "partial": partial,
            "cases": [{**{k: by_id[c][k] for k in ("id", "title", "status", "created_at")}, "steps": steps[c]} for c in group[:MAX_GROUP]], "case_count": len(group),
            "shared": listed(keys[:MAX_REFERENCES], inside), "shared_count": len(keys), "services": listed(pooled[:MAX_REFERENCES], set(by_id)), "losses": _losses(db, inside) if len(group) > 1 else [],
            "facts": compare_facts(db, [by_id[c] for c in group[:MAX_GROUP]], refs) if len(group) > 1 else None,
            "public_records": public_records(refs, group[:MAX_GROUP]), "note": NOTE}


@router.get("/{case_id}/campaign")
def case_campaign(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        return campaign(db, case_id, user)
