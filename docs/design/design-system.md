# SMCS design system

**Phase:** 02 — Brand, UX research, wireframes and motion
**Status:** Proposed. **Brand pending approval (D-01).** The name "SMCS" is a working name; logo, palette and type are a direction for owner review, not a finished identity.
**Sources:** NFR-01, NFR-02, BR-04, BR-12, BR-17, BR-27; decisions D-01, D-03, D-30, D-32; [tokens.json](tokens/tokens.json) (single source of truth); [contrast report](tokens/contrast.md) (generated).

## 1 Brand concept

**Idea: "clear light on dark glass."** A phone is a slab of glass that lights up. The identity uses deep neutral surfaces (Obsidian, Graphite), one cool light (Indigo → Cyan) and generous space, so the products and the facts about them (price, stock, condition, warranty) are the brightest things on screen.

| Principle | What it means in the UI |
| --- | --- |
| Honest | Real stock and price states only. No countdowns except a real payment hold, no fake "X people viewing", no invented ratings or best sellers (D-32). Draft policies are labeled as drafts (D-04). |
| Clear | One primary action per view. Status in words plus icon, never color alone. Khmer and English get equal care. |
| Calm premium | Cinematic moments live on the storefront home and product pages only. Checkout, POS and admin are quiet and fast. |
| Built for the counter | POS is designed for a scanner, a touchscreen and a queue of customers: large targets, keyboard first, no decoration. |

**Surfaces have different jobs** (NFR-01): storefront is experience-first, POS is speed-first, admin is productivity-first. They share tokens and components; density and motion differ (§7, [motion-spec.md](motion-spec.md)).

**Voice and tone.** Plain, specific, respectful. Say what happened and what to do next: "This phone sold out while you were checking out. Your card was not charged." — not "Error 409". Khmer copy is written for Khmer readers, not translated word for word; every Khmer string in this phase is a **draft translation pending native review**.

## 2 Logo direction (concept, pending D-01)

![Logo concept](brand/logo-concept.svg)

**Concept A — "Signal slab":** a phone slab tilted −14° inside a rounded square, crossed by an Indigo→Cyan light band; a small cyan dot reads as camera or signal. Files: [mark.svg](brand/mark.svg), [logo-concept.svg](brand/logo-concept.svg). Both are original vector drawings made in this phase.

| Rule | Value |
| --- | --- |
| Clear space | One quarter of the mark's width on all sides |
| Minimum size | Mark 24 px (favicon 32 px uses the mark alone); lockup 120 px wide |
| Backgrounds | Mark keeps its own Obsidian tile, so it works on light and dark |
| Khmer lockup | Reserved: Khmer store name under or beside the wordmark in Kantumruy Pro, once a name is approved |
| Do not | Recolor the band, add effects or outlines, place the band behind text, imitate phone-maker logos, use the mark as a payment or QR logo |

Open for the owner: final store name (English and Khmer), whether to keep the mark, and trademark search before any print or signage use.

## 3 Color

### 3.1 Palette

The BRD palette is the brand palette. The semantic layer picks accessible steps from it:

| BRD name | Hex | Role |
| --- | --- | --- |
| Obsidian | #09090B | Dark background; text in light theme |
| Graphite | #18181B | Dark surfaces |
| Porcelain | #F8FAFC | Light background; text in dark theme |
| Indigo | #6366F1 | Brand gradient start, large graphics. **Not** used for text or button labels: 4.47:1 on white (below 4.5:1). Light theme uses Indigo 600 #4F46E5; dark theme uses Indigo 400 #818CF8 with a dark label. |
| Cyan | #22D3EE | Brand gradient end; dark-theme accent and focus ring (11.0:1 on Obsidian). Decorative only in light theme (1.8:1 on white). |
| Emerald | #10B981 | Success in dark theme; light theme uses Emerald 700 #047857 for text |

Supporting steps (zinc, slate, amber, red) are listed in [tokens.json](tokens/tokens.json).

