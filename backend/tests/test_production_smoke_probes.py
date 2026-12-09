"""The production smoke's signed-out probes must be GET routes that require a session (answer 401), so a pass proves
authentication is enforced rather than a 405 from a POST-only route."""
import importlib.util
from pathlib import Path

from app.main import app
from tests.test_security_perimeter import PUBLIC_OPERATIONS

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "production_smoke.py"


def load():
    spec = importlib.util.spec_from_file_location("production_smoke", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_signed_out_probes_are_get_routes_that_require_a_session():
    # Anonymous 401 for every non-public operation is enforced by test_security_perimeter; here the probes must be
    # GET routes outside that public allowlist.
    probes = load().SIGNED_OUT_PROBES
    paths = app.openapi()["paths"]
    assert probes
    for probe in probes:
        templates = [p for p in paths if "get" in paths[p] and
                     len(p.split("/")) == len(probe.split("/")) and
                     all(a == b or a.startswith("{") for a, b in zip(p.split("/"), probe.split("/")))]
        assert templates, f"{probe} is not a GET API route"
        assert all(f"GET {t}" not in PUBLIC_OPERATIONS for t in templates), f"{probe} is a public route"
    assert "405" not in SCRIPT.read_text().split("SIGNED_OUT_PROBES")[0]
