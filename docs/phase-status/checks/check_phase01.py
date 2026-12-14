"""Phase 01 consistency checks for the SMCS architecture and API design documents.

Usage:
    python -I docs/phase-status/checks/check_phase01.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL / SKIP) and exits 1 if any check fails.
Requires PyYAML. openapi-spec-validator is used when installed, otherwise that check is SKIP.
"""
from __future__ import annotations

import datetime as _dt
import re
import sys
from pathlib import Path

import yaml

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"
ARCH = DOCS / "architecture"
API = DOCS / "api"
BUS = DOCS / "business"
PHASE = DOCS / "phase-status"

MODULES = (
    "core audit storeconfig locations accounts catalog pricing inventory purchasing payments "
    "carts orders fulfillment pos returns warranty notifications"
).split()
TABLE_TOKEN = re.compile(r"`((?:%s)_[a-z0-9_]+)`" % "|".join(MODULES))
METHODS = ("get", "put", "post", "patch", "delete")
JOB_ONLY_TRANSACTIONS = {"T05"}  # run by the expiry job, no HTTP operation
# Column names that look like table names because they start with a module prefix.
KNOWN_COLUMNS = {"fulfillment_status", "fulfillment_method"}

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
    """Text from the heading matching heading_regex to the next heading of the same level."""
    m = re.search(heading_regex, text, re.M)
    if not m:
        return ""
    level = len(m.group(0)) - len(m.group(0).lstrip("#"))
    rest = text[m.end():]
    nxt = re.search(r"^#{1,%d} " % level, rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def walk(node, path="$"):
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]")


def slug(heading: str) -> str:
    h = heading.strip().lower().replace("`", "")
    h = re.sub(r"<[^>]+>", "", h)
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")


def anchors_of(text: str) -> set[str]:
    out: set[str] = set()
    seen: dict[str, int] = {}
    fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            base = slug(m.group(2))
            n = seen.get(base, 0)
            out.add(base if n == 0 else f"{base}-{n}")
            seen[base] = n + 1
    return out


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


# --------------------------------------------------------------------------- load inputs
files = {
    "openapi": API / "openapi.yaml",
    "api_readme": API / "README.md",
    "modules": ARCH / "modules.md",
    "data_model": ARCH / "data-model.md",
    "transactions": ARCH / "transactions.md",
    "sequences": ARCH / "sequences.md",
    "states": ARCH / "state-machines.md",
    "role_matrix": BUS / "role-matrix.md",
    "decisions": BUS / "decision-register.md",
    "requirements": BUS / "requirements.md",
    "phase01": PHASE / "phase-01.md",
}
missing = [str(p.relative_to(ROOT)) for p in files.values() if not p.exists()]
record("C00", "Required documents exist", missing, f"{len(files)} files")
if missing:
    for r in results:
        print(" ".join(r))
    sys.exit(1)

T = {k: read(p) for k, p in files.items()}

# --------------------------------------------------------------------------- C01 YAML parses
spec = None
try:
    spec = yaml.safe_load(T["openapi"])
    probs = [] if str(spec.get("openapi", "")).startswith("3.1") else [f"openapi version is {spec.get('openapi')!r}"]
    record("C01", "openapi.yaml parses as YAML, OpenAPI 3.1", probs, f"{len(T['openapi'].splitlines())} lines")
except yaml.YAMLError as exc:  # pragma: no cover - reported, then stop
    record("C01", "openapi.yaml parses as YAML, OpenAPI 3.1", [str(exc).splitlines()[0]])
    for r in results:
        print(" ".join(r))
    sys.exit(1)

# --------------------------------------------------------------------------- C02 YAML hazards
probs = []
for p, node in walk(spec):
    if isinstance(node, dict):
        for k, v in node.items():
            if not isinstance(k, str):
                probs.append(f"{p}: non-string key {k!r}")
            elif " " in k and v is None:
                probs.append(f"{p}: key {k!r} with null value (unquoted comma in flow mapping?)")
    if isinstance(node, (_dt.date, _dt.datetime)):
        probs.append(f"{p}: YAML date/time object (quote it)")
    if p.endswith(".enum") and isinstance(node, list):
        if any(isinstance(x, bool) for x in node):
            probs.append(f"{p}: boolean in enum (YAML 1.1 yes/no/on/off?)")
