# Implementation Roadmap and AI Agent Protocol

## 1. Non-negotiable workflow

Do not start by generating pages or CRUD endpoints. Follow:

Business Rules → Domain Model → Database → Backend Architecture → API
Contract → Frontend → Automation → Release.

For each feature: Model → Migration → Schema → Repository →
Domain/Application Service → Router → Authorization → Tests → API docs →
Frontend.

## 2. Phase 0 --- Repository and specification reconciliation

Tasks: - Verify this ten-document package and resolve all documented
ambiguities. - Finalize the canonical API, financial, scheduling,
security, operations and localization specifications. - Preserve
approved decisions: teacher-only tenancy, user_accounts/auth_sessions,
students/classes/enrollments, versioned schedules/sessions, tenant
composite FKs, immutable snapshots, Rial integers, UTC, modular
monolith. - Produce requirements traceability matrix.

Exit criteria: - One canonical approved specification. - All conflicts
resolved. - No uncommitted work overwritten. - Git diff reviewed.

## 3. Phase 1 --- Domain and database foundation

Tasks: - Finalize ERD and data dictionary. - Finalize money/time/date
policy. - Define tenant key strategy. - Define ledger sign convention
and balance projection. - Define charge approval and entitlement
lifecycle. - Define schedule occurrence identity and idempotent
generation. - Define pricing calculation schema and snapshots. - Define
outbox model.

Exit: - Reviewed ERD, database specification, constraints and migration
plan. - Golden calculation examples approved.

## 4. Phase 2 --- Backend foundation and identity

Tasks: - FastAPI app/config/logging/error conventions. - SQLAlchemy
session management and Alembic. - Authentication and teacher tenant
resolution. - Composite tenant constraints. - Request correlation and
audit framework. - Health/readiness. - Integration test database.

Exit: - Authenticated teacher can only access own workspace. -
Cross-tenant tests pass. - No hardcoded secrets or client-supplied
ownership authority.

## 5. Phase 3 --- Students, classes and enrollments

Tasks: - Student CRUD/archive. - Private class CRUD. - Enrollment
lifecycle. - One active enrollment invariant per private class. -
Student/class history endpoints.

Exit: - Student can have multiple independent private classes. - Class
data is not embedded in student. - Tenant isolation tests pass.

## 6. Phase 4 --- Scheduling and sessions

Tasks: - Versioned recurring schedule CRUD. - Occurrence generation with
idempotency. - Day/week/month calendar APIs. - Exceptions, skip, move
and replacement. - Session lifecycle and actual duration. - Attendance
and notes. - Overlap detection/override.

Exit: - Changing future schedule never changes historical sessions. -
Repeated generation creates no duplicates. - Session can be partial,
cancelled, moved and manually adjusted.

## 7. Phase 5 --- Pricing engine and charge workflow

Tasks: - Pricing plan versions and components. - Hourly, per-session,
monthly, package and stored-value components. - Explicit
composition/stacking behavior. - Discounts and extras. -
Cancellation/partial-session charge preview. - Manual session
override. - Suggested → approved charge workflow. - Snapshot
calculation.

Exit: - All golden vectors pass. - No float arithmetic. - Historical
charge is unchanged by future price edit. - Ambiguous pricing
configuration never silently charges.

## 8. Phase 6 --- Finance and entitlements

Tasks: - Append-only ledger. - Payments and allocations. - Partial
payments and overpayment credit. - Refund/reversal/adjustment. - Package
grants and consumption. - Balance projections and locking. -
Reconciliation reports.

Exit: - Concurrent payment/allocation tests pass. - No
over-allocation. - Financial history is immutable and auditable. -
Package quantity and money balance remain distinct.

Milestone 6 policy decisions: approved charges post debit receivable /
credit revenue; payments create unapplied customer credit; refunds require
allocation reversal first; package grants require an explicit purchase,
use explicit expiry with no rollover, consume oldest-expiring grants first,
and restore only through explicit audited reversal.

## 9. Phase 7 --- Forecasting

