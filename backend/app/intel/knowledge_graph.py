"""What AMLPro's own legally sourced records link to one wallet, transaction, website or organisation (roadmap S10.10).

One step around one subject, from records that are already stored: address labels, sanctions lists, accepted public reports, documented incidents, the
phishing list and the bundled directory. No request leaves the server and nothing is added. Every link names its source, date, confidence and expiry;
a link without one says "not recorded". An expired label and a removed listing stay visible as what they are and count for nothing. Links that do not
fit together are named, not resolved. People are left out: a sanctioned person is shown as a listing without the name, and a name is looked up only in
the directory of organisations and protocols.
"""
import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.case_campaign import _host
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel import directory, documented_incidents, issuer_freezes, open_lists, sanctions
from app.intel.early_warning import ILLICIT
from app.intel.incidents import _evidence_urls
from app.intel.labels import ensure_schema as ensure_labels, norm
from app.intel.risk import SERVICE_CATEGORIES
from app.public_site import ensure_schema as ensure_reports

router = APIRouter(prefix="/api/v1/intel", tags=["Entity directory"])
MAX_LINKS = 60
NOTE = ("From records that AMLPro already holds; nothing was looked up elsewhere. A link says what a source states, with its date. It does not show who controls a wallet or that somebody did wrong. "
        "No link means that these records hold none, not that there is none. People are not covered.")
REPORT = "A public report that the Super Admin accepted after a check. Acceptance does not prove the story."


class Graph:
    def __init__(self, kind: str, name: str, network: str | None = None):
        self.nodes = {"subject": {"id": "subject", "kind": kind, "name": name, "network": network}}
        self.links, self.left_out = [], 0

    def link(self, kind: str, name: str, relation: str, *, source: str, url: str | None = None, date: str | None = None, date_means: str | None = None, confidence: str | None = None, basis: str | None = None,
             expires: str | None = None, state: str = "current", start: str = "subject", network: str | None = None, facts: dict | None = None) -> str:
        node = f"{kind}:{network or ''}:{name}"
        if len(self.links) >= MAX_LINKS:
            self.left_out += 1
            return start
        self.nodes.setdefault(node, {"id": node, "kind": kind, "name": name, "network": network})
        self.links.append({"from": start, "to": node, "relation": relation, "source": source, "source_url": url if str(url or "").startswith(("https://", "http://")) else None, "date": date, "date_means": date_means,
                           "confidence": confidence, "basis": basis, "expires": expires, "state": state, "facts": facts or {}})
        return node


def _day(value) -> str | None:
    """A date as YYYY-MM-DD. Some lists write MM/DD/YYYY or add a time; anything else is kept as the source wrote it."""
    text = str(value or "").strip()
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text):
        return f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
    if m := re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ T]\d{2}:\d{2}(:\d{2})?\.?\d*(Z|[+-]\d{2}:?\d{2})?", text):
        return m[1]   # a time, sometimes cut off ("2023-08-16 12:18:52."), adds nothing to a day
    return text or None


def _version_day(db, version_id) -> str | None:
    """When AMLPro read the list version that last named the address. A version is an id, not a date."""
    row = db.execute("SELECT retrieved_at FROM sanctions_versions WHERE id=?", (version_id,)).fetchone() if version_id else None
    return (row[0] or "")[:10] or None if row else None


def _rows(db, sql: str, params: tuple) -> list[dict]:
    return [dict(r) for r in db.execute(sql, params)]


def _reports(g: Graph, rows: list[dict], *, wallets: bool, txs: bool, sites: bool) -> None:
    for r in rows:
        about = {"source": f"Public report {r['id']}", "date": (r["reviewed_at"] or "")[:10] or None, "date_means": "accepted on", "confidence": "low", "basis": REPORT}
        incident = g.link("incident", f"{r['scam_type']} ({r['id']})", "named in a reviewed report", **about)
        if wallets:
            g.link("wallet", r["address"], "reported wallet", start=incident, network=r["network"], **about)
        if txs and r["tx_hash"]:
            g.link("transaction", r["tx_hash"], "reported transaction", start=incident, network=r["network"], **about)
        if sites:
            for host in dict.fromkeys(h for u in _evidence_urls(r["evidence_urls"]) if (h := _host(u))):
                g.link("website", host, "cited by the report; it can be the source and not the scam", start=incident, **about)


