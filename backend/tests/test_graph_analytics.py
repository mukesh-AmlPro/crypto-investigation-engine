"""S3.18: degree, betweenness and groups of a saved graph over time. TEST FIXTURE graphs with results that can be checked by hand."""
import json

from fastapi.testclient import TestClient

from app.intel import graph_analytics as ga
from app.main import app
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

edge = lambda a, b, day=None, **k: {"id": f"{a}{b}{day}", "source": a, "target": b, **({"timestamp": f"2026-01-{day:02d}T00:00:00Z"} if day else {}), **k}
graph = lambda edges, extra=(): {"nodes": [{"id": i, "address": "addr-" + i, "network": "bitcoin"} for i in sorted({x for e in edges for x in (e["source"], e["target"])} | set(extra))], "edges": edges}
row = lambda d, i: next(r for r in d["central"] if r["id"] == i)


def test_betweenness_and_degree_on_a_path_and_two_equal_ways():
    d = ga.analyse(graph([edge("a", "b"), edge("b", "c"), edge("c", "d")]))
    assert [row(d, i)["betweenness"] for i in "abcd"] == [0, round(2 / 6, 4), round(2 / 6, 4), 0] and (row(d, "b")["paid_by"], row(d, "b")["paid_to"]) == (1, 1)
    d = ga.analyse(graph([edge("a", "b"), edge("a", "c"), edge("b", "d"), edge("c", "d")]))
    assert row(d, "b")["betweenness"] == row(d, "c")["betweenness"] == round(0.5 / 6, 4)
    d = ga.analyse(graph([edge("a", "b"), edge("c", "b")]))  # money does not flow through b
    assert row(d, "b")["betweenness"] == 0 and row(d, "b")["paid_by"] == 2


def test_two_tight_groups_with_one_transfer_between_them():
    tight = lambda xs: [edge(a, b) for a in xs for b in xs if a < b]
    edges = tight("abc") + tight("xyz") + [edge("c", "x")]
    d = ga.analyse(graph(edges))
    assert [sorted(m["id"] for m in g["members"]) for g in d["communities"]] == [["a", "b", "c"], ["x", "y", "z"]] and round(d["modularity"], 2) == 0.36
    assert ga.analyse(graph(edges[::-1]))["communities"] == d["communities"], "the order of the transfers does not matter"


def test_windows_follow_the_time_and_unknown_times_are_named():
    d = ga.analyse(graph([edge("a", "b", 1), edge("a", "b", 2), edge("b", "c", 11), edge("c", "d")], extra="z"), windows=2)
    assert [(w["transfers"], w["top"][0]["id"]) for w in d["windows"]] == [(2, "a"), (1, "b")] and d["windows"][0]["from"].startswith("2026-01-01")
    text = " ".join(d["missing"])
    assert "1 of 4 transfers have no known time" in text and "1 address(es) have no transfer" in text
    d = ga.analyse(graph([edge("a", "b", 1)]))
    assert d["windows"] == [] and "no time windows" in " ".join(d["missing"])


def test_limits_and_bridges(monkeypatch):
    monkeypatch.setattr(ga, "MAX_PATH_NODES", 2)
    monkeypatch.setattr(ga, "MAX_EDGES", 2)
    d = ga.analyse(graph([edge("a", "b"), edge("b", "c"), edge("c", "d"), edge("a", "d", movement="bridge correlation, not a transfer")]))
    text = " ".join(d["missing"])
    assert d["transfers"] == 2 and d["central"][0]["betweenness"] is None and "1 bridge" in text and "1 transfers above the limit" in text and "not calculated" in text
    assert not any(w in json.dumps(d).lower() for w in ("launder", "ringleader", "suspicious")) and any("does not show who controls" in x for x in d["limits"])


def test_times_in_other_forms():
    assert ga._moment("1767225600") == ga._moment("2026-01-01T00:00:00Z") == ga._moment("2026-01-01T00:00:00") and [ga._moment(v) for v in (None, "", "soon", True, "12", "1" * 30)] == [None] * 6


def test_only_the_owner_can_read_it():
    as_user(INV)
    c = TestClient(app)
    new = lambda g: c.post("/api/v1/workspace/investigations", json={"title": "Graph", "network": "bitcoin", "graph": g}).json()["id"]
    iid = new(graph([edge("a", "b", 1), edge("b", "c", 5)]))
    url = f"/api/v1/workspace/investigations/{iid}/analytics"
    assert c.get(url).json()["addresses"] == 3 and c.get(url + "?windows=1").status_code == 422
    assert c.get(f"/api/v1/workspace/investigations/{new({'nodes': [{'id': 'a'}]})}/analytics").status_code == 422
    as_user({**INV, "id": "someone-else", "email": "x@test", "tenant_id": "other"})
    assert c.get(url).status_code == 404