record("C02", "No YAML parsing hazards (flow commas, dates, booleans in enums)", probs)

# --------------------------------------------------------------------------- operations
paths = spec.get("paths", {})
ops = []  # (path, method, op, path_item)
for pth, item in paths.items():
    for m in METHODS:
        if m in item:
            ops.append((pth, m, item[m], item))
op_by_id = {o.get("operationId"): (pth, m, o) for pth, m, o, _ in ops}


def resolve(ref: str):
    if not ref.startswith("#/"):
        raise KeyError(ref)
    node = spec
    for part in ref[2:].split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def params_of(op, item):
    out = []
    for prm in list(item.get("parameters", [])) + list(op.get("parameters", [])):
        out.append(resolve(prm["$ref"]) if "$ref" in prm else prm)
    return out


def raw_param_refs(op, item):
    return [p.get("$ref") for p in list(item.get("parameters", [])) + list(op.get("parameters", [])) if "$ref" in p]


# C03 operation hygiene
declared_tags = {t["name"] for t in spec.get("tags", [])}
probs = []
seen_ids: dict[str, str] = {}
for pth, m, o, _ in ops:
    where = f"{m.upper()} {pth}"
    oid = o.get("operationId")
    if not oid:
        probs.append(f"{where}: no operationId")
    elif oid in seen_ids:
        probs.append(f"{where}: duplicate operationId {oid} (also {seen_ids[oid]})")
    else:
        seen_ids[oid] = where
    if not o.get("tags") or any(t not in declared_tags for t in o.get("tags", [])):
        probs.append(f"{where}: missing or undeclared tag")
    if not o.get("summary"):
        probs.append(f"{where}: no summary")
    codes = [str(c) for c in o.get("responses", {})]
    if not any(c.startswith(("2", "3")) for c in codes):
        probs.append(f"{where}: no success response")
    if m in ("post", "put", "patch", "delete") and not pth.startswith("/webhooks/"):
        sec = o.get("security", spec.get("security"))
        if not sec or any("csrf" not in alt for alt in sec):
            probs.append(f"{where}: unsafe method without csrf in every security alternative")
record("C03", "Operations: unique operationId, tags, summary, success response, CSRF on unsafe methods", probs, f"{len(ops)} operations on {len(paths)} paths")

# C04 refs resolve
probs = []
ref_count = 0
for p, node in walk(spec):
    if isinstance(node, dict) and "$ref" in node:
        ref_count += 1
        try:
            resolve(node["$ref"])
        except (KeyError, TypeError):
            probs.append(f"{p}: unresolved {node['$ref']}")
record("C04", "All $ref targets resolve", probs, f"{ref_count} refs")

# C05 path parameters
probs = []
for pth, m, o, item in ops:
    names = set(re.findall(r"{([^}]+)}", pth))
    declared = {p["name"] for p in params_of(o, item) if p.get("in") == "path"}
    if names != declared:
        probs.append(f"{m.upper()} {pth}: template {sorted(names)} vs declared {sorted(declared)}")
    for p in params_of(o, item):
        if p.get("in") == "path" and p.get("required") is not True:
            probs.append(f"{m.upper()} {pth}: path parameter {p['name']} not required")
record("C05", "Path templates and path parameters agree", probs)

# C06 idempotency header
IDEM = "#/components/parameters/IdempotencyKey"
probs = []
idem_ops = 0
for pth, m, o, item in ops:
    has_scope = "x-idempotency-scope" in o
    has_header = IDEM in raw_param_refs(o, item)
    idem_ops += has_scope
    if has_scope != has_header:
        probs.append(f"{m.upper()} {pth}: x-idempotency-scope={has_scope} but Idempotency-Key header={has_header}")
