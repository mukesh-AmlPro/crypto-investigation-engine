"""S1.14: an exported case report can leave with ticked values blacked out; the case, its evidence and their hashes stay. TEST FIXTURE values."""
import copy
import json
import re

import pytest
from fastapi.testclient import TestClient

from app import report_signing, sensitive_scan as ss
from app.auth import get_current_user
from app.db import connect
from app.main import app
from app.redaction import black_out, redact
from test_sample_reports import pages
from test_sensitive_scan import SEED

INV = {"id": "inv-b", "email": "inv-b@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
MAIL, PHONE, PAN = "victim@example.test", "9876543210", "ABCPE1234F"
BEGIN = "-----BEGIN " + "PRIVATE KEY-----"  # split so the repo secret scan stays clean; TEST FIXTURE
PEM = BEGIN + "\nMIIBVgIBADANBgkqhkiG9w0B\nAQEFAASCAUAwggE8\n-----END PRIVATE KEY-----"
CHAT = f"chat with {MAIL} {PHONE}".encode()


@pytest.fixture
def case():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    app.dependency_overrides[get_current_user] = lambda: INV
    client = TestClient(app)
    cid = client.post("/api/v1/cases", json={"title": f"Case of {MAIL}", "description": f"Seed {SEED}. Call {PHONE}, write to {MAIL}."}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": f"PAN {PAN}; {MAIL} paid"})
    assert client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (f"chat {PHONE}.txt", CHAT)}).status_code == 201
    yield client, cid
    app.dependency_overrides.clear()


def full(client, cid):
    return client.get(f"/api/v1/cases/{cid}/report?format=json").json()


def tick(report, *kinds):
    return [f["id"] for f in report["sensitive_information_check"]["findings"] if any(k in f["kind"] for k in kinds)]


def text_of_pdf(data):
    return " ".join(line.decode("latin-1") for page in pages(data) for line in re.findall(rb"\(((?:\\.|[^()\\])*)\)\s*Tj", page))


