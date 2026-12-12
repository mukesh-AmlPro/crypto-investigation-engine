"""J10: start, status and stop work on Windows and Linux; stop needs the private token."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from jarvis import core

ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(args, env):
    return subprocess.run([sys.executable, "-m", "jarvis", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)


def test_shutdown_needs_the_token(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
    from jarvis.app import app

    class S:
        should_exit = False
    app.state.server = S()
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    assert c.post("/api/shutdown").status_code == 401 and not app.state.server.should_exit
    assert c.post("/api/shutdown", headers={"X-Jarvis-Token": core.access_token(), "Origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/shutdown", headers={"X-Jarvis-Token": core.access_token()}).status_code == 200
    assert app.state.server.should_exit
    assert c.get("/health").json() == {"service": "amlpro-jarvis"}
    del app.state.server


def test_start_status_stop_end_to_end(tmp_path):
    env = {**os.environ, "JARVIS_HOME": str(tmp_path), "JARVIS_PORT": str(free_port())}
    env.pop("JARVIS_TELEGRAM_BOT_TOKEN", None)
    assert "not running" in run(["status"], env).stdout
    assert "not running" in run(["stop"], env).stdout
    proc = subprocess.Popen([sys.executable, "-m", "jarvis"], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(60):
            if "is running" in run(["status"], env).stdout:
                break
            time.sleep(0.5)
        else:
            raise AssertionError("JARVIS did not start")
        assert "already running" in run([], env).stdout
        assert "stopping" in run(["stop"], env).stdout
        assert proc.wait(timeout=30) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    out = proc.stdout.read()
    assert "#token=" in out and "Keep this link private" in out


def test_windows_scripts_exist_and_stay_local():
    w = ROOT / "jarvis" / "windows"
    for name in ("install.bat", "start.bat", "stop.bat", "voice.bat"):
        text = (w / name).read_text(encoding="utf-8")
        assert "0.0.0.0" not in text and "curl" not in text.lower() and "Invoke-WebRequest" not in text
    assert "-m jarvis --open" in (w / "start.bat").read_text(encoding="utf-8")
    assert "-m jarvis stop" in (w / "stop.bat").read_text(encoding="utf-8")


def test_installer_shortcut_target_is_one_resolved_path():
    # Unbracketed, PowerShell reads  Resolve-Path 'jarvis\windows\'+$n+'.bat'  as three arguments,
    # fails, and the desktop shortcuts are saved with an empty target (found on the owner's PC, 2026-12-12).
    text = (ROOT / "jarvis" / "windows" / "install.bat").read_text(encoding="utf-8")
    assert r"(Resolve-Path ('jarvis\windows\'+$n+'.bat')).Path" in text
    assert "Resolve-Path 'jarvis" not in text
