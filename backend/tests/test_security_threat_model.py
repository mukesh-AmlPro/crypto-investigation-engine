"""S1.15.01 regression checks using the isolated case store from conftest."""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app import case_management as cases


@pytest.mark.parametrize("allow_reviewer", [False, True])
def test_tenant_boundary_survives_admin_access(allow_reviewer):
    cases.initialize_case_store()
    actor = {"id": "admin", "role": cases.SUPER_ADMIN, "tenant_id": "alpha"}
    with cases.connect() as db:
        db.execute(
            "INSERT INTO cases(id,title,tenant_id,created_at,updated_at) "
            "VALUES ('known','Private','alpha','2026-12-22','2026-12-22')"
        )
        db.commit()
        assert cases.ensure_case(db, "known", actor, allow_reviewer=allow_reviewer)["title"] == "Private"
        outsider = dict(actor, tenant_id="beta")
        responses = []
        for key in ("known", "absent"):
            with pytest.raises(HTTPException) as denied:
                cases.ensure_case(db, key, outsider, allow_reviewer=allow_reviewer)
            responses.append((denied.value.status_code, denied.value.detail))
        assert responses[0] == responses[1]
        assert responses[0][0] == 404
    with cases.connect() as db:
        assert db.execute(
            "SELECT count(*) FROM audit_log WHERE action='case.access_denied' "
            "AND outcome='denied' AND tenant_id='beta' AND target_id='known'"
        ).fetchone()[0] == 1


@pytest.mark.parametrize("url", ["javascript:void(0)", "https://example.test/?private=1", "https:///missing"])
def test_reject_unsafe_evidence_link(url):
    with pytest.raises(ValidationError) as error:
        cases.EvidenceCreate(evidence_type="report", label="Source", source_url=url)
    assert error.value.errors()[0]["loc"] == ("source_url",)


def test_optional_provenance_is_never_inferred():
    evidence = cases.EvidenceCreate(evidence_type="report", label="Source")
    assert evidence.source == evidence.source_url == ""
    assert evidence.captured_at is evidence.published_at is None
    url = "https://example.test/report"
    assert cases.EvidenceCreate(evidence_type="report", label="Source", source_url=url).source_url == url
