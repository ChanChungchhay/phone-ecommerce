# Phase 05 gate report: catalog, variants, specifications and compatibility

**Date:** 2026-12-14
**Branch:** `phase/05-catalog` (from the Phase 04 commit `c5e62bd`). Committed on 2026-12-15 as "Phase 05: catalog specifications, archive and admin editor"; not merged into `main` yet.
**Status:** Local checks pass (§4). The gate items are met (§5):

- An admin can manage the catalog in the browser, including brands, categories, specifications, variants, photos, compatibility, publishing and archive.
- The public sees only published, current products, with their active variants and labelled specs.
- No cost, serial number or IMEI reaches a public response.
- The catalog form has no stock fields.

Some items are partial and are listed in §5 and §7.

## 1 Objective and requirement IDs

Phase 05 turns the existing catalog into one that staff can maintain and customers can trust. The existing build already had brands, categories, products, variants with unique SKUs, prices and costs with currency, publish state, warranty terms, photo uploads, compatibility links and public serializers without cost. The gap review (§3) found the following missing:

- typed specifications;
- archive;
- duplicate-variant protection;
- publish checks;
- editing of reference data;
- a usable admin editor.

Requirements: **BR-03** Product scope (AT-BR03-1, -2), **BR-06** Catalog (AT-BR06-1 to -4), **BR-07** Device identity (AT-BR07-3, -4 for public views), **BR-12** Storefront (AT-BR12-1, -2, -4), **BR-13** Shopping tools (AT-BR13-4), **BR-27** Admin operations (AT-BR27-1, -3 for the catalog module). Decisions: **D-10**, **D-31**.

## 2 Owner decisions

Asked in the development chat on 2026-12-14, before any change:

| Question | Owner's answer | Effect |
| --- | --- | --- |
| Which currency can a product's price be set in? (D-10 proposed USD only) | **"USD or KHR per item"** | Each SKU has one price currency, USD or KHR. A product's active variants share one currency. An order, the bag and a POS sale still hold one currency, so mixed carts are refused. D-10 is **Approved with this change** in the [decision register](../business/decision-register.md); Q-10 is marked resolved; [ADR-0006](../architecture/adr/ADR-0006-money-and-currency.md) is updated. |
| How should used phones be listed? (D-31) | **"Each phone separately"** | Kept as built: a used variant lists its available units, each with its own grade, battery health and photos, and checkout reserves the unit the customer picked. D-31 is **Approved**. |

Design choices made without asking, each reversible:

| Choice | Why |
| --- | --- |
| Specifications: a `SpecDefinition` table (key, English and Khmer label, type, unit, order); values stay in the product's JSON keyed by definition | Typed, labelled and validated values without a second value table. Filtering by value range is still to come (§7). |
| Archive is a timestamp on the product (`archived_at`) and implies unpublished | Orders and stock keep pointing at the product. A database constraint stops a row from being both archived and published. |
| Photos stay an ordered list of URLs | The order of the list is the display order. A media table with licensing records is still to come (§7). |
| Brands, categories and spec definitions can be renamed but not deleted, and their slugs and keys are fixed | Links and stored spec values use them. |

## 3 Changes

### Gap review of the existing build

| Already present (kept) | Missing (added in Phase 05) |
| --- | --- |
| Brand, category (with Khmer name), product, variant; SKU unique; price and cost ≥ 0 by constraint; KHR whole riel | Duplicate-configuration rule (condition, storage, RAM, colour) in the database and the API |
| Serialized vs quantity-tracked (`track_serial`), locked once stock moved | Price above zero; SKU character rule |
| Public list and detail: published only, filters, ordering with ID tie-breaker, page-number pages | Archive and restore, audited; archived products out of the shop, POS, checkout and used-unit lists |
| Public variant fields without cost; used-unit view without serial or IMEI | Compatible products in public responses limited to published, current products (an unpublished slug used to leak) |
| Photo upload: type, 4 MB, 12 MP, re-encoded WebP, random name, metadata removed | Spec definitions with labels, types and units; value validation; "not stated" as `null` |
| Compatibility links, cost writes need `see_cost` | Publish checks (photo, priced active variant, one currency) |
| Admin product form (one variant at a time, specs as raw JSON, compatibility as typed slugs) | Rename for brands and categories; spec-definition admin |

