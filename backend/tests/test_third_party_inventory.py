"""Tests for inventory coverage and honest unresolved-status reporting."""
from __future__ import annotations

import importlib.util
import json

import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("third_party_inventory", ROOT / "scripts" / "third_party_inventory.py")
inventory = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(inventory)

RUNTIME_SPEC = importlib.util.spec_from_file_location(
    "runtime_dependency_snapshot", ROOT / "scripts" / "runtime_dependency_snapshot.py"
)
runtime_snapshot = importlib.util.module_from_spec(RUNTIME_SPEC)
assert RUNTIME_SPEC.loader is not None
RUNTIME_SPEC.loader.exec_module(runtime_snapshot)


def manifest():
    return json.loads((ROOT / "docs" / "third_party_inventory.json").read_text(encoding="utf-8"))


def test_current_inventory_covers_declared_requirements_and_vendored_files():
    errors, warnings, report = inventory.validate(ROOT, manifest())
    assert errors == []
    assert report["python_direct_count"] == 16
    assert report["vendored_asset_count"] == 12
    assert report["python_unpinned_count"] == 15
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


def _pip_inspect_fixture():
    return {
        "version": "1",
        "pip_version": "25.0",
        "environment": {"python_version": "3.12", "sys_platform": "linux",
                        "future_private_path": "/home/private/secret"},
        "installed": [
            {
                "metadata": {
                    "name": "Alpha_Pkg",
                    "version": "1.2.3",
                    "license_expression": "MIT OR Apache-2.0",
                    "classifier": ["License :: OSI Approved :: MIT License", "Topic :: Utilities"],
                    "requires_dist": [
                        "Beta-Pkg[extra]>=2; python_version >= '3.10'",
                        "SecretPkg @ https://user:password@example.invalid/private.whl",
                    ],
                },
                "metadata_location": "runner/private/site-packages/alpha.dist-info",
                "direct_url": {"url": "https://user:password@example.invalid/private.whl"},
                "requested": True,
            },
            {
                "metadata": {"name": "beta.pkg", "version": "2.0", "requires_dist": []},
                "metadata_location": "C:/runner/private/beta.dist-info",
                "requested": False,
            },
        ],
    }


def test_runtime_snapshot_sanitizes_metadata_and_summarizes_installed_packages():
    snapshot = runtime_snapshot.build_snapshot(_pip_inspect_fixture())
    assert snapshot["package_count"] == 2
    assert [item["normalized_name"] for item in snapshot["packages"]] == ["alpha-pkg", "beta-pkg"]
    alpha = snapshot["packages"][0]
    assert alpha["pip_requested"] is True
    assert alpha["declared_license_expression"] == "MIT OR Apache-2.0"
    assert alpha["license_classifiers"] == ["License :: OSI Approved :: MIT License"]
    assert alpha["declared_dependency_names"] == ["beta-pkg", "secretpkg"]

    rendered = runtime_snapshot.render_summary(snapshot)
    assert rendered.startswith("## AMLPro installed Python environment snapshot")
    assert '"schema": "amlpro-ci-python-environment-snapshot/v1"' in rendered
    assert "not a locked SBOM" in rendered
    for secret in ("user:password", "private.whl", "metadata_location", "site-packages", "C:/runner", "/home/private/secret"):
        assert secret not in rendered


def test_runtime_snapshot_rejects_unknown_schema_duplicate_names_and_bad_flags():
    data = _pip_inspect_fixture()
    data["version"] = "2"
    with pytest.raises(ValueError, match="version 1"):
        runtime_snapshot.build_snapshot(data)

    data = _pip_inspect_fixture()
    data["installed"][1]["metadata"]["name"] = "alpha-pkg"
    with pytest.raises(ValueError, match="duplicate installed distribution"):
        runtime_snapshot.build_snapshot(data)

    data = _pip_inspect_fixture()
    data["installed"][0]["requested"] = "true"
    with pytest.raises(ValueError, match="requested value is invalid"):
        runtime_snapshot.build_snapshot(data)


def test_runtime_snapshot_rejects_unsafe_environment_and_malformed_dependencies():
    data = _pip_inspect_fixture()
    data["environment"]["python_version"] = "bad\nvalue"
    with pytest.raises(ValueError, match="non-text or oversized"):
        runtime_snapshot.build_snapshot(data)

    data = _pip_inspect_fixture()
    data["installed"][0]["metadata"]["requires_dist"] = [42]
    with pytest.raises(ValueError, match="requirement metadata is invalid"):
        runtime_snapshot.build_snapshot(data)


def test_runtime_snapshot_rejects_unbounded_output():
    snapshot = runtime_snapshot.build_snapshot(_pip_inspect_fixture())
    snapshot["packages"] = [{"metadata": "x" * runtime_snapshot._MAX_SUMMARY_BYTES}]
    with pytest.raises(ValueError, match="250 KB"):
        runtime_snapshot.render_summary(snapshot)
