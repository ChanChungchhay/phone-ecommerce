# Phase 07 gate report: storefront foundation, discovery and product experience

**Date:** 2026-12-15
**Branch:** `phase/07-storefront` (from the Phase 06 commit `dafbabe`). Committed on 2026-12-15 as "Phase 07: storefront discovery, product pages and exchange rate"; not merged into `main` yet.
**Status:** Local checks pass on SQLite (§4). The browser checks pass (§4a), including six problems found and fixed during them. The gate items are met (§5):

- Discovery (search, filters, sorting, pages, brand and category pages) and comparison read the real seeded database through the API.
- No invented figures: "Best sellers" appears only when completed orders exist; otherwise the slot is labelled "Featured".
- No misleading buy buttons: an unavailable variant shows a disabled "Out of stock" button, and its card has no bag button.
- Mobile and accessibility smoke checks pass: 320–1440 px, keyboard use, Khmer, light and dark themes, reduced motion.

Not run: **Lighthouse** and an **automated accessibility scan** (both need downloads; you chose CI only). §4b records the speed measured in the built-in browser instead. Other partial items are in §5 and §7.

## 1 Objective and requirement IDs

Phase 07 turns the storefront into a shop that finds products on the server, shows each product and variant honestly, and works on small screens, in Khmer and with the keyboard.

Requirements: **BR-12** Storefront (AT-BR12-1 to -4), **BR-13** Shopping tools (AT-BR13-4; the cart tests AT-BR13-1 to -3 belong to Phase 08), **BR-04** Currency and localization (AT-BR04-2), **NFR-01** Design (AT-NFR01-2), **NFR-02** Motion and accessibility (AT-NFR02-2, -3; -1 manual only), **NFR-03** Performance (AT-NFR03-2; -1 partial). Decision: **D-12**.

## 2 Owner decisions

Asked in the development chat on 2026-12-15, before any change:

| Question | Owner's answer | Effect |
| --- | --- | --- |
| Where does the KHR rate come from? (D-12) | **"Owner sets the rate (Recommended)"** | The owner enters riel per US dollar in admin. Each change is kept with its start time and cannot be edited. Converted prices are marked "≈" and name the rate and its date. D-12 is **Approved** in the [decision register](../business/decision-register.md). |
| Where is the wishlist kept? | **"Account when signed in (Recommended)"** | Signed-in shoppers keep the list in their account on every device. A visitor's list stays on the device and moves into the account at sign-in. |
| What goes in the home page slots? | **"Service messages only (Recommended)"** | Warranty, pickup, delivery and help messages plus real featured products. No promotions or banners until you supply them (A-12). |

Design choices made without asking, each reversible:

| Choice | Why |
| --- | --- |
| The shop shows 12 products a page; the API accepts `page_size` up to 48 | 12 fills 2, 3 or 4 columns evenly; a cap keeps each request small |
| Filters live in the address (`q`, `category`, `brand`, `condition`, `storage`, `min`, `max`, `stock`, `sort`, `page`) | Links can be shared, and Back and Forward work. Malformed values are dropped rather than sent |
| Price filters are in US dollars; riel prices are compared through the current rate | One input pair works for both currencies. With no rate, riel prices are left out of a price filter instead of guessed |
| "Pre-owned" is a filter (`condition=USED`), not a category | Used phones are variants of normal products. The home tiles hide a category named "pre-owned" when used stock exists, so it does not appear twice |
| Product pages ask for stock again when the page regains focus and every minute | Availability goes stale while a tab sits open. Checkout checks again anyway |
| The store no longer downloads the whole catalog when the app opens; only the POS still loads it | Shop pages ask the server for one page at a time |
| No 3D viewer | No licensed 3D models exist (A-13); photos with keyboard zoom instead |
| The home page's delivery line says "Delivery: area and fee confirmed at checkout" instead of "Delivery in Cambodia" and "Pay on delivery" | Delivery areas and cash-on-delivery rules are not decided yet, so the page does not promise them |

## 3 Changes

### Gap review of the existing build