### Backend

- [models.py](../../backend/commerce/models.py): `SpecDefinition`; `Product.archived_at` with the `product_archived_unpublished` constraint; `variant_attributes_unique` on (product, condition, storage, RAM, colour).
- [0004_catalog_specs_archive.py](../../backend/commerce/migrations/0004_catalog_specs_archive.py):
  - It first stops with a clear message if two existing variants share a configuration. This runs before any table change, because MySQL cannot roll back DDL.
  - It then turns the free-form spec names already in use into definitions (for example `"Main Camera"` becomes key `main_camera`) and rewrites stored values under those keys. Empty values become `null`.
  - The reverse migration restores the original names.
- [catalog_views.py](../../backend/commerce/catalog_views.py):
  - Spec validation by definition.
  - Price, SKU and duplicate rules, with whitespace normalized in storage, RAM and colour.
  - Publish checks against the saved state, and `archived: true/false` with audit.
  - `?archived=true` on the admin list.
  - Archive state shown to staff without cost access (`AdminProductSerializer`).
  - Compatibility validation (no self-link).
  - Metadata now includes spec definitions.
  - `PATCH` for brands, categories and spec definitions, with read-only slugs and keys. A spec's type is locked while products use it.
- [urls.py](../../backend/smcs/urls.py): `admin/brands/{slug}/`, `admin/categories/{slug}/`, `admin/spec-definitions/`, `admin/spec-definitions/{key}/`.
- [services.py](../../backend/commerce/services.py): checkout refuses variants of archived products on every channel.
- [seed_demo.py](../../backend/commerce/management/commands/seed_demo.py): synthetic data only, still refused with debug off. It adds:
  - ten spec definitions with Khmer labels;
  - Honor's eSIM marked not stated;
  - an out-of-stock iPhone 512 GB variant;
  - a pre-owned iPhone variant with two graded units, one with no battery reading;
  - grades and one unknown battery reading on the used Pixel units;
  - a second Galaxy colour;
  - a phone-specific clear case, kept as a draft because no real photo exists;
  - an archived accessory.

  No stock is invented outside debug, and there are no reviews. Re-running it changes nothing.
- Tests: [test_catalog.py](../../backend/commerce/test_catalog.py) (new, 30 tests). Two older fixtures were adjusted to the new rules: [test_commerce.py](../../backend/commerce/test_commerce.py) gives each fixture variant its own colour, and [test_media_timeline.py](../../backend/commerce/test_media_timeline.py) adds a variant before publishing photos.

### Frontend

- [catalogAdmin.tsx](../../frontend/src/catalogAdmin.tsx) and [catalog-admin.css](../../frontend/src/catalog-admin.css) (new), replacing the old form in [admin.tsx](../../frontend/src/admin.tsx). All text is bilingual.
  - **Product table:**
    - Current / Archived switch;
    - search by name or SKU, category and status filters;
    - status badges;
    - row selection with bulk Publish, Unpublish, Archive and Restore. Each bulk action is confirmed and reports per-product failures, for example "Clear Case…: Add at least one photo."
    - Loading, error (with retry) and empty states.
  - **Product editor** in sections:
    - **Details.**
    - **Photos:** preview, move earlier or later, remove.
    - **Specifications:** one field per definition, with a "Not stated" choice.
    - **Variants:** all variants of the product at once, with add, an on-sale switch instead of delete, and cost only with `see_cost`.
    - **Compatible with:** a searchable tick list.
    - **Visibility:** a publish checklist.
    - **Archive / Restore**, with a confirmation.
  - **Confirmations:** a modal `<dialog>`. Focus starts on Cancel, Escape cancels, and focus returns to the button that opened it.
  - **Reference data:** brands, categories and spec definitions, with inline edit and add.
  - There are no stock fields.
- [photoLinks.tsx](../../frontend/src/photoLinks.tsx): photo previews with keyboard reordering and removal. Keyboard focus stays on the moved photo, and each change is announced. The goods-receipt device photos use this component too.
- [catalog.tsx](../../frontend/src/catalog.tsx) and [storefront.css](../../frontend/src/storefront.css):
  - Specs show their labels and units in English or Khmer, in definition order.
  - `null` and missing values read "Unknown".
  - The comparison marks rows that differ (a text tag, not colour alone) and offers "Show only differences".
  - Used-unit choices read "Grade unknown" and "Battery health unknown" instead of leaving the field out (AT-BR07-3).
