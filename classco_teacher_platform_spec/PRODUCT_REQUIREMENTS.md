# Product Requirements --- Teacher-First Class Management

## 1. Product vision

Build a professional management workspace for independent teachers and
tutors. It replaces paper notebooks, spreadsheets, mental arithmetic and
fragmented messaging with one reliable source of truth for students,
private classes, schedules, sessions, tuition, payments, forecasts and
communication.

The teacher is not expected to adapt their teaching or commercial
arrangements to the software. The product adapts to the teacher's rules.

## 2. Target user and tenancy

-   V1 user: an independent teacher.
-   One authenticated account owns one isolated teacher workspace
    (tenant).
-   No student/family login is required in V1.
-   Students are records managed by the teacher; SMS is the
    communication channel.
-   A teacher can create as many students and private classes as product
    policy allows. Do not introduce artificial per-account caps in
    domain logic.
-   Every tenant-owned record must be inaccessible to every other
    tenant.

## 3. V1 scope

### Included

-   Teacher account, authentication, profile and preferences.
-   Student directory and detailed student profiles.
-   Private one-to-one classes.
-   A student may have multiple independent classes with the same
    teacher.
-   Explicit class enrollment relation, one active enrollment per
    private class in V1.
-   Flexible recurring weekly schedules and one-off sessions.
-   Calendar: day, week and month.
-   Schedule exceptions, rescheduling, replacement sessions and
    holidays.
-   Planned and actual session times/durations.
-   Attendance, cancellation, absence, partial delivery and teacher
    notes.
-   Per-hour, per-session, monthly, package, custom and manually
    overridden pricing.
-   Pricing components and discounts with explicit stacking rules.
-   Cancellation and shortened-session financial decisions.
-   Payment records, partial payments, allocations, refunds, credits,
    debt and adjustments.
-   Separate financial balance, package/session/time credit and
    forecast.
-   Forecasts for expected exhaustion / next payment based on planned
    future sessions.
-   Manual and automated SMS, templates, triggers, delivery history and
    opt-outs.
-   Reports, exports and audit history.
-   Persian calendar UI, Persian/English-ready architecture,
    configurable timezone and currency display.

### Explicitly excluded from V1

-   Group-class user experience and multi-student session attendance.
-   Student/parent portal and student self-service login.
-   Online booking and public teacher marketplace.
-   Video conferencing.
-   Payroll, multi-teacher organizations and branch management.
-   Automated online payment collection unless separately approved.
-   AI-generated educational evaluation.

The database must not make these future capabilities impossible. Do not
implement them prematurely.

## 4. Core product modules

### 4.1 Teacher workspace

-   Profile, display name, phone, timezone, locale, calendar preference
    and currency display preference.
-   Default working hours and notification preferences.
-   Defaults are conveniences, not mandatory constraints.

### 4.2 Students

-   Name (required); phone, alternate contact, payer/guardian contact,
    date of birth, notes and tags (optional).
-   Status: active, paused, archived.
-   Multiple classes per student.
-   Search, filtering, archive/restore.
-   Student history aggregates classes, sessions, financial activity and
    messages.
-   Deactivation must not delete financial or session history.

### 4.3 Private classes

-   Title/subject, student enrollment, start date, optional end date,
    location/mode, notes and status.
-   A class owns schedule rules, pricing assignments and default
    policies.
-   One student per active enrollment in V1.
-   Class can be paused or completed without deleting history.
-   Class-level defaults may be overridden at enrollment, schedule
    occurrence or individual session level where applicable.

### 4.4 Scheduling and calendar

-   Weekly recurring schedule with multiple independent slots and
    different durations.
-   Effective-dated schedule versions.
-   One-off sessions outside the recurring schedule.
-   Exceptions: skip, move, replace, shorten, extend, change location or
    time.
-   Generate concrete session records over a controlled rolling horizon;
    never regenerate or overwrite past sessions.
-   Editing a recurring rule must ask whether the change applies to
    future unstarted sessions only, and from what effective date.
-   Detect overlaps and warn; do not silently prohibit legitimate
    exceptions. Teacher can explicitly confirm an overlap.
-   Calendar must clearly distinguish planned, changed, completed and
    cancelled sessions.

### 4.5 Sessions

-   Planned start/end and actual start/end are separate.
-   Planned duration and actual delivered duration are separately
    derived/stored as appropriate.
-   Session outcome and attendance are separate from financial
    treatment.
-   Teacher can mark a session fully delivered, partially delivered,
    cancelled by either party, no-show, rescheduled, or another
    configurable outcome.
-   Teacher can set the charge for any session to calculated amount,
    zero, full, percentage, fixed amount or custom line items.
