import pathlib
import re
import sys
from collections import Counter
sys.stdout.reconfigure(encoding='utf-8')
d = pathlib.Path(sys.argv[1])
files = {n: (d / f"{n}.md").read_text(encoding='utf-8') for n in
         ["requirements", "workflows", "role-matrix", "decision-register", "backlog", "traceability"]}
ids = [f"BR-{i:02d}" for i in range(1, 31)] + [f"NFR-{i:02d}" for i in range(1, 7)]
fail = 0
def check(label, ok, detail=""):
    global fail
    print(("PASS " if ok else "FAIL ") + label + (f" -- {detail}" if detail else ""))
    fail += 0 if ok else 1

req = files["requirements"]
# each ID has its own heading in requirements
missing = [i for i in ids if not re.search(rf"^#### {i} — ", req, re.M)]
check("requirements.md: 36 requirement headings", not missing, f"missing {missing}")
# each requirement block has all fields
fields = ["Actor", "Trigger", "Preconditions", "Expected behavior", "Failure cases",
          "Release / priority", "Acceptance test", "Decisions / flags", "Status"]
blocks = re.split(r"^#### ", req, flags=re.M)[1:]
bad = [b.split(" ")[0] for b in blocks if not all(f"| {f} |" in b for f in fields)]
check("requirements.md: every block has all 9 fields", not bad, f"incomplete {bad}")
# acceptance tests per ID
ats = re.findall(r"\*\*(AT-(?:BR|NFR)\d\d-\d)\*\*", req)
check("requirements.md: acceptance test IDs unique", len(ats) == len(set(ats)))
per = {i: [a for a in ats if a.startswith("AT-" + i.replace("-", "") + "-")] for i in ids}
no_at = [i for i, v in per.items() if not v]
check("requirements.md: every ID has >=1 acceptance test", not no_at, f"none for {no_at}")
print(f"INFO total acceptance tests: {len(ats)}")

tr = files["traceability"]
rows = {m.group(1): m.group(0) for m in re.finditer(r"^\| ((?:BR|NFR)-\d\d) \|.*$", tr, re.M)}
check("traceability.md: 36 matrix rows", set(rows) == set(ids), f"diff {set(ids) ^ set(rows)}")
# AT ranges in traceability match counts in requirements
mism = []
for i, row in rows.items():
    m = re.search(r"AT-(?:BR|NFR)\d\d-1…(\d)", row)
    n = int(m.group(1)) if m else 0
    if n != len(per[i]):
        mism.append(f"{i}: trace {n} vs req {len(per[i])}")
check("traceability.md: AT ranges match requirements", not mism, "; ".join(mism))
m = re.search(r"\((\d+) acceptance tests in total\)", tr)
check("traceability.md: stated AT total matches", m and int(m.group(1)) == len(ats), m and m.group(1))
# stories referenced in traceability exist in backlog
bl = files["backlog"]
stories = set(re.findall(r"\*\*(US-\d\d-\d\d) ·", bl))
tr_stories = set(re.findall(r"US-\d\d-\d\d", tr))
check("traceability.md: all story refs exist in backlog", tr_stories <= stories, f"unknown {tr_stories - stories}")
no_story = [i for i, row in rows.items() if not re.search(r"US-\d\d-\d\d", row)]
check("traceability.md: every ID has >=1 story", not no_story, f"{no_story}")
print(f"INFO backlog stories: {len(stories)}")
# AT refs in backlog exist
bl_ats = set(re.findall(r"AT-(?:BR|NFR)\d\d-\d", bl))
check("backlog.md: all AT refs exist in requirements", bl_ats <= set(ats), f"unknown {bl_ats - set(ats)}")

dr = files["decision-register"]
drows = re.findall(r"^\| (D-\d\d) \| .*?\| (\*\*Blocked\*\*|Proposed|Approved) \|", dr, re.M)
dids = [x[0] for x in drows]
check("decision-register.md: 47 decisions D-01..D-47, unique", dids == [f"D-{i:02d}" for i in range(1, 48)], f"got {len(dids)}")
c = Counter(s.strip("*") for _, s in drows)
print(f"INFO decision statuses: {dict(c)}")
check("decision-register.md: header counts match", f"{c.get('Approved',0)} Approved** · {c.get('Proposed',0)} Proposed · {c.get('Blocked',0)} Blocked" in dr)
# all D refs anywhere exist (expand ranges like D-10–D-13)
alltext = "\n".join(files.values())
refs = set(re.findall(r"D-\d\d", alltext))
check("all D-nn references exist", refs <= set(dids), f"unknown {refs - set(dids)}")
# Q refs
qdef = set(re.findall(r"^\| (Q-\d\d) \|", req, re.M))
qref = set(re.findall(r"Q-\d\d", alltext))
check("all Q-nn references defined", qref <= qdef, f"undefined {qref - qdef}")
print(f"INFO flagged contradictions/ambiguities: {len(qdef)}")
# workflow narratives required by Phase 00 item 4
need = ["Goods receipt", "Online checkout", "KHQR verification", "Cash on delivery", "Store pickup",
        "Cash POS sale", "POS KHQR sale", "Cancellation, return and refund", "Daily reconciliation",
        "Daily reporting", "Ten on-hand, three reserved", "Last unit"]
wf = files["workflows"]
miss = [n for n in need if not re.search(rf"^#+ .*{re.escape(n)}", wf, re.M)]
check("workflows.md: required narratives present", not miss, f"missing {miss}")
# role matrix covers the capability areas listed in Phase 00 item 2
rm = files["role-matrix"]
areas = ["Product editing", "Purchases", "Stock counts", "POS", "Order fulfillment", "Payment confirmation",
         "Refunds", "Exports", "Cost and profit", "Settings", "Role assignment"]
miss = [a for a in areas if f"| {a} |" not in rm and f"| {a} and " not in rm]
check("role-matrix.md: all Phase 00 capability areas", not miss, f"missing {miss}")
roles = ["Owner", "Manager", "Cashier", "Stock keeper", "Customer", "Technician"]
check("role-matrix.md: all stakeholders", all(f"| {r} |" in rm or f"| {r} (" in rm or f"| {r}," in rm for r in roles))
print("RESULT", "FAIL" if fail else "PASS", f"({fail} failing checks)")
sys.exit(1 if fail else 0)
