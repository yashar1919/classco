# Classco Architecture Decision Register

Status: Proposed for approval
Scope: New independent Classco application

This register is the canonical location for cross-cutting architecture decisions. Business decisions marked `Approval required: yes` remain pending and must not be encoded as defaults in application behavior.

## ADR-001 Project independence

Decision: The ten original specification documents and the approved refinement documents are the only source of truth. Classco does not migrate from or preserve compatibility with another system.

Type: Technical. Approval required: no.

## ADR-002 Financial subledger

Decision: Use an append-only balanced operational financial subledger, not a full statutory general ledger. A posted journal has balanced debit and credit lines, source references, immutable timestamps, and reversal links. Account balances are rebuildable from journal lines.

Reason: A signed transaction table is too weak for reconciliation; statutory accounting is outside V1.

Affected entities: financial_journals, financial_journal_lines, charges, payments, refunds, adjustments.

Acceptance: Every posted journal balances; projections can be rebuilt; corrections create reversing journals.

Type: Technical. Approval required: no.

## ADR-003 Charge lifecycle

Decision: Pricing calculation creates a suggestion. Teacher approval creates an immutable charge and a receivable journal. Suggestions never affect confirmed debt. Approval is idempotent.

Type: Product-preserving technical. Approval required: no.

## ADR-004 Payments and credit

Decision: A posted payment creates unapplied customer credit. Allocations transfer that credit to approved charges. Allocation totals cannot exceed payment credit or charge remainder. Unallocated credit remains visible.

Type: Product-preserving technical. Approval required: no.

## ADR-005 Refunds and reversals

Decision: Refunds and corrections create linked reversing journals. Posted payments, allocations, charges, and journals are never edited destructively.

Type: Technical. Approval required: no.

## ADR-006 Entitlements are separate from money

Decision: Sessions, minutes, and stored-value entitlements use an append-only entitlement movement ledger. Monetary journals never encode service quantities.

Type: Technical. Approval required: no.

## ADR-007 Package purchase

Decision: A package-purchase command may atomically create a package purchase record, payment link, entitlement grant, financial journals, and audit event. Manual grants remain a separate explicit command.

Pending business decision: whether recording a payment alone can grant a package.

Recommended default: payment alone does not grant a package.

Approval required: yes.

## ADR-008 Package expiry and rollover

Decision: The package policy snapshot controls expiry, rollover, refundability, consumption order, and restoration.

Recommended default: explicit expiry, no rollover, oldest-expiring package consumed first.

Approval required: yes.

## ADR-009 Monthly tuition

Decision: A billing period explicitly defines period type, charge date, due date, proration, holiday treatment, missed-session treatment, and extra-session treatment.

Recommended default: calendar month, no automatic proration, teacher confirmation for mid-period changes.

Approval required: yes.

## ADR-010 Pricing snapshots

Decision: Finalized charges store plan/component versions, inputs, quantities, units, discounts, rounding, calculator version, override, actor, reason, lines, and total.

Type: Technical. Approval required: no.

## ADR-011 Custom pricing

Decision: V1 custom pricing uses structured named line items. Arbitrary code or unrestricted formulas are not supported.

Approval required: yes if formulas are later desired.

## ADR-012 Recurrence identity

Decision: A generated occurrence has a deterministic identity based on tenant, schedule version, slot, local occurrence date, and recurrence sequence. One-off sessions have explicit identities.

Type: Technical. Approval required: no.

## ADR-013 Timezone and DST

Decision: Store UTC instants plus IANA timezone and recurring local wall-clock values. DST resolution must be deterministic and recorded on the occurrence.

Approved policy: shift nonexistent local times forward by the exact DST gap, preserving the configured recurrence rule; choose the first chronological instant for ambiguous repeated times. Generate exactly one occurrence in either case and persist the resolution metadata.

Type: Product-preserving technical. Approval required: no.

The configured local wall-clock time is never rewritten. A nonexistent 02:30
with a one-hour gap resolves to 03:30 for that occurrence. An ambiguous local
time resolves to the earlier UTC instant. Both policies are deterministic and
must be covered by integration tests.

## ADR-013a Overnight sessions

Decision: V1 recurring, one-off, replacement, rescheduled and duration-changed
sessions must start and finish on the same local calendar date. End must be
strictly after start; zero-duration and overnight sessions are rejected with
`VALIDATION_ERROR`. UTC date changes caused by timezone conversion do not make
a same-day local session overnight.

Reason: V1 does not yet define overnight attendance, billing, or reporting
semantics. Rejecting it avoids silently changing the teacher's intended local
calendar day while leaving a future extension point for explicit overnight
session modeling.

Type: Product. Approval required: no.

## ADR-014 Exceptions and rescheduling

Decision: Preserve the original occurrence and create an exception and linked replacement where necessary. Rescheduling never silently creates two billable deliveries.

Type: Technical. Approval required: no; cancellation billing defaults require approval.

## ADR-015 Tenant integrity

Decision: Every tenant-owned row has teacher_id. Cross-tenant relationships use composite foreign keys. Polymorphic target_id relationships are not used for core integrity-sensitive records.

Type: Technical. Approval required: no.

## ADR-016 Authentication and services

Decision: Browser authentication uses secure server-side sessions, Argon2id password hashes, CSRF protection, session revocation, and rate limits. Workers use separate service credentials. Provider webhooks require signatures and replay protection.

Type: Technical. Approval required: no.

## ADR-017 API and idempotency

Decision: REST API version `/api/v1`, generated OpenAPI, explicit command endpoints, stable error codes, cursor pagination for large collections, and tenant-scoped Idempotency-Key records containing request hash and replay response.

Type: Technical. Approval required: no.

## ADR-018 Outbox

Decision: Domain transactions write outbox intents. Workers claim leases, retry transient failures with bounded jitter, dead-letter permanent failures, and revalidate stale payment or forecast conditions before sending.

Type: Technical. Approval required: no.

## ADR-019 Retention and recovery

Decision: Financial records and audit events are retained independently from operational logs and message payloads. Backups are encrypted and restore-tested. Operational archival never deletes financial history.

Retention periods and account-closure deletion behavior require product-owner approval.

## ADR-020 Localization

Decision: Store Gregorian dates and UTC instants. Convert Jalali display/input at the API/UI boundary. Store Rial integers and require explicit Toman/Rial denomination for money input.

Type: Technical. Approval required: no. Default display denomination requires approval.

## Pending product decisions

1. Package payment-to-grant behavior.
2. Package expiration, rollover, restoration, and refund behavior.
3. Monthly tuition period, proration, holiday, and missed-session behavior.
4. Cancellation and late-cancellation charge and entitlement defaults.
5. Holiday calendar behavior.
6. Custom formula capabilities.
7. Financial and audit retention periods.
8. Account closure and personal-data deletion.
9. Default display denomination.
