# Classco Packages and Entitlements

This document is canonical for service-credit behavior. Monetary accounting remains in `FINANCIAL_LEDGER_SPECIFICATION.md`.

## Entitlement types

- sessions: integer billable session units;
- minutes: integer service minutes;
- stored_value: integer Rial service credit.

Each account records grants and movements. A cached balance is a projection, never the only source of truth.

## Movements

`grant`, `consume`, `restore`, `expire`, `adjust`, and `reverse` are append-only. Every movement records policy version, source, actor, quantity, unit, effective time, and reason where applicable.

## Package policy

A package policy must explicitly define activation, expiry, rollover, refundability, cancellation consumption, partial-session consumption, consumption order, and overdraft behavior. These are product-owner decisions and are not silently defaulted by the foundation.

## Purchase

A package purchase is an explicit command. Payment, entitlement grant, audit, and idempotency behavior are linked. Recording a generic payment does not grant a package unless an approved product rule says so.

A payment linked to a package purchase must identify the same student as the
purchase. An unassigned payment cannot fund student-owned customer credit.

## Acceptance

Money balances never appear as session or minute quantities. Repeating a consume command is idempotent. A correction restores or reverses the original movement rather than editing it.
