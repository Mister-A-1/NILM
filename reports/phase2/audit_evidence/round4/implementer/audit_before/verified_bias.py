"""Verified rows with ramp-biased dP: 25 W + 10 var step on a 0.3 W/cycle ramp, base 800 W."""
import sys, numpy as np
sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer_r4/audit_before"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer_r4/audit_before/r3grid.py", encoding="utf-8").read().split("NZ = dict(si=0.05")[0])
for k_seed in range(7):
  for si, sv in ((0, 0), (0.05, 0.3), (0.1, 0.4)):
    v, i, fs = make(loads=[(800,0,0,None),(25,10,1.591958,None)], env=lambda t: np.interp(t,[1.0,4.0],[0,54]), si=si, sv=sv, seed=k_seed)
    r = disaggregate(v, i, fs, OUT); ev = r["events"]; L = ev[~ev.status.str.startswith("Rejected")]
    p = r["features"]["p_w"].to_numpy()
    print(k_seed, si, sv, "sigma %.2f" % r["cusum"]["sigma_w"], [(round(a,3), round(b,2), c[:60]) for a, b, c in L[["time_s","dp_w","status"]].values])
  if k_seed == 0: print("   p[88:104]", np.round(p[88:104], 1))
