# Existing build: gap analysis against the Phase 01 design

**Phase:** 01 — Architecture
**Status:** Analysis only; no code was changed. Feeds decision **D-46** (disposition of the existing build). Evidence: [Phase 00 findings](../phase-status/phase-00.md#existing-repository-findings) F-01…F-10 and a read of `backend/commerce`, `backend/operations` and `frontend/src`.

## 1 Summary

The existing build (about 4.9k lines of Python in two Django apps and one Vite app) already demonstrates several right ideas: row locks on stock, a `reserved ≤ on_hand` check, idempotent checkout by key and request hash, serialized device units, append-only-style stock movements, cash shifts and a mock payment path. Its structure does not match the target: two large apps instead of 18 modules, status fields without state machines, payment status set from a simulated endpoint, no outbox, and SQLite as the default database.

**Proposed default for D-46:** build the target layout fresh in Phase 03 (`backend/apps/*`, `frontend/apps/*` + `packages/*`), use the existing code and its tests as a **reference** for rules already worked out, keep the old build runnable until the new storefront reaches feature parity, and do **not** migrate its data (demo data only). Final decision: owner.

**Decided 14 December 2026 (D-46):** the owner chose to keep and evolve the existing build in place instead of the re-scaffold proposed above. See [ADR-0010](adr/ADR-0010-evolve-existing-build.md). This analysis remains the map of gaps to close step by step.

## 2 Model mapping

| Existing model (app) | Target table(s) | Verdict | Main gaps |
| --- | --- | --- | --- |
| `User` (commerce) with role enum and JSON permissions | `accounts_user`, `accounts_role`, `accounts_role_permission`, `accounts_user_role`, `accounts_user_permission` | Rework | Roles and permissions as rows with limits; separation-of-duties checks; Argon2id |
| `Address` | `accounts_address` | Reuse idea | Zone link, archive instead of delete |
| `Brand`, `Category` | `catalog_brand`, `catalog_category` | Reuse idea | Khmer names, archive |
| `Product` (JSON specs, JSON images, M2M compatibility) | `catalog_product`, `catalog_spec_definition`, `catalog_spec_value`, `catalog_media`, `catalog_product_media`, `catalog_compatibility` | Rework | Typed, filterable specs; media metadata and licensing; explicit unknown values |
| `Variant` (price, cost, currency on the row) | `catalog_variant`, `pricing_price`, `inventory_balance.avg_unit_cost` | Rework | Price history with effective dates; cost out of catalog; UNIT listings (D-31) |
| `Location` | `locations_location` | Reuse | — |
| `Inventory` (on_hand, reserved, quarantined) | `inventory_balance` | Rework | Inspection and damaged buckets; generated `available`; full CHECK set |
| `DeviceUnit` (reserved_line / sold_line) | `inventory_unit`, `inventory_reservation`, `inventory_allocation` | Rework | Explicit unit state machine; reservation and allocation records instead of line pointers |
| `DeviceIdentifier` (unique on value) | `inventory_unit_identifier` | Rework | Unique on (kind, value); slot; masked last-4; Luhn validation |
| `StockMovement` (no unit link) | `inventory_movement` | Rework | Per-bucket deltas and after values, unit link, operation ID uniqueness, DB-level append-only |
| `StockAdjustment`, `SerializedStockCount` | `inventory_adjustment_request`, `inventory_count_*` | Rework | Approval separation in the DB; scans table |
| `Supplier`, `PurchaseOrder`, `PurchaseLine`, `PurchaseReceipt`, `ReceiptLine` | `purchasing_*` | Reuse idea | Receipt units, dispositions, PO state machine |
| `Order` (idempotency key and request hash on the order; free-text statuses) | `orders_order`, `orders_order_status_history`, `core_idempotency_record` | Rework | Separate lifecycles with CHECK-listed states; generic idempotency store; quote hash; policy versions |
| `OrderLine` | `orders_order_line` | Rework | Snapshots, price row reference, discount approval, cost at handover |
| `PaymentAttempt`, `PaymentEvent` | `payments_payment_intent`, `payments_payment_attempt`, `payments_payment_event`, `payments_exception` | Rework | Intent aggregate; verification by status query; event dedupe by provider key; exceptions queue |
| `ReturnRecord`, `RefundRecord` | `returns_return_request`, `returns_return_line`, `payments_refund` | Rework | Return state machine and line inspections; refund approval chain and cumulative limit |
| `WarrantyRecord` | `warranty_warranty` | Rework | Term snapshot, start at handover (D-29), event-driven creation |
| `AuditEvent` | `audit_event` | Rework | Append-only grant, redacted diffs, request ID |
| `CashShift`, `CashEntry` (operations) | `pos_register`, `pos_shift`, `pos_cash_movement`, `pos_sale` | Rework | Registers, one open shift per register in the DB, review step |
| `OrderNotification`, `OrderEmailPreference`, `NotificationDelivery` | `notifications_notification`, `notifications_preference`, `core_outbox_event` | Rework | Outbox-driven delivery, dedupe key, retries |
| `CourierRemittance` (one-to-one with order) | `payments_cod_remittance`, `payments_cod_remittance_item` | Rework | One remittance covers many collections |
| — | `core_*`, `storeconfig_*`, `orders_receipt`, `payments_reconciliation_*`, `fulfillment_*`, `carts_*` | New | Not present in the existing build |

## 3 Service and behavior mapping

| Existing function | Target | Notes |
| --- | --- | --- |
| `checkout` (locks the user row, then balances) | `orders.checkout` (T01) | Keep balance locking; replace the user-row lock with the idempotency claim; lock in the global order |
| `_locked_balances`, `_move`, `_reserve_line` | `inventory.reserve` / `fulfill` / movements | Logic is a useful reference for the all-or-nothing reservation |
| `_cash_payment`, `operations.record_cash` | `payments.capture_cash` + `pos` cash movement (T06) | Same transaction as the sale |
| `record_mock_payment`, `retry_mock_payment`, `resolve_mock_payment` | `payments.ingest_callback` + `poll_status` behind the gateway interface; dev-only `simulateMockPayment` | The existing mock checks amount, currency, reference and merchant and flags mismatches for review — keep those checks; move them into verification that applies to every provider |
| `_advance`, `order_action` | `fulfillment` commands (F1–F14) | Replace free-text transitions with state tables |
| `_verify_handover`, `_collect` | `fulfillment.hand_over_pickup` (T09) | Keep identifier check; add pickup code and verification method |
| `_return`, `_refund` | `returns.*`, `payments.*refund*` | Split stock and money flows; add approvals |
| `expire_due_orders` | `expire_reservations` job (T05) | Add provider status check before release |
| `open_shift`, `close_shift` | `pos.open_shift`, `pos.close_shift` (T21) | Add register uniqueness and review |
| `enqueue_order_event` | outbox + `notifications` consumer | |

## 4 Frontend

The single Vite app (`frontend/src`: storefront, POS and admin screens in one bundle) maps to `frontend/apps/{storefront,pos,admin}`. Its dependencies are only React, React DOM, React Router and lucide-react (F-03); the target stack adds Tailwind, shadcn/ui, TanStack Query, Zustand, React Hook Form, Zod, i18next and a generated API client. Screens can be used as layout references; components will be rebuilt on the shared `packages/ui`.

## 5 Risks of reusing code directly

- Statuses are free text in the existing models, so any reuse would carry states that the target state machines reject.
- Tests use the Django test runner against SQLite by default (F-06), so passing tests there say nothing about InnoDB locking.
- The README publishes a shared demo password (F-07); reused seed code must not keep it.
- `.runtime/` holds local MySQL data files including key files (F-09); it stays out of version control and is not reused.
