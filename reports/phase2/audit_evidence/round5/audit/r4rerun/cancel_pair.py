"""Owner decision 1: cancelling ON/OFF (and OFF/ON) pairs 2-5 cycles apart -> Excel rows (all columns)."""
import sys, numpy as np
sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun", "HOLD"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/r4grid.py", encoding="utf-8").read().split("NZ = (")[0])
OUT = Path(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun") / "tmp_cancel_pair.xlsx"  # unique temp workbook (parallel runs)
from openpyxl import load_workbook
n = 0; ok = 0
for D, gap, nz, f in [(d, g, z, f) for d in (25, 100, 300, 1000, -100, -300) for g in (2, 3, 4, 5) for z in ("none", "white") for f in (59.98, 50.03)]:
    t1 = 2.4013; t2 = t1 + gap / f
    loads = [(abs(D), 0.4 * abs(D), t1, t2)] if D > 0 else [(abs(D), 0.4 * abs(D), 0, t1), (abs(D), 0.4 * abs(D), t2, None)]
    v, i, fs = make(f=f, base=600, loads=loads, noise=nz, seed=gap)
    disaggregate(v, i, fs, OUT); wb = load_workbook(OUT); rows = [r for r in wb["Appliance Events"].iter_rows(values_only=True)][1:]
    near = [r for r in rows if abs(r[1] - t1) < 0.2]
    one_flagged = len(near) == 1 and "cancelling" in near[0][6] and near[0][6].startswith("Uncertain")
    n += gap in (3, 4); ok += (gap in (3, 4)) and one_flagged
    print(f"pair {D:+d}/{-D:+d} gap={gap} nz={nz} f={f}: {len(near)} row(s): " + " | ".join(f"{r[2]} dP={r[3]} dQ={r[4]} dI={r[5]} [{r[6]}]" for r in near))
OUT.unlink(missing_ok=True)
print(f"gap 3-4: one Uncertain row mentioning 'cancelling': {ok}/{n}")
