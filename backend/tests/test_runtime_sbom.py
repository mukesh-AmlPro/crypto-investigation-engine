"""Runtime SBOM closure and licence gate (S1.15). Synthetic pip inspect reports only."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("runtime_sbom", ROOT / "scripts" / "runtime_sbom.py")
sbom = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(sbom)

ENV = {"python_version": "3.12", "python_full_version": "3.12.8", "sys_platform": "linux",
       "platform_system": "Linux", "os_name": "posix", "implementation_name": "cpython",
       "platform_machine": "x86_64", "platform_python_implementation": "CPython",
       "implementation_version": "3.12.8", "platform_release": "", "platform_version": ""}
TS = "2026-12-25T00:00:00+00:00"


def pkg(name, version="1.0", requires=(), expression=None, licence=None, classifiers=()):
    meta = {"name": name, "version": version, "requires_dist": list(requires), "classifier": list(classifiers)}
    if expression:
        meta["license_expression"] = expression
    if licence:
        meta["license"] = licence
    return {"metadata": meta}


def report(*packages):
    return {"version": "1", "pip_version": "26.0", "environment": ENV, "installed": list(packages)}


def names(result):
    return [c["name"] for c in result["bom"]["components"]]


def test_closure_follows_markers_and_extras_and_skips_runner_tooling():
    rep = report(
        pkg("web-server", requires=['fast-loop; extra == "standard"', 'old-backport; python_version < "3.8"',
                                    "core-lib>=1"], expression="BSD-3-Clause"),
        pkg("fast-loop", expression="MIT"),
        pkg("core-lib", expression="Apache-2.0"),
        pkg("old-backport", expression="MIT"),
        pkg("runner-only-tool", expression="MIT"),
    )
    with_extra = sbom.build(rep, sbom.parse_requirements("web-server[standard]\n"), TS)
    assert names(with_extra) == ["core-lib", "fast-loop", "web-server"]
    without_extra = sbom.build(rep, sbom.parse_requirements("web-server  # comment\n"), TS)
    assert names(without_extra) == ["core-lib", "web-server"]
    deps = {d["ref"]: d["dependsOn"] for d in with_extra["bom"]["dependencies"]}
    assert deps["amlpro-backend"] == ["pkg:pypi/web-server@1.0"]
    assert deps["pkg:pypi/web-server@1.0"] == ["pkg:pypi/core-lib@1.0", "pkg:pypi/fast-loop@1.0"]
    direct = {c["name"]: c["properties"][2]["value"] for c in with_extra["bom"]["components"]}
    assert direct == {"core-lib": "false", "fast-loop": "false", "web-server": "true"}


def test_strong_copyleft_in_closure_fails_and_is_named():
    rep = report(pkg("app-lib", requires=["gpl-thing"], expression="MIT"),
                 pkg("gpl-thing", version="2.1", expression="GPL-3.0-or-later"))
    result = sbom.build(rep, sbom.parse_requirements("app-lib\n"), TS)
    assert result["policy"]["passed"] is False
    assert result["policy"]["strong_copyleft"] == [
        {"package": "gpl-thing", "version": "2.1", "licence": "GPL-3.0-or-later", "source": "License-Expression"}]


def test_missing_installed_dependency_fails():
    rep = report(pkg("app-lib", requires=["not-installed"], expression="MIT"))
    result = sbom.build(rep, sbom.parse_requirements("app-lib\n"), TS)
    assert result["policy"]["missing"] == ["not-installed"]
    assert result["policy"]["passed"] is False


def test_licence_sources_and_categories():
    assert sbom.classify_expression("Apache-2.0 OR BSD-3-Clause") == "permissive"
    assert sbom.classify_expression("MIT OR GPL-3.0-only") == "permissive"
    assert sbom.classify_expression("MIT AND GPL-2.0-only") == "strong-copyleft"
    assert sbom.classify_expression("GPL-2.0-or-later WITH Classpath-exception-2.0") == "strong-copyleft"
    assert sbom.classify_expression("LicenseRef-custom") == "unknown"
    assert sbom.licence_of({"license": "MPL-2.0"})["category"] == "weak-copyleft"
    bsd = sbom.licence_of({"license": "BSD license (see license.txt)",
                           "classifier": ["License :: OSI Approved :: BSD License"]})
    assert bsd == {"name": "BSD (variant not stated)", "source": "Trove classifier", "category": "permissive"}
    dual = sbom.licence_of({"classifier": ["License :: OSI Approved :: MIT License",
                                           "License :: OSI Approved :: Apache Software License"]})
    assert dual["expression"] == "Apache-2.0 OR MIT"
    free = sbom.licence_of({"license": "Proprietary terms, see website"})
    assert free["category"] == "unknown" and free["source"] == "License field (free text)"
    assert sbom.licence_of({})["name"] == "not declared"


def test_unknown_and_weak_copyleft_are_reported_but_do_not_fail():
    rep = report(pkg("a", requires=["b", "c"], expression="MIT"), pkg("b", licence="MPL-2.0"),
                 pkg("c", licence="Custom licence text"))
    policy = sbom.build(rep, sbom.parse_requirements("a\n"), TS)["policy"]
    assert policy["passed"] is True
    assert [i["package"] for i in policy["weak_copyleft"]] == ["b"]
    assert [i["package"] for i in policy["unknown"]] == ["c"]
    summary = sbom.render_summary(policy)
    assert "Licence gate: **passed**" in summary and "c 1.0: Custom licence text" in summary


def test_cli_writes_valid_cyclonedx_and_exit_codes(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(report(pkg("a", expression="MIT"))), encoding="utf-8")
    reqs = tmp_path / "requirements.txt"
    reqs.write_text("a\n", encoding="utf-8")
    out = tmp_path / "sbom.json"
    summary = tmp_path / "summary.md"
    args = ["--inspect", str(good), "--requirements", str(reqs), "--output", str(out),
            "--summary", str(summary), "--timestamp", TS]
    assert sbom.main(args) == 0
    bom = json.loads(out.read_text(encoding="utf-8"))
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.5"
    assert bom["serialNumber"].startswith("urn:uuid:") and bom["metadata"]["timestamp"] == TS
    first_serial = bom["serialNumber"]
    assert sbom.main(args) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["serialNumber"] == first_serial
    assert "runtime SBOM" in summary.read_text(encoding="utf-8")

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version": "2"}), encoding="utf-8")
    assert sbom.main(["--inspect", str(bad), "--requirements", str(reqs)]) == 2
    reqs.write_text("-e .\n", encoding="utf-8")
    assert sbom.main(["--inspect", str(good), "--requirements", str(reqs)]) == 2
    gpl = tmp_path / "gpl.json"
    gpl.write_text(json.dumps(report(pkg("a", expression="AGPL-3.0-only"))), encoding="utf-8")
    reqs.write_text("a\n", encoding="utf-8")
    assert sbom.main(["--inspect", str(gpl), "--requirements", str(reqs)]) == 1


def test_current_backend_requirements_parse():
    reqs = sbom.parse_requirements((ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8"))
    assert {"fastapi", "cryptography", "webauthn"} <= {sbom.normalize_name(r.name) for r in reqs}
