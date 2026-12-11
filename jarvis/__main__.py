"""Start JARVIS on 127.0.0.1 and print the private link to open in your browser."""
import sys

import uvicorn

from jarvis import core


def main() -> int:
    if core.HOST != "127.0.0.1":
        print("JARVIS only listens on 127.0.0.1.", file=sys.stderr)
        return 2
    token = core.access_token()
    print(f"AMLPro JARVIS: open http://127.0.0.1:{core.PORT}/#token={token}")
    print("Keep this link private. Press Ctrl+C to stop.")
    uvicorn.run("jarvis.app:app", host="127.0.0.1", port=core.PORT, log_level="warning", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