def _wallet(db, g: Graph, network: str, address: str, tenant: str) -> list[dict]:
    key, conflicts, now = norm(network, address), [], datetime.now(timezone.utc)
    current: list[dict] = []
    for r in _rows(db, "SELECT * FROM address_labels WHERE network=? AND address=? AND active=1 AND review_status='approved' AND (tenant_id IS NULL OR tenant_id=?) ORDER BY retrieved_at DESC", (network, key, tenant)):
        expired = bool(r["expires_at"]) and datetime.fromisoformat(r["expires_at"].replace("Z", "+00:00")) <= now
        written = _day(r["publication_date"])
        g.link("organisation" if r["entity"] else "label", r["entity"] or r["label"], f"labelled as {r['category']}", source=r["source"], url=r["source_url"], date=written or (r["retrieved_at"] or "")[:10] or None,
               date_means="published on" if written else "added on", confidence=r["confidence"], basis=r["classification"], expires=r["expires_at"], state="expired" if expired else "current", facts={"label": r["label"], "own_workspace": r["tenant_id"] is not None})
        if not expired:
            current.append(r)
    listed = _rows(db, "SELECT * FROM sanctions_addresses WHERE address_key=?", (sanctions.key_for(address),))
    for r in listed:
        nets, person = json.loads(r["networks"] or "[]"), (r["entity_type"] or "").lower() != "entity"
        name = f"{r['source']} listing ({'person or not stated, name left out' if person else r['entity_name']})"
        fits = network in nets
        g.link("sanctions listing", name, "listed address" if fits else "the same address is listed for another network", source=r["source"], url=sanctions.SOURCE_PAGES.get(r["source"], sanctions.SOURCE_PAGE), date=_version_day(db, r["last_version"]),
               date_means="list read on", confidence="high" if fits else "medium", basis="Official list", state="current" if r["active"] else "removed",
               facts={"programmes": json.loads(r["programs"] or "[]"), "list_version": r["last_version"], "removed_in": r["removed_version"]})
    # Freezes that Tether and Circle wrote in their own token contracts (S7.18.03); a freeze is no sanctions listing and no court finding.
    for rows in issuer_freezes.lookup(db, network, [key]).values():
        for r in rows:
            label = issuer_freezes.as_label(r)
            g.link("issuer freeze", f"{issuer_freezes._ISSUERS.get((r['network'], r['token']), 'Issuer')} {r['token']}", "frozen by the issuer" if not r["released_at"] else "was frozen by the issuer, later released",
                   source=label["source"], url=label["source_url"], date=issuer_freezes.day(r["frozen_at"]), date_means="frozen on", confidence="high", basis="Event of the token contract",
                   state="current" if not r["released_at"] else "removed", facts={"transaction": r["frozen_tx"], "released_on": issuer_freezes.day(r["released_at"])})
    _reports(g, _rows(db, "SELECT * FROM public_scam_reports WHERE status='accepted' AND network=? AND lower(address)=lower(?) ORDER BY reviewed_at DESC LIMIT 20", (network, address)), wallets=False, txs=True, sites=True)
    good, ill = sorted({r["category"] for r in current} & SERVICE_CATEGORIES), sorted({r["category"] for r in current} & ILLICIT)
    if good and ill:
        conflicts.append(f"Labels call this wallet both a service ({', '.join(good)}) and {', '.join(ill)}. A service can be used by criminals, or one label is wrong.")
    names = sorted({r["entity"] for r in current if r["entity"]}, key=str.casefold)
    if len({n.casefold() for n in names}) > 1:
        conflicts.append("Labels name different organisations: " + "; ".join(names[:6]) + ". They can be one group under two names, or one label is wrong.")
    if any(r["category"] == "sanctioned" for r in current) and listed and not any(r["active"] for r in listed):
        conflicts.append("A label says sanctioned, but the stored official lists have removed the address.")
    if any(r["active"] for r in listed) and good:
        conflicts.append("An official list names this address while a label calls it a service.")
    return [{"text": c} for c in conflicts]


