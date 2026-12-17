# Case and saved-investigation retention (S1.10 partial)

Cases and saved investigations now carry a UTC `retention_until` date and legal-hold state. Both use the existing `AMLPRO_EVIDENCE_RETENTION_DAYS` policy setting (default 2,555 days); no additional retention duration or paid service is introduced. Existing rows are backfilled from their original creation time.

## Deletion requests

The case and saved-investigation deletion routes enforce the retention deadline and legal hold before they record a request. A case must also be closed. Saved investigations linked to a case inherit that case's legal hold and retention deadline; the linked case must be closed before a request is accepted. Case hold changes are restricted to a same-tenant Super Admin with recent-authentication step-up; saved-investigation hold changes use the same controls. Ownership and tenant checks remain in force.

These routes create an audited **pending deletion request only**. They do not remove rows, report content, files, or investigation snapshots, and a request does not make the record inaccessible. This increment deliberately does not implement physical purge or background deletion.

Evidence files retain their existing separate vault behavior: the vault has its own metadata, retention, legal hold, integrity verification, and physical-delete route after expiry.

## Reports and limitations

Case reports are generated on demand from stored case data and are not persisted as server-side report files. Report generation remains recorded in the case event/audit trail. The application cannot enforce retention or deletion for copies downloaded by investigators. This work therefore adds no report-file retention record.

S1.10 remains **IN PROGRESS**. A retention administration interface, export-copy lifecycle, operational purge policy, and production lifecycle verification remain open. No production data was deleted or changed by this code increment.
