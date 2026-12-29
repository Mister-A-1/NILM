import re, sys
def parse(path):
    out, cur = {}, None
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        m = re.match(r"^(\S.*?): cands=", line)
        if m:
            cur = m.group(1); out[cur] = {"true": [], "extra": 0}; continue
        if cur is None: continue
        if line.startswith("    TRUE"):
            if "MISSED" in line: out[cur]["true"].append("MISSED")
            else:
                st = re.search(r"\[(.*)\]$", line).group(1)
                te = re.search(r"t_err=([+-][\d.]+)cyc", line).group(1); de = re.search(r"dP_err=([+-][\d.]+)", line).group(1)
                short = "Verified" if st == "Verified" else ("Unc:" + st.replace("Uncertain: ", "")[:38])
                out[cur]["true"].append(f"{short} (t{te},dP{de})")
        elif line.startswith("    EXTRA"):
            out[cur]["extra"] += 1
        elif line.startswith("==="): cur = None
    return out
old, new = parse(sys.argv[1]), parse(sys.argv[2])
fmt = lambda r: ("; ".join(r["true"]) if r["true"] else "no switch") + (f" | EXTRA x{r['extra']}" if r["extra"] else "")
for k in new:
    o = fmt(old[k]) if k in old else "n/a"; nw = fmt(new[k])
    print(f"{'*' if o != nw else ' '} {k}\n      old: {o}\n      new: {nw}")
