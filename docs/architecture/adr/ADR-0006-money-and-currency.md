# ADR-0006 — Money precision and currency handling

**Status:** Proposed — D-10 approved 2026-12-14 (one price currency per SKU, USD or KHR); rounding and conversion rules pending D-11–D-13
**Date:** 13 December 2026
**Requirements:** BR-04, BR-15, BR-18, BR-26, BR-28

## Context

Prices, payments and reports involve USD and KHR. The BRD forbids floating-point money, requires the actual currency and any exchange-rate snapshot on each order and payment, and forbids summing unlike currencies without approved conversion.

## Decision

1. **Storage.** Monetary amounts are `DECIMAL(14,2)` paired with a `CHAR(3)` ISO currency column on the same row. Unit costs and weighted averages use `DECIMAL(14,4)`. Exchange rates use `DECIMAL(18,6)`. KHR amounts are whole riel: a CHECK constraint requires `amount = ROUND(amount, 0)` when the currency is KHR.
2. **Arithmetic.** Python `decimal.Decimal` only, through a `Money` value type in `core.money` that refuses to add different currencies and refuses float input. Rounding happens once per documented point (line total, order total, cash change) with the approved mode (proposed: USD to 0.01 half-up; KHR cash to the nearest 100 riel, D-13). The rounding difference is stored as `rounding_adjustment`.
3. **One currency per order and per payment.** The order currency is the price currency of its lines (D-10, approved: each SKU is priced in USD or KHR, so a bag or sale holds items of one currency only). A payment attempt's currency must equal its intent's currency; a cash tender in another currency is rejected under the current rule (D-14).
4. **Conversion** happens only through `pricing_exchange_rate` rows (effective-dated, append-only). Any amount derived by conversion stores the rate row ID and the rate value on the record that used it. Display estimates (KHR shown next to USD) are labeled as estimates and never become payable amounts.
5. **API serialization.** Money is an object `{"amount": "649.00", "currency": "USD"}` with the amount as a decimal string. JSON numbers are never used for money. Request validation rejects more decimal places than the currency allows.
6. **Reports** group by currency. Converted totals appear only when an approved reporting rate policy exists (D-11), and then show the rate used.

## Consequences

- Every money column has a currency sibling, which adds width but removes ambiguity.
- Client code formats but never computes payable amounts.
- D-10 as approved gives each SKU one price currency (USD or KHR), not both. If dual pricing per SKU is wanted later, prices gain a second row per variant in `pricing_price`; the order model does not change.

## Alternatives considered

- **Integer minor units:** equally safe; rejected only because Django `DecimalField` with explicit scale maps more directly to reports and to the accountant's expectations. Either satisfies BR-26.
