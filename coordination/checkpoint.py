#!/usr/bin/env python3
"""
Persistent checkpoint manager for NVIDIA coordination.

Functions:
- save_checkpoint(task_id, state)   -> writes a JSON snapshot under coordination/checkpoints/<task_id>.json
- load_checkpoint(task_id)         -> returns the last snapshot or None
- list_checkpoints()                -> list all stored snapshots
"""

import json, os, pathlib, datetime, logging

COORD_ROOT = pathlib.Path(os.getenv("USERPROFILE", ".")) / "amlpro-nvidia" / "coordination"
CHECKPOINTS_DIR = COORD_ROOT / "checkpoints"
CHECKPOINTS_DIR.mkdir(parents=True, exist_ok=True)

def _path(task_id: str) -> pathlib.Path:
    return CHECKPOINTS_DIR / f"{task_id}.json"

def save_checkpoint(task_id: str, state: dict) -> None:
    """Persist a checkpoint for *task_id* with the given *state* dict."""
    p = _path(task_id)
    payload = {
        "task_id": task_id,
        "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
        "state": state,
    }
    p.write_text(json.dumps(payload, indent=2))
    logging.info("Checkpoint saved: %s", p)

def load_checkpoint(task_id: str) -> dict | None:
    """Load the most recent checkpoint for *task_id*; returns None if absent."""
    p = _path(task_id)
    if not p.exists():
        return None
    data = json.loads(p.read_text())
    logging.info("Checkpoint loaded: %s", p)
    return data.get("state")

def list_checkpoints() -> list[dict]:
    """Return a list of {task_id, timestamp} dicts for all stored checkpoints."""
    records = []
    for p in CHECKPOINTS_DIR.glob("*.json"):
        try:
            data = json.loads(p.read_text())
            records.append(
                {
                    "task_id": data.get("task_id", p.stem),
                    "timestamp": data.get("timestamp", ""),
                    "file": str(p),
                }
            )
        except Exception as e:
            logging.warning("Unable to read checkpoint %s: %s", p, e)
    return records

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: checkpoint.py <save|load|list> [task_id] [json]")
        sys.exit(2)
    cmd = sys.argv[1]
    if cmd == "save":
        if len(sys.argv) < 4:
            print("Provide task_id and a JSON state string")
            sys.exit(2)
        task_id = sys.argv[2]
        state = json.loads(sys.argv[3])
        save_checkpoint(task_id, state)
    elif cmd == "load":
        state = load_checkpoint(sys.argv[2]) if len(sys.argv) > 2 else None
        if state:
            print(json.dumps(state, indent=2))
        else:
            print("No checkpoint found.")
    elif cmd == "list":
        for rec in list_checkpoints():
            print(f"{rec['task_id']} @ {rec['timestamp']}")
    else:
        print(f"Unknown command '{cmd}'")
