# Testing Strategy

## 1. Testing layers

- Domain unit tests: pure pricing, policy resolution, forecasting and
  state transitions.
- Repository/integration tests: PostgreSQL constraints, transactions,
  locks and tenant scoping.
- API tests: auth, validation, error mapping and response contracts.
- Contract tests: frontend/API schema compatibility.
- End-to-end tests: teacher workflows in browser.
- Worker/provider tests: outbox, retries, webhook idempotency and SMS
  adapter behavior.
- Security tests: cross-tenant access, IDOR, CSRF, rate limits and
  data leakage.

## 2. Golden pricing scenarios

At minimum create deterministic test vectors for: 1. Hourly class: 180
minutes × 680,000 Toman/hour = 2,040,000 Toman. 2. Partial delivery:
planned 180 minutes, delivered 90; charge by delivered duration. 3. Same
partial delivery; charge full planned duration. 4. Same partial
delivery; waive remaining 90 minutes. 5. Per-session fixed price despite
variable session duration. 6. Monthly fixed tuition across a month with
five occurrences; no hidden four-session assumption. 7. Monthly tuition
with mid-period start under each proration policy. 8. Package of 10
sessions; consume one completed session. 9. Package of 10 sessions;
cancellation consumes zero. 10. Package policy where late cancellation
consumes one session. 11. Minute package; consume actual delivered
minutes. 12. Hybrid monthly base plus explicitly configured hourly
overage. 13. Discount stacking: exclusive, best-of and sequential. 14.
Rounding boundary for hourly/minute calculation. 15. Price change
effective next month; historical session charge remains unchanged. 16.
Manual zero/fixed/percentage override on one session only. 17. Ambiguous
overlapping components must require resolution.

## 3. Student/class/schedule scenarios

- One student has multiple classes.
- One class has exactly one active enrollment in V1.
- A class can have no recurring schedule and ad-hoc sessions.
- Different weekdays have different times/durations.
- Multiple slots on the same day.
- Edit future schedule; historical sessions unchanged.
- Generate same date range twice; no duplicates.
- Skip, move, replace, shorten and extend occurrence.
- Timezone and DST ambiguous/nonexistent local times.
- Overlap warning and teacher-confirmed override.
- Spring-forward nonexistent times shift by the exact gap and generate one
  occurrence.
- Fall-back ambiguous times choose the first chronological instant and
  generate one occurrence.
- Same-day sessions are accepted; equal, earlier, or midnight-crossing
  local ends are rejected, including reschedules and duration changes.
- UTC date changes without a local midnight crossing remain valid.
- Concurrent generation is idempotent and concurrent conflict writes are
  serialized per tenant.
- Archived student retains history.

## 4. Finance scenarios

- Payment fully settles one charge.
- Partial payment leaves correct remainder.
- One payment allocates across multiple charges.
- Multiple payments settle one charge.
- Overpayment becomes unallocated credit.
- Refund reverses correct amount.
- Adjustment creates traceable ledger movement.
- Charge approval is idempotent.
- Concurrent allocation cannot over-allocate.
- Posted payment/ledger entry cannot be edited or deleted.
- Payment recorded without allocation.
- Package grant is distinct from payment and charge.
- Entitlement consumption and restoration are traceable.

## 5. Forecast scenarios

- Session package exhaustion date.
- Minute package exhaustion after partial sessions.
- Stored-value exhaustion with variable prices.
- Monthly next due date.
- Schedule exception changes forecast.
- Payment/top-up changes forecast.
- No future schedule returns unknown.
- Forecast never creates charge/ledger entry.
- Stale forecast is rejected for automated SMS.
- Teacher scenario override changes projection only.

## 6. SMS scenarios

- Manual SMS to authorized student.
- Template unknown variable rejected.
- Duplicate event does not duplicate SMS.
- Provider timeout retries safely.
- Permanent invalid recipient does not retry forever.
- Delivery webhook duplicate is idempotent.
- Payment posted before due reminder cancels reminder.
- Charge reversed before send cancels reminder.
- Schedule moved supersedes old reminder.
- Teacher opt-out/quiet hours respected.
- Provider credentials and full message body absent from logs.

## 7. Security and tenancy

- Teacher A cannot read/update/delete Teacher B's student, class,
  session, charge, payment, template or message.
- Cross-tenant foreign-key insertion fails.
- Client-supplied teacher_id is ignored/rejected.
- Unauthenticated API access fails.
- Session revocation takes effect.
- CSRF protection tested for cookie-authenticated mutations.
- Login and SMS endpoints rate-limited.
- No secret/token/phone leakage in logs or error responses.
- SQL injection and mass-assignment tests.
- Archive/delete cannot cascade away financial history.

## 8. End-to-end critical journey

1.  Teacher logs in.
2.  Creates Ariel Zarei.
3.  Creates a private language class.
4.  Defines Sunday 16:30--19:30, Monday 15:00--17:00, Tuesday
    15:30--17:30, Thursday 12:00--15:00 in teacher timezone.
5.  Sets hourly rate 680,000 Toman.
6.  Generates upcoming occurrences.
7.  Opens a Thursday occurrence and records 90 minutes delivered out of
    180 planned.
8.  Chooses to charge delivered time only; preview is 1,020,000 Toman.
9.  Approves charge.
10. Records partial payment.
11. Reviews outstanding debt and forecast.
12. Sends payment/remaining-balance SMS.
13. Changes hourly rate effective next month.
14. Confirms historical charge and payment remain unchanged.

This is a core acceptance journey and should run in CI when browser
infrastructure is available.
