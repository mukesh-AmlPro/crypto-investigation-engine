#!/usr/bin/env python3
"""Start AMLPro for free on your own computer with Docker + Cloudflare Tunnel.

    python start_amlpro.py          # first run: asks 2 questions, then starts everything
    python start_amlpro.py url      # show the public link again
    python start_amlpro.py status   # container status and health
    python start_amlpro.py logs     # recent application logs
    python start_amlpro.py backup   # create a verified backup in ./backups
    python start_amlpro.py verify-networks   # test all 23 blockchains against their real sources
    python start_amlpro.py set-key NAME VALUE # save an optional API key (e.g. AMLPRO_BLOCKSCOUT_API_KEY) and restart
    python start_amlpro.py recover-admin    # Super Admin lost MFA/password: reset it on this computer
    python start_amlpro.py stop     # stop AMLPro (data is kept)

Needs only Python 3.10+ and Docker Desktop (or Docker Engine) running. No other
packages. Your data stays in Docker volumes on this computer.
"""
from __future__ import annotations

import getpass
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / "amlpro.env"
QUICK_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def say(message: str = "") -> None:
    print(message, flush=True)


def read_env(path: Path = ENV_FILE) -> dict:
    values = {}
    if path.exists():
        # Tolerate files written by older versions in the Windows ANSI code page.
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def compose_files(env: dict) -> list:
    files = ["-f", "docker-compose.yml"]
    if env.get("CLOUDFLARE_TUNNEL_TOKEN"):
        files += ["-f", "docker-compose.tunnel-named.yml"]
    else:
        files += ["-f", "docker-compose.tunnel.yml"]
    if env.get("AMLPRO_EVIDENCE_SCANNER", "none") == "clamd":
        files += ["--profile", "scan"]
    return files


def compose(args: list, env: dict, capture: bool = False) -> subprocess.CompletedProcess:
    import os
    process_env = dict(os.environ)
    if env.get("CLOUDFLARE_TUNNEL_TOKEN"):
        process_env["CLOUDFLARE_TUNNEL_TOKEN"] = env["CLOUDFLARE_TUNNEL_TOKEN"]
    command = ["docker", "compose", *compose_files(env), *args]
    return subprocess.run(command, cwd=ROOT, env=process_env, text=True,
                          capture_output=capture, check=False)


def find_quick_url(log_text: str) -> str | None:
    matches = QUICK_URL.findall(log_text or "")
    return matches[-1] if matches else None


def check_docker() -> bool:
    try:
        version = subprocess.run(["docker", "compose", "version"], capture_output=True, text=True)
    except FileNotFoundError:
        say("Docker was not found. Install Docker Desktop: https://www.docker.com/products/docker-desktop/")
        return False
    if version.returncode != 0:
        say("`docker compose` is not available. Update Docker Desktop / install the compose plugin.")
        return False
    info = subprocess.run(["docker", "info"], capture_output=True, text=True)
    if info.returncode != 0:
        say("Docker is installed but not running. Start Docker Desktop, wait until it says 'running', then retry.")
        return False
    return True


def first_time_setup() -> bool:
    sys.path.insert(0, str(ROOT / "backend"))
    from app.setup_env import build_env, generate_password, password_problems, write_env

    say("\n=== AMLPro first-time setup ===\n")
    email = ""
    while not EMAIL.match(email):
        email = input("Administrator email (your login): ").strip().lower()
    password = getpass.getpass("Administrator password (press Enter to generate a strong one): ")
    generated = not password
    if generated:
        password = generate_password()
    else:
        while password_problems(password):
            say("Password needs " + ", ".join(password_problems(password)))
            password = getpass.getpass("Administrator password: ")
    say("\nThe virus scanner (ClamAV) checks uploaded evidence files but needs about 2 GB of free RAM.")
    scan = input("Enable the virus scanner? [Y/n]: ").strip().lower() not in ("n", "no")
    content = build_env(email, "AMLPro Administrator", password, domain="", clamav=scan)
    write_env(ENV_FILE, content)
    env = read_env()
    say(f"\nSaved your private settings to {ENV_FILE.name} (keep this file secret, never upload it).")
    if generated:
        say(f"\nYour administrator password (shown once, save it now): {password}")
    say("\nIMPORTANT: copy these two keys to a safe offline place (password manager).")
    say("If the encryption key is lost, stored evidence can never be opened again.")
    say(f"  AMLPRO_ENCRYPTION_KEY={env['AMLPRO_ENCRYPTION_KEY']}")
    say(f"  AMLPRO_AUDIT_SIGNING_KEY={env['AMLPRO_AUDIT_SIGNING_KEY']}")
    input("\nPress Enter once you have saved them...")
    return True


