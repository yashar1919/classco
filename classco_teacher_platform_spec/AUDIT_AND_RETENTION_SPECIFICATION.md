# ClassCo Audit, Retention, and Recovery Specification

## Audit events

Audit events are append-only and include tenant, actor or service identity, action, entity type and ID, request ID, reason when applicable, timestamp, and redacted before/after summaries. Audit events cover authentication, authorization changes, schedule changes, session finalization, pricing changes, charge approval, payments, refunds, adjustments, entitlement changes, automation changes, and outbound messages.

Audit data never contains passwords, tokens, secrets, or full unnecessary SMS content.

## Immutability

Posted financial journals, approved charges, posted payments, refunds, entitlement movements, and audit events cannot be updated or deleted by normal application roles. Corrections create linked events.

## Archival

Students and classes may be archived without deleting sessions, financial records, entitlement movements, messages, or audits. Operational projections are rebuildable from canonical records.

## Retention pending approval

Financial, audit, message, application-log, and personal-contact retention periods are product and legal decisions. Until approved, no destructive retention job is implemented. Recommended policy is to retain financial and audit records longer than operational logs and to minimize message payload retention.

## Backups and recovery

Production operations must provide encrypted automated PostgreSQL backups, point-in-time recovery where available, documented recovery objectives, restore drills, and migration rehearsal. Backup credentials are separate from application credentials.

## Acceptance

- A test restore produces a usable database.
- Archiving a student preserves financial and session history.
- A refund or correction links to the original event.
- Retention jobs cannot delete canonical financial history without an approved policy.
