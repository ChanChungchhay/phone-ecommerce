# SMCS data model: ERD and data dictionary

**Phase:** 01 — Architecture
**Status:** Proposed logical model for MySQL 8.4 / InnoDB. Migrations are written in later phases from this model; any deviation must update this file.

## 1 Conventions

| Topic | Rule |
| --- | --- |
| Primary key | Every table has `id BIGINT AUTO_INCREMENT PRIMARY KEY` (not repeated below). |
| Public reference | Rows exposed in URLs or to providers have a `*_ref` UUID column (Django `UUIDField`, `CHAR(32)` on MySQL), unique. Sequential IDs are never exposed to customers. |
| Human numbers | Orders, receipts, purchase orders, returns, refunds have a `number` from `core_number_sequence` (format `<PREFIX>-<YYYY>-<6 digits>`), unique. |
| Timestamps | `created_at DATETIME(6)` on every table; `updated_at DATETIME(6)` on mutable tables (not repeated below). Stored in UTC. Business dates are computed in `Asia/Phnom_Penh`. |
| Money | `DECIMAL(14,2)` amount + `CHAR(3)` currency on the same row (ADR-0006). Costs `DECIMAL(14,4)`. Rates `DECIMAL(18,6)`. KHR amounts whole riel (CHECK). |
| Quantities | `INT` with `CHECK (… >= 0)` or `> 0` as stated. |
| Enumerations | `VARCHAR(32)` with a CHECK constraint listing allowed values (Django `choices` + `CheckConstraint`). Values are listed in [state-machines.md](state-machines.md) or inline. |
| Optimistic version | Mutable admin aggregates carry `version INT NOT NULL DEFAULT 1`; updates require the expected version (409 `CONFLICT` on mismatch). Stock rows use row locks instead. |
| Partial uniqueness | MySQL has no partial unique indexes. "Unique where …" below is implemented as a functional unique index on a `CASE WHEN … THEN col END` expression or a stored generated column, whichever the Phase 03 Django/MySQL check confirms; NULLs do not collide. |
| Character set | `utf8mb4`, collation `utf8mb4_0900_ai_ci`; identifier columns (`sku`, IMEI, codes) use `utf8mb4_bin` or are normalized upper-case before storage. |
| Foreign keys | `ON DELETE RESTRICT` unless stated. Cross-module FKs use lazy references (ADR-0001). The cross-module FK graph must be acyclic so app migrations have a clean order. A lower-layer table may hold a reference-only FK to a higher-layer table (for example `payments_payment_intent.order_id`) only if the higher module has no FK back to it, and the lower module never imports the higher module's code. Links that would close a cycle are kept on one side only (for example POS sale linkage lives in `pos_sale`, not on the order). |

**Deletion policy codes**

| Code | Meaning |
| --- | --- |
| **AO** | Append-only. No UPDATE or DELETE after insert. Enforced by having no service path and, in staging/production, by granting the runtime database user only `SELECT, INSERT` on the table (migrations run as a separate user). |
| **WO** | Write-once processing fields: row is append-only except named processing columns that move once from an initial to a terminal value. |
| **R** | Never deleted. Lifecycle by status and `archived_at`. |
| **C** | Child rows deleted with a mutable parent (carts, draft documents only). |
| **P** | Purged by a retention job after the stated period. |

## 2 Entity-relationship diagrams

Relationship diagrams per area. Attributes are in the dictionary (§3).

### 2.1 Identity, configuration and catalog

```mermaid
erDiagram
    accounts_user ||--o{ accounts_user_role : has
    accounts_role ||--o{ accounts_user_role : grants
    accounts_role ||--o{ accounts_role_permission : includes
    accounts_user ||--o{ accounts_user_permission : overrides
    accounts_user ||--o{ accounts_address : owns
    locations_delivery_zone ||--o{ accounts_address : "classifies"
    locations_location ||--o{ accounts_user_role : "scopes (optional)"
    catalog_brand ||--o{ catalog_product : makes
    catalog_category ||--o{ catalog_product : groups
    catalog_category ||--o{ catalog_category : parent
    catalog_product ||--|{ catalog_variant : "sold as"
    catalog_warranty_term ||--o{ catalog_product : "default terms"
    catalog_spec_definition ||--o{ catalog_spec_value : defines
    catalog_product ||--o{ catalog_spec_value : describes
    catalog_variant ||--o{ catalog_spec_value : overrides
    catalog_media ||--o{ catalog_product_media : shown
    catalog_product ||--o{ catalog_product_media : gallery
    catalog_product ||--o{ catalog_compatibility : "accessory"
    catalog_product ||--o{ catalog_compatibility : "compatible phone"
    catalog_variant ||--o{ pricing_price : "priced by"
```

### 2.2 Inventory and purchasing

```mermaid
erDiagram
    catalog_variant ||--o{ inventory_balance : stocked
    locations_location ||--o{ inventory_balance : holds
    catalog_variant ||--o{ inventory_unit : "serialized as"
    inventory_unit ||--|{ inventory_unit_identifier : "identified by"
    inventory_unit ||--o{ inventory_inspection : inspected
    inventory_unit ||--o{ inventory_unit_media : photographed
    catalog_media ||--o{ inventory_unit_media : file
    inventory_balance ||--o{ inventory_reservation : "held by"
    inventory_unit ||--o{ inventory_reservation : "listing hold"
    inventory_reservation ||--o{ inventory_allocation : "fixed to unit"
    inventory_unit ||--o{ inventory_allocation : allocated
    inventory_balance ||--o{ inventory_movement : "changed by"
    inventory_unit ||--o{ inventory_movement : "unit history"
    inventory_balance ||--o{ inventory_adjustment_request : corrects
    inventory_count_session ||--|{ inventory_count_line : counts
    inventory_count_session ||--o{ inventory_count_scan : scans
    purchasing_supplier ||--o{ purchasing_purchase_order : supplies
    purchasing_purchase_order ||--|{ purchasing_po_line : orders
    purchasing_purchase_order ||--o{ purchasing_receipt : "received by"
    purchasing_receipt ||--|{ purchasing_receipt_line : contains
    purchasing_po_line ||--o{ purchasing_receipt_line : "fulfilled by"
    purchasing_receipt_line ||--o{ purchasing_receipt_unit : "creates"
    inventory_unit ||--o| purchasing_receipt_unit : "origin"
```

### 2.3 Orders, payments, fulfillment and POS

