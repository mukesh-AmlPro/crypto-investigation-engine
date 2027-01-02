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
    # backend/requirements.lock pins every direct requirement; the inventory records the same versions.
    assert report["python_unpinned_count"] == 0
    assert report["python_lock_checked"] is True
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
    assert not any("not exactly pinned" in warning for warning in warnings)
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


def _tmp_repo_with_asset(tmp_path, content: bytes):
    """Copy the real manifest inputs into a temporary repository and swap the qrcode file's bytes."""
    import shutil

    for relative in ("backend/requirements.txt", "backend/requirements.lock"):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / relative, tmp_path / relative)
    data = manifest()
    for record in data["vendored_assets"]:
        for key in ("path", "license_file"):
            relative = record.get(key)
            if relative:
                (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / relative, tmp_path / relative)
    target = tmp_path / "frontend/vendor/qrcode-generator.js"
    original = target.read_bytes()
    target.write_bytes(content(original) if callable(content) else content)
    return data


def test_every_vendored_asset_pins_the_sha256_of_its_current_bytes():
    import hashlib

    for record in manifest()["vendored_assets"]:
        digest = hashlib.sha256((ROOT / record["path"]).read_bytes()).hexdigest()
        assert record["sha256"] == digest, record["path"]


def test_edited_vendored_file_fails_until_its_entry_is_recorded_again(tmp_path):
    # One appended byte is enough: the recorded version and licence no longer describe the file.
    data = _tmp_repo_with_asset(tmp_path, lambda original: original + b"\n")
    errors, _, _ = inventory.validate(tmp_path, data)
    assert any(
        "frontend/vendor/qrcode-generator.js changed since its inventory entry was recorded" in error
        for error in errors
    )
    assert errors and all("qrcode-generator.js" in error for error in errors)


def test_missing_or_malformed_sha256_is_an_error():
    for bad in (None, "", "ABC", "G" * 64, 123):
        data = manifest()
        record = next(item for item in data["vendored_assets"] if item["path"] == "frontend/navicons.js")
        if bad is None:
            record.pop("sha256")
        else:
            record["sha256"] = bad
        errors, _, _ = inventory.validate(ROOT, data)
        assert any("frontend/navicons.js: sha256 must be the 64-character" in error for error in errors), bad


def test_recorded_vendored_version_needs_evidence_of_where_it_was_read():
    data = manifest()
    record = next(item for item in data["vendored_assets"] if item["path"] == "frontend/hero3d.bundle.js")
    assert record["version_status"] == "RECORDED"
    record["version_evidence"] = "  "
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("hero3d.bundle.js: RECORDED version needs version_evidence" in error for error in errors)


def test_three_bundles_record_the_three_js_revision_they_embed():
    for record in manifest()["vendored_assets"]:
        if record["path"].endswith(".bundle.js"):
            assert record["version"] == "three.js r187"
            assert record["version_marker"] == 'window.__THREE__="187"'
            assert record["version_marker"].encode() in (ROOT / record["path"]).read_bytes()


def test_version_marker_absent_from_file_is_an_error():
    data = manifest()
    record = next(item for item in data["vendored_assets"] if item["path"] == "frontend/hero3d.bundle.js")
    record["version_marker"] = 'window.__THREE__="999"'
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("version_marker 'window.__THREE__=\"999\"' is absent" in error for error in errors)
    record["version_marker"] = ""
    errors, _, _ = inventory.validate(ROOT, data)
    assert any("hero3d.bundle.js: version_marker must be nonempty text" in error for error in errors)


def test_files_without_a_stated_version_stay_unknown():
    # Neither file names its release; the inventory must not guess one.
    records = {item["path"]: item for item in manifest()["vendored_assets"]}
    for path in ("frontend/vendor/qrcode-generator.js", "frontend/navicons.js"):
        assert records[path]["version_status"] == "UNKNOWN"
        assert "version" not in records[path]
    _, warnings, _ = inventory.validate(ROOT, manifest())
    assert sum("Vendored version/revision not recorded" in warning for warning in warnings) == 2


def test_pinned_vendored_files_are_not_line_end_converted():
    # A CRLF checkout (Windows CI) would change the bytes and the pinned digest.
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    for pattern in (
        "frontend/vendor/qrcode-generator.js -text",
        "frontend/*.bundle.js -text",
        "frontend/navicons.js -text",
        "frontend/fonts/* binary",
        "frontend/vendor/tesseract/* -text",
    ):
        assert pattern in attributes, pattern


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