record("C06", "Idempotent operations require the Idempotency-Key header (and only they)", probs, f"{idem_ops} idempotent operations")

# C07 scopes vs transactions.md section 3
sec3 = section(T["transactions"], r"^## 3 Idempotency")
table_scopes: set[str] = set()
for line in sec3.splitlines():
    if not line.startswith("| `"):
        continue
    cells = [c.strip() for c in line.strip("|").split("|")]
    names = re.findall(r"`([^`]+)`", cells[0])
    for n in names:
        if n.endswith(".*"):
            table_scopes.update(x for x in re.findall(r"`([^`]+)`", cells[1]) if x.startswith(n[:-1]))
        elif not n.startswith("webhook."):
            table_scopes.add(n)
op_scopes = {o["x-idempotency-scope"] for _, _, o, _ in ops if "x-idempotency-scope" in o}
probs = [f"scope {s} used in OpenAPI but not in transactions.md §3" for s in sorted(op_scopes - table_scopes)]
probs += [f"scope {s} in transactions.md §3 but no operation uses it" for s in sorted(table_scopes - op_scopes)]
record("C07", "Idempotency scopes match transactions.md §3", probs, f"{len(op_scopes)} scopes")

# C08 transaction IDs
sec5 = section(T["transactions"], r"^## 5 Transaction catalogue")
tx_ids = set(re.findall(r"^\| (T\d\d) \|", sec5, re.M))
used_tx = set()
probs = []
for pth, m, o, _ in ops:
    for t in o.get("x-transaction", []):
        used_tx.add(t)
        if t not in tx_ids:
            probs.append(f"{m.upper()} {pth}: unknown transaction {t}")
unused = tx_ids - used_tx - JOB_ONLY_TRANSACTIONS
probs += [f"transaction {t} has no API operation and is not job-only" for t in sorted(unused)]
record("C08", "x-transaction IDs exist; every transaction is reachable (API or job)", probs, f"{len(tx_ids)} transactions, job-only {sorted(JOB_ONLY_TRANSACTIONS)}")

# C09 permission keys
perm_keys = set(re.findall(r"`([a-z_]+\.[a-z_]+)`", T["role_matrix"]))
probs = []
for pth, m, o, _ in ops:
    for k in o.get("x-permission", []):
        if k not in perm_keys:
            probs.append(f"{m.upper()} {pth}: unknown permission {k}")
staff_ops = [o for p, _, o, _ in ops if p.startswith(("/admin/", "/pos/"))]
probs += [f"{o['operationId']}: staff operation without x-permission" for o in staff_ops if not o.get("x-permission")]
record("C09", "x-permission keys exist in role-matrix.md; every staff operation declares one", probs, f"{len(staff_ops)} staff operations")

# C10 error codes
err_sec = section(T["api_readme"], r"^## Errors")
readme_codes = dict(re.findall(r"^\| `([A-Z_]+)` \| (\d{3}) \|", err_sec, re.M))
problem_enum = set(spec["components"]["schemas"]["Problem"]["properties"]["code"]["enum"])
probs = []
if problem_enum != set(readme_codes):
    probs.append(f"Problem.code enum vs README differ: {sorted(problem_enum ^ set(readme_codes))}")
for pth, m, o, _ in ops:
    for c in o.get("x-error-codes", []):
        if c not in readme_codes:
            probs.append(f"{m.upper()} {pth}: unknown error code {c}")
for name in ("sequences", "states", "transactions", "data_model", "api_readme"):
    for status, code in re.findall(r"\b([45]\d\d) ([A-Z][A-Z_]{3,})\b", T[name]):
        if code in readme_codes and readme_codes[code] != status:
            probs.append(f"{files[name].name}: {status} {code} but README says {readme_codes[code]}")
        elif code not in readme_codes and code not in {"CHECK"}:
            probs.append(f"{files[name].name}: unknown error code {status} {code}")