- [store.tsx](../../frontend/src/store.tsx): the bag refuses an item in a second currency, with a message (D-10). The POS already did.
- [api.ts](../../frontend/src/api.ts): `SpecDefinition` type.

### Documentation

- [decision-register.md](../business/decision-register.md): D-10 and D-31 approved; summary now 4 Approved · 36 Proposed · 7 Blocked. [requirements.md](../business/requirements.md): Q-10 marked resolved.
- [ADR-0006](../architecture/adr/ADR-0006-money-and-currency.md) and [architecture README](../architecture/README.md): D-10 and D-31 as approved.
- [docs/api/README.md](../api/README.md): "Catalog (as built in Phase 05)" with endpoints, rules and known gaps.
- [openapi.yaml](../api/openapi.yaml): `GET /auth/session` added to the design contract. It was built in Phase 04 but missing from the contract, so Phase 01 check C17 failed. [phase-04.md](phase-04.md) carries a correction.
- [check_phase05.py](checks/check_phase05.py) (new).

## 4 Commands and exit status

All on the development machine, 2026-12-14, SQLite unless stated.

| Command | Exit | Result |
| --- | --- | --- |
| `manage.py makemigrations commerce -n catalog_specs_archive` | 0 | Migration created; data steps added by hand |
| `manage.py test` (first run after the model change) | 1 | 1 failure, 1 error, both from the new rules: fixture variants shared a configuration; a test published a product with no variant. Fixtures adjusted (§3) |
| `ruff check ..` (first run) | 1 | One unused variable in the new tests; fixed |
| `tsc --noEmit` (first run) | 1 | `TS2783` in the spec editor's state merge; fixed |
| Migration on a scratch database at 0003 with old-style specs and a duplicate pair | 1, then 0 | Stopped with "Variants A-1 and A-2 have the same product, condition, storage, RAM and colour…" and no tables changed; after fixing the pair it applied, converted `Display`, `Battery`, `Main Camera`, `2G bands` to keys, and reversed cleanly to 0003 |
| `seed_demo` twice on that migrated database | 0 / 0 | Definitions completed with Khmer labels; no duplicates |
| `manage.py test` (final) | 0 | 125 tests OK, 3 skipped (MySQL-only locking tests) |
| `manage.py test commerce.test_catalog` | 0 | 30 tests OK |
| `ruff check ..` (Ruff 0.12.7 already installed) | 0 | All checks passed |
| `manage.py spectacular --validate --fail-on-warn` | 0 | 0 errors, 0 warnings; the four new admin paths present |
| `manage.py makemigrations --check --dry-run` / `manage.py check` | 0 / 0 | No changes / no issues |
| `python -m unittest discover -s ../deploy` | 0 | OK |
| `tsc --noEmit` (app) / `tsc` over test files with the Phase 03 stub | 0 / 0 | Pass |
| Frontend unit tests on the local stand-in for Vitest | 0 | 16 passed (no new unit tests; the editor was checked in the browser, §4a) |
| `vite build` (`--max-old-space-size=512`, scratch output) | 0 | Built in 4.3 s |
| `scripts/check_secrets.py` | 0 | 0 problems in 349 tracked files |
| `check_phase00.py docs/business` / `01` / `02` / `03` / `04` | 0 | PASS / 23 passed, 1 skipped (after the contract fix; 1 failure before it) / 18 / 79 / 86 passed |
| `check_phase05.py` | 0 | All passed (after this report was written) |

`npm audit` was not re-run: no dependency changed.

### 4a Browser checks

A throwaway API on port 8015 (scratch SQLite, `seed_demo`) and Vite on 5181 were started for this and stopped afterwards. Your servers on 8000 and 5173 were not touched. Signed in as the demo owner.