| Already present (kept) | Missing (added in Phase 07) |
| --- | --- |
| Home, shop, product, compare and wishlist pages | Server-side search, filters and pages. The old shop loaded every product into the browser and filtered there |
| Catalog API with brand, category, condition, price, feature and spec filters | Storage, in-stock, featured, `ids` and `slugs` filters; search across all words and fields; `page_size`; counts per brand and category |
| Light and dark themes, English and Khmer, display currency switch | An owner-set exchange rate. The old shop used a fixed 4,100 in the code |
| Wishlist and comparison kept on the device | Wishlist in the account, moved over at sign-in |
| Variant dropdown, used-device picker, specs, compatible products | Variant choice in the address, accessible variant options, zoom without a mouse, live stock, honest out-of-stock state |
| Header with links | Shop mega menu, brand and category pages, page titles and descriptions, error pages per route |

### Backend

- [models.py](../../backend/commerce/models.py):
  - new `ExchangeRate`: rate (4 decimal places, above zero by constraint), start time, note, who set it. Append-only (`AppendOnlyError` now names the model);
  - new `WishlistItem`, one row per person and product.
- [0006_storefront_rates_wishlist.py](../../backend/commerce/migrations/0006_storefront_rates_wishlist.py) (new): creates both tables. No data changes.
- [access.py](../../backend/commerce/access.py): new capability `manage_exchange_rate`. The owner has it; the owner may grant it to a person in the permissions editor.
- [catalog_views.py](../../backend/commerce/catalog_views.py):
  - filters `storage`, `in_stock`, `featured`, `ids`, `slugs`;
  - condition, storage, price and in-stock apply to the same variant;
  - search matches every word (up to 6) across product, brand, category, specification and variant fields;
  - riel prices filter and sort through the current rate;
  - `page_size` up to 48;
  - metadata adds `storages`, `conditions` and `product_count`.
- [storefront_views.py](../../backend/commerce/storefront_views.py) (new): the public rate, the admin rate history and form (audited as `EXCHANGE_RATE_SET`), and the wishlist.
- [urls.py](../../backend/smcs/urls.py): `catalog/exchange-rate/`, `admin/exchange-rates/`, `wishlist/`, `wishlist/{id}/`.
- [settings.py](../../backend/smcs/settings.py): the schema enum name `ConditionEnum` is pinned to the variant's condition choices.
- [seed_demo.py](../../backend/commerce/management/commands/seed_demo.py): sets a demo rate of 4,100 with the note "Demo rate from seed_demo, not a real rate." (development only).
- [test_storefront.py](../../backend/commerce/test_storefront.py) (new): 13 tests: rates, filters, search, best sellers, riel prices and the wishlist.

### Frontend

- [shop.tsx](../../frontend/src/shop.tsx) (new): the shop, brand and category pages.
  - Search box, sort, filter panel (a side panel on wide screens, a drawer on narrow ones), removable filter chips and a live result count.
  - Pages are links; changing page moves focus to the results.
  - Loading, updating (old results dimmed), error with retry, no results with "Clear search and filters", and an unknown brand or category.
- [product.tsx](../../frontend/src/product.tsx) (new): the product page.
  - Gallery with thumbnails (arrow keys) and a zoom dialog: 1× to 3× with buttons or `+`/`-`, arrow keys to look around, Escape to close.
  - Variant options as radio buttons; the choice updates price, stock, SKU and the address (`?sku=`).
  - The used-device picker shows grade and battery for each device, and "Unknown" for anything not checked. Inspection notes are marked "Not published. Ask staff before you buy."
  - Warranty, specifications and explicitly compatible accessories ("Works with" on an accessory).
  - Product details for search engines (JSON-LD). An unpublished or unknown product shows "Product unavailable".
- [catalog.tsx](../../frontend/src/catalog.tsx) (rewritten):
  - **Product cards:** price ("From" when variants differ), the option shown, availability, wishlist and compare. No bag button when nothing is in stock.
  - **Home:** hero, service messages, brands, "Best sellers" or "Featured", category tiles, new arrivals, accessories that fit the phones shown, and "Before you buy".
  - **Wishlist** and **Compare:** comparison of up to three products, "Differs" tags, "Show only differences", "Unknown" values.
