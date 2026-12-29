"""Equal same-direction pairs (clean): ON a then ON a, gaps 5-9 cycles; rows listed. Arg: label."""
import sys, numpy as np
lab = sys.argv[1]; sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/regress"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/regress/r3grid.py", encoding="utf-8").read().split("NZ = dict(si=0.05")[0])
for a in (40, 100, 300, -100):
    for gap in (5, 6, 7, 8, 9):
        t1 = 2.2037; t2 = t1 + gap/60
        la = (abs(a), 0, t1, None) if a > 0 else (abs(a), 0, 0, t1); lb = (abs(a), 0, t2, None) if a > 0 else (abs(a), 0, 0, t2)
        v, i, fs = make(loads=[(200 + 2*max(-a, 0), 0, 0, None), la, lb]); ev = disaggregate(v, i, fs, OUT)["events"]
        L = ev[~ev.status.str.startswith("Rejected")]
        print(lab, f"a={a} gap={gap}:", [(round(t, 3), e, round(d, 2), s.split(';')[0][:45]) for t, e, d, s in L[["time_s", "event", "dp_w", "status"]].values])
