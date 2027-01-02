"""Launch item L9: guards that stay true for every release.

- Payment collection is disabled: no payment provider code, billing reported off.
- Screening covers blockchain addresses and transactions only: no person, PEP, adverse-media or identity screening.
- Read-only: no signing or transfer endpoints.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
FRONTEND = ROOT / "frontend"


def _sources():
    for base, pattern in ((APP, "*.py"), (FRONTEND, "*.js"), (FRONTEND, "*.html")):
        for p in base.rglob(pattern):
            if p.name.endswith(".bundle.js") or "vendor" in p.parts:
                continue
            yield p, p.read_text(encoding="utf-8", errors="ignore")


def _api_paths() -> dict:
    from app.main import app
    return app.openapi()["paths"]


def test_no_payment_provider_and_billing_disabled():
    providers = re.compile(r"\b(stripe|razorpay|paypal|braintree|paddle|checkout\.session|lemonsqueezy)\b", re.I)
    hits = [p.name for p, text in _sources() if providers.search(text)]
    assert not hits, f"payment provider code found in {hits}"
    from app import entitlements
    assert "billing_enabled\":False" in (APP / "entitlements.py").read_text(encoding="utf-8").replace(" ", "")
    assert hasattr(entitlements, "router")


def test_screening_routes_are_blockchain_only():
    paths = [p for p in _api_paths() if "screen" in p]
    # Every screening route takes blockchain addresses or transactions. A new one must be reviewed and added here.
    assert sorted(paths) == sorted(["/api/v1/intel/sanctions/screen/{network}/{address}", "/api/v1/workspace/watchlist/rescreen",
                                    "/api/v1/intel/screen", "/api/v1/intel/screen/transaction",
                                    # Reviewed 2026-12-13: disposition records are keyed only by registered
                                    # network + address/transaction/monitor alert subject; they do not screen people.
                                    "/api/v1/intel/screen/dispositions",
                                    # S7.21.13, 2026-12-18: read-only lists of the caller's own saved blockchain address
                                    # screenings, keyed by network + address; no person field is stored or accepted.
                                    "/api/v1/intel/screen/queue", "/api/v1/intel/screen/results",
                                    # S7.21.02, 2026-12-18: read-only list of the caller's own saved transaction
                                    # screenings, keyed by network + transaction hash; no person field is stored.
                                    "/api/v1/intel/screen/transaction/history",
                                    # Reviewed 2026-12-18 (S7.21.12): returns only validated blockchain addresses found in
                                    # an uploaded document; names and other text are neither returned nor stored.
                                    "/api/v1/intel/screen/document",
                                    # Reviewed 2026-12-18 (S7.21.06): copies the caller's own saved blockchain address or
                                    # transaction screening into a case they may edit; it screens nothing and takes no
                                    # person field (kind, screening_id and case_id only).
                                    "/api/v1/intel/screen/case-evidence",
                                    # Reviewed 2026-12-18 (S7.21.03/S7.21.04): deposit takes network + transaction hash +
                                    # deposit address, withdrawal takes network + destination address (extra fields are
                                    # refused); the history lists the caller's own saved records. No person field.
                                    "/api/v1/intel/screen/deposit", "/api/v1/intel/screen/withdrawal",
                                    "/api/v1/intel/screen/transfer/history",
                                    # Reviewed 2026-12-19 (S7.21.07): downloads the caller's own saved blockchain address,
                                    # transaction, deposit or withdrawal screening as a report; it screens nothing and
                                    # takes no person field (kind, screening_id and format only).
                                    "/api/v1/intel/screen/report/{kind}/{screening_id}",
                                    # Reviewed 2027-01-03 (S7.21.16): collects a trace, related addresses and company records for
                                    # the caller's own saved blockchain screening; it takes its kind and id only and no person field.
                                    "/api/v1/intel/screen/advanced/{kind}/{screening_id}",
                                    # Reviewed 2026-12-19 (S7.21.08/.09): records the caller's decision on their own saved
                                    # blockchain screening and a colleague's approval; it screens nothing. The only email
                                    # taken is an approver who must be an active user of the caller's own organisation.
                                    "/api/v1/intel/screen/decisions",
                                    "/api/v1/intel/screen/decisions/{decision_id}/approval",
                                    # Reviewed 2026-12-11: screens a customer's saved blockchain addresses via /intel/screen;
                                    # a customer record holds no identity data and no person is screened.
                                    "/api/v1/customers/{customer_id}/screen"])
    from typing import get_args
    from app.intel.screening import ScreeningDispositionIn
    assert set(get_args(ScreeningDispositionIn.model_fields["subject_type"].annotation)) == {
        "address", "transaction", "alert"
    }
    assert {"network", "subject_type", "subject_id", "decision", "rationale", "case_id"} <= set(
        ScreeningDispositionIn.model_fields)
    assert not {"name", "email", "date_of_birth", "passport", "national_id"} & set(
        ScreeningDispositionIn.model_fields)
    person = re.compile(r"\b(pep|politically exposed|adverse[- ]media|date of birth|passport|national id|kyc)\b", re.I)
    for p in (APP / "intel" / "screening.py", FRONTEND / "index.html"):
        text = p.read_text(encoding="utf-8")
        bad = [m.group(0) for m in person.finditer(text)]
        assert not bad, f"{p.name} mentions person screening: {bad}"


def test_no_signing_or_transfer_endpoints():
    forbidden = re.compile(r"(^|/)(sign|send|broadcast|withdraw|transfer|swap|approve)(/|$)|private[-_]?key|seed[-_]?phrase|mnemonic", re.I)
    write_routes = [(path, m) for path, methods in _api_paths().items() for m in methods
                    if m in ("post", "put", "patch") and forbidden.search(path.split("/api/v1/")[-1])
                    and not path.startswith(("/api/v1/auth/", "/api/auth/"))]
    assert not write_routes, write_routes

