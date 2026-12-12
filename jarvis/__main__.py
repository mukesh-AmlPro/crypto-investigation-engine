"""Start, stop or check JARVIS on 127.0.0.1.

    python -m jarvis            start and print the private link
    python -m jarvis --open     start and open the link in the default browser
    python -m jarvis stop       stop a running JARVIS (uses the private token; nothing else is touched)
    python -m jarvis status     say whether JARVIS is running
    python -m jarvis report     write today's report now and print where it is
    python -m jarvis setkey     store an AI key on this PC so JARVIS can answer any question (typed, not shown)
"""
import sys
import threading
import time
import webbrowser

import httpx
import uvicorn

from jarvis import core


def _url(path: str) -> str:
    return f"http://127.0.0.1:{core.PORT}{path}"


def running() -> bool:
    try:
        r = httpx.get(_url("/health"), timeout=2)
        return r.status_code == 200 and r.json().get("service") == "amlpro-jarvis"
    except (httpx.HTTPError, ValueError):
        return False


def stop() -> int:
    if not running():
        print("JARVIS is not running.")
        return 0
    try:
        r = httpx.post(_url("/api/shutdown"), headers={"X-Jarvis-Token": core.access_token()}, timeout=5)
    except httpx.HTTPError:
        print("Could not reach JARVIS.", file=sys.stderr)
        return 1
    if r.status_code != 200:
        print("JARVIS refused to stop (token mismatch?).", file=sys.stderr)
        return 1
    print("JARVIS is stopping.")
    return 0


def start(open_browser: bool) -> int:
    if core.HOST != "127.0.0.1":
        print("JARVIS only listens on 127.0.0.1.", file=sys.stderr)
        return 2
    if running():
        print("JARVIS is already running.")
        if open_browser:
            webbrowser.open(_url(f"/#token={core.access_token()}"))
        return 0
    token = core.access_token()
    link = _url(f"/#token={token}")
    print(f"AMLPro JARVIS: open {link}")
    print("Keep this link private. Press Ctrl+C (or run: python -m jarvis stop) to stop.")
    from jarvis.app import app
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=core.PORT, log_level="warning", access_log=False))
    app.state.server = server
    if open_browser:
        def _open():
            for _ in range(40):
                if running():
                    webbrowser.open(link)
                    return
                time.sleep(0.25)
        threading.Thread(target=_open, daemon=True).start()
    server.run()
    return 0


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "stop" in args:
        return stop()
    if "report" in args:
        from jarvis import reports
        print(f"Report written: {reports.write(core.full_status())}")
        return 0
    if "status" in args:
        print("JARVIS is running." if running() else "JARVIS is not running.")
        return 0
    if "setkey" in args:
        import getpass
        from jarvis import brain
        print("Free key: https://aistudio.google.com/apikey  (Create API key, then copy it).")
        key = getpass.getpass("Paste the key here (it will not be shown) and press Enter: ").strip()
        if not key:
            print("No key entered; nothing changed.")
            return 1
        brain.save_key(key)
        print("Saved on this PC only. Restart JARVIS (JARVIS stop, then JARVIS start) and ask it anything.")
        return 0
    return start("--open" in args)


if __name__ == "__main__":
    sys.exit(main())