```mermaid
erDiagram
    accounts_user ||--o{ orders_order : places
    orders_order ||--|{ orders_order_line : contains
    orders_order ||--o{ orders_order_status_history : records
    orders_order ||--o| orders_receipt : "receipted by"
    catalog_variant ||--o{ orders_order_line : "sold as"
    orders_order_line ||--o{ inventory_reservation : reserves
    orders_order_line ||--o{ inventory_allocation : "fulfilled by"
    orders_order ||--|| payments_payment_intent : "paid via"
    payments_payment_intent ||--o{ payments_payment_attempt : tries
    payments_payment_attempt ||--o{ payments_payment_event : "evidenced by"
    payments_payment_intent ||--o{ payments_refund : refunds
    payments_payment_attempt ||--o{ payments_refund : "refunded from"
    payments_payment_intent ||--o{ payments_exception : flags
    payments_cod_remittance ||--|{ payments_cod_remittance_item : covers
    payments_payment_attempt ||--o| payments_cod_remittance_item : "remitted in"
    payments_reconciliation_batch ||--|{ payments_reconciliation_line : lists
    payments_payment_attempt ||--o{ payments_reconciliation_line : "matched to"
    orders_order ||--|| fulfillment_fulfillment : "fulfilled by"
    fulfillment_fulfillment ||--o{ fulfillment_event : records
    pos_register ||--o{ pos_shift : runs
    pos_shift ||--o{ pos_cash_movement : records
    pos_shift ||--o{ pos_sale : "sells / hands over"
    orders_order ||--o| pos_sale : "POS linkage"
    payments_payment_attempt ||--o| pos_cash_movement : "cash in"
    payments_refund ||--o| pos_cash_movement : "cash out"
```

### 2.4 After-sales, notifications and kernel

```mermaid
erDiagram
    orders_order ||--o{ returns_return_request : "returned via"
    returns_return_request ||--|{ returns_return_line : contains
    orders_order_line ||--o{ returns_return_line : "returned qty"
    inventory_unit ||--o{ returns_return_line : "returned unit"
    inventory_inspection ||--o| returns_return_line : "inspection"
    orders_order_line ||--o{ warranty_warranty : covers
    inventory_unit ||--o{ warranty_warranty : "device"
    accounts_user ||--o{ notifications_notification : receives
    core_outbox_event ||--o{ core_processed_event : "consumed"
    core_outbox_event ||--o{ notifications_notification : triggers
    accounts_user ||--o{ audit_event : "acts in"
```

## 3 Data dictionary

Columns `id`, `created_at`, `updated_at` follow §1 and are omitted.

### 3.1 core

#### core_idempotency_record · P (7 days checkout/POS, 24 h other)

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| scope | VARCHAR(64) | N | Operation, e.g. `checkout.create`, `pos.sale.complete` |
| principal_key | VARCHAR(80) | N | `user:<id>`, `provider:<name>`, `anon:<session hash>` |
| idem_key | VARCHAR(80) | N | Client `Idempotency-Key` |
| request_hash | CHAR(64) | N | SHA-256 of canonical request |
| status | VARCHAR(16) | N | `COMPLETED` (only successes are stored) |
| response_status | SMALLINT | N | HTTP status replayed |
| response_body | JSON | N | Replayed body (redacted of secrets; contains no secrets by construction) |
| resource_type / resource_id | VARCHAR(40) / BIGINT | Y | Created resource |
| expires_at | DATETIME(6) | N | Purge after |

Keys: UNIQUE (scope, principal_key, idem_key). Index (expires_at).

#### core_outbox_event · P (done rows after 30 days; DEAD kept until resolved)

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| event_id | CHAR(32) UUID | N | UNIQUE |
| event_type | VARCHAR(64) | N | e.g. `orders.placed` |
| aggregate_type / aggregate_id | VARCHAR(40) / BIGINT | N | Source |
| payload | JSON | N | Schema-versioned, IDs and amounts only |
| status | VARCHAR(16) | N | `PENDING`, `PROCESSING`, `DONE`, `DEAD` |
| attempts | INT | N | ≥ 0 |
| available_at | DATETIME(6) | N | Next eligible time (backoff) |
| lease_owner / lease_until | VARCHAR(64) / DATETIME(6) | Y | Worker lease |
| last_error | VARCHAR(500) | Y | Redacted |
| processed_at | DATETIME(6) | Y | |

Index (status, available_at); (aggregate_type, aggregate_id).

#### core_processed_event · P (with its outbox row)

Columns: `consumer VARCHAR(64)`, `event_id CHAR(32)`, `processed_at`. UNIQUE (consumer, event_id).

#### core_job_lease · R

Columns: `job_name VARCHAR(64)` UNIQUE, `lease_owner VARCHAR(64) NULL`, `lease_until DATETIME(6) NULL`, `last_started_at`, `last_succeeded_at`, `last_error VARCHAR(500)`.

#### core_number_sequence · R

Columns: `name VARCHAR(40)`, `period VARCHAR(8)` (year), `prefix VARCHAR(12)`, `next_value BIGINT ≥ 1`. UNIQUE (name, period). Incremented under row lock inside the business transaction, so numbers are unique; gaps can occur only when a transaction rolls back after numbering, which services avoid by numbering last. Gapless numbering, if required by D-16, is a later decision.

### 3.2 audit

#### audit_event · AO

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| occurred_at | DATETIME(6) | N | |
| actor_type | VARCHAR(16) | N | `USER`, `SYSTEM`, `PROVIDER` |
| actor_user_id | FK accounts_user | Y | |
| action | VARCHAR(80) | N | e.g. `inventory.adjustment.approved`, `reports.export` |
| target_type / target_id | VARCHAR(40) / VARCHAR(64) | N | |
| request_id | CHAR(32) | Y | Correlates with logs |
| before / after | JSON | Y | Redacted diffs |
| reason | VARCHAR(500) | Y | |

Index (target_type, target_id, occurred_at); (actor_user_id, occurred_at); (action, occurred_at).

### 3.3 storeconfig

#### storeconfig_store_profile · R (single row)

`display_name_en`, `display_name_km`, `legal_name` (Y, pending D-16), `tax_id` (Y, pending D-15), `address_en`, `address_km`, `phone`, `email`, `receipt_footer_en/km`, `default_currency CHAR(3)`, `business_timezone VARCHAR(40)` = `Asia/Phnom_Penh`, `version`.

