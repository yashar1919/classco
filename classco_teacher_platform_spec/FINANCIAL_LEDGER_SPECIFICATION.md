# Classco Financial Ledger Specification

## Purpose

This document is canonical for monetary accounting. Entitlements are specified separately because sessions and minutes are not money.

## Monetary model

Money is integer Rial. A posted journal has one or more lines and balanced debit and credit totals. Journals are immutable.

Minimum operational accounts:

- receivable: approved amount owed;
- received_funds: money posted by the teacher;
- customer_credit: unapplied payment available to the student;
- discount: approved reduction in a charge;
- refund: money returned;
- adjustment: approved manual correction.

The system is not a statutory tax or revenue-recognition ledger in V1.

## Charge lifecycle

1. Pricing engine creates a deterministic suggestion.
2. Teacher approves, overrides, waives, or defers it.
3. Approval creates an immutable charge and receivable journal.
4. Corrections create adjustment or reversal journals.
5. A charge is settled by allocations, credit, waiver, reversal, or a combination.

Suggestions never affect confirmed debt.

## Payments and allocations

A posted payment is immutable and creates received-funds and customer-credit journal lines. Allocation transfers customer credit to receivable. A payment may be allocated to many charges and a charge may have many payments. Allocation is transactional and cannot exceed available payment credit or charge remainder.

Unallocated payment is visible as monetary credit. Package/session/minute credit is not monetary credit.

## Refunds and reversals

A refund creates a linked reversing journal. Existing payments, allocations, and journals are not edited. A refund may require allocation reversal before funds are returned. Partial refunds preserve the remaining payment history.

## Discounts, waivers, and adjustments

Calculation discounts are stored in the charge snapshot. A post-approval waiver or adjustment is a separate auditable event linked to the affected charge. Negative payments are not used as a substitute for corrections.

## Packages and entitlements

Package purchase, grant, consumption, restoration, expiration, and adjustment are entitlement events. A payment does not grant an entitlement unless an explicit package-purchase operation or approved business rule says so. Pending package behavior is recorded in the architecture decision register and must not be silently selected.

## Reconciliation

Required projections include:

- approved receivables less allocations and reversals;
- unapplied monetary credit;
- posted/refunded payment totals;
- entitlement balances by type;
- forecasted future charges, clearly excluded from debt.

Every projection must be rebuildable from journals, charge records, payment records, allocation records, and entitlement movements. Reconciliation reports identify source events and differences.

## Ariel example

Ariel's schedule is Sunday 3h, Monday 2h, Tuesday 2h, and Thursday 3h. At 680,000 Toman/hour:

- 3h = 2,040,000 Toman = 20,400,000 Rial;
- 2h = 1,360,000 Toman = 13,600,000 Rial;
- 90 minutes = 1,020,000 Toman = 10,200,000 Rial.

A 90-minute delivery can be charged at 10,200,000 Rial, the planned full amount, zero, a fixed amount, or another explicit line-item amount according to the teacher-approved treatment. The selected treatment and calculation snapshot are immutable after approval.

## Required entities

`charges`, `charge_lines`, `charge_suggestions`, `payments`, `payment_allocations`, `refunds`, `account_adjustments`, `financial_journals`, `financial_journal_lines`, `entitlement_accounts`, `entitlement_grants`, and `entitlement_movements`.

All tenant-owned records use composite tenant-safe foreign keys. Posted records use restrictive deletes.
