# Classco Requirements Traceability

This matrix links the first implementation milestones to canonical rules and tests. Later feature milestones extend it.

| Requirement                         | Canonical rule                   | Backend boundary                               | Test evidence                    |
| ----------------------------------- | -------------------------------- | ---------------------------------------------- | -------------------------------- |
| Independent project                 | README and ADR-001               | Repository/configuration                       | Inventory check                  |
| Tenant isolation                    | Authorization specification      | Auth dependency and composite FKs              | Cross-tenant API and DB tests    |
| No secret leakage                   | Security specification           | Config, logging, errors                        | Log/redaction tests              |
| Stable API                          | API contract                     | `/api/v1`, OpenAPI, error envelope             | Contract tests                   |
| Request correlation                 | Backend architecture             | Middleware                                     | Header propagation test          |
| Health/readiness                    | API contract                     | Health routes and DB checker                   | Endpoint and dependency tests    |
| Immutable finance                   | Financial ledger specification   | Journal/charge services                        | Immutability and reversal tests  |
| Separate entitlements               | Financial ledger specification   | Entitlement module                             | Balance rebuild tests            |
| Historical pricing                  | Business rules and ADR-010       | Pricing snapshots                              | Ariel golden vectors             |
| Idempotent commands                 | API contract and ADR-017         | Idempotency store                              | Replay/conflict tests            |
| Transaction boundaries              | Backend architecture             | Application services                           | Rollback tests                   |
| PostgreSQL integrity                | Database specification           | SQLAlchemy/Alembic                             | PostgreSQL integration tests     |
| Future frontend support             | API contract                     | Typed public schemas                           | OpenAPI validation               |
| No unresolved business rule encoded | ADR register                     | Configuration and domain policies              | Review checklist                 |
| Password security                   | Authorization/security spec      | Argon2id password service                      | Identity security unit tests     |
| Opaque session security             | Authorization/security spec      | PostgreSQL auth sessions/cookies               | Identity integration tests       |
| CSRF for cookie mutations           | Authorization/security spec      | Session-bound CSRF validation                  | Logout/settings tests            |
| Identity and membership model       | Database/security specs          | Identity models and migration                  | PostgreSQL identity tests        |
| Tenant resource isolation           | Authorization/security spec      | Authenticated tenant dependency                | Cross-tenant settings tests      |
| Student CRUD and archival           | Product/domain specifications    | Tenant-scoped education service                | Student integration tests        |
| Private class CRUD and archival     | Product/domain specifications    | Tenant-scoped education service                | Class integration tests          |
| Explicit enrollment relationship    | Domain/database specifications   | Composite tenant FKs and service               | Enrollment integration tests     |
| One active enrollment per class     | Domain/database specifications   | PostgreSQL partial unique index                | Duplicate enrollment test        |
| Education pagination/filtering      | API contract                     | Limit/offset scoped queries                    | Pagination/filter test           |
| Weekly schedule definitions         | Scheduling specification         | Schedule versions and slots                    | Schedule integration tests       |
| Idempotent occurrence generation    | ADR-012 / database specification | Unique identity and transaction lock           | Repeated generation tests        |
| Approved DST resolution             | ADR-013                          | ZoneInfo resolution metadata                   | DST integration tests            |
| V1 same-day validation              | ADR-013a / business rules        | Request and service validation                 | Overnight validation tests       |
| Schedule history preservation       | Domain model / ADR-014           | Immutable source occurrence + exceptions       | History tests                    |
| Advisory conflict detection         | Scheduling specification         | Tenant lock and half-open overlap query        | Conflict/concurrency tests       |
| Versioned pricing configuration     | Business rules / ADR-010         | Pricing plan/version/component tables          | Pricing migration and unit tests |
| Deterministic charge preview        | Backend architecture             | Pure pricing calculator and preview API        | Pricing golden tests             |
| Explicit pricing ambiguity          | Financial ledger specification   | Approval warnings and event context            | Monthly/package tests            |
| Balanced financial journals         | ADR-002 / ledger specification   | FinancialJournal and journal-line trigger      | PostgreSQL balance tests         |
| Receivable posting                  | ADR-003                          | Charge posting service                         | Posting/idempotency tests        |
| Payment credit and allocation       | ADR-004 / business rules         | Payment and allocation services                | Locking/over-allocation tests    |
| Refund and reversal history         | ADR-005                          | Source-linked internal customer-credit journal | Refund limit/immutability tests  |
| Separate package entitlement        | ADR-006 / ADR-007                | Grant and movement ledger                      | Purchase/consumption tests       |
