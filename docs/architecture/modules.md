# SMCS domain modules, ownership, interfaces and events

**Phase:** 01 — Architecture
**Status:** Proposed. Implements ADR-0001 (layering) and ADR-0007 (events).

## 1 Boundary rules

1. A table belongs to exactly one module (prefix = module name). Only that module's services insert, update or delete its rows.
2. Cross-module calls go through the target module's `services` (commands) or `selectors` (queries). Signatures below are the contract; Phase 03+ implement them.
3. Commands take keyword arguments, an `actor` (user or system principal) and, where they have side effects, an `operation_id`. They run inside the caller's transaction (`transaction.atomic(savepoint=False)` expectation) unless marked *own transaction*.
4. Commands raise typed domain errors from `core.errors` (`OutOfStock`, `PriceChanged`, `InvalidTransition`, `PaymentPending`, `Forbidden`, `Conflict`, `ValidationFailed`, `NotFound`). Views map them to API error codes.
5. No module changes another module's balances or statuses directly. In particular, nothing outside `inventory` changes a stock bucket, and nothing outside `payments` sets a payment status.

## 2 Module catalogue

### 2.1 core (layer 0)

| Item | Detail |
| --- | --- |
| Owns | `core_idempotency_record`, `core_outbox_event`, `core_processed_event`, `core_job_lease`, `core_number_sequence` |
| Provides | `Money` value type and rounding helpers; error types; `claim_idempotency(scope, principal, key, request_hash)`; `publish(event)` (outbox insert); `dispatch_sync(event)`; `next_number(sequence_name)` (row-locked counter); `clock.now()`; request-ID context; redaction helpers |
| Depends on | nothing |

### 2.2 audit (layer 0)

| Item | Detail |
| --- | --- |
| Owns | `audit_event` (append-only) |
| Services | `record(actor, action, target_type, target_id, *, before=None, after=None, reason=None)` — redacts sensitive keys |
| Selectors | `list_events(filters)` (permission `audit.view`) |

### 2.3 storeconfig (layer 0)

| Item | Detail |
| --- | --- |
| Owns | `storeconfig_store_profile`, `storeconfig_policy_version`, `storeconfig_feature_flag`, `storeconfig_content_page`, `storeconfig_banner` |
| Services | `publish_policy_version(policy_key, values, actor, decision_ref)`; `set_feature_flag(key, enabled, actor)`; content and banner CRUD |
| Selectors | `current_policy(policy_key) → PolicyVersion`; `public_config()` |
| Events | `storeconfig.policy_published` (outbox) |

Policy keys: `checkout` (hold minutes, guest checkout flag), `pickup` (hold hours), `cod` (eligibility, cap), `discounts` (role limits), `approvals` (manager thresholds), `cash` (discrepancy tolerance), `returns` (window, eligibility), `rounding`, `notifications`. Each version records the decision ID (D-nn) it implements.

### 2.4 locations (layer 0)

