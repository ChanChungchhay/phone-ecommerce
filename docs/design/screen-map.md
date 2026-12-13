# SMCS screen map and page inventory

**Phase:** 02 — Brand, UX research, wireframes and motion
**Status:** Proposed. Covers every V1 route of the storefront, POS and admin, with component hierarchy in §9. Data and actions name the `operationId`s in [openapi.yaml](../api/openapi.yaml); access names permission keys from [role-matrix.md](../business/role-matrix.md). Journeys: [journeys.md](journeys.md). Components: [design-system.md §7](design-system.md#7-component-inventory).

The tables use a fixed format that [check_phase02.py](../phase-status/checks/check_phase02.py) verifies: every operation exists, every exit points to a real screen, every screen is reachable and has a way out, and every data screen designs its loading and error states.

## 1 How to read this map

| Column | Meaning |
| --- | --- |
| ID | `SF-` storefront, `ST-` shared staff, `POS-` point of sale, `AD-` admin |
| Nav | `global`: the surface's global navigation is shown (§2). `focused`: global navigation is hidden; the listed exits are the only ways out (checkout, payment, dialogs, sign-in) |
| Loads | Operations called to render the screen |
| Actions | Operations triggered by the user on this screen |
| States | Designed states. Shared vocabulary: loading, empty, error, offline, disabled, success, denied, not-found, conflict, plus screen-specific states |
| Exits | Screens reachable by a visible control on this screen (not counting global navigation) |
| Proto | Static prototype in [prototypes/](prototypes/index.html), where one exists |

## 2 Navigation model

Entry points: SF-01, SF-12, SF-26, SF-27, ST-01, ST-02

- SF-12 and ST-02 are opened from links in emails (password reset, staff invitation). SF-26 and SF-27 are shown for unknown routes and server or network failures on any route.

| Nav set | Shown on | Targets |
| --- | --- | --- |
| storefront-global | `SF-` screens with Nav = global (top bar, mobile bottom bar, footer) | SF-01, SF-02, SF-03, SF-04, SF-06, SF-07, SF-08, SF-09, SF-17, SF-22, SF-23, SF-24, SF-25 |
| pos-global | `POS-` screens with Nav = global (top bar tabs) | POS-02, POS-06, POS-08, POS-09, ST-01 |
| admin-global | `AD-` screens with Nav = global (sidebar, filtered by permission; account menu) | AD-01, AD-02, AD-04, AD-05, AD-06, AD-07, AD-08, AD-09, AD-10, AD-12, AD-13, AD-14, AD-16, AD-17, AD-19, AD-21, AD-23, AD-25, AD-26, AD-27, AD-28, AD-29, AD-30, AD-31, AD-32, AD-33, AD-34, AD-35, AD-36, AD-37, AD-38, AD-39, POS-01, ST-01 |

Signed-in customers see SF-17 (Account) where guests see SF-09 (Sign in). Admin sidebar items appear only when the user holds the screen's access permission; the API enforces the same permission (AT-BR27-1).

Global data on every surface: `getCsrfToken` (before the first unsafe request), `getMe` (session and preferences), `logout` (account menu). Storefront also loads `getStorefrontConfig` (store name, contact, payment methods, KHR estimate rate, draft-policy flags) and polls `listNotifications` for the header badge when signed in. `receivePaymentCallback` is server-to-server and has no screen.

## 3 Storefront

| ID | Route | Screen | Access | Nav | Loads | Actions | States | Exits | Proto |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SF-01 | `/` | Home | public | global | `listBanners`, `listProducts`, `listBrands`, `listCategories` | `addWishlistItem` | loading, error, empty (no banners: static hero), offline, featured-vs-best-sellers (D-32) | SF-02, SF-03, SF-04, SF-05, SF-06, SF-23, SF-25 | [home](prototypes/storefront-home.html) |
| SF-02 | `/shop?q&brand&category&condition&storage&price&sort&page` | Shop and search | public | global | `listProducts`, `getCatalogFacets` | `addWishlistItem` | loading, error, empty, filtered-empty, offline, out-of-stock cards | SF-05, SF-06, SF-03, SF-04 | [shop](prototypes/storefront-shop.html) |
| SF-03 | `/brands/:slug` | Brand | public | global | `listProducts`, `getCatalogFacets`, `listBrands` | `addWishlistItem` | loading, error, empty, not-found | SF-05, SF-02 | — |
| SF-04 | `/categories/:slug` | Category | public | global | `listProducts`, `getCatalogFacets`, `listCategories` | `addWishlistItem` | loading, error, empty, not-found | SF-05, SF-02 | — |
| SF-05 | `/products/:slug?variant=` | Product detail | public | global | `getProduct`, `listCompatibleProducts`, `getAvailability` | `setCartItem`, `addWishlistItem` | loading, error, not-found, out-of-stock, variant-unavailable, used-unit, demo-warranty, added (success), offline | SF-08, SF-06, SF-05, SF-02, SF-24 | [product](prototypes/storefront-product.html) |
| SF-06 | `/compare?items=` | Comparison (2–3) | public | global | `compareProducts` | `setCartItem` | loading, error, empty (fewer than 2), unknown-values, differences-only | SF-05, SF-02 | — |
| SF-07 | `/account/wishlist` | Wishlist | customer | global | `listWishlist` | `removeWishlistItem` | loading, error, empty, denied (guest → sign in), out-of-stock item | SF-05, SF-02, SF-09 | — |
| SF-08 | `/cart` | Cart | public (guest cart local, D-20) | global | `getCart`, `getAvailability` | `setCartItem`, `removeCartItem` | loading, error, empty, price-changed line, out-of-stock line, guest-notice, offline | SF-13, SF-09, SF-05, SF-02 | [checkout](prototypes/storefront-checkout.html) |
| SF-09 | `/sign-in?next=` | Sign in | public | focused | — | `login`, `mergeCart` | error (generic credentials), rate-limited, success (redirect to `next`) | SF-10, SF-11, SF-13, SF-01 | [states](prototypes/states.html) |
| SF-10 | `/register?next=` | Register | public | focused | — | `registerCustomer`, `mergeCart` | error, validation, success | SF-09, SF-24, SF-01, SF-13 | — |
| SF-11 | `/forgot-password` | Forgot password | public | focused | — | `requestPasswordReset` | error, rate-limited, success (same message whether or not the account exists) | SF-09, SF-01 | — |
| SF-12 | `/reset-password?token=` | Reset password | public (email link) | focused | — | `confirmPasswordReset` | error, invalid-or-expired token, success | SF-09, SF-11 | — |
| SF-13 | `/checkout` | Checkout (fulfillment, address, payment, review) | customer | focused | `getCart`, `listAddresses`, `listDeliveryZones` | `quoteCheckout`, `createAddress`, `placeOrder` | loading, error, price-changed (reconfirm), out-of-stock line, cod-unavailable (disabled), pickup-info, submitting, offline | SF-14, SF-15, SF-08, SF-18, SF-24, SF-25 | [checkout](prototypes/storefront-checkout.html) |
| SF-14 | `/orders/:ref/pay` | KHQR payment | customer (own order) | focused | `getMyOrder`, `getPaymentAttempt` | `createPaymentAttempt`, `cancelPaymentAttempt`, `simulateMockPayment` (development only) | loading, error, pending, verifying, paid (success), expired, failed, in-review, test-mode, offline | SF-15, SF-16, SF-23 | [payment](prototypes/storefront-payment.html) |
| SF-15 | `/account/orders/:ref` | Order detail and tracking | customer (own order) | global | `getMyOrder` | `cancelMyOrder`, `getMyOrderReceipt` | loading, error, not-found (other customer), awaiting-payment, ready-for-pickup (code), cod-unpaid, cancel-confirm, conflict | SF-14, SF-19, SF-16, SF-23, SF-25 | [payment](prototypes/storefront-payment.html) |
| SF-16 | `/account/orders` | Orders | customer | global | `listMyOrders` | — | loading, error, empty | SF-15, SF-02 | — |
| SF-17 | `/account` | Profile and preferences | customer | global | `getNotificationPreferences` | `updateMe`, `setNotificationPreferences`, `requestAccountDeletion`, `logout` | loading, error, success, deletion-confirm | SF-16, SF-18, SF-07, SF-20, SF-21, SF-22, SF-28, SF-01 | — |
| SF-18 | `/account/addresses` | Addresses | customer | global | `listAddresses`, `listDeliveryZones` | `createAddress`, `updateAddress`, `archiveAddress` | loading, error, empty, validation, archive-confirm | SF-17, SF-13 | — |
| SF-19 | `/account/orders/:ref/return` | Request a return | customer (own order) | focused | `getMyOrder`, `getContentPage` | `createReturnRequest` | loading, error, window-closed, not-returnable, validation, success | SF-20, SF-15, SF-24 | — |
| SF-20 | `/account/returns` | Returns | customer | global | `listMyReturns` | `cancelMyReturn` | loading, error, empty, cancel-confirm | SF-15, SF-17 | — |
| SF-21 | `/account/warranties` | Warranties | customer | global | `listMyWarranties` | — | loading, error, empty, demo-term label | SF-15, SF-24, SF-23 | — |
| SF-22 | `/account/notifications` | Notifications | customer | global | `listNotifications` | `markNotificationRead` | loading, error, empty | SF-15, SF-17 | — |
| SF-23 | `/support` | Support and contact | public | global | `getContentPage` | — | loading, error, draft-policy | SF-24, SF-25, SF-16, SF-01 | — |
| SF-24 | `/policies/:slug` | Policy page (delivery, returns, privacy, warranty, terms) | public | global | `getContentPage` | — | loading, error, not-found, draft-policy banner (D-04) | SF-23, SF-24, SF-01 | — |
| SF-25 | `/pickup` | Store pickup and visiting | public | global | `getContentPage` | — | loading, error, draft-policy | SF-02, SF-23, SF-16 | — |
| SF-26 | `*` | Not found | public | global | — | — | not-found | SF-01, SF-02, SF-23 | [states](prototypes/states.html) |
| SF-27 | (any route) | Server error or offline | public | global | — | — | error, offline (retry) | SF-01, SF-23 | [states](prototypes/states.html) |
| SF-28 | `/account/security` | Change password | customer | global | — | `changePassword` | error, validation, success | SF-17 | — |

## 4 Shared staff screens

| ID | Route | Screen | Access | Nav | Loads | Actions | States | Exits | Proto |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ST-01 | `/staff/sign-in?next=` | Staff sign-in | staff | focused | — | `login` | error (generic), rate-limited, customer-account (rejected), success (route by role) | POS-01, AD-01, ST-03 | — |
| ST-02 | `/staff/invite?token=` | Accept invitation, set password | staff (email link) | focused | — | `confirmPasswordReset` | error, invalid-or-expired token, success | ST-01 | — |
| ST-03 | `/staff/denied` | Access denied | staff | focused | — | `logout` | denied (names the permission needed), error (sign-out failed: retry) | ST-01, AD-01, POS-02 | [states](prototypes/states.html) |

## 5 POS

All POS screens show a blocking offline banner when the server cannot be reached: sales need the server (no offline POS in V1).

| ID | Route | Screen | Access | Nav | Loads | Actions | States | Exits | Proto |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POS-01 | `/pos/register` | Register and open shift | pos.shift | focused | `listRegisters`, `getCurrentShift` | `openShift` | loading, error, offline, shift-open-elsewhere (conflict), success | POS-02, POS-09, ST-01 | — |
| POS-02 | `/pos/sell` | Sell: search, scan, cart | pos.sell | global | `getCurrentShift` | `posLookup`, `quotePosSale`, `reservePosSale` | loading, error, offline, empty cart, unknown-identifier, unit-reserved, out-of-stock, price-changed, shift-not-open (→ POS-01) | POS-03, POS-04, POS-05, POS-11, POS-01 | [pos](prototypes/pos-sell.html) |
| POS-03 | dialog on `/pos/sell` | Unit scan (serialized items) | pos.sell | focused | — | `posLookup` | error, unknown-identifier, unit-reserved, wrong-variant, invalid IMEI (Luhn), success | POS-02 | [pos](prototypes/pos-sell.html) |
| POS-04 | dialog on `/pos/sell` | Cash payment | pos.sell, payments.cash_capture | focused | — | `quotePosSale`, `completePosCashSale` | error, insufficient-tender (disabled), price-changed, out-of-stock, submitting, offline, success | POS-07, POS-02 | [pos](prototypes/pos-sell.html) |
| POS-05 | `/pos/orders/:ref/payment` | KHQR at the counter, then handover | pos.sell | focused | `getPaymentAttempt` | `createPosPaymentAttempt`, `posHandover`, `posCancelOrder` | loading, error, offline, pending, verifying, paid, expired, failed, in-review, test-mode, identifier-mismatch | POS-07, POS-06, POS-02 | — |
| POS-06 | `/pos/pending` | Awaiting payment or handover | pos.sell | global | `listAwaitingHandover` | `posCancelOrder` | loading, error, empty, offline | POS-05, POS-10, POS-02 | — |
| POS-07 | `/pos/orders/:ref/receipt` | Receipt | pos.sell | focused | `getPosReceipt` | `recordReceiptReprint` | loading, error, print-failed (reprint), reprint-banner, offline | POS-02, POS-06 | [pos](prototypes/pos-sell.html) |
| POS-08 | `/pos/pickups` | Pickup lookup | orders.pickup_handover | global | — | `lookupPickup` | error, not-found, not-ready, already-collected, hold-expired, rate-limited, offline | POS-10, POS-02 | — |
| POS-09 | `/pos/shift` | Shift summary and close | pos.shift | global | `getCurrentShift`, `getShiftSummary` | `recordCashMovement`, `closeShift` | loading, error, offline, open-orders warning, discrepancy, success | POS-12, POS-01, ST-01, POS-02 | — |
| POS-10 | `/pos/pickups/:ref` | Pickup handover (original order) | orders.pickup_handover | focused | — | `posHandover`, `createPosPaymentAttempt` | error, outstanding-amount, identifier-mismatch, verification-required, conflict, success | POS-07, POS-05, POS-08 | — |
| POS-11 | dialog on `/pos/sell` | Discount approval (manager re-authenticates) | pos.discount, pos.discount_approve | focused | — | `quotePosSale` (approval token: open gap GAP-01) | error, over-limit, denied, success | POS-02 | — |
| POS-12 | dialog on `/pos/shift` | Paid in / paid out | pos.shift | focused | — | `recordCashMovement` | error, validation, success | POS-09 | — |

## 6 Admin

| ID | Route | Screen | Access | Nav | Loads | Actions | States | Exits | Proto |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AD-01 | `/admin` | Dashboard | reports.sales, orders.view | global | `getDashboard`, `listLowStock` | — | loading, error, empty queues, profit-hidden (no reports.profit), stale | AD-19, AD-09, AD-26, AD-23, AD-13, AD-33 | [admin](prototypes/admin-orders.html) |
| AD-02 | `/admin/catalog/products` | Products | catalog.edit | global | `adminListProducts` | `createProduct` | loading, error, empty, filtered-empty | AD-03 | — |
| AD-03 | `/admin/catalog/products/:id` | Product editor (details, variants, specs, media, compatibility, publish) | catalog.edit, catalog.publish | global | `adminGetProduct`, `adminListBrands`, `adminListCategories`, `listSpecDefinitions`, `listWarrantyTerms`, `listMedia` | `updateProduct`, `createVariant`, `updateVariant`, `setProductSpecs`, `setProductMedia`, `setCompatibility`, `publishProduct`, `archiveProduct`, `uploadMedia` | loading, error, publish-blockers, tracking-mode-locked, version-conflict, unsaved-changes, archive-confirm, success | AD-02, AD-08, AD-06, AD-10 | — |
| AD-04 | `/admin/catalog/taxonomy` | Brands and categories | catalog.edit | global | `adminListBrands`, `adminListCategories` | `createBrand`, `updateBrand`, `createCategory`, `updateCategory` | loading, error, empty, archive-confirm | AD-02 | — |
| AD-05 | `/admin/catalog/specs` | Specification definitions | catalog.edit | global | `listSpecDefinitions` | `createSpecDefinition` | loading, error, empty, validation | AD-02 | — |
| AD-06 | `/admin/catalog/media` | Media library | catalog.edit | global | `listMedia` | `uploadMedia` | loading, error, empty, upload-rejected (type/size), placeholder-flag, license-missing | AD-03 | — |
| AD-07 | `/admin/catalog/warranty-terms` | Warranty terms | catalog.edit, settings.commerce | global | `listWarrantyTerms` | `createWarrantyTermVersion` | loading, error, empty, demo-term label | AD-03, AD-31 | — |
| AD-08 | `/admin/pricing` | Prices and exchange rates | catalog.edit, pricing.change, settings.currency | global | `adminListProducts`, `listVariantPrices`, `listExchangeRates` | `setVariantPrice`, `createExchangeRate` | loading, error, empty, future-effective, confirm-change | AD-03 | — |
| AD-09 | `/admin/inventory` | Stock balances | orders.view, inventory.count | global | `listBalances`, `listLowStock` | — | loading, error, empty, low-stock, cost-hidden (no catalog.view_cost) | AD-10, AD-12, AD-13, AD-14, AD-17 | — |
| AD-10 | `/admin/inventory/units` | Units | orders.view, inventory.count | global | `listUnits` | `lookupIdentifier` | loading, error, empty, identifier-not-found, masked-identifiers | AD-11 | — |
| AD-11 | `/admin/inventory/units/:ref` | Unit detail and inspection | inventory.inspect, inventory.adjust_request | global | `getUnit` | `recordInspection`, `setUnitMedia`, `applyUnitAction`, `uploadMedia` | loading, error, not-found, masked-identifier, quarantine-confirm, version-conflict, success | AD-10, AD-20, AD-12 | — |
| AD-12 | `/admin/inventory/movements` | Movement ledger | orders.view, inventory.count | global | `listMovements` | — | loading, error, empty | AD-11, AD-20, AD-18 | — |
| AD-13 | `/admin/inventory/adjustments` | Adjustments | inventory.adjust_request, inventory.adjust_approve | global | `listAdjustments` | `requestAdjustment`, `approveAdjustment`, `rejectAdjustment` | loading, error, empty, self-approval-blocked, reason-required, approve-confirm | AD-09, AD-12 | — |
| AD-14 | `/admin/inventory/counts` | Stock counts | inventory.count | global | `listCountSessions` | `createCountSession` | loading, error, empty | AD-15, AD-09 | — |
| AD-15 | `/admin/inventory/counts/:id` | Count session (scan, lines, submit, approve) | inventory.count, inventory.adjust_approve | global | `getCountSession` | `recordCountScans`, `setCountLines`, `submitCountSession`, `approveCountSession` | loading, error, unexpected-unit, unknown-identifier, moved-during-count, self-approval-blocked, success | AD-14, AD-13 | — |
| AD-16 | `/admin/purchasing/suppliers` | Suppliers | purchasing.suppliers | global | `listSuppliers` | `createSupplier`, `updateSupplier` | loading, error, empty, archive-confirm | AD-17 | — |
| AD-17 | `/admin/purchasing/orders` | Purchase orders | purchasing.create_po, purchasing.receive | global | `listPurchaseOrders`, `listSuppliers` | `createPurchaseOrder` | loading, error, empty | AD-18, AD-16 | — |
| AD-18 | `/admin/purchasing/orders/:id` | Purchase order and goods receipt | purchasing.create_po, purchasing.receive | global | `getPurchaseOrder`, `listGoodsReceipts` | `updatePurchaseOrder`, `approvePurchaseOrder`, `cancelPurchaseOrder`, `closePurchaseOrder`, `postGoodsReceipt` | loading, error, duplicate-identifier (IDENTIFIER_CONFLICT), invalid-IMEI, partial-receipt, quarantine-reason, version-conflict, success | AD-17, AD-11, AD-10, AD-09 | — |
| AD-19 | `/admin/orders?status&channel&method` | Orders | orders.view | global | `adminListOrders` | `createExport` | loading, error, empty, filtered-empty, table-collapse | AD-20 | [admin](prototypes/admin-orders.html) |
| AD-20 | `/admin/orders/:ref` | Order detail (timeline, allocation, fulfillment, payments, COD) | orders.view, orders.fulfill | global | `adminGetOrder` | `setAllocations`, `applyFulfillmentAction`, `adminCancelOrder`, `reinstateOrder`, `recordCodCollection`, `recheckPaymentAttempt`, `manualConfirmPayment`, `requestRefund`, `adminCreateReturn` | loading, error, not-found, actions-from-allowed_actions, invalid-transition, identifier-mismatch, cancel-confirm, version-conflict, success | AD-19, AD-22, AD-11, AD-24, AD-27, AD-26 | [admin](prototypes/admin-orders.html) |
| AD-21 | `/admin/customers` | Customers | customers.view | global | `listCustomers` | `createExport` | loading, error, empty, pii-export-confirm | AD-22 | — |
| AD-22 | `/admin/customers/:id` | Customer detail (access audited) | customers.view | global | `getCustomer` | — | loading, error, not-found, audit-notice | AD-20, AD-21 | — |
| AD-23 | `/admin/returns` | Returns queue | returns.receive, returns.inspect | global | `adminListReturns` | `adminCreateReturn` | loading, error, empty | AD-24 | — |
| AD-24 | `/admin/returns/:id` | Return detail: receive, inspect, decide | returns.receive, returns.inspect | global | `adminGetReturn` | `receiveReturn`, `recordReturnLineInspection`, `approveReturn`, `rejectReturn`, `requestRefund` | loading, error, not-found, wrong-identifier, inspection-required, window-closed, success | AD-23, AD-20, AD-27 | — |
| AD-25 | `/admin/payments` | Payment attempts | payments.exception_resolve, reports.sales | global | `adminListPaymentAttempts` | `recheckPaymentAttempt`, `manualConfirmPayment` | loading, error, empty, pending-review, manual-confirm (evidence + reason) | AD-20, AD-26 | — |
| AD-26 | `/admin/payments/exceptions` | Payment exceptions | payments.exception_resolve | global | `listPaymentExceptions` | `resolvePaymentException`, `reinstateOrder` | loading, error, empty, resolution-confirm | AD-20, AD-27 | — |
| AD-27 | `/admin/payments/refunds` | Refunds | refunds.request, refunds.approve | global | `listRefunds` | `requestRefund`, `approveRefund`, `rejectRefund`, `executeRefund` | loading, error, empty, over-limit (APPROVAL_REQUIRED), self-approval-blocked, provider-unsupported (manual), failed, confirm | AD-20, AD-24 | — |
| AD-28 | `/admin/payments/cod` | COD remittances | payments.cod_record | global | `listCodRemittances` | `createCodRemittance`, `receiveCodRemittance` | loading, error, empty, discrepancy | AD-20 | — |
| AD-29 | `/admin/payments/reconciliation` | Reconciliation batches | payments.exception_resolve | global | `listReconciliationBatches`, `getReconciliationBatch` | `createReconciliationBatch`, `approveReconciliationBatch` | loading, error, empty, mismatches, blocked-for-live (D-36) | AD-26 | — |
| AD-30 | `/admin/pos/shifts` | Shift review | pos.shift_review | global | `listShifts`, `getShiftSummary` | `reviewShift` | loading, error, empty, discrepancy, self-review-blocked | AD-33 | — |
| AD-31 | `/admin/warranty` | Warranty lookup | warranty.lookup | global | — | `lookupWarranty`, `lookupIdentifier` | error, not-found, expired, demo-term | AD-20, AD-11 | — |
| AD-32 | `/admin/content` | Banners and content pages | settings.store | global | `adminListBanners`, `adminListContentPages`, `adminGetContentPage` | `createBanner`, `updateBanner`, `saveContentPage`, `uploadMedia` | loading, error, empty, draft, policy-not-approved, schedule-preview | AD-06 | — |
| AD-33 | `/admin/reports/:report` | Reports (sales, stock, payments) | reports.sales | global | `getSalesReport`, `getStockReport`, `getPaymentsReport` | `createExport` | loading, error, empty, per-currency totals, export-confirm | AD-19, AD-09, AD-25 | — |
| AD-34 | `/admin/settings/store` | Store settings | settings.store | global | `getStoreSettings` | `updateStoreSettings` | loading, error, version-conflict, success | AD-35, AD-36 | — |
| AD-35 | `/admin/settings/policies` | Commerce policies (versions) | settings.commerce | global | `listPolicies` | `publishPolicyVersion` | loading, error, proposed-vs-approved, publish-confirm | AD-34 | — |
| AD-36 | `/admin/settings/delivery-zones` | Delivery zones | settings.commerce | global | `adminListDeliveryZones` | `createDeliveryZone`, `updateDeliveryZone` | loading, error, empty, demo-fees label | AD-34 | — |
| AD-37 | `/admin/settings/staff` | Staff and roles | roles.assign, roles.owner | global | `listStaff`, `listRoles` | `createStaff`, `updateStaff`, `setRolePermissions` | loading, error, empty, last-owner-protected, invitation-sent, confirm | AD-39 | — |
| AD-38 | `/admin/settings/flags` | Feature flags | settings.payment | global | `listFeatureFlags` | `updateFeatureFlag` | loading, error, environment-locked, confirm | AD-34 | — |
| AD-39 | `/admin/audit` | Audit log | audit.view | global | `listAuditEvents` | — | loading, error, empty | AD-37, AD-20 | — |

## 7 Requirement coverage

| Prompt item | Screens |
| --- | --- |
| Storefront: home, shop, brands/categories, detail, comparison | SF-01, SF-02, SF-03, SF-04, SF-05, SF-06 |
| Wishlist, cart | SF-07, SF-08 |
| Auth and recovery | SF-09, SF-10, SF-11, SF-12, SF-28 |
| Checkout, QR, status | SF-13, SF-14, SF-15 |
| Order, profile | SF-15, SF-16, SF-17, SF-18, SF-19, SF-20, SF-21, SF-22 |
| Pickup, support, policies | SF-23, SF-24, SF-25 |
| POS: login/access, register | ST-01, ST-03, POS-01 |
| POS: search, cart, unit picker | POS-02, POS-03, POS-11 |
| POS: payment, receipt, pending payment | POS-04, POS-05, POS-06, POS-07 |
| POS: original-order pickup, shift close | POS-08, POS-10, POS-09, POS-12 |
| Admin: dashboard, catalog | AD-01, AD-02, AD-03, AD-04, AD-05, AD-06, AD-07, AD-08 |
| Admin: stock/units, purchasing, suppliers | AD-09, AD-10, AD-11, AD-12, AD-13, AD-14, AD-15, AD-16, AD-17, AD-18 |
| Admin: orders, customers, returns | AD-19, AD-20, AD-21, AD-22, AD-23, AD-24 |
| Admin: reconciliation, warranty | AD-25, AD-26, AD-27, AD-28, AD-29, AD-30, AD-31 |
| Admin: content, settings, roles, audit, reports | AD-32, AD-33, AD-34, AD-35, AD-36, AD-37, AD-38, AD-39 |
| Shared: not found, server error or offline, staff invitation | SF-26, SF-27, ST-02 |

## 8 Contract changes and open gaps found while mapping screens

Added to [openapi.yaml](../api/openapi.yaml) in this phase (read-only operations the screens above need to load their data; without them those screens would have been dead ends):

| Operation | Screen |
| --- | --- |
| `adminListContentPages`, `adminGetContentPage`, `adminListBanners` | AD-32 |
| `adminListBrands`, `adminListCategories` | AD-03, AD-04 |
| `listMedia` | AD-03, AD-06 |
| `listCountSessions` | AD-14 |
| `adminGetReturn` | AD-24 |
| `listReconciliationBatches` | AD-29 |

Still open:

| ID | Gap | Proposed direction | Decide in |
| --- | --- | --- | --- |
| GAP-01 | `PosCashSaleRequest.discount_approver.approval_token` has no operation that issues it | A POS approval endpoint: the approver signs in on the cashier's device for one action; the server returns a short-lived, single-use token bound to the quote hash, register and amount; audited. Needs a security review. | Phase 04 (auth) and Phase 11 (POS) |
| GAP-02 | Customer return detail has no own operation; SF-19 and SF-20 use `getMyOrder` and `listMyReturns` | Acceptable for V1; add `getMyReturn` if return detail grows | Phase 13 |
| GAP-03 | Staff invitation (ST-02) reuses `confirmPasswordReset` | Confirm in Phase 04 that invitation tokens are a distinct token type with their own expiry | Phase 04 |

## 9 Component hierarchy

Each row lists a screen's regions from top to bottom, separated by `›`. Components inside a region are the IDs from [design-system.md §7](design-system.md#7-component-inventory). Every screen also has its surface shell: storefront C39 (top bar, mobile bottom bar, footer) and C40, POS C39 (top bar tabs) and C40, admin C39 (sidebar, top bar) and C40, plus the C19 toast region. Focused screens (Nav = focused) replace the shell with C39 in its focused form (logo, help, language). The shell is written out only where it differs.

| ID | Hierarchy |
| --- | --- |
| SF-01 | Shell C39, C40 › Hero (C01 ×2, trust strip C09) › Featured (C11 ×8, C21 while loading) › Categories (C11-style tiles) › Brands (C01 links) › Banner (C20) › Support (C01) › Error and offline (C23) |
| SF-02 | Shell C39 › Search and sort (C03, C06) › Filters: desktop sidebar or mobile sheet C14 with C07, applied chips C09 › Results (C11 grid, C21) › Pagination C15 › Empty C22 › Error C23 |
| SF-03 | Shell C39 › Brand header (C20 for content) › Results (C11, C21) › Filters C14 › Pagination C15 › Empty C22 › Error C23 |
| SF-04 | Shell C39 › Category header › Filters C14 › Results (C11, C21) › Pagination C15 › Empty C22 › Error C23 |
| SF-05 | Shell C39 › Breadcrumb › Gallery C12 › Buy box (C10, C08, C05, C09 stock, C01 add, C02 wishlist) › Used-unit details (C09 grade, C13) › Specs C13 › Compatible accessories (C11) › Mobile sticky add C25 › Skeleton C21 › Not found or error C23 |
| SF-06 | Shell C39 › Picked products (C11 compact, C02 remove) › Comparison table C13 › Add another (C06) › Empty C22 › Error C23 |
| SF-07 | Shell C39 › Saved items (C11, C02 remove, C01 add to cart) › Empty C22 › Sign-in prompt (C20) › Error C23 |
| SF-08 | Shell C39 › Cart lines (C10, C05, C09 warnings, C02 remove) › Price-changed and sold-out banners C20 › Summary (C10) › Sticky checkout bar C25 › Empty C22 › Error C23 |
| SF-09 | Focused C39 › Sign-in form (C03 ×2, C01, C20 error) › Links to SF-10 and SF-11 |
| SF-10 | Focused C39 › Registration form (C03, C07 consent, C01) › Field errors C23 |
| SF-11 | Focused C39 › Email form (C03, C01) › Sent confirmation C20 |
| SF-12 | Focused C39 › New password form (C03 ×2, C01) › Expired-link error C23 |
| SF-13 | Focused C39 › Steps C24 › Fulfillment (C07 radio cards) › Address C28 › Payment (C07 radio cards with disabled reasons, C20) › Review (C10 lines, C03 note) › Conflict banners C20 › Sticky place-order bar C25 › Busy C01 loading › Error C23 |
| SF-14 | Focused C39 › KHQR panel C27 (QR, amount, timer, states) › Order summary (C10) › Timeline C26 › Offline banner C20 › Development-only simulate panel (C01, C20) |
| SF-15 | Shell C39 › Order header (C09 statuses) › Timeline C26 › Lines (C10) › Payment panel (C27 when awaiting payment) › Actions (C01 cancel with C17, C01 return) › Error C23 |
| SF-16 | Shell C39 › Orders list (C09, C01 view) › Pagination C15 › Empty C22 › Error C23 |
| SF-17 | Shell C39 › Profile form (C03, C01) › Preferences C40 › Links to SF-18, SF-28 › Error C23 |
| SF-18 | Shell C39 › Address list (C01 edit, C02 delete with C17) › Address form in C18 (C28) › Empty C22 › Error C23 |
| SF-19 | Shell C39 › Eligible lines (C07) › Reason (C06, C03) › Policy banner C20 › Submit C01 › Success (C20) › Error C23 |
| SF-20 | Shell C39 › Returns list (C09) › Empty C22 › Error C23 |
| SF-21 | Shell C39 › Warranties list (C09 active or expired) › Empty C22 › Error C23 |
| SF-22 | Shell C39 › Notifications list (C01 mark read) › Pagination C15 › Empty C22 › Error C23 |
| SF-23 | Shell C39 › Contact details › Message form (C03, C01) › Store hours › Error C23 |
| SF-24 | Shell C39 › Policy body › Draft-policy banner C20 › Version note › Not found C23 |
| SF-25 | Shell C39 › Store details › Map placeholder (asset A-15) › Pickup rules (C20) |
| SF-26 | Shell C39 › Not-found state C23 (C01 home, shop, support) |
| SF-27 | Shell C39 › Server or offline state C23 (C01 retry, support) |
| SF-28 | Shell C39 › Change-password form (C03 ×3, C01) › Field errors C23 |
| ST-01 | Focused C39 › Staff sign-in form (C03 ×2, C01, C20 error) |
| ST-02 | Focused C39 › Set-password form (C03 ×2, C01) › Expired invitation C23 |
| ST-03 | Shell C39 › Denied state C22 (C01 back, sign out) |
| POS-01 | POS C39 › Register picker (C06) › Opening float C04 › Open shift C01 › Error C23 |
| POS-02 | POS C39 › Scanner C31 › Results (C09 stock, product tiles C01) › Cart lines C33 › Totals (C10) and discount entry › Pay bar C25 (cash, KHQR) › Empty C22 › Offline C20 |
| POS-03 | Dialog C17 › Scanner C31 › Unit picker C32 › Reserved or unknown banner C20 › Add C01 |
| POS-04 | Dialog C17 › Amount due (C10) › Tendered C04 › Tender pad C34 › Change due › Complete C01 loading |
| POS-05 | POS C39 › KHQR panel C27 › Cancel and handover actions C01 › Error C23 |
| POS-06 | POS C39 › Queue cards C37 › Empty C22 › Error C23 |
| POS-07 | POS C39 › Success (C20) › Receipt C35 › Print, reprint, new sale C01 |
| POS-08 | POS C39 › Lookup field C31 › Pickup cards C37 › Empty C22 › Error C23 |
| POS-09 | POS C39 › Shift totals (C38) › Counted cash C04 › Variance banner C20 › Close shift C01 with C17 |
| POS-10 | POS C39 › Order summary (C09) › Unit check C31 › Hand over C01 › Payment-required banner C20 › Error C23 |
| POS-11 | Dialog C36 › Amount C04 › Reason C03 › Approver credentials C03 › Approve C01 |
| POS-12 | Dialog C17 › Type (C07) › Amount C04 › Reason C03 › Save C01 |
| AD-01 | Admin C39 › KPI tiles C38 › Recent orders C29 (C09) › Exceptions link (C20) › Loading C21 › Error C23 |
| AD-02 | Admin C39 › Toolbar C30 › Products table C29 (C09) › Pagination C15 › Empty C22 › Error C23 |
| AD-03 | Admin C39 › Tabs C16 › Details form (C03, C06) › Variants table C29 with editor C18 (C04 prices) › Specs (C03, C13) › Media (C12, C18 picker) › Compatibility (C06) › Publish (C01, C17) › Validation errors C23 |
| AD-04 | Admin C39 › Tabs C16 (brands, categories) › Table C29 › Editor C18 (C03) › Empty C22 › Error C23 |
| AD-05 | Admin C39 › Definitions table C29 › Editor C18 (C03, C06) › Empty C22 › Error C23 |
| AD-06 | Admin C39 › Toolbar C30 › Media grid (C12 tiles, C09 placeholder) › Upload C01 › Detail C18 (C03 alt text) › Empty C22 › Error C23 |
| AD-07 | Admin C39 › Terms table C29 › Editor C18 (C03) › Empty C22 › Error C23 |
| AD-08 | Admin C39 › Tabs C16 (prices, exchange rates) › Table C29 › Editor C18 (C04) › Error C23 |
| AD-09 | Admin C39 › Toolbar C30 › Balances table C29 (C09) › Pagination C15 › Empty C22 › Error C23 |
| AD-10 | Admin C39 › Toolbar C30 › Units table C29 (C09) › Pagination C15 › Empty C22 › Error C23 |
| AD-11 | Admin C39 › Unit header (C09) › Inspection form (C03, C06) › Movement history C26 › Error C23 |
| AD-12 | Admin C39 › Toolbar C30 › Ledger table C29 › Pagination C15 › Empty C22 › Error C23 |
| AD-13 | Admin C39 › Toolbar C30 › Adjustments table C29 (C09) › Create C18 (C06, C03 reason) › Approve or reject C17 › Empty C22 › Error C23 |
| AD-14 | Admin C39 › Toolbar C30 › Count sessions table C29 (C09) › Start count C17 › Empty C22 › Error C23 |
| AD-15 | Admin C39 › Scanner C31 › Count lines C29 › Variance summary C20 › Submit and approve C01 with C17 › Error C23 |
| AD-16 | Admin C39 › Suppliers table C29 › Editor C18 (C03) › Empty C22 › Error C23 |
| AD-17 | Admin C39 › Toolbar C30 › Purchase orders table C29 (C09) › Pagination C15 › Empty C22 › Error C23 |
| AD-18 | Admin C39 › PO header (C09) › Lines table C29 (C04) › Receive goods: scanner C31 and unit entry › Confirm C17 › Error C23 |
| AD-19 | Admin C39 › Toolbar C30 › Orders table C29 (C09, collapses to cards under 768 px) › Pagination C15 › Detail drawer C18 › Empty C22 › Error C23 |
| AD-20 | Drawer C18 or page › Status badges C09 › Customer and payment (C01 links) › Lines and allocation (C10) › Timeline C26 › Actions C01 (cancel C17 with reason C03, packed, COD) › Error C23 |
| AD-21 | Admin C39 › Toolbar C30 › Customers table C29 › Pagination C15 › Empty C22 › Error C23 |
| AD-22 | Admin C39 › Access-audited banner C20 › Profile (C09) › Orders C29 › Addresses › Error C23 |
| AD-23 | Admin C39 › Toolbar C30 › Returns table C29 (C09) › Pagination C15 › Empty C22 › Error C23 |
| AD-24 | Admin C39 › Return header (C09) › Receive (C31) › Inspection form (C03, C06) › Decision C01 with C17 › Refund link › Error C23 |
| AD-25 | Admin C39 › Toolbar C30 › Attempts table C29 (C09) › Detail C18 (C26) › Pagination C15 › Empty C22 › Error C23 |
| AD-26 | Admin C39 › Exceptions table C29 (C09) › Resolve C18 (C03 reason, C17 confirm) › Empty C22 › Error C23 |
| AD-27 | Admin C39 › Refunds table C29 (C09) › Create C18 (C04, C03) › Approval C36 › Empty C22 › Error C23 |
| AD-28 | Admin C39 › Remittances table C29 › Record remittance C18 (C04) › Empty C22 › Error C23 |
| AD-29 | Admin C39 › Toolbar C30 › Batches table C29 (C09) › Import C17 › Batch lines C18 › Empty C22 › Error C23 |
| AD-30 | Admin C39 › Shifts table C29 (C09 variance) › Shift detail C18 (C38) › Empty C22 › Error C23 |
| AD-31 | Admin C39 › Lookup C31 › Warranty result (C09, C26) › Not found C22 › Error C23 |
| AD-32 | Admin C39 › Tabs C16 (banners, pages) › Table C29 › Editor C18 (C03, C12 image) › Publish C17 › Empty C22 › Error C23 |
| AD-33 | Admin C39 › Report picker C16 › Filters C30 › KPI tiles C38 › Table C29 › Export C17 › Empty C22 › Error C23 |
| AD-34 | Admin C39 › Settings form (C03, C07) › Save C01 › Error C23 |
| AD-35 | Admin C39 › Policy versions table C29 (C09) › Editor C18 (C03) › Publish C17 › Error C23 |
| AD-36 | Admin C39 › Zones table C29 › Editor C18 (C04 fee, C07) › Empty C22 › Error C23 |
| AD-37 | Admin C39 › Staff table C29 (C09 roles) › Invite C18 (C03, C07 roles) › Disable C17 › Error C23 |
| AD-38 | Admin C39 › Flags table C29 (C07 switch) › Confirm C17 › Error C23 |
| AD-39 | Admin C39 › Toolbar C30 › Audit table C29 › Event detail C18 › Pagination C15 › Empty C22 › Error C23 |
