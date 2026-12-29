# Frontend Architecture --- Next.js Teacher Workspace

## 1. Stack

- Next.js App Router.
- TypeScript strict mode.
- Tailwind CSS and shadcn/ui (or the established Classco design
  system).
- TanStack Query for server state if consistent with existing code.
- React Hook Form + Zod for forms.
- Typed API client generated from or validated against OpenAPI where
  practical.
- Persian RTL and Jalali calendar support as first-class requirements.

The frontend will be implemented after the backend contract is stable.
Build new shell and localization foundations from this specification;
do not assume existing components, identity behavior, or domain models.

## 2. Navigation map

- Dashboard
- Calendar
- Students
- Classes
- Finance
- Messages
- Reports
- Settings

Student detail tabs: - Overview - Classes - Sessions - Financial
account - Messages - Notes / learning history

Class detail tabs: - Overview - Schedule - Sessions - Pricing &
policies - Financial summary - Notes

## 3. Dashboard

Show actionable information: - Today's sessions. - Sessions needing
completion/charge review. - Payments received recently. - Outstanding
approved charges. - Students approaching package/credit exhaustion. -
Upcoming payment forecasts. - SMS failures requiring attention.

Keep confirmed debt visually distinct from projected future charges.

## 4. Calendar

- Day/week/month views.
- Persian calendar display with correct timezone.
- Color/labels distinguish planned, completed, partial, cancelled and
  rescheduled.
- Quick actions from event: complete, partial, cancel, move, note,
  charge preview.
- Overlap warnings with explicit teacher override.
- Do not let drag-and-drop silently mutate financial/session history.
- Editing recurring schedule opens scope choice: this occurrence,
  future occurrences from date, or create a new version.

## 5. Session completion UX

Fast path: 1. Open session. 2. Choose outcome. 3. Enter actual duration
or actual start/end. 4. Review suggested charge. 5. Approve, override,
waive or defer. 6. Optionally add note and send SMS.

The charge breakdown must show planned duration, delivered duration,
pricing basis, cancellation treatment, discounts and final suggested
amount. Never hide the calculation behind a single total.

## 6. Flexible pricing editor

Use a component-based builder: - Add pricing component. - Choose
component type. - Define amount/rate and unit. - Define
coverage/applicability. - Define stacking behavior. - Define effective
dates. - Preview examples. - Assign to class/enrollment. - Override one
session without changing the plan.

Do not create a mutually exclusive radio group where choosing hourly
disables package/monthly configuration globally. A plan may have
multiple components. The UI should explain conflicts and require
explicit resolution.

## 7. Financial account UX

Separate sections: - Confirmed charges / receivables. - Payments
received. - Allocations. - Unallocated credit. - Refunds and
adjustments. - Package/session/minute entitlements. - Forecast.

Provide payment recording in a short workflow. Show allocation
suggestions but let teacher choose. Make overpayment treatment explicit.

## 8. SMS UX

- Templates with live variable preview.
- Manual compose with recipient confirmation.
- Automation rules with trigger, timing, recipient, conditions and
  template.
- Per-student/per-class opt-out or pause where supported.
- Message history with queued/sent/delivered/failed states.
- Show provider failure safely and offer retry where idempotent.

## 9. Forms and validation

- Client validation improves UX; backend remains authoritative.
- Currency input accepts Toman or Rial explicitly and displays
  denomination.
- No JavaScript floating-point money math.
- Date/time input must carry timezone context.
- Confirm destructive/archive actions.
- For schedule and pricing edits, show impact preview before applying.

## 10. Accessibility and responsive behavior

- Keyboard navigable.
- Clear focus states.
- Screen-reader labels.
- Touch-friendly controls.
- Calendar usable on narrow screens.
- Avoid dense desktop-only tables on mobile.
- RTL layout must be tested, including mixed Persian/Latin content and
  phone numbers.

## 11. State management

- Server state belongs in query/cache layer.
- Local UI state belongs in component/store.
- Do not mirror canonical balances or pricing calculations as
  independently mutable client state.
- Invalidate relevant queries after commands; server response is
  source of truth.
- Use optimistic updates only for reversible low-risk UI actions, not
  financial posting.
