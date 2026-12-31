# Business Rules --- Scheduling, Sessions, Pricing and Finance

This document is the authoritative domain policy. If implementation
conflicts with it, stop and resolve the conflict before coding.

## 1. Foundational separation of concepts

Never collapse these concepts:

1.  Recurring schedule rule: when a class is normally expected to
    happen.
2.  Session occurrence: a dated planned instance.
3.  Session outcome: what happened (attendance/delivery/cancellation).
4.  Charge calculation: what the rules suggest should be charged.
5.  Charge approval: what the teacher confirms is owed.
6.  Payment: money actually received.
7.  Allocation: which charge(s) a payment settles.
8.  Credit entitlement: prepaid sessions, minutes or monetary value
    remaining.
9.  Forecast: a projection based on future schedule and current rules.

A session being completed does not itself mean it is paid. A payment
does not automatically mean a session occurred. A cancellation does not
dictate a charge. A forecast does not create debt.

## 2. Flexible rule hierarchy

Defaults may be defined at teacher, class, enrollment, schedule slot,
billing period or individual session level. More specific settings may
override less specific defaults.

Recommended resolution order: 1. Explicit override on the individual
session or charge. 2. Effective-dated enrollment-specific assignment. 3.
Effective-dated class assignment. 4. Teacher default. 5. No rule →
require teacher choice or leave charge unapproved.

This is a default resolution strategy, not a restriction: the teacher
can explicitly select a different applicable rule. Store the resolved
rule and its source in the snapshot.

## 3. Schedule rules

- A recurring schedule has an effective start date and optional
  effective end date.
- A schedule version is immutable after it has generated sessions;
  changes create a new version.
- Each weekly slot has weekday, local start time, duration or local
  end time, timezone and optional location.
- Different weekdays can have different start times and durations.
- Multiple slots may exist on the same weekday.
- Overnight sessions must be explicitly supported or explicitly
  rejected by validation; never infer.
- Schedule generation is idempotent for a schedule version and date
  range.
- The system creates occurrences within a rolling horizon
  (configurable); it does not generate infinite future sessions.
- Past sessions are never regenerated from a changed rule.
- Existing future sessions are not silently overwritten. A preview
  identifies affected unstarted sessions; teacher confirms changes.
- One-off sessions and replacement sessions are independent records
  linked to their origin where relevant.
- Rescheduling should preserve the original occurrence and create a
  replacement/movement history, rather than losing the original
  planned time.
- Overlap detection warns. Teacher may confirm a legitimate overlap;
  confirmed override is audited.
- V1 rejects zero-duration and overnight local sessions. The local end must
  be strictly after the local start on the same local calendar date.
- During DST spring-forward, a nonexistent local time shifts forward by the
  exact DST gap for that occurrence. During fall-back, an ambiguous local
  time resolves to the first chronological instant. The configured rule is
  never rewritten and exactly one occurrence is generated.

## 4. Session lifecycle

Suggested states: - `scheduled` - `confirmed` (optional) - `in_progress`
(optional) - `completed` - `partially_completed` - `cancelled` -
`no_show` - `rescheduled` - `not_held` - `needs_review`

State is not the billing decision.

Session facts: - planned start/end - actual start/end (nullable) -
planned duration - delivered duration (nullable until recorded) -
attendance/outcome - cancellation actor/reason - notes -
original/replacement relationship - schedule and policy snapshots

Rules: - Completed/partial sessions should require enough actual data to
support reporting, but allow teacher to enter duration directly without
exact timestamps. - If actual end is before actual start, reject unless
an explicitly modeled overnight session. - A partially completed session
may be charged by actual duration, planned duration, fixed amount,
percentage, zero or custom lines. - A cancelled/no-show session may be
charged zero, fixed fee, percentage, full planned fee or custom
amount. - The teacher's explicit decision wins over default policy. -
Reopening a finalized session requires an explicit correction workflow
and audit event. - Session outcome and financial finalization may occur
at different times.

## 5. Pricing model

### 5.1 Price plan components

