#!/usr/bin/env python3
"""Compact map of the code, made fresh in under a second, so nobody has to read the whole repository.

python scripts/dev/code_index.py risk trace     modules whose name, summary or routes match any word
python scripts/dev/code_index.py --file backend/app/intel/trace.py     its functions, routes, users and tests
Nothing is stored: a saved index would go stale and conflict in every merge.
"""
import argparse
import ast
import re
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
ROUTE = re.compile(r"@\w*router\w*\.(get|post|put|patch|delete)\(\s*[\"']([^\"']*)")


def module_name(path: Path) -> str:
    return ".".join(path.relative_to(ROOT / "backend").with_suffix("").parts).removesuffix(".__init__")


@lru_cache(maxsize=None)
def parsed(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    return text, ast.parse(text)


@lru_cache(maxsize=None)
def imports(path: Path) -> frozenset:
    found = set()
    for node in ast.walk(parsed(path)[1]):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
    return frozenset(n for n in found if n.split(".")[0] in ("app", "scripts"))


def modules():
    return [p for p in sorted(APP.rglob("*.py")) if "__pycache__" not in p.parts]


def summary(path: Path) -> str:
    doc = ast.get_docstring(parsed(path)[1]) or ""
    return doc.strip().split("\n")[0][:150]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("words", nargs="*")
    p.add_argument("--file")
    a = p.parse_args()
    if a.file:
        path = (ROOT / a.file).resolve()
        text, tree = parsed(path)
        name = module_name(path)
        print(name, "|", summary(path))
        print("routes:", ", ".join(f"{m.upper()} {u or '/'}" for m, u in ROUTE.findall(text)) or "none")
        print("functions:", ", ".join(f"{n.name}:{n.lineno}" for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))))
        print("used by:", ", ".join(module_name(m) for m in modules() if name in imports(m)) or "none")
        print("tests:", ", ".join(t.name for t in sorted((ROOT / "backend" / "tests").glob("test_*.py")) if name in imports(t)) or "none import it directly")
        return
    words = [w.lower() for w in a.words]
    for path in modules():
        text, _ = parsed(path)
        line = f"{path.relative_to(ROOT)} | {summary(path)}"
        routes = [u for _, u in ROUTE.findall(text)]
        if not words or any(w in (line + " ".join(routes)).lower() for w in words):
            print(line + (f" | {len(routes)} routes" if routes else ""))
    for path in sorted((ROOT / "frontend").glob("*.js")):
        if path.name.endswith(".bundle.js"):
            continue
        first = next((x.strip("/ \n") for x in path.read_text(encoding="utf-8").split("\n") if x.strip().startswith("//")), "")
        line = f"{path.relative_to(ROOT)} | {first[:150]}"
        if not words or any(w in line.lower() for w in words):
            print(line)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:  # for example piped into head
        sys.stderr.close()
