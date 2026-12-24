#!/usr/bin/env python3
"""Merge the tracker entry by entry. Two branches that change different entries never conflict, although git sees the counted totals clash.

git merge origin/main; python scripts/dev/merge_tracker.py     after a merge that stopped on tracker files only
Takes both sides' changes; evidence added on both sides is kept from both. When both changed another field of one entry, it stops and names it;
run it again with --prefer ours or --prefer theirs after reading that entry. Then it rebuilds the pages.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRACKER = "docs/roadmap/roadmap.json"
BUILT = {"ROADMAP.md", "docs/AMLPRO_MASTER_PROGRESS.md", "docs/roadmap/UI_FEATURE_MATRIX.md", "docs/roadmap/ui_feature_matrix.json"}


PREFER = None  # chosen on the command line for fields that both sides changed


def merge(base, ours, theirs, path="", clashes=None):
    """Three-way merge of JSON. Lists of entries are matched by id, so order and additions of both sides survive."""
    clashes = [] if clashes is None else clashes
    if ours == theirs or theirs == base:
        return ours, clashes
    if ours == base:
        return theirs, clashes
    if path == "/updated":  # the date of the last change
        return max(ours, theirs), clashes
    if all(isinstance(x, dict) for x in (ours, theirs)):
        base = base if isinstance(base, dict) else {}
        out = {}
        for key in [*theirs, *(k for k in ours if k not in theirs)]:
            if key not in ours or key not in theirs:
                kept = ours.get(key, theirs.get(key))
                if key in base and kept == base[key]:
                    continue  # removed on one side, untouched on the other
                out[key] = kept
            else:
                out[key] = merge(base.get(key), ours[key], theirs[key], f"{path}/{ours.get('id', key) if key == 'subtasks' else key}", clashes)[0]
        return out, clashes
    ids = lambda rows: isinstance(rows, list) and all(isinstance(r, dict) and "id" in r for r in rows)
    if ids(ours) and ids(theirs):
        b = {r["id"]: r for r in base} if ids(base) else {}
        o, t = {r["id"]: r for r in ours}, {r["id"]: r for r in theirs}
        merged = [merge(b.get(i), o[i], t[i], f"{path}/{i}", clashes)[0] if i in o and i in t else o.get(i) or t[i]
                  for i in [*t, *(i for i in o if i not in t)]
                  if (i in o and i in t) or (o.get(i) or t.get(i)) != b.get(i)]
        return merged, clashes
    if path.endswith("/evidence") and all(isinstance(x, str) for x in (base, ours, theirs)) and ours.startswith(base) and theirs.startswith(base):
        return (theirs.rstrip() + " " + ours[len(base):].strip()).strip(), clashes  # both added to it: keep both additions
    clashes.append(path)
    return PREFER(ours, theirs) if PREFER else ours, clashes


def main():
    global PREFER
    if sys.argv[1:2] == ["--prefer"] and sys.argv[2:] in (["ours"], ["theirs"]):
        PREFER = (lambda ours, theirs: ours) if sys.argv[2] == "ours" else (lambda ours, theirs: theirs)
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    stopped = set(filter(None, git("diff", "--name-only", "--diff-filter=U").split("\n")))
    other = stopped - BUILT - {TRACKER}
    if other:
        sys.exit("Resolve these by hand first: " + ", ".join(sorted(other)))
    base_ref = git("merge-base", "HEAD", "MERGE_HEAD").strip()
    raw = {name: git("show", f"{ref}:{TRACKER}") for name, ref in (("base", base_ref), ("ours", "HEAD"), ("theirs", "MERGE_HEAD"))}
    base, ours, theirs = (json.loads(raw[n]) for n in ("base", "ours", "theirs"))
    result, clashes = merge(base, ours, theirs)
    counted = [c for c in clashes if "/summary" in c or "counts" in c or "_pct" in c or "generated" in c]
    real = [c for c in clashes if c not in counted]
    if real and not PREFER:
        sys.exit("Both sides changed: " + "; ".join(real))
    (ROOT / TRACKER).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    for name in BUILT & stopped:
        git("checkout", "--theirs", name)
    for args in ([], ["--check"]):
        subprocess.run([sys.executable, "scripts/roadmap.py", *args], cwd=ROOT, check=True)
    git("add", TRACKER, *sorted(BUILT))
    print("Tracker merged and rebuilt.")


if __name__ == "__main__":
    main()
