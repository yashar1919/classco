# Backend Architecture --- FastAPI

## 1. Stack baseline

- Python \>= 3.12 (verify current project pin).
- FastAPI.
- Pydantic v2.
- SQLAlchemy 2.x.
- PostgreSQL.
- Alembic.
- `pytest` + `httpx`.
- REST API under `/api/v1`.
- Modular monolith with feature modules and layered boundaries.

This is a new independent backend. The specification package is the only
source of truth; do not depend on or preserve compatibility with any
previous Classco implementation.

## 2. Layering

Request → Router → Application Service / Use Case → Domain policy →
Repository → SQLAlchemy/PostgreSQL.

- Router: HTTP concerns, auth dependency, request/response schema,
  status codes.
- Application service: use-case orchestration and transaction
  boundary.
- Domain: deterministic calculations and state transitions; no
  HTTP/database imports.
- Repository: persistence queries and locking.
- Infrastructure: SMS provider, clock, queue, email and other external
  adapters.

No pricing or financial calculation in routers or frontend.

## 3. Suggested package structure

```text
app/
  main.py
  core/
    config.py
    security.py
    auth.py
    errors.py
    logging.py
    clock.py
    database.py
    idempotency.py
  modules/
    identity/
      models.py schemas.py repository.py service.py router.py
    teachers/
    students/
    classes/
    enrollments/
    scheduling/
    sessions/
    pricing/
    billing/
    finance/
    entitlements/
    forecasting/
    messaging/
    reports/
    audit/
  infrastructure/
    sms/
    jobs/
    persistence/
  shared/
    pagination.py
    money.py
    time.py
    permissions.py
tests/
  unit/
  integration/
  contract/
  security/
```

Adapt to existing project conventions instead of mechanically creating
every file if the repository already has a coherent structure.

## 4. Authentication and tenant isolation

- Authenticated server-side identity determines user and teacher
  tenant.
- Never accept `teacher_id` from request body/query as authorization.
- Every repository query for tenant-owned data includes authenticated
  tenant scope.
- Milestone 2 implementation lives under `classco.modules.identity`; its
  application service owns registration, login, session lifecycle, tenant
  resolution and tenant-settings authorization.
- Composite tenant foreign keys enforce cross-tenant integrity.
- Central dependencies: `get_current_user`, `get_current_teacher`,
  `require_teacher_resource`.
- Password hashing with Argon2id or a reviewed equivalent.
- Secure, HttpOnly, SameSite cookies or a carefully reviewed token
  strategy.
- Rotation/revocation, expiry, login rate limits, password reset and
  verification.
- CSRF protection for cookie-authenticated state-changing requests.
- No hardcoded JWT secret or fallback secret.
- Never log tokens, passwords, full SMS bodies or unnecessary phone
  numbers.
- Stable error codes; no raw provider/database exception leakage.

## 5. API conventions

- JSON REST `/api/v1`.
- UUID identifiers.
- Consistent envelope or consistent direct resources; choose once.
- Pagination, filtering and sorting are explicit.
- Use `PATCH` for partial updates with clear null semantics.
- Optimistic concurrency/version field for editable records where
  useful.
- Idempotency-Key header for posting payments, approving charges,
  generating sessions and sending messages.
- Return calculation breakdown and `requires_approval` for suggested
  charges.
- Use explicit commands for domain transitions (`complete`, `cancel`,
  `reschedule`, `approve-charge`, `post-payment`) rather than
  arbitrary status mutation.

Representative route groups: - `/auth/*` - `/me` - `/students` -
`/classes` - `/classes/{id}/enrollments` - `/classes/{id}/schedules` -
`/calendar/sessions` - `/sessions/{id}` - `/sessions/{id}/complete` -
`/sessions/{id}/cancel` - `/sessions/{id}/reschedule` -
`/sessions/{id}/charge-preview` - `/charges` - `/charges/{id}/approve` -
`/payments` - `/payments/{id}/allocations` - `/payments/{id}/refunds` -
`/enrollments/{id}/entitlements` - `/enrollments/{id}/forecast` -
`/message-templates` - `/automation-rules` - `/messages` - `/reports/*`

These are route design candidates, not a mandate to expose every
internal table as CRUD.

## 6. Pricing engine

Implement a pure deterministic domain service: - Input: effective
pricing plan versions, session facts, applicable discounts, cancellation
outcome and explicit overrides. - Output: calculation lines, quantities,
units, source rule IDs/versions, rounding, subtotal, discounts, total,
warnings and approval requirement. - No database or network access
inside the pure calculation function. - Store immutable calculation
snapshot when suggestion/charge is created. - Version the calculator
behavior when calculation semantics change. - Use integer/rational
arithmetic; define final rounding explicitly. - Add golden test vectors
for hourly, per-session, monthly, package, hybrid, discount and
cancellation scenarios.

## 7. Transaction and concurrency boundaries

One transaction per business command: - generate occurrences
idempotently - finalize session - approve charge - post payment -
allocate payment - refund payment - consume/restore entitlement -
enqueue outbound message

Use row locks for account balances and charge allocation. Use
transactional outbox for external SMS: commit message intent in the same
DB transaction as the business event; worker sends after commit. Never
call SMS provider before the transaction commits.

## 8. Background processing

Start with a durable DB-backed job/outbox pattern. Add Redis/Celery or
another queue only when operational needs justify it. Do not use
in-process timers for durable scheduled reminders.

Workers need: - retry with exponential backoff and jitter - maximum
attempts - dead-letter/failed state - idempotency - lease/visibility
timeout - metrics and structured logs - graceful shutdown

## 9. Observability

- Structured logs with request/correlation ID.
- Redaction of phone, credentials and message body.
- Metrics: API latency/error rate, job lag, SMS success/failure,
  payment posting failures, forecast age.
- Error tracking without sensitive payloads.
- Health/readiness endpoints.
- Backup and restore drills.
- Environment validation at startup.

## 10. Error taxonomy

Use stable codes such as: - `AUTH_REQUIRED` - `RESOURCE_NOT_FOUND` -
`RESOURCE_FORBIDDEN` - `VALIDATION_ERROR` - `SCHEDULE_CONFLICT` -
`PRICING_CONFIGURATION_AMBIGUOUS` - `CHARGE_REQUIRES_APPROVAL` -
`INSUFFICIENT_ENTITLEMENT` - `PAYMENT_ALLOCATION_EXCEEDS_REMAINDER` -
`IDEMPOTENCY_CONFLICT` - `CONCURRENT_MODIFICATION` -
`PROVIDER_TEMPORARILY_UNAVAILABLE`

Do not leak SQL, stack traces or provider secrets.
