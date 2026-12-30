# Domain Model

## 1. Bounded contexts / modules

- Identity: user account, credentials, sessions and recovery.
- Teacher Workspace: teacher profile, preferences and tenant boundary.
- Students: student records and contacts.
- Classes: private class definition and enrollment.
- Scheduling: recurring schedule versions, exceptions and occurrence
  generation.
- Sessions: session lifecycle, attendance, actual duration and notes.
- Pricing: plans, components, effective assignments, discounts and
  calculation snapshots.
- Billing: suggested/approved charges and billing periods.
- Finance: payments, allocations, ledger, refunds, adjustments and
  balance projections.
- Entitlements: package grants, consumption and remaining quantity.
- Forecasting: future projections, scenario assumptions and forecast
  snapshots.
- Messaging: templates, triggers, outbound messages and provider
  delivery.
- Reporting: read-optimized queries and exports.
- Audit: append-only domain/security audit events.

## 2. Core relationships

- UserAccount 1 --- 1 TeacherProfile.
- TeacherProfile 1 --- many Students.
- TeacherProfile 1 --- many Classes.
- Class 1 --- many ClassEnrollments over time.
- Student 1 --- many ClassEnrollments.
- V1 invariant: each active private class has exactly one active
  enrollment.
- Class 1 --- many ScheduleVersions.
- ScheduleVersion 1 --- many ScheduleSlots.
- Class/Enrollment 1 --- many Sessions.
- Session 0..1 --- SessionAttendance (V1 one student).
- Session 0..many SessionNotes.
- PricingPlan 1 --- many PricingComponents.
- PricingPlanAssignment belongs to class or enrollment and has
  effective dates.
- Session 0..many ChargeSuggestions/Charges.
- Charge 1 --- many PaymentAllocations.
- Payment 1 --- many PaymentAllocations.
- Payment/Charge/Refund/Adjustment/Entitlement events produce ledger
  or entitlement movements.
- FinancialJournal 1 --- many FinancialJournalLines; posted journals are
  balanced and immutable.
- EntitlementAccount 1 --- many EntitlementGrants and
  EntitlementMovements; entitlement movements are separate from money.
- SMS messages can reference student, class, session, charge, payment
  or forecast trigger.

## 3. Important modeling decisions

### Student is not a class

Student identity and contact information must not contain schedule,
tuition plan or generated session list.

### Class is not a schedule

A class can exist without a recurring schedule; it may have ad-hoc
sessions. Schedule versions define future expectations.

### Schedule is not a session

A recurring rule creates concrete occurrences. Once created, an
occurrence is an independent historical object.

### Enrollment is explicit

Even though V1 is one-to-one, enrollment separates the student-class
relationship and holds effective-dated student-specific settings. It is
the future extension seam for group classes.

### Pricing plan is not a charge

A plan defines rules. A charge is a financial claim for a particular
period/session. A payment is received money.

### Package is not payment

Payment is a cash event. Entitlement grant is a service-credit event.
They may be linked, but neither should be inferred blindly from the
other.

### Forecast is not debt

Forecasts are projections and must not be posted to the ledger.

### Finance and entitlement lifecycle

Approved charges post a receivable journal exactly once. Payments first
create unapplied customer credit; allocations transfer that credit to
receivables. Refunds and corrections create compensating journals rather
than mutating posted records. Explicit package purchases create immutable
pricing snapshots and entitlement grants; payment records alone do not grant
service credit.

## 4. Effective dating and snapshots

For all mutable business rules (schedule, price, cancellation policy,
monthly period rule, package policy): - Keep versions or effective-dated
assignments. - Never mutate the historical version used by a finalized
session/charge. - Snapshot the resolved values onto the generated
session and charge. - Changes apply prospectively from an explicit
effective date. - Backdated corrections require an explicit privileged
correction workflow, reason and audit record.

## 5. Extensibility to group classes

Do not implement group behavior in V1. Preserve these structural
choices: - Class-to-student is many-to-many through ClassEnrollment. -
SessionAttendance references enrollment, not a student field directly. -
Charges and entitlements can reference enrollment. - A class session can
later have multiple attendance records. - V1 database/application
validation enforces one active enrollment per private class. - Future
group support removes/changes that business constraint through a
reviewed migration; it does not require redesigning student, session or
payment identity.

## 6. Milestone 3 and 4 implementation boundary

- Students use `active`, `paused`, and `archived` statuses.
- Classes use `active`, `paused`, `completed`, and `archived` statuses.
- Student and class archival is non-destructive; enrollment rows are retained.
- Archiving does not automatically change enrollment status.
- Milestone 4 adds recurring schedule versions, slots, planned occurrences,
  exceptions and replacements.
- Planned occurrence states are `scheduled`, `rescheduled`, and `cancelled`;
  attendance, actual delivery, pricing, billing, finance, packages,
  messaging, and reports remain outside Milestone 4.
- Schedule versions and slots are preserved; generated occurrences retain the
  source version and local recurrence identity.
- V1 rejects overnight local sessions and applies deterministic DST resolution:
  shift forward by the exact gap for nonexistent times and choose the first
  chronological instant for ambiguous times.