| Check | Result |
| --- | --- |
| Admin → Catalog | Table with status badges; draft case and archived earphones in the right views |
| Add a photo URL, move photo 1 later, remove it | Order and text list updated; "Photo moved to position 2 of 2." announced; focus kept on the moved photo |
| Spec editor | One field per definition with "Not stated"; eSIM as Yes / No / Not stated |
| Set the 512 GB variant's storage to "256 gb" and save | Refused: "APL-IP16P-256 and APL-IP16P-512 have the same condition, storage, RAM and colour." |
| Archive dialog | Modal; focus on Cancel; Escape closes it and focus returns to Archive (both fixed during this check: focus first went to the Archive button and was not returned) |
| Archive Honor Magic7 Pro | "Product archived."; public detail 404; listed under Archived |
| Bulk restore, then bulk publish Honor with the photo-less case | Honor restored as draft, then published; "1 of 2 products updated" and "Clear Case for iPhone 16 Pro: Add at least one photo." |
| Reference data → Specifications → Edit | Inline form; key shown, not editable |
| Product page, Honor | eSIM "Unknown" |
| Product page, iPhone | Three variants; 512 GB "Out of stock" and Add to bag disabled; compatible accessories exclude the draft case |
| Used units, Pixel | "Device 35 · Grade B · Battery health unknown" (fixed during this check: the battery was left out) |
| Compare Honor and iPhone | All spec rows tagged "Differs"; Honor's missing battery and eSIM read "Unknown" |
| Admin editor in Khmer at 375 px | Khmer labels; no sideways overflow |
| Public list through the proxy | Six products; no `cost` key and no serial values in the body |

## 5 Acceptance checklist

| Item (Phase 05 prompt / acceptance test) | Status | Evidence |
| --- | --- | --- |
| Brands, categories, models, variants, SKU, RAM/storage/colour/condition, price and cost with currency, publish state, warranty terms, images, compatibility | PASS | Models (§3); warranty terms are free text per variant, not versioned terms (§7) |
| Spec definitions and values | PASS | `SpecificationTests`; migration conversion (§4) |
| Unique SKU (AT-BR06-1) | PASS | `test_sku_is_unique_case_insensitively_and_in_the_database` |
| Variant attribute uniqueness by the database (AT-BR06-1) | PASS | `variant_attributes_unique`; `VariantAttributeTests`; browser §4a |
| Valid money and condition | PASS | `test_prices_must_be_positive_and_riel_whole`, `test_a_product_cannot_mix_currencies`; condition is a choice field |
| Soft archive of referenced products | PASS | `test_archive_unpublishes_keeps_history_and_restores`, `test_archived_products_cannot_be_sold`, `test_database_keeps_archived_products_unpublished` |
| Serialized vs quantity-tracked | PASS (existing) | `track_serial`, locked after stock activity |
| Permission-scoped CRUD (AT-BR27-1 for the catalog) | PASS | `test_only_catalog_managers_can_write` (customer, cashier, stock keeper, anonymous); `test_cost_change_needs_cost_access` |
| Public published-only (AT-BR06-2) | PASS | `test_public_endpoints_show_only_published_current_products` |
| Search, filter, sort, pagination, stable order (AT-BR03-2, AT-BR12-1 server side) | PASS | `test_new_used_and_accessory_products_can_be_filtered`, `test_ordering_is_stable_for_equal_prices` |
| Spec comparison, unknown shown as unknown (AT-BR13-4) | PASS | Browser §4a; `test_values_follow_their_definitions_and_null_means_unknown` |
| Explicit accessory compatibility (AT-BR06-3) | PASS | `CompatibilityTests` |
| Public serializer excludes cost and full device identifiers (AT-BR06-4, AT-BR07-4) | PASS | `test_public_views_exclude_cost_and_device_identifiers` |
| Price and media validation; unsafe file names and content | PASS | `MediaValidationTests` (SVG with script, HTML named .png, empty file, `../` name) and existing media tests |
| Storage adapter: local in development, private/public policy in production | PARTIAL | Uploads go through Django's storage API to the local media folder; no production storage or private/public policy is configured (§7) |
| Admin screens: create/edit brand, category, model, variant; bulk-friendly table; media upload, preview and reorder; spec editor; publish/archive validation; compatibility selector; states; accessible confirmations; translations | PASS | §3 Frontend; browser §4a. Text uses the project's `tr(English, Khmer)` pairs, not separate key files |
| No stock edits on catalog forms | PASS | No stock fields; `check_phase05.py` |
| Synthetic fixtures: new and used phones, accessories, variants, unknown battery health, explicit compatibility, archived products; no invented stock or reviews | PASS | `test_demo_catalog_covers_phase_05_cases_and_is_repeatable` |
| Query count and indexes | PASS | `test_public_list_query_count_does_not_grow_with_products` (same count for 2 and 8 products, at most 6); `test_catalog_lookups_are_indexed` |
| Destructive actions confirmed (AT-BR27-3, catalog) | PASS | Archive and all bulk actions use the confirmation dialog |
| **Gate:** admin can manage real catalog data | PASS | Browser §4a |
| **Gate:** public sees only correct variants and specs | PASS | Published-only, active variants, labelled specs |
| **Gate:** no cost or IMEI leakage | PASS | Public variant and unit tests |
| **Gate:** inventory owned by the next phase | PASS | The catalog creates a zero stock row for new variants (existing behaviour) and never edits quantities |

