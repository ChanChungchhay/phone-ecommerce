# SMCS HTTP API conventions

**Phase:** 01 — Architecture
**Status:** Proposed. The contract is [openapi.yaml](openapi.yaml) (OpenAPI 3.1). From Phase 03 on, the backend generates its schema with drf-spectacular and a contract test compares the generated schema with this design (see [test-plan.md](../architecture/test-plan.md)). Differences are reviewed, not silently accepted.

## Base path and versioning

- All endpoints are under `/api/v1`. The storefront, POS and admin apps are served from the same origin as the API.
- Additive changes (new endpoints, new optional fields, new enum values documented as "clients must tolerate unknown values") stay in v1.
- Breaking changes (removed or renamed fields, changed meaning, new required input) go to `/api/v2`. The old version is marked with `Deprecation` and `Sunset` response headers at least 90 days before removal, and the change is recorded in an ADR.
- The OpenAPI `info.version` follows semantic versioning of the contract itself.

## Authentication and CSRF

| Item | Rule |
| --- | --- |
| Session | Django session cookie `smcs_session`: `HttpOnly`, `Secure` (outside local development), `SameSite=Lax`, path `/`. Rotated on login and privilege change (ADR-0003). |
| CSRF | `GET /api/v1/auth/csrf` sets the `csrftoken` cookie. Every unsafe request (`POST`, `PUT`, `PATCH`, `DELETE`) sends it back in the `X-CSRFToken` header. Missing or wrong token → `403 CSRF_FAILED`. |
| Staff vs customer | One login endpoint; the session carries the account type. Staff endpoints (`/admin/*`, `/pos/*`) require a staff account plus the permission named in each operation's `x-permission`. |
| Session lifetime | Staff 12 h absolute, 30 min idle; customers 14 days. Expired session → `401 UNAUTHENTICATED`. |
| Rate limits | Login, registration, password reset, checkout, payment-attempt creation and pickup lookup are rate limited per IP and per account. Exceeded → `429 RATE_LIMITED` with `Retry-After`. |
| Webhooks | `/webhooks/payments/{provider}` has no session and no CSRF; each provider adapter authenticates the request (signature, shared secret or IP allow-list as the provider documents). |
| CORS | None in production (same origin). Development uses the Vite proxy. |

