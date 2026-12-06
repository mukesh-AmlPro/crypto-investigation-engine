"""Scan tracked repository files for high-signal secret patterns (free, no external service).

Usage (from the repository root): python backend/scripts/secret_scan.py
Exits 1 and prints file:line (never the matched value) when a likely secret is found.
High-signal patterns only, to keep false positives rare; it is not a substitute for a full scanner.
"""
import re
import subprocess
import sys

PATTERNS = {
    "private key block": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY(?: BLOCK)?-----"),
    "AWS access key id": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    "Slack token": re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"),
    "Stripe live key": re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{20,}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    "Anthropic/OpenAI key": re.compile(r"\bsk-(?:ant-|proj-)[A-Za-z0-9_\-]{20,}\b"),
    "Railway token assignment": re.compile(r"RAILWAY_(?:API_)?TOKEN\s*[=:]\s*['\"]?[0-9a-f-]{30,}"),
    "AMLPro secret assignment": re.compile(
        r"\bAMLPRO_(?:ENCRYPTION_KEY|AUDIT_SIGNING_KEY|BOOTSTRAP_ADMIN_PASSWORD|SMTP_PASSWORD|[A-Z_]*API_KEY)"
        r"\s*=\s*['\"]?(?!\$|<|\{|(?i:your|change|example|test|dummy|replace|use-|set-|placeholder)|x+\b)[A-Za-z0-9+/_=\-]{16,}"),
}
SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".woff", ".woff2", ".sqlite3", ".xlsx", ".zip")


def main() -> int:
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    findings = []
    for path in files:
        if path.endswith(SKIP_SUFFIXES) or path == "backend/scripts/secret_scan.py":
            continue
        try:
            with open(path, encoding="utf-8", errors="ignore") as handle:
                for number, line in enumerate(handle, 1):
                    for name, pattern in PATTERNS.items():
                        if pattern.search(line):
                            findings.append(f"{path}:{number}: possible {name}")
        except (IsADirectoryError, FileNotFoundError):
            continue
    for finding in findings:
        print(finding)
    print(f"Scanned {len(files)} tracked files; {len(findings)} possible secret(s).")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
