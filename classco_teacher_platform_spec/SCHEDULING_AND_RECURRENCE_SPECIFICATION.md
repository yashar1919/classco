# Classco Scheduling and Recurrence Specification

## Canonical concepts

A schedule version is a rule. A slot is a weekly wall-clock definition. An occurrence is a generated planned instance. A session is the operational record. An exception changes an occurrence without erasing its history.

## Identity and generation

A recurring occurrence has a unique identity composed of tenant, schedule version, slot, local occurrence date, and recurrence sequence. One-off and replacement sessions have explicit UUID identities and source links. Generation is idempotent for a version and date range.

Generation creates only within the requested window, which is capped at 367
calendar days in V1. A tenant/system rolling-horizon setting is not yet
specified, so V1 does not invent a configurable horizon. Generation never
regenerates finalized history or silently overwrites future sessions that have
attendance, charges, payments, or messages.

## Effective dates

Schedule versions use an inclusive `effective_from` local date and an exclusive `effective_until` local date when present. Versions for one class may not overlap. Changes to unstarted future sessions require an impact preview and explicit confirmation.

## Local time and UTC

Recurring rules store weekday, local start time, duration, and IANA timezone. Each occurrence stores the resolved UTC start/end and the timezone resolution metadata. Planned and actual durations are separate.

DST behavior is deterministic. A nonexistent local time during spring-forward
is shifted forward by the exact DST gap for that occurrence only. An ambiguous
local time during fall-back chooses the first chronological instant. Exactly one
occurrence is generated in either case. The original local wall-clock value,
resolved local value, UTC instant, offset and policy are stored as resolution
metadata; the recurring rule is never rewritten.

V1 explicitly rejects zero-duration and overnight local sessions. The local end
time must be strictly after the local start time on the same local calendar
date. A UTC date boundary caused by timezone conversion is not an overnight
session.

## Exceptions and rescheduling

Supported exceptions are skip, move, replace, shorten, extend, and custom. The original occurrence remains queryable. A replacement links to the original. A reschedule cannot silently produce two billable deliveries.

## Overlaps

Overlap detection is advisory. The API returns conflict details and requires an explicit audited override to save a legitimate overlap. Cancelled sessions do not block a new session unless the teacher chooses to retain the conflict warning.

## Holidays

Holidays are represented as explicit teacher/class exceptions. Automatic holiday calendars require configuration and approval; no national holiday behavior is inferred.

## Session transitions

Milestone 4 implements planned occurrence states `scheduled`, `rescheduled`
and `cancelled`; attendance, actual duration and financial treatment remain
later milestones. A reschedule or duration change preserves the original
occurrence, records an exception, and creates one linked replacement.

Overlap detection is advisory. Scheduling writes serialize on a tenant
transaction lock, inspect half-open intervals `[start, end)`, and require an
explicit conflict confirmation to persist a legitimate overlap. Cancelled and
rescheduled originals do not block new occurrences.

## Acceptance examples

- Generating Ariel's Sunday through Thursday schedule twice creates one occurrence per slot/date.
- Changing the hourly rate next month does not alter earlier session snapshots.
- Moving Ariel's Thursday session preserves the original planned occurrence and creates a linked replacement.
- A 90-minute actual duration is not silently treated as a full 180-minute delivery.
