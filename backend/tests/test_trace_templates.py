"""S3.22.06 graph templates."""
from app.intel.trace_templates import TEMPLATES
from test_case_management import client  # noqa: F401


def test_templates_fit_the_trace_form(client):
    r = client.get("/api/v1/intel/trace-templates").json()
    assert len(r["templates"]) == 5 and "pre-fill" in r["note"]
    for t in TEMPLATES:
        assert t["direction"] in ("forward", "backward", "both") and 1 <= t["max_hops"] <= 4 and t["max_addresses"] in (10, 20, 40)
    assert [t["id"] for t in TEMPLATES if t["needs_target"]] == ["path_to_known"]
