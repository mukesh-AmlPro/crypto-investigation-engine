# Setup Guide (Windows, no coding)

1. Install **Docker Desktop** (https://www.docker.com/products/docker-desktop/) and **Git** (https://git-scm.com/downloads) and Python 3.10+.
2. Open **PowerShell**:
   ```
   cd $HOME
   git clone https://github.com/mukesh-AmlPro/crypto-investigation-engine.git
   cd crypto-investigation-engine
   py start_amlpro.py
   ```
3. Answer the questions (email; press Enter for a generated password; virus scanner y/n). Save the two keys it shows.
4. Open http://localhost:8000/dashboard/ , sign in, set up MFA, then `py start_amlpro.py finish-setup`.
5. Verify networks: `py start_amlpro.py verify-networks`. Load sanctions: dashboard → Sanctions data → Update from OFAC.

Updating later: `git pull` then `py start_amlpro.py`. Other options: docs/FREE_HOSTING.md, docs/DEPLOY_QUICKSTART.md. Developers: `cd backend && pip install -r requirements.txt && python -m pytest tests -q && uvicorn app.main:app --reload`.
