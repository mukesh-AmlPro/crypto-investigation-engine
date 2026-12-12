"""Tests for inventory coverage and honest unresolved-status reporting."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("third_party_inventory", ROOT / "scripts" / "third_party_inventory.py")
inventory = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(inventory)


def manifest():
    return json.loads((ROOT / "docs" / "third_party_inventory.json").read_text(encoding="utf-8"))


def test_current_inventory_covers_declared_requirements_and_vendored_files():
    errors, warnings, report = inventory.validate(ROOT, manifest())
    assert errors == []
    assert report["python_direct_count"] == 13
    assert report["vendored_asset_count"] == 11
    assert report["python_unpinned_count"] == 13
    assert report["open_review_count"] > 0
    assert any("permissions are not cleared" in warning for warning in warnings)


def test_missing_direct_dependency_fails_inventory_check():
    data = manifest()
    data["python_direct"].pop()
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("missing from inventory" in error for error in errors)


def test_untracked_vendored_file_is_not_silently_ignored():
    data = manifest()
    data["vendored_assets"] = [item for item in data["vendored_assets"] if item["path"] != "frontend/navicons.js"]
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("vendored asset missing from inventory: frontend/navicons.js" == error for error in errors)


def test_malformed_spdx_and_missing_license_evidence_are_errors():
    data = manifest()
    record = next(item for item in data["vendored_assets"] if item["path"] == "frontend/navicons.js")
    record["license_expression"] = "ISC OR made-up-license"
    record["license_file"] = "frontend/vendor-licenses/does-not-exist.txt"
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("malformed or uses an unregistered SPDX" in error for error in errors)
    assert any("license_file missing or unsafe" in error for error in errors)


def test_unresolved_is_reported_without_claiming_licence_clearance():
    errors, warnings, report = inventory.validate(ROOT, manifest())
    assert errors == []
    assert report["open_review_count"] > 0
    assert any("not exactly pinned" in warning for warning in warnings)
    assert any("not fully reviewed" in warning for warning in warnings)
    assert any("External provider terms" in warning for warning in warnings)


def test_reviewed_record_requires_license_identifier_and_evidence():
    data = manifest()
    data["python_direct"][0]["review_status"] = "REVIEWED"
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("REVIEWED requires a valid SPDX expression and evidence_url" in error for error in errors)



def test_non_text_license_header_is_reported_without_crashing():
    data = manifest()
    record = next(item for item in data["vendored_assets"] if item["path"] == "frontend/vendor/qrcode-generator.js")
    record["license_header"] = ["not", "text"]
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("license_header must be nonempty text" in error for error in errors)