#### storeconfig_policy_version · AO

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| policy_key | VARCHAR(40) | N | See [modules.md §2.3](modules.md#23-storeconfig-layer-0) |
| version | INT | N | ≥ 1 |
| values | JSON | N | Validated against a per-key schema |
| effective_from | DATETIME(6) | N | |
| decision_ref | VARCHAR(8) | Y | D-nn |
| status_label | VARCHAR(16) | N | `PROPOSED` or `APPROVED` (mirrors the decision register) |
| created_by | FK accounts_user | N | |

UNIQUE (policy_key, version). Orders and warranties reference the version they used.

#### storeconfig_feature_flag · R

`key VARCHAR(64)` UNIQUE, `enabled BOOL`, `allowed_environments VARCHAR(64)` (e.g. `development,test`), `updated_by`. The application refuses to enable a flag outside its allowed environments (mock gateway, V2 modules).

#### storeconfig_content_page · R

`slug VARCHAR(64)` UNIQUE (`delivery`, `returns`, `privacy`, `warranty`, `contact`), `title_en/km`, `body_en/km` (sanitized Markdown), `status` (`DRAFT`, `PUBLISHED`), `is_policy_approved BOOL` (false shows the "draft policy" banner, D-04), `version`.

#### storeconfig_banner · R

`title_en/km`, `subtitle_en/km`, `media_id FK catalog_media`, `link_type` (`PRODUCT`, `CATEGORY`, `BRAND`, `URL_INTERNAL`), `link_target VARCHAR(200)`, `starts_at`, `ends_at`, `sort_order`, `is_active`. Banners never carry price rules (D-30).

### 3.4 locations

#### locations_location · R

`code VARCHAR(16)` UNIQUE, `name`, `timezone VARCHAR(40)`, `is_active BOOL`. V1 seeds `MAIN`.

#### locations_delivery_zone · R

`code VARCHAR(32)` UNIQUE, `name_en`, `name_km`, `is_active BOOL`, `fee_amount DECIMAL(14,2)`, `fee_currency CHAR(3)`, `cod_eligible BOOL`, `cod_max_amount DECIMAL(14,2) NULL`, `sort_order`, `version`. CHECK fee_amount ≥ 0. No user foreign keys (changes are recorded in `audit_event`). Orders keep their fee snapshot.

### 3.5 accounts

#### accounts_user · R (anonymized on account deletion, D-39)

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| email | VARCHAR(254) | N | Normalized lower-case; UNIQUE |
| password | VARCHAR(128) | N | Django hash |
| display_name | VARCHAR(120) | N | |
| phone | VARCHAR(32) | Y | E.164 normalized; contact only (D-09) |
| account_type | VARCHAR(16) | N | `CUSTOMER`, `STAFF` |
| is_active | BOOL | N | |
| preferred_language | VARCHAR(2) | N | `en`, `km` |
| preferred_theme | VARCHAR(8) | N | `system`, `light`, `dark` |
| last_login | DATETIME(6) | Y | |
| anonymized_at | DATETIME(6) | Y | |

Index (account_type, is_active).

#### accounts_role · R

`code VARCHAR(32)` UNIQUE (`owner`, `manager`, `cashier`, `stock_keeper`, `customer`), `name_en/km`, `is_system BOOL`.

#### accounts_role_permission · R (rows replaced by owner action, audited)

`role_id FK`, `permission_key VARCHAR(64)` (validated against the code registry), `limit_json JSON NULL` (e.g. `{"max_refund": {"amount":"100.00","currency":"USD"}}`). UNIQUE (role_id, permission_key).

#### accounts_user_role · R

`user_id FK`, `role_id FK`, `location_id FK NULL` (NULL = all), `granted_by FK accounts_user`, `granted_at`, `revoked_at NULL`. UNIQUE where active: (user_id, role_id, location_key) with `location_key = COALESCE(location_id, 0)` and `revoked_at IS NULL`.

#### accounts_user_permission · R

`user_id`, `permission_key`, `effect` (`ALLOW`, `DENY`), `limit_json NULL`, `granted_by`, `revoked_at NULL`. UNIQUE where active: (user_id, permission_key).

#### accounts_address · R (archived, not deleted, once used by an order)

`user_id FK`, `label`, `recipient_name`, `phone`, `line1`, `line2 NULL`, `commune_sangkat NULL`, `district_khan NULL`, `province VARCHAR(64)`, `zone_id FK locations_delivery_zone NULL`, `notes VARCHAR(240) NULL`, `is_default BOOL`, `archived_at NULL`. Index (user_id, archived_at).

### 3.6 catalog

#### catalog_brand · R

`slug` UNIQUE, `name`, `logo_media_id FK NULL`, `sort_order`, `is_active`, `archived_at NULL`.

#### catalog_category · R

`slug` UNIQUE, `parent_id FK self NULL`, `name_en`, `name_km`, `sort_order`, `archived_at NULL`. CHECK parent_id ≠ id.

#### catalog_product · R

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| slug | VARCHAR(180) | N | UNIQUE |
| brand_id / category_id | FK | N | |
| product_type | VARCHAR(16) | N | `PHONE`, `ACCESSORY`, `ADDON` |
| tracking_mode | VARCHAR(16) | N | `SERIALIZED`, `QUANTITY`; immutable after first receipt |
| name_en / name_km | VARCHAR(180) | N / Y | |
| description_en / description_km | TEXT | Y | Sanitized |
| status | VARCHAR(16) | N | `DRAFT`, `PUBLISHED`, `ARCHIVED` |
| default_warranty_term_id | FK catalog_warranty_term | Y | |
| featured_rank | INT | Y | Curated "Featured" (D-32) |
| published_at / archived_at | DATETIME(6) | Y | |
| version | INT | N | |

CHECK (product_type <> 'PHONE' OR tracking_mode = 'SERIALIZED'). Index (status, category_id), (status, brand_id), FULLTEXT (name_en, name_km, description_en) — Khmer full-text search quality to be evaluated in Phase 05.

#### catalog_variant · R

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| product_id | FK | N | |
| sku | VARCHAR(64) | N | UNIQUE, upper-case |
| barcode | VARCHAR(64) | Y | UNIQUE |
| listing_mode | VARCHAR(8) | N | `POOL` (new/quantity) or `UNIT` (one used device, D-31) |
| condition | VARCHAR(16) | N | `NEW`, `USED` |
| storage_gb / ram_gb | SMALLINT | Y | > 0 |
| color_name_en / color_name_km | VARCHAR(60) | Y | |
| color_hex | CHAR(7) | Y | |
| low_stock_threshold | INT | N | ≥ 0 |
| warranty_term_id | FK catalog_warranty_term | Y | Overrides product default |
| status | VARCHAR(16) | N | `ACTIVE`, `ARCHIVED` |
| version | INT | N | |

Unique where `listing_mode = 'POOL'`: (product_id, condition, storage_gb, ram_gb, color_name_en). CHECK (listing_mode <> 'UNIT' OR condition = 'USED'). The unit behind a UNIT listing is the single `inventory_unit` with `is_unit_listing = true` for this variant (enforced on the inventory side, §3.8); publishing a UNIT variant requires that unit to exist and be sellable (service guard via `inventory` selector).

#### catalog_spec_definition · R

`key VARCHAR(64)` UNIQUE (e.g. `battery_mah`, `display_inches`, `main_camera_mp`, `chipset`), `label_en/km`, `data_type` (`INT`, `DECIMAL`, `TEXT`, `BOOL`, `ENUM`), `unit VARCHAR(16) NULL`, `enum_values JSON NULL`, `is_filterable`, `is_comparable`, `sort_order`.

#### catalog_spec_value · R

`product_id FK`, `variant_id FK NULL`, `definition_id FK`, `value_text VARCHAR(400) NULL`, `value_number DECIMAL(18,4) NULL`, `value_bool BOOL NULL`, `is_unknown BOOL`. UNIQUE (product_id, COALESCE(variant_id,0), definition_id). CHECK exactly one value column set, or `is_unknown` true with all value columns NULL. Index (definition_id, value_number) for range filters.

#### catalog_media · R

`storage_key VARCHAR(255)` UNIQUE, `content_type` (`image/webp`, `image/avif`, `image/jpeg`, `image/png`), `width`, `height`, `bytes`, `sha256 CHAR(64)`, `alt_en`, `alt_km`, `license_ref VARCHAR(200) NULL` (asset register, D-03), `is_placeholder BOOL`, `uploaded_by FK`. CHECK bytes ≤ configured maximum.

#### catalog_product_media · C (with product draft) / R once published

`product_id FK`, `variant_id FK NULL`, `media_id FK`, `role` (`HERO`, `GALLERY`), `sort_order`. UNIQUE (product_id, COALESCE(variant_id,0), media_id).

#### catalog_compatibility · R

`accessory_product_id FK`, `compatible_product_id FK`, `note_en/km NULL`. UNIQUE (accessory_product_id, compatible_product_id). CHECK accessory_product_id ≠ compatible_product_id. Service guard: accessory is `ACCESSORY`/`ADDON`, target is `PHONE`.

#### catalog_warranty_term · AO (new version per change)

`code VARCHAR(32)`, `version INT`, `name_en/km`, `duration_days INT ≥ 0`, `coverage_en/km TEXT`, `exclusions_en/km TEXT`, `start_rule` (`HANDOVER` per D-29), `is_demo BOOL`, `is_active BOOL`. UNIQUE (code, version).

### 3.7 pricing

#### pricing_price · AO (closing a row sets `effective_to` once — WO)

`variant_id FK`, `currency CHAR(3)`, `list_amount DECIMAL(14,2) ≥ 0`, `sale_amount DECIMAL(14,2) NULL` (0 ≤ sale < list), `effective_from DATETIME(6)`, `effective_to DATETIME(6) NULL`, `created_by FK`. UNIQUE (variant_id, currency, effective_from). Unique where open: (variant_id, currency) where `effective_to IS NULL`. KHR whole-riel CHECK.

#### pricing_exchange_rate · AO

`base_currency CHAR(3)` (`USD`), `quote_currency CHAR(3)` (`KHR`), `rate DECIMAL(18,6) > 0`, `effective_from`, `source` (`MANUAL`), `decision_ref NULL`, `entered_by FK`. UNIQUE (base_currency, quote_currency, effective_from).

### 3.8 inventory

#### inventory_balance · R (mutated only by stock services)

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| variant_id / location_id | FK | N | UNIQUE (variant_id, location_id) |
| on_hand_sellable | INT | N | ≥ 0 |
| reserved | INT | N | ≥ 0, ≤ on_hand_sellable |
| available | INT GENERATED STORED | N | on_hand_sellable − reserved |
| inspection | INT | N | ≥ 0 |
| quarantine | INT | N | ≥ 0 |
| damaged | INT | N | ≥ 0 |
| avg_unit_cost | DECIMAL(14,4) | Y | Moving weighted average for quantity items (D-18) |
| cost_currency | CHAR(3) | Y | |
| last_movement_id | BIGINT | Y | For reconciliation |

CHECK (reserved <= on_hand_sellable AND on_hand_sellable >= 0 AND reserved >= 0 AND inspection >= 0 AND quarantine >= 0 AND damaged >= 0). Index (location_id, available) for low stock.

#### inventory_unit · R

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| unit_ref | UUID | N | UNIQUE |
| variant_id / location_id | FK | N | |
| status | VARCHAR(24) | N | See [state-machines.md §4](state-machines.md#4-inventory-unit) |
| condition_grade | VARCHAR(8) | Y | `A`, `B`, `C`, `D` for used; NULL = not graded |
| battery_health_pct | TINYINT | Y | 0–100; NULL = unknown (never defaulted) |
| repair_history | VARCHAR(16) | N | `NONE_KNOWN`, `REPAIRED`, `UNKNOWN` |
| repair_notes | VARCHAR(500) | Y | Staff only |
| unit_cost | DECIMAL(14,4) | N | From receipt |
| cost_currency | CHAR(3) | N | |
| origin | VARCHAR(24) | N | `PURCHASE_RECEIPT` (provenance in `purchasing_receipt_unit`) or `OPENING_ADJUSTMENT` (approved adjustment) |
| is_unit_listing | BOOL | N | True when the unit is sold through its own UNIT-mode variant (D-31) |
| latest_inspection_id | FK inventory_inspection | Y | |
| version | INT | N | |

Index (variant_id, location_id, status). CHECK battery_health_pct BETWEEN 0 AND 100. Unique where `is_unit_listing`: (variant_id) — a UNIT listing has exactly one unit.

#### inventory_unit_identifier · R

`unit_id FK`, `kind` (`IMEI`, `SERIAL`, `EID`), `slot TINYINT` (1, 2 for IMEI), `value VARCHAR(64)` normalized (digits only for IMEI; IMEI must pass the Luhn check), `value_last4 CHAR(4)` (for masked display and search). UNIQUE (kind, value); UNIQUE (unit_id, kind, slot). Index (value_last4).

#### inventory_inspection · AO

`unit_id FK`, `kind` (`RECEIPT`, `USED_GRADING`, `RETURN`, `QUARANTINE_REVIEW`), `result` (`PASS`, `FAIL`, `INCONCLUSIVE`), `condition_grade NULL`, `battery_health_pct NULL`, `checklist JSON` (item → `PASS`/`FAIL`/`UNKNOWN`), `notes NULL`, `inspected_by FK`, `inspected_at`.

#### inventory_unit_media · R

`unit_id FK`, `media_id FK`, `sort_order`. UNIQUE (unit_id, media_id).

#### inventory_reservation · R

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| reservation_ref | UUID | N | UNIQUE |
| balance_id | FK inventory_balance | N | |
| unit_id | FK inventory_unit | Y | For unit listings |
| order_id / order_line_id | FK | N | Source document |
| quantity | INT | N | > 0 |
| status | VARCHAR(16) | N | `ACTIVE`, `FULFILLED`, `RELEASED`, `EXPIRED` |
| hold_policy | VARCHAR(16) | N | `KHQR_HOLD`, `PICKUP_HOLD`, `COD`, `POS_QR`, `PAID` |
| expires_at | DATETIME(6) | Y | NULL = no time limit (paid, COD confirmed) |
| extended_count | TINYINT | N | Bounded by policy |
| closed_reason | VARCHAR(64) | Y | |
| closed_at | DATETIME(6) | Y | |

Index (status, expires_at); (order_id). Unique where ACTIVE: (unit_id).

#### inventory_allocation · R

`reservation_id FK`, `order_line_id FK`, `unit_id FK`, `status` (`ALLOCATED`, `DISPATCHED`, `HANDED_OVER`, `CANCELLED`, `RETURNED`), `allocated_by FK`, `allocated_at`, `closed_at NULL`. Unique where status IN (`ALLOCATED`, `DISPATCHED`): (unit_id). Service guard: count of open allocations per reservation ≤ reservation quantity.

#### inventory_movement · AO

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| movement_ref | UUID | N | UNIQUE |
| operation_id | CHAR(32) | N | Service operation; UNIQUE (operation_id, balance_id, line_no) |
| line_no | SMALLINT | N | Order within the operation |
| balance_id / variant_id / location_id | FK | N | |
| unit_id | FK | Y | |
| movement_type | VARCHAR(32) | N | `RECEIPT_ACCEPT`, `RECEIPT_INSPECTION`, `RECEIPT_QUARANTINE`, `INSPECTION_PASS`, `INSPECTION_FAIL`, `RESERVE`, `RELEASE`, `EXPIRE`, `FULFILL_DISPATCH`, `FULFILL_HANDOVER`, `POS_SALE`, `RETURN_TO_INSPECTION`, `RETURN_TO_CUSTOMER`, `RESTOCK`, `QUARANTINE`, `QUARANTINE_RELEASE`, `DAMAGE`, `WRITE_OFF`, `ADJUST_IN`, `ADJUST_OUT` |
| d_on_hand / d_reserved / d_inspection / d_quarantine / d_damaged | INT | N | Deltas (signed) |
| after_on_hand / after_reserved / after_inspection / after_quarantine / after_damaged | INT | N | After values (before = after − delta) |
| unit_cost | DECIMAL(14,4) | Y | Cost moved, for COGS and valuation |
| source_type / source_id | VARCHAR(32) / BIGINT | N | `PURCHASE_RECEIPT`, `ORDER`, `RETURN`, `ADJUSTMENT`, `COUNT` |
| actor_user_id | FK | Y | NULL for system jobs |
| reason | VARCHAR(240) | Y | Required for adjustments, quarantine, damage, write-off |
| occurred_at | DATETIME(6) | N | |

Index (balance_id, occurred_at); (unit_id, occurred_at); (source_type, source_id).

#### inventory_adjustment_request · R

`number` UNIQUE, `balance_id FK`, `unit_id FK NULL`, `bucket` (`ON_HAND`, `INSPECTION`, `QUARANTINE`, `DAMAGED`), `quantity_delta INT ≠ 0`, `reason_code`, `reason_text`, `count_line_id FK NULL`, `status` (`REQUESTED`, `APPROVED`, `REJECTED`, `APPLIED`), `requested_by FK`, `decided_by FK NULL`, `decided_at NULL`, `applied_operation_id NULL`. CHECK (decided_by IS NULL OR decided_by <> requested_by).

#### inventory_count_session · R

`number` UNIQUE, `location_id`, `scope` (`FULL`, `CATEGORY`, `VARIANTS`), `scope_json`, `status` (`OPEN`, `SUBMITTED`, `APPROVED`, `CANCELLED`), `started_by`, `submitted_by NULL`, `approved_by NULL`, timestamps. CHECK approved_by ≠ submitted_by.

#### inventory_count_line · R

`session_id FK`, `variant_id FK`, `expected_on_hand_snapshot INT`, `counted_qty INT NULL ≥ 0`, `discrepancy INT GENERATED`, `adjustment_request_id FK NULL`. UNIQUE (session_id, variant_id).

#### inventory_count_scan · AO

`session_id FK`, `identifier_value VARCHAR(64)`, `unit_id FK NULL`, `result` (`FOUND`, `UNEXPECTED`, `UNKNOWN_IDENTIFIER`), `scanned_by`, `scanned_at`. UNIQUE (session_id, identifier_value).

### 3.9 purchasing

#### purchasing_supplier · R

`name` UNIQUE, `contact_name NULL`, `phone NULL`, `email NULL`, `tax_id NULL`, `notes NULL`, `is_active`, `archived_at NULL`.

#### purchasing_purchase_order · R

`number` UNIQUE, `supplier_id FK`, `location_id FK`, `status` (state machine §10), `currency CHAR(3)`, `expected_at NULL`, `notes NULL`, `created_by`, `approved_by NULL`, `approved_at NULL`, `version`.

#### purchasing_po_line · R

`po_id FK`, `variant_id FK`, `ordered_qty INT > 0`, `received_qty INT ≥ 0` (accepted + quarantined + inspection), `unit_cost DECIMAL(14,4) ≥ 0`. UNIQUE (po_id, variant_id). CHECK received_qty ≤ ordered_qty.

#### purchasing_receipt · AO

`number` UNIQUE, `po_id FK`, `operation_id CHAR(32)` UNIQUE, `received_by FK`, `received_at`, `notes NULL`.

#### purchasing_receipt_line · AO

`receipt_id FK`, `po_line_id FK`, `accepted_qty ≥ 0`, `inspection_qty ≥ 0`, `quarantine_qty ≥ 0`, `unit_cost_snapshot DECIMAL(14,4)`, `currency`. CHECK accepted + inspection + quarantine > 0. UNIQUE (receipt_id, po_line_id).

#### purchasing_receipt_unit · AO

`receipt_line_id FK`, `unit_id FK` UNIQUE, `initial_disposition` (`ACCEPTED`, `INSPECTION`, `QUARANTINE`).

### 3.10 carts

#### carts_cart · C (items) / P (abandoned after 90 days)

`user_id FK` (signed-in only, D-20), `status` (`ACTIVE`, `CONVERTED`, `ABANDONED`), `currency`, `converted_order_id FK NULL`. Unique where ACTIVE: (user_id).

#### carts_cart_item · C

`cart_id FK`, `variant_id FK`, `quantity INT > 0` (≤ configured maximum per line), `seen_unit_amount DECIMAL(14,2) NULL` (display only). UNIQUE (cart_id, variant_id).

#### carts_wishlist_item · R (user can delete own rows)

`user_id FK`, `product_id FK`, `variant_id FK NULL`. UNIQUE (user_id, product_id, COALESCE(variant_id,0)).

### 3.11 orders

#### orders_order · R

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| order_ref | UUID | N | UNIQUE; used in customer URLs |
| number | VARCHAR(32) | N | UNIQUE |
| channel | VARCHAR(8) | N | `ONLINE`, `POS` |
| status | VARCHAR(16) | N | §1 of state machines |
| payment_status | VARCHAR(20) | N | Mirror of intent status |
| fulfillment_status | VARCHAR(20) | N | Mirror of fulfillment status |
| fulfillment_method | VARCHAR(12) | N | `DELIVERY`, `PICKUP`, `COUNTER` |
| payment_method | VARCHAR(16) | N | Intended: `KHQR`, `CASH`, `COD`, `PAY_AT_PICKUP` |
| customer_user_id | FK accounts_user | Y | NULL for anonymous POS sale |
| contact_snapshot | JSON | N | Name, phone, email at order time (POS walk-in: optional name/phone) |
| delivery_snapshot | JSON | Y | Recipient, phone, address lines, zone code/name |
| zone_id | FK locations_delivery_zone | Y | |
| currency | CHAR(3) | N | |
| subtotal_amount / discount_amount / delivery_fee_amount / tax_amount / rounding_adjustment / total_amount | DECIMAL(14,2) | N | |
| exchange_rate_id / exchange_rate_value | FK / DECIMAL(18,6) | Y | Only if a conversion was used |
| quote_hash | CHAR(64) | N | Quote the customer confirmed |
| policy_versions | JSON | N | Policy version IDs used (checkout, cod, pickup, rounding) |
| pickup_code | CHAR(8) | Y | Crockford base32; UNIQUE; PICKUP only |
| location_id | FK | N | Fulfilling location |
| created_by_user_id | FK | Y | Staff for POS (register and shift linkage is in `pos_sale`) |
| placed_at / confirmed_at / completed_at / cancelled_at | DATETIME(6) | Y | |
| cancel_reason | VARCHAR(240) | Y | |
| version | INT | N | |

CHECK total_amount = subtotal_amount − discount_amount + delivery_fee_amount + tax_amount + rounding_adjustment. CHECK all component amounts ≥ 0 except rounding. CHECK (fulfillment_method = 'PICKUP') = (pickup_code IS NOT NULL). CHECK (channel = 'POS' OR fulfillment_method <> 'COUNTER'). Index (customer_user_id, placed_at); (channel, status, placed_at); (status, payment_status); (fulfillment_status).

#### orders_order_line · R (snapshots immutable)

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| order_id | FK | N | |
| line_no | SMALLINT | N | UNIQUE (order_id, line_no) |
| variant_id | FK | N | |
| sku_snapshot / product_name_en_snapshot / product_name_km_snapshot / variant_label_snapshot | VARCHAR | N | |
| tracking_mode_snapshot | VARCHAR(16) | N | |
| quantity | INT | N | > 0 |
| unit_price_amount | DECIMAL(14,2) | N | Server price at checkout |
| price_id | FK pricing_price | Y | Price row used (NULL for manual POS price, not allowed in V1) |
| discount_amount | DECIMAL(14,2) | N | ≥ 0 |
| discount_reason | VARCHAR(240) | Y | Required if discount > 0 |
| discount_approved_by | FK accounts_user | Y | Required if above the actor's limit |
| line_total_amount | DECIMAL(14,2) | N | quantity × unit_price − discount |
| cost_amount | DECIMAL(14,4) | Y | Total cost, set once at handover (D-18) |
| warranty_term_snapshot | JSON | Y | Term code, version, duration, coverage |

CHECK line_total_amount = quantity * unit_price_amount − discount_amount; CHECK discount_amount ≤ quantity * unit_price_amount.

#### orders_order_status_history · AO

`order_id FK`, `from_status NULL`, `to_status`, `actor_type`, `actor_user_id NULL`, `reason NULL`, `request_id NULL`, `occurred_at`. Index (order_id, occurred_at).

#### orders_receipt · AO

`order_id FK` UNIQUE, `number` UNIQUE, `issued_at`, `content_snapshot JSON` (business details, lines, totals, payments, warranty summary — rendered for print and digital). Reprints render the same snapshot.

### 3.12 payments

#### payments_payment_intent · R

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| intent_ref | UUID | N | UNIQUE |
| order_id | FK orders_order | N | UNIQUE (one intent per order in V1) |
| method | VARCHAR(16) | N | Intended method |
| currency | CHAR(3) | N | = order currency |
| amount_due | DECIMAL(14,2) | N | > 0 |
| amount_captured | DECIMAL(14,2) | N | ≥ 0 |
| amount_refunded | DECIMAL(14,2) | N | ≥ 0, ≤ amount_captured |
| status | VARCHAR(20) | N | Aggregate (§6) |
| version | INT | N | |

CHECK amount_refunded ≤ amount_captured.

#### payments_payment_attempt · R

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| attempt_ref | VARCHAR(40) | N | Merchant transaction reference sent to the provider; UNIQUE |
| intent_id | FK | N | |
| method | VARCHAR(16) | N | `KHQR`, `CASH`, `COD_COLLECTION`, `MANUAL_EVIDENCE` |
| provider | VARCHAR(16) | N | `MOCK`, `PAYWAY`, `BAKONG`, `NONE` |
| amount / currency | DECIMAL(14,2) / CHAR(3) | N | Currency must equal intent currency (service) |
| status | VARCHAR(20) | N | §5 |
| provider_reference | VARCHAR(80) | Y | UNIQUE (provider, provider_reference) |
| qr_payload | TEXT | Y | KHQR string to render; not a secret |
| provider_expires_at | DATETIME(6) | Y | |
| tendered_amount / change_amount | DECIMAL(14,2) | Y | Cash only (shift linkage is `pos_cash_movement.payment_attempt_id`) |
| evidence_ref | VARCHAR(200) | Y | COD slip / bank reference for manual |
| verified_at | DATETIME(6) | Y | Required when SUCCEEDED |
| verified_by_user_id | FK | Y | Only for MANUAL_EVIDENCE (owner) |
| last_checked_at / check_count | DATETIME(6) / INT | Y / N | Status polling |
| created_by_user_id | FK | Y | |

CHECK (status <> 'SUCCEEDED' OR verified_at IS NOT NULL). CHECK (method <> 'CASH' OR (tendered_amount >= amount AND change_amount = tendered_amount − amount)). Unique where status IN (`CREATED`, `PENDING`, `UNKNOWN`, `PENDING_REVIEW`) and method = `KHQR`: (intent_id) — at most one open KHQR attempt per intent. Index (status, last_checked_at).

#### payments_payment_event · WO (`processing_status`, `processed_at`)

`provider`, `provider_event_key VARCHAR(128)` (provider event ID, or SHA-256 of the canonical payload if none), `attempt_id FK NULL` (NULL if unmatched), `event_type`, `received_at`, `authenticated BOOL`, `auth_failure_reason NULL`, `payload_redacted JSON`, `payload_sha256 CHAR(64)`, `reported_amount NULL`, `reported_currency NULL`, `reported_status NULL`, `processing_status` (`RECEIVED` → `APPLIED`, `DUPLICATE`, `REJECTED`, `EXCEPTION`), `processed_at NULL`. UNIQUE (provider, provider_event_key).

#### payments_refund · R

`refund_ref` UNIQUE, `number` UNIQUE, `intent_id FK`, `attempt_id FK` (captured attempt refunded from), `source_type` (`ORDER_CANCELLATION`, `RETURN`, `PAYMENT_EXCEPTION`), `source_id BIGINT` (no FK: returns sits above payments), `reason_code` (`CANCELLATION`, `RETURN`, `DUPLICATE_CHARGE`, `LATE_PAYMENT`, `OTHER`), `amount DECIMAL(14,2) > 0`, `currency`, `method` (`CASH`, `PROVIDER`, `MANUAL_BANK`), `status` (§7), `requested_by FK`, `approved_by FK NULL`, `executed_by FK NULL` (cash payout shift linkage is `pos_cash_movement.refund_id`), `provider_refund_reference NULL`, `evidence_ref NULL`, `failure_reason NULL`, timestamps per state. CHECK (approved_by IS NULL OR approved_by <> requested_by). Service guard under intent lock: sum of non-rejected, non-cancelled refunds ≤ amount_captured.

#### payments_exception · R

`kind` (`LATE_PAYMENT`, `AMOUNT_MISMATCH`, `CURRENCY_MISMATCH`, `MERCHANT_MISMATCH`, `DUPLICATE_CHARGE`, `UNKNOWN_STATUS`, `UNMATCHED_EVENT`, `PROVIDER_STATE_CONFLICT`, `REFUND_FAILED`, `STATEMENT_MISMATCH`, `COD_MISMATCH`), `status` (`OPEN`, `IN_REVIEW`, `RESOLVED`, `DISMISSED`), `intent_id NULL`, `attempt_id NULL`, `event_id NULL`, `reconciliation_line_id NULL`, `resolution` (`REFUND`, `RE_RESERVE`, `MANUAL_CONFIRM`, `NO_ACTION`) NULL, `resolution_note NULL`, `assigned_to NULL`, `resolved_by NULL`, `opened_at`, `resolved_at NULL`. Index (status, kind, opened_at).

#### payments_cod_remittance · R

`number` UNIQUE, `courier_name`, `currency`, `declared_amount`, `items_total`, `status` (§8), `received_at NULL`, `evidence_ref NULL`, `recorded_by`, `resolved_by NULL`, `resolution_note NULL`.

#### payments_cod_remittance_item · R

`remittance_id FK`, `attempt_id FK` UNIQUE (a COD collection is remitted once), `amount`.

#### payments_reconciliation_batch · R

`provider`, `business_date DATE`, `source` (`STATEMENT_IMPORT`, `MANUAL`), `file_sha256 NULL`, `status` (`DRAFT`, `MATCHED`, `APPROVED`), `imported_by`, `approved_by NULL`. UNIQUE (provider, business_date, file_sha256).

#### payments_reconciliation_line · R

`batch_id FK`, `external_reference`, `amount`, `currency`, `value_date`, `match_status` (`MATCHED`, `MISSING_IN_SYSTEM`, `MISSING_IN_STATEMENT`, `AMOUNT_MISMATCH`, `CURRENCY_MISMATCH`, `DUPLICATE`), `attempt_id FK NULL`. Index (batch_id, match_status).

#### payments_settlement · R (blocked on D-36; table reserved)

`provider`, `settlement_ref` UNIQUE per provider, `gross_amount`, `fee_amount`, `net_amount`, `currency`, `settled_at`, `batch_id FK NULL`.

### 3.13 fulfillment

#### fulfillment_fulfillment · R

`order_id FK` UNIQUE, `method`, `status` (§2), `location_id`, `zone_id NULL`, `assigned_to FK NULL`, `courier_name NULL`, `tracking_reference NULL`, `pickup_hold_expires_at NULL`, `ready_at`, `packed_at`, `dispatched_at`, `delivered_at`, `handed_over_at` (all NULL until reached), `handover_by FK NULL`, `handover_evidence JSON NULL` (scanned identifiers masked, reference check), `version`. Index (status, method); (pickup_hold_expires_at).

#### fulfillment_event · AO

`fulfillment_id FK`, `from_status`, `to_status`, `actor_user_id NULL`, `reason NULL`, `evidence_ref NULL`, `operation_id`, `occurred_at`. UNIQUE (fulfillment_id, operation_id).

### 3.14 pos

#### pos_register · R

`code` UNIQUE, `name`, `location_id FK`, `currency CHAR(3)`, `is_active`.

#### pos_shift · R

`register_id FK`, `cashier_user_id FK`, `status` (§9), `currency`, `opening_float ≥ 0`, `opened_at`, `closed_at NULL`, `expected_amount NULL`, `counted_amount NULL`, `discrepancy_amount NULL`, `close_note NULL`, `reviewed_by NULL`, `reviewed_at NULL`, `review_note NULL`. Unique where status = `OPEN`: (register_id). CHECK reviewed_by ≠ cashier_user_id.

#### pos_sale · AO

`order_id FK orders_order` UNIQUE, `register_id FK`, `shift_id FK`, `cashier_user_id FK`, `kind` (`COUNTER_SALE`, `PICKUP_HANDOVER`). Links POS activity to orders without an order → POS foreign key. Every POS-channel order has one `COUNTER_SALE` row; an online pickup handed over at the counter gets a `PICKUP_HANDOVER` row. Shift summaries read from here and from `pos_cash_movement`.

#### pos_cash_movement · AO

`shift_id FK`, `operation_id CHAR(32)` UNIQUE, `kind` (`SALE`, `PICKUP_COLLECTION`, `REFUND_PAYOUT`, `PAID_IN`, `PAID_OUT`), `direction` (`IN`, `OUT`), `amount > 0`, `currency` (= shift currency), `payment_attempt_id FK NULL`, `refund_id FK NULL`, `reason NULL` (required for PAID_IN/OUT), `actor_user_id`, `occurred_at`.

#### pos_receipt_print · AO

`order_id FK`, `receipt_id FK orders_receipt`, `kind` (`ORIGINAL`, `REPRINT`), `printed_by`, `printed_at`.

### 3.15 returns

#### returns_return_request · R

`number` UNIQUE, `order_id FK`, `customer_user_id NULL`, `origin` (`CUSTOMER_REQUEST`, `IN_STORE`, `FAILED_DELIVERY`), `status` (§11), `reason_code`, `reason_text`, `customer_visible_note NULL`, `staff_note NULL`, `policy_version_id FK`, `requested_at`, `received_by NULL`, `received_at NULL`, `decided_by NULL`, `decided_at NULL`, `version`.

#### returns_return_line · R

`return_id FK`, `order_line_id FK`, `quantity > 0`, `unit_id FK NULL`, `identifier_match` (`MATCHED`, `MISMATCH`, `NOT_APPLICABLE`) NULL until received, `inspection_id FK inventory_inspection NULL`, `disposition` (`PENDING`, `RESTOCK`, `QUARANTINE`, `DAMAGED`, `RETURN_TO_CUSTOMER`). Unique where the parent is open (not `CLOSED`/`REJECTED`/`CANCELLED`): (unit_id). Service guard: Σ quantity of non-rejected, non-cancelled lines per order line ≤ sold quantity.

### 3.16 warranty

#### warranty_warranty · R

`number` UNIQUE, `order_line_id FK`, `unit_id FK NULL`, `customer_user_id NULL`, `term_snapshot JSON`, `starts_on DATE`, `ends_on DATE`, `status` (`ACTIVE`, `ENDED`, `VOID`), `status_reason NULL`, `source_event_id CHAR(32)`. UNIQUE (order_line_id, COALESCE(unit_id,0)). CHECK ends_on ≥ starts_on. Index (unit_id), (customer_user_id).

### 3.17 notifications

#### notifications_notification · P (in-app read after 180 days; others after 90 days)

`recipient_user_id NULL`, `audience` (`CUSTOMER`, `STAFF`), `channel` (`IN_APP`, `EMAIL`, `TELEGRAM`), `template_key`, `context JSON` (minimal), `dedupe_key VARCHAR(160)` UNIQUE, `status` (`PENDING`, `SENT`, `FAILED`, `SUPPRESSED`, `DEAD`), `attempts`, `next_attempt_at`, `last_error NULL`, `sent_at NULL`, `read_at NULL`, `source_event_id NULL`. Index (status, next_attempt_at); (recipient_user_id, channel, read_at).

#### notifications_preference · R

`user_id`, `channel`, `enabled`. UNIQUE (user_id, channel).

## 4 Invariant enforcement

"DB" means the database rejects violations regardless of application code. "Service" means a guarded transaction in the owning module.

| ID | Invariant (BRD) | DB enforcement | Service enforcement | Test |
| --- | --- | --- | --- | --- |
| INV-01 | Buckets never negative; reserved ≤ sellable on-hand (BR-08) | CHECK on `inventory_balance` | Guards before every write | AT-BR08-4 |
| INV-02 | Available = sellable on-hand − reserved (BR-08) | Generated column | — | AT-BR08-1 |
| INV-03 | Two buyers cannot both get the last unit (BR-09) | INV-01 CHECK as backstop | Row locks in global order; guard on locked row | AT-BR09-2 |
| INV-04 | Unit statuses agree with balances (BR-08) | — | Unit status and bucket change in the same service call; nightly reconciliation job | AT-BR08-5 |
| INV-05 | Device identifiers unique (BR-07) | UNIQUE (kind, value) | Luhn validation | AT-BR07-1 |
| INV-06 | One active reservation / open allocation per unit (BR-09) | Functional unique | Locks unit row | AT-BR09-2, AT-BR17-2 |
| INV-07 | Movement history immutable (BR-10) | Runtime grant SELECT/INSERT only | No update path | AT-BR10-2 |
| INV-08 | A stock operation applies once (BR-10) | UNIQUE (operation_id, balance_id, line_no) | Idempotency key → operation_id | AT-BR10-3 |
| INV-09 | SKU unique; pool attribute combination unique (BR-06) | UNIQUE sku; functional unique for POOL | — | AT-BR06-1 |
| INV-10 | Order total arithmetic (BR-15, BR-26) | CHECK on order and lines | Pricing service computes with Decimal | AT-BR26-1 |
| INV-11 | Order snapshots immutable (BR-15) | — | No update path for snapshot columns; cost set once (NULL → value) | AT-BR15-2 |
| INV-12 | One intent per order; attempt currency = intent currency (BR-04, BR-23) | UNIQUE (order_id) | Currency guard | AT-BR04-2 |
| INV-13 | Refunds never exceed captured (BR-20) | CHECK amount_refunded ≤ amount_captured | Intent row lock; sum check at approval and execution | AT-BR20-4 |
| INV-14 | Provider event applied once (BR-23) | UNIQUE (provider, provider_event_key) | Duplicate acknowledged | AT-BR23-4 |
| INV-15 | Provider reference unique (BR-23) | UNIQUE (provider, provider_reference) | — | AT-BR23-4 |
| INV-16 | No success without verification (BR-23) | CHECK verified_at present when SUCCEEDED | Only `payments` sets SUCCEEDED after verification | AT-BR23-1, AT-BR23-5 |
| INV-17 | One open shift per register (BR-18) | Functional unique | Lock register's open shift | AT-BR18-4 |
| INV-18 | Requester ≠ approver (role matrix §4) | CHECK on adjustments, refunds, counts, shift review | Permission + limit check | AT-BR02-1; [test-plan §7](test-plan.md#7-permission-tests) |
| INV-19 | Returned ≤ sold per line (BR-20) | — | Order lines locked via `orders.lock_lines_for_return` | AT-BR20-4 |
| INV-20 | A unit is in at most one open return (BR-20) | Functional unique | — | AT-BR20-3 |
| INV-21 | One warranty per sold unit (BR-21) | UNIQUE (order_line_id, unit) | Idempotent event handler | AT-BR21-1 |
| INV-22 | Unique receipt number; one receipt per order (BR-19) | UNIQUE on number and order_id | — | AT-BR19-1 |
| INV-23 | PO received ≤ ordered (BR-11) | CHECK on `purchasing_po_line` | Over-receipt approval path | AT-BR11-1 |
| INV-24 | Idempotency key not reused with a different request (BR-10, BR-17) | UNIQUE (scope, principal, key) | Hash comparison | AT-BR10-3, AT-BR17-3 |
| INV-25 | KHR amounts whole riel (BR-04, BR-26, D-13) | CHECK per money column pair | `Money` type | AT-BR26-1 |
| INV-26 | Last owner cannot be removed (BR-02) | — | Lock owner role assignments; count active owners | AT-BR02-3 |
| INV-27 | A COD collection is remitted once (BR-25) | UNIQUE (attempt_id) on remittance items | — | AT-BR25-3 |
| INV-28 | Only valid status transitions (BR-15, BR-24) | CHECK lists valid values | State machine guards ([state-machines.md](state-machines.md)) | AT-BR15-1, AT-BR24-1 |
| INV-29 | Audit records immutable (BR-02) | Runtime grant SELECT/INSERT only | No update path | AT-BR02-4 |

## 5 Index plan for critical queries

| Query | Index |
| --- | --- |
| Storefront search by category/brand, published | `catalog_product (status, category_id)`, `(status, brand_id)`, FULLTEXT on names |
| Spec range filter (e.g. battery ≥ 5000) | `catalog_spec_value (definition_id, value_number)` |
| Availability for a page of variants | `inventory_balance (variant_id, location_id)` UNIQUE |
| Low stock list | `inventory_balance (location_id, available)` + join threshold |
| Expiry job | `inventory_reservation (status, expires_at)` |
| Pending payment polling | `payments_payment_attempt (status, last_checked_at)` |
| Outbox polling | `core_outbox_event (status, available_at)` |
| Customer order history | `orders_order (customer_user_id, placed_at)` |
| Admin order queue | `orders_order (channel, status, placed_at)`, `fulfillment_fulfillment (status, method)` |
| Pickup lookup | `orders_order.pickup_code` UNIQUE |
| Identifier lookup | `inventory_unit_identifier (kind, value)` UNIQUE, `(value_last4)` |
| Sales report by business date | `orders_order (status, completed_at)`; reporting view converts UTC to business date |
| Reconciliation matching | `payments_payment_attempt.provider_reference`, `payments_reconciliation_line (batch_id, match_status)` |

## 6 Sensitive data classification

| Class | Fields | Who can read | Public projection |
| --- | --- | --- | --- |
| Personal data | user email, phone, display name; addresses; order contact and delivery snapshots | The customer; staff with `customers.view` (scoped, audited); cashier limited to current transaction | Never |
| Device identifiers | `inventory_unit_identifier.value` | Staff with `devices.view_identifier` | Last 4 digits only (`value_last4`) |
| Commercial | costs, average cost, supplier terms, gross profit | `catalog.view_cost`, `reports.profit` | Never |
| Payment data | provider payloads, references | Staff with payment permissions; payloads stored redacted | Customer sees own attempt status, amount and masked reference |
| Credentials and secrets | password hashes, sessions, provider keys | Password hashes and sessions: server only. Provider keys: not stored in the database (environment or secret store) | Never |
| Staff notes | `repair_notes`, `staff_note`, exception notes | Staff | Never; customer-visible notes are separate columns |
