# ClassCo Scheduling and Recurrence Specification

## Canonical concepts

A schedule version is a rule. A slot is a weekly wall-clock definition. An occurrence is a generated planned instance. A session is the operational record. An exception changes an occurrence without erasing its history.

## Identity and generation

A recurring occurrence has a unique identity composed of tenant, schedule version, slot, local occurrence date, and recurrence sequence. One-off and replacement sessions have explicit UUID identities and source links. Generation is idempotent for a version and date range.

Generation creates only within a configured rolling horizon. It never regenerates finalized history or silently overwrites future sessions that have attendance, charges, payments, or messages.

## Effective dates

Schedule versions use an inclusive `effective_from` local date and an exclusive `effective_until` local date when present. Versions for one class may not overlap. Changes to unstarted future sessions require an impact preview and explicit confirmation.

## Local time and UTC

Recurring rules store weekday, local start time, duration, and IANA timezone. Each occurrence stores the resolved UTC start/end and the timezone resolution metadata. Planned and actual durations are separate.

DST behavior remains a product-owner decision. The recommended default is to reject nonexistent local times and require explicit handling of ambiguous repeated times.

## Exceptions and rescheduling

Supported exceptions are skip, move, replace, shorten, extend, and custom. The original occurrence remains queryable. A replacement links to the original. A reschedule cannot silently produce two billable deliveries.

## Overlaps

Overlap detection is advisory. The API returns conflict details and requires an explicit audited override to save a legitimate overlap. Cancelled sessions do not block a new session unless the teacher chooses to retain the conflict warning.

## Holidays

Holidays are represented as explicit teacher/class exceptions. Automatic holiday calendars require configuration and approval; no national holiday behavior is inferred.

## Session transitions

Session outcome and financial treatment are separate. Finalization records attendance, actual duration or direct delivered duration, policy snapshots, and audit data. Reopening a financially finalized session requires an explicit correction command.

## Acceptance examples

- Generating Ariel's Sunday through Thursday schedule twice creates one occurrence per slot/date.
- Changing the hourly rate next month does not alter earlier session snapshots.
- Moving Ariel's Thursday session preserves the original planned occurrence and creates a linked replacement.
- A 90-minute actual duration is not silently treated as a full 180-minute delivery.
