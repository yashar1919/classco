# Classco Requirements Traceability

This matrix links the first implementation milestones to canonical rules and tests. Later feature milestones extend it.

| Requirement                         | Canonical rule                 | Backend boundary                   | Test evidence                   |
| ----------------------------------- | ------------------------------ | ---------------------------------- | ------------------------------- |
| Independent project                 | README and ADR-001             | Repository/configuration           | Inventory check                 |
| Tenant isolation                    | Authorization specification    | Auth dependency and composite FKs  | Cross-tenant API and DB tests   |
| No secret leakage                   | Security specification         | Config, logging, errors            | Log/redaction tests             |
| Stable API                          | API contract                   | `/api/v1`, OpenAPI, error envelope | Contract tests                  |
| Request correlation                 | Backend architecture           | Middleware                         | Header propagation test         |
| Health/readiness                    | API contract                   | Health routes and DB checker       | Endpoint and dependency tests   |
| Immutable finance                   | Financial ledger specification | Journal/charge services            | Immutability and reversal tests |
| Separate entitlements               | Financial ledger specification | Entitlement module                 | Balance rebuild tests           |
| Historical pricing                  | Business rules and ADR-010     | Pricing snapshots                  | Ariel golden vectors            |
| Idempotent commands                 | API contract and ADR-017       | Idempotency store                  | Replay/conflict tests           |
| Transaction boundaries              | Backend architecture           | Application services               | Rollback tests                  |
| PostgreSQL integrity                | Database specification         | SQLAlchemy/Alembic                 | PostgreSQL integration tests    |
| Future frontend support             | API contract                   | Typed public schemas               | OpenAPI validation              |
| No unresolved business rule encoded | ADR register                   | Configuration and domain policies  | Review checklist                |
| Password security                   | Authorization/security spec    | Argon2id password service          | Identity security unit tests    |
| Opaque session security             | Authorization/security spec    | PostgreSQL auth sessions/cookies   | Identity integration tests      |
| CSRF for cookie mutations           | Authorization/security spec    | Session-bound CSRF validation      | Logout/settings tests           |
| Identity and membership model       | Database/security specs        | Identity models and migration      | PostgreSQL identity tests       |
| Tenant resource isolation           | Authorization/security spec    | Authenticated tenant dependency    | Cross-tenant settings tests     |
| Student CRUD and archival           | Product/domain specifications  | Tenant-scoped education service    | Student integration tests       |
| Private class CRUD and archival     | Product/domain specifications  | Tenant-scoped education service    | Class integration tests         |
| Explicit enrollment relationship    | Domain/database specifications | Composite tenant FKs and service   | Enrollment integration tests    |
| One active enrollment per class     | Domain/database specifications | PostgreSQL partial unique index    | Duplicate enrollment test       |
| Education pagination/filtering      | API contract                   | Limit/offset scoped queries        | Pagination/filter test          |
