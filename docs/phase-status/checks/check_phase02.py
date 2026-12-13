"""Phase 02 consistency checks for the SMCS design specification and static prototypes.

Usage:
    python -I docs/phase-status/checks/check_phase02.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL / SKIP) and exits 1 if any check fails.
Standard library only, plus PyYAML to read the OpenAPI contract.
"""
from __future__ import annotations

import re
import subprocess
import sys
from collections import deque
from pathlib import Path

import yaml

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"
DESIGN = DOCS / "design"
PROTO = DESIGN / "prototypes"
SHOTS = DESIGN / "screenshots"

SCREEN_ID = r"(?:SF|ST|POS|AD)-\d\d"
NAV_SET_FOR_PREFIX = {"SF": "storefront-global", "POS": "pos-global", "AD": "admin-global"}
NON_PERMISSION_ACCESS = {"public", "customer", "staff"}
REAL_BRANDS = re.compile(r"\b(apple|iphone|ipad|samsung|galaxy|xiaomi|redmi|oppo|vivo|huawei|honor|pixel|oneplus|realme|nokia|motorola|sony)\b", re.I)
LAYOUT_PROPS = re.compile(r"\b(width|height|top|left|right|bottom|margin[a-z-]*|padding[a-z-]*|inset)\s*:")

results: list[tuple[str, str, str, str]] = []


def record(cid: str, name: str, problems: list[str] | None, detail: str = "", skip: str | None = None) -> None:
    if skip is not None:
        results.append((cid, "SKIP", name, skip))
    elif problems:
        shown = "; ".join(problems[:12]) + (f"; … {len(problems) - 12} more" if len(problems) > 12 else "")
        results.append((cid, "FAIL", name, shown))
    else:
        results.append((cid, "PASS", name, detail))


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(text: str, heading_regex: str) -> str:
    m = re.search(heading_regex, text, re.M)
    if not m:
        return ""
    level = len(m.group(0)) - len(m.group(0).lstrip("#"))
    rest = text[m.end():]
    n = re.search(r"^#{1,%d} " % level, rest, re.M)
    return rest[: n.start()] if n else rest


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split(" | ")]