record("C10", "Error codes consistent across README, Problem schema, operations and architecture docs", probs, f"{len(readme_codes)} codes")

# C11 decisions
decision_ids = set(re.findall(r"^\| (D-\d\d) \|", T["decisions"], re.M))
probs = []
for pth, m, o, _ in ops:
    d = o.get("x-decision")
    if d and d not in decision_ids:
        probs.append(f"{m.upper()} {pth}: unknown decision {d}")
for f in sorted(ARCH.rglob("*.md")) + [API / "README.md"]:
    for d in set(re.findall(r"\bD-\d\d\b", read(f))):
        if d not in decision_ids:
            probs.append(f"{f.relative_to(ROOT)}: unknown decision {d}")
record("C11", "Decision IDs referenced in design docs exist", probs, f"{len(decision_ids)} decisions in register")

# C12 state machines vs OpenAPI enums
schemas = spec["components"]["schemas"]
states_text = T["states"]
sections: dict[str, str] = {}
for m in re.finditer(r"^## (\d+) (.+)$", states_text, re.M):
    sections[m.group(1)] = section(states_text, r"^## %s %s$" % (m.group(1), re.escape(m.group(2))))
diagram_map = {"1": "OrderStatus", "2": "FulfillmentStatus", "3": "ReservationStatus", "4": "UnitStatus",
               "5": "AttemptStatus", "7": "RefundStatus", "11": "ReturnStatus"}
probs = []
for num, schema_name in diagram_map.items():
    body = sections.get(num, "")
    block = re.search(r"```mermaid\s*\nstateDiagram-v2\n(.*?)```", body, re.S)
    if not block:
        probs.append(f"§{num}: no state diagram")
        continue
    states = set()
    for a, b in re.findall(r"^\s*(\[\*\]|[A-Z_]+)\s*-->\s*(\[\*\]|[A-Z_]+)", block.group(1), re.M):
        states.update({a, b})
    states.discard("[*]")
    enum = set(schemas[schema_name]["enum"])
    if states != enum:
        probs.append(f"§{num} diagram vs {schema_name}: only in diagram {sorted(states - enum)}, only in enum {sorted(enum - states)}")
intent_states = set(re.findall(r"^\| `([A-Z_]+)` \|", sections.get("6", ""), re.M))
if intent_states != set(schemas["PaymentStatus"]["enum"]):
    probs.append(f"§6 table vs PaymentStatus differ: {sorted(intent_states ^ set(schemas['PaymentStatus']['enum']))}")
po_states = set()
for line in sections.get("10", "").splitlines():
    if line.startswith("| ") and "→" in line:
        po_states.update(re.findall(r"`([A-Z_]+)`", line.split("|")[1]))
if po_states != set(schemas["PurchaseOrderStatus"]["enum"]):
    probs.append(f"§10 table vs PurchaseOrderStatus differ: {sorted(po_states ^ set(schemas['PurchaseOrderStatus']['enum']))}")
unit_table = set(re.findall(r"^\| `([A-Z_]+)` \|", section(states_text, r"^## 4 Inventory unit$"), re.M))
if unit_table != set(schemas["UnitStatus"]["enum"]):
    probs.append(f"§4 status table vs UnitStatus differ: {sorted(unit_table ^ set(schemas['UnitStatus']['enum']))}")
record("C12", "State diagrams and status tables match OpenAPI status enums", probs, f"{len(diagram_map) + 3} comparisons")

# C13 table ownership and references
owned: dict[str, str] = {}
for m in re.finditer(r"^### 2\.\d+ (\w+) \(layer \d\)(.*?)(?=^### |^## )", T["modules"], re.S | re.M):
    mod, body = m.group(1), m.group(2)
    own_line = re.search(r"^\| Owns \|(.*)$", body, re.M)
    for t in TABLE_TOKEN.findall(own_line.group(1)) if own_line else []:
        owned[t] = mod
