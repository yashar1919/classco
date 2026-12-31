# Classco API Contract

Status: Foundation contract
Base path: `/api/v1`
Format: JSON UTF-8

## Contract rules

- OpenAPI is generated from FastAPI request and response schemas.
- Public schemas are separate from SQLAlchemy models.
- UUIDs are serialized as strings.
- Instants use RFC 3339 UTC timestamps. Local schedule inputs include an IANA timezone.
- Money uses integer Rial plus an explicit display/input denomination where relevant.
- Mutating commands accept `Idempotency-Key` when retries could create a business event.
- Resource ownership comes from the authenticated identity, never from client teacher_id.
- `PATCH` uses explicit null semantics documented per field.
- Collection endpoints use cursor pagination where unbounded growth is possible.

## Response shapes

Success responses are resource-specific. Errors use:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "The request is invalid.",
    "fields": [{ "field": "name", "message": "Required." }],
    "request_id": "uuid"
  }
}
```

Messages are safe for users. SQL, stack traces, credentials, provider payloads, and internal paths never appear in responses.

## Foundation endpoints

- `GET /health` checks process health and returns service/version.
- `GET /ready` checks required dependencies and returns readiness state.
- `GET /openapi.json` exposes the generated contract in non-production or authenticated production access.

## Milestone 2 identity endpoints

- `POST /auth/register` creates an email account, teacher tenant, owner
  membership and server-side session.
- `POST /auth/login` authenticates with a generic invalid-credentials error
  and creates a new session.
- `POST /auth/logout` revokes the current session and requires CSRF.
- `GET /me` returns the authenticated user and resolved tenant context.
- `GET /tenants/{tenant_id}/settings` reads settings only for the current
  tenant; another tenant is returned as `RESOURCE_NOT_FOUND`.
- `PATCH /tenants/{tenant_id}/settings` updates current-tenant settings for
  an owner/admin and requires CSRF.
- `DELETE /tenants/{tenant_id}/settings` removes only the current tenant's
  settings row and requires CSRF; it does not delete the tenant or history.

Registration returns an unverified account because no email provider is
configured. Login and registration rate limiting must be supplied by the
deployment gateway until an operational limiter is selected.

## Milestone 3 student and class endpoints

- `POST /students`, `GET /students`, `GET /students/{student_id}`, and
  `PATCH /students/{student_id}` manage tenant-scoped students.
- `POST /students/{student_id}/archive` and `/restore` perform explicit
  non-destructive lifecycle transitions.
- `POST /classes`, `GET /classes`, `GET /classes/{class_id}`, and
  `PATCH /classes/{class_id}` manage tenant-scoped private classes.
- `POST /classes/{class_id}/archive` and `/restore` perform explicit
  non-destructive lifecycle transitions.
- `POST /classes/{class_id}/enrollments` creates an enrollment only when the
  student belongs to the current tenant and the class has no active student.
- `GET /classes/{class_id}/enrollments` lists enrollment history.
- `DELETE /classes/{class_id}/enrollments/{enrollment_id}` ends an enrollment
  without deleting its history.

Collections support `limit`, `offset`, status filtering, and name/title
search where applicable. Mutations require session-bound CSRF. Cross-tenant
references return `RESOURCE_NOT_FOUND`; unauthenticated requests return
`AUTH_REQUIRED`.

## Milestone 4 scheduling endpoints

- `POST /schedules` creates a recurring schedule series and its first version.
- `GET /schedules` lists tenant-scoped schedule series; `GET /schedules/{id}`
  returns the series and version history.
- `POST /schedules/{id}/versions` creates a prospective effective-dated
  version. Existing generated versions and slots are immutable.
- `POST /schedules/{id}/activate` and `/deactivate` change future generation
  eligibility without deleting history.
- `POST /schedules/{id}/generate` generates a bounded inclusive date window;
  repeated requests are idempotent and return the existing occurrences.
- `POST /occurrences/one-off` creates a tenant-scoped one-off occurrence.
- `GET /occurrences` and `GET /occurrences/{id}` list and retrieve planned
  occurrences with pagination and optional date/status filters.
- `POST /occurrences/{id}/skip`, `/reschedule`, `/cancel`, and
  `/duration` create explicit exceptions. Reschedule and duration changes
  preserve the original and create one linked replacement.
- `GET /occurrences/{id}/conflicts` checks teacher, student and class overlap
  using half-open UTC intervals. Mutations require `confirm_conflict=true` to
  persist an advisory overlap, which is recorded in the exception history.

Recurring inputs contain weekday, local start time, duration, effective dates,
and an IANA timezone. Nonexistent local times shift forward by the exact DST
gap; ambiguous times choose the first chronological instant. Zero-duration and
overnight local sessions return `VALIDATION_ERROR`.

## Future command conventions

- `POST /sessions/{id}/complete`
- `POST /sessions/{id}/cancel`
- `POST /sessions/{id}/reschedule`
- `POST /sessions/{id}/charge-preview`
- `POST /charges/{id}/approve`
- `POST /payments`
- `POST /payments/{id}/allocations`
- `POST /payments/{id}/refunds`
- `POST /refunds/{id}/external-settlement`
- `POST /package-purchases`
- `POST /entitlements/{id}/adjust`

Milestone 6 adds:

- `POST /charges/{id}/post` posts an approved charge as a receivable journal.
- `POST /payments` records an immutable payment and unapplied credit.
- `POST /payments/{id}/allocations` allocates credit to an approved charge.
- `POST /payments/{id}/refunds` approves a partial or full internal refund of
  the refundable payment remainder. Allocated amounts become student-owned
  customer credit through a source-linked journal; unapplied amounts do not
  create a duplicate liability. It never executes or proves a cash transfer.
- `GET /customer-credit-accounts/{id}` reads the tenant/student-owned credit
  balance derived from the double-entry journal.
- `POST /customer-credit-accounts/{id}/allocations` applies owned credit to
  that student's approved charge with idempotency and row locking.
- `POST /package-purchases` explicitly creates a package purchase and grant;
  payment alone never grants entitlement.
- `POST /entitlement-accounts/{id}/consume` and `/restore` append entitlement
  movements with row locking and idempotency.

All Milestone 6 command endpoints require authenticated tenant context,
CSRF protection, and `Idempotency-Key`. Posted journal, payment, refund, and
entitlement history is never updated or deleted through the API. Package
refunds identify the purchase and quantity; stored-value refunds are
rejected until valuation is approved. External settlement reporting records
an event only, requires `Idempotency-Key`, and does not post a cash-transfer
journal.

Commands return the authoritative resulting resource and any calculation breakdown. They do not expose arbitrary status mutation.

## Idempotency

The server stores tenant, key, request hash, endpoint, response status, response body, resource type, resource ID, and timestamps. Reusing a key with the same request returns the original response. Reusing it with a different request returns `IDEMPOTENCY_CONFLICT`.

## Concurrency

Mutable operational resources expose a version or ETag. Commands may require `If-Match`. Financial and entitlement commands use database row locks and idempotency records.

## Error codes

`AUTH_REQUIRED`, `RESOURCE_NOT_FOUND`, `RESOURCE_FORBIDDEN`, `VALIDATION_ERROR`, `CONCURRENT_MODIFICATION`, `IDEMPOTENCY_CONFLICT`, `SCHEDULE_CONFLICT`, `PRICING_CONFIGURATION_AMBIGUOUS`, `CHARGE_REQUIRES_APPROVAL`, `PAYMENT_ALLOCATION_EXCEEDS_REMAINDER`, `PAYMENT_OWNER_REQUIRED`, `INSUFFICIENT_ENTITLEMENT`, `PROVIDER_TEMPORARILY_UNAVAILABLE`, and `DEPENDENCY_UNAVAILABLE` are stable public codes.

## Frontend contract expectations

Future Next.js workflows require server-returned calculation breakdowns, explicit planned/actual/calculated/approved/paid labels, pagination metadata, loading-safe empty responses, and actionable field-level validation. The frontend is never an authority for balances or pricing.

## Milestone 5 pricing preview

`POST /charge-previews` accepts an authenticated tenant-scoped pricing
version and explicit session facts. It returns integer Rial totals,
calculation lines, discount lines, rounding metadata, warnings, and
`requires_approval`. A preview is not a receivable and does not approve or
post a charge. Monthly billing and package purchase events must be explicit.

Custom components use structured line items with `description`, positive
Decimal `quantity`, Decimal `unit_rate_rial`, and a server-derived integer
`amount_rial`. The amount is rounded with `ROUND_HALF_UP` at each line
boundary; clients do not submit a second contradictory amount.

Milestone 5 discounts support `plan`, `period`, `session`, and `component`
scope. Charge scope is reserved. Scope targets are explicit and tenant-owned.
Validity uses inclusive `valid_from` and exclusive `valid_until` local dates.
