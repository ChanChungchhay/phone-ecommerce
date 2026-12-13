/* SMCS Phase 02 prototype runtime.
   Static prototypes only: no API calls, no real products, prices, stock or payments.
   Loaded synchronously in <head> (after i18n.js) so theme, language and motion apply before first paint.
   URL parameters: theme=light|dark|system, lang=en|km, motion=reduce|full|system, state=<page state>,
   dialog=<dialog id to open on load>, controls=0 (hide the prototype controls button). */
(function () {
  "use strict";
  var root = document.documentElement;
  var params = new URLSearchParams(location.search);
  var KEY = "smcs.proto.";

  function load(k) { try { return localStorage.getItem(KEY + k); } catch (e) { return null; } }
  function save(k, v) { try { localStorage.setItem(KEY + k, v); } catch (e) { /* storage blocked */ } }

  var prefs = {
    theme: params.get("theme") || load("theme") || "system",
    lang: params.get("lang") || load("lang") || "en",
    motion: params.get("motion") || load("motion") || "system"
  };

  function applyTheme() {
    if (prefs.theme === "system") root.removeAttribute("data-theme"); else root.setAttribute("data-theme", prefs.theme);
  }
  function applyMotion() {
    if (prefs.motion === "system") root.removeAttribute("data-motion"); else root.setAttribute("data-motion", prefs.motion);
  }
  function effectiveTheme() {
    if (prefs.theme !== "system") return prefs.theme;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  function reduced() {
    if (prefs.motion === "reduce") return true;
    if (prefs.motion === "full") return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  root.classList.add("js");
  root.lang = prefs.lang === "km" ? "km" : "en";
  if (params.get("controls") === "0") root.classList.add("no-controls");
  applyTheme();
  applyMotion();

  /* ------------------------------------------------------------------ i18n */
  var dict = window.SMCS_I18N || { en: {} };
  var missing = [];
  function t(key, vars) {
    var d = dict[root.lang] || {};
    var s = d[key];
    if (s == null) {
      if (missing.indexOf(root.lang + ":" + key) < 0) missing.push(root.lang + ":" + key);
      s = (dict.en || {})[key];
    }
    if (s == null) s = key;
    if (vars) Object.keys(vars).forEach(function (k) { s = s.split("{" + k + "}").join(vars[k]); });
    return s;
  }
  function varsOf(el) {
    if (!el.dataset.i18nVars) return null;
    var v = JSON.parse(el.dataset.i18nVars);
    Object.keys(v).forEach(function (k) { if (typeof v[k] === "string" && v[k].indexOf("t:") === 0) v[k] = t(v[k].slice(2)); });
    return v;
  }
  function translate(scope) {
    var s = scope || document;
    s.querySelectorAll("[data-i18n]").forEach(function (el) { el.textContent = t(el.dataset.i18n, varsOf(el)); });
    s.querySelectorAll("[data-i18n-attr]").forEach(function (el) {
      var vars = varsOf(el);
      el.dataset.i18nAttr.split(";").forEach(function (pair) {
        var p = pair.split(":");
        if (p.length === 2) el.setAttribute(p[0].trim(), t(p[1].trim(), vars));
      });
    });
    document.title = t(document.body.dataset.titleKey || "proto.title", { screen: document.body.dataset.screenId || "" }) +
      (document.body.dataset.screenId ? " (" + document.body.dataset.screenId + ")" : "") + " — " + t("proto.suffix");
  }

  /* ------------------------------------------------------------------ icons (original, drawn for this prototype) */
  var ICONS = {
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    cart: '<path d="M6 7h12l-1 13H7L6 7Z"/><path d="M9 7a3 3 0 0 1 6 0"/>',
    heart: '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10Z"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    home: '<path d="m3 11 9-7 9 7"/><path d="M5 10v10h14V10"/>',
    grid: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    compare: '<rect x="3" y="5" width="7" height="14" rx="1.5"/><rect x="14" y="5" width="7" height="14" rx="1.5"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z"/>',
    globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    check: '<path d="m5 12 5 5 9-10"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    alert: '<path d="M12 4 2.5 20h19L12 4Z"/><path d="M12 10v4M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "chevron-right": '<path d="m9 6 6 6-6 6"/>',
    "chevron-left": '<path d="m15 6-6 6 6 6"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    sliders: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
    scan: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M8 9v6M11 9v6M14 9v6M17 9v6"/>',
    qr: '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2v2h-2zM18 18h2v2h-2zM14 18h2M18 14h2"/>',
    cash: '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M7 9.5v5M17 9.5v5"/>',
    truck: '<path d="M3 6h11v10H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>',
    store: '<path d="M4 9 5.5 4h13L20 9"/><path d="M4 9h16v2a3 3 0 0 1-5.3 2 3 3 0 0 1-5.4 0A3 3 0 0 1 4 11V9Z"/><path d="M5 13v7h14v-7"/>',
    shield: '<path d="M12 3 5 6v6c0 4.4 3 7.6 7 9 4-1.4 7-4.6 7-9V6l-7-3Z"/><path d="m9 12 2 2 4-4"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "wifi-off": '<path d="M3 3l18 18M8.5 16.5a5 5 0 0 1 7 0M5 12.5a10 10 0 0 1 5-2.6M14 9.9a10 10 0 0 1 5 2.6M2 8.8a15 15 0 0 1 4.5-2.7M12 20h.01"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.3-4.9L4 8M4 4v4h4M4 13a8 8 0 0 0 14.3 4.9L20 16M20 20v-4h-4"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    printer: '<path d="M7 9V4h10v5"/><rect x="4" y="9" width="16" height="8" rx="2"/><path d="M7 14h10v6H7z"/>',
    package: '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
    receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-2-1.2L14 3h-4l-.5 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6A7 7 0 0 0 5 12c0 .4 0 .8.1 1.2l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 2 1.2L10 21h4l.5-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2Z"/>',
    chart: '<path d="M4 20V4M4 20h16"/><path d="M8 16v-5M12 16V8M16 16v-3"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/>',
    more: '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3"/>',
    "arrow-right": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    battery: '<rect x="3" y="7" width="16" height="10" rx="2"/><path d="M21 10.5v3M6 10v4M9 10v4M12 10v4"/>',
    headphones: '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="4" height="6" rx="1.5"/><rect x="17" y="14" width="4" height="6" rx="1.5"/>',
    plug: '<path d="M9 3v4M15 3v4M7 7h10v4a5 5 0 0 1-10 0V7ZM12 16v5"/>',
    sparkle: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    pin: '<path d="M12 21s-7-6.1-7-11.5a7 7 0 0 1 14 0C19 14.9 12 21 12 21Z"/><circle cx="12" cy="9.5" r="2.5"/>',
    tag: '<path d="M3 12V4h8l10 10-8 8L3 12Z"/><circle cx="7.5" cy="8.5" r="1.5"/>',
    wallet: '<path d="M4 7h15a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h11"/><path d="M16 13h2"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    columns: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M15 4v16"/>'
  };
  function icon(name, cls) {
    return '<svg class="icon ' + (cls || "") + '" aria-hidden="true" focusable="false"><use href="#i-' + name + '"></use></svg>';
  }
  function sprite() {
    return '<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">' +
      Object.keys(ICONS).map(function (k) { return '<symbol id="i-' + k + '" viewBox="0 0 24 24">' + ICONS[k] + "</symbol>"; }).join("") +
      "</svg>";
  }

  /* ------------------------------------------------------------------ screen links */
  var PROTO = {
    "SF-01": "storefront-home.html", "SF-02": "storefront-shop.html", "SF-05": "storefront-product.html",
    "SF-08": "storefront-checkout.html?state=cart", "SF-13": "storefront-checkout.html", "SF-14": "storefront-payment.html",
    "SF-15": "storefront-payment.html?state=paid", "SF-09": "states.html#sign-in", "SF-26": "states.html#not-found",
    "SF-27": "states.html#server-error", "ST-03": "states.html#denied",
    "POS-02": "pos-sell.html", "POS-03": "pos-sell.html?dialog=unit-dialog", "POS-04": "pos-sell.html?dialog=cash-dialog",
    "POS-07": "pos-sell.html?state=receipt", "AD-01": "admin-orders.html", "AD-19": "admin-orders.html#orders",
    "AD-20": "admin-orders.html?dialog=order-drawer"
  };
  function screenHref(id) { return PROTO[id] || "screens.html?id=" + encodeURIComponent(id); }

  /* ------------------------------------------------------------------ synthetic catalog (illustrative only) */
  var PRODUCTS = {
    "aster-a2-pro": { name: "Aster A2 Pro", specs: ["6.7\"", "256 GB", "5,000 mAh"], price: "649.00", khr: "2,660,900", stock: "in", cond: "new", color: "#1F2937" },
    "lumen-9": { name: "Lumen 9", specs: ["6.4\"", "128 GB", "4,500 mAh"], price: "499.00", was: "529.00", khr: "2,045,900", stock: "low", cond: "new", color: "#3B4A6B" },
    "kiri-note-12": { name: "Kiri Note 12", specs: ["6.6\"", "128 GB", "6,000 mAh"], price: "239.00", khr: "979,900", stock: "in", cond: "new", color: "#0F766E" },
    "orbit-fold-mini": { name: "Orbit Fold Mini", specs: ["6.9\"", "512 GB", "4,400 mAh"], price: "1,199.00", khr: "4,915,900", stock: "out", cond: "new", color: "#4C1D95" },
    "aster-a1-used": { name: "Aster A1", specs: ["6.1\"", "128 GB"], battery: "91%", price: "389.00", khr: "1,594,900", stock: "in", cond: "used-a", color: "#334155", unit: true },
    "nimbus-7-lite": { name: "Nimbus 7 Lite", specs: ["6.5\"", "64 GB", "5,000 mAh"], price: "179.00", khr: "733,900", stock: "in", cond: "new", color: "#7C2D12" },
    "lumen-8-used": { name: "Lumen 8", specs: ["6.4\"", "128 GB"], battery: null, price: "259.00", khr: "1,061,900", stock: "in", cond: "used-b", color: "#1E3A8A", unit: true },
    "vela-buds-2": { name: "Vela Buds 2", specs: ["USB-C", "Bluetooth 5.3"], price: "39.00", khr: "159,900", stock: "in", cond: "new", color: "#CBD5E1", accessory: true },
    "tonle-33w": { name: "Tonle 33W charger", specs: ["33 W", "USB-C PD"], price: "19.00", khr: "77,900", stock: "low", cond: "new", color: "#E2E8F0", accessory: true }
  };
  function stockBadge(s) {
    if (s === "in") return '<span class="badge badge-success">' + icon("check") + '<span data-i18n="stock.in"></span></span>';
    if (s === "low") return '<span class="badge badge-warning">' + icon("alert") + '<span data-i18n="stock.low"></span></span>';
    return '<span class="badge badge-danger">' + icon("x") + '<span data-i18n="stock.out"></span></span>';
  }
  function condBadge(c) {
    if (c === "new") return '<span class="badge badge-info" data-i18n="cond.new"></span>';
    return '<span class="badge badge-primary" data-i18n="' + (c === "used-a" ? "grade.a" : "grade.b") + '"></span>';
  }
  function priceHtml(p) {
    var h = '<p class="price">';
    if (p.was) h += '<span class="sr-only" data-i18n="price.sale"></span> ';
    h += "$" + p.price;
    if (p.was) h += ' <s><span class="sr-only" data-i18n="price.was"></span> $' + p.was + "</s>";
    return h + "</p>";
  }
  function deviceMedia(p, square) {
    return '<div class="media' + (square ? " square" : "") + '" style="--device:' + p.color + '"><div class="device' + (p.accessory ? " accessory" : "") +
      '"></div><span class="placeholder-tag" data-i18n="placeholder"></span></div>';
  }
  function productCard(slug) {
    var p = PRODUCTS[slug];
    var specs = p.specs.slice();
    if (p.unit) specs.push(p.battery ? "{batt}" : "{battu}");
    var vars = JSON.stringify({ name: p.name }).replace(/"/g, "&quot;");
    return '<article class="product-card' + (p.stock === "out" ? " is-out" : "") + '" data-product="' + slug + '">' +
      '<div class="card-badges">' + condBadge(p.cond) + (p.was ? '<span class="badge badge-warning" data-i18n="price.sale"></span>' : "") + "</div>" +
      '<div class="card-actions"><button type="button" class="icon-btn" aria-pressed="false" data-wish data-i18n-attr="aria-label:wishlist.add.named" data-i18n-vars="' + vars + '">' + icon("heart") + "</button></div>" +
      deviceMedia(p) +
      '<div class="stack-sm"><h3><a href="storefront-product.html' + (p.unit ? "?state=used-unit" : "") + '">' + p.name + "</a></h3>" +
      '<p class="specs">' + specs.map(function (s) {
        if (s === "{batt}") return '<span data-i18n="card.battery" data-i18n-vars="{&quot;v&quot;:&quot;' + p.battery + '&quot;}"></span>';
        if (s === "{battu}") return '<span data-i18n="card.battery" data-i18n-vars="{&quot;v&quot;:&quot;t:pdp.unknown&quot;}"></span>';
        return s;
      }).join(" · ") + "</p>" +
      priceHtml(p) +
      '<p class="estimate">≈ ៛' + p.khr + ' · <span data-i18n="est.label"></span></p>' +
      "<p>" + stockBadge(p.stock) + "</p></div></article>";
  }
  function skeletonCard() {
    return '<div class="product-card" aria-hidden="true"><div class="skeleton sk-media"></div><div><div class="skeleton sk-line" style="width:80%"></div>' +
      '<div class="skeleton sk-line" style="width:55%"></div><div class="skeleton sk-line" style="width:40%;height:20px"></div></div></div>';
  }

  /* ------------------------------------------------------------------ shared chrome */
  function navLink(href, key, current, name, extra) {
    return '<a href="' + href + '"' + (current === name ? ' aria-current="page"' : "") + (extra || "") + '><span data-i18n="' + key + '"></span></a>';
  }
  var INCLUDES = {
    "proto-banner": function () {
      return '<a class="skip-link" href="#main" data-i18n="skip"></a>' +
        '<div class="proto-banner" role="note"><span data-i18n="proto.banner"></span> <span class="km-only" data-i18n="proto.kmnote"></span></div>';
    },
    "sf-header": function (d) {
      var c = d.current;
      return (d.banner === "0" ? "" : INCLUDES["proto-banner"]()) +
        '<header class="site-header"><div class="container bar">' +
        '<a class="brand" href="storefront-home.html"><img src="../brand/mark.svg" alt="" width="32" height="32"><span>SMCS</span></a>' +
        '<nav class="main-nav" data-i18n-attr="aria-label:nav.main">' +
        navLink("storefront-shop.html", "nav.phones", c, "shop") +
        navLink("storefront-shop.html?condition=used", "nav.used", c, "used") +
        navLink(screenHref("SF-04"), "nav.accessories", c, "acc") +
        navLink(screenHref("SF-06"), "nav.compare", c, "compare") +
        navLink(screenHref("SF-23"), "nav.support", c, "support") + "</nav>" +
        '<form class="header-search search-field" role="search" action="storefront-shop.html">' + icon("search") +
        '<label class="sr-only" for="site-q" data-i18n="search.label"></label>' +
        '<input id="site-q" name="q" class="input" type="search" autocomplete="off" data-i18n-attr="placeholder:search.placeholder"></form>' +
        '<div class="header-actions">' +
        '<a class="icon-btn hide-lg" href="storefront-shop.html" data-i18n-attr="aria-label:search.label">' + icon("search") + "</a>" +
        '<button type="button" class="icon-btn" data-action="lang" lang="' + (root.lang === "km" ? "en" : "km") + '" data-i18n-attr="aria-label:nav.lang;title:nav.lang">' + icon("globe") + "</button>" +
        '<button type="button" class="icon-btn" data-action="theme" data-i18n-attr="aria-label:nav.theme;title:nav.theme">' + icon(effectiveTheme() === "dark" ? "sun" : "moon") + "</button>" +
        '<a class="icon-btn show-lg" href="' + screenHref("SF-07") + '" data-i18n-attr="aria-label:nav.wishlist">' + icon("heart") + "</a>" +
        '<a class="icon-btn" href="' + screenHref("SF-08") + '" data-cart-link data-cart-target>' + icon("cart") + '<span class="badge-count" data-cart-count aria-hidden="true"></span></a>' +
        '<a class="icon-btn show-lg" href="' + screenHref("SF-09") + '" data-i18n-attr="aria-label:nav.account">' + icon("user") + "</a>" +
        "</div></div></header>";
    },
    "sf-bottom-nav": function (d) {
      var c = d.current;
      function item(href, name, ic, key, extra) {
        return '<a href="' + href + '"' + (c === name ? ' aria-current="page"' : "") + (extra || "") + ">" + icon(ic) + '<span data-i18n="' + key + '"></span>' +
          (name === "cart" ? '<span class="badge-count" data-cart-count aria-hidden="true"></span>' : "") + "</a>";
      }
      return '<nav class="bottom-nav" data-i18n-attr="aria-label:nav.mobile">' +
        item("storefront-home.html", "home", "home", "nav.home") + item("storefront-shop.html", "shop", "grid", "nav.shop") +
        item(screenHref("SF-06"), "compare", "compare", "nav.compare") + item(screenHref("SF-08"), "cart", "cart", "nav.cart", " data-cart-link") +
        item(screenHref("SF-09"), "account", "user", "nav.account") + "</nav>";
    },
    "sf-footer": function () {
      return '<footer class="site-footer"><div class="container">' +
        '<nav data-i18n-attr="aria-label:nav.footer">' +
        '<a href="' + screenHref("SF-23") + '" data-i18n="nav.support"></a><a href="' + screenHref("SF-25") + '" data-i18n="nav.pickup"></a>' +
        '<a href="' + screenHref("SF-24") + '" data-i18n="footer.delivery"></a><a href="' + screenHref("SF-24") + '" data-i18n="footer.returns"></a>' +
        '<a href="' + screenHref("SF-24") + '" data-i18n="footer.warranty"></a><a href="' + screenHref("SF-24") + '" data-i18n="footer.privacy"></a>' +
        '<a href="' + screenHref("SF-24") + '" data-i18n="footer.terms"></a></nav>' +
        '<p class="row">' + icon("info", "icon-sm") + '<span data-i18n="footer.draft"></span></p>' +
        '<p data-i18n="footer.copy"></p></div></footer>';
    },
    "pos-top": function (d) {
      var c = d.current;
      return INCLUDES["proto-banner"]() +
        '<header class="pos-top"><a class="brand" href="pos-sell.html"><img src="../brand/mark.svg" alt="" width="28" height="28"><span>POS</span></a>' +
        '<span class="badge badge-success">' + icon("check") + '<span data-i18n="pos.shift"></span></span>' +
        '<span class="small muted pos-reg">Register 1 · Sokha (cashier)</span>' +
        '<nav class="pos-tabs" data-i18n-attr="aria-label:pos.nav" style="margin-left:auto">' +
        '<a href="pos-sell.html"' + (c === "sell" ? ' aria-current="page"' : "") + ">" + icon("scan") + '<span data-i18n="pos.tab.sell"></span></a>' +
        '<a href="' + screenHref("POS-06") + '">' + icon("clock") + '<span data-i18n="pos.tab.pending"></span></a>' +
        '<a href="' + screenHref("POS-08") + '">' + icon("store") + '<span data-i18n="pos.tab.pickups"></span></a>' +
        '<a href="' + screenHref("POS-09") + '">' + icon("cash") + '<span data-i18n="pos.tab.shift"></span></a></nav>' +
        '<button type="button" class="icon-btn" data-action="lang" data-i18n-attr="aria-label:nav.lang;title:nav.lang">' + icon("globe") + "</button>" +
        '<button type="button" class="icon-btn" data-action="theme" data-i18n-attr="aria-label:nav.theme;title:nav.theme">' + icon(effectiveTheme() === "dark" ? "sun" : "moon") + "</button>" +
        '<a class="icon-btn" href="' + screenHref("ST-01") + '" data-i18n-attr="aria-label:nav.signout;title:nav.signout">' + icon("lock") + "</a></header>";
    },
    "admin-side": function (d) {
      var c = d.current;
      function a(id, ic, key) {
        return '<a href="' + screenHref(id) + '"' + (c === id ? ' aria-current="page"' : "") + ">" + icon(ic) + '<span data-i18n="' + key + '"></span></a>';
      }
      return '<nav class="admin-side" data-i18n-attr="aria-label:ad.nav">' +
        '<a class="brand" href="admin-orders.html" style="margin:0 var(--space-3) var(--space-2)"><img src="../brand/mark.svg" alt="" width="28" height="28"><span>Admin</span></a>' +
        '<h2 data-i18n="ad.group.overview"></h2>' + a("AD-01", "chart", "ad.dashboard") +
        '<h2 data-i18n="ad.group.sales"></h2>' + a("AD-19", "receipt", "ad.orders") + a("AD-21", "users", "ad.customers") + a("AD-23", "undo", "ad.returns") +
        '<h2 data-i18n="ad.group.payments"></h2>' + a("AD-25", "wallet", "ad.attempts") + a("AD-26", "alert", "ad.exceptions") + a("AD-27", "cash", "ad.refunds") +
        '<h2 data-i18n="ad.group.inventory"></h2>' + a("AD-09", "layers", "ad.stock") + a("AD-10", "phone", "ad.units") + a("AD-17", "package", "ad.purchasing") + a("AD-16", "truck", "ad.suppliers") +
        '<h2 data-i18n="ad.group.catalog"></h2>' + a("AD-02", "grid", "ad.products") + a("AD-33", "chart", "ad.reports") +
        '<h2 data-i18n="ad.group.settings"></h2>' + a("AD-34", "settings", "ad.store") + a("AD-37", "users", "ad.staff") + a("AD-39", "shield", "ad.audit") +
        "</nav>";
    }
  };

  /* ------------------------------------------------------------------ feedback */
  function announce(msg, assertive) {
    var el = document.getElementById(assertive ? "live-assertive" : "live-polite");
    if (!el) return;
    el.textContent = "";
    window.setTimeout(function () { el.textContent = msg; }, 60);
  }
  function toast(msg, ic) {
    var region = document.querySelector(".toast-region");
    if (!region) return;
    var el = document.createElement("div");
    el.className = "toast";
    el.innerHTML = icon(ic || "check") + "<span></span>";
    el.querySelector("span").textContent = msg;
    region.appendChild(el);
    announce(msg);
    window.setTimeout(function () { el.remove(); }, 6000);
  }
  var cartCount = 2;
  function renderCartCount() {
    document.querySelectorAll("[data-cart-count]").forEach(function (b) { b.textContent = cartCount; b.hidden = cartCount === 0; });
    document.querySelectorAll("[data-cart-link]").forEach(function (a) {
      var items = t("cart.items", { n: cartCount });
      if (a.querySelector("[data-i18n]")) {
        // Visible "Cart" label: name comes from content so it starts with the visible text (WCAG 2.5.3 Label in Name).
        var sr = a.querySelector(".cart-sr");
        if (!sr) { sr = document.createElement("span"); sr.className = "sr-only cart-sr"; a.appendChild(sr); }
        sr.textContent = ", " + items;
        a.removeAttribute("aria-label");
      } else {
        a.setAttribute("aria-label", t("nav.cart") + ", " + items); // icon-only header button
      }
    });
  }
  function bump() {
    if (reduced()) return;
    document.querySelectorAll("[data-cart-count]").forEach(function (b) {
      b.classList.remove("bump"); void b.offsetWidth; b.classList.add("bump");
    });
  }
  function visible(el) {
    if (!el.getClientRects().length) return false;
    var r = el.getBoundingClientRect();
    return r.bottom > 0 && r.top < window.innerHeight && getComputedStyle(el).visibility !== "hidden";
  }
  function flyToCart(from, name) {
    cartCount += 1;
    renderCartCount();
    announce(t("cart.added.named", { name: name || "" }));
    var target = Array.prototype.filter.call(document.querySelectorAll("[data-cart-target], .bottom-nav [data-cart-link]"), visible)[0];
    if (!target || !from || reduced()) return;
    var a = from.getBoundingClientRect(), b = target.getBoundingClientRect();
    var clone = from.cloneNode(true);
    clone.classList.add("fly-clone");
    clone.setAttribute("aria-hidden", "true");
    clone.querySelectorAll("[id]").forEach(function (n) { n.removeAttribute("id"); });
    clone.style.left = a.left + "px"; clone.style.top = a.top + "px";
    clone.style.width = a.width + "px"; clone.style.height = a.height + "px";
    document.body.appendChild(clone);
    var dx = b.left + b.width / 2 - (a.left + a.width / 2), dy = b.top + b.height / 2 - (a.top + a.height / 2);
    var anim = clone.animate([
      { transform: "translate(0,0) scale(1)", opacity: 1 },
      { transform: "translate(" + dx * 0.55 + "px," + (dy * 0.45 - 60) + "px) scale(0.55)", opacity: 1, offset: 0.6 },
      { transform: "translate(" + dx + "px," + dy + "px) scale(0.12)", opacity: 0 }
    ], { duration: 480, easing: "cubic-bezier(0.2, 0, 0, 1)" });
    anim.onfinish = function () { clone.remove(); bump(); };
  }

  /* ------------------------------------------------------------------ simulated QR (random modules: NOT a real or scannable KHQR) */
  function simulatedQr(seed) {
    var n = 29, cell = 10, s = seed || 7, out = [];
    function rnd() { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff; }
    function finder(x, y) {
      return '<rect x="' + x * cell + '" y="' + y * cell + '" width="70" height="70" fill="#09090B"/>' +
        '<rect x="' + (x * cell + 10) + '" y="' + (y * cell + 10) + '" width="50" height="50" fill="#FFFFFF"/>' +
        '<rect x="' + (x * cell + 20) + '" y="' + (y * cell + 20) + '" width="30" height="30" fill="#09090B"/>';
    }
    for (var y = 0; y < n; y++) {
      for (var x = 0; x < n; x++) {
        var inFinder = (x < 8 && y < 8) || (x > n - 9 && y < 8) || (x < 8 && y > n - 9);
        if (!inFinder && rnd() > 0.52) out.push('<rect x="' + x * cell + '" y="' + y * cell + '" width="' + cell + '" height="' + cell + '"/>');
      }
    }
    return '<svg viewBox="0 0 ' + n * cell + " " + n * cell + '" aria-hidden="true" focusable="false"><g fill="#09090B">' + out.join("") + "</g>" +
      finder(0, 0) + finder(n - 7, 0) + finder(0, n - 7) + "</svg>";
  }

  /* ------------------------------------------------------------------ page state */
  var states = [];
  var state = "default";
  function setState(s) {
    if (states.indexOf(s) < 0) s = states[0];
    state = s;
    document.body.dataset.state = s;
    document.querySelectorAll("[data-when]").forEach(function (el) { el.hidden = el.dataset.when.split(/\s+/).indexOf(s) < 0; });
    document.querySelectorAll("[data-unless]").forEach(function (el) { el.hidden = el.dataset.unless.split(/\s+/).indexOf(s) >= 0; });
    var sel = document.getElementById("proto-state");
    if (sel) sel.value = s;
    document.dispatchEvent(new CustomEvent("smcs:state", { detail: s }));
  }
  function syncUrl() {
    var p = new URLSearchParams(location.search);
    p.set("theme", prefs.theme); p.set("lang", root.lang); p.set("motion", prefs.motion);
    if (states.length > 1) p.set("state", state);
    history.replaceState(null, "", location.pathname + "?" + p.toString() + location.hash);
  }

  /* ------------------------------------------------------------------ controls */
  function controlsDialog() {
    function radios(name, values, current, keys) {
      return values.map(function (v, i) {
        return '<label class="check"><input type="radio" name="' + name + '" value="' + v + '"' + (v === current ? " checked" : "") + '><span data-i18n="' + keys[i] + '"></span></label>';
      }).join("");
    }
    var stateOptions = states.map(function (s) { return '<option value="' + s + '">' + s + "</option>"; }).join("");
    return '<button type="button" class="btn btn-secondary proto-controls-toggle no-print" data-open="proto-controls">' + icon("settings") + '<span data-i18n="proto.controls"></span></button>' +
      '<dialog id="proto-controls" class="proto-controls" aria-labelledby="proto-controls-title"><div class="dialog-head"><h2 id="proto-controls-title" data-i18n="proto.controls"></h2>' +
      '<button type="button" class="icon-btn" data-close data-i18n-attr="aria-label:proto.close">' + icon("x") + "</button></div><div class=\"dialog-body\">" +
      '<fieldset><legend data-i18n="proto.theme"></legend>' + radios("p-theme", ["light", "dark", "system"], prefs.theme, ["proto.light", "proto.dark", "proto.system"]) + "</fieldset>" +
      '<fieldset><legend data-i18n="proto.language"></legend>' + radios("p-lang", ["en", "km"], root.lang, ["lang.en", "lang.km"]) + "</fieldset>" +
      '<fieldset><legend data-i18n="proto.motion"></legend>' + radios("p-motion", ["system", "reduce", "full"], prefs.motion, ["proto.system", "proto.motion.reduce", "proto.motion.full"]) + "</fieldset>" +
      (states.length > 1 ? '<div class="field"><label for="proto-state" data-i18n="proto.state"></label><select id="proto-state" class="select">' + stateOptions + "</select></div>" : "") +
      "</div></dialog>";
  }
  function setLang(l) {
    root.lang = l === "km" ? "km" : "en";
    prefs.lang = root.lang;
    document.querySelectorAll('[data-action="lang"]').forEach(function (b) { b.setAttribute("lang", root.lang === "km" ? "en" : "km"); });
    translate();
    renderCartCount();
    document.dispatchEvent(new CustomEvent("smcs:lang", { detail: root.lang }));
  }
  function setTheme(th) {
    prefs.theme = th;
    applyTheme();
    document.querySelectorAll('[data-action="theme"] use').forEach(function (u) { u.setAttribute("href", effectiveTheme() === "dark" ? "#i-sun" : "#i-moon"); });
  }

  /* ------------------------------------------------------------------ dialogs */
  var lastTrigger = null;
  function openDialog(id, trigger) {
    var d = document.getElementById(id);
    if (!d || d.open) return;
    lastTrigger = trigger || document.activeElement;
    d.showModal();
    d.dispatchEvent(new CustomEvent("smcs:open"));
  }

  /* ------------------------------------------------------------------ hero reveal and parallax */
  function hero() {
    var h = document.querySelector(".hero");
    if (!h) return;
    var seen = false;
    try { seen = sessionStorage.getItem(KEY + "hero") === "1"; sessionStorage.setItem(KEY + "hero", "1"); } catch (e) { /* ignore */ }
    if (seen || reduced() || params.get("controls") === "0") { h.classList.add("revealed", "static"); }
    else { window.requestAnimationFrame(function () { window.requestAnimationFrame(function () { h.classList.add("revealed"); }); }); }
    var stage = h.querySelector(".hero-stage");
    if (!stage) return;
    var ticking = false;
    window.addEventListener("scroll", function () {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(function () {
        ticking = false;
        if (reduced() || window.innerWidth < 768) { stage.style.transform = ""; return; }
        var y = Math.min(24, window.scrollY * 0.06);
        stage.style.transform = "translateY(" + y + "px)";
      });
    }, { passive: true });
  }

  /* ------------------------------------------------------------------ init */
  function init() {
    var body = document.body;
    states = (body.dataset.states || "default").split(/\s+/);
    body.insertAdjacentHTML("afterbegin", sprite());
    document.querySelectorAll("[data-include]").forEach(function (el) {
      var fn = INCLUDES[el.dataset.include];
      if (fn) el.outerHTML = fn(el.dataset);
    });
    document.querySelectorAll("[data-products]").forEach(function (el) {
      el.innerHTML = el.dataset.products.split(/\s+/).map(productCard).join("");
    });
    document.querySelectorAll("[data-skeletons]").forEach(function (el) {
      var n = parseInt(el.dataset.skeletons, 10) || 4, h = "";
      for (var i = 0; i < n; i++) h += skeletonCard();
      el.innerHTML = h;
    });
    document.querySelectorAll("[data-qr]").forEach(function (el) { el.insertAdjacentHTML("afterbegin", simulatedQr(parseInt(el.dataset.qr, 10))); });
    document.querySelectorAll("a[data-screen]").forEach(function (a) { a.setAttribute("href", screenHref(a.dataset.screen)); });
    document.querySelectorAll("[data-icon]").forEach(function (el) { el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon, el.dataset.iconClass)); });
    body.insertAdjacentHTML("beforeend",
      '<div id="live-polite" class="sr-only" aria-live="polite"></div><div id="live-assertive" class="sr-only" aria-live="assertive"></div>' +
      '<div class="toast-region"></div>' + controlsDialog());

    var initial = params.get("state");
    setState(states.indexOf(initial) >= 0 ? initial : states[0]);
    translate();
    renderCartCount();
    hero();

    document.addEventListener("click", function (e) {
      var o = e.target.closest("[data-open]");
      if (o) { e.preventDefault(); openDialog(o.dataset.open, o); return; }
      var c = e.target.closest("[data-close]");
      if (c) { var d = c.closest("dialog"); if (d) d.close(c.dataset.close || ""); return; }
      var lang = e.target.closest('[data-action="lang"]');
      if (lang) { setLang(root.lang === "km" ? "en" : "km"); save("lang", root.lang); syncUrl(); return; }
      var th = e.target.closest('[data-action="theme"]');
      if (th) { setTheme(effectiveTheme() === "dark" ? "light" : "dark"); save("theme", prefs.theme); syncUrl(); return; }
      var w = e.target.closest("[data-wish]");
      if (w) {
        var on = w.getAttribute("aria-pressed") !== "true";
        w.setAttribute("aria-pressed", on ? "true" : "false");
        announce(t(on ? "wishlist.added" : "wishlist.removed"));
        return;
      }
      var st = e.target.closest("[data-set-state]");
      if (st) { setState(st.dataset.setState); syncUrl(); }
    });
    document.querySelectorAll("dialog").forEach(function (d) {
      d.addEventListener("click", function (e) {
        if (e.target === d && (d.classList.contains("sheet") || d.classList.contains("drawer") || d.id === "proto-controls")) d.close();
      });
      d.addEventListener("close", function () {
        if (lastTrigger && document.contains(lastTrigger)) lastTrigger.focus();
        lastTrigger = null;
      });
    });
    document.addEventListener("change", function (e) {
      var el = e.target;
      if (el.name === "p-theme") { setTheme(el.value); save("theme", el.value); syncUrl(); }
      else if (el.name === "p-lang") { setLang(el.value); save("lang", el.value); syncUrl(); }
      else if (el.name === "p-motion") { prefs.motion = el.value; applyMotion(); save("motion", el.value); syncUrl(); }
      else if (el.id === "proto-state") { setState(el.value); syncUrl(); }
    });
    var dlg = params.get("dialog");
    if (dlg) openDialog(dlg, null);
    root.dataset.ready = "1";
  }

  window.SMCS = {
    t: t, translate: translate, icon: icon, setState: setState, getState: function () { return state; },
    announce: announce, toast: toast, flyToCart: flyToCart, screenHref: screenHref, openDialog: openDialog,
    reduced: reduced, prefs: prefs, missing: missing, products: PRODUCTS, productCard: productCard
  };
  document.addEventListener("DOMContentLoaded", init);
})();
