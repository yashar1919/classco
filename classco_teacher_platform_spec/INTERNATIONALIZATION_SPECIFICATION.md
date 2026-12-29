# ClassCo Internationalization and Localization

## Canonical storage

Store instants as UTC PostgreSQL timestamptz values, recurring wall-clock values with IANA timezone, and all-day dates as Gregorian PostgreSQL date values. Jalali dates are presentation/input values, not canonical storage.

## Persian calendar

API schemas that accept local dates include calendar and timezone context. Conversion is performed at the boundary with a tested library. Recurrence calculations operate on canonical Gregorian dates and local timezone rules.

## RTL and mixed content

The future frontend treats Persian RTL as first-class. Phone numbers, UUIDs, amounts, Latin names, and provider references retain direction-safe rendering. Accessibility tests cover keyboard navigation, labels, focus, and mixed Persian/Latin content.

## Money

The database stores integer Rial. A money input includes amount and denomination (`rial` or ` toman`). Conversion is exact: `1 Toman = 10 Rial`. No floating-point arithmetic is used. Default display denomination remains a product-owner decision; APIs return canonical Rial and display metadata.

## Localization

Templates and user-facing errors have locale identifiers. Unknown translation keys fail safely. SMS template rendering validates typed variables before enqueueing.

## Acceptance

- `680,000 Toman/hour` is stored as `6,800,000 Rial/hour`.
- Ariel's 90-minute charge at that rate is `10,200,000 Rial`.
- Persian and Gregorian display of the same stored date round-trips correctly.
- Timezone conversion does not change the stored instant.
