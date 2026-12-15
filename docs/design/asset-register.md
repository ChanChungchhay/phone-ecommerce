# SMCS asset register and art direction

**Phase:** 02 — Brand, UX research, wireframes and motion
**Status:** Proposed. Every production asset needs a row here with a license or owner source before release (NFR-02, AT-NFR02-3; D-03). Nothing in this register has owner sign-off yet.

## 1 Rules

1. No asset enters the product without a row in §3: source, license, proof, attribution and restrictions.
2. Development may use **labeled placeholders** only: original drawings or generated shapes that say "Placeholder" on the image or in its alt text. No web-scraped photos, no manufacturer press images, no stock images without a license file.
3. Phone-maker names may appear as text to describe products (nominative use). Their **logos, product renders and marketing photos** are not used unless the owner provides them with written permission or a reseller agreement that allows it.
4. **Used devices are photographed individually**, showing real condition. Photos never show the IMEI, serial, SIM tray label, a customer's data, or a person's face.
5. Fonts are self-hosted in production (privacy: no third-party font CDN request with the customer's IP). The prototypes load them from Google Fonts for convenience only.
6. When an asset's license ends or its source is withdrawn, its row moves to "Retired" and the asset is removed in the next release.

## 2 Status values

`Proposed` (listed, not checked) · `Verified` (license read and recorded) · `Owner-approved` (owner signed off) · `Placeholder` (development only, blocked from production) · `Retired`.

## 3 Register

| ID | Asset | Where used | Source | License / permission | Proof to keep | Attribution | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A-01 | Inter (variable) | Body and UI, Latin, in the Phase 02 prototypes. The store app uses Poppins instead (A-19) | https://github.com/rsms/inter | SIL Open Font License 1.1 | Copy of OFL text in `packages/ui/fonts/LICENSE-Inter.txt` | Not required in UI; keep license file | Proposed |
| A-02 | Plus Jakarta Sans | Display, Latin, in the Phase 02 prototypes. The store app uses Poppins instead (A-19) | https://github.com/tokotype/PlusJakartaSans | SIL Open Font License 1.1 | `LICENSE-PlusJakartaSans.txt` | Keep license file | Proposed |
| A-03 | Kantumruy Pro | All Khmer text. The store app self-hosts the variable font (weights 100–700) from the npm package `@fontsource-variable/kantumruy-pro` 5.3.1 | https://fonts.google.com/specimen/Kantumruy+Pro | SIL Open Font License 1.1 | `LICENSE-KantumruyPro.txt`; the package ships its OFL text in `frontend/node_modules/@fontsource-variable/kantumruy-pro/LICENSE` | Keep license file | Verified (store app) |
| A-04 | Lucide icons | UI icons (build) | https://lucide.dev | ISC License | License text in the package | Keep license text | Proposed |
| A-05 | Prototype icons | Phase 02 prototypes | Drawn in this phase (inline SVG) | Original work for this project | This repository | — | Placeholder |
| A-06 | Logo concept "Signal slab" | [mark.svg](brand/mark.svg), [logo-concept.svg](brand/logo-concept.svg) | Drawn in this phase | Original work; needs owner approval and a trademark search before use (D-01) | This repository | — | Placeholder |
| A-07 | Device placeholder illustrations | Prototype product cards, hero, gallery | CSS/SVG shapes drawn in this phase, labeled "Placeholder" | Original work | This repository | — | Placeholder |
| A-08 | Product photos (new devices) | Catalog, home hero | **Not supplied** | Owner-supplied photos, or licensed photos with a license covering web and print use | License or owner statement per image set | As license requires | Blocked (D-03) |
| A-09 | Used-device photos | UNIT listings (D-31) | **Not supplied** | Store's own photos of each unit | Upload record (`setUnitMedia`) with uploader and date | — | Blocked (D-03) |
| A-10 | Phone-maker logos | Brand pages, brand chips | **Not used** | Written permission or reseller terms | Permission letter | As required | Not used |
| A-11 | KHQR / payment marks | Payment method selector, QR panel | Provider brand guidelines (after D-35) | Per provider terms | Provider guideline version | As required | Not used (text labels) |
| A-12 | Banner images | Home banners (`createBanner`) | Owner | Owner-supplied or licensed | Per banner | As required | Blocked (D-03) |
| A-13 | 3D device models | Optional product rotation | **Not supplied** | Licensed model with web-display rights | License file | As required | Not used (feature off) |
| A-14 | Empty-state illustrations | Empty and error states | To be drawn in Phase 07, original | Original work | Repository | — | Proposed |
| A-15 | Map / store location | Support and pickup pages | Link to the owner's map listing | Link only, no embedded map tiles in V1 | — | — | Proposed |
| A-16 | Policy and support text | `/policies/*`, `/support` | Owner / legal (D-04) | Owner-written | Approval date in content page (`is_policy_approved`) | — | Draft content only |
| A-17 | Demo photos: `hero`, `iphone`, `samsung`, `pixel`, `honor`, `charger` (`frontend/public/images/*.webp`), plus smaller copies made from them in Phase 07: `hero-768`, `hero-1280` and `*-480` (§6) | Home hero, category cards, fallback image for products without an uploaded photo | Unsplash, one page per photo (§6) | [Unsplash License](https://unsplash.com/license): free use, commercial included, no permission or attribution required. It covers the photographs, not the brands or logos shown in them | Source URLs, photographers and download date in §6. Save a copy of the license page with this row before release | Not required; credited in §6 | Verified for demo use. Maker logos are visible (Apple, Samsung, Google, Honor, Anker), which rule 3 does not allow without permission. The owner chose these photos on 2026-12-14 knowing this; confirm or replace before release (D-03) |
| A-18 | Demo image `earbuds.webp`, and its 480 px copy `earbuds-480.webp` (Phase 07) | Category card, fallback for audio products | Built-in image generator (see README) | Generated for this project | Repository | — | Placeholder |
| A-19 | Poppins (400, 600, 700, 800; Latin and Latin Extended) | All Latin text in the store app, POS and admin; Khmer text falls through to Kantumruy Pro (A-03). Owner's choice, 2026-12-14 | https://fonts.google.com/specimen/Poppins, self-hosted from the npm package `@fontsource/poppins` 5.3.1 (rule 5) | SIL Open Font License 1.1 | `frontend/node_modules/@fontsource/poppins/LICENSE`; copy it next to the font files if they are ever vendored | Not required in UI; keep license file | Verified (store app) |
| A-20 | Image placeholder `placeholder.svg` (`frontend/public/images/`) | Shown when a product photo fails to load or a product has none | Drawn in Phase 07 (a grey phone outline on a dark square) | Original work for this project | Repository | — | Placeholder. Its accessible name is "Placeholder: image unavailable" (rule 2) |

## 4 Licensing checklist (per production asset)

- [ ] Source URL or owner statement recorded
- [ ] License name and version recorded; license text stored with the asset
- [ ] Use covered: web, mobile web, receipts/print (if used), social sharing (if used)
- [ ] Attribution requirement met where shown
- [ ] No people's faces, customer data, IMEI or serial numbers visible
- [ ] Alt text written in English and Khmer
- [ ] Optimized derivatives generated (AVIF/WebP + JPEG fallback) and original kept
- [ ] Owner sign-off recorded (name, date)

## 5 Image and art direction

### 5.1 Product photography (new devices)

| Item | Direction |
| --- | --- |
| Backdrop | Seamless neutral: Slate 100 #F1F5F9 for light theme crops, Graphite #18181B for dark hero use; no props, no brand-like reflections |
| Shots per color | Front, back, 3/4 front, side profile; optional in-hand (hand only, no face) |
| Crop | Gallery 1:1; product card 4:5; hero 16:9 desktop / 4:5 mobile with the device in the safe area |
| Lighting | Soft key light from upper left, subtle rim light to separate dark devices from dark backgrounds |
| Color accuracy | White balance against a gray card; device color names match the variant `color_name` |
| Retouching | Dust and reflections only; never change the device color or hide features |

### 5.2 Used-device photography

Each unit gets its own set: front (screen off and on), back, all four edges, any defect close-up. Grade (A–D) and battery health in the listing must match what the photos show. Battery health is shown as "Unknown" when not measured — never estimated (BR-07, state-machines unit inspection).

### 5.3 Delivery formats and budgets

| Use | Sizes (`srcset` widths) | Format | Budget |
| --- | --- | --- | --- |
| Product card | 320, 480, 640 | AVIF, WebP, JPEG | ≤ 40 KB at 480 w |
| Gallery | 640, 960, 1280, 1600 | AVIF, WebP, JPEG | ≤ 120 KB at 960 w |
| Home hero (LCP) | 640, 960, 1280, 1920 | AVIF, WebP, JPEG | ≤ 160 KB at 1280 w; `fetchpriority="high"`, not lazy |
| Banner | 640, 1280, 1920 | AVIF, WebP, JPEG | ≤ 140 KB at 1280 w |

All images have explicit `width`/`height` (CLS), `loading="lazy"` except the LCP image, and `decoding="async"`. Uploads are re-encoded and stripped of metadata by the server (`uploadMedia`).

### 5.4 Alt text conventions

- Product: "{Brand} {Model}, {color}, {view}" — e.g. "Demo Phone X in midnight black, back view".
- Used unit: add the grade and the defect if the photo shows one.
- Placeholder: "Placeholder image — no product photo yet".
- Decorative shapes and gradients: empty `alt=""`.

## 6 Demo photo sources (A-17)

Downloaded on 2026-12-14 from the Unsplash image service (images.unsplash.com) as WebP. Each source page was marked "Free" under the Unsplash License at download time, not Unsplash+. The originals were backed up to `.runtime/images-backup-generated-20261214/`.

| File | Shows | Photographer | Source page | Delivered size |
| --- | --- | --- | --- | --- |
| `hero.webp` | Galaxy S25 Ultra, screen and back, dark background | Amanz | https://unsplash.com/photos/fYru5LNyJiM | 1800 × 1012, 138 KB |
| `iphone.webp` | iPhone 17 Pro in orange, screen and back, studio render | Igor Omilaev | https://unsplash.com/photos/3EYu6B86yWk | 1230 × 1000, 87 KB |
| `samsung.webp` | Galaxy S25 Ultra, screen and back, dark background | Amanz | https://unsplash.com/photos/mzNVfDZMUPA | 1000 × 1000, 76 KB |
| `pixel.webp` | Pixel 9 Pro, back only | Samuel Angor | https://unsplash.com/photos/IHkYPDanoUg | 1000 × 1000, 118 KB |
| `honor.webp` | Honor Magic 8 Pro in a hand, back only | George Lyamin | https://unsplash.com/photos/BG5C0cAzm1s | 1000 × 1000, 77 KB |
| `charger.webp` | Anker two-port USB charger on yellow | Mika Baumeister | https://unsplash.com/photos/cQTlLkl2Fnw | 1000 × 1000, 26 KB |

Open points before release:

- These are generic fallback images. A listing with no uploaded photo shows the brand's photo even when the model differs, for example the iPhone 16 Pro listing shows the iPhone 17 Pro photo. Upload a photo of each real SKU (A-08).
- Phase 07 made smaller copies with the same crop for `srcset` (resized and re-encoded as WebP, nothing else changed), so cards and the hero now fit the §5.3 budgets. On a data-saver or 2G connection the shop asks only for the smallest copy.

  | Copy | Size | Weight |
  | --- | --- | --- |
  | `hero-768.webp` / `hero-1280.webp` | 768 × 432 / 1280 × 720 | 14 KB / 27 KB |
  | `iphone-480.webp` | 480 × 390 | 9 KB |
  | `samsung-480.webp`, `pixel-480.webp`, `honor-480.webp` | 480 × 480 | 14 KB, 18 KB, 12 KB |
  | `charger-480.webp`, `earbuds-480.webp` (A-18) | 480 × 480 | 5 KB, 6 KB |

  Generate the same widths for the real product photos when they are added (A-08).
