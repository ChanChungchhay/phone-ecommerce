"""Automated accessibility and keyboard checks for the Phase 02 static prototypes.

Usage (from the repository root):
    .runtime/tools-venv/Scripts/python -I docs/design/tools/a11y_audit.py [--channel chrome|msedge|chromium]

Runs axe-core (WCAG 2.0/2.1/2.2 A and AA rules) on every prototype page, state and dialog in English/light and
Khmer/dark at 390 and 1280 px, then scripted keyboard, target-size, reflow, reduced-motion and language checks.
Writes docs/design/tools/a11y-report.md and exits 1 if any check fails. Automated checks cover only part of
WCAG; the manual screen-reader passes in accessibility.md §6 are still required in Phase 03.
Requires: playwright, axe-playwright-python.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import sys
import threading
from pathlib import Path

from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import sync_playwright

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DESIGN = Path(__file__).resolve().parents[1]
REPORT = Path(__file__).resolve().parent / "a11y-report.md"
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]

TARGETS = [  # (label, url)
    ("home", "storefront-home.html"), ("home loading", "storefront-home.html?state=loading"),
    ("home error", "storefront-home.html?state=error"), ("home offline", "storefront-home.html?state=offline"),
    ("shop", "storefront-shop.html"), ("shop loading", "storefront-shop.html?state=loading"),
    ("shop filtered-empty", "storefront-shop.html?state=filtered-empty"), ("shop error", "storefront-shop.html?state=error"),
    ("shop filter sheet", "storefront-shop.html?dialog=filter-sheet"),
    ("product", "storefront-product.html"), ("product out-of-stock", "storefront-product.html?state=out-of-stock"),
    ("product used-unit", "storefront-product.html?state=used-unit"), ("product loading", "storefront-product.html?state=loading"),
    ("product error", "storefront-product.html?state=error"),
    ("cart", "storefront-checkout.html?state=cart"), ("cart price-changed", "storefront-checkout.html?state=price-changed"),
    ("cart empty", "storefront-checkout.html?state=empty-cart"), ("checkout", "storefront-checkout.html"),
    ("checkout out-of-stock", "storefront-checkout.html?state=out-of-stock"), ("checkout submitting", "storefront-checkout.html?state=submitting"),
    ("checkout error", "storefront-checkout.html?state=error"),
    ("payment pending", "storefront-payment.html"), ("payment verifying", "storefront-payment.html?state=verifying"),
    ("payment paid", "storefront-payment.html?state=paid"), ("payment expired", "storefront-payment.html?state=expired"),
    ("payment failed", "storefront-payment.html?state=failed"), ("payment review", "storefront-payment.html?state=review"),
    ("payment offline", "storefront-payment.html?state=offline"),
    ("pos", "pos-sell.html"), ("pos empty", "pos-sell.html?state=empty"), ("pos receipt", "pos-sell.html?state=receipt"),
    ("pos offline", "pos-sell.html?state=offline"), ("pos unit dialog", "pos-sell.html?dialog=unit-dialog&demo=0118"),
    ("pos cash dialog", "pos-sell.html?dialog=cash-dialog&demo=cash"), ("pos discount dialog", "pos-sell.html?dialog=discount-dialog"),
    ("admin", "admin-orders.html"), ("admin loading", "admin-orders.html?state=loading"), ("admin empty", "admin-orders.html?state=empty"),
    ("admin error", "admin-orders.html?state=error"), ("admin order drawer", "admin-orders.html?dialog=order-drawer"),
    ("admin cancel dialog", "admin-orders.html?dialog=cancel-dialog"), ("admin export dialog", "admin-orders.html?dialog=export-dialog"),
    ("admin nav drawer", "admin-orders.html?dialog=nav-drawer"),
    ("states", "states.html"), ("states confirm dialog", "states.html?dialog=confirm-dialog"),
    ("screen inventory", "screens.html?id=SF-13"), ("index", "index.html"),
]
COMBOS = [("en", "light"), ("km", "dark")]
WIDTHS = [390, 1280]
PAGES = ["storefront-home.html", "storefront-shop.html", "storefront-product.html", "storefront-checkout.html?state=cart",
         "storefront-checkout.html", "storefront-payment.html", "pos-sell.html", "admin-orders.html", "states.html", "screens.html?id=SF-13", "index.html"]
DIALOG_OPENERS = [  # (page, selector of the opener, dialog id)
    ("storefront-shop.html", "[data-open='filter-sheet']", "filter-sheet"),
    ("pos-sell.html", ".pos-results [data-open='unit-dialog']", "unit-dialog"),
    ("pos-sell.html", ".pos-pay [data-open='cash-dialog']", "cash-dialog"),
    ("admin-orders.html", "tbody [data-open='order-drawer']", "order-drawer"),
    ("admin-orders.html", "[data-open='export-dialog']", "export-dialog"),
    ("states.html", "[data-open='confirm-dialog']", "confirm-dialog"),
]

FOCUS_VISIBLE_JS = """() => {
  const el = document.activeElement;
  if (!el || el === document.body) return {ok: false, what: 'body'};
  const shows = (n) => { if (!n || n.nodeType !== 1) return false; const s = getComputedStyle(n);
    return (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2) || (s.boxShadow && s.boxShadow !== 'none'); };
  let n = el, depth = 0, ok = false;
  while (n && depth < 4 && !ok) { ok = shows(n); n = n.parentElement; depth++; }
  if (!ok) ok = shows(el.nextElementSibling);
  const r = el.getBoundingClientRect();
  const name = (el.getAttribute('aria-label') || el.textContent || el.id || el.tagName).trim().slice(0, 40);
  return {ok, what: el.tagName.toLowerCase() + ' ' + name, visible: r.width > 0 && r.height > 0};
}"""

TARGET_SIZE_JS = """() => {
  const sel = 'a[href], button, input:not([type=hidden]), select, textarea, [role=button], summary';
  const small = [];
  for (const el of document.querySelectorAll(sel)) {
    if (el.closest('[hidden], dialog:not([open]), .sr-only')) continue;
    let r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const s = getComputedStyle(el);
    // Stretched links (an absolutely positioned ::after over the card) take the size of the box they cover.
    const af = getComputedStyle(el, '::after');
    if (af.content !== 'none' && af.position === 'absolute' && el.offsetParent) r = el.offsetParent.getBoundingClientRect();
    if (s.visibility === 'hidden' || s.display === 'none') continue;
    // Inline links inside a sentence are exempt (WCAG 2.5.8 inline exception).
    if (el.tagName === 'A' && s.display === 'inline' && el.parentElement && /^(P|LI|SPAN|TD|DD)$/.test(el.parentElement.tagName)) continue;
    // Native radios and checkboxes wrapped in a label take the label's size.
    if ((el.type === 'radio' || el.type === 'checkbox') && el.closest('label')) {
      const lr = el.closest('label').getBoundingClientRect(); if (lr.width >= 24 && lr.height >= 24) continue; }
    if (r.width < 24 || r.height < 24) small.push(el.tagName.toLowerCase() + ' "' + (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 30) + '" ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }
  return small;
}"""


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
    def log_message(self, *args):
        pass


def serve() -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(QuietHandler, directory=str(DESIGN))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/prototypes/"


def q(url: str, **params: str) -> str:
    path, _, frag = url.partition("#")
    extra = "&".join(f"{k}={v}" for k, v in params.items())
    return path + ("&" if "?" in path else "?") + extra + ("#" + frag if frag else "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="chrome")
    args = ap.parse_args()
    httpd, base = serve()
    axe = Axe()
    axe_rows, axe_fail, checks = [], [], []  # checks: (name, ok, detail)
    session = Session(args.channel)
    try:

        def open_page(url: str, width: int, reduced: bool = False, height: int = 900):
            ctx = session.browser().new_context(viewport={"width": width, "height": height}, reduced_motion="reduce" if reduced else "no-preference")
            page = ctx.new_page()
            page.set_default_timeout(30000)
            for attempt in range(3):  # transient net::ERR_INSUFFICIENT_RESOURCES seen on a low-disk Windows host
                try:
                    page.goto(base + url)
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    page.wait_for_timeout(1500)
            page.wait_for_function("document.documentElement.dataset.ready === '1'", timeout=15000)
            page.wait_for_timeout(350)
            return ctx, page

        # 1. axe on every target, combo and width. One context per batch of 10 pages; every URL sets lang and theme
        #    explicitly, so preferences stored by an earlier page in the same context do not leak into the result.
        chunk = 10
        batches = [(lang, theme, w, start) for lang, theme in COMBOS for w in WIDTHS for start in range(0, len(TARGETS), chunk)]
        for lang, theme, w, start in batches:
            ctx = session.browser(cost=chunk).new_context(viewport={"width": w, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(30000)
            for label, url in TARGETS[start:start + chunk]:
                print(f"scan {label} {lang}-{theme} {w}", flush=True)
                for attempt in range(3):
                    try:
                        page.goto(base + q(url, lang=lang, theme=theme, controls="0"))
                        break
                    except Exception:
                        if attempt == 2:
                            raise
                        page.wait_for_timeout(1500)
                page.wait_for_function("document.documentElement.dataset.ready === '1'", timeout=15000)
                page.wait_for_timeout(350 if "dialog=" in url or "screens.html" in url else 150)
                res = axe.run(page, options={"runOnly": {"type": "tag", "values": TAGS}, "resultTypes": ["violations"]})
                viol = res.response.get("violations", [])
                for v in viol:
                    axe_fail.append((label, lang, theme, w, v["id"], v["impact"], len(v["nodes"]), v["nodes"][0]["target"][0] if v["nodes"] else ""))
                axe_rows.append((label, lang, theme, w, len(viol), len(res.response.get("passes", []) or [])))
            ctx.close()
        checks.append(("axe-core WCAG 2.2 A/AA rules: no violations", not axe_fail,
                       f"{len(axe_rows)} page states scanned" + (f", {len(axe_fail)} violations" if axe_fail else "")))

        # 2. skip link is the first Tab stop and moves focus to main
        print("check 2", flush=True)
        ctx, page = open_page(q("storefront-home.html", controls="0"), 1280)
        page.keyboard.press("Tab")
        first = page.evaluate("document.activeElement.className")
        page.keyboard.press("Enter")
        page.wait_for_timeout(200)
        landed = page.evaluate("document.activeElement.id || document.activeElement.tagName")
        checks.append(("Skip link is the first Tab stop and moves focus to main", "skip-link" in first and landed == "main", f"first={first!r}, after Enter={landed!r}"))
        ctx.close()

        # 3. focus is visible on the first 30 Tab stops of each page (both themes)
        print("check 3", flush=True)
        bad, stops = [], 0
        for url in PAGES:
            for lang, theme in COMBOS:
                ctx, page = open_page(q(url, lang=lang, theme=theme), 1280)
                for _ in range(30):
                    page.keyboard.press("Tab")
                    r = page.evaluate(FOCUS_VISIBLE_JS)
                    if r["what"] == "body":
                        break
                    stops += 1
                    if not r["ok"] or not r.get("visible", True):
                        bad.append(f"{url} {theme}: {r['what']}" + ("" if r.get("visible", True) else " (focused but not visible)"))
                ctx.close()
        checks.append(("Visible focus indicator on every Tab stop", not bad, f"{stops} Tab stops" + ("; " + "; ".join(sorted(set(bad))[:8]) if bad else "")))

        # 4. dialogs: keyboard opens, focus moves in, Tab is trapped, Esc closes and focus returns
        print("check 4", flush=True)
        bad = []
        for url, opener, did in DIALOG_OPENERS:
            w = 390 if did == "filter-sheet" else 1280
            ctx, page = open_page(q(url, controls="0"), w)
            page.locator(opener).first.focus()
            page.keyboard.press("Enter")
            page.wait_for_timeout(300)
            inside = page.evaluate(f"!!document.getElementById('{did}').open && document.getElementById('{did}').contains(document.activeElement)")
            # A modal <dialog> makes the page behind it inert. After the last control, Tab may leave the document for the
            # browser's own toolbar (activeElement is <body>) and then wraps back into the dialog; that is expected.
            # Failure means focus reached a page element outside the dialog.
            escaped = False
            for _ in range(25):
                page.keyboard.press("Tab")
                if page.evaluate(f"(() => {{ const a = document.activeElement; return !!a && a !== document.body && a !== document.documentElement && !document.getElementById('{did}').contains(a); }})()"):
                    escaped = True
                    break
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            closed = page.evaluate(f"!document.getElementById('{did}').open")
            returned = page.evaluate("(sel) => document.activeElement === document.querySelector(sel)", opener)
            if not (inside and not escaped and closed and returned):
                bad.append(f"{did}: focus-in={inside}, trapped={not escaped}, esc-closes={closed}, focus-returns={returned}")
            ctx.close()
        checks.append(("Dialogs: focus moves in, Tab never reaches the page behind, Esc closes, focus returns to opener", not bad,
                       f"{len(DIALOG_OPENERS)} dialogs" + ("; " + "; ".join(bad) if bad else "")))

        # 5. target size (WCAG 2.5.8: at least 24x24 px) at 390 px
        print("check 5", flush=True)
        bad = []
        for url in PAGES:
            ctx, page = open_page(q(url, controls="0"), 390, height=844)
            bad += [f"{url}: {s}" for s in page.evaluate(TARGET_SIZE_JS)]
            ctx.close()
        checks.append(("Pointer targets are at least 24x24 px at 390 px (2.5.8)", not bad, f"{len(PAGES)} pages" + ("; " + "; ".join(bad[:40]) if bad else "")))

        # 6. reflow: no horizontal page scroll at 320 px in either language (1.4.10)
        print("check 6", flush=True)
        bad = []
        for url in PAGES:
            for lang in ("en", "km"):
                ctx, page = open_page(q(url, lang=lang, controls="0"), 320, height=568)
                sw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                if sw[0] > sw[1] + 1:
                    bad.append(f"{url} {lang}: {sw[0]}px wide in {sw[1]}px")
                ctx.close()
        checks.append(("No horizontal scrolling at 320 px, English and Khmer (1.4.10)", not bad, f"{len(PAGES) * 2} page views" + ("; " + "; ".join(bad) if bad else "")))

        # 7. reduced motion from the OS setting: hero static, fly-to-cart skipped, skeleton shimmer off
        print("check 7", flush=True)
        ctx, page = open_page("storefront-home.html", 1280, reduced=True)
        r1 = page.evaluate("({reduced: SMCS.reduced(), static: document.querySelector('.hero').classList.contains('static')})")
        ctx.close()
        ctx, page = open_page("storefront-shop.html?state=loading", 1280, reduced=True)
        shimmer = page.evaluate("getComputedStyle(document.querySelector('.skeleton'), '::after').animationName")
        ctx.close()
        ctx, page = open_page("storefront-product.html", 1280, reduced=True)
        page.evaluate("window.__anims = 0; const o = Element.prototype.animate; Element.prototype.animate = function(){ window.__anims++; return o.apply(this, arguments); }; 0")
        page.locator("#add-btn, [data-add-to-cart]").first.click()
        page.wait_for_timeout(1200)
        flights = page.evaluate("window.__anims")
        ctx.close()
        ok = r1["reduced"] and r1["static"] and shimmer in ("none", "") and flights == 0
        checks.append(("prefers-reduced-motion: static hero, no shimmer, no fly-to-cart", ok, f"{r1}, shimmer={shimmer!r}, fly animations={flights}"))

        # 8. language switch sets html lang and translates the title
        print("check 8", flush=True)
        ctx, page = open_page("storefront-home.html?lang=km&controls=0", 1280)
        lang_attr, title = page.evaluate("[document.documentElement.lang, document.title]")
        ctx.close()
        checks.append(("Khmer sets html lang=km and translates the page title", lang_attr == "km" and "ទំព័រដើម" in title, f"lang={lang_attr}, title={title}"))

        # 9. status messages reach the live region (POS scan of a reserved unit)
        print("check 9", flush=True)
        ctx, page = open_page("pos-sell.html?controls=0", 1280)
        page.fill("#scan", "0118")
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        live = page.evaluate("[...document.querySelectorAll('[aria-live]')].map(e => e.textContent.trim()).join(' | ')")
        alert = page.evaluate("document.getElementById('scan-msg').textContent")
        ctx.close()
        checks.append(("POS scan errors are announced (role=alert / live region)", "SO-2026-000118" in alert or "reserved" in alert.lower(), f"alert={alert!r}; live={live[:120]!r}"))
    except Exception as exc:  # noqa: BLE001 - keep and report the results gathered so far
        checks.append(("Audit ran to completion", False, f"{type(exc).__name__}: {str(exc).splitlines()[0]}"))
    finally:
        session.close()
    httpd.shutdown()

    lines = ["# Prototype accessibility audit (generated)", "",
             f"Generated by [a11y_audit.py](a11y_audit.py) with axe-core via axe-playwright-python in headless {args.channel}. "
             f"Rules: {', '.join(TAGS)}. Automated checks find only part of WCAG issues; see accessibility.md §6 for the manual passes.", "",
             "## Checks", "", "| Check | Result | Detail |", "| --- | --- | --- |"]
    lines += [f"| {n} | {'PASS' if ok else 'FAIL'} | {d.replace('|', '/')} |" for n, ok, d in checks]
    lines += ["", "## axe violations", ""]
    if axe_fail:
        lines += ["| Page state | Lang | Theme | Width | Rule | Impact | Nodes | First target |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        lines += [f"| {a} | {b} | {c} | {d} | {e} | {f} | {g} | `{str(h).replace('|', '/')}` |" for a, b, c, d, e, f, g, h in axe_fail]
    else:
        lines.append("None.")
    lines += ["", "## Page states scanned", "", "| Page state | Lang | Theme | Width | Violations | Rules passed |", "| --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {a} | {b} | {c} | {d} | {e} | {f} |" for a, b, c, d, e, f in axe_rows]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    for n, ok, d in checks:
        print(f"{'PASS' if ok else 'FAIL'} {n} — {d}")
    for row in axe_fail[:40]:
        print("AXE", *row)
    failed = sum(1 for _, ok, _ in checks if not ok)
    print(f"\n{len(checks) - failed} passed, {failed} failed; report: {REPORT}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