### 3.2 Semantic tokens

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `bg` | Porcelain | Obsidian | Page background |
| `surface` / `surface-raised` | White / White | Graphite / Zinc 800 | Cards, sheets, dialogs |
| `surface-muted` | Slate 100 | Zinc 800 | Filters panel, table header, skeleton base |
| `border` / `border-strong` | Slate 200 / Zinc 500 | Zinc 800 / Zinc 500 | Dividers / input and control boundaries (≥ 3:1) |
| `text` / `text-muted` | Obsidian / Zinc 600 | Porcelain / Zinc 400 | Body / secondary text |
| `primary`, `primary-hover`, `on-primary` | Indigo 600, 700, white | Indigo 400, 300, Obsidian | Primary buttons, selected states |
| `primary-soft`, `on-primary-soft` | Indigo 50, 700 | Indigo 950, 300 | Selected chips, active nav |
| `accent` | Cyan 700 | Cyan 400 | Highlights, info icons |
| `link`, `focus` | Indigo 600 | Indigo 300 / Cyan 400 | Links / focus ring |
| `success`, `warning`, `danger`, `info` (+ `-soft`) | Emerald 700, Amber 700, Red 700, Cyan 700 | Emerald 400, Amber 300, Red 400, Cyan 300 | Status text and banners |
| `brand-start` → `brand-end` | Indigo 500 → Cyan 400 | same | Decorative gradient only, never behind body text |

All 27 text and control pairs pass in both themes; the lowest are warning text on its banner (4.84:1, light) and the input border on dark cards (3.67:1). Full table: [contrast.md](tokens/contrast.md).

### 3.3 Color rules