| Item | Detail |
| --- | --- |
| Owns | `locations_location`, `locations_delivery_zone` |
| Services | `upsert_delivery_zone(actor, ...)` (audited; orders keep their own fee snapshot) |
| Selectors | `get_default_location()` (V1 enforces exactly one active); `delivery_zone(code)`; `active_zones()` |
| Note | Delivery zones live here rather than in `storeconfig` so that `accounts` (addresses) depends only on layer-0 tables that hold no user references, keeping the cross-module FK graph acyclic ([data-model.md §1](data-model.md#1-conventions)). |

### 2.5 accounts (layer 1)

| Item | Detail |
| --- | --- |
| Owns | `accounts_user`, `accounts_role`, `accounts_role_permission`, `accounts_user_role`, `accounts_user_permission`, `accounts_address`; uses Django `django_session` |
| Services | `register_customer(email, password, display_name, language)`; `authenticate(identifier, password, request)`; `logout(request)`; `request_password_reset(email)`; `reset_password(uid, token, new_password)`; `update_profile(user, ...)`; address CRUD; `create_staff(actor, ...)`; `assign_roles(actor, user, role_codes)`; `set_role_permissions(actor, role_code, keys)` |
| Selectors | `has_permission(user, key, *, obj=None, amount=None)`; `customer_contact(user_id, purpose)` (minimal fields, audited for staff) |
| Guards | last-owner protection; grantor must hold every granted key; owner role only by owner |
| Events | `accounts.staff_changed` (audit + outbox) |

### 2.6 catalog (layer 1)

| Item | Detail |
| --- | --- |
| Owns | `catalog_brand`, `catalog_category`, `catalog_product`, `catalog_variant`, `catalog_spec_definition`, `catalog_spec_value`, `catalog_media`, `catalog_product_media`, `catalog_compatibility`, `catalog_warranty_term` |
| Services | brand/category/product/variant CRUD; `publish_product(actor, product_id)` (guards: at least one active variant with a current price, required specs, media); `archive_product`; `set_specs`; `set_compatibility`; `upload_media(file)` (type/size/content sniff, re-encode); `create_used_listing(actor, unit_ref)` (unit-listing variant, D-31) |
| Selectors | `public_product(slug)`; `search_products(filters, sort, page)`; `variant_snapshot(variant_id) → VariantSnapshot` (name, SKU, tracking mode, warranty term) for orders; `compatible_accessories(product_id)` |
| Guards | `tracking_mode` immutable after first receipt (asks inventory selector `has_stock_history`) |
| Events | `catalog.product_published`, `catalog.product_archived` |

### 2.7 pricing (layer 2)

| Item | Detail |
| --- | --- |
| Owns | `pricing_price`, `pricing_exchange_rate` |
| Services | `set_price(actor, variant_id, currency, list_amount, sale_amount=None, effective_from=None)` (closes current row, appends new); `record_exchange_rate(actor, quote_currency, rate, effective_from, decision_ref)` |
| Selectors | `current_price(variant_id, currency)`; `quote(lines, *, currency, fulfillment, zone_code=None, manual_discounts=None) → Quote` with line totals, delivery fee from `storeconfig`, rounding, and a deterministic `quote_hash`; `display_estimate(money, target_currency)` |
| Notes | `quote_hash` = SHA-256 of the priced lines, fee, totals and price row IDs. Checkout compares the client's hash to a fresh quote to detect `PRICE_CHANGED`. |

### 2.8 inventory (layer 2)

| Item | Detail |
| --- | --- |
| Owns | `inventory_balance`, `inventory_unit`, `inventory_unit_identifier`, `inventory_inspection`, `inventory_unit_media`, `inventory_reservation`, `inventory_allocation`, `inventory_movement`, `inventory_adjustment_request`, `inventory_count_session`, `inventory_count_line`, `inventory_count_scan` |
| Services (all in caller's transaction, lock per [transactions.md](transactions.md)) | `receive(operation_id, lines)` (accepted / quarantined / to-inspection quantities and new units with identifiers and cost); `record_inspection(actor, unit_id, result, grade, battery, checklist)`; `reserve(operation_id, requests, *, source, hold_policy, expires_at)` → reservations (all-or-nothing); `release(operation_id, reservation_ids, reason)`; `expire(operation_id, reservation_id)`; `extend(reservation_id, until, reason)`; `allocate(operation_id, reservation_id, unit_ids)`; `deallocate(operation_id, allocation_ids)`; `fulfill(operation_id, reservation_ids, *, mode)` (mode `DISPATCH` or `HANDOVER`; reduces on-hand and reserved once; returns cost snapshots); `sell_now(operation_id, requests, source)` (POS cash: reserve + fulfill atomically); `mark_delivered(unit_ids)`; `return_to_inspection(operation_id, unit_or_qty, source)`; `restock(operation_id, ...)`; `quarantine` / `release_quarantine` / `mark_damaged` / `write_off`; `request_adjustment`, `approve_adjustment`, `reject_adjustment`; count session commands |
| Selectors | `availability(variant_ids)` (informational for storefront); `balance(variant_id)`; `unit_by_identifier(value, *, viewer)` (masks unless permitted); `has_stock_history(product_id)`; `reconcile(variant_id)` → unit counts vs buckets |
| Errors | `OutOfStock(lines)`, `UnitUnavailable(unit_id)`, `IdentifierConflict(masked)`, `InvariantViolation` |
| Events | `inventory.low_stock` (outbox), `inventory.reconciliation_mismatch` (outbox), `inventory.unit_delivered` |

### 2.9 purchasing (layer 2)

| Item | Detail |
| --- | --- |
| Owns | `purchasing_supplier`, `purchasing_purchase_order`, `purchasing_po_line`, `purchasing_receipt`, `purchasing_receipt_line`, `purchasing_receipt_unit` |
| Services | supplier CRUD; `create_po`, `approve_po`, `cancel_po`, `close_po`; `post_receipt(actor, po_id, lines, idempotency)` → calls `inventory.receive` in the same transaction |
| Guards | no receipt on draft or cancelled PO; cumulative received ≤ ordered unless an approved over-receipt |
| Events | `purchasing.receipt_posted` |

### 2.10 payments (layer 3)

| Item | Detail |
| --- | --- |
| Owns | `payments_payment_intent`, `payments_payment_attempt`, `payments_payment_event`, `payments_refund`, `payments_exception`, `payments_cod_remittance`, `payments_cod_remittance_item`, `payments_reconciliation_batch`, `payments_reconciliation_line`, `payments_settlement` |
| Services | `create_intent(order_id, amount_due, method)`; `start_khqr_attempt(actor, intent_id, idempotency)` *own transactions* (commit attempt, call gateway, apply result); `capture_cash(operation_id, intent_id, tendered, shift_id)`; `record_cod_collection(actor, intent_id, amount, evidence_ref)`; `ingest_callback(provider, raw_request)` *own transactions*; `poll_status(attempt_id)` *own transactions*; `cancel_attempt`; `void_intent(intent_id)`; `request_refund`, `approve_refund`, `reject_refund`, `execute_refund` *own transactions for provider calls*; exception resolution; COD remittance commands; reconciliation import and matching |
| Selectors | `intent_for_order(order_id)`; `attempt_status(attempt_ref, viewer)`; `refundable_amount(intent_id)`; `captured_by_period(filters)` for reporting |
| Events (sync) | `payments.captured`, `payments.status_changed` (orders update mirror and confirm) |
| Events (outbox) | `payments.captured`, `payments.exception_opened`, `payments.refund_succeeded`, `payments.refund_failed` |

### 2.11 carts (layer 4)

| Item | Detail |
| --- | --- |
| Owns | `carts_cart`, `carts_cart_item`, `carts_wishlist_item` |
| Services | `set_item(user, variant_id, quantity)`; `remove_item`; `merge_guest_cart(user, items)`; wishlist add/remove; `mark_converted(cart_id, order_id)` |
| Selectors | `cart_view(user)` → items with current price and informational availability warnings; never reserves |

### 2.12 orders (layer 4)

| Item | Detail |
| --- | --- |
| Owns | `orders_order`, `orders_order_line`, `orders_order_status_history`, `orders_receipt` |
| Services | `issue_receipt(order_id)` (once, at completion; numbered by `core.next_number`); `checkout(actor, request, idempotency)`; `create_pos_order(actor, request, idempotency, mode)` (mode `CASH_NOW` or `RESERVE_FOR_QR`); `confirm(order_id, actor)`; `start_fulfillment(order_id)`; `complete(order_id)`; `cancel(order_id, actor, reason)`; `record_cost_snapshots(order_id, costs)` (called by fulfillment at handover); `lock_lines_for_return(order_id)` → locked lines with sold and returned quantities |
| Selectors | `customer_orders(user)`; `order_detail(order_ref, viewer)` (public or staff projection); `order_timeline(order_ref, viewer)` (merges order, fulfillment and payment histories); `pickup_lookup(reference, viewer)` |
| Event handlers (sync) | on `payments.captured` → confirm if pending; on `payments.status_changed` → update `payment_status` mirror; on `fulfillment.status_changed` → update mirror; complete when guards hold |
| Events (outbox) | `orders.placed`, `orders.confirmed`, `orders.cancelled`, `orders.completed` |

### 2.13 fulfillment (layer 4)

| Item | Detail |
| --- | --- |
| Owns | `fulfillment_fulfillment`, `fulfillment_event` |
| Services | `open_for_order(order_id, method, zone)`; `start_processing`; `allocate_units(order_id, line_allocations)` → inventory.allocate; `pack`; `mark_ready_for_pickup` (sets hold expiry from policy); `dispatch(courier, tracking)` → inventory.fulfill(DISPATCH) and orders.record_cost_snapshots; `mark_delivered`; `mark_delivery_failed`; `mark_returning`; `mark_returned_to_store` → inventory.return_to_inspection; `mark_lost` (owner); `hand_over_pickup(actor, order_ref, pickup_reference, scanned_identifiers)` → inventory.fulfill(HANDOVER); `hand_over_counter` (POS) |
| Events (sync) | `fulfillment.status_changed` (orders mirror, completion check) |
| Events (outbox) | `fulfillment.ready_for_pickup`, `fulfillment.shipped`, `fulfillment.handed_over`, `fulfillment.delivery_failed` |

### 2.14 pos (layer 4)

| Item | Detail |
| --- | --- |
| Owns | `pos_register`, `pos_shift`, `pos_sale`, `pos_cash_movement`, `pos_receipt_print` |
| Services | `open_shift(actor, register_id, opening_float)`; `close_shift(actor, shift_id, counted)`; `review_shift(actor, shift_id, note)`; `record_cash_movement(actor, shift_id, kind, amount, reason)`; `complete_cash_sale(actor, request, idempotency)` → orders.create_pos_order(CASH_NOW) + payments.capture_cash + fulfillment.hand_over_counter + cash movement, one transaction; `reserve_for_qr(...)`; `hand_over_after_payment(actor, order_ref, idempotency)`; `collect_pickup_cash(actor, order_ref, tendered, idempotency)`; `record_reprint(actor, order_ref)` (audit only) |
| Selectors | `current_shift(actor)`; `shift_summary(shift_id)`; `lookup(query)` (SKU, barcode, identifier; sellable only) |

### 2.15 returns (layer 4)

| Item | Detail |
| --- | --- |
| Owns | `returns_return_request`, `returns_return_line` |
| Services | `request_return(actor, order_ref, lines, reason)`; `receive_return(actor, return_id, scanned)` → identifier match, inventory.return_to_inspection; `record_line_inspection(actor, return_line_id, disposition, inspection)`; `approve_return(actor, return_id)` → inventory.restock / quarantine / mark_damaged per disposition; `reject_return(actor, return_id, reason)` → unit back to customer (SOLD); `cancel_return` |
| Guards | cumulative returned ≤ sold per order line (lines locked via `orders.lock_lines_for_return`); identifier must match the allocated unit; policy window from `storeconfig` |
| Events (outbox) | `returns.approved` (may trigger a refund request per policy), `returns.rejected` |

### 2.16 warranty (layer 4)

| Item | Detail |
| --- | --- |
| Owns | `warranty_warranty` |
| Event handlers (outbox) | on `fulfillment.handed_over` / `inventory.unit_delivered` → create one warranty per eligible unit (idempotent on order line + unit); on `returns.approved` → end or void per policy |
| Selectors | `customer_warranties(user)`; `lookup(identifier_or_order, viewer)` |

### 2.17 notifications (layer 5)

| Item | Detail |
| --- | --- |
| Owns | `notifications_notification`, `notifications_preference` |
| Event handlers (outbox) | `orders.*`, `payments.captured`, `payments.exception_opened`, `fulfillment.*`, `inventory.low_stock`, `returns.*` → create notifications per channel with a dedupe key |
| Adapters | in-app (always), email (configurable backend), Telegram (disabled until configured, D-40) |
| Rule | Content templates carry order number, status and amounts only; never full IMEI, cost or tokens |

### 2.18 reporting (layer 5)

| Item | Detail |
| --- | --- |
| Owns | no write tables in V1 |
| Selectors | `sales_report(period, filters)`; `stock_report(filters)`; `receipts_report(period)`; `top_sellers(period)`; `dashboard(viewer)`; CSV export with formula neutralization; every export audited |
| Rule | Reads through other modules' selectors or read-only SQL views defined by the owning modules; cost and profit columns only for `reports.profit` |

## 3 Domain event catalogue

| Event | Publisher | Delivery | Consumers | Payload (no PII beyond IDs) |
| --- | --- | --- | --- | --- |
| `orders.placed` | orders | outbox | notifications | order_id, number, channel, method, total, currency |
| `orders.confirmed` | orders | outbox | notifications | order_id, number |
| `orders.cancelled` | orders | outbox | notifications | order_id, reason_code, refund_required |
| `orders.completed` | orders | outbox | notifications, reporting refresh (future) | order_id |
| `payments.captured` | payments | sync + outbox | orders (sync confirm), notifications | intent_id, order_id, attempt_id, amount, currency, method |
| `payments.status_changed` | payments | sync | orders (mirror) | intent_id, order_id, from, to |
| `payments.exception_opened` | payments | outbox | notifications (staff) | exception_id, kind, order_id |
| `payments.refund_succeeded` / `payments.refund_failed` | payments | outbox | notifications | refund_id, order_id, amount |
| `fulfillment.status_changed` | fulfillment | sync | orders (mirror, completion) | order_id, from, to |
| `fulfillment.ready_for_pickup` | fulfillment | outbox | notifications | order_id, hold_expires_at |
| `fulfillment.shipped` | fulfillment | outbox | notifications | order_id, courier, tracking |
| `fulfillment.handed_over` | fulfillment | outbox | warranty, notifications | order_id, line_unit_pairs, handed_over_at |
| `fulfillment.delivery_failed` | fulfillment | outbox | notifications (staff) | order_id |
| `inventory.unit_delivered` | inventory | outbox | warranty | unit_id, order_line_id, delivered_at |
| `inventory.low_stock` | inventory | outbox | notifications (staff) | variant_id, available, threshold |
| `inventory.reconciliation_mismatch` | inventory | outbox | notifications (staff), alerting | variant_id, expected, actual |
| `purchasing.receipt_posted` | purchasing | outbox | notifications (staff) | receipt_id, po_id |
| `returns.approved` / `returns.rejected` | returns | outbox | payments (refund request per policy), warranty, notifications | return_id, order_id, lines |
| `storeconfig.policy_published` | storeconfig | outbox | audit trail, notifications (owner) | policy_key, version, decision_ref |
| `accounts.staff_changed` | accounts | outbox | notifications (owner) | user_id, change |

Event names are versioned in the payload (`"schema": 1`). Consumers ignore unknown fields.

## 4 Module ownership of Phase 00 workflows

| Workflow ([workflows.md](../business/workflows.md)) | Orchestrating module | Participating modules |
| --- | --- | --- |
| 1 Goods receipt | purchasing | inventory, catalog, audit |
| 2 Online checkout | orders | carts, pricing, inventory, payments, storeconfig |
| 3 KHQR verification | payments | orders (sync handler), notifications |
| 4 COD | fulfillment | orders, inventory, payments |
| 5 Store pickup | fulfillment (via pos screen) | pos, orders, payments, inventory |
| 6 Cash POS sale | pos | orders, payments, inventory, fulfillment |
| 7 POS KHQR sale | pos | orders, payments, inventory, fulfillment |
| 8 Cancellation, return, refund | orders (cancel), returns, payments (refund) | inventory, warranty |
| 9 Daily reconciliation | payments, pos | reporting, audit |
| 10 Daily reporting | reporting | all selectors |
| 11 Reservation expiry and late payment | orders (expiry job), payments | inventory |