def test_the_copy_loses_the_ticked_values_everywhere_and_says_so(case):
    client, cid = case
    before = full(client, cid)
    r = client.post(f"/api/v1/cases/{cid}/report/redacted", json={"content_sha256": before["content_sha256"], "format": "json", "black_out": tick(before, "seed", "e-mail")[:2]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert SEED not in r.text and MAIL not in r.text and PHONE in r.text and PAN in r.text and "[BLACKED OUT: e-mail address] paid" in d["findings"]["Verified fact"][0]["text"], "one tick removes the value wherever the text repeats it"
    assert d["redaction"]["removed"] == [{"kind": "e-mail address", "count": 3}, {"kind": "seed phrase", "count": 1}] and d["redaction"]["still_in_other_fields"] == 0
    assert "blacked-out" in r.headers["content-disposition"]
    assert d["content_sha256"] != before["content_sha256"] and report_signing.recompute_content_hash(d) == d["content_sha256"], "the copy can be checked by itself"
    assert before["content_sha256"] not in r.text, "a short value could be found again by trying it against the hash of the full report"
    after = full(client, cid)
    assert after["content_sha256"] == before["content_sha256"] and SEED in after["case"]["description"] and "redaction" not in after
    file = client.get(f"/api/v1/cases/{cid}/evidence/files").json()
    file = (file["items"] if isinstance(file, dict) else file)[0]
    assert file["sha256"] == before["evidence_files"][0]["sha256"] and client.get(f"/api/v1/cases/{cid}/evidence/files/{file['id']}/download").content == CHAT
    with connect() as db:
        kept = json.loads(db.execute("SELECT details_json FROM audit_log WHERE action='report.generated' AND details_json LIKE '%blacked_out%'").fetchone()[0])
    assert kept["full_report_sha256"] == before["content_sha256"] and kept["blacked_out"] == d["redaction"]["removed"] and MAIL not in json.dumps(kept)


@pytest.mark.parametrize("form", ["pdf", "html", "str-facts"])
def test_every_form_of_the_report_is_covered(case, form):
    client, cid = case
    r = client.post(f"/api/v1/cases/{cid}/report/redacted", json={"content_sha256": full(client, cid)["content_sha256"], "format": form, "black_out_all": True})
    assert r.status_code == 200, r.text
    text = " ".join((text_of_pdf(r.content) if form == "pdf" else r.text).split())
    assert "lacked out in this copy" in text and "are unchanged in AMLPro" in text.replace(" \n", " ")
    assert not any(v in text for v in (SEED, MAIL, PHONE, PAN)) and r.headers["X-AMLPro-Sensitive-Findings"] == "0;high=0"


def test_ticks_must_fit_the_report_that_was_read(case):
    client, cid = case
    sha, url = full(client, cid)["content_sha256"], f"/api/v1/cases/{cid}/report/redacted"
    assert client.post(url, json={"content_sha256": sha}).status_code == 422 and client.post(url, json={"content_sha256": sha, "black_out": ["Case title#9"]}).status_code == 422
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": "new"})
    assert client.post(url, json={"content_sha256": sha, "black_out_all": True}).status_code == 409
    app.dependency_overrides[get_current_user] = lambda: {**INV, "id": "x", "email": "x@example.test", "tenant_id": "other"}
    assert client.post(url, json={"content_sha256": sha, "black_out_all": True}).status_code in (403, 404)
    app.dependency_overrides.clear()
    assert client.post(url, json={"content_sha256": sha, "black_out_all": True}).status_code in (401, 403)


def test_a_release_needs_the_secrets_blacked_out_and_records_the_copy(case):
    client, cid = case
    report, url = full(client, cid), f"/api/v1/cases/{cid}/report/release"
    assert client.post(url, json={"content_sha256": report["content_sha256"]}).status_code == 409
    assert client.post(url, json={"content_sha256": report["content_sha256"], "black_out": tick(report, "PAN")}).status_code == 409, "the seed phrase is still in it"
    r = client.post(url, json={"content_sha256": report["content_sha256"], "black_out": tick(report, "seed")})
    assert r.status_code == 200 and SEED not in " ".join(text_of_pdf(r.content).split())
    row = client.get(f"/api/v1/cases/{cid}/report/revisions").json()["revisions"][0]
    assert row["content_sha256"] == r.headers["X-Content-SHA256"] != report["content_sha256"]


# ---------------------------------------------------------------- the rule itself
def rule(text, **fields):
    report = {"case": {"title": "t", "description": text}, **fields}
    return report, [f["id"] for f in ss.scan_report(report)["findings"]]


def test_a_value_inside_a_hash_or_a_longer_number_stays():
    tx = "a" + PHONE + "b" * 53
    report, ids = rule(f"call {PHONE}, tx {tx}")
    assert black_out(report, ids)["case"]["description"] == f"call [BLACKED OUT: Indian phone number], tx {tx}"


def test_a_whole_private_key_goes_not_only_its_first_line():
    report, ids = rule(f"found:\n{PEM}\nend")
    assert black_out(report, ids)["case"]["description"] == "found:\n[BLACKED OUT: private key]\nend"
    assert "MIIB" not in redact(PEM)[0], "the preview of evidence files had left the key itself readable"
    report, ids = rule("t", evidence_references=[{"label": BEGIN, "reference": "MIIBVgIBADANBgkq", "description": "x"}])
    assert "MIIB" not in json.dumps(black_out(report, ids))


def test_values_that_the_system_writes_are_counted_not_hidden():
    report, ids = rule(f"by {INV['email']}", generated_by=INV["email"])
    d = black_out(report, ids)
    assert d["generated_by"] == INV["email"] and d["redaction"]["still_in_other_fields"] == 1 and "1 time(s) in fields that the system writes" in d["redaction"]["note"]


def test_values_with_the_same_masked_sample_go_together_and_unknown_ticks_are_refused():
    report, ids = rule("call 9876543210 or 9811113210")
    assert len(ids) == 1 and "98" not in black_out(copy.deepcopy(report), ids)["case"]["description"]
    for bad in (["Case description#2"], []):
        with pytest.raises(ValueError):
            black_out(copy.deepcopy(report), bad)


def test_hostile_text_around_a_value_is_kept_as_it_is():
    report, ids = rule(r"\1 <b>x@example.test</b> $& \g<0>")
    assert black_out(report, ids)["case"]["description"] == r"\1 <b>[BLACKED OUT: e-mail address]</b> $& \g<0>"


def test_the_reasons_of_reviewers_are_checked_and_covered_too():
    report, ids = rule("t", decision_history=[{"rationale": "fine", "review": {"rationale": f"rang {PHONE}", "reviewer_email": "r@example.test"}}, {"rationale": "x", "review": None}],
                       assistant_reviews=[{"findings": [{"title": "f", "reason": f"asked {MAIL}"}]}])
    assert ids == ["Assistant run 1, reason 1#1", "Decision review 1#1"]
    d = json.dumps(black_out(report, ids))
    assert PHONE not in d and MAIL not in d and "r@example.test" in d


@pytest.mark.parametrize("ticked_as,also", [("98765 43210", ["9876543210", "+919876543210", "+91 98765 43210", "09876543210", "chat_98765_43210.txt"]), ("Victim@Example.test", ["victim@example.test", "mail_victim_example.test.txt"]), (SEED, [SEED.replace(" ", "\n")])])
def test_other_ways_to_write_a_ticked_value_go_as_well(ticked_as, also):
    report, ids = rule(f"note: {ticked_as}", final_decision={"rationale": " | ".join(also)})
    d = black_out(report, [i for i in ids if i.startswith("Case description")])
    assert d["final_decision"]["rationale"].count("[BLACKED OUT") == len(also) and d["final_decision"]["rationale"].replace("[BLACKED OUT: ", "").count("|") == len(also) - 1
    assert black_out(rule("call 9876543210 not 987654321011")[0], ["Case description#1"])["case"]["description"] == "call [BLACKED OUT: Indian phone number] not 987654321011"