- Status always has text and an icon: in stock ✓ "In stock", low stock "Only a few left" (no number unless the API returns `max_orderable`), out of stock "Out of stock" with the add button disabled and the reason shown.
- Order and payment badges use the customer label table from [state-machines.md §1.3](../architecture/state-machines.md#13-customer-facing-labels); color is secondary.
- Gradients and glows are decoration. Text on images or gradients needs a scrim that keeps 4.5:1.
- Prices use `text`, never a sale red; a sale shows the list price struck through plus the word "Sale" (D-30).
- Prototype and demo content is marked with an amber "Simulated" tag; it uses `warning-soft` so it cannot be mistaken for a real status.

## 4 Typography

| Role | Family (English) | Family (Khmer) | Notes |
| --- | --- | --- | --- |
| Display (hero, headings) | Plus Jakarta Sans 600–700 | Kantumruy Pro 600–700 | Tracking −0.02em in English only |
| Body and UI | Inter 400–600 | Kantumruy Pro 400–600 | Tabular figures for prices, quantities, tables (`font-variant-numeric: tabular-nums`) |
| Codes (SKU, IMEI last 4, order numbers) | system monospace | system monospace | Never the full IMEI on public screens (BR-05) |

All three families are SIL Open Font License 1.1 (see [asset-register.md](asset-register.md)). Production self-hosts WOFF2 subsets (Latin, Khmer), `font-display: swap`, preloads only the body regular weight, and uses `size-adjust` fallback faces to keep CLS ≤ 0.1.

### 4.1 Scale

| Step | English size / line height | Khmer size / line height | Typical use |
| --- | --- | --- | --- |
| caption | 12 / 16 | 13 / 22 | Meta, badges |
| body-sm | 14 / 20 | 14 / 24 | Tables, helper text |
| body | 16 / 24 | 16 / 28 | Default text, inputs |
| body-lg | 18 / 28 | 18 / 32 | Lead paragraphs, POS line items |
| title-sm | 20 / 28 | 20 / 34 | Card titles, dialog titles |
| title | 24 / 32 | 24 / 38 | Section titles |
| heading | 30 / 38 | 28 / 44 | Page titles |
| display-sm | 36 / 44 | 32 / 50 | Product name on detail |
| display | 48 / 52 | 42 / 62 | Section heroes |
| hero | clamp(40–72) / 1.05 | clamp(34–60) / 1.4 | Home hero only |

### 4.2 Khmer rules

- Khmer stacks consonant subscripts (coeng) and vowels above and below the base line, so line heights are 1.4–1.75× (English 1.05–1.5×). Never clip text vertically: no fixed-height text boxes, no `overflow: hidden` on single lines of Khmer.
- Khmer has no spaces between words. Authored copy uses zero-width spaces (U+200B) between words so lines can break; never justify Khmer text.
- No letter-spacing and no `text-transform` on Khmer. English eyebrow labels may use uppercase; the same label in Khmer is sentence case.
- Minimum Khmer text size is 13 px. Kantumruy Pro bold above 700 or synthesized bold is not used.
- Khmer strings run 10–40% longer or shorter than English. Buttons and tabs size to content; nav labels have a two-line allowance at 320 px.
- `lang="km"` on the root element when Khmer is active, and on any Khmer fragment inside English content (and vice versa), so screen readers and fonts switch correctly.
- Numbers: Western digits in both languages for prices, phone numbers and codes (matches receipts and payment apps). Khmer digits are not used in V1 (owner may change).

## 5 Layout

### 5.1 Breakpoints and test widths

| Token | Min width | Test width | Layout |
| --- | --- | --- | --- |
| base | 0 | 320, 390 | One column; bottom navigation (storefront); sheets for filters and menus |
| `md` | 768 | 768 | Two columns where useful; POS usable on tablet portrait |
| `lg` | 1024 | 1024 | Sidebar filters, admin sidebar, POS split view |
| `xl` | 1280 | — | Content max width 1280 (storefront) |
| `2xl` | 1440 | 1440 | Admin max 1600; storefront centered |

320 px is the minimum supported width (WCAG 1.4.10 reflow); no horizontal page scroll at 320 px except inside data tables (§8.6).

### 5.2 Grid and spacing

- Spacing is a 4 px scale (`space-1` = 4 px … `space-32` = 128 px). Component internals use 4–16; sections use 48–128 on storefront, 16–32 in admin.
- Grid: 4 columns (base), 8 (md), 12 (lg+). Gutters 16 / 24 / 32 px. Page padding 16 px (base), 24 (md), 32 (lg+).
- Storefront sections alternate full-bleed and contained; product grids are 2 columns at 320–639, 3 at 768, 4 at 1024+.

### 5.3 Radii, elevation, borders

| Token | Value | Use |
| --- | --- | --- |
| `radius-sm` 6 · `md` 10 · `lg` 14 · `xl` 20 · `2xl` 28 | | Inputs and buttons `md`; cards `xl`; sheets and hero panels `2xl`; badges `full` |
| `shadow-xs…lg` | per theme | Light theme uses soft shadows; dark theme relies on surface steps and a 1 px border, with shadows for overlays only |
| `shadow-glow` | Indigo/Cyan | Hover on featured product cards (storefront only) |
| z-index | sticky 20, header 30, dropdown 40, sheet 50, dialog 60, toast 70 | |

### 5.4 Density by surface

| Surface | Control height | Touch target | Table row | Base text |
| --- | --- | --- | --- | --- |
| Storefront | 44–48 px | ≥ 44 × 44 | — | body 16 |
| POS | 56 px primary, 48 secondary | ≥ 56 × 56 for sell actions | 56 (cart lines) | body-lg 18 |
| Admin | 40 px (32 compact) | ≥ 24 × 24 (WCAG 2.5.8), 40 preferred | 48 (40 compact) | body-sm 14 |

## 6 Iconography

- Stroke icons on a 24 px grid, 1.75 px stroke, round caps and joins; sizes 16, 20, 24. The build candidate is Lucide (ISC license), already used by the existing frontend; the prototypes use original inline SVG icons drawn in this phase.
- Icon-only buttons have an accessible name (`aria-label`) and a tooltip on pointer devices. Icons never carry meaning alone.
- Phone-maker logos are **not** icons. Brands appear as text chips unless the owner supplies logos with permission (asset register).
- Payment method marks (KHQR, bank apps) are used only as the provider's brand guidelines allow; until then, text labels.

## 7 Component inventory

Built in Phase 03 onward as `packages/ui` on shadcn/ui (Radix primitives) with these tokens. "Surfaces": S storefront, P POS, A admin.

| # | Component | Variants and states | Surfaces | Accessibility pattern |
| --- | --- | --- | --- | --- |
| C01 | Button | primary, secondary, ghost, danger, link; sm/md/lg/pos; idle, hover, focus, active, loading, disabled | S P A | Native `button`; loading keeps width, adds spinner and `aria-busy`, blocks double submit |
| C02 | Icon button | as C01 | S P A | `aria-label` required |
| C03 | Text field, textarea | default, focus, invalid, disabled, read-only; prefix/suffix | S P A | Visible label; error via `aria-describedby`; no placeholder-as-label |
| C04 | Money field | USD (2 dp), KHR (0 dp) | P A | `inputmode="decimal"`; formats on blur; never floats |
| C05 | Quantity stepper | min/max from API, disabled at limit | S P | Group with labeled − / + buttons and a number input |
| C06 | Select, combobox | single, searchable | S P A | Radix Select / combobox pattern |
| C07 | Checkbox, radio, switch | | S P A | Native inputs, 24 px hit area minimum |
| C08 | Variant picker | storage, color, condition swatches; out-of-stock and unavailable options | S | Radio group; unavailable options stay focusable with "Out of stock" in the name |
| C09 | Badge / status pill | stock, order, payment, fulfillment, demo/simulated | S P A | Text + icon; not interactive |
| C10 | Price block | price, list price, sale, KHR estimate | S P | KHR line labeled "≈ estimate" (D-12) |
| C11 | Product card | default, hover, out of stock, used (grade), skeleton | S | One link per card (title); add-to-cart button separate |
| C12 | Media gallery | thumbnails, zoom, placeholder | S | Buttons for prev/next; no swipe-only control (WCAG 2.5.7) |
| C13 | Spec table | grouped, comparison, unknown values | S A | `table` with `th scope`; unknown shown as "Unknown" not "–" |
| C14 | Filter panel / filter sheet | desktop sidebar, mobile bottom sheet, applied chips | S A | Sheet = modal dialog; results count announced |
| C15 | Pagination | numbered (shop), cursor "Load more" (admin) | S A | `nav` with `aria-label`; current page `aria-current` |
| C16 | Tabs | underline, segmented | S P A | Radix Tabs |
| C17 | Dialog | info, form, confirm, destructive confirm | S P A | Focus trap, Esc closes (except while submitting), focus returns to trigger, title as accessible name |
| C18 | Sheet / drawer | bottom (mobile), side (admin detail) | S A | Same as dialog |
| C19 | Toast | success, info, error-with-action | S P A | Polite live region; errors that need action are inline, not only toasts |
| C20 | Inline banner | info, warning, danger, draft-policy, simulated | S P A | `role="status"` or `role="alert"` by severity |
| C21 | Skeleton | text, card, table row, image | S A | `aria-busy` on the container; skeleton hidden from screen readers |
| C22 | Empty state | first-use, no results, filtered out, permission | S P A | Heading + one next action |
| C23 | Error state | inline field, section, page (404, 500), offline | S P A | Says what failed and offers retry |
| C24 | Stepper / progress | checkout steps | S | Ordered list, current step `aria-current="step"` |
| C25 | Sticky action bar | cart total + checkout, product add-to-cart, POS pay | S P | Does not cover focused content (`scroll-padding-bottom`, WCAG 2.4.11) |
| C26 | Order timeline | entries from API timeline | S A | Ordered list with times |
| C27 | KHQR panel | pending (QR + amount + timer), verifying, paid, expired, failed, in review, test mode | S P | QR has text alternative (amount, merchant, expiry); timer announced at 2 min and expiry only |
| C28 | Address form | Cambodian address fields, zone | S | Autocomplete attributes; saved addresses reused (WCAG 3.3.7) |
| C29 | Data table | sortable, filterable, selectable, row actions, sticky header/first column | A | `table` semantics, `aria-sort`, caption; collapse pattern §8.6 |
| C30 | Toolbar / filter bar | search, filters, saved views, export | A | |
| C31 | Scanner input | keyboard-wedge barcode/IMEI field, manual entry | P A | Always-focused field with visible label; result announced |
| C32 | Unit picker | list of sellable units (masked IMEI, grade, battery) | P A | Radio list in a dialog; scan selects |
| C33 | Cart line (POS) | qty, unit, discount, remove | P | Large targets; discount needs reason |
| C34 | Tender pad | quick amounts, keypad, change due | P | Buttons with values as names |
| C35 | Receipt view | screen, print (80 mm), reprint banner | P S | Print stylesheet |
| C36 | Approval dialog | manager re-auth for over-limit discount/refund | P A | Credential fields with autocomplete; no CAPTCHA |
| C37 | Kanban/queue card | fulfillment queue, pickups awaiting | A P | List semantics, not drag-only |
| C38 | KPI tile | dashboard numbers with period | A | Number + label + period; no color-only trend |
| C39 | Header / nav | storefront top bar, mobile bottom bar, admin sidebar, POS top bar | S P A | Landmarks, skip link |
| C40 | Language, theme, motion toggles | en/km, light/dark/system, motion full/reduced | S P A | Persisted (signed-in: `updateMe`; guests: local storage) |

## 8 Interaction specifications

### 8.1 Buttons and submissions

- Every command button disables and shows progress while its request runs; the same Idempotency-Key is reused if the user retries ([api/README.md](../api/README.md#idempotency)).
- After success, focus moves to the result (heading of the new page, or the toast/banner region for in-place updates).
- Destructive or financial actions (cancel order, refund, write-off, manual payment confirm, discount over limit) open a confirm dialog that names the object and amount and requires a reason where the API requires one (BR-27, AT-BR27-3).

### 8.2 Forms

- Validate on blur and on submit; never block typing. Server errors map to fields by `errors[].field`; others show in a banner at the top with a link to each field.
- Inputs use correct `type`, `inputmode` and `autocomplete` (email, tel, street-address, one-time-code not used). Password fields allow paste and password managers (WCAG 3.3.8).
- Phone numbers: Cambodian format hint "012 345 678", stored as entered plus normalized by the server.

### 8.3 Cart and checkout

- Cart never reserves stock; the cart page re-checks availability and shows per-line warnings from the API (`PRICE_CHANGED_SINCE_ADDED`, `LOW_STOCK`, `OUT_OF_STOCK`, `UNAVAILABLE`).
- Checkout calls `quoteCheckout` whenever method, address or payment changes; the review step shows the server quote. If `placeOrder` returns `PRICE_CHANGED`, the review step shows old vs new totals and asks for reconfirmation (BR-13, AT-BR13-3). `OUT_OF_STOCK` returns the customer to the review with the affected line marked.
- Payment methods that are unavailable stay visible but disabled with the reason ("Cash on delivery is not available for orders over $X in this zone") — from `quoteCheckout.cod_available` and storefront config.
- On mobile the order total and the primary action sit in a sticky bar (C25). There is no motion in checkout other than state feedback (NFR-02).

### 8.4 KHQR payment

- The QR, amount, currency, merchant name and expiry time are shown together. A test-mode attempt shows "Test payment — no money moves" (`is_test_mode`).
- The page polls `getPaymentAttempt` (respecting `Retry-After`) and shows server states only: *Waiting for payment → Checking with the bank → Paid* or *Expired*, *Failed*, *Being reviewed*. A frontend redirect or a screenshot never marks payment as paid (BR-23).
- Same-device payers can save the QR image and see the amount to copy; a "pay with app" deep link is added only if the chosen provider documents one (D-35).
- When the hold ends, the panel offers "Try again" (new attempt via `createPaymentAttempt` if the order is still pending) or explains that stock was released.

### 8.5 POS

- The scanner field keeps focus after every action except while a dialog is open; a scan adds the item or opens the unit picker. Unknown or unavailable identifiers produce an assertive announcement and a red inline message; reserved units say "Reserved for order SO-…" (AT-BR17-2).
- Keyboard: `/` focuses search, `F2` pay, `F4` hold/cancel, `Esc` closes dialogs; all actions also have visible buttons.
- Cash payment shows quick-tender buttons (exact, next 5/10/50/100) and computes change on the server quote; insufficient tender disables "Complete sale".
- After a sale the receipt screen offers Print, Reprint (later, audited) and New sale; the next sale starts with focus in the scanner field.

### 8.6 Admin tables: collapse and scroll pattern

| Width | Pattern |
| --- | --- |
| ≥ 1024 | Full table; sticky header; row actions in the last column; bulk select where the API supports it |
| 768–1023 | Table scrolls horizontally inside its container with a sticky first column (identifier) and a visible scroll shadow; low-priority columns hidden behind a "Columns" menu |
| < 768 | Each row becomes a card: identifier and status on top, 2–4 key fields as a definition list, actions in a menu; sorting moves to a select |

Tables always state the active filters, total or "more results" (cursor pages), and have empty, loading (skeleton rows) and error states. Exports go through a dialog that states filters and whether personal data is included (AT-BR27-2).

### 8.7 Mobile patterns

- **Filter sheet:** a bottom sheet (modal) with grouped filters, a live result count, "Clear all" and a sticky "Show N results" button. Applied filters appear as removable chips above the grid. Filters live in the URL (AT-BR12-1).
- **Sticky actions:** product detail (price + Add to cart), cart (total + Checkout), checkout (total + next step). The bar respects the safe-area inset and never hides the focused element.
- **Bottom navigation (storefront):** Home, Shop, Compare, Cart (with count), Account. It hides on checkout and payment routes to keep focus on the task.

## 9 State patterns

Every data screen designs these states ([screen-map.md](screen-map.md) lists them per screen):

| State | Pattern |
| --- | --- |
| Loading | Skeleton matching the final layout after 200 ms (no flash for fast responses); spinners only inside buttons |
| Empty | Explains why and offers one next action (e.g. "No phones match these filters" → Clear filters) |
| Error | Section-level message with retry; page-level 404/500 with links home and to support; never a raw error code alone |
| Disabled | Visible reason next to or under the control; disabled controls stay readable (≥ 4.5:1 text where they carry information) |
| Offline | Top banner "You're offline — changes will not be saved"; actions that write are disabled; POS shows a blocking banner because sales need the server (no offline POS in V1) |
| Success | Inline confirmation with the reference (order number, receipt number) and the next step |
| Denied | "You don't have access to this" with the role needed, and a link back; never a blank page |
| Stale | "Updated 2 min ago" with refresh on lists that do not live-update |
| Simulated | Amber "Simulated" tag on any prototype or demo-only content |

## 10 Tokens in code

- [tokens.json](tokens/tokens.json) is edited by hand. `python -I docs/design/tokens/build_tokens.py` generates [prototypes/assets/tokens.css](prototypes/assets/tokens.css) and [contrast.md](tokens/contrast.md); `--check` fails if either is stale or a pair drops below its minimum.
- Phase 03 moves the same JSON into `packages/ui` and maps it to Tailwind theme variables so all three apps use one token package (AT-NFR01-1).
- Theme: `data-theme="light|dark"` on `<html>`, defaulting to the OS setting. Motion: `data-motion="reduce|full"` overrides the OS setting. Language: `lang="en|km"`.
