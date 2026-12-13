# SMCS accessibility specification

**Phase:** 02 — Brand, UX research, wireframes and motion
**Status:** Proposed. **Target: WCAG 2.2 Level AA** on all three surfaces, from 320 px mobile to desktop, with touch and keyboard (NFR-02). Conformance is never claimed from an automated scan; it needs the manual checks in §6 on the built product (Phase 15 and 16).

## 1 Scope and responsibilities

| Surface | Users | Notes |
| --- | --- | --- |
| Storefront | Public, any device, Khmer or English | Full AA target |
| POS | Cashiers on touchscreens with scanners | Full AA target; speed requirements never override keyboard or screen-reader access |
| Admin | Staff on laptops and tablets | Full AA target; dense tables still keyboard and screen-reader operable |

Design owns: contrast, focus appearance, target sizes, reading order, labels and copy, motion. Build owns: semantics, ARIA, focus management, live regions. QA owns: automated scans per route and the manual checklist.

## 2 Requirements by WCAG principle

### 2.1 Perceivable

| Criterion | Requirement in SMCS |
| --- | --- |
| 1.1.1 Non-text content | Product images: alt text per [asset-register.md §5.4](asset-register.md#54-alt-text-conventions). KHQR image: alt "Payment QR code for {amount} to {merchant}", with amount, merchant and expiry also shown as text. Decorative images `alt=""`. |
| 1.3.1 Info and relationships | Landmarks (`header`, `nav`, `main`, `footer`); one `h1` per page; tables with `th scope` and captions; form fields with `label`; required fields marked in text and `aria-required`. |
| 1.3.4 Orientation | All screens work in portrait and landscape, including POS on tablets. |
| 1.3.5 Input purpose | `autocomplete` on name, email, tel, address fields. |
| 1.4.1 Use of color | Stock, order, payment and validation states always have text (and an icon). |
| 1.4.3 / 1.4.11 Contrast | Text ≥ 4.5:1 (large ≥ 3:1); control boundaries and focus ≥ 3:1. Verified for all semantic token pairs in [contrast.md](tokens/contrast.md); new pairs are added to `tokens.json` and checked by `build_tokens.py --check`. |
| 1.4.4 / 1.4.10 Resize and reflow | Works at 200% zoom and at 320 CSS px without horizontal scrolling (data tables scroll inside their container only). |
| 1.4.12 Text spacing | No clipping when users increase line height to 1.5, letter spacing to 0.12 em, word spacing to 0.16 em — important for Khmer, which already uses tall line heights. |
| 1.4.13 Content on hover or focus | Tooltips dismissable with Esc, hoverable, persistent until dismissed. |

### 2.2 Operable

| Criterion | Requirement in SMCS |
| --- | --- |
| 2.1.1 / 2.1.2 Keyboard, no trap | Every action works with the keyboard; dialogs and sheets trap focus only while open and release it on close. POS shortcuts (`/`, `F2`, `F4`, `Esc`) are additions, never the only way. |
| 2.2.1 Timing adjustable | The KHQR hold is a real business limit (D-21): the time limit is stated before payment starts, a 2-minute warning is announced, and after expiry the customer can start a new attempt if stock remains. Sessions warn before timeout on forms with unsaved input. |
| 2.2.2 Pause, stop, hide | No autoplaying carousels; skeleton shimmer stops under reduced motion. |
| 2.3.1 / 2.3.3 Flashes, animation from interactions | Nothing flashes; reduced motion removes non-essential motion ([motion-spec.md §6](motion-spec.md#6-reduced-motion)). |
| 2.4.1 Bypass blocks | "Skip to content" link first in the tab order on every surface. |
| 2.4.3 / 2.4.7 Focus order and visible focus | Focus follows visual order; 2 px `focus` ring with 2 px offset on every focusable element, both themes (≥ 3:1). |
| 2.4.11 Focus not obscured (min) | Sticky headers and bottom bars never cover the focused element: `scroll-padding-top/bottom` equal to the sticky heights. |
| 2.5.7 Dragging movements | No drag-only interactions: gallery, comparison, sheets and quantity have buttons. |
| 2.5.8 Target size (min) | ≥ 24 × 24 CSS px everywhere; design targets 44 × 44 (storefront) and 56 × 56 (POS sell actions). |

### 2.3 Understandable

| Criterion | Requirement in SMCS |
| --- | --- |
| 3.1.1 / 3.1.2 Language | `<html lang="en">` or `lang="km"`; mixed-language fragments carry their own `lang`. |
| 3.2.2 On input | Changing a filter or variant never navigates away; checkout only advances on an explicit button. |
| 3.2.6 Consistent help | Support link in the same place on every storefront page (header menu and footer); "Help" on checkout and payment. |
| 3.3.1 / 3.3.3 Error identification and suggestion | Errors say which field and how to fix it; server errors are mapped to fields; an error summary links to each field. |
| 3.3.4 Error prevention (legal, financial) | Review step before placing an order; confirmation for refunds, cancellations, payments recorded manually, and other financial actions (AT-BR27-3). |
| 3.3.7 Redundant entry | Saved addresses reused; contact details pre-filled from the profile. |
| 3.3.8 Accessible authentication (min) | No cognitive tests or CAPTCHAs; paste and password managers allowed; email-based recovery (D-09). |

### 2.4 Robust

- Use native elements first (`button`, `a`, `input`, `select`, `table`, `dialog` via Radix). ARIA only where native semantics do not exist.
- Name, role and value exposed for custom controls: variant picker = radio group, quantity = spin button group, tabs = tablist.
- Status messages (4.1.3) use live regions: polite for cart updates, results counts, payment progress; assertive for POS scan errors and payment failures only.

## 3 Component patterns

| Component | Pattern |
| --- | --- |
| Dialog and sheet | `role="dialog"`, `aria-modal="true"`, labelled by its title; focus to the first field or the title on open; Esc closes unless a request is in flight; focus returns to the trigger |
| Filter sheet | Same as dialog; live result count "24 phones" announced politely; "Show 24 results" closes and moves focus to the results heading |
| Variant picker | Radio group per attribute; unavailable options keep focus and say "Out of stock" in their name, with `aria-disabled` rather than removed |
| Product card | One focusable link (the product name) covering the card via a pseudo-element; wishlist and compare are separate buttons with names that include the product |
| Data table | Caption, `th scope`, `aria-sort` on sortable headers; row actions in a labelled menu button; on mobile, cards with headings and definition lists |
| Toast | Polite live region container present on load; messages are not the only place an error appears |
| Scanner input (POS, receiving) | A labelled text input ("Scan or type SKU, barcode or IMEI"); scan results announced; errors assertive |
| KHQR panel | QR image with alt; amount, merchant, expiry as text; status in a polite live region; expiry warning once at 2 minutes |
| Skeleton | `aria-hidden="true"`; container `aria-busy="true"` |
| Skip link | First focusable element; visible on focus |

## 4 Khmer and screen readers

- Screen-reader support for Khmer text-to-speech varies by platform (for example, a Khmer voice may need to be installed). The interface still needs correct `lang` attributes so that a reader that supports Khmer switches voice, and English labels stay readable in English.
- Accessible names (aria-labels) are translated with the rest of the UI; they are not left in English on Khmer screens.
- Test with at least one Khmer-capable configuration in Phase 15 and record which voices were available; do not claim Khmer screen-reader support without that evidence.

## 5 Forced colors and preferences

- In Windows High Contrast / forced colors mode, borders, focus rings and icons remain visible (`forced-color-adjust` only where an image would otherwise disappear; status icons use `currentColor`).
- Theme follows the OS by default; the in-app choice (light, dark, system) is stored per user.
- Motion follows the OS by default; the in-app choice is stored per user.

## 6 Test plan

| Check | Tool / method | When | Scope |
| --- | --- | --- | --- |
| Automated scan | axe-core via Playwright on every route in [screen-map.md](screen-map.md), both themes and languages | Every build (Phase 03 CI onward) | All screens |
| Keyboard walk-through | Manual: tab order, focus visible, no traps, all actions reachable | Each feature phase; full pass in Phase 15 | Core flows: browse → buy (KHQR and pickup), account recovery, POS cash sale, POS pickup, receive stock, process order, refund |
| Screen readers | NVDA + Firefox or Chrome (Windows), VoiceOver + Safari (iOS), TalkBack + Chrome (Android) | Phase 15, Phase 16 UAT | Core flows |
| Zoom and reflow | 200% and 400% zoom; 320 px width | Phase 15 | All storefront routes, POS sell |
| Text spacing | Text-spacing bookmarklet / CSS override | Phase 15 | Khmer and English |
| Reduced motion | OS setting and in-app toggle | Phase 07 onward | Storefront |
| Forced colors | Windows contrast themes | Phase 15 | All surfaces |
| Touch | Real phone and tablet | Phase 15 | Storefront, POS |

Results are recorded per flow with pass/fail and the tester; automated results alone do not close an item.

## 7 Acceptance mapping

| Requirement | Evidence |
| --- | --- |
| AT-NFR02-1 automated scan plus manual keyboard and screen-reader checklist on core flows | §6 results in the Phase 15 report |
| AT-NFR02-2 reduced motion disables non-essential motion | Prototype toggle (this phase); Playwright test with `reducedMotion: 'reduce'` (Phase 07) |
| AT-NFR02-3 asset register lists a license or owner source | [asset-register.md](asset-register.md) |
| AT-NFR01-2 screenshots at 320–1440 px, both themes and languages | Phase 02 prototype screenshots ([screenshots/](screenshots/README.md)); repeated on the built product in Phase 15 |

## 8 Phase 02 prototype review

**Date:** 2026-12-14. **Scope:** the static prototypes in [prototypes/](prototypes/README.md). They are not the product; Phases 07–15 repeat these checks on the built screens.

### 8.1 Automated and scripted checks

Tool: [tools/a11y_audit.py](tools/a11y_audit.py) (Playwright with axe-core in headless Chrome). Full output: [tools/a11y-report.md](tools/a11y-report.md).

| Check | Coverage | Result |
| --- | --- | --- |
| axe-core rules tagged WCAG 2.0/2.1/2.2 A and AA | 47 page states (every prototype state and open dialog) × 2 language/theme combinations (English light, Khmer dark) × 2 widths (390, 1280 px) = 188 scans | PASS, 0 violations |
| Skip link is the first Tab stop and moves focus to `main` | Storefront home | PASS |
| Visible focus indicator on every Tab stop (2.4.7, 2.4.11) | First 30 stops of 11 pages, English light and Khmer dark, 1280 px: 504 stops | PASS |
| Dialogs: keyboard opens, focus moves in, Tab never reaches the page behind, Esc closes, focus returns to the opener | 6 dialogs: filter sheet, POS unit picker, POS cash, admin order drawer, export, confirm | PASS |
| Target size at least 24 × 24 px (2.5.8) | 11 pages at 390 px | PASS |
| Reflow: no horizontal scrolling at 320 px (1.4.10) | 11 pages in English and Khmer | PASS |
| Reduced motion from the OS setting | Hero static, skeleton shimmer off, no fly-to-cart animation | PASS |
| Language of page (3.1.1) | Khmer sets `lang="km"` and a Khmer title | PASS |
| Status messages (4.1.3) | POS scan of a reserved unit is announced | PASS |
| Color contrast of every token pair, both themes | 27 pairs in [tokens/contrast.md](tokens/contrast.md) | PASS |

English dark and Khmer light were not scanned by axe; every color pair they use is covered by the token contrast report.

### 8.2 Issues found and fixed in this phase

| # | Issue | Found by | WCAG | Fix |
| --- | --- | --- | --- | --- |
| 1 | Icon wrappers shrank to 0–4 px in tight rows (cart Remove, price-changed warning) | Visual review at 390 px | 1.1.1 (meaning lost) | Icon wrappers never shrink |
| 2 | Disabled quantity stepper looked active | Visual review | 1.4.11 (state) | Disabled buttons dimmed |
| 3 | Cart showed the focused checkout header instead of the store navigation | Review against screen-map (SF-08 Nav = global) | 3.2.3 | Cart uses the global header and bottom navigation |
| 4 | POS top bar wrapped the sign-out button onto its own row at 1024 px | Visual review | — | Bar stays on one row from 768 px |
| 5 | POS cash pad key "C" had no meaningful name | Visual review | 2.4.6, 4.1.2 | Named "Clear amount" in both languages |
| 6 | Admin orders table scrolled sideways at 1440 px | Visual review | 1.4.10 | Every row uses "View"; cancel stays in the order drawer; sidebar scrolls on its own |
| 7 | Bottom navigation Cart link: label "Cart, 2 items" did not match the visible "Cart 2" (32 page states) | axe `label-content-name-mismatch` | 2.5.3 | Name now comes from the visible text plus a screen-reader-only ", 2 items" |
| 8 | Cart page scrolled sideways at 320 px | Reflow check | 1.4.10 | Below 480 px, price and Remove sit under the item details |
| 9 | Text links 17–20 px tall: footer, breadcrumbs, back links, cart item names, sign-in links, development-only payment toggle | Target-size check | 2.5.8 | These links and summaries are at least 24 px tall |

### 8.3 Corrections to the checks themselves

- **Dialogs.** The first version failed every dialog because, after the last control, focus left the document. A manual trace in the POS cash dialog showed focus goes to the browser's own toolbar and then wraps back to the dialog's first control; it never reaches the page behind, which a modal `<dialog>` makes inert. This is the expected native behavior. The check now fails only if focus lands on a page element outside the dialog.
- **Product cards.** Card titles use a stretched link whose `::after` covers the whole card. The check now measures the box the link covers, not the text.
- **Reduced motion.** A script error (an evaluated expression returned a function) crashed the check; fixed.

### 8.4 Not covered yet

Screen-reader passes (NVDA, VoiceOver, TalkBack), 200 % and 400 % zoom, text spacing, Windows contrast themes and real touch devices are not done; they are scheduled in §6 for Phases 07–15. Khmer strings have not had native review, so Khmer screen-reader wording is unverified. Automated results alone do not close any §7 acceptance item.
