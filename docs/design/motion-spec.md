# SMCS motion specification

**Phase:** 02 — Brand, UX research, wireframes and motion
**Status:** Proposed. Tokens live in [tokens.json](tokens/tokens.json) (`motion`) and are generated into [tokens.css](prototypes/assets/tokens.css). The prototypes demonstrate fly-to-cart, skeletons, sheets, dialogs, success feedback and the reduced-motion switch ([prototypes](prototypes/index.html)).
**Requirements:** NFR-02 (purposeful motion, reduced motion, no mandatory motion in checkout, lazy 3D with static fallback), NFR-03 (LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1).

## 1 Principles

1. **Motion explains a change**; it is never the content. If removing an animation loses no information, it is optional and disappears under reduced motion.
2. **Input is never blocked.** No animation delays a click, a keypress or a scan. Buttons are usable again as soon as the request allows, regardless of animations in progress.
3. **Only `transform` and `opacity` animate.** No animated layout properties (width, height, top, margin), so animation cannot cause layout shift or long tasks.
4. **Interruptible.** A new navigation or action cancels running animations; exits are faster than entrances.
5. **Quiet where people work.** Storefront browsing can be cinematic; checkout, POS and admin use state feedback only.

## 2 Tokens

| Token | Value | Use |
| --- | --- | --- |
| `dur-instant` | 0 ms | State swaps under reduced motion |
| `dur-fast` | 120 ms | Hover, press, focus, small fades, POS/admin feedback (maximum for POS/admin) |
| `dur-base` | 200 ms | Dialogs, menus, tab changes, gallery crossfade |
| `dur-moderate` | 280 ms | Bottom sheets, drawers, shared element transitions |
| `dur-slow` | 400 ms | Section reveals on scroll, fly-to-cart travel (480 ms total with bump) |
| `dur-cinematic` | 700 ms | Home hero reveal only, once per session |
| `ease-standard` | cubic-bezier(0.2, 0, 0, 1) | Most transitions |
| `ease-enter` | cubic-bezier(0, 0, 0, 1) | Elements entering (decelerate) |
| `ease-exit` | cubic-bezier(0.3, 0, 1, 1) | Elements leaving (accelerate); exit duration ≈ 0.7 × enter |
| `dist-sm / md / lg` | 8 / 16 / 24 px | Translate distance for reveals |
| `stagger` | 40 ms | Between list items, at most 6 items staggered (240 ms) |
| spring | stiffness 380, damping 32, mass 1 | Motion library springs (cart badge bump, sheet drag release) |

Under reduced motion all durations above `instant` become 0 and distances become 0 px; the generated CSS does this for `prefers-reduced-motion: reduce` and for the in-app setting `data-motion="reduce"`.

## 3 Patterns

### 3.1 Hero reveal (SF-01)

- **The headline and the hero image (the likely LCP elements) are never hidden.** They paint at full opacity on the first frame; only a transform runs (headline translateY 16→0 px; image scale 1.04→1), so the animation cannot delay LCP.
- Eyebrow, supporting text, CTAs and the trust strip fade in (opacity 0→1, translateY 24→0 px), `dur-cinematic`, `ease-enter`, staggered 80 ms.
- Runs once per session (`sessionStorage`); later visits show the final state immediately.
- Reduced motion: final state, no transform.

### 3.2 Subtle parallax (SF-01, SF-05 hero media only)

- Background device image moves at most 24 px relative to scroll across the section height; transform only, driven by CSS scroll-driven animations where supported, otherwise a passive scroll listener with `requestAnimationFrame`.
- Off below 768 px, off under reduced motion, never applied to text.

### 3.3 Section reveals on scroll (storefront)

- Cards and section headers fade in with translateY 16 px, `dur-slow`, when 15% visible (IntersectionObserver), once. Content is in the DOM and readable without JavaScript; the reveal only starts from a hidden state after the script confirms motion is allowed.

### 3.4 Product image transitions (SF-05)

- Gallery: crossfade `dur-base` between images; thumbnails are buttons; swipe is an extra, never the only way (WCAG 2.5.7).
- Card → detail: shared element transition using the View Transitions API where supported (`dur-moderate`); otherwise a plain page change. Never delays navigation.
- Variant change: price, SKU and availability update in place with a 120 ms fade; numbers use tabular figures and reserved width so nothing shifts (CLS).
- Optional 360° rotation (§4) only from a user action.

### 3.5 Fly-to-cart (SF-05, SF-02 quick add)

1. On success of `setCartItem` (not on click), a clone of the product thumbnail is placed in a fixed overlay with `pointer-events: none`.
2. It travels to the cart icon along a curved path (`dur-slow`, `ease-standard`), scaling to 0.2 and fading out in the last 30%.
3. The cart badge bumps (scale 1→1.15→1, spring) and its count updates.
4. A polite live region announces "Added to cart: {name}". The Add button is ready again immediately.
- Reduced motion: no flight and no bump; the count updates and the live region announces. Failure (e.g. `OUT_OF_STOCK`) shows an inline message; no animation runs.
- If the cart icon is not visible (scrolled away on mobile), the clone flies to the bottom-bar cart tab; if neither is visible, no flight.

### 3.6 Skeletons and loading

