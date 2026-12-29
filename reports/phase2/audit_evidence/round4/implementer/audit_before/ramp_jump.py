"""Ramp-step loss evidence: the jump statistic finds the step (K) but no row is listed."""
import sys, numpy as np
sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer_r4/audit_before"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer_r4/audit_before/r3grid.py", encoding="utf-8").read().split("NZ = dict(si=0.05")[0])
from phase2.jumps import jump_statistics, significant_jumps
from phase2.events import VerifyConfig
cfg = VerifyConfig()
for name, kw, ts in [("D=+15 sl=1.0 base=800", dict(loads=[(800,0,0,None),(15,0,1.605362,None)], env=lambda t: np.interp(t,[1.0,4.0],[0,180])), 1.605362),
                     ("D=-200 sl=0.75 base=150", dict(loads=[(150,0,0,None),(200,0,0,3.331187)], env=lambda t: np.interp(t,[1.0,4.0],[0,135])), 3.331187),
                     ("D=-50 sl=-1.0 base=800", dict(loads=[(800,0,0,None),(50,0,0,2.342493)], env=lambda t: np.interp(t,[1.0,4.0],[180,0])), 2.342493)]:
    v, i, fs = make(**kw); r = disaggregate(v, i, fs, OUT)
    p = r["features"]["p_w"].to_numpy(); sig = r["cusum"]["sigma_w"]
    k, s, g = jump_statistics(p, cfg.fit_cycles, cfg.max_jump_gap, sig, cfg.curvature_gate)
    mind = max(cfg.min_delta_p_w, cfg.min_delta_sigma*sig)
    sj = significant_jumps(k, s, 0, p.size-1, mind, cfg.fit_cycles)
    c = int(ts*60)
    print(name, "sigma=%.3f"%sig, "true cycle", c, "significant jumps:", [(x, round(float(k[x]),2)) for x in sj])
    print("   candidates cp:", r["candidates"]["change_cycle"].tolist())
    ev = r["events"]; print("   listed:", ev[~ev.status.str.startswith("Rejected")][["time_s","dp_w","status"]].values.tolist())