- [catalog-data.ts](../../frontend/src/catalog-data.ts) (new): a short-lived cache for public catalog reads with refetch on focus. Parts of a page that ask for the same address at once share one request.
- [catalog-query.ts](../../frontend/src/catalog-query.ts) (new) and [catalog-query.test.ts](../../frontend/src/catalog-query.test.ts): address-to-API translation, filter chips, page numbers, riel and dollar estimates, image sizes.
- [ui.tsx](../../frontend/src/ui.tsx):
  - the Shop mega menu (Categories, Brands, Explore, help), opened by a button and closed by Escape, a click outside or leaving it;
  - mobile menu with categories and brands;
  - page titles, descriptions, canonical links and `noindex` on private pages;
  - an error boundary per route that offers a reload when the app was updated;
  - the currency switch is disabled when no rate is set.
- [store.tsx](../../frontend/src/store.tsx): the rate from the API, the account wishlist with sign-in merge, catalog products loaded only for the POS.
- [exchangeRates.tsx](../../frontend/src/exchangeRates.tsx) (new): Admin → Exchange rate: form, confirmation and history with "In use" and "Scheduled" tags.
- [discovery.css](../../frontend/src/discovery.css) (new): styles for all of the above. Animations only run when reduced motion is off. Khmer text gets more line height and no letter spacing.
- [access.ts](../../frontend/src/access.ts), [admin.tsx](../../frontend/src/admin.tsx), [main.tsx](../../frontend/src/main.tsx), [pos.tsx](../../frontend/src/pos.tsx), [quick-search.tsx](../../frontend/src/quick-search.tsx): the new admin section, routes and server search in the quick search.
- `frontend/public/images/`: smaller copies of the demo photos for `srcset` (A-17, A-18) and a labelled placeholder for photos that fail to load (A-20).

### Documentation

- [decision-register.md](../business/decision-register.md): D-12 approved. The summary is now 6 Approved · 34 Proposed · 7 Blocked.
- [docs/api/README.md](../api/README.md): "Storefront discovery, exchange rate and wishlist (as built in Phase 07)", including the differences from `openapi.yaml`.
- [asset-register.md](../design/asset-register.md): the image copies under A-17 and A-18 with sizes; new A-20 for the placeholder.
- [architecture/README.md](../architecture/README.md): D-12 marked approved.
- [check_phase07.py](checks/check_phase07.py) (new).
- [check_phase05.py](checks/check_phase05.py): reads `product.tsx` as well as `catalog.tsx`, because Phase 07 moved the product page there.
- [check_phase06.py](checks/check_phase06.py): checks that the decision summary exists rather than pinning Phase 06's counts; `check_phase00.py` checks the counts against the rows.

## 4 Commands and exit status

All on the development machine, 2026-12-15, SQLite unless stated.

| Command | Exit | Result |
| --- | --- | --- |
| `manage.py makemigrations commerce` | 0 | `0006_storefront_rates_wishlist` (line endings changed to LF) |
| `manage.py test commerce.test_storefront commerce.test_catalog` | 0 | 42 tests OK (before the best-seller test was added) |
| `manage.py test commerce.test_storefront` (final) | 0 | 13 tests OK |
| `manage.py test --parallel 1` (final) | 0 | 162 tests OK, 9 skipped (the MySQL-only tests from Phase 06) |
| `ruff check commerce smcs` | 0 | All checks passed |
| `manage.py spectacular --validate --fail-on-warn` (first run) | 1 | One warning: two condition choice sets shared the name `ConditionEnum` |
| `manage.py spectacular --validate --fail-on-warn` (final) | 0 | 0 errors, 0 warnings. Compared with Phase 06: 4 paths and 8 components added, none removed; `CatalogMetadata` gains `storages` and `conditions` |
| `manage.py makemigrations --check --dry-run` / `manage.py check` | 0 / 0 | No changes / no issues |
| `tsc --noEmit` (app) / `tsc` over test files with the Phase 03 stub | 0 / 0 | Pass |
| Frontend unit tests on the local stand-in for Vitest | 0 | 33 passed (8 new for the shop helpers) |
| `vite build` (`--max-old-space-size=512`, scratch output) | 0 | Main script 435 kB (132 kB compressed), styles 81 kB (19 kB compressed) |
| `scripts/check_secrets.py` (new files marked intent-to-add) | 0 | 0 problems in 378 tracked files |
| `python -m unittest discover -s ../deploy -p "test_*.py"` | 0 | 7 tests OK |
| `check_phase00.py docs/business` / `01` / `02` / `03` / `04` / `06` | 0 | PASS / 23 passed, 1 skipped / 18 / 79 / 86 / 84 passed |
| `check_phase05.py` (first run) | 1 | 2 failed: it looked for the product page in `catalog.tsx`. Device options had also lost their battery health; both fixed (§3 Documentation, §4a) |
| `check_phase05.py` (final) | 0 | 74 passed |
| `check_phase07.py` | 0 | 72 passed (after this report was written) |

