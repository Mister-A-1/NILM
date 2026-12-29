import sys, numpy as np, pandas as pd
from pathlib import Path
from openpyxl import load_workbook
OUT = Path(sys.argv[1]); ROOT = Path(sys.argv[2]); EV = ROOT / "reports/phase2/audit_evidence/round2/implementer"
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 90)
for rid in (1877, 1878, 2000, 2200, 2452):
    new = pd.read_csv(OUT / f"events_{rid}.csv"); after = pd.read_csv(EV / f"after_round2/events_{rid}.csv"); base = pd.read_csv(EV / f"baseline_round2/events_{rid}.csv")
    eq = new.shape == after.shape and all(np.allclose(new[c], after[c], equal_nan=True) if new[c].dtype.kind == "f" else (new[c].astype(str) == after[c].astype(str)).all() for c in new.columns)
    print(f"\n##### {rid}: mine==after_round2 (all columns, NaN-equal): {eq}; baseline rows={len(base)} new rows={len(new)}")
    key = lambda d: [(round(r.time_s, 4), r.event, None if pd.isna(r.dp_w) else round(r.dp_w, 2), r.status) for r in d.itertuples()]
    b, a = key(base), key(new)
    for r in b:
        print(("   same  " if r in a else "   BEFORE") + f" t={r[0]} {r[1]} dP={r[2]} [{r[3]}]")
    for r in a:
        if r not in b: print(f"   AFTER  t={r[0]} {r[1]} dP={r[2]} [{r[3]}]")
    sb = pd.read_csv(EV / f"baseline_round2/summary_{rid}.csv"); sa = pd.read_csv(EV / f"after_round2/summary_{rid}.csv")
    m = sb.merge(sa, on="field", how="outer", suffixes=("_before", "_after"))
    d = m[m["value_before"].astype(str) != m["value_after"].astype(str)]
    if len(d): print("   summary differences:\n" + d[["field", "value_before", "value_after", "unit_after"]].to_string(index=False))
p = np.load(OUT / "p_2000.npy")
np.set_printoptions(linewidth=220, precision=1, suppress=True)
print("\n2000 per-cycle P cycles 255-300:", p[255:300])
print("2000 per-cycle P cycles 300-340:", p[300:340])
