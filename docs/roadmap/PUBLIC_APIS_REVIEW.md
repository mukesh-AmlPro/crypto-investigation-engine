# Review of the public-apis list for AMLPro (2026-12-12)

The owner asked which APIs in [public-apis/public-apis](https://github.com/public-apis/public-apis) could make AMLPro
better. The README has 22 Blockchain, 120 Cryptocurrency and 18 Anti-Malware entries. Most are exchanges, trading
signals or price tickers, which do not help an investigation. These are the ones that do, ranked by value to
investigators and compliance teams.

| # | API | Key | What it adds to AMLPro | Decision |
|---|---|---|---|---|
| 1 | DefiLlama coins API | none | **USD value at the transaction time**, which reports, STR drafts and thresholds need | **Built** (`app/intel/usd_value.py`, Transaction page) |
| 2 | Google Safe Browsing | free key | Phishing/malware verdict for scam websites | **Built** (owner decision 2026-12-12: non-commercial use). Move to the paid Web Risk API if AMLPro ever earns revenue |
| 3 | URLhaus / ThreatFox (abuse.ch) | free Auth-Key (mandatory since mid-2025) | Malware-URL and IOC matches for domains in OSINT | **Built**: OSINT: domains, "Threat intelligence" card; key in Control centre |
| 4 | urlscan.io | free key | Past scans of a scam site: screenshots, IPs, redirects | Later: optional OSINT source |
| 5 | AlienVault OTX | free key | Domain/IP reputation pulses | Later |
| 6 | Mempool.space, SoChain | none / key | Extra Bitcoin, Litecoin, Dogecoin fallbacks | Later, if the current sources rate-limit |
| 7 | FreeRPC, Dwellir, Nownodes | none / key | Extra RPC fallbacks for EVM 429s | Evaluate reliability first |
| 8 | Token-risk checkers (ChainK9, HostDeFi, FraudCoins, VaultX) | none | Honeypot and hidden-tax checks on tokens | Not now: small unknown providers, terms unclear |
| — | VirusTotal | free key | URL/file reputation | Not used: the free licence forbids commercial use |
| — | Exchanges, price tickers, trading signals | — | Nothing for investigations | Not used |

Rules applied: free or open terms only; no private personal data; every value shows its source and time; a new host
goes into `docs/EGRESS_HOSTS.txt` and `docs/DATA_SOURCES.md`.
