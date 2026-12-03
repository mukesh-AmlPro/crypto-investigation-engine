# Run AMLPro for free (your computer + Cloudflare Tunnel)

**Cost: ₹0.** AMLPro runs in Docker on your own computer, and a free Cloudflare Tunnel gives it a secure `https://` link that works from anywhere. No server, no domain and no open router ports are needed.

## What you need
- Docker Desktop installed and running (Windows, macOS or Linux)
- Python 3.10 or newer (on Windows run it as `py start_amlpro.py`)
- About 3 GB of free RAM (1 GB if you skip the virus scanner)

## Start (one command)

```bash
git clone https://github.com/mukesh-AmlPro/crypto-investigation-engine.git
cd crypto-investigation-engine
python start_amlpro.py
```

On the first run it asks for your administrator email, an optional password (or generates one) and whether to enable the virus scanner. It then generates all security keys, builds AMLPro, starts it, and prints:

```
[OK] AMLPro is running.
   On this computer:   http://localhost:8000/dashboard/
   Public HTTPS link:  https://some-random-words.trycloudflare.com/dashboard/
```

**Save the two keys it shows** (encryption key and audit signing key) in a password manager. Without the encryption key, stored evidence cannot be opened.

Then:
1. Open the link, sign in, and set up MFA with Microsoft/Google Authenticator. Save the recovery codes.
2. Run `python start_amlpro.py finish-setup` to remove the bootstrap password.

## Everyday commands

| Command | What it does |
|---|---|
| `python start_amlpro.py` | Start (or restart) AMLPro |
| `python start_amlpro.py url` | Show the current public link |
| `python start_amlpro.py status` | Is it running and healthy? |
| `python start_amlpro.py logs` | Recent logs (share these when something breaks) |
| `python start_amlpro.py backup` | Verified backup into `./backups` |
| `python start_amlpro.py stop` | Stop AMLPro (data is kept) |

## Limits of the free setup
- AMLPro is online only while your computer is on and Docker is running.
- The free `trycloudflare.com` link is random and **changes every time the tunnel restarts**. Cloudflare provides it for testing without an uptime guarantee, and it handles up to 200 simultaneous requests — fine for an individual investigator or a small team.
- Back up regularly (`backup` command) and keep the backups plus keys somewhere other than this computer.

## Upgrade path: permanent link (still free tunnel)
If you later buy a domain (≈₹900/year) and add it to your Cloudflare account:
1. Cloudflare dashboard → **Zero Trust → Networks → Tunnels → Create a tunnel** (type *Cloudflared*).
2. Add a public hostname, e.g. `amlpro.yourdomain.in`, with service `http://amlpro:8000`.
3. Copy the tunnel token into `amlpro.env` as `CLOUDFLARE_TUNNEL_TOKEN=...` and add `AMLPRO_ALLOWED_HOSTS=amlpro.yourdomain.in`.
4. Run `python start_amlpro.py` again. The link is now permanent.

## Free 24×7 option: Oracle Cloud Always Free
Oracle's Always Free tier includes an ARM virtual machine that can run AMLPro around the clock (new accounts currently get 2 CPUs / 12 GB RAM; a card is required for verification and free ARM capacity is sometimes unavailable). Create an Ubuntu VM, install Docker (`curl -fsSL https://get.docker.com | sh`), clone this repository and run `python3 start_amlpro.py` there.