dm_tables = dict(re.findall(r"^#### ([a-z_0-9]+) · (.+)$", T["data_model"], re.M))
probs = []
probs += [f"{t}: owned in modules.md but not in data-model.md" for t in sorted(set(owned) - set(dm_tables))]
probs += [f"{t}: in data-model.md but no owner in modules.md" for t in sorted(set(dm_tables) - set(owned))]
probs += [f"{t}: owned by {mod} but named for another module" for t, mod in owned.items() if not t.startswith(mod + "_")]
ref_files = [p for p in ARCH.rglob("*.md")] + [API / "README.md", files["phase01"]]
for f in ref_files:
    for t in set(TABLE_TOKEN.findall(read(f))) - KNOWN_COLUMNS:
        if t not in dm_tables:
            probs.append(f"{f.relative_to(ROOT)}: references unknown table {t}")
for t in set(re.findall(r"\bFK ([a-z]+_[a-z0-9_]+)", T["data_model"])):
    if t not in dm_tables:
        probs.append(f"data-model.md: FK to unknown table {t}")
record("C13", "Tables: modules.md ownership = data-model.md dictionary; all references resolve", probs, f"{len(dm_tables)} tables")

# C14 deletion policy on every table
probs = [f"{t}: heading lacks a deletion policy code" for t, rest in dm_tables.items() if not re.match(r"(AO|WO|R|C|P)\b", rest)]
record("C14", "Every table declares a deletion policy (AO/WO/R/C/P)", probs)

# C15 cross-module FK graph acyclic (explicitly named FK targets)
edges: set[tuple[str, str]] = set()
heads = list(re.finditer(r"^#### ([a-z_0-9]+) · .*$", T["data_model"], re.M))
for i, h in enumerate(heads):
    end = heads[i + 1].start() if i + 1 < len(heads) else len(T["data_model"])
    body = T["data_model"][h.end():end]
    body = body.split("\n## ")[0]
    src = h.group(1).split("_")[0]
    for tgt in re.findall(r"\bFK ([a-z]+)_[a-z0-9_]+", body):
        if tgt != src:
            edges.add((src, tgt))
graph: dict[str, set[str]] = {}
for a, b in edges:
    graph.setdefault(a, set()).add(b)
cycle: list[str] = []
state: dict[str, int] = {}


def dfs(n: str, stack: list[str]) -> bool:
    state[n] = 1
    stack.append(n)
    for nb in sorted(graph.get(n, ())):
        if state.get(nb) == 1:
            cycle.extend(stack[stack.index(nb):] + [nb])
            return True
        if state.get(nb) is None and dfs(nb, stack):
            return True
    stack.pop()
    state[n] = 2
    return False


for node in sorted(graph):
    if state.get(node) is None and dfs(node, []):
        break
record("C15", "Cross-module foreign-key graph is acyclic (named FK targets)", [" → ".join(cycle)] if cycle else [], f"{len(edges)} module edges")

# C16 links and anchors
probs = []
link_count = 0
md_files = sorted(ARCH.rglob("*.md")) + [API / "README.md", files["phase01"]]
anchor_cache: dict[Path, set[str]] = {}
for f in md_files:
    text = read(f)
    text_nocode = re.sub(r"```.*?```", "", text, flags=re.S)
    for target in re.findall(r"\]\(([^)\s]+)\)", text_nocode):
        if target.startswith(("http://", "https://", "mailto:", "#terminal")):
            continue
        link_count += 1
        path_part, _, anchor = target.partition("#")
        dest = (f.parent / path_part).resolve() if path_part else f
        if not dest.exists():
            probs.append(f"{f.relative_to(ROOT)}: missing target {target}")
            continue
        if anchor and dest.suffix == ".md":
            if dest not in anchor_cache:
                anchor_cache[dest] = anchors_of(read(dest))
            if anchor not in anchor_cache[dest]:
                probs.append(f"{f.relative_to(ROOT)}: missing anchor {target}")
record("C16", "Relative links and anchors resolve", probs, f"{link_count} links in {len(md_files)} files")

