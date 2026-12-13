# SMCS Phase 02 static prototypes

Isolated, static HTML/CSS/JS prototypes for design review. They call no API, use only synthetic data (fictional brands Aster, Lumen, Kiri, Orbit, Nimbus, Vela, Tonle; illustrative prices; made-up people) and store nothing except display preferences in `localStorage`. Every page shows a "Prototype — simulated content" banner. The brand is a concept pending owner approval (D-01) and the Khmer text is a draft translation pending native review.

These files are design artifacts, not the product. Phase 03 rebuilds the screens in React with the same tokens ([tokens.json](../tokens/tokens.json)).

## Open them

The screen inventory reads `../screen-map.md` with `fetch`, so serve `docs/design` over HTTP rather than opening files directly:

```powershell
.venv\Scripts\python.exe -m http.server 8766 --bind 127.0.0.1 --directory docs/design
```

Then open <http://127.0.0.1:8766/prototypes/index.html>. In the Claude desktop app the same server is the `design-prototypes` entry in `.claude/launch.json`.

## Pages

| Page | Screens | States (`?state=`) | Dialogs (`?dialog=`) |
| --- | --- | --- | --- |
| [storefront-home.html](storefront-home.html) | SF-01 | default, loading, error, offline | — |
| [storefront-shop.html](storefront-shop.html) | SF-02 | default, loading, filtered-empty, error, offline | filter-sheet |
| [storefront-product.html](storefront-product.html) | SF-05 | default, out-of-stock, used-unit, loading, error | — |
| [storefront-checkout.html](storefront-checkout.html) | SF-08, SF-13 | default, cart, price-changed, out-of-stock, submitting, empty-cart, error | — |
| [storefront-payment.html](storefront-payment.html) | SF-14, SF-15 | pending, verifying, paid, expired, failed, review, offline | — |
| [pos-sell.html](pos-sell.html) | POS-02, 03, 04, 07, 11 | default, empty, receipt, offline | unit-dialog, cash-dialog, discount-dialog |
| [admin-orders.html](admin-orders.html) | AD-01, AD-19, AD-20 | default, loading, empty, error | order-drawer, cancel-dialog, export-dialog, nav-drawer |
| [states.html](states.html) | SF-09, SF-19, SF-26, SF-27, ST-03 and shared patterns | — | confirm-dialog |
| [screens.html](screens.html) | All 82 screens from [screen-map.md](../screen-map.md) | `?id=SF-13` selects a screen | — |

Screens without their own page open in `screens.html?id=…`, which shows the route, access, data and action operations, states, component hierarchy, exits and the screens that lead there. No link in the prototypes is a dead end.

## URL parameters

| Parameter | Values | Effect |
| --- | --- | --- |
| `lang` | `en`, `km` | Language (sets `<html lang>`, fonts and Khmer line heights) |
| `theme` | `light`, `dark`, `system` | Color theme |
| `motion` | `full`, `reduce`, `system` | Motion preference; `system` follows `prefers-reduced-motion` |
| `state` | see table | Shows a designed state |
| `dialog` | see table | Opens a dialog on load |
| `controls` | `0` | Hides the floating "Prototype controls" button (used for screenshots) |
| `demo` | POS: `0011`, `0118`, `9999`, `cash`, `short` | Prefills the unit-scan or cash dialog |
| `focus` | `1` (states.html) | Focuses a button to show the focus ring |

The same settings are available from the "Prototype controls" button on every page. POS scan demo: `0011` is a sellable unit, `0118` is reserved for order SO-2026-000118, any other number is unknown.

## Files

| File | Purpose |
| --- | --- |
| `assets/tokens.css` | Generated from `../tokens/tokens.json` by `../tokens/build_tokens.py`; do not edit |
| `assets/proto.css` | Prototype styles built on the tokens |
| `assets/proto.js` | Runtime: includes (header, nav, footer), icons, synthetic catalog, states, dialogs, i18n, motion |
| `assets/i18n.js` | English strings and draft Khmer translations |

Checks: [check_phase02.py](../../phase-status/checks/check_phase02.py) (links, states, dialogs, strings, motion), [a11y_audit.py](../tools/a11y_audit.py) (axe and keyboard), [capture.py](../tools/capture.py) (screenshots).
