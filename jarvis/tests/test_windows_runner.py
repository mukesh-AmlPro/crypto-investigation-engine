"""Windows lifecycle integration test for the supported JARVIS PowerShell runner."""
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "nt", reason="PowerShell lifecycle is Windows-only")
def test_windows_install_start_authenticated_probe_stop_and_uninstall(tmp_path):
    shell = shutil.which("pwsh") or shutil.which("powershell")
    assert shell, "Windows CI must provide PowerShell"
    root = Path(__file__).resolve().parents[2]
    runner = root / "jarvis" / "windows.ps1"
    runtime = tmp_path / "runtime"
    venv = runtime / "venv"

    def invoke(action, *args, timeout=240):
        result = subprocess.run(
            [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(runner),
             action, "-RuntimeHome", str(runtime), *args],
            cwd=root, capture_output=True, text=True, timeout=timeout, check=False,
        )
        assert result.returncode == 0, (f"{action} failed ({result.returncode}): {result.stdout}" + "\n" + result.stderr)
        return result.stdout

    invoke("install", timeout=240)
    start_output = invoke("start", "-Quiet", timeout=45)
    assert "token=" not in start_output and "access-token" not in start_output
    process_file = runtime / "service.json"
    token_file = runtime / "access-token"
    try:
        record = json.loads(process_file.read_text(encoding="utf-8-sig"))
        token = token_file.read_text(encoding="utf-8").strip()
        assert token and token not in process_file.read_text(encoding="utf-8-sig")
        request = urllib.request.Request("http://127.0.0.1:8765/api/actions",
                                         headers={"X-Jarvis-Token": token})
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 200
        try:
            urllib.request.urlopen("http://127.0.0.1:8765/api/actions", timeout=5)
            pytest.fail("API accepted a request without the local token")
        except urllib.error.HTTPError as exc:
            assert exc.code == 401
        for log in runtime.glob("jarvis-*.log"):
            assert token not in log.read_text(encoding="utf-8", errors="replace")
        assert record["repository_root"] == str(root)
    finally:
        invoke("stop", timeout=30)
    assert not process_file.exists()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            urllib.request.urlopen("http://127.0.0.1:8765/", timeout=1)
        except (OSError, urllib.error.URLError):
            break
        time.sleep(0.2)
    else:
        pytest.fail("JARVIS loopback listener remained open after stop")
    invoke("uninstall", "-RemoveEnvironment", "-Confirm:$false", timeout=30)
    assert not venv.exists()
    shutil.rmtree(runtime, ignore_errors=True)