# C17 endpoints named in prose exist in the contract
path_patterns = []
for pth, item in paths.items():
    segs = pth.strip("/").split("/")
    path_patterns.append((segs, {m for m in METHODS if m in item}, pth))
probs = []
endpoint_count = 0
for name in ("sequences", "transactions", "api_readme", "states"):
    for method, raw in re.findall(r"\b(GET|POST|PUT|PATCH|DELETE) (/[A-Za-z0-9_{}\-/.]+)", T[name]):
        p = raw.split("?")[0].rstrip("./")
        if p.startswith("/api/v1"):
            p = p[len("/api/v1"):]
        if not p or p.startswith("/api"):
            continue
        endpoint_count += 1
        segs = p.strip("/").split("/")
        ok = False
        for psegs, methods, _ in path_patterns:
            if len(psegs) == len(segs) and all(a == b or a.startswith("{") or b.startswith("{") for a, b in zip(psegs, segs)):
                if method.lower() in methods:
                    ok = True
                    break
        if not ok:
            probs.append(f"{files[name].name}: {method} {p} not in openapi.yaml")
record("C17", "Endpoints named in sequences, transactions and conventions exist in openapi.yaml", probs, f"{endpoint_count} endpoint mentions")

# C18 workflow coverage matrix in phase-01.md
cov = section(T["phase01"], r"^## Workflow coverage")
seq_ids = set(re.findall(r"^## (S\d+) ", T["sequences"], re.M))
state_secs = set(re.findall(r"^## (\d+) ", states_text, re.M)) | set(re.findall(r"^### (\d+\.\d+) ", states_text, re.M))
probs = []
rows = [row for row in cov.splitlines() if re.match(r"^\| \d+ ", row)]
found = set()
for line in rows:
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    if len(cells) < 5:
        probs.append(f"row '{cells[0]}': expected 5 columns")
        continue
    wf = cells[0].split()[0]
    found.add(int(wf))
    seqs = re.findall(r"\bS\d+\b", cells[1])
    secs = re.findall(r"§(\d+(?:\.\d+)?)", cells[2])
    tbls = re.findall(r"`([a-z_0-9]+)`", cells[3])
    opids = re.findall(r"`([A-Za-z0-9]+)`", cells[4])
    if not seqs:
        probs.append(f"workflow {wf}: no sequence")
    if not secs and "read-only" not in cells[2]:
        probs.append(f"workflow {wf}: no state machine")
    if not tbls:
        probs.append(f"workflow {wf}: no tables")
    if not opids:
        probs.append(f"workflow {wf}: no API operations")
    probs += [f"workflow {wf}: unknown sequence {s}" for s in seqs if s not in seq_ids]
    probs += [f"workflow {wf}: unknown state machine §{s}" for s in secs if s not in state_secs]
    probs += [f"workflow {wf}: unknown table {t}" for t in tbls if t not in dm_tables]
    probs += [f"workflow {wf}: unknown operationId {o}" for o in opids if o not in op_by_id]
probs += [f"workflow {n} missing from coverage matrix" for n in range(1, 13) if n not in found]
record("C18", "Workflow coverage: each workflow has sequence, state guards, tables and API operations", probs, f"{len(rows)} workflows")

# C19 acceptance-test IDs cited in design docs exist
at_ids = set(re.findall(r"AT-[A-Z]+\d+-\d+", T["requirements"]))
probs = []
for f in sorted(ARCH.rglob("*.md")) + [API / "README.md", files["phase01"]]:
    for a in set(re.findall(r"AT-[A-Z]+\d+-\d+", read(f))):
        if a not in at_ids:
            probs.append(f"{f.relative_to(ROOT)}: unknown acceptance test {a}")
record("C19", "Acceptance-test IDs cited in design docs exist in requirements.md", probs, f"{len(at_ids)} acceptance tests in requirements")