- Skeletons appear only if loading takes longer than 200 ms and then stay at least 300 ms to avoid flicker.
- Shimmer: a highlight gradient moves across in 1.2 s, linear, infinite; under reduced motion the skeleton is static.
- Skeletons match the final layout dimensions (CLS), are `aria-hidden`, and the container has `aria-busy="true"` until content arrives.

### 3.7 Overlays

| Element | Enter | Exit |
| --- | --- | --- |
| Dialog | opacity 0→1, scale 0.98→1, `dur-base`, `ease-enter` | opacity, `dur-fast`, `ease-exit` |
| Bottom sheet (filters, mobile menus) | translateY 100%→0, `dur-moderate`, `ease-enter`; scrim fades `dur-base` | translateY to 100%, 200 ms |
| Side drawer (admin detail) | translateX 24 px→0 + opacity, `dur-base` | `dur-fast` |
| Menu / popover | opacity + translateY 4 px, `dur-fast` | `dur-fast` |
| Toast | slide up 8 px + fade, `dur-base`; auto-dismiss ≥ 6 s, paused on hover and focus | fade `dur-fast` |

Focus moves into the overlay when it opens (not after the animation ends).

### 3.8 Success feedback

- Order placed, payment verified, return submitted: a check icon draws its stroke over 320 ms next to a heading that is already readable; the heading receives focus. No confetti, no sound.
- POS sale complete: the receipt panel appears immediately with a 120 ms background tint in `success-soft`; an optional short beep is off by default (owner setting later).
- Scan success in POS and receiving: the new row highlights in `primary-soft` and fades to normal over 600 ms; errors do not animate — they appear at once in `danger` with an assertive announcement.

### 3.9 Checkout and payment

- No decorative motion on SF-13 and SF-14. Step changes are instant; the review recalculation shows a skeleton only for the totals block.
- The KHQR expiry shows remaining minutes in text, updated every second only on screen (not announced every second); no pulsing, flashing or color countdowns. At 2 minutes a single polite announcement; at expiry the state changes (NFR-02, no deceptive countdowns).
- "Checking with the bank" uses a small indeterminate progress bar (transform-only), static under reduced motion.

## 4 3D and advanced visuals

- No 3D in V1 by default: there are no licensed 3D models (asset register A-13), and the master context limits Three.js/GSAP to measured benefit.
- If owner-supplied models arrive later: a "View in 3D" button on SF-05 loads the viewer chunk on click (dynamic import, ≤ 150 KB gz budget excluding the model), shows the static hero image until ready, honors reduced motion (no auto-rotate), and is never loaded on POS or admin. A decision and a measurement (Lighthouse before/after on SF-05) are required before enabling.
- 360° image-sequence rotation (cheaper than 3D) follows the same rules: user-initiated, drag plus buttons, static first frame.

## 5 Surface policies

| Surface | Allowed | Not allowed |
| --- | --- | --- |
| Storefront | Hero reveal, parallax (≥ 768 px), section reveals, gallery transitions, fly-to-cart, skeleton shimmer, overlays | Autoplaying carousels without pause, scroll hijacking, motion in checkout and payment |
| POS | Focus, press, overlay enter/exit ≤ 120 ms, scan-row highlight | Hero, parallax, fly-to-cart, shimmer longer than needed, any animation between scan and result |
| Admin | Overlay and drawer transitions ≤ 200 ms, table row highlight, skeleton | Decorative motion, animated charts on load (charts render final state) |

Carousels (home banners) do not autoplay; if the owner later wants autoplay, it needs visible pause and stops on hover, focus and reduced motion (WCAG 2.2.2).

## 6 Reduced motion

- Respect `prefers-reduced-motion: reduce` by default; an in-app setting (Account → Preferences, and the footer toggle for guests) can force reduced or full motion, stored with the user's preferences.
- Under reduced motion: no translation, scale, parallax, flight or shimmer; opacity changes are instant; essential state changes (dialog open, toast) still happen without animation.
- Nothing flashes more than three times per second anywhere (WCAG 2.3.1).

## 7 Performance budget

| Budget | Value |
| --- | --- |
| Animated properties | `transform`, `opacity` only (filter blur only on static backgrounds, never animated) |
| Motion library | Loaded on storefront routes only, using the lazy feature bundle; ≤ 20 KB gz of motion code on initial routes |
| Main-thread work per frame | Animations must not create long tasks (> 50 ms); none start inside input handlers that do other heavy work |
| `will-change` | Set just before an animation and removed after; never globally |
| Concurrent cinematic animations | One (hero) |
| Off-screen | Animations pause when off-screen or when the tab is hidden |
| Test profile | Lighthouse mobile emulation (D-41) plus a mid-range Android device or 4× CPU throttle; record INP during fly-to-cart and filter sheet |

## 8 Implementation map (Phase 03 onward)

| Need | Tool |
| --- | --- |
| Hover, press, focus, simple fades | CSS transitions with the generated custom properties |
| Dialogs, sheets, menus | Radix (shadcn/ui) primitives with CSS enter/exit keyed to `data-state` |
| Fly-to-cart, shared layout, springs | Motion (motion.dev) — storefront only |
| Card → detail transition | View Transitions API, progressive enhancement |
| Scroll reveals, parallax | IntersectionObserver; CSS scroll-driven animations with fallback |