def _lock_root(tmp_path, lock_text):
    """A copy of the inventory inputs with a synthetic lock, so tests never touch the real lock."""
    for rel in ("backend/requirements.txt",):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "backend" / "requirements.lock").write_text(lock_text, encoding="utf-8")
    data = manifest()
    data["vendored_assets"] = []
    return data


def _real_lock():
    return (ROOT / "backend" / "requirements.lock").read_text(encoding="utf-8")


def _errors(root, data):
    errors, _, _ = inventory.validate(root, data)
    return [error for error in errors if "vendored" not in error and "asset" not in error]


def test_every_direct_entry_records_the_version_the_lock_pins():
    pins = inventory.parse_lock(_real_lock())
    for record in manifest()["python_direct"]:
        assert record["version_status"] == "PINNED"
        assert {record["version"]} == pins[inventory.normalize_name(record["name"])]


def test_parse_lock_reads_markers_and_skips_comments():
    pins = inventory.parse_lock(
        "# header\nalpha-pkg==1.0 ; sys_platform == 'win32'\n    # via beta\n"
        "Alpha_Pkg==1.1 ; sys_platform != 'win32'\nbeta[extra]==2.0\n"
    )
    assert pins == {"alpha-pkg": {"1.0", "1.1"}, "beta": {"2.0"}}
    with pytest.raises(ValueError, match="exact name==version"):
        inventory.parse_lock("gamma>=1.0\n")
    with pytest.raises(ValueError, match="no pins"):
        inventory.parse_lock("# only comments\n")


def test_inventory_version_that_differs_from_the_lock_fails(tmp_path):
    data = _lock_root(tmp_path, _real_lock().replace("fastapi==0.168.4", "fastapi==0.169.0"))
    errors = _errors(tmp_path, data)
    assert "Python dependency fastapi: inventory records PINNED '0.168.4' but the lock pins 0.169.0" in errors


def test_stale_not_pinned_entry_fails_when_the_lock_pins_it(tmp_path):
    data = _lock_root(tmp_path, _real_lock())
    record = next(item for item in data["python_direct"] if item["name"] == "httpx")
    record["version_status"] = "NOT_PINNED"
    record.pop("version")
    errors = _errors(tmp_path, data)
    assert any(error.startswith("Python dependency httpx: inventory records NOT_PINNED None") for error in errors)


def test_direct_requirement_missing_from_the_lock_fails(tmp_path):
    lock = "\n".join(line for line in _real_lock().splitlines() if not line.startswith("openpyxl=="))
    data = _lock_root(tmp_path, lock + "\n")
    assert "Python dependency openpyxl is not pinned in the lock file" in _errors(tmp_path, data)


def test_unreadable_lock_path_is_an_error(tmp_path):
    data = _lock_root(tmp_path, _real_lock())
    data["python_lock_file"] = "../outside.lock"
    assert "python_lock_file must refer to a tracked repository file" in _errors(tmp_path, data)


def _sbom(overrides=None):
    components = []
    for record in manifest()["python_direct"]:
        expression = record["license_expression"]
        licences = [{"expression": expression}] if expression else [{"license": {"name": "BSD (variant not stated)"}}]
        components.append({"name": record["name"], "version": record["version"], "licenses": licences})
    for name, change in (overrides or {}).items():
        component = next(item for item in components if item["name"] == name)
        if change is None:
            components.remove(component)
        else:
            component.update(change)
    return {"bomFormat": "CycloneDX", "components": components}


def test_sbom_with_matching_versions_and_licences_passes():
    assert inventory.compare_with_sbom(manifest(), _sbom()) == []


def test_sbom_version_or_licence_drift_fails():
    errors = inventory.compare_with_sbom(manifest(), _sbom({
        "pydantic": {"version": "9.9.9"},
        "uvicorn": {"licenses": [{"expression": "GPL-3.0-only"}]},
        "reportlab": {"licenses": [{"expression": "BSD-3-Clause"}]},
        "pytest": None,
    }))
    assert "SBOM: pydantic installed 9.9.9 but the inventory records 2.14.4" in errors
    assert "SBOM: uvicorn declares licence GPL-3.0-only but the inventory records BSD-3-Clause" in errors
    assert "SBOM: reportlab declares licence BSD-3-Clause; record it in the inventory" in errors
    assert "SBOM: direct dependency pytest is not in the SBOM" in errors
    assert inventory.compare_with_sbom(manifest(), {"components": "x"}) == ["SBOM has no components list"]


def test_security_workflow_compares_the_inventory_with_the_built_sbom():
    workflow = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    build = workflow.index("scripts/runtime_sbom.py")
    compare = workflow.index("third_party_inventory.py --check \\\n            --sbom")
    assert build < compare