# C20 policy keys and sample identifiers
probs = []
policy_line = re.search(r"^Policy keys: (.*)$", T["modules"], re.M)
module_keys = set(re.findall(r"`([a-z_]+)` \(", policy_line.group(1))) | set(re.findall(r"`([a-z_]+)`(?=,|\.)", policy_line.group(1))) if policy_line else set()
api_keys = set(spec["components"]["parameters"]["PolicyKey"]["schema"]["enum"])
if module_keys != api_keys:
    probs.append(f"policy keys differ between modules.md and PolicyKey enum: {sorted(module_keys ^ api_keys)}")
for p, node in walk(spec):
    if re.search(r"\.imei[12]$", p) and isinstance(node, str):
        if not (len(node) == 15 and node.isdigit() and node.startswith("00") and luhn_ok(node)):
            probs.append(f"{p}: example IMEI {node} is not a Luhn-valid test-range (00…) value")
record("C20", "Policy keys agree; example IMEIs are Luhn-valid test-range values", probs, f"{len(api_keys)} policy keys")

# C22 allOf must not compose a schema that forbids additional properties
# (JSON Schema evaluates additionalProperties per subschema, so such a composition rejects
# every instance that carries the extra fields; strict wrappers use unevaluatedProperties).
probs = []
all_schemas = spec["components"]["schemas"]
for p, node in walk(spec):
    if isinstance(node, dict) and isinstance(node.get("allOf"), list):
        for part in node["allOf"]:
            target = part.get("$ref", "") if isinstance(part, dict) else ""
            if target.startswith("#/components/schemas/"):
                name = target.rsplit("/", 1)[-1]
                if all_schemas.get(name, {}).get("additionalProperties") is False:
                    probs.append(f"{p}: allOf includes {name}, which has additionalProperties: false")
record("C22", "No allOf composition over a schema with additionalProperties: false", probs)

# C21 OpenAPI schema validation with an external validator, when available
try:
    from openapi_spec_validator import validate  # type: ignore

    try:
        validate(spec)
        record("C21", "openapi-spec-validator (OpenAPI 3.1 schema)", [])
    except Exception as exc:  # noqa: BLE001 - report any validator error
        record("C21", "openapi-spec-validator (OpenAPI 3.1 schema)", [str(exc).splitlines()[0][:300]])
except ImportError:
    record("C21", "openapi-spec-validator (OpenAPI 3.1 schema)", None, skip="validator not installed in this environment")

# C23 every example in components validates against its schema (JSON Schema 2020-12)
try:
    from jsonschema import Draft202012Validator  # type: ignore

    root = {"components": spec["components"]}
    cases = []  # (where, schema, value)
    for name, sch in spec["components"]["schemas"].items():
        for i, ex in enumerate(sch.get("examples", []) if isinstance(sch, dict) else []):
            cases.append((f"schemas.{name}.examples[{i}]", {"$ref": f"#/components/schemas/{name}"}, ex))
    for group in ("requestBodies", "responses"):
        for name, obj in spec["components"].get(group, {}).items():
            for media, mt in obj.get("content", {}).items():
                for ex_name, ex in mt.get("examples", {}).items():
                    cases.append((f"{group}.{name}.{media}.{ex_name}", mt["schema"], ex["value"]))
    probs = []
    for where, schema, value in cases:
        validator = Draft202012Validator({**root, **schema})
        errs = sorted(validator.iter_errors(value), key=lambda e: list(e.absolute_path))
        probs += [f"{where}: {'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message[:140]}" for e in errs[:3]]
    record("C23", "Contract examples validate against their schemas", probs, f"{len(cases)} examples")
except ImportError:
    record("C23", "Contract examples validate against their schemas", None, skip="jsonschema not installed in this environment")

# --------------------------------------------------------------------------- report
for cid, status, name, detail in results:
    print(f"{status} {cid} {name}" + (f" — {detail}" if detail else ""))
failed = sum(1 for r in results if r[1] == "FAIL")
skipped = sum(1 for r in results if r[1] == "SKIP")
print(f"\n{len(results) - failed - skipped} passed, {failed} failed, {skipped} skipped")
sys.exit(1 if failed else 0)