`npm audit` was not re-run: no dependency changed.

### 4a Browser checks

A throwaway API on port 8017 (scratch SQLite, `seed_demo`), Vite on 5183, and later the production build on 5184 were started for this. Your servers on 8000 and 5173 were not touched. For paging, 14 extra test products were added to the scratch database only. Demo customer and owner accounts were used for the signed-in checks.

| Check | Result |
| --- | --- |
| Home, 1280 px | Featured (no completed orders, so no "Best sellers"), brand strip with counts, category tiles, new arrivals, "Accessories that fit", "Before you buy" |
| Shop mega menu | Opens with `aria-expanded`; links to real categories and brands; Escape closes it and returns focus. **Fixed during this check:** header link styles leaked into the panel |
| `/shop?brand=google&sort=price-desc` | Read from the address: 1 product, the chip "Brand: Google", the sort selected |
| Filter drawer, narrow window | Opens as a modal with focus on Close. Pre-owned plus maximum 700 updates the address (`?condition=USED&max=700`) and the button ("Show 1 result"). Escape closes it and focus returns to the Filters button. **Fixed during this check:** radio buttons were drawn as text boxes |
| Back button | Returns to the unfiltered shop (6 products) |
| Search "zzznothing" | "No products match", with "Clear search and filters" |
| `?brand=apple&page=4` | Resets to page 1 |
| Paging (15 Google products) | "15 products, page 1 of 2"; page 2 link; title "Shop · Page 2"; focus moves to the results |
| Product page: choose 512 GB, then arrow up | 512 GB: $1,199.00, "Out of stock", SKU and address updated, disabled "Out of stock" button. Arrow up selects 256 GB: $999.00, "In stock" |
| Stock sold out while the page is open | Stock for 256 GB written off in the scratch database; returning to the tab shows "Out of stock" and removes Add to bag |
| Zoom by keyboard | Enter opens it at 2×; arrow keys move around; `+` gives 3×, `-` back to 1× (zoom out then disabled); Escape closes and focus returns to the photo. The browser tool could not send `+`/`-`, so those two were sent as key events in the page |
| Unpublished product | "Product unavailable" (API `404`). Searching "case" returns only the earbuds, not the unpublished clear case |
| Missing photo | The labelled placeholder appears |
| Compare 3 phones | "Differs" on 9 of 11 rows; Pixel battery "Unknown" |
| KHR estimates | "≈ KHR 2,660,900" for $649; the note gives the rate (4,100) and its date and says customers pay the product's own price |
| Wishlist as a visitor, then sign-in as the demo customer | 2 items saved on the device; after sign-in both are in the account and the device list is empty; removing one updates the account |
| Owner: Admin → Exchange rate | Rate 4,050 starting in 2 days, with confirmation. History shows it "Scheduled" and 4,100 "In use"; the shop keeps 4,100 |
| 320 px, Khmer, light theme | No sideways scroll on 8 pages; Khmer wraps in buttons, variant options and headings. **Fixed during this check:** the header was 1 px too wide in Khmer |
| 375, 768, 1024, 1440 px | No sideways scroll on 6 pages. The hero photo extends a few pixels past its frame for the parallax effect, inside a clipped frame |
| Reduced motion | Checked in the style sheets (the browser pane cannot switch this setting): all 7 animation and transition rules are off when reduced motion is on |
| Console | Only the expected `404` answers (unpublished product, missing test photo, page past the end) |

