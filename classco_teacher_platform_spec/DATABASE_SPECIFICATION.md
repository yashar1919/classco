# Database Specification --- PostgreSQL

## 1. Conventions

- PostgreSQL; SQLAlchemy 2.x; Alembic.
- UUID primary keys.
- `created_at`, `updated_at` as `timestamptz` where applicable.
- UTC for instants; IANA timezone string for local schedule rules.
- Monetary values: `BIGINT` integer Rial. Never `FLOAT`, `REAL` or
  `DOUBLE PRECISION`.
- Quantities/durations: integer minutes or seconds with explicit unit;
  avoid floating-point hours.
- Tenant ownership: every tenant-owned row has `teacher_id` (or
  `tenant_id`) and composite foreign keys include it.
- Soft archive only for operational entities where appropriate;
  immutable financial events are never deleted.
- Use check constraints, unique constraints and indexes for
  invariants, not only application validation.

## 2. Identity and tenant tables

Milestone 2 selects a separate stable `tenants.id` UUID as the canonical
tenant identifier. `teacher_profiles` links the initial owner user to that
tenant, while `memberships` is the extensible user-to-tenant relationship.
Tenant settings are the first persisted tenant-owned resource and are
accessed only through the authenticated membership.

### `tenants`

- `id` UUID PK
- name, created/updated timestamps

### `memberships`

- `id` UUID PK, `user_id` FK, `tenant_id` FK
- role (`owner`, `admin`, `member`), active flag, created timestamp
- unique `(user_id, tenant_id)` and tenant/active index

### `user_accounts`

- `id` UUID PK
- normalized unique login identifier (phone/email according to auth
  policy)
- password hash / credential metadata
- account status, verification timestamps
- created/updated timestamps

### `auth_sessions`

- `id` UUID PK
- `user_id` FK
- hashed session/token identifier, expiry, revoked_at, created_at
- device/session metadata with privacy minimization

### `teacher_profiles`

- `id` UUID PK
- `user_id` unique FK
- display name, phone/contact fields
- `timezone` IANA identifier
- `locale`, `calendar_system`, `currency_display`
- preferences JSON only for non-relational UI preferences; domain
  rules remain normalized
- created/updated timestamps

### `tenant_settings`

- `tenant_id` UUID PK/FK
- display name, timezone, locale, created/updated timestamps
- deleting this settings row never deletes the tenant or historical records

The canonical tenant ID is the stable tenant UUID. Do not use client-provided
IDs to establish ownership.

## 3. Student and class tables

### `students`

- `id`, `teacher_id`
- name, normalized phone, alternate phone, payer/guardian contact
- date_of_birth nullable, notes, status, archived_at
- unique composite `(teacher_id, id)` for composite references

### `classes`

- `id`, `teacher_id`
- title, subject, description, mode, location
- status, start_date, end_date
- class_type fixed to `private` in V1
- timestamps
- unique `(teacher_id, id)`

### `class_enrollments`

- `id`, `teacher_id`, `class_id`, `student_id`
- status, started_on, ended_on
- per-enrollment overrides/default references where needed
- unique `(teacher_id, id)`
- composite FK `(teacher_id, class_id)` → classes
- composite FK `(teacher_id, student_id)` → students
- V1 partial unique index: at most one active enrollment per class
- Do not store class pricing/schedule/session arrays on students.

Milestone 3 implementation details:

- `students.tags` is a PostgreSQL string array. Sensitive minor-specific
  fields are limited to optional date of birth and guardian contact.
- `classes.class_type` is constrained to `private`.
- Enrollment composite foreign keys include tenant ID for both class and
  student references.
- `uq_active_enrollment_per_class` uniquely indexes `(tenant_id, class_id)`
  where enrollment status is `active`.
- Student/class archival and enrollment ending retain history; no destructive
  delete endpoint is exposed.
- Scheduling, sessions, attendance, pricing, billing, finance, packages and
  messaging columns are intentionally absent.

## 4. Schedule tables

### `schedule_versions`

- `id`, `teacher_id`, `class_id`
- version number, effective_from, effective_until nullable
- status, timezone, created_by, created_at
- immutable after activation; new changes create a new version
- unique `(teacher_id, class_id, version_number)`

### `schedule_slots`

- `id`, `teacher_id`, `schedule_version_id`
- weekday (ISO 1--7), local_start_time, duration_minutes
- optional location/mode override
- validity/metadata as required
- composite FK including teacher_id

### `schedule_exceptions`

- `id`, `teacher_id`, `class_id`, optional schedule_version_id
- local_date / occurrence reference
- type: skip, move, replace, shorten, extend, custom
- original and replacement local/UTC timing
- reason, created_by, created_at
- exception does not erase original occurrence history

### `sessions`

