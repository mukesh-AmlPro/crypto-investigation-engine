"""S1.14.01: sensitive information check before export. All values are synthetic TEST FIXTURE data."""
import pytest
from fastapi.testclient import TestClient

from app import sensitive_scan as ss
from app.auth import get_current_user
from app.main import app

SEED = "apple river stone cloud maple ocean tiger lemon violet candle orbit sugar"
WIF = "5H" + "a" * 49
HEX = "ab" * 32


def _with_verhoeff(prefix11: str) -> str:
    for d in "0123456789":
        if ss._verhoeff_ok(prefix11 + d):
            return prefix11 + d
    raise AssertionError


AADHAAR = _with_verhoeff("23456789012")


def kinds(text):
    return {f["kind"] for f in ss.scan_text(text)}


@pytest.mark.parametrize("text,kind", [
    (f"Victim pasted {SEED} into the chat", "possible seed phrase (12 or more lowercase words in a row)"),
    (f"key {WIF}", "Bitcoin private key (WIF)"),
    (f"Private key: 0x{HEX}", "hex private key next to the words 'private key'"),
    ("-----BEGIN EC " + "PRIVATE " + "KEY-----", "PEM private key block"),  # split so the repo secret scan stays clean
    ("token sk-" + "A1b2C3d4" * 4, "API key or access token"),
    ("password: hunter2-secret", "password or key written as 'name: value'"),
    ("PAN ABCPE1234F on file", "Indian PAN"),
    (f"Aadhaar {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}", "Aadhaar number"),
    ("card 4111 1111 1111 1111", "payment card number"),
    ("call +91 98765 43210", "Indian phone number"),
    ("mail victim@example.test", "e-mail address"),
])
def test_detects_each_kind(text, kind):
    assert kind in kinds(text)


@pytest.mark.parametrize("text", [
    f"Transaction 0x{HEX} moved 1000 USDT",          # a tx hash is not a key without the words 'private key'
    "Funds went from bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq to 0x742d35Cc6634C0532925a3b844Bc454e4438f44e",
    "Victim sent 1.5 BTC on 2026-01-01 and 25000 INR the next day.",
    "The collector may be an exchange deposit address; request KYC from the exchange.",
    "card 4111 1111 1111 1112",                       # fails the Luhn check
    "Aadhaar " + AADHAAR[:11] + str((int(AADHAAR[11]) + 1) % 10),  # fails the Verhoeff check
    "",
])
def test_ordinary_investigation_text_is_not_flagged(text):
    assert ss.scan_text(text) == []


def test_samples_are_masked_and_never_contain_the_full_value():
    for finding in ss.scan_text(f"{SEED} {WIF} PAN ABCPE1234F"):
        assert "*" in finding["sample"]
    joined = " ".join(f["sample"] for f in ss.scan_text(f"{SEED} {WIF}"))
    assert SEED not in joined and WIF not in joined and "river stone" not in joined


def test_scan_report_covers_analyst_text_only_and_ranks_secrets_first():
    report = {"case": {"title": "Case", "description": f"Seed: {SEED}"},
              "generated_by": "analyst@example.test",  # a system field: not scanned
              "findings": {"fact": [{"by": "a@example.test", "text": "PAN ABCPE1234F"}]},
              "transactions": [{"note": "fine"}], "evidence_references": [{"label": "x", "reference": "y", "description": ""}]}
    check = ss.scan_report(report)
    assert check["finding_count"] == 2 and check["high_severity_count"] == 1
    assert check["findings"][0]["location"] == "Case description" and check["findings"][0]["severity"] == "high"
    assert all("analyst@example.test" not in f["sample"] for f in check["findings"])
    assert "nothing was removed" in check["note"]


INV = {"id": "inv-s", "email": "inv-s@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


@pytest.fixture()
def case_client():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    app.dependency_overrides[get_current_user] = lambda: INV
    client = TestClient(app)
    cid = client.post("/api/v1/cases", json={"title": "TEST FIXTURE case", "description": f"Victim shared {SEED}"}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": "Exchange account PAN ABCPE1234F"})
    yield client, cid


def test_report_export_carries_the_check_and_keeps_content_unchanged(case_client):
    client, cid = case_client
    report = client.get(f"/api/v1/cases/{cid}/report?format=json")
    body = report.json()
    check = body["sensitive_information_check"]
    assert check["finding_count"] == 2 and check["high_severity_count"] == 1
    assert SEED in body["case"]["description"]  # warning only: the analyst decides what to remove
    pdf = client.get(f"/api/v1/cases/{cid}/report")
    assert pdf.headers["X-AMLPro-Sensitive-Findings"] == "2;high=1"
    again = client.get(f"/api/v1/cases/{cid}/report?format=json").json()
    assert again["content_sha256"] == body["content_sha256"]  # the check is not part of the content hash
    from app.db import connect
    with connect() as db:
        details = db.execute("SELECT details_json FROM audit_log WHERE action='report.generated' ORDER BY seq DESC").fetchone()[0]
    assert '"sensitive_high_severity": 1' in details and SEED not in details


def test_hosted_ai_summary_is_refused_when_case_text_holds_a_secret(case_client, monkeypatch):
    from app.intel import llm
    client, cid = case_client
    monkeypatch.setenv("AMLPRO_LLM_PROVIDER", "openai-compatible")
    monkeypatch.setenv("AMLPRO_LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("AMLPRO_LLM_MODEL", "test-model")
    monkeypatch.setenv("AMLPRO_LLM_API_KEY", "test-key-not-real")
    sent = []
    monkeypatch.setattr(llm, "complete", lambda pack, client=None: sent.append(pack) or "x [E1].")
    refused = client.post(f"/api/v1/case-ai/{cid}/summary")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "sensitive_information_in_case"
    assert sent == []