### 4b Speed baseline (instead of Lighthouse)

Measured in the built-in browser on the production build served locally (port 5184), against the scratch API. No network or CPU throttling, so these numbers are far better than a phone on mobile data would see. They are a baseline to compare later phases against, not a Lighthouse score.

| Page | First paint | Largest paint | Layout shift | Requests | Notes |
| --- | --- | --- | --- | --- | --- |
| Home, first visit | 252 ms | 324 ms (hero photo, 1280 px copy) | 0.036 | 27, 298 KB | Before the footer fix |
| Product page (before fixes) | 96 ms | 236 ms | **0.381** | 23 | The metadata was requested 4 times |
| Product page (after fixes) | 116 ms | 116 ms | 0.000 | 21; 8 API calls, none repeated | **Fixed:** the footer showed mid-screen while loading, then jumped; requests for the same address are now shared |
| Home (after fixes, Khmer) | 160 ms | 160 ms | 0.006 | 26; 9 API calls, none repeated | Pages shown in Khmer; the Khmer font file came from the cache |
| Shop, Google filter (after fixes) | 120 ms | 176 ms | 0.000 | 17; 6 API calls | |

## 5 Acceptance checklist

| Item (Phase 07 prompt / acceptance test) | Status | Evidence |
| --- | --- | --- |
| Responsive shell, sticky header, mega menu, mobile menu, search, language and theme switches, footer and help | PASS | §3 Frontend; §4a |
| Page titles and descriptions; loading and error states per route; preferences kept | PASS | `usePageTitle`, `usePageMeta`, `RouteErrorBoundary`; language, theme and currency saved on the device |
| Khmer font loaded efficiently | PASS | Self-hosted. The Khmer font file covers only Khmer characters (`unicode-range: U+1780-17FF, …`), so the browser fetches it only when Khmer text is shown |
| No links to unreleased features | PASS | Menus list only brands and categories with products; no promotion links |
| Home: hero, brands, categories, featured, new arrivals, accessories that fit, service messages, responsive images, reduced motion | PASS | §4a. Promotions left out by your decision |
| Best sellers only from real sales, otherwise "Featured" (AT-BR12-3) | PASS | `test_best_sellers_come_only_from_completed_orders`; home shows "Featured" on the seeded database |
| Server-side search, filters, sort and pages; state in the address (AT-BR12-1) | PASS | `ShopFilterTests`; §4a address, Back and paging checks |
| Filter drawer on mobile; no results, updating and error states | PASS | §4a. The error state was checked in code and by the stale-page reset, not by stopping the API |
| Cards show price, option and availability; compare and wishlist; nothing unavailable presented as buyable (AT-BR12-4) | PASS | §4a; out-of-stock cards have no bag button; the product page disables the button. Checkout refuses it on the server (Phase 06) |
| Product page: gallery with zoom without a pointer; variant choice updates SKU, price and stock (AT-BR12-2) | PASS | §4a |
| Specs, warranty, used-device unknowns, explicitly compatible accessories | PASS | §4a; unknown battery, grade and inspection notes are labelled |
| Optional 3D with a fallback; light media on slow connections | PARTIAL | No 3D (A-13 not supplied). Data-saver and 2G connections get the smallest photos; not tested on a throttled connection |
| Comparison of 2–3 devices with differences, units and unknowns (AT-BR13-4) | PASS | §4a |
| Wishlist and cart only as the API allows | PASS | Wishlist API with sign-in merge; the cart is unchanged (Phase 08) |
| Public data cached and refetched safely; availability is information (AT-NFR03-2) | PASS | `catalog-data.ts`; refetch on focus and every minute on product pages; checkout checks stock and price on the server (Phase 06) |
| KHR display does not change the order currency (AT-BR04-2) | PASS | Estimates are display only and marked "≈"; orders keep the product currency |
| Orders that convert store the rate (AT-BR04-3) | N/A | No order converts money yet |
| Language preference across devices for signed-in users (AT-BR04-1) | PARTIAL | Kept on the device only |
| Screen-reader status, keyboard, both languages, both themes | PASS (manual) | Live status for results and variant changes; keyboard checks in §4a. No screen reader was run; names and roles were read from the accessibility tree |
| Automated accessibility scan (AT-NFR02-1) | NOT RUN | No scanner installed (CI only) |
| Reduced motion (AT-NFR02-2) | PASS | §4a |
| Assets registered (AT-NFR02-3) | PASS | A-17, A-18 copies and A-20 |
| Layouts 320–1440 px in both themes and languages (AT-NFR01-2) | PASS | §4a. Not reviewed against the Phase 02 design file screen by screen |
| Lighthouse baseline (AT-NFR03-1) | NOT RUN | Needs a download; §4b has the in-browser measurements |
| Tests: API, published and unpublished, variants, filter address, no results, image fallback, stock refresh, layouts, Khmer, reduced motion | PASS | §4 and §4a |
| **Gate:** discovery and comparison from the real seeded database | PASS | §4a |
| **Gate:** no fake metrics or misleading buy buttons | PASS | Best-seller test; out-of-stock states |
| **Gate:** mobile and accessibility smoke | PASS (manual) | §4a; the automated scan is not run |

