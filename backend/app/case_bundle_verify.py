#!/usr/bin/env python3
"""Check an unpacked AMLPro offline case bundle against its manifest.json.

Run:  python -I verify.py            (checks the folder this file is in)
      python -I verify.py FOLDER

Standard library only. Reads files, writes nothing, uses no network. It does NOT check who made the bundle:
see README.txt for the signature.
"""
import hashlib
import json
import os
import sys

MANIFEST = "manifest.json"
NOT_HASHED = ("report_id", "generated_at", "content_sha256", "signature")


def safe_path(path):
    """A plain relative path with forward slashes: no "..", no drive letter, not absolute."""
    if not isinstance(path, str) or not path or "\\" in path or ":" in path or "\0" in path:
        return False
    return all(part not in ("", ".", "..") for part in path.split("/"))


def file_hash(path):
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def check(root):
    """Return a list of problems; an empty list means every listed file matches and there is no other file."""
    root = os.path.realpath(root)
    try:
        with open(os.path.join(root, MANIFEST), "rb") as handle:
            manifest = json.loads(handle.read().decode("utf-8"))
        entries = manifest["files"]
        body = {k: v for k, v in manifest.items() if k not in NOT_HASHED}
        recomputed = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        if not isinstance(entries, list):
            raise ValueError("files is not a list")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return ["manifest.json cannot be read: %s" % error]
    problems, listed = [], set()
    if recomputed != manifest.get("content_sha256"):
        problems.append("CHANGED  manifest.json (it no longer matches its own content_sha256)")
    for entry in entries:
        name = entry.get("path") if isinstance(entry, dict) else None
        if not safe_path(name):
            problems.append("UNSAFE   path in manifest, not opened: %r" % (name,))
            continue
        if name in listed:
            problems.append("TWICE    listed more than once: %r" % name)
            continue
        listed.add(name)
        full = os.path.join(root, *name.split("/"))
        if os.path.realpath(full) != full:
            problems.append("UNSAFE   link, not opened: %r" % name)
        elif not os.path.isfile(full):
            problems.append("MISSING  %r" % name)
        else:
            try:
                digest, size = file_hash(full)
            except OSError as error:
                problems.append("UNREAD   %r: %s" % (name, error))
                continue
            if digest != entry.get("sha256") or size != entry.get("size"):
                problems.append("CHANGED  %r" % name)
    for folder, folders, files in os.walk(root):
        links = [d for d in folders if os.path.islink(os.path.join(folder, d))]
        for item in files + links:
            name = os.path.relpath(os.path.join(folder, item), root).replace(os.sep, "/")
            if name != MANIFEST and name not in listed:
                problems.append("EXTRA    %r (not in the manifest)" % name)
    return problems


def main(argv):
    root = argv[1] if len(argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    problems = check(root)
    if problems:
        print("\n".join(problems))
        print("NOT OK: %d problem(s)." % len(problems))
        return 1
    print("OK: every file listed in manifest.json matches, and there are no other files.")
    print("This does not show who made the bundle. See README.txt, \"The signature\".")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
