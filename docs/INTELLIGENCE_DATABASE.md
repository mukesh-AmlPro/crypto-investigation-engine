# Independent intelligence database and review (master prompt §16)

Official sanctions data (OFAC) is stored separately (`sanctions_*` tables). All other risk intelligence lives in `address_labels`, with these fields:
- network, address, label (name tag), **entity**, category, classification (source reliability);
- source, source URL, evidence reference;
- **first identified**, **effective date**, last verified (`last_reviewed`), **removal date**;
- **relationship** (direct or indirect), confidence, **analyst notes**;
- **verification status** (`review_status`: approved, pending or rejected), and who reviewed it.

Every change is written to **review history** (`label_reviews`): created, submitted, approved, rejected and removed, with the actor, time, comment and classification change. History is shown with **History** on the Address labels page.

## Workflow
- **Investigators**:
  - A *USER-ADDED NOTE* is saved immediately and never affects risk.
  - A sourced record (needs a source plus a URL or evidence reference) is saved as **pending**. It is shown only to its submitter and the Super Admin, and is **not used** for risk, exposure or monitoring.
- **Super Admin**:
  - Records the Super Admin creates or imports are approved.
  - The **Review queue** shows pending submissions. *Approve* (optionally with a corrected classification) or *Reject*, with a comment.
- **Screening** reports an address with a pending illicit record as **Suspicious / Under Review**.
- Existing records from before this change count as approved, with a direct relationship.

API:
- `POST /api/v1/labels`
- `GET /api/v1/labels/review-queue` (Super Admin)
- `POST /api/v1/labels/records/{id}/review` (Super Admin)
- `GET /api/v1/labels/records/{id}/history`

## Contract types (address index)
- A separate compact file holds contract addresses with the type of their code: token, NFT, trading pool, vault, Safe wallet, deposit contract, proxy, clone and others. It needs about 3.7 bytes for an address.
- The first edition has 110,522,478 Ethereum contracts as of 2027-01-01, read from the AWS Public Blockchain Data (MIT No Attribution). 31,090,616 of them are gas storage stubs or hold no code; they are counted apart.
- The type is read from the code only. It names no owner and does not say that a token or pool is genuine. An address that is not in the index can be a wallet or a newer contract.
- The file stays outside the database, on the temporary disk. It is fetched after a start and used only when size and SHA-256 equal the reviewed list `backend/app/address_index_files.json`. `AMLPRO_ADDRESS_INDEX=off` switches it off.
- A trace ends at a trading pool or shared vault that is known by its code, as it already did at a labelled service, unless "Follow through services" is chosen. Contracts that anyone can use no longer count as a lead when wallets are compared.

API:
- `GET /api/v1/intel/central/{network}/{address}`: `technical_classification` beside the other layers
- `GET /api/v1/intel/central/{network}/{address}/code`: the type, compared with the code that is at the address now
- `GET /api/v1/admin/central-intel/tiers` (Super Admin): counts of every tier, contract types and measured storage

Build: `scripts/address_index/collect_ethereum.py`, then `build_index.py`. Both run outside the application and need pyarrow and numpy.