def build(db, user: dict, kind: str, ref: str, network: str | None) -> dict:
    ensure_labels(db), ensure_reports(db), sanctions.ensure_schema(db)
    tenant, conflicts = str(user.get("tenant_id") or "default"), []
    if kind in ("wallet", "transaction"):
        if network not in ORDER:
            raise HTTPException(404, "Unsupported network")
        if kind == "wallet":
            try:
                ref = validate(network, ref)
            except InvalidAddress as exc:
                raise HTTPException(422, str(exc))
        elif not re.fullmatch(r"[A-Za-z0-9]{40,100}", ref):
            raise HTTPException(422, "Not a transaction hash")
    if kind == "website":
        host = _host(ref)
        if not host:
            raise HTTPException(422, "Not a website name")
        ref = host
    g = Graph(kind, ref, network if kind in ("wallet", "transaction") else None)
    if kind == "wallet":
        conflicts = _wallet(db, g, network, ref, tenant)
    elif kind == "transaction":
        if d := documented_incidents.find(network, ref):
            g.link("incident", d["incident"], "documented as part of", source=d["source"], url=d["source_url"], date=d["date"], date_means="date of the incident", confidence="high", basis="Named public analysis")
        _reports(g, _rows(db, "SELECT * FROM public_scam_reports WHERE status='accepted' AND network=? AND lower(tx_hash)=lower(?) ORDER BY reviewed_at DESC LIMIT 20", (network, ref)), wallets=True, txs=False, sites=True)
    elif kind == "website":
        c = open_lists.check(ref)
        if c["listed"]:
            g.link("list", open_lists.meta()["name"], "on the phishing list" + ("" if c["matched"] == ref else f" as {c['matched']}"), source=open_lists.meta()["name"], url=c["reference"], date=c["list_date"], date_means="list date", confidence="medium", basis="Community list")
        rows = [r for r in _rows(db, "SELECT * FROM public_scam_reports WHERE status='accepted' AND instr(lower(evidence_urls), ?) ORDER BY reviewed_at DESC LIMIT 200", (ref,)) if ref in {_host(u) for u in _evidence_urls(r["evidence_urls"])}]
        _reports(g, rows[:20], wallets=True, txs=True, sites=False)
    else:
        item = next((i for i in directory.entries() if ref.casefold() in {n.casefold() for n in [i["name"], *((i["legal"]["names"] + i["legal"]["also"]) if i["legal"] else [])]}), None)
        if item:
            g.nodes["subject"]["name"] = item["name"]
            for s in item["sources"][:10]:
                g.link("list", s["name"], f"named as {item['kind_name']}", source=s["name"], url=s["url"], date=s["date"], date_means=s["date_means"], basis="Bundled list", facts={"wallets_in_all_lists": item["wallet_count"], "networks": item["networks"]})
            for n in (item["legal"] or {}).get("names", []):
                s = item["sources"][-1]
                g.link("organisation", n, item["legal"]["relation"], source=s["name"], url=s["url"], date=s["date"], date_means=s["date_means"], confidence="high", basis="Source that states the link")
            for c in item["court_releases"]:
                g.link("official text", c["number"], "names " + "; ".join(c["companies"]), source="US SEC litigation release", url=c["url"], date=c["date"], date_means="published on", confidence="high", basis=c["stage"])
    return {"subject": g.nodes["subject"], "nodes": list(g.nodes.values()), "links": g.links, "links_left_out": g.left_out, "conflicts": conflicts, "expired": sum(x["state"] != "current" for x in g.links), "note": NOTE}


@router.get("/knowledge-graph")
def knowledge_graph(kind: str = Query(pattern="^(wallet|transaction|website|organisation)$"), ref: str = Query(min_length=3, max_length=300), network: str | None = Query(default=None, pattern=r"^[a-z0-9-]{2,40}$"), user=Depends(get_current_user)):
    with connect() as db:
        return build(db, user, kind, ref.strip(), network)
