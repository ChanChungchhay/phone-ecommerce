"""Capture review screenshots of the Phase 02 static prototypes.

Usage (from the repository root):
    .runtime/tools-venv/Scripts/python -I docs/design/tools/capture.py [--channel chrome|msedge|chromium]

Serves docs/design on a free localhost port, opens each prototype in a headless browser and writes JPEGs plus
docs/design/screenshots/README.md (the index that check_phase02.py D18 verifies). Read-only for everything else.
Requires: playwright (Python). Uses an installed Edge or Chrome via --channel so no browser download is needed.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DESIGN = Path(__file__).resolve().parents[1]
OUT = DESIGN / "screenshots"

WIDTHS = {320: 568, 390: 844, 768: 1024, 1024: 768, 1440: 900}
PAGES = [  # (slug, path and query, description)
    ("home", "storefront-home.html", "SF-01 Home"),
    ("shop", "storefront-shop.html", "SF-02 Shop"),
    ("product", "storefront-product.html", "SF-05 Product detail"),
    ("cart", "storefront-checkout.html?state=cart", "SF-08 Cart"),
    ("checkout", "storefront-checkout.html", "SF-13 Checkout"),
    ("payment", "storefront-payment.html", "SF-14 KHQR payment"),
    ("pos", "pos-sell.html", "POS-02 Sell"),
    ("admin", "admin-orders.html", "AD-01 Dashboard and AD-19 orders"),
]
COMBOS = [("en", "light"), ("km", "dark")]
# State, dialog and interaction shots: (file stem, url, width, description, action)
EXTRA = [
    ("state-shop-filter-sheet-en-light-390", "storefront-shop.html?dialog=filter-sheet", 390, "Mobile filter sheet (C14)", None),
    ("state-shop-filtered-empty-en-light-390", "storefront-shop.html?state=filtered-empty", 390, "Shop: no results for filters", None),
    ("state-shop-loading-en-light-390", "storefront-shop.html?state=loading", 390, "Shop: skeleton loading", None),
    ("state-shop-error-km-dark-390", "storefront-shop.html?state=error&lang=km&theme=dark", 390, "Shop: error (Khmer, dark)", None),
    ("state-shop-offline-en-light-390", "storefront-shop.html?state=offline", 390, "Shop: offline", None),
    ("state-home-loading-en-light-1440", "storefront-home.html?state=loading", 1440, "Home: loading", None),
    ("state-home-error-en-light-390", "storefront-home.html?state=error", 390, "Home: error", None),
    ("state-product-out-of-stock-en-light-390", "storefront-product.html?state=out-of-stock", 390, "Product: selected option out of stock", None),
    ("state-product-used-unit-km-dark-390", "storefront-product.html?state=used-unit&lang=km&theme=dark", 390, "Product: used unit with grade and battery (Khmer, dark)", None),
    ("state-product-used-unit-km-light-320", "storefront-product.html?state=used-unit&lang=km", 320, "Product: Khmer at 320 px", None),
    ("state-product-loading-en-light-1024", "storefront-product.html?state=loading", 1024, "Product: loading", None),
    ("state-product-error-en-light-390", "storefront-product.html?state=error", 390, "Product: not found or failed", None),
    ("state-cart-price-changed-en-light-390", "storefront-checkout.html?state=price-changed", 390, "Cart: price changed since added", None),
    ("state-cart-empty-en-light-390", "storefront-checkout.html?state=empty-cart", 390, "Cart: empty", None),
    ("state-checkout-out-of-stock-en-light-390", "storefront-checkout.html?state=out-of-stock", 390, "Checkout: item sold out during checkout", None),
    ("state-checkout-submitting-en-light-390", "storefront-checkout.html?state=submitting", 390, "Checkout: placing order (sticky action busy)", None),
    ("state-checkout-error-km-dark-390", "storefront-checkout.html?state=error&lang=km&theme=dark", 390, "Checkout: totals failed (Khmer, dark)", None),
    ("state-payment-verifying-en-light-390", "storefront-payment.html?state=verifying", 390, "Payment: verifying with provider", None),
    ("state-payment-paid-en-light-390", "storefront-payment.html?state=paid", 390, "Payment: paid, order timeline (SF-15)", None),
    ("state-payment-expired-en-light-390", "storefront-payment.html?state=expired", 390, "Payment: QR expired", None),
    ("state-payment-failed-km-dark-390", "storefront-payment.html?state=failed&lang=km&theme=dark", 390, "Payment: failed (Khmer, dark)", None),
    ("state-payment-review-en-light-390", "storefront-payment.html?state=review", 390, "Payment: under manual review", None),
    ("state-payment-offline-en-light-390", "storefront-payment.html?state=offline", 390, "Payment: offline", None),
    ("state-pos-unit-reserved-en-light-1024", "pos-sell.html?dialog=unit-dialog&demo=0118", 1024, "POS-03: scanned unit reserved for an online order", None),
    ("state-pos-unit-ok-en-light-768", "pos-sell.html?dialog=unit-dialog&demo=0011", 768, "POS-03: sellable unit", None),
    ("state-pos-cash-en-light-1024", "pos-sell.html?dialog=cash-dialog&demo=cash", 1024, "POS-04: cash tendered $450, change $22", None),
    ("state-pos-cash-short-km-dark-1024", "pos-sell.html?dialog=cash-dialog&demo=short&lang=km&theme=dark", 1024, "POS-04: not enough cash (Khmer, dark)", None),
    ("state-pos-discount-en-light-1024", "pos-sell.html?dialog=discount-dialog", 1024, "POS-11: discount over limit needs manager", None),
    ("state-pos-receipt-en-light-1024", "pos-sell.html?state=receipt", 1024, "POS-07: receipt", None),
    ("state-pos-empty-en-light-768", "pos-sell.html?state=empty", 768, "POS: empty sale", None),
    ("state-pos-offline-en-light-1024", "pos-sell.html?state=offline", 1024, "POS: offline blocks sales", None),
    ("state-admin-drawer-en-light-1440", "admin-orders.html?dialog=order-drawer", 1440, "AD-20: order detail drawer", None),
    ("state-admin-drawer-km-dark-390", "admin-orders.html?dialog=order-drawer&lang=km&theme=dark", 390, "AD-20: drawer on a phone (Khmer, dark)", None),
    ("state-admin-cancel-en-light-1024", "admin-orders.html?dialog=cancel-dialog", 1024, "Destructive confirmation with reason", None),
    ("state-admin-export-en-light-1024", "admin-orders.html?dialog=export-dialog", 1024, "Export with audit notice", None),
    ("state-admin-nav-en-light-390", "admin-orders.html?dialog=nav-drawer", 390, "Admin navigation drawer on a phone", None),
    ("state-admin-table-768-en-light-768", "admin-orders.html#orders", 768, "Orders table at tablet width (optional columns hidden)", "scroll-orders"),
    ("state-admin-cards-en-light-390", "admin-orders.html#orders", 390, "Orders table collapsed to cards on a phone", "scroll-orders"),
    ("state-admin-loading-en-light-1440", "admin-orders.html?state=loading", 1440, "Admin: loading", "scroll-orders"),
    ("state-admin-empty-en-light-1440", "admin-orders.html?state=empty", 1440, "Admin: empty with clear filters", "scroll-orders"),
    ("state-admin-error-en-light-1440", "admin-orders.html?state=error", 1440, "Admin: error with retry", "scroll-orders"),
    ("state-gallery-en-light-1440", "states.html", 1440, "States gallery: sign in, denied, 404, server error", None),
    ("state-gallery-km-dark-390", "states.html?lang=km&theme=dark", 390, "States gallery (Khmer, dark)", None),
    ("state-confirm-dialog-en-light-390", "states.html?dialog=confirm-dialog", 390, "Confirm dialog", None),
    ("state-focus-ring-en-light-1440", "states.html?focus=1", 1440, "Keyboard focus ring", "scroll-focus"),
    ("state-focus-ring-km-dark-1440", "states.html?focus=1&lang=km&theme=dark", 1440, "Keyboard focus ring (dark)", "scroll-focus"),
    ("state-skip-link-en-light-1440", "storefront-home.html", 1440, "Skip link on first Tab", "tab-once"),
    ("state-reduced-motion-en-light-1440", "storefront-home.html?motion=reduce", 1440, "Reduced motion: hero shown static", None),
    ("state-controls-en-light-390", "storefront-home.html", 390, "Prototype controls (theme, language, motion, state)", "controls"),
    ("inventory-sf13-en-light-1440", "screens.html?id=SF-13", 1440, "Screen inventory viewer: SF-13 with data, actions, states, exits", None),
    ("inventory-ad24-km-dark-390", "screens.html?id=AD-24&lang=km&theme=dark", 390, "Screen inventory viewer: AD-24 (Khmer, dark)", None),
    ("index-en-light-1440", "index.html", 1440, "Prototype index", None),
]


class Session:
    """A browser that is restarted, with a fresh Playwright driver, after a budget of page loads.

    The development host has little free memory (commit limit nearly reached), and long runs crashed the
    driver; recycling keeps each browser short-lived.
    """

    def __init__(self, channel: str, budget: int = 20):
        self.channel, self.budget, self.used, self.pw, self.b = channel, budget, 0, None, None

    def browser(self, cost: int = 1):
        if self.b is None or self.used + cost > self.budget:
            self.close()
            self.pw = sync_playwright().start()
            self.b = self.pw.chromium.launch(channel=self.channel, headless=True)
            self.used = 0
        self.used += cost
        return self.b

    def close(self) -> None:
        for fn in ((lambda: self.b.close()) if self.b else None, (lambda: self.pw.stop()) if self.pw else None):
            if fn:
                try:
                    fn()
                except Exception:  # noqa: BLE001 - best effort on shutdown
                    pass
        self.b = self.pw = None


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - keep stdout readable
        pass


def serve() -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(QuietHandler, directory=str(DESIGN))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/prototypes/"


def with_params(url: str, **params: str) -> str:
    path, _, frag = url.partition("#")
    joiner = "&" if "?" in path else "?"
    extra = "&".join(f"{k}={v}" for k, v in params.items() if f"{k}=" not in path)
    return path + (joiner + extra if extra else "") + ("#" + frag if frag else "")


def settle(page) -> None:
    page.wait_for_function("document.documentElement.dataset.ready === '1'", timeout=15000)
    page.evaluate("document.fonts ? document.fonts.ready.then(() => true) : true")
    page.wait_for_timeout(450)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="chrome")
    args = ap.parse_args()
    httpd, base = serve()
    if OUT.exists():
        for p in OUT.glob("*.jpg"):
            p.unlink()
    OUT.mkdir(exist_ok=True)
    rows_matrix, rows_full, rows_extra, problems = [], [], [], []
    session = Session(args.channel)
    try:

        def shoot(stem: str, url: str, width: int, full: bool = False, action: str | None = None) -> str:
            ctx = session.browser().new_context(viewport={"width": width, "height": WIDTHS[width]}, device_scale_factor=1,
                                      has_touch=width < 768, is_mobile=False, locale="en-US", timezone_id="Asia/Phnom_Penh")
            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            for attempt in range(3):  # transient net::ERR_INSUFFICIENT_RESOURCES seen on a low-disk Windows host
                try:
                    page.goto(base + url)
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    page.wait_for_timeout(1500)
            settle(page)
            if action == "scroll-orders":
                page.evaluate("document.getElementById('orders').scrollIntoView()")
            elif action == "scroll-focus":
                page.evaluate("document.getElementById('focus').scrollIntoView({block:'center'})")
            elif action == "tab-once":
                page.keyboard.press("Tab")
            elif action == "controls":
                btn = page.locator(".proto-controls-toggle")
                if btn.count():
                    btn.first.click()
            page.wait_for_timeout(250)
            missing = page.evaluate("window.SMCS ? window.SMCS.missing : []")
            if missing:
                problems.append(f"{stem}: missing strings {missing}")
            if errors:
                problems.append(f"{stem}: page errors {errors}")
            name = f"{stem}.jpg"
            if full:
                # Chrome's full-page capture failed on this host, so grow the viewport to the page height instead.
                # Fixed elements (bottom nav, sticky bars) then appear once, at the bottom of the image.
                for _ in range(2):
                    h = page.evaluate("Math.ceil(document.documentElement.scrollHeight)")
                    page.set_viewport_size({"width": width, "height": max(WIDTHS[width], min(h, 9000))})
                    page.wait_for_timeout(300)
            for attempt in range(3):
                try:
                    page.screenshot(path=str(OUT / name), type="jpeg", quality=70)
                    break
                except Exception as exc:  # noqa: BLE001 - report and continue with the other shots
                    if attempt == 2:
                        problems.append(f"{stem}: screenshot failed: {str(exc).splitlines()[0]}")
                        name = ""
                    page.wait_for_timeout(1000)
            ctx.close()
            return name

        for slug, url, desc in PAGES:
            for lang, theme in COMBOS:
                for w in WIDTHS:
                    stem = f"{slug}-{lang}-{theme}-{w}"
                    rows_matrix.append((desc, lang, theme, w, shoot(stem, with_params(url, lang=lang, theme=theme, controls="0"), w)))
            for w in (390, 1440):
                stem = f"full-{slug}-en-light-{w}"
                rows_full.append((desc, w, shoot(stem, with_params(url, lang="en", theme="light", controls="0"), w, full=True)))
        for stem, url, w, desc, action in EXTRA:
            ctl = {} if action == "controls" else {"controls": "0"}
            rows_extra.append((desc, w, shoot(stem, with_params(url, **ctl), w, action=action)))
    finally:
        session.close()
    httpd.shutdown()

    lines = [
        "# Phase 02 prototype screenshots",
        "",
        "Generated by [capture.py](../tools/capture.py) from the static prototypes in [prototypes/](../prototypes/index.html). "
        "All content is simulated: fictional brands, illustrative prices, synthetic people. The brand is a concept pending owner approval (D-01); "
        "Khmer text is a draft translation pending native review.",
        "",
        f"Browser: {args.channel} (headless), device scale 1, JPEG quality 70. Viewport heights: "
        + ", ".join(f"{w}×{h}" for w, h in WIDTHS.items()) + ". Matrix shots are the first viewport; full-page shots show the whole page (up to 9,000 px) with fixed bars drawn once at the bottom.",
        "",
        "## Viewport matrix (English light and Khmer dark at 320, 390, 768, 1024, 1440 px)",
        "",
        "| Screen | Lang | Theme | 320 | 390 | 768 | 1024 | 1440 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    by_key: dict[tuple, dict[int, str]] = {}
    for desc, lang, theme, w, name in rows_matrix:
        by_key.setdefault((desc, lang, theme), {})[w] = name
    for (desc, lang, theme), shots in by_key.items():
        lines.append(f"| {desc} | {lang} | {theme} | " + " | ".join(f"[{w}]({shots[w]})" if shots[w] else "FAILED" for w in WIDTHS) + " |")
    lines += ["", "## Full pages (English, light)", "", "| Screen | Width | Image |", "| --- | --- | --- |"]
    lines += [f"| {d} | {w} | " + (f"[{n}]({n})" if n else "FAILED") + " |" for d, w, n in rows_full]
    lines += ["", "## States, dialogs and interactions", "", "| What it shows | Width | Image |", "| --- | --- | --- |"]
    lines += [f"| {d} | {w} | " + (f"[{n}]({n})" if n else "FAILED") + " |" for d, w, n in rows_extra]
    lines.append("")
    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    total = len(rows_matrix) + len(rows_full) + len(rows_extra)
    size = sum(p.stat().st_size for p in OUT.glob("*.jpg"))
    print(f"wrote {total} screenshots ({size / 1e6:.1f} MB) and README.md to {OUT}")
    for p in problems:
        print("PROBLEM", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