- `id`, `teacher_id`, `class_id`, `enrollment_id`
- source type: recurring, ad_hoc, replacement
- source schedule version/slot and original session reference nullable
- planned_start_at, planned_end_at (`timestamptz`)
- timezone, planned_duration_minutes
- actual_start_at, actual_end_at nullable
- delivered_duration_minutes nullable
- status, outcome, cancellation_actor, cancellation_reason
- resolved pricing/policy snapshot JSON or normalized snapshot
  reference
- finalized_at, created/updated timestamps
- unique idempotency identity for schedule generation,
  e.g. `(teacher_id, schedule_slot_id, occurrence_key)` with careful
  nullable/ad-hoc handling
- check end \> start for planned and actual instants where both exist
- no cascading deletion from class/student into sessions

### `session_attendance`

- `id`, `teacher_id`, `session_id`, `enrollment_id`
- attendance status, recorded_at, note
- V1 one row per session/enrollment
- composite FKs ensure tenant consistency

### `session_notes`

- `id`, `teacher_id`, `session_id`, optional enrollment_id
- note type, body, visibility, created_at, updated_at
- support educational and operational notes separately if needed

## 5. Pricing tables

### `pricing_plans`

- `id`, `teacher_id`, name, description, status
- effective_from / effective_until
- created_at; version or immutable revision identifier

### `pricing_plan_versions`

- `id`, `teacher_id`, `pricing_plan_id`, version_number
- effective_from, effective_until, status, immutable configuration
- unique `(teacher_id, pricing_plan_id, version_number)`

### `pricing_components`

- `id`, `teacher_id`, `pricing_plan_version_id`
- component_type: hourly, per_session, monthly_fixed,
  package_sessions, package_duration, stored_value, custom, manual
- amount_rial or rate_rial, quantity, unit
- applicability configuration, stacking behavior, priority
- rounding policy
- component metadata with strict Pydantic validation

Custom component metadata stores structured line items with description,
positive quantity, unit rate in Rial, and derived rounded amount.

### `pricing_assignments`

- `id`, `teacher_id`, `pricing_plan_version_id`
- target_type class/enrollment (and future session override
  separately)
- target_id, effective_from, effective_until
- assignment priority and active state
- prevent overlapping active assignments for same target where
  conflict is not explicitly supported

### `discount_rules`

- scope, fixed amount/percentage, validity, usage limits, stacking
  policy
- V1 scopes are plan, period, session, and component; charge scope is
  reserved. Scope targets are tenant-scoped and validity is inclusive start,
  exclusive end using local calendar dates.
- immutable/versioned once used in a finalized charge

### `cancellation_policy_versions`

- `id`, `teacher_id`, name, effective dates
- suggested treatment by cancellation actor, notice window and outcome
- policy is a suggestion; teacher can override per session

## 6. Billing and finance tables

### `billing_periods`

- `id`, `teacher_id`, `enrollment_id`, start_date, end_date, status
- period definition snapshot, unique key per enrollment/period

### `charge_suggestions`

- `id`, `teacher_id`, optional session_id, enrollment_id,
  billing_period_id
- calculated amount, calculation breakdown JSON, source versions,
  status, idempotency_key
- suggestions do not affect receivable balance

### `charges`

- `id`, `teacher_id`, enrollment_id, optional
  session_id/billing_period_id
- amount_rial, currency, due_at nullable
- status draft/approved/voided/reversed
- calculation_snapshot, approved_by, approved_at
- unique idempotency key
- approved charge is immutable; corrections use reversal/adjustment

### `payments`

- `id`, `teacher_id`, student_id, amount_rial, received_at
- method, payer, external_reference, note, status
- provider name/reference where applicable
- posted_at, idempotency_key
- unique external reference per teacher/provider where appropriate

### `payment_allocations`

- `id`, `teacher_id`, payment_id, charge_id, amount_rial
- created_at, reversal reference
- enforce positive amount; transactionally enforce allocation totals
  do not exceed payment/charge outstanding values

### `refunds`

- `id`, `teacher_id`, payment_id, amount_rial, reason, status,
  created_at, source_charge_id, source_journal_id
- allocated refunds preserve source charge/journal references and post
  revenue-debit/customer-credit-credit journals; unapplied refunds do not
  create duplicate customer-credit liability; no destructive payment update

### `ledger_entries`

- `id`, `teacher_id`, student_id, optional enrollment_id, charge_id,
  payment_id, refund_id
- entry_type, direction, amount_rial, currency
- effective_at, posted_at, description, metadata
- reversal_of_entry_id nullable
- append-only; posted entries cannot be updated/deleted by normal
  application role
- index by teacher/student/effective_at and enrollment/effective_at

### `account_adjustments`

- `id`, `teacher_id`, student_id, enrollment_id nullable
- amount_rial signed or explicit debit/credit direction
- reason, approved_by, created_at
- posts corresponding ledger entry