def wait_until_ready(timeout_seconds: int = 300) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=5) as response:
                if json.loads(response.read().decode()).get("status") == "ready":
                    return True
        except Exception:
            pass
        time.sleep(3)
    return False


def public_url(env: dict, wait_seconds: int = 60) -> str | None:
    if env.get("CLOUDFLARE_TUNNEL_TOKEN"):
        return "your Cloudflare hostname (configured in the Cloudflare dashboard)"
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        logs = compose(["logs", "--no-color", "cloudflared"], env, capture=True)
        url = find_quick_url((logs.stdout or "") + (logs.stderr or ""))
        if url:
            return url
        time.sleep(3)
    return None


def start() -> int:
    if not check_docker():
        return 1
    if not ENV_FILE.exists() and not first_time_setup():
        return 1
    env = read_env()
    say("\nBuilding and starting AMLPro (the first run downloads images and can take 5-10 minutes)...")
    if compose(["up", "-d", "--build"], env).returncode != 0:
        say("Docker could not start AMLPro. Run `python start_amlpro.py logs` and share the output.")
        return 1
    say("Waiting for AMLPro to become ready...")
    if not wait_until_ready():
        say("AMLPro did not become ready in time. Check: python start_amlpro.py logs")
        return 1
    url = public_url(env)
    say("\n[OK] AMLPro is running.")
    say("   On this computer:   http://localhost:8000/dashboard/")
    if url and url.startswith("https://"):
        say(f"   Public HTTPS link:  {url}/dashboard/")
        say("   (Free quick-tunnel link: it changes if the computer or tunnel restarts.")
        say("    Run `python start_amlpro.py url` to see the current link.)")
    elif url:
        say(f"   Public link:        {url}")
    else:
        say("   Public link not available yet. Run `python start_amlpro.py url` in a minute.")
    if env.get("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD"):
        say("\nNext: sign in, set up MFA with an authenticator app, then run")
        say("      python start_amlpro.py finish-setup   (removes the bootstrap password)")
    if env.get("AMLPRO_EVIDENCE_SCANNER") == "clamd":
        say("\nThe virus scanner needs a few minutes to load on first start; evidence uploads wait until then.")
    return 0


def finish_setup() -> int:
    text = ENV_FILE.read_text(encoding="utf-8", errors="replace")
    cleaned = "\n".join(line for line in text.splitlines()
                        if not line.startswith("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD=")) + "\n"
    ENV_FILE.write_text(cleaned, encoding="utf-8", newline="\n")
    env = read_env()
    compose(["up", "-d"], env)
    say("Bootstrap password removed and AMLPro restarted.")
    return 0