Tasks: - Forecast input model. - Simulation over future schedule. -
Monthly due-date forecast. - Package/minute/stored-value exhaustion. -
Scenario controls. - Forecast invalidation and freshness.

Exit: - Forecast matches hand-calculated scenarios. - Forecast never
posts ledger entries. - Missing schedule/data yields unknown, not
fabricated dates.

## 10. Phase 8 --- SMS and automation

Tasks: - Provider adapter. - Template engine. - Outbox and worker. -
Manual send. - Trigger rules and scheduled reminders. - Delivery
webhooks/status. - Deduplication, retries, opt-out and rate limits.

Exit: - Duplicate business event does not send duplicate SMS. -
Paid/reversed charges do not receive stale due reminders. - Provider
outage does not lose committed message intent.

## 11. Phase 9 --- Frontend

Build in this order: - Auth and workspace shell. - Students. -
Classes/enrollments. - Calendar. - Session detail/completion. - Pricing
builder. - Financial account. - Payments. - Forecast panel. - SMS
templates/automation/history. - Reports/settings.

Exit: - Responsive RTL workflows. - No client-side financial source of
truth. - API validation and errors surfaced clearly.

## 12. Phase 10 --- Hardening and release

- Full security review.
- Tenant isolation and authorization tests.
- Backup/restore rehearsal.
- Migration rehearsal.
- Load test calendar, forecast and messaging queues.
- Monitoring/alerting.
- Accessibility and mobile tests.
- Data retention and privacy review.
- Production runbook and rollback plan.

## 13. AI coding agent operating prompt

Use this instruction at the start of every task:

> You are implementing Classco, a teacher-first private teaching
> management platform. Read all project specification documents before
> editing. The approved documents are the source of truth. Do not invent
> business rules. Do not broaden task scope. Report the exact files you
> intend to change and why. Implement only the assigned
> phase/task. Preserve existing unrelated changes. Do not use
> floating-point arithmetic for money. Never trust client-supplied
> teacher IDs for authorization. Never mutate historical sessions,
> approved charges, posted payments or ledger entries destructively.
> Add/adjust migrations and tests with every persisted behavior. Run the
> required tests and report exact commands/results. If documents
> conflict, stop and report the conflict rather than choosing silently.

## 14. Task prompt template

```text
Read:
- README.md
- PRODUCT_REQUIREMENTS.md
- BUSINESS_RULES.md
- DOMAIN_MODEL.md
- DATABASE_SPECIFICATION.md
- BACKEND_ARCHITECTURE.md
- IMPLEMENTATION_ROADMAP.md
- TESTING_STRATEGY.md

Assigned task:
[ONE bounded feature]

Before coding:
1. Inspect current Git status and branch.
2. Identify existing implementation and relevant tests.
3. State applicable requirements/business rules.
4. List exact files to change.
5. Identify migration/API compatibility impact.

Implement:
- Only this feature.
- No unrelated refactors.
- Include authorization, validation, error handling, audit and idempotency as applicable.
- Include tests.

After coding:
1. Run targeted tests.
2. Run formatting/type/lint checks available in repository.
3. Run migration validation if applicable.
4. Review full diff.
5. Report files changed, behavior, tests, known limitations and next smallest task.
Do not claim a check passed unless it was actually run.
```

## 15. Definition of Done

A feature is not done until applicable items are complete: - \[ \]
Requirement linked to source document. - \[ \] Domain rule implemented
outside router/UI. - \[ \] Database model and migration reviewed. - \[
\] Tenant ownership enforced in query and FK. - \[ \] Request/response
schema validated. - \[ \] Transaction and concurrency behavior
reviewed. - \[ \] Idempotency for retried commands. - \[ \] Audit event
where meaningful. - \[ \] Error codes stable and safe. - \[ \] Unit
tests. - \[ \] Integration tests. - \[ \] Security tests where
applicable. - \[ \] API docs updated. - \[ \] Frontend
loading/empty/error/success states. - \[ \] RTL/mobile behavior tested
where applicable. - \[ \] Full diff reviewed; no unrelated changes.
