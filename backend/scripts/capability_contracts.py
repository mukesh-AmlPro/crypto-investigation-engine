"""Generate the machine-readable offline adapter contract CI artifact."""
import argparse
import json
from pathlib import Path

from app.chains.capability_contracts import (
    DEFAULT_DISABLED_NETWORKS,
    build_matrix,
    inspect_adapter,
)

# Re-export the pure checker for existing script/test imports.
__all__ = ["DEFAULT_DISABLED_NETWORKS", "build_matrix", "inspect_adapter"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    matrix = build_matrix()
    args.output.write_text(json.dumps(matrix, indent=2) + "\n", encoding="utf-8")
    print(
        f"ADAPTER CONTRACT MATRIX {matrix['status']}: "
        f"{matrix['registered_network_count']} registered networks; "
        f"{len(matrix['failed_networks'])} failed"
    )
    # PARTIAL means some declarations have no structural method mapping;\n    # only a mapped contract or registry-integrity failure makes the check fail.\n    return 1 if matrix["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
