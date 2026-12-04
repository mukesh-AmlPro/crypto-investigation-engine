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
