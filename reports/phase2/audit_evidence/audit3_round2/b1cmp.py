import sys, re
def parse(path):
    cases, cur = {}, None
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line.startswith(" ") and ": cands=" in line:
            cur = line.split(": cands=")[0]; cases[cur] = []
        elif cur and line.startswith("    ") and ("TRUE" in line or "EXTRA" in line):
            m = re.search(r"MISSED|\[(.*)\]$", line)
            tag = "MISSED" if "MISSED" in line else (m.group(1) if m else "?")
            dp = re.search(r"dP_err=([+-][\d.na]+)", line)
            kind = "EXTRA" if "EXTRA" in line else "TRUE"
            cases[cur].append(f"{kind}:{tag}" + (f"(dPerr {dp.group(1)})" if dp and kind=='TRUE' and dp.group(1) not in ('+0.00','-0.00') else ""))
    return cases
old, new = parse(sys.argv[1]), parse(sys.argv[2])
nch = 0
for k in old:
    if old[k] != new.get(k):
        nch += 1
        print(f"* {k}\n    OLD: {old[k]}\n    NEW: {new.get(k)}")
print("changed", nch, "of", len(old))