A pricing plan may contain one or more components: - `hourly`: rate per
hour or minute. - `per_session`: fixed amount per billable session. -
`monthly_fixed`: fixed amount for a defined billing period. -
`package_sessions`: prepaid quantity of sessions. - `package_duration`:
prepaid minutes/hours. - `stored_value`: prepaid monetary credit. -
`custom`: teacher-defined amount or formula with explicit inputs. -
`manual`: amount entered for a specific charge.

A plan can be composite. Example: fixed monthly base + hourly overage.
Another example: per-session fee + material fee. Every component has an
explicit applicability condition and stacking behavior.

### 5.2 No accidental stacking

- Multiple components may coexist.
- Each component must declare whether it adds a charge, consumes
  entitlement, discounts another component, or is informational.
- The system must not add monthly fixed tuition and per-session
  charges for the same coverage unless the teacher explicitly
  configured both.
- A pricing preview must show each component, calculation basis,
  quantity, unit rate, discounts and final amount.
- Conflicting or ambiguous configurations require teacher
  confirmation; do not guess.

### 5.3 Calculation examples

Hourly: `raw_amount = billable_minutes × hourly_rate_per_minute` If rate
is defined per hour, use exact rational arithmetic and a configured
rounding rule at the final currency boundary.

Per-session: `raw_amount = fixed_session_amount × applicable_quantity`

Monthly: `period_charge = fixed_amount` for the configured billing
period. The period may be calendar month, anniversary-to-anniversary,
fixed custom dates or another explicit period rule. Do not assume every
month is four weeks.

Package: - Package creation grants an entitlement quantity (sessions,
minutes or stored value). - Session completion consumes entitlement
according to explicit consumption policy. - Package expiration, rollover
and refunds are configurable. - Package purchase is a payment/credit
event and entitlement grant, not a normal session charge. - A package
can coexist with cash charges for out-of-package time only if explicitly
configured.

### 5.4 Discounts and extras

- Fixed amount and percentage discounts.
- Effective dates and optional usage limits.
- Scope: plan, period, session, component or charge.
- Stacking policy explicitly set: stack, best-of, exclusive or
  sequential.
- Extra fees and surcharges are explicit components.
- Tax support is optional and disabled unless configured.
- Every calculation stores the exact inputs, rule versions,
  intermediate lines, rounding and final amount.

### 5.5 Manual overrides

Teacher can set an individual session charge to: - calculated amount, -
zero / waive, - full planned amount, - percentage of calculated
amount, - fixed amount, - custom line items, - no charge yet / review
later.

Manual override must not rewrite the base pricing plan or other
sessions.

## 6. Charge workflow

Use two stages: 1. Suggested charge: calculated by rules, not yet a
receivable. 2. Approved charge: teacher confirms the amount; this
creates a receivable ledger event.

Teacher may configure safe auto-approval for selected deterministic
rules, but this must be explicit, scoped and auditable.

A charge record includes: - tenant, student, class, enrollment, optional
session and billing period - amount in Rial - currency - status:
draft/suggested, approved, voided/reversed - calculation snapshot and
source rule versions - due date (optional) - approval actor/time -
idempotency key

No unapproved suggestion may appear as legally/financially confirmed
debt.

## 7. Payments and allocation

- Payment records represent money received.
- Payments are immutable after posting; correction uses
  reversal/refund.
- One payment can be allocated across many charges.
- One charge can be settled by many payments.
- Unallocated payment remains available credit.
- Allocation cannot exceed available payment amount or outstanding
  charge amount unless explicit overpayment credit handling is used.
- Payment method, reference, received timestamp, payer and notes are
  recorded.
- External references should be unique within provider/tenant where
  applicable.
- Payment receipt SMS is sent only after successful posting, not
  merely after opening a form.
- A payment can be recorded without allocating it immediately.
- An approved ordinary refund becomes internal customer credit owned by the
  student. Allocated amounts debit the source charge's revenue account and
  credit customer credit; unapplied amounts do not create a second liability.
  Refund journals never debit received funds and do not represent external
  cash settlement. External settlement is a separate manually reported event.

## 8. Ledger and balances

