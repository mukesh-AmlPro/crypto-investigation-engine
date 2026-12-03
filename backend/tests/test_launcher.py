import importlib.util
from pathlib import Path

from app.setup_env import build_env

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("start_amlpro", ROOT / "start_amlpro.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


def test_quick_tunnel_url_is_extracted_from_cloudflared_logs():
    logs = """cloudflared-1  | 2026-12-03T17:40:01Z INF Requesting new quick Tunnel on trycloudflare.com...
cloudflared-1  | 2026-12-03T17:40:03Z INF |  https://brave-lucky-otter-demo.trycloudflare.com  |
cloudflared-1  | 2026-12-03T17:40:04Z INF Registered tunnel connection"""
    assert launcher.find_quick_url(logs) == "https://brave-lucky-otter-demo.trycloudflare.com"
    assert launcher.find_quick_url("no url here") is None


def test_compose_selection(tmp_path):
    env_file = tmp_path / "amlpro.env"
    env_file.write_text(build_env("a@example.com", "A", "Password-12345", clamav=True))
    env = launcher.read_env(env_file)
    files = launcher.compose_files(env)
    assert "docker-compose.tunnel.yml" in files and "scan" in files
    env_file.write_text(build_env("a@example.com", "A", "Password-12345", clamav=False))
    env = launcher.read_env(env_file)
    assert env["AMLPRO_EVIDENCE_SCANNER"] == "none"
    assert "scan" not in launcher.compose_files(env)
    env["CLOUDFLARE_TUNNEL_TOKEN"] = "token"
    assert "docker-compose.tunnel-named.yml" in launcher.compose_files(env)


def test_generated_env_values_are_compose_safe():
    text = build_env("a@example.com", "A", "Abc-123.def@xyz%")
    for line in text.splitlines():
        if line and not line.startswith("#") and "=" in line:
            value = line.split("=", 1)[1]
            assert "$" not in value and " #" not in value and '"' not in value


def test_env_file_is_ascii_and_readable_even_from_legacy_ansi_files(tmp_path, monkeypatch):
    from app.setup_env import write_env
    import locale
    monkeypatch.setattr(locale, "getpreferredencoding", lambda *a, **k: "cp1252")
    out = tmp_path / "amlpro.env"
    write_env(out, build_env("a@example.com", "A", "Password-12345"))
    raw = out.read_bytes()
    raw.decode("ascii")  # pure ASCII, safe for Docker Compose on every OS
    assert b"\r\n" not in raw
    legacy = tmp_path / "legacy.env"
    legacy.write_bytes("# old — comment\nAMLPRO_X=1\n".encode("cp1252"))
    assert launcher.read_env(legacy)["AMLPRO_X"] == "1"
