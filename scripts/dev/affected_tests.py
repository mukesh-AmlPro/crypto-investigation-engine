#!/usr/bin/env python3
"""Tests that a change can reach, for quick feedback while working. The full suite still runs before every pull request and in CI.

python scripts/dev/affected_tests.py [--base origin/main] [--run]
A backend test counts when it imports a changed module, directly or through one other module; an interface test when it names a changed file.
Changes that reach everything (settings, fixtures, dependencies) ask for the full suite instead of guessing.
"""
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from code_index import ROOT, imports, module_name, modules  # noqa: E402

EVERYTHING = ("backend/requirements", "backend/tests/conftest", "backend/app/db.py", "backend/app/auth.py")
HUBS = {"app.main"}  # nearly every API test imports the app; following imports through it would select the whole suite


def changed(base: str) -> list[str]:
    run = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    return sorted({f for f in run("diff", "--name-only", f"{base}...HEAD") + run("diff", "--name-only", "HEAD") + run("ls-files", "--others", "--exclude-standard") if f})


def reach(names: set[str]) -> set[str]:
    """The changed modules and the modules that use them directly. Following every import would select most of the suite."""
    return names | {module_name(p) for p in modules() if module_name(p) not in HUBS and imports(p) & names}


def select(files: list[str]) -> tuple[list[str], list[str], str | None]:
    everything = next((f for f in files if f.startswith(EVERYTHING)), None)
    names = {module_name(ROOT / f) for f in files if f.startswith("backend/app/") and f.endswith(".py") and (ROOT / f).exists()}
    direct = {f for f in files if f.startswith("backend/tests/test_") and (ROOT / f).exists()}
    reached = reach(names)
    stems = {n.rsplit(".", 1)[-1] for n in names}
    backend = set(direct)
    for test in (ROOT / "backend" / "tests").glob("test_*.py"):
        if imports(test) & (reached - HUBS) or any(s in test.stem for s in stems if len(s) > 4):
            backend.add(str(test.relative_to(ROOT)))
    front = [Path(f).name for f in files if f.startswith("frontend/")]
    node = {f for f in files if f.startswith("scripts/tests/") and f.endswith(".cjs") and (ROOT / f).exists()}
    for test in (ROOT / "scripts" / "tests").glob("*.cjs"):
        text = test.read_text(encoding="utf-8")
        if any(name in text for name in front):
            node.add(str(test.relative_to(ROOT)))
    return sorted(backend), sorted(node), everything


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="origin/main")
    p.add_argument("--run", action="store_true")
    a = p.parse_args()
    backend, node, everything = select(changed(a.base))
    if everything:
        print(f"{everything} reaches everything: run scripts/dev/check_all.sh")
        return 2
    print(f"{len(backend)} backend and {len(node)} interface test files")
    if not a.run:
        print("\n".join(backend + node))
        return 0
    code = 0
    if backend:
        code |= subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *(b.removeprefix("backend/") for b in backend)], cwd=ROOT / "backend").returncode
    if node:
        code |= subprocess.run(["node", "--test", *node], cwd=ROOT, stdout=subprocess.DEVNULL).returncode
    print("passed" if not code else "FAILED")
    return code


if __name__ == "__main__":
    sys.exit(main())