Use append-only ledger entries with clear direction and event type.
Never derive financial truth from booleans such as `paid=true`.

Separate projections: - outstanding receivable (approved charges less
allocations and reversals) - unallocated payment credit - net account
balance (clearly define sign convention) - package session balance -
package minute balance - stored-value balance - forecasted future
charges

Corrections are reversal/adjustment entries linked to original records.
Do not hard-delete posted ledger events.

Use database transactions and row-level locking when posting charges,
payments, allocations, refunds or entitlement consumption.

## 9. Package and monthly semantics

A package can be: - N sessions - N minutes/hours - monetary stored
value - a combination of entitlements

Package policy specifies: - start date / activation trigger - expiry
date or no expiry - rollover behavior - whether cancelled/no-show
sessions consume credit - whether partial sessions consume actual or
planned minutes - whether unused value is refundable - consumption order
when multiple active packages exist (oldest-first, selected package,
expiry-first or teacher choice)

Monthly tuition policy specifies: - period definition - charge date /
due date - proration on start/end mid-period (none, daily,
session-based, custom) - holidays and missed sessions treatment -
whether tuition covers a reserved slot, actual delivered time or a
custom entitlement - carryover/credit policy - whether additional
sessions are charged separately

Monthly fixed tuition must not be inferred from four weekly sessions.

### 9.1 Milestone 6 package and finance policy

- Recording a payment alone never grants a package entitlement.
- A payment without a student owner cannot fund a package purchase; funded
  package credit must remain owned by the package's student.
- A package purchase records the pricing-version/component snapshot, payment
  reference, purchased quantity, and explicit expiry date when supplied.
- V1 package balances do not roll over. When several grants are available,
  consumption uses the oldest expiring grant first.
- Consumption and restoration are append-only entitlement movements. A
  restoration is an explicit audited reversal and cannot create a negative
  historical movement.
- A package refund can reverse only unused entitlement; consumed quantity must
  be restored or the refund is rejected by the financial service.

## 10. Forecast engine

Forecast is a read model/simulation, not a ledger posting.

Inputs: - current entitlements and stored-value credit - approved
charges and payments - future scheduled sessions - effective pricing and
policy versions - expected attendance assumptions - upcoming
holidays/exceptions - package consumption rules - monthly billing
dates - optional teacher scenario overrides

Outputs: - expected remaining sessions - expected remaining minutes -
expected stored value - forecast exhaustion date/time - next expected
charge date/amount - current confirmed debt and due dates (separate from
forecast) - explanation of assumptions and last-calculated timestamp

Rules: - Recompute or invalidate forecasts after relevant events. -
Label forecasts as estimates. - Do not send an SMS based solely on a
stale forecast. - Before an automated "credit nearly exhausted" SMS,
revalidate current entitlement and future schedule. - If no future
schedule exists, show "cannot estimate" rather than inventing a date. -
If billing method is monthly, forecast the next billing date from period
rules, not session-count arithmetic. - Allow the teacher to override the
predicted date/amount for a one-off reminder without changing the
pricing plan.

## 11. Cancellation and rescheduling

Cancellation fee is a separate financial decision: - no charge - full
planned amount - percentage - fixed amount - custom amount/lines - defer
decision

Record who cancelled, when, reason and notice period if known. Policy
may suggest a result, but teacher can override it.

Rescheduled session must not be counted as both a cancelled billable
session and a replacement delivered session unless teacher explicitly
approves both charges.

## 12. Date, time and money

- Store instants as UTC `timestamptz`.
- Store local timezone as an IANA identifier (e.g. `Asia/Tehran`).
- Store recurring wall-clock time and weekday separately from UTC
  occurrence instants.
- Use deterministic DST ambiguity/nonexistence handling and document
  it in implementation.
- Use PostgreSQL `date` for all-day calendar dates.
- Persian calendar is converted at API/UI boundary; never store Jalali
  dates as free-form strings.
- Store money as integer Rial, never float.
- Store the denomination used for user input/display where necessary;
  convert Toman to Rial explicitly (1 Toman = 10 Rial).
- Rounding policy is explicit and applied once at defined calculation
  boundaries.