def ticks(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


# --------------------------------------------------------------------------- D01 deliverables
REQUIRED = [DESIGN / f"{n}.md" for n in ("design-system", "screen-map", "journeys", "motion-spec", "accessibility", "asset-register")]
REQUIRED += [DESIGN / "tokens" / "tokens.json", DESIGN / "tokens" / "build_tokens.py", DESIGN / "tokens" / "contrast.md",
             DESIGN / "brand" / "mark.svg", DESIGN / "brand" / "logo-concept.svg", PROTO / "index.html", PROTO / "screens.html"]
record("D01", "Phase 02 deliverables exist", [str(p.relative_to(ROOT)) for p in REQUIRED if not p.is_file()], f"{len(REQUIRED)} files")

ds = read(DESIGN / "design-system.md")
sm = read(DESIGN / "screen-map.md")

# --------------------------------------------------------------------------- D02 brand pending approval
probs = []
if not re.search(r"pending (owner )?approval", ds, re.I):
    probs.append("design-system.md does not say the brand is pending approval")
for svg in ("mark.svg", "logo-concept.svg"):
    t = read(DESIGN / "brand" / svg)
    if svg == "logo-concept.svg" and "NOT APPROVED" not in t:
        probs.append(f"brand/{svg} lacks the NOT APPROVED label")
if "idx.pending" not in read(PROTO / "index.html"):
    probs.append("prototype index lacks the pending-approval banner")
record("D02", "Brand is marked pending approval", probs)

# --------------------------------------------------------------------------- parse screen map
screens: dict[str, dict] = {}
hier: dict[str, str] = {}
dupes = []
for line in sm.splitlines():
    if not re.match(r"^\| %s \|" % SCREEN_ID, line):
        continue
    c = cells(line)
    if len(c) == 10:
        if c[0] in screens:
            dupes.append(c[0])
        screens[c[0]] = dict(zip(("id", "route", "name", "access", "nav", "loads", "actions", "states", "exits", "proto"), c))
    elif len(c) == 2:
        hier[c[0]] = c[1]
    else:
        dupes.append(f"{c[0]} has {len(c)} cells")
nav_sets = {}
for line in section(sm, r"^## 2 ").splitlines():
    c = cells(line) if line.startswith("|") else []
    if len(c) == 3 and c[0].endswith("-global"):
        nav_sets[c[0]] = re.findall(SCREEN_ID, c[2])
m = re.search(r"Entry points: (.+)", sm)
entries = re.findall(SCREEN_ID, m.group(1)) if m else []
counts = {p: sum(1 for s in screens if s.startswith(p + "-")) for p in ("SF", "ST", "POS", "AD")}
probs = list(dupes)
if not entries:
    probs.append("no entry points in §2")
if set(nav_sets) != set(NAV_SET_FOR_PREFIX.values()):
    probs.append(f"nav sets found: {sorted(nav_sets)}")
for p, n in counts.items():
    if n == 0:
        probs.append(f"no {p} screens")
record("D03", "Screen inventory parses (unique IDs, fixed columns, nav sets, entry points)", probs,
       f"{len(screens)} screens: " + ", ".join(f"{p} {n}" for p, n in counts.items()))

# --------------------------------------------------------------------------- D04 operations exist in contract
spec = yaml.safe_load(read(DOCS / "api" / "openapi.yaml"))
ops = {op["operationId"] for path in spec["paths"].values() for k, op in path.items() if isinstance(op, dict) and "operationId" in op}
probs, used = [], set()
for s in screens.values():
    for col in ("loads", "actions"):
        for op in ticks(s[col]):
            used.add(op)
            if op not in ops:
                probs.append(f"{s['id']} {col}: {op}")
global_ops = [t for t in ticks(section(sm, r"^## 2 ")) if re.fullmatch(r"[a-z][A-Za-z]+", t)]
probs += [f"§2 global: {op}" for op in global_ops if op not in ops]
record("D04", "Every screen operation exists in openapi.yaml", probs, f"{len(used | set(global_ops))} distinct operations used of {len(ops)}")

# --------------------------------------------------------------------------- D05 exits resolve
probs = []
for s in screens.values():
    for x in re.findall(SCREEN_ID, s["exits"]):
        if x not in screens:
            probs.append(f"{s['id']} → {x}")
for name, targets in nav_sets.items():
    probs += [f"{name} → {x}" for x in targets if x not in screens]
probs += [f"entry {x}" for x in entries if x not in screens]
record("D05", "Every exit, nav target and entry point is a real screen", probs)


# --------------------------------------------------------------------------- D06 reachability, D07 dead ends
def out_edges(s: dict) -> set[str]:
    edges = set(re.findall(SCREEN_ID, s["exits"]))
    if s["nav"] == "global":
        edges |= set(nav_sets.get(NAV_SET_FOR_PREFIX.get(s["id"].split("-")[0], ""), []))
    return edges


seen, queue = set(entries), deque(entries)
while queue:
    cur = queue.popleft()
    for nxt in out_edges(screens.get(cur, {"id": cur, "exits": "", "nav": ""})):
        if nxt not in seen:
            seen.add(nxt)
            queue.append(nxt)
record("D06", "Every screen is reachable from an entry point", sorted(set(screens) - seen), f"{len(seen & set(screens))} reachable")
dead = [s["id"] for s in screens.values() if not out_edges(s)]
record("D07", "No dead ends: every screen has an exit or global navigation", dead)

# --------------------------------------------------------------------------- D08 states
probs = []
for s in screens.values():
    st = s["states"].lower()
    if ticks(s["loads"]) and not ("loading" in st and "error" in st):
        probs.append(f"{s['id']} loads data but lacks loading/error")
    if not ticks(s["loads"]) and ticks(s["actions"]) and "error" not in st:
        probs.append(f"{s['id']} submits but lacks error")
record("D08", "Data screens design loading and error; action screens design error", probs)

# --------------------------------------------------------------------------- D09 access keys
perm_keys = set(re.findall(r"`([a-z_]+\.[a-z_]+)`", read(DOCS / "business" / "role-matrix.md")))
probs = []
for s in screens.values():
    for tok in [t.strip() for t in re.sub(r"\([^)]*\)", "", s["access"]).split(",")]:
        if tok and tok not in NON_PERMISSION_ACCESS and tok not in perm_keys:
            probs.append(f"{s['id']}: {tok}")
record("D09", "Access column uses permission keys from role-matrix.md", probs, f"{len(perm_keys)} keys known")

# --------------------------------------------------------------------------- D10 requirement coverage
cov = section(sm, r"^## 7 ")
listed = set(re.findall(SCREEN_ID, cov))
probs = [f"§7 names unknown {x}" for x in sorted(listed - set(screens))]
probs += [f"{x} not in §7" for x in sorted(set(screens) - listed)]
record("D10", "Requirement coverage table names every screen", probs)

# --------------------------------------------------------------------------- D11 component hierarchy
comp_ids = set(re.findall(r"^\| (C\d\d) \|", ds, re.M))
probs = [f"{x} has no hierarchy row" for x in sorted(set(screens) - set(hier))]
for sid, h in hier.items():
    refs = set(re.findall(r"\bC\d\d\b", h))
    if not refs:
        probs.append(f"{sid} hierarchy names no component")
    probs += [f"{sid}: unknown {c}" for c in sorted(refs - comp_ids)]
record("D11", "Every screen has a component hierarchy using inventory IDs", probs, f"{len(comp_ids)} components, {len(hier)} rows")

# --------------------------------------------------------------------------- D12 tokens
r = subprocess.run([sys.executable, "-I", str(DESIGN / "tokens" / "build_tokens.py"), "--check"], capture_output=True, text=True, encoding="utf-8")
record("D12", "Tokens are current and every contrast pair passes (build_tokens.py --check)",
       None if r.returncode == 0 else [(r.stdout + r.stderr).strip()[-300:]], (r.stdout.strip().splitlines() or [""])[-1])

# --------------------------------------------------------------------------- prototype files
pages = sorted(PROTO.glob("*.html"))
proto_js = read(PROTO / "assets" / "proto.js")
html = {p.name: read(p) for p in pages}


def page_states(name: str) -> set[str]:
    m = re.search(r'<body[^>]*data-states="([^"]*)"', html.get(name, ""))
    return set(m.group(1).split()) if m else set()


def resolve_href(base: Path, href: str) -> list[str]:
    """Problems with a relative link: missing file, unknown anchor, dialog or state."""
    if re.match(r"^(https?:|mailto:|tel:|javascript:|#$)", href):
        return []
    path, _, frag = href.partition("#")
    path, _, query = path.partition("?")
    target = (base / path).resolve() if path else None
    if path and not target.exists():
        return [f"missing {href}"]
    out = []
    name = target.name if target else None
    text = html.get(name, "") if name else ""
    if frag and name in html and not re.search(r'id="%s"' % re.escape(frag), text):
        out.append(f"no #{frag} in {name}")
    for k, v in re.findall(r"(dialog|state)=([\w-]+)", query):
        if k == "dialog" and not re.search(r'<dialog id="%s"' % re.escape(v), text):
            out.append(f"no dialog {v} in {name}")
        if k == "state" and v not in page_states(name):
            out.append(f"no state {v} in {name}")
    return out


# --------------------------------------------------------------------------- D13 prototype links
probs, n_links = [], 0
for name, text in html.items():
    for href in re.findall(r'href="([^"]+)"', text):
        if href.startswith("http") or "'" in href or "+" in href:  # skip hrefs built in inline scripts
            continue
        n_links += 1
        probs += [f"{name}: {p}" for p in resolve_href(PROTO, href)]
    for sid in re.findall(r'data-screen="([^"]+)"', text):
        if sid not in screens:
            probs.append(f"{name}: data-screen {sid}")
    m = re.search(r'<body[^>]*data-screen-id="([^"]*)"', text)
    if m and m.group(1) and m.group(1) not in screens:
        probs.append(f"{name}: body screen {m.group(1)}")
proto_map = dict(re.findall(r'"(%s)": "([^"]+)"' % SCREEN_ID, proto_js[proto_js.find("var PROTO"): proto_js.find("function screenHref")]))
for sid, href in proto_map.items():
    if sid not in screens:
        probs.append(f"PROTO map: unknown {sid}")
    probs += [f"PROTO {sid}: {p}" for p in resolve_href(PROTO, href)]
for sid in re.findall(r'screenHref\("([^"]+)"\)', proto_js):
    if sid not in screens:
        probs.append(f"proto.js screenHref {sid}")
for s in screens.values():
    m = re.search(r"\]\(([^)]+)\)", s["proto"])
    if m:
        probs += [f"{s['id']} Proto: {p}" for p in resolve_href(DESIGN, m.group(1))]
with_proto = sum(1 for s in screens.values() if "](" in s["proto"])
record("D13", "Prototype links, anchors, dialogs, states and screen IDs resolve", probs,
       f"{len(pages)} pages, {n_links} links, {len(proto_map)} mapped screens, {with_proto} screens with a prototype; the rest open in screens.html")

# --------------------------------------------------------------------------- D14 i18n
i18n = read(PROTO / "assets" / "i18n.js")
a_en, a_km = i18n.find("Object.assign(window.SMCS_I18N.en"), i18n.find("Object.assign(window.SMCS_I18N.km")
b_en, b_km = i18n.find("\n  en: {"), i18n.find("\n  km: {")
pair = re.compile(r'"([\w.-]+)":\s*"((?:[^"\\]|\\.)*)"')
en = dict(pair.findall(i18n[b_en:b_km] + (i18n[a_en:a_km] if a_en > 0 else "")))
km = dict(pair.findall(i18n[b_km:(a_en if a_en > 0 else len(i18n))] + (i18n[a_km:] if a_km > 0 else "")))
used_keys = set()
for text in list(html.values()) + [proto_js]:
    used_keys |= set(re.findall(r'data-i18n="([\w.-]+)"', text))
    for attr in re.findall(r'data-i18n-attr="([^"]+)"', text):
        used_keys |= {kv.split(":", 1)[1] for kv in attr.split(";") if ":" in kv}
    used_keys |= set(re.findall(r'"t:([\w.-]+)"', text))
    used_keys |= {k for k in re.findall(r'\bt\("([\w.-]+)"', text) if not k.endswith(".")}  # "prefix." + var is checked by the browser run
    used_keys |= {k for k in re.findall(r'"([a-z]+(?:\.[a-z0-9]+)+)"', text) if k in en or k in km}
for nav_key in re.findall(r'(?:navLink|item|a)\([^)]*?"((?:nav|ad)\.[\w.]+)"', proto_js):
    used_keys.add(nav_key)
probs = [f"en lacks {k}" for k in sorted(used_keys - set(en))] + [f"km lacks {k}" for k in sorted(used_keys - set(km))]
probs += [f"only in en: {k}" for k in sorted(set(en) - set(km))] + [f"only in km: {k}" for k in sorted(set(km) - set(en))]
for k in sorted(set(en) & set(km)):
    if set(re.findall(r"\{(\w+)\}", en[k])) != set(re.findall(r"\{(\w+)\}", km[k])):
        probs.append(f"placeholders differ: {k}")
record("D14", "Every prototype string exists in English and Khmer with matching placeholders", probs,
       f"{len(en)} keys per language, {len(used_keys)} referenced statically")

# --------------------------------------------------------------------------- D15 simulated content and licensing
probs = []
banner_includes = {"proto-banner"} | {m for m, body in re.findall(r'"([\w-]+)": function \(d\) \{(.{0,160})', proto_js, re.S)
                                       if 'INCLUDES["proto-banner"]' in body}
for name, text in html.items():
    used = {m for m, attrs in re.findall(r'<div data-include="([\w-]+)"([^>]*)>', text) if 'data-banner="0"' not in attrs}
    if not (used & banner_includes):
        probs.append(f"{name}: no prototype banner")
    for m in REAL_BRANDS.finditer(re.sub(r"<!--.*?-->", "", text, flags=re.S)):
        probs.append(f"{name}: real brand name '{m.group(0)}'")
    if re.search(r'<img[^>]+src="https?:', text) or re.search(r"url\(\s*['\"]?https?:", text):
        probs.append(f"{name}: remote image")
for asset in ("proto.js", "i18n.js", "proto.css"):
    t = read(PROTO / "assets" / asset)
    probs += [f"{asset}: real brand name '{m.group(0)}'" for m in REAL_BRANDS.finditer(t)]
    if re.search(r"url\(\s*['\"]?https?:", t):
        probs.append(f"{asset}: remote image")
reg = read(DESIGN / "asset-register.md")
local_imgs = {Path(src).name for text in html.values() for src in re.findall(r'<img[^>]+src="([^"]+)"', text)}
probs += [f"{img} used but not in asset-register.md" for img in sorted(local_imgs) if img not in reg]
record("D15", "Prototypes label simulated content, use fictional brands and only registered local images", probs,
       f"banner includes: {', '.join(sorted(banner_includes))}")

# --------------------------------------------------------------------------- D16 motion
css = read(PROTO / "assets" / "proto.css")
tokens_css = read(PROTO / "assets" / "tokens.css")
probs = []
for name, body in re.findall(r"@keyframes ([\w-]+)\s*\{(.*?)\}\s*\}", css, re.S):
    if LAYOUT_PROPS.search(body):
        probs.append(f"@keyframes {name} animates a layout property")
if '[data-motion="reduce"]' not in tokens_css or "prefers-reduced-motion: reduce" not in tokens_css:
    probs.append("tokens.css lacks the reduced-motion overrides")
for fn in ("flyToCart", "hero"):  # hero() holds the reveal and the parallax
    body = proto_js[proto_js.find("function " + fn):][:1200]
    if "reduced()" not in body:
        probs.append(f"proto.js {fn} does not check reduced motion")
ms = read(DESIGN / "motion-spec.md")
for need in ("Reduced motion", "Performance budget", "3D", "POS", "admin"):
    if need.lower() not in ms.lower():
        probs.append(f"motion-spec.md lacks '{need}'")
record("D16", "Motion uses transform/opacity/paint only and honours reduced motion", probs)

# --------------------------------------------------------------------------- D17 accessibility review recorded
acc = read(DESIGN / "accessibility.md")
probs = []
if "PLACEHOLDER" in acc:
    probs.append("accessibility.md still has a placeholder")
if not re.search(r"^## 8 ", acc, re.M):
    probs.append("accessibility.md has no §8 review results")
record("D17", "Accessibility review results are recorded", probs)

# --------------------------------------------------------------------------- D18 screenshots
readme = SHOTS / "README.md"
if not readme.is_file():
    record("D18", "Screenshots exist and match their index", ["docs/design/screenshots/README.md missing"])
else:
    listed_imgs = re.findall(r"\(([^)]+\.(?:jpe?g|png))\)", read(readme))
    probs = [f"missing {f}" for f in listed_imgs if not (SHOTS / f).is_file() or (SHOTS / f).stat().st_size == 0]
    on_disk = {p.name for p in SHOTS.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")}
    probs += [f"not indexed {f}" for f in sorted(on_disk - {Path(f).name for f in listed_imgs})]
    widths = {w for w in ("320", "390", "768", "1024", "1440") if any(f"-{w}" in f for f in listed_imgs)}
    if len(widths) < 5:
        probs.append(f"widths covered: {sorted(widths)}")
    if not any("-km-" in f for f in listed_imgs) or not any("-dark" in f for f in listed_imgs):
        probs.append("no Khmer or dark-theme screenshots")
    record("D18", "Screenshots exist and match their index", probs, f"{len(listed_imgs)} images")

# --------------------------------------------------------------------------- report
for cid, status, name, detail in results:
    print(f"{status} {cid} {name}" + (f" — {detail}" if detail else ""))
failed = sum(1 for r in results if r[1] == "FAIL")
skipped = sum(1 for r in results if r[1] == "SKIP")
print(f"\n{len(results) - failed - skipped} passed, {failed} failed, {skipped} skipped")
sys.exit(1 if failed else 0)