## 6 API examples

```http
GET  /api/v1/catalog/metadata/          → 200 {"brands": […], "categories": […],
                                               "specifications": [{"key": "esim", "label": "eSIM", "label_km": "eSIM", "kind": "BOOLEAN", "unit": "", "position": 50}, …]}
POST /api/v1/admin/products/            {"title": "Phone", "brand": "acme", "category": "smartphones", "published": true, "images": [],
                                         "specifications": {"display": "6.1-inch OLED", "esim": null}, "variants": [{"sku": "P-1", "name": "128 GB", "price": "500.00"}]}
                                        → 400 {"published": ["Add at least one photo."]}
PATCH /api/v1/admin/products/phone/     {"variants": [{"sku": "P-2", "name": "Copy", "price": "500.00", "storage": "128 gb"}]}
                                        → 400 {"variants": ["P-1 and P-2 have the same condition, storage, RAM and colour."]}
PATCH /api/v1/admin/products/phone/     {"archived": true}  → 200 {…, "published": false, "archived": true, "archived_at": "…"}
GET  /api/v1/catalog/products/phone/    → 404
PATCH /api/v1/admin/spec-definitions/battery_mah/  {"kind": "TEXT"}  → 400 (in use)
```

## 7 Unresolved issues, risks and notes

### Open items for the owner

1. **Before migrating your MySQL `smcs` database, back it up.** Then run `migrate`. If two of your variants share a product, condition, storage, RAM and colour, the migration stops with their SKUs and changes nothing. Change one (for example its colour) and run it again. After that, `seed_demo` can be re-run to add the new sample items; it does not change existing ones.
2. **Restart your Django on 8000** to load the new code.
3. Review and merge `phase/03-foundation`, `phase/04-auth-rbac` and, once committed, `phase/05-catalog` into `main` (none merged; no remote for CI).
4. D-09 (Phase 04) and Phase 02's D-01 still await approval.
5. The draft "Clear Case for iPhone 16 Pro" needs a real product photo before it can be published.

### Known gaps carried forward

- **Exact stock counts are public.** The public catalog returns each variant's exact `available` count; the contract wants only a stock label. Stock exposure belongs to Phase 06.
- **No media table.** Photos are a URL list. There is no media table with licensing and uploader records, and no production storage policy. HTTPS links to outside images are accepted without a licence check (D-03 remains Proposed).
- **Prices and costs sit on the variant.** There is no price history with effective dates, and cost is not yet moved to inventory, as the gap analysis plans.
- **Spec filtering is text search only.** `?spec=` matches text. There are no typed range filters (`battery_mah_min`) and no facets endpoint.
- **Warranty terms are free text per variant**, not versioned terms (screen AD-07).
- **Money and errors use the old format.** Money is still a decimal string plus `currency`, and errors still use DRF's body, not the contract's problem format.
- **Bulk actions are not atomic.** They run one product at a time from the browser; a failure leaves the others done and lists the failed one.
- **Not run:** real ESLint, Vitest, CI and automated browser tests (owner chose CI only; no remote). The new tests have not run on MySQL.

### Risks

- **Removing a spec definition** is not possible, by design; a definition created by mistake can only be relabelled. Turning one into a different type is refused while products use it.
- **The migration's spec-key conversion** merges labels that differ only in punctuation or case (for example "Main camera" and "Main Camera"). The first value wins; the scratch test had no such pair.