**Built in Phase 04** (see [ADR-0003](../architecture/adr/ADR-0003-session-authentication.md#phase-04-outcome)): the cookie, CSRF header and session lifetimes above are in place. The paths end in a slash like every other route (`/api/v1/auth/csrf/`), and `GET /api/v1/auth/session/` returns `{"user": …}` or `{"user": null}` for app start-up. Not yet in the contract's format: errors still use DRF's `{"detail": "…"}` body (for example `403 {"detail": "CSRF Failed: …"}` and `401` with `WWW-Authenticate: Session`), not the `CSRF_FAILED` / `UNAUTHENTICATED` problem codes. Sign-in rate limits are per address (30/hour) plus a per-account lock after 5 failures in 15 minutes.

## Request and response format

- JSON only (`application/json; charset=utf-8`), field names in `snake_case`.
- Timestamps: RFC 3339 in UTC with `Z` (`2026-12-13T08:15:00.000000Z`). Business dates (`business_date`, report periods): `YYYY-MM-DD` in `Asia/Phnom_Penh`.
- Language: `Accept-Language: en` or `km` selects localized display fields in public DTOs; admin DTOs return both (`name_en`, `name_km`). Missing Khmer text falls back to English and is flagged with `"fallback": true` where it matters.
- Identifiers: customer-visible resources use opaque `ref` values (UUID) and human `number`s; staff-only resources may use numeric `id`s. Sequential IDs of orders, payments and customers are never exposed to customers.
- Optimistic concurrency: mutable admin resources return `version`; `PATCH` must send it back; mismatch → `409 CONFLICT`.
- Unknown fields in requests are rejected (`422 VALIDATION_FAILED`), so typos are not silently ignored.

## Money

```json
{"amount": "649.00", "currency": "USD"}
```

- `amount` is a decimal **string**, never a JSON number. USD has exactly 2 decimals; KHR has 0 decimals (`"2600000"`).
- Every money object carries its currency. An order has one currency; totals are never summed across currencies.
- Converted display values (for example a KHR estimate of a USD price) are labeled `estimate` and carry the exchange rate `ref` and `effective_from`.
- Clients never send prices, totals or discounts as authoritative values; they send product IDs, quantities and the `quote_hash` they saw. The server prices every order.

## Pagination, filtering and sorting

| List type | Style | Parameters | Response |
| --- | --- | --- | --- |
| Storefront catalog (shareable URLs, result counts) | Page number | `page` (≥ 1), `page_size` (default 24, max 60) | `{results, count, page, page_size}` |
| Staff and history lists (orders, movements, audit, notifications) | Cursor | `cursor`, `page_size` (default 25, max 100) | `{results, next_cursor, previous_cursor}` |

- Filters are plain query parameters named after the field (`status=PAID`, `brand=apple`, `placed_from=2026-12-01`). Multi-value filters repeat the parameter (`brand=apple&brand=samsung`).
- Range filters use `_min`/`_max` (`price_min`, `battery_mah_min`) or `_from`/`_to` for dates.
- Sorting uses `ordering` with an allow-list per endpoint (`ordering=-placed_at`). Unknown sort keys → `422`.
- Facet counts for the catalog come from `GET /catalog/facets` with the same filters.

## Public and staff projections

The same resource can have several DTOs. Fields a caller may not see are **omitted**, not returned as null.

| Data | Public / customer | Staff | Gate |
| --- | --- | --- | --- |
| Prices, availability label (`in_stock`, `low_stock`, `out_of_stock`) | yes | yes | — |
| Exact available quantity | no (**Phase 06 owner decision: yes**, see below) | yes | `orders.view` or `inventory.count` |
| Cost, average cost, gross profit, supplier | no | yes | `catalog.view_cost`, `reports.profit` |
| Device identifiers | last 4 digits, only on the customer's own receipt and warranty | full value | `devices.view_identifier` |
| Customer contact and address | own only | yes | `customers.view` (audited) |
| Staff notes, repair notes | no | yes | staff |
| Payment provider payloads | no | redacted | `payments.exception_resolve` |

## Catalog (as built in Phase 05)

The sections above describe the target contract. The catalog endpoints in the current build work like this (paths under `/api/v1/`):

| Endpoint | Who | What |
| --- | --- | --- |
| `GET catalog/products/`, `GET catalog/products/{slug}/` | anyone | Published, not archived products with at least one active variant. Filters: `search`, `brand`, `category`, `condition` (`NEW`, `USED`), `min_price`, `max_price`, `feature`, `spec`; `ordering` is one of `price`, `-price`, `-created_at`, `title`, `-title`, `best_sellers`, with the product ID as tie-breaker so pages are stable. |
| `GET catalog/metadata/` | anyone | Brands, categories and specification definitions (`key`, `label`, `label_km`, `kind`, `unit`, `position`). |
| `GET catalog/variants/{id}/units/` | anyone | Available used units of a published used variant: grade, battery health (`null` = unknown), photos, warranty. No serial number or IMEI. |
| `GET/POST admin/products/`, `GET/PATCH admin/products/{slug}/` | `manage_catalog` | Create and edit products with their variants in one request. Lists show current products; `?archived=true` lists the archive. `cost` is read and written only with `see_cost`. |
| `GET/POST admin/brands/`, `admin/categories/`, `admin/spec-definitions/`; `PATCH …/{slug or key}/` | `manage_catalog` | Reference data. Names and labels can change; slugs and keys cannot. A spec's `kind` cannot change while products use it. There is no delete. |
| `POST admin/media/images/` | `manage_catalog` (or `receive_purchase` for device photos) | One JPEG, PNG or WebP up to 4 MB and 12 megapixels. The server re-encodes it to WebP under a random name and strips metadata; the uploaded file name is never used. |

Rules enforced on save:

- **SKU:** letters, digits, `.`, `-`, `_`; stored upper-case; unique across the catalog (database constraint).
- **Variants:** one per configuration: condition, storage, RAM and colour are unique per product (database constraint, and a case-insensitive check with a clear message). Price above zero; KHR amounts are whole riel. Variants are turned off (`active: false`), not deleted.
- **Currency (D-10):** each variant is priced in USD or KHR; the active variants of a product share one currency, and an order cannot mix currencies.
- **Specifications:** an object keyed by definition `key`. Values must match the definition's kind (text up to 200 characters, number, or true/false). `null` means the maker does not state it; the shop shows it as "Unknown". Unknown keys are rejected.
- **Photos:** uploaded catalog photos, `/images/…` paths or HTTPS URLs; each at most once; up to 15. The list order is the display order.
- **Compatibility:** `compatible_products` lists product slugs explicitly; a product cannot list itself. Public responses only include compatible products that are published and not archived.
- **Publishing:** a published product needs at least one photo and at least one active variant priced above zero, all in one currency. Failures return `400` with the reasons under `published`.
- **Archive:** `{"archived": true}` unpublishes the product and hides it from the shop, POS and checkout while keeping its orders, stock and history; `{"archived": false}` restores it as a draft. Both are audited (`CATALOG_ARCHIVED`, `CATALOG_RESTORED`). The database refuses a row that is both archived and published.

Known gaps against the target contract: money is still a decimal string with a separate `currency` field rather than a money object; the public catalog returns each variant's exact `available` count instead of a stock label (kept on purpose: see the Phase 06 owner decision below); and lists use Django REST framework page-number pages of 24 (`?page=`), returning `{count, next, previous, results}`. Phase 07 added `page_size` to the product list (up to 48); see below.

## Inventory and purchasing (as built in Phase 06)

Paths are under `/api/v1/`. Every stock change goes through one service that locks the balance row, refuses negative stock and reserved above on hand, and writes an append-only movement with the before and after values of on hand, reserved and quarantined. **No endpoint edits a balance directly.**

| Endpoint | Who | What |
| --- | --- | --- |
| `GET admin/inventory/` | `read_inventory` | Balances: `on_hand`, `reserved`, `available` (on hand − reserved), `quarantined`, `low_stock`. Filters: `search`, `low=true`, `tracking=serial` or `quantity`, `location`. `average_cost` only with `see_cost`. |
| `GET admin/inventory/{id}/units/` | `read_inventory` | Devices of a serial balance; `?status=AVAILABLE` and so on. Serial numbers are masked to the last 4 unless the caller has `receive_purchase` or the device is on sale. |
| `GET admin/units/{id}/` | `read_inventory` | One device: status, grade, battery, warranty, photos, identifiers (masked as above), purchase number, order number (with `view_orders`), `unit_cost` (with `see_cost`). Without `receive_purchase` only devices on sale are visible. |
| `GET admin/inventory/{id}/movements/` | `manage_inventory` or `request_adjustment` | The ledger, newest first. |
| `GET/POST admin/inventory/{id}/actions/` | quarantine: `request_adjustment`; restock and write-off: `manage_inventory` | Custody moves with a required reason and a `reference` that makes a retry safe. Serial stock: `QUARANTINE` of one device on sale (inspection then returns it or marks it damaged). Quantity stock: `QUARANTINE`, `RESTOCK` (back to sale), `WRITE_OFF` (out of quarantine for good). |
| `GET admin/inventory/reconciliation/` | `manage_inventory` | Read-only check that devices, open-order reservations and the last ledger entry match each balance; `?full=true` also checks the whole ledger chain. Same check: `manage.py check_stock [--full] [--json]`. |
| `GET/POST admin/suppliers/`, `GET/PATCH admin/suppliers/{id}/` | read: `receive_purchase`; write: `manage_inventory` | Suppliers; changes are audited. There is no delete. |
| `GET/POST admin/purchases/`, `GET admin/purchases/{id}/` | read: `receive_purchase`; create: `manage_inventory` and `see_cost` | Purchase orders with lines (`quantity`, `received`, `unit_cost` with `see_cost`) and a receipt summary. `?status=OPEN` lists open and partly received orders; `?supplier=`. |
| `POST admin/purchases/{id}/receive/` | `receive_purchase` | One receipt: `reference` plus lines of `accepted` and `rejected` quantities, and one entry per device for serial stock (serial, up to 4 IMEIs with a valid check digit, accepted or not, inspection fields, photos). Accepted stock goes on sale; rejected stock goes to quarantine. Partial receipts are allowed. 201 when recorded, 200 when the same `reference` and body were already recorded; the same `reference` with a different body is `409`. A serial or IMEI already known is `400` and nothing is received. |
| `POST admin/purchases/{id}/close/` | `manage_inventory` | Close with a reason; an order with nothing received becomes cancelled. |
| `GET/POST admin/adjustments/`, `POST admin/adjustments/{id}/review/` | request: `request_adjustment`; review: `manage_inventory` | Quantity-stock counts (`counted_available`, `reason`, `reference`). Serial stock is counted with `admin/inventory/{id}/serialized-count/` instead. |

Rules:

- **Who approves counts (owner decision, Phase 06):** a second person approves a count; only the owner may approve their own. This applies to quantity adjustments and serialized counts. An approval whose count is stale (stock moved since the request) is refused with `409`.
- **Cost of a sale (D-18, approved Phase 06):** each device keeps its receipt cost; quantity stock keeps a moving average of accepted receipts. The order line stores the cost at the moment of sale. Costs are visible only with `see_cost`.
- **Public stock (owner decision, Phase 06):** the shop keeps showing the exact available count. Device identifiers are never public.
- **Busy database:** a lock timeout or deadlock is retried up to three times; after that the answer is `409` "The database was busy. Retry the same request."
- **Payment-uncertain holds:** the expiry job never releases a hold that has an unfinished payment attempt; it reports how many it left for payment review.

## Storefront discovery, exchange rate and wishlist (as built in Phase 07)

Paths are under `/api/v1/`. Phase 07 extends the Phase 05 catalog for the shop, brand and category pages, comparison and the wishlist.

| Endpoint | Who | What |
| --- | --- | --- |
| `GET catalog/products/` | anyone | New filters: `storage` (for example `256 GB`), `in_stock=true` (a variant with main-store stock above its reservations), `featured=true` (products with a feature label), `ids=3,7,9` and `slugs=a,b` (up to 48 each, used by comparison, the wishlist and compatible accessories). Condition, storage, price and in-stock apply to **the same variant**, so `condition=USED&max_price=700` means a used variant under 700. `search` splits into words (up to 6); every word must match the title, Khmer title, brand, category, description, specifications, or a variant's SKU, storage, colour or name. `page_size` is optional, up to 48 (default 24). |
| `GET catalog/metadata/` | anyone | Adds `storages` (sizes on sale, smallest first), `conditions` on sale (`NEW`, `USED`), and `product_count` on each brand and category (products on sale). Menus hide entries with no products. |
| `GET catalog/exchange-rate/` | anyone | The rate in use: `{id, base_currency: "USD", quote_currency: "KHR", rate, effective_from, source: "MANUAL"}`. `404` when the owner has not set one; the shop then shows prices in their own currency only. |
| `GET/POST admin/exchange-rates/` | `manage_exchange_rate` (owner by default; the owner may grant it to a person) | History, newest first, with `note`, who set it, when, and which row is `current`. POST `{rate, effective_from?, note?}`: `rate` from 1,000 to 10,000 riel per US dollar; `effective_from` defaults to now, may be up to 90 days ahead, and not in the past. Rates are append-only (no edit or delete; `405`). Each one is audited as `EXCHANGE_RATE_SET`. |
| `GET/POST wishlist/`, `DELETE wishlist/{id}/` | signed-in customer or staff (own list only) | GET lists saved products that are still on sale (others stay saved but hidden until they return). POST `{product_slug}`: `201` when added, `200` when already saved, `400` when the product is not on sale or the list holds 100 items. DELETE another person's item is `404`. |

Rules:

- **KHR estimates (D-12, approved Phase 07):** the owner enters the rate in admin; each change is kept with its start time and is never edited. The shop uses the latest rate that has started to show "≈" estimates in the other currency and says which rate and date it used. Customers always pay in the product's own currency, so no order converts money and no order stores a rate yet.
- **Price filters across currencies:** `min_price` and `max_price` are US dollars. KHR-priced variants are compared through the current rate; with no rate they are left out of a price filter. Price ordering uses the same conversion.
- **Wishlist across devices (owner decision, Phase 07):** visitors keep a list on the device (up to 100). At sign-in the app adds those items to the account and clears the device list. The wishlist is not a reservation.
- **Availability is information.** The shop refetches stock when a page regains focus and every minute on a product page; checkout checks stock again.

Differences from [openapi.yaml](openapi.yaml): the wishlist takes `product_slug` only (no `variant_ref`); a rate input has `note` instead of `decision_ref`, and `effective_from` is optional; the public rate is at `catalog/exchange-rate/`; there is no `catalog/facets`, `catalog/compare` or `catalog/availability` endpoint (comparison uses `ids=`, facets come from `catalog/metadata/`).

## Bag, checkout and delivery zones (as built in Phase 08)

Paths are under `/api/v1/`. The server prices every line, fee and total; a client price is never used. Reading the bag or a quote reserves nothing; only a placed order reserves stock.

| Endpoint | Who | What |
| --- | --- | --- |
| `GET delivery-zones/` | anyone | Active delivery areas: `{id, code, name, name_km, fee_usd, fee_khr, cod_allowed, demo_fee}`. |
| `GET/POST admin/delivery-zones/`, `GET/PATCH admin/delivery-zones/{id}/` | `manage_delivery` (owner by default; grantable) | All areas with `active`, `position` and `order_count`. Fees: whole cents for USD, whole riel for KHR, never negative. Changing a fee clears the `demo_fee` label unless the request sets it. No delete (orders keep their area); switch `active` off instead. Audited as `DELIVERY_ZONE_CREATE` / `DELIVERY_ZONE_UPDATE`. |
| `POST checkout/quote/` | anyone | `{items: [{variant_id, unit_id?, quantity}], fulfillment: DELIVERY or PICKUP, zone?, payment_method?}` → `{currency, subtotal, discount, shipping, tax, total, zone, lines[], can_checkout}`. Each line has the server `unit_price`, `available` and `warnings`. `400` for an inactive or missing zone on delivery, or COD where the zone does not allow it. |
| `GET cart/` | signed in | The account bag: lines with product, variant, `quantity`, `price_seen`, `price_changed`, `available`, `warnings`, and the same totals as a pickup quote. |
| `POST cart/items/` | signed in | `{variant_id, unit_id?, quantity}` adds a line or raises its quantity (up to 500 a line, 100 lines). `409` when the bag holds items in the other currency or the chosen device has just been sold or reserved; `400` when the item is not on sale. |
| `PATCH/DELETE cart/items/{id}/` | signed in (own lines only; others are `404`) | Change the quantity (1–500; a specific device stays at 1) or remove the line. Returns the bag. |
| `POST cart/merge/` | signed in | `{items: [...]}` from the browser bag at sign-in. Keeps the larger quantity, so repeating it does not double the bag. Lines that cannot join (not on sale, sold device, other currency, bag full) are counted in `skipped`. |
| `POST cart/accept-prices/` | signed in | The shopper has seen the current prices; `price_changed` clears. |
| `POST orders/` (online) | signed in | Adds `zone` (required for delivery) to the Phase 06 body. `expected_total` must equal the server total, else `409` with the current `subtotal`, `shipping`, `tax`, `total` and nothing is ordered. The same `idempotency_key` with the same body returns the same order. |
| `GET orders/{id}/history/` | the customer who owns the order, or staff with `view_orders` | Every state change: `{field (status, payment_status, fulfillment_status), from_status, to_status, actor_type (CUSTOMER, STAFF, SYSTEM), actor, reason, occurred_at}`. Append-only. Customers see no employee names, and a staff reason only on a cancellation. |

Rules:

- **Account required (D-20, approved Phase 08):** visitors keep the bag in the browser and are asked to sign in at checkout; the bag joins the account at sign-in. No guest orders.
- **Delivery areas and fees (D-23, D-24, approved Phase 08):** two demo areas, Phnom Penh (1.50 USD / 6,000 riel, COD allowed) and Provinces (3.00 USD / 12,000 riel, no COD), labelled as demo until the owner changes the fee. An order pays the fee in its own currency and keeps the area name and fee it was charged. No order limit for COD.
- **Holds (D-21, D-22, approved Phase 08):** KHQR orders are held for `SMCS_KHQR_HOLD_MINUTES` (15); pay-at-pickup orders are held for `SMCS_PICKUP_HOLD_HOURS` (48) from "Ready for pickup"; COD orders are held until delivered or cancelled. COD and pickup orders are confirmed as unpaid; a KHQR order stays pending until the payment is verified.
- **Cancelling (D-26, approved Phase 08):** customers may cancel while the order is Pending or Confirmed; staff with `cancel_orders` until it is shipped or handed over (Processing and Ready for pickup included). Not while a payment attempt is still being checked. Reserved stock goes back; a paid order becomes `REFUND_DUE` and the refund screen settles it. `can_cancel` on each order says whether the person asking may cancel now.
- **Money:** dollars round to the cent and riel to the whole riel, half-up (D-13), applied to the subtotal, fee and discount; the total adds those rounded parts. `tax` is always 0 and shown as not charged until D-15 is decided.
- **Order numbers** look like `SMCS-261216-5RFWBT`: the date and six random characters without I, L, O or U.

Differences from [openapi.yaml](openapi.yaml): there is no `carts/{id}` resource; the signed-in bag is `cart/`, and visitors have no server bag. The quote is `checkout/quote/` rather than part of `POST orders`. Zones are referred to by numeric `id`, not `zone_code`. No `PRICE_CHANGED` problem code yet: a changed total is a `409` with the current totals.

## Idempotency

Unsafe operations that create money, stock or document effects require an `Idempotency-Key` header. They are marked in the OpenAPI file with `x-idempotency-scope`; the scopes and retention are listed in [transactions.md §3](../architecture/transactions.md#3-idempotency).

| Rule | Detail |
| --- | --- |
| Key format | 16–80 characters from `[A-Za-z0-9_-]`; clients use a UUIDv4 generated once per user intent (for example when the checkout page loads or the POS sale screen starts), reused for retries of that intent. |
| Scope | (operation scope, principal, key). The same key used by two different users does not collide. |
| Same key, same request | Original 2xx result replayed with header `Idempotent-Replayed: true`. |
| Same key, different request | `409 IDEMPOTENCY_KEY_REUSED`. |
| Concurrent duplicate | The second request waits for the first and then replays its result. |
| Business rejection (`OUT_OF_STOCK`, `PRICE_CHANGED`, validation) | Not stored. The client may retry with the same key and body, or change the body and use a new key. |
| Missing key | `400 IDEMPOTENCY_KEY_REQUIRED`. |

Payment provider callbacks are deduplicated by the provider event key instead of a header.

## Errors

Errors use RFC 9457 problem details with a stable machine `code`:

```json
{
  "type": "https://smcs.invalid/problems/out-of-stock",
  "title": "Not enough stock",
  "status": 409,
  "code": "OUT_OF_STOCK",
  "detail": "One or more items are no longer available in the requested quantity.",
  "request_id": "6f1c2a9e4b7d4c0e9a1f3b5d7c9e1a2b",
  "errors": [{"field": "lines[0].quantity", "code": "OUT_OF_STOCK", "message": "Only 0 available", "meta": {"variant_ref": "…"}}]
}
```

- Content type `application/problem+json`. `title` and `detail` are localized per `Accept-Language`; clients branch on `code`, never on text.
- `request_id` matches the `X-Request-ID` response header and server logs. Stack traces, SQL, secrets and provider payloads never appear in errors.

| Code | HTTP | Meaning | Client action |
| --- | --- | --- | --- |
| `BAD_REQUEST` | 400 | Malformed JSON or parameters | Fix the request |
| `IDEMPOTENCY_KEY_REQUIRED` | 400 | Missing `Idempotency-Key` | Add a key |
| `UNAUTHENTICATED` | 401 | No valid session | Sign in |
| `FORBIDDEN` | 403 | Signed in but not permitted | Hide the action |
| `CSRF_FAILED` | 403 | Missing or invalid CSRF token | Fetch `/auth/csrf` and retry |
| `APPROVAL_REQUIRED` | 403 | Action exceeds the actor's limit (discount, refund) | Ask an approver |
| `NOT_FOUND` | 404 | Does not exist or not visible to the caller | — |
| `CONFLICT` | 409 | Stale `version` or concurrent change | Reload and retry |
| `INVALID_TRANSITION` | 409 | Command not allowed in the current state; body has `current_state`, `allowed_actions` | Refresh the screen |
| `OUT_OF_STOCK` | 409 | Not enough available stock; body lists lines | Adjust the cart |
| `UNIT_UNAVAILABLE` | 409 | Scanned unit is not sellable or not the allocated unit | Scan another unit |
| `PRICE_CHANGED` | 409 | Quote no longer matches; body has the new quote | Show new totals, ask to confirm |
| `PAYMENT_PENDING` | 409 | A payment is in progress or uncertain; action must wait | Poll payment status |
| `IDEMPOTENCY_KEY_REUSED` | 409 | Key reused with a different request | Use a new key |
| `IDENTIFIER_CONFLICT` | 409 | Device identifier already exists (masked in body) | Check the device |
| `IDENTIFIER_MISMATCH` | 409 | Scanned identifier does not match the sold or allocated unit | Check the device |
| `SHIFT_NOT_OPEN` | 409 | POS action needs an open shift owned by the actor | Open a shift |
| `VALIDATION_FAILED` | 422 | Field errors in `errors[]` | Fix fields |
| `INSUFFICIENT_TENDER` | 422 | Cash tendered is less than the amount due | Collect more cash |
| `COD_NOT_AVAILABLE` | 422 | COD not allowed for the zone or amount | Choose another method |
| `POLICY_WINDOW_CLOSED` | 422 | Return or cancellation window has passed | Contact the store |
| `RATE_LIMITED` | 429 | Too many requests | Wait `Retry-After` |
| `PROVIDER_UNAVAILABLE` | 503 | Payment provider not reachable; nothing was charged by this call | Retry later or choose another method |
| `INTERNAL_ERROR` | 500 | Unexpected error | Retry later; report `request_id` |

## Payment status polling

`GET /payment-attempts/{attempt_ref}` is safe to poll. Responses include `Retry-After` (seconds) as a hint: 2–3 s while pending, longer once the attempt is final. A frontend redirect, a screenshot or a "return URL" from the provider never marks a payment as paid; only the server-side verification in [state-machines.md §5](../architecture/state-machines.md#5-payment-attempt) does.

## Proposed inbound webhooks for a future approved adapter

| Item | Rule |
| --- | --- |
| Endpoint | `POST /api/v1/webhooks/payments/{provider}`, provider ∈ registered adapters |
| Body | Raw body kept for signature verification before parsing |
| Response | `200` with a minimal body for accepted, duplicate or stale events; `401` for failed authentication (or the status the provider documents) |
| Effect | Recorded first; state changes only after an independent status query ([sequences.md S3](../architecture/sequences.md#s3-successful-khqr-payment)) |
| Size and rate | Body ≤ 64 KiB; per-provider rate limit |

## Phase 09 payment API

The generated development schema at `/api/v1/schema/` describes the implemented routes below. The provider webhook design above remains deferred. Phase 9 has no public callback endpoint (Phase 10 adds the PayWay callback below). Staff choose a test scenario, the server-side simulator generates an authenticated event, and the service independently queries the original transaction. The mock adapter has no bank connection.

Use the existing authenticated session and CSRF header for writes. Paths are relative to `/api/v1/`. Money values are decimal strings in the order currency. Order detail includes `server_time`, `expires_at`, `can_retry_payment`, `mock_enabled`, `payments`, `refunds` and `payment_balances` grouped by currency. Every verified receipt counts toward captured funds, including exceptions. Only completed refunds reduce the net. Staff see evidence recorded and job history through payment detail. The API omits raw gateway payloads and evidence from that view.

| Route | Access and contract |
| --- | --- |
| `GET orders/{id}/` | Existing order visibility rules. The customer and POS poll the backend. Responses disable storage in caches. |
| `POST orders/{id}/payments/retry/` | Authorized shopper, originating POS operator or authorized payment staff. Send `attempt_id` and `idempotency_key`. Only the latest failed or expired attempt is eligible during an active hold. Replay the same pair after a lost response. |
| `POST payments/mock/confirm/` | Development staff with `manage_payments` and order access. Send `order_id`, `attempt_id`, a unique `event_reference` and `outcome`. Receipt fields from clients are rejected. |
| `POST payments/mock/resolve/` | The same staff access, plus `refund_orders` for verified late or extra charges. Send `order_id`, `attempt_id`, `resolution` (`UNPAID` or `REFUNDED`), `reference` and `evidence`. |
| `POST orders/{id}/actions/` | Existing actions. For a regular refund send `action=refund`, a unique `reference`, `amount`, evidence for noncash payments, and `return_id` for returned merchandise. Requires `manage_returns` and `refund_orders`. A simulated refund can use `mock_refund_failure=true` to exercise a decline. Inspect the refund status after the response. |
| `GET admin/payments/` | Requires `manage_payments`. Accepts `day=YYYY-MM-DD`, `scope=day\|all\|pending\|open`, `search` and `page`. 25 attempts per page. Daily currency balances and closing counts use the selected day. Open exceptions span dates. |
| `GET admin/payments/{id}/` | Payment staff. Attempt, events, exceptions, refunds, settlements and jobs. |
| `POST admin/payments/{id}/settlements/` | Payment staff. Send a short `reference`, `amount`, `currency` and `evidence`. Optional `business_date` and `refund_id`. Returns 201 on creation and 200 for an identical retry. A variance opens an exception. COD writes share the existing courier ledger. |
| `POST admin/payment-exceptions/{id}/acknowledge/` | Payment staff. Send `evidence`. An acknowledgment cannot settle uncertain charges or pending refunds. |

### Development simulation

Django registers the two mock routes and the retry route only for an enabled development or test simulation. The service, worker and adapter also check the environment, debug setting and enable flags at runtime. Production and staging expose no payment simulator. No signed provider payload is sent from the browser.

For an existing attempt, an authorized operator can simulate a timeout using the following request body. Use the current IDs. Reusing a reference for a different scenario on the same attempt returns a conflict.

```json
{"order_id": 41, "attempt_id": 52, "event_reference": "demo-52-check-1", "outcome": "TIMEOUT"}
```

Scenario names are `PENDING`, `SUCCESS`, `FAILED`, `EXPIRED`, `TIMEOUT`, `DUPLICATE`, `LATE`, `DOUBLE_CHARGE`, `MISMATCH_REFERENCE`, `MISMATCH_AMOUNT`, `MISMATCH_CURRENCY` and `MISMATCH_MERCHANT`. See [payment operations](../payments.md) for recovery and reconciliation.

## Phase 10 KHQR provider API (ABA PayWay)

Added in Phase 10. Off unless `SMCS_PAYWAY_ENABLED` and its settings are valid; see [payment-provider.md](../integrations/payment-provider.md). Paths are relative to `/api/v1/`.

| Route | Access and contract |
| --- | --- |
| `GET capabilities/` | Public. Adds `khqr_method` (`KHQR`, `KHQR_MOCK` or `null`) and `khqr_sandbox`. The storefront offers exactly that method. |
| `POST orders/` | `payment_method=KHQR` is accepted only while PayWay is enabled; otherwise 400 on `payment_method`. |
| `GET orders/{id}/` | Adds `payment_handoff` (`attempt_id`, `has_qr_image`, `deeplink`, `expires_at`, `sandbox`) for an open provider attempt, else `null`; `khqr_enabled`; `payment_sandbox`. The QR text itself is never returned. |
| `GET orders/{id}/payments/qr/` | The order's customer or payment staff. The provider's PNG for the open attempt, `Cache-Control: private, no-store`; 404 when there is none. |
| `POST orders/{id}/payments/check/` | The order's customer, originating POS operator or payment staff. Asks the provider for the status now and returns the order. Throttled to 20 per minute per account. |
| `POST orders/{id}/payments/retry/` | As in Phase 09, now for either KHQR method. A PayWay retry needs at least 5 minutes left in the hold. |
| `POST payments/payway/callback/` | PayWay only: no session, no CSRF, throttled to 120 per minute per address, body at most 16 KB. Records the body once and triggers a status check; never marks an order paid. 200 for known and unknown references alike, 400 for malformed, 401 for a bad optional signature, 404 when PayWay is off. |
| `POST payments/resolve/` | Close a payment review with evidence. Simulator attempts: payment staff in development. KHQR attempts: owner capability `resolve_provider_payments`. Same body as `payments/mock/resolve/`. A KHQR `REFUNDED` resolution records a completed manual refund; nothing is sent to PayWay. |
| `GET admin/payments/{id}/` | Adds `can_resolve` for the signed-in staff member. |

Customer routes are registered only where the simulator or PayWay can be switched on, so staging and production without PayWay still expose none of them.

## Phase 11 POS, cash register and receipt API

Added in Phase 11. Paths are relative to `/api/v1/`. Writes use the session and CSRF header. Money values are decimal strings in the register or order currency; riel amounts must be whole. A cashier has `create_pos` and `fulfill_orders`; `manage_store` and `review_cash_escalations` belong to the owner, who may delegate them.

| Route | Access and contract |
| --- | --- |
| `GET pos/shifts/` | `create_pos`. Returns `current` (this cashier's open shift or `null`), `drawer` (`sales`, `refunds`, `paid_in`, `paid_out`, `expected`, `sale_count`, `owner_review_above`, `movements`), `recent` closed shifts, `registers`, `busy_registers` and `discount` (`allowed`, `unlimited`, `rate`, D-07). |
| `POST pos/shifts/` | Open with `register_id` and `opening_float`. 400 when this cashier or that register already has an open shift, or the register is switched off. Close with `{"action": "close", "closing_count": "…"}`. The shift returns with `expected_count`, `discrepancy`, `review_level` (`""`, `MANAGER` or `OWNER`, D-08) and `needs_review`. |
| `POST pos/cash-movements/` | `create_pos` with an open shift. Send `kind` (`PAID_IN` or `PAID_OUT`), `amount`, `reason` and `idempotency_key` (8–120 characters). 201 on creation, 200 for an identical retry, 400 when the same key has another body or a paid-out exceeds the drawer. |
| `POST pos/lookup/` | `create_pos`. Send `code`: a SKU (any case), barcode, serial number or IMEI. Returns `product`, `variant_id`, `unit` (for a device), `sellable` and `reason`. 404 when nothing matches. POST keeps device identifiers out of URLs and logs. Throttled per account. |
| `POST pos/sales/` | `create_pos` with an open shift in the sale currency. Send `items` (`variant_id`, `quantity`, `unit_id` for a device), `expected_total`, `idempotency_key`, `payment_method` (`CASH`, `KHQR` or `KHQR_MOCK`), `cash_received` for cash, and optional `discount` with `discount_reason`, `name` and `phone`. Cash completes the order, payment, stock movement and receipt in one transaction. KHQR reserves the stock and waits for verification. 201 on creation; the same key and body return the original sale with 200. 400 for short tender, a shift in another currency, a discount without a reason or above the limit; 403 when a cashier sends a discount; 409 for a reserved, damaged or already sold unit. Nothing is saved when a sale is refused. |
| `GET pos/sales/open/` | `create_pos`. This cashier's POS orders waiting for payment or handover, up to 20, to resume after a lost connection. |
| `POST orders/{id}/payments/cancel/` | The originating cashier or payment staff. Cancels an unpaid POS KHQR sale: SMCS closes the QR and asks the provider once, then releases the hold. 409 when the payment was verified or is under review, or the provider does not answer (the items stay reserved). Registered only where KHQR can run. |
| `POST pos/pickup/` | `fulfill_orders`. Send `pickup_code`. Returns the online pickup order with `amount_due`. Collect with `orders/{id}/actions/` `action=collect` and hand over with `action=fulfill` and the `pickup_code`. Pickup never creates a POS sale. Throttled per account. |
| `GET orders/{id}/receipt/` | The order's customer or authorized staff. The receipt as issued: `number`, `issued_at`, `store`, `lines` with masked devices and warranty, totals, `payments` with `cash_received` and `change`, and `refunds`. 409 before a payment is verified. Reprints never change the order or the receipt. |
| `GET admin/cash-shifts/` | `manage_payments`. Closed shifts with review levels, open shifts and `can_review_owner_level`. |
| `POST admin/cash-shifts/` | `manage_payments` for a manager-level review; `review_cash_escalations` for an owner-level one. Send `shift_id` and `note`. 204. |
| `GET`/`POST admin/registers/`, `PATCH admin/registers/{id}/` | `manage_store`. A register has a unique `name`, a `currency` and `active`. Its currency cannot change once it has shifts, and it cannot be switched off while a shift is open. |
| `GET`/`PUT admin/store-profile/` | `manage_store`. Store `name`, `address`, `phone` and `receipt_note` printed on new receipts. |

Order detail adds `amount_due` and `receipt_number`. Admin variants accept an optional unique `barcode` (letters, digits and hyphens, stored in upper case; blank means none).

## Generated client

The frontend packages use a TypeScript client generated from the OpenAPI document (`frontend/packages/api-client`). Generated code is not edited by hand; regenerating it is part of the contract-change checklist.
