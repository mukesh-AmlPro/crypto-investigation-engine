"""The acceptance audit (docs/roadmap/ACCEPTANCE_AUDIT.md) is generated from the tracker and never changes a status."""
import copy
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("acceptance_audit", ROOT / "scripts" / "acceptance_audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_audit_file_is_in_sync_with_the_tracker():
    assert audit.main(["--check"]) == 0, "Run: python scripts/acceptance_audit.py"


def test_audit_reads_without_changing_statuses():
    data = audit.roadmap.load()
    before = copy.deepcopy(data)
    audit.render(data)
    assert data == before


def test_entries_are_classified_from_evidence_and_next_step():
    ci = "python -m pytest tests/ -v\nnode --test scripts/tests/*.cjs"
    entry = {"id": "SX.1", "title": "T", "status": "CODE COMPLETE",
             "evidence": "Tests: backend/tests/test_customer_policy.py, test_tx_views_ui.cjs, tests/test_does_not_exist_x.py. On production 2026-12-30.",
             "next": "Owner production check"}
    row = audit.audit_entry(entry, ci)
    assert row["tests"] == ["backend/tests/test_customer_policy.py", "scripts/tests/test_tx_views_ui.cjs"]
    assert row["batch"] == "Owner production check" and row["production_noted"]
    assert row["gaps"] == ["cited test missing: tests/test_does_not_exist_x.py"]
    bare = audit.audit_entry({**entry, "evidence": "Merged.", "next": "Diamond proxies and role holders."}, ci)
    assert bare["batch"] == audit.ENGINEERING
    assert bare["gaps"] == ["no regression test named in the evidence", "no production observation written down"]
    assert audit.audit_entry({**entry, "next": "Licence review by a person"}, ci)["batch"].startswith("Permission")


def test_accepted_and_open_entries_are_not_audited():
    data = json.loads(json.dumps(audit.roadmap.load()))
    statuses = {r["status"] for _, rows in audit.audit(data).values() for r in rows}
    assert statuses <= {"CODE COMPLETE", "TESTING"}