def main(argv: list) -> int:
    command = argv[1] if len(argv) > 1 else "start"
    if command == "start":
        return start()
    if not ENV_FILE.exists():
        say("AMLPro is not set up yet. Run: python start_amlpro.py")
        return 1
    env = read_env()
    if command == "url":
        url = public_url(env, wait_seconds=10)
        say(f"{url}/dashboard/" if url and url.startswith("https://") else (url or "No tunnel link found. Is AMLPro running?"))
        return 0
    if command == "status":
        compose(["ps"], env)
        say("Ready" if wait_until_ready(5) else "Not ready")
        return 0
    if command == "logs":
        return compose(["logs", "--tail", "200", "--no-color"], env).returncode
    if command == "stop":
        return compose(["down"], env).returncode
    if command == "backup":
        (ROOT / "backups").mkdir(exist_ok=True)
        result = compose(["exec", "-T", "amlpro", "python", "-m", "app.backup", "create",
                          "--output", "/var/lib/amlpro/backups"], env)
        if result.returncode == 0:
            compose(["cp", "amlpro:/var/lib/amlpro/backups", str(ROOT / "backups")], env)
            say("Backup copied to ./backups (encryption keys are NOT included; keep them separately).")
        return result.returncode
    if command == "verify-networks":
        say("Checking every network against its real public data source (takes about a minute)...")
        return compose(["exec", "-T", "amlpro", "python", "-m", "app.chains.health"], env).returncode
    if command == "set-key":
        allowed = {"AMLPRO_BLOCKSCOUT_API_KEY", "AMLPRO_ETHERSCAN_API_KEY", "AMLPRO_SUBSCAN_API_KEY", "AMLPRO_BLOCKCHAIR_KEY",
                   "AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL", "TRON_API_KEY", "SOLANA_RPC_URL", "AMLPRO_TONCENTER_API_KEY",
                   "AMLPRO_NEARBLOCKS_API_KEY", "AMLPRO_KOIOS_TOKEN", "AMLPRO_BLOCKCYPHER_TOKEN", "CLOUDFLARE_TUNNEL_TOKEN"}
        if len(argv) == 3 and argv[2] in allowed:
            # Ask for the value so it can be pasted without shell quoting problems.
            argv = argv + [input(f"Paste ONLY the key for {argv[2]} and press Enter: ").strip().strip("<>\"'")]
        if len(argv) > 4 and argv[2] in allowed:
            argv = argv[:3] + [" ".join(argv[3:])]
        if len(argv) == 4 and argv[2] != "AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL" and argv[2] != "SOLANA_RPC_URL":
            # People often paste a whole test URL such as ...?apikey=KEY; keep just the key.
            found = re.search(r"(?:api_?key|token)=([A-Za-z0-9_\-.]+)", argv[3], re.I)
            if found:
                argv[3] = found.group(1)
                say(f"Found the key inside the pasted text; using only the key part.")
        if len(argv) == 4 and argv[2] in allowed and not re.fullmatch(r"[A-Za-z0-9_\-.:/=+]{4,300}", argv[3]):
            say("That value has spaces or other characters a key cannot contain. Paste ONLY the key itself "
                "(for Blockscout it starts with proapi_), nothing else.")
            return 1
        if len(argv) != 4 or argv[2] not in allowed or not re.fullmatch(r"[A-Za-z0-9_\-.:/=+]{4,300}", argv[3]) \
                or argv[3].lower().startswith(("abc123", "paste", "yahan", "your")):
            say("Usage: py start_amlpro.py set-key NAME VALUE\nNAME is one of: " + ", ".join(sorted(allowed)))
            return 1
        name, value = argv[2], argv[3]
        lines = ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        lines = [l for l in lines if not l.startswith(name + "=")] + [f"{name}={value}"]
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        say(f"Saved {name}. Restarting AMLPro...")
        compose(["up", "-d"], read_env())
        say("Done. Run: py start_amlpro.py verify-networks")
        return 0
    if command == "recover-admin":
        say("Super Admin recovery: resets MFA and signs out every session. You will set up MFA again at sign-in.")
        extra = ["--password"] if input("Also choose a new password? (y/N): ").strip().lower() == "y" else []
        return compose(["exec", "amlpro", "python", "-m", "app.recover_super_admin", *extra], env).returncode
    if command == "finish-setup":
        return finish_setup()
    say(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
