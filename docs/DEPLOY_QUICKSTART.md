# Deploy AMLPro in 5 steps

> Want to run it **free** on your own computer instead? See [FREE_HOSTING.md](FREE_HOSTING.md) — one command: `python start_amlpro.py`.

You need a Linux server (VPS) with Docker installed and a domain pointing to it. You do **not** need to understand the individual security settings — the setup tool generates them.

## 1. Get the code on the server

```bash
git clone https://github.com/mukesh-AmlPro/crypto-investigation-engine.git
cd crypto-investigation-engine
```

## 2. Generate the configuration (keys, admin account, safe defaults)

```bash
cd backend
pip install cryptography
python -m app.setup_env --domain amlpro.yourdomain.com
cd ..
```

It asks for the administrator email and password (press Enter to generate a strong one), then writes `amlpro.env` with owner-only permissions.

**Copy the two lines `AMLPRO_ENCRYPTION_KEY=…` and `AMLPRO_AUDIT_SIGNING_KEY=…` to a safe offline place** (password manager or printed and locked away). If the encryption key is lost, stored evidence cannot be decrypted.

## 3. Start AMLPro and the virus scanner

```bash
docker compose --profile scan up -d --build
```

The first start of the ClamAV scanner takes a few minutes; evidence uploads are blocked until it is ready.

## 4. Put HTTPS in front

Point a reverse proxy (Caddy is simplest) at `127.0.0.1:8000`:

```
amlpro.yourdomain.com {
    reverse_proxy 127.0.0.1:8000
}
```

Caddy obtains and renews the TLS certificate automatically.

## 5. First sign-in

1. Open `https://amlpro.yourdomain.com/dashboard/` and sign in with the administrator email and password.
2. The dashboard asks you to set up MFA: install Microsoft Authenticator or Google Authenticator on your phone, add the key shown, enter the 6-digit code.
3. Save the 10 recovery codes offline.
4. Remove the `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD=…` line from `amlpro.env` and run `docker compose --profile scan up -d`.
5. Create Investigator accounts under **User administration**.

Check health any time: `curl https://amlpro.yourdomain.com/ready` should return `"status": "ready"`.

For backups, monitoring and incident procedures see [SECURITY_OPERATIONS.md](SECURITY_OPERATIONS.md). To enable blockchain data providers (RPC endpoints, API keys) see the per-network docs (`BITCOIN_API.md`, `ETHEREUM_API.md`, `TRON_API.md`) and `backend/.env.example`; add those variables to `amlpro.env`.
