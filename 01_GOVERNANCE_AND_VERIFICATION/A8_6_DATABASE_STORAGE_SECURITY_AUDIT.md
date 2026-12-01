# A8.6 — Database & Storage Security Audit

**Status:** COMPLETED — TESTED SCOPE PASSED
**Phase:** A8.6
**Domain:** Database & Storage Security
**Project:** ACCESS ALGERIA

## 1. Objective

Assess database and storage security across authentication, workspace management, LPSME persistence, and MIE evidence storage.

The audit focused on database separation, workspace isolation, safe persistence, secret sanitization, transaction handling, and regression coverage.

## 2. Components Reviewed

- `src/api/core/config.py`
- `src/persistence/auth_store.py`
- `src/persistence/workspace_store.py`
- `src/lpsme/storage.py`
- `src/data/mie/persistence.py`

## 3. Database Architecture Findings

### 3.1 Authentication Database

The authentication database uses:

`auth_database_path`

AuthStore and WorkspaceStore intentionally share this database because workspace membership and authorization depend on the users table.

This is an intentional architectural dependency.

### 3.2 LPSME Database

LPSME uses an independent database configuration:

`lpsme_database_path`

Workspace isolation is enforced through workspace-aware storage structures and queries.

Composite keys include:

`(workspace_id, entity_id)`

Legacy tables without workspace identification are rejected.

### 3.3 Database File Exclusions

The `.gitignore` configuration excludes runtime database files and evidence storage.

Verified exclusions include:

- `data/access_algeria_auth.duckdb`
- `data/access_algeria_lpsme.duckdb`
- `data/evidence/`

No tracked database files were identified during the audit.

## 4. Persistence Security Findings

### 4.1 AuthStore

Reviewed controls include:

- Argon2 password hashing.
- Parameterized SQL operations.
- Session persistence.
- Connection cleanup.
- Parent-directory creation where required.

### 4.2 WorkspaceStore

Reviewed controls include:

- Parameterized SQL operations.
- Transaction handling and rollback.
- Active user and workspace checks.
- Protection against removing the last workspace OWNER.

### 4.3 LPSMEStorage

Reviewed controls include:

- Workspace identification requirements.
- Workspace-scoped database queries.
- Composite primary keys.
- Rejection of legacy non-tenant-aware tables.
- Context-managed storage lifecycle.

### 4.4 MIE Persistence

Reviewed controls include:

- Secret sanitization.
- URL query parameter sanitization.
- Safe bundle filenames.
- Schema-version validation.
- Temporary-file writes.
- Flush and filesystem synchronization.
- Atomic replacement using `os.replace`.
- Temporary-file cleanup following write failures.
- Explicit retention policies without automatic deletion.

Retention policies:

| Data Category | Retention |
|---|---:|
| Normalized Data | 24 months |
| Evidence Bundles | 60 months |
| Retrieval Manifests | 60 months |

## 5. Configuration Security

Reviewed database configuration fields:

- `auth_database_path`
- `lpsme_database_path`

The existing security configuration tests passed.

No dedicated database-path validation was identified during this review.

## 6. Validation Evidence

### Test Batch 1 — Storage and MIE

Command:

`pytest tests\test_workspace_store.py tests\test_lpsme_tenant_isolation.py tests\test_lpsme_phase1.py tests\test_lpsme_evidence_integration.py tests\test_mie.py -q`

Result:

**26 PASSED**

### Test Batch 2 — Authorization, Evidence and Configuration

Command:

`pytest tests\test_workspace_authorization.py tests\test_evidence_document_integrity.py tests\test_mie_lpsme_integration.py tests\test_api\test_security_config.py -q`

Result:

**64 PASSED**

### Test Batch 3 — API Authentication and Storage Access

Command:

`pytest tests\test_api\test_jwt_auth.py tests\test_api\test_workspaces_router.py tests\test_api\test_lpsme_router.py -q`

Result:

**44 PASSED**

### Static Analysis

Command:

`ruff check src\persistence\auth_store.py src\persistence\workspace_store.py src\lpsme\storage.py src\data\mie\persistence.py src\api\core\config.py`

Result:

**ALL CHECKS PASSED**

## 7. Scope Limitations

The following areas were not independently verified as part of this audit:

- Operating-system-level database file permissions.
- Windows NTFS ACL configuration.
- Dedicated database-path validation against unsafe filesystem locations.
- Comprehensive symlink and filesystem boundary testing.

These limitations are explicitly recorded and must not be interpreted as verified security controls.

## 8. Architectural Integrity

The audit does not authorize changes to the ACCESS ALGERIA decision architecture.

The following principles remain unchanged:

- P04 remains the sole opportunity-scoring authority.
- Model B remains the scoring source of truth.
- MIE remains an evidence and intelligence layer.
- Workspace isolation remains mandatory.
- Authentication and workspace membership continue sharing the intended authentication database.

## 9. Final Decision

**A8.6 — DATABASE & STORAGE SECURITY: COMPLETED**

The reviewed components passed the specified functional tests and static analysis.

The tested scope is accepted. The documented filesystem and configuration limitations remain outside the verified scope of this phase.

**Next Phase:** A8.7 — Secrets & Configuration Management.
