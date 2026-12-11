"""S2.5: docs/NETWORK_STATUS.md is generated from the code and must stay in sync with it."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_network_status_is_up_to_date():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "network_status.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_network_listed_and_disabled_ones_explained():
    from app.chains import registry
    text = (ROOT / "docs" / "NETWORK_STATUS.md").read_text(encoding="utf-8")
    for n in registry.ALL_NETWORKS:
        assert registry.get_adapter(n, include_disabled=True).name in text
    for n in registry.DEFAULT_DISABLED.split(","):
        assert n in registry.DISABLED_REASONS
