# Classco Backend-First Roadmap

The backend is implemented before the Next.js frontend. Every milestone produces a documented, testable API contract for future frontend workflows.

## M0: Contract and specification baseline

Approve the architecture decision register, API contract, financial model, scheduling model, security model, operations model, localization model, and traceability matrix. No application behavior is implemented for pending business decisions.

## M1: Foundation

Create Python packaging, configuration, FastAPI factory, `/api/v1` health/readiness endpoints, error envelope, correlation middleware, SQLAlchemy async infrastructure, Alembic configuration, Docker PostgreSQL, and foundation tests.

Acceptance: the service starts with safe configuration, health responds, readiness detects PostgreSQL, errors are sanitized, sessions close, and all checks pass.

## M2: Identity and tenant boundary

Implement accounts, secure sessions, password behavior, tenant resolution, CSRF, audit, and authorization tests.

## M3: Students, classes, enrollments

Implement CRUD/archive and one-active-enrollment constraints with tenant-safe database relationships.

## M4: Scheduling and sessions

Implement schedules, deterministic occurrence generation, exceptions, session transitions, attendance, and calendar queries.

## M5: Pricing and charge workflow

Implement versioned pricing, calculation domain service, snapshots, charge suggestions, approval, discounts, and golden vectors.

## M6: Finance and entitlements

Implement balanced subledger, payments, allocations, refunds, adjustments, package grants, consumption, restoration, and reconciliation.

## M7: Forecasting

Implement read-only simulation and freshness/invalidation rules.

## M8: Messaging

Implement templates, automation, transactional outbox, worker retries, provider adapter, webhook idempotency, and suppression.

## M9: Reporting and hardening

Implement read models, exports, performance testing, backup restore rehearsal, security review, and API stability checks.

Each milestone is complete only when its API schemas, authorization, transaction behavior, database changes, unit tests, integration tests, and acceptance criteria are documented and verified.
