# Research register: threats, papers, gaps and rules (S13.9.01 to S13.9.04)

Reviewed 2026-12-25. One register for all four entries, so that nothing is kept twice. Each row has a source and a date, what follows for AMLPro, and the tracker entry.
"Page" means that the publisher's own page was read as a search result, not the whole document. Nothing here is legal advice, and a rule has to be read in its official text before anyone relies on it.
`backend/tests/test_research_register.py` checks that every row has a source, a date and an existing tracker entry.

## Emerging threats (S13.9.01)

| Threat | Source | Published | What AMLPro does today | What is missing | Tracker |
|---|---|---|---|---|---|
| Couriers collect cash from victims of crypto investment scams, sometimes with a banknote's serial number as password | [FBI IC3, I-061526-PSA](https://www.ic3.gov/psa/2026/psa260615) | 2026-06-15 | The investment scam guide names it since this review | The cash part is not on any blockchain; an investigator has to record it | S13.1 |
| Stablecoins moved from person to person through wallets without a provider | [FATF targeted report](https://www.fatf-gafi.org/en/publications/Virtualassets/targeted-report-stablecoins-unhosted-wallets.html) | 2026-03-03 | Traces, freeze and blacklist checks and the KYT page cover such transfers | Whether a wallet has a provider behind it is only known for labelled addresses | S7.15.06 |
| Fraud with virtual assets run like an industry, and risks of decentralised finance | [FATF seventh targeted update](https://www.fatf-gafi.org/en/publications/Fatfrecommendations/targeted-updated-virtualassets-vasps-2026.html) | 2026-07-16 | Connected cases show wallets, transactions and websites that several cases record | Only cases of the own organisation are compared | S8.11.01 |
| One signature hands a wallet to foreign code (EIP-7702), and sweepers empty it | [Li and others, arXiv 2610.41153](https://arxiv.org/pdf/2610.41153) | 2026-10 | Delegations are shown on the wallet and transaction page, and a watched wallet raises an alert | Known sweeper contracts are not listed, for want of a list with a clear licence | S4.13 |
| Look-alike addresses placed in a wallet's history | [Tsuchiya and others, USENIX Security 2025](https://www.usenix.org/conference/usenixsecurity25/presentation/tsuchiya) | 2025-08-13 | Detected by the first and last four characters; the address that the wallet paid is never the one accused | Imitations with fewer equal characters are missed (docs/benchmarks/README.md) | S13.8.03 |

## Papers (S13.9.02)

| Paper | Source | Published | Result that matters here | Used in AMLPro | Tracker |
|---|---|---|---|---|---|
| Blockchain Address Poisoning | [USENIX Security 2025](https://www.usenix.org/conference/usenixsecurity25/presentation/tsuchiya) | 2025-08-13 | The authors count 270 million attempts on 17 million victims in two years, and at least 83.8 million USD lost | As a reason for the rule. AMLPro's own figures come from its own test data, not from this paper | S13.8.03 |
| Characterizing Ethereum Address Poisoning Attack | [ACM CCS 2024](https://par.nsf.gov/servlets/purl/10580433) | 2024 | Four groups took about 92% of the profit | Not used yet: grouping attackers across victims needs data of many wallets | S13.8.03 |
| EIP-7702 Phishing Attack | [arXiv 2512.12174](https://arxiv.org/abs/2512.12174) | 2025-12-13 | One authorisation can give lasting control, and can be replayed on other networks | The wallet page shows the delegation of the network asked for, not of all networks | S4.13 |
| Who Swept My ETH? | [arXiv 2610.41153](https://arxiv.org/pdf/2610.41153) | 2026-10 | 508 sweeper contracts and 20,443 attack transactions in ten months | Not used yet: the licence of the authors' list is not checked | S4.13 |

A preprint on arXiv is not reviewed by other scientists. A paper's data is used only after its licence was checked (docs/DATA_SOURCES.md).

## Gaps (S13.9.03)

The gaps are the open entries of `docs/roadmap/roadmap.json`; `python scripts/dev/next_tasks.py` lists them. Those that matter most to an investigator:

| Gap | Why it is open | Tracker |
|---|---|---|
| Theft wallets without a label can look like a low risk | The measurement is written, but the free history source refuses requests | S7.18.03 |
| Accuracy on real, solved cases is not measured | Needs cases with a known outcome that may be used | S13.8 |
| Text in screenshots is not read | No free method that keeps the picture inside the platform and the security policy unchanged | S8.20.02 |
| Balance changes are not simulated before signing | No free simulation source that permits this use | S4.12.02 |
| Two scientific label sets are not used | The permission of their authors is still awaited | S13.7.01 |

## Rules (S13.9.04)

| Rule | Source | Date | What it asks for, in short | Where AMLPro touches it | Tracker |
|---|---|---|---|---|---|
| India: AML and CFT guidelines for providers of virtual digital assets, updated | [AZB & Partners, client update](https://www.azbpartners.com/wp-content/uploads/2026/01/Client-Update-FIU-Guidelines-2026-AZB-January-14-2026.pdf) (law firm; the official text is on the FIU-IND website and was not read) | 2026-01-08 | One document replaces the guidelines of 2023: registration, customer checks, reports and the travel rule | Report drafts with STR facts; AMLPro files nothing | S7.17.01 |
| India: notices to 15 providers under section 13 of the PMLA | [Press Information Bureau](https://pib.gov.in/PressReleasePage.aspx?PRID=2308131) | date not read | Providers have been under the PMLA since March 2023 | No registration status is shown for a provider | S7.22.02 |
| EU: Regulation (EU) 2024/1624, Article 79 | [Digital Watch Observatory](https://dig.watch/updates/eu-crypto-anti-money-laundering-framework-2027) (summary; the official text was not read) | applies from July 2027 | Regulated providers may keep no anonymous accounts and support no coins that hide transactions | Mixer and privacy labels are shown as facts, not as a breach of a rule | S7.17.01 |
| FATF: Recommendation 15 also covers decentralised finance where somebody has control or sufficient influence | [FATF](https://www.fatf-gafi.org/en/news/targeted-report-decentralised-finance-2026.html) | 2026 | Countries have to find out who controls an arrangement | The dependency and protocol cards show admins, timelocks and signers | S5.8.04 |

## Review

Look at this register again by the end of March 2027, and earlier when an alert or a case shows something that is not in it. A row is changed with its new source and date; the old one stays in the history of this file.