## 7. Entitlement/package tables

### `entitlement_accounts`

- `id`, `teacher_id`, `enrollment_id`
- entitlement_type: sessions, minutes, stored_value
- unit, balance projection, policy version
- do not treat cached balance as the only source of truth

### `entitlement_grants`

- `id`, `teacher_id`, `entitlement_account_id`
- source payment/charge/package purchase reference
- granted quantity, granted_at, expires_at, policy snapshot

### `entitlement_movements`

- `id`, `teacher_id`, `entitlement_account_id`, optional session_id
- movement type: grant, consume, restore, expire, adjust, reverse
- quantity, unit, effective_at, reason, reversal reference
- append-only

## 8. Messaging and automation tables

### `message_templates`

- `id`, `teacher_id`, name, channel, body, locale, enabled
- validated placeholder schema

### `automation_rules`

- `id`, `teacher_id`, trigger_type, timing, conditions, template_id
- recipient policy, enabled, quiet hours, deduplication window
- configuration versioned

### `outbound_messages`

- `id`, `teacher_id`, student_id, recipient, rendered_body
- trigger/source references, status, idempotency_key
- scheduled_at, submitted_at, delivered_at, failed_at
- provider, provider_message_id, error_code (sanitized)
- unique idempotency key per tenant

### `message_delivery_events`

- `id`, `teacher_id`, outbound_message_id
- event_type, provider_event_id, occurred_at, sanitized_payload
- provider event id unique where available

## 9. Audit and projections

### `audit_events`

- `id`, `teacher_id`, actor_user_id, entity_type, entity_id
- action, before/after summary (redacted), reason, request_id,
  created_at
- append-only; avoid storing secrets or unnecessary personal data

Optional projection tables/materialized views: -
`student_account_balances` - `enrollment_entitlement_balances` -
`forecast_snapshots` - dashboard aggregates

Every projection must be rebuildable from canonical source records.

## 10. Database invariants and transaction requirements

- All tenant-owned FKs must enforce matching teacher_id using
  composite FKs.
- Unique constraints must be tenant-scoped.
- All posted finance and entitlement movements are append-only. Payment
  student ownership is enforced by a tenant-safe composite foreign key to
  students.
- Payment posting, allocation, charge approval, refund and entitlement
  consumption are transactional.
- Use `SELECT ... FOR UPDATE` or equivalent locking for contested
  balances.
- Use idempotency keys for retried create/post operations.
- Do not trust application-only checks for cross-tenant integrity.
- Prevent negative entitlements unless teacher explicitly allows
  overdraft/credit behavior.
- Do not let a deleted student/class cascade-delete financial or
  session history.
- Use restrictive deletes and archive workflows.
- JSONB is acceptable for immutable calculation snapshots and flexible
  non-relational configuration, not as a substitute for core
  relational entities.
- Add indexes for common calendar range queries, student history, due
  charges, payment lookup, forecast inputs and pending messages.
- Use check constraints for positive amounts/quantities and valid time
  ranges.
- Review triggers and database functions carefully; security-definer
  functions require fixed search_path, least privilege and explicit
  authorization assumptions.
- Scheduling tables use tenant-scoped composite foreign keys. Recurring
  occurrence identity is unique on tenant, schedule version, slot, local
  occurrence date and recurrence sequence. UTC instants, local recurrence
  values and timezone resolution metadata are stored together.
- Schedule versions and slots are not updated after occurrences exist.
  Rescheduling, skipping, cancellation and duration changes append an
  exception and preserve the original occurrence.
- Scheduling writes take a PostgreSQL transaction advisory lock per tenant
  before conflict checks. This is the concurrency safeguard because conflicts
  are advisory and teacher-confirmed overlaps must remain possible; a global
  exclusion constraint would incorrectly reject confirmed overlaps.
- Occurrence intervals use half-open semantics `[planned_start_at,
planned_end_at)` and exclude cancelled/rescheduled originals from active
  conflict checks.

## 11. Migration and compatibility note

This specification expands the earlier Classco database scope. The
previous baseline emphasized hourly/per-session/custom pricing and
deferred monthly/package models. This document now includes monthly,
package, stored-value and composite pricing because they are confirmed
product requirements. Reconcile the current canonical backend spec and
existing SQL decisions before generating migrations. Never create
parallel conflicting schemas.

### Milestone 6 implementation notes

Migration `20261229_09` adds tenant-safe `payments`, `payment_allocations`,
`refunds`, `financial_journals`, `financial_journal_lines`,
`package_purchases`, `entitlement_accounts`, `entitlement_grants`, and
`entitlement_movements`. Journal posting uses a deferred PostgreSQL balance
trigger; posted journals and lines are protected by immutability triggers.
Payment and entitlement commands lock contested rows and use tenant-scoped
idempotency constraints.