## 6 API examples

```http
GET  /api/v1/catalog/products/?condition=USED&max_price=700&page_size=12
     → 200 {"count": 1, "next": null, "previous": null, "results": [{"slug": "google-pixel-9-pro", …}]}
GET  /api/v1/catalog/products/?ordering=best_sellers   → 200 {"count": 0, …}  (no completed orders yet)
GET  /api/v1/catalog/exchange-rate/
     → 200 {"id": 1, "base_currency": "USD", "quote_currency": "KHR", "rate": "4100.0000", "effective_from": "2026-12-15T16:09:…Z", "source": "MANUAL"}
POST /api/v1/admin/exchange-rates/   {"rate": "4050", "effective_from": "2026-12-17T02:00:00Z", "note": "Bank rate"}
     → 201 (owner), 403 (manager without the permission)
POST /api/v1/wishlist/   {"product_slug": "galaxy-s25-ultra"}   → 201, then 200 when sent again
POST /api/v1/wishlist/   {"product_slug": "clear-case-for-iphone-16-pro"}   → 400 (not on sale)
```

## 7 Unresolved issues, risks and notes

### Open items for the owner

1. **Back up your MySQL `smcs` database, then run `migrate`.** This applies 0004 (Phase 05), 0005 (Phase 06) and 0006. Then **restart your Django on 8000**.
2. **Enter a real exchange rate** in Admin → Exchange rate. Your database has no rate until you do (`seed_demo` adds a demo rate only on development databases), and until then the shop shows each price in its own currency only.
3. **Run the MySQL tests** from Phase 06 (deferred on 2026-12-15).
4. Review and merge `phase/03-foundation` to `phase/07-storefront` into `main` (none merged; no remote for CI).
5. D-09 (Phase 04) and D-01 (Phase 02) still await approval.
6. Real product photos (A-08), and a decision on the maker logos in the demo photos (A-17). The draft "Clear Case for iPhone 16 Pro" still needs a photo.
7. Banners or promotions, when you want them (A-12).

### Known gaps carried forward

- **Lighthouse and an automated accessibility scan were not run** (they need downloads). Add them to CI.
- **Search engines that do not run JavaScript** see the default page title and description; there is no server rendering or sitemap yet.
- **No 3D viewer** (A-13).
- **Language and comparison lists stay on the device**; only the wishlist follows the account.
- **Filter counts** are totals per brand and category, not counts within the current filters.
- **Empty states are text only;** the illustrations in A-14 are not drawn.
- **Reduced motion and slow connections** were checked by reading the code and styles, not by emulation.
- **The design file review** (AT-NFR01-2) was not done screen by screen.
- Not run: real ESLint, Vitest, CI and automated browser tests (owner chose CI only; no remote).

### Risks

- **The demo rate must not reach the live shop.** It is created only by `seed_demo`, which refuses to run without `DJANGO_DEBUG`.
- **Exact stock counts stay public** (Phase 06 decision); the product page shows them.
- **Stock shown can be up to a minute old** on an open product page. Checkout checks again, so this cannot oversell.
