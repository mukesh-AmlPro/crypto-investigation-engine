# Database Schema

AMLPro uses one SQLite database (`AMLPRO_CASES_DB_PATH`). Tables are created and migrated additively at startup. Generated from the live schema.


## `address_labels`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| network | TEXT | yes |  |  |
| address | TEXT | yes |  |  |
| label | TEXT | yes |  |  |
| category | TEXT | yes | 'other' |  |
| classification | TEXT | yes |  |  |
| source | TEXT | yes |  |  |
| source_url | TEXT | yes | '' |  |
| publication_date | TEXT |  |  |  |
| retrieved_at | TEXT | yes |  |  |
| evidence_reference | TEXT | yes | '' |  |
| confidence | TEXT | yes | 'low' |  |
| last_reviewed | TEXT |  |  |  |
| created_by | TEXT | yes | 'system' |  |
| tenant_id | TEXT |  |  |  |
| origin | TEXT | yes | 'manual' |  |
| active | INTEGER | yes | 1 |  |

## `audit_checkpoints`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | INTEGER |  |  | yes |
| seq | INTEGER | yes |  |  |
| entry_hash | TEXT | yes |  |  |
| created_at | TEXT | yes |  |  |
| key_id | TEXT | yes |  |  |
| signature | TEXT | yes |  |  |
| created_by | TEXT | yes | 'system' |  |

## `audit_log`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| seq | INTEGER |  |  | yes |
| event_id | TEXT | yes |  |  |
| created_at | TEXT | yes |  |  |
| tenant_id | TEXT | yes | 'default' |  |
| actor_user_id | TEXT | yes | '' |  |
| actor_email | TEXT | yes | '' |  |
| actor_role | TEXT | yes | '' |  |
| action | TEXT | yes |  |  |
| outcome | TEXT | yes |  |  |
| target_type | TEXT | yes | '' |  |
| target_id | TEXT | yes | '' |  |
| request_id | TEXT | yes | '' |  |
| ip | TEXT | yes | '' |  |
| user_agent | TEXT | yes | '' |  |
| method | TEXT | yes | '' |  |
| path | TEXT | yes | '' |  |
| details_json | TEXT | yes | '{}' |  |
| prev_hash | TEXT | yes |  |  |
| entry_hash | TEXT | yes |  |  |

## `auth_rate_limits`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| key_hash | TEXT |  |  | yes |
| failed_attempts | INTEGER | yes |  |  |
| window_started_at | TEXT | yes |  |  |
| locked_until | TEXT |  |  |  |

## `auth_sessions`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| token_hash | TEXT |  |  | yes |
| user_id | TEXT | yes |  |  |
| expires_at | TEXT | yes |  |  |
| created_at | TEXT | yes |  |  |
| revoked_at | TEXT |  |  |  |
| scope | TEXT | yes | 'full' |  |
| mfa_method | TEXT |  |  |  |
| ip | TEXT | yes | '' |  |
| user_agent | TEXT | yes | '' |  |
| last_seen_at | TEXT |  |  |  |
| stepped_up_at | TEXT |  |  |  |

## `case_events`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| case_id | TEXT | yes |  |  |
| event_type | TEXT | yes |  |  |
| actor | TEXT | yes |  |  |
| details_json | TEXT | yes |  |  |
| created_at | TEXT | yes |  |  |

## `case_evidence`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| case_id | TEXT | yes |  |  |
| evidence_type | TEXT | yes |  |  |
| label | TEXT | yes |  |  |
| reference | TEXT | yes | '' |  |
| description | TEXT | yes | '' |  |
| created_by | TEXT | yes | '' |  |
| created_at | TEXT | yes |  |  |

## `case_notes`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| case_id | TEXT | yes |  |  |
| author | TEXT | yes |  |  |
| body | TEXT | yes |  |  |
| created_at | TEXT | yes |  |  |

## `cases`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| title | TEXT | yes |  |  |
| description | TEXT | yes | '' |  |
| subject_address | TEXT | yes | '' |  |
| network | TEXT | yes | '' |  |
| status | TEXT | yes | 'open' |  |
| priority | TEXT | yes | 'medium' |  |
| assigned_to | TEXT | yes | '' |  |
| created_at | TEXT | yes |  |  |
| updated_at | TEXT | yes |  |  |
| closed_at | TEXT |  |  |  |
| tenant_id | TEXT | yes | 'default' |  |
| owner_user_id | TEXT | yes | '' |  |
| assigned_user_id | TEXT |  |  |  |

## `evidence_files`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| case_id | TEXT | yes |  |  |
| evidence_id | TEXT | yes |  |  |
| tenant_id | TEXT | yes |  |  |
| original_filename | TEXT | yes |  |  |
| declared_content_type | TEXT | yes | 'application/octet-stream' |  |
| size_bytes | INTEGER | yes |  |  |
| sha256 | TEXT | yes |  |  |
| storage_key | TEXT | yes |  |  |
| encryption | TEXT | yes | 'fernet-aes128cbc-hmacsha256' |  |
| uploaded_by | TEXT | yes |  |  |
| uploaded_by_user_id | TEXT | yes |  |  |
| uploaded_at | TEXT | yes |  |  |
| retention_until | TEXT | yes |  |  |
| legal_hold | INTEGER | yes | 0 |  |
| last_verified_at | TEXT |  |  |  |
| last_verification_result | TEXT |  |  |  |
| deleted_at | TEXT |  |  |  |
| deleted_by | TEXT |  |  |  |
| scan_status | TEXT | yes | 'not_scanned' |  |
| scanner | TEXT | yes | 'none' |  |

