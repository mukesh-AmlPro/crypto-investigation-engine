"""How the addresses of a saved graph are connected, also over time (roadmap S3.18). Arithmetic on the saved graph; nothing is fetched.

Counted are transfers only; bridge correlations are left out. The measures describe the graph that was saved, not the network: addresses that were
expanded have more links than addresses that were not, so the start address is nearly always the most central. No measure says what role an address has.

* degree: distinct addresses that paid it and that it paid
* betweenness: share of the shortest directed paths between other addresses that pass through it (Brandes, every transfer direction counts as one step)
* communities: greedy merging (Clauset, Newman and Moore). Every address starts alone; again and again the two connected groups whose merging raises
  modularity most become one, until no merging raises it. Modularity says how much denser groups are inside than by chance.
"""
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from app.auth import get_current_user
from app.chains.base import now_iso, ts_iso
from app.interop_export import normalise

router = APIRouter(prefix="/api/v1/workspace/investigations", tags=["Personal workspace"])
MAX_PATH_NODES, MAX_GROUP_NODES, MAX_EDGES, TOP, MAX_GROUPS, MAX_MEMBERS = 500, 1500, 5000, 15, 20, 50
METHODS = {
    "degree": "Distinct addresses that paid this one, and that it paid.",
    "betweenness": "Share of the shortest paths between two other addresses, along the direction of transfers, that pass through this one. 0 to 1.",
    "communities": "Every address starts alone. The two connected groups whose merging makes the groups densest inside, compared with chance, become one, again and again, until no merging helps. Direction and amount do not count. The same graph always gives the same groups; small groups beside large ones can be missed.",
    "modularity": "How much denser the groups are inside than chance would give. About 0: no real grouping. Graphs with few transfers per address reach 0.3 or more even when they are random, so a high value is no proof of groups."}
LIMITS = (
    "These numbers describe the saved graph, not the network. Addresses whose history was loaded have more links than the others, so a high number can come from how the graph was built.",
    "A central address or a shared group is a reason to look at the transfers. It does not show who controls an address, what its role is, or that a group belongs together.",
    "Services such as exchanges connect many unrelated people and can join groups that have nothing to do with each other.")


