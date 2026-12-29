# Messaging and Automation Specification

## 1. Goals

SMS is a communication tool connected to domain events. It must not be a
source of financial truth. A message being sent does not mean a payment
was made or a session changed.

## 2. Provider abstraction

Define an `SmsProvider` interface: - send(recipient, body,
idempotency/reference) - query_status(provider_message_id) where
supported - parse_delivery_webhook(payload) where supported

Provider-specific credentials and payloads stay inside adapters. Select
the Iranian SMS provider during implementation after checking
sender-line type, templates, delivery reports, throughput, pricing and
legal requirements. Do not couple domain logic to one vendor.

## 3. Message lifecycle

Suggested states: - `draft` - `scheduled` - `queued` - `submitted` -
`delivered` - `failed` - `cancelled` - `unknown`

Provider acceptance is not the same as delivery. Preserve provider
events and timestamps. Do not mark delivered unless provider reports
delivery or a documented provider-specific equivalent.

## 4. Trigger catalogue

Manual: - teacher sends arbitrary message - teacher sends template to
one student

Domain events: - session created/changed/rescheduled - session
cancelled - session completed/partially completed (optional) - charge
approved - payment posted - refund posted - package granted/top-up
confirmed - package/credit approaching exhaustion - monthly billing
period approaching - charge due/overdue

Forecast-based triggers must revalidate current data immediately before
enqueueing.

## 5. Timing rules

For each automation: - trigger event - offset (before/after) - local
timezone - quiet hours - allowed weekdays - recipient selection -
conditions - template - deduplication window - enabled flag

If a scheduled session changes, cancel or supersede reminders for the
old occurrence and create the correct new reminder. Avoid duplicate
reminders after retries or schedule edits.

## 6. Template variables

Examples: - `student_name` - `teacher_name` - `class_name` -
`session_date` - `session_start` - `session_end` - `planned_duration` -
`actual_duration` - `charge_amount` - `amount_paid` -
`outstanding_amount` - `remaining_sessions` - `remaining_minutes` -
`estimated_exhaustion_date` - `next_payment_date` - `payment_reference`

Variables must be typed, escaped and validated. Unknown variables
prevent activation. Preview uses realistic sample values and highlights
missing data.

## 7. Core message examples (Persian copy is configurable)

-   Upcoming session reminder.
-   Schedule changed.
-   Session cancelled.
-   New charge approved / tuition due.
-   Payment received.
-   Package topped up with N sessions or N hours.
-   Remaining credit is low.
-   Current outstanding amount.
-   Custom teacher message.

Never send a "payment received" message based only on a teacher opening
a payment form. Send after successful payment posting.

## 8. Outbox and reliability

-   Business transaction writes an outbound-message intent to an outbox.
-   Worker claims intent and sends after commit.
-   Each message has a tenant-scoped idempotency key.
-   Retry transient provider errors; do not retry permanent
    invalid-number/blocked errors endlessly.
-   Use bounded exponential backoff and jitter.
-   Persist provider response metadata after redaction.
-   Webhook processing is authenticated, idempotent and replay-safe.
-   Failed messages are visible and manually retryable when safe.

## 9. Privacy and abuse prevention

-   Teacher must confirm recipient and content for manual messages.
-   Rate-limit per teacher and globally.
-   Validate recipient phone numbers.
-   Prevent arbitrary unauthenticated send endpoints.
-   Keep an audit record of sender, recipient, template, trigger and
    status.
-   Do not log full message body or unnecessary personal information.
-   Provide opt-out/suppression handling appropriate to local law and
    provider rules.
-   Separate transactional reminders from promotional messaging.

## 10. Automation safety

-   Default automations are off until configured/confirmed.
-   Preview impact before enabling bulk or recurring rules.
-   Deduplicate by event + rule + recipient + intended send time.
-   A stale forecast must not trigger a message.
-   Before sending a due reminder, verify the charge is still
    outstanding and not reversed/paid.
-   If a payment arrives after reminder scheduling but before send,
    cancel the reminder.
-   Never imply that a forecast is an approved invoice.