## `investigations`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| tenant_id | TEXT | yes |  |  |
| owner_user_id | TEXT | yes |  |  |
| title | TEXT | yes |  |  |
| network | TEXT |  |  |  |
| address | TEXT |  |  |  |
| notes | TEXT | yes | '' |  |
| snapshot_json | TEXT | yes | '{}' |  |
| graph_json | TEXT | yes | '{}' |  |
| snapshot_sha256 | TEXT |  |  |  |
| case_id | TEXT |  |  |  |
| created_at | TEXT | yes |  |  |
| updated_at | TEXT | yes |  |  |

## `mfa_challenges`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| token_hash | TEXT |  |  | yes |
| user_id | TEXT | yes |  |  |
| expires_at | TEXT | yes |  |  |
| attempts | INTEGER | yes | 0 |  |
| created_at | TEXT | yes |  |  |

## `mfa_recovery_codes`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| code_hash | TEXT |  |  | yes |
| user_id | TEXT | yes |  |  |
| created_at | TEXT | yes |  |  |
| used_at | TEXT |  |  |  |

## `network_health`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| network | TEXT |  |  | yes |
| status | TEXT | yes |  |  |
| latest_block | TEXT |  |  |  |
| checked_at | TEXT | yes |  |  |
| latency_ms | INTEGER |  |  |  |
| checks_json | TEXT | yes | '{}' |  |
| error | TEXT |  |  |  |

## `password_reset_tokens`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| token_hash | TEXT |  |  | yes |
| user_id | TEXT | yes |  |  |
| expires_at | TEXT | yes |  |  |
| created_at | TEXT | yes |  |  |
| used_at | TEXT |  |  |  |

## `sanctions_addresses`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| source | TEXT | yes |  |  |
| address | TEXT | yes |  |  |
| address_key | TEXT | yes |  |  |
| currency_code | TEXT | yes |  |  |
| networks | TEXT | yes |  |  |
| entity_uid | TEXT |  |  |  |
| entity_name | TEXT |  |  |  |
| entity_type | TEXT |  |  |  |
| programs | TEXT |  |  |  |
| first_version | TEXT | yes |  |  |
| last_version | TEXT | yes |  |  |
| removed_version | TEXT |  |  |  |
| active | INTEGER | yes | 1 |  |

## `sanctions_changes`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | INTEGER |  |  | yes |
| version_id | TEXT | yes |  |  |
| change | TEXT | yes |  |  |
| address | TEXT | yes |  |  |
| currency_code | TEXT |  |  |  |
| entity_name | TEXT |  |  |  |
| detail | TEXT |  |  |  |

## `sanctions_versions`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| source | TEXT | yes |  |  |
| url | TEXT | yes |  |  |
| retrieved_at | TEXT | yes |  |  |
| publish_date | TEXT |  |  |  |
| sha256 | TEXT |  |  |  |
| record_count | INTEGER |  |  |  |
| address_count | INTEGER |  |  |  |
| status | TEXT | yes |  |  |
| error | TEXT |  |  |  |
| added | INTEGER |  | 0 |  |
| removed | INTEGER |  | 0 |  |
| amended | INTEGER |  | 0 |  |

## `user_mfa`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| user_id | TEXT |  |  | yes |
| secret_encrypted | TEXT |  |  |  |
| pending_secret_encrypted | TEXT |  |  |  |
| pending_created_at | TEXT |  |  |  |
| enabled_at | TEXT |  |  |  |
| last_used_step | INTEGER | yes | 0 |  |

## `users`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| email | TEXT | yes |  |  |
| display_name | TEXT | yes |  |  |
| password_salt | TEXT | yes |  |  |
| password_hash | TEXT | yes |  |  |
| role | TEXT | yes |  |  |
| is_active | INTEGER | yes | 1 |  |
| created_at | TEXT | yes |  |  |
| updated_at | TEXT | yes |  |  |
| tenant_id | TEXT | yes | 'default' |  |

## `watchlist`

| Column | Type | Not null | Default | PK |
|---|---|---|---|---|
| id | TEXT |  |  | yes |
| tenant_id | TEXT | yes |  |  |
| owner_user_id | TEXT | yes |  |  |
| network | TEXT | yes |  |  |
| address | TEXT | yes |  |  |
| note | TEXT | yes | '' |  |
| kind | TEXT | yes | 'watch' |  |
| created_at | TEXT | yes |  |  |
| last_screened_at | TEXT |  |  |  |
| last_result | TEXT |  |  |  |
| alert | INTEGER | yes | 0 |  |

## Integrity triggers

- `audit_log_no_update` (rejects UPDATE/DELETE: append-only)
- `audit_log_no_delete` (rejects UPDATE/DELETE: append-only)
- `audit_checkpoints_no_update` (rejects UPDATE/DELETE: append-only)
- `audit_checkpoints_no_delete` (rejects UPDATE/DELETE: append-only)