def _moment(value) -> int | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        text = str(value).strip()
        if text.isdigit():
            stamp = int(text)
        else:
            when = datetime.fromisoformat(text.replace("Z", "+00:00"))
            stamp = int((when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp())
    except (ValueError, OverflowError):
        return None
    return stamp if 1_230_000_000 <= stamp < 1 << 33 else None


def betweenness(ids: list[str], out: dict[str, set]) -> dict[str, float]:
    """Brandes for a directed graph without weights."""
    score = dict.fromkeys(ids, 0.0)
    for start in ids:
        order, before, paths, far, queue = [], defaultdict(list), Counter({start: 1}), {start: 0}, deque([start])
        while queue:
            v = queue.popleft()
            order.append(v)
            for n in out.get(v, ()):
                if n not in far:
                    far[n] = far[v] + 1
                    queue.append(n)
                if far[n] == far[v] + 1:
                    paths[n] += paths[v]
                    before[n].append(v)
        share = defaultdict(float)
        for n in reversed(order):
            for v in before[n]:
                share[v] += paths[v] / paths[n] * (1 + share[n])
            if n != start:
                score[n] += share[n]
    pairs = (len(ids) - 1) * (len(ids) - 2)
    return {i: v / pairs if pairs > 0 else 0.0 for i, v in score.items()}


def communities(ids: list[str], weight: dict[tuple[str, str], int]) -> tuple[dict[str, str], float | None]:
    """(group per address, modularity). Greedy merging; the first pair in the order of names wins a tie."""
    group, total = {i: i for i in ids}, sum(weight.values())
    if not total:
        return group, None
    degree, near = Counter(), defaultdict(Counter)
    for (a, b), n in weight.items():
        degree[a] += n
        degree[b] += n
        near[a][b] += n
        near[b][a] += n
    members, score = {i: [i] for i in ids}, -sum((d / (2 * total)) ** 2 for d in degree.values())
    gain = lambda a, b: 2 * total * near[a][b] - degree[a] * degree[b]  # whole numbers, so ties are exact; times 1 / (2 total^2)
    while True:
        best = min(((-gain(a, b), a, b) for a in near for b in near[a] if a < b), default=(0, "", ""))
        if best[0] >= 0:
            break
        _, a, b = best
        score += -best[0] / (2 * total ** 2)
        for c, n in near.pop(b).items():
            del near[c][b]
            if c != a:
                near[a][c] += n
                near[c][a] += n
        degree[a] += degree.pop(b)
        members[a] += members.pop(b)
    return {i: g for g, xs in members.items() for i in xs}, score


def measure(edges: list[dict]) -> dict:
    """Degree and betweenness of the addresses that these transfers touch."""
    out, into, count = defaultdict(set), defaultdict(set), Counter()
    for e in edges:
        a, b = e["source"], e["target"]
        count[a] += 1
        count[b] += a != b
        if a != b:
            out[a].add(b)
            into[b].add(a)
    ids = sorted(count)
    between = betweenness(ids, out) if len(ids) <= MAX_PATH_NODES else None
    rows = [{"id": i, "paid_by": len(into[i]), "paid_to": len(out[i]), "degree": len(into[i] | out[i]), "transfers": count[i], "betweenness": None if between is None else round(between[i], 4)} for i in ids]
    rows.sort(key=lambda r: (-(r["betweenness"] or 0), -r["degree"], r["id"]))
    return {"addresses": len(ids), "transfers": len(edges), "rows": rows}


def analyse(graph: dict, windows: int = 6) -> dict:
    moves = [e for e in graph["edges"] if not str(e.get("movement") or "").startswith("bridge")]
    left_out, cut = len(graph["edges"]) - len(moves), max(0, len(moves) - MAX_EDGES)
    moves = moves[:MAX_EDGES]
    about = {n["id"]: {"id": n["id"], "address": n.get("address") or n["id"], "label": n.get("label"), "network": n.get("network")} for n in graph["nodes"]}
    timed = [(t, e) for e in moves if (t := _moment(e.get("timestamp") or e.get("time"))) is not None]
    whole = measure(moves)
    weight = Counter((min(e["source"], e["target"]), max(e["source"], e["target"])) for e in moves if e["source"] != e["target"])
    too_many = whole["addresses"] > MAX_GROUP_NODES
    group, modularity = ({r["id"]: r["id"] for r in whole["rows"]}, None) if too_many else communities([r["id"] for r in whole["rows"]], weight)
    members = defaultdict(list)
    for r in whole["rows"]:
        members[group[r["id"]]].append(r["id"])
    groups = sorted((m for m in members.values() if len(m) > 1), key=lambda m: (-len(m), m[0]))
    named = lambda r: {**about.get(r["id"], {"address": r["id"]}), **r}
    parts = []
    if timed and windows > 1 and (first := min(t for t, _ in timed)) < (last := max(t for t, _ in timed)):
        width = (last - first) / windows
        boxes = defaultdict(list)
        for t, e in timed:
            boxes[min(windows - 1, int((t - first) / width))].append(e)
        for i in range(windows):
            m = measure(boxes[i])
            parts.append({"from": ts_iso(int(first + i * width)), "to": ts_iso(int(first + (i + 1) * width)), "addresses": m["addresses"], "transfers": m["transfers"], "top": [named(r) for r in m["rows"][:5]]})
    missing = []
    if len(moves) > len(timed):
        missing.append(f"{len(moves) - len(timed)} of {len(moves)} transfers have no known time. They count in the totals and are in no time window.")
    if left_out:
        missing.append(f"{left_out} bridge correlation(s) are not transfers and are left out.")
    if cut:
        missing.append(f"{cut} transfers above the limit of {MAX_EDGES} were not used, so every number here is incomplete.")
    if whole["addresses"] > MAX_PATH_NODES:
        missing.append(f"Betweenness is not calculated for more than {MAX_PATH_NODES} addresses at once, so it is unknown there.")
    if alone := len(graph["nodes"]) - whole["addresses"]:
        missing.append(f"{alone} address(es) have no transfer in the saved graph.")
    if too_many:
        missing.append(f"Groups are not calculated for more than {MAX_GROUP_NODES} addresses, so they are unknown.")
    if not parts:
        missing.append("There are no time windows, because fewer than two different times are known.")
    return {"addresses": whole["addresses"], "transfers": whole["transfers"], "central": [named(r) for r in whole["rows"][:TOP]], "windows": parts,
            "communities": [{"size": len(m), "members": [about.get(i, {"id": i, "address": i}) for i in m[:MAX_MEMBERS]], "members_omitted": max(0, len(m) - MAX_MEMBERS)} for m in groups[:MAX_GROUPS]],
            "communities_total": len(groups), "modularity": None if modularity is None else round(modularity, 3), "methods": METHODS, "missing": missing, "limits": list(LIMITS)}


@router.get("/{iid}/analytics")
async def graph_analytics(iid: str, windows: int = Query(6, ge=2, le=24), user=Depends(get_current_user)):
    from app.intel.workspace import get_investigation
    item = await run_in_threadpool(get_investigation, iid, user)
    graph = normalise(item)
    if not graph["edges"]:
        raise HTTPException(status_code=422, detail="This saved investigation has no transfers to analyse")
    return {"investigation_id": iid, "title": item.get("title"), "saved_at": item.get("updated_at"), "snapshot_sha256": item.get("snapshot_sha256"), "generated_at": now_iso(),
            **await run_in_threadpool(analyse, graph, windows)}