-   Every manual override records who, when, reason
    (optional/configurable) and prior value.
-   Session notes and learning notes are optional and fast to enter.

### 4.6 Pricing and tuition

All supported billing methods must be available to a teacher and must
not be mutually exclusive at the product level: - Hourly /
minute-based. - Per session. - Monthly fixed tuition. - Package of N
sessions. - Package of N hours/minutes. - Monetary prepaid credit. -
Custom agreement. - Manual amount for one session. - Hybrid/composite
plans, such as monthly base plus hourly extras, or session charge plus
materials fee.

The active plan for a class/enrollment can define defaults, but a
teacher can override a particular session or period. Explicit
composition and precedence rules prevent accidental double charging; the
system must never silently stack fees.

### 4.7 Payments and account

-   Record cash, bank transfer, card, online gateway or custom method.
-   Payment amount, date/time, reference, note and payer.
-   Partial payment and one payment allocated across multiple charges.
-   One charge can be paid by multiple payments.
-   Unallocated payment can remain as account credit.
-   Refunds and reversals preserve history.
-   Teacher may record a payment without linking it to a specific
    session.
-   Manual adjustment and discount are explicit ledger events.
-   Show due, overdue, paid, credit and unallocated funds separately.

### 4.8 Forecasting

For each class/enrollment, show: - Remaining package sessions,
minutes/hours and/or monetary credit. - Current outstanding debt. -
Forecast date/time when package or credit will be exhausted under
current future schedule. - Estimated next payment date and amount. -
Forecast basis and assumptions. - Alternative forecast when upcoming
sessions are included/excluded or cancelled. - Confidence/quality
indicator where data is incomplete.

Forecast is not a posted charge, invoice or guaranteed due date. It is a
projection. Only approved charges create receivables.

### 4.9 SMS

-   Manual one-to-one messages.
-   Template-based reminders and confirmations.
-   Automatic triggers for schedule changes, cancellations, charge
    approval, payment receipt, package top-up and approaching
    exhaustion.
-   Per-trigger enable/disable, timing, recipient and template.
-   Preview and confirmation controls.
-   Delivery status, retry state and provider reference.
-   Avoid duplicate sends through idempotency.
-   Respect opt-out and applicable messaging rules.

### 4.10 Reports

-   Teaching hours planned vs delivered.
-   Sessions by status and period.
-   Student/class history.
-   Revenue received vs charges issued vs outstanding receivables.
-   Package and credit usage.
-   Cancellations and waived charges.
-   SMS delivery outcomes.
-   Export CSV/XLSX/PDF where appropriate.

## 5. Primary user journeys

1.  Create student → create private class → define schedule →
    select/create pricing arrangement → preview upcoming sessions →
    activate.
2.  Open today's calendar → mark a session complete/partial/cancelled →
    record actual duration → review suggested charge → approve or
    override.
3.  Record payment → allocate to outstanding charges or leave as credit
    → update balance and forecast → optionally send receipt SMS.
4.  Change future schedule → preserve past sessions → review affected
    future sessions → confirm.
5.  Change price effective next month → preserve existing historical
    snapshots → calculate future sessions using new price.
6.  View student account → see charge history, payments, remaining
    package credit, debt and forecast without mixing them into one
    ambiguous balance.
7.  Send reminder → preview exact recipient and message → send → inspect
    delivery result.

## 6. UX principles

-   Fast common actions: mark attendance, record payment, cancel/move
    session, send SMS.
-   No long mandatory forms for routine session completion.
-   Defaults should reduce work but always be editable.
-   Show calculation breakdown before approval.
-   Clearly label planned vs actual vs calculated vs teacher-approved vs
    paid values.
-   Use undo/void flows where safe; never silently erase financial
    history.
-   Mobile-first calendar and session actions; desktop supports dense
    management and reports.
-   Persian RTL is a first-class experience, not a late styling pass.
-   Avoid modal-heavy workflows; use quick actions and detail drawers
    where appropriate.
-   Make warnings informative, not punitive.

## 7. Product acceptance criteria

-   Teacher can configure a different schedule, duration, price and
    cancellation treatment for every class.
-   Teacher can override one individual session without changing other
    sessions or future defaults.
-   Teacher can mix hourly, per-session, monthly, package and custom
    arrangements across different classes and periods.
-   A partial session can have a custom charge independent of actual
    duration.
-   Payment does not automatically imply a package top-up unless
    explicitly configured or selected.
-   A package top-up does not erase debt or alter prior payments.
-   Forecast changes when schedule, session outcome, credit, payment or
    pricing changes.
-   Historical charges remain unchanged when future pricing changes.
-   No cross-teacher data access is possible.
-   All financial corrections are traceable.
