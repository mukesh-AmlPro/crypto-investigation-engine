"""S2.11: paths from official documents. The comparison must not find what is not there, and the published result must match its cases."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("documented_traces", ROOT / "backend/scripts/documented_traces.py")
dt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dt)


def edge(to, amount, day="2013-04-09", hop=1):
    return {"from": "s", "to": to, "amount": amount, "timestamp": day + "T10:00:00Z", "hop": hop, "tx_hash": "t"}


def test_a_near_miss_is_not_a_hit():
    case = next(c for c in dt.CASES if c["id"] == "silk-road-theft-2013-first-wallet")
    good = edge(case["end"], "69471.082201")
    assert dt.compare(case, [good])["found"] is True
    for wrong in ([], [edge("other", "69471.082201")], [edge(case["end"], "69471.0822")], [edge(case["end"], "69471.082201", "2013-04-10")]):
        assert dt.compare(case, wrong)["found"] is False
    about = next(c for c in dt.CASES if c["id"] == "silk-road-seizure-2020")
    assert dt.compare(about, [edge("x", "69369.1662802", "2020-11-03")])["found"] is True
    assert dt.compare(about, [edge("x", "69300", "2020-11-03")])["found"] is False
    ransom = next(c for c in dt.CASES if c["id"] == "colonial-pipeline-ransom")
    assert dt.compare(ransom, [edge(ransom["end"], "69.6", hop=4)])["found"] is False  # the end alone is not the documented path


def test_the_published_result_belongs_to_these_cases_and_is_described():
    file = json.loads((ROOT / "docs/benchmarks/documented_traces.json").read_text(encoding="utf-8"))
    assert [{k: v for k, v in c.items() if k != "result"} for c in file["cases"]] == [c for c in dt.CASES if c["network"] in {x["network"] for x in file["cases"]}]
    assert all(c["source_url"].startswith("https://www.justice.gov/") for c in file["cases"])
    text = (ROOT / "docs/TRACE_ACCURACY.md").read_text(encoding="utf-8")
    assert f"{file['totals']['found']} of {file['totals']['cases']} documented" in text
