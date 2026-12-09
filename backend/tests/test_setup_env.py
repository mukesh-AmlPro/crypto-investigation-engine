import os
import stat

from app import hardening
from app.setup_env import build_env, generate_password, main, password_problems


def _parse(text):
    return dict(line.split("=", 1) for line in text.splitlines() if line and not line.startswith("#") and "=" in line)


def test_generated_env_passes_production_validation(monkeypatch, tmp_path):
    values = _parse(build_env("admin@example.com", "Admin", generate_password(), "amlpro.example.com"))
    monkeypatch.setenv("ENVIRONMENT", "production")
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("AMLPRO_EVIDENCE_DIR", str(tmp_path / "vault"))
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "db.sqlite3"))
    assert hardening.validate_runtime_config()["errors"] == []
    assert values["AMLPRO_ENCRYPTION_KEY"] != values["AMLPRO_AUDIT_SIGNING_KEY"]


def test_keys_are_unique_per_run():
    a = _parse(build_env("a@example.com", "A", "Password-1234"))
    b = _parse(build_env("a@example.com", "A", "Password-1234"))
    assert a["AMLPRO_ENCRYPTION_KEY"] != b["AMLPRO_ENCRYPTION_KEY"]


def test_generated_password_meets_policy():
    for _ in range(20):
        assert password_problems(generate_password()) == []


def test_cli_writes_env_file_and_refuses_overwrite(tmp_path, capsys):
    out = tmp_path / "amlpro.env"
    assert main(["--output", str(out), "--admin-email", "root@example.com", "--non-interactive"]) == 0
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert "AMLPRO_BOOTSTRAP_ADMIN_EMAIL=root@example.com" in out.read_text()
    assert "Administrator password" in capsys.readouterr().out
    assert main(["--output", str(out), "--admin-email", "root@example.com", "--non-interactive"]) == 1

